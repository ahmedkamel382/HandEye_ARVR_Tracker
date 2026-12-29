#pragma once

#include "os_integration/types.hpp"

#include <array>
#include <cstdint>
#include <vector>

namespace osi {

// What happened to a press-and-release. PressedOnly is the dangerous case:
// Windows accepted the press but refused the release, so the button is down
// in the OS and must be released later.
enum class ClickResult : std::uint8_t { Clicked, Refused, PressedOnly };

// Where mouse commands go. Win32InputInjector sends them to Windows; the
// recording sink captures them for tests and dry runs. Methods return false
// when the operating system refused the input.
class IInputSink {
public:
    virtual ~IInputSink() = default;

    virtual bool move_to(PixelPoint pixel, AbsolutePoint absolute) noexcept = 0;
    virtual bool button(MouseButton button, ButtonAction action) noexcept = 0;

    // Vertical mouse wheel. `delta` is in WHEEL_DELTA units (positive = up).
    // Default no-op so existing sinks stay compatible.
    virtual bool scroll(int /*delta*/) noexcept { return false; }

    // Notified whenever the set of buttons held by this app changes, so the
    // Win32 sink can persist the held-button ledger without coupling the
    // portable controller to Win32. Recording/dry-run sinks ignore it.
    virtual void held_buttons_changed(const std::array<bool, kMouseButtonCount>&) noexcept {}

    // Press and release. Implementations may submit both events atomically.
    virtual ClickResult click(MouseButton which) noexcept {
        if (!button(which, ButtonAction::Down)) {
            return ClickResult::Refused;
        }
        return button(which, ButtonAction::Up) ? ClickResult::Clicked : ClickResult::PressedOnly;
    }
};

struct SinkEvent {
    enum class Kind { Move, Down, Up, Click, Scroll };
    Kind kind;
    PixelPoint pixel{0, 0};
    AbsolutePoint absolute{0, 0};
    MouseButton button = MouseButton::Left;
    int scroll_delta = 0; // WHEEL_DELTA units, positive = up
};

class RecordingInputSink final : public IInputSink {
public:
    bool move_to(PixelPoint pixel, AbsolutePoint absolute) noexcept override {
        return record({SinkEvent::Kind::Move, pixel, absolute, MouseButton::Left});
    }
    bool button(MouseButton which, ButtonAction action) noexcept override {
        const bool up = action == ButtonAction::Up;
        return record({up ? SinkEvent::Kind::Up : SinkEvent::Kind::Down, {0, 0}, {0, 0}, which}) &&
               !(up && fail_releases);
    }
    ClickResult click(MouseButton which) noexcept override {
        if (!record({SinkEvent::Kind::Click, {0, 0}, {0, 0}, which})) {
            return ClickResult::Refused;
        }
        return fail_releases ? ClickResult::PressedOnly : ClickResult::Clicked;
    }
    bool scroll(int delta) noexcept override {
        SinkEvent e{SinkEvent::Kind::Scroll, {0, 0}, {0, 0}, MouseButton::Left, delta};
        return record(e);
    }

    std::vector<SinkEvent> events;
    bool fail = false;          // simulate Windows rejecting all input (e.g. UIPI)
    bool fail_releases = false; // simulate Windows accepting presses but refusing releases

private:
    bool record(const SinkEvent& event) noexcept {
        try {
            events.push_back(event);
        } catch (...) {
            return false;
        }
        return !fail;
    }
};

} // namespace osi
