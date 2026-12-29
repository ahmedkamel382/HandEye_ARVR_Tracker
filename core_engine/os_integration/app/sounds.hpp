#pragma once

#include <cstdint>
#include <vector>

namespace osi::app {

enum class Sound : std::uint8_t { ControlOn, ControlOff };

// The app's own sounds, computed here (no recordings): two soft bell notes, rising for on and falling for off.
// Returns a complete WAV file.
std::vector<std::uint8_t> make_sound(Sound sound);

// Starts playing and returns; a new sound replaces the one still playing. Silent without an audio device.
void play_sound(Sound sound) noexcept;
void stop_sounds() noexcept; // before the program ends

} // namespace osi::app
