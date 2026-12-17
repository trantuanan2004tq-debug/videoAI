#define MyAppName "DoRa Studio"
#ifndef MyAppVersion
#define MyAppVersion "2.0"
#endif
[Setup]
AppId={{B1A0FA67-EF11-4AF9-B971-B17A52C2CC57}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\DoRaStudio
DefaultGroupName=DoRa Studio
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
OutputDir=release
OutputBaseFilename=DoRaStudio_Setup_2.0_x64
Compression=lzma2/fast
SolidCompression=yes
DiskSpanning=no
WizardStyle=modern
UninstallDisplayIcon={app}\DoRaStudio.exe
CloseApplications=yes
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
[Files]
Source: "dist\DoRaStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\DoRa Studio"; Filename: "{app}\DoRaStudio.exe"
Name: "{autodesktop}\DoRa Studio"; Filename: "{app}\DoRaStudio.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\DoRaStudio.exe"; Description: "Launch DoRa Studio"; Flags: nowait postinstall skipifsilent
