"""Tests for domain/meta_file.py — the real private-lobby files & backup store."""

from __future__ import annotations

from pathlib import Path

import pytest

from rdo_lobby_manager.domain.meta_file import (
    BOOT_FLOW_MARKER,
    CUSTOM_TEMPLATE_MARKER,
    LEGACY_BACKUP_NAME,
    MetaFile,
    MetaFileError,
    MetaFileNotFoundError,
    MetaFileStore,
    MetaFileUnreadableError,
    UnsafePassphraseError,
    _normalize_line_endings,
    build_token,
    read_meta_file,
    render_boot_launcher_flow_bytes,
    render_startup_meta,
    render_startup_meta_bytes,
    validate_xml_comment_text,
)
from rdo_lobby_manager.domain.meta_templates import (
    BOOT_LAUNCHER_FLOW_TEMPLATE,
    STARTUP_META_TEMPLATE,
)

ORIGINAL_META = b"<CDataFileMgr__ContentsOfDataFileXml>\r\n  <original />\r\n</CDataFileMgr__ContentsOfDataFileXml>\r\n"


def make_install(
    tmp_path: Path, *, meta: bytes | None = ORIGINAL_META, boot: bytes | None = None
) -> Path:
    install = tmp_path / "RDR2"
    data = install / "x64" / "data"
    data.mkdir(parents=True, exist_ok=True)
    (install / "RDR2.exe").write_text("x", encoding="utf-8")
    if meta is not None:
        (data / "startup.meta").write_bytes(meta)
    if boot is not None:
        (install / "x64" / "boot_launcher_flow.ymt").write_bytes(boot)
    return install


def make_store(tmp_path: Path, **kwargs) -> MetaFileStore:
    install = make_install(tmp_path, **kwargs)
    return MetaFileStore(install, tmp_path / "backup")


# --- Templates ---


class TestTemplates:
    def test_startup_meta_template_has_boot_flow_item(self):
        assert STARTUP_META_TEMPLATE.lstrip().startswith("<?xml")
        assert CUSTOM_TEMPLATE_MARKER in STARTUP_META_TEMPLATE
        assert "platform:/boot_launcher_flow.#mt" in STARTUP_META_TEMPLATE
        assert STARTUP_META_TEMPLATE.rstrip().endswith("</CDataFileMgr__ContentsOfDataFileXml>")
        assert not STARTUP_META_TEMPLATE.endswith("\n")

    def test_boot_flow_template_is_valid_flow_block(self):
        assert BOOT_LAUNCHER_FLOW_TEMPLATE.lstrip().startswith("<?xml")
        assert BOOT_FLOW_MARKER in BOOT_LAUNCHER_FLOW_TEMPLATE
        assert BOOT_LAUNCHER_FLOW_TEMPLATE.count("<rage__fwuiFlowBlock>") == 1
        assert not BOOT_LAUNCHER_FLOW_TEMPLATE.endswith("\n")


# --- Token / rendering ---


class TestToken:
    def test_default_token_matches_community_script(self):
        assert build_token("my-secret") == "<!-- my-secret -->"

    def test_non_default_number_adds_meta_comment(self):
        assert build_token("pw", 2, 0) == ("<!-- pw -->\n<!-- rdo-lobby:number=2;unique=0 -->")

    def test_extra_uniqueness_adds_meta_comment(self):
        assert build_token("pw", 1, 3) == ("<!-- pw -->\n<!-- rdo-lobby:number=1;unique=3 -->")

    def test_passphrase_is_not_stripped(self):
        token = build_token("  spaced  ")
        assert token == "<!--   spaced   -->"

    def test_rejects_double_hyphen(self):
        with pytest.raises(UnsafePassphraseError):
            build_token("bad--pass")

    @pytest.mark.parametrize("bad", ["line\nbreak", "tab\there", "nul\x00", "del\x7f"])
    def test_rejects_control_characters(self, bad: str):
        with pytest.raises(UnsafePassphraseError):
            validate_xml_comment_text(bad)

    def test_rejects_empty(self):
        with pytest.raises(UnsafePassphraseError):
            build_token("")

    def test_rejects_out_of_range_number(self):
        with pytest.raises(ValueError, match="lobby_number"):
            build_token("pw", 0)
        with pytest.raises(ValueError, match="lobby_number"):
            build_token("pw", 33)

    def test_rejects_out_of_range_uniqueness(self):
        with pytest.raises(ValueError, match="extra_uniqueness"):
            build_token("pw", 1, 11)

    def test_render_startup_meta_contains_template_and_token(self):
        text = render_startup_meta("hunter2", 2, 1)
        assert CUSTOM_TEMPLATE_MARKER in text
        assert text.endswith("<!-- hunter2 -->\n<!-- rdo-lobby:number=2;unique=1 -->\n")


class TestRendering:
    def test_startup_meta_bytes_use_crlf_only(self):
        data = render_startup_meta_bytes("code 123", 2, 0)
        assert b"\r\n" in data
        assert b"\n" not in data.replace(b"\r\n", b"")
        assert b"\r" not in data.replace(b"\r\n", b"")
        assert not data.startswith(b"\xef\xbb\xbf")
        text = data.decode("utf-8")
        assert text.endswith("<!-- code 123 -->\r\n<!-- rdo-lobby:number=2;unique=0 -->\r\n")

    def test_default_bytes_end_with_single_token(self):
        text = render_startup_meta_bytes("pw").decode("utf-8")
        assert text.endswith("</CDataFileMgr__ContentsOfDataFileXml>\r\n<!-- pw -->\r\n")
        assert "rdo-lobby:number" not in text

    def test_boot_flow_bytes_use_crlf(self):
        data = render_boot_launcher_flow_bytes()
        assert b"\n" not in data.replace(b"\r\n", b"")
        assert BOOT_FLOW_MARKER.encode() in data


# --- Reading / parsing ---


class TestReadMetaFile:
    def test_read_original(self, tmp_path: Path):
        install = make_install(tmp_path)
        meta = read_meta_file(install / "x64" / "data" / "startup.meta")
        assert isinstance(meta, MetaFile)
        assert meta.passphrase is None
        assert meta.is_custom_template is False
        assert meta.has_private_lobby() is False
        assert meta.is_active() is False
        assert meta.lines is None

    def test_missing_raises(self, tmp_path: Path):
        with pytest.raises(MetaFileNotFoundError):
            read_meta_file(tmp_path / "nope.meta")

    def test_invalid_utf8_raises(self, tmp_path: Path):
        path = tmp_path / "startup.meta"
        path.write_bytes(b"\xff\xfe\x00bad")
        with pytest.raises(MetaFileUnreadableError):
            read_meta_file(path)

    def test_parses_custom_template_and_token(self, tmp_path: Path):
        path = tmp_path / "startup.meta"
        path.write_bytes(render_startup_meta_bytes("hunter 2", 4, 2))
        meta = read_meta_file(path)
        assert meta.is_custom_template is True
        assert meta.has_private_lobby() is True
        assert meta.is_active() is True
        assert meta.passphrase == "hunter 2"
        assert meta.lobby_number == 4
        assert meta.extra_uniqueness == 2
        assert meta.lines == 4
        assert meta.key_values == {"pass": "hunter 2", "lines": "4"}

    def test_parses_default_token(self, tmp_path: Path):
        path = tmp_path / "startup.meta"
        path.write_bytes(render_startup_meta_bytes("simple"))
        meta = read_meta_file(path)
        assert meta.passphrase == "simple"
        assert meta.lobby_number == 1
        assert meta.extra_uniqueness == 0

    def test_custom_template_without_token_is_inactive(self, tmp_path: Path):
        path = tmp_path / "startup.meta"
        path.write_text(STARTUP_META_TEMPLATE + "\n", encoding="utf-8")
        meta = read_meta_file(path)
        assert meta.is_custom_template is True
        assert meta.has_private_lobby() is False
        assert meta.is_active() is False

    def test_unrelated_trailing_text_is_not_a_token(self, tmp_path: Path):
        path = tmp_path / "startup.meta"
        path.write_text(STARTUP_META_TEMPLATE + "\npeenus\n", encoding="utf-8")
        meta = read_meta_file(path)
        assert meta.is_custom_template is True
        assert meta.passphrase is None
        assert meta.is_active() is False

    def test_token_only_parsed_after_root_element(self, tmp_path: Path):
        path = tmp_path / "startup.meta"
        path.write_text(
            '<?xml version="1.0"?>\n<!-- inside -->\n<Root />\n'
            "<!-- outside -->\n<!-- rdo-lobby:number=3;unique=1 -->\n",
            encoding="utf-8",
        )
        meta = read_meta_file(path)
        assert meta.passphrase == "outside"
        assert meta.lobby_number == 3
        assert meta.extra_uniqueness == 1

    def test_crlf_and_lf_produce_same_hash(self, tmp_path: Path):
        lf = tmp_path / "lf.meta"
        crlf = tmp_path / "crlf.meta"
        lf.write_bytes(b"<a>\n<b/>\n</a>\n")
        crlf.write_bytes(b"<a>\r\n<b/>\r\n</a>\r\n")
        assert read_meta_file(lf).sha256 == read_meta_file(crlf).sha256

    def test_normalize_line_endings(self):
        assert _normalize_line_endings("a\r\nb\rc\n") == "a\nb\nc\n"


# --- Store ---


class TestMetaFileStoreApply:
    def test_apply_writes_both_files_and_backs_up_original(self, tmp_path: Path):
        store = make_store(tmp_path)
        meta = store.apply_lobby("secret", 2, 1)

        assert meta.is_active()
        assert meta.passphrase == "secret"
        assert meta.lobby_number == 2
        assert meta.extra_uniqueness == 1
        assert store.meta_path.read_bytes() == render_startup_meta_bytes("secret", 2, 1)
        assert store.boot_flow_path.read_bytes() == render_boot_launcher_flow_bytes()
        assert store.has_backup() is True
        assert store.backup_meta_path.read_bytes() == ORIGINAL_META
        assert store.read_manifest().startup_meta_existed is True
        assert store.read_manifest().boot_flow_existed is False

    def test_apply_missing_data_dir_raises(self, tmp_path: Path):
        install = tmp_path / "Empty"
        install.mkdir()
        store = MetaFileStore(install, tmp_path / "backup")
        with pytest.raises(MetaFileNotFoundError):
            store.apply_lobby("pw")
        assert not (tmp_path / "backup").exists()

    def test_unsafe_passphrase_touches_nothing(self, tmp_path: Path):
        store = make_store(tmp_path)
        with pytest.raises(UnsafePassphraseError):
            store.apply_lobby("bad--pw")
        assert store.meta_path.read_bytes() == ORIGINAL_META
        assert not store.boot_flow_path.exists()
        assert not store.has_backup()

    def test_backup_is_captured_once_not_overwritten(self, tmp_path: Path):
        store = make_store(tmp_path)
        store.apply_lobby("first")
        manifest = store.read_manifest()
        store.apply_lobby("second", 5)
        assert store.read_manifest() == manifest
        assert store.backup_meta_path.read_bytes() == ORIGINAL_META

    def test_apply_without_original_meta_records_absence(self, tmp_path: Path):
        store = make_store(tmp_path, meta=None)
        store.apply_lobby("pw")
        manifest = store.read_manifest()
        assert manifest.startup_meta_existed is False
        assert store.meta_path.is_file()

    def test_apply_preserves_existing_boot_flow_in_backup(self, tmp_path: Path):
        original_boot = b"<original-boot-flow/>"
        store = make_store(tmp_path, boot=original_boot)
        store.apply_lobby("pw")
        manifest = store.read_manifest()
        assert manifest.boot_flow_existed is True
        assert store.backup_boot_path.read_bytes() == original_boot
        assert store.boot_flow_path.read_bytes() == render_boot_launcher_flow_bytes()

    def test_legacy_startup_meta_original_is_used_as_pristine(self, tmp_path: Path):
        install = make_install(tmp_path, meta=render_startup_meta_bytes("old"))
        legacy_bytes = b"<CDataFileMgr__ContentsOfDataFileXml>\r\n<legacy-original/>\r\n</CDataFileMgr__ContentsOfDataFileXml>\r\n"
        legacy = install / "x64" / "data" / LEGACY_BACKUP_NAME
        legacy.write_bytes(legacy_bytes)
        store = MetaFileStore(install, tmp_path / "backup")
        manifest = store.ensure_backup()
        assert manifest.source == "legacy-original"
        assert store.backup_meta_path.read_bytes() == legacy_bytes

    def test_legacy_v2_snapshot_used_when_existing_is_already_custom(self, tmp_path: Path):
        install = make_install(tmp_path, meta=render_startup_meta_bytes("old"))
        snapshot = tmp_path / "startup.meta.snapshot"
        snapshot.write_bytes(ORIGINAL_META)
        store = MetaFileStore(install, tmp_path / "backup", legacy_snapshot_path=snapshot)
        manifest = store.ensure_backup()
        assert manifest.source == "v2-snapshot"
        assert store.backup_meta_path.read_bytes() == ORIGINAL_META

    def test_apply_over_existing_custom_meta_without_backup_treats_as_absent(self, tmp_path: Path):
        install = make_install(tmp_path, meta=render_startup_meta_bytes("old"))
        store = MetaFileStore(install, tmp_path / "backup")
        store.apply_lobby("new")
        manifest = store.read_manifest()
        assert manifest.startup_meta_existed is False
        assert store.backup_meta_path.exists() is False


class TestMetaFileStoreRestore:
    def test_restore_brings_back_original_meta_and_removes_boot_flow(self, tmp_path: Path):
        store = make_store(tmp_path)
        store.apply_lobby("secret")
        assert store.restore_public() is True
        assert store.meta_path.read_bytes() == ORIGINAL_META
        assert not store.boot_flow_path.exists()
        assert store.restore_public() is False

    def test_restore_deletes_meta_when_install_had_none(self, tmp_path: Path):
        store = make_store(tmp_path, meta=None)
        store.apply_lobby("secret")
        assert store.restore_public() is True
        assert not store.meta_path.exists()
        assert not store.boot_flow_path.exists()

    def test_restore_without_backup_removes_custom_files_only(self, tmp_path: Path):
        install = make_install(tmp_path)
        (install / "x64" / "boot_launcher_flow.ymt").write_bytes(render_boot_launcher_flow_bytes())
        (install / "x64" / "data" / "startup.meta").write_bytes(render_startup_meta_bytes("pw"))
        store = MetaFileStore(install, tmp_path / "backup")
        assert store.has_backup() is False
        assert store.restore_public() is True
        assert not store.meta_path.exists()
        assert not store.boot_flow_path.exists()

    def test_restore_without_backup_on_pristine_install_returns_false(self, tmp_path: Path):
        store = make_store(tmp_path)
        assert store.has_backup() is False
        assert store.restore_public() is False
        assert store.meta_path.read_bytes() == ORIGINAL_META

    def test_restore_after_clear_backup_uses_custom_file_detection(self, tmp_path: Path):
        store = make_store(tmp_path)
        store.apply_lobby("secret")
        store.clear_backup()
        assert not store.has_backup()
        assert store.restore_public() is True
        assert not store.meta_path.exists()

    def test_restore_keeps_original_non_custom_file(self, tmp_path: Path):
        user_meta = (
            b"<CDataFileMgr__ContentsOfDataFileXml><user/></CDataFileMgr__ContentsOfDataFileXml>\n"
        )
        store = make_store(tmp_path, meta=user_meta)
        store.apply_lobby("secret")
        store.restore_public()
        assert store.meta_path.read_bytes() == user_meta


class TestMetaFileStoreMisc:
    def test_clear_backup_removes_files_and_dir(self, tmp_path: Path):
        store = make_store(tmp_path, boot=b"<boot/>")
        store.apply_lobby("pw")
        assert store.backup_dir.is_dir()
        store.clear_backup()
        assert not store.backup_dir.exists()
        store.clear_backup()  # idempotent

    def test_read_manifest_handles_corrupt_json(self, tmp_path: Path):
        store = make_store(tmp_path)
        store.backup_dir.mkdir(parents=True, exist_ok=True)
        store.manifest_path.write_text("{not json", encoding="utf-8")
        assert store.read_manifest() is None

    def test_current_or_none_handles_missing_and_unreadable(self, tmp_path: Path):
        store = make_store(tmp_path, meta=None)
        assert store.current_or_none() is None
        store.meta_path.write_bytes(b"\xff\xfe")
        assert store.current_or_none() is None

    def test_custom_boot_flow_detection(self, tmp_path: Path):
        store = make_store(tmp_path, meta=None)
        assert store.is_custom_boot_flow_present() is False
        store.boot_flow_path.write_bytes(render_boot_launcher_flow_bytes())
        assert store.is_custom_boot_flow_present() is True

    def test_is_default_snapshot_alias(self, tmp_path: Path):
        store = make_store(tmp_path)
        assert store.has_default_snapshot() is False
        store.apply_lobby("pw")
        assert store.has_default_snapshot() is True
        store.clear_snapshot()
        assert store.has_default_snapshot() is False

    def test_restore_default_alias(self, tmp_path: Path):
        store = make_store(tmp_path)
        store.apply_lobby("pw")
        assert store.restore_default() is True
        assert store.meta_path.read_bytes() == ORIGINAL_META

    def test_error_hierarchy(self):
        assert issubclass(MetaFileNotFoundError, MetaFileError)
        assert issubclass(MetaFileUnreadableError, MetaFileError)
        assert issubclass(UnsafePassphraseError, MetaFileError)
        assert issubclass(UnsafePassphraseError, ValueError)


# --- Backup integrity / containment / rollback ---


def _make_dir_link(link: Path, target: Path) -> bool:
    """Create a symlink (POSIX) or junction (Windows). Returns success."""
    import os
    import subprocess

    try:
        if os.name == "nt":
            result = subprocess.run(  # noqa: S603 -- fixed command, test-only paths
                ["cmd", "/c", "mklink", "/J", str(link), str(target)],  # noqa: S607
                capture_output=True,
                check=False,
            )
            return result.returncode == 0 and link.exists()
        link.symlink_to(target, target_is_directory=True)
        return True
    except OSError:
        return False


class TestBackupIntegrity:
    def test_manifest_records_sha256_of_backed_up_files(self, tmp_path: Path):
        import hashlib

        store = make_store(tmp_path, meta=ORIGINAL_META, boot=b"<original-boot/>")
        store.apply_lobby("pw")
        manifest = store.read_manifest()
        assert manifest is not None
        assert manifest.startup_meta_sha256 == hashlib.sha256(ORIGINAL_META).hexdigest()
        assert manifest.boot_flow_sha256 == hashlib.sha256(b"<original-boot/>").hexdigest()

    def test_manifest_round_trips_legacy_json_without_hashes(self):
        from rdo_lobby_manager.domain.meta_file import BackupManifest

        legacy = (
            '{"version": 1, "startup_meta_existed": true, '
            '"boot_flow_existed": false, "captured_at": "x", "source": "existing"}'
        )
        manifest = BackupManifest.from_json(legacy)
        assert manifest.startup_meta_existed is True
        assert manifest.startup_meta_sha256 is None
        assert manifest.boot_flow_sha256 is None

    def test_corrupted_backup_meta_refused(self, tmp_path: Path):
        store = make_store(tmp_path)
        store.apply_lobby("pw")
        store.backup_meta_path.write_bytes(b"tampered")
        with pytest.raises(MetaFileError, match="integrity"):
            store.restore_public()
        # The private files must not have been touched.
        assert store.current().is_active()

    def test_corrupted_backup_boot_flow_refused(self, tmp_path: Path):
        store = make_store(tmp_path, boot=b"<original-boot/>")
        store.apply_lobby("pw")
        store.backup_boot_path.write_bytes(b"tampered")
        with pytest.raises(MetaFileError, match="integrity"):
            store.restore_public()
        assert store.current().is_active()

    def test_missing_backup_meta_refused(self, tmp_path: Path):
        store = make_store(tmp_path)
        store.apply_lobby("pw")
        store.backup_meta_path.unlink()
        with pytest.raises(MetaFileError, match="missing"):
            store.restore_public()

    def test_legacy_manifest_without_hash_can_still_restore(self, tmp_path: Path):
        import json

        store = make_store(tmp_path)
        store.apply_lobby("pw")
        data = json.loads(store.manifest_path.read_text(encoding="utf-8"))
        data.pop("startup_meta_sha256", None)
        data.pop("boot_flow_sha256", None)
        data["version"] = 1
        store.manifest_path.write_text(json.dumps(data), encoding="utf-8")
        assert store.restore_public() is True
        assert store.meta_path.read_bytes() == ORIGINAL_META


class TestApplyRollbackAndContainment:
    def test_failed_meta_write_rolls_back_first_apply(self, tmp_path: Path, monkeypatch):
        from rdo_lobby_manager.domain import meta_file as meta_module

        store = make_store(tmp_path)
        real_write = meta_module.atomic_write_bytes

        def flaky_write(path: Path, data: bytes) -> None:
            # Fail only for the new lobby meta; the rollback writes ORIGINAL_META.
            if path == store.meta_path and data != ORIGINAL_META:
                raise OSError("disk full")
            real_write(path, data)

        monkeypatch.setattr(meta_module, "atomic_write_bytes", flaky_write)
        with pytest.raises(MetaFileError, match="Could not write"):
            store.apply_lobby("pw")
        assert store.meta_path.read_bytes() == ORIGINAL_META
        assert not store.boot_flow_path.exists()
        assert store.has_backup()

    def test_failed_reapply_restores_previous_private_files(self, tmp_path: Path, monkeypatch):
        from rdo_lobby_manager.domain import meta_file as meta_module

        store = make_store(tmp_path)
        store.apply_lobby("first")
        prev_meta = store.meta_path.read_bytes()
        prev_boot = store.boot_flow_path.read_bytes()
        real_write = meta_module.atomic_write_bytes

        def flaky_write(path: Path, data: bytes) -> None:
            # Fail only for the new lobby meta; the rollback writes prev_meta.
            if path == store.meta_path and data != prev_meta:
                raise OSError("disk full")
            real_write(path, data)

        monkeypatch.setattr(meta_module, "atomic_write_bytes", flaky_write)
        with pytest.raises(MetaFileError):
            store.apply_lobby("second", lobby_number=3)
        assert store.meta_path.read_bytes() == prev_meta
        assert store.boot_flow_path.read_bytes() == prev_boot
        assert store.current().passphrase == "first"

    def test_apply_refuses_non_contained_path(self, tmp_path: Path, monkeypatch):
        from rdo_lobby_manager.domain import meta_file as meta_module

        store = make_store(tmp_path)
        monkeypatch.setattr(meta_module, "is_path_within", lambda root, target: False)
        with pytest.raises(MetaFileError, match="symlink/junction"):
            store.apply_lobby("pw")
        assert store.meta_path.read_bytes() == ORIGINAL_META
        assert not store.boot_flow_path.exists()
        assert not store.has_backup()

    def test_apply_refuses_junction_or_symlinked_x64(self, tmp_path: Path):
        outside = tmp_path / "outside"
        (outside / "x64" / "data").mkdir(parents=True)
        outside_meta = outside / "x64" / "data" / "startup.meta"
        outside_meta.write_bytes(ORIGINAL_META)

        install = tmp_path / "RDR2"
        install.mkdir()
        (install / "RDR2.exe").write_text("x", encoding="utf-8")
        if not _make_dir_link(install / "x64", outside / "x64"):
            pytest.skip("cannot create symlink or junction on this system")
        store = MetaFileStore(install, tmp_path / "backup")
        with pytest.raises(MetaFileError, match="symlink/junction"):
            store.apply_lobby("pw")
        assert outside_meta.read_bytes() == ORIGINAL_META
        assert not (outside / "x64" / "boot_launcher_flow.ymt").exists()

    def test_restore_refuses_non_contained_path(self, tmp_path: Path, monkeypatch):
        from rdo_lobby_manager.domain import meta_file as meta_module

        store = make_store(tmp_path)
        store.apply_lobby("pw")
        monkeypatch.setattr(meta_module, "is_path_within", lambda root, target: False)
        with pytest.raises(MetaFileError, match="symlink/junction"):
            store.restore_public()
        assert store.current().is_active()
