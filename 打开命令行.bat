@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\.venv-ppt-master\Scripts\python.exe"
set PYTHONUTF8=1
if not exist "%PY%" (
  echo [x] 找不到 Python：%PY%
  echo     这个 bat 必须放在 logisim-report-gen 文件夹里用。
  pause & exit /b 1
)

echo 已进入项目目录：%CD%
echo 直接敲命令即可，例如：
echo    lrg list
echo    lrg gen --goal "同步模5计数器与11011序列发生器" --circ ..\实验6_同步计数器_完成.circ --to pdf --audit
echo.
cmd /k
