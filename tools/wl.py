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
import io
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import MozillaCookieJar

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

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

HERE = os.path.dirname(os.path.abspath(__file__))

SCHEMA = """
CREATE TABLE IF NOT EXISTS punch (
  date       TEXT PRIMARY KEY,
  in_time    TEXT,
  out_time   TEXT,
  in_place   TEXT,
  out_place  TEXT,
  status     TEXT,
  updated_at INTEGER
);

CREATE TABLE IF NOT EXISTS worklog (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  date          TEXT NOT NULL,
  project_no    TEXT NOT NULL,
  project_name  TEXT,
  accounting_no TEXT,
  work          TEXT,
  hours         REAL NOT NULL,
  updated_at    INTEGER
);

CREATE INDEX IF NOT EXISTS idx_worklog_date ON worklog(date);
"""


def db_path():
    """本機資料庫放哪。

    1. 已經有資料的優先（不要因為換了判斷邏輯就換一個空資料庫）
    2. 否則找一個真的寫得進去的目錄
    """
    candidates = [
        os.path.expanduser("~/.local/share/work-log/wl.sqlite3"),
        os.path.join(HERE, ".wl.sqlite3"),
    ]

    def writable(path):
        folder = os.path.dirname(path)
        try:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            probe = os.path.join(folder, ".wl-probe")
            with open(probe, "w"):
                pass
            os.remove(probe)
            return True
        except OSError:
            return False

    # 已經有資料又寫得進去的優先
    for path in candidates:
        if os.path.isfile(path) and os.path.getsize(path) > 0 and writable(path):
            return path
    for path in candidates:
        if writable(path):
            return path
    return candidates[-1]


def db():
    con = sqlite3.connect(db_path())
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def db_save_punch(con, date, in_time=None, out_time=None, in_place=None, out_place=None, status=None):
    now = int(time.time())
    row = con.execute("SELECT * FROM punch WHERE date = ?", (date,)).fetchone()
    if row:
        con.execute(
            "UPDATE punch SET in_time=?, out_time=?, in_place=?, out_place=?, status=?, updated_at=? WHERE date=?",
            (in_time or row["in_time"], out_time or row["out_time"],
             in_place or row["in_place"], out_place or row["out_place"],
             status if status is not None else row["status"], now, date),
        )
    else:
        con.execute(
            "INSERT INTO punch (date, in_time, out_time, in_place, out_place, status, updated_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (date, in_time, out_time, in_place, out_place, status, now),
        )
    con.commit()


def db_save_worklog(con, date, rows):
    """整天覆蓋 —— 跟 API 的語意一致。"""
    now = int(time.time())
    con.execute("DELETE FROM worklog WHERE date = ?", (date,))
    con.executemany(
        "INSERT INTO worklog (date, project_no, project_name, accounting_no, work, hours, updated_at)"
        " VALUES (?,?,?,?,?,?,?)",
        [(date, r.get("project_no") or "", r.get("project_name") or "", r.get("accounting_no") or "",
          r.get("work") or "", float(r.get("hours") or 0), now) for r in rows],
    )
    con.commit()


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

    def _open(self, url, data=None, headers=None, method=None, timeout=30):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("User-Agent", UA)
        req.add_header("Accept-Language", "zh-TW,zh;q=0.9")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            return self.opener.open(req, timeout=timeout)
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

    def api(self, path, method="GET", payload=None, timeout=30):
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

        resp = self._open(url, data=data, headers=headers, method=method, timeout=timeout)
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


def fmt_ts(value):
    """API 的 in/out 是 unix timestamp，轉成本地時間字串。"""
    if not value:
        return None
    if isinstance(value, str):
        return value
    return dt.datetime.fromtimestamp(int(value)).strftime("%H:%M")


def _hm(value, default):
    try:
        h, m = str(value).split(":")
        return dt.time(int(h), int(m))
    except (ValueError, AttributeError):
        return default


def compute_out(clock_in, cfg, day=None):
    """依上班時間推算下班時間。

    午休不計入工時；上班時間不早於 earliestIn（早到也算準時開始）。
    例：08:00 上班、午休 12:00–13:30、工時 8 小時 → 17:30
        07:30 上班 → 一樣 17:30（8 點才開始算）
        08:45 上班 → 18:15
    """
    day = day or dt.date.today()
    work = float(cfg.get("workHours") or 8)
    earliest = _hm(cfg.get("earliestIn"), dt.time(8, 0))
    lunch_s = _hm(cfg.get("lunchStart"), dt.time(12, 0))
    lunch_e = _hm(cfg.get("lunchEnd"), dt.time(13, 30))

    start = max(_hm(clock_in, earliest), earliest)
    at = lambda t: dt.datetime.combine(day, t)
    cursor = at(start)
    remaining = dt.timedelta(hours=work)

    if cursor < at(lunch_s):
        worked = min(remaining, at(lunch_s) - cursor)
        cursor += worked
        remaining -= worked
    if remaining > dt.timedelta(0):
        if cursor < at(lunch_e):
            cursor = at(lunch_e)
        cursor += remaining

    return cursor.replace(second=0, microsecond=0).time()


# ---------------------------------------------------------------- 指令

def cmd_status(c, args):
    s = c.api("/check/status?date=" + (args.date or today()))
    st = s.get("setting") or {}
    print(f"日期      {args.date or today()}")
    print(f"上班      {fmt_ts(s.get('in')) or '—'}    下班 {fmt_ts(s.get('out')) or '—'}")
    if st.get("in_begin"):
        print(f"上班時段  {st['in_begin']}–{st['in_end']}   下班時段 {st['out_begin']}–{st['out_end']}")
    return s


def cmd_punch(c, kind, args):
    date = args.date or today()
    s = c.api(f"/check/status?date={date}")
    if kind == "in" and s.get("in"):
        print(f"今天已經打過上班卡：{fmt_ts(s['in'])}")
        return
    if kind == "out" and s.get("out"):
        print(f"今天已經打過下班卡：{fmt_ts(s['out'])}")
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
    print(f"✔ {label}打卡完成：{fmt_ts(got)}")

    try:
        con = db()
        db_save_punch(con, date, in_time=fmt_ts(after.get("in")), out_time=fmt_ts(after.get("out")),
                      in_place=after.get("in_position"), out_place=after.get("out_position"))
        con.close()
    except sqlite3.Error:
        pass

    if kind == "in":
        est = compute_out(fmt_ts(got), c.cfg, dt.date.fromisoformat(date))
        print(f"   預計下班 {est:%H:%M}")
        print(f"   （設定 auto-out 排程的話，會在 {est:%H:%M} 之後自動打卡）")


def send_notification(title, body):
    """盡量用系統原生通知；不行就印在終端機。"""
    import subprocess

    cmds = []
    if sys.platform == "win32":
        # Windows：用 PowerShell 的氣泡通知（Windows 10/11）
        ps = (
            "[reflection.assembly]::loadwithpartialname('System.Windows.Forms') > $null;"
            "[reflection.assembly]::loadwithpartialname('System.Drawing') > $null;"
            "$n = New-Object System.Windows.Forms.NotifyIcon;"
            "$n.Icon = [System.Drawing.SystemIcons]::Information;"
            "$n.Visible = $true;"
            f"$n.ShowBalloonTip(10000, '{title}', '{body}', 'Info');"
            "Start-Sleep -Seconds 10; $n.Dispose()"
        )
        cmds.append(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps])
    elif sys.platform == "darwin":
        cmds.append(["osascript", "-e",
                     f'display notification "{body}" with title "{title}"'])
    else:
        cmds.append(["notify-send", "-a", "打卡小工具", title, body])

    for cmd in cmds:
        try:
            subprocess.run(cmd, check=True, timeout=15,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, subprocess.SubprocessError):
            continue

    print(f"[通知] {title}：{body}")
    return False


def cmd_notify(c, args):
    """該打下班卡了嗎？是的話跳提醒。給排程用（例如每天 17:30）。"""
    date = args.date or today()
    s = c.api(f"/check/status?date={date}")

    if not s.get("in"):
        print("今天還沒上班打卡，不提醒")
        return
    if s.get("out"):
        print(f"已經打過下班卡：{fmt_ts(s['out'])}")
        return

    target = compute_out(fmt_ts(s["in"]), c.cfg, dt.date.fromisoformat(date))
    now = dt.datetime.now()
    minutes_left = int((dt.datetime.combine(now.date(), target) - now).total_seconds() // 60)

    if minutes_left > args.before and not args.force:
        print(f"還早（預計 {target:%H:%M} 下班，剩 {minutes_left} 分鐘）")
        return

    if minutes_left > 0:
        title = f"再 {minutes_left} 分鐘下班"
        body = f"上班 {fmt_ts(s['in'])}，預計 {target:%H:%M} 下班"
    else:
        title = "可以下班了"
        body = f"上班 {fmt_ts(s['in'])}，已超過預計的 {target:%H:%M}"

    if args.dry_run:
        print(f"（--dry-run）{title}：{body}")
        return

    ok = send_notification(title, body)
    print(("✔ 已送出通知：" if ok else "（沒有原生通知，已印在此）") + f"{title} — {body}")


def cmd_doctor(c, args):
    """檢查環境：會不會跳視窗、幾點會跳。"""
    ok = True

    print(f"Python      {sys.version.split()[0]}  ({sys.platform})")

    # serve.py 有沒有在跑（桌面視窗是它開的）
    port = getattr(args, "port", None) or 8787
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=8) as resp:
            json.loads(resp.read().decode("utf-8", "replace"))
        print(f"serve.py    ✔ 127.0.0.1:{port} 有回應")
    except Exception:  # noqa: BLE001
        ok = False
        print(f"serve.py    ✖ 127.0.0.1:{port} 連不上（自動視窗要它跑著才會跳）")

    try:
        import tkinter
        print(f"tkinter     ✔ Tk {tkinter.TkVersion}")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"tkinter     ✖ {exc}")

    print(f"設定檔      {c.cfg.get('_configPath', '?')}")
    print(f"資料庫      {db_path()}")

    try:
        s = c.api(f"/check/status?date={today()}")
        in_time = fmt_ts(s.get("in"))
        out_time = fmt_ts(s.get("out"))

        if not in_time:
            print("今日打卡    ✖ 還沒上班打卡")
        elif out_time:
            print(f"今日打卡    ✔ 已打下班卡（{out_time}）")
        else:
            target = compute_out(in_time, c.cfg, dt.date.today())
            left = (dt.datetime.combine(dt.date.today(), target) - dt.datetime.now()).total_seconds() / 60
            print(f"今日打卡    上班 {in_time} → 預計 {target:%H:%M} 下班")
            if left > 0:
                print(f"提醒視窗    還要等 {int(left)} 分鐘")
            else:
                print("提醒視窗    時間到了，serve.py 開著的話應該已經跳了")
    except SystemExit:
        ok = False
        print("連線        ✖ 查不到狀態")
    except Exception as exc:  # noqa: BLE001
        ok = False
        print(f"連線        ✖ {exc}")

    marker = os.path.join(os.path.dirname(db_path()), ".popup-shown")
    shown = ""
    if os.path.isfile(marker):
        with open(marker, encoding="utf-8") as f:
            shown = f.read().strip()
    print(f"今天跳過     {'是（' + shown + '）' if shown == today() else '否'}")

    print("\n" + ("環境沒問題" if ok else "有 ✖ 的項目要先處理"))
    return 0 if ok else 1


def cmd_popup(c, args):
    """跳出一個 Windows 視窗（tkinter），到點提醒打下班卡。"""
    try:
        import tkinter as tk
    except ImportError:
        die("這台機器的 Python 沒有 tkinter。Windows 官方安裝通常內建；\n"
            "  Linux 要另外裝（例如 sudo dnf install python3-tk）。")

    date = args.date or today()
    s = c.api(f"/check/status?date={date}")
    in_time = fmt_ts(s.get("in"))
    out_time = fmt_ts(s.get("out"))
    target = compute_out(in_time, c.cfg, dt.date.fromisoformat(date)).strftime("%H:%M") if in_time else None

    root = tk.Tk()
    root.title("可以下班了")
    root.geometry("380x230")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    root.configure(bg="#f5f6f8")

    try:
        root.iconify()
        root.deiconify()
    except tk.TclError:
        pass
    try:
        root.bell()
    except tk.TclError:
        pass

    clock = tk.Label(root, font=("Segoe UI", 34, "bold"), bg="#f5f6f8", fg="#1b2330")
    clock.pack(pady=(16, 0))

    title = tk.Label(root, text="可以下班了", font=("Microsoft JhengHei", 15, "bold"),
                     bg="#f5f6f8", fg="#1b2330")
    title.pack()

    sub_text = ""
    if in_time and target:
        sub_text = f"上班 {in_time}，預計 {target} 下班"
    elif out_time:
        sub_text = f"今天已經打過下班卡 {out_time}"
    sub = tk.Label(root, text=sub_text, font=("Microsoft JhengHei", 10),
                   bg="#f5f6f8", fg="#6b7684")
    sub.pack(pady=(2, 14))

    def tick():
        clock.config(text=dt.datetime.now().strftime("%H:%M:%S"))
        root.after(1000, tick)

    def do_close():
        root.destroy()

    def do_punch():
        btn.config(state="disabled", text="送出中…")
        try:
            cur = c.api(f"/check/status?date={date}")
            if cur.get("out"):
                sub.config(text=f"今天已經打過下班卡 {fmt_ts(cur['out'])}")
                btn.config(text="已打卡")
                root.after(2000, root.destroy)
                return
            location = cur.get("out_position") or c.cfg.get("outLocation") or ""
            c.api("/check/punch-out", "POST", {"location": location, "date": date})
            after = c.api(f"/check/status?date={date}")
            if not after.get("out"):
                raise RuntimeError("送出後狀態沒更新，請手動確認")
            sub.config(text=f"✔ 下班打卡完成 {fmt_ts(after['out'])}")
            btn.config(text="已打卡")
            title.config(text="打卡完成")
            root.after(2000, root.destroy)
        except Exception as exc:  # noqa: BLE001
            sub.config(text=f"失敗：{exc}")
            btn.config(state="normal", text="再試一次")

    row = tk.Frame(root, bg="#f5f6f8")
    row.pack()

    btn = tk.Button(row, text="打下班卡", font=("Microsoft JhengHei", 11, "bold"),
                    bg="#1a7f4b", fg="white", activebackground="#14663c", activeforeground="white",
                    relief="flat", padx=18, pady=9, cursor="hand2", command=do_punch)
    btn.pack(side="left", padx=6)

    if out_time:
        btn.config(state="disabled", text="已打卡")

    tk.Button(row, text="關閉", font=("Microsoft JhengHei", 11),
              bg="#f5f6f8", fg="#1b2330", relief="solid", padx=18, pady=9,
              cursor="hand2", command=do_close).pack(side="left", padx=6)

    tick()
    root.mainloop()


def cmd_auto_out(c, args):
    """到點了就打下班卡；沒上班、已打過、還沒到時間、超過下班時段都不動作。

    設計成可以每 5 分鐘跑一次（cron），靠「狀態」判斷而不是靠排程，
    所以機器睡著、重開、晚點才醒，下次觸發都會補上。
    """
    date = args.date or today()
    s = c.api(f"/check/status?date={date}")

    if not s.get("in"):
        print("今天還沒上班打卡，不動作")
        return
    if s.get("out"):
        print(f"已經打過下班卡：{fmt_ts(s['out'])}")
        return

    target = compute_out(fmt_ts(s["in"]), c.cfg, dt.date.fromisoformat(date))
    deadline = _hm((s.get("setting") or {}).get("out_end"), dt.time(19, 0))
    now = dt.datetime.now()

    print(f"上班 {fmt_ts(s['in'])} → 預計下班 {target:%H:%M}（現在 {now:%H:%M}）")

    if now.time() < target and not args.force:
        left = dt.datetime.combine(now.date(), target) - now
        print(f"還不到時間，剩 {int(left.total_seconds() // 60)} 分鐘")
        return

    if now.time() > deadline and not args.force:
        print(f"已超過下班時段（{deadline:%H:%M}），不自動打卡；請用補打卡申請")
        return

    if args.dry_run:
        print("（--dry-run：沒有送出）")
        return

    location = s.get("out_position") or c.cfg.get("outLocation") or ""
    c.api("/check/punch-out", "POST", {"location": location, "date": date})
    after = c.api(f"/check/status?date={date}")
    if not after.get("out"):
        die("下班卡送出後狀態沒更新，請手動確認")
    try:
        con = db()
        db_save_punch(con, date, in_time=fmt_ts(after.get("in")), out_time=fmt_ts(after.get("out")),
                      in_place=after.get("in_position"), out_place=after.get("out_position"))
        con.close()
    except sqlite3.Error:
        pass
    print(f"✔ 下班打卡完成：{fmt_ts(after['out'])}")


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


def export_from_db(start, end, args):
    month = args.month or start[:7]
    outdir = args.out or "."
    os.makedirs(outdir, exist_ok=True)
    con = db()

    punch_path = os.path.join(outdir, f"punch-{month}.csv")
    rows = con.execute("SELECT * FROM punch WHERE date BETWEEN ? AND ? ORDER BY date", (start, end)).fetchall()
    with open(punch_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["date", "in", "out", "status"])
        for r in rows:
            w.writerow([r["date"], r["in_time"] or "", r["out_time"] or "", r["status"] or ""])
    print(f"✔ 打卡紀錄 {len(rows)} 筆 → {punch_path}")

    hours_path = os.path.join(outdir, f"hours-{month}.csv")
    rows = con.execute("SELECT * FROM worklog WHERE date BETWEEN ? AND ? ORDER BY date, id", (start, end)).fetchall()
    with open(hours_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["date", "project_no", "project_name", "accounting_no", "work", "hours"])
        for r in rows:
            w.writerow([r["date"], r["project_no"], r["project_name"], r["accounting_no"], r["work"], r["hours"]])
    print(f"✔ 工時回報 {len(rows)} 筆 → {hours_path}")
    con.close()


def sync_month(c, start, end):
    """把某個月的打卡與工時抓下來存進資料庫，回傳統計。"""
    con = db()
    rows = fetch_records(c, start, end)
    for r in rows:
        db_save_punch(con, r["date"], in_time=r.get("in"), out_time=r.get("out"),
                      in_place=r.get("in_position"), out_place=r.get("out_position"),
                      status=r.get("punch_status") or "")

    days = fetch_hours(c, start, end)
    for d, rs in days:
        db_save_worklog(con, d, rs)

    n_work = con.execute("SELECT COUNT(*) FROM worklog WHERE date BETWEEN ? AND ?", (start, end)).fetchone()[0]
    total = con.execute("SELECT COALESCE(SUM(hours),0) FROM worklog WHERE date BETWEEN ? AND ?",
                        (start, end)).fetchone()[0]
    n_punch = con.execute("SELECT COUNT(*) FROM punch WHERE date BETWEEN ? AND ?", (start, end)).fetchone()[0]
    con.close()
    return {"start": start, "end": end, "punch": n_punch, "worklog": n_work, "total": round(float(total), 2)}


def read_history(start, end):
    """從資料庫組出某個月的紀錄。"""
    con = db()
    punch = {r["date"]: r for r in con.execute(
        "SELECT * FROM punch WHERE date BETWEEN ? AND ? ORDER BY date", (start, end))}
    work = {}
    for r in con.execute("SELECT * FROM worklog WHERE date BETWEEN ? AND ? ORDER BY date, id", (start, end)):
        work.setdefault(r["date"], []).append(dict(r))

    days = []
    for date in sorted(set(punch) | set(work)):
        p = punch.get(date)
        rows = work.get(date, [])
        days.append({
            "date": date,
            "in": (p["in_time"] if p else "") or "",
            "out": (p["out_time"] if p else "") or "",
            "status": (p["status"] if p else "") or "",
            "hours": round(sum(r["hours"] for r in rows), 2),
            "count": len(rows),
            "projects": [{
                "project_no": r["project_no"],
                "project_name": r["project_name"] or "",
                "work": r["work"] or "",
                "hours": r["hours"],
            } for r in rows],
        })

    by_project = {}
    for rows in work.values():
        for r in rows:
            key = r["project_no"]
            cur = by_project.setdefault(key, {
                "project_no": key, "project_name": r["project_name"] or "",
                "hours": 0.0, "count": 0, "first": r["date"], "last": r["date"],
            })
            cur["hours"] = round(cur["hours"] + r["hours"], 2)
            cur["count"] += 1
            cur["first"] = min(cur["first"], r["date"])
            cur["last"] = max(cur["last"], r["date"])

    con.close()
    return {
        # 回傳實際有資料的範圍（不是查詢範圍），前端顯示年份才不會誤判
        "start": days[0]["date"] if days else start,
        "end": days[-1]["date"] if days else end,
        "days": days,
        "total": round(sum(d["hours"] for d in days), 2),
        "projects": sorted(by_project.values(), key=lambda x: x["hours"], reverse=True),
    }


def sync_range(c, start=None, end=None):
    """把指定區間的打卡與工時抓下來。

    start 不給就盡量往前抓。打卡一次就回傳整個區間；工時得一天一天抓，
    所以範圍越大越慢（全部約 5 分鐘）。
    """
    end = end or today()
    con = db()

    # 一次抓很多年會回傳幾 MB、要 20–30 秒；範圍拉太前面伺服器會直接 500，
    # 所以從近的往回試，第一個成功的就用（回傳區間本來就會往前後各延伸約兩個月）。
    rec = None
    for st in ([start] if start else ["2015-01-01", "2019-01-01", "2022-01-01", "2025-01-01"]):
        try:
            rec = c.api(f"/check/records?start={st}&end={end}", timeout=180)
            break
        except SystemExit:
            print(f"  從 {st} 抓不到（伺服器回錯誤），換下一個範圍", flush=True)
    if rec is None:
        die("打卡紀錄抓不到，請稍後再試")

    # 系統會替「很久以前」的每個上班日產生空白列，只留真的有打卡或請假的
    rows = [
        r for r in rec.get("records", [])
        if r["date"] <= end and (not start or r["date"] >= start)
        and (r.get("in") or r.get("out") or (r.get("punch_status") or "") not in ("", "缺勤"))
    ]
    now = int(time.time())
    con.executemany(
        "INSERT OR REPLACE INTO punch (date, in_time, out_time, in_place, out_place, status, updated_at)"
        " VALUES (?,?,?,?,?,?,?)",
        [(r["date"], r.get("in"), r.get("out"), r.get("in_position"), r.get("out_position"),
          r.get("punch_status") or "", now) for r in rows],
    )
    con.commit()
    print(f"  打卡 {len(rows)} 天", flush=True)

    ov_start = start or "2000-01-01"
    ov = c.api(f"/check/breakdown/overview?start={ov_start}&end={end}", timeout=180)
    dates = sorted({r["date"] for r in ov.get("records", [])
                    if r["date"] <= end and (not start or r["date"] >= start)})
    print(f"  工時 {len(dates)} 天，抓取中…", flush=True)

    done = 0
    for i in range(0, len(dates), 50):
        chunk = dates[i:i + 50]
        recs = c.fetch_many([f"/check/breakdown/records?date={d}" for d in chunk])
        flat = []
        for d, rec in zip(chunk, recs):
            flat += [(d, r.get("project_no") or "", r.get("project_name") or "",
                      r.get("accounting_no") or "", r.get("work") or "",
                      float(r.get("hours") or 0), now) for r in (rec or {}).get("records") or []]
        con.execute(f"DELETE FROM worklog WHERE date IN ({','.join('?' * len(chunk))})", chunk)
        con.executemany(
            "INSERT INTO worklog (date, project_no, project_name, accounting_no, work, hours, updated_at)"
            " VALUES (?,?,?,?,?,?,?)", flat)
        con.commit()
        done += len(chunk)
        print(f"    {done}/{len(dates)}", flush=True) if done % 100 == 0 else None

    lo = start or "2000-01-01"
    p = con.execute("SELECT COUNT(*) FROM punch WHERE date BETWEEN ? AND ?", (lo, end)).fetchone()[0]
    w = con.execute("SELECT COUNT(*) FROM worklog WHERE date BETWEEN ? AND ?", (lo, end)).fetchone()[0]
    total = con.execute("SELECT COALESCE(SUM(hours),0) FROM worklog WHERE date BETWEEN ? AND ?",
                        (lo, end)).fetchone()[0]
    con.close()
    return {"punch": p, "worklog": w, "total": round(float(total), 2)}


def cmd_sync(c, args):
    if args.all or args.from_date:
        start = args.from_date
        label = f"{start} ~ {args.to or today()}" if start else "全部"
        print(f"同步 {label}…", flush=True)
        r = sync_range(c, start, args.to)
        print(f"✔ 完成：打卡 {r['punch']} 天、工時 {r['worklog']} 筆（累計 {r['total']:g} h）")
        print(f"  資料庫：{db_path()}")
        return

    start, end = month_bounds(args.month)
    r = sync_month(c, start, end)
    print(f"✔ {r['start']} ~ {r['end']}：打卡 {r['punch']} 天、工時 {r['worklog']} 筆（{r['total']:g} h）")
    print(f"  資料庫：{db_path()}")


def cmd_history(c, args):
    start, end = month_bounds(args.month)
    h = read_history(start, end)

    if not h["days"]:
        print(f"資料庫沒有 {start} ~ {end} 的資料。先跑：python3 tools/wl.py sync --month {start[:7]}")
        return

    print("日期        上班    下班    工時   備註")
    for d in h["days"]:
        print(f"{d['date']}  {(d['in'] or '—'):<6}  {(d['out'] or '—'):<6}  {d['hours']:>5.2f}  {d['status']}")
    print(f"\n合計 {h['total']:.2f} h")


def cmd_db(c, args):
    con = db()
    p = con.execute("SELECT COUNT(*) n, MIN(date) a, MAX(date) b FROM punch").fetchone()
    w = con.execute("SELECT COUNT(*) n, MIN(date) a, MAX(date) b FROM worklog").fetchone()
    total = con.execute("SELECT COALESCE(SUM(hours),0) FROM worklog").fetchone()[0]
    con.close()
    print(f"資料庫 {db_path()}")
    print(f"打卡 {p['n']} 筆" + (f"（{p['a']} ~ {p['b']}）" if p["n"] else ""))
    print(f"工時 {w['n']} 筆" + (f"（{w['a']} ~ {w['b']}）" if w["n"] else "") + f"，累計 {total:g} h")


def _cell_width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(text))


def csv_text(kind, start, end):
    """回傳 CSV 字串（含 BOM，Excel 開不會亂碼）。"""
    con = db()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")

    if kind == "hours":
        w.writerow(["date", "project_no", "project_name", "accounting_no", "work", "hours"])
        for r in con.execute(
                "SELECT * FROM worklog WHERE date BETWEEN ? AND ? ORDER BY date, id", (start, end)):
            w.writerow([r["date"], r["project_no"], r["project_name"] or "",
                        r["accounting_no"] or "", r["work"] or "", r["hours"]])
    else:
        w.writerow(["date", "in", "out", "status"])
        for r in con.execute(
                "SELECT * FROM punch WHERE date BETWEEN ? AND ? ORDER BY date", (start, end)):
            w.writerow([r["date"], r["in_time"] or "", r["out_time"] or "", r["status"] or ""])

    con.close()
    return "\ufeff" + buf.getvalue()


def backup_bytes():
    """整份資料庫的位元組，用來備份。"""
    path = db_path()
    con = sqlite3.connect(path)
    try:
        return con.serialize()
    except AttributeError:
        # 舊版 Python 沒有 serialize()，直接讀檔
        con.close()
        with open(path, "rb") as f:
            return f.read()
    finally:
        try:
            con.close()
        except sqlite3.Error:
            pass


def cmd_prune(args):
    """刪掉某個日期之前的資料。刪之前會先備份。"""
    before = args.before
    try:
        dt.date.fromisoformat(before)
    except ValueError:
        die(f"日期格式不對：{before!r}（要 YYYY-MM-DD）")

    con = db()
    n_punch = con.execute("SELECT COUNT(*) FROM punch WHERE date < ?", (before,)).fetchone()[0]
    n_work = con.execute("SELECT COUNT(*) FROM worklog WHERE date < ?", (before,)).fetchone()[0]

    print(f"刪除 {before} 之前的資料：打卡 {n_punch} 筆、工時 {n_work} 筆")

    if not n_punch and not n_work:
        con.close()
        print("沒有東西要刪。")
        return

    if args.dry_run:
        con.close()
        print("（--dry-run：沒有刪除任何東西）")
        return

    if not args.yes:
        answer = input("確定刪除？ (y/N) ").strip().lower()
        if answer not in ("y", "yes"):
            con.close()
            print("已取消。")
            return

    path = db_path()
    if os.path.isfile(path):
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = f"{path}.bak-{stamp}"
        with open(path, "rb") as src, open(backup, "wb") as dst:
            dst.write(src.read())
        print(f"已備份：{backup}")

    con.execute("DELETE FROM punch WHERE date < ?", (before,))
    con.execute("DELETE FROM worklog WHERE date < ?", (before,))
    con.commit()
    left = con.execute("SELECT MIN(date) FROM punch").fetchone()[0]
    con.close()
    print(f"✔ 完成。現在最早的打卡是 {left}")


def cmd_query(args):
    """直接對本機資料庫跑 SELECT（不用登入、不用 sqlite3 命令列）。"""
    sql = (args.sql or "").strip().rstrip(";")
    if not sql:
        die("要給一段 SQL")
    if not sql.lower().startswith(("select", "with", "pragma")):
        die("只接受 SELECT / WITH / PRAGMA（避免誤改資料）")

    con = db()
    try:
        cur = con.execute(sql)
    except sqlite3.Error as exc:
        con.close()
        die(f"SQL 錯誤：{exc}")

    if cur.description is None:
        con.close()
        die("這段 SQL 沒有回傳資料")
    cols = [d[0] for d in cur.description]
    rows = cur.fetchmany(args.limit)
    con.close()

    if not rows:
        print("（沒有資料）")
        return

    table = [cols] + [[("" if v is None else v) for v in r] for r in rows]
    widths = [max(_cell_width(row[i]) for row in table) for i in range(len(cols))]

    def line(cells):
        return "  ".join(str(c) + " " * (widths[i] - _cell_width(c)) for i, c in enumerate(cells))

    print(line(cols))
    print("  ".join("-" * w for w in widths))
    for r in table[1:]:
        print(line(r))
    print(f"\n{len(rows)} 列" + (f"（最多顯示 {args.limit} 列，用 --limit 調整）" if len(rows) == args.limit else ""))


def cmd_export(c, args):
    start, end = month_bounds(args.month)
    if args.from_db:
        return export_from_db(start, end, args)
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
        try:
            con = db()
            db_save_worklog(con, d, after)
            con.close()
        except sqlite3.Error:
            pass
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

    dc = sub.add_parser("doctor", help="檢查下班提醒會不會正常跳")
    dc.add_argument("--port", type=int, default=8787)

    pp = sub.add_parser("popup", help="跳出桌面提醒視窗（tkinter）")
    pp.add_argument("--date")

    n = sub.add_parser("notify", help="該下班時跳系統通知（給排程用）")
    n.add_argument("--date")
    n.add_argument("--before", type=int, default=0, help="提前幾分鐘提醒（預設 0）")
    n.add_argument("--force", action="store_true")
    n.add_argument("--dry-run", action="store_true")

    a = sub.add_parser("auto-out", help="到下班時間就自動打下班卡（給排程用）")
    a.add_argument("--date")
    a.add_argument("--force", action="store_true", help="不管時間，直接打")
    a.add_argument("--dry-run", action="store_true", help="只顯示會做什麼")

    r = sub.add_parser("records", help="打卡紀錄")
    r.add_argument("--month")

    h = sub.add_parser("hours", help="工時回報")
    h.add_argument("--month")

    e = sub.add_parser("export", help="匯出 CSV")
    e.add_argument("--month")
    e.add_argument("--out", help="輸出目錄（預設目前目錄）")
    e.add_argument("--from-db", action="store_true", help="從本機資料庫匯出（不連線）")

    sy = sub.add_parser("sync", help="把資料抓進本機資料庫")
    sy.add_argument("--month")
    sy.add_argument("--all", action="store_true", help="全部歷史資料（會跑幾分鐘）")
    sy.add_argument("--from", dest="from_date", metavar="YYYY-MM-DD", help="從這一天開始同步")
    sy.add_argument("--to", metavar="YYYY-MM-DD", help="同步到這一天（預設今天）")

    hi = sub.add_parser("history", help="查本機資料庫（不用登入）")
    hi.add_argument("--month")

    sub.add_parser("db", help="本機資料庫概況")

    pr = sub.add_parser("prune", help="刪掉某個日期之前的資料")
    pr.add_argument("--before", required=True, metavar="YYYY-MM-DD")
    pr.add_argument("--yes", action="store_true")
    pr.add_argument("--dry-run", action="store_true")

    q = sub.add_parser("query", help="直接查本機資料庫（SQL）")
    q.add_argument("sql", help="SELECT ... ")
    q.add_argument("--limit", type=int, default=200)

    i = sub.add_parser("import", help="匯入工時回報 CSV")
    i.add_argument("--file", required=True)
    i.add_argument("--yes", action="store_true")
    i.add_argument("--dry-run", action="store_true")

    args = p.parse_args()
    if not args.cmd:
        p.print_help()
        sys.exit(1)

    if args.cmd == "query":
        return cmd_query(args)
    if args.cmd == "prune":
        return cmd_prune(args)

    if args.cmd in ("history", "db") or (args.cmd == "export" and args.from_db):
        # 這幾個只讀本機資料庫，不需要連線
        args.cmd = {"history": "history", "db": "db", "export": "export"}[args.cmd]
        if args.cmd == "history":
            return cmd_history(None, args)
        if args.cmd == "db":
            return cmd_db(None, args)
        return cmd_export(None, args)

    c = Client(load_config(args.config))
    c.login(use_cache=not args.no_cache)

    if args.cmd == "status":
        cmd_status(c, args)
    elif args.cmd in ("in", "out"):
        cmd_punch(c, args.cmd, args)
    elif args.cmd == "doctor":
        sys.exit(cmd_doctor(c, args))
    elif args.cmd == "popup":
        cmd_popup(c, args)
    elif args.cmd == "notify":
        cmd_notify(c, args)
    elif args.cmd == "auto-out":
        cmd_auto_out(c, args)
    elif args.cmd == "records":
        cmd_records(c, args)
    elif args.cmd == "hours":
        cmd_hours(c, args)
    elif args.cmd == "export":
        cmd_export(c, args)
    elif args.cmd == "sync":
        cmd_sync(c, args)
    elif args.cmd == "import":
        cmd_import(c, args)


if __name__ == "__main__":
    main()
