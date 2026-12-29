// ============================================================================
//  GradProject - C++ core engine ("Traffic Cop", Engineer 1)
//
//  Whole chain in one program:
//
//   webcam -> [capture thread] -> lock-free queue -> [AI thread] -> results -> [main thread]
//                                                          |                      |
//     BGR -> mirror + RGB ONCE, into a pre-allocated slot   |                      +-- 1-Euro filter
//                                                          |                      +-- OS integration (Eng 5): screen map, gestures, mouse, tray
//     AI thread (the only one that touches Python + GIL):   |                      +-- OS output (log, or real mouse)
//       MediaPipe face landmarks  (Python, returns raw points)
//       MediaPipe hand landmarks  (Python, returns raw points)
//       gaze math + 3 models      (native C++: wink classifier + pitch/yaw regressors = Treelite-compiled .dll files)
//       hand features + gesture forest + vote + dropout grace  (native C++, forest = Treelite-compiled C)
//
//  Rules
//   * Pixels are written once (capture thread) and read in place (AI thread): no copies between
//     threads, no per-frame allocation, memory bounded by --pool.
//   * Mirror + BGR->RGB happen exactly once, here. Python never flips or converts.
//   * A Python exception never reaches the loop: that call becomes "nothing detected".
//   * Capture never blocks. If the AI is slower than the camera, stale frames are skipped (counted).
//   * Idle threads sleep on a semaphore: no spin-waiting, no wasted heat.
//   * The real mouse is NEVER touched unless started with --control (or --os win32).
// ============================================================================
#include "py_bridge.hpp"          // pybind11 first (Python.h must precede system headers)

#include <opencv2/core.hpp>
#include <opencv2/highgui.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/videoio.hpp>

#include <blockingconcurrentqueue.h>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cmath>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include "build_paths.hpp"
#include "dsp_adapter.hpp"
#include "forest.hpp"
#include "tl_model.hpp"
#include "frame_clock.hpp"
#include "frame_pool.hpp"
#include "gaze_math.hpp"
#include "hand_math.hpp"
#include "hand7_dll_model.hpp"
#include "os_bridge.hpp"
#include "timing_witness.hpp"
#include "tracking_types.hpp"

using namespace std::chrono_literals;
using core::Clock;

namespace {

std::atomic<bool> g_run{true};

void recordSignalShutdownAndStop(core::SignalSubtype subtype) noexcept {
    (void)core::processSignalBridge().recordSignalAndStop(g_run, subtype);
}

void onSignal(int sig) {
    recordSignalShutdownAndStop(sig == SIGTERM ? core::SignalSubtype::SigTerm : core::SignalSubtype::SigInt);
}

#ifdef _WIN32
std::atomic<bool> g_teardown_done{false};

// Closing the console window, logging off or shutting down must still release a held mouse button:
// ask the main loop to stop and give it up to 4 s (Windows kills the process after ~5 s).
BOOL WINAPI consoleHandler(DWORD type) {
    switch (type) {
        case CTRL_C_EVENT:
            recordSignalShutdownAndStop(core::SignalSubtype::CtrlC);
            return TRUE;
        case CTRL_BREAK_EVENT:
            recordSignalShutdownAndStop(core::SignalSubtype::CtrlBreak);
            return TRUE;
        case CTRL_CLOSE_EVENT:
            recordSignalShutdownAndStop(core::SignalSubtype::CtrlClose);
            for (int i = 0; i < 40 && !g_teardown_done.load(); ++i) Sleep(100);
            return TRUE;
        case CTRL_LOGOFF_EVENT:
            recordSignalShutdownAndStop(core::SignalSubtype::CtrlLogoff);
            for (int i = 0; i < 40 && !g_teardown_done.load(); ++i) Sleep(100);
            return TRUE;
        case CTRL_SHUTDOWN_EVENT:
            recordSignalShutdownAndStop(core::SignalSubtype::CtrlShutdown);
            for (int i = 0; i < 40 && !g_teardown_done.load(); ++i) Sleep(100);
            return TRUE;
        default:
            return FALSE;
    }
}

// Windows 10/11 may move a process that is not in the foreground onto efficiency cores / low clocks (EcoQoS).
// This engine is latency-critical while another window has the focus, so opt out of that throttling.
void disablePowerThrottling() {
#ifdef PROCESS_POWER_THROTTLING_CURRENT_VERSION
    PROCESS_POWER_THROTTLING_STATE st = {};
    st.Version = PROCESS_POWER_THROTTLING_CURRENT_VERSION;
    st.ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED;
    st.StateMask = 0;                                   // 0 = "do not throttle"
    SetProcessInformation(GetCurrentProcess(), ProcessPowerThrottling, &st, sizeof(st));   // best effort
#endif
}

std::wstring utf8ToWide(const std::string& s) {
    if (s.empty()) return std::wstring();
    const int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), int(s.size()), nullptr, 0);
    std::wstring w(size_t(n), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.data(), int(s.size()), &w[0], n);
    return w;
}
#endif

// ---------------------------------------------------------------- config ----
struct Config {
    int         camera_index = 0;
    std::string camera_backend = "auto";    // auto | dshow | msmf (Windows capture backend preference)
    std::string video_path;                 // read a file instead of a webcam (repeatable tests)
    int         width  = 640;
    int         height = 480;
    double      fps    = 60.0;
    int         pool_size = 8;              // frames in flight (memory bound = pool * W*H*3)
    bool        latest_only = true;         // AI skips stale frames; --process-all disables
    int         seconds = 0;                // 0 = until Ctrl+C / 'q'
    bool        use_gaze = true;
    bool        use_hand = true;
    int         hand_roi = 0;               // 0 = off. N = feed the hand model an NxN crop (experimental)
    bool        preview = false;            // debug window drawn by the AI thread
    std::string target_zone;                // optional preview overlay: left | center | right (empty = none)
    std::string ai_root = core::paths::kAiPipelineDir;
    std::string site    = core::paths::kPySiteDir;
    std::string gaze_models;                // folder with gesture_model.dll, gaze_pitch.dll, gaze_yaw.dll (default <ai-root>/gaze_intent/models)
    std::string selftest_hand;              // same, hand forest
    std::string hand_forest = "auto";       // auto | treelite | sklearn
    std::string hand_model;                 // explicit hand .pkl (scikit-learn backend); default assets/hand_gesture_rf.pkl
    bool        hand7 = true;               // product default: 7-class DLL backend (C10); --hand-model-backend three-class or --hand-model FILE turns it off
    std::string hand7_dll;                  // optional explicit path to the 7-class DLL (default C10, or saved [hand7] dll_path)
    bool        hand7_seven_class = true;   // emit encoded wire states 0 / 100+class (OS7 default)
    double      hand7_enter_threshold = 0.85; // single-user derived: C10 replay plateau 0.70-0.94 (design §28)
    double      hand7_stay_threshold = 0.55;  // single-user derived from C10 guided replay
    bool        hand7_stay_enabled = true;    // hysteresis stay ON by default (also enabled implicitly in seven_class)
    int         hand7_debounce = 5;
    bool        check = false;              // --check: diagnose the environment, then exit
    std::string os      = "log";            // log (dry run) | win32 (real mouse)
    bool        start_active = false;       // the OS stage starts paused unless --start-active
    bool        use_filter = true;          // --no-filter
    std::string filter  = "auto";           // auto | dsp (Eng 4) | builtin
    std::vector<double> hand_filter, gaze_filter;   // optional "min_cutoff,beta,d_cutoff" overrides (Hz, -, Hz)
    std::string gaze_diag_log;                      // optional per-frame gaze diagnostic CSV (--gaze-diag-log FILE.csv)
    std::string blink_diag_log;                     // optional per-frame blink diagnostic CSV (--blink-diag-log FILE.csv)
    std::string blink_mode = "hybrid";              // hybrid | adaptive_ml (blink_adaptive_et.dll) | legacy (gesture_model.dll)
    std::string dsp_record_dir;             // opt-in numerical diagnostics; empty = no recorder
    std::string timing_witness;             // opt-in v1.1 timing witness JSON (--timing-witness FILE.json); empty = OFF
    core::HandParams   hand;
};

struct Stats {
    std::atomic<uint64_t> captured{0}, evicted{0}, skipped{0}, stale{0}, processed{0};
    std::atomic<uint64_t> py_errors{0};
    std::atomic<uint64_t> latency_us_sum{0}, latency_us_max{0};
    std::atomic<uint64_t> gaze_us_sum{0}, hand_us_sum{0};
};

struct Pipeline {
    Pipeline(const Config& c, cv::Size frame_size)
        : cfg(c), pool(size_t(c.pool_size), frame_size),
          queue(size_t(c.pool_size)), results(256) {}

    Config cfg;
    core::FramePool pool;
    moodycamel::BlockingConcurrentQueue<core::Packet>         queue;
    moodycamel::BlockingConcurrentQueue<core::TrackingResult> results;
    Stats stats;
    Clock::time_point t0 = Clock::now();
    std::atomic<bool> ai_ready{false}, ai_failed{false}, ai_done{false}, capture_done{false}, source_lost{false}, frame_format_changed{false}, teardown_initiated{false};
    // Fail-closed hand model: the AI stage keeps running with a DisabledHandModel
    // (cursor from hand landmarks, state 0 = no gesture). Written before ai_ready.
    std::atomic<bool> hand_model_unavailable{false};
    std::string hand_model_error;
    core::TimingWitness* timing_witness = nullptr;
};

inline double usBetween(Clock::time_point a, Clock::time_point b) {
    return double(std::chrono::duration_cast<std::chrono::microseconds>(b - a).count());
}

// ------------------------------------------------------- readable errors ----
// Python errors arrive with a long traceback tail ("At: ..."); show the message, then a fix hint.
std::string shortErr(const char* what) {
    std::string m = what ? what : "";
    const size_t at = m.find("\n\nAt:");
    if (at != std::string::npos) m.resize(at);
    while (!m.empty() && (m.back() == '\n' || m.back() == ' ')) m.pop_back();
    return m;
}

std::string hintFor(const std::string& err, const std::string& site) {
    const size_t k = err.find("No module named '");
    if (k != std::string::npos) {
        const size_t b = k + 17, e = err.find('\'', b);
        std::string mod = err.substr(b, e == std::string::npos ? std::string::npos : e - b);
        if (mod == "landmark_extractors")
            return "ai_pipeline/bridge/landmark_extractors.py was not found: check --ai-root (it must contain bridge/ and gaze_intent/)";
        std::string pkg = mod;
        if (mod == "cv2") pkg = "opencv-python";
        else if (mod == "sklearn") pkg = "scikit-learn";
        return "install it into the venv the engine was configured with:  python -m pip install " + pkg +
               "   (the engine looks in: " + site + ")";
    }
    if (err.find("Access is denied") != std::string::npos || err.find("Access denied") != std::string::npos)
        return "Windows refused to read a Python file (typical for a Microsoft Store Python, or an antivirus). Install Python 3.11 "
               "from python.org for your user, delete .venv and out\\, run setup.bat, then configure and build again "
               "(see SETUP_AND_RUN_GUIDE.md, 'Access is denied')";
    if (err.find("DLL load failed") != std::string::npos)
        return "install the Microsoft Visual C++ Redistributable 2015-2022 (x64), then retry";
    if (err.find("model missing") != std::string::npos || err.find(".task") != std::string::npos)
        return "the MediaPipe model file is missing: put face_landmarker.task / hand_landmarker.task into the repo's assets/ folder";
    if (err.find("gaze model") != std::string::npos)
        return "the three gaze models (gesture_model.dll, gaze_pitch.dll, gaze_yaw.dll) must be in <ai-root>/gaze_intent/models, "
               "or pass --gaze-models DIR";
    if (err.find("hand7") != std::string::npos || err.find("hand_gesture_7class") != std::string::npos)
        return "the 7-class hand gesture model (assets/hand7/hand_gesture_7class_c10.dll) is missing or invalid; "
               "reinstall HandEye or pass --hand7-dll FILE (gesture actions stay off until it loads)";
    if (err.find("hand_gesture_rf.pkl") != std::string::npos || err.find("hand model") != std::string::npos)
        return "hand_gesture_rf.pkl is expected in the repo's assets/ folder (or pass --hand-model FILE); "
               "without it the three-class fallback is only a rough geometric guess";
    return std::string();
}

// ---------------------------------------------------------- gaze models ----
// Eng 3's Treelite models, loaded from their .dll files (no Python involved). `adaptive` stays null unless
// --blink-mode adaptive_ml asked for it and it loaded; adaptive_error says why it did not.
struct GazeModels {
    std::unique_ptr<core::TlForest> wink;
    std::unique_ptr<core::TlRegressor> pitch, yaw;
    std::unique_ptr<core::TlAdaptiveBlink> adaptive;
    std::string adaptive_error;
};

core::BlinkMode blinkModeOf(const Config& cfg) {
    if (cfg.blink_mode == "legacy")      return core::BlinkMode::LegacyForest;
    if (cfg.blink_mode == "adaptive_ml") return core::BlinkMode::AdaptiveMl;
    return core::BlinkMode::Hybrid;
}

GazeModels makeGazeModels(const Config& cfg) {
    const std::string dir = cfg.gaze_models.empty() ? cfg.ai_root + "/gaze_intent/models" : cfg.gaze_models;
    GazeModels m;
    m.wink.reset(new core::TlForest(dir + "/gesture_model.dll"));
    m.pitch.reset(new core::TlRegressor(dir + "/gaze_pitch.dll"));
    m.yaw.reset(new core::TlRegressor(dir + "/gaze_yaw.dll"));
    if (cfg.blink_mode == "adaptive_ml") {
        // Not fatal: without this one model the engine still blinks, with the hybrid detector.
        try {
            m.adaptive.reset(new core::TlAdaptiveBlink(dir + "/" + core::TlAdaptiveBlink::kFileName));
        } catch (const std::exception& e) { m.adaptive_error = e.what(); }
    }
    return m;
}

// ----------------------------------------------------------- hand model ----
// Saved [hand7] dll_path from the user's os_integration.ini (S5 selectable by
// setting). Empty when the file or key is missing; never throws.
std::string savedHand7DllPath() {
#ifdef CORE_HAVE_OS_INTEGRATION
    try {
        const osi::SettingsLoadResult loaded = osi::load_settings_file(core::default_settings_path());
        return loaded.settings.gestures.hand7.dll_path;
    } catch (...) {
    }
#endif
    return {};
}

// Command line --hand7-dll > saved [hand7] dll_path > pinned C10 default.
// Relative paths are resolved against the repo / install root (<ai-root>/..).
// The packaged C10 is SHA-256 enforced by packaging; a missing or invalid DLL
// fails closed in aiBody (gesture actions off, cursor movement continues).
std::string resolveHand7Dll(const Config& cfg) {
    std::string dll = cfg.hand7_dll.empty() ? savedHand7DllPath() : cfg.hand7_dll;
    if (dll.empty()) dll = "assets/hand7/hand_gesture_7class_c10.dll";
    const bool absolute = (dll.size() > 1 && dll[1] == ':') || dll[0] == '/' || dll[0] == '\\';
    if (!absolute) dll = cfg.ai_root + "/../" + dll;
    return dll;
}

// Must be called with the GIL held (the scikit-learn backend uses Python).
// Default: 7-class C10 DLL with seven_class hysteresis (0.85 enter / 0.55 stay, N=5).
// Explicit three_class (--hand-model-backend three-class / --hand-model FILE):
// "auto": --hand-model FILE (scikit-learn) > the compiled forest > scikit-learn on assets/hand_gesture_rf.pkl >
//         the rough geometric fallback (what hand_tracker.py does when the pkl does not exist).
std::unique_ptr<core::IHandModel> makeHandModel(const Config& cfg) {
    if (cfg.hand7) {
        const std::string dll = resolveHand7Dll(cfg);
        core::Hand7Policy::Config pc;
        pc.enter_threshold = cfg.hand7_seven_class ? cfg.hand7_enter_threshold : core::Hand7Policy::kThreshold;
        pc.debounce = cfg.hand7_debounce;
        // seven_class keeps hysteresis ON (stay 0.55) per the C10 replay sweep.
        pc.stay_enabled = cfg.hand7_stay_enabled || cfg.hand7_seven_class;
        pc.stay_threshold = cfg.hand7_stay_threshold;
        pc.seven_class = cfg.hand7_seven_class;
        return std::unique_ptr<core::IHandModel>(new core::Hand7DllModel(dll, pc));
    }
    const bool explicit_pkl = !cfg.hand_model.empty();
#ifdef CORE_HAVE_HAND_FOREST
    if (!explicit_pkl && cfg.hand_forest != "sklearn") return std::unique_ptr<core::IHandModel>(new core::TreeliteHandModel());
#else
    if (cfg.hand_forest == "treelite")
        throw std::runtime_error("this build has no compiled hand forest: run tools/export_forests.py, "
                                 "then delete the build folder and re-configure");
#endif
    const std::string pkl = explicit_pkl ? cfg.hand_model : cfg.ai_root + "/../assets/hand_gesture_rf.pkl";
    if (!std::ifstream(pkl)) {
        if (cfg.hand_forest == "auto" && !explicit_pkl) {
            std::fprintf(stderr, "[warning] hand_gesture_rf.pkl not found (%s) -> rough geometric fallback with "
                                 "untested thresholds. Train the hand model first.\n", pkl.c_str());
            return std::unique_ptr<core::IHandModel>(new core::GeometricHandModel(cfg.hand));
        }
        throw std::runtime_error("hand model file not found: " + pkl);
    }
    std::unique_ptr<core::PySklearnHandModel> m(new core::PySklearnHandModel());
    m->load(pkl);
    return std::unique_ptr<core::IHandModel>(m.release());
}

// Compares the active hand model with scikit-learn's own answers (hand_forest/parity_cases.csv):
// rows are "f0..f23,class,confidence". The class must match exactly, the confidence within 1e-9.
int runHandSelfTest(const Config& cfg_in) {
    // parity_cases.csv is the compiled 3-class hand forest: this self-test always
    // exercises the explicit three_class backend, independent of the seven-class default.
    Config cfg = cfg_in;
    cfg.hand7 = false;
    cfg.hand7_seven_class = false;
    std::ifstream in(cfg.selftest_hand);
    if (!in) { std::fprintf(stderr, "Cannot open %s\n", cfg.selftest_hand.c_str()); return 1; }
    std::unique_ptr<core::IHandModel> model;
    try { model = makeHandModel(cfg); }
    catch (const std::exception& e) { std::fprintf(stderr, "[FATAL] %s\n", shortErr(e.what()).c_str()); return 2; }

    size_t n = 0, ok = 0;
    std::string line;
    while (std::getline(in, line)) {
        if (line.empty() || line[0] == '#') continue;
        std::stringstream ss(line);
        std::string tok;
        double f[core::kHandFeatures];
        int i = 0, label = -1;
        double conf = 0.0;
        while (std::getline(ss, tok, ',')) {
            if (i < core::kHandFeatures) f[i] = double(std::strtof(tok.c_str(), nullptr));   // the file holds float32 values
            else if (i == core::kHandFeatures) label = std::atoi(tok.c_str());
            else if (i == core::kHandFeatures + 1) conf = std::strtod(tok.c_str(), nullptr);
            ++i;
        }
        if (i != core::kHandFeatures + 2) continue;
        ++n;
        int got = -1;
        double gc = 0.0;
        model->classify(f, got, gc);
        if (got == label && std::fabs(gc - conf) <= 1e-9) ++ok;
        else if (n - ok <= 5) std::printf("  mismatch on row %zu: scikit-learn=%d (%.12g) model=%d (%.12g)\n", n, label, conf, got, gc);
    }
    std::printf("hand model self-test [%s]: %zu/%zu predictions match scikit-learn %s\n",
                model->name(), ok, n, (n > 0 && ok == n) ? "(PASS)" : "(FAIL)");
    if (auto* sk = dynamic_cast<core::PySklearnHandModel*>(model.get())) sk->shutdown();
    model.reset();
    return (n > 0 && ok == n) ? 0 : 3;
}

// ---------------------------------------------------------- capture thread --
void captureThread(cv::VideoCapture& cap, Pipeline& P, bool paced, double fps) {
#ifdef _WIN32
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_ABOVE_NORMAL);
#endif
    cv::Mat frame, mirrored;                         // reused every iteration: no reallocation
    uint64_t id = 0;
    bool witness_first_recorded = false;
    auto next_tick = Clock::now();
    const auto period = std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(1.0 / fps));

    while (g_run.load(std::memory_order_relaxed)) {
        if (!cap.read(frame) || frame.empty()) {               // end of the video file, or the camera is gone
            if (!paced && core::notifyCaptureFault(
                              P.timing_witness, g_run, core::ShutdownReason::SourceLost, P.source_lost)) {
                std::fprintf(stderr, "[capture] the camera stopped delivering frames (unplugged, taken by another "
                                     "program, or the PC went to sleep). Shutting down cleanly.\n");
            }
            break;
        }
        const auto t_cap = Clock::now();
        if (frame.size() != P.pool.size() || frame.type() != CV_8UC3) {
            if (core::notifyCaptureFault(
                    P.timing_witness, g_run, core::ShutdownReason::FrameFormatChanged, P.frame_format_changed)) {
                std::fprintf(stderr, "[capture] frame size/type changed - stopping\n");
            }
            break;
        }
        const uint64_t read_ordinal = P.stats.captured.fetch_add(1, std::memory_order_relaxed);
        const int64_t t_cap_qpc = P.timing_witness ? P.timing_witness->qpcTicksForCapture(t_cap) : 0;
        if (P.timing_witness) P.timing_witness->recordCaptureRead(read_ordinal, t_cap_qpc, witness_first_recorded);

        uint32_t slot;
        if (!P.pool.acquire(slot)) {
            core::Packet stale;                                // AI is behind: evict the oldest
            if (P.queue.try_dequeue(stale)) {
                P.pool.release(stale.slot);
                P.stats.evicted.fetch_add(1, std::memory_order_relaxed);
            }
            if (!P.pool.acquire(slot)) {                       // AI holds every slot
                P.stats.skipped.fetch_add(1, std::memory_order_relaxed);
                continue;
            }
        }

        // The one and only mirror + colour conversion in the whole system.
        cv::flip(frame, mirrored, 1);
        cv::cvtColor(mirrored, P.pool.mat(slot), cv::COLOR_BGR2RGB);

        const int64_t ts_ms = std::chrono::duration_cast<std::chrono::milliseconds>(t_cap - P.t0).count();
        const uint64_t enq_id = id++;
        if (P.timing_witness) P.timing_witness->recordCaptureEnqueue(enq_id, t_cap_qpc);
        P.queue.enqueue(core::Packet{slot, enq_id, ts_ms, t_cap});

        if (paced) {                                           // video-file mode only
            next_tick += period;
            std::this_thread::sleep_until(next_tick);
        }
    }
    P.capture_done.store(true, std::memory_order_release);
}

// -------------------------------------------------------------- AI thread ---
void drawPreview(const cv::Mat& rgb, const core::TrackingResult& r, cv::Mat& bgr,
                 const std::string& target_zone) {
    cv::cvtColor(rgb, bgr, cv::COLOR_RGB2BGR);

    // Preview-only positioning guide. Normalised coordinates are in the same
    // mirrored frame as the landmarks and the CSV edge-margin measurements.
    if (!target_zone.empty()) {
        const int w = bgr.cols, h = bgr.rows;
        cv::rectangle(bgr, cv::Point(int(0.10 * w), int(0.10 * h)),
                      cv::Point(int(0.90 * w), int(0.90 * h)),
                      cv::Scalar(0, 200, 0), 2);                       // 10% safe frame

        double x0 = 0.10, x1 = 0.90;
        if (target_zone == "left")        x1 = 1.0 / 3.0;
        else if (target_zone == "center") { x0 = 1.0 / 3.0; x1 = 2.0 / 3.0; }
        else if (target_zone == "right")  x0 = 2.0 / 3.0;

        const cv::Point zone_tl(int(x0 * w), int(0.10 * h));
        const cv::Point zone_br(int(x1 * w), int(0.90 * h));
        cv::rectangle(bgr, zone_tl, zone_br, cv::Scalar(0, 255, 255), 3); // selected third
        const char* label = target_zone == "left" ? "TARGET LEFT" :
                            (target_zone == "center" ? "TARGET CENTER" : "TARGET RIGHT");
        cv::putText(bgr, label, cv::Point(zone_tl.x + 6, zone_tl.y + 24),
                    cv::FONT_HERSHEY_SIMPLEX, 0.6, cv::Scalar(0, 255, 255), 2);
    }

    // Actual hand bbox from the current frame's 21 image landmarks (same values as the
    // Python diagnostic CSV). Outline only; drawn before the red fingertip dot.
    if (r.hand.bbox_valid) {
        const int w = bgr.cols, h = bgr.rows;
        const auto px = [w](float v) { return std::clamp(int(v * w), 0, w - 1); };
        const auto py = [h](float v) { return std::clamp(int(v * h), 0, h - 1); };
        const cv::Point tl(px(r.hand.bbox_l), py(r.hand.bbox_t));
        const cv::Point br(px(r.hand.bbox_r), py(r.hand.bbox_b));
        cv::rectangle(bgr, tl, br, cv::Scalar(255, 0, 255), 2, cv::LINE_AA);
        char bb[48];
        std::snprintf(bb, sizeof bb, "bbox cx=%.2f", (r.hand.bbox_l + r.hand.bbox_r) * 0.5f);
        cv::putText(bgr, bb, cv::Point(std::max(0, std::min(tl.x, w - 110)), std::max(tl.y - 6, 14)),
                    cv::FONT_HERSHEY_SIMPLEX, 0.45, cv::Scalar(255, 0, 255), 1, cv::LINE_AA);
    }

    if (r.gaze.state == -1)
        cv::putText(bgr, "GAZE CALIBRATING - keep both eyes open", {10, 54}, cv::FONT_HERSHEY_SIMPLEX, 0.6, {0, 200, 255}, 2);
    if (r.gaze.detected())
        cv::circle(bgr, {int(r.gaze.x * bgr.cols), int(r.gaze.y * bgr.rows)}, 8, {0, 255, 0}, 2);
    if (r.hand.detected())
        cv::circle(bgr, {int(r.hand.x * bgr.cols), int(r.hand.y * bgr.rows)}, 8, {0, 0, 255}, -1);
    char txt[96];
    std::snprintf(txt, sizeof txt, "gaze state %d | hand state %d", r.gaze.state, r.hand.state);
    cv::putText(bgr, txt, {10, 24}, cv::FONT_HERSHEY_SIMPLEX, 0.6, {255, 255, 255}, 2);
    cv::imshow("core_engine preview (q = quit)", bgr);
}

void aiBody(Pipeline& P) {
    const Config& cfg = P.cfg;
    py::gil_scoped_acquire gil;                      // this thread owns Python for its whole life
    core::PyLandmarker face, hand;
    GazeModels gaze_models;
    std::unique_ptr<core::IHandModel> hand_model;

    try {
        core::prependSysPath(cfg.site);
        core::prependSysPath(cfg.ai_root + "/bridge");
        if (cfg.use_gaze) {
            gaze_models = makeGazeModels(cfg);
            face.load("landmark_extractors", "FaceLandmarkExtractor");
        }
        if (cfg.use_hand) {
            try {
                hand_model = makeHandModel(cfg);
            } catch (const std::exception& e) {
                // Fail closed: a missing or invalid 7-class DLL (or any hand model load
                // failure) must not kill tracking. Cursor movement from the hand
                // landmarks continues; every gesture state stays 0 (no actions).
                const std::string msg = shortErr(e.what());
                std::fprintf(stderr, "[FATAL] hand gesture model unavailable: %s\n"
                                     "        gesture actions are DISABLED; cursor movement continues.\n",
                             msg.c_str());
                P.hand_model_error = msg;
                P.hand_model_unavailable.store(true);
                hand_model.reset(new core::DisabledHandModel());
            }
            if (cfg.hand_roi > 0) {                      // a moving crop cannot be tracked between frames: use IMAGE mode
                py::object env = py::module_::import("os").attr("environ");
                if (!env.contains("HAND_RUNNING_MODE")) env["HAND_RUNNING_MODE"] = "IMAGE";
            }
            hand.load("landmark_extractors", "HandLandmarkExtractor");
        }
    } catch (const std::exception& e) {
        const std::string msg = shortErr(e.what());
        std::fprintf(stderr, "[FATAL] could not start the AI stage:\n%s\n", msg.c_str());
        const std::string hint = hintFor(msg, cfg.site);
        if (!hint.empty()) std::fprintf(stderr, "  -> %s\n  (run  core_engine --check  for a full diagnosis)\n", hint.c_str());
        P.ai_failed.store(true);
        return;
    }
    std::string blink_name = cfg.blink_mode;
    if (cfg.use_gaze && cfg.blink_mode == "adaptive_ml" && !gaze_models.adaptive) {
        std::fprintf(stderr, "[warning] adaptive blink model not used: %s\n"
                             "          blinks and winks are detected with the hybrid detector instead\n",
                     gaze_models.adaptive_error.c_str());
        blink_name = "hybrid (adaptive_ml unavailable)";
    } else if (cfg.use_gaze && gaze_models.adaptive) {
        blink_name += std::string(", ") + gaze_models.adaptive->name();
    }
    std::printf("[ai] ready | gaze: %s | hand: %s%s\n",
                cfg.use_gaze ? (std::string("face landmarks + native math, blink = ") + blink_name +
                                ", models = " + gaze_models.wink->name() + " + pitch/yaw").c_str() : "off",
                cfg.use_hand ? (std::string("hand landmarks + native features, model = ") + hand_model->name()).c_str() : "off",
                cfg.hand_roi > 0 ? " | hand ROI crop ON" : "");
    P.ai_ready.store(true);

    core::GazeNative gaze(gaze_models.wink.get(), gaze_models.pitch.get(), gaze_models.yaw.get(), 30, 10,
                          blinkModeOf(cfg), gaze_models.adaptive.get());
    core::HandNative handn(hand_model.get(), cfg.hand);
    const cv::Size fs = P.pool.size();
    const int roi = std::min({cfg.hand_roi, fs.width, fs.height});
    cv::Mat hand_crop, preview_bgr;
    if (roi > 0) hand_crop.create(roi, roi, CV_8UC3);
    bool hand_valid = false;                         // ROI state lives here: the AI thread is its only user
    float last_hx = 0.f, last_hy = 0.f;
    std::vector<float> face_pts, hand_pts;           // reused buffers: no per-frame allocation after warm-up
    face_pts.reserve(size_t(core::GazeNative::kPackedWithBlendshapes) * 3);
    hand_pts.reserve(size_t(core::kHandPacked) * 3);

    std::ofstream gaze_diag_out;
    if (!cfg.gaze_diag_log.empty()) {
        gaze_diag_out.open(cfg.gaze_diag_log, std::ios::out | std::ios::trunc);
        if (!gaze_diag_out.is_open()) {
            std::fprintf(stderr, "[warning] could not open --gaze-diag-log file: %s\n", cfg.gaze_diag_log.c_str());
        } else {
            gaze_diag_out << core::kGazeDiagCsvHeader << '\n';
        }
    }
    const bool log_gaze_diag = gaze_diag_out.is_open();

    std::ofstream blink_diag_out;
    if (!cfg.blink_diag_log.empty()) {
        blink_diag_out.open(cfg.blink_diag_log, std::ios::out | std::ios::trunc);
        if (!blink_diag_out.is_open()) {
            std::fprintf(stderr, "[warning] could not open --blink-diag-log file: %s\n", cfg.blink_diag_log.c_str());
        } else {
            blink_diag_out << core::kBlinkDiagCsvHeader << '\n';
        }
    }
    const bool log_blink_diag = blink_diag_out.is_open();

    int64_t last_ts = -1;
    uint64_t err_printed = 0;
    core::Packet pkt;

    for (;;) {
        if (!P.queue.wait_dequeue_timed(pkt, 5ms)) {          // sleeps while idle
            if (P.capture_done.load(std::memory_order_acquire) && P.queue.size_approx() == 0) break;
            continue;
        }
        if (cfg.latest_only) {                                // jump to the newest queued frame
            core::Packet newer;
            while (P.queue.try_dequeue(newer)) {
                P.pool.release(pkt.slot);
                P.stats.stale.fetch_add(1, std::memory_order_relaxed);
                pkt = newer;
            }
        }

        const core::FrameTimes ft = core::frameTimes(P.t0, pkt.captured_at, last_ts);
        const int64_t ts = ft.ts_ms;                    // MediaPipe VIDEO mode: strictly increasing integer ms
        last_ts = ts;
        const cv::Mat& frame = P.pool.mat(pkt.slot);

        core::TrackingResult r;
        r.frame_id = pkt.frame_id;
        r.ts_ms = ts;
        r.capture_s = ft.capture_s;                     // what the DSP and the OS stage use (exact, not truncated or bumped)
        r.captured_at = pkt.captured_at;

        if (cfg.use_gaze) {
            const auto t_g = Clock::now();
            const int n = face.call(frame, ts, face_pts);
            if (!cfg.dsp_record_dir.empty()) {
                // dsp_filter/evaluation/import_vs_trace.py:103 and evaluate_holds.py:161 strictly assert
                // gaze_landmarks in (-1, 0, 484) without modifying dsp_filter/. Normalize 487 -> 484 here;
                // --blink-diag-log exposes the active payload regime via detector_mode ('hybrid_bs_ear' vs 'hybrid_ear_only').
                r.gaze_landmarks = (n == core::GazeNative::kPackedWithBlendshapes)
                                       ? core::GazeNative::kPacked
                                       : n;
            }
            core::GazeDiagRow diag_row;
            core::BlinkDiagRow blink_row;
            core::GazeDiagRow* diag_ptr = log_gaze_diag ? &diag_row : nullptr;
            core::BlinkDiagRow* blink_ptr = log_blink_diag ? &blink_row : nullptr;
            if (n >= 0) {
                r.gaze = gaze.process(face_pts.data(), n, fs.width, fs.height, diag_ptr, ts, blink_ptr, r.capture_s);
            } else {
                // P0 fix: n == -1 (Python exception) must also reset GazeNative's temporal blink state, matching n == 0.
                gaze.process(nullptr, 0, fs.width, fs.height, diag_ptr, ts, blink_ptr, r.capture_s);
                r.gaze = core::ModuleOut{};
            }
            if (log_gaze_diag) {
                diag_row.frame_id = r.frame_id;
                diag_row.ts_ms = r.ts_ms;
                diag_row.capture_s = r.capture_s;
                gaze_diag_out << core::formatGazeDiagCsvRow(diag_row) << '\n';
            }
            if (log_blink_diag) {
                blink_row.frame_id = r.frame_id;
                blink_row.ts_ms = r.ts_ms;
                blink_row.capture_s = r.capture_s;
                blink_diag_out << core::formatBlinkDiagCsvRow(blink_row) << '\n';
            }
            r.gaze_ms = usBetween(t_g, Clock::now()) / 1000.0;
        }
        if (cfg.use_hand) {
            const auto t_h = Clock::now();
            int n;
            if (roi > 0 && hand_valid) {
                // Crop an roi x roi window centred on the last known pointer, clamped to the frame,
                // then map the landmarks back to full-frame normalised coordinates.
                const int x0 = std::clamp(int(last_hx * fs.width)  - roi / 2, 0, fs.width  - roi);
                const int y0 = std::clamp(int(last_hy * fs.height) - roi / 2, 0, fs.height - roi);
                frame(cv::Rect(x0, y0, roi, roi)).copyTo(hand_crop);
                n = hand.call(hand_crop, ts, hand_pts);
                for (int i = 0; i < std::min(n, core::kHandPoints); ++i) {          // image landmarks only; world ones are metric
                    hand_pts[3 * i]     = (x0 + hand_pts[3 * i]     * roi) / float(fs.width);
                    hand_pts[3 * i + 1] = (y0 + hand_pts[3 * i + 1] * roi) / float(fs.height);
                }
            } else {
                n = hand.call(frame, ts, hand_pts);
            }
            core::ModuleOut hand_failed;                     // the Python call raised: no output, and say so
            if (!cfg.dsp_record_dir.empty()) r.hand_landmarks = n;
            hand_failed.tracking_state = core::TrackingState::Lost;
            r.hand = (n >= 0) ? handn.process(hand_pts.data(), n) : hand_failed;
            if (cfg.hand7_seven_class && n >= 0) {
                if (auto* h7 = dynamic_cast<core::Hand7DllModel*>(hand_model.get()))
                    r.hand.state = h7->lastStableClass();   // encoded 0 or 100+class, FramePayload unchanged
            }

            // Preview-only: derive the same normalised bbox the Python diagnostic writes,
            // straight from THIS frame's 21 image landmarks. No clamping of bad values.
            if (cfg.preview && n == core::kHandPacked) {
                float bx_l = 1.0f, bx_t = 1.0f, bx_r = 0.0f, bx_b = 0.0f;
                bool bbox_ok = true;
                const float eps = 1e-6f;
                for (int i = 0; i < core::kHandPoints; ++i) {
                    const float x = hand_pts[3 * i];
                    const float y = hand_pts[3 * i + 1];
                    if (!std::isfinite(x) || !std::isfinite(y) ||
                        x < -eps || x > 1.0f + eps || y < -eps || y > 1.0f + eps) {
                        bbox_ok = false;
                        break;
                    }
                    bx_l = std::min(bx_l, x);
                    bx_t = std::min(bx_t, y);
                    bx_r = std::max(bx_r, x);
                    bx_b = std::max(bx_b, y);
                }
                if (bbox_ok && bx_r > bx_l && bx_b > bx_t) {
                    r.hand.bbox_l = bx_l; r.hand.bbox_t = bx_t;
                    r.hand.bbox_r = bx_r; r.hand.bbox_b = bx_b;
                    r.hand.bbox_valid = true;
                }
            }

            hand_valid = r.hand.detected();
            if (hand_valid) { last_hx = r.hand.x; last_hy = r.hand.y; }
            r.hand_ms = usBetween(t_h, Clock::now()) / 1000.0;
        }

        if (cfg.preview) {
            drawPreview(frame, r, preview_bgr, cfg.target_zone);
            if ((cv::waitKey(1) & 0xFF) == 'q') g_run.store(false);
        }
        P.pool.release(pkt.slot);                              // slot is reusable immediately

        // Python failures: counted, first few printed, loop keeps going.
        const uint64_t errs = face.errors + hand.errors + (hand_model ? hand_model->errors() : 0);
        P.stats.py_errors.store(errs, std::memory_order_relaxed);
        if (errs > err_printed && err_printed < 5) {
            std::fprintf(stderr, "[ai] python error #%llu: %s\n", (unsigned long long)errs,
                         (hand.errors ? hand.last_error : face.last_error).c_str());
            err_printed = errs;
        }

        const double lat = usBetween(pkt.captured_at, Clock::now());
        P.stats.processed.fetch_add(1, std::memory_order_relaxed);
        P.stats.latency_us_sum.fetch_add(uint64_t(lat), std::memory_order_relaxed);
        P.stats.gaze_us_sum.fetch_add(uint64_t(r.gaze_ms * 1000.0), std::memory_order_relaxed);
        P.stats.hand_us_sum.fetch_add(uint64_t(r.hand_ms * 1000.0), std::memory_order_relaxed);
        uint64_t prev = P.stats.latency_us_max.load(std::memory_order_relaxed);
        while (uint64_t(lat) > prev &&
               !P.stats.latency_us_max.compare_exchange_weak(prev, uint64_t(lat), std::memory_order_relaxed)) {}

        P.results.enqueue(r);
    }

    if (log_gaze_diag) {
        gaze_diag_out.flush();
        gaze_diag_out.close();
    }
    if (log_blink_diag) {
        blink_diag_out.flush();
        blink_diag_out.close();
    }
    if (cfg.preview) cv::destroyAllWindows();
    face.shutdown();                                           // releases MediaPipe resources
    hand.shutdown();
    if (auto* sh = dynamic_cast<core::PySklearnHandModel*>(hand_model.get())) sh->shutdown();
    gaze_models = GazeModels();
    hand_model.reset();
}

void aiThread(Pipeline& P) {
    aiBody(P);
    core::notifyAiThreadCompletion(
        P.timing_witness, P.ai_ready, P.teardown_initiated, g_run,
        P.source_lost, P.frame_format_changed, P.ai_done);
}

// ------------------------------------------------------------------- CLI ----
void usage() {
    std::printf(
"core_engine - camera -> hand/gaze trackers -> filter -> OS output\n\n"
"source:   --camera N | --video FILE | --width W --height H --fps F | --camera-backend auto|dshow|msmf\n"
"loop:     --pool N (frames in flight, default 8) | --process-all | --seconds N | --preview\n"
"          --target-zone left|center|right (preview-only positioning overlay)\n"
"modules:  --no-gaze | --no-hand | --hand-roi N (experimental crop) | --gaze-models DIR (default <ai-root>/gaze_intent/models)\n"
"          --hand-forest auto|treelite|sklearn | --hand-model FILE.pkl (three_class only; default assets/hand_gesture_rf.pkl)\n"
"          --hand-model-backend seven-class|three-class (default seven-class = 7-class C10 DLL; three-class is the dormant legacy path)\n"
"          --hand7-dll FILE.dll (7-class DLL override, e.g. S5; default pinned C10, or [hand7] dll_path in os_integration.ini)\n"
"          --hand7-enter-threshold V --hand7-stay-threshold V --hand7-stay-enabled --hand7-debounce N\n"
"                       (7-class policy; defaults 0.85 / 0.55 / stay on / N=5; --hand7 and --hand7-seven-class are accepted no-ops)\n"
"          --gaze-diag-log FILE.csv (optional per-frame gaze diagnostic CSV; disabled by default)\n"
"          --blink-diag-log FILE.csv (optional per-frame blink v2 diagnostic CSV; disabled by default)\n"
"          --blink-mode hybrid|adaptive_ml|legacy (default hybrid; adaptive_ml uses blink_adaptive_et.dll and falls\n"
"                       back to hybrid when it cannot be loaded; legacy uses gesture_model.dll)\n"
"hand:     --hand-anchor tip|knuckle|mid   (pointer source, margins and calibration: tray app / os_integration.ini)\n"
"filter:   --filter auto|dsp|builtin (auto = Eng 4's dsp_filter when compiled in) | --no-filter\n"
"          --hand-filter MIN,BETA,DCUT[,DZ] | --gaze-filter MIN,BETA,DCUT[,DZ]   (Hz, -, Hz, u/s; 3 values sets DZ=0)\n"
"output:   --os log|win32 (default log = dry run) | --control (same as --os win32) | --start-active\n"
"paths:    --ai-root DIR | --site DIR\n"
"checks:   --check (diagnose Python, packages, models, forest and camera; sends nothing to the OS)\n"
"record:   --dsp-record-dir NEW_DIRECTORY (4096 numerical frames; --filter dsp --os log; exactly one tracker)\n"
"          --timing-witness NEW_FILE.json (opt-in v1.1 QPC timing/lifecycle witness; disabled by default)\n"
"          --selftest-hand-forest hand_forest/parity_cases.csv\n"
"exit codes: 0 ok | 1 bad options / source or filter config | 2 AI stage or Python failed to start | 3 camera lost | 4 recording incomplete | 130 interrupted\n"
"hotkeys (Windows): Ctrl+Alt+P = pause/resume (OS integration), F9 = quit.  Ctrl+C also quits.  Tray icon: Calibrate, Exit.\n");
}

std::string decodeFourcc(double raw_fourcc) {
    const uint32_t code = (std::isfinite(raw_fourcc) && raw_fourcc > 0.0)
                              ? static_cast<uint32_t>(std::llround(raw_fourcc))
                              : 0u;
    if (code == 0u) return "NONE";
    char ch[5] = {
        char(code & 0xFFu),
        char((code >> 8) & 0xFFu),
        char((code >> 16) & 0xFFu),
        char((code >> 24) & 0xFFu),
        '\0'
    };
    for (int i = 0; i < 4; ++i) {
        const unsigned char uc = static_cast<unsigned char>(ch[i]);
        if (uc < 32 || uc > 126) {
            char hex[16];
            std::snprintf(hex, sizeof hex, "0x%08X", code);
            return std::string(hex);
        }
    }
    return std::string(ch);
}

struct CameraNegotiation {
    std::string backend;
    std::string fourcc;
    int width = 0;
    int height = 0;
    double reported_fps = 0.0;
    double auto_exposure = 0.0;
};

struct FrameQuality {
    double mean_luma = 0.0;
    double est_noise_sigma = 0.0;
};

// Pure single-frame startup diagnostic (zero temporal state, zero mutation of tracked frames).
// Uses Immerkaer (1996) 3x3 fast Laplacian noise estimator on grayscale luma.
FrameQuality measureFrameQuality(const cv::Mat& bgr) {
    FrameQuality q;
    if (bgr.empty() || bgr.rows < 3 || bgr.cols < 3) return q;
    cv::Mat gray;
    if (bgr.channels() == 3) {
        cv::cvtColor(bgr, gray, cv::COLOR_BGR2GRAY);
    } else if (bgr.channels() == 1) {
        gray = bgr;
    } else {
        return q;
    }
    q.mean_luma = cv::mean(gray)[0];
    double abs_sum = 0.0;
    const int H = gray.rows;
    const int W = gray.cols;
    for (int y = 1; y < H - 1; ++y) {
        const uint8_t* prev = gray.ptr<uint8_t>(y - 1);
        const uint8_t* curr = gray.ptr<uint8_t>(y);
        const uint8_t* next = gray.ptr<uint8_t>(y + 1);
        for (int x = 1; x < W - 1; ++x) {
            const int v = int(prev[x - 1]) - 2 * int(prev[x]) + int(prev[x + 1])
                        - 2 * int(curr[x - 1]) + 4 * int(curr[x]) - 2 * int(curr[x + 1])
                        + int(next[x - 1]) - 2 * int(next[x]) + int(next[x + 1]);
            abs_sum += double(v < 0 ? -v : v);
        }
    }
    const double pixels = double(H - 2) * double(W - 2);
    // sqrt(pi / 2) / 6 = 0.20888568955258338
    q.est_noise_sigma = (pixels > 0.0) ? (0.20888568955258338 * abs_sum / pixels) : 0.0;
    return q;
}

CameraNegotiation queryCameraNegotiation(cv::VideoCapture& cap, int fallback_w = 0, int fallback_h = 0) {
    CameraNegotiation n;
    try { n.backend = cap.getBackendName(); } catch (...) { n.backend = "UNKNOWN"; }
    n.fourcc = decodeFourcc(cap.get(cv::CAP_PROP_FOURCC));
    const double gw = cap.get(cv::CAP_PROP_FRAME_WIDTH);
    const double gh = cap.get(cv::CAP_PROP_FRAME_HEIGHT);
    n.width = (std::isfinite(gw) && gw > 0.0) ? int(std::llround(gw)) : fallback_w;
    n.height = (std::isfinite(gh) && gh > 0.0) ? int(std::llround(gh)) : fallback_h;
    n.reported_fps = cap.get(cv::CAP_PROP_FPS);
    n.auto_exposure = cap.get(cv::CAP_PROP_AUTO_EXPOSURE);
    return n;
}

void configureCameraFormat(cv::VideoCapture& cap, const Config& cfg) {
    const double mjpg = cv::VideoWriter::fourcc('M', 'J', 'P', 'G');
    cap.set(cv::CAP_PROP_FOURCC,       mjpg);
    cap.set(cv::CAP_PROP_FRAME_WIDTH,  cfg.width);
    cap.set(cv::CAP_PROP_FRAME_HEIGHT, cfg.height);
    cap.set(cv::CAP_PROP_FPS,          cfg.fps);
    cap.set(cv::CAP_PROP_BUFFERSIZE,   1);
    // Some Windows DirectShow / Media Foundation UVC drivers reset FOURCC on size change or require size-first ordering.
    if (decodeFourcc(cap.get(cv::CAP_PROP_FOURCC)) != "MJPG") {
        cap.set(cv::CAP_PROP_FRAME_WIDTH,  cfg.width);
        cap.set(cv::CAP_PROP_FRAME_HEIGHT, cfg.height);
        cap.set(cv::CAP_PROP_FOURCC,       mjpg);
        cap.set(cv::CAP_PROP_FPS,          cfg.fps);
        cap.set(cv::CAP_PROP_BUFFERSIZE,   1);
    }
}

// Frames per second the camera really delivers (reads n frames). Optionally captures the last
// non-empty post-warmup frame so startup quality diagnostics avoid cold black frames.
double measureFps(cv::VideoCapture& cap, int n = 30, cv::Mat* last_frame = nullptr) {
    cv::Mat m, last;
    const auto t0 = Clock::now();
    int got = 0;
    for (int i = 0; i < n; ++i) {
        if (cap.read(m) && !m.empty()) {
            ++got;
            if (last_frame) last = m;
        } else {
            break;
        }
    }
    const double sec = usBetween(t0, Clock::now()) / 1e6;
    if (last_frame && !last.empty()) last.copyTo(*last_frame);
    return (got > 1 && sec > 0.0) ? double(got) / sec : 0.0;
}

// Fast startup cadence probe used by --camera-backend auto to compare DSHOW vs MSMF real FPS
// without adding multi-second startup stalls.
double probeCameraCadence(cv::VideoCapture& cap, cv::Mat& sample_frame, int max_frames = 12, double max_sec = 0.8) {
    sample_frame.release();
    cv::Mat m;
    int warmed = 0;
    for (int i = 0; i < 15 && warmed < 3; ++i) {
        if (cap.read(m) && !m.empty()) {
            ++warmed;
            m.copyTo(sample_frame);
        }
    }
    if (sample_frame.empty() || sample_frame.type() != CV_8UC3) return 0.0;
    const auto t0 = Clock::now();
    int got = 0;
    for (int i = 0; i < max_frames; ++i) {
        if (cap.read(m) && !m.empty()) {
            ++got;
            m.copyTo(sample_frame);
            const double elapsed = usBetween(t0, Clock::now()) / 1e6;
            if (got >= 4 && elapsed >= max_sec) break;
        } else {
            break;
        }
    }
    const double sec = usBetween(t0, Clock::now()) / 1e6;
    return (got > 1 && sec > 0.0) ? double(got) / sec : 0.0;
}

// Opens the camera (or the video file). On Windows in 'auto' mode, DirectShow is tried first; if DirectShow
// negotiates MJPG at >= 25 FPS, its open handle is kept immediately. Otherwise Media Foundation (CAP_MSMF) is
// probed and kept open whenever it delivers valid CV_8UC3 frames at higher real cadence (>= 25 FPS or +3 FPS
// faster than DSHOW), regardless of OpenCV's MSMF FOURCC reporting (e.g. 0x00000016 vs MJPG).
bool openSource(const Config& cfg, cv::VideoCapture& cap) {
    if (!cfg.video_path.empty()) {
        std::string lower_ext;
        const size_t dot = cfg.video_path.find_last_of('.');
        if (dot != std::string::npos) {
            lower_ext = cfg.video_path.substr(dot);
            for (char& ch : lower_ext) {
                ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
            }
        }
        const bool is_mjpeg_container =
            (lower_ext == ".avi" || lower_ext == ".mjpg" || lower_ext == ".mjpeg");
        if (!is_mjpeg_container || !cap.open(cfg.video_path, cv::CAP_OPENCV_MJPEG)) {
            cap.open(cfg.video_path);
        }
        if (!cap.isOpened()) std::fprintf(stderr, "Could not open the video file: %s\n", cfg.video_path.c_str());
        return cap.isOpened();
    }
    bool ok = false;
#ifdef _WIN32
    if (cfg.camera_backend == "dshow") {
        ok = cap.open(cfg.camera_index, cv::CAP_DSHOW);
        if (ok) configureCameraFormat(cap, cfg);
    } else if (cfg.camera_backend == "msmf") {
        ok = cap.open(cfg.camera_index, cv::CAP_MSMF);
        if (ok) configureCameraFormat(cap, cfg);
    } else {
        const bool dshow_ok = cap.open(cfg.camera_index, cv::CAP_DSHOW);
        std::string dshow_fourcc = "NONE";
        double dshow_fps = 0.0;
        bool dshow_usable = false;
        if (dshow_ok) {
            configureCameraFormat(cap, cfg);
            dshow_fourcc = decodeFourcc(cap.get(cv::CAP_PROP_FOURCC));
            cv::Mat dshow_sample;
            dshow_fps = probeCameraCadence(cap, dshow_sample);
            dshow_usable = (!dshow_sample.empty() && dshow_sample.type() == CV_8UC3);
        }
        if (dshow_usable && dshow_fourcc == "MJPG" && dshow_fps >= 25.0) {
            ok = true;
        } else {
            if (dshow_ok) cap.release();
            cv::VideoCapture msmf_cap;
            if (msmf_cap.open(cfg.camera_index, cv::CAP_MSMF)) {
                configureCameraFormat(msmf_cap, cfg);
                const std::string msmf_fourcc = decodeFourcc(msmf_cap.get(cv::CAP_PROP_FOURCC));
                cv::Mat msmf_sample;
                const double msmf_fps = probeCameraCadence(msmf_cap, msmf_sample);
                const bool msmf_usable = (!msmf_sample.empty() && msmf_sample.type() == CV_8UC3);
                const bool msmf_faster = (msmf_fps > dshow_fps) &&
                                         (msmf_fps >= 25.0 || msmf_fps >= dshow_fps + 3.0);
                if (msmf_usable && (!dshow_usable || msmf_faster)) {
                    if (dshow_ok) {
                        std::printf("[camera] DirectShow delivered %.1f FPS (%s); switched to Media Foundation (CAP_MSMF, %.1f FPS, FOURCC=%s)\n",
                                    dshow_fps, dshow_fourcc.c_str(), msmf_fps, msmf_fourcc.c_str());
                    }
                    cap = std::move(msmf_cap);
                    ok = true;
                } else {
                    msmf_cap.release();
                }
            }
            if (!ok && dshow_ok) {
                ok = cap.open(cfg.camera_index, cv::CAP_DSHOW);
                if (ok) configureCameraFormat(cap, cfg);
            }
            if (!ok) {
                std::fprintf(stderr, "[camera] DirectShow/MSMF could not open camera %d, trying the default backend...\n", cfg.camera_index);
                ok = cap.open(cfg.camera_index);
                if (ok) configureCameraFormat(cap, cfg);
            }
        }
    }
#else
    ok = cap.open(cfg.camera_index);
    if (ok) configureCameraFormat(cap, cfg);
#endif
    if (!ok) {
        std::fprintf(stderr,
            "Could not open camera %d (backend=%s).\n"
            "  - Another program may be using it (browser tab, Teams/Zoom, the Python collector scripts): close it.\n"
            "  - Windows: Settings > Privacy & security > Camera must allow desktop apps.\n"
            "  - Try another camera or backend: --camera 1 | --camera-backend msmf | --camera-backend dshow\n",
            cfg.camera_index, cfg.camera_backend.c_str());
        return false;
    }
    return true;
}

bool parseFilterArgs(const std::string& s, std::vector<double>& out) {
    out.clear();
    std::stringstream ss(s);
    std::string tok;
    while (std::getline(ss, tok, ',')) {
        char* end = nullptr;
        out.push_back(std::strtod(tok.c_str(), &end));
        if (end == tok.c_str() || *end != '\0') { out.clear(); return false; }
    }
    if (out.size() != 3 && out.size() != 4) { out.clear(); return false; }
    return true;
}

Config parseArgs(int argc, char** argv, bool& ok) {
    Config c;
    ok = true;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto next = [&]() -> const char* { return (i + 1 < argc) ? argv[++i] : ""; };
        if      (a == "--camera")         c.camera_index = std::atoi(next());
        else if (a == "--camera-backend") {
            c.camera_backend = next();
            if (c.camera_backend != "auto" && c.camera_backend != "dshow" && c.camera_backend != "msmf") {
                std::fprintf(stderr, "--camera-backend must be auto, dshow or msmf\n");
                ok = false;
            }
        }
        else if (a == "--video")          c.video_path = next();
        else if (a == "--width")          c.width  = std::atoi(next());
        else if (a == "--height")         c.height = std::atoi(next());
        else if (a == "--fps")            c.fps    = std::atof(next());
        else if (a == "--pool")           c.pool_size = std::max(2, std::atoi(next()));
        else if (a == "--seconds")        c.seconds = std::atoi(next());
        else if (a == "--process-all")    c.latest_only = false;
        else if (a == "--no-gaze")        c.use_gaze = false;
        else if (a == "--no-hand")        c.use_hand = false;
        else if (a == "--hand-roi")       c.hand_roi = std::max(0, std::atoi(next()));
        else if (a == "--preview")        c.preview = true;
        else if (a == "--target-zone")    c.target_zone = next();
        else if (a == "--ai-root")        c.ai_root = next();
        else if (a == "--site")           c.site = next();
        else if (a == "--gaze-models")    c.gaze_models = next();
        else if (a == "--gaze-diag-log")  { c.gaze_diag_log = next(); if (c.gaze_diag_log.empty()) { std::fprintf(stderr, "--gaze-diag-log needs FILE.csv\n"); ok = false; } }
        else if (a == "--blink-diag-log") { c.blink_diag_log = next(); if (c.blink_diag_log.empty()) { std::fprintf(stderr, "--blink-diag-log needs FILE.csv\n"); ok = false; } }
        else if (a == "--blink-mode") {
            c.blink_mode = next();
            if (c.blink_mode != "hybrid" && c.blink_mode != "adaptive_ml" && c.blink_mode != "legacy") {
                std::fprintf(stderr, "--blink-mode must be hybrid, adaptive_ml or legacy\n");
                ok = false;
            }
        }
        else if (a == "--selftest-hand-forest") c.selftest_hand = next();
        else if (a == "--hand-forest")    c.hand_forest = next();
        else if (a == "--hand-model")     { c.hand_model = next(); c.hand7 = false; c.hand7_seven_class = false; }
        else if (a == "--hand-model-backend") {
            const std::string v = next();
            if (v == "seven-class" || v == "seven_class") { c.hand7 = true; c.hand7_seven_class = true; }
            else if (v == "three-class" || v == "three_class") { c.hand7 = false; c.hand7_seven_class = false; }
            else { std::fprintf(stderr, "--hand-model-backend must be seven-class or three-class\n"); ok = false; }
        }
        else if (a == "--hand7")          { c.hand7 = true; c.hand7_seven_class = true; }
        else if (a == "--hand7-dll") {
            c.hand7_dll = next();
            if (c.hand7_dll.empty() || c.hand7_dll[0] == '-') {
                std::fprintf(stderr, "--hand7-dll needs FILE.dll\n");
                ok = false;
            } else {
                c.hand7 = true;
                c.hand7_seven_class = true;
            }
        }
        else if (a == "--hand7-seven-class") { c.hand7_seven_class = true; c.hand7 = true; }
        else if (a == "--hand7-enter-threshold") c.hand7_enter_threshold = std::atof(next());
        else if (a == "--hand7-stay-threshold")  c.hand7_stay_threshold = std::atof(next());
        else if (a == "--hand7-stay-enabled")    c.hand7_stay_enabled = true;
        else if (a == "--hand7-debounce")        c.hand7_debounce = std::max(1, std::atoi(next()));
        else if (a == "--check")          c.check = true;
        else if (a == "--os")             c.os = next();
        else if (a == "--control")        c.os = "win32";
        else if (a == "--start-active")   c.start_active = true;
        else if (a == "--no-filter")      c.use_filter = false;
        else if (a == "--filter")         c.filter = next();
        else if (a == "--hand-filter")    { if (!parseFilterArgs(next(), c.hand_filter)) { std::fprintf(stderr, "--hand-filter needs MIN,BETA,DCUT[,DZ]\n"); ok = false; } }
        else if (a == "--gaze-filter")    { if (!parseFilterArgs(next(), c.gaze_filter)) { std::fprintf(stderr, "--gaze-filter needs MIN,BETA,DCUT[,DZ]\n"); ok = false; } }
        else if (a == "--dsp-record-dir") {
            c.dsp_record_dir = next();
            if (c.dsp_record_dir.empty()) { std::fprintf(stderr, "--dsp-record-dir needs a new output directory\n"); ok = false; }
        }
        else if (a == "--timing-witness") {
            c.timing_witness = next();
            if (c.timing_witness.empty()) { std::fprintf(stderr, "--timing-witness needs a new output JSON path\n"); ok = false; }
        }
        else if (a == "--hand-anchor") {
            const std::string v = next();
            if (v == "tip") c.hand.anchor = core::HandAnchor::Tip;
            else if (v == "knuckle") c.hand.anchor = core::HandAnchor::Knuckle;
            else if (v == "mid") c.hand.anchor = core::HandAnchor::Mid;
            else { std::fprintf(stderr, "--hand-anchor must be tip, knuckle or mid\n"); ok = false; }
        } else if (a == "--help" || a == "-h") { usage(); ok = false; }
        else { std::fprintf(stderr, "Unknown option: %s (try --help)\n", a.c_str()); ok = false; }
    }
    if (!c.target_zone.empty() && c.target_zone != "left" && c.target_zone != "center" && c.target_zone != "right") {
        std::fprintf(stderr, "--target-zone must be left, center or right\n"); ok = false;
    }
    if (c.hand_forest != "auto" && c.hand_forest != "treelite" && c.hand_forest != "sklearn") {
        std::fprintf(stderr, "--hand-forest must be auto, treelite or sklearn\n"); ok = false;
    }
    if (c.hand_forest == "treelite" && !c.hand_model.empty()) {
        std::fprintf(stderr, "--hand-model needs the scikit-learn backend (drop --hand-forest treelite)\n"); ok = false;
    }
    if (c.os != "log" && c.os != "win32") { std::fprintf(stderr, "--os must be log or win32\n"); ok = false; }
    if (c.filter != "auto" && c.filter != "dsp" && c.filter != "builtin") {
        std::fprintf(stderr, "--filter must be auto, dsp or builtin\n"); ok = false;
    }
#ifndef CORE_HAVE_DSP_FILTER
    if (c.filter == "dsp") { std::fprintf(stderr, "--filter dsp: this build has no dsp_filter target\n"); ok = false; }
#endif
    if (!c.dsp_record_dir.empty()) {
#if defined(CORE_HAVE_DSP_FILTER) && defined(CORE_HAVE_OS_INTEGRATION)
        if (c.os != "log" || !c.use_filter || c.filter != "dsp" || c.use_hand == c.use_gaze ||
            c.check || !c.selftest_hand.empty()) {
            std::fprintf(stderr, "--dsp-record-dir requires --filter dsp --os log, exactly one enabled tracker, and a normal tracking run\n");
            ok = false;
        }
#else
        std::fprintf(stderr, "--dsp-record-dir requires the DSP library and OS bridge in this build\n");
        ok = false;
#endif
    }
    if (!c.timing_witness.empty() && (c.check || !c.selftest_hand.empty())) {
        std::fprintf(stderr, "--timing-witness cannot be combined with --check or --selftest-hand-forest\n");
        ok = false;
    }
    return c;
}

// --check: one command that tells an integrator what is wrong with the environment, with a fix per line.
// Runs with the GIL held by the main thread; sends nothing to the OS.
int runCheck(const Config& cfg) {
    int failed = 0, warned = 0;
    auto ok   = [&](const char* n, const std::string& d) { std::printf("[ OK ] %-18s %s\n", n, d.c_str()); };
    auto warn = [&](const char* n, const std::string& d) { ++warned; std::printf("[WARN] %-18s %s\n", n, d.c_str()); };
    auto bad  = [&](const char* n, const std::string& d, const std::string& hint) {
        ++failed;
        std::printf("[FAIL] %-18s %s\n", n, d.c_str());
        if (!hint.empty()) std::printf("         -> %s\n", hint.c_str());
    };
    auto firstLine = [](const std::string& m) { return m.substr(0, m.find('\n')); };
    std::printf("core_engine --check   (nothing is sent to the OS)\n\n");

    try {
        py::module_ sys = py::module_::import("sys");
        const std::string ver = py::str(sys.attr("version")).cast<std::string>();
        ok("python", ver.substr(0, ver.find(' ')) + "   prefix " + py::str(sys.attr("prefix")).cast<std::string>());
        core::prependSysPath(cfg.site);
        core::prependSysPath(cfg.ai_root + "/bridge");
    } catch (const std::exception& e) { bad("python", firstLine(shortErr(e.what())), ""); }

    auto pkg = [&](const char* name) {
        try {
            py::module_ m = py::module_::import(name);
            const std::string v = py::hasattr(m, "__version__") ? py::str(m.attr("__version__")).cast<std::string>() : "?";
            ok(name, "version " + v);
        } catch (const std::exception& e) {
            const std::string msg = shortErr(e.what());
            bad(name, firstLine(msg), hintFor(msg, cfg.site));
        }
    };
    pkg("numpy");

    core::PyLandmarker face, hand;
    GazeModels gmodels;
    if (cfg.use_gaze) {
        try {
            gmodels = makeGazeModels(cfg);
            const float wp[core::kGazeFeatures] = {1.f, 1.f, 0.f, 1.f, 1.f, 0.f};        // both eyes open
            const float gp[core::kPoseFeatures] = {0.5f, 0.0f, 0.f, 0.f, 0.f};           // looking straight ahead
            char b[200];
            std::snprintf(b, sizeof b, "wink class %d, pitch %.2f, yaw %.2f deg (test inputs)", gmodels.wink->predict(wp),
                          gmodels.pitch->predict(gp), gmodels.yaw->predict(gp));
            ok("gaze models", b);
            if (gmodels.adaptive) {
                // An open, relaxed face: every value at its resting level.
                core::Adaptive51StreamExtractor extractor;
                const double rest[8] = {0.05, 0.05, 0.10, 0.10, 0.04, 0.04, 0.02, 0.02};
                float features[core::kAdaptiveBlinkFeatures];
                double p[core::kBlinkClasses];
                extractor.step(0.0, 1.0, 1.0, rest, -0.08, 0.0, 0.0, features);
                const bool finite = gmodels.adaptive->predictProba(features, p);
                std::snprintf(b, sizeof b, "blink_adaptive_et.dll verified, open eyes = %.2f neutral, %.2f left, %.2f right, %.2f closed",
                              p[0], p[1], p[2], p[3]);
                if (finite && p[0] > p[1] && p[0] > p[2] && p[0] > p[3]) ok("adaptive blink", b);
                else bad("adaptive blink", std::string(b) + "  - open eyes must be neutral", "use --blink-mode hybrid");
            } else if (cfg.blink_mode == "adaptive_ml") {
                warn("adaptive blink", gmodels.adaptive_error + "  - the hybrid detector is used instead");
            }
        } catch (const std::exception& e) {
            const std::string msg = shortErr(e.what());
            bad("gaze models", firstLine(msg), hintFor(msg, cfg.site));
        }
        try { face.load("landmark_extractors", "FaceLandmarkExtractor"); ok("face landmarker", "loaded"); }
        catch (const std::exception& e) { const std::string msg = shortErr(e.what()); bad("face landmarker", firstLine(msg), hintFor(msg, cfg.site)); }
    }
    std::unique_ptr<core::IHandModel> hmodel;
    if (cfg.use_hand) {
        try {
            hmodel = makeHandModel(cfg);
            double probe[core::kHandFeatures];                       // an open, relaxed hand
            for (int i = 0; i < 15; ++i) probe[i] = 160.0;
            for (int i = 15; i < 19; ++i) probe[i] = 1.2;
            for (int i = 19; i < 24; ++i) probe[i] = 1.8;
            int pc = -1;
            double pp = 0.0;
            hmodel->classify(probe, pc, pp);
            char b[200];
            if (auto* h7 = dynamic_cast<core::Hand7DllModel*>(hmodel.get())) {
                // One probe frame cannot fill the N=5 debounce, so pc stays 0 here;
                // the raw class shows what the model actually recognized.
                std::snprintf(b, sizeof b,
                              "%s, test class %d (confidence %.2f, raw class %d; "
                              "one probe cannot show a debounced class)",
                              hmodel->name(), pc, pp, h7->lastRawClass());
            } else {
                std::snprintf(b, sizeof b, "%s, test class %d (confidence %.2f)", hmodel->name(), pc, pp);
            }
            if (std::string(hmodel->name()).find("geometric") != std::string::npos)
                warn("hand model", std::string(b) + "  - no hand_gesture_rf.pkl: the three-class fallback is only a rough guess");
            else ok("hand model", b);
        } catch (const std::exception& e) {
            const std::string msg = shortErr(e.what());
            bad("hand model", firstLine(msg), hintFor(msg, cfg.site));
        }
        try { hand.load("landmark_extractors", "HandLandmarkExtractor"); ok("hand landmarker", "loaded"); }
        catch (const std::exception& e) { const std::string msg = shortErr(e.what()); bad("hand landmarker", firstLine(msg), hintFor(msg, cfg.site)); }
    }

    cv::VideoCapture cap;
    if (openSource(cfg, cap)) {
        cv::Mat m;
        for (int i = 0; i < 30 && m.empty(); ++i) cap.read(m);
        if (m.empty()) bad("video source", "opened, but no frame arrived", "another program may hold the camera");
        else {
            const CameraNegotiation neg = queryCameraNegotiation(cap, m.cols, m.rows);
            char buf[320];
            if (cfg.video_path.empty()) {
                cv::Mat warm;
                const double fps = measureFps(cap, 30, &warm);
                const FrameQuality fq = measureFrameQuality(!warm.empty() ? warm : m);
                std::snprintf(buf, sizeof buf,
                              "%dx%d backend=%s FOURCC=%s reported=%.1f FPS effective=%.1f FPS (asked %.0f) auto_exposure=%.3g luma=%.1f noise=%.2f",
                              m.cols, m.rows, neg.backend.c_str(), neg.fourcc.c_str(), neg.reported_fps, fps,
                              cfg.fps, neg.auto_exposure, fq.mean_luma, fq.est_noise_sigma);
                if (fps > 0 && fps < 25.0) {
                    warn("video source", std::string(buf) + "  - below 25 FPS (UVC low-light auto-exposure / non-MJPG throttles cadence & inflates iris jitter; increase frontal lighting or try --camera-backend msmf / 1280x720 MJPG)");
                } else if (fq.mean_luma < 75.0 || fq.est_noise_sigma > 4.5) {
                    warn("video source", std::string(buf) + "  - low luma or elevated sensor noise degrades single-frame iris stability; add frontal lighting");
                } else if (fps > 0 && fps < 30.0) {
                    warn("video source", std::string(buf) + "  - below 30 FPS: low light or slow driver mode may fail the 100 ms fresh-gap budget");
                } else if (fps > 0 && fps < 50.0) {
                    warn("video source", std::string(buf) + "  - below 60 FPS: low light makes the camera slow its exposure; check the driver/mode");
                } else {
                    ok("video source", buf);
                }
            } else {
                const FrameQuality fq = measureFrameQuality(m);
                std::snprintf(buf, sizeof buf, "video file %dx%d backend=%s FOURCC=%s reported=%.3f FPS luma=%.1f noise=%.2f",
                              m.cols, m.rows, neg.backend.c_str(), neg.fourcc.c_str(), neg.reported_fps,
                              fq.mean_luma, fq.est_noise_sigma);
                ok("video source", buf);
            }
        }
    } else {
        bad("video source", "cannot open (details above)", "");
    }
    cap.release();

    face.shutdown();
    hand.shutdown();
    if (auto* sh = dynamic_cast<core::PySklearnHandModel*>(hmodel.get())) sh->shutdown();
    hmodel.reset();

    std::printf("\n%s%s\n", failed ? (std::to_string(failed) + " check(s) FAILED").c_str() : "ALL CHECKS PASSED",
                warned ? (" (" + std::to_string(warned) + " warning(s))").c_str() : "");
    return failed ? 1 : 0;
}

} // namespace

// ------------------------------------------------------------------ main ----
int main(int argc, char** argv) {
    std::signal(SIGINT, onSignal);
    std::signal(SIGTERM, onSignal);
#ifdef _WIN32
    SetConsoleCtrlHandler(consoleHandler, TRUE);
    disablePowerThrottling();
#endif
    bool args_ok = true;
    const Config cfg = parseArgs(argc, argv, args_ok);
    if (!args_ok) return 1;
    cv::setNumThreads(1);          // OpenCV's worker pool only adds wake-ups/heat on small images

    core::TimingWitness witness;
    if (!cfg.timing_witness.empty()) {
        std::string w_err;
        if (!witness.prepare(cfg.timing_witness, w_err)) {
            std::fprintf(stderr, "[timing-witness] %s\n", w_err.c_str());
            return 1;
        }
        core::WitnessConfigSnapshot wcfg;
        wcfg.requested_seconds = cfg.seconds;
        wcfg.frame_policy      = cfg.latest_only ? "latest-only" : "process-all";
        wcfg.os_mode           = cfg.os;
#ifdef CORE_HAVE_DSP_FILTER
        wcfg.filter_mode       = !cfg.use_filter ? "none" : (cfg.filter == "builtin" ? "builtin" : "dsp");
#else
        wcfg.filter_mode       = !cfg.use_filter ? "none" : "builtin";
#endif
        wcfg.hand_enabled      = cfg.use_hand;
        wcfg.gaze_enabled      = cfg.use_gaze;
        witness.setConfig(wcfg);

        core::WitnessCameraSnapshot wcam;
        wcam.from_file         = !cfg.video_path.empty();
        wcam.index             = cfg.camera_index;
        wcam.requested_backend = cfg.camera_backend;
        wcam.requested_fps     = cfg.fps;
        witness.setCamera(wcam);
        witness.bindShutdownTracker(&core::processSignalBridge().tracker());
    }
    core::ScopedProcessSignalBridge signal_bridge_guard(witness.enabled());

    const bool recorder_requested = !cfg.dsp_record_dir.empty();
    if (witness.enabled()) witness.setRecorderRequested(recorder_requested);
    bool has_recorder = false;
    auto writePreReadyFailure = [&](core::ShutdownReason reason, int rc) {
        if (!witness.enabled()) return;
        witness.shutdown().recordPreReadyFailure(reason);
        (void)witness.sealShutdownSnapshot();
        core::WitnessCountsSnapshot wc;
        wc.has_recorder       = has_recorder || recorder_requested;
        wc.recorder_complete  = false;
        wc.recorder_stored    = 0;
        wc.recorder_attempted = 0;
        wc.recorder_overflow  = 0;
        witness.setCounts(wc);
        witness.setExitCode(rc);
        std::string w_err;
        if (!witness.writeFinalAtomic(w_err)) {
            std::fprintf(stderr, "[timing-witness] %s\n", w_err.c_str());
        }
    };

#if defined(CORE_HAVE_DSP_FILTER) && defined(CORE_HAVE_OS_INTEGRATION)
    // Reserve bounded memory and a NEW output directory before Python/camera startup.
    // A failed/aborted run leaves INCOMPLETE; destructors never write measurement data.
    std::unique_ptr<dsp::recording::Recorder> recorder;
    std::unique_ptr<dsp::recording::OutputSession> recording_output;
    if (!cfg.dsp_record_dir.empty()) {
        try {
            recorder = std::make_unique<dsp::recording::Recorder>(
                cfg.use_hand ? dsp::recording::Channel::Hand : dsp::recording::Channel::Gaze);
            recording_output = std::make_unique<dsp::recording::OutputSession>(
                std::filesystem::u8path(cfg.dsp_record_dir));
            has_recorder = true;
            std::printf("DSP numerical recording enabled: capacity 4096 frames; disk output after shutdown only\n");
        } catch (const std::exception& e) {
            std::fprintf(stderr, "[recording] startup failed: %s\n", e.what());
            writePreReadyFailure(core::ShutdownReason::InitFailed, 4);
            return 4;
        }
    }
#endif

#ifndef _WIN32
    if (cfg.os == "win32") {
        std::fprintf(stderr, "--control / --os win32 is only available on Windows\n");
        writePreReadyFailure(core::ShutdownReason::InitFailed, 1);
        return 1;
    }
#endif

    // ---- embedded Python (started before the camera so --selftest-hand-forest needs no camera) ----
#ifdef _WIN32
    if (core::paths::kPyHomeDir[0]) {
        // An embedded Python cannot report this itself: a wrong home aborts the process with "Fatal Python error".
        if (!std::ifstream(std::string(core::paths::kPyHomeDir) + "/Lib/os.py")) {
            std::fprintf(stderr, "[FATAL] The Python installation this program was built with is not there any more:\n"
                                 "  %s\nDelete the build folder and configure again with the project's .venv.\n",
                         core::paths::kPyHomeDir);
            writePreReadyFailure(core::ShutdownReason::InitFailed, 2);
            return 2;
        }
        if (std::string(core::paths::kPyHomeDir).find("WindowsApps") != std::string::npos) {
            std::fprintf(stderr, "[FATAL] This build uses a Microsoft Store Python:\n  %s\n"
                                 "Windows does not let other programs load files from it (\"Access is denied\").\n"
                                 "Install Python 3.11 from python.org, delete .venv and out\\, run setup.bat and build again.\n",
                         core::paths::kPyHomeDir);
            writePreReadyFailure(core::ShutdownReason::InitFailed, 2);
            return 2;
        }
        _wputenv_s(L"PYTHONHOME", utf8ToWide(core::paths::kPyHomeDir).c_str());   // base install of the venv
    }
#endif
    // (no signal handlers: keep our Ctrl+C handler; no program dir on sys.path)
    py::scoped_interpreter interpreter{false, 0, nullptr, false};
    try { core::prependSysPath(cfg.site); } catch (const std::exception&) {}
    if (!cfg.selftest_hand.empty()) return runHandSelfTest(cfg);
    if (cfg.check) return runCheck(cfg);

    // ---- video source ----
    cv::VideoCapture cap;
    const bool from_file = !cfg.video_path.empty();
    if (!openSource(cfg, cap)) {
        writePreReadyFailure(core::ShutdownReason::InitFailed, 1);
        return 1;
    }

    // The first frame tells us the REAL size (drivers sometimes ignore the request).
    cv::Mat first;
    for (int i = 0; i < 30 && first.empty(); ++i) cap.read(first);
    if (first.empty() || first.type() != CV_8UC3) {
        std::fprintf(stderr, "No usable frames from source\n");
        writePreReadyFailure(core::ShutdownReason::InitFailed, 1);
        return 1;
    }
    const CameraNegotiation neg = queryCameraNegotiation(cap, first.cols, first.rows);
    FrameQuality fq = measureFrameQuality(first);
    const double reported_fps = neg.reported_fps;
    double measured_eff_fps = 0.0;
    if (!from_file) {
        cv::Mat warm;
        const double eff = measureFps(cap, 30, &warm);            // what the driver REALLY delivers
        measured_eff_fps = eff;
        if (!warm.empty()) fq = measureFrameQuality(warm);
        std::printf("Camera delivers %.1f FPS (asked for %.0f | backend=%s negotiated %dx%d FOURCC=%s reported=%.1f FPS auto_exposure=%.3g luma=%.1f noise=%.2f)\n",
                    eff, cfg.fps, neg.backend.c_str(), neg.width, neg.height, neg.fourcc.c_str(), reported_fps,
                    neg.auto_exposure, fq.mean_luma, fq.est_noise_sigma);
        if (eff > 0 && eff < 25.0) {
            std::printf("[warning] camera effective rate %.1f FPS is below 25 FPS: UVC low-light auto-exposure or non-MJPG capture increases frame gaps & iris jitter.\n",
                        eff);
        } else if (eff > 0 && eff < 30.0) {
            std::printf("[warning] camera effective rate %.1f FPS is below 30 FPS: consecutive frame gaps may exceed the 100 ms fresh-gap budget.\n",
                        eff);
        }
        if (fq.mean_luma < 75.0 || fq.est_noise_sigma > 4.5) {
            std::printf("[warning] low scene luminance (luma=%.1f) or elevated sensor noise (sigma=%.2f) degrades single-frame iris stability; improve frontal lighting.\n",
                        fq.mean_luma, fq.est_noise_sigma);
        }
        if (neg.width >= 1280 && neg.fourcc != "MJPG" && eff > 0 && eff < 25.0) {
            std::printf("[warning] %dx%d negotiated non-MJPG (%s) at %.1f FPS: USB 2.0 bandwidth may throttle FPS; try --camera-backend msmf.\n",
                        neg.width, neg.height, neg.fourcc.c_str(), eff);
        }
        if (eff > 0 && eff < 50.0)
            std::printf("[warning] below 60 FPS. Common causes: low light (auto-exposure slows the camera), USB hub, "
                        "a driver mode without MJPG. The engine still works; it will just track at the camera's rate.\n");
    }
    if (witness.enabled()) {
        core::WitnessCameraSnapshot wcam;
        wcam.from_file          = from_file;
        wcam.negotiated_valid   = true;
        wcam.effective_valid    = !from_file;
        wcam.advisory_valid     = true;
        wcam.index              = cfg.camera_index;
        wcam.requested_backend  = cfg.camera_backend;
        wcam.negotiated_backend = neg.backend;
        wcam.fourcc             = neg.fourcc;
        wcam.width              = neg.width;
        wcam.height             = neg.height;
        wcam.requested_fps      = cfg.fps;
        wcam.reported_fps       = reported_fps;
        wcam.effective_fps      = measured_eff_fps;
        wcam.luma_mean          = fq.mean_luma;
        wcam.noise_sigma        = fq.est_noise_sigma;
        wcam.auto_exposure      = neg.auto_exposure;
        witness.setCamera(wcam);
    }
    std::printf("Source: %dx%d backend=%s FOURCC=%s @ %.3f FPS | luma=%.1f noise=%.2f | pool=%d (%.1f MB) | policy=%s\n",
                first.cols, first.rows, neg.backend.c_str(), neg.fourcc.c_str(), reported_fps,
                fq.mean_luma, fq.est_noise_sigma, cfg.pool_size,
                double(cfg.pool_size) * first.total() * 3 / 1048576.0,
                cfg.latest_only ? "latest-only" : "process-every-frame");

    Pipeline P(cfg, first.size());
    if (witness.enabled()) {
        P.timing_witness = &witness;
        witness.recordPipelineEpoch(P.t0);
    }
    // OS stage (Eng 5): DSP smoothing, then screen mapping / gestures / mouse / tray. Starts PAUSED unless --start-active.
    core::OsBridgeConfig oc;
    oc.real_mouse = (cfg.os == "win32");
    oc.start_active = cfg.start_active;
    oc.use_filter = cfg.use_filter;
    oc.use_dsp = (cfg.filter != "builtin");
    oc.hand_filter = cfg.hand_filter;
    oc.gaze_filter = cfg.gaze_filter;
#if defined(CORE_HAVE_DSP_FILTER) && defined(CORE_HAVE_OS_INTEGRATION)
    oc.recorder = recorder.get();
    oc.recording_epoch = P.t0;
#endif
    std::unique_ptr<core::OsBridge> os;
    try { os.reset(new core::OsBridge(oc)); }
    catch (const std::exception& e) {
        std::fprintf(stderr, "[FATAL] OS integration: %s\n", e.what());
        writePreReadyFailure(core::ShutdownReason::InitFailed, 1);
        return 1;
    }
    std::printf("Filter: %s%s\n", os->filterDescription().c_str(), cfg.use_filter ? "" : "  (DISABLED by --no-filter)");
    std::printf("OS: %s. Starts %s (Ctrl+Alt+P or the tray menu to pause/resume).\n", os->name(),
                cfg.start_active ? "ACTIVE" : "PAUSED");

    py::gil_scoped_release release_gil;      // main thread lets go; the AI thread takes over
    std::thread th_ai(aiThread, std::ref(P));
    while (!P.ai_ready.load() && !P.ai_failed.load() && g_run.load()) std::this_thread::sleep_for(20ms);
    if (P.ai_failed.load() || !P.ai_ready.load()) {
        g_run.store(false);
        P.capture_done.store(true);          // capture never started: tell the AI loop to exit, or join() hangs
        th_ai.join();
        const core::PreReadyExitDecision decision = core::classifyPreReadyExit(P.ai_failed.load());
        if (witness.enabled()) {
            writePreReadyFailure(decision.reason, decision.exit_code);
        }
        return decision.exit_code;           // 2 = AI stage failed to start, 130 = interrupted by the user
    }
    if (P.hand_model_unavailable.load()) {
        // Fail-closed hand model: the AI stage is running with DisabledHandModel,
        // so the cursor still moves from hand landmarks while every gesture state
        // stays 0. Make the reason visible (stderr/engine.log, tray log + balloon).
        std::fprintf(stderr, "[FATAL] hand gesture model unavailable; gesture actions DISABLED, cursor movement continues: %s\n",
                     P.hand_model_error.c_str());
        if (os) os->report_hand_model_unavailable(P.hand_model_error);
    }

    if (witness.enabled()) {
        const auto start_anchor = witness.emitAnchor("start", 0, 0);
        while (core::queryQpcTicks() <= start_anchor.qpc_ticks) {}
    }

    const double pace_fps = (reported_fps > 1.0 ? reported_fps : cfg.fps);
    std::thread th_cap(captureThread, std::ref(cap), std::ref(P), from_file, pace_fps);

    // ---- main thread: DSP filter + OS stage, and the 1 Hz report ----
    const auto t_start = Clock::now();
    if (witness.enabled()) witness.recordTimerStart(t_start);
    bool mid_anchor_emitted = false;
    auto next_report = t_start + 1s;
    uint64_t l_cap = 0, l_proc = 0, l_lat = 0, l_gz = 0, l_hd = 0;
    core::TrackingResult r, last;
#ifdef _WIN32
    bool f9_prev = false;
#endif
    while (g_run.load()) {
        if (P.results.wait_dequeue_timed(r, 50ms)) {
            os->update(r);
            if (witness.enabled()) witness.recordResultSubmit(r.frame_id, r.capture_s, false);
            last = r;
        }

#ifdef _WIN32
        const bool f9 = (GetAsyncKeyState(VK_F9) & 0x8000) != 0;
        if (f9 && !f9_prev) {
            if (witness.enabled()) {
                const int64_t f9_qpc = witness.recordTimerStop(Clock::now());
                witness.shutdown().recordStopWithEligibility(
                    core::ShutdownReason::HotkeyF9, f9_qpc, core::SignalSubtype::None,
                    core::StopEligibility::PreStopConfirmed);
                (void)witness.shutdown().transitionGRunFalseFromProducer(g_run, f9_qpc);
            } else {
                g_run.store(false, std::memory_order_release);
            }
        }
        f9_prev = f9;
#endif
        if (cfg.os == "win32" && os->exited()) {
            if (witness.enabled()) {
                witness.shutdown().recordStopWithEligibility(
                    core::ShutdownReason::TrayExit, core::queryQpcTicks(), core::SignalSubtype::None,
                    core::StopEligibility::PreStopConfirmed);
            }
            break;                                                         // Exit chosen in the tray menu
        }

        if (witness.enabled() && !mid_anchor_emitted && cfg.seconds > 0) {
            const auto now_mid = Clock::now();
            if (now_mid - t_start >= std::chrono::milliseconds(int64_t(cfg.seconds) * 500LL) &&
                2 * (core::queryQpcTicks() - witness.timerStartQpc()) >= int64_t(cfg.seconds) * witness.qpcFrequencyHz()) {
                witness.emitAnchor("mid", P.stats.captured.load(std::memory_order_relaxed), os->framesSent());
                mid_anchor_emitted = true;
            }
        }

        if (Clock::now() >= next_report) {
            next_report += 1s;
            const Stats& s = P.stats;
            const uint64_t cap_n = s.captured.load(), proc_n = s.processed.load();
            const uint64_t lat = s.latency_us_sum.load(), gz = s.gaze_us_sum.load(), hd = s.hand_us_sum.load();
            const double dp = double(proc_n - l_proc);
            std::printf("cap %3llu | ai %3llu fps | gaze %5.1f ms hand %5.1f ms | latency avg %5.1f max %5.1f ms | "
                        "evict %llu stale %llu pyerr %llu | slots %zu/%zu | gaze(%.2f,%.2f s=%d) hand(%.2f,%.2f s=%d) | "
                        "os frames %llu\n",
                        (unsigned long long)(cap_n - l_cap), (unsigned long long)(proc_n - l_proc),
                        dp ? double(gz - l_gz) / dp / 1000.0 : 0.0, dp ? double(hd - l_hd) / dp / 1000.0 : 0.0,
                        dp ? double(lat - l_lat) / dp / 1000.0 : 0.0, double(s.latency_us_max.load()) / 1000.0,
                        (unsigned long long)s.evicted.load(), (unsigned long long)s.stale.load(),
                        (unsigned long long)s.py_errors.load(), P.pool.free_count(), P.pool.capacity(),
                        last.gaze.x, last.gaze.y, last.gaze.state, last.hand.x, last.hand.y, last.hand.state,
                        (unsigned long long)os->framesSent());
            std::fflush(stdout);
            l_cap = cap_n; l_proc = proc_n; l_lat = lat; l_gz = gz; l_hd = hd;
        }
        if (P.ai_done.load(std::memory_order_acquire)) {
            break;                                                         // source finished, all drained (stop reason already published by worker)
        }
        if (cfg.seconds > 0) {
            const auto now_timer = Clock::now();
            if (now_timer - t_start >= std::chrono::seconds(cfg.seconds)) {
                if (witness.enabled()) {
                    const int64_t stop_qpc = witness.recordTimerStop(now_timer);
                    witness.shutdown().recordStop(core::ShutdownReason::DurationElapsed, stop_qpc);
                }
                break;
            }
        }
    }

    // ---- teardown (order matters) ----
    if (witness.enabled()) {
        core::MainTeardownContext td_ctx{
            g_run, P.teardown_initiated, P.source_lost, P.frame_format_changed, P.ai_done,
            cfg.preview, (cfg.os == "win32" && os->exited())
        };
        (void)core::executeMainTeardownSeam(witness, td_ctx);
    } else {
        g_run.store(false);
    }
    th_cap.join();                  // capture stops, sets capture_done
    if (witness.enabled()) witness.recordCapJoin();
    th_ai.join();                   // AI drains the queue, shuts the Python modules down
    if (witness.enabled()) witness.recordAiJoin();
    while (P.results.try_dequeue(r)) {
        os->update(r);                                                     // results still in flight
        if (witness.enabled()) witness.recordResultSubmit(r.frame_id, r.capture_s, true);
    }
    if (witness.enabled()) witness.recordDrainComplete();
    os->stop();                     // closes the tray; Eng 5's controller releases any held mouse button
    if (witness.enabled()) {
        witness.recordOsStop();
        witness.emitAnchor("end", P.stats.captured.load(std::memory_order_relaxed), os->framesSent());
        // Documented evidence cutoff: seal tracker, drain any in-flight callbacks, and lock ONE
        // immutable FinalShutdownSnapshot before summary and atomic finalization.
        (void)witness.sealShutdownSnapshot();
    }
    cap.release();

    const Stats& s = P.stats;
    std::printf("\n--- summary ---\ncaptured %llu | processed %llu | evicted %llu | skipped %llu | stale %llu | python errors %llu\n",
                (unsigned long long)s.captured.load(), (unsigned long long)s.processed.load(),
                (unsigned long long)s.evicted.load(), (unsigned long long)s.skipped.load(),
                (unsigned long long)s.stale.load(), (unsigned long long)s.py_errors.load());
    std::printf("os stage: %llu frames submitted\n", (unsigned long long)os->framesSent());
    std::printf("pool slots returned: %zu/%zu %s\n", P.pool.free_count(), P.pool.capacity(),
                P.pool.free_count() == P.pool.capacity() ? "(no leaks)" : "(LEAK!)");
    bool recording_incomplete = false;
#if defined(CORE_HAVE_DSP_FILTER) && defined(CORE_HAVE_OS_INTEGRATION)
    if (recorder) {
        const auto saved = recording_output->finish(*recorder, os->framesSent());
        recording_incomplete = !saved.complete;
        std::printf("DSP recording: %s | stored %zu | attempted %llu | overflow %llu\n",
                    saved.complete ? "COMPLETE" : "INCOMPLETE", recorder->size(),
                    (unsigned long long)recorder->attempted(), (unsigned long long)recorder->overflow());
        if (!saved.complete) std::fprintf(stderr, "[recording] %s\n", saved.error.c_str());
        else std::printf("DSP trace saved: %s\n", saved.trace_path.string().c_str());
    }
#endif
    int exit_code = witness.enabled()
                        ? core::resolveActiveExitCode(witness.sealedSnapshot(), recording_incomplete)
                        : (P.source_lost.load() ? 3 : (recording_incomplete ? 4 : 0));
    if (witness.enabled()) {
        core::WitnessCountsSnapshot wc;
        wc.captured  = s.captured.load();
        wc.processed = s.processed.load();
        wc.evicted   = s.evicted.load();
        wc.skipped   = s.skipped.load();
        wc.stale     = s.stale.load();
        wc.py_errors = s.py_errors.load();
        wc.submitted = os->framesSent();
#if defined(CORE_HAVE_DSP_FILTER) && defined(CORE_HAVE_OS_INTEGRATION)
        if (recorder) {
            wc.has_recorder       = true;
            wc.recorder_complete  = !recording_incomplete;
            wc.recorder_stored    = recorder->size();
            wc.recorder_attempted = recorder->attempted();
            wc.recorder_overflow  = recorder->overflow();
        }
#endif
        witness.setCounts(wc);
        witness.setExitCode(exit_code);
        std::string w_err;
        if (!witness.writeFinalAtomic(w_err)) {
            std::fprintf(stderr, "[timing-witness] %s\n", w_err.c_str());
            if (exit_code == 0) exit_code = 4;
        }
    }
    std::printf("Engine safely shut down.\n");
#ifdef _WIN32
    g_teardown_done.store(true);        // lets a pending console-close handler return
#endif
    return exit_code; // release_gil reacquires the GIL before Python finalises
}
