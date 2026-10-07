"""Entry point for the packaged RDO Lobby Manager executable.

Double-clicking the .exe should just start the GUI, so this takes no arguments
and calls ``main()`` directly rather than exposing the CLI. Bundled builds
also need their data files resolved out of the PyInstaller extraction
directory, and a writable location for the encrypted key + lobby store that
is not inside that directory.

Two audiences, same entry point:

* ``python -m rdo_lobby_manager``            -- dev workflow (skips this file)
* ``RdoLobbyManager.exe [--detect-install]`` -- packaged build (this file)

The installer calls ``RdoLobbyManager.exe --detect-install`` from inside the
Inno Setup wizard so the existing ``domain/install_detect`` module can find
the RDR2 path on the user's machine. A bare run starts the GUI.
"""

from __future__ import annotations

import os
import sys
import tempfile
from contextlib import suppress
from pathlib import Path


def _bundle_dir() -> Path | None:
    """The PyInstaller extraction directory, when running from a build."""
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass is not None else None


def _resolve_output(out_path: Path | None) -> tuple[Path, bool]:
    """Return ``(output_file, created_temp)`` for the report destination."""
    if out_path is not None:
        return out_path, False
    temp_fd, temp_path = tempfile.mkstemp(prefix="rdo-lobby-manager-", suffix=".txt")
    os.close(temp_fd)
    return Path(temp_path), True


def _write_report(output_file: Path, lines: list[str]) -> None:
    output_file.write_text("\n".join(lines), encoding="utf-8")


def _report_write_failure(output_file: Path, created_temp: bool, exc: Exception) -> int:
    """Best-effort cleanup + stdout fallback when the report cannot be written."""
    if created_temp:
        with suppress(OSError):
            output_file.unlink()
    with suppress(Exception):
        if sys.stdout is not None:
            sys.stdout.write(f"ERROR writing to output file: {exc}\n")
            sys.stdout.flush()
    return 1


def _selftest(bundle: Path | None, out_path: Path | None = None) -> int | tuple[int, str]:
    """Report what actually made it into the bundle.

    A packaged build that cannot find its required modules still starts and
    shows a confusing import error. This prints the evidence up front so the
    failure is intelligible. Used by the installer's smoke-test path.

    If out_path is provided, writes the report to that file instead of stdout.
    If out_path is None, writes to a temporary file and returns the path.
    """
    output_file, created_temp = _resolve_output(out_path)

    try:
        lines = [f"frozen: {bundle is not None}", f"_MEIPASS: {bundle}"]
        if bundle is not None:
            # CustomTkinter ships themes + fonts as data files; if they did not
            # make it into the bundle the GUI renders as broken Tk.
            ctk_assets = bundle / "customtkinter" / "assets"
            lines.append(f"  customtkinter/assets: {'present' if ctk_assets.is_dir() else 'MISSING'}")

        # Try the import the way the real GUI does it. Lazy on purpose: the
        # selftest must catch and report an import failure, not crash on it.
        try:
            from rdo_lobby_manager.app import AppController  # noqa: F401, PLC0415
            from rdo_lobby_manager.ui.main_window import MainWindow  # noqa: F401, PLC0415

            lines.append("rdo_lobby_manager imports: ok")
            result = 0
        except Exception as exc:  # noqa: BLE001 -- selftest must report everything
            lines.append(f"rdo_lobby_manager imports: FAILED ({type(exc).__name__}: {exc})")
            result = 1

        _write_report(output_file, lines)
        if created_temp:
            return result, str(output_file)
        return result
    except Exception as exc:  # noqa: BLE001 -- last-resort reporting
        return _report_write_failure(output_file, created_temp, exc)


def _detect_install(out_path: Path | None = None) -> int | tuple[int, str]:
    """Print the best RDR2 install guess and exit.

    Called by the Inno Setup wizard so the existing Python module does the
    disk walk (Steam libraryfolders.vdf, Rockstar launcher, Epic) instead of
    re-implementing the search in Pascal.

    Output contract (consumed by the Inno Setup custom page):

        line 1  : best-guess install path, or empty string if none
        line 2+ : all candidates, one per line, as ``path\\tsource``

    If out_path is provided, writes the report to that file instead of stdout.
    If out_path is None, writes to a temporary file and returns the path.
    """
    output_file, created_temp = _resolve_output(out_path)

    try:
        # Lazy on purpose: keep the GUI/domain import out of module load.
        from rdo_lobby_manager.domain.install_detect import (  # noqa: PLC0415
            best_guess_install,
            find_all_candidates,
        )

        best = best_guess_install()
        lines = [str(best) if best is not None else ""]
        for c in find_all_candidates():
            # Tab-separated so the Inno Setup side can split on it without
            # needing to re-parse the human-readable marker.
            lines.append(f"{c.path}\t{c.source}")

        _write_report(output_file, lines)
        if created_temp:
            return 0, str(output_file)
        return 0
    except Exception as exc:  # noqa: BLE001 -- last-resort reporting
        return _report_write_failure(output_file, created_temp, exc)


def _parse_out_path() -> Path | None:
    """Return the path after ``--out`` on the command line, if present."""
    if "--out" in sys.argv:
        try:
            idx = sys.argv.index("--out")
            if idx + 1 < len(sys.argv):
                return Path(sys.argv[idx + 1])
        except (ValueError, IndexError):
            pass
    return None


def _run_mode(result: int | tuple[int, str]) -> int:
    """Normalise a mode result to an exit code, cleaning up any temp file."""
    if isinstance(result, tuple):
        exit_code, temp_file = result
        if temp_file:
            with suppress(OSError):
                Path(temp_file).unlink()
        return exit_code
    return result


def main() -> int:
    bundle = _bundle_dir()
    out_path = _parse_out_path()

    if "--selftest" in sys.argv:
        raise SystemExit(_run_mode(_selftest(bundle, out_path)))
    if "--detect-install" in sys.argv:
        raise SystemExit(_run_mode(_detect_install(out_path)))

    # Bare run, or unknown args -> start the GUI.
    from rdo_lobby_manager.__main__ import main as package_main  # noqa: PLC0415

    return package_main()


if __name__ == "__main__":
    sys.exit(main())
