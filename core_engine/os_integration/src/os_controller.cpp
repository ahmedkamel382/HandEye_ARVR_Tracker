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
    const double lookback = s.gestures.hand_model == HandModel::SevenClass
                                ? s.gestures.hand7.lookback_fist_seconds
                                : s.stabilization.anchor_lookback_seconds;
    const double post = s.gestures.hand_model == HandModel::SevenClass
                            ? s.gestures.hand7.post_hold_seconds
                            : s.stabilization.post_click_hold_seconds;
    return {lookback, post, s.stabilization.drag_threshold_px};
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
      hand7_(settings.gestures.hand7),
      hand7_palm_lock_({settings.gestures.hand7.lookback_palm_seconds,
                        settings.gestures.hand7.post_hold_seconds,
                        settings.stabilization.drag_threshold_px}),
      selector_(settings.mapping.cursor_source, settings.mapping.source_switch_seconds),
      hand_lock_(hand_lock_params(settings)),
      gaze_lock_(gaze_lock_params(settings)),
      gaze_steady_(settings.stabilization.gaze_steady_px) {}

OsController::~OsController() {
    hand7_.force_release();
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
        return report;
    }
    has_timestamp_ = true;
    last_timestamp_ = t;

    // States are trusted even when DSP dropped the point this frame: the
    // Python trackers already report Neutral whenever they lose the target.
    const bool seven = settings_.gestures.hand_model == HandModel::SevenClass;
    Hand7Gesture h7_raw = Hand7Gesture::NoGesture;
    HandGesture hand_raw = HandGesture::Neutral;
    if (seven) {
        if (const auto g = hand7_gesture_from_int(frame.hand.state)) {
            h7_raw = *g;
        } else {
            ++report.unknown_states;
            // Fail-closed: legacy 0..2 (v1.0.0 core) and raw 0..6 ids are never
            // interpreted as 7-class gestures (legacy 1 = Pinch != palm).
            if (hand7_wire::is_legacy_or_raw(frame.hand.state)) {
                report.hand7_state_mismatch = true;
            }
        }
    } else {
        if (const auto gesture = hand_gesture_from_int(frame.hand.state)) {
            hand_raw = *gesture;
        } else {
            ++report.unknown_states;
            // A new core's 100..106 states must not look like Pinch/Fist to an old OS layer.
            if (frame.hand.state >= hand7_wire::kStateBase &&
                frame.hand.state < hand7_wire::kStateBase + hand7_wire::kClassCount) {
                report.hand7_state_mismatch = true;
            }
        }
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
        h7_raw = hand7_.confirmed();
    }
    const bool calibrating = eye_raw == EyeState::Calibrating;
    report.gaze_calibrating = calibrating;

    ActionList actions;
    if (seven) {
        if (frame.hand.tracking == TrackerState::Lost) {
            // Fail-closed on hand loss: no hand gesture action (no click, scroll,
            // pause, press) is produced from a lost hand. State and partial
            // evidence are dropped; the next tracked frame starts a new episode.
            hand7_.force_release();
        } else {
            actions = hand7_.update(h7_raw, t);
        }
        const ActionList eye_actions = gestures_.update(HandGesture::Neutral, eye_raw, t);
        for (const Action& a : eye_actions) actions.push(a);
        report.hand7_max_hold_fired = hand7_.max_hold_fired();
        if (frame.hand.tracking == TrackerState::Lost ||
            report.hand7_max_hold_fired) {
            // Lost: release whatever is held. Watchdog: the interpreter already
            // emitted ButtonUp and latches the release until the fist ends so a
            // held fist cannot re-press.
            release_all_buttons();
        }
    } else {
        actions = gestures_.update(hand_raw, eye_raw, t);
    }
    if (report.hand7_state_mismatch) {
        // Fail-closed handshake mismatch: allow only safety releases, never
        // ButtonDown/Click/Pause from a core running a different gesture model.
        ActionList safe;
        for (std::size_t i = 0; i < actions.size(); ++i) {
            if (actions[i].type == ActionType::ButtonUp) safe.push(actions[i]);
        }
        actions.clear();
        for (std::size_t i = 0; i < safe.size(); ++i) actions.push(safe[i]);
        hand7_.force_release();
    }

    // Map both channels every frame so each keeps its own history.
    const auto hand_point = usable(frame.hand);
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
    std::optional<PixelPoint> hand_out;
    if (seven) {
        // Cursor freezes for active gesture rows only: fist and palm are always
        // active; peace and like/dislike freeze only when their PR B switch is on
        // (an inert row must not affect cursor movement).
        const bool scroll_on = settings_.gestures.hand7.like_dislike_scroll;
        const bool peace_on = settings_.gestures.hand7.peace_right_click;
        const bool palm_frozen = is_palm_frozen(t);
        // Cursor freezes for active gesture rows only: fist is always active;
        // peace and like/dislike freeze only when their switch is on (an inert
        // row must not affect cursor movement). Palm freezes only for
        // palm_freeze_seconds after confirmation, then movement resumes.
        const bool freeze = (h7_raw == Hand7Gesture::Fist ||
                             (scroll_on && (h7_raw == Hand7Gesture::Dislike || h7_raw == Hand7Gesture::Like)) ||
                             (peace_on && h7_raw == Hand7Gesture::Peace) ||
                             (h7_raw == Hand7Gesture::Palm && palm_frozen));
        const bool button_held = hand7_.button_down();
        // Palm uses its own lock (PR A); other freeze gestures share hand_lock_.
        if (h7_raw == Hand7Gesture::Palm) {
            hand_out = hand7_palm_lock_.update(hand_live, freeze || button_held, button_held, t);
        } else {
            hand_out = hand_lock_.update(hand_live, freeze || button_held, button_held, t);
        }
    } else {
        hand_out = hand_lock_.update(hand_live, hand_raw != HandGesture::Neutral, pinch_held, t);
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

    // Safety policy: a gesture may pause control, but only an explicit command
    // (hotkey, menu, Activate) resumes it. So a pause gesture acts only while
    // control is on, and never while inhibited. Palm freeze is different: it
    // blocks movement for palm_freeze_seconds but keeps actions (click/scroll/
    // drag) working; movement resumes automatically when the freeze expires.
    for (const Action& action : actions) {
        if (action.type == ActionType::Pause && active_ && !inhibited_) {
            palm_freeze_until_ = t + settings_.gestures.hand7.palm_freeze_seconds;
            report.pause_toggled = true;
            report.palm_paused = true;
            release_all_buttons();
            hand7_.force_release();
        } else if (action.type == ActionType::TogglePause && active_ && !inhibited_) {
            set_active(false);
            report.pause_toggled = true;
        }
    }

    // When a palm freeze expires, resend the cursor position on the next frame.
    const bool palm_frozen_now = is_palm_frozen(t);
    if (palm_freeze_until_ >= 0.0 && t >= palm_freeze_until_) {
        palm_freeze_until_ = -1.0;
        last_sent_.reset();
    }
    const bool palm_frozen = palm_frozen_now;

    if (can_output()) {
        // A refused move stays owed until Windows accepts it, also after the
        // tracking point is lost.
        const std::optional<PixelPoint> target =
            drop_ ? std::optional<PixelPoint>(drop_->target) : (cursor ? cursor : refused_target_);
        bool on_target = true;
        if (!palm_frozen) {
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
        } else {
            // Palm freeze: no cursor movement. Keep owed target; allow actions.
            if (refused_target_ && cursor) {
                refused_target_ = cursor;
            }
            on_target = true;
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
            // Scroll is not position-dependent, so it is allowed.
            if (!on_target) {
                const bool scroll = (action.type == ActionType::ScrollUp ||
                                     action.type == ActionType::ScrollDown);
                if (action.type != ActionType::ButtonUp && !scroll) {
                    continue;
                }
                if (action.type == ActionType::ButtonUp) {
                    const std::size_t i = index(action.button);
                    if (target && held_[i] && !release_pending_[i]) {
                        if (!drop_) {
                            drop_ = PendingDrop{action.button, *target, t + kDropWaitSeconds};
                        }
                        continue;
                    }
                }
            }
            switch (execute(action)) {
            case Outcome::Sent:
                report.executed.push(action);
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
        sink_.held_buttons_changed(held_);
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
        return sink_.scroll(settings_.gestures.hand7.scroll_wheel_delta) ? Outcome::Sent : Outcome::Failed;
    case ActionType::ScrollDown:
        return sink_.scroll(-settings_.gestures.hand7.scroll_wheel_delta) ? Outcome::Sent : Outcome::Failed;
    case ActionType::TogglePause:
    case ActionType::Pause:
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
        release_all_buttons();
        hand7_.force_release();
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
        release_all_buttons();
        hand7_.force_release();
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
        hand7_.force_release();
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
        sink_.held_buttons_changed(held_);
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
    hand7_.force_release();
    settings_ = settings;
    // A wink or fist that clicked something which changes a setting is still going on: it must not click again.
    GestureInterpreter gestures(settings.gestures);
    gestures.continue_from(gestures_);
    hand7_ = Hand7GestureInterpreter(settings.gestures.hand7);
    selector_ = SourceSelector(settings.mapping.cursor_source, settings.mapping.source_switch_seconds);
    hand_lock_ = CursorLock(hand_lock_params(settings));
    gaze_lock_ = CursorLock(gaze_lock_params(settings));
    gaze_steady_ = SteadyZone(settings.stabilization.gaze_steady_px);
    reset_tracking_state();
    gestures_ = gestures;
}

void OsController::set_screen_geometry(const ScreenGeometry& geometry) {
    ScreenMapper mapper(geometry);
    release_all_buttons();
    hand7_.force_release();
    mapper_ = mapper;
    if (refused_target_) {
        refused_target_ = mapper_.clamp(*refused_target_);
    }
    reset_tracking_state();
}

void OsController::reset_tracking_state() noexcept {
    gestures_.reset();
    hand7_.force_release();
    selector_.reset();
    hand_lock_.reset();
    gaze_lock_.reset();
    gaze_steady_.reset();
    last_sent_.reset();
    last_cursor_.reset();
    palm_freeze_until_ = -1.0;
}

} // namespace osi
