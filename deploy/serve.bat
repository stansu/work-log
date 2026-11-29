@echo off
chcp 65001 >nul
cd /d "%~dp0.."

py --version >nul 2>nul
if not errorlevel 1 goto run_py

python --version >nul 2>nul
if not errorlevel 1 goto run_python

echo.
echo 找不到 Python。請先安裝（https://www.python.org/downloads/），
echo 安裝時記得勾選 "Add python.exe to PATH"。
echo.
pause
exit /b 1

:run_py
py tools\serve.py
pause
exit /b 0

:run_python
python tools\serve.py
pause
exit /b 0
