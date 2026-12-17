"""Filesystem permission hardening helpers.

The app stores its encryption key, lobby files, config and backups under the
per-user data directory. On POSIX we tighten permission bits to owner-only.
On Windows, ``chmod`` does not set an ACL, so we use ``icacls`` to replace
inherited permissions with an explicit DACL granting full control only to the
file owner (OWNER RIGHTS), SYSTEM and Administrators. New files created inside
a hardened directory inherit that DACL.

All helpers are best-effort: a failure is logged and never breaks the app.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

_LOG = logging.getLogger(__name__)

# Well-known SIDs (locale-independent): OWNER RIGHTS, LocalSystem, Administrators.
_WINDOWS_OWNER_SIDS = ("*S-1-3-4", "*S-1-5-18", "*S-1-5-32-544")


def is_link_or_junction(path: Path) -> bool:
    """Return True if ``path`` is a symlink or (on Windows) a junction.

    Errors are treated cautiously as "yes" so callers refuse the operation.
    """
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
    except OSError:
        return True
    return False


def is_path_within(root: Path, target: Path) -> bool:
    """Return True if ``target`` stays inside ``root`` without links/junctions.

    Both paths must be lexically rooted at the same place (callers normally
    build ``target`` as ``root / relative``). Every component from ``root``
    down to ``target`` is checked for symlinks/junctions, and the resolved
    target must remain under the resolved root. Any error is treated as
    unsafe (returns False).
    """
    try:
        rel = target.relative_to(root)
    except ValueError:
        return False
    current = root
    for part in rel.parts:
        current = current / part
        if is_link_or_junction(current):
            return False
    try:
        root_resolved = root.resolve(strict=True)
        target_resolved = target.resolve(strict=False)
        target_resolved.relative_to(root_resolved)
    except (OSError, RuntimeError, ValueError):
        return False
    return True


def restrict_to_owner(path: Path, *, is_dir: bool = False) -> bool:
    """Restrict ``path`` so only its owner (plus SYSTEM/Admins on Windows) can access it.

    Returns True on success, False if the restriction could not be applied
    (the failure is logged).
    """
    try:
        if sys.platform == "win32":
            return _restrict_windows(path, is_dir=is_dir)
        path.chmod(0o700 if is_dir else 0o600)
    except OSError as exc:
        _LOG.warning("Could not restrict permissions on %s: %s", path, exc)
        return False
    return True


def _restrict_windows(path: Path, *, is_dir: bool) -> bool:
    suffix = "(OI)(CI)(F)" if is_dir else "(F)"
    args = [
        "icacls",
        str(path),
        "/inheritance:r",
        "/grant:r",
        *(f"{sid}:{suffix}" for sid in _WINDOWS_OWNER_SIDS),
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(  # noqa: S603 -- fixed system command, args not through a shell
            args,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            creationflags=creationflags,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _LOG.warning("Could not run icacls on %s: %s", path, exc)
        return False
    if result.returncode != 0:
        output = (result.stderr or result.stdout or "").strip()
        _LOG.warning("icacls failed on %s (exit %s): %s", path, result.returncode, output)
        return False
    return True
