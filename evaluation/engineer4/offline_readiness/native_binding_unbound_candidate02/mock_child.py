"""Designated disposable mock child ONLY for E4_NATIVE_BINDING_CANDIDATE01_UNBOUND offline safety tests.

Zero tracker, zero camera, zero real OS input, zero genuine AppData access.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import signal
import subprocess
import sys
import time

PAUSED_BANNER = (
    "OS: OS integration (dry run, mouse untouched). "
    "Starts PAUSED (Ctrl+Alt+P or the tray menu to pause/resume)."
)


def main() -> int:
    if len(sys.argv) < 3:
        return 2
    local_live = Path(sys.argv[1])
    mode = sys.argv[2]
    if local_live.name != "HandEyeTracker" or local_live.parent.name != "Local":
        return 2
    if mode not in ("normal", "break", "timeout", "unsafe", "unexpected-grandchild"):
        return 2

    received_break = False

    def _on_break(signum, _frame):
        nonlocal received_break
        received_break = signum == signal.SIGBREAK

    signal.signal(signal.SIGBREAK, _on_break)

    q = C.c_longlong()
    freq = C.c_longlong()
    C.windll.kernel32.QueryPerformanceFrequency(C.byref(freq))
    C.windll.kernel32.QueryPerformanceCounter(C.byref(q))

    ini = local_live.parents[1] / "Roaming" / "HandEyeTracker" / "os_integration.ini"
    with ini.open("x", encoding="utf-8") as f:
        f.write("[disposable_mock]\ndefaults=1\n")

    print(PAUSED_BANNER, flush=True)
    print(f"[timing-anchor] seq=0 kind=start qpc={q.value} freq={freq.value} rel_s=0.0000000 cap=0 sub=0", flush=True)

    grandchild = None
    try:
        if mode == "unexpected-grandchild":
            grandchild = subprocess.Popen([sys.executable, "-I", "-B", "-c", "import time; time.sleep(4.0)"])

        with (local_live / "handeye_tray.log").open("x", encoding="utf-8") as log:
            log.write("ready; waiting for frames from the core engine\nfirst tracker frame received\n")
            log.flush()
            if mode == "unsafe":
                log.write("control enabled (disposable mock)\n")
                log.flush()
            print("MOCK_CHILD_READY", flush=True)
            durations = {"normal": 0.35, "break": 5.0, "timeout": 1.6, "unsafe": 3.0, "unexpected-grandchild": 3.0}
            until = time.monotonic() + durations[mode]
            while time.monotonic() < until:
                if received_break and mode != "timeout":
                    break
                time.sleep(0.015)
            if received_break:
                print("signal_interrupt CTRL_BREAK", flush=True)
            log.write("HandEye tray stopped\n")
            log.flush()
    finally:
        if grandchild is not None and grandchild.poll() is None:
            grandchild.terminate()
            grandchild.wait(timeout=3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
