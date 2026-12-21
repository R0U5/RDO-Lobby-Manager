"""Installer guard tests for RDO Lobby Manager.

These tests verify the installer contract without requiring a Windows
environment. They run on this Linux host to ensure the packaging files are
correct before building on Windows.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).parent.parent
PACKAGING_DIR = REPO_ROOT / "packaging"
SRC_DIR = REPO_ROOT / "src"
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "build-windows.yml"
GITIGNORE_PATH = REPO_ROOT / ".gitignore"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_iss_structure():
    """The .iss has the required structure and no download primitives."""
    iss_path = PACKAGING_DIR / "rdo-lobby-manager.iss"
    assert iss_path.exists(), f"ISS file not found at {iss_path}"

    content = _read(iss_path)

    for section in (
        "[Setup]",
        "[Tasks]",
        "[Files]",
        "[Icons]",
        "[Run]",
        "[UninstallDelete]",
        "[Code]",
    ):
        assert section in content, f"Missing {section} section"

    assert "PrivilegesRequired=lowest" in content, "Missing PrivilegesRequired=lowest"
    assert "AppId=" in content, "Missing AppId"
    assert "UninstallDisplayName=" in content, "Missing UninstallDisplayName"
    assert "UninstallDisplayIcon=" in content, "Missing UninstallDisplayIcon"
    assert "OutputBaseFilename=" in content, "Missing OutputBaseFilename"

    assert "postinstall" in content, "Missing postinstall flag"
    assert "skipifsilent" in content, "Missing skipifsilent flag"
    assert "Flags: nowait postinstall skipifsilent" in content, "Missing complete Flags"

    download_patterns = [
        r"URLDownloadToFile",
        r"idpAddFile",
        r"InnoDownloadPlugin",
        r"DownLoadFile",
        r"DownloadTemporaryFile",
        r"Source:\s*https?://",
        r"Source:\s*ftp://",
        r"Source:\s*http://",
    ]
    for pattern in download_patterns:
        assert not re.search(pattern, content, re.IGNORECASE), f"Found download primitive: {pattern}"

    assert re.search(r"OutputBaseFilename=RDO-Lobby-Manager-Setup-", content), (
        "OutputBaseFilename doesn't start with RDO-Lobby-Manager-Setup-"
    )


def test_iss_license_page_removed_and_progress():
    """The license page is removed; the license text still ships; progress page stays.

    Design decision (Deliverable A.2): the LicenseFile directive is removed
    entirely, which removes the license wizard page. The LICENSE text is still
    copied into {app} by [Files] so it travels with the install.
    """
    content = _read(PACKAGING_DIR / "rdo-lobby-manager.iss")

    # Invented (invalid) Inno directives must be gone.
    for bad in ("LicenseTextFile", "LicenseSilent", "LicenseWarning"):
        assert bad not in content, f"Invalid Inno directive still present: {bad}"

    assert "LicenseFile=" not in content, "LicenseFile must be removed (license page removed)"
    assert 'Source: "..\\LICENSE"' in content, "LICENSE must still ship with the app"

    # Staged progress page is created and used. The per-tick stage text was
    # removed with the lifecycle fix (see test_iss_progress_page_lifecycle_is_legal);
    # the page is now driven once from CurStepChanged(ssInstall).
    assert "CreateOutputProgressPage" in content, "Progress page is never created"
    assert "OutputProgressPage.SetText" in content, "Progress page text is never set"
    assert "OutputProgressPage.Show" in content, "Progress page is never shown"
    assert "OutputProgressPage.Hide" in content, "Progress page is never hidden"
    assert "Preparing" in content, "Missing progress stage: Preparing"


def test_iss_progress_page_lifecycle_is_legal():
    """The progress page must not be written to after the install list finalizes.

    Regression guard for the Inno Setup "List index out of bounds (16)" crash:
    TOutputProgressWizardPage.SetText rebuilds the page's internal TList, so it
    must not be called from the per-tick CurInstallProgressChanged hook, and the
    ssPostInstall branch must not touch the page at all.
    """
    content = _read(PACKAGING_DIR / "rdo-lobby-manager.iss")

    # Strip Pascal brace comments so prose mentioning the method names does not
    # trip the guard; only real code should be inspected.
    code = re.sub(r"\{[^}]*\}", "", content)

    # CurInstallProgressChanged must not call SetText (or be absent entirely).
    handler = re.search(
        r"procedure\s+CurInstallProgressChanged\b.*?\nend;",
        code,
        re.DOTALL,
    )
    if handler is not None:
        assert "SetText" not in handler.group(0), (
            "CurInstallProgressChanged must not call SetText (TList range crash)"
        )

    # The ssPostInstall branch must not touch the progress page.
    post = re.search(
        r"CurStep\s*=\s*ssPostInstall\b.*?(?=else\s+if\s+CurStep|end;)",
        code,
        re.DOTALL,
    )
    assert post is not None, "Missing ssPostInstall branch"
    assert "SetText" not in post.group(0), "ssPostInstall must not call SetText"
    assert "SetProgress" not in post.group(0), "ssPostInstall must not call SetProgress"

    # A legal Show + at least one SetProgress must remain.
    assert "OutputProgressPage.Show" in code, "Progress page is never shown"
    assert "OutputProgressPage.SetProgress" in code, "Progress page never advances"


def test_iss_dist_paths_resolve_from_script_dir():
    """Inno's SourceDir is the script dir, so dist paths must be ..\\dist."""
    content = _read(PACKAGING_DIR / "rdo-lobby-manager.iss")
    assert "OutputDir=..\\dist" in content, "OutputDir must resolve to the repo-root dist"
    assert 'Source: "..\\dist\\{#MyAppExeName}"' in content, (
        "The exe source must resolve to the repo-root dist"
    )


def _logical_lines(section: str) -> list[str]:
    """Join Inno backslash-continued lines into single logical entries."""
    logical: list[str] = []
    current = ""
    for raw in section.splitlines():
        line = raw.rstrip()
        if line.endswith("\\"):
            current += line[:-1]
            continue
        current += line
        if current.strip():
            logical.append(current)
        current = ""
    if current.strip():
        logical.append(current)
    return logical


def test_iss_spec_compliant_install():
    """Deliverable A: per-user path, minimal wizard, close-apps, no custom page."""
    content = _read(PACKAGING_DIR / "rdo-lobby-manager.iss")

    # A.1 per-user install path, no {autopf}.
    assert "DefaultDirName={localappdata}\\Programs\\{#MyAppShortName}" in content, (
        "DefaultDirName must install per-user under {localappdata}\\Programs"
    )
    assert "{autopf}" not in content, "{autopf} must not appear anywhere"

    # A.2 minimal wizard flow.
    assert "DisableReadyPage=yes" in content, "Ready page must be disabled"
    assert "DisableDirPage=auto" in content, "Dir page must be auto (only when relocating)"
    assert "DisableProgramGroupPage=yes" in content, "Program group page must stay disabled"

    # A.2 the custom RDR2 page is gone from the wizard.
    assert "CreateInputDirPage" not in content, "Custom RDR2 dir page must be removed"
    assert "GameDirPage" not in content, "GameDirPage must be removed"

    # A.2 the detect-install probe survives as a non-interactive ssInstall action.
    assert "--detect-install" in content, "detect-install probe must be preserved"
    assert "detect-install.out" in content, "detect-install must still write its output file"

    # A.4 no MsgBox anywhere, so nothing can block a silent install.
    assert "MsgBox" not in content, "No MsgBox may remain (silent install must not block)"

    # A.5 upgrade-in-place + close running app.
    assert "CloseApplications=yes" in content, "CloseApplications=yes must be present"
    assert "RestartApplications=no" in content, "RestartApplications=no must be present"


def test_iss_desktop_shortcut_unchecked_by_default():
    """Deliverable A.3: the desktop shortcut task is not checked by default."""
    content = _read(PACKAGING_DIR / "rdo-lobby-manager.iss")

    task_lines = [
        line for line in content.splitlines() if line.strip().startswith('Name: "desktopicon"')
    ]
    assert task_lines, "desktopicon task is missing"
    for line in task_lines:
        assert "checked" not in line.lower(), (
            f"desktopicon must not be checked by default (no checked/checkedonce): {line}"
        )


def test_iss_run_entries_skipifsilent():
    """Deliverable A.4: every [Run] entry carries skipifsilent."""
    content = _read(PACKAGING_DIR / "rdo-lobby-manager.iss")

    run_section = content.split("[Run]", 1)[1].split("[", 1)[0]
    entries = [line for line in _logical_lines(run_section) if line.strip().startswith("Filename:")]
    assert entries, "No [Run] entries found"
    for entry in entries:
        assert "skipifsilent" in entry, f"[Run] entry missing skipifsilent: {entry}"


def test_spec_structure():
    """The .spec has the required structure and cwd-independent paths."""
    spec_path = PACKAGING_DIR / "rdo-lobby-manager.spec"
    assert spec_path.exists(), f"Spec file not found at {spec_path}"

    content = _read(spec_path)

    assert "console=False" in content, "Missing console=False in .spec"
    assert "icon=" in content, "Missing icon= in .spec"
    assert "version=" in content, "Missing version= in .spec"
    assert "customtkinter" in content, "Missing customtkinter in .spec"
    assert "cryptography" in content, "Missing cryptography in .spec"

    # Paths must resolve via SPECPATH, not the current directory.
    assert "SPECPATH" in content, "Spec does not use SPECPATH"
    assert "os.path.join(spec_dir" in content, "Spec paths are not built from SPECPATH"


def test_launcher_structure():
    """The launcher supports the --out contract."""
    launcher_path = PACKAGING_DIR / "launcher.py"
    assert launcher_path.exists(), f"Launcher file not found at {launcher_path}"

    content = _read(launcher_path)

    assert "--out" in content, "Missing --out parameter support"
    assert "out_path" in content, "Missing out_path variable"

    assert "def _selftest(bundle: Path | None, out_path: Path | None = None)" in content, (
        "_selftest doesn't accept out_path parameter"
    )
    assert "def _detect_install(out_path: Path | None = None)" in content, (
        "_detect_install doesn't accept out_path parameter"
    )
    assert 'if "--out" in sys.argv:' in content, "main() doesn't parse --out parameter"


def test_workflow_structure():
    """The workflow YAML has the required structure."""
    assert WORKFLOW_PATH.exists(), f"Workflow file not found at {WORKFLOW_PATH}"

    workflow = yaml.safe_load(_read(WORKFLOW_PATH))

    assert "build" in workflow["jobs"], "Missing build job"
    build_job = workflow["jobs"]["build"]
    step_names = [step["name"] for step in build_job["steps"]]

    assert any("test" in name.lower() for name in step_names), "Missing test step"
    assert any("smoke-test" in name.lower() for name in step_names), "Missing smoke-test step"
    assert any("upload artefact" in name.lower() for name in step_names), (
        "Missing upload artefact step"
    )
    assert any("version" in step.get("run", "").lower() for step in build_job["steps"]), (
        "Missing version stamping"
    )


def test_workflow_fixes():
    """The workflow uses pwsh-safe versioning, generates inputs, and smoke-tests."""
    content = _read(WORKFLOW_PATH)

    # No bash syntax under shell: pwsh.
    assert "[[" not in content, "Bash [[ ]] syntax found in a pwsh workflow"
    assert "GITHUB_REF#" not in content, "Bash parameter expansion found in a pwsh workflow"
    assert "$env:GITHUB_REF" in content, "Version step does not read $env:GITHUB_REF"
    assert "$env:GITHUB_OUTPUT" in content, "Version step does not write $env:GITHUB_OUTPUT"

    # Assets + version metadata are generated before PyInstaller runs.
    assert "make_version_info.py" in content, "Missing version_info generation step"
    assert "make_assets.py" in content, "Missing asset generation step"
    assert content.index("make_version_info.py") < content.index("pyinstaller"), (
        "version_info must be generated before PyInstaller"
    )
    assert content.index("make_assets.py") < content.index("pyinstaller"), (
        "assets must be generated before PyInstaller"
    )

    # Coverage gate is overridden for installer-only tests.
    assert '-o addopts=""' in content, "Test step does not override addopts"

    # GUI-subsystem smoke test uses Start-Process and checks the real exit code.
    assert "Start-Process" in content, "Smoke test does not use Start-Process"
    assert "$proc.ExitCode" in content, "Smoke test does not check $proc.ExitCode"


def test_workflow_silent_install_smoke():
    """Deliverable C: CI runs the real silent install and checks the result."""
    content = _read(WORKFLOW_PATH)

    assert "/VERYSILENT" in content, "Missing /VERYSILENT in the silent install step"
    assert "/SUPPRESSMSGBOXES" in content, "Missing /SUPPRESSMSGBOXES"
    assert "/NORESTART" in content, "Missing /NORESTART"
    assert "install.log" in content, "Silent install must write a log"
    assert "LOCALAPPDATA" in content, "Must assert the per-user install location"
    assert "RdoLobbyManager.exe" in content, "Must assert the installed exe exists"
    assert "***" in content, "Must check the install log for error lines"


def test_build_script_exists():
    """build-installer.ps1 exists, is ASCII-only, and has the required functions."""
    build_script_path = PACKAGING_DIR / "build-installer.ps1"
    assert build_script_path.exists(), f"Build script not found at {build_script_path}"

    content = _read(build_script_path)

    try:
        content.encode("ascii")
    except UnicodeEncodeError:
        lines = content.split("\n")
        non_ascii_lines = []
        for i, line in enumerate(lines, 1):
            try:
                line.encode("ascii")
            except UnicodeEncodeError:
                non_ascii_lines.append(i)
        pytest.fail(f"Build script contains non-ASCII characters on lines: {non_ascii_lines}")

    assert "function Write-Log" in content, "Missing Write-Log function"
    assert "function Get-VersionFromPyproject" in content, "Missing Get-VersionFromPyproject"
    assert "function Generate-VersionInfoFromScript" in content, (
        "Missing Generate-VersionInfoFromScript function"
    )
    assert "function Build-PyInstaller" in content, "Missing Build-PyInstaller function"
    assert "function Run-SelfTest" in content, "Missing Run-SelfTest function"
    assert "function Build-InnoSetup" in content, "Missing Build-InnoSetup function"

    # Signing selects a cert by thumbprint from the store, not a file.
    assert "/sha1" in content, "Sign-Installer must use /sha1 <thumbprint>"
    assert "https://timestamp.digicert.com" in content, "Timestamp URL must be https"

    # GUI-subsystem smoke test uses Start-Process.
    assert "Start-Process" in content, "Run-SelfTest must use Start-Process"

    # No corrupt fallback asset writer.
    assert "Generate-FallbackAssets" not in content, "Corrupt fallback asset writer still present"


def test_build_script_is_self_sufficient():
    """The build script creates a venv and installs [build] itself (brief #4)."""
    content = _read(PACKAGING_DIR / "build-installer.ps1")

    assert "-m venv" in content, "Build script must create its own venv"
    assert ".venv" in content, "Build script must target a .venv beside pyproject.toml"
    assert "pip install -e" in content, "Build script must pip install the project"
    assert "[build]" in content, "Build script must install the [build] extra"
    assert "pip install --upgrade pip" in content, "Build script must upgrade pip first"

    # Version is constrained before it reaches paths / the Inno define (H1).
    assert "-notmatch" in content, "Build script must validate the version"
    assert "[0-9A-Za-z" in content, "Missing the version validation character class"


def test_build_script_detects_iscc():
    """Deliverable B: the build script finds ISCC or says exactly what to install."""
    content = _read(PACKAGING_DIR / "build-installer.ps1")

    assert "ISCC.exe" in content, "Build script must look for ISCC.exe"
    assert "Inno Setup 6" in content, "Build script must look in the Inno Setup 6 folders"
    assert "LOCALAPPDATA" in content, "Build script must check %LOCALAPPDATA%\\Programs"
    assert "ProgramFiles(x86)" in content, "Build script must check Program Files (x86)"
    assert "https://jrsoftware.org/isdl.php" in content, (
        "Missing the official Inno Setup download URL in the not-found message"
    )

    # No download primitive: the script must not fetch or run an installer.
    for bad in ("Invoke-WebRequest", "Start-BitsTransfer", "DownloadFile", "curl ", "wget "):
        assert bad not in content, f"Download primitive in build script: {bad}"


def test_sign_request_fails_fast():
    """-Sign must fail the build when no signtool/cert is available (F3)."""
    content = _read(PACKAGING_DIR / "build-installer.ps1")

    assert "Signing requested (-Sign) but signtool was not found" in content, (
        "Missing signtool fail-fast"
    )
    assert "Signing requested (-Sign) but no code signing certificate was found" in content, (
        "Missing certificate fail-fast"
    )
    assert "skipping signing" not in content, "Signing must not silently skip when requested"


def test_workflow_version_input_is_validated():
    """The dispatch version reaches pwsh via env and is regex-validated (H1)."""
    content = _read(WORKFLOW_PATH)

    assert "INPUT_VERSION: ${{ inputs.version }}" in content, (
        "inputs.version must be passed through env, not interpolated into the script"
    )
    assert "'${{ inputs.version }}'" not in content, (
        "inputs.version is still interpolated directly into PowerShell"
    )
    assert "$env:INPUT_VERSION" in content, "Version step must read $env:INPUT_VERSION"
    assert "-notmatch" in content, "Version step must regex-validate the version"
    assert "[0-9A-Za-z" in content, "Missing the version validation character class"


def test_third_party_actions_pinned_to_sha():
    """The third-party Inno action is pinned to a full commit SHA (H2)."""
    content = _read(WORKFLOW_PATH)

    assert re.search(r"Minionguyjpro/Inno-Setup-Action@[0-9a-f]{40}\b", content), (
        "Inno Setup action must be pinned to a 40-char commit SHA"
    )
    assert "v1.2.2" in content, "Keep a comment naming the pinned version"


def test_workflow_least_privilege_and_all_actions_pinned():
    """Every action is SHA-pinned and only the release job can write."""
    workflow = yaml.safe_load(_read(WORKFLOW_PATH))

    assert workflow.get("permissions") == {"contents": "read"}, (
        "Workflow-level permissions must be read-only"
    )
    assert workflow["jobs"]["build"].get("permissions") in (None, {"contents": "read"}), (
        "Build job must not have write permissions"
    )
    assert workflow["jobs"]["release"]["permissions"] == {"contents": "write"}, (
        "Release job needs contents: write to attach the installer"
    )
    assert workflow["jobs"]["release"]["needs"] == "build"

    for job_name, job in workflow["jobs"].items():
        for step in job["steps"]:
            uses = step.get("uses")
            if not uses:
                continue
            assert re.search(r"@[0-9a-f]{40}$", uses), (
                f"{job_name} step {step.get('name')!r} uses movable ref {uses!r}"
            )


def test_iss_version_json_written_post_install():
    """version.json is written after file extraction, not in PrepareToInstall (F2)."""
    content = _read(PACKAGING_DIR / "rdo-lobby-manager.iss")

    assert "WriteVersionInfoFile" in content, "Missing WriteVersionInfoFile"

    post_install = content.find("ssPostInstall")
    assert post_install != -1, "Missing ssPostInstall branch"
    assert content.find("WriteVersionInfoFile", post_install) != -1, (
        "WriteVersionInfoFile must be called from the ssPostInstall step"
    )
    assert "ForceDirectories(ExpandConstant('{app}'))" in content, (
        "WriteVersionInfoFile must ForceDirectories({app}) before writing"
    )

    # The old write site ran before extraction; the hook must be gone entirely.
    assert "procedure PrepareToInstall" not in content, (
        "PrepareToInstall runs before file extraction and cannot write version.json"
    )


def test_assets_script_exists():
    """make_assets.py exists and fails loudly without Pillow."""
    assets_script_path = PACKAGING_DIR / "make_assets.py"
    assert assets_script_path.exists(), f"Assets script not found at {assets_script_path}"

    content = _read(assets_script_path)

    assert "def create_app_icon" in content, "Missing create_app_icon function"
    assert "def create_wizard_bmp" in content, "Missing create_wizard_bmp function"
    assert "def create_wizard_small_bmp" in content, "Missing create_wizard_small_bmp function"


def test_version_consistency():
    """The version is consistent across pyproject.toml and __init__.py."""
    pyproject_content = _read(REPO_ROOT / "pyproject.toml")
    pyproject_match = re.search(r'version\s*=\s*"([^"]+)"', pyproject_content)
    assert pyproject_match, "Could not extract version from pyproject.toml"
    pyproject_version = pyproject_match.group(1)

    init_content = _read(SRC_DIR / "rdo_lobby_manager" / "__init__.py")
    init_match = re.search(r'__version__\s*=\s*"([^"]+)"', init_content)
    assert init_match, "Could not extract version from __init__.py"
    init_version = init_match.group(1)

    assert pyproject_version == init_version, (
        f"Version mismatch: pyproject.toml={pyproject_version}, __init__.py={init_version}"
    )


def test_make_version_info_emits_vsversioninfo(tmp_path):
    """make_version_info.py emits a real PyInstaller VSVersionInfo file."""
    out = tmp_path / "version_info.txt"
    result = subprocess.run(  # noqa: S603 -- fixed argv, no shell, trusted script
        [sys.executable, str(PACKAGING_DIR / "make_version_info.py"), "2.0.0", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert out.exists(), "make_version_info.py did not write the output file"

    content = out.read_text(encoding="utf-8")
    assert "VSVersionInfo" in content, "Missing VSVersionInfo"
    assert "FixedFileInfo" in content, "Missing FixedFileInfo"
    assert "StringFileInfo" in content, "Missing StringFileInfo"
    assert "VarFileInfo" in content, "Missing VarFileInfo"
    assert "filevers=(2, 0, 0, 0)" in content, "Version tuple not parsed"
    assert "[Metadata]" not in content, "Still emitting the INI pseudo-format"


def test_dev_extras():
    """dev extras include pytest and related dependencies."""
    pyproject_content = _read(REPO_ROOT / "pyproject.toml")

    dev_extras_match = re.search(r"dev\s*=\s*\[(.*?)\]", pyproject_content, re.DOTALL)
    assert dev_extras_match, "Could not find dev extras section"
    dev_extras_content = dev_extras_match.group(1)

    assert "pytest" in dev_extras_content, "Missing pytest in dev extras"
    assert "pytest-cov" in dev_extras_content, "Missing pytest-cov in dev extras"
    assert "pyyaml" in dev_extras_content, "Missing pyyaml in dev extras"


def test_build_extras_include_pillow():
    """build extras include Pillow for asset generation."""
    pyproject_content = _read(REPO_ROOT / "pyproject.toml")

    build_extras_match = re.search(r"build\s*=\s*\[(.*?)\]", pyproject_content, re.DOTALL)
    assert build_extras_match, "Could not find build extras section"
    assert "Pillow" in build_extras_match.group(1), "Missing Pillow in build extras"


def test_gitignore_hygiene():
    """Scratch and generated build inputs are ignored."""
    content = _read(GITIGNORE_PATH)
    for entry in ("tmp/", "review/", "packaging/assets/", "packaging/version_info.txt"):
        assert entry in content, f"Missing {entry} in .gitignore"


def test_iss_version_json_rewritten_on_upgrade():
    """version.json must be refreshed, not only created on first install."""
    content = _read(PACKAGING_DIR / "rdo-lobby-manager.iss")
    assert "if not FileExists(VersionInfoFile)" not in content, (
        "version.json is still conditional; upgrades would keep the old version"
    )
    assert "SaveStringToFile(VersionInfoFile, VersionInfo, False)" in content, (
        "version.json must be written on every install/upgrade"
    )
    assert "Always rewrite" in content, "Upgrade behavior should be documented"


def test_workflow_publishes_sha256sums():
    """The build uploads and the release attaches SHA256SUMS.txt."""
    content = _read(WORKFLOW_PATH)
    assert "Write SHA256SUMS" in content, "Build job does not write SHA256SUMS.txt"
    assert "dist/SHA256SUMS.txt" in content, "SHA256SUMS.txt is not uploaded/attached"

    workflow = yaml.safe_load(content)
    release_files = ""
    for step in workflow["jobs"]["release"]["steps"]:
        if step.get("name") == "Attach to release":
            release_files = step["with"]["files"]
    assert "dist/SHA256SUMS.txt" in release_files, "Release job does not attach SHA256SUMS.txt"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
