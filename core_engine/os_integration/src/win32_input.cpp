#include "os_integration/win32_input.hpp"

#include <array>
#include <cstdio>

namespace osi::win32 {
namespace {

DWORD button_flag(MouseButton button, ButtonAction action) noexcept {
    const bool down = action == ButtonAction::Down;
    switch (button) {
    case MouseButton::Left:
        return down ? MOUSEEVENTF_LEFTDOWN : MOUSEEVENTF_LEFTUP;
    case MouseButton::Right:
        return down ? MOUSEEVENTF_RIGHTDOWN : MOUSEEVENTF_RIGHTUP;
    case MouseButton::Middle:
        return down ? MOUSEEVENTF_MIDDLEDOWN : MOUSEEVENTF_MIDDLEUP;
    }
    return 0;
}

ScreenRect to_rect(const RECT& r) noexcept {
    return {r.left, r.top, r.right - r.left, r.bottom - r.top};
}

BOOL CALLBACK collect_monitor(HMONITOR monitor, HDC, LPRECT, LPARAM data) {
    auto* monitors = reinterpret_cast<std::vector<MonitorInfo>*>(data);
    MONITORINFOEXW info{};
    info.cbSize = sizeof(info);
    if (GetMonitorInfoW(monitor, &info)) {
        monitors->push_back({to_rect(info.rcMonitor), to_rect(info.rcWork),
                             (info.dwFlags & MONITORINFOF_PRIMARY) != 0, info.szDevice});
    }
    return TRUE;
}

} // namespace

INPUT make_move_input(AbsolutePoint absolute) noexcept {
    INPUT input{};
    input.type = INPUT_MOUSE;
    input.mi.dx = absolute.x;
    input.mi.dy = absolute.y;
    input.mi.dwFlags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK;
    input.mi.dwExtraInfo = kInjectedInputTag;
    return input;
}

INPUT make_button_input(MouseButton button, ButtonAction action) noexcept {
    INPUT input{};
    input.type = INPUT_MOUSE;
    input.mi.dwFlags = button_flag(button, action);
    input.mi.dwExtraInfo = kInjectedInputTag;
    return input;
}

INPUT make_scroll_input(int delta) noexcept {
    INPUT input{};
    input.type = INPUT_MOUSE;
    input.mi.dwFlags = MOUSEEVENTF_WHEEL;
    input.mi.mouseData = static_cast<DWORD>(static_cast<int>(delta));
    input.mi.dwExtraInfo = kInjectedInputTag;
    return input;
}

bool InputInjector::move_to(PixelPoint, AbsolutePoint absolute) noexcept {
    INPUT input = make_move_input(absolute);
    return SendInput(1, &input, sizeof(INPUT)) == 1;
}

bool InputInjector::button(MouseButton which, ButtonAction action) noexcept {
    INPUT input = make_button_input(which, action);
    return SendInput(1, &input, sizeof(INPUT)) == 1;
}

bool InputInjector::scroll(int delta) noexcept {
    if (delta == 0) return true;
    INPUT input = make_scroll_input(delta);
    return SendInput(1, &input, sizeof(INPUT)) == 1;
}

void InputInjector::held_buttons_changed(const std::array<bool, kMouseButtonCount>& held) noexcept {
    write_held_button_ledger(held);
}

ClickResult InputInjector::click(MouseButton which) noexcept {
    std::array<INPUT, 2> inputs{make_button_input(which, ButtonAction::Down),
                                make_button_input(which, ButtonAction::Up)};
    const UINT inserted = SendInput(static_cast<UINT>(inputs.size()), inputs.data(), sizeof(INPUT));
    if (inserted == inputs.size()) {
        return ClickResult::Clicked;
    }
    return inserted == 0 ? ClickResult::Refused : ClickResult::PressedOnly;
}

void enable_per_monitor_dpi_awareness() noexcept {
    // Windows 10 1703+. Falls back silently on older systems or when a
    // manifest already set the awareness.
    if (!SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)) {
        SetProcessDPIAware();
    }
}

std::vector<MonitorInfo> enumerate_monitors() {
    std::vector<MonitorInfo> monitors;
    EnumDisplayMonitors(nullptr, nullptr, collect_monitor, reinterpret_cast<LPARAM>(&monitors));
    return monitors;
}

ScreenRect virtual_desktop_rect() noexcept {
    return {GetSystemMetrics(SM_XVIRTUALSCREEN), GetSystemMetrics(SM_YVIRTUALSCREEN),
            GetSystemMetrics(SM_CXVIRTUALSCREEN), GetSystemMetrics(SM_CYVIRTUALSCREEN)};
}

ScreenRect primary_monitor_rect() noexcept {
    const HMONITOR monitor = MonitorFromPoint(POINT{0, 0}, MONITOR_DEFAULTTOPRIMARY);
    MONITORINFO info{};
    info.cbSize = sizeof(info);
    if (GetMonitorInfoW(monitor, &info)) {
        return to_rect(info.rcMonitor);
    }
    return {0, 0, GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN)};
}

ScreenGeometry query_screen_geometry(ScreenTarget target) noexcept {
    const ScreenRect desktop = virtual_desktop_rect();
    return {desktop, target == ScreenTarget::VirtualDesktop ? desktop : primary_monitor_rect()};
}

std::optional<PixelPoint> cursor_position() noexcept {
    POINT point{};
    if (!GetCursorPos(&point)) {
        return std::nullopt;
    }
    return PixelPoint{point.x, point.y};
}

std::wstring last_error_message(DWORD error) {
    wchar_t* buffer = nullptr;
    const DWORD length = FormatMessageW(
        FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS,
        nullptr, error, 0, reinterpret_cast<wchar_t*>(&buffer), 0, nullptr);
    std::wstring message = length != 0 ? std::wstring(buffer, length) : L"unknown error";
    if (buffer != nullptr) {
        LocalFree(buffer);
    }
    while (!message.empty() && (message.back() == L'\n' || message.back() == L'\r')) {
        message.pop_back();
    }
    return message + L" (" + std::to_wstring(error) + L")";
}

// ------------------------------------------------------- held-button ledger
std::filesystem::path held_button_ledger_path() noexcept {
    std::error_code ec;
    auto path = std::filesystem::temp_directory_path(ec) / "HandEye" / "held_buttons_ledger.txt";
    if (ec) return std::filesystem::path("held_buttons_ledger.txt");
    return path;
}

bool write_held_button_ledger(const std::array<bool, kMouseButtonCount>& held) noexcept {
    HeldButtonLedger ledger;
    ledger.pid = GetCurrentProcessId();
    ledger.boot_ms = GetTickCount64(); // boot-relative monotonic uptime at process start
    ledger.timestamp_ms = GetTickCount64();
    for (std::size_t i = 0; i < held.size(); ++i)
        if (held[i]) ledger.held_mask |= (1 << static_cast<int>(i));
    std::error_code ec;
    const auto path = held_button_ledger_path();
    std::filesystem::create_directories(path.parent_path(), ec);
    if (ec) return false;
    FILE* fp = nullptr;
    if (_wfopen_s(&fp, path.wstring().c_str(), L"w") != 0 || fp == nullptr) return false;
    const int written = std::fprintf(fp, "pid=%lu\nboot_ms=%llu\ntimestamp_ms=%llu\nheld_mask=%d\n",
                                     static_cast<unsigned long>(ledger.pid),
                                     static_cast<unsigned long long>(ledger.boot_ms),
                                     static_cast<unsigned long long>(ledger.timestamp_ms),
                                     ledger.held_mask);
    std::fclose(fp);
    return written > 0;
}

bool read_held_button_ledger(HeldButtonLedger& out) noexcept {
    const auto path = held_button_ledger_path();
    FILE* fp = nullptr;
    if (_wfopen_s(&fp, path.wstring().c_str(), L"r") != 0 || fp == nullptr) return false;
    char line[256];
    bool ok = true;
    while (std::fgets(line, sizeof line, fp) != nullptr) {
        unsigned long pid = 0; unsigned long long boot = 0, ts = 0; int mask = 0;
        if (::sscanf_s(line, "pid=%lu", &pid) == 1) out.pid = static_cast<DWORD>(pid);
        else if (::sscanf_s(line, "boot_ms=%llu", &boot) == 1) out.boot_ms = static_cast<ULONGLONG>(boot);
        else if (::sscanf_s(line, "timestamp_ms=%llu", &ts) == 1) out.timestamp_ms = static_cast<ULONGLONG>(ts);
        else if (::sscanf_s(line, "held_mask=%d", &mask) == 1) out.held_mask = mask;
        else ok = false;
    }
    std::fclose(fp);
    return ok && out.pid != 0 && out.held_mask >= 0 && out.held_mask <= 7;
}

bool ledger_should_release(int held_mask, bool pid_alive, bool boot_valid,
                           ULONGLONG ledger_ts, ULONGLONG now_ts,
                           bool physical_down) noexcept {
    return held_mask != 0 && !pid_alive && boot_valid &&
           ledger_ts <= now_ts && physical_down;
}

static bool pid_is_alive(DWORD pid) noexcept {
    HANDLE proc = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (proc == nullptr) return false;
    DWORD code = 0;
    const bool running = GetExitCodeProcess(proc, &code) != FALSE && code == STILL_ACTIVE;
    CloseHandle(proc);
    return running;
}

static bool physical_button_down(int bit) noexcept {
    const int vk = bit == 0 ? VK_LBUTTON : (bit == 1 ? VK_RBUTTON : VK_MBUTTON);
    return (GetAsyncKeyState(vk) & 0x8000) != 0;
}

void release_held_buttons_on_exit() noexcept {
    HeldButtonLedger ledger;
    if (!read_held_button_ledger(ledger)) return;
    const ULONGLONG now = GetTickCount64();
    const bool boot_valid = ledger.boot_ms <= now && ledger.timestamp_ms <= now;
    const bool alive = pid_is_alive(ledger.pid);
    for (int bit = 0; bit < static_cast<int>(kMouseButtonCount); ++bit) {
        if ((ledger.held_mask & (1 << bit)) == 0) continue;
        if (!ledger_should_release(ledger.held_mask, alive, boot_valid,
                                   ledger.timestamp_ms, now, physical_button_down(bit))) continue;
        const MouseButton button = bit == 0 ? MouseButton::Left
                                 : (bit == 1 ? MouseButton::Right : MouseButton::Middle);
        INPUT input = make_button_input(button, ButtonAction::Up);
        SendInput(1, &input, sizeof(INPUT));
    }
    HeldButtonLedger cleared;
    cleared.pid = GetCurrentProcessId();
    cleared.boot_ms = now;
    cleared.timestamp_ms = now;
    cleared.held_mask = 0;
    std::error_code ec;
    const auto path = held_button_ledger_path();
    std::filesystem::create_directories(path.parent_path(), ec);
    FILE* fp = nullptr;
    if (_wfopen_s(&fp, path.wstring().c_str(), L"w") == 0 && fp != nullptr) {
        std::fprintf(fp, "pid=%lu\nboot_ms=%llu\ntimestamp_ms=%llu\nheld_mask=0\n",
                     static_cast<unsigned long>(cleared.pid),
                     static_cast<unsigned long long>(cleared.boot_ms),
                     static_cast<unsigned long long>(cleared.timestamp_ms));
        std::fclose(fp);
    }
}

} // namespace osi::win32
