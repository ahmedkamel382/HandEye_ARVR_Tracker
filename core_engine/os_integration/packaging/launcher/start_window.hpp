// The card both launchers show while their program loads. HandEye.exe then lists the controls on it.
#pragma once

#include <windows.h>
#include <windowsx.h>
#include <commctrl.h>
#include <dwmapi.h>

#include <algorithm>
#include <string>
#include <utility>
#include <vector>

namespace launcher {

class StartWindow {
public:
    using Rows = std::vector<std::pair<std::wstring, std::wstring>>;

    StartWindow() = default;
    StartWindow(const StartWindow&) = delete;
    StartWindow& operator=(const StartWindow&) = delete;
    ~StartWindow() { close(); }

    void open(HINSTANCE instance, const wchar_t* title, const std::wstring& heading, const std::wstring& detail) {
        heading_ = heading;
        detail_ = detail;
        WNDCLASSW wc{};
        wc.style = CS_DROPSHADOW;
        wc.lpfnWndProc = proc;
        wc.hInstance = instance;
        wc.hIcon = LoadIconW(instance, MAKEINTRESOURCEW(1));
        wc.hCursor = LoadCursorW(nullptr, IDC_ARROW);
        wc.lpszClassName = L"HandEyeStartWindow";
        RegisterClassW(&wc);
        CreateWindowExW(WS_EX_APPWINDOW, wc.lpszClassName, title, WS_POPUP, 0, 0, 10, 10, nullptr, nullptr,
                        instance, this);
        if (hwnd_ == nullptr) {
            return; // the engine still starts; there is just no card
        }
        const DWORD round = 2; // DWMWCP_ROUND; ignored before Windows 11
        DwmSetWindowAttribute(hwnd_, 33 /* DWMWA_WINDOW_CORNER_PREFERENCE */, &round, sizeof(round));
        instance_ = instance;
        dpi_ = GetDpiForWindow(hwnd_);
        load_icon();
        place();
        SetTimer(hwnd_, 1, 40, nullptr);
        ShowWindow(hwnd_, SW_SHOWNORMAL);
        SetForegroundWindow(hwnd_);
    }

    void set_detail(const std::wstring& detail) {
        if (detail != detail_) {
            detail_ = detail;
            repaint();
        }
    }

    void show_controls(const std::wstring& heading, const std::wstring& detail, Rows rows) {
        heading_ = heading;
        detail_ = detail;
        rows_ = std::move(rows);
        if (hwnd_ != nullptr) {
            KillTimer(hwnd_, 1); // only the loading bar moves
            place();
            repaint();
        }
    }

    void close() {
        if (hwnd_ != nullptr) {
            DestroyWindow(hwnd_);
        }
        if (icon_ != nullptr) {
            DestroyIcon(icon_);
            icon_ = nullptr;
        }
    }

    [[nodiscard]] bool visible() const { return hwnd_ != nullptr; }

private:
    static constexpr COLORREF kBack = RGB(15, 20, 25), kPanel = RGB(29, 37, 48), kBorder = RGB(42, 52, 65),
                              kText = RGB(230, 237, 243), kMuted = RGB(155, 167, 181), kAccent = RGB(76, 194, 255);
    static constexpr int kWidth = 480, kHeaderHeight = 154, kRowHeight = 30;

    int px(int value) const { return MulDiv(value, static_cast<int>(dpi_), 96); }
    int height() const {
        return rows_.empty() ? kHeaderHeight : kHeaderHeight + static_cast<int>(rows_.size()) * kRowHeight + 72;
    }
    RECT button() const {
        return {px(kWidth - 24 - 110), px(height() - 24 - 34), px(kWidth - 24), px(height() - 24)};
    }
    void repaint() {
        if (hwnd_ != nullptr) {
            InvalidateRect(hwnd_, nullptr, FALSE);
        }
    }

    void load_icon() {
        if (icon_ != nullptr) {
            DestroyIcon(icon_);
        }
        icon_ = nullptr; // scaled from the larger pictures in the file, so it stays smooth at any size
        LoadIconWithScaleDown(instance_, MAKEINTRESOURCEW(1), px(48), px(48), &icon_);
    }

    // Centred on the screen the window is on.
    void place() {
        MONITORINFO monitor{};
        monitor.cbSize = sizeof(monitor);
        GetMonitorInfoW(MonitorFromWindow(hwnd_, MONITOR_DEFAULTTOPRIMARY), &monitor);
        const RECT area = monitor.rcWork;
        const int w = px(kWidth), h = px(height());
        SetWindowPos(hwnd_, nullptr, area.left + (area.right - area.left - w) / 2,
                     area.top + (area.bottom - area.top - h) / 2, w, h, SWP_NOZORDER | SWP_NOACTIVATE);
    }

    void text(HDC dc, const std::wstring& value, RECT box, int points, int weight, COLORREF colour, UINT format) const {
        LOGFONTW logical{};
        logical.lfHeight = -MulDiv(points, static_cast<int>(dpi_), 72);
        logical.lfWeight = weight;
        logical.lfQuality = CLEARTYPE_QUALITY;
        wcscpy_s(logical.lfFaceName, L"Segoe UI");
        const HFONT font = CreateFontIndirectW(&logical);
        const HGDIOBJ old = SelectObject(dc, font);
        SetTextColor(dc, colour);
        DrawTextW(dc, value.c_str(), -1, &box, format | DT_NOPREFIX);
        SelectObject(dc, old);
        DeleteObject(font);
    }

    static void fill(HDC dc, const RECT& box, COLORREF colour) {
        SetDCBrushColor(dc, colour);
        FillRect(dc, &box, static_cast<HBRUSH>(GetStockObject(DC_BRUSH)));
    }

    void paint(HDC target, const RECT& client) {
        const HDC dc = CreateCompatibleDC(target);
        const HBITMAP bitmap = CreateCompatibleBitmap(target, client.right, client.bottom);
        const HGDIOBJ old_bitmap = SelectObject(dc, bitmap);
        SetBkMode(dc, TRANSPARENT);
        fill(dc, client, kBorder);
        fill(dc, {1, 1, client.right - 1, client.bottom - 1}, kBack);

        DrawIconEx(dc, px(24), px(24), icon_, px(48), px(48), 0, nullptr, DI_NORMAL);
        text(dc, heading_, {px(88), px(20), px(kWidth - 24), px(50)}, 15, FW_SEMIBOLD, kText, DT_SINGLELINE | DT_VCENTER);
        text(dc, detail_, {px(88), px(52), px(kWidth - 24), px(118)}, 10, FW_NORMAL, kMuted, DT_WORDBREAK);

        if (rows_.empty()) { // a bar that moves while the engine loads: how long it takes is not known
            const RECT track{px(24), px(128), px(kWidth - 24), px(132)};
            fill(dc, track, kPanel);
            const int span = track.right - track.left, bar = span / 4;
            const int at = track.left - bar + static_cast<int>((GetTickCount64() - opened_) % 1600 * (span + bar) / 1600);
            fill(dc, {(std::max)(static_cast<int>(track.left), at), track.top,
                      (std::min)(static_cast<int>(track.right), at + bar), track.bottom}, kAccent);
        } else {
            int y = kHeaderHeight - 28;
            fill(dc, {px(24), px(y), px(kWidth - 24), px(y) + 1}, kBorder);
            y += 12;
            for (const auto& [key, action] : rows_) {
                text(dc, key, {px(24), px(y), px(186), px(y + kRowHeight)}, 10, FW_SEMIBOLD, kAccent,
                     DT_SINGLELINE | DT_VCENTER);
                text(dc, action, {px(190), px(y), px(kWidth - 20), px(y + kRowHeight)}, 10, FW_NORMAL, kText,
                     DT_SINGLELINE | DT_VCENTER | DT_END_ELLIPSIS);
                y += kRowHeight;
            }
            const RECT box = button();
            fill(dc, box, kAccent);
            text(dc, L"Got it", box, 10, FW_SEMIBOLD, kBack, DT_SINGLELINE | DT_CENTER | DT_VCENTER);
        }
        BitBlt(target, 0, 0, client.right, client.bottom, dc, 0, 0, SRCCOPY);
        SelectObject(dc, old_bitmap);
        DeleteObject(bitmap);
        DeleteDC(dc);
    }

    bool on_button(POINT point) const {
        const RECT box = button();
        return !rows_.empty() && PtInRect(&box, point) != FALSE;
    }

    LRESULT handle(UINT message, WPARAM wparam, LPARAM lparam) {
        switch (message) {
        case WM_PAINT: {
            PAINTSTRUCT ps;
            const HDC dc = BeginPaint(hwnd_, &ps);
            RECT client;
            GetClientRect(hwnd_, &client);
            paint(dc, client);
            EndPaint(hwnd_, &ps);
            return 0;
        }
        case WM_ERASEBKGND:
            return 1;
        case WM_TIMER:
            if (rows_.empty()) {
                const RECT bar{px(24), px(128), px(kWidth - 24), px(132)};
                InvalidateRect(hwnd_, &bar, FALSE);
            }
            return 0;
        case WM_NCHITTEST: { // drag the card anywhere except the button
            POINT point{GET_X_LPARAM(lparam), GET_Y_LPARAM(lparam)};
            ScreenToClient(hwnd_, &point);
            return on_button(point) ? HTCLIENT : HTCAPTION;
        }
        case WM_LBUTTONUP:
            if (on_button({GET_X_LPARAM(lparam), GET_Y_LPARAM(lparam)})) {
                DestroyWindow(hwnd_);
            }
            return 0;
        case WM_KEYDOWN: // closing the card never stops the engine
            if (wparam == VK_ESCAPE || (!rows_.empty() && (wparam == VK_RETURN || wparam == VK_SPACE))) {
                DestroyWindow(hwnd_);
            }
            return 0;
        case WM_DPICHANGED:
            dpi_ = HIWORD(wparam);
            load_icon();
            place();
            repaint();
            return 0;
        case WM_NCDESTROY: {
            const HWND window = hwnd_;
            hwnd_ = nullptr;
            SetWindowLongPtrW(window, GWLP_USERDATA, 0);
            return DefWindowProcW(window, message, wparam, lparam);
        }
        default:
            return DefWindowProcW(hwnd_, message, wparam, lparam);
        }
    }

    static LRESULT CALLBACK proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam) {
        if (message == WM_NCCREATE) {
            auto* created = static_cast<StartWindow*>(reinterpret_cast<CREATESTRUCTW*>(lparam)->lpCreateParams);
            created->hwnd_ = hwnd;
            SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(created));
        }
        auto* self = reinterpret_cast<StartWindow*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));
        return self != nullptr ? self->handle(message, wparam, lparam) : DefWindowProcW(hwnd, message, wparam, lparam);
    }

    HINSTANCE instance_ = nullptr;
    HWND hwnd_ = nullptr;
    HICON icon_ = nullptr;
    UINT dpi_ = 96;
    ULONGLONG opened_ = GetTickCount64();
    std::wstring heading_, detail_;
    Rows rows_;
};

} // namespace launcher
