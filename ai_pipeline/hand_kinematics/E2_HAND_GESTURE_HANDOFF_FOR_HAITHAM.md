# Engineer 2 (Hand Kinematics) - Final 7-Class Hand Gesture Model & Packaging Handoff for Engineer 5 (Haitham)

- **From:** Omar (`@AmoryCR`) - Engineer 2 (Hand Kinematics)
- **To:** Haitham (`@Heithamreal`) - Engineer 5 (OS Integration, Tray/Tester & Final `.exe` Packaging / Safety)
- **CC:** Ahmed Khalid (`@ahmedkamel382`), Karim Hossam (`@Karim-killer14`), Bassel Adel (`@Basselad`)
- **Date:** `2026-12-22`
- **Source Branch:** `feature/hand7-gesture-model` (**DRAFT PR #24**; PR head at the time of writing `62921f8`, this document is a docs-only commit on top; base `origin/first-full-working-demo` `fa7562b55c4bb7d0b741ffa48aca381e13149dd9`)
- **Release:** `hand7-assets-v1` (pre-release) - `https://github.com/ahmedkamel382/HandEye_ARVR_Tracker/releases/tag/hand7-assets-v1`
- **PR #24 diff vs base:** `74 files changed, 42085 insertions(+), 3 deletions(-)` at the time of writing, plus this docs-only handoff (75 files). Full `git diff --stat` in Appendix A. Everything new is **opt-in** (`--hand7` / `use_hand7`, both default **OFF**); the old 3-class path (`assets/hand_gesture_rf.pkl`, compiled `hand_forest`, `TreeliteHandModel`, `GeometricHandModel`) is unchanged. If the size or the C++ change is a problem, see **governance option B** in Section 4.5: the C++ files can move to a follow-up PR, and the evidence/combined files can also move to follow-up PRs to keep this one small.

---

## 1. Executive Summary, Decision Rule & Exact Artifact Manifest

PR #24 delivers a verified, smaller **7-class hand gesture DLL (S5)** trained on HaGRID-derived world-landmark features, wired behind `--hand7` (native C++) and `use_hand7=True` (Python) with **raw 7-class probabilities**, a host rejection threshold (default **0.80**), debounce **N=5**, and **fist-only OS mapping**. Palm (class 1) remains a recognized class but maps to legacy Neutral because the **old Pinch click/drag behavior was removed in the 7-class path**, not the palm class. The old 3-class path stays intact as a one-flag instant revert. Two >50 MB DLLs (the f32-rounded C10 build and the combined gesture+tracking prototype) are published as pre-release assets instead of committed.

### 1.1 My Recommendation & Decision Rule for Haitham (Read First)

**The live evidence now favours C10, so this is Haitham's call, not a unilateral S5 recommendation.**

- Offline TEST @0.75: C10 `0.8683` F1 / `79.91%` recall vs S5 `0.8618` / `78.75%` (C10 slightly ahead; S5 folded FGR `4.52%` vs `4.65%`).
- Live, same analyzer and same 11-step guided protocol (`assets/hand7/evidence/live/`): C10 (7 runs) macro-recall at 0.80 = `0.9783` (sd `0.0256`), FGR `0.92%`, `0` foreign triggers/min at N=5; S5 (13 runs) = `0.9197` (sd `0.1313`), FGR `1.93%`, `1.10` foreign triggers/min. Excluding two S5 runs with very high no-hand fraction, S5 is `0.9522` (sd `0.0542`); date-matched (2026-12-16) C10 `0.9967` vs S5 `0.9659`. **C10 is better live in every cut.**
- S5's only advantages are size (`34,679,808` B vs `68,670,976` B) and speed (`0.0105 ms` vs `0.0137 ms` p50).

If accuracy is the priority, ship **C10** (`hand_gesture_7class_c10.dll`, release asset); if the 34.7 MB repo/package size matters more, ship **S5** (in git) and accept roughly `2-6` points lower live recall. `hand_combined_tracker.dll` stays optional either way. Instant revert: omit `--hand7` / `use_hand7` (old 3-class Pinch/Fist path).

### 1.2 Key Status Distinction

1. **Committed in git and wired today behind the switch:**
   - `assets/hand7/hand_gesture_7class_s5.dll` + `model_s5.pkl`, native `core_engine/include/hand7_dll_model.hpp` (`--hand7`), Python `ai_pipeline/hand_kinematics/hand7/hand7_mapping.py` (`use_hand7=True`), plus `main.cpp`, `hand_tracker.py`, tests, docs and reproducibility scripts.
   - `assets/hand7/model_c10.pkl` + `c10_parity_report.json` + `evidence/*.json` + `evidence/live/*.json` (model/evidence only - **no C10 DLL in git**).
2. **Release-only assets (NOT in git, `hand7-assets-v1`):**
   - `hand_gesture_7class_c10.dll` - f32-rounded build equivalent to the original C10 DLL (4300/4300 class agreement, `0.0` max probability difference vs original).
   - `hand_combined_tracker.dll` - index tracking + gesture prototype, embedding the **C10_f32round** forest.
3. **Prototype / not yet integrated:** `ai_pipeline/hand_kinematics/combined/` source (opt-in standalone CMake project, not in the root CMake build, not in CI). Its C++ policy differs from `--hand7` (Section 3.1/3.3).

### 1.3 Complete Artifact Manifest (bytes and SHA-256 recomputed from actual files)

| Path (repo-relative unless marked `release:`) | Exact Bytes | SHA-256 | Committed / Release | Wired Where | Purpose |
|---|---:|---|---|---|---|
| `assets/hand7/hand_gesture_7class_s5.dll` | 34,679,808 | `f7509e56e482c30f390a02aea513e32f812f50aaa8b0c8ff0344af4373fbdee2` | **committed** | `core_engine.exe --hand7`, `HandTracker(use_hand7=True)` | S5 7-class standalone DLL (60 trees, 147,152 nodes), f32-rounded |
| `assets/hand7/model_s5.pkl` | 6,199,237 | `6ffb62e02a255465391735fcf9d7f875e661be6834cb9410d6b12a51e3f2ee74` | **committed** | Offline parity/tests only (not loaded at runtime by `--hand7`) | sklearn 1.6.1 S5 bundle |
| `assets/hand7/model_c10.pkl` | 10,611,302 | `af63d1966e10ed25f36803f11137782cdb1d6e7f887b7333afc069c96115c1ef` | **committed** | Offline parity/rebuild only | sklearn 1.6.1 C10 bundle (80 trees, 292,280 nodes) |
| `release: hand_gesture_7class_c10.dll` | 68,670,976 | `155fd14d81ab2d539f08e021b0f0744228350acd4f24ec3e6bf08d9bf9c833d9` | **release asset** | Optional `--hand7-dll FILE` | f32-rounded C10 equivalent to original (`39295063dc3e727c8250d87519da1a7303fbf5c0b816621fba9b59ec1abaa542`) |
| `release: hand_combined_tracker.dll` | 68,659,200 | `5cf6b011d56028109eba65d11e294a90e7ab757f4eecc4293585e3932fc52508` | **release asset** | Combined prototype only (not integrated) | Tracking + gesture, C10_f32round embedded |
| `assets/hand7/SHA256SUMS.txt` | 601 | `54f8a9b78448df3cebee0fd8681968041ee2b4cf06052e03754eae591a808f30` | committed | Verification | Binary-only SHA-256 list (3 committed + 2 release-only) |
| `assets/hand7/parity_report.json` | 655 | `41580b6e779f2ed0c9af52c80ef68868fa3738df86ff0bbeb4bc4acbb4cab984` | committed | Evidence | S5 DLL vs sklearn parity (4300 vectors) |
| `assets/hand7/c10_parity_report.json` | 765 | `ae08533d1d95a686c8108185c95772d5a20832d29c840bc93f18545aaa15cad0` | committed | Evidence | C10_f32round vs sklearn / original parity |
| `assets/hand7/threshold_summary.json` | 124 | `8986733f0a0cc1ff6cf404b563e3d48fdefed404ba4503a00cb4ebc026d3cd86` | committed | Config/evidence | S5 VAL-selected threshold `0.75` |
| `assets/hand7/threshold_table.md` | 2,355 | `b99c748af2e0aaf4dad4101522eea2e9d749ae8a233d215eff9e5f3747ae1982` | committed | Docs | S5 VAL/TEST comparison + folded-label table |
| `assets/hand7/val_test_metrics.json` | 6,698 | `5ff1a4192595193f15a9dfc54451a85fa371a1c034f93d4f36b865d035648833` | committed | Evidence | S5 VAL/TEST + C10 TEST metrics |
| `assets/hand7/README.md` | 6,969 | `370d5e1e7d59b66e6f79817b746a80bc1f6c17769d2bbda6bd3d360fcc91d0d7` | committed | Docs | Assets, release downloads, size-sweep note |
| `HAND7_INTEGRATION.md` | 6,706 | `07f146544b9c894b1fca649ed2b8ed4f7faf4186975f193ba091bc6978af52e8` | committed | Docs | Complete integration/rollback spec |
| `ai_pipeline/hand_kinematics/hand7/hand7_mapping.py` | 3,313 | `5688efe7a709ea2d4327e3cd2a35a2f526d4a9eb70e0fa55098fffa81d91a616` | committed | Python `--hand7` policy | Raw probs, threshold 0.80, debounce 5, fist-only mapping |
| `ai_pipeline/hand_kinematics/hand7/s5_train_config.json` | 1,051 | `c54ffa01d6c704f081d93edb834d57256b9ddb95815e48b9d26f04aadf1bf1da` | committed | Training spec | S5 params + host policy |
| `ai_pipeline/hand_kinematics/hand7/export_hand7_dll.py` | 7,904 | `d1f0b5bcb422f573d79c395ba0c6c65344ab9e3c2a85dae7afe8b178527da33e` | committed | Re-export CLI | Patches generated C with float32 rounding, exports + parity checks |
| `ai_pipeline/hand_kinematics/hand7/extract_hand7_features.py` | 22,958 | `7d1654ae0ee5b377872903cb09b4407ac9b8273a7900492094b3b573fcf1fd2a` | committed | Offline extraction | HaGRID ZIP -> 24-feature CSV |
| `ai_pipeline/hand_kinematics/hand7/kaggle_train_hand7.py` | 17,671 | `03e5bc080cc4c06a2d0dcaee7b62135f94abd94837d3bf833a3e330df68452ef` | committed | Offline training | subject_split, Model A/B, balancing |
| `ai_pipeline/hand_kinematics/hand7/compare_models_hand7.py` | 11,550 | `30cba1260fe0bb868c7ff9f5d8295e85e5bad274fd1dd0d44e7f0e86d8b0de6b` | committed | Offline evaluation | Fair A/B comparison helpers |
| `ai_pipeline/hand_kinematics/hand7/final_c10_hand7.py` | 6,765 | `8bac15b8fe14a2d8bc2461aca7697104772fe84e1d631f96b7fbd63a6ad096eb` | committed | Offline C10 | C10 training/eval reference |
| `ai_pipeline/hand_kinematics/hand7/size_sweep_hand7.py` | 6,669 | `ee4cd202906c7325ad3b7b223f980c266df99d4afa284938bcd69b8ce707b969` | committed | Offline size sweep | C1-C8 configs, baseline |
| `ai_pipeline/hand_kinematics/hand7/size_sweep_extra_hand7.py` | 3,747 | `496b7afc9ffa15cd9b743a7e79442b5e80330dc16e3c942bdb43f60637b57598` | committed | Offline size sweep | C9-C15 configs |
| `ai_pipeline/hand_kinematics/hand7/live_test_hand7.py` | 13,743 | `82f852974dd5fc93faba4f3daf0dcf8883954a99e6b1bafa02661d3100a9d5ef` | committed | Live guided compare | DLL/pkl compare + CSV |
| `ai_pipeline/hand_kinematics/hand7/analyze_live_hand7.py` | 9,113 | `25b872726e24fdbb32a085bf12a119e1dbe63c43201422e82b6554204a259433` | committed | Offline live analyzer | Threshold/debounce analysis |
| `ai_pipeline/hand_kinematics/hand7/smoke_dll_compare_hand7.py` | 2,416 | `d776c65164ea1c6ff485a450bb8d9146c9702960c5b5dbd263d5e4c1e0feab0d` | committed | Offline smoke | DLL vs pkl smoke (now passes) |
| `ai_pipeline/hand_kinematics/hand7/summarize_combined_runs.py` | 3,143 | `a235787c378c852ab492f35b861644c24255630d9c98ca6e8cbcb53d35444b8b` | committed | Offline summary | Frame counts / detection rates for combined CSVs |
| `ai_pipeline/hand_kinematics/hand7/tests/test_hand7_scripts_help.py` | 1,630 | `e0c688ff8ed0997389a4d503f3ff4209cae0114e340b3703bc97f118ac057168` | committed | CI test | Every script answers `--help` (skips optional deps) |
| `assets/hand7/evidence/live/` (24 files) | 599,677 total | per-file hashes in `evidence/live/README.md` | committed | Evidence | Recorded-run analyses (C10 x7, S5 x13), 2 DLL-compare logs, combined summary |
| `ai_pipeline/hand_kinematics/hand7/README.md` | 2,200 | `554ed285addfc7370841d51679fdb1da9a9d7772cc11bce8c0275339fff9e4e1` | committed | Docs | Script inventory |
| `core_engine/include/hand7_dll_model.hpp` | 5,919 | `ea780480236769e7c19097a8c2b6760305eefd303adf7baaf313347594ee82f1` | committed | Native `--hand7` | `Hand7DllModel : IHandModel`, host threshold/debounce/mapping |
| `ai_pipeline/hand_kinematics/combined/CMakeLists.txt` | 2,531 | `3c1fbe8ce0f8c1bf586412bde4639cc27cb326351e16d579eb7bb513ee87c402` | committed | Opt-in prototype build | Requires `-DHAND_COMBINED_FOREST_DIR` |
| `ai_pipeline/hand_kinematics/combined/include/hand_combined.h` | 4,201 | `ec31d43bce14d58de1c71968df77d9cbc91223fb5a807b3cadaa97d908eb24ca` | committed | Prototype API | 17 exports, ABI v1 |
| `ai_pipeline/hand_kinematics/combined/src/hand_combined_tracker.cpp` | 56,998 | `255be9dc2d2b66b2781b86ef0fbd4a53febdaeb2969b5a126da918410216183a` | committed | Prototype C++ | Embedded-Python MediaPipe + hand routing |
| `ai_pipeline/hand_kinematics/combined/python/combined_hands.py` | 11,367 | `4eba808709e3489c867c84a0f3b428ee01f44d7d5d534ef179c6c42decbf2dc7` | committed | Prototype Python | Handedness routing, imports repo `hand_features.py` |

`assets/hand7/evidence/{size_sweep_results,c10_report,comparison_report,training_summary}.json` are committed raw evidence; full checksums are in `assets/hand7/evidence/verification_log.md`.

### 1.4 PE Binary Dependency Audit (`dumpbin /headers /dependents /exports`)

Verified with MSVC 18 `dumpbin.exe` (`14.51.36231\bin\Hostx64\x64`) on the committed S5 DLL, the downloaded C10_f32round release asset, and the downloaded combined release asset:

| DLL | PE Machine | External DLL Dependencies | Exports | `num_feature` | `num_target` | `num_class` | `threshold_type` / `leaf_output_type` |
|---|---|---|---|---:|---:|---:|---|
| `hand_gesture_7class_s5.dll` | `8664 machine (x64)` | **`KERNEL32.dll` only** (static CRT `/MT`) | 6 | 24 | 1 | 7 | `float64` / `float64` |
| `hand_gesture_7class_c10.dll` | `8664 machine (x64)` | **`KERNEL32.dll` only** (static CRT `/MT`) | 6 | 24 | 1 | 7 | `float64` / `float64` |
| `hand_combined_tracker.dll` | `8664 machine (x64)` | `python313.dll`, `KERNEL32.dll`, `MSVCP140.dll`, `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `api-ms-win-crt-{stdio,filesystem,environment,string,heap,runtime}-l1-1-0.dll` | 17 | 24 | 1 | 7 (gesture forest) | `float64` / `float64` |

**Six-symbol TL2cgen ABI on S5 and C10_f32round (identical to the repo's gaze DLLs):**
1. `int32_t get_num_feature(void)` -> `24`
2. `int32_t get_num_target(void)` -> `1`
3. `void get_num_class(int32_t* out)` - **pointer out-parameter**, NOT 0-arg; `out[0]=7`
4. `const char* get_threshold_type(void)` -> `"float64"`
5. `const char* get_leaf_output_type(void)` -> `"float64"`
6. `void predict(void* entry, int pred_margin, void* result)` - `union Entry { int missing; double fvalue; int qvalue; }`, `pred_margin=0`, `double result[7]`

**Combined DLL (17 exports, ABI v1):** 8 legacy `hand_index_*` (`version`, `abi_version`, `error_string`, `config_default`, `result_init`, `create`, `process_bgr`, `destroy`) + 9 `hand_combined_*` (same 8 plus `predict_features` offline helper).

---

## 2. Deliverable Part A - 7-Class Hand Gesture Model (Complete Technical Spec)

### 2.1 Class IDs, Legacy OS Mapping & Pinch Removal

| ID | Class | Legacy OS state emitted by `--hand7` | OS action |
|---:|---|---|---|
| 0 | `no_gesture` | `0` (`HandGesture::Neutral`) | none |
| 1 | `palm` | `0` (`HandGesture::Neutral`) | none - **palm is NOT merged into `no_gesture`; it stays class 1 in probabilities and in `last_hand7_class` / `lastRawClass()`** |
| 2 | `fist` | `2` (`HandGesture::Fist`) | configured `fist_action` (default `RightClick`, `gesture_interpreter.hpp:55`) |
| 3 | `dislike` | `0` (Neutral) | none yet |
| 4 | `like` | `0` (Neutral) | none yet |
| 5 | `peace` | `0` (Neutral) | none yet |
| 6 | `one` | `0` (Neutral) | none yet |

**Decision correction:** the removed behavior is the **old Pinch click/drag** (`HandGesture::Pinch = 1`), not the palm class. `hand7_mapping.py` and `hand7_dll_model.hpp` use raw `p[0..6]` (no `p0 += p1`), argmax, threshold 0.80, debounce N=5, and emit legacy state `2` only for fist; all other classes emit `0`. Recognized class IDs remain available for logging/UI via `HandTracker.last_hand7_class` and `Hand7DllModel::lastRawClass()`. Old Pinch left-click/drag remains in the unchanged 3-class path.

### 2.2 24-Feature Contract & Input/Output Precision

Exact order (`ai_pipeline/hand_kinematics/hand_features.py`, mirrored in `core_engine/include/hand_math.hpp:33`):
`ang_thumb_cmc`, `ang_thumb_mcp`, `ang_thumb_ip`, `ang_index_mcp`, `ang_index_pip`, `ang_index_dip`, `ang_middle_mcp`, `ang_middle_pip`, `ang_middle_dip`, `ang_ring_mcp`, `ang_ring_pip`, `ang_ring_dip`, `ang_pinky_mcp`, `ang_pinky_pip`, `ang_pinky_dip`, `thumb_to_index_tip`, `thumb_to_middle_tip`, `thumb_to_ring_tip`, `thumb_to_pinky_tip`, `wrist_to_thumb_tip`, `wrist_to_index_tip`, `wrist_to_middle_tip`, `wrist_to_ring_tip`, `wrist_to_pinky_tip`.

- **Input contract:** 21 MediaPipe **world** landmarks (metric 3D, not pixels), single hand. 15 joint angles (degrees) via `arccos(dot/(norm*norm))`, 4 thumb-tip-to-finger-tip distances and 5 wrist-to-finger-tip distances, all distances divided by 3D palm size (`norm(wrist -> middle_MCP)`, clamp `1.0` if `<1e-9`).
- **Mirror invariance:** **verified analytically from `hand_features.py` formulas** (dot products and Euclidean norms are preserved by reflection, an orthogonal isometry with det -1). Not verified by a camera test.
- **Precision:** API takes 24 `float64` values; the generated C rounds each feature to `float32` before tree traversal to reproduce scikit-learn's internal `DTYPE_t=float32` cast (removes the 0.0016 probability deviation seen in unpatched exports). Output: 7 `float64` probabilities only; no label, no rejection, no debounce inside the DLL.

### 2.3 Training Data, Subject Split & Method

- **Dataset:** HaGRID-derived 24-feature CSV (row count **not verified** from committed evidence; sources `zip500` HaGRID 500k sample, `cls150` HaGRID classification 150k no-gesture, `det120k`, `det30k` no-gesture detection samples, per `training_summary.json` balancing). Users should check HaGRID's license terms before redistribution/commercial use.
- **Split (`kaggle_train_hand7.subject_split`, user-disjoint by `Session`/user_id):** `train=19,045`, `val=2,381`, `test=2,381` users (`assets/hand7/evidence/training_summary.json` / `comparison_report.json`).
- **Balancing (Model B):** `avg_target_per_class=26,899.5`, `class0_target_total=33,624` (`real_no_gesture_kept=16,812` + 12 folded labels capped at `1,401` each), `final_rows=195,021`; `final_by_class` `0:33,624 / 1:27,986 / 2:25,658 / 3:27,104 / 4:26,212 / 5:27,169 / 6:27,268`; `strata=["source","Session"]`.
- **Model A vs B:** A uses only real `no_gesture` for class 0; B folds the **12 non-target HaGRID gestures** (`call, four, mute, ok, peace_inverted, rock, stop, stop_inverted, three, three2, two_up, two_up_inverted`) into class 0. B won on the fair open-set comparison: natural VAL macro-F1 `0.8807` vs `0.7819` (A), folded false-gesture rate `0.1371` vs `0.7489` (A), `conflict=false`. B (`200` trees, depth `16`, leaf `2`, `sqrt`, `2,036,684` nodes) is the production source.
- **Shipped configs:** **S5** `n_estimators=60, max_depth=14, min_samples_leaf=20, max_features='sqrt', class_weight=None, random_state=42, n_jobs=-1` (`147,152` nodes); **C10** `80, 14, 10, 'sqrt', None, 42, -1` (`292,280` nodes).
- **Versions:** training Python `3.13.18`, scikit-learn `1.6.1`; export treelite `4.7.2`, tl2cgen `1.0.0`, numpy `2.5.5` (`venv_kaggle_freeze.txt`). **Size-sweep correction:** `estimated MB` in `evidence/size_sweep_results.json` used `124 bytes/node` (wrong); measured ratio on exported DLLs is **~235 bytes/node** (`S5: 34,679,808 / 147,152 = 235.67`; `C10: 68,670,976 / 292,280 = 234.95`). Measured README sizes are authoritative.

### 2.4 Measured VAL/TEST Metrics, Threshold Sweeps, Size, Latency & Parity

**S5 VAL / TEST @0.75 (S5 TEST measured once, no re-tuning; `assets/hand7/val_test_metrics.json`, `threshold_table.md`):**

| Metric | S5 VAL @0.75 | S5 TEST @0.75 | C10 TEST @0.75 |
|---|---:|---:|---:|
| Macro-F1 | `0.8739` | **`0.8618`** | `0.8683` |
| Accuracy | not verified | `0.8773` | `0.8826` |
| Folded false-gesture rate | `4.79%` | **`4.52%`** | `4.65%` |
| Real no_gesture FGR | `2.72%` | **`2.51%`** | `2.53%` |
| Target macro-recall | `80.83%` | **`78.75%`** | `79.91%` |

**Per-class recall (S5 TEST / C10 TEST @0.75):** palm `0.9034 / 0.9114`, fist `0.7490 / 0.7597`, dislike `0.7274 / 0.7403`, like `0.7456 / 0.7652`, peace `0.8131 / 0.8232`, one `0.7862 / 0.7948`.

**Folded-label FGR breakdown @0.75 (S5 TEST / C10 TEST; rows, leaks_to for S5):**
`two_up`: `39.84% / 40.63%` (630 rows, `peace:248, fist:1, one:2`) - **weakest spot**; `mute`: `9.11% / 9.59%` (615 rows, `one:51, dislike:3, like:2`) - **second weak spot**; `rock`: `1.33% / 1.17%` (`one:7, peace:1`); `peace_inverted`: `1.05% / 1.05%` (`peace:6`); `three`: `0.83% / 0.67%` (`peace:5`); `three2`: `0.81% / 1.14%` (`peace:5`); `call`: `0.48% / 0.64%` (`like:3`); `stop`: `0.48% / 0.48%` (`palm:3`); `stop_inverted`: `0.16% / 0.31%`; `two_up_inverted`: `0.16% / 0.31%`; `four` & `ok`: `0.00% / 0.00%`.

**Threshold sweep (VAL, folded FGR / target macro-recall / macro-F1):**

| Threshold | C10 VAL (`evidence/c10_report.json`) | S5 VAL (`step2_results.json` sweep record) |
|---:|---|---|
| 0.60 | `10.02% / 86.55% / 0.8859` | `10.33% / 85.91% / 0.8818` |
| 0.70 | `6.24% / 83.88% / 0.8849` | `6.41% / 82.98% / 0.8800` |
| **0.75** | `4.72% / 81.81% / 0.8790` (C10 VAL-selected) | `4.79% / 80.83% / 0.8739` (S5 VAL-selected) |
| 0.80 | `3.48% / 79.31% / 0.8696` | `3.57% / 78.16% / 0.8630` |
| 0.85 | `2.13% / 75.99% / 0.8546` | `2.07% / 74.47% / 0.8460` |

C10 TEST sweep (`evidence/c10_report.json`): `0.70 -> 6.12% / 81.71% / 0.8729`; `0.75 -> 4.65% / 79.91% / 0.8683`; `0.80 -> 3.31% / 77.59% / 0.8596`; `0.90 -> 1.12% / 68.68% / 0.8135`.

**Size, latency and parity (measured in the fresh clone `hand7_audit_clone_v3`):**

| DLL | Bytes / MiB | Nodes | Latency p50 / mean (10,000 calls, fresh `double[7]` buffers) | Parity vs sklearn 1.6.1 (4,300 vectors) |
|---|---:|---:|---|---|
| S5 (committed) | `34,679,808` / 33.07 | `147,152` | `0.010500 / 0.012444 ms` | max `2.22e-16` (`4.44e-16` in committed `parity_report.json`), `4300/4300` classes |
| C10_f32round (release) | `68,670,976` / 65.49 | `292,280` | `0.013700 / 0.016800 ms` | max `1.67e-16` (`4.44e-16` in committed `c10_parity_report.json`), `4300/4300`; `0.0` max diff and `4300/4300` vs original C10 DLL |
| Combined (release, `predict_features`) | `68,659,200` / 65.48 | `292,280` (C10_f32round) | `0.010600 / 0.013169 ms` | `4300/4300` vs `model_c10.pkl`, max `1.67e-16` |

Measurement machine class: `AMD64 Family 25 Model 80 Stepping 0, AuthenticAMD`, Python `3.13.0`.

### 2.5 Live Validation (Honest Status, From Committed Evidence)

All analyses are committed under `assets/hand7/evidence/live/` (see its `README.md`). One user, one webcam; a practical check, not a statistical benchmark.

- **C10 guided runs through the DLL:** 7 runs (`c10_guided_*_analysis.json`, 2026-12-09 and 2026-12-16). Averaged target macro-recall / relaxed+foreign FGR: `0.70 -> 0.9811 / 2.76%`; `0.75 -> 0.9800 / 2.00%`; **`0.80 -> 0.9783 / 0.92%`**. Debounce `0.80_5`: `0` foreign triggers on average, median time-to-trigger `2.640 s`. The host default `0.80` + N=5 comes from this analysis.
- **S5 compare runs (DLL vs pkl):** 13 logged runs analyzed now (`s5_*_analysis.json`): `0.70 -> recall 0.9353 / FGR 3.96%`; `0.75 -> 0.9270 / 2.21%`; `0.80 -> 0.9197 / 1.93%` (FGR available on 11 of 13 runs). Debounce `0.80_5`: `0.15` foreign triggers on average, time-to-trigger `2.525 s`. These are analyses of recorded runs; the S5 model itself was also tried live manually with no noticeable difference from C10.
- **DLL-vs-pkl agreement:** `dll_compare_guided_20261209_094830.json` (`685` frames, threshold `0.80`, `max_abs_prob_diff=8.88e-16`) and `dll_compare_guided_20261216_114419.json` (`653` frames, `0.75`, `9.99e-16`); **`class_mismatches=0`** in both.
- **Combined prototype:** 35 runs, **12,281 frames** (`combined_runs_summary.json`, 2026-12-18 to 2026-12-21). Those CSVs have **no ground-truth column**, so only frame counts, `gesture_valid`/`pointer_valid` rates and predicted-label distributions are reported - **no accuracy claim**.
- **Per-run comparison (same analyzer, same 11-step protocol; `assets/hand7/evidence/live/`):** the gap is driven mostly by a few S5 runs (two runs with 44-68% no-hand frames have recall `0.50-0.98`), but per-gesture means also differ consistently: S5 loses recall mainly on **palm** (`0.921` vs C10 `0.995`), **dislike** (`0.910` vs `0.983`), **like** (`0.885` vs `0.915`, both unstable: S5 has 3/12 runs below 0.8, C10 1/7) and **one** (`0.950` vs `1.000`); **fist** (`0.997` vs `0.989`) and **peace** (`0.987` vs `0.988`) are equal. Protocol steps are identical across groups; the live threshold actually used per run is **not recorded** in the committed analyses (the analyzer recomputes 0.5-0.9), so comparisons use the recomputed 0.80.
- **Why HaGRID test recall (~79%) and live recall (~92-98%) differ:** the offline test includes 12 folded unknown gestures and unseen subjects, while the live guided protocol repeats known target gestures in clean framing. They are not comparable.

### 2.6 Host Policy & Threshold Trade-off

`0.75` is S5's VAL-selected value; **`0.80` is the host default** (from the C10 live analysis) and is configurable in `hand7_mapping.py:DEFAULT_THRESHOLD`, `hand7_dll_model.hpp:kThreshold`, and `live_test_hand7.py --threshold`. Debounce **N=5** consecutive frames is applied before any OS state changes.

| Threshold | C10 TEST folded FGR / recall | S5 VAL folded FGR / recall | Live C10 (7 runs) recall / FGR | Effect |
|---:|---|---|---|---|
| 0.70 | `6.12% / 81.71%` | `6.41% / 82.98%` | `98.11% / 2.76%` | higher recall, more foreign-gesture triggers |
| 0.75 | `4.65% / 79.91%` | `4.79% / 80.83%` | `98.00% / 2.00%` | VAL-selected operating point |
| **0.80** | `3.31% / 77.59%` | `3.57% / 78.16%` | **`97.83% / 0.92%`** | **host default; fewer false gestures** |
| 0.90 | `1.12% / 68.68%` | `0.86% / 68.76%` | not verified | very conservative; recall loss |

---

## 3. Deliverable Part B - How My Work Links Into Haitham's Engineer 5 Stack

### 3.1 Data-Flow Diagram (Three Paths)

```text
PATH 1 - Python path: ai_pipeline/hand_kinematics/hand_tracker.py (use_hand7=True, default OFF)
  camera BGR -> MediaPipe HandLandmarker (num_hands=1) -> result_to_points (21x3 world)
             -> extract_features (24 float64) -> HandTracker._classify
             -> ctypes predict() on assets/hand7/hand_gesture_7class_s5.dll (float64 in, float32 round, p[0..6])
             -> hand7_mapping.classify(p, Debounce(N=5), threshold=0.80)
                -> last_hand7_class = raw 0..6 (UI/logging)
                -> legacy state: 2 if raw==2 else 0
             -> HandTracker SMOOTHING_FRAMES=5 majority vote + MIN_CONFIDENCE=0.55 -> (cursor_x, cursor_y, state)
             -> landmark_extractors / bridge -> core::HandNative -> os_bridge -> osi::FramePayload.hand.state
             -> OsController -> hand_gesture_from_int (0,1,2 only) -> GestureInterpreter::update
             -> StateDebouncer (fist onset 0.30 s) -> push_fist_action (default RightClick)

PATH 2 - Native path: core_engine.exe --hand7 [--hand7-dll FILE.dll] (default OFF)
  camera BGR -> HandLandmarkExtractor.py (Python bridge) -> 42-row payload (21 image + 21 world)
             -> core::HandNative::process (hand_math.hpp: handFeatures from WORLD landmarks, index fingertip cursor)
             -> Hand7DllModel::classify (hand7_dll_model.hpp; LoadLibraryW + GetProcAddress six symbols)
                -> raw p[0..6]; threshold 0.80, debounce N=5, lastRawClass(), cls=2 iff raw==2 else 0
                -> non-finite input/output or missing DLL => fail-closed (see 3.2)
             -> HandNative min_confidence=0.55 + smoothing_frames=5 majority vote
             -> os_bridge.hpp convert() -> osi::FramePayload { point + raw state }
             -> TrayApp::submit_frame -> OsController -> GestureInterpreter -> FistAction

PATH 3 - Combined prototype (NOT integrated; release asset hand_combined_tracker.dll)
  raw BGR -> combined_hands.py (embedded Python, num_hands=2, handedness Left/Right)
          -> gesture hand world landmarks -> 24 features -> compiled-in C10_f32round forest
          -> update_gesture_label in hand_combined_tracker.cpp: threshold 0.75 INSIDE DLL, debounce N=5 INSIDE DLL
          -> gesture_label = any class 1..6 above threshold, -1 = NO HAND; NO palm merge, NO fist-only mapping
          -> tracking hand image landmark 8 -> pointer (mirrored frame)
  INTEGRATORS MUST NOT ASSUME FIST-ONLY BEHAVIOR FROM THE COMBINED DLL.
```

**Exact difference table (`--hand7` vs combined prototype):**

| | `--hand7` | Combined prototype |
|---|---|---|
| Forest | S5_f32round (60 trees) | C10_f32round (80 trees) |
| Threshold | 0.80 host default (configurable) | 0.75 default inside the DLL (`hand_combined_config.rejection_threshold`) |
| Debounce N=5 | host (`hand7_mapping.py` / `hand7_dll_model.hpp`) | inside the combined DLL |
| Returned label | only fist reaches legacy OS state; all others Neutral | `gesture_label` = any class 1-6 above threshold, `-1` = NO HAND |
| Palm | recognized class 1 -> Neutral | recognized class 1 (`gesture_label` can be 1) |
| Missing hand | `HandNative` LOST path / debounce reset | `-1` NO HAND sentinel + debounce reset |

### 3.2 Exact CLI Flags, Config Keys, Defaults & Fail-Closed Behavior

- **`core_engine.exe` (`main.cpp:151-152, 685-686, 999-1000`):**
  - `--hand7` (default OFF) -> `cfg.hand7=true`; `makeHandModel` returns `core::Hand7DllModel` before any 3-class branch.
  - `--hand7-dll FILE.dll` -> sets `cfg.hand7=true` and explicit DLL path. Default resolution when empty: `cfg.ai_root + "/../assets/hand7/hand_gesture_7class_s5.dll"`. `--ai-root DIR` overrides `ai_root` (also sets `AI_PIPELINE_ROOT` for the Python bridge).
  - Existing `--hand-forest auto|treelite|sklearn`, `--hand-model FILE.pkl` (default `assets/hand_gesture_rf.pkl`), `--hand-anchor`, `--no-hand` unchanged; `--hand7` bypasses them.
  - **Missing/tampered DLL:** `Hand7DllModel` constructor throws `std::runtime_error("hand7 gesture DLL could not be loaded: ...")`; `main.cpp:443-462` catches it, prints `[FATAL] could not start the AI stage`, sets `P.ai_failed.store(true)` and exits the AI thread - **fails closed, no silent fallback to 3-class** when `--hand7` is explicitly requested. Omit `--hand7` for instant revert. SHA-256 tamper verification is **not verified / not implemented** in the loader (only ABI/type checks: 24 features, 1 target, 7 classes, float64/float64).
  - **NaN/no hand:** `Hand7DllModel::classify` checks all 24 features finite and all 7 outputs finite; on any non-finite value it calls `reset_state()` (pending/stable/last_raw_class -> 0) and returns `cls=0, conf=0`. `os_bridge.hpp:195` publishes `out.state = m.ok ? m.state : 0`; `os_controller.cpp:88-93` defaults `HandGesture::Neutral` when `hand_gesture_from_int` yields `nullopt`.
- **Python (`ai_pipeline/hand_kinematics/hand_tracker.py`):** `HandTracker(use_hand7=False, hand7_dll=None)`; with `use_hand7=True` loads `assets/hand7/hand_gesture_7class_s5.dll` (or `hand7_dll`) via `ctypes.WinDLL`, imports `hand7_mapping.py`, sets `last_hand7_class`. Old `self.rf` / fallback path untouched when OFF.

### 3.2.1 Timing Stack and Effective Latency

Defaults per stage (from the code):

| Stage | Default | Where to tune |
|---|---|---|
| DLL/rejection threshold | `0.80` | `hand7_mapping.py:DEFAULT_THRESHOLD`, `hand7_dll_model.hpp:kThreshold`, `live_test_hand7.py --threshold` |
| Debounce | `N=5` frames | `hand7_mapping.py:DEFAULT_DEBOUNCE`, `hand7_dll_model.hpp:kDebounce` |
| Tracker majority vote | `5` frames | `hand_math.hpp:HandParams.smoothing_frames`, `hand_tracker.py:SMOOTHING_FRAMES` |
| Confidence gate | `0.55` | `hand_math.hpp:HandParams.min_confidence`, `hand_tracker.py:MIN_CONFIDENCE` (old rf path only) |
| Missing-hand grace | `6` frames | `hand_math.hpp:HandParams.grace_frames`, `hand_tracker.py:GRACE_FRAMES` |
| Fist onset | `0.30 s` | `gesture_interpreter.hpp:Timing::onset_seconds` (fist) |
| Glitch tolerance / max gap | `0.05 s` / `0.25 s` | `gesture_interpreter.hpp:Timing` |

Offline replay of the recorded guided runs (probabilities -> `hand7_mapping.classify` at 0.80/N=5 -> 5-frame majority vote -> 0.30 s fist confirmation) at the recorded ~10-11 FPS:

| Chain | Stage | Before (extra 5-frame vote) | After (`d7cc9f5`: no extra vote for hand7) |
|---|---|---:|---:|
| C10 (7 runs, 11.3 FPS) | raw argmax -> debounced mapping | `6.43` frames = `568 ms` | `4.33` frames = `383 ms` |
| | debounced -> fist confirmed (0.30 s) | `4.15` frames = `367 ms` | `4.15` frames = `367 ms` |
| | **raw argmax -> OS fist state** | **`10.66` frames = `942 ms`** | **`8.37` frames = `740 ms`** |
| S5 (13 runs, 10.4 FPS) | raw argmax -> debounced mapping | `6.57` frames = `634 ms` | `4.33` frames = `418 ms` |
| | debounced -> fist confirmed (0.30 s) | `3.95` frames = `381 ms` | `3.92` frames = `378 ms` |
| | **raw argmax -> OS fist state** | **`10.34` frames = `997 ms`** | **`8.19` frames = `790 ms`** |

Fist-trigger recall in the replay is unchanged (`C10 7/7`, `S5 13/13`) and foreign/RELAXED OS fist triggers remain `0` (C10 `0` over `1384 s`; S5 `0` over `188 s`). The short S5 foreign duration makes "0 triggers" weak evidence. Optional, **not committed** (the default stays `N=5`): `N=4` gives `7.39`/`7.06` frames (`653`/`682` ms), `N=3` gives `6.35`/`6.03` frames (`561`/`581` ms), both with unchanged recall and 0 foreign triggers in this replay. At 30 FPS the same frame counts would be roughly `3x` shorter (estimate only; recordings are ~10-11 FPS). This differs from the debounce-stage-only analysis (`1.10/min` S5) because the interpreter additionally requires `0.30 s` of sustained fist. `fist_onset_seconds` in `core_engine/os_integration` remains Haitham's knob.

What the replay cannot represent: MediaPipe detection jitter and ROI recovery, the exact held/grace frame semantics, the C++ `HandNative` 0.55 gate ordering, Windows input injection, and 30 FPS operation (the recorded runs are ~10-11 FPS). The C++ chain differs from the Python chain only in that `HandNative` applies the `0.55` confidence gate *after* `Hand7DllModel` (which already applies 0.80 + N=5) and then a 5-frame majority vote; the Python `use_hand7` path skips the 0.55 gate (the 0.80 threshold is stricter) and applies its own 5-frame vote.

### 3.3 Old vs New OS Layer Behavior & How to Map More Gestures Later

| Legacy OS state | Old 3-class path | `--hand7` path |
|---|---|---|
| `0 = Neutral` | no gesture | classes 0, 1 (palm), 3, 4, 5, 6 |
| `1 = Pinch` | left-button down/up (click/drag) | **never emitted** (old Pinch behavior removed) |
| `2 = Fist` | `fist_action` (default `FistAction::RightClick`) | `fist_action` (default `FistAction::RightClick`) |

`HandGesture` (`types.hpp:50`) and `hand_gesture_from_int` (`types.cpp:7-12`, accepts `0..2`, rejects others) are **unchanged**; PR #24 does **not** modify `core_engine/os_integration/`. To map more gestures later (not implemented here), Haitham must change: `types.hpp:50` enum + `types.cpp:7` range check + `gesture_interpreter.hpp:16 kMaxStates` (currently `4`, states `0..3`) and `Timing` arrays + `gesture_interpreter.cpp update()` action switch + `settings.cpp:250` `fist_action`-style config keys + `test_os_integration.cpp:253-256` range assertions + tray UI controls + `os_integration.ini` schema version. Keep `Hand7DllModel` / `hand7_mapping.py` emitting raw class IDs separately from the mapped state to avoid ambiguity.

### 3.4 Tray / CalibrationWizard / HandEyeTester Impact

- **`TrayApp` / `CalibrationWizard`:** zero changes required. `os_integration` consumes only `FramePayload.hand.state` integers `0/1/2` (`os_controller.cpp`), so the `--hand7` fist-only mapping is wire-compatible. `os_integration.ini` (`kSettingsVersion = 2`) is unchanged; `fist_action` key stays `none|right_click|middle_click|toggle_pause`.
- **`HandEyeTester` (`tester_engine.py`, `tester_app.py`):** zero changes required. `tester_engine.py:59` `HAND_FIST=2`, `:895` checks `hand_state == HAND_FIST` for `toggle_pause`, `:1218-1220` displays states `1/2`; with `--hand7` only `0` or `2` arrive, so tester behavior remains valid. `tester_app.py:715` defaults `fist_var` to `right_click`. No pkl is loaded by the tester for `--hand7`.

### 3.5 Roadblocks, Edge Cases & Mitigations (Verified Findings Only)

| Severity | Location | Verified Finding / Mitigation |
|---|---|---|
| **P1** | `export_hand7_dll.py`, `hand7_dll_model.hpp`, `hand7_mapping.py` | **scikit-learn float32 rounding parity issue:** sklearn casts inputs to float32 internally; unpatched TL2cgen DLL compares float64. Fixed by inserting a float32 rounding loop at the top of each generated `predict_unitN` (8 units). Parity restored to `4.44e-16` / `4300/4300`. |
| **P1** | Any `ctypes` caller | **Fresh output buffer per call mandatory:** reusing one `double[7]` output buffer across calls accumulates values (produced a false `0.0125` error during earlier testing). Verified in test harness; not a DLL defect. |
| **P1** | `core_engine/generated/hand_forest/header.h`, `forest_shim.c` | Old static forest has `MAX_N_CLASS 3` and float32 inputs. The new 7-class path therefore **loads the standalone DLL** (six TL2cgen symbols) rather than compiling a second static forest; existing 3-class self-test (`6000/6000`) and CI stay unchanged. |
| **P2** | `assets/hand7/model_s5.pkl`, `model_c10.pkl` | Pickle load requires **scikit-learn 1.6.1** (training version). **No runtime path in `--hand7` loads a pkl** (`Hand7DllModel` loads the DLL only); pkls are used by offline parity scripts/tests, which skip when sklearn is absent or version != 1.6.1. |
| **P2** | PE dependencies / CRT | S5 and C10_f32round are x64, `KERNEL32.dll` only (static CRT `/MT`, zero extra redistributables). Combined DLL is x64 but requires `python313.dll` + MSVC/UCRT runtime. Unsigned-DLL first-launch Defender/SmartScreen scan duration: **not verified**. |
| **P2** | `assets/hand7/SHA256SUMS.txt` | Binary-only sums (3 committed + 2 labelled release-only) so Windows `core.autocrlf=true` CRLF checkout cannot break verification. Release `SHA256SUMS.txt` additionally lists `model_c10.pkl`, which is in git, **not** attached to the release. |
| ~~P2~~ | `assets/hand7/evidence/comparison_report.json` | **Fixed** (`8f4c07d`): the 3 local absolute path strings are now repo-relative descriptions; data otherwise unchanged. |
| **P2** | Combined prototype | Always flips input frame, returns mirrored pointer coordinates, `num_hands=2` handedness labels; no two-hand camera/role validation beyond offline tests. ID 1 semantic change: old 3-class `Pinch` -> new 7-class `palm` (handled by `hand7_mapping.py`). |
| **P2** | Model weaknesses | `two_up -> peace` `39.84%` FGR and `mute` `9.11%` FGR on TEST; `like` recall `0.7456`; relaxed-hand false triggers governed by threshold/debounce. |

### 3.6 Open Decisions for Haitham

1. Whether to map palm/dislike/like/peace/one to OS actions later (requires OS state-count, config, UI and test changes in Â§3.3).
2. Confirm host threshold `0.80` and debounce `N=5` for `--hand7` (configurable; `0.75` is S5's VAL-selected value).
3. Whether to ship optional C10 / combined release DLLs in the final `.exe` package. Live evidence favours **C10** for accuracy; **S5** (in git) is fine for fist-only use and wins on size/speed. Do **not** ship the combined DLL (it needs `python313.dll`, incompatible with the embedded `python311.dll`).
4. Governance choice A/B/C (Section 4.5).

### 3.7 Review Follow-Up (PR #24 comment, 2026-12-22)

| Review item | Status | Where |
|---|---|---|
| #1 phantom Fist after loss | **Fixed**: `IHandModel::reset()`, called on Lost in `HandNative`; `Hand7DllModel::reset()`; Python resets the debounce and votes on `STATUS_LOST`. Short dropout (HELD, <= 6 misses) deliberately does **not** reset. | `d7cc9f5`, `62921f8`; tests `t_hand7_policy`, `test_reset_after_loss_clears_fist`, `test_short_dropout_keeps_stable_fist` |
| #2 0.55 gate overriding a debounced state | **Fixed**: `IHandModel::self_gating()` (true for hand7) bypasses the 0.55 gate, and C++ now matches Python (which never applied it in `use_hand7`). | `d7cc9f5`; test `t_hand7_self_gating_gate_and_reset` |
| #3 triple latency stack | **Hand stage fixed**: the extra 5-frame majority vote is skipped for self-gating models in both paths, `N=5` kept. Before/after: `942 -> 740 ms` (C10), `997 -> 790 ms` (S5), recall unchanged. Lower `N` evaluated but left to the owner. The `fist_onset_seconds` part is Haitham's. | `d7cc9f5`, `62921f8` |
| #4 loader hygiene (C++) | **Fixed**: `--hand7-dll` rejects a missing/empty/`-`-prefixed argument; `FreeLibrary` on every validation failure; `NOMINMAX`; `name()` shows the loaded filename; `--check` logs the raw class and says one probe cannot show a debounced class. | `f15df44` |
| #5 Python loader | **Fixed**: `ctypes.CDLL`; ABI check (24/1/7, float64/float64); NaN/Inf guards on inputs and outputs; the legacy pkl is not loaded when `use_hand7=True` (old path unchanged when off). | `62921f8` |
| #6 docs/packaging | **This document**: stale statements removed; verification log committed sanitized; combined DLL limitations documented; PR title updated. | docs commit |

---

## 4. Packaging, Runtime Layout & Verification

### 4.1 Required Runtime Layout Next to `core_engine.exe`

```text
<AppRoot>/
|-- core_engine.exe
|-- python311.dll / opencv_*.dll / vcpkg runtime DLLs
|-- assets/
|   |-- face_landmarker.task, hand_landmarker.task, hand_gesture_rf.pkl   [existing]
|   `-- hand7/
|       |-- hand_gesture_7class_s5.dll      # [REQUIRED for --hand7] 34,679,808 B, KERNEL32 only
|       |-- model_s5.pkl                    # [OPTIONAL offline parity only] 6,199,237 B
|       |-- model_c10.pkl                   # [OPTIONAL offline/rebuild only] 10,611,302 B
|       `-- (hand_gesture_7class_c10.dll, hand_combined_tracker.dll downloaded here only if used)
`-- ai_pipeline/ (bridge, gaze_intent, hand_kinematics/hand7 via --ai-root)
```
Only `hand_gesture_7class_s5.dll` is needed at runtime by `--hand7`; `--hand7-dll FILE` can point at the optional C10 release DLL. The combined DLL is not used by `core_engine.exe` or CI.

### 4.2 Release Asset Download & Verify Commands

```powershell
gh release download hand7-assets-v1 --repo ahmedkamel382/HandEye_ARVR_Tracker --dir .\assets\hand7
Get-Content .\assets\hand7\SHA256SUMS.txt | Where-Object { $_ -and -not $_.StartsWith('#') } | ForEach-Object {
  $h, $name = $_ -split '  ', 2
  $actual = (Get-FileHash (Join-Path '.\assets\hand7' $name) -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($actual -ne $h) { throw "SHA256 mismatch: $name" }
  "OK $name"
}
```
`model_c10.pkl` is in git (`assets/hand7/model_c10.pkl`), not a release attachment, even though the release `SHA256SUMS.txt` lists it; verify it from the checkout.

### 4.3 Rebuild From Source (versions pinned in `venv_kaggle_freeze.txt`)

1. Extraction: `python ai_pipeline/hand_kinematics/hand7/extract_hand7_features.py --zip500 <ZIP> --cls150 <ROOT>` (requires local HaGRID ZIPs; output CSV not committed).
2. Training / A/B: `kaggle_train_hand7.py` (`subject_split`, Model B balancing), `compare_models_hand7.py`, `size_sweep_hand7.py` + `size_sweep_extra_hand7.py` (all CLI `--csv`/`--summary`/`--model-b`/`--out`).
3. Export S5 (or C10): `python ai_pipeline/hand_kinematics/hand7/export_hand7_dll.py --model assets/hand7/model_s5.pkl --out <dir> --vectors 4300 --json <report.json>` (needs MSVC + treelite 4.7.2 + tl2cgen 1.0.0 + sklearn 1.6.1).
4. Parity: compare class agreement and max probability difference vs the shipped DLL; re-export may not be byte-identical (compiler/version differences), parity must hold.
5. Combined prototype (opt-in only): supply C10_f32round generated C with the one-line `header.h` `dllexport` patch via `-DHAND_COMBINED_FOREST_DIR`, per `ai_pipeline/hand_kinematics/combined/README.md`.

### 4.4 Verification Commands & Results

Every non-camera command below was run in a **fresh shallow clone of `origin/feature/hand7-gesture-model`** outside the repo (`hand7_audit_clone_v4`, head `c2df640`, `core.autocrlf=true`) and recorded in `assets/hand7/evidence/verification_log.md`:

```powershell
.\.venv\Scripts\python.exe -m compileall -q ai_pipeline core_engine/tests core_engine/tools core_engine/os_integration/tester dsp_filter/evaluation
.\.venv\Scripts\python.exe -m pytest -q ai_pipeline/hand_kinematics/hand7/tests ai_pipeline/hand_kinematics/combined/tests
.\.venv\Scripts\python.exe ai_pipeline/hand_kinematics/hand7/smoke_dll_compare_hand7.py --dll assets/hand7/hand_gesture_7class_s5.dll --model assets/hand7/model_s5.pkl --n 1000
# release download + SHA256SUMS check (4.2), then:
cmake -B build -G "Visual Studio 18 2026" -A x64 -DCMAKE_TOOLCHAIN_FILE="$env:VCPKG_INSTALLATION_ROOT\scripts\buildsystems\vcpkg.cmake" -DVCPKG_TARGET_TRIPLET=x64-windows -DPython3_EXECUTABLE="$PWD\.venv\Scripts\python.exe"
cmake --build build --config Release --parallel
.\build\Release\core_engine.exe --check --hand7 --ai-root "$PWD\ai_pipeline" --gaze-models "$PWD\ai_pipeline\gaze_intent\models" --video <synthetic-2-frame.avi>
ctest --test-dir build -C Release --output-on-failure -R "core_unit_tests|os_integration_tests|core_e2e"
```
Result: **all pass** (`24 passed, 1 skipped` pytest; `smoke_dll_compare` now `SMOKE OK` with `max_abs_prob_diff=2.22e-16`, `1000/1000` class matches; preflight `ALL CHECKS PASSED`; ctest `3/3`). Camera commands were **not run**:
```powershell
.\.venv\Scripts\python.exe ai_pipeline/hand_kinematics/hand7/live_test_hand7.py --model assets/hand7/model_s5.pkl --dll assets/hand7/hand_gesture_7class_s5.dll --compare --summary assets/hand7/threshold_summary.json --threshold 0.80 --guided
.\.venv\Scripts\python.exe ai_pipeline/hand_kinematics/hand7/analyze_live_hand7.py --csv <live-csv>
```

### 4.5 Governance Check (Options for the Project Owner and Haitham)

**Standing locks copied verbatim from `ai_pipeline/gaze_intent/E3_GAZE_AND_WINK_EXE_HANDOFF_FOR_HAITHAM.md` (lines 485-492):**
- `Final Engineer 5 Item 3` = **`PENDING`**
- `FAST V2 Revision 03` = **`UNPUBLISHED`**
- `--process-all` = **`UNSIGNED`**
- `scored_responsiveness_authorized` = **`false`**
- `No Trial 10`
- Locked Engineer 4 1-Euro DSP parameters: Hand `(1.2, 4.0, 1.0)`, Gaze `(0.8, 6.0, 1.5)`
- Formal gaze responsiveness: **`NOT ESTABLISHED - documented project-scope limitation`**

**From `evaluation/engineer4/offline_readiness/ENGINEER4_COMPLETE_CONTRIBUTION_INDEX.md:46`:** `Governance State: Engineer 5 Item 3 = PENDING | Revision 03 = UNPUBLISHED | process-all = UNSIGNED | scored_responsiveness_authorized = false | No Trial 10 | No production C++ or DSP parameter modifications.`

The base repo thus documents a **"No production C++ or DSP parameter modifications"** posture and an "Official Frozen R1 `core_engine` Baseline" (`b12e9184`, tree `965dc0eeâ€¦`). PR #24 modifies `core_engine/src/main.cpp` (+11) and adds `core_engine/include/hand7_dll_model.hpp` (+165). It does not touch `.github/`, `CMakeLists.txt`, `vcpkg.json`, `core_engine/os_integration/`, `dsp_filter/`, `evaluation/engineer4/`, and leaves the locked DSP parameters untouched. **Approval is needed before merging.** Three options (not chosen here):

| Option | Files kept / moved / dropped | What is lost | Must be re-tested |
|---|---|---|---|
| **(A) Approve PR #24 as is** | All 74 changed files; C++ limited to `main.cpp` flags (+11) and new `hand7_dll_model.hpp` (+165); opt-in, default OFF | Nothing | Full CI (both jobs), `ctest` 3/3, `--check --hand7` preflight, guided live `--hand7` with the OS stack, 3-class revert |
| **(B) Split the C++ out** | This PR keeps assets, `hand7/` scripts, docs, tests, and the Python switch (`hand_tracker.py` `use_hand7`); `core_engine/src/main.cpp` and `core_engine/include/hand7_dll_model.hpp` move to a separate follow-up PR awaiting approval | The native `core_engine.exe --hand7` flag and preflight until the follow-up merges; the Python `use_hand7` path remains | Python tests + CI now; the C++ PR re-runs build/ctest/preflight/live |
| **(C) Python-only integration** | Drop both C++ files entirely; keep `hand_tracker.py`, `hand7_mapping.py`, assets, scripts, docs | No `--hand7` CLI in `core_engine.exe`, no native preflight, OS integration only sees the existing 0/1/2 states via the Python bridge | Python suite + CI; no C++ changes |

**Commit grouping if the C++ is later split out (Option B):** C++ commits are `b1de029` (`--hand7` backend + `main.cpp` flags), `d7cc9f5` (policy reset/self-gating/no extra vote) and `f15df44` (`--hand7-dll` validation + `--check` logging). Python-only commits are `62921f8` (and the earlier mapping/tests commits); docs are this commit and `e984970`.

### 4.6 Known Limitations & Follow-ups

- Combined prototype policy alignment (threshold `0.80`, palm/fist-only mapping, optional S5 forest) is a planned follow-up PR (C++ change plus new DLL).
- Dual-hand role assignment and handedness-based tracking/gesture split exist only in the combined prototype (offline tested; no recorded analysis).
- Sanitize the 3 remaining path strings in `assets/hand7/evidence/comparison_report.json` in a follow-up.

---

## Appendix A: PR #24 `git diff --stat origin/first-full-working-demo...HEAD`

```text
74 files changed, 42085 insertions(+), 3 deletions(-)
```
(Files: `.gitignore`, `HAND7_INTEGRATION.md`, `SETUP_AND_RUN_GUIDE.md`, `ai_pipeline/hand_kinematics/combined/**` (14 files), `ai_pipeline/hand_kinematics/hand7/**` (20 files), `ai_pipeline/hand_kinematics/hand_tracker.py`, `assets/hand7/**` (36 files incl. `evidence/live/`), `core_engine/include/hand7_dll_model.hpp`, `core_engine/src/main.cpp`.)
