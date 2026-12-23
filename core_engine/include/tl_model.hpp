// Runs a Treelite/TL2cgen model that was compiled to a Windows .dll (what gaze_intent.py loads with tl2cgen.Predictor),
// but natively: no Python, no GIL, microseconds per call. Same binaries as the Python reference => same answers.
//
// The .dll exports the TL2cgen C API:  predict(union Entry*, int pred_margin, <float|double>* result),
// get_num_feature, get_num_target, get_num_class, get_threshold_type, get_leaf_output_type.
// Entry holds the feature value as float or double, depending on get_threshold_type() (what Predictor does too).
//
// Windows only (it is a .dll). Elsewhere the constructor throws.
#pragma once
#include <cmath>
#include <cstdint>
#include <algorithm>
#include <cstring>
#include <filesystem>
#include <memory>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <vector>

#include "forest.hpp"

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <bcrypt.h>
#ifdef _MSC_VER
#pragma comment(lib, "bcrypt.lib")   // part of Windows; here so that every program including this header links it
#endif
#endif

namespace core {

class TlModel {
public:
    TlModel(const std::string& path, int expected_features, bool classifier) : path_(path) {
#ifdef _WIN32
        std::wstring w;
        if (!path.empty()) {
            const int n = MultiByteToWideChar(CP_UTF8, 0, path.data(), int(path.size()), nullptr, 0);
            w.assign(size_t(n), L'\0');
            MultiByteToWideChar(CP_UTF8, 0, path.data(), int(path.size()), &w[0], n);
        }
        mod_.reset(LoadLibraryW(w.c_str()));
        if (!mod_)
            throw std::runtime_error("gaze model could not be loaded: " + path + " (Windows error " +
                                     std::to_string(GetLastError()) + "). The three .dll files must be in "
                                     "<ai-root>/gaze_intent/models (or pass --gaze-models DIR)");
        predict_ = reinterpret_cast<PredictFn>(GetProcAddress(mod_.get(), "predict"));
        auto numFeature = reinterpret_cast<IntFn>(GetProcAddress(mod_.get(), "get_num_feature"));
        auto numTarget  = reinterpret_cast<IntFn>(GetProcAddress(mod_.get(), "get_num_target"));
        auto numClass   = reinterpret_cast<ClassFn>(GetProcAddress(mod_.get(), "get_num_class"));
        auto thrType    = reinterpret_cast<StrFn>(GetProcAddress(mod_.get(), "get_threshold_type"));
        auto leafType   = reinterpret_cast<StrFn>(GetProcAddress(mod_.get(), "get_leaf_output_type"));
        if (!predict_ || !numFeature || !numTarget || !numClass || !thrType || !leafType)
            throw std::runtime_error("gaze model is not a TL2cgen model (missing exports): " + path);

        thr64_  = std::strcmp(thrType(), "float64") == 0;
        leaf64_ = std::strcmp(leafType(), "float64") == 0;
        n_feat_ = numFeature();
        if (n_feat_ != expected_features)
            throw std::runtime_error("gaze model " + path + " expects " + std::to_string(n_feat_) +
                                     " features, the engine sends " + std::to_string(expected_features));
        const int targets = numTarget();
        int32_t nc[16] = {};
        if (targets < 1 || targets > 16) throw std::runtime_error("unsupported gaze model (targets): " + path);
        numClass(nc);
        n_class_ = nc[0];
        int max_class = 1;
        for (int t = 0; t < targets; ++t) max_class = nc[t] > max_class ? nc[t] : max_class;
        if (classifier ? n_class_ < 2 : n_class_ != 1)
            throw std::runtime_error(std::string("gaze model is not a ") + (classifier ? "classifier: " : "regressor: ") + path);
        entry_.assign(size_t(n_feat_) * (thr64_ ? 8 : 4), 0);
        res_.assign(size_t(targets * max_class + 8) * 8, 0);
#else
        (void)expected_features; (void)classifier;
        throw std::runtime_error("the gaze models are Windows .dll files: " + path);
#endif
    }
    TlModel(const TlModel&) = delete;
    TlModel& operator=(const TlModel&) = delete;

    // Class with the highest score (first one wins a tie, like numpy.argmax).
    // P0 safety guard: any non-finite input feature or non-finite leaf output defaults safely to 0 (Neutral),
    // preventing Treelite's default-left NaN branch from ever firing class 3 (Sustained Closure).
    int classify(const float* f) {
        if (!f || n_feat_ <= 0 || n_class_ <= 0) return 0;
        for (int i = 0; i < n_feat_; ++i) {
            if (!std::isfinite(f[i])) return 0;
        }
        run(f);
        double best_v = value(0);
        if (!std::isfinite(best_v)) return 0;
        int best = 0;
        for (int k = 1; k < n_class_; ++k) {
            const double vk = value(k);
            if (!std::isfinite(vk)) return 0;
            if (vk > best_v) { best_v = vk; best = k; }
        }
        return (best >= 0 && best < n_class_) ? best : 0;
    }
    double regress(const float* f) { run(f); return value(0); }
    // All class probabilities. Same P0 guard as classify(): any non-finite input feature or output gives
    // [1, 0, 0, ...] (Neutral) and false. `count` must be the number of classes of the model.
    bool predictProba(const float* f, double* probs, int count) {
        for (int k = 0; k < count; ++k) probs[k] = k == 0 ? 1.0 : 0.0;
        if (!f || n_feat_ <= 0 || n_class_ != count) return false;
        for (int i = 0; i < n_feat_; ++i) {
            if (!std::isfinite(f[i])) return false;
        }
        run(f);
        for (int k = 0; k < count; ++k) {
            if (!std::isfinite(value(k))) return false;
        }
        for (int k = 0; k < count; ++k) probs[k] = value(k);
        return true;
    }
    int classes() const { return n_class_; }
    const std::string& path() const { return path_; }

private:
#ifdef _WIN32
    using PredictFn = void (*)(void*, int, void*);
    using IntFn = int32_t (*)(void);
    using ClassFn = void (*)(int32_t*);
    using StrFn = const char* (*)(void);

    void run(const float* f) {
        for (int i = 0; i < n_feat_; ++i) {
            if (thr64_) { const double d = f[i]; std::memcpy(&entry_[size_t(i) * 8], &d, 8); }
            else        { std::memcpy(&entry_[size_t(i) * 4], &f[i], 4); }
        }
        std::fill(res_.begin(), res_.end(), decltype(res_)::value_type{});  // value-initialised element type: no int->byte narrowing (C4244)
        predict_(entry_.data(), 0, res_.data());
    }
    double value(int k) const {
        if (leaf64_) { double d; std::memcpy(&d, &res_[size_t(k) * 8], 8); return d; }
        float v; std::memcpy(&v, &res_[size_t(k) * 4], 4); return double(v);
    }
    struct Unload { void operator()(HMODULE module) const { FreeLibrary(module); } };
    std::unique_ptr<std::remove_pointer_t<HMODULE>, Unload> mod_;   // also unloads when the constructor throws
    PredictFn predict_ = nullptr;
#else
    void run(const float*) {}
    double value(int) const { return 0.0; }
#endif
    std::string path_;
    bool thr64_ = false, leaf64_ = false;
    int n_feat_ = 0, n_class_ = 0;
    std::vector<unsigned char> entry_, res_;
};

class TlForest : public IForest {
public:
    explicit TlForest(const std::string& path) : m_(path, kGazeFeatures, true) {}
    int predict(const float* f) override { return m_.classify(f); }
    const char* name() const override { return "treelite .dll (gesture_model.dll)"; }
private:
    TlModel m_;
};

class TlRegressor : public IRegressor {
public:
    explicit TlRegressor(const std::string& path) : m_(path, kPoseFeatures, false) {}
    double predict(const float* f) override { return m_.regress(f); }
    const char* name() const override { return "treelite .dll"; }
private:
    TlModel m_;
};

// The adaptive blink model, blink_adaptive_et.dll. Optional: the constructor throws when the file is missing or is not
// EXACTLY the released model, and the caller then uses the hybrid detector. The C++ feature code and thresholds in
// blink_adaptive.hpp belong to this one model, so its SHA-256 is pinned here. After retraining, update the digest;
// the parity test compares it with blink_adaptive_et_spec.json.
class TlAdaptiveBlink : public IProbClassifier {
public:
    static constexpr const char* kFileName = "blink_adaptive_et.dll";
    static constexpr const char* kSha256 = "a34be97918c4c40478b4771b6089e1143574ab0f62e8dd3c7b41c53b3d7f572d";

    explicit TlAdaptiveBlink(const std::string& path) {
#ifdef _WIN32
        // One absolute path for the check and for the load: LoadLibrary searches other folders for a relative one.
        std::error_code ec;
        const std::filesystem::path full = std::filesystem::absolute(std::filesystem::u8path(path), ec);
        if (ec) throw std::runtime_error("invalid path: " + path);
        // Kept open without write sharing until the model is loaded, so the checked file is the loaded file.
        const HANDLE file = CreateFileW(full.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                                        FILE_FLAG_SEQUENTIAL_SCAN, nullptr);
        if (file == INVALID_HANDLE_VALUE)
            throw std::runtime_error(std::string(kFileName) + " cannot be read (Windows error " +
                                     std::to_string(GetLastError()) + "): " + path);
        const std::unique_ptr<void, decltype(&CloseHandle)> closer(file, &CloseHandle);
        if (sha256(file) != kSha256)
            throw std::runtime_error(std::string(kFileName) + " is not the released model (SHA-256 differs): " + path);
        m_.reset(new TlModel(full.u8string(), kAdaptiveBlinkFeatures, true));
        if (m_->classes() != kBlinkClasses)
            throw std::runtime_error(std::string(kFileName) + " does not have " + std::to_string(kBlinkClasses) + " classes");
#else
        throw std::runtime_error("the gaze models are Windows .dll files: " + path);
#endif
    }
    bool predictProba(const float* f, double* probs) override { return m_->predictProba(f, probs, kBlinkClasses); }
    const char* name() const override { return "treelite .dll (blink_adaptive_et.dll)"; }

private:
#ifdef _WIN32
    // Lower-case hex digest of an open file; empty if anything fails.
    static std::string sha256(HANDLE file) {
        BCRYPT_ALG_HANDLE alg = nullptr;
        BCRYPT_HASH_HANDLE hash = nullptr;
        unsigned char digest[32] = {};
        bool ok = BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) >= 0 &&
                  BCryptCreateHash(alg, &hash, nullptr, 0, nullptr, 0, 0) >= 0;
        std::vector<unsigned char> buf(1 << 20);
        DWORD n = 0;
        while (ok) {
            ok = ReadFile(file, buf.data(), DWORD(buf.size()), &n, nullptr) != 0;
            if (!ok || n == 0) break;
            ok = BCryptHashData(hash, buf.data(), n, 0) >= 0;
        }
        ok = ok && BCryptFinishHash(hash, digest, sizeof digest, 0) >= 0;
        if (hash) BCryptDestroyHash(hash);
        if (alg) BCryptCloseAlgorithmProvider(alg, 0);
        std::string hex;
        if (!ok) return hex;
        for (const unsigned char byte : digest) {
            hex += "0123456789abcdef"[byte >> 4];
            hex += "0123456789abcdef"[byte & 15];
        }
        return hex;
    }
#endif
    std::unique_ptr<TlModel> m_;
};

} // namespace core
