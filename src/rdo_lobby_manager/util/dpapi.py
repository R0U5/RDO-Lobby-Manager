"""Windows DPAPI helpers for wrapping the local encryption key.

The lobby passphrases are encrypted with a random 32-byte master key stored in
``%APPDATA%\\RDOLobbyManager\\.lobby_key``. Copying that folder to another
Windows account or machine would otherwise copy both the ciphertext and the
key. Wrapping the key with ``CryptProtectData`` (current-user scope) means the
key can only be unwrapped by the same Windows user on the same machine.

All functions are safe to call on non-Windows platforms: :func:`available`
returns False there and the crypto module stores the raw key instead.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

# Additional entropy binds the blob to this application. Not a secret; it just
# prevents another program's DPAPI blob from being substituted for ours.
_ENTROPY = b"rdo-lobby-manager-v2-dpapi"

_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def available() -> bool:
    """Return True when Windows DPAPI can be used."""
    return sys.platform == "win32"


def _make_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_char]]:
    # create_string_buffer always allocates at least one byte, which keeps the
    # pointer valid even for empty input.
    buffer = ctypes.create_string_buffer(data, max(len(data), 1))
    blob = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    return blob, buffer


def _read_output_blob(out_blob: _DataBlob) -> bytes:
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData) if out_blob.cbData else b""
    finally:
        if out_blob.pbData:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def _configure_prototypes() -> None:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL

    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL

    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p


def protect(data: bytes) -> bytes | None:
    """Wrap ``data`` with the current user's DPAPI key.

    Returns the protected blob, or None if DPAPI is unavailable or fails.
    """
    if not available():
        return None
    try:
        _configure_prototypes()
        in_blob, _in_buf = _make_blob(data)
        entropy_blob, _entropy_buf = _make_blob(_ENTROPY)
        out_blob = _DataBlob()
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "RDO Lobby Manager key",
            ctypes.byref(entropy_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            return None
        return _read_output_blob(out_blob)
    except (AttributeError, OSError, ValueError):
        return None


def unprotect(blob: bytes) -> bytes | None:
    """Unwrap a blob produced by :func:`protect` for the current user.

    Returns None if DPAPI is unavailable, the user/machine differs, or the
    blob was tampered with.
    """
    if not available() or not blob:
        return None
    try:
        _configure_prototypes()
        in_blob, _in_buf = _make_blob(blob)
        entropy_blob, _entropy_buf = _make_blob(_ENTROPY)
        out_blob = _DataBlob()
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(entropy_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            return None
        return _read_output_blob(out_blob)
    except (AttributeError, OSError, ValueError):
        return None
