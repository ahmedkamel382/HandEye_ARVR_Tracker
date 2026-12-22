"""Pure-Python tests for the host-side 7-class mapping policy (no palm merge)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hand7_mapping import (  # noqa: E402
    Debounce, class_from_probabilities, classify, map_to_legacy_state,
)


def test_palm_is_recognized_and_maps_to_neutral():
    p = [0.05, 0.85, 0.05, 0.0, 0.02, 0.02, 0.01]
    d = Debounce(frames=1)
    state, confidence, raw = classify(p, d)
    assert raw == 1                      # palm stays class 1, NOT merged into 0
    assert state == 0                    # legacy Neutral (no OS action)
    assert abs(confidence - 0.85) < 1e-12
    assert class_from_probabilities(p) == 1


def test_threshold_rejects_low_confidence():
    low = [0.0, 0.0, 0.7, 0.0, 0.0, 0.0, 0.0]
    assert class_from_probabilities(low, threshold=0.80) == 0
    assert class_from_probabilities(low, threshold=0.70) == 2


def test_unused_classes_are_recognized_but_map_to_neutral():
    for class_id in (0, 1, 3, 4, 5, 6):
        assert map_to_legacy_state(class_id) == 0
    assert map_to_legacy_state(2) == 2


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
    # palm recognized separately from the mapped legacy state
    state, confidence, raw = classify([0.0, 0.95, 0.0, 0.0, 0.0, 0.0, 0.0], d)
    assert (state, raw) == (0, 1)
