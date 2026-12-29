#pragma once

#include "calibration_wizard.hpp"
#include "main_window.hpp"

#include "os_integration/os_controller.hpp"
#include "os_integration/physical_input_guard.hpp"
#include "os_integration/settings.hpp"

#include <windows.h>
#include <shellapi.h>

#include <array>
#include <atomic>
#include <filesystem>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <string>

namespace osi::app {

struct TrayOptions {
    bool dry_run = false;      // log mouse events instead of sending them
    bool start_active = false; // --active / --start-active: the only way to start active
    std::filesystem::path settings_path;
    std::filesystem::path log_path;
    std::optional<WizardKind> calibrate_on_start;
    // Called on the UI thread after the user changes settings (menu, wizard,
    // reload), so the host can rebuild its DSP filters from hand_filter /
    // gaze_filter.
    std::function<void(const Settings&)> on_settings_changed;
};

// Another program asks for the main window by sending this registered message to the window of class kTrayWindowClass.
inline constexpr wchar_t kTrayWindowClass[] = L"HandEyeTrayWindow";
inline constexpr wchar_t kShowWindowMessage[] = L"HandEyeShowWindow";

// System-tray host for the OS layer: drives OsController with the frames
// the core engine submits, and offers the main window (state, settings,
// calibration) and a short tray menu.
//
// Threads: run() owns every window and blocks in the message loop on its
// thread. The core engine calls submit_frame() from its own loop thread.
// `mutex_` guards settings_, controller_ and live_. The frame thread holds it
// while it sends input, and Windows makes that wait for our mouse hook on the
// UI thread: whatever the UI does regularly must only try the lock.
class TrayApp {
public:
    TrayApp(HINSTANCE instance, TrayOptions options);
    ~TrayApp();
    TrayApp(const TrayApp&) = delete;
    TrayApp& operator=(const TrayApp&) = delete;

    // Blocks until the user chooses Exit or request_exit() is called.
    int run();

    // Phase 4 hand-off from the core loop: one stabilized frame per new
    // observation. Safe to call from any thread; ignored until run() is ready.
    void submit_frame(const FramePayload& frame) noexcept;

    // Asks run() to return. Safe to call from any thread.
    void request_exit() noexcept;

    // Visible fail-closed notice: the 7-class hand model could not be loaded, so
    // gesture actions are disabled while cursor movement continues. Any thread.
    void report_hand_model_unavailable() noexcept;

private:
    friend struct TrayAppTestAccess; // tests/test_tray_app.cpp

    using Status = AppStatus;

    static LRESULT CALLBACK window_proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam);
    static LRESULT CALLBACK mouse_hook(int code, WPARAM wparam, LPARAM lparam);
    LRESULT handle(UINT message, WPARAM wparam, LPARAM lparam);

    bool initialize();
    void shutdown();

    // UI thread.
    void show_menu();
    void show_window();
    LiveView live_view(); // never waits for the frame thread; then it is the previous view
    void on_command(UINT id);
    void apply_startup_activation();
    void set_active(bool active, const char* reason);
    void refresh_status();
    void check_stale_input();
    void retry_stuck_buttons();
    void post_event(WPARAM event) noexcept;
    Status status(bool active) const;
    void notify(const std::wstring& title, const std::wstring& text, bool warning = false);
    bool add_tray_icon();
    bool change_settings(const std::function<void(Settings&)>& edit, const char* what); // true = saved
    void reload_settings();
    void start_wizard(WizardKind kind);
    void on_wizard_done();

    HINSTANCE instance_;
    TrayOptions options_;
    HWND hwnd_ = nullptr;
    NOTIFYICONDATAW icon_data_{};
    std::array<HICON, static_cast<std::size_t>(Status::Count)> icons_{};
    Status shown_status_ = Status::Count;
    std::wstring shown_tip_;
    UINT taskbar_created_ = 0;
    UINT show_window_message_ = 0;
    HHOOK hook_ = nullptr;
    bool hotkey_registered_ = false;
    bool shut_down_ = false;

    std::mutex mutex_;
    Settings settings_;
    std::unique_ptr<IInputSink> sink_;
    std::unique_ptr<OsController> controller_;
    std::optional<double> last_frame_timestamp_;
    LiveView live_; // the tracking part, from the last frame

    std::atomic<bool> ready_{false};
    std::atomic<HWND> post_target_{nullptr}; // hwnd_ for other threads; null once shut down
    std::atomic<bool> stale_reported_{false};
    PhysicalInputGuard guard_{1.5};
    SampleInbox inbox_;
    std::atomic<bool> wizard_running_{false};
    std::atomic<double> last_frame_at_{-1.0}; // steady seconds; -1 = never
    std::atomic<bool> first_frame_seen_{false};
    std::atomic<double> last_block_notice_{-100.0};
    bool stuck_button_notified_ = false; // UI thread only
    std::atomic<bool> release_event_posted_{false};
    std::atomic<bool> unknown_state_logged_{false};
    std::atomic<bool> mismatch_reported_{false};
    std::atomic<bool> hand_model_notice_posted_{false};

    LiveView last_view_; // UI thread only
    std::unique_ptr<MainWindow> window_;
    bool closed_notice_shown_ = false;

    std::unique_ptr<CalibrationWizard> wizard_;
    WizardKind wizard_kind_ = WizardKind::HandRange;
    std::optional<CalibrationWizard::Outcome> wizard_outcome_;
};

} // namespace osi::app
