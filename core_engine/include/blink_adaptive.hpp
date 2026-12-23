// Adaptive ML blink/wink stage (--blink-mode adaptive_ml): a line-for-line C++ port of
// ai_pipeline/gaze_intent/blink_adaptive_features.py (Eng 3).
//   normalised EAR + 8 eye blendshapes + head pose  ->  Adaptive51StreamExtractor   ->  51 float32 features
//   blink_adaptive_et.dll (tl_model.hpp)            ->  4 class probabilities
//   MulticlassProbHysteresis                        ->  0 neutral | 1 left wink | 2 right wink | 3 sustained closure
// Strictly causal: a frame only ever uses itself and earlier frames. All arithmetic is double like the Python's
// float64; only the finished feature vector is rounded to float32. The order of operations is part of the port:
// tests/parity/run_parity.py (SA sequences) compares both sides frame by frame.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <deque>
#include <utility>
#include <vector>

#include "forest.hpp"

namespace core {

// Mirrors of the ADAPTIVE_* constants in blink_adaptive_features.py. The model was trained with exactly these values.
// run_parity.py checks them against the Python module AND blink_adaptive_et_spec.json, so a retrained model cannot
// silently run with old constants.
namespace adaptive_blink {
inline constexpr double kStartupS            = 2.5;
inline constexpr double kEmaTauS             = 12.0;
inline constexpr double kFastCatchupTauS     = 0.5;
inline constexpr int    kFastCatchupMinOpen  = 15;
inline constexpr int    kStartupMinOpen      = 5;
inline constexpr double kMaxGapS             = 0.250;
inline constexpr double kWinkEnter           = 0.60;
inline constexpr double kClosureEnter        = 0.58;
inline constexpr double kExitThresh          = 0.38;
inline constexpr double kHystEmaTauS         = 0.06;
inline constexpr double kShortWindowS        = 0.12;
inline constexpr double kLongWindowS         = 0.28;
}  // namespace adaptive_blink

// _CausalTimeWindow: trailing window over the last win_s seconds (always keeps the newest sample).
class CausalTimeWindow {
public:
    struct Stats { double mean, min, max, delta; };

    explicit CausalTimeWindow(double win_s) : win_s_(win_s) {}
    void clear() { q_.clear(); sum_ = 0.0; }
    Stats update(double t, double v) {
        q_.emplace_back(t, v);
        sum_ += v;
        while (q_.size() > 1 && (t - q_.front().first) > win_s_) {
            sum_ -= q_.front().second;
            q_.pop_front();
        }
        Stats s{ sum_ / double(q_.size()), q_.front().second, q_.front().second, v - q_.front().second };
        for (const auto& e : q_) {
            if (e.second < s.min) s.min = e.second;
            if (e.second > s.max) s.max = e.second;
        }
        return s;
    }

private:
    double win_s_;
    std::deque<std::pair<double, double>> q_;   // (time, value)
    double sum_ = 0.0;                          // running sum, like the Python: re-summing would round differently
};

// Adaptive51StreamExtractor with its production settings (adaptive = true, gate_startup = true).
class Adaptive51StreamExtractor {
public:
    void reset() { *this = Adaptive51StreamExtractor(); }

    // Face lost: the trailing windows go, the learned open-eye baseline stays.
    void resetTemporalWindows() {
        has_last_t_ = false;
        clearWindows();
    }

    void step(double t, double nl, double nr, const double bs[8], double sy, double head_pitch, double head_yaw,
              float out[kAdaptiveBlinkFeatures]) {
        namespace k = adaptive_blink;
        const Sample obs = makeSample(nl, nr, bs, sy, head_pitch);
        if (!has_started_) {
            has_started_ = true;
            t0_ = t;
            cur_ = obs;
        }

        const bool is_open_sym = nl > 0.62 && nr > 0.62 && std::fabs(nl - nr) < 0.16 &&
                                 bs[0] < 0.48 && bs[1] < 0.48 && std::fabs(bs[0] - bs[1]) < 0.18;
        const bool is_startup_open = is_open_sym && nl > 0.72 && nr > 0.72 && bs[0] < 0.40 && bs[1] < 0.40 &&
                                     bs[2] < 0.50 && bs[3] < 0.50;

        // 1. The baseline this frame is measured against.
        Sample b;
        if (!locked_startup_ && (t - t0_) <= k::kStartupS) {
            // Start-up: running median of the open-eye frames (of all frames until there are enough of those).
            raw_.push_back(obs);
            if (is_startup_open) {
                open_.push_back(obs);
                open_count_ = int(open_.size());
            }
            cur_ = medianOf(int(open_.size()) >= k::kStartupMinOpen ? open_ : raw_);
            b = cur_;
        } else {
            if (!locked_startup_) {
                locked_startup_ = true;
                raw_ = {};                      // not needed any more
                open_ = {};
            }
            b = cur_;                           // BEFORE the update below: it only affects the next frame
            if (has_last_t_ && is_open_sym) {
                const double dt = std::max(0.0, std::min(k::kMaxGapS, t - last_t_));
                double tau = k::kEmaTauS;
                if (open_count_ < k::kFastCatchupMinOpen && is_startup_open) {
                    ++open_count_;
                    tau = k::kFastCatchupTauS;
                }
                const double alpha = 1.0 - std::exp(-dt / std::max(tau, 1e-3));
                const double keep = 1.0 - alpha;
                for (int i = 0; i < kSampleSize; ++i) cur_.v[i] = keep * cur_.v[i] + alpha * obs.v[i];
            }
        }

        // 2. A stall (or a clock that went backwards) empties the trailing windows.
        if (has_last_t_) {
            const double gap = t - last_t_;
            if (gap > k::kMaxGapS || gap < 0.0) clearWindows();
        }
        last_t_ = t;
        has_last_t_ = true;

        // 3. Relative EAR and baseline-subtracted blendshapes.
        const double b_nl = b.v[kNl], b_nr = b.v[kNr];
        const double r_nl = nl / (b_nl > 0.45 ? b_nl : 0.45);
        const double r_nr = nr / (b_nr > 0.45 ? b_nr : 0.45);
        const double dbl_l = bs[0] - b.v[0], dbl_r = bs[1] - b.v[1];
        const double dld_l = bs[2] - b.v[2], dld_r = bs[3] - b.v[3];
        const double dsq_l = bs[4] - b.v[4], dsq_r = bs[5] - b.v[5];
        const double dwd_l = bs[6] - b.v[6], dwd_r = bs[7] - b.v[7];
        const double dbl_mean = 0.5 * (dbl_l + dbl_r);
        const double dld_mean = 0.5 * (dld_l + dld_r);
        const double dsq_mean = 0.5 * (dsq_l + dsq_r);
        const double dbl_max = dbl_l >= dbl_r ? dbl_l : dbl_r;
        const double dbl_min = dbl_l <= dbl_r ? dbl_l : dbl_r;
        const double dsq_max = dsq_l >= dsq_r ? dsq_l : dsq_r;
        const double r_min = r_nl <= r_nr ? r_nl : r_nr;
        const double r_max = r_nl >= r_nr ? r_nl : r_nr;

        // 4. Trailing windows: 120 ms (onset, velocity) and 280 ms (hold floor).
        const CausalTimeWindow::Stats nl12 = w_nl12_.update(t, r_nl), nr12 = w_nr12_.update(t, r_nr);
        const CausalTimeWindow::Stats bl12 = w_bl12_.update(t, dbl_l), br12 = w_br12_.update(t, dbl_r);
        const CausalTimeWindow::Stats nl28 = w_nl28_.update(t, r_nl), nr28 = w_nr28_.update(t, r_nr);
        const CausalTimeWindow::Stats bl28 = w_bl28_.update(t, dbl_l), br28 = w_br28_.update(t, dbl_r);

        // 5. The order is the model's input order (ADAPTIVE_51_FEAT_NAMES).
        const double f[kAdaptiveBlinkFeatures] = {
            nl, nr, r_nl, r_nr,
            r_nr - r_nl, r_min, r_max, nr - nl,
            bs[0], bs[1], dbl_l, dbl_r,
            dbl_l - dbl_r, dbl_min, dbl_max,
            dld_l, dld_r, dsq_l, dsq_r, dwd_l, dwd_r,
            dbl_mean - dld_mean,
            dbl_mean - dsq_mean,
            dbl_max / (0.15 + (dsq_max > 0.0 ? dsq_max : 0.0)),
            dbl_min / (0.15 + (dld_mean > 0.0 ? dld_mean : 0.0)),
            sy - b.v[kSy], head_pitch - b.v[kPitch], head_yaw,
            nl12.mean, nr12.mean, nl12.min, nr12.min, nl12.delta, nr12.delta,
            bl12.mean, br12.mean, bl12.max, br12.max, bl12.delta, br12.delta,
            nl28.mean, nr28.mean, nl28.min, nr28.min,
            bl28.mean, br28.mean, bl28.min, br28.min,
            bl28.mean - br28.mean, nr28.mean - nl28.mean,
            bl28.min <= br28.min ? bl28.min : br28.min,
        };
        for (int i = 0; i < kAdaptiveBlinkFeatures; ++i) out[i] = float(f[i]);
    }

private:
    // One observation, or the baseline: the 8 blendshapes, both normalised EARs, iris height, head pitch.
    static constexpr int kNl = 8, kNr = 9, kSy = 10, kPitch = 11, kSampleSize = 12;
    struct Sample { double v[kSampleSize] = { 0, 0, 0, 0, 0, 0, 0, 0, 1.0, 1.0, 0, 0 }; };

    static Sample makeSample(double nl, double nr, const double bs[8], double sy, double pitch) {
        Sample s;
        for (int i = 0; i < 8; ++i) s.v[i] = bs[i];
        s.v[kNl] = nl;
        s.v[kNr] = nr;
        s.v[kSy] = sy;
        s.v[kPitch] = pitch;
        return s;
    }
    // Python's statistics.median, column by column: the mean of the two middle values for an even count.
    static Sample medianOf(const std::vector<Sample>& rows) {
        Sample out;
        std::vector<double> column(rows.size());
        const size_t mid = rows.size() / 2;
        for (int i = 0; i < kSampleSize; ++i) {
            for (size_t r = 0; r < rows.size(); ++r) column[r] = rows[r].v[i];
            std::sort(column.begin(), column.end());
            out.v[i] = rows.size() % 2 ? column[mid] : (column[mid - 1] + column[mid]) / 2.0;
        }
        return out;
    }
    void clearWindows() {
        for (CausalTimeWindow* w : { &w_nl12_, &w_nr12_, &w_bl12_, &w_br12_, &w_nl28_, &w_nr28_, &w_bl28_, &w_br28_ })
            w->clear();
    }

    bool has_started_ = false, has_last_t_ = false, locked_startup_ = false;
    double t0_ = 0.0, last_t_ = 0.0;
    int open_count_ = 0;
    std::vector<Sample> raw_, open_;            // start-up frames only (2.5 s)
    Sample cur_;
    CausalTimeWindow w_nl12_{ adaptive_blink::kShortWindowS }, w_nr12_{ adaptive_blink::kShortWindowS };
    CausalTimeWindow w_bl12_{ adaptive_blink::kShortWindowS }, w_br12_{ adaptive_blink::kShortWindowS };
    CausalTimeWindow w_nl28_{ adaptive_blink::kLongWindowS }, w_nr28_{ adaptive_blink::kLongWindowS };
    CausalTimeWindow w_bl28_{ adaptive_blink::kLongWindowS }, w_br28_{ adaptive_blink::kLongWindowS };
};

// MulticlassProbHysteresis: time-based smoothing of the four probabilities, then enter/exit thresholds per class.
class MulticlassProbHysteresis {
public:
    void reset() { *this = MulticlassProbHysteresis(); }
    const double* ema() const { return ema_; }

    int step(const double p[kBlinkClasses], double t) {
        namespace k = adaptive_blink;
        for (int i = 0; i < kBlinkClasses; ++i) {
            if (!std::isfinite(p[i])) { reset(); return 0; }
        }
        double alpha = 1.0;                     // 1 = take the new probabilities as they are
        if (has_smooth_) {
            const double dt = t - last_t_;
            if (dt <= 0.0 || dt > k::kMaxGapS) state_ = 0;                      // stall: forget, then test entry again below
            else alpha = 1.0 - std::exp(-dt / std::max(k::kHystEmaTauS, 1e-3));
        }
        for (int i = 0; i < kBlinkClasses; ++i) ema_[i] = alpha == 1.0 ? p[i] : (1.0 - alpha) * ema_[i] + alpha * p[i];
        has_smooth_ = true;
        last_t_ = t;

        if (state_ != 0 && ema_[state_] < k::kExitThresh) state_ = 0;
        if (state_ == 0) {
            if (ema_[3] >= k::kClosureEnter && ema_[3] >= ema_[1] && ema_[3] >= ema_[2]) state_ = 3;
            else if (ema_[1] >= k::kWinkEnter && ema_[1] > ema_[2]) state_ = 1;
            else if (ema_[2] >= k::kWinkEnter && ema_[2] > ema_[1]) state_ = 2;
        }
        return state_;
    }

private:
    bool has_smooth_ = false;
    double last_t_ = 0.0;
    double ema_[kBlinkClasses] = { 1.0, 0.0, 0.0, 0.0 };
    int state_ = 0;
};

} // namespace core
