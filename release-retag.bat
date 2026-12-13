@echo off
chcp 936 >nul
cd /d "%~dp0"
echo 把 tag 挪到当前提交并重推，触发一次新的 Release 工作流。
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0packaging\release.ps1" -Retag
if errorlevel 1 echo.
pause
