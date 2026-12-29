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

// ---------------------------------------------------------------- 7-class hand model

namespace {

constexpr double kQuietSeconds = 0.5;
constexpr double kRounding = 1e-9; // sums of frame times

bool lasted(double seconds, double required) noexcept { return seconds + kRounding >= required; }

} // namespace

ActionList Hand7Interpreter::update(Hand7Class seen, TrackerState tracking, bool allowed, double t) noexcept {
    ActionList actions;
    const bool was_aiming = aiming_;
    aiming_ = released_ = let_go_ = palm_clicked_ = max_hold_fired_ = false;

    const double elapsed = t - last_time_;
    const bool stalled = has_time_ && (elapsed > max_gap_seconds_ || elapsed < 0.0);
    has_time_ = true;
    last_time_ = t;
    if (stalled || tracking == TrackerState::Lost) {
        if (down_) {
            release(actions, t);
        }
        lose_hand();
        if (tracking == TrackerState::Lost) {
            return actions;
        }
    }

    if (tracking == TrackerState::Tracked) {
        const bool counts = fresh_ && !stalled;
        if (!present_) {
            present_ = true;
            acquired_at_ = t;
        }
        if (seen != class_) {
            class_ = seen;
            class_seconds_ = 0.0;
        } else if (counts) {
            class_seconds_ += elapsed;
        }
        if (class_ == Hand7Class::Fist) {
            away_seconds_ = -1.0;
        } else {
            away_seconds_ = away_seconds_ < 0.0 ? 0.0 : away_seconds_ + (counts ? elapsed : 0.0);
        }
        rearm(palm_, Hand7Class::Palm);
        rearm(fist_, Hand7Class::Fist);
        rearm(peace_, Hand7Class::Peace);
    }
    fresh_ = tracking == TrackerState::Tracked;

    if (!allowed) {
        suspend();
        return actions;
    }
    if (down_ && lasted(t - down_since_, settings_.max_hold_seconds)) {
        release(actions, t);
        fist_.disarm(kQuietSeconds);
        max_hold_fired_ = true;
    } else if (fresh_ && down_ && class_ != Hand7Class::Fist && lasted(away_seconds_, settings_.fist_release_seconds)) {
        release(actions, t);
        let_go_ = true;
    } else if (fresh_ && !down_ && !released_) { // never on the frame that lets go
        act(actions, t);
    } else if (!fresh_) { // a dropout does not move the cursor away from what is about to be clicked
        aiming_ = was_aiming && (class_ != Hand7Class::Palm || palm_.ready) && (class_ != Hand7Class::Peace || peace_.ready);
    }
    return actions;
}

void Hand7Interpreter::act(ActionList& actions, double t) noexcept {
    switch (class_) {
    case Hand7Class::Fist:
        if (fist_.ready && lasted(class_seconds_, settings_.fist_onset_seconds)) {
            down_ = true;
            down_since_ = t;
            actions.push({ActionType::ButtonDown, MouseButton::Left});
        }
        break;
    case Hand7Class::Palm:
        if (!lasted(t - last_release_, settings_.palm_post_fist_lockout_seconds)) {
            palm_.disarm(kQuietSeconds); // the hand opened to end a drag, and may stay open: that is no click later either
        } else if (!lasted(t - acquired_at_, settings_.palm_reacquire_guard_seconds)) {
            class_seconds_ = 0.0;
        } else if (palm_clicks_ && palm_.ready) {
            aiming_ = true;
            if (lasted(class_seconds_, settings_.palm_onset_seconds) &&
                lasted(t - last_palm_, settings_.palm_refractory_seconds)) {
                actions.push({ActionType::Click, MouseButton::Left});
                palm_.disarm(kQuietSeconds);
                last_palm_ = t;
                palm_clicked_ = true;
            }
        }
        break;
    case Hand7Class::Peace:
        if (settings_.peace_right_click && peace_.ready) {
            aiming_ = true;
            if (lasted(class_seconds_, settings_.peace_onset_seconds) &&
                lasted(t - last_peace_, settings_.peace_refractory_seconds)) {
                actions.push({ActionType::Click, MouseButton::Right});
                peace_.disarm(settings_.peace_release_seconds);
                last_peace_ = t;
            }
        }
        break;
    case Hand7Class::Like:
    case Hand7Class::Dislike:
        if (settings_.like_dislike_scroll) {
            aiming_ = true;
            if (lasted(class_seconds_, settings_.scroll_onset_seconds) &&
                lasted(t - last_scroll_, settings_.scroll_period_seconds)) {
                actions.push({class_ == Hand7Class::Like ? ActionType::ScrollUp : ActionType::ScrollDown, MouseButton::Left});
                last_scroll_ = t;
            }
        }
        break;
    case Hand7Class::None:
    case Hand7Class::One:
        break;
    }
}

void Hand7Interpreter::rearm(Arm& arm, Hand7Class own) const noexcept {
    if (!arm.ready && class_ != own && (class_ != Hand7Class::None || lasted(class_seconds_, arm.quiet_seconds))) {
        arm.ready = true;
    }
}

void Hand7Interpreter::release(ActionList& actions, double t) noexcept {
    actions.push({ActionType::ButtonUp, MouseButton::Left});
    down_ = false;
    released_ = true;
    last_release_ = t;
    if (class_ == Hand7Class::Fist) {
        fist_.disarm(kQuietSeconds); // it did not end by opening the hand
    }
}

void Hand7Interpreter::lose_hand() noexcept {
    palm_.disarm(kQuietSeconds);
    peace_.disarm(kQuietSeconds);
    class_ = Hand7Class::None;
    class_seconds_ = 0.0;
    away_seconds_ = 0.0;
    present_ = false;
    fresh_ = false;
}

void Hand7Interpreter::suspend() noexcept {
    if (down_) {
        down_ = false;
        last_release_ = last_time_;
        fist_.disarm(kQuietSeconds);
    }
    if (class_ == Hand7Class::Fist) {
        fist_.disarm(kQuietSeconds);
    }
    if (class_ == Hand7Class::Palm) {
        palm_.disarm(kQuietSeconds);
    }
    if (class_ == Hand7Class::Peace) {
        peace_.disarm(kQuietSeconds);
    }
    if (class_ != Hand7Class::None) {
        class_seconds_ = 0.0;
    }
    aiming_ = false;
}

void Hand7Interpreter::abort() noexcept {
    suspend();
    lose_hand();
    aiming_ = released_ = let_go_ = palm_clicked_ = max_hold_fired_ = false;
}

void Hand7Interpreter::continue_from(const Hand7Interpreter& other) noexcept {
    const Hand7Interpreter fresh = *this;
    *this = other;
    settings_ = fresh.settings_;
    palm_clicks_ = fresh.palm_clicks_;
    max_gap_seconds_ = fresh.max_gap_seconds_;
    suspend();
}

bool Hand7Interpreter::fist_active() const noexcept {
    return down_ || released_ || (class_ == Hand7Class::Fist && fist_.ready);
}

} // namespace osi
