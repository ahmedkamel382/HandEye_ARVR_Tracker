"""Cued Blink / Wink Dataset Collector v2 (schema-enforced, runtime-parity).

Fixes the root causes of legacy ``blink_dataset.csv`` corruption and prepares
multi-subject teammate recordings:
  1. Explicit ``schema_version`` + fixed 29-column header (refuses to append on mismatch).
  2. Non-destructive per-session output path (never silently appends onto legacy CSVs).
  3. Timed ``CueEventStateMachine`` (prepare -> active -> release -> auto-return neutral)
     instead of latched key toggles, preventing reaction-lag label contamination.
  4. Hard-negative cues (``downward_gaze``, ``natural_blink``, ``squint_smile``,
     ``head_tilt``) alongside deliberate winks and sustained closure.
  5. Optional ``--guided`` automated randomized cue scheduler (``GuidedCueSchedule``)
     so teammates never have to press keyboard keys while winking, plus companion
     ``*_meta.json`` session metadata and periodic crash-safe CSV flushing.
  6. Enables ``output_face_blendshapes=True`` and records eye-aligned MediaPipe blendshapes,
     raw + baseline + normalized EAR, gaze context (sx, sy, head pose), and live
     ``HybridBlinkDetector`` state driven by monotonic ``capture_s`` for runtime parity.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import queue
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Dict, List, Optional, Sequence, Tuple

# Ensure sibling gaze_intent module is importable whether invoked directly or via pytest.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from gaze_intent import (  # noqa: E402
    HybridBlinkDetector,
    LEFT_EYE,
    LEFT_IRIS,
    RIGHT_EYE,
    RIGHT_IRIS,
    calculate_ear,
    extract_eye_blendshapes,
    extract_gaze_features,
)

BLINK_COLLECTOR_SCHEMA_VERSION = "blink_collector_v2"

BLINK_COLLECTOR_HEADER: Tuple[str, ...] = (
    "schema_version",
    "subject_id",
    "session_id",
    "frame_id",
    "ts_ms",
    "capture_s",
    "detected",
    "cue_label",
    "cue_phase",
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
    "hybrid_state",
)

VALID_CUE_LABELS = frozenset((-1, 0, 1, 2, 3))
VALID_HYBRID_STATES = frozenset((-1, 0, 1, 2, 3))
VALID_CUE_PHASES = frozenset((
    "neutral",
    "prepare",
    "active_left_wink",
    "active_right_wink",
    "active_closure",
    "active_downward_gaze",
    "active_natural_blink",
    "active_squint_smile",
    "active_head_tilt",
    "release",
))

HARD_NEGATIVE_PHASES: Tuple[str, ...] = (
    "active_downward_gaze",
    "active_natural_blink",
    "active_squint_smile",
    "active_head_tilt",
)

GLASSES_CHOICES = ("none", "clear", "thick")
GLASSES_ALIASES: Dict[str, str] = {"off": "none", "on": "clear"}
GLASSES_CLI_CHOICES = GLASSES_CHOICES + tuple(GLASSES_ALIASES.keys())
LIGHTING_CHOICES = ("bright", "normal", "dim", "backlit")
TIMING_PRESET_CHOICES = ("guided", "default")

_SUBJECT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


@dataclass(frozen=True)
class CueSpec:
    name: str
    target_label: int
    active_phase: str
    prepare_s: float
    active_s: float
    release_s: float

    @property
    def total_s(self) -> float:
        return self.prepare_s + self.active_s + self.release_s


# Original timings for the 4 core cues MUST remain untouched for backward test compatibility.
DEFAULT_CUE_SPECS: Dict[str, CueSpec] = {
    "left_wink": CueSpec("left_wink", 1, "active_left_wink", 0.25, 0.65, 0.25),
    "right_wink": CueSpec("right_wink", 2, "active_right_wink", 0.25, 0.65, 0.25),
    "closure": CueSpec("closure", 3, "active_closure", 0.25, 1.20, 0.25),
    "downward_gaze": CueSpec("downward_gaze", 0, "active_downward_gaze", 0.25, 1.20, 0.25),
    "natural_blink": CueSpec("natural_blink", 0, "active_natural_blink", 0.25, 0.50, 0.25),
    "squint_smile": CueSpec("squint_smile", 0, "active_squint_smile", 0.25, 1.20, 0.25),
    "head_tilt": CueSpec("head_tilt", 0, "active_head_tilt", 0.25, 1.20, 0.25),
}

# Comfortable human reaction and hold timings recommended for guided multi-subject recordings.
HUMAN_GUIDED_CUE_SPECS: Dict[str, CueSpec] = {
    "left_wink": CueSpec("left_wink", 1, "active_left_wink", 1.00, 1.00, 1.80),
    "right_wink": CueSpec("right_wink", 2, "active_right_wink", 1.00, 1.00, 1.80),
    "closure": CueSpec("closure", 3, "active_closure", 1.00, 1.60, 1.80),
    "downward_gaze": CueSpec("downward_gaze", 0, "active_downward_gaze", 1.00, 1.80, 1.80),
    "natural_blink": CueSpec("natural_blink", 0, "active_natural_blink", 0.80, 1.50, 1.20),
    "squint_smile": CueSpec("squint_smile", 0, "active_squint_smile", 1.00, 1.80, 1.80),
    "head_tilt": CueSpec("head_tilt", 0, "active_head_tilt", 1.00, 1.80, 1.80),
}

CUE_DISPLAY_PROMPTS: Dict[str, str] = {
    "left_wink": "LEFT WINK (hold ~1s)",
    "right_wink": "RIGHT WINK (hold ~1s)",
    "closure": "CLOSE BOTH EYES (hold ~1.6s)",
    "downward_gaze": "LOOK AT BOTTOM OF SCREEN / TASKBAR (eyes open)",
    "natural_blink": "NATURAL FAST BLINK (normal speed)",
    "squint_smile": "RELAXED SMILE / LIGHT SQUINT (eyes visibly open)",
    "head_tilt": "TILT / TURN HEAD +-20 deg (eyes open)",
}

CUE_SHORT_LABELS: Dict[str, str] = {
    "left_wink": "LEFT WINK",
    "right_wink": "RIGHT WINK",
    "closure": "CLOSE EYES",
    "downward_gaze": "LOOK AT TASKBAR",
    "natural_blink": "NATURAL BLINK",
    "squint_smile": "SQUINT / SMILE",
    "head_tilt": "TILT HEAD",
}

CUE_ACTIVE_LABELS: Dict[str, str] = {
    "left_wink": "HOLD: LEFT WINK",
    "right_wink": "HOLD: RIGHT WINK",
    "closure": "HOLD: CLOSE EYES",
    "downward_gaze": "LOOK AT TASKBAR (EYES OPEN)",
    "natural_blink": "BLINK NORMALLY",
    "squint_smile": "LIGHT SQUINT / SMILE (OPEN)",
    "head_tilt": "TILT HEAD",
}

CUE_START_SPEECH: Dict[str, str] = {
    "left_wink": "Hold now",
    "right_wink": "Hold now",
    "closure": "Hold now",
    "natural_blink": "Blink now",
    "downward_gaze": "Look at taskbar now",
    "squint_smile": "Light squint now",
    "head_tilt": "Tilt now",
}

CUE_REPEAT_SPEECH: Dict[str, str] = {
    "left_wink": "Left wink again",
    "right_wink": "Right wink again",
    "closure": "Close eyes again",
    "downward_gaze": "Look at taskbar again",
    "natural_blink": "Blink again",
    "squint_smile": "Light squint again",
    "head_tilt": "Tilt again",
}

EXTENDED_CAL_CLOSURE_S = 2.5
EXTENDED_CAL_CLOSURE_SETTLE_S = 1.0
EXTENDED_CAL_DOWNWARD_S = 2.5
EXTENDED_CAL_DOWNWARD_SETTLE_S = 0.8

VOICE_CALIBRATION_START = (
    "Sit in your normal relaxed posture and look at the center dot with relaxed eyes."
)
VOICE_CALIBRATION_CLOSURE = "Now close both eyes firmly for two seconds."
VOICE_CALIBRATION_DOWNWARD_GAZE = (
    "Now open your eyes and look at the bottom edge of your screen or taskbar."
)
VOICE_CALIBRATION_DONE = (
    "Calibration complete. Keep looking at the center dot in your normal relaxed posture."
)
VOICE_RELEASE = "Relax"
VOICE_SESSION_COMPLETE = "Session complete. Press Q to save and exit."

CUE_HOTKEYS: Dict[int, str] = {
    ord("1"): "left_wink",
    ord("2"): "right_wink",
    ord("3"): "closure",
    ord("4"): "downward_gaze",
    ord("5"): "natural_blink",
    ord("6"): "squint_smile",
    ord("7"): "head_tilt",
}


def sanitize_subject_id(subject_id: str) -> str:
    """Validate and return a clean subject identifier."""
    cleaned = str(subject_id).strip()
    if not cleaned or not _SUBJECT_ID_RE.match(cleaned):
        raise ValueError(
            f"Invalid subject_id {subject_id!r}: must match ^[A-Za-z0-9][A-Za-z0-9_-]{{0,63}}$"
        )
    return cleaned


def _compute_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class CueEventStateMachine:
    """Timed cue window state machine with transition guards and auto-return to neutral.

    During ``prepare`` and ``release`` guard windows, ``cue_label`` is ``-1`` so boundary
    reaction-time frames are cleanly separated from steady active/neutral frames.
    """

    def __init__(self, cue_specs: Optional[Dict[str, CueSpec]] = None) -> None:
        self._specs: Dict[str, CueSpec] = dict(cue_specs or DEFAULT_CUE_SPECS)
        self._active_spec: Optional[CueSpec] = None
        self._start_s: Optional[float] = None

    @property
    def specs(self) -> Dict[str, CueSpec]:
        return self._specs

    @property
    def is_active(self) -> bool:
        return self._active_spec is not None and self._start_s is not None

    @property
    def active_cue_name(self) -> Optional[str]:
        return self._active_spec.name if self._active_spec is not None else None

    def trigger(self, cue_name: str, now_s: float) -> None:
        if cue_name not in self._specs:
            raise ValueError(f"Unknown cue_name: {cue_name!r}")
        if not math.isfinite(now_s):
            raise ValueError(f"Non-finite timestamp: {now_s!r}")
        self._active_spec = self._specs[cue_name]
        self._start_s = float(now_s)

    def reset_neutral(self) -> None:
        self._active_spec = None
        self._start_s = None

    def progress(self, now_s: float) -> Tuple[float, float]:
        """Return ``(elapsed_s, total_s)`` for the current cue, or ``(0.0, 0.0)`` in neutral."""
        if self._active_spec is None or self._start_s is None:
            return 0.0, 0.0
        elapsed = max(0.0, float(now_s) - self._start_s)
        return elapsed, self._active_spec.total_s

    def current(self, now_s: float) -> Tuple[int, str]:
        """Return ``(cue_label, cue_phase)`` at monotonic time ``now_s``."""
        if not math.isfinite(now_s):
            raise ValueError(f"Non-finite timestamp: {now_s!r}")
        if self._active_spec is None or self._start_s is None:
            return 0, "neutral"

        elapsed = float(now_s) - self._start_s
        if elapsed < 0.0:
            self.reset_neutral()
            return 0, "neutral"

        spec = self._active_spec
        if elapsed < spec.prepare_s:
            return -1, "prepare"
        if elapsed < spec.prepare_s + spec.active_s:
            return spec.target_label, spec.active_phase
        if elapsed < spec.prepare_s + spec.active_s + spec.release_s:
            return -1, "release"

        self.reset_neutral()
        return 0, "neutral"


@dataclass(frozen=True)
class ScheduledCueItem:
    """Single scheduled cue inside a mini-block."""

    cue_name: str
    block_index: int
    rep_in_block: int
    block_len: int

    @property
    def is_new_block(self) -> bool:
        return self.rep_in_block == 1


def format_heads_up_speech(item: ScheduledCueItem, *, self_paced: bool = False) -> str:
    """Build a short, calm spoken heads-up prompt for an upcoming cue."""
    if item.is_new_block:
        n = item.block_len
        if item.cue_name == "left_wink":
            base = f"Next: {n} left {'wink' if n == 1 else 'winks'}. Hold each wink briefly until I say relax."
        elif item.cue_name == "right_wink":
            base = f"Next: {n} right {'wink' if n == 1 else 'winks'}. Hold each wink briefly."
        elif item.cue_name == "closure":
            base = f"Next: {n} eye {'closure' if n == 1 else 'closures'}. Keep both eyes closed until relax."
        elif item.cue_name == "downward_gaze":
            base = (
                f"Next: {n} downward {'gaze' if n == 1 else 'gazes'}. "
                f"Look at the bottom edge of your screen or taskbar, eyes open."
            )
        elif item.cue_name == "natural_blink":
            base = f"Next: {n} natural {'blink' if n == 1 else 'blinks'}. Blink quickly and normally."
        elif item.cue_name == "squint_smile":
            base = (
                f"Next: {n} {'light squint or smile' if n == 1 else 'light squints or smiles'}. "
                f"Keep your eyes visibly open."
            )
        elif item.cue_name == "head_tilt":
            base = f"Next: {n} head {'tilt' if n == 1 else 'tilts'}. Tilt your head gently, eyes open."
        else:
            base = f"Next: {n} {item.cue_name.replace('_', ' ')}."
        return f"{base} Press Space when ready." if self_paced else base

    rep_phrase = CUE_REPEAT_SPEECH.get(item.cue_name, "Again")
    return f"{rep_phrase}. Press Space." if self_paced else rep_phrase


class GuidedCueSchedule:
    """Calm mini-block multi-cue schedule for voice-guided hands-free recording.

    Groups identical cues into shuffled mini-blocks (default size 3) with a longer
    heads-up window before each new block (default 3.0 s) and a calmer neutral gap
    between repeats inside the same block (default 1.5 s). Supports optional
    ``self_paced=True`` mode where each cue waits for Space/Enter after the verbal
    heads-up.
    """

    def __init__(
        self,
        cue_specs: Optional[Dict[str, CueSpec]] = None,
        *,
        reps_wink: int = 10,
        reps_closure: int = 8,
        reps_neg: int = 6,
        reps_blink: int = 10,
        neutral_warmup_s: float = 15.0,
        rest_s: float = 1.5,
        block_rest_s: float = 3.0,
        block_size: int = 3,
        self_paced: bool = False,
        seed: int = 42,
    ) -> None:
        self.cue_specs: Dict[str, CueSpec] = dict(cue_specs or HUMAN_GUIDED_CUE_SPECS)
        self.neutral_warmup_s = max(0.0, float(neutral_warmup_s))
        self.rest_s = max(0.0, float(rest_s))
        self.block_rest_s = max(0.0, float(block_rest_s))
        self.block_size = max(1, int(block_size))
        self.self_paced = bool(self_paced)
        self.quotas: Dict[str, int] = {
            "left_wink": max(0, int(reps_wink)),
            "right_wink": max(0, int(reps_wink)),
            "closure": max(0, int(reps_closure)),
            "downward_gaze": max(0, int(reps_neg)),
            "natural_blink": max(0, int(reps_blink)),
            "squint_smile": max(0, int(reps_neg)),
            "head_tilt": max(0, int(reps_neg)),
        }
        self.completed_counts: Dict[str, int] = {k: 0 for k in self.quotas}

        # Partition each cue quota into mini-blocks of <= block_size, shuffle blocks,
        # and avoid adjacent identical blocks whenever possible.
        raw_blocks: List[Tuple[str, int]] = []
        for cue_name, count in self.quotas.items():
            rem = count
            while rem > 0:
                take = min(self.block_size, rem)
                raw_blocks.append((cue_name, take))
                rem -= take

        rng = random.Random(int(seed))
        rng.shuffle(raw_blocks)
        for i in range(1, len(raw_blocks)):
            if raw_blocks[i][0] == raw_blocks[i - 1][0]:
                for j in range(i + 1, len(raw_blocks)):
                    if raw_blocks[j][0] != raw_blocks[i - 1][0]:
                        raw_blocks[i], raw_blocks[j] = raw_blocks[j], raw_blocks[i]
                        break

        items: List[ScheduledCueItem] = []
        for b_idx, (cue_name, b_len) in enumerate(raw_blocks):
            for r_idx in range(1, b_len + 1):
                items.append(
                    ScheduledCueItem(
                        cue_name=cue_name,
                        block_index=b_idx,
                        rep_in_block=r_idx,
                        block_len=b_len,
                    )
                )

        self._blocks: List[Tuple[str, int]] = raw_blocks
        self._queue: List[ScheduledCueItem] = items
        self._index: int = 0

        self._started_s: Optional[float] = None
        self._next_trigger_s: Optional[float] = None
        self._heads_up_at_s: Optional[float] = None
        self._heads_up_announced_index: Optional[int] = None
        self._awaiting_user_go: bool = False
        self._in_flight_item: Optional[ScheduledCueItem] = None
        self._in_flight_cue: Optional[str] = None
        self._release_announced: bool = False
        self._paused: bool = False
        self._pause_started_s: Optional[float] = None
        self._finished: bool = (len(self._queue) == 0)

    @property
    def total_cues(self) -> int:
        return len(self._queue)

    @property
    def total_blocks(self) -> int:
        return len(self._blocks)

    @property
    def completed_total(self) -> int:
        return sum(self.completed_counts.values())

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def is_finished(self) -> bool:
        return self._finished

    @property
    def is_started(self) -> bool:
        return self._started_s is not None

    @property
    def awaiting_user_go(self) -> bool:
        return self._awaiting_user_go

    @property
    def current_cue_name(self) -> Optional[str]:
        return self._in_flight_cue

    @property
    def current_item(self) -> Optional[ScheduledCueItem]:
        return self._in_flight_item

    @property
    def next_item(self) -> Optional[ScheduledCueItem]:
        if self._index < len(self._queue):
            return self._queue[self._index]
        return None

    @property
    def next_cue_name(self) -> Optional[str]:
        item = self.next_item
        return item.cue_name if item is not None else None

    def _rest_for_item(self, item: ScheduledCueItem) -> float:
        return self.block_rest_s if item.is_new_block else self.rest_s

    def start(self, now_s: float) -> None:
        t = float(now_s)
        self._started_s = t
        if not self._queue:
            self._finished = True
            return
        first_rest = self._rest_for_item(self._queue[0])
        if self.self_paced:
            self._next_trigger_s = None
            self._heads_up_at_s = t + max(0.0, self.neutral_warmup_s - first_rest)
        else:
            self._next_trigger_s = t + self.neutral_warmup_s
            self._heads_up_at_s = t + max(0.0, self.neutral_warmup_s - first_rest)

    def rewind_in_flight(self, now_s: float, cue_sm: Optional[CueEventStateMachine] = None) -> bool:
        """Rewind an interrupted in-flight cue so it is retried cleanly rather than lost/counted."""
        rewound = False
        if self._in_flight_cue is not None:
            self._index = max(0, self._index - 1)
            self._in_flight_cue = None
            self._in_flight_item = None
            self._release_announced = False
            rewound = True
        self._heads_up_announced_index = None
        self._awaiting_user_go = False
        if cue_sm is not None:
            cue_sm.reset_neutral()
        return rewound

    def resume_after_recalibration(self, now_s: float) -> None:
        """Schedule the next cue cleanly after a mid-session recalibration completes."""
        if self._finished or self._index >= len(self._queue):
            self._finished = True
            return
        t = float(now_s)
        gap = self._rest_for_item(self._queue[self._index])
        self._heads_up_announced_index = None
        self._awaiting_user_go = False
        if self.self_paced:
            self._next_trigger_s = None
            self._heads_up_at_s = t
        else:
            self._next_trigger_s = t + gap
            self._heads_up_at_s = t

    def toggle_pause(self, now_s: float, cue_sm: Optional[CueEventStateMachine] = None) -> bool:
        t = float(now_s)
        if not self._paused:
            self._paused = True
            self._pause_started_s = t
            self.rewind_in_flight(t, cue_sm)
        else:
            self._paused = False
            if self._index < len(self._queue):
                gap = self._rest_for_item(self._queue[self._index])
                if self.self_paced:
                    self._next_trigger_s = None
                    self._heads_up_at_s = t
                else:
                    paused_dur = max(0.0, t - self._pause_started_s) if self._pause_started_s is not None else 0.0
                    prev_next = (self._next_trigger_s + paused_dur) if self._next_trigger_s is not None else (t + gap)
                    self._next_trigger_s = max(t + gap, prev_next)
                    self._heads_up_at_s = t
            self._pause_started_s = None
        return self._paused

    def trigger_next_self_paced(self, now_s: float, cue_sm: CueEventStateMachine) -> Optional[str]:
        """Start the waiting cue in ``--self-paced`` mode when the user presses Space/Enter."""
        if (
            not self.self_paced
            or self._finished
            or self._paused
            or self._in_flight_cue is not None
            or not self._awaiting_user_go
            or self._index >= len(self._queue)
            or cue_sm.is_active
        ):
            return None
        item = self._queue[self._index]
        self._index += 1
        self._in_flight_item = item
        self._in_flight_cue = item.cue_name
        self._release_announced = False
        self._awaiting_user_go = False
        cue_sm.trigger(item.cue_name, now_s)
        return "cue_start"

    def seconds_until_next(self, now_s: float) -> float:
        if self._finished or self._paused or self._in_flight_cue is not None:
            return 0.0
        if self.self_paced:
            if self._awaiting_user_go or self._heads_up_at_s is None:
                return 0.0
            return max(0.0, self._heads_up_at_s - float(now_s))
        if self._next_trigger_s is None:
            return 0.0
        return max(0.0, self._next_trigger_s - float(now_s))

    def update(self, now_s: float, cue_sm: CueEventStateMachine) -> Optional[str]:
        """Advance schedule at monotonic time ``now_s``.

        Emits one of:
          - ``"heads_up"``      — verbal/visual advance notice before next cue/block
          - ``"cue_start"``     — cue prepare window started (``"Hold now"``)
          - ``"release_start"`` — active window ended, release window started (``"Relax"``)
          - ``"cue_end"``       — cue completed and returned to neutral rest
          - ``"completed"``     — final cue completed
          - ``None``            — no transition on this frame
        """
        if self._finished or self._paused:
            return None
        t = float(now_s)
        if self._started_s is None:
            self.start(t)

        # Ensure cue_sm updates its own auto-return before checking state.
        _, phase = cue_sm.current(t)

        if self._in_flight_cue is not None:
            if not cue_sm.is_active:
                finished_name = self._in_flight_cue
                self.completed_counts[finished_name] = self.completed_counts.get(finished_name, 0) + 1
                self._in_flight_cue = None
                self._in_flight_item = None
                self._release_announced = False
                if self._index >= len(self._queue):
                    self._finished = True
                    return "completed"
                next_item = self._queue[self._index]
                gap = self._rest_for_item(next_item)
                if self.self_paced:
                    self._next_trigger_s = None
                    self._heads_up_at_s = t
                else:
                    self._next_trigger_s = t + gap
                    self._heads_up_at_s = t
                return "cue_end"
            if phase == "release" and not self._release_announced:
                self._release_announced = True
                return "release_start"
            return None

        if self._index >= len(self._queue):
            self._finished = True
            return "completed"

        # Emit heads-up before the upcoming cue triggers.
        if self._heads_up_announced_index != self._index:
            heads_up_due = (self._heads_up_at_s is None) or (t >= self._heads_up_at_s)
            if heads_up_due:
                self._heads_up_announced_index = self._index
                if self.self_paced:
                    self._awaiting_user_go = True
                return "heads_up"
            return None

        # In self-paced mode, wait calmly for Space/Enter after heads-up.
        if self.self_paced:
            return None

        if self._next_trigger_s is not None and t >= self._next_trigger_s and not cue_sm.is_active:
            item = self._queue[self._index]
            self._index += 1
            self._in_flight_item = item
            self._in_flight_cue = item.cue_name
            self._release_announced = False
            cue_sm.trigger(item.cue_name, t)
            return "cue_start"

        return None

    def progress_summary(self) -> str:
        short = [
            ("LW", "left_wink"),
            ("RW", "right_wink"),
            ("CL", "closure"),
            ("DG", "downward_gaze"),
            ("NB", "natural_blink"),
            ("SQ", "squint_smile"),
            ("HT", "head_tilt"),
        ]
        parts = [f"{tag}:{self.completed_counts[k]}/{self.quotas[k]}" for tag, k in short if self.quotas[k] > 0]
        return " | ".join(parts)


def _require_finite(name: str, value: float) -> float:
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"Field '{name}' must be finite, got {value!r}")
    return fval


def _require_unit_blendshape(name: str, value: float) -> float:
    fval = _require_finite(name, value)
    if fval < 0.0 or fval > 1.0:
        raise ValueError(f"Blendshape '{name}' must be in [0.0, 1.0], got {fval!r}")
    return fval


def build_collector_row(
    *,
    subject_id: str,
    session_id: str,
    frame_id: int,
    ts_ms: int,
    capture_s: float,
    detected: int,
    cue_label: int,
    cue_phase: str,
    raw_ear_l: float,
    raw_ear_r: float,
    base_ear_l: float,
    base_ear_r: float,
    norm_ear_l: float,
    norm_ear_r: float,
    blendshapes: Sequence[float],
    sx: float,
    sy: float,
    head_pitch_deg: float,
    head_yaw_deg: float,
    head_roll_deg: float,
    hybrid_state: int,
) -> Tuple[object, ...]:
    """Validate and assemble a single 29-column v2 blink collector CSV row."""
    if not subject_id or not str(subject_id).strip():
        raise ValueError("subject_id must be a non-empty string")
    if not session_id or not str(session_id).strip():
        raise ValueError("session_id must be a non-empty string")
    if int(frame_id) < 0:
        raise ValueError(f"frame_id must be >= 0, got {frame_id!r}")
    if int(ts_ms) < 0:
        raise ValueError(f"ts_ms must be >= 0, got {ts_ms!r}")
    if int(detected) not in (0, 1):
        raise ValueError(f"detected must be 0 or 1, got {detected!r}")
    if int(cue_label) not in VALID_CUE_LABELS:
        raise ValueError(f"Invalid cue_label: {cue_label!r}")
    if cue_phase not in VALID_CUE_PHASES:
        raise ValueError(f"Invalid cue_phase: {cue_phase!r}")
    if int(hybrid_state) not in VALID_HYBRID_STATES:
        raise ValueError(f"Invalid hybrid_state: {hybrid_state!r}")
    if len(blendshapes) != 8:
        raise ValueError(f"Expected 8 eye-aligned blendshapes, got {len(blendshapes)}")

    bs_names = (
        "bs_blink_l", "bs_blink_r",
        "bs_lookdown_l", "bs_lookdown_r",
        "bs_squint_l", "bs_squint_r",
        "bs_wide_l", "bs_wide_r",
    )
    bs_vals = tuple(_require_unit_blendshape(n, v) for n, v in zip(bs_names, blendshapes))

    row = (
        BLINK_COLLECTOR_SCHEMA_VERSION,
        str(subject_id).strip(),
        str(session_id).strip(),
        int(frame_id),
        int(ts_ms),
        f"{_require_finite('capture_s', capture_s):.6f}",
        int(detected),
        int(cue_label),
        cue_phase,
        f"{_require_finite('raw_ear_l', raw_ear_l):.6f}",
        f"{_require_finite('raw_ear_r', raw_ear_r):.6f}",
        f"{_require_finite('base_ear_l', base_ear_l):.6f}",
        f"{_require_finite('base_ear_r', base_ear_r):.6f}",
        f"{_require_finite('norm_ear_l', norm_ear_l):.6f}",
        f"{_require_finite('norm_ear_r', norm_ear_r):.6f}",
        *(f"{v:.6f}" for v in bs_vals),
        f"{_require_finite('sx', sx):.6f}",
        f"{_require_finite('sy', sy):.6f}",
        f"{_require_finite('head_pitch_deg', head_pitch_deg):.6f}",
        f"{_require_finite('head_yaw_deg', head_yaw_deg):.6f}",
        f"{_require_finite('head_roll_deg', head_roll_deg):.6f}",
        int(hybrid_state),
    )
    if len(row) != len(BLINK_COLLECTOR_HEADER):
        raise ValueError(f"Internal row width error: {len(row)} != {len(BLINK_COLLECTOR_HEADER)}")
    return row


class BlinkCollectorCsvWriter:
    """Schema-safe CSV writer that refuses to append onto mismatched headers and flushes periodically."""

    def __init__(self, output_path: str, flush_every: int = 30) -> None:
        self.output_path = os.path.abspath(output_path)
        self.flush_every = max(1, int(flush_every))
        os.makedirs(os.path.dirname(self.output_path), exist_ok=True)
        self._fp = None
        self._writer = None
        self.rows_written = 0
        self.flush_count = 0

    def open(self) -> None:
        file_exists = os.path.isfile(self.output_path) and os.path.getsize(self.output_path) > 0
        if file_exists:
            with open(self.output_path, mode="r", encoding="utf-8", newline="") as rf:
                reader = csv.reader(rf)
                existing_header = tuple(next(reader, ()))
            if existing_header != BLINK_COLLECTOR_HEADER:
                raise ValueError(
                    f"Schema mismatch in existing CSV '{self.output_path}': "
                    f"found {len(existing_header)} columns {existing_header!r}, "
                    f"expected {len(BLINK_COLLECTOR_HEADER)} columns for {BLINK_COLLECTOR_SCHEMA_VERSION}."
                )

        self._fp = open(self.output_path, mode="a", encoding="utf-8", newline="")
        self._writer = csv.writer(self._fp)
        if not file_exists:
            self._writer.writerow(BLINK_COLLECTOR_HEADER)
            self._fp.flush()
            self.flush_count += 1

    def write_row(self, row: Sequence[object]) -> None:
        if self._writer is None or self._fp is None:
            raise RuntimeError("BlinkCollectorCsvWriter is not open")
        if len(row) != len(BLINK_COLLECTOR_HEADER):
            raise ValueError(
                f"Row width mismatch: got {len(row)}, expected {len(BLINK_COLLECTOR_HEADER)}"
            )
        self._writer.writerow(row)
        self.rows_written += 1
        if self.rows_written % self.flush_every == 0:
            self._fp.flush()
            self.flush_count += 1

    def flush(self) -> None:
        if self._fp is not None:
            self._fp.flush()
            self.flush_count += 1

    def close(self) -> None:
        if self._fp is not None:
            self._fp.flush()
            self.flush_count += 1
            self._fp.close()
            self._fp = None
            self._writer = None

    def __enter__(self) -> "BlinkCollectorCsvWriter":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def default_session_output_path(
    script_dir: str,
    session_id: Optional[str] = None,
    subject_id: Optional[str] = None,
    session_tag: Optional[str] = None,
) -> str:
    """Return a non-destructive CSV path under ``<script_dir>/datasets/``.

    When ``subject_id`` is ``None`` (legacy v2 call signature), returns
    ``blink_v2_session_<session_id>.csv``. When ``subject_id`` is provided,
    returns ``blink_v2_<sanitized_subject_id>[_<tag>]_<session_id>.csv``.
    """
    sid = session_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    if subject_id is None:
        return os.path.join(script_dir, "datasets", f"blink_v2_session_{sid}.csv")
    clean_subj = sanitize_subject_id(subject_id)
    if session_tag and str(session_tag).strip():
        clean_tag = re.sub(r"[^A-Za-z0-9_-]+", "_", str(session_tag).strip()).strip("_")
        if clean_tag:
            return os.path.join(script_dir, "datasets", f"blink_v2_{clean_subj}_{clean_tag}_{sid}.csv")
    return os.path.join(script_dir, "datasets", f"blink_v2_{clean_subj}_{sid}.csv")


def meta_sidecar_path(csv_path: str) -> str:
    stem, _ = os.path.splitext(os.path.abspath(csv_path))
    return f"{stem}_meta.json"


def _default_beep(kind: str) -> None:
    try:
        import winsound

        if kind == "cue_start":
            winsound.Beep(880, 55)
        elif kind in ("release_start", "cue_end"):
            winsound.Beep(520, 45)
        elif kind == "completed":
            winsound.Beep(1046, 120)
    except Exception:
        pass


class VoiceCueEngine:
    """Non-blocking background audio & Windows TTS cue worker.

    All speech synthesis and optional chimes execute off the OpenCV capture thread
    so ``cap.read()`` never stalls with 110-235 ms synchronous ``winsound.Beep`` gaps.
    On Windows, uses a single persistent hidden PowerShell subprocess running
    ``.NET System.Speech.Synthesis.SpeechSynthesizer`` (zero extra pip packages and
    zero per-cue process startup lag). Supports clean dependency injection via
    ``voice_fn`` and ``beep_fn`` for unit tests.
    """

    def __init__(
        self,
        *,
        enable_voice: bool = True,
        enable_beep: bool = True,
        voice_rate: int = 1,
        voice_fn: Optional[Callable[[str], None]] = None,
        beep_fn: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.enable_voice = bool(enable_voice)
        self.enable_beep = bool(enable_beep)
        self.voice_rate = max(-10, min(10, int(voice_rate)))
        self._voice_fn = voice_fn
        self._beep_fn = beep_fn

        self._speech_queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._beep_queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._stop_event = threading.Event()
        self._closed = False
        self._ps_proc: Optional[subprocess.Popen] = None
        self._ps_failed = False

        self._speech_worker: Optional[threading.Thread] = None
        if self.enable_voice or self._voice_fn is not None:
            self._speech_worker = threading.Thread(
                target=self._run_speech_worker,
                name="VoiceCueEngine-Speech",
                daemon=True,
            )
            self._speech_worker.start()

        self._beep_worker: Optional[threading.Thread] = None
        if self.enable_beep or self._beep_fn is not None:
            self._beep_worker = threading.Thread(
                target=self._run_beep_worker,
                name="VoiceCueEngine-Beep",
                daemon=True,
            )
            self._beep_worker.start()

    @property
    def is_closed(self) -> bool:
        return self._closed

    def speak(self, text: str, *, urgent: bool = False) -> None:
        """Enqueue a spoken prompt without blocking the caller.

        When ``urgent=True`` (e.g., ``"Relax"`` on ``release_start`` or ``"Hold now"``
        on ``cue_start``), any stale queued speech items are discarded immediately so
        the new prompt dispatches with minimal latency and never waits behind chimes.
        """
        if self._closed or not text:
            return
        if not self.enable_voice and self._voice_fn is None:
            return
        cleaned = str(text).replace("\r", " ").replace("\n", " ").strip()
        if not cleaned:
            return
        if urgent:
            while True:
                try:
                    dropped = self._speech_queue.get_nowait()
                except queue.Empty:
                    break
                if dropped is None:
                    self._speech_queue.put(None)
                    return
        self._speech_queue.put(cleaned)

    def chime(self, kind: str) -> None:
        """Enqueue a short chime on its own background worker without delaying speech."""
        if self._closed or not kind:
            return
        if not self.enable_beep and self._beep_fn is None:
            return
        self._beep_queue.put(str(kind))

    def _ensure_ps_tts(self) -> Optional[subprocess.Popen]:
        if self._ps_failed or sys.platform != "win32":
            return None
        if self._ps_proc is not None and self._ps_proc.poll() is None:
            return self._ps_proc
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {self.voice_rate}; "
            "while (($line = [Console]::In.ReadLine()) -ne $null) { "
            "if ($line -eq '__EXIT__') { break }; "
            "if ($line.Length -gt 0) { $s.SpeakAsyncCancelAll(); $s.SpeakAsync($line) | Out-Null } "
            "}; "
            "$s.Dispose()"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._ps_proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                creationflags=creationflags,
            )
            return self._ps_proc
        except Exception:
            self._ps_failed = True
            self._ps_proc = None
            return None

    def _speak_native(self, text: str) -> None:
        proc = self._ensure_ps_tts()
        if proc is not None and proc.stdin is not None:
            try:
                proc.stdin.write(text + "\n")
                proc.stdin.flush()
                return
            except Exception:
                self._ps_failed = True
                self._terminate_ps_proc()
        # Graceful fallback if SpeechSynthesizer is unavailable
        if self.enable_beep:
            _default_beep("cue_start")

    def _terminate_ps_proc(self) -> None:
        proc = self._ps_proc
        self._ps_proc = None
        if proc is None:
            return
        try:
            if proc.stdin is not None and not proc.stdin.closed:
                proc.stdin.write("__EXIT__\n")
                proc.stdin.flush()
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=0.5)
        except Exception:
            try:
                proc.terminate()
                proc.wait(timeout=0.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _run_speech_worker(self) -> None:
        try:
            while True:
                payload = self._speech_queue.get()
                if payload is None:
                    break
                # Coalesce any stale queued speech items so only the freshest cue speaks.
                stop_seen = False
                while True:
                    try:
                        nxt = self._speech_queue.get_nowait()
                    except queue.Empty:
                        break
                    if nxt is None:
                        stop_seen = True
                        break
                    payload = nxt
                if stop_seen:
                    self._speech_queue.put(None)

                if self._stop_event.is_set() and self._voice_fn is None:
                    break

                try:
                    if self._voice_fn is not None:
                        self._voice_fn(payload)
                    elif self.enable_voice:
                        self._speak_native(payload)
                except Exception:
                    pass
        finally:
            self._terminate_ps_proc()

    def _run_beep_worker(self) -> None:
        while True:
            payload = self._beep_queue.get()
            if payload is None:
                break
            if self._stop_event.is_set() and self._beep_fn is None:
                break
            try:
                if self._beep_fn is not None:
                    self._beep_fn(payload)
                elif self.enable_beep:
                    _default_beep(payload)
            except Exception:
                pass

    def close(self, timeout_s: float = 1.5) -> None:
        """Stop background audio workers and clean up any TTS subprocess."""
        if self._closed:
            return
        self._closed = True
        self._stop_event.set()
        self._speech_queue.put(None)
        self._beep_queue.put(None)
        wait_each = max(0.1, float(timeout_s))
        if self._speech_worker is not None and self._speech_worker.is_alive():
            self._speech_worker.join(timeout=wait_each)
        if self._beep_worker is not None and self._beep_worker.is_alive():
            self._beep_worker.join(timeout=wait_each)
        self._terminate_ps_proc()


def _draw_centered_pill(
    frame,
    text: str,
    cx: int,
    cy: int,
    *,
    font_scale: float = 0.72,
    text_color: Tuple[int, int, int] = (255, 255, 255),
    bg_color: Tuple[int, int, int] = (22, 22, 22),
    thickness: int = 2,
    alpha: float = 0.72,
) -> None:
    """Draw a high-contrast centered text pill so eyes never have to scan screen edges."""
    import cv2

    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, th), baseline = cv2.getTextSize(text, font, font_scale, thickness)
    pad_x, pad_y = 14, 9
    h, w = frame.shape[:2]
    x1 = max(4, int(cx - tw // 2 - pad_x))
    y1 = max(4, int(cy - th // 2 - pad_y))
    x2 = min(w - 4, int(cx + tw // 2 + pad_x))
    y2 = min(h - 4, int(cy + th // 2 + pad_y + baseline // 2))
    if x2 > x1 and y2 > y1:
        roi = frame[y1:y2, x1:x2]
        overlay = roi.copy()
        overlay[:] = bg_color
        cv2.addWeighted(overlay, alpha, roi, 1.0 - alpha, 0.0, dst=roi)
        cv2.rectangle(frame, (x1, y1), (x2, y2), text_color, 1, cv2.LINE_AA)
    tx = max(8, int(cx - tw // 2))
    ty = max(th + 8, int(cy + th // 2 - 1))
    cv2.putText(frame, text, (tx, ty), font, font_scale, text_color, thickness, cv2.LINE_AA)


def _draw_centered_fixation_hud(
    frame,
    *,
    frame_w: int,
    frame_h: int,
    ring_color: Tuple[int, int, int],
    label: str,
    progress_frac: Optional[float] = None,
    sub_label: Optional[str] = None,
    bottom_bar: Optional[str] = None,
) -> None:
    """Render a minimal center-locked fixation dot + circular status/progress ring."""
    import cv2

    cx, cy = frame_w // 2, frame_h // 2
    radius = max(42, min(60, int(min(frame_w, frame_h) * 0.115)))

    # Subtle track ring
    cv2.circle(frame, (cx, cy), radius, (75, 75, 75), 5, cv2.LINE_AA)
    if progress_frac is not None:
        frac = max(0.0, min(1.0, float(progress_frac)))
        sweep = int(round(360.0 * frac))
        if sweep > 0:
            cv2.ellipse(
                frame,
                (cx, cy),
                (radius, radius),
                -90.0,
                0.0,
                float(sweep),
                ring_color,
                6,
                cv2.LINE_AA,
            )
    else:
        cv2.circle(frame, (cx, cy), radius, ring_color, 5, cv2.LINE_AA)

    # Crisp centered fixation dot
    cv2.circle(frame, (cx, cy), 7, (15, 15, 15), -1, cv2.LINE_AA)
    cv2.circle(frame, (cx, cy), 4, (255, 255, 255), -1, cv2.LINE_AA)

    if label:
        _draw_centered_pill(
            frame,
            label,
            cx,
            max(28, cy - radius - 30),
            font_scale=0.68,
            text_color=ring_color,
            thickness=2,
        )
    if sub_label:
        _draw_centered_pill(
            frame,
            sub_label,
            cx,
            min(frame_h - 46, cy + radius + 30),
            font_scale=0.52,
            text_color=(220, 220, 220),
            thickness=1,
            alpha=0.62,
        )
    if bottom_bar:
        cv2.putText(
            frame,
            bottom_bar,
            (14, max(20, frame_h - 12)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            (185, 185, 185),
            1,
            cv2.LINE_AA,
        )


class DataCollector:
    def __init__(
        self,
        output_file: Optional[str] = None,
        subject_id: str = "subject_01",
        *,
        session_id: Optional[str] = None,
        session_tag: str = "",
        glasses: str = "none",
        lighting: str = "normal",
        camera_index: int = 0,
        mirror_frame: bool = True,
        guided: bool = False,
        timing_preset: Optional[str] = None,
        reps_wink: int = 10,
        reps_closure: int = 8,
        reps_neg: int = 6,
        reps_blink: int = 10,
        neutral_warmup_s: float = 15.0,
        rest_s: float = 1.5,
        block_rest_s: float = 3.0,
        block_size: int = 3,
        self_paced: bool = False,
        seed: int = 42,
        enable_voice: Optional[bool] = None,
        enable_beep: bool = True,
        extended_calibration: Optional[bool] = None,
        show_debug_hud: Optional[bool] = None,
        flush_every: int = 30,
        cap_factory: Optional[Callable[[int], object]] = None,
        detector_factory: Optional[Callable[[], object]] = None,
        clock_fn: Optional[Callable[[], float]] = None,
        display_fn: Optional[Callable[[object, Dict[str, object]], int]] = None,
        beep_fn: Optional[Callable[[str], None]] = None,
        voice_fn: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.script_dir = _THIS_DIR
        self.subject_id = sanitize_subject_id(subject_id)
        self.session_id = session_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_tag = str(session_tag or "").strip()
        glasses_norm = GLASSES_ALIASES.get(glasses, glasses)
        if glasses_norm not in GLASSES_CHOICES:
            raise ValueError(f"Unsupported glasses={glasses!r}; expected one of {GLASSES_CHOICES}")
        if lighting not in LIGHTING_CHOICES:
            raise ValueError(f"Unsupported lighting={lighting!r}; expected one of {LIGHTING_CHOICES}")
        self.glasses = glasses_norm
        self.lighting = lighting
        self.camera_index = int(camera_index)
        self.mirror_frame = bool(mirror_frame)
        self.guided = bool(guided)
        resolved_preset = timing_preset or ("guided" if self.guided else "default")
        if resolved_preset not in TIMING_PRESET_CHOICES:
            raise ValueError(
                f"Unsupported timing_preset={resolved_preset!r}; expected one of {TIMING_PRESET_CHOICES}"
            )
        self.timing_preset = resolved_preset
        self.cue_specs = HUMAN_GUIDED_CUE_SPECS if self.timing_preset == "guided" else DEFAULT_CUE_SPECS
        # Default TTS on for live interactive runs, off for headless/mocked display_fn runs unless requested.
        self.enable_voice = (display_fn is None or voice_fn is not None) if enable_voice is None else bool(enable_voice)
        self.enable_beep = bool(enable_beep)
        # Default 3-stage personal range calibration (open + closure + taskbar gaze) on for live guided runs,
        # off for headless/mocked display_fn runs or manual mode unless explicitly requested.
        self.extended_calibration = (
            (self.guided and display_fn is None)
            if extended_calibration is None
            else bool(extended_calibration)
        )
        self.show_debug_hud = (not self.guided) if show_debug_hud is None else bool(show_debug_hud)
        self.flush_every = max(1, int(flush_every))

        if output_file:
            self.output_file = os.path.abspath(output_file)
        else:
            # Preserve legacy naming when instantiated with default subject_id="subject_01" & no tag
            use_subj = None if (self.subject_id == "subject_01" and not self.session_tag) else self.subject_id
            self.output_file = default_session_output_path(
                self.script_dir,
                self.session_id,
                subject_id=use_subj,
                session_tag=self.session_tag or None,
            )

        self._cap_factory = cap_factory
        self._detector_factory = detector_factory
        self._clock_fn = clock_fn or time.perf_counter
        self._display_fn = display_fn
        self._beep_fn = beep_fn
        self._voice_fn = voice_fn
        self._audio: Optional[VoiceCueEngine] = None

        if self._detector_factory is not None:
            self.detector = self._detector_factory()
        else:
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision

            model_path = os.path.abspath(os.path.join(self.script_dir, "..", "..", "assets", "face_landmarker.task"))
            if not os.path.exists(model_path):
                raise FileNotFoundError(f"Model not found at:\n{model_path}")

            base_options = python.BaseOptions(model_asset_path=model_path)
            options = vision.FaceLandmarkerOptions(
                base_options=base_options,
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,
                min_face_detection_confidence=0.5,
                min_face_presence_confidence=0.5,
                min_tracking_confidence=0.5,
                output_facial_transformation_matrixes=True,
                output_face_blendshapes=True,
            )
            self.detector = vision.FaceLandmarker.create_from_options(options)

        self.hybrid_blink = HybridBlinkDetector()
        self.cue_sm = CueEventStateMachine(self.cue_specs)
        self.schedule: Optional[GuidedCueSchedule] = (
            GuidedCueSchedule(
                self.cue_specs,
                reps_wink=reps_wink,
                reps_closure=reps_closure,
                reps_neg=reps_neg,
                reps_blink=reps_blink,
                neutral_warmup_s=neutral_warmup_s,
                rest_s=rest_s,
                block_rest_s=block_rest_s,
                block_size=block_size,
                self_paced=self_paced,
                seed=seed,
            )
            if self.guided
            else None
        )
        self.last_metadata: Optional[Dict[str, object]] = None
        self.last_flush_count: int = 0

    def _speak(self, text: str, *, urgent: bool = False) -> None:
        if self._audio is not None:
            self._audio.speak(text, urgent=urgent)

    def _play_beep(self, kind: str) -> None:
        if self._audio is not None:
            self._audio.chime(kind)

    def run(self) -> Dict[str, object]:
        import cv2
        import mediapipe as mp

        frame_id = 0
        written_rows = 0
        frame_w = 0
        frame_h = 0
        first_written_s: Optional[float] = None
        last_written_s: Optional[float] = None
        cue_trigger_counts: Dict[str, int] = {k: 0 for k in self.cue_specs}
        phase_frame_counts: Dict[str, int] = {}
        completed_cleanly = False
        recalibration_count = 0

        def _med_round(vals: Sequence[float]) -> Optional[float]:
            return round(float(statistics.median(vals)), 6) if vals else None

        def _new_sample_bag(keys: Sequence[str]) -> Dict[str, List[float]]:
            return {k: [] for k in keys}

        open_keys = ("raw_ear_l", "raw_ear_r", "bs_blink_l", "bs_blink_r", "sy", "head_pitch_deg")
        closed_keys = ("raw_ear_l", "raw_ear_r", "norm_ear_l", "norm_ear_r", "bs_blink_l", "bs_blink_r")
        dg_keys = (
            "bs_lookdown_l", "bs_lookdown_r", "bs_blink_l", "bs_blink_r",
            "norm_ear_l", "norm_ear_r", "sy", "head_pitch_deg",
        )
        open_samples = _new_sample_bag(open_keys)
        closure_all = _new_sample_bag(closed_keys)
        closure_steady = _new_sample_bag(closed_keys)
        dg_all = _new_sample_bag(dg_keys)
        dg_steady = _new_sample_bag(dg_keys)
        cal_stage = "open"
        extended_cal_completed = False
        ext_stage_start_s = 0.0
        cal_stats: Dict[str, Optional[float]] = {
            "cal_open_ear_l": None,
            "cal_open_ear_r": None,
            "cal_open_bs_blink_l": None,
            "cal_open_bs_blink_r": None,
            "cal_open_sy": None,
            "cal_open_head_pitch_deg": None,
            "cal_closed_ear_l": None,
            "cal_closed_ear_r": None,
            "cal_closed_norm_ear_l": None,
            "cal_closed_norm_ear_r": None,
            "cal_closed_bs_blink_l": None,
            "cal_closed_bs_blink_r": None,
            "cal_dg_bs_lookdown_l": None,
            "cal_dg_bs_lookdown_r": None,
            "cal_dg_bs_blink_l": None,
            "cal_dg_bs_blink_r": None,
            "cal_dg_norm_ear_l": None,
            "cal_dg_norm_ear_r": None,
            "cal_dg_sy": None,
            "cal_dg_head_pitch_deg": None,
        }

        with BlinkCollectorCsvWriter(self.output_file, flush_every=self.flush_every) as csv_writer:
            cap = self._cap_factory(self.camera_index) if self._cap_factory is not None else cv2.VideoCapture(self.camera_index)
            self._audio = VoiceCueEngine(
                enable_voice=self.enable_voice,
                enable_beep=self.enable_beep,
                voice_fn=self._voice_fn,
                beep_fn=self._beep_fn,
            )
            print("--- BLINK V2 CUED DATA COLLECTOR STARTED ---")
            print(f"Subject ID : {self.subject_id} | Glasses: {self.glasses} | Lighting: {self.lighting}")
            mode_tag = "GUIDED (SELF-PACED)" if (self.guided and self.schedule and self.schedule.self_paced) else (
                "GUIDED" if self.guided else "MANUAL"
            )
            print(
                f"Mode       : {mode_tag} ({self.timing_preset} timings | "
                f"voice={'ON' if self.enable_voice else 'OFF'} | mirror={'ON' if self.mirror_frame else 'OFF'} | "
                f"range_cal={'ON' if self.extended_calibration else 'OFF'})"
            )
            print(f"Session CSV: {self.output_file}")
            print("Sit in your normal relaxed posture and look at the center dot with relaxed eyes for calibration...")
            print("Mirror check: wink your LEFT eye -> confirm L side moves (if R moves, re-run with --no-mirror).")
            self._speak(VOICE_CALIBRATION_START)

            t0 = float(self._clock_fn())
            calib_started_s = 0.0
            last_ts_ms = 0
            last_capture_us: Optional[int] = None

            try:
                while cap.isOpened():
                    success, frame = cap.read()
                    if not success:
                        break

                    raw_now_s = max(0.0, float(self._clock_fn()) - t0)
                    # Enforce strict monotonicity on the microsecond (:.6f) CSV grid so
                    # serialized capture_s values can never round back to equality.
                    now_us = int(round(raw_now_s * 1_000_000.0))
                    if last_capture_us is not None and now_us <= last_capture_us:
                        now_us = last_capture_us + 1
                    last_capture_us = now_us
                    now_s = now_us / 1_000_000.0
                    ts_ms = max(last_ts_ms + 1, int(round(now_s * 1000.0)))
                    last_ts_ms = ts_ms
                    frame_id += 1

                    if self.mirror_frame:
                        frame = cv2.flip(frame, 1)
                    frame_h, frame_w, _ = frame.shape

                    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
                    results = self.detector.detect_for_video(mp_image, ts_ms)

                    # Advance automated guided schedule only after all startup calibration stages complete.
                    sched_event = None
                    if self.schedule is not None and self.hybrid_blink.is_calibrated and cal_stage == "done":
                        sched_event = self.schedule.update(now_s, self.cue_sm)
                        if sched_event == "heads_up":
                            nxt_item = self.schedule.next_item
                            if nxt_item is not None:
                                self._speak(
                                    format_heads_up_speech(nxt_item, self_paced=self.schedule.self_paced)
                                )
                        elif sched_event == "cue_start":
                            cname = self.schedule.current_cue_name
                            if cname:
                                cue_trigger_counts[cname] = cue_trigger_counts.get(cname, 0) + 1
                            self._speak(CUE_START_SPEECH.get(cname or "", "Hold now"), urgent=True)
                            self._play_beep("cue_start")
                        elif sched_event == "release_start":
                            self._speak(VOICE_RELEASE, urgent=True)
                            self._play_beep("release_start")
                        elif sched_event == "completed":
                            self._speak(VOICE_SESSION_COMPLETE, urgent=True)
                            self._play_beep("completed")

                    cue_label, cue_phase = self.cue_sm.current(now_s)
                    hud_info: Dict[str, object] = {
                        "frame_id": frame_id,
                        "now_s": now_s,
                        "calibrated": bool(self.hybrid_blink.is_calibrated and cal_stage == "done"),
                        "calibration_stage": cal_stage,
                        "cue_label": cue_label,
                        "cue_phase": cue_phase,
                        "schedule_event": sched_event,
                        "schedule_finished": bool(self.schedule.is_finished) if self.schedule else False,
                        "awaiting_user_go": bool(self.schedule.awaiting_user_go) if self.schedule else False,
                        "debug_hud": self.show_debug_hud,
                    }

                    if results.face_landmarks and results.facial_transformation_matrixes:
                        first_face_landmarks = results.face_landmarks[0]
                        pose_matrix = results.facial_transformation_matrixes[0]
                        bs_list = getattr(results, "face_blendshapes", None)
                        blendshapes = extract_eye_blendshapes(bs_list[0]) if bs_list else None

                        raw_left_ear = calculate_ear(first_face_landmarks, LEFT_EYE, frame_w, frame_h)
                        raw_right_ear = calculate_ear(first_face_landmarks, RIGHT_EYE, frame_w, frame_h)
                        sx, sy, head_pitch, head_yaw, head_roll = extract_gaze_features(
                            first_face_landmarks, pose_matrix
                        )

                        ear_valid = (
                            math.isfinite(raw_left_ear) and math.isfinite(raw_right_ear)
                            and all(math.isfinite(v) for v in (sx, sy, head_pitch, head_yaw, head_roll))
                            and blendshapes is not None
                        )
                        if not ear_valid:
                            self.hybrid_blink.reset_tracking_state()
                            _draw_centered_fixation_hud(
                                frame,
                                frame_w=frame_w,
                                frame_h=frame_h,
                                ring_color=(0, 0, 255),
                                label="INVALID LANDMARKS",
                                sub_label="Keep face centered in frame",
                                bottom_bar="Q:Quit",
                            )
                        elif not self.hybrid_blink.is_calibrated:
                            was_calibrated = self.hybrid_blink.is_calibrated
                            open_samples["raw_ear_l"].append(float(raw_left_ear))
                            open_samples["raw_ear_r"].append(float(raw_right_ear))
                            open_samples["bs_blink_l"].append(float(blendshapes[0]))
                            open_samples["bs_blink_r"].append(float(blendshapes[1]))
                            open_samples["sy"].append(float(sy))
                            open_samples["head_pitch_deg"].append(float(head_pitch))
                            self.hybrid_blink.update_calibration(
                                raw_left_ear, raw_right_ear, head_pitch, sy, blendshapes
                            )
                            cur_c = self.hybrid_blink.current_calibration_frames
                            tot_c = max(1, self.hybrid_blink.calibration_frame_count)
                            sub_hint = (
                                "Normal relaxed posture & relaxed eyes"
                                if (now_s - calib_started_s) <= 5.0
                                else "Relaxed eyes & centered, improve lighting"
                            )
                            cal_title = (
                                f"CAL 1/3: RELAXED OPEN ({cur_c}/{tot_c})"
                                if (self.extended_calibration and not extended_cal_completed)
                                else f"CALIBRATING ({cur_c}/{tot_c})"
                            )
                            _draw_centered_fixation_hud(
                                frame,
                                frame_w=frame_w,
                                frame_h=frame_h,
                                ring_color=(0, 165, 255),
                                label=cal_title,
                                progress_frac=cur_c / float(tot_c),
                                sub_label=sub_hint,
                                bottom_bar="R:Recal | Q:Quit",
                            )
                            if not was_calibrated and self.hybrid_blink.is_calibrated:
                                cal_stats["cal_open_ear_l"] = _med_round(open_samples["raw_ear_l"])
                                cal_stats["cal_open_ear_r"] = _med_round(open_samples["raw_ear_r"])
                                cal_stats["cal_open_bs_blink_l"] = _med_round(open_samples["bs_blink_l"])
                                cal_stats["cal_open_bs_blink_r"] = _med_round(open_samples["bs_blink_r"])
                                cal_stats["cal_open_sy"] = _med_round(open_samples["sy"])
                                cal_stats["cal_open_head_pitch_deg"] = _med_round(open_samples["head_pitch_deg"])
                                if self.extended_calibration and not extended_cal_completed:
                                    cal_stage = "closure"
                                    ext_stage_start_s = now_s
                                    closure_all = _new_sample_bag(closed_keys)
                                    closure_steady = _new_sample_bag(closed_keys)
                                    hud_info["calibration_stage"] = cal_stage
                                    self._speak(VOICE_CALIBRATION_CLOSURE, urgent=True)
                                    self._play_beep("cue_start")
                                    print("\nCalibration 1/3 (Relaxed Open) done! Step 2/3: Close both eyes firmly for 2s...")
                                else:
                                    cal_stage = "done"
                                    hud_info["calibrated"] = True
                                    hud_info["calibration_stage"] = cal_stage
                                    if self.schedule is not None and not self.schedule.is_finished:
                                        if not self.schedule.is_started:
                                            self.schedule.start(now_s)
                                            self._speak(VOICE_CALIBRATION_DONE)
                                        else:
                                            self.schedule.resume_after_recalibration(now_s)
                                            self._speak("Recalibration complete.")
                                    else:
                                        self._speak(VOICE_CALIBRATION_DONE)
                                    print("\nCalibration Complete!")
                                    if self.guided:
                                        print("Guided schedule active! Keep eyes on center dot and follow voice prompts.")
                                        print("Keys: 'P' pause/resume | 'R' recalibrate | 'D' debug overlay | 'SPACE' go/neutral | 'Q' quit")
                                    else:
                                        print("Keys: '1' L-Wink | '2' R-Wink | '3' Closure | '4' DownGaze | "
                                              "'5' NatBlink | '6' Squint | '7' HeadTilt | 'SPACE' Neutral | 'R' Recal | 'D' Debug | 'Q' Quit")
                        elif cal_stage == "closure":
                            base_l = self.hybrid_blink.baseline_left_ear
                            base_r = self.hybrid_blink.baseline_right_ear
                            c_norm_l = (raw_left_ear / base_l) if base_l > 0.0 else 0.0
                            c_norm_r = (raw_right_ear / base_r) if base_r > 0.0 else 0.0
                            elapsed = max(0.0, now_s - ext_stage_start_s)
                            for bag in (
                                (closure_all, closure_steady)
                                if elapsed >= EXTENDED_CAL_CLOSURE_SETTLE_S
                                else (closure_all,)
                            ):
                                bag["raw_ear_l"].append(float(raw_left_ear))
                                bag["raw_ear_r"].append(float(raw_right_ear))
                                bag["norm_ear_l"].append(float(c_norm_l))
                                bag["norm_ear_r"].append(float(c_norm_r))
                                bag["bs_blink_l"].append(float(blendshapes[0]))
                                bag["bs_blink_r"].append(float(blendshapes[1]))
                            _draw_centered_fixation_hud(
                                frame,
                                frame_w=frame_w,
                                frame_h=frame_h,
                                ring_color=(0, 200, 255),
                                label="CAL 2/3: CLOSE BOTH EYES",
                                progress_frac=min(1.0, elapsed / max(1e-6, EXTENDED_CAL_CLOSURE_S)),
                                sub_label="Keep both eyes firmly closed",
                                bottom_bar="R:Recal | Q:Quit",
                            )
                            if elapsed >= EXTENDED_CAL_CLOSURE_S:
                                src = closure_steady if len(closure_steady["raw_ear_l"]) >= 8 else closure_all
                                cal_stats["cal_closed_ear_l"] = _med_round(src["raw_ear_l"])
                                cal_stats["cal_closed_ear_r"] = _med_round(src["raw_ear_r"])
                                cal_stats["cal_closed_norm_ear_l"] = _med_round(src["norm_ear_l"])
                                cal_stats["cal_closed_norm_ear_r"] = _med_round(src["norm_ear_r"])
                                cal_stats["cal_closed_bs_blink_l"] = _med_round(src["bs_blink_l"])
                                cal_stats["cal_closed_bs_blink_r"] = _med_round(src["bs_blink_r"])
                                cal_stage = "downward_gaze"
                                ext_stage_start_s = now_s
                                dg_all = _new_sample_bag(dg_keys)
                                dg_steady = _new_sample_bag(dg_keys)
                                hud_info["calibration_stage"] = cal_stage
                                self._speak(VOICE_CALIBRATION_DOWNWARD_GAZE, urgent=True)
                                self._play_beep("cue_start")
                                print("Calibration 2/3 (Full Closure) done! Step 3/3: Look at bottom of screen / taskbar (eyes open)...")
                        elif cal_stage == "downward_gaze":
                            base_l = self.hybrid_blink.baseline_left_ear
                            base_r = self.hybrid_blink.baseline_right_ear
                            d_norm_l = (raw_left_ear / base_l) if base_l > 0.0 else 0.0
                            d_norm_r = (raw_right_ear / base_r) if base_r > 0.0 else 0.0
                            elapsed = max(0.0, now_s - ext_stage_start_s)
                            for bag in (
                                (dg_all, dg_steady)
                                if elapsed >= EXTENDED_CAL_DOWNWARD_SETTLE_S
                                else (dg_all,)
                            ):
                                bag["bs_lookdown_l"].append(float(blendshapes[2]))
                                bag["bs_lookdown_r"].append(float(blendshapes[3]))
                                bag["bs_blink_l"].append(float(blendshapes[0]))
                                bag["bs_blink_r"].append(float(blendshapes[1]))
                                bag["norm_ear_l"].append(float(d_norm_l))
                                bag["norm_ear_r"].append(float(d_norm_r))
                                bag["sy"].append(float(sy))
                                bag["head_pitch_deg"].append(float(head_pitch))
                            _draw_centered_fixation_hud(
                                frame,
                                frame_w=frame_w,
                                frame_h=frame_h,
                                ring_color=(255, 200, 0),
                                label="CAL 3/3: LOOK AT TASKBAR",
                                progress_frac=min(1.0, elapsed / max(1e-6, EXTENDED_CAL_DOWNWARD_S)),
                                sub_label="Bottom edge of screen, eyes open",
                                bottom_bar="R:Recal | Q:Quit",
                            )
                            if elapsed >= EXTENDED_CAL_DOWNWARD_S:
                                src = dg_steady if len(dg_steady["sy"]) >= 8 else dg_all
                                cal_stats["cal_dg_bs_lookdown_l"] = _med_round(src["bs_lookdown_l"])
                                cal_stats["cal_dg_bs_lookdown_r"] = _med_round(src["bs_lookdown_r"])
                                cal_stats["cal_dg_bs_blink_l"] = _med_round(src["bs_blink_l"])
                                cal_stats["cal_dg_bs_blink_r"] = _med_round(src["bs_blink_r"])
                                cal_stats["cal_dg_norm_ear_l"] = _med_round(src["norm_ear_l"])
                                cal_stats["cal_dg_norm_ear_r"] = _med_round(src["norm_ear_r"])
                                cal_stats["cal_dg_sy"] = _med_round(src["sy"])
                                cal_stats["cal_dg_head_pitch_deg"] = _med_round(src["head_pitch_deg"])
                                extended_cal_completed = True
                                cal_stage = "done"
                                self.hybrid_blink.reset_tracking_state()
                                hud_info["calibrated"] = True
                                hud_info["calibration_stage"] = cal_stage
                                if self.schedule is not None and not self.schedule.is_finished:
                                    if not self.schedule.is_started:
                                        self.schedule.start(now_s)
                                self._speak(VOICE_CALIBRATION_DONE, urgent=True)
                                print("\nCalibration Complete (3/3 stages)!")
                                if self.guided:
                                    print("Guided schedule active! Keep eyes on center dot and follow voice prompts.")
                                    print("Keys: 'P' pause/resume | 'R' recalibrate | 'D' debug overlay | 'SPACE' go/neutral | 'Q' quit")
                                else:
                                    print("Keys: '1' L-Wink | '2' R-Wink | '3' Closure | '4' DownGaze | "
                                          "'5' NatBlink | '6' Squint | '7' HeadTilt | 'SPACE' Neutral | 'R' Recal | 'D' Debug | 'Q' Quit")
                        else:
                            state, score_l, score_r, norm_l, norm_r, _ = self.hybrid_blink.step(
                                raw_left_ear, raw_right_ear, head_pitch, sy, ts_ms, blendshapes, capture_s=now_s
                            )
                            row = build_collector_row(
                                subject_id=self.subject_id,
                                session_id=self.session_id,
                                frame_id=frame_id,
                                ts_ms=ts_ms,
                                capture_s=now_s,
                                detected=1,
                                cue_label=cue_label,
                                cue_phase=cue_phase,
                                raw_ear_l=raw_left_ear,
                                raw_ear_r=raw_right_ear,
                                base_ear_l=self.hybrid_blink.baseline_left_ear,
                                base_ear_r=self.hybrid_blink.baseline_right_ear,
                                norm_ear_l=norm_l,
                                norm_ear_r=norm_r,
                                blendshapes=blendshapes,
                                sx=sx,
                                sy=sy,
                                head_pitch_deg=head_pitch,
                                head_yaw_deg=head_yaw,
                                head_roll_deg=head_roll,
                                hybrid_state=state,
                            )
                            csv_writer.write_row(row)
                            written_rows += 1
                            if first_written_s is None:
                                first_written_s = now_s
                            last_written_s = now_s
                            phase_frame_counts[cue_phase] = phase_frame_counts.get(cue_phase, 0) + 1
                            hud_info["hybrid_state"] = state

                            # --- Center-focused minimal HUD (guided) or debug/manual HUD ---
                            active_name = self.cue_sm.active_cue_name
                            if self.guided:
                                bottom_keys = "Space:Go " if (self.schedule and self.schedule.self_paced) else ""
                                bottom_bar = (
                                    f"{self.schedule.completed_total}/{self.schedule.total_cues} | "
                                    f"{bottom_keys}P:Pause R:Recal D:Debug Q:Quit"
                                    if self.schedule is not None
                                    else "D:Debug Q:Quit"
                                )
                                if active_name is not None:
                                    short_lbl = CUE_SHORT_LABELS.get(active_name, active_name.upper())
                                    el, _ = self.cue_sm.progress(now_s)
                                    spec = self.cue_specs[active_name]
                                    it = self.schedule.current_item if self.schedule is not None else None
                                    rep_sub = f"Rep {it.rep_in_block}/{it.block_len}" if (it and it.block_len > 1) else None
                                    if cue_phase == "prepare":
                                        _draw_centered_fixation_hud(
                                            frame,
                                            frame_w=frame_w,
                                            frame_h=frame_h,
                                            ring_color=(0, 230, 255),
                                            label=f"GET READY -> {short_lbl}",
                                            sub_label=rep_sub,
                                            bottom_bar=bottom_bar,
                                        )
                                    elif cue_phase.startswith("active_"):
                                        active_el = max(0.0, el - spec.prepare_s)
                                        rem_frac = max(0.0, 1.0 - active_el / max(1e-6, spec.active_s))
                                        _draw_centered_fixation_hud(
                                            frame,
                                            frame_w=frame_w,
                                            frame_h=frame_h,
                                            ring_color=(0, 255, 80),
                                            label=CUE_ACTIVE_LABELS.get(active_name, f"HOLD: {short_lbl}"),
                                            progress_frac=rem_frac,
                                            sub_label=rep_sub,
                                            bottom_bar=bottom_bar,
                                        )
                                    else:
                                        _draw_centered_fixation_hud(
                                            frame,
                                            frame_w=frame_w,
                                            frame_h=frame_h,
                                            ring_color=(255, 190, 80),
                                            label="RELAX",
                                            sub_label="Return eyes to center dot",
                                            bottom_bar=bottom_bar,
                                        )
                                elif self.schedule is not None:
                                    if self.schedule.is_finished:
                                        _draw_centered_fixation_hud(
                                            frame,
                                            frame_w=frame_w,
                                            frame_h=frame_h,
                                            ring_color=(0, 255, 80),
                                            label="SESSION COMPLETE! Press Q",
                                            progress_frac=1.0,
                                            bottom_bar=bottom_bar,
                                        )
                                    elif self.schedule.paused:
                                        _draw_centered_fixation_hud(
                                            frame,
                                            frame_w=frame_w,
                                            frame_h=frame_h,
                                            ring_color=(0, 165, 255),
                                            label="PAUSED (Press P)",
                                            bottom_bar=bottom_bar,
                                        )
                                    elif self.schedule.self_paced and self.schedule.awaiting_user_go:
                                        nxt = self.schedule.next_cue_name or ""
                                        it = self.schedule.next_item
                                        rep_sub = f"Rep {it.rep_in_block}/{it.block_len}" if (it and it.block_len > 1) else None
                                        _draw_centered_fixation_hud(
                                            frame,
                                            frame_w=frame_w,
                                            frame_h=frame_h,
                                            ring_color=(200, 200, 200),
                                            label=f"PRESS SPACE: {CUE_SHORT_LABELS.get(nxt, nxt)}",
                                            sub_label=rep_sub,
                                            bottom_bar=bottom_bar,
                                        )
                                    else:
                                        rem = self.schedule.seconds_until_next(now_s)
                                        nxt = self.schedule.next_cue_name or ""
                                        _draw_centered_fixation_hud(
                                            frame,
                                            frame_w=frame_w,
                                            frame_h=frame_h,
                                            ring_color=(165, 165, 165),
                                            label=f"NEXT: {CUE_SHORT_LABELS.get(nxt, nxt)} ({rem:.1f}s)",
                                            sub_label="Eyes relaxed on center dot",
                                            bottom_bar=bottom_bar,
                                        )
                            else:
                                if active_name is not None:
                                    prompt = CUE_DISPLAY_PROMPTS.get(active_name, active_name.upper())
                                    phase_tag = "GET READY" if cue_phase == "prepare" else (
                                        "RELAX" if cue_phase == "release" else "DO NOW"
                                    )
                                    banner_col = (0, 255, 255) if cue_phase != "release" else (255, 190, 80)
                                    if cue_phase.startswith("active_"):
                                        banner_col = (0, 255, 0)
                                    cv2.putText(frame, f"[{phase_tag}] {prompt}", (20, 38),
                                                cv2.FONT_HERSHEY_SIMPLEX, 0.72, banner_col, 2)
                                else:
                                    cv2.putText(frame, f"CUE: {cue_phase} (label={cue_label}) | HYBRID={state}", (20, 38),
                                                cv2.FONT_HERSHEY_SIMPLEX, 0.72, (0, 255, 0), 2)

                            if self.show_debug_hud:
                                cv2.putText(
                                    frame,
                                    f"nEAR L={norm_l:.2f} R={norm_r:.2f} | Score L={score_l:.2f} R={score_r:.2f} | H={state}",
                                    (14, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (220, 255, 220), 1, cv2.LINE_AA,
                                )
                                if self.schedule is not None:
                                    cv2.putText(
                                        frame,
                                        self.schedule.progress_summary(),
                                        (14, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 220, 255), 1, cv2.LINE_AA,
                                    )

                        if self.show_debug_hud:
                            for idx in LEFT_EYE + RIGHT_EYE:
                                lm = first_face_landmarks[idx]
                                cv2.circle(frame, (int(lm.x * frame_w), int(lm.y * frame_h)), 2, (0, 255, 0), -1)
                            for idx in (LEFT_IRIS, RIGHT_IRIS):
                                lm = first_face_landmarks[idx]
                                cv2.circle(frame, (int(lm.x * frame_w), int(lm.y * frame_h)), 3, (0, 0, 255), -1)
                    else:
                        self.hybrid_blink.reset_tracking_state()
                        _draw_centered_fixation_hud(
                            frame,
                            frame_w=frame_w,
                            frame_h=frame_h,
                            ring_color=(0, 0, 255),
                            label="NO FACE DETECTED",
                            sub_label="Center your face in front of camera",
                            bottom_bar="Q:Quit",
                        )

                    if self._display_fn is not None:
                        key = int(self._display_fn(frame, hud_info)) & 0xFF
                    else:
                        cv2.imshow("Blink v2 Cued Data Collector (Q to Quit)", frame)
                        key = cv2.waitKey(1) & 0xFF

                    if key in (ord("q"), ord("Q")):
                        break
                    elif key in (ord("d"), ord("D")):
                        self.show_debug_hud = not self.show_debug_hud
                    elif key in (ord(" "), 13, 10):
                        if (
                            self.schedule is not None
                            and self.schedule.self_paced
                            and self.schedule.awaiting_user_go
                            and self.hybrid_blink.is_calibrated
                            and cal_stage == "done"
                        ):
                            ev = self.schedule.trigger_next_self_paced(now_s, self.cue_sm)
                            if ev == "cue_start":
                                cname = self.schedule.current_cue_name
                                if cname:
                                    cue_trigger_counts[cname] = cue_trigger_counts.get(cname, 0) + 1
                                self._speak(CUE_START_SPEECH.get(cname or "", "Hold now"), urgent=True)
                                self._play_beep("cue_start")
                        elif key == ord(" "):
                            if self.schedule is not None:
                                self.schedule.rewind_in_flight(now_s, self.cue_sm)
                            else:
                                self.cue_sm.reset_neutral()
                    elif key in (ord("r"), ord("R")):
                        self.hybrid_blink.recalibrate()
                        cal_stage = "open"
                        open_samples = _new_sample_bag(open_keys)
                        if self.schedule is not None:
                            self.schedule.rewind_in_flight(now_s, self.cue_sm)
                        else:
                            self.cue_sm.reset_neutral()
                        calib_started_s = now_s
                        recalibration_count += 1
                        self._speak(VOICE_CALIBRATION_START)
                    elif key in (ord("p"), ord("P")) and self.schedule is not None:
                        self.schedule.toggle_pause(now_s, self.cue_sm)
                    elif key in CUE_HOTKEYS and not self.guided:
                        cname = CUE_HOTKEYS[key]
                        self.cue_sm.trigger(cname, now_s)
                        cue_trigger_counts[cname] = cue_trigger_counts.get(cname, 0) + 1

                completed_cleanly = True
            finally:
                cap.release()
                if self._display_fn is None:
                    cv2.destroyAllWindows()
                if getattr(self, "detector", None) is not None:
                    self.detector.close()
                if self._audio is not None:
                    self._audio.close()
                csv_writer.flush()
                self.last_flush_count = csv_writer.flush_count

        duration_s = (
            (last_written_s - first_written_s)
            if (first_written_s is not None and last_written_s is not None and last_written_s > first_written_s)
            else 0.0
        )
        measured_fps = ((written_rows - 1) / duration_s) if (written_rows > 1 and duration_s > 0.0) else 0.0
        mp_ver = getattr(mp, "__version__", "unknown")
        csv_sha = _compute_sha256(self.output_file) if os.path.isfile(self.output_file) else ""

        metadata: Dict[str, object] = {
            "schema_version": BLINK_COLLECTOR_SCHEMA_VERSION,
            "subject_id": self.subject_id,
            "session_id": self.session_id,
            "session_tag": self.session_tag,
            "glasses": self.glasses,
            "lighting": self.lighting,
            "camera_index": self.camera_index,
            "mirror_frame": self.mirror_frame,
            "frame_width": frame_w,
            "frame_height": frame_h,
            "measured_fps": round(measured_fps, 3),
            "recorded_duration_s": round(duration_s, 3),
            "total_frames": frame_id,
            "written_rows": written_rows,
            "recalibration_count": recalibration_count,
            "cue_counts": dict(self.schedule.completed_counts) if self.schedule is not None else cue_trigger_counts,
            "phase_frame_counts": phase_frame_counts,
            "timing_preset": self.timing_preset,
            "guided_mode": self.guided,
            "guided_completed_all": bool(self.schedule.is_finished) if self.schedule is not None else None,
            "block_size": self.schedule.block_size if self.schedule is not None else None,
            "block_rest_s": self.schedule.block_rest_s if self.schedule is not None else None,
            "rest_s": self.schedule.rest_s if self.schedule is not None else None,
            "self_paced": self.schedule.self_paced if self.schedule is not None else None,
            "voice_enabled": self.enable_voice,
            "beep_enabled": self.enable_beep,
            "base_ear_l": round(self.hybrid_blink.baseline_left_ear, 6),
            "base_ear_r": round(self.hybrid_blink.baseline_right_ear, 6),
            "calibration_extended": bool(extended_cal_completed),
            **cal_stats,
            "python_version": platform.python_version(),
            "mediapipe_version": mp_ver,
            "csv_path": self.output_file,
            "csv_sha256": csv_sha,
            "completed_cleanly": completed_cleanly,
        }
        meta_path = meta_sidecar_path(self.output_file)
        with open(meta_path, "w", encoding="utf-8") as mf:
            json.dump(metadata, mf, indent=2)
            mf.write("\n")
        self.last_metadata = metadata

        print(f"Data successfully saved to:\n  CSV : {self.output_file}\n  Meta: {meta_path}")
        return metadata


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Blink v2 Cued Data Collector (schema-enforced, runtime-parity, guided or manual)."
    )
    parser.add_argument(
        "--subject-id",
        required=True,
        help="Unique teammate/subject identifier (e.g. ahmed, karim, omar, bassel, haitham). "
             "Refuses default 'subject_01' unless --allow-default-subject is passed.",
    )
    parser.add_argument(
        "--allow-default-subject",
        action="store_true",
        help="Allow 'subject_01' for local developer smoke checks only.",
    )
    parser.add_argument("--session-tag", default="", help="Optional session label (e.g. s1_normal, s2_glasses).")
    parser.add_argument(
        "--glasses",
        choices=GLASSES_CLI_CHOICES,
        default="none",
        help="Eyewear condition: none, clear, or thick (aliases accepted: off->none, on->clear).",
    )
    parser.add_argument("--lighting", choices=LIGHTING_CHOICES, default="normal", help="Room lighting condition.")
    parser.add_argument("--camera", type=int, default=0, help="OpenCV camera index (default: 0).")
    parser.add_argument(
        "--no-mirror",
        action="store_true",
        help="Disable horizontal cv2.flip(frame, 1) mirroring (use only if your camera/driver pre-mirrors the feed).",
    )
    parser.add_argument("--output", default=None, help="Optional explicit output CSV path.")
    parser.add_argument(
        "--guided",
        action="store_true",
        help="Run the automated randomized cue schedule (recommended for teammate recordings).",
    )
    parser.add_argument(
        "--timing-preset",
        choices=TIMING_PRESET_CHOICES,
        default=None,
        help="Cue timing preset: 'guided' (comfortable human timings) or 'default' (compact). "
             "Defaults to 'guided' when --guided is set, else 'default'.",
    )
    parser.add_argument(
        "--reps",
        type=int,
        default=None,
        help="Shortcut to set identical guided repetitions for all 7 cues (e.g. --reps 1 for a quick smoke test). "
             "Overrides --reps-wink/--reps-closure/--reps-neg/--reps-blink.",
    )
    parser.add_argument("--reps-wink", type=int, default=10, help="Guided repetitions each for left & right wink (default: 10).")
    parser.add_argument("--reps-closure", type=int, default=8, help="Guided repetitions for sustained closure (default: 8).")
    parser.add_argument("--reps-neg", type=int, default=6, help="Guided repetitions each for downward/squint/tilt (default: 6).")
    parser.add_argument("--reps-blink", type=int, default=10, help="Guided repetitions for natural fast blink (default: 10).")
    parser.add_argument("--neutral-warmup-s", type=float, default=15.0, help="Initial relaxed neutral warmup seconds (default: 15.0).")
    parser.add_argument("--block-size", type=int, default=3, help="Consecutive identical reps per mini-block (default: 3; 1 = interleaved).")
    parser.add_argument("--block-rest-s", type=float, default=3.0, help="Heads-up rest seconds before a new cue block (default: 3.0).")
    parser.add_argument("--rest-s", type=float, default=1.5, help="Neutral rest seconds between reps inside the same mini-block (default: 1.5).")
    parser.add_argument("--self-paced", action="store_true", help="Wait for Space/Enter after each verbal heads-up before starting the cue.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for guided cue order.")
    parser.add_argument("--no-voice", action="store_true", help="Disable spoken Windows TTS prompts (keep visual HUD & chimes).")
    parser.add_argument("--no-beep", action="store_true", help="Disable background chime sounds.")
    parser.add_argument("--no-audio", action="store_true", help="Disable both spoken TTS prompts and chime sounds.")
    parser.add_argument(
        "--skip-range-calibration",
        action="store_true",
        help="Skip the 5-second personal closure & taskbar downward-gaze startup range calibration steps.",
    )
    return parser


def parse_cli_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        args.subject_id = sanitize_subject_id(args.subject_id)
    except ValueError as exc:
        parser.error(str(exc))
    if args.subject_id.lower() == "subject_01" and not args.allow_default_subject:
        parser.error(
            "Refusing placeholder --subject-id 'subject_01' (breaks Leave-One-Subject-Out CV). "
            "Pass your real subject name (e.g. --subject-id karim) or --allow-default-subject for dev smoke tests."
        )
    args.glasses = GLASSES_ALIASES.get(args.glasses, args.glasses)
    if args.reps is not None:
        if args.reps < 0:
            parser.error("--reps must be >= 0.")
        args.reps_wink = args.reps
        args.reps_closure = args.reps
        args.reps_neg = args.reps
        args.reps_blink = args.reps
    for flag_name, val in (
        ("--reps-wink", args.reps_wink),
        ("--reps-closure", args.reps_closure),
        ("--reps-neg", args.reps_neg),
        ("--reps-blink", args.reps_blink),
    ):
        if val < 0:
            parser.error(f"{flag_name} must be >= 0.")
    if args.block_size < 1:
        parser.error("--block-size must be >= 1.")
    for flag_name, val in (
        ("--neutral-warmup-s", args.neutral_warmup_s),
        ("--block-rest-s", args.block_rest_s),
        ("--rest-s", args.rest_s),
    ):
        if val < 0.0:
            parser.error(f"{flag_name} must be >= 0.")
    return args


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_cli_args(argv)
    collector = DataCollector(
        output_file=args.output,
        subject_id=args.subject_id,
        session_tag=args.session_tag,
        glasses=args.glasses,
        lighting=args.lighting,
        camera_index=args.camera,
        mirror_frame=not args.no_mirror,
        guided=args.guided,
        timing_preset=args.timing_preset,
        reps_wink=args.reps_wink,
        reps_closure=args.reps_closure,
        reps_neg=args.reps_neg,
        reps_blink=args.reps_blink,
        neutral_warmup_s=args.neutral_warmup_s,
        rest_s=args.rest_s,
        block_rest_s=args.block_rest_s,
        block_size=args.block_size,
        self_paced=args.self_paced,
        seed=args.seed,
        enable_voice=not (args.no_voice or args.no_audio),
        enable_beep=not (args.no_beep or args.no_audio),
        extended_calibration=(args.guided and not args.skip_range_calibration),
    )
    collector.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
