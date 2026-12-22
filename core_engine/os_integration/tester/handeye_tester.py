"""HandEye Tester - entry point.

Double-click HandEyeTester.exe (built next to os_integration_capi.dll, also in the installed package), or run:
    .venv\\Scripts\\python.exe core_engine\\os_integration\\tester\\handeye_tester.py

Uses the teammates' trackers unchanged and Engineer 5's OsController through
os_integration_capi.dll. Log: %LOCALAPPDATA%\\HandEyeTracker\\tester.log
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTALLED = (HERE.parents[2] / "runtime" / "python").is_dir()      # the installed package, not the project
REASON_SHOWN = 10      # exit code: the user has been told why the tester cannot start (tester_launcher.cpp)
LOG_PATH = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "HandEyeTracker" / "tester.log"


def setup_logging() -> logging.Logger:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=str(LOG_PATH), level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    return logging.getLogger("tester")


def enable_dpi_awareness() -> None:
    # Physical pixels everywhere, so the screen map matches what SendInput uses.
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def use_own_taskbar_button() -> None:
    # Otherwise Windows shows Python's icon and groups the tester with other Python programs.
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HandEye.Tester")
    except Exception:
        pass


def mark_running() -> object:
    # The installer looks for this name and asks the user to close the tester before it replaces files.
    try:
        return ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\HandEyeTester")
    except Exception:
        return None


def show_fatal(message: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, message, "HandEye Tester", 0x10 | 0x10000 | 0x40000)   # error, foreground, topmost
    except Exception:
        print(message, file=sys.stderr)


def main() -> int:
    log = setup_logging()
    log.info("---- tester starting (python %s, %s)", sys.version.split()[0], sys.executable)
    sys.path.insert(0, str(HERE))
    mark_running()          # Windows closes it when this process ends
    enable_dpi_awareness()
    use_own_taskbar_button()
    try:
        import tkinter as tk
        import osi_capi
        from tester_app import TesterApp
        library = osi_capi.OsiLibrary()
        log.info("library %s v%d", library.path, library.version)
    except Exception as error:
        log.error("startup failed:\n%s", traceback.format_exc())
        remedy = ("Reinstall HandEye to repair it." if INSTALLED else
                  "If a package is missing, run setup.bat in the project folder. If the library is missing, "
                  "build core_engine/os_integration.")
        show_fatal(f"The tester could not start:\n\n{error}\n\nLog: {LOG_PATH}\n\n{remedy}")
        return REASON_SHOWN

    root = tk.Tk()

    def report_callback_exception(exc, value, tb):
        log.error("UI error:\n%s", "".join(traceback.format_exception(exc, value, tb)))

    root.report_callback_exception = report_callback_exception
    TesterApp(root, library, lambda text: log.info("%s", text))
    root.mainloop()
    log.info("---- tester closed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
