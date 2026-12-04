// ============================================================================
//  Opt-in Core Engine Timing & Lifecycle Witness (Contract v1.1)
//
//  Component Owner: Engineer 1 (Core Engine — Karim Hossam)
//  Contract: core_engine_timing_witness_v1 (E1_TIMING_INSTRUMENTATION_CONTRACT_V1_1_FINAL.md)
//
//  Design guarantees:
//   * Strictly opt-in (--timing-witness <path.json>, default OFF).
//   * Default-OFF construction performs zero QPF/QPC/steady_clock probes and zero I/O.
//   * Zero locks, zero heap allocations, and zero disk/pipe I/O on captureThread
//     and inside signal/Win32 console control handlers.
//   * Zero lines added inside aiBody().
//   * Direct Win32 QueryPerformanceCounter / QueryPerformanceFrequency on Windows,
//     fail-closed on unsupported or invalid clocks (never fabricates frequency/ticks).
//   * Refuse-to-overwrite validation before camera/thread startup, exclusive creation
//     (CREATE_NEW / O_CREAT|O_EXCL) with strict ownership tracking for all probe/temp
//     siblings, and atomic non-replacing final commit post-teardown only.
//   * Process-lifetime static callback bridge with documented evidence cutoff,
//     in-flight callback drain, and deterministic adjudication over an immutable
//     FinalShutdownSnapshot where any non-timer stop at or before g_run_false_qpc
//     strictly outranks duration_elapsed and any stop strictly after g_run_false_qpc
//     remains logged without replacing a committed duration_elapsed primary reason.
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
#include <iomanip>
#include <sstream>
#include <string>
#include <thread>
#include <type_traits>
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
#include <cerrno>
#include <fcntl.h>
#include <unistd.h>
#endif

namespace core {

inline constexpr const char* kTimingWitnessSchemaVersion = "core_engine_timing_witness_v1";

// Closed 10-value shutdown reason enum (Contract v1.1 Section 3.2).
// Precedence order for tie-breaking among non-timer triggers on exact QPC tick ties:
// lower numeric value (1..9) strictly outranks higher values and DurationElapsed (10).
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

struct PreReadyExitDecision {
    int            exit_code = 130;
    ShutdownReason reason    = ShutdownReason::InterruptedBeforeReady;
};

// Post-join pre-ready exit classification matching baseline 95ef3d55:1270-1274 identically
// for both witness OFF and witness ON: P.ai_failed MUST be sampled AFTER th_ai.join().
inline PreReadyExitDecision classifyPreReadyExit(bool ai_failed_after_join) noexcept {
    if (ai_failed_after_join) {
        return {2, ShutdownReason::InitFailed};
    }
    return {130, ShutdownReason::InterruptedBeforeReady};
}

struct ClockSample {
    int64_t           qpc_ticks = 0;
    Clock::time_point steady{};
};

// Fail-closed QPC frequency query: never fabricates a frequency on Win32 failure.
inline bool tryQueryQpcFrequencyHz(int64_t& out_freq_hz) noexcept {
#ifdef _WIN32
    LARGE_INTEGER freq{};
    if (QueryPerformanceFrequency(&freq) != 0 && freq.QuadPart > 0) {
        out_freq_hz = static_cast<int64_t>(freq.QuadPart);
        return true;
    }
    out_freq_hz = 0;
    return false;
#else
    out_freq_hz = 1000000000LL;
    return true;
#endif
}

// Fail-closed QPC counter query: checks Win32 BOOL return value.
inline bool tryQueryQpcTicks(int64_t& out_ticks) noexcept {
#ifdef _WIN32
    LARGE_INTEGER counter{};
    if (QueryPerformanceCounter(&counter) != 0 && counter.QuadPart >= 0) {
        out_ticks = static_cast<int64_t>(counter.QuadPart);
        return true;
    }
    out_ticks = 0;
    return false;
#else
    const int64_t ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
                           Clock::now().time_since_epoch())
                           .count();
    if (ns < 0) {
        out_ticks = 0;
        return false;
    }
    out_ticks = ns;
    return true;
#endif
}

inline int64_t queryQpcFrequencyHz() noexcept {
    int64_t freq = 0;
    return tryQueryQpcFrequencyHz(freq) ? freq : 0;
}

inline int64_t queryQpcTicks() noexcept {
    int64_t ticks = 0;
    return tryQueryQpcTicks(ticks) ? ticks : 0;
}

// Bounded single-tick advance strictly past `ref_qpc` (<= 100 ns on healthy 10 MHz Win32 QPC).
// Guarantees finite termination if QueryPerformanceCounter ever fails or stalls so teardown
// and os->stop() can never hang indefinitely.
inline bool advancePastQpcTickBounded(
    int64_t ref_qpc,
    uint32_t max_iterations = 1000000u,
    bool (*try_qpc_fn)(int64_t&) noexcept = &tryQueryQpcTicks) noexcept
{
    if (!try_qpc_fn) return false;
    for (uint32_t i = 0; i < max_iterations; ++i) {
        int64_t now = 0;
        if (!try_qpc_fn(now)) {
            return false;
        }
        if (now > ref_qpc) {
            return true;
        }
        if ((i & 1023u) == 1023u) {
            std::this_thread::yield();
        }
    }
    return false;
}

inline const char* steadyClockSourceName() noexcept {
#ifdef _WIN32
    return "win32_qpc";
#else
    return "steady_clock_ns";
#endif
}

// Probe whether std::chrono::steady_clock::now() uses exact 10 MHz Win32 QPC ticks
// scaled by 100 ns (standard MSVC STL behavior on Windows 10/11).
// Called ONLY inside TimingWitness::prepare() when --timing-witness is enabled.
inline bool probeSteadyIsExact10MhzQpc(int64_t qpc_freq_hz) noexcept {
#ifdef _WIN32
    if (qpc_freq_hz != 10000000LL) return false;
    int64_t q0 = 0, q1 = 0;
    if (!tryQueryQpcTicks(q0)) return false;
    const auto tp = Clock::now();
    if (!tryQueryQpcTicks(q1)) return false;
    const int64_t ns = std::chrono::duration_cast<std::chrono::nanoseconds>(tp.time_since_epoch()).count();
    if (ns < 0 || (ns % 100LL) != 0LL) return false;
    const int64_t derived = ns / 100LL;
    return derived >= q0 && derived <= q1;
#else
    (void)qpc_freq_hz;
    return false;
#endif
}

// Injectable clock probe table for deterministic unit testing of clock fail-closed paths
// and default-OFF zero-probe invariance.
struct ClockProbes {
    bool (*query_freq)(int64_t&) noexcept     = &tryQueryQpcFrequencyHz;
    bool (*query_ticks)(int64_t&) noexcept    = &tryQueryQpcTicks;
    bool (*probe_exact_10mhz)(int64_t) noexcept = &probeSteadyIsExact10MhzQpc;
};

inline int64_t qpcTicksForSteady(Clock::time_point tp, bool exact_10mhz_qpc) noexcept {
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
inline ClockSample samplePairedClock() noexcept {
    ClockSample s;
    s.qpc_ticks = queryQpcTicks();
    s.steady    = Clock::now();
    return s;
}

inline double steadyRelSeconds(Clock::time_point t, Clock::time_point epoch) noexcept {
    return std::chrono::duration<double>(t - epoch).count();
}

inline double qpcDeltaSeconds(int64_t ticks, int64_t freq_hz) noexcept {
    return (freq_hz > 0) ? (static_cast<double>(ticks) / static_cast<double>(freq_hz)) : 0.0;
}

struct ObservedStopSignal {
    ShutdownReason reason    = ShutdownReason::None;
    int64_t        qpc_ticks = 0;
};

struct FinalShutdownSnapshot {
    bool                            valid               = false;
    ShutdownReason                  primary_reason      = ShutdownReason::None;
    SignalSubtype                   signal_subtype      = SignalSubtype::None;
    std::vector<ObservedStopSignal> observed_stop_signals;
    bool                            has_cutoff          = false;
    int64_t                         cutoff_qpc          = 0;
    int64_t                         evidence_cutoff_qpc = 0;
};

inline constexpr uint32_t shutdownReasonBit(ShutdownReason r) noexcept {
    return (static_cast<int>(r) > 0 && static_cast<int>(r) < static_cast<int>(ShutdownReason::Count))
               ? (1u << static_cast<int>(r))
               : 0u;
}

enum class StopEligibility : uint8_t {
    PreStopConfirmed  = 0u, // Producer observed g_run == true (or passed !teardown_initiated && g_run)
    CutoffEvaluated   = 1u, // Standalone ShutdownTracker::recordStop / callback (no g_run context): qpc <= cutoff_qpc
    PostStopConfirmed = 2u, // Producer observed g_run == false (strictly after stop transition)
    Empty             = 3u  // Sentinel (kEmptyPacked == UINT64_MAX)
};

// ============================================================================
//  Lock-free, deterministic shutdown-reason tracker & snapshot adjudicator.
//
//  Concurrency & lifetime model:
//   * Signal/console callbacks call recordStopFromCallback() / recordSignalAndStop():
//       1. Increment in_flight_callbacks_ (seq_cst)
//       2. Check accepting_events_ (seq_cst)
//       3. If armed: update ONE 64-bit packed atomic:
//            bits [63..62] = 2-bit StopEligibility (0=PreStopConfirmed < 1=CutoffEvaluated < 2=PostStopConfirmed)
//            bits [61..4]  = 58-bit qpc_ticks (domain 0..((1ULL<<58)-2), >912 years at 10 MHz)
//            bits [3..0]   = 4-bit SignalSubtype ordinal
//          per reason via lock-free unsigned min-CAS (zero locks, zero heap allocations,
//          zero I/O; NEVER overwrites primary; PreStopConfirmed always dominates
//          CutoffEvaluated/PostStopConfirmed; reversed publication converges to earliest
//          tick + coherent paired subtype).
//       4. Decrement in_flight_callbacks_ (release)
//   * Main thread commits ONE indivisible cutoff_qpc (g_run_false_qpc) via
//     commitCutoff(cutoff_qpc) at teardown entry.
//   * At the documented evidence cutoff (post os->stop() & END anchor, or on
//     pre-ready abort right before serialization), main thread calls
//     sealAndSnapshot(evidence_cutoff_qpc):
//       1. Sets accepting_events_ = false (seq_cst)
//       2. Spins/yields until in_flight_callbacks_ == 0 (seq_cst)
//       3. Deterministically adjudicates ONE immutable FinalShutdownSnapshot
//          from the now-quiescent packed slots:
//            - Pre-ready override (InitFailed > InterruptedBeforeReady) wins if set.
//            - Else if DurationElapsed is present and cutoff_qpc is committed:
//                * Any non-timer event that is PreStopConfirmed, OR (CutoffEvaluated
//                  with qpc_ticks <= cutoff_qpc), strictly outranks DurationElapsed
//                  (earliest tick, then lowest enum).
//                * Any PostStopConfirmed event (or CutoffEvaluated with qpc_ticks > cutoff_qpc)
//                  NEVER replaces DurationElapsed and remains preserved in
//                  observed_stop_signals[] (with the exact paired signal_subtype).
//            - Else earliest non-timer event wins (lowest enum on exact tick tie).
//   * Serialization reads EXCLUSIVELY from the immutable FinalShutdownSnapshot.
// ============================================================================
class ShutdownTracker {
public:
    static constexpr size_t   kReasonCount  = static_cast<size_t>(ShutdownReason::Count);
    static constexpr uint64_t kEmptyPacked  = UINT64_MAX;
    // Strict upper bound < (1ULL << 58) - 1 (>912 years at 10 MHz) so packed value
    // ((elig << 62) | (qpc << 4) | subtype_nibble) can never collide with kEmptyPacked (UINT64_MAX).
    static constexpr uint64_t kMaxPackedQpc = (1ULL << 58) - 2ULL;
    static constexpr uint64_t kPackedQpcMask = (1ULL << 58) - 1ULL;

    static_assert(sizeof(void*) != 8 || std::atomic<uint64_t>::is_always_lock_free,
                  "64-bit builds require lock-free uint64_t atomics for async signal safety");
    static_assert(sizeof(void*) != 8 || std::atomic<int64_t>::is_always_lock_free,
                  "64-bit builds require lock-free int64_t atomics for async signal safety");

    static constexpr uint32_t bitFor(ShutdownReason r) noexcept { return shutdownReasonBit(r); }

    static constexpr uint8_t subtypeToOrdinal(SignalSubtype s) noexcept {
        switch (s) {
            case SignalSubtype::SigInt:       return 0u;
            case SignalSubtype::SigTerm:      return 1u;
            case SignalSubtype::CtrlC:        return 2u;
            case SignalSubtype::CtrlBreak:    return 3u;
            case SignalSubtype::CtrlClose:    return 4u;
            case SignalSubtype::CtrlLogoff:   return 5u;
            case SignalSubtype::CtrlShutdown: return 6u;
            default:                          return 0xFu; // None loses exact-tick tie to any real subtype
        }
    }

    static constexpr SignalSubtype ordinalToSubtype(uint8_t ord) noexcept {
        switch (ord) {
            case 0u: return SignalSubtype::SigInt;
            case 1u: return SignalSubtype::SigTerm;
            case 2u: return SignalSubtype::CtrlC;
            case 3u: return SignalSubtype::CtrlBreak;
            case 4u: return SignalSubtype::CtrlClose;
            case 5u: return SignalSubtype::CtrlLogoff;
            case 6u: return SignalSubtype::CtrlShutdown;
            default: return SignalSubtype::None;
        }
    }

    static constexpr uint64_t packSlotValue(
        int64_t qpc_ticks,
        SignalSubtype subtype,
        StopEligibility elig = StopEligibility::CutoffEvaluated) noexcept
    {
        const uint64_t safe_elig = (static_cast<uint8_t>(elig) <= static_cast<uint8_t>(StopEligibility::PostStopConfirmed))
                                       ? static_cast<uint64_t>(elig)
                                       : static_cast<uint64_t>(StopEligibility::CutoffEvaluated);
        const uint64_t safe_qpc = (qpc_ticks < 0)
                                      ? 0ULL
                                      : (static_cast<uint64_t>(qpc_ticks) > kMaxPackedQpc
                                             ? kMaxPackedQpc
                                             : static_cast<uint64_t>(qpc_ticks));
        return (safe_elig << 62) | (safe_qpc << 4) | static_cast<uint64_t>(subtypeToOrdinal(subtype));
    }

    static constexpr StopEligibility unpackEligibility(uint64_t packed) noexcept {
        return static_cast<StopEligibility>((packed >> 62) & 0x3ULL);
    }

    static constexpr int64_t unpackQpc(uint64_t packed) noexcept {
        return static_cast<int64_t>((packed >> 4) & kPackedQpcMask);
    }

    static constexpr SignalSubtype unpackSubtype(uint64_t packed) noexcept {
        return ordinalToSubtype(static_cast<uint8_t>(packed & 0xFULL));
    }

    // Default-constructed standalone trackers start armed; process-lifetime static bridge
    // explicitly constructs with accepting=false so default-OFF runs remain disarmed.
    constexpr explicit ShutdownTracker(bool accepting = true) noexcept
        : accepting_events_(accepting) {}

    ~ShutdownTracker() = default;

    // Reset tracker state for a fresh session. Drains any active callbacks first.
    void reset(bool accepting = true) noexcept {
        disarmAndDrain();
        pre_ready_reason_.store(static_cast<int>(ShutdownReason::None), std::memory_order_relaxed);
        cutoff_committed_.store(false, std::memory_order_relaxed);
        cutoff_qpc_.store(0, std::memory_order_relaxed);
        first_stop_transition_qpc_.store(-1, std::memory_order_relaxed);
        for (size_t i = 0; i < kReasonCount; ++i) {
            packed_slot_[i].store(kEmptyPacked, std::memory_order_relaxed);
        }
        accepting_events_.store(accepting, std::memory_order_seq_cst);
    }

    void arm() noexcept {
        accepting_events_.store(true, std::memory_order_seq_cst);
    }

    // Seal against new callbacks and wait for all currently executing callbacks to finish.
    void disarmAndDrain() noexcept {
        accepting_events_.store(false, std::memory_order_seq_cst);
        while (in_flight_callbacks_.load(std::memory_order_seq_cst) > 0) {
            std::this_thread::yield();
        }
    }

    bool isAcceptingEvents() const noexcept {
        return accepting_events_.load(std::memory_order_acquire);
    }

    int inFlightCallbacks() const noexcept {
        return in_flight_callbacks_.load(std::memory_order_acquire);
    }

    // Async-signal / Win32 console-callback safe recording entry point (default CutoffEvaluated).
    // Zero locks, zero heap allocations, zero I/O.
    // Returns true iff the event was accepted before the evidence cutoff.
    bool recordStopFromCallback(ShutdownReason reason,
                                int64_t qpc_ticks = queryQpcTicks(),
                                SignalSubtype subtype = SignalSubtype::None) noexcept {
        return recordStopFromCallbackWithHook(reason, qpc_ticks, subtype, nullptr, nullptr);
    }

    // Lock-free recording entry point with explicit StopEligibility rank.
    // Used by g_run-synchronized production seams (notifyCaptureFault, notifyAiThreadCompletion,
    // HotkeyF9, TrayExit) so events observed while g_run == true cannot lose to DurationElapsed.
    bool recordStopWithEligibility(ShutdownReason reason,
                                   int64_t qpc_ticks,
                                   SignalSubtype subtype,
                                   StopEligibility elig) noexcept {
        if (!accepting_events_.load(std::memory_order_acquire)) {
            return false;
        }
        in_flight_callbacks_.fetch_add(1, std::memory_order_seq_cst);
        bool accepted = false;
        if (accepting_events_.load(std::memory_order_seq_cst)) {
            recordSlotLockFree(reason, qpc_ticks, subtype, elig);
            accepted = true;
        }
        in_flight_callbacks_.fetch_sub(1, std::memory_order_release);
        return accepted;
    }

    // Same lock-free callback entry point with an optional post-entry test hook
    // (invoked only while armed and in-flight) for deterministic drain verification.
    bool recordStopFromCallbackWithHook(ShutdownReason reason,
                                        int64_t qpc_ticks,
                                        SignalSubtype subtype,
                                        void (*on_armed_entry)(void*),
                                        void* hook_ctx) noexcept {
        if (!accepting_events_.load(std::memory_order_acquire)) {
            return false;
        }
        in_flight_callbacks_.fetch_add(1, std::memory_order_seq_cst);
        bool accepted = false;
        if (accepting_events_.load(std::memory_order_seq_cst)) {
            if (on_armed_entry) on_armed_entry(hook_ctx);
            recordSlotLockFree(reason, qpc_ticks, subtype, StopEligibility::CutoffEvaluated);
            accepted = true;
        }
        in_flight_callbacks_.fetch_sub(1, std::memory_order_release);
        return accepted;
    }

    // Fast path for process-level signal/console handlers: avoids even querying QPC or doing
    // atomic RMW when disarmed (preserving zero clock probes in default-OFF runs).
    bool recordSignalFromHandler(SignalSubtype subtype) noexcept {
        if (!accepting_events_.load(std::memory_order_acquire)) {
            return false;
        }
        in_flight_callbacks_.fetch_add(1, std::memory_order_seq_cst);
        bool accepted = false;
        if (accepting_events_.load(std::memory_order_seq_cst)) {
            recordSlotLockFree(ShutdownReason::SignalInterrupt, queryQpcTicks(), subtype,
                               StopEligibility::CutoffEvaluated);
            accepted = true;
        }
        in_flight_callbacks_.fetch_sub(1, std::memory_order_release);
        return accepted;
    }

    // Production async-signal / Win32 console-handler stop path with optional test-only
    // pre-CAS schedule hook (always nullptr in production).
    // Lock-free, zero heap, zero I/O, zero spinning, zero clock probes when disarmed.
    // Reads g_run (seq_cst) STRICTLY BEFORE querying QPC:
    //   - was_running == true  -> PreStopConfirmed: deterministically beats DurationElapsed
    //     even if paused before its own g_run.CAS while main wins g_run.CAS (closes B4A_3).
    //   - was_running == false -> PostStopConfirmed: strictly post-CAS (sig_qpc > pre_cas_qpc),
    //     logged in observed_stop_signals[] without displacing DurationElapsed (preserves B4A_4).
    // If THIS handler performs the first g_run (true -> false) transition, commits its real
    // QPC tick as first_stop_transition_qpc_ so main's later failed CAS preserves it (B4B).
    bool recordSignalAndStopWithHook(std::atomic<bool>& g_run,
                                     SignalSubtype subtype,
                                     void (*before_cas_hook)(void*),
                                     void* hook_ctx) noexcept {
        if (!accepting_events_.load(std::memory_order_acquire)) {
            g_run.store(false, std::memory_order_release);
            return false;
        }
        in_flight_callbacks_.fetch_add(1, std::memory_order_seq_cst);
        bool accepted = false;
        if (accepting_events_.load(std::memory_order_seq_cst)) {
            const bool was_running = g_run.load(std::memory_order_seq_cst);
            const int64_t sig_qpc  = queryQpcTicks();
            const StopEligibility elig = was_running
                                             ? StopEligibility::PreStopConfirmed
                                             : StopEligibility::PostStopConfirmed;
            recordSlotLockFree(ShutdownReason::SignalInterrupt, sig_qpc, subtype, elig);
            if (before_cas_hook) before_cas_hook(hook_ctx);
            bool expected = true;
            if (g_run.compare_exchange_strong(expected, false, std::memory_order_seq_cst)) {
                (void)commitFirstStopTransition(sig_qpc);
            }
            accepted = true;
        } else {
            g_run.store(false, std::memory_order_release);
        }
        in_flight_callbacks_.fetch_sub(1, std::memory_order_release);
        return accepted;
    }

    // Production async-signal / Win32 console-handler stop path.
    bool recordSignalAndStop(std::atomic<bool>& g_run, SignalSubtype subtype) noexcept {
        return recordSignalAndStopWithHook(g_run, subtype, nullptr, nullptr);
    }

    // Atomically transition g_run (true -> false) from an active producer (e.g., HotkeyF9)
    // and claim first_stop_transition_qpc_ if this producer won the true -> false transition.
    bool transitionGRunFalseFromProducer(std::atomic<bool>& g_run, int64_t transition_qpc) noexcept {
        bool expected = true;
        if (g_run.compare_exchange_strong(expected, false, std::memory_order_seq_cst)) {
            (void)commitFirstStopTransition(transition_qpc);
            return true;
        }
        return false;
    }

    // Atomically record the FIRST actual g_run (true -> false) transition timestamp.
    // First-writer-wins: returns the authoritative first transition QPC tick.
    int64_t commitFirstStopTransition(int64_t qpc_ticks) noexcept {
        const int64_t safe_qpc = qpc_ticks < 0 ? 0 : qpc_ticks;
        int64_t expected = -1;
        if (first_stop_transition_qpc_.compare_exchange_strong(
                expected, safe_qpc, std::memory_order_seq_cst, std::memory_order_acquire)) {
            return safe_qpc;
        }
        return expected;
    }

    int64_t firstStopTransitionQpc() const noexcept {
        return first_stop_transition_qpc_.load(std::memory_order_acquire);
    }

    // Earliest real QPC tick among stop reasons that could have lowered g_run
    // asynchronously/in-loop (SignalInterrupt, HotkeyF9, excluding PostStopConfirmed),
    // or -1 if none observed.
    int64_t earliestGRunLoweringStopQpc() const noexcept {
        int64_t best = -1;
        const ShutdownReason candidates[2] = {
            ShutdownReason::SignalInterrupt,
            ShutdownReason::HotkeyF9
        };
        for (ShutdownReason r : candidates) {
            const uint64_t packed = packed_slot_[static_cast<size_t>(r)].load(std::memory_order_acquire);
            if (packed != kEmptyPacked && unpackEligibility(packed) != StopEligibility::PostStopConfirmed) {
                const int64_t q = unpackQpc(packed);
                if (best < 0 || q < best) best = q;
            }
        }
        return best;
    }

    // Latest real QPC tick among all non-timer stop reasons (excluding DurationElapsed), or -1.
    int64_t latestNonTimerQpc() const noexcept {
        int64_t latest = -1;
        for (int i = 1; i < static_cast<int>(ShutdownReason::DurationElapsed); ++i) {
            const uint64_t packed = packed_slot_[size_t(i)].load(std::memory_order_acquire);
            if (packed != kEmptyPacked) {
                const int64_t q = unpackQpc(packed);
                if (latest < 0 || q > latest) latest = q;
            }
        }
        return latest;
    }

    // Ordinary thread-safe stop recorder (default CutoffEvaluated).
    void recordStop(ShutdownReason reason,
                    int64_t qpc_ticks = queryQpcTicks(),
                    SignalSubtype subtype = SignalSubtype::None) noexcept {
        (void)recordStopFromCallback(reason, qpc_ticks, subtype);
    }

    // Record a pre-ready startup abort (InitFailed or InterruptedBeforeReady).
    // Promotes primary to the pre-ready reason (InitFailed strictly dominates InterruptedBeforeReady)
    // while preserving any earlier/concurrent signal_interrupt + signal_subtype in observed_stop_signals[].
    void recordPreReadyFailure(ShutdownReason reason, int64_t qpc_ticks = queryQpcTicks()) noexcept {
        if (reason != ShutdownReason::InitFailed && reason != ShutdownReason::InterruptedBeforeReady) {
            recordStop(reason, qpc_ticks);
            return;
        }
        recordSlotLockFree(reason, qpc_ticks, SignalSubtype::None, StopEligibility::PreStopConfirmed);
        const int desired = static_cast<int>(reason);
        int cur = pre_ready_reason_.load(std::memory_order_acquire);
        for (;;) {
            // InitFailed (1) always dominates InterruptedBeforeReady (2) and None (0).
            if (cur == static_cast<int>(ShutdownReason::InitFailed)) break;
            if (cur == desired) break;
            if (pre_ready_reason_.compare_exchange_weak(cur, desired, std::memory_order_seq_cst)) break;
        }
    }

    // Record DurationElapsed at observed native timer expiry.
    // Returns true iff no non-timer event is currently eligible at or before qpc_ticks.
    bool tryLatchDurationElapsed(int64_t qpc_ticks = queryQpcTicks()) noexcept {
        recordSlotLockFree(ShutdownReason::DurationElapsed, qpc_ticks, SignalSubtype::None,
                           StopEligibility::CutoffEvaluated);
        return !hasNonTimerAtOrBefore(qpc_ticks);
    }

    // Commit the single indivisible teardown cutoff boundary (g_run_false_qpc).
    // Adjudication strictly evaluates every non-timer event against StopEligibility and cutoff_qpc:
    //   PreStopConfirmed OR (CutoffEvaluated && qpc_ticks <= cutoff_qpc) -> outranks DurationElapsed
    //   PostStopConfirmed OR (CutoffEvaluated && qpc_ticks > cutoff_qpc) -> late observation only
    void commitCutoff(int64_t g_run_false_qpc) noexcept {
        const int64_t safe_cutoff = g_run_false_qpc < 0 ? 0 : g_run_false_qpc;
        cutoff_qpc_.store(safe_cutoff, std::memory_order_release);
        cutoff_committed_.store(true, std::memory_order_seq_cst);
    }

    // Alias preserved for clarity at teardown call sites.
    void enterTeardown(int64_t g_run_false_qpc) noexcept {
        commitCutoff(g_run_false_qpc);
    }

    bool hasAnyStop() const noexcept {
        for (size_t i = 1; i < kReasonCount; ++i) {
            if (packed_slot_[i].load(std::memory_order_acquire) != kEmptyPacked) return true;
        }
        return false;
    }

    bool hasDurationElapsed() const noexcept {
        return packed_slot_[static_cast<size_t>(ShutdownReason::DurationElapsed)]
                   .load(std::memory_order_acquire) != kEmptyPacked;
    }

    bool hasNonTimerAtOrBefore(int64_t cutoff_qpc) const noexcept {
        for (int i = 1; i < static_cast<int>(ShutdownReason::DurationElapsed); ++i) {
            const uint64_t packed = packed_slot_[size_t(i)].load(std::memory_order_acquire);
            if (packed == kEmptyPacked) continue;
            const StopEligibility elig = unpackEligibility(packed);
            if (elig == StopEligibility::PreStopConfirmed ||
                (elig == StopEligibility::CutoffEvaluated && unpackQpc(packed) <= cutoff_qpc)) {
                return true;
            }
        }
        return false;
    }

    // Seal accepting_events_, drain all in-flight callbacks, and construct ONE coherent,
    // immutable FinalShutdownSnapshot at the documented evidence cutoff.
    FinalShutdownSnapshot sealAndSnapshot(int64_t evidence_cutoff_qpc = queryQpcTicks()) noexcept {
        disarmAndDrain();
        return buildSnapshotFromQuiescentState(evidence_cutoff_qpc);
    }

    // Non-sealing point-in-time snapshot (for unit tests / diagnostics only).
    FinalShutdownSnapshot snapshot() const {
        return buildSnapshotFromQuiescentState(0);
    }

    ShutdownReason primaryReason() const {
        return snapshot().primary_reason;
    }

    SignalSubtype signalSubtype() const {
        return snapshot().signal_subtype;
    }

    std::vector<ObservedStopSignal> observedSignalsSorted() const {
        return snapshot().observed_stop_signals;
    }

private:
    struct InternalObservedEvent {
        ShutdownReason  reason      = ShutdownReason::None;
        int64_t         qpc_ticks   = 0;
        StopEligibility eligibility = StopEligibility::CutoffEvaluated;
    };

    void recordSlotLockFree(ShutdownReason reason,
                            int64_t qpc_ticks,
                            SignalSubtype subtype,
                            StopEligibility elig = StopEligibility::CutoffEvaluated) noexcept {
        const int idx = static_cast<int>(reason);
        if (idx <= 0 || idx >= static_cast<int>(ShutdownReason::Count)) return;
        const uint64_t candidate = packSlotValue(
            qpc_ticks,
            (reason == ShutdownReason::SignalInterrupt) ? subtype : SignalSubtype::None,
            elig);
        uint64_t cur = packed_slot_[size_t(idx)].load(std::memory_order_acquire);
        while (candidate < cur) {
            if (packed_slot_[size_t(idx)].compare_exchange_weak(
                    cur, candidate, std::memory_order_acq_rel, std::memory_order_acquire)) {
                break;
            }
        }
    }

    static ShutdownReason pickEarliest(const std::vector<InternalObservedEvent>& obs,
                                       bool filter_cutoff,
                                       int64_t cutoff_qpc) noexcept {
        auto scan = [&](bool include_post_stop) noexcept -> ShutdownReason {
            ShutdownReason best = ShutdownReason::None;
            int64_t best_qpc = 0;
            for (const auto& ev : obs) {
                if (ev.reason == ShutdownReason::None || ev.reason == ShutdownReason::DurationElapsed) continue;
                if (filter_cutoff) {
                    const bool eligible =
                        (ev.eligibility == StopEligibility::PreStopConfirmed) ||
                        (ev.eligibility == StopEligibility::CutoffEvaluated && ev.qpc_ticks <= cutoff_qpc);
                    if (!eligible) continue;
                } else if (!include_post_stop && ev.eligibility == StopEligibility::PostStopConfirmed) {
                    continue;
                }
                if (best == ShutdownReason::None ||
                    ev.qpc_ticks < best_qpc ||
                    (ev.qpc_ticks == best_qpc && static_cast<int>(ev.reason) < static_cast<int>(best))) {
                    best     = ev.reason;
                    best_qpc = ev.qpc_ticks;
                }
            }
            return best;
        };

        if (filter_cutoff) {
            return scan(false);
        }
        const ShutdownReason pre_or_cutoff = scan(false);
        return (pre_or_cutoff != ShutdownReason::None) ? pre_or_cutoff : scan(true);
    }

    FinalShutdownSnapshot buildSnapshotFromQuiescentState(int64_t evidence_cutoff_qpc) const {
        FinalShutdownSnapshot snap;
        snap.valid               = true;
        snap.evidence_cutoff_qpc = evidence_cutoff_qpc < 0 ? 0 : evidence_cutoff_qpc;
        snap.has_cutoff          = cutoff_committed_.load(std::memory_order_acquire);
        snap.cutoff_qpc          = snap.has_cutoff ? cutoff_qpc_.load(std::memory_order_acquire) : 0;

        bool                               saw_duration = false;
        SignalSubtype                      sig_subtype  = SignalSubtype::None;
        std::vector<InternalObservedEvent> internal_obs;
        internal_obs.reserve(kReasonCount);
        for (int i = 1; i < static_cast<int>(ShutdownReason::Count); ++i) {
            const uint64_t packed = packed_slot_[size_t(i)].load(std::memory_order_acquire);
            if (packed == kEmptyPacked) continue;
            InternalObservedEvent ev;
            ev.reason      = static_cast<ShutdownReason>(i);
            ev.qpc_ticks   = unpackQpc(packed);
            ev.eligibility = unpackEligibility(packed);
            internal_obs.push_back(ev);
            if (ev.reason == ShutdownReason::SignalInterrupt) {
                sig_subtype = unpackSubtype(packed);
            }
            if (ev.reason == ShutdownReason::DurationElapsed) {
                saw_duration = true;
            }
        }
        std::sort(internal_obs.begin(), internal_obs.end(),
                  [](const InternalObservedEvent& a, const InternalObservedEvent& b) {
                      if (a.qpc_ticks != b.qpc_ticks) return a.qpc_ticks < b.qpc_ticks;
                      return static_cast<int>(a.reason) < static_cast<int>(b.reason);
                  });

        snap.observed_stop_signals.reserve(internal_obs.size());
        for (const auto& ev : internal_obs) {
            snap.observed_stop_signals.push_back(ObservedStopSignal{ev.reason, ev.qpc_ticks});
        }

        const auto pre_ready = static_cast<ShutdownReason>(pre_ready_reason_.load(std::memory_order_acquire));
        if (pre_ready == ShutdownReason::InitFailed || pre_ready == ShutdownReason::InterruptedBeforeReady) {
            snap.primary_reason = pre_ready;
        } else if (saw_duration) {
            // Deterministic boundary adjudication:
            //  - If cutoff_qpc was committed, ONLY non-timer events that are PreStopConfirmed
            //    or (CutoffEvaluated && qpc_ticks <= cutoff_qpc) outrank DurationElapsed.
            //    PostStopConfirmed events (and CutoffEvaluated events with qpc_ticks > cutoff_qpc)
            //    remain logged in observed_stop_signals[] without replacing DurationElapsed.
            //  - If no cutoff was committed, any pre/cutoff non-timer event outranks DurationElapsed.
            const ShutdownReason rival = pickEarliest(internal_obs, snap.has_cutoff, snap.cutoff_qpc);
            snap.primary_reason = (rival != ShutdownReason::None) ? rival : ShutdownReason::DurationElapsed;
        } else {
            snap.primary_reason = pickEarliest(internal_obs, false, 0);
        }

        // Extracted from the exact same 64-bit packed word as SignalInterrupt's qpc_ticks,
        // guaranteeing coherent (elig, reason, qpc_ticks, signal_subtype) identity.
        snap.signal_subtype = sig_subtype;
        return snap;
    }

    std::atomic<bool>    accepting_events_{true};
    std::atomic<int>     in_flight_callbacks_{0};
    std::atomic<int>     pre_ready_reason_{0};
    std::atomic<bool>    cutoff_committed_{false};
    std::atomic<int64_t> cutoff_qpc_{0};
    std::atomic<int64_t> first_stop_transition_qpc_{-1};
    std::atomic<uint64_t> packed_slot_[kReasonCount]{
        kEmptyPacked, kEmptyPacked, kEmptyPacked, kEmptyPacked,
        kEmptyPacked, kEmptyPacked, kEmptyPacked, kEmptyPacked,
        kEmptyPacked, kEmptyPacked, kEmptyPacked
    };
};

static_assert(std::is_trivially_destructible<ShutdownTracker>::value,
              "ShutdownTracker must be trivially destructible for process-lifetime signal safety");

// ============================================================================
//  Process-lifetime static signal/console callback bridge.
//
//  Constant-initialized, trivially destructible static storage (zero heap, zero
//  dynamic init guard, zero static-destruction UAF). Async Win32 consoleHandler()
//  and onSignal() touch ONLY this static bridge — never a stack pointer.
// ============================================================================
class ProcessSignalBridge {
public:
    constexpr ProcessSignalBridge() noexcept : tracker_(false) {}
    ~ProcessSignalBridge() = default;

    ShutdownTracker& tracker() noexcept { return tracker_; }
    const ShutdownTracker& tracker() const noexcept { return tracker_; }

    // Arm for a fresh witness-enabled session.
    void beginSession() noexcept {
        tracker_.reset(true);
    }

    // Disarm and drain any in-flight signal/console handlers.
    void endSession() noexcept {
        tracker_.disarmAndDrain();
    }

    // Called from signal probes / handlers when only recording signal observation.
    bool recordSignal(SignalSubtype subtype) noexcept {
        return tracker_.recordSignalFromHandler(subtype);
    }

    // Called from onSignal() / Win32 consoleHandler(). Lock-free, zero heap, zero I/O.
    // Atomically records SignalInterrupt and transitions g_run (true -> false),
    // preserving the first actual transition QPC tick.
    bool recordSignalAndStop(std::atomic<bool>& g_run, SignalSubtype subtype) noexcept {
        return tracker_.recordSignalAndStop(g_run, subtype);
    }

private:
    ShutdownTracker tracker_;
};

static_assert(std::is_trivially_destructible<ProcessSignalBridge>::value,
              "ProcessSignalBridge must be trivially destructible");

inline ProcessSignalBridge g_process_signal_bridge{};

inline ProcessSignalBridge& processSignalBridge() noexcept {
    return g_process_signal_bridge;
}

// RAII session guard for ProcessSignalBridge (default-OFF leaves bridge disarmed).
class ScopedProcessSignalBridge {
public:
    explicit ScopedProcessSignalBridge(bool active) noexcept : active_(active) {
        if (active_) processSignalBridge().beginSession();
    }
    ~ScopedProcessSignalBridge() {
        if (active_) processSignalBridge().endSession();
    }
    ScopedProcessSignalBridge(const ScopedProcessSignalBridge&)            = delete;
    ScopedProcessSignalBridge& operator=(const ScopedProcessSignalBridge&) = delete;

private:
    bool active_ = false;
};

// ============================================================================
//  Teardown commitment seam helper (shared by main.cpp and deterministic tests).
//  Synchronizes all non-callback stop sources (source_lost, frame_format_changed,
//  win32 tray_exit, pre-teardown independent ai_done, preview_quit via CAS on g_run)
//  at ONE indivisible cutoff_qpc without touching a single line inside aiBody().
// ============================================================================
struct TeardownBoundaryInputs {
    int64_t cutoff_qpc                       = 0;
    bool    main_lowered_run                 = true;
    bool    preview_enabled                  = false;
    bool    source_lost                      = false;
    bool    frame_format_changed             = false;
    bool    win32_tray_exited                = false;
    bool    ai_done                          = false;
    bool    ai_done_observed_before_teardown = false;
};

inline void commitTeardownBoundary(ShutdownTracker& tracker, const TeardownBoundaryInputs& in) noexcept {
    const int64_t cutoff = in.cutoff_qpc < 0 ? 0 : in.cutoff_qpc;
    if (in.source_lost) {
        tracker.recordStop(ShutdownReason::SourceLost, cutoff);
    }
    if (in.frame_format_changed) {
        tracker.recordStop(ShutdownReason::FrameFormatChanged, cutoff);
    }
    if (in.win32_tray_exited) {
        tracker.recordStopWithEligibility(
            ShutdownReason::TrayExit, cutoff, SignalSubtype::None, StopEligibility::PreStopConfirmed);
    }
    // Only attribute ai_done at cutoff when observed BEFORE teardown initiation.
    // A post-CAS ai_done produced by ordinary teardown (ai_done=true with
    // ai_done_observed_before_teardown=false while another stop/DurationElapsed is active)
    // MUST NOT replace DurationElapsed.
    if (in.ai_done_observed_before_teardown && !in.source_lost && !in.frame_format_changed) {
        tracker.recordStop(ShutdownReason::AiDone, cutoff);
    }
    // Note on --preview with frozen aiBody() (0 bytes diff inside aiBody()):
    // aiBody() clears g_run on 'q' without emitting an independent timestamp.
    // When !main_lowered_run && preview_enabled and no other non-timer stop was
    // observed at <= cutoff, PreviewQuit is attributed at cutoff; any pre-cutoff
    // signal/F9 at <= cutoff retains precedence without fabricating PreviewQuit.
    if (!in.main_lowered_run && in.preview_enabled && !tracker.hasNonTimerAtOrBefore(cutoff)) {
        tracker.recordStop(ShutdownReason::PreviewQuit, cutoff);
    }
    if (!tracker.hasAnyStop()) {
        tracker.recordStop(ShutdownReason::AiDone, cutoff);
    }
    tracker.commitCutoff(cutoff);
}

// ============================================================================
//  Exclusive temp/probe file creation with strict ownership tracking.
//  Never truncates, overwrites, or deletes any pre-existing file.
// ============================================================================
using TempCandidateGenerator = std::filesystem::path (*)(
    const std::filesystem::path& target, const char* tag, uint32_t attempt, void* ctx);

inline uint64_t mixNonce64(uint64_t x) noexcept {
    x += 0x9e3779b97f4a7c15ULL;
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}

inline std::filesystem::path defaultTempCandidateGenerator(
    const std::filesystem::path& target, const char* tag, uint32_t attempt, void* /*ctx*/) {
    static std::atomic<uint64_t> g_temp_seq{0};
#ifdef _WIN32
    const uint64_t pid = static_cast<uint64_t>(GetCurrentProcessId());
#else
    const uint64_t pid = static_cast<uint64_t>(getpid());
#endif
    const uint64_t seq = g_temp_seq.fetch_add(1, std::memory_order_relaxed) + 1ULL;
    int64_t qpc = 0;
    (void)tryQueryQpcTicks(qpc);
    const uint64_t nonce = mixNonce64(static_cast<uint64_t>(qpc) ^ (pid << 32) ^ (seq * 0x9e3779b185ebca87ULL) ^
                                      (static_cast<uint64_t>(attempt) << 48));
    char suffix[96];
    std::snprintf(suffix, sizeof suffix, "%s.%llu.%llu.%016llx",
                  tag ? tag : ".tmp",
                  static_cast<unsigned long long>(pid),
                  static_cast<unsigned long long>(seq),
                  static_cast<unsigned long long>(nonce));
    std::filesystem::path p = target;
    p += suffix;
    return p;
}

struct OwnedExclusiveFile {
    std::filesystem::path path;
    bool                  owned = false;
#ifdef _WIN32
    HANDLE                handle = INVALID_HANDLE_VALUE;
#else
    int                   fd = -1;
#endif

    void closeHandleOnly() noexcept {
#ifdef _WIN32
        if (handle != INVALID_HANDLE_VALUE) {
            CloseHandle(handle);
            handle = INVALID_HANDLE_VALUE;
        }
#else
        if (fd >= 0) {
            ::close(fd);
            fd = -1;
        }
#endif
    }

    // Delete ONLY if exclusively created and still owned by this invocation.
    void removeIfOwned() noexcept {
        closeHandleOnly();
        if (owned && !path.empty()) {
            std::error_code rm_ec;
            std::filesystem::remove(path, rm_ec);
            owned = false;
        }
    }

    ~OwnedExclusiveFile() {
        removeIfOwned();
    }
};

inline bool createExclusiveSiblingWithRetries(const std::filesystem::path& target,
                                              const char* tag,
                                              uint32_t max_attempts,
                                              TempCandidateGenerator gen,
                                              void* gen_ctx,
                                              OwnedExclusiveFile& out,
                                              std::string& error_out) {
    out.removeIfOwned();
    out.path.clear();
    out.owned = false;
    TempCandidateGenerator fn = gen ? gen : &defaultTempCandidateGenerator;
    const uint32_t limit = (max_attempts == 0u) ? 1u : max_attempts;

    for (uint32_t attempt = 0; attempt < limit; ++attempt) {
        const std::filesystem::path candidate = fn(target, tag, attempt, gen_ctx);
        if (candidate.empty()) {
            error_out = "invalid empty temporary witness path candidate";
            return false;
        }
#ifdef _WIN32
        HANDLE h = CreateFileW(candidate.c_str(),
                               GENERIC_WRITE,
                               0,                      // no sharing while writing
                               nullptr,
                               CREATE_NEW,             // exclusive creation: NEVER truncate existing file
                               FILE_ATTRIBUTE_NORMAL,
                               nullptr);
        if (h != INVALID_HANDLE_VALUE) {
            out.path   = candidate;
            out.handle = h;
            out.owned  = true;
            return true;
        }
        const DWORD err = GetLastError();
        if (err == ERROR_FILE_EXISTS) {
            continue;
        }
        error_out = "failed exclusive creation of " + candidate.u8string() +
                    " (Win32 error " + std::to_string(static_cast<unsigned long>(err)) + ")";
        return false;
#else
        const int fd = ::open(candidate.c_str(), O_WRONLY | O_CREAT | O_EXCL, 0600);
        if (fd >= 0) {
            out.path  = candidate;
            out.fd    = fd;
            out.owned = true;
            return true;
        }
        if (errno == EEXIST) {
            continue;
        }
        error_out = "failed exclusive creation of " + candidate.u8string() +
                    " (errno " + std::to_string(errno) + ")";
        return false;
#endif
    }

    error_out = "exhausted " + std::to_string(limit) + " exclusive creation attempts for " +
                target.u8string() + (tag ? tag : "");
    return false;
}

inline bool writeAllFlushAndCloseOwned(OwnedExclusiveFile& file,
                                       const char* data,
                                       size_t len,
                                       std::string& error_out) {
#ifdef _WIN32
    if (!file.owned || file.handle == INVALID_HANDLE_VALUE) {
        error_out = "internal error: owned temporary handle is not open";
        return false;
    }
    size_t offset = 0;
    while (offset < len) {
        const size_t rem = len - offset;
        const DWORD chunk = (rem > 0x7fffffffULL) ? 0x7fffffffUL : static_cast<DWORD>(rem);
        DWORD written = 0;
        if (!WriteFile(file.handle, data + offset, chunk, &written, nullptr) || written == 0) {
            const DWORD err = GetLastError();
            error_out = "failed writing temporary timing witness file (Win32 error " +
                        std::to_string(static_cast<unsigned long>(err)) + "): " + file.path.u8string();
            file.removeIfOwned();
            return false;
        }
        offset += static_cast<size_t>(written);
    }
    if (!FlushFileBuffers(file.handle)) {
        const DWORD err = GetLastError();
        error_out = "failed flushing temporary timing witness file (Win32 error " +
                    std::to_string(static_cast<unsigned long>(err)) + "): " + file.path.u8string();
        file.removeIfOwned();
        return false;
    }
    HANDLE h = file.handle;
    file.handle = INVALID_HANDLE_VALUE;
    if (!CloseHandle(h)) {
        const DWORD err = GetLastError();
        error_out = "failed closing temporary timing witness file (Win32 error " +
                    std::to_string(static_cast<unsigned long>(err)) + "): " + file.path.u8string();
        file.removeIfOwned();
        return false;
    }
    return true;
#else
    if (!file.owned || file.fd < 0) {
        error_out = "internal error: owned temporary descriptor is not open";
        return false;
    }
    size_t offset = 0;
    while (offset < len) {
        const ssize_t n = ::write(file.fd, data + offset, len - offset);
        if (n < 0) {
            if (errno == EINTR) continue;
            error_out = "failed writing temporary timing witness file (errno " +
                        std::to_string(errno) + "): " + file.path.u8string();
            file.removeIfOwned();
            return false;
        }
        if (n == 0) {
            error_out = "short write to temporary timing witness file: " + file.path.u8string();
            file.removeIfOwned();
            return false;
        }
        offset += static_cast<size_t>(n);
    }
    if (::fsync(file.fd) != 0) {
        error_out = "failed fsync on temporary timing witness file (errno " +
                    std::to_string(errno) + "): " + file.path.u8string();
        file.removeIfOwned();
        return false;
    }
    const int fd = file.fd;
    file.fd = -1;
    if (::close(fd) != 0) {
        error_out = "failed closing temporary timing witness file (errno " +
                    std::to_string(errno) + "): " + file.path.u8string();
        file.removeIfOwned();
        return false;
    }
    return true;
#endif
}

// Lock-free captureThread boundary recorder.
// Written exclusively by captureThread using memory_order_relaxed; read by main thread only after th_cap.join().
struct AtomicCaptureRecord {
    std::atomic<bool>     recorded{false};
    std::atomic<uint64_t> frame_id{0};
    std::atomic<int64_t>  qpc_ticks{0};

    void storeRelaxed(uint64_t fid, int64_t qpc) noexcept {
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
    static constexpr uint32_t kDefaultMaxExclusiveAttempts = 64u;

    // Default constructor intentionally performs ZERO Win32 QPF/QPC/steady_clock probes
    // so --timing-witness OFF has zero startup clock-probe side effects.
    TimingWitness() noexcept : shutdown_ptr_(&owned_shutdown_) {}

    // Bind to an external process-lifetime ShutdownTracker (e.g. ProcessSignalBridge::instance().tracker()).
    void bindShutdownTracker(ShutdownTracker* tracker) noexcept {
        shutdown_ptr_ = tracker ? tracker : &owned_shutdown_;
    }

    // Optional hooks for deterministic collision & clock fail-closed unit testing.
    void setTempCandidateGenerator(TempCandidateGenerator gen, void* ctx = nullptr,
                                   uint32_t max_attempts = kDefaultMaxExclusiveAttempts) noexcept {
        temp_gen_     = gen;
        temp_gen_ctx_ = ctx;
        max_attempts_ = (max_attempts == 0u) ? 1u : max_attempts;
    }

    // Validate output path and clock before camera/Python/OS startup.
    // Refuses pre-existing final destination; probes writability with exclusive creation only.
    bool prepare(const std::string& utf8_path, std::string& error_out,
                 ClockProbes probes = ClockProbes{}) {
        enabled_ = false;
        snapshot_ = FinalShutdownSnapshot{};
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

        // Probe clock fail-closed ONLY when witness is enabled.
        int64_t freq = 0;
        if (!probes.query_freq || !probes.query_freq(freq) || freq <= 0) {
            error_out = "--timing-witness failed to query a valid positive QPC frequency";
            return false;
        }
        int64_t tick_check = 0;
        if (!probes.query_ticks || !probes.query_ticks(tick_check) || tick_check < 0) {
            error_out = "--timing-witness failed to query a valid QPC counter";
            return false;
        }
        const bool exact_10mhz = probes.probe_exact_10mhz ? probes.probe_exact_10mhz(freq) : false;
#ifdef _WIN32
        if (!exact_10mhz) {
            error_out = "--timing-witness requires an exact 10 MHz Win32 QPC steady_clock mapping on Windows";
            return false;
        }
#endif

        // Probe directory writability with exclusive creation ONLY; never truncate/delete pre-existing files.
        OwnedExclusiveFile probe;
        if (!createExclusiveSiblingWithRetries(target, ".probe", max_attempts_, temp_gen_, temp_gen_ctx_, probe, error_out)) {
            return false;
        }
#ifdef _WIN32
        HANDLE h = probe.handle;
        probe.handle = INVALID_HANDLE_VALUE;
        if (!CloseHandle(h)) {
            const DWORD err = GetLastError();
            probe.removeIfOwned();
            error_out = "--timing-witness probe close failed (Win32 error " +
                        std::to_string(static_cast<unsigned long>(err)) + ")";
            return false;
        }
#else
        const int fd = probe.fd;
        probe.fd = -1;
        if (::close(fd) != 0) {
            probe.removeIfOwned();
            error_out = "--timing-witness probe close failed";
            return false;
        }
#endif
        probe.removeIfOwned();

        target_path_        = target;
        qpc_freq_hz_        = freq;
        steady_exact_10mhz_ = exact_10mhz;
        enabled_            = true;
        return true;
    }

    bool enabled() const noexcept { return enabled_; }
    int64_t qpcFrequencyHz() const noexcept { return qpc_freq_hz_; }
    bool steadyIsExact10MhzQpc() const noexcept { return steady_exact_10mhz_; }
    ShutdownTracker& shutdown() noexcept { return *shutdown_ptr_; }
    const ShutdownTracker& shutdown() const noexcept { return *shutdown_ptr_; }

    void setConfig(const WitnessConfigSnapshot& cfg) { cfg_ = cfg; }
    void setCamera(const WitnessCameraSnapshot& cam) {
        cam_ = cam;
        cam_.requested_backend  = toLowerCopy(cam_.requested_backend);
        cam_.negotiated_backend = toLowerCopy(cam_.negotiated_backend);
    }

    // Record before OutputSession construction so startup recorder refusal (rc=4) explicitly
    // emits counts.recorder_complete=false and zero recorder counts instead of nulls.
    void setRecorderRequested(bool requested) noexcept { recorder_requested_ = requested; }
    bool recorderRequested() const noexcept { return recorder_requested_; }

    void recordPipelineEpoch(Clock::time_point p_t0) {
        p_t0_valid_  = true;
        p_t0_steady_ = p_t0;
        p_t0_qpc_    = qpcTicksForSteady(p_t0, steady_exact_10mhz_);
    }

    void recordTimerStart(Clock::time_point t_start) {
        t_start_valid_  = true;
        t_start_steady_ = t_start;
        t_start_qpc_    = qpcTicksForSteady(t_start, steady_exact_10mhz_);
        // Ensure strict ticks[0] < t_start_qpc if START anchor was emitted on the same tick.
        if (!anchors_.empty() && anchors_[0].kind == "start" && t_start_qpc_ <= anchors_[0].qpc_ticks) {
            if (advancePastQpcTickBounded(anchors_[0].qpc_ticks)) {
                t_start_steady_ = Clock::now();
                t_start_qpc_    = qpcTicksForSteady(t_start_steady_, steady_exact_10mhz_);
            }
        }
        t_start_rel_s_ = p_t0_valid_ ? qpcDeltaSeconds(t_start_qpc_ - p_t0_qpc_, qpc_freq_hz_) : 0.0;
    }

    int64_t timerStartQpc() const noexcept { return t_start_qpc_; }

    int64_t recordTimerStop(Clock::time_point t_stop) {
        if (timer_stop_valid_) return timer_stop_qpc_;
        timer_stop_valid_ = true;
        timer_stop_qpc_   = qpcTicksForSteady(t_stop, steady_exact_10mhz_);
        if (!anchors_.empty() && anchors_.back().kind == "mid" && timer_stop_qpc_ <= anchors_.back().qpc_ticks) {
            if (advancePastQpcTickBounded(anchors_.back().qpc_ticks)) {
                timer_stop_qpc_ = qpcTicksForSteady(Clock::now(), steady_exact_10mhz_);
            }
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
        // For "end", ensure strict drain_complete_qpc < end.qpc_ticks (bounded <= 100 ns advance if tied).
        if (kind && std::string(kind) == "end" && queue_drain_complete_) {
            const int64_t floor_qpc = std::max(drain_complete_qpc_, os_stop_qpc_);
            (void)advancePastQpcTickBounded(floor_qpc);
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

    // captureThread ONLY: convert one frame's capture time_point to QPC ticks ONCE so both
    // recordCaptureRead and recordCaptureEnqueue for the same frame ALWAYS share the exact tick.
    int64_t qpcTicksForCapture(Clock::time_point t_cap) const noexcept {
        return qpcTicksForSteady(t_cap, steady_exact_10mhz_);
    }

    // captureThread ONLY: lock-free relaxed atomic recording (no locks, allocations, or I/O).
    void recordCaptureRead(uint64_t read_ordinal, int64_t t_cap_qpc, bool& first_recorded_local) noexcept {
        if (!first_recorded_local) {
            first_capture_.storeRelaxed(read_ordinal, t_cap_qpc);
            first_recorded_local = true;
        }
        final_capture_.storeRelaxed(read_ordinal, t_cap_qpc);
    }

    void recordCaptureEnqueue(uint64_t enqueued_frame_id, int64_t t_cap_qpc) noexcept {
        final_enqueued_capture_.storeRelaxed(enqueued_frame_id, t_cap_qpc);
    }

    // Main-thread ONLY: record each result submission across in-loop and teardown drain.
    void recordResultSubmit(uint64_t frame_id, double frame_capture_s, bool during_drain) noexcept {
        const int64_t qpc = queryQpcTicks();
        final_submit_valid_     = true;
        final_submit_frame_id_  = frame_id;
        final_submit_capture_s_ = frame_capture_s;
        final_submit_qpc_       = qpc;
        final_submit_rel_s_     = p_t0_valid_ ? qpcDeltaSeconds(qpc - p_t0_qpc_, qpc_freq_hz_) : 0.0;
        if (during_drain) ++drained_after_timer_count_;
    }

    // Main-thread teardown milestones (sampled in strict chronological order; no clamping of timer_stop).
    int64_t recordGRunFalse() noexcept {
        queue_drain_started_ = true;
        g_run_false_qpc_     = queryQpcTicks();
        return g_run_false_qpc_;
    }
    int64_t recordGRunFalseAt(int64_t qpc_ticks) noexcept {
        queue_drain_started_ = true;
        g_run_false_qpc_     = qpc_ticks < 0 ? 0 : qpc_ticks;
        return g_run_false_qpc_;
    }
    void recordCapJoin() noexcept       { cap_join_qpc_       = std::max(queryQpcTicks(), g_run_false_qpc_); }
    void recordAiJoin() noexcept        { ai_join_qpc_        = std::max(queryQpcTicks(), cap_join_qpc_); }
    void recordDrainComplete() noexcept { drain_complete_qpc_ = std::max(queryQpcTicks(), std::max(ai_join_qpc_, final_submit_qpc_)); }
    void recordOsStop() noexcept        { os_stop_qpc_        = std::max(queryQpcTicks(), drain_complete_qpc_); queue_drain_complete_ = true; }

    // Documented evidence cutoff: seals the ShutdownTracker against further late callbacks,
    // waits for any in-flight handler to finish, and captures ONE immutable FinalShutdownSnapshot.
    const FinalShutdownSnapshot& sealShutdownSnapshot(int64_t evidence_cutoff_qpc = queryQpcTicks()) noexcept {
        if (!snapshot_.valid) {
            snapshot_ = shutdown_ptr_->sealAndSnapshot(evidence_cutoff_qpc);
        }
        return snapshot_;
    }

    const FinalShutdownSnapshot& sealedSnapshot() const noexcept { return snapshot_; }

    void setCounts(const WitnessCountsSnapshot& c) { counts_ = c; }
    void setExitCode(int rc) noexcept { process_exit_code_ = rc; }

    const std::vector<TimingAnchor>& anchors() const noexcept { return anchors_; }

    // Serialize strictly RFC 8259 / allow_nan=False compliant JSON per Contract v1.1 Section 5.2.
    // Reads lifecycle stop state exclusively from ONE immutable FinalShutdownSnapshot.
    std::string serializeJson() const {
        const FinalShutdownSnapshot local_snap = snapshot_.valid ? snapshot_ : shutdown_ptr_->snapshot();
        return serializeJsonWithSnapshot(local_snap);
    }

    // Post-teardown ONLY: seals shutdown snapshot if not yet sealed, creates an exclusively
    // owned temporary sibling (CREATE_NEW / O_CREAT|O_EXCL), checks all write/flush/close
    // results, and atomically commits without overwriting any pre-existing final destination.
    bool writeFinalAtomic(std::string& error_out) {
        if (!enabled_) return true;
        if (!snapshot_.valid) {
            (void)sealShutdownSnapshot();
        }

        const std::string payload = serializeJsonWithSnapshot(snapshot_);

        OwnedExclusiveFile tmp;
        if (!createExclusiveSiblingWithRetries(target_path_, ".tmp", max_attempts_, temp_gen_, temp_gen_ctx_, tmp, error_out)) {
            return false;
        }
        if (!writeAllFlushAndCloseOwned(tmp, payload.data(), payload.size(), error_out)) {
            return false;
        }

#ifdef _WIN32
        // MoveFileExW with dwFlags=0 refuses to overwrite an existing destination file.
        if (!MoveFileExW(tmp.path.c_str(), target_path_.c_str(), 0)) {
            const DWORD err = GetLastError();
            tmp.removeIfOwned();
            error_out = "failed to atomically commit timing witness (Win32 error " +
                        std::to_string(static_cast<unsigned long>(err)) + "): " + target_path_.u8string();
            return false;
        }
        tmp.owned = false; // now atomically promoted to target_path_
#else
        if (::link(tmp.path.c_str(), target_path_.c_str()) != 0) {
            tmp.removeIfOwned();
            error_out = "failed to commit timing witness without overwrite: " + target_path_.u8string();
            return false;
        }
        tmp.removeIfOwned();
#endif
        return true;
    }

private:
    std::string serializeJsonWithSnapshot(const FinalShutdownSnapshot& snap) const {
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

        // lifecycle (exclusively from immutable FinalShutdownSnapshot)
        const ShutdownReason primary = snap.primary_reason;
        const SignalSubtype sig_sub  = snap.signal_subtype;
        const auto& observed         = snap.observed_stop_signals;
        os << "  \"lifecycle\": {\n";
        os << "    \"p_t0_qpc\": " << (p_t0_valid_ ? std::to_string(p_t0_qpc_) : "null") << ",\n";
        os << "    \"t_start_qpc\": " << (t_start_valid_ ? std::to_string(t_start_qpc_) : "null") << ",\n";
        os << "    \"t_start_rel_s\": " << (t_start_valid_ ? jsonNumber(t_start_rel_s_, 7) : "null") << ",\n";
        os << "    \"timer_stop_qpc\": " << (timer_stop_valid_ ? std::to_string(timer_stop_qpc_) : "null") << ",\n";
        os << "    \"timer_stop_rel_s\": " << (timer_stop_valid_ ? jsonNumber(timer_stop_rel_s_, 7) : "null") << ",\n";
        os << "    \"timer_elapsed_s\": " << (timer_stop_valid_ ? jsonNumber(timer_elapsed_s_, 7) : "null") << ",\n";
        os << "    \"shutdown_reason\": " << jsonString(toString(primary)) << ",\n";
        const char* sig_str = (sig_sub != SignalSubtype::None) ? toString(sig_sub) : nullptr;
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
        const bool report_recorder = counts_.has_recorder || recorder_requested_;
        os << "  \"counts\": {\n";
        os << "    \"captured\": " << counts_.captured << ",\n";
        os << "    \"processed\": " << counts_.processed << ",\n";
        os << "    \"evicted\": " << counts_.evicted << ",\n";
        os << "    \"skipped\": " << counts_.skipped << ",\n";
        os << "    \"stale\": " << counts_.stale << ",\n";
        os << "    \"py_errors\": " << counts_.py_errors << ",\n";
        os << "    \"submitted\": " << counts_.submitted << ",\n";
        os << "    \"recorder_complete\": "
           << (report_recorder ? (counts_.recorder_complete ? "true" : "false") : "null") << ",\n";
        os << "    \"recorder_stored\": "
           << (report_recorder ? std::to_string(counts_.recorder_stored) : "null") << ",\n";
        os << "    \"recorder_attempted\": "
           << (report_recorder ? std::to_string(counts_.recorder_attempted) : "null") << ",\n";
        os << "    \"recorder_overflow\": "
           << (report_recorder ? std::to_string(counts_.recorder_overflow) : "null") << "\n";
        os << "  }\n";
        os << "}\n";
        return os.str();
    }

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

    bool                   enabled_            = false;
    bool                   recorder_requested_ = false;
    std::filesystem::path  target_path_;
    int64_t                qpc_freq_hz_        = 0;
    bool                   steady_exact_10mhz_ = false;
    TempCandidateGenerator temp_gen_           = nullptr;
    void*                  temp_gen_ctx_       = nullptr;
    uint32_t               max_attempts_       = kDefaultMaxExclusiveAttempts;

    WitnessConfigSnapshot cfg_;
    WitnessCameraSnapshot cam_;
    WitnessCountsSnapshot counts_;
    ShutdownTracker       owned_shutdown_;
    ShutdownTracker*      shutdown_ptr_ = nullptr;
    FinalShutdownSnapshot snapshot_;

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

// ============================================================================
//  Production integration seam helpers (invoked directly by main.cpp and
//  exercised with deterministic barriers in timing_witness_tests).
//
//  1. notifyCaptureFault(): invoked by captureThread on SourceLost /
//     FrameFormatChanged without lowering g_run (preserving base queue-drain
//     behavior). Checks g_run (seq_cst) before sampling QPC; when g_run == true,
//     publishes with StopEligibility::PreStopConfirmed BEFORE setting fault_flag
//     (release). Because th_cap.join() precedes sealShutdownSnapshot(), any
//     capture fault observed while g_run == true deterministically outranks
//     DurationElapsed (fixes B4A_1 and B4A_2), while post-CAS observations return
//     false without setting fault_flag or polluting DurationElapsed.
//  2. resolveActiveExitCode(): derives the witness-enabled active exit code
//     coherently from the immutable FinalShutdownSnapshot + recording_incomplete
//     so (shutdown_reason, process_exit_code) always satisfies Contract v1.1
//     EXIT compatibility (never emitting duration_elapsed with exit_code=3).
//  3. notifyAiThreadCompletion(): runs strictly outside unchanged aiBody().
//     Samples its real QPC timestamp BEFORE checking !teardown_initiated && g_run
//     (seq_cst), then publishes SourceLost / FrameFormatChanged / AiDone with
//     StopEligibility::PreStopConfirmed BEFORE setting ai_done = true (release)
//     (fixes B1a / B1b).
//  4. executeMainTeardownSeam(): runs at main loop exit on all active paths.
//     - Never synthesizes AiDone from split reads of g_run and ai_done (B1a).
//     - Establishes a single pre-CAS QPC boundary strictly before lowering g_run
//       and advances 1 tick via advancePastQpcTickBounded() (bounded termination
//       guarantee before os->stop()) so any post-CAS callback observing !g_run
//       samples strictly > cutoff_qpc (fixes B4A_4 without any retry loop).
//     - When main's CAS fails (g_run was already lowered by a signal handler or
//       HotkeyF9), preserves the actual first g_run true->false transition tick
//       rather than inventing a later timestamp (fixes B4B). Zero clamping.
// ============================================================================
inline bool notifyCaptureFault(
    TimingWitness* witness,
    const std::atomic<bool>& g_run,
    ShutdownReason reason,
    std::atomic<bool>& fault_flag,
    int64_t override_qpc = -1) noexcept
{
    if (!g_run.load(std::memory_order_seq_cst)) {
        return false; // Pipeline already stopping; preserve baseline live-source teardown guard
    }
    const int64_t fault_qpc = (override_qpc >= 0) ? override_qpc : queryQpcTicks();
    if (witness) {
        witness->shutdown().recordStopWithEligibility(
            reason, fault_qpc, SignalSubtype::None, StopEligibility::PreStopConfirmed);
    }
    fault_flag.store(true, std::memory_order_release);
    return true;
}

inline int resolveActiveExitCode(const FinalShutdownSnapshot& snap, bool recording_incomplete) noexcept {
    switch (snap.primary_reason) {
        case ShutdownReason::SourceLost:
            return 3;
        case ShutdownReason::FrameFormatChanged:
            return 0;
        case ShutdownReason::InterruptedBeforeReady:
            return 130;
        case ShutdownReason::InitFailed:
            return recording_incomplete ? 4 : 1;
        default:
            return recording_incomplete ? 4 : 0;
    }
}

inline void notifyAiThreadCompletion(
    TimingWitness* witness,
    const std::atomic<bool>& ai_ready,
    const std::atomic<bool>& teardown_initiated,
    const std::atomic<bool>& g_run,
    const std::atomic<bool>& source_lost,
    const std::atomic<bool>& frame_format_changed,
    std::atomic<bool>& ai_done,
    int64_t override_qpc = -1,
    void (*after_observed_before_publish_hook)(void*) = nullptr,
    void* hook_ctx = nullptr) noexcept
{
    if (witness && ai_ready.load(std::memory_order_acquire)) {
        const int64_t qpc = (override_qpc >= 0) ? override_qpc : queryQpcTicks();
        if (!teardown_initiated.load(std::memory_order_seq_cst) &&
            g_run.load(std::memory_order_seq_cst)) {
            if (after_observed_before_publish_hook) {
                after_observed_before_publish_hook(hook_ctx);
            }
            if (source_lost.load(std::memory_order_acquire)) {
                witness->shutdown().recordStopWithEligibility(
                    ShutdownReason::SourceLost, qpc, SignalSubtype::None, StopEligibility::PreStopConfirmed);
            } else if (frame_format_changed.load(std::memory_order_acquire)) {
                witness->shutdown().recordStopWithEligibility(
                    ShutdownReason::FrameFormatChanged, qpc, SignalSubtype::None, StopEligibility::PreStopConfirmed);
            } else {
                witness->shutdown().recordStopWithEligibility(
                    ShutdownReason::AiDone, qpc, SignalSubtype::None, StopEligibility::PreStopConfirmed);
            }
        }
    }
    ai_done.store(true, std::memory_order_release);
}

struct MainTeardownContext {
    std::atomic<bool>&       g_run;
    std::atomic<bool>&       teardown_initiated;
    const std::atomic<bool>& source_lost;
    const std::atomic<bool>& frame_format_changed;
    const std::atomic<bool>& ai_done;
    bool                     preview_enabled                   = false;
    bool                     win32_tray_exited_before_teardown = false;
};

struct MainTeardownResult {
    int64_t timer_stop_qpc   = 0;
    int64_t cutoff_qpc       = 0;
    bool    main_lowered_run = false;
};

inline MainTeardownResult executeMainTeardownSeam(
    TimingWitness& witness,
    MainTeardownContext& ctx,
    void (*between_timer_stop_and_g_run_hook)(void*) = nullptr,
    void* between_hook_ctx = nullptr,
    void (*after_g_run_false_hook)(void*) = nullptr,
    void* after_hook_ctx = nullptr,
    void (*after_cas_before_commit_hook)(void*) = nullptr,
    void* after_cas_hook_ctx = nullptr,
    void (*before_cas_hook)(void*) = nullptr,
    void* before_cas_hook_ctx = nullptr) noexcept
{
    // 1. Sample deterministic non-AI pre-teardown flags.
    //    Independent AiDone is published authoritatively by notifyAiThreadCompletion()
    //    strictly before ai_done.store(true, release); main never synthesizes AiDone
    //    from a split observation of g_run and ai_done (B1a).
    const bool pre_source_lost          = ctx.source_lost.load(std::memory_order_acquire);
    const bool pre_frame_format_changed = ctx.frame_format_changed.load(std::memory_order_acquire);
    const bool pre_win32_tray_exited    = ctx.win32_tray_exited_before_teardown;

    // 2. Record observed loop-exit timer_stop (no-op if DurationElapsed or HotkeyF9
    //    already recorded it).
    const int64_t timer_stop_qpc = witness.recordTimerStop(Clock::now());

    if (between_timer_stop_and_g_run_hook) {
        between_timer_stop_and_g_run_hook(between_hook_ctx);
    }

    // 3. Mark teardown initiated (seq_cst) BEFORE sampling pre_cas_qpc and BEFORE
    //    lowering g_run. Any worker that observed !teardown_initiated sampled its QPC
    //    strictly <= pre_cas_qpc; any worker checking after this store suppresses AiDone.
    ctx.teardown_initiated.store(true, std::memory_order_seq_cst);

    // 4. Single observable stop-transition boundary (B4A):
    //    Sample pre_cas_qpc strictly after timer_stop and teardown_initiated, then
    //    advance past that single 100 ns tick via a bounded wait before executing the
    //    g_run CAS (guarantees finite termination before os->stop()). Any post-CAS
    //    callback observing g_run == false queries QPC strictly > pre_cas_qpc (B4A_4),
    //    while any producer observing g_run == true before this CAS publishes
    //    StopEligibility::PreStopConfirmed and deterministically beats DurationElapsed
    //    (B4A_1, B4A_2, B4A_3) with zero retry loops and zero timestamp clamping.
    const int64_t pre_cas_qpc = queryQpcTicks();
    (void)advancePastQpcTickBounded(pre_cas_qpc);

    if (before_cas_hook) {
        before_cas_hook(before_cas_hook_ctx);
    }

    // 5. Atomic g_run transition (true -> false).
    bool expected_run = true;
    const bool main_lowered_run = ctx.g_run.compare_exchange_strong(
        expected_run, false, std::memory_order_seq_cst);

    if (after_cas_before_commit_hook) {
        after_cas_before_commit_hook(after_cas_hook_ctx);
    }

    // 6. Authoritative g_run_false_qpc / cutoff_qpc (B4A + B4B):
    //    - If main performed the true -> false transition, commit pre_cas_qpc as the
    //      first stop transition tick (timer_stop_qpc <= pre_cas_qpc < any post-CAS tick).
    //    - If another path (signal handler / HotkeyF9) already lowered g_run before main's
    //      CAS, preserve THAT earlier transition's real QPC tick without inventing a later
    //      timestamp. Only if no recorded transition exists (e.g. frozen aiBody() preview 'q')
    //      fall back to sampling now.
    int64_t cutoff_qpc = 0;
    if (main_lowered_run) {
        cutoff_qpc = witness.shutdown().commitFirstStopTransition(pre_cas_qpc);
        (void)witness.recordGRunFalseAt(cutoff_qpc);
    } else {
        int64_t existing_qpc = witness.shutdown().firstStopTransitionQpc();
        if (existing_qpc < 0) {
            existing_qpc = witness.shutdown().earliestGRunLoweringStopQpc();
        }
        if (existing_qpc >= 0) {
            cutoff_qpc = witness.recordGRunFalseAt(existing_qpc);
        } else {
            cutoff_qpc = witness.recordGRunFalse();
        }
    }

    if (after_g_run_false_hook) {
        after_g_run_false_hook(after_hook_ctx);
    }

    TeardownBoundaryInputs tb;
    tb.cutoff_qpc                       = cutoff_qpc;
    tb.main_lowered_run                 = main_lowered_run;
    tb.preview_enabled                  = ctx.preview_enabled;
    tb.source_lost                      = pre_source_lost;
    tb.frame_format_changed             = pre_frame_format_changed;
    tb.win32_tray_exited                = pre_win32_tray_exited;
    tb.ai_done                          = false;
    tb.ai_done_observed_before_teardown = false;
    commitTeardownBoundary(witness.shutdown(), tb);

    MainTeardownResult res;
    res.timer_stop_qpc   = timer_stop_qpc;
    res.cutoff_qpc       = cutoff_qpc;
    res.main_lowered_run = main_lowered_run;
    return res;
}

} // namespace core
