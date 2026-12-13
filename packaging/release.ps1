# 一键发版：读版本号 → 建 tag → 推 main 和 tag → 触发 Release 工作流
# 用法：双击仓库根目录的 release.bat；或在 PowerShell 里跑
#   powershell -ExecutionPolicy Bypass -File packaging\release.ps1
#   powershell -ExecutionPolicy Bypass -File packaging\release.ps1 -DryRun
param(
    [switch]$DryRun,
    [string]$Remote = "origin"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path $PSScriptRoot -Parent
Set-Location $repoRoot

function Invoke-Git {
    param([string[]]$GitArgs)
    $shown = "git " + ($GitArgs -join " ")
    if ($DryRun) {
        Write-Host "  [演练] $shown" -ForegroundColor DarkGray
        return 0
    }
    & git @GitArgs
    if ($LASTEXITCODE -ne 0) { throw "命令失败：$shown" }
    return 0
}

# 1) 版本号只认一个地方：lrg/__init__.py
$init = Get-Content "lrg/__init__.py" -Raw
if ($init -notmatch '__version__\s*=\s*"([^"]+)"') { throw "读不到 lrg/__init__.py 里的 __version__" }
$ver = $Matches[1]
$tag = "v$ver"

Write-Host ""
Write-Host "仓库：$repoRoot" -ForegroundColor Cyan
Write-Host "版本：$ver    tag：$tag" -ForegroundColor Cyan
if ($DryRun) { Write-Host "（演练模式：只打印命令，不真的执行）" -ForegroundColor Yellow }
Write-Host ""

# 2) 有未提交的改动就先拦一下，免得发出去的包和本地不一致
if (-not $DryRun) {
    $dirty = git status --porcelain
    if ($dirty) {
        Write-Host "工作区还有没提交的改动：" -ForegroundColor Yellow
        $dirty | Select-Object -First 8 | ForEach-Object { Write-Host "  $_" }
        Write-Host "先 git add -A; git commit -m '...' 再说，否则 tag 指的提交和你看到的不一样。" -ForegroundColor Yellow
        Read-Host "回车继续（Ctrl+C 退出）"
    }
}

# 3) tag 不存在就建，存在就复用
$existing = git tag -l $tag
if (-not $existing) {
    Invoke-Git @("tag", "-a", $tag, "-m", "$ver") | Out-Null
    Write-Host "已创建 tag $tag" -ForegroundColor Green
} else {
    Write-Host "tag $tag 已存在，直接推" -ForegroundColor Green
}

# 4) 推代码再推 tag：先推 main 保证 tag 指向的提交已经在远端
Write-Host ""
Write-Host "推送代码 ..." -ForegroundColor Cyan
Invoke-Git @("push", $Remote, "main") | Out-Null
Write-Host "推送 tag ..." -ForegroundColor Cyan
Invoke-Git @("push", $Remote, "refs/tags/$tag") | Out-Null

Write-Host ""
Write-Host "推完了。接下来去 Actions 看「Release」工作流（5–8 分钟）：" -ForegroundColor Green
Write-Host "  https://github.com/MusicLover2024/lab-report-studio/actions" -ForegroundColor Green
Write-Host ""
Write-Host "如果最后一步上传附件报 403 / Resource not accessible：" -ForegroundColor Yellow
Write-Host "  Settings → Actions → General → Workflow permissions 选 Read and write，再 Re-run all jobs。" -ForegroundColor Yellow
