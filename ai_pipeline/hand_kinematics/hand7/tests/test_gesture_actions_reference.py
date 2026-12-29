from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gesture_actions_reference import Config, Hand7ActionReference  # noqa: E402


def kinds(actions):
    return [(a.kind, a.button, a.delta) for a in actions]


def test_fist_hold_drag_and_release():
    sm = Hand7ActionReference(Config())
    sm.on_hand_acquired(0.0)
    # Debounced fist appears at t=0 and is held.
    assert kinds(sm.update(0.00, 2)) == []
    assert kinds(sm.update(0.10, 2)) == [("down", "left", 0)]  # onset
    assert kinds(sm.update(0.20, 2)) == []                      # still holding
    # Release: no_gesture for 0.20s
    assert kinds(sm.update(0.30, 0)) == []
    assert kinds(sm.update(0.50, 0)) == [("up", "left", 0)]


def test_palm_left_click_one_shot_with_refractory_and_release():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_refractory_s=1.0))
    sm.on_hand_acquired(0.0)
    assert kinds(sm.update(0.00, 1)) == []
    assert kinds(sm.update(0.29, 1)) == []
    assert kinds(sm.update(0.30, 1)) == [("click_left", "left", 0)]
    # Holding palm must not repeat.
    assert kinds(sm.update(0.60, 1)) == []
    assert kinds(sm.update(1.20, 1)) == []
    # Must leave palm class before it can fire again.
    assert kinds(sm.update(1.30, 0)) == []
    assert kinds(sm.update(1.40, 1)) == []
    # Refractory still blocks (last fire at 0.30, now 1.40 => 1.1s ok) but onset needed.
    assert kinds(sm.update(1.70, 1)) == [("click_left", "left", 0)]


def test_palm_lockout_after_fist_release_and_no_click_while_dragging():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_post_fist_lockout_s=1.0))
    sm.on_hand_acquired(0.0)
    # Start drag.
    sm.update(0.0, 2)
    sm.update(0.1, 2)
    # Open palm while fist is held should NOT click; but release happens after fist release debounce.
    assert kinds(sm.update(0.2, 1)) == []   # fist still held (release timer starts)
    assert kinds(sm.update(0.4, 1)) == [("up", "left", 0)]  # fist released after 0.2s
    # Now palm is showing but lockout applies (last fist release at 0.4).
    assert kinds(sm.update(0.7, 1)) == []
    assert kinds(sm.update(1.3, 1)) == []   # still within 1.0s lockout from 0.4? 0.9s elapsed
    # After lockout and onset from palm candidate, click may happen.
    assert kinds(sm.update(1.5, 1)) == [("click_left", "left", 0)]


def test_no_palm_click_when_paused_inhibited_or_just_acquired():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_reacquire_guard_s=0.40))
    sm.on_hand_acquired(0.0)
    # Reacquire guard blocks (hand just acquired).
    assert kinds(sm.update(0.00, 1)) == []
    assert kinds(sm.update(0.30, 1)) == []
    # Leave palm, reacquire guard passes, then new palm episode can click after onset.
    assert kinds(sm.update(0.35, 0)) == []
    assert kinds(sm.update(0.50, 1)) == []
    assert kinds(sm.update(0.80, 1)) == [("click_left", "left", 0)]

    sm2 = Hand7ActionReference(Config(palm_onset_s=0.30))
    sm2.on_hand_acquired(0.0)
    sm2.set_paused(True)
    assert kinds(sm2.update(1.0, 1)) == []
    sm2.set_paused(False)
    sm2.set_inhibited(True)
    assert kinds(sm2.update(2.0, 1)) == []


def test_hand_loss_releases_drag_and_prevents_actions():
    sm = Hand7ActionReference(Config())
    sm.on_hand_acquired(0.0)
    sm.update(0.0, 2)
    sm.update(0.1, 2)  # down
    assert kinds(sm.on_hand_lost(0.2)) == [("up", "left", 0)]
    # No actions while lost.
    assert kinds(sm.update(0.5, 2)) == []
