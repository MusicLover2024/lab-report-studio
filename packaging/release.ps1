# 一键发版：读版本号 → 建 tag → 推 main 和 tag → 触发 Release 工作流
# 用法：双击仓库根目录的 release.bat；或在 PowerShell 里跑
#   powershell -ExecutionPolicy Bypass -File packaging\release.ps1
#   powershell -ExecutionPolicy Bypass -File packaging\release.ps1 -DryRun
param(
    [switch]$DryRun,
    [string]$Remote = "origin",
    [switch]$Retag          # tag 已存在但指向旧提交时，强制把 tag 挪到当前 HEAD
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
$tagCommit = if ($existing) { (git rev-parse "$tag^{commit}").Substring(0, 7) } else { "" }
$head = (git rev-parse HEAD).Substring(0, 7)

if (-not $existing) {
    Invoke-Git @("tag", "-a", $tag, "-m", "$ver") | Out-Null
    Write-Host "已创建 tag $tag（指向 $head）" -ForegroundColor Green
} elseif ($Retag -and $tagCommit -ne $head) {
    Write-Host "tag $tag 现在指向 $tagCommit，挪到 $head（-Retag）" -ForegroundColor Yellow
    Invoke-Git @("tag", "-f", "-a", $tag, "-m", "$ver") | Out-Null
    $force = $true
} else {
    Write-Host "tag $tag 已存在（指向 $tagCommit），直接推" -ForegroundColor Green
    if ($tagCommit -ne $head) {
        Write-Host "注意：它和当前 HEAD $head 不一致。要让新提交生效，加 -Retag 重打 tag。" -ForegroundColor Yellow
    }
}

# 4) 推代码再推 tag：先推 main 保证 tag 指向的提交已经在远端
Write-Host ""
Write-Host "推送代码 ..." -ForegroundColor Cyan
Invoke-Git @("push", $Remote, "main") | Out-Null
Write-Host "推送 tag ..." -ForegroundColor Cyan
if ($force) { Invoke-Git @("push", "-f", $Remote, "refs/tags/$tag") | Out-Null }
else { Invoke-Git @("push", $Remote, "refs/tags/$tag") | Out-Null }

Write-Host ""
Write-Host "推完了。接下来去 Actions 看「Release」工作流（5–8 分钟）：" -ForegroundColor Green
Write-Host "  https://github.com/MusicLover2024/lab-report-studio/actions" -ForegroundColor Green
Write-Host ""
Write-Host "如果最后一步上传附件报 403 / Resource not accessible：" -ForegroundColor Yellow
Write-Host "  Settings → Actions → General → Workflow permissions 选 Read and write，再 Re-run all jobs。" -ForegroundColor Yellow
