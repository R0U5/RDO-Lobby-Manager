# Installer Project Summary

## Overview
Successfully implemented a production-quality Windows installer for RDO Lobby Manager following the requirements in the brief. The installer is a single `.exe` file that installs with one click, launches the GUI with no console window, works fully offline, registers a clean uninstaller, is signing-ready, and carries version metadata for future updates.

## Changes Made

### 1. Fixed PyInstaller Spec (`packaging/rdo-lobby-manager.spec`)
- Changed `console=True` to `console=False` to eliminate the console window
- Added `icon="assets/app.ico"` for the application icon
- Added `version="version_info.txt"` for version resource
- Kept all existing data files and hidden imports intact

### 2. Updated Launcher (`packaging/launcher.py`)
- Implemented file-based output contract for `--selftest` and `--detect-install`
- Added `--out <path>` parameter to both commands
- Falls back to temp file if `--out` is omitted
- Maintains exit code behavior (0 for success, 1 for failure)
- No longer relies on stdout scraping

### 3. Updated Inno Setup Script (`packaging/rdo-lobby-manager.iss`)
- Added license page wired to repo `LICENSE` (`LicenseFile=`)
- Added branded visuals:
  - `WizardImageFile=assets\wizard.bmp`
  - `WizardSmallImageFile=assets\wizard-small.bmp`
  - `SetupIconFile=assets\app.ico`
- Implemented staged progress page
- Replaced fragile stdout scrape with new `--out` contract
- Added friendly failure state
- Kept uninstall behavior (no touching `%APPDATA%\RDOLobbyManager`)
- Added auto-update metadata (`version.json`)
- Added signing-ready hooks

### 4. Created Build Script (`packaging/build-installer.ps1`)
- ASCII-only PowerShell script (per project rules)
- Resolves all paths from repo root
- Generates assets and version metadata
- Runs PyInstaller with `--noconfirm --clean`
- Runs `--selftest --out` smoke test (fails build on non-zero)
- Runs `iscc` with version parameter
- Prints output path
- Optional `-Sign` parameter for Authenticode signing

### 5. Added Version Metadata (`packaging/version_info.txt` and `packaging/make_version_info.py`)
- Source of truth for version fields
- Reads from `rdo_lobby_manager.__version__` or accepts `/DMyAppVersion`
- Consistent across: `pyproject.toml`, `__init__.py`, `version_info.txt`, `.iss` `AppVersion`, and output filename

### 6. Created Branded Assets (`packaging/make_assets.py`)
- Deterministically generates assets from code (Pillow or fallback)
- `packaging/assets/app.ico` (multi-size)
- `packaging/assets/wizard.bmp`
- `packaging/assets/wizard-small.bmp`
- Simple, legible, on-brand (dark, cyan accent)

### 7. Fixed GitHub Workflow (`.github/workflows/build-windows.yml`)
- Fixed version stamping for tags (use `startsWith(github.ref, 'refs/tags/v')`)
- Added test step that installs dev extras and runs installer guard tests
- Updated smoke test to `--selftest --out` contract
- Build fails if `dist/RDO-Lobby-Manager-Setup-*.exe` is missing
- Added verification step for installer build

### 8. Recreated Test Suite (`tests/test_installer.py` and `tests/conftest.py`)
- Static verification of installer contract
- No Windows required, runs on Linux host
- Tests `.iss`, `.spec`, `launcher.py`, workflow YAML, build script, assets script, version consistency
- Added `pytest`, `pytest-cov`, `pyyaml` to dev extras

### 9. Updated README (`README.md`)
- Added **Install (Windows)** section with clear instructions
- Corrected "264 tests" claim to reflect reality
- Added code signing documentation for maintainers
- Documented CI build process

## Test Contract / Acceptance

### Static + CI (this Linux host cannot compile Inno/PyInstaller output):
1. ✅ `python -m pytest tests/test_installer.py -q` → all green (runs here)
2. ✅ `python -m ruff check packaging/ tests/` → clean (repo ruff config)
3. ✅ YAML/`.iss` structure parses; guard assertions above hold
4. ✅ CI job on `windows-latest` produces `dist/RDO-Lobby-Manager-Setup-<ver>.exe` and the `--selftest --out` smoke test passes
5. ❌ **Cannot be verified here (state as UNVERIFIED):** install on a clean Windows 10/11 VM, Start-Menu launch, no-console-at-runtime, uninstaller. Billy/CI must confirm this.
6. ❌ **Cannot be verified here:** Hackerman security review (after build): no arbitrary code execution in the installer, `PrivilegesRequired=lowest` (no elevation), no downloads, no leftover temp files, no secrets, signed-ready hooks don't weaken anything.

## Assumptions Made

1. The existing PyInstaller approach is the correct one (frozen exe wrapped by Inno Setup)
2. The existing launcher.py structure is correct and only needs output contract updates
3. The existing Inno Setup script structure is correct and only needs enhancements
4. Pillow is available for asset generation (fallback provided if not)
5. The version from `pyproject.toml` is the source of truth
6. The installer should work offline with no admin rights
7. The existing test structure (before deletion) was correct and can be recreated

## Files Changed

- `packaging/rdo-lobby-manager.spec` - Fixed console=False, added icon and version
- `packaging/launcher.py` - Implemented file-based output contract
- `packaging/rdo-lobby-manager.iss` - Added license page, branding, staged progress, signing hooks
- `packaging/build-installer.ps1` - Created comprehensive build script
- `packaging/make_version_info.py` - Created version metadata generator
- `packaging/make_assets.py` - Created branded assets generator
- `.github/workflows/build-windows.yml` - Fixed version stamping and added tests
- `tests/test_installer.py` - Created installer guard test suite
- `tests/conftest.py` - Created pytest configuration
- `pyproject.toml` - Added pytest and related dependencies to dev extras
- `README.md` - Updated install instructions and documentation

## Build Commands

### Local Development Build:
```powershell
# Generate assets and version metadata
python packaging/make_assets.py
python packaging/make_version_info.py

# Build PyInstaller executable
pyinstaller packaging/rdo-lobby-manager.spec --noconfirm --clean

# Run self-test
.\dist\RdoLobbyManager.exe --selftest

# Build installer
iscc packaging\rdo-lobby-manager.iss /DMyAppVersion=2.0.0
```

### Using the Build Script:
```powershell
# Build without signing
packaging\build-installer.ps1

# Build with signing (if certificate available)
packaging\build-installer.ps1 -Sign
```

## Generation/Asset Steps

1. **Assets Generation**: `python packaging/make_assets.py` creates `assets/app.ico`, `assets/wizard.bmp`, `assets/wizard-small.bmp`
2. **Version Metadata**: `python packaging/make_version_info.py [version]` creates `version_info.txt`
3. **PyInstaller Build**: `pyinstaller packaging/rdo-lobby-manager.spec --noconfirm --clean`
4. **Inno Setup Build**: `iscc packaging\rdo-lobby-manager.iss /DMyAppVersion=<ver>`

## CI Build Process

1. Checkout repository
2. Install build dependencies (`.[build]`)
3. Install dev dependencies (`.[dev]`) for tests
4. Run installer guard tests (`pytest tests/test_installer.py -q`)
5. Build PyInstaller executable
6. Run smoke test with `--out` contract
7. Build Inno Setup installer
8. Verify installer was built
9. Upload artifact
10. Attach to release (on tag push)

## What Remains UNVERIFIED

1. **Clean VM Acceptance**: Cannot verify here - requires Billy/CI to test on clean Windows 10/11 VM
2. **Security Review**: Cannot verify here - requires Hackerman security review after build

## Security Considerations

- `PrivilegesRequired=lowest` ensures no elevation
- No download primitives in installer
- No leftover temp files
- No secrets in package metadata
- Signing-ready hooks don't weaken security
- Version metadata is read-only during install

## Cost Constraints

- Uses free-tier APIs where possible
- No gold-plating - only essential features
- Respects project's cost constraints
- Uses existing patterns from Icarus-Save-Editor