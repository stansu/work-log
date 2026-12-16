@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0.."
set "BASE=https://raw.githubusercontent.com/stansu/work-log/main/tools"
set "FILES=wl.py serve.py ui.html"

echo 更新 tools\ 底下的檔案（不動你自己建的 bat）
echo.

for %%F in (%FILES%) do (
  if exist "tools\%%F" copy /y "tools\%%F" "tools\%%F.bak" >nul
  curl -fsSL -o "tools\%%F" "%BASE%/%%F"
  if errorlevel 1 goto fail
  echo   ✔ %%F
)

echo.
echo 完成。舊檔備份成 tools\*.bak
echo 記得關掉 serve.py 再重開。
pause
exit /b 0

:fail
echo.
echo 下載失敗，請檢查網路或手動從 GitHub 下載：
echo   %BASE%/
pause
exit /b 1
