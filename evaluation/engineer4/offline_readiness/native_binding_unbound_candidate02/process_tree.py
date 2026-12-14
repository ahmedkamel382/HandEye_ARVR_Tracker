"""Phase-aware process conflict detection, PID+FILETIME ownership, and process-tree verification (B2, C1).

Preserves Candidate 02 fail-closed external/unreadable writer detection and adds explicit direct-child
process-tree verification:
- Direct child launch (no cmd/powershell/python wrapper for future native child).
- Exact PID + Win32 GetProcessTimes creation FILETIME binding.
- Exact expected parent PID and zero unexpected descendant processes (or allowlisted tray helper only
  when explicitly permitted in future native scope; zero unexpected grandchildren in disposable mock scope).
- Unreadable/opaque writer command lines fail closed.
"""
from __future__ import annotations

import ctypes as C
import json
import os
import re
import subprocess

from win_primitives import (
    GateFailure,
    close_handle,
    open_process,
    process_creation_filetime,
    require,
    tray_mutex_state,
    wait_single_object,
)

DIRECT_CONFLICT_NAMES = {
    "core_engine.exe",
    "handeye_tray.exe",
    "handeyetester.exe",
    "windowscamera.exe",
    "camera.exe",
    "ffmpeg.exe",
    "obs64.exe",
}
EDITOR_NAMES = {"notepad.exe", "notepad++.exe", "wordpad.exe", "winword.exe", "code.exe", "regedit.exe"}
SCRIPT_PREFIXES = ("python", "py.", "pwsh", "powershell")
SCRIPT_MARKERS = (
    "handeye_tester.py",
    "pilot_control.py",
    "step4b_hand_real_mouse",
    "physical_supervisor",
    "/camera_fps.py",
    "\\camera_fps.py",
)


def classify_conflicts(rows: list[dict], transaction_paths: tuple = (), *, self_pid: int | None = None) -> list[dict]:
    """Identify external conflicting writers and unreadable/opaque elevated writers (fail-closed)."""
    my_pid = os.getpid() if self_pid is None else self_pid
    found: list[dict] = []
    for row in rows:
        pid = int(row["ProcessId"])
        if pid == my_pid:
            continue
        name = str(row.get("Name") or "").casefold()
        raw_cmd = row.get("CommandLine")
        cmd = (raw_cmd or "").casefold()
        normalized = cmd.replace("/", "\\")

        direct = name in DIRECT_CONFLICT_NAMES
        scripted = name.startswith(SCRIPT_PREFIXES) and (
            any(m in cmd for m in SCRIPT_MARKERS) or bool(re.search(r'[/\\ ]supervisor\.py(?:["\s]|$)', cmd))
        )
        named_target = "handeyetracker" in normalized or any(
            str(p).casefold().replace("/", "\\") in normalized for p in transaction_paths
        )
        editor = name in EDITOR_NAMES
        opaque = (editor or name.startswith(SCRIPT_PREFIXES) or direct) and not cmd
        if direct or scripted or named_target or opaque:
            found.append(
                {
                    "pid": pid,
                    "parent_pid": row.get("ParentProcessId"),
                    "name": name,
                    "created": row.get("CreationDate"),
                    "opaque": opaque,
                    "reason": "opaque_unreadable_writer" if opaque else "conflicting_writer",
                }
            )
    return found


def query_live_processes() -> list[dict]:
    query = (
        "$ErrorActionPreference='Stop'; "
        "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
        "ConvertTo-Json -Compress -InputObject @(Get-CimInstance Win32_Process | "
        "Select-Object Name,ProcessId,ParentProcessId,CommandLine,CreationDate)"
    )
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
        capture_output=True,
        timeout=30,
        check=True,
    )
    rows = json.loads(proc.stdout.decode("utf-8-sig"))
    require(
        isinstance(rows, list) and any(int(r["ProcessId"]) == os.getpid() for r in rows),
        "Incomplete Win32_Process enumeration",
        code="PROCESS_ENUM_INCOMPLETE",
    )
    return rows


def preflight_snapshot(transaction_paths: tuple = (), *, injected_rows: list[dict] | None = None, injected_tray_mutex: str | None = None) -> dict:
    rows = injected_rows if injected_rows is not None else query_live_processes()
    mutex = injected_tray_mutex if injected_tray_mutex is not None else tray_mutex_state()
    return {
        "enumerated": len(rows),
        "conflicts": classify_conflicts(rows, transaction_paths),
        "tray_mutex": mutex,
        "rows_summary_count": len(rows),
    }


def require_clean_preflight(snapshot: dict) -> None:
    require(
        snapshot.get("enumerated", 0) > 0,
        "Process enumeration empty or unavailable",
        code="PREFLIGHT_ENUM_EMPTY",
    )
    require(
        snapshot.get("tray_mutex") == "absent",
        f"HandEye tray mutex not absent: {snapshot.get('tray_mutex')!r}",
        code="TRAY_MUTEX_PRESENT",
    )
    conflicts = snapshot.get("conflicts", [])
    if conflicts:
        has_opaque = any(c.get("opaque") for c in conflicts)
        code = "UNREADABLE_WRITER_DETECTED" if has_opaque else "EXTERNAL_WRITER_DETECTED"
        raise GateFailure(code, f"Preflight blocked by conflicting/unreadable writer(s): {conflicts}", {"conflicts": conflicts})


def verify_owned_process_identity(
    *,
    expected_pid: int,
    expected_creation_filetime: int,
    observed_pid: int | None = None,
    observed_creation_filetime: int | None = None,
    live_probe: bool = False,
) -> dict:
    """B2: Verify exact PID and Win32 creation FILETIME ownership."""
    require(type(expected_pid) is int and expected_pid > 0, "Invalid expected PID", code="PID_INVALID")
    require(type(expected_creation_filetime) is int and expected_creation_filetime > 0, "Invalid expected FILETIME", code="FILETIME_INVALID")

    if live_probe:
        h = open_process(0x101000, False, expected_pid)
        if not h:
            raise GateFailure("PROCESS_NOT_OPEN", f"Cannot open owned PID {expected_pid} (winerr={C.get_last_error()})")
        try:
            actual_ft = process_creation_filetime(h)
            require(
                actual_ft == expected_creation_filetime,
                f"Creation FILETIME mismatch for PID {expected_pid}: {actual_ft} != {expected_creation_filetime}",
                code="CREATION_FILETIME_MISMATCH",
            )
            still_alive = wait_single_object(h, 0) == 258  # WAIT_TIMEOUT
            return {"pid": expected_pid, "creation_filetime": actual_ft, "alive": still_alive}
        finally:
            require(bool(close_handle(h)), "Owned process handle close failed", code="HANDLE_CLOSE_FAILED")

    require(observed_pid == expected_pid, f"PID mismatch: {observed_pid} != {expected_pid}", code="PID_MISMATCH")
    require(
        observed_creation_filetime == expected_creation_filetime,
        f"Creation FILETIME mismatch: {observed_creation_filetime} != {expected_creation_filetime}",
        code="CREATION_FILETIME_MISMATCH",
    )
    return {"pid": expected_pid, "creation_filetime": expected_creation_filetime, "verified": True}


def verify_process_tree(
    rows: list[dict],
    *,
    supervisor_pid: int,
    owned_child_pid: int,
    owned_child_name: str,
    allowed_child_descendants: set[str] | None = None,
) -> dict:
    """C1: Verify direct child launch (no wrapper between supervisor and child) and no unexpected
    descendant processes spawned under the owned child.
    """
    allowed = {n.casefold() for n in (allowed_child_descendants or set())}
    by_pid = {int(r["ProcessId"]): r for r in rows}
    require(owned_child_pid in by_pid, f"Owned child PID {owned_child_pid} absent from process tree", code="TREE_CHILD_MISSING")
    child_row = by_pid[owned_child_pid]
    require(
        int(child_row.get("ParentProcessId", -1)) == supervisor_pid,
        f"C1 failure: Child PID {owned_child_pid} parent is {child_row.get('ParentProcessId')} (expected direct supervisor {supervisor_pid}; wrapper detected)",
        code="UNEXPECTED_PROCESS_TREE",
    )
    require(
        str(child_row.get("Name", "")).casefold() == owned_child_name.casefold(),
        f"C1 failure: Child image name {child_row.get('Name')!r} != {owned_child_name!r}",
        code="UNEXPECTED_PROCESS_TREE",
    )
    # Walk descendants of owned_child_pid
    descendants: list[dict] = []
    frontier = [owned_child_pid]
    seen = {owned_child_pid}
    while frontier:
        cur = frontier.pop(0)
        for r in rows:
            pid = int(r["ProcessId"])
            ppid = int(r.get("ParentProcessId", -1))
            if ppid == cur and pid not in seen:
                seen.add(pid)
                descendants.append({"pid": pid, "parent_pid": ppid, "name": str(r.get("Name", "")).casefold()})
                frontier.append(pid)
    unexpected = [d for d in descendants if d["name"] not in allowed]
    if unexpected:
        raise GateFailure(
            "UNEXPECTED_PROCESS_TREE",
            f"Unexpected descendant process(es) under owned child {owned_child_pid}: {unexpected}",
            {"unexpected_descendants": unexpected},
        )
    return {
        "tree_verified": True,
        "supervisor_pid": supervisor_pid,
        "owned_child_pid": owned_child_pid,
        "descendants": descendants,
    }


def verify_during_record_phase(
    snapshot: dict,
    *,
    owned_pid: int,
    owned_creation_filetime: int,
    live_probe: bool = False,
) -> dict:
    """B2: Phase-aware conflict check during RECORD — exempts ONLY the single verified owned child,
    rejects opaque rows or any second external writer.
    """
    require(snapshot.get("enumerated", 0) > 0, "Empty process enumeration during RECORD", code="RECORD_ENUM_EMPTY")
    require(snapshot.get("tray_mutex") in ("absent", "present"), "Unverified tray mutex during RECORD", code="RECORD_MUTEX_UNVERIFIED")
    if live_probe:
        id_res = verify_owned_process_identity(
            expected_pid=owned_pid,
            expected_creation_filetime=owned_creation_filetime,
            live_probe=True,
        )
        require(id_res["alive"] is True, "Owned child not demonstrably alive during RECORD check", code="OWNED_CHILD_DEAD")
    conflicts = snapshot.get("conflicts", [])
    owned_rows = [c for c in conflicts if c["pid"] == owned_pid]
    require(
        len(owned_rows) <= 1 and all(not c.get("opaque") for c in owned_rows),
        "Ambiguous or opaque owned child row during RECORD",
        code="AMBIGUOUS_OWNED_ROW",
    )
    others = [c for c in conflicts if c["pid"] != owned_pid]
    if others:
        has_opaque = any(c.get("opaque") for c in others)
        code = "UNREADABLE_WRITER_DETECTED" if has_opaque else "EXTERNAL_WRITER_DETECTED"
        raise GateFailure(code, f"External or unreadable writer during RECORD: {others}", {"conflicts": others})
    return {
        "phase": "RECORD",
        "owned_pid": owned_pid,
        "owned_creation_filetime": owned_creation_filetime,
        "tray_mutex": snapshot["tray_mutex"],
        "exempted_owned_rows": len(owned_rows),
    }
