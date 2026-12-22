"""Pure-Python tests for the host-side 7-class mapping policy."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hand7_mapping import (  # noqa: E402
    Debounce, class_from_probabilities, classify, map_to_legacy_state, merge_palm,
)


def test_palm_is_merged_into_no_gesture():
    merged = merge_palm([0.1, 0.7, 0.1, 0.0, 0.05, 0.03, 0.02])
    assert abs(merged[0] - 0.8) < 1e-12
    assert merged[1] == 0.0
    assert sum(merged) > 0.999999


def test_threshold_rejects_low_confidence():
    low = [0.0, 0.0, 0.7, 0.0, 0.0, 0.0, 0.0]
    assert class_from_probabilities(low, threshold=0.80) == 0
    assert class_from_probabilities(low, threshold=0.70) == 2


def test_unused_classes_are_recognised_but_not_mapped_to_actions():
    for class_id in (3, 4, 5, 6):
        assert map_to_legacy_state(class_id) == 0
    assert map_to_legacy_state(2) == 2
    assert map_to_legacy_state(1) == 0


def test_debounce_requires_consecutive_frames():
    d = Debounce(frames=3)
    assert d.update(2) == 0
    assert d.update(2) == 0
    assert d.update(2) == 2
    assert d.update(0) == 2
    assert d.update(0) == 2
    assert d.update(0) == 0


def test_classify_returns_legacy_state_confidence_and_raw_class():
    d = Debounce(frames=1)
    state, confidence, raw = classify([0.1, 0.0, 0.9, 0.0, 0.0, 0.0, 0.0], d)
    assert (state, raw) == (2, 2)
    assert abs(confidence - 0.9) < 1e-12
