"""Reproducible Leave-One-Subject-Out (LOSO) Blink/Wink Trainer & Event-Level Benchmark.

Designed from lessons learned across PR #7, PR #11, PR #16, and the Track 2 Blink Audit
to prevent "better offline numbers, worse human feel":
  1. Consumes ``blink_collector_v2`` CSVs (dropping ONLY ``cue_label == -1`` guard windows;
     NEVER applies legacy destructive EAR 0.55 threshold deletion).
  2. Strict Leave-One-Subject-Out (``GroupKFold`` grouped by ``subject_id``; zero frame
     or subject leakage across folds).
  3. Evaluates BOTH frame-level metrics (macro-F1, per-class precision/recall, chatter
     flips/100f) AND continuous event-level OS-action metrics via an exact Python port of
     Engineer 5's C++ ``StateDebouncer`` (``wink_onset=0.25s``, ``closure_onset=1.0s``,
     ``glitch_tol=0.05s``, ``max_gap=0.25s``):
       - Deliberate Wink Event Recall (target >= 92%)
       - Sustained Closure Event Recall (target >= 95%)
       - False-Click Rate / min across neutral + natural blink + downward gaze + squint + tilt (target < 0.2/min)
       - False-Pause Rate / min across all non-closure intervals (target == 0.0/min)
  4. Benchmarks 5 candidates head-to-head on identical LOSO folds across 487-row
     (blendshapes + EAR) and 4 candidates across 484-row (EAR-only) regimes:
       (1) ``hybrid_v2_prod``            — exact production HybridBlinkDetector (untouched)
       (2) ``hybrid_v2_2_squint``        — offline candidate adding open-gated bs_squint suppression
       (3) ``legacy_6feat_rf``           — causal 6-feature RF (drop-in kGazeFeatures=6 ABI)
       (4) ``rich_v2_ml_hysteresis``     — 19-feature ExtraTrees + asymmetric EMA + hysteresis
       (5) ``adaptive_et_hysteresis``    — causal 51-feature adaptive-baseline ExtraTrees + multiclass hysteresis (Treelite-compatible)
  5. Any runtime/DLL promotion remains gated on live/playback real-person verification
     with a one-step revert path.

Usage:
    python ai_pipeline/gaze_intent/train_blink_model.py --self-test
    python ai_pipeline/gaze_intent/train_blink_model.py --dir ai_pipeline/gaze_intent/datasets --report-dir out_dir
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import sys
import tempfile
from collections import deque
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.metrics import f1_score, precision_recall_fscore_support
from sklearn.model_selection import GroupKFold

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from blink_adaptive_features import (  # noqa: E402
    ADAPTIVE_51_FEAT_NAMES,
    ADAPTIVE_51_LR_NEGATE_COLS,
    ADAPTIVE_51_LR_SWAP_PAIRS,
    ADAPTIVE_EMA_TAU_S,
    ADAPTIVE_HYST_CL_ENTER,
    ADAPTIVE_HYST_EMA_TAU_S,
    ADAPTIVE_HYST_EXIT_THRESH,
    ADAPTIVE_HYST_WINK_ENTER,
    ADAPTIVE_STARTUP_S,
    Adaptive51StreamExtractor,
    MulticlassProbHysteresis,
    apply_multiclass_prob_hysteresis_batch,
    extract_adaptive51_batch,
    validate_extended_calibration_meta,
)
from gaze_intent import (  # noqa: E402
    HYBRID_BS_DENOM_MIN,
    HYBRID_BS_LOOKDOWN_DEADZONE,
    HYBRID_BS_LOOKDOWN_GAIN,
    HYBRID_CLOSE_THRESH,
    HYBRID_DEFAULT_DT_S,
    HYBRID_EAR_CLOSED_SPAN,
    HYBRID_EAR_LOOKDOWN_GAIN,
    HYBRID_EAR_MAX_DROOP_COMP,
    HYBRID_EAR_OPEN_REF,
    HYBRID_EAR_PITCH_GAIN,
    HYBRID_EAR_PITCH_MAX_DEG,
    HYBRID_EAR_SY_GAIN,
    HYBRID_EAR_SY_MAX_DELTA,
    HYBRID_EMA_TAU_ATTACK_S,
    HYBRID_EMA_TAU_RELEASE_S,
    HYBRID_FUSION_W_BS,
    HYBRID_FUSION_W_EAR,
    HYBRID_LD_GATE_EAR_HI,
    HYBRID_LD_GATE_EAR_LO,
    HYBRID_MAX_GAP_S,
    HYBRID_OPEN_THRESH,
    HYBRID_SYM_BAND,
    HYBRID_WINK_ASYM_ENTER,
    HYBRID_WINK_ASYM_EXIT,
    HYBRID_WINK_OTHER_MAX,
    HybridBlinkDetector,
    window_stats,
)
from validate_blink_dataset import discover_csv_paths, validate_csv_file  # noqa: E402
from wink_data_collector import (  # noqa: E402
    BLINK_COLLECTOR_HEADER,
    HARD_NEGATIVE_PHASES,
    BlinkCollectorCsvWriter,
    build_collector_row,
)

# Target human-usability KPIs
KPI_MAX_FALSE_CLICKS_PER_MIN = 0.20
KPI_MAX_FALSE_PAUSES_PER_MIN = 0.00
KPI_MIN_WINK_RECALL = 0.92
KPI_MIN_CLOSURE_RECALL = 0.95

LEGACY_6FEAT_NAMES: Tuple[str, ...] = (
    "norm_ear_l", "min10_l", "var10_l",
    "norm_ear_r", "min10_r", "var10_r",
)

RICH_487_FEAT_NAMES: Tuple[str, ...] = (
    "norm_ear_l", "norm_ear_r", "ear_diff",
    "min10_l", "var10_l", "min10_r", "var10_r",
    "bs_blink_l", "bs_blink_r", "bs_blink_diff",
    "bs_lookdown_l", "bs_lookdown_r",
    "bs_squint_l", "bs_squint_r",
    "bs_wide_l", "bs_wide_r",
    "sy", "head_pitch_deg", "head_yaw_deg",
)

RICH_484_FEAT_NAMES: Tuple[str, ...] = (
    "norm_ear_l", "norm_ear_r", "ear_diff",
    "min10_l", "var10_l", "min10_r", "var10_r",
    "sy", "head_pitch_deg", "head_yaw_deg",
)

LEGACY_6_LR_SWAP_PAIRS: Tuple[Tuple[int, int], ...] = ((0, 3), (1, 4), (2, 5))
LEGACY_6_LR_NEGATE_COLS: Tuple[int, ...] = ()

RICH_487_LR_SWAP_PAIRS: Tuple[Tuple[int, int], ...] = (
    (0, 1), (3, 5), (4, 6), (7, 8), (10, 11), (12, 13), (14, 15),
)
RICH_487_LR_NEGATE_COLS: Tuple[int, ...] = (2, 9, 18)

RICH_484_LR_SWAP_PAIRS: Tuple[Tuple[int, int], ...] = ((0, 1), (3, 5), (4, 6))
RICH_484_LR_NEGATE_COLS: Tuple[int, ...] = (2, 9)


def _clamp(v: float, lo: float, hi: float) -> float:
    if not math.isfinite(v):
        return lo
    return lo if v < lo else (hi if v > hi else v)


def _clamp01(v: float) -> float:
    return _clamp(v, 0.0, 1.0)


def safe_monotonic_time_s(
    capture_s: np.ndarray,
    ts_ms: Optional[np.ndarray] = None,
    min_step_s: float = 1e-3,
) -> np.ndarray:
    """Return a strictly increasing timestamp array safe for EMA/hysteresis and debouncing.

    Preserves ``capture_s`` verbatim when already strictly increasing. On legacy Windows
    ``time.monotonic()`` recordings containing ``dt == 0.0`` tick collisions, repairs only
    non-increasing entries using ``max(prev + min_step_s, ts_ms[i] / 1000.0)`` so
    downstream EMA filters never trigger spurious ``dt <= 0`` tracking-gap resets.
    """
    arr = np.asarray(capture_s, dtype=np.float64)
    if arr.size <= 1:
        return arr.copy()
    if np.all(np.isfinite(arr)) and np.all(np.diff(arr) > 0.0):
        return arr.copy()

    out = arr.copy()
    ts_arr = np.asarray(ts_ms, dtype=np.float64) / 1000.0 if ts_ms is not None else None
    if not math.isfinite(out[0]):
        out[0] = float(ts_arr[0]) if (ts_arr is not None and math.isfinite(ts_arr[0])) else 0.0
    for i in range(1, len(out)):
        cur = float(out[i])
        prev = float(out[i - 1])
        if (not math.isfinite(cur)) or cur <= prev:
            fallback = prev + float(min_step_s)
            if ts_arr is not None and i < len(ts_arr) and math.isfinite(ts_arr[i]):
                fallback = max(fallback, float(ts_arr[i]))
            out[i] = fallback
    return out


# ---------------------------------------------------------------------------
# Exact Python mirror of Engineer 5's C++ StateDebouncer (gesture_interpreter.cpp)
# ---------------------------------------------------------------------------
class EyeStateDebouncer:
    """1:1 mirror of ``osi::StateDebouncer`` + ``osi::GestureInterpreter`` eye actions."""

    def __init__(
        self,
        wink_onset_s: float = 0.25,
        closure_onset_s: float = 1.0,
        glitch_tolerance_s: float = 0.05,
        max_gap_s: float = 0.25,
    ) -> None:
        self.onset = (0.0, float(wink_onset_s), float(wink_onset_s), float(closure_onset_s))
        self.release = (0.0, 0.0, 0.0, 0.0)
        self.glitch_tolerance_s = float(glitch_tolerance_s)
        self.max_gap_s = float(max_gap_s)
        self.reset()

    def reset(self) -> None:
        self.confirmed = 0
        self.candidate = 0
        self.candidate_since = 0.0
        self.candidate_last_seen = 0.0
        self.has_history = False

    def update(self, raw_state: int, timestamp_s: float) -> Tuple[int, Optional[str]]:
        raw = int(raw_state)
        if raw < 0 or raw >= 4:
            raw = 0
        t = float(timestamp_s)

        if not self.has_history or (t - self.candidate_last_seen) > self.max_gap_s:
            self.has_history = True
            self.candidate = raw
            self.candidate_since = t
            self.candidate_last_seen = t
        elif raw == self.candidate:
            self.candidate_last_seen = t
        elif (t - self.candidate_last_seen) > self.glitch_tolerance_s:
            self.candidate = raw
            self.candidate_since = t
            self.candidate_last_seen = t

        prev = self.confirmed
        if self.candidate != self.confirmed:
            req = self.release[self.confirmed] if self.candidate == 0 else self.onset[self.candidate]
            if (self.candidate_last_seen - self.candidate_since) >= req:
                self.confirmed = self.candidate

        action: Optional[str] = None
        if self.confirmed != prev:
            if self.confirmed == 1:
                action = "LeftClick"
            elif self.confirmed == 2:
                action = "RightClick"
            elif self.confirmed == 3:
                action = "TogglePause"
        return self.confirmed, action


# ---------------------------------------------------------------------------
# Data structures & causal feature extraction per session
# ---------------------------------------------------------------------------
@dataclass
class SessionData:
    subject_id: str
    session_id: str
    path: str
    capture_s: np.ndarray
    ts_ms: np.ndarray
    cue_label: np.ndarray
    cue_phase: List[str]
    raw_ear_l: np.ndarray
    raw_ear_r: np.ndarray
    base_ear_l: np.ndarray
    base_ear_r: np.ndarray
    norm_ear_l: np.ndarray
    norm_ear_r: np.ndarray
    blendshapes: np.ndarray  # shape (N, 8)
    sx: np.ndarray
    sy: np.ndarray
    head_pitch_deg: np.ndarray
    head_yaw_deg: np.ndarray
    head_roll_deg: np.ndarray
    X_legacy6: np.ndarray     # shape (N, 6), float32
    X_rich487: np.ndarray     # shape (N, 19), float32
    X_rich484: np.ndarray     # shape (N, 10), float32
    X_adaptive51: np.ndarray  # shape (N, 51), float32


def build_adaptive51_features(
    times_s: np.ndarray,
    norm_ear_l: np.ndarray,
    norm_ear_r: np.ndarray,
    blendshapes: np.ndarray,
    sy: np.ndarray,
    head_pitch_deg: np.ndarray,
    head_yaw_deg: np.ndarray,
    *,
    adaptive: bool = True,
    gate_startup: bool = True,
) -> np.ndarray:
    """Delegate to the single-source-of-truth streaming extractor in ``blink_adaptive_features``."""
    return extract_adaptive51_batch(
        times_s,
        norm_ear_l,
        norm_ear_r,
        blendshapes,
        sy,
        head_pitch_deg,
        head_yaw_deg,
        adaptive=adaptive,
        gate_startup=gate_startup,
    )


def augment_lr_symmetry(
    X: np.ndarray,
    y: np.ndarray,
    swap_pairs: Sequence[Tuple[int, int]],
    negate_cols: Sequence[int],
) -> Tuple[np.ndarray, np.ndarray]:
    """Training-fold-only L/R horizontal-symmetry augmentation (swaps L/R features & class 1<->2)."""
    Xm = X.copy()
    for a, b in swap_pairs:
        Xm[:, a] = X[:, b]
        Xm[:, b] = X[:, a]
    for c in negate_cols:
        Xm[:, c] = -X[:, c]
    ym = y.copy()
    ym[y == 1] = 2
    ym[y == 2] = 1
    return np.vstack([X, Xm]), np.concatenate([y, ym])


def load_session_csv(csv_path: str) -> SessionData:
    """Load one ``blink_collector_v2`` CSV and compute causal rolling features."""
    rows: List[Dict[str, str]] = []
    with open(csv_path, "r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != BLINK_COLLECTOR_HEADER:
            raise ValueError(f"Unsupported header in {csv_path}; expected blink_collector_v2 29-column schema.")
        for r in reader:
            rows.append(r)
    if not rows:
        raise ValueError(f"Empty CSV: {csv_path}")

    n = len(rows)
    subject_id = rows[0]["subject_id"].strip()
    session_id = rows[0]["session_id"].strip()

    capture_s = np.array([float(r["capture_s"]) for r in rows], dtype=np.float64)
    ts_ms = np.array([int(r["ts_ms"]) for r in rows], dtype=np.int64)
    cue_label = np.array([int(r["cue_label"]) for r in rows], dtype=np.int32)
    cue_phase = [r["cue_phase"].strip() for r in rows]
    raw_ear_l = np.array([float(r["raw_ear_l"]) for r in rows], dtype=np.float64)
    raw_ear_r = np.array([float(r["raw_ear_r"]) for r in rows], dtype=np.float64)
    base_ear_l = np.array([float(r["base_ear_l"]) for r in rows], dtype=np.float64)
    base_ear_r = np.array([float(r["base_ear_r"]) for r in rows], dtype=np.float64)
    norm_ear_l = np.array([float(r["norm_ear_l"]) for r in rows], dtype=np.float64)
    norm_ear_r = np.array([float(r["norm_ear_r"]) for r in rows], dtype=np.float64)

    bs_cols = (
        "bs_blink_l", "bs_blink_r",
        "bs_lookdown_l", "bs_lookdown_r",
        "bs_squint_l", "bs_squint_r",
        "bs_wide_l", "bs_wide_r",
    )
    blendshapes = np.array([[float(r[c]) for c in bs_cols] for r in rows], dtype=np.float64)
    sx = np.array([float(r["sx"]) for r in rows], dtype=np.float64)
    sy = np.array([float(r["sy"]) for r in rows], dtype=np.float64)
    head_pitch = np.array([float(r["head_pitch_deg"]) for r in rows], dtype=np.float64)
    head_yaw = np.array([float(r["head_yaw_deg"]) for r in rows], dtype=np.float64)
    head_roll = np.array([float(r["head_roll_deg"]) for r in rows], dtype=np.float64)

    # Strictly causal 10-frame rolling min/var (reset on >250ms timestamp gaps, matching runtime).
    mono_time_s = safe_monotonic_time_s(capture_s, ts_ms)
    hl: deque[float] = deque(maxlen=10)
    hr: deque[float] = deque(maxlen=10)
    min10_l = np.empty(n, dtype=np.float64)
    var10_l = np.empty(n, dtype=np.float64)
    min10_r = np.empty(n, dtype=np.float64)
    var10_r = np.empty(n, dtype=np.float64)
    for i in range(n):
        if i > 0 and (mono_time_s[i] - mono_time_s[i - 1]) > HYBRID_MAX_GAP_S:
            hl.clear()
            hr.clear()
        hl.append(float(norm_ear_l[i]))
        hr.append(float(norm_ear_r[i]))
        min10_l[i], var10_l[i] = window_stats(hl)
        min10_r[i], var10_r[i] = window_stats(hr)

    X_legacy6 = np.column_stack([
        norm_ear_l, min10_l, var10_l,
        norm_ear_r, min10_r, var10_r,
    ]).astype(np.float32)

    X_rich487 = np.column_stack([
        norm_ear_l, norm_ear_r, norm_ear_l - norm_ear_r,
        min10_l, var10_l, min10_r, var10_r,
        blendshapes[:, 0], blendshapes[:, 1], blendshapes[:, 0] - blendshapes[:, 1],
        blendshapes[:, 2], blendshapes[:, 3],
        blendshapes[:, 4], blendshapes[:, 5],
        blendshapes[:, 6], blendshapes[:, 7],
        sy, head_pitch, head_yaw,
    ]).astype(np.float32)

    X_rich484 = np.column_stack([
        norm_ear_l, norm_ear_r, norm_ear_l - norm_ear_r,
        min10_l, var10_l, min10_r, var10_r,
        sy, head_pitch, head_yaw,
    ]).astype(np.float32)

    X_adaptive51 = build_adaptive51_features(
        mono_time_s,
        norm_ear_l,
        norm_ear_r,
        blendshapes,
        sy,
        head_pitch,
        head_yaw,
        adaptive=True,
    )

    return SessionData(
        subject_id=subject_id,
        session_id=session_id,
        path=os.path.abspath(csv_path),
        capture_s=capture_s,
        ts_ms=ts_ms,
        cue_label=cue_label,
        cue_phase=cue_phase,
        raw_ear_l=raw_ear_l,
        raw_ear_r=raw_ear_r,
        base_ear_l=base_ear_l,
        base_ear_r=base_ear_r,
        norm_ear_l=norm_ear_l,
        norm_ear_r=norm_ear_r,
        blendshapes=blendshapes,
        sx=sx,
        sy=sy,
        head_pitch_deg=head_pitch,
        head_yaw_deg=head_yaw,
        head_roll_deg=head_roll,
        X_legacy6=X_legacy6,
        X_rich487=X_rich487,
        X_rich484=X_rich484,
        X_adaptive51=X_adaptive51,
    )


# ---------------------------------------------------------------------------
# Candidate 1 & 2: Production HybridBlinkDetector v2 vs Offline v2.2 (bs_squint)
# ---------------------------------------------------------------------------
def _make_seeded_hybrid_v2(sess: SessionData) -> HybridBlinkDetector:
    det = HybridBlinkDetector()
    det.is_calibrated = True
    det.baseline_left_ear = float(sess.base_ear_l[0])
    det.baseline_right_ear = float(sess.base_ear_r[0])
    # Estimate resting baseline_bs and baseline_sy from initial neutral frames if available
    neutral_idx = np.where(sess.cue_label == 0)[0][:30]
    if neutral_idx.size > 0:
        det.baseline_bs_left = float(_clamp(float(np.percentile(sess.blendshapes[neutral_idx, 0], 25)), 0.0, 0.25))
        det.baseline_bs_right = float(_clamp(float(np.percentile(sess.blendshapes[neutral_idx, 1], 25)), 0.0, 0.25))
        det.baseline_sy = float(np.median(sess.sy[neutral_idx]))
    return det


def predict_hybrid_v2_prod(sess: SessionData, *, use_blendshapes: bool) -> np.ndarray:
    """Run the EXACT production HybridBlinkDetector from gaze_intent.py over one session."""
    det = _make_seeded_hybrid_v2(sess)
    times_s = safe_monotonic_time_s(sess.capture_s, sess.ts_ms)
    n = len(times_s)
    preds = np.zeros(n, dtype=np.int32)
    for i in range(n):
        bs = tuple(float(v) for v in sess.blendshapes[i]) if use_blendshapes else None
        st, *_ = det.step(
            float(sess.raw_ear_l[i]),
            float(sess.raw_ear_r[i]),
            float(sess.head_pitch_deg[i]),
            float(sess.sy[i]),
            int(sess.ts_ms[i]),
            bs,
            capture_s=float(times_s[i]),
        )
        preds[i] = int(st)
    return preds


class OfflineHybridBlinkV22:
    """Offline candidate HybridBlinkDetector v2.2 adding open-eye-gated ``bs_squint`` suppression.

    Does NOT modify production ``gaze_intent.py``. When ``bs_squint`` exceeds ``squint_deadzone``
    while the eye is NOT firmly closed (gated by ``open_gate`` and ``bs_blink < squint_blink_cap``),
    subtracts squint droop compensation so smiling/squinting does not falsely cross ``close_thresh``.
    """

    def __init__(
        self,
        *,
        base_ear_l: float,
        base_ear_r: float,
        base_bs_l: float,
        base_bs_r: float,
        base_sy: float,
        squint_deadzone: float = 0.25,
        squint_bs_gain: float = 0.28,
        squint_ear_gain: float = 0.22,
        squint_blink_cap: float = 0.65,
    ) -> None:
        self.base_l = float(base_ear_l)
        self.base_r = float(base_ear_r)
        self.base_bs_l = float(base_bs_l)
        self.base_bs_r = float(base_bs_r)
        self.base_sy = float(base_sy)
        self.squint_deadzone = float(squint_deadzone)
        self.squint_bs_gain = float(squint_bs_gain)
        self.squint_ear_gain = float(squint_ear_gain)
        self.squint_blink_cap = float(squint_blink_cap)

        self._has_smooth = False
        self._last_time_s = -1.0
        self.score_l = 0.0
        self.score_r = 0.0
        self._closed_l = False
        self._closed_r = False
        self.prev_state = 0

    def step(
        self,
        raw_l: float,
        raw_r: float,
        head_pitch_deg: float,
        sy: float,
        capture_s: float,
        bs: Optional[Tuple[float, ...]],
    ) -> int:
        norm_l = raw_l / self.base_l if self.base_l > 0.0 else 0.0
        norm_r = raw_r / self.base_r if self.base_r > 0.0 else 0.0

        has_bs = bs is not None
        bs_bl_l = bs[0] if has_bs else 0.0
        bs_bl_r = bs[1] if has_bs else 0.0
        bs_ld_l = bs[2] if has_bs else 0.0
        bs_ld_r = bs[3] if has_bs else 0.0
        bs_sq_l = bs[4] if has_bs else 0.0
        bs_sq_r = bs[5] if has_bs else 0.0

        sy_down = _clamp(sy - self.base_sy, 0.0, HYBRID_EAR_SY_MAX_DELTA)
        pitch_down = _clamp(head_pitch_deg, 0.0, HYBRID_EAR_PITCH_MAX_DEG) / HYBRID_EAR_PITCH_MAX_DEG
        base_droop = HYBRID_EAR_SY_GAIN * sy_down + HYBRID_EAR_PITCH_GAIN * pitch_down
        gate_span = HYBRID_LD_GATE_EAR_HI - HYBRID_LD_GATE_EAR_LO
        open_gate_l = _clamp01(((norm_l + base_droop) - HYBRID_LD_GATE_EAR_LO) / gate_span)
        open_gate_r = _clamp01(((norm_r + base_droop) - HYBRID_LD_GATE_EAR_LO) / gate_span)

        ld_ex_l = (max(0.0, bs_ld_l - HYBRID_BS_LOOKDOWN_DEADZONE) * open_gate_l) if has_bs else 0.0
        ld_ex_r = (max(0.0, bs_ld_r - HYBRID_BS_LOOKDOWN_DEADZONE) * open_gate_r) if has_bs else 0.0

        # Open-gated squint compensation: turns off smoothly when eye actually closes (high bs_blink or low EAR).
        sq_gate_l = open_gate_l * _clamp01((self.squint_blink_cap - bs_bl_l) / 0.20) if has_bs else 0.0
        sq_gate_r = open_gate_r * _clamp01((self.squint_blink_cap - bs_bl_r) / 0.20) if has_bs else 0.0
        sq_ex_l = (max(0.0, bs_sq_l - self.squint_deadzone) * sq_gate_l) if has_bs else 0.0
        sq_ex_r = (max(0.0, bs_sq_r - self.squint_deadzone) * sq_gate_r) if has_bs else 0.0

        droop_l = _clamp(
            base_droop * open_gate_l + HYBRID_EAR_LOOKDOWN_GAIN * ld_ex_l + self.squint_ear_gain * sq_ex_l,
            0.0, HYBRID_EAR_MAX_DROOP_COMP + 0.12,
        )
        droop_r = _clamp(
            base_droop * open_gate_r + HYBRID_EAR_LOOKDOWN_GAIN * ld_ex_r + self.squint_ear_gain * sq_ex_r,
            0.0, HYBRID_EAR_MAX_DROOP_COMP + 0.12,
        )
        ear_score_l = _clamp01((HYBRID_EAR_OPEN_REF - (norm_l + droop_l)) / HYBRID_EAR_CLOSED_SPAN)
        ear_score_r = _clamp01((HYBRID_EAR_OPEN_REF - (norm_r + droop_r)) / HYBRID_EAR_CLOSED_SPAN)

        if has_bs:
            denom_l = max(HYBRID_BS_DENOM_MIN, 1.0 - self.base_bs_l)
            denom_r = max(HYBRID_BS_DENOM_MIN, 1.0 - self.base_bs_r)
            bs_score_l = _clamp01(
                (bs_bl_l - self.base_bs_l - HYBRID_BS_LOOKDOWN_GAIN * ld_ex_l - self.squint_bs_gain * sq_ex_l) / denom_l
            )
            bs_score_r = _clamp01(
                (bs_bl_r - self.base_bs_r - HYBRID_BS_LOOKDOWN_GAIN * ld_ex_r - self.squint_bs_gain * sq_ex_r) / denom_r
            )
            raw_l_sc = HYBRID_FUSION_W_BS * bs_score_l + HYBRID_FUSION_W_EAR * ear_score_l
            raw_r_sc = HYBRID_FUSION_W_BS * bs_score_r + HYBRID_FUSION_W_EAR * ear_score_r
        else:
            raw_l_sc, raw_r_sc = ear_score_l, ear_score_r

        return self._ema_and_hysteresis(raw_l_sc, raw_r_sc, capture_s)

    def _ema_and_hysteresis(self, raw_l: float, raw_r: float, now_s: float) -> int:
        if not self._has_smooth:
            self.score_l, self.score_r = raw_l, raw_r
            self._has_smooth = True
        else:
            dt_s = (now_s - self._last_time_s) if (now_s >= 0.0 and self._last_time_s >= 0.0) else HYBRID_DEFAULT_DT_S
            if dt_s <= 0.0 or dt_s > HYBRID_MAX_GAP_S:
                self.score_l, self.score_r = raw_l, raw_r
                self._closed_l = self._closed_r = False
                self.prev_state = 0
            else:
                tau_l = HYBRID_EMA_TAU_ATTACK_S if raw_l > self.score_l else HYBRID_EMA_TAU_RELEASE_S
                tau_r = HYBRID_EMA_TAU_ATTACK_S if raw_r > self.score_r else HYBRID_EMA_TAU_RELEASE_S
                self.score_l += (1.0 - math.exp(-dt_s / tau_l)) * (raw_l - self.score_l)
                self.score_r += (1.0 - math.exp(-dt_s / tau_r)) * (raw_r - self.score_r)
        self._last_time_s = now_s

        c_l, c_r = self.score_l, self.score_r
        self._closed_l = (c_l >= HYBRID_OPEN_THRESH) if self._closed_l else (c_l >= HYBRID_CLOSE_THRESH)
        self._closed_r = (c_r >= HYBRID_OPEN_THRESH) if self._closed_r else (c_r >= HYBRID_CLOSE_THRESH)
        diff = c_l - c_r
        abs_diff = abs(diff)
        asym_l = HYBRID_WINK_ASYM_EXIT if self.prev_state == 1 else HYBRID_WINK_ASYM_ENTER
        asym_r = HYBRID_WINK_ASYM_EXIT if self.prev_state == 2 else HYBRID_WINK_ASYM_ENTER

        if self._closed_l and self._closed_r:
            if c_l >= HYBRID_CLOSE_THRESH and c_r < HYBRID_WINK_OTHER_MAX and diff >= asym_l:
                state = 1
            elif c_r >= HYBRID_CLOSE_THRESH and c_l < HYBRID_WINK_OTHER_MAX and (-diff) >= asym_r:
                state = 2
            else:
                state = 3
        elif self.prev_state == 3 and c_l >= HYBRID_OPEN_THRESH and c_r >= HYBRID_OPEN_THRESH and abs_diff < HYBRID_SYM_BAND:
            state = 3
        elif self._closed_l and not self._closed_r:
            if diff >= asym_l and c_r < HYBRID_WINK_OTHER_MAX:
                state = 1
            elif c_l >= HYBRID_CLOSE_THRESH and c_r >= HYBRID_OPEN_THRESH and abs_diff < HYBRID_SYM_BAND:
                state = 3
            else:
                state = 0
        elif self._closed_r and not self._closed_l:
            if (-diff) >= asym_r and c_l < HYBRID_WINK_OTHER_MAX:
                state = 2
            elif c_r >= HYBRID_CLOSE_THRESH and c_l >= HYBRID_OPEN_THRESH and abs_diff < HYBRID_SYM_BAND:
                state = 3
            else:
                state = 0
        else:
            state = 0

        self.prev_state = state
        return state


def predict_hybrid_v22(
    sess: SessionData,
    *,
    use_blendshapes: bool,
    squint_bs_gain: float = 0.28,
    squint_ear_gain: float = 0.22,
) -> np.ndarray:
    if not use_blendshapes:
        return predict_hybrid_v2_prod(sess, use_blendshapes=False)
    seed_det = _make_seeded_hybrid_v2(sess)
    det = OfflineHybridBlinkV22(
        base_ear_l=seed_det.baseline_left_ear,
        base_ear_r=seed_det.baseline_right_ear,
        base_bs_l=seed_det.baseline_bs_left,
        base_bs_r=seed_det.baseline_bs_right,
        base_sy=seed_det.baseline_sy,
        squint_bs_gain=squint_bs_gain,
        squint_ear_gain=squint_ear_gain,
    )
    times_s = safe_monotonic_time_s(sess.capture_s, sess.ts_ms)
    n = len(times_s)
    preds = np.zeros(n, dtype=np.int32)
    for i in range(n):
        bs = tuple(float(v) for v in sess.blendshapes[i])
        preds[i] = det.step(
            float(sess.raw_ear_l[i]),
            float(sess.raw_ear_r[i]),
            float(sess.head_pitch_deg[i]),
            float(sess.sy[i]),
            float(times_s[i]),
            bs,
        )
    return preds


def apply_prob_hysteresis(
    probs: np.ndarray,
    capture_s: np.ndarray,
    ts_ms: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Convert 4-class ML probabilities into per-eye closure scores + deterministic hysteresis."""
    times_s = safe_monotonic_time_s(capture_s, ts_ms)
    n = len(times_s)
    # Map 4-class probabilities -> per-eye closure scores in [0, 1]
    raw_l = np.clip(probs[:, 1] + probs[:, 3], 0.0, 1.0)
    raw_r = np.clip(probs[:, 2] + probs[:, 3], 0.0, 1.0)
    helper = OfflineHybridBlinkV22(base_ear_l=1.0, base_ear_r=1.0, base_bs_l=0.0, base_bs_r=0.0, base_sy=-0.08)
    out = np.zeros(n, dtype=np.int32)
    for i in range(n):
        out[i] = helper._ema_and_hysteresis(float(raw_l[i]), float(raw_r[i]), float(times_s[i]))
    return out


def apply_multiclass_prob_hysteresis(
    probs: np.ndarray,
    capture_s: np.ndarray,
    ts_ms: Optional[np.ndarray] = None,
    *,
    wink_enter: float = ADAPTIVE_HYST_WINK_ENTER,
    cl_enter: float = ADAPTIVE_HYST_CL_ENTER,
    exit_thresh: float = ADAPTIVE_HYST_EXIT_THRESH,
    ema_tau_s: float = ADAPTIVE_HYST_EMA_TAU_S,
) -> np.ndarray:
    """Delegate to the single-source-of-truth causal hysteresis in ``blink_adaptive_features``."""
    times_s = safe_monotonic_time_s(capture_s, ts_ms)
    return apply_multiclass_prob_hysteresis_batch(
        probs,
        times_s,
        wink_enter=wink_enter,
        cl_enter=cl_enter,
        exit_thresh=exit_thresh,
        ema_tau_s=ema_tau_s,
    )


# ---------------------------------------------------------------------------
# Event-level & Frame-level Evaluation (Human-Usability First)
# ---------------------------------------------------------------------------
def _contiguous_spans(phases: Sequence[str], target_phase: str) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    start: Optional[int] = None
    for i, ph in enumerate(phases):
        if ph == target_phase:
            if start is None:
                start = i
        elif start is not None:
            spans.append((start, i - 1))
            start = None
    if start is not None:
        spans.append((start, len(phases) - 1))
    return spans


def evaluate_predictions(
    sessions: Sequence[SessionData],
    session_preds: Sequence[np.ndarray],
    *,
    prepare_anticipation_s: float = 0.80,
) -> Dict[str, object]:
    """Compute both frame-level and continuous StateDebouncer event-level metrics.

    Preserves strict episode matching (``[-0.15s, +0.30s]``) and legacy ``false_clicks`` /
    ``false_pauses`` keys while also reporting separated ``prepare``-anticipation,
    ``release``-tail, and ``true_false_*`` (strictly neutral + hard-negative) metrics.
    """
    y_true_all: List[np.ndarray] = []
    y_pred_all: List[np.ndarray] = []

    lw_total = lw_hit = lw_hit_prep = 0
    rw_total = rw_hit = rw_hit_prep = 0
    cl_total = cl_hit = cl_hit_prep = 0

    false_clicks = 0
    false_pauses = 0
    prepare_anticipated_clicks = 0
    prepare_anticipated_pauses = 0
    release_tail_clicks = 0
    release_tail_pauses = 0
    true_false_clicks = 0
    true_false_pauses = 0
    non_wink_duration_s = 0.0
    non_closure_duration_s = 0.0
    hn_false_actions: Dict[str, Dict[str, int]] = {
        p: {"clicks": 0, "pauses": 0} for p in HARD_NEGATIVE_PHASES
    }
    total_flips = 0
    total_eval_frames = 0

    for sess, preds in zip(sessions, session_preds):
        times_s = safe_monotonic_time_s(sess.capture_s, sess.ts_ms)
        n = len(times_s)
        valid_mask = sess.cue_label != -1
        y_true_all.append(sess.cue_label[valid_mask])
        y_pred_all.append(preds[valid_mask])

        # Chatter flips/100 frames on steady neutral/negative frames
        for i in range(1, n):
            if sess.cue_label[i] != -1 and sess.cue_label[i - 1] != -1:
                total_eval_frames += 1
                if int(preds[i]) != int(preds[i - 1]):
                    total_flips += 1

        # Simulate continuous StateDebouncer across the full session
        deb = EyeStateDebouncer()
        actions_at: List[Tuple[int, float, str, str]] = []  # (idx, t, action, cue_phase)
        for i in range(n):
            t = float(times_s[i])
            if i > 0:
                dt = max(0.0, min(0.25, t - float(times_s[i - 1])))
                ph = sess.cue_phase[i]
                if ph not in ("active_left_wink", "active_right_wink", "prepare", "release"):
                    non_wink_duration_s += dt
                if ph not in ("active_closure", "prepare", "release"):
                    non_closure_duration_s += dt
            _, act = deb.update(int(preds[i]), t)
            if act is not None:
                actions_at.append((i, t, act, sess.cue_phase[i]))

        # Check deliberate cue episode recall (strict [-0.15s, +0.30s] AND with <=0.80s prepare anticipation)
        lw_spans = _contiguous_spans(sess.cue_phase, "active_left_wink")
        rw_spans = _contiguous_spans(sess.cue_phase, "active_right_wink")
        cl_spans = _contiguous_spans(sess.cue_phase, "active_closure")
        spans_by_action = {
            "LeftClick": lw_spans,
            "RightClick": rw_spans,
            "TogglePause": cl_spans,
        }

        matched_action_indices = set()

        def _match_episodes(spans, wanted_action):
            hits = 0
            hits_prep = 0
            for s_idx, e_idx in spans:
                t_start = float(times_s[s_idx]) - 0.15
                t_end = float(times_s[e_idx]) + 0.30
                t_prep_start = float(times_s[s_idx]) - prepare_anticipation_s
                hit = False
                hit_prep = False
                for a_i, (_, a_t, a_name, a_ph) in enumerate(actions_at):
                    if a_name != wanted_action:
                        continue
                    if t_start <= a_t <= t_end:
                        hit = True
                        hit_prep = True
                        matched_action_indices.add(a_i)
                    elif a_ph == "prepare" and t_prep_start <= a_t < t_start:
                        hit_prep = True
                if hit:
                    hits += 1
                if hit_prep:
                    hits_prep += 1
            return len(spans), hits, hits_prep

        t_lw, h_lw, hp_lw = _match_episodes(lw_spans, "LeftClick")
        t_rw, h_rw, hp_rw = _match_episodes(rw_spans, "RightClick")
        t_cl, h_cl, hp_cl = _match_episodes(cl_spans, "TogglePause")
        lw_total += t_lw
        lw_hit += h_lw
        lw_hit_prep += hp_lw
        rw_total += t_rw
        rw_hit += h_rw
        rw_hit_prep += hp_rw
        cl_total += t_cl
        cl_hit += h_cl
        cl_hit_prep += hp_cl

        # Count unmatched (false) OS actions, separating prepare-anticipation, release-tail, and true FPs
        for a_i, (_, a_t, a_name, ph) in enumerate(actions_at):
            if a_i in matched_action_indices:
                continue
            is_click = a_name in ("LeftClick", "RightClick")
            if is_click:
                false_clicks += 1
                if ph in hn_false_actions:
                    hn_false_actions[ph]["clicks"] += 1
            elif a_name == "TogglePause":
                false_pauses += 1
                if ph in hn_false_actions:
                    hn_false_actions[ph]["pauses"] += 1

            # Categorize unmatched action cleanly
            if ph == "prepare":
                has_upcoming_match = any(
                    0.0 <= (float(times_s[s_idx]) - a_t) <= 2.5
                    for s_idx, _ in spans_by_action.get(a_name, ())
                )
                if has_upcoming_match:
                    if is_click:
                        prepare_anticipated_clicks += 1
                    elif a_name == "TogglePause":
                        prepare_anticipated_pauses += 1
                    continue
            if ph == "release":
                if is_click:
                    release_tail_clicks += 1
                elif a_name == "TogglePause":
                    release_tail_pauses += 1
                continue

            if is_click:
                true_false_clicks += 1
            elif a_name == "TogglePause":
                true_false_pauses += 1

    y_true = np.concatenate(y_true_all)
    y_pred = np.concatenate(y_pred_all)
    macro_f1 = float(f1_score(y_true, y_pred, labels=[0, 1, 2, 3], average="macro", zero_division=0))
    prec, rec, f1s, sup = precision_recall_fscore_support(
        y_true, y_pred, labels=[0, 1, 2, 3], zero_division=0
    )

    wink_total = lw_total + rw_total
    wink_hit = lw_hit + rw_hit
    wink_hit_prep = lw_hit_prep + rw_hit_prep
    wink_recall = (wink_hit / wink_total) if wink_total > 0 else 0.0
    wink_recall_prep = (wink_hit_prep / wink_total) if wink_total > 0 else 0.0
    lw_recall = (lw_hit / lw_total) if lw_total > 0 else 0.0
    rw_recall = (rw_hit / rw_total) if rw_total > 0 else 0.0
    cl_recall = (cl_hit / cl_total) if cl_total > 0 else 0.0
    cl_recall_prep = (cl_hit_prep / cl_total) if cl_total > 0 else 0.0

    non_wink_min = max(non_wink_duration_s / 60.0, 1e-6)
    non_closure_min = max(non_closure_duration_s / 60.0, 1e-6)
    false_clicks_per_min = false_clicks / non_wink_min
    false_pauses_per_min = false_pauses / non_closure_min
    true_false_clicks_per_min = true_false_clicks / non_wink_min
    true_false_pauses_per_min = true_false_pauses / non_closure_min
    flips_per_100f = (100.0 * total_flips / total_eval_frames) if total_eval_frames > 0 else 0.0

    kpis_passed = (
        false_clicks_per_min < KPI_MAX_FALSE_CLICKS_PER_MIN
        and false_pauses_per_min <= KPI_MAX_FALSE_PAUSES_PER_MIN
        and wink_recall >= KPI_MIN_WINK_RECALL
        and cl_recall >= KPI_MIN_CLOSURE_RECALL
    )

    return {
        "frame_eval_count": int(len(y_true)),
        "frame_macro_f1": round(macro_f1, 4),
        "per_class": {
            str(c): {
                "precision": round(float(prec[c]), 4),
                "recall": round(float(rec[c]), 4),
                "f1": round(float(f1s[c]), 4),
                "support": int(sup[c]),
            }
            for c in range(4)
        },
        "chatter_flips_per_100f": round(flips_per_100f, 3),
        "event_metrics": {
            "left_wink_episodes": lw_total,
            "left_wink_hits": lw_hit,
            "left_wink_hits_with_prepare": lw_hit_prep,
            "left_wink_recall": round(lw_recall, 4),
            "right_wink_episodes": rw_total,
            "right_wink_hits": rw_hit,
            "right_wink_hits_with_prepare": rw_hit_prep,
            "right_wink_recall": round(rw_recall, 4),
            "combined_wink_recall": round(wink_recall, 4),
            "wink_recall_with_prepare_anticipation": round(wink_recall_prep, 4),
            "closure_episodes": cl_total,
            "closure_hits": cl_hit,
            "closure_hits_with_prepare": cl_hit_prep,
            "closure_recall": round(cl_recall, 4),
            "closure_recall_with_prepare_anticipation": round(cl_recall_prep, 4),
            "false_clicks": false_clicks,
            "non_wink_minutes": round(non_wink_min, 4),
            "false_clicks_per_min": round(false_clicks_per_min, 4),
            "false_pauses": false_pauses,
            "non_closure_minutes": round(non_closure_min, 4),
            "false_pauses_per_min": round(false_pauses_per_min, 4),
            "prepare_anticipated_clicks": prepare_anticipated_clicks,
            "prepare_anticipated_pauses": prepare_anticipated_pauses,
            "release_tail_clicks": release_tail_clicks,
            "release_tail_pauses": release_tail_pauses,
            "true_false_clicks": true_false_clicks,
            "true_false_clicks_per_min": round(true_false_clicks_per_min, 4),
            "true_false_pauses": true_false_pauses,
            "true_false_pauses_per_min": round(true_false_pauses_per_min, 4),
            "hard_negative_false_actions": hn_false_actions,
        },
        "kpis_passed": bool(kpis_passed),
    }


# ---------------------------------------------------------------------------
# Full LOSO 4-Candidate Benchmark Engine
# ---------------------------------------------------------------------------
def _fit_hybrid_v22_on_train(train_sessions: Sequence[SessionData]) -> Tuple[float, float]:
    """Tune (squint_bs_gain, squint_ear_gain) strictly on training-fold subjects (zero test leakage)."""
    grid = [
        (0.20, 0.15),
        (0.28, 0.22),
        (0.35, 0.28),
    ]
    best_params = grid[1]
    best_key = (-1, -1e9, -1e9, -1e9)
    for bs_g, ear_g in grid:
        preds = [predict_hybrid_v22(s, use_blendshapes=True, squint_bs_gain=bs_g, squint_ear_gain=ear_g) for s in train_sessions]
        ev = evaluate_predictions(train_sessions, preds)
        em = ev["event_metrics"]
        key = (
            1 if ev["kpis_passed"] else 0,
            -(em["false_clicks_per_min"] + 5.0 * em["false_pauses_per_min"]),
            em["combined_wink_recall"] + em["closure_recall"],
            ev["frame_macro_f1"],
        )
        if key > best_key:
            best_key = key
            best_params = (bs_g, ear_g)
    return best_params


def _make_legacy6_clf(seed: int) -> RandomForestClassifier:
    return RandomForestClassifier(
        n_estimators=100,
        max_depth=10,
        min_samples_leaf=4,
        class_weight="balanced_subsample",
        random_state=seed,
        n_jobs=-1,
    )


def _make_rich_clf(seed: int) -> ExtraTreesClassifier:
    return ExtraTreesClassifier(
        n_estimators=150,
        max_depth=12,
        min_samples_leaf=4,
        class_weight="balanced_subsample",
        random_state=seed,
        n_jobs=-1,
    )


def _make_adaptive_et_clf(seed: int) -> ExtraTreesClassifier:
    """Locked Treelite-compatible ExtraTrees classifier for causal 51-dim adaptive features."""
    return ExtraTreesClassifier(
        n_estimators=100,
        max_depth=14,
        min_samples_leaf=5,
        class_weight="balanced_subsample",
        random_state=seed,
        n_jobs=-1,
    )


def rank_benchmark_candidates(regime_results: Dict[str, Dict[str, object]]) -> List[str]:
    """Rank candidates by full KPI pass first, then recall-guarded usability Pareto score.

    Enforces a balanced usability recall floor (``wink+prep >= 0.80`` and ``closure >= 0.70``)
    so recall-collapsed models (e.g., 57%–61% closure recall) can never outrank a balanced
    high-recall / low-FP leader solely by emitting fewer triggers.
    """
    def _rank_key(cname: str):
        ev = regime_results[cname]
        em = ev["event_metrics"]  # type: ignore[index]
        w_rec = float(em.get("wink_recall_with_prepare_anticipation", em["combined_wink_recall"]))
        cl_rec = float(em["closure_recall"])
        tfc_pm = float(em.get("true_false_clicks_per_min", em["false_clicks_per_min"]))
        tfp_pm = float(em.get("true_false_pauses_per_min", em["false_pauses_per_min"]))
        chatter = float(ev["chatter_flips_per_100f"])  # type: ignore[index]
        f1 = float(ev["frame_macro_f1"])  # type: ignore[index]
        meets_recall_floor = 1 if (w_rec >= 0.80 and cl_rec >= 0.70) else 0
        pareto_score = (
            f1
            + 0.25 * w_rec
            + 0.25 * cl_rec
            - 0.06 * tfp_pm
            - 0.04 * tfc_pm
            - 0.01 * chatter
        )
        return (
            1 if ev["kpis_passed"] else 0,  # type: ignore[index]
            meets_recall_floor,
            round(pareto_score, 6),
            f1,
        )

    return sorted(regime_results.keys(), key=_rank_key, reverse=True)


def _stack_train(sessions: Sequence[SessionData], attr: str) -> Tuple[np.ndarray, np.ndarray]:
    Xs, ys = [], []
    for s in sessions:
        mask = s.cue_label != -1
        Xs.append(getattr(s, attr)[mask])
        ys.append(s.cue_label[mask])
    return np.vstack(Xs), np.concatenate(ys)


def _align_proba(clf, X: np.ndarray) -> np.ndarray:
    raw = clf.predict_proba(X)
    out = np.zeros((X.shape[0], 4), dtype=np.float64)
    for col_idx, cls in enumerate(clf.classes_):
        if 0 <= int(cls) < 4:
            out[:, int(cls)] = raw[:, col_idx]
    return out


def run_loso_benchmark(
    sessions: Sequence[SessionData],
    *,
    seed: int = 42,
    lr_augment: bool = False,
    adaptive_lr_augment: bool = True,
    return_details: bool = False,
) -> Dict[str, object]:
    """Run strict Leave-One-Subject-Out benchmark across 487-row and 484-row regimes.

    By default, ``adaptive_et_hysteresis`` uses training-fold-only L/R symmetry augmentation
    (locked Phase 2 winner: ``adaptive_lr_augment=True``), while ``lr_augment=True`` also
    enables L/R augmentation on the legacy/rich baseline ML models.
    """
    subjects = sorted({s.subject_id for s in sessions})
    if len(subjects) < 2:
        raise ValueError(
            f"LOSO cross-validation requires >= 2 distinct subjects, found {len(subjects)}: {subjects!r}"
        )

    session_indices = np.arange(len(sessions))
    groups = np.array([s.subject_id for s in sessions])
    gkf = GroupKFold(n_splits=len(subjects))

    fold_audit: List[Dict[str, object]] = []
    fold_adaptive_clfs: Dict[str, ExtraTreesClassifier] = {}
    preds_by_regime: Dict[str, Dict[str, List[Optional[np.ndarray]]]] = {
        "regime_487_bs_ear": {
            "hybrid_v2_prod": [None] * len(sessions),
            "hybrid_v2_2_squint": [None] * len(sessions),
            "legacy_6feat_rf": [None] * len(sessions),
            "rich_v2_ml_hysteresis": [None] * len(sessions),
            "adaptive_et_hysteresis": [None] * len(sessions),
        },
        "regime_484_ear_only": {
            "hybrid_v2_prod": [None] * len(sessions),
            "hybrid_v2_2_squint": [None] * len(sessions),
            "legacy_6feat_rf": [None] * len(sessions),
            "rich_v2_ml_hysteresis": [None] * len(sessions),
        },
    }

    for fold_idx, (tr_idx, te_idx) in enumerate(gkf.split(session_indices, groups=groups)):
        tr_sessions = [sessions[i] for i in tr_idx]
        te_sessions = [sessions[i] for i in te_idx]
        tr_subjs = sorted({s.subject_id for s in tr_sessions})
        te_subjs = sorted({s.subject_id for s in te_sessions})
        if set(tr_subjs) & set(te_subjs):
            raise RuntimeError("LOSO leakage detected: overlapping subjects between train and test folds!")

        # Train fold models (strictly on tr_sessions!)
        v22_bs_g, v22_ear_g = _fit_hybrid_v22_on_train(tr_sessions)

        X_tr_leg, y_tr_leg = _stack_train(tr_sessions, "X_legacy6")
        if lr_augment:
            X_tr_leg, y_tr_leg = augment_lr_symmetry(
                X_tr_leg, y_tr_leg, LEGACY_6_LR_SWAP_PAIRS, LEGACY_6_LR_NEGATE_COLS
            )
        clf_leg = _make_legacy6_clf(seed + fold_idx)
        clf_leg.fit(X_tr_leg, y_tr_leg)

        X_tr_487, y_tr_487 = _stack_train(tr_sessions, "X_rich487")
        if lr_augment:
            X_tr_487, y_tr_487 = augment_lr_symmetry(
                X_tr_487, y_tr_487, RICH_487_LR_SWAP_PAIRS, RICH_487_LR_NEGATE_COLS
            )
        clf_487 = _make_rich_clf(seed + fold_idx)
        clf_487.fit(X_tr_487, y_tr_487)

        X_tr_484, y_tr_484 = _stack_train(tr_sessions, "X_rich484")
        if lr_augment:
            X_tr_484, y_tr_484 = augment_lr_symmetry(
                X_tr_484, y_tr_484, RICH_484_LR_SWAP_PAIRS, RICH_484_LR_NEGATE_COLS
            )
        clf_484 = _make_rich_clf(seed + fold_idx)
        clf_484.fit(X_tr_484, y_tr_484)

        X_tr_ad51, y_tr_ad51 = _stack_train(tr_sessions, "X_adaptive51")
        if adaptive_lr_augment or lr_augment:
            X_tr_ad51, y_tr_ad51 = augment_lr_symmetry(
                X_tr_ad51, y_tr_ad51, ADAPTIVE_51_LR_SWAP_PAIRS, ADAPTIVE_51_LR_NEGATE_COLS
            )
        clf_ad51 = _make_adaptive_et_clf(seed + fold_idx)
        clf_ad51.fit(X_tr_ad51, y_tr_ad51)
        # Switch fitted forest to n_jobs=1 to avoid joblib thread-pool overhead during inference.
        clf_ad51.n_jobs = 1
        if return_details:
            for tsj in te_subjs:
                fold_adaptive_clfs[tsj] = clf_ad51

        fold_audit.append({
            "fold": fold_idx,
            "train_subjects": tr_subjs,
            "test_subjects": te_subjs,
            "v22_tuned_params": {"squint_bs_gain": v22_bs_g, "squint_ear_gain": v22_ear_g},
        })

        for idx in te_idx:
            s = sessions[idx]
            # 487-row regime (blendshapes + EAR)
            preds_by_regime["regime_487_bs_ear"]["hybrid_v2_prod"][idx] = predict_hybrid_v2_prod(s, use_blendshapes=True)
            preds_by_regime["regime_487_bs_ear"]["hybrid_v2_2_squint"][idx] = predict_hybrid_v22(
                s, use_blendshapes=True, squint_bs_gain=v22_bs_g, squint_ear_gain=v22_ear_g
            )
            leg_pred = clf_leg.predict(s.X_legacy6).astype(np.int32)
            preds_by_regime["regime_487_bs_ear"]["legacy_6feat_rf"][idx] = leg_pred
            p487 = _align_proba(clf_487, s.X_rich487)
            preds_by_regime["regime_487_bs_ear"]["rich_v2_ml_hysteresis"][idx] = apply_prob_hysteresis(p487, s.capture_s, s.ts_ms)
            pad51 = _align_proba(clf_ad51, s.X_adaptive51)
            preds_by_regime["regime_487_bs_ear"]["adaptive_et_hysteresis"][idx] = apply_multiclass_prob_hysteresis(
                pad51, s.capture_s, s.ts_ms
            )

            # 484-row regime (EAR-only fallback)
            preds_by_regime["regime_484_ear_only"]["hybrid_v2_prod"][idx] = predict_hybrid_v2_prod(s, use_blendshapes=False)
            preds_by_regime["regime_484_ear_only"]["hybrid_v2_2_squint"][idx] = predict_hybrid_v22(s, use_blendshapes=False)
            preds_by_regime["regime_484_ear_only"]["legacy_6feat_rf"][idx] = leg_pred
            p484 = _align_proba(clf_484, s.X_rich484)
            preds_by_regime["regime_484_ear_only"]["rich_v2_ml_hysteresis"][idx] = apply_prob_hysteresis(p484, s.capture_s, s.ts_ms)

    results: Dict[str, Dict[str, object]] = {}
    for regime, cand_map in preds_by_regime.items():
        results[regime] = {}
        for cname, plist in cand_map.items():
            assert all(p is not None for p in plist)
            results[regime][cname] = evaluate_predictions(sessions, plist)  # type: ignore[arg-type]

    ranked = rank_benchmark_candidates(results["regime_487_bs_ear"])
    winner = ranked[0]

    summary: Dict[str, object] = {
        "subjects": subjects,
        "num_subjects": len(subjects),
        "num_sessions": len(sessions),
        "lr_augment": bool(lr_augment),
        "adaptive_lr_augment": bool(adaptive_lr_augment or lr_augment),
        "loso_folds": fold_audit,
        "kpis": {
            "max_false_clicks_per_min": KPI_MAX_FALSE_CLICKS_PER_MIN,
            "max_false_pauses_per_min": KPI_MAX_FALSE_PAUSES_PER_MIN,
            "min_wink_recall": KPI_MIN_WINK_RECALL,
            "min_closure_recall": KPI_MIN_CLOSURE_RECALL,
        },
        "benchmarks": results,
        "ranking_487": ranked,
        "recommended_candidate_487": winner,
        "promotion_policy": {
            "live_human_gate_required": True,
            "note": (
                "Offline LOSO metrics select the leading candidate, but any runtime/DLL change MUST pass "
                "real-person live/playback verification by Ahmed/teammates before becoming default, keeping "
                "a one-step revert path (--blink-mode hybrid or restoring previous spec/DLL)."
            ),
        },
    }
    if return_details:
        summary["details"] = {
            "preds_by_regime": preds_by_regime,
            "fold_adaptive_clfs": fold_adaptive_clfs,
        }
    return summary


def format_benchmark_markdown(summary: Dict[str, object]) -> str:
    lines: List[str] = [
        "# Blink / Wink LOSO Benchmark Report",
        "",
        f"- **Subjects ({summary['num_subjects']}):** {', '.join(summary['subjects'])}",
        f"- **Sessions:** {summary['num_sessions']} | **Validation:** Strict Leave-One-Subject-Out (`GroupKFold`) | **L/R Augment:** `{summary.get('lr_augment', False)}` (Adaptive: `{summary.get('adaptive_lr_augment', True)}`)",
        f"- **Recommended 487-Row Candidate (Offline LOSO):** `{summary['recommended_candidate_487']}`",
        "- **Human Gate:** Mandatory live/playback verification required before changing production default (one-step revert preserved).",
        "",
    ]
    for regime, title in [
        ("regime_487_bs_ear", "Primary Regime: 487-Row (ARKit Blendshapes + 3D EAR)"),
        ("regime_484_ear_only", "Fallback Regime: 484-Row (EAR-Only)"),
    ]:
        lines.append(f"## {title}")
        lines.append("")
        lines.append(
            "| Candidate | KPIs | Macro-F1 | Wink Recall (+Prep) | Closure Recall | True FC/m (Total) | True FP/m (Total) | Prep/Rel | Chatter (/100f) |"
        )
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
        for cname, ev in summary["benchmarks"][regime].items():
            em = ev["event_metrics"]
            kpi = "PASS" if ev["kpis_passed"] else "FAIL"
            lines.append(
                f"| `{cname}` | **{kpi}** | {ev['frame_macro_f1']:.4f} | "
                f"{em['combined_wink_recall']*100:.1f}% ({em['wink_recall_with_prepare_anticipation']*100:.1f}%) | "
                f"{em['closure_recall']*100:.1f}% ({em['closure_hits']}/{em['closure_episodes']}) | "
                f"{em['true_false_clicks_per_min']:.3f} ({em['true_false_clicks']}/{em['false_clicks']}) | "
                f"{em['true_false_pauses_per_min']:.3f} ({em['true_false_pauses']}/{em['false_pauses']}) | "
                f"{em['prepare_anticipated_clicks']}c/{em['prepare_anticipated_pauses']}p "
                f"{em['release_tail_clicks']}c/{em['release_tail_pauses']}p | "
                f"{ev['chatter_flips_per_100f']:.2f} |"
            )
        lines.append("")
    return "\n".join(lines)


def export_candidate_dll(
    sessions: Sequence[SessionData],
    *,
    model_kind: str,
    dll_path: str,
    seed: int = 42,
    lr_augment: Optional[bool] = None,
    spec_path: Optional[str] = None,
) -> Dict[str, object]:
    """Train on all provided sessions and export a verified TL2cgen DLL + optional provenance spec."""
    import treelite.sklearn
    import tl2cgen

    abs_dll = os.path.abspath(dll_path)
    prod_default = os.path.abspath(os.path.join(_THIS_DIR, "models", "gesture_model.dll"))
    if os.path.normcase(abs_dll) == os.path.normcase(prod_default):
        raise ValueError(
            "Refusing to overwrite production ai_pipeline/gaze_intent/models/gesture_model.dll directly! "
            "Export to a candidate path first, complete live human verification, then promote explicitly."
        )

    use_lr_aug = (model_kind == "adaptive_et_51") if lr_augment is None else bool(lr_augment)
    if model_kind == "legacy_6feat_rf":
        X, y = _stack_train(sessions, "X_legacy6")
        if use_lr_aug:
            X, y = augment_lr_symmetry(X, y, LEGACY_6_LR_SWAP_PAIRS, LEGACY_6_LR_NEGATE_COLS)
        clf = _make_legacy6_clf(seed)
        feat_names = list(LEGACY_6FEAT_NAMES)
    elif model_kind == "rich_v2_ml_487":
        X, y = _stack_train(sessions, "X_rich487")
        if use_lr_aug:
            X, y = augment_lr_symmetry(X, y, RICH_487_LR_SWAP_PAIRS, RICH_487_LR_NEGATE_COLS)
        clf = _make_rich_clf(seed)
        feat_names = list(RICH_487_FEAT_NAMES)
    elif model_kind == "adaptive_et_51":
        X, y = _stack_train(sessions, "X_adaptive51")
        if use_lr_aug:
            X, y = augment_lr_symmetry(X, y, ADAPTIVE_51_LR_SWAP_PAIRS, ADAPTIVE_51_LR_NEGATE_COLS)
        clf = _make_adaptive_et_clf(seed)
        feat_names = list(ADAPTIVE_51_FEAT_NAMES)
    else:
        raise ValueError(f"Unsupported export model_kind={model_kind!r}")

    clf.fit(X, y)
    clf.n_jobs = 1
    os.makedirs(os.path.dirname(abs_dll), exist_ok=True)
    tl_model = treelite.sklearn.import_model(clf)
    tl2cgen.export_lib(tl_model, toolchain="msvc", libpath=abs_dll, params={"parallel_comp": 4}, verbose=False)

    # Verify Python-vs-DLL parity
    pred = tl2cgen.Predictor(abs_dll)
    sample_X = X[: min(2000, len(X))].astype(np.float32)
    dll_p = np.asarray(pred.predict(tl2cgen.DMatrix(sample_X)), dtype=np.float64).reshape(len(sample_X), -1)
    py_p = _align_proba(clf, sample_X)
    max_diff = float(np.max(np.abs(dll_p - py_p)))
    if max_diff > 1e-5:
        raise RuntimeError(f"Exported DLL parity mismatch: max_diff={max_diff:.3e} > 1e-5")

    def _file_sha256(fpath: str) -> str:
        hf = hashlib.sha256()
        with open(fpath, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                hf.update(chunk)
        return hf.hexdigest()

    dll_sha = _file_sha256(abs_dll)
    info: Dict[str, object] = {
        "schema_version": "blink_adaptive_et_v1",
        "model_kind": model_kind,
        "dll_filename": os.path.basename(abs_dll),
        "dll_path": abs_dll,
        "bytes": os.path.getsize(abs_dll),
        "sha256": dll_sha,
        "num_feature": int(X.shape[1]),
        "num_classes": 4,
        "classes": [int(c) for c in clf.classes_],
        "feature_names": feat_names,
        "seed": int(seed),
        "lr_augment": bool(use_lr_aug),
        "train_rows": int(X.shape[0]),
        "max_py_dll_diff": max_diff,
        "model_params": {
            "estimator": type(clf).__name__,
            "n_estimators": int(clf.n_estimators),
            "max_depth": int(clf.max_depth) if clf.max_depth is not None else None,
            "min_samples_leaf": int(clf.min_samples_leaf),
            "class_weight": clf.class_weight,
        },
        "feature_extractor": {
            "adaptive": True,
            "gate_startup": True,
            "startup_s": ADAPTIVE_STARTUP_S,
            "ema_tau_s": ADAPTIVE_EMA_TAU_S,
            "max_gap_s": HYBRID_MAX_GAP_S,
        },
        "hysteresis": {
            "wink_enter": ADAPTIVE_HYST_WINK_ENTER,
            "cl_enter": ADAPTIVE_HYST_CL_ENTER,
            "exit_thresh": ADAPTIVE_HYST_EXIT_THRESH,
            "ema_tau_s": ADAPTIVE_HYST_EMA_TAU_S,
            "max_gap_s": HYBRID_MAX_GAP_S,
        },
        "state_debouncer_cpp_parity": {
            "wink_onset_s": 0.25,
            "closure_onset_s": 1.0,
            "release_s": 0.0,
            "glitch_tolerance_s": 0.05,
            "max_gap_s": 0.25,
        },
        "training_sessions": [
            {
                "subject_id": s.subject_id,
                "session_id": s.session_id,
                "filename": os.path.basename(s.path),
                "rows": int(len(s.capture_s)),
                "csv_sha256": _file_sha256(s.path) if os.path.isfile(s.path) else "",
            }
            for s in sessions
        ],
    }

    if spec_path:
        abs_spec = os.path.abspath(spec_path)
        os.makedirs(os.path.dirname(abs_spec), exist_ok=True)
        # Store portable relative dll_filename inside spec (never hardcoding machine-specific path)
        spec_doc = {k: v for k, v in info.items() if k != "dll_path"}
        with open(abs_spec, "w", encoding="utf-8") as sf:
            json.dump(spec_doc, sf, indent=2)
            sf.write("\n")
        info["spec_path"] = abs_spec

    return info


# ---------------------------------------------------------------------------
# Realistic Synthetic 3-Subject Dataset Generator for --self-test & CI
# ---------------------------------------------------------------------------
def generate_synthetic_subject_csv(
    out_csv: str,
    *,
    subject_id: str,
    session_id: str,
    base_ear_l: float,
    base_ear_r: float,
    seed: int,
    reps_wink: int = 8,
    reps_closure: int = 6,
    reps_neg: int = 4,
    reps_blink: int = 6,
) -> str:
    """Create a realistic synthetic 30 FPS ``blink_collector_v2`` session covering all 7 cues."""
    rng = random.Random(seed)
    fps = 30.0
    dt = 1.0 / fps

    # Segment plan: (cue_phase, cue_label, duration_s)
    segments: List[Tuple[str, int, float]] = [("neutral", 0, 5.0)]
    cues: List[Tuple[str, int, float]] = (
        [("active_left_wink", 1, 0.75)] * reps_wink
        + [("active_right_wink", 2, 0.75)] * reps_wink
        + [("active_closure", 3, 1.40)] * reps_closure
        + [("active_natural_blink", 0, 0.16)] * reps_blink
        + [("active_downward_gaze", 0, 1.40)] * reps_neg
        + [("active_squint_smile", 0, 1.50)] * reps_neg
        + [("active_head_tilt", 0, 1.50)] * reps_neg
    )
    rng.shuffle(cues)
    for ph, lbl, dur in cues:
        segments.append(("prepare", -1, 0.30))
        segments.append((ph, lbl, dur))
        segments.append(("release", -1, 0.30))
        segments.append(("neutral", 0, 1.00))

    det = HybridBlinkDetector()
    det.is_calibrated = True
    det.baseline_left_ear = base_ear_l
    det.baseline_right_ear = base_ear_r
    det.baseline_bs_left = 0.04
    det.baseline_bs_right = 0.04
    det.baseline_sy = -0.08

    frame_id = 0
    t = 0.0
    with BlinkCollectorCsvWriter(out_csv) as writer:
        for ph, lbl, dur in segments:
            n_frames = max(1, int(round(dur * fps)))
            for _ in range(n_frames):
                frame_id += 1
                t += dt
                ts_ms = int(round(t * 1000.0))
                j = lambda s: rng.gauss(0.0, s)

                # Default relaxed neutral eyes
                nl, nr = 1.0 + j(0.02), 1.0 + j(0.02)
                bs_bl_l, bs_bl_r = 0.04 + abs(j(0.01)), 0.04 + abs(j(0.01))
                bs_ld_l, bs_ld_r = 0.05 + abs(j(0.01)), 0.05 + abs(j(0.01))
                bs_sq_l, bs_sq_r = 0.05 + abs(j(0.01)), 0.05 + abs(j(0.01))
                bs_wd_l, bs_wd_r = 0.04 + abs(j(0.01)), 0.04 + abs(j(0.01))
                sx, sy = 0.50 + j(0.02), -0.08 + j(0.01)
                hp, hy, hr = j(1.5), j(2.0), j(1.0)

                if ph == "active_left_wink":
                    nl, nr = 0.30 + j(0.03), 0.86 + j(0.03)
                    bs_bl_l, bs_bl_r = 0.86 + j(0.04), 0.14 + j(0.03)
                    bs_ld_l, bs_ld_r = 0.42 + j(0.04), 0.08 + j(0.02)
                    bs_sq_l, bs_sq_r = 0.32 + j(0.04), 0.14 + j(0.03)
                elif ph == "active_right_wink":
                    nl, nr = 0.86 + j(0.03), 0.30 + j(0.03)
                    bs_bl_l, bs_bl_r = 0.14 + j(0.03), 0.86 + j(0.04)
                    bs_ld_l, bs_ld_r = 0.08 + j(0.02), 0.42 + j(0.04)
                    bs_sq_l, bs_sq_r = 0.14 + j(0.03), 0.32 + j(0.04)
                elif ph == "active_closure":
                    nl, nr = 0.27 + j(0.02), 0.28 + j(0.02)
                    bs_bl_l, bs_bl_r = 0.90 + j(0.03), 0.89 + j(0.03)
                    bs_ld_l, bs_ld_r = 0.48 + j(0.04), 0.48 + j(0.04)
                    bs_sq_l, bs_sq_r = 0.22 + j(0.03), 0.22 + j(0.03)
                elif ph == "active_natural_blink":
                    nl, nr = 0.32 + j(0.03), 0.33 + j(0.03)
                    bs_bl_l, bs_bl_r = 0.85 + j(0.04), 0.84 + j(0.04)
                    bs_ld_l, bs_ld_r = 0.35 + j(0.04), 0.35 + j(0.04)
                elif ph == "active_downward_gaze":
                    nl, nr = 0.72 + j(0.03), 0.73 + j(0.03)
                    bs_bl_l, bs_bl_r = 0.28 + j(0.03), 0.27 + j(0.03)
                    bs_ld_l, bs_ld_r = 0.65 + j(0.04), 0.64 + j(0.04)
                    sy, hp = 0.10 + j(0.015), 5.0 + j(1.5)
                elif ph == "active_squint_smile":
                    nl, nr = 0.58 + j(0.02), 0.57 + j(0.02)
                    bs_bl_l, bs_bl_r = 0.45 + j(0.02), 0.46 + j(0.02)
                    bs_sq_l, bs_sq_r = 0.73 + j(0.03), 0.74 + j(0.03)
                elif ph == "active_head_tilt":
                    nl, nr = 0.78 + j(0.03), 0.77 + j(0.03)
                    bs_bl_l, bs_bl_r = 0.20 + j(0.03), 0.20 + j(0.03)
                    bs_ld_l, bs_ld_r = 0.34 + j(0.03), 0.34 + j(0.03)
                    sy, hp = 0.02 + j(0.01), 22.0 + j(2.0)

                nl = max(0.15, nl)
                nr = max(0.15, nr)
                bs = tuple(
                    _clamp01(v)
                    for v in (bs_bl_l, bs_bl_r, bs_ld_l, bs_ld_r, bs_sq_l, bs_sq_r, bs_wd_l, bs_wd_r)
                )
                raw_l, raw_r = nl * base_ear_l, nr * base_ear_r
                h_state, _, _, _, _, _ = det.step(raw_l, raw_r, hp, sy, ts_ms, bs, capture_s=t)
                row = build_collector_row(
                    subject_id=subject_id,
                    session_id=session_id,
                    frame_id=frame_id,
                    ts_ms=ts_ms,
                    capture_s=t,
                    detected=1,
                    cue_label=lbl,
                    cue_phase=ph,
                    raw_ear_l=raw_l,
                    raw_ear_r=raw_r,
                    base_ear_l=base_ear_l,
                    base_ear_r=base_ear_r,
                    norm_ear_l=nl,
                    norm_ear_r=nr,
                    blendshapes=bs,
                    sx=sx,
                    sy=sy,
                    head_pitch_deg=hp,
                    head_yaw_deg=hy,
                    head_roll_deg=hr,
                    hybrid_state=h_state,
                )
                writer.write_row(row)
    return out_csv


def run_self_test() -> Dict[str, object]:
    """Generate 3 synthetic subjects in a temp dir, QA-validate them, and run full LOSO benchmark."""
    with tempfile.TemporaryDirectory(prefix="blink_loso_selftest_") as tmpdir:
        specs = [
            ("synth_a", "20261215_000001", 0.26, 0.27, 101),
            ("synth_b", "20261215_000002", 0.31, 0.30, 202),
            ("synth_c", "20261215_000003", 0.23, 0.24, 303),
        ]
        csv_paths: List[str] = []
        for subj, sess_id, bl, br, s_seed in specs:
            p = os.path.join(tmpdir, f"blink_v2_{subj}_{sess_id}.csv")
            generate_synthetic_subject_csv(
                p, subject_id=subj, session_id=sess_id, base_ear_l=bl, base_ear_r=br, seed=s_seed
            )
            qa = validate_csv_file(p, min_wink_frames=100, min_closure_frames=100, min_neutral_frames=400)
            if not qa.passed:
                raise RuntimeError(f"Self-test synthetic CSV failed QA ({subj}): {qa.errors}")
            csv_paths.append(p)

        sessions = [load_session_csv(p) for p in csv_paths]
        summary = run_loso_benchmark(sessions, seed=42)
        return summary


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="LOSO Blink/Wink Trainer & Multi-Candidate Event-Level Benchmark.")
    ap.add_argument("--inputs", nargs="*", default=[], help="One or more blink_v2 CSV paths.")
    ap.add_argument("--dir", dest="directory", default=None, help="Directory containing blink_v2_*.csv files.")
    ap.add_argument("--report-dir", default=None, help="Directory to write JSON & Markdown benchmark reports.")
    ap.add_argument("--seed", type=int, default=42, help="Random seed.")
    ap.add_argument(
        "--lr-augment",
        action="store_true",
        help="Enable training-fold-only L/R horizontal symmetry augmentation.",
    )
    ap.add_argument(
        "--export-dll",
        default=None,
        help="Optional explicit candidate DLL path (refuses overwriting production gesture_model.dll directly).",
    )
    ap.add_argument(
        "--export-kind",
        choices=("legacy_6feat_rf", "rich_v2_ml_487", "adaptive_et_51"),
        default="adaptive_et_51",
        help="Model type to export when --export-dll is supplied.",
    )
    ap.add_argument(
        "--export-spec",
        default=None,
        help="Optional companion spec JSON path when --export-dll is supplied (defaults to <dll_stem>_spec.json).",
    )
    ap.add_argument("--self-test", action="store_true", help="Run built-in 3-subject synthetic LOSO self-test.")
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.self_test:
        summary = run_self_test()
        print(format_benchmark_markdown(summary))
        print(
            f"[SELF-TEST PASS] Recommended 487-row candidate: {summary['recommended_candidate_487']} | "
            f"v2_prod false_pauses={summary['benchmarks']['regime_487_bs_ear']['hybrid_v2_prod']['event_metrics']['false_pauses']} -> "
            f"v2_2_squint false_pauses={summary['benchmarks']['regime_487_bs_ear']['hybrid_v2_2_squint']['event_metrics']['false_pauses']}"
        )
        return 0

    paths = discover_csv_paths(args.inputs, args.directory)
    if not paths:
        print("No blink_v2 CSV inputs provided. Use --inputs, --dir, or --self-test.", file=sys.stderr)
        return 1

    sessions = [load_session_csv(p) for p in paths]
    summary = run_loso_benchmark(sessions, seed=args.seed, lr_augment=args.lr_augment)
    md = format_benchmark_markdown(summary)
    print(md)

    if args.report_dir:
        out_dir = os.path.abspath(args.report_dir)
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "blink_loso_benchmark.json"), "w", encoding="utf-8") as jf:
            json.dump(summary, jf, indent=2)
            jf.write("\n")
        with open(os.path.join(out_dir, "blink_loso_benchmark.md"), "w", encoding="utf-8") as mf:
            mf.write(md + "\n")

    if args.export_dll:
        spec_out = args.export_spec or (os.path.splitext(args.export_dll)[0] + "_spec.json")
        export_info = export_candidate_dll(
            sessions,
            model_kind=args.export_kind,
            dll_path=args.export_dll,
            seed=args.seed,
            lr_augment=(True if args.lr_augment else None),
            spec_path=spec_out,
        )
        print(f"\n[EXPORTED CANDIDATE DLL] {json.dumps(export_info, indent=2)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
