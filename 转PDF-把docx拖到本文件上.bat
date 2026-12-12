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

if "%~1"=="" (
  echo  用法：用鼠标把 .docx 文件拖到本文件图标上松手
  echo       会在同目录生成 同名.pdf / 同名.html / 同名.md。
  echo.
  pause & exit /b 1
)
echo  正在转换：%~nx1
echo  ---------------------------------------------------------------
"%PY%" -m lrg export "%~1" --to pdf,html,md
echo  ---------------------------------------------------------------
echo  完成，产物在源文件旁边。
echo.
pause
