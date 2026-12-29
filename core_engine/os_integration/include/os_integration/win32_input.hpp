#pragma once

// Windows-only. Build with WIN32_LEAN_AND_MEAN and NOMINMAX (the CMake
// target sets both).
#include "os_integration/input_sink.hpp"
#include "os_integration/settings.hpp"
#include "os_integration/types.hpp"

#include <windows.h>

#include <array>
#include <filesystem>
#include <optional>
#include <string>
#include <vector>

namespace osi::win32 {

// Stamped into INPUT::mi.dwExtraInfo so our own events can be recognised
// (e.g. by a low-level mouse hook). "HEO5": HandEye OS, Engineer 5.
inline constexpr ULONG_PTR kInjectedInputTag = 0x48454F35;

// Absolute move across the whole virtual desktop.
INPUT make_move_input(AbsolutePoint absolute) noexcept;
INPUT make_button_input(MouseButton button, ButtonAction action) noexcept;

// Sends mouse input through SendInput. SendInput fails (returns 0) when
// User Interface Privilege Isolation blocks it, e.g. while an elevated
// window has focus and this process is not elevated.
class InputInjector final : public IInputSink {
public:
    bool move_to(PixelPoint pixel, AbsolutePoint absolute) noexcept override;
    bool button(MouseButton button, ButtonAction action) noexcept override;
    bool scroll(int delta) noexcept override;
    void held_buttons_changed(const std::array<bool, kMouseButtonCount>& held) noexcept override;
    // Down and up in a single SendInput call so no other input interleaves.
    // SendInput reports how many events it inserted, so a click whose release
    // was dropped is reported as PressedOnly and the controller releases it later.
    ClickResult click(MouseButton button) noexcept override;
};

// ------------------------------------------------------------ displays

struct MonitorInfo {
    ScreenRect bounds;
    ScreenRect work_area; // excludes the taskbar
    bool primary = false;
    std::wstring device_name;
};

// Call once, before any window or geometry query, so all coordinates are
// physical pixels on every monitor (otherwise Windows scales them per DPI).
void enable_per_monitor_dpi_awareness() noexcept;

std::vector<MonitorInfo> enumerate_monitors();
ScreenRect virtual_desktop_rect() noexcept;
ScreenRect primary_monitor_rect() noexcept;
ScreenGeometry query_screen_geometry(ScreenTarget target) noexcept;

std::optional<PixelPoint> cursor_position() noexcept;

// FormatMessage text for GetLastError() values.
std::wstring last_error_message(DWORD error);

// --------------------------------------------------- held-button ledger (PR A)
// Written by the owning core_engine process whenever a held button changes.
// Launcher reads it after core_engine exits to inject UP only for buttons this
// app actually pressed AND that are physically down (GetAsyncKeyState).
struct HeldButtonLedger {
    DWORD pid = 0;
    ULONGLONG boot_ms = 0;
    ULONGLONG timestamp_ms = 0;
    int held_mask = 0; // bit 0 left, 1 right, 2 middle
};

std::filesystem::path held_button_ledger_path() noexcept;
bool write_held_button_ledger(const std::array<bool, kMouseButtonCount>& held) noexcept;
bool read_held_button_ledger(HeldButtonLedger& out) noexcept;
// Pure decision helper for unit tests (fake clock / physical state).
bool ledger_should_release(int held_mask, bool pid_alive, bool boot_valid,
                           ULONGLONG ledger_ts, ULONGLONG now_ts,
                           bool physical_down) noexcept;
// Called by HandEye.exe after core_engine exits.
void release_held_buttons_on_exit() noexcept;

} // namespace osi::win32
