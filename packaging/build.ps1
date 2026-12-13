# 一键打包：exe + 绿色版 zip
#
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Python "C:\path\to\python.exe"
#
# 产物：
#   dist\LabReportStudio\                     ← 直接双击 LabReportStudio.exe 就能用
#   dist\LabReportStudio-<版本>-win64.zip      ← 绿色版，解压即用（内含 Install.ps1）
#
# 要出「安装包 .exe」，在装了 Inno Setup 的机器上再跑一次：
#   ISCC.exe packaging\installer.iss /DMyVersion=2.0.0

param(
    [string]$Python = "python",
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $Version) {
    $init = Get-Content (Join-Path $Root "lrg\__init__.py") -Raw
    if ($init -match '__version__\s*=\s*"([^"]+)"') { $Version = $Matches[1] }
}
if (-not $Version) { throw "读不出 lrg/__init__.py 里的 __version__" }
Write-Host "[1/5] 版本 $Version" -ForegroundColor Cyan

Write-Host "[2/5] 装依赖" -ForegroundColor Cyan
& $Python -m pip install -q --upgrade pip
& $Python -m pip install -q -e ".[dev,export]" pyinstaller

Write-Host "[3/5] PyInstaller 打包（约 1 分钟）" -ForegroundColor Cyan
$env:TMPDIR = Join-Path $Root "build\tmp"
$env:TEMP = $env:TMPDIR
$env:TMP = $env:TMPDIR
New-Item -ItemType Directory -Force $env:TMPDIR | Out-Null
& $Python -m PyInstaller packaging\lrg.spec --noconfirm --distpath dist --workpath build\pyi
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 失败" }

Write-Host "[4/5] 带走安装脚本与说明" -ForegroundColor Cyan
Copy-Item packaging\Install.ps1 dist\LabReportStudio\ -Force
Copy-Item packaging\使用说明.txt dist\LabReportStudio\ -Force -ErrorAction SilentlyContinue

Write-Host "[5/5] 打 zip" -ForegroundColor Cyan
$zip = Join-Path $Root "dist\LabReportStudio-$Version-win64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $Root "dist\LabReportStudio\*") -DestinationPath $zip -CompressionLevel Optimal

$exeSize = (Get-ChildItem (Join-Path $Root "dist\LabReportStudio") -Recurse |
            Measure-Object -Property Length -Sum).Sum / 1MB
Write-Host ("完成：{0}（{1:N0} MB 解开后）" -f $zip, $exeSize) -ForegroundColor Green
Write-Host "下一步：把 zip 传到 Release，或在装了 Inno Setup 的机器上出 setup.exe" -ForegroundColor Green
