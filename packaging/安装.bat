@echo off
chcp 936 >nul
cd /d "%~dp0"
echo.
echo   实验报告工作台 —— 正在安装...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install.ps1" %*
echo.
pause
