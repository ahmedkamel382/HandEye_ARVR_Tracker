"""Targeted second sweep for sub-30 MB Model B variants (no export, no test).

Run size_sweep_hand7.py first. Heavy imports are lazy in main() so this module
is CI-safe to import.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HAND7_DIR = Path(__file__).resolve().parent
REPO_ROOT = HAND7_DIR.parents[2]
EVIDENCE_DIR = REPO_ROOT / "assets" / "hand7" / "evidence"
if str(HAND7_DIR) not in sys.path:
    sys.path.insert(0, str(HAND7_DIR))

EXTRA = [
    ("C9", 100, 13, 10, None),
    ("C10", 80, 14, 10, None),
    ("C11", 100, 14, 15, None),
    ("C12", 100, 14, 20, None),
    ("C13", 100, 12, 10, None),
    ("C14", 120, 14, 20, None),
    ("C15", 100, 12, 10, 1024),
]

pd = None
RandomForestClassifier = None
K = None
C = None
S = None


def main() -> int:
    global pd, RandomForestClassifier, K, C, S
    import pandas as pd
    from sklearn.ensemble import RandomForestClassifier
    import kaggle_train_hand7 as K
    import compare_models_hand7 as C
    import size_sweep_hand7 as S

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", type=Path, default=HAND7_DIR / "hand7_features.csv")
    p.add_argument("--summary", type=Path, default=EVIDENCE_DIR / "training_summary.json")
    p.add_argument("--sweep", type=Path, default=EVIDENCE_DIR / "size_sweep_results.json")
    args = p.parse_args()

    summary = json.loads(args.summary.read_text(encoding="utf-8"))
    cw = summary["models"]["B"]["params"]["class_weight"]
    mf = summary["models"]["B"]["params"]["max_features"]
    raw = pd.read_csv(args.csv)
    raw["Label"] = C.truth_ids(raw)
    split = K.subject_split(raw[raw["true_class"].isin(K.TARGET_LABELS + K.NON_TARGET)].copy())
    val = C.eval_frame(raw, split["val"], balanced=False)
    y = val["Label"].values
    data = K.build_dataset(raw, "B")
    train = data[data["Session"].isin(split["train"])]
    Xtr, ytr = train[K.FEATURE_NAMES].values, train["Label"].values

    path = args.sweep
    report = json.loads(path.read_text(encoding="utf-8"))
    existing = {r["name"] for r in report["results"]}
    S.stamp(f"extra sweep: train rows={len(train)} val rows={len(val)}")
    for name, n_est, depth, leaf, max_leaf in EXTRA:
        if name in existing:
            continue
        params = {"n_estimators": n_est, "max_depth": depth, "min_samples_leaf": leaf,
                  "max_features": mf, "class_weight": cw, "random_state": K.SEED,
                  "n_jobs": -1}
        if max_leaf is not None:
            params["max_leaf_nodes"] = max_leaf
        S.stamp(f"{name} BEFORE fit {params}")
        t0 = time.perf_counter()
        model = RandomForestClassifier(**params).fit(Xtr, ytr)
        elapsed = time.perf_counter() - t0
        nodes = S.node_count(model)
        thr = S.choose_best(model, val, y)
        report["results"].append({
            "name": name, "n_estimators": n_est, "max_depth": depth,
            "min_samples_leaf": leaf, "max_leaf_nodes": max_leaf, "nodes": nodes,
            "est_dll_mb": nodes * S.BYTES_PER_NODE / (1024 * 1024), "train_s": elapsed,
            "raw": S.metrics_at(model, val, y, 0.0), **thr,
        })
        S.stamp(f"{name} AFTER fit nodes={nodes} est_mb={nodes*S.BYTES_PER_NODE/(1024*1024):.1f} "
                f"best_thr={thr['best']['threshold']} F1={thr['best']['macro_f1']:.4f} "
                f"foldFGR={thr['best']['folded_fgr']:.4f}")
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"RESULTS: {path} (estimated MB uses the historically wrong 124 B/node; "
          "measured ratio ~235 B/node)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
