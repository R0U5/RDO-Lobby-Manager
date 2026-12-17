"""Symmetric encryption for at-rest lobby passphrases.

Fixes B6 from the decompilation: in the original Qt6 tool, the .lobby file
contained the actual passphrase in plaintext. Here, passphrases are encrypted
with Fernet (AES-128-CBC + HMAC-SHA256) before being written to disk.

Key management:
- A 32-byte URL-safe base64-encoded key is generated on first run with
  `secrets.token_bytes(32)` (cryptographically secure RNG).
- The key file lives in the user's data directory (e.g. %APPDATA%\\RDOLobbyManager).
- The key file has restrictive permissions (0o600 on POSIX, owner-only ACL on
  Windows) and is wrapped with Windows DPAPI (current-user scope) when
  available. Legacy raw 32-byte key files remain readable.
- The key never leaves the machine. There's no recovery mechanism by design —
  if the user loses the key, their saved lobbies are unreadable. They'll be
  prompted to re-enter them or migrate from the old plaintext format.

This is a LOCAL threat model: protecting against someone with file-system
access reading the passphrases. It is NOT a defense against someone with
admin/root on the machine (they can read any file and the key alongside).
For that, use full-disk encryption (BitLocker / FileVault / LUKS).
"""

from __future__ import annotations

import base64
import contextlib
import os
import secrets
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from rdo_lobby_manager.config import paths as app_paths
from rdo_lobby_manager.util import dpapi
from rdo_lobby_manager.util.atomic_write import atomic_write_bytes
from rdo_lobby_manager.util.fs_security import restrict_to_owner
from rdo_lobby_manager.util.log import get_logger

_LOG = get_logger(__name__)

# Prefix marking a DPAPI-wrapped key file. A key file without it is the legacy
# raw 32-byte format (readable and silently wrapped on the next rotation; while
# the same raw key remains valid it keeps working, see _read_key_file).
_KEY_WRAP_MAGIC = b"RDOLMDP1"
_RAW_KEY_SIZE = 32

# HKDF info string for deriving an application-scoped key. Changing this
# invalidates all existing ciphertexts. Don't change it after release.
_KDF_INFO = b"rdo-lobby-manager-v2-fernet-key"
_KDF_SALT = b"rdo-lobby-manager-v2-salt"


class CryptoError(Exception):
    """Base class for crypto failures."""


class KeyFileError(CryptoError):
    """The on-disk key file is missing, unreadable, or corrupted."""


class DecryptionError(CryptoError):
    """A ciphertext could not be decrypted. The key may have changed, or
    the data was tampered with. Not the same as `cryptography.InvalidToken`
    because we want to wrap it in a domain-specific error.
    """


# --- Key management ---


def _derive_fernet_key(master_key: bytes) -> bytes:
    """Derive a Fernet-compatible key from a master key using HKDF-SHA256.

    Returns a 32-byte urlsafe-base64-encoded string (44 chars), which is
    what Fernet requires.

    Why HKDF? The user-facing master key is stored as 32 raw random bytes.
    HKDF lets us derive a Fernet key from it while keeping the master key
    file format stable if we ever need to derive other keys from it
    (e.g. for LAN sync identities in v2).
    """
    kdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_KDF_SALT,
        info=_KDF_INFO,
    )
    raw = kdf.derive(master_key)
    return base64.urlsafe_b64encode(raw)


def _encode_key_for_disk(raw_key: bytes) -> bytes:
    """Wrap ``raw_key`` with DPAPI on Windows when available.

    Falls back to the raw 32-byte format if DPAPI fails, so key creation can
    never be blocked by an unavailable crypto API.
    """
    if dpapi.available():
        wrapped = dpapi.protect(raw_key)
        if wrapped is not None:
            return _KEY_WRAP_MAGIC + wrapped
        _LOG.warning("DPAPI key wrapping failed; storing the key unwrapped")
    return raw_key


def _decode_key_file(data: bytes, path: Path) -> bytes:
    """Decode a key file in either the DPAPI-wrapped or legacy raw format."""
    if data.startswith(_KEY_WRAP_MAGIC):
        if not dpapi.available():
            raise KeyFileError(
                f"Key file at {path} is DPAPI-wrapped and can only be read on "
                "Windows by the user account that created it."
            )
        raw = dpapi.unprotect(data[len(_KEY_WRAP_MAGIC) :])
        if raw is None or len(raw) != _RAW_KEY_SIZE:
            raise KeyFileError(
                f"Key file at {path} could not be unwrapped with DPAPI. It may "
                "have been copied from another user or machine, or tampered with."
            )
        return raw

    if len(data) != _RAW_KEY_SIZE:
        raise KeyFileError(
            f"Key file at {path} has wrong size "
            f"({len(data)} bytes, expected {_RAW_KEY_SIZE}). The file may be "
            "corrupted."
        )
    return data


def _migrate_raw_key_to_dpapi(path: Path, raw_key: bytes) -> None:
    """Best-effort upgrade of a legacy raw key file to the DPAPI format."""
    if not dpapi.available():
        return
    wrapped = dpapi.protect(raw_key)
    if wrapped is None:
        return
    try:
        atomic_write_bytes(path, _KEY_WRAP_MAGIC + wrapped)
        restrict_to_owner(path)
    except OSError as exc:
        _LOG.warning("Could not wrap legacy key file %s with DPAPI: %s", path, exc)
        return
    _LOG.info("Wrapped legacy key file %s with Windows DPAPI", path)


def _read_key_file(path: Path) -> bytes:
    try:
        data = path.read_bytes()
    except OSError as exc:
        msg = f"Cannot read key file at {path}: {exc}"
        raise KeyFileError(msg) from exc
    raw = _decode_key_file(data, path)
    if not data.startswith(_KEY_WRAP_MAGIC) and len(data) == _RAW_KEY_SIZE:
        _migrate_raw_key_to_dpapi(path, raw)
    return raw


def _create_key_file_exclusive(path: Path, data: bytes) -> bool:
    """Create ``path`` with ``data`` only if it does not already exist.

    Writes to a private temp file and hard-links it into place, so concurrent
    first-run instances cannot observe a half-written key and cannot overwrite
    each other's key. Returns False if another process won the race.
    """
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    fd = -1
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        fd = os.open(tmp, flags, 0o600)
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(data)
            handle.flush()
        restrict_to_owner(tmp)

        try:
            os.link(tmp, path)
            return True
        except FileExistsError:
            return False
        except OSError:
            # Filesystems without hard-link support (e.g. FAT/exFAT): fall
            # back to an exclusive create at the destination.
            try:
                fd = os.open(path, flags, 0o600)
            except FileExistsError:
                return False
            with os.fdopen(fd, "wb") as handle:
                fd = -1
                handle.write(data)
                handle.flush()
            restrict_to_owner(path)
            return True
    except FileExistsError:
        return False
    except OSError as exc:
        msg = f"Cannot create key file at {path}: {exc}"
        raise KeyFileError(msg) from exc
    finally:
        if fd >= 0:
            with contextlib.suppress(OSError):
                os.close(fd)
        with contextlib.suppress(OSError):
            tmp.unlink()


def _read_or_create_key_file(path: Path) -> bytes:
    """Read the master key from disk, creating a new one if missing.

    Raises KeyFileError if the file exists but is unreadable / wrong size.
    """
    if path.exists():
        return _read_key_file(path)

    # First run: generate a new key with a secure RNG.
    new_key = secrets.token_bytes(_RAW_KEY_SIZE)
    encoded = _encode_key_for_disk(new_key)
    if not _create_key_file_exclusive(path, encoded):
        # Another instance created the key first; use theirs.
        return _read_key_file(path)
    _LOG.info("Generated new encryption key at %s", path)
    return new_key


# --- The high-level API ---


@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    """Return a process-wide Fernet instance, lazily initialising the key.

    Cached so the key is only read from disk once per process.
    """
    path = app_paths.crypto_key_file()
    master = _read_or_create_key_file(path)
    derived = _derive_fernet_key(master)
    return Fernet(derived)


def reset_cached_fernet() -> None:
    """Drop the cached Fernet instance. Used by tests and by the 'regenerate
    key' admin action (when a user wants to invalidate old ciphertexts).
    """
    _get_fernet.cache_clear()


def encrypt(plaintext: str) -> str:
    """Encrypt a UTF-8 string, return a URL-safe base64 token string.

    The token is what gets written to disk. Fernet tokens are self-describing
    (version byte + timestamp + IV + ciphertext + HMAC) and authenticated:
    any tamper is detected on decrypt.
    """
    if not isinstance(plaintext, str):
        msg = f"encrypt() requires str, got {type(plaintext).__name__}"
        raise TypeError(msg)
    token = _get_fernet().encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt(token: str) -> str:
    """Decrypt a Fernet token back to its UTF-8 string.

    Raises DecryptionError on any failure (wrong key, tampered data, garbled
    input). The caller should treat this as a hard error — there's no
    recovery other than to re-enter the passphrase.
    """
    if not isinstance(token, str):
        msg = f"decrypt() requires str, got {type(token).__name__}"
        raise TypeError(msg)
    try:
        plaintext = _get_fernet().decrypt(token.encode("ascii"))
    except InvalidToken as exc:
        msg = (
            "Could not decrypt lobby passphrase. The encryption key may have "
            "changed (e.g. if the data directory was wiped) or the file was "
            "tampered with."
        )
        raise DecryptionError(msg) from exc
    return plaintext.decode("utf-8")


def is_encrypted_token(s: str) -> bool:
    """Return True if `s` looks like a Fernet token (and not a plaintext passphrase).

    Used by the v1->v2 migration to distinguish old plaintext .lobby files
    from new encrypted ones without raising.
    """
    if not isinstance(s, str):
        return False
    # Fernet tokens are 44+ char urlsafe base64, always start with 'gAAAAA'
    if not s.startswith("gAAAAA"):
        return False
    try:
        # If it round-trips through Fernet, it's definitely one of ours.
        decrypt(s)
        return True
    except (DecryptionError, TypeError, ValueError):
        return False
