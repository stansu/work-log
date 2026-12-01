@echo off
set "LOGDIR=%LOCALAPPDATA%\work-log"

if not exist "%LOGDIR%" mkdir "%LOGDIR%"

echo 記錄檔位置：%LOGDIR%
echo.
if exist "%LOGDIR%\auto-out.log" (
  echo ==== auto-out.log（最後 20 行）====
  powershell -NoProfile -Command "Get-Content -LiteralPath '%LOGDIR%\auto-out.log' -Tail 20 -Encoding UTF8"
) else (
  echo 還沒有 auto-out.log
  echo 表示排程還沒用 wscript 跑過 win-auto-out.vbs
)
echo.
if exist "%LOGDIR%\sync.log" (
  echo ==== sync.log（最後 10 行）====
  powershell -NoProfile -Command "Get-Content -LiteralPath '%LOGDIR%\sync.log' -Tail 10 -Encoding UTF8"
)
echo.
pause
explorer "%LOGDIR%"
