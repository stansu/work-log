# 打卡小工具

把公司差勤系統的**出勤打卡**與**工時回報**變成一顆按鈕。有兩種用法：

- **書籤版**：不用安裝任何東西，把按鈕拖到書籤列就能用（電腦瀏覽器）。
- **本機版**：一支零依賴的 Node 腳本，附網頁介面與指令列，可以接排程。

**安裝頁：<https://stansu.github.io/work-log/>**

![介面](screenshot.png)

外觀可自訂（右上角 ⚙）：

![外觀設定](screenshot-theme.png)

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

## 書籤版

`docs/wl-panel.js` 會被注入到差勤系統的頁面裡執行。它**不是**獨立網頁，
而是跑在系統自己的網域上，所以：

- 同源 → 沒有 CORS 問題
- 用瀏覽器現成的登入狀態 → 不需要、也不會碰你的密碼
- POST 要的 `X-XSRF-TOKEN` 直接從 cookie 解出來

載入失敗時會自動改用 `fetch` + `eval`，並在頁面上顯示原因。
安裝頁另外提供「下載書籤檔」，用匯入的方式避開瀏覽器吃掉 `javascript:` 的問題。

測試（不用真的打卡）：

```bash
node dev/mock.js          # → http://127.0.0.1:8790      書籤版示範
                          # → http://127.0.0.1:8790/ui   本機版介面
```

書籤版示範頁加 `?drive=1` 會自動跑一遍完整流程。

## 本機版

```bash
cp config.example.json config.json   # 填入帳密與系統網址
node wl.js status                    # 今天打了沒
node wl.js in                        # 上班打卡（按 y 才送出）
node wl.js out                       # 下班打卡
node wl.js records                   # 本月打卡紀錄
node wl.js logs                      # 今天的工時回報
node wl.js overview                  # 特休 / 待簽核
node wl.js serve                     # 網頁介面 → http://127.0.0.1:8787
```

`--yes` 可跳過確認（給腳本用）。需求：Node 18 以上，不安裝任何套件。

### config.json

```json
{
  "username": "帳號",
  "password": "密碼",
  "ssoOrigin": "https://<SSO 網域>",
  "appOrigin": "https://<差勤系統網域>",
  "loginPath": "/<登入頁路徑>",
  "inLocation": "",
  "outLocation": ""
}
```

也可以用環境變數 `WL_USER` / `WL_PASS` / `WL_SSO` / `WL_APP` / `WL_LOGIN`。

`config.json` 在 `.gitignore` 裡，不會被推上 GitHub。

## 它是怎麼運作的

```
<SSO 網域>/<loginPath>        ← 一般表單登入（帳號密碼 + CSRF token）
        ↓ 302
<差勤系統>/sso/...            ← 換發 session cookie（約 2 小時）
        ↓ 302
<差勤系統>/check              ← 出勤打卡頁
```

頁面是 Vue，但資料都是乾淨的 JSON API：

| 動作 | API |
|---|---|
| 今日狀態 | `GET /check/status?date=YYYY-MM-DD` |
| 上班／下班 | `POST /check/punch-in` · `POST /check/punch-out` |
| 打卡紀錄 | `GET /check/records?start=&end=` |
| 工時回報 | `GET` / `POST /check/breakdown/records` |
| 專案清單 | `GET /check/breakdown/autocomplete?q=&c=project_no` |
| 工時總覽 | `GET /check/breakdown/overview?start=&end=` |
| 補打卡 | `POST /api/attendance/apply-punch` |

## 為什麼不能只做一個網址給大家用

差勤系統有兩道鎖，任何放在 `github.io` 上的**獨立**靜態網頁都過不去：

1. **沒有 CORS**：它不對外回 `Access-Control-Allow-Origin`，別的網域發出的請求會被瀏覽器擋掉。
2. **cookie 是 `SameSite=Lax`**：跨站的請求根本不會帶上登入狀態。

書籤版之所以可行，就是因為它注入到系統頁面裡執行，同一個網域，兩道鎖都不存在。

## 打錯卡

前台沒有「修改已打卡紀錄」的功能，只有**補打卡申請**（填時段、地點、簽核人、原因，走簽核）。
所以按鈕做成「長按 1.2 秒」。

## 踩到的雷

- `/check/records` 會**無視** `start`／`end`，固定回傳一段很長的區間（含未來日期的「缺勤」），一定要自己篩日期。
- `/check/breakdown/overview` 只回「有填過的日期」，**沒有時數**；算總計得一天一天抓 `records`。
- 工時回報的寫入是**整批覆蓋**：送出時要把當天既有的所有列一起送回去，只送新的一列會洗掉其他列。
- 專案使用紀錄沒有 API，是由本月每日 `records` 反推的。

## 檔案

```
wl.js                  CLI + 本機網頁伺服器
ui.html                本機介面
docs/wl-panel.js       書籤版本體
docs/index.html        安裝頁（GitHub Pages）
dev/mock.js            假的 API，可離線驗證
```

## 注意

不是官方工具。使用前請先確認公司對自動化的規定。
