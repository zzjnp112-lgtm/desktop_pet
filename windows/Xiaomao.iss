#ifndef AppVersion
  #define AppVersion "0.9.12"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Xiaomao"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist\installer"
#endif

[Setup]
AppId={{B6F1D7C7-8D28-4DB8-BB5A-8A6B74D7C2A1}
AppName=小铆像素桌宠
AppVersion={#AppVersion}
AppPublisher=zzjnp112-lgtm
DefaultDirName={localappdata}\XiaomaoPet
DefaultGroupName=小铆像素桌宠
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=xiaomao-windows-installer
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\Xiaomao.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter=Xiaomao.exe
RestartApplications=no


[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式"
Name: "startup"; Description: "登录 Windows 后自动启动小铆"; GroupDescription: "快捷方式"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\小铆像素桌宠"; Filename: "{app}\Xiaomao.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\小铆像素桌宠"; Filename: "{app}\Xiaomao.exe"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{userstartup}\小铆像素桌宠"; Filename: "{app}\Xiaomao.exe"; WorkingDir: "{app}"; Tasks: startup

[Run]
Filename: "{app}\Xiaomao.exe"; Description: "启动小铆像素桌宠"; Flags: nowait postinstall skipifsilent
