"""Cross-language policy chain tests for the 7-class hand model (no DLL needed).

The SAME case table is asserted by the C++ check in
core_engine/tests/unit/test_all.cpp (hand7_policy), so the C++ chain and this
Python chain must produce exactly the same state sequence.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hand7_mapping import Debounce, classify, decode_state, encode_state  # noqa: E402

THRESHOLD = 0.80
N = 5

FIST = [0.0, 0.0, 0.95, 0.0, 0.05, 0.0, 0.0]
OPEN = [0.95, 0.0, 0.0, 0.0, 0.05, 0.0, 0.0]
PALM = [0.05, 0.90, 0.02, 0.0, 0.03, 0.0, 0.0]
FOREIGN = [0.0, 0.0, 0.0, 0.2, 0.0, 0.8, 0.0]     # peace
LOW_CONF = [0.0, 0.0, 0.45, 0.0, 0.55, 0.0, 0.0]  # argmax like, below threshold


def run(sequence, reset_at=()):
    debounce = Debounce(N)
    states = []
    for i, probs in enumerate(sequence):
        if i in reset_at:
            debounce.reset()
        states.append(classify(probs, debounce, THRESHOLD)[0])
    return states


def test_fist_run_needs_five_frames():
    assert run([FIST] * 7) == [0, 0, 0, 0, 2, 2, 2]


def test_relaxed_hand_stays_neutral():
    assert run([OPEN] * 6) == [0] * 6


def test_palm_is_recognized_but_neutral():
    debounce = Debounce(1)
    state, _conf, raw = classify(PALM, debounce, THRESHOLD)
    assert raw == 1 and state == 0


def test_foreign_gesture_does_not_trigger_fist():
    assert 2 not in run([FOREIGN] * 8)


def test_low_confidence_blip_does_not_drop_stable_fist():
    # stable fist, then one low-confidence frame: the debounce must keep state 2
    seq = [FIST] * 5 + [LOW_CONF] + [FIST] * 2
    assert run(seq)[5] == 2


def test_reset_after_loss_clears_fist():
    # Ahmed's case at the policy level: fist, loss reset, then open hand -> all 0
    seq = [FIST] * 10 + [OPEN] * 6
    states = run(seq, reset_at={10})
    assert states[10:] == [0] * 6


def test_short_dropout_keeps_stable_fist():
    # Documented choice: a short dropout (< grace) is not a reset; only a
    # genuine LOST (hand_tracker STATUS_LOST) calls Debounce.reset().
    seq = [FIST] * 5 + [OPEN] * 2 + [FIST] * 3
    states = run(seq)
    assert states[5:7] == [2, 2]


def test_no_hand_sentinel_is_not_a_gesture():
    from hand7_mapping import map_to_legacy_state
    assert map_to_legacy_state(-1) == 0


def test_stay_threshold_and_seven_class_match_cpp_table():
    # Same case table as core_engine/tests/unit/test_all.cpp
    # (t_hand7_policy_stay_and_seven_class).
    fist = [0.0, 0.0, 0.96, 0.02, 0.02, 0.0, 0.0]
    dip = [0.0, 0.0, 0.58, 0.30, 0.12, 0.0, 0.0]
    palm = [0.0, 0.94, 0.02, 0.0, 0.04, 0.0, 0.0]
    db = Debounce(5)
    states = [classify(fist, db, 0.75, stay_enabled=True,
                       stay_threshold=0.55, seven_class=True)[0] for _ in range(5)]
    assert states == [0, 0, 0, 0, 102]
    st, _conf, raw = classify(dip, db, 0.75, stay_enabled=True,
                              stay_threshold=0.55, seven_class=True)
    assert st == 102 and raw == 2
    db.reset()
    states = [classify(palm, db, 0.75, stay_enabled=True,
                       stay_threshold=0.55, seven_class=True)[0] for _ in range(5)]
    assert states[-1] == 101
    assert encode_state(0) == 0 and encode_state(1) == 101 and encode_state(6) == 106
    assert decode_state(0) == 0 and decode_state(102) == 2
    assert decode_state(1) == -1 and decode_state(2) == -1 and decode_state(6) == -1
