// ============================================================================
//  Opt-in Core Engine Timing & Lifecycle Witness (Contract v1.1)
//
//  Component Owner: Engineer 1 (Core Engine — Karim Hossam)
//  Contract: core_engine_timing_witness_v1 (E1_TIMING_INSTRUMENTATION_CONTRACT_V1_1_FINAL.md)
//
//  Design guarantees:
//   * Strictly opt-in (--timing-witness <path.json>, default OFF).
//   * Zero locks, zero heap allocations, and zero disk/pipe I/O on captureThread.
//   * Zero lines added inside aiBody().
//   * Direct Win32 QueryPerformanceCounter / QueryPerformanceFrequency on Windows.
//   * Refuse-to-overwrite validation before camera/thread startup and atomic
//     non-replacing commit (<path>.tmp.<pid> -> <path>) post-teardown only.
//   * Deterministic, fail-closed 10-reason shutdown state machine where any
//     non-timer interrupt/fault at or before g_run_false_qpc strictly outranks
//     duration_elapsed.
// ============================================================================
#pragma once

#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include "tracking_types.hpp"

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <unistd.h>
#endif

namespace core {

inline constexpr const char* kTimingWitnessSchemaVersion = "core_engine_timing_witness_v1";

// Closed 10-value shutdown reason enum (Contract v1.1 Section 3.2).
// Precedence order for tie-breaking among non-timer triggers when observed concurrently:
// lower numeric value (1..9) strictly outranks DurationElapsed (10).
enum class ShutdownReason : int {
    None                   = 0,
    InitFailed             = 1,
    InterruptedBeforeReady = 2,
    SignalInterrupt        = 3,
    HotkeyF9               = 4,
    TrayExit               = 5,
    PreviewQuit            = 6,
    SourceLost             = 7,
    FrameFormatChanged     = 8,
    AiDone                 = 9,
    DurationElapsed        = 10,
    Count                  = 11
};

inline const char* toString(ShutdownReason r) {
    switch (r) {
        case ShutdownReason::InitFailed:             return "init_failed";
        case ShutdownReason::InterruptedBeforeReady: return "interrupted_before_ready";
        case ShutdownReason::SignalInterrupt:        return "signal_interrupt";
        case ShutdownReason::HotkeyF9:               return "hotkey_f9";
        case ShutdownReason::TrayExit:               return "tray_exit";
        case ShutdownReason::PreviewQuit:            return "preview_quit";
        case ShutdownReason::SourceLost:             return "source_lost";
        case ShutdownReason::FrameFormatChanged:     return "frame_format_changed";
        case ShutdownReason::AiDone:                 return "ai_done";
        case ShutdownReason::DurationElapsed:        return "duration_elapsed";
        default:                                     return "init_failed";
    }
}

enum class SignalSubtype : int {
    None         = 0,
    SigInt       = 1,
    SigTerm      = 2,
    CtrlC        = 3,
    CtrlBreak    = 4,
    CtrlClose    = 5,
    CtrlLogoff   = 6,
    CtrlShutdown = 7
};

inline const char* toString(SignalSubtype s) {
    switch (s) {
        case SignalSubtype::SigInt:       return "SIGINT";
        case SignalSubtype::SigTerm:      return "SIGTERM";
        case SignalSubtype::CtrlC:        return "CTRL_C";
        case SignalSubtype::CtrlBreak:    return "CTRL_BREAK";
        case SignalSubtype::CtrlClose:    return "CTRL_CLOSE";
        case SignalSubtype::CtrlLogoff:   return "CTRL_LOGOFF";
        case SignalSubtype::CtrlShutdown: return "CTRL_SHUTDOWN";
        default:                          return nullptr;
    }
}

struct ClockSample {
    int64_t           qpc_ticks = 0;
    Clock::time_point steady{};
};

inline int64_t queryQpcFrequencyHz() {
#ifdef _WIN32
    LARGE_INTEGER freq{};
    if (QueryPerformanceFrequency(&freq) && freq.QuadPart > 0) {
        return static_cast<int64_t>(freq.QuadPart);
    }
    return 10000000LL;
#else
    return 1000000000LL;
#endif
}

inline int64_t queryQpcTicks() {
#ifdef _WIN32
    LARGE_INTEGER counter{};
    QueryPerformanceCounter(&counter);
    return static_cast<int64_t>(counter.QuadPart);
#else
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
               Clock::now().time_since_epoch())
        .count();
#endif
}

inline const char* steadyClockSourceName() {
#ifdef _WIN32
    return "win32_qpc";
#else
    return "steady_clock_ns";
#endif
}

// Probe once at startup whether std::chrono::steady_clock::now() uses exact 10 MHz Win32 QPC
// ticks scaled by 100 ns (standard MSVC STL behavior on Windows 10/11).
inline bool probeSteadyIsExact10MhzQpc(int64_t qpc_freq_hz) {
#ifdef _WIN32
    if (qpc_freq_hz != 10000000LL) return false;
    const int64_t q0 = queryQpcTicks();
    const auto tp    = Clock::now();
    const int64_t q1 = queryQpcTicks();
    const int64_t ns = std::chrono::duration_cast<std::chrono::nanoseconds>(tp.time_since_epoch()).count();
    if (ns < 0 || (ns % 100LL) != 0LL) return false;
    const int64_t derived = ns / 100LL;
    return derived >= q0 && derived <= q1;
#else
    (void)qpc_freq_hz;
    return false;
#endif
}

inline int64_t qpcTicksForSteady(Clock::time_point tp, bool exact_10mhz_qpc) {
    if (exact_10mhz_qpc) {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(tp.time_since_epoch()).count() / 100LL;
    }
#ifndef _WIN32
    return std::chrono::duration_cast<std::chrono::nanoseconds>(tp.time_since_epoch()).count();
#else
    return queryQpcTicks();
#endif
}

// Paired independent read of raw QPC and std::chrono::steady_clock (used for anchors so
// internal clock unity |steady_rel_s - (qpc - p_t0_qpc)/freq| is genuinely tested).
inline ClockSample samplePairedClock() {
    ClockSample s;
    s.qpc_ticks = queryQpcTicks();
    s.steady    = Clock::now();
    return s;
}

inline double steadyRelSeconds(Clock::time_point t, Clock::time_point epoch) {
    return std::chrono::duration<double>(t - epoch).count();
}

inline double qpcDeltaSeconds(int64_t ticks, int64_t freq_hz) {
    return (freq_hz > 0) ? (static_cast<double>(ticks) / static_cast<double>(freq_hz)) : 0.0;
}

struct ObservedStopSignal {
    ShutdownReason reason    = ShutdownReason::None;
    int64_t        qpc_ticks = 0;
};

inline constexpr uint32_t shutdownReasonBit(ShutdownReason r) {
    return (static_cast<int>(r) > 0 && static_cast<int>(r) < static_cast<int>(ShutdownReason::Count))
               ? (1u << static_cast<int>(r))
               : 0u;
}

// Lock-free, fail-closed shutdown-reason state machine.
// Safe to call concurrently from captureThread, main thread, Win32 consoleHandler, and signal handlers.
class ShutdownTracker {
public:
    ShutdownTracker() { reset(); }

    void reset() {
        primary_reason_.store(static_cast<int>(ShutdownReason::None), std::memory_order_relaxed);
        observed_mask_.store(0u, std::memory_order_relaxed);
        signal_subtype_.store(static_cast<int>(SignalSubtype::None), std::memory_order_relaxed);
        teardown_entered_.store(false, std::memory_order_relaxed);
        g_run_false_qpc_.store(0, std::memory_order_relaxed);
        for (auto& slot : first_qpc_) {
            slot.store(0, std::memory_order_relaxed);
        }
    }

    static constexpr uint32_t bitFor(ShutdownReason r) { return shutdownReasonBit(r); }

    static constexpr uint32_t kNonTimerMask =
        shutdownReasonBit(ShutdownReason::InitFailed) |
        shutdownReasonBit(ShutdownReason::InterruptedBeforeReady) |
        shutdownReasonBit(ShutdownReason::SignalInterrupt) |
        shutdownReasonBit(ShutdownReason::HotkeyF9) |
        shutdownReasonBit(ShutdownReason::TrayExit) |
        shutdownReasonBit(ShutdownReason::PreviewQuit) |
        shutdownReasonBit(ShutdownReason::SourceLost) |
        shutdownReasonBit(ShutdownReason::FrameFormatChanged) |
        shutdownReasonBit(ShutdownReason::AiDone);

    // Record any non-timer stop trigger (or explicit failure).
    // Fail-closed: if teardown has not yet begun (or if qpc_ticks <= g_run_false_qpc_),
    // a non-timer trigger strictly outranks DurationElapsed.
    void recordStop(ShutdownReason reason,
                    int64_t qpc_ticks = queryQpcTicks(),
                    SignalSubtype subtype = SignalSubtype::None) {
        const int idx = static_cast<int>(reason);
        if (idx <= 0 || idx >= static_cast<int>(ShutdownReason::Count)) return;
        if (reason == ShutdownReason::DurationElapsed) {
            (void)tryLatchDurationElapsed(qpc_ticks);
            return;
        }

        int64_t expected_qpc = 0;
        first_qpc_[size_t(idx)].compare_exchange_strong(expected_qpc, qpc_ticks, std::memory_order_acq_rel);
        observed_mask_.fetch_or(bitFor(reason), std::memory_order_seq_cst);

        if (reason == ShutdownReason::SignalInterrupt && subtype != SignalSubtype::None) {
            int expected_sig = static_cast<int>(SignalSubtype::None);
            signal_subtype_.compare_exchange_strong(
                expected_sig, static_cast<int>(subtype), std::memory_order_acq_rel);
        }

        // Attempt to claim primary_reason if unlatched.
        int expected_primary = static_cast<int>(ShutdownReason::None);
        if (primary_reason_.compare_exchange_strong(expected_primary, idx, std::memory_order_seq_cst)) {
            return;
        }

        // Fail-closed race resolution: if DurationElapsed raced before g_run_false_qpc_ was
        // committed, OR if this non-timer event's QPC tick is <= g_run_false_qpc_, supersede it.
        const bool in_teardown = teardown_entered_.load(std::memory_order_seq_cst);
        const int64_t g_false  = g_run_false_qpc_.load(std::memory_order_seq_cst);
        const bool at_or_before_teardown = (!in_teardown) || (g_false > 0 && qpc_ticks <= g_false);
        if (at_or_before_teardown &&
            expected_primary == static_cast<int>(ShutdownReason::DurationElapsed)) {
            primary_reason_.compare_exchange_strong(expected_primary, idx, std::memory_order_seq_cst);
        }
    }

    // Record a pre-ready startup abort (InitFailed or InterruptedBeforeReady).
    // Promotes the primary reason to the pre-ready abort reason while preserving any earlier
    // signal_interrupt + signal_subtype inside observed_stop_signals[].
    void recordPreReadyFailure(ShutdownReason reason, int64_t qpc_ticks = queryQpcTicks()) {
        if (reason != ShutdownReason::InitFailed && reason != ShutdownReason::InterruptedBeforeReady) {
            recordStop(reason, qpc_ticks);
            return;
        }
        const int idx = static_cast<int>(reason);
        int64_t expected_qpc = 0;
        first_qpc_[size_t(idx)].compare_exchange_strong(expected_qpc, qpc_ticks, std::memory_order_acq_rel);
        observed_mask_.fetch_or(bitFor(reason), std::memory_order_seq_cst);
        primary_reason_.store(idx, std::memory_order_seq_cst);
    }

    // Attempt to latch DurationElapsed at native timer expiry (main.cpp L1318).
    // Returns true iff DurationElapsed cleanly won with zero prior/concurrent non-timer triggers.
    bool tryLatchDurationElapsed(int64_t qpc_ticks = queryQpcTicks()) {
        const int idx = static_cast<int>(ShutdownReason::DurationElapsed);
        int64_t expected_qpc = 0;
        first_qpc_[size_t(idx)].compare_exchange_strong(expected_qpc, qpc_ticks, std::memory_order_acq_rel);
        const uint32_t prev_mask = observed_mask_.fetch_or(bitFor(ShutdownReason::DurationElapsed),
                                                           std::memory_order_seq_cst);

        if ((prev_mask & kNonTimerMask) != 0u) {
            ensureNonTimerPrimary(prev_mask & kNonTimerMask);
            return false;
        }

        int expected_primary = static_cast<int>(ShutdownReason::None);
        if (!primary_reason_.compare_exchange_strong(expected_primary, idx, std::memory_order_seq_cst)) {
            return expected_primary == idx;
        }

        // Re-check for any concurrent non-timer trigger observed at/before qpc_ticks.
        const uint32_t post_mask = observed_mask_.load(std::memory_order_seq_cst);
        if ((post_mask & kNonTimerMask) != 0u) {
            const ShutdownReason winner = earliestOrHighestPrecedence(post_mask & kNonTimerMask);
            const int w_idx = static_cast<int>(winner);
            if (winner != ShutdownReason::None &&
                first_qpc_[size_t(w_idx)].load(std::memory_order_acquire) <= qpc_ticks) {
                int exp_dur = idx;
                primary_reason_.compare_exchange_strong(exp_dur, w_idx, std::memory_order_seq_cst);
                return false;
            }
        }
        return primary_reason_.load(std::memory_order_seq_cst) == idx;
    }

    // Called immediately at g_run.store(false) (main.cpp L1322).
    // Any non-timer trigger with qpc_ticks <= g_run_false_qpc strictly outranks DurationElapsed;
    // any signal strictly after g_run_false_qpc is preserved in observed_stop_signals[] without
    // overriding a legitimately committed DurationElapsed primary reason.
    void enterTeardown(int64_t g_run_false_qpc = queryQpcTicks()) {
        g_run_false_qpc_.store(g_run_false_qpc, std::memory_order_seq_cst);
        teardown_entered_.store(true, std::memory_order_seq_cst);

        const uint32_t m = observed_mask_.load(std::memory_order_seq_cst);
        const uint32_t non_timer = m & kNonTimerMask;
        if (non_timer != 0u &&
            primary_reason_.load(std::memory_order_seq_cst) == static_cast<int>(ShutdownReason::DurationElapsed)) {
            const ShutdownReason winner = earliestAtOrBefore(non_timer, g_run_false_qpc);
            if (winner != ShutdownReason::None) {
                int exp_dur = static_cast<int>(ShutdownReason::DurationElapsed);
                primary_reason_.compare_exchange_strong(
                    exp_dur, static_cast<int>(winner), std::memory_order_seq_cst);
            }
        }
    }

    ShutdownReason primaryReason() const {
        const int v = primary_reason_.load(std::memory_order_seq_cst);
        if (v > 0 && v < static_cast<int>(ShutdownReason::Count)) {
            return static_cast<ShutdownReason>(v);
        }
        const uint32_t m = observed_mask_.load(std::memory_order_seq_cst);
        if ((m & kNonTimerMask) != 0u) {
            return earliestOrHighestPrecedence(m & kNonTimerMask);
        }
        if ((m & bitFor(ShutdownReason::DurationElapsed)) != 0u) {
            return ShutdownReason::DurationElapsed;
        }
        return ShutdownReason::None;
    }

    SignalSubtype signalSubtype() const {
        return static_cast<SignalSubtype>(signal_subtype_.load(std::memory_order_acquire));
    }

    std::vector<ObservedStopSignal> observedSignalsSorted() const {
        std::vector<ObservedStopSignal> out;
        const uint32_t m = observed_mask_.load(std::memory_order_acquire);
        for (int i = 1; i < static_cast<int>(ShutdownReason::Count); ++i) {
            if ((m & (1u << i)) != 0u) {
                ObservedStopSignal s;
                s.reason    = static_cast<ShutdownReason>(i);
                s.qpc_ticks = first_qpc_[size_t(i)].load(std::memory_order_acquire);
                out.push_back(s);
            }
        }
        std::sort(out.begin(), out.end(), [](const ObservedStopSignal& a, const ObservedStopSignal& b) {
            if (a.qpc_ticks != b.qpc_ticks) return a.qpc_ticks < b.qpc_ticks;
            return static_cast<int>(a.reason) < static_cast<int>(b.reason);
        });
        return out;
    }

private:
    ShutdownReason earliestOrHighestPrecedence(uint32_t non_timer_bits) const {
        ShutdownReason best = ShutdownReason::None;
        int64_t best_qpc = 0;
        for (int i = 1; i < static_cast<int>(ShutdownReason::DurationElapsed); ++i) {
            if ((non_timer_bits & (1u << i)) == 0u) continue;
            const int64_t q = first_qpc_[size_t(i)].load(std::memory_order_acquire);
            if (best == ShutdownReason::None ||
                (q > 0 && (best_qpc == 0 || q < best_qpc)) ||
                (q == best_qpc && i < static_cast<int>(best))) {
                best     = static_cast<ShutdownReason>(i);
                best_qpc = q;
            }
        }
        return best;
    }

    ShutdownReason earliestAtOrBefore(uint32_t non_timer_bits, int64_t cutoff_qpc) const {
        ShutdownReason best = ShutdownReason::None;
        int64_t best_qpc = 0;
        for (int i = 1; i < static_cast<int>(ShutdownReason::DurationElapsed); ++i) {
            if ((non_timer_bits & (1u << i)) == 0u) continue;
            const int64_t q = first_qpc_[size_t(i)].load(std::memory_order_acquire);
            if (q > cutoff_qpc) continue;
            if (best == ShutdownReason::None || q < best_qpc ||
                (q == best_qpc && i < static_cast<int>(best))) {
                best     = static_cast<ShutdownReason>(i);
                best_qpc = q;
            }
        }
        return best;
    }

    void ensureNonTimerPrimary(uint32_t non_timer_bits) {
        const ShutdownReason winner = earliestOrHighestPrecedence(non_timer_bits);
        if (winner == ShutdownReason::None) return;
        int expected = static_cast<int>(ShutdownReason::None);
        if (primary_reason_.compare_exchange_strong(expected, static_cast<int>(winner), std::memory_order_seq_cst)) {
            return;
        }
        if (expected == static_cast<int>(ShutdownReason::DurationElapsed)) {
            primary_reason_.compare_exchange_strong(expected, static_cast<int>(winner), std::memory_order_seq_cst);
        }
    }

    std::atomic<int>      primary_reason_{0};
    std::atomic<uint32_t> observed_mask_{0};
    std::atomic<int>      signal_subtype_{0};
    std::atomic<bool>     teardown_entered_{false};
    std::atomic<int64_t>  g_run_false_qpc_{0};
    std::array<std::atomic<int64_t>, static_cast<size_t>(ShutdownReason::Count)> first_qpc_{};
};

// Lock-free captureThread boundary recorder.
// Written exclusively by captureThread using memory_order_relaxed; read by main thread only after th_cap.join().
struct AtomicCaptureRecord {
    std::atomic<bool>     recorded{false};
    std::atomic<uint64_t> frame_id{0};
    std::atomic<int64_t>  qpc_ticks{0};

    void storeRelaxed(uint64_t fid, int64_t qpc) {
        frame_id.store(fid, std::memory_order_relaxed);
        qpc_ticks.store(qpc, std::memory_order_relaxed);
        recorded.store(true, std::memory_order_relaxed);
    }
};

struct TimingAnchor {
    int         seq          = 0;
    std::string kind;        // "start" | "mid" | "end"
    int64_t     qpc_ticks    = 0;
    double      steady_rel_s = 0.0;
    uint64_t    captured     = 0;
    uint64_t    submitted    = 0;
};

struct WitnessConfigSnapshot {
    int         requested_seconds = 0;
    std::string frame_policy      = "latest-only";  // "latest-only" | "process-all"
    std::string os_mode           = "log";          // "log" | "win32"
    std::string filter_mode       = "dsp";          // "dsp" | "builtin" | "none"
    bool        hand_enabled      = true;
    bool        gaze_enabled      = true;
};

struct WitnessCameraSnapshot {
    bool        from_file          = false;
    bool        negotiated_valid   = false;
    bool        effective_valid    = false;
    bool        advisory_valid     = false;
    int         index              = 0;
    std::string requested_backend;  // lowercase: "auto" | "dshow" | "msmf"
    std::string negotiated_backend; // lowercase: "msmf" | "dshow" | ...
    std::string fourcc;
    int         width              = 0;
    int         height             = 0;
    double      requested_fps      = 0.0;
    double      reported_fps       = 0.0;
    double      effective_fps      = 0.0;
    double      luma_mean          = 0.0;
    double      noise_sigma        = 0.0;
    double      auto_exposure      = 0.0;
};

struct WitnessCountsSnapshot {
    uint64_t captured           = 0;
    uint64_t processed          = 0;
    uint64_t evicted            = 0;
    uint64_t skipped            = 0;
    uint64_t stale              = 0;
    uint64_t py_errors          = 0;
    uint64_t submitted          = 0;
    bool     has_recorder       = false;
    bool     recorder_complete  = false;
    uint64_t recorder_stored    = 0;
    uint64_t recorder_attempted = 0;
    uint64_t recorder_overflow  = 0;
};

class TimingWitness {
public:
    TimingWitness() {
        qpc_freq_hz_          = queryQpcFrequencyHz();
        steady_exact_10mhz_   = probeSteadyIsExact10MhzQpc(qpc_freq_hz_);
    }

    // Validate output path before camera/Python startup (refuse to overwrite pre-existing file).
    bool prepare(const std::string& utf8_path, std::string& error_out) {
        enabled_ = false;
        if (utf8_path.empty()) return true;

        std::error_code ec;
        const std::filesystem::path target = std::filesystem::u8path(utf8_path);
        if (target.empty() || !target.has_filename()) {
            error_out = "--timing-witness path must name a JSON file";
            return false;
        }
        if (std::filesystem::exists(target, ec)) {
            error_out = "--timing-witness refuses to overwrite existing file: " + utf8_path;
            return false;
        }
        if (ec) {
            error_out = "--timing-witness cannot inspect target path: " + ec.message();
            return false;
        }

        const std::filesystem::path parent = target.has_parent_path()
                                                 ? target.parent_path()
                                                 : std::filesystem::current_path(ec);
        if (ec || !std::filesystem::exists(parent, ec) || !std::filesystem::is_directory(parent, ec)) {
            error_out = "--timing-witness parent directory does not exist: " + parent.u8string();
            return false;
        }

        // Probe writability with a PID-scoped temporary file and immediately clean it up.
        const std::filesystem::path probe = makeTempPath(target, ".probe");
        {
            std::ofstream ofs(probe, std::ios::out | std::ios::trunc | std::ios::binary);
            if (!ofs.is_open()) {
                error_out = "--timing-witness parent directory is not writable: " + parent.u8string();
                return false;
            }
        }
        std::filesystem::remove(probe, ec);

        target_path_        = target;
        qpc_freq_hz_        = queryQpcFrequencyHz();
        steady_exact_10mhz_ = probeSteadyIsExact10MhzQpc(qpc_freq_hz_);
        enabled_            = true;
        return true;
    }

    bool enabled() const { return enabled_; }
    int64_t qpcFrequencyHz() const { return qpc_freq_hz_; }
    bool steadyIsExact10MhzQpc() const { return steady_exact_10mhz_; }
    ShutdownTracker& shutdown() { return shutdown_; }
    const ShutdownTracker& shutdown() const { return shutdown_; }

    void setConfig(const WitnessConfigSnapshot& cfg) { cfg_ = cfg; }
    void setCamera(const WitnessCameraSnapshot& cam) {
        cam_ = cam;
        cam_.requested_backend  = toLowerCopy(cam_.requested_backend);
        cam_.negotiated_backend = toLowerCopy(cam_.negotiated_backend);
    }

    void recordPipelineEpoch(Clock::time_point p_t0) {
        p_t0_valid_       = true;
        p_t0_steady_      = p_t0;
        p_t0_qpc_         = qpcTicksForSteady(p_t0, steady_exact_10mhz_);
    }

    void recordTimerStart(Clock::time_point t_start) {
        t_start_valid_  = true;
        t_start_steady_ = t_start;
        t_start_qpc_    = qpcTicksForSteady(t_start, steady_exact_10mhz_);
        // Ensure strict ticks[0] < t_start_qpc if START anchor was emitted on the same tick.
        if (!anchors_.empty() && anchors_[0].kind == "start" && t_start_qpc_ <= anchors_[0].qpc_ticks) {
            while (queryQpcTicks() <= anchors_[0].qpc_ticks) {}
            t_start_steady_ = Clock::now();
            t_start_qpc_    = qpcTicksForSteady(t_start_steady_, steady_exact_10mhz_);
        }
        t_start_rel_s_ = p_t0_valid_ ? qpcDeltaSeconds(t_start_qpc_ - p_t0_qpc_, qpc_freq_hz_) : 0.0;
    }

    int64_t timerStartQpc() const { return t_start_qpc_; }

    int64_t recordTimerStop(Clock::time_point t_stop) {
        if (timer_stop_valid_) return timer_stop_qpc_;
        timer_stop_valid_ = true;
        timer_stop_qpc_   = qpcTicksForSteady(t_stop, steady_exact_10mhz_);
        if (!anchors_.empty() && anchors_.back().kind == "mid" && timer_stop_qpc_ <= anchors_.back().qpc_ticks) {
            while (queryQpcTicks() <= anchors_.back().qpc_ticks) {}
            timer_stop_qpc_ = qpcTicksForSteady(Clock::now(), steady_exact_10mhz_);
        }
        if (t_start_valid_ && timer_stop_qpc_ < t_start_qpc_) {
            timer_stop_qpc_ = t_start_qpc_;
        }
        timer_stop_rel_s_ = p_t0_valid_ ? qpcDeltaSeconds(timer_stop_qpc_ - p_t0_qpc_, qpc_freq_hz_) : 0.0;
        timer_elapsed_s_  = t_start_valid_ ? qpcDeltaSeconds(timer_stop_qpc_ - t_start_qpc_, qpc_freq_hz_) : 0.0;
        return timer_stop_qpc_;
    }

    // Format a single live stdout [timing-anchor] line identically to the JSON anchor fields.
    static std::string formatAnchorLine(const TimingAnchor& a, int64_t qpc_freq_hz) {
        char buf[256];
        std::snprintf(buf, sizeof buf,
                      "[timing-anchor] seq=%d kind=%s qpc=%lld freq=%lld rel_s=%.7f cap=%llu sub=%llu",
                      a.seq,
                      a.kind.c_str(),
                      static_cast<long long>(a.qpc_ticks),
                      static_cast<long long>(qpc_freq_hz),
                      a.steady_rel_s,
                      static_cast<unsigned long long>(a.captured),
                      static_cast<unsigned long long>(a.submitted));
        return std::string(buf);
    }

    // Main-thread ONLY: capture independent raw QPC + steady_clock pair, append to anchors[],
    // and emit one flushed single-line stdout anchor.
    TimingAnchor emitAnchor(const char* kind, uint64_t captured, uint64_t submitted, bool print_stdout = true) {
        // For "end", ensure strict drain_complete_qpc < end.qpc_ticks (<= 100 ns spin if tied on same tick).
        if (kind && std::string(kind) == "end" && queue_drain_complete_) {
            const int64_t floor_qpc = std::max(drain_complete_qpc_, os_stop_qpc_);
            while (queryQpcTicks() <= floor_qpc) {}
        }

        const ClockSample s = samplePairedClock();
        TimingAnchor a;
        a.seq          = static_cast<int>(anchors_.size());
        a.kind         = kind ? kind : "";
        a.qpc_ticks    = s.qpc_ticks;
        a.steady_rel_s = p_t0_valid_ ? steadyRelSeconds(s.steady, p_t0_steady_) : 0.0;
        a.captured     = captured;
        a.submitted    = submitted;
        anchors_.push_back(a);

        if (print_stdout) {
            const std::string line = formatAnchorLine(a, qpc_freq_hz_);
            std::printf("%s\n", line.c_str());
            std::fflush(stdout);
        }
        return a;
    }

    // captureThread ONLY: lock-free relaxed atomic recording (no locks, allocations, or I/O).
    // read_ordinal is the 0-based count of successful reads (P.stats.captured before increment).
    void recordCaptureRead(uint64_t read_ordinal, Clock::time_point t_cap, bool& first_recorded_local) {
        const int64_t qpc = qpcTicksForSteady(t_cap, steady_exact_10mhz_);
        if (!first_recorded_local) {
            first_capture_.storeRelaxed(read_ordinal, qpc);
            first_recorded_local = true;
        }
        final_capture_.storeRelaxed(read_ordinal, qpc);
    }

    void recordCaptureEnqueue(uint64_t enqueued_frame_id, Clock::time_point t_cap) {
        const int64_t qpc = qpcTicksForSteady(t_cap, steady_exact_10mhz_);
        final_enqueued_capture_.storeRelaxed(enqueued_frame_id, qpc);
    }

    // Main-thread ONLY: record each result submission across in-loop (L1289) and teardown drain (L1325).
    void recordResultSubmit(uint64_t frame_id, double frame_capture_s, bool during_drain) {
        const int64_t qpc = queryQpcTicks();
        final_submit_valid_     = true;
        final_submit_frame_id_  = frame_id;
        final_submit_capture_s_ = frame_capture_s;
        final_submit_qpc_       = qpc;
        final_submit_rel_s_     = p_t0_valid_ ? qpcDeltaSeconds(qpc - p_t0_qpc_, qpc_freq_hz_) : 0.0;
        if (during_drain) ++drained_after_timer_count_;
    }

    // Main-thread teardown milestones.
    int64_t recordGRunFalse() {
        queue_drain_started_ = true;
        g_run_false_qpc_     = queryQpcTicks();
        if (timer_stop_valid_ && g_run_false_qpc_ < timer_stop_qpc_) {
            g_run_false_qpc_ = timer_stop_qpc_;
        }
        return g_run_false_qpc_;
    }
    void recordCapJoin()       { cap_join_qpc_       = std::max(queryQpcTicks(), g_run_false_qpc_); }
    void recordAiJoin()        { ai_join_qpc_        = std::max(queryQpcTicks(), cap_join_qpc_); }
    void recordDrainComplete() { drain_complete_qpc_ = std::max(queryQpcTicks(), std::max(ai_join_qpc_, final_submit_qpc_)); }
    void recordOsStop()        { os_stop_qpc_        = std::max(queryQpcTicks(), drain_complete_qpc_); queue_drain_complete_ = true; }

    void setCounts(const WitnessCountsSnapshot& c) { counts_ = c; }
    void setExitCode(int rc) { process_exit_code_ = rc; }

    const std::vector<TimingAnchor>& anchors() const { return anchors_; }

    // Serialize strictly RFC 8259 / allow_nan=False compliant JSON per Contract v1.1 Section 5.2.
    std::string serializeJson() const {
        std::ostringstream os;
        os << "{\n";
        os << "  \"schema_version\": " << jsonString(kTimingWitnessSchemaVersion) << ",\n";

        // clock
        os << "  \"clock\": {\n";
        os << "    \"steady_clock_source\": " << jsonString(steadyClockSourceName()) << ",\n";
        os << "    \"qpc_freq_hz\": " << qpc_freq_hz_ << "\n";
        os << "  },\n";

        // config
        os << "  \"config\": {\n";
        os << "    \"requested_seconds\": " << cfg_.requested_seconds << ",\n";
        os << "    \"frame_policy\": " << jsonString(cfg_.frame_policy) << ",\n";
        os << "    \"os_mode\": " << jsonString(cfg_.os_mode) << ",\n";
        os << "    \"filter_mode\": " << jsonString(cfg_.filter_mode) << ",\n";
        os << "    \"hand_enabled\": " << (cfg_.hand_enabled ? "true" : "false") << ",\n";
        os << "    \"gaze_enabled\": " << (cfg_.gaze_enabled ? "true" : "false") << "\n";
        os << "  },\n";

        // camera
        os << "  \"camera\": {\n";
        os << "    \"index\": ";
        if (cam_.from_file) os << "null";
        else os << cam_.index;
        os << ",\n";
        os << "    \"requested_backend\": ";
        if (cam_.from_file || cam_.requested_backend.empty()) os << "null";
        else os << jsonString(cam_.requested_backend);
        os << ",\n";
        os << "    \"negotiated_backend\": ";
        if (!cam_.negotiated_valid || cam_.negotiated_backend.empty()) os << "null";
        else os << jsonString(cam_.negotiated_backend);
        os << ",\n";
        os << "    \"fourcc\": ";
        if (!cam_.negotiated_valid || cam_.fourcc.empty()) os << "null";
        else os << jsonString(cam_.fourcc);
        os << ",\n";
        os << "    \"width\": ";
        if (!cam_.negotiated_valid) os << "null";
        else os << cam_.width;
        os << ",\n";
        os << "    \"height\": ";
        if (!cam_.negotiated_valid) os << "null";
        else os << cam_.height;
        os << ",\n";
        os << "    \"requested_fps\": " << jsonNumber(cam_.requested_fps, 1) << ",\n";
        os << "    \"reported_fps\": " << (cam_.negotiated_valid ? jsonNumber(cam_.reported_fps, 3) : "null") << ",\n";
        os << "    \"effective_fps\": " << (cam_.effective_valid ? jsonNumber(cam_.effective_fps, 3) : "null") << ",\n";
        os << "    \"advisory_startup\": {\n";
        os << "      \"luma_mean\": " << (cam_.advisory_valid ? jsonNumber(cam_.luma_mean, 2) : "null") << ",\n";
        os << "      \"noise_sigma\": " << (cam_.advisory_valid ? jsonNumber(cam_.noise_sigma, 3) : "null") << ",\n";
        os << "      \"auto_exposure\": " << (cam_.advisory_valid ? jsonNumber(cam_.auto_exposure, 4) : "null") << "\n";
        os << "    }\n";
        os << "  },\n";

        // lifecycle
        const ShutdownReason primary = shutdown_.primaryReason();
        const SignalSubtype sig_sub  = shutdown_.signalSubtype();
        const auto observed          = shutdown_.observedSignalsSorted();
        os << "  \"lifecycle\": {\n";
        os << "    \"p_t0_qpc\": " << (p_t0_valid_ ? std::to_string(p_t0_qpc_) : "null") << ",\n";
        os << "    \"t_start_qpc\": " << (t_start_valid_ ? std::to_string(t_start_qpc_) : "null") << ",\n";
        os << "    \"t_start_rel_s\": " << (t_start_valid_ ? jsonNumber(t_start_rel_s_, 7) : "null") << ",\n";
        os << "    \"timer_stop_qpc\": " << (timer_stop_valid_ ? std::to_string(timer_stop_qpc_) : "null") << ",\n";
        os << "    \"timer_stop_rel_s\": " << (timer_stop_valid_ ? jsonNumber(timer_stop_rel_s_, 7) : "null") << ",\n";
        os << "    \"timer_elapsed_s\": " << (timer_stop_valid_ ? jsonNumber(timer_elapsed_s_, 7) : "null") << ",\n";
        os << "    \"shutdown_reason\": " << jsonString(toString(primary)) << ",\n";
        const char* sig_str = (primary == ShutdownReason::SignalInterrupt || sig_sub != SignalSubtype::None)
                                  ? toString(sig_sub)
                                  : nullptr;
        os << "    \"signal_subtype\": " << (sig_str ? jsonString(sig_str) : "null") << ",\n";
        os << "    \"observed_stop_signals\": [";
        if (!observed.empty()) {
            os << "\n";
            for (size_t i = 0; i < observed.size(); ++i) {
                os << "      {\"reason\": " << jsonString(toString(observed[i].reason))
                   << ", \"qpc_ticks\": " << observed[i].qpc_ticks << "}";
                if (i + 1 < observed.size()) os << ",";
                os << "\n";
            }
            os << "    ";
        }
        os << "],\n";
        os << "    \"process_exit_code\": " << process_exit_code_ << "\n";
        os << "  },\n";

        // anchors
        os << "  \"anchors\": [";
        if (!anchors_.empty()) {
            os << "\n";
            for (size_t i = 0; i < anchors_.size(); ++i) {
                const auto& a = anchors_[i];
                os << "    {\"seq\": " << a.seq
                   << ", \"kind\": " << jsonString(a.kind)
                   << ", \"qpc_ticks\": " << a.qpc_ticks
                   << ", \"steady_rel_s\": " << jsonNumber(a.steady_rel_s, 7)
                   << ", \"captured\": " << a.captured
                   << ", \"submitted\": " << a.submitted << "}";
                if (i + 1 < anchors_.size()) os << ",";
                os << "\n";
            }
            os << "  ";
        }
        os << "],\n";

        // capture_bounds (main thread reads only after th_cap.join())
        os << "  \"capture_bounds\": {\n";
        os << "    \"first_capture\": " << formatCaptureBound(first_capture_) << ",\n";
        os << "    \"final_capture\": " << formatCaptureBound(final_capture_) << ",\n";
        os << "    \"final_enqueued_capture\": " << formatCaptureBound(final_enqueued_capture_) << "\n";
        os << "  },\n";

        // submission_and_drain
        os << "  \"submission_and_drain\": {\n";
        os << "    \"final_result_submit\": ";
        if (!final_submit_valid_) {
            os << "null,\n";
        } else {
            os << "{\n";
            os << "      \"frame_id\": " << final_submit_frame_id_ << ",\n";
            os << "      \"frame_capture_s\": " << jsonNumber(final_submit_capture_s_, 7) << ",\n";
            os << "      \"submit_qpc_ticks\": " << final_submit_qpc_ << ",\n";
            os << "      \"submit_rel_s\": " << jsonNumber(final_submit_rel_s_, 7) << ",\n";
            os << "      \"drained_after_timer_count\": " << drained_after_timer_count_ << "\n";
            os << "    },\n";
        }
        os << "    \"queue_drain\": ";
        if (!queue_drain_started_ || !queue_drain_complete_) {
            os << "null\n";
        } else {
            const int64_t drain_ticks = drain_complete_qpc_ - g_run_false_qpc_;
            const double drain_ms = (qpc_freq_hz_ > 0)
                                        ? (static_cast<double>(drain_ticks) * 1000.0 /
                                           static_cast<double>(qpc_freq_hz_))
                                        : 0.0;
            os << "{\n";
            os << "      \"g_run_false_qpc\": " << g_run_false_qpc_ << ",\n";
            os << "      \"cap_join_qpc\": " << cap_join_qpc_ << ",\n";
            os << "      \"ai_join_qpc\": " << ai_join_qpc_ << ",\n";
            os << "      \"drain_complete_qpc\": " << drain_complete_qpc_ << ",\n";
            os << "      \"os_stop_qpc\": " << os_stop_qpc_ << ",\n";
            os << "      \"drain_duration_ms\": " << formatDrainMs(drain_ticks, drain_ms) << "\n";
            os << "    }\n";
        }
        os << "  },\n";

        // counts
        os << "  \"counts\": {\n";
        os << "    \"captured\": " << counts_.captured << ",\n";
        os << "    \"processed\": " << counts_.processed << ",\n";
        os << "    \"evicted\": " << counts_.evicted << ",\n";
        os << "    \"skipped\": " << counts_.skipped << ",\n";
        os << "    \"stale\": " << counts_.stale << ",\n";
        os << "    \"py_errors\": " << counts_.py_errors << ",\n";
        os << "    \"submitted\": " << counts_.submitted << ",\n";
        os << "    \"recorder_complete\": "
           << (counts_.has_recorder ? (counts_.recorder_complete ? "true" : "false") : "null") << ",\n";
        os << "    \"recorder_stored\": "
           << (counts_.has_recorder ? std::to_string(counts_.recorder_stored) : "null") << ",\n";
        os << "    \"recorder_attempted\": "
           << (counts_.has_recorder ? std::to_string(counts_.recorder_attempted) : "null") << ",\n";
        os << "    \"recorder_overflow\": "
           << (counts_.has_recorder ? std::to_string(counts_.recorder_overflow) : "null") << "\n";
        os << "  }\n";
        os << "}\n";
        return os.str();
    }

    // Post-teardown ONLY: write to <target>.tmp.<pid> and atomically commit without overwriting.
    bool writeFinalAtomic(std::string& error_out) const {
        if (!enabled_) return true;

        const std::filesystem::path tmp = makeTempPath(target_path_, ".tmp");
        const std::string payload = serializeJson();
        {
            std::ofstream ofs(tmp, std::ios::out | std::ios::trunc | std::ios::binary);
            if (!ofs.is_open()) {
                error_out = "failed to open temporary timing witness file: " + tmp.u8string();
                return false;
            }
            ofs.write(payload.data(), static_cast<std::streamsize>(payload.size()));
            ofs.flush();
            if (!ofs.good()) {
                error_out = "failed writing temporary timing witness file: " + tmp.u8string();
                std::error_code rm_ec;
                std::filesystem::remove(tmp, rm_ec);
                return false;
            }
        }

#ifdef _WIN32
        // MoveFileExW with dwFlags=0 refuses to overwrite an existing destination file.
        if (!MoveFileExW(tmp.c_str(), target_path_.c_str(), 0)) {
            const DWORD err = GetLastError();
            std::error_code rm_ec;
            std::filesystem::remove(tmp, rm_ec);
            error_out = "failed to atomically commit timing witness (Win32 error " +
                        std::to_string(static_cast<unsigned long>(err)) + "): " + target_path_.u8string();
            return false;
        }
#else
        if (::link(tmp.c_str(), target_path_.c_str()) != 0) {
            std::error_code rm_ec;
            std::filesystem::remove(tmp, rm_ec);
            error_out = "failed to commit timing witness without overwrite: " + target_path_.u8string();
            return false;
        }
        std::error_code rm_ec;
        std::filesystem::remove(tmp, rm_ec);
#endif
        return true;
    }

private:
    static std::string toLowerCopy(std::string s) {
        for (char& ch : s) {
            ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
        }
        return s;
    }

    static std::string jsonString(const std::string& s) {
        std::string out;
        out.reserve(s.size() + 2);
        out.push_back('"');
        for (unsigned char ch : s) {
            switch (ch) {
                case '"':  out += "\\\""; break;
                case '\\': out += "\\\\"; break;
                case '\b': out += "\\b";  break;
                case '\f': out += "\\f";  break;
                case '\n': out += "\\n";  break;
                case '\r': out += "\\r";  break;
                case '\t': out += "\\t";  break;
                default:
                    if (ch < 0x20) {
                        char esc[8];
                        std::snprintf(esc, sizeof esc, "\\u%04x", static_cast<unsigned>(ch));
                        out += esc;
                    } else {
                        out.push_back(static_cast<char>(ch));
                    }
                    break;
            }
        }
        out.push_back('"');
        return out;
    }

    static std::string jsonNumber(double v, int precision) {
        if (!std::isfinite(v)) return "null";
        if (v == 0.0) v = 0.0; // normalize -0.0 -> 0.0
        std::ostringstream ss;
        ss << std::fixed << std::setprecision(precision) << v;
        return ss.str();
    }

    std::string formatDrainMs(int64_t drain_ticks, double drain_ms) const {
        if (!std::isfinite(drain_ms)) return "null";
        if (qpc_freq_hz_ == 10000000LL) {
            // Exact decimal representation: 1000 * drain_ticks / 10,000,000 == drain_ticks / 10,000 (4 dp).
            const bool neg = drain_ticks < 0;
            const uint64_t mag = neg ? static_cast<uint64_t>(-drain_ticks) : static_cast<uint64_t>(drain_ticks);
            char buf[64];
            std::snprintf(buf, sizeof buf, "%s%llu.%04llu",
                          neg ? "-" : "",
                          static_cast<unsigned long long>(mag / 10000ULL),
                          static_cast<unsigned long long>(mag % 10000ULL));
            return std::string(buf);
        }
        std::ostringstream ss;
        ss << std::setprecision(17) << drain_ms;
        return ss.str();
    }

    std::string formatCaptureBound(const AtomicCaptureRecord& rec) const {
        if (!rec.recorded.load(std::memory_order_acquire)) return "null";
        const uint64_t fid = rec.frame_id.load(std::memory_order_relaxed);
        const int64_t qpc  = rec.qpc_ticks.load(std::memory_order_relaxed);
        const double cap_s = p_t0_valid_ ? qpcDeltaSeconds(qpc - p_t0_qpc_, qpc_freq_hz_) : 0.0;
        std::ostringstream ss;
        ss << "{\"frame_id\": " << fid
           << ", \"capture_s\": " << jsonNumber(cap_s, 7)
           << ", \"qpc_ticks\": " << qpc << "}";
        return ss.str();
    }

    static std::filesystem::path makeTempPath(const std::filesystem::path& target, const char* tag) {
#ifdef _WIN32
        const unsigned long pid = static_cast<unsigned long>(GetCurrentProcessId());
#else
        const unsigned long pid = static_cast<unsigned long>(getpid());
#endif
        std::filesystem::path p = target;
        p += tag;
        p += ".";
        p += std::to_string(pid);
        return p;
    }

    bool                  enabled_            = false;
    std::filesystem::path target_path_;
    int64_t               qpc_freq_hz_        = 10000000LL;
    bool                  steady_exact_10mhz_ = false;

    WitnessConfigSnapshot cfg_;
    WitnessCameraSnapshot cam_;
    WitnessCountsSnapshot counts_;
    ShutdownTracker       shutdown_;

    bool              p_t0_valid_       = false;
    Clock::time_point p_t0_steady_{};
    int64_t           p_t0_qpc_         = 0;
    bool              t_start_valid_    = false;
    Clock::time_point t_start_steady_{};
    int64_t           t_start_qpc_      = 0;
    double            t_start_rel_s_    = 0.0;
    bool              timer_stop_valid_ = false;
    int64_t           timer_stop_qpc_   = 0;
    double            timer_stop_rel_s_ = 0.0;
    double            timer_elapsed_s_  = 0.0;

    std::vector<TimingAnchor> anchors_;

    AtomicCaptureRecord first_capture_;
    AtomicCaptureRecord final_capture_;
    AtomicCaptureRecord final_enqueued_capture_;

    bool     final_submit_valid_        = false;
    uint64_t final_submit_frame_id_     = 0;
    double   final_submit_capture_s_    = 0.0;
    int64_t  final_submit_qpc_          = 0;
    double   final_submit_rel_s_        = 0.0;
    uint64_t drained_after_timer_count_ = 0;

    bool    queue_drain_started_  = false;
    bool    queue_drain_complete_ = false;
    int64_t g_run_false_qpc_      = 0;
    int64_t cap_join_qpc_         = 0;
    int64_t ai_join_qpc_          = 0;
    int64_t drain_complete_qpc_   = 0;
    int64_t os_stop_qpc_          = 0;

    int process_exit_code_ = 0;
};

} // namespace core
