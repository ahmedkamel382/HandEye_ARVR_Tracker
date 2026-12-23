# Live-validation evidence (recorded webcam runs)

All numbers here come from recorded runs on **one user, one webcam**, on
**2026-12-18 to 2026-12-21** (plus the earlier C10/S5 compare sessions on
2026-12-09, 2026-12-15 to 2026-12-17 noted in the file names). This is a
practical check, not a statistical benchmark.

Files are sanitized: source CSV names only, no local paths, no usernames, no
camera names.

| File pattern | Count | What it is | How it was produced | Limits |
|---|---:|---|---|---|
| `c10_guided_<stamp>_analysis.json` | 7 | Threshold sweep, per-gesture recall, false-gesture rate and debounce simulation for recorded **C10** guided runs through the DLL | `analyze_live_hand7.py <guided CSV> --out ...`, then the `csv` field reduced to the file name | Ground truth is the guided protocol's step labels only; one subject; includes no-hand frames |
| `s5_<stamp>_analysis.json` | 13 | Same analysis for the **S5** DLL-vs-pkl compare logs | Same command on the `s5_f32round_guided_compare_*.csv` logs | No recorded/analyzed S5 live report existed before this evidence; it is derived from the recorded CSVs now |
| `dll_compare_<stamp>.json` | 2 | DLL-vs-pkl agreement of a guided run: `max_abs_prob_diff`, `class_mismatches`, frame count, threshold | Copied from the recorded `guided_*.json` logs; local paths replaced by asset names | Only two runs; probabilities agree, no accuracy claim |
| `combined_runs_summary.json` | 1 | Per-run frame counts, `gesture_valid`/`pointer_valid` rates, predicted-label and hand-role counts for **35 combined-prototype runs (12,281 frames)** | `summarize_combined_runs.py --dir <CSVs> --out ...` | The combined CSVs have **no ground-truth column**, so only frame counts and detection rates are reported (no accuracy) |

## What the data does and does not support

- Supported: the DLL reproduces the pkl (max probability difference at machine epsilon, zero class mismatches in the compare runs), detection rates and threshold/debounce trade-offs on this setup.
- Not supported: accuracy on new users, cameras, lighting or the 12 folded unknown gestures; no claim that S5 was validated live with a recorded analysis before this folder.
- The C10 metrics in the handoff report are averaged from these `c10_*.json` files; the S5 compare-log summaries come from the `s5_*.json` files.
