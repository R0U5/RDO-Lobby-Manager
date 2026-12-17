"""Application controller — the glue between domain, storage, and UI.

The UI layer talks to this controller, never directly to storage or
crypto. This keeps the UI thin (no business logic in widgets) and makes
the controller testable without a GUI.

Responsibilities:
- Load/save app settings (RDR2 path, window geometry, extra uniqueness)
- Auto-detect the RDR2 install on first run / when the saved path is stale
- Coordinate lobby CRUD, private-lobby apply/restore, and process checks
- Emit high-level results the UI can render (no Qt/CTk types here)
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from rdo_lobby_manager.config import paths as app_paths
from rdo_lobby_manager.domain.install_detect import (
    InstallCandidate,
    best_guess_install,
    find_all_candidates,
    is_valid_rdr2_install,
    validate_user_path,
)
from rdo_lobby_manager.domain.lobby import (
    PASSPHRASE_MAX_LEN,
    Lobby,
    LobbyError,
)
from rdo_lobby_manager.domain.meta_file import (
    MAX_EXTRA_UNIQUENESS,
    MIN_EXTRA_UNIQUENESS,
    MetaFile,
    MetaFileError,
    MetaFileNotFoundError,
    MetaFileStore,
    UnsafePassphraseError,
)
from rdo_lobby_manager.storage.errors import (
    LobbyAlreadyExistsError,
    LobbyNotFoundError,
)
from rdo_lobby_manager.storage.lobby_store import LobbyStore
from rdo_lobby_manager.util.atomic_write import atomic_write_text
from rdo_lobby_manager.util.log import get_logger
from rdo_lobby_manager.util.process_check import (
    RDR2RunningError,
    assert_rdr2_not_running,
    is_rdr2_running,
)

_LOG = get_logger(__name__)

# Backups live in the app's data dir, not in the game install.
_BACKUP_DIR_NAME = "meta_backups"


# --- Exceptions ---


class AppError(Exception):
    """Base class for controller-level errors."""


class NoRDR2InstallError(AppError):
    """No RDR2 install path is configured."""


class MetaFileMissingError(AppError):
    """The meta file doesn't exist at the expected path."""


# --- Settings ---


@dataclass
class AppSettings:
    """Persisted application settings."""

    rdr2_path: str = ""
    theme: str = "dark"
    window_width: int = 1080
    window_height: int = 720
    last_selected_lobby: str = ""
    extra_uniqueness: int = 0

    def __post_init__(self) -> None:
        self.extra_uniqueness = max(
            MIN_EXTRA_UNIQUENESS, min(MAX_EXTRA_UNIQUENESS, int(self.extra_uniqueness))
        )

    def to_json(self) -> str:
        return json.dumps(
            {
                "rdr2_path": self.rdr2_path,
                "theme": self.theme,
                "window_width": self.window_width,
                "window_height": self.window_height,
                "last_selected_lobby": self.last_selected_lobby,
                "extra_uniqueness": self.extra_uniqueness,
            },
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> AppSettings:
        data = json.loads(text)
        if not isinstance(data, dict):
            return cls()
        try:
            extra = int(data.get("extra_uniqueness", 0))
        except (TypeError, ValueError):
            extra = 0
        return cls(
            rdr2_path=str(data.get("rdr2_path", "") or ""),
            theme=str(data.get("theme", "dark") or "dark"),
            window_width=_safe_int(data.get("window_width"), 1080),
            window_height=_safe_int(data.get("window_height"), 720),
            last_selected_lobby=str(data.get("last_selected_lobby", "") or ""),
            extra_uniqueness=extra,
        )


def _safe_int(value: object, default: int) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


# --- The controller ---


class AppController:
    """High-level API for the UI layer.

    All methods return plain Python types (dataclasses, lists, bools, strs).
    No GUI types.
    """

    def __init__(self, *, auto_detect: bool = True) -> None:
        self.settings: AppSettings = self._load_settings()
        self._lobby_store: LobbyStore | None = None
        self._meta_store: MetaFileStore | None = None
        self._meta_store_path: str = ""
        self._auto_detected = False
        if auto_detect:
            self._ensure_install_path()

    # --- Settings ---

    def _load_settings(self) -> AppSettings:
        path = app_paths.config_file()
        if not path.exists():
            return AppSettings()
        try:
            return AppSettings.from_json(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError, TypeError, ValueError) as exc:
            _LOG.warning("Could not load settings from %s: %s", path, exc)
            return AppSettings()

    def save_settings(self) -> None:
        path = app_paths.config_file()
        atomic_write_text(path, self.settings.to_json() + "\n", encoding="utf-8", newline="\n")
        _LOG.debug("Saved settings to %s", path)

    # --- Lazy stores ---

    @property
    def lobby_store(self) -> LobbyStore:
        if self._lobby_store is None:
            self._lobby_store = LobbyStore()
        return self._lobby_store

    def _backup_dir_for(self, install_path: Path) -> Path:
        try:
            key_source = os.path.normcase(str(install_path.resolve()))
        except (OSError, RuntimeError):
            key_source = os.path.normcase(str(install_path))
        key = hashlib.sha1(key_source.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
        return app_paths.user_data_dir() / _BACKUP_DIR_NAME / key

    @property
    def meta_store(self) -> MetaFileStore:
        if not self.settings.rdr2_path:
            raise NoRDR2InstallError("No RDR2 install path configured")
        if self._meta_store is None or self._meta_store_path != self.settings.rdr2_path:
            install = Path(self.settings.rdr2_path)
            self._meta_store = MetaFileStore(
                install,
                self._backup_dir_for(install),
                legacy_snapshot_path=app_paths.user_data_dir() / "startup.meta.snapshot",
            )
            self._meta_store_path = self.settings.rdr2_path
        return self._meta_store

    # Backwards-compatible alias for the old backup_store property.
    @property
    def backup_store(self):
        return None

    # --- RDR2 install ---

    def detect_installs(self) -> list[InstallCandidate]:
        """Return all detected RDR2 install candidates (valid first)."""
        return find_all_candidates()

    def _ensure_install_path(self) -> None:
        """Auto-detect on first run or when the saved path no longer works."""
        configured = self.settings.rdr2_path
        if configured and is_valid_rdr2_install(Path(configured)):
            normalized = str(Path(configured))
            if normalized != configured:
                self.settings.rdr2_path = normalized
                self.save_settings()
            return
        detected = best_guess_install()
        if detected is not None and str(detected) != configured:
            _LOG.info("Auto-detected RDR2 install at %s", detected)
            self.settings.rdr2_path = str(detected)
            self._meta_store = None
            self._auto_detected = True
            self.save_settings()
        elif configured:
            _LOG.warning("Configured RDR2 path is not a valid install: %s", configured)

    @property
    def auto_detected_on_startup(self) -> bool:
        return self._auto_detected

    def set_rdr2_path(self, path: str) -> tuple[bool, str]:
        """Set the RDR2 install path. Validates it first."""
        candidate = validate_user_path(Path(path))
        if not candidate.is_valid:
            return False, candidate.notes or "Directory does not look like an RDR2 install"
        self.settings.rdr2_path = str(candidate.path)
        self._meta_store = None
        self.save_settings()
        return True, f"RDR2 directory set to {candidate.path}"

    def auto_detect_path(self) -> str | None:
        """Try to auto-detect the RDR2 install path and save it if found."""
        path = best_guess_install()
        if path:
            self.settings.rdr2_path = str(path)
            self._meta_store = None
            self.save_settings()
            return str(path)
        return None

    @property
    def is_rdr2_configured(self) -> bool:
        return bool(self.settings.rdr2_path)

    @property
    def is_rdr2_path_valid(self) -> bool:
        return bool(self.settings.rdr2_path) and is_valid_rdr2_install(
            Path(self.settings.rdr2_path)
        )

    # --- Lobby CRUD ---

    def list_lobbies(self) -> list[Lobby]:
        """Return all saved lobbies, sorted by name."""
        return self.lobby_store.list()

    def list_lobby_names(self) -> list[str]:
        return self.lobby_store.list_names()

    def get_lobby(self, name: str) -> Lobby:
        return self.lobby_store.get(name)

    def create_lobby(
        self,
        name: str,
        passphrase: str,
        notes: str = "",
        lobby_number: int = 1,
    ) -> tuple[bool, str]:
        """Create a new lobby. Returns (success, message)."""
        try:
            lobby = Lobby(
                name=name,
                passphrase=passphrase,
                notes=notes,
                lobby_number=lobby_number,
            )
        except (LobbyError, ValueError) as exc:
            return False, str(exc)
        try:
            self.lobby_store.add(lobby)
        except LobbyAlreadyExistsError:
            return False, f"A lobby named {lobby.name!r} already exists. Use Save instead."
        _LOG.info("Created lobby %r", lobby.name)
        return True, f"Lobby {lobby.name!r} created."

    def update_lobby(
        self,
        name: str,
        passphrase: str,
        notes: str = "",
        lobby_number: int = 1,
        new_name: str | None = None,
    ) -> tuple[bool, str]:
        """Update an existing lobby (optionally renaming it)."""
        try:
            existing = self.lobby_store.get(name)
            target_name = new_name if new_name is not None and new_name.strip() else name
            updated = existing.with_changes(
                name=target_name,
                passphrase=passphrase,
                notes=notes,
                lobby_number=lobby_number,
            )
            if updated.name != existing.name:
                self.lobby_store.rename(existing.name, updated)
                if self.settings.last_selected_lobby == existing.name:
                    self.settings.last_selected_lobby = updated.name
                    self.save_settings()
                _LOG.info("Updated and renamed lobby %r -> %r", existing.name, updated.name)
                return True, f"Lobby saved as {updated.name!r}."
            self.lobby_store.update(updated)
        except LobbyNotFoundError:
            return False, f"Lobby {name!r} not found."
        except (LobbyAlreadyExistsError, LobbyError, ValueError) as exc:
            return False, str(exc)
        _LOG.info("Updated lobby %r", updated.name)
        return True, f"Lobby {updated.name!r} updated."

    def delete_lobby(self, name: str) -> tuple[bool, str, Path | None]:
        """Delete a lobby (moved to trash). Returns (ok, message, trash_path)."""
        if not self.lobby_store.exists(name):
            return False, f"Lobby {name!r} not found.", None
        trash_path = self.lobby_store.delete(name)
        if self.settings.last_selected_lobby == name:
            self.settings.last_selected_lobby = ""
            self.save_settings()
        _LOG.info("Deleted lobby %r", name)
        return True, f"Lobby {name!r} moved to trash.", trash_path

    def undelete_lobby(self, trash_path: Path) -> tuple[bool, str]:
        """Restore a previously-deleted lobby from the trash."""
        try:
            self.lobby_store.undelete(trash_path)
        except (LobbyNotFoundError, OSError, LobbyError) as exc:
            return False, str(exc)
        return True, "Lobby restored from trash."

    def list_trash(self) -> list[tuple[Path, str]]:
        """Return (trash_path, original_name) pairs, newest first."""
        return [
            (path, self.lobby_store.trash_original_name(path))
            for path in self.lobby_store.list_trash()
        ]

    # --- Meta file operations ---

    def get_meta_state(self) -> MetaFile | None:
        """Return the current meta file state, or None if unavailable."""
        if not self.is_rdr2_configured:
            return None
        try:
            return self.meta_store.current_or_none()
        except NoRDR2InstallError:
            return None

    def is_meta_default(self) -> bool:
        """True if no private lobby is currently configured in startup.meta."""
        meta = self.get_meta_state()
        if meta is None:
            return True
        return not meta.is_active()

    def has_default_snapshot(self) -> bool:
        return self.has_backup()

    def has_backup(self) -> bool:
        if not self.is_rdr2_configured:
            return False
        try:
            return self.meta_store.has_backup()
        except NoRDR2InstallError:
            return False

    def _match_active_lobby(self, meta: MetaFile | None) -> str | None:
        if meta is None or not meta.is_active():
            return None
        try:
            lobbies = self.list_lobbies()
        except Exception as exc:  # noqa: BLE001  -- corrupt store shouldn't break status
            _LOG.warning("Could not list lobbies while matching active lobby: %s", exc)
            return None
        for lobby in lobbies:
            if lobby.passphrase == meta.passphrase and lobby.lobby_number == meta.lobby_number:
                return lobby.name
        return None

    def _preflight_error(self) -> str | None:
        """Return a reason the game files can't be touched right now, or None."""
        if not self.is_rdr2_configured:
            return "No RDR2 directory set. Choose one in Settings."
        if not self.is_rdr2_path_valid:
            return "The configured RDR2 directory no longer looks like a game install."
        try:
            assert_rdr2_not_running()
        except RDR2RunningError as exc:
            return str(exc)
        return None

    def apply_lobby(self, lobby: Lobby) -> tuple[bool, str]:
        """Write the private-lobby files for ``lobby``."""
        error = self._preflight_error()
        if error is not None:
            return False, error

        try:
            self.meta_store.apply_lobby(
                lobby.passphrase,
                lobby.lobby_number,
                self.settings.extra_uniqueness,
            )
        except MetaFileNotFoundError as exc:
            return False, f"Meta file not found: {exc}"
        except UnsafePassphraseError as exc:
            return False, str(exc)
        except (MetaFileError, OSError, ValueError) as exc:
            return False, f"Could not write lobby files: {exc}"

        self.settings.last_selected_lobby = lobby.name
        self.save_settings()
        return True, f"Lobby {lobby.name!r} applied. Start RDR2 to join it."

    def go_public(self) -> tuple[bool, str]:
        """Restore the game files to their pre-lobby (public) state."""
        error = self._preflight_error()
        if error is not None:
            return False, error
        try:
            changed = self.meta_store.restore_public()
        except (MetaFileError, OSError) as exc:
            return False, f"Could not restore public lobby: {exc}"

        if not changed:
            return False, "Already public — no private-lobby files to remove."

        self.settings.last_selected_lobby = ""
        self.save_settings()
        return True, "Public lobby restored. Restart RDR2 to play public."

    def clear_backup(self) -> tuple[bool, str]:
        """Clear the stored backup of the original game files."""
        if not self.is_rdr2_configured:
            return False, "No RDR2 directory set."
        meta = self.get_meta_state()
        if meta is not None and meta.is_active():
            return False, "Go Public before clearing the backup (it holds your original files)."
        try:
            self.meta_store.clear_backup()
        except OSError as exc:
            return False, f"Could not clear backup: {exc}"
        return True, "Backup cleared."

    def set_extra_uniqueness(self, value: int) -> tuple[bool, str]:
        """Change the extra uniqueness setting (0-10). Takes effect on next apply."""
        value = max(MIN_EXTRA_UNIQUENESS, min(MAX_EXTRA_UNIQUENESS, int(value)))
        self.settings.extra_uniqueness = value
        self.save_settings()
        return True, f"Extra uniqueness set to {value}. Apply a lobby to use it."

    # --- Status ---

    @staticmethod
    def _meta_state(meta: MetaFile | None) -> str:
        if meta is None:
            return "missing"
        if meta.is_active():
            return "private"
        if meta.is_custom_template:
            return "incomplete"
        return "public"

    def _manifest_dict(self) -> dict | None:
        manifest = None
        with contextlib.suppress(NoRDR2InstallError):
            manifest = self.meta_store.read_manifest()
        if manifest is None:
            return None
        return {
            "startup_meta_existed": manifest.startup_meta_existed,
            "boot_flow_existed": manifest.boot_flow_existed,
            "captured_at": manifest.captured_at,
            "source": manifest.source,
        }

    def get_status(self) -> dict:
        """Return a status dict for the UI to render."""
        meta: MetaFile | None = None
        if self.is_rdr2_configured:
            try:
                meta = self.meta_store.current_or_none()
            except NoRDR2InstallError:
                meta = None

        try:
            running = is_rdr2_running() if self.is_rdr2_configured else False
        except Exception:  # noqa: BLE001  -- process probe must never crash the UI
            running = False

        try:
            lobby_count = len(self.list_lobby_names())
        except Exception:  # noqa: BLE001
            lobby_count = 0

        manifest_dict = self._manifest_dict()

        return {
            "rdr2_configured": self.is_rdr2_configured,
            "rdr2_path": self.settings.rdr2_path,
            "rdr2_path_valid": self.is_rdr2_path_valid,
            "rdr2_running": running,
            "lobby_count": lobby_count,
            "active_lobby": self._match_active_lobby(meta),
            "meta_state": self._meta_state(meta),
            "meta_has_lobby": bool(meta and meta.has_private_lobby()),
            "meta_is_default": not (meta and meta.is_active()),
            "meta_passphrase": meta.passphrase if meta else None,
            "meta_lobby_number": meta.lobby_number if meta else 1,
            "meta_extra_uniqueness": meta.extra_uniqueness if meta else 0,
            "meta_custom_template": bool(meta and meta.is_custom_template),
            "has_snapshot": manifest_dict is not None,
            "backup_manifest": manifest_dict,
            "extra_uniqueness": self.settings.extra_uniqueness,
            "last_selected_lobby": self.settings.last_selected_lobby,
        }

    # --- Misc ---

    @staticmethod
    def passphrase_max_len() -> int:
        return PASSPHRASE_MAX_LEN
