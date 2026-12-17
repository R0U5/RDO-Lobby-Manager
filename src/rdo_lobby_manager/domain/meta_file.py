"""RDR2 private-lobby files: ``startup.meta`` + ``boot_launcher_flow.ymt``.

The RDO private-lobby workaround (the one used by the community
``private-session`` scripts and by Faidh's original RDO Lobby Manager) works
like this:

1. ``<RDR2>/x64/data/startup.meta`` is replaced with a fixed XML data-file
   manifest that adds one extra entry registering ``boot_launcher_flow``.
2. ``<RDR2>/x64/boot_launcher_flow.ymt`` is written with a boot-flow graph
   that jumps straight to the account picker.
3. The shared lobby passphrase is appended to ``startup.meta`` as an XML
   comment: ``<!-- my-passphrase -->``. The game hashes all data files at
   launch; only players whose files produce the same hash are matched into
   the same lobby.

An optional extra comment (``<!-- rdo-lobby:number=N;unique=U -->``) lets
friends pick a different "lobby number" / extra uniqueness so two groups can
use the same passphrase without landing in the same session. With the
defaults (number 1, uniqueness 0) the output is byte-compatible with the
community script.

Going public means restoring whatever was there before the first apply
(``startup.meta`` is deleted if the install originally had none -- the game
recreates its default at launch) and removing ``boot_launcher_flow.ymt``.

All original files are backed up (per install) before the first write and are
never overwritten afterwards. Files are written atomically with CRLF line
endings, matching the real game files.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from rdo_lobby_manager.domain.meta_templates import (
    BOOT_LAUNCHER_FLOW_TEMPLATE,
    STARTUP_META_TEMPLATE,
)
from rdo_lobby_manager.util.atomic_write import atomic_write_bytes, atomic_write_text
from rdo_lobby_manager.util.fs_security import is_path_within
from rdo_lobby_manager.util.log import get_logger

_LOG = get_logger(__name__)

# Subpaths inside the RDR2 install root.
META_SUBPATH = Path("x64/data/startup.meta")
BOOT_FLOW_SUBPATH = Path("x64/boot_launcher_flow.ymt")
# Old backup file name used by the original Qt tool (and early v2 builds).
LEGACY_BACKUP_NAME = "startup.meta.original"

# Marker that identifies a startup.meta written by this tool / the private
# session trick. The pristine game file does not reference boot_launcher_flow.
CUSTOM_TEMPLATE_MARKER = "boot_flow/boot_launcher_flow"
BOOT_FLOW_MARKER = "rage__fwuiFlowBlock"

# Trailing XML comments appended after the root element.
_PASSPHRASE_COMMENT_RE = re.compile(r"^<!-- (.*?) -->\s*$")
_META_COMMENT_RE = re.compile(r"^<!-- rdo-lobby:number=(\d+);unique=(\d+) -->\s*$")

MIN_LOBBY_NUMBER = 1
MAX_LOBBY_NUMBER = 32
MIN_EXTRA_UNIQUENESS = 0
MAX_EXTRA_UNIQUENESS = 10


# --- Exceptions ---


class MetaFileError(Exception):
    """Base class for meta file errors."""


class MetaFileNotFoundError(MetaFileError):
    """The meta file (or its parent directory) doesn't exist."""


class MetaFileUnreadableError(MetaFileError):
    """The meta file exists but couldn't be read or parsed."""


class UnsafePassphraseError(MetaFileError, ValueError):
    """The passphrase cannot be embedded safely in an XML comment."""


# --- Passphrase / token helpers ---


def validate_xml_comment_text(passphrase: str) -> None:
    """Raise UnsafePassphraseError if ``passphrase`` breaks an XML comment.

    XML comments may not contain ``--`` and may not contain control
    characters. We also add padding spaces inside the comment (``<!-- x -->``)
    so a trailing ``-`` is harmless.
    """
    if not isinstance(passphrase, str) or not passphrase:
        raise UnsafePassphraseError("Passphrase cannot be empty.")
    if "--" in passphrase:
        raise UnsafePassphraseError(
            "Passphrase cannot contain '--' (not allowed inside an XML comment)."
        )
    for ch in passphrase:
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise UnsafePassphraseError("Passphrase cannot contain newlines or control characters.")


def build_token(passphrase: str, lobby_number: int = 1, extra_uniqueness: int = 0) -> str:
    """Return the LF-separated XML comment token appended to startup.meta.

    The first line is always ``<!-- <passphrase> -->`` so the default output
    matches the community private-session script exactly. A second metadata
    comment is added only when a non-default lobby number or extra uniqueness
    is selected.
    """
    validate_xml_comment_text(passphrase)
    if not MIN_LOBBY_NUMBER <= lobby_number <= MAX_LOBBY_NUMBER:
        raise ValueError(f"lobby_number must be between {MIN_LOBBY_NUMBER} and {MAX_LOBBY_NUMBER}")
    if not MIN_EXTRA_UNIQUENESS <= extra_uniqueness <= MAX_EXTRA_UNIQUENESS:
        raise ValueError(
            f"extra_uniqueness must be between {MIN_EXTRA_UNIQUENESS} and {MAX_EXTRA_UNIQUENESS}"
        )
    lines = [f"<!-- {passphrase} -->"]
    if lobby_number != 1 or extra_uniqueness != 0:
        lines.append(f"<!-- rdo-lobby:number={lobby_number};unique={extra_uniqueness} -->")
    return "\n".join(lines)


def render_startup_meta(passphrase: str, lobby_number: int = 1, extra_uniqueness: int = 0) -> str:
    """Return the full LF-normalized startup.meta content for a lobby."""
    token = build_token(passphrase, lobby_number, extra_uniqueness)
    return f"{STARTUP_META_TEMPLATE}\n{token}\n"


def render_boot_launcher_flow() -> str:
    """Return the LF-normalized boot_launcher_flow.ymt content."""
    return f"{BOOT_LAUNCHER_FLOW_TEMPLATE}\n"


def render_startup_meta_bytes(
    passphrase: str, lobby_number: int = 1, extra_uniqueness: int = 0
) -> bytes:
    """Return CRLF-encoded UTF-8 bytes for startup.meta."""
    return (
        render_startup_meta(passphrase, lobby_number, extra_uniqueness)
        .replace("\n", "\r\n")
        .encode("utf-8")
    )


def render_boot_launcher_flow_bytes() -> bytes:
    """Return CRLF-encoded UTF-8 bytes for boot_launcher_flow.ymt."""
    return render_boot_launcher_flow().replace("\n", "\r\n").encode("utf-8")


# --- Data types ---


@dataclass(frozen=True, slots=True)
class MetaFile:
    """Parsed view of a ``startup.meta`` file.

    ``content`` is normalized to LF so comparisons are line-ending agnostic.
    """

    path: Path
    content: str
    sha256: str
    modified_at: datetime
    passphrase: str | None = None
    lobby_number: int = 1
    extra_uniqueness: int = 0
    is_custom_template: bool = False

    @property
    def key_values(self) -> dict[str, str]:
        """Compatibility shim for older callers expecting pass/lines keys."""
        values: dict[str, str] = {}
        if self.passphrase is not None:
            values["pass"] = self.passphrase
            values["lines"] = str(self.lobby_number)
        return values

    @property
    def lines(self) -> int | None:
        """The lobby number (legacy name kept for callers)."""
        return self.lobby_number if self.passphrase is not None else None

    def has_private_lobby(self) -> bool:
        """True if a private lobby token is present."""
        return self.passphrase is not None

    def is_active(self) -> bool:
        """True if this is our private-lobby template with a passphrase."""
        return self.is_custom_template and self.passphrase is not None


@dataclass(frozen=True, slots=True)
class BackupManifest:
    """Describes what the install looked like before the first apply."""

    startup_meta_existed: bool
    boot_flow_existed: bool
    captured_at: str
    source: str = "existing"
    startup_meta_sha256: str | None = None
    boot_flow_sha256: str | None = None

    def to_json(self) -> str:
        return (
            json.dumps(
                {
                    "version": 2,
                    "startup_meta_existed": self.startup_meta_existed,
                    "boot_flow_existed": self.boot_flow_existed,
                    "captured_at": self.captured_at,
                    "source": self.source,
                    "startup_meta_sha256": self.startup_meta_sha256,
                    "boot_flow_sha256": self.boot_flow_sha256,
                },
                indent=2,
            )
            + "\n"
        )

    @classmethod
    def from_json(cls, text: str) -> BackupManifest:
        data = json.loads(text)
        meta_sha = data.get("startup_meta_sha256")
        boot_sha = data.get("boot_flow_sha256")
        return cls(
            startup_meta_existed=bool(data.get("startup_meta_existed", False)),
            boot_flow_existed=bool(data.get("boot_flow_existed", False)),
            captured_at=str(data.get("captured_at", "")),
            source=str(data.get("source", "existing")),
            startup_meta_sha256=str(meta_sha) if meta_sha else None,
            boot_flow_sha256=str(boot_sha) if boot_sha else None,
        )


# --- Read ---


def _normalize_line_endings(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _compute_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _parse_token(content: str) -> tuple[str | None, int, int]:
    """Extract (passphrase, lobby_number, extra_uniqueness) from trailing comments.

    Only the contiguous block of XML comments at the very end of the file is
    considered, so comments inside the document or unrelated trailing text
    (e.g. a hand-edited marker) are never mistaken for a lobby token.
    """
    collected: list[str] = []
    for raw_line in reversed(content.split("\n")):
        line = raw_line.strip()
        if not line:
            continue
        if _META_COMMENT_RE.match(line) or _PASSPHRASE_COMMENT_RE.match(line):
            collected.append(line)
            continue
        break
    passphrase: str | None = None
    number = 1
    extra = 0
    for line in reversed(collected):
        meta_match = _META_COMMENT_RE.match(line)
        if meta_match:
            number = int(meta_match.group(1))
            extra = int(meta_match.group(2))
            continue
        pass_match = _PASSPHRASE_COMMENT_RE.match(line)
        if pass_match and passphrase is None:
            passphrase = pass_match.group(1)
    return passphrase, number, extra


def parse_meta_text(path: Path, text: str, mtime: datetime) -> MetaFile:
    """Build a MetaFile from raw text (used for real files and snapshots)."""
    normalized = _normalize_line_endings(text)
    passphrase, number, extra = _parse_token(normalized)
    is_custom = CUSTOM_TEMPLATE_MARKER in normalized
    return MetaFile(
        path=path,
        content=normalized,
        sha256=_compute_hash(normalized),
        modified_at=mtime,
        passphrase=passphrase,
        lobby_number=number,
        extra_uniqueness=extra,
        is_custom_template=is_custom,
    )


def read_meta_file(path: Path) -> MetaFile:
    """Read and parse a startup.meta file.

    Raises:
        MetaFileNotFoundError: if the file doesn't exist.
        MetaFileUnreadableError: if the file can't be read or isn't valid UTF-8.
    """
    if not path.exists():
        raise MetaFileNotFoundError(f"Meta file not found: {path}")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise MetaFileUnreadableError(f"Cannot read meta file {path}: {exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise MetaFileUnreadableError(f"Meta file {path} is not valid UTF-8: {exc}") from exc
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
    return parse_meta_text(path, text, mtime)


# --- The meta-file manager (stateful) ---


class MetaFileStore:
    """Manages the private-lobby files of one RDR2 install plus its backup."""

    def __init__(
        self,
        install_path: Path,
        backup_dir: Path,
        *,
        legacy_snapshot_path: Path | None = None,
    ) -> None:
        self.install_path = install_path
        self.meta_path = install_path / META_SUBPATH
        self.boot_flow_path = install_path / BOOT_FLOW_SUBPATH
        self.backup_dir = backup_dir
        self.manifest_path = backup_dir / "manifest.json"
        self.backup_meta_path = backup_dir / "startup.meta"
        self.backup_boot_path = backup_dir / "boot_launcher_flow.ymt"
        self.legacy_snapshot_path = legacy_snapshot_path

    # --- State ---

    @property
    def exists(self) -> bool:
        return self.meta_path.exists()

    def current(self) -> MetaFile:
        """Return the current state of startup.meta."""
        return read_meta_file(self.meta_path)

    def current_or_none(self) -> MetaFile | None:
        try:
            return self.current()
        except MetaFileNotFoundError:
            return None
        except MetaFileUnreadableError as exc:
            _LOG.warning("startup.meta unreadable: %s", exc)
            return None

    def boot_flow_exists(self) -> bool:
        return self.boot_flow_path.exists()

    def is_custom_boot_flow_present(self) -> bool:
        if not self.boot_flow_path.exists():
            return False
        try:
            text = self.boot_flow_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        return BOOT_FLOW_MARKER in text

    # --- Backups ---

    def has_backup(self) -> bool:
        return self.manifest_path.exists()

    # Alias kept for callers/tests from the old API.
    has_default_snapshot = has_backup

    def read_manifest(self) -> BackupManifest | None:
        if not self.manifest_path.exists():
            return None
        try:
            return BackupManifest.from_json(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            _LOG.warning("Could not read backup manifest %s: %s", self.manifest_path, exc)
            return None

    def ensure_backup(self) -> BackupManifest:
        """Capture the pre-lobby state of the install exactly once.

        Backups are never overwritten: once a manifest exists it is returned
        as-is.
        """
        existing = self.read_manifest()
        if existing is not None and self.manifest_path.exists():
            return existing

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        current = self.current_or_none()
        current_is_custom = bool(current and current.is_custom_template)
        legacy_backup = self.meta_path.parent / LEGACY_BACKUP_NAME

        source = "absent"
        meta_bytes: bytes | None = None
        if legacy_backup.is_file():
            meta_bytes = legacy_backup.read_bytes()
            source = "legacy-original"
        elif current is not None and not current_is_custom:
            meta_bytes = self.meta_path.read_bytes()
            source = "existing"
        elif (
            self.legacy_snapshot_path is not None
            and self.legacy_snapshot_path.is_file()
            and current_is_custom
        ):
            # v2.0 alpha stored the snapshot in %APPDATA%/startup.meta.snapshot.
            meta_bytes = self.legacy_snapshot_path.read_bytes()
            source = "v2-snapshot"

        meta_existed = meta_bytes is not None
        if meta_existed and meta_bytes is not None:
            atomic_write_bytes(self.backup_meta_path, meta_bytes)
        elif self.backup_meta_path.exists():
            self.backup_meta_path.unlink()

        boot_existed = False
        boot_bytes: bytes | None = None
        if self.boot_flow_path.is_file() and not (
            current_is_custom and self.is_custom_boot_flow_present()
        ):
            boot_bytes = self.boot_flow_path.read_bytes()
            boot_existed = True
        if boot_existed and boot_bytes is not None:
            atomic_write_bytes(self.backup_boot_path, boot_bytes)
        elif self.backup_boot_path.exists():
            self.backup_boot_path.unlink()

        manifest = BackupManifest(
            startup_meta_existed=meta_existed,
            boot_flow_existed=boot_existed,
            captured_at=datetime.now(UTC).isoformat(timespec="seconds"),
            source=source,
            startup_meta_sha256=(
                hashlib.sha256(meta_bytes).hexdigest() if meta_bytes is not None else None
            ),
            boot_flow_sha256=(
                hashlib.sha256(boot_bytes).hexdigest() if boot_bytes is not None else None
            ),
        )
        atomic_write_text(self.manifest_path, manifest.to_json(), encoding="utf-8", newline="\n")
        _LOG.info(
            "Captured pre-lobby backup at %s (meta_existed=%s, boot_existed=%s, source=%s)",
            self.backup_dir,
            meta_existed,
            boot_existed,
            source,
        )
        return manifest

    def clear_backup(self) -> None:
        """Delete the stored backup. Used by 'Clear backup' in the UI."""
        for path in (
            self.manifest_path,
            self.backup_meta_path,
            self.backup_boot_path,
        ):
            if path.exists():
                path.unlink()
        with contextlib.suppress(OSError):
            self.backup_dir.rmdir()
        _LOG.info("Cleared backup at %s", self.backup_dir)

    # Backwards-compatible alias.
    clear_snapshot = clear_backup

    # --- Apply / restore ---

    def _assert_paths_contained(self) -> None:
        """Refuse to touch game files reached through symlinks or junctions."""
        for target in (self.meta_path, self.boot_flow_path):
            if not is_path_within(self.install_path, target):
                raise MetaFileError(
                    f"Refusing to modify {target}: the path goes through a "
                    "symlink/junction or leaves the RDR2 install folder."
                )

    def _verified_backup_bytes(self, manifest: BackupManifest) -> tuple[bytes | None, bytes | None]:
        """Load backup files and verify their SHA-256 against the manifest.

        Manifests written by older builds have no checksums; those are accepted
        as-is. A mismatch or missing file aborts before anything is modified.
        """
        meta_bytes: bytes | None = None
        boot_bytes: bytes | None = None
        if manifest.startup_meta_existed:
            try:
                meta_bytes = self.backup_meta_path.read_bytes()
            except OSError as exc:
                raise MetaFileError(f"Backup startup.meta is missing or unreadable: {exc}") from exc
            if (
                manifest.startup_meta_sha256
                and hashlib.sha256(meta_bytes).hexdigest() != manifest.startup_meta_sha256
            ):
                raise MetaFileError(
                    "Backup startup.meta failed its integrity check. Refusing to "
                    "restore it; apply a lobby to refresh it or clear the backup."
                )
        if manifest.boot_flow_existed:
            try:
                boot_bytes = self.backup_boot_path.read_bytes()
            except OSError as exc:
                raise MetaFileError(
                    f"Backup boot_launcher_flow.ymt is missing or unreadable: {exc}"
                ) from exc
            if (
                manifest.boot_flow_sha256
                and hashlib.sha256(boot_bytes).hexdigest() != manifest.boot_flow_sha256
            ):
                raise MetaFileError(
                    "Backup boot_launcher_flow.ymt failed its integrity check. "
                    "Refusing to restore it; apply a lobby to refresh it or clear the backup."
                )
        return meta_bytes, boot_bytes

    def _rollback_failed_apply(
        self, previous_meta: bytes | None, previous_boot: bytes | None
    ) -> None:
        """Best-effort undo after a partially failed apply.

        Restores exactly what was in place immediately before the apply (which
        may itself have been a previous private lobby or no file at all).
        """
        try:
            if previous_meta is not None:
                atomic_write_bytes(self.meta_path, previous_meta)
            elif self.meta_path.exists():
                self.meta_path.unlink()
            if previous_boot is not None:
                atomic_write_bytes(self.boot_flow_path, previous_boot)
            elif self.boot_flow_path.exists():
                self.boot_flow_path.unlink()
        except OSError as exc:
            _LOG.warning("Could not roll back partially applied lobby files: %s", exc)

    def _read_bytes_or_none(self, path: Path) -> bytes | None:
        try:
            return path.read_bytes() if path.is_file() else None
        except OSError:
            return None

    def apply_lobby(
        self,
        passphrase: str,
        lobby_number: int = 1,
        extra_uniqueness: int = 0,
    ) -> MetaFile:
        """Write the private-lobby files for the given passphrase.

        Replaces both game files (backing up originals first). Returns the
        parsed new state of startup.meta.
        """
        if not self.meta_path.parent.is_dir():
            raise MetaFileNotFoundError(f"RDR2 data directory not found: {self.meta_path.parent}")
        self._assert_paths_contained()
        # Validate and render before touching anything on disk.
        meta_bytes = render_startup_meta_bytes(passphrase, lobby_number, extra_uniqueness)
        boot_bytes = render_boot_launcher_flow_bytes()

        self.ensure_backup()
        previous_meta = self._read_bytes_or_none(self.meta_path)
        previous_boot = self._read_bytes_or_none(self.boot_flow_path)
        try:
            atomic_write_bytes(self.boot_flow_path, boot_bytes)
            atomic_write_bytes(self.meta_path, meta_bytes)
        except OSError as exc:
            self._rollback_failed_apply(previous_meta, previous_boot)
            raise MetaFileError(f"Could not write lobby files: {exc}") from exc
        _LOG.info(
            "Applied lobby to %s (passphrase=***, number=%d, uniqueness=%d)",
            self.meta_path,
            lobby_number,
            extra_uniqueness,
        )
        return read_meta_file(self.meta_path)

    def restore_public(self) -> bool:
        """Restore the install to its pre-lobby state.

        Returns True when something was restored/removed, False when the
        install already looked public and had no backup.
        """
        manifest = self.read_manifest()
        current = self.current_or_none()

        if manifest is None:
            if current is None:
                return False
            if current.is_custom_template or self.is_custom_boot_flow_present():
                self._assert_paths_contained()
                if self.meta_path.exists():
                    self.meta_path.unlink()
                if self.is_custom_boot_flow_present():
                    self.boot_flow_path.unlink()
                _LOG.info("Removed private-lobby files from %s", self.install_path)
                return True
            return False

        was_private = (
            current is not None and (current.is_custom_template or current.has_private_lobby())
        ) or self.is_custom_boot_flow_present()
        if not was_private:
            return False

        self._assert_paths_contained()
        meta_bytes, boot_bytes = self._verified_backup_bytes(manifest)
        try:
            if manifest.startup_meta_existed and meta_bytes is not None:
                atomic_write_bytes(self.meta_path, meta_bytes)
            elif self.meta_path.exists():
                self.meta_path.unlink()

            if manifest.boot_flow_existed and boot_bytes is not None:
                atomic_write_bytes(self.boot_flow_path, boot_bytes)
            elif self.boot_flow_path.exists():
                self.boot_flow_path.unlink()
        except OSError as exc:
            raise MetaFileError(f"Could not restore original files: {exc}") from exc
        _LOG.info("Restored public state for %s", self.install_path)
        return True

    # Backwards-compatible alias.
    restore_default = restore_public
