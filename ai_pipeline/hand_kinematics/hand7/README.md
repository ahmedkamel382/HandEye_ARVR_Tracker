# Hand7 training, export and live-test tools

These scripts reproduce the 7-class S5 model and its DLL under
`assets/hand7/`. Run them from the repository root with an environment providing
the dependencies listed in `venv_kaggle_freeze.txt` (scikit-learn 1.6.1 for
exact parity). Heavy imports are lazy inside `main()`.

| Script | Purpose |
|---|---|
| `extract_hand7_features.py` | Stream HaGRID ZIPs and extract the 24 world-landmark features. Requires `--zip500` and/or `--cls150` arguments (no baked-in local paths). |
| `kaggle_train_hand7.py` | Subject-split training, Model A/B comparison and threshold sweep. |
| `s5_train_config.json` | Exact chosen S5 forest hyperparameters and split/balancing reference. |
| `compare_models_hand7.py` | Fair A/B comparison on the same held-out users. |
| `final_c10_hand7.py` | C10 reference training/evaluation (larger fallback, not shipped). |
| `export_hand7_dll.py` | Re-export `model_s5.pkl` with the float32-input-rounding fix and check parity against sklearn and the shipped DLL. |
| `hand7_mapping.py` | Pure-Python host policy: raw 7-class probabilities, threshold, debounce, legacy-state mapping (no palm merge). |
| `live_test_hand7.py`, `analyze_live_hand7.py`, `smoke_dll_compare_hand7.py` | Guided webcam preview, offline CSV analysis and non-camera DLL smoke test. |
| `size_sweep_hand7.py`, `size_sweep_extra_hand7.py` | Model B size sweep (C1–C8, C9–C15) on the fair VAL set; CLI `--csv/--summary/--model-b/--out`. |
| `summarize_combined_runs.py` | Frame counts and detection rates for recorded combined-prototype CSVs (no ground truth). |
| `tests/` | Offline pytest tests (mapping, DLL loader, parity with sklearn guard, every script answers `--help`). |

Run the tests from the repository root (they skip when sklearn is missing or is
not 1.6.1):

```powershell
python -m pytest ai_pipeline/hand_kinematics/hand7/tests -q
```

Example re-export and parity check (outputs to a temporary folder):

```powershell
python ai_pipeline/hand_kinematics/hand7/export_hand7_dll.py \
  --model assets/hand7/model_s5.pkl --out <temp-folder> --json <report.json>
```

No personal paths, usernames or credentials are stored in these scripts.
