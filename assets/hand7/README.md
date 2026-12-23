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
- `evidence/` — raw reproducibility JSONs: `size_sweep_results.json`,
  `c10_report.json`, `comparison_report.json`, `training_summary.json`.
- `evidence/live/` — sanitized recorded-run evidence (C10 and S5 analyses, DLL
  compare logs, combined-run summary); see `evidence/live/README.md` for what
  each file is and its limits (one user, one webcam).
- `SHA256SUMS.txt` — SHA-256 of **binary artifacts only** (3 committed binaries
  plus a separate labelled section for the 2 release-only DLLs). Text files are
  intentionally excluded so CRLF conversion on Windows clones cannot break checks.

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
# Check every non-comment line of assets/hand7/SHA256SUMS.txt against files in .\assets\hand7
Get-Content .\assets\hand7\SHA256SUMS.txt | Where-Object { $_ -and -not $_.StartsWith('#') } | ForEach-Object {
  $h, $name = $_ -split '  ', 2
  $actual = (Get-FileHash (Join-Path '.\assets\hand7' $name) -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($actual -ne $h) { throw "SHA256 mismatch: $name" }
  "OK $name"
}
```

Note: `model_c10.pkl` is **in git** (`assets/hand7/model_c10.pkl`), not a release
attachment, even though the release's `SHA256SUMS.txt` lists it; verify it from
the checkout. `SHA256SUMS.txt` in the repo contains binary hashes only (no CRLF
sensitivity). **Which DLL does which code path need:**
`core_engine.exe --hand7` and `HandTracker(use_hand7=True)` use the **committed**
`hand_gesture_7class_s5.dll`; `--hand7-dll FILE` can point at the optional C10
release DLL. The combined DLL is only for the standalone combined prototype.
**Neither release DLL is required by CI or by the main build.**

Rebuild from committed sources/pkls:
- C10 DLL: `python ai_pipeline/hand_kinematics/hand7/export_hand7_dll.py --model assets/hand7/model_c10.pkl --out <dir>` (produces the same f32-rounded C10 forest; toolchain differences may prevent byte-identical output, parity holds).
- Combined DLL: generate C for `model_c10.pkl`, apply the float32 rounding patch, then configure `ai_pipeline/hand_kinematics/combined/CMakeLists.txt` with `-DHAND_COMBINED_FOREST_DIR=<generated-C-dir>` (see `ai_pipeline/hand_kinematics/combined/README.md`).

## Class IDs

`0=no_gesture`, `1=palm`, `2=fist`, `3=dislike`, `4=like`, `5=peace`, `6=one`.

All seven classes stay recognized — **no class is merged or dropped**. The DLL
returns the raw 7-class probabilities `p0..p6`; the `--hand7` host policy is
argmax + rejection threshold **0.80** (configurable; 0.75 was the S5
VAL-selected value) + debounce **N=5**. Mapping to legacy OS states: **only
fist (2) → legacy Fist trigger**; every other class, including **palm (1)**,
dislike (3), like (4), peace (5) and one (6), is recognized but maps to legacy
Neutral (no OS action yet). The old **Pinch click/drag** behavior does not exist
in the 7-class path; it remains available in the unchanged old 3-class path.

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
matches. Recorded S5 compare runs are analyzed offline in
`assets/hand7/evidence/live/` (13 runs; at 0.80 S5 recall `0.9197` vs C10
`0.9783`, so C10 was better live in every cut; S5 is fine for fist-only use).

C10 (measured once offline @0.75): macro-F1 0.8683, folded false-gesture rate
4.65%, real no_gesture FGR 2.53%, target macro-recall 79.91%. C10 **was validated
live with the DLL** using the guided test (recorded and analyzed); host threshold
0.80 + debounce N=5 came from that live analysis.

The combined prototype (`hand_combined_tracker.dll`) was run live 35 times by the
author (2026-12-18 → 2026-12-21, ~12k frames); its frame-count summary (no ground
truth) is in `evidence/live/combined_runs_summary.json`. See
`ai_pipeline/hand_kinematics/combined/README.md`.

## Size-sweep evidence note

The `estimated MB` columns in `evidence/size_sweep_results.json` (and in the
sweep scripts' historical output) used **124 bytes per node**, which was **wrong**.
The measured ratio on exported DLLs is about **235 bytes per node** (C10: 292,280
nodes → 65.5 MiB; S5: 147,152 nodes → 33.1 MiB). The measured DLL sizes in this
README are authoritative.
