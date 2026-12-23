"""Build a 7-class HaGRID landmark-feature CSV by streaming images from ZIPs.

Classes: no_gesture(0), palm(1), fist(2), dislike(3), like(4), peace(5), one(6).
``orig_label`` preserves the exact HaGRID label so the Kaggle notebook can build
Model A (strict 7 classes) and Model B (12 non-target gestures folded into 0).

No repo files are modified. The 500k ZIP is read with zipfile + cv2.imdecode;
images are never extracted to disk. The job is resumable via a checkpoint file.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

import multiprocessing as mp

# Repo-relative locations (no personal paths). Heavy imports are lazy in main().
REPO_ROOT = Path(__file__).resolve().parents[3]
BASE = REPO_ROOT / "ai_pipeline" / "hand_kinematics" / "hand7"
ASSETS = REPO_ROOT / "assets" / "hand7"
REPO = REPO_ROOT
TMP = BASE.parent
cv2 = None
mp_tasks = None
np = None
ZIP500 = None
CLS150 = None
ZIP_PREFIX = "hagrid-sample-500k-384p"
DET_ROOTS = [
    TMP / "hagrid120k_extracted" / "hagrid-sample-120k-384p",  # source tag: det120k
    TMP / "hagrid30k" / "hagrid-sample-30k-384p",              # source tag: det30k
]

TARGET = ["palm", "fist", "dislike", "like", "peace", "one"]
NON_TARGET = [
    "call", "four", "mute", "ok", "peace_inverted", "rock", "stop",
    "stop_inverted", "three", "three2", "two_up", "two_up_inverted",
]
ALL_LABELS = ["no_gesture"] + TARGET + NON_TARGET
CLASS_IDS = {
    "no_gesture": 0, "palm": 1, "fist": 2, "dislike": 3,
    "like": 4, "peace": 5, "one": 6,
}

for _p in (str(REPO / "ai_pipeline" / "hand_kinematics"),
           str(REPO / "ai_pipeline" / "bridge")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
os.environ["HAND_RUNNING_MODE"] = "IMAGE"
os.environ.pop("HAND_LANDMARK_DIAG", None)

from hand_features import FEATURE_NAMES, extract_features  # noqa: E402

HEADER = ["true_class", "Session", "ImageId", "source", "orig_label", *FEATURE_NAMES]

_WORKER_ZIP: zipfile.ZipFile | None = None
_WORKER_DET: Any = None
# Final config from strategy_test2: square pad 1.00, fallback pad 0.60,
# detection/presence confidence 0.2, tracking 0.5, 224x224, IMAGE mode.
DET_CONF = 0.2
TRACK_CONF = 0.5
PRIMARY_PAD = 1.00
FALLBACK_PAD = 0.60
CENTER_TOL = 0.15
CROP_SIZE = 224


def init_worker(zip_path: str) -> None:
    global _WORKER_ZIP, _WORKER_DET
    options = mp_tasks.tasks.vision.HandLandmarkerOptions(
        base_options=mp_tasks.tasks.BaseOptions(
            model_asset_path=str(REPO / "assets" / "hand_landmarker.task")),
        running_mode=mp_tasks.tasks.vision.RunningMode.IMAGE,
        num_hands=2,
        min_hand_detection_confidence=DET_CONF,
        min_hand_presence_confidence=DET_CONF,
        min_tracking_confidence=TRACK_CONF,
    )
    _WORKER_DET = mp_tasks.tasks.vision.HandLandmarker.create_from_options(options)
    _WORKER_ZIP = zipfile.ZipFile(zip_path)


def crop_geometry(image: np.ndarray, bbox: list[float], pad: float):
    h, w = image.shape[:2]
    x, y, bw, bh = bbox
    side = max(bw, bh) * (1.0 + 2.0 * pad)
    cx, cy = x + bw / 2.0, y + bh / 2.0
    x0 = max(0, int((cx - side / 2.0) * w))
    y0 = max(0, int((cy - side / 2.0) * h))
    x1 = min(w, int((cx + side / 2.0) * w))
    y1 = min(h, int((cy + side / 2.0) * h))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    return image[y0:y1, x0:x1], (x0, y0, x1, y1), (w, h)


def crop_bbox(image: np.ndarray, bbox: list[float], pad: float = PRIMARY_PAD) -> np.ndarray | None:
    """Square context crop (final config: pad 1.00, fallback 0.60)."""
    got = crop_geometry(image, bbox, pad)
    return cv2.resize(got[0], (CROP_SIZE, CROP_SIZE), interpolation=cv2.INTER_AREA) if got else None


def _detect_features(frame_rgb: np.ndarray):
    """Return (features, crop_center) when exactly one hand is detected."""
    result = _WORKER_DET.detect(mp_tasks.Image(
        image_format=mp_tasks.ImageFormat.SRGB,
        data=np.ascontiguousarray(frame_rgb)))
    worlds = result.hand_world_landmarks or []
    imgs = result.hand_landmarks or []
    if len(worlds) != 1 or len(imgs) != 1:
        return None
    pts = np.array([[p.x, p.y, p.z] for p in worlds[0]], dtype=np.float64)
    feats = extract_features(pts)
    if not np.isfinite(feats).all():
        return None
    xs = [p.x for p in imgs[0]]
    ys = [p.y for p in imgs[0]]
    center = ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
    return feats, center


def process_task(task: dict[str, Any]) -> dict[str, Any]:
    key = task["key"]
    label = task["orig_label"]
    try:
        if task["kind"] == "zip_bbox":
            assert _WORKER_ZIP is not None
            with _WORKER_ZIP.open(task["member"]) as handle:
                buf = handle.read()
            arr = np.frombuffer(buf, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        else:
            bgr = cv2.imread(str(task["path"]))
        if bgr is None:
            return {"key": key, "status": "no_image", "label": label}

        feats = None
        bbox = task.get("bbox")
        if bbox is not None:
            wrong = False
            for pad in (PRIMARY_PAD, FALLBACK_PAD):
                got = crop_geometry(bgr, bbox, pad)
                if got is None:
                    continue
                crop, (x0, y0, x1, y1), (iw, ih) = got
                rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
                frame = cv2.resize(rgb, (CROP_SIZE, CROP_SIZE), interpolation=cv2.INTER_AREA)
                detected = _detect_features(frame)
                if detected is None:
                    continue
                feats, crop_center = detected
                # Map crop-normalized center back to the full image before comparing.
                full_center = ((x0 + crop_center[0] * (x1 - x0)) / iw,
                               (y0 + crop_center[1] * (y1 - y0)) / ih)
                bx, by, bw, bh = bbox
                label_center = (bx + bw / 2.0, by + bh / 2.0)
                if float(np.hypot(full_center[0] - label_center[0],
                                  full_center[1] - label_center[1])) > CENTER_TOL:
                    wrong = True
                    continue
                break
            if feats is None:
                return {"key": key, "status": "wrong_hand" if wrong else "no_hand",
                        "label": label}
        else:
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            frame = cv2.resize(rgb, (CROP_SIZE, CROP_SIZE), interpolation=cv2.INTER_AREA)
            detected = _detect_features(frame)
            if detected is None:
                return {"key": key, "status": "no_hand", "label": label}
            feats = detected[0]

        row = {
            "true_class": label,
            "Session": task["Session"],
            "ImageId": task["ImageId"],
            "source": task["source"],
            "orig_label": label,
        }
        row.update({name: float(value) for name, value in zip(FEATURE_NAMES, feats.tolist())})
        return {"key": key, "status": "ok", "label": label, "row": row}
    except Exception as exc:  # noqa: BLE001 - log, never abort the long job
        return {"key": key, "status": "error", "label": label,
                "detail": f"{type(exc).__name__}: {exc}"[:300]}


_USER_ID_MAP: dict[str, str] | None = None


def load_user_id_map() -> dict[str, str]:
    """Exact ImageId -> user_id lookup shared by all four HaGRID subsets."""
    global _USER_ID_MAP
    if _USER_ID_MAP is not None:
        return _USER_ID_MAP
    mapping: dict[str, str] = {}
    with zipfile.ZipFile(ZIP500) as zf:
        for name in zf.namelist():
            if name.startswith(f"{ZIP_PREFIX}/ann_train_val/") and name.endswith(".json"):
                ann = json.loads(zf.read(name).decode("utf-8"))
                for img, entry in ann.items():
                    uid = entry.get("user_id")
                    if uid:
                        mapping[img] = str(uid)
    for root in DET_ROOTS:
        ann_dir = root / "ann_train_val"
        if not ann_dir.is_dir():
            continue
        for path in ann_dir.glob("*.json"):
            ann = load_json(path)
            for img, entry in ann.items():
                uid = entry.get("user_id")
                if uid:
                    mapping[img] = str(uid)
    _USER_ID_MAP = mapping
    print(f"user_id map entries={len(mapping)}", flush=True)
    return mapping


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def zip_annotation_tasks(label: str, wanted: str, ts_start: int) -> Iterable[dict[str, Any]]:
    member = f"{ZIP_PREFIX}/ann_train_val/{label}.json"
    with zipfile.ZipFile(ZIP500) as zf:
        ann = json.loads(zf.read(member).decode("utf-8"))
    ts = ts_start
    for img_id, entry in ann.items():
        bboxes = entry.get("bboxes", [])
        labels = entry.get("labels", [])
        user = str(entry.get("user_id", "unknown"))
        for idx, lab in enumerate(labels):
            if lab != wanted:
                continue
            ts += 1
            yield {
                "key": f"zip500|{img_id}|{idx}|{wanted}",
                "kind": "zip_bbox",
                "member": f"{ZIP_PREFIX}/hagrid_500k/train_val_{label}/{img_id}.jpg",
                "bbox": bboxes[idx],
                "ImageId": img_id,
                "Session": user,
                "source": "zip500",
                "orig_label": wanted,
                "ts": ts,
            }


def disk_classification_tasks(label: str, ts_start: int) -> Iterable[dict[str, Any]]:
    folder = CLS150 / label
    if not folder.is_dir():
        return
    user_map = load_user_id_map()
    ts = ts_start
    for path in sorted(folder.glob("*.*")):
        if not path.is_file():
            continue
        ts += 1
        yield {
            "key": f"cls150|{path.stem}|{label}",
            "kind": "disk_image",
            "path": str(path),
            "bbox": None,
            "ImageId": path.stem,
            "Session": user_map.get(path.stem, f"unknown_{path.stem}"),
            "source": "cls150",
            "orig_label": label,
            "ts": ts,
        }


def disk_detection_tasks(label: str, ts_start: int) -> Iterable[dict[str, Any]]:
    ts = ts_start
    for root in DET_ROOTS:
        if not root.is_dir():
            continue
        source_tag = "det120k" if "120k" in root.name else "det30k"
        ann_dir = root / "ann_train_val"
        ann_path = ann_dir / f"{label}.json"
        ann = load_json(ann_path) if ann_path.is_file() else {}
        folders = sorted(d for d in root.rglob(f"train_val_{label}") if d.is_dir())
        for folder in folders:
            for path in sorted(folder.glob("*.jpg")):
                img_id = path.stem
                entry = ann.get(img_id, {})
                bboxes = entry.get("bboxes", [])
                labels = entry.get("labels", [])
                user = str(entry.get("user_id", "unknown"))
                indices = [i for i, lab in enumerate(labels) if lab == label]
                if not indices:
                    indices = [0] if bboxes else []
                for idx in indices:
                    if idx >= len(bboxes):
                        continue
                    ts += 1
                    yield {
                        "key": f"{source_tag}|{img_id}|{idx}|{label}",
                        "kind": "disk_bbox",
                        "path": str(path),
                        "bbox": bboxes[idx],
                        "ImageId": img_id,
                        "Session": user,
                        "source": source_tag,
                        "orig_label": label,
                        "ts": ts,
                    }


def disk_detection_no_gesture_tasks(ts_start: int) -> Iterable[dict[str, Any]]:
    """Real no_gesture bboxes from the 30k/120k detection subsets."""
    user_map = load_user_id_map()
    ts = ts_start
    for root in DET_ROOTS:
        source_tag = "det120k" if "120k" in root.name else "det30k"
        ann_dir = root / "ann_train_val"
        if not ann_dir.is_dir():
            continue
        image_index: dict[str, Path] = {}
        for path in root.rglob("*.jpg"):
            image_index.setdefault(path.stem, path)
        seen: set[tuple[str, int]] = set()
        for path in sorted(ann_dir.glob("*.json")):
            for img_id, entry in load_json(path).items():
                bboxes = entry.get("bboxes", [])
                labels = entry.get("labels", [])
                user = str(entry.get("user_id") or user_map.get(img_id, f"unknown_{img_id}"))
                image_path = image_index.get(img_id)
                if image_path is None:
                    continue
                for idx, lab in enumerate(labels):
                    if lab != "no_gesture" or idx >= len(bboxes) or (img_id, idx) in seen:
                        continue
                    seen.add((img_id, idx))
                    ts += 1
                    yield {
                        "key": f"{source_tag}|{img_id}|{idx}|no_gesture",
                        "kind": "disk_bbox",
                        "path": str(image_path),
                        "bbox": bboxes[idx],
                        "ImageId": img_id,
                        "Session": user,
                        "source": source_tag,
                        "orig_label": "no_gesture",
                        "ts": ts,
                    }


def feature_hash(row: dict[str, Any]) -> str:
    payload = "|".join(f"{float(row[n]):.12f}" for n in FEATURE_NAMES)
    return hashlib.sha1(payload.encode("ascii")).hexdigest()


def read_checkpoint(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    with path.open(newline="", encoding="utf-8") as handle:
        return {r["key"]: r["status"] for r in csv.DictReader(handle)}


def read_existing_keys(csv_path: Path) -> dict[str, set[Any]]:
    """Global (ImageId, orig_label) identity and feature hashes from the existing CSV."""
    pairs: set[tuple[str, str]] = set()
    hashes: set[str] = set()
    if csv_path.is_file():
        with csv_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                pairs.add((row["ImageId"], row["orig_label"]))
                hashes.add(feature_hash({name: row[name] for name in FEATURE_NAMES}))
    return {"pairs": pairs, "hashes": hashes}


def build_tasks(args: argparse.Namespace, done: dict[str, str]) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    seen_label_image: set[tuple[str, str]] = set()

    def add(items: Iterable[dict[str, Any]], cap: int | None = None) -> int:
        added = 0
        for item in items:
            if cap is not None and added >= cap:
                break
            pair = (item["ImageId"], item["orig_label"])
            if pair in seen_label_image or item["key"] in done:
                continue
            seen_label_image.add(pair)
            tasks.append(item)
            added += 1
            if args.max_images and len(tasks) >= args.max_images:
                return added
        return added

    ts = 1_000_000
    # Phase 1: all six target gestures from every available source.
    for label in TARGET:
        add(zip_annotation_tasks(label, label, ts), args.limit_target_per_class)
        ts += 500_000
        add(disk_classification_tasks(label, ts), args.limit_target_per_class)
        ts += 500_000
        add(disk_detection_tasks(label, ts), args.limit_target_per_class)
        ts += 500_000

    if args.max_images and len(tasks) >= args.max_images:
        return tasks[: args.max_images]

    # Phase 2a: REAL no_gesture, extracted generously. No downsampling here;
    # balancing happens later in kaggle_train_hand7.py on successful rows only.
    ng_items: list[dict[str, Any]] = []
    ng_items.extend(disk_classification_tasks("no_gesture", ts))
    ts += 500_000
    ng_items.extend(disk_detection_no_gesture_tasks(ts))
    ts += 500_000
    for label in [lbl for lbl in ALL_LABELS if lbl != "no_gesture"]:
        try:
            ng_items.extend(zip_annotation_tasks(label, "no_gesture", ts))
        except KeyError:
            continue
        ts += 500_000
    random.Random(42).shuffle(ng_items)
    added_ng = add(ng_items)
    print(f"no_gesture tasks added={added_ng} (no on-the-fly cap)", flush=True)

    # Phase 2b: all 12 non-target gestures, kept under their own orig_label so
    # the Kaggle balancing step can spread them instead of one dominating.
    if not args.skip_non_target:
        nt_items: list[dict[str, Any]] = []
        for label in NON_TARGET:
            nt_items.extend(disk_classification_tasks(label, ts))
            ts += 500_000
        random.Random(43).shuffle(nt_items)
        added_nt = add(nt_items)
        print(f"non_target tasks added={added_nt} (no on-the-fly cap)", flush=True)

    if args.max_images:
        return tasks[: args.max_images]
    return tasks


def main(argv: list[str] | None = None) -> int:
    global cv2, mp_tasks, np, ZIP500, CLS150
    import cv2
    import mediapipe as mp_tasks
    import numpy as np
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip500", type=Path, default=None, help="HaGRID 500k sample ZIP")
    parser.add_argument("--cls150", type=Path, default=None, help="HaGRID classification 150k root")
    parser.add_argument("--out", type=Path, default=TMP / "hand7" / "hand7_features.csv")
    parser.add_argument("--checkpoint", type=Path, default=TMP / "hand7" / "hand7_checkpoint.csv")
    parser.add_argument("--log", type=Path, default=TMP / "hand7" / "hand7_extraction_log.json")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=2000)
    parser.add_argument("--limit-target-per-class", type=int, default=None)
    parser.add_argument("--max-images", type=int, default=None,
                        help="Smoke-test limit; not for the real run")
    parser.add_argument("--skip-non-target", action="store_true")
    args = parser.parse_args(argv)
    ZIP500 = args.zip500
    CLS150 = args.cls150

    args.out.parent.mkdir(parents=True, exist_ok=True)
    done = read_checkpoint(args.checkpoint)
    existing = read_existing_keys(args.out)
    tasks = build_tasks(args, done)
    pending: list[dict[str, Any]] = []
    skipped_done = 0
    skipped_identity = 0
    for task in tasks:
        if task["key"] in done:
            skipped_done += 1
            continue
        if (task["ImageId"], task["orig_label"]) in existing["pairs"]:
            skipped_identity += 1
            continue
        pending.append(task)
    print(f"tasks={len(tasks)} pending={len(pending)} done={len(done)} "
          f"skipped_identity={skipped_identity} skipped_done={skipped_done}", flush=True)

    if not args.out.is_file():
        with args.out.open("w", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerow(HEADER)

    statuses: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    added_rows = 0
    feature_hashes: set[str] = set(existing["hashes"])
    skipped_feature = 0
    with args.checkpoint.open("a", newline="", encoding="utf-8") as ck:
        ck_writer = csv.writer(ck)
        if not done:
            ck_writer.writerow(["key", "status"])
        ctx = mp.get_context("spawn")
        with ctx.Pool(processes=args.workers, initializer=init_worker,
                      initargs=(str(ZIP500),)) as pool:
            for start in range(0, len(pending), args.batch_size):
                batch = pending[start:start + args.batch_size]
                results = pool.map(process_task, batch, chunksize=8)
                with args.out.open("a", newline="", encoding="utf-8") as out_handle:
                    writer = csv.writer(out_handle)
                    for result in results:
                        statuses[result["status"]] += 1
                        if result["status"] != "ok":
                            failures[result["label"]] += 1
                        else:
                            digest = feature_hash(result["row"])
                            if digest in feature_hashes:
                                statuses["duplicate_features"] += 1
                                skipped_feature += 1
                            else:
                                feature_hashes.add(digest)
                                writer.writerow([result["row"][name] for name in HEADER])
                                added_rows += 1
                        ck_writer.writerow([result["key"], result["status"]])
                ck.flush()
                print(f"processed={min(start + len(batch), len(pending))}/{len(pending)} "
                      f"rows={added_rows} ok={statuses['ok']} fail={sum(failures.values())}", flush=True)

    log = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "output": str(args.out),
        "tasks": len(tasks),
        "pending": len(pending),
        "rows_written": added_rows,
        "statuses": dict(statuses),
        "failed_by_label": dict(failures),
        "skipped_checkpoint": skipped_done,
        "skipped_cross_source_identity": skipped_identity,
        "skipped_feature_hash": skipped_feature,
        "workers": args.workers,
        "balancing": "deferred to kaggle_train_hand7.py (on successful rows only)",
        "detector": {"confidence": DET_CONF, "tracking_confidence": TRACK_CONF,
                     "primary_pad": PRIMARY_PAD, "fallback_pad": FALLBACK_PAD,
                     "crop_size": CROP_SIZE, "center_tolerance": CENTER_TOL},
        "feature_count": len(FEATURE_NAMES),
    }
    args.log.write_text(json.dumps(log, indent=2) + "\n", encoding="utf-8")
    counts = Counter()
    with args.out.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            counts[row["orig_label"]] += 1
    print(json.dumps({"log": str(args.log), "class_counts": dict(counts),
                      "statuses": dict(statuses)}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
