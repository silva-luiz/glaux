; Inno Setup script for the Glaux installer.
; Built by scripts\build_windows.ps1, which passes /DAppVersion=<version>.
; Expects the PyInstaller output in dist\Glaux\.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{E9777277-07D1-4A0B-886A-E739CF1D37D3}
AppName=Glaux
AppVersion={#AppVersion}
AppVerName=Glaux {#AppVersion}
AppPublisher=Glaux
DefaultDirName={localappdata}\Programs\Glaux
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=GlauxSetup-{#AppVersion}
SetupIconFile=..\assets\glaux.ico
UninstallDisplayIcon={app}\Glaux.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Terms the buyer accepts before installing (UTF-8 with BOM so the accents show).
LicenseFile=termos-de-uso.txt
MinVersion=10.0
; Same name as acquire_single_instance() in app.py: asks to close Glaux before (un)installing.
AppMutex=Glaux.SingleInstance

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; An upgrade replaces the whole bundle, so files a newer build no longer ships do not linger.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Glaux\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\THIRD_PARTY_LICENSES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Glaux"; Filename: "{app}\Glaux.exe"
Name: "{autodesktop}\Glaux"; Filename: "{app}\Glaux.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Glaux.exe"; Description: "{cm:LaunchProgram,Glaux}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Glaux"
