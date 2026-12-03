// Unit tests for core::TimingWitness and core::ShutdownTracker (Contract v1.1).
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
    const auto base = std::filesystem::temp_directory_path() /
                      (std::string("handeye_tw_test_") + name + "_" +
                       std::to_string(static_cast<unsigned long long>(core::queryQpcTicks())));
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

void testRefuseOverwriteAndAtomicCommit() {
    const auto dir = makeTempDir("overwrite");
    const auto existing = dir / "existing.json";
    {
        std::ofstream ofs(existing, std::ios::out | std::ios::binary);
        ofs << "{\"sentinel\": true}\n";
    }

    // 1. prepare() refuses pre-existing file and leaves it untouched.
    core::TimingWitness w1;
    std::string err;
    CHECK(!w1.prepare(existing.u8string(), err));
    CHECK(!w1.enabled());
    CHECK(err.find("refuses to overwrite") != std::string::npos);
    CHECK(readFile(existing) == "{\"sentinel\": true}\n");

    // 2. prepare() rejects non-existent parent directory.
    core::TimingWitness w2;
    err.clear();
    CHECK(!w2.prepare((dir / "does_not_exist" / "out.json").u8string(), err));
    CHECK(!w2.enabled());

    // 3. prepare() accepts fresh path without creating the target yet.
    const auto fresh = dir / "witness.json";
    core::TimingWitness w3;
    err.clear();
    CHECK(w3.prepare(fresh.u8string(), err));
    CHECK(w3.enabled());
    CHECK(!std::filesystem::exists(fresh));

    // Configure FAST Hand V2 snapshot and commit atomically.
    core::WitnessConfigSnapshot cfg;
    cfg.requested_seconds = 55;
    cfg.frame_policy      = "latest-only";
    cfg.os_mode           = "log";
    cfg.filter_mode       = "dsp";
    cfg.hand_enabled      = true;
    cfg.gaze_enabled      = false;
    w3.setConfig(cfg);

    core::WitnessCameraSnapshot cam;
    cam.from_file          = false;
    cam.negotiated_valid   = true;
    cam.effective_valid    = true;
    cam.advisory_valid     = true;
    cam.index              = 0;
    cam.requested_backend  = "MSMF";
    cam.negotiated_backend = "MSMF";
    cam.fourcc             = "MJPG";
    cam.width              = 1280;
    cam.height             = 720;
    cam.requested_fps      = 60.0;
    cam.reported_fps       = 60.0;
    cam.effective_fps      = 59.8;
    cam.luma_mean          = 120.5;
    cam.noise_sigma        = 2.1;
    cam.auto_exposure      = std::numeric_limits<double>::quiet_NaN(); // must serialize as null, never NaN
    w3.setCamera(cam);
    w3.shutdown().recordPreReadyFailure(core::ShutdownReason::InitFailed);
    w3.setExitCode(1);

    CHECK(w3.writeFinalAtomic(err));
    CHECK(std::filesystem::exists(fresh));

    // Ensure no leftover .tmp.* or .probe.* files remain in dir.
    size_t file_count = 0;
    for (const auto& entry : std::filesystem::directory_iterator(dir)) {
        const auto name = entry.path().filename().string();
        CHECK(name.find(".tmp.") == std::string::npos);
        CHECK(name.find(".probe.") == std::string::npos);
        ++file_count;
    }
    CHECK(file_count == 2); // existing.json + witness.json

    const std::string json = readFile(fresh);
    CHECK(json.find("\"schema_version\": \"core_engine_timing_witness_v1\"") != std::string::npos);
    CHECK(json.find("\"requested_backend\": \"msmf\"") != std::string::npos);
    CHECK(json.find("\"negotiated_backend\": \"msmf\"") != std::string::npos);
    CHECK(json.find("\"hand_enabled\": true") != std::string::npos);
    CHECK(json.find("\"gaze_enabled\": false") != std::string::npos);
    CHECK(json.find("\"auto_exposure\": null") != std::string::npos);
    CHECK(json.find("NaN") == std::string::npos);
    CHECK(json.find("nan") == std::string::npos);

    // 4. Attempting to commit again onto the now-existing destination fails without overwriting.
    err.clear();
    CHECK(!w3.writeFinalAtomic(err));
    CHECK(readFile(fresh) == json);

    std::error_code ec;
    std::filesystem::remove_all(dir, ec);
}

void testShutdownFailClosedAndPostTeardownCoexistence() {
    // Case A: non-timer signal BEFORE timer expiry strictly outranks DurationElapsed.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::SignalInterrupt, 1000, core::SignalSubtype::CtrlC);
        CHECK(!st.tryLatchDurationElapsed(2000));
        st.enterTeardown(2010);
        CHECK(st.primaryReason() == core::ShutdownReason::SignalInterrupt);
        CHECK(st.signalSubtype() == core::SignalSubtype::CtrlC);
        const auto obs = st.observedSignalsSorted();
        CHECK(obs.size() == 2);
        CHECK(obs[0].reason == core::ShutdownReason::SignalInterrupt && obs[0].qpc_ticks == 1000);
        CHECK(obs[1].reason == core::ShutdownReason::DurationElapsed && obs[1].qpc_ticks == 2000);
    }

    // Case B: non-timer stop racing AFTER tryLatchDurationElapsed but <= g_run_false_qpc supersedes DurationElapsed.
    {
        core::ShutdownTracker st;
        CHECK(st.tryLatchDurationElapsed(5000));
        st.recordStop(core::ShutdownReason::HotkeyF9, 5005);
        st.enterTeardown(5010);
        CHECK(st.primaryReason() == core::ShutdownReason::HotkeyF9);
        const auto obs = st.observedSignalsSorted();
        CHECK(obs.size() == 2);
        CHECK(obs[0].reason == core::ShutdownReason::DurationElapsed);
        CHECK(obs[1].reason == core::ShutdownReason::HotkeyF9);
    }

    // Case C: non-timer stop arriving at EXACTLY g_run_false_qpc supersedes DurationElapsed (fail-closed <=).
    {
        core::ShutdownTracker st;
        CHECK(st.tryLatchDurationElapsed(5000));
        st.enterTeardown(5010);
        st.recordStop(core::ShutdownReason::SourceLost, 5010);
        CHECK(st.primaryReason() == core::ShutdownReason::SourceLost);
    }

    // Case D: signal arriving STRICTLY AFTER g_run_false_qpc during teardown does NOT override DurationElapsed,
    //         and IS preserved in observed_stop_signals[] + signal_subtype.
    {
        core::ShutdownTracker st;
        CHECK(st.tryLatchDurationElapsed(5000));
        st.enterTeardown(5010);
        st.recordStop(core::ShutdownReason::SignalInterrupt, 5050, core::SignalSubtype::SigTerm);
        CHECK(st.primaryReason() == core::ShutdownReason::DurationElapsed);
        CHECK(st.signalSubtype() == core::SignalSubtype::SigTerm);
        const auto obs = st.observedSignalsSorted();
        CHECK(obs.size() == 2);
        CHECK(obs[0].reason == core::ShutdownReason::DurationElapsed && obs[0].qpc_ticks == 5000);
        CHECK(obs[1].reason == core::ShutdownReason::SignalInterrupt && obs[1].qpc_ticks == 5050);
    }

    // Case E: pre-ready interrupt promotes to InterruptedBeforeReady while keeping SignalInterrupt subtype witnessed.
    {
        core::ShutdownTracker st;
        st.recordStop(core::ShutdownReason::SignalInterrupt, 3000, core::SignalSubtype::CtrlBreak);
        st.recordPreReadyFailure(core::ShutdownReason::InterruptedBeforeReady, 3050);
        CHECK(st.primaryReason() == core::ShutdownReason::InterruptedBeforeReady);
        CHECK(st.signalSubtype() == core::SignalSubtype::CtrlBreak);
        const auto obs = st.observedSignalsSorted();
        CHECK(obs.size() == 2);
        CHECK(obs[0].reason == core::ShutdownReason::SignalInterrupt);
        CHECK(obs[1].reason == core::ShutdownReason::InterruptedBeforeReady);
    }
}

void testConcurrentCompetingStopsStress() {
    const core::ShutdownReason rivals[] = {
        core::ShutdownReason::SignalInterrupt,
        core::ShutdownReason::HotkeyF9,
        core::ShutdownReason::TrayExit,
        core::ShutdownReason::PreviewQuit,
        core::ShutdownReason::SourceLost,
        core::ShutdownReason::FrameFormatChanged,
    };

    for (int iter = 0; iter < 60; ++iter) {
        core::ShutdownTracker st;
        const core::ShutdownReason rival = rivals[size_t(iter) % (sizeof(rivals) / sizeof(rivals[0]))];
        std::atomic<bool> go{false};
        int64_t rival_qpc = 0;
        int64_t g_false_qpc = 0;

        std::thread t_rival([&]() {
            while (!go.load(std::memory_order_acquire)) {}
            rival_qpc = core::queryQpcTicks();
            st.recordStop(rival, rival_qpc,
                          rival == core::ShutdownReason::SignalInterrupt ? core::SignalSubtype::SigInt
                                                                         : core::SignalSubtype::None);
        });

        std::thread t_timer([&]() {
            while (!go.load(std::memory_order_acquire)) {}
            const int64_t stop_qpc = core::queryQpcTicks();
            st.tryLatchDurationElapsed(stop_qpc);
            g_false_qpc = core::queryQpcTicks();
            st.enterTeardown(g_false_qpc);
        });

        go.store(true, std::memory_order_release);
        t_rival.join();
        t_timer.join();

        const core::ShutdownReason primary = st.primaryReason();
        CHECK(primary == rival || primary == core::ShutdownReason::DurationElapsed);
        // Fail-closed invariant: if the rival fired at or before g_run_false_qpc, DurationElapsed MUST NOT win.
        if (rival_qpc <= g_false_qpc) {
            CHECK(primary == rival);
        }
        const auto obs = st.observedSignalsSorted();
        CHECK(obs.size() == 2);
        CHECK(obs[0].qpc_ticks <= obs[1].qpc_ticks);
    }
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

    // 2. Capture reads: frame 0 enqueued, frame 1 enqueued.
    bool first_local = false;
    const auto t_cap0 = core::Clock::now();
    w.recordCaptureRead(0, t_cap0, first_local);
    w.recordCaptureEnqueue(0, t_cap0);
    w.recordResultSubmit(0, core::steadyRelSeconds(t_cap0, p_t0), false);

    std::this_thread::sleep_for(std::chrono::milliseconds(5));

    // 3. MID anchor.
    const auto a_mid = w.emitAnchor("mid", 1, 1, false);

    std::this_thread::sleep_for(std::chrono::milliseconds(2));

    // 4. Native timer expiry and teardown entry.
    const int64_t stop_qpc = w.recordTimerStop(core::Clock::now());
    CHECK(w.shutdown().tryLatchDurationElapsed(stop_qpc));
    const int64_t g_false = w.recordGRunFalse();
    w.shutdown().enterTeardown(g_false);

    // 5. Late in-flight capture read AFTER timer_stop (before th_cap.join()):
    //    frame 1 enqueued, then frame 2 read and skipped -> final_capture.id=2, final_enqueued_capture.id=1.
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
    const auto t_cap1 = core::Clock::now();
    w.recordCaptureRead(1, t_cap1, first_local);
    w.recordCaptureEnqueue(1, t_cap1);
    const auto t_cap2 = core::Clock::now();
    w.recordCaptureRead(2, t_cap2, first_local);
    // (frame 2 skipped -> no recordCaptureEnqueue!)

    w.recordCapJoin();
    w.recordAiJoin();

    // 6. Drained result for frame 1 submitted during teardown drain.
    w.recordResultSubmit(1, core::steadyRelSeconds(t_cap1, p_t0), true);
    w.recordDrainComplete();
    w.recordOsStop();

    // 7. END anchor after os->stop().
    const auto a_end = w.emitAnchor("end", 3, 2, false);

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

    // Verify anchor order, live-line parity, and internal QPC/steady unity (<= 0.05 ms).
    CHECK(w.anchors().size() == 3);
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

    // Internal residual check on anchors when running on 10 MHz Win32 QPC.
    if (w.steadyIsExact10MhzQpc()) {
        const int64_t p_t0_qpc = core::qpcTicksForSteady(p_t0, true);
        for (const auto& a : w.anchors()) {
            const double qpc_rel = core::qpcDeltaSeconds(a.qpc_ticks - p_t0_qpc, w.qpcFrequencyHz());
            CHECK(std::fabs(a.steady_rel_s - qpc_rel) <= 50e-6);
        }
    }

    CHECK(w.writeFinalAtomic(err));
    CHECK(readFile(out) == json);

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
    w.setCamera(cam);
    w.shutdown().recordPreReadyFailure(core::ShutdownReason::InitFailed);
    w.setExitCode(2);

    const std::string json = w.serializeJson();
    CHECK(json.find("\"negotiated_backend\": \"ffmpeg\\\"\\\\\\n\\t\"") != std::string::npos);
    CHECK(json.find("\"index\": null") != std::string::npos);
    CHECK(json.find("\"effective_fps\": null") != std::string::npos);
    CHECK(json.find("\"t_start_qpc\": null") != std::string::npos);
    CHECK(json.find("\"first_capture\": null") != std::string::npos);
    CHECK(json.find("\"final_result_submit\": null") != std::string::npos);
    CHECK(json.find("\"queue_drain\": null") != std::string::npos);
    CHECK(json.find("\"anchors\": []") != std::string::npos);
}

} // namespace

int main() {
    testEnumStringsAndSchema();
    testRefuseOverwriteAndAtomicCommit();
    testShutdownFailClosedAndPostTeardownCoexistence();
    testConcurrentCompetingStopsStress();
    testEnclosingAnchorsLateCaptureAndSkippedDivergence();
    testJsonStringEscapingAndPreReadyNulls();

    if (g_failed != 0) {
        std::fprintf(stderr, "timing_witness_tests: %d assertion(s) FAILED\n", g_failed);
        return 1;
    }
    std::printf("timing_witness_tests: ALL PASSED\n");
    return 0;
}
