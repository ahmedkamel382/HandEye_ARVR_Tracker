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
        tb.cutoff_qpc                       = kCutoffQpc;
        tb.main_lowered_run                 = true;
        tb.ai_done                          = true;
        tb.ai_done_observed_before_teardown = true;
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

// ============================================================================
//  Blocker 1: Teardown-induced vs independent AI completion on the ACTUAL
//  production integration seam (executeMainTeardownSeam + notifyAiThreadCompletion),
//  plus preview_quit competing with signals and late Win32 tray_exit immunity.
// ============================================================================
void testBlocker1ProductionSeamAiCompletionAndLateTrayExit() {
    auto extractReasonQpc = [](const core::FinalShutdownSnapshot& snap, core::ShutdownReason r, int64_t& out_qpc) -> bool {
        for (const auto& ev : snap.observed_stop_signals) {
            if (ev.reason == r) {
                out_qpc = ev.qpc_ticks;
                return true;
            }
        }
        return false;
    };

    // Case 1: Independent AI completion strictly BEFORE teardown initiation (tick < cutoff).
    {
        const auto dir = makeTempDir("blocker1_case1");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());

        std::atomic<bool> g_run{true}, teardown_initiated{false}, ai_ready{true};
        std::atomic<bool> source_lost{false}, fmt_changed{false}, ai_done{false};
        std::atomic<bool> worker_finished{false};

        std::thread worker([&] {
            core::notifyAiThreadCompletion(
                &w, ai_ready, teardown_initiated, g_run, source_lost, fmt_changed, ai_done);
            worker_finished.store(true, std::memory_order_release);
        });
        while (!worker_finished.load(std::memory_order_acquire)) std::this_thread::yield();
        worker.join();

        // Advance at least 1 real QPC tick so cutoff > ai_done tick.
        const int64_t after_worker = core::queryQpcTicks();
        while (core::queryQpcTicks() <= after_worker) {}

        // Even if DurationElapsed was also observed, pre-teardown independent AiDone MUST win.
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, core::queryQpcTicks());
        core::MainTeardownContext ctx{g_run, teardown_initiated, source_lost, fmt_changed, ai_done, false, false};
        const auto res = core::executeMainTeardownSeam(w, ctx);
        const auto snap = w.sealShutdownSnapshot();
        CHECK(snap.primary_reason == core::ShutdownReason::AiDone);
        int64_t ai_qpc = -1;
        CHECK(extractReasonQpc(snap, core::ShutdownReason::AiDone, ai_qpc));
        CHECK(ai_qpc < res.cutoff_qpc);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // Case 2: Independent AI completion competing AT the exact commitment boundary (tick == cutoff).
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, 90);
        std::atomic<bool> g_run{true}, teardown_initiated{false}, ai_ready{true};
        std::atomic<bool> source_lost{false}, fmt_changed{false}, ai_done{false};
        core::TimingWitness w;
        w.bindShutdownTracker(&st);
        core::notifyAiThreadCompletion(
            &w, ai_ready, teardown_initiated, g_run, source_lost, fmt_changed, ai_done, 100);
        CHECK(ai_done.load(std::memory_order_acquire));

        core::TeardownBoundaryInputs tb;
        tb.cutoff_qpc                       = 100;
        tb.main_lowered_run                 = true;
        tb.ai_done                          = true;
        tb.ai_done_observed_before_teardown = true;
        core::commitTeardownBoundary(st, tb);
        const auto snap = st.sealAndSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::AiDone);
        int64_t ai_qpc = -1;
        CHECK(extractReasonQpc(snap, core::ShutdownReason::AiDone, ai_qpc));
        CHECK(ai_qpc == 100);
    }

    // Case 3a: Exact shutdown_probe.cpp Case 1 reproduction on commitTeardownBoundary.
    {
        core::ShutdownTracker boundary;
        boundary.recordStop(core::ShutdownReason::DurationElapsed, 90);
        std::atomic<bool> run{true}, done{false};
        bool expected = true;
        core::TeardownBoundaryInputs in{};
        in.main_lowered_run = run.compare_exchange_strong(expected, false);
        in.cutoff_qpc       = 100;
        std::thread worker([&] {
            if (!run.load()) done.store(true);
        });
        worker.join();
        in.ai_done = done.load(); // post-CAS teardown-produced ai_done
        core::commitTeardownBoundary(boundary, in);
        const auto snap = boundary.sealAndSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.observed_stop_signals.size() == 1u);
        CHECK(snap.observed_stop_signals[0].reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.observed_stop_signals[0].qpc_ticks == 90);
    }

    // Case 3b: Full barrier-controlled production seam (executeMainTeardownSeam + notifyAiThreadCompletion)
    // pausing main right after g_run CAS + recordGRunFalse while worker exits due to teardown.
    {
        const auto dir = makeTempDir("blocker1_case3b");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());

        const int64_t dur_qpc = w.recordTimerStop(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, dur_qpc);

        std::atomic<bool> g_run{true}, teardown_initiated{false}, ai_ready{true};
        std::atomic<bool> source_lost{false}, fmt_changed{false}, ai_done{false};
        std::atomic<bool> worker_ready{false}, worker_completed{false};
        std::atomic<bool> late_tray_exited{false};

        std::thread worker([&] {
            worker_ready.store(true, std::memory_order_release);
            // Simulate aiBody() exiting strictly because main lowered g_run during teardown.
            while (g_run.load(std::memory_order_acquire)) std::this_thread::yield();
            core::notifyAiThreadCompletion(
                &w, ai_ready, teardown_initiated, g_run, source_lost, fmt_changed, ai_done);
            worker_completed.store(true, std::memory_order_release);
        });
        while (!worker_ready.load(std::memory_order_acquire)) std::this_thread::yield();

        struct HookState {
            std::atomic<bool>* worker_completed;
            std::atomic<bool>* late_tray_exited;
        } hook_state{&worker_completed, &late_tray_exited};

        auto pause_main_post_cas = [](void* p) {
            auto* st = static_cast<HookState*>(p);
            // Wait until the worker has fully finished teardown-induced completion and set ai_done=true.
            while (!st->worker_completed->load(std::memory_order_acquire)) std::this_thread::yield();
            // Also simulate a late Win32 tray exit arriving AFTER g_run CAS.
            st->late_tray_exited->store(true, std::memory_order_release);
        };

        core::MainTeardownContext ctx{
            g_run, teardown_initiated, source_lost, fmt_changed, ai_done,
            false, late_tray_exited.load(std::memory_order_acquire)
        };
        const auto res = core::executeMainTeardownSeam(
            w, ctx, nullptr, nullptr, pause_main_post_cas, &hook_state);
        worker.join();

        CHECK(res.main_lowered_run);
        CHECK(ai_done.load(std::memory_order_acquire));
        CHECK(late_tray_exited.load(std::memory_order_acquire));
        const auto snap = w.sealShutdownSnapshot();
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.observed_stop_signals.size() == 1u);
        CHECK(snap.observed_stop_signals[0].reason == core::ShutdownReason::DurationElapsed);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // Case 4: Independent AI completion strictly AFTER commitment boundary (tick > cutoff).
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, 90);
        st.commitCutoff(100);
        // Simulate an independent worker that read !teardown_initiated right before cutoff
        // but obtained QPC tick 101 > cutoff 100.
        st.recordStop(core::ShutdownReason::AiDone, 101);
        const auto snap = st.sealAndSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        int64_t ai_qpc = -1;
        CHECK(extractReasonQpc(snap, core::ShutdownReason::AiDone, ai_qpc));
        CHECK(ai_qpc == 101);
    }

    // Case 5: Preview 'q' competing with an earlier pre-cutoff signal (< cutoff) vs late signal (> cutoff).
    {
        // Earlier signal (< cutoff) wins and prevents fabricating PreviewQuit.
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, 90);
        st.recordStop(core::ShutdownReason::SignalInterrupt, 95, core::SignalSubtype::CtrlC);
        core::TeardownBoundaryInputs tb;
        tb.cutoff_qpc       = 100;
        tb.main_lowered_run = false;
        tb.preview_enabled  = true;
        core::commitTeardownBoundary(st, tb);
        const auto snap = st.sealAndSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
        int64_t pq_qpc = -1;
        CHECK(!extractReasonQpc(snap, core::ShutdownReason::PreviewQuit, pq_qpc));
    }
    {
        // Late signal (> cutoff) does NOT mask PreviewQuit when preview lowered g_run before CAS.
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, 90);
        st.recordStop(core::ShutdownReason::SignalInterrupt, 105, core::SignalSubtype::CtrlBreak);
        core::TeardownBoundaryInputs tb;
        tb.cutoff_qpc       = 100;
        tb.main_lowered_run = false;
        tb.preview_enabled  = true;
        core::commitTeardownBoundary(st, tb);
        const auto snap = st.sealAndSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::PreviewQuit);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        int64_t pq_qpc = -1;
        CHECK(extractReasonQpc(snap, core::ShutdownReason::PreviewQuit, pq_qpc));
        CHECK(pq_qpc == 100);
    }
}

// ============================================================================
//  Blocker 2: Same-reason reversed publication order across cutoff
//  (exact tick 99 / cutoff 100 / tick 101 reproduction + late-only & equal-tick).
// ============================================================================
void testBlocker2ReversePublicationAcrossCutoff() {
    // 1. Exact reproduction: tick 99 vs cutoff 100 vs tick 101, with 101 published FIRST.
    {
        core::TimingWitness w;
        auto& st = w.shutdown();
        st.recordStop(core::ShutdownReason::DurationElapsed, 90);
        st.commitCutoff(100);
        st.recordStop(core::ShutdownReason::SignalInterrupt, 101, core::SignalSubtype::CtrlBreak);
        st.recordStop(core::ShutdownReason::SignalInterrupt, 99, core::SignalSubtype::CtrlC);

        const auto snap = w.sealShutdownSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
        CHECK(snap.observed_stop_signals.size() == 2u);
        CHECK(snap.observed_stop_signals[0].reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.observed_stop_signals[0].qpc_ticks == 90);
        CHECK(snap.observed_stop_signals[1].reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.observed_stop_signals[1].qpc_ticks == 99);

        const std::string json = w.serializeJson();
        CHECK(json.find("\"shutdown_reason\": \"signal_interrupt\"") != std::string::npos);
        CHECK(json.find("\"signal_subtype\": \"CTRL_C\"") != std::string::npos);
        CHECK(json.find("\"reason\": \"signal_interrupt\", \"qpc_ticks\": 99") != std::string::npos);
        CHECK(json.find("\"qpc_ticks\": 101") == std::string::npos);
    }

    // 2. Both events strictly after cutoff (105 published before 101, cutoff 100):
    //    DurationElapsed MUST win, and late SignalInterrupt retains earliest tick 101 + its subtype CtrlC.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::DurationElapsed, 90);
        st.commitCutoff(100);
        st.recordStop(core::ShutdownReason::SignalInterrupt, 105, core::SignalSubtype::CtrlBreak);
        st.recordStop(core::ShutdownReason::SignalInterrupt, 101, core::SignalSubtype::CtrlC);
        const auto snap = st.sealAndSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
        CHECK(snap.observed_stop_signals.size() == 2u);
        CHECK(snap.observed_stop_signals[1].reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.observed_stop_signals[1].qpc_ticks == 101);
    }

    // 3. Deterministic equal-tick arbitration regardless of publication order (CtrlC ordinal 2 < CtrlBreak ordinal 3).
    {
        core::ShutdownTracker a, b;
        a.recordStop(core::ShutdownReason::SignalInterrupt, 100, core::SignalSubtype::CtrlBreak);
        a.recordStop(core::ShutdownReason::SignalInterrupt, 100, core::SignalSubtype::CtrlC);
        b.recordStop(core::ShutdownReason::SignalInterrupt, 100, core::SignalSubtype::CtrlC);
        b.recordStop(core::ShutdownReason::SignalInterrupt, 100, core::SignalSubtype::CtrlBreak);
        const auto sa = a.sealAndSnapshot(110);
        const auto sb = b.sealAndSnapshot(110);
        CHECK(sa.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(sb.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(sa.signal_subtype == core::SignalSubtype::CtrlC);
        CHECK(sb.signal_subtype == core::SignalSubtype::CtrlC);
        CHECK(sa.observed_stop_signals[0].qpc_ticks == 100);
        CHECK(sb.observed_stop_signals[0].qpc_ticks == 100);
    }

    // 4. Real subtype strictly beats SignalSubtype::None on an exact tick tie.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::SignalInterrupt, 100, core::SignalSubtype::None);
        st.recordStop(core::ShutdownReason::SignalInterrupt, 100, core::SignalSubtype::CtrlBreak);
        const auto snap = st.sealAndSnapshot(110);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        CHECK(snap.observed_stop_signals[0].qpc_ticks == 100);
    }
}

// ============================================================================
//  Blocker 3: Concurrent callback timestamp + SignalSubtype coherence
//  under multi-threaded barriers (distinct ticks/subtypes + equal-tick ties).
// ============================================================================
void testBlocker3ConcurrentCallbackTimestampAndSubtypeCoherence() {
    // Subtest A: 150 barrier iterations of concurrent (99, CtrlC) vs (101, CtrlBreak),
    // including alternating forced publication delays so both orderings are heavily exercised.
    for (int iter = 0; iter < 150; ++iter) {
        core::TimingWitness w;
        auto& st = w.shutdown();
        st.recordStop(core::ShutdownReason::DurationElapsed, 90);
        st.commitCutoff(100);

        std::atomic<int> ready{0};
        std::atomic<bool> go{false};
        const bool delay_early = (iter % 2 == 0);

        std::thread t_late([&] {
            ready.fetch_add(1, std::memory_order_acq_rel);
            while (!go.load(std::memory_order_acquire)) {}
            (void)st.recordStopFromCallback(
                core::ShutdownReason::SignalInterrupt, 101, core::SignalSubtype::CtrlBreak);
        });
        std::thread t_early([&] {
            ready.fetch_add(1, std::memory_order_acq_rel);
            while (!go.load(std::memory_order_acquire)) {}
            if (delay_early) std::this_thread::yield();
            (void)st.recordStopFromCallback(
                core::ShutdownReason::SignalInterrupt, 99, core::SignalSubtype::CtrlC);
        });

        while (ready.load(std::memory_order_acquire) < 2) std::this_thread::yield();
        go.store(true, std::memory_order_release);
        t_late.join();
        t_early.join();

        const auto snap = w.sealShutdownSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
        CHECK(snap.observed_stop_signals.size() == 2u);
        CHECK(snap.observed_stop_signals[1].reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.observed_stop_signals[1].qpc_ticks == 99);

        if (iter == 0 || iter == 149) {
            const std::string json = w.serializeJson();
            CHECK(json.find("\"shutdown_reason\": \"signal_interrupt\"") != std::string::npos);
            CHECK(json.find("\"signal_subtype\": \"CTRL_C\"") != std::string::npos);
            CHECK(json.find("\"reason\": \"signal_interrupt\", \"qpc_ticks\": 99") != std::string::npos);
        }
    }

    // Subtest B: 150 barrier iterations of equal-tick concurrent (100, CtrlBreak) vs (100, SigInt).
    for (int iter = 0; iter < 150; ++iter) {
        core::ShutdownTracker st;
        std::atomic<int> ready{0};
        std::atomic<bool> go{false};
        std::thread t1([&] {
            ready.fetch_add(1, std::memory_order_acq_rel);
            while (!go.load(std::memory_order_acquire)) {}
            (void)st.recordStopFromCallback(
                core::ShutdownReason::SignalInterrupt, 100, core::SignalSubtype::CtrlBreak);
        });
        std::thread t2([&] {
            ready.fetch_add(1, std::memory_order_acq_rel);
            while (!go.load(std::memory_order_acquire)) {}
            (void)st.recordStopFromCallback(
                core::ShutdownReason::SignalInterrupt, 100, core::SignalSubtype::SigInt);
        });
        while (ready.load(std::memory_order_acquire) < 2) std::this_thread::yield();
        go.store(true, std::memory_order_release);
        t1.join();
        t2.join();

        const auto snap = st.sealAndSnapshot(110);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::SigInt);
        CHECK(snap.observed_stop_signals.size() == 1u);
        CHECK(snap.observed_stop_signals[0].qpc_ticks == 100);
    }
}

// ============================================================================
//  Blocker 4: Active non-duration shutdown chronology with ZERO artificial clamping.
//  - Main-lowered paths (SourceLost, AiDone, TrayExit): t_start <= timer_stop < g_run_false <= cap_join <= ... < end.
//  - In-loop HotkeyF9: t_start <= timer_stop == g_run_false <= cap_join <= ... < end (main_lowered_run == false).
//  - Async pre-lowered SignalInterrupt: t_start <= g_run_false <= post_store_upper < timer_stop <= cap_join <= ... < end
//    (preserves real earlier signal transition tick without inventing a later g_run_false_qpc).
// ============================================================================
void testBlocker4ActiveNonDurationTimerStopChronology() {
    auto parseJsonInt64 = [](const std::string& json, const std::string& key, int64_t& out) -> bool {
        const std::string needle = "\"" + key + "\": ";
        const size_t pos = json.find(needle);
        if (pos == std::string::npos) return false;
        const size_t start = pos + needle.size();
        size_t end = start;
        if (end < json.size() && json[end] == '-') ++end;
        while (end < json.size() && std::isdigit(static_cast<unsigned char>(json[end]))) ++end;
        if (end == start) return false;
        out = std::stoll(json.substr(start, end - start));
        return true;
    };

    enum class StopKind { AsyncSignal, InLoopHotkeyF9, MainLoweredSourceLost, MainLoweredAiDone, MainLoweredTray };
    struct Scenario {
        const char*          label;
        StopKind             kind;
        core::ShutdownReason reason;
        core::SignalSubtype  subtype;
    };

    const Scenario scenarios[] = {
        {"sig_ctrl_break", StopKind::AsyncSignal,           core::ShutdownReason::SignalInterrupt, core::SignalSubtype::CtrlBreak},
        {"hotkey_f9",      StopKind::InLoopHotkeyF9,        core::ShutdownReason::HotkeyF9,        core::SignalSubtype::None},
        {"source_lost",    StopKind::MainLoweredSourceLost, core::ShutdownReason::SourceLost,      core::SignalSubtype::None},
        {"ai_done",        StopKind::MainLoweredAiDone,     core::ShutdownReason::AiDone,          core::SignalSubtype::None},
        {"win32_tray",     StopKind::MainLoweredTray,       core::ShutdownReason::TrayExit,        core::SignalSubtype::None},
    };

    for (const auto& sc : scenarios) {
        const auto dir = makeTempDir((std::string("blocker4_") + sc.label).c_str());
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        const auto start_anchor = w.emitAnchor("start", 0, 0, false);
        while (core::queryQpcTicks() <= start_anchor.qpc_ticks) {}
        w.recordTimerStart(core::Clock::now());

        std::atomic<bool> g_run{true}, teardown_initiated{false}, ai_ready{true};
        std::atomic<bool> source_lost{sc.kind == StopKind::MainLoweredSourceLost};
        std::atomic<bool> fmt_changed{false};
        std::atomic<bool> ai_done{false};
        const bool win32_tray = (sc.kind == StopKind::MainLoweredTray);

        int64_t post_store_upper = 0;
        if (sc.kind == StopKind::AsyncSignal) {
            CHECK(w.shutdown().recordSignalAndStop(g_run, sc.subtype));
            post_store_upper = core::queryQpcTicks();
            while (core::queryQpcTicks() <= post_store_upper) {}
        } else if (sc.kind == StopKind::InLoopHotkeyF9) {
            const int64_t f9_qpc = w.recordTimerStop(core::Clock::now());
            w.shutdown().recordStop(core::ShutdownReason::HotkeyF9, f9_qpc);
            CHECK(w.shutdown().transitionGRunFalseFromProducer(g_run, f9_qpc));
            post_store_upper = core::queryQpcTicks();
            while (core::queryQpcTicks() <= post_store_upper) {}
        } else if (sc.kind == StopKind::MainLoweredAiDone || sc.kind == StopKind::MainLoweredSourceLost) {
            core::notifyAiThreadCompletion(&w, ai_ready, teardown_initiated, g_run, source_lost, fmt_changed, ai_done);
        } else {
            w.shutdown().recordStop(sc.reason, core::queryQpcTicks(), sc.subtype);
        }

        auto advance_real_qpc_tick = [](void*) {
            const int64_t t = core::queryQpcTicks();
            while (core::queryQpcTicks() <= t) {}
        };

        core::MainTeardownContext ctx{
            g_run, teardown_initiated, source_lost, fmt_changed, ai_done, false, win32_tray
        };
        const auto res = core::executeMainTeardownSeam(w, ctx, advance_real_qpc_tick, nullptr, nullptr, nullptr);

        w.recordCapJoin();
        w.recordAiJoin();
        w.recordDrainComplete();
        w.recordOsStop();
        const auto end_anchor = w.emitAnchor("end", 0, 0, false);
        const auto snap = w.sealShutdownSnapshot();
        CHECK(snap.primary_reason == sc.reason);
        CHECK(snap.signal_subtype == sc.subtype);

        const std::string json = w.serializeJson();
        int64_t t_start = 0, t_stop = 0, g_false = 0, cap_j = 0, ai_j = 0, drain_c = 0, os_s = 0;
        CHECK(parseJsonInt64(json, "t_start_qpc", t_start));
        CHECK(parseJsonInt64(json, "timer_stop_qpc", t_stop));
        CHECK(parseJsonInt64(json, "g_run_false_qpc", g_false));
        CHECK(parseJsonInt64(json, "cap_join_qpc", cap_j));
        CHECK(parseJsonInt64(json, "ai_join_qpc", ai_j));
        CHECK(parseJsonInt64(json, "drain_complete_qpc", drain_c));
        CHECK(parseJsonInt64(json, "os_stop_qpc", os_s));

        CHECK(start_anchor.qpc_ticks < t_start);
        CHECK(t_start <= t_stop);
        if (sc.kind == StopKind::AsyncSignal) {
            CHECK(!res.main_lowered_run);
            CHECK(t_start <= g_false);
            CHECK(g_false <= post_store_upper);
            CHECK(post_store_upper < t_stop);
            CHECK(t_stop <= cap_j);
        } else if (sc.kind == StopKind::InLoopHotkeyF9) {
            CHECK(!res.main_lowered_run);
            CHECK(t_stop == g_false);
            CHECK(g_false <= post_store_upper);
            CHECK(g_false <= cap_j);
        } else {
            CHECK(res.main_lowered_run);
            CHECK(res.timer_stop_qpc < res.cutoff_qpc);
            CHECK(t_stop < g_false);
            CHECK(g_false <= cap_j);
        }
        CHECK(cap_j <= ai_j);
        CHECK(ai_j <= drain_c);
        CHECK(drain_c <= os_s);
        CHECK(os_s < end_anchor.qpc_ticks);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }
}

// ============================================================================
//  Rev 4 deterministic barrier regressions for PR #17 Rev 3 review blockers:
//   - B1a (adverse Case 1): split run/done under competing signal -> zero spurious AiDone.
//   - B1b (adverse Case 2): worker paused after observing !teardown_initiated && g_run
//     retains its pre-check QPC <= cutoff so AiDone wins (never late-sampled > cutoff);
//     worker arriving after teardown_initiated suppresses AiDone completely.
//   - B4A (adverse Case 3): post-CAS callback while main is paused right after g_run CAS
//     samples strictly > cutoff_qpc so DurationElapsed is never displaced.
//   - B4B (adverse Case 4 & boundary.cpp): failed CAS in executeMainTeardownSeam preserves
//     the actual earlier g_run transition tick <= post_store_upper (both recordSignalAndStop
//     and raw recordSignalFromHandler + g_run.store(false)).
// ============================================================================
void testRev4AdverseB1B4AB4BRegressions() {
    auto findReasonQpc = [](const core::FinalShutdownSnapshot& snap, core::ShutdownReason r, int64_t& out) -> bool {
        for (const auto& ev : snap.observed_stop_signals) {
            if (ev.reason == r) {
                out = ev.qpc_ticks;
                return true;
            }
        }
        return false;
    };

    // 1. B1a (adverse Case 1): competing signal lowers g_run and worker exits while main is
    //    inside executeMainTeardownSeam before CAS -> zero spurious AiDone, cutoff <= observed.
    {
        const auto dir = makeTempDir("rev4_b1a_case1");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> ready{true}, run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        std::atomic<int> stage{0};
        int64_t observed_upper = 0;

        std::thread competing([&] {
            while (stage.load(std::memory_order_acquire) != 1) std::this_thread::yield();
            CHECK(w.shutdown().recordSignalAndStop(run, core::SignalSubtype::CtrlBreak));
            core::notifyAiThreadCompletion(&w, ready, tearing, run, lost, fmt, done);
            observed_upper = core::queryQpcTicks();
            while (core::queryQpcTicks() <= observed_upper) {}
            stage.store(2, std::memory_order_release);
        });

        auto pause_before_cas = [](void* p) {
            auto* st = static_cast<std::atomic<int>*>(p);
            st->store(1, std::memory_order_release);
            while (st->load(std::memory_order_acquire) != 2) std::this_thread::yield();
        };

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(w, ctx, pause_before_cas, &stage);
        competing.join();

        const auto snap = w.sealShutdownSnapshot();
        CHECK(!res.main_lowered_run);
        CHECK(res.cutoff_qpc <= observed_upper);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        int64_t ai_qpc = -1;
        CHECK(!findReasonQpc(snap, core::ShutdownReason::AiDone, ai_qpc));

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // 2. B1b (adverse Case 2): worker passes !teardown_initiated && g_run, pauses BEFORE recordStop;
    //    main completes executeMainTeardownSeam and waits past cutoff_qpc; worker publishes its
    //    already-sampled pre-check QPC <= cutoff_qpc so independent AiDone wins cleanly.
    {
        const auto dir = makeTempDir("rev4_b1b_case2_pre_publish");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> ready{true}, run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        std::atomic<int> stage{0};

        auto pause_worker_before_publish = [](void* p) {
            auto* st = static_cast<std::atomic<int>*>(p);
            st->store(1, std::memory_order_release);
            while (st->load(std::memory_order_acquire) != 2) std::this_thread::yield();
        };

        std::thread ai([&] {
            core::notifyAiThreadCompletion(
                &w, ready, tearing, run, lost, fmt, done, -1, pause_worker_before_publish, &stage);
        });
        while (stage.load(std::memory_order_acquire) != 1) std::this_thread::yield();
        const int64_t observed_upper = core::queryQpcTicks();
        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(w, ctx);
        while (core::queryQpcTicks() <= res.cutoff_qpc) {}
        stage.store(2, std::memory_order_release);
        ai.join();

        const auto snap = w.sealShutdownSnapshot();
        CHECK(res.main_lowered_run);
        CHECK(observed_upper <= res.cutoff_qpc);
        CHECK(snap.primary_reason == core::ShutdownReason::AiDone);
        int64_t ai_qpc = -1;
        CHECK(findReasonQpc(snap, core::ShutdownReason::AiDone, ai_qpc));
        CHECK(ai_qpc <= observed_upper);
        CHECK(ai_qpc <= res.cutoff_qpc);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // 3. B4A (adverse Case 3): main wins g_run CAS, pauses right BEFORE committing cutoff_qpc;
    //    competing thread observes !g_run and delivers post-CAS signal -> DurationElapsed MUST win
    //    and late SignalInterrupt MUST be retained strictly > cutoff_qpc.
    {
        const auto dir = makeTempDir("rev4_b4a_case3");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        std::atomic<int> stage{0};

        std::thread competing([&] {
            while (stage.load(std::memory_order_acquire) != 1) std::this_thread::yield();
            CHECK(!run.load(std::memory_order_seq_cst));
            CHECK(w.shutdown().recordSignalFromHandler(core::SignalSubtype::CtrlBreak));
            CHECK(w.shutdown().recordSignalAndStop(run, core::SignalSubtype::SigInt));
            const int64_t post = core::queryQpcTicks();
            while (core::queryQpcTicks() <= post) {}
            stage.store(2, std::memory_order_release);
        });

        auto pause_after_cas = [](void* p) {
            auto* st = static_cast<std::atomic<int>*>(p);
            st->store(1, std::memory_order_release);
            while (st->load(std::memory_order_acquire) != 2) std::this_thread::yield();
        };

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(
            w, ctx, nullptr, nullptr, nullptr, nullptr, pause_after_cas, &stage);
        competing.join();

        const auto snap = w.sealShutdownSnapshot();
        CHECK(res.main_lowered_run);
        CHECK(res.timer_stop_qpc <= res.cutoff_qpc);
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        int64_t sig_qpc = -1;
        CHECK(findReasonQpc(snap, core::ShutdownReason::SignalInterrupt, sig_qpc));
        CHECK(sig_qpc > res.cutoff_qpc);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // 4. B4B (adverse Case 4 & boundary.cpp): failed CAS preserves original pre-lowered
    //    transition tick <= post_store_upper for BOTH recordSignalAndStop AND raw
    //    recordSignalFromHandler + run.store(false).
    for (int variant = 0; variant < 2; ++variant) {
        const auto dir = makeTempDir(variant == 0 ? "rev4_b4b_atomic" : "rev4_b4b_raw_store");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());

        std::atomic<bool> run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        if (variant == 0) {
            CHECK(w.shutdown().recordSignalAndStop(run, core::SignalSubtype::CtrlBreak));
        } else {
            CHECK(w.shutdown().recordSignalFromHandler(core::SignalSubtype::CtrlBreak));
            run.store(false, std::memory_order_release);
        }
        const int64_t post_store_upper = core::queryQpcTicks();
        while (core::queryQpcTicks() <= post_store_upper) {}

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(w, ctx);
        const auto snap = w.sealShutdownSnapshot();

        CHECK(!res.main_lowered_run);
        CHECK(res.cutoff_qpc <= post_store_upper);
        CHECK(post_store_upper < res.timer_stop_qpc);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        int64_t sig_qpc = -1;
        CHECK(findReasonQpc(snap, core::ShutdownReason::SignalInterrupt, sig_qpc));
        CHECK(res.cutoff_qpc == sig_qpc);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }
}

// ============================================================================
//  Rev 5 deterministic barrier regressions for PR #17 Rev 4 review blockers
//  and Engineer 5 bounded-wait robustness observation:
//   - B4A_1: Pre-CAS SourceLost via notifyCaptureFault() while g_run == true
//     deterministically beats DurationElapsed with exit_code == 3; post-CAS
//     SourceLost (g_run == false) returns false without setting lost or
//     displacing DurationElapsed (exit_code == 0).
//   - B4A_2: Pre-CAS FrameFormatChanged via notifyCaptureFault() while
//     g_run == true deterministically beats DurationElapsed (exit_code == 0);
//     post-CAS FrameFormatChanged returns false cleanly.
//   - B4A_3: recordSignalAndStop() observing g_run == true and paused before
//     its own g_run.CAS publishes PreStopConfirmed and beats DurationElapsed
//     even if main wins g_run.CAS with pre_cas_qpc < sig_qpc.
//   - B4A_4: Post-CAS recordSignalAndStop() observes g_run == false, tags
//     PostStopConfirmed with sig_qpc > cutoff_qpc, and preserves DurationElapsed.
//   - Exit-code coherence across all ShutdownReason values (including earlier
//     SignalInterrupt beating concurrent SourceLost).
//   - 64-bit StopEligibility pack/unpack round-trip & bounded QPC wait
//     termination on failing/frozen clocks (never hangs before os->stop()).
// ============================================================================
void testRev5PreCasB4AAndExitCodeCoherence() {
    auto findReasonQpc = [](const core::FinalShutdownSnapshot& snap, core::ShutdownReason r, int64_t& out) -> bool {
        for (const auto& ev : snap.observed_stop_signals) {
            if (ev.reason == r) {
                out = ev.qpc_ticks;
                return true;
            }
        }
        return false;
    };

    // 1. B4A_1 Pre-CAS SourceLost (notifyCaptureFault runs after pre_cas_qpc while g_run == true)
    //    AND Post-CAS SourceLost (notifyCaptureFault runs after g_run.CAS while g_run == false).
    {
        const auto dir = makeTempDir("rev5_b4a1_precas_sourcelost");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        std::atomic<int> stage{0};
        bool capture_reported = false;

        std::thread cap_thread([&] {
            while (stage.load(std::memory_order_acquire) != 1) std::this_thread::yield();
            CHECK(run.load(std::memory_order_seq_cst));
            capture_reported = core::notifyCaptureFault(&w, run, core::ShutdownReason::SourceLost, lost);
            stage.store(2, std::memory_order_release);
        });

        auto pause_before_cas = [](void* p) {
            auto* st = static_cast<std::atomic<int>*>(p);
            st->store(1, std::memory_order_release);
            while (st->load(std::memory_order_acquire) != 2) std::this_thread::yield();
        };

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(
            w, ctx, nullptr, nullptr, nullptr, nullptr, nullptr, nullptr, pause_before_cas, &stage);
        cap_thread.join();

        const auto snap = w.sealShutdownSnapshot();
        CHECK(capture_reported);
        CHECK(lost.load(std::memory_order_acquire));
        CHECK(res.main_lowered_run);
        CHECK(snap.primary_reason == core::ShutdownReason::SourceLost);
        int64_t sl_qpc = -1;
        CHECK(findReasonQpc(snap, core::ShutdownReason::SourceLost, sl_qpc));
        CHECK(sl_qpc > res.cutoff_qpc); // Proves PreStopConfirmed beat pre_cas_qpc without backdating!
        CHECK(core::resolveActiveExitCode(snap, false) == 3);
        CHECK(core::resolveActiveExitCode(snap, true) == 3);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }
    {
        const auto dir = makeTempDir("rev5_b4a1_postcas_sourcelost");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        struct PostCapCtx {
            core::TimingWitness* w;
            std::atomic<bool>*   run;
            std::atomic<bool>*   lost;
            bool                 reported;
        } pctx{&w, &run, &lost, true};

        auto after_cas = [](void* p) {
            auto* c = static_cast<PostCapCtx*>(p);
            c->reported = core::notifyCaptureFault(c->w, *c->run, core::ShutdownReason::SourceLost, *c->lost);
        };

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(
            w, ctx, nullptr, nullptr, nullptr, nullptr, after_cas, &pctx);
        const auto snap = w.sealShutdownSnapshot();
        CHECK(res.main_lowered_run);
        CHECK(!pctx.reported);
        CHECK(!lost.load(std::memory_order_acquire));
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        int64_t sl_qpc = -1;
        CHECK(!findReasonQpc(snap, core::ShutdownReason::SourceLost, sl_qpc));
        CHECK(core::resolveActiveExitCode(snap, false) == 0);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // 2. B4A_2 Pre-CAS & Post-CAS FrameFormatChanged via notifyCaptureFault().
    {
        const auto dir = makeTempDir("rev5_b4a2_precas_fmt");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        std::atomic<int> stage{0};
        bool capture_reported = false;

        std::thread cap_thread([&] {
            while (stage.load(std::memory_order_acquire) != 1) std::this_thread::yield();
            CHECK(run.load(std::memory_order_seq_cst));
            capture_reported = core::notifyCaptureFault(&w, run, core::ShutdownReason::FrameFormatChanged, fmt);
            stage.store(2, std::memory_order_release);
        });

        auto pause_before_cas = [](void* p) {
            auto* st = static_cast<std::atomic<int>*>(p);
            st->store(1, std::memory_order_release);
            while (st->load(std::memory_order_acquire) != 2) std::this_thread::yield();
        };

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(
            w, ctx, nullptr, nullptr, nullptr, nullptr, nullptr, nullptr, pause_before_cas, &stage);
        cap_thread.join();

        const auto snap = w.sealShutdownSnapshot();
        CHECK(capture_reported);
        CHECK(fmt.load(std::memory_order_acquire));
        CHECK(res.main_lowered_run);
        CHECK(snap.primary_reason == core::ShutdownReason::FrameFormatChanged);
        int64_t ff_qpc = -1;
        CHECK(findReasonQpc(snap, core::ShutdownReason::FrameFormatChanged, ff_qpc));
        CHECK(ff_qpc > res.cutoff_qpc);
        CHECK(core::resolveActiveExitCode(snap, false) == 0);
        CHECK(core::resolveActiveExitCode(snap, true) == 0);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }
    {
        const auto dir = makeTempDir("rev5_b4a2_postcas_fmt");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        struct PostFmtCtx {
            core::TimingWitness* w;
            std::atomic<bool>*   run;
            std::atomic<bool>*   fmt;
            bool                 reported;
        } pctx{&w, &run, &fmt, true};

        auto after_cas = [](void* p) {
            auto* c = static_cast<PostFmtCtx*>(p);
            c->reported = core::notifyCaptureFault(c->w, *c->run, core::ShutdownReason::FrameFormatChanged, *c->fmt);
        };

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(
            w, ctx, nullptr, nullptr, nullptr, nullptr, after_cas, &pctx);
        const auto snap = w.sealShutdownSnapshot();
        CHECK(res.main_lowered_run);
        CHECK(!pctx.reported);
        CHECK(!fmt.load(std::memory_order_acquire));
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        CHECK(core::resolveActiveExitCode(snap, false) == 0);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // 3. B4A_3 Pre-CAS SignalInterrupt: recordSignalAndStop observes g_run == true, publishes
    //    PreStopConfirmed, and pauses before its own g_run.CAS while main wins g_run.CAS.
    {
        const auto dir = makeTempDir("rev5_b4a3_precas_signal");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        std::atomic<int> main_stage{0};
        std::atomic<int> sig_stage{0};

        auto sig_pause_before_cas = [](void* p) {
            auto* st = static_cast<std::atomic<int>*>(p);
            st->store(1, std::memory_order_release);
            while (st->load(std::memory_order_acquire) != 2) std::this_thread::yield();
        };

        std::thread sig_thread([&] {
            while (main_stage.load(std::memory_order_acquire) != 1) std::this_thread::yield();
            CHECK(run.load(std::memory_order_seq_cst));
            CHECK(w.shutdown().recordSignalAndStopWithHook(
                run, core::SignalSubtype::CtrlBreak, sig_pause_before_cas, &sig_stage));
        });

        struct MainSyncCtx {
            std::atomic<int>* main_stage;
            std::atomic<int>* sig_stage;
        } mctx{&main_stage, &sig_stage};

        auto main_pause_before_cas = [](void* p) {
            auto* c = static_cast<MainSyncCtx*>(p);
            c->main_stage->store(1, std::memory_order_release);
            while (c->sig_stage->load(std::memory_order_acquire) != 1) std::this_thread::yield();
        };

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(
            w, ctx, nullptr, nullptr, nullptr, nullptr, nullptr, nullptr, main_pause_before_cas, &mctx);
        sig_stage.store(2, std::memory_order_release);
        sig_thread.join();

        const auto snap = w.sealShutdownSnapshot();
        CHECK(res.main_lowered_run);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        int64_t sig_qpc = -1;
        CHECK(findReasonQpc(snap, core::ShutdownReason::SignalInterrupt, sig_qpc));
        CHECK(sig_qpc > res.cutoff_qpc);
        CHECK(core::resolveActiveExitCode(snap, false) == 0);
        CHECK(core::resolveActiveExitCode(snap, true) == 4);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // 4. B4A_4 Post-CAS SignalInterrupt: arrives strictly AFTER main's g_run.CAS ->
    //    PostStopConfirmed, sig_qpc > cutoff_qpc, DurationElapsed remains primary, exit_code == 0.
    {
        const auto dir = makeTempDir("rev5_b4a4_postcas_signal");
        core::TimingWitness w;
        std::string err;
        CHECK(w.prepare((dir / "w.json").string(), err));
        w.recordPipelineEpoch(core::Clock::now());
        w.recordTimerStart(core::Clock::now());
        w.shutdown().recordStop(core::ShutdownReason::DurationElapsed, w.recordTimerStop(core::Clock::now()));

        std::atomic<bool> run{true}, tearing{false}, done{false}, lost{false}, fmt{false};
        struct PostSigCtx {
            core::TimingWitness* w;
            std::atomic<bool>*   run;
        } psctx{&w, &run};

        auto after_cas = [](void* p) {
            auto* c = static_cast<PostSigCtx*>(p);
            CHECK(c->w->shutdown().recordSignalAndStop(*c->run, core::SignalSubtype::CtrlBreak));
        };

        core::MainTeardownContext ctx{run, tearing, lost, fmt, done, false, false};
        const auto res = core::executeMainTeardownSeam(
            w, ctx, nullptr, nullptr, nullptr, nullptr, after_cas, &psctx);
        const auto snap = w.sealShutdownSnapshot();
        CHECK(res.main_lowered_run);
        CHECK(snap.primary_reason == core::ShutdownReason::DurationElapsed);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlBreak);
        int64_t sig_qpc = -1;
        CHECK(findReasonQpc(snap, core::ShutdownReason::SignalInterrupt, sig_qpc));
        CHECK(sig_qpc > res.cutoff_qpc);
        CHECK(core::resolveActiveExitCode(snap, false) == 0);

        std::error_code ec;
        std::filesystem::remove_all(dir, ec);
    }

    // 5. Exit-code coherence across all ShutdownReason values + concurrent SignalInterrupt vs SourceLost.
    {
        core::ShutdownTracker tr(true);
        tr.recordStopWithEligibility(core::ShutdownReason::SignalInterrupt, 1000,
                                     core::SignalSubtype::CtrlC, core::StopEligibility::PreStopConfirmed);
        tr.recordStopWithEligibility(core::ShutdownReason::SourceLost, 2000,
                                     core::SignalSubtype::None, core::StopEligibility::PreStopConfirmed);
        tr.commitCutoff(1500);
        const auto snap = tr.sealAndSnapshot(3000);
        CHECK(snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(snap.signal_subtype == core::SignalSubtype::CtrlC);
        // Must NOT emit exit_code=3 for signal_interrupt even if source_lost also occurred!
        CHECK(core::resolveActiveExitCode(snap, false) == 0);
        CHECK(core::resolveActiveExitCode(snap, true) == 4);

        // Check every ShutdownReason against Contract v1.1 EXIT table.
        core::FinalShutdownSnapshot s;
        s.primary_reason = core::ShutdownReason::DurationElapsed;
        CHECK(core::resolveActiveExitCode(s, false) == 0 && core::resolveActiveExitCode(s, true) == 4);
        s.primary_reason = core::ShutdownReason::SourceLost;
        CHECK(core::resolveActiveExitCode(s, false) == 3 && core::resolveActiveExitCode(s, true) == 3);
        s.primary_reason = core::ShutdownReason::FrameFormatChanged;
        CHECK(core::resolveActiveExitCode(s, false) == 0 && core::resolveActiveExitCode(s, true) == 0);
        s.primary_reason = core::ShutdownReason::HotkeyF9;
        CHECK(core::resolveActiveExitCode(s, false) == 0 && core::resolveActiveExitCode(s, true) == 4);
        s.primary_reason = core::ShutdownReason::TrayExit;
        CHECK(core::resolveActiveExitCode(s, false) == 0 && core::resolveActiveExitCode(s, true) == 4);
        s.primary_reason = core::ShutdownReason::PreviewQuit;
        CHECK(core::resolveActiveExitCode(s, false) == 0 && core::resolveActiveExitCode(s, true) == 4);
        s.primary_reason = core::ShutdownReason::AiDone;
        CHECK(core::resolveActiveExitCode(s, false) == 0 && core::resolveActiveExitCode(s, true) == 4);
        s.primary_reason = core::ShutdownReason::InterruptedBeforeReady;
        CHECK(core::resolveActiveExitCode(s, false) == 130 && core::resolveActiveExitCode(s, true) == 130);
        s.primary_reason = core::ShutdownReason::InitFailed;
        CHECK(core::resolveActiveExitCode(s, false) == 1 && core::resolveActiveExitCode(s, true) == 4);
    }

    // 6. 64-bit StopEligibility packing round-trip + domination + equal-boundary preservation.
    {
        const uint64_t p_pre  = core::ShutdownTracker::packSlotValue(
            static_cast<int64_t>(core::ShutdownTracker::kMaxPackedQpc),
            core::SignalSubtype::CtrlBreak, core::StopEligibility::PreStopConfirmed);
        const uint64_t p_cut  = core::ShutdownTracker::packSlotValue(
            100, core::SignalSubtype::SigInt, core::StopEligibility::CutoffEvaluated);
        const uint64_t p_post = core::ShutdownTracker::packSlotValue(
            10, core::SignalSubtype::SigInt, core::StopEligibility::PostStopConfirmed);
        CHECK(p_pre < p_cut && p_cut < p_post && p_post < core::ShutdownTracker::kEmptyPacked);
        CHECK(core::ShutdownTracker::unpackEligibility(p_pre) == core::StopEligibility::PreStopConfirmed);
        CHECK(core::ShutdownTracker::unpackQpc(p_pre) ==
              static_cast<int64_t>(core::ShutdownTracker::kMaxPackedQpc));
        CHECK(core::ShutdownTracker::unpackSubtype(p_pre) == core::SignalSubtype::CtrlBreak);
        CHECK(core::ShutdownTracker::unpackEligibility(p_post) == core::StopEligibility::PostStopConfirmed);
        CHECK(core::ShutdownTracker::unpackQpc(p_post) == 10);

        // Equal-boundary (tick == cutoff) and earlier (tick < cutoff) CutoffEvaluated events still win.
        core::ShutdownTracker eq_tr(true);
        eq_tr.recordStop(core::ShutdownReason::DurationElapsed, 500);
        eq_tr.recordStop(core::ShutdownReason::SignalInterrupt, 600, core::SignalSubtype::SigTerm);
        eq_tr.commitCutoff(600);
        const auto eq_snap = eq_tr.sealAndSnapshot(700);
        CHECK(eq_snap.primary_reason == core::ShutdownReason::SignalInterrupt);
        CHECK(eq_snap.signal_subtype == core::SignalSubtype::SigTerm);
    }

    // 7. Engineer 5 robustness check: advancePastQpcTickBounded terminates deterministically on
    //    QPC failure, stalled/frozen QPC, advancing QPC, and real Win32 QPC.
    {
        static std::atomic<uint32_t> g_mock_calls{0};

        g_mock_calls.store(0, std::memory_order_relaxed);
        auto fail_qpc = [](int64_t& out) noexcept -> bool {
            g_mock_calls.fetch_add(1, std::memory_order_relaxed);
            out = 0;
            return false;
        };
        CHECK(!core::advancePastQpcTickBounded(100, 500u, fail_qpc));
        CHECK(g_mock_calls.load(std::memory_order_relaxed) == 1u);

        g_mock_calls.store(0, std::memory_order_relaxed);
        auto frozen_qpc = [](int64_t& out) noexcept -> bool {
            g_mock_calls.fetch_add(1, std::memory_order_relaxed);
            out = 100;
            return true;
        };
        CHECK(!core::advancePastQpcTickBounded(100, 64u, frozen_qpc));
        CHECK(g_mock_calls.load(std::memory_order_relaxed) == 64u);

        g_mock_calls.store(0, std::memory_order_relaxed);
        auto advancing_qpc = [](int64_t& out) noexcept -> bool {
            const uint32_t n = g_mock_calls.fetch_add(1, std::memory_order_relaxed) + 1u;
            out = (n >= 3u) ? 101 : 100;
            return true;
        };
        CHECK(core::advancePastQpcTickBounded(100, 64u, advancing_qpc));
        CHECK(g_mock_calls.load(std::memory_order_relaxed) == 3u);

        const int64_t hw_ref = core::queryQpcTicks();
        CHECK(core::advancePastQpcTickBounded(hw_ref));
        CHECK(core::queryQpcTicks() > hw_ref);
    }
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
    testBlocker1ProductionSeamAiCompletionAndLateTrayExit();
    testBlocker2ReversePublicationAcrossCutoff();
    testBlocker3ConcurrentCallbackTimestampAndSubtypeCoherence();
    testBlocker4ActiveNonDurationTimerStopChronology();
    testRev4AdverseB1B4AB4BRegressions();
    testRev5PreCasB4AAndExitCodeCoherence();

    if (g_failed != 0) {
        std::fprintf(stderr, "timing_witness_tests: %d assertion(s) FAILED\n", g_failed);
        return 1;
    }
    std::printf("timing_witness_tests: ALL PASSED\n");
    return 0;
}
