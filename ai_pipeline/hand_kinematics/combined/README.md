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
- `model_c10.pkl` (in git at `assets/hand7/model_c10.pkl`) SHA-256:
  `af63d1966e10ed25f36803f11137782cdb1d6e7f887b7333afc069c96115c1ef`.
- **Class IDs (same as `--hand7`):** `0=no_gesture`, `1=palm`, `2=fist`,
  `3=dislike`, `4=like`, `5=peace`, `6=one`. No palm merge: palm stays class 1.
- **S5 possibility (estimate only, not built):** `S5_f32round` (60 trees,
  ~34.7 MiB) generated C could be embedded later by pointing
  `-DHAND_COMBINED_FOREST_DIR` at its generated C with the same one-line
  `header.h` patch (remove `dllexport`); the CMake option handles 7 classes,
  24 features and the `/60` tree divisor unchanged.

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

## `--hand7` vs combined prototype

Both paths use raw 7-class probabilities, the same 24 features, class IDs and
six TL2cgen gesture symbols; both return palm as a class (no palm merge).

| | `--hand7` | Combined prototype |
|---|---|---|
| Forest | S5_f32round (60 trees) | C10_f32round (80 trees) |
| Threshold | 0.80 host default (configurable) | 0.75 default **inside the DLL** (config field) |
| Debounce N=5 | host | inside the combined DLL |
| Returned label | only fist reaches legacy OS state; others → Neutral | `gesture_label` = any class 1–6 above threshold; `-1` = NO HAND |

**Integrators must not assume fist-only behavior from the combined DLL.**
Aligning its threshold and label policy with `--hand7` is a planned follow-up PR
(C++ change plus a new DLL); this PR does not change combined C++ or rebuild any
DLL.

## Status

Offline tests pass (ABI/parity, handedness routing, mock-Python create/process,
NO HAND recovery). The combined DLL **was run live 35 times by the author**
(2026-12-18 → 2026-12-21, ~12k recorded frames). Its committed summary
(`assets/hand7/evidence/live/combined_runs_summary.json`) has **no ground truth**:
frame counts and detection rates only. C10 was validated live through the
standalone DLL with the recorded guided test. S5 recorded compare runs are
analyzed in `assets/hand7/evidence/live/` (13 runs); C10 was better live in
every cut.

## Packaging and integration caveats

- The CMake target output is `hand_gesture_index_combined.dll`; the published
  release asset was renamed `hand_combined_tracker.dll`.
- The release build links **`python313.dll`** and the dynamic MSVC/UCRT runtime.
  This is **incompatible with `core_engine.exe`'s embedded `python311.dll`**, so
  it must **NOT** be shipped in the final `.exe`; it is a standalone prototype.
- Its policy differs from `--hand7`: threshold **0.75 inside the DLL**, raw
  `gesture_label` 1-6 (including palm), `-1` for no hand, no fist-only mapping.
