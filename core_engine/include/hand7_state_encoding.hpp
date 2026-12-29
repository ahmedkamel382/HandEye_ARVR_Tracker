#pragma once

// Shared wire contract between core_engine and os_integration for
// FramePayload.hand.state (the FramePayload struct itself is unchanged).
//
// Seven-class states are encoded in a distinct range:
//   0             -> no recognized gesture (NoGesture)
//   100 + class   -> recognized 7-class id 1..6 (100..106)
//
// Legacy three-class states are 0 = Neutral, 1 = Pinch, 2 = Fist, and raw
// 7-class ids 1..6 are also invalid on the wire. Both are rejected as
// unknown_states by the seven-class OS interpreter, fail-closed: an older
// v1.0.0 core emitting 1 (Pinch) must never be read as palm (class 1), and
// a new core's 100..106 must never be read as Pinch/Fist by an older OS layer.
#include <cstdint>

namespace hand7_wire {

inline constexpr std::int32_t kStateBase = 100;
inline constexpr std::int32_t kClassCount = 7;
inline constexpr std::int32_t kLegacyMaxState = 2;

// Binary class 0..6 -> wire state (0 or 100..106); invalid class -> 0.
inline constexpr std::int32_t encode(std::int32_t binary_class) noexcept {
    if (binary_class <= 0 || binary_class >= kClassCount) return 0;
    return kStateBase + binary_class;
}

// Wire state -> binary class 0..6, or -1 when invalid/legacy.
inline constexpr std::int32_t decode(std::int32_t wire_state) noexcept {
    if (wire_state == 0) return 0;
    if (wire_state >= kStateBase && wire_state < kStateBase + kClassCount) {
        return wire_state - kStateBase;
    }
    return -1;
}

inline constexpr bool is_legacy_or_raw(std::int32_t wire_state) noexcept {
    return wire_state > 0 && wire_state < kStateBase;
}

} // namespace hand7_wire
