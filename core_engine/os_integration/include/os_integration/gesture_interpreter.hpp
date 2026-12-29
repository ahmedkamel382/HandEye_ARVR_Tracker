#pragma once

#include "os_integration/types.hpp"

#include <array>
#include <cstdint>

namespace osi {

// Confirms a per-frame classification only after it has persisted, so a
// single misclassified frame (common with the per-frame Random Forest) never
// clicks. Time is measured from the first to the latest frame showing the
// state; different states for up to `glitch_tolerance_seconds` are ignored.
class StateDebouncer {
public:
    static constexpr int kMaxStates = 4; // states are 0..3, 0 = neutral

    struct Timing {
        // onset_seconds[s]: how long state s must persist to be confirmed.
        std::array<double, kMaxStates> onset_seconds{};
        // release_seconds[s]: how long neutral must persist to leave state s.
        std::array<double, kMaxStates> release_seconds{};
        double glitch_tolerance_seconds = 0.05;
        // A gap without frames longer than this discards partial evidence.
        double max_gap_seconds = 0.25;
    };

    explicit StateDebouncer(const Timing& timing) noexcept : timing_(timing) {}

    // `raw` outside [0, kMaxStates) is treated as neutral. Returns the
    // confirmed state after this frame.
    int update(int raw, double timestamp_seconds) noexcept;
    [[nodiscard]] int confirmed() const noexcept { return confirmed_; }
    void reset() noexcept;
    // Starts afresh with `state` already confirmed, so a gesture still being made is not taken for a new one.
    void assume(int state) noexcept;

private:
    Timing timing_;
    int confirmed_ = 0;
    int candidate_ = 0;
    double candidate_since_ = 0.0;
    double candidate_last_seen_ = 0.0;
    bool has_history_ = false;
};

enum class FistAction : std::uint8_t { None, RightClick, MiddleClick, TogglePause };

struct GestureSettings {
    double glitch_tolerance_seconds = 0.05;
    double max_gap_seconds = 0.25;

    // Hand: pinch holds the left button (click, or drag while held).
    double pinch_onset_seconds = 0.06;
    double pinch_release_seconds = 0.08;
    double fist_onset_seconds = 0.30;
    FistAction fist_action = FistAction::RightClick;

    // Eyes: a deliberate wink must outlast the reflexive blink the gaze
    // model sometimes labels as a wink. Natural blinks close both eyes and
    // last 0.1-0.4 s, so a sustained closure needs to be much longer.
    bool wink_clicks = true; // left wink: left click, right wink: right click
    double wink_onset_seconds = 0.25;
    double closure_onset_seconds = 1.0;
    bool closure_toggles_pause = true; // closing the eyes pauses control; resuming always needs an explicit command
};

// Turns raw per-frame gesture states into edge-triggered mouse actions:
//   pinch start -> left down, pinch end -> left up (click or drag)
//   fist        -> FistAction (right click by default)
//   left wink   -> left click, right wink -> right click
//   sustained eye closure -> toggle pause (hands-free on/off)
// Pure logic: no clock, no OS calls, no allocation.
class GestureInterpreter {
public:
    explicit GestureInterpreter(const GestureSettings& settings) noexcept;

    // Missing trackers should be reported as Neutral. Calibrating counts as Neutral.
    ActionList update(HandGesture hand_raw, EyeState eye_raw, double timestamp_seconds) noexcept;

    [[nodiscard]] HandGesture confirmed_hand() const noexcept;
    [[nodiscard]] EyeState confirmed_eye() const noexcept;
    void reset() noexcept;
    // For new settings: keeps the gestures `other` has confirmed, so they do not act a second time.
    void continue_from(const GestureInterpreter& other) noexcept;

private:
    GestureSettings settings_;
    StateDebouncer hand_;
    StateDebouncer eye_;
};

// ---------------------------------------------------------------- 7-class hand model

enum class HandModelChoice : std::uint8_t { Auto, Hand7, ThreeClass };
// FingerOnly: only while the eyes do not move the cursor. With them, a wink already clicks.
enum class PalmClick : std::uint8_t { FingerOnly, On, Off };

struct Hand7Settings {
    HandModelChoice hand_model = HandModelChoice::Auto; // Auto: the first gesture's number says which model it is

    // Palm: one left click.
    PalmClick palm_click = PalmClick::FingerOnly;
    double palm_onset_seconds = 0.30;
    double palm_refractory_seconds = 1.0;
    double palm_post_fist_lockout_seconds = 1.0; // opening the hand after a drag is not a click
    double palm_reacquire_guard_seconds = 0.30;
    double palm_post_click_hold_seconds = 0.15;
    // From the first palm frame back to where the user was pointing. Also for peace and the thumbs.
    double palm_lookback_seconds = 0.35;

    // Fist: holds the left button. Short: a click. Moving: a drag.
    double fist_onset_seconds = 0.10;
    double fist_release_seconds = 0.20;
    double fist_lookback_seconds = 0.25; // the model confirms a class only after 5 frames
    double max_hold_seconds = 30.0;

    // Peace sign: one right click.
    bool peace_right_click = true;
    double peace_onset_seconds = 0.45;
    double peace_release_seconds = 0.10;
    double peace_refractory_seconds = 1.2;

    // Thumb up / down: scrolls while held.
    bool like_dislike_scroll = true;
    double scroll_onset_seconds = 0.20;
    double scroll_period_seconds = 0.25;
    int scroll_wheel_delta = 120; // one notch
};

// Turns the 7-class model's confirmed classes into mouse actions. Pure logic, like GestureInterpreter.
//
// Only fresh frames count as evidence. A HELD frame (a short dropout) keeps a drag going and nothing else. After a
// dropout, a stall, a pause or the hold limit, a gesture that is still being made does not act again: it needs
// another gesture, or half a second without one, first. (The model reports "none" for a few frames after every
// dropout, so a shorter time would prove nothing.)
class Hand7Interpreter {
public:
    Hand7Interpreter(const Hand7Settings& settings, bool palm_clicks, double max_gap_seconds) noexcept
        : settings_(settings), palm_clicks_(palm_clicks), max_gap_seconds_(max_gap_seconds) {}

    // allowed: actions can reach Windows now (not paused, not inhibited).
    ActionList update(Hand7Class seen, TrackerState tracking, bool allowed, double timestamp_seconds) noexcept;

    // The caller released the buttons (pause, new settings): whatever is being made now is over.
    void suspend() noexcept;
    // An impossible state arrived: suspend, and forget the hand.
    void abort() noexcept;
    // For new settings: goes on from `other`, suspended.
    void continue_from(const Hand7Interpreter& other) noexcept;

    [[nodiscard]] Hand7Class confirmed() const noexcept { return class_; }
    // For the cursor locks, about the last frame.
    [[nodiscard]] bool fist_active() const noexcept; // forming or holding, including the frame that lets go
    [[nodiscard]] bool button_down() const noexcept { return down_; }
    [[nodiscard]] bool letting_go() const noexcept { return let_go_ || (down_ && class_ != Hand7Class::Fist); }
    [[nodiscard]] bool click_or_scroll_active() const noexcept { return aiming_; }
    [[nodiscard]] bool palm_clicked() const noexcept { return palm_clicked_; }
    [[nodiscard]] bool max_hold_fired() const noexcept { return max_hold_fired_; }

private:
    // Whether a gesture may act. Once disarmed, another gesture or `quiet_seconds` without any arms it again.
    struct Arm {
        bool ready = true;
        double quiet_seconds = 0.0;
        void disarm(double quiet) noexcept {
            ready = false;
            quiet_seconds = quiet;
        }
    };

    void release(ActionList& actions, double t) noexcept;
    void lose_hand() noexcept;
    void act(ActionList& actions, double t) noexcept;
    void rearm(Arm& arm, Hand7Class own) const noexcept;

    Hand7Settings settings_;
    bool palm_clicks_;
    double max_gap_seconds_;

    Hand7Class class_ = Hand7Class::None;
    double class_seconds_ = 0.0; // fresh evidence for class_
    double away_seconds_ = 0.0;  // fresh evidence, while the button is down, that the fist is gone
    double last_time_ = 0.0;
    double acquired_at_ = 0.0;
    bool has_time_ = false;
    bool present_ = false; // a hand is being tracked
    bool fresh_ = false;   // the previous frame was an observation

    Arm palm_{false, 0.5}, fist_, peace_{false, 0.5};
    bool down_ = false;
    double down_since_ = 0.0;
    double last_release_ = -1.0e9, last_palm_ = -1.0e9, last_peace_ = -1.0e9, last_scroll_ = -1.0e9;

    // What the last frame did.
    bool aiming_ = false, released_ = false, let_go_ = false, palm_clicked_ = false, max_hold_fired_ = false;
};

} // namespace osi
