# BRIEF — RDO Lobby Manager: production Windows installer (2026-10-06)

**Owner:** Lars (opencode agent). **PM:** Goblin. **Security gate:** Hackerman (after build).
**Repo:** `/home/goblin/.openclaw/workspace/rdo-lobby-manager` (branch base `main`).
**Branch to work on:** `installer-v2` (do NOT commit to `main`).

---

## Goal (restated)

Ship a production-quality, consumer-friendly, single-`.exe` Windows installer for the
RDO Lobby Manager (Python 3.12+ / CustomTkinter) that installs with one click, launches
the GUI with **no console window**, looks like a modern Microsoft/Google-style wizard,
works fully offline, registers a clean uninstaller, is signing-ready, and carries version
metadata for future updates.

**Architecture decision (PM, settled):** keep the existing **PyInstaller frozen exe**
approach wrapped by the existing **Inno Setup** script. The target machine needs no
Python. This is the smallest, most robust, fully-offline, no-admin path and it extends the
work already in the repo. Do NOT build a bundled-Python/venv installer, and do NOT switch
to NSIS.

**Hard constraint:** do **NOT** change application code. `src/rdo_lobby_manager/**` must
not be modified (one narrow exception: nothing — treat it as frozen). All work is in
`packaging/`, `.github/workflows/`, `tests/`, `README.md`, `pyproject.toml` packaging metadata.

---

## Current state (verified by PM recon — read it, don't re-derive blindly)

- `packaging/rdo-lobby-manager.spec` — PyInstaller spec. **BUG to fix:** builds the single
  `RdoLobbyManager.exe` with `console=True` → a console window DOES appear on launch.
  It serves `--detect-install` and `--selftest` by printing to stdout (the .iss scrapes it).
- `packaging/rdo-lobby-manager.iss` — Inno Setup 6 script. Has: welcome page, custom RDR2
  dir page, desktop-icon task, Start Menu + uninstall entries, `PrivilegesRequired=lowest`,
  `WizardStyle=modern`, `AppId` GUID, uninstall cleanup. **Missing / to fix:** no
  license-page wiring that we control, no branded wizard imagery, no staged progress page,
  a fragile stdout-scrape `ExecCaptureStdout`, `GetBestGuess` early-returns before the exe
  exists, no version-resource/`version.json`, no `SignTool` hooks.
- `packaging/launcher.py` — packaging entry point. Handles `--selftest` / `--detect-install`
  via `print()` (breaks under `console=False`) and bare-run → GUI.
- `.github/workflows/build-windows.yml` — builds on `windows-latest`. **BUG to fix:** the
  version expression `github.ref_name == 'refs/tags/v*'` is an invalid/literal compare
  (never matches); and the workflow never runs tests. Also runs `--selftest` via stdout.
- `tests/` — **the entire test suite was deleted** in commit `204ea2e`; only stale
  `cpython-314` `.pyc` caches remain. `tests/test_installer.py` (the guard test cited by
  `packaging/install-from-source.ps1`) no longer exists. README still claims "264 tests".
- `pyproject.toml` `[project.optional-dependencies].dev` = `["ruff>=0.6.0"]` only — no
  pytest, so the pytest addopts (`--cov=...`) can't even run. Fix the dev extras so the
  installer test contract is runnable.
- No app icon asset, no wizard BMP assets exist in the repo.
- `packaging/install-from-source.ps1` + `Install.bat` + `Start RDO Lobby Manager.bat`
  are the **from-source** path (a clone + local `.venv`). Keep them working; the two
  hard-won rules in the .ps1 header (all paths from repo-root; file stays ASCII) must hold.

---

## Deliverables (exact files)

### 1. `packaging/rdo-lobby-manager.spec` — no console window
- Build the GUI exe with **`console=False`** (windowed). No console may ever appear on
  launch or `--detect-install`.
- Add a Windows **version resource** (`version=` pointing at a new
  `packaging/version_info.txt` generated from the app version — see #5) so the exe shows
  version/publisher in Properties.
- Add the app **icon** (`icon=`) once generated (see #6).
- Keep `collect_data_files("customtkinter", includes=["assets/**"])` and the cryptography
  hidden-imports — they are load-bearing (broken-Tk bug otherwise).
- Keep single-file or onedir — whichever the existing build produces; do not regress the
  `--selftest`/`_internal` cleanup expectations already coded in the .iss.

### 2. `packaging/launcher.py` — file-based IPC, stdout-safe
- Under `console=False`, `sys.stdout` may be `None`; `print()` can raise. Introduce a
  **file-based output contract** for the two non-GUI modes instead of stdout scraping:
  - `RdoLobbyManager.exe --selftest --out <path>` → writes the selftest report to `<path>`
    (and still returns exit code 0 on success / 1 on failure).
  - `RdoLobbyManager.exe --detect-install --out <path>` → writes the same contract the
    .iss expects (line 1 = best-guess path or empty; line 2+ = `path\tsource`) to `<path>`.
  - Keep behaviour sane if `--out` is omitted (fall back to a temp file + exit code; never
    crash on a missing stdout).
- Bare run → GUI, as today. Do not change the GUI launch path.

### 3. `packaging/rdo-lobby-manager.iss` — modern, branded, staged wizard
- Wire the **license page** to the repo `LICENSE` (`LicenseFile=`), placed so the wizard
  flows: Welcome → License → Destination → Components/Tasks → RDR2 dir → Ready → Install
  (staged progress) → Finish.
- **Components/Tasks:** keep `desktopicon`; ensure a clear Start Menu shortcut is always
  created and the uninstall entry is registered.
- **Finish page:** must offer a **"Launch RDO Lobby Manager now"** checkbox (the existing
  `[Run] ... postinstall skipifsilent` gives this — verify it reads well and launches the
  GUI with no console).
- **Branded visuals:** use `WizardImageFile` + `WizardSmallImageFile` (BMP assets from #6)
  and `SetupIconFile` (the .ico). Verify the Inno version's required image format and
  dimensions; document what the build generates.
- **Staged progress:** replace the fragile stdout scrape with the new `--out` contract, and
  give the install step **named stages with friendly text** — e.g. *Preparing*,
  *Installing application files*, *Creating shortcuts*, *Registering uninstaller*,
  *Finishing up* — via a custom progress page (`CreateOutputProgressPage` /
  `TOutputProgressWizardPage`) or `CurInstallProgressChanged`+`CurPageChanged`, whichever
  is implementable and verifiable. Each stage must update the progress bar and be visible.
- **Friendly failure state:** if file copy/verify fails, show a clear message (not a raw
  Pascal exception). Keep the "leave RDR2 folder blank to skip" behaviour of the RDR2 page.
- **Uninstall:** keep `UninstallDisplayIcon`/`UninstallDisplayName`, remove `{app}` and the
  `_internal` cache; **never** touch `%APPDATA%\RDOLobbyManager` (user lobby data). Verify
  no temp files are left behind.
- **Auto-update metadata:** write `{app}\version.json` during install containing at least
  `{"app":"rdo-lobby-manager","version":"<MyAppVersion>","installed":"<ISO8601>","appid":"<AppId>"}`.
  Keep the `AppId` GUID stable so future versions upgrade in place.
- **Signing-ready:** add a commented/parameterised `SignTool=` directive and the standard
  `SignedUninstaller` setup so the output is compatible with Authenticode signing. Do not
  invent a certificate; make it opt-in via `/DSign` or a documented build-script switch.

### 4. `packaging/build-installer.ps1` — one local build command
- Windows PowerShell script that: creates/uses a build venv, `pip install -e ".[build]"`,
  generates assets (#6) + version metadata (#5), runs `pyinstaller ... --noconfirm --clean`,
  runs the `--selftest --out` smoke test (fail the build on non-zero), runs
  `iscc /DMyAppVersion=<ver>`, and prints the output path
  `dist\RDO-Lobby-Manager-Setup-<ver>.exe`.
- Optional `-Sign` parameter that shells out to `signtool sign /fd sha256 /tr <ts-url> /td sha256 ...`
  only when supplied, and exits with a clear message if signing is requested but no cert is
  configured. **ASCII-only file** (the .ps1 rule).
- Resolve all paths from the repo root (the parent of `packaging\`), never from the script dir.

### 5. Version metadata (auto-update ready)
- Add `packaging/version_info.txt` (PyInstaller VSVersionInfo) **and** a small generator so
  the versioned fields come from one source of truth (read `rdo_lobby_manager.__version__`
  or accept `/DMyAppVersion`). Keep the version string consistent across: `pyproject.toml`
  project.version, `__init__.__version__`, `version_info.txt`, the .iss `AppVersion`, and
  the output filename.

### 6. Branded assets (icon + wizard images)
- Add `packaging/make_assets.py` that deterministically generates, from code (Pillow or
  stdlib where possible; document the dependency): `packaging/assets/app.ico` (multi-size),
  `packaging/assets/wizard.bmp`, `packaging/assets/wizard-small.bmp`. Keep it simple,
  legible, on-brand (dark, cyan accent — matches the existing source-installer palette).
- Assets are build inputs, not committed binaries (or commit them if generation is
  non-deterministic — state which and why). The build script + CI must generate them before
  `iscc` runs.
- If Pillow cannot be added offline/cleanly, fall back to committing minimal generated BMPs
  and .ico produced once, with the generator kept for reproducibility.

### 7. `.github/workflows/build-windows.yml` — real CI
- Fix version stamping for tags (use `startsWith(github.ref, 'refs/tags/v')` / a computed
  step, not a literal `==` compare).
- Add a **test step** that installs dev extras and runs the installer guard tests.
- Update the smoke test to the `--selftest --out` contract (assert exit 0 AND the out-file
  reports success).
- Build the exe → installer; **fail the job** if `dist/RDO-Lobby-Manager-Setup-*.exe` is
  missing (already partially there).
- Keep uploading the artifact; keep the release attach on tags.
- Add a `windows-latest` job that does NOT require network for the install step (the
  installer must be self-contained — assert the .iss has no download directives, per the
  tests).

### 8. `tests/test_installer.py` (+ `tests/conftest.py`) — the guard test contract
Recreate these (plain `pytest`, no coverage plugin needed for them to pass). Static
assertions, no Windows required, must run on this Linux box:
- `.iss`: `PrivilegesRequired=lowest`; `AppId` present; `UninstallDisplayName` +
  `UninstallDisplayIcon` present; `LicenseFile` wired to `LICENSE`; `OutputBaseFilename`
  starts with `RDO-Lobby-Manager-Setup-`; a Finish-page launch checkbox exists
  (`postinstall`/`skipifsilent` on a `[Run]` entry targeting the exe); **no download
  primitives** (assert absence of `URLDownloadToFile`, `idpAddFile`, `InnoDownloadPlugin`,
  `DownLoadFile`, `DownloadTemporaryFile`, or any `[Files]` `Source:` that is an HTTP(S) URL).
- `.spec`: the GUI EXE has `console=False`; `icon=` set; `version=` set; customtkinter
  assets collected.
- `launcher.py`: supports `--out` for both `--selftest` and `--detect-install`; no
  stdout-only contract.
- workflow YAML: parses; contains the test step + smoke step + artifact upload; version
  stamping uses a valid expression.
- `build-installer.ps1` and `make_assets.py` exist; `.ps1` is **ASCII-only** (mirror the
  rule the deleted test enforced) and all its paths derive from the repo root.
- `version` consistency: `pyproject.toml`, `__init__.py`, `version_info.txt` agree
  (allow the PyInstaller/`/DMyAppVersion` override pattern; assert the base string matches).
- Add `pytest`, `pytest-cov`, `pyyaml` to `[project.optional-dependencies].dev` (and
  `mypy` if you wire type-checking) so `pip install -e ".[dev]"` actually enables the
  contract. Ensure `python -m pytest tests/ -q` runs (the pyproject addopts include
  `--cov`; if `pytest-cov` is in dev extras that is fine on CI; locally PM will run with
  `-p no:cacheprovider` — make sure plain collection works).

### 9. `README.md` — install instructions
- Add a **Install (Windows)** section: download `RDO-Lobby-Manager-Setup-<ver>.exe` from
  Releases, run it, no Python required, offline-friendly, no admin, where lobbies are
  stored, how to uninstall. Keep the existing from-source section.
- Correct the "264 tests" claim to match reality (or state the installer test suite).
- Document code signing for maintainers (brief) and the CI build.

---

## Test contract / acceptance

Static + CI (this Linux host cannot compile Inno/PyInstaller output):
1. `python -m pytest tests/test_installer.py -q` → all green (runs here).
2. `python -m ruff check packaging/ tests/` → clean (repo ruff config).
3. YAML/`.iss` structure parses; guard assertions above hold.
4. CI job on `windows-latest` produces `dist/RDO-Lobby-Manager-Setup-<ver>.exe` and the
   `--selftest --out` smoke test passes.
5. **Cannot be verified here (state as UNVERIFIED):** install on a clean Windows 10/11 VM,
   Start-Menu launch, no-console-at-runtime, uninstaller. Billy/CI must confirm this. Do NOT
   claim it as done.
6. Hackerman security review (after build): no arbitrary code execution in the installer,
   `PrivilegesRequired=lowest` (no elevation), no downloads, no leftover temp files, no
   secrets, signed-ready hooks don't weaken anything.

---

## Exclusions (do NOT do)
- No application-code changes (`src/rdo_lobby_manager/**` untouched).
- No bundled-Python/venv installer, no NSIS rewrite.
- No restoring the deleted 264-test suite (out of scope) — only the installer guard tests.
- No network/`winget`/download during install; no auto-update *implementation* (metadata only).
- No secrets, no certificate, no PII in package metadata (repo already de-PII'd at `d6df342`).
- No pushes to `main`.

---

## Tooling rules (opencode sandbox — read carefully)
- Available tools: `bash, edit, glob, grep, read, skill, task, todowrite, webfetch, write`.
  Use the **bash** tool for ALL shell work (git, mkdir, pytest, python). Never call
  exec/ls/mkdir as tools.
- **Do not read or write any path outside the repo cwd** — the sandbox auto-rejects it.
  Stage ALL scratch files INSIDE the repo at `tmp/installer-v2/`, never in `/tmp` or outside.
  If you must inspect something outside the repo, use the bash tool (`cat`, `grep`, `ls -la`)
  against it — but for this task everything you need is in-repo.
- **git commit after each logical unit** — a commit is your checkpoint; do not leave a
  feature uncommitted. Commit messages: `installer: <what>`.
- ASCII-only for `.ps1`/`.bat`. Prefer ASCII in `.iss` (Inno handles UTF-8, but the source
  installers learned the hard way).

## Report when done
Write a short summary (as the final commit body or `packaging/README.md`):
files changed, exact build commands, what generation/asset steps exist, what CI does,
what remains UNVERIFIED (the clean-VM acceptance), and any assumption you had to make.
Then stop. The PM (Goblin) reviews the diff, Specs runs QA, Hackerman reviews security.
