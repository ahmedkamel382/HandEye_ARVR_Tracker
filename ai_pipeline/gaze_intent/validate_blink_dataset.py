"""Post-Recording QA Validator for ``blink_collector_v2`` Teammate Datasets.

Validates one or more session CSVs immediately after recording so corrupted headers,
placeholder ``subject_01`` IDs, NaN/out-of-range blendshapes, non-monotonic timestamps,
low FPS, physiological baseline errors, insufficient cue counts, or swapped Left/Right
eye polarity are caught before datasets enter Leave-One-Subject-Out training.

Usage:
    python ai_pipeline/gaze_intent/validate_blink_dataset.py path/to/blink_v2_ahmed_*.csv
    python ai_pipeline/gaze_intent/validate_blink_dataset.py --dir ai_pipeline/gaze_intent/datasets
"""

from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import json
import math
import os
import statistics
import sys
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from wink_data_collector import (  # noqa: E402
    BLINK_COLLECTOR_HEADER,
    BLINK_COLLECTOR_SCHEMA_VERSION,
    HARD_NEGATIVE_PHASES,
    VALID_CUE_LABELS,
    VALID_CUE_PHASES,
    VALID_HYBRID_STATES,
    meta_sidecar_path,
    sanitize_subject_id,
)

NUMERIC_FLOAT_COLUMNS: Tuple[str, ...] = (
    "capture_s",
    "raw_ear_l",
    "raw_ear_r",
    "base_ear_l",
    "base_ear_r",
    "norm_ear_l",
    "norm_ear_r",
    "bs_blink_l",
    "bs_blink_r",
    "bs_lookdown_l",
    "bs_lookdown_r",
    "bs_squint_l",
    "bs_squint_r",
    "bs_wide_l",
    "bs_wide_r",
    "sx",
    "sy",
    "head_pitch_deg",
    "head_yaw_deg",
    "head_roll_deg",
)

BLENDSHAPE_COLUMNS: Tuple[str, ...] = (
    "bs_blink_l",
    "bs_blink_r",
    "bs_lookdown_l",
    "bs_lookdown_r",
    "bs_squint_l",
    "bs_squint_r",
    "bs_wide_l",
    "bs_wide_r",
)

BASE_EAR_MIN = 0.13
BASE_EAR_MAX = 0.55
BASE_EAR_MAX_REL_ASYM = 0.30
POLARITY_MIN_WINK_DIFF = 0.15
POLARITY_MIN_ADJUSTED_WINK_DIFF = 0.08
POLARITY_MIN_NEAR_WINK_ASYM = 0.15
CLOSURE_MIN_BLINK_MEDIAN = 0.35


@dataclass
class ValidationReport:
    path: str
    passed: bool
    subject_id: str = ""
    session_id: str = ""
    total_rows: int = 0
    duration_s: float = 0.0
    effective_fps: float = 0.0
    max_gap_s: float = 0.0
    large_gaps_count: int = 0
    equal_capture_s_count: int = 0
    class_counts: Dict[str, int] = field(default_factory=dict)
    hard_negative_counts: Dict[str, int] = field(default_factory=dict)
    median_left_wink_bs_diff: Optional[float] = None
    median_right_wink_bs_diff: Optional[float] = None
    median_left_wink_bs_diff_adj: Optional[float] = None
    median_right_wink_bs_diff_adj: Optional[float] = None
    median_left_wink_near_asym: Optional[float] = None
    median_right_wink_near_asym: Optional[float] = None
    median_closure_min_bs: Optional[float] = None
    base_ear_l_median: Optional[float] = None
    base_ear_r_median: Optional[float] = None
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    hints: List[str] = field(default_factory=list)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_csv_file(
    csv_path: str,
    *,
    min_wink_frames: int = 150,
    min_closure_frames: int = 150,
    min_neutral_frames: int = 600,
    min_fps: float = 15.0,
    max_gap_s: float = 0.5,
    allow_default_subject: bool = False,
) -> ValidationReport:
    """Run all schema, signal, timing, baseline, and eye-polarity checks on one CSV."""
    abs_path = os.path.abspath(csv_path)
    rep = ValidationReport(path=abs_path, passed=False)

    if not os.path.isfile(abs_path):
        rep.errors.append(f"File not found: {abs_path}")
        return rep
    if os.path.getsize(abs_path) == 0:
        rep.errors.append("CSV file is empty (0 bytes).")
        return rep

    with open(abs_path, mode="r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = tuple(next(reader, ()))
        if header != BLINK_COLLECTOR_HEADER:
            rep.errors.append(
                f"Header mismatch: expected {len(BLINK_COLLECTOR_HEADER)} columns "
                f"({BLINK_COLLECTOR_SCHEMA_VERSION}), found {len(header)} columns."
            )
            rep.hints.append(
                "Record using ai_pipeline/gaze_intent/wink_data_collector.py (blink_collector_v2); "
                "legacy blink_dataset.csv files are incompatible."
            )
            return rep

        col_idx = {name: i for i, name in enumerate(header)}
        subjects = set()
        sessions = set()
        prev_ts_ms: Optional[int] = None
        prev_cap_s: Optional[float] = None
        first_cap_s: Optional[float] = None
        last_cap_s: Optional[float] = None
        non_monotonic_ts = 0
        backward_cap = 0
        equal_cap = 0
        max_dt = 0.0
        large_gaps = 0

        class_counts: Dict[int, int] = {-1: 0, 0: 0, 1: 0, 2: 0, 3: 0}
        hn_counts: Dict[str, int] = {p: 0 for p in HARD_NEGATIVE_PHASES}

        base_ear_ls: List[float] = []
        base_ear_rs: List[float] = []
        neutral_bs_ls: List[float] = []
        neutral_bs_rs: List[float] = []
        lw_diffs: List[float] = []
        rw_diffs: List[float] = []
        lw_near_asyms: List[float] = []
        rw_near_asyms: List[float] = []
        cl_mins: List[float] = []

        bad_width = 0
        bad_schema = 0
        bad_numeric = 0
        bad_bs_range = 0
        bad_enums = 0

        for row_num, row in enumerate(reader, start=2):
            rep.total_rows += 1
            if len(row) != len(BLINK_COLLECTOR_HEADER):
                bad_width += 1
                if bad_width <= 3:
                    rep.errors.append(f"Row {row_num}: width {len(row)} != {len(BLINK_COLLECTOR_HEADER)}")
                continue

            if row[col_idx["schema_version"]] != BLINK_COLLECTOR_SCHEMA_VERSION:
                bad_schema += 1
                if bad_schema <= 3:
                    rep.errors.append(
                        f"Row {row_num}: schema_version={row[col_idx['schema_version']]!r} "
                        f"!= {BLINK_COLLECTOR_SCHEMA_VERSION!r}"
                    )

            subj = row[col_idx["subject_id"]].strip()
            sess = row[col_idx["session_id"]].strip()
            subjects.add(subj)
            sessions.add(sess)

            # Parse integer fields
            try:
                frame_id = int(row[col_idx["frame_id"]])
                ts_ms = int(row[col_idx["ts_ms"]])
                detected = int(row[col_idx["detected"]])
                cue_label = int(row[col_idx["cue_label"]])
                hybrid_state = int(row[col_idx["hybrid_state"]])
            except ValueError:
                bad_numeric += 1
                if bad_numeric <= 3:
                    rep.errors.append(f"Row {row_num}: invalid integer field")
                continue

            cue_phase = row[col_idx["cue_phase"]].strip()
            if (
                frame_id < 0
                or ts_ms < 0
                or detected not in (0, 1)
                or cue_label not in VALID_CUE_LABELS
                or cue_phase not in VALID_CUE_PHASES
                or hybrid_state not in VALID_HYBRID_STATES
            ):
                bad_enums += 1
                if bad_enums <= 3:
                    rep.errors.append(
                        f"Row {row_num}: invalid enum/bounds (detected={detected}, "
                        f"cue_label={cue_label}, cue_phase={cue_phase!r}, hybrid_state={hybrid_state})"
                    )
                continue

            # Parse all float columns
            fvals: Dict[str, float] = {}
            row_bad_float = False
            for cname in NUMERIC_FLOAT_COLUMNS:
                try:
                    fv = float(row[col_idx[cname]])
                except ValueError:
                    row_bad_float = True
                    break
                if not math.isfinite(fv):
                    row_bad_float = True
                    break
                fvals[cname] = fv
            if row_bad_float:
                bad_numeric += 1
                if bad_numeric <= 3:
                    rep.errors.append(f"Row {row_num}: non-finite or unparseable float value")
                continue

            # Blendshape [0, 1] check
            row_bad_bs = False
            for bname in BLENDSHAPE_COLUMNS:
                bv = fvals[bname]
                if bv < 0.0 or bv > 1.0:
                    row_bad_bs = True
                    break
            if row_bad_bs:
                bad_bs_range += 1
                if bad_bs_range <= 3:
                    rep.errors.append(f"Row {row_num}: blendshape out of [0.0, 1.0]")
                continue

            # Monotonic timing checks
            cap_s = fvals["capture_s"]
            if prev_ts_ms is not None and ts_ms <= prev_ts_ms:
                non_monotonic_ts += 1
            if prev_cap_s is not None:
                dt = cap_s - prev_cap_s
                if dt < 0.0:
                    backward_cap += 1
                elif dt == 0.0:
                    equal_cap += 1
                else:
                    if dt > max_dt:
                        max_dt = dt
                    if dt > max_gap_s:
                        large_gaps += 1
            if first_cap_s is None:
                first_cap_s = cap_s
            last_cap_s = cap_s
            prev_ts_ms = ts_ms
            prev_cap_s = cap_s

            class_counts[cue_label] = class_counts.get(cue_label, 0) + 1
            if cue_phase in hn_counts:
                hn_counts[cue_phase] += 1

            base_ear_ls.append(fvals["base_ear_l"])
            base_ear_rs.append(fvals["base_ear_r"])

            if cue_phase == "neutral":
                neutral_bs_ls.append(fvals["bs_blink_l"])
                neutral_bs_rs.append(fvals["bs_blink_r"])
            elif cue_phase == "active_left_wink":
                lw_diffs.append(fvals["bs_blink_l"] - fvals["bs_blink_r"])
                lw_near_asyms.append(fvals["norm_ear_r"] - fvals["norm_ear_l"])
            elif cue_phase == "active_right_wink":
                rw_diffs.append(fvals["bs_blink_r"] - fvals["bs_blink_l"])
                rw_near_asyms.append(fvals["norm_ear_l"] - fvals["norm_ear_r"])
            elif cue_phase == "active_closure":
                cl_mins.append(min(fvals["bs_blink_l"], fvals["bs_blink_r"]))

    if bad_width > 3:
        rep.errors.append(f"Total row-width mismatches: {bad_width}")
    if bad_schema > 3:
        rep.errors.append(f"Total schema_version mismatches: {bad_schema}")
    if bad_numeric > 3:
        rep.errors.append(f"Total non-finite/numeric errors: {bad_numeric}")
    if bad_bs_range > 3:
        rep.errors.append(f"Total out-of-range blendshape rows: {bad_bs_range}")
    if bad_enums > 3:
        rep.errors.append(f"Total invalid enum/range rows: {bad_enums}")

    if rep.total_rows == 0:
        rep.errors.append("CSV has header only (0 data rows).")
        return rep

    # Subject & session checks
    if len(subjects) != 1:
        rep.errors.append(f"Expected exactly 1 subject_id per session file, found {sorted(subjects)!r}")
    else:
        only_subj = next(iter(subjects))
        rep.subject_id = only_subj
        try:
            sanitize_subject_id(only_subj)
        except ValueError as exc:
            rep.errors.append(str(exc))
        if only_subj.lower() == "subject_01" and not allow_default_subject:
            rep.errors.append("Placeholder subject_id 'subject_01' is rejected (breaks LOSO subject grouping).")
            rep.hints.append("Re-run collector with --subject-id <your_name> (e.g. --subject-id karim).")

    if len(sessions) != 1 or not next(iter(sessions)):
        rep.errors.append(f"Expected exactly 1 non-empty session_id per file, found {sorted(sessions)!r}")
    else:
        rep.session_id = next(iter(sessions))

    # Timing & FPS checks
    rep.equal_capture_s_count = equal_cap
    if non_monotonic_ts > 0:
        rep.errors.append(f"Non-monotonic ts_ms detected on {non_monotonic_ts} transitions.")
    if backward_cap > 0:
        rep.errors.append(f"Backward capture_s (dt < 0.0) detected on {backward_cap} transitions.")
    if equal_cap > 0:
        if backward_cap == 0 and non_monotonic_ts == 0:
            rep.warnings.append(
                f"Equal consecutive capture_s (dt == 0.0) detected on {equal_cap} transition(s) "
                f"while ts_ms remained strictly increasing (legacy Windows time.monotonic() tick collision)."
            )
        else:
            rep.errors.append(
                f"Non-monotonic capture_s (dt == 0.0) detected on {equal_cap} transitions alongside timestamp errors."
            )

    duration_s = (
        (last_cap_s - first_cap_s)
        if (first_cap_s is not None and last_cap_s is not None and last_cap_s > first_cap_s)
        else 0.0
    )
    eff_fps = ((rep.total_rows - 1) / duration_s) if (rep.total_rows > 1 and duration_s > 0.0) else 0.0
    rep.duration_s = round(duration_s, 3)
    rep.effective_fps = round(eff_fps, 2)
    rep.max_gap_s = round(max_dt, 4)
    rep.large_gaps_count = large_gaps

    if eff_fps < min_fps:
        rep.errors.append(f"Effective FPS {eff_fps:.2f} Hz < minimum {min_fps:.1f} Hz.")
        rep.hints.append("Close heavy background apps / improve room lighting so camera delivers >= 15–30 FPS.")
    if large_gaps > 0:
        rep.warnings.append(
            f"Detected {large_gaps} timestamp gap(s) > {max_gap_s:.2f} s (max gap {max_dt:.3f} s); "
            f"may reflect temporary face loss or pause."
        )

    # Physiological baseline EAR sanity
    if base_ear_ls and base_ear_rs:
        med_bl = statistics.median(base_ear_ls)
        med_br = statistics.median(base_ear_rs)
        rep.base_ear_l_median = round(med_bl, 5)
        rep.base_ear_r_median = round(med_br, 5)
        if not (BASE_EAR_MIN <= med_bl <= BASE_EAR_MAX) or not (BASE_EAR_MIN <= med_br <= BASE_EAR_MAX):
            rep.errors.append(
                f"Baseline EAR out of physiological range [{BASE_EAR_MIN}, {BASE_EAR_MAX}]: "
                f"L={med_bl:.4f}, R={med_br:.4f}."
            )
            rep.hints.append("Look straight at the camera with eyes relaxed and open during startup calibration (press 'r' to recalibrate).")
        max_b = max(med_bl, med_br)
        rel_asym = abs(med_bl - med_br) / max_b if max_b > 0.0 else 1.0
        if rel_asym >= BASE_EAR_MAX_REL_ASYM:
            rep.errors.append(
                f"Baseline EAR bilateral asymmetry {rel_asym:.3f} >= {BASE_EAR_MAX_REL_ASYM:.2f} "
                f"(L={med_bl:.4f}, R={med_br:.4f})."
            )
            rep.hints.append("Avoid squinting or turning head sideways during startup calibration.")

    # Class & hard-negative counts
    rep.class_counts = {str(k): v for k, v in sorted(class_counts.items())}
    rep.hard_negative_counts = dict(hn_counts)

    if class_counts[0] < min_neutral_frames:
        rep.errors.append(f"Insufficient neutral/negative frames (label 0): {class_counts[0]} < {min_neutral_frames}.")
    if class_counts[1] < min_wink_frames:
        rep.errors.append(f"Insufficient left wink frames (label 1): {class_counts[1]} < {min_wink_frames}.")
    if class_counts[2] < min_wink_frames:
        rep.errors.append(f"Insufficient right wink frames (label 2): {class_counts[2]} < {min_wink_frames}.")
    if class_counts[3] < min_closure_frames:
        rep.errors.append(f"Insufficient sustained closure frames (label 3): {class_counts[3]} < {min_closure_frames}.")

    missing_hn = [p for p, c in hn_counts.items() if c == 0]
    if missing_hn:
        rep.warnings.append(f"Missing hard-negative phase(s) (0 frames): {', '.join(missing_hn)}")

    # Eye-polarity & closure signal checks
    rest_bs_diff = (
        (statistics.median(neutral_bs_ls) - statistics.median(neutral_bs_rs))
        if (neutral_bs_ls and neutral_bs_rs)
        else 0.0
    )
    if lw_diffs:
        med_lw = statistics.median(lw_diffs)
        med_lw_adj = med_lw - rest_bs_diff
        med_lw_near = statistics.median(lw_near_asyms) if lw_near_asyms else 0.0
        rep.median_left_wink_bs_diff = round(med_lw, 4)
        rep.median_left_wink_bs_diff_adj = round(med_lw_adj, 4)
        rep.median_left_wink_near_asym = round(med_lw_near, 4)
        if med_lw < POLARITY_MIN_WINK_DIFF:
            if (
                med_lw > 0.0
                and med_lw_adj >= POLARITY_MIN_ADJUSTED_WINK_DIFF
                and med_lw_near >= POLARITY_MIN_NEAR_WINK_ASYM
            ):
                rep.warnings.append(
                    f"Left wink raw bs_diff={med_lw:+.4f} < {POLARITY_MIN_WINK_DIFF:.2f}, "
                    f"accepted via resting-baseline & EAR compensation "
                    f"(adj_bs_diff={med_lw_adj:+.4f}, norm_ear_asym={med_lw_near:+.4f}, "
                    f"resting_bs_offset={rest_bs_diff:+.4f})."
                )
            else:
                rep.errors.append(
                    f"Left wink polarity/signal failed: median(bs_blink_l - bs_blink_r)={med_lw:+.4f} "
                    f"< {POLARITY_MIN_WINK_DIFF:.2f} "
                    f"(adj={med_lw_adj:+.4f}, norm_ear_asym={med_lw_near:+.4f})."
                )
                rep.hints.append(
                    "Possible swapped left/right eye polarity, camera mirror mismatch (try --no-mirror if camera "
                    "pre-mirrors), or wrong eye winked during LEFT WINK."
                )
    if rw_diffs:
        med_rw = statistics.median(rw_diffs)
        med_rw_adj = med_rw + rest_bs_diff
        med_rw_near = statistics.median(rw_near_asyms) if rw_near_asyms else 0.0
        rep.median_right_wink_bs_diff = round(med_rw, 4)
        rep.median_right_wink_bs_diff_adj = round(med_rw_adj, 4)
        rep.median_right_wink_near_asym = round(med_rw_near, 4)
        if med_rw < POLARITY_MIN_WINK_DIFF:
            if (
                med_rw > 0.0
                and med_rw_adj >= POLARITY_MIN_ADJUSTED_WINK_DIFF
                and med_rw_near >= POLARITY_MIN_NEAR_WINK_ASYM
            ):
                rep.warnings.append(
                    f"Right wink raw bs_diff={med_rw:+.4f} < {POLARITY_MIN_WINK_DIFF:.2f}, "
                    f"accepted via resting-baseline & EAR compensation "
                    f"(adj_bs_diff={med_rw_adj:+.4f}, norm_ear_asym={med_rw_near:+.4f}, "
                    f"resting_bs_offset={rest_bs_diff:+.4f})."
                )
            else:
                rep.errors.append(
                    f"Right wink polarity/signal failed: median(bs_blink_r - bs_blink_l)={med_rw:+.4f} "
                    f"< {POLARITY_MIN_WINK_DIFF:.2f} "
                    f"(adj={med_rw_adj:+.4f}, norm_ear_asym={med_rw_near:+.4f})."
                )
                rep.hints.append(
                    "Possible swapped left/right eye polarity, camera mirror mismatch (try --no-mirror if camera "
                    "pre-mirrors), or wrong eye winked during RIGHT WINK."
                )
    if cl_mins:
        med_cl = statistics.median(cl_mins)
        rep.median_closure_min_bs = round(med_cl, 4)
        if med_cl < CLOSURE_MIN_BLINK_MEDIAN:
            rep.errors.append(
                f"Sustained closure signal weak: median(min(bs_blink_l, bs_blink_r))={med_cl:.4f} "
                f"< {CLOSURE_MIN_BLINK_MEDIAN:.2f}."
            )
            rep.hints.append("Keep both eyes firmly closed during the CLOSURE cue; check lighting/glasses glare.")

    # Optional companion sidecar integrity check
    mpath = meta_sidecar_path(abs_path)
    if os.path.isfile(mpath):
        try:
            meta = json.loads(open(mpath, "r", encoding="utf-8").read())
            expected_sha = meta.get("csv_sha256")
            if expected_sha:
                actual_sha = _sha256_file(abs_path)
                if actual_sha.lower() != str(expected_sha).lower():
                    rep.errors.append(
                        f"Metadata sidecar csv_sha256 mismatch: expected {expected_sha[:12]}..., got {actual_sha[:12]}..."
                    )
            if meta.get("guided_mode") is True and meta.get("guided_completed_all") is False:
                cue_counts = meta.get("cue_counts")
                completed_cues = (
                    sum(int(v) for v in cue_counts.values())
                    if isinstance(cue_counts, dict)
                    else None
                )
                cues_note = f", {completed_cues} cues completed" if completed_cues is not None else ""
                rep.warnings.append(
                    f"Guided session ended early (guided_completed_all=false{cues_note}); "
                    f"retained as partial session since minimum class counts are checked separately."
                )
        except Exception as exc:
            rep.warnings.append(f"Could not parse metadata sidecar {os.path.basename(mpath)}: {exc}")
    else:
        rep.warnings.append("No companion *_meta.json sidecar found next to CSV.")

    rep.passed = len(rep.errors) == 0
    return rep


def discover_csv_paths(paths: Sequence[str], directory: Optional[str] = None) -> List[str]:
    found: List[str] = []
    for p in paths:
        if any(ch in p for ch in "*?[]"):
            found.extend(sorted(glob.glob(p)))
        else:
            found.append(p)
    if directory:
        abs_dir = os.path.abspath(directory)
        if os.path.isdir(abs_dir):
            for name in sorted(os.listdir(abs_dir)):
                if name.lower().endswith(".csv") and name.lower().startswith("blink_v2_"):
                    found.append(os.path.join(abs_dir, name))
    # Deduplicate preserving order
    seen = set()
    unique: List[str] = []
    for p in found:
        ap = os.path.abspath(p)
        if ap not in seen:
            seen.add(ap)
            unique.append(ap)
    return unique


def format_summary_table(reports: Sequence[ValidationReport]) -> str:
    lines: List[str] = []
    header = (
        f"{'STATUS':6s} | {'SUBJECT':12s} | {'ROWS':6s} | {'FPS':5s} | "
        f"{'C0/C1/C2/C3':21s} | {'LW_d':6s} | {'RW_d':6s} | {'CL_m':5s} | FILE"
    )
    lines.append(header)
    lines.append("-" * len(header))
    for r in reports:
        st = "PASS" if r.passed else "FAIL"
        c = r.class_counts
        cnt_str = f"{c.get('0',0)}/{c.get('1',0)}/{c.get('2',0)}/{c.get('3',0)}"
        lw = f"{r.median_left_wink_bs_diff:+.2f}" if r.median_left_wink_bs_diff is not None else "  n/a"
        rw = f"{r.median_right_wink_bs_diff:+.2f}" if r.median_right_wink_bs_diff is not None else "  n/a"
        cl = f"{r.median_closure_min_bs:.2f}" if r.median_closure_min_bs is not None else " n/a"
        lines.append(
            f"{st:6s} | {(r.subject_id or '-'):12s} | {r.total_rows:6d} | {r.effective_fps:5.1f} | "
            f"{cnt_str:21s} | {lw:6s} | {rw:6s} | {cl:5s} | {os.path.basename(r.path)}"
        )
        for err in r.errors:
            lines.append(f"   [ERROR] {err}")
        for warn in r.warnings:
            lines.append(f"   [WARN ] {warn}")
        for hint in r.hints:
            lines.append(f"   [HINT ] {hint}")
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Validate blink_collector_v2 teammate recording CSVs.")
    ap.add_argument("csv_paths", nargs="*", help="One or more blink_v2 CSV paths (supports globs).")
    ap.add_argument("--dir", dest="directory", default=None, help="Directory to scan for blink_v2_*.csv files.")
    ap.add_argument("--min-wink-frames", type=int, default=150, help="Minimum active frames each for left & right wink.")
    ap.add_argument("--min-closure-frames", type=int, default=150, help="Minimum active frames for sustained closure.")
    ap.add_argument("--min-neutral-frames", type=int, default=600, help="Minimum neutral/hard-negative frames (label 0).")
    ap.add_argument("--min-fps", type=float, default=15.0, help="Minimum effective recording FPS.")
    ap.add_argument("--max-gap-s", type=float, default=0.5, help="Timestamp gap warning threshold in seconds.")
    ap.add_argument("--allow-default-subject", action="store_true", help="Allow placeholder subject_id='subject_01'.")
    ap.add_argument("--json-out", default=None, help="Optional JSON summary output path.")
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    targets = discover_csv_paths(args.csv_paths, args.directory)
    if not targets:
        print("No blink_v2 CSV files found to validate.", file=sys.stderr)
        return 1

    reports = [
        validate_csv_file(
            p,
            min_wink_frames=args.min_wink_frames,
            min_closure_frames=args.min_closure_frames,
            min_neutral_frames=args.min_neutral_frames,
            min_fps=args.min_fps,
            max_gap_s=args.max_gap_s,
            allow_default_subject=args.allow_default_subject,
        )
        for p in targets
    ]
    print(format_summary_table(reports))

    all_passed = all(r.passed for r in reports)
    print(f"\nOverall QA Result: {'PASS' if all_passed else 'FAIL'} ({sum(r.passed for r in reports)}/{len(reports)} passed)")

    if args.json_out:
        out_abs = os.path.abspath(args.json_out)
        os.makedirs(os.path.dirname(out_abs), exist_ok=True)
        with open(out_abs, "w", encoding="utf-8") as jf:
            json.dump(
                {
                    "all_passed": all_passed,
                    "passed_count": sum(r.passed for r in reports),
                    "total_count": len(reports),
                    "reports": [asdict(r) for r in reports],
                },
                jf,
                indent=2,
            )
            jf.write("\n")

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
