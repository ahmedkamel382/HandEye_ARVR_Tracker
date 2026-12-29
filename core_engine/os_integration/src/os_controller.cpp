#include "os_integration/os_controller.hpp"

#include <cmath>
#include <stdexcept>

namespace osi {
namespace {

// How long a drop may wait for a refused move. Short, because the button
// stays down meanwhile; after it, the button is released where the cursor is.
constexpr double kDropWaitSeconds = 0.30;

const Settings& checked(const Settings& settings) {
    const auto problems = validate(settings);
    if (!problems.empty()) {
        throw std::invalid_argument("Invalid OS integration settings: " + problems.front());
    }
    return settings;
}

CursorLock::Params hand_lock_params(const Settings& s) noexcept {
    return {s.stabilization.anchor_lookback_seconds, s.stabilization.post_click_hold_seconds,
            s.stabilization.drag_threshold_px};
}

CursorLock::Params fist_lock_params(const Settings& s) noexcept {
    return {s.hand7.fist_lookback_seconds, s.stabilization.post_click_hold_seconds, s.stabilization.drag_threshold_px,
            s.hand7.fist_lookback_seconds};
}

CursorLock::Params aim_lock_params(const Settings& s) noexcept {
    return {s.hand7.palm_lookback_seconds, s.hand7.palm_post_click_hold_seconds, 0.0};
}

Hand7Interpreter hand7_for(const Settings& s) noexcept {
    return Hand7Interpreter(s.hand7, palm_clicks(s), s.gestures.max_gap_seconds);
}

HandModel chosen_model(const Settings& s) noexcept {
    switch (s.hand7.hand_model) {
    case HandModelChoice::Hand7: return HandModel::Hand7;
    case HandModelChoice::ThreeClass: return HandModel::ThreeClass;
    case HandModelChoice::Auto: break;
    }
    return HandModel::Unknown;
}

// Gaze never escapes a lock by moving: during a wink the iris ratio is
// meaningless, so any apparent movement is noise.
CursorLock::Params gaze_lock_params(const Settings& s) noexcept {
    return {s.stabilization.gaze_lookback_seconds, s.stabilization.post_click_hold_seconds, 0.0};
}

std::optional<NormalizedPoint> usable(const std::optional<NormalizedPoint>& point) noexcept {
    if (point && is_normalized(*point)) {
        return point;
    }
    return std::nullopt;
}

// A LOST sample never moves the cursor, whatever point it still carries. A HELD sample keeps its (cached) point.
std::optional<NormalizedPoint> usable(const TrackerSample& sample) noexcept {
    if (sample.tracking == TrackerState::Lost) {
        return std::nullopt;
    }
    return usable(sample.point);
}

std::size_t index(MouseButton button) noexcept {
    return static_cast<std::size_t>(button);
}

} // namespace

OsController::OsController(const Settings& settings, const ScreenGeometry& geometry,
                           IInputSink& sink)
    : settings_(checked(settings)),
      mapper_(geometry),
      sink_(sink),
      gestures_(settings.gestures),
      hand7_(hand7_for(settings)),
      model_(chosen_model(settings)),
      selector_(settings.mapping.cursor_source, settings.mapping.source_switch_seconds),
      hand_lock_(hand_lock_params(settings)),
      fist_lock_(fist_lock_params(settings)),
      aim_lock_(aim_lock_params(settings)),
      gaze_lock_(gaze_lock_params(settings)),
      gaze_steady_(settings.stabilization.gaze_steady_px) {}

OsController::~OsController() {
    // Best effort: a refused release gets a few more chances before we go.
    for (int attempt = 0; attempt < 3 && !release_all_buttons(); ++attempt) {
    }
}

FrameReport OsController::update(const FramePayload& frame) noexcept {
    FrameReport report;
    // Releasing a stuck button is always allowed, even while paused or inhibited.
    retry_pending_releases();
    const double t = frame.timestamp_seconds;
    if (!std::isfinite(t) || (has_timestamp_ && t <= last_timestamp_)) {
        report.status = FrameStatus::RejectedTimestamp;
        report.source = selector_.current();
        report.cursor = last_cursor_;
        report.active = active_;
        report.inhibited = inhibited_;
        report.release_pending = release_pending();
        report.hand_model = model_;
        report.confirmed_hand7 = hand7_.confirmed();
        return report;
    }
    has_timestamp_ = true;
    last_timestamp_ = t;

    // States are trusted even when DSP dropped the point this frame: the
    // Python trackers already report Neutral whenever they lose the target.
    const std::int32_t hand_state = frame.hand.state;
    if (model_ == HandModel::Unknown && frame.hand.tracking == TrackerState::Tracked) {
        if (hand_state == 1 || hand_state == 2) {
            model_ = HandModel::ThreeClass;
        } else if (hand_state != 0 && hand7_from_wire(hand_state)) {
            model_ = HandModel::Hand7;
        }
    }
    HandGesture hand_raw = HandGesture::Neutral;
    if (model_ == HandModel::Hand7) {
        // read below
    } else if (const auto gesture = hand_gesture_from_int(hand_state)) {
        hand_raw = *gesture;
    } else {
        ++report.unknown_states;
    }
    EyeState eye_raw = EyeState::Neutral;
    if (const auto eye = eye_state_from_int(frame.gaze.state)) {
        eye_raw = *eye;
    } else {
        ++report.unknown_states;
    }
    // A HELD hand sample repeats the last observation. It keeps the cursor where it was and keeps a gesture that is
    // already confirmed (a drag survives a short dropout), but it is no new evidence: it cannot start or confirm a
    // gesture (a stale pinch must not click). So the debouncer is fed what it already confirmed, nothing more.
    const bool hand_held = frame.hand.tracking == TrackerState::Held;
    if (hand_held) {
        hand_raw = gestures_.confirmed_hand();
    }
    const bool calibrating = eye_raw == EyeState::Calibrating;
    report.gaze_calibrating = calibrating;

    const auto hand_point = usable(frame.hand);
    ActionList actions;
    if (model_ != HandModel::ThreeClass) {
        const auto seen = hand7_from_wire(hand_state);
        if (seen || frame.hand.tracking != TrackerState::Tracked) {
            // Without a position there is nothing to click on: as good as lost.
            const TrackerState tracking = hand_point ? frame.hand.tracking : TrackerState::Lost;
            actions = hand7_.update(seen.value_or(Hand7Class::None), tracking, can_output(), t);
        } else if (model_ == HandModel::Hand7) {
            // Not a state this model can send: no action may come from it, and none may stay unfinished.
            ++report.unknown_states;
            report.hand7_state_mismatch = true;
            hand7_.abort();
            if (!release_all_buttons()) {
                report.injection_failed = true;
            }
        }
        report.hand7_max_hold_fired = hand7_.max_hold_fired();
    }
    for (const Action& action : gestures_.update(hand_raw, eye_raw, t)) {
        actions.push(action);
    }

    // Map both channels every frame so each keeps its own history.
    const auto gaze_point = usable(frame.gaze);
    report.hand_held = hand_held && hand_point.has_value();
    std::optional<PixelPoint> hand_live;
    if (hand_point) {
        hand_live = mapper_.map(settings_.mapping.hand_region, *hand_point);
    }
    std::optional<PixelPoint> gaze_live;
    if (gaze_point && !calibrating) { // gaze_intent.py: -1 means "hold the cursor"
        if (t - last_gaze_ > settings_.gestures.max_gap_seconds) {
            gaze_steady_.reset(); // the face was away; after a missed frame or two the cursor stays where it rests
        }
        last_gaze_ = t;
        gaze_live = gaze_steady_.update(mapper_.map(settings_.mapping.gaze_region, *gaze_point),
                                        mapper_.geometry().target);
    }

    const CursorSource source =
        selector_.update(hand_live.has_value(), gaze_live.has_value(), t);
    const bool pinch_held = gestures_.confirmed_hand() == HandGesture::Pinch;
    auto hand_out = hand_lock_.update(hand_live, hand_raw != HandGesture::Neutral, pinch_held, t);
    if (model_ != HandModel::ThreeClass) {
        const auto fist_out =
            fist_lock_.update(hand_live, hand7_.fist_active(), hand7_.button_down(), t, hand7_.letting_go());
        const auto aim_out = aim_lock_.update(hand_live, hand7_.click_or_scroll_active(), false, t);
        hand_out = fist_lock_.locked() ? fist_out : aim_out;
    }
    const bool eye_gesture = eye_raw != EyeState::Neutral && !calibrating;
    const auto gaze_out = gaze_lock_.update(gaze_live, eye_gesture, false, t);

    std::optional<PixelPoint> cursor;
    if (source == CursorSource::Hand) {
        cursor = hand_out;
    } else if (source == CursorSource::Gaze) {
        cursor = gaze_out;
    }
    if (cursor) {
        cursor = mapper_.clamp(*cursor);
        last_cursor_ = cursor;
    }
    report.source = source;
    report.cursor = last_cursor_;

    // Safety policy: a gesture may pause control, but only an explicit command (hotkey, menu, Activate) resumes it.
    // So a pause gesture acts only while control is on, and never while inhibited.
    for (const Action& action : actions) {
        if (action.type == ActionType::TogglePause && active_ && !inhibited_) {
            set_active(false);
            report.pause_toggled = true;
        }
    }

    if (can_output()) {
        // A refused move stays owed until Windows accepts it, also after the
        // tracking point is lost.
        const std::optional<PixelPoint> target =
            drop_ ? std::optional<PixelPoint>(drop_->target) : (cursor ? cursor : refused_target_);
        bool on_target = true;
        if (target && target != last_sent_) {
            // Only an accepted move counts as sent: a refused one is retried on
            // the next frame, also when the target pixel has not changed.
            if (sink_.move_to(*target, mapper_.to_absolute(*target))) {
                report.moved = true;
                last_sent_ = target;
            } else {
                report.injection_failed = true;
                on_target = false;
            }
        }
        if (on_target) {
            refused_target_.reset();
        } else {
            refused_target_ = target;
        }
        if (drop_ && (on_target || t >= drop_->deadline)) {
            const MouseButton button = drop_->button;
            if (release(button)) { // also clears drop_
                report.executed.push({ActionType::ButtonUp, button});
            } else {
                report.injection_failed = true;
            }
        }
        if (cursor && cursor != target) {
            on_target = false; // this frame's move went to the drop, not to where the user aims now
        }
        for (const Action& action : actions) {
            if (action.type == ActionType::TogglePause) {
                continue;
            }
            if (!clicks_enabled_) {
                continue;
            }
            // The cursor is not where the user aimed: a press would land on
            // whatever is under its old position, and so would a drop.
            if (!on_target) {
                if (action.type != ActionType::ButtonUp) {
                    continue;
                }
                const std::size_t i = index(action.button);
                if (target && held_[i] && !release_pending_[i]) {
                    if (!drop_) {
                        drop_ = PendingDrop{action.button, *target, t + kDropWaitSeconds};
                    }
                    continue;
                }
            }
            switch (execute(action)) {
            case Outcome::Sent:
                report.executed.push(action);
                report.palm_clicked = report.palm_clicked || (hand7_.palm_clicked() && action.type == ActionType::Click &&
                                                              action.button == MouseButton::Left);
                break;
            case Outcome::Failed:
                report.injection_failed = true;
                break;
            case Outcome::Skipped:
                break;
            }
        }
    } else if (refused_target_ && cursor) {
        refused_target_ = cursor; // still owed, at the newest aim
    }
    report.active = active_;
    report.inhibited = inhibited_;
    report.release_pending = release_pending();
    report.hand_model = model_;
    report.confirmed_hand7 = hand7_.confirmed();
    return report;
}

// Redundant requests (pressing a held button, releasing a free one, clicking
// a button a pinch is holding) are skipped.
OsController::Outcome OsController::execute(const Action& action) noexcept {
    bool& held = held_[index(action.button)];
    switch (action.type) {
    case ActionType::ButtonDown:
        if (held) {
            return Outcome::Skipped;
        }
        // A refused press is not held, so no matching release will be sent.
        held = sink_.button(action.button, ButtonAction::Down);
        return held ? Outcome::Sent : Outcome::Failed;
    case ActionType::ButtonUp:
        if (!held) {
            return Outcome::Skipped;
        }
        return release(action.button) ? Outcome::Sent : Outcome::Failed;
    case ActionType::Click:
        if (held) {
            return Outcome::Skipped;
        }
        switch (sink_.click(action.button)) {
        case ClickResult::Clicked:
            return Outcome::Sent;
        case ClickResult::PressedOnly:
            // The press reached Windows, the release did not: the button is down.
            held = true;
            release_pending_[index(action.button)] = true;
            return Outcome::Failed;
        case ClickResult::Refused:
            break;
        }
        return Outcome::Failed;
    case ActionType::ScrollUp:
    case ActionType::ScrollDown:
        for (const bool down : held_) {
            if (down) {
                return Outcome::Skipped; // scrolling would drag along whatever the button holds
            }
        }
        return sink_.scroll(action.type == ActionType::ScrollUp ? settings_.hand7.scroll_wheel_delta
                                                                : -settings_.hand7.scroll_wheel_delta)
                   ? Outcome::Sent
                   : Outcome::Failed;
    case ActionType::TogglePause:
        break;
    }
    return Outcome::Skipped;
}

void OsController::set_active(bool active) noexcept {
    if (active_ == active) {
        return;
    }
    active_ = active;
    if (!can_output()) {
        hand7_.suspend();
        release_all_buttons();
    }
    last_sent_.reset(); // resend the position on resume
}

void OsController::set_inhibited(bool inhibited) noexcept {
    if (inhibited_ == inhibited) {
        return;
    }
    inhibited_ = inhibited;
    if (inhibited) {
        refused_target_.reset(); // the real mouse or the wizard took over: nothing is owed
    }
    if (!can_output()) {
        hand7_.suspend();
        release_all_buttons();
    }
    last_sent_.reset();
}

void OsController::set_clicks_enabled(bool enabled) noexcept {
    if (clicks_enabled_ == enabled) {
        return;
    }
    clicks_enabled_ = enabled;
    if (!clicks_enabled_) {
        release_all_buttons();
    }
}

// The button counts as released only once Windows accepts the button-up.
// Until then it stays held (so no new press is sent) and is retried.
bool OsController::release(MouseButton button) noexcept {
    const std::size_t i = index(button);
    if (drop_ && drop_->button == button) {
        drop_.reset(); // whoever releases the button ends the wait
    }
    if (sink_.button(button, ButtonAction::Up)) {
        held_[i] = false;
        release_pending_[i] = false;
        return true;
    }
    release_pending_[i] = true;
    return false;
}

bool OsController::release_all_buttons() noexcept {
    bool all_released = true;
    for (std::size_t i = 0; i < held_.size(); ++i) {
        if (held_[i] && !release(static_cast<MouseButton>(i))) {
            all_released = false;
        }
    }
    return all_released;
}

bool OsController::retry_pending_releases() noexcept {
    bool none_left = true;
    for (std::size_t i = 0; i < held_.size(); ++i) {
        if (release_pending_[i] && held_[i] && !release(static_cast<MouseButton>(i))) {
            none_left = false;
        }
    }
    return none_left;
}

bool OsController::release_pending() const noexcept {
    for (std::size_t i = 0; i < held_.size(); ++i) {
        if (release_pending_[i] && held_[i]) {
            return true;
        }
    }
    return false;
}

bool OsController::button_held(MouseButton button) const noexcept {
    return held_[index(button)];
}

void OsController::apply_settings(const Settings& settings) {
    checked(settings);
    release_all_buttons();
    settings_ = settings;
    // A wink or fist that clicked something which changes a setting is still going on: it must not click again.
    GestureInterpreter gestures(settings.gestures);
    gestures.continue_from(gestures_);
    Hand7Interpreter hand7 = hand7_for(settings);
    hand7.continue_from(hand7_);
    if (settings.hand7.hand_model != HandModelChoice::Auto) {
        model_ = chosen_model(settings);
    }
    selector_ = SourceSelector(settings.mapping.cursor_source, settings.mapping.source_switch_seconds);
    hand_lock_ = CursorLock(hand_lock_params(settings));
    fist_lock_ = CursorLock(fist_lock_params(settings));
    aim_lock_ = CursorLock(aim_lock_params(settings));
    gaze_lock_ = CursorLock(gaze_lock_params(settings));
    gaze_steady_ = SteadyZone(settings.stabilization.gaze_steady_px);
    reset_tracking_state();
    gestures_ = gestures;
    hand7_ = hand7;
}

void OsController::set_screen_geometry(const ScreenGeometry& geometry) {
    ScreenMapper mapper(geometry);
    release_all_buttons();
    mapper_ = mapper;
    if (refused_target_) {
        refused_target_ = mapper_.clamp(*refused_target_);
    }
    reset_tracking_state();
}

void OsController::reset_tracking_state() noexcept {
    gestures_.reset();
    selector_.reset();
    hand7_.suspend();
    hand_lock_.reset();
    fist_lock_.reset();
    aim_lock_.reset();
    gaze_lock_.reset();
    gaze_steady_.reset();
    last_sent_.reset();
    last_cursor_.reset();
}

} // namespace osi
