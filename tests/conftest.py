"""Pytest configuration for RDO Lobby Manager installer tests."""

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from rdo_lobby_manager.config import paths as paths_module

# Add the repo root to the path
sys.path.insert(0, str(Path(__file__).parent.parent))


def pytest_configure(config):
    """Configure pytest for the installer tests."""
    config.testpaths = [str(Path(__file__).parent)]
    config.addinivalue_line("markers", "unit: pure unit tests (no I/O)")
    config.addinivalue_line("markers", "integration: tests that touch the filesystem")
    config.addinivalue_line("markers", "slow: tests that take more than 1 second")


@pytest.fixture
def repo_root():
    """Fixture providing the repository root path."""
    return Path(__file__).parent.parent


@pytest.fixture
def packaging_dir(repo_root):
    """Fixture providing the packaging directory path."""
    return repo_root / "packaging"


@pytest.fixture
def src_dir(repo_root):
    """Fixture providing the src directory path."""
    return repo_root / "src"


@pytest.fixture
def test_files(packaging_dir):
    """Fixture providing the test files in packaging directory."""
    return list(packaging_dir.glob("*"))


def pytest_collection_modifyitems(config, items):
    """Modify test collection to add markers."""
    for item in items:
        if "test_iss_structure" in item.name or "test_spec_structure" in item.name:
            item.add_marker(pytest.mark.unit)
        elif "test_build_script_exists" in item.name or "test_assets_script_exists" in item.name:
            item.add_marker(pytest.mark.integration)
        elif "test_version_consistency" in item.name:
            item.add_marker(pytest.mark.slow)


# --- App unit-test fixtures (restored from the v2 unit suite) ---


@pytest.fixture
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Redirect all user_data_dir/user_config_dir/user_cache_dir calls to tmp_path."""
    data = tmp_path / "data"
    config = tmp_path / "config"
    cache = tmp_path / "cache"
    data.mkdir()
    config.mkdir()
    cache.mkdir()

    def _lobby_store_dir() -> Path:
        p = data / "lobbies"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _log_file() -> Path:
        p = cache / "logs" / "test.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    monkeypatch.setattr(paths_module, "user_data_dir", lambda: data)
    monkeypatch.setattr(paths_module, "user_config_dir", lambda: config)
    monkeypatch.setattr(paths_module, "user_cache_dir", lambda: cache)
    monkeypatch.setattr(paths_module, "user_log_dir", lambda: cache / "logs")
    monkeypatch.setattr(paths_module, "lobby_store_dir", _lobby_store_dir)
    monkeypatch.setattr(paths_module, "config_file", lambda: config / "config.json")
    monkeypatch.setattr(paths_module, "crypto_key_file", lambda: data / ".lobby_key")
    monkeypatch.setattr(paths_module, "log_file", _log_file)
    yield tmp_path


@pytest.fixture
def platform(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Force a specific platform value for sys.platform-conditional logic."""
    p = os.environ.get("RDO_TEST_PLATFORM", "linux")
    monkeypatch.setattr(paths_module.sys, "platform", p)
    yield p
