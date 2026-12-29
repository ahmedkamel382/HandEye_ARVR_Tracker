#include "sounds.hpp"

#include <windows.h>
#include <mmsystem.h>

#include <algorithm>
#include <array>
#include <cmath>

namespace osi::app {
namespace {

constexpr int kRate = 44100;
constexpr double kPi = 3.14159265358979323846;
constexpr double kSecondNote = 0.095; // seconds after the first
constexpr double kLength = 0.55;
constexpr double kPeak = 0.22; // of full scale: noticeable, never startling

// A bell: a few partials, the higher ones quieter and gone sooner.
double note(double frequency, double t) {
    if (t < 0.0) {
        return 0.0;
    }
    struct Partial {
        double ratio, level, decay;
    };
    constexpr Partial kPartials[] = {{1.0, 1.0, 9.0}, {2.0, 0.28, 14.0}, {3.01, 0.10, 22.0}, {5.4, 0.04, 40.0}};
    double sum = 0.0;
    for (const Partial& p : kPartials) {
        sum += p.level * std::exp(-p.decay * t) * std::sin(2.0 * kPi * frequency * p.ratio * t);
    }
    return sum * std::min(1.0, t / 0.004); // a soft start, without a click
}

void append(std::vector<std::uint8_t>& out, std::uint32_t value, int bytes) {
    for (int i = 0; i < bytes; ++i) {
        out.push_back(static_cast<std::uint8_t>(value >> (8 * i)));
    }
}

void append(std::vector<std::uint8_t>& out, const char* tag) { out.insert(out.end(), tag, tag + 4); }

} // namespace

std::vector<std::uint8_t> make_sound(Sound sound) {
    const bool on = sound == Sound::ControlOn;
    constexpr double kLow = 587.33, kHigh = 880.0; // D5 and A5, a fifth apart
    const double first = on ? kLow : kHigh, second = on ? kHigh : kLow;

    std::vector<double> samples(static_cast<std::size_t>(kRate * kLength));
    double loudest = 0.0;
    for (std::size_t i = 0; i < samples.size(); ++i) {
        const double t = static_cast<double>(i) / kRate;
        const double fade = std::min(1.0, (kLength - t) / 0.05);
        samples[i] = (0.8 * note(first, t) + note(second, t - kSecondNote)) * fade;
        loudest = std::max(loudest, std::abs(samples[i]));
    }

    const auto data_bytes = static_cast<std::uint32_t>(samples.size() * 2);
    std::vector<std::uint8_t> wav;
    wav.reserve(44 + data_bytes);
    append(wav, "RIFF");
    append(wav, 36 + data_bytes, 4);
    append(wav, "WAVE");
    append(wav, "fmt ");
    append(wav, 16, 4);
    append(wav, 1, 2); // PCM
    append(wav, 1, 2); // mono
    append(wav, kRate, 4);
    append(wav, kRate * 2, 4);
    append(wav, 2, 2);
    append(wav, 16, 2);
    append(wav, "data");
    append(wav, data_bytes, 4);
    for (const double sample : samples) {
        append(wav, static_cast<std::uint16_t>(static_cast<std::int16_t>(std::lround(sample / loudest * kPeak * 32767.0))), 2);
    }
    return wav;
}

void play_sound(Sound sound) noexcept {
    try {
        // Kept for the life of the process: Windows reads the memory while it plays.
        static const std::array<std::vector<std::uint8_t>, 2> sounds{make_sound(Sound::ControlOn), make_sound(Sound::ControlOff)};
        PlaySoundW(reinterpret_cast<LPCWSTR>(sounds[static_cast<std::size_t>(sound)].data()), nullptr,
                   SND_MEMORY | SND_ASYNC | SND_NODEFAULT);
    } catch (...) { // a missing sound is no reason to stop
    }
}

void stop_sounds() noexcept { PlaySoundW(nullptr, nullptr, 0); }

} // namespace osi::app
