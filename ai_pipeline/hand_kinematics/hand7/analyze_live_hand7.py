"""Offline analysis of a guided live-test CSV from live_test_hand7.py.

Reports threshold sweep metrics and debounce simulation. Writes only under hand7\\.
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
np = None
pd = None
confusion_matrix = None

from typing import Any


BASE = BASE
CLASS_NAMES = {0: "no_gesture", 1: "palm", 2: "fist", 3: "dislike",
               4: "like", 5: "peace", 6: "one"}
TARGETS = {"palm": 1, "fist": 2, "dislike": 3, "like": 4, "peace": 5, "one": 6}
NON_GESTURE_STEPS = ("RELAXED", "foreign_ok", "foreign_stop", "foreign_rock")
THRESHOLDS = [round(0.50 + 0.05 * i, 2) for i in range(9)]
DEBOUNCE_N = (3, 5, 8, 10)


def predicted_classes(df: pd.DataFrame, threshold: float) -> np.ndarray:
    probs = df[[f"p{i}" for i in range(7)]].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    detected = df["hand_detected"].astype(bool).to_numpy()
    pred = np.full(len(df), -1, dtype=int)
    if detected.any():
        p = probs[detected]
        gesture_cols = np.arange(1, 7)
        arg = np.argmax(p, axis=1)
        fallback = p[:, gesture_cols].max(axis=1) < threshold
        pred[detected] = np.where(fallback, 0, arg)
    return pred


def gt_ids(df: pd.DataFrame) -> np.ndarray:
    out = []
    for gt, step in zip(df["ground_truth"].astype(str), df["step"].astype(str)):
        if gt in TARGETS:
            out.append(TARGETS[gt])
        elif gt == "no_gesture" or gt == "no_hand":
            out.append(0)
        else:
            out.append(-1)
    return np.asarray(out, dtype=int)


def simulate_debounce(group: pd.DataFrame, pred: np.ndarray, n: int) -> list[dict[str, Any]]:
    events = []
    run_class, run_len = -1, 0
    ts = group["timestamp_s"].to_numpy(float)
    start = float(ts[0]) if len(ts) else 0.0
    for i, cls in enumerate(pred):
        if cls < 0 or cls != run_class:
            run_class, run_len = int(cls), 0
        if cls >= 0:
            run_len += 1
            if run_len == n and cls > 0:
                events.append({"class": int(cls), "time_s": float(ts[i]),
                               "time_from_step_s": float(ts[i]) - start})
                run_len = 0
    return events


def analyze(csv_path: Path) -> dict[str, Any]:
    df = pd.read_csv(csv_path)
    y = gt_ids(df)
    detected = df["hand_detected"].astype(bool).to_numpy()
    step = df["step"].astype(str).to_numpy()
    rounds = df["round"].astype(int).to_numpy() if "round" in df else np.zeros(len(df), dtype=int)

    steps = sorted(set(step), key=lambda s: list(dict.fromkeys(step)).index(s))
    no_hand_fraction = {s: float(np.mean(~detected[step == s])) if (step == s).any() else None
                        for s in steps}

    thresholds: dict[str, Any] = {}
    for thr in THRESHOLDS:
        pred = predicted_classes(df, thr)
        usable = detected & (y >= 0)
        cm = confusion_matrix(y[usable], pred[usable], labels=list(range(7))).tolist()
        per_gesture_recall = {}
        for name, cid in TARGETS.items():
            mask = usable & (y == cid)
            per_gesture_recall[name] = float(np.mean(pred[mask] == cid)) if mask.any() else None
        fg_by_step = {}
        for s in steps:
            mask = detected & (step == s)
            if mask.any() and s in NON_GESTURE_STEPS:
                fg_by_step[s] = float(np.mean(pred[mask] > 0))
        foreign_mask = detected & np.isin(step, NON_GESTURE_STEPS)
        thresholds[f"{thr:.2f}"] = {
            "confusion_matrix": cm,
            "per_gesture_recall": per_gesture_recall,
            "target_macro_recall": float(np.mean(
                [v for v in per_gesture_recall.values() if v is not None]))
            if any(v is not None for v in per_gesture_recall.values()) else None,
            "false_gesture_rate_relaxed_foreign": (float(np.mean(pred[foreign_mask] > 0))
                                                    if foreign_mask.any() else None),
            "false_gesture_rate_by_step": fg_by_step,
        }

    debounce: dict[str, Any] = {}
    for thr in THRESHOLDS:
        pred = predicted_classes(df, thr)
        for n in DEBOUNCE_N:
            all_events = []
            for (rnd, s), idx in df.groupby(["round", "step"], sort=False).groups.items():
                pos = df.index.get_indexer(idx)
                all_events.extend(simulate_debounce(df.loc[idx], pred[pos], n))
            foreign_events = []
            for (rnd, s), idx in df.groupby(["round", "step"], sort=False).groups.items():
                if s not in NON_GESTURE_STEPS:
                    continue
                pos = df.index.get_indexer(idx)
                foreign_events.extend(simulate_debounce(df.loc[idx], pred[pos], n))
            foreign_time = 0.0
            for s in NON_GESTURE_STEPS:
                mask = step == s
                if mask.any():
                    ts = df["timestamp_s"].to_numpy(float)[mask]
                    foreign_time += float(ts[-1] - ts[0])
            per_min = (len(foreign_events) / foreign_time * 60.0) if foreign_time > 0 else None
            ttt = {}
            for name in TARGETS:
                times = [e["time_from_step_s"] for e in all_events
                         if e["class"] == TARGETS[name]]
                ttt[name] = float(np.median(times)) if times else None
            debounce[f"{thr:.2f}_{n}"] = {
                "threshold": thr, "n": n,
                "foreign_triggers": len(foreign_events),
                "foreign_triggers_per_min": per_min,
                "time_to_trigger_s": ttt,
                "median_time_to_trigger_s": float(np.nanmedian(
                    [v for v in ttt.values() if v is not None]))
                if any(v is not None for v in ttt.values()) else None,
            }

    recommendations = []
    for key, d in debounce.items():
        ttt = d["median_time_to_trigger_s"]
        fpm = d["foreign_triggers_per_min"]
        if ttt is None or fpm is None:
            continue
        if ttt <= 1.0:
            recommendations.append((fpm, -ttt, key, d))
    if recommendations:
        best = min(recommendations, key=lambda x: (x[0], x[1]))
        rec = {"key": best[2], "threshold": best[3]["threshold"], "n": best[3]["n"],
               "foreign_triggers_per_min": best[0],
               "median_time_to_trigger_s": best[3]["median_time_to_trigger_s"]}
    else:
        rec = {"key": None, "note": "No combination met time-to-trigger <= 1 s."}

    return {
        "csv": str(csv_path), "steps": steps, "no_hand_fraction_by_step": no_hand_fraction,
        "thresholds": thresholds, "debounce": debounce, "recommendation": rec,
    }


def main(argv: list[str] | None = None) -> None:
    global np, pd, confusion_matrix
    import numpy as np
    import pandas as pd
    from sklearn.metrics import confusion_matrix
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv", type=Path, help="Timestamped CSV from live_test_hand7.py --guided")
    p.add_argument("--out", type=Path, default=None, help="Output JSON; timestamped if omitted")
    args = p.parse_args(argv)

    report = analyze(args.csv.resolve())
    out = args.out
    if out is None:
        out = args.csv.with_name(f"{args.csv.stem}_analysis.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")

    print(f"CSV: {args.csv}", flush=True)
    print("No-hand fraction by step:", json.dumps(report["no_hand_fraction_by_step"], indent=2), flush=True)
    print("\nThreshold summary:", flush=True)
    print(f"{'thr':>4s} {'target recall':>13s} {'relaxed/foreign FGR':>19s}")
    for thr in THRESHOLDS:
        d = report["thresholds"][f"{thr:.2f}"]
        fgr = d["false_gesture_rate_relaxed_foreign"]
        print(f"{thr:4.2f} {d['target_macro_recall']*100:12.2f}% "
              f"{(fgr*100 if fgr is not None else float('nan')):18.2f}%")
    print("\nDebounce summary (foreign triggers/min, median time-to-trigger):", flush=True)
    print(f"{'thr':>4s} {'N':>3s} {'trig/min':>9s} {'TTT s':>7s}")
    for key, d in report["debounce"].items():
        print(f"{d['threshold']:4.2f} {d['n']:3d} "
              f"{(d['foreign_triggers_per_min'] if d['foreign_triggers_per_min'] is not None else float('nan')):9.3f} "
              f"{(d['median_time_to_trigger_s'] if d['median_time_to_trigger_s'] is not None else float('nan')):7.3f}")
    print("\nRECOMMENDATION:", json.dumps(report["recommendation"], indent=2), flush=True)
    print(f"REPORT: {out}", flush=True)


if __name__ == "__main__":
    main()
