#include "os_integration/gesture_interpreter.hpp"

namespace osi {
namespace {

StateDebouncer::Timing hand_timing(const GestureSettings& s) noexcept {
    StateDebouncer::Timing t;
    t.onset_seconds = {0.0, s.pinch_onset_seconds, s.fist_onset_seconds, 0.0};
    t.release_seconds = {0.0, s.pinch_release_seconds, s.pinch_release_seconds, 0.0};
    t.glitch_tolerance_seconds = s.glitch_tolerance_seconds;
    t.max_gap_seconds = s.max_gap_seconds;
    return t;
}

StateDebouncer::Timing eye_timing(const GestureSettings& s) noexcept {
    StateDebouncer::Timing t;
    t.onset_seconds = {0.0, s.wink_onset_seconds, s.wink_onset_seconds, s.closure_onset_seconds};
    // Leaving an eye action needs only the glitch window; the action already fired.
    t.release_seconds = {0.0, 0.0, 0.0, 0.0};
    t.glitch_tolerance_seconds = s.glitch_tolerance_seconds;
    t.max_gap_seconds = s.max_gap_seconds;
    return t;
}

void push_fist_action(ActionList& actions, FistAction action) noexcept {
    switch (action) {
    case FistAction::RightClick:
        actions.push({ActionType::Click, MouseButton::Right});
        break;
    case FistAction::MiddleClick:
        actions.push({ActionType::Click, MouseButton::Middle});
        break;
    case FistAction::TogglePause:
        actions.push({ActionType::TogglePause, MouseButton::Left});
        break;
    case FistAction::None:
        break;
    }
}

} // namespace

int StateDebouncer::update(int raw, double timestamp_seconds) noexcept {
    if (raw < 0 || raw >= kMaxStates) {
        raw = 0;
    }
    const double t = timestamp_seconds;
    if (!has_history_ || t - candidate_last_seen_ > timing_.max_gap_seconds) {
        // First frame, or the stream stalled: start collecting evidence afresh.
        has_history_ = true;
        candidate_ = raw;
        candidate_since_ = t;
        candidate_last_seen_ = t;
    } else if (raw == candidate_) {
        candidate_last_seen_ = t;
    } else if (t - candidate_last_seen_ > timing_.glitch_tolerance_seconds) {
        candidate_ = raw;
        candidate_since_ = t;
        candidate_last_seen_ = t;
    }
    // Otherwise: a short glitch inside the current candidate; ignore it.

    if (candidate_ != confirmed_) {
        const double required = candidate_ == 0
                                    ? timing_.release_seconds[static_cast<std::size_t>(confirmed_)]
                                    : timing_.onset_seconds[static_cast<std::size_t>(candidate_)];
        if (candidate_last_seen_ - candidate_since_ >= required) {
            confirmed_ = candidate_;
        }
    }
    return confirmed_;
}

void StateDebouncer::reset() noexcept {
    confirmed_ = 0;
    candidate_ = 0;
    candidate_since_ = 0.0;
    candidate_last_seen_ = 0.0;
    has_history_ = false;
}

void StateDebouncer::assume(int state) noexcept {
    reset();
    confirmed_ = state;
}

GestureInterpreter::GestureInterpreter(const GestureSettings& settings) noexcept
    : settings_(settings), hand_(hand_timing(settings)), eye_(eye_timing(settings)) {}

ActionList GestureInterpreter::update(HandGesture hand_raw, EyeState eye_raw,
                                      double timestamp_seconds) noexcept {
    ActionList actions;

    const auto previous_hand = static_cast<HandGesture>(hand_.confirmed());
    const auto hand = static_cast<HandGesture>(
        hand_.update(static_cast<int>(hand_raw), timestamp_seconds));
    if (hand != previous_hand) {
        if (previous_hand == HandGesture::Pinch) {
            actions.push({ActionType::ButtonUp, MouseButton::Left});
        }
        if (hand == HandGesture::Pinch) {
            actions.push({ActionType::ButtonDown, MouseButton::Left});
        } else if (hand == HandGesture::Fist) {
            push_fist_action(actions, settings_.fist_action);
        }
    }

    const int eye_input = eye_raw == EyeState::Calibrating ? 0 : static_cast<int>(eye_raw);
    const auto previous_eye = static_cast<EyeState>(eye_.confirmed());
    const auto eye = static_cast<EyeState>(eye_.update(eye_input, timestamp_seconds));
    if (eye != previous_eye) {
        if (eye == EyeState::LeftWink && settings_.wink_clicks) {
            actions.push({ActionType::Click, MouseButton::Left});
        } else if (eye == EyeState::RightWink && settings_.wink_clicks) {
            actions.push({ActionType::Click, MouseButton::Right});
        } else if (eye == EyeState::SustainedClosure && settings_.closure_toggles_pause) {
            actions.push({ActionType::TogglePause, MouseButton::Left});
        }
    }
    return actions;
}

HandGesture GestureInterpreter::confirmed_hand() const noexcept {
    return static_cast<HandGesture>(hand_.confirmed());
}

EyeState GestureInterpreter::confirmed_eye() const noexcept {
    return static_cast<EyeState>(eye_.confirmed());
}

void GestureInterpreter::reset() noexcept {
    hand_.reset();
    eye_.reset();
}

void GestureInterpreter::continue_from(const GestureInterpreter& other) noexcept {
    hand_.assume(other.hand_.confirmed());
    eye_.assume(other.eye_.confirmed());
}

// ---------------------------------------------------------------------------
// Table-driven 7-class interpreter. Fist (hold-to-drag) and palm (pause-only)
// rows are always active. Peace right-click and like/dislike scroll stay
// disabled rows (onset 0) unless their PR B switches are explicitly enabled.
Hand7GestureInterpreter::Hand7GestureInterpreter(const Hand7GestureSettings& s) noexcept : settings_(s) {
    const double peace_onset = s.peace_right_click ? s.peace_onset_seconds : 0.0;
    const double scroll_onset = s.like_dislike_scroll ? s.scroll_onset_seconds : 0.0;
    rows_[static_cast<std::size_t>(Hand7Gesture::NoGesture)] = {Hand7Gesture::NoGesture, ActionType::Click, MouseButton::Left, 0.0, 0.0, 0.0, s.post_hold_seconds};
    rows_[static_cast<std::size_t>(Hand7Gesture::Palm)]      = {Hand7Gesture::Palm, ActionType::Pause, MouseButton::Left, s.palm_onset_seconds, s.palm_release_seconds, s.lookback_palm_seconds, s.post_hold_seconds};
    rows_[static_cast<std::size_t>(Hand7Gesture::Fist)]      = {Hand7Gesture::Fist, ActionType::ButtonDown, MouseButton::Left, s.fist_onset_seconds, s.fist_release_seconds, s.lookback_fist_seconds, s.post_hold_seconds};
    rows_[static_cast<std::size_t>(Hand7Gesture::Dislike)]   = {Hand7Gesture::Dislike, ActionType::ScrollDown, MouseButton::Left, scroll_onset, s.scroll_release_seconds, s.lookback_scroll_seconds, s.post_hold_seconds};
    rows_[static_cast<std::size_t>(Hand7Gesture::Like)]      = {Hand7Gesture::Like, ActionType::ScrollUp, MouseButton::Left, scroll_onset, s.scroll_release_seconds, s.lookback_scroll_seconds, s.post_hold_seconds};
    rows_[static_cast<std::size_t>(Hand7Gesture::Peace)]     = {Hand7Gesture::Peace, ActionType::Click, MouseButton::Right, peace_onset, s.peace_release_seconds, s.lookback_peace_seconds, s.post_hold_seconds};
    rows_[static_cast<std::size_t>(Hand7Gesture::One)]       = {Hand7Gesture::One, ActionType::Click, MouseButton::Left, 0.0, 0.0, 0.0, s.post_hold_seconds};
}

double Hand7GestureInterpreter::lookback_seconds(Hand7Gesture gesture) const noexcept {
    const int i = static_cast<int>(gesture);
    if (i < 0 || i >= kMaxStates) return settings_.lookback_fist_seconds;
    return rows_[static_cast<std::size_t>(i)].lookback_seconds;
}

ActionList Hand7GestureInterpreter::update(Hand7Gesture raw, double timestamp_seconds) noexcept {
    ActionList actions;
    const double t = timestamp_seconds;
    const int r = static_cast<int>(raw);
    if (r < 0 || r >= kMaxStates) return actions;
    const double glitch = settings_.glitch_tolerance_seconds;

    if (!has_history_ || t - candidate_last_seen_ > settings_.max_gap_seconds) {
        has_history_ = true;
        candidate_ = r;
        candidate_since_ = t;
        candidate_last_seen_ = t;
        state_started_ = t;
    } else if (r == candidate_) {
        candidate_last_seen_ = t;
    } else if (t - candidate_last_seen_ > glitch) {
        candidate_ = r;
        candidate_since_ = t;
        state_started_ = t;
        candidate_last_seen_ = t;
    }

    // Small glitch filter only: the policy upstream already debounced N frames,
    // and the row's onset_seconds is applied once by the raw onset timers below.
    const double required = candidate_ == 0 ? 0.0 : glitch;
    if (candidate_ != confirmed_ && candidate_last_seen_ - candidate_since_ >= required) {
        confirmed_ = candidate_;
    }

    // Glitch-filtered raw onset timers (policy already applied N-frame debounce).
    const bool is_fist = r == static_cast<int>(Hand7Gesture::Fist);
    if (is_fist) {
        if (fist_since_ < 0.0) fist_since_ = t;
        fist_last_seen_ = t;
        not_fist_since_ = -1.0;
    } else if (fist_since_ >= 0.0 && t - fist_last_seen_ > glitch) {
        fist_since_ = -1.0;
        max_hold_fired_ = false; // new fist episode after releasing the old one
        if (not_fist_since_ < 0.0) not_fist_since_ = t;
    } else if (!is_fist && not_fist_since_ < 0.0 && fist_since_ < 0.0) {
        not_fist_since_ = t;
    }
    if (fist_suppressed_ && !is_fist && not_fist_since_ >= 0.0 && t - not_fist_since_ > glitch) {
        fist_suppressed_ = false; // the fist has clearly ended: a new fist may press again
    }

    const auto& fist_row = rows_[static_cast<std::size_t>(Hand7Gesture::Fist)];
    if (!button_down_ && !max_hold_fired_ && !fist_suppressed_ && fist_since_ >= 0.0 &&
        t - fist_since_ >= fist_row.onset_seconds && confirmed_ == static_cast<int>(Hand7Gesture::Fist)) {
        actions.push({ActionType::ButtonDown, fist_row.button});
        button_down_ = true;
        button_since_ = t;
    }
    if (button_down_) {
        const bool watchdog = t - button_since_ >= settings_.max_hold_seconds;
        const bool released = not_fist_since_ >= 0.0 &&
                              t - not_fist_since_ >= fist_row.release_seconds;
        if (watchdog || released) {
            actions.push({ActionType::ButtonUp, fist_row.button});
            button_down_ = false;
            not_fist_since_ = -1.0;
            if (watchdog) max_hold_fired_ = true;
        }
    }

    // Palm pause-only: emit Pause once on confirmed onset; never resume.
    const bool is_palm = r == static_cast<int>(Hand7Gesture::Palm);
    if (is_palm) {
        if (palm_since_ < 0.0) palm_since_ = t;
        palm_last_seen_ = t;
    } else if (palm_since_ >= 0.0 && t - palm_last_seen_ > glitch) {
        palm_since_ = -1.0;
        palm_fired_ = false; // palm ended: a future palm is a new episode
    }
    const auto& palm_row = rows_[static_cast<std::size_t>(Hand7Gesture::Palm)];
    if (!palm_fired_ && confirmed_ == static_cast<int>(Hand7Gesture::Palm) && palm_since_ >= 0.0 &&
        t - palm_since_ >= palm_row.onset_seconds && palm_row.onset_seconds > 0.0) {
        actions.push({ActionType::Pause, MouseButton::Left});
        palm_fired_ = true; // one-shot; stopping palm cannot resume
    }

    // Peace: one-shot right click, refractory, must release before re-firing.
    const bool is_peace = r == static_cast<int>(Hand7Gesture::Peace);
    if (is_peace) {
        if (peace_since_ < 0.0) peace_since_ = t;
        peace_last_seen_ = t;
    } else if (peace_since_ >= 0.0 && t - peace_last_seen_ > glitch) {
        peace_since_ = -1.0;
        peace_fired_ = false; // released: allow a future episode (subject to refractory)
    }
    const auto& peace_row = rows_[static_cast<std::size_t>(Hand7Gesture::Peace)];
    const bool peace_refractory_ok =
        (peace_last_fire_ < 0.0) || (t - peace_last_fire_ >= settings_.peace_refractory_seconds);
    if (!peace_fired_ && peace_refractory_ok &&
        confirmed_ == static_cast<int>(Hand7Gesture::Peace) && peace_since_ >= 0.0 &&
        t - peace_since_ >= peace_row.onset_seconds && peace_row.onset_seconds > 0.0) {
        actions.push({ActionType::Click, peace_row.button});
        peace_fired_ = true;
        peace_last_fire_ = t;
    }

    // Like / Dislike: rate-limited scroll while held.
    const bool is_like = r == static_cast<int>(Hand7Gesture::Like);
    const bool is_dislike = r == static_cast<int>(Hand7Gesture::Dislike);
    const int want_scroll_dir = is_like ? 1 : (is_dislike ? -1 : 0);
    if (want_scroll_dir != 0) {
        if (scroll_since_ < 0.0 || scroll_dir_ != want_scroll_dir) {
            scroll_since_ = t;
            last_scroll_at_ = -1.0;
            scroll_dir_ = want_scroll_dir;
        }
        scroll_last_seen_ = t;
    } else if (scroll_since_ >= 0.0 && t - scroll_last_seen_ > glitch) {
        scroll_since_ = -1.0;
        scroll_dir_ = 0;
        last_scroll_at_ = -1.0;
    }
    if (scroll_dir_ != 0 && scroll_since_ >= 0.0 && confirmed_ == static_cast<int>((scroll_dir_ == 1) ? Hand7Gesture::Like : Hand7Gesture::Dislike)) {
        const auto& row = rows_[static_cast<std::size_t>((scroll_dir_ == 1) ? Hand7Gesture::Like : Hand7Gesture::Dislike)];
        if (t - scroll_since_ >= row.onset_seconds && row.onset_seconds > 0.0) {
            const double period = settings_.scroll_period_seconds > 0.0 ? settings_.scroll_period_seconds : 0.25;
            if (last_scroll_at_ < 0.0 || t - last_scroll_at_ >= period) {
                actions.push({scroll_dir_ == 1 ? ActionType::ScrollUp : ActionType::ScrollDown, MouseButton::Left});
                last_scroll_at_ = t;
            }
        }
    }
    return actions;
}

void Hand7GestureInterpreter::reset() noexcept {
    confirmed_ = 0; candidate_ = 0; candidate_since_ = 0.0; candidate_last_seen_ = 0.0;
    has_history_ = false; state_started_ = 0.0;
    fist_since_ = -1.0; fist_last_seen_ = -1.0; palm_since_ = -1.0; palm_last_seen_ = -1.0;
    not_fist_since_ = -1.0; button_since_ = -1.0; button_down_ = false; max_hold_fired_ = false;
    fist_suppressed_ = false;
    palm_fired_ = false;
    peace_since_ = -1.0; peace_last_seen_ = -1.0; peace_last_fire_ = -1.0; peace_fired_ = false;
    scroll_since_ = -1.0; scroll_last_seen_ = -1.0; last_scroll_at_ = -1.0; scroll_dir_ = 0;
}

void Hand7GestureInterpreter::force_release() noexcept {
    if (button_down_ || fist_since_ >= 0.0) {
        fist_suppressed_ = true; // a still-held fist must end before it can press again
    }
    button_down_ = false;
    not_fist_since_ = -1.0;
    fist_since_ = -1.0;
    button_since_ = -1.0;
    max_hold_fired_ = false;
    palm_fired_ = false;
    palm_since_ = -1.0;
    peace_since_ = -1.0;
    peace_last_seen_ = -1.0;
    peace_fired_ = false;
    scroll_since_ = -1.0;
    scroll_last_seen_ = -1.0;
    last_scroll_at_ = -1.0;
    scroll_dir_ = 0;
}

void Hand7GestureInterpreter::assume(Hand7Gesture gesture) noexcept {
    reset();
    confirmed_ = static_cast<int>(gesture);
}

} // namespace osi
