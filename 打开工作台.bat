@echo off
chcp 65001 >nul
setlocal
set "PY=%~dp0..\.venv-ppt-master\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
cd /d "%~dp0"
echo.
echo   网页版工作台（浏览器里操作）。想要独立窗口请用 打开应用.bat
echo.
"%PY%" -m lrg web
if errorlevel 1 pause
