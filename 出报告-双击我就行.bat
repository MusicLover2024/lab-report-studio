@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%~dp0..\.venv-ppt-master\Scripts\python.exe"
set PYTHONUTF8=1
if not exist "%PY%" (
  echo [x] 找不到 Python：%PY%
  echo     这个 bat 必须放在 logisim-report-gen 文件夹里用。
  pause & exit /b 1
)
"%PY%" -m lrg wizard
echo.
pause
