"""Executable reference state machine for Hand7 PC actions (handoff to Haitham).

This is a small, dependency-free reference for the intended OS-side semantics.
It is NOT wired into core_engine/os_integration in this branch (Python-only
handoff). Haitham/Karim can port the rules to C++.

States consumed are encoded Hand7 wire states: 0 (no gesture) or 101..106
(class 1..6). Raw legacy ids 1..6 are rejected fail-closed (mapped to 0).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

try:
    from .hand7_mapping import decode_state
except Exception:
    from hand7_mapping import decode_state


@dataclass
class Action:
    kind: str   # "down", "up", "click_left", "click_right", "scroll"
    button: str = "left"
    delta: int = 0


@dataclass
class Config:
    # Fist (hold-to-drag)
    fist_onset_s: float = 0.10
    fist_release_s: float = 0.20
    fist_max_hold_s: float = 30.0
    max_gap_seconds: float = 1.0
    # Palm (one-shot left click) - C' spec
    palm_click_enabled: bool = True
    palm_onset_s: float = 0.30
    palm_refractory_s: float = 1.0
    palm_post_fist_lockout_s: float = 1.0
    palm_reacquire_guard_s: float = 0.30
    palm_post_click_hold_s: float = 0.15
    # Optional PR B (defaults documented in handoff; off in this reference unless enabled)
    peace_click_enabled: bool = False
    peace_onset_s: float = 0.45
    peace_refractory_s: float = 1.2
    scroll_enabled: bool = False
    scroll_onset_s: float = 0.20
    scroll_period_s: float = 0.25
    scroll_delta: int = 120


class Hand7ActionReference:
    """Reference action semantics for debounced Hand7 classes.

    Notes:
    - "confirmed class" here means the host policy has already debounced.
    - Cursor freeze/look-back anchor positions are represented as opaque values;
      the real OS layer owns actual cursor coordinates.
    - Fail-closed: only wire states 0/101..106 are accepted; raw 1..6 are rejected.
    """

    def __init__(self, config: Optional[Config] = None):
        self.cfg = config or Config()
        self.reset()

    def reset(self) -> None:
        self.confirmed = 0
        self.candidate = 0
        self.candidate_since = 0.0
        self.fist_down = False
        self.fist_down_since = 0.0
        self.fist_released_since = -1.0
        self.last_fist_release_t = -999.0
        self.fist_max_hold_fired = False
        self.palm_fired_episode = False
        self.palm_blocked_until_leave = False
        self.last_palm_fire_t = -999.0
        self.palm_candidate_since = -1.0
        self.peace_fired_episode = False
        self.last_peace_fire_t = -999.0
        self.scroll_last_t = -999.0
        self.paused = False
        self.inhibited = False
        self.hand_lost = True
        self.last_acquired_t = -999.0
        self.last_update_t = -999.0

    def set_paused(self, paused: bool) -> None:
        self.paused = bool(paused)

    def set_inhibited(self, inhibited: bool) -> None:
        self.inhibited = bool(inhibited)

    def on_hand_acquired(self, t: float) -> None:
        self.hand_lost = False
        self.last_acquired_t = t
        # Prevent stale candidate timing from firing immediately after reacquire.
        self.candidate = 0
        self.candidate_since = t
        self.palm_candidate_since = -1.0
        self.peace_fired_episode = False
        # Do not clear palm_blocked_until_leave here: after loss/gap the user must
        # show a non-palm class before palm can click again.
        self.palm_fired_episode = False
        self.fist_released_since = -1.0
        self.fist_max_hold_fired = False
        self.scroll_last_t = -999.0

    def on_hand_lost(self, t: float) -> List[Action]:
        actions: List[Action] = []
        if self.fist_down:
            actions.append(Action("up", "left"))
        self.fist_down = False
        self.fist_released_since = -1.0
        self.fist_max_hold_fired = False
        self.palm_fired_episode = False
        self.palm_blocked_until_leave = True
        self.palm_candidate_since = -1.0
        self.peace_fired_episode = False
        self.candidate = 0
        self.confirmed = 0
        self.hand_lost = True
        self.last_update_t = t
        return actions

    def _norm_class(self, state_or_class: int) -> int:
        # Fail-closed: accept only wire 0/101..106 (or already-decoded 0 from decode_state).
        decoded = decode_state(int(state_or_class))
        return decoded if decoded >= 0 else 0

    def _reset_candidate_timers(self, t: float, cls: int) -> None:
        self.candidate = cls
        self.candidate_since = t
        self.palm_candidate_since = t if cls == 1 else -1.0
        if cls != 5:
            self.peace_fired_episode = False
        if cls != 1:
            self.palm_fired_episode = False
            self.palm_blocked_until_leave = False
        if cls not in (3, 4):
            self.scroll_last_t = -999.0

    def _handle_candidate_change(self, t: float, cls: int) -> None:
        if cls != self.candidate:
            self._reset_candidate_timers(t, cls)

    def update(self, t: float, state_or_class: int) -> List[Action]:
        actions: List[Action] = []
        cls = self._norm_class(state_or_class)

        # Gap/clock sanity: ignore non-monotonic timestamps; fail-closed reset on long stalls.
        if self.last_update_t >= 0:
            gap = t - self.last_update_t
            if gap < 0:
                return actions
            if gap > self.cfg.max_gap_seconds:
                if self.fist_down:
                    actions.append(Action("up", "left"))
                # Reset timers/state but do not strand the stream permanently.
                self.fist_down = False
                self.fist_released_since = -1.0
                self.fist_max_hold_fired = False
                self.palm_fired_episode = False
                # After a gap/loss, require a non-palm class before palm can click again.
                self.palm_blocked_until_leave = True
                self.palm_candidate_since = -1.0
                self.peace_fired_episode = False
                self.scroll_last_t = -999.0
                self.candidate = -1
                self.candidate_since = t
                self.confirmed = 0
                self.hand_lost = False
                self.last_acquired_t = t  # fresh reacquire guard window
                self.last_update_t = t
                return actions
        self.last_update_t = t

        # While paused/inhibited/lost, do not advance onset timers.
        if self.hand_lost or self.paused or self.inhibited:
            if self.fist_down:
                actions.append(Action("up", "left"))
                self.fist_down = False
                self.last_fist_release_t = t
                self.fist_released_since = -1.0
                # Suppress re-press until the fist class actually ends.
                self.fist_max_hold_fired = True
            # Keep candidate timing fresh so resume cannot fire immediately.
            self.candidate = cls
            self.candidate_since = t
            self.palm_candidate_since = -1.0
            if cls != 5:
                self.peace_fired_episode = False
            if cls != 1:
                self.palm_fired_episode = False
            self.scroll_last_t = -999.0
            self.confirmed = cls
            return actions

        # Candidate timing is based on incoming debounced class.
        self._handle_candidate_change(t, cls)
        confirmed = cls
        self.confirmed = confirmed

        # Fist drag logic.
        just_released_fist = False
        if confirmed == 2:
            self.fist_released_since = -1.0
            if (not self.fist_down) and (not self.fist_max_hold_fired) and (t - self.candidate_since + 1e-9 >= self.cfg.fist_onset_s):
                self.fist_down = True
                self.fist_down_since = t
                actions.append(Action("down", "left"))
            elif self.fist_down and (t - self.fist_down_since + 1e-9 >= self.cfg.fist_max_hold_s):
                actions.append(Action("up", "left"))
                self.fist_down = False
                self.last_fist_release_t = t
                self.fist_max_hold_fired = True
                self.fist_released_since = -1.0
                just_released_fist = True
        else:
            self.fist_max_hold_fired = False
            if self.fist_down:
                if self.fist_released_since < 0:
                    self.fist_released_since = t
                if t - self.fist_released_since + 1e-9 >= self.cfg.fist_release_s:
                    actions.append(Action("up", "left"))
                    self.fist_down = False
                    self.last_fist_release_t = t
                    self.fist_released_since = -1.0
                    just_released_fist = True
            else:
                self.fist_released_since = -1.0

        # Palm left click (C'): one-shot, never while fist held, lockout after fist release.
        if (not just_released_fist) and self.cfg.palm_click_enabled:
            palm_lockout = (t - self.last_fist_release_t) < self.cfg.palm_post_fist_lockout_s
            reacquire_guard = (t - self.last_acquired_t) < self.cfg.palm_reacquire_guard_s
            can_palm = (not self.fist_down) and (not palm_lockout) and (not reacquire_guard)
            if confirmed == 1:
                if not can_palm or self.palm_blocked_until_leave:
                    # Do not accumulate onset time while guarded/locked out/blocked.
                    self.palm_candidate_since = -1.0
                    if not self.palm_blocked_until_leave:
                        self.palm_fired_episode = False
                elif not self.palm_fired_episode:
                    if self.palm_candidate_since < 0:
                        self.palm_candidate_since = t  # fresh onset after guard/lockout
                    since = self.palm_candidate_since
                    if (t - since + 1e-9 >= self.cfg.palm_onset_s) and ((t - self.last_palm_fire_t + 1e-9) >= self.cfg.palm_refractory_s):
                        # Cursor must be frozen at look-back anchor in real OS layer.
                        actions.append(Action("click_left", "left"))
                        self.palm_fired_episode = True
                        self.last_palm_fire_t = t
            # leaving palm class clears episode in _handle_candidate_change().

        # Optional peace right click (PR B) - disabled by default in this reference.
        if (not just_released_fist) and self.cfg.peace_click_enabled and not self.fist_down:
            if confirmed == 5 and not self.peace_fired_episode:
                if (t - self.candidate_since + 1e-9 >= self.cfg.peace_onset_s) and ((t - self.last_peace_fire_t + 1e-9) >= self.cfg.peace_refractory_s):
                    actions.append(Action("click_right", "right"))
                    self.peace_fired_episode = True
                    self.last_peace_fire_t = t

        # Optional scroll (PR B) - disabled by default in this reference.
        if (not just_released_fist) and self.cfg.scroll_enabled and not self.fist_down and confirmed in (3, 4):
            if t - self.candidate_since + 1e-9 >= self.cfg.scroll_onset_s:
                if (t - self.scroll_last_t + 1e-9) >= self.cfg.scroll_period_s:
                    delta = self.cfg.scroll_delta if confirmed == 4 else -self.cfg.scroll_delta
                    actions.append(Action("scroll", "wheel", delta))
                    self.scroll_last_t = t
        elif confirmed not in (3, 4):
            self.scroll_last_t = -999.0

        return actions
