# Engineer 3 (Gaze Tracking & Blink/Wink Intent) — Final `.exe` Packaging & Verification Handoff for Engineer 5 (Haitham)

- **From:** Ahmed Khalid (`@ahmedkamel382`) — Project Owner, Engineer 3 (Gaze Tracking & Blink/Wink Intent), Temporary Acting Core Engine Implementer
- **To:** Haitham (`@Heithamreal`) — Engineer 5 (OS Integration, Tray/Tester & Final `.exe` Packaging / Safety)
- **CC:** Karim Hossam (`@Karim-killer14`, Engineer 1 — Core Engine), Omar (`@AmoryCR`, Engineer 2 — Hand Kinematics), Bassel Adel (`@Basselad`, Engineer 4 — DSP & Evaluation)
- **Date:** `2026-12-22` *(docs-only Option B C++ integration specification, Engineer 5 stack coupling map, and full-repo roadblock sweep atop merged PR #20 `11467fbf`, PR #21 `3d83adec`, and PR #22 `ba706a34`)*
- **Source Branch:** `docs/e3-handoff-option-b-integration-guide` (docs-only update atop `origin/first-full-working-demo` `ba706a3458b2165bfeead05a45b36bc705b3d5cd`)
- **Official Frozen R1 `core_engine` Baseline:** Merge commit `b12e9184ca2b8c0d7e28d171e697dee3ff6c8c7b` (tree `965dc0ee8faec107bf5ae46654e3a5264eaa9f16`) — **ZERO C++, DSP, OS-Integration, `evaluation/engineer4/`, `.github/`, `CMakeLists.txt`, `vcpkg.json`, `.py`, `.dll`, or `.json` files were modified by this docs-only handoff upgrade.**

---

## 1. Executive Summary, Decision Rule & Exact Artifact Manifest

This document provides the complete, source-verified technical handoff for **all Engineer 3 deliverables** — covering both **Part A (Gaze Tracking)** and **Part B (Blink / Wink / Sustained-Closure Intent across all 3 modes)** — plus an **independent, measured head-to-head evaluation of Option A (`HybridBlinkDetector v2`) vs. Option B (`Adaptive 51f ET C DLL / blink_adaptive_et.dll`)** so Engineer 5 can test both approaches and make the final Windows `core_engine.exe` packaging decision with full data.

### Project Owner Preference & Decision Rule for Haitham (Read First)
- **Ahmed's Explicit Preference:** Ahmed prefers shipping the **best available model — the 5-subject 16-session LOSO `blink_adaptive_et.dll` (Option B)** — **provided** it delivers clearly stronger accuracy without losing real-time latency or fail-closed safety.
- **Engineer 5 Final Packaging Authority:** Haitham is empowered to run both the offline checks and live webcam A/B tests below (Section 3.7) and **choose whichever approach (`Option B` vs. `Option A`) is best overall for the final `.exe`**, weighing accuracy/glasses UX against C++ integration time, packaging footprint, and release schedule.
- **Non-Negotiable Safety Invariant (Both Options):** Preserve **`--blink-mode hybrid` (`HybridBlinkDetector v2`)** intact as an instant one-flag revert and automatic runtime fallback whenever `blink_adaptive_et.dll` is missing, SHA-256-mismatched, or a `484`-row EAR-only frame arrives.

### Key Status Distinction
1. **Already wired natively into C++ `core_engine.exe` today (`b12e9184` / `first-full-working-demo`):**
   - **Gaze Tracking:** `gaze_yaw.dll`, `gaze_pitch.dll`, `assets/face_landmarker.task` via `core_engine/include/gaze_math.hpp` (`core::GazeNative`) and `core_engine/include/tl_model.hpp` (`core::TlRegressor`).
   - **Blink / Wink Default (`--blink-mode hybrid`):** `HybridBlinkDetector v2` (dual-regime 487-row blendshapes+EAR / 484-row EAR-only) ported 1:1 into `core_engine/include/gaze_math.hpp`, backed by `ai_pipeline/gaze_intent/hybrid_blink_spec.json`.
   - **Blink / Wink Legacy Fallback (`--blink-mode legacy`):** `gesture_model.dll` loaded via `core::TlForest`.
2. **Delivered in merged PR #20 (`11467fbf`, Python-side gated behind `--blink-mode adaptive_ml`, production default unchanged):**
   - **Adaptive ML Blink/Wink Classifier:** `ai_pipeline/gaze_intent/models/blink_adaptive_et.dll` (`44,171,776` B uncompressed / **`5.22 MB` (`4.98 MiB`) zipped**, `KERNEL32.dll` only, `0.0987 ms` p50 C DLL call, `0.259 ms` mean full Python end-to-end incl. 51f extractor + hysteresis + debouncer, `max_abs_err = 8.49e-14` vs `sklearn`) + `blink_adaptive_et_spec.json` + shared causal feature/hysteresis module `blink_adaptive_features.py`.
   - Validated on **5-subject, 16-session strict LOSO** (`106,852` frames, `445` intentional episodes): **Overall Frame Accuracy `93.16%`** (vs `86.92%` Prod), **Macro-F1 `0.8301`** (vs `0.6985` Prod, `+0.1316`), **Overall Intentional Action Success Rate `88.5%` (`394/445`)** (vs `74.8%` Prod), **Clear-Glasses Macro-F1 `0.8671`** (vs `0.6243` Prod, Karim `s4_glasses` `0.5934 -> 0.9582`), **`4.2×` lower chatter**, and confirmed working live on Ahmed's webcam (`run_gaze.py --blink-mode adaptive_ml`).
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
| `ai_pipeline/gaze_intent/run_gaze.py` | `17,354` | `e0c8f926fd9bfc18e746ab4e9ee8ce6eb1519c63162bdfc32b3fa9e2641c0897` | Standalone Python tester/visualizer | Interactive 9-point Ridge demo + `--skip-calib` (`invert=True`) + `--blink-mode` + monotonic `perf_counter`/`capture_s` + `'r'` recalib & live `MODE:` HUD |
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

### 3.6 Independent Head-to-Head Evaluation: Option A (`HybridBlinkDetector v2`) vs. Option B (`Adaptive 51f ET C DLL`)

To give Engineer 5 objective, reproducible measurements before final `.exe` packaging, both full per-frame blink pipelines were benchmarked head-to-head in isolated scratch on **`6,000` real recorded frames** (`3,000` bare-eye normal frames from `ahmed_s1_normal` + `3,000` clear-glasses frames from `karim_s4_glasses_normal`, quiet uncontended run after calibration and 200-frame warmup), plus **5 clean isolated child processes** for cold-start load and Windows `GetProcessMemoryInfo` RSS measurement, `ZIP_DEFLATED` (`level=6`) bundle sizing, and 4 offline fail-closed stress scenarios.

#### A. Complete Measured Head-to-Head Benchmark Table

| Dimension | Option A: `HybridBlinkDetector v2` (`--blink-mode hybrid`) | Option B: `Adaptive 51f ET C DLL` (`--blink-mode adaptive_ml`) | Delta / Interpretation |
|---|---:|---:|---|
| **Full End-to-End Per-Frame Latency — Mean** (`6,000` real frames, Python + `EyeStateDebouncer`) | `0.0176 ms` | **`0.2591 ms`** *(est. `~0.10–0.16 ms` in C++17)* | `+0.241 ms` (`0.78%` of 30 FPS budget) |
| **End-to-End Latency — p50 / p95 / p99** | `0.0140 / 0.0343 / 0.0522 ms` | **`0.1835 / 0.6069 / 0.9115 ms`** | p99 `< 1 ms` (`2.73%` of 30 FPS; `5.47%` of 60 FPS) |
| **End-to-End Latency — Max (1/6,000 outlier)** | `1.258 ms` | `28.30 ms` *(single OS/GC preemption outlier; DLL max `1.51 ms`)* | Non-recurring Python GC/scheduler spike |
| **Option B Sub-Component Breakdown (mean / p50 / p99)** | Detector `0.0162` + Debouncer `0.0014 ms` | Extractor `0.0440 / 0.0347 / 0.1434 ms` + C DLL `0.1506 / 0.0987 / 0.6551 ms` + Hyst `0.0273 / 0.0205 / 0.0924 ms` + Deb `0.0021 ms` | `0 / 6,000` stream-vs-detector parity mismatches |
| **% of 30 FPS (`33.33 ms`) / 60 FPS (`16.67 ms`) Budget (mean)** | `0.053%` / `0.106%` | **`0.777%`** / **`1.555%`** | Negligible vs. MediaPipe + `core_engine` (`~12–22 ms`, i.e. `1.2%–2.2%` of pipeline time) |
| **Cold-Start Load + SHA-256 Time** (median, `5` fresh subprocesses) | `0.020 ms` (`0` DLL load) | **`78.1 ms`** (`64.5 ms` SHA-256 + `11.2 ms` `LoadLibrary` & ABI probe) | One-time ~`0.08 s` startup cost (imperceptible vs. MediaPipe boot) |
| **Process RAM Delta — Working Set RSS (Init / After 500 Active Frames)** | `0.00 MiB` / `0.00 MiB` | `+0.27 MiB` / **`+21.91 MiB`** *(demand-paged read-only DLL image)* | Private heap delta is only **`+0.23 MiB`** |
| **Release Bundle Size — Uncompressed (E3 Runtime Files)** | `15.26 MiB` (`15,999,479` B) | `57.39 MiB` (`+42.13 MiB` incremental: `44,178,174` B) | `blink_adaptive_et.dll` + `spec.json` |
| **Release Bundle Size — Zipped (`ZIP_DEFLATED`, level 6)** | `5.45 MiB` (`5,709,894` B) | `10.43 MiB` (**`+4.98 MiB`** incremental: `5,226,306` B) | `blink_adaptive_et.dll` compresses at **`11.83%`** (`8.45×` ratio!) |
| **PE Runtime Dependencies** | `KERNEL32.dll` only | **`KERNEL32.dll` only** (`/MT` static CRT) | Zero extra MSVC redistributables |
| **Fail-Closed Check 1: Missing Blendshapes (`484`-row EAR-only)** | **PASS** (`hybrid_ear_only`, state `1`, finite) | **PASS** (`adaptive_fallback_hybrid_ear_only`, state `1`, exact match) | Seamless identical EAR-only fallback |
| **Fail-Closed Check 2: NaN / `+Inf` / `-Inf` Inputs (5 stress cases + raw DLL)** | **PASS** (`5/5` Neutral `0`, finite) | **PASS** (`5/5` Neutral `0`, finite; DLL returns `[1, 0, 0, 0]`) | Zero NaN propagation or false closure |
| **Fail-Closed Check 3: `>250 ms` Gap (`500 ms` stall mid-wink, real frame #1067)** | **PASS** (pre `(2,2)` -> post `(0,0,None)`) | **PASS** (pre `(2,2)` -> post `(0,0,None)`) | Zero sticky clicks after camera stall |
| **Fail-Closed Check 4: Missing / SHA-256-Corrupted DLL** | N/A (rule-based in code) | **PASS** (`RuntimeWarning`, `ml_active=False`, falls back to `adaptive_fallback_hybrid_bs_ear`) | Zero crash on missing/tampered file |
| **5-Subject 16-Session LOSO: Overall Frame Accuracy / Balanced Acc** | `86.92%` / `74.00%` | **`93.16%`** / **`84.98%`** | **`+6.24 pp`** / **`+10.98 pp`** |
| **5-Subject 16-Session LOSO: Frame Macro-F1** | `0.6985` | **`0.8301`** | **`+0.1316`** |
| **Combined Wink Success (+Prep / Strict) (`n=317`)** | `73.5%` / `61.5%` | **`91.8%`** / **`75.4%`** | **`+18.3 pp`** / **`+13.9 pp`** |
| **Sustained Closure Success (+Prep / Strict) (`n=128`)** | `78.1%` / `77.3%` | **`80.5%`** / **`79.7%`** | **`+2.4 pp`** |
| **Overall Intentional Action Success (+Prep / Strict) (`n=445`)** | `74.8%` / `66.1%` | **`88.5%`** / **`76.6%`** | **`+13.7 pp`** / **`+10.5 pp`** |
| **Clear Glasses (`n=4` sess): Macro-F1 / Wink+Prep / Closure / Frame Acc** | `0.6243` / `57.5%` / `84.4%` / `87.0%` | **`0.8671` / `96.2%` / `93.8%` / `94.8%`** | **`+0.2428` F1**, **`+38.7 pp` glasses wink success** |
| **Clean Cameras (`n=14` sess, excl. legacy blurry `omar s1/s2`)** | `0.7288` / `81.2%` / `88.4%` / `87.4%` | **`0.8549` / `95.7%` / `91.1%` / `93.9%`** | **`+0.1261` F1**, **`+14.5 pp` wink success** |
| **True False Clicks/min (`cnt`) / True False Pauses/min (`cnt`)** | `1.166/m` (`64`) / `0.970/m` (`55`) | **`0.729/m` (`40`)** / **`0.793/m` (`45`)** | **`-37.5%`** FC / **`-18.2%`** FP (`39/45` FP from old keyboard-DG cues) |
| **Hard-Negative False Actions (`DG + SQ + HT + NB`)** | `83` (`32` clicks + `51` pauses) | **`50`** (`6` clicks + `44` pauses; `0` DG clicks, `0` NB) | **`-39.8%`** total (`-81.3%` hard-neg clicks) |
| **Per-Frame State Chatter (`/100f`)** | `1.82` *(bench: `3.43` ahmed / `1.07` karim glasses)* | **`0.43`** *(bench: `0.73` ahmed / `0.47` karim glasses)* | **`4.2×` quieter** (smoother `StateDebouncer` UX) |

*(Verification baseline: `pytest ai_pipeline/gaze_intent/tests -q` = **`158/158 PASS`** (`122` `gaze_intent` + `36` collector/LOSO/DLL/`run_gaze` parity tests), `train_blink_model.py --self-test` = **`[SELF-TEST PASS]`**, genuine `%APPDATA%`/`%LOCALAPPDATA%\HandEyeTracker` parity = **`16/16 EXACT_MATCH=True`**.)*

#### B. Pros & Cons Comparison (Option A vs. Option B vs. Legacy Mode 3)

| Approach | Pros | Cons |
|---|---|---|
| **Option A: `HybridBlinkDetector v2` (`--blink-mode hybrid`, current C++ default)** | - **Zero C++ changes required** — already wired, parity-tested, and frozen in R1 `core_engine.exe` (`b12e9184`).<br>- Fastest compute (`0.018 ms/frame`), `0 ms` startup load, `0 MiB` extra RAM, smallest bundle (`5.45 MiB` zipped / `15.26 MiB` raw E3 assets).<br>- Strong on bare-eye clean cameras (`0.885` F1 Ahmed, `0.941` F1 Karim `s3_normal`).<br>- Transparent rule-based physics (easy to explain in defense & instant fallback). | - **Weak under clear glasses** (`57.5%` wink success, `0.6243` Macro-F1; missed `100%` of Karim `s4_glasses` Right Winks).<br>- Sensitive to resting eye asymmetry & posture relaxation (Bassel, Haitham).<br>- **`4.2×` higher state chatter** (`1.82/100f`), **`37.5%` more true false clicks** (`64` vs `40`), and **`83` hard-negative false actions** (`32` clicks + `51` pauses). |
| **Option B: `Adaptive 51f ET C DLL` (`--blink-mode adaptive_ml`, `blink_adaptive_et.dll`)** | - **Dramatically stronger accuracy across all 5 subjects & conditions:** `93.16%` frame accuracy, `0.8301` Macro-F1, `88.5%` intentional trigger success (`95.7%` clean-cam winks).<br>- **Fixes clear-glasses usability:** `0.8671` Macro-F1 (`+0.243`), `96.2%` wink success (`+38.7 pp`), Karim `s4_glasses` `0.593 -> 0.958` with `0` FC/FP.<br>- **Sub-ms real-time latency:** `0.259 ms` mean Python (`< 0.8%` of 30 FPS; `~0.10–0.16 ms` in C++), **`4.2×` less chatter**, `KERNEL32.dll` only, only **`+4.98 MiB` zipped**.<br>- Causal open-eye baseline handles posture drift & resting asymmetry; 4/4 fail-closed fallback checks pass. | - **Requires ~0.5–1 day C++ PR** (`~200` LOC across `tl_model.hpp`, `gaze_math.hpp`, `main.cpp`, plus C++↔Python `< 1e-12` parity CTest) to run inside native `core_engine.exe` (currently wired in Python only).<br>- Adds `+42.13 MiB` uncompressed disk footprint (`+4.98 MiB` zipped), `+21.9 MiB` active working-set RSS, and `~78 ms` one-time startup load.<br>- Still faces physical occlusion limits on extreme lens glare (`omar s8/s9`, safe fail-neutral) and old blurry low-SNR webcams (`omar s1/s2`). |
| **Mode 3: Legacy Forest (`--blink-mode legacy`, `gesture_model.dll`)** | - Tiny (`234 KB`), already compiled & wired in C++, protected by P0 NaN/Inf fail-closed guards. | - EAR-only 6-feature v1 model (`60.9%` closure recall, `2.57/100f` chatter); keep **strictly as emergency regression fallback**, never default. |

#### C. Full-Project & Final `.exe` Impact Assessment + Independent Engineering Recommendation

1. **Runtime & UX Impact Inside `core_engine.exe`:**
   - Inside `core_engine.exe`, per-frame wall time is dominated by the Python/MediaPipe Face+Hand Landmarker bridge (`~12–22 ms/frame`). Option B's blink inference (`0.259 ms` mean in Python; `~0.10–0.16 ms` in C++17) adds **`~1%–2%` of pipeline compute** and **`< 0.8%` of a 30 FPS frame budget** (`< 1.6%` at 60 FPS).
   - Both options feed Engineer 5's identical `osi::StateDebouncer` (`core_engine/os_integration/src/gesture_interpreter.cpp:15–23`: `0.25 s` wink onset, `1.00 s` closure onset, `0.05 s` glitch tolerance, `0.25 s` max gap). The `0.24 ms` latency delta is **`1,000×` smaller** than the `250 ms` wink debounce window — imperceptible to the user — whereas cutting state chatter **`4.2×`** and raising glasses wink recall by **`+38.7 pp`** directly prevents missed clicks and spurious double-triggers during live hands-free desktop control.
2. **Engineering Scope, Packaging & Governance Impact:**
   - **C++ integration scope for Option B is small and self-contained (~`200` LOC, ~`0.5–1` day):** `core::TlModel` (`core_engine/include/tl_model.hpp`) already supports `51` features, `float64` thresholds/leaves, and `get_num_class(int32_t*)` — it needs only a ~10-line `predictProba(...)` method, a ~180-line C++17 STL port of `Adaptive51StreamExtractor` + `MulticlassProbHysteresis` in `core_engine/include/gaze_math.hpp`, CLI flag wiring in `main.cpp:980–986`, and a C++↔Python parity CTest (`< 1e-12`).
   - **Governance & safety locks remain 100% preserved:** The frozen R1 commit (`b12e9184`) stays intact on its historical commit/tag; Engineer 4's locked 1-Euro DSP parameters Hand `(1.2, 4.0, 1.0)` / Gaze `(0.8, 6.0, 1.5)` and Milestone 22 closure (`E4_FB01_R3B` closed pre-SWAP exit 64, `F-1` verified, Milestones 18–21 deferred) are untouched; `Final Engineer 5 Item 3` remains under Engineer 5's gate.
   - **Release bundle impact is very manageable:** `+4.98 MiB` in the zipped release distribution (`+42.13 MiB` extracted), `~78 ms` startup, `+21.9 MiB` shared DLL RSS, and `KERNEL32.dll`-only dependencies.
3. **Independent Engineering Verdict:**
   - **Recommended Best Overall Approach for the Final `.exe`: Option B (`blink_adaptive_et.dll` wired behind `--blink-mode adaptive_ml`, promoted to default ONLY after Haitham passes the C++ parity CTest + his own live webcam check, while keeping `--blink-mode hybrid` as instant fallback/revert)** — **IF** Haitham has **~0.5–1 day** before packaging freeze to land the clean ~200-LOC C++ PR. Latency, safety, and zipped bundle size (`+4.98 MiB`) all pass with wide margin, while real-world accuracy (`+13.7 pp` trigger success, `+38.7 pp` clear-glasses wink recall, `4.2×` lower chatter) makes the final `.exe` meaningfully more reliable for real users and defense examiners (especially anyone wearing glasses).
   - **Recommended Zero-Risk Fallback: Option A (`HybridBlinkDetector v2` in existing `core_engine.exe` as default, optionally bundling `blink_adaptive_et.dll` + `spec.json` for Python tools)** — **IF** the `.exe` packaging freeze is immediate, Haitham wants zero C++ surface change ahead of `Final Engineer 5 Item 3`, or Haitham's own live webcam A/B test shows any regression on his hardware/lighting.

#### D. Exact C++ Integration Blueprints (Option A vs. Option B)

##### Option A — Immediate / Zero-Risk Final `.exe` (Zero C++ Changes Required)
Uses the already-verified, already-merged R1 C++ `core_engine.exe` (`b12e9184`) without modifying any C++ line:
1. Keep C++ `core_engine.exe` running `--blink-mode hybrid` (`HybridBlinkDetector v2`) as default.
2. Bundle these 5 required E3 runtime files alongside `core_engine.exe`:
   - `assets/face_landmarker.task`
   - `ai_pipeline/gaze_intent/models/gaze_yaw.dll`
   - `ai_pipeline/gaze_intent/models/gaze_pitch.dll`
   - `ai_pipeline/gaze_intent/models/gesture_model.dll`
   - `ai_pipeline/gaze_intent/hybrid_blink_spec.json`
3. Optionally include `ai_pipeline/gaze_intent/models/blink_adaptive_et.dll` + `blink_adaptive_et_spec.json` in `<bundle>/ai_pipeline/gaze_intent/models/` (`+4.98 MiB` zipped) so Python tools (`run_gaze.py --blink-mode adaptive_ml`) work out-of-the-box from the same packaged tree.

##### Option B — Zero-Guesswork C++ & E5 Integration Blueprint (`--blink-mode adaptive_ml`)

###### D.1 Exact C++ Touchpoint Checklist (Every File & Line Range)

1. **`core_engine/include/forest.hpp` (`L14–50`) & `core_engine/include/tl_model.hpp` (`L32–155`):**
   - In `forest.hpp`: add `constexpr int kAdaptiveBlinkFeatures = 51;`, `constexpr int kBlinkClasses = 4;`, and a minimal pure-virtual probability classifier interface:
     ```cpp
     class IProbClassifier {
     public:
         virtual ~IProbClassifier() = default;
         // Writes 4 finite class probabilities [P(neutral), P(left_wink), P(right_wink), P(closure)].
         // On any non-finite input or leaf output, writes [1, 0, 0, 0] and returns false.
         virtual bool predictProba(const float* features, double* out_probs, int max_classes) = 0;
         virtual const char* name() const = 0;
     };
     ```
     (plus a `LambdaProbClassifier` helper matching `LambdaForest`/`LambdaRegressor` for `core_unit_tests`).
   - In `tl_model.hpp`: `core::TlModel` **ALREADY supports** `expected_features = 51`, `classifier = true`, `thr64_ = true` (`float64`), `leaf64_ = true` (`float64`), and `get_num_class(int32_t*)` (`tl_model.hpp:56–72`)!
   - Add one ~15-line method to `core::TlModel`:
     ```cpp
     bool predictProba(const float* f, double* out_probs, int max_classes) {
         if (!out_probs || max_classes < 1) return false;
         for (int k = 0; k < max_classes; ++k) out_probs[k] = (k == 0 ? 1.0 : 0.0);
         if (!f || n_feat_ <= 0 || n_class_ <= 0 || n_class_ > max_classes) return false;
         for (int i = 0; i < n_feat_; ++i) if (!std::isfinite(f[i])) return false;
         run(f);
         for (int k = 0; k < n_class_; ++k) {
             const double vk = value(k);
             if (!std::isfinite(vk)) {
                 for (int j = 0; j < max_classes; ++j) out_probs[j] = (j == 0 ? 1.0 : 0.0);
                 return false;
             }
             out_probs[k] = vk;
         }
         return true;
     }
     ```
   - Add `class TlAdaptiveBlink : public IProbClassifier` wrapping `TlModel(path, kAdaptiveBlinkFeatures, true)` (and verifying `n_class == kBlinkClasses`).

2. **C++ SHA-256 & Spec Verification Strategy (Crucial `vcpkg.json` Note):**
   - `vcpkg.json` (`L1–9`) lists **ONLY `"opencv4"`** — there is **zero C++ JSON parser** (`nlohmann/json`) and **zero OpenSSL** in the C++ build. Do **not** add new `vcpkg.json` dependencies (which would invalidate the CI vcpkg binary cache key at `.github/workflows/ci.yml:282`).
   - **Recommended zero-dependency option (Win32 CNG):** Verify `blink_adaptive_et.dll` SHA-256 on Windows using built-in `<bcrypt.h>` (`BCryptOpenAlgorithmProvider(BCRYPT_SHA256_ALGORITHM)` -> hash file in 64 KiB chunks) against either the pinned digest `a34be97918c4c40478b4771b6089e1143574ab0f62e8dd3c7b41c53b3d7f572d` or the `"sha256"` string parsed with a ~10-line substring search from `blink_adaptive_et_spec.json`. **Linkage trap (see §3.9):** link `bcrypt.lib` across **all three targets** that include `tl_model.hpp` (`core_engine`, `core_unit_tests`, `core_parity_check`) — e.g., `#pragma comment(lib, "bcrypt.lib")` under `#if defined(_WIN32) && defined(_MSC_VER)` or `target_link_libraries(... bcrypt)` in both `CMakeLists.txt` and `core_engine/tests/CMakeLists.txt`. On missing file or SHA-256 mismatch, log `[warning]` to `stderr` and fall back to `BlinkMode::Hybrid` (never fatal).
   - **Lightweight zero-linker alternative:** Skip `bcrypt.lib` and rely on `TlModel`'s existing strict ABI gate (`num_feature == 51`, `num_target == 1`, `num_class == 4`, `float64/float64`) + optional existence check on `blink_adaptive_et.dll`, falling back to `BlinkMode::Hybrid` on any `LoadLibraryW` / ABI exception.

3. **`core_engine/include/gaze_math.hpp` (`L182–224, L313–415, L769–789`):**
   - Extend `enum class BlinkMode { Hybrid = 0, LegacyForest = 1, AdaptiveMl = 2 };` (`L182`).
   - **Backward-compatible `GazeNative` constructor (`L195–199`):** Append `IProbClassifier* adaptive = nullptr` as a **defaulted trailing parameter** so every existing caller (`test_all.cpp:273`, `parity_check.cpp:36`) compiles untouched!
   - **Startup calibration (`L314–328`):** Treat `BlinkMode::AdaptiveMl` identically to `BlinkMode::Hybrid` during `!calibrated_` (`updateHybridCalibration(...)` for `30` valid open-eye frames). On the completing frame (`calibrated_` transitions `false -> true`), call `adaptive_ext_.reset()` and `adaptive_hyst_.reset()` (matching `gaze_intent.py:1007–1009`) and return `state = -1` (NaN sentinel angles) on that completing frame.
   - **Lifecycle hooks:**
     - `recalibrate()` (`L210–223`): also call `adaptive_ext_.reset()`, `adaptive_hyst_.reset()`, `adaptive_last_time_s_ = -1.0`.
     - `resetTrackingState()` (`L769–789`, called on every `failInvalid()` / face loss): call `adaptive_ext_.resetTemporalWindows()` (clears `_last_t` and the 8 trailing deques while **preserving learned open-eye baseline `cur_*`**!) and `adaptive_hyst_.reset()`, and set `adaptive_last_time_s_ = -1.0` — matching `gaze_intent.py:985–995` and `blink_adaptive_features.py:216–223`.
   - **Active step (`L391–414`):** When `blink_mode_ == BlinkMode::AdaptiveMl`:
     - If `adaptive_ == nullptr || !has_bs`: delegate directly to `stepHybridBlink(...)` and prefix `det_mode` to `"adaptive_fallback_hybrid_bs_ear"` (when `has_bs && adaptive_ == nullptr`) or `"adaptive_fallback_hybrid_ear_only"` (when `!has_bs`), matching `gaze_intent.py:1023–1032`.
     - Otherwise (`adaptive_ != nullptr && has_bs`):
       1. Compute `norm_l = base_l_ > 0.0 ? raw_l / base_l_ : 0.0;` and `norm_r = base_r_ > 0.0 ? raw_r / base_r_ : 0.0;`. **CRITICAL:** Do **NOT** run `HybridBlinkDetector`'s slow `0.005` baseline EMA on `base_l_` / `base_r_` while `AdaptiveMl` is active (`gaze_intent.py:1034–1058` keeps `base_l_`/`base_r_` frozen and relies exclusively on `Adaptive51StreamExtractor`'s internal `cur_ner` EMA!).
       2. Compute timestamp `now_s`: if `std::isfinite(capture_s) && capture_s >= 0.0` use `capture_s`; else if `ts_ms >= 0` use `double(ts_ms) / 1000.0`; else `(adaptive_last_time_s_ >= 0.0 ? adaptive_last_time_s_ + kDefaultDtS : 0.0)`. Store `adaptive_last_time_s_ = now_s`.
       3. Run `adaptive_ext_.step(now_s, norm_l, norm_r, bs, sy, head_pitch, head_yaw, feat51)` -> `adaptive_->predictProba(feat51, probs, 4)` -> `adaptive_hyst_.step(probs, now_s, ema)`.
       4. Set `out_score_l = clampUnit(ema[1] + ema[3])`, `out_score_r = clampUnit(ema[2] + ema[3])`, `prev_state_ = state`, `det_mode = "adaptive_ml_dll"`.
   - **`BlinkDiagRow` (`--blink-diag-log`, `L114–137, L420–455`):** Zero schema change (stays exact 22 columns). Populates `detector_mode` (`"calibrating"`, `"invalid"`, `"adaptive_ml_dll"`, `"adaptive_fallback_hybrid_bs_ear"`, or `"adaptive_fallback_hybrid_ear_only"`), `base_ear_l/r`, `norm_ear_l/r`, `score_l/r = clamp01(ema[1]+ema[3]) / clamp01(ema[2]+ema[3])`, and all 6 logged blendshapes identically to `gaze_intent.py:1439–1455`.

4. **`core_engine/src/main.cpp`:**
   - `Config::blink_mode` (`L158`), `usage()` (`L680`), and CLI parser (`L980–986`): accept `"adaptive_ml"` alongside `"hybrid"` and `"legacy"` (keep `"hybrid"` as default unless/until E5 promotes after live check).
   - `GazeModels` (`L232–235`) & `makeGazeModels()` (`L237–244`): add `std::unique_ptr<core::TlAdaptiveBlink> adaptive_blink;`. Load `dir + "/blink_adaptive_et.dll"` **inside a non-fatal `try/catch`** only when `cfg.blink_mode == "adaptive_ml"` (or during `--check`). On failure or SHA-256 mismatch, print `[warning] adaptive_ml unavailable (...); falling back to hybrid` to `stderr` and leave `m.adaptive_blink` null (so `GazeNative` falls back automatically without hitting `hintFor()`'s `"three gaze models"` fatal message at `L221–223`).
   - `aiBody()` (`L458–467`): map `"adaptive_ml"` -> `core::BlinkMode::AdaptiveMl`, pass `gaze_models.adaptive_blink.get()` as the trailing argument to `core::GazeNative`, and print the effective active mode in the `[ai] ready` log (`L460–464`), explicitly noting if fallback to `hybrid` occurred.
   - `runCheck()` (`--check`, `L1086–1098`): probe `blink_adaptive_et.dll` with a 51-float open-eye neutral vector (`norm_ear=1.0`, `rel_ear=1.0`, `m12/min12/m28/min28=1.0`, deltas=`0.0`), verifying `predictProba` returns `true` and `argmax == 0`. Report `[ OK ] adaptive blink` when loaded, `[WARN]` when absent under `hybrid`/`legacy`, and `[FAIL]` (or `[WARN]` if testing graceful fallback) only when explicitly invalid under `--blink-mode adaptive_ml`.

5. **`CMakeLists.txt` (`L130–134`) & `.github/workflows/ci.yml` (`L86–89`, `L364–374`):**
   - `CMakeLists.txt:130`: add a non-fatal `message(STATUS ...)` / `message(WARNING ...)` check for `blink_adaptive_et.dll` (keep non-fatal so fallback remains intact).
   - `.github/workflows/ci.yml:86–89`: add `ai_pipeline/gaze_intent/models/blink_adaptive_et.dll` and `blink_adaptive_et_spec.json` to `$required`.
   - `.github/workflows/ci.yml:364`: extend `foreach ($mode in @("hybrid", "legacy"))` to `@("hybrid", "adaptive_ml", "legacy")` (the negative `--blink-mode invalid` check at `L370` remains untouched and still exits non-zero).

###### D.2 Complete Mathematical & Edge-Case Reference (`blink_adaptive_features.py` -> C++17 `< 1e-12` Parity)

All intermediate math runs in IEEE-754 `double` (`float64`); only the final 51-element feature vector is cast to `float` (`float32`, matching `np.array(..., dtype=np.float32)` at `blink_adaptive_features.py:358–375`) before `TlModel::run()` widens each `float` to `double` (`thr64_ == true`, matching `NativeTreeliteClassifier.predict_proba_one` at `blink_adaptive_features.py:594`).

| Component | Source Reference | Exact Formula / Edge-Case Rule (Must Match 1:1 for `< 1e-12`) |
|---|---|---|
| **Locked Constants** | `blink_adaptive_features.py:53–64` | `startup_s = 2.5`, `tau_s = 12.0`, `fast_catchup_tau_s = 0.5`, `fast_catchup_min_open = 15`, `startup_min_open = 5`, `max_gap_s = 0.250`; hysteresis: `wink_enter = 0.60`, `cl_enter = 0.58`, `exit_thresh = 0.38`, `ema_tau_s = 0.06`. *(Note: `fast_catchup_tau_s`, `fast_catchup_min_open`, and `startup_min_open` live in code constants — not echoed in `blink_adaptive_et_spec.json:79–85`!)* |
| **First-Frame Init** | `L244–250` | On `!has_started`: `has_started = true`, `t0 = t`, `cur_bs = bs[0..7]`, `cur_ner = {nl, nr}`, `cur_sy = sy`, `cur_pitch = hp`. |
| **Open-Eye Gates** | `L254–263` | `is_open_sym = (nl > 0.62 && nr > 0.62 && std::fabs(nl - nr) < 0.16 && bs[0] < 0.48 && bs[1] < 0.48 && std::fabs(bs[0] - bs[1]) < 0.18)`.<br>`is_startup_open = (is_open_sym && nl > 0.72 && nr > 0.72 && bs[0] < 0.40 && bs[1] < 0.40 && bs[2] < 0.50 && bs[3] < 0.50)`. |
| **Startup Median Phase** | `L266–293` | Active while `!locked_startup && (t - t0) <= startup_s` (inclusive `<=`). Always append to `raw_*`; if `gate_startup && is_startup_open`, also append to `open_*` and set `open_count = open_nl.size()`. If `gate_startup && open_nl.size() >= 5`, compute exact median over `open_*`; else over `raw_*`. **CRITICAL:** Match Python `statistics.median` on even `n` by averaging `(sorted[n/2 - 1] + sorted[n/2]) * 0.5` (do NOT return only `v[n/2]`!). Snapshot `b_* = cur_*` **after** updating `cur_*`. |
| **Post-Startup EMA Phase** | `L294–314` | Once `t - t0 > startup_s`: set `locked_startup = true`. **CRITICAL ORDER:** Snapshot `b_* = cur_*` **BEFORE** running the EMA update (EMA takes effect on frame `t+1`!). Then if `adaptive && has_last_t && is_open_sym`: `dt = std::max(0.0, std::min(max_gap_s, t - last_t))`; if `gate_startup && open_count < 15 && is_startup_open` increment `open_count` and use `eff_tau = 0.5`, else `eff_tau = 12.0`; `alpha = 1.0 - std::exp(-dt / std::max(eff_tau, 1e-3))`; update `cur_bs[0..7]`, `cur_ner[0..1]`, `cur_sy`, `cur_pitch` via `(1.0 - alpha) * cur + alpha * obs`. |
| **Gap Reset on Windows** | `L316–324` | After step 1, if `has_last_t`: `dt_win = t - last_t`; if `dt_win > max_gap_s || dt_win < 0.0`, clear all 8 `_CausalTimeWindow` deques. Set `last_t = t`. *(Note: on `dt > 0.25 s`, windows clear, while the baseline EMA above still ran with clamped `dt = 0.25 s` if `is_open_sym` was true!)* |
| **Derived Ratios & Epsilons** | `L327–345, L366–367` | `r_nl = nl / (b_nl > 0.45 ? b_nl : 0.45)`, `r_nr = nr / (b_nr > 0.45 ? b_nr : 0.45)`.<br>`dbl_l/r = bs[0/1] - b_bs[0/1]`, `dld_l/r = bs[2/3] - b_bs[2/3]`, `dsq_l/r = bs[4/5] - b_bs[4/5]`, `dwd_l/r = bs[6/7] - b_bs[6/7]`.<br>`dbl_max_over_dsq_max = dbl_max / (0.15 + (dsq_max > 0.0 ? dsq_max : 0.0))`.<br>`dbl_min_over_dld_mean = dbl_min / (0.15 + (dld_mean > 0.0 ? dld_mean : 0.0))`. |
| **120 ms & 280 ms Deques** | `L126–154, L348–356` | 8 independent `_CausalTimeWindow`s: `0.12 s` on `(r_nl, r_nr, dbl_l, dbl_r)` and `0.28 s` on `(r_nl, r_nr, dbl_l, dbl_r)`. On `update(t, val)`: push `(t, val)`, `s_val += val`; `while (q.size() > 1 && (t - q.front().t) > win_s)` pop front & subtract from `s_val` (strict `>`, always keeps `>= 1` sample!). Outputs: `mean = s_val / q.size()`, `min = *min_element`, `max = *max_element`, `vel = val - q.front().v` (**difference, NOT divided by `dt`**; `0.0` on 1-sample window!). |
| **Exact 51-Feature Index Order** | `L358–375` | Cast to `float32`: `[0..7]` `nl, nr, r_nl, r_nr, r_nr-r_nl, r_min, r_max, nr-nl`; `[8..14]` `bs[0], bs[1], dbl_l, dbl_r, dbl_l-dbl_r, dbl_min, dbl_max`; `[15..24]` `dld_l, dld_r, dsq_l, dsq_r, dwd_l, dwd_r, dbl_mean-dld_mean, dbl_mean-dsq_mean, dbl_max_over_dsq_max, dbl_min_over_dld_mean`; `[25..27]` `sy-b_sy, hp-b_pitch, hy`; `[28..33]` `nl_m12, nr_m12, nl_min12, nr_min12, nl_vel12, nr_vel12`; `[34..39]` `bl_m12, br_m12, bl_max12, br_max12, bl_vel12, br_vel12`; `[40..43]` `nl_m28, nr_m28, nl_min28, nr_min28`; `[44..50]` `bl_m28, br_m28, bl_min28, br_min28, bl_m28-br_m28, nr_m28-nl_m28, std::min(bl_min28, br_min28)`. |
| **`MulticlassProbHysteresis`** | `L433–478` | If any `p[0..3]` is non-finite -> `reset()` (`ema={1,0,0,0}`, `state=0`) and return `0`. If `!has_smooth || !has_last_t`: `ema = p`, `has_smooth = true`. Else `dt = t - last_t`: if `dt <= 0.0 || dt > max_gap_s` set `ema = p` and `state = 0`; else `alpha = 1.0 - std::exp(-dt / std::max(ema_tau_s, 1e-3))` and `ema[k] = (1.0 - alpha)*ema[k] + alpha*p[k]`. Set `last_t = t`. **State transitions (precedence `3 > 1 > 2`):** If `state != 0 && ema[state] < exit_thresh` -> drop to `state = 0`. Then if `state == 0`: (1) if `ema[3] >= 0.58 && ema[3] >= ema[1] && ema[3] >= ema[2]` -> `state = 3`; (2) else if `ema[1] >= 0.60 && ema[1] > ema[2]` -> `state = 1`; (3) else if `ema[2] >= 0.60 && ema[2] > ema[1]` -> `state = 2` (exact `1 == 2` tie stays `0`!). *(Notice: on a `dt > 0.25 s` gap reset, `state` drops to `0` first and then entry thresholds are STILL evaluated on the current frame's `p`!)* |

###### D.3 Parity & Unit Test Plan (Exact Files to Extend)

- **`core_engine/tests/parity/parity_check.cpp` (`L28–60`) & `core_engine/tests/parity/run_parity.py` (`L293–314`):**
  - Extend `parity_check.cpp` to optionally load `blink_adaptive_et.dll` (non-fatal if absent) and recognize one new command tag `SA` ("start a new `BlinkMode::AdaptiveMl` gaze sequence").
  - In `run_parity.py`, add 2 `SA` sequences (`487`-row blendshapes+EAR with poisoned startup, winks, closures, downward gaze, dropouts, `> 250 ms` gap, and a `484`-row EAR-only fallback frame) driving `gaze_mod.GazeIntent(blink_mode="adaptive_ml")` and asserting `0` state mismatches and angle/probability parity `< 1e-12`.
- **`core_engine/tests/unit/test_all.cpp` (`L265–372`):**
  - Add unit tests using `LambdaProbClassifier` + `GazeRig(BlinkMode::AdaptiveMl)`: (1) `adaptive == nullptr` silently falls back to `HybridBlinkDetector` (`detector_mode == "adaptive_fallback_hybrid_bs_ear"`), (2) `484`-row frame falls back to `adaptive_fallback_hybrid_ear_only`, (3) NaN/Inf feature or probability output forces `[1,0,0,0]` / Neutral `0`, (4) `recalibrate()` resets `calibrated_` + `Adaptive51StreamExtractor` + `MulticlassProbHysteresis`, (5) face loss clears trailing deques while keeping baseline, and (6) `> 250 ms` gap resets hysteresis without sticky state.

### 3.7 Exact Offline & Live A/B Test Commands for Haitham

Run these commands from the repo root (with `first-full-working-demo` checked out) to independently verify both approaches before deciding between Option A and Option B:

```powershell
# 1. Offline verification (syntax, full 158-test E3 suite incl. DLL parity & fallback, synthetic LOSO self-test)
.\.venv\Scripts\python.exe -m compileall -q ai_pipeline\gaze_intent
.\.venv\Scripts\python.exe -m pytest ai_pipeline\gaze_intent\tests -v
.\.venv\Scripts\python.exe ai_pipeline\gaze_intent\train_blink_model.py --self-test

# 2. Optional: inspect the executed 5-subject 16-session LOSO report notebook (all 11 figures & Tables 1-4)
.\.venv\Scripts\python.exe -m jupyter notebook ai_pipeline\gaze_intent\blink_loso_report.ipynb

# 3. Live webcam A/B Test — Approach A (Production HybridBlinkDetector v2)
#    Test: 10 left winks, 10 right winks, 5 sustained closures (~1.5s), downward gaze, smile/squint, natural blinks
.\.venv\Scripts\python.exe ai_pipeline\gaze_intent\run_gaze.py --skip-calib --blink-mode hybrid --blink-diag-log "$env:TEMP\haitham_ab_hybrid.csv"

# 4. Live webcam A/B Test — Approach B (Adaptive 51f ET C DLL / blink_adaptive_et.dll)
#    Repeat the exact same actions back-to-back (try with & without glasses if applicable)
.\.venv\Scripts\python.exe ai_pipeline\gaze_intent\run_gaze.py --skip-calib --blink-mode adaptive_ml --blink-diag-log "$env:TEMP\haitham_ab_adaptive.csv"
```
*(Tip: Press `q` to quit `run_gaze.py`, or `r` to recalibrate eye baseline. Look at the HUD's live blink state + `MODE:` readout — `hybrid_bs_ear` vs. `adaptive_ml_dll` — and compare missed winks, chatter, and false triggers on downward gaze / smiles.)*

### 3.8 How Engineer 3 Links Into Haitham's Engineer 5 Stack (`os_integration`, `TrayApp`, `CalibrationWizard` & `HandEyeTester`)

1. **Zero C++ `os_integration` Changes Needed to Consume Option B:**
   - `core_engine/include/os_bridge.hpp:111–117, 194–202` passes `TrackingResult.gaze` -> Engineer 4's 1-Euro DSP filter (cursor coordinates only; `out.state` bypasses DSP raw!) -> `osi::FramePayload.gaze.state` -> `TrayApp::submit_frame(f)`.
   - `os_integration` (`types.hpp:53–59`, `os_controller.cpp:94–131`, `gesture_interpreter.cpp:15–23, 103–114`) consumes ONLY the 5 canonical `EyeState` integers (`-1=Calibrating, 0=Neutral, 1=LeftWink, 2=RightWink, 3=SustainedClosure`). `StateDebouncer` (`0.25 s` wink onset, `1.00 s` closure onset, `0.05 s` glitch tolerance, `0.25 s` max gap) and gaze cursor-lock during eye gestures (`os_controller.cpp:130–131`) work identically with Option A and Option B.
2. **Exact Startup `-1` (`EyeState::Calibrating`) Contract vs. `CalibrationWizard` & `OsController`:**
   - In `AdaptiveBlinkDetector` (`gaze_intent.py:933–935, 997–1010, 1329–1376`), `is_calibrated` is gated **exclusively** on `HybridBlinkDetector`'s `30` valid open-eye frames (`~1.0 s` at 30 FPS, `~1.5 s` at 20 FPS) — identical to Option A! `Adaptive51StreamExtractor`'s `2.5 s` running startup median executes **transparently after frame 30 while emitting `state >= 0`** (it never holds `state == -1`).
   - **Compatibility verified:**
     - `OsController` (`os_controller.cpp:107–123`): holds gaze cursor only during those initial `~1.0–1.5 s` (`calibrating == true`), then immediately unlocks.
     - `CalibrationWizard` (`calibration_wizard.cpp:97–100, 360, 400–434`): `GazeRange` (`kTargetTimeoutSeconds = 8.0 s`) and `EyeTiming` *"Blink & wink timing"* (`Stage::EyeReady`, `kReadyFrames = 15`, `kReadyTimeoutSeconds = 20.0 s`, `kPrepSeconds = 2.5 s`) both clear with wide margin; in fact, the `2.5 s` `Stage::EyePrep` countdown lets `Adaptive51StreamExtractor` finish locking its `2.5 s` baseline before `Stage::EyeRecord` begins!
3. **Saved Settings Schema Safety (`%APPDATA%\HandEyeTracker\os_integration.ini`):**
   - Verified in `core_engine/os_integration/include/os_integration/settings.hpp:20, 48–62` and `src/settings.cpp`: `os_integration.ini` (`kSettingsVersion = 2`) stores mapping regions, stabilization, gesture timings, DSP filter triples, and app flags — it does **not** store blink mode. Keeping blink mode as a `core_engine.exe` CLI flag (`--blink-mode`) keeps `%APPDATA%\HandEyeTracker\os_integration.ini` 100% backward-compatible with zero schema bump and zero risk to `check_recorder_pipeline.py`'s strict settings-digest check (`check_recorder_pipeline.py:44–51`).
4. **Fastest Way for Haitham to Test Option B Inside His Own `HandEyeTester` GUI (Zero C++ Needed First!):**
   - `core_engine/os_integration/tester/tester_engine.py:402–416` (`GazeSource`) instantiates `gaze_intent.GazeIntent()` directly (currently defaulting to `blink_mode="hybrid"`) and feeds its real `EyeState` into Haitham's compiled C++ `os_integration_capi.dll` (`OsController` + `StateDebouncer` + 1-Euro `dsp_filter`)!
   - Haitham can test Option B through his **entire real Engineer 5 OS + debouncer + GUI pipeline** in seconds by temporarily changing line `407` to `gaze_intent.GazeIntent(blink_mode="adaptive_ml")` (optionally passing `capture_s=start - self._start` on line `416` for sub-ms parity with `core_engine.exe`). Note also `tester_app.py:1206–1207` (`system_checks()` currently checks only the 3 original gaze DLLs) and `tester_app.py:614–615` (parity banner compares against `core_engine` defaults).
5. **Executable Ownership (`core_engine.exe` vs. `handeye_tray.exe`):**
   - `core_engine.exe --control` (`--os win32`) embeds `osi::app::TrayApp` in-process via `core_engine/include/os_bridge.hpp:92–93`. By contrast, `handeye_tray.exe` (`core_engine/os_integration/app/tray_main.cpp:1–13, 44–58`) is a standalone/simulated tray binary with no camera or AI models. Therefore, Option B belongs **exclusively in `core_engine.exe`** — never duplicated into `handeye_tray.exe`.

### 3.9 Independently Discovered Roadblocks, Edge Cases & Mitigations (Full-Repo Sweep)

An independent cross-codebase sweep across `ai_pipeline/`, `core_engine/`, `core_engine/os_integration/`, `dsp_filter/`, `CMakeLists.txt`, `vcpkg.json`, and `.github/workflows/ci.yml` found **ZERO P0 code blockers** on `origin/first-full-working-demo`, and surfaced **9 concrete P1/P2 integration & packaging gotchas** to handle cleanly when implementing Option B or packaging the final `.exe`:

| Severity | Exact Location | Hidden Risk / Roadblock | Exact Mitigation for Haitham |
|---|---|---|---|
| **P1** | `core_engine/tests/CMakeLists.txt:5–13, 30–34` | `core_unit_tests` does **not** define `NOMINMAX`, and neither `core_unit_tests` nor `core_parity_check` links `bcrypt.lib`. Adding Win32 CNG `<bcrypt.h>` SHA-256 to `tl_model.hpp` without linking all 3 targets causes `LNK2019` or `std::min/max` macro collisions. | Guard `#ifndef NOMINMAX` before `<windows.h>`/`<bcrypt.h>`, and link `bcrypt` across all 3 targets (`core_engine`, `core_unit_tests`, `core_parity_check`) or add `#pragma comment(lib, "bcrypt.lib")` under `#if defined(_WIN32) && defined(_MSC_VER)`. |
| **P1** | `core_engine/src/main.cpp:467, 658` | `aiBody()` clears `gaze_models = GazeModels();` (`L658`, calling `FreeLibrary`) **before** local `core::GazeNative gaze` (`L467`) is destroyed at `L660`. Safe today only because `~GazeNative()` does not dereference model pointers; adding any destructor call into `adaptive_` would cause a use-after-free. | Keep `~GazeNative()` non-dereferencing (or scope `gaze` inside a block that ends before `L658` `gaze_models = GazeModels()`). |
| **P1** | `core_engine/src/main.cpp:1273–1291`, `build_paths.hpp.in:4–6` | **`kPyHomeDir` (`PYTHONHOME`) is hard-baked at CMake configure time with NO CLI override**, and `main.cpp:1275` exits with code `2` if `<kPyHomeDir>/Lib/os.py` is missing — even if `python311.dll` is next to `core_engine.exe`! (Applies to **both** Option A and Option B on any clean non-dev machine.) Similarly, `HandEyeTester.exe` (`tester_launcher.cpp:88–103`) walks upward looking for the repo `.venv`. | For a portable multi-machine `.exe` release bundle, either probe an exe-relative `<exe_dir>/python` folder (or add `--py-home DIR`) before falling back to `kPyHomeDir`, OR document that target machines must run `setup.bat` + local build. |
| **P1** | `blink_adaptive_features.py:55–57, 266–324, 451–476`, `gaze_intent.py:1034–1035` | **5 subtle C++↔Python `< 1e-12` parity traps:** (1) `base_l_`/`base_r_` stay **frozen** in `adaptive_ml` (no `0.005` Hybrid EMA); (2) post-startup `b_*` snapshots **before** EMA update; (3) even-length `statistics.median` averages the two middle elements; (4) on `dt > 0.25 s`, windows clear while baseline EMA still runs with clamped `dt = 0.25 s` and hysteresis resets then still tests entry on current `p`; (5) `fast_catchup_tau_s=0.5`, `fast_catchup_min_open=15`, `startup_min_open=5` are in `.py` constants, not in `blink_adaptive_et_spec.json`. | Follow the exact §3.6 D.2 table line-for-line and gate merge on `gaze_hand_parity` (`SA` sequence, `0` state mismatches, `< 1e-12` prob parity). |
| **P1** | `core_engine/tests/fake_ai/bridge/landmark_extractors.py:49`, `core_engine/tests/e2e/run_e2e.py:73` | `fake_ai`'s `FaceLandmarkExtractor` returns **`484`-row** arrays (no blendshapes). Running `core_e2e` with `--blink-mode adaptive_ml` only exercises the EAR-only fallback (`adaptive_fallback_hybrid_ear_only`), NOT `blink_adaptive_et.dll`! | Keep `core_e2e` as-is (it automatically proves safe `484`-row fallback), and rely on `gaze_hand_parity` (`487`-row `SA` sequence) + `ci.yml` `--check --blink-mode adaptive_ml` to cover the DLL path in CI. |
| **P2** | `core_engine/os_integration/tester/tester_engine.py:416` | `GazeSource.process()` calls `process_frame(rgb_mirrored, ts)` without `capture_s=`, falling back to integer `1 ms` `ts / 1000.0`. | Works safely as-is; optionally pass `capture_s=start - self._start` if enabling `adaptive_ml` in `HandEyeTester` for sub-ms parity with `core_engine.exe` and `run_gaze.py`. |
| **P2** | `core_engine/src/main.cpp:221–223`, `core_engine/include/tl_model.hpp:44–46` | Error/hint strings hardcode `"the three gaze models (gesture_model.dll, gaze_pitch.dll, gaze_yaw.dll)"`. Uncaught `blink_adaptive_et.dll` load errors would emit a misleading hint. | Always wrap `blink_adaptive_et.dll` loading in a dedicated non-fatal `try/catch` that logs a specific `[warning] blink_adaptive_et.dll ... -> falling back to hybrid` message. |
| **P2** | `.github/workflows/ci.yml:86–89, 364–374` | CI's required-assets list and `--check --blink-mode` loop only test `hybrid` and `legacy`. | Add `blink_adaptive_et.dll` + `blink_adaptive_et_spec.json` to `ci.yml:86–89` and `"adaptive_ml"` to `ci.yml:364` in the Option B C++ PR. |
| **P2** | Windows Release Packaging (`blink_adaptive_et.dll`, `44.17 MB` unsigned) | Windows Defender / SmartScreen can trigger a one-time `~0.5–2.0 s` scan on first `LoadLibraryW` of an unsigned `44.17 MB` DLL extracted from a downloaded `.zip` (Mark-of-the-Web). | Expected first-launch-only OS behavior; subsequent launches take our measured `~78 ms`. Note in release README (`Unblock-File` / Defender scan notice). |

#### Verified Clean Sweep Categories (Checked Directly — Zero Issues Found)
- **Thread Ownership (`main.cpp:467`, `os_bridge.hpp:93, 116`, `tray_app.cpp`, `calibration_wizard.cpp`):** `GazeNative` is owned strictly by `aiThread`; `TrayApp` and `CalibrationWizard` run on `OsBridge::ui_` and communicate one-way via `submit_frame()` + `pending_mu_` filter updates (zero cross-thread calls into `GazeNative`).
- **DSP Recorder E2E Invariant (`main.cpp:533–540`, `check_recorder_pipeline.py`):** `main.cpp:537–539` already normalizes `487 -> 484` for `r.gaze_landmarks` when `--dsp-record-dir` is active, preserving `import_vs_trace.py:103` and `evaluate_holds.py:161` untouched.
- **Timing Witness Contract v1.1 (`timing_witness.hpp:12`):** Zero lines in `aiBody()` and zero coupling to `BlinkMode`.
- **Engineer 5 C++ Libraries & Tests (`os_integration`, `osi_capi.cpp`, `os_demo.cpp`, `handeye_tray.exe`, `os_integration_tests`, `test_tester.py`):** Zero coupling to blink detector internals; `os_integration.ini` (`kSettingsVersion = 2`) requires zero schema changes.
- **Spec-vs-Code Consistency (`blink_adaptive_et_spec.json` vs. `blink_adaptive_features.py`):** 100% match across all 51 feature names/order, SHA-256, byte size, hysteresis thresholds, `startup_s`, `ema_tau_s`, `max_gap_s`, and `state_debouncer_cpp_parity` (with the 3 extra catch-up constants explicitly called out in Trap 5 above).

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
- **Path Overrides & Packaging Gotchas (`main.cpp:676–685, 1273–1291`, `CMakeLists.txt:154–160`):**
  - `--ai-root DIR` (overrides baked `kAiPipelineDir`, sets `AI_PIPELINE_ROOT` for `landmark_extractors.py`)
  - `--site DIR` (overrides baked `kPySiteDir` for embedded Python venv `site-packages`)
  - `--gaze-models DIR` (overrides `<ai-root>/gaze_intent/models`)
  - **`PYTHONHOME` (`kPyHomeDir`) Packaging Caveat:** `kPyHomeDir` is baked into `generated/build_paths.hpp` at CMake configure time with **no CLI override**, and `main.cpp:1275` exits with code `2` if `<kPyHomeDir>/Lib/os.py` is absent (even when `python311.dll` is copied next to `core_engine.exe` by `CMakeLists.txt:154–160`). For a portable multi-machine `.exe` release, check an exe-relative `<exe_dir>/python` folder (or add `--py-home DIR`) before falling back to `kPyHomeDir`.
  - **CRT & Antivirus Note:** All 4 Engineer 3 DLLs (`gaze_yaw.dll`, `gaze_pitch.dll`, `gesture_model.dll`, `blink_adaptive_et.dll`) are statically linked (`/MT`) against `KERNEL32.dll` only (zero extra MSVC redistributables). Expect a one-time `~0.5–2.0 s` Windows Defender / SmartScreen scan on first launch when an unsigned `44.17 MB` DLL is extracted from a downloaded release `.zip` (subsequent cold starts take `~78 ms`).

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
  # 1. Python syntax + full Engineer 3 test suite (158 tests: 122 gaze_intent + 36 collector/LOSO/DLL/run_gaze parity)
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
