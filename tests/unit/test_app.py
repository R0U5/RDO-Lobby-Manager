"""Tests for app.py — the application controller."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from rdo_lobby_manager.app import (
    AppController,
    AppSettings,
    NoRDR2InstallError,
)
from rdo_lobby_manager.domain.lobby import Lobby


@pytest.fixture
def controller(isolated_data_dir: Path) -> AppController:
    """An AppController with isolated data dir and no auto-detection."""
    return AppController(auto_detect=False)


class TestSettings:
    def test_defaults(self):
        s = AppSettings()
        assert s.rdr2_path == ""
        assert s.theme == "dark"
        assert s.window_width == 1080
        assert s.window_height == 720
        assert s.extra_uniqueness == 0

    def test_round_trip_json(self):
        original = AppSettings(
            rdr2_path="/games/rdr2",
            theme="light",
            window_width=1200,
            extra_uniqueness=3,
        )
        text = original.to_json()
        restored = AppSettings.from_json(text)
        assert restored.rdr2_path == "/games/rdr2"
        assert restored.theme == "light"
        assert restored.window_width == 1200
        assert restored.extra_uniqueness == 3

    def test_from_json_missing_fields_uses_defaults(self):
        s = AppSettings.from_json("{}")
        assert s.rdr2_path == ""
        assert s.theme == "dark"
        assert s.extra_uniqueness == 0

    def test_extra_uniqueness_is_clamped(self):
        assert AppSettings(extra_uniqueness=99).extra_uniqueness == 10
        assert AppSettings(extra_uniqueness=-5).extra_uniqueness == 0

    def test_from_json_invalid_raises(self):
        with pytest.raises(json.JSONDecodeError):
            AppSettings.from_json("not json")


class TestSettingsPersistence:
    def test_save_and_load(self, controller: AppController, isolated_data_dir: Path):
        controller.settings.rdr2_path = "/fake/path"
        controller.settings.theme = "light"
        controller.save_settings()

        controller2 = AppController(auto_detect=False)
        assert controller2.settings.rdr2_path == "/fake/path"
        assert controller2.settings.theme == "light"

    def test_load_missing_returns_defaults(self, isolated_data_dir: Path):
        controller = AppController(auto_detect=False)
        assert controller.settings.rdr2_path == ""


class TestAutoDetect:
    def test_first_run_uses_best_guess(self, isolated_data_dir: Path, tmp_path: Path):
        detected = tmp_path / "RDR2"
        with patch("rdo_lobby_manager.app.best_guess_install", return_value=detected):
            controller = AppController()
        assert controller.settings.rdr2_path == str(detected)
        assert controller.auto_detected_on_startup is True

    def test_valid_configured_path_is_kept(self, isolated_data_dir: Path, tmp_path: Path):
        install = tmp_path / "Game"
        (install / "x64").mkdir(parents=True)
        (install / "RDR2.exe").write_text("x")
        config = isolated_data_dir / "config" / "config.json"
        config.write_text(AppSettings(rdr2_path=str(install)).to_json(), encoding="utf-8")
        with patch("rdo_lobby_manager.app.best_guess_install") as guess:
            controller = AppController()
        assert controller.settings.rdr2_path == str(install)
        assert controller.auto_detected_on_startup is False
        guess.assert_not_called()

    def test_stale_path_is_replaced(self, isolated_data_dir: Path, tmp_path: Path):
        detected = tmp_path / "RDR2"
        config = isolated_data_dir / "config" / "config.json"
        config.write_text(
            AppSettings(rdr2_path=str(tmp_path / "gone")).to_json(),
            encoding="utf-8",
        )
        with patch("rdo_lobby_manager.app.best_guess_install", return_value=detected):
            controller = AppController()
        assert controller.settings.rdr2_path == str(detected)
        assert controller.auto_detected_on_startup is True

    def test_no_detection_leaves_path_empty(self, isolated_data_dir: Path):
        with patch("rdo_lobby_manager.app.best_guess_install", return_value=None):
            controller = AppController()
        assert controller.settings.rdr2_path == ""
        assert controller.is_rdr2_configured is False


class TestLobbyCRUD:
    def test_create_lobby(self, controller: AppController):
        ok, msg = controller.create_lobby("TestLobby", "secret123")
        assert ok is True
        assert "created" in msg.lower()

    def test_create_with_number_and_notes(self, controller: AppController):
        ok, _ = controller.create_lobby("Posse", "secret123", notes="Friday", lobby_number=4)
        assert ok is True
        lobby = controller.get_lobby("Posse")
        assert lobby.lobby_number == 4
        assert lobby.notes == "Friday"

    def test_create_rejects_bad_passphrase(self, controller: AppController):
        ok, msg = controller.create_lobby("X", "bad--pass")
        assert ok is False
        assert "xml" in msg.lower()

    def test_create_duplicate_fails(self, controller: AppController):
        controller.create_lobby("X", "pass1")
        ok, msg = controller.create_lobby("X", "pass2")
        assert ok is False
        assert "already exists" in msg.lower()

    def test_create_invalid_name_fails(self, controller: AppController):
        ok, msg = controller.create_lobby("../bad", "pass")
        assert ok is False
        assert "invalid" in msg.lower() or "error" in msg.lower()

    def test_update_lobby(self, controller: AppController):
        controller.create_lobby("X", "old_pass")
        ok, msg = controller.update_lobby("X", "new_pass")
        assert ok is True
        lobby = controller.get_lobby("X")
        assert lobby.passphrase == "new_pass"

    def test_update_lobby_number(self, controller: AppController):
        controller.create_lobby("X", "pass")
        ok, _ = controller.update_lobby("X", "pass", lobby_number=7)
        assert ok is True
        assert controller.get_lobby("X").lobby_number == 7

    def test_update_can_rename(self, controller: AppController):
        controller.create_lobby("Old", "pass")
        ok, msg = controller.update_lobby("Old", "pass", new_name="New")
        assert ok is True
        assert "New" in msg
        assert not controller.lobby_store.exists("Old")
        assert controller.get_lobby("New").name == "New"

    def test_update_missing_fails(self, controller: AppController):
        ok, msg = controller.update_lobby("Ghost", "pass")
        assert ok is False
        assert "not found" in msg.lower()

    def test_delete_lobby(self, controller: AppController):
        controller.create_lobby("X", "p")
        ok, msg, trash = controller.delete_lobby("X")
        assert ok is True
        assert trash is not None
        assert not controller.lobby_store.exists("X")

    def test_delete_missing_fails(self, controller: AppController):
        ok, msg, trash = controller.delete_lobby("Ghost")
        assert ok is False
        assert trash is None

    def test_undelete(self, controller: AppController):
        controller.create_lobby("X", "p")
        ok, _, trash = controller.delete_lobby("X")
        ok2, msg2 = controller.undelete_lobby(trash)  # type: ignore[arg-type]
        assert ok2 is True
        assert controller.lobby_store.exists("X")

    def test_list_trash_returns_original_name(self, controller: AppController):
        controller.create_lobby("My.Lobby", "p")
        controller.delete_lobby("My.Lobby")
        entries = controller.list_trash()
        assert len(entries) == 1
        assert entries[0][1] == "My.Lobby"

    def test_list_lobbies(self, controller: AppController):
        controller.create_lobby("B", "p")
        controller.create_lobby("A", "p")
        names = controller.list_lobby_names()
        assert names == ["A", "B"]


class TestRDR2Install:
    def test_not_configured_by_default(self, controller: AppController):
        assert controller.is_rdr2_configured is False

    def test_set_valid_path(self, controller: AppController, tmp_path: Path):
        install = tmp_path / "RDR2"
        install.mkdir()
        (install / "RDR2.exe").write_text("x")
        (install / "x64").mkdir()

        ok, msg = controller.set_rdr2_path(str(install))
        assert ok is True
        assert controller.is_rdr2_configured is True

    def test_set_x64_path_normalizes_to_root(self, controller: AppController, tmp_path: Path):
        install = tmp_path / "RDR2"
        (install / "x64" / "data").mkdir(parents=True)
        (install / "RDR2.exe").write_text("x")

        ok, _ = controller.set_rdr2_path(str(install / "x64"))
        assert ok is True
        assert controller.settings.rdr2_path == str(install)

    def test_set_invalid_path(self, controller: AppController, tmp_path: Path):
        d = tmp_path / "empty"
        d.mkdir()
        ok, msg = controller.set_rdr2_path(str(d))
        assert ok is False
        assert "does not look" in msg.lower()

    def test_meta_store_raises_when_not_configured(self, controller: AppController):
        with pytest.raises(NoRDR2InstallError):
            _ = controller.meta_store


class TestMetaOperations:
    @pytest.fixture
    def configured_controller(self, controller: AppController, tmp_path: Path) -> AppController:
        """A controller with a fake RDR2 install + startup.meta."""
        install = tmp_path / "RDR2"
        (install / "x64" / "data").mkdir(parents=True)
        (install / "RDR2.exe").write_text("x")
        (install / "x64" / "data" / "startup.meta").write_text(
            "<Startup>\n</Startup>\n", encoding="utf-8"
        )
        controller.set_rdr2_path(str(install))
        return controller

    def test_get_meta_state(self, configured_controller: AppController):
        meta = configured_controller.get_meta_state()
        assert meta is not None
        assert meta.has_private_lobby() is False

    def test_apply_lobby(self, configured_controller: AppController):
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            lobby = Lobby(name="Test", passphrase="mySecret", lobby_number=2)
            ok, msg = configured_controller.apply_lobby(lobby)
            assert ok is True
            assert "applied" in msg.lower()

            meta = configured_controller.get_meta_state()
            assert meta is not None
            assert meta.has_private_lobby() is True
            assert meta.passphrase == "mySecret"
            assert meta.lobby_number == 2
            assert meta.is_custom_template is True

    def test_apply_writes_boot_flow(self, configured_controller: AppController):
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            ok, _ = configured_controller.apply_lobby(Lobby(name="Test", passphrase="mySecret"))
        assert ok is True
        assert (
            Path(configured_controller.settings.rdr2_path) / "x64" / "boot_launcher_flow.ymt"
        ).is_file()

    def test_apply_uses_extra_uniqueness(self, configured_controller: AppController):
        configured_controller.set_extra_uniqueness(3)
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            ok, _ = configured_controller.apply_lobby(Lobby(name="Test", passphrase="mySecret"))
        assert ok is True
        meta = configured_controller.get_meta_state()
        assert meta is not None
        assert meta.extra_uniqueness == 3

    def test_apply_lobby_blocked_by_running_game(self, configured_controller: AppController):
        from rdo_lobby_manager.util.process_check import RDR2RunningError

        with patch(
            "rdo_lobby_manager.app.assert_rdr2_not_running",
            side_effect=RDR2RunningError("game is running"),
        ):
            lobby = Lobby(name="Test", passphrase="mySecret")
            ok, msg = configured_controller.apply_lobby(lobby)
            assert ok is False
            assert "running" in msg.lower()

    def test_apply_fails_without_rdr2(self, controller: AppController):
        ok, msg = controller.apply_lobby(Lobby(name="Test", passphrase="x"))
        assert ok is False
        assert "no rdr2 directory" in msg.lower()

    def test_go_public(self, configured_controller: AppController):
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            lobby = Lobby(name="Test", passphrase="mySecret")
            configured_controller.apply_lobby(lobby)
            assert configured_controller.get_meta_state().has_private_lobby()

            ok, msg = configured_controller.go_public()
            assert ok is True
            assert "restored" in msg.lower() or "public" in msg.lower()

            meta = configured_controller.get_meta_state()
            assert not meta.has_private_lobby()
            assert not meta.is_custom_template
            install = Path(configured_controller.settings.rdr2_path)
            assert not (install / "x64" / "boot_launcher_flow.ymt").exists()

    def test_go_public_without_private_files(self, configured_controller: AppController):
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            ok, msg = configured_controller.go_public()
            assert ok is False
            assert "already public" in msg.lower()

    def test_go_public_second_time_is_noop(self, configured_controller: AppController):
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            configured_controller.apply_lobby(Lobby(name="Test", passphrase="mySecret"))
            assert configured_controller.go_public()[0] is True
            assert configured_controller.go_public()[0] is False

    def test_apply_captures_snapshot_on_first_use(self, configured_controller: AppController):
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            assert not configured_controller.has_backup()
            assert not configured_controller.has_default_snapshot()
            lobby = Lobby(name="Test", passphrase="mySecret")
            configured_controller.apply_lobby(lobby)
            assert configured_controller.has_backup()
            assert configured_controller.has_default_snapshot()

    def test_clear_backup_refused_while_private(self, configured_controller: AppController):
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            configured_controller.apply_lobby(Lobby(name="Test", passphrase="mySecret"))
            ok, msg = configured_controller.clear_backup()
            assert ok is False
            assert "go public" in msg.lower()

    def test_clear_backup_when_public(self, configured_controller: AppController):
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            configured_controller.apply_lobby(Lobby(name="Test", passphrase="mySecret"))
            configured_controller.go_public()
        ok, _ = configured_controller.clear_backup()
        assert ok is True
        assert configured_controller.has_backup() is False

    def test_set_extra_uniqueness_clamps(self, controller: AppController):
        ok, _ = controller.set_extra_uniqueness(99)
        assert ok is True
        assert controller.settings.extra_uniqueness == 10


class TestGetStatus:
    def test_status_no_rdr2(self, controller: AppController):
        status = controller.get_status()
        assert status["rdr2_configured"] is False
        assert status["lobby_count"] == 0
        assert status["meta_has_lobby"] is False
        assert status["meta_state"] == "missing"
        assert status["rdr2_running"] is False

    def test_status_with_lobbies(self, controller: AppController):
        controller.create_lobby("A", "p")
        controller.create_lobby("B", "p")
        status = controller.get_status()
        assert status["lobby_count"] == 2

    def test_status_matches_active_lobby(self, controller: AppController, tmp_path: Path):
        install = tmp_path / "RDR2"
        (install / "x64" / "data").mkdir(parents=True)
        (install / "RDR2.exe").write_text("x")
        (install / "x64" / "data" / "startup.meta").write_text("<Startup/>\n", encoding="utf-8")
        controller.set_rdr2_path(str(install))
        controller.create_lobby("Friday", "posse-code", lobby_number=2)
        lobby = controller.get_lobby("Friday")
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            controller.apply_lobby(lobby)
        status = controller.get_status()
        assert status["meta_state"] == "private"
        assert status["active_lobby"] == "Friday"
        assert status["meta_lobby_number"] == 2
        assert status["meta_passphrase"] == "posse-code"
        assert status["meta_extra_uniqueness"] == 0
        assert status["has_snapshot"] is True
        assert status["backup_manifest"]["startup_meta_existed"] is True

    def test_status_unknown_token_has_no_active_lobby(
        self, controller: AppController, tmp_path: Path
    ):
        install = tmp_path / "RDR2"
        (install / "x64" / "data").mkdir(parents=True)
        (install / "RDR2.exe").write_text("x")
        controller.set_rdr2_path(str(install))
        controller.create_lobby("Friday", "posse-code")
        with patch("rdo_lobby_manager.app.assert_rdr2_not_running"):
            controller.apply_lobby(controller.get_lobby("Friday"))
        controller.delete_lobby("Friday")
        status = controller.get_status()
        assert status["meta_state"] == "private"
        assert status["active_lobby"] is None

    def test_status_incomplete_custom_template(self, controller: AppController, tmp_path: Path):
        install = tmp_path / "RDR2"
        (install / "x64" / "data").mkdir(parents=True)
        (install / "RDR2.exe").write_text("x")
        (install / "x64" / "data" / "startup.meta").write_text(
            "<x>boot_flow/boot_launcher_flow</x>", encoding="utf-8"
        )
        controller.set_rdr2_path(str(install))
        status = controller.get_status()
        assert status["meta_state"] == "incomplete"
        assert status["active_lobby"] is None
