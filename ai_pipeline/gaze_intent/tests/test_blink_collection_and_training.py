"""Regression tests for Phase A Blink/Wink Collection, QA Validation & LOSO Training.

Covers:
  1. End-to-end mocked ``DataCollector.run()`` (proving L376 5-tuple unpack never crashes,
     ``capture_s`` drives HybridBlinkDetector EMA, periodic CSV flush works, ``r`` recalibrates,
     ``GuidedCueSchedule`` traverses all 7 cues, output CSV passes QA, and ``*_meta.json`` matches).
  2. CLI argument guards & backward compatibility of ``default_session_output_path`` / new cues.
  3. ``validate_blink_dataset.py`` positive & adverse failure modes (schema, subject_01, NaN,
     out-of-range blendshapes, non-monotonic timestamps, low FPS, swapped left/right polarity).
  4. ``train_blink_model.py`` LOSO zero-leakage folds, C++-parity ``EyeStateDebouncer`` timing,
     4-candidate x 2-regime finite benchmark, squint suppression improvement, and ``--self-test``.
  5. ``wink_trainer.ipynb`` JSON validity, deprecation banner, and absence of ``models/models/`` bug.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
import types
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pytest

GAZE_DIR = Path(__file__).resolve().parents[1]
if str(GAZE_DIR) not in sys.path:
    sys.path.insert(0, str(GAZE_DIR))

import blink_adaptive_features as baf  # noqa: E402
import gaze_intent as gi  # noqa: E402
import train_blink_model as tbm  # noqa: E402
import validate_blink_dataset as vbd  # noqa: E402
import wink_data_collector as wdc  # noqa: E402
from gaze_intent import EYE_BLENDSHAPE_NAMES, LEFT_EYE, LEFT_IRIS, RIGHT_EYE, RIGHT_IRIS  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers for mocked DataCollector.run()
# ---------------------------------------------------------------------------
def _make_face_landmarks(ear_l: float, ear_r: float) -> List[types.SimpleNamespace]:
    """Build 478 normalized face landmarks with exact pixel-scaled 3D EARs on a 640x480 frame."""
    lms = [types.SimpleNamespace(x=0.5, y=0.5, z=0.0) for _ in range(478)]
    w, h = 640.0, 480.0

    def _place_eye(indices: Tuple[int, ...], cx: float, cy: float, ear: float) -> None:
        # Horizontal span = 0.08 * 640 = 51.2 px; vertical span = ear * 51.2 px -> dy = (ear*51.2)/480
        half_dx = 0.04
        half_dy = (ear * (2.0 * half_dx * w)) / (2.0 * h)
        p1, p2, p3, p4, p5, p6 = indices
        lms[p1] = types.SimpleNamespace(x=cx - half_dx, y=cy, z=0.0)
        lms[p4] = types.SimpleNamespace(x=cx + half_dx, y=cy, z=0.0)
        lms[p2] = types.SimpleNamespace(x=cx - half_dx * 0.35, y=cy - half_dy, z=0.0)
        lms[p3] = types.SimpleNamespace(x=cx + half_dx * 0.35, y=cy - half_dy, z=0.0)
        lms[p6] = types.SimpleNamespace(x=cx - half_dx * 0.35, y=cy + half_dy, z=0.0)
        lms[p5] = types.SimpleNamespace(x=cx + half_dx * 0.35, y=cy + half_dy, z=0.0)

    _place_eye(LEFT_EYE, 0.35, 0.45, ear_l)
    _place_eye(RIGHT_EYE, 0.65, 0.45, ear_r)
    lms[LEFT_IRIS] = types.SimpleNamespace(x=0.35, y=0.45, z=0.0)
    lms[RIGHT_IRIS] = types.SimpleNamespace(x=0.65, y=0.45, z=0.0)
    return lms


def _make_bs_objects(vals: Tuple[float, ...]) -> List[types.SimpleNamespace]:
    return [types.SimpleNamespace(category_name=name, score=float(v)) for name, v in zip(EYE_BLENDSHAPE_NAMES, vals)]


class _FakeCapture:
    def __init__(self, max_frames: int) -> None:
        self.max_frames = max_frames
        self.count = 0
        self.opened = True
        self._frame = np.zeros((480, 640, 3), dtype=np.uint8)

    def isOpened(self) -> bool:
        return self.opened and self.count < self.max_frames

    def read(self):
        if self.count >= self.max_frames:
            return False, None
        self.count += 1
        return True, self._frame.copy()

    def release(self) -> None:
        self.opened = False


class _CueResponsiveDetector:
    """Fake FaceLandmarker returning realistic landmarks/blendshapes matching the collector's cue."""

    def __init__(self, phase_getter) -> None:
        self._phase_getter = phase_getter
        self.closed = False

    def detect_for_video(self, _mp_image, _ts_ms: int):
        ph = self._phase_getter()
        base = 0.28
        if ph == "active_left_wink":
            ear_l, ear_r = base * 0.30, base * 0.88
            bs = (0.86, 0.12, 0.40, 0.08, 0.30, 0.12, 0.02, 0.05)
        elif ph == "active_right_wink":
            ear_l, ear_r = base * 0.88, base * 0.30
            bs = (0.12, 0.86, 0.08, 0.40, 0.12, 0.30, 0.05, 0.02)
        elif ph == "active_closure":
            ear_l, ear_r = base * 0.28, base * 0.28
            bs = (0.90, 0.89, 0.45, 0.45, 0.20, 0.20, 0.01, 0.01)
        elif ph == "active_downward_gaze":
            ear_l, ear_r = base * 0.74, base * 0.74
            bs = (0.25, 0.25, 0.65, 0.65, 0.10, 0.10, 0.02, 0.02)
        elif ph == "active_natural_blink":
            ear_l, ear_r = base * 0.35, base * 0.35
            bs = (0.82, 0.82, 0.32, 0.32, 0.12, 0.12, 0.02, 0.02)
        elif ph == "active_squint_smile":
            ear_l, ear_r = base * 0.60, base * 0.60
            bs = (0.42, 0.42, 0.08, 0.08, 0.72, 0.72, 0.01, 0.01)
        elif ph == "active_head_tilt":
            ear_l, ear_r = base * 0.80, base * 0.80
            bs = (0.18, 0.18, 0.30, 0.30, 0.08, 0.08, 0.03, 0.03)
        else:
            ear_l, ear_r = base, base
            bs = (0.04, 0.04, 0.05, 0.05, 0.05, 0.05, 0.04, 0.04)

        return types.SimpleNamespace(
            face_landmarks=[_make_face_landmarks(ear_l, ear_r)],
            facial_transformation_matrixes=[np.eye(4, dtype=np.float32)],
            face_blendshapes=[_make_bs_objects(bs)],
        )

    def close(self) -> None:
        self.closed = True


# ---------------------------------------------------------------------------
# 1. DataCollector.run() mocked end-to-end + L376 + capture_s + guided + meta
# ---------------------------------------------------------------------------
class TestDataCollectorEndToEnd:
    def test_mocked_guided_run_exercises_l376_recalibrate_flush_and_passes_qa(self, tmp_path):
        out_csv = tmp_path / "blink_v2_karim_smoke.csv"
        clock = [100.0]
        dt = 1.0 / 30.0
        recalibrated_once = [False]
        beep_events: List[str] = []
        captured_step_kwargs: List[Optional[float]] = []

        def fake_clock() -> float:
            clock[0] += dt
            return clock[0]

        collector_ref: List[wdc.DataCollector] = []

        def current_phase() -> str:
            if not collector_ref:
                return "neutral"
            c = collector_ref[0]
            if not c.hybrid_blink.is_calibrated:
                return "neutral"
            _, ph = c.cue_sm.current(max(0.0, clock[0] - 100.0))
            return ph

        detector = _CueResponsiveDetector(current_phase)

        def fake_display(_frame, hud_info: Dict[str, object]) -> int:
            # Trigger one 'r' recalibration right after first calibration completes
            if hud_info["calibrated"] and not recalibrated_once[0]:
                recalibrated_once[0] = True
                return ord("r")
            if hud_info["schedule_finished"]:
                return ord("q")
            return 255

        collector = wdc.DataCollector(
            output_file=str(out_csv),
            subject_id="karim",
            session_id="20261215_160000",
            session_tag="s1_smoke",
            glasses="clear",
            lighting="normal",
            guided=True,
            timing_preset="default",
            reps_wink=2,
            reps_closure=1,
            reps_neg=1,
            reps_blink=1,
            neutral_warmup_s=1.0,
            rest_s=0.3,
            seed=7,
            flush_every=30,
            cap_factory=lambda _idx: _FakeCapture(max_frames=3000),
            detector_factory=lambda: detector,
            clock_fn=fake_clock,
            display_fn=fake_display,
            beep_fn=lambda k: beep_events.append(k),
        )
        collector_ref.append(collector)

        # Spy on HybridBlinkDetector.step to confirm capture_s is explicitly passed
        orig_step = collector.hybrid_blink.step

        def spy_step(*args, **kwargs):
            captured_step_kwargs.append(kwargs.get("capture_s"))
            return orig_step(*args, **kwargs)

        collector.hybrid_blink.step = spy_step  # type: ignore[method-assign]

        meta = collector.run()
        assert detector.closed is True
        assert meta["completed_cleanly"] is True
        assert meta["subject_id"] == "karim"
        assert meta["glasses"] == "clear"
        assert meta["recalibration_count"] == 1
        assert meta["guided_completed_all"] is True
        assert meta["written_rows"] > 200
        assert collector.last_flush_count >= 3
        assert len(captured_step_kwargs) == meta["written_rows"]
        assert all(v is not None and v >= 0.0 for v in captured_step_kwargs)
        assert "completed" in beep_events

        # Verify all 7 cues were traversed by guided schedule
        assert meta["cue_counts"] == {
            "left_wink": 2,
            "right_wink": 2,
            "closure": 1,
            "downward_gaze": 1,
            "natural_blink": 1,
            "squint_smile": 1,
            "head_tilt": 1,
        }

        # Verify metadata sidecar file & SHA-256
        mpath = Path(wdc.meta_sidecar_path(str(out_csv)))
        assert mpath.is_file()
        disk_meta = json.loads(mpath.read_text(encoding="utf-8"))
        actual_sha = hashlib.sha256(out_csv.read_bytes()).hexdigest()
        assert disk_meta["csv_sha256"] == actual_sha

        # Output CSV must pass post-recording QA validator cleanly
        qa = vbd.validate_csv_file(
            str(out_csv),
            min_wink_frames=20,
            min_closure_frames=20,
            min_neutral_frames=50,
            min_fps=15.0,
        )
        assert qa.passed, f"QA failed unexpectedly: {qa.errors}"
        assert qa.median_left_wink_bs_diff is not None and qa.median_left_wink_bs_diff > 0.5
        assert qa.median_right_wink_bs_diff is not None and qa.median_right_wink_bs_diff > 0.5
        assert qa.median_closure_min_bs is not None and qa.median_closure_min_bs > 0.8

    def test_extended_startup_calibration_captures_open_closed_and_dg_meta_and_passes_qa(self, tmp_path, monkeypatch):
        # 1. Verify --skip-range-calibration CLI flag & updated taskbar/light-squint prompt wording
        args_default = wdc.parse_cli_args(["--subject-id", "haitham", "--guided"])
        assert args_default.skip_range_calibration is False
        args_skip = wdc.parse_cli_args(["--subject-id", "haitham", "--guided", "--skip-range-calibration"])
        assert args_skip.skip_range_calibration is True

        captured_kwargs: Dict[str, object] = {}

        class _StubCollector:
            def __init__(self, **kwargs):
                captured_kwargs.update(kwargs)

            def run(self):
                return {}

        monkeypatch.setattr(wdc, "DataCollector", _StubCollector)
        assert wdc.main(["--subject-id", "haitham", "--guided"]) == 0
        assert captured_kwargs["extended_calibration"] is True
        captured_kwargs.clear()
        assert wdc.main(["--subject-id", "haitham", "--guided", "--skip-range-calibration"]) == 0
        assert captured_kwargs["extended_calibration"] is False
        monkeypatch.undo()

        assert "taskbar" in wdc.CUE_DISPLAY_PROMPTS["downward_gaze"].lower()
        assert "keyboard" not in wdc.CUE_DISPLAY_PROMPTS["downward_gaze"].lower()
        assert "visibly open" in wdc.CUE_DISPLAY_PROMPTS["squint_smile"].lower()
        dg_speech = wdc.format_heads_up_speech(wdc.ScheduledCueItem("downward_gaze", 0, 1, 3))
        sq_speech = wdc.format_heads_up_speech(wdc.ScheduledCueItem("squint_smile", 1, 1, 3))
        assert "taskbar" in dg_speech.lower() and "keyboard" not in dg_speech.lower()
        assert "visibly open" in sq_speech.lower()

        # 2. Run mocked 3-stage startup calibration end-to-end and verify all cal_open_*, cal_closed_*, cal_dg_* keys
        out_csv = tmp_path / "blink_v2_haitham_extcal.csv"
        clock = [200.0]
        dt = 1.0 / 30.0
        seen_stages: List[str] = []
        voiced: List[str] = []

        def fake_clock() -> float:
            clock[0] += dt
            return clock[0]

        stage_ref = ["open"]
        collector_ref: List[wdc.DataCollector] = []

        def current_phase() -> str:
            if stage_ref[0] == "closure":
                return "active_closure"
            if stage_ref[0] == "downward_gaze":
                return "active_downward_gaze"
            if not collector_ref or stage_ref[0] != "done":
                return "neutral"
            _, ph = collector_ref[0].cue_sm.current(max(0.0, clock[0] - 200.0))
            return ph

        def fake_display(_frame, hud_info: Dict[str, object]) -> int:
            st = str(hud_info.get("calibration_stage", ""))
            stage_ref[0] = st
            if not seen_stages or seen_stages[-1] != st:
                seen_stages.append(st)
            if hud_info["schedule_finished"]:
                return ord("q")
            return 255

        collector = wdc.DataCollector(
            output_file=str(out_csv),
            subject_id="haitham",
            session_id="20261217_010000",
            session_tag="s3_extcal",
            glasses="none",
            lighting="normal",
            guided=True,
            timing_preset="default",
            reps_wink=2,
            reps_closure=1,
            reps_neg=1,
            reps_blink=1,
            neutral_warmup_s=1.0,
            rest_s=0.3,
            seed=19,
            extended_calibration=True,
            cap_factory=lambda _idx: _FakeCapture(max_frames=3500),
            detector_factory=lambda: _CueResponsiveDetector(current_phase),
            clock_fn=fake_clock,
            display_fn=fake_display,
            voice_fn=lambda txt: voiced.append(txt),
            enable_beep=False,
        )
        collector_ref.append(collector)
        meta = collector.run()

        assert seen_stages == ["open", "closure", "downward_gaze", "done"]
        assert meta["calibration_extended"] is True
        assert wdc.VOICE_CALIBRATION_CLOSURE in voiced
        assert wdc.VOICE_CALIBRATION_DOWNWARD_GAZE in voiced

        # Verify all requested calibration metadata keys are present & physically realistic
        for k in (
            "cal_open_ear_l", "cal_open_ear_r", "cal_open_bs_blink_l", "cal_open_bs_blink_r",
            "cal_open_sy", "cal_open_head_pitch_deg",
            "cal_closed_ear_l", "cal_closed_ear_r", "cal_closed_norm_ear_l", "cal_closed_norm_ear_r",
            "cal_closed_bs_blink_l", "cal_closed_bs_blink_r",
            "cal_dg_bs_lookdown_l", "cal_dg_bs_lookdown_r", "cal_dg_bs_blink_l", "cal_dg_bs_blink_r",
            "cal_dg_norm_ear_l", "cal_dg_norm_ear_r", "cal_dg_sy", "cal_dg_head_pitch_deg",
        ):
            assert meta[k] is not None and np.isfinite(float(meta[k])), f"Missing or non-finite {k}"

        assert float(meta["cal_closed_bs_blink_l"]) > 0.80
        assert float(meta["cal_closed_ear_l"]) < float(meta["cal_open_ear_l"]) * 0.5
        assert float(meta["cal_dg_bs_lookdown_l"]) > 0.55
        assert float(meta["cal_dg_norm_ear_l"]) > 0.60

        # Sidecar JSON + CSV must pass post-recording QA validator cleanly
        qa = vbd.validate_csv_file(
            str(out_csv),
            min_wink_frames=20,
            min_closure_frames=20,
            min_neutral_frames=50,
            min_fps=15.0,
        )
        assert qa.passed, f"Extended-calibration session failed QA: {qa.errors}"


# ---------------------------------------------------------------------------
# 2. CLI & Backward Compatibility Tests
# ---------------------------------------------------------------------------
class TestCollectorCliAndBackwardCompat:
    def test_cli_refuses_default_subject_without_override(self):
        with pytest.raises(SystemExit):
            wdc.parse_cli_args(["--subject-id", "subject_01"])

        args_ok = wdc.parse_cli_args(["--subject-id", "subject_01", "--allow-default-subject"])
        assert args_ok.subject_id == "subject_01"

        args_real = wdc.parse_cli_args([
            "--subject-id", "karim", "--guided", "--glasses", "thick", "--lighting", "dim"
        ])
        assert args_real.subject_id == "karim"
        assert args_real.guided is True
        assert args_real.glasses == "thick"
        assert args_real.lighting == "dim"

        # --glasses aliases normalize cleanly to canonical choices
        args_off = wdc.parse_cli_args(["--subject-id", "karim", "--glasses", "off"])
        assert args_off.glasses == "none"
        args_on = wdc.parse_cli_args(["--subject-id", "karim", "--glasses", "on"])
        assert args_on.glasses == "clear"

        # --reps N overrides all 4 guided rep counts for quick smoke tests
        args_reps = wdc.parse_cli_args(["--subject-id", "ahmed", "--guided", "--reps", "1"])
        assert (
            args_reps.reps_wink,
            args_reps.reps_closure,
            args_reps.reps_neg,
            args_reps.reps_blink,
        ) == (1, 1, 1, 1)

        # Default guided schedule sums to 56 cues (10+10+8+10+6+6+6) in 21 mini-blocks (block_size=3)
        args_def = wdc.parse_cli_args(["--subject-id", "ahmed", "--guided"])
        sched = wdc.GuidedCueSchedule(
            reps_wink=args_def.reps_wink,
            reps_closure=args_def.reps_closure,
            reps_neg=args_def.reps_neg,
            reps_blink=args_def.reps_blink,
            block_size=args_def.block_size,
            block_rest_s=args_def.block_rest_s,
            rest_s=args_def.rest_s,
            self_paced=args_def.self_paced,
        )
        assert sched.total_cues == 56
        assert sched.total_blocks == 21
        assert sched.block_size == 3
        assert sched.block_rest_s == pytest.approx(3.0)
        assert sched.rest_s == pytest.approx(1.5)
        assert all(1 <= b_len <= 3 for _, b_len in sched._blocks)
        for i in range(1, len(sched._blocks)):
            assert sched._blocks[i][0] != sched._blocks[i - 1][0]

        # Verify generous release-tail buffers (1.80s standard, 1.20s natural_blink)
        for cname in ("left_wink", "right_wink", "closure", "downward_gaze", "squint_smile", "head_tilt"):
            assert wdc.HUMAN_GUIDED_CUE_SPECS[cname].release_s == pytest.approx(1.80)
        assert wdc.HUMAN_GUIDED_CUE_SPECS["natural_blink"].release_s == pytest.approx(1.20)

        # Audio & self-paced CLI flags parse cleanly
        args_sp = wdc.parse_cli_args([
            "--subject-id", "ahmed", "--guided", "--self-paced", "--block-size", "2",
            "--block-rest-s", "4.0", "--rest-s", "2.5", "--no-voice", "--no-beep",
        ])
        assert args_sp.self_paced is True
        assert args_sp.block_size == 2
        assert args_sp.block_rest_s == pytest.approx(4.0)
        assert args_sp.rest_s == pytest.approx(2.5)
        assert args_sp.no_voice is True
        assert args_sp.no_beep is True

    def test_no_mirror_cli_flag_and_frame_orientation(self, tmp_path, monkeypatch):
        # 1. CLI default preserves mirroring (no_mirror=False); --no-mirror disables it.
        args_default = wdc.parse_cli_args(["--subject-id", "omar"])
        assert args_default.no_mirror is False

        args_nomirror = wdc.parse_cli_args(["--subject-id", "omar", "--no-mirror"])
        assert args_nomirror.no_mirror is True

        # 2. Verify main() forwards mirror_frame=False when --no-mirror is passed.
        captured_kwargs: Dict[str, object] = {}

        class _StubCollector:
            def __init__(self, **kwargs):
                captured_kwargs.update(kwargs)

            def run(self):
                return {}

        monkeypatch.setattr(wdc, "DataCollector", _StubCollector)
        rc = wdc.main(["--subject-id", "omar", "--no-mirror"])
        assert rc == 0
        assert captured_kwargs["mirror_frame"] is False

        # Restore real DataCollector for end-to-end pixel orientation check.
        monkeypatch.undo()

        # Build an asymmetric BGR frame: left half = blue-heavy (200, 10, 20), right half = red-heavy (10, 20, 220)
        asym_frame = np.zeros((120, 160, 3), dtype=np.uint8)
        asym_frame[:, :80] = (200, 10, 20)
        asym_frame[:, 80:] = (10, 20, 220)

        class _AsymCapture:
            def __init__(self) -> None:
                self.count = 0
                self.opened = True

            def isOpened(self) -> bool:
                return self.opened and self.count < 5

            def read(self):
                if self.count >= 5:
                    return False, None
                self.count += 1
                return True, asym_frame.copy()

            def release(self) -> None:
                self.opened = False

        def _run_with_mirror(mirror_flag: bool, tag: str):
            seen_rgb_left_red: List[int] = []
            seen_rgb_right_red: List[int] = []
            seen_disp_left_bgr: List[Tuple[int, int, int]] = []

            class _SpyDetector(_CueResponsiveDetector):
                def detect_for_video(self, mp_image, ts_ms: int):
                    arr = mp_image.numpy_view()
                    # Sample top-left & top-right corners (unobscured by centered fixation HUD)
                    seen_rgb_left_red.append(int(arr[0, 0, 0]))
                    seen_rgb_right_red.append(int(arr[0, -1, 0]))
                    return super().detect_for_video(mp_image, ts_ms)

            def _disp(frame, _hud):
                seen_disp_left_bgr.append(tuple(int(v) for v in frame[0, 0]))
                return ord("q")

            out_csv = tmp_path / f"blink_v2_omar_{tag}.csv"
            col = wdc.DataCollector(
                output_file=str(out_csv),
                subject_id="omar",
                session_id=f"20261216_{tag}",
                mirror_frame=mirror_flag,
                guided=False,
                cap_factory=lambda _idx: _AsymCapture(),
                detector_factory=lambda: _SpyDetector(lambda: "neutral"),
                clock_fn=lambda: 10.0,
                display_fn=_disp,
                enable_voice=False,
                enable_beep=False,
            )
            meta = col.run()
            return meta, seen_rgb_left_red[0], seen_rgb_right_red[0], seen_disp_left_bgr[0]

        # Default mirror_frame=True flips horizontally: right half (BGR 10,20,220 -> RGB 220,20,10) moves to x=0
        meta_m, l_r_m, r_r_m, disp_m = _run_with_mirror(True, "mirrored")
        assert meta_m["mirror_frame"] is True
        assert (l_r_m, r_r_m) == (220, 20)
        assert disp_m == (10, 20, 220)

        # --no-mirror (mirror_frame=False) preserves raw frame: left half (BGR 200,10,20 -> RGB 20,10,200) stays at x=0
        meta_nm, l_r_nm, r_r_nm, disp_nm = _run_with_mirror(False, "nomirror")
        assert meta_nm["mirror_frame"] is False
        assert (l_r_nm, r_r_nm) == (20, 220)
        assert disp_nm == (200, 10, 20)


# ---------------------------------------------------------------------------
# 2b. VoiceCueEngine (Non-Blocking), Calm Mini-Block Pacing, Self-Paced & R-Rewind
# ---------------------------------------------------------------------------
class TestVoiceAndCalmPacing:
    def test_schedule_emits_heads_up_cue_start_release_start_cue_end_with_block_vs_intra_rest(self):
        sm = wdc.CueEventStateMachine(wdc.HUMAN_GUIDED_CUE_SPECS)
        sched = wdc.GuidedCueSchedule(
            wdc.HUMAN_GUIDED_CUE_SPECS,
            reps_wink=2,
            reps_closure=0,
            reps_neg=0,
            reps_blink=0,
            neutral_warmup_s=5.0,
            block_rest_s=3.0,
            rest_s=1.5,
            block_size=2,
            seed=11,
        )
        assert sched.total_cues == 4
        assert sched.total_blocks == 2

        events: List[tuple] = []
        speeches: List[str] = []
        t = 0.0
        dt = 0.05
        sched.start(t)
        while not sched.is_finished and t < 40.0:
            ev = sched.update(t, sm)
            if ev is not None:
                events.append((round(t, 2), ev, sched.current_cue_name or sched.next_cue_name))
                if ev == "heads_up" and sched.next_item is not None:
                    speeches.append(wdc.format_heads_up_speech(sched.next_item))
            t += dt

        assert sched.is_finished is True
        ev_names = [e[1] for e in events]
        # 4 cues: heads_up -> cue_start -> release_start -> cue_end (x3) -> ... -> completed
        assert ev_names == [
            "heads_up", "cue_start", "release_start", "cue_end",
            "heads_up", "cue_start", "release_start", "cue_end",
            "heads_up", "cue_start", "release_start", "cue_end",
            "heads_up", "cue_start", "release_start", "completed",
        ]
        # New blocks get full heads-up, same-block repeats get short "again"
        assert speeches[0].startswith("Next: 2 ")
        assert speeches[1].endswith("again")
        assert speeches[2].startswith("Next: 2 ")
        assert speeches[3].endswith("again")

        # Verify intra-block rest (~1.5s) between cue 1 end and cue 2 start,
        # and inter-block rest (~3.0s) between cue 2 end and cue 3 start.
        cue1_end_t = events[3][0]
        cue2_start_t = events[5][0]
        cue2_end_t = events[7][0]
        cue3_start_t = events[9][0]
        assert 1.4 <= (cue2_start_t - cue1_end_t) <= 1.65
        assert 2.9 <= (cue3_start_t - cue2_end_t) <= 3.15

    def test_self_paced_holds_in_neutral_until_space_pressed(self, tmp_path):
        out_csv = tmp_path / "blink_v2_ahmed_selfpaced.csv"
        clock = [50.0]
        dt = 1.0 / 30.0
        voiced: List[str] = []
        space_presses = [0]
        wait_frames_before_space = [0]

        def fake_clock() -> float:
            clock[0] += dt
            return clock[0]

        collector_ref: List[wdc.DataCollector] = []

        def current_phase() -> str:
            if not collector_ref or not collector_ref[0].hybrid_blink.is_calibrated:
                return "neutral"
            _, ph = collector_ref[0].cue_sm.current(max(0.0, clock[0] - 50.0))
            return ph

        def fake_display(_frame, hud_info: Dict[str, object]) -> int:
            if hud_info["schedule_finished"]:
                return ord("q")
            if hud_info["awaiting_user_go"]:
                wait_frames_before_space[0] += 1
                # Wait 10 frames (~0.33s) in neutral to prove schedule does NOT auto-trigger
                if wait_frames_before_space[0] >= 10:
                    wait_frames_before_space[0] = 0
                    space_presses[0] += 1
                    return ord(" ")
            return 255

        collector = wdc.DataCollector(
            output_file=str(out_csv),
            subject_id="ahmed",
            session_id="20261215_174000",
            guided=True,
            timing_preset="default",
            reps_wink=1,
            reps_closure=0,
            reps_neg=0,
            reps_blink=0,
            neutral_warmup_s=0.5,
            self_paced=True,
            seed=3,
            cap_factory=lambda _idx: _FakeCapture(max_frames=1000),
            detector_factory=lambda: _CueResponsiveDetector(current_phase),
            clock_fn=fake_clock,
            display_fn=fake_display,
            voice_fn=lambda txt: voiced.append(txt),
            enable_beep=False,
        )
        collector_ref.append(collector)
        meta = collector.run()

        assert meta["guided_completed_all"] is True
        assert meta["self_paced"] is True
        assert space_presses[0] == 2  # 1 left_wink + 1 right_wink
        assert meta["cue_counts"]["left_wink"] == 1
        assert meta["cue_counts"]["right_wink"] == 1
        assert any("Press Space when ready." in s for s in voiced)
        assert any(s == "Hold now" for s in voiced)
        assert any(s == "Relax" for s in voiced)

    def test_recalibrate_mid_cue_rewinds_in_flight_without_losing_or_double_counting(self, tmp_path):
        out_csv = tmp_path / "blink_v2_ahmed_rewind.csv"
        clock = [20.0]
        dt = 1.0 / 30.0
        recal_triggered = [False]

        def fake_clock() -> float:
            clock[0] += dt
            return clock[0]

        collector_ref: List[wdc.DataCollector] = []

        def current_phase() -> str:
            if not collector_ref or not collector_ref[0].hybrid_blink.is_calibrated:
                return "neutral"
            _, ph = collector_ref[0].cue_sm.current(max(0.0, clock[0] - 20.0))
            return ph

        def fake_display(_frame, hud_info: Dict[str, object]) -> int:
            if hud_info["schedule_finished"]:
                return ord("q")
            # Interrupt right inside the first active cue with 'R'
            if not recal_triggered[0] and str(hud_info["cue_phase"]).startswith("active_"):
                recal_triggered[0] = True
                return ord("r")
            return 255

        collector = wdc.DataCollector(
            output_file=str(out_csv),
            subject_id="ahmed",
            session_id="20261215_174500",
            guided=True,
            timing_preset="default",
            reps_wink=1,
            reps_closure=1,
            reps_neg=0,
            reps_blink=0,
            neutral_warmup_s=0.5,
            block_rest_s=0.4,
            rest_s=0.3,
            seed=5,
            cap_factory=lambda _idx: _FakeCapture(max_frames=1500),
            detector_factory=lambda: _CueResponsiveDetector(current_phase),
            clock_fn=fake_clock,
            display_fn=fake_display,
            enable_voice=False,
            enable_beep=False,
        )
        collector_ref.append(collector)
        meta = collector.run()

        assert recal_triggered[0] is True
        assert meta["recalibration_count"] == 1
        assert meta["guided_completed_all"] is True
        # Interrupted cue was retried and completed exactly once (never skipped or double-counted)
        assert meta["cue_counts"]["left_wink"] == 1
        assert meta["cue_counts"]["right_wink"] == 1
        assert meta["cue_counts"]["closure"] == 1

    def test_voice_cue_engine_is_non_blocking_and_closes_cleanly(self):
        import threading
        import time

        caller_tid = threading.get_ident()
        seen_voice: List[tuple] = []
        seen_beep: List[tuple] = []

        def slow_voice(text: str) -> None:
            time.sleep(0.15)
            seen_voice.append((text, threading.get_ident()))

        def slow_beep(kind: str) -> None:
            time.sleep(0.15)
            seen_beep.append((kind, threading.get_ident()))

        engine = wdc.VoiceCueEngine(
            enable_voice=True,
            enable_beep=True,
            voice_fn=slow_voice,
            beep_fn=slow_beep,
        )
        t0 = time.perf_counter()
        engine.speak("Hold now")
        engine.chime("cue_start")
        elapsed = time.perf_counter() - t0
        # Caller MUST return immediately without sleeping for audio I/O
        assert elapsed < 0.05

        engine.close(timeout_s=2.0)
        assert engine.is_closed is True
        assert len(seen_voice) == 1 and seen_voice[0][0] == "Hold now"
        assert seen_voice[0][1] != caller_tid
        assert len(seen_beep) == 1 and seen_beep[0][0] == "cue_start"
        assert seen_beep[0][1] != caller_tid
        # Idempotent second close
        engine.close()

    def test_urgent_relax_dispatches_immediately_bypassing_slow_chime_and_canceling_stale(self):
        import threading
        import time

        relax_seen = threading.Event()
        relax_at = [0.0]
        voice_order: List[str] = []
        first_started = threading.Event()
        unblock_first = threading.Event()

        def controlled_voice(text: str) -> None:
            voice_order.append(text)
            if text == "Blocking heads up":
                first_started.set()
                unblock_first.wait(timeout=1.0)
            elif text == "Relax":
                relax_at[0] = time.perf_counter()
                relax_seen.set()

        def slow_chime(_kind: str) -> None:
            time.sleep(0.30)

        engine = wdc.VoiceCueEngine(
            enable_voice=True,
            enable_beep=True,
            voice_fn=controlled_voice,
            beep_fn=slow_chime,
        )
        try:
            # Start a slow chime AND a currently-speaking phrase
            engine.chime("cue_start")
            engine.speak("Blocking heads up")
            assert first_started.wait(timeout=1.0)
            # Queue stale phrases while speech worker is busy, then emit urgent "Relax"
            engine.speak("Stale phrase 1")
            engine.speak("Stale phrase 2")
            t_relax = time.perf_counter()
            engine.speak("Relax", urgent=True)
            unblock_first.set()
            # "Relax" must dispatch immediately without waiting 0.30s for slow_chime
            assert relax_seen.wait(timeout=0.15)
            assert (relax_at[0] - t_relax) < 0.15
        finally:
            engine.close(timeout_s=2.0)

        assert "Stale phrase 1" not in voice_order
        assert "Stale phrase 2" not in voice_order
        assert voice_order[-1] == "Relax"

    def test_default_session_output_path_backward_and_subject_variants(self, tmp_path):
        legacy = wdc.default_session_output_path(str(tmp_path), "20261215_120000")
        assert legacy.endswith("blink_v2_session_20261215_120000.csv")

        with_subj = wdc.default_session_output_path(str(tmp_path), "20261215_120000", subject_id="omar")
        assert with_subj.endswith("blink_v2_omar_20261215_120000.csv")

        with_tag = wdc.default_session_output_path(
            str(tmp_path), "20261215_120000", subject_id="omar", session_tag="s2_dim"
        )
        assert with_tag.endswith("blink_v2_omar_s2_dim_20261215_120000.csv")

    def test_new_hard_negative_cues_emit_guard_and_zero_active_labels(self):
        sm = wdc.CueEventStateMachine(wdc.HUMAN_GUIDED_CUE_SPECS)
        for cue_name, expected_phase in [
            ("natural_blink", "active_natural_blink"),
            ("squint_smile", "active_squint_smile"),
            ("head_tilt", "active_head_tilt"),
        ]:
            spec = wdc.HUMAN_GUIDED_CUE_SPECS[cue_name]
            sm.trigger(cue_name, 10.0)
            assert sm.current(10.05) == (-1, "prepare")
            assert sm.current(10.0 + spec.prepare_s + 0.05) == (0, expected_phase)
            assert sm.current(10.0 + spec.prepare_s + spec.active_s + 0.05) == (-1, "release")
            assert sm.current(10.0 + spec.total_s + 0.05) == (0, "neutral")


# ---------------------------------------------------------------------------
# 3. Post-Recording QA Validator Tests (Positive + All Adverse Modes)
# ---------------------------------------------------------------------------
class TestValidateBlinkDataset:
    def _make_clean_csv(self, tmp_path: Path, name: str = "blink_v2_bassel_01.csv", subject_id: str = "bassel") -> Path:
        p = tmp_path / name
        tbm.generate_synthetic_subject_csv(
            str(p), subject_id=subject_id, session_id="20261215_101010",
            base_ear_l=0.28, base_ear_r=0.29, seed=123,
            reps_wink=8, reps_closure=5, reps_neg=4, reps_blink=6,
        )
        return p

    def test_clean_csv_passes_cli(self, tmp_path):
        p = self._make_clean_csv(tmp_path)
        json_out = tmp_path / "qa.json"
        rc = vbd.main([str(p), "--json-out", str(json_out)])
        assert rc == 0
        doc = json.loads(json_out.read_text(encoding="utf-8"))
        assert doc["all_passed"] is True

    def test_wildcard_glob_arg_expands_and_passes_cli(self, tmp_path, capsys):
        self._make_clean_csv(tmp_path, name="blink_v2_bassel_s1.csv", subject_id="bassel")
        self._make_clean_csv(tmp_path, name="blink_v2_bassel_s2.csv", subject_id="bassel")
        wildcard_arg = str(tmp_path / "blink_v2_bassel_*.csv")
        json_out = tmp_path / "qa_glob.json"
        rc = vbd.main([wildcard_arg, "--json-out", str(json_out)])
        assert rc == 0
        out = capsys.readouterr().out
        assert "Overall QA Result: PASS (2/2 passed)" in out
        doc = json.loads(json_out.read_text(encoding="utf-8"))
        assert doc["all_passed"] is True
        assert doc["total_count"] == 2
        assert doc["passed_count"] == 2

    def test_legacy_csv_fails(self, tmp_path):
        p = tmp_path / "blink_dataset.csv"
        p.write_text("Timestamp,Left_EAR,Left_Min_10f,Left_Var_10f,Right_EAR,Right_Min_10f,Right_Var_10f,BoundingBox_Area,Label\n1,0.9,0.9,0,0.9,0.9,0,100,0\n", encoding="utf-8")
        rep = vbd.validate_csv_file(str(p))
        assert not rep.passed
        assert any("Header mismatch" in e for e in rep.errors)

    def test_placeholder_subject_01_fails(self, tmp_path):
        p = self._make_clean_csv(tmp_path, subject_id="subject_01")
        rep = vbd.validate_csv_file(str(p))
        assert not rep.passed
        assert any("subject_01" in e for e in rep.errors)

    def test_nan_and_oob_blendshape_fail(self, tmp_path):
        p = self._make_clean_csv(tmp_path)
        rows = list(csv.reader(p.open("r", encoding="utf-8", newline="")))
        hdr = rows[0]
        # Corrupt row 5 with NaN raw_ear_l and row 6 with out-of-range bs_blink_l
        rows[5][hdr.index("raw_ear_l")] = "nan"
        rows[6][hdr.index("bs_blink_l")] = "1.25"
        with p.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        rep = vbd.validate_csv_file(str(p))
        assert not rep.passed
        assert any("non-finite" in e for e in rep.errors)
        assert any("blendshape out of" in e for e in rep.errors)

    def test_non_monotonic_timestamps_and_low_fps_fail(self, tmp_path):
        p = self._make_clean_csv(tmp_path)
        rows = list(csv.reader(p.open("r", encoding="utf-8", newline="")))
        hdr = rows[0]
        ts_i, cap_i = hdr.index("ts_ms"), hdr.index("capture_s")
        # Duplicate timestamp + stretch capture_s to 5 FPS
        rows[10][ts_i] = rows[9][ts_i]
        for idx in range(1, len(rows)):
            rows[idx][cap_i] = f"{idx * 0.20:.6f}"
        with p.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        rep = vbd.validate_csv_file(str(p))
        assert not rep.passed
        assert any("Non-monotonic ts_ms" in e for e in rep.errors)
        assert any("Effective FPS" in e for e in rep.errors)

    def test_swapped_eye_polarity_fails_with_hint(self, tmp_path):
        p = self._make_clean_csv(tmp_path)
        rows = list(csv.reader(p.open("r", encoding="utf-8", newline="")))
        hdr = rows[0]
        bl_i, br_i = hdr.index("bs_blink_l"), hdr.index("bs_blink_r")
        for r in rows[1:]:
            r[bl_i], r[br_i] = r[br_i], r[bl_i]
        with p.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        rep = vbd.validate_csv_file(str(p))
        assert not rep.passed
        assert any("Left wink polarity" in e for e in rep.errors)
        assert any("Right wink polarity" in e for e in rep.errors)
        assert any("swapped" in h.lower() for h in rep.hints)

    def test_equal_capture_s_warns_when_ts_strict_and_backward_or_bad_ts_fails(self, tmp_path):
        p = self._make_clean_csv(tmp_path, name="blink_v2_karim_eq0.csv", subject_id="karim")
        rows = list(csv.reader(p.open("r", encoding="utf-8", newline="")))
        hdr = rows[0]
        cap_i = hdr.index("capture_s")
        ts_i = hdr.index("ts_ms")
        # Inject 10 legacy Windows time.monotonic() dt==0.0 collisions while ts_ms stays strictly increasing
        for r_idx in range(20, 40, 2):
            rows[r_idx][cap_i] = rows[r_idx - 1][cap_i]
        with p.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)

        # Also add a companion meta.json with guided_completed_all=False to verify transparent warning
        mpath = Path(wdc.meta_sidecar_path(str(p)))
        mpath.write_text(
            json.dumps({
                "guided_mode": True,
                "guided_completed_all": False,
                "cue_counts": {"left_wink": 6, "right_wink": 10},
                "csv_sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            }),
            encoding="utf-8",
        )
        rep = vbd.validate_csv_file(str(p))
        assert rep.passed, f"Expected PASS with WARN on legacy dt==0.0, got errors={rep.errors}"
        assert rep.equal_capture_s_count == 10
        assert any("dt == 0.0" in w and "time.monotonic()" in w for w in rep.warnings)
        assert any("guided_completed_all=false" in w for w in rep.warnings)

        # Now inject a single backward capture_s (dt < 0.0) -> MUST fail hard
        rows[50][cap_i] = f"{float(rows[49][cap_i]) - 0.005:.6f}"
        with p.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        mpath.unlink()
        rep_back = vbd.validate_csv_file(str(p))
        assert not rep_back.passed
        assert any("Backward capture_s" in e for e in rep_back.errors)

        # Restore capture_s backward row, corrupt ts_ms equal -> MUST fail hard (dt==0 cannot warn with bad ts_ms)
        rows[50][cap_i] = rows[49][cap_i]
        rows[50][ts_i] = rows[49][ts_i]
        with p.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        rep_ts = vbd.validate_csv_file(str(p))
        assert not rep_ts.passed
        assert any("Non-monotonic ts_ms" in e for e in rep_ts.errors)
        assert any("dt == 0.0" in e for e in rep_ts.errors)

    def test_baseline_and_ear_compensated_wink_warns_while_inverted_or_weak_fails(self, tmp_path):
        # Case 1: Resting right-eye offset (-0.11) drags raw LW diff down to +0.06 (<0.15),
        # while baseline-adjusted diff is +0.17 (>=0.08) and norm_ear_asym is +0.56 (>=0.15) -> PASS with [WARN].
        p_ok = self._make_clean_csv(tmp_path, name="blink_v2_bassel_asym.csv", subject_id="bassel")
        rows = list(csv.reader(p_ok.open("r", encoding="utf-8", newline="")))
        hdr = rows[0]
        ph_i = hdr.index("cue_phase")
        bl_i, br_i = hdr.index("bs_blink_l"), hdr.index("bs_blink_r")
        nl_i, nr_i = hdr.index("norm_ear_l"), hdr.index("norm_ear_r")
        for r in rows[1:]:
            if r[ph_i] == "neutral":
                r[bl_i] = "0.180000"
                r[br_i] = "0.290000"  # rest_bs_diff = -0.11
            elif r[ph_i] == "active_left_wink":
                r[bl_i] = "0.460000"
                r[br_i] = "0.400000"  # raw = +0.06 (<0.15), adj = +0.17 (>=0.08)
                r[nl_i] = "0.420000"
                r[nr_i] = "0.850000"  # norm_ear_asym = +0.43 (>=0.15)
        with p_ok.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        rep_ok = vbd.validate_csv_file(str(p_ok))
        assert rep_ok.passed, f"Expected compensated PASS with WARN, got errors={rep_ok.errors}"
        assert rep_ok.median_left_wink_bs_diff == pytest.approx(0.06, abs=1e-3)
        assert rep_ok.median_left_wink_bs_diff_adj == pytest.approx(0.17, abs=1e-3)
        assert rep_ok.median_left_wink_near_asym == pytest.approx(0.43, abs=1e-3)
        assert any("accepted via resting-baseline & EAR compensation" in w for w in rep_ok.warnings)

        # Case 2: Weak norm_ear_asym (+0.08 < 0.15) and weak adj (+0.03) -> MUST FAIL hard!
        for r in rows[1:]:
            if r[ph_i] == "active_left_wink":
                r[bl_i] = "0.460000"
                r[br_i] = "0.400000"
                r[nl_i] = "0.750000"
                r[nr_i] = "0.830000"  # norm_ear_asym = +0.08 (<0.15)
        with p_ok.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        rep_weak = vbd.validate_csv_file(str(p_ok))
        assert not rep_weak.passed
        assert any("Left wink polarity/signal failed" in e for e in rep_weak.errors)

        # Case 3: Negative raw polarity (-0.02 <= 0.0) even with strong EAR/adj -> MUST STILL FAIL hard!
        for r in rows[1:]:
            if r[ph_i] == "active_left_wink":
                r[bl_i] = "0.400000"
                r[br_i] = "0.420000"  # raw = -0.02 <= 0 -> never pass compensated!
                r[nl_i] = "0.350000"
                r[nr_i] = "0.850000"
        with p_ok.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)
        rep_neg = vbd.validate_csv_file(str(p_ok))
        assert not rep_neg.passed
        assert any("Left wink polarity/signal failed" in e for e in rep_neg.errors)
        assert any("--no-mirror" in h for h in rep_neg.hints)


# ---------------------------------------------------------------------------
# 4. LOSO Trainer, StateDebouncer & 4-Candidate Benchmark Tests
# ---------------------------------------------------------------------------
class TestTrainBlinkModel:
    def test_eye_state_debouncer_matches_cpp_timing(self):
        # 150ms natural fast blink (state 3) -> 0 actions
        deb = tbm.EyeStateDebouncer()
        actions = []
        for i in range(60):
            t = i / 30.0
            st = 3 if (0.50 <= t <= 0.65) else 0
            _, act = deb.update(st, t)
            if act:
                actions.append((t, act))
        assert actions == []

        # 500ms left wink (state 1) -> exactly 1 LeftClick
        deb.reset()
        actions = []
        for i in range(60):
            t = i / 30.0
            st = 1 if (0.40 <= t <= 0.90) else 0
            _, act = deb.update(st, t)
            if act:
                actions.append((t, act))
        assert len(actions) == 1 and actions[0][1] == "LeftClick"
        assert 0.64 <= actions[0][0] <= 0.72

        # 1400ms sustained closure (state 3) -> exactly 1 TogglePause
        deb.reset()
        actions = []
        for i in range(75):
            t = i / 30.0
            st = 3 if (0.30 <= t <= 1.70) else 0
            _, act = deb.update(st, t)
            if act:
                actions.append((t, act))
        assert len(actions) == 1 and actions[0][1] == "TogglePause"
        assert 1.29 <= actions[0][0] <= 1.37

    def test_self_test_cli_and_loso_invariants(self):
        assert tbm.main(["--self-test"]) == 0
        summary = tbm.run_self_test()
        assert summary["num_subjects"] == 3
        assert len(summary["loso_folds"]) == 3
        for fold in summary["loso_folds"]:
            assert not (set(fold["train_subjects"]) & set(fold["test_subjects"]))

        # Verify all candidates across both regimes have finite metrics
        expected_by_regime = {
            "regime_487_bs_ear": {
                "hybrid_v2_prod",
                "hybrid_v2_2_squint",
                "legacy_6feat_rf",
                "rich_v2_ml_hysteresis",
                "adaptive_et_hysteresis",
            },
            "regime_484_ear_only": {
                "hybrid_v2_prod",
                "hybrid_v2_2_squint",
                "legacy_6feat_rf",
                "rich_v2_ml_hysteresis",
            },
        }
        for regime, expected_keys in expected_by_regime.items():
            bench = summary["benchmarks"][regime]
            assert set(bench.keys()) == expected_keys
            for cname, ev in bench.items():
                assert np.isfinite(ev["frame_macro_f1"]), cname
                em = ev["event_metrics"]
                assert np.isfinite(em["false_clicks_per_min"]), cname
                assert np.isfinite(em["false_pauses_per_min"]), cname
                assert np.isfinite(em["true_false_clicks_per_min"]), cname
                assert np.isfinite(em["true_false_pauses_per_min"]), cname
                assert np.isfinite(em["wink_recall_with_prepare_anticipation"]), cname

        # Prove bs_squint suppression eliminates false pauses on squint hard-negative
        v2_fp = summary["benchmarks"]["regime_487_bs_ear"]["hybrid_v2_prod"]["event_metrics"]["false_pauses"]
        v22_fp = summary["benchmarks"]["regime_487_bs_ear"]["hybrid_v2_2_squint"]["event_metrics"]["false_pauses"]
        assert v2_fp > 0
        assert v22_fp == 0

    def test_loso_refuses_single_subject(self, tmp_path):
        p = tmp_path / "blink_v2_onlyone_1.csv"
        tbm.generate_synthetic_subject_csv(
            str(p), subject_id="onlyone", session_id="s1", base_ear_l=0.28, base_ear_r=0.28, seed=1,
            reps_wink=2, reps_closure=2, reps_neg=1, reps_blink=2,
        )
        sess = tbm.load_session_csv(str(p))
        with pytest.raises(ValueError, match=">= 2 distinct subjects"):
            tbm.run_loso_benchmark([sess])

    def test_default_clock_perf_counter_and_constant_clock_csv_roundtrip_monotonic(self, tmp_path):
        import time

        out_csv = tmp_path / "blink_v2_karim_constclock.csv"
        default_col = wdc.DataCollector(
            output_file=str(out_csv),
            subject_id="karim",
            session_id="20261216_120000",
            guided=False,
            detector_factory=lambda: _CueResponsiveDetector(lambda: "neutral"),
            display_fn=lambda _f, _h: ord("q"),
        )
        assert default_col._clock_fn is time.perf_counter

        # Simulate worst-case OS tick collision: clock returns identical value on every frame
        frames_seen = [0]

        def stop_after_80(_frame, _hud):
            frames_seen[0] += 1
            return ord("q") if frames_seen[0] >= 80 else 255

        const_col = wdc.DataCollector(
            output_file=str(out_csv),
            subject_id="karim",
            session_id="20261216_120001",
            guided=False,
            cap_factory=lambda _idx: _FakeCapture(max_frames=100),
            detector_factory=lambda: _CueResponsiveDetector(lambda: "neutral"),
            clock_fn=lambda: 123.4567891,
            display_fn=stop_after_80,
            enable_voice=False,
            enable_beep=False,
        )
        meta = const_col.run()
        assert meta["written_rows"] >= 45

        with out_csv.open("r", encoding="utf-8", newline="") as fh:
            recs = list(csv.DictReader(fh))
        assert len(recs) >= 45
        cap_vals = [float(r["capture_s"]) for r in recs]
        ts_vals = [int(r["ts_ms"]) for r in recs]
        # Must remain strictly increasing AFTER :.6f CSV text serialization round-trip!
        assert all(cap_vals[i] > cap_vals[i - 1] for i in range(1, len(cap_vals)))
        assert all(ts_vals[i] > ts_vals[i - 1] for i in range(1, len(ts_vals)))

    def test_train_blink_model_handles_dt_zero_safely_without_nan_or_ema_reset(self, tmp_path):
        clean_csv = tmp_path / "blink_v2_haitham_clean.csv"
        eq0_csv = tmp_path / "blink_v2_haitham_eq0.csv"
        tbm.generate_synthetic_subject_csv(
            str(clean_csv), subject_id="haitham", session_id="s1",
            base_ear_l=0.28, base_ear_r=0.28, seed=77,
            reps_wink=4, reps_closure=3, reps_neg=2, reps_blink=3,
        )
        rows = list(csv.reader(clean_csv.open("r", encoding="utf-8", newline="")))
        hdr = rows[0]
        cap_i = hdr.index("capture_s")
        # Inject dt==0.0 collisions every 5th frame across active & neutral segments
        for idx in range(5, len(rows), 5):
            rows[idx][cap_i] = rows[idx - 1][cap_i]
        with eq0_csv.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows(rows)

        s_clean = tbm.load_session_csv(str(clean_csv))
        s_eq0 = tbm.load_session_csv(str(eq0_csv))

        # safe_monotonic_time_s must return strictly increasing finite array
        fixed_t = tbm.safe_monotonic_time_s(s_eq0.capture_s, s_eq0.ts_ms)
        assert np.all(np.isfinite(fixed_t))
        assert np.all(np.diff(fixed_t) > 0.0)
        assert np.array_equal(tbm.safe_monotonic_time_s(s_clean.capture_s, s_clean.ts_ms), s_clean.capture_s)

        # Features and model predictions must have zero NaN/Inf and match clean episode recall
        assert np.all(np.isfinite(s_eq0.X_legacy6))
        assert np.all(np.isfinite(s_eq0.X_rich487))
        assert np.all(np.isfinite(s_eq0.X_rich484))

        p_clean = tbm.predict_hybrid_v2_prod(s_clean, use_blendshapes=True)
        p_eq0 = tbm.predict_hybrid_v2_prod(s_eq0, use_blendshapes=True)
        ev_clean = tbm.evaluate_predictions([s_clean], [p_clean])
        ev_eq0 = tbm.evaluate_predictions([s_eq0], [p_eq0])
        assert np.isfinite(ev_eq0["frame_macro_f1"])
        assert ev_eq0["event_metrics"]["combined_wink_recall"] == ev_clean["event_metrics"]["combined_wink_recall"]
        assert ev_eq0["event_metrics"]["closure_recall"] == ev_clean["event_metrics"]["closure_recall"]

        # apply_prob_hysteresis also stays strictly finite with dt==0.0 inputs
        dummy_probs = np.zeros((len(s_eq0.capture_s), 4), dtype=np.float64)
        dummy_probs[:, 0] = 0.9
        dummy_probs[s_eq0.cue_label == 1, 0] = 0.05
        dummy_probs[s_eq0.cue_label == 1, 1] = 0.95
        h_pred = tbm.apply_prob_hysteresis(dummy_probs, s_eq0.capture_s, s_eq0.ts_ms)
        assert h_pred.shape == (len(s_eq0.capture_s),)
        assert int(np.sum(h_pred == 1)) > 0

    def test_adaptive51_features_are_strictly_causal_and_lr_augmentation_swaps_cleanly(self, tmp_path):
        csv_p = tmp_path / "blink_v2_causal_01.csv"
        tbm.generate_synthetic_subject_csv(
            str(csv_p), subject_id="causal_a", session_id="s1",
            base_ear_l=0.27, base_ear_r=0.29, seed=91,
            reps_wink=3, reps_closure=2, reps_neg=2, reps_blink=2,
        )
        s = tbm.load_session_csv(str(csv_p))
        assert s.X_adaptive51.shape == (len(s.capture_s), len(tbm.ADAPTIVE_51_FEAT_NAMES))
        assert s.X_adaptive51.shape[1] == 51
        assert np.all(np.isfinite(s.X_adaptive51))

        # Strict causality check at BOTH early startup frame (k=20 < 2.5s) and mid-session frame (k=250 > 2.5s):
        # Perturbing all frames strictly after k MUST leave X_adaptive51[:k+1] bit-for-bit identical!
        times_s = tbm.safe_monotonic_time_s(s.capture_s, s.ts_ms)
        for k in (20, 250):
            nl2 = s.norm_ear_l.copy()
            nr2 = s.norm_ear_r.copy()
            bs2 = s.blendshapes.copy()
            sy2 = s.sy.copy()
            hp2 = s.head_pitch_deg.copy()
            hy2 = s.head_yaw_deg.copy()
            nl2[k + 1 :] = 0.25
            nr2[k + 1 :] = 0.95
            bs2[k + 1 :, :] = 0.99
            sy2[k + 1 :] = 0.40
            hp2[k + 1 :] = 25.0
            hy2[k + 1 :] = -30.0
            X_pert = tbm.build_adaptive51_features(times_s, nl2, nr2, bs2, sy2, hp2, hy2, adaptive=True)
            assert np.array_equal(s.X_adaptive51[: k + 1], X_pert[: k + 1]), f"Future leakage detected at k={k}"

        # L/R symmetry augmentation check: doubles rows, swaps class 1<->2, swaps L/R cols & negates antisymmetric cols
        mask = s.cue_label != -1
        X0 = s.X_adaptive51[mask][:20]
        y0 = np.array([0, 1, 2, 3] * 5, dtype=np.int32)
        X_aug, y_aug = tbm.augment_lr_symmetry(
            X0, y0, tbm.ADAPTIVE_51_LR_SWAP_PAIRS, tbm.ADAPTIVE_51_LR_NEGATE_COLS
        )
        assert X_aug.shape == (40, 51)
        assert np.array_equal(y_aug[:20], y0)
        assert np.array_equal(y_aug[20:], np.array([0, 2, 1, 3] * 5, dtype=np.int32))
        for a, b in tbm.ADAPTIVE_51_LR_SWAP_PAIRS:
            assert np.array_equal(X_aug[20:, a], X0[:, b])
            assert np.array_equal(X_aug[20:, b], X0[:, a])
        for c in tbm.ADAPTIVE_51_LR_NEGATE_COLS:
            assert np.allclose(X_aug[20:, c], -X0[:, c])

    def test_evaluate_predictions_separates_prepare_anticipation_from_true_false_clicks(self, tmp_path):
        # Build a controlled session with 1 left wink preceded by a 1.0s prepare window and a neutral span.
        # Fire 1 LeftClick 0.40s early during prepare (anticipation!) and 1 LeftClick during neutral (true FP!).
        fps = 30.0
        dt = 1.0 / fps
        # Segments: 2.0s neutral -> 1.0s prepare -> 1.0s active_left_wink -> 1.0s release -> 3.0s neutral
        segs = [
            ("neutral", 0, 60),
            ("prepare", -1, 30),
            ("active_left_wink", 1, 30),
            ("release", -1, 30),
            ("neutral", 0, 90),
        ]
        n = sum(c for _, _, c in segs)
        phases: List[str] = []
        labels = np.empty(n, dtype=np.int32)
        idx = 0
        for ph, lb, cnt in segs:
            for _ in range(cnt):
                phases.append(ph)
                labels[idx] = lb
                idx += 1

        cap = np.arange(1, n + 1, dtype=np.float64) * dt
        ts = np.round(cap * 1000.0).astype(np.int64)
        zeros = np.zeros(n, dtype=np.float64)
        ones = np.ones(n, dtype=np.float64)
        sess = tbm.SessionData(
            subject_id="synth_eval",
            session_id="s1",
            path=str(tmp_path / "dummy.csv"),
            capture_s=cap,
            ts_ms=ts,
            cue_label=labels,
            cue_phase=phases,
            raw_ear_l=ones * 0.28,
            raw_ear_r=ones * 0.28,
            base_ear_l=ones * 0.28,
            base_ear_r=ones * 0.28,
            norm_ear_l=ones,
            norm_ear_r=ones,
            blendshapes=np.zeros((n, 8), dtype=np.float64),
            sx=ones * 0.5,
            sy=zeros,
            head_pitch_deg=zeros,
            head_yaw_deg=zeros,
            head_roll_deg=zeros,
            X_legacy6=np.zeros((n, 6), dtype=np.float32),
            X_rich487=np.zeros((n, 19), dtype=np.float32),
            X_rich484=np.zeros((n, 10), dtype=np.float32),
            X_adaptive51=np.zeros((n, 51), dtype=np.float32),
        )

        # Predictions:
        # 1) Early wink starting at frame 66 (0.20s into prepare, confirms at ~frame 74 -> 0.53s before active_left_wink at frame 90!)
        # 2) True false wink in final neutral at frames 180..195
        preds = np.zeros(n, dtype=np.int32)
        preds[66:80] = 1   # prepare anticipation (~0.47s held, fires at frame 74 inside prepare)
        preds[180:195] = 1  # true false click in neutral

        ev = tbm.evaluate_predictions([sess], [preds])
        em = ev["event_metrics"]
        assert em["left_wink_episodes"] == 1
        assert em["left_wink_hits"] == 0  # strict [-0.15s, +0.30s] missed because it fired 0.53s early
        assert em["wink_recall_with_prepare_anticipation"] == pytest.approx(1.0)
        assert em["false_clicks"] == 2  # legacy total unmatched
        assert em["prepare_anticipated_clicks"] == 1
        assert em["true_false_clicks"] == 1
        assert em["release_tail_clicks"] == 0

    def test_loso_benchmark_with_lr_augment_and_adaptive_et(self, tmp_path):
        sessions = []
        for subj, bl, br, sd in [("aug_a", 0.26, 0.27, 11), ("aug_b", 0.30, 0.29, 22)]:
            p = tmp_path / f"blink_v2_{subj}_s1.csv"
            tbm.generate_synthetic_subject_csv(
                str(p), subject_id=subj, session_id="s1", base_ear_l=bl, base_ear_r=br, seed=sd,
                reps_wink=4, reps_closure=3, reps_neg=2, reps_blink=3,
            )
            sessions.append(tbm.load_session_csv(str(p)))
        summary = tbm.run_loso_benchmark(sessions, seed=42, lr_augment=True)
        assert summary["lr_augment"] is True
        ad = summary["benchmarks"]["regime_487_bs_ear"]["adaptive_et_hysteresis"]
        assert ad["frame_macro_f1"] > 0.90
        assert ad["event_metrics"]["true_false_pauses"] == 0

    def test_streaming_vs_batch_feature_parity_and_cal_meta_sanity_guard(self, tmp_path):
        csv_p = tmp_path / "blink_v2_stream_01.csv"
        tbm.generate_synthetic_subject_csv(
            str(csv_p), subject_id="stream_a", session_id="s1",
            base_ear_l=0.28, base_ear_r=0.29, seed=55,
            reps_wink=3, reps_closure=2, reps_neg=2, reps_blink=2,
        )
        s = tbm.load_session_csv(str(csv_p))
        times_s = tbm.safe_monotonic_time_s(s.capture_s, s.ts_ms)

        # Frame-by-frame streaming extraction MUST match batch session extraction bit-for-bit (< 1e-12)
        ext = baf.Adaptive51StreamExtractor(adaptive=True, gate_startup=True)
        stream_rows = np.vstack([
            ext.step(
                float(times_s[i]),
                float(s.norm_ear_l[i]),
                float(s.norm_ear_r[i]),
                s.blendshapes[i],
                float(s.sy[i]),
                float(s.head_pitch_deg[i]),
                float(s.head_yaw_deg[i]),
            )
            for i in range(len(times_s))
        ])
        max_abs_err = float(np.max(np.abs(stream_rows - s.X_adaptive51)))
        assert max_abs_err < 1e-12

        # Calibration metadata sanity guard: reject open-eyes Stage 2 (like omar s7_normal)
        bad_meta = {
            "cal_open_ear_l": 0.28, "cal_open_ear_r": 0.28,
            "cal_open_bs_blink_l": 0.089, "cal_open_bs_blink_r": 0.145,
            "cal_closed_norm_ear_l": 0.985, "cal_closed_norm_ear_r": 0.988,
            "cal_closed_bs_blink_l": 0.098, "cal_closed_bs_blink_r": 0.161,
            "cal_dg_bs_lookdown_l": 0.05, "cal_dg_bs_lookdown_r": 0.06,
            "cal_dg_norm_ear_l": 0.98, "cal_dg_norm_ear_r": 0.98,
        }
        chk_bad = baf.validate_extended_calibration_meta(bad_meta)
        assert chk_bad["cal_open_valid"] is True
        assert chk_bad["cal_closed_valid"] is False
        assert chk_bad["cal_dg_valid"] is False

        good_meta = {
            "cal_open_ear_l": 0.28, "cal_open_ear_r": 0.29,
            "cal_open_bs_blink_l": 0.08, "cal_open_bs_blink_r": 0.09,
            "cal_closed_norm_ear_l": 0.28, "cal_closed_norm_ear_r": 0.29,
            "cal_closed_bs_blink_l": 0.78, "cal_closed_bs_blink_r": 0.79,
            "cal_dg_bs_lookdown_l": 0.55, "cal_dg_bs_lookdown_r": 0.52,
            "cal_dg_norm_ear_l": 0.65, "cal_dg_norm_ear_r": 0.64,
        }
        chk_good = baf.validate_extended_calibration_meta(good_meta)
        assert chk_good == {"cal_open_valid": True, "cal_closed_valid": True, "cal_dg_valid": True}

    def test_rank_benchmark_candidates_rejects_recall_collapsed_models(self):
        # Simulate the exact 16-session failure mode where a recall-collapsed legacy model
        # had slightly lower FP/m solely because it missed 39% of closures.
        mock_regime = {
            "legacy_6feat_rf": {
                "kpis_passed": False,
                "frame_macro_f1": 0.7438,
                "chatter_flips_per_100f": 2.57,
                "event_metrics": {
                    "combined_wink_recall": 0.719,
                    "wink_recall_with_prepare_anticipation": 0.861,
                    "closure_recall": 0.609,  # recall-collapsed (< 0.70 floor!)
                    "true_false_clicks_per_min": 1.08,
                    "true_false_pauses_per_min": 0.78,
                    "false_clicks_per_min": 1.60,
                    "false_pauses_per_min": 0.90,
                },
            },
            "adaptive_et_hysteresis": {
                "kpis_passed": False,
                "frame_macro_f1": 0.8304,
                "chatter_flips_per_100f": 0.49,
                "event_metrics": {
                    "combined_wink_recall": 0.751,
                    "wink_recall_with_prepare_anticipation": 0.912,
                    "closure_recall": 0.805,
                    "true_false_clicks_per_min": 0.82,
                    "true_false_pauses_per_min": 0.83,
                    "false_clicks_per_min": 1.10,
                    "false_pauses_per_min": 0.95,
                },
            },
        }
        ranked = tbm.rank_benchmark_candidates(mock_regime)
        assert ranked[0] == "adaptive_et_hysteresis"
        assert ranked[-1] == "legacy_6feat_rf"

    def test_adaptive_blink_detector_fallback_and_end_to_end_dll_replay_parity(self, tmp_path):
        # 1. Missing or SHA-corrupted DLL MUST gracefully fall back to HybridBlinkDetector v2 (zero crash)
        with pytest.warns(RuntimeWarning, match="falling back gracefully"):
            fb_det = gi.AdaptiveBlinkDetector(
                dll_path=str(tmp_path / "missing.dll"),
                spec_path=str(tmp_path / "missing_spec.json"),
            )
        assert fb_det.ml_active is False
        fb_det.is_calibrated = True
        fb_det.baseline_left_ear = 0.28
        fb_det.baseline_right_ear = 0.28
        st_fb, *_ , mode_fb = fb_det.step(0.28, 0.28, 0.0, -0.08, 33, (0.05, 0.05, 0.05, 0.05, 0.05, 0.05, 0.05, 0.05), capture_s=0.033)
        assert st_fb == 0
        assert mode_fb.startswith("adaptive_fallback_")

        # 2. If running on Windows and compiled blink_adaptive_et.dll + spec exist on disk, prove 100% exact frame & event
        # replay parity between gaze_intent.AdaptiveBlinkDetector + EyeStateDebouncer vs offline train_blink_model pipeline!
        if sys.platform != "win32":
            pytest.skip("Windows-only TL2cgen .dll ctypes replay test")
        dll_path = GAZE_DIR / "models" / "blink_adaptive_et.dll"
        spec_path = GAZE_DIR / "models" / "blink_adaptive_et_spec.json"
        if not (dll_path.is_file() and spec_path.is_file()):
            pytest.skip("Compiled blink_adaptive_et.dll not present in environment")

        # Test against real recorded session if present, else synthetic session
        real_csv = GAZE_DIR / "datasets" / "blink_v2_ahmed_s1_normal_20261215_191348.csv"
        if real_csv.is_file():
            sess = tbm.load_session_csv(str(real_csv))
            n_replay = min(1500, len(sess.capture_s))
        else:
            syn_csv = tmp_path / "blink_v2_replay_syn.csv"
            tbm.generate_synthetic_subject_csv(
                str(syn_csv), subject_id="replay_a", session_id="s1",
                base_ear_l=0.28, base_ear_r=0.29, seed=17,
                reps_wink=3, reps_closure=2, reps_neg=2, reps_blink=2,
            )
            sess = tbm.load_session_csv(str(syn_csv))
            n_replay = len(sess.capture_s)

        det = gi.AdaptiveBlinkDetector(dll_path=str(dll_path), spec_path=str(spec_path))
        assert det.ml_active is True
        det.is_calibrated = True
        det.baseline_left_ear = float(sess.base_ear_l[0])
        det.baseline_right_ear = float(sess.base_ear_r[0])

        times_s = tbm.safe_monotonic_time_s(sess.capture_s, sess.ts_ms)
        rt_states = np.zeros(n_replay, dtype=np.int32)
        rt_deb = tbm.EyeStateDebouncer()
        rt_events = []
        for i in range(n_replay):
            # Feed raw_ear consistent with sess.norm_ear * sess.base_ear[0] so calibration baseline matches CSV verbatim
            raw_l = float(sess.norm_ear_l[i]) * det.baseline_left_ear
            raw_r = float(sess.norm_ear_r[i]) * det.baseline_right_ear
            st, _, _, _, _, mode = det.step(
                raw_l, raw_r,
                float(sess.head_pitch_deg[i]),
                float(sess.sy[i]),
                int(sess.ts_ms[i]),
                tuple(float(v) for v in sess.blendshapes[i]),
                capture_s=float(times_s[i]),
                head_yaw_deg=float(sess.head_yaw_deg[i]),
            )
            assert mode == "adaptive_ml_dll"
            rt_states[i] = st
            _, act = rt_deb.update(st, float(times_s[i]))
            if act is not None:
                rt_events.append((i, act))

        # Offline reference path using batch feature matrix + NativeTreeliteClassifier + batch hysteresis
        spec = baf.load_adaptive_blink_spec(str(spec_path))
        native_clf = baf.NativeTreeliteClassifier(str(dll_path), expected_sha256=str(spec["sha256"]))
        off_probs = np.vstack([native_clf.predict_proba_one(sess.X_adaptive51[i]) for i in range(n_replay)])
        off_states = tbm.apply_multiclass_prob_hysteresis(
            off_probs, times_s[:n_replay], sess.ts_ms[:n_replay]
        )
        off_deb = tbm.EyeStateDebouncer()
        off_events = []
        for i in range(n_replay):
            _, act = off_deb.update(int(off_states[i]), float(times_s[i]))
            if act is not None:
                off_events.append((i, act))

        assert np.array_equal(rt_states, off_states), "Runtime vs offline frame states diverged!"
        assert rt_events == off_events, "Runtime vs offline debounced OS actions diverged!"


# ---------------------------------------------------------------------------
# 5. Legacy wink_trainer.ipynb Minimal Patch Integrity
# ---------------------------------------------------------------------------
def test_wink_trainer_notebook_patched_cleanly():
    nb_path = GAZE_DIR / "wink_trainer.ipynb"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    cells = nb["cells"]
    assert cells[0]["cell_type"] == "markdown"
    top_src = "".join(cells[0]["source"])
    assert "DEPRECATED" in top_src
    assert "train_blink_model.py" in top_src
    full_src = "\n".join("".join(c.get("source", [])) for c in cells)
    assert "models/gesture_model.dll" not in full_src
    assert "os.path.join(PROJECT_ROOT, 'models', 'gesture_model.dll')" in full_src


def test_blink_loso_report_notebook_valid_and_imports_shared_modules():
    nb_path = GAZE_DIR / "blink_loso_report.ipynb"
    assert nb_path.is_file()
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    cells = nb["cells"]
    assert len(cells) >= 10
    full_src = "\n".join("".join(c.get("source", [])) for c in cells)
    assert "import train_blink_model as tbm" in full_src
    assert "import validate_blink_dataset as vbd" in full_src
    assert "import blink_adaptive_features as baf" in full_src
    for fig_stem in (
        "fig7_pareto_and_latency",
        "fig8_action_success_rates",
        "fig9_condition_robustness",
        "fig10_false_trigger_anatomy_and_feature_importance",
        "fig11_realtime_trigger_timeline",
    ):
        assert fig_stem in full_src
    assert "subprocess" not in full_src
    assert "\x08" not in full_src


def test_run_gaze_skip_calib_inverts_pitch_and_benchmark_md_header_shows_adaptive_lr():
    run_gaze_src = (GAZE_DIR / "run_gaze.py").read_text(encoding="utf-8")
    assert "angle_to_norm_coord(smooth_pitch, invert=True) * CROP_SIZE" in run_gaze_src
    assert "angle_to_norm_coord(smooth_pitch) * CROP_SIZE" not in run_gaze_src

    md = tbm.format_benchmark_markdown({
        "subjects": ["a", "b"],
        "num_subjects": 2,
        "num_sessions": 2,
        "lr_augment": False,
        "adaptive_lr_augment": True,
        "recommended_candidate_487": "adaptive_et_hysteresis",
        "benchmarks": {"regime_487_bs_ear": {}, "regime_484_ear_only": {}},
    })
    assert "**L/R Augment:** `False` (Adaptive: `True`)" in md


def test_gaze_intent_loads_standalone_via_spec_from_file_location():
    """Exact mirror of core_engine/tests/parity/run_parity.py standalone module loading."""
    import importlib.util

    gaze_py = str(GAZE_DIR / "gaze_intent.py")
    gaze_dir_norm = os.path.normcase(os.path.abspath(str(GAZE_DIR)))
    orig_sys_path = list(sys.path)
    saved_baf = sys.modules.pop("blink_adaptive_features", None)
    saved_mod = sys.modules.pop("standalone_gaze_intent_test", None)
    try:
        sys.path[:] = [
            p for p in sys.path
            if os.path.normcase(os.path.abspath(p or ".")) != gaze_dir_norm
        ]
        spec = importlib.util.spec_from_file_location("standalone_gaze_intent_test", gaze_py)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert hasattr(mod, "GazeIntent")
        assert hasattr(mod, "HybridBlinkDetector")
        assert hasattr(mod, "AdaptiveBlinkDetector")
    finally:
        sys.path[:] = orig_sys_path
        sys.modules.pop("standalone_gaze_intent_test", None)
        if saved_mod is not None:
            sys.modules["standalone_gaze_intent_test"] = saved_mod
        if saved_baf is not None:
            sys.modules["blink_adaptive_features"] = saved_baf
        else:
            sys.modules.pop("blink_adaptive_features", None)


def test_run_gaze_recalibrate_mode_label_and_runtime_guards():
    """Verify run_gaze.py helpers, monotonic perf_counter/capture_s wiring, 'r' hotkey, and camera guard."""
    import warnings
    import run_gaze

    # 1. HybridBlinkDetector recalibration + mode label
    hyb = gi.HybridBlinkDetector(calibration_frames=3)
    bs_open = (0.04, 0.04, 0.05, 0.05, 0.02, 0.02, 0.02, 0.02)
    for _ in range(3):
        hyb.update_calibration(0.30, 0.30, 0.0, 0.45, bs_open)
    assert hyb.is_calibrated
    hyb.step(0.30, 0.30, 0.0, 0.45, 33, bs_open, capture_s=0.033)
    hyb_tracker = types.SimpleNamespace(ear_state=hyb)
    assert run_gaze.get_detector_mode_label(hyb_tracker, "hybrid") == "hybrid_bs_ear"
    run_gaze.recalibrate_eye_baseline(hyb_tracker)
    assert not hyb.is_calibrated
    assert hyb.current_calibration_frames == 0

    # 2. AdaptiveBlinkDetector recalibration + mode label (no DLL needed if mocked/fallback-safe)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        adap = gi.AdaptiveBlinkDetector(
            dll_path=str(GAZE_DIR / "models" / "missing_for_unit_test.dll"),
            calibration_frames=3,
        )
    for _ in range(3):
        adap.update_calibration(0.30, 0.30, 0.0, 0.45, bs_open)
    assert adap.is_calibrated
    adap.last_detector_mode = "adaptive_ml_dll"
    adap_tracker = types.SimpleNamespace(ear_state=adap)
    assert run_gaze.get_detector_mode_label(adap_tracker, "adaptive_ml") == "adaptive_ml_dll"
    run_gaze.recalibrate_eye_baseline(adap_tracker)
    assert not adap.is_calibrated
    assert adap.current_calibration_frames == 0

    # 3. Legacy EarFeatureState recalibration + mode label fallback
    leg = gi.EarFeatureState(calibration_frames=3)
    for _ in range(3):
        leg.update(0.30, 0.30)
    assert leg.is_calibrated
    leg_tracker = types.SimpleNamespace(ear_state=leg)
    assert run_gaze.get_detector_mode_label(leg_tracker, "legacy") == "legacy_rf"
    run_gaze.recalibrate_eye_baseline(leg_tracker)
    assert not leg.is_calibrated
    assert leg.current_calibration_frames == 0
    assert leg.baseline_left_ear == 1.0 and leg.baseline_right_ear == 1.0

    # 4. Source-level guards in run_gaze.py
    run_gaze_src = (GAZE_DIR / "run_gaze.py").read_text(encoding="utf-8")
    assert "time.perf_counter()" in run_gaze_src
    assert "time.time()" not in run_gaze_src
    assert "capture_s=elapsed_s" in run_gaze_src
    assert "ord('r')" in run_gaze_src
    assert "if not cap.isOpened():" in run_gaze_src
    assert "max(1, int(smooth_size))" in run_gaze_src
    assert "angle_to_norm_coord(smooth_pitch, invert=True) * CROP_SIZE" in run_gaze_src

