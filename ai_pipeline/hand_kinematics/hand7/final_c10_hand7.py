"""Final C10 Model B: val threshold selection, one-time test, pkl + parity + metadata."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

# Repo-relative locations (no personal paths).
REPO_ROOT = Path(__file__).resolve().parents[3]
BASE = REPO_ROOT / "ai_pipeline" / "hand_kinematics" / "hand7"
ASSETS = REPO_ROOT / "assets" / "hand7"
REPO = REPO_ROOT

# Heavy imports are performed in main() (lazy, CI-safe).
joblib = None
np = None
pd = None
RandomForestClassifier = None
K = None
C = None

from typing import Any


BASE = BASE
OUT = BASE / "c10_output"
sys.path.insert(0, str(BASE))
import kaggle_train_hand7 as K  # noqa: E402
import compare_models_hand7 as C  # noqa: E402

THRESHOLDS = [round(0.30 + 0.05 * i, 2) for i in range(14)]
REPORT_THRESHOLDS = (0.5, 0.6, 0.7, 0.8, 0.9)
PARAMS = {
    "n_estimators": 80, "max_depth": 14, "min_samples_leaf": 10,
    "max_features": "sqrt", "class_weight": None, "random_state": K.SEED, "n_jobs": -1,
}


def stamp(msg: str) -> None:
    print(f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] {msg}", flush=True)


def row_at(model: Any, frame: pd.DataFrame, y: np.ndarray, thr: float) -> dict[str, Any]:
    X = frame[K.FEATURE_NAMES].values
    pred, _, _ = C.predict(model, X, thr)
    cm = C.class_metrics(y, pred)
    op = C.open_set_metrics(pred, frame["orig_label"].values)
    tr = C.target_recalls(y, pred)
    return {
        "threshold": thr, "macro_f1": cm["macro_f1"], "accuracy": cm["accuracy"],
        "folded_fgr": op["folded_12"]["false_gesture_rate"],
        "real_fgr": op["real_no_gesture"]["false_gesture_rate"],
        "target_macro_recall": float(np.nanmean(list(tr.values()))),
        "per_class_recall": tr,
        "folded_per_label": op["per_folded_label"],
        "confusion_matrix": cm["confusion_matrix"],
    }


def pick_best(rows: list[dict[str, Any]]) -> dict[str, Any]:
    # Same criterion as size sweep: require folded FGR <= 5 %, then maximise
    # target macro-recall, then macro-F1, then prefer the lowest threshold.
    safe = [r for r in rows if r["folded_fgr"] is not None and r["folded_fgr"] <= 0.05]
    pool = safe if safe else rows
    return max(pool, key=lambda r: (r["target_macro_recall"], r["macro_f1"], -r["threshold"]))


def main() -> None:
    global joblib, np, pd, RandomForestClassifier, K, C
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return
    import joblib
    import numpy as np
    import pandas as pd
    from sklearn.ensemble import RandomForestClassifier
    import kaggle_train_hand7 as K
    import compare_models_hand7 as C
    OUT.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(BASE / "hand7_features.csv")
    raw["Label"] = C.truth_ids(raw)
    split = K.subject_split(raw[raw["true_class"].isin(K.TARGET_LABELS + K.NON_TARGET)].copy())
    stamp(f"split users: train={len(split['train'])} val={len(split['val'])} test={len(split['test'])}")

    data = K.build_dataset(raw, "B")
    train = data[data["Session"].isin(split["train"])]
    val = C.eval_frame(raw, split["val"], balanced=False)
    test = C.eval_frame(raw, split["test"], balanced=False)
    Xtr, ytr = train[K.FEATURE_NAMES].values, train["Label"].values
    yval, ytest = val["Label"].values, test["Label"].values
    stamp(f"train rows={len(train)} val rows={len(val)} test rows={len(test)}")

    t0 = time.perf_counter()
    model = RandomForestClassifier(**PARAMS).fit(Xtr, ytr)
    train_s = time.perf_counter() - t0
    nodes = int(sum(t.tree_.node_count for t in model.estimators_))
    stamp(f"C10 trained: {train_s:.1f}s nodes={nodes}")

    val_rows = [row_at(model, val, yval, thr) for thr in THRESHOLDS]
    best = pick_best(val_rows)
    stamp(f"VAL best threshold={best['threshold']}: foldedFGR={best['folded_fgr']:.4f} "
          f"macroF1={best['macro_f1']:.4f} targetRecall={best['target_macro_recall']:.4f}")

    # TEST evaluated once, no tuning.
    test_rows = [row_at(model, test, ytest, thr) for thr in REPORT_THRESHOLDS]
    stamp("TEST evaluated once at report thresholds")

    report = {
        "config": PARAMS, "nodes": nodes, "train_s": train_s,
        "split_users": {k: len(v) for k, v in split.items()},
        "threshold_selection_rule": "folded_fgr<=0.05; then max target_macro_recall, then macro_f1, then lowest threshold; VAL only",
        "val_sweep": val_rows, "val_best": best, "test_rows": test_rows,
        "sklearn_version": __import__("sklearn").__version__,
        "python_version": sys.version.split()[0],
    }
    (OUT / "c10_report.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")

    bundle = {
        "model": model, "feature_names": K.FEATURE_NAMES, "class_names": K.CLASS_NAMES,
        "sklearn_version": report["sklearn_version"], "python_version": report["python_version"],
        "model_tag": "B_C10", "winner": True, "params": PARAMS,
        "val_metrics": {"macro_f1": best["macro_f1"], "folded_fgr": best["folded_fgr"],
                        "real_fgr": best["real_fgr"], "target_macro_recall": best["target_macro_recall"]},
        "threshold_analysis": {"sweep": val_rows, "chosen": best,
                               "note": "threshold selected on VAL only"},
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    joblib.dump(bundle, OUT / "model_c10.pkl", compress=3)

    rng = np.random.RandomState(K.SEED)
    Xte = test[K.FEATURE_NAMES].values
    idx = rng.choice(len(Xte), size=min(K.N_PARITY, len(Xte)), replace=False)
    sample = Xte[idx]
    proba = model.predict_proba(sample)
    import csv
    with (OUT / "parity_c10.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow([f"f{i}" for i in range(len(K.FEATURE_NAMES))] + [f"p{i}" for i in sorted(K.CLASS_NAMES)])
        for row, p in zip(sample, proba):
            w.writerow([float(v) for v in row] + [float(v) for v in p])
    print(json.dumps({
        "best_threshold": best["threshold"], "val_best_folded_fgr": best["folded_fgr"],
        "val_best_macro_f1": best["macro_f1"], "nodes": nodes,
        "val_sweep": [{k: r[k] for k in ("threshold", "macro_f1", "folded_fgr", "real_fgr",
                                        "target_macro_recall")} for r in val_rows],
        "test_rows": [{k: r[k] for k in ("threshold", "macro_f1", "folded_fgr", "real_fgr",
                                        "target_macro_recall")} for r in test_rows],
    }, indent=2), flush=True)
    stamp(f"DONE: {OUT}")


if __name__ == "__main__":
    main()
