// Runs the C++ gaze + hand ports (the gaze .dll models and the compiled hand forest) on landmark recordings
// written by run_parity.py, and prints one result line per frame:
//   gaze frame: "yaw_deg pitch_deg state"     hand frame: "x y state"
//   usage: core_parity_check <recording.txt> <gaze models dir>
//
// Input text format:
//   S                        start a new gaze sequence (fresh GazeNative: calibration starts over)
//   F W H n  x y z ...       face frame without timestamp (n = 484 or 487, or 0 = no face)
//   FT W H ts_ms n x y z ... face frame with explicit timestamp ms (n = 484 or 487, or 0 = no face)
//   SA                       start a new gaze sequence in BlinkMode::AdaptiveMl; its FA frames print one longer line:
//                            "yaw pitch state detector_mode norm_l norm_r score_l score_r  4 smoothed probabilities"
//   FA W H ts_ms capture_s n x y z ...   face frame of such a sequence (capture_s = -1: none)
//   X                        start a new bare 51-feature extractor + hysteresis (doubles in, no landmarks)
//   XF t nl nr bs0..bs7 sy pitch yaw     one step; prints the 51 float32 features, then the 4 probabilities and the state
//   XR                       face lost: clears the extractor's trailing windows and the hysteresis; prints nothing
//   K                        prints the adaptive constants and the pinned model digest
//   H W H n  x y z ...       hand frame  (n = 42 packed image+world landmarks, or 0 = no hand; ONE stateful tracker)
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <memory>
#include <string>
#include <vector>

#include "forest.hpp"
#include "gaze_math.hpp"
#include "tl_model.hpp"
#include "hand_math.hpp"

int main(int argc, char** argv) {
    if (argc < 3) { std::fprintf(stderr, "usage: core_parity_check <recording.txt> <gaze models dir>\n"); return 2; }
    std::ifstream in(argv[1]);
    if (!in) { std::fprintf(stderr, "cannot open %s\n", argv[1]); return 2; }

    const std::string dir = argv[2];
    std::unique_ptr<core::TlForest> wink;
    std::unique_ptr<core::TlRegressor> pitch, yaw;
    std::unique_ptr<core::TlAdaptiveBlink> adaptive;
    try {
        wink.reset(new core::TlForest(dir + "/gesture_model.dll"));
        pitch.reset(new core::TlRegressor(dir + "/gaze_pitch.dll"));
        yaw.reset(new core::TlRegressor(dir + "/gaze_yaw.dll"));
        adaptive.reset(new core::TlAdaptiveBlink(dir + "/" + core::TlAdaptiveBlink::kFileName));
    } catch (const std::exception& e) { std::fprintf(stderr, "%s\n", e.what()); return 2; }
    auto newGaze = [&] { return std::unique_ptr<core::GazeNative>(new core::GazeNative(wink.get(), pitch.get(), yaw.get())); };
    std::unique_ptr<core::GazeNative> gaze = newGaze();
    core::Adaptive51StreamExtractor extractor;
    core::MulticlassProbHysteresis hysteresis;
    core::TreeliteHandModel hand_model;
    core::HandNative hand(&hand_model);
    std::vector<float> pts;
    std::string tag;
    while (in >> tag) {
        if (tag == "S") { gaze = newGaze(); continue; }
        if (tag == "SA") {
            gaze.reset(new core::GazeNative(wink.get(), pitch.get(), yaw.get(), 30, 10, core::BlinkMode::AdaptiveMl, adaptive.get()));
            continue;
        }
        if (tag == "X")  { extractor.reset(); hysteresis.reset(); continue; }
        if (tag == "XR") { extractor.resetTemporalWindows(); hysteresis.reset(); continue; }
        if (tag == "K") {
            namespace k = core::adaptive_blink;
            std::printf("%.17g %.17g %.17g %d %d %.17g %.17g %.17g %.17g %.17g %s\n", k::kStartupS, k::kEmaTauS,
                        k::kFastCatchupTauS, k::kFastCatchupMinOpen, k::kStartupMinOpen, k::kMaxGapS, k::kWinkEnter,
                        k::kClosureEnter, k::kExitThresh, k::kHystEmaTauS, core::TlAdaptiveBlink::kSha256);
            continue;
        }
        if (tag == "XF") {
            double t, nl, nr, bs[8], sy, hp, hy;
            in >> t >> nl >> nr;
            for (double& v : bs) in >> v;
            in >> sy >> hp >> hy;
            if (!in) { std::fprintf(stderr, "truncated recording\n"); return 2; }
            float f[core::kAdaptiveBlinkFeatures];
            double p[core::kBlinkClasses];
            extractor.step(t, nl, nr, bs, sy, hp, hy, f);
            adaptive->predictProba(f, p);
            for (float v : f) std::printf("%.9g ", double(v));
            for (double v : p) std::printf("%.17g ", v);
            std::printf("%d\n", hysteresis.step(p, t));
            continue;
        }
        int W = 0, H = 0, n = 0;
        int64_t ts_ms = -1;
        double capture_s = -1.0;
        if (tag == "FA") {
            in >> W >> H >> ts_ms >> capture_s >> n;
        } else if (tag == "FT") {
            in >> W >> H >> ts_ms >> n;
        } else {
            in >> W >> H >> n;
        }
        pts.assign(size_t(n) * 3, 0.f);
        for (auto& v : pts) in >> v;
        if (!in) { std::fprintf(stderr, "truncated recording\n"); return 2; }
        if (tag == "FA") {
            core::BlinkDiagRow row;
            const core::ModuleOut o = gaze->process(pts.data(), n, W, H, nullptr, ts_ms, &row, capture_s);
            const double* e = gaze->adaptiveEma();
            std::printf("%.9g %.9g %d %s %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g\n", o.yaw_deg, o.pitch_deg, o.state,
                        row.detector_mode, row.norm_ear_l, row.norm_ear_r, row.score_l, row.score_r, e[0], e[1], e[2], e[3]);
            continue;
        }
        const bool is_face = (tag == "F" || tag == "FT");
        core::ModuleOut o = is_face ? gaze->process(pts.data(), n, W, H, nullptr, ts_ms)
                                    : hand.process(pts.data(), n);
        if (is_face) std::printf("%.9g %.9g %d\n", o.yaw_deg, o.pitch_deg, o.state);
        else         std::printf("%.9g %.9g %d\n", double(o.x), double(o.y), o.state);
    }
    return 0;
}
