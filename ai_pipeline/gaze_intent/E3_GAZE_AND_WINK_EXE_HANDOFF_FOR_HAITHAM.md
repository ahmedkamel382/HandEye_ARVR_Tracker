# Engineer 3 (Gaze Tracking & Blink/Wink Intent) — Final `.exe` Packaging & Verification Handoff for Engineer 5 (Haitham)

- **From:** Ahmed Khalid (`@ahmedkamel382`) — Project Owner, Engineer 3 (Gaze Tracking & Blink/Wink Intent), Temporary Acting Core Engine Implementer
- **To:** Haitham (`@Heithamreal`) — Engineer 5 (OS Integration, Tray/Tester & Final `.exe` Packaging / Safety)
- **CC:** Karim Hossam (`@Karim-killer14`, Engineer 1 — Core Engine), Omar (`@AmoryCR`, Engineer 2 — Hand Kinematics), Bassel Adel (`@Basselad`, Engineer 4 — DSP & Evaluation)
- **Date:** `2026-12-18`
- **Source Branch:** `feat/e3-blink-v2-collector-and-loso` (targeted to merge into `first-full-working-demo`)
- **Official Frozen R1 `core_engine` Baseline:** Merge commit `b12e9184ca2b8c0d7e28d171e697dee3ff6c8c7b` (tree `965dc0ee8faec107bf5ae46654e3a5264eaa9f16`) — **ZERO C++, DSP, OS-Integration, or `evaluation/engineer4/` files were modified by this PR.**

---

## 1. Executive Summary & Exact Artifact Manifest

This document provides the complete, source-verified technical handoff for **all Engineer 3 deliverables** — covering both **Part A (Gaze Tracking)** and **Part B (Blink / Wink / Sustained-Closure Intent across all 3 modes)** — so Engineer 5 can package, test, and verify the final Windows `core_engine.exe` bundle cleanly with zero ambiguity.

### Key Status Distinction (Read First)
1. **Already wired natively into C++ `core_engine.exe` today (`b12e9184`):**
   - **Gaze Tracking:** `gaze_yaw.dll`, `gaze_pitch.dll`, `assets/face_landmarker.task` via `core_engine/include/gaze_math.hpp` (`core::GazeNative`) and `core_engine/include/tl_model.hpp` (`core::TlRegressor`).
   - **Blink / Wink Default (`--blink-mode hybrid`):** `HybridBlinkDetector v2` (dual-regime 487-row blendshapes+EAR / 484-row EAR-only) ported 1:1 into `core_engine/include/gaze_math.hpp`, backed by `ai_pipeline/gaze_intent/hybrid_blink_spec.json`.
   - **Blink / Wink Legacy Fallback (`--blink-mode legacy`):** `gesture_model.dll` loaded via `core::TlForest`.
2. **Newly delivered in this PR (Python-side gated behind `--blink-mode adaptive_ml`, production default unchanged):**
   - **Adaptive ML Blink/Wink Classifier:** `ai_pipeline/gaze_intent/models/blink_adaptive_et.dll` (`44,171,776` B, TL2cgen compiled C DLL, `0.093 ms/frame` zero-copy `ctypes`, `max_abs_err = 8.49e-14` vs `sklearn`) + `blink_adaptive_et_spec.json` + shared causal feature/hysteresis module `blink_adaptive_features.py`.
   - Validated on **5-subject, 16-session strict LOSO** (`106,852` frames, `445` intentional episodes): **Overall Frame Accuracy `93.16%`** (vs `86.92%` Prod), **Macro-F1 `0.8301`** (vs `0.6985` Prod, `+0.1316`), **Overall Intentional Action Success Rate `88.5%` (`394/445`)** (vs `74.8%` Prod), **Clear-Glasses Macro-F1 `0.8671`** (vs `0.6243` Prod, Karim `s4_glasses` `0.5934 -> 0.9582`), and confirmed working live on Ahmed's webcam (`run_gaze.py --blink-mode adaptive_ml`).
   - Production default remains **`--blink-mode hybrid`** in both C++ `core_engine.exe` and Python `gaze_intent.py` / `run_gaze.py` with one-step revert preserved.

### Complete Engineer 3 Artifact Manifest (100% Source & Hash Verified)

| Artifact Path (Repo-Relative) | Exact Bytes | SHA-256 | Wired in C++ `core_engine.exe`? | Purpose |
|---|---:|---|---|---|
| `assets/face_landmarker.task` | `3,758,596` | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` | **Yes** (via Python bridge `FaceLandmarkExtractor`) | MediaPipe Face Landmarker (`478` landmarks + `4x4` pose + `52` ARKit blendshapes) |
| `ai_pipeline/gaze_intent/models/gaze_yaw.dll` | `4,615,680` | `ba92f51a4c6b65799f4d038b9d8c78ed9ba08351c041d88ad4dae58a9b19e0a7` | **Yes** (`core::TlRegressor`, 5 features -> 1 float64) | Eye-in-socket relative horizontal gaze yaw regressor (`abs_yaw = rel_yaw + head_yaw`) |
| `ai_pipeline/gaze_intent/models/gaze_pitch.dll` | `7,386,624` | `f768cbcfc45547a23f328e464d08356db739a951f6f92df1fbe9145c5cf1d2f8` | **Yes** (`core::TlRegressor`, 5 features -> 1 float64) | Direct absolute world vertical gaze pitch regressor (`abs_pitch`) |
| `ai_pipeline/gaze_intent/models/gesture_model.dll` | `233,984` | `457c3be83b1604e59aa064a7977b157733841850f693ad39d1aba7c641640af3` | **Yes** (`core::TlForest`, 6 features -> 4 classes) | Legacy EAR-only fallback classifier (`--blink-mode legacy` only) |
| `ai_pipeline/gaze_intent/hybrid_blink_spec.json` | `4,595` | `7e7756d6063e3f5d258f3d1901d482195b09f2011da40b1a9c0fc5db5752e0ce` | **Yes** (constants mirrored 1:1 in `gaze_math.hpp`) | Production default `HybridBlinkDetector v2` specification & thresholds |
| `ai_pipeline/gaze_intent/models/blink_adaptive_et.dll` | `44,171,776` | `a34be97918c4c40478b4771b6089e1143574ab0f62e8dd3c7b41c53b3d7f572d` | **Optional (Python-gated now; Option B blueprint below)** | New 51-feature causal ExtraTrees classifier (`--blink-mode adaptive_ml`, 4 classes) |
| `ai_pipeline/gaze_intent/models/blink_adaptive_et_spec.json` | `6,398` | `513d406fb2a8d151ff13c3198553eb048e6970896cd5ce5e9045e78a77d809e5` | **Optional** (Python `AdaptiveBlinkDetector`) | Exact SHA-256, 51-feature order, hysteresis params, and 16-session training provenance |
| `ai_pipeline/gaze_intent/gaze_intent.py` | `65,631` | `f3336a54da4b478c08cdf7fdd8b5fbb770a15e984a490ba97b12b8bc01b3a5ad` | Reference Python mirror of `gaze_math.hpp` | Gaze + all 3 blink modes (`hybrid`, `adaptive_ml`, `legacy`) + opt-in CSV telemetry |
| `ai_pipeline/gaze_intent/blink_adaptive_features.py` | `25,107` | `f975714db51f5a87adff16bd4f64cc4ae1558d8018b5a223c97fb7f9b223c361` | Reference for Option B C++ port | Single-source-of-truth causal 51-feature extractor, hysteresis & zero-copy `ctypes` loader |
| `ai_pipeline/gaze_intent/run_gaze.py` | `15,298` | `c08d76a75485142db7dee299b838f749e9e9b3eba8122e9055bd1f005f8c5554` | Standalone Python tester/visualizer | Interactive 9-point Ridge gaze demo + `--skip-calib` (`invert=True` fixed) + `--blink-mode` |
| `ai_pipeline/gaze_intent/train_blink_model.py` | `68,146` | `bb14bdc37b83910204c0be4715e528c76420a4136167a2eab7afc53c80bac103` | Offline training/LOSO CLI | Strict LOSO benchmark, `StateDebouncer` C++ parity eval, TL2cgen DLL + spec exporter |
| `ai_pipeline/gaze_intent/validate_blink_dataset.py` | `26,097` | `5a9b3e6c02f92d2598c7a02f74a9e133b79e4ada8cf0704f82a18dbc54fbf7fd` | Offline QA CLI | Automated post-recording CSV/meta integrity, FPS, polarity & timestamp validator |
| `ai_pipeline/gaze_intent/wink_data_collector.py` | `96,305` | `078e0f62f553b82fc14b22970032227313affca671c2fea99959a16887cf9c8f` | Offline data-collection CLI | Voice-guided `blink_collector_v2` recorder (3-stage calibration, `perf_counter`, `--no-mirror`) |

### PE Binary Dependency Audit (`dumpbin /dependents /exports`)
Verified directly using MSVC 18 `dumpbin.exe` (`14.52.37032.0`) across **all 4 compiled DLLs** (`gaze_yaw.dll`, `gaze_pitch.dll`, `gesture_model.dll`, `blink_adaptive_et.dll`):
- **External DLL Dependencies:** **`KERNEL32.dll` ONLY** across all four DLLs! They are statically linked against the CRT (`/MT`) and require **zero** external `VCRUNTIME140.dll`, `MSVCP140.dll`, or `ucrtbase.dll` redistributables.
- **Exported C Symbols (identical 6-symbol TL2cgen ABI on all 4 DLLs):**
  1. `get_num_feature` (`int32_t / size_t ()`)
  2. `get_num_target` (`int32_t ()`)
  3. `get_num_class` (`void (int32_t*)` — **pointer out-parameter**, NOT 0-arg!)
  4. `get_threshold_type` (`const char* ()` -> `"float64"` on all 4 DLLs)
  5. `get_leaf_output_type` (`const char* ()` -> `"float64"` on all 4 DLLs)
  6. `predict` (`void (void* entry, int pred_margin, void* result)`)

| DLL | `num_feature` | `num_target` | `num_class` | `threshold_type` | `leaf_output_type` | PE Imports |
|---|---:|---:|---:|---|---|---|
| `gaze_yaw.dll` | `5` | `1` | `[1]` (regressor) | `float64` | `float64` | `KERNEL32.dll` only |
| `gaze_pitch.dll` | `5` | `1` | `[1]` (regressor) | `float64` | `float64` | `KERNEL32.dll` only |
| `gesture_model.dll` | `6` | `1` | `[4]` (classifier) | `float64` | `float64` | `KERNEL32.dll` only |
| `blink_adaptive_et.dll` | `51` | `1` | `[4]` (classifier) | `float64` | `float64` | `KERNEL32.dll` only |

---

## 2. Deliverable Part A — Gaze Tracking Subsystem (Complete Technical Spec)

### 2.1 MediaPipe Asset & Bridge Contract (`ai_pipeline/bridge/landmark_extractors.py`)
- **Model Asset:** `assets/face_landmarker.task` (`3,758,596` B, SHA-256 `64184e229b263107…`), resolved relative to `AI_PIPELINE_ROOT` (`<AI_PIPELINE_ROOT>/../assets/face_landmarker.task`).
- **`FaceLandmarkerOptions`:**
  - `running_mode = vision.RunningMode.VIDEO`
  - `num_faces = 1`
  - `min_face_detection_confidence = 0.5`, `min_face_presence_confidence = 0.5`, `min_tracking_confidence = 0.5`
  - `output_face_blendshapes = True`
  - `output_facial_transformation_matrixes = True`
- **Primary Camera Mode:** `640×480` RGB (`uint8`, C-contiguous, already horizontally mirrored by C++ `core_engine` before bridge call; strictly increasing `ts_ms`).
- **Packed Face Payload (`pack_face` -> `core::GazeNative::process`):**
  - `487 × 3` `float32` (primary): rows `0..477` = 478 normalized `(x, y, z)` face landmarks (`468` mesh + `10` iris), rows `478..483` = 4×4 row-major facial transformation matrix (`16` floats + `2` zeros), rows `484..486` = 8 canonical eye-aligned blendshapes + validity sentinel `1.0f` at `[486, 2]`.
  - `484 × 3` `float32` (fallback): when MediaPipe returns `face_blendshapes=None`, rows `0..483` only -> silent fallback to EAR-only hybrid (`detector_mode="hybrid_ear_only"`).
  - `0 × 3` (`_EMPTY`): no face, missing pose matrix, or any non-finite / out-of-range blendshape channel (all-or-nothing integrity guard).

### 2.2 Exact Feature & Math Pipeline (`gaze_intent.py` <-> `core_engine/include/gaze_math.hpp`)
- **Landmarks Used:**
  - Left Eye corners: `33`, `133`; Left Iris: `468`; Left EAR ring: `(33, 160, 158, 133, 153, 144)`
  - Right Eye corners: `362`, `263`; Right Iris: `473`; Right EAR ring: `(362, 385, 387, 263, 373, 380)`
  - Degenerate guards: `IRIS_BASELINE_EPS = 1e-12`, `EAR_DIST_EPS = 1e-12` (degenerate eye returns `NaN` -> `failInvalid()`).
- **5-D Gaze Regressor Feature Vector** (computed in `float64`, cast to `float32` before inference to match Python `np.float32`, then widened to `float64` inside `TlModel::run` because `thr64_ == true`):
  `[student_x, student_y, head_pitch, head_yaw, head_roll]`
  - `student_x = 0.5 * (irisRatio(L, x) + irisRatio(R, x))`
  - `student_y = 0.5 * (irisRatio(L, y) + irisRatio(R, y))`
  - Head pose Euler angles (degrees) from row-major 4×4 transformation matrix `m` (`gaze_math.hpp:469–484`):
    `sy_mat = sqrt(float32(r00*r00) + float32(r10*r10))` (non-FMA `volatile float` matching NumPy float32); if `sy_mat >= 1e-6`: `pitch = atan2(r21, r22)`, `yaw = atan2(-r20, sy_mat)`, `roll = atan2(r10, r00)` (all `* 180 / pi`).
- **Exact Asymmetric Regression Semantics (`gaze_math.hpp:373–378`):**
  - `gaze_pitch.dll` predicts **direct absolute world pitch** (`abs_pitch`); `rel_pitch = abs_pitch - head_pitch`.
  - `gaze_yaw.dll` predicts **relative eye-in-socket yaw** (`rel_yaw`); `abs_yaw = rel_yaw + head_yaw`.
  - Raw angles bypass any internal gaze EMA in C++ so Engineer 4's locked 1-Euro DSP filter (`Gaze (0.8, 6.0, 1.5)`) receives clean un-lagged observations.
- **Normalized Pointer Mapping & NaN Sentinel Contract (`gaze_math.hpp:193, 754–817`):**
  - `SPAN_DEG = 60.0` (`±30°` covers `[0, 1]`):
    - `norm_x = clamp01(0.5 + abs_yaw / 60.0)`
    - `norm_y = clamp01(0.5 - abs_pitch / 60.0)` (`+pitch` UP -> `norm_y` toward `0`)
  - **Sentinel contract:** On calibrating (`state == -1`), face-lost, or any non-finite input/output frame, `INVALID_ANGLE = NaN` for all four angles and `norm_x = norm_y = -1.0` (`detected() == false`), guaranteeing NaN never seeds or poisons Engineer 4's DSP filter or Engineer 5's OS mapper.

### 2.3 Calibration Modes & Standing Gaze Scope Limitation
- **`core_engine.exe` direct mapping:** Uses the uncalibrated `SPAN_DEG = 60.0` mapping above, fed into Engineer 4's 1-Euro filter and Engineer 5's `os_integration` screen calibration wizard.
- **`run_gaze.py` standalone demo:** Defaults to interactive 9-point Ridge regression screen calibration; `--skip-calib` now uses `angle_to_norm_coord(smooth_pitch, invert=True) * CROP_SIZE` (fixed in this PR to match `gaze_intent.py` and `GazeNative::setPointer` vertical sign).
- **Standing Joint E3/E4 Scope Limitation (PR #16):** **`Formal gaze responsiveness NOT ESTABLISHED — documented project-scope limitation`**. Primary validated camera mode remains `640×480`.

---

## 3. Deliverable Part B — Blink / Wink / Closure Intent Subsystem (All 3 Modes & Upgrade Spec)

### 3.1 Canonical Eye-Aligned Blendshape Polarity & Integrity Contract
Empirically verified on MPIIFaceGaze and across all 5 teammates (`gaze_intent.py:58–67`, `landmark_extractors.py:238–247`):
In mirrored webcam frames, MediaPipe's image-left eye (`LEFT_EYE = (33,160,158,133,153,144)`, user's physical left eye -> **state `1` Left Wink -> `LeftClick`**) maps to ARKit `*Right` blendshapes, and image-right (`RIGHT_EYE` -> **state `2` Right Wink -> `RightClick`**) maps to ARKit `*Left`:

| Slot | Internal Name | ARKit Blendshape Name | Eye / Action |
|---:|---|---|---|
| `0` | `bs_blink_l` | `eyeBlinkRight` | Left Eye (State `1` -> `LeftClick`) |
| `1` | `bs_blink_r` | `eyeBlinkLeft` | Right Eye (State `2` -> `RightClick`) |
| `2` | `bs_lookdown_l` | `eyeLookDownRight` | Left Eye downward-gaze guard |
| `3` | `bs_lookdown_r` | `eyeLookDownLeft` | Right Eye downward-gaze guard |
| `4` | `bs_squint_l` | `eyeSquintRight` | Left Eye squint/smile guard |
| `5` | `bs_squint_r` | `eyeSquintLeft` | Right Eye squint/smile guard |
| `6` | `bs_wide_l` | `eyeWideRight` | Left Eye open/wide signal |
| `7` | `bs_wide_r` | `eyeWideLeft` | Right Eye open/wide signal |

- **Integrity rules (`gaze_math.hpp:274–289`, `landmark_extractors.py:256–297`):**
  - Range guard `[-1e-4, 1.0 + 1e-4]` clamped to `[0.0, 1.0]`, plus row `486` col `2` sentinel `1.0f ± 1e-4`.
  - Any missing/NaN/out-of-range channel when blendshapes are present triggers **all-or-nothing rejection** (`failInvalid()`, `state = 0`, `x = y = -1`). Absent blendshapes (`484` rows) trigger silent fallback to `hybrid_ear_only`.

### 3.2 Shared State Codes & C++ `StateDebouncer` Contract (`gesture_interpreter.hpp:47–63`)
All 3 blink modes output identical per-frame eye states into Engineer 5's `osi::GestureInterpreter` / `osi::StateDebouncer`:
- `-1` = Calibrating / Initializing (treated as Neutral by OS layer)
- `0` = Neutral (no action)
- `1` = Left Wink -> **`LeftClick`** (debouncer onset **`0.25 s`**)
- `2` = Right Wink -> **`RightClick`** (debouncer onset **`0.25 s`**)
- `3` = Sustained Both-Eye Closure -> **`TogglePause`** (debouncer onset **`1.00 s`**; natural blinks `0.1–0.4 s` rejected)
- Shared timing constants: `release_seconds = 0.0`, `glitch_tolerance_seconds = 0.05`, `max_gap_seconds = 0.25`, `closure_toggles_pause = true`.

### 3.3 Mode 1 — Default Production (`--blink-mode hybrid`, `HybridBlinkDetector v2`, Already in C++)
- **Implementation:** `core_engine/include/gaze_math.hpp` (`GazeNative::updateHybridCalibration` & `stepHybridBlink`) <-> `ai_pipeline/gaze_intent/gaze_intent.py` (`HybridBlinkDetector`) <-> `ai_pipeline/gaze_intent/hybrid_blink_spec.json`.
- **Pipeline:**
  1. 30-frame poison-resistant baseline calibration (trimmed quantiles: EAR `[0.20, 0.90]` @ `q=0.75`, blendshapes `[0.10, 0.80]` @ `q=0.25` capped at `0.25`, median `sy`; rejects asymmetric, high-pitch `>=20°`, or blinking frames).
  2. Dual-regime scoring: `55%` blendshape + `45%` downward-gaze-compensated EAR (`hybrid_bs_ear` on 487-row frames) or EAR-only fallback (`hybrid_ear_only` on 484-row frames).
  3. Wall-clock asymmetric EMA (`tau_attack = 15 ms`, `tau_release = 30 ms`, gap reset `> 250 ms` preferring monotonic `capture_s`, falling back to `ts_ms / 1000.0`).
  4. Schmitt-trigger hysteresis (`close = 0.48`, `open = 0.30`) + contralateral asymmetry guard (`wink_asym_enter = 0.18`, `exit = 0.10`, `other_max = 0.65`, `sym_band = 0.14`) + slow open-eye adaptation (`alpha = 0.005`).

### 3.4 Mode 2 — New Gated Adaptive ML (`--blink-mode adaptive_ml`, Python-Gated in This PR)
- **Model & Spec:** `ai_pipeline/gaze_intent/models/blink_adaptive_et.dll` (`44,171,776` B, SHA-256 `a34be97918c4c404…`) + `blink_adaptive_et_spec.json` (`6,398` B, SHA-256 `513d406fb2a8d151…`).
- **Trained Configuration:** `ExtraTreesClassifier(n_estimators=100, max_depth=14, min_samples_leaf=5, class_weight="balanced_subsample", random_state=42)` trained on all 16 qualified sessions (`213,704` rows with L/R horizontal symmetry augmentation).
- **Zero-Copy Latency & Exact Parity (2,000-Frame Benchmark):**
  - `max|sklearn - gtil| = max|sklearn - tl2cgen| = max|sklearn - ctypes| = 8.493e-14`; `max|tl2cgen - ctypes| = 0.000e+00`.
  - Single-frame inference latency: `sklearn (n_jobs=-1)` `33.78 ms` -> `sklearn (n_jobs=1)` `12.37 ms` -> `tl2cgen.Predictor (DMatrix)` `0.140 ms` -> **`NativeTreeliteClassifier` (`ctypes` C DLL) `0.0930 ms/frame`** (`133×` faster than `sklearn n_jobs=1`, `358×` under a 30 FPS budget).
- **Strictly Causal 51-Feature Schema (`blink_adaptive_features.py`, `ADAPTIVE_51_FEAT_NAMES`):**
  - Open-eye-gated startup median (`startup_s = 2.5 s`, `min_open = 5`) + fast initial open-eye catch-up (`tau = 0.5 s` until 15 open frames) + slow open-eye EMA (`tau = 12.0 s`, gap reset `> 0.25 s`) handling posture relaxation and post-calibration gaze return with **zero future leakage** (`max|stream - batch| = 0.0`).
  - Ordered 51 features (`float32`):
    - `[0..7]` EAR & relative-EAR ratios: `norm_ear_l, norm_ear_r, rel_ear_l, rel_ear_r, rel_ear_diff_rl, rel_ear_min, rel_ear_max, norm_ear_diff_rl`
    - `[8..14]` Raw & adaptive blink deltas: `bs_blink_l, bs_blink_r, dbl_l, dbl_r, dbl_diff_lr, dbl_min, dbl_max`
    - `[15..24]` Lookdown/squint/wide disambiguation: `dld_l, dld_r, dsq_l, dsq_r, dwd_l, dwd_r, dbl_minus_dld_mean, dbl_minus_dsq_mean, dbl_max_over_dsq_max, dbl_min_over_dld_mean`
    - `[25..27]` Gaze & head pose deltas: `dsy, dhead_pitch_deg, head_yaw_deg`
    - `[28..39]` 120 ms trailing onset/velocity windows: `rel_ear_{l,r}_{m12,min12,vel12}`, `dbl_{l,r}_{m12,max12,vel12}`
    - `[40..50]` 280 ms trailing hold-floor windows: `rel_ear_{l,r}_{m28,min28}`, `dbl_{l,r}_{m28,min28}`, `dbl_m28_diff_lr, rel_ear_m28_diff_rl, dbl_min28_bilateral`
- **Locked Nested-CV Consensus Hysteresis (`MulticlassProbHysteresis`):**
  - `wink_enter = 0.60`, `cl_enter = 0.58`, `exit_thresh = 0.38`, `ema_tau_s = 0.06`, `max_gap_s = 0.25`.
- **Fail-Closed Fallback:** In `gaze_intent.py` (`AdaptiveBlinkDetector`), if `blink_adaptive_et.dll` or `blink_adaptive_et_spec.json` is missing, SHA-256 mismatched, ABI mismatched, or a frame lacks blendshapes, it emits a `RuntimeWarning` and falls back seamlessly to `HybridBlinkDetector v2` (`adaptive_fallback_*`) with zero crash.

#### Verified 5-Subject, 16-Session Strict LOSO Results (`106,852` Frames, `445` Intentional Episodes)

| Metric / Operating Slice | `Hybrid v2 (Prod)` | `Adaptive 51f ET (Ours)` | Delta |
|---|---:|---:|---:|
| **Overall Frame Accuracy** (`106,852` frames) | `86.92%` | **`93.16%`** | `+6.24 pp` |
| **Balanced Accuracy** | `74.00%` | **`84.98%`** | `+10.98 pp` |
| **Frame Macro-F1** | `0.6985` | **`0.8301`** | `+0.1316` |
| **Left Wink Success (+Prep)** (`n=157`) | `75.8%` (`119/157`) | **`95.5%` (`150/157`)** | `+19.7 pp` |
| **Right Wink Success (+Prep)** (`n=160`) | `71.2%` (`114/160`) | **`88.1%` (`141/160`)** | `+16.9 pp` |
| **Combined Winks Success (+Prep / Strict)** (`n=317`) | `73.5%` / `61.5%` | **`91.8%` / `75.4%`** | `+18.3 pp` / `+13.9 pp` |
| **Sustained Closure Success (+Prep / Strict)** (`n=128`) | `78.1%` / `77.3%` | **`80.5%` / `79.7%`** | `+2.4 pp` / `+2.4 pp` |
| **Overall Intentional Success (+Prep / Strict)** (`n=445`) | `74.8%` / `66.1%` | **`88.5%` / `76.6%`** | `+13.7 pp` / `+10.5 pp` |
| **True False Clicks / min (count)** | `1.166/m` (`64`) | **`0.729/m` (`40`)** | `-37.5%` |
| **True False Pauses / min (count)** | `0.970/m` (`55`) | **`0.793/m` (`45`)** | `-18.2%` |
| **Chatter Flips / 100 frames** | `1.82` | **`0.43`** | `-76.4%` (`4.2×` quieter) |
| **Clear Glasses (`n=4` sess)** — Macro-F1 / Wink+Prep / Closure | `0.6243` / `57.5%` / `84.4%` | **`0.8671` / `96.2%` / `93.8%`** | `+0.2428` F1 |
| **Clean Cameras (`n=14` sess, excl. legacy blurry `omar s1/s2`)** | `0.7288` / `81.2%` / `88.4%` | **`0.8549` / `95.7%` / `91.1%`** | `+0.1261` F1 |
| **Held-Out Stress: `omar_s5_swap` (720p clean)** | `0.9266` | **`0.9709`** (`100%` W/CL, `0` FP) | `+0.0443` F1 |
| **Held-Out Stress: `omar_glare_s8s9` (extreme glare)** | `0.2289` (`0` FP) | **`0.2289`** (`0` FC, `0` FP — safe fail-neutral) | Safe neutral |

### 3.5 Mode 3 — Legacy Fallback (`--blink-mode legacy`, `gesture_model.dll`)
- Preserved **100% untouched** (`233,984` B, SHA-256 `457c3be83b1604e5…`) for explicit `--blink-mode legacy` regression checks and emergency fallback. Protected by P0 finite-input/output guards in `tl_model.hpp:89–104` and `gaze_math.hpp:408–413`.

### 3.6 Exact C++ `.exe` Integration Blueprint for Haitham (Option A vs. Option B)

#### Option A — Immediate / Zero-Risk Final `.exe` (Recommended Now, Zero C++ Changes Required)
Uses the already-verified, already-merged R1 C++ `core_engine.exe` (`b12e9184`) without modifying any C++ line:
1. Keep C++ `core_engine.exe` running `--blink-mode hybrid` (`HybridBlinkDetector v2`) as default.
2. Bundle these 5 required E3 runtime files alongside `core_engine.exe`:
   - `assets/face_landmarker.task`
   - `ai_pipeline/gaze_intent/models/gaze_yaw.dll`
   - `ai_pipeline/gaze_intent/models/gaze_pitch.dll`
   - `ai_pipeline/gaze_intent/models/gesture_model.dll`
   - `ai_pipeline/gaze_intent/hybrid_blink_spec.json`
3. Optionally include `ai_pipeline/gaze_intent/models/blink_adaptive_et.dll` + `blink_adaptive_et_spec.json` in `<bundle>/ai_pipeline/gaze_intent/models/` so Python tools (`run_gaze.py --blink-mode adaptive_ml`) work out-of-the-box from the same packaged tree.

#### Option B — Optional C++ Integration of `blink_adaptive_et.dll` Behind `--blink-mode adaptive_ml`
If the team decides (in a future post-graduation follow-up PR approved by E1 & E5) to wire `blink_adaptive_et.dll` directly into C++ `core_engine.exe` behind `--blink-mode adaptive_ml` (still keeping `hybrid` as default):
1. **`core_engine/include/tl_model.hpp` (ABI ALREADY 100% COMPATIBLE!):**
   - `core::TlModel` ALREADY supports `expected_features = 51`, `classifier = true`, `thr64_ = true` (`float64`), `leaf64_ = true` (`float64`), and `get_num_class(int32_t*)`!
   - Add one 10-line method `bool predictProba(const float* f, double* out_probs, int max_classes)` to `core::TlModel` (exposing `value(0..n_class_-1)` after `run(f)` with the same `!std::isfinite` guard returning `[1, 0, 0, 0]`).
   - Load `blink_adaptive_et.dll` only when `--blink-mode adaptive_ml` is requested (optional load: on failure or SHA-256 mismatch against `blink_adaptive_et_spec.json`, log a warning and fall back to `BlinkMode::Hybrid`).
2. **`core_engine/include/gaze_math.hpp`:**
   - Extend `enum class BlinkMode { Hybrid = 0, LegacyForest = 1, AdaptiveMl = 2 };`.
   - Port `Adaptive51StreamExtractor` + `MulticlassProbHysteresis` line-for-line (~180 lines of pure C++17 STL: `std::deque`, `std::nth_element` for startup median, `std::exp` for EMA) directly mirroring `ai_pipeline/gaze_intent/blink_adaptive_features.py`.
   - On `484`-row frames (missing blendshapes), fall back automatically to `stepHybridBlink(...)` (`detector_mode = "adaptive_fallback_ear_only"`).
   - Add a C++ unit test in `core_engine/tests/` verifying C++ vs Python `Adaptive51StreamExtractor` + `blink_adaptive_et.dll` parity `< 1e-12` (matching existing `gaze_hand_parity`).
3. **`core_engine/src/main.cpp` & `CMakeLists.txt`:**
   - Accept `--blink-mode adaptive_ml` in `main.cpp:980–986` (`hybrid` remains default), load optional `blink_adaptive_et.dll` from `--gaze-models` dir (`main.cpp:240`), and verify `blink_adaptive_et.dll` presence in `CMakeLists.txt:130` (warning only, non-fatal so fallback remains intact).

---

## 4. Final `.exe` Packaging, Runtime Layout, Telemetry & Safety Checklist

### 4.1 Required Runtime Directory Layout Next to `core_engine.exe`
```text
<AppRoot>/
├── core_engine.exe
├── python311.dll                              # Copied by CMakeLists.txt POST_BUILD (from PY_HOME_DIR)
├── opencv_*.dll / vcpkg runtime DLLs          # From build/vcpkg_installed/x64-windows/bin/
├── assets/
│   ├── face_landmarker.task                   # 3,758,596 B (SHA-256: 64184e22...) [E3 REQUIRED]
│   ├── hand_landmarker.task                   # [E2 REQUIRED]
│   └── hand_gesture_rf.pkl                    # [E2 fallback; native C hand_forest is compiled in]
└── ai_pipeline/
    ├── bridge/
    │   └── landmark_extractors.py             # MediaPipe bridge (resolves ../assets via AI_PIPELINE_ROOT)
    └── gaze_intent/
        ├── hybrid_blink_spec.json             # 4,595 B (SHA-256: 7e7756d6...) [E3 REQUIRED]
        └── models/
            ├── gaze_yaw.dll                   # 4,615,680 B (SHA-256: ba92f51a...) [E3 REQUIRED, KERNEL32 only]
            ├── gaze_pitch.dll                 # 7,386,624 B (SHA-256: f768cbcf...) [E3 REQUIRED, KERNEL32 only]
            ├── gesture_model.dll              #   233,984 B (SHA-256: 457c3be8...) [E3 REQUIRED, KERNEL32 only]
            ├── blink_adaptive_et.dll          # 44,171,776 B (SHA-256: a34be979...) [E3 OPTIONAL / Option B, KERNEL32 only]
            └── blink_adaptive_et_spec.json    #     6,398 B (SHA-256: 513d406f...) [E3 OPTIONAL / Option B]
```
- **Path Overrides Supported by `core_engine.exe` (`main.cpp:676–685`):**
  - `--ai-root DIR` (overrides baked `kAiPipelineDir`, sets `AI_PIPELINE_ROOT` for `landmark_extractors.py`)
  - `--site DIR` (overrides baked `kPySiteDir` for embedded Python venv `site-packages`)
  - `--gaze-models DIR` (overrides `<ai-root>/gaze_intent/models`)
  - Note: `PYTHONHOME` (`kPyHomeDir`) is baked at CMake configure time in `generated/build_paths.hpp` (`main.cpp:1273–1290`); ensure the final `.exe` release build is configured against the target bundled/shared Python 3.11 runtime.

### 4.2 CLI Flags & Opt-In Diagnostic CSV Schemas (Zero Overhead When Disabled)
- **`core_engine.exe` CLI:**
  - `--blink-mode hybrid|legacy` (default `hybrid`)
  - `--gaze-diag-log FILE.csv` -> **Exact 32-column schema** (`kGazeDiagCsvHeader`, `gaze_math.hpp:58–65`):
    `frame_id,ts_ms,capture_s,detected,state,left_iris_x,right_iris_x,sx,left_iris_y,right_iris_y,sy,head_pitch_deg,head_yaw_deg,head_roll_deg,rel_pitch_deg,rel_yaw_deg,abs_pitch_deg,abs_yaw_deg,norm_x,norm_y,lm33_x,lm33_y,lm133_x,lm133_y,lm468_x,lm468_y,lm362_x,lm362_y,lm263_x,lm263_y,lm473_x,lm473_y`
  - `--blink-diag-log FILE.csv` -> **Exact 22-column schema** (`kBlinkDiagCsvHeader`, `gaze_math.hpp:139–143`):
    `frame_id,ts_ms,capture_s,detected,state,detector_mode,raw_ear_l,raw_ear_r,base_ear_l,base_ear_r,norm_ear_l,norm_ear_r,bs_blink_l,bs_blink_r,bs_lookdown_l,bs_lookdown_r,bs_squint_l,bs_squint_r,score_l,score_r,sy,head_pitch_deg`
- **`run_gaze.py` Python Demo CLI:**
  - `--blink-mode hybrid|adaptive_ml|legacy` (default `hybrid`)
  - `--skip-calib` (uncalibrated `SPAN_DEG=60.0` mapping, vertical pitch axis fixed with `invert=True`)
  - `--diag-log FILE.csv` (same 32-column schema) and `--blink-diag-log FILE.csv` (same 22-column schema)

### 4.3 Fail-Closed Safety, Verification Commands & Standing Governance Locks
- **Safety Invariants Verified:**
  - Zero NaN/Inf propagation: non-finite landmarks, pose matrices, blendshapes, EARs, or model outputs force `state = 0 (Neutral)` and `norm_x = norm_y = -1.0`.
  - Zero `%APPDATA%\HandEyeTracker` or `%LOCALAPPDATA%\HandEyeTracker` reads or writes by any Engineer 3 module.
  - Default mode stays `hybrid` with instant one-step revert; `adaptive_ml` falls back cleanly on missing/tampered DLL.
- **Verification Commands (Run in Isolated `TEMP`/`APPDATA`):**
  ```powershell
  # 1. Python syntax + full Engineer 3 test suite (157 tests: 122 gaze_intent + 35 collector/LOSO/DLL parity)
  .\.venv\Scripts\python.exe -m compileall -q ai_pipeline\gaze_intent
  .\.venv\Scripts\python.exe -m pytest ai_pipeline\gaze_intent\tests -v
  .\.venv\Scripts\python.exe ai_pipeline\gaze_intent\train_blink_model.py --self-test

  # 2. C++ preflight & CTest (on built core_engine.exe, using a synthetic 2-frame AVI — zero webcam)
  .\build\core_engine.exe --check --blink-mode hybrid --ai-root "$PWD\ai_pipeline" --gaze-models "$PWD\ai_pipeline\gaze_intent\models" --video <synthetic.avi>
  .\build\core_engine.exe --check --blink-mode legacy --ai-root "$PWD\ai_pipeline" --gaze-models "$PWD\ai_pipeline\gaze_intent\models" --video <synthetic.avi>
  ctest --test-dir build --output-on-failure -R "gaze_hand_parity|timing_witness"
  ```
- **Standing Project Governance Locks (Preserved Unchanged by This PR):**
  - `Final Engineer 5 Item 3` = **`PENDING`**
  - `FAST V2 Revision 03` = **`UNPUBLISHED`**
  - `--process-all` = **`UNSIGNED`**
  - `scored_responsiveness_authorized` = **`false`**
  - `No Trial 10`
  - Locked Engineer 4 1-Euro DSP parameters: Hand `(1.2, 4.0, 1.0)`, Gaze `(0.8, 6.0, 1.5)`
  - Formal gaze responsiveness: **`NOT ESTABLISHED — documented project-scope limitation`**
  - `E4_FB01_R3B` closed pre-SWAP (`exit 64`, `B1_STOP_CHECK_FAILED`, both `2026-12-16` R6 grants consumed, `F-1` clean recovery verified by Ahmed & Haitham, `F-2`/`F-3` open for any future attempt, Milestones 18–21 formally deferred out of current graduation scope); the frozen R1 baseline (`b12e9184`, tree `965dc0ee…`, `H_SUP_ZIP = 4ec93409…`, `H_GATE_A = b1c76fd5…`) remains completely untouched and isolated.

### 4.4 One-Command Refresh When New Recordings Arrive (e.g., Haitham `s3`/`s4`)
If Haitham records clean normal-lighting `s3`/`s4` sessions later, place the QA-passing CSVs in `ai_pipeline/gaze_intent/datasets/` (gitignored) and run:
```powershell
.\.venv\Scripts\python.exe ai_pipeline\gaze_intent\validate_blink_dataset.py --dir ai_pipeline\gaze_intent\datasets
.\.venv\Scripts\python.exe ai_pipeline\gaze_intent\train_blink_model.py --dir ai_pipeline\gaze_intent\datasets --report-dir C:\HandEyeEvaluation\blink-loso-report --export-dll ai_pipeline\gaze_intent\models\blink_adaptive_et.dll --export-spec ai_pipeline\gaze_intent\models\blink_adaptive_et_spec.json
.\.venv\Scripts\python.exe -m jupyter nbconvert --to notebook --execute --inplace ai_pipeline\gaze_intent\blink_loso_report.ipynb
```
