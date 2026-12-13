; Lab Report Studio 2.0 —— Inno Setup 6 脚本
;
; 出安装包（在装了 Inno Setup 的 Windows 上）：
;   先跑 packaging\build.ps1 生成 dist\LabReportStudio\（PyInstaller 的 onedir 产物）
;   再跑：
;     "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
;   想自己指定版本号： ISCC.exe /DMyVersion=2.0.0 packaging\installer.iss
;
; 产物：dist\LabReportStudio-Setup-<版本>.exe

#ifndef MyVersion
  #define MyVersion "2.0.0"
#endif
#define MyAppName "实验报告工作台"
#define MyAppNameEn "Lab Report Studio"
#define MyAppPublisher "Lab Report Studio"
#define MyAppExeName "LabReportStudio.exe"
#define MyRepo "MusicLover2024/lab-report-studio"
#define MySourceDir "..\dist\LabReportStudio"

[Setup]
; AppId 一旦发布就别改，否则升级会变成"装了两份"
AppId={{8F3C1D62-5A47-4C1B-9E2D-7B6A0C5E91F4}
AppName={#MyAppName}
AppVersion={#MyVersion}
AppVerName={#MyAppName} {#MyVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://github.com/{#MyRepo}
AppSupportURL=https://github.com/{#MyRepo}/issues
AppUpdatesURL=https://github.com/{#MyRepo}/releases
DefaultDirName={autopf}\LabReportStudio
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=LabReportStudio-Setup-{#MyVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; 装到用户目录就不需要管理员；想装到 Program Files 改成 auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
MinVersion=10.0

[Languages]
Name: "chinese"; MessagesFile: "compiler:Default.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："

[Files]
; 整个 onedir 目录原样带进去（_internal 里的 DLL 一个都不能少）
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "Install.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "使用说明.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{group}\使用说明"; Filename: "{app}\使用说明.txt"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Registry]
; 让程序知道自己从哪来，以后检查更新直接用
Root: HKCU; Subkey: "Software\LabReportStudio"; ValueType: string; ValueName: "InstallPath"; ValueData: "{app}"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\LabReportStudio"; ValueType: string; ValueName: "Version"; ValueData: "{#MyVersion}"

[UninstallDelete]
; 用户产物不删：out\ 与 .lrg.json 留着，重装还能接上
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\*.dll"
Type: files; Name: "{app}\*.pyd"
