# 打卡小工具

把公司差勤系統的**出勤打卡**與**工時回報**變成一顆按鈕。不用安裝任何東西，裝成書籤就能用。

**安裝頁：<https://stansu.github.io/work-log/>**

![介面](screenshot.png)

## 特色

| 功能 | 說明 |
|---|---|
| 打卡防誤觸 | 按住 1.2 秒才送出，已打過的按鈕會鎖住 |
| 專案計時 | 輸入幾個字就篩選專案（**最近用過的自動排最前面**）→ 計時 → 結束自動算時數 → 寫入工時回報 |
| 今日工時回報 | 列出今天每一筆與合計 |
| 本月工時 | 每日小計 + 總計，可收合 |
| 本月打卡紀錄 | 可收合 |
| 假勤 | 特休時數、待簽核張數，附補打卡連結 |
| 外觀 | 跟隨系統／亮／暗，主色與副色可自訂 |

![專案篩選](screenshot-pick.png)

![外觀設定](screenshot-theme.png)

## 怎麼運作

`docs/wl-panel.js` 會被**注入到差勤系統的頁面裡**執行。它不是獨立網頁，而是跑在系統自己的網域上，所以：

- 同源 → 沒有 CORS 問題
- 用瀏覽器現成的登入狀態 → 不需要、也不會碰你的密碼
- POST 要的 `X-XSRF-TOKEN` 直接從 cookie 解出來

載入失敗時會自動改用 `fetch` + `eval`，並在頁面上顯示原因；安裝頁另有「執行診斷」與「下載書籤檔」。

## 為什麼不能只做一個網址給大家用

差勤系統有兩道鎖，任何放在 `github.io` 上的**獨立**靜態網頁都過不去：

1. **沒有 CORS**：它不對外回 `Access-Control-Allow-Origin`，別的網域發出的請求會被瀏覽器擋掉。
2. **cookie 是 `SameSite=Lax`**：跨站的請求根本不會帶上登入狀態。

書籤版之所以可行，就是因為它注入到系統頁面裡執行，同一個網域，兩道鎖都不存在。

## 自動打卡（Python）

書籤版要人點；想排程自動打卡就用這個。**只用 Python 標準函式庫，不需要 pip 安裝任何東西。**

```bash
python3 tools/wl.py status
python3 tools/wl.py in --yes        # 給排程用
python3 tools/wl.py out --yes
```

### 第一次使用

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

畫面跟書籤版一樣（同一份 `tools/ui.html`），只是改由 Python 在背後呼叫 API。
一樣只綁 127.0.0.1，關掉終端機就結束。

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

## 開發

```bash
node dev/mock.js     # 假的 API + 示範頁 → http://127.0.0.1:8790
                     # 加 ?drive=1 會自動跑一遍「選專案 → 計時 → 寫入」
node dev/bmtest.js   # 端到端測試：把安裝頁產生的書籤碼原封不動執行
                     # → http://127.0.0.1:8791（需要 mock 也在跑）
```

`dev/bmtest.js` 是用來確認「點了書籤之後面板會不會出現」的，改完 `docs/` 建議跑一次。

## 打錯卡

前台沒有「修改已打卡紀錄」的功能，只有**補打卡申請**（填時段、地點、簽核人、原因，走簽核）。
所以按鈕做成「長按 1.2 秒」。

## 踩到的雷

- `/check/records` 會**無視** `start`／`end`，固定回傳一段很長的區間（含未來日期的「缺勤」），一定要自己篩日期。
- `/check/breakdown/overview` 只回「有填過的日期」，**沒有時數**；算總計得一天一天抓 `records`。
- 工時回報的寫入是**整批覆蓋**：送出時要把當天既有的所有列一起送回去，只送新的一列會洗掉其他列。
- 專案使用紀錄沒有 API，是由本月每日 `records` 反推的。
- 書籤碼裡的網址若被多包一層引號，腳本會**無聲失敗**——所以有 `dev/bmtest.js`。

## 檔案

```
docs/wl-panel.js   書籤版本體
docs/index.html    安裝頁（GitHub Pages）
dev/mock.js        假的 API
dev/bmtest.js      書籤碼的端到端測試
.github/workflows/pages.yml
```

## 注意

不是官方工具。使用前請先確認公司對自動化的規定。
