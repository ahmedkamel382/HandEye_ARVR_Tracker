// 7-class hand gesture backend (product default), loaded from a standalone
// TL2cgen DLL (pinned C10 by default; S5 selectable by argument/setting).
//
// The DLL keeps the six familiar exports (predict/get_num_*/get_*_type) but
// returns 7 raw probabilities (classes 0..6). No class is merged or dropped.
// The host-side policy in seven_class mode (the default) applies the
// single-user derived hysteresis: enter threshold 0.85, stay threshold 0.55
// for the currently held class, and N=5 consecutive-frame debounce; the stable
// class is emitted on the wire as 0 (no gesture) or 100+class (101..106), never
// as legacy ids 1..6. With seven_class disabled the policy reproduces the
// original 0.80 / N=5 / legacy {0 Neutral, 2 Fist} mapping for three_class.
#pragma once
#include "hand7_state_encoding.hpp"
#include "hand_math.hpp"

#include <cmath>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <stdexcept>
#include <string>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace core {

// Pure host policy for the 7-class model (no DLL): threshold + N-frame debounce +
// optional stay threshold for the currently held class (amendment 1(a)) + class ->
// state mapping. Default Config reproduces the original 0.80 / N=5 / legacy {0,2}
// behaviour exactly (kept for the unit tests); core_engine enables seven_class,
// hysteresis (0.85 enter / 0.55 stay) and N=5 for the product default.
class Hand7Policy {
public:
    static constexpr int kClasses = 7;
    static constexpr double kThreshold = 0.80;
    static constexpr int kDebounce = 5;

    struct Config {
        double enter_threshold = kThreshold;
        int debounce = kDebounce;
        bool stay_enabled = false;        // default OFF: original behaviour unchanged
        double stay_threshold = 0.55;     // single-user derived from C10 guided replay
        bool seven_class = false;         // default OFF: legacy {0,2} mapping
    };

    explicit Hand7Policy(const Config& cfg = Config{}) : cfg_(cfg) {}
    void configure(const Config& cfg) { cfg_ = cfg; reset(); }

    // result: 7 probabilities. state: legacy {0 Neutral, 2 Fist}; raw_class: 0..6.
    void update(const double* result, int& state, int& raw_class, double& confidence) {
        int seven = 0;
        update_internal(result, state, seven, raw_class, confidence);
    }

    // seven_class mode: state_out is the encoded wire state (0 or 100+class),
    // distinct from legacy ids 0..2 so an old OS layer cannot misinterpret it.
    void update_seven(const double* result, int& state_out, int& raw_class, double& confidence) {
        int legacy = 0;
        update_internal(result, legacy, state_out, raw_class, confidence);
        if (!cfg_.seven_class) state_out = legacy;
    }

    void reset() { pending_ = 0; count_ = 0; stable_ = 0; stable_raw_ = 0; raw_ = 0; }
    int lastRawClass() const { return raw_; }
    int lastStableClass() const {
        return cfg_.seven_class ? hand7_wire::encode(stable_) : stable_;
    }
    const Config& config() const { return cfg_; }

private:
    void update_internal(const double* result, int& legacy_out, int& seven_out,
                         int& raw_class, double& confidence) {
        int best = 0;
        for (int i = 1; i < kClasses; ++i)
            if (result[i] > result[best]) best = i;
        confidence = result[best];
        if (cfg_.stay_enabled && stable_raw_ > 0 && result[stable_raw_] >= cfg_.stay_threshold) {
            raw_class = stable_raw_;     // hold the currently stable class via stay threshold
        } else {
            raw_class = confidence >= cfg_.enter_threshold ? best : 0;
        }
        raw_ = raw_class;
        const int mapped = cfg_.seven_class ? raw_class : (raw_class == 2 ? 2 : 0);
        if (mapped == pending_) {
            ++count_;
        } else {
            pending_ = mapped;
            count_ = 1;
        }
        if (count_ >= cfg_.debounce) stable_ = mapped;
        legacy_out = stable_ == 2 ? 2 : 0;
        // stable_ stays a binary class 0..6; only the wire output is encoded.
        seven_out = hand7_wire::encode(stable_);
        stable_raw_ = stable_;
    }

    Config cfg_;
    int pending_ = 0;
    int count_ = 0;
    int stable_ = 0;
    int stable_raw_ = 0;
    int raw_ = 0;
};

class Hand7DllModel : public IHandModel {
public:
    static constexpr int kFeatures = 24;
    static constexpr int kClasses = 7;
    static constexpr double kThreshold = 0.80;
    static constexpr int kDebounce = 5;

    explicit Hand7DllModel(const std::string& path, const Hand7Policy::Config& policy = Hand7Policy::Config{})
        : path_(path), policy_(policy) {
        const size_t slash = path.find_last_of("\\/");
        display_name_ = "hand7 dll (" + (slash == std::string::npos ? path : path.substr(slash + 1)) + ")";
#ifdef _WIN32
        std::wstring wide;
        if (!path.empty()) {
            const int n = MultiByteToWideChar(CP_UTF8, 0, path.data(), int(path.size()), nullptr, 0);
            wide.assign(size_t(n), L'\0');
            MultiByteToWideChar(CP_UTF8, 0, path.data(), int(path.size()), &wide[0], n);
        }
        mod_ = LoadLibraryW(wide.c_str());
        if (!mod_)
            throw std::runtime_error("hand7 gesture DLL could not be loaded: " + path);
        try {
            validate_abi(path);
        } catch (...) {
            FreeLibrary(mod_);          // no HMODULE leak when validation throws
            mod_ = nullptr;
            throw;
        }
#else
        throw std::runtime_error("hand7 gesture DLL is Windows-only");
#endif
    }

    void reset() override { reset_state(); }
    bool self_gating() const override { return true; }

private:
#ifdef _WIN32
    void validate_abi(const std::string& path) {
        predict_ = reinterpret_cast<PredictFn>(GetProcAddress(mod_, "predict"));
        auto num_feature = reinterpret_cast<IntFn>(GetProcAddress(mod_, "get_num_feature"));
        auto num_target = reinterpret_cast<IntFn>(GetProcAddress(mod_, "get_num_target"));
        auto num_class = reinterpret_cast<ClassFn>(GetProcAddress(mod_, "get_num_class"));
        auto thr_type = reinterpret_cast<StrFn>(GetProcAddress(mod_, "get_threshold_type"));
        auto leaf_type = reinterpret_cast<StrFn>(GetProcAddress(mod_, "get_leaf_output_type"));
        if (!predict_ || !num_feature || !num_target || !num_class || !thr_type || !leaf_type)
            throw std::runtime_error("hand7 gesture DLL is missing the TL2cgen C API: " + path);
        if (int(num_feature()) != kFeatures || int(num_target()) != 1)
            throw std::runtime_error("hand7 gesture DLL has an unexpected feature/target count");
        int32_t classes[kClasses] = {};
        num_class(classes);
        if (int(classes[0]) != kClasses)
            throw std::runtime_error("hand7 gesture DLL must report 7 classes");
        if (std::strcmp(thr_type(), "float64") != 0 ||
            std::strcmp(leaf_type(), "float64") != 0)
            throw std::runtime_error("hand7 gesture DLL must use float64 thresholds and leaves");
    }
#endif

public:
    ~Hand7DllModel() override {
#ifdef _WIN32
        if (mod_) FreeLibrary(mod_);
#endif
    }

    Hand7DllModel(const Hand7DllModel&) = delete;
    Hand7DllModel& operator=(const Hand7DllModel&) = delete;

    void classify(const double* f, int& cls, double& confidence) override {
        cls = 0;
        confidence = 0.0;
        if (!f) {
            reset_state();
            return;
        }
        for (int i = 0; i < kFeatures; ++i) {
            if (!std::isfinite(f[i])) {
                reset_state();
                return;
            }
        }
#ifdef _WIN32
        double result[kClasses] = {};
        double entry[kFeatures] = {};
        for (int i = 0; i < kFeatures; ++i) entry[i] = f[i];
        {
            std::lock_guard<std::mutex> lock(mutex_);
            predict_(entry, 0, result);
        }
        for (int i = 0; i < kClasses; ++i) {
            if (!std::isfinite(result[i])) {
                reset_state();
                return;
            }
        }
        int raw_class = 0;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            policy_.update(result, cls, raw_class, confidence);
        }
#else
        (void)f;
#endif
    }

    /* Recognized class id (0..6) from the last classify() call, for logging/UI.
     * IHandModel::classify() can only return the mapped legacy state and confidence. */
    int lastRawClass() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return policy_.lastRawClass();
    }

    /* Debounced class 0..6 (or legacy {0,2} when seven_class is disabled). */
    int lastStableClass() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return policy_.config().seven_class ? policy_.lastStableClass() : 0;
    }

    void set_policy(const Hand7Policy::Config& cfg) {
        std::lock_guard<std::mutex> lock(mutex_);
        policy_.configure(cfg);
    }

    const char* name() const override { return display_name_.c_str(); }

private:
    void reset_state() {
        std::lock_guard<std::mutex> lock(mutex_);
        policy_.reset();
    }
    Hand7Policy policy_;

#ifdef _WIN32
    using PredictFn = void(__cdecl*)(void*, int, void*);
    using IntFn = std::int32_t(__cdecl*)();
    using ClassFn = void(__cdecl*)(std::int32_t*);
    using StrFn = const char*(__cdecl*)();
    HMODULE mod_ = nullptr;
    PredictFn predict_ = nullptr;
#endif
    std::string path_;
    std::string display_name_;
    mutable std::mutex mutex_;
};

// Fail-closed stand-in used when the 7-class DLL is missing or invalid: the
// hand landmarker keeps producing the pointer (so cursor movement still works)
// while the gesture state stays 0 (no gesture action is ever emitted).
class DisabledHandModel : public IHandModel {
public:
    void classify(const double*, int& cls, double& confidence) override {
        cls = 0;
        confidence = 0.0;
    }
    const char* name() const override { return "disabled (7-class model unavailable)"; }
    bool self_gating() const override { return true; } // state stays 0: no 0.55 gate, no vote, no gesture
};

}  // namespace core
