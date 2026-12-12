@echo off
chcp 65001 >nul
setlocal
set "PY=%~dp0..\.venv-ppt-master\Scripts\pythonw.exe"
if not exist "%PY%" set "PY=pythonw"
if "%PY%"=="pythonw" (
  where pythonw >nul 2>nul || set "PY=python"
)
cd /d "%~dp0"
start "" "%PY%" -m lrg app
