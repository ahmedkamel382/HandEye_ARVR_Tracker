"""Deterministic stand-in for combined_hands.py used by the ABI smoke test.

No MediaPipe, no camera. It reports the configured hand choices and a fixed
pointer/feature payload so the C ABI can be verified end to end.
"""
from dataclasses import dataclass


@dataclass
class CombinedResult:
    valid: bool
    features: tuple
    gesture_hand: int
    pointer_valid: bool
    x: float
    y: float
    camera_x: float
    camera_y: float
    tracking_hand: int
    landmark_index: int = 8


class CombinedHands:
    def __init__(self, model_path=None, tracking_region=(0.0, 0.0, 1.0, 1.0),
                 smoothing_alpha=0.35, min_hand_detection_confidence=0.2,
                 min_hand_presence_confidence=0.2, min_tracking_confidence=0.5,
                 gesture_hand=0, tracking_hand=0):
        self.gesture_hand = int(gesture_hand)
        self.tracking_hand = int(tracking_hand)
        self.closed = False

    def process_frame(self, frame):
        import numpy as np
        flat = np.asarray(frame).ravel()
        lost = bool(flat.size > 0 and flat[0] == 0)
        return CombinedResult(
            valid=not lost,
            features=tuple([0.1 * (i + 1) for i in range(24)]),
            gesture_hand=self.gesture_hand,
            pointer_valid=not lost,
            x=0.25 if not lost else -1.0,
            y=0.75 if not lost else -1.0,
            camera_x=0.3 if not lost else -1.0,
            camera_y=0.7 if not lost else -1.0,
            tracking_hand=self.tracking_hand,
        )

    def track(self, frame):
        return self.process_frame(frame)

    def close(self):
        self.closed = True
