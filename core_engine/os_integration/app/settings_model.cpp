#include "settings_model.hpp"

#include <algorithm>
#include <cmath>
#include <cwchar>
#include <functional>

namespace osi::app {
namespace {

std::wstring format(const wchar_t* pattern, double value) {
    wchar_t buffer[64];
    std::swprintf(buffer, 64, pattern, value);
    return buffer;
}
std::wstring seconds(double v) { return format(L"%.2f s", v); }
std::wstring pixels(double v) { return format(L"%.0f px", v); }
std::wstring degrees(double v) { return format(L"±%.1f°", v); }
std::wstring percent(double v) { return format(L"%.0f%%", v); }
std::wstring pixels_or_off(double v) { return v == 0.0 ? L"Off" : pixels(v); }

Control choice(std::wstring label, std::wstring help, std::vector<std::wstring> options,
               std::function<double(const Settings&)> get, std::function<void(Settings&, double)> set) {
    Control c{Control::Kind::Choice, std::move(label), std::move(help), std::move(options)};
    c.get = std::move(get);
    c.set = std::move(set);
    return c;
}

template <class Access>
Control toggle(std::wstring label, std::wstring help, Access access) {
    Control c{Control::Kind::Toggle, std::move(label), std::move(help)};
    c.get = [access](const Settings& s) { return access(const_cast<Settings&>(s)) ? 1.0 : 0.0; };
    c.set = [access](Settings& s, double v) { access(s) = v != 0.0; };
    return c;
}

template <class Access>
Control slider(std::wstring label, std::wstring help, double min, double max, double step,
               std::wstring (*text)(double), Access access) {
    Control c{Control::Kind::Slider, std::move(label), std::move(help), {}, min, max, step, text};
    c.get = [access](const Settings& s) { return static_cast<double>(access(const_cast<Settings&>(s))); };
    c.set = [access](Settings& s, double v) { access(s) = v; };
    return c;
}

void place(double& lo, double& hi, double centre, double half) {
    const auto tidy = [](double v) { return std::round(std::clamp(v, -1.0, 2.0) * 1e4) / 1e4; }; // 0.65 in the file
    lo = tidy(centre - half);
    hi = tidy(centre + half);
}

// Resizes lo..hi about its centre: the centre and the direction (a mirrored axis) are what calibration found.
void resize(double& lo, double& hi, double span) {
    place(lo, hi, (lo + hi) / 2.0, std::copysign(span / 2.0, hi - lo));
}

// Degrees to each side. One unit of the gaze region is 60 degrees.
Control gaze_reach(std::wstring label, std::wstring help, double max, double InputRegion::*lo, double InputRegion::*hi) {
    Control c{Control::Kind::Slider, std::move(label), std::move(help), {}, 2.0, max, 0.5, degrees};
    c.get = [lo, hi](const Settings& s) {
        return std::abs(s.mapping.gaze_region.*hi - s.mapping.gaze_region.*lo) * 30.0;
    };
    c.set = [lo, hi](Settings& s, double v) {
        resize(s.mapping.gaze_region.*lo, s.mapping.gaze_region.*hi, v / 30.0);
        s.mapping.gaze_calibrated = true; // the user's own range now; loading replaces some uncalibrated ones
    };
    c.reset = [lo, hi](Settings& s) {
        const MappingSettings defaults;
        s.mapping.gaze_region.*lo = defaults.gaze_region.*lo;
        s.mapping.gaze_region.*hi = defaults.gaze_region.*hi;
        s.mapping.gaze_calibrated = false;
    };
    return c;
}

std::vector<SettingsPage> make_pages() {
    SettingsPage cursor{L"Cursor", L"What moves the cursor, and how.", {}};
    cursor.controls.push_back(choice(
        L"Cursor follows", L"With both, your eyes take over when no hand is visible.",
        {L"Finger and eyes", L"Finger only", L"Eyes only"},
        [](const Settings& s) { return static_cast<double>(s.mapping.cursor_source); },
        [](Settings& s, double v) { s.mapping.cursor_source = static_cast<CursorSourceMode>(static_cast<int>(v)); }));
    cursor.controls.push_back(choice(
        L"Smoothing", L"Steady shakes less but follows a little later.", {L"Quick", L"Balanced", L"Steady"},
        [](const Settings& s) {
            const auto preset = detect_smoothing_preset(s);
            return preset ? static_cast<double>(*preset) : -1.0;
        },
        [](Settings& s, double v) { apply_smoothing_preset(s, static_cast<SmoothingPreset>(static_cast<int>(v))); }));
    cursor.controls.push_back(choice(
        L"Screen", L"Where the cursor can go.", {L"Main monitor", L"All monitors"},
        [](const Settings& s) { return static_cast<double>(s.mapping.screen_target); },
        [](Settings& s, double v) { s.mapping.screen_target = static_cast<ScreenTarget>(static_cast<int>(v)); }));
    cursor.controls.push_back(slider(
        L"Give way to your real mouse", L"How long HandEye waits after you move it.", 0.0, 5.0, 0.25,
        [](double v) { return v == 0.0 ? std::wstring(L"Off") : seconds(v); },
        [](Settings& s) -> double& { return s.app.physical_mouse_yield_seconds; }));

    SettingsPage hand{L"Hand", L"Point with your index finger. Hold a fist to drag (left button); an open palm "
                               L"freezes movement for 3 s (actions still work). Peace right-click and like/dislike scroll are on by default.", {}};
    Control reach{Control::Kind::Slider, L"Hand movement", L"Lower: small movements go far. Higher: more precise.",
                  {}, 20.0, 100.0, 5.0, percent};
    reach.get = [](const Settings& s) { return std::abs(s.mapping.hand_region.x_max - s.mapping.hand_region.x_min) * 100.0; };
    reach.set = [](Settings& s, double v) { // both axes together, so a calibrated shape is kept
        InputRegion& r = s.mapping.hand_region;
        const double scale = v / 100.0 / std::abs(r.x_max - r.x_min);
        resize(r.y_min, r.y_max, std::clamp(std::abs(r.y_max - r.y_min) * scale, 0.1, 1.0));
        resize(r.x_min, r.x_max, v / 100.0);
    };
    reach.reset = [](Settings& s) { s.mapping.hand_region = MappingSettings{}.hand_region; };
    hand.controls.push_back(std::move(reach));
    hand.controls.push_back(slider(L"Pinch must last", L"Longer means fewer accidental clicks.", 0.0, 0.3, 0.01, seconds,
                                   [](Settings& s) -> double& { return s.gestures.pinch_onset_seconds; }));
    hand.controls.push_back(slider(L"Letting go must last", L"Longer means a drag is not dropped by accident.", 0.0, 0.3,
                                   0.01, seconds, [](Settings& s) -> double& { return s.gestures.pinch_release_seconds; }));
    hand.controls.push_back(slider(L"Drag starts after", L"How far a held pinch must move before it drags.", 0.0, 120.0,
                                   5.0, pixels, [](Settings& s) -> double& { return s.stabilization.drag_threshold_px; }));
    hand.controls.push_back(choice(
        L"Fist", L"What a closed fist does.", {L"Nothing", L"Right click", L"Middle click", L"Pause"},
        [](const Settings& s) { return static_cast<double>(s.gestures.fist_action); },
        [](Settings& s, double v) { s.gestures.fist_action = static_cast<FistAction>(static_cast<int>(v)); }));
    hand.controls.push_back(slider(L"Fist must last", L"Longer means fewer accidental fists.", 0.1, 1.0, 0.05, seconds,
                                   [](Settings& s) -> double& { return s.gestures.fist_onset_seconds; }));
    hand.controls.back().enabled = [](const Settings& s) { return s.gestures.fist_action != FistAction::None; };

    // Hand7 seven_class controls: the 7-class C10 model is the default; the
    // 3-class Pinch/Fist model is a dormant legacy option. Controls stay visible
    // and saved so every UI control round-trips.
    hand.controls.push_back(choice(
        L"Hand model", L"7-class C10 (default): fist drag, palm pause. 3-class Pinch/Fist is a dormant legacy option.",
        {L"3-class Pinch/Fist (legacy)", L"7-class C10 (default)"},
        [](const Settings& s) { return static_cast<double>(s.gestures.hand_model); },
        [](Settings& s, double v) { s.gestures.hand_model = v > 0.5 ? HandModel::SevenClass : HandModel::ThreeClass; }));
    auto add_h7 = [&](const wchar_t* label, const wchar_t* tip, double lo, double hi, double step,
                      std::function<double&(Settings&)> get) {
        hand.controls.push_back(slider(label, tip, lo, hi, step, seconds, std::move(get)));
    };
    add_h7(L"hand7 fist onset", L"After the 7-class policy confirms fist.", 0.0, 0.15, 0.05,
           [](Settings& s) -> double& { return s.gestures.hand7.fist_onset_seconds; });
    add_h7(L"hand7 fist release", L"Must exceed fist onset; longer prevents accidental drops.", 0.15, 0.60, 0.05,
           [](Settings& s) -> double& { return s.gestures.hand7.fist_release_seconds; });
    add_h7(L"hand7 palm onset", L"Open palm freezes cursor movement; actions still work.", 0.1, 2.0, 0.05,
           [](Settings& s) -> double& { return s.gestures.hand7.palm_onset_seconds; });
    add_h7(L"hand7 palm freeze", L"How long movement stays frozen after palm (seconds).", 0.5, 10.0, 0.5,
           [](Settings& s) -> double& { return s.gestures.hand7.palm_freeze_seconds; });
    add_h7(L"hand7 max hold", L"Watchdog releases a held mouse button after this long.", 5.0, 120.0, 5.0,
           [](Settings& s) -> double& { return s.gestures.hand7.max_hold_seconds; });
    add_h7(L"hand7 look-back", L"Cursor snap-back before a fist or palm.", 0.0, 0.5, 0.05,
           [](Settings& s) -> double& { return s.gestures.hand7.lookback_fist_seconds; });

    SettingsPage eyes{L"Eyes", L"For looking up and down, tilt your head a little: the camera sees that much better.", {}};
    eyes.controls.push_back(slider(L"Steady zone", L"The cursor ignores eye movements smaller than this.", 0.0, 120.0, 5.0,
                                   pixels_or_off, [](Settings& s) -> double& { return s.stabilization.gaze_steady_px; }));
    eyes.controls.push_back(gaze_reach(L"Look left and right", L"How far you look to reach the side of the screen.", 30.0,
                                       &InputRegion::x_min, &InputRegion::x_max));
    eyes.controls.push_back(gaze_reach(L"Look up and down", L"How far you look to reach the top or the bottom.", 20.0,
                                       &InputRegion::y_min, &InputRegion::y_max));
    eyes.controls.push_back(toggle(L"Click by winking", L"Left eye: left click. Right eye: right click.",
                                   [](Settings& s) -> bool& { return s.gestures.wink_clicks; }));
    eyes.controls.push_back(slider(L"Wink must last", L"Longer means normal blinks click less often.", 0.05, 0.8, 0.05,
                                   seconds, [](Settings& s) -> double& { return s.gestures.wink_onset_seconds; }));
    eyes.controls.back().enabled = [](const Settings& s) { return s.gestures.wink_clicks; };
    eyes.controls.push_back(slider(L"Wink correction", L"Undoes the shift that a closing eyelid causes.",
                                   0.0, 0.6, 0.05, seconds,
                                   [](Settings& s) -> double& { return s.stabilization.gaze_lookback_seconds; }));
    eyes.controls.push_back(toggle(L"Close both eyes to pause", L"Only Ctrl + Alt + P or the Start button resumes.",
                                   [](Settings& s) -> bool& { return s.gestures.closure_toggles_pause; }));
    eyes.controls.push_back(slider(L"Eyes closed for", L"How long before it pauses.", 0.5, 3.0, 0.1, seconds,
                                   [](Settings& s) -> double& { return s.gestures.closure_onset_seconds; }));
    eyes.controls.back().enabled = [](const Settings& s) { return s.gestures.closure_toggles_pause; };

    return {std::move(cursor), std::move(hand), std::move(eyes)};
}

} // namespace

const std::vector<SettingsPage>& settings_pages() {
    static const std::vector<SettingsPage> pages = make_pages();
    return pages;
}

void reset_page(const SettingsPage& page, Settings& settings) {
    const Settings defaults;
    for (const Control& control : page.controls) {
        if (control.reset) {
            control.reset(settings);
        } else {
            control.set(settings, control.get(defaults));
        }
    }
}

bool centre_gaze(Settings& settings, std::vector<NormalizedPoint> samples) {
    if (samples.size() < kMinCentreSamples) {
        return false;
    }
    const auto median = [&samples](double NormalizedPoint::*axis) { // a blink among the samples does not matter
        const auto middle = samples.begin() + static_cast<std::ptrdiff_t>(samples.size() / 2);
        std::nth_element(samples.begin(), middle, samples.end(),
                         [axis](const NormalizedPoint& a, const NormalizedPoint& b) { return a.*axis < b.*axis; });
        return (*middle).*axis;
    };
    InputRegion& r = settings.mapping.gaze_region;
    place(r.x_min, r.x_max, median(&NormalizedPoint::x), (r.x_max - r.x_min) / 2.0);
    place(r.y_min, r.y_max, median(&NormalizedPoint::y), (r.y_max - r.y_min) / 2.0);
    settings.mapping.gaze_calibrated = true;
    return true;
}

std::vector<std::pair<std::wstring, std::wstring>> how_to_use(const Settings& s, bool hotkey) {
    std::vector<std::pair<std::wstring, std::wstring>> rows;
    if (hotkey) {
        rows.emplace_back(L"Ctrl + Alt + P", L"Start or pause");
    }
    const bool hand = s.mapping.cursor_source != CursorSourceMode::GazeOnly;
    if (hand) {
        rows.emplace_back(L"Index finger", L"Moves the cursor");
    }
    if (s.mapping.cursor_source != CursorSourceMode::HandOnly) {
        rows.emplace_back(L"Eyes", hand ? L"Move the cursor when no hand is visible" : L"Move the cursor");
    }
    if (s.gestures.hand_model == HandModel::SevenClass) {
        rows.emplace_back(L"Fist", L"Hold to drag (left button down)");
        rows.emplace_back(L"Open palm", L"Pauses control; resume only with hotkey, tray or window");
        if (s.gestures.hand7.peace_right_click) {
            rows.emplace_back(L"Peace sign", L"Right click (one-shot)");
        }
        if (s.gestures.hand7.like_dislike_scroll) {
            rows.emplace_back(L"Like / dislike", L"Scroll up / down while held");
        }
    } else {
        rows.emplace_back(L"Pinch", L"Left click; hold it to drag");
        switch (s.gestures.fist_action) {
        case FistAction::RightClick: rows.emplace_back(L"Fist", L"Right click"); break;
        case FistAction::MiddleClick: rows.emplace_back(L"Fist", L"Middle click"); break;
        case FistAction::TogglePause: rows.emplace_back(L"Fist", L"Pauses"); break;
        case FistAction::None: break;
        }
    }
    if (s.gestures.wink_clicks) {
        rows.emplace_back(L"Wink", L"Left eye: left click. Right eye: right click");
    }
    if (s.gestures.closure_toggles_pause) {
        rows.emplace_back(L"Both eyes closed", L"Pauses");
    }
    rows.emplace_back(L"F9", L"Quits HandEye");
    return rows;
}

} // namespace osi::app
