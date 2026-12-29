#pragma once

#include "hand7_state_encoding.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>

namespace osi {

// Camera-space point delivered by the core loop (Python AI -> DSP). The
// current project contract is normalized X/Y in [0, 1].
struct NormalizedPoint {
    double x;
    double y;
};

// Pixel position on the Windows virtual desktop. Left/top of secondary
// monitors can be negative.
struct PixelPoint {
    std::int32_t x;
    std::int32_t y;
};

inline bool operator==(PixelPoint a, PixelPoint b) noexcept { return a.x == b.x && a.y == b.y; }
inline bool operator!=(PixelPoint a, PixelPoint b) noexcept { return !(a == b); }

// Win32 absolute mouse coordinates: 0..65535 spanning the virtual desktop
// (MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK).
struct AbsolutePoint {
    std::int32_t x;
    std::int32_t y;
};

inline bool operator==(AbsolutePoint a, AbsolutePoint b) noexcept { return a.x == b.x && a.y == b.y; }

// Rectangle in virtual-desktop pixels.
struct ScreenRect {
    std::int32_t left;
    std::int32_t top;
    std::int32_t width;
    std::int32_t height;
};

struct ScreenGeometry {
    ScreenRect virtual_desktop; // the space SendInput absolute coordinates cover
    ScreenRect target;          // where the cursor may go: one monitor or the whole desktop
};

// State integers as returned by ai_pipeline/hand_kinematics/hand_tracker.py.
enum class HandGesture : std::int32_t { Neutral = 0, Pinch = 1, Fist = 2 };

enum class HandModel : std::uint8_t { ThreeClass, SevenClass };

// Timing/safety settings for the seven_class path (the product default).
// Defaults are single-user derived from the C10 guided replay. PR A gestures
// (fist hold-to-drag, palm pause-only) are ON; PR B gestures (peace right-click,
// like/dislike scroll) are OFF until their tests exist and pass.
struct Hand7GestureSettings {
    double fist_onset_seconds = 0.10;   // additional time after Hand7Policy confirms fist
    double fist_release_seconds = 0.20; // > onset
    double palm_onset_seconds = 0.55;   // ~0.80 s total with 5-frame policy at 20 FPS
    double palm_release_seconds = 0.10;
    double max_hold_seconds = 30.0;     // generous configurable watchdog
    double lookback_fist_seconds = 0.10;
    double lookback_palm_seconds = 0.10;
    double post_hold_seconds = 0.15;
    double glitch_tolerance_seconds = 0.05;
    double max_gap_seconds = 0.25;
    // PR B: peace right-click and like/dislike scroll are ON by default.
    // The timing values below only take effect when the matching switch is true;
    // with the switch false the interpreter row stays disabled (onset = 0).
    bool peace_right_click = true;
    bool like_dislike_scroll = true;
    double peace_onset_seconds = 0.45;
    double peace_release_seconds = 0.10;
    double peace_refractory_seconds = 1.2;
    double scroll_onset_seconds = 0.20;
    double scroll_release_seconds = 0.10;
    double scroll_period_seconds = 0.25;
    int scroll_wheel_delta = 120;        // WHEEL_DELTA units per notch
    double lookback_peace_seconds = 0.10;
    double lookback_scroll_seconds = 0.10;
    // Palm: movement is frozen for this many seconds after the palm is confirmed.
    // During the freeze the cursor cannot move, but right-click, scroll and drag
    // actions still work. After the freeze expires, movement resumes automatically.
    double palm_freeze_seconds = 3.0;
    // Optional override of the 7-class DLL path used by core_engine. Empty =
    // the pinned assets/hand7/hand_gesture_7class_c10.dll (S5 can be selected
    // here or with --hand7-dll).
    std::string dll_path;
};

// Additive 7-class state integers from Hand7Policy in seven_class mode.
// 0=no_gesture, 1=palm, 2=fist, 3=dislike, 4=like, 5=peace, 6=one.
// Fist (2) = hold-to-drag and palm (1) = pause-only are always mapped. Peace (5)
// and like/dislike (4/3) only act when their PR B switches are enabled.
enum class Hand7Gesture : std::int32_t {
    NoGesture = 0, Palm = 1, Fist = 2, Dislike = 3, Like = 4, Peace = 5, One = 6
};

// State integers as returned by ai_pipeline/gaze_intent/gaze_intent.py.
enum class EyeState : std::int32_t {
    Calibrating = -1,
    Neutral = 0,
    LeftWink = 1,
    RightWink = 2,
    SustainedClosure = 3
};

// Unknown integers yield an empty optional; callers treat them as Neutral.
std::optional<HandGesture> hand_gesture_from_int(std::int32_t value) noexcept;
std::optional<Hand7Gesture> hand7_gesture_from_int(std::int32_t value) noexcept;
std::optional<EyeState> eye_state_from_int(std::int32_t value) noexcept;

// How fresh a tracker sample is. Mirrors core::TrackingState; the host maps it explicitly so this
// library does not depend on the core headers.
//   Tracked: observed this frame (a sample with a point and no explicit state is Tracked: the old behaviour).
//   Held:    short dropout. `point` is the last smoothed point, replayed for cursor continuity; nothing was
//            measured, so it must not start a gesture or feed calibration.
//   Lost:    no usable position; any `point` is ignored.
enum class TrackerState : std::uint8_t { Tracked, Held, Lost };

// One tracker's output for one frame. `point` is empty whenever the tracker
// lost its target (Python's (-1, -1)) or DSP produced no stabilized value.
struct TrackerSample {
    std::optional<NormalizedPoint> point;
    std::int32_t state = 0;
    TrackerState tracking = TrackerState::Tracked; // appended with a default: {point, state} still compiles
};

// The sample's point only if it is a fresh observation: what calibration may learn from.
inline std::optional<NormalizedPoint> fresh_point(const TrackerSample& sample) noexcept {
    if (sample.tracking == TrackerState::Tracked) {
        return sample.point;
    }
    return std::nullopt;
}

// Phase 4 hand-off: everything the core loop gives the OS layer per frame.
struct FramePayload {
    double timestamp_seconds = 0.0; // monotonic, same clock the DSP filters use
    TrackerSample hand;
    TrackerSample gaze;
};

enum class MouseButton : std::uint8_t { Left = 0, Right = 1, Middle = 2 };
inline constexpr std::size_t kMouseButtonCount = 3;

enum class ButtonAction : std::uint8_t { Down, Up };

enum class ActionType : std::uint8_t { ButtonDown, ButtonUp, Click, TogglePause,
                                       Pause = 4,       // append-only: pause-only (never resumes)
                                       ScrollUp = 5,    // vertical wheel up (WHEEL_DELTA units)
                                       ScrollDown = 6 }; // vertical wheel down

struct Action {
    ActionType type = ActionType::Click;
    MouseButton button = MouseButton::Left;
};

inline bool operator==(Action a, Action b) noexcept {
    return a.type == b.type && (a.type == ActionType::TogglePause || a.type == ActionType::Pause ||
                                a.button == b.button);
}

// Fixed-capacity list so the per-frame path never allocates.
class ActionList {
public:
    static constexpr std::size_t kCapacity = 8;

    bool push(Action action) noexcept {
        if (size_ == kCapacity) {
            return false;
        }
        items_[size_++] = action;
        return true;
    }
    void clear() noexcept { size_ = 0; }
    [[nodiscard]] std::size_t size() const noexcept { return size_; }
    [[nodiscard]] bool empty() const noexcept { return size_ == 0; }
    const Action& operator[](std::size_t index) const noexcept { return items_[index]; }
    const Action* begin() const noexcept { return items_.data(); }
    const Action* end() const noexcept { return items_.data() + size_; }

private:
    std::array<Action, kCapacity> items_{};
    std::size_t size_ = 0;
};

// Finite and inside [0, 1] on both axes.
bool is_normalized(NormalizedPoint point) noexcept;

} // namespace osi
