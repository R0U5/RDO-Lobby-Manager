"""Auto-detect RDR2 install locations across Steam, Epic, and Rockstar Launcher.

Detection is best-effort and read-only: we inspect registry keys, launcher
metadata files and common directories, then validate each candidate by
checking for the game's executables and ``x64`` data folder.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from rdo_lobby_manager.util.log import get_logger

_LOG = get_logger(__name__)

# --- Constants ---

_RDR2_EXE_WINDOWS = "RDR2.exe"
_RDR2_EXE_LINUX = "RDR2"

# GetDriveTypeW return value for a mapped network drive.
_DRIVE_REMOTE = 4

# Steam's default library locations per platform (fallbacks when the registry
# has nothing or on non-Windows platforms).
_STEAM_DEFAULT_PATHS: dict[str, list[Path]] = {
    "win32": [
        Path("C:/Program Files (x86)/Steam"),
        Path("C:/Program Files/Steam"),
    ],
    "linux": [
        Path.home() / ".steam" / "steam",
        Path.home() / ".steam" / "root",
        Path.home() / ".local" / "share" / "Steam",
    ],
    "darwin": [
        Path.home() / "Library" / "Application Support" / "Steam",
    ],
}

# Subpath inside a Steam library where RDR2 installs.
_STEAM_RDR2_SUBPATH = "steamapps/common/Red Dead Redemption 2"
_STEAM_RDR2_APPID = "1174180"

_EPIC_DEFAULT_PATHS: dict[str, list[Path]] = {
    "win32": [
        Path("C:/ProgramData/Epic/EpicGamesLauncher/Data/Manifests"),
        Path("C:/Program Files/Epic Games"),
    ],
    "darwin": [
        Path.home() / "Library" / "Application Support" / "Epic",
    ],
}
_EPIC_RDR2_APP_NAME = "Red Dead Redemption 2"
_EPIC_RDR2_APP_NAMES = (
    "red dead redemption 2",
    "reddeadredemption2",
    "rdr2",
)

_ROCKSTAR_DEFAULT_PATHS: dict[str, list[Path]] = {
    "win32": [
        Path("C:/Program Files/Rockstar Games/Red Dead Redemption 2"),
        Path("C:/Program Files (x86)/Rockstar Games/Red Dead Redemption 2"),
        Path("C:/Program Files/Rockstar Games/Launcher/Red Dead Redemption 2"),
        Path("C:/Program Files (x86)/Rockstar Games/Launcher/Red Dead Redemption 2"),
    ],
}

# Marker files/dirs that together prove "this is an RDR2 install root".
_RDR2_MARKERS = (
    "RDR2.exe",
    "RDR2",
    "x64",
    "PlayRDR2.exe",
)


# --- Data types ---


@dataclass(frozen=True, slots=True)
class InstallCandidate:
    """A possible RDR2 install location.

    ``source`` is a human-readable label of where we found this candidate
    ("Steam library", "Epic Games Store manifest", "Rockstar Launcher", ...).
    """

    path: Path
    source: str
    is_valid: bool
    notes: str = ""

    def __str__(self) -> str:
        marker = "✓" if self.is_valid else "✗"
        return f"{marker} {self.path}  [{self.source}]"


# --- Validation ---


def normalize_install_path(path: Path) -> Path:
    """Accept a few common mistakes (selecting ``x64`` or ``x64/data``)."""
    try:
        resolved = path.expanduser()
    except (OSError, RuntimeError):
        resolved = path
    if resolved.name.lower() == "data" and resolved.parent.name.lower() == "x64":
        return resolved.parent.parent
    if resolved.name.lower() == "x64" and (resolved / "data").is_dir():
        return resolved.parent
    return resolved


def is_network_path(path: Path) -> bool:
    """Return True for UNC paths and, on Windows, mapped network drives.

    Network installs are rejected so the app never reads or writes game files
    (or backups) across SMB shares.
    """
    text = str(path)
    if text.startswith(("\\\\", "//")):
        return True
    if sys.platform == "win32":
        drive = path.drive
        if drive:
            try:
                root = drive + "\\"
                drive_type = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root))
                if drive_type == _DRIVE_REMOTE:
                    return True
            except (AttributeError, OSError, ValueError):
                pass
    return False


def is_valid_rdr2_install(path: Path) -> bool:
    """Return True if ``path`` looks like an RDR2 install directory.

    Requires the ``x64`` folder plus either the game executable or Rockstar's
    pre-launcher, so random folders named "Red Dead Redemption 2" or partial
    Steam library leftovers are rejected. Network paths are rejected.
    """
    path = normalize_install_path(path)
    if is_network_path(path):
        return False
    if not path.is_dir():
        return False
    hits = sum(1 for marker in _RDR2_MARKERS if (path / marker).exists())
    has_x64 = (path / "x64").is_dir()
    has_exe = (path / _RDR2_EXE_WINDOWS).is_file() or (path / _RDR2_EXE_LINUX).is_file()
    has_prelauncher = (path / "PlayRDR2.exe").is_file()
    if has_x64 and (has_exe or has_prelauncher):
        return True
    return hits >= 3


# --- Platform helpers ---


def _read_registry_values(
    hive_name: str,
    subkey: str,
    value_names: Iterable[str],
) -> dict[str, str]:
    """Read string values from the Windows registry (empty dict off Windows)."""
    if sys.platform != "win32":
        return {}
    try:
        import winreg  # noqa: PLC0415  -- Windows-only stdlib module
    except ImportError:
        return {}
    hives = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    hive = hives.get(hive_name)
    if hive is None:
        return {}
    out: dict[str, str] = {}
    try:
        with winreg.OpenKey(hive, subkey) as key:
            for name in value_names:
                try:
                    value, _ = winreg.QueryValueEx(key, name)
                except OSError:
                    continue
                if isinstance(value, str) and value:
                    out[name] = value
    except OSError:
        return {}
    return out


def _windows_steam_roots() -> list[Path]:
    roots: list[Path] = []
    queries = [
        ("HKCU", r"Software\Valve\Steam", ("SteamPath",)),
        ("HKLM", r"SOFTWARE\WOW6432Node\Valve\Steam", ("InstallPath",)),
        ("HKLM", r"SOFTWARE\Valve\Steam", ("InstallPath",)),
    ]
    for hive, subkey, names in queries:
        for value in _read_registry_values(hive, subkey, names).values():
            roots.append(Path(value))
    return roots


def _windows_rockstar_folders() -> list[Path]:
    folders: list[Path] = []
    queries = [
        (
            "HKLM",
            r"SOFTWARE\WOW6432Node\Rockstar Games\Red Dead Redemption 2",
            ("InstallFolder", "InstallLocation", "InstallDir"),
        ),
        (
            "HKLM",
            r"SOFTWARE\Rockstar Games\Red Dead Redemption 2",
            ("InstallFolder", "InstallLocation", "InstallDir"),
        ),
        (
            "HKCU",
            r"Software\Rockstar Games\Red Dead Redemption 2",
            ("InstallFolder", "InstallLocation", "InstallDir"),
        ),
        (
            "HKLM",
            r"SOFTWARE\WOW6432Node\Rockstar Games\Launcher",
            ("InstallFolder", "InstallLocation"),
        ),
    ]
    for hive, subkey, names in queries:
        for value in _read_registry_values(hive, subkey, names).values():
            candidate = Path(value)
            folders.append(candidate)
            folders.append(candidate / "Red Dead Redemption 2")
    return folders


# --- Search ---


def _unescape_vdf_path(raw: str) -> str:
    return raw.replace("\\\\", "\\")


def _steam_libraries_from_config(config_path: Path) -> Iterator[Path]:
    """Parse Steam's libraryfolders.vdf and yield every library path."""
    if not config_path.exists():
        return
    try:
        text = config_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        _LOG.warning("Could not read Steam config %s: %s", config_path, exc)
        return
    # Modern format: "path"  "F:\\SteamLibrary"
    found_any = False
    for match in re.finditer(r'"path"\s+"([^"]+)"', text):
        found_any = True
        yield Path(_unescape_vdf_path(match.group(1)))
    if found_any:
        return
    # Legacy format: "1"  "D:\\SteamLibrary" (value looks like a path)
    for match in re.finditer(r'"\d+"\s+"([^"]+)"', text):
        val = _unescape_vdf_path(match.group(1))
        if "\\" in val or "/" in val or ":" in val:
            yield Path(val)


def _path_key(path: Path) -> str:
    """Case-insensitive identity key for de-duplicating candidate paths."""
    try:
        return os.path.normcase(str(path.resolve()))
    except (OSError, RuntimeError):
        return os.path.normcase(str(path))


def _steam_roots() -> list[Path]:
    roots: list[Path] = []
    if sys.platform == "win32":
        roots.extend(_windows_steam_roots())
    roots.extend(_STEAM_DEFAULT_PATHS.get(sys.platform, []))
    unique: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = _path_key(root)
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return unique


def _find_in_steam() -> Iterator[InstallCandidate]:
    """Search Steam libraries (default + additional) for RDR2."""
    seen_paths: set[str] = set()
    for steam_root in _steam_roots():
        if not steam_root.is_dir():
            continue
        libraries: list[tuple[Path, bool]] = [(steam_root, True)]
        vdf_path = steam_root / "steamapps" / "libraryfolders.vdf"
        for lib in _steam_libraries_from_config(vdf_path):
            libraries.append((lib, False))
        # Legacy config.vdf location
        legacy = steam_root / "config" / "config.vdf"
        if legacy.is_file():
            try:
                text = legacy.read_text(encoding="utf-8", errors="replace")
                for match in re.finditer(r'"BaseInstallFolder_\d+"\s+"([^"]+)"', text):
                    libraries.append((Path(_unescape_vdf_path(match.group(1))), False))
            except OSError:
                pass

        for lib, is_default in libraries:
            candidate = normalize_install_path(lib / _STEAM_RDR2_SUBPATH)
            key = _path_key(candidate)
            if key in seen_paths:
                continue
            seen_paths.add(key)
            if candidate.is_dir():
                yield InstallCandidate(
                    path=candidate,
                    source="Steam default library" if is_default else "Steam additional library",
                    is_valid=is_valid_rdr2_install(candidate),
                )


def _epic_manifest_dirs() -> list[Path]:
    return list(_EPIC_DEFAULT_PATHS.get(sys.platform, []))


def _read_epic_manifest(manifest_path: Path) -> InstallCandidate | None:
    """Parse one Epic ``.item`` manifest, returning a candidate for RDR2."""
    try:
        raw_text = manifest_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    data: dict[str, object] = {}
    try:
        loaded = json.loads(raw_text)
    except json.JSONDecodeError:
        loaded = None
    if isinstance(loaded, dict):
        data = loaded
    display = str(data.get("DisplayName", ""))
    app_name = str(data.get("AppName", ""))
    combined = f"{display} {app_name}".lower()
    name_matches = any(name in combined for name in _EPIC_RDR2_APP_NAMES) or (
        _EPIC_RDR2_APP_NAME.lower() in raw_text.lower()
    )
    if not name_matches:
        return None
    location = data.get("InstallLocation")
    if not isinstance(location, str) or not location:
        match = re.search(r'"InstallLocation"\s*:\s*"([^"]+)"', raw_text)
        if not match:
            return None
        location = match.group(1).replace("\\\\", "\\")
    install_path = normalize_install_path(Path(location))
    if not install_path.is_dir():
        return None
    return InstallCandidate(
        path=install_path,
        source="Epic Games Store manifest",
        is_valid=is_valid_rdr2_install(install_path),
    )


def _find_in_epic() -> Iterator[InstallCandidate]:
    """Search Epic Games Store manifests for RDR2."""
    for root in _epic_manifest_dirs():
        if not root.is_dir():
            continue
        manifest_dirs = [root]
        nested = root / "EpicGamesLauncher" / "Data" / "Manifests"
        if nested.is_dir():
            manifest_dirs.append(nested)
        for manifests_dir in manifest_dirs:
            if not manifests_dir.is_dir():
                continue
            for manifest_path in manifests_dir.glob("*.item"):
                candidate = _read_epic_manifest(manifest_path)
                if candidate is not None:
                    yield candidate


def _find_in_rockstar() -> Iterator[InstallCandidate]:
    """Search Rockstar Launcher registry entries and default folders."""
    candidates: list[Path] = []
    if sys.platform == "win32":
        for folder in _windows_rockstar_folders():
            candidates.append(folder)
            candidates.append(folder.parent / "Red Dead Redemption 2")
    for default in _ROCKSTAR_DEFAULT_PATHS.get(sys.platform, []):
        candidates.append(default)
        candidates.append(default.parent / "Red Dead Redemption 2")

    # Common install location: the launcher usually lives in
    # <Program Files>/Rockstar Games/Launcher and installs games into
    # <Program Files>/Rockstar Games/<game> (covered above), but some users
    # install to a custom drive referenced by the registry.
    seen: set[str] = set()
    for raw in candidates:
        candidate = normalize_install_path(raw)
        key = _path_key(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.is_dir():
            yield InstallCandidate(
                path=candidate,
                source="Rockstar Launcher",
                is_valid=is_valid_rdr2_install(candidate),
            )


# --- Public API ---


def find_all_candidates() -> list[InstallCandidate]:
    """Return every RDR2 install candidate found, valid ones first."""
    candidates: list[InstallCandidate] = []
    for finder in (_find_in_steam, _find_in_epic, _find_in_rockstar):
        try:
            candidates.extend(finder())
        except Exception as exc:  # noqa: BLE001  -- best-effort search
            _LOG.warning("Install finder %s failed: %s", finder.__name__, exc)
    candidates.sort(key=lambda c: (not c.is_valid, str(c.path).casefold()))
    return candidates


def find_valid_installs() -> list[InstallCandidate]:
    """Return only the candidates that look like real RDR2 installs."""
    return [c for c in find_all_candidates() if c.is_valid]


def best_guess_install() -> Path | None:
    """Return the most likely RDR2 install path, or None if nothing found."""
    valid = find_valid_installs()
    if not valid:
        return None
    priority = {
        "Steam default library": 0,
        "Steam additional library": 1,
        "Epic Games Store manifest": 2,
        "Rockstar Launcher": 3,
    }
    valid.sort(key=lambda c: priority.get(c.source, 99))
    return valid[0].path


# --- Manual validation ---


def validate_user_path(path: Path) -> InstallCandidate:
    """Validate a user-provided path (from the file dialog)."""
    if is_network_path(path):
        return InstallCandidate(
            path=path,
            source="User-selected",
            is_valid=False,
            notes="Network paths are not supported; pick a local drive",
        )
    if not path.exists():
        return InstallCandidate(
            path=path,
            source="User-selected",
            is_valid=False,
            notes="Path does not exist",
        )
    normalized = normalize_install_path(path)
    if is_network_path(normalized):
        return InstallCandidate(
            path=normalized,
            source="User-selected",
            is_valid=False,
            notes="Network paths are not supported; pick a local drive",
        )
    if not normalized.is_dir():
        return InstallCandidate(
            path=normalized,
            source="User-selected",
            is_valid=False,
            notes="Path is not a directory",
        )
    is_valid = is_valid_rdr2_install(normalized)
    return InstallCandidate(
        path=normalized,
        source="User-selected",
        is_valid=is_valid,
        notes="" if is_valid else "Directory does not look like an RDR2 install",
    )


# --- Diagnostics (used by settings panel / logs) ---


def diagnostics() -> dict[str, object]:
    """Return diagnostic info useful for the 'why isn't RDR2 found?' UI."""
    return {
        "platform": sys.platform,
        "python_version": platform.python_version(),
        "steam_roots": [str(p) for p in _steam_roots()],
        "steam_defaults": [str(p) for p in _STEAM_DEFAULT_PATHS.get(sys.platform, [])],
        "epic_defaults": [str(p) for p in _EPIC_DEFAULT_PATHS.get(sys.platform, [])],
        "rockstar_defaults": [str(p) for p in _ROCKSTAR_DEFAULT_PATHS.get(sys.platform, [])],
        "home": str(Path.home()),
    }
