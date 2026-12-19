; Plate-A-Pixel Windows installer script (Inno Setup 6).
;
; 1. Build the app from the repo root with pyside6-deploy:
;      pyside6-deploy -c pysidedeploy.spec
;    (with the venv active; on a machine that already has an older Nuitka,
;    add --nuitka-version=4.3.5 once). It writes Plate-A-Pixel.dist\ next
;    to main.py, holding Plate-A-Pixel.exe and everything it needs. Delete
;    any old Plate-A-Pixel.dist\ first: pyside6-deploy copies over it
;    without clearing it, so files from an older build would ship too.
; 2. Compile this script: ISCC.exe packaging\installer.iss (or open it in
;    the Inno Setup Compiler). The installer lands in packaging\Output\.
;
; Releases are built by .github/workflows/release.yml from a pushed v*
; tag, which stamps the tag's version into both the exe and this
; installer (ISCC /DMyAppVersion=... /DMyAppNumericVersion=...). The
; versions below are only the defaults for a local build: keep them in
; step with --file-version/--product-version in pysidedeploy.spec.
;
; Code signing (not set up yet): sign Plate-A-Pixel.exe before compiling
; this script, and the setup .exe it produces after.

#define MyAppName "Plate-A-Pixel"
; Shown to the user and in the setup's file name; may carry a pre-release
; suffix such as 0.6.0-rc.1.
#ifndef MyAppVersion
  #define MyAppVersion "0.5.0"
#endif
; Windows' own four-number version, with no suffix.
#ifndef MyAppNumericVersion
  #define MyAppNumericVersion "0.5.0.0"
#endif
#define MyAppPublisher "Dylan Berndt"
#define MyAppExeName "Plate-A-Pixel.exe"
; Registry name for the .pap file type (see [Registry]). Like AppId, keep
; it stable across releases.
#define MyProgId "PlateAPixel.Project"
; pyside6-deploy's output folder, relative to this file (packaging\).
#define SourceExeFolder "..\Plate-A-Pixel.dist"

[Setup]
; Never change this once a release is out: Windows uses it to recognize
; "this is the same app" across versions for upgrades/uninstalls.
AppId={{4510CB02-FD0B-4C49-8A42-91ADF3EEF53E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion={#MyAppNumericVersion}
; Only the suggested folder - the user picks the real one on the
; destination page. {autopf} is Program Files for an all-users install
; and %LOCALAPPDATA%\Programs for a just-me install.
DefaultDirName={autopf}\{#MyAppName}
; auto: the destination page shows on a first install and is skipped on
; an upgrade, which goes into the folder already in use.
DisableDirPage=auto
DefaultGroupName={#MyAppName}
; Installs for the current user with no admin prompt, but the first page
; asks "Install for me only / for all users"; all users needs admin.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename={#MyAppName}-{#MyAppVersion}-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Tells Explorer to refresh file icons after install/uninstall, so .pap
; files pick up (or drop) the app's icon without a sign-out.
ChangesAssociations=yes
SetupIconFile=..\assets\Icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
; The whole standalone build folder: the exe plus every bundled
; Python/Qt/native dependency next to it.
Source: "{#SourceExeFolder}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
; .pap file association. HKA = HKCU\Software\Classes for a just-me
; install, HKLM's for an all-users one. .pap points at the ProgID, and the
; ProgID gives the name Explorer shows, the icon (the exe's own, index 0)
; and what double-click runs - main.py opens each *.pap argument as a tab
; (see openProjectsFromArguments).
Root: HKA; Subkey: "Software\Classes\.pap"; ValueType: string; ValueName: ""; ValueData: "{#MyProgId}"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.pap\OpenWithProgids"; ValueType: string; ValueName: "{#MyProgId}"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\{#MyProgId}"; ValueType: string; ValueName: ""; ValueData: "{#MyAppName} Project"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\{#MyProgId}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#MyAppExeName},0"
Root: HKA; Subkey: "Software\Classes\{#MyProgId}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
