"""E4_NATIVE_BINDING_CANDIDATE02_UNBOUND — Integrated-safety execution-disabled unbound supervisor.

STATUS: UNBOUND — PROSPECTIVE — NOT APPROVED FOR NATIVE EXECUTION.
Upgrades over Candidate01_UNBOUND (Part 4 S1-S4):
- S1: Enforces verified pre-SWAP stop-check gate STRICTLY BEFORE SWAP (never after SWAP; never zero-hash).
- S2: Integrates live process-tree verification (`verify_process_tree`), phase-aware RECORD monitoring
      (`verify_during_record_phase` + PID/FILETIME check), and live `handeye_tray.log` safety monitoring
      directly inside `run_disposable_mock_child()`. Triggers controlled `CTRL_BREAK_EVENT` stop or
      `RECOVERY_REQUIRED` without force-killing or restoring beneath active writers.
- S3: Verifies `mock_child.py` against independently pinned `EXPECTED_MOCK_CHILD_SHA256` before spawn.
- S4: Hard-disabled native launch (`NATIVE_EXECUTION_ENABLED = False`), K1 live probing disabled,
      restoration-before-permanent-archive ordering enforced, formal scoring disabled.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from binding_gates import (
    ADMIN_WINDOW_CLOSURE_CHECKLIST,
    CAMERA_APP_CLOSURE_CHECKLIST,
    assert_native_execution_disabled,
    enforce_no_qualification_bypass,
    validate_exclusive_witness_destination_r2,
    verify_base_python_interpreter_t2,
)
from custody_transaction import DisposableTransaction, create_disposable_session
from deadlines import DISPOSABLE_MOCK_DEADLINES_S, PROVISIONAL_NATIVE_DEADLINES_S
from known_folders_design import KNOWN_FOLDER_PROBING_ENABLED
from process_tree import (
    classify_conflicts,
    query_live_processes,
    verify_during_record_phase,
    verify_process_tree,
)
from win_primitives import (
    GateFailure,
    NATIVE_EXECUTION_ENABLED,
    UNBOUND_CANDIDATE_ID,
    durable_json,
    enable_ctrl_c_handler_inheritance,
    exists,
    plain_path,
    private_directory,
    process_creation_filetime,
    qpc_now,
    require,
    sha256_file,
)

CODE = Path(__file__).resolve().parent
DESIGNATED_MOCK_CHILD = (CODE / "mock_child.py").resolve()
# S3: Independently pinned SHA-256 of designated disposable mock_child.py
EXPECTED_MOCK_CHILD_SHA256 = "cea503007c2ea6197124f4ee3e89c3162de04811b05598f4438851cdaffcb86c"
REHEARSE_LAUNCHER_CMD = str(CODE / "Rehearse_Disposable.cmd")
SCORED_RESPONSIVENESS_AUTHORIZED = False
FORMAL_QUALIFIED_SEGMENTS = 0
UNSAFE_TRAY_MARKERS = ("control enabled", "settings changed:", "calibration started", "error")


def launch_native(*_args, **_kwargs):
    assert_native_execution_disabled("launch_native")


def launch_arbitrary_executable(path: str | Path, *_args, **_kwargs):
    p = Path(path).resolve()
    if p != DESIGNATED_MOCK_CHILD:
        raise GateFailure(
            "ARBITRARY_EXECUTABLE_REFUSED",
            f"Unbound candidate refuses arbitrary executable path: {p}.",
        )
    raise GateFailure("USE_DESIGNATED_MOCK_ADAPTER", "Use run_disposable_mock_child() for disposable tests.")


def make_disposable_synthetic_stop_receipt(session_id: str) -> dict:
    """Create an unmistakably synthetic disposable test receipt (NEVER zero-hash, NEVER genuine)."""
    digest = hashlib.sha256(f"DISPOSABLE_TEST_SYNTHETIC_STOP:{session_id}".encode("utf-8")).hexdigest()
    return {
        "receipt_kind": "DISPOSABLE_TEST_SYNTHETIC_RECEIPT",
        "synthetic_test_only": True,
        "genuine_operator_sigint_proven": False,
        "session_id": session_id,
        "passed": True,
        "sigint_received_count": 1,
        "console_ignore_cleared": True,
        "elapsed_s": 0.25,
        "receipt_sha256": digest,
    }


def verify_pinned_mock_child_bytes(*, expected_sha256: str = EXPECTED_MOCK_CHILD_SHA256) -> str:
    """S3: Verify designated mock_child.py matches independently pinned SHA-256 before launch."""
    plain_path(DESIGNATED_MOCK_CHILD)
    require(exists(DESIGNATED_MOCK_CHILD), f"Designated mock child missing: {DESIGNATED_MOCK_CHILD}", code="MOCK_CHILD_MISSING")
    actual = sha256_file(DESIGNATED_MOCK_CHILD)
    require(
        actual.lower() == expected_sha256.lower(),
        f"S3 failure: Designated mock_child.py SHA-256 mismatch (actual={actual}, pinned={expected_sha256})",
        code="MOCK_CHILD_HASH_MISMATCH",
    )
    return actual


def run_disposable_mock_child(
    tx: DisposableTransaction,
    *,
    mode: str = "normal",
    cancel_event: threading.Event | None = None,
    deadlines_s: dict | None = None,
    ready_hook=None,
    witness_path: Path | None = None,
    enable_live_process_monitor: bool = True,
    process_rows_provider=None,
    monitor_interval_s: float = 0.20,
    expected_mock_sha256: str = EXPECTED_MOCK_CHILD_SHA256,
) -> dict:
    """Test-only adapter that launches ONLY the pinned designated mock_child.py with integrated S1/S2/S3 monitoring."""
    require(tx.held, "Exclusive transaction lease required", code="LEASE_REQUIRED")
    # S1: Require pre-SWAP stop check + SWAP + RECORD already verified BEFORE launch!
    require(
        tx.stop_check_verified_receipt is not None and tx.swapped and tx.record_confirmed,
        "S1 failure: Pre-SWAP stop check, SWAP, and RECORD must all be verified before mock launch",
        code="S1_TRANSACTION_ORDER_VIOLATION",
    )
    require(mode in ("normal", "break", "timeout", "unsafe", "unexpected-grandchild"), f"Invalid mock mode: {mode}", code="BAD_MOCK_MODE")
    t2_info = verify_base_python_interpreter_t2()
    # S3: Independently verify pinned mock bytes before launch
    mock_sha = verify_pinned_mock_child_bytes(expected_sha256=expected_mock_sha256)

    attempt_dir = tx.tx / "attempt"
    if not exists(attempt_dir):
        private_directory(attempt_dir)
    if witness_path is not None:
        validate_exclusive_witness_destination_r2(witness_path, attempt_dir)

    local_live = tx.paths("Local")["live"]
    require(exists(local_live), "Work tree not swapped into Local/HandEyeTracker", code="NOT_SWAPPED")

    argv = [t2_info["base_python"], "-I", "-B", str(DESIGNATED_MOCK_CHILD), str(local_live), mode]
    launch_qpc = qpc_now()
    durable_json(
        attempt_dir / "launch-intent.json",
        {
            "candidate_id": UNBOUND_CANDIDATE_ID,
            "attempt": tx.root.name,
            "native_execution_enabled": NATIVE_EXECUTION_ENABLED,
            "is_disposable_mock": True,
            "argv": argv,
            "mock_child_sha256": mock_sha,
            "mock_child_sha256_pinned_verified": True,
            "pre_swap_stop_receipt_kind": tx.stop_check_verified_receipt["receipt_kind"],
            "qpc": launch_qpc,
        },
    )

    dl = dict(DISPOSABLE_MOCK_DEADLINES_S)
    if deadlines_s:
        dl.update(deadlines_s)
    cancel = cancel_event or threading.Event()
    ready = threading.Event()
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []

    p = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    child_ft = process_creation_filetime(int(p._handle))
    child_image_name = Path(t2_info["base_python"]).name
    durable_json(
        attempt_dir / "child.json",
        {
            "attempt": tx.root.name,
            "pid": p.pid,
            "group": p.pid,
            "parent_pid": os.getpid(),
            "creation_filetime": child_ft,
            "is_disposable_mock": True,
        },
    )

    def _pump(stream, bucket: list[str], out_path: Path, watch_ready: bool) -> None:
        with stream, out_path.open("xb") as f:
            for raw in iter(stream.readline, b""):
                f.write(raw)
                f.flush()
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                bucket.append(line)
                if watch_ready and line == "MOCK_CHILD_READY":
                    ready.set()
            os.fsync(f.fileno())

    t_out = threading.Thread(target=_pump, args=(p.stdout, stdout_lines, attempt_dir / "stdout.bin", True))
    t_err = threading.Thread(target=_pump, args=(p.stderr, stderr_lines, attempt_dir / "stderr.bin", False))
    t_out.start()
    t_err.start()

    # S2: Integrated background process-tree + phase-aware RECORD monitor thread
    monitor_stop = threading.Event()
    monitor_violations: list[dict] = []
    monitor_observations: list[dict] = []

    def _monitor_loop() -> None:
        while not monitor_stop.is_set():
            if p.poll() is not None:
                return
            try:
                rows = process_rows_provider(p.pid, child_ft) if process_rows_provider is not None else query_live_processes()
                if p.poll() is not None:
                    return
                # 1. C1 actual process-tree verification (direct parent == supervisor, 0 unexpected descendants)
                tree_res = verify_process_tree(
                    rows,
                    supervisor_pid=os.getpid(),
                    owned_child_pid=p.pid,
                    owned_child_name=child_image_name,
                    allowed_child_descendants=set(),
                )
                # 2. B2 phase-aware RECORD conflict + PID/FILETIME ownership verification
                snap = {
                    "enumerated": len(rows),
                    "conflicts": classify_conflicts(rows, (tx.root,)),
                    "tray_mutex": "absent",
                }
                rec_res = verify_during_record_phase(
                    snap,
                    owned_pid=p.pid,
                    owned_creation_filetime=child_ft,
                    live_probe=(process_rows_provider is None),
                )
                monitor_observations.append({"qpc": qpc_now(), "tree_ok": tree_res["tree_verified"], "record_ok": True, "exempted": rec_res["exempted_owned_rows"]})
            except GateFailure as exc:
                if p.poll() is None:
                    monitor_violations.append({"qpc": qpc_now(), "code": exc.code, "message": exc.detail_message})
                return
            except Exception as exc:
                if p.poll() is None:
                    monitor_violations.append({"qpc": qpc_now(), "code": "MONITOR_ERROR", "message": repr(exc)})
                return
            monitor_stop.wait(monitor_interval_s)

    watcher = None
    if enable_live_process_monitor:
        watcher = threading.Thread(target=_monitor_loop, daemon=True)
        watcher.start()

    stop_reason: str | None = None
    signalled_at: float | None = None
    timed_out_grace = False
    notified_ready = False
    tray_violations: list[str] = []
    deadline_t = time.monotonic() + float(dl["startup_and_run"])

    try:
        while p.poll() is None:
            if ready.is_set() and not notified_ready:
                notified_ready = True
                if ready_hook is not None:
                    ready_hook(p.pid, child_ft)

            # S2: Live tray-log safety observation inside child loop
            tray_log = local_live / "handeye_tray.log"
            if exists(tray_log):
                plain_path(tray_log)
                tray_txt = tray_log.read_text(encoding="utf-8", errors="replace").lower()
                for marker in UNSAFE_TRAY_MARKERS:
                    if marker in tray_txt:
                        tray_violations.append(marker)
                        if stop_reason is None:
                            stop_reason = "unsafe_tray_log"
                        break

            # S2: Check integrated process-tree / external-writer monitor violations
            if monitor_violations and stop_reason is None:
                vcode = monitor_violations[0]["code"]
                if vcode == "UNEXPECTED_PROCESS_TREE":
                    stop_reason = "unexpected_process_tree"
                elif vcode in ("EXTERNAL_WRITER_DETECTED", "UNREADABLE_WRITER_DETECTED"):
                    stop_reason = "external_writer_detected"
                else:
                    stop_reason = "monitor_violation"

            if cancel.is_set() and stop_reason is None:
                stop_reason = "operator_withdrawal"
            if time.monotonic() > deadline_t and stop_reason is None:
                stop_reason = "deadline_expired"

            if stop_reason is not None and signalled_at is None and p.poll() is None:
                require(process_creation_filetime(int(p._handle)) == child_ft, "Child FILETIME changed before signal", code="CREATION_FILETIME_MISMATCH")
                os.kill(p.pid, signal.CTRL_BREAK_EVENT)
                signalled_at = time.monotonic()
                durable_json(
                    attempt_dir / "stop.json",
                    {
                        "qpc": qpc_now(),
                        "pid": p.pid,
                        "creation_filetime": child_ft,
                        "reason": stop_reason,
                        "signal": "CTRL_BREAK_EVENT",
                    },
                )
            if signalled_at is not None and (time.monotonic() - signalled_at) > float(dl["grace"]) and not timed_out_grace:
                timed_out_grace = True
                tx.mark_recovery_required(
                    "grace_timeout_child_still_alive",
                    pid=p.pid,
                    creation_filetime=child_ft,
                    stop_reason=stop_reason,
                )
            if time.monotonic() > deadline_t + float(dl["recovery_wait"]):
                tx.mark_recovery_required("recovery_wait_exceeded_child_still_alive", pid=p.pid)
                break
            time.sleep(0.015)

        rc = p.wait(timeout=5.0)
    finally:
        monitor_stop.set()
        if watcher is not None:
            watcher.join(timeout=10.0)
        t_out.join(timeout=3.0)
        t_err.join(timeout=3.0)

    durable_json(
        attempt_dir / "monitor.json",
        {
            "observations": monitor_observations,
            "violations": monitor_violations,
            "tray_violations": tray_violations,
        },
    )

    subtype = "CTRL_BREAK" if "signal_interrupt CTRL_BREAK" in stdout_lines else None
    if timed_out_grace:
        classification = "RECOVERY_REQUIRED"
    elif stop_reason is not None:
        classification = stop_reason
    else:
        classification = "disposable_mock_complete"

    result = {
        "candidate_id": UNBOUND_CANDIDATE_ID,
        "attempt": tx.root.name,
        "classification": classification,
        "recovery_required": tx.recovery_required,
        "exit_code": rc,
        "pid": p.pid,
        "creation_filetime": child_ft,
        "signal_subtype": subtype,
        "monitor_violations": monitor_violations,
        "tray_violations": tray_violations,
        "is_disposable_mock": True,
        "native_execution_enabled": NATIVE_EXECUTION_ENABLED,
        "formal_qualified_segments": FORMAL_QUALIFIED_SEGMENTS,
        "scored_responsiveness_authorized": SCORED_RESPONSIVENESS_AUTHORIZED,
        "formal_fast_v2_verdict": "NOT_AUTHORIZED",
        "terminal_qpc": qpc_now(),
    }
    enforce_no_qualification_bypass(result)
    durable_json(attempt_dir / "terminal.json", result)
    return result


def build_status_report() -> dict:
    return {
        "candidate_id": UNBOUND_CANDIDATE_ID,
        "status": "UNBOUND_PROSPECTIVE_NOT_APPROVED_FOR_NATIVE_EXECUTION",
        "native_execution_enabled": NATIVE_EXECUTION_ENABLED,
        "known_folder_probing_enabled": KNOWN_FOLDER_PROBING_ENABLED,
        "scored_responsiveness_authorized": SCORED_RESPONSIVENESS_AUTHORIZED,
        "formal_qualified_segments": FORMAL_QUALIFIED_SEGMENTS,
        "pinned_mock_child_sha256": EXPECTED_MOCK_CHILD_SHA256,
        "rehearse_launcher_abs_path": REHEARSE_LAUNCHER_CMD,
        "provisional_native_deadlines": PROVISIONAL_NATIVE_DEADLINES_S,
        "admin_window_closure_checklist_count": len(ADMIN_WINDOW_CLOSURE_CHECKLIST),
        "camera_app_closure_checklist_count": len(CAMERA_APP_CLOSURE_CHECKLIST),
        "base_python_check": verify_base_python_interpreter_t2(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E4_NATIVE_BINDING_CANDIDATE02_UNBOUND (native execution hard-disabled)")
    parser.add_argument("action", choices=["status", "check-env", "run-native", "rehearse-mock"])
    parser.add_argument("--lab-root", type=Path, default=None)
    parser.add_argument("--exe", type=str, default=None)
    args = parser.parse_args(argv)

    if args.action == "status":
        print(json.dumps(build_status_report(), indent=2))
        return 0
    if args.action == "check-env":
        enable_ctrl_c_handler_inheritance()
        print(json.dumps({"ctrl_c_ignore_cleared": True, **verify_base_python_interpreter_t2()}, indent=2))
        return 0
    if args.action == "run-native":
        try:
            assert_native_execution_disabled(f"cli:run-native exe={args.exe}")
        except GateFailure as exc:
            print(json.dumps({"error_code": exc.code, "message": exc.detail_message, "native_execution_enabled": False}, indent=2))
            return 64
    if args.action == "rehearse-mock":
        enable_ctrl_c_handler_inheritance()
        lab = args.lab_root if args.lab_root is not None else (CODE.parent / "_disposable_cli_rehearsal")
        session = create_disposable_session(lab, seed_roaming_files={"os_integration.ini": b"[seed]\norig=1\n"})
        tx = DisposableTransaction(session, lab)
        with tx.lease():
            tx.prepare()
            clean_preflight = {"enumerated": 1, "conflicts": [], "tray_mutex": "absent"}
            # S1: Unmistakably synthetic disposable receipt verified STRICTLY BEFORE SWAP!
            synth_receipt = make_disposable_synthetic_stop_receipt(session.name)
            tx.verify_pre_swap_stop_check(synth_receipt, allow_disposable_synthetic_receipt=True)
            tx.swap("SWAP", preflight_receipt=clean_preflight)
            tx.record_gate("RECORD", preflight_receipt=clean_preflight)
            res = run_disposable_mock_child(tx, mode="normal", enable_live_process_monitor=False)
            restore_res = tx.restore_and_verify(preflight_receipt=clean_preflight)
            print(json.dumps({"mock_result": res, "restored": restore_res["restored"], "receipt_kind": synth_receipt["receipt_kind"]}, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
