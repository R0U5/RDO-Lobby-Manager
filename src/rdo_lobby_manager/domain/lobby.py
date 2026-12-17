"""Lobby — the core domain object.

A Lobby represents a saved private-lobby configuration that can be applied to
the RDR2 startup.meta file. It has a name (used as the filename), a passphrase
(stored encrypted at rest), and a metadata version.

This module's job is to enforce invariants that the original Qt6 tool left
unprotected, so a Lobby object is *always* safe to serialize, write to disk,
or pass to the meta-file writer without re-validation.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime

# --- Constants ---

# Name constraints. Tight enough to be safe on every supported FS, loose
# enough to allow normal Latin/Cyrillic/CJK names.
NAME_MIN_LEN = 1
NAME_MAX_LEN = 64

# Passphrase constraints. The original tool had no limit; a too-long passphrase
# could cause the meta file to grow past what the RAGE engine accepts. 256
# is a generous cap that won't hit game-side limits.
PASSPHRASE_MIN_LEN = 1
PASSPHRASE_MAX_LEN = 256

# Schema version. Bump on any change to on-disk format.
SCHEMA_VERSION = 2


# Filename safety. We restrict the character set rather than try to escape
# bad characters, because the latter opens the door to spoofing (e.g. names
# that look identical under Unicode normalization).
# Allowed: any Unicode letter or digit, space, hyphen, underscore, dot,
# parentheses. Disallowed: path separators (/, \\), colons (Windows drive
# letters), control chars, anything that's not a letter, digit, or the
# specific punctuation set below.
def _is_allowed_name_char(ch: str) -> bool:
    """True if `ch` is a letter, digit, or one of the allowed punctuation marks."""
    if ch in " _.-()":
        return True
    cat = unicodedata.category(ch)
    return cat.startswith("L") or cat.startswith("N")


# Strict subset of disallowed characters shown to users in error messages.
_DISALLOWED_NAME_CHARS_HINT = '/ \\ : * ? " < > | and control characters'

# A name that is all-whitespace, or contains only dots, is reserved
# (matches Windows reserved names: CON, PRN, AUX, NUL, COM1-9, LPT1-9).
_WINDOWS_RESERVED = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

# --- Exceptions ---


class LobbyError(ValueError):
    """Base class for Lobby validation errors."""


class InvalidLobbyNameError(LobbyError):
    """The lobby name failed validation."""


class InvalidPassphraseError(LobbyError):
    """The passphrase failed validation."""


# --- The dataclass ---


@dataclass(frozen=True, slots=True)
class Lobby:
    """A single saved private-lobby configuration.

    Fields:
        name: human-readable identifier, also used as the .lobby filename
              (without extension). Validated against NAME_RE.
        passphrase: the lobby password/code. Validated for length and
                    forbidden characters. Stored encrypted on disk.
        created_at: UTC timestamp of when the lobby was first created.
        modified_at: UTC timestamp of the last modification.
        notes: optional freeform field for the user (no constraints).
        lobby_number: the original tool's "lobby number" (1-32, default 1).
            Friends must use the same lobby number to land in the same lobby.
    """

    name: str
    passphrase: str
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    modified_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    notes: str = ""
    lobby_number: int = 1

    def __post_init__(self) -> None:
        # Validate each field before the frozen instance is created.
        normalized_name = _validate_name(self.name)
        normalized_pass = _validate_passphrase(self.passphrase)
        normalized_number = _validate_lobby_number(self.lobby_number)
        object.__setattr__(self, "name", normalized_name)
        object.__setattr__(self, "passphrase", normalized_pass)
        object.__setattr__(self, "lobby_number", normalized_number)

    @property
    def max_players(self) -> int:
        """Deprecated alias for :attr:`lobby_number` (v2.0 alpha name)."""
        return self.lobby_number

    # --- File path helpers ---

    @property
    def file_stem(self) -> str:
        """Return the safe-on-every-FS stem for the .lobby file.

        Unicode-normalized to NFC and stripped of leading/trailing dots and
        whitespace, so the same logical name always produces the same file
        regardless of which input form was used.
        """
        return self.name.strip().strip(".")

    def to_filename(self) -> str:
        """Return the full .lobby filename."""
        return f"{self.file_stem}.lobby"

    # --- Mutation ---

    def with_changes(
        self,
        *,
        name: str | None = None,
        passphrase: str | None = None,
        notes: str | None = None,
        lobby_number: int | None = None,
        max_players: int | None = None,
    ) -> Lobby:
        """Return a new Lobby with the specified fields updated.

        The original instance is unchanged (frozen). updated modified_at.
        """
        new_name = name if name is not None else self.name
        new_pass = passphrase if passphrase is not None else self.passphrase
        new_notes = notes if notes is not None else self.notes
        requested_number = lobby_number if lobby_number is not None else max_players
        new_number = requested_number if requested_number is not None else self.lobby_number
        return Lobby(
            name=new_name,
            passphrase=new_pass,
            created_at=self.created_at,
            modified_at=datetime.now(UTC),
            notes=new_notes,
            lobby_number=new_number,
        )


# --- Validators (private) ---


def _validate_name(raw: str) -> str:
    """Normalize and validate a lobby name. Raises InvalidLobbyNameError on failure.

    Normalization steps:
    1. Strip leading/trailing whitespace.
    2. Unicode-normalize to NFC so the same logical name produces one file.
    """
    if not isinstance(raw, str):
        raise InvalidLobbyNameError(f"Lobby name must be a string, got {type(raw).__name__}")
    stripped = raw.strip()
    nfc = unicodedata.normalize("NFC", stripped)
    if len(nfc) < NAME_MIN_LEN:
        raise InvalidLobbyNameError("Lobby name cannot be empty.")
    if len(nfc.encode("utf-8")) > NAME_MAX_LEN:
        raise InvalidLobbyNameError(f"Lobby name exceeds {NAME_MAX_LEN} bytes (UTF-8).")
    if not all(_is_allowed_name_char(ch) for ch in nfc):
        for i, ch in enumerate(nfc):
            if not _is_allowed_name_char(ch):
                raise InvalidLobbyNameError(
                    f"Invalid character {ch!r} at position {i} in lobby name. "
                    f"Names may contain letters, digits, spaces, and . _ - ( ) only. "
                    f"Disallowed: {_DISALLOWED_NAME_CHARS_HINT}."
                )
        raise InvalidLobbyNameError(f"Invalid lobby name {nfc!r}.")
    if nfc.upper() in _WINDOWS_RESERVED:
        raise InvalidLobbyNameError(f"Invalid lobby name {nfc!r}: reserved system name on Windows.")
    if nfc in {".", ".."}:
        raise InvalidLobbyNameError(f"Invalid lobby name {nfc!r}: reserved path component.")
    return nfc


def _validate_lobby_number(raw: int) -> int:
    """Validate lobby_number is within 1-32 inclusive."""
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise LobbyError(f"Lobby number must be an integer, got {type(raw).__name__}")
    if not (1 <= raw <= 32):
        raise LobbyError("Lobby number must be between 1 and 32 inclusive.")
    return raw


def _validate_passphrase(raw: str) -> str:
    """Validate a lobby passphrase. Raises InvalidPassphraseError on failure."""
    if not isinstance(raw, str):
        raise InvalidPassphraseError(f"Passphrase must be a string, got {type(raw).__name__}")
    if len(raw) < PASSPHRASE_MIN_LEN:
        raise InvalidPassphraseError("Passphrase cannot be empty.")
    if len(raw) > PASSPHRASE_MAX_LEN:
        raise InvalidPassphraseError(
            f"Passphrase exceeds {PASSPHRASE_MAX_LEN} characters. Got {len(raw)}. "
            "This limit exists to keep the meta file within the size range the game engine accepts."
        )
    if "--" in raw:
        raise InvalidPassphraseError(
            "Passphrase cannot contain '--' (it is written into an XML comment in startup.meta)."
        )
    for char in raw:
        code = ord(char)
        if code < 0x20 or code == 0x7F:
            display = {chr(10): "newline", chr(13): "carriage return", chr(0): "NUL"}.get(
                char, f"control character U+{code:04X}"
            )
            raise InvalidPassphraseError(f"Passphrase cannot contain {display} characters.")
    return raw
