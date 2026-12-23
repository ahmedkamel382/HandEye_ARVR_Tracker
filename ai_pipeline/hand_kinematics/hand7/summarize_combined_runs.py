"""Summarize recorded live_combined_test.py CSVs (frame counts and detection rates).

These CSVs contain NO ground-truth gesture column, so this script reports only
frame counts, validity/detection rates and predicted-label distributions. It
never claims accuracy.

Usage:
    python ai_pipeline/hand_kinematics/hand7/summarize_combined_runs.py \
        --dir <folder-with-live-csvs> --out <summary.json>
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def summarize(path: Path) -> dict:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    frames = len(rows)
    gesture_valid = sum(1 for r in rows if r.get("gesture_valid") in ("1", "1.0", "True"))
    pointer_valid = sum(1 for r in rows if r.get("pointer_valid") in ("1", "1.0", "True"))
    labels = Counter(r.get("gesture_name") or r.get("gesture_label") for r in rows)
    gesture_hand = Counter(r.get("gesture_hand") for r in rows)
    tracking_hand = Counter(r.get("tracking_hand") for r in rows)
    confidences = [float(r["confidence"]) for r in rows if r.get("confidence")]
    duration = float(rows[-1]["t_s"]) if rows and rows[-1].get("t_s") else None
    return {
        "file": path.name,
        "frames": frames,
        "duration_s": duration,
        "gesture_valid_frames": gesture_valid,
        "gesture_valid_rate": round(gesture_valid / frames, 4) if frames else None,
        "pointer_valid_frames": pointer_valid,
        "pointer_valid_rate": round(pointer_valid / frames, 4) if frames else None,
        "mean_confidence_when_valid": round(sum(confidences) / len(confidences), 4)
        if confidences else None,
        "predicted_label_counts": dict(sorted(labels.items(), key=lambda kv: str(kv[0]))),
        "gesture_hand_counts": dict(sorted(gesture_hand.items(), key=lambda kv: str(kv[0]))),
        "tracking_hand_counts": dict(sorted(tracking_hand.items(), key=lambda kv: str(kv[0]))),
        "has_ground_truth": "ground_truth" in rows[0] if rows else False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    files = sorted(args.dir.glob("*.csv"))
    runs = [summarize(p) for p in files]
    total = sum(r["frames"] for r in runs)
    summary = {
        "source": args.dir.name,
        "runs": len(runs),
        "total_frames": total,
        "ground_truth_available": False,
        "note": "Recorded live runs have no ground-truth column; only frame counts, "
                "validity/detection rates and predicted labels are reported. One user, "
                "one webcam, recorded 2026-12-18 to 2026-12-21.",
        "per_run": runs,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{len(runs)} runs, {total} frames -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
