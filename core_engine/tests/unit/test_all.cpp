// Unit tests for the header-only parts of the core engine. No camera, no Python, no OpenCV.
//   build + run:  ctest --output-on-failure      (or run core_unit_tests directly)
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <memory>
#include <optional>
#include <random>
#include <sstream>
#include <string>
#include <vector>

#include "build_paths.hpp"
#include "forest.hpp"
#include "frame_clock.hpp"
#include "gaze_math.hpp"
#include "hand_math.hpp"
#include "hand7_dll_model.hpp"
#include "euro_builtin.hpp"
#include "freshness_gate.hpp"
#include "tl_model.hpp"
#include "tracking_types.hpp"

using namespace core;

static int g_checks = 0, g_failed = 0;
#define CHECK(c) do { ++g_checks; if (!(c)) { ++g_failed; std::printf("    FAIL %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)
#define CHECK_NEAR(a, b, eps) do { ++g_checks; const double _a = (a), _b = (b); \
    if (!(std::fabs(_a - _b) <= (eps))) { ++g_failed; std::printf("    FAIL %s:%d  %s = %.9g, expected %.9g (+-%g)\n", \
    __FILE__, __LINE__, #a, _a, _b, double(eps)); } } while (0)

static double sq(double v) { return v * v; }

// ======================================================================= 1-Euro filter
static void t_filter_calms_jitter() {
    OneEuroPoint f(1.0, 8.0, 1.0);
    std::mt19937 g(1);
    std::normal_distribution<double> noise(0.0, 0.01);
    double raw = 0, filt = 0;
    int n = 0;
    for (int i = 0; i < 900; ++i) {
        double x = 0.5 + noise(g), y = 0.5 + noise(g);
        const double rx = x, ry = y;
        f.filter(x, y, i / 60.0);
        if (i >= 120) { raw += sq(rx - 0.5) + sq(ry - 0.5); filt += sq(x - 0.5) + sq(y - 0.5); ++n; }
    }
    const double reduction = std::sqrt(filt / n) / std::sqrt(raw / n);
    std::printf("    stationary jitter: filtered/raw RMS = %.3f\n", reduction);
    CHECK(reduction < 0.35);                       // jitter at least ~3x smaller when still
}
static void t_filter_follows_fast_motion() {
    OneEuroPoint f(1.0, 8.0, 1.0);
    double lag_at_end = 0;
    for (int i = 0; i <= 60; ++i) {                // 0.2 -> 0.8 in one second (0.6 units/s)
        double x = 0.2 + 0.6 * i / 60.0, y = 0.5;
        const double truth = x;
        f.filter(x, y, i / 60.0);
        lag_at_end = truth - x;
    }
    std::printf("    lag at 0.6 units/s: %.4f units\n", lag_at_end);
    CHECK(lag_at_end >= 0.0);
    CHECK(lag_at_end < 0.06);
}
static void t_filter_reset_and_edges() {
    OneEuroPoint f;
    double x = 0.3, y = 0.7;
    f.filter(x, y, 1.0);
    CHECK_NEAR(x, 0.3, 1e-12);                     // first sample passes through
    x = 0.9; y = 0.1; f.filter(x, y, 1.0);         // same timestamp twice: must not produce NaN/inf
    CHECK(std::isfinite(x) && std::isfinite(y));
    f.reset();
    x = 0.55; y = 0.45; f.filter(x, y, 50.0);
    CHECK_NEAR(x, 0.55, 1e-12);                    // after reset: raw again
}

// ======================================================================= hand maths
// Golden features: world landmarks -> 24 features, computed by the REAL hand_features.extract_features().
struct HandGolden { float world[63]; double feats[24]; };
static const HandGolden kGolden[] = {
    // open
    { { 0.00110675697f, -0.000126171944f, -0.00919817667f, -0.0141807282f, -0.0073402985f, -0.0165296365f, -0.030513458f, -0.019961495f, -0.00282992679f, -0.0475788377f, -0.0269586295f, 0.00412868103f, -0.0606086701f, -0.0380958542f, 0.0105680851f, -0.020182658f, -0.0597104169f, 0.00154663541f, -0.0202187002f, -0.0695094019f, -0.00409329776f, -0.0219956338f, -0.0861557424f, -0.0100512365f, -0.0179338865f, -0.101912737f, 0.00351059809f, -0.000466845057f, -0.0605115779f, 0.0182718318f, -0.00236289366f, -0.0733739212f, 0.000529742218f, -0.000662581762f, -0.0913809463f, -0.00943582412f, 0.00113642623f, -0.100136541f, -0.00829881895f, 0.0166899897f, -0.055318635f, 0.014786968f, 0.0148599464f, -0.0691492185f, 0.00123572291f, 0.0153776025f, -0.0867424458f, -0.0161029156f, 0.0142701864f, -0.102304727f, -0.000352199073f, 0.0272060391f, -0.0527299494f, -0.00984069332f, 0.0244030301f, -0.0682522357f, -0.00885786489f, 0.0289339367f, -0.0814212263f, -0.00682213111f, 0.0247279499f, -0.0951577425f, -0.00924281497f },
      { 121.76450293007612, 161.21982373551467, 162.95014248606944, 136.2349570247485, 168.3737885602184, 117.58134459353332, 101.55231223191684, 153.13225149723351, 143.40311611232858, 109.81268663278381, 173.39818489005131, 90.012710002022033, 143.15703497996313, 150.56080879193419, 139.92887935614345, 1.16178249322065, 1.3493379777879997, 1.4955314663193999, 1.5755405911357667, 1.1318472711697536, 1.5721998713439151, 1.5071790481876377, 1.5582294070655003, 1.4756659033756514 } },
      // pinch
      { { 0.00380237447f, 0.000958236284f, -0.0158729609f, -0.000732940389f, -0.0245043766f, 0.00425710389f, -0.00658590114f, -0.0503646843f, -0.0131975142f, -0.0138670169f, -0.0775868669f, -0.00312814349f, -0.0146623645f, -0.101450101f, 0.000774032844f, -0.0142487083f, -0.0594291799f, -0.00393830892f, -0.0186128747f, -0.0739685073f, -0.00259263394f, -0.0180305708f, -0.0858322755f, 0.0123245558f, -0.0178912189f, -0.100555584f, -0.00457581924f, 0.00173734035f, -0.059077207f, -0.0116170598f, 0.0036532681f, -0.0736036599f, -0.0181085151f, 0.00141988765f, -0.091538243f, -0.00272307079f, 0.00158644177f, -0.103738435f, -0.000425846723f, 0.0150209498f, -0.0599246547f, 0.00654540304f, 0.0171857886f, -0.0739674717f, -0.00189079857f, 0.0150648095f, -0.0903278589f, -0.00562709244f, 0.0139821963f, -0.0988183022f, -0.00879729446f, 0.0264927577f, -0.051553525f, -0.00595554337f, 0.0251718443f, -0.0654118285f, 0.00375587633f, 0.0282479469f, -0.0825550035f, -0.00610315893f, 0.0272379387f, -0.0974131674f, -0.000255912775f },
        { 108.70557678417542, 126.93683558344802, 163.65212480065196, 174.34313340977394, 130.83643341387958, 79.573523381886673, 150.56490643667419, 114.27422163143959, 149.44900595091454, 129.36868653386085, 156.67788762945261, 172.43622903023098, 143.68582575607846, 113.92516718596481, 127.28209944396012, 0.10481991439204144, 0.27320731510105678, 0.5034047068255304, 0.69920060993438915, 1.7499194383524095, 1.7339123010754212, 1.7577317549336526, 1.669565601139924, 1.6991146387336333 } },
        // fist
        { { 0.000966492516f, 0.00205807108f, -0.0160149913f, -0.0167447701f, -0.00798724499f, 0.0200047512f, -0.0262461603f, -0.0180300009f, 0.00649224594f, -0.0470900424f, -0.0240997039f, -0.0108193355f, -0.0642089248f, -0.0371614024f, 0.00908213295f, -0.0156223392f, -0.0590289347f, 0.0147582376f, -0.0137364026f, -0.0499342792f, -0.0242707133f, -0.00911509991f, -0.0366300344f, -0.00377840386f, -0.00923610479f, -0.0290733799f, -0.00416108686f, -0.000190186125f, -0.0617207177f, 0.00649367133f, -0.000164033248f, -0.0455427393f, -0.00160034059f, 0.00254163588f, -0.0395390131f, -0.00267727068f, 0.00233879429f, -0.0373536311f, -0.000393859518f, 0.0167145263f, -0.0617957301f, 0.0162149146f, 0.0148846479f, -0.0490495227f, 0.0194034074f, 0.00979780592f, -0.0411561802f, -0.00379936979f, 0.00915776379f, -0.0319104567f, -0.0105931256f, 0.0268922411f, -0.0483496934f, 0.0276235845f, 0.0242683925f, -0.0437278636f, -0.0123810787f, 0.0175593048f, -0.0345505252f, -0.00552758807f, 0.0130423168f, -0.0312857479f, 0.000587178918f },
          { 74.217902209342085, 156.67744640191503, 96.45845256423047, 50.715223252466274, 47.801038705286189, 119.3173463266907, 7.1961787533708419, 151.33655824774527, 118.58771810898884, 40.395622036428684, 96.212990677067026, 144.39726946124134, 44.848623093230479, 66.436665958806472, 158.48653667036291, 0.84443565056816672, 0.99372099836180749, 1.1256043922132055, 1.15218936958837, 1.1841272502696594, 0.51503864709430902, 0.62705930007845656, 0.52274181656391272, 0.57886819471331419 } }
};
static void t_hand_features_match_python() {
    for (const HandGolden& g : kGolden) {
        double f[kHandFeatures];
        handFeatures(g.world, f);
        for (int i = 0; i < kHandFeatures; ++i) CHECK_NEAR(f[i], g.feats[i], 1e-9 * (1.0 + std::fabs(g.feats[i])));
    }
    float same[63];                                          // degenerate: all points equal -> palm = 1, angles = 0
    for (float& v : same) v = 0.1f;
    double f[kHandFeatures];
    handFeatures(same, f);
    for (int i = 0; i < kHandFeatures; ++i) CHECK_NEAR(f[i], 0.0, 1e-12);
}

// 42 packed landmarks: image points (cursor) then world points (features)
struct Packed {
    float p[kHandPacked * 3];
    Packed() {
        for (float& v : p) v = 0.f; for (int i = 0; i < kHandPacked; ++i) { p[3 * i + 2] = 0.f; }
        set(8, .42f, .25f); set(5, .40f, .55f); set(4, .30f, .55f); for (int i = 0; i < 21; ++i) w(i, 0.01f * i, 0.02f * (i % 5), 0.f);
    }
    void set(int i, float x, float y) { p[3 * i] = x; p[3 * i + 1] = y; }
    void w(int i, float x, float y, float z) { p[3 * (21 + i)] = x; p[3 * (21 + i) + 1] = y; p[3 * (21 + i) + 2] = z; }
};

static HandNative makeHand(IHandModel& m, int& calls, const HandParams& hp = HandParams()) { (void)calls; return HandNative(&m, hp); }

static void t_hand_vote_gate_grace() {
    int cls = 0; double conf = 1.0;
    LambdaHandModel model([&](const double*, int& c, double& p) { c = cls; p = conf; });
    int dummy = 0;
    HandNative h = makeHand(model, dummy);
    Packed pk;

    ModuleOut o = h.process(pk.p, kHandPacked);               // cursor = image landmark 8, clamped
    CHECK(o.ok && o.detected() && o.state == 0);
    CHECK_NEAR(o.x, 0.42, 1e-6); CHECK_NEAR(o.y, 0.25, 1e-6);

    cls = 1; conf = 0.54;                                      // below 0.55: votes Neutral
    for (int i = 0; i < 5; ++i) o = h.process(pk.p, kHandPacked);
    CHECK(o.state == 0);
    conf = 0.55;                                               // exactly at the gate: counts
    o = h.process(pk.p, kHandPacked);  CHECK(o.state == 0);    // window 0,0,0,0,1 -> still neutral
    o = h.process(pk.p, kHandPacked);  CHECK(o.state == 0);    // 0,0,0,1,1
    o = h.process(pk.p, kHandPacked);  CHECK(o.state == 1);    // 0,0,1,1,1 -> majority pinch (3 frames)

    cls = 2;                                                   // tie: window 0,1,1,2,2? -> first seen among equals
    o = h.process(pk.p, kHandPacked);                          // 0,1,1,1,2 -> 1
    CHECK(o.state == 1);
    o = h.process(pk.p, kHandPacked);                          // 1,1,1,2,2 -> 1
    CHECK(o.state == 1);
    o = h.process(pk.p, kHandPacked);                          // 1,1,2,2,2 -> 2
    CHECK(o.state == 2);

    for (int i = 0; i < 6; ++i) { o = h.process(nullptr, 0); CHECK(o.ok && o.detected() && o.state == 2); }   // held
    o = h.process(nullptr, 0);                                 // 7th miss: genuine loss
    CHECK(o.ok && !o.detected() && o.state == 0);
    o = h.process(pk.p, kHandPacked);                          // votes were cleared: one frame decides
    CHECK(o.state == 2);

    CHECK(!h.process(pk.p, 10).ok);                            // bridge error: not ok, no state change
    CHECK(h.process(pk.p, kHandPacked).ok);
}

// 7-class host policy: same case table as
// ai_pipeline/hand_kinematics/hand7/tests/test_hand7_policy_chain.py (keep in sync).
static void t_hand7_policy() {
    const double fist[7] = {0.0, 0.0, 0.95, 0.0, 0.05, 0.0, 0.0};
    const double open[7] = {0.95, 0.0, 0.0, 0.0, 0.05, 0.0, 0.0};
    const double palm[7] = {0.05, 0.90, 0.02, 0.0, 0.03, 0.0, 0.0};
    const double foreign[7] = {0.0, 0.0, 0.0, 0.2, 0.0, 0.8, 0.0};
    const double low[7] = {0.0, 0.0, 0.45, 0.0, 0.55, 0.0, 0.0};
    auto run = [](Hand7Policy& policy, const double* p, int& state, int& raw, double& conf) {
        policy.update(p, state, raw, conf);
        return state;
    };

    Hand7Policy policy;
    int state = 0, raw = 0; double conf = 0.0;
    const int expect_fist_run[7] = {0, 0, 0, 0, 2, 2, 2};
    for (int i = 0; i < 7; ++i) CHECK(run(policy, fist, state, raw, conf) == expect_fist_run[i]);

    policy.reset();
    for (int i = 0; i < 6; ++i) CHECK(run(policy, open, state, raw, conf) == 0);

    policy.reset();
    CHECK(run(policy, palm, state, raw, conf) == 0); CHECK(raw == 1);

    policy.reset();
    for (int i = 0; i < 8; ++i) CHECK(run(policy, foreign, state, raw, conf) != 2);

    policy.reset();
    for (int i = 0; i < 5; ++i) run(policy, fist, state, raw, conf);
    CHECK(run(policy, low, state, raw, conf) == 2);            // low-confidence blip keeps stable fist
    CHECK(run(policy, fist, state, raw, conf) == 2);

    // Ahmed's case: 10 fist frames, loss reset, 6 open frames -> every one is 0.
    policy.reset();
    for (int i = 0; i < 10; ++i) run(policy, fist, state, raw, conf);
    CHECK(state == 2);
    policy.reset();
    for (int i = 0; i < 6; ++i) CHECK(run(policy, open, state, raw, conf) == 0);

    // Short dropout is not a reset: the stable state is kept.
    policy.reset();
    for (int i = 0; i < 5; ++i) run(policy, fist, state, raw, conf);
    CHECK(run(policy, open, state, raw, conf) == 2);
    CHECK(run(policy, open, state, raw, conf) == 2);
}

// Amendment 1(a): optional stay threshold and seven_class output (default OFF keeps t_hand7_policy).
static void t_hand7_policy_stay_and_seven_class() {
    const double fist[7] = {0.0, 0.0, 0.96, 0.02, 0.02, 0.0, 0.0};
    const double dip[7]  = {0.0, 0.0, 0.58, 0.30, 0.12, 0.0, 0.0}; // p2 >= stay 0.55
    const double palm[7] = {0.0, 0.94, 0.02, 0.0, 0.04, 0.0, 0.0};
    Hand7Policy::Config cfg;
    cfg.enter_threshold = 0.75;
    cfg.stay_enabled = true;
    cfg.stay_threshold = 0.55;
    cfg.seven_class = true;
    Hand7Policy p(cfg);
    int state = 0, raw = 0; double conf = 0.0;
    for (int i = 0; i < 5; ++i) p.update_seven(fist, state, raw, conf);
    CHECK(state == hand7_wire::encode(2));  // 102, never legacy 2
    CHECK(hand7_wire::decode(state) == 2);
    p.update_seven(dip, state, raw, conf);
    CHECK(state == hand7_wire::encode(2));  // stay threshold holds fist through a low dip
    CHECK(raw == 2);
    p.reset();
    for (int i = 0; i < 5; ++i) p.update_seven(palm, state, raw, conf);
    CHECK(state == hand7_wire::encode(1));  // 101, never legacy 1 (Pinch)
    CHECK(hand7_wire::decode(state) == 1);
    CHECK(hand7_wire::decode(0) == 0);
    CHECK(hand7_wire::decode(1) == -1);      // legacy Pinch rejected
    CHECK(hand7_wire::decode(2) == -1);      // legacy Fist rejected
    CHECK(hand7_wire::decode(6) == -1);      // raw class rejected
    CHECK(hand7_wire::is_legacy_or_raw(1));
    CHECK(!hand7_wire::is_legacy_or_raw(101));
}

// A self-gating model must not be overridden by the 0.55 gate or a second vote.
namespace {
struct SelfGatingModel : IHandModel {
    int cls = 2;
    double conf = 0.45;
    int resets = 0;
    void classify(const double*, int& c, double& p) override { c = cls; p = conf; }
    const char* name() const override { return "self-gating mock"; }
    bool self_gating() const override { return true; }
    void reset() override { ++resets; }
};
}  // namespace

static void t_hand7_self_gating_gate_and_reset() {
    SelfGatingModel model;
    HandNative h(&model);
    Packed pk;
    ModuleOut o = h.process(pk.p, kHandPacked);
    CHECK(o.state == 2);                                      // 0.45 would have been gated out
    for (int i = 0; i < 5; ++i) o = h.process(pk.p, kHandPacked);
    CHECK(o.state == 2);                                      // no second 5-frame vote
    for (int i = 0; i < 7; ++i) o = h.process(nullptr, 0);     // genuine loss
    CHECK(o.state == 0);
    CHECK(model.resets > 0);                                  // policy reset on Lost
}

// Freshness contract (CORE_ENGINE_INTEGRATION_REPORT): TRACKED / HELD / LOST + missed_frames on every hand result.
static void t_hand_tracking_state_transitions() {
    int cls = 1; double conf = 1.0;
    LambdaHandModel model([&](const double*, int& c, double& p) { c = cls; p = conf; });
    HandNative h(&model);
    Packed pk;
    auto is_lost = [](const ModuleOut& o, int missed) {
        return o.ok && !o.detected() && o.tracking_state == TrackingState::Lost && o.missed_frames == missed &&
               o.x == -1.0f && o.y == -1.0f && o.state == 0;
    };

    for (int i = 1; i <= 10; ++i) CHECK(is_lost(h.process(nullptr, 0), i));       // startup: LOST, never HELD
    ModuleOut fresh = h.process(pk.p, kHandPacked);                                // first observation
    CHECK(fresh.ok && fresh.detected() && fresh.tracking_state == TrackingState::Tracked && fresh.missed_frames == 0);
    CHECK_NEAR(fresh.x, 0.42, 1e-6);                                               // coordinates exactly as before the contract

    ModuleOut o;
    for (int i = 1; i <= 6; ++i) {                                                 // misses 1..6 = HELD, same x, y, state
        o = h.process(nullptr, 0);
        CHECK(o.ok && o.detected() && o.tracking_state == TrackingState::Held && o.missed_frames == i);
        CHECK(o.x == fresh.x && o.y == fresh.y && o.state == fresh.state);         // detected() stays true for ROI / preview
    }
    CHECK(is_lost(h.process(nullptr, 0), 7));                                      // 7th miss: LOST, invalid coordinates
    CHECK(is_lost(h.process(nullptr, 0), 8));
    o = h.process(pk.p, kHandPacked);                                              // reacquisition after LOST
    CHECK(o.tracking_state == TrackingState::Tracked && o.missed_frames == 0 && o.detected());

    for (int i = 0; i < 3; ++i) h.process(nullptr, 0);                             // reacquisition after HELD
    o = h.process(pk.p, kHandPacked);
    CHECK(o.tracking_state == TrackingState::Tracked && o.missed_frames == 0 && h.missedFrames() == 0);

    h.process(nullptr, 0); h.process(nullptr, 0);                                  // bridge error in the middle of a dropout:
    ModuleOut e = h.process(pk.p, 10);                                             // no output, and NO state change
    CHECK(!e.ok && !e.detected() && e.tracking_state == TrackingState::Lost);
    o = h.process(nullptr, 0);
    CHECK(o.tracking_state == TrackingState::Held && o.missed_frames == 3);        // counted 1, 2, (error ignored), 3

    HandNative fresh_tracker(&model);                                              // error at startup: still no track
    CHECK(fresh_tracker.process(pk.p, 10).tracking_state == TrackingState::Lost);
    CHECK(is_lost(fresh_tracker.process(nullptr, 0), 1));

    HandParams no_grace; no_grace.grace_frames = 0;                                // grace 0: the first miss is already LOST
    HandNative g(&model, no_grace);
    g.process(pk.p, kHandPacked);
    CHECK(is_lost(g.process(nullptr, 0), 1));

    CHECK(std::string(toString(TrackingState::Held)) == "HELD");
}

static void t_hand_anchor_clamp_and_fallback() {
    LambdaHandModel model([](const double*, int& c, double& p) { c = 0; p = 1.0; });
    Packed pk;  pk.set(8, 1.4f, -0.2f);
    HandNative tip(&model);
    ModuleOut o = tip.process(pk.p, kHandPacked);
    CHECK_NEAR(o.x, 1.0, 1e-9); CHECK_NEAR(o.y, 0.0, 1e-9);
    HandParams knuckle; knuckle.anchor = HandAnchor::Knuckle;
    HandNative k(&model, knuckle);
    o = k.process(pk.p, kHandPacked);
    CHECK_NEAR(o.x, 0.40, 1e-6); CHECK_NEAR(o.y, 0.55, 1e-6);

    GeometricHandModel g;                                      // no trained model: HandTracker._classify fallback
    double f[kHandFeatures];
    for (double& v : f) v = 1.0;
    f[hand_idx::F_THUMB_TO_INDEX] = 0.2;
    int c = -1; double p = 0;
    g.classify(f, c, p);  CHECK(c == 1 && p == 1.0);           // pinch
    f[hand_idx::F_THUMB_TO_INDEX] = 0.9;
    for (int i = 0; i < 3; ++i) f[hand_idx::F_WRIST_TO_INDEX + i] = 1.0;   // 3 tips < 1.30 -> fist
    f[hand_idx::F_WRIST_TO_INDEX + 3] = 2.0;
    g.classify(f, c, p);  CHECK(c == 2);
    f[hand_idx::F_WRIST_TO_INDEX + 2] = 2.0;                   // only 2 -> neutral
    g.classify(f, c, p);  CHECK(c == 0);
}

// ======================================================================= gaze maths
// 478 landmarks (+ the head-pose matrix rows) with both eyes drawn so that the Eye Aspect Ratio equals the requested value.
struct FacePts {
    std::vector<float> p = std::vector<float>(GazeNative::kPacked * 3, 0.f);
    static constexpr int W = 640, H = 480;
    int count() const { return static_cast<int>(p.size() / 3); }
    void set(int i, double x, double y) { p[3 * i] = float(x); p[3 * i + 1] = float(y); p[3 * i + 2] = 0.f; }
    void setPose(const float(&m)[16]) { for (int i = 0; i < 16; ++i) p[3 * GazeNative::kFacePoints + i] = m[i]; }
    void setBlendshapes(const float(&bs)[8], float sentinel = GazeNative::kBlendshapeMarker) {
        p.resize(GazeNative::kPackedWithBlendshapes * 3, 0.f);
        const size_t base = static_cast<size_t>(GazeNative::kPacked) * 3;
        for (int i = 0; i < 8; ++i) p[base + static_cast<size_t>(i)] = bs[i];
        p[base + 8] = sentinel;
    }
    void eye(const int(&i)[6], double x0, double y0, double ear) {
        const double w = 64.0;                             // eye width in pixels
        const double v = ear * w;                          // each vertical gap in pixels
        set(i[0], x0 / W, y0 / H);       set(i[3], (x0 + w) / W, y0 / H);
        set(i[1], (x0 + w / 3) / W, (y0 - v / 2) / H);  set(i[5], (x0 + w / 3) / W, (y0 + v / 2) / H);
        set(i[2], (x0 + 2 * w / 3) / W, (y0 - v / 2) / H); set(i[4], (x0 + 2 * w / 3) / W, (y0 + v / 2) / H);
    }
    FacePts(double l_ear, double r_ear, double scale = 1.0) {
        for (int i = 0; i < 478; ++i) set(i, 0.5 + 0.0004 * (i % 40 - 20) * scale, 0.5 + 0.0005 * (i / 40 - 6) * scale);
        const int L[6] = { 33, 160, 158, 133, 153, 144 }, R[6] = { 362, 385, 387, 263, 373, 380 };
        eye(L, 200, 200, l_ear);
        eye(R, 380, 200, r_ear);
        set(159, 232.0 / W, (200 - l_ear * 64 / 2) / H);   set(145, 232.0 / W, (200 + l_ear * 64 / 2) / H);   // vertical bounds
        set(386, 412.0 / W, (200 - r_ear * 64 / 2) / H);   set(374, 412.0 / W, (200 + r_ear * 64 / 2) / H);
        set(468, 232.0 / W, 200.0 / H);    set(473, 412.0 / W, 200.0 / H);                                    // irises centred
        const float identity[16] = { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 };
        setPose(identity);
    }
};
// Models for the tests: the wink classifier records its features, the pitch/yaw regressors return constants.
struct GazeRig {
    std::vector<float> wink_in = std::vector<float>(kGazeFeatures, -1.f), pose_in = std::vector<float>(kPoseFeatures, -1.f);
    int wink_calls = 0;
    double pitch_out = 0.0, yaw_out = 0.0;
    LambdaForest wink{ [this](const float* f) { for (int i = 0; i < kGazeFeatures; ++i) wink_in[i] = f[i]; ++wink_calls; return 0; } };
    LambdaRegressor pitch{ [this](const float* f) { for (int i = 0; i < kPoseFeatures; ++i) pose_in[i] = f[i]; return pitch_out; } };
    LambdaRegressor yaw{ [this](const float*) { return yaw_out; } };
    GazeNative g;
    explicit GazeRig(BlinkMode mode = BlinkMode::Hybrid, IProbClassifier* adaptive = nullptr)
        : g(&wink, &pitch, &yaw, 30, 10, mode, adaptive) {}
    ModuleOut run(const FacePts& f, int64_t ts_ms = -1, BlinkDiagRow* bdiag = nullptr, double capture_s = -1.0) {
        return g.process(f.p.data(), f.count(), FacePts::W, FacePts::H, nullptr, ts_ms, bdiag, capture_s);
    }
    void calibrate(const FacePts& f) { for (int i = 0; i < 30; ++i) run(f, (i + 1) * 33); }
};
static bool all_angles_nan(const ModuleOut& o) {
    return std::isnan(o.yaw_deg) && std::isnan(o.pitch_deg) && std::isnan(o.head_yaw_deg) && std::isnan(o.head_pitch_deg);
}
static void t_gaze_calibration_and_features() {
    GazeRig r(BlinkMode::LegacyForest);
    FacePts open(0.30, 0.30);
    for (int i = 0; i < 29; ++i) {
        ModuleOut o = r.run(open);
        CHECK(!o.detected() && o.state == -1);                             // calibrating: no pointer (x = y = -1) ...
        CHECK(all_angles_nan(o));                                          // ... and NaN angles (the Python's INVALID_ANGLE)
    }
    CHECK(r.wink_calls == 0 && !r.g.calibrated());
    ModuleOut o = r.run(open);                                             // 30th calibration frame still reports -1
    CHECK(o.state == -1 && r.g.calibrated());
    CHECK(o.x == -1.0f && o.y == -1.0f && all_angles_nan(o));              // the completing frame is still "calibrating"
    for (int i = 0; i < 12; ++i) o = r.run(open);
    CHECK(o.state == 0 && r.wink_calls == 12);
    CHECK_NEAR(r.wink_in[0], 1.0, 1e-4);                                   // normalised EAR (open) = 1
    CHECK_NEAR(r.wink_in[1], 1.0, 1e-4);                                   // rolling min
    CHECK_NEAR(r.wink_in[2], 0.0, 1e-8);                                   // rolling variance
    CHECK_NEAR(r.wink_in[3], 1.0, 1e-4);
    CHECK_NEAR(r.pose_in[0], 0.5, 1e-5);                                   // irises centred: x ratio 0.5 ...
    CHECK_NEAR(r.pose_in[1], 0.0, 1e-5);                                   // ... on the corner line: y ratio 0
    CHECK_NEAR(r.pose_in[2], 0.0, 1e-5);                                   // identity matrix: no head rotation
    FacePts wink(0.075, 0.30);                                             // left eye closes to 25 % of its resting EAR
    r.run(wink);
    CHECK_NEAR(r.wink_in[0], 0.25, 1e-3);
    CHECK_NEAR(r.wink_in[3], 1.0, 1e-3);
    CHECK_NEAR(r.wink_in[1], 0.25, 1e-3);                                  // min over the window drops immediately

    // Default BlinkMode::Hybrid calibrates in 30 frames and does not invoke legacy forest
    GazeRig rh;
    rh.calibrate(open);
    CHECK(rh.g.calibrated() && rh.wink_calls == 0);
    ModuleOut oh = rh.run(open, 1000);
    CHECK(oh.detected() && oh.state == 0 && rh.wink_calls == 0);
}
static void t_gaze_no_face_and_recalibrate() {
    GazeRig r;
    ModuleOut none = r.g.process(nullptr, 0, 640, 480);
    CHECK(none.ok && !none.detected() && none.state == 0 && none.x == -1.0f && none.y == -1.0f && all_angles_nan(none));
    std::vector<float> few(100 * 3, 0.f);
    CHECK(!r.g.process(few.data(), 100, 640, 480).detected());             // too few landmarks
    FacePts open(0.3, 0.3);
    CHECK(!r.g.process(open.p.data(), GazeNative::kFacePoints, 640, 480).detected());   // landmarks but no head-pose matrix = no face
    r.calibrate(open);
    CHECK(r.g.calibrated());
    r.g.recalibrate();
    CHECK(!r.g.calibrated());
    CHECK(r.run(open).state == -1);
}
// EarFeatureState.update(): frames whose raw EAR is not above 1e-6 (either eye) do not count towards the 30.
static void t_gaze_calibration_ignores_zero_ear() {
    GazeRig r;
    FacePts zero(0.0, 0.0), half_zero(0.30, 0.0), open(0.30, 0.30);
    for (int i = 0; i < 40; ++i) { r.run(zero); r.run(half_zero); }
    CHECK(!r.g.calibrated());                                              // 80 bad frames: nothing accumulated
    for (int i = 0; i < 29; ++i) r.run(open);
    CHECK(!r.g.calibrated());
    r.run(zero);                                                           // a bad frame in the middle is simply skipped
    CHECK(!r.g.calibrated());
    r.run(open);
    CHECK(r.g.calibrated());                                               // exactly 30 GOOD frames
}
// EarFeatureState.reset_tracking_state(): face lost -> history cleared; unfinished calibration restarts; finished one kept.
static void t_gaze_face_loss_resets_tracking_state() {
    {   // unfinished calibration restarts, and the baseline is built only from the frames after the loss
        GazeRig r(BlinkMode::LegacyForest);
        FacePts dim(0.15, 0.15), open(0.30, 0.30);
        for (int i = 0; i < 20; ++i) r.run(dim);
        ModuleOut lost = r.g.process(nullptr, 0, 640, 480);
        CHECK(lost.state == 0 && !lost.detected() && all_angles_nan(lost));
        for (int i = 0; i < 29; ++i) r.run(open);
        CHECK(!r.g.calibrated());                                          // the 20 old frames did NOT count
        r.run(open);
        CHECK(r.g.calibrated());
        r.run(open);
        CHECK_NEAR(r.wink_in[0], 1.0, 1e-4);                               // baseline 0.30 only (a mixed baseline would give ~1.5)
    }
    {   // calibrated: the rolling window is cleared, the baseline survives
        GazeRig r(BlinkMode::LegacyForest);
        FacePts open(0.30, 0.30), wink(0.075, 0.30);
        r.calibrate(open);
        r.run(open);
        r.run(wink);
        CHECK_NEAR(r.wink_in[1], 0.25, 1e-3);                              // window min holds the wink
        r.g.process(nullptr, 0, 640, 480);                                 // face lost
        CHECK(r.g.calibrated());
        r.run(open);
        CHECK_NEAR(r.wink_in[1], 1.0, 1e-4);                               // stale wink gone from the window
        CHECK_NEAR(r.wink_in[2], 0.0, 1e-8);
        CHECK_NEAR(r.wink_in[0], 1.0, 1e-4);                               // same baseline as before the loss
    }
}
// The freshness fields are hand-only: gaze results leave them unset, so nothing downstream reinterprets gaze.
static void t_gaze_has_no_freshness_fields() {
    GazeRig r;
    FacePts open(0.30, 0.30);
    ModuleOut o = r.run(open);                                             // calibrating
    CHECK(!o.tracking_state.has_value() && o.missed_frames == 0);
    r.calibrate(open);
    o = r.run(open);                                                       // running
    CHECK(o.detected() && !o.tracking_state.has_value() && o.missed_frames == 0);
    o = r.g.process(nullptr, 0, 640, 480);                                 // no face
    CHECK(!o.tracking_state.has_value() && o.missed_frames == 0);
}
static void t_gaze_ratio_follows_iris() {
    GazeRig r;
    FacePts f(0.3, 0.3);
    r.calibrate(f);
    f.set(468, 216.0 / FacePts::W, 190.0 / FacePts::H);                    // left iris: a quarter along the eye, 10 px above the corner line
    r.run(f);
    CHECK_NEAR(r.pose_in[0], 0.375, 1e-5);                                 // mean of 0.25 (left) and 0.5 (right)
    CHECK_NEAR(r.pose_in[1], -0.5 * (10.0 / 480.0) / (64.0 / 640.0), 1e-5);   // above the line is negative; measured in NORMALISED units like the Python: mean of that and 0
}
static void t_head_pose_angles() {
    constexpr double D = 3.14159265358979323846 / 180.0;
    double p, y, ro;
    const float id[16] = { 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 };
    GazeNative::headPose(id, p, y, ro);
    CHECK_NEAR(p, 0.0, 1e-9); CHECK_NEAR(y, 0.0, 1e-9); CHECK_NEAR(ro, 0.0, 1e-9);
    const float c30 = float(std::cos(30 * D)), s30 = float(std::sin(30 * D));        // 30 deg about Y (yaw)
    const float ry[16] = { c30, 0, s30, 0, 0, 1, 0, 0, -s30, 0, c30, 0, 0, 0, 0, 1 };
    GazeNative::headPose(ry, p, y, ro);
    CHECK_NEAR(p, 0.0, 1e-4); CHECK_NEAR(y, 30.0, 1e-4); CHECK_NEAR(ro, 0.0, 1e-4);
    const float c20 = float(std::cos(20 * D)), s20 = float(std::sin(20 * D));        // 20 deg about X (pitch)
    const float rx[16] = { 1, 0, 0, 0, 0, c20, -s20, 0, 0, s20, c20, 0, 0, 0, 0, 1 };
    GazeNative::headPose(rx, p, y, ro);
    CHECK_NEAR(p, 20.0, 1e-4); CHECK_NEAR(y, 0.0, 1e-4); CHECK_NEAR(ro, 0.0, 1e-4);
    const float c10 = float(std::cos(10 * D)), s10 = float(std::sin(10 * D));        // 10 deg about Z (roll)
    const float rz[16] = { c10, -s10, 0, 0, s10, c10, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 };
    GazeNative::headPose(rz, p, y, ro);
    CHECK_NEAR(p, 0.0, 1e-4); CHECK_NEAR(y, 0.0, 1e-4); CHECK_NEAR(ro, 10.0, 1e-4);
    const float lock[16] = { 0, 0, 1, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 0, 1 };      // yaw = 90 deg: gimbal lock branch
    GazeNative::headPose(lock, p, y, ro);
    CHECK_NEAR(y, 90.0, 1e-9); CHECK_NEAR(ro, 0.0, 1e-9);
}
static void t_gaze_adds_head_pose_and_outputs_raw() {
    GazeRig r;
    FacePts f(0.3, 0.3);
    const float c30 = float(std::cos(30 * 3.14159265358979323846 / 180)), s30 = float(std::sin(30 * 3.14159265358979323846 / 180));
    const float ry[16] = { c30, 0, s30, 0, 0, 1, 0, 0, -s30, 0, c30, 0, 0, 0, 0, 1 };
    f.setPose(ry);
    r.pitch_out = 5.0; r.yaw_out = -10.0;                                  // pitch=abs_pitch, yaw=rel_yaw
    r.calibrate(f);
    ModuleOut o = r.run(f);                                                // EMA removed: expect exact direct/sum immediately
    CHECK_NEAR(o.head_yaw_deg, 30.0, 1e-4);
    CHECK_NEAR(o.yaw_deg, 20.0, 1e-4);                                     // -10.0 (rel_yaw) + 30.0 (head_yaw)
    CHECK_NEAR(o.pitch_deg, 5.0, 1e-4);                                    // 5.0 (direct abs_pitch)
    CHECK_NEAR(o.x, 0.5 + o.yaw_deg / GazeNative::kSpanDeg, 1e-6);         // the 0..1 pointer for the OS stage
    CHECK_NEAR(o.y, 0.5 - o.pitch_deg / GazeNative::kSpanDeg, 1e-6);       // +pitch (UP) maps toward 0.0
    for (int i = 0; i < 80; ++i) o = r.run(f);
    CHECK_NEAR(o.yaw_deg, 20.0, 0.01);                                     // remains exact

    // Verify non-zero head_pitch is NOT added twice to abs_pitch from gaze_pitch.dll
    const float c15 = float(std::cos(15 * 3.14159265358979323846 / 180)), s15 = float(std::sin(15 * 3.14159265358979323846 / 180));
    const float rx15[16] = { 1, 0, 0, 0, 0, c15, -s15, 0, 0, s15, c15, 0, 0, 0, 0, 1 };
    f.setPose(rx15);
    r.pitch_out = -8.0; r.yaw_out = 2.0;
    GazeDiagRow diag_row;
    const ModuleOut op = r.g.process(f.p.data(), f.count(), FacePts::W, FacePts::H, &diag_row);
    CHECK_NEAR(op.head_pitch_deg, 15.0, 1e-4);
    CHECK_NEAR(op.pitch_deg, -8.0, 1e-4);                                  // stays direct abs_pitch = -8.0 (not -8 + 15 = +7)
    CHECK_NEAR(diag_row.abs_pitch_deg, -8.0, 1e-4);
    CHECK_NEAR(diag_row.rel_pitch_deg, -23.0, 1e-4);                       // abs_pitch - head_pitch = -8 - 15 = -23

    // Directional contract: LEFT->RIGHT increases x, UP->DOWN increases y
    FacePts f0(0.3, 0.3);
    r.pitch_out = 10.0; r.yaw_out = -12.0;                                 // UP-LEFT
    const ModuleOut up_left = r.run(f0);
    r.pitch_out = -10.0; r.yaw_out = 12.0;                                 // DOWN-RIGHT
    const ModuleOut down_right = r.run(f0);
    CHECK(up_left.x < 0.5f && down_right.x > 0.5f && up_left.x < down_right.x);
    CHECK(up_left.y < 0.5f && down_right.y > 0.5f && up_left.y < down_right.y);
}

static bool double_bits_eq(double a, double b) {
    if (std::isnan(a) && std::isnan(b)) return true;
    return std::memcmp(&a, &b, sizeof(double)) == 0;
}
static bool float_bits_eq(float a, float b) {
    if (std::isnan(a) && std::isnan(b)) return true;
    return std::memcmp(&a, &b, sizeof(float)) == 0;
}
static bool module_out_bit_eq(const ModuleOut& a, const ModuleOut& b) {
    return a.ok == b.ok &&
           a.state == b.state &&
           a.tracking_state == b.tracking_state &&
           a.missed_frames == b.missed_frames &&
           float_bits_eq(a.x, b.x) &&
           float_bits_eq(a.y, b.y) &&
           double_bits_eq(a.yaw_deg, b.yaw_deg) &&
           double_bits_eq(a.pitch_deg, b.pitch_deg) &&
           double_bits_eq(a.head_yaw_deg, b.head_yaw_deg) &&
           double_bits_eq(a.head_pitch_deg, b.head_pitch_deg);
}

static double reconstruct_iris_ratio(double c1x, double c1y, double c2x, double c2y, double ix, double iy, bool x_axis) {
    const double bx = c2x - c1x, by = c2y - c1y;
    const double len_sq = bx * bx + by * by;
    if (len_sq < 1e-12) return x_axis ? 0.5 : 0.0;
    const double len = std::sqrt(len_sq);
    const double vx = ix - c1x, vy = iy - c1y;
    const double scale = (vx * bx + vy * by) / len_sq;
    if (x_axis) return scale;
    const double px = vx - scale * bx, py = vy - scale * by;
    const double d = std::sqrt(px * px + py * py) / len;
    return py < 0.0 ? -d : d;
}

static std::vector<std::string> split_csv(const std::string& line) {
    std::vector<std::string> cols;
    std::stringstream ss(line);
    std::string tok;
    while (std::getline(ss, tok, ',')) cols.push_back(tok);
    return cols;
}

static double parse_csv_num(const std::string& s) {
    if (s == "nan" || s == "NaN" || s == "NAN") return std::numeric_limits<double>::quiet_NaN();
    return std::strtod(s.c_str(), nullptr);
}

static std::optional<std::string> env_var_opt(const char* name) {
#ifdef _WIN32
    char buf[4096];
    SetLastError(0);
    const DWORD n = GetEnvironmentVariableA(name, buf, static_cast<DWORD>(sizeof(buf)));
    if (n == 0 && GetLastError() == ERROR_ENVVAR_NOT_FOUND) return std::nullopt;
    if (n >= sizeof(buf)) {
        std::string big(n, '\0');
        const DWORD n2 = GetEnvironmentVariableA(name, &big[0], n);
        big.resize(n2);
        return big;
    }
    return std::string(buf, n);
#else
    const char* v = std::getenv(name);
    if (!v) return std::nullopt;
    return std::string(v);
#endif
}

static std::string resolve_gaze_models_dir() {
    std::string dir;
    if (const auto env_dir = env_var_opt("CORE_GAZE_MODELS_DIR")) {
        dir = *env_dir;
    } else if (core::paths::kAiPipelineDir[0] != '\0') {
        dir = std::string(core::paths::kAiPipelineDir) + "/gaze_intent/models";
    }
    if (dir.empty()) return dir;
    std::error_code ec;
    const std::filesystem::path abs_p = std::filesystem::absolute(std::filesystem::u8path(dir), ec);
    return ec ? dir : abs_p.generic_string();
}

static void run_gaze_diag_off_vs_on_and_csv_reconstruction(
    IForest* wink, IRegressor* pitch, IRegressor* yaw,
    int& out_bit_mismatches, double& out_max_err) {
    GazeNative g_off(wink, pitch, yaw);
    GazeNative g_on(wink, pitch, yaw);

    const auto hdr_cols = split_csv(kGazeDiagCsvHeader);
    CHECK(hdr_cols.size() == 32);
    CHECK(hdr_cols[0] == "frame_id" && hdr_cols[1] == "ts_ms" && hdr_cols[2] == "capture_s" &&
          hdr_cols[3] == "detected" && hdr_cols[4] == "state" && hdr_cols[18] == "norm_x" &&
          hdr_cols[19] == "norm_y" && hdr_cols[31] == "lm473_y");

    int bit_mismatches = 0;
    double overall_max_err = 0.0;

    for (int i = 0; i < 100; ++i) {
        const bool is_loss = (i >= 80 && i < 90);
        const double l_ear = (i == 55 || i == 56) ? 0.08 : 0.30;
        const double r_ear = 0.30;
        FacePts fp(l_ear, r_ear);

        // Sweep iris position and head pose across frames
        const double dx = 6.0 * std::sin(i * 0.13);
        const double dy = 3.0 * std::cos(i * 0.17);
        fp.set(468, (232.0 + dx) / FacePts::W, (200.0 + dy) / FacePts::H);
        fp.set(473, (412.0 + dx) / FacePts::W, (200.0 + dy) / FacePts::H);

        constexpr double D = 3.14159265358979323846 / 180.0;
        const double yaw_rad = (8.0 * std::sin(i * 0.09)) * D;
        const float cy = float(std::cos(yaw_rad)), sy_m = float(std::sin(yaw_rad));
        const float pose[16] = { cy, 0, sy_m, 0,  0, 1, 0, 0,  -sy_m, 0, cy, 0,  0, 0, 0, 1 };
        fp.setPose(pose);

        GazeDiagRow row;
        ModuleOut out_off = is_loss
            ? g_off.process(nullptr, 0, FacePts::W, FacePts::H)
            : g_off.process(fp.p.data(), fp.count(), FacePts::W, FacePts::H);
        ModuleOut out_on = is_loss
            ? g_on.process(nullptr, 0, FacePts::W, FacePts::H, &row)
            : g_on.process(fp.p.data(), fp.count(), FacePts::W, FacePts::H, &row);

        if (!module_out_bit_eq(out_off, out_on)) ++bit_mismatches;

        row.frame_id = uint64_t(i);
        row.ts_ms = int64_t(i * 16 + (i / 3));
        row.capture_s = double(i) * 0.016666667 + 0.000123456;

        const std::string csv_line = formatGazeDiagCsvRow(row);
        const auto c = split_csv(csv_line);
        CHECK(c.size() == 32);

        // Verify capture_s has exact 9 decimal digits after '.'
        const size_t dot = c[2].find('.');
        CHECK(dot != std::string::npos && (c[2].size() - dot - 1) == 9);

        if (is_loss) {
            CHECK(c[3] == "0" && c[4] == "0");
            CHECK(c[18] == "-1" && c[19] == "-1");
            CHECK(std::isnan(parse_csv_num(c[5])) && std::isnan(parse_csv_num(c[14])) && std::isnan(parse_csv_num(c[20])));
        } else if (i < 30) {
            // Calibration frames 0..29
            CHECK(c[3] == "0" && c[4] == "-1");
            CHECK(c[18] == "-1" && c[19] == "-1");
            CHECK(std::isnan(parse_csv_num(c[14])) && std::isnan(parse_csv_num(c[15])) &&
                  std::isnan(parse_csv_num(c[16])) && std::isnan(parse_csv_num(c[17])));
        } else {
            // Active tracked frame: reconstruct all 12 derived columns from the CSV text alone
            CHECK(c[3] == "1");
            const double l_ix_csv = parse_csv_num(c[5]);
            const double r_ix_csv = parse_csv_num(c[6]);
            const double sx_csv   = parse_csv_num(c[7]);
            const double l_iy_csv = parse_csv_num(c[8]);
            const double r_iy_csv = parse_csv_num(c[9]);
            const double sy_csv   = parse_csv_num(c[10]);
            const double hp_csv   = parse_csv_num(c[11]);
            const double hy_csv   = parse_csv_num(c[12]);
            const double hr_csv   = parse_csv_num(c[13]);
            const double rp_csv   = parse_csv_num(c[14]);
            const double ry_csv   = parse_csv_num(c[15]);
            const double ap_csv   = parse_csv_num(c[16]);
            const double ay_csv   = parse_csv_num(c[17]);
            const double nx_csv   = parse_csv_num(c[18]);
            const double ny_csv   = parse_csv_num(c[19]);

            const double lm33_x  = parse_csv_num(c[20]), lm33_y  = parse_csv_num(c[21]);
            const double lm133_x = parse_csv_num(c[22]), lm133_y = parse_csv_num(c[23]);
            const double lm468_x = parse_csv_num(c[24]), lm468_y = parse_csv_num(c[25]);
            const double lm362_x = parse_csv_num(c[26]), lm362_y = parse_csv_num(c[27]);
            const double lm263_x = parse_csv_num(c[28]), lm263_y = parse_csv_num(c[29]);
            const double lm473_x = parse_csv_num(c[30]), lm473_y = parse_csv_num(c[31]);

            const double rec_l_ix = reconstruct_iris_ratio(lm33_x, lm33_y, lm133_x, lm133_y, lm468_x, lm468_y, true);
            const double rec_r_ix = reconstruct_iris_ratio(lm362_x, lm362_y, lm263_x, lm263_y, lm473_x, lm473_y, true);
            const double rec_sx   = 0.5 * (rec_l_ix + rec_r_ix);
            const double rec_l_iy = reconstruct_iris_ratio(lm33_x, lm33_y, lm133_x, lm133_y, lm468_x, lm468_y, false);
            const double rec_r_iy = reconstruct_iris_ratio(lm362_x, lm362_y, lm263_x, lm263_y, lm473_x, lm473_y, false);
            const double rec_sy   = 0.5 * (rec_l_iy + rec_r_iy);

            const float gf[kPoseFeatures] = { float(rec_sx), float(rec_sy), float(hp_csv), float(hy_csv), float(hr_csv) };
            const double rec_ap = pitch->predict(gf);
            const double rec_ry = yaw->predict(gf);
            const double rec_rp = rec_ap - hp_csv;
            const double rec_ay = rec_ry + hy_csv;
            const double rec_nx = double(float(std::max(0.0, std::min(1.0, 0.5 + rec_ay / GazeNative::kSpanDeg))));
            const double rec_ny = double(float(std::max(0.0, std::min(1.0, 0.5 - rec_ap / GazeNative::kSpanDeg))));

            const double errs[12] = {
                std::fabs(l_ix_csv - rec_l_ix), std::fabs(r_ix_csv - rec_r_ix), std::fabs(sx_csv - rec_sx),
                std::fabs(l_iy_csv - rec_l_iy), std::fabs(r_iy_csv - rec_r_iy), std::fabs(sy_csv - rec_sy),
                std::fabs(rp_csv - rec_rp),     std::fabs(ry_csv - rec_ry),
                std::fabs(ap_csv - rec_ap),     std::fabs(ay_csv - rec_ay),
                std::fabs(nx_csv - rec_nx),     std::fabs(ny_csv - rec_ny)
            };
            for (int k = 0; k < 12; ++k) {
                if (errs[k] > overall_max_err) overall_max_err = errs[k];
                CHECK(errs[k] <= 1e-6);
            }
        }
    }
    CHECK(bit_mismatches == 0);
    out_bit_mismatches = bit_mismatches;
    out_max_err = overall_max_err;
}

// Engineer 4 Requirement #9 (Shipped Treelite DLLs):
//   Requires real gesture_model.dll, gaze_pitch.dll, and gaze_yaw.dll from CORE_GAZE_MODELS_DIR (or
//   configured kAiPipelineDir/gaze_intent/models); never silently falls back to stub lambdas.
static void t_gaze_diag_shipped_dlls() {
#ifdef _WIN32
    const std::string dir = resolve_gaze_models_dir();
    CHECK(!dir.empty());

    std::unique_ptr<IForest> wink_owned;
    std::unique_ptr<IRegressor> pitch_owned, yaw_owned;
    bool loaded_real_dlls = false;
    try {
        wink_owned.reset(new TlForest(dir + "/gesture_model.dll"));
        pitch_owned.reset(new TlRegressor(dir + "/gaze_pitch.dll"));
        yaw_owned.reset(new TlRegressor(dir + "/gaze_yaw.dll"));
        loaded_real_dlls = true;
    } catch (const std::exception& e) {
        std::printf("    shipped gaze DLL load failed (dir='%s'): %s\n", dir.c_str(), e.what());
    }
    CHECK(loaded_real_dlls);
    if (!loaded_real_dlls) return;

    int bit_mismatches = 0;
    double max_err = 0.0;
    run_gaze_diag_off_vs_on_and_csv_reconstruction(
        wink_owned.get(), pitch_owned.get(), yaw_owned.get(), bit_mismatches, max_err);
    std::printf("    diag OFF vs ON (shipped DLLs): 100 frames, %d bit mismatches, max_csv_err=%.3g\n",
                bit_mismatches, max_err);
#else
    bool threw = false;
    try {
        TlForest missing("__nonexistent_gaze_models__/gesture_model.dll");
    } catch (const std::runtime_error&) {
        threw = true;
    }
    CHECK(threw);
#endif
}

// Deliberate absent-DLL diagnostic + explicit synthetic fallback verification:
//   (a) Verifies TlForest/TlRegressor throw explicit errors when model DLLs are absent.
//   (b) Exercises synthetic LambdaForest/LambdaRegressor fallback separately without masking shipped DLLs.
static void t_gaze_absent_dll_and_fallback_diag() {
    auto expect_missing_throws = [](auto&& fn) {
        try {
            fn();
            return false;
        } catch (const std::runtime_error& e) {
            return e.what()[0] != '\0';
        }
    };
    CHECK(expect_missing_throws([] { TlForest("__nonexistent_gaze_models__/gesture_model.dll"); }));
    CHECK(expect_missing_throws([] { TlRegressor("__nonexistent_gaze_models__/gaze_pitch.dll"); }));
    CHECK(expect_missing_throws([] { TlRegressor("__nonexistent_gaze_models__/gaze_yaw.dll"); }));

    LambdaForest wink_fb([](const float* f) { return (f[0] < 0.5f && f[3] > 0.7f) ? 1 : 0; });
    LambdaRegressor pitch_fb([](const float* f) { return -10.0 * double(f[1]) - 0.35 * double(f[2]); });
    LambdaRegressor yaw_fb([](const float* f) { return 8.0 * (double(f[0]) - 0.5) - 0.50 * double(f[3]); });

    int bit_mismatches = 0;
    double max_err = 0.0;
    run_gaze_diag_off_vs_on_and_csv_reconstruction(&wink_fb, &pitch_fb, &yaw_fb, bit_mismatches, max_err);
    std::printf("    diag OFF vs ON (explicit fallback): 100 frames, %d bit mismatches, max_csv_err=%.3g\n",
                bit_mismatches, max_err);
}

// ======================================================================= freshness gate (Core -> DSP)
// A filter that records every call, so "HELD never updates the DSP" is provable. Output = 0.5 * input + 0.25 (never equal to the raw value).
struct SpyFilter : IPointFilter {
    struct Call { double x, y, t; };
    std::vector<Call> calls;
    int resets = 0;
    void reset() override { ++resets; }
    void filter(double& x, double& y, double t) override {
        calls.push_back({x, y, t});
        x = 0.5 * x + 0.25;
        y = 0.5 * y + 0.25;
    }
};
static ModuleOut hand_result(TrackingState ts, double x, double y, int missed = 0, int state = 0) {
    ModuleOut o;
    o.ok = true; o.x = float(x); o.y = float(y); o.state = state;
    o.tracking_state = ts; o.missed_frames = missed;
    return o;
}
static bool same_point(const std::optional<GatedPoint>& p, double x, double y) {
    return p && std::fabs(p->x - x) < 1e-12 && std::fabs(p->y - y) < 1e-12;
}

// NEW B: NaN / +-Inf in any packed landmark never becomes a fresh finite pointer (hand tracker + gate + filter).
static void t_nonfinite_never_fresh() {
    LambdaHandModel model([&](const double*, int& c, double& p) { c = 1; p = 1.0; });
    HandNative h(&model);
    SpyFilter spy;
    FreshnessGate gate;
    Packed pk;
    const float bad[3] = { std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::infinity(),
                           -std::numeric_limits<float>::infinity() };
    double t = 1.0;
    for (float b : bad) {
        for (int idx : { 3 * 8, 3 * 8 + 1, 3 * 21 + 5, 3 * 41 + 2 }) {          // index tip x/y, a world point, last z
            Packed q = pk; q.p[idx] = b;
            ModuleOut o = h.process(q.p, kHandPacked);
            CHECK(!o.ok && !o.detected() && o.tracking_state && *o.tracking_state == TrackingState::Lost);
            CHECK(!gate.update(o, spy, true, t += 0.02));
        }
    }
    CHECK(spy.calls.empty());                                                     // DSP never saw an update
    ModuleOut bad_out = hand_result(TrackingState::Tracked, 1.0, 0.4);            // gate guard: non-finite result itself
    bad_out.x = bad[0];
    CHECK(!gate.update(bad_out, spy, false, t += 0.02) && spy.calls.empty());   // no-filter path: gate refuses it
    CHECK(h.process(pk.p, kHandPacked).detected());                               // valid frame still accepted afterwards
    CHECK(h.process(pk.p, 40).ok == false);                                       // NEW A (native side): 40 / 43 rows rejected
    CHECK(h.process(pk.p, 43).ok == false);
}

static void t_gate_tracked_held_lost() {
    SpyFilter spy;
    FreshnessGate gate;
    ModuleOut tracked = hand_result(TrackingState::Tracked, 0.5, 0.75);       // spy: (0.5, 0.75) -> (0.5, 0.625)
    auto p = gate.update(tracked, spy, true, 1.0);
    CHECK(same_point(p, 0.5, 0.625) && !p->held);                              // 1: fresh point filtered and published
    CHECK(spy.calls.size() == 1 && spy.calls[0].x == 0.5f && spy.calls[0].t == 1.0);

    for (int i = 1; i <= 6; ++i) {                                             // 2, 3: HELD x 6 = no DSP update, cached FILTERED point
        p = gate.update(hand_result(TrackingState::Held, 0.5, 0.75, i), spy, true, 1.0 + i / 60.0);
        CHECK(same_point(p, 0.5, 0.625) && p->held);                           // not the raw retained 0.75; flagged as a replay
    }
    CHECK(spy.calls.size() == 1 && spy.resets == 0);
    CHECK(gate.counters().held_reused == 6 && gate.counters().filter_updates == 1);

    p = gate.update(hand_result(TrackingState::Lost, -1, -1, 7), spy, true, 1.2);   // 4: LOST = reset, nothing published
    CHECK(!p && spy.resets == 1 && !gate.hasCache() && spy.calls.size() == 1);
    p = gate.update(hand_result(TrackingState::Lost, -1, -1, 8), spy, true, 1.22);
    CHECK(!p && spy.resets == 1);                                              // a second LOST does not reset again

    p = gate.update(hand_result(TrackingState::Tracked, 0.25, 0.25), spy, true, 1.3);   // 7: reacquisition after LOST = new track
    CHECK(same_point(p, 0.375, 0.375) && !p->held && spy.calls.size() == 2 && spy.calls[1].t == 1.3);
}

static void t_gate_startup_error_and_edges() {
    SpyFilter spy;
    FreshnessGate gate;
    CHECK(!gate.update(hand_result(TrackingState::Lost, -1, -1, 1), spy, true, 0.0));   // 5: startup LOST: no point, no update, no reset
    CHECK(spy.calls.empty() && spy.resets == 0);
    // HELD with nothing cached (cannot come from HandNative, but must never publish the raw retained value)
    CHECK(!gate.update(hand_result(TrackingState::Held, 0.5, 0.5, 1), spy, true, 0.1));
    CHECK(spy.calls.empty() && gate.counters().held_without_cache == 1);

    ModuleOut err;                                                             // 8: bridge error (ok = false): nothing reaches the DSP
    err.tracking_state = TrackingState::Lost;
    gate.update(hand_result(TrackingState::Tracked, 0.5, 0.5), spy, true, 0.2);
    CHECK(!gate.update(err, spy, true, 0.3));
    CHECK(spy.calls.size() == 1 && spy.resets == 1);

    // "Tracked" or "Held" without a usable position is a contract violation: treated as lost, never invented
    gate.update(hand_result(TrackingState::Tracked, 0.5, 0.5), spy, true, 0.4);
    CHECK(!gate.update(hand_result(TrackingState::Tracked, -1, -1), spy, true, 0.5));
    gate.update(hand_result(TrackingState::Tracked, 0.5, 0.5), spy, true, 0.6);
    CHECK(!gate.update(hand_result(TrackingState::Held, -1, -1, 1), spy, true, 0.7) && !gate.hasCache());

    // unset tracking_state (gaze, disabled module, Python error) = the old behaviour
    ModuleOut legacy;  legacy.ok = true; legacy.x = 0.5f; legacy.y = 0.5f;
    const size_t n = spy.calls.size();
    CHECK(gate.update(legacy, spy, true, 0.8) && spy.calls.size() == n + 1);
    ModuleOut none;
    const int r = spy.resets;
    CHECK(!gate.update(none, spy, true, 0.9) && spy.resets == r + 1);

    // --no-filter: raw value published (clamped), the filter is never called, HELD still replays the cache
    SpyFilter spy2;
    FreshnessGate g2;
    CHECK(same_point(g2.update(hand_result(TrackingState::Tracked, 1.6, 0.25), spy2, false, 0.0), 1.0, 0.25));
    CHECK(same_point(g2.update(hand_result(TrackingState::Held, 1.6, 0.25, 1), spy2, false, 0.1), 1.0, 0.25));
    CHECK(spy2.calls.empty());

    // the filter object was replaced (new smoothing settings): cache gone, the NEW filter is not reset
    SpyFilter spy3;
    FreshnessGate g3;
    g3.update(hand_result(TrackingState::Tracked, 0.5, 0.5), spy3, true, 0.0);
    g3.reset();
    CHECK(!g3.update(hand_result(TrackingState::Held, 0.5, 0.5, 1), spy3, true, 0.1) && spy3.resets == 0);
}

// ======================================================================= frame timestamps (capture_s vs ts_ms)
static void t_frame_times_exact_and_strictly_increasing() {
    using namespace std::chrono;
    const Clock::time_point t0 = Clock::now();
    const FrameTimes a = frameTimes(t0, t0 + nanoseconds(123456789), -1);
    CHECK(a.ts_ms == 123);                                                     // MediaPipe clock: truncated milliseconds
    CHECK(std::fabs(a.capture_s - 0.123456789) < 1e-12);                       // DSP clock: nanosecond resolution, not truncated

    const FrameTimes b = frameTimes(t0, t0 + microseconds(16667), -1);         // two frames of a 60 fps stream
    const FrameTimes c = frameTimes(t0, t0 + microseconds(33333), b.ts_ms);
    CHECK(c.ts_ms - b.ts_ms == 17 || c.ts_ms - b.ts_ms == 16);                 // whole milliseconds ...
    CHECK(std::fabs((c.capture_s - b.capture_s) - 0.016666) < 1e-12);          // ... versus the true 16.666 ms

    // frames captured within the same millisecond (a camera burst): MediaPipe gets +1 ms steps, the DSP the true times
    int64_t last = -1;
    double prev_s = -1.0;
    const int offsets_us[] = {10000, 10200, 10400, 10600, 10800, 11000};
    for (int us : offsets_us) {
        const FrameTimes f = frameTimes(t0, t0 + microseconds(us), last);
        CHECK(f.ts_ms > last);                                                 // strictly increasing, always
        CHECK(f.capture_s > prev_s);
        CHECK(std::fabs(f.capture_s - us / 1e6) < 1e-12);                      // the bump never leaks into the DSP time base
        last = f.ts_ms;
        prev_s = f.capture_s;
    }
    CHECK(last >= 10 + 5);                                                     // 6 frames in ~1 ms were pushed apart for MediaPipe

    // random capture times: both clocks stay valid, ts_ms never goes backwards, capture_s never decreases
    std::mt19937 g(5);
    std::uniform_int_distribution<int> step(50, 40000);                        // 0.05 .. 40 ms between frames
    int64_t lt = -1;
    double ls = -1.0;
    long long us = 0;
    bool ok = true;
    for (int i = 0; i < 20000; ++i) {
        us += step(g);
        const FrameTimes f = frameTimes(t0, t0 + microseconds(us), lt);
        ok = ok && f.ts_ms > lt && f.capture_s > ls && std::fabs(f.capture_s - us / 1e6) < 1e-9;
        lt = f.ts_ms;
        ls = f.capture_s;
    }
    CHECK(ok);
}

// A filter whose outcomes are scripted. Rejected / Invalid leave a marker value (0.123, 0.456) in x, y: it must never be published.
struct ScriptedFilter : IPointFilter {
    std::vector<FilterOutcome> script;
    size_t next = 0;
    int resets = 0, legacy_calls = 0;
    void reset() override { ++resets; }
    void filter(double&, double&, double) override { ++legacy_calls; }          // the gate must use update(), never this
    FilterOutcome update(double& x, double& y, double) override {
        const FilterOutcome o = next < script.size() ? script[next++] : FilterOutcome::Ok;
        if (o == FilterOutcome::Ok) { x = 0.5 * x; y = 0.5 * y; }              // distinguishable from the raw input
        else { x = 0.123; y = 0.456; }
        return o;
    }
};
static void t_gate_filter_outcomes() {
    using O = FilterOutcome;
    const double ex = 0.5 * double(0.8f), ey = 0.5 * double(0.6f);          // what ScriptedFilter makes of the float inputs
    ScriptedFilter f;
    f.script = {O::Ok, O::Rejected, O::Ok, O::Invalid, O::Ok, O::Rejected};
    FreshnessGate gate;
    ModuleOut m = hand_result(TrackingState::Tracked, 0.8, 0.6);

    auto p = gate.update(m, f, true, 0.00);
    CHECK(same_point(p, ex, ey) && !p->held);                                // Ok: smoothed point, cached
    p = gate.update(m, f, true, 0.01);                                         // Rejected: replay, not the 0.123 marker
    CHECK(same_point(p, ex, ey) && p->held && gate.counters().rejected == 1 && f.resets == 0);
    p = gate.update(m, f, true, 0.02);                                         // history intact: the next Ok is a fresh point
    CHECK(same_point(p, ex, ey) && !p->held);
    p = gate.update(m, f, true, 0.03);                                         // Invalid: nothing published, cache gone ...
    CHECK(!p && !gate.hasCache() && gate.counters().invalid == 1);
    CHECK(f.resets == 0);                                                      // ... and no reset call: the filter reset itself
    CHECK(!gate.update(hand_result(TrackingState::Held, 0.8, 0.6, 1), f, true, 0.04));       // HELD has nothing to replay
    CHECK(!gate.update(hand_result(TrackingState::Lost, -1, -1, 7), f, true, 0.05) && f.resets == 0);   // nothing to reset either
    p = gate.update(m, f, true, 0.06);                                         // new track
    CHECK(same_point(p, ex, ey) && !p->held);
    CHECK(!gate.update(hand_result(TrackingState::Lost, -1, -1, 7), f, true, 0.07) && f.resets == 1);   // LOST resets once

    ScriptedFilter g;                                                          // Rejected with nothing cached: nothing to replay
    g.script = {O::Rejected};
    FreshnessGate g2;
    CHECK(!g2.update(m, g, true, 0.0) && g.legacy_calls == 0);

    // gaze: no tracking_state, the plain path, the same outcome handling
    ScriptedFilter h;
    h.script = {O::Ok, O::Rejected, O::Invalid, O::Ok};
    FreshnessGate g3;
    ModuleOut gz; gz.ok = true; gz.x = 0.8f; gz.y = 0.6f;
    CHECK(same_point(g3.update(gz, h, true, 0.0), ex, ey));
    auto r = g3.update(gz, h, true, 0.1);
    CHECK(same_point(r, ex, ey) && r->held);
    CHECK(!g3.update(gz, h, true, 0.2) && !g3.hasCache());
    r = g3.update(gz, h, true, 0.3);
    CHECK(same_point(r, ex, ey) && !r->held && h.legacy_calls == 0);
}

// Whole chain: HandNative (retention) -> FreshnessGate -> filter. The gated output must equal a filter that was fed ONLY the
// real observations; the old path (filter every detected() frame) must NOT, which is exactly the defect of the report.
static void t_gate_chain_matches_observation_only_filter() {
    LambdaHandModel model([](const double*, int& c, double& p) { c = 0; p = 1.0; });
    HandNative hand(&model);
    Packed pk;
    OneEuroPoint gated_flt(1.0, 8.0, 1.0), ref_flt(1.0, 8.0, 1.0), naive_flt(1.0, 8.0, 1.0);
    FreshnessGate gate;
    std::mt19937 g(3);
    std::normal_distribution<double> noise(0.0, 0.01);
    std::optional<GatedPoint> last_pub;
    int mismatches = 0, naive_diff = 0, held_seen = 0, tracked_seen = 0, lost_seen = 0;
    for (int i = 0; i < 600; ++i) {
        const double t = i / 60.0;
        const int drop_len = 3 + 3 * ((i / 40) % 3);                          // cycle after cycle: dropouts of 3, 6, 9 frames
        const bool miss = (i % 40) >= 30 && (i % 40) < 30 + drop_len;
        const double ox = 0.5 + 0.3 * std::sin(i * 0.05), oy = 0.5 + 0.2 * std::cos(i * 0.03);
        pk.set(8, float(ox + noise(g)), float(oy + noise(g)));
        const ModuleOut r = miss ? hand.process(nullptr, 0) : hand.process(pk.p, kHandPacked);

        const auto pub = gate.update(r, gated_flt, true, t);                  // the engine path

        if (r.tracking_state == TrackingState::Tracked) {                      // reference: observations only
            ++tracked_seen;
            double x = r.x, y = r.y;
            ref_flt.filter(x, y, t);
            if (!pub || pub->x != std::min(1.0, std::max(0.0, x)) || pub->y != std::min(1.0, std::max(0.0, y))) ++mismatches;
            last_pub = pub;
        } else if (r.tracking_state == TrackingState::Held) {
            ++held_seen;
            if (!pub || !last_pub || pub->x != last_pub->x || pub->y != last_pub->y) ++mismatches;   // the last real filtered point
        } else {
            ++lost_seen;
            if (pub) ++mismatches;
            ref_flt.reset();
            last_pub.reset();
        }
        if (r.detected()) {                                                    // old behaviour: every detected() frame is "fresh"
            double x = r.x, y = r.y;
            naive_flt.filter(x, y, t);
            if (r.tracking_state == TrackingState::Tracked && pub && std::fabs(x - pub->x) > 1e-12) ++naive_diff;
        } else naive_flt.reset();
    }
    CHECK(mismatches == 0);
    CHECK(held_seen > 0 && lost_seen > 0 && tracked_seen > 0);                 // the scenario really contains all three states
    CHECK(naive_diff > 0);                                                     // the old path DID corrupt the filter history
    CHECK(gate.counters().filter_updates == uint64_t(tracked_seen));          // one update per observation, none for HELD
}

// P1 #4: Non-finite landmarks, pose matrices, or model outputs in GazeNative / OneEuroPoint / FreshnessGate
// never become fresh pointers, reset incomplete state cleanly, and recover on the next valid frame.
static void t_gaze_nonfinite_never_fresh_and_recovers() {
    const float bad_vals[3] = {
        std::numeric_limits<float>::quiet_NaN(),
        std::numeric_limits<float>::infinity(),
        -std::numeric_limits<float>::infinity(),
    };
    const double bad_doubles[3] = {
        std::numeric_limits<double>::quiet_NaN(),
        std::numeric_limits<double>::infinity(),
        -std::numeric_limits<double>::infinity(),
    };

    // 1. Mid-calibration corruption resets calibration count to 0 and outputs NaN / invalid pointer.
    {
        GazeRig r;
        FacePts open(0.30, 0.30);
        for (int i = 0; i < 10; ++i) r.run(open);
        CHECK(!r.g.calibrated());

        FacePts bad_lm = open;
        bad_lm.p[3 * 468] = bad_vals[0];
        GazeDiagRow diag;
        ModuleOut mo = r.g.process(bad_lm.p.data(), bad_lm.count(), FacePts::W, FacePts::H, &diag);
        CHECK(!mo.detected() && mo.state == 0 && all_angles_nan(mo));
        CHECK(diag.detected == 0 && diag.state == 0 && diag.norm_x == -1.0 && diag.norm_y == -1.0);
        CHECK(!r.g.calibrated());

        // Calibration restarts cleanly from 0: 29 good frames remain uncalibrated, 30th completes.
        for (int i = 0; i < 29; ++i) r.run(open);
        CHECK(!r.g.calibrated());
        r.run(open);
        CHECK(r.g.calibrated());
    }

    // 2. Post-calibration: NaN / +-Inf in landmarks, pose matrix, and regressor outputs + recovery.
    {
        GazeRig r(BlinkMode::LegacyForest);
        OneEuroPoint flt(1.0, 8.0, 1.0);
        FreshnessGate gate;
        FacePts open(0.30, 0.30), wink(0.075, 0.30);
        r.calibrate(open);
        r.run(wink);                                                   // seed EAR rolling history

        double t = 1.0;
        GazeDiagRow ok_diag;
        ModuleOut ok0 = r.g.process(open.p.data(), open.count(), FacePts::W, FacePts::H, &ok_diag);
        CHECK(ok0.detected() && gate.update(ok0, flt, true, t += 0.02).has_value());

        for (float b : bad_vals) {
            FacePts bad_lm = open;
            bad_lm.p[3 * 33] = b;                                      // NaN/Inf in eye corner landmark
            GazeDiagRow diag;
            ModuleOut m1 = r.g.process(bad_lm.p.data(), bad_lm.count(), FacePts::W, FacePts::H, &diag);
            CHECK(!m1.detected() && m1.state == 0 && all_angles_nan(m1));
            CHECK(!gate.update(m1, flt, true, t += 0.02).has_value());

            FacePts bad_pose = open;
            bad_pose.p[3 * GazeNative::kFacePoints + 0] = b;           // NaN/Inf in pose matrix
            ModuleOut m2 = r.g.process(bad_pose.p.data(), bad_pose.count(), FacePts::W, FacePts::H, &diag);
            CHECK(!m2.detected() && m2.state == 0 && all_angles_nan(m2));
            CHECK(!gate.update(m2, flt, true, t += 0.02).has_value());
        }

        // Regressor returning NaN / +-Inf must also reject and emit an invalid GazeNative result
        for (double bd : bad_doubles) {
            r.yaw_out = bd;
            GazeDiagRow diag;
            ModuleOut m3 = r.g.process(open.p.data(), open.count(), FacePts::W, FacePts::H, &diag);
            CHECK(!m3.detected() && m3.state == 0 && all_angles_nan(m3));
            CHECK(!gate.update(m3, flt, true, t += 0.02).has_value());
        }
        r.yaw_out = 0.0;

        // Post-loss recovery: calibration baseline preserved, stale wink history cleared, DSP recovers cleanly
        CHECK(r.g.calibrated());
        ModuleOut rec = r.g.process(open.p.data(), open.count(), FacePts::W, FacePts::H);
        CHECK(rec.detected() && std::isfinite(rec.x) && std::isfinite(rec.y));
        CHECK_NEAR(r.wink_in[1], 1.0, 1e-4);
        CHECK(gate.update(rec, flt, true, t += 0.02).has_value());
    }

    // 3. OneEuroPoint::update & FreshnessGate reject NaN / +-Inf directly and recover
    {
        OneEuroPoint flt(1.0, 8.0, 1.0);
        double x = 0.5, y = 0.5;
        CHECK(flt.update(x, y, 0.1) == FilterOutcome::Ok);
        for (double bd : bad_doubles) {
            double bx = bd, by = 0.5;
            CHECK(flt.update(bx, by, 0.2) == FilterOutcome::Invalid);
            bx = 0.5; by = bd;
            CHECK(flt.update(bx, by, 0.3) == FilterOutcome::Invalid);
        }
        double rx = 0.25, ry = 0.75;
        CHECK(flt.update(rx, ry, 0.4) == FilterOutcome::Ok);
        CHECK_NEAR(rx, 0.25, 1e-12);

        FreshnessGate gate;
        ModuleOut bad_untracked;
        bad_untracked.ok = true;
        bad_untracked.x = std::numeric_limits<float>::infinity();
        bad_untracked.y = 0.5f;
        CHECK(!gate.update(bad_untracked, flt, true, 0.5).has_value());
        CHECK(!gate.update(bad_untracked, flt, false, 0.6).has_value());

        ModuleOut good_untracked;
        good_untracked.ok = true;
        good_untracked.x = 0.6f;
        good_untracked.y = 0.4f;
        auto recovered = gate.update(good_untracked, flt, true, 0.7);
        CHECK(recovered.has_value());
        CHECK_NEAR(recovered->x, 0.6, 1e-6);
    }

    // 4. formatGazeDiagCsvRow writes unambiguous tokens for nan / inf / -inf
    {
        GazeDiagRow r;
        r.capture_s = std::numeric_limits<double>::infinity();
        r.sx = -std::numeric_limits<double>::infinity();
        r.sy = std::numeric_limits<double>::quiet_NaN();
        const auto cols = split_csv(formatGazeDiagCsvRow(r));
        CHECK(cols.size() == 32);
        CHECK(cols[2] == "inf" && cols[7] == "-inf" && cols[10] == "nan");
    }
}

// Hybrid Blink v2: P0 degenerate-eye & TlModel NaN safety, P1 blendshapes (n=487) bounds & polarity lock,
// P2 poisoned startup calibration, symmetric blink guard, sympathetic squint, downward gaze immunity,
// Schmitt hysteresis, FPS invariance, and 22-column BlinkDiagRow without altering 32-column GazeDiagRow.
static void t_hybrid_blink_v2_safety_and_state_machine() {
    // 1. Degenerate eye (|p1 - p4| == 0) is rejected cleanly as state == 0 (never 3 Closure)
    {
        GazeRig r;
        FacePts open(0.30, 0.30);
        r.calibrate(open);
        FacePts deg = open;
        deg.p[3 * 133 + 0] = deg.p[3 * 33 + 0];
        deg.p[3 * 133 + 1] = deg.p[3 * 33 + 1];
        deg.p[3 * 133 + 2] = deg.p[3 * 33 + 2];
        BlinkDiagRow drow;
        ModuleOut o = r.run(deg, 1500, &drow);
        CHECK(!o.detected() && o.state == 0 && all_angles_nan(o));
        CHECK(drow.detected == 0 && drow.state == 0);
    }

    // 2. n == 487 blendshapes bounds rejection (out-of-[0,1] or NaN -> state == 0) + canonical polarity lock
    {
        GazeRig r;
        const float open_bs[8] = { 0.05f, 0.05f, 0.10f, 0.10f, 0.04f, 0.04f, 0.02f, 0.02f };
        FacePts open(0.30, 0.30);
        open.setBlendshapes(open_bs);
        CHECK(open.count() == GazeNative::kPackedWithBlendshapes);

        // Interleave 10 blink-poisoned frames during startup -> rejected, 30 open frames finish calibration
        int64_t ts = 0;
        const float blink_bs[8] = { 0.88f, 0.88f, 0.10f, 0.10f, 0.10f, 0.10f, 0.0f, 0.0f };
        FacePts blink_f(0.08, 0.08);
        blink_f.setBlendshapes(blink_bs);
        for (int i = 0; i < 40; ++i) {
            ts += 33;
            r.run((i % 4 == 0) ? blink_f : open, ts);
        }
        CHECK(r.g.calibrated());
        BlinkDiagRow base_row;
        ts += 33;
        r.run(open, ts, &base_row);
        CHECK_NEAR(base_row.base_ear_l, 0.30, 1e-4);
        CHECK_NEAR(base_row.base_ear_r, 0.30, 1e-4);

        // Out-of-range blendshape rejected cleanly
        FacePts bad_bs = open;
        const float oob[8] = { 1.25f, 0.05f, 0.10f, 0.10f, 0.04f, 0.04f, 0.02f, 0.02f };
        bad_bs.setBlendshapes(oob);
        ts += 33;
        ModuleOut obad = r.run(bad_bs, ts);
        CHECK(!obad.detected() && obad.state == 0);

        // Slot 0 (bs_blink_l = eyeBlinkRight) + LEFT_EYE -> state == 1 (Left Wink / Left Click)
        FacePts left_w(0.08, 0.30);
        const float lbs[8] = { 0.85f, 0.05f, 0.10f, 0.10f, 0.25f, 0.04f, 0.0f, 0.02f };
        left_w.setBlendshapes(lbs);
        ModuleOut ol;
        BlinkDiagRow brow;
        for (int i = 0; i < 6; ++i) { ts += 33; ol = r.run(left_w, ts, &brow); }
        CHECK(ol.detected() && ol.state == 1);
        CHECK(brow.detected == 1 && brow.state == 1 && std::string(brow.detector_mode) == "hybrid_bs_ear");
        CHECK(split_csv(kBlinkDiagCsvHeader).size() == 22);
        CHECK(split_csv(formatBlinkDiagCsvRow(brow)).size() == 22);

        // Back to neutral
        for (int i = 0; i < 6; ++i) { ts += 33; r.run(open, ts); }

        // Slot 1 (bs_blink_r = eyeBlinkLeft) + RIGHT_EYE -> state == 2 (Right Wink / Right Click)
        FacePts right_w(0.30, 0.08);
        const float rbs[8] = { 0.05f, 0.85f, 0.10f, 0.10f, 0.04f, 0.25f, 0.02f, 0.0f };
        right_w.setBlendshapes(rbs);
        ModuleOut orw;
        for (int i = 0; i < 6; ++i) { ts += 33; orw = r.run(right_w, ts); }
        CHECK(orw.detected() && orw.state == 2);

        // Back to neutral
        for (int i = 0; i < 6; ++i) { ts += 33; r.run(open, ts); }

        // Sympathetic squint left wink (c_L high, c_R moderate) -> state == 1
        FacePts symp(0.08, 0.18);
        const float sbs[8] = { 0.88f, 0.50f, 0.10f, 0.10f, 0.30f, 0.20f, 0.0f, 0.0f };
        symp.setBlendshapes(sbs);
        ModuleOut osymp;
        for (int i = 0; i < 8; ++i) { ts += 33; osymp = r.run(symp, ts); }
        CHECK(osymp.state == 1);

        // Back to neutral
        for (int i = 0; i < 6; ++i) { ts += 33; r.run(open, ts); }

        // Symmetric blink never emits 1 or 2
        for (int i = 0; i < 6; ++i) {
            ts += 33;
            ModuleOut ob = r.run(blink_f, ts);
            CHECK(ob.state == 0 || ob.state == 3);
        }

        // Back to neutral
        for (int i = 0; i < 6; ++i) { ts += 33; r.run(open, ts); }

        // Downward gaze (lookDown=0.65, pitch=+10 deg, mild EAR droop 0.21) -> stays 0
        FacePts down_f(0.21, 0.21);
        constexpr double D = 3.14159265358979323846 / 180.0;
        const float c10 = float(std::cos(10 * D)), s10 = float(std::sin(10 * D));
        const float rx10[16] = { 1, 0, 0, 0, 0, c10, -s10, 0, 0, s10, c10, 0, 0, 0, 0, 1 };
        down_f.setPose(rx10);
        const float dbs[8] = { 0.24f, 0.24f, 0.65f, 0.65f, 0.05f, 0.05f, 0.0f, 0.0f };
        down_f.setBlendshapes(dbs);
        for (int i = 0; i < 12; ++i) {
            ts += 33;
            ModuleOut od = r.run(down_f, ts);
            CHECK(od.state == 0);
        }

        // Back to neutral
        for (int i = 0; i < 6; ++i) { ts += 33; r.run(open, ts); }

        // Real quick left wink with elevated MediaPipe eyeLookDown=0.55 (eyelid-descent artifact):
        // open-eye lookDown gate releases penalty when norm_ear=0.30, and 15ms attack EMA enters state==1 within <=2 frames!
        FacePts ld_wink(0.09, 0.23);
        const float ldw_bs[8] = { 0.50f, 0.34f, 0.55f, 0.55f, 0.68f, 0.34f, 0.0f, 0.0f };
        ld_wink.setBlendshapes(ldw_bs);
        bool entered_fast = false;
        for (int i = 0; i < 2; ++i) {
            ts += 33;
            ModuleOut ow = r.run(ld_wink, ts);
            if (ow.state == 1) entered_fast = true;
        }
        CHECK(entered_fast);

        // Blendshape float32 rounding tolerance [-1e-4, 1+1e-4] accepted & clamped to [0, 1]; outside rejected
        {
            FacePts tol_f(0.30, 0.30);
            const float tbs[8] = { -1e-6f, 1.0000001f, 0.10f, 0.10f, 0.04f, 0.04f, 0.02f, 0.02f };
            tol_f.setBlendshapes(tbs, 1.0f + 1e-6f);
            BlinkDiagRow trow;
            ts += 33;
            ModuleOut otol = r.run(tol_f, ts, &trow);
            CHECK(otol.detected());
            CHECK_NEAR(trow.bs_blink_l, 0.0, 1e-12);
            CHECK_NEAR(trow.bs_blink_r, 1.0, 1e-12);

            for (float bad_v : { -0.01f, -2e-4f, 1.0002f, 1.01f }) {
                FacePts oob_f(0.30, 0.30);
                const float bbs[8] = { bad_v, 0.05f, 0.10f, 0.10f, 0.04f, 0.04f, 0.02f, 0.02f };
                oob_f.setBlendshapes(bbs);
                ts += 33;
                ModuleOut oob_out = r.run(oob_f, ts);
                CHECK(!oob_out.detected() && oob_out.state == 0);
            }
        }

        // Row-486 col-2 (slot 8) validity sentinel enforcement: 0.0f, 2.0f, NaN MUST be rejected
        {
            const float nan_f = std::numeric_limits<float>::quiet_NaN();
            for (float bad_marker : { 0.0f, 2.0f, nan_f }) {
                FacePts bad_m(0.30, 0.30);
                bad_m.setBlendshapes(open_bs, bad_marker);
                ts += 33;
                ModuleOut om = r.run(bad_m, ts);
                CHECK(!om.detected() && om.state == 0);
            }
        }
    }

    // 3. Real capture_s drives wall-clock EMA (and >250ms gap reset) even when artificial ts_ms ticks by +1 ms
    {
        GazeRig r;
        const float open_bs[8] = { 0.05f, 0.05f, 0.10f, 0.10f, 0.04f, 0.04f, 0.02f, 0.02f };
        FacePts open(0.30, 0.30);
        open.setBlendshapes(open_bs);
        r.calibrate(open);

        // Seed smooth state at capture_s = 1.000, ts_ms = 1000
        BlinkDiagRow row0;
        r.run(open, 1000, &row0, 1.000);
        CHECK_NEAR(row0.score_l, 0.0, 1e-6);

        // Step ts_ms by artificial +1 ms (1001), while real capture_s advances +0.080 s (1.080):
        // With capture_s dt=0.080s and tau_attack=0.015s -> alpha = 1 - exp(-0.080/0.015) = 0.9952 (enters state 1 immediately).
        // If ts_ms dt=0.001s had been used -> alpha = 0.0645 (score would stay < 0.07, state 0).
        FacePts left_w(0.08, 0.30);
        const float lbs[8] = { 0.85f, 0.05f, 0.10f, 0.10f, 0.25f, 0.04f, 0.0f, 0.02f };
        left_w.setBlendshapes(lbs);
        BlinkDiagRow row1;
        ModuleOut o1 = r.run(left_w, 1001, &row1, 1.080);
        CHECK(o1.detected() && o1.state == 1 && row1.score_l > 0.80);

        // Now advance ts_ms by only +1 ms (1002), while real capture_s jumps +0.300 s (> 0.250 s gap):
        // EMA MUST reset immediately to raw_score (~0.0 on open eye) and state == 0.
        BlinkDiagRow row2;
        ModuleOut o2 = r.run(open, 1002, &row2, 1.380);
        CHECK(o2.detected() && o2.state == 0 && row2.score_l < 0.01);
    }

    // 4. BlinkMode::LegacyForest invokes legacy wink forest and reports detector_mode == "legacy_rf"
    {
        GazeRig r(BlinkMode::LegacyForest);
        FacePts open(0.30, 0.30);
        r.calibrate(open);
        BlinkDiagRow lrow;
        ModuleOut ol = r.run(open, 1000, &lrow, 1.0);
        CHECK(ol.detected() && ol.state == 0 && r.wink_calls == 1);
        CHECK(std::string(lrow.detector_mode) == "legacy_rf");
    }

    // 5. TlModel::classify rejects NaN features cleanly -> returns 0 Neutral (never 3 Closure)
    {
        const std::string dir = resolve_gaze_models_dir();
        if (!dir.empty() && std::filesystem::exists(dir + "/gesture_model.dll")) {
            TlForest f(dir + "/gesture_model.dll");
            const float nan_feat[6] = { std::numeric_limits<float>::quiet_NaN(), 1.f, 0.f, 1.f, 1.f, 0.f };
            CHECK(f.predict(nan_feat) == 0);
        }
    }
}

// ======================================================================= adaptive ML blink stage
// Eyes and matching blendshapes: 1 = open, 0 = shut.
static FacePts adaptive_face(double open_l, double open_r) {
    FacePts f(0.07 + 0.23 * open_l, 0.07 + 0.23 * open_r);
    const float bs[8] = { float(0.05 + 0.80 * (1 - open_l)), float(0.05 + 0.80 * (1 - open_r)), 0.10f, 0.10f,
                          float(0.04 + 0.20 * (1 - open_l)), float(0.04 + 0.20 * (1 - open_r)), 0.02f, 0.02f };
    f.setBlendshapes(bs);
    return f;
}
// Answers with a fixed distribution and records the features it was given.
struct FakeAdaptive {
    std::vector<float> in = std::vector<float>(kAdaptiveBlinkFeatures, -1.f);
    double p[kBlinkClasses] = { 1, 0, 0, 0 };
    int calls = 0;
    LambdaProbClassifier model{ [this](const float* f, double* out) {
        std::copy(f, f + kAdaptiveBlinkFeatures, in.begin());
        std::copy(p, p + kBlinkClasses, out);
        ++calls;
        return true;
    } };
    void answer(int cls) { for (int i = 0; i < kBlinkClasses; ++i) p[i] = i == cls ? 1.0 : 0.0; }
};
static void t_adaptive_without_model_equals_hybrid() {
    GazeRig hybrid, adaptive(BlinkMode::AdaptiveMl);                       // no model given
    std::mt19937 rng(7);
    std::uniform_real_distribution<double> u(0.0, 1.0);
    double l = 1, r = 1;
    for (int i = 0; i < 400; ++i) {
        if (i > 40 && i % 9 == 0) { l = u(rng) < 0.4 ? 0.0 : 1.0; r = u(rng) < 0.4 ? 0.0 : 1.0; }
        FacePts f = adaptive_face(l, r);
        const bool ear_only = i % 50 > 35;
        if (ear_only) f.p.resize(GazeNative::kPacked * 3);
        BlinkDiagRow h, a;
        const ModuleOut oh = hybrid.run(f, 33 * (i + 1), &h), oa = adaptive.run(f, 33 * (i + 1), &a);
        CHECK(module_out_bit_eq(oh, oa));
        CHECK(double_bits_eq(h.score_l, a.score_l) && double_bits_eq(h.score_r, a.score_r));
        if (i > 40) {
            CHECK(std::string(a.detector_mode) == (ear_only ? "adaptive_fallback_hybrid_ear_only" : "adaptive_fallback_hybrid_bs_ear"));
            CHECK_NEAR(adaptive.g.lastScoreL(), a.score_l, 0.0);
        }
    }
}
static void t_adaptive_uses_the_classifier() {
    FakeAdaptive fake;
    GazeRig r(BlinkMode::AdaptiveMl, &fake.model);
    const FacePts open = adaptive_face(1, 1);
    r.calibrate(open);
    CHECK(r.g.calibrated() && fake.calls == 0);                            // calibration never asks the model
    BlinkDiagRow row;
    CHECK(r.run(open, 1033, &row).state == 0 && fake.calls == 1 && r.wink_calls == 0);
    CHECK(std::string(row.detector_mode) == "adaptive_ml_dll");
    CHECK(split_csv(formatBlinkDiagCsvRow(row)).size() == 22);
    CHECK_NEAR(fake.in[0], 1.0, 1e-4);                                     // normalised EAR
    CHECK_NEAR(fake.in[8], 0.05, 1e-6);                                    // bs_blink_l as it is

    for (int cls : { 1, 2, 3 }) {                                          // each class reaches its state, then releases
        fake.answer(cls);
        int64_t ts = 2000 * cls;
        ModuleOut o;
        for (int i = 0; i < 12; ++i) o = r.run(open, ts += 33, &row);
        CHECK(o.state == cls);
        CHECK_NEAR(row.score_l, cls == 2 ? 0.0 : 1.0, 0.01);
        CHECK_NEAR(row.score_r, cls == 1 ? 0.0 : 1.0, 0.01);
        CHECK_NEAR(r.g.lastScoreL(), row.score_l, 0.0);
        CHECK(r.run(open, ts + 251).state == cls);                         // a stall tests the entry again from scratch ...
        fake.answer(0);
        CHECK(r.run(open, ts + 251 + 251).state == 0);                     // ... and nothing survives it
    }
}
static void t_adaptive_fallback_state_is_separate() {
    // The fallback detector must not inherit "shut" from the classifier: feed both rigs the same fallback frames.
    // Half-shut eyes (score 0.4) count as closed only after a closure, so a leaked state 3 would show here.
    FakeAdaptive fake;
    GazeRig mixed(BlinkMode::AdaptiveMl, &fake.model), plain(BlinkMode::AdaptiveMl);
    const FacePts open = adaptive_face(1, 1);
    mixed.calibrate(open);
    plain.calibrate(open);
    fake.answer(3);
    int64_t ts = 1000;
    for (int i = 0; i < 10; ++i) mixed.run(open, ts += 33);                // classifier says closed
    CHECK(mixed.run(open, ts += 33).state == 3);
    for (double level : { 0.61, 0.61, 0.0, 0.61, 1.0 }) {
        FacePts f = adaptive_face(level, level);
        f.p.resize(GazeNative::kPacked * 3);                               // no blendshapes
        ts += 33;
        BlinkDiagRow a, b;
        CHECK(mixed.run(f, ts, &a).state == plain.run(f, ts, &b).state);
        CHECK_NEAR(a.score_l, b.score_l, 0.0);
        if (ts == 1000 + 12 * 33) CHECK(a.state == 0 && a.score_l > 0.30 && a.score_l < 0.48);
    }
    CHECK(fake.calls == 11);
}
static void t_adaptive_face_loss_and_recalibrate() {
    FakeAdaptive fake;
    GazeRig r(BlinkMode::AdaptiveMl, &fake.model);
    const FacePts open = adaptive_face(1, 1), half = adaptive_face(0.8, 0.8);
    r.calibrate(open);
    int64_t ts = 1000;
    for (int i = 0; i < 100; ++i) r.run(half, ts += 33);                   // learns that this face rests at 0.8 (3.3 s)
    CHECK_NEAR(fake.in[2], 1.0, 1e-3);                                     // EAR relative to the learned level
    const double norm = fake.in[0];
    CHECK(norm < 0.9);
    fake.answer(3);
    for (int i = 0; i < 12; ++i) r.run(half, ts += 33);
    fake.answer(0);
    r.g.process(nullptr, 0, 640, 480);                                     // face lost
    const ModuleOut back = r.run(open, ts += 33);
    CHECK(back.state == 0);                                                // the closure is forgotten
    CHECK_NEAR(fake.in[2], 1.0 / norm, 0.01);                              // the learned level is not ...
    CHECK_NEAR(fake.in[32], 0.0, 1e-9);                                    // ... and the windows restarted (velocity 0)
    r.g.recalibrate();
    CHECK(!r.g.calibrated() && r.run(open, ts += 33).state == -1);
    for (int i = 0; i < 29; ++i) r.run(open, ts += 33);
    r.run(half, ts += 33);
    CHECK_NEAR(fake.in[2], 1.0, 1e-6);                                     // recalibration forgot the old level: first frame = baseline
}
static void t_adaptive_hysteresis() {
    const double nan = std::numeric_limits<double>::quiet_NaN();
    const double left[4] = { 0, 1, 0, 0 }, none[4] = { 1, 0, 0, 0 }, shut[4] = { 0, 0, 0, 1 };
    MulticlassProbHysteresis h;
    CHECK(h.step(left, 1.0) == 1);                                         // the first frame is taken as it is
    CHECK(h.step(none, 1.033) == 1);                                       // one bad frame does not end a wink
    CHECK(h.step(none, 1.066) == 0);                                       // 0.33 < 0.38
    CHECK(h.step(left, 1.0) == 1);                                         // clock went back: start again
    const double bad[4] = { 0, nan, 0, 0 };
    CHECK(h.step(bad, 1.01) == 0 && h.ema()[0] == 1.0);
    CHECK(h.step(shut, 1.02) == 3);
    MulticlassProbHysteresis tie;
    const double both[4] = { 0, 0.62, 0.62, 0 };
    CHECK(tie.step(both, 0.0) == 0);                                       // left == right: no click
}
static void t_adaptive_real_model() {
    const std::string dir = resolve_gaze_models_dir();
    const std::string file = dir + "/" + TlAdaptiveBlink::kFileName;
    if (dir.empty() || !std::filesystem::exists(file)) { CHECK(!"blink_adaptive_et.dll not found"); return; }
    TlAdaptiveBlink model(file);
    std::vector<float> f(kAdaptiveBlinkFeatures, 0.5f);
    double p[kBlinkClasses] = {};
    CHECK(model.predictProba(f.data(), p));
    CHECK_NEAR(p[0] + p[1] + p[2] + p[3], 1.0, 1e-9);
    for (float v : { std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::infinity() }) {
        f[50] = v;
        CHECK(!model.predictProba(f.data(), p) && p[0] == 1.0 && p[1] == 0.0 && p[2] == 0.0 && p[3] == 0.0);
    }
    CHECK(!model.predictProba(nullptr, p) && p[0] == 1.0);

    // Whole stage with the shipped model: open eyes stay neutral, each gesture gives its state.
    GazeRig r(BlinkMode::AdaptiveMl, &model);
    r.calibrate(adaptive_face(1, 1));
    int64_t ts = 1000;
    for (int i = 0; i < 90; ++i) CHECK(r.run(adaptive_face(1, 1), ts += 33).state == 0);
    const double open_l[] = { 0, 1, 0 }, open_r[] = { 1, 0, 0 };
    for (int g = 0; g < 3; ++g) {
        ModuleOut o;
        for (int i = 0; i < 20; ++i) o = r.run(adaptive_face(open_l[g], open_r[g]), ts += 33);
        CHECK(o.state == g + 1);
        for (int i = 0; i < 20; ++i) o = r.run(adaptive_face(1, 1), ts += 33);
        CHECK(o.state == 0);
    }

    // A missing or altered file is refused with a reason instead of being loaded.
    auto refused = [](const std::string& path, const char* why) {
        try { TlAdaptiveBlink m(path); } catch (const std::exception& e) { return std::strstr(e.what(), why) != nullptr; }
        return false;
    };
    CHECK(refused("__nonexistent_gaze_models__/blink_adaptive_et.dll", "cannot be read"));
    CHECK(refused(dir + "/gesture_model.dll", "SHA-256 differs"));

#ifdef _WIN32
    // A model that loads but does not fit (7 features asked, it has 6) is unloaded again.
    CHECK(GetModuleHandleW(L"gesture_model.dll") == nullptr);
    bool threw = false;
    try { TlModel wrong(dir + "/gesture_model.dll", 7, true); } catch (const std::exception&) { threw = true; }
    CHECK(threw && GetModuleHandleW(L"gesture_model.dll") == nullptr);
#endif
}

int main() {
    struct T { const char* name; void (*fn)(); };
    const T tests[] = {
        { "filter: calms jitter when still", t_filter_calms_jitter },
        { "filter: follows fast motion", t_filter_follows_fast_motion },
        { "filter: reset / equal timestamps", t_filter_reset_and_edges },
        { "hand: 24 features = Python (golden)", t_hand_features_match_python },
        { "hand: gate, vote, grace period", t_hand_vote_gate_grace },
        { "hand7: policy table (C++ == Python)", t_hand7_policy },
        { "hand7: stay threshold and seven-class output", t_hand7_policy_stay_and_seven_class },
        { "hand7: self-gating bypass and reset on loss", t_hand7_self_gating_gate_and_reset },
        { "hand: TRACKED / HELD / LOST transitions", t_hand_tracking_state_transitions },
        { "hand: anchors, clamp, geometric fallback", t_hand_anchor_clamp_and_fallback },
        { "NEW B: non-finite landmark never fresh", t_nonfinite_never_fresh },
        { "P1 #4: gaze/filter/gate non-finite + recovery", t_gaze_nonfinite_never_fresh_and_recovers },
        { "gaze: calibration + feature vector", t_gaze_calibration_and_features },
        { "gaze: no face + recalibrate", t_gaze_no_face_and_recalibrate },
        { "gaze: calibration ignores zero EAR", t_gaze_calibration_ignores_zero_ear },
        { "gaze: face loss resets tracking state", t_gaze_face_loss_resets_tracking_state },
        { "gaze: no freshness fields", t_gaze_has_no_freshness_fields },
        { "gate: TRACKED / HELD / LOST -> filter calls", t_gate_tracked_held_lost },
        { "gate: startup, errors, edges, --no-filter", t_gate_startup_error_and_edges },
        { "gate: chain == observation-only filter", t_gate_chain_matches_observation_only_filter },
        { "gate: filter outcomes (Rejected / Invalid)", t_gate_filter_outcomes },
        { "clock: capture_s exact, ts_ms strictly increasing", t_frame_times_exact_and_strictly_increasing },
        { "adaptive: no model = hybrid, bit for bit", t_adaptive_without_model_equals_hybrid },
        { "adaptive: classifier frames", t_adaptive_uses_the_classifier },
        { "adaptive: fallback state is separate", t_adaptive_fallback_state_is_separate },
        { "adaptive: face loss + recalibrate", t_adaptive_face_loss_and_recalibrate },
        { "adaptive: hysteresis", t_adaptive_hysteresis },
        { "adaptive: shipped model + refused files", t_adaptive_real_model },
        { "gaze: ratio follows the iris", t_gaze_ratio_follows_iris },
        { "gaze: head pose angles", t_head_pose_angles },
        { "gaze: head pose added, raw absolute", t_gaze_adds_head_pose_and_outputs_raw },
        { "gaze: diag OFF vs ON + 32-col CSV reconstruction (shipped DLLs)", t_gaze_diag_shipped_dlls },
        { "gaze: absent DLL error + fallback diag OFF vs ON + CSV reconstruction", t_gaze_absent_dll_and_fallback_diag },
        { "blink v2: hybrid safety, blendshapes, polarity, hysteresis, 22-col CSV", t_hybrid_blink_v2_safety_and_state_machine },
    };
    int failed_tests = 0;
    for (const T& t : tests) {
        const int before = g_failed;
        t.fn();
        const bool ok = g_failed == before;
        failed_tests += ok ? 0 : 1;
        std::printf("[%s] %s\n", ok ? " ok " : "FAIL", t.name);
    }
    std::printf("\n%zu tests, %d checks, %d failed\n", sizeof(tests) / sizeof(tests[0]), g_checks, g_failed);
    return failed_tests == 0 ? 0 : 1;
}