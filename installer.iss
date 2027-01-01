#define MyAppName "JMComic 爬取工具"
#define MyAppVersion "1.7.1"
#define MyAppExe "JMComicTool.exe"

[Setup]
AppId={{8F3C2A41-9B1D-4E7A-A2C5-1D4F8E6A0B33}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=个人打包 (基于开源项目 JMComic-Crawler-Python, MIT 协议)
DefaultDirName=D:\JMComicTool
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=output
OutputBaseFilename=JMComicTool-Setup-1.0.0
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=assets\app.ico
LicenseFile=LICENSE
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}

[Tasks]
Name: "desktopicon"; Description: "创建桌面图标"; GroupDescription: "附加选项:"

[Files]
Source: "dist\{#MyAppExe}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; IconFilename: "{app}\{#MyAppExe}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; IconFilename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent
