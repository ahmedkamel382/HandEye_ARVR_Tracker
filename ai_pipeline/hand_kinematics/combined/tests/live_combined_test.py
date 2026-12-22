"""Guided webcam test for hand_gesture_index_combined.dll (run by the user).

Shows the gesture label/probabilities and the pointer from the two assigned hands.
All outputs stay under ai_pipeline/hand_kinematics/combined/live_runs/.

Keys: q = quit, s = save a marker row, l = show left/right hand labels in use.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import os
import site
import sys
import time
from pathlib import Path

cv2 = None
np = None

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parents[2]
DLL = REPO_ROOT / "assets" / "hand7" / "hand_combined_tracker.dll"
PYTHON_DIR = ROOT / "python"
MODEL_PATH = REPO_ROOT / "assets" / "hand_landmarker.task"
SITE_PACKAGES = Path(site.getsitepackages()[0])
CLASS_NAMES = {0: "no_gesture", 1: "palm", 2: "fist", 3: "dislike",
               4: "like", 5: "peace", 6: "one"}
HAND_CHOICES = {"auto": 0, "left": 1, "right": 2}

OK = 0


class HandCombinedConfig(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("abi_version", ctypes.c_uint32),
        ("python_dir", ctypes.c_char_p), ("site_packages_dir", ctypes.c_char_p),
        ("model_path", ctypes.c_char_p),
        ("tracking_region", ctypes.c_float * 4), ("smoothing_alpha", ctypes.c_float),
        ("min_hand_detection_confidence", ctypes.c_float),
        ("min_hand_presence_confidence", ctypes.c_float),
        ("min_tracking_confidence", ctypes.c_float),
        ("gesture_hand", ctypes.c_int32), ("tracking_hand", ctypes.c_int32),
        ("rejection_threshold", ctypes.c_double), ("debounce_frames", ctypes.c_int32),
    ]


class HandCombinedResult(ctypes.Structure):
    _fields_ = [
        ("struct_size", ctypes.c_uint32), ("gesture_valid", ctypes.c_int32),
        ("p", ctypes.c_double * 7), ("gesture_label", ctypes.c_int32),
        ("gesture_confidence", ctypes.c_double), ("gesture_hand", ctypes.c_int32),
        ("pointer_valid", ctypes.c_int32),
        ("x", ctypes.c_double), ("y", ctypes.c_double),
        ("camera_x", ctypes.c_double), ("camera_y", ctypes.c_double),
        ("tracking_hand", ctypes.c_int32), ("status", ctypes.c_int32),
    ]


def load_dll():
    lib = ctypes.WinDLL(str(DLL))
    lib.hand_combined_version.restype = ctypes.c_char_p
    lib.hand_combined_config_default.argtypes = [ctypes.POINTER(HandCombinedConfig)]
    lib.hand_combined_result_init.argtypes = [ctypes.POINTER(HandCombinedResult)]
    lib.hand_combined_create.argtypes = [ctypes.POINTER(HandCombinedConfig),
                                         ctypes.POINTER(ctypes.c_void_p),
                                         ctypes.c_char_p, ctypes.c_size_t]
    lib.hand_combined_create.restype = ctypes.c_int32
    lib.hand_combined_process_bgr.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8),
                                              ctypes.c_int32, ctypes.c_int32, ctypes.c_int32,
                                              ctypes.POINTER(HandCombinedResult),
                                              ctypes.c_char_p, ctypes.c_size_t]
    lib.hand_combined_process_bgr.restype = ctypes.c_int32
    lib.hand_combined_destroy.argtypes = [ctypes.c_void_p]
    lib.hand_combined_predict_features.argtypes = [
        ctypes.POINTER(ctypes.c_double), ctypes.c_int32, ctypes.POINTER(ctypes.c_double),
        ctypes.c_char_p, ctypes.c_size_t]
    lib.hand_combined_predict_features.restype = ctypes.c_int32
    return lib


def call(lib, fn, *args):
    buf = ctypes.create_string_buffer(512)
    code = fn(*args, buf, len(buf))
    if code != OK:
        raise RuntimeError(f"{fn.__name__} failed ({code}): {buf.value.decode('utf-8', 'replace')}")
    return code


def main() -> int:
    global cv2, np
    import cv2
    import numpy as np
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--gesture-hand", choices=sorted(HAND_CHOICES), default="left",
                   help="which hand drives gesture recognition (default: left)")
    p.add_argument("--tracking-hand", choices=sorted(HAND_CHOICES), default="right",
                   help="which hand drives the pointer (default: right)")
    p.add_argument("--threshold", type=float, default=0.75)
    p.add_argument("--debounce", type=int, default=5)
    p.add_argument("--seconds", type=float, default=0.0, help="0 = until 'q'")
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args()

    for path in (DLL, PYTHON_DIR / "combined_hands.py", MODEL_PATH):
        if not path.is_file():
            raise SystemExit(f"missing required file: {path}")

    lib = load_dll()
    cfg = HandCombinedConfig()
    lib.hand_combined_config_default(ctypes.byref(cfg))
    cfg.python_dir = os.fsencode(str(PYTHON_DIR))
    cfg.site_packages_dir = os.fsencode(str(SITE_PACKAGES))
    cfg.model_path = os.fsencode(str(MODEL_PATH))
    cfg.gesture_hand = HAND_CHOICES[args.gesture_hand]
    cfg.tracking_hand = HAND_CHOICES[args.tracking_hand]
    cfg.rejection_threshold = float(args.threshold)
    cfg.debounce_frames = int(args.debounce)

    tracker = ctypes.c_void_p()
    call(lib, lib.hand_combined_create, ctypes.byref(cfg), ctypes.byref(tracker))
    print(f"dll={DLL.name} v={lib.hand_combined_version().decode()} "
          f"gesture_hand={args.gesture_hand} tracking_hand={args.tracking_hand} "
          f"threshold={args.threshold:.2f} debounce={args.debounce}", flush=True)
    print("starting camera; press q to quit, s to mark, l to toggle hand labels", flush=True)

    out_dir = args.out.parent if args.out is not None and args.out.parent != Path(".") else ROOT / "live_runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    csv_path = out_dir / f"{(args.out.stem if args.out else 'combined_live')}_{stamp}.csv"
    header = ["t_s", "frame", "gesture_label", "gesture_name", "confidence",
              "gesture_valid", "gesture_hand", "tracking_hand", "pointer_valid",
              "x", "y", "x_display", "y_display",
              "camera_x", "camera_y"] + [f"p{i}" for i in range(7)]

    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        raise SystemExit(f"cannot open camera {args.camera}")
    start = time.perf_counter()
    frame_no = 0
    show_labels = True
    try:
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(header)
            while True:
                ok, frame = cap.read()
                if not ok:
                    print("camera returned no frame", flush=True)
                    break
                frame = np.ascontiguousarray(frame)
                h, w = frame.shape[:2]
                result = HandCombinedResult()
                lib.hand_combined_result_init(ctypes.byref(result))
                call(lib, lib.hand_combined_process_bgr, tracker,
                     frame.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
                     w, h, frame.strides[0], ctypes.byref(result))

                label = int(result.gesture_label)
                if label == -1:
                    name = "NO HAND"          # gesture hand absent, not class no_gesture
                    gesture_color = (0, 0, 255)
                else:
                    name = CLASS_NAMES.get(label, f"class{label}")
                    gesture_color = (0, 255, 0)

                # DLL returns x in its internally mirrored frame; draw the dot
                # at (1-x) on the raw unmirrored preview so it follows the finger.
                display_x = 1.0 - result.x
                display_y = result.y
                writer.writerow([round(time.perf_counter() - start, 3), frame_no,
                                 label, name, round(result.gesture_confidence, 5),
                                 result.gesture_valid, result.gesture_hand, result.tracking_hand,
                                 result.pointer_valid,
                                 round(result.x, 5), round(result.y, 5),
                                 round(display_x, 5), round(display_y, 5),
                                 round(result.camera_x, 5), round(result.camera_y, 5)]
                                + [round(v, 6) for v in result.p])

                view = frame
                cv2.putText(view, f"gesture: {name}  {result.gesture_confidence:.2f}",
                            (20, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.9, gesture_color, 2)
                if show_labels:
                    gh = {0: "-", 1: "LEFT", 2: "RIGHT"}.get(result.gesture_hand, "?")
                    th = {0: "-", 1: "LEFT", 2: "RIGHT"}.get(result.tracking_hand, "?")
                    cv2.putText(view, f"gesture hand: {gh}   tracking hand: {th}",
                                (20, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
                if result.pointer_valid:
                    cx, cy = int(display_x * w), int(display_y * h)
                    cv2.circle(view, (cx, cy), 10, (0, 0, 255), -1)
                    cv2.putText(view, f"pointer {display_x:.2f},{display_y:.2f}",
                                (20, 105), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
                else:
                    cv2.putText(view, "pointer LOST", (20, 105),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
                cv2.putText(view, "q quit | s mark | l labels", (20, h - 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
                cv2.imshow("combined hand gesture + pointer", view)
                frame_no += 1

                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                if key == ord("l"):
                    show_labels = not show_labels
                if key == ord("s"):
                    writer.writerow(["MARK", frame_no])
                if args.seconds > 0 and time.perf_counter() - start >= args.seconds:
                    break
    finally:
        cap.release()
        cv2.destroyAllWindows()
        lib.hand_combined_destroy(tracker)
        print(f"CSV: {csv_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
