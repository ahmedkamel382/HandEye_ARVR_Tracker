// Deterministic TrayApp tests: a test sink, no window, no icon, no hook, no real mouse.

#include "app_log.hpp"
#include "settings_model.hpp"
#include "tray_app.hpp"

#include "os_integration/input_sink.hpp"

#include <filesystem>
#include <fstream>
#include <future>
#include <sstream>
#include <stdexcept>
#include <string>

namespace osi::app {

struct TrayAppTestAccess {
    explicit TrayAppTestAccess(TrayApp& app) : app_(app) {
        auto owned = std::make_unique<RecordingInputSink>();
        sink = owned.get();
        app_.sink_ = std::move(owned);
        app_.controller_ = std::make_unique<OsController>(
            app_.settings_, ScreenGeometry{{0, 0, 1920, 1080}, {0, 0, 1920, 1080}}, *app_.sink_);
        app_.controller_->set_active(true);
        app_.ready_ = true;
    }
    void frames(HandGesture gesture, int count) {
        // These tests use Pinch as "a held button". Under the product default
        // (seven_class) that held-button gesture is a fist, sent on the wire as
        // 100 + class (102); raw legacy states are rejected fail-closed.
        std::int32_t state = static_cast<std::int32_t>(gesture);
        if (gesture == HandGesture::Pinch && app_.settings_.gestures.hand_model == HandModel::SevenClass) {
            state = hand7_wire::encode(static_cast<std::int32_t>(Hand7Gesture::Fist));
        }
        for (int i = 0; i < count; ++i) {
            FramePayload frame;
            frame.timestamp_seconds = t_;
            frame.hand = {NormalizedPoint{0.5, 0.5}, state};
            app_.submit_frame(frame);
            t_ += 1.0 / 32.0;
        }
    }
    void stall() {
        app_.last_frame_at_ = 0.0; // long ago on the steady clock
        app_.stale_reported_ = false;
        app_.check_stale_input();
    }
    void timer_retry() { app_.retry_stuck_buttons(); }
    void use_settings_file(const std::filesystem::path& path) {
        app_.options_.settings_path = path;
        app_.settings_ = load_settings_file(path).settings;
    }
    void menu_smoothing() {
        app_.change_settings([](Settings& s) { apply_smoothing_preset(s, SmoothingPreset::Smooth); }, "smoothing");
    }
    void reload() { app_.reload_settings(); }
    void startup() { app_.apply_startup_activation(); }
    bool saved_start_active() const { return app_.settings_.app.start_active; }
    double wink() const { return app_.settings_.gestures.wink_onset_seconds; }
    bool event_posted() const { return app_.release_event_posted_.load(); }
    bool active() { return app_.controller_->active(); }
    LiveView live() { return app_.live_view(); }
    // What the UI thread sees while the frame thread is sending input.
    LiveView live_while_busy() {
        const std::lock_guard<std::mutex> lock(app_.mutex_);
        return std::async(std::launch::async, [this] { return app_.live_view(); }).get();
    }
    void pause() { app_.controller_->set_active(false); }
    void eyes(EyeState eye, int count) {
        for (int i = 0; i < count; ++i) {
            FramePayload frame;
            frame.timestamp_seconds = t_;
            frame.gaze = {NormalizedPoint{0.5, 0.5}, static_cast<std::int32_t>(eye)};
            app_.submit_frame(frame);
            t_ += 1.0 / 32.0;
        }
    }
    bool pending() const { return app_.controller_->release_pending(); }

    RecordingInputSink* sink = nullptr;

private:
    TrayApp& app_;
    double t_ = 0.0;
};

} // namespace osi::app

namespace {

using namespace osi;
using namespace osi::app;

void require(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

const std::filesystem::path& test_log() {
    static const std::filesystem::path path = [] {
        auto file = std::filesystem::temp_directory_path() /
                    ("handeye_tray_test_" + std::to_string(GetCurrentProcessId()) + ".log");
        AppLog::open(file);
        return file;
    }();
    return path;
}

std::string log_text() {
    std::ifstream in(test_log(), std::ios::binary);
    std::ostringstream text;
    text << in.rdbuf();
    return text.str();
}

// What one stale-input check wrote to the log.
std::string stall_and_read(TrayAppTestAccess& access) {
    const std::size_t before = log_text().size();
    access.stall();
    return log_text().substr(before);
}

std::filesystem::path settings_test_file(const char* name) {
    return std::filesystem::temp_directory_path() /
           ("handeye_tray_" + std::to_string(GetCurrentProcessId()) + "_" + name + ".ini");
}

void write_text_file(const std::filesystem::path& path, const std::string& text) {
    std::ofstream(path, std::ios::binary | std::ios::trunc) << text;
}

std::string read_text_file(const std::filesystem::path& path) {
    std::ifstream in(path, std::ios::binary);
    std::ostringstream text;
    text << in.rdbuf();
    return text.str();
}

void remove_with_backup(const std::filesystem::path& path) {
    auto backup = path;
    backup += ".bak";
    std::filesystem::remove(path);
    std::filesystem::remove(backup);
}

} // namespace

namespace osi_tray_tests {

void menu_change_keeps_external_edits() {
    test_log();
    const auto path = settings_test_file("merge");
    write_text_file(path, serialize_settings(Settings{}));
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    access.use_settings_file(path);
    Settings external;
    external.gestures.wink_onset_seconds = 0.41; // the tester saves
    write_text_file(path, serialize_settings(external));
    access.menu_smoothing();
    const auto saved = load_settings_file(path).settings;
    remove_with_backup(path);
    require(saved.gestures.wink_onset_seconds == 0.41, "menu change overwrote the external edit");
    require(detect_smoothing_preset(saved) == SmoothingPreset::Smooth, "menu change not saved");
}

void invalid_file_is_never_overwritten() {
    test_log();
    const auto path = settings_test_file("invalid");
    const std::string broken = "[mapping]\ngaze_region = 0.71 0.33 0.29 0.08\n[hand_filter]\nbeta = oops\n";
    write_text_file(path, broken);
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    access.use_settings_file(path);
    access.menu_smoothing();
    const std::string after = read_text_file(path);
    remove_with_backup(path);
    require(after == broken, "a file with errors was overwritten");
}

void invalid_reload_keeps_running_settings() {
    test_log();
    const auto path = settings_test_file("reload");
    Settings good;
    good.gestures.wink_onset_seconds = 0.41;
    write_text_file(path, serialize_settings(good));
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    access.use_settings_file(path);
    const std::string broken = "[gestures]\nwink_onset_seconds = oops\n";
    write_text_file(path, broken);
    access.reload();
    const std::string after = read_text_file(path);
    remove_with_backup(path);
    require(access.wink() == 0.41 && after == broken, "a bad reload replaced good settings");
}

void stale_log_reports_refused_release() {
    test_log();
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    access.frames(HandGesture::Pinch, 6);
    access.sink->fail_releases = true;
    const std::string text = stall_and_read(access);
    require(access.pending(), "setup: release not pending");
    require(text.find("refused") != std::string::npos, "refusal not logged: " + text);
    require(text.find("was released") == std::string::npos, "claimed a release that failed: " + text);
    access.sink->fail_releases = false;
    access.timer_retry();
    require(!access.pending(), "timer did not retry");
}

void stale_log_reports_successful_release() {
    test_log();
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    access.frames(HandGesture::Pinch, 6);
    const std::string text = stall_and_read(access);
    require(text.find("held button was released") != std::string::npos, "release not logged: " + text);
}

void stale_log_reports_nothing_held() {
    test_log();
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    access.frames(HandGesture::Neutral, 2);
    const std::string text = stall_and_read(access);
    require(text.find("no button was held") != std::string::npos, "wrong message: " + text);
}

void release_event_rearms_for_each_stuck_episode() {
    test_log();
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    for (int episode = 0; episode < 2; ++episode) {
        access.frames(HandGesture::Pinch, 8);
        require(!access.event_posted(), "flag set before anything was stuck");
        access.sink->fail_releases = true;
        // Fist release takes 0.20 s after the end of the gesture (+ glitch filter),
        // so give the neutral state enough frames to actually request ButtonUp.
        access.frames(HandGesture::Neutral, 12);
        require(access.pending() && access.event_posted(), "stuck episode not flagged");
        access.timer_retry();
        require(access.event_posted(), "flag cleared while still stuck");
        access.sink->fail_releases = false;
        access.timer_retry();
        require(!access.pending() && !access.event_posted(), "flag not cleared after the release");
    }
}

void eye_closure_never_resumes_the_tray() {
    test_log();
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    access.pause();
    for (int round = 0; round < 3; ++round) {
        access.eyes(EyeState::SustainedClosure, 45);
        access.eyes(EyeState::Neutral, 10);
    }
    require(!access.active(), "eye closure resumed the tray");
}

// Policy Decision 1: a saved start_active = true never starts control, with
// real output or in a dry run, in a current or a version 1 file.
void saved_start_active_never_starts_control() {
    test_log();
    const auto path = settings_test_file("start_active");
    Settings saved;
    saved.app.start_active = true;
    const std::string current = serialize_settings(saved);
    const std::string version1 = "[app]\nstart_active = true\n";
    for (const std::string& text : {current, version1}) {
        for (const bool dry_run : {false, true}) {
            write_text_file(path, text);
            TrayOptions options;
            options.dry_run = dry_run;
            TrayApp app(GetModuleHandleW(nullptr), options);
            TrayAppTestAccess access(app);
            access.pause(); // as a freshly built controller
            access.use_settings_file(path);
            require(access.saved_start_active(), "setup: start_active = true was not loaded");
            const std::size_t before = log_text().size();
            access.startup();
            const std::string logged = log_text().substr(before);
            require(!access.active(), "a saved start_active = true started control");
            require(logged.find("start_active = true is ignored") != std::string::npos,
                    "the ignored setting was not logged: " + logged);
            access.frames(HandGesture::Pinch, 8);
            access.frames(HandGesture::Neutral, 4);
            require(access.sink->events.empty(), "input was sent after startup");
            require(read_text_file(path) == text, "startup rewrote the settings file");
        }
    }
    remove_with_backup(path);
}

// The explicit command-line opt-in (--active / --start-active) still works,
// whatever the file says; without it, control stays paused.
void only_the_command_line_starts_control() {
    test_log();
    const auto path = settings_test_file("start_cli");
    for (const bool command_line : {false, true}) {
        for (const bool saved_value : {false, true}) {
            Settings saved;
            saved.app.start_active = saved_value;
            write_text_file(path, serialize_settings(saved));
            TrayOptions options;
            options.start_active = command_line;
            TrayApp app(GetModuleHandleW(nullptr), options);
            TrayAppTestAccess access(app);
            access.pause();
            access.use_settings_file(path);
            access.startup();
            require(access.active() == command_line,
                    std::string("command line ") + (command_line ? "on" : "off") + ", saved " +
                        (saved_value ? "true" : "false") + ": control " +
                        (access.active() ? "started" : "stayed paused"));
        }
    }
    remove_with_backup(path);
}

// Every control of the main window: shows the setting, changes only its own, stays valid at both ends and resets.
void settings_window_controls_are_consistent() {
    for (const SettingsPage& page : settings_pages()) {
        for (const Control& c : page.controls) {
            std::string label;
            for (const wchar_t letter : c.label) {
                label += static_cast<char>(letter);
            }
            const bool slider = c.kind == Control::Kind::Slider;
            const double low = slider ? c.min : 0.0;
            const double high = slider ? c.max : c.kind == Control::Kind::Toggle ? 1.0 : static_cast<double>(c.options.size() - 1);
            const Settings defaults;
            const double initial = c.get(defaults);
            require(initial >= low && initial <= high, label + ": the default is outside the control");
            for (const double value : {low, high, slider ? low + c.step : low}) {
                Settings s;
                c.set(s, value);
                require(std::abs(c.get(s) - value) < 0.02, label + ": shows a different value than was set");
                const auto problems = validate(s);
                require(problems.empty(), label + ": " + (problems.empty() ? "" : problems.front()));
                const auto loaded = parse_settings(serialize_settings(s));
                require(loaded.warnings.empty() && std::abs(c.get(loaded.settings) - value) < 0.02,
                        label + ": lost when saved and loaded");
                for (const Control& other : page.controls) {
                    require(&other == &c || other.get(s) == other.get(defaults), label + " changed another setting");
                }
                reset_page(page, s);
                require(serialize_settings(s) == serialize_settings(defaults), label + ": reset left something changed");
            }
        }
    }
}

void hand_and_gaze_ranges_keep_their_calibration() {
    Settings s;
    s.mapping.hand_region = {0.8, 0.3, 0.4, 0.5}; // mirrored, twice as wide as high
    s.mapping.gaze_region = {0.7, 0.6, 0.3, 0.8};
    const Control& reach = settings_pages()[1].controls[0];
    reach.set(s, 60.0);
    const InputRegion& r = s.mapping.hand_region;
    require(std::abs(r.x_min - 0.9) < 1e-6 && std::abs(r.x_max - 0.3) < 1e-6 && std::abs(r.y_min - 0.25) < 1e-6 &&
                std::abs(r.y_max - 0.55) < 1e-6,
            "resizing the hand range moved, flipped or distorted it");

    std::vector<NormalizedPoint> samples(kMinCentreSamples - 1, NormalizedPoint{0.6, 0.5});
    require(!centre_gaze(s, samples), "centred from too few samples");
    samples.push_back({0.0, 1.0}); // a blink
    require(centre_gaze(s, samples), "not centred");
    const InputRegion& g = s.mapping.gaze_region;
    require(std::abs(g.x_min - 0.8) < 1e-6 && std::abs(g.x_max - 0.4) < 1e-6 && std::abs(g.y_min - 0.4) < 1e-6 &&
                std::abs(g.y_max - 0.6) < 1e-6 && s.mapping.gaze_calibrated,
            "the gaze range is not centred on the samples");
}

void how_to_use_follows_the_settings() {
    const auto has = [](const Settings& s, const wchar_t* action) {
        for (const auto& row : how_to_use(s, true)) {
            if (row.first == action) {
                return true;
            }
        }
        return false;
    };
    Settings s;
    // Default: 7-class C10 model -> fist hold-to-drag and palm pause; no Pinch row;
    // PR B (peace right-click, like/dislike scroll) is off by default.
    require(has(s, L"Wink") && has(s, L"Fist") && has(s, L"Open palm") && has(s, L"Eyes") &&
                has(s, L"Index finger"),
            "seven_class defaults");
    require(!has(s, L"Pinch") && !has(s, L"Peace sign") && !has(s, L"Like / dislike"),
            "seven_class default must not list dormant/PR B gestures");
    s.gestures.hand7.peace_right_click = true;
    s.gestures.hand7.like_dislike_scroll = true;
    require(has(s, L"Peace sign") && has(s, L"Like / dislike"), "PR B rows appear only when enabled");
    // Dormant three_class keeps the legacy Pinch / fist_action rows.
    Settings legacy;
    legacy.gestures.hand_model = HandModel::ThreeClass;
    require(has(legacy, L"Pinch") && has(legacy, L"Fist") && !has(legacy, L"Open palm"), "legacy three_class listing");
    s.gestures.wink_clicks = false;
    s.gestures.hand7.peace_right_click = false;
    s.gestures.hand7.like_dislike_scroll = false;
    s.mapping.cursor_source = CursorSourceMode::HandOnly;
    require(!has(s, L"Wink") && !has(s, L"Eyes") && has(s, L"Fist") && has(s, L"Open palm"),
            "switched-off eye gestures are not listed");
}

// The preview shows position and gestures while paused, and sends nothing.
void live_view_works_while_paused() {
    TrayApp app(GetModuleHandleW(nullptr), TrayOptions{});
    TrayAppTestAccess access(app);
    access.pause();
    access.frames(HandGesture::Pinch, 8);
    const LiveView view = access.live();
    require(view.status == AppStatus::Paused && !view.active, "status");
    // Default seven_class: the tester "Pinch" helper is sent as a fist on the wire.
    require(view.source == CursorSource::Hand && view.cursor && view.hand == HandGesture::Fist, "hand not shown");
    require(access.sink->events.empty(), "input was sent while paused");
    require(access.live_while_busy() == view, "the UI thread needs the frame thread's lock");
    access.eyes(EyeState::Neutral, 20);
    require(access.live().gaze.has_value() && access.live().source == CursorSource::Gaze, "gaze not shown");
    const double seen_at = access.live().gaze_seconds;
    require(access.live().gaze_seconds == seen_at, "the same frame looks like a new one");
    access.eyes(EyeState::Neutral, 1);
    require(access.live().gaze_seconds > seen_at, "a new frame looks like the old one");
    access.eyes(EyeState::LeftWink, 1);
    require(!access.live().gaze, "a closed eye would be used for centring");
}

} // namespace osi_tray_tests
