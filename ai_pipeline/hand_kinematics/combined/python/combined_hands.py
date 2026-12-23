"""Combined hand routing: ONE MediaPipe detector (num_hands=2) feeds both roles.

The user chooses which hand drives gesture recognition and which drives the
index-finger pointer, by MediaPipe handedness (Left/Right) in the mirrored
(selfie) view. The old IndexFingerTracker behaviour is kept via ``track()``
using the first detected hand for both roles.

No gesture model is loaded here: the native wrapper calls the S5 forest that is
compiled into hand_gesture_index_combined.dll with the 24 features returned by
``process_frame()``.
"""
from __future__ import annotations

import math
import os
import sys
import time
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks_python

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_HAND_DIR = os.path.dirname(os.path.dirname(_SCRIPT_DIR))  # ai_pipeline/hand_kinematics
for _p in (_REPO_HAND_DIR, _SCRIPT_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from hand_features import INDEX_TIP, extract_features  # noqa: E402

HAND_NONE = 0
HAND_LEFT = 1
HAND_RIGHT = 2
AUTO = 0

STATUS_TRACKED = "TRACKED"
STATUS_LOST = "LOST"


@dataclass
class CombinedResult:
    """One frame. All coordinates are normalized to [0, 1] in the mirrored view."""

    valid: bool                       # gesture hand produced 24 finite features
    features: Tuple[float, ...]       # 24 values in hand_features.FEATURE_NAMES order
    gesture_hand: int                 # 0 none, 1 left, 2 right
    pointer_valid: bool
    x: Optional[float]
    y: Optional[float]
    camera_x: Optional[float]
    camera_y: Optional[float]
    tracking_hand: int                # 0 none, 1 left, 2 right
    landmark_index: int = INDEX_TIP
    status: str = STATUS_LOST


def _clamp01(value: float) -> float:
    return float(min(1.0, max(0.0, value)))


def _validate_region(region: Sequence[float]) -> Tuple[float, float, float, float]:
    if len(region) != 4:
        raise ValueError("tracking_region must contain (left, top, right, bottom)")
    left, top, right, bottom = (float(value) for value in region)
    if not all(math.isfinite(value) for value in (left, top, right, bottom)):
        raise ValueError("tracking_region values must be finite")
    if not (0.0 <= left < right <= 1.0 and 0.0 <= top < bottom <= 1.0):
        raise ValueError("tracking_region must satisfy 0 <= left < right <= 1 and 0 <= top < bottom <= 1")
    return left, top, right, bottom


def map_pointer(x: float, y: float, region: Sequence[float]) -> Tuple[float, float]:
    left, top, right, bottom = _validate_region(region)
    x, y = _clamp01(float(x)), _clamp01(float(y))
    return (_clamp01((x - left) / (right - left)),
            _clamp01((y - top) / (bottom - top)))


class CombinedHands:
    def __init__(
        self,
        model_path: Optional[str] = None,
        tracking_region: Sequence[float] = (0.0, 0.0, 1.0, 1.0),
        smoothing_alpha: float = 0.35,
        min_hand_detection_confidence: float = 0.3,
        min_hand_presence_confidence: float = 0.3,
        min_tracking_confidence: float = 0.3,
        gesture_hand: int = AUTO,
        tracking_hand: int = AUTO,
    ):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        project_root = os.environ.get("AI_PIPELINE_ROOT", os.path.abspath(os.path.join(script_dir, "..")))
        assets_dir = os.path.abspath(os.path.join(project_root, "..", "assets"))
        if model_path is None:
            model_path = os.path.join(assets_dir, "hand_landmarker.task")
        self.model_path = os.path.abspath(model_path)
        if not os.path.exists(self.model_path):
            raise FileNotFoundError(f"[CRITICAL ERROR] Hand model missing at:\n{self.model_path}")

        self.tracking_region = _validate_region(tracking_region)
        smoothing_alpha = float(smoothing_alpha)
        if not 0.0 < smoothing_alpha <= 1.0:
            raise ValueError("smoothing_alpha must satisfy 0 < alpha <= 1")
        self.smoothing_alpha = smoothing_alpha
        self.gesture_hand = int(gesture_hand)
        self.tracking_hand = int(tracking_hand)
        for value, name in ((self.gesture_hand, "gesture_hand"), (self.tracking_hand, "tracking_hand")):
            if value not in (AUTO, HAND_LEFT, HAND_RIGHT):
                raise ValueError(f"{name} must be 0 (auto), 1 (left), or 2 (right)")
        options = mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp_tasks_python.BaseOptions(model_asset_path=self.model_path),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=float(min_hand_detection_confidence),
            min_hand_presence_confidence=float(min_hand_presence_confidence),
            min_tracking_confidence=float(min_tracking_confidence),
        )
        self._detector = mp.tasks.vision.HandLandmarker.create_from_options(options)
        self._start_time = time.perf_counter()
        self._last_timestamp_ms = -1
        self._smoothed: Optional[Tuple[float, float]] = None

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _hand_label(result, index: int) -> int:
        try:
            handedness = result.handedness
            category = handedness[index][0]
            name = str(category.category_name).strip().lower()
            if name.startswith("left"):
                return HAND_LEFT
            if name.startswith("right"):
                return HAND_RIGHT
        except (AttributeError, IndexError, TypeError, ValueError):
            pass
        return HAND_NONE

    @staticmethod
    def _hand_count(result) -> int:
        try:
            return len(result.hand_landmarks or [])
        except (AttributeError, TypeError):
            return 0

    def _pick(self, result, mode: int, exclude: Optional[int] = None) -> Optional[int]:
        count = self._hand_count(result)
        if count == 0:
            return None
        if mode == AUTO:
            for i in range(count):
                if i != exclude:
                    return i
            return None
        target = HAND_LEFT if mode == HAND_LEFT else HAND_RIGHT
        for i in range(count):
            if i != exclude and self._hand_label(result, i) == target:
                return i
        return None

    @staticmethod
    def _gesture_features(result, index: int) -> Optional[Tuple[float, ...]]:
        try:
            world = result.hand_world_landmarks[index]
            if len(world) != 21:
                return None
            points = np.array([[p.x, p.y, p.z] for p in world], dtype=np.float64)
            if not np.isfinite(points).all():
                return None
            features = extract_features(points)
            if features.shape != (24,) or not np.isfinite(features).all():
                return None
            return tuple(float(v) for v in features)
        except (AttributeError, IndexError, TypeError, ValueError):
            return None

    def _pointer(self, result, index: Optional[int]):
        if index is None:
            self._smoothed = None
            return False, None, None, None, None
        try:
            hand = result.hand_landmarks[index]
            point = hand[INDEX_TIP]
            camera_x, camera_y = _clamp01(float(point.x)), _clamp01(float(point.y))
        except (AttributeError, IndexError, TypeError, ValueError):
            self._smoothed = None
            return False, None, None, None, None
        px, py = map_pointer(camera_x, camera_y, self.tracking_region)
        if self._smoothed is None or self.smoothing_alpha >= 1.0:
            self._smoothed = (px, py)
        else:
            old_x, old_y = self._smoothed
            alpha = self.smoothing_alpha
            self._smoothed = (alpha * px + (1.0 - alpha) * old_x,
                              alpha * py + (1.0 - alpha) * old_y)
        x, y = self._smoothed
        return True, x, y, camera_x, camera_y

    def _detect(self, bgr_frame: np.ndarray):
        if self._detector is None:
            raise RuntimeError("CombinedHands is closed")
        if (not isinstance(bgr_frame, np.ndarray) or bgr_frame.ndim != 3
                or bgr_frame.shape[2] != 3):
            return None
        # Same internal mirror as index_tracker.py; pass the RAW, unmirrored frame.
        frame = cv2.flip(bgr_frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        timestamp_ms = int((time.perf_counter() - self._start_time) * 1000.0)
        if timestamp_ms <= self._last_timestamp_ms:
            timestamp_ms = self._last_timestamp_ms + 1
        self._last_timestamp_ms = timestamp_ms
        return self._detector.detect_for_video(image, timestamp_ms)

    # ------------------------------------------------------------------ API
    def process_frame(self, bgr_frame: np.ndarray) -> CombinedResult:
        result = self._detect(bgr_frame)
        if result is None:
            return CombinedResult(False, (0.0,) * 24, HAND_NONE, False,
                                  -1.0, -1.0, -1.0, -1.0, HAND_NONE)
        gesture_idx = self._pick(result, self.gesture_hand)
        tracking_idx = self._pick(result, self.tracking_hand, exclude=gesture_idx)

        features = None
        gesture_used = HAND_NONE
        if gesture_idx is not None:
            features = self._gesture_features(result, gesture_idx)
            if features is not None:
                gesture_used = self._hand_label(result, gesture_idx) or HAND_LEFT

        pvalid, x, y, camera_x, camera_y = self._pointer(result, tracking_idx)
        tracking_used = HAND_NONE
        if pvalid and tracking_idx is not None:
            tracking_used = self._hand_label(result, tracking_idx) or HAND_RIGHT

        return CombinedResult(
            valid=features is not None,
            features=features if features is not None else (0.0,) * 24,
            gesture_hand=gesture_used,
            pointer_valid=pvalid,
            x=x if pvalid else -1.0,
            y=y if pvalid else -1.0,
            camera_x=camera_x if pvalid else -1.0,
            camera_y=camera_y if pvalid else -1.0,
            tracking_hand=tracking_used,
            status=STATUS_TRACKED if pvalid else STATUS_LOST,
        )

    def track(self, bgr_frame: np.ndarray) -> CombinedResult:
        """Old IndexFingerTracker-compatible view: first detected hand, pointer only."""
        saved_gesture, saved_tracking = self.gesture_hand, self.tracking_hand
        self.gesture_hand = self.tracking_hand = AUTO
        try:
            combined = self.process_frame(bgr_frame)
        finally:
            self.gesture_hand, self.tracking_hand = saved_gesture, saved_tracking
        return combined

    def get_status(self) -> Tuple[str, bool]:
        return (STATUS_TRACKED if self._smoothed is not None else STATUS_LOST,
                self._smoothed is not None)

    def close(self) -> None:
        detector = getattr(self, "_detector", None)
        if detector is not None:
            self._detector = None
            detector.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
