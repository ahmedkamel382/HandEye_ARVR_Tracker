// Optional 7-class hand gesture backend, loaded from a standalone TL2cgen DLL.
//
// The DLL keeps the six familiar exports (predict/get_num_*/get_*_type) but
// returns 7 raw probabilities (classes 0..6). No class is merged or dropped.
// This adapter applies the host-side policy: rejection threshold 0.80, debounce
// 5 consecutive frames, and only class 2 (fist) maps to the legacy Fist state
// (2). Every other class — including palm (1), dislike, like, peace and one —
// stays recognized (see lastRawClass()) but maps to legacy Neutral (0), because
// the old Pinch click/drag behavior does not exist in the 7-class path.
#pragma once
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
// class -> legacy-state mapping. Kept separate so unit tests can drive it exactly.
class Hand7Policy {
public:
    static constexpr int kClasses = 7;
    static constexpr double kThreshold = 0.80;
    static constexpr int kDebounce = 5;

    // result: 7 probabilities. state: legacy {0 Neutral, 2 Fist}; raw_class: 0..6.
    void update(const double* result, int& state, int& raw_class, double& confidence) {
        int best = 0;
        for (int i = 1; i < kClasses; ++i)
            if (result[i] > result[best]) best = i;
        confidence = result[best];
        raw_class = confidence >= kThreshold ? best : 0;
        raw_ = raw_class;
        int mapped = raw_class == 2 ? 2 : 0;   // fist is the only OS trigger
        if (mapped == pending_) {
            ++count_;
        } else {
            pending_ = mapped;
            count_ = 1;
        }
        if (count_ >= kDebounce) stable_ = mapped;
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
    static constexpr double kThreshold = 0.80;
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

    /* Recognized class id (0..6) from the last classify() call, for logging/UI.
     * IHandModel::classify() can only return the mapped legacy state and confidence. */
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

}  // namespace core
