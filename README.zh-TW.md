# 打卡小工具

> 🌐 [English](README.md) | 繁體中文

公司差勤系統的**出勤打卡**與**工時回報**，用一支 Python 腳本搞定：
有網頁介面、有指令列、可以排程自動打卡，也能匯出匯入 CSV。

只用標準函式庫，不需要 `pip install` 任何東西。

![介面](screenshot.png)

## 特色

| 功能 | 說明 |
|---|---|
| 打卡防誤觸 | 按住 1.2 秒才送出，已打過的按鈕會鎖住 |
| 下班提醒 | 倒數到 0 跳桌面通知；可勾選「到點自動打下班卡」 |
| 專案計時 | 輸入幾個字就篩選專案（**最近用過的自動排最前面**）→ 計時 → 結束自動算時數（**會扣掉午休**）→ 開始/結束時間還能改，改了就重算 → 寫入工時回報 |
| 今日工時回報 | 列出今天每一筆與合計；按「編輯」可以改專案、階段、時數，或刪除、手動新增 |
| 請假標記 | 紀錄頁的工時明細與每日檢視都有「備註」欄，顯示請假／早退；沒有工時的請假日也留一列 |
| 本月工時 | 每日小計 + 總計，可收合 |
| 本月打卡紀錄 | 可收合 |
| 假勤 | 特休時數、待簽核張數，附補打卡連結 |
| 外觀 | 跟隨系統／亮／暗，主色與副色可自訂 |

![專案篩選](screenshot-pick.png)

![外觀設定](screenshot-theme.png)

## 怎麼運作

```
瀏覽器 ──→ 127.0.0.1:8787（serve.py）──→ 差勤系統
```

瀏覽器只跟本機講話，由 Python 替你去登入、呼叫 API，所以沒有 CORS 問題，
帳密也只留在這台電腦上。

## 快速開始

```bash
python3 tools/wl.py status
python3 tools/wl.py in --yes        # 給排程用
python3 tools/wl.py out --yes
```

### 安裝

1. 確認有 Python：`python3 --version`（Windows 用 `py --version`）｜需要 3.8 以上
2. 把 `tools/wl.py` 放到想放的位置（**單一檔案就夠**，不用整個 repo）
3. 建設定檔，放在下列任一位置（腳本會依序找）：

   ```
   ./config.json
   ./_local/config.json
   腳本旁邊的 config.json
   腳本上層的 _local/config.json
   ~/.config/work-log/config.json
   ```

   ```json
   {
     "username": "帳號",
     "password": "密碼",
     "ssoOrigin": "https://<SSO 網域>",
     "appOrigin": "https://<差勤系統網域>",
     "loginPath": "/<登入頁路徑>"
   }
   ```

4. `python3 tools/wl.py status` 看到打卡狀態就成功了

第一次登入約 10 秒，之後會用快取的 session，約 2 秒。

排程（Linux / macOS）：

```cron
0 8  * * 1-5 cd ~/work-log && python3 tools/wl.py in  --yes >> /tmp/wl.log 2>&1
0 18 * * 1-5 cd ~/work-log && python3 tools/wl.py out --yes >> /tmp/wl.log 2>&1
```

Windows 就用內建的「工作排程器」，動作填 `python`、引數填 `tools\wl.py in --yes`。

> 電腦要在那個時間是開著、連得上系統（需要 VPN 的話 VPN 也要通），否則不會成功。

### 網頁介面

不想打指令的話，Python 版也能開一個網頁：

```bash
python3 tools/serve.py        # → http://127.0.0.1:8787
```

畫面就是上面那張圖，按鈕會即時反映狀態。
一樣只綁 127.0.0.1，關掉終端機就結束。

打完上班卡後，「下班打卡」按鈕下面會出現倒數（`17:33 · 還有 3:06:46`），
到點變成「可以下班了」。下班時間由伺服器用同一套工時規則算，前端只負責倒數。

最下面有「歷史紀錄（本機資料庫）」：選月份、按「同步」把資料抓進資料庫，
就會列出每天的上下班、工時、備註、合計，以及各專案累計。讀的是本機資料庫，
所以就算連不上系統也看得到。

## 提醒 / 自動打下班卡

有三種方式，可以只用一種也可以疊起來：

| 方式 | 條件 | 說明 |
|---|---|---|
| 畫面倒數 | 頁面開著 | 下班打卡鈕底下顯示「還有 3:06:46」，到點變「可以下班了」 |
| 系統通知 | 頁面開著 | 到點跳桌面通知（要先按一次「開啟通知」給權限） |
| 桌面提示視窗 | `serve.py` 跑著 | 真的 Windows 視窗，有「打下班卡」和「關閉」 |
| `doctor` | — | 印出 tkinter 是否可用、今天幾點會跳 |
| 自動打卡 | 頁面開著 + 勾選 | 到點自己打下班卡 |
| `auto-out` 排程 | 不用開頁面 | 伺服器端定時檢查，最可靠 |

桌面提示視窗是用標準庫 `tkinter` 畫的真的作業系統視窗，由 `serve.py` 在下班時間到了之後跳一次
（一天一次，只要 `serve.py` 開著）。也可以手動開：

```bash
python3 tools/wl.py popup
```

Windows 的官方 Python 內建 tkinter；Linux 要另外裝（例如 `python3-tk`）。

**怎麼確認會不會跳**

```bash
python3 tools/wl.py doctor   # tkinter 有沒有？今天幾點會跳？
python3 tools/wl.py popup    # 馬上跳一次看看
```

自動的那個要 `serve.py` 開著；啟動時會印一行，跳視窗時再印一行。
視窗程序的錯誤寫在資料庫旁邊的 `popup.log`，watcher 自己的紀錄在 `watch.log`。

頁面裡的對話框和作業系統視窗是兩件事：對話框是網頁倒數的一部分，視窗是 `serve.py` 開的。
只看得到對話框，通常是 `serve.py` 沒跑、連不上系統、或它自己的 session 過期了
（現在過期會自動重新登入）。

不想等到下班時間的話：設定檔暫時加 `"workHours": 0.1`，刪掉資料庫旁邊的 `.popup-shown`，
重開 `serve.py`，一分鐘內就該跳。

「到點自動打下班卡」只會在**你真的看著它跨過那個時間**時觸發。如果你 22:00 才開頁面，
它只會顯示「可以下班了」，不會補打——避免半夜突然冒出一筆下班卡。

要真的不靠瀏覽器，用 `auto-out`（見下一節）。

### 命令列的提醒

```bash
python3 tools/wl.py notify                # 到點了就跳系統通知
python3 tools/wl.py notify --before 10    # 提前 10 分鐘
python3 tools/wl.py notify --dry-run
```

Linux 用 `notify-send`、macOS 用 `osascript`、Windows 用 PowerShell 的氣泡通知；
都沒有時就印在終端機。

排程範例（每天 17:25 提醒，17:30 才真的打）：

```cron
25 17 * * 1-5 cd ~/work-log && python3 tools/wl.py notify --force >> /tmp/wl.log 2>&1
30 17 * * 1-5 cd ~/work-log && python3 tools/wl.py auto-out >> /tmp/wl.log 2>&1
```

## 自動下班

打完上班卡之後，不想再記得出門前要打下班卡：

```bash
python3 tools/wl.py auto-out            # 到點了才打，沒到就不動
python3 tools/wl.py auto-out --dry-run  # 只看會做什麼
```

排程每 5 分鐘跑一次就好（不是動態排程，是靠狀態判斷，所以機器睡著、重開、
晚點才醒，下次觸發都會補上）：

```cron
*/5 * * * * cd ~/work-log && python3 tools/wl.py auto-out >> /tmp/wl-out.log 2>&1
```

它會自己判斷：沒上班卡 → 不動；已打過 → 不動；還沒到時間 → 不動。
超過下班時段（系統設定的 `out_end`，通常是 19:00）也不打卡，請改用補打卡申請。

**沒有 cron 的機器**（例如 Fedora 預設沒裝 cronie）可以用 systemd 使用者計時器，
不需要 root：

```bash
bash deploy/install.sh
systemctl --user list-timers wl-out.timer    # 看下次執行時間
journalctl --user -u wl-out.service -n 20   # 看執行記錄
```

Windows 就用內建的「工作排程器」，動作填 `python`、引數填 `tools\wl.py auto-out`。

### 專案計時怎麼算時數

碼表會扣掉跟午休重疊的部分。例如 09:12 開始、13:37 結束：

```
原始 4.42 h − 午休 1.50 h = 2.92 h → 四捨五入到 3 h
```

計時中會即時顯示「實計 X h」。結束後可以改**開始／結束時間**（例如忘了按開始），
一改就依新時間重算時數與午休扣除；也可以直接改「要寫入的時數」硬蓋過去。
午休時段跟 `compute_out` 共用同一組設定（`lunchStart` / `lunchEnd`）。

### 下班時間怎麼算

午休不計入工時，而且**早到不算**（8 點才開始算）：

| 上班打卡 | 下班時間 |
|---|---|
| 07:30（早到） | 17:30 |
| 08:00 | 17:30 |
| 08:45 | 18:15 |
| 11:00 | 20:30（跨午休） |
| 13:30 | 21:30 |

規則可以在設定檔調：

```json
{
  "workHours": 8,
  "earliestIn": "08:00",
  "lunchStart": "12:00",
  "lunchEnd": "13:30"
}
```

## 本機資料庫

打卡與工時會存一份在本機（SQLite，Python 內建，不用裝東西）：

```bash
python3 tools/wl.py sync --month 2026-11   # 把某個月抓下來存檔
python3 tools/wl.py history                # 查詢（不用登入、不用連線）
python3 tools/wl.py db                     # 資料庫概況
python3 tools/wl.py export --from-db --month 2026-11 --out ./export
```

`history` 完全離線，所以系統連不上、或你放假想查資料都還在。
打卡、匯入工時、網頁介面操作，都會順手寫進資料庫，不用特別記得 sync。

### 自己下 SQL

不用裝 `sqlite3` 命令列工具，內建就有：

```bash
python3 tools/wl.py query "SELECT date, in_time, out_time FROM punch ORDER BY date DESC LIMIT 5"
```

會排版成表格（中文對齊有處理），只接受 `SELECT`／`WITH`／`PRAGMA`，不會誤改資料。

幾個常用的：

```sql
-- 每月總時數
SELECT substr(date,1,7) AS 月份, COUNT(DISTINCT date) AS 天數, SUM(hours) AS 時數
FROM worklog GROUP BY 1 ORDER BY 1;

-- 每個專案累計
SELECT project_no AS 專案, project_name AS 名稱, COUNT(*) AS 筆數, SUM(hours) AS 時數
FROM worklog GROUP BY 1,2 ORDER BY 時數 DESC;

-- 有上班沒下班的日子
SELECT date FROM punch WHERE in_time IS NOT NULL AND out_time IS NULL;

-- 最晚下班的前 5 天
SELECT date, out_time FROM punch WHERE out_time IS NOT NULL ORDER BY out_time DESC LIMIT 5;

-- 平均上班時間
SELECT ROUND(AVG(strftime('%s', '1970-01-01 ' || in_time) % 86400) / 60) AS 平均分鐘
FROM punch WHERE in_time IS NOT NULL;
```

資料表只有兩張：

| 表 | 欄位 |
|---|---|
| `punch` | `date`, `in_time`, `out_time`, `in_place`, `out_place`, `status` |
| `worklog` | `id`, `date`, `project_no`, `project_name`, `accounting_no`, `work`, `hours` |

資料庫位置：`~/.local/share/work-log/wl.sqlite3`
（家目錄不能寫時會放在程式旁邊的 `.wl.sqlite3`）

## 匯出 / 匯入

```bash
python3 tools/wl.py export --month 2026-11 --out ./export
# → punch-2026-11.csv（打卡：日期/上班/下班/備註）
# → hours-2026-11.csv（工時：日期/專案/階段/時數）

python3 tools/wl.py import --file hours.csv --dry-run   # 先看會發生什麼
python3 tools/wl.py import --file hours.csv --yes
```

| | 讀取 | 寫入 |
|---|---|---|
| 打卡紀錄 | ✅ | ❌ 只能走補打卡申請 |
| 工時回報 | ✅ | ✅ **整天覆蓋** |

匯入是「那一天的全部列一起換掉」，不是附加。所以 CSV 裡同一天要把所有列都列出來。

## 它打的 API

| 動作 | API |
|---|---|
| 今日狀態 | `GET /check/status?date=YYYY-MM-DD` |
| 上班／下班 | `POST /check/punch-in` · `POST /check/punch-out` |
| 打卡紀錄 | `GET /check/records?start=&end=` |
| 工時回報 | `GET` / `POST /check/breakdown/records` |
| 專案清單 | `GET /check/breakdown/autocomplete?q=&c=project_no` |
| 工時總覽 | `GET /check/breakdown/overview?start=&end=` |
| 補打卡 | `POST /api/attendance/apply-punch` |

## 開發筆記

- `serve.py` 與 `wl.py` 共用 `Client`，改登入或 API 只要改 `wl.py` 一處。
- Python 的 cookie jar 不是執行緒安全的，所以登入後把 cookie 快照成字串，
  每個請求自己帶——這樣才能併發抓 19 天的工時（46 秒 → 9 秒）。
- 改 `tools/ui.html` 之後重開 `serve.py` 就會生效（HTML 是啟動時讀的）。

## 打錯卡

前台沒有「修改已打卡紀錄」的功能，只有**補打卡申請**（填時段、地點、簽核人、原因，走簽核）。
所以按鈕做成「長按 1.2 秒」。

## 踩到的雷

- `/check/records` 會**無視** `start`／`end`，固定回傳一段很長的區間（含未來日期的「缺勤」），一定要自己篩日期。
- `/check/breakdown/overview` 只回「有填過的日期」，**沒有時數**；算總計得一天一天抓 `records`。
- 工時回報的寫入是**整批覆蓋**：送出時要把當天既有的所有列一起送回去，只送新的一列會洗掉其他列。
- 專案使用紀錄沒有 API，是由本月每日 `records` 反推的。
- cookie jar 裡有兩份同名的 `XSRF-TOKEN`（SSO 一份、差勤系統一份），抓錯那份會拿到 419。
- 每個 API 請求要 1.5–2 秒，登入要 6 個來回，所以第一次啟動約 10 秒。之後用快取的 session 約 2 秒。

## 檔案

```
tools/wl.py      指令列：打卡、自動下班、紀錄、同步、匯出、匯入
tools/serve.py   本機網頁介面
tools/ui.html    介面本體
screenshot*.png  README 用的截圖
```

本機資料庫 `~/.local/share/work-log/wl.sqlite3` 不在 repo 裡。

## 紀錄分頁

網頁介面上方有「打卡 / 紀錄」兩個分頁。紀錄頁像試算表：

- **每日 / 工時明細 / 專案** 三種檢視
- 「專案」檢視先列出每個專案的筆數、時數、首次與最後日期（可排序），
  上方選單選定專案後，就只列該專案的每一筆（日期、階段、時數）
- **範圍**：`本月` / `今年` / `全部`，也可以自己填起訖日期
- **點欄位標題排序**（再點一次反向）
- **欄位可勾選顯示/隱藏**（「欄位」那顆按鈕）
- 按「同步」抓所選範圍（超過 4 個月請用指令列）
- **匯出 CSV**：把目前範圍下載成兩個檔（打卡、工時），UTF-8 BOM，Excel 直接開
- **備份資料庫**：下載整份 `.sqlite3`（含所有歷史）
- 下方是合計與各專案累計（只列前 12 名）

「全部」目前是 1212 天、78 個專案，一次載完約 260 KB，瀏覽器直接排沒問題。
跨年份時日期會顯示完整 `2022-01-03`，避免和同月同日混淆。

讀的是本機資料庫，所以斷網也看得到。

## 同步歷史資料

```bash
python3 tools/wl.py sync --all                    # 全部抓一次（幾分鐘）
python3 tools/wl.py sync --from 2022-03-01        # 指定起日
python3 tools/wl.py sync --from 2026-01-01 --to 2026-06-30
python3 tools/wl.py sync --month 2026-10
```

`--all` 會把系統裡看得到的全部抓下來（目前 2022-01 起的打卡與工時，約 1200 天）。
**只跑一次就好**，之後每天的自動同步會補新的：

```bash
bash deploy/install.sh     # 同時裝 wl-out.timer 與 wl-sync.timer
```

`wl-sync.timer` 每天 20:00 把當月資料同步進資料庫。

## Windows

指令一樣，差別只在 Python 的執行檔叫 `py` 或 `python`，路徑用反斜線：

```bat
py tools\wl.py status
py tools\wl.py in --yes
py tools\serve.py
```

或直接雙擊 **`deploy\serve.bat`** —— 會自己找 `py` / `python`、切到 UTF-8、
從正確的資料夾啟動。

設定檔放 `%USERPROFILE%\.config\work-log\config.json`（或 `tools\` 旁邊）。
資料庫在 `%USERPROFILE%\.local\share\work-log\wl.sqlite3`。

**排程要用「工作排程器」**，`deploy/` 裡的 systemd 是 Linux 用的：

| 工作 | 觸發 | 動作 |
|---|---|---|
| 自動下班 | 每天 08:00 開始，每 5 分鐘重複一次，持續 12 小時 | `py` + `C:\path\to\tools\wl.py auto-out` |
| 每日同步 | 每天 20:00 | `py` + `C:\path\to\tools\wl.py sync` |

「開始位置」要填專案資料夾（例如 `C:\path\to`），否則找不到 `config.json`。

### 不跳出黑色 cmd 視窗

排程器跑 `py`、`python` 這種主控台程式時一定會閃一個視窗。工作排程器裡那個
「隱藏」勾選框**只會隱藏工作本身，不會隱藏視窗**。三個辦法：

**A. 用附的 .vbs（推薦，什麼都不用改）**

`deploy\win-auto-out.vbs` 和 `deploy\win-sync.vbs` 會用隱藏視窗執行，並把輸出寫到
`%LOCALAPPDATA%\work-log\*.log`。工作排程器的動作改成：

```
程式或指令碼： wscript.exe
新增引數：     "C:\path\to\deploy\win-auto-out.vbs"
```

（`wscript.exe` 是 Windows 內建的，不是額外安裝。）

記錄檔在 `%LOCALAPPDATA%\work-log\`，通常是
`C:\Users\<你的帳號>\AppData\Local\work-log\auto-out.log`。
最快的看法：雙擊 `deploy\open-log.bat`，會印出最後幾行並打開資料夾。

**B. 動作改成 `pythonw.exe`**

`pythonw` 不會開主控台。但要填完整路徑（例如
`C:\Users\你\AppData\Local\Programs\Python\Python312\pythonw.exe`），
而且看不到任何輸出。程式已改成在沒有 stdout 時也能跑，不會因此壞掉。

**C. 勾「不論使用者是否登入都執行」**

這樣工作會跑在不同的 session，完全沒有視窗。缺點是建立時要輸入你的 Windows 密碼，
而且讀不到網路磁碟。

> 建立工作時勾「不論使用者是否登入都執行」會要求密碼；只勾「只在使用者登入時執行」
> 就不用，但螢幕鎖定或登出就不會跑。

## 更新（不想用 git pull）

`deploy\update.bat` 只下載三個程式檔並備份舊的，**不會動到你自己建的 bat／捷徑**：

```
deploy\update.bat
```

它做的事就是把 `tools\wl.py`、`tools\serve.py`、`tools\ui.html` 從 GitHub 抓下來
（舊檔備份成 `*.bak`）。其他檔案一律不碰——所以你在資料夾裡放的通訊錄、
自訂排程腳本、桌面捷徑都不受影響。

要手動更新的話也是這三個檔：

```
https://raw.githubusercontent.com/stansu/work-log/main/tools/wl.py
https://raw.githubusercontent.com/stansu/work-log/main/tools/serve.py
https://raw.githubusercontent.com/stansu/work-log/main/tools/ui.html
```

補充：`git pull` 本身**也不會**覆蓋沒有被追蹤的檔案。除非你的 bat 是直接改 repo 裡
既有的（例如 `deploy\serve.bat`），那才會被拉回來。不確定就先用 `git status` 看。

## 注意

不是官方工具。使用前請先確認公司對自動化的規定。

## 測試

```bash
python3 -m unittest discover -s tests -v
```

10 個單元測試，涵蓋月份邊界（含閏年與跨年）、時間解析、`fmt_ts`，以及 `compute_out` 的午休扣除與早到不計入規則；不需要網路或公司帳號。CI 設定在 `.github/workflows/ci.yml`（Python 3.12）。

---
