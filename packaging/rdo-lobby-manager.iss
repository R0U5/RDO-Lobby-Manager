; Inno Setup script for rdo-lobby-manager.
;
; This produces RDO-Lobby-Manager-Setup-x.y.z.exe: the thing a Windows user
; expects when they download an app. A minimal wizard (Welcome, Tasks,
; Install, Finish), a per-user install under %LOCALAPPDATA%\Programs, a
; progress bar, a Start menu entry, an optional Desktop shortcut that is
; off by default, a real uninstaller in Add or Remove Programs, and a
; Finish page that offers to launch it.
;
; The PyInstaller build produces a single RdoLobbyManager.exe that runs with
; no Python on the machine; this wraps that file. Build order is therefore:
;
;     pyinstaller packaging/rdo-lobby-manager.spec --noconfirm --clean
;     iscc packaging\rdo-lobby-manager.iss /DMyAppVersion=x.y.z
;
; CI does both in .github/workflows/build-windows.yml.
;
; Install.bat in the repo root is a different thing: it sets up a .venv
; from source, for people running from a clone. This is the path for
; everyone else.

#ifndef MyAppVersion
  #define MyAppVersion "2.0.0b1"
#endif

#define MyAppName "RDO Lobby Manager"
#define MyAppShortName "RDO Lobby Manager"
#define MyAppExeName "RdoLobbyManager.exe"
#define MyAppPublisher "R0U5"
#define MyAppURL "https://github.com/R0U5/rdo-lobby-manager"
#define MyAppId "7D9C5A2B-1F3E-4A8C-B6D2-9E5F8A7B3C4D"

[Setup]
AppId={{7D9C5A2B-1F3E-4A8C-B6D2-9E5F8A7B3C4D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
; Per-user install: no elevation, no UAC prompt. {localappdata} is the
; user's own profile, so a hobby lobby manager never asks for admin.
DefaultDirName={localappdata}\Programs\{#MyAppShortName}
DefaultGroupName={#MyAppName}
; Paths are relative to this script's directory (packaging\), so the
; PyInstaller output at the repo root is ..\dist.
OutputDir=..\dist
OutputBaseFilename=RDO-Lobby-Manager-Setup-{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
; RDO-LM writes lobby data to %APPDATA%\RDOLobbyManager and edits the
; user's own startup.meta. Asking for administrator on a per-user lobby
; manager is unnecessary, and a UAC prompt on a hobby tool reads as a
; warning sign -- so it installs per-user and never elevates.
PrivilegesRequired=lowest
; Minimal wizard: Welcome, Tasks, Install, Finish. The Ready page only
; repeats the choices, and the directory page is offered only when the
; user is relocating the install (auto). The program-group page is off.
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableDirPage=auto
; Upgrade in place: close a running copy so the exe can be replaced, but
; do not relaunch it behind the user's back. The app exposes no mutex, so
; CloseApplications uses the Restart Manager to find the running process;
; the exe [Files] entry also carries restartreplace as a safety net.
CloseApplications=yes
RestartApplications=no
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupLogging=yes

; No LicenseFile: the license page is removed from the wizard. The license
; text is still shipped with the app (see [Files]) so it travels with the
; install.

; Signing-ready. Configure a real certificate at build time and never commit
; one. With a certificate in the Windows certificate store:
;   SignTool=signtool sign /fd sha256 /tr https://timestamp.digicert.com /td sha256 /sha1 <thumbprint> $f
;   SignedUninstaller=yes
; The uninstaller is signed with the same SignTool when SignedUninstaller=yes.

; Branded visuals
WizardImageFile=assets\wizard.bmp
WizardSmallImageFile=assets\wizard-small.bmp
SetupIconFile=assets\app.ico

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel2=This will install [name/ver] on your computer.%n%nRDO Lobby Manager edits Red Dead Redemption 2's startup.meta and boot_launcher_flow.ymt so you can hop into a friend's private lobby without typing the password on the game's on-screen keyboard. Saved passphrases are Fernet-encrypted with a locally generated key that is protected by your Windows account (DPAPI).%n%nClose RDR2 before applying or going public.
FinishedLabelNoIcons=Setup has finished installing [name].
FinishedLabel=Setup has finished installing [name].%n%nRDO Lobby Manager opens in its own window. Your lobbies are stored under your Windows user profile; nothing is uploaded anywhere.

[Tasks]
; Desktop shortcut is offered but unchecked by default: no "checked" or
; "checkedonce" flag. The Start menu entry is always created.
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
; restartreplace is the safety net for upgrade-in-place: if the running exe
; cannot be closed, Windows replaces it on the next restart instead of
; failing the install. The app exposes no mutex, so CloseApplications=yes
; (Restart Manager) is the primary mechanism.
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion restartreplace
Source: "..\README.md"; DestDir: "{app}"; DestName: "README.txt"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "{#MyAppName}.license.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppShortName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppShortName}}"; \
  Flags: nowait postinstall skipifsilent

[UninstallDelete]
; The PyInstaller bundle's _internal cache is ours to remove. User lobby
; data lives under %APPDATA%\RDOLobbyManager and is never touched by the
; uninstaller. version.json is created at install time (not listed in
; [Files]), so remove it explicitly or {app} never becomes empty.
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\version.json"
Type: dirifempty; Name: "{app}"

[Code]
{ -- Detect-install probe ------------------------------------------------

  The Python module src/rdo_lobby_manager/domain/install_detect.py
  already walks Steam libraryfolders.vdf, the Rockstar launcher, and Epic
  manifests to find the install. The wizard calls the frozen exe with
  --detect-install --out <file> and lets it write detect-install.out, so
  the Pascal side never has to know about any of those locations.

  This is a non-interactive ssInstall-time action only. There is no custom
  wizard page: RDR2 path selection lives in the app UI, which already
  supports pointing at the folder later. }

var
  OutputProgressPage: TOutputProgressWizardPage;

{ Auto-update metadata }
procedure WriteVersionInfoFile;
var
  VersionInfo: String;
  VersionInfoFile: String;
  Timestamp: String;
begin
  Timestamp := GetDateTimeString('yyyy-mm-dd hh:nn:ss', '-', ':');
  VersionInfo := '{' + #13#10 +
                 '  "app": "rdo-lobby-manager",' + #13#10 +
                 '  "version": "' + '{#MyAppVersion}' + '",' + #13#10 +
                 '  "installed": "' + Timestamp + '",' + #13#10 +
                 '  "appid": "' + '{#MyAppId}' + '"' + #13#10 +
                 '}';
  VersionInfoFile := ExpandConstant('{app}\version.json');
  { Defensive: the app directory should exist by ssPostInstall, but do not let a
    missing directory turn the write into a silent no-op. }
  ForceDirectories(ExpandConstant('{app}'));
  { Always rewrite: on upgrade the old version.json must not survive. }
  SaveStringToFile(VersionInfoFile, VersionInfo, False);
end;

procedure InitializeWizard();
begin
  { Staged progress page. Created here and shown once during ssInstall so the
    user sees named stages instead of a frozen wizard. }
  OutputProgressPage := CreateOutputProgressPage(
    'Installing RDO Lobby Manager',
    'Please wait while Setup installs the application.');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  OutFile: String;
  ResultCode: Integer;
begin
  if CurStep = ssInstall then
  begin
    { The only legal place to drive the custom progress page: show it once,
      set the initial stage, and set the starting progress. SetText rebuilds
      the page's internal TList, so it must never be called from the
      per-tick CurInstallProgressChanged hook or after the install list is
      finalized. }
    if OutputProgressPage <> nil then
    begin
      OutputProgressPage.Show;
      OutputProgressPage.SetText('Preparing...', '');
      OutputProgressPage.SetProgress(0, 100);
    end;

    { Non-interactive detect-install probe. It writes detect-install.out and
      never shows UI, so it is safe under /VERYSILENT. }
    OutFile := ExpandConstant('{tmp}\detect-install.out');
    if FileExists(ExpandConstant('{app}\{#MyAppExeName}')) then
    begin
      Exec(ExpandConstant('{app}\{#MyAppExeName}'),
           '--detect-install --out "' + OutFile + '"', '', SW_HIDE,
           ewWaitUntilTerminated, ResultCode);
    end;

    { Staged progress updates -- all within ssInstall, before TList finalizes. }
    if OutputProgressPage <> nil then
    begin
      OutputProgressPage.SetText('Installing application files...', '');
      OutputProgressPage.SetProgress(30, 100);

      OutputProgressPage.SetText('Creating shortcuts...', '');
      OutputProgressPage.SetProgress(60, 100);

      OutputProgressPage.SetText('Registering uninstaller...', '');
      OutputProgressPage.SetProgress(80, 100);

      OutputProgressPage.SetText('Finishing up...', '');
      OutputProgressPage.SetProgress(100, 100);
      OutputProgressPage.Hide;
    end;
  end
  else if CurStep = ssPostInstall then
  begin
    { Do not touch the progress page here: the install list has been
      finalized and SetText/SetProgress would index past its range. }
    { Files are extracted by now, so the app directory exists. Write the auto-update
      metadata here -- PrepareToInstall runs before extraction and the
      write would silently fail there. }
    WriteVersionInfoFile;
  end
  else if CurStep = ssDone then
  begin
    if OutputProgressPage <> nil then
      OutputProgressPage.Hide;
  end;
end;

{ Signing is configured through the [Setup] SignTool directive; see the
  commented example there. There is deliberately no PrepareToInstall hook:
  WriteVersionInfoFile is called from CurStepChanged(ssPostInstall), after
  file extraction, so the app directory is guaranteed to exist. }
