"""Corrected external lifecycle chronology validator for E4 Prospective Addendum v1.1-A1-E4-Candidate04.

STATUS: PROPOSED — NOT YET ADOPTED.
  - Engineer 1 (Karim Hossam — Core Engine Owner) approval: PENDING.
  - Engineer 4 (Basselad — DSP Verification & Physical Evaluation) final acceptance: PENDING.
  - Project-owner disposition: PENDING.

Targeted J1-J3 hardening over Candidate02 (preserving all I1-I4, V1-V5, mixed-owner Schedule F,
limited-probe separation, strict JSON parsing, and zero runtime `assert`s):
  - J1: Mandatory `config` and `camera` metadata validation across ALL branches per Rev 5
    `timing_witness.hpp:1580-1622` and `main.cpp:955-1047`; distinguishes live camera vs
    file-backed/synthetic vs unnegotiated metadata; returns distinct `metadata_valid` and
    `campaign_attestation_status` fields.
  - J2: Source-verified recorder consistency per `dsp_trace_recorder.hpp:97-120` & `main.cpp:1545-1575`:
    `recorder_attempted == recorder_stored + recorder_overflow`, `recorder_stored <= 4096`,
    `recorder_overflow > 0 => recorder_stored == 4096`, `recorder_complete is True => submitted > 0 and
    recorder_attempted == recorder_stored == submitted and recorder_overflow == 0`, and exit-code 4 <->
    `recorder_complete is False` consistency on active non-fault reasons.
  - J3: Preserves zero Boolean RC4 corroboration parameter; low-level validator returns
    `rc4_corroboration_outcome="external_corroboration_not_established"`, `witness_valid=False` on
    empty pre-ready `init_failed/rc=4`.
"""
from __future__ import annotations

from fractions import Fraction
import json
import math
from typing import Any, Dict, List, Optional, Tuple

CANDIDATE_ID = "v1.1-A1-E4-Candidate04"
ADOPTION_STATUS = "PROPOSED — NOT YET ADOPTED"

VERSION = "core_engine_timing_witness_v1"
CLOCK_SOURCE = "win32_qpc"
RECORDER_CAPACITY = 4096

SUBTYPES = (
    "SIGINT",
    "SIGTERM",
    "CTRL_C",
    "CTRL_BREAK",
    "CTRL_CLOSE",
    "CTRL_LOGOFF",
    "CTRL_SHUTDOWN",
)

FRAME_POLICIES = ("latest-only", "process-all")
OS_MODES = ("log", "win32")
FILTER_MODES = ("dsp", "auto", "builtin", "none")
REQUESTED_BACKENDS = ("auto", "dshow", "msmf")
FILE_BACKED_NEGOTIATED = ("cv_mjpeg", "ffmpeg")

EXIT = {
    "duration_elapsed": (0, 4),
    "init_failed": (1, 2),
    "interrupted_before_ready": (130,),
    "signal_interrupt": (0, 4),
    "hotkey_f9": (0, 4),
    "tray_exit": (0, 4),
    "preview_quit": (0, 4),
    "source_lost": (3,),
    "frame_format_changed": (0,),
    "ai_done": (0, 4),
}

# Active reasons whose exit code maps recording_incomplete -> 4 and !recording_incomplete -> 0
# (core_engine/include/timing_witness.hpp resolveActiveExitCode).
EXIT_4_REQUIRES_INCOMPLETE_REASONS = (
    "duration_elapsed",
    "signal_interrupt",
    "hotkey_f9",
    "tray_exit",
    "preview_quit",
    "ai_done",
)

REASON_RANK = {
    "init_failed": 0,
    "interrupted_before_ready": 1,
    "signal_interrupt": 2,
    "hotkey_f9": 3,
    "tray_exit": 4,
    "preview_quit": 5,
    "source_lost": 6,
    "frame_format_changed": 7,
    "ai_done": 8,
    "duration_elapsed": 9,
}

PRE_READY_REASONS = ("init_failed", "interrupted_before_ready")
NON_GRUN_LOWERING_ACTIVE_FAULTS = ("source_lost", "frame_format_changed", "ai_done", "tray_exit")
MAIN_OR_INLOOP_NON_DURATION = (
    "source_lost",
    "frame_format_changed",
    "hotkey_f9",
    "tray_exit",
    "preview_quit",
    "ai_done",
)

CORE_COUNTERS = ("captured", "processed", "evicted", "skipped", "stale", "py_errors", "submitted")
RECORDER_COUNTERS = ("recorder_stored", "recorder_attempted", "recorder_overflow")

WIRE_REL_TOL = Fraction(1, 20_000_000)
ANCHOR_RESIDUAL_TOL = Fraction(1, 20_000)


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def require_int(x: Any, name: str) -> int:
    require(type(x) is int and 0 <= x < (1 << 63), f"invalid non-negative int for {name}")
    return x


def require_pos_int(x: Any, name: str) -> int:
    v = require_int(x, name)
    require(v > 0, f"expected positive int for {name}")
    return v


def require_bool(x: Any, name: str) -> bool:
    require(type(x) is bool, f"expected bool for {name}")
    return x


def require_finite_number(x: Any, name: str) -> Fraction:
    require(type(x) in (int, float) and math.isfinite(x), f"expected finite number for {name}")
    return Fraction(str(x))


def require_nonneg_number(x: Any, name: str) -> Fraction:
    val = require_finite_number(x, name)
    require(val >= 0, f"expected non-negative number for {name}")
    return val


def require_dict(x: Any, name: str) -> Dict[str, Any]:
    require(isinstance(x, dict), f"expected dict for {name}")
    return x


def require_rel_agree(seconds: Any, ticks: int, freq: int, name: str) -> Fraction:
    val = require_finite_number(seconds, name)
    expected = Fraction(ticks, freq)
    require(
        abs(val - expected) <= WIRE_REL_TOL,
        f"{name} disagrees with QPC ticks: got {float(val)}, expected {float(expected)}",
    )
    return val


def _reject_non_finite_constant(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant prohibited: {token}")


def _reject_duplicate_keys(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    obj: Dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate JSON object key prohibited: {k}")
        obj[k] = v
    return obj


def loads_strict_json(raw_text: str) -> Any:
    """Parse JSON strictly, rejecting NaN/Infinity constants and duplicate object keys."""
    require(isinstance(raw_text, str), "expected JSON string")
    return json.loads(
        raw_text,
        parse_constant=_reject_non_finite_constant,
        object_pairs_hook=_reject_duplicate_keys,
    )


def _validate_config_and_camera_metadata(w: Dict[str, Any], *, is_duration: bool) -> Dict[str, Any]:
    """Validate mandatory `config` and `camera` sections per timing_witness.hpp:1580-1622 (resolves J1)."""
    cfg = require_dict(w.get("config"), "config")
    for k in ("requested_seconds", "frame_policy", "os_mode", "filter_mode", "hand_enabled", "gaze_enabled"):
        require(k in cfg, f"missing mandatory config.{k} (J1)")

    req_s = require_int(cfg["requested_seconds"], "config.requested_seconds")
    if is_duration:
        require(req_s > 0, "duration_elapsed requires config.requested_seconds > 0 (J1)")
    fp = cfg["frame_policy"]
    require(isinstance(fp, str) and fp in FRAME_POLICIES, f"invalid config.frame_policy={fp!r} (J1)")
    os_m = cfg["os_mode"]
    require(isinstance(os_m, str) and os_m in OS_MODES, f"invalid config.os_mode={os_m!r} (J1)")
    filt = cfg["filter_mode"]
    require(isinstance(filt, str) and filt in FILTER_MODES, f"invalid config.filter_mode={filt!r} (J1)")
    hand_en = require_bool(cfg["hand_enabled"], "config.hand_enabled")
    gaze_en = require_bool(cfg["gaze_enabled"], "config.gaze_enabled")

    cam = require_dict(w.get("camera"), "camera")
    for k in (
        "index", "requested_backend", "negotiated_backend", "fourcc",
        "width", "height", "requested_fps", "reported_fps", "effective_fps", "advisory_startup",
    ):
        require(k in cam, f"missing mandatory camera.{k} (J1)")

    idx = cam["index"]
    if idx is not None:
        require_int(idx, "camera.index")
    req_be = cam["requested_backend"]
    if req_be is not None:
        require(isinstance(req_be, str) and req_be in REQUESTED_BACKENDS, f"invalid camera.requested_backend={req_be!r} (J1)")
    neg_be = cam["negotiated_backend"]
    if neg_be is not None:
        require(isinstance(neg_be, str) and bool(neg_be.strip()), "camera.negotiated_backend must be non-empty string or null (J1)")
    fourcc = cam["fourcc"]
    if fourcc is not None:
        require(isinstance(fourcc, str) and bool(fourcc.strip()), "camera.fourcc must be non-empty string or null (J1)")
    width = cam["width"]
    height = cam["height"]
    require((width is None) == (height is None), "camera.width and camera.height must both be null or both be positive ints (J1)")
    if width is not None:
        require_pos_int(width, "camera.width")
        require_pos_int(height, "camera.height")

    _ = require_nonneg_number(cam["requested_fps"], "camera.requested_fps")
    if cam["reported_fps"] is not None:
        _ = require_nonneg_number(cam["reported_fps"], "camera.reported_fps")
    if cam["effective_fps"] is not None:
        _ = require_nonneg_number(cam["effective_fps"], "camera.effective_fps")

    adv = require_dict(cam["advisory_startup"], "camera.advisory_startup")
    for k in ("luma_mean", "noise_sigma", "auto_exposure"):
        require(k in adv, f"missing mandatory camera.advisory_startup.{k} (J1)")
        if adv[k] is not None:
            _ = require_finite_number(adv[k], f"camera.advisory_startup.{k}")

    # Distinguish source mode without treating file-backed video as a live camera measurement.
    if neg_be is None:
        source_mode = "unnegotiated_or_probe"
    elif idx is None or neg_be.lower() in FILE_BACKED_NEGOTIATED:
        source_mode = "file_backed_or_synthetic"
    else:
        source_mode = "live_camera_reported"

    return {
        "requested_seconds": req_s,
        "frame_policy": fp,
        "os_mode": os_m,
        "filter_mode": filt,
        "hand_enabled": hand_en,
        "gaze_enabled": gaze_en,
        "source_mode": source_mode,
        "negotiated_backend": neg_be,
        "width": width,
        "height": height,
    }


def _validate_counts_pre_ready(
    counts: Dict[str, Any], *, require_recorder_complete_false: bool = False
) -> Dict[str, Any]:
    parsed: Dict[str, Any] = {}
    for k in CORE_COUNTERS:
        require(k in counts, f"missing mandatory counts.{k}")
        v = require_int(counts[k], f"counts.{k}")
        require(v == 0, f"pre-ready abort must have counts.{k} == 0")
        parsed[k] = v

    require("recorder_complete" in counts, "missing mandatory counts.recorder_complete")
    rc_flag = counts["recorder_complete"]
    if require_recorder_complete_false:
        require(rc_flag is False, "pre-ready init_failed/rc=4 must have counts.recorder_complete == False")
    else:
        require(rc_flag is False or rc_flag is None, "pre-ready abort must have counts.recorder_complete False or None")
    parsed["recorder_complete"] = rc_flag

    for k in RECORDER_COUNTERS:
        require(k in counts, f"missing mandatory counts.{k}")
        v = counts[k]
        if rc_flag is None:
            require(v is None or (type(v) is int and v == 0), f"pre-ready abort must have counts.{k} null or 0")
        else:
            iv = require_int(v, f"counts.{k}")
            require(iv == 0, f"pre-ready abort must have counts.{k} == 0")
        parsed[k] = v
    return parsed


def _validate_counts_active(
    counts: Dict[str, Any],
    end_anchor: Dict[str, Any],
    *,
    reason: str,
    process_exit_code: int,
) -> Dict[str, Any]:
    """Validate active pipeline & recorder counters per dsp_trace_recorder.hpp:97-120 & main.cpp:1545-1575 (resolves J2)."""
    parsed: Dict[str, Any] = {}
    for k in CORE_COUNTERS:
        require(k in counts, f"missing mandatory counts.{k}")
        parsed[k] = require_int(counts[k], f"counts.{k}")

    require(
        parsed["captured"] == parsed["processed"] + parsed["stale"] + parsed["skipped"] + parsed["evicted"],
        "pipeline counter conservation violated: captured != processed + stale + skipped + evicted",
    )
    require(parsed["submitted"] <= parsed["processed"], "counts.submitted exceeds counts.processed")
    require(parsed["py_errors"] <= parsed["processed"], "counts.py_errors exceeds counts.processed")
    require(
        (end_anchor["captured"], end_anchor["submitted"]) == (parsed["captured"], parsed["submitted"]),
        "END anchor counters disagree with counts.(captured, submitted)",
    )

    require("recorder_complete" in counts, "missing mandatory counts.recorder_complete")
    rc_flag = counts["recorder_complete"]
    require(rc_flag is None or type(rc_flag) is bool, "counts.recorder_complete must be bool or null")
    parsed["recorder_complete"] = rc_flag

    if rc_flag is None:
        for k in RECORDER_COUNTERS:
            require(k in counts and counts[k] is None, f"recorder disabled (recorder_complete=null) requires counts.{k}=null")
            parsed[k] = None
        if reason in EXIT_4_REQUIRES_INCOMPLETE_REASONS:
            require(
                process_exit_code != 4,
                f"contradictory {reason}: process_exit_code=4 impossible when recorder is disabled (recorder_complete=null) (J2)",
            )
    else:
        for k in RECORDER_COUNTERS:
            require(k in counts, f"missing mandatory counts.{k}")
            parsed[k] = require_int(counts[k], f"counts.{k}")

        stored = parsed["recorder_stored"]
        attempted = parsed["recorder_attempted"]
        overflow = parsed["recorder_overflow"]

        # Exact Recorder::append() conservation law (dsp_trace_recorder.hpp:97-109) — resolves J2 #1.
        require(
            attempted == stored + overflow,
            f"recorder counter conservation violated: attempted({attempted}) != stored({stored}) + overflow({overflow}) (J2)",
        )
        require(
            stored <= RECORDER_CAPACITY,
            f"recorder_stored({stored}) exceeds kCapacity({RECORDER_CAPACITY}) (J2)",
        )
        if overflow > 0:
            require(
                stored == RECORDER_CAPACITY,
                f"recorder_overflow({overflow}) > 0 requires recorder_stored == kCapacity({RECORDER_CAPACITY}) (J2)",
            )
        require(
            attempted <= parsed["submitted"],
            f"recorder_attempted({attempted}) exceeds counts.submitted({parsed['submitted']}) (J2)",
        )

        # Exact Recorder::complete(submitted) invariant (dsp_trace_recorder.hpp:117-120) — resolves J2 #2.
        if rc_flag is True:
            require(
                parsed["submitted"] > 0
                and attempted == parsed["submitted"]
                and stored == parsed["submitted"]
                and overflow == 0,
                "recorder_complete=True contradicts counts: requires submitted > 0 and "
                "recorder_attempted == recorder_stored == submitted and recorder_overflow == 0 (J2)",
            )

        # Exact resolveActiveExitCode() invariant (main.cpp:1545-1556) — resolves J2 #3.
        if reason in EXIT_4_REQUIRES_INCOMPLETE_REASONS:
            if process_exit_code == 4:
                require(
                    rc_flag is False,
                    f"contradictory {reason}: process_exit_code=4 requires recorder_complete=False (J2)",
                )
            elif process_exit_code == 0:
                require(
                    rc_flag is True,
                    f"contradictory {reason}: process_exit_code=0 contradicts recorder_complete=False (J2)",
                )

    return parsed


def _validate_observed_signals(
    life: Dict[str, Any],
    *,
    is_pre_ready: bool,
    p_t0: Optional[int] = None,
    start_anchor: Optional[int] = None,
    t_stop: Optional[int] = None,
    g_false: Optional[int] = None,
    cap_join: Optional[int] = None,
    ai_join: Optional[int] = None,
    os_stop: Optional[int] = None,
    end_anchor: Optional[int] = None,
) -> Tuple[str, int, Dict[str, int], Optional[str], List[str]]:
    reason = life.get("shutdown_reason")
    require(isinstance(reason, str) and reason in EXIT, "unknown shutdown_reason")
    rc = require_int(life.get("process_exit_code"), "lifecycle.process_exit_code")

    if is_pre_ready:
        allowed_rc = (1, 2, 4) if reason == "init_failed" else EXIT[reason]
    else:
        allowed_rc = EXIT[reason]
    require(rc in allowed_rc, f"incompatible process_exit_code={rc} for shutdown_reason={reason}")

    observed = life.get("observed_stop_signals")
    require(isinstance(observed, list), "observed_stop_signals must be a list")

    last_tick = -1
    seen_reasons: Dict[str, int] = {}
    primary_ticks: List[int] = []
    limitations: List[str] = []

    for idx, ev in enumerate(observed):
        ev_d = require_dict(ev, f"observed_stop_signals[{idx}]")
        code = ev_d.get("reason")
        tick = require_int(ev_d.get("qpc_ticks"), f"observed_stop_signals[{idx}].qpc_ticks")
        require(isinstance(code, str) and code in EXIT, "unknown observed stop signal reason")
        require(tick >= last_tick, "observed_stop_signals must be non-decreasing by qpc_ticks")
        require(code not in seen_reasons, "duplicate reason in observed_stop_signals")
        last_tick = tick
        seen_reasons[code] = tick

        if is_pre_ready:
            require(tick > 0, "pre-ready stop signal qpc_ticks must be positive")
        else:
            require(code not in PRE_READY_REASONS, "pre-ready stop reason cannot appear on active run")
            require(
                p_t0 is not None and tick >= p_t0,
                f"observed_stop_signals[{idx}] ({code}@{tick}) precedes p_t0_qpc={p_t0} (Clause 6a / I1)",
            )
            require(
                start_anchor is not None and tick >= start_anchor,
                f"observed_stop_signals[{idx}] ({code}@{tick}) precedes START anchor={start_anchor} (Clause 6a / I1)",
            )

            if code in ("duration_elapsed", "hotkey_f9"):
                require(t_stop is not None and tick == t_stop, f"{code}@{tick} must equal timer_stop_qpc={t_stop} (Clause 6b / I2)")
            elif code in ("source_lost", "frame_format_changed"):
                require(cap_join is not None and tick <= cap_join, f"{code}@{tick} exceeds cap_join_qpc={cap_join} (Clause 6b / I2)")
            elif code in ("ai_done", "preview_quit"):
                require(ai_join is not None and tick <= ai_join, f"{code}@{tick} exceeds ai_join_qpc={ai_join} (Clause 6b / I2)")
            elif code == "tray_exit":
                require(os_stop is not None and tick <= os_stop, f"tray_exit@{tick} exceeds os_stop_qpc={os_stop} (Clause 6b / I2)")
            elif code == "signal_interrupt":
                if end_anchor is not None and tick >= end_anchor:
                    require(code != reason, f"primary signal_interrupt@{tick} cannot occur at or after END anchor={end_anchor}")
                    limitations.append("post_end_signal_seal_cutoff_not_in_wire_schema")

        if code == reason:
            primary_ticks.append(tick)
        elif reason == "duration_elapsed":
            require(g_false is not None and tick > g_false, "prior, concurrent or ambiguous competing stop")

    require(len(primary_ticks) == 1, "missing or repeated primary stop in observed_stop_signals")
    primary_tick = primary_ticks[0]

    if not is_pre_ready and reason != "duration_elapsed":
        primary_rank = REASON_RANK[reason]
        for other_code, other_tick in seen_reasons.items():
            if other_code in (reason, "duration_elapsed"):
                continue
            if other_tick < primary_tick:
                raise ValueError(
                    f"earlier competing non-timer stop {other_code}@{other_tick} contradicts primary {reason}@{primary_tick} (Clause 8)"
                )
            if other_tick == primary_tick and REASON_RANK[other_code] < primary_rank:
                raise ValueError(
                    f"equal-tick lower-rank stop {other_code}@{other_tick} contradicts primary {reason}@{primary_tick} (Clause 8)"
                )

    subtype = life.get("signal_subtype")
    if reason == "signal_interrupt":
        require(isinstance(subtype, str) and subtype in SUBTYPES, "signal_interrupt requires valid signal_subtype")
    elif subtype is not None:
        require(
            isinstance(subtype, str) and subtype in SUBTYPES and "signal_interrupt" in seen_reasons,
            "signal_subtype present without witnessed signal_interrupt",
        )

    return reason, rc, seen_reasons, subtype, limitations


def _validate_capture_and_submit_active(
    bounds: Dict[str, Any],
    final_sub: Any,
    *,
    reason: str,
    p_t0: int,
    freq: int,
    start_anchor_qpc: int,
    mid_submitted: Optional[int],
    t_stop: int,
    cap_join_qpc: int,
    ai_join_qpc: int,
    drain_complete_qpc: int,
    counts: Dict[str, Any],
) -> Tuple[str, List[str]]:
    for k in ("first_capture", "final_capture", "final_enqueued_capture"):
        require(k in bounds, f"missing capture_bounds.{k}")

    captured = counts["captured"]
    skipped = counts["skipped"]
    submitted = counts["submitted"]
    enqueued_total = captured - skipped

    first = bounds["first_capture"]
    final_cap = bounds["final_capture"]
    final_enq = bounds["final_enqueued_capture"]

    def _parse_bound(obj: Any, name: str) -> Tuple[int, int, Fraction]:
        d = require_dict(obj, name)
        fid = require_int(d.get("frame_id"), f"{name}.frame_id")
        qpc = require_int(d.get("qpc_ticks"), f"{name}.qpc_ticks")
        cap_s = require_rel_agree(d.get("capture_s"), qpc - p_t0, freq, f"{name}.capture_s")
        return fid, qpc, cap_s

    missing_evidence: List[str] = []
    has_bounds = False
    f_cap_s: Optional[Fraction] = None
    e_id: Optional[int] = None
    e_cap_s: Optional[Fraction] = None

    if captured == 0:
        require(first is None and final_cap is None and final_enq is None, "capture_bounds must be null when counts.captured == 0")
    elif first is None:
        require(final_cap is None and final_enq is None, "capture bounds present without first_capture")
        require(reason != "duration_elapsed", "duration_elapsed with captured > 0 requires non-null capture_bounds")
        require(final_sub is None, "contradictory witness: final_result_submit populated while capture_bounds are null (Clause 9 / I3)")
        missing_evidence.append("capture_bounds")
    else:
        has_bounds = True
        f_id, f_qpc, f_cap_s = _parse_bound(first, "capture_bounds.first_capture")
        require(final_cap is not None, "first_capture set without final_capture")
        c_id, c_qpc, _ = _parse_bound(final_cap, "capture_bounds.final_capture")
        require(f_id == 0, "first_capture.frame_id must equal 0")
        require(c_id == captured - 1, f"final_capture.frame_id={c_id} must equal captured-1={captured - 1}")
        require(start_anchor_qpc <= f_qpc <= c_qpc <= cap_join_qpc, "capture_bounds qpc_ticks violate start <= first <= final <= cap_join")

        if enqueued_total == 0:
            require(final_enq is None, "final_enqueued_capture must be null when captured - skipped == 0")
        else:
            require(final_enq is not None, "final_enqueued_capture must be non-null when captured - skipped > 0")
            e_id, e_qpc, e_cap_s = _parse_bound(final_enq, "capture_bounds.final_enqueued_capture")
            require(e_id == enqueued_total - 1, f"final_enqueued_capture.frame_id={e_id} must equal captured-skipped-1={enqueued_total - 1}")
            require(f_qpc <= e_qpc <= c_qpc, "final_enqueued_capture qpc_ticks out of [first, final]")
            if skipped == 0:
                require(final_cap == final_enq, "final_capture and final_enqueued_capture must match when skipped == 0")

    if submitted == 0:
        require(final_sub is None, "final_result_submit must be null when counts.submitted == 0")
    elif final_sub is None:
        require(reason != "duration_elapsed", "duration_elapsed with submitted > 0 requires non-null final_result_submit")
        missing_evidence.append("final_result_submit")
    else:
        require(has_bounds and e_id is not None and f_cap_s is not None and e_cap_s is not None,
                "final_result_submit requires non-null capture_bounds and final_enqueued_capture (Clause 9 / I3)")
        fs_d = require_dict(final_sub, "submission_and_drain.final_result_submit")
        s_fid = require_int(fs_d.get("frame_id"), "final_result_submit.frame_id")
        s_cap_s = require_finite_number(fs_d.get("frame_capture_s"), "final_result_submit.frame_capture_s")
        s_qpc = require_int(fs_d.get("submit_qpc_ticks"), "final_result_submit.submit_qpc_ticks")
        _ = require_rel_agree(fs_d.get("submit_rel_s"), s_qpc - p_t0, freq, "final_result_submit.submit_rel_s")
        drained = require_int(fs_d.get("drained_after_timer_count"), "final_result_submit.drained_after_timer_count")

        require(s_fid <= e_id, f"final_result_submit.frame_id={s_fid} exceeds enqueued range [0, {e_id}] (Clause 9 / I3)")
        require(start_anchor_qpc <= s_qpc <= drain_complete_qpc, "final_result_submit.submit_qpc_ticks out of [start, drain_complete]")
        require(f_cap_s <= s_cap_s <= e_cap_s, "final_result_submit.frame_capture_s outside capture bounds (Clause 9 / I3)")
        if s_fid == e_id:
            require(s_cap_s == e_cap_s, "final_result_submit.frame_capture_s must equal final_enqueued_capture.capture_s when frame_id matches")
        require(s_cap_s <= Fraction(s_qpc - p_t0, freq) + WIRE_REL_TOL, "frame_capture_s cannot occur after submit_qpc_ticks (Clause 9 / I3)")
        require(drained <= submitted, f"drained_after_timer_count={drained} exceeds counts.submitted={submitted} (Clause 9 / I3)")
        if mid_submitted is not None:
            require(drained <= submitted - mid_submitted, "drained_after_timer_count exceeds post-MID submissions")
        require(
            (drained > 0 and ai_join_qpc <= s_qpc) or (drained == 0 and s_qpc <= t_stop),
            "drained_after_timer_count contradicts submission timestamp vs timer_stop/ai_join",
        )

    completeness = "limited_chronology_probe" if missing_evidence else "complete_native_witness"
    return completeness, missing_evidence


def validate_witness_candidate04(witness: Dict[str, Any]) -> Dict[str, Any]:
    """Validate a timing-witness JSON dict against E4 Prospective Addendum v1.1-A1-E4-Candidate04.

    Enforces J1 (mandatory config/camera metadata), J2 (source-grounded recorder consistency),
    J3/I4 (zero Boolean RC4 bypass), I1-I3, and V1-V5.
    """
    w = require_dict(witness, "witness")
    require(w.get("schema_version") == VERSION, "wrong or missing schema_version")

    clock = require_dict(w.get("clock"), "clock")
    freq = require_pos_int(clock.get("qpc_freq_hz"), "clock.qpc_freq_hz")
    require(clock.get("steady_clock_source") == CLOCK_SOURCE, "clock.steady_clock_source must be 'win32_qpc'")

    life = require_dict(w.get("lifecycle"), "lifecycle")
    is_duration = life.get("shutdown_reason") == "duration_elapsed"

    # J1: Mandatory config & camera metadata validation on EVERY witness (all branches).
    meta = _validate_config_and_camera_metadata(w, is_duration=is_duration)

    anchors = w.get("anchors")
    require(isinstance(anchors, list), "anchors must be a list")

    sub_drain = require_dict(w.get("submission_and_drain"), "submission_and_drain")
    require("queue_drain" in sub_drain and "final_result_submit" in sub_drain, "missing submission_and_drain keys")
    qd = sub_drain["queue_drain"]
    final_sub = sub_drain["final_result_submit"]

    cap_bounds = require_dict(w.get("capture_bounds"), "capture_bounds")
    counts = require_dict(w.get("counts"), "counts")

    # ------------------------------------------------------------------
    # Branch C — Pre-ready abort (init_failed / interrupted_before_ready)
    # ------------------------------------------------------------------
    if life.get("shutdown_reason") in PRE_READY_REASONS:
        reason, rc, _, subtype, _ = _validate_observed_signals(life, is_pre_ready=True)
        require(len(anchors) == 0, "pre-ready abort must emit 0 anchors")
        require(qd is None, "pre-ready abort must have queue_drain=null")
        require(final_sub is None, "pre-ready abort must have final_result_submit=null")
        for k in ("t_start_qpc", "t_start_rel_s", "timer_stop_qpc", "timer_stop_rel_s", "timer_elapsed_s"):
            require(life.get(k) is None, f"pre-ready abort must have lifecycle.{k}=null")
        if reason == "init_failed":
            require(life.get("p_t0_qpc") is None, "init_failed pre-ready abort must have lifecycle.p_t0_qpc=null")
        for k in ("first_capture", "final_capture", "final_enqueued_capture"):
            require(k in cap_bounds and cap_bounds[k] is None, f"pre-ready abort must have capture_bounds.{k}=null (Clause 14 / V5)")

        is_rc4_candidate = (reason == "init_failed" and rc == 4)
        _validate_counts_pre_ready(counts, require_recorder_complete_false=is_rc4_candidate)

        if is_rc4_candidate:
            return {
                "candidate_id": CANDIDATE_ID,
                "adoption_status": ADOPTION_STATUS,
                "branch": "C_pre_ready_abort",
                "classification": "pre_ready_init_failed_rc4_requires_external_corroboration",
                "chronology_branch": "pre_ready_abort_clause_14",
                "chronology_disposition": "valid_empty_pre_ready_uncorroborated",
                "shutdown_reason": reason,
                "signal_subtype": subtype,
                "process_exit_code": rc,
                "chronology_valid": True,
                "evidence_completeness": "empty_pre_ready_uncorroborated",
                "missing_evidence": ["external_rc4_corroboration"],
                "metadata_valid": True,
                "source_mode": meta["source_mode"],
                "campaign_attestation_status": "not_applicable_pre_ready",
                "witness_valid": False,
                "rc4_corroboration_outcome": "external_corroboration_not_established",
                "external_corroboration_required": True,
                "external_corroboration_established": False,
                "independent_launch_corroboration_established": False,
                "historical_rc4_compatibility_verified": False,
                "qualification_prerequisites_met": False,
                "formal_scoring_authorized": False,
                "formal_qualified_segments": 0,
                "ownership_evidence_level": "not_applicable_pre_ready",
                "inferred_g_run_transition_owner": None,
                "limitations": ["EXTERNAL CORROBORATION NOT ESTABLISHED"],
                "nonqualifying_reasons": ["pre_ready_abort:init_failed:rc=4", "external_rc4_corroboration_required"],
                "drain_duration_ms": None,
            }

        return {
            "candidate_id": CANDIDATE_ID,
            "adoption_status": ADOPTION_STATUS,
            "branch": "C_pre_ready_abort",
            "classification": "pre_ready_abort",
            "chronology_branch": "pre_ready_abort_clause_14",
            "chronology_disposition": "valid_empty_pre_ready",
            "shutdown_reason": reason,
            "signal_subtype": subtype,
            "process_exit_code": rc,
            "chronology_valid": True,
            "evidence_completeness": "empty_pre_ready_abort",
            "missing_evidence": [],
            "metadata_valid": True,
            "source_mode": meta["source_mode"],
            "campaign_attestation_status": "not_applicable_pre_ready",
            "witness_valid": True,
            "rc4_corroboration_outcome": "not_applicable",
            "external_corroboration_required": False,
            "external_corroboration_established": False,
            "independent_launch_corroboration_established": False,
            "historical_rc4_compatibility_verified": False,
            "qualification_prerequisites_met": False,
            "formal_scoring_authorized": False,
            "formal_qualified_segments": 0,
            "ownership_evidence_level": "not_applicable_pre_ready",
            "inferred_g_run_transition_owner": None,
            "limitations": [],
            "nonqualifying_reasons": [f"pre_ready_abort:{reason}:rc={rc}"],
            "drain_duration_ms": None,
        }

    # ------------------------------------------------------------------
    # Active run path (Branches A and B)
    # ------------------------------------------------------------------
    p_t0 = require_int(life.get("p_t0_qpc"), "lifecycle.p_t0_qpc")
    t_start = require_int(life.get("t_start_qpc"), "lifecycle.t_start_qpc")
    t_stop = require_int(life.get("timer_stop_qpc"), "lifecycle.timer_stop_qpc")
    require(p_t0 <= t_start <= t_stop, "lifecycle must satisfy p_t0_qpc <= t_start_qpc <= timer_stop_qpc")
    require_rel_agree(life.get("t_start_rel_s"), t_start - p_t0, freq, "lifecycle.t_start_rel_s")
    require_rel_agree(life.get("timer_stop_rel_s"), t_stop - p_t0, freq, "lifecycle.timer_stop_rel_s")
    require_rel_agree(life.get("timer_elapsed_s"), t_stop - t_start, freq, "lifecycle.timer_elapsed_s")

    qd_d = require_dict(qd, "submission_and_drain.queue_drain")
    g_false = require_int(qd_d.get("g_run_false_qpc"), "queue_drain.g_run_false_qpc")
    cap_join = require_int(qd_d.get("cap_join_qpc"), "queue_drain.cap_join_qpc")
    ai_join = require_int(qd_d.get("ai_join_qpc"), "queue_drain.ai_join_qpc")
    drain_c = require_int(qd_d.get("drain_complete_qpc"), "queue_drain.drain_complete_qpc")
    os_stop = require_int(qd_d.get("os_stop_qpc"), "queue_drain.os_stop_qpc")
    drain_ms = require_finite_number(qd_d.get("drain_duration_ms"), "queue_drain.drain_duration_ms")

    require(len(anchors) in (2, 3), "active run must have 2 (start, end) or 3 (start, mid, end) anchors")
    anchor_ticks: List[int] = []
    anchor_kinds: List[str] = []
    anchor_dicts: List[Dict[str, Any]] = []
    prev_cap = 0
    prev_sub = 0
    for idx, a in enumerate(anchors):
        ad = require_dict(a, f"anchors[{idx}]")
        require(require_int(ad.get("seq"), f"anchors[{idx}].seq") == idx, "non-sequential anchor seq")
        kind = ad.get("kind")
        require(isinstance(kind, str), "anchor kind must be string")
        qpc = require_int(ad.get("qpc_ticks"), f"anchors[{idx}].qpc_ticks")
        rel = require_finite_number(ad.get("steady_rel_s"), f"anchors[{idx}].steady_rel_s")
        cap = require_int(ad.get("captured"), f"anchors[{idx}].captured")
        sub = require_int(ad.get("submitted"), f"anchors[{idx}].submitted")
        require(prev_cap <= cap and prev_sub <= sub <= cap, "non-monotonic or invalid anchor counters")
        if idx == 0:
            require(cap == 0 and sub == 0, "START anchor must have captured==0 and submitted==0")
        residual = rel - Fraction(qpc - p_t0, freq)
        require(abs(residual) <= ANCHOR_RESIDUAL_TOL, f"anchors[{idx}].steady_rel_s residual exceeds 0.05 ms (V1)")
        prev_cap, prev_sub = cap, sub
        anchor_kinds.append(kind)
        anchor_ticks.append(qpc)
        anchor_dicts.append({"qpc_ticks": qpc, "captured": cap, "submitted": sub})

    mid_submitted: Optional[int] = None
    if len(anchors) == 3:
        require(anchor_kinds == ["start", "mid", "end"], "3-anchor run must have kinds ['start', 'mid', 'end']")
        require(p_t0 <= anchor_ticks[0] < t_start < anchor_ticks[1] < anchor_ticks[2], "anchor ticks out of order")
        mid_submitted = anchor_dicts[1]["submitted"]
    else:
        require(anchor_kinds == ["start", "end"], "2-anchor run must have kinds ['start', 'end']")
        require(p_t0 <= anchor_ticks[0] < t_start, "start anchor must satisfy p_t0 <= start < t_start")

    start_anchor = anchor_ticks[0]
    end_anchor = anchor_ticks[-1]

    require(cap_join <= ai_join <= drain_c <= os_stop < end_anchor, "invalid teardown/os_stop/end chronology")
    require(drain_c >= g_false, "drain_complete_qpc must be >= g_run_false_qpc")
    require(drain_ms >= 0, "drain_duration_ms must be non-negative")
    expected_drain_ms = Fraction((drain_c - g_false) * 1000, freq)
    require(
        abs(drain_ms - expected_drain_ms) <= Fraction(1, 10_000),
        f"drain_duration_ms mismatch: got {float(drain_ms)}, expected {float(expected_drain_ms)}",
    )

    reason, rc, seen_reasons, subtype, sig_limitations = _validate_observed_signals(
        life,
        is_pre_ready=False,
        p_t0=p_t0,
        start_anchor=start_anchor,
        t_stop=t_stop,
        g_false=g_false,
        cap_join=cap_join,
        ai_join=ai_join,
        os_stop=os_stop,
        end_anchor=end_anchor,
    )

    # J2: Source-verified pipeline & recorder counter validation.
    parsed_counts = _validate_counts_active(counts, anchor_dicts[-1], reason=reason, process_exit_code=rc)

    completeness, missing_evidence = _validate_capture_and_submit_active(
        cap_bounds,
        final_sub,
        reason=reason,
        p_t0=p_t0,
        freq=freq,
        start_anchor_qpc=start_anchor,
        mid_submitted=mid_submitted,
        t_stop=t_stop,
        cap_join_qpc=cap_join,
        ai_join_qpc=ai_join,
        drain_complete_qpc=drain_c,
        counts=parsed_counts,
    )

    has_post_end_unbounded_signal = "post_end_signal_seal_cutoff_not_in_wire_schema" in sig_limitations
    limitations = list(sig_limitations)
    if completeness == "limited_chronology_probe":
        limitations.append("limited_probe_missing_capture_or_submission_evidence")
    if meta["source_mode"] == "file_backed_or_synthetic":
        limitations.append("file_backed_or_synthetic_source_not_live_camera")

    def _finalize_disposition() -> Tuple[bool, str, bool]:
        if has_post_end_unbounded_signal:
            return False, "unverifiable_post_end_signal_boundary", False
        if completeness == "limited_chronology_probe":
            return True, "valid_limited_probe_chronology", False
        return True, "valid_chronology", True

    # ------------------------------------------------------------------
    # Branch A — Normal duration_elapsed completion (Clause 1)
    # ------------------------------------------------------------------
    if reason == "duration_elapsed":
        require(len(anchors) == 3, "duration_elapsed requires exactly 3 anchors (start, mid, end)")
        mid_anchor = anchor_ticks[1]
        require(
            p_t0 <= start_anchor < t_start < mid_anchor < t_stop <= g_false <= cap_join <= ai_join <= drain_c <= os_stop < end_anchor,
            "duration_elapsed violates frozen v1.1 lifecycle chronology",
        )
        req_s = meta["requested_seconds"]
        require(
            2 * (mid_anchor - t_start) >= req_s * freq,
            f"MID anchor occurred before half requested duration ({req_s}s) (Clause 1 / V1)",
        )

        nonqual_reasons: List[str] = []
        rc_flag = parsed_counts["recorder_complete"]
        if rc != 0:
            nonqual_reasons.append(f"process_exit_code_is_{rc}")
        if rc_flag is None:
            nonqual_reasons.append("recorder_disabled_or_null")
        elif rc_flag is False:
            nonqual_reasons.append("recorder_complete_is_false")
        if has_post_end_unbounded_signal:
            nonqual_reasons.append("post_end_signal_unbounded_seal_cutoff")

        chrono_valid, chrono_disp, witness_valid = _finalize_disposition()
        prereqs_met = bool(chrono_valid and witness_valid and len(nonqual_reasons) == 0)
        if prereqs_met:
            classification = "duration_elapsed_complete_candidate"
            formal_segments: Optional[int] = None
        elif rc == 4:
            classification = "ineligible_duration_elapsed_incomplete_recording"
            formal_segments = 0
        else:
            classification = "ineligible_duration_elapsed_nonqualifying"
            formal_segments = 0

        return {
            "candidate_id": CANDIDATE_ID,
            "adoption_status": ADOPTION_STATUS,
            "branch": "A_duration_elapsed",
            "classification": classification,
            "chronology_branch": "duration_elapsed_frozen_v1_1_clause_1",
            "chronology_disposition": chrono_disp,
            "shutdown_reason": reason,
            "signal_subtype": subtype,
            "process_exit_code": rc,
            "chronology_valid": chrono_valid,
            "evidence_completeness": completeness,
            "missing_evidence": missing_evidence,
            "metadata_valid": True,
            "source_mode": meta["source_mode"],
            "campaign_attestation_status": "unverified_no_expected_campaign",
            "witness_valid": witness_valid,
            "rc4_corroboration_outcome": "not_applicable",
            "external_corroboration_required": False,
            "external_corroboration_established": False,
            "independent_launch_corroboration_established": False,
            "historical_rc4_compatibility_verified": False,
            "qualification_prerequisites_met": prereqs_met,
            "formal_scoring_authorized": False,
            "formal_qualified_segments": formal_segments,
            "ownership_evidence_level": "main_owned_teardown_consistent",
            "inferred_g_run_transition_owner": "main_teardown",
            "limitations": limitations,
            "nonqualifying_reasons": nonqual_reasons,
            "drain_duration_ms": float(drain_ms),
        }

    # ------------------------------------------------------------------
    # Branch B2 — Hotkey F9 (Clause 3)
    # ------------------------------------------------------------------
    if reason == "hotkey_f9":
        require(p_t0 <= start_anchor < t_start <= t_stop <= g_false <= cap_join, "hotkey_f9 violates Clause 3 chronology")
        if len(anchors) == 3:
            require(anchor_ticks[1] < t_stop, "mid anchor must precede timer_stop_qpc")

        if t_stop == g_false:
            owner_level, inferred_owner, c_branch = "in_loop_f9_transition_consistent", "hotkey_f9", "hotkey_f9_in_loop_equal_clause_3"
        elif "signal_interrupt" in seen_reasons and seen_reasons["signal_interrupt"] == g_false:
            require(isinstance(subtype, str) and subtype in SUBTYPES, "hotkey_f9 with competing async signal requires valid signal_subtype")
            owner_level, inferred_owner, c_branch = "corroborated_async_signal_inference", "signal_interrupt", "hotkey_f9_preempted_by_async_signal_clause_3"
        else:
            owner_level, inferred_owner, c_branch = "main_or_in_loop_transition_consistent", "hotkey_f9_or_main_teardown", "hotkey_f9_in_loop_le_clause_3"

        chrono_valid, chrono_disp, witness_valid = _finalize_disposition()
        return {
            "candidate_id": CANDIDATE_ID,
            "adoption_status": ADOPTION_STATUS,
            "branch": "B_active_abnormal",
            "classification": "ineligible_in_loop_hotkey_f9",
            "chronology_branch": c_branch,
            "chronology_disposition": chrono_disp,
            "shutdown_reason": reason,
            "signal_subtype": subtype,
            "process_exit_code": rc,
            "chronology_valid": chrono_valid,
            "evidence_completeness": completeness,
            "missing_evidence": missing_evidence,
            "metadata_valid": True,
            "source_mode": meta["source_mode"],
            "campaign_attestation_status": "not_applicable_abnormal",
            "witness_valid": witness_valid,
            "rc4_corroboration_outcome": "not_applicable",
            "external_corroboration_required": False,
            "external_corroboration_established": False,
            "independent_launch_corroboration_established": False,
            "historical_rc4_compatibility_verified": False,
            "qualification_prerequisites_met": False,
            "formal_scoring_authorized": False,
            "formal_qualified_segments": 0,
            "ownership_evidence_level": owner_level,
            "inferred_g_run_transition_owner": inferred_owner,
            "limitations": limitations,
            "nonqualifying_reasons": ["abnormal_shutdown:hotkey_f9"],
            "drain_duration_ms": float(drain_ms),
        }

    # ------------------------------------------------------------------
    # Branch B3a / B1 — signal_interrupt (Clause 4a / Clause 2)
    # ------------------------------------------------------------------
    if reason == "signal_interrupt":
        sig_qpc = seen_reasons["signal_interrupt"]
        chrono_valid, chrono_disp, witness_valid = _finalize_disposition()
        if g_false < t_stop:
            require(sig_qpc == g_false, "async signal_interrupt requires signal_interrupt.qpc_ticks == g_run_false_qpc (Clause 4a)")
            require(p_t0 <= start_anchor < t_start <= g_false < t_stop <= cap_join, "async signal_interrupt violates Clause 4a chronology")
            if len(anchors) == 3:
                require(anchor_ticks[1] < t_stop, "mid anchor must precede timer_stop_qpc")
            return {
                "candidate_id": CANDIDATE_ID,
                "adoption_status": ADOPTION_STATUS,
                "branch": "B_active_abnormal",
                "classification": "ineligible_async_signal_interrupt",
                "chronology_branch": "async_producer_signal_interrupt_clause_4a",
                "chronology_disposition": chrono_disp,
                "shutdown_reason": reason,
                "signal_subtype": subtype,
                "process_exit_code": rc,
                "chronology_valid": chrono_valid,
                "evidence_completeness": completeness,
                "missing_evidence": missing_evidence,
                "metadata_valid": True,
                "source_mode": meta["source_mode"],
                "campaign_attestation_status": "not_applicable_abnormal",
                "witness_valid": witness_valid,
                "rc4_corroboration_outcome": "not_applicable",
                "external_corroboration_required": False,
                "external_corroboration_established": False,
                "independent_launch_corroboration_established": False,
                "historical_rc4_compatibility_verified": False,
                "qualification_prerequisites_met": False,
                "formal_scoring_authorized": False,
                "formal_qualified_segments": 0,
                "ownership_evidence_level": "corroborated_async_signal_inference",
                "inferred_g_run_transition_owner": "signal_interrupt",
                "limitations": limitations,
                "nonqualifying_reasons": ["abnormal_shutdown:signal_interrupt"],
                "drain_duration_ms": float(drain_ms),
            }

        require(p_t0 <= start_anchor < t_start <= t_stop <= g_false <= cap_join, "main-owned signal_interrupt violates Clause 2 chronology")
        if len(anchors) == 3:
            require(anchor_ticks[1] < t_stop, "mid anchor must precede timer_stop_qpc")
        return {
            "candidate_id": CANDIDATE_ID,
            "adoption_status": ADOPTION_STATUS,
            "branch": "B_active_abnormal",
            "classification": "ineligible_main_owned_signal_interrupt",
            "chronology_branch": "main_owned_signal_interrupt_clause_2",
            "chronology_disposition": chrono_disp,
            "shutdown_reason": reason,
            "signal_subtype": subtype,
            "process_exit_code": rc,
            "chronology_valid": chrono_valid,
            "evidence_completeness": completeness,
            "missing_evidence": missing_evidence,
            "metadata_valid": True,
            "source_mode": meta["source_mode"],
            "campaign_attestation_status": "not_applicable_abnormal",
            "witness_valid": witness_valid,
            "rc4_corroboration_outcome": "not_applicable",
            "external_corroboration_required": False,
            "external_corroboration_established": False,
            "independent_launch_corroboration_established": False,
            "historical_rc4_compatibility_verified": False,
            "qualification_prerequisites_met": False,
            "formal_scoring_authorized": False,
            "formal_qualified_segments": 0,
            "ownership_evidence_level": "main_owned_teardown_consistent",
            "inferred_g_run_transition_owner": "main_teardown",
            "limitations": limitations,
            "nonqualifying_reasons": ["abnormal_shutdown:signal_interrupt"],
            "drain_duration_ms": float(drain_ms),
        }

    # ------------------------------------------------------------------
    # Branch B3b / B1 — Other active non-duration shutdowns (Clause 4b / Clause 2)
    # ------------------------------------------------------------------
    require(reason in MAIN_OR_INLOOP_NON_DURATION, f"unexpected active shutdown_reason: {reason}")
    chrono_valid, chrono_disp, witness_valid = _finalize_disposition()

    if g_false < t_stop:
        require(reason in NON_GRUN_LOWERING_ACTIVE_FAULTS, f"{reason} prohibited from mixed-owner Clause 4b")
        require("signal_interrupt" in seen_reasons, f"{reason} with g_run_false < timer_stop requires corroborating signal_interrupt (Clause 4b)")
        require(isinstance(subtype, str) and subtype in SUBTYPES, f"mixed-owner {reason} requires valid signal_subtype (Clause 4b)")
        sig_qpc = seen_reasons["signal_interrupt"]
        primary_qpc = seen_reasons[reason]
        require(sig_qpc == g_false, f"mixed-owner {reason} requires signal_interrupt.qpc_ticks == g_run_false_qpc (Clause 4b)")
        require(primary_qpc < sig_qpc, f"mixed-owner {reason} requires primary_qpc < signal_interrupt.qpc_ticks (Clause 4b / Clause 8)")
        require(p_t0 <= start_anchor < t_start <= g_false < t_stop <= cap_join, f"mixed-owner {reason} violates Clause 4b chronology")
        if len(anchors) == 3:
            require(anchor_ticks[1] < t_stop, "mid anchor must precede timer_stop_qpc")
        return {
            "candidate_id": CANDIDATE_ID,
            "adoption_status": ADOPTION_STATUS,
            "branch": "B_active_abnormal",
            "classification": f"ineligible_mixed_owner_{reason}_via_async_signal",
            "chronology_branch": "mixed_owner_async_signal_clause_4b",
            "chronology_disposition": chrono_disp,
            "shutdown_reason": reason,
            "signal_subtype": subtype,
            "process_exit_code": rc,
            "chronology_valid": chrono_valid,
            "evidence_completeness": completeness,
            "missing_evidence": missing_evidence,
            "metadata_valid": True,
            "source_mode": meta["source_mode"],
            "campaign_attestation_status": "not_applicable_abnormal",
            "witness_valid": witness_valid,
            "rc4_corroboration_outcome": "not_applicable",
            "external_corroboration_required": False,
            "external_corroboration_established": False,
            "independent_launch_corroboration_established": False,
            "historical_rc4_compatibility_verified": False,
            "qualification_prerequisites_met": False,
            "formal_scoring_authorized": False,
            "formal_qualified_segments": 0,
            "ownership_evidence_level": "corroborated_async_signal_inference",
            "inferred_g_run_transition_owner": "signal_interrupt",
            "limitations": limitations,
            "nonqualifying_reasons": [f"abnormal_shutdown:{reason}", "mixed_owner_async_signal"],
            "drain_duration_ms": float(drain_ms),
        }

    require(p_t0 <= start_anchor < t_start <= t_stop <= g_false <= cap_join, f"{reason} violates Clause 2 chronology")
    if len(anchors) == 3:
        require(anchor_ticks[1] < t_stop, "mid anchor must precede timer_stop_qpc")
    return {
        "candidate_id": CANDIDATE_ID,
        "adoption_status": ADOPTION_STATUS,
        "branch": "B_active_abnormal",
        "classification": f"ineligible_main_owned_{reason}",
        "chronology_branch": "main_owned_non_duration_clause_2",
        "chronology_disposition": chrono_disp,
        "shutdown_reason": reason,
        "signal_subtype": subtype,
        "process_exit_code": rc,
        "chronology_valid": chrono_valid,
        "evidence_completeness": completeness,
        "missing_evidence": missing_evidence,
        "metadata_valid": True,
        "source_mode": meta["source_mode"],
        "campaign_attestation_status": "not_applicable_abnormal",
        "witness_valid": witness_valid,
        "rc4_corroboration_outcome": "not_applicable",
        "external_corroboration_required": False,
        "external_corroboration_established": False,
        "independent_launch_corroboration_established": False,
        "historical_rc4_compatibility_verified": False,
        "qualification_prerequisites_met": False,
        "formal_scoring_authorized": False,
        "formal_qualified_segments": 0,
        "ownership_evidence_level": "main_owned_teardown_consistent",
        "inferred_g_run_transition_owner": "main_teardown",
        "limitations": limitations,
        "nonqualifying_reasons": [f"abnormal_shutdown:{reason}"],
        "drain_duration_ms": float(drain_ms),
    }
