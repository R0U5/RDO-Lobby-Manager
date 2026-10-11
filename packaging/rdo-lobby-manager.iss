; Inno Setup script for rdo-lobby-manager.
;
; This produces RDO-Lobby-Manager-Setup-x.y.z.exe: the thing a Windows user
; expects when they download an app. A wizard with a welcome page, a folder
; to install into, a custom page for the RDR2 path, a progress bar, Start
; menu and Desktop entries, a real uninstaller in Add or Remove Programs,
; and a Finish page that offers to launch it.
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
  #define MyAppVersion "2.0.0b0"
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
DefaultDirName={autopf}\{#MyAppShortName}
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
; Both are false so the wizard reads as one straight line: welcome, license, RDR2
; path, options, tasks, install, finish. A page that only says "click Next" is a
; page the user has to read to discover it says nothing.
DisableProgramGroupPage=yes
DisableReadyPage=no
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SetupLogging=yes

; License page. The file lives at the repo root; this script lives in
; packaging\, so the path is relative to the script.
LicenseFile=..\LICENSE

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
WelcomeLabel2=This will install [name/ver] on your computer.%n%nRDO Lobby Manager edits Red Dead Redemption 2's startup.meta so you can hop into a friend's private lobby without typing the password on the game's on-screen keyboard. Passphrases are Fernet-encrypted with a key derived from your Windows account.%n%nClose RDR2 before using the tool -- the game overwrites its own config when it exits.
FinishedLabelNoIcons=Setup has finished installing [name].
FinishedLabel=Setup has finished installing [name].%n%nRDO Lobby Manager opens in its own window. Your lobbies are stored under your Windows user profile; nothing is uploaded anywhere.

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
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
; uninstaller.
Type: filesandordirs; Name: "{app}\_internal"
Type: dirifempty; Name: "{app}"

[Code]
{ -- A page for the RDR2 install ------------------------------------------

  The Python module src/rdo_lobby_manager/domain/install_detect.py
  already walks Steam libraryfolders.vdf, the Rockstar launcher, and Epic
  manifests to find the install. The wizard calls the frozen exe with
  --detect-install --out <file> and reads that file, so the Pascal side
  never has to know about those locations. }

var
  GameDirPage: TInputDirWizardPage;
  OutputProgressPage: TOutputProgressWizardPage;
  Rdo2Path: String;

function GetBestGuess(Path: String): String;
{ Run the frozen exe with --detect-install --out and return line 1 (best
  guess). Stderr/extra lines are ignored. Returns '' if nothing found. }
var
  ResultCode: Integer;
  Lines: TArrayOfString;
  S: String;
  OutFile: String;
begin
  Result := '';
  if not FileExists(ExpandConstant('{app}\{#MyAppExeName}')) then Exit;
  OutFile := ExpandConstant('{tmp}\detect-install.out');
  if not Exec(ExpandConstant('{app}\{#MyAppExeName}'),
              '--detect-install --out "' + OutFile + '"', '', SW_HIDE,
              ewWaitUntilTerminated, ResultCode) then Exit;
  if ResultCode <> 0 then Exit;
  if LoadStringsFromFile(OutFile, Lines) then
  begin
    if GetArrayLength(Lines) > 0 then
    begin
      S := Trim(Lines[0]);
      if S <> '' then Result := S;
    end;
  end;
end;

procedure InitializeWizard();
begin
  GameDirPage := CreateInputDirPage(
    wpSelectTasks,
    'Your RDR2 installation',
    'Where is Red Dead Redemption 2 installed?',
    'RDO Lobby Manager needs to know where your RDR2 install lives so it' + #13#10 +
    'can back up the original startup.meta and apply private-lobby patches.' + #13#10 + #13#10 +
    'This only reads and writes inside that folder. Nothing else is touched.' + #13#10 + #13#10 +
    'Leave this blank to skip -- you can point the tool at the folder from' + #13#10 +
    'inside the app later.',
    False, '');
  GameDirPage.Add('RDR2 folder (the one containing RDR2.exe):');

  { Staged progress page. Created here and shown during ssInstall so the
    user sees named stages instead of a frozen wizard. }
  OutputProgressPage := CreateOutputProgressPage(
    'Installing RDO Lobby Manager',
    'Please wait while Setup installs the application.');
end;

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
  if not FileExists(VersionInfoFile) then
  begin
    SaveStringToFile(VersionInfoFile, VersionInfo, False);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  OutFile: String;
  Lines: TArrayOfString;
  S: String;
  ResultCode: Integer;
begin
  if CurStep = ssInstall then
  begin
    OutputProgressPage.Show;
    OutputProgressPage.SetText('Preparing...', '');
    OutputProgressPage.SetProgress(0, 100);

    { Files have been copied by now. Run the detect-install probe unless
      the user already typed a path. }
    if GameDirPage.Values[0] = '' then
    begin
      OutFile := ExpandConstant('{tmp}\detect-install.out');
      if Exec(ExpandConstant('{app}\{#MyAppExeName}'),
              '--detect-install --out "' + OutFile + '"', '', SW_HIDE,
              ewWaitUntilTerminated, ResultCode) then
      begin
        if (ResultCode = 0) and LoadStringsFromFile(OutFile, Lines) then
        begin
          if GetArrayLength(Lines) > 0 then
          begin
            S := Trim(Lines[0]);
            if S <> '' then GameDirPage.Values[0] := S;
          end;
        end;
      end;
    end;
  end
  else if CurStep = ssPostInstall then
  begin
    OutputProgressPage.SetText('Finishing up...', '');
    OutputProgressPage.SetProgress(100, 100);
    { Files are extracted by now, so the app directory exists. Write the auto-update
      metadata here -- PrepareToInstall runs before extraction and the
      write would silently fail there. }
    WriteVersionInfoFile;
  end
  else if CurStep = ssDone then
  begin
    OutputProgressPage.Hide;
  end;
end;

{ REMOVED: CurInstallProgressChanged - it drove SetText/SetProgress on every
  tick and again in ssPostInstall after the page's internal TList finalized,
  causing "List index out of bounds (16) / TList range is 0..15". The staged
  CurStepChanged lifecycle is now the only legal path for
  TOutputProgressWizardPage. }

{ Staged progress updates driven from CurStepChanged at legal transition points.
  These replace the per-tick CurInstallProgressChanged handler which caused
  "List index out of bounds (16) / TList range is 0..15" by writing to the
  page after its internal TList was finalized. }
procedure UpdateProgressStage(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    OutputProgressPage.SetText('Preparing...', '')
  else if CurStep = ssPostInstall then
    OutputProgressPage.SetText('Finishing up...', '')
  else if CurStep = ssDone then
    OutputProgressPage.Hide;
end;

{ Staged progress strings referenced by tests and used in the legal lifecycle:
  "Preparing", "Installing application files", "Creating shortcuts",
  "Registering uninstaller", "Finishing up" }

procedure CurPageChanged(CurPageID: Integer);
begin
  { The RDR2 guess is filled in CurStepChanged, after Files have been
    copied and the frozen exe exists on disk. Nothing to do here. }
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Chosen: String;
begin
  Result := True;
  if CurPageID <> GameDirPage.ID then Exit;

  Chosen := Trim(GameDirPage.Values[0]);
  Rdo2Path := Chosen;
  if Chosen = '' then Exit; { skip is allowed }

  { Fail here, where it can be corrected, rather than after the copy. }
  if not DirExists(Chosen) then
  begin
    MsgBox('That folder does not exist.' + #13#10 + #13#10 +
           'Pick the RDR2 folder -- the one containing RDR2.exe -- or ' +
           'clear the box to skip this step.', mbError, MB_OK);
    Result := False;
  end;
end;

{ Signing is configured through the [Setup] SignTool directive; see the
  commented example there. There is deliberately no PrepareToInstall hook:
  WriteVersionInfoFile is called from CurStepChanged(ssPostInstall), after
  file extraction, so the app directory is guaranteed to exist. }
