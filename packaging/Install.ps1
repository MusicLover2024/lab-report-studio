<#
  Lab Report Studio（实验报告工作台）安装脚本
  ------------------------------------------------------------
  用法一（最简单）：双击本文件所在目录里的 安装.bat
  用法二：右键本文件 → 使用 PowerShell 运行

  它会做四件事：
    1. 把整个程序目录复制到  %LOCALAPPDATA%\LabReportStudio
    2. 在开始菜单和桌面放快捷方式
    3. 在「设置 → 应用」里登记一条，方便以后卸载
    4. 装完自动启动一次

  不需要管理员权限，也不写系统目录。卸载：
    powershell -ExecutionPolicy Bypass -File Install.ps1 -Uninstall
#>

param(
    [switch]$Uninstall,
    [switch]$NoShortcut,
    [switch]$NoRegistry,
    [switch]$NoLaunch,
    [string]$Dest = "$env:LOCALAPPDATA\LabReportStudio",
    [string]$BackupRoot = "$env:LOCALAPPDATA"
)

$ErrorActionPreference = "Stop"
$AppName = "实验报告工作台"
$ExeName = "LabReportStudio.exe"
$Source  = $PSScriptRoot
$UninstKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\LabReportStudio"

function Write-Step($n, $text) { Write-Host ("[{0}/4] {1}" -f $n, $text) -ForegroundColor Cyan }

# ---------------------------------------------------------------- 卸载
if ($Uninstall) {
    Write-Host "卸载 $AppName ..." -ForegroundColor Yellow
    $desktop = [Environment]::GetFolderPath("Desktop")
    $startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    foreach ($p in @((Join-Path $desktop "$AppName.lnk"),
                     (Join-Path $startMenu "$AppName.lnk"),
                     (Join-Path $startMenu "$AppName\*.lnk"))) {
        Get-Item $p -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
    }
    Get-Item $UninstKey -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force

    # 产物和封面信息就在程序目录里，删之前先挪到备份目录，别把人家报告删了
    $keepOut = Join-Path $Dest "out"
    $keepCfg = Join-Path $Dest ".lrg.json"
    if ((Test-Path $keepOut) -or (Test-Path $keepCfg)) {
        $backup = Join-Path $BackupRoot ("LabReportStudio-backup-" + (Get-Date -Format "yyyyMMdd-HHmm"))
        $backed = $false
        try {
            New-Item -ItemType Directory -Force $backup | Out-Null
            if (Test-Path $keepOut) { Copy-Item $keepOut (Join-Path $backup "out") -Recurse -Force }
            if (Test-Path $keepCfg) { Copy-Item $keepCfg $backup -Force }
            $backed = $true
            Write-Host "你以前的产物已备份到：$backup" -ForegroundColor Yellow
        } catch {
            Write-Host "备份没成功（$($_.Exception.Message)）。" -ForegroundColor Yellow
            Write-Host "为免丢数据，程序目录先留着：自己把 out\ 和 .lrg.json 拷走再删。" -ForegroundColor Yellow
        }
        if (-not $backed) {
            Write-Host "卸载未完成。" -ForegroundColor Red
            exit 1
        }
    }

    if (Test-Path $Dest) { Remove-Item $Dest -Recurse -Force }
    Write-Host "已卸载。想恢复旧产物，把上面那个备份目录里的 out\ 拷回去即可。" -ForegroundColor Green
    exit 0
}

# ---------------------------------------------------------------- 检查源
$srcExe = Join-Path $Source $ExeName
if (-not (Test-Path $srcExe)) {
    Write-Host "找不到 $ExeName。" -ForegroundColor Red
    Write-Host "请把本脚本和 LabReportStudio.exe 放在同一个文件夹里（解压后的整个目录）。" -ForegroundColor Red
    Read-Host "按回车退出"
    exit 1
}

Write-Host ""
Write-Host "  $AppName 安装程序" -ForegroundColor White
Write-Host "  ------------------------------" -ForegroundColor DarkGray

# ---------------------------------------------------------------- 1. 复制
Write-Step 1 "复制程序到 $Dest"
$running = Join-Path $Dest $ExeName
$fromInstalled = ($Source.TrimEnd('\') -eq $Dest.TrimEnd('\')) -or
                 ((Resolve-Path $Source).Path.TrimEnd('\') -eq $Dest.TrimEnd('\'))
if ($fromInstalled) {
    Write-Host "      已经在安装目录里运行，跳过复制" -ForegroundColor DarkGray
} else {
    Get-Process -Name "LabReportStudio" -ErrorAction SilentlyContinue | Stop-Process -Force
    if (Test-Path $Dest) { Remove-Item $Dest -Recurse -Force -ErrorAction SilentlyContinue }
    New-Item -ItemType Directory -Force $Dest | Out-Null
    Copy-Item (Join-Path $Source "*") $Dest -Recurse -Force
}

# ---------------------------------------------------------------- 2. 快捷方式
if (-not $NoShortcut) {
    Write-Step 2 "创建快捷方式"
    $shell = New-Object -ComObject WScript.Shell
    $targets = @(
        (Join-Path ([Environment]::GetFolderPath("Desktop")) "$AppName.lnk"),
        (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\$AppName.lnk")
    )
    foreach ($lnkPath in $targets) {
        $lnk = $shell.CreateShortcut($lnkPath)
        $lnk.TargetPath = $running
        $lnk.WorkingDirectory = $Dest
        $lnk.IconLocation = "$running,0"
        $lnk.Description = "一句话生成实验报告：docx / PDF / Markdown 一键出"
        $lnk.Save()
    }
} else {
    Write-Step 2 "跳过快捷方式（-NoShortcut）"
}

# ---------------------------------------------------------------- 3. 登记卸载
if ($NoRegistry) {
    Write-Step 3 "跳过注册表登记（-NoRegistry）"
} else {
Write-Step 3 "登记到「设置 → 应用」"
$size = 0
if (Test-Path $Dest) {
    $size = [math]::Round((Get-ChildItem $Dest -Recurse -File -ErrorAction SilentlyContinue |
            Measure-Object -Property Length -Sum).Sum / 1MB)
}
$version = (Get-Item $running).VersionInfo.ProductVersion
if (-not $version) { $version = "2.0.0" }
New-Item -Path $UninstKey -Force | Out-Null
Set-ItemProperty $UninstKey -Name "DisplayName"     -Value $AppName
Set-ItemProperty $UninstKey -Name "DisplayVersion"  -Value $version
Set-ItemProperty $UninstKey -Name "Publisher"       -Value "Lab Report Studio"
Set-ItemProperty $UninstKey -Name "DisplayIcon"     -Value "$running,0"
Set-ItemProperty $UninstKey -Name "InstallLocation" -Value $Dest
Set-ItemProperty $UninstKey -Name "EstimatedSize"   -Value ([int]($size * 1024))
Set-ItemProperty $UninstKey -Name "NoModify"        -Value 1 -Type DWord
Set-ItemProperty $UninstKey -Name "NoRepair"        -Value 1 -Type DWord
Set-ItemProperty $UninstKey -Name "UninstallString" -Value `
    "powershell -ExecutionPolicy Bypass -File `"$Dest\Install.ps1`" -Uninstall"
}

# ---------------------------------------------------------------- 4. 启动
if ($NoLaunch) { Write-Step 4 "收尾" } else { Write-Step 4 "启动" }
Write-Host ""
Write-Host "  装好了：$running" -ForegroundColor Green
if ($NoShortcut) {
    Write-Host "  （这次没建快捷方式，直接双击那个 exe 就行）" -ForegroundColor DarkGray
} else {
    Write-Host "  开始菜单 / 桌面都有「$AppName」。" -ForegroundColor Green
}
Write-Host "  卸载：设置 → 应用 → $AppName，或再跑一次本脚本加 -Uninstall" -ForegroundColor DarkGray
Write-Host ""
if ($NoLaunch) {
    Write-Host "  已跳过启动（-NoLaunch）。" -ForegroundColor DarkGray
} else {
    try {
        Start-Process -FilePath $running -WorkingDirectory $Dest
    } catch {
        Write-Host "启动失败，手动双击 $running 即可。" -ForegroundColor Yellow
    }
    Start-Sleep -Seconds 2
}
