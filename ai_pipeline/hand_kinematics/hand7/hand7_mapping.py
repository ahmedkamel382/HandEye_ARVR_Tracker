"""Pure-Python host-side mapping for the 7-class hand gesture model.

No external dependencies. The DLL returns only probabilities; this module holds
the policy that turns them into the legacy gesture states used by the engine:

    class 0 = no_gesture, 1 = palm, 2 = fist, 3 = dislike,
    4 = like, 5 = peace, 6 = one

Class 1 (palm) is intentionally merged into no_gesture before the threshold.
Classes 3-6 are recognised but intentionally not mapped to any action yet.
Only class 2 (fist) is mapped to the legacy Fist state (state 2).
"""
from __future__ import annotations

from typing import List, Optional, Tuple

CLASS_NAMES = {0: "no_gesture", 1: "palm", 2: "fist", 3: "dislike",
               4: "like", 5: "peace", 6: "one"}

DEFAULT_THRESHOLD = 0.80       # from the C10 live analysis; configurable by the host
DEFAULT_DEBOUNCE = 5           # consecutive frames required for a state change

NO_GESTURE = 0                 # legacy HandGesture::Neutral
FIST = 2                       # legacy HandGesture::Fist (the only OS trigger)


class Debounce:
    """Small consecutive-frame filter; no dependency on numpy or the DLL."""

    def __init__(self, frames: int = DEFAULT_DEBOUNCE) -> None:
        self.frames = max(1, int(frames))
        self.pending: Optional[int] = None
        self.count = 0
        self.stable = NO_GESTURE

    def update(self, state: int) -> int:
        if state == self.pending:
            self.count += 1
        else:
            self.pending = state
            self.count = 1
        if self.count >= self.frames:
            self.stable = state
        return self.stable

    def reset(self) -> None:
        self.pending = None
        self.count = 0
        self.stable = NO_GESTURE


def merge_palm(probabilities: List[float]) -> List[float]:
    """Fold class 1 (palm) into class 0. Returns a new list of 7 floats."""
    if len(probabilities) != 7:
        raise ValueError("expected 7 probabilities")
    merged = [float(v) for v in probabilities]
    merged[0] = merged[0] + merged[1]
    merged[1] = 0.0
    return merged


def class_from_probabilities(probabilities: List[float],
                             threshold: float = DEFAULT_THRESHOLD) -> int:
    """Return 0 when rejected/no_gesture/palm/unused, else the class id 2..6."""
    merged = merge_palm(probabilities)
    best = max(range(7), key=lambda i: merged[i])   # first maximum, like numpy.argmax
    if merged[best] < threshold or best in (0, 1):
        return 0
    return best


def map_to_legacy_state(class_id: int) -> int:
    """Map a 7-class id to the legacy {Neutral=0, Pinch=1, Fist=2} state space."""
    return FIST if class_id == 2 else NO_GESTURE


def classify(probabilities: List[float],
             debounce: Optional[Debounce] = None,
             threshold: float = DEFAULT_THRESHOLD) -> Tuple[int, float, int]:
    """Return (legacy_state, confidence, raw_class_id)."""
    merged = merge_palm(probabilities)
    raw = class_from_probabilities(probabilities, threshold)
    state = map_to_legacy_state(raw)
    if debounce is not None:
        state = debounce.update(state)
    confidence = max(merged) if merged else 0.0
    return state, confidence, raw
