// Optional 7-class hand gesture backend, loaded from a standalone TL2cgen DLL.
//
// The DLL keeps the six familiar exports (predict/get_num_*/get_*_type) but
// returns 7 raw probabilities (classes 0..6). No class is merged or dropped.
// Host policy (Hand7Policy): a gesture starts at 0.85, stays on at 0.55, needs
// 5 consecutive frames, and is reported as 0 (none) or 100 + class (101..106).
#pragma once
#include "hand_math.hpp"

#include <cmath>
#include <cstdint>
#include <cstring>
#include <memory>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif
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

// Pure host policy for the 7-class model (no DLL). Matches classify() in
// ai_pipeline/hand_kinematics/hand7/hand7_mapping.py with seven_class=True,
// stay_enabled=True, threshold=0.85. Kept separate so unit tests can drive it.
class Hand7Policy {
public:
    static constexpr int kClasses = 7;
    static constexpr double kThreshold = 0.85;       // a gesture starts here
    static constexpr double kStayThreshold = 0.55;   // the stable gesture stays on here
    static constexpr int kDebounce = 5;
    static constexpr int kStateBase = 100;           // wire state: 0 or 100 + class

    // result: 7 probabilities. state: 0 or 101..106; raw_class: 0..6.
    void update(const double* result, int& state, int& raw_class, double& confidence) {
        int best = 0;
        for (int i = 1; i < kClasses; ++i)
            if (result[i] > result[best]) best = i;
        confidence = result[best];

        const int held = stable_ > 0 ? stable_ - kStateBase : 0;
        if (held > 0 && result[held] >= kStayThreshold)
            raw_class = held;
        else
            raw_class = confidence >= kThreshold ? best : 0;
        raw_ = raw_class;

        const int wire = raw_class > 0 ? kStateBase + raw_class : 0;
        if (wire == pending_) {
            ++count_;
        } else {
            pending_ = wire;
            count_ = 1;
        }
        if (count_ >= kDebounce) stable_ = wire;
        state = stable_;
    }

    void reset() { pending_ = 0; count_ = 0; stable_ = 0; raw_ = 0; }
    int lastRawClass() const { return raw_; }

private:
    int pending_ = 0;
    int count_ = 0;
    int stable_ = 0;
    int raw_ = 0;
};

class Hand7DllModel : public IHandModel {
public:
    static constexpr int kFeatures = 24;
    static constexpr int kClasses = 7;
    static constexpr double kThreshold = 0.85;
    static constexpr int kDebounce = 5;

    explicit Hand7DllModel(const std::string& path) : path_(path) {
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

    /* Recognized class id (0..6) from the last classify() call, for logging/UI. */
    int lastRawClass() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return policy_.lastRawClass();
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

// Used when the hand7 DLL is missing or broken: never reports a gesture. Hand
// landmarks are still tracked, so the fingertip cursor keeps working.
class NoGestureHandModel : public IHandModel {
public:
    void classify(const double*, int& cls, double& confidence) override { cls = 0; confidence = 0.0; }
    const char* name() const override { return "gestures OFF (hand7 DLL unavailable)"; }
    bool self_gating() const override { return true; }
};

// error stays empty when the DLL loaded; otherwise it says why it did not.
inline std::unique_ptr<IHandModel> loadHand7OrDisabled(const std::string& path, std::string& error) {
    error.clear();
#ifdef _WIN32
    struct QuietLoad {   // a bad DLL must fail, not wait on a "Bad Image" popup
        DWORD old = 0;
        QuietLoad() { SetThreadErrorMode(SEM_FAILCRITICALERRORS, &old); }
        ~QuietLoad() { SetThreadErrorMode(old, nullptr); }
    } quiet;
#endif
    try {
        return std::unique_ptr<IHandModel>(new Hand7DllModel(path));
    } catch (const std::exception& e) {
        error = e.what();
        return std::unique_ptr<IHandModel>(new NoGestureHandModel());
    }
}

}  // namespace core
