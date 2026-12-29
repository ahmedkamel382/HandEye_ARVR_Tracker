// The 7-class hand model: what each gesture does to the mouse, and everything that must never happen.
// A recording sink stands in for Windows; the real mouse is never used.

#include "os_integration/os_controller.hpp"
#include "os_integration/settings.hpp"

#include <algorithm>
#include <cmath>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace osi_hand7_tests {
namespace {

using namespace osi;
using Class = Hand7Class;
using Kind = SinkEvent::Kind;

constexpr double kDt = 1.0 / 32.0;
const ScreenGeometry kScreen{{0, 0, 1920, 1080}, {0, 0, 1920, 1080}};

void require(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

Settings finger_only() {
    Settings s;
    s.mapping.hand_region = {0.0, 0.0, 1.0, 1.0};
    s.mapping.cursor_source = CursorSourceMode::HandOnly;
    return s;
}

std::int32_t wire(Class c) { return c == Class::None ? 0 : 100 + static_cast<std::int32_t>(c); }

struct Scene {
    explicit Scene(const Settings& settings = finger_only(), double frame_seconds = kDt)
        : controller(settings, kScreen, sink), dt(frame_seconds) {
        controller.set_active(true);
        show(Class::One, 0.5);
        sink.events.clear();
    }

    FrameReport frame(std::int32_t state, TrackerState tracking = TrackerState::Tracked) {
        FramePayload f;
        f.timestamp_seconds = t;
        f.hand.state = state;
        f.hand.tracking = tracking;
        if (tracking != TrackerState::Lost) {
            f.hand.point = at;
        }
        last = controller.update(f);
        palm_clicks += last.palm_clicked ? 1 : 0;
        max_holds += last.hand7_max_hold_fired ? 1 : 0;
        t += dt;
        return last;
    }
    void frames(std::int32_t state, int count, TrackerState tracking = TrackerState::Tracked) {
        for (int i = 0; i < count; ++i) {
            frame(state, tracking);
        }
    }
    void show(Class c, double seconds, TrackerState tracking = TrackerState::Tracked) {
        frames(wire(c), std::max(1, static_cast<int>(std::lround(seconds / dt))), tracking);
    }
    void lose(double seconds) { show(Class::None, seconds, TrackerState::Lost); }

    [[nodiscard]] int count(Kind kind, MouseButton button = MouseButton::Left) const {
        return static_cast<int>(std::count_if(sink.events.begin(), sink.events.end(),
                                              [&](const SinkEvent& e) { return e.kind == kind && e.button == button; }));
    }
    [[nodiscard]] int left_clicks() const { return count(Kind::Click); }
    [[nodiscard]] int right_clicks() const { return count(Kind::Click, MouseButton::Right); }
    [[nodiscard]] int scrolls() const { return count(Kind::Scroll); }
    [[nodiscard]] bool held() const { return controller.button_held(MouseButton::Left); }
    // Where the cursor was at the n-th event of this kind.
    [[nodiscard]] PixelPoint cursor_at(Kind kind, int n = 0) const {
        PixelPoint where = start;
        for (const SinkEvent& e : sink.events) {
            if (e.kind == Kind::Move) {
                where = e.pixel;
            } else if (e.kind == kind && n-- == 0) {
                return where;
            }
        }
        throw std::runtime_error("the event never happened");
    }

    RecordingInputSink sink;
    OsController controller;
    double dt;
    double t = 0.0;
    NormalizedPoint at{0.5, 0.5};
    PixelPoint start{960, 540};
    FrameReport last;
    int palm_clicks = 0, max_holds = 0;
};

double far_apart(PixelPoint a, PixelPoint b) {
    return std::hypot(static_cast<double>(a.x) - b.x, static_cast<double>(a.y) - b.y);
}

// ---------------------------------------------------------------- which model

void only_encoded_states_are_7_class() {
    for (int value = -5; value < 200; ++value) {
        const bool valid = value == 0 || (value >= 101 && value <= 106);
        require(hand7_from_wire(value).has_value() == valid, "state " + std::to_string(value));
    }
    require(*hand7_from_wire(101) == Class::Palm && *hand7_from_wire(106) == Class::One, "wrong class");
}

void first_gesture_selects_the_model() {
    Settings s = finger_only();
    RecordingInputSink sink;
    OsController c(s, kScreen, sink);
    c.set_active(true);
    double t = 0.0;
    const auto feed = [&](std::int32_t state, int count) {
        for (int i = 0; i < count; ++i, t += kDt) {
            FramePayload f;
            f.timestamp_seconds = t;
            f.hand = {NormalizedPoint{0.5, 0.5}, state};
            c.update(f);
        }
    };
    feed(0, 10);
    require(c.hand_model() == HandModel::Unknown, "decided without a gesture");
    feed(1, 8);
    require(c.hand_model() == HandModel::ThreeClass && c.button_held(MouseButton::Left), "3-class pinch does not press");
    feed(102, 20);
    require(!c.button_held(MouseButton::Left) && c.hand_model() == HandModel::ThreeClass,
            "a 7-class state acted in a 3-class session");
}

void raw_class_numbers_do_nothing() {
    Settings s = finger_only();
    s.hand7.hand_model = HandModelChoice::Hand7;
    for (int state = 1; state <= 6; ++state) {
        RecordingInputSink sink;
        OsController c(s, kScreen, sink);
        c.set_active(true);
        double t = 0.0;
        for (int i = 0; i < 60; ++i, t += kDt) {
            FramePayload f;
            f.timestamp_seconds = t;
            f.hand = {NormalizedPoint{0.5, 0.5}, state};
            const auto report = c.update(f);
            require(report.hand7_state_mismatch && report.executed.empty() && report.unknown_states == 1, "accepted");
            require(report.cursor.has_value(), "the cursor must go on");
        }
        require(std::all_of(sink.events.begin(), sink.events.end(), [](const SinkEvent& e) { return e.kind == Kind::Move; }),
                "state " + std::to_string(state) + " acted");
    }
}

void mismatch_releases_the_button() {
    for (const std::int32_t bad : {1, 2, 6, 100, 107, -1}) {
        Scene s;
        s.show(Class::Fist, 0.5);
        require(s.held(), "setup: not dragging");
        s.frame(bad);
        require(!s.held() && s.last.hand7_state_mismatch, "button still down after state " + std::to_string(bad));
        s.show(Class::Fist, 1.0);
        require(!s.held(), "the same fist pressed again");
        s.show(Class::One, 0.2);
        s.show(Class::Fist, 0.5);
        require(s.held(), "a new fist does not work any more");
    }
}

// ---------------------------------------------------------------- palm

void palm_clicks_once() {
    Scene s;
    s.show(Class::Palm, 10.0);
    require(s.left_clicks() == 1 && s.palm_clicks == 1, "clicks: " + std::to_string(s.left_clicks()));
    s.show(Class::One, 0.2);
    s.show(Class::Palm, 0.5);
    require(s.left_clicks() == 2, "no second click after pointing again");
    require(s.count(Kind::Down) == 0, "a palm pressed the button");
}

void palm_needs_its_time() {
    Scene s;
    s.show(Class::Palm, 0.25);
    s.show(Class::One, 1.0);
    require(s.left_clicks() == 0, "clicked too early");
}

void palm_default_follows_the_cursor_mode() {
    for (const auto mode : {CursorSourceMode::HandOnly, CursorSourceMode::HandPreferred, CursorSourceMode::GazeOnly}) {
        for (const auto choice : {PalmClick::FingerOnly, PalmClick::On, PalmClick::Off}) {
            Settings settings = finger_only();
            settings.mapping.cursor_source = mode;
            settings.hand7.palm_click = choice;
            Scene s(settings);
            s.show(Class::Palm, 1.0);
            const bool expected =
                choice == PalmClick::On || (choice == PalmClick::FingerOnly && mode == CursorSourceMode::HandOnly);
            require(s.left_clicks() == (expected ? 1 : 0), "palm clicks in the wrong mode");
        }
    }
}

void palm_flicker_is_no_new_palm() {
    Scene s;
    s.show(Class::Palm, 0.5);
    for (int i = 0; i < 20; ++i) { // the model loses a resting hand's palm for a moment
        s.show(Class::None, 0.2);
        s.show(Class::Palm, 0.6);
    }
    require(s.left_clicks() == 1, "a resting hand clicked " + std::to_string(s.left_clicks()) + " times");
    s.show(Class::None, 0.6);
    s.show(Class::Palm, 0.6);
    require(s.left_clicks() == 2, "a palm after a real rest does not click");
}

void palm_clicks_are_not_faster_than_the_limit() {
    Scene s;
    double first = -1.0;
    for (int i = 0; i < 400 && s.left_clicks() < 2; ++i) {
        s.frame(wire(i % 16 < 2 ? Class::One : Class::Palm));
        if (first < 0.0 && s.left_clicks() == 1) {
            first = s.t;
        }
    }
    require(s.left_clicks() == 2 && s.t - first >= 1.0 - 1e-6, "two clicks within the refractory time");
}

void opening_the_hand_after_a_drag_is_no_click() {
    Scene s;
    s.show(Class::Fist, 0.5);
    s.at = {0.7, 0.5};
    s.show(Class::Fist, 0.5);
    s.show(Class::Palm, 5.0); // stays open long after the lockout
    require(!s.held() && s.count(Kind::Up) == 1, "not dropped");
    require(s.left_clicks() == 0, "the opened hand clicked");
    s.show(Class::One, 0.2);
    s.show(Class::Palm, 0.5);
    require(s.left_clicks() == 1, "palm is dead after a drag");
}

void palm_after_a_dropout_waits_for_another_gesture() {
    for (const bool stall : {false, true}) {
        Scene s;
        s.show(Class::Palm, 0.5);
        for (int i = 0; i < 5; ++i) {
            if (stall) {
                s.t += 1.0;
            } else {
                s.lose(0.4);
            }
            s.show(Class::None, 0.15); // what the model reports until it is sure again
            s.show(Class::Palm, 2.0);
        }
        require(s.left_clicks() == 1, "the same open hand clicked again after a dropout");
        s.lose(0.5);
        s.show(Class::None, 0.6); // the reference in Python never recovers from this
        s.show(Class::Palm, 0.5);
        require(s.left_clicks() == 2, "palm never clicks again after the hand was away");
    }
}

void a_hand_that_appears_open_does_not_click() {
    Settings settings = finger_only();
    RecordingInputSink sink;
    OsController c(settings, kScreen, sink);
    c.set_active(true);
    for (int i = 0; i < 100; ++i) {
        FramePayload f;
        f.timestamp_seconds = i * kDt;
        f.hand = {NormalizedPoint{0.5, 0.5}, i < 4 ? 0 : 101};
        c.update(f);
    }
    require(std::none_of(sink.events.begin(), sink.events.end(), [](const SinkEvent& e) { return e.kind == Kind::Click; }),
            "clicked as soon as the hand came into view");
}

void a_palm_after_coming_back_waits() {
    Scene s;
    s.lose(0.4); // was only pointing before
    s.show(Class::None, 0.15);
    s.show(Class::Palm, 3.0);
    require(s.left_clicks() == 0, "a hand that came back open clicked");
    s.lose(0.4);
    s.frame(wire(Class::One));
    s.show(Class::Palm, 0.5); // onset 0.3, but only after the guard of 0.3
    require(s.left_clicks() == 0, "clicked within the guard time");
    s.show(Class::Palm, 0.2);
    require(s.left_clicks() == 1, "never clicked after the guard time");
}

// The finger points, the hand opens (which moves the fingertip), the model confirms a few frames later.
void clicks_land_where_the_user_pointed() {
    struct Case {
        Class gesture;
        Kind event;
        MouseButton button;
    };
    for (const double fps : {15.0, 20.0, 30.0, 60.0}) {
        for (const Case& c : {Case{Class::Palm, Kind::Click, MouseButton::Left}, Case{Class::Peace, Kind::Click, MouseButton::Right},
                              Case{Class::Like, Kind::Scroll, MouseButton::Left}, Case{Class::Fist, Kind::Down, MouseButton::Left}}) {
            Scene s(finger_only(), 1.0 / fps);
            s.show(Class::One, 1.0);
            const int delay = c.gesture == Class::Fist ? static_cast<int>(0.2 * fps) : static_cast<int>(0.3 * fps);
            for (int i = 0; i < std::min(delay, 5); ++i) { // still reported as pointing
                s.at.x += 0.02;
                s.at.y -= 0.02;
                s.frame(wire(Class::One));
            }
            s.show(c.gesture, 0.8);
            require(s.count(c.event, c.button) >= 1, "setup: nothing happened");
            const double miss = far_apart(s.cursor_at(c.event), {960, 540});
            require(miss < 45.0, "missed by " + std::to_string(miss) + " px at " + std::to_string(fps) + " fps, gesture " +
                                     std::to_string(static_cast<int>(c.gesture)));
        }
    }
}

void cursor_moves_again_while_the_palm_is_still_open() {
    Scene s;
    s.show(Class::Palm, 0.6);
    require(s.left_clicks() == 1, "setup");
    s.at = {0.9, 0.9};
    s.show(Class::Palm, 0.3);
    require(s.last.cursor->x > 1600, "the cursor is stuck after the click");
}

void a_palm_that_cannot_click_does_not_freeze_the_cursor() {
    Settings off = finger_only();
    off.hand7.palm_click = PalmClick::Off;
    off.hand7.peace_right_click = false;
    off.hand7.like_dislike_scroll = false;
    for (const Class c : {Class::Palm, Class::Peace, Class::Like, Class::Dislike, Class::One, Class::None}) {
        Scene s(off);
        s.at = {0.9, 0.9};
        s.show(c, 0.1);
        require(s.last.cursor->x > 1600, "frozen by a gesture that is switched off");
    }
}

void aiming_is_not_undone_by_moving() {
    Scene s;
    s.show(Class::Palm, 0.05);
    s.at = {0.9, 0.9}; // far beyond the drag distance
    s.show(Class::Palm, 0.5);
    require(s.left_clicks() == 1 && far_apart(s.cursor_at(Kind::Click), s.start) < 2.0, "the click moved with the hand");
}

// ---------------------------------------------------------------- fist

void short_fist_clicks_in_place() {
    Scene s;
    s.show(Class::Fist, 0.3);
    s.at = {0.56, 0.42}; // the fingertip moves as the hand opens, before the model notices
    s.frames(wire(Class::Fist), 3);
    s.show(Class::One, 0.5);
    require(s.count(Kind::Down) == 1 && s.count(Kind::Up) == 1, "not one click");
    require(far_apart(s.cursor_at(Kind::Down), s.start) < 2.0 && far_apart(s.cursor_at(Kind::Up), s.start) < 2.0,
            "pressed and released at different places");

    for (int still = 0; still < 10; ++still) { // the opening hand jumps away on any frame up to the release
        Scene sudden;
        sudden.show(Class::Fist, 0.3);
        sudden.frames(wire(Class::One), still);
        sudden.at = {0.7, 0.3};
        sudden.show(Class::One, 0.5);
        require(far_apart(sudden.cursor_at(Kind::Up), sudden.start) < 2.0,
                "opening the hand turned the click into a drag, frame " + std::to_string(still));
    }
}

void fist_drags_and_drops_where_it_stopped() {
    Scene s;
    s.show(Class::Fist, 0.4);
    require(s.held(), "not pressed");
    for (int i = 0; i < 20; ++i) {
        s.at.x += 0.01;
        s.frame(wire(Class::Fist));
    }
    s.show(Class::Fist, 0.4);
    const PixelPoint target = *s.last.cursor;
    require(target.x > 1300, "the drag did not follow the hand");
    s.at = {0.78, 0.35}; // the hand opens
    s.frames(wire(Class::Fist), 4);
    s.show(Class::None, 0.4);
    require(!s.held() && s.count(Kind::Up) == 1, "not dropped");
    require(far_apart(s.cursor_at(Kind::Up), target) < 2.0, "dropped where the opening hand went");
}

void fist_needs_its_time_and_survives_a_flicker() {
    Scene s;
    s.show(Class::Fist, 0.06);
    s.show(Class::One, 0.5);
    require(s.count(Kind::Down) == 0, "pressed too early");
    s.show(Class::Fist, 0.5);
    for (int i = 0; i < 5; ++i) {
        s.show(Class::None, 0.12);
        s.show(Class::Fist, 0.3);
    }
    require(s.held() && s.count(Kind::Down) == 1 && s.count(Kind::Up) == 0, "a flicker ended the drag");
}

void held_frames_only_keep_a_drag() {
    Scene s;
    s.show(Class::Fist, 0.3);
    s.show(Class::Fist, 1.0, TrackerState::Held);
    require(s.held(), "a short dropout ended the drag");
    s.show(Class::None, 1.0, TrackerState::Held);
    require(s.held(), "a dropout counted as opening the hand");
    s.lose(kDt);
    require(!s.held(), "still pressed without a hand");

    for (const Class c : {Class::Fist, Class::Palm, Class::Peace, Class::Like, Class::Dislike}) {
        Scene other;
        other.frame(wire(c));
        other.show(c, 3.0, TrackerState::Held);
        require(std::none_of(other.sink.events.begin(), other.sink.events.end(),
                             [](const SinkEvent& e) { return e.kind != Kind::Move; }),
                "a repeated sample acted");
    }
    Scene scroll;
    scroll.show(Class::Like, 1.0);
    const int notches = scroll.scrolls();
    scroll.show(Class::Like, 1.0, TrackerState::Held);
    require(notches > 0 && scroll.scrolls() == notches, "repeated samples went on scrolling");
}

void hand_loss_and_stalls_release_at_once() {
    Scene lost;
    lost.show(Class::Fist, 0.5);
    lost.lose(kDt);
    require(!lost.held(), "hand lost, button down");
    lost.show(Class::None, 0.15);
    lost.show(Class::Fist, 2.0);
    require(!lost.held() && lost.count(Kind::Down) == 1, "the interrupted drag started again by itself");
    lost.show(Class::One, 0.2);
    lost.show(Class::Fist, 0.3);
    require(lost.held(), "fist is dead after a dropout");

    Scene stalled;
    stalled.show(Class::Fist, 0.5);
    stalled.t += 1.0;
    stalled.frame(wire(Class::Fist));
    require(!stalled.held(), "still pressed after a stall");
    stalled.show(Class::Fist, 1.0);
    require(!stalled.held(), "pressed again after a stall");
}

void hold_limit_releases_for_good() {
    Settings settings = finger_only();
    settings.hand7.max_hold_seconds = 2.0;
    Scene s(settings);
    s.show(Class::Fist, 8.0);
    require(!s.held() && s.count(Kind::Down) == 1 && s.max_holds == 1, "the limit did not end the hold for good");
    s.show(Class::One, 0.2);
    s.show(Class::Fist, 0.3);
    require(s.held(), "fist is dead after the limit");
}

// ---------------------------------------------------------------- peace and scrolling

void peace_right_clicks_once() {
    Scene s;
    s.show(Class::Peace, 0.4);
    require(s.right_clicks() == 0, "too early");
    s.show(Class::Peace, 5.0);
    require(s.right_clicks() == 1 && s.left_clicks() == 0, "not exactly one right click");
    s.show(Class::One, 0.2);
    s.show(Class::Peace, 0.6);
    require(s.right_clicks() == 2, "no second right click");
    s.lose(0.3);
    s.show(Class::None, 0.15);
    s.show(Class::Peace, 3.0);
    require(s.right_clicks() == 2, "clicked again after a dropout");
}

void thumbs_scroll_while_held() {
    for (const auto& [gesture, delta] : {std::pair{Class::Like, 120}, std::pair{Class::Dislike, -120}}) {
        Scene s;
        s.show(gesture, 0.15);
        require(s.scrolls() == 0, "too early");
        s.show(gesture, 2.0);
        const int notches = s.scrolls();
        require(notches >= 7 && notches <= 9, "notches in 2 s: " + std::to_string(notches));
        for (const SinkEvent& e : s.sink.events) {
            require(e.kind != Kind::Scroll || e.delta == delta, "wrong direction");
        }
        s.show(Class::One, 1.0);
        require(s.scrolls() == notches, "went on scrolling");
        s.show(gesture, 1.0);
        s.lose(1.0);
        const int after = s.scrolls();
        s.show(gesture, 0.1);
        require(s.scrolls() == after, "scrolled at once after a dropout");
    }
}

void never_scrolls_or_clicks_while_the_button_is_down() {
    Scene s;
    s.show(Class::Fist, 0.5);
    s.show(Class::Like, 0.19);
    s.show(Class::Fist, 0.3);
    s.show(Class::Peace, 0.19);
    s.show(Class::Fist, 0.3);
    require(s.held() && s.scrolls() == 0 && s.right_clicks() == 0, "acted during a drag");

    s.sink.fail_releases = true; // Windows keeps the button down
    s.show(Class::One, 0.5);
    require(s.controller.release_pending(), "setup: released");
    s.show(Class::Like, 1.0);
    require(s.scrolls() == 0, "scrolled while Windows still held the button");
    s.sink.fail_releases = false;
    s.show(Class::Like, 1.0);
    require(!s.held() && s.scrolls() > 0, "dead after the release");
}

// ---------------------------------------------------------------- pause, switches, settings

void nothing_carries_over_a_pause() {
    for (const bool inhibit : {false, true}) {
        for (const Class c : {Class::Fist, Class::Palm, Class::Peace}) {
            for (const double before : {0.06, 0.6}) {
                Scene s;
                s.show(c, before);
                const auto stop = [&](bool on) {
                    if (inhibit) {
                        s.controller.set_inhibited(on);
                    } else {
                        s.controller.set_active(!on);
                    }
                };
                stop(true);
                require(!s.held(), "pressed while paused");
                const auto acted = s.sink.events.size();
                s.show(c, 1.0);
                require(s.sink.events.size() == acted, "acted while paused");
                stop(false);
                s.show(c, 3.0);
                for (std::size_t i = acted; i < s.sink.events.size(); ++i) {
                    require(s.sink.events[i].kind == Kind::Move, "a gesture from before the pause acted afterwards");
                }
                s.show(Class::One, 1.3);
                s.show(c, 0.6);
                require(s.sink.events.size() > acted + 1, "dead after the pause");
            }
        }
    }
}

void a_gesture_begun_while_paused_does_not_act_on_resume() {
    for (const Class c : {Class::Fist, Class::Palm, Class::Peace}) {
        Scene s;
        s.controller.set_active(false);
        s.show(c, 1.0);
        s.controller.set_active(true);
        s.show(c, 3.0);
        require(s.count(Kind::Down) + s.left_clicks() + s.right_clicks() == 0, "acted by resuming");
    }
}

void switched_off_clicks_stay_off() {
    Scene s;
    s.controller.set_clicks_enabled(false);
    for (const Class c : {Class::Fist, Class::One, Class::Palm, Class::Peace, Class::Like, Class::Dislike}) {
        s.show(c, 1.0);
    }
    require(std::none_of(s.sink.events.begin(), s.sink.events.end(), [](const SinkEvent& e) { return e.kind != Kind::Move; }),
            "acted although clicks are off");
}

void changing_settings_mid_gesture_does_not_repeat_it() {
    for (const Class c : {Class::Fist, Class::Palm, Class::Peace}) {
        Scene s;
        s.show(c, 0.6);
        const int before = s.count(Kind::Down) + s.left_clicks() + s.right_clicks();
        require(before == 1, "setup");
        Settings next = finger_only();
        next.app.sounds = false;
        s.controller.apply_settings(next);
        require(!s.held(), "still pressed");
        s.show(c, 3.0);
        require(s.count(Kind::Down) + s.left_clicks() + s.right_clicks() == 1, "acted a second time");
        require(s.controller.hand_model() == HandModel::Hand7, "forgot the model");
        s.controller.set_screen_geometry(kScreen);
        s.show(c, 3.0);
        require(s.count(Kind::Down) + s.left_clicks() + s.right_clicks() == 1, "acted after a display change");
    }
}

void refused_input_never_acts_elsewhere() {
    Scene s;
    s.sink.fail = true;
    s.at = {0.9, 0.9};
    s.show(Class::One, 1.0);
    for (const Class c : {Class::Palm, Class::Peace, Class::Like, Class::Fist}) {
        s.show(c, 1.0);
        s.show(Class::One, 1.0);
    }
    for (const SinkEvent& e : s.sink.events) {
        require(e.kind == Kind::Move, "acted although the cursor could not be moved there");
    }
}

void eye_gestures_still_work() {
    Scene s;
    FramePayload f;
    for (int i = 0; i < 20; ++i, s.t += kDt) {
        f.timestamp_seconds = s.t;
        f.hand = {s.at, wire(Class::One)};
        f.gaze = {NormalizedPoint{0.5, 0.7}, static_cast<std::int32_t>(EyeState::RightWink)};
        s.controller.update(f);
    }
    require(s.right_clicks() == 1, "the wink did not click");
}

// Any sequence of states, dropouts, pauses and stalls: every press is released, never twice, and nothing is sent
// while paused.
void random_sequences_never_leave_the_button_down() {
    std::mt19937 random(20261229);
    const auto pick = [&random](int n) { return static_cast<int>(random() % static_cast<unsigned>(n)); };
    for (int run = 0; run < 400; ++run) {
        Settings settings = finger_only();
        settings.hand7.palm_click = pick(2) ? PalmClick::On : PalmClick::Off;
        settings.hand7.max_hold_seconds = 1.0 + pick(3);
        Scene s(settings, 1.0 / (12 + pick(50)));
        bool active = true;
        for (int step = 0; step < 60; ++step) {
            const std::size_t before = s.sink.events.size();
            const int what = pick(20);
            if (what == 0) {
                active = !active;
                s.controller.set_active(active);
            } else if (what == 1) {
                s.t += 0.1 * pick(10);
            } else if (what == 2) {
                s.frame(pick(120) - 5);
            } else {
                s.at = {pick(1000) / 1000.0, pick(1000) / 1000.0};
                const auto tracking = what < 5 ? TrackerState::Held : what < 7 ? TrackerState::Lost : TrackerState::Tracked;
                s.show(static_cast<Class>(pick(7)), 0.05 * (1 + pick(12)), tracking);
            }
            if (!active && what != 0) {
                require(s.sink.events.size() == before, "sent something while paused");
            }
            if (s.last.confirmed_hand7 == Class::None && s.last.source == CursorSource::None) {
                require(!s.held(), "button down without a hand");
            }
        }
        s.lose(0.1);
        bool down = false;
        for (const SinkEvent& e : s.sink.events) {
            require(!(e.kind == Kind::Down && down) && !(e.kind == Kind::Up && !down), "press and release out of order");
            require(!(down && (e.kind == Kind::Click || e.kind == Kind::Scroll)), "acted during a drag");
            down = e.kind == Kind::Down || (down && e.kind != Kind::Up);
        }
        require(!down && !s.held(), "left the button down");
    }
}

// ---------------------------------------------------------------- the settings file

void settings_round_trip() {
    Settings s;
    s.hand7.hand_model = HandModelChoice::ThreeClass;
    s.hand7.palm_click = PalmClick::Off;
    s.hand7.palm_onset_seconds = 0.2;
    s.hand7.fist_onset_seconds = 0.15;
    s.hand7.peace_right_click = false;
    s.hand7.like_dislike_scroll = false;
    s.hand7.scroll_wheel_delta = 240;
    s.app.sounds = false;
    const std::string text = serialize_settings(s);
    const auto loaded = parse_settings(text);
    require(loaded.warnings.empty() && serialize_settings(loaded.settings) == text, "lost when saved and loaded");
    require(text.find("settings_version = 2\n") != std::string::npos, "v1.0.0 could no longer save this file");
}

void version_1_0_files_get_the_new_defaults() {
    // As v1.0.0 saves it, with its own fist time for the 3-class model.
    const auto loaded = parse_settings("[gestures]\nfist_onset_seconds = 0.3\nfist_action = right_click\n"
                                       "[app]\nsettings_version = 2\n");
    require(loaded.warnings.empty() && loaded.settings.hand7.fist_onset_seconds == 0.10 &&
                loaded.settings.gestures.fist_onset_seconds == 0.3 && loaded.settings.app.sounds,
            "an old file changed the new gestures");
}

void contradictions_fall_back_to_the_defaults() {
    const auto fist = parse_settings("[hand7]\nfist_onset_seconds = 0.5\nfist_release_seconds = 0.4\npeace_right_click = false\n");
    require(!fist.error.empty() && fist.settings.hand7.fist_onset_seconds == 0.10 &&
                fist.settings.hand7.fist_release_seconds == 0.20 && !fist.settings.hand7.peace_right_click,
            "fist times");
    const auto palm = parse_settings("[hand7]\npalm_onset_seconds = 0.8\n");
    require(!palm.error.empty() && palm.settings.hand7.palm_onset_seconds == 0.30, "palm look-back");
    require(validate(fist.settings).empty() && validate(palm.settings).empty(), "the program would not start");
}

void bad_values_are_refused() {
    for (const char* line : {"palm_onset_seconds = -1", "palm_onset_seconds = 0", "max_hold_seconds = 0.5", "scroll_period_seconds = 0",
                             "scroll_wheel_delta = 0", "scroll_wheel_delta = 10001", "scroll_wheel_delta = 1.5", "hand_model = best",
                             "palm_click_enabled = maybe", "peace_right_click = 2", "fist_onset_seconds = nan"}) {
        const auto loaded = parse_settings(std::string("[hand7]\n") + line + "\n");
        require(!loaded.error.empty(), std::string("accepted: ") + line);
        require(validate(loaded.settings).empty(), std::string("not usable after: ") + line);
        Settings defaults;
        require(serialize_settings(loaded.settings) == serialize_settings(defaults), std::string("changed by: ") + line);
    }
}

} // namespace

const std::vector<std::pair<const char*, void (*)()>>& all() {
    static const std::vector<std::pair<const char*, void (*)()>> tests{
        {"only_encoded_states_are_7_class", only_encoded_states_are_7_class},
        {"first_gesture_selects_the_model", first_gesture_selects_the_model},
        {"raw_class_numbers_do_nothing", raw_class_numbers_do_nothing},
        {"mismatch_releases_the_button", mismatch_releases_the_button},
        {"palm_clicks_once", palm_clicks_once},
        {"palm_needs_its_time", palm_needs_its_time},
        {"palm_default_follows_the_cursor_mode", palm_default_follows_the_cursor_mode},
        {"palm_flicker_is_no_new_palm", palm_flicker_is_no_new_palm},
        {"palm_clicks_are_not_faster_than_the_limit", palm_clicks_are_not_faster_than_the_limit},
        {"opening_the_hand_after_a_drag_is_no_click", opening_the_hand_after_a_drag_is_no_click},
        {"palm_after_a_dropout_waits_for_another_gesture", palm_after_a_dropout_waits_for_another_gesture},
        {"a_hand_that_appears_open_does_not_click", a_hand_that_appears_open_does_not_click},
        {"a_palm_after_coming_back_waits", a_palm_after_coming_back_waits},
        {"clicks_land_where_the_user_pointed", clicks_land_where_the_user_pointed},
        {"cursor_moves_again_while_the_palm_is_still_open", cursor_moves_again_while_the_palm_is_still_open},
        {"a_palm_that_cannot_click_does_not_freeze_the_cursor", a_palm_that_cannot_click_does_not_freeze_the_cursor},
        {"aiming_is_not_undone_by_moving", aiming_is_not_undone_by_moving},
        {"short_fist_clicks_in_place", short_fist_clicks_in_place},
        {"fist_drags_and_drops_where_it_stopped", fist_drags_and_drops_where_it_stopped},
        {"fist_needs_its_time_and_survives_a_flicker", fist_needs_its_time_and_survives_a_flicker},
        {"held_frames_only_keep_a_drag", held_frames_only_keep_a_drag},
        {"hand_loss_and_stalls_release_at_once", hand_loss_and_stalls_release_at_once},
        {"hold_limit_releases_for_good", hold_limit_releases_for_good},
        {"peace_right_clicks_once", peace_right_clicks_once},
        {"thumbs_scroll_while_held", thumbs_scroll_while_held},
        {"never_scrolls_or_clicks_while_the_button_is_down", never_scrolls_or_clicks_while_the_button_is_down},
        {"nothing_carries_over_a_pause", nothing_carries_over_a_pause},
        {"a_gesture_begun_while_paused_does_not_act_on_resume", a_gesture_begun_while_paused_does_not_act_on_resume},
        {"switched_off_clicks_stay_off", switched_off_clicks_stay_off},
        {"changing_settings_mid_gesture_does_not_repeat_it", changing_settings_mid_gesture_does_not_repeat_it},
        {"refused_input_never_acts_elsewhere", refused_input_never_acts_elsewhere},
        {"eye_gestures_still_work", eye_gestures_still_work},
        {"random_sequences_never_leave_the_button_down", random_sequences_never_leave_the_button_down},
        {"settings_round_trip", settings_round_trip},
        {"version_1_0_files_get_the_new_defaults", version_1_0_files_get_the_new_defaults},
        {"contradictions_fall_back_to_the_defaults", contradictions_fall_back_to_the_defaults},
        {"bad_values_are_refused", bad_values_are_refused},
    };
    return tests;
}

} // namespace osi_hand7_tests
