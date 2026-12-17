"""Tests for util/fs_security.py and util/dpapi.py."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

from rdo_lobby_manager.util import dpapi
from rdo_lobby_manager.util.fs_security import (
    is_link_or_junction,
    is_path_within,
    restrict_to_owner,
)


class TestPathContainment:
    def test_regular_nested_path_is_within(self, tmp_path: Path):
        root = tmp_path / "RDR2"
        target = root / "x64" / "data" / "startup.meta"
        target.parent.mkdir(parents=True)
        assert is_path_within(root, target) is True

    def test_nonexistent_target_is_within(self, tmp_path: Path):
        root = tmp_path / "RDR2"
        (root / "x64").mkdir(parents=True)
        assert is_path_within(root, root / "x64" / "boot_launcher_flow.ymt") is True

    def test_escaping_relative_path_rejected(self, tmp_path: Path):
        root = tmp_path / "RDR2"
        root.mkdir()
        outside = tmp_path / "outside.meta"
        outside.write_text("x", encoding="utf-8")
        assert is_path_within(root, root / ".." / "outside.meta") is False

    def test_symlink_inside_root_rejected(self, tmp_path: Path):
        root = tmp_path / "RDR2"
        (root / "x64").mkdir(parents=True)
        outside = tmp_path / "outside"
        outside.mkdir()
        link = root / "x64" / "data"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            pytest.skip("cannot create symlinks on this system")
        assert is_link_or_junction(link) is True
        assert is_path_within(root, link / "startup.meta") is False

    def test_missing_root_rejected(self, tmp_path: Path):
        root = tmp_path / "missing"
        assert is_path_within(root, root / "x64" / "startup.meta") is False


class TestRestrictToOwner:
    @pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
    def test_posix_file_and_dir_modes(self, tmp_path: Path):
        f = tmp_path / "secret.txt"
        f.write_text("x", encoding="utf-8")
        assert restrict_to_owner(f) is True
        assert stat.S_IMODE(f.stat().st_mode) == 0o600

        d = tmp_path / "private"
        d.mkdir()
        assert restrict_to_owner(d, is_dir=True) is True
        assert stat.S_IMODE(d.stat().st_mode) == 0o700

    def test_missing_path_does_not_raise(self, tmp_path: Path):
        assert restrict_to_owner(tmp_path / "does-not-exist") is False


class TestDpapi:
    @pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
    def test_protect_unprotect_round_trip(self):
        data = os.urandom(32)
        blob = dpapi.protect(data)
        if blob is None:
            pytest.skip("DPAPI unavailable in this environment")
        assert blob != data
        assert dpapi.unprotect(blob) == data

    @pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
    def test_tampered_blob_rejected(self):
        blob = dpapi.protect(b"k" * 32)
        if blob is None:
            pytest.skip("DPAPI unavailable in this environment")
        tampered = blob[:-1] + bytes([blob[-1] ^ 0xFF])
        assert dpapi.unprotect(tampered) is None

    def test_empty_blob_rejected(self):
        assert dpapi.unprotect(b"") is None

    @pytest.mark.skipif(sys.platform == "win32", reason="non-Windows fallback")
    def test_unavailable_off_windows(self):
        assert dpapi.available() is False
        assert dpapi.protect(b"x" * 32) is None
        assert dpapi.unprotect(b"x" * 32) is None
