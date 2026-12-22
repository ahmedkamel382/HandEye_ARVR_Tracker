# 7-class hand gesture models (S5 and C10)

## Dataset attribution and license

This model was trained on features extracted from the **HaGRID** hand-gesture
dataset (and the accompanying no-gesture detection samples). HaGRID is subject
to its own license terms; **users must review and comply with the HaGRID license
before redistributing or using the dataset or derived artifacts commercially.**

## Files

- `hand_gesture_7class_s5.dll` — Windows x64 standalone TL2cgen DLL (33.1 MiB).
  Imports `KERNEL32.dll` only.
- `model_s5.pkl` — scikit-learn 1.6.1 RandomForest bundle (60 trees, depth 14,
  `min_samples_leaf=20`, `max_features='sqrt'`, `random_state=42`).
- `model_c10.pkl` — scikit-learn 1.6.1 RandomForest bundle for C10 (80 trees,
  depth 14, `min_samples_leaf=10`, `max_features='sqrt'`, `random_state=42`).
- `c10_parity_report.json` — parity of the f32-rounded C10 DLL vs sklearn and the
  original C10 DLL.
- `parity_report.json`, `val_test_metrics.json`, `threshold_table.md`,
  `threshold_summary.json` — offline parity and metrics for S5.
- `SHA256SUMS.txt` — SHA-256 of the files committed in this folder.

## Release assets (NOT in git)

The two >50 MB DLLs are published as **pre-release assets** at
`https://github.com/ahmedkamel382/HandEye_ARVR_Tracker/releases/tag/hand7-assets-v1`:

| Asset | Size | SHA-256 | Notes |
|---|---:|---|---|
| `hand_gesture_7class_c10.dll` | 68,670,976 B | `155fd14d81ab2d539f08e021b0f0744228350acd4f24ec3e6bf08d9bf9c833d9` | f32-rounded build equivalent to the original C10 DLL (original SHA-256 `39295063dc3e727c8250d87519da1a7303fbf5c0b816621fba9b59ec1abaa542`); 4300/4300 class agreement, 0.0 max probability difference vs original |
| `hand_combined_tracker.dll` | 68,659,200 B | `5cf6b011d56028109eba65d11e294a90e7ab757f4eecc4293585e3932fc52508` | opt-in combined gesture + index-tracking prototype; embeds the **same C10_f32round forest** (4300/4300 vs `model_c10.pkl`, max error 5.55e-16); source in `ai_pipeline/hand_kinematics/combined/` |

Download and verify (PowerShell, from the repo root):

```powershell
gh release download hand7-assets-v1 --repo ahmedkamel382/HandEye_ARVR_Tracker --dir .\assets\hand7
Get-FileHash .\assets\hand7\hand_gesture_7class_c10.dll -Algorithm SHA256
Get-FileHash .\assets\hand7\hand_combined_tracker.dll -Algorithm SHA256
```

Compare against `SHA256SUMS.txt` in the release. **Which DLL does which code path need:**
`core_engine.exe --hand7` and `HandTracker(use_hand7=True)` use the **committed**
`hand_gesture_7class_s5.dll`; `--hand7-dll FILE` can point at the optional C10
release DLL. The combined DLL is only for the standalone combined prototype.
**Neither release DLL is required by CI or by the main build.**

Rebuild from committed sources/pkls:
- C10 DLL: `python ai_pipeline/hand_kinematics/hand7/export_hand7_dll.py --model assets/hand7/model_c10.pkl --out <dir>` (produces the same f32-rounded C10 forest; toolchain differences may prevent byte-identical output, parity holds).
- Combined DLL: generate C for `model_c10.pkl`, apply the float32 rounding patch, then configure `ai_pipeline/hand_kinematics/combined/CMakeLists.txt` with `-DHAND_COMBINED_FOREST_DIR=<generated-C-dir>` (see `ai_pipeline/hand_kinematics/combined/README.md`).

## Class IDs

`0=no_gesture`, `1=palm`, `2=fist`, `3=dislike`, `4=like`, `5=peace`, `6=one`.

The host merges class 1 (palm) into no_gesture before the threshold, so the
effective decisions are no_gesture and fist. Classes 3–6 are recognised but are
intentionally **not mapped to any action yet**.

## Input / output contract

24 float64 features in `hand_features.FEATURE_NAMES` order (15 joint angles in
degrees, 4 thumb-to-finger-tip distances, 5 wrist-to-finger-tip distances;
distances normalised by the 3D palm size). The DLL returns 7 probabilities only.
It receives float64 inputs but rounds each feature to float32 internally before
tree traversal to match scikit-learn's internal cast. The exported C API is the
same six TL2cgen symbols as the earlier gesture DLLs.

The rejection threshold and debounce are host-side: 0.75 is the S5 VAL-selected
value; 0.80 + debounce N=5 comes from the C10 live analysis and is configurable.

## Validation status

Offline: VAL macro-F1 0.8739 @0.75; TEST (measured once) macro-F1 0.8618 @0.75,
folded false-gesture rate 4.52%, real no_gesture FGR 2.51%, target macro-recall
78.75%. DLL/sklearn parity on 4,300 vectors: max error 4.44e-16, 4300/4300 class
matches. No recorded/analyzed live webcam run exists for S5.

C10 (measured once offline @0.75): macro-F1 0.8683, folded false-gesture rate
4.65%, real no_gesture FGR 2.53%, target macro-recall 79.91%. C10 **was validated
live with the DLL** using the guided test (recorded and analyzed); host threshold
0.80 + debounce N=5 came from that live analysis.
