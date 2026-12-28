# Engineer 5 (Haitham) Review — Eyes-Only 5-Point Gaze Calibration Patch

**Branch:** `exp/eyes-only-gaze-calibration` (targeting `first-full-working-demo`)  
**Scope:** Gaze 5-point calibration only (`calibration.hpp`, `calibration.cpp`, `calibration_wizard.cpp`, `test_os_integration.cpp`)  
**Note:** This review doc is in `docs/internal/` for PR review and can be kept or dropped before merge.

---

## 1. Executive Summary & Why We Investigated
During live Windows testing on `v1.0.0`, 5-point gaze calibration repeatedly failed with `"Targets were inconsistent (average error 12%–21% of the screen)"` or `"Almost no up-down movement was measured between targets"`, despite:
- Clean camera feed (`luma = 125–128`, `noise = 0.82–0.91`, `MSMF ~30 FPS`),
- Rock-solid horizontal gaze tracking (`rmsX = 2.2%–5.7%` across all 26 saved calibration CSVs), and
- The wizard intro explicitly instructing users to keep their head still (*eyes-only*).

---

## 2. Root-Cause Findings (Hardware, DLL, DSP & Math Evidence)
1. **Verified `float64` ABI Sweeps of `gaze_pitch.dll` & `gaze_yaw.dll` (`--check` parity `-14.29° / 1.19°`):**
   - `gaze_yaw.dll` spans **`36.39°`** (`x_span = 0.606`) across `sx ∈ [0.35, 0.65]`.
   - `gaze_pitch.dll` spans only **`2.69°–3.51°`** (`y_span = 0.045–0.059`) across physiological eyes-only `sy ∈ [-0.08, +0.12]`, versus **`13.24°`** (`y_span = 0.221`) from `head_pitch ∈ [-25°, +20°]`.
   - Cross-axis leakage from `sx` and `head_yaw` into `gaze_pitch.dll` is negligible (`0.33°–0.52°`, `Δy_norm = 0.0056–0.0087`).
2. **Live 640×480 Webcam Probe (`live_eyes_only_probe.csv`, head still within `±0.5°`):**
   - Pure eyes-only vertical iris travel (`Δsy = 0.021–0.036`, ~0.8–1.4 px) produces `y_norm` span `0.016–0.030` (`1.0°–1.8°`), sitting right at/below `kMinRegionSpan = 0.02`. Dividing small `0.005–0.011` corner residuals by `|by| ≈ 0.015–0.025` inflates OLS Y-axis RMS to `12%–38%`.
3. **1-Euro + `speed_deadzone` (`0.40 Hz / 8.0 / 1.5 / 0.15`) Cleared as Non-Cause:**
   - Capture-window `std(y)` is flat (`0.0004–0.0020`), and step-response simulation confirms `97.5%–99.5%` settle within the `0.9 s` settle window.
4. **Why `eyeLookDown` ARKit Blendshape Assist Was Intentionally Deferred:**
   - Live probe measured **`corr(bs_look_down_mean, bs_blink_mean) = 0.875`** (`n = 375`). Injecting `eyeLookDown` into `gaze_math.hpp` risks downward cursor pull during blinks/winks right before click execution and would alter `gaze_hand_parity` and locked thesis tables.
5. **Separate Observation (Not Mixed Into This PR):**
   - `core_engine` occasionally negotiated `DSHOW YUY2 ~16.6 FPS` vs. `MSMF ~31.4 FPS` depending on camera warmup; left untouched here to keep this PR strictly scoped to calibration.

---

## 3. What We Changed (File-by-File Diff & Design Rationale)
Only **4 C++ files** modified — **zero changes** to `dsp_filter/`, `ai_pipeline/`, `gaze_math.hpp`, `os_bridge.hpp`, `os_integration_capi`, `settings.cpp` INI schema, or hand calibration strictness:
- `core_engine/os_integration/include/os_integration/calibration.hpp`:
  - Added `allow_vertical_fallback` (default `false`), `min_reliable_vertical_span` (`0.05`), `fallback_vertical_span` (`0.036`) to `RegionFitOptions`.
  - Added `vertical_fallback_used`, `rms_x`, `rms_y`, `span_x`, `span_y` to `RegionFit`.
- `core_engine/os_integration/src/calibration.cpp`:
  - **Hand calibration (`allow_vertical_fallback == false`):** 100% unchanged strict 2D OLS.
  - **Gaze calibration (`allow_vertical_fallback == true`):**
    1. Validates X independently (`|bx| >= 0.02`, `rms_x <= 12%`); rejects if X fails.
    2. **Strict Non-Regression Guard:** If strict 2D OLS already passes (`|by| >= 0.02`, `rms_y <= 12%`, `rms_2d <= 12%`), accepts **`FULL_2D`** (`vertical_fallback_used = false`) — **0% regression** on all previously passing runs.
    3. **Chaotic Large-Span Guard:** If `|by| >= 0.05` (`min_reliable_vertical_span`) and 2D OLS fails, **REJECTS** cleanly (does not mask chaotic head-tilt failures as eyes-only).
    4. **Eyes-Only Vertical Fallback (`|by| < 0.05`):** Centers Y symmetrically on the midpoint of upper (`v < 0.5`) and lower (`v > 0.5`) rows (`0.5 * (top_mean + bot_mean)`) and uses a measured-floor vertical span `clamp(|by| * 1.4, 0.032, 0.060)` when `by >= 0.012` (else `0.036`; inverted sign preserved only if `by <= -0.025`).
    - *Why `[0.032, 0.060]` instead of our earlier `[0.12, 0.40]` prototype:* `0.12` made vertical eyes-only movement feel nearly frozen (~14 px upward past the 30 px SteadyZone), whereas `0.032–0.038` matches Ahmed's Dec 23/24 working calibrations (`0.032–0.034`) and restores `446–587 px` vertical reach while keeping real post-1-Euro `std_y` (~22–35 px) manageable with the 30 px SteadyZone.
- `core_engine/os_integration/app/calibration_wizard.cpp`:
  - Enables `allow_vertical_fallback = true` for `WizardKind::GazeRange` only, and displays clear completion text when eyes-only vertical fallback is used.
- `core_engine/os_integration/tests/test_os_integration.cpp`:
  - Added 4 unit tests (`143 → 147` OS tests) covering head-tilt `FULL_2D`, eyes-only fallback on `024259_072.csv` medians, bad-X rejection & hand strictness, already-passing small-tilt `FULL_2D` preservation, and chaotic large-span Y rejection.

*UI Slider Note (`settings_model.cpp:59`):* `is_valid_region()` accepts any span `>= 0.02` (`±0.6°`), so `0.032–0.060` persists cleanly in `os_integration.ini` and is not overwritten on Eyes-page open; however, dragging the `"Look up and down"` slider itself has a `2.0°` (`0.0667`) minimum.

---

## 4. Quantitative Before-vs-After Comparison (All 26 Saved `calibration_gaze_*.csv`)

| Category | Runs (`N`) | `v1.0.0` (`first-full-working-demo`) | Patched (`exp/eyes-only-gaze-calibration`) |
|---|---:|---|---|
| **Head-Tilt** (`\|by\| >= 0.08`, clean) | 3 | **3 / 3 PASS** (`FULL_2D`) | **3 / 3 PASS** (`FULL_2D`, identical) |
| **Small-Tilt** (`v1.0.0` already passed) | 5 | **5 / 5 PASS** (`FULL_2D`) | **5 / 5 PASS** (`FULL_2D`, 0% regression) |
| **Eyes-Only** (`\|by\| < 0.05`, failed `v1.0.0`) | 14 | **0 / 14 PASS** (`0%`) | **14 / 14 PASS** (`FALLBACK`, `330–587 px` 1080p reach) |
| **Chaotic-Y** (`\|by\| >= 0.08`, `rmsY = 18–60%`) | 4 | **0 / 4 PASS** (Rejected) | **0 / 4 PASS** (Rejected — not masked) |

**Recent Live Eyes-Only Runs (1080p Mapping):**
- `024259_072.csv` (`by = +0.0174`, `rmsX = 2.3%`): `span = 0.0320` → Top **`316 px`**, Bot **`763 px`** (`446 px` / `41.3%` reach), `med_stdY = 23.6 px` (`< 30 px` SteadyZone).
- `025934_929.csv` (`by = +0.0199`, `rmsX = 4.8%`): `span = 0.0320` → Top **`284 px`**, Bot **`795 px`** (`510 px` / `47.2%` reach), `med_stdY = 35.1 px`.
- `013024_712.csv` (`by = +0.0270`, `rmsX = 4.4%`): `span = 0.0378` → Top **`247 px`**, Bot **`832 px`** (`586 px` / `54.2%` reach), `med_stdY = 23.5 px`.

**Automated Verification:**
- Release Build (`out\build\windows-release`, `/W4 /permissive-`): **0 warnings, 0 errors**
- Release CTest: **10 / 10 PASSED** (`os_integration_tests`: `147/147`, `os_integration_capi_tests`: `11/11`, `dsp_filter_tests`: `61/61`, `dsp_trace_recorder_tests`: `13/13`, `core_dsp_adapter_tests`: `9/9`, `core_unit_tests`, `timing_witness_tests`, `gaze_hand_parity`, `adaptive_blink_parity`, `core_e2e`)
- HandEye Tester pytest: **187 / 187 PASSED**
- `ai_pipeline` pytest: **224 passed, 1 skipped**
- DSP evaluation `unittest`: **138 tests OK**
- `core_engine.exe --check --blink-mode adaptive_ml`: **ALL CHECKS PASSED**

---

## 5. Independent Verification Checklist for Haitham
```powershell
git fetch origin
git checkout exp/eyes-only-gaze-calibration
cmake --build out\build\windows-release --parallel
ctest --test-dir out\build\windows-release --output-on-failure --timeout 180
out\build\windows-release\core_engine.exe --control --blink-mode adaptive_ml
```
1. **Eyes-Only 5-Point Gaze Calibration (head still):** Confirm clean pass with fallback banner, balanced up/down reach, and comfortable jitter under `30 px` SteadyZone.
2. **Slight Head-Tilt 5-Point Gaze Calibration:** Confirm it takes `FULL_2D` (`vertical_fallback_used = false`).
3. **Eyes Page `"Look up and down"` Slider:** Confirm reopening Eyes does not overwrite the calibrated `~0.032–0.038` span, and decide if we should also lower the slider floor from `2.0°` → `1.0°` in `settings_model.cpp`.
4. **Hand Calibration & Chaotic Gaze Targets:** Confirm Hand still strictly rejects flat Y and chaotic large-span gaze runs still reject cleanly.
5. **Defense-Freeze Decision:** Decide whether to **merge now** (which would require syncing `Grad Project Report.docx` `§3.2.9`, `Table 4.7-1`, `Table 4.9-1` (`143 → 149` OS tests), and Defense Deck `S22`) or **keep `v1.0.0` frozen for defense and merge post-defense**.

---

## 6. Follow-up After Haitham's Review
All three requested changes and small cleanup items have been applied and verified:
1. **Fallback vertical scatter guard (`max_fallback_vertical_scatter = 0.02`):** Rejects head-nod / slump runs whose RMS input-space scatter around the OLS Y line exceeds `0.02` (without formatting or storing `NaN` RMS when `has_y_slope` is `false`).
2. **Noisy negative vertical slope rejection (`fy->slope <= -kMinRegionSpan`):** Rejects noisy negative slopes in the fallback path instead of silently reversing up/down (clean consistent inverted cameras still pass `FULL_2D`).
3. **Lowered `"Look up and down"` slider minimum to `1.0°` (`settings_model.cpp`):** `"Look left and right"` remains `2.0°–30.0°`, while `"Look up and down"` is now `1.0°–20.0°` (step `0.5°`).
4. **Wording, README & Tests:** Updated fallback completion text in `calibration_wizard.cpp`, updated `core_engine/os_integration/README.md` (`143 → 149`), and added dedicated unit tests for scatter/slump rejection and noisy negative slope rejection (`149/149` `os_integration_tests` passing).
5. **26-CSV Replay:** Re-confirmed `3/3` head-tilt `FULL_2D`, `5/5` small-tilt `FULL_2D`, `14/14` eyes-only `FALLBACK` (max scatter `<= 0.0090`, `024259_072` scatter `0.0032`), and `4/4` chaotic-Y `REJECTED`.

