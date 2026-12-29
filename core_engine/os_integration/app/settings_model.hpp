#pragma once

#include "os_integration/settings.hpp"

#include <cstddef>
#include <functional>
#include <string>
#include <utility>
#include <vector>

namespace osi::app {

// One setting as the settings window shows it. The window only draws and edits these; what a value means is here.
struct Control {
    enum class Kind { Choice, Toggle, Slider };

    Kind kind;
    std::wstring label, help;
    std::vector<std::wstring> options; // Choice
    double min = 0.0, max = 1.0, step = 1.0; // Slider
    std::function<std::wstring(double)> text; // Slider: the value in words
    std::function<double(const Settings&)> get; // Choice: the option's index, -1 = a value set by hand in the file
    std::function<void(Settings&, double)> set;
    std::function<void(Settings&)> reset; // empty: set() the default value
    std::function<bool(const Settings&)> enabled = [](const Settings&) { return true; };
};

struct SettingsPage {
    std::wstring title, intro;
    std::vector<Control> controls;
};

const std::vector<SettingsPage>& settings_pages(); // Cursor, Hand, Eyes
void reset_page(const SettingsPage& page, Settings& settings);

// Moves the gaze range so that the middle of `samples` is the middle of the screen; its size stays.
// False (nothing changed) with too few samples to trust.
inline constexpr std::size_t kMinCentreSamples = 10;
bool centre_gaze(Settings& settings, std::vector<NormalizedPoint> samples);

// "Fist" -> "Left click; keep it closed and move to drag", for these settings.
std::vector<std::pair<std::wstring, std::wstring>> how_to_use(const Settings& settings, bool hotkey,
                                                             HandModel model = HandModel::Hand7);

} // namespace osi::app
