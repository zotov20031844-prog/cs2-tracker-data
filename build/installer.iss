; Інсталятор CS2 Skin Tracker (Inno Setup 6).
; Збірка:  iscc /DMyAppVersion=1.0.0 build\installer.iss
; Ставиться для поточного користувача без прав адміністратора:
;   програма  -> %LOCALAPPDATA%\Programs\CS2 Skin Tracker
;   дані      -> %LOCALAPPDATA%\CS2 Skin Tracker\data (при видаленні програми лишаються)

#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppName "CS2 Skin Tracker"
#define MyAppExe "CS2SkinTracker.exe"

[Setup]
AppId={{6C1E5A7B-2F43-4C2E-9B8D-0D5C2A9E7F31}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=dezo
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=CS2SkinTracker-Setup
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=no

[Languages]
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[Tasks]
Name: "desktopicon"; Description: "Створити ярлик на робочому столі"; GroupDescription: "Додатково:"
Name: "autostart"; Description: "Запускати разом з Windows (тихо, біля годинника)"; GroupDescription: "Додатково:"; Flags: unchecked

[Files]
Source: "..\dist\CS2SkinTracker\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyAppName}"; ValueData: """{app}\{#MyAppExe}"" --minimized"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Запустити {#MyAppName}"; Flags: nowait postinstall skipifsilent
