# 7-class hand gesture model (S5)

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
- `parity_report.json`, `val_test_metrics.json`, `threshold_table.md`,
  `threshold_summary.json` — offline parity and metrics.
- `SHA256SUMS.txt` — SHA-256 of the artifacts.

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
