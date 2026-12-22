"""Webcam preview / guided protocol for the 7-class hand gesture model.

Defaults to the pkl. With --dll, probabilities come from hand_gesture_7class.dll
using the exact loader/ctypes call from export_hand7_dll.py. With --compare,
both are computed per frame, the DLL result is displayed, and differences are
logged. All outputs stay under hand7\\; the repo is only read from.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path

# Repo-relative locations (no personal paths).
REPO_ROOT = Path(__file__).resolve().parents[3]
BASE = REPO_ROOT / "ai_pipeline" / "hand_kinematics" / "hand7"
ASSETS = REPO_ROOT / "assets" / "hand7"
REPO = REPO_ROOT

# Heavy imports are performed in main() (lazy, CI-safe).
cv2 = None
joblib = None
mp = None
np = None

from typing import Any


BASE = BASE
REPO = REPO_ROOT
MODEL_ASSET = REPO / "assets" / "hand_landmarker.task"
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(REPO / "ai_pipeline" / "hand_kinematics"))
from hand_features import FEATURE_NAMES, extract_features  # noqa: E402
import export_hand7_dll as E  # noqa: E402

CLASS_NAMES = {0: "no_gesture", 1: "palm", 2: "fist", 3: "dislike",
               4: "like", 5: "peace", 6: "one"}
GUIDED_STEPS = [
    ("fist", "fist", 5.0), ("palm", "palm", 5.0), ("dislike", "dislike", 5.0),
    ("like", "like", 5.0), ("peace", "peace", 5.0), ("one", "one", 5.0),
    ("RELAXED", "no_gesture", 5.0), ("foreign_ok", "no_gesture", 5.0),
    ("foreign_stop", "no_gesture", 5.0), ("foreign_rock", "no_gesture", 5.0),
    ("NO_HAND", "no_hand", 5.0),
]
GET_READY_S = 2.0
CSV_HEADER = [
    "timestamp_s", "round", "frame", "step", "ground_truth", "hand_detected",
    "prob_source", "p0", "p1", "p2", "p3", "p4", "p5", "p6",
    "max_abs_prob_diff", "class_mismatch", "dll_pred", "pkl_pred",
]


def load_bundle(model_path: Path) -> tuple[Any, dict[int, str]]:
    bundle = joblib.load(model_path)
    if not isinstance(bundle, dict) or "model" not in bundle:
        raise SystemExit("Model file must be a bundle with a 'model' key")
    if [str(n) for n in bundle.get("feature_names", [])] != list(FEATURE_NAMES):
        raise SystemExit("Model feature names do not match hand_features.FEATURE_NAMES")
    names = {int(k): str(v) for k, v in bundle.get("class_names", {}).items()}
    if sorted(names) != list(range(7)):
        raise SystemExit("Model must declare classes 0..6")
    return bundle["model"], names


def rejection_threshold(summary_path: Path, override: float | None) -> float:
    if override is not None:
        return float(override)
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    return float(data["threshold"]["chosen"]["threshold"])


def timestamped_path(out: Path | None, prefix: str) -> Path:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    directory = out.parent if out is not None and out.parent != Path(".") else BASE / "live_runs"
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{out.stem}_{stamp}{out.suffix or '.csv'}" if out is not None else f"{prefix}_{stamp}.csv"
    return directory / name


def load_dll(dll_path: Path):
    lib = E.load_c_api(dll_path.resolve())
    n_features = int(lib.get_num_feature())
    n_classes_buf = (ctypes_int32 * 8)()
    lib.get_num_class(n_classes_buf)
    if n_features != len(FEATURE_NAMES) or int(n_classes_buf[0]) != 7:
        raise SystemExit(f"DLL unexpected shape: features={n_features} classes={n_classes_buf[0]}")
    types = (lib.get_threshold_type().decode("utf-8"), lib.get_leaf_output_type().decode("utf-8"))
    return lib, types


from ctypes import c_int32 as ctypes_int32  # noqa: E402


def features_from_worlds(worlds: Any) -> np.ndarray | None:
    if not worlds or len(worlds) != 1 or len(worlds[0]) != 21:
        return None
    pts = np.array([[q.x, q.y, q.z] for q in worlds[0]], dtype=np.float64)
    feats = extract_features(pts)
    return feats if np.isfinite(feats).all() else None


def pkl_proba(model: Any, feats: np.ndarray) -> np.ndarray:
    return np.asarray(model.predict_proba(feats.reshape(1, -1))[0], dtype=np.float64)


def dll_proba(lib, types: tuple[str, str], feats: np.ndarray) -> np.ndarray:
    return np.asarray(E.c_api_predict(lib, feats, threshold_type=types[0],
                                      leaf_type=types[1]), dtype=np.float64)


def display_label(proba: np.ndarray, threshold: float) -> tuple[str, float, int]:
    gesture_cols = np.arange(1, 7)
    top = int(np.argmax(proba))
    if float(proba[gesture_cols].max()) < threshold:
        top = 0
    return f"{CLASS_NAMES[top]} {float(proba[top]):.2f}", float(proba[top]), top


def draw(frame: np.ndarray, lines: list[str]) -> None:
    for i, line in enumerate(lines):
        cv2.putText(frame, line, (20, 40 + 34 * i), cv2.FONT_HERSHEY_SIMPLEX,
                    0.85, (0, 255, 0), 2, cv2.LINE_AA)


def main(argv: list[str] | None = None) -> int:
    global cv2, joblib, mp, np
    import cv2
    import joblib
    import mediapipe as mp
    import numpy as np
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True, help="pkl path (kept for --compare)")
    p.add_argument("--dll", type=Path, default=None,
                   help="hand_gesture_7class.dll; when given, probabilities come from the DLL")
    p.add_argument("--compare", action="store_true",
                   help="Compute both DLL and pkl probabilities and log differences")
    p.add_argument("--summary", type=Path, default=BASE / "training_summary.json")
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--det-conf", type=float, default=0.2)
    p.add_argument("--presence-conf", type=float, default=0.2)
    p.add_argument("--tracking-conf", type=float, default=0.5)
    p.add_argument("--threshold", type=float, default=None)
    p.add_argument("--seconds", type=float, default=30.0)
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--guided", action="store_true")
    p.add_argument("--rounds", type=int, default=1)
    args = p.parse_args(argv)

    if args.compare and args.dll is None:
        raise SystemExit("--compare requires --dll")
    model, _ = load_bundle(args.model.resolve())
    threshold = rejection_threshold(args.summary.resolve(), args.threshold)
    dll_lib = dll_types = None
    if args.dll is not None:
        dll_lib, dll_types = load_dll(args.dll)
    source = "dll" if args.dll is not None else "pkl"
    if args.compare:
        source = "dll+compare"
    print(f"model={args.model} dll={args.dll} probability_source={source} threshold={threshold}",
          flush=True)
    if args.compare:
        print("compare mode: DLL shown, pkl computed for parity logging", flush=True)

    options = mp.tasks.vision.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_ASSET)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_hands=2,
        min_hand_detection_confidence=args.det_conf,
        min_hand_presence_confidence=args.presence_conf,
        min_tracking_confidence=args.tracking_conf,
    )
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        raise SystemExit(f"Cannot open camera {args.camera}")

    csv_path = timestamped_path(args.out, "guided" if args.guided else "freeform")
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"CSV output: {csv_path}", flush=True)

    counts: Counter[str] = Counter()
    frames = no_hand = frame_tick = 0
    confidences: list[float] = []
    diffs: list[float] = []
    mismatches: list[dict[str, Any]] = []
    started = time.monotonic()
    abort = False

    with csv_path.open("w", newline="", encoding="utf-8") as handle, \
            mp.tasks.vision.HandLandmarker.create_from_options(options) as detector:
        writer = csv.writer(handle)
        writer.writerow(CSV_HEADER)

        def process(bgr: np.ndarray, step: str, ground_truth: str, round_no: int) -> None:
            nonlocal frames, no_hand, frame_tick
            frames += 1
            frame_tick += 1
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            ts_ms = frame_tick * 34
            result = detector.detect_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)), ts_ms)
            feats = features_from_worlds(result.hand_world_landmarks or [])
            row_probs = [""] * 7
            diff = ""
            mismatch = ""
            dll_pred = pkl_pred = ""
            if feats is None:
                no_hand += 1
                label, conf, _ = display_label(np.zeros(7), threshold)
                label = "NO HAND"
            else:
                if dll_lib is not None:
                    shown = dll_proba(dll_lib, dll_types, feats)
                else:
                    shown = pkl_proba(model, feats)
                label, conf, _ = display_label(shown, threshold)
                confidences.append(conf)
                row_probs = [f"{float(v):.9f}" for v in shown]
                if args.compare:
                    pk = pkl_proba(model, feats)
                    d = float(np.max(np.abs(shown - pk)))
                    diffs.append(d)
                    dll_cls = int(np.argmax(shown))
                    pkl_cls = int(np.argmax(pk))
                    same = dll_cls == pkl_cls
                    diff, mismatch = f"{d:.9f}", int(not same)
                    dll_pred, pkl_pred = dll_cls, pkl_cls
                    if not same:
                        mismatches.append({"timestamp_s": round(time.monotonic() - started, 6),
                                           "round": round_no, "step": step,
                                           "dll": dll_cls, "pkl": pkl_cls})
                elif dll_lib is not None:
                    dll_pred = int(np.argmax(shown))
            counts[label.split()[0]] += 1
            writer.writerow([f"{time.monotonic() - started:.6f}", round_no, frame_tick,
                             step, ground_truth, int(feats is not None), source,
                             *row_probs, diff, mismatch, dll_pred, pkl_pred])
            handle.flush()
            draw(bgr, [f"{step} | gt={ground_truth}", label,
                       f"threshold={threshold:.2f} source={source} q=quit"])
            cv2.imshow("hand7 live", bgr)

        if args.guided:
            for rnd in range(1, max(1, args.rounds) + 1):
                for step, gt, seconds in GUIDED_STEPS:
                    ready_start = time.monotonic()
                    while (time.monotonic() - ready_start) < GET_READY_S:
                        ok, bgr = cap.read()
                        if not ok:
                            abort = True
                            break
                        remaining = GET_READY_S - (time.monotonic() - ready_start)
                        draw(bgr, [f"GET READY: {step}", f"{remaining:.1f}s", "q=quit"])
                        cv2.imshow("hand7 live", bgr)
                        if cv2.waitKey(1) & 0xFF == ord("q"):
                            abort = True
                            break
                    if abort:
                        break
                    step_start = time.monotonic()
                    while (time.monotonic() - step_start) < seconds:
                        ok, bgr = cap.read()
                        if not ok:
                            abort = True
                            break
                        process(bgr, step, gt, rnd)
                        if cv2.waitKey(1) & 0xFF == ord("q"):
                            abort = True
                            break
                    if abort:
                        break
                if abort:
                    break
        else:
            while (time.monotonic() - started) < args.seconds:
                ok, bgr = cap.read()
                if not ok:
                    break
                process(bgr, "freeform", "unknown", 0)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    cap.release()
    cv2.destroyAllWindows()
    report = {
        "model": str(args.model), "dll": str(args.dll) if args.dll else None,
        "probability_source": source, "compare": args.compare, "threshold": threshold,
        "guided": args.guided, "rounds": args.rounds if args.guided else None,
        "confidences": {"detection": args.det_conf, "presence": args.presence_conf,
                        "tracking": args.tracking_conf},
        "frames": frames, "no_hand_frames": no_hand,
        "no_hand_percent": (100.0 * no_hand / frames) if frames else None,
        "label_counts": dict(counts), "csv": str(csv_path),
        "mean_prediction_confidence": float(np.mean(confidences)) if confidences else None,
        "max_abs_prob_diff": float(max(diffs)) if diffs else None,
        "class_mismatches": len(mismatches),
        "mismatch_details": mismatches[:20],
        "elapsed_s": time.monotonic() - started,
    }
    json_path = csv_path.with_suffix(".json")
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in
                      ("probability_source", "frames", "no_hand_percent",
                       "max_abs_prob_diff", "class_mismatches", "csv")}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
