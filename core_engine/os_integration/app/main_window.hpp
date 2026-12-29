#pragma once

#include "settings_model.hpp"

#include "os_integration/os_controller.hpp"

#include <windows.h>

#include <array>
#include <functional>
#include <optional>
#include <string>
#include <vector>

namespace osi::app {

enum class AppStatus : int { Waiting, Paused, Active, Yielding, Calibrating, Count };

// What the tracking sees right now, for the live preview. It also works while control is paused.
struct LiveView {
    AppStatus status = AppStatus::Waiting;
    bool active = false;
    bool dry_run = false;
    CursorSource source = CursorSource::None;
    std::optional<PixelPoint> cursor; // where the cursor is, or would be
    ScreenRect screen{0, 0, 1920, 1080};
    HandModel model = HandModel::Unknown;
    HandGesture hand = HandGesture::Neutral;   // 3-class model
    Hand7Class hand7 = Hand7Class::None;       // 7-class model
    EyeState eye = EyeState::Neutral;
    // An observation with the eyes open, and its frame's time, for centring. Not compared.
    std::optional<NormalizedPoint> gaze;
    double gaze_seconds = 0.0;
};
bool operator==(const LiveView& a, const LiveView& b) noexcept;

// The app's window: state, controls and every setting. Changes apply at once. Closing it leaves HandEye running.
// Lives on the tray's UI thread.
class MainWindow {
public:
    enum class Command { Toggle, CalibrateHand, CalibrateGaze, CalibrateEyes, OpenLog, Quit };
    struct Host {
        std::function<Settings()> settings;
        std::function<void(const std::function<void(Settings&)>& edit)> change;
        std::function<LiveView()> live;
        std::function<void(Command)> command;
        std::function<void()> closed;
        bool hotkey = true; // Ctrl+Alt+P works
    };

    MainWindow(HINSTANCE instance, Host host);
    ~MainWindow();
    MainWindow(const MainWindow&) = delete;
    MainWindow& operator=(const MainWindow&) = delete;

    void show();    // opens it, or brings it to the front
    void refresh(); // settings changed elsewhere
    [[nodiscard]] HWND handle() const noexcept { return hwnd_; }

private:
    struct Item { // something that can be clicked or focused
        enum class Type { Page, Toggle, Control, Command, Reset, Centre } type;
        RECT box;       // where it reacts
        int index = 0;  // page, control or Command
        std::wstring text;
        bool enabled = true;
    };

    static LRESULT CALLBACK window_proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam);
    LRESULT handle(UINT message, WPARAM wparam, LPARAM lparam);

    int px(int value) const { return MulDiv(value, scale_, 96); }
    RECT box(int left, int top, int right, int bottom) const { return {px(left), px(top), px(right), px(bottom)}; }
    void set_scale(UINT dpi);
    void layout();
    void repaint();
    void tick();
    void tick_centring();

    void paint(HDC target, const RECT& dirty);
    void paint_navigation(HDC dc);
    void paint_home(HDC dc);
    void paint_page(HDC dc);
    void paint_control(HDC dc, const Item& item);
    void paint_button(HDC dc, const Item& item, bool primary);
    void text(HDC dc, const std::wstring& value, const RECT& where, int points, bool bold, COLORREF colour,
              UINT format = DT_SINGLELINE | DT_VCENTER | DT_END_ELLIPSIS);

    const SettingsPage* page() const;
    const Control& control(const Item& item) const { return page()->controls[static_cast<std::size_t>(item.index)]; }
    RECT value_box(const Item& item) const; // the part of a row that holds the choice, switch or slider track
    int item_at(POINT point) const;
    bool focused(const Item& item) const;
    void open_page(int index);
    void press(POINT point);
    void drag_to(int x);
    void activate(const Item& item);
    void step(const Item& item, int direction);
    void preview(const Item& item, double value); // shown, not applied yet
    void commit();
    void on_key(WPARAM key);

    HINSTANCE instance_;
    Host host_;
    HWND hwnd_ = nullptr;
    HICON icon_ = nullptr;
    int scale_ = 96;
    std::array<HFONT, 8> fonts_{};

    int page_ = 0; // 0 = Home, then settings_pages()
    std::vector<Item> items_;
    int focus_ = 0;
    int hot_ = -1;
    bool keyboard_ = false; // show the focus frame only for keyboard users
    int pressed_ = -1;
    Settings settings_;
    LiveView live_;
    struct Pending {
        int control;
        double value;
        Settings before;
    };
    std::optional<Pending> pending_;
    ULONGLONG reset_armed_until_ = 0;
    ULONGLONG centring_until_ = 0; // 0 = not centring
    std::vector<NormalizedPoint> centre_samples_;
    double centre_last_ = 0.0; // frame time of the last sample
    std::wstring note_; // replaces the page's introduction
};

} // namespace osi::app
