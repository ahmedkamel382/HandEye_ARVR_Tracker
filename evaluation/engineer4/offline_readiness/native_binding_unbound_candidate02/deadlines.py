"""Provisional phase deadlines for E4_NATIVE_BINDING_CANDIDATE01_UNBOUND (N3).

Native phase deadlines are PROVISIONAL proposals until measured in an authorized native integration
session. The 50 ms native dequeue timeout is NOT a hard total shutdown deadline.
On expiry, the supervisor MUST enter RECOVERY_REQUIRED and MUST NEVER force-kill an owned or unowned
writer or restore profiles beneath a live process.
"""
from __future__ import annotations

MONITOR_INTERVAL_S = 0.75

DISPOSABLE_MOCK_DEADLINES_S = {
    "startup_and_run": 15.0,
    "grace": 0.40,
    "recovery_wait": 2.0,
}

PROVISIONAL_NATIVE_DEADLINES_S = {
    "status": "PROVISIONAL_UNVALIDATED_DO_NOT_EXECUTE",
    "approved_release_sha256": None,
    "dequeue_timeout_note": "50 ms dequeue timeout is an internal queue wait, NOT a hard total shutdown deadline",
    "startup_to_ready_s": 45.0,
    "requested_recording_duration_s": 55.0,
    "latest-only": {
        "joins_and_recorder_finalize_s": 20.0,
        "tray_teardown_s": 10.0,
        "child_exit_s": 5.0,
    },
    "process-all": {
        "joins_and_recorder_finalize_s": 45.0,
        "tray_teardown_s": 10.0,
        "child_exit_s": 5.0,
    },
    "cancel_to_begin_teardown_s": 5.0,
    "on_expiry": "RECOVERY_REQUIRED",
    "force_kill_permitted": False,
}
