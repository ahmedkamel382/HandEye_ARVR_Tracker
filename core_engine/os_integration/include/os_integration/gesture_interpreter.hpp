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
    // Product default: the 7-class C10 model. ThreeClass is kept only as an
    // explicit dormant opt-in (hand_model = three_class / --hand-model-backend three-class).
    HandModel hand_model = HandModel::SevenClass;
    Hand7GestureSettings hand7; // seven_class timing/safety defaults (PR B switches off)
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

// Table-driven 7-class interpreter: fist hold-to-drag and palm pause-only are
// always active; peace right-click and like/dislike scroll are table rows that
// stay disabled (onset 0) unless their switches in Hand7GestureSettings are on.
// State-based: it receives Hand7Gesture plus timestamps; confidence hysteresis
// lives in Hand7Policy upstream.
struct Hand7ActionRow {
    Hand7Gesture gesture = Hand7Gesture::NoGesture;
    ActionType onset_action = ActionType::Click; // unused when onset_seconds <= 0
    MouseButton button = MouseButton::Left;
    double onset_seconds = 0.0;   // <= 0 disables the action
    double release_seconds = 0.0; // for held buttons
    double lookback_seconds = 0.10;
    double post_hold_seconds = 0.15;
};

class Hand7GestureInterpreter {
public:
    static constexpr int kMaxStates = 7;
    explicit Hand7GestureInterpreter(const Hand7GestureSettings& settings) noexcept;

    ActionList update(Hand7Gesture raw, double timestamp_seconds) noexcept;
    [[nodiscard]] Hand7Gesture confirmed() const noexcept {
        return static_cast<Hand7Gesture>(confirmed_);
    }
    [[nodiscard]] bool button_down() const noexcept { return button_down_; }
    [[nodiscard]] bool max_hold_fired() const noexcept { return max_hold_fired_; }
    [[nodiscard]] double lookback_seconds(Hand7Gesture gesture) const noexcept;
    [[nodiscard]] double post_hold_seconds() const noexcept { return settings_.post_hold_seconds; }
    void reset() noexcept;
    void force_release() noexcept; // external release (lost, pause, inhibit, shutdown)
    void assume(Hand7Gesture gesture) noexcept;

private:
    Hand7GestureSettings settings_;
    std::array<Hand7ActionRow, kMaxStates> rows_{};
    int confirmed_ = 0;
    int candidate_ = 0;
    double candidate_since_ = 0.0;
    double candidate_last_seen_ = 0.0;
    bool has_history_ = false;
    double state_started_ = 0.0;      // onset timer for confirmed candidate
    // -1.0 means "not running": t == 0.0 is a valid timestamp.
    double fist_since_ = -1.0;        // first raw fist frame (glitch-filtered)
    double fist_last_seen_ = -1.0;
    double palm_since_ = -1.0;
    double palm_last_seen_ = -1.0;
    double not_fist_since_ = -1.0;    // release debounce for held left button
    double button_since_ = -1.0;      // watchdog timer
    bool button_down_ = false;
    bool max_hold_fired_ = false;
    // Set when a fist-drag is safety-released while the fist is still held
    // (pause, inhibit, settings apply, hand loss): a continued fist must end
    // before it can press again, so a resume never restarts a drag by itself.
    bool fist_suppressed_ = false;
    bool palm_fired_ = false;         // one-shot per palm episode
    // PR B: peace right-click (one-shot + refractory) and like/dislike scroll.
    double peace_since_ = -1.0;
    double peace_last_seen_ = -1.0;
    double peace_last_fire_ = -1.0;
    bool peace_fired_ = false;
    double scroll_since_ = -1.0;
    double scroll_last_seen_ = -1.0;
    double last_scroll_at_ = -1.0;
    int scroll_dir_ = 0;              // +1 like(scroll up), -1 dislike(scroll down)
};

} // namespace osi
