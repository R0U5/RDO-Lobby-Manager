# RDO Lobby Manager

Manage Red Dead Redemption 2 **private-lobby** configurations by writing the
game's real private-session files: `x64/data/startup.meta` and
`x64/boot_launcher_flow.ymt`. CustomTkinter UI, encrypted passphrase storage,
atomic writes, and per-install backups.

This is **v2** — a complete Python rewrite of the original C++/Qt6 tool by
**Faidh** (Nexus Mods 772), using the same private-lobby mechanism as the
community `private-session` scripts and later versions of the original tool.

---

## How the private lobby works

Red Dead Online has no official "join by passphrase" button. The workaround
everyone uses is to change the game files the game hashes when it starts:

1. `<RDR2>/x64/data/startup.meta` is replaced with a fixed data-file manifest
   that registers `platform:/boot_launcher_flow.#mt` as `boot_flow/boot_launcher_flow`.
2. `<RDR2>/x64/boot_launcher_flow.ymt` is written with a boot-flow graph that
   sends the game straight to the account picker.
3. A shared passphrase is appended to `startup.meta` as an XML comment:
   `<!-- your-passphrase -->`. At launch RDR2 hashes its data files; players
   whose files produce the same hash are matched into the same lobby.

Clicking **Go Public** restores what was there before the first apply (or
deletes `startup.meta` if the install originally had none, which makes the
game regenerate its default file) and removes `boot_launcher_flow.ymt`.

Both files are written as UTF-8 without BOM with Windows CRLF line endings,
and are replaced atomically (temp file + rename).

### Token format

The token is the block of XML comments at the end of `startup.meta`:

```xml
<!-- my-passphrase -->
```

With the default lobby number (`1`) and extra uniqueness (`0`) this is
byte-for-byte what the community script writes, so lobbies created by this
app are compatible with friends using that script.

When a lobby uses a non-default number, or you set extra uniqueness, one
extra comment is appended after the passphrase:

```xml
<!-- my-passphrase -->
<!-- rdo-lobby:number=2;unique=3 -->
```

Both comment lines change the game's file hash, so friends must share the
same **passphrase**, **lobby number**, and (if used) **extra uniqueness**.
With the defaults the extra comment is omitted entirely.

Passphrases are taken literally — leading/trailing spaces and letter case
all matter. They may be 1–256 characters and cannot contain `--`, newlines,
or other control characters (those are illegal inside an XML comment).
A lobby number must be between 1 and 32; extra uniqueness is 0–10.

### Backups and restoring

Before the first apply for an install, the app saves that install's original
`startup.meta` and `boot_launcher_flow.ymt` (or records that they were
absent) under:

```
%APPDATA%\RDOLobbyManager\meta_backups\<hash-of-install-path>\
```

The backup is captured once and never overwritten; applying other lobbies
reuses it. A legacy `x64/data/startup.meta.original` created by the original
tool is recognised as the pristine original. **Go Public** restores the
saved files, and **Clear Backup** (only available while public) deletes the
saved copy.

> Always click **Go Public** before verifying game files or updating the game
> if you want the normal files back.

### Security hardening

Beyond the local threat model (same-user malware can always read your
passphrases or edit game files directly), the app adds these safeguards:

- **Owner-only app data.** `%APPDATA%\RDOLobbyManager` and its subfolders get
  an explicit ACL granting full control only to the current user, SYSTEM and
  Administrators; POSIX directories use mode `0700`. The encryption key is
  DPAPI-wrapped on Windows and `0600` on POSIX. A raw 32-byte key from an
  older build keeps working. DPAPI-wrapped keys cannot be read after copying
  the data folder to another user account or machine.
- **Race-safe key creation.** The first-run key is linked into place
  exclusively, so two instances starting together cannot overwrite each
  other's key.
- **Contained writes.** Applying or going public refuses to follow a symlink
  or junction inside the RDR2 install (for example a linked `x64` folder) and
  never modifies files outside the chosen install root. Auto-detection and
  manual path validation reject UNC paths and mapped network drives.
- **Trash restore checks.** Undo/restore only accepts regular `.lobby` files
  that sit directly inside this app's `.trash` folder.
- **Backup integrity.** `manifest.json` stores the SHA-256 of each backed-up
  file. If a backup is missing or modified, **Go Public** refuses to restore
  it rather than writing corrupt data. If an apply fails halfway (for example
  the meta write fails after the boot-flow write), the previous state is
  restored automatically.
- **Hardened CI.** The build workflow runs with read-only repository
  permissions; only a separate release job on version tags can write to the
  repository. Every third-party action is pinned to a full commit SHA.

## Features

- **Real private-lobby mechanism.** Writes the correct `startup.meta` +
  `boot_launcher_flow.ymt` pair with the community-compatible token format.
- **Automatic RDR2 detection.** Finds installs from Steam (registry entry,
  default libraries, every library in `libraryfolders.vdf`, and legacy
  `config.vdf` entries), Epic Games Store manifests, and Rockstar Launcher
  registry entries / default folders. A manual folder picker and a multi-install
  chooser are always available, and selecting an `x64` subfolder is normalised
  to the install root. On first launch (or when the saved path goes stale) a
  valid install is auto-selected.
- **Modern dark dashboard UI.** Sidebar lobby cards with an ACTIVE badge, a
  live session card ("Public lobby" vs "Private lobby: <name>"), inline lobby
  editor with show/hide passphrase, lobby number selector, notes, game-running
  indicator, status bar with Undo for deletes, and a Trash restore dialog.
- **Per-lobby encrypted storage.** Passphrases are Fernet-encrypted at rest
  with a key kept in the per-user data directory. On Windows the key file is
  wrapped with DPAPI (current-user scope) and the data folder gets an
  owner-only ACL; on POSIX the key is `0600` and app folders are `0700`.
- **Masked passphrase display.** The active lobby's passphrase is hidden in
  the session card until you click **Show**; **Copy** puts it on the clipboard
  for sending to friends.
- **Atomic writes.** Config, lobby files and game files are written to a temp
  file and renamed into place. A failed write never corrupts the previous file.
- **Crash-resilient delete.** Deleted lobbies go to a trash folder and can be
  restored from the Trash dialog or the status-bar Undo button.
- **Validated domain.** Lobby names use a strict character set; passphrases
  are length-bounded and XML-comment safe; lobby numbers are range checked.
- **Installer guard tests.** Static verification of the packaging files (no
  downloads, no admin, no console window).

## What it is **not**

- Not a multiplayer mod. It edits files the *existing* RDO matchmaking reads at
  launch. RDO itself is the network — this tool just points your game at the
  lobby you want.
- Not a general-purpose boot-flow editor. The boot files it writes are a
  fixed template that bypasses the normal RDR2 lobby browser and sends the
  game directly to the account picker (required for private-lobby play).
- Not affiliated with Rockstar Games. This is an independent, fan-made tool.

## Requirements

- Python 3.12+ (only when running from source)
- Windows (the auto-detection and game paths are Windows-specific)
- A legitimate RDR2 PC install
- **RDR2 must be closed** while applying or going public (the app refuses to
  touch the files while `RDR2.exe` / `PlayRDR2.exe` is running; Steam and
  Rockstar launchers in the background do not block it)

## Install

### Windows (Recommended)

Download the **RDO-Lobby-Manager-Setup-<ver>.exe** installer from the Releases page on GitHub. Run it once — no Python required, no administrator rights needed, and it works fully offline.

The installer:

- Creates a clean per-user installation in `%LOCALAPPDATA%\Programs\RDO Lobby Manager`
  (the setup script sets `PrivilegesRequired=lowest` and
  `DefaultDirName={localappdata}\Programs\...`, so it never requests administrator)
- Uses a minimal wizard (Welcome → Tasks → Install → Finish; the folder page
  only appears if you choose to relocate the install)
- Adds a Start Menu shortcut and offers an optional Desktop shortcut
  (unchecked by default)
- Closes a running copy for in-place upgrades (`CloseApplications=yes`,
  `RestartApplications=no`, `restartreplace`) and skips message boxes in
  silent installs (`/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`)
- Includes a real uninstaller in Add or Remove Programs
- Stores all lobby data under `%APPDATA%\RDOLobbyManager` (no cloud upload)
- Backs up the original game files before the first lobby is applied

There is no RDR2-folder page in the installer. The app auto-detects the game on
first launch (or you can point it manually from **Change Game Folder**).

To uninstall: open **Settings → Apps & features**, find **RDO Lobby Manager**, and click **Uninstall**.
Lobby data under `%APPDATA%\RDOLobbyManager` is left in place.

### From Source (Advanced)

```sh
git clone https://github.com/R0U5/rdo-lobby-manager.git
cd rdo-lobby-manager
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -e .
```

Then run:

```sh
python -m rdo_lobby_manager
```

## Run

```sh
python -m rdo_lobby_manager
```

On first launch the app tries to find RDR2 automatically. Then:

1. If the game folder shown under **Install & Settings** is wrong, click
   **Auto-detect** (choose between installs if several are found) or
   **Change Folder…** to pick it manually.
2. Click **+ New Lobby**, enter a name, the shared passphrase, and the lobby
   number (leave it at `1` unless you need a second simultaneous lobby for
   the same passphrase).
3. Select the lobby and click **Apply to RDR2** (or double-click the sidebar
   card). The current-session card switches to *Private lobby*. The sidebar
   also has **Edit**, **Delete**, and **Trash** buttons for managing saved lobbies.
4. Start RDR2 — it launches into the private lobby. Friends use the same
   passphrase and lobby number in their own copy of the app.
5. To return to normal matchmaking, close RDR2 and click **Go Public**, then
   start the game again.

Keyboard shortcuts: `Ctrl+N` new lobby, `Ctrl+Enter` apply selected lobby,
`Ctrl+S` save changes, `Ctrl+O` change folder, `Ctrl+D` auto-detect,
`Ctrl+T` trash, `Ctrl+F5` go public, `F5` refresh.

If extra uniqueness is enabled, it is written on the next apply and shown on
the session card; everyone in the group must use the same value.

## Development

```sh
pip install -e ".[dev]"

ruff check src/ tests/   # lint
ruff format src/ tests/  # format
```

Run the test suite with:

```sh
python -m pytest -q -o addopts=""
```

(`-o addopts=""` disables the repository's default coverage gate for quick
focused runs; on Windows you may also need `--basetemp <writable-dir>` if
your `%TEMP%` pytest folder is inaccessible.)

The installer guard tests are static checks; to run only those:

```sh
python -m pytest tests/test_installer.py -q -o addopts=""
```

## Code Signing (Maintainers)

The installer is configured for Authenticode signing. To sign the installer:

1. Obtain a code signing certificate (EV code signing certificate recommended)
2. Install the certificate in the Windows Certificate Store
3. Run the build script with the `-Sign` parameter:

```powershell
packaging\build-installer.ps1 -Sign
```

The signing process uses `signtool` with SHA256 and a timestamp from Digicert.
`-Sign` fails the build (exit 1) if `signtool` is missing, no suitable certificate is in the
user or machine store, or signing errors — it never silently produces an unsigned installer.

## CI Build

The installer is built automatically on every tag push via GitHub Actions:
- The workflow runs on `windows-latest`
- It builds the PyInstaller executable and Inno Setup installer
- Runs the installer guard tests
- Uploads the installer as an artifact
- Attaches the installer to the release (on tag push)

**Maintainer note — version validation.** Both the workflow and `packaging/build-installer.ps1`
reject any version outside `^[0-9A-Za-z.\-]+$` before it is used in a file name or an Inno
`/DMyAppVersion=` define. A `workflow_dispatch` version arrives via the `INPUT_VERSION`
environment variable rather than being interpolated into PowerShell, so a crafted value cannot
inject commands or path separators.

## Architecture

```
src/rdo_lobby_manager/
├── app.py              # Application controller — glue between domain/storage/UI
├── config/             # Paths, crypto (Fernet)
├── domain/             # Lobby model, meta_file (templates/token/backup), install detection
├── storage/            # Lobby store, migrations, error types
├── util/               # Atomic write, backup, logging, process check
└── ui/                 # CustomTkinter: theme, main window, sidebar list, editor, status bar, dialogs
```

- **Domain layer** has zero filesystem or UI imports. Pure Python, easy to test.
- **Storage layer** wraps the domain in atomic-file semantics.
- **App controller** is a thin orchestrator that the UI talks to.
- **UI layer** never reads/writes files directly; every action goes through the controller.

The XML templates live in `domain/meta_templates.py` as plain Python strings, so
they bundle cleanly with PyInstaller without extra data files.

## Origins & bug history

The original Qt6 tool had 23 documented bugs (B1–B23): overwriting backups,
plaintext passphrases, partial-write corruption on Ctrl+C, CRLF/LF mismatches,
Windows-reserved filenames accepted, etc. v2 eliminates those by construction
and additionally uses the real boot-flow private-lobby files rather than the
early passcode-line format. Credit to Faidh for the original tool and its
community.

## License

MIT.
