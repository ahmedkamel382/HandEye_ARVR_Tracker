// Optional 7-class hand gesture backend, loaded from a standalone TL2cgen DLL.
//
// The DLL keeps the six familiar exports (predict/get_num_*/get_*_type) but
// returns 7 probabilities (classes 0..6). This adapter applies the host-side
// policy: palm (class 1) is merged into no_gesture, the rejection threshold is
// 0.80, debounce is 5 consecutive frames, and only class 2 (fist) maps to the
// legacy Fist state (2). Classes 3-6 are recognised but intentionally have no
// action yet. Everything else maps to legacy Neutral (0).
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
#include <windows.h>
#endif

namespace core {

class Hand7DllModel : public IHandModel {
public:
    static constexpr int kFeatures = 24;
    static constexpr int kClasses = 7;
    static constexpr double kThreshold = 0.80;
    static constexpr int kDebounce = 5;

    explicit Hand7DllModel(const std::string& path) : path_(path) {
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
#else
        throw std::runtime_error("hand7 gesture DLL is Windows-only");
#endif
    }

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
        // Palm (class 1) is intentionally folded into no_gesture.
        result[0] += result[1];
        result[1] = 0.0;
        int best = 0;
        for (int i = 1; i < kClasses; ++i)
            if (result[i] > result[best]) best = i;
        confidence = result[best];
        int state = 0;
        if (best != 0 && confidence >= kThreshold && best == 2)
            state = 2;                       // fist: the only mapped OS trigger
        // Classes 3..6 are recognised but intentionally not mapped to actions.
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (state == pending_) {
                ++pending_count_;
            } else {
                pending_ = state;
                pending_count_ = 1;
            }
            if (pending_count_ >= kDebounce) stable_ = state;
            cls = stable_;
        }
#else
        (void)f;
#endif
    }

    const char* name() const override { return "hand7 dll (7-class S5)"; }

private:
    void reset_state() {
        std::lock_guard<std::mutex> lock(mutex_);
        pending_ = 0;
        pending_count_ = 0;
        stable_ = 0;
    }

#ifdef _WIN32
    using PredictFn = void(__cdecl*)(void*, int, void*);
    using IntFn = std::int32_t(__cdecl*)();
    using ClassFn = void(__cdecl*)(std::int32_t*);
    using StrFn = const char*(__cdecl*)();
    HMODULE mod_ = nullptr;
    PredictFn predict_ = nullptr;
#endif
    std::string path_;
    std::mutex mutex_;
    int pending_ = 0;
    int pending_count_ = 0;
    int stable_ = 0;
};

}  // namespace core
