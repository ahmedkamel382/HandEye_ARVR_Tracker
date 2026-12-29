#pragma once

#include "os_integration/cursor_stabilizer.hpp"
#include "os_integration/gesture_interpreter.hpp"
#include "os_integration/screen_mapper.hpp"

#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace osi {

enum class ScreenTarget : std::uint8_t { PrimaryMonitor, VirtualDesktop };

// 1: gaze y = 0.5 + pitch/60 (files written before the Y-sign fix; they have no settings_version).
// 2: gaze y = 0.5 - pitch/60. Version 1 gaze regions are converted on load (y -> 1 - y).
inline constexpr int kSettingsVersion = 2;

// Mirrors dsp::FilterConfig so this module does not depend on dsp_filter.
// Hand defaults match dsp::kInitialHandConfig; gaze defaults match dsp::kTunedGazeConfig.
struct FilterSettings {
    double min_cutoff_hz;
    double beta;
    double derivative_cutoff_hz;
    double speed_deadzone = 0.0;
};

struct MappingSettings {
    // Hand: the central 70% of the frame covers the whole screen.
    InputRegion hand_region{0.15, 0.15, 0.85, 0.85};
    // Gaze: centered around the HGB abs_pitch webcam-above-screen pitch offset (~-12 deg -> norm_y ~0.70)
    // until the calibration wizard measures the individual user.
    InputRegion gaze_region{0.25, 0.58, 0.75, 0.82};
    bool gaze_calibrated = false;
    CursorSourceMode cursor_source = CursorSourceMode::HandPreferred;
    ScreenTarget screen_target = ScreenTarget::PrimaryMonitor;
    double source_switch_seconds = 0.20;
};

struct StabilizationSettings {
    double anchor_lookback_seconds = 0.10; // hand
    // Gaze: the eyelid moves the estimate before the wink is recognised (0.08 s typical, up to 0.3 s and more in
    // recorded winks), so the cursor has to go back further than for a pinch.
    double gaze_lookback_seconds = 0.35;
    double gaze_steady_px = 30.0; // gaze movements up to this size do not move the cursor; 0 = off
    double post_click_hold_seconds = 0.15;
    double drag_threshold_px = 30.0;
};

struct AppSettings {
    int settings_version = kSettingsVersion; // the meaning of the saved values; always written as the current one
    bool start_active = false; // kept for old files; ignored at startup (only --active / --start-active)
    double physical_mouse_yield_seconds = 1.5;
    double stale_input_seconds = 0.5; // release buttons when frames stop arriving
    bool sounds = true; // a short sound when mouse control turns on or off
};

struct Settings {
    MappingSettings mapping;
    StabilizationSettings stabilization;
    GestureSettings gestures; // 3-class hand model, and the eyes
    Hand7Settings hand7;
    FilterSettings hand_filter{1.2, 4.0, 1.0, 0.0};
    FilterSettings gaze_filter{0.4, 8.0, 1.5, 0.15};
    AppSettings app;
};

// Whether an open palm clicks, with these settings.
bool palm_clicks(const Settings& settings) noexcept;

// Every problem found, as human-readable messages; empty means valid.
std::vector<std::string> validate(const Settings& settings);

struct SettingsLoadResult {
    Settings settings;
    std::vector<std::string> warnings; // unknown keys, malformed or out-of-range values
    // The first warning other than an unknown key, or why the file could not be
    // read. When set, `settings` is incomplete: never save it over that file.
    std::string error;
    // Non-empty when the file was written by an older version and was converted; says what changed.
    std::string migrated;
};

// INI-style "key = value" lines grouped in [sections] (a UTF-8 byte-order mark is accepted); '#' and ';' start
// comments. Never throws: a bad value keeps its default and adds a warning.
SettingsLoadResult parse_settings(std::string_view text);
std::string serialize_settings(const Settings& settings);

// A missing file yields defaults and no warnings.
SettingsLoadResult load_settings_file(const std::filesystem::path& path);
// Copies an existing file to "<path>.bak", writes to a temporary file, then
// replaces the target.
bool save_settings_file(const std::filesystem::path& path, const Settings& settings,
                        std::string* error = nullptr);

// Smoothing presets offered by the UI. Balanced uses hand (1.2, 4.0, 1.0, 0.0)
// and tuned gaze (0.4, 8.0, 1.5, 0.15); Smooth/Steady lowers cutoff & raises
// gaze speed_deadzone; Responsive/Quick raises cutoff & lowers speed_deadzone.
enum class SmoothingPreset : std::uint8_t { Responsive, Balanced, Smooth };
void apply_smoothing_preset(Settings& settings, SmoothingPreset preset) noexcept;
// The preset the current filter values match, if any.
std::optional<SmoothingPreset> detect_smoothing_preset(const Settings& settings) noexcept;

} // namespace osi
