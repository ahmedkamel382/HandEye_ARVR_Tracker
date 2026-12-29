"""Additive tests for hand7 wire encoding helpers and default-compatibility.

These tests prove Addition A:
- encode_state/decode_state are available
- default classify() output remains legacy {0,2}
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hand7_mapping import (  # noqa: E402
    Debounce,
    classify,
    decode_state,
    encode_state,
)

THRESHOLD = 0.80
N = 5

FIST = [0.0, 0.0, 0.95, 0.0, 0.05, 0.0, 0.0]
OPEN = [0.95, 0.0, 0.0, 0.0, 0.05, 0.0, 0.0]
PALM = [0.05, 0.90, 0.02, 0.0, 0.03, 0.0, 0.0]
LOW_CONF = [0.0, 0.0, 0.45, 0.0, 0.55, 0.0, 0.0]


def run_legacy(sequence, reset_at=()):
    debounce = Debounce(N)
    states = []
    for i, probs in enumerate(sequence):
        if i in reset_at:
            debounce.reset()
        states.append(classify(probs, debounce, THRESHOLD)[0])
    return states


def test_encode_decode_round_trip():
    assert encode_state(0) == 0
    assert encode_state(1) == 101
    assert encode_state(2) == 102
    assert encode_state(6) == 106
    for cls in range(1, 7):
        assert decode_state(encode_state(cls)) == cls
    assert decode_state(0) == 0


def test_decode_rejects_legacy_and_raw_ids():
    # Fail-closed: legacy 3-class ids / raw 7-class ids must not map to gestures.
    for raw in [1, 2, 3, 4, 5, 6, 99, 107, -1, 1000]:
        assert decode_state(raw) == -1


def test_default_behavior_unchanged_legacy_output():
    # This is the key compatibility proof for Addition A.
    assert run_legacy([FIST] * 7) == [0, 0, 0, 0, 2, 2, 2]
    assert run_legacy([OPEN] * 6) == [0] * 6
    debounce = Debounce(1)
    state, _conf, raw = classify(PALM, debounce, THRESHOLD)
    assert (state, raw) == (0, 1)


def test_encoded_mode_emits_wire_states_and_rejects_legacy_confusion():
    debounce = Debounce(1)
    state, _conf, raw = classify(PALM, debounce, threshold=0.85, stay_enabled=True, stay_threshold=0.55, seven_class=True)
    assert raw == 1
    assert state == 101
    assert decode_state(state) == 1
    # Legacy/raw ids stay invalid on the wire.
    assert decode_state(1) == -1
    assert decode_state(2) == -1


def test_encoded_mode_stay_hysteresis_holds_fist():
    debounce = Debounce(1)
    # First frame establishes fist.
    s1, _c1, raw1 = classify(FIST, debounce, threshold=0.85, stay_enabled=True, stay_threshold=0.55, seven_class=True)
    assert (s1, raw1) == (102, 2)
    # Low-confidence frame: stay threshold should hold fist (0.45 >= 0.55 is false,
    # so use a dip that is below enter but above stay for the stable class).
    dip = [0.10, 0.0, 0.60, 0.0, 0.30, 0.0, 0.0]
    s2, _c2, raw2 = classify(dip, debounce, threshold=0.85, stay_enabled=True, stay_threshold=0.55, seven_class=True)
    assert (s2, raw2) == (102, 2)
