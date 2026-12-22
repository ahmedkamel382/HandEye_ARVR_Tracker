"""Pure-Python unit tests for handedness routing and pointer parity (no camera).

Skips cleanly when mediapipe/cv2/numpy are not installed.
"""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HAND_DIR = ROOT.parent
PY = ROOT / "python"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@dataclass
class Cat:
    category_name: str


@dataclass
class Point:
    x: float
    y: float
    z: float = 0.0


@dataclass
class FakeResult:
    handedness: list
    hand_landmarks: list
    hand_world_landmarks: list


def make_hand(label):
    return FakeResult([[Cat(label)]], [[Point(0.1, 0.2)] * 21],
                      [[Point(0.01 * i, 0.02 * i, 0.0) for i in range(21)]])


def make_two(left_first=True):
    a, b = make_hand("Left"), make_hand("Right")
    return FakeResult(
        [[Cat("Left" if left_first else "Right")], [Cat("Right" if left_first else "Left")]],
        a.hand_landmarks + b.hand_landmarks,
        a.hand_world_landmarks + b.hand_world_landmarks)


def bare(C):
    obj = C.CombinedHands.__new__(C.CombinedHands)
    obj._smoothed = None
    obj.smoothing_alpha = 0.35
    obj.tracking_region = (0.0, 0.0, 1.0, 1.0)
    return obj


def main() -> int:
    try:
        import cv2  # noqa: F401
        import mediapipe  # noqa: F401
        import numpy as np
    except ImportError:
        print("SKIP: combined_hands requires cv2/mediapipe/numpy")
        return 0

    for p in (str(HAND_DIR), str(PY)):
        if p not in sys.path:
            sys.path.insert(0, p)
    C = load("combined_hands", PY / "combined_hands.py")
    I = load("index_tracker", HAND_DIR / "index_tracker.py")

    obj = bare(C)
    two = make_two(True)
    swapped = make_two(False)
    assert obj._pick(two, C.AUTO) == 0
    assert obj._pick(two, C.HAND_LEFT) == 0
    assert obj._pick(two, C.HAND_RIGHT) == 1
    assert obj._pick(two, C.AUTO, exclude=0) == 1
    assert obj._pick(swapped, C.HAND_LEFT) == 1
    assert obj._pick(swapped, C.HAND_RIGHT) == 0
    assert obj._pick(swapped, C.HAND_LEFT, exclude=1) is None
    print("PASS handedness routing (including swapped order and exclusion)")

    features = obj._gesture_features(two, 0)
    assert features is not None and len(features) == 24 and all(np.isfinite(features))
    print("PASS 24-feature extraction from chosen world landmarks")

    region = (0.1, 0.2, 0.9, 0.8)
    rng = np.random.RandomState(7)
    worst = 0.0
    for _ in range(1000):
        x, y = rng.rand(2)
        a = C.map_pointer(x, y, region)
        b = I.map_pointer(x, y, region)
        worst = max(worst, abs(a[0] - b[0]), abs(a[1] - b[1]))
    assert worst < 1e-15, worst
    print("PASS pointer mapping parity vs index_tracker.py")

    valid, x, y, cx, cy = obj._pointer(two, None)
    assert not valid and x is None and y is None and cx is None and cy is None
    print("PASS lost-pointer contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
