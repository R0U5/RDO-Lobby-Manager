"""Installer guard tests for RDO Lobby Manager.

These tests verify the installer contract without requiring a Windows environment.
They run on this Linux host to ensure the packaging files are correct before
building on Windows.
"""

import re
import sys
from pathlib import Path
import yaml
import pytest

# Add the repo root to the path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Test constants
REPO_ROOT = Path(__file__).parent.parent
PACKAGING_DIR = REPO_ROOT / 'packaging'
SRC_DIR = REPO_ROOT / 'src'


def test_iss_structure():
    """Test that the .iss file has the required structure and no download primitives."""
    iss_path = PACKAGING_DIR / 'rdo-lobby-manager.iss'
    assert iss_path.exists(), f"ISS file not found at {iss_path}"
    
    content = iss_path.read_text(encoding='utf-8')
    
    # Check for required sections
    assert '[Setup]' in content, "Missing [Setup] section"
    assert '[Tasks]' in content, "Missing [Tasks] section"
    assert '[Files]' in content, "Missing [Files] section"
    assert '[Icons]' in content, "Missing [Icons] section"
    assert '[Run]' in content, "Missing [Run] section"
    assert '[UninstallDelete]' in content, "Missing [UninstallDelete] section"
    assert '[Code]' in content, "Missing [Code] section"
    
    # Check for required directives
    assert 'PrivilegesRequired=lowest' in content, "Missing PrivilegesRequired=lowest"
    assert 'AppId=' in content, "Missing AppId"
    assert 'UninstallDisplayName=' in content, "Missing UninstallDisplayName"
    assert 'UninstallDisplayIcon=' in content, "Missing UninstallDisplayIcon"
    assert 'LicenseFile=' in content, "Missing LicenseFile"
    assert 'OutputBaseFilename=' in content, "Missing OutputBaseFilename"
    
    # Check for Finish-page launch checkbox
    assert 'postinstall' in content, "Missing postinstall flag"
    assert 'skipifsilent' in content, "Missing skipifsilent flag"
    assert 'Flags: nowait postinstall skipifsilent' in content, "Missing complete Flags"
    
    # Check for no download primitives
    download_patterns = [
        r'URLDownloadToFile',
        r'idpAddFile',
        r'InnoDownloadPlugin',
        r'DownLoadFile',
        r'DownloadTemporaryFile',
        r'Source:\s*https?://',
        r'Source:\s*ftp://',
        r'Source:\s*http://',
    ]
    
    for pattern in download_patterns:
        assert not re.search(pattern, content, re.IGNORECASE), \
            f"Found download primitive: {pattern}"
    
    # Check OutputBaseFilename starts with expected prefix
    assert re.search(r'OutputBaseFilename=RDO-Lobby-Manager-Setup-', content), \
        "OutputBaseFilename doesn't start with RDO-Lobby-Manager-Setup-"


def test_spec_structure():
    """Test that the .spec file has the required structure."""
    spec_path = PACKAGING_DIR / 'rdo-lobby-manager.spec'
    assert spec_path.exists(), f"Spec file not found at {spec_path}"
    
    content = spec_path.read_text(encoding='utf-8')
    
    # Check for required elements
    assert 'console=False' in content, "Missing console=False in .spec"
    assert 'icon=' in content, "Missing icon= in .spec"
    assert 'version=' in content, "Missing version= in .spec"
    assert 'customtkinter' in content, "Missing customtkinter in .spec"
    assert 'cryptography' in content, "Missing cryptography in .spec"


def test_launcher_structure():
    """Test that launcher.py supports the --out contract."""
    launcher_path = PACKAGING_DIR / 'launcher.py'
    assert launcher_path.exists(), f"Launcher file not found at {launcher_path}"
    
    content = launcher_path.read_text(encoding='utf-8')
    
    # Check for --out parameter support
    assert '--out' in content, "Missing --out parameter support"
    assert 'out_path' in content, "Missing out_path variable"
    
    # Check that _selftest and _detect_install accept out_path parameter
    assert 'def _selftest(bundle: Path | None, out_path: Path | None = None)' in content, \
        "_selftest doesn't accept out_path parameter"
    assert 'def _detect_install(out_path: Path | None = None)' in content, \
        "_detect_install doesn't accept out_path parameter"
    
    # Check that main() parses --out parameter
    assert 'if "--out" in sys.argv:' in content, "main() doesn't parse --out parameter"


def test_workflow_structure():
    """Test that the workflow YAML has the required structure."""
    workflow_path = REPO_ROOT / '.github' / 'workflows' / 'build-windows.yml'
    assert workflow_path.exists(), f"Workflow file not found at {workflow_path}"
    
    content = workflow_path.read_text(encoding='utf-8')
    
    # Parse YAML
    workflow = yaml.safe_load(content)
    
    # Check for required jobs
    assert 'build' in workflow['jobs'], "Missing build job"
    
    build_job = workflow['jobs']['build']
    
    # Check for required steps
    step_names = [step['name'] for step in build_job['steps']]
    
    assert any('test' in name.lower() for name in step_names), "Missing test step"
    assert any('smoke-test' in name.lower() for name in step_names), "Missing smoke-test step"
    assert any('upload artefact' in name.lower() for name in step_names), "Missing upload artefact step"
    
    # Check for version stamping
    assert any('version' in step.get('run', '').lower() for step in build_job['steps']), \
        "Missing version stamping"


def test_build_script_exists():
    """Test that build-installer.ps1 exists and is ASCII-only."""
    build_script_path = PACKAGING_DIR / 'build-installer.ps1'
    assert build_script_path.exists(), f"Build script not found at {build_script_path}"
    
    content = build_script_path.read_text(encoding='utf-8')
    
    # Check that it's ASCII-only (no non-ASCII characters)
    try:
        content.encode('ascii')
    except UnicodeEncodeError:
        # Check if it's actually ASCII with comments
        lines = content.split('\n')
        non_ascii_lines = []
        for i, line in enumerate(lines, 1):
            try:
                line.encode('ascii')
            except UnicodeEncodeError:
                non_ascii_lines.append(i)
        
        if non_ascii_lines:
            pytest.fail(f"Build script contains non-ASCII characters on lines: {non_ascii_lines}")
    
    # Check for required functions
    assert 'function Write-Log' in content, "Missing Write-Log function"
    assert 'function Get-VersionFromPyproject' in content, "Missing Get-VersionFromPyproject function"
    assert 'function Generate-VersionInfoFromScript' in content, "Missing Generate-VersionInfoFromScript function"
    assert 'function Build-PyInstaller' in content, "Missing Build-PyInstaller function"
    assert 'function Run-SelfTest' in content, "Missing Run-SelfTest function"
    assert 'function Build-InnoSetup' in content, "Missing Build-InnoSetup function"


def test_assets_script_exists():
    """Test that make_assets.py exists."""
    assets_script_path = PACKAGING_DIR / 'make_assets.py'
    assert assets_script_path.exists(), f"Assets script not found at {assets_script_path}"
    
    content = assets_script_path.read_text(encoding='utf-8')
    
    # Check for required functions
    assert 'def create_app_icon' in content, "Missing create_app_icon function"
    assert 'def create_wizard_bmp' in content, "Missing create_wizard_bmp function"
    assert 'def create_wizard_small_bmp' in content, "Missing create_wizard_small_bmp function"


def test_version_consistency():
    """Test that version is consistent across files."""
    # Get version from pyproject.toml
    pyproject_path = REPO_ROOT / 'pyproject.toml'
    pyproject_content = pyproject_path.read_text(encoding='utf-8')
    
    pyproject_version_match = re.search(r'version\s*=\s*"([^"]+)"', pyproject_content)
    assert pyproject_version_match, "Could not extract version from pyproject.toml"
    pyproject_version = pyproject_version_match.group(1)
    
    # Get version from __init__.py
    init_path = SRC_DIR / 'rdo_lobby_manager' / '__init__.py'
    init_content = init_path.read_text(encoding='utf-8')
    
    init_version_match = re.search(r'__version__\s*=\s*"([^"]+)"', init_content)
    assert init_version_match, "Could not extract version from __init__.py"
    init_version = init_version_match.group(1)
    
    # Check that versions match
    assert pyproject_version == init_version, \
        f"Version mismatch: pyproject.toml={pyproject_version}, __init__.py={init_version}"
    
    # Check version_info.txt if it exists
    version_info_path = PACKAGING_DIR / 'version_info.txt'
    if version_info_path.exists():
        version_info_content = version_info_path.read_text(encoding='utf-8')
        
        # Extract version from version_info.txt
        version_info_version_match = re.search(r'Version\s*=\s*([^\n]+)', version_info_content)
        if version_info_version_match:
            version_info_version = version_info_version_match.group(1).strip()
            
            # Check that version_info.txt version matches (allowing for PyInstaller override)
            assert pyproject_version == version_info_version, \
                f"Version mismatch: pyproject.toml={pyproject_version}, version_info.txt={version_info_version}"


def test_dev_extras():
    """Test that dev extras include pytest and related dependencies."""
    pyproject_path = REPO_ROOT / 'pyproject.toml'
    pyproject_content = pyproject_path.read_text(encoding='utf-8')
    
    # Parse the dev extras section
    dev_extras_match = re.search(r'dev\s*=\s*\[(.*?)\]', pyproject_content, re.DOTALL)
    assert dev_extras_match, "Could not find dev extras section"
    
    dev_extras_content = dev_extras_match.group(1)
    
    # Check for required dependencies
    assert 'pytest' in dev_extras_content, "Missing pytest in dev extras"
    assert 'pytest-cov' in dev_extras_content, "Missing pytest-cov in dev extras"
    assert 'pyyaml' in dev_extras_content, "Missing pyyaml in dev extras"


if __name__ == '__main__':
    pytest.main([__file__, '-v'])