"""Model B size sweep: smaller fixed-hyperparameter models on the SAME fair val set.

Uses kaggle_train_hand7.py's subject_split / build_dataset / balance_classes and
compare_models_hand7.py's fair evaluation helpers. No test set, no export.

Inputs (not committed because of size): the extracted `hand7_features.csv` and
the Kaggle Model B bundle `model_B.pkl`. Pass their paths via --csv and --model-b.
Heavy imports are lazy in main() so this module is CI-safe to import.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

HAND7_DIR = Path(__file__).resolve().parent
REPO_ROOT = HAND7_DIR.parents[2]
EVIDENCE_DIR = REPO_ROOT / "assets" / "hand7" / "evidence"
if str(HAND7_DIR) not in sys.path:
    sys.path.insert(0, str(HAND7_DIR))

# Historical constant used to produce assets/hand7/evidence/size_sweep_results.json.
# NOTE: 124 bytes/node was WRONG. Measured ratio on exported DLLs is ~235 bytes/node
# (C10: 292,280 nodes -> 65.5 MiB). The measured DLL sizes in README.md are authoritative.
BYTES_PER_NODE = 124.0
SWEEP_THRESHOLDS = (0.4, 0.5, 0.6, 0.7, 0.8)
CONFIGS = [
    ("C1", 100, 12, 5, None),
    ("C2", 100, 12, 20, None),
    ("C3", 60, 12, 20, None),
    ("C4", 100, 10, 10, None),
    ("C5", 100, 14, 10, None),
    ("C6", 60, 10, 20, None),
    ("C7", 100, 12, 20, 256),
    ("C8", 100, 12, 20, 512),
]

joblib = None
np = None
pd = None
RandomForestClassifier = None
K = None
C = None


def stamp(msg: str) -> None:
    print(f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] {msg}", flush=True)


def node_count(model: Any) -> int:
    return int(sum(t.tree_.node_count for t in model.estimators_))


def metrics_at(model: Any, frame: Any, y: Any, threshold: float) -> dict[str, Any]:
    X = frame[K.FEATURE_NAMES].values
    pred, _, _ = C.predict(model, X, threshold)
    cm = C.class_metrics(y, pred)
    op = C.open_set_metrics(pred, frame["orig_label"].values)
    tr = C.target_recalls(y, pred)
    return {
        "macro_f1": cm["macro_f1"],
        "folded_fgr": op["folded_12"]["false_gesture_rate"],
        "real_fgr": op["real_no_gesture"]["false_gesture_rate"],
        "target_macro_recall": float(np.nanmean(list(tr.values()))),
        "target_recall": tr,
    }


def choose_best(model: Any, frame: Any, y: Any) -> dict[str, Any]:
    rows = []
    for thr in SWEEP_THRESHOLDS:
        m = metrics_at(model, frame, y, thr)
        rows.append({"threshold": thr, **m})
    safe = [r for r in rows if r["folded_fgr"] is not None and r["folded_fgr"] <= 0.05]
    best = max(safe, key=lambda r: (r["target_macro_recall"], r["macro_f1"], -r["threshold"])) \
        if safe else min(rows, key=lambda r: r["folded_fgr"])
    return {"best": best, "sweep": rows}


def main() -> int:
    global joblib, np, pd, RandomForestClassifier, K, C
    import joblib
    import numpy as np
    import pandas as pd
    from sklearn.ensemble import RandomForestClassifier
    import kaggle_train_hand7 as K
    import compare_models_hand7 as C

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", type=Path, default=HAND7_DIR / "hand7_features.csv")
    p.add_argument("--summary", type=Path, default=EVIDENCE_DIR / "training_summary.json")
    p.add_argument("--model-b", type=Path, default=HAND7_DIR / "kaggle_output" / "model_B.pkl")
    p.add_argument("--out", type=Path, default=EVIDENCE_DIR / "size_sweep_results.json")
    args = p.parse_args()

    summary = json.loads(args.summary.read_text(encoding="utf-8"))
    best_params = summary["models"]["B"]["params"]
    class_weight = best_params["class_weight"]
    max_features = best_params["max_features"]
    stamp(f"Model B params: class_weight={class_weight} max_features={max_features}")

    raw = pd.read_csv(args.csv)
    raw["Label"] = C.truth_ids(raw)
    split = K.subject_split(raw[raw["true_class"].isin(K.TARGET_LABELS + K.NON_TARGET)].copy())
    val = C.eval_frame(raw, split["val"], balanced=False)
    y = val["Label"].values
    stamp(f"fair val rows={len(val)} (folded gestures included as class 0)")

    data = K.build_dataset(raw, "B")
    train = data[data["Session"].isin(split["train"])]
    Xtr = train[K.FEATURE_NAMES].values
    ytr = train["Label"].values
    stamp(f"Model B training rows={len(train)}")

    results: list[dict[str, Any]] = []
    baseline = joblib.load(args.model_b)["model"]
    bnodes = node_count(baseline)
    bthr = choose_best(baseline, val, y)
    results.append({
        "name": "Kaggle_B_baseline", "n_estimators": 200, "max_depth": 16,
        "min_samples_leaf": 2, "max_leaf_nodes": None, "nodes": bnodes,
        "est_dll_mb": bnodes * BYTES_PER_NODE / (1024 * 1024), "train_s": None,
        "raw": metrics_at(baseline, val, y, 0.0), **bthr,
    })
    stamp(f"baseline nodes={bnodes} est_mb={results[-1]['est_dll_mb']:.1f} (124 B/node assumption)")

    for name, n_est, depth, leaf, max_leaf in CONFIGS:
        params = {
            "n_estimators": n_est, "max_depth": depth, "min_samples_leaf": leaf,
            "max_features": max_features, "class_weight": class_weight,
            "random_state": K.SEED, "n_jobs": -1,
        }
        if max_leaf is not None:
            params["max_leaf_nodes"] = max_leaf
        stamp(f"{name} BEFORE fit {params}")
        t0 = time.perf_counter()
        model = RandomForestClassifier(**params).fit(Xtr, ytr)
        elapsed = time.perf_counter() - t0
        nodes = node_count(model)
        thr = choose_best(model, val, y)
        row = {
            "name": name, "n_estimators": n_est, "max_depth": depth,
            "min_samples_leaf": leaf, "max_leaf_nodes": max_leaf, "nodes": nodes,
            "est_dll_mb": nodes * BYTES_PER_NODE / (1024 * 1024), "train_s": elapsed,
            "raw": metrics_at(model, val, y, 0.0), **thr,
        }
        results.append(row)
        stamp(f"{name} AFTER fit nodes={nodes} est_mb={row['est_dll_mb']:.1f} "
              f"best_thr={thr['best']['threshold']} macroF1={thr['best']['macro_f1']:.4f} "
              f"foldFGR={thr['best']['folded_fgr']:.4f}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "bytes_per_node_assumption": BYTES_PER_NODE,
        "class_weight": class_weight, "max_features": max_features,
        "thresholds": SWEEP_THRESHOLDS, "results": results,
    }, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"RESULTS: {args.out} (estimated MB uses the historically wrong 124 B/node; "
          "measured ratio ~235 B/node)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
