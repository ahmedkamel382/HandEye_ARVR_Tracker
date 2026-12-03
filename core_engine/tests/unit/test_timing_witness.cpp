// Unit tests for core::TimingWitness, core::ShutdownTracker, and core::ProcessSignalBridge (Contract v1.1).
// Runs completely offline without camera, Python, or live recordings.

#include "timing_witness.hpp"

#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <limits>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace {

int g_failed = 0;

#define CHECK(cond)                                                                             \
    do {                                                                                        \
        if (!(cond)) {                                                                          \
            std::fprintf(stderr, "FAIL [%s:%d]: %s\n", __FILE__, __LINE__, #cond);              \
            ++g_failed;                                                                         \
        }                                                                                       \
    } while (0)

std::filesystem::path makeTempDir(const char* name) {
    static std::atomic<uint64_t> g_dir_seq{0};
    const uint64_t seq = g_dir_seq.fetch_add(1, std::memory_order_relaxed) + 1ULL;
    const auto base = std::filesystem::temp_directory_path() /
                      (std::string("handeye_tw_test_") + name + "_" +
                       std::to_string(static_cast<unsigned long long>(core::queryQpcTicks())) + "_" +
                       std::to_string(static_cast<unsigned long long>(seq)));
    std::error_code ec;
    std::filesystem::remove_all(base, ec);
    std::filesystem::create_directories(base, ec);
    return base;
}

std::string readFile(const std::filesystem::path& p) {
    std::ifstream in(p, std::ios::in | std::ios::binary);
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

void writeSentinel(const std::filesystem::path& p, const std::string& content) {
    std::ofstream ofs(p, std::ios::out | std::ios::binary | std::ios::trunc);
    ofs.write(content.data(), static_cast<std::streamsize>(content.size()));
    ofs.flush();
}

void checkReceiptPrimaryConsistency(const core::FinalShutdownSnapshot& snap, int64_t expected_timer_qpc) {
    CHECK(snap.valid);
    CHECK(snap.primary_reason != core::ShutdownReason::None);
    size_t primary_hits = 0;
    int64_t primary_tick = -1;
    int64_t prev_tick = -1;
    bool has_signal_event = false;
    for (const auto& ev : snap.observed_stop_signals) {
        CHECK(ev.qpc_ticks >= prev_tick);
        prev_tick = ev.qpc_ticks;
        if (ev.reason == core::ShutdownReason::SignalInterrupt) {
            has_signal_event = true;
        }
        if (ev.reason == snap.primary_reason) {
            ++primary_hits;
            primary_tick = ev.qpc_ticks;
        } else if (snap.primary_reason == core::ShutdownReason::DurationElapsed && snap.has_cutoff) {
            CHECK(ev.qpc_ticks > snap.cutoff_qpc);
        }
    }
    CHECK(primary_hits == 1u);
    if (snap.primary_reason == core::ShutdownReason::DurationElapsed && expected_timer_qpc >= 0) {
        CHECK(primary_tick == expected_timer_qpc);
    }
    if (snap.signal_subtype != core::SignalSubtype::None) {
        CHECK(has_signal_event);
    }
}

void testEnumStringsAndSchema() {
    CHECK(std::string(core::kTimingWitnessSchemaVersion) == "core_engine_timing_witness_v1");

    CHECK(std::string(core::toString(core::ShutdownReason::InitFailed))             == "init_failed");
    CHECK(std::string(core::toString(core::ShutdownReason::InterruptedBeforeReady)) == "interrupted_before_ready");
    CHECK(std::string(core::toString(core::ShutdownReason::SignalInterrupt))        == "signal_interrupt");
    CHECK(std::string(core::toString(core::ShutdownReason::HotkeyF9))               == "hotkey_f9");
    CHECK(std::string(core::toString(core::ShutdownReason::TrayExit))               == "tray_exit");
    CHECK(std::string(core::toString(core::ShutdownReason::PreviewQuit))            == "preview_quit");
    CHECK(std::string(core::toString(core::ShutdownReason::SourceLost))             == "source_lost");
    CHECK(std::string(core::toString(core::ShutdownReason::FrameFormatChanged))     == "frame_format_changed");
    CHECK(std::string(core::toString(core::ShutdownReason::AiDone))                 == "ai_done");
    CHECK(std::string(core::toString(core::ShutdownReason::DurationElapsed))        == "duration_elapsed");

    CHECK(core::toString(core::SignalSubtype::None) == nullptr);
    CHECK(std::string(core::toString(core::SignalSubtype::SigInt))       == "SIGINT");
    CHECK(std::string(core::toString(core::SignalSubtype::SigTerm))      == "SIGTERM");
    CHECK(std::string(core::toString(core::SignalSubtype::CtrlC))        == "CTRL_C");
    CHECK(std::string(core::toString(core::SignalSubtype::CtrlBreak))    == "CTRL_BREAK");
    CHECK(std::string(core::toString(core::SignalSubtype::CtrlClose))    == "CTRL_CLOSE");
    CHECK(std::string(core::toString(core::SignalSubtype::CtrlLogoff))   == "CTRL_LOGOFF");
    CHECK(std::string(core::toString(core::SignalSubtype::CtrlShutdown)) == "CTRL_SHUTDOWN");
}

// ============================================================================
//  Finding 1: Deterministic cutoff boundary adjudication & competing stops.
//  Every ordered case asserts ONE exact winner (never accepting "either").
// ============================================================================
void testShutdownDeterministicBoundaryAndCompetingStops() {
    constexpr int64_t kTimerQpc  = 5000;
    constexpr int64_t kCutoffQpc = 5010;

    // 1. Abnormal at cutoff - 1 strictly outranks DurationElapsed.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        st.recordStop(core::ShutdownReason::HotkeyF9, kCutoffQpc - 1);
        st.commitCutoff(kCutoffQpc);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 100);
        CHECK(snap.primary_reason == core::ShutdownReason::HotkeyF9);
        CHECK(snap.observed_stop_signals.size() == 2u);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }

    // 2. Abnormal at EXACT cutoff strictly outranks DurationElapsed (fail-closed <=).
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        st.commitCutoff(kCutoffQpc);
        st.recordStop(core::ShutdownReason::SourceLost, kCutoffQpc);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 100);
        CHECK(snap.primary_reason == core::ShutdownReason::SourceLost);
        CHECK(snap.observed_stop_signals.size() == 2u);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }

    // 3. Abnormal at cutoff + 1 (strictly after cutoff) NEVER replaces DurationElapsed —
    //    even if the callback wrote its slot BEFORE commitCutoff() ran (the exact b56922ba race!).
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        // Simulate main thread paused between sampling cutoff_qpc and calling commitCutoff(cutoff_qpc),
        // while a late console callback arrives with tick = cutoff + 1:
        st.recordStopFromCallback(core::ShutdownReason::SignalInterrupt, kCutoffQpc + 1, core::SignalSubtype::CtrlC);
        st.commitCutoff(kCutoffQpc);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 100);
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
        CHECK(snap.observed_stop_signals.size() == 2u);
        CHECK(snap.observed_stop_signals[0].reason == core::ShutdownReason::DurationElapsed &&
              snap.observed_stop_signals[0].qpc_ticks == kTimerQpc);
        CHECK(snap.observed_stop_signals[1].reason == core::ShutdownReason::SignalInterrupt &&
              snap.observed_stop_signals[1].qpc_ticks == kCutoffQpc + 1);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }

    // 4. Two competing non-timer stops <= cutoff: earlier tick MUST win.
    {
        // HotkeyF9 earlier than SignalInterrupt -> HotkeyF9 wins, SignalInterrupt & subtype preserved.
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        st.recordStop(core::ShutdownReason::SignalInterrupt, kCutoffQpc - 2, core::SignalSubtype::SigTerm);
        st.recordStop(core::ShutdownReason::HotkeyF9, kCutoffQpc - 5);
        st.commitCutoff(kCutoffQpc);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 100);
        CHECK(snap.primary_reason == core::ShutdownReason::HotkeyF9);
        CHECK(snap.signal_subtype == core::SignalSubtype::SigTerm);
        CHECK(snap.observed_stop_signals.size() == 3u);
        CHECK(snap.observed_stop_signals[0].reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.observed_stop_signals[1].reason == core::ShutdownReason::HotkeyF9);
        CHECK(snap.observed_stop_signals[2].reason == core::ShutdownReason::SignalInterrupt);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }
    {
        // SignalInterrupt earlier than HotkeyF9 -> SignalInterrupt wins.
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        st.recordStop(core::ShutdownReason::HotkeyF9, kCutoffQpc - 2);
        st.recordStop(core::ShutdownReason::SignalInterrupt, kCutoffQpc - 5, core::SignalSubtype::CtrlBreak);
        st.commitCutoff(kCutoffQpc);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 100);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        CHECK(snap.observed_stop_signals.size() == 3u);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }
    {
        // Exact tick tie between SignalInterrupt (3) and HotkeyF9 (4) -> deterministic enum tie-break wins SignalInterrupt.
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::HotkeyF9, kCutoffQpc - 3);
        st.recordStop(core::ShutdownReason::SignalInterrupt, kCutoffQpc - 3, core::SignalSubtype::CtrlC);
        st.commitCutoff(kCutoffQpc);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 100);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
        CHECK(snap.observed_stop_signals.size() == 2u);
        CHECK(snap.observed_stop_signals[0].reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.observed_stop_signals[1].reason == core::ShutdownReason::HotkeyF9);
        checkReceiptPrimaryConsistency(snap, -1);
    }

    // 5. Forced multi-threaded interleavings with exact barrier ordering (NO "either winner"!):
    //    (a) Main pauses after DurationElapsed, callback thread runs at cutoff + 1 -> DurationElapsed MUST win.
    //    (b) Main pauses after DurationElapsed, callback thread runs at cutoff     -> SignalInterrupt MUST win.
    for (int offset : {-1, 0, 1}) {
        core::ShutdownTracker st;
        std::atomic<bool> main_paused_before_commit{false};
        std::atomic<bool> callback_done{false};

        std::thread t_cb([&]() {
            while (!main_paused_before_commit.load(std::memory_order_acquire)) {
                std::this_thread::yield();
            }
            (void)st.recordStopFromCallback(
                core::ShutdownReason::SignalInterrupt, kCutoffQpc + offset, core::SignalSubtype::CtrlBreak);
            callback_done.store(true, std::memory_order_release);
        });

        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        main_paused_before_commit.store(true, std::memory_order_release);
        while (!callback_done.load(std::memory_order_acquire)) {
            std::this_thread::yield();
        }
        st.commitCutoff(kCutoffQpc);
        t_cb.join();

        const auto snap = st.sealAndSnapshot(kCutoffQpc + 100);
        if (offset <= 0) {
            CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        } else {
            CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        }
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        CHECK(snap.observed_stop_signals.size() == 2u);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }
}

// ============================================================================
//  Finding 1 (Part b): Unmissed preview_quit, independent ai_done, win32 tray_exit.
// ============================================================================
void testTeardownSeamPreviewQuitAiDoneAndTrayExit() {
    constexpr int64_t kTimerQpc  = 8000;
    constexpr int64_t kCutoffQpc = 8010;

    // 1. preview_quit: aiBody() lowered g_run (so main_lowered_run == false) right as timer expired.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        core::TeardownBoundaryInputs tb;
        tb.cutoff_qpc       = kCutoffQpc;
        tb.main_lowered_run = false;
        tb.preview_enabled  = true;
        core::commitTeardownBoundary(st, tb);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 50);
        CHECK(snap.primary_reason == core::ShutdownReason::PreviewQuit);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }

    // 2. preview_quit with a LATE post-cutoff signal (cutoff + 5): PreviewQuit MUST STILL win!
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        st.recordStop(core::ShutdownReason::SignalInterrupt, kCutoffQpc + 5, core::SignalSubtype::CtrlC);
        core::TeardownBoundaryInputs tb;
        tb.cutoff_qpc       = kCutoffQpc;
        tb.main_lowered_run = false;
        tb.preview_enabled  = true;
        core::commitTeardownBoundary(st, tb);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 50);
        CHECK(snap.primary_reason == core::ShutdownReason::PreviewQuit);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }

    // 3. Independent pre-cutoff ai_done (e.g. short video EOF right as timer expired) -> AiDone MUST win.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        core::TeardownBoundaryInputs tb;
        tb.cutoff_qpc       = kCutoffQpc;
        tb.main_lowered_run = true;
        tb.ai_done          = true;
        core::commitTeardownBoundary(st, tb);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 50);
        CHECK(snap.primary_reason == core::ShutdownReason::AiDone);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }

    // 4. Normal teardown-produced AI completion (ai_done == false at cutoff; AI exits only after g_run=false)
    //    -> DurationElapsed MUST win cleanly.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        core::TeardownBoundaryInputs tb;
        tb.cutoff_qpc       = kCutoffQpc;
        tb.main_lowered_run = true;
        tb.ai_done          = false;
        core::commitTeardownBoundary(st, tb);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 50);
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.observed_stop_signals.size() == 1u);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }

    // 5. win32 tray_exit racing at the commitment boundary -> TrayExit MUST win.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        core::TeardownBoundaryInputs tb;
        tb.cutoff_qpc        = kCutoffQpc;
        tb.main_lowered_run  = true;
        tb.win32_tray_exited = true;
        core::commitTeardownBoundary(st, tb);
        const auto snap = st.sealAndSnapshot(kCutoffQpc + 50);
        CHECK(snap.primary_reason == core::ShutdownReason::TrayExit);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
    }
}

// ============================================================================
//  Finding 2: Process-lifetime signal bridge, in-flight drain, evidence cutoff,
//  and immutable coherent FinalShutdownSnapshot serialization.
// ============================================================================
void testHandlerLifetimeInFlightDrainAndCoherentSnapshot() {
    // 1. Default disarmed bridge ignores callbacks cleanly without touching QPC or crashing.
    {
        core::processSignalBridge().endSession();
        CHECK(!core::processSignalBridge().tracker().isAcceptingEvents());
        CHECK(!core::processSignalBridge().recordSignal(core::SignalSubtype::CtrlC));
        CHECK(!core::processSignalBridge().tracker().hasAnyStop());
    }

    // 2. Concurrent simulated console callbacks hammering across sealAndSnapshot() & deregistration.
    for (int iter = 0; iter < 50; ++iter) {
        core::ScopedProcessSignalBridge guard(true);
        auto& tracker = core::processSignalBridge().tracker();
        constexpr int64_t kTimerQpc  = 10000;
        constexpr int64_t kCutoffQpc = 10010;
        tracker.recordStop(core::ShutdownReason::DurationElapsed, kTimerQpc);
        tracker.commitCutoff(kCutoffQpc);

        std::atomic<bool> go{false};
        std::atomic<int> accepted_late{0};
        std::atomic<int> rejected_post_seal{0};
        std::vector<std::thread> workers;
        for (int t = 0; t < 4; ++t) {
            workers.emplace_back([&, t]() {
                while (!go.load(std::memory_order_acquire)) {
                    std::this_thread::yield();
                }
                for (int k = 0; k < 200; ++k) {
                    const bool ok = tracker.recordStopFromCallback(
                        core::ShutdownReason::SignalInterrupt,
                        kCutoffQpc + 50 + t * 10 + k,
                        core::SignalSubtype::CtrlBreak);
                    if (ok) accepted_late.fetch_add(1, std::memory_order_relaxed);
                    else rejected_post_seal.fetch_add(1, std::memory_order_relaxed);
                }
            });
        }

        go.store(true, std::memory_order_release);
        std::this_thread::yield();
        const auto snap = tracker.sealAndSnapshot(kCutoffQpc + 10000);
        CHECK(!tracker.isAcceptingEvents());

        for (auto& w : workers) w.join();
        CHECK(tracker.inFlightCallbacks() == 0);

        // DurationElapsed MUST win (all callbacks had qpc > cutoff), and snapshot MUST be coherent.
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        checkReceiptPrimaryConsistency(snap, kTimerQpc);
        if (accepted_late.load() > 0) {
            CHECK(snap.observed_stop_signals.size() == 2u);
            CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        } else {
            CHECK(snap.observed_stop_signals.size() == 1u);
            CHECK(snap.signal_subtype == core::SignalSubtype::None);
        }
        // Any callback fired AFTER sealAndSnapshot MUST be rejected and NEVER alter the snapshot.
        CHECK(!core::processSignalBridge().recordSignal(core::SignalSubtype::SigTerm));
    }

    // 2b. Deterministic in-flight callback barrier test: pause a callback AFTER entering armed
    //     section and BEFORE writing its slot; start sealAndSnapshot() on another thread; prove
    //     sealAndSnapshot() blocks until the callback finishes and includes its event coherently!
    {
        struct InFlightBarrier {
            std::atomic<bool> entered{false};
            std::atomic<bool> release{false};
        } barrier;

        auto pauseHook = [](void* ctx) {
            auto* b = static_cast<InFlightBarrier*>(ctx);
            b->entered.store(true, std::memory_order_release);
            while (!b->release.load(std::memory_order_acquire)) {
                std::this_thread::yield();
            }
        };

        core::ScopedProcessSignalBridge guard(true);
        auto& tracker = core::processSignalBridge().tracker();
        tracker.recordStop(core::ShutdownReason::DurationElapsed, 15000);
        tracker.commitCutoff(15010);

        std::atomic<bool> cb_accepted{false};
        std::thread t_cb([&]() {
            cb_accepted.store(
                tracker.recordStopFromCallbackWithHook(
                    core::ShutdownReason::SignalInterrupt, 15005, core::SignalSubtype::CtrlClose,
                    pauseHook, &barrier),
                std::memory_order_release);
        });

        while (!barrier.entered.load(std::memory_order_acquire)) {
            std::this_thread::yield();
        }
        CHECK(tracker.inFlightCallbacks() == 1);

        std::atomic<bool> seal_started{false};
        std::atomic<bool> seal_finished{false};
        core::FinalShutdownSnapshot snap;
        std::thread t_seal([&]() {
            seal_started.store(true, std::memory_order_release);
            snap = tracker.sealAndSnapshot(15100);
            seal_finished.store(true, std::memory_order_release);
        });

        while (!seal_started.load(std::memory_order_acquire) || tracker.isAcceptingEvents()) {
            std::this_thread::yield();
        }
        // Wait briefly to prove sealAndSnapshot() is blocked on the in-flight callback!
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
        CHECK(!seal_finished.load(std::memory_order_acquire));

        // Release in-flight callback; sealAndSnapshot() MUST now finish and see SignalInterrupt @ 15005 <= 15010!
        barrier.release.store(true, std::memory_order_release);
        t_cb.join();
        t_seal.join();

        CHECK(cb_accepted.load(std::memory_order_acquire));
        CHECK(seal_finished.load(std::memory_order_acquire));
        CHECK(tracker.inFlightCallbacks() == 0);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlClose);
        CHECK(snap.observed_stop_signals.size() == 2u);
        checkReceiptPrimaryConsistency(snap, 15000);
    }

    // 3. Sealed TimingWitness serialization is 100% immutable against late post-seal callback attempts.
    {
        core::ScopedProcessSignalBridge guard(true);
        core::TimingWitness w;
        w.bindShutdownTracker(&core::processSignalBridge().tracker());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, 20000);
        w.shutdown().commitCutoff(20010);
        (void)w.sealShutdownSnapshot(20050);
        const std::string json_before = w.serializeJson();

        // Attempt late callback after evidence cutoff: must be rejected and JSON must stay byte-identical.
        CHECK(!core::processSignalBridge().recordSignal(core::SignalSubtype::CtrlC));
        const std::string json_after = w.serializeJson();
        CHECK(json_before == json_after);
        CHECK(json_after.find("\"shutdown_reason\": \"duration_elapsed\"") != std::string::npos);
        CHECK(json_after.find("\"signal_subtype\": null") != std::string::npos);
    }
}

// ============================================================================
//  Finding 3: Exclusive probe/temp creation, ownership tracking, sentinel tests.
// ============================================================================
struct DeterministicCandidateCtx {
    std::vector<std::filesystem::path> fixed_probe_candidates;
    std::vector<std::filesystem::path> fixed_tmp_candidates;
};

std::filesystem::path deterministicCandidateHook(const std::filesystem::path& target,
                                                 const char* tag,
                                                 uint32_t attempt,
                                                 void* ctx_void) {
    auto* ctx = static_cast<DeterministicCandidateCtx*>(ctx_void);
    const std::string tag_s = tag ? tag : "";
    if (ctx && tag_s == ".probe" && attempt < ctx->fixed_probe_candidates.size()) {
        return ctx->fixed_probe_candidates[attempt];
    }
    if (ctx && tag_s == ".tmp" && attempt < ctx->fixed_tmp_candidates.size()) {
        return ctx->fixed_tmp_candidates[attempt];
    }
    return core::defaultTempCandidateGenerator(target, tag, attempt, nullptr);
}

void testExclusiveProbeTempAndFinalCollisionSentinels() {
    const auto dir = makeTempDir("sentinels");

    // 1. Pre-existing FINAL witness -> prepare() refuses, final sentinel byte-identical, zero leftovers.
    {
        const auto existing_final = dir / "existing_final.json";
        const std::string kFinalSentinel = "{\"sentinel\": \"final_preexisting\"}\n";
        writeSentinel(existing_final, kFinalSentinel);

        core::TimingWitness w;
        std::string err;
        CHECK(!w.prepare(existing_final.u8string(), err));
        CHECK(!w.enabled());
        CHECK(err.find("refuses to overwrite") != std::string::npos);
        CHECK(readFile(existing_final) == kFinalSentinel);
    }

    // 2. Pre-existing PROBE file at exact first candidate name -> NEVER truncated or deleted;
    //    retries second candidate, succeeds, and cleans up ONLY our owned second probe!
    {
        const auto target = dir / "probe_collision.json";
        const auto probe_sentinel_path = dir / "probe_collision.json.probe.sentinel0";
        const std::string kProbeSentinel = "PREEXISTING_PROBE_SENTINEL_DO_NOT_TRUNCATE_OR_DELETE";
        writeSentinel(probe_sentinel_path, kProbeSentinel);

        DeterministicCandidateCtx ctx;
        ctx.fixed_probe_candidates = {
            probe_sentinel_path,
            dir / "probe_collision.json.probe.owned1",
        };

        core::TimingWitness w;
        w.setTempCandidateGenerator(&deterministicCandidateHook, &ctx, 4);
        std::string err;
        CHECK(w.prepare(target.u8string(), err));
        CHECK(w.enabled());
        // Sentinel MUST still exist and be byte-identical; owned candidate #1 MUST be cleaned up!
        CHECK(std::filesystem::exists(probe_sentinel_path));
        CHECK(readFile(probe_sentinel_path) == kProbeSentinel);
        CHECK(!std::filesystem::exists(ctx.fixed_probe_candidates[1]));
    }

    // 3. Exhausted PROBE retries -> fails closed, sentinel byte-identical and NOT deleted!
    {
        const auto target = dir / "probe_exhausted.json";
        const auto probe_sentinel_path = dir / "probe_exhausted.json.probe.locked";
        const std::string kProbeSentinel = "EXHAUSTED_PROBE_SENTINEL";
        writeSentinel(probe_sentinel_path, kProbeSentinel);

        DeterministicCandidateCtx ctx;
        ctx.fixed_probe_candidates = {
            probe_sentinel_path,
            probe_sentinel_path,
            probe_sentinel_path,
        };

        core::TimingWitness w;
        w.setTempCandidateGenerator(&deterministicCandidateHook, &ctx, 3);
        std::string err;
        CHECK(!w.prepare(target.u8string(), err));
        CHECK(!w.enabled());
        CHECK(err.find("exhausted") != std::string::npos);
        CHECK(std::filesystem::exists(probe_sentinel_path));
        CHECK(readFile(probe_sentinel_path) == kProbeSentinel);
    }

    // 4. Pre-existing TEMP file at exact first candidate name -> NEVER truncated or deleted;
    //    retries second candidate and atomically commits final JSON cleanly!
    {
        const auto target = dir / "tmp_collision.json";
        const auto tmp_sentinel_path = dir / "tmp_collision.json.tmp.sentinel0";
        const std::string kTmpSentinel = "PREEXISTING_TMP_SENTINEL_MUST_SURVIVE";
        writeSentinel(tmp_sentinel_path, kTmpSentinel);

        DeterministicCandidateCtx ctx;
        ctx.fixed_tmp_candidates = {
            tmp_sentinel_path,
            dir / "tmp_collision.json.tmp.owned1",
        };

        core::TimingWitness w;
        w.setTempCandidateGenerator(&deterministicCandidateHook, &ctx, 4);
        std::string err;
        CHECK(w.prepare(target.u8string(), err));
        w.shutdown().recordPreReadyFailure(core::ShutdownReason::InitFailed);
        w.setExitCode(1);
        CHECK(w.writeFinalAtomic(err));

        CHECK(std::filesystem::exists(target));
        CHECK(std::filesystem::exists(tmp_sentinel_path));
        CHECK(readFile(tmp_sentinel_path) == kTmpSentinel);
        CHECK(!std::filesystem::exists(ctx.fixed_tmp_candidates[1]));
    }

    // 5. Exhausted TEMP retries -> fails closed, pre-existing temp sentinel untouched, target not created.
    {
        const auto target = dir / "tmp_exhausted.json";
        const auto tmp_sentinel_path = dir / "tmp_exhausted.json.tmp.locked";
        const std::string kTmpSentinel = "EXHAUSTED_TMP_SENTINEL";
        writeSentinel(tmp_sentinel_path, kTmpSentinel);

        DeterministicCandidateCtx ctx;
        ctx.fixed_tmp_candidates = {
            tmp_sentinel_path,
            tmp_sentinel_path,
            tmp_sentinel_path,
        };

        core::TimingWitness w;
        w.setTempCandidateGenerator(&deterministicCandidateHook, &ctx, 3);
        std::string err;
        CHECK(w.prepare(target.u8string(), err));
        w.shutdown().recordPreReadyFailure(core::ShutdownReason::InitFailed);
        w.setExitCode(1);
        CHECK(!w.writeFinalAtomic(err));
        CHECK(err.find("exhausted") != std::string::npos);
        CHECK(!std::filesystem::exists(target));
        CHECK(std::filesystem::exists(tmp_sentinel_path));
        CHECK(readFile(tmp_sentinel_path) == kTmpSentinel);
    }

    // 6. Late-created FINAL destination (appears between prepare() and writeFinalAtomic()):
    //    atomic non-replacing commit MUST fail, late final sentinel MUST stay byte-identical,
    //    and our exclusively owned temp sibling MUST be cleaned up!
    {
        const auto target = dir / "late_final.json";
        const auto owned_tmp = dir / "late_final.json.tmp.owned_only";
        DeterministicCandidateCtx ctx;
        ctx.fixed_tmp_candidates = {owned_tmp};

        core::TimingWitness w;
        w.setTempCandidateGenerator(&deterministicCandidateHook, &ctx, 2);
        std::string err;
        CHECK(w.prepare(target.u8string(), err));
        CHECK(!std::filesystem::exists(target));

        // Another process creates the final destination before commit:
        const std::string kLateSentinel = "{\"sentinel\": \"late_created_final\"}\n";
        writeSentinel(target, kLateSentinel);

        w.shutdown().recordPreReadyFailure(core::ShutdownReason::InitFailed);
        w.setExitCode(1);
        CHECK(!w.writeFinalAtomic(err));
        CHECK(readFile(target) == kLateSentinel);
        CHECK(!std::filesystem::exists(owned_tmp));
    }

    std::error_code ec;
    std::filesystem::remove_all(dir, ec);
}

// ============================================================================
//  Finding 4: Recorder startup failure (init_failed / rc = 4) explicit counts.
// ============================================================================
void testRecorderStartupFailureAbortPayload() {
    const auto dir = makeTempDir("recorder_rc4");
    const auto out = dir / "abort_rc4.json";

    core::TimingWitness w;
    std::string err;
    CHECK(w.prepare(out.u8string(), err));
    w.setRecorderRequested(true);
    w.shutdown().recordPreReadyFailure(core::ShutdownReason::InitFailed);
    (void)w.sealShutdownSnapshot();

    core::WitnessCountsSnapshot wc;
    wc.has_recorder       = true;
    wc.recorder_complete  = false;
    wc.recorder_stored    = 0;
    wc.recorder_attempted = 0;
    wc.recorder_overflow  = 0;
    w.setCounts(wc);
    w.setExitCode(4);

    CHECK(w.writeFinalAtomic(err));
    const std::string json = readFile(out);
    CHECK(json.find("\"shutdown_reason\": \"init_failed\"") != std::string::npos);
    CHECK(json.find("\"process_exit_code\": 4") != std::string::npos);
    CHECK(json.find("\"anchors\": []") != std::string::npos);
    CHECK(json.find("\"t_start_qpc\": null") != std::string::npos);
    CHECK(json.find("\"timer_stop_qpc\": null") != std::string::npos);
    CHECK(json.find("\"first_capture\": null") != std::string::npos);
    CHECK(json.find("\"final_result_submit\": null") != std::string::npos);
    CHECK(json.find("\"queue_drain\": null") != std::string::npos);
    CHECK(json.find("\"recorder_complete\": false") != std::string::npos);
    CHECK(json.find("\"recorder_stored\": 0") != std::string::npos);
    CHECK(json.find("\"recorder_attempted\": 0") != std::string::npos);
    CHECK(json.find("\"recorder_overflow\": 0") != std::string::npos);

    std::error_code ec;
    std::filesystem::remove_all(dir, ec);
}

// ============================================================================
//  Finding 5: Default-OFF startup exit parity (post-join ai_failed) &
//  zero clock/QPF probes when --timing-witness is OFF.
// ============================================================================
std::atomic<int> g_clock_probe_calls{0};

bool countingQueryFreq(int64_t& out) noexcept {
    g_clock_probe_calls.fetch_add(1, std::memory_order_relaxed);
    return core::tryQueryQpcFrequencyHz(out);
}
bool countingQueryTicks(int64_t& out) noexcept {
    g_clock_probe_calls.fetch_add(1, std::memory_order_relaxed);
    return core::tryQueryQpcTicks(out);
}
bool countingProbeExact(int64_t freq) noexcept {
    g_clock_probe_calls.fetch_add(1, std::memory_order_relaxed);
    return core::probeSteadyIsExact10MhzQpc(freq);
}

void testPreReadyExitParityAndZeroDefaultOffProbes() {
    // 1. Default-OFF TimingWitness constructor and prepare("") execute ZERO clock/QPF probes.
    {
        g_clock_probe_calls.store(0, std::memory_order_relaxed);
        core::TimingWitness w_off;
        CHECK(!w_off.enabled());
        CHECK(w_off.qpcFrequencyHz() == 0);
        CHECK(!w_off.steadyIsExact10MhzQpc());
        std::string err;
        core::ClockProbes probes{&countingQueryFreq, &countingQueryTicks, &countingProbeExact};
        CHECK(w_off.prepare("", err, probes));
        CHECK(!w_off.enabled());
        CHECK(g_clock_probe_calls.load(std::memory_order_relaxed) == 0);
    }

    // 2. Concurrent startup interrupt + late ai_failed set before th_ai.join() completes:
    //    BOTH witness OFF and witness ON MUST evaluate P.ai_failed AFTER join() -> exit_code == 2!
    for (bool witness_on : {false, true}) {
        std::atomic<bool> g_run_sim{true};
        std::atomic<bool> ai_ready{false};
        std::atomic<bool> ai_failed{false};
        std::atomic<bool> main_left_wait{false};
        core::ShutdownTracker st;

        std::thread th_ai([&]() {
            // Wait until main has exited the wait loop due to interrupt (while ai_failed is STILL false!),
            // then simulate AI init failing right before th_ai exits (matching the exact race in PR #17):
            while (!main_left_wait.load(std::memory_order_acquire)) {
                std::this_thread::yield();
            }
            ai_failed.store(true, std::memory_order_release);
        });

        // Simulate concurrent Ctrl+C interrupting the wait loop while ai_failed is still false:
        if (witness_on) {
            st.recordStopFromCallback(core::ShutdownReason::SignalInterrupt, 3000, core::SignalSubtype::CtrlC);
        }
        g_run_sim.store(false, std::memory_order_release);
        while (!ai_ready.load() && !ai_failed.load() && g_run_sim.load()) {
            std::this_thread::yield();
        }
        CHECK(!ai_failed.load()); // ai_failed was false BEFORE join!
        main_left_wait.store(true, std::memory_order_release);
        th_ai.join();

        const auto decision = core::classifyPreReadyExit(ai_failed.load(std::memory_order_acquire));
        CHECK(decision.exit_code == 2);
        CHECK(decision.reason == core::ShutdownReason::InitFailed);
        if (witness_on) {
            st.recordPreReadyFailure(decision.reason, 3050);
            const auto snap = st.sealAndSnapshot(3060);
            CHECK(snap.primary_reason == core::ShutdownReason::InitFailed);
            CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
            CHECK(snap.observed_stop_signals.size() == 2u);
            CHECK(snap.observed_stop_signals[0].reason == core::ShutdownReason::SignalInterrupt);
            CHECK(snap.observed_stop_signals[1].reason == core::ShutdownReason::InitFailed);
        }
    }

    // 3. Clean startup interrupt (ai_failed remains false after join()) -> exit_code == 130 (OFF and ON).
    for (bool witness_on : {false, true}) {
        core::ShutdownTracker st;
        if (witness_on) {
            st.recordStopFromCallback(core::ShutdownReason::SignalInterrupt, 4000, core::SignalSubtype::CtrlBreak);
        }
        const auto decision = core::classifyPreReadyExit(false);
        CHECK(decision.exit_code == 130);
        CHECK(decision.reason == core::ShutdownReason::InterruptedBeforeReady);
        if (witness_on) {
            st.recordPreReadyFailure(decision.reason, 4050);
            const auto snap = st.sealAndSnapshot(4060);
            CHECK(snap.primary_reason == core::ShutdownReason::InterruptedBeforeReady);
            CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
            CHECK(snap.observed_stop_signals.size() == 2u);
        }
    }
}

// ============================================================================
//  Hardening A: Clock portability fail-closed & single-tick read/enqueue parity.
// ============================================================================
bool failingQueryFreqFalse(int64_t& out) noexcept { out = 0; return false; }
bool failingQueryFreqZero(int64_t& out) noexcept  { out = 0; return true; }
bool failingQueryTicks(int64_t& out) noexcept     { out = 0; return false; }
bool failingProbeExact(int64_t) noexcept          { return false; }

void testClockFailClosedAndSingleTickReadEnqueue() {
    const auto dir = makeTempDir("clock_failclosed");
    const auto out = dir / "clock.json";

    // 1. QPF returns false -> prepare() fails closed (never fabricates 10 MHz).
    {
        core::TimingWitness w;
        std::string err;
        core::ClockProbes p{&failingQueryFreqFalse, &core::tryQueryQpcTicks, &core::probeSteadyIsExact10MhzQpc};
        CHECK(!w.prepare(out.u8string(), err, p));
        CHECK(!w.enabled());
        CHECK(w.qpcFrequencyHz() == 0);
    }

    // 2. QPF returns 0 -> prepare() fails closed.
    {
        core::TimingWitness w;
        std::string err;
        core::ClockProbes p{&failingQueryFreqZero, &core::tryQueryQpcTicks, &core::probeSteadyIsExact10MhzQpc};
        CHECK(!w.prepare(out.u8string(), err, p));
        CHECK(!w.enabled());
    }

    // 3. QPC returns false -> prepare() fails closed.
    {
        core::TimingWitness w;
        std::string err;
        core::ClockProbes p{&core::tryQueryQpcFrequencyHz, &failingQueryTicks, &core::probeSteadyIsExact10MhzQpc};
        CHECK(!w.prepare(out.u8string(), err, p));
        CHECK(!w.enabled());
    }

#ifdef _WIN32
    // 4. Exact 10 MHz probe fails on Windows -> prepare() fails closed (no silent wrong-clock fallback).
    {
        core::TimingWitness w;
        std::string err;
        core::ClockProbes p{&core::tryQueryQpcFrequencyHz, &core::tryQueryQpcTicks, &failingProbeExact};
        CHECK(!w.prepare(out.u8string(), err, p));
        CHECK(!w.enabled());
    }
#endif

    // 5. Same-frame read & enqueue with single t_cap_qpc produce identical final_capture == final_enqueued_capture.
    {
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare(out.u8string(), err));
        const auto p_t0 = core::Clock::now();
        w.recordPipelineEpoch(p_t0);
        bool first_local = false;
        const auto t_cap = core::Clock::now();
        const int64_t t_cap_qpc = w.qpcTicksForCapture(t_cap);
        w.recordCaptureRead(0, t_cap_qpc, first_local);
        w.recordCaptureEnqueue(0, t_cap_qpc);
        w.shutdown().recordPreReadyFailure(core::ShutdownReason::InitFailed);
        (void)w.sealShutdownSnapshot();
        const std::string json = w.serializeJson();

        const std::string kFinalPrefix = "\"final_capture\": ";
        const std::string kEnqPrefix   = "\"final_enqueued_capture\": ";
        const size_t p1 = json.find(kFinalPrefix);
        const size_t p2 = json.find(kEnqPrefix);
        CHECK(p1 != std::string::npos && p2 != std::string::npos);
        if (p1 != std::string::npos && p2 != std::string::npos) {
            const size_t e1 = json.find('\n', p1);
            const size_t e2 = json.find('\n', p2);
            std::string s1 = json.substr(p1 + kFinalPrefix.size(), e1 - (p1 + kFinalPrefix.size()));
            if (!s1.empty() && s1.back() == ',') s1.pop_back();
            std::string s2 = json.substr(p2 + kEnqPrefix.size(), e2 - (p2 + kEnqPrefix.size()));
            CHECK(s1 == s2);
        }
    }

    std::error_code ec;
    std::filesystem::remove_all(dir, ec);
}

void testEnclosingAnchorsLateCaptureAndSkippedDivergence() {
    const auto dir = makeTempDir("lifecycle");
    const auto out = dir / "complete.json";
    core::TimingWitness w;
    std::string err;
    CHECK(w.prepare(out.u8string(), err));

    core::WitnessConfigSnapshot cfg;
    cfg.requested_seconds = 55;
    cfg.frame_policy      = "process-all";
    cfg.os_mode           = "log";
    cfg.filter_mode       = "dsp";
    cfg.hand_enabled      = true;
    cfg.gaze_enabled      = false;
    w.setConfig(cfg);

    const auto p_t0 = core::Clock::now();
    w.recordPipelineEpoch(p_t0);

    // 1. START anchor before capture launch and timer start.
    const auto a_start = w.emitAnchor("start", 0, 0, false);
    while (core::queryQpcTicks() <= a_start.qpc_ticks) {}

    const auto t_start = core::Clock::now();
    w.recordTimerStart(t_start);

    // 2. Capture reads: frame 0 enqueued.
    bool first_local = false;
    const auto t_cap0 = core::Clock::now();
    const int64_t qpc0 = w.qpcTicksForCapture(t_cap0);
    w.recordCaptureRead(0, qpc0, first_local);
    w.recordCaptureEnqueue(0, qpc0);
    w.recordResultSubmit(0, core::steadyRelSeconds(t_cap0, p_t0), false);

    std::this_thread::sleep_for(std::chrono::milliseconds(5));

    // 3. MID anchor.
    const auto a_mid = w.emitAnchor("mid", 1, 1, false);

    std::this_thread::sleep_for(std::chrono::milliseconds(2));

    // 4. Native timer expiry and teardown commitment boundary.
    const int64_t stop_qpc = w.recordTimerStop(core::Clock::now());
    w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, stop_qpc);
    const int64_t g_false = w.recordGRunFalse();
    core::TeardownBoundaryInputs tb;
    tb.cutoff_qpc       = g_false;
    tb.main_lowered_run = true;
    core::commitTeardownBoundary(w.shutdown(), tb);

    // 5. Late in-flight capture read AFTER timer_stop (before th_cap.join()):
    //    frame 1 enqueued, then frame 2 read and skipped -> final_capture.id=2, final_enqueued_capture.id=1.
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
    const auto t_cap1 = core::Clock::now();
    const int64_t qpc1 = w.qpcTicksForCapture(t_cap1);
    w.recordCaptureRead(1, qpc1, first_local);
    w.recordCaptureEnqueue(1, qpc1);
    const auto t_cap2 = core::Clock::now();
    const int64_t qpc2 = w.qpcTicksForCapture(t_cap2);
    w.recordCaptureRead(2, qpc2, first_local);
    // (frame 2 skipped -> no recordCaptureEnqueue!)

    w.recordCapJoin();
    w.recordAiJoin();

    // 6. Drained result for frame 1 submitted during teardown drain.
    w.recordResultSubmit(1, core::steadyRelSeconds(t_cap1, p_t0), true);
    w.recordDrainComplete();
    w.recordOsStop();

    // 7. END anchor after os->stop() + evidence cutoff seal.
    const auto a_end = w.emitAnchor("end", 3, 2, false);
    (void)w.sealShutdownSnapshot();

    core::WitnessCountsSnapshot counts;
    counts.captured           = 3;
    counts.processed          = 2;
    counts.evicted            = 0;
    counts.skipped            = 1;
    counts.stale              = 0;
    counts.py_errors          = 0;
    counts.submitted          = 2;
    counts.has_recorder       = true;
    counts.recorder_complete  = true;
    counts.recorder_stored    = 2;
    counts.recorder_attempted = 2;
    counts.recorder_overflow  = 0;
    w.setCounts(counts);
    w.setExitCode(0);

    CHECK(w.anchors().size() == 3u);
    CHECK(a_start.seq == 0 && a_start.kind == "start");
    CHECK(a_mid.seq   == 1 && a_mid.kind   == "mid");
    CHECK(a_end.seq   == 2 && a_end.kind   == "end");
    CHECK(a_start.qpc_ticks < w.timerStartQpc());
    CHECK(a_mid.qpc_ticks < stop_qpc);
    CHECK(stop_qpc <= g_false);
    CHECK(stop_qpc < a_end.qpc_ticks);

    const std::string line_start = core::TimingWitness::formatAnchorLine(a_start, w.qpcFrequencyHz());
    CHECK(line_start.find("[timing-anchor] seq=0 kind=start qpc=") == 0);
    CHECK(line_start.find(" cap=0 sub=0") != std::string::npos);

    const std::string json = w.serializeJson();
    CHECK(json.find("\"frame_policy\": \"process-all\"") != std::string::npos);
    CHECK(json.find("\"shutdown_reason\": \"duration_elapsed\"") != std::string::npos);
    CHECK(json.find("\"drained_after_timer_count\": 1") != std::string::npos);
    CHECK(json.find("\"final_capture\": {\"frame_id\": 2,") != std::string::npos);
    CHECK(json.find("\"final_enqueued_capture\": {\"frame_id\": 1,") != std::string::npos);
    CHECK(json.find("\"recorder_complete\": true") != std::string::npos);

    if (w.steadyIsExact10MhzQpc()) {
        const int64_t p_t0_qpc = core::qpcTicksForSteady(p_t0, true);
        for (const auto& a : w.anchors()) {
            const double qpc_rel = core::qpcDeltaSeconds(a.qpc_ticks - p_t0_qpc, w.qpcFrequencyHz());
            CHECK(std::fabs(a.steady_rel_s - qpc_rel) <= 50e-6);
        }
    }

    CHECK(w.writeFinalAtomic(err));
    CHECK(readFile(out) == json);

    // Ensure zero leftover .tmp.* or .probe.* files remain in dir.
    size_t file_count = 0;
    for (const auto& entry : std::filesystem::directory_iterator(dir)) {
        const auto name = entry.path().filename().string();
        CHECK(name.find(".tmp.") == std::string::npos);
        CHECK(name.find(".probe.") == std::string::npos);
        ++file_count;
    }
    CHECK(file_count == 1u);

    std::error_code ec;
    std::filesystem::remove_all(dir, ec);
}

void testJsonStringEscapingAndPreReadyNulls() {
    core::TimingWitness w;
    core::WitnessCameraSnapshot cam;
    cam.from_file          = true;
    cam.negotiated_valid   = true;
    cam.effective_valid    = false;
    cam.advisory_valid     = false;
    cam.negotiated_backend = "FFMPEG\"\\\n\t";
    cam.fourcc             = "MJPG";
    cam.width              = 640;
    cam.height             = 480;
    cam.requested_fps      = 30.0;
    cam.reported_fps       = 30.0;
    cam.auto_exposure      = std::numeric_limits<double>::quiet_NaN();
    w.setCamera(cam);
    w.shutdown().recordPreReadyFailure(core::ShutdownReason::InitFailed);
    w.setExitCode(2);

    const std::string json = w.serializeJson();
    CHECK(json.find("\"negotiated_backend\": \"ffmpeg\\\"\\\\\\n\\t\"") != std::string::npos);
    CHECK(json.find("\"index\": null") != std::string::npos);
    CHECK(json.find("\"effective_fps\": null") != std::string::npos);
    CHECK(json.find("\"auto_exposure\": null") != std::string::npos);
    CHECK(json.find("NaN") == std::string::npos);
    CHECK(json.find("nan") == std::string::npos);
    CHECK(json.find("\"t_start_qpc\": null") != std::string::npos);
    CHECK(json.find("\"first_capture\": null") != std::string::npos);
    CHECK(json.find("\"final_result_submit\": null") != std::string::npos);
    CHECK(json.find("\"queue_drain\": null") != std::string::npos);
    CHECK(json.find("\"anchors\": []") != std::string::npos);
}

} // namespace

int main() {
    testEnumStringsAndSchema();
    testShutdownDeterministicBoundaryAndCompetingStops();
    testTeardownSeamPreviewQuitAiDoneAndTrayExit();
    testHandlerLifetimeInFlightDrainAndCoherentSnapshot();
    testExclusiveProbeTempAndFinalCollisionSentinels();
    testRecorderStartupFailureAbortPayload();
    testPreReadyExitParityAndZeroDefaultOffProbes();
    testClockFailClosedAndSingleTickReadEnqueue();
    testEnclosingAnchorsLateCaptureAndSkippedDivergence();
    testJsonStringEscapingAndPreReadyNulls();

    if (g_failed != 0) {
        std::fprintf(stderr, "timing_witness_tests: %d assertion(s) FAILED\n", g_failed);
        return 1;
    }
    std::printf("timing_witness_tests: ALL PASSED\n");
    return 0;
}
