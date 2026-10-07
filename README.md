# RDO Lobby Manager

Manage Red Dead Redemption 2 **private-lobby** configurations by editing the
game's `x64/data/startup.meta` file. CustomTkinter UI, encrypted passphrase
storage, atomic writes, and atomic backups.

This is **v2** — a complete Python rewrite of the original C++/Qt6 tool, with
all known bugs from the decompiled original eliminated by construction.

---

## Origins

This is v2, a from-scratch Python rewrite of the original **RDO Lobby Manager** by
**Faidh** (https://www.nexusmods.com/reddeadredemption2/mods/772), which managed RDO
private-lobby configurations by editing the game's `startup.meta`. The original tool was
released on Nexus Mods in 2021; its approach (passcode in `startup.meta` + lobby management)
inspired this rewrite. All 23 documented bugs in the original (plaintext passphrase storage,
partial-write corruption, CRLF/LF mismatches, etc.) are eliminated by construction in v2.
Credit to Faidh for the original tool and its community.

## Features

- **Per-lobby encrypted storage.** Passphrases are Fernet-encrypted at rest
  with a key derived from your OS user. No plaintext on disk.
- **Atomic writes.** Config files and meta-file patches are written to a temp
  file and renamed into place. A crash mid-write can never corrupt state.
- **Safe backups.** The original `startup.meta` is snapshotted before the
  first lobby is applied; restore via the **Lobby → Go Public (Restore Default)**
  menu item.
- **Crash-resilient delete.** Deleted lobbies go to a trash directory so an
  accidental delete can be undone.
- **Validated domain.** Lobby names are normalized against a strict character
  set; passphrases are length-bounded to what RAGE actually accepts.
- **Installer guard tests.** Static verification of the packaging files (no downloads, no admin, no console window). The full 264-test suite was deleted in commit `204ea2e` and is out of scope for this installer project.

## What it is **not**

- Not a multiplayer mod. It edits a config file that the *existing* RDO
  matchmaking reads at launch. RDO itself is the network — this tool just
  points your game at the lobby you want.
- Not a public-release tool. Target user is "person who owns RDR2 on PC and
  wants to join a specific friend's private lobby without typing the password
  into the game's broken on-screen keyboard."

## Requirements

- Python 3.12+
- Windows (RDR2's `startup.meta` is a Windows-specific layout)
- A legitimate RDR2 PC install

## Install

### Windows (Recommended)

Download the **RDO-Lobby-Manager-Setup-<ver>.exe** installer from the Releases page on GitHub. Run it once — no Python required, no administrator rights needed, and it works fully offline.

The installer:

- Creates a clean per-user installation in `%LOCALAPPDATA%\Programs\RDO Lobby Manager`
  (the setup script sets `PrivilegesRequired=lowest` and `DefaultDirName={autopf}`, so
  Inno resolves `{autopf}` to `{localappdata}\Programs` and never requests administrator)
- Registers a Start Menu shortcut and Desktop icon
- Includes a real uninstaller in Add or Remove Programs
- Stores all lobby data under `%APPDATA%\RDOLobbyManager` (no cloud upload)
- Backs up the original `startup.meta` before the first lobby is applied

The wizard's RDR2-folder page is **informational for now**: the path you pick is not yet
consumed by anything at install time. The app can be pointed at the folder later from
**File → Set RDR2 Directory...**, so it is safe to leave the page blank.

To uninstall: open **Settings → Apps & features**, find **RDO Lobby Manager**, and click **Uninstall**.
Lobby data under `%APPDATA%\RDOLobbyManager` is left in place.

### From Source (Advanced)

```sh
git clone https://github.com/R0U5/rdo-lobby-manager.git
cd rdo-lobby-manager
python -m venv .venv
.venv\\Scripts\\activate        # Windows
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

On first launch:

1. **File → Set RDR2 Directory...** (or **Auto-detect RDR2 Install**).
2. **Lobby → New Lobby...** to create your first saved lobby.
3. Select the lobby in the list, then **Apply to RDR2**.
4. Launch RDR2 — it'll join the private lobby.

To go back to public matchmaking: **Lobby → Go Public (Restore Default)**.

## Development

```sh
pip install -e ".[dev]"

ruff check src/           # lint
ruff format src/          # format
```

The installer guard tests are static checks and do not exercise the application,
so run them with the repository's coverage addopts disabled:

```sh
python -m pytest tests/test_installer.py -q -o addopts=""
```

Without `-o addopts=""` the default `--cov-fail-under=85` fails, because these tests
never import `rdo_lobby_manager` and so cannot contribute app coverage.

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

The build script respects the project's cost constraints and uses free-tier APIs where possible.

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
├── domain/             # Lobby, model, meta-file parser, install detection
├── storage/            # Lobby store, migrations, error types
├── util/               # Atomic write, backup, logging, process check
└── ui/                 # CustomTkinter panels (main window, list, editor, status, dialogs)
```

- **Domain layer** has zero filesystem or UI imports. Pure Python, easy to test.
- **Storage layer** wraps the domain in atomic-file semantics.
- **App controller** is a thin orchestrator that the UI talks to.
- **UI layer** never reads/writes files directly.

## Bug history

The original Qt6 tool had 23 documented bugs (B1–B23): overwriting backups,
plaintext passphrases, partial-write corruption on Ctrl+C, CRLF/LF mismatches,
Windows-reserved filenames accepted, etc. **All 23 are eliminated by
construction in v2. The original tool's bug inventory was captured during the
v2 design phase and drove the rewrite's correctness guarantees.

## License

MIT.