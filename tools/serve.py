#!/usr/bin/env python3
"""
本機網頁介面（Python 版）。

瀏覽器只跟 127.0.0.1 講話，由這支程式代替你去呼叫差勤系統——
所以沒有 CORS 問題，帳密也只在這台電腦上。

    python3 tools/serve.py          # → http://127.0.0.1:8787
    python3 tools/serve.py --port 9000

只用標準函式庫。
"""

import argparse
import datetime as dt
import json
import os
import sys
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wl import (Client, UA, backup_bytes, compute_out, csv_text, db,  # noqa: E402
                db_path, db_save_punch, db_save_worklog, fmt_ts, load_config,
                month_bounds, read_history, sync_month, sync_range, today)

# pythonw.exe（或在沒有主控台的情況下）執行時 sys.stdout 會是 None，
# print() 會直接炸掉。補一個黑洞讓程式照樣能跑。
if sys.stdout is None or sys.stderr is None:
    _devnull = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = _devnull
    if sys.stderr is None:
        sys.stderr = _devnull

# Windows 的 cmd 預設不是 UTF-8，輸出中文到檔案時會炸；強制用 UTF-8
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

REMINDER_HTML = """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>可以下班了</title>
<style>
  :root { color-scheme: light dark; }
  body {
    margin: 0; height: 100vh; display: grid; place-items: center;
    font: 15px/1.6 -apple-system, "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui, sans-serif;
    background: #f5f6f8; color: #1b2330;
  }
  @media (prefers-color-scheme: dark) { body { background: #14181d; color: #e8edf3; } }
  .box { text-align: center; padding: 20px; width: 100%; box-sizing: border-box; }
  .time { font-size: 40px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .msg { font-size: 17px; font-weight: 600; margin: 6px 0 2px; }
  .sub { color: #6b7684; font-size: 13px; margin-bottom: 18px; }
  @media (prefers-color-scheme: dark) { .sub { color: #98a3b0; } }
  button {
    font: inherit; font-weight: 600; border: 0; border-radius: 10px;
    padding: 12px 22px; cursor: pointer; margin: 0 5px;
  }
  #punch { background: #1e7f4b; color: #fff; }
  #punch:disabled { opacity: .5; cursor: default; }
  #close { background: transparent; border: 1px solid #c9d0d8; color: inherit; }
</style>
</head>
<body>
  <div class="box">
    <div class="time" id="time">--:--</div>
    <div class="msg" id="msg">可以下班了</div>
    <div class="sub" id="sub">記得打下班卡</div>
    <div>
      <button id="punch">打下班卡</button>
      <button id="close">關閉</button>
    </div>
  </div>
<script>
  const $ = id => document.getElementById(id);

  function tick() {
    const d = new Date();
    $('time').textContent = String(d.getHours()).padStart(2, '0') + ':' +
      String(d.getMinutes()).padStart(2, '0') + ':' + String(d.getSeconds()).padStart(2, '0');
  }
  tick();
  setInterval(tick, 1000);

  fetch('/api/status').then(r => r.json()).then(s => {
    if (s.out) {
      $('msg').textContent = '今天已經打過下班卡';
      $('sub').textContent = s.out;
      $('punch').disabled = true;
    } else if (s.in) {
      $('sub').textContent = '上班 ' + s.in + (s.outTarget ? '，預計 ' + s.outTarget + ' 下班' : '');
    }
  }).catch(() => {});

  $('punch').onclick = async () => {
    const btn = $('punch');
    btn.disabled = true;
    btn.textContent = '送出中…';
    try {
      const res = await fetch('/api/punch', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ kind: 'out' }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || '失敗');
      $('msg').textContent = '✔ 下班打卡完成';
      $('sub').textContent = data.time;
      btn.textContent = '已打卡';
      setTimeout(() => window.close(), 2200);
    } catch (e) {
      $('msg').textContent = '打卡失敗';
      $('sub').textContent = e.message;
      btn.disabled = false;
      btn.textContent = '再試一次';
    }
  };

  $('close').onclick = () => window.close();
</script>
</body>
</html>"""

HERE = os.path.dirname(os.path.abspath(__file__))
HOURS_TTL = 300  # 秒

_cache = {"at": 0, "data": None}
_lock = threading.Lock()


class Api:
    """登入後把 cookie 固定下來，之後每個請求自己帶，這樣才能多執行緒併發。

    session 大約兩小時就過期，所以遇到登入頁時要重新登入一次並更新快照。
    """

    def __init__(self, client):
        self.client = client
        self.base = client.cfg["appOrigin"].rstrip("/")
        self.cookie = client.cookie_string()
        self.xsrf = client.xsrf()
        self._lock = threading.Lock()
        self._refreshed_at = 0.0

    def refresh(self):
        """重新登入並更新 cookie 快照（多執行緒只會有一個去登入）。"""
        with self._lock:
            now = time.time()
            if now - self._refreshed_at < 3:
                return
            try:
                self.client.login(use_cache=True)
            except SystemExit as exc:
                raise RuntimeError("重新登入失敗") from exc
            self.cookie = self.client.cookie_string()
            self.xsrf = self.client.xsrf()
            self._refreshed_at = now

    def _request(self, path, method="GET", payload=None, timeout=30, retry=True):
        headers = {
            "User-Agent": UA,
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
        }
        if self.cookie:
            headers["Cookie"] = self.cookie

        data = None
        if method != "GET":
            headers["Content-Type"] = "application/json"
            if self.xsrf:
                headers["X-XSRF-TOKEN"] = urllib.parse.unquote(self.xsrf)
            data = json.dumps(payload or {}).encode()

        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", "replace")

        if text.lstrip().lower().startswith("<!doctype"):
            # session 過期：重新登入一次再試
            if retry:
                self.refresh()
                return self._request(path, method, payload, timeout, retry=False)
            raise RuntimeError("登入狀態失效（重新登入後還是拿到登入頁）")
        return json.loads(text)

    def get(self, path):
        return self._request(path)

    def post(self, path, payload):
        return self._request(path, "POST", payload)

    def api(self, path, method="GET", payload=None, timeout=30):
        return self._request(path, method, payload, timeout)

    def fetch_many(self, paths, workers=8):
        return self.get_many(paths, workers)

    def get_many(self, paths, workers=8):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(self.get, paths))


def month_data(api):
    with _lock:
        if _cache["data"] and time.time() - _cache["at"] < HOURS_TTL:
            return _cache["data"]

    t = today()
    start = t[:8] + "01"
    ov = api.get(f"/check/breakdown/overview?start={start}&end={t}")
    dates = sorted({r["date"] for r in ov.get("records", []) if start <= r["date"] <= t})

    recs = api.get_many([f"/check/breakdown/records?date={d}" for d in dates]) if dates else []

    days = []
    used = {}
    for date, rec in zip(dates, recs):
        rows = (rec or {}).get("records") or []
        days.append({
            "date": date,
            "hours": round(sum(float(r.get("hours") or 0) for r in rows), 2),
            "count": len(rows),
        })
        for r in rows:
            no = r.get("project_no")
            if not no:
                continue
            cur = used.setdefault(no, {
                "project_no": no,
                "project_name": r.get("project_name") or "",
                "accounting_no": r.get("accounting_no") or "",
                "lastUsed": date, "uses": 0, "hours": 0.0,
            })
            cur["lastUsed"] = date
            cur["uses"] += 1
            cur["hours"] = round(cur["hours"] + float(r.get("hours") or 0), 2)

    data = {
        "days": days,
        "total": round(sum(d["hours"] for d in days), 2),
        "projects": sorted(used.values(), key=lambda x: (x["lastUsed"], x["uses"]), reverse=True),
    }
    with _lock:
        _cache["data"] = data
        _cache["at"] = time.time()
    return data


def make_routes(api, ui_html, app_origin, cfg):
    def replace_logs(body):
        """整批覆蓋某一天的工時回報（編輯用）。"""
        body = body or {}
        date = body.get("date") or today()
        rows = body.get("records") or []

        payload = []
        for r in rows:
            if not (r.get("project_no") or "").strip():
                raise ValueError("有欄位沒選專案")
            h = float(r.get("hours") or 0)
            if not 0 < h <= 24:
                raise ValueError("時數要在 0–24 之間")
            payload.append({
                "project_no": r["project_no"].strip(),
                "project_name": (r.get("project_name") or "").strip(),
                "accounting_no": (r.get("accounting_no") or "").strip(),
                "work": (r.get("work") or "").strip() or None,
                "hours": h,
            })

        api.post("/check/breakdown/records", {"date": date, "payload": payload})
        after = api.get(f"/check/breakdown/records?date={date}")
        saved = after.get("records") or []
        if len(saved) != len(payload):
            raise ValueError(f"送出 {len(payload)} 筆，回來 {len(saved)} 筆，請重新確認")

        try:
            con = db()
            db_save_worklog(con, date, saved)
            con.close()
        except Exception:  # noqa: BLE001
            pass

        with _lock:
            _cache["data"] = None
        return {
            "ok": True,
            "records": saved,
            "dayTotal": round(sum(float(r.get("hours") or 0) for r in saved), 2),
        }

    def status(query=None):
        d = today()
        s = api.get(f"/check/status?date={d}")
        in_time = fmt_ts(s.get("in"))
        out_time = fmt_ts(s.get("out"))
        resp = {
            "date": d, **s, "in": in_time, "out": out_time,
            "lunch": {
                "start": cfg.get("lunchStart") or "12:00",
                "end": cfg.get("lunchEnd") or "13:30",
            },
        }
        # 已上班、還沒下班 → 告訴前端該倒數到幾點（規則只在 compute_out 一處）
        if in_time and not out_time:
            try:
                target = compute_out(in_time, cfg, dt.date.fromisoformat(d))
                resp["outTarget"] = target.strftime("%H:%M")
            except Exception:  # noqa: BLE001
                pass
        return resp

    def records(query=None):
        t = today()
        start = t[:8] + "01"
        data = api.get(f"/check/records?start={start}&end={t}")
        rows = [r for r in data.get("records", []) if start <= r["date"] <= t]
        return {"records": rows}

    def logs(query=None):
        return api.get(f"/check/breakdown/records?date={today()}")

    def hours(query=None):
        return month_data(api)

    def projects(query=None):
        base = api.get("/check/breakdown/autocomplete?q=&c=project_no")

        # ?all=1：再把資料庫裡用過的專案補進來
        # （系統的 autocomplete 只回一小段，常用專案常常不在裡面）
        if (query or {}).get("all", [""])[0]:
            try:
                con = db()
                rows = con.execute(
                    "SELECT project_no AS project_no, MAX(project_name) AS project_name,"
                    " MAX(accounting_no) AS accounting_no"
                    " FROM worklog GROUP BY project_no").fetchall()
                con.close()
                seen = {x.get("project_no") for x in base}
                for r in rows:
                    if r["project_no"] and r["project_no"] not in seen:
                        base.append({
                            "project_no": r["project_no"],
                            "project_name": r["project_name"] or "",
                            "accounting_no": r["accounting_no"] or "",
                        })
            except Exception as exc:  # noqa: BLE001
                print("⚠ 補專案清單失敗：", exc, file=sys.stderr)

        return base

    def overview(query=None):
        return api.get("/check/overview")

    def history(query):
        query = query or {}
        month = query.get("month", [None])[0]
        frm = query.get("from", [None])[0]
        to = query.get("to", [None])[0]

        if month:
            start, end = month_bounds(month)
        elif frm or to:
            start = frm or "2000-01-01"
            end = to or today()
        else:
            # 沒給範圍 = 全部
            start, end = "2000-01-01", today()

        if start > end:
            start, end = end, start
        return read_history(start, end)

    def sync(body):
        body = body or {}
        if body.get("from") or body.get("to"):
            start = body.get("from") or "2000-01-01"
            end = body.get("to") or today()
            stats = sync_range(api, start, end)
        else:
            start, end = month_bounds(body.get("month"))
            stats = sync_month(api, start, end)
        with _lock:
            _cache["data"] = None
        return stats

    def punch(body):
        kind = (body or {}).get("kind")
        if kind not in ("in", "out"):
            raise ValueError("kind 只能是 in 或 out")
        d = today()
        s = api.get(f"/check/status?date={d}")
        if kind == "in" and s.get("in"):
            return {"ok": True, "time": fmt_ts(s["in"])}
        if kind == "out" and s.get("out"):
            return {"ok": True, "time": fmt_ts(s["out"])}
        if kind == "out" and not s.get("in"):
            raise ValueError("今天還沒上班打卡")

        location = s.get("in_position" if kind == "in" else "out_position") or ""
        api.post(f"/check/punch-{kind}", {"location": location, "date": d})
        after = api.get(f"/check/status?date={d}")
        t = after.get("in" if kind == "in" else "out")
        if not t:
            raise ValueError("送出後狀態沒更新，請手動確認")

        try:
            con = db()
            db_save_punch(con, d, in_time=fmt_ts(after.get("in")), out_time=fmt_ts(after.get("out")),
                          in_place=after.get("in_position"), out_place=after.get("out_position"))
            con.close()
        except Exception:  # noqa: BLE001
            pass

        return {"ok": True, "time": fmt_ts(t)}

    def breakdown(body):
        b = body or {}
        d = b.get("date") or today()
        if not b.get("project_no"):
            raise ValueError("沒有選專案")
        h = float(b.get("hours") or 0)
        if not 0 < h <= 24:
            raise ValueError("時數要在 0–24 之間")

        cur = api.get(f"/check/breakdown/records?date={d}")
        rows = [{k: v for k, v in r.items() if k != "is_new"} for r in cur.get("records") or []]
        before = len(rows)
        rows.append({
            "project_no": b["project_no"],
            "project_name": b.get("project_name") or "",
            "accounting_no": b.get("accounting_no") or "",
            "work": b.get("work") or None,
            "hours": h,
        })
        api.post("/check/breakdown/records", {"date": d, "payload": rows})

        after = api.get(f"/check/breakdown/records?date={d}")
        saved = after.get("records") or []
        if len(saved) <= before:
            raise ValueError("送出後筆數沒增加，請手動確認")

        try:
            con = db()
            db_save_worklog(con, d, saved)
            con.close()
        except Exception:  # noqa: BLE001
            pass
        with _lock:
            _cache["data"] = None
        return {
            "ok": True,
            "records": saved,
            "dayTotal": round(sum(float(r.get("hours") or 0) for r in saved), 2),
        }

    return {
        ("GET", "/api/history"): history,
        ("POST", "/api/sync"): sync,
        ("GET", "/api/status"): status,
        ("GET", "/api/records"): records,
        ("GET", "/api/logs"): logs,
        ("GET", "/api/hours"): hours,
        ("GET", "/api/projects"): projects,
        ("GET", "/api/overview"): overview,
        ("POST", "/api/punch"): punch,
        ("POST", "/api/breakdown"): breakdown,
        ("POST", "/api/logs"): replace_logs,
    }


def watch_log(msg):
    """watcher 的紀錄（資料庫旁邊），出問題時看這個。"""
    try:
        path = os.path.join(os.path.dirname(db_path()), "watch.log")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


def spawn_popup():
    """用另一個程序開 tkinter 視窗（Tk 必須在主執行緒）。"""
    exe = sys.executable
    if os.name == "nt" and exe.lower().endswith("python.exe"):
        alt = exe[:-len("python.exe")] + "pythonw.exe"
        if os.path.isfile(alt):
            exe = alt

    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0)
                                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))

    # 視窗程序是背景跑的，錯誤要留 log 才看得到（例如沒有 tkinter）
    log_path = os.path.join(os.path.dirname(db_path()), "popup.log")
    try:
        log = open(log_path, "a", encoding="utf-8")
    except OSError:
        log = subprocess.DEVNULL

    try:
        subprocess.Popen([exe, os.path.join(HERE, "wl.py"), "popup"],
                         cwd=HERE, stdin=subprocess.DEVNULL,
                         stdout=log, stderr=log, **kwargs)
    except OSError as exc:
        print("⚠ 開不了提示視窗：", exc, file=sys.stderr)


def watch_out_popup(api, cfg):
    """每 30 秒看一次：到下班時間且還沒打卡，就跳一次桌面視窗（一天一次）。"""
    marker = os.path.join(os.path.dirname(db_path()), ".popup-shown")
    watch_log("watcher 啟動")

    while True:
        try:
            date = today()
            s = api.get(f"/check/status?date={date}")
            in_time = fmt_ts(s.get("in"))

            if in_time and not s.get("out"):
                target = compute_out(in_time, cfg, dt.date.fromisoformat(date)).strftime("%H:%M")
                now = dt.datetime.now()

                if now.strftime("%H:%M") >= target:
                    shown = ""
                    if os.path.isfile(marker):
                        with open(marker, encoding="utf-8") as f:
                            shown = f.read().strip()

                    if shown != date:
                        with open(marker, "w", encoding="utf-8") as f:
                            f.write(date)
                        print(f"⏰ 下班提醒：{date} {target} 到了，開視窗", flush=True)
                        watch_log(f"到點 {date} {target}，開視窗")
                        spawn_popup()
        except Exception as exc:  # noqa: BLE001
            print("watch:", exc, file=sys.stderr)
            watch_log(f"錯誤：{exc}")

        time.sleep(30)


def main():
    ap = argparse.ArgumentParser(description="本機網頁介面")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--config")
    args = ap.parse_args()

    client = Client(load_config(args.config))
    print("登入中…", flush=True)
    client.login()
    api = Api(client)

    with open(os.path.join(HERE, "ui.html"), encoding="utf-8") as f:
        ui_html = f.read().replace("{{APP_ORIGIN}}", client.cfg["appOrigin"].rstrip("/"))

    routes = make_routes(api, ui_html, client.cfg["appOrigin"], client.cfg)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *a):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            raw = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False))

        def _attachment(self, data, filename, ctype):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)

            if path in ("/", "/index.html"):
                return self._send(200, ui_html, "text/html; charset=utf-8")

            if path == "/reminder":
                return self._send(200, REMINDER_HTML, "text/html; charset=utf-8")

            if path == "/api/export":
                kind = (query.get("type", ["punch"])[0] or "punch")
                frm = query.get("from", [None])[0]
                to = query.get("to", [None])[0]
                start = frm or "2000-01-01"
                end = to or today()
                if start > end:
                    start, end = end, start
                try:
                    text = csv_text(kind, start, end)
                except Exception as exc:  # noqa: BLE001
                    return self._json(500, {"error": str(exc)})
                name = f"{'hours' if kind == 'hours' else 'punch'}-{start}_{end}.csv"
                return self._attachment(text.encode("utf-8"), name, "text/csv; charset=utf-8")

            if path == "/api/backup":
                try:
                    data = backup_bytes()
                except Exception as exc:  # noqa: BLE001
                    return self._json(500, {"error": str(exc)})
                stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
                return self._attachment(data, f"work-log-{stamp}.sqlite3",
                                       "application/octet-stream")
            fn = routes.get(("GET", path))
            if not fn:
                return self._json(404, {"error": "not found"})
            try:
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                self._json(200, fn(query))
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": str(exc)})

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            origin = self.headers.get("Origin", "")
            if origin and not any(h in origin for h in ("127.0.0.1", "localhost", "::1")):
                return self._json(403, {"error": "origin not allowed"})

            fn = routes.get(("POST", path))
            if not fn:
                return self._json(404, {"error": "not found"})

            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except json.JSONDecodeError:
                body = {}

            try:
                self._json(200, fn(body))
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": str(exc)})

    threading.Thread(target=watch_out_popup, args=(api, client.cfg), daemon=True).start()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"打卡介面： http://127.0.0.1:{args.port}")
    print("下班提醒：在跑（每 30 秒檢查，到點會跳出視窗）")
    print("（只綁在本機，關掉這個終端機就結束）")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
