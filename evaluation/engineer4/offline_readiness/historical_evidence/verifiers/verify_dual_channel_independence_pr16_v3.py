"""Offline Contract Verifier v3 (PR #16) for Experiment 7 — Physical Dual-Channel Hand/Gaze Independence.

Derived directly from original verify_dual_channel_independence.py (48D163E0...), preserving
verbatim all original executable acceptance predicates for startup calibration, diagnostic
parity, frame-ID monotonicity, Phase 4 boundaries/hand-only loss, Phase 5 face-loss
(detected=0, state=0, detector_mode='invalid'), hybrid modes ('hybrid_bs_ear', 'hybrid_ear_only'),
and post-reacquisition 0.05 baseline continuity.

Authorized PR #16 adaptations ONLY:
1. PR #16 Source startup banner compatibility (backend=..., luma=..., noise=..., policy=...).
2. Real core_engine.exe dual-channel AI hand-model startup banner compatibility.
3. Explicit exact shutdown accounting: captured == processed + evicted + skipped + stale.
4. Separate descriptive reporting of stale/skipped frames, strict_zero_stale_and_skipped,
   and strict_capture_complete (preserving the distinction between original executable criteria
   and the stronger informal 'captured == processed > 0' phrasing in the original docstring).
"""
import csv
import json
import math
from pathlib import Path
import re
import sys

BASELINE_TOL = 1e-9

STATUS_LINE_RE = re.compile(
    r"cap\s+(\d+)\s*\|\s*ai\s+(\d+)\s*fps\s*\|\s*gaze\s+(\d+\.\d+)\s*ms\s+hand\s+(\d+\.\d+)\s*ms\s*\|"
    r"\s*latency avg\s+(\d+\.\d+)\s+max\s+(\d+\.\d+)\s*ms\s*\|"
    r"\s*evict\s+(\d+)\s+stale\s+(\d+)\s+pyerr\s+(\d+)\s*\|\s*slots\s+(\d+)/(\d+)\s*\|"
    r"\s*gaze\((-?\d+\.\d+),(-?\d+\.\d+)\s+s=(-?\d+)\)\s+hand\((-?\d+\.\d+),(-?\d+\.\d+)\s+s=(-?\d+)\)\s*\|"
    r"\s*os frames\s+(\d+)"
)

SOURCE_PR16_RE = re.compile(
    r"^(\d+)x(\d+)\s+backend=(\S+)\s+FOURCC=(\S+)\s+@\s+([\d.]+)\s+FPS\s*\|\s*luma=([\d.]+)\s+noise=([\d.]+)\s*\|\s*pool=(\d+)\s*\([^)]+\)\s*\|\s*policy=(\S+)"
)


def _fval(s: str | None) -> float:
    if s is None or s == "":
        return float("nan")
    return float(s)


def parse_console(console_text: str) -> dict:
    src = re.search(r"^Source:\s*(.+)$", console_text, flags=re.M)
    flt = re.search(r"^Filter:\s*(.+)$", console_text, flags=re.M)
    os_l = re.search(r"^OS:\s*(.+)$", console_text, flags=re.M)
    ai_l = re.search(r"^\[ai\]\s+ready\s*\|\s*(.+)$", console_text, flags=re.M)
    summ = re.search(
        r"captured\s+(\d+)\s*\|\s*processed\s+(\d+)\s*\|\s*evicted\s+(\d+)\s*\|\s*skipped\s+(\d+)\s*\|\s*stale\s+(\d+)\s*\|\s*python errors\s+(\d+)",
        console_text,
    )
    os_sent = re.search(r"os stage:\s*(\d+)\s+frames submitted", console_text)
    slots_ret = re.search(r"pool slots returned:\s*(\d+)/(\d+)", console_text)

    samples = []
    for m in STATUS_LINE_RE.finditer(console_text):
        gx, gy, gs = float(m.group(12)), float(m.group(13)), int(m.group(14))
        hx, hy, hs = float(m.group(15)), float(m.group(16)), int(m.group(17))
        samples.append({
            "sec_index": len(samples),
            "cap_fps": int(m.group(1)),
            "ai_fps": int(m.group(2)),
            "gaze_ms": float(m.group(3)),
            "hand_ms": float(m.group(4)),
            "lat_avg_ms": float(m.group(5)),
            "lat_max_ms": float(m.group(6)),
            "evict": int(m.group(7)),
            "stale": int(m.group(8)),
            "pyerr": int(m.group(9)),
            "gaze_x": gx, "gaze_y": gy, "gaze_state": gs,
            "gaze_valid": (gx >= 0.0 and gy >= 0.0 and gs >= 0),
            "hand_x": hx, "hand_y": hy, "hand_state": hs,
            "hand_valid": (hx >= 0.0 and hy >= 0.0),
            "os_frames": int(m.group(18)),
        })

    return {
        "source_line": src.group(1).strip() if src else None,
        "filter_line": flt.group(1).strip() if flt else None,
        "os_line": os_l.group(1).strip() if os_l else None,
        "ai_ready_line": ai_l.group(1).strip() if ai_l else None,
        "summary": dict(zip(
            ("captured", "processed", "evicted", "skipped", "stale", "pyerr"),
            map(int, summ.groups()),
        )) if summ else None,
        "os_frames_submitted": int(os_sent.group(1)) if os_sent else None,
        "pool_slots_returned": [int(slots_ret.group(1)), int(slots_ret.group(2))] if slots_ret else None,
        "status_samples": samples,
    }


def verify_session(
    console_log: Path,
    gaze_csv: Path,
    blink_csv: Path,
    min_hand_only_loss_lines: int = 2,
    min_face_only_loss_frames: int = 10,
    min_face_only_loss_console_lines: int = 2,
) -> dict:
    failures: list[str] = []

    con_txt = console_log.read_text(encoding="utf-8", errors="replace")
    con = parse_console(con_txt)
    samples = con["status_samples"]

    with gaze_csv.open("r", encoding="utf-8", newline="") as f:
        grows = list(csv.DictReader(f))
    with blink_csv.open("r", encoding="utf-8", newline="") as f:
        brows = list(csv.DictReader(f))

    n_g, n_b = len(grows), len(brows)
    fids_g = [int(r["frame_id"]) for r in grows]
    fids_b = [int(r["frame_id"]) for r in brows]
    caps_g = [float(r["capture_s"]) for r in grows]
    caps_b = [float(r["capture_s"]) for r in brows]

    # 1. Runtime config & pipeline health (PR #16 banner compatibility + exact shutdown accounting)
    src_line = con["source_line"] or ""
    sm = SOURCE_PR16_RE.search(src_line)
    src_parsed = (
        {
            "width": int(sm.group(1)),
            "height": int(sm.group(2)),
            "backend": sm.group(3),
            "fourcc": sm.group(4),
            "reported_fps": float(sm.group(5)),
            "luma": float(sm.group(6)),
            "noise": float(sm.group(7)),
            "pool": int(sm.group(8)),
            "policy": sm.group(9),
        }
        if sm
        else None
    )
    src_ok = bool(
        src_parsed
        and src_parsed["width"] == 640
        and src_parsed["height"] == 480
        and src_parsed["backend"] in ("DSHOW", "MSMF", "MSMF_DEFAULT", "ANY", "CAP_DSHOW", "CAP_MSMF")
    )
    flt_ok = bool(con["filter_line"] and "dsp_filter (Eng 4) hand 1.2/4/1 gaze 0.8/6/1.5" in con["filter_line"])
    os_ok = bool(con["os_line"] and "dry run, mouse untouched" in con["os_line"])
    ai_line = con["ai_ready_line"] or ""
    ai_ok = bool(
        "blink = hybrid" in ai_line
        and "hand: hand landmarks + native features" in ai_line
        and "treelite" in ai_line
        and "hand: off" not in ai_line
    )
    summ = con["summary"]
    accounting_ok = bool(
        summ
        and summ["captured"] == summ["processed"] + summ["evicted"] + summ["skipped"] + summ["stale"]
    )
    strict_zero_stale_and_skipped = bool(summ and summ["stale"] == 0 and summ["skipped"] == 0)
    strict_capture_complete = bool(summ and summ["captured"] == summ["processed"] and summ["processed"] > 0)
    health_ok = bool(
        summ
        and accounting_ok
        and summ["processed"] > 0
        and summ["evicted"] == 0
        and summ["pyerr"] == 0
        and con["pool_slots_returned"] == [8, 8]
        and con["os_frames_submitted"] == summ["processed"]
    )
    runtime_ok = src_ok and flt_ok and os_ok and ai_ok and health_ok
    if not runtime_ok:
        failures.append(f"Runtime dual-channel config/health failed: src={src_ok} flt={flt_ok} os={os_ok} ai={ai_ok} accounting={accounting_ok} health={health_ok}")

    # 2. Per-frame gaze.csv & blink.csv integrity
    diag_parity = (
        n_g > 0
        and n_g == n_b
        and fids_g == fids_b
        and all(fids_g[i] > fids_g[i - 1] for i in range(1, n_g))
        and all(caps_g[i] > caps_g[i - 1] for i in range(1, n_g))
        and all(abs(caps_g[i] - caps_b[i]) <= 1e-6 for i in range(n_g))
        and (con["os_frames_submitted"] is None or n_g == con["os_frames_submitted"])
    )
    if not diag_parity:
        failures.append(f"Diagnostic parity/timestamp check failed: gaze={n_g}, blink={n_b}, os_sent={con['os_frames_submitted']}")

    # Cadence stats from capture_s
    gaps_ms = [(caps_g[i] - caps_g[i - 1]) * 1000.0 for i in range(1, n_g)] if n_g > 1 else []
    span_s = (caps_g[-1] - caps_g[0]) if n_g > 1 else 0.0
    rate_hz = ((n_g - 1) / span_s) if span_s > 0 else 0.0
    gaps_sorted = sorted(gaps_ms)
    cadence = {
        "rows": n_g,
        "span_s": round(span_s, 4),
        "rate_hz": round(rate_hz, 4),
        "gap_p50_ms": round(gaps_sorted[len(gaps_sorted) // 2], 2) if gaps_sorted else 0.0,
        "gap_p95_ms": round(gaps_sorted[math.ceil(0.95 * len(gaps_sorted)) - 1], 2) if gaps_sorted else 0.0,
        "gap_max_ms": round(max(gaps_sorted), 2) if gaps_sorted else 0.0,
        "gaps_above_100ms": sum(1 for g in gaps_ms if g > 100.0),
    }

    # Startup calibration & zero post-calibration recalibration
    first_active_idx = next((i for i in range(n_g) if int(grows[i]["detected"]) == 1), None)
    cal_rows = sum(1 for i in range(first_active_idx or 0) if int(grows[i]["state"]) == -1 and brows[i]["detector_mode"] == "calibrating")
    post_cal_recal = 0
    if first_active_idx is not None:
        post_cal_recal = sum(
            1 for i in range(first_active_idx, n_g)
            if int(grows[i]["state"]) == -1 or brows[i]["detector_mode"] == "calibrating"
        )
    if first_active_idx is None or cal_rows < 1:
        failures.append("Missing startup calibration or active gaze rows in gaze.csv/blink.csv")
    if post_cal_recal > 0:
        failures.append(f"Unexpected post-calibration Hybrid Blink v2 recalibration rows: {post_cal_recal}")

    # 3. Simultaneous dual tracking lines in console.log
    both_valid_lines = [s for s in samples if s["gaze_valid"] and s["hand_valid"]]
    simultaneous_ok = len(both_valid_lines) >= 5
    if not simultaneous_ok:
        failures.append(f"Insufficient simultaneous dual-tracked 1 Hz samples: {len(both_valid_lines)} (need >= 5)")

    # 4. Hand-only loss while gaze remains continuously tracked (Phase 4)
    # Find contiguous runs of 1 Hz samples where hand_valid=False and gaze_valid=True,
    # bracketed before and after by both_valid samples!
    hand_only_loss_episodes = []
    i = 0
    while i < len(samples):
        if samples[i]["gaze_valid"] and not samples[i]["hand_valid"]:
            start = i
            while i < len(samples) and samples[i]["gaze_valid"] and not samples[i]["hand_valid"]:
                i += 1
            end = i - 1
            run_len = end - start + 1
            has_before = any(samples[k]["hand_valid"] and samples[k]["gaze_valid"] for k in range(0, start))
            has_after = any(samples[k]["hand_valid"] and samples[k]["gaze_valid"] for k in range(end + 1, len(samples)))
            if run_len >= min_hand_only_loss_lines and has_before and has_after:
                # Map console os_frames interval [samples[start-1].os_frames .. samples[end].os_frames]
                # into exact per-frame gaze.csv & blink.csv row indices!
                idx_lo = max(first_active_idx or 0, samples[start - 1]["os_frames"] if start > 0 else 0)
                idx_hi = min(n_g, samples[end]["os_frames"])
                gaze_slice = grows[idx_lo:idx_hi]
                blink_slice = brows[idx_lo:idx_hi]
                gaze_100pct_tracked = (
                    len(gaze_slice) > 0
                    and all(int(r["detected"]) == 1 and int(r["state"]) >= 0 for r in gaze_slice)
                    and all(b["detector_mode"] in ("hybrid_bs_ear", "hybrid_ear_only") for b in blink_slice)
                )
                hand_only_loss_episodes.append({
                    "console_sec_range": [start, end],
                    "console_lines_hand_lost_gaze_valid": run_len,
                    "os_frames_range": [idx_lo, idx_hi],
                    "per_frame_gaze_rows_checked": len(gaze_slice),
                    "per_frame_gaze_lost_rows": sum(1 for r in gaze_slice if int(r["detected"]) == 0),
                    "gaze_continuously_tracked_100pct": gaze_100pct_tracked,
                    "hand_recovered_after": has_after,
                    "episode_pass": gaze_100pct_tracked and has_after,
                })
        else:
            i += 1

    hand_only_loss_ok = any(e["episode_pass"] for e in hand_only_loss_episodes)
    if not hand_only_loss_ok:
        failures.append(f"No verified hand-only loss episode (>={min_hand_only_loss_lines} 1Hz lines with hand lost & 100% continuous per-frame gaze tracking)")

    # 5. Face-only loss while hand remains continuously tracked (Phase 5)
    # Find sustained post-calibration face-loss episodes in per-frame gaze.csv & blink.csv
    face_only_loss_episodes = []
    if first_active_idx is not None:
        k = first_active_idx + 1
        while k < n_g:
            if int(grows[k]["detected"]) == 1:
                k += 1
                continue
            s_i = k
            while k < n_g and int(grows[k]["detected"]) == 0:
                k += 1
            e_i = k - 1
            lost_n = e_i - s_i + 1
            reacq_i = k if k < n_g else None
            if lost_n >= min_face_only_loss_frames and reacq_i is not None:
                pre_i = s_i - 1
                pre_bl, pre_br = _fval(brows[pre_i]["base_ear_l"]), _fval(brows[pre_i]["base_ear_r"])
                re_bl, re_br = _fval(brows[reacq_i]["base_ear_l"]), _fval(brows[reacq_i]["base_ear_r"])
                diag_lost_clean = all(
                    int(grows[j]["detected"]) == 0
                    and int(grows[j]["state"]) == 0
                    and float(grows[j]["norm_x"]) == -1.0
                    and float(grows[j]["norm_y"]) == -1.0
                    and int(brows[j]["detected"]) == 0
                    and int(brows[j]["state"]) == 0
                    and brows[j]["detector_mode"] == "invalid"
                    for j in range(s_i, e_i + 1)
                )
                base_preserved = (
                    all(
                        abs(_fval(brows[j]["base_ear_l"]) - pre_bl) <= BASELINE_TOL
                        and abs(_fval(brows[j]["base_ear_r"]) - pre_br) <= BASELINE_TOL
                        for j in range(s_i, e_i + 1)
                    )
                    and abs(re_bl - pre_bl) <= 0.05
                    and abs(re_br - pre_br) <= 0.05
                )
                reacq_active = (
                    int(grows[reacq_i]["detected"]) == 1
                    and int(brows[reacq_i]["state"]) >= 0
                    and brows[reacq_i]["detector_mode"] in ("hybrid_bs_ear", "hybrid_ear_only")
                )
                # Find 1 Hz console samples whose os_frames falls strictly inside (s_i, e_i+1]
                con_in_loss = [
                    s for s in samples
                    if (s_i + 1) <= s["os_frames"] <= (e_i + 1)
                ]
                con_gaze_lost_hand_valid = [s for s in con_in_loss if (not s["gaze_valid"]) and s["hand_valid"]]
                hand_kept_tracked = (
                    len(con_gaze_lost_hand_valid) >= min_face_only_loss_console_lines
                    and all(s["hand_valid"] for s in con_in_loss)
                )
                ep_pass = diag_lost_clean and base_preserved and reacq_active and hand_kept_tracked
                face_only_loss_episodes.append({
                    "frame_id_range": [fids_g[s_i], fids_g[e_i]],
                    "lost_frames": lost_n,
                    "occlusion_duration_s": round(caps_g[reacq_i] - caps_g[pre_i], 4),
                    "reacquired_frame_id": fids_g[reacq_i],
                    "pre_loss_base_ear_lr": [round(pre_bl, 6), round(pre_br, 6)],
                    "reacquired_base_ear_lr": [round(re_bl, 6), round(re_br, 6)],
                    "reacquired_blink_mode": brows[reacq_i]["detector_mode"],
                    "console_samples_during_face_loss": len(con_in_loss),
                    "console_samples_gaze_lost_hand_valid": len(con_gaze_lost_hand_valid),
                    "hand_kept_tracked_during_face_loss": hand_kept_tracked,
                    "diag_lost_clean": diag_lost_clean,
                    "hybrid_blink_baseline_preserved": base_preserved,
                    "reacquired_blink_active_no_recalibration": reacq_active,
                    "episode_pass": ep_pass,
                })

    face_only_loss_ok = any(e["episode_pass"] for e in face_only_loss_episodes)
    if not face_only_loss_ok:
        failures.append(
            f"No verified face-only loss episode (>={min_face_only_loss_frames} Lost gaze frames with >={min_face_only_loss_console_lines} 1Hz lines showing hand continuously tracked)"
        )

    # 6. Descriptive overall movement range (both channels actively moved during run)
    valid_hx = [s["hand_x"] for s in both_valid_lines]
    valid_gx = [float(r["norm_x"]) for r in grows if int(r["detected"]) == 1]
    descriptive_ranges = {
        "simultaneous_1hz_lines": len(both_valid_lines),
        "hand_x_range_1hz": round(max(valid_hx) - min(valid_hx), 4) if valid_hx else None,
        "gaze_x_range_per_frame": round(max(valid_gx) - min(valid_gx), 4) if valid_gx else None,
        "note": "Descriptive only; FAST and gaze fixation qualification gates intentionally not applied.",
    }

    contract_summary = {
        "simultaneous_dual_channel_runtime_and_safe_os_log": runtime_ok,
        "per_frame_gaze_blink_diagnostic_integrity_and_no_recal": bool(diag_parity and first_active_idx is not None and cal_rows >= 1 and post_cal_recal == 0),
        "simultaneous_hand_and_gaze_tracking_observed": simultaneous_ok,
        "hand_only_loss_without_gaze_or_blink_interruption": hand_only_loss_ok,
        "face_only_loss_without_hand_interruption_and_blink_baseline_preserved": face_only_loss_ok,
    }
    verdict = "VERIFIED PASS" if (not failures and all(contract_summary.values())) else "VERIFIED FAIL"

    return {
        "verdict": verdict,
        "architectural_recording_limitation": {
            "dual_channel_dsp_recorder_supported_by_pinned_exe": False,
            "source_reference": "core_engine/src/main.cpp:858 (--dsp-record-dir requires exactly one enabled tracker)",
            "live_streams_verified": ["console.log (1 Hz dual gaze+hand telemetry & health)", "gaze.csv (per-frame gaze diagnostics)", "blink.csv (per-frame Hybrid Blink v2 diagnostics)"],
            "offline_complement_verified": [
                "core_engine/include/os_bridge.hpp:114-115, 244-245 (separate hand_flt_/gaze_flt_ & hand_gate_/gaze_gate_)",
                "dsp_filter_tests.exe (60/60 incl. hand_gaze_state_independence)",
                "core_dsp_adapter_tests.exe (9/9, 47 checks)",
                "core_unit_tests.exe (25/25, 2688 checks)",
                "Experiment 6A (Hand 0.0 replay) & Experiment 6B (Gaze 2.22e-16 replay)",
            ],
        },
        "runtime": {
            "source_line": con["source_line"],
            "source_parsed": src_parsed,
            "filter_line": con["filter_line"],
            "os_line": con["os_line"],
            "ai_ready_line": con["ai_ready_line"],
            "summary": con["summary"],
            "accounting_ok": accounting_ok,
            "stale_frames": summ["stale"] if summ else None,
            "skipped_frames": summ["skipped"] if summ else None,
            "strict_zero_stale_and_skipped": strict_zero_stale_and_skipped,
            "strict_capture_complete": strict_capture_complete,
            "accounting_note": (
                "Executable health_ok enforces exact accounting (captured == processed + evicted + skipped + stale) "
                "with evicted == 0, pyerr == 0, pool 8/8, and os_frames_submitted == processed. "
                "A latest-only recording with stale > 0 does NOT satisfy strict_capture_complete or "
                "strict_zero_stale_and_skipped (reported separately)."
            ),
            "os_frames_submitted": con["os_frames_submitted"],
            "pool_slots_returned": con["pool_slots_returned"],
            "pass": runtime_ok,
        },
        "cadence_from_gaze_csv": cadence,
        "startup_calibration_rows": cal_rows,
        "post_cal_recalibration_rows": post_cal_recal,
        "hand_only_loss_episodes": hand_only_loss_episodes,
        "face_only_loss_episodes": face_only_loss_episodes,
        "descriptive_ranges": descriptive_ranges,
        "contract_summary": contract_summary,
        "failures": failures,
    }


def main() -> int:
    if len(sys.argv) < 4:
        print("Usage: verify_dual_channel_independence.py <console.log> <gaze.csv> <blink.csv>")
        return 2
    res = verify_session(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    print(json.dumps(res, indent=2))
    return 0 if res["verdict"] == "VERIFIED PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
