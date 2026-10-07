"""Entry point for the packaged RDO Lobby Manager executable.

Double-clicking the .exe should just start the GUI, so this takes no arguments
and calls ``main()`` directly rather than exposing the CLI. Bundled builds
also need their data files resolved out of the PyInstaller extraction
directory, and a writable location for the encrypted key + lobby store that
is not inside that directory.

Two audiences, same entry point:

* ``python -m rdo_lobby_manager``            — dev workflow (skips this file)
* ``RdoLobbyManager.exe [--detect-install]`` — packaged build (this file)

The installer calls ``RdoLobbyManager.exe --detect-install`` from inside the
Inno Setup wizard so the existing ``domain/install_detect`` module can find
the RDR2 path on the user's machine. A bare run starts the GUI.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _bundle_dir() -> Path | None:
    """The PyInstaller extraction directory, when running from a build."""
    return Path(getattr(sys, "_MEIPASS")) if hasattr(sys, "_MEIPASS") else None


def _selftest(bundle: Path | None, out_path: Path | None = None) -> int:
    """Report what actually made it into the bundle.

    A packaged build that cannot find its required modules still starts and
    shows a confusing import error. This prints the evidence up front so the
    failure is intelligible. Used by the installer's smoke-test path.
    
    If out_path is provided, writes the report to that file instead of stdout.
    If out_path is None, writes to a temporary file and returns the path.
    """
    import tempfile
    import os
    
    # Determine output destination
    if out_path is not None:
        output_file = out_path
        should_close = False
    else:
        # Create a temporary file
        temp_fd, temp_path = tempfile.mkstemp(prefix="rdo-lobby-manager-selftest-", suffix=".txt")
        os.close(temp_fd)
        output_file = Path(temp_path)
        should_close = True
    
    try:
        # Build the report content
        lines = []
        lines.append(f"frozen: {bundle is not None}")
        lines.append(f"_MEIPASS: {bundle}")
        if bundle is not None:
            # CustomTkinter ships themes + fonts as data files; if they did not
            # make it into the bundle the GUI renders as broken Tk.
            ctk_assets = bundle / "customtkinter" / "assets"
            lines.append(f"  customtkinter/assets: {'present' if ctk_assets.is_dir() else 'MISSING'}")

        # Try the import the way the real GUI does it.
        try:
            from rdo_lobby_manager.app import AppController  # noqa: F401
            from rdo_lobby_manager.ui.main_window import MainWindow  # noqa: F401
            lines.append("rdo_lobby_manager imports: ok")
            result = 0
        except Exception as exc:  # noqa: BLE001 — selftest must report everything
            lines.append(f"rdo_lobby_manager imports: FAILED ({type(exc).__name__}: {exc})")
            result = 1
        
        # Write to file
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        
        # If we created a temp file, return the path for the caller to clean up
        if should_close:
            return result, str(output_file)
        else:
            return result
    except Exception as exc:
        # If we can't write to the output file, fall back to stdout
        if should_close and output_file.exists():
            try:
                output_file.unlink()
            except:
                pass
        # Try to write to stdout as last resort
        try:
            import sys
            if sys.stdout is not None:
                sys.stdout.write(f"ERROR writing to output file: {exc}\n")
                sys.stdout.flush()
        except:
            pass
        return 1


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
    import tempfile
    import os
    
    # Determine output destination
    if out_path is not None:
        output_file = out_path
        should_close = False
    else:
        # Create a temporary file
        temp_fd, temp_path = tempfile.mkstemp(prefix="rdo-lobby-manager-detect-install-", suffix=".txt")
        os.close(temp_fd)
        output_file = Path(temp_path)
        should_close = True
    
    try:
        from rdo_lobby_manager.domain.install_detect import (
            best_guess_install,
            find_all_candidates,
        )
        best = best_guess_install()
        lines = [str(best) if best is not None else ""]
        for c in find_all_candidates():
            # Tab-separated so the Inno Setup side can split on it without
            # needing to re-parse the human-readable marker.
            lines.append(f"{c.path}\t{c.source}")
        
        # Write to file
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        
        # If we created a temp file, return the path for the caller to clean up
        if should_close:
            return 0, str(output_file)
        else:
            return 0
    except Exception as exc:
        # If we can't write to the output file, fall back to stdout
        if should_close and output_file.exists():
            try:
                output_file.unlink()
            except:
                pass
        # Try to write to stdout as last resort
        try:
            import sys
            if sys.stdout is not None:
                sys.stdout.write(f"ERROR writing to output file: {exc}\n")
                sys.stdout.flush()
        except:
            pass
        return 1


def main() -> int:
    bundle = _bundle_dir()
    if bundle is not None:
        # The app's own config.paths.user_data_dir() already handles
        # Windows %APPDATA%, macOS, and Linux XDG. Nothing to override —
        # the writable data dir is resolved at runtime, not at module
        # import time. This block is the place to add env-driven overrides
        # later if we ever need them; today the bundle directory itself
        # only needs to be on sys.path, which PyInstaller handles.
        pass

    # Parse --out parameter
    out_path = None
    if "--out" in sys.argv:
        try:
            idx = sys.argv.index("--out")
            if idx + 1 < len(sys.argv):
                out_path = Path(sys.argv[idx + 1])
        except (ValueError, IndexError):
            pass

    if "--selftest" in sys.argv:
        result = _selftest(bundle, out_path)
        if isinstance(result, tuple):
            # _selftest returned (exit_code, temp_file_path)
            exit_code, temp_file = result
            # Clean up temp file if we created one
            if temp_file and Path(temp_file).exists():
                try:
                    Path(temp_file).unlink()
                except:
                    pass
            raise SystemExit(exit_code)
        else:
            raise SystemExit(result)
    if "--detect-install" in sys.argv:
        result = _detect_install(out_path)
        if isinstance(result, tuple):
            # _detect_install returned (exit_code, temp_file_path)
            exit_code, temp_file = result
            # Clean up temp file if we created one
            if temp_file and Path(temp_file).exists():
                try:
                    Path(temp_file).unlink()
                except:
                    pass
            raise SystemExit(exit_code)
        else:
            raise SystemExit(result)

    # Bare run, or unknown args → start the GUI.
    from rdo_lobby_manager.__main__ import main as package_main
    return package_main()


if __name__ == "__main__":
    sys.exit(main())
