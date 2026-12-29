from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gesture_actions_reference import Config, Hand7ActionReference  # noqa: E402

# Encoded wire states (0/101..106) are the fail-closed contract.
NO = 0
PALM = 101
FIST = 102
DISLIKE = 103
LIKE = 104
PEACE = 105
ONE = 106


def kinds(actions):
    return [(a.kind, a.button, a.delta) for a in actions]


def test_fist_hold_drag_and_release():
    sm = Hand7ActionReference(Config())
    sm.on_hand_acquired(0.0)
    # Debounced fist appears at t=0 and is held.
    assert kinds(sm.update(0.00, FIST)) == []
    assert kinds(sm.update(0.10, FIST)) == [("down", "left", 0)]  # onset
    assert kinds(sm.update(0.20, FIST)) == []                      # still holding
    # Release: no_gesture for 0.20s
    assert kinds(sm.update(0.30, NO)) == []
    assert kinds(sm.update(0.50, NO)) == [("up", "left", 0)]


def test_palm_left_click_one_shot_with_refractory_and_release():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_refractory_s=1.0, palm_reacquire_guard_s=0.0))
    sm.on_hand_acquired(0.0)
    assert kinds(sm.update(0.00, PALM)) == []
    assert kinds(sm.update(0.29, PALM)) == []
    assert kinds(sm.update(0.30, PALM)) == [("click_left", "left", 0)]
    # Holding palm must not repeat.
    assert kinds(sm.update(0.60, PALM)) == []
    assert kinds(sm.update(1.20, PALM)) == []
    # Must leave palm class before it can fire again.
    assert kinds(sm.update(1.30, NO)) == []
    assert kinds(sm.update(1.40, PALM)) == []
    # Refractory still blocks (last fire at 0.30, now 1.40 => 1.1s ok) but onset needed.
    assert kinds(sm.update(1.70, PALM)) == [("click_left", "left", 0)]


def test_palm_lockout_after_fist_release_and_no_click_while_dragging():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_post_fist_lockout_s=1.0))
    sm.on_hand_acquired(0.0)
    # Start drag.
    sm.update(0.0, FIST)
    sm.update(0.1, FIST)
    # Open palm while fist is held should NOT click; but release happens after fist release debounce.
    assert kinds(sm.update(0.2, PALM)) == []   # fist still held (release timer starts)
    assert kinds(sm.update(0.4, PALM)) == [("up", "left", 0)]  # fist released after 0.2s
    # Now palm is showing but lockout applies (last fist release at 0.4).
    assert kinds(sm.update(0.7, PALM)) == []
    assert kinds(sm.update(1.3, PALM)) == []   # still within 1.0s lockout from 0.4? 0.9s elapsed
    # After lockout and onset from palm candidate, click may happen (fresh onset required).
    assert kinds(sm.update(1.5, PALM)) == []
    assert kinds(sm.update(1.8, PALM)) == [("click_left", "left", 0)]


def test_no_palm_click_when_paused_inhibited_or_just_acquired():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_reacquire_guard_s=0.40))
    sm.on_hand_acquired(0.0)
    # Reacquire guard blocks (hand just acquired).
    assert kinds(sm.update(0.00, PALM)) == []
    assert kinds(sm.update(0.30, PALM)) == []
    # Leave palm, reacquire guard passes, then new palm episode can click after onset.
    assert kinds(sm.update(0.35, NO)) == []
    assert kinds(sm.update(0.50, PALM)) == []
    assert kinds(sm.update(0.80, PALM)) == [("click_left", "left", 0)]

    sm2 = Hand7ActionReference(Config(palm_onset_s=0.30))
    sm2.on_hand_acquired(0.0)
    sm2.set_paused(True)
    assert kinds(sm2.update(1.0, PALM)) == []
    sm2.set_paused(False)
    sm2.set_inhibited(True)
    assert kinds(sm2.update(2.0, PALM)) == []


def test_hand_loss_releases_drag_and_prevents_actions():
    sm = Hand7ActionReference(Config())
    sm.on_hand_acquired(0.0)
    sm.update(0.0, FIST)
    sm.update(0.1, FIST)  # down
    assert kinds(sm.on_hand_lost(0.2)) == [("up", "left", 0)]
    # No actions while lost.
    assert kinds(sm.update(0.5, FIST)) == []


def test_paused_inhibited_do_not_advance_onset_timers():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30))
    sm.on_hand_acquired(0.0)
    sm.set_paused(True)
    assert kinds(sm.update(0.5, PALM)) == []
    assert kinds(sm.update(0.9, PALM)) == []
    sm.set_paused(False)
    # First frame after resume must not fire immediately; onset restarts.
    assert kinds(sm.update(0.95, PALM)) == []
    assert kinds(sm.update(1.25, PALM)) == [("click_left", "left", 0)]


def test_fist_watchdog_does_not_repress_until_released():
    sm = Hand7ActionReference(Config(fist_onset_s=0.10, fist_max_hold_s=1.0))
    sm.on_hand_acquired(0.0)
    assert kinds(sm.update(0.00, FIST)) == []
    assert kinds(sm.update(0.10, FIST)) == [("down", "left", 0)]
    # Max hold reached.
    assert kinds(sm.update(1.10, FIST)) == [("up", "left", 0)]
    # Still holding fist must NOT immediately re-press.
    assert kinds(sm.update(1.20, FIST)) == []
    assert kinds(sm.update(1.50, FIST)) == []
    # Must release (leave fist) before a new drag can start.
    assert kinds(sm.update(1.60, NO)) == []
    assert kinds(sm.update(1.70, FIST)) == []
    assert kinds(sm.update(1.80, FIST)) == [("down", "left", 0)]


def test_reacquire_guard_blocks_palm_candidate_accumulation():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_reacquire_guard_s=0.40))
    sm.on_hand_acquired(0.0)
    # Palm visible immediately after acquire: guard must block and not accumulate onset.
    assert kinds(sm.update(0.0, PALM)) == []
    assert kinds(sm.update(0.30, PALM)) == []
    assert kinds(sm.update(0.39, PALM)) == []
    # Guard just expired; need fresh onset.
    assert kinds(sm.update(0.40, PALM)) == []
    assert kinds(sm.update(0.70, PALM)) == [("click_left", "left", 0)]


def test_post_fist_lockout_requires_fresh_palm_onset():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_post_fist_lockout_s=1.0, fist_release_s=0.20, max_gap_seconds=2.0))
    sm.on_hand_acquired(0.0)
    sm.update(0.0, FIST)
    sm.update(0.1, FIST)  # down
    # Release fist into open palm; palm candidate starts while fist is releasing.
    assert kinds(sm.update(0.2, PALM)) == []
    assert kinds(sm.update(0.41, PALM)) == [("up", "left", 0)]  # fist release
    # Keep palm open past lockout expiry: must NOT auto-click from stale timer.
    assert kinds(sm.update(1.42, PALM)) == []
    # Needs a fresh onset after lockout window.
    assert kinds(sm.update(1.72, PALM)) == [("click_left", "left", 0)]


def test_gap_reset_prevents_stale_fist_fire():
    sm = Hand7ActionReference(Config(fist_onset_s=0.10, max_gap_seconds=1.0))
    sm.on_hand_acquired(0.0)
    assert kinds(sm.update(0.0, FIST)) == []
    # 5s stream stall without on_hand_lost() should reset, not fire instant down.
    assert kinds(sm.update(5.0, FIST)) == []
    # After reset/gap, require normal reacquire/onset behavior.
    sm.on_hand_acquired(5.0)
    assert kinds(sm.update(5.0, FIST)) == []
    assert kinds(sm.update(5.2, FIST)) == [("down", "left", 0)]


def test_raw_legacy_ids_are_fail_closed():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30))
    sm.on_hand_acquired(0.0)
    # Raw legacy pinch id 1 must NOT be treated as palm (101).
    assert kinds(sm.update(0.0, 1)) == []
    assert kinds(sm.update(0.5, 1)) == []
    assert kinds(sm.update(0.9, 1)) == []


def test_pause_resume_does_not_leak_palm_onset():
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_reacquire_guard_s=0.0))
    sm.on_hand_acquired(0.0)
    assert kinds(sm.update(0.05, PALM)) == []
    sm.set_paused(True)
    assert kinds(sm.update(0.10, PALM)) == []
    sm.set_paused(False)
    # First resumed frame must not click instantly; onset restarts.
    assert kinds(sm.update(0.40, PALM)) == []
    assert kinds(sm.update(0.70, PALM)) == [("click_left", "left", 0)]


def test_pause_resume_does_not_repress_held_fist_without_release():
    sm = Hand7ActionReference(Config(fist_onset_s=0.10, fist_release_s=0.20))
    sm.on_hand_acquired(0.0)
    assert kinds(sm.update(0.00, FIST)) == []
    assert kinds(sm.update(0.10, FIST)) == [("down", "left", 0)]
    sm.set_paused(True)
    assert kinds(sm.update(0.20, FIST)) == [("up", "left", 0)]
    sm.set_paused(False)
    # Fist never left class; must not re-press until a real release/re-entry.
    assert kinds(sm.update(0.35, FIST)) == []
    assert kinds(sm.update(0.50, FIST)) == []
    assert kinds(sm.update(0.60, NO)) == []
    assert kinds(sm.update(0.70, FIST)) == []
    assert kinds(sm.update(0.80, FIST)) == [("down", "left", 0)]


def test_gap_reset_does_not_strand_hand_lost_and_ignores_backwards_time():
    sm = Hand7ActionReference(Config(fist_onset_s=0.10, max_gap_seconds=1.0, palm_reacquire_guard_s=0.0))
    sm.on_hand_acquired(0.0)
    assert kinds(sm.update(0.0, FIST)) == []
    # Gap reset: fail-closed for this frame, but stream must continue.
    assert kinds(sm.update(2.0, FIST)) == []
    assert kinds(sm.update(2.1, FIST)) == []
    assert kinds(sm.update(2.2, FIST)) == [("down", "left", 0)]

    # Backwards timestamp is ignored safely (no crash, no state corruption).
    assert kinds(sm.update(1.0, FIST)) == []
    # Forward again: release works normally.
    assert kinds(sm.update(2.3, NO)) == []
    assert kinds(sm.update(2.5, NO)) == [("up", "left", 0)]


def test_palm_does_not_reclick_after_gap_or_loss_until_non_palm_seen():
    # Gap dropout while palm is held: must not click again after reacquire window.
    sm = Hand7ActionReference(Config(palm_onset_s=0.30, palm_reacquire_guard_s=0.0, max_gap_seconds=0.25))
    sm.on_hand_acquired(0.0)
    assert kinds(sm.update(0.0, NO)) == []
    assert kinds(sm.update(0.1, PALM)) == []
    assert kinds(sm.update(0.2, PALM)) == []
    assert kinds(sm.update(0.4, PALM)) == [("click_left", "left", 0)]
    # 0.4s dropout/gap (>0.25) while open hand stays palm.
    assert kinds(sm.update(0.8, PALM)) == []   # gap reset frame
    assert kinds(sm.update(0.9, PALM)) == []
    assert kinds(sm.update(1.0, PALM)) == []   # still blocked until non-palm seen
    # Show a non-palm class, then palm can click again.
    assert kinds(sm.update(1.1, NO)) == []
    assert kinds(sm.update(1.2, PALM)) == []
    assert kinds(sm.update(1.3, PALM)) == []
    assert kinds(sm.update(1.5, PALM)) == [("click_left", "left", 0)]

    # Explicit hand loss: same rule.
    sm2 = Hand7ActionReference(Config(palm_onset_s=0.30, palm_reacquire_guard_s=0.0))
    sm2.on_hand_acquired(0.0)
    sm2.update(0.0, NO)
    sm2.update(0.1, PALM)
    sm2.update(0.2, PALM)
    assert kinds(sm2.update(0.4, PALM)) == [("click_left", "left", 0)]
    assert kinds(sm2.on_hand_lost(0.5)) == []
    sm2.on_hand_acquired(0.8)
    assert kinds(sm2.update(0.8, PALM)) == []
    assert kinds(sm2.update(1.2, PALM)) == []  # still blocked
    assert kinds(sm2.update(1.3, NO)) == []
    assert kinds(sm2.update(1.4, PALM)) == []
    assert kinds(sm2.update(1.7, PALM)) == [("click_left", "left", 0)]
