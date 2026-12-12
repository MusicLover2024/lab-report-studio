@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\.venv-ppt-master\Scripts\python.exe"
set PYTHONUTF8=1
"%PY%" -m lrg %*
