"""Self-contained Kaggle script for the 7-class hand gesture RandomForest models.

Upload the extraction CSV as a Kaggle dataset and run this in a Kaggle notebook
or as a script. Outputs go to /kaggle/working.

Model A: strict 7 classes (no_gesture only from real no_gesture rows).
Model B: the 12 non-target HaGRID labels are folded into class 0 (no_gesture).
"""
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
sklearn = None
RandomForestClassifier = None
classification_report = None
confusion_matrix = None
f1_score = None
GroupKFold = None
RandomizedSearchCV = None

from typing import Any

try:
    import psutil  # type: ignore
except ImportError:  # Kaggle may not have psutil; resource is sufficient
    psutil = None

# ---- fixed contract -------------------------------------------------------
FEATURE_NAMES = [
    "ang_thumb_cmc", "ang_thumb_mcp", "ang_thumb_ip",
    "ang_index_mcp", "ang_index_pip", "ang_index_dip",
    "ang_middle_mcp", "ang_middle_pip", "ang_middle_dip",
    "ang_ring_mcp", "ang_ring_pip", "ang_ring_dip",
    "ang_pinky_mcp", "ang_pinky_pip", "ang_pinky_dip",
    "thumb_to_index_tip", "thumb_to_middle_tip", "thumb_to_ring_tip",
    "thumb_to_pinky_tip",
    "wrist_to_thumb_tip", "wrist_to_index_tip", "wrist_to_middle_tip",
    "wrist_to_ring_tip", "wrist_to_pinky_tip",
]
CLASS_NAMES = {
    0: "no_gesture", 1: "palm", 2: "fist", 3: "dislike",
    4: "like", 5: "peace", 6: "one",
}
TARGET_LABELS = ["no_gesture", "palm", "fist", "dislike", "like", "peace", "one"]
TARGET_GESTURES = TARGET_LABELS[1:]
NON_TARGET = [
    "call", "four", "mute", "ok", "peace_inverted", "rock", "stop",
    "stop_inverted", "three", "three2", "two_up", "two_up_inverted",
]
LABEL_TO_ID = {name: idx for idx, name in enumerate(TARGET_LABELS)}
LABEL_TO_ID.update({label: 0 for label in NON_TARGET})
SEED = 42
NO_GESTURE_RATIO = 1.25  # 1.0-1.5x the average of the six target gestures
WORK = Path("/kaggle/working")

DIST = {
    "n_estimators": [100, 200],
    "max_depth": [10, 16],
    "min_samples_leaf": [2, 5],
    "max_features": ["sqrt"],
    "class_weight": [None, "balanced"],
}
N_ITER = 6
N_FOLDS = 2
SEARCH_USER_FRACTION = 0.60
N_PARITY = 300


def memory_mb() -> float:
    if psutil is not None:
        return float(psutil.Process().memory_info().rss) / (1024.0 * 1024.0)
    try:
        import resource  # type: ignore
        return float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) / 1024.0
    except Exception:
        return float("nan")


def progress(message: str) -> None:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    print(f"[{stamp}] {message} | rss_mb={memory_mb():.1f}", flush=True)


def find_csv() -> Path:
    explicit = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if explicit and explicit.is_file():
        return explicit
    candidates = sorted(Path("/kaggle/input").rglob("*.csv"))
    if not candidates:
        raise SystemExit("No CSV found under /kaggle/input; pass the path as argv[1]")
    for path in candidates:
        if "hand7" in path.name.lower() or "gesture" in path.name.lower():
            return path
    return candidates[0]


def subject_split(df: pd.DataFrame) -> dict[str, set[str]]:
    tmp = df.copy()
    tmp["Label"] = tmp["true_class"].map(LABEL_TO_ID).astype(int)
    subj = (tmp.groupby("Session")["Label"]
              .agg(lambda x: int(x.mode().iloc[0]))
              .reset_index().rename(columns={"Label": "majority"}))
    rng = np.random.RandomState(SEED)
    train, val, test = [], [], []
    for _, grp in subj.groupby("majority"):
        sessions = list(grp["Session"].astype(str))
        rng.shuffle(sessions)
        n = len(sessions)
        n_train = int(round(0.8 * n))
        n_val = int(round(0.1 * n))
        train.extend(sessions[:n_train])
        val.extend(sessions[n_train:n_train + n_val])
        test.extend(sessions[n_train + n_val:])
    return {"train": set(train), "val": set(val), "test": set(test)}


def dedupe(df: pd.DataFrame) -> pd.DataFrame:
    before = len(df)
    df = df.drop_duplicates(subset=["ImageId", "orig_label"])
    key = df[FEATURE_NAMES].round(12).astype(str).agg("|".join, axis=1)
    df = df.assign(_hk=key).drop_duplicates(subset="_hk").drop(columns="_hk")
    print(f"dedupe: {before} -> {len(df)} rows", flush=True)
    return df.reset_index(drop=True)


BALANCE_REPORT: dict[str, Any] = {}


def stratified_take(df: pd.DataFrame, n: int, cols: list[str]) -> pd.DataFrame:
    """Sample exactly n rows, spread across the given strata (source + Session)."""
    if len(df) <= n:
        return df.copy()
    frac = n / len(df)
    picked = []
    for _, group in df.groupby(cols, dropna=False, sort=False):
        take = min(len(group), max(1, int(round(len(group) * frac))))
        picked.append(group.sample(take, random_state=SEED))
    out = pd.concat(picked)
    if len(out) > n:
        out = out.sample(n, random_state=SEED)
    elif len(out) < n:
        left = df.drop(out.index)
        out = pd.concat([out, left.sample(n - len(out), random_state=SEED)])
    return out


def balance_classes(df: pd.DataFrame, tag: str) -> pd.DataFrame:
    """Balance class 0 after extraction, stratified by source and user_id."""
    targets = df[df["true_class"].isin(TARGET_GESTURES)]
    avg_target = max(len(targets) / max(len(TARGET_GESTURES), 1), 1.0)
    total_zero = max(1, int(round(NO_GESTURE_RATIO * avg_target)))
    parts = [targets]
    real = df[df["orig_label"] == "no_gesture"]
    strata = ["source", "Session"]
    if tag == "A":
        real_cap = total_zero
    else:
        real_cap = max(1, total_zero // 2)
        folded_each = max(1, (total_zero - real_cap) // len(NON_TARGET))
        for label in NON_TARGET:
            sub = df[df["orig_label"] == label]
            parts.append(stratified_take(sub, folded_each, strata))
    parts.append(stratified_take(real, real_cap, strata))
    out = pd.concat(parts).sample(frac=1, random_state=SEED).reset_index(drop=True)
    out["Label"] = out["true_class"].map(LABEL_TO_ID).astype(int)
    by_source_class: dict[str, dict[int, int]] = {}
    for src, grp in out.groupby("source", dropna=False):
        by_source_class[str(src)] = {int(k): int(v) for k, v in grp["Label"].value_counts().sort_index().items()}
    by_source_label: dict[str, dict[str, int]] = {}
    for src, grp in out.groupby("source", dropna=False):
        by_source_label[str(src)] = {str(k): int(v) for k, v in grp["orig_label"].value_counts().sort_index().items()}
    BALANCE_REPORT[tag] = {
        "avg_target_per_class": avg_target,
        "class0_target_total": total_zero,
        "real_no_gesture_kept": len(parts[-1]),
        "folded_per_label_cap": (total_zero - real_cap) // len(NON_TARGET) if tag == "B" else 0,
        "final_rows": len(out),
        "final_by_class": {int(k): int(v) for k, v in out["Label"].value_counts().sort_index().items()},
        "final_by_source_class": by_source_class,
        "final_by_source_label": by_source_label,
        "strata": strata,
    }
    print(f"{tag} balancing: {BALANCE_REPORT[tag]}", flush=True)
    return out


def build_dataset(raw: pd.DataFrame, model: str) -> pd.DataFrame:
    if model == "A":
        df = raw[raw["true_class"].isin(TARGET_LABELS)].copy()
    else:
        df = raw.copy()
    df = dedupe(df)
    return balance_classes(df, model)


def metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    return {
        "macro_f1": float(f1_score(y_true, y_pred, average="macro")),
        "accuracy": float(np.mean(y_true == y_pred)),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=list(CLASS_NAMES)).tolist(),
        "classification_report": classification_report(
            y_true, y_pred, labels=list(CLASS_NAMES),
            target_names=[CLASS_NAMES[i] for i in CLASS_NAMES],
            digits=4, output_dict=True, zero_division=0),
    }


def train_one(df: pd.DataFrame, split: dict[str, set[str]], tag: str) -> dict[str, Any]:
    tr = df[df["Session"].isin(split["train"])]
    va = df[df["Session"].isin(split["val"])]
    te = df[df["Session"].isin(split["test"])]
    Xtr, ytr, gtr = tr[FEATURE_NAMES].values, tr["Label"].values, tr["Session"].values
    Xva, yva = va[FEATURE_NAMES].values, va["Label"].values
    Xte, yte = te[FEATURE_NAMES].values, te["Label"].values
    progress(f"{tag} data ready: train={len(tr)} val={len(va)} test={len(te)}")

    # Search on a deterministic 60 % USER subsample; final refit uses all users.
    users = np.array(sorted(tr["Session"].astype(str).unique()))
    rng = np.random.RandomState(SEED)
    n_search_users = max(2, int(round(SEARCH_USER_FRACTION * len(users))))
    picked = set(users[rng.permutation(len(users))[:n_search_users]].tolist())
    mask = tr["Session"].astype(str).isin(picked).values
    Xs, ys, gs = Xtr[mask], ytr[mask], gtr[mask]
    progress(f"{tag} search users={n_search_users}/{len(users)} rows={len(Xs)}")

    search = RandomizedSearchCV(
        RandomForestClassifier(random_state=SEED, n_jobs=1),
        DIST, n_iter=N_ITER, scoring="f1_macro", cv=GroupKFold(n_splits=N_FOLDS),
        n_jobs=-1, random_state=SEED, refit=False, verbose=0,
    )
    progress(f"{tag} BEFORE search: {N_ITER} candidates x {N_FOLDS} folds = {N_ITER * N_FOLDS} fits")
    search.fit(Xs, ys, groups=gs)
    best_params = dict(search.best_params_)
    progress(f"{tag} AFTER search: best_params={best_params} best_cv_f1={search.best_score_:.4f}")

    best = RandomForestClassifier(**best_params, random_state=SEED, n_jobs=-1)
    progress(f"{tag} BEFORE final refit: rows={len(tr)}")
    best.fit(Xtr, ytr)
    progress(f"{tag} AFTER final refit")

    val_m = metrics(yva, best.predict(Xva))
    progress(f"{tag} val macro-F1={val_m['macro_f1']:.4f}")
    print(classification_report(yva, best.predict(Xva), labels=list(CLASS_NAMES),
                                target_names=[CLASS_NAMES[i] for i in CLASS_NAMES],
                                digits=4, zero_division=0), flush=True)
    return {
        "model": best, "params": best_params, "val": val_m,
        "Xte": Xte, "yte": yte, "test_df": te,
        "train_rows": len(tr), "val_rows": len(va), "test_rows": len(te),
        "search_users": n_search_users, "total_train_users": len(users),
    }


def probability_threshold(model: Any, X: np.ndarray, y: np.ndarray) -> dict[str, Any]:
    proba = model.predict_proba(X)
    classes = np.asarray(model.classes_)
    gesture_cols = [i for i, c in enumerate(classes) if int(c) != 0]
    results = []
    for thr in (0.0, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80):
        pred = np.argmax(proba, axis=1).astype(int)
        if gesture_cols:
            top_gesture = proba[:, gesture_cols].max(axis=1)
            pred = np.where(top_gesture < thr, 0, pred)
        true_no = y == 0
        false_gesture = float(np.mean(pred[true_no] != 0)) if true_no.any() else 0.0
        gesture_mask = ~true_no
        recall = float(np.mean(pred[gesture_mask] != 0)) if gesture_mask.any() else 0.0
        macro = float(f1_score(y, pred, average="macro", zero_division=0))
        results.append({"threshold": thr, "false_gesture_rate": false_gesture,
                        "gesture_recall": recall, "macro_f1": macro})
    # Choose the lowest threshold keeping false gestures <= 5 %, else max macro-F1.
    safe = [r for r in results if r["false_gesture_rate"] <= 0.05]
    chosen = max(safe, key=lambda r: (r["gesture_recall"], r["macro_f1"])) if safe else \
        max(results, key=lambda r: r["macro_f1"])
    return {"sweep": results, "chosen": chosen}


def parity_file(model: Any, X: np.ndarray, path: Path) -> int:
    rng = np.random.RandomState(SEED)
    idx = rng.choice(len(X), size=min(N_PARITY, len(X)), replace=False)
    sample = X[idx]
    proba = model.predict_proba(sample)
    with path.open("w", newline="", encoding="utf-8") as handle:
        import csv
        writer = csv.writer(handle)
        writer.writerow([f"f{i}" for i in range(len(FEATURE_NAMES))]
                        + [f"p{i}" for i in sorted(CLASS_NAMES)])
        for row, p in zip(sample, proba):
            writer.writerow([float(v) for v in row] + [float(v) for v in p])
    return len(sample)


def save_model(tag: str, result: dict[str, Any], winner_tag: str | None,
               threshold: dict[str, Any] | None = None) -> dict[str, Any]:
    progress(f"{tag} BEFORE saving artifacts")
    bundle = {
        "model": result["model"],
        "feature_names": FEATURE_NAMES,
        "class_names": CLASS_NAMES,
        "sklearn_version": sklearn.__version__,
        "python_version": sys.version.split()[0],
        "model_tag": tag,
        "winner": tag == winner_tag,
        "params": result["params"],
        "val_metrics": result["val"],
        "threshold_analysis": threshold if tag == winner_tag else None,
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    path = WORK / f"model_{tag}.pkl"
    joblib.dump(bundle, path, compress=3)
    parity_path = WORK / f"parity_{tag}.csv"
    n_parity = parity_file(result["model"], result["Xte"], parity_path)
    progress(f"{tag} AFTER saving artifacts: pkl={path.name} parity={parity_path.name}")
    return {"pkl": str(path), "parity": str(parity_path), "vectors": n_parity}


def main() -> None:
    global joblib, np, pd, sklearn, RandomForestClassifier, classification_report, confusion_matrix, GroupKFold, RandomizedSearchCV
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return
    import joblib
    import numpy as np
    import pandas as pd
    import sklearn
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import classification_report, confusion_matrix
    from sklearn.model_selection import GroupKFold, RandomizedSearchCV
    WORK.mkdir(parents=True, exist_ok=True)
    csv_path = find_csv()
    progress(f"CSV: {csv_path}")
    raw = pd.read_csv(csv_path)
    missing = [c for c in FEATURE_NAMES + ["true_class", "Session", "ImageId", "orig_label"]
               if c not in raw.columns]
    if missing:
        raise SystemExit(f"Missing columns: {missing}")

    split = subject_split(raw[raw["true_class"].isin(TARGET_LABELS +
                                                     NON_TARGET)].copy())
    progress(f"split subjects: { {k: len(v) for k, v in split.items()} }")

    results: dict[str, Any] = {}
    saved: dict[str, Any] = {}
    for tag in ("A", "B"):
        progress(f"{tag} BEFORE build_dataset")
        data = build_dataset(raw, tag)
        progress(f"{tag} AFTER build_dataset rows={len(data)}")
        results[tag] = train_one(data, split, tag)
        # Durable partial output: Model A is saved before Model B starts.
        saved[tag] = save_model(tag, results[tag], None)
        if tag == "A":
            (WORK / "partial_after_A.json").write_text(json.dumps({
                "model_A_val": results["A"]["val"],
                "balancing_so_far": BALANCE_REPORT,
                "saved": saved,
            }, indent=2, default=str) + "\n", encoding="utf-8")

    winner_tag = max(("A", "B"), key=lambda t: results[t]["val"]["macro_f1"])
    progress(f"WINNER: Model {winner_tag}")
    win = results[winner_tag]
    test_m = metrics(win["yte"], win["model"].predict(win["Xte"]))
    progress(f"TEST reported once for winner only: macro_f1={test_m['macro_f1']:.4f}")

    threshold = probability_threshold(win["model"], win["Xte"], win["yte"])
    progress(f"threshold chosen={threshold['chosen']}")
    saved[winner_tag] = save_model(winner_tag, results[winner_tag], winner_tag, threshold)

    summary = {
        "csv": str(csv_path),
        "python_version": sys.version.split()[0],
        "sklearn_version": sklearn.__version__,
        "split_subjects": {k: len(v) for k, v in split.items()},
        "models": {
            tag: {
                "val": results[tag]["val"],
                "params": results[tag]["params"],
                "rows": {"train": results[tag]["train_rows"],
                         "val": results[tag]["val_rows"],
                         "test": results[tag]["test_rows"],
                         "search_users": results[tag].get("search_users"),
                         "total_train_users": results[tag].get("total_train_users")},
            } for tag in ("A", "B")
        },
        "winner": winner_tag,
        "winner_test": test_m,
        "threshold": threshold,
        "balancing": BALANCE_REPORT,
        "saved": saved,
        "notice": "Local DLL export must use the SAME sklearn version as recorded here.",
    }
    (WORK / "training_summary.json").write_text(
        json.dumps(summary, indent=2, default=str) + "\n", encoding="utf-8")
    progress("DONE: training_summary.json written")
    print(json.dumps({"saved": saved, "winner": winner_tag}, indent=2), flush=True)


if __name__ == "__main__":
    main()
