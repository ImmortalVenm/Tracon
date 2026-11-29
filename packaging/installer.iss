; Inno Setup script for TRACON 2026 (works with Inno Setup 6.3+ and 7).
; Built by build_windows_installer.bat, which passes /DAppVersion=x.y.z
; Input:  ..\dist\TRACON2026\   (made by PyInstaller)
; Output: ..\Output\TRACON2026-Setup-<version>.exe

#ifndef AppVersion
  #define AppVersion "1.3.1"
#endif
#define AppName "TRACON 2026"
#define AppExe "TRACON2026.exe"
#define AppURL "https://github.com/ImmortalVenm/Tracon"

[Setup]
; Keep this AppId the same forever - it lets new versions upgrade old ones in place.
AppId={{200A7F4A-9FD5-4054-8648-536E218EA1B3}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=ImmortalVenm
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Installs without admin rights by default (just for you); setup offers "all users" too.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\Output
OutputBaseFilename=TRACON2026-Setup-{#AppVersion}
SetupIconFile=tracon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\TRACON2026\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{#AppName} README"; Filename: "{app}\README.md"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

; Your settings, high scores and FAA downloads live in %USERPROFILE%\.tracon2026
; and are kept when you uninstall or upgrade.
