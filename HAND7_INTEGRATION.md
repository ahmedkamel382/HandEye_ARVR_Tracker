# 7-class hand gesture model (S5) integration

## Dataset attribution and license

The model was trained on 24 world-landmark features extracted from the **HaGRID**
hand-gesture dataset (plus no-gesture detection samples). HaGRID is governed by
its own license terms; **users should check its license terms** before
redistributing or using the dataset or derived model artifacts.

## What is added

- `assets/hand7/hand_gesture_7class_s5.dll` — Windows x64 standalone TL2cgen DLL
  (34,679,808 bytes, KERNEL32-only), compiled from the S5 forest with the
  float32-input-rounding fix.
- `assets/hand7/model_s5.pkl` — scikit-learn 1.6.1 bundle (60 trees, depth 14,
  `min_samples_leaf=20`, `max_features='sqrt'`, `random_state=42`).
- `assets/hand7/` parity, threshold and validation reports + `SHA256SUMS.txt`.
- `ai_pipeline/hand_kinematics/hand7/` reproduction scripts, `hand7_mapping.py`,
  `s5_train_config.json`, and `tests/`.
- `core_engine/include/hand7_dll_model.hpp` — opt-in native DLL adapter.
- `assets/hand7/model_c10.pkl` and `c10_parity_report.json` — C10 model and parity.
- `ai_pipeline/hand_kinematics/combined/` — opt-in combined gesture+tracking prototype (source only).

## Optional release assets (not in git)

The two >50 MB DLLs are pre-release assets at
`https://github.com/ahmedkamel382/HandEye_ARVR_Tracker/releases/tag/hand7-assets-v1`:

- `hand_gesture_7class_c10.dll` — 68,670,976 B, SHA-256
  `155fd14d81ab2d539f08e021b0f0744228350acd4f24ec3e6bf08d9bf9c833d9`;
  f32-rounded build equivalent to the original C10 DLL
  (`39295063dc3e727c8250d87519da1a7303fbf5c0b816621fba9b59ec1abaa542`),
  4300/4300 class agreement, 0.0 max probability difference.
- `hand_combined_tracker.dll` — 68,659,200 B, SHA-256
  `5cf6b011d56028109eba65d11e294a90e7ab757f4eecc4293585e3932fc52508`;
  combined prototype embedding the same C10_f32round forest.

Download and verify:

```powershell
gh release download hand7-assets-v1 --repo ahmedkamel382/HandEye_ARVR_Tracker --dir .\assets\hand7
Get-FileHash .\assets\hand7\hand_gesture_7class_c10.dll -Algorithm SHA256
Get-FileHash .\assets\hand7\hand_combined_tracker.dll -Algorithm SHA256
```

**Which code path needs which DLL:** `core_engine.exe --hand7` and
`HandTracker(use_hand7=True)` use the **committed**
`assets/hand7/hand_gesture_7class_s5.dll`; `--hand7-dll FILE` can point at the
optional C10 release DLL. The combined DLL is only for the standalone combined
prototype. **Neither release DLL is needed by CI or the main build**, and tests
skip when they are absent. Rebuild instructions are in `assets/hand7/README.md`
and `ai_pipeline/hand_kinematics/combined/README.md`.

## Class IDs and host policy

`0=no_gesture`, `1=palm`, `2=fist`, `3=dislike`, `4=like`, `5=peace`, `6=one`.

- **No class is merged or dropped.** Predictions are the raw 7-class
  probabilities `p0..p6`: argmax + rejection threshold **0.80** (configurable;
  0.75 was the S5 VAL-selected value) + debounce **N=5**, all on the host
  (`hand7_mapping.py` / `hand7_dll_model.hpp`).
- **Only class 2 (fist) is mapped to an OS trigger** (legacy `Fist`, state 2).
- Every other class, including **palm (1)** and dislike/like/peace/one (3–6),
  stays recognized (available for logging/UI via `last_hand7_class` /
  `Hand7DllModel::lastRawClass()`) but maps to legacy Neutral (0, no OS action
  yet).
- The old **Pinch click/drag** behavior is removed in the 7-class path; it
  remains in the old 3-class path behind the switch.

### `--hand7` vs combined prototype

Both paths use the same raw 7-class probabilities, 24 features, class IDs and
the six TL2cgen gesture symbols; both return palm as a class (no palm merge).

| | `--hand7` (production opt-in) | Combined prototype (`hand_combined_tracker.dll`) |
|---|---|---|
| Embedded forest | S5_f32round (60 trees) | C10_f32round (80 trees) |
| Threshold | **0.80** host default (configurable) | **0.75** default **inside the DLL** (config field) |
| Debounce N=5 | host (`hand7_mapping.py` / `hand7_dll_model.hpp`) | inside the combined DLL |
| Returned label | only fist reaches legacy OS state; all others → Neutral | `gesture_label` = any class 1–6 above threshold, `-1` = NO HAND |
| Palm | recognized as class 1, mapped to Neutral | recognized as class 1 (`gesture_label` can be 1) |

**Integrators must not assume fist-only behavior from the combined DLL.**
Aligning the combined DLL's threshold and label policy with `--hand7` is a
planned follow-up PR (C++ change plus new DLL); this PR does not change combined
C++ or rebuild/release any DLL.

## 24-feature contract (unchanged order)

`ang_thumb_cmc`, `ang_thumb_mcp`, `ang_thumb_ip`, `ang_index_mcp`,
`ang_index_pip`, `ang_index_dip`, `ang_middle_mcp`, `ang_middle_pip`,
`ang_middle_dip`, `ang_ring_mcp`, `ang_ring_pip`, `ang_ring_dip`,
`ang_pinky_mcp`, `ang_pinky_pip`, `ang_pinky_dip`, `thumb_to_index_tip`,
`thumb_to_middle_tip`, `thumb_to_ring_tip`, `thumb_to_pinky_tip`,
`wrist_to_thumb_tip`, `wrist_to_index_tip`, `wrist_to_middle_tip`,
`wrist_to_ring_tip`, `wrist_to_pinky_tip`.

Computed from 21 MediaPipe **world** landmarks (metric 3D), with all distances
normalised by the 3D palm size (wrist → middle MCP). The DLL takes float64
inputs, rounds each feature to float32 internally to match scikit-learn, and
returns 7 float64 probabilities only.

## Enabling / rolling back

- Native: `core_engine.exe --hand7 [--hand7-dll FILE.dll]`.
- Python: `HandTracker(use_hand7=True)`.
- Rollback: omit `--hand7` / `use_hand7`; the existing 3-class
  `assets/hand_gesture_rf.pkl` and compiled `hand_forest` path is unchanged,
  including the old Pinch → left-click trigger. The 7-class path does **not**
  provide a pinch trigger because the old Pinch behavior was removed, not palm.

## Validation status

- **C10 was validated live with the DLL** using the guided test (recorded and
  analyzed); practical live guidance from that analysis was threshold 0.80 +
  debounce N=5.
- **S5 was tried live manually with no noticeable difference from C10.** Its
  recorded compare runs are now analyzed offline in
  `assets/hand7/evidence/live/` (13 runs): at 0.80 S5 recall is `0.9197`
  (sd `0.1313`) vs C10 `0.9783`, so **C10 was better live in every cut**. S5 is
  fine for fist-only use.
- S5 test metrics are measured **once offline** at the VAL-selected threshold
  0.75: macro-F1 **0.8618**, folded false-gesture rate **4.52%**, real
  no_gesture FGR **2.51%**, target macro-recall **78.75%**.
- DLL/sklearn parity on 4,300 vectors: max error 4.44e-16, 4300/4300 class
  agreement.
- Combined prototype: **run live 35 times by the author** (2026-12-18 to
  2026-12-21, ~12k recorded frames), **no recorded analysis committed**;
  offline ABI/parity/routing tests only.

## Follow-up

Aligning the combined prototype's threshold/label policy with `--hand7` (C++
change plus a new DLL) is planned for a separate PR.
