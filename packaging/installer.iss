#define MyAppName "Störningsverket – Pejl m/26"
#ifndef MyAppVersion
#define MyAppVersion "0.6.0"
#endif
#define MyAppPublisher "JejDee1"
#define MyAppURL "https://github.com/JejDee1/storningsverket"
#define MyAppExeName "StorningsverketPejl.exe"
; Shortcut (.lnk) name. Must not contain "/" or "\": Windows treats them as folder separators,
; so "Pejl m/26" created a FOLDER "Störningsverket – Pejl m" with a shortcut "26" inside
; (the folder icon Joel saw on the desktop in v0.3.0 and earlier).
#define MyShortcutName "Störningsverket – Pejl m-26"
#define OldShortcutDir "Störningsverket – Pejl m"

; Per-user installer. No administrator rights required.
; Compiled by scripts/build-exe.ps1 when Inno Setup 6 is installed.
; Output filename uses OutputBaseFilename and MyAppVersion (see below).

[Setup]
AppId={{A7C3E91F-4B2D-4E8A-9C15-8F6D2B1A0E47}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\Storningsverket
DefaultGroupName={#MyShortcutName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
; Allow a user who *is* an admin to still install just for themselves.
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=StorningsverketPejl-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=icon.ico
; Brand: stacked dark (navy) lockup and colour symbol from Joel's logo sheet, one file per
; display scale 100–250 %. Built by scripts/make_brand.py from packaging/logo-overview.png.
WizardImageFile=installer\wizard-164x314.png,installer\wizard-192x386.png,installer\wizard-246x459.png,installer\wizard-273x556.png,installer\wizard-328x604.png,installer\wizard-355x700.png,installer\wizard-410x797.png
WizardSmallImageFile=installer\small-55x55.png,installer\small-64x68.png,installer\small-83x80.png,installer\small-92x97.png,installer\small-110x106.png,installer\small-119x123.png,installer\small-138x140.png
WizardImageStretch=no
UninstallDisplayIcon={app}\icon.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupLogging=yes
DisableWelcomePage=no
UsePreviousAppDir=yes
CloseApplications=no
RestartIfNeededByRun=no
; Ask Explorer to refresh icons after install (SHChangeNotify), so the new icon shows at once.
ChangesAssociations=yes

[Languages]
Name: "swedish"; MessagesFile: "compiler:Languages\Swedish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Onedir output from PyInstaller (exe + _internal).
Source: "..\dist\StorningsverketPejl\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; Remove the broken shortcut folders created by v0.3.0 and earlier (see MyShortcutName).
Type: files; Name: "{autodesktop}\{#OldShortcutDir}\26.lnk"
Type: dirifempty; Name: "{autodesktop}\{#OldShortcutDir}"
; Clear the old program files on upgrade so no stale libraries (e.g. *-0.3.1.dist-info) remain.
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{autoprograms}\{#OldShortcutDir}\26.lnk"
Type: dirifempty; Name: "{autoprograms}\{#OldShortcutDir}"

[Icons]
Name: "{autoprograms}\{#MyShortcutName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; IconIndex: 0; Comment: "Öppna Pejl m/26-instrumentpanelen"
Name: "{autodesktop}\{#MyShortcutName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; IconIndex: 0; Tasks: desktopicon; Comment: "Öppna Pejl m/26-instrumentpanelen"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Starta {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Do not remove %LOCALAPPDATA%\Storningsverket (config, SQLite, logs).
; The user may want to keep history after uninstall.
