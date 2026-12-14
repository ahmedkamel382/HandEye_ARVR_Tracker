"""Offline Contract Verifier for Experiment 6B — Physical Gaze Tracking Loss & Recovery.

Verifies the exact accepted Core + GazeNative + Hybrid Blink v2 + DSP contracts
(verified directly against integrated tree 0f6105bc: gaze_math.hpp, freshness_gate.hpp,
dsp_adapter.hpp, one_euro_filter.cpp, verify_gaze_recording.py, and real Experiment 4
gaze paired.csv schema):

Note on Gaze paired.csv schema:
- GazeNative leaves ModuleOut::tracking_state unset (std::nullopt), which import_vs_trace.py
  records as tracking_state="Unavailable" and uses published_tracking ("Tracked" vs "Lost")
  plus status ("Initialized", "Filtered", "ReinitializedAfterGap", "Lost") to record
  FreshnessGate output. Gaze has NO Held grace frames (Held == 0).
"""
import csv
import json
import math
from pathlib import Path
import sys

GAZE_MIN_CUTOFF = 0.8
GAZE_BETA = 6.0
GAZE_D_CUTOFF = 1.5
GAZE_MIN_DT = 1e-6
GAZE_RESET_GAP = 0.25
REPLAY_TOL = 1e-12
BASELINE_TOL = 1e-9
INV_TWO_PI = 1.0 / (2.0 * math.pi)


def _alpha(cutoff: float, dt: float) -> float:
    tau = INV_TWO_PI / cutoff
    return 1.0 / (1.0 + tau / dt)


def _low_pass(x: float, prev: float, a: float) -> float:
    return a * x + (1.0 - a) * prev


class ReplayOneEuro1D:
    def __init__(self, min_cutoff: float, beta: float, d_cutoff: float,
                 min_dt: float = GAZE_MIN_DT, reset_gap: float = GAZE_RESET_GAP):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.min_dt = min_dt
        self.reset_gap = reset_gap
        self.reset()

    def reset(self) -> None:
        self.has_state = False
        self.x_hat = 0.0
        self.dx_hat = 0.0
        self.t_prev = 0.0

    def update(self, raw: float, t: float) -> tuple[float, str]:
        x = min(1.0, max(0.0, raw))
        if not self.has_state:
            self.has_state = True
            self.x_hat = x
            self.dx_hat = 0.0
            self.t_prev = t
            return x, "Initialized"
        dt = t - self.t_prev
        if dt <= self.min_dt:
            raise ValueError(f"Non-increasing dt={dt}")
        if dt > self.reset_gap:
            self.x_hat = x
            self.dx_hat = 0.0
            self.t_prev = t
            return x, "ReinitializedAfterGap"
        dx = (x - self.x_hat) / dt
        a_d = _alpha(self.d_cutoff, dt)
        self.dx_hat = _low_pass(dx, self.dx_hat, a_d)
        cutoff = self.min_cutoff + self.beta * abs(self.dx_hat)
        a_x = _alpha(cutoff, dt)
        self.x_hat = _low_pass(x, self.x_hat, a_x)
        self.t_prev = t
        return self.x_hat, "Filtered"


def _parse_kv_line(line: str) -> dict[str, str]:
    return dict(part.split("=", 1) for part in line.split()[2:] if "=" in part)


def _fval(s: str | None) -> float:
    if s is None or s == "":
        return float("nan")
    return float(s)


def _r6(v: float) -> float | None:
    return round(v, 6) if math.isfinite(v) else None


def verify_session(
    recording_dir: Path,
    paired_csv: Path,
    gaze_csv: Path,
    blink_csv: Path,
    min_full_episodes: int = 2,
    min_episode_lost_frames: int = 10,
    vgr_result: dict | None = None,
) -> dict:
    failures: list[str] = []

    # 1. Recorder integrity
    complete_marker = (recording_dir / "COMPLETE").is_file()
    incomplete_marker = (recording_dir / "INCOMPLETE").exists()
    trace_path = recording_dir / "trace.txt"
    tr_lines = [ln.strip() for ln in trace_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    hdr = _parse_kv_line(tr_lines[0])
    ftr = _parse_kv_line(tr_lines[-1])

    with paired_csv.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    with gaze_csv.open("r", encoding="utf-8", newline="") as f:
        gaze_rows = list(csv.DictReader(f))
    with blink_csv.open("r", encoding="utf-8", newline="") as f:
        blink_rows = list(csv.DictReader(f))

    n = len(rows)
    fids = [int(r["frame_id"]) for r in rows]
    ts = [float(r["dsp_timestamp_seconds"]) for r in rows]
    fids_inc = all(fids[i] > fids[i - 1] for i in range(1, n)) if n > 1 else (n == 1)
    id_gaps = sum(fids[i] - fids[i - 1] - 1 for i in range(1, n)) if n > 1 else 0
    ts_inc = all(ts[i] > ts[i - 1] for i in range(1, n)) if n > 1 else (n == 1)
    gen_all_1 = all(int(r["filter_generation"]) == 1 for r in rows) if n > 0 else False

    rec_ok = (
        complete_marker
        and not incomplete_marker
        and hdr.get("version") == "2"
        and hdr.get("channel") == "gaze"
        and abs(float(hdr.get("min_cutoff", -1)) - GAZE_MIN_CUTOFF) < 1e-12
        and abs(float(hdr.get("beta", -1)) - GAZE_BETA) < 1e-12
        and abs(float(hdr.get("derivative_cutoff", -1)) - GAZE_D_CUTOFF) < 1e-12
        and ftr.get("complete") == "1"
        and int(ftr.get("overflow", -1)) == 0
        and int(ftr.get("config_changes", -1)) == 0
        and int(ftr.get("submitted", -1)) == int(ftr.get("attempted", -2)) == int(ftr.get("stored", -3)) == n > 0
        and fids_inc
        and ts_inc
        and gen_all_1
    )
    if not rec_ok:
        failures.append("Recorder or timestamp integrity check failed")

    # Diagnostic row & frame_id alignment
    diag_parity_ok = (
        len(gaze_rows) == n
        and len(blink_rows) == n
        and all(int(gaze_rows[i]["frame_id"]) == fids[i] and int(blink_rows[i]["frame_id"]) == fids[i] for i in range(n))
    )
    if not diag_parity_ok:
        failures.append(f"Diagnostic row/frame_id parity mismatch: paired={n}, gaze={len(gaze_rows)}, blink={len(blink_rows)}")

    if vgr_result is not None and not vgr_result.get("alignment_ok", False):
        failures.append(f"PR #4 verify_gaze_recording alignment failed: {vgr_result.get('mismatches')}")

    # Status / tracking counts
    status_counts: dict[str, int] = {}
    trk_counts: dict[str, int] = {}
    pub_trk_counts: dict[str, int] = {}
    mode_counts: dict[str, int] = {}
    for i, r in enumerate(rows):
        status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1
        trk_counts[r["tracking_state"]] = trk_counts.get(r["tracking_state"], 0) + 1
        pub_trk_counts[r["published_tracking"]] = pub_trk_counts.get(r["published_tracking"], 0) + 1
        if diag_parity_ok:
            m = blink_rows[i]["detector_mode"]
            mode_counts[m] = mode_counts.get(m, 0) + 1

    held_count = trk_counts.get("Held", 0) + pub_trk_counts.get("Held", 0) + status_counts.get("Held", 0)
    if held_count != 0:
        failures.append(f"Unexpected Held frames on gaze channel: {held_count} (gaze must transition immediately to Lost)")

    # 2. Independent mathematical replay (0.8, 6.0, 1.5) driven by published_tracking ("Tracked" vs "Lost")
    fx = ReplayOneEuro1D(GAZE_MIN_CUTOFF, GAZE_BETA, GAZE_D_CUTOFF)
    fy = ReplayOneEuro1D(GAZE_MIN_CUTOFF, GAZE_BETA, GAZE_D_CUTOFF)
    max_err_x = 0.0
    max_err_y = 0.0
    status_mismatches = 0
    tracked_replayed = 0
    lost_frames_total = 0

    for r in rows:
        ptrk = r["published_tracking"]
        st = r["status"]
        if ptrk == "Lost":
            lost_frames_total += 1
            fx.reset()
            fy.reset()
            if st != "Lost":
                status_mismatches += 1
        elif ptrk == "Tracked":
            t = float(r["dsp_timestamp_seconds"])
            rx, ry = float(r["raw_x"]), float(r["raw_y"])
            ox, sx = fx.update(rx, t)
            oy, sy = fy.update(ry, t)
            if sx != sy or sx != st:
                status_mismatches += 1
            max_err_x = max(max_err_x, abs(ox - float(r["filtered_x"])))
            max_err_y = max(max_err_y, abs(oy - float(r["filtered_y"])))
            tracked_replayed += 1
        else:
            status_mismatches += 1

    replay_pass = (
        tracked_replayed > 0
        and status_mismatches == 0
        and max_err_x <= REPLAY_TOL
        and max_err_y <= REPLAY_TOL
    )
    if not replay_pass:
        failures.append(
            f"Independent gaze replay failed: mismatches={status_mismatches}, max_err=({max_err_x}, {max_err_y})"
        )

    # 3. Startup calibration & initial acquisition
    first_tracked_idx = next((i for i, r in enumerate(rows) if r["published_tracking"] == "Tracked"), None)
    startup_calib_info = None
    initial_acq = None
    post_cal_id_gaps = 0
    if first_tracked_idx is None:
        failures.append("No Tracked gaze frames found in recording")
    else:
        post_cal_id_gaps = sum(fids[k] - fids[k - 1] - 1 for k in range(first_tracked_idx + 1, n))
        pre_rows = rows[:first_tracked_idx]
        pre_cal_frames = [i for i in range(first_tracked_idx) if int(rows[i]["state"]) == -1]
        pre_resets = sum(int(r["reset_count"]) for r in pre_rows)
        pre_published = sum(int(r["published"]) for r in pre_rows)
        cal_modes_ok = (
            diag_parity_ok
            and all(blink_rows[i]["detector_mode"] == "calibrating" for i in pre_cal_frames)
        )
        startup_calib_ok = (
            len(pre_cal_frames) >= 1
            and pre_resets == 0
            and pre_published == 0
            and cal_modes_ok
        )
        if not startup_calib_ok:
            failures.append(
                f"Startup calibration contract issue: cal_frames={len(pre_cal_frames)}, pre_resets={pre_resets}, pre_pub={pre_published}, cal_modes_ok={cal_modes_ok}"
            )
        startup_calib_info = {
            "pre_tracking_rows": first_tracked_idx,
            "calibration_state_minus1_rows": len(pre_cal_frames),
            "pre_resets": pre_resets,
            "pre_published": pre_published,
            "cal_modes_all_calibrating": cal_modes_ok,
            "pass": startup_calib_ok,
        }

        r0 = rows[first_tracked_idx]
        rx0, ry0 = float(r0["raw_x"]), float(r0["raw_y"])
        fx0, fy0 = float(r0["filtered_x"]), float(r0["filtered_y"])
        init_eq_raw = (r0["status"] == "Initialized" and fx0 == rx0 and fy0 == ry0 and int(r0["published"]) == 1)
        next_ok = (
            first_tracked_idx + 1 < n
            and (rows[first_tracked_idx + 1]["published_tracking"] != "Tracked"
                 or rows[first_tracked_idx + 1]["status"] == "Filtered")
        )
        init_mode = blink_rows[first_tracked_idx]["detector_mode"] if diag_parity_ok else None
        init_mode_ok = init_mode in ("hybrid_bs_ear", "hybrid_ear_only")
        if not init_eq_raw:
            failures.append(f"Initial post-calibration acquisition fid={fids[first_tracked_idx]} failed Initialized==raw")
        if not next_ok:
            failures.append("Frame after initial acquisition was Tracked but not Filtered")
        if not init_mode_ok:
            failures.append(f"Initial post-calibration blink detector_mode invalid: {init_mode!r}")

        initial_acq = {
            "row_index": first_tracked_idx,
            "frame_id": fids[first_tracked_idx],
            "t_s": round(ts[first_tracked_idx], 6),
            "status": r0["status"],
            "raw_xy": [rx0, ry0],
            "filtered_xy": [fx0, fy0],
            "init_equals_raw": init_eq_raw,
            "next_status": rows[first_tracked_idx + 1]["status"] if first_tracked_idx + 1 < n else None,
            "blink_detector_mode": init_mode,
            "base_ear_lr": [
                _r6(_fval(blink_rows[first_tracked_idx]["base_ear_l"])),
                _r6(_fval(blink_rows[first_tracked_idx]["base_ear_r"])),
            ] if diag_parity_ok else None,
        }

    # 4. Scan all post-calibration Lost segments
    full_episodes = []
    brief_losses = []
    trailing_loss = None
    post_cal_recalibration_rows = 0

    if first_tracked_idx is not None:
        for i in range(first_tracked_idx, n):
            if int(rows[i]["state"]) == -1 or (diag_parity_ok and blink_rows[i]["detector_mode"] == "calibrating"):
                post_cal_recalibration_rows += 1
        if post_cal_recalibration_rows > 0:
            failures.append(f"Unexpected post-calibration recalibration rows: {post_cal_recalibration_rows}")

        i = first_tracked_idx + 1
        ep_num = 0
        while i < n:
            if rows[i]["published_tracking"] != "Lost":
                i += 1
                continue
            start_i = i
            while i < n and rows[i]["published_tracking"] == "Lost":
                i += 1
            end_i = i - 1
            lost_len = end_i - start_i + 1
            pre_i = start_i - 1
            reacq_i = i if i < n else None

            if reacq_i is None:
                trailing_loss = {
                    "first_lost_frame_id": fids[start_i],
                    "last_lost_frame_id": fids[end_i],
                    "lost_frames": lost_len,
                }
                break

            r_pre = rows[pre_i]
            r_first_lost = rows[start_i]
            r_reacq = rows[reacq_i]

            immediate_lost_single_reset = (
                r_pre["published_tracking"] == "Tracked"
                and r_first_lost["published_tracking"] == "Lost"
                and r_first_lost["status"] == "Lost"
                and int(r_first_lost["published"]) == 0
                and int(r_first_lost["adapter_called"]) == 0
                and int(r_first_lost["dsp_called"]) == 0
                and int(r_first_lost["reset_count"]) == 1
                and r_first_lost["filtered_x"] == ""
                and r_first_lost["filtered_y"] == ""
            )
            subsequent_lost_clean = all(
                rows[k]["published_tracking"] == "Lost"
                and rows[k]["status"] == "Lost"
                and int(rows[k]["published"]) == 0
                and int(rows[k]["adapter_called"]) == 0
                and int(rows[k]["dsp_called"]) == 0
                and int(rows[k]["reset_count"]) == 0
                and rows[k]["filtered_x"] == ""
                and rows[k]["filtered_y"] == ""
                for k in range(start_i + 1, end_i + 1)
            )
            reacq_rx, reacq_ry = _fval(r_reacq["raw_x"]), _fval(r_reacq["raw_y"])
            reacq_fx, reacq_fy = _fval(r_reacq["filtered_x"]), _fval(r_reacq["filtered_y"])
            reacq_init_eq_raw = (
                r_reacq["published_tracking"] == "Tracked"
                and r_reacq["status"] == "Initialized"
                and int(r_reacq["published"]) == 1
                and int(r_reacq["adapter_called"]) == 1
                and int(r_reacq["dsp_called"]) == 1
                and int(r_reacq["reset_count"]) == 0
                and math.isfinite(reacq_rx)
                and math.isfinite(reacq_ry)
                and reacq_fx == reacq_rx
                and reacq_fy == reacq_ry
            )
            next_filtered_ok = (
                reacq_i + 1 >= n
                or rows[reacq_i + 1]["published_tracking"] != "Tracked"
                or rows[reacq_i + 1]["status"] == "Filtered"
            )

            diag_lost_clean = True
            blink_baseline_preserved = True
            reacq_blink_active = True
            pre_base_l = pre_base_r = reacq_base_l = reacq_base_r = float("nan")
            reacq_mode = None
            if diag_parity_ok:
                pre_base_l = _fval(blink_rows[pre_i]["base_ear_l"])
                pre_base_r = _fval(blink_rows[pre_i]["base_ear_r"])
                reacq_base_l = _fval(blink_rows[reacq_i]["base_ear_l"])
                reacq_base_r = _fval(blink_rows[reacq_i]["base_ear_r"])
                reacq_mode = blink_rows[reacq_i]["detector_mode"]

                diag_lost_clean = all(
                    int(gaze_rows[k]["detected"]) == 0
                    and int(gaze_rows[k]["state"]) == 0
                    and float(gaze_rows[k]["norm_x"]) == -1.0
                    and float(gaze_rows[k]["norm_y"]) == -1.0
                    and int(blink_rows[k]["detected"]) == 0
                    and int(blink_rows[k]["state"]) == 0
                    and blink_rows[k]["detector_mode"] == "invalid"
                    for k in range(start_i, end_i + 1)
                )
                lost_base_exact = all(
                    abs(_fval(blink_rows[k]["base_ear_l"]) - pre_base_l) <= BASELINE_TOL
                    and abs(_fval(blink_rows[k]["base_ear_r"]) - pre_base_r) <= BASELINE_TOL
                    for k in range(start_i, end_i + 1)
                )
                reacq_base_sane = (
                    abs(reacq_base_l - pre_base_l) <= 0.05
                    and abs(reacq_base_r - pre_base_r) <= 0.05
                )
                blink_baseline_preserved = lost_base_exact and reacq_base_sane
                reacq_blink_active = (
                    int(blink_rows[reacq_i]["detected"]) == 1
                    and int(blink_rows[reacq_i]["state"]) >= 0
                    and reacq_mode in ("hybrid_bs_ear", "hybrid_ear_only")
                )

            pre_rx, pre_ry = _fval(r_pre["raw_x"]), _fval(r_pre["raw_y"])
            pre_fx, pre_fy = _fval(r_pre["filtered_x"]), _fval(r_pre["filtered_y"])
            dx = reacq_fx - pre_fx if (math.isfinite(reacq_fx) and math.isfinite(pre_fx)) else float("nan")
            dy = reacq_fy - pre_fy if (math.isfinite(reacq_fy) and math.isfinite(pre_fy)) else float("nan")
            d2 = math.hypot(dx, dy) if (math.isfinite(dx) and math.isfinite(dy)) else float("nan")

            checks = {
                "immediate_lost_and_single_reset": immediate_lost_single_reset,
                "subsequent_lost_no_extra_resets_no_stale_pub": subsequent_lost_clean,
                "reacquired_initialized_equals_raw": reacq_init_eq_raw,
                "next_tracked_frame_filtered": next_filtered_ok,
                "diag_lost_invalid_and_sentinel": diag_lost_clean,
                "hybrid_blink_baseline_preserved_no_recalibration": blink_baseline_preserved,
                "reacquired_blink_mode_active": reacq_blink_active,
            }
            ep_pass = all(checks.values())
            ep_rec = {
                "pre_loss_frame_id": fids[pre_i],
                "pre_loss_t_s": round(ts[pre_i], 6),
                "pre_loss_raw_xy": [_r6(pre_rx), _r6(pre_ry)],
                "pre_loss_filtered_xy": [_r6(pre_fx), _r6(pre_fy)],
                "first_lost_frame_id": fids[start_i],
                "first_lost_t_s": round(ts[start_i], 6),
                "first_lost_reset_count": int(r_first_lost["reset_count"]),
                "last_lost_frame_id": fids[end_i],
                "total_lost_frames": lost_len,
                "occlusion_duration_s": round(ts[reacq_i] - ts[pre_i], 4),
                "reacquired_frame_id": fids[reacq_i],
                "reacquired_t_s": round(ts[reacq_i], 6),
                "reacquired_status": r_reacq["status"],
                "reacquired_raw_xy": [_r6(reacq_rx), _r6(reacq_ry)],
                "reacquired_filtered_xy": [_r6(reacq_fx), _r6(reacq_fy)],
                "reacquired_abs_err_xy": [
                    abs(reacq_fx - reacq_rx) if math.isfinite(reacq_fx) and math.isfinite(reacq_rx) else None,
                    abs(reacq_fy - reacq_ry) if math.isfinite(reacq_fy) and math.isfinite(reacq_ry) else None,
                ],
                "spatial_jump_dx": _r6(dx),
                "spatial_jump_dy": _r6(dy),
                "spatial_jump_2d": _r6(d2),
                "next_frame_status": rows[reacq_i + 1]["status"] if reacq_i + 1 < n else None,
                "pre_loss_base_ear_lr": [_r6(pre_base_l), _r6(pre_base_r)],
                "reacquired_base_ear_lr": [_r6(reacq_base_l), _r6(reacq_base_r)],
                "reacquired_blink_mode": reacq_mode,
                "checks": checks,
                "episode_pass": ep_pass,
            }

            if lost_len >= min_episode_lost_frames:
                ep_num += 1
                ep_rec["episode_index"] = ep_num
                full_episodes.append(ep_rec)
                if not ep_pass:
                    failures.append(
                        f"Full gaze loss episode #{ep_num} (fid {fids[start_i]}..{fids[end_i]}) failed: {[k for k, v in checks.items() if not v]}"
                    )
            else:
                brief_losses.append(ep_rec)
                if not ep_pass:
                    failures.append(
                        f"Brief gaze loss flicker (fid {fids[start_i]}..{fids[end_i]}) failed: {[k for k, v in checks.items() if not v]}"
                    )

    if len(full_episodes) < min_full_episodes:
        failures.append(
            f"Expected >= {min_full_episodes} full gaze loss/recovery episodes (>={min_episode_lost_frames} Lost frames), found {len(full_episodes)}"
        )

    all_eps = full_episodes + brief_losses
    contract_summary = {
        "fresh_gaze_tracking_initialized_and_filtered": bool(initial_acq and initial_acq["init_equals_raw"] and replay_pass),
        "immediate_lost_zero_held_frames": (held_count == 0 and len(full_episodes) >= min_full_episodes and all(e["checks"]["immediate_lost_and_single_reset"] for e in all_eps)),
        "single_dsp_reset_no_repeated_resets_no_stale_pub": (len(full_episodes) >= min_full_episodes and all(e["checks"]["immediate_lost_and_single_reset"] and e["checks"]["subsequent_lost_no_extra_resets_no_stale_pub"] for e in all_eps)),
        "reacquired_initializes_equals_raw_and_resumes_filtered": (len(full_episodes) >= min_full_episodes and all(e["checks"]["reacquired_initialized_equals_raw"] and e["checks"]["next_tracked_frame_filtered"] for e in all_eps)),
        "hybrid_blink_v2_baseline_preserved_no_recalibration": (post_cal_recalibration_rows == 0 and len(full_episodes) >= min_full_episodes and all(e["checks"]["hybrid_blink_baseline_preserved_no_recalibration"] and e["checks"]["reacquired_blink_mode_active"] for e in all_eps)),
        "independent_math_replay_pass": replay_pass,
        "diagnostic_alignment_timestamps_and_recorder_integrity": bool(rec_ok and diag_parity_ok and (vgr_result is None or vgr_result.get("alignment_ok", False))),
    }

    verdict = "VERIFIED PASS" if (not failures and all(contract_summary.values())) else "VERIFIED FAIL"
    return {
        "verdict": verdict,
        "recorder_integrity": {
            "pass": rec_ok,
            "complete_marker": complete_marker,
            "incomplete_marker": incomplete_marker,
            "header": tr_lines[0],
            "footer": tr_lines[-1],
            "total_rows": n,
            "frame_ids_strictly_increasing": fids_inc,
            "id_gaps_total": id_gaps,
            "post_cal_id_gaps": post_cal_id_gaps,
            "timestamps_strictly_increasing": ts_inc,
            "filter_generation_all_1": gen_all_1,
        },
        "diagnostic_alignment": {
            "paired_rows": n,
            "gaze_csv_rows": len(gaze_rows),
            "blink_csv_rows": len(blink_rows),
            "row_and_frame_id_parity": diag_parity_ok,
            "verify_gaze_recording_alignment_ok": None if vgr_result is None else bool(vgr_result.get("alignment_ok", False)),
        },
        "counts": {
            "status": status_counts,
            "tracking_state": trk_counts,
            "published_tracking": pub_trk_counts,
            "blink_detector_mode": mode_counts,
            "held_frames_total": held_count,
            "post_cal_recalibration_rows": post_cal_recalibration_rows,
        },
        "independent_replay": {
            "params": [GAZE_MIN_CUTOFF, GAZE_BETA, GAZE_D_CUTOFF],
            "tracked_frames": tracked_replayed,
            "lost_frames": lost_frames_total,
            "status_mismatches": status_mismatches,
            "max_abs_err_x": max_err_x,
            "max_abs_err_y": max_err_y,
            "pass": replay_pass,
        },
        "startup_calibration": startup_calib_info,
        "initial_acquisition": initial_acq,
        "full_loss_recovery_episodes": full_episodes,
        "brief_loss_flickers": brief_losses,
        "trailing_loss": trailing_loss,
        "contract_summary": contract_summary,
        "failures": failures,
    }


def main() -> int:
    if len(sys.argv) < 5:
        print("Usage: verify_gaze_loss_recovery.py <recording_dir> <paired.csv> <gaze.csv> <blink.csv>")
        return 2
    res = verify_session(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
    print(json.dumps(res, indent=2))
    return 0 if res["verdict"] == "VERIFIED PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
