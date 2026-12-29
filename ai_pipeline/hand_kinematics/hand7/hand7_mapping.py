"""Pure-Python host-side mapping for the 7-class hand gesture model.

No external dependencies. The DLL returns only raw 7-class probabilities; this
module holds the policy that turns them into the legacy gesture states used by
the engine:

    class 0 = no_gesture, 1 = palm, 2 = fist, 3 = dislike,
    4 = like, 5 = peace, 6 = one

All 7 classes stay recognized. No class is merged or dropped. The rejection
threshold and debounce run on the host; only class 2 (fist) maps to the legacy
Fist OS state (2). Every other class, including palm (1), maps to legacy
Neutral (0), because the old Pinch click/drag behavior does not exist in the
7-class path (it remains in the old 3-class path behind the switch).
"""
from __future__ import annotations

from typing import List, Optional, Tuple

CLASS_NAMES = {0: "no_gesture", 1: "palm", 2: "fist", 3: "dislike",
               4: "like", 5: "peace", 6: "one"}

DEFAULT_THRESHOLD = 0.80       # from the C10 live analysis; configurable by the host
DEFAULT_DEBOUNCE = 5           # consecutive frames required for a state change
DEFAULT_STAY_THRESHOLD = 0.55  # single-user derived from C10 guided replay
DEFAULT_ENTER_THRESHOLD = 0.85 # single-user derived: C10 replay plateau 0.70-0.94 (design.md §28)

NO_GESTURE = 0                 # legacy HandGesture::Neutral
FIST = 2                       # legacy HandGesture::Fist (the only OS trigger)
STATE_BASE = 100               # seven-class wire encoding: 0 or 100 + class (1..6)
CLASS_COUNT = 7


def encode_state(binary_class: int) -> int:
    """Binary class 0..6 -> wire state 0 or 100..106 (matches C++ hand7_wire::encode)."""
    return 0 if binary_class <= 0 or binary_class >= CLASS_COUNT else STATE_BASE + binary_class


def decode_state(wire_state: int) -> int:
    """Wire state -> binary class 0..6, or -1 for legacy/raw ids (matches hand7_wire::decode)."""
    if wire_state == 0:
        return 0
    if STATE_BASE <= wire_state < STATE_BASE + CLASS_COUNT:
        return wire_state - STATE_BASE
    return -1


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


def class_from_probabilities(probabilities: List[float],
                             threshold: float = DEFAULT_THRESHOLD) -> int:
    """Return the raw recognized class id 0..6 (0 when rejected below threshold)."""
    if len(probabilities) != 7:
        raise ValueError("expected 7 probabilities")
    probs = [float(v) for v in probabilities]
    best = max(range(7), key=lambda i: probs[i])   # first maximum, like numpy.argmax
    return 0 if probs[best] < threshold else best


def map_to_legacy_state(class_id: int) -> int:
    """Map a recognized 7-class id to the legacy {Neutral=0, Pinch=1, Fist=2} state.

    Only fist (2) maps to an OS trigger; all other classes — including palm (1) —
    map to Neutral. No class is merged into no_gesture.
    """
    return FIST if class_id == 2 else NO_GESTURE


def classify(probabilities: List[float],
             debounce: Optional[Debounce] = None,
             threshold: float = DEFAULT_THRESHOLD,
             *,
             stay_enabled: bool = False,
             stay_threshold: float = DEFAULT_STAY_THRESHOLD,
             seven_class: bool = False) -> Tuple[int, float, int]:
    """Return (state, confidence, recognized_class_id).

    Default arguments reproduce the original legacy {0,2} behaviour. With
    ``stay_enabled`` and a currently stable class, ``p[stable] >= stay_threshold``
    holds that class (amendment 1(a)); with ``seven_class`` the debounced state is
    the encoded wire state (0 or 100 + class), distinct from legacy ids 0..2.
    Mirrors core::Hand7Policy exactly.
    """
    if len(probabilities) != 7:
        raise ValueError("expected 7 probabilities")
    probs = [float(v) for v in probabilities]
    best = max(range(7), key=lambda i: probs[i])
    confidence = probs[best]
    stable = debounce.stable if debounce is not None else NO_GESTURE
    if seven_class:
        # Debounced state is wire-encoded (100 + class); decode before indexing.
        stable = decode_state(stable)
        if stable < 0:
            stable = 0
    if stay_enabled and stable > 0 and probs[stable] >= stay_threshold:
        raw = stable
    else:
        raw = best if confidence >= threshold else 0
    state = encode_state(raw) if seven_class else map_to_legacy_state(raw)
    if debounce is not None:
        state = debounce.update(state)
    return state, confidence, raw
