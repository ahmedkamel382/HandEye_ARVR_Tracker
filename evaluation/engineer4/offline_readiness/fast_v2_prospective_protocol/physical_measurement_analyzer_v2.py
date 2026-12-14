"""Limited non-scoring bracketed descriptive diagnostic helper (v2 — Revision 02 & Option B Aligned).

STRICT GOVERNANCE BOUNDARY:
- Does NOT compete with or replace the frozen Revision 02 scorer (`score_fast_responsiveness_v2_candidate.py`).
- ALWAYS emits `formal_scoring_authorized = False`, `formal_fast_v2_verdict = "NOT_AUTHORIZED"`,
  `limited_descriptive_diagnostic_only = True`, and `complete_rev02_compatibility_established = False`.
- NEVER uses linear interpolation (strictly chronological sample-time brackets `[t_{i-1}, t_i]` only).
- NEVER defaults missing eligibility fields to `True` (all mandatory recorded eligibility fields are
  strictly required; missing ANY field fails closed).
- Implements all 5 exact Contract v1.1 Section 8.2 Decision #6 Option B replay criteria (`< 1e-12`
  STRICT per axis, `0` status mismatches, full-precision reporting, separate non-blocking `== 0.0`
  diagnostic, non-finite strictly invalid).
- Can also invoke read-only helper functions from the unchanged frozen Revision 02 scorer when present,
  without modifying the frozen scorer or enabling formal campaign scoring.
"""
from __future__ import annotations

import math
from pathlib import Path
import statistics

FORMAL_SCORING_AUTHORIZED = False

MANDATORY_ELIGIBILITY_FIELDS = (
    "frame_id",
    "t",
    "raw_x",
    "raw_y",
    "filt_x",
    "filt_y",
    "landmarks",
    "raw_tracking",
    "out_tracking",
    "gesture_state",
    "published",
    "status",
    "filter_generation",
    "reset_count",
)


def check_option_b_replay_gate(
    *,
    max_abs_err_x: float,
    max_abs_err_y: float,
    status_mismatches: int,
) -> dict:
    """Enforce all 5 unanimous Contract v1.1 Section 8.2 Decision #6 Option B replay criteria."""
    finite_ok = (
        isinstance(max_abs_err_x, (int, float))
        and not isinstance(max_abs_err_x, bool)
        and math.isfinite(float(max_abs_err_x))
        and float(max_abs_err_x) >= 0.0
        and isinstance(max_abs_err_y, (int, float))
        and not isinstance(max_abs_err_y, bool)
        and math.isfinite(float(max_abs_err_y))
        and float(max_abs_err_y) >= 0.0
    )
    mismatch_ok = type(status_mismatches) is int and status_mismatches == 0
    if not finite_ok:
        return {
            "option_b_replay_pass": False,
            "reason": "non_finite_or_invalid_replay_error",
            "max_abs_err_x": max_abs_err_x,
            "max_abs_err_y": max_abs_err_y,
            "status_mismatches": status_mismatches,
            "exact_zero_bit_equality_diagnostic": False,
        }
    ex = float(max_abs_err_x)
    ey = float(max_abs_err_y)
    # Criterion 1: STRICTLY < 1e-12 per axis (NOT <= 1e-12!)
    strict_tol_ok = (ex < 1e-12) and (ey < 1e-12)
    return {
        "option_b_replay_pass": bool(strict_tol_ok and mismatch_ok),
        "strict_lt_1e12_per_axis": strict_tol_ok,
        "zero_status_mismatches": mismatch_ok,
        "max_abs_err_x": ex,
        "max_abs_err_y": ey,
        "status_mismatches": status_mismatches,
        "exact_zero_bit_equality_diagnostic": bool(ex == 0.0 and ey == 0.0),
        "exact_zero_is_non_blocking": True,
        "non_finite_invalid": True,
    }


def check_row_mandatory_eligibility(row: dict) -> tuple[bool, list[str]]:
    """Verify mandatory recorded Revision 02 eligibility fields (NEVER defaults missing fields to True!)."""
    if not isinstance(row, dict):
        return False, ["row_not_dict"]
    missing = [k for k in MANDATORY_ELIGIBILITY_FIELDS if k not in row]
    if missing:
        return False, [f"missing_mandatory_field:{k}" for k in missing]

    reasons: list[str] = []
    if type(row["frame_id"]) is not int or row["frame_id"] < 0:
        reasons.append("invalid_frame_id")
    for k in ("t", "raw_x", "raw_y", "filt_x", "filt_y"):
        v = row[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            reasons.append(f"non_finite_{k}")
    if not reasons:
        if not (0.0 < float(row["raw_x"]) < 1.0 and 0.0 < float(row["raw_y"]) < 1.0):
            reasons.append("saturated_raw_coordinates")
    if row["landmarks"] != 42:
        reasons.append("landmarks_not_42")
    if row["raw_tracking"] != "Tracked" or row["out_tracking"] != "Tracked":
        reasons.append("tracking_state_not_tracked")
    if row["gesture_state"] != 0:
        reasons.append("gesture_not_neutral_0")
    if row["published"] is not True:
        reasons.append("not_published")
    if row["status"] != "Filtered":
        reasons.append("status_not_filtered")
    if row["filter_generation"] != 1:
        reasons.append("filter_generation_not_1")
    if row["reset_count"] != 0:
        reasons.append("reset_count_nonzero")
    return len(reasons) == 0, reasons


def _chronological_crossing_bracket(ts: list[float], xs: list[float], target: float, direction: int) -> tuple[float, float, int] | None:
    """Strictly chronological non-interpolated sample-time crossing bracket (t_{i-1}, t_i, idx)."""
    for i in range(1, len(ts)):
        x0, x1 = xs[i - 1], xs[i]
        if direction > 0 and x0 < target <= x1:
            return (ts[i - 1], ts[i], i)
        if direction < 0 and x0 > target >= x1:
            return (ts[i - 1], ts[i], i)
    return None


def _ols_slope(ts: list[float], xs: list[float]) -> float:
    n = len(ts)
    if n < 2:
        return 0.0
    mt = statistics.fmean(ts)
    mx = statistics.fmean(xs)
    denom = sum((t - mt) ** 2 for t in ts)
    return (sum((t - mt) * (x - mx) for t, x in zip(ts, xs)) / denom) if denom > 0.0 else 0.0


def diagnose_segment_non_interpolated(
    rows: list[dict],
    *,
    dep_window: tuple[float, float],
    arr_window: tuple[float, float],
    direction: int,
    is_synthetic_fixture: bool = False,
) -> dict:
    """Limited non-interpolated descriptive diagnostic ONLY — NEVER establishes complete Revision 02 compatibility."""
    if not rows:
        return {
            "formal_scoring_authorized": FORMAL_SCORING_AUTHORIZED,
            "formal_fast_v2_verdict": "NOT_AUTHORIZED",
            "limited_descriptive_diagnostic_only": True,
            "complete_rev02_compatibility_established": False,
            "diagnostic_checks_passed": False,
            "exclusions": ["EMPTY_TRACE"],
        }

    # Verify strict frame_id and timestamp continuity + mandatory eligibility on ALL rows in segment span
    seg_rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get("t"), (int, float)) and dep_window[0] <= float(r["t"]) <= arr_window[1]]
    exclusions: list[str] = []
    if len(seg_rows) < 10:
        exclusions.append("INSUFFICIENT_SEGMENT_ROWS")

    prev_fid = None
    prev_t = None
    max_gap_ms = 0.0
    elig_failures: list[str] = []
    for r in seg_rows:
        ok_e, r_reasons = check_row_mandatory_eligibility(r)
        if not ok_e:
            elig_failures.extend(r_reasons[:3])
            break
        fid = r["frame_id"]
        tv = float(r["t"])
        if prev_fid is not None and fid <= prev_fid:
            exclusions.append("FRAME_ID_CONTINUITY_VIOLATION")
            break
        if prev_t is not None:
            if tv <= prev_t:
                exclusions.append("TIMESTAMP_CONTINUITY_VIOLATION")
                break
            max_gap_ms = max(max_gap_ms, (tv - prev_t) * 1000.0)
        prev_fid, prev_t = fid, tv

    if elig_failures:
        exclusions.append(f"MANDATORY_ELIGIBILITY_FAILED:{elig_failures[0]}")
    if max_gap_ms > 100.0:
        exclusions.append("MAX_GAP_EXCEEDED_100MS")

    if exclusions:
        return {
            "formal_scoring_authorized": FORMAL_SCORING_AUTHORIZED,
            "formal_fast_v2_verdict": "NOT_AUTHORIZED",
            "limited_descriptive_diagnostic_only": True,
            "complete_rev02_compatibility_established": False,
            "is_synthetic_fixture": is_synthetic_fixture,
            "diagnostic_checks_passed": False,
            "exclusions": exclusions,
            "unverified_full_rev02_requirements": [
                "verified_cue_association_and_common_readiness_epoch",
                "automated_first_chronological_departure_and_first_qualifying_arrival",
                "full_session_original_order_option_b_replay",
                "fixed_3_recording_budget_campaign_scoring_via_frozen_scorer",
            ],
        }

    def _win_stats(w0: float, w1: float):
        w = [r for r in seg_rows if w0 <= r["t"] < w1]
        if len(w) < 25:
            return None, "sample_count_below_25"
        ts = [r["t"] for r in w]
        xs = [r["raw_x"] for r in w]
        ys = [r["raw_y"] for r in w]
        if (ts[0] - w0) * 1000.0 > 100.0 or (w1 - ts[-1]) * 1000.0 > 100.0:
            return None, "boundary_distance_exceeded_100ms"
        sd = statistics.pstdev(xs)
        sp = max(xs) - min(xs)
        sl = abs(_ols_slope(ts, xs))
        if sd > 0.010 or sp > 0.030 or sl > 0.005:
            return None, f"baseline_unstable(sd={sd:.5f},span={sp:.5f},slope={sl:.5f})"
        return {"mean_x": statistics.fmean(xs), "mean_y": statistics.fmean(ys), "pop_sd_x": sd}, None

    dep, dep_err = _win_stats(*dep_window)
    arr, arr_err = _win_stats(*arr_window)
    if dep_err or arr_err:
        exclusions.append(f"BASELINE_UNSTABLE_OR_UNDERSAMPLED:{dep_err or arr_err}")
        return {
            "formal_scoring_authorized": FORMAL_SCORING_AUTHORIZED,
            "formal_fast_v2_verdict": "NOT_AUTHORIZED",
            "limited_descriptive_diagnostic_only": True,
            "complete_rev02_compatibility_established": False,
            "diagnostic_checks_passed": False,
            "exclusions": exclusions,
        }

    a, b = dep["mean_x"], arr["mean_x"]
    amp = abs(b - a)
    dy = abs(arr["mean_y"] - dep["mean_y"])
    if amp < 0.15 or dy > 0.05:
        exclusions.append("AMPLITUDE_OR_VERTICAL_DRIFT_OUT_OF_BOUNDS")

    ts = [r["t"] for r in seg_rows]
    rxs = [r["raw_x"] for r in seg_rows]
    fxs = [r["filt_x"] for r in seg_rows]

    r10 = _chronological_crossing_bracket(ts, rxs, a + 0.10 * (b - a), direction)
    r50 = _chronological_crossing_bracket(ts, rxs, a + 0.50 * (b - a), direction)
    r90 = _chronological_crossing_bracket(ts, rxs, a + 0.90 * (b - a), direction)
    f50 = _chronological_crossing_bracket(ts, fxs, a + 0.50 * (b - a), direction)
    f90 = _chronological_crossing_bracket(ts, fxs, a + 0.90 * (b - a), direction)

    dur_bracket_ms = None
    transition_intervals = 0
    if r10 and r90:
        # Conservative bracket: wholly inside [150, 800] ms
        dur_lo_ms = max(0.0, (r90[0] - r10[1]) * 1000.0)
        dur_hi_ms = (r90[1] - r10[0]) * 1000.0
        dur_bracket_ms = [round(dur_lo_ms, 4), round(dur_hi_ms, 4)]
        transition_intervals = r90[2] - r10[2]
        if not (150.0 <= dur_lo_ms and dur_hi_ms <= 800.0 and transition_intervals >= 3):
            exclusions.append("RAW_10_90_DURATION_BRACKET_OUTSIDE_150_800MS_OR_LT_3_INTERVALS")
    else:
        exclusions.append("MISSING_RAW_CROSSING_BRACKET")

    lag_50_bracket_ms = [round(max(0.0, (f50[0] - r50[1]) * 1000.0), 4), round((f50[1] - r50[0]) * 1000.0, 4)] if (r50 and f50) else None
    lag_90_bracket_ms = [round(max(0.0, (f90[0] - r90[1]) * 1000.0), 4), round((f90[1] - r90[0]) * 1000.0, 4)] if (r90 and f90) else None

    if lag_50_bracket_ms is None or lag_50_bracket_ms[1] > 200.0:
        exclusions.append("LAG_50_UPPER_BOUND_EXCEEDED_200MS")
    if lag_90_bracket_ms is None or lag_90_bracket_ms[1] > 200.0:
        exclusions.append("LAG_90_UPPER_BOUND_EXCEEDED_200MS")

    # Separate raw and filtered bracketed settling entry with >= 500 ms continuous dwell
    half_band = min(max(0.05 * amp, 3.0 * arr["pop_sd_x"]), 0.10 * amp)

    def _find_settle_bracket(vals: list[float]) -> tuple[float, float] | None:
        for i in range(1, len(seg_rows)):
            if r90 and ts[i] < r90[0]:
                continue
            if abs(vals[i] - b) <= half_band:
                ok_dwell = False
                for j in range(i, len(seg_rows)):
                    if abs(vals[j] - b) > half_band:
                        break
                    if (ts[j] - ts[i]) * 1000.0 >= 500.0:
                        ok_dwell = True
                        break
                if ok_dwell:
                    return (ts[i - 1], ts[i])
        return None

    raw_settle = _find_settle_bracket(rxs)
    flt_settle = _find_settle_bracket(fxs)
    settling_lag_bracket_ms = (
        [round(max(0.0, (flt_settle[0] - raw_settle[1]) * 1000.0), 4), round((flt_settle[1] - raw_settle[0]) * 1000.0, 4)]
        if (raw_settle and flt_settle)
        else None
    )
    if settling_lag_bracket_ms is None or settling_lag_bracket_ms[1] > 250.0:
        exclusions.append("SETTLING_LAG_UPPER_BOUND_EXCEEDED_250MS")

    return {
        "formal_scoring_authorized": FORMAL_SCORING_AUTHORIZED,
        "formal_fast_v2_verdict": "NOT_AUTHORIZED",
        "limited_descriptive_diagnostic_only": True,
        "complete_rev02_compatibility_established": False,
        "is_synthetic_fixture": is_synthetic_fixture,
        "interpolation_used": False,
        "diagnostic_checks_passed": len(exclusions) == 0,
        "exclusions": exclusions,
        "amplitude_x": round(amp, 6),
        "vertical_drift_y": round(dy, 6),
        "max_gap_ms": round(max_gap_ms, 4),
        "raw_10_90_duration_bracket_ms": dur_bracket_ms,
        "transition_intervals": transition_intervals,
        "lag_50_bracket_ms": lag_50_bracket_ms,
        "lag_90_bracket_ms": lag_90_bracket_ms,
        "settling_lag_bracket_ms": settling_lag_bracket_ms,
        "unverified_full_rev02_requirements": [
            "verified_cue_association_and_common_readiness_epoch",
            "automated_first_chronological_departure_and_first_qualifying_arrival",
            "full_session_original_order_option_b_replay",
            "fixed_3_recording_budget_campaign_scoring_via_frozen_scorer",
        ],
    }
