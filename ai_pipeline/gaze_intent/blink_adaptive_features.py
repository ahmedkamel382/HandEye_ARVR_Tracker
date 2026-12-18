"""Single-source-of-truth causal 51-feature blink/wink extractor & multiclass hysteresis.

Shared directly by BOTH:
  - ``ai_pipeline/gaze_intent/train_blink_model.py`` (offline LOSO training & replay)
  - ``ai_pipeline/gaze_intent/gaze_intent.py`` (live frame-by-frame ``--blink-mode adaptive_ml``)

Guarantees zero train/serve skew: batch session extraction drives the exact same
``Adaptive51StreamExtractor.step()`` and ``MulticlassProbHysteresis.step()`` methods
used during real-time webcam inference, with strict causality (frame ``t`` depends
exclusively on frames ``<= t`` and never peeks at future frames or labels).
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import statistics
from collections import deque
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

# ---------------------------------------------------------------------------
# Canonical 51-Feature Schema & L/R Horizontal-Symmetry Map
# ---------------------------------------------------------------------------
ADAPTIVE_51_FEAT_NAMES: Tuple[str, ...] = (
    "norm_ear_l", "norm_ear_r", "rel_ear_l", "rel_ear_r",
    "rel_ear_diff_rl", "rel_ear_min", "rel_ear_max", "norm_ear_diff_rl",
    "bs_blink_l", "bs_blink_r", "dbl_l", "dbl_r",
    "dbl_diff_lr", "dbl_min", "dbl_max",
    "dld_l", "dld_r", "dsq_l", "dsq_r", "dwd_l", "dwd_r",
    "dbl_minus_dld_mean", "dbl_minus_dsq_mean",
    "dbl_max_over_dsq_max", "dbl_min_over_dld_mean",
    "dsy", "dhead_pitch_deg", "head_yaw_deg",
    "rel_ear_l_m12", "rel_ear_r_m12", "rel_ear_l_min12", "rel_ear_r_min12", "rel_ear_l_vel12", "rel_ear_r_vel12",
    "dbl_l_m12", "dbl_r_m12", "dbl_l_max12", "dbl_r_max12", "dbl_l_vel12", "dbl_r_vel12",
    "rel_ear_l_m28", "rel_ear_r_m28", "rel_ear_l_min28", "rel_ear_r_min28",
    "dbl_l_m28", "dbl_r_m28", "dbl_l_min28", "dbl_r_min28",
    "dbl_m28_diff_lr", "rel_ear_m28_diff_rl", "dbl_min28_bilateral",
)

ADAPTIVE_51_LR_SWAP_PAIRS: Tuple[Tuple[int, int], ...] = (
    (0, 1), (2, 3), (8, 9), (10, 11), (15, 16), (17, 18), (19, 20),
    (28, 29), (30, 31), (32, 33), (34, 35), (36, 37), (38, 39),
    (40, 41), (42, 43), (44, 45), (46, 47),
)
ADAPTIVE_51_LR_NEGATE_COLS: Tuple[int, ...] = (4, 7, 12, 27, 48, 49)

# Locked causal baseline & temporal window constants
ADAPTIVE_STARTUP_S = 2.5
ADAPTIVE_EMA_TAU_S = 12.0
ADAPTIVE_FAST_CATCHUP_TAU_S = 0.5
ADAPTIVE_FAST_CATCHUP_MIN_OPEN = 15
ADAPTIVE_STARTUP_MIN_OPEN = 5
ADAPTIVE_MAX_GAP_S = 0.250

# Locked nested-CV consensus hysteresis thresholds (from 16-session 5-subject nested CV)
ADAPTIVE_HYST_WINK_ENTER = 0.60
ADAPTIVE_HYST_CL_ENTER = 0.58
ADAPTIVE_HYST_EXIT_THRESH = 0.38
ADAPTIVE_HYST_EMA_TAU_S = 0.06

# Calibration metadata sanity thresholds (prevents unperformed Stage 2/3 cal_closed from poisoning runtime)
CAL_CLOSED_MIN_BS_DELTA = 0.15
CAL_CLOSED_MAX_NORM_EAR = 0.75
CAL_DG_MIN_LOOKDOWN = 0.15


def validate_extended_calibration_meta(meta: Optional[Dict[str, object]]) -> Dict[str, bool]:
    """Validate optional ``*_meta.json`` 3-stage calibration bounds before any consumer trusts them.

    Catches sessions where a user kept eyes open during Stage 2 closure calibration
    (e.g., ``cal_closed_bs_blink - cal_open_bs_blink < 0.15``) so downstream consumers
    fall back cleanly to the causal adaptive baseline.
    """
    out = {"cal_open_valid": False, "cal_closed_valid": False, "cal_dg_valid": False}
    if not isinstance(meta, dict):
        return out

    def _f(key: str) -> Optional[float]:
        v = meta.get(key)
        if v is None:
            return None
        try:
            fv = float(v)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        return fv if math.isfinite(fv) else None

    ol, or_ = _f("cal_open_ear_l"), _f("cal_open_ear_r")
    obl, obr = _f("cal_open_bs_blink_l"), _f("cal_open_bs_blink_r")
    if ol is not None and or_ is not None and obl is not None and obr is not None:
        if 0.10 <= ol <= 0.60 and 0.10 <= or_ <= 0.60 and 0.0 <= obl <= 0.60 and 0.0 <= obr <= 0.60:
            out["cal_open_valid"] = True

    cl, cr = _f("cal_closed_norm_ear_l"), _f("cal_closed_norm_ear_r")
    cbl, cbr = _f("cal_closed_bs_blink_l"), _f("cal_closed_bs_blink_r")
    if out["cal_open_valid"] and cl is not None and cr is not None and cbl is not None and cbr is not None:
        assert obl is not None and obr is not None
        if (
            (cbl - obl) >= CAL_CLOSED_MIN_BS_DELTA
            and (cbr - obr) >= CAL_CLOSED_MIN_BS_DELTA
            and cl <= CAL_CLOSED_MAX_NORM_EAR
            and cr <= CAL_CLOSED_MAX_NORM_EAR
        ):
            out["cal_closed_valid"] = True

    dldl, dldr = _f("cal_dg_bs_lookdown_l"), _f("cal_dg_bs_lookdown_r")
    dnerl, dnerr = _f("cal_dg_norm_ear_l"), _f("cal_dg_norm_ear_r")
    if dldl is not None and dldr is not None and dnerl is not None and dnerr is not None:
        if (
            0.0 <= dldl <= 1.0
            and 0.0 <= dldr <= 1.0
            and max(dldl, dldr) >= CAL_DG_MIN_LOOKDOWN
            and 0.05 <= dnerl <= 1.5
            and 0.05 <= dnerr <= 1.5
        ):
            out["cal_dg_valid"] = True

    return out


class _CausalTimeWindow:
    """Strictly causal trailing time-window accumulator (mean, min, max, delta)."""

    __slots__ = ("win_s", "q_t", "q_v", "s_val")

    def __init__(self, win_s: float) -> None:
        self.win_s = float(win_s)
        self.q_t: deque[float] = deque()
        self.q_v: deque[float] = deque()
        self.s_val: float = 0.0

    def clear(self) -> None:
        self.q_t.clear()
        self.q_v.clear()
        self.s_val = 0.0

    def update(self, t_s: float, val: float) -> Tuple[float, float, float, float]:
        self.q_t.append(t_s)
        self.q_v.append(val)
        self.s_val += val
        while len(self.q_t) > 1 and (t_s - self.q_t[0]) > self.win_s:
            self.q_t.popleft()
            self.s_val -= self.q_v.popleft()
        w_mean = self.s_val / len(self.q_v)
        w_min = min(self.q_v)
        w_max = max(self.q_v)
        w_delta = val - self.q_v[0]
        return w_mean, w_min, w_max, w_delta


class Adaptive51StreamExtractor:
    """Stateful, strictly causal 51-feature extractor for streaming and batch replay.

    Handles both posture-relaxation drift (Haitham/Bassel) and post-Stage-3 taskbar
    gaze return (Karim ``s3_normal``) via an open-eye-gated startup median plus fast
    initial open-eye catch-up (``tau=0.5s`` until 15 open frames) transitioning into
    a slow open-eye EMA (``tau=12.0s``). Zero labels and zero future frames are used.
    """

    def __init__(
        self,
        *,
        adaptive: bool = True,
        gate_startup: bool = True,
        startup_s: float = ADAPTIVE_STARTUP_S,
        tau_s: float = ADAPTIVE_EMA_TAU_S,
        fast_catchup_tau_s: float = ADAPTIVE_FAST_CATCHUP_TAU_S,
        max_gap_s: float = ADAPTIVE_MAX_GAP_S,
    ) -> None:
        self.adaptive = bool(adaptive)
        self.gate_startup = bool(gate_startup)
        self.startup_s = float(startup_s)
        self.tau_s = float(tau_s)
        self.fast_catchup_tau_s = float(fast_catchup_tau_s)
        self.max_gap_s = float(max_gap_s)
        self.reset()

    def reset(self) -> None:
        self._has_started = False
        self._t0 = 0.0
        self._last_t: Optional[float] = None
        self._locked_startup = False

        self._raw_bs: List[Tuple[float, ...]] = []
        self._raw_nl: List[float] = []
        self._raw_nr: List[float] = []
        self._raw_sy: List[float] = []
        self._raw_pitch: List[float] = []

        self._open_bs: List[Tuple[float, ...]] = []
        self._open_nl: List[float] = []
        self._open_nr: List[float] = []
        self._open_sy: List[float] = []
        self._open_pitch: List[float] = []
        self._open_count: int = 0

        self.cur_bs: List[float] = [0.0] * 8
        self.cur_ner: List[float] = [1.0, 1.0]
        self.cur_sy: float = 0.0
        self.cur_pitch: float = 0.0

        self._w_nl12 = _CausalTimeWindow(0.12)
        self._w_nr12 = _CausalTimeWindow(0.12)
        self._w_bl12 = _CausalTimeWindow(0.12)
        self._w_br12 = _CausalTimeWindow(0.12)
        self._w_nl28 = _CausalTimeWindow(0.28)
        self._w_nr28 = _CausalTimeWindow(0.28)
        self._w_bl28 = _CausalTimeWindow(0.28)
        self._w_br28 = _CausalTimeWindow(0.28)

    def reset_temporal_windows(self) -> None:
        """Clear trailing temporal windows (e.g. on face tracking loss) while keeping learned baseline."""
        self._last_t = None
        for w in (
            self._w_nl12, self._w_nr12, self._w_bl12, self._w_br12,
            self._w_nl28, self._w_nr28, self._w_bl28, self._w_br28,
        ):
            w.clear()

    def step(
        self,
        t_s: float,
        norm_ear_l: float,
        norm_ear_r: float,
        blendshapes: Sequence[float],
        sy: float,
        head_pitch_deg: float,
        head_yaw_deg: float,
    ) -> np.ndarray:
        """Consume one strictly causal frame observation and return shape ``(51,)`` float32 features."""
        t = float(t_s)
        nl = float(norm_ear_l)
        nr = float(norm_ear_r)
        bs = tuple(float(blendshapes[k]) for k in range(8))
        sy_f = float(sy)
        hp_f = float(head_pitch_deg)
        hy_f = float(head_yaw_deg)

        if not self._has_started:
            self._has_started = True
            self._t0 = t
            self.cur_bs = list(bs)
            self.cur_ner = [nl, nr]
            self.cur_sy = sy_f
            self.cur_pitch = hp_f

        bl_l, bl_r = bs[0], bs[1]
        ld_l, ld_r = bs[2], bs[3]
        is_open_sym = (
            nl > 0.62 and nr > 0.62 and abs(nl - nr) < 0.16
            and bl_l < 0.48 and bl_r < 0.48 and abs(bl_l - bl_r) < 0.18
        )
        is_startup_open = (
            is_open_sym
            and nl > 0.72 and nr > 0.72
            and bl_l < 0.40 and bl_r < 0.40
            and ld_l < 0.50 and ld_r < 0.50
        )

        # 1. Determine causal baseline active for THIS frame (never uses future frames)
        if not self._locked_startup and (t - self._t0) <= self.startup_s:
            self._raw_bs.append(bs)
            self._raw_nl.append(nl)
            self._raw_nr.append(nr)
            self._raw_sy.append(sy_f)
            self._raw_pitch.append(hp_f)
            if self.gate_startup and is_startup_open:
                self._open_bs.append(bs)
                self._open_nl.append(nl)
                self._open_nr.append(nr)
                self._open_sy.append(sy_f)
                self._open_pitch.append(hp_f)
                self._open_count = len(self._open_nl)

            if self.gate_startup and len(self._open_nl) >= ADAPTIVE_STARTUP_MIN_OPEN:
                self.cur_bs = [float(statistics.median(row[k] for row in self._open_bs)) for k in range(8)]
                self.cur_ner = [float(statistics.median(self._open_nl)), float(statistics.median(self._open_nr))]
                self.cur_sy = float(statistics.median(self._open_sy))
                self.cur_pitch = float(statistics.median(self._open_pitch))
            else:
                self.cur_bs = [float(statistics.median(row[k] for row in self._raw_bs)) for k in range(8)]
                self.cur_ner = [float(statistics.median(self._raw_nl)), float(statistics.median(self._raw_nr))]
                self.cur_sy = float(statistics.median(self._raw_sy))
                self.cur_pitch = float(statistics.median(self._raw_pitch))

            b_bs = tuple(self.cur_bs)
            b_nl, b_nr = self.cur_ner[0], self.cur_ner[1]
            b_sy, b_pitch = self.cur_sy, self.cur_pitch
        else:
            self._locked_startup = True
            b_bs = tuple(self.cur_bs)
            b_nl, b_nr = self.cur_ner[0], self.cur_ner[1]
            b_sy, b_pitch = self.cur_sy, self.cur_pitch

            if self.adaptive and self._last_t is not None and is_open_sym:
                dt = max(0.0, min(self.max_gap_s, t - self._last_t))
                eff_tau = self.tau_s
                if self.gate_startup and self._open_count < ADAPTIVE_FAST_CATCHUP_MIN_OPEN and is_startup_open:
                    self._open_count += 1
                    eff_tau = self.fast_catchup_tau_s
                alpha = 1.0 - math.exp(-dt / max(eff_tau, 1e-3))
                one_m = 1.0 - alpha
                for k in range(8):
                    self.cur_bs[k] = one_m * self.cur_bs[k] + alpha * bs[k]
                self.cur_ner[0] = one_m * self.cur_ner[0] + alpha * nl
                self.cur_ner[1] = one_m * self.cur_ner[1] + alpha * nr
                self.cur_sy = one_m * self.cur_sy + alpha * sy_f
                self.cur_pitch = one_m * self.cur_pitch + alpha * hp_f

        # 2. Reset rolling temporal windows on tracking gap (> max_gap_s) or timestamp jump back
        if self._last_t is not None:
            dt_win = t - self._last_t
            if dt_win > self.max_gap_s or dt_win < 0.0:
                for w in (
                    self._w_nl12, self._w_nr12, self._w_bl12, self._w_br12,
                    self._w_nl28, self._w_nr28, self._w_bl28, self._w_br28,
                ):
                    w.clear()
        self._last_t = t

        # 3. Relative EAR & baseline-subtracted blendshape observables
        r_nl = nl / (b_nl if b_nl > 0.45 else 0.45)
        r_nr = nr / (b_nr if b_nr > 0.45 else 0.45)
        dbl_l = bs[0] - b_bs[0]
        dbl_r = bs[1] - b_bs[1]
        dld_l = bs[2] - b_bs[2]
        dld_r = bs[3] - b_bs[3]
        dsq_l = bs[4] - b_bs[4]
        dsq_r = bs[5] - b_bs[5]
        dwd_l = bs[6] - b_bs[6]
        dwd_r = bs[7] - b_bs[7]

        dbl_mean = 0.5 * (dbl_l + dbl_r)
        dld_mean = 0.5 * (dld_l + dld_r)
        dsq_mean = 0.5 * (dsq_l + dsq_r)
        dbl_max = dbl_l if dbl_l >= dbl_r else dbl_r
        dbl_min = dbl_l if dbl_l <= dbl_r else dbl_r
        dsq_max = dsq_l if dsq_l >= dsq_r else dsq_r
        r_min = r_nl if r_nl <= r_nr else r_nr
        r_max = r_nl if r_nl >= r_nr else r_nr

        # 4. FPS-normalized causal rolling windows (120ms onset/velocity & 280ms hold floor)
        nl_m12, nl_min12, _, nl_vel12 = self._w_nl12.update(t, r_nl)
        nr_m12, nr_min12, _, nr_vel12 = self._w_nr12.update(t, r_nr)
        bl_m12, _, bl_max12, bl_vel12 = self._w_bl12.update(t, dbl_l)
        br_m12, _, br_max12, br_vel12 = self._w_br12.update(t, dbl_r)

        nl_m28, nl_min28, _, _ = self._w_nl28.update(t, r_nl)
        nr_m28, nr_min28, _, _ = self._w_nr28.update(t, r_nr)
        bl_m28, bl_min28, _, _ = self._w_bl28.update(t, dbl_l)
        br_m28, br_min28, _, _ = self._w_br28.update(t, dbl_r)

        return np.array([
            nl, nr, r_nl, r_nr,
            r_nr - r_nl, r_min, r_max, nr - nl,
            bs[0], bs[1], dbl_l, dbl_r,
            dbl_l - dbl_r, dbl_min, dbl_max,
            dld_l, dld_r, dsq_l, dsq_r, dwd_l, dwd_r,
            dbl_mean - dld_mean,
            dbl_mean - dsq_mean,
            dbl_max / (0.15 + (dsq_max if dsq_max > 0.0 else 0.0)),
            dbl_min / (0.15 + (dld_mean if dld_mean > 0.0 else 0.0)),
            sy_f - b_sy, hp_f - b_pitch, hy_f,
            nl_m12, nr_m12, nl_min12, nr_min12, nl_vel12, nr_vel12,
            bl_m12, br_m12, bl_max12, br_max12, bl_vel12, br_vel12,
            nl_m28, nr_m28, nl_min28, nr_min28,
            bl_m28, br_m28, bl_min28, br_min28,
            bl_m28 - br_m28, nr_m28 - nl_m28,
            bl_min28 if bl_min28 <= br_min28 else br_min28,
        ], dtype=np.float32)


def extract_adaptive51_batch(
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
    startup_s: float = ADAPTIVE_STARTUP_S,
    tau_s: float = ADAPTIVE_EMA_TAU_S,
) -> np.ndarray:
    """Batch replay driving ``Adaptive51StreamExtractor.step()`` for bit-identical train/serve parity."""
    n = len(times_s)
    out = np.empty((n, len(ADAPTIVE_51_FEAT_NAMES)), dtype=np.float32)
    ext = Adaptive51StreamExtractor(
        adaptive=adaptive,
        gate_startup=gate_startup,
        startup_s=startup_s,
        tau_s=tau_s,
    )
    for i in range(n):
        out[i] = ext.step(
            float(times_s[i]),
            float(norm_ear_l[i]),
            float(norm_ear_r[i]),
            blendshapes[i],
            float(sy[i]),
            float(head_pitch_deg[i]),
            float(head_yaw_deg[i]),
        )
    return out


class MulticlassProbHysteresis:
    """Stateful causal 4-class EMA + class-specific enter/exit hysteresis (resets on >250ms gaps)."""

    def __init__(
        self,
        *,
        wink_enter: float = ADAPTIVE_HYST_WINK_ENTER,
        cl_enter: float = ADAPTIVE_HYST_CL_ENTER,
        exit_thresh: float = ADAPTIVE_HYST_EXIT_THRESH,
        ema_tau_s: float = ADAPTIVE_HYST_EMA_TAU_S,
        max_gap_s: float = ADAPTIVE_MAX_GAP_S,
    ) -> None:
        self.wink_enter = float(wink_enter)
        self.cl_enter = float(cl_enter)
        self.exit_thresh = float(exit_thresh)
        self.ema_tau_s = float(ema_tau_s)
        self.max_gap_s = float(max_gap_s)
        self.reset()

    def reset(self) -> None:
        self._has_smooth = False
        self._last_t: Optional[float] = None
        self.ema = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
        self.state: int = 0

    def step(self, probs_4: Sequence[float], t_s: float) -> Tuple[int, np.ndarray]:
        p = np.asarray(probs_4, dtype=np.float64).reshape(4)
        t = float(t_s)
        if not np.all(np.isfinite(p)):
            self.reset()
            return 0, self.ema.copy()

        if not self._has_smooth or self._last_t is None:
            self.ema = p.copy()
            self._has_smooth = True
        else:
            dt = t - self._last_t
            if dt <= 0.0 or dt > self.max_gap_s:
                self.ema = p.copy()
                self.state = 0
            else:
                alpha = 1.0 - math.exp(-dt / max(self.ema_tau_s, 1e-3))
                self.ema = (1.0 - alpha) * self.ema + alpha * p
        self._last_t = t

        e = self.ema
        st = self.state
        if st == 0:
            if e[3] >= self.cl_enter and e[3] >= e[1] and e[3] >= e[2]:
                st = 3
            elif e[1] >= self.wink_enter and e[1] > e[2]:
                st = 1
            elif e[2] >= self.wink_enter and e[2] > e[1]:
                st = 2
        elif e[st] < self.exit_thresh:
            st = 0
            if e[3] >= self.cl_enter and e[3] >= e[1] and e[3] >= e[2]:
                st = 3
            elif e[1] >= self.wink_enter and e[1] > e[2]:
                st = 1
            elif e[2] >= self.wink_enter and e[2] > e[1]:
                st = 2

        self.state = st
        return st, e.copy()


def apply_multiclass_prob_hysteresis_batch(
    probs: np.ndarray,
    times_s: np.ndarray,
    *,
    wink_enter: float = ADAPTIVE_HYST_WINK_ENTER,
    cl_enter: float = ADAPTIVE_HYST_CL_ENTER,
    exit_thresh: float = ADAPTIVE_HYST_EXIT_THRESH,
    ema_tau_s: float = ADAPTIVE_HYST_EMA_TAU_S,
    max_gap_s: float = ADAPTIVE_MAX_GAP_S,
) -> np.ndarray:
    """Batch replay driving ``MulticlassProbHysteresis.step()`` for bit-identical train/serve parity."""
    n = len(times_s)
    out = np.zeros(n, dtype=np.int32)
    hyst = MulticlassProbHysteresis(
        wink_enter=wink_enter,
        cl_enter=cl_enter,
        exit_thresh=exit_thresh,
        ema_tau_s=ema_tau_s,
        max_gap_s=max_gap_s,
    )
    for i in range(n):
        st, _ = hyst.step(probs[i], float(times_s[i]))
        out[i] = st
    return out


class NativeTreeliteClassifier:
    """Zero-copy ``ctypes`` loader for TL2cgen classifier DLLs (1:1 mirror of ``core_engine/include/tl_model.hpp``).

    Queries ``get_num_feature``, ``get_num_target``, ``get_num_class(int32_t*)``,
    ``get_threshold_type``, and ``get_leaf_output_type`` at load time so both ``float32``
    and ``float64`` Treelite ABIs work identically with microsecond per-frame latency.
    """

    def __init__(
        self,
        dll_path: str,
        *,
        expected_features: int = len(ADAPTIVE_51_FEAT_NAMES),
        expected_classes: int = 4,
        expected_sha256: Optional[str] = None,
    ) -> None:
        abs_path = os.path.abspath(dll_path)
        if not os.path.isfile(abs_path):
            raise FileNotFoundError(f"Treelite classifier DLL not found: {abs_path}")
        if expected_sha256:
            hf = hashlib.sha256()
            with open(abs_path, "rb") as fh:
                for chunk in iter(lambda: fh.read(65536), b""):
                    hf.update(chunk)
            actual_sha = hf.hexdigest()
            if actual_sha.lower() != str(expected_sha256).lower():
                raise ValueError(
                    f"DLL SHA-256 mismatch for {os.path.basename(abs_path)}: "
                    f"expected {str(expected_sha256)[:12]}..., got {actual_sha[:12]}..."
                )

        self.dll_path = abs_path
        self._lib = ctypes.CDLL(abs_path)

        try:
            fn_num_feat = self._lib.get_num_feature
            fn_num_tgt = self._lib.get_num_target
            fn_num_cls = self._lib.get_num_class
            fn_thr_type = self._lib.get_threshold_type
            fn_leaf_type = self._lib.get_leaf_output_type
            fn_predict = self._lib.predict
        except AttributeError as exc:
            raise RuntimeError(f"DLL is missing required TL2cgen exports: {abs_path}") from exc

        fn_num_feat.argtypes = []
        fn_num_feat.restype = ctypes.c_int32
        fn_num_tgt.argtypes = []
        fn_num_tgt.restype = ctypes.c_int32
        fn_num_cls.argtypes = [ctypes.POINTER(ctypes.c_int32)]
        fn_num_cls.restype = None
        fn_thr_type.argtypes = []
        fn_thr_type.restype = ctypes.c_char_p
        fn_leaf_type.argtypes = []
        fn_leaf_type.restype = ctypes.c_char_p
        fn_predict.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        fn_predict.restype = None

        self.num_feature = int(fn_num_feat())
        self.num_target = int(fn_num_tgt())
        if self.num_feature != int(expected_features):
            raise ValueError(
                f"DLL {os.path.basename(abs_path)} expects {self.num_feature} features, "
                f"expected {expected_features}"
            )
        if self.num_target < 1 or self.num_target > 16:
            raise ValueError(f"Unsupported num_target={self.num_target} in {abs_path}")

        nc_arr = (ctypes.c_int32 * 16)()
        fn_num_cls(nc_arr)
        self.num_class = int(nc_arr[0])
        if self.num_class != int(expected_classes):
            raise ValueError(
                f"DLL {os.path.basename(abs_path)} outputs {self.num_class} classes, "
                f"expected {expected_classes}"
            )

        self.threshold_type = (fn_thr_type() or b"float32").decode("ascii", errors="replace")
        self.leaf_output_type = (fn_leaf_type() or b"float32").decode("ascii", errors="replace")
        self._in_dtype = np.float64 if self.threshold_type == "float64" else np.float32
        self._out_dtype = np.float64 if self.leaf_output_type == "float64" else np.float32

        self._predict_fn = fn_predict
        self._in_buf = np.zeros(self.num_feature, dtype=self._in_dtype)
        self._out_buf = np.zeros(self.num_target * self.num_class + 8, dtype=self._out_dtype)

    def predict_proba_one(self, features: Sequence[float]) -> np.ndarray:
        """Predict class probabilities for a single 1-D feature vector (shape ``(num_class,)``, float64)."""
        arr = np.asarray(features, dtype=self._in_dtype).reshape(-1)
        if arr.size != self.num_feature or not np.all(np.isfinite(arr)):
            out = np.zeros(self.num_class, dtype=np.float64)
            out[0] = 1.0
            return out
        np.copyto(self._in_buf, arr)
        self._out_buf.fill(0.0)
        self._predict_fn(self._in_buf.ctypes.data, 0, self._out_buf.ctypes.data)
        probs = self._out_buf[: self.num_class].astype(np.float64, copy=True)
        if not np.all(np.isfinite(probs)):
            out = np.zeros(self.num_class, dtype=np.float64)
            out[0] = 1.0
            return out
        return probs


def load_adaptive_blink_spec(spec_path: str) -> Dict[str, object]:
    """Read and minimally validate ``blink_adaptive_et_spec.json``."""
    abs_spec = os.path.abspath(spec_path)
    if not os.path.isfile(abs_spec):
        raise FileNotFoundError(f"Adaptive blink spec not found: {abs_spec}")
    with open(abs_spec, "r", encoding="utf-8") as sf:
        doc = json.load(sf)
    if not isinstance(doc, dict) or int(doc.get("num_feature", -1)) != len(ADAPTIVE_51_FEAT_NAMES):
        raise ValueError(f"Invalid adaptive blink spec feature count in {abs_spec}")
    if tuple(doc.get("feature_names", ())) != ADAPTIVE_51_FEAT_NAMES:
        raise ValueError(f"Adaptive blink spec feature order mismatch in {abs_spec}")
    return doc
