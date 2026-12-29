#include "main_window.hpp"

#include <windowsx.h>
#include <dwmapi.h>
#include <objidl.h>
#include <shellapi.h>

#include <algorithm>
#include <cmath>
#include <filesystem>

namespace Gdiplus { // its headers use min and max, which NOMINMAX removes
using std::max;
using std::min;
} // namespace Gdiplus
#include <gdiplus.h>

namespace osi::app {
namespace {

constexpr wchar_t kClass[] = L"HandEyeMainWindow";
constexpr int kWidth = 940, kHeight = 600, kNavigation = 212;
constexpr int kLeft = kNavigation + 28, kRight = kWidth - 28; // the page
constexpr int kRowsTop = 88, kRowHeight = 54, kValueWidth = 326;
constexpr int kFooterTop = kHeight - 54;
constexpr UINT_PTR kTimer = 1;
constexpr ULONGLONG kResetArmedMs = 4000;
constexpr ULONGLONG kCentringMs = 3500, kCentreSampleMs = 1200; // time to look there, then the part that is measured
constexpr int kEyesPage = 3, kButtonWidth = 152, kButtonGap = 10;

constexpr COLORREF kBack = RGB(15, 20, 25), kSide = RGB(20, 27, 34), kPanel = RGB(29, 37, 48),
                   kHover = RGB(38, 49, 63), kBorder = RGB(48, 60, 75), kText = RGB(230, 237, 243),
                   kMuted = RGB(155, 167, 181), kDim = RGB(94, 106, 120), kAccent = RGB(76, 194, 255),
                   kGreen = RGB(60, 190, 110), kOrange = RGB(235, 160, 40), kBlue = RGB(70, 150, 240),
                   kViolet = RGB(150, 110, 240);

Gdiplus::Color colour(COLORREF c) { return {255, GetRValue(c), GetGValue(c), GetBValue(c)}; }

void round_box(HDC dc, const RECT& r, int radius, COLORREF fill, std::optional<COLORREF> line = std::nullopt) {
    Gdiplus::Graphics g(dc);
    g.SetSmoothingMode(Gdiplus::SmoothingModeAntiAlias);
    const auto x = static_cast<float>(r.left), y = static_cast<float>(r.top);
    const float w = static_cast<float>(r.right - r.left) - 1.0F, h = static_cast<float>(r.bottom - r.top) - 1.0F;
    const float d = std::min({static_cast<float>(radius) * 2.0F, w, h});
    Gdiplus::GraphicsPath path;
    path.AddArc(x, y, d, d, 180.0F, 90.0F);
    path.AddArc(x + w - d, y, d, d, 270.0F, 90.0F);
    path.AddArc(x + w - d, y + h - d, d, d, 0.0F, 90.0F);
    path.AddArc(x, y + h - d, d, d, 90.0F, 90.0F);
    path.CloseFigure();
    const Gdiplus::SolidBrush brush(colour(fill));
    g.FillPath(&brush, &path);
    if (line) {
        const Gdiplus::Pen pen(colour(*line));
        g.DrawPath(&pen, &path);
    }
}

void disc(HDC dc, int x, int y, int radius, COLORREF fill) {
    round_box(dc, {x - radius, y - radius, x + radius + 1, y + radius + 1}, radius, fill);
}

void fill(HDC dc, const RECT& r, COLORREF c) {
    SetDCBrushColor(dc, c);
    FillRect(dc, &r, static_cast<HBRUSH>(GetStockObject(DC_BRUSH)));
}

struct StatusText {
    COLORREF colour;
    const wchar_t* title;
    const wchar_t* detail;
};

StatusText describe(const LiveView& live) {
    switch (live.status) {
    case AppStatus::Paused: return {kOrange, L"Paused", L"Your mouse is not moved. Try the gestures: the preview shows what HandEye sees."};
    case AppStatus::Active: return {kGreen, L"In control", L"Your hand and eyes move the mouse."};
    case AppStatus::Yielding: return {kBlue, L"Your real mouse is in use", L"HandEye continues when you leave it still."};
    case AppStatus::Calibrating: return {kViolet, L"Calibrating", L"Follow the instructions on the screen."};
    default: return {kDim, L"Waiting for the camera", L"No picture has arrived yet."};
    }
}

const wchar_t* seen(const LiveView& live) {
    if (live.status == AppStatus::Waiting) {
        return L"No camera picture";
    }
    if (live.hand == HandGesture::Pinch) return L"Pinch";
    if (live.hand == HandGesture::Fist) return L"Fist";
    switch (live.hand7) {
    case Hand7Class::Palm: return L"Open palm";
    case Hand7Class::Fist: return L"Fist";
    case Hand7Class::Dislike: return L"Thumb down";
    case Hand7Class::Like: return L"Thumb up";
    case Hand7Class::Peace: return L"Peace sign";
    case Hand7Class::One:
    case Hand7Class::None: break; // pointing: what the cursor follows is shown below
    }
    if (live.eye == EyeState::LeftWink) return L"Left wink";
    if (live.eye == EyeState::RightWink) return L"Right wink";
    if (live.eye == EyeState::SustainedClosure) return L"Both eyes closed";
    switch (live.source) {
    case CursorSource::Hand: return L"Following your finger";
    case CursorSource::Gaze: return L"Following your eyes";
    default: return L"No hand or eyes in view";
    }
}

std::vector<std::pair<MainWindow::Command, std::wstring>> page_buttons(int page) {
    using C = MainWindow::Command;
    switch (page) {
    case 0: return {{C::Quit, L"Quit HandEye"}, {C::OpenLog, L"Open log"}};
    case 2: return {{C::CalibrateHand, L"Calibrate hand…"}};
    case kEyesPage: return {{C::CalibrateEyes, L"Measure my winks…"}, {C::CalibrateGaze, L"Calibrate eyes…"}};
    default: return {};
    }
}

} // namespace

bool operator==(const LiveView& a, const LiveView& b) noexcept {
    return a.status == b.status && a.active == b.active && a.dry_run == b.dry_run && a.source == b.source &&
           a.cursor == b.cursor && a.screen.left == b.screen.left && a.screen.top == b.screen.top &&
           a.screen.width == b.screen.width && a.screen.height == b.screen.height && a.model == b.model &&
           a.hand == b.hand && a.hand7 == b.hand7 && a.eye == b.eye;
}

MainWindow::MainWindow(HINSTANCE instance, Host host) : instance_(instance), host_(std::move(host)) {}

MainWindow::~MainWindow() {
    host_.closed = nullptr;
    if (hwnd_ != nullptr) {
        DestroyWindow(hwnd_);
    }
    for (HFONT font : fonts_) {
        DeleteObject(font);
    }
    if (icon_ != nullptr) {
        DestroyIcon(icon_);
    }
}

void MainWindow::show() {
    if (hwnd_ != nullptr) {
        if (IsIconic(hwnd_)) {
            ShowWindow(hwnd_, SW_RESTORE);
        }
        SetForegroundWindow(hwnd_);
        return;
    }
    static const bool drawing = [] { // for the life of the process
        ULONG_PTR token = 0;
        const Gdiplus::GdiplusStartupInput input;
        return Gdiplus::GdiplusStartup(&token, &input, nullptr) == Gdiplus::Ok;
    }();
    if (!drawing) {
        return;
    }
    if (icon_ == nullptr) { // the installed product's icon is in HandEye.exe, beside this program
        wchar_t path[MAX_PATH] = {};
        GetModuleFileNameW(nullptr, path, MAX_PATH);
        const auto product = std::filesystem::path(path).parent_path() / L"HandEye.exe";
        if (ExtractIconExW(product.c_str(), 0, &icon_, nullptr, 1) != 1) {
            icon_ = nullptr;
        }
    }
    WNDCLASSW wc{};
    wc.lpfnWndProc = window_proc;
    wc.hInstance = instance_;
    wc.hIcon = icon_;
    wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
    wc.lpszClassName = kClass;
    RegisterClassW(&wc);

    constexpr DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
    settings_ = host_.settings();
    live_ = host_.live();
    CreateWindowExW(WS_EX_APPWINDOW, kClass, L"HandEye Tracker", style, CW_USEDEFAULT, CW_USEDEFAULT, 100, 100,
                    nullptr, nullptr, instance_, this);
    if (hwnd_ == nullptr) {
        return;
    }
    const BOOL dark = TRUE;
    DwmSetWindowAttribute(hwnd_, 20 /* DWMWA_USE_IMMERSIVE_DARK_MODE */, &dark, sizeof(dark));
    set_scale(GetDpiForWindow(hwnd_));
    MONITORINFO monitor{};
    monitor.cbSize = sizeof(monitor);
    GetMonitorInfoW(MonitorFromWindow(hwnd_, MONITOR_DEFAULTTONEAREST), &monitor);
    RECT frame;
    GetWindowRect(hwnd_, &frame);
    SetWindowPos(hwnd_, nullptr, (monitor.rcWork.left + monitor.rcWork.right - (frame.right - frame.left)) / 2,
                 (monitor.rcWork.top + monitor.rcWork.bottom - (frame.bottom - frame.top)) / 2, 0, 0,
                 SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
    open_page(page_);
    SetTimer(hwnd_, kTimer, 33, nullptr);
    ShowWindow(hwnd_, SW_SHOWNORMAL);
    SetForegroundWindow(hwnd_);
}

void MainWindow::refresh() {
    if (hwnd_ != nullptr && !pending_) {
        settings_ = host_.settings();
        layout();
        repaint();
    }
}

// Everything is drawn at this scale. On a small screen it is less than Windows asks for, so the window still fits.
void MainWindow::set_scale(UINT dpi) {
    MONITORINFO monitor{};
    monitor.cbSize = sizeof(monitor);
    GetMonitorInfoW(MonitorFromWindow(hwnd_, MONITOR_DEFAULTTONEAREST), &monitor);
    const auto style = static_cast<DWORD>(GetWindowLongPtrW(hwnd_, GWL_STYLE));
    RECT frame{};
    AdjustWindowRectExForDpi(&frame, style, FALSE, WS_EX_APPWINDOW, dpi);
    const int border_w = frame.right - frame.left, border_h = frame.bottom - frame.top;
    const int fit_w = MulDiv(monitor.rcWork.right - monitor.rcWork.left - border_w, 96, kWidth);
    const int fit_h = MulDiv(monitor.rcWork.bottom - monitor.rcWork.top - border_h, 96, kHeight);
    scale_ = std::max(48, std::min({static_cast<int>(dpi), fit_w, fit_h}));
    for (HFONT& font : fonts_) {
        DeleteObject(font);
        font = nullptr;
    }
    SetWindowPos(hwnd_, nullptr, 0, 0, px(kWidth) + border_w, px(kHeight) + border_h,
                 SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
    layout();
    repaint();
}

void MainWindow::repaint() { InvalidateRect(hwnd_, nullptr, FALSE); }

const SettingsPage* MainWindow::page() const {
    return page_ == 0 ? nullptr : &settings_pages()[static_cast<std::size_t>(page_ - 1)];
}

void MainWindow::layout() {
    using T = Item::Type;
    items_.clear();
    const auto& pages = settings_pages();
    for (int i = 0; i <= static_cast<int>(pages.size()); ++i) {
        items_.push_back({T::Page, box(12, 78 + i * 42, kNavigation - 12, 78 + i * 42 + 38), i,
                          i == 0 ? std::wstring(L"Home") : pages[static_cast<std::size_t>(i - 1)].title});
    }
    items_.push_back({T::Toggle, box(16, kHeight - 60, kNavigation - 16, kHeight - 18), 0,
                      live_.active ? L"Pause" : L"Start"});
    if (const SettingsPage* current = page()) {
        for (int i = 0; i < static_cast<int>(current->controls.size()); ++i) {
            items_.push_back({T::Control, box(kLeft, kRowsTop + i * kRowHeight, kRight, kRowsTop + (i + 1) * kRowHeight), i,
                              {}, current->controls[static_cast<std::size_t>(i)].enabled(settings_)});
        }
        items_.push_back({T::Reset, box(kLeft, kFooterTop, kLeft + kButtonWidth, kFooterTop + 34), 0,
                          GetTickCount64() < reset_armed_until_ ? L"Click again to reset" : L"Reset this page"});
    }
    int right = kRight;
    for (const auto& [command, label] : page_buttons(page_)) {
        items_.push_back({T::Command, box(right - kButtonWidth, kFooterTop, right, kFooterTop + 34), static_cast<int>(command), label});
        right -= kButtonWidth + kButtonGap;
    }
    if (page_ == kEyesPage) {
        items_.push_back({T::Centre, box(right - kButtonWidth, kFooterTop, right, kFooterTop + 34), 0, L"Centre my eyes"});
    }
    focus_ = std::clamp(focus_, 0, static_cast<int>(items_.size()) - 1);
}

void MainWindow::open_page(int index) {
    commit();
    page_ = index;
    reset_armed_until_ = centring_until_ = 0;
    note_.clear();
    layout();
    focus_ = index;
    hot_ = pressed_ = -1;
    repaint();
}

void MainWindow::tick_centring() {
    const ULONGLONG now = GetTickCount64();
    if (now < centring_until_) {
        const ULONGLONG left = centring_until_ - now;
        if (left <= kCentreSampleMs && live_.gaze && live_.gaze_seconds != centre_last_) { // each frame once
            centre_last_ = live_.gaze_seconds;
            centre_samples_.push_back(*live_.gaze);
        }
        const std::wstring note = L"Hold still and keep looking there… " + std::to_wstring(left / 1000 + 1);
        if (note != note_) {
            note_ = note;
            repaint();
        }
        return;
    }
    centring_until_ = 0;
    Settings centred;
    if (centre_gaze(centred, centre_samples_)) {
        host_.change([this](Settings& s) { centre_gaze(s, centre_samples_); });
        note_ = L"Done. If the cursor drifts away from where you look, centre again.";
    } else {
        note_ = L"Your eyes were not visible. Face the camera and try again.";
    }
    refresh();
}

void MainWindow::tick() {
    const LiveView now = host_.live();
    if (centring_until_ != 0) {
        live_.gaze = now.gaze;
        live_.gaze_seconds = now.gaze_seconds;
        tick_centring();
    }
    const bool disarm = reset_armed_until_ != 0 && GetTickCount64() >= reset_armed_until_;
    if (now == live_ && !disarm) {
        return;
    }
    const bool whole = disarm || now.active != live_.active || now.status != live_.status || now.model != live_.model;
    live_ = now;
    if (whole) {
        if (disarm) {
            reset_armed_until_ = 0;
        }
        layout();
        repaint();
    } else {
        const RECT side = box(0, 250, kNavigation, kHeight - 66);
        InvalidateRect(hwnd_, &side, FALSE);
    }
}

// ---------------------------------------------------------------- drawing

void MainWindow::text(HDC dc, const std::wstring& value, const RECT& where, int points, bool bold, COLORREF c,
                      UINT format) {
    static constexpr int kSizes[] = {9, 10, 11, 17};
    const auto size = static_cast<std::size_t>(std::find(std::begin(kSizes), std::end(kSizes), points) - std::begin(kSizes));
    HFONT& font = fonts_[size * 2 + (bold ? 1 : 0)];
    if (font == nullptr) {
        LOGFONTW logical{};
        logical.lfHeight = -MulDiv(points, scale_, 72);
        logical.lfWeight = bold ? FW_SEMIBOLD : FW_NORMAL;
        logical.lfQuality = CLEARTYPE_QUALITY;
        wcscpy_s(logical.lfFaceName, L"Segoe UI");
        font = CreateFontIndirectW(&logical);
    }
    const HGDIOBJ old = SelectObject(dc, font);
    SetTextColor(dc, c);
    RECT r = where;
    DrawTextW(dc, value.c_str(), -1, &r, format | DT_NOPREFIX);
    SelectObject(dc, old);
}

void MainWindow::paint(HDC target, const RECT& dirty) {
    const HDC dc = CreateCompatibleDC(target);
    const HBITMAP bitmap = CreateCompatibleBitmap(target, px(kWidth), px(kHeight));
    const HGDIOBJ old = SelectObject(dc, bitmap);
    IntersectClipRect(dc, dirty.left, dirty.top, dirty.right, dirty.bottom);
    SetBkMode(dc, TRANSPARENT);
    fill(dc, box(0, 0, kWidth, kHeight), kBack);
    paint_navigation(dc);
    if (page() == nullptr) {
        paint_home(dc);
    } else {
        paint_page(dc);
    }
    if (keyboard_ && GetFocus() == hwnd_) {
        RECT frame = items_[static_cast<std::size_t>(focus_)].box;
        SetDCBrushColor(dc, kAccent);
        FrameRect(dc, &frame, static_cast<HBRUSH>(GetStockObject(DC_BRUSH)));
    }
    BitBlt(target, dirty.left, dirty.top, dirty.right - dirty.left, dirty.bottom - dirty.top, dc, dirty.left, dirty.top,
           SRCCOPY);
    SelectObject(dc, old);
    DeleteObject(bitmap);
    DeleteDC(dc);
}

void MainWindow::paint_navigation(HDC dc) {
    fill(dc, box(0, 0, kNavigation, kHeight), kSide);
    int name_left = 20;
    if (icon_ != nullptr) {
        DrawIconEx(dc, px(18), px(22), icon_, px(32), px(32), 0, nullptr, DI_NORMAL);
        name_left = 60;
    }
    text(dc, L"HandEye", box(name_left, 20, kNavigation - 10, 56), 17, true, kText);

    for (const Item& item : items_) {
        if (item.type == Item::Type::Page) {
            const bool current = item.index == page_;
            if (current || hot_ == static_cast<int>(&item - items_.data())) {
                round_box(dc, item.box, px(6), current ? kPanel : kHover);
            }
            if (current) {
                round_box(dc, {item.box.left, item.box.top + px(9), item.box.left + px(4), item.box.bottom - px(9)}, px(2),
                          kAccent);
            }
            text(dc, item.text, {item.box.left + px(16), item.box.top, item.box.right, item.box.bottom}, 11, current,
                 current ? kText : kMuted);
        } else if (item.type == Item::Type::Toggle) {
            paint_button(dc, item, true);
        }
    }

    // The preview: the screen, and where the cursor is or would be.
    const StatusText status = describe(live_);
    text(dc, L"LIVE PREVIEW", box(18, 262, kNavigation - 16, 282), 9, true, kDim);
    const RECT area = box(16, 286, kNavigation - 16, 404);
    int w = area.right - area.left, h = MulDiv(w, live_.screen.height, live_.screen.width);
    if (h > area.bottom - area.top) {
        h = area.bottom - area.top;
        w = MulDiv(h, live_.screen.width, live_.screen.height);
    }
    const int left = (area.left + area.right - w) / 2, top = area.top;
    round_box(dc, {left, top, left + w, top + h}, px(6), kBack, kBorder);
    if (live_.status != AppStatus::Waiting && live_.source != CursorSource::None && live_.cursor) {
        const int x = left + MulDiv(live_.cursor->x - live_.screen.left, w, live_.screen.width);
        const int y = top + MulDiv(live_.cursor->y - live_.screen.top, h, live_.screen.height);
        const bool gesture = live_.hand != HandGesture::Neutral ||
                             (live_.hand7 != Hand7Class::None && live_.hand7 != Hand7Class::One) ||
                             (live_.eye != EyeState::Neutral && live_.eye != EyeState::Calibrating);
        const int radius = px(gesture ? 8 : 5);
        disc(dc, std::clamp(x, left + radius, left + w - radius), std::clamp(y, top + radius, top + h - radius), radius,
             gesture ? kGreen : kAccent);
    }
    text(dc, seen(live_), {px(16), top + h + px(6), px(kNavigation - 16), top + h + px(26)}, 9, false, kMuted);

    disc(dc, px(24), px(kHeight - 92), px(5), status.colour);
    text(dc, live_.dry_run ? L"Practice" : status.title, box(38, kHeight - 104, kNavigation - 8, kHeight - 80), 10, true, kText);
}

void MainWindow::paint_button(HDC dc, const Item& item, bool primary) {
    const bool hot = hot_ == static_cast<int>(&item - items_.data());
    if (primary) {
        const COLORREF base = live_.active ? kOrange : kAccent;
        round_box(dc, item.box, px(6), hot ? RGB(std::min(255, GetRValue(base) + 20), std::min(255, GetGValue(base) + 20),
                                                 std::min(255, GetBValue(base) + 20)) : base);
    } else {
        round_box(dc, item.box, px(6), hot ? kHover : kPanel, kBorder);
    }
    text(dc, item.text, item.box, primary ? 11 : 10, primary, primary ? kBack : kText,
         DT_SINGLELINE | DT_CENTER | DT_VCENTER);
}

void MainWindow::paint_home(HDC dc) {
    const StatusText status = describe(live_);
    text(dc, status.title, box(kLeft, 20, kRight, 54), 17, true, status.colour == kDim ? kText : status.colour);
    text(dc, live_.dry_run ? L"Practice: your mouse is never moved." : status.detail, box(kLeft, 52, kRight, 74), 10, false,
         kMuted);
    int y = kRowsTop + 8;
    text(dc, L"HOW TO USE IT", box(kLeft, y, kRight, y + 20), 9, true, kDim);
    y += 26;
    const auto rows = how_to_use(settings_, host_.hotkey, live_.model);
    round_box(dc, box(kLeft, y, kRight, y + static_cast<int>(rows.size()) * 40 + 8), px(8), kPanel);
    y += 4;
    for (const auto& [action, effect] : rows) {
        text(dc, action, box(kLeft + 18, y, kLeft + 200, y + 40), 11, true, kAccent);
        text(dc, effect, box(kLeft + 204, y, kRight - 12, y + 40), 11, false, kText);
        y += 40;
    }
    for (const Item& item : items_) {
        if (item.type == Item::Type::Command) {
            paint_button(dc, item, false);
        }
    }
}

void MainWindow::paint_page(HDC dc) {
    const bool centring = centring_until_ != 0;
    text(dc, centring ? L"Look at the middle of your screen" : page()->title, box(kLeft, 20, kRight, 54), 17, true,
         centring ? kAccent : kText);
    text(dc, note_.empty() ? page()->intro : note_, box(kLeft, 52, kRight, 74), 10, false, kMuted);
    const int count = static_cast<int>(page()->controls.size());
    round_box(dc, box(kLeft - 12, kRowsTop - 4, kRight + 12, kRowsTop + count * kRowHeight + 4), px(8), kPanel);
    for (const Item& item : items_) {
        if (item.type == Item::Type::Control) {
            paint_control(dc, item);
        } else if (item.type != Item::Type::Page && item.type != Item::Type::Toggle) {
            paint_button(dc, item, false);
        }
    }
}

RECT MainWindow::value_box(const Item& item) const {
    const int middle = (item.box.top + item.box.bottom) / 2, right = item.box.right - px(6);
    switch (control(item).kind) {
    case Control::Kind::Toggle: return {right - px(44), middle - px(12), right, middle + px(12)};
    case Control::Kind::Slider: return {right - px(kValueWidth - 8), middle - px(3), right - px(76), middle + px(3)};
    default: return {right - px(kValueWidth), middle - px(16), right, middle + px(16)};
    }
}

void MainWindow::paint_control(HDC dc, const Item& item) {
    const Control& c = control(item);
    const int middle = (item.box.top + item.box.bottom) / 2, right = item.box.right - px(kValueWidth + 18);
    if (item.index > 0) {
        fill(dc, {item.box.left, item.box.top, item.box.right, item.box.top + 1}, kBorder);
    }
    text(dc, c.label, {item.box.left + px(6), middle - px(21), right, middle}, 11, false, item.enabled ? kText : kDim);
    text(dc, c.help, {item.box.left + px(6), middle, right, middle + px(19)}, 9, false, item.enabled ? kMuted : kDim);

    const RECT area = value_box(item);
    const double value = c.get(settings_);
    switch (c.kind) {
    case Control::Kind::Toggle: {
        const bool on = value != 0.0;
        round_box(dc, area, px(12), on ? kAccent : kBorder);
        disc(dc, on ? area.right - px(12) : area.left + px(12), middle, px(8), on ? kBack : kMuted);
        break;
    }
    case Control::Kind::Slider: {
        const double at = std::clamp((value - c.min) / (c.max - c.min), 0.0, 1.0);
        const int x = area.left + static_cast<int>(std::lround(at * (area.right - area.left)));
        round_box(dc, area, px(3), kBorder);
        if (x > area.left + px(3)) {
            round_box(dc, {area.left, area.top, x, area.bottom}, px(3), item.enabled ? kAccent : kDim);
        }
        disc(dc, x, middle, px(8), item.enabled ? kText : kDim);
        text(dc, c.text(value), {area.right + px(12), middle - px(12), item.box.right - px(4), middle + px(12)}, 10, true,
             item.enabled ? kText : kDim, DT_SINGLELINE | DT_RIGHT | DT_VCENTER);
        break;
    }
    case Control::Kind::Choice: {
        round_box(dc, area, px(6), kBack, kBorder);
        const int count = static_cast<int>(c.options.size()), width = area.right - area.left;
        for (int i = 0; i < count; ++i) {
            const RECT part{area.left + MulDiv(width, i, count) + px(3), area.top + px(3),
                            area.left + MulDiv(width, i + 1, count) - px(3), area.bottom - px(3)};
            const bool chosen = static_cast<int>(value) == i;
            if (chosen) {
                round_box(dc, part, px(5), kAccent);
            }
            text(dc, c.options[static_cast<std::size_t>(i)], part, 9, chosen, chosen ? kBack : kMuted,
                 DT_SINGLELINE | DT_CENTER | DT_VCENTER);
        }
        break;
    }
    }
}

// ---------------------------------------------------------------- input

int MainWindow::item_at(POINT point) const {
    for (std::size_t i = 0; i < items_.size(); ++i) {
        if (items_[i].enabled && PtInRect(&items_[i].box, point)) {
            return static_cast<int>(i);
        }
    }
    return -1;
}

void MainWindow::preview(const Item& item, double value) {
    const Control& c = control(item);
    if (!pending_) {
        pending_ = Pending{item.index, value, settings_};
    }
    pending_->value = value;
    settings_ = pending_->before; // from the start each time: resizing a region step by step would distort it
    c.set(settings_, value);
    repaint();
}

void MainWindow::commit() {
    if (!pending_) {
        return;
    }
    const Pending done = *pending_;
    const Control& c = page()->controls[static_cast<std::size_t>(done.control)];
    pending_.reset();
    if (c.get(done.before) != done.value) {
        host_.change([&c, &done](Settings& s) { c.set(s, done.value); });
    }
    refresh(); // also undoes the preview if the change was refused
}

void MainWindow::drag_to(int x) {
    const Item& item = items_[static_cast<std::size_t>(pressed_)];
    const Control& c = control(item);
    const RECT track = value_box(item);
    const double at = std::clamp(static_cast<double>(x - track.left) / (track.right - track.left), 0.0, 1.0);
    const double value = c.min + std::round(at * (c.max - c.min) / c.step) * c.step;
    preview(item, std::round(std::min(value, c.max) * 1000.0) / 1000.0); // 0.35, not 0.35000000000000003, in the file
}

void MainWindow::press(POINT point) {
    keyboard_ = false;
    commit(); // a key may still be held
    pressed_ = item_at(point);
    if (pressed_ >= 0) {
        focus_ = pressed_;
        const Item& item = items_[static_cast<std::size_t>(pressed_)];
        if (item.type == Item::Type::Control && control(item).kind == Control::Kind::Slider) {
            RECT reach = value_box(item);
            InflateRect(&reach, px(10), px(16));
            if (PtInRect(&reach, point)) {
                drag_to(point.x);
            } else {
                pressed_ = -1;
            }
        }
        SetCapture(hwnd_);
    }
    repaint();
}

void MainWindow::step(const Item& item, int direction) {
    const Control& c = control(item);
    const double value = c.get(settings_);
    switch (c.kind) {
    case Control::Kind::Slider: {
        const double next = std::round(((value - c.min) / c.step + direction)) * c.step + c.min;
        preview(item, std::round(std::clamp(next, c.min, c.max) * 1000.0) / 1000.0);
        break;
    }
    case Control::Kind::Choice:
        preview(item, std::clamp(value + direction, 0.0, static_cast<double>(c.options.size() - 1)));
        break;
    case Control::Kind::Toggle:
        preview(item, direction > 0 ? 1.0 : 0.0);
        break;
    }
}

void MainWindow::activate(const Item& item) {
    switch (item.type) {
    case Item::Type::Page:
        open_page(item.index);
        break;
    case Item::Type::Toggle:
        host_.command(Command::Toggle);
        break;
    case Item::Type::Command:
        host_.command(static_cast<Command>(item.index));
        break;
    case Item::Type::Centre:
        centre_samples_.clear();
        centring_until_ = GetTickCount64() + kCentringMs;
        break;
    case Item::Type::Reset:
        if (GetTickCount64() >= reset_armed_until_) { // calibration is on these pages: ask once more
            reset_armed_until_ = GetTickCount64() + kResetArmedMs;
            layout();
            repaint();
        } else {
            reset_armed_until_ = 0;
            host_.change([current = page()](Settings& s) { reset_page(*current, s); });
            refresh();
        }
        break;
    case Item::Type::Control:
        if (control(item).kind == Control::Kind::Toggle) {
            preview(item, control(item).get(settings_) != 0.0 ? 0.0 : 1.0);
            commit();
        }
        break;
    }
}

void MainWindow::on_key(WPARAM key) {
    const int count = static_cast<int>(items_.size());
    const bool shift = GetKeyState(VK_SHIFT) < 0;
    const Item item = items_[static_cast<std::size_t>(focus_)];
    const bool on_control = item.type == Item::Type::Control && item.enabled;
    int move = 0;
    switch (key) {
    case VK_TAB: move = shift ? -1 : 1; break;
    case VK_DOWN: move = 1; break;
    case VK_UP: move = -1; break;
    case VK_LEFT:
    case VK_RIGHT:
        if (on_control) {
            step(item, key == VK_RIGHT ? 1 : -1);
        }
        break;
    case VK_SPACE:
    case VK_RETURN:
        if (item.enabled) {
            activate(item);
        }
        break;
    case VK_ESCAPE:
        PostMessageW(hwnd_, WM_CLOSE, 0, 0);
        return;
    default:
        return;
    }
    keyboard_ = true;
    if (move != 0) {
        commit();
        do {
            focus_ = (focus_ + move + count) % count;
        } while (!items_[static_cast<std::size_t>(focus_)].enabled);
    }
    repaint();
}

LRESULT MainWindow::handle(UINT message, WPARAM wparam, LPARAM lparam) {
    const POINT point{GET_X_LPARAM(lparam), GET_Y_LPARAM(lparam)};
    switch (message) {
    case WM_PAINT: {
        PAINTSTRUCT ps;
        const HDC dc = BeginPaint(hwnd_, &ps);
        paint(dc, ps.rcPaint);
        EndPaint(hwnd_, &ps);
        return 0;
    }
    case WM_ERASEBKGND:
        return 1;
    case WM_TIMER:
        tick();
        return 0;
    case WM_LBUTTONDOWN:
        press(point);
        return 0;
    case WM_MOUSEMOVE: {
        if (pending_ && pressed_ >= 0) {
            drag_to(point.x);
            return 0;
        }
        const int now = item_at(point);
        if (now != hot_) {
            hot_ = now;
            TRACKMOUSEEVENT track{sizeof(track), TME_LEAVE, hwnd_, 0};
            TrackMouseEvent(&track);
            repaint();
        }
        return 0;
    }
    case WM_MOUSELEAVE:
        hot_ = -1;
        repaint();
        return 0;
    case WM_LBUTTONUP: {
        const int from = pressed_;
        pressed_ = -1; // before ReleaseCapture, which reports a lost capture
        ReleaseCapture();
        if (pending_) {
            commit();
        } else if (from >= 0 && from == item_at(point)) {
            const Item item = items_[static_cast<std::size_t>(from)]; // a copy: acting rebuilds the list
            if (item.type == Item::Type::Control && control(item).kind == Control::Kind::Choice) {
                const RECT area = value_box(item);
                if (PtInRect(&area, point)) {
                    const int options = static_cast<int>(control(item).options.size());
                    preview(item, std::clamp(static_cast<int>((point.x - area.left) * options / (area.right - area.left)), 0,
                                             options - 1));
                    commit();
                }
            } else {
                activate(item);
            }
        }
        return 0;
    }
    case WM_CAPTURECHANGED:
        if (pressed_ >= 0) { // another window took the mouse in the middle of a drag
            pressed_ = -1;
            pending_.reset();
            refresh();
        }
        return 0;
    case WM_KEYDOWN:
        on_key(wparam);
        return 0;
    case WM_KEYUP:
        if (pressed_ < 0) {
            commit(); // once, however long an arrow key was held
        }
        return 0;
    case WM_KILLFOCUS:
        if (pressed_ < 0) {
            commit();
        }
        repaint();
        return 0;
    case WM_DPICHANGED: {
        const auto* suggested = reinterpret_cast<const RECT*>(lparam);
        SetWindowPos(hwnd_, nullptr, suggested->left, suggested->top, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
        set_scale(HIWORD(wparam));
        return 0;
    }
    case WM_DESTROY:
        pressed_ = -1;
        commit();
        KillTimer(hwnd_, kTimer);
        return 0;
    case WM_NCDESTROY: {
        const HWND window = hwnd_;
        hwnd_ = nullptr;
        SetWindowLongPtrW(window, GWLP_USERDATA, 0);
        if (host_.closed) {
            host_.closed();
        }
        return DefWindowProcW(window, message, wparam, lparam);
    }
    default:
        return DefWindowProcW(hwnd_, message, wparam, lparam);
    }
}

LRESULT CALLBACK MainWindow::window_proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam) {
    if (message == WM_NCCREATE) {
        auto* created = static_cast<MainWindow*>(reinterpret_cast<CREATESTRUCTW*>(lparam)->lpCreateParams);
        created->hwnd_ = hwnd; // CreateWindowExW has not returned yet
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(created));
    }
    auto* self = reinterpret_cast<MainWindow*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));
    return self != nullptr ? self->handle(message, wparam, lparam) : DefWindowProcW(hwnd, message, wparam, lparam);
}

} // namespace osi::app
