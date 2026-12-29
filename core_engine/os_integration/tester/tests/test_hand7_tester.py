"""The 7-gesture hand model in the tester. No camera, no real mouse."""

import csv
from pathlib import Path

import pytest
from test_tester import (FakeHand, hand_result, is_running, lib, make_app, private_settings,  # noqa: F401
                         running_engine, scripted_mediapipe, tk_root, run_hand, wait_for)

import osi_capi
import tester_engine
from tester_engine import (HAND_STATES, MODES, CsvRecorder, GazeObs, HandObs, IniDoc, TesterConfig,
                           controller_settings, engine_differences)

TesterConfig.__test__ = False
PALM, FIST, DOWN, UP, PEACE, POINT = 101, 102, 103, 104, 105, 106
S5 = Path(__file__).resolve().parents[4] / "assets" / "hand7" / "hand_gesture_7class_s5.dll"


# ---------------------------------------------------------------- the C interface

def test_library_reports_the_7_gestures(lib):
    c = lib.controller("[mapping]\ncursor_source = hand_only\n", False, False)
    seen = []
    try:
        c.set_active(True)
        t = 0.0
        for state in (POINT, UP, DOWN, POINT, PALM, POINT, PEACE):
            for _ in range(32):
                t += 1 / 32
                report = c.update(t, osi_capi.TrackerInput((0.5, 0.5), state), None)
                seen += report.actions + (["palm"] if report.palm_clicked else [])
            assert report.confirmed_hand7 == state - 100
            assert report.hand_model == osi_capi.HAND_MODEL_HAND7
        assert c.update(t + 1 / 32, osi_capi.TrackerInput((0.5, 0.5), 2), None).hand7_state_mismatch
        scrolls = [e.y for e in c.drain_events() if e.kind == osi_capi.EVENT_SCROLL]
    finally:
        c.close()
    assert seen.count("palm") == 1 and seen.count((osi_capi.ACTION_CLICK, "left")) == 1
    assert seen.count((osi_capi.ACTION_CLICK, "right")) == 1
    kinds = [a[0] for a in seen if a != "palm"]
    ups, downs = kinds.count(osi_capi.ACTION_SCROLL_UP), kinds.count(osi_capi.ACTION_SCROLL_DOWN)
    assert ups >= 3 and downs >= 3 and scrolls == [120] * ups + [-120] * downs


# ---------------------------------------------------------------- loading the model

class StubTracker:
    """HandTracker without MediaPipe."""
    made = []
    problem = None

    def __init__(self, **options):
        if options.get("use_hand7") and self.problem:
            raise self.problem
        self.made.append(options)
        self.detector = object()


@pytest.fixture
def stub_tracker(monkeypatch):
    tester_engine.prepare_ai_imports()
    import hand_tracker
    monkeypatch.setattr(StubTracker, "made", [])
    monkeypatch.setattr(StubTracker, "problem", None)
    monkeypatch.setattr(hand_tracker, "HandTracker", StubTracker)
    return StubTracker


def test_7_gesture_model_is_the_default_and_uses_the_encoded_states(stub_tracker):
    source = tester_engine.HandSource("gesture", TesterConfig())
    assert stub_tracker.made == [dict(use_hand7=True, hand7_wire="encoded", enable_lowlight=False,
                                      enable_roi_recovery=False)]
    assert source.model == "hand7" and source.model_fallback is None


def test_older_model_can_be_selected(stub_tracker):
    source = tester_engine.HandSource("gesture", TesterConfig(hand7=False))
    assert "use_hand7" not in stub_tracker.made[0] and source.model == "legacy_3class"
    assert source.model_fallback is None


@pytest.mark.parametrize("problem", [FileNotFoundError("no c10.dll"), RuntimeError("ABI mismatch")])
def test_missing_or_wrong_model_falls_back_and_says_why(stub_tracker, monkeypatch, problem):
    monkeypatch.setattr(stub_tracker, "problem", problem)
    source = tester_engine.HandSource("gesture", TesterConfig())
    assert source.model == "legacy_3class" and source.model_fallback == str(problem)


@pytest.mark.skipif(not S5.is_file(), reason="the 7-gesture model is not in this checkout")
def test_real_7_gesture_model_sends_only_states_the_controller_accepts(scripted_mediapipe, monkeypatch):
    """The small model in the repository; the released one (C10) has the same interface."""
    import hand_tracker
    real = hand_tracker.HandTracker
    monkeypatch.setattr(hand_tracker, "HandTracker", lambda **o: real(hand7_dll=str(S5), **o))
    observations = run_hand("gesture", scripted_mediapipe, [hand_result()] * 10)
    assert all(o.tracking == osi_capi.TRACKED for o in observations)
    assert {o.state for o in observations} <= {0, *range(101, 107)}


# ---------------------------------------------------------------- what the controller is told

def test_controller_settings_change_only_what_the_tester_knows():
    text = "# mine\n[mapping]\ncursor_source = hand_preferred\n[hand7]\npalm_click_enabled = finger_only\n"
    assert controller_settings(text, MODES["full"], None) == text
    hand = IniDoc(controller_settings(text, MODES["hand"], "hand7"))
    assert hand.get("mapping", "cursor_source") == "hand_only"      # HandEye's "Finger only": the palm clicks
    assert hand.get("hand7", "hand_model") == "hand7"
    full = IniDoc(controller_settings(text, MODES["full"], "legacy_3class"))
    assert full.get("mapping", "cursor_source") == "hand_preferred" and full.get("hand7", "hand_model") == "legacy_3class"
    gaze_only = text.replace("hand_preferred", "gaze_only")
    assert controller_settings(gaze_only, MODES["hand"], None) == gaze_only


class GestureHand(FakeHand):
    state = POINT

    def __init__(self, kind=None, config=None):
        self.model = "hand7" if config is None or config.hand7 else "legacy_3class"
        self.model_fallback = None

    def process(self, frame):
        return HandObs(point=(0.5, 0.5), state=type(self).state, tracking=osi_capi.TRACKED, status="DETECTED")


@pytest.fixture
def gestures(monkeypatch, running_engine):
    hand = type("Hand", (GestureHand,), {})
    monkeypatch.setattr(tester_engine, "HandSource", hand)
    engine, log, _, made, _ = running_engine()
    return engine, log, made, hand


def test_every_gesture_is_counted_and_logged(gestures):
    engine, log, made, hand = gestures
    engine.configure(mode="hand")
    before = engine.settings_text()
    engine.start()
    assert wait_for(lambda: is_running(engine))

    def show(state, done):
        hand.state = state
        assert wait_for(lambda: done(engine.snapshot().counters)), f"{HAND_STATES[state]}: {engine.snapshot().counters}"
        hand.state = POINT
        assert wait_for(lambda: engine.snapshot().report.confirmed_hand7 == 6)

    show(PALM, lambda c: c.left_click == 1)
    show(PEACE, lambda c: c.right_click == 1)
    show(UP, lambda c: c.scroll_up >= 2)
    show(DOWN, lambda c: c.scroll_down >= 2)
    show(FIST, lambda c: c.left_down == 1)
    assert wait_for(lambda: engine.snapshot().counters.left_up == 1)
    text = "\n".join(log)
    for line in ("Left CLICK (open palm)", "Right CLICK", "Left button DOWN (fist)", "Left button UP"):
        assert line in text
    assert text.count("Scrolling UP") == 1 and text.count("Scrolling DOWN") == 1, "one line, not one for every notch"
    assert engine.settings_text() == before, "what only the controller needs ended up in the user's settings"


def test_open_palm_does_not_click_in_the_full_test(gestures):
    engine, log, made, hand = gestures
    engine.configure(mode="full")
    engine.start()
    assert wait_for(lambda: is_running(engine))
    hand.state = PALM
    assert wait_for(lambda: engine.snapshot().report.confirmed_hand7 == 1)
    assert not wait_for(lambda: engine.snapshot().counters.left_click, 0.8)
    hand.state = POINT
    assert wait_for(lambda: engine.snapshot().report.confirmed_hand7 == 6)
    engine.configure(mode="hand")                                   # the same controller, now finger only
    assert wait_for(lambda: engine.snapshot().mode == "hand")
    hand.state = PALM
    assert wait_for(lambda: engine.snapshot().counters.left_click == 1)
    assert len(made) == 1


def test_changing_the_model_while_running(gestures):
    engine, log, made, hand = gestures
    engine.configure(mode="hand")
    engine.start()
    assert wait_for(lambda: engine.snapshot().report.hand_model == osi_capi.HAND_MODEL_HAND7)
    hand.state = 1                                                  # a pinch means nothing to the 7-gesture model
    assert wait_for(lambda: any("does not belong to the selected hand model" in line for line in log))
    assert engine.snapshot().counters.left_down == 0
    engine.configure(hand7=False)
    assert wait_for(lambda: engine.snapshot().report.hand_model == osi_capi.HAND_MODEL_3CLASS)
    hand.state = 0
    assert wait_for(lambda: engine.snapshot().hand.state == 0)
    hand.state = 1
    assert wait_for(lambda: engine.snapshot().counters.left_down == 1)
    assert "Left button DOWN (pinch)" in "\n".join(log)


def test_bad_saved_settings_do_not_stop_the_7_gestures(gestures):
    engine, log, made, hand = gestures
    engine.set_settings_text("[mapping]\nhand_region = broken\n")
    engine.configure(mode="hand")
    engine.start()
    assert wait_for(lambda: is_running(engine))
    assert wait_for(lambda: engine.snapshot().report.hand_model == osi_capi.HAND_MODEL_HAND7)
    assert sum("could not be used" in line for line in log) == 1 and not any("not applied" in line for line in log)


# ---------------------------------------------------------------- the window

def test_parity_label_knows_the_older_model():
    assert not engine_differences(TesterConfig(mode="full"))
    assert any("3-gesture" in d for d in engine_differences(TesterConfig(mode="full", hand7=False)))
    assert not any("3-gesture" in d for d in engine_differences(TesterConfig(mode="gaze", hand7=False)))


def test_match_engine_selects_the_7_gestures(make_app):
    app = make_app()
    app.hand7_var.set(False)
    app._options_changed()
    assert app.engine.config.hand7 is False
    app.match_engine()
    assert app.engine.config.hand7 is True


def test_tuning_edits_only_the_changed_gesture_setting(make_app):
    app = make_app()
    before = app.engine.settings_text().splitlines()
    for change, key, value in [
        (lambda: app.palm_var.set("true"), "palm_click_enabled", "true"),
        (lambda: app.peace_var.set(False), "peace_right_click", "false"),
        (lambda: app.scroll_var.set(False), "like_dislike_scroll", "false"),
        (lambda: app.sliders["palm7"].set(0.2), "palm_onset_seconds", "0.2"),
        (lambda: app.sliders["fist7"].set(0.15), "fist_onset_seconds", "0.15"),
        (lambda: app.sliders["scroll7"].set(0.5), "scroll_period_seconds", "0.5"),
    ]:
        change()
        app._push_tuning()
        assert IniDoc(app.engine.settings_text()).get("hand7", key) == value
        app._load_tuning_from_settings()
    after = app.engine.settings_text().splitlines()
    assert len(after) == len(before) and sum(a != b for a, b in zip(after, before)) == 6
    assert IniDoc("\n".join(after)).get("gestures", "fist_onset_seconds") == \
        IniDoc("\n".join(before)).get("gestures", "fist_onset_seconds"), "the older model's fist changed too"


def test_contradicting_fist_times_are_refused_with_a_reason(make_app):
    app = make_app()
    before = app.engine.settings_text()
    app.sliders["fist7"].set(0.25)                                  # letting go takes 0.2 s
    app._push_tuning()
    assert "Not applied" in app.tuning_status.cget("text") and app.engine.settings_text() == before


def test_tuning_shows_the_defaults_of_the_library(make_app, lib):
    """The defaults written in the tester must stay those of settings.hpp."""
    import tester_app
    doc = IniDoc(lib.default_settings_ini())
    for name, (section, key, default, _) in tester_app.VALUE_CONTROLS.items():
        assert float(doc.get(section, key)) == default, name
    for section, key, default in {**tester_app.CHOICE_CONTROLS, **tester_app.SWITCH_CONTROLS}.values():
        assert doc.get(section, key) == tester_engine.format_value(default), key


def test_recording_names_scrolls(tmp_path):
    recorder = CsvRecorder(tmp_path / "s.csv")
    report = osi_capi.Report(actions=[(osi_capi.ACTION_SCROLL_UP, "left"), (osi_capi.ACTION_SCROLL_DOWN, "left")])
    recorder.write(0.0, "hand", HandObs(state=UP), GazeObs(), report, 30.0)
    recorder.close()
    row = next(csv.DictReader(recorder.path.open(encoding="utf-8")))
    assert row["actions"] == "scroll_up;scroll_down" and row["hand_state"] == "104"
