; Inno Setup — ساخت نصب‌کننده‌ی Jozveyar-Setup.exe از پوشه‌ی dist\Jozveyar
[Setup]
AppId={{8F2A6C1E-5B7D-4E39-9A41-2C6D7E0B3F15}
AppName=Jozveyar
AppVersion=1.0.0
DefaultDirName={autopf}\Jozveyar
DefaultGroupName=Jozveyar
OutputDir=Output
OutputBaseFilename=Jozveyar-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DiskSpanning=no
PrivilegesRequired=lowest

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\Jozveyar\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Jozveyar"; Filename: "{app}\Jozveyar.exe"
Name: "{autodesktop}\Jozveyar"; Filename: "{app}\Jozveyar.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Jozveyar.exe"; Description: "Launch Jozveyar"; Flags: nowait postinstall skipifsilent
