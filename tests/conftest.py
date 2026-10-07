"""Pytest configuration for RDO Lobby Manager installer tests."""

import pytest
from pathlib import Path
import sys

# Add the repo root to the path
sys.path.insert(0, str(Path(__file__).parent.parent))


def pytest_configure(config):
    """Configure pytest for the installer tests."""
    # Set up test paths
    config.testpaths = [str(Path(__file__).parent)]
    
    # Add markers for different test types
    config.addinivalue_line(
        "markers", "unit: pure unit tests (no I/O)"
    )
    config.addinivalue_line(
        "markers", "integration: tests that touch the filesystem"
    )
    config.addinivalue_line(
        "markers", "slow: tests that take more than 1 second"
    )


@pytest.fixture
def repo_root():
    """Fixture providing the repository root path."""
    return Path(__file__).parent.parent


@pytest.fixture
def packaging_dir(repo_root):
    """Fixture providing the packaging directory path."""
    return repo_root / 'packaging'


@pytest.fixture
def src_dir(repo_root):
    """Fixture providing the src directory path."""
    return repo_root / 'src'


@pytest.fixture
def test_files(packaging_dir):
    """Fixture providing the test files in packaging directory."""
    return list(packaging_dir.glob('*'))


def pytest_collection_modifyitems(config, items):
    """Modify test collection to add markers."""
    for item in items:
        # Add unit marker to tests that don't touch the filesystem
        if 'test_iss_structure' in item.name or 'test_spec_structure' in item.name:
            item.add_marker(pytest.mark.unit)
        
        # Add integration marker to tests that touch the filesystem
        elif 'test_build_script_exists' in item.name or 'test_assets_script_exists' in item.name:
            item.add_marker(pytest.mark.integration)
        
        # Add slow marker to tests that might take time
        elif 'test_version_consistency' in item.name:
            item.add_marker(pytest.mark.slow)