#!/usr/bin/env python3
"""
差勤系統命令列工具 — 只用 Python 標準函式庫，不需要 pip 安裝任何東西。

為什麼會有這個：書籤版要有瀏覽器、要人點；這支可以排程自動打卡，也能把
打卡紀錄與工時回報匯出成 CSV、把工時批次匯入。

    python3 wl.py status
    python3 wl.py in  [--yes]
    python3 wl.py out [--yes]
    python3 wl.py records [--month 2026-11]
    python3 wl.py hours   [--month 2026-11]
    python3 wl.py export  [--month 2026-11] [--out 目錄]
    python3 wl.py import  --file 工時.csv [--yes] [--dry-run]

設定檔（預設找 ./config.json、./_local/config.json、~/.config/work-log/config.json）：
    {
      "username": "...",
      "password": "...",
      "ssoOrigin": "https://<SSO 網域>",
      "appOrigin": "https://<差勤系統網域>",
      "loginPath": "/<登入頁路徑>",
      "inLocation": "",
      "outLocation": ""
    }
"""

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import MozillaCookieJar

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATHS = [
    "config.json",                                    # 目前目錄
    os.path.join("_local", "config.json"),
    os.path.join(HERE, "config.json"),                # 腳本旁邊
    os.path.join(HERE, "..", "_local", "config.json"),
    os.path.expanduser("~/.config/work-log/config.json"),
]


def die(msg, code=1):
    print("✖ " + msg, file=sys.stderr)
    sys.exit(code)


def load_config(path=None):
    candidates = [path] if path else CONFIG_PATHS
    for c in candidates:
        if c and os.path.isfile(c):
            with open(c, encoding="utf-8") as f:
                cfg = json.load(f)
            cfg["_configPath"] = os.path.abspath(c)
            break
    else:
        die("找不到設定檔。請建立 config.json（或 --config 指定路徑），內容：\n"
            '    {\n'
            '      "username": "帳號",\n'
            '      "password": "密碼",\n'
            '      "ssoOrigin": "https://<SSO 網域>",\n'
            '      "appOrigin": "https://<差勤系統網域>",\n'
            '      "loginPath": "/<登入頁路徑>"\n'
            '    }\n'
            "  可以放在：目前目錄、腳本旁邊、_local/、或 ~/.config/work-log/")

    missing = [k for k in ("ssoOrigin", "appOrigin", "loginPath") if not cfg.get(k)]
    if missing:
        die("config 缺少欄位：" + "、".join(missing))

    cfg["username"] = os.environ.get("WL_USER") or cfg.get("username")
    cfg["password"] = os.environ.get("WL_PASS") or cfg.get("password")
    if not cfg["username"] or not cfg["password"]:
        die("config 缺少 username / password")
    return cfg


class Client:
    def __init__(self, cfg):
        self.cfg = cfg
        self.jar = MozillaCookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.ready = False

    def _open(self, url, data=None, headers=None, method=None):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("User-Agent", UA)
        req.add_header("Accept-Language", "zh-TW,zh;q=0.9")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            return self.opener.open(req, timeout=30)
        except urllib.error.HTTPError as exc:
            return exc
        except urllib.error.URLError as exc:
            die(f"連不上 {url}：{exc.reason}")

    def cookie_path(self):
        """session cookie 存哪。家目錄不能寫就退回設定檔旁邊。"""
        preferred = os.path.expanduser("~/.cache/work-log/cookies.txt")
        beside = os.path.join(os.path.dirname(self.cfg.get("_configPath", "")), ".cookies.txt")
        for path in (preferred, beside):
            try:
                os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
                return path
            except OSError:
                continue
        return None

    def load_cookies(self):
        path = self.cookie_path()
        if not path or not os.path.isfile(path):
            return False
        try:
            self.jar.load(path, ignore_discard=True, ignore_expires=False)
            self.jar.clear_expired_cookies()
            return True
        except Exception:
            return False

    def save_cookies(self):
        path = self.cookie_path()
        if not path:
            return
        try:
            self.jar.save(path, ignore_discard=True, ignore_expires=True)
            os.chmod(path, 0o600)
        except Exception:
            pass

    def probe(self):
        """現有 cookie 還能不能用（不要用 api()，失敗會直接結束程式）。"""
        url = self.cfg["appOrigin"].rstrip("/") + "/check/status"
        req = urllib.request.Request(url)
        req.add_header("User-Agent", UA)
        req.add_header("Accept", "application/json")
        req.add_header("X-Requested-With", "XMLHttpRequest")
        try:
            with self.opener.open(req, timeout=15) as resp:
                text = resp.read().decode("utf-8", "replace")
        except Exception:
            return False
        return not text.lstrip().lower().startswith("<!doctype")

    def login(self, use_cache=True):
        cfg = self.cfg

        if use_cache and self.load_cookies() and self.probe():
            self.ready = True
            return
        login_url = cfg["ssoOrigin"].rstrip("/") + cfg["loginPath"]

        resp = self._open(login_url)
        html = resp.read().decode("utf-8", "replace")
        m = re.search(r'name="_token"\s+value="([^"]+)"', html)
        if not m:
            die("登入頁找不到 CSRF token，網站可能改版了")

        body = urllib.parse.urlencode({
            "_token": m.group(1),
            "username": cfg["username"],
            "password": cfg["password"],
        }).encode()

        resp = self._open(login_url, data=body,
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
        final = resp.geturl()

        # 被踢回登入頁 = 帳密錯
        if "/login" in urllib.parse.urlparse(final).path and "callback" not in final:
            if not final.startswith(cfg["appOrigin"]):
                die("登入失敗 — 帳號或密碼錯誤？")

        self.save_cookies()
        self.ready = True

    def _cookies_for_app(self):
        """jar 裡同時有 SSO 與差勤系統的 cookie，名字還可能一樣（XSRF-TOKEN），要挑對網域。"""
        host = urllib.parse.urlparse(self.cfg["appOrigin"]).hostname or ""
        out = []
        for c in self.jar:
            dom = (c.domain or "").lstrip(".")
            if dom == host or host.endswith("." + dom):
                out.append(c)
        return out

    def cookie_string(self):
        return "; ".join(f"{c.name}={c.value}" for c in self._cookies_for_app())

    def xsrf(self):
        """差勤系統那份 XSRF-TOKEN（jar 裡也有一份同名的屬於 SSO）。"""
        return next((c.value for c in self._cookies_for_app() if c.name == "XSRF-TOKEN"), None)

    def fetch_many(self, paths, workers=10):
        """併發抓多個 GET。伺服器每個請求要 1–2 秒，一條一條來會等到天荒地老。"""
        cookie = self.cookie_string()
        base = self.cfg["appOrigin"].rstrip("/")

        def one(path):
            req = urllib.request.Request(base + path)
            req.add_header("User-Agent", UA)
            req.add_header("Accept", "application/json")
            req.add_header("X-Requested-With", "XMLHttpRequest")
            if cookie:
                req.add_header("Cookie", cookie)
            with urllib.request.urlopen(req, timeout=30) as resp:
                text = resp.read().decode("utf-8", "replace")
            if text.lstrip().lower().startswith("<!doctype"):
                die("登入狀態失效（拿到登入頁）")
            return json.loads(text)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(one, paths))

    def api(self, path, method="GET", payload=None):
        if not self.ready and path != "/check/status":
            self.login()
        url = self.cfg["appOrigin"].rstrip("/") + path
        headers = {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
        data = None

        if method != "GET":
            xsrf = self.xsrf()
            if xsrf:
                headers["X-XSRF-TOKEN"] = urllib.parse.unquote(xsrf)
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload or {}).encode()

        resp = self._open(url, data=data, headers=headers, method=method)
        text = resp.read().decode("utf-8", "replace")

        if text.lstrip().lower().startswith("<!doctype"):
            die("登入狀態失效（拿到登入頁）")
        if getattr(resp, "status", 200) >= 400:
            die(f"{method} {path} → HTTP {resp.status}")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            die(f"{path} 回傳的不是 JSON：{text[:120]}")


# ---------------------------------------------------------------- 小工具

def today():
    return dt.date.today().isoformat()


def month_bounds(month=None):
    if month:
        year, mon = (int(x) for x in month.split("-"))
    else:
        d = dt.date.today()
        year, mon = d.year, d.month
    start = dt.date(year, mon, 1)
    end = (dt.date(year + (mon == 12), mon % 12 + 1, 1)) - dt.timedelta(days=1)
    return start.isoformat(), end.isoformat()


def month_of(date_str):
    return date_str[:7]


# ---------------------------------------------------------------- 指令

def cmd_status(c, args):
    s = c.api("/check/status?date=" + (args.date or today()))
    st = s.get("setting") or {}
    print(f"日期      {args.date or today()}")
    print(f"上班      {s.get('in') or '—'}    下班 {s.get('out') or '—'}")
    if st.get("in_begin"):
        print(f"上班時段  {st['in_begin']}–{st['in_end']}   下班時段 {st['out_begin']}–{st['out_end']}")
    return s


def cmd_punch(c, kind, args):
    date = args.date or today()
    s = c.api(f"/check/status?date={date}")
    if kind == "in" and s.get("in"):
        print(f"今天已經打過上班卡：{s['in']}")
        return
    if kind == "out" and s.get("out"):
        print(f"今天已經打過下班卡：{s['out']}")
        return
    if kind == "out" and not s.get("in"):
        die("今天還沒上班打卡")

    location = args.location or c.cfg.get("inLocation" if kind == "in" else "outLocation") or ""
    label = "上班" if kind == "in" else "下班"

    print(f"準備打{label}卡： {date} {dt.datetime.now():%H:%M} @ {location or '(預設)'}")
    if not args.yes:
        ans = input("確定送出？ (y/N) ").strip().lower()
        if ans not in ("y", "yes"):
            print("已取消。")
            return

    c.api(f"/check/punch-{kind}", "POST", {"location": location, "date": date})
    after = c.api(f"/check/status?date={date}")
    got = after.get("in" if kind == "in" else "out")
    if not got:
        die(f"{label}卡送出後狀態沒更新，請手動確認")
    print(f"✔ {label}打卡完成：{got}")


def fetch_records(c, start, end):
    # 這支 API 會無視 start/end，固定回一大段區間，所以自己篩
    data = c.api(f"/check/records?start={start}&end={end}")
    return [r for r in data.get("records", []) if start <= r["date"] <= end]


def fetch_hours(c, start, end):
    """回傳 [(date, [row...])]，依日期排序。"""
    ov = c.api(f"/check/breakdown/overview?start={start}&end={end}")
    dates = sorted({r["date"] for r in ov.get("records", []) if start <= r["date"] <= end})
    if not dates:
        return []
    recs = c.fetch_many([f"/check/breakdown/records?date={d}" for d in dates])
    return [(d, (r or {}).get("records") or []) for d, r in zip(dates, recs)]


def cmd_records(c, args):
    start, end = month_bounds(args.month)
    rows = fetch_records(c, start, end)
    if not rows:
        print(f"{start} ~ {end} 查無紀錄")
        return
    print("日期        上班    下班    備註")
    for r in rows:
        print(f"{r['date']}  {(r.get('in') or '—'):<6}  {(r.get('out') or '—'):<6}  {r.get('punch_status') or ''}")


def cmd_hours(c, args):
    start, end = month_bounds(args.month)
    days = fetch_hours(c, start, end)
    total = 0.0
    for d, rows in days:
        sub = sum(float(r.get("hours") or 0) for r in rows)
        total += sub
        print(f"{d}  {sub:>5.2f} h")
        for r in rows:
            print(f"          {r.get('project_no','')} {r.get('project_name','')} · {r.get('work') or '未分階段'} {r.get('hours')} h")
    print(f"\n合計 {total:.2f} h（{len(days)} 天）")


def cmd_export(c, args):
    start, end = month_bounds(args.month)
    month = args.month or today()[:7]
    outdir = args.out or "."
    os.makedirs(outdir, exist_ok=True)

    punch_path = os.path.join(outdir, f"punch-{month}.csv")
    rows = fetch_records(c, start, end)
    with open(punch_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["date", "in", "out", "status"])
        for r in rows:
            w.writerow([r["date"], r.get("in") or "", r.get("out") or "", r.get("punch_status") or ""])
    print(f"✔ 打卡紀錄 {len(rows)} 筆 → {punch_path}")

    hours_path = os.path.join(outdir, f"hours-{month}.csv")
    days = fetch_hours(c, start, end)
    n = 0
    with open(hours_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["date", "project_no", "project_name", "accounting_no", "work", "hours"])
        for d, rs in days:
            for r in rs:
                w.writerow([d, r.get("project_no", ""), r.get("project_name", ""),
                            r.get("accounting_no", ""), r.get("work") or "", r.get("hours") or 0])
                n += 1
    print(f"✔ 工時回報 {n} 筆 → {hours_path}")


def cmd_import(c, args):
    """把 CSV 的工時回報寫回去。注意：這是「整天覆蓋」，同一天的舊資料會被取代。"""
    with open(args.file, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        need = {"date", "project_no", "hours"}
        if not need.issubset(set(reader.fieldnames or [])):
            die(f"CSV 至少要有欄位：{', '.join(sorted(need))}")
        rows = list(reader)

    if not rows:
        die("CSV 是空的")

    by_date = {}
    for i, r in enumerate(rows, start=2):
        d = (r["date"] or "").strip()
        try:
            dt.date.fromisoformat(d)
        except ValueError:
            die(f"第 {i} 列的日期格式不對：{d!r}（要 YYYY-MM-DD）")
        try:
            h = float(r["hours"])
        except ValueError:
            die(f"第 {i} 列的時數不是數字：{r['hours']!r}")
        if not (0 < h <= 24):
            die(f"第 {i} 列的時數要在 0–24 之間")
        if not (r["project_no"] or "").strip():
            die(f"第 {i} 列沒有 project_no")

        by_date.setdefault(d, []).append({
            "project_no": r["project_no"].strip(),
            "project_name": (r.get("project_name") or "").strip(),
            "accounting_no": (r.get("accounting_no") or "").strip(),
            "work": (r.get("work") or "").strip() or None,
            "hours": h,
        })

    print(f"要寫入 {len(by_date)} 天、共 {len(rows)} 筆：")
    for d in sorted(by_date):
        old = c.api(f"/check/breakdown/records?date={d}").get("records") or []
        new = by_date[d]
        print(f"  {d}  現有 {len(old)} 筆 → 換成 {len(new)} 筆")
        for r in new:
            print(f"        {r['project_no']} {r['project_name']} · {r['work'] or '未分階段'} {r['hours']} h")

    if args.dry_run:
        print("\n（--dry-run：沒有寫入任何東西）")
        return

    print("\n注意：這是整天覆蓋，該日原有資料會被取代。")
    if not args.yes:
        ans = input("確定要寫入？ (y/N) ").strip().lower()
        if ans not in ("y", "yes"):
            print("已取消。")
            return

    for d in sorted(by_date):
        c.api("/check/breakdown/records", "POST", {"date": d, "payload": by_date[d]})
        after = c.api(f"/check/breakdown/records?date={d}").get("records") or []
        status = "OK" if len(after) == len(by_date[d]) else f"筆數不符（{len(after)}）"
        print(f"  {d} → {status}")
    print("完成。")


# ---------------------------------------------------------------- 進入點

def main():
    p = argparse.ArgumentParser(prog="wl.py", description="差勤系統命令列工具")
    p.add_argument("--config", help="設定檔路徑")
    p.add_argument("--no-cache", action="store_true", help="不用快取的 session，重新登入")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("status", help="今日打卡狀態")
    s.add_argument("--date")

    for name, help_text in (("in", "上班打卡"), ("out", "下班打卡")):
        q = sub.add_parser(name, help=help_text)
        q.add_argument("--date")
        q.add_argument("--location", help="打卡地點代碼")
        q.add_argument("--yes", action="store_true", help="不問確認")

    r = sub.add_parser("records", help="打卡紀錄")
    r.add_argument("--month")

    h = sub.add_parser("hours", help="工時回報")
    h.add_argument("--month")

    e = sub.add_parser("export", help="匯出 CSV")
    e.add_argument("--month")
    e.add_argument("--out", help="輸出目錄（預設目前目錄）")

    i = sub.add_parser("import", help="匯入工時回報 CSV")
    i.add_argument("--file", required=True)
    i.add_argument("--yes", action="store_true")
    i.add_argument("--dry-run", action="store_true")

    args = p.parse_args()
    if not args.cmd:
        p.print_help()
        sys.exit(1)

    c = Client(load_config(args.config))
    c.login(use_cache=not args.no_cache)

    if args.cmd == "status":
        cmd_status(c, args)
    elif args.cmd in ("in", "out"):
        cmd_punch(c, args.cmd, args)
    elif args.cmd == "records":
        cmd_records(c, args)
    elif args.cmd == "hours":
        cmd_hours(c, args)
    elif args.cmd == "export":
        cmd_export(c, args)
    elif args.cmd == "import":
        cmd_import(c, args)


if __name__ == "__main__":
    main()
