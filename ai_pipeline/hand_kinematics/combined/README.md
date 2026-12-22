# Combined hand gesture + index tracking prototype (opt-in, source only)

This folder is a **standalone, opt-in CMake project**. It is **not** part of the
root CMake build and **not** run by CI. The built DLL is **not in git**: it is a
pre-release asset `hand_combined_tracker.dll` at
`https://github.com/ahmedkamel382/HandEye_ARVR_Tracker/releases/tag/hand7-assets-v1`
(SHA-256 `5cf6b011d56028109eba65d11e294a90e7ab757f4eecc4293585e3932fc52508`).
Download and verify:

```powershell
gh release download hand7-assets-v1 --repo ahmedkamel382/HandEye_ARVR_Tracker --pattern hand_combined_tracker.dll --dir .\assets\hand7
Get-FileHash .\assets\hand7\hand_combined_tracker.dll -Algorithm SHA256
```

Tests skip cleanly when the DLL is absent.

## Audit: which gesture forest is embedded?

The embedded forest is **C10_f32round (80 trees, depth 14, `min_samples_leaf=10`,
292,280 nodes)** — **not S5**:

- `generated_c/main.c`, `tu0.c`…`tu7.c` of the prototype are byte-identical to
  the C10_f32round generated C (only `header.h` differs: the forest symbols are
  internal in the combined DLL).
- `main.c` divides by `80` (C10 tree count); S5 divides by `60`.
- Calling `hand_combined_predict_features` on 4,300 vectors matched
  `model_c10.pkl` with **4300/4300 class agreement** and max abs error
  **5.55e-16**.
- Therefore the release asset `hand_combined_tracker.dll` embeds the same C10
  forest as the release asset `hand_gesture_7class_c10.dll` (the f32-rounded
  build equivalent to the original C10 DLL).

## Audit: `hand_features.py` duplication

The prototype's `python/hand_features.py` was **byte-identical** to
`ai_pipeline/hand_kinematics/hand_features.py`, so the duplicate was removed.
`python/combined_hands.py` adds `ai_pipeline/hand_kinematics` to `sys.path` and
imports the repo's single copy.

## Build (toolchain and command)

MSVC C++17 + C, CMake ≥ 3.20, Python 3 Development with `numpy`, `opencv-python`
and `mediapipe`. Generated C is **not** committed; pass its folder explicitly:

```powershell
cmake -S ai_pipeline/hand_kinematics/combined -B <build-dir> `
  -G "Visual Studio 18 2026" -A x64 `
  -DPython3_EXECUTABLE=<python-with-numpy-cv2-mediapipe> `
  -DHAND_COMBINED_FOREST_DIR=<folder-with-main.c-and-tu*.c>
cmake --build <build-dir> --config Release
```

MSVC flags: `/W3 /permissive- /utf-8`; links `Python3::Python`. Runtime needs
`python/combined_hands.py`, `assets/hand_landmarker.task` and the Python packages
above. Dependencies (dumpbin): `python313.dll`, `KERNEL32.dll`, `MSVCP140.dll`,
`VCRUNTIME140/140_1.dll`, `api-ms-win-crt-*`.

## Public C API (ABI v1, 17 exports)

Legacy (unchanged) `hand_index_*`: `version`, `abi_version`, `error_string`,
`config_default`, `result_init`, `create`, `process_bgr`, `destroy`.

Combined `hand_combined_*`:
`version`, `abi_version`, `error_string`, `config_default`, `result_init`,
`create`, `process_bgr`, `predict_features` (offline/test helper), `destroy`.

`hand_combined_config` adds `gesture_hand` / `tracking_hand`
(`0=auto/first`, `1=left`, `2=right`, assigned by MediaPipe handedness in the
mirrored/selfie view), `rejection_threshold` (default 0.75), and
`debounce_frames` (default 5). `hand_combined_result` returns 7 probabilities,
a debounced label (`-1` = NO HAND when the gesture hand is absent), the index
pointer (`x`, `y`, `camera_x`, `camera_y`, `-1` on LOST), and which hand filled
each role. Both APIs take a raw, unmirrored BGR8 frame; the DLL flips it
internally and returns pointer coordinates in that mirrored frame.

## Status

Offline tests pass (ABI/parity, handedness routing, mock-Python create/process,
NO HAND recovery). No camera validation of the combined DLL; tracking+gesture
live validation is limited to the separate C10 DLL guided test. This is a
prototype for a future PR.
