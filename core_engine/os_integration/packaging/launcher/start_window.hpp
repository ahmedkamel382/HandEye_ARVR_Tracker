// The card both launchers show while their program loads.
#pragma once

#include <windows.h>
#include <commctrl.h>
#include <dwmapi.h>

#include <algorithm>
#include <string>

namespace launcher {

class StartWindow {
public:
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
    static constexpr int kWidth = 480, kHeight = 154;

    int px(int value) const { return MulDiv(value, static_cast<int>(dpi_), 96); }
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
        const int w = px(kWidth), h = px(kHeight);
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

        // A bar that moves while the engine loads: how long it takes is not known.
        const RECT track{px(24), px(128), px(kWidth - 24), px(132)};
        fill(dc, track, kPanel);
        const int span = track.right - track.left, bar = span / 4;
        const int at = track.left - bar + static_cast<int>((GetTickCount64() - opened_) % 1600 * (span + bar) / 1600);
        fill(dc, {(std::max)(static_cast<int>(track.left), at), track.top,
                  (std::min)(static_cast<int>(track.right), at + bar), track.bottom}, kAccent);
        BitBlt(target, 0, 0, client.right, client.bottom, dc, 0, 0, SRCCOPY);
        SelectObject(dc, old_bitmap);
        DeleteObject(bitmap);
        DeleteDC(dc);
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
        case WM_TIMER: {
            const RECT bar{px(24), px(128), px(kWidth - 24), px(132)};
            InvalidateRect(hwnd_, &bar, FALSE);
            return 0;
        }
        case WM_NCHITTEST:
            return HTCAPTION; // drag the card anywhere
        case WM_KEYDOWN: // closing the card never stops the engine
            if (wparam == VK_ESCAPE) {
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
};

} // namespace launcher
