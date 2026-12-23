"""Fair A/B comparison on the SAME held-out users, including the 12 folded gestures.

Run with hand7\\venv_kaggle\\Scripts\\python.exe and repo hand_kinematics on PYTHONPATH.
No writes to the repository. Outputs go to hand7\\comparison_output\\.
"""
from __future__ import annotations

import argparse
import json
import sys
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
classification_report = None
confusion_matrix = None
f1_score = None
K = None

from typing import Any


BASE = BASE
OUT = BASE / "comparison_output"
sys.path.insert(0, str(BASE))
import kaggle_train_hand7 as K  # noqa: E402

CLASS_NAMES = K.CLASS_NAMES
TARGET_CLASSES = list(range(1, 7))
THRESHOLDS = (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7)


def log(msg: str) -> None:
    print(msg, flush=True)


def truth_ids(df: pd.DataFrame) -> np.ndarray:
    out = []
    for value in df["true_class"].values:
        label = str(value)
        out.append(int(K.LABEL_TO_ID[label]) if label in K.LABEL_TO_ID else 0)
    return np.asarray(out, dtype=int)


def eval_frame(df: pd.DataFrame, users: set[str], balanced: bool) -> pd.DataFrame:
    sub = df[df["Session"].astype(str).isin(users)].copy()
    if not balanced:
        return sub.reset_index(drop=True)
    targets = sub[sub["true_class"].isin(K.TARGET_GESTURES)]
    avg = max(len(targets) / max(len(TARGET_CLASSES), 1), 1.0)
    cap = int(round(K.NO_GESTURE_RATIO * avg))
    zeros = sub[sub["Label"] == 0]
    kept = K.stratified_take(zeros, cap, ["source", "Session"])
    out = pd.concat([targets, kept]).sample(frac=1, random_state=K.SEED)
    return out.reset_index(drop=True)


def predict(model: Any, X: np.ndarray, threshold: float):
    proba = model.predict_proba(X)
    classes = np.asarray(model.classes_, dtype=int)
    gesture_cols = [i for i, c in enumerate(classes) if int(c) in TARGET_CLASSES]
    top = np.argmax(proba, axis=1)
    if threshold > 0 and gesture_cols:
        top = np.where(proba[:, gesture_cols].max(axis=1) < threshold, 0, top)
    return classes[top], proba, gesture_cols


def class_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    labels = list(CLASS_NAMES)
    report = classification_report(
        y_true, y_pred, labels=labels, target_names=[CLASS_NAMES[i] for i in labels],
        digits=4, output_dict=True, zero_division=0)
    return {
        "macro_f1": float(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0)),
        "accuracy": float(np.mean(y_true == y_pred)),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=labels).tolist(),
        "per_class": {CLASS_NAMES[c]: {
            "precision": float(report[CLASS_NAMES[c]]["precision"]),
            "recall": float(report[CLASS_NAMES[c]]["recall"]),
            "f1": float(report[CLASS_NAMES[c]]["f1-score"]),
            "support": int(report[CLASS_NAMES[c]]["support"]),
        } for c in labels},
    }


def open_set_metrics(y_pred: np.ndarray, orig: np.ndarray) -> dict[str, Any]:
    folded = np.isin(orig, K.NON_TARGET)
    real = (orig == "no_gesture")
    result: dict[str, Any] = {}
    for name, mask in (("folded_12", folded), ("real_no_gesture", real)):
        if not mask.any():
            result[name] = {"rows": 0, "false_gesture_rate": None}
            continue
        preds = y_pred[mask]
        result[name] = {
            "rows": int(mask.sum()),
            "false_gesture_rate": float(np.mean(np.isin(preds, TARGET_CLASSES))),
            "predicted_distribution": {CLASS_NAMES[int(c)]: int(n) for c, n in
                                       zip(*np.unique(preds, return_counts=True))},
        }
    per_label: dict[str, Any] = {}
    for label in K.NON_TARGET:
        mask = (orig == label)
        if not mask.any():
            continue
        preds = y_pred[mask]
        leaks = {CLASS_NAMES[c]: int(np.sum(preds == c)) for c in TARGET_CLASSES
                 if np.sum(preds == c) > 0}
        per_label[label] = {
            "rows": int(mask.sum()),
            "false_gesture_rate": float(np.mean(np.isin(preds, TARGET_CLASSES))),
            "leaks_to": leaks,
        }
    result["per_folded_label"] = per_label
    return result


def target_recalls(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    out = {}
    for c in TARGET_CLASSES:
        mask = y_true == c
        out[CLASS_NAMES[c]] = float(np.mean(y_pred[mask] == c)) if mask.any() else float("nan")
    return out


def sweep(model: Any, frame: pd.DataFrame, y: np.ndarray) -> list[dict[str, Any]]:
    X = frame[K.FEATURE_NAMES].values
    rows = []
    for thr in THRESHOLDS:
        pred, _, _ = predict(model, X, thr)
        openset = open_set_metrics(pred, frame["orig_label"].values)
        tr = target_recalls(y, pred)
        rows.append({
            "threshold": thr,
            "folded_false_gesture_rate": openset["folded_12"]["false_gesture_rate"],
            "real_no_gesture_false_gesture_rate": openset["real_no_gesture"]["false_gesture_rate"],
            "macro_target_recall": float(np.nanmean(list(tr.values()))),
            "macro_f1_7class": float(f1_score(y, pred, labels=list(CLASS_NAMES),
                                              average="macro", zero_division=0)),
            "target_recall": tr,
        })
    return rows


def choose_threshold(rows: list[dict[str, Any]]) -> dict[str, Any]:
    safe = [r for r in rows if r["folded_false_gesture_rate"] is not None
            and r["folded_false_gesture_rate"] <= 0.05]
    if safe:
        return max(safe, key=lambda r: (r["macro_target_recall"], r["macro_f1_7class"], -r["threshold"]))
    return min(rows, key=lambda r: r["folded_false_gesture_rate"])


def pkl_info(path: Path) -> dict[str, Any]:
    bundle = joblib.load(path)
    model = bundle["model"]
    trees = list(getattr(model, "estimators_", []))
    return {
        "path": str(path),
        "bytes": int(path.stat().st_size),
        "trees": len(trees),
        "nodes": int(sum(t.tree_.node_count for t in trees)),
        "classes": [int(c) for c in model.classes_],
        "sklearn_version": bundle.get("sklearn_version"),
        "python_version": bundle.get("python_version"),
    }


def evaluate(model: Any, frame: pd.DataFrame, tag: str, view: str) -> dict[str, Any]:
    X = frame[K.FEATURE_NAMES].values
    y = frame["Label"].values
    raw_pred, _, _ = predict(model, X, 0.0)
    return {
        "rows": int(len(frame)),
        "view": view,
        "raw": {
            "class_metrics": class_metrics(y, raw_pred),
            "open_set": open_set_metrics(raw_pred, frame["orig_label"].values),
            "target_recall": target_recalls(y, raw_pred),
        },
        "threshold_sweep": sweep(model, frame, y),
    }


def main(argv: list[str] | None = None) -> None:
    global joblib, np, pd, classification_report, confusion_matrix, K
    import joblib
    import numpy as np
    import pandas as pd
    from sklearn.metrics import classification_report, confusion_matrix
    import kaggle_train_hand7 as K
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--winner", choices=("A", "B"), default=None,
                        help="Run the one-time test evaluation for this model")
    args = parser.parse_args(argv)

    OUT.mkdir(parents=True, exist_ok=True)
    csv_path = BASE / "hand7_features.csv"
    raw = pd.read_csv(csv_path)
    raw["Label"] = truth_ids(raw)
    split = K.subject_split(raw[raw["true_class"].isin(K.TARGET_LABELS + K.NON_TARGET)].copy())
    log(f"split users: train={len(split['train'])} val={len(split['val'])} test={len(split['test'])}")

    models: dict[str, Any] = {}
    info: dict[str, Any] = {}
    for tag in ("A", "B"):
        path = BASE / "kaggle_output" / f"model_{tag}.pkl"
        info[tag] = pkl_info(path)
        models[tag] = joblib.load(path)["model"]
        log(f"MODEL {tag}: bytes={info[tag]['bytes']} trees={info[tag]['trees']} "
            f"nodes={info[tag]['nodes']} sklearn={info[tag]['sklearn_version']}")

    val_natural = eval_frame(raw, split["val"], balanced=False)
    val_balanced = eval_frame(raw, split["val"], balanced=True)
    log(f"VAL natural rows={len(val_natural)} balanced rows={len(val_balanced)}")

    report: dict[str, Any] = {
        "csv": str(csv_path), "split_users": {k: len(v) for k, v in split.items()},
        "eval_includes_folded": True,
        "models": info,
        "val": {},
    }
    for tag in ("A", "B"):
        report["val"][tag] = {
            "natural": evaluate(models[tag], val_natural, tag, "natural"),
            "balanced": evaluate(models[tag], val_balanced, tag, "balanced"),
        }
        r = report["val"][tag]
        r["chosen_threshold_natural"] = choose_threshold(r["natural"]["threshold_sweep"])
        log(f"{tag} VAL natural macro-F1={r['natural']['raw']['class_metrics']['macro_f1']:.4f} "
            f"folded_FGR={r['natural']['raw']['open_set']['folded_12']['false_gesture_rate']:.4f} "
            f"chosen_thr={r['chosen_threshold_natural']['threshold']}")

    a = report["val"]["A"]
    b = report["val"]["B"]
    a_raw = a["natural"]["raw"]
    b_raw = b["natural"]["raw"]
    a_f1 = a_raw["class_metrics"]["macro_f1"]
    b_f1 = b_raw["class_metrics"]["macro_f1"]
    a_fgr = a_raw["open_set"]["folded_12"]["false_gesture_rate"]
    b_fgr = b_raw["open_set"]["folded_12"]["false_gesture_rate"]
    conflict = bool(a_f1 > b_f1 and a_fgr > b_fgr * 2)
    if conflict:
        winner = "A" if a_f1 >= b_f1 else "B"
        recommendation = ("A has the higher natural val macro-F1 but a much worse folded false-gesture "
                          "rate. Final choice is left to you.")
    else:
        winner = "A" if a_f1 >= b_f1 else "B"
        recommendation = f"Val metrics select Model {winner}."
    report["selection"] = {
        "natural_macro_f1": {"A": a_f1, "B": b_f1},
        "natural_folded_false_gesture_rate": {"A": a_fgr, "B": b_fgr},
        "conflict": conflict, "provisional_winner": winner, "recommendation": recommendation,
    }
    log(f"SELECTION: {recommendation}")

    a_rec = a_raw["target_recall"]
    b_rec = b_raw["target_recall"]
    report["recall_drop_B_minus_A"] = {c: float(b_rec[c] - a_rec[c]) for c in a_rec}
    log("RECALL DROP (B - A): " + json.dumps(report["recall_drop_B_minus_A"], indent=2))

    if args.winner is not None:
        test_frame = eval_frame(raw, split["test"], balanced=False)
        winner = args.winner
        report["test"] = {winner: evaluate(models[winner], test_frame, winner, "natural")}
        log(f"TEST (once) model {winner}: macro-F1="
            f"{report['test'][winner]['raw']['class_metrics']['macro_f1']:.4f}")
    else:
        log("DECISION NEEDED: run again with --winner A or --winner B for the one-time test evaluation.")

    path = OUT / "comparison_report.json"
    path.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    log(f"REPORT: {path}")


if __name__ == "__main__":
    main()
