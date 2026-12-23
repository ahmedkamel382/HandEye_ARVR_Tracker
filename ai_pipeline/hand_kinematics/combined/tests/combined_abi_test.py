"""Offline ABI + parity smoke test for the combined DLL (no camera).

Skips cleanly when the optional combined DLL is not built or numpy/joblib are
unavailable. Never writes outside this folder.
"""
from __future__ import annotations

import ctypes
import site
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parents[2]
DLL = REPO_ROOT / "assets" / "hand7" / "hand_combined_tracker.dll"
MOCK = ROOT / "tests" / "mock_python"

OK = 0
INVALID = 1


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


def main() -> int:
    if not DLL.is_file():
        print(f"SKIP: combined DLL not present at {DLL}")
        return 0
    try:
        import numpy as np
    except ImportError:
        print("SKIP: numpy not installed")
        return 0

    try:
        lib = ctypes.WinDLL(str(DLL))
    except OSError as exc:
        print(f"SKIP: combined DLL could not be loaded in this interpreter: {exc}")
        return 0
    new = ["hand_combined_version", "hand_combined_abi_version", "hand_combined_error_string",
           "hand_combined_config_default", "hand_combined_result_init", "hand_combined_create",
           "hand_combined_process_bgr", "hand_combined_predict_features", "hand_combined_destroy"]
    old = ["hand_index_version", "hand_index_abi_version", "hand_index_error_string",
           "hand_index_config_default", "hand_index_result_init", "hand_index_create",
           "hand_index_process_bgr", "hand_index_destroy"]
    missing = [n for n in old + new if not hasattr(lib, n)]
    assert not missing, f"missing exports: {missing}"

    lib.hand_combined_abi_version.restype = ctypes.c_uint32
    assert int(lib.hand_combined_abi_version()) == 1
    lib.hand_combined_config_default.argtypes = [ctypes.POINTER(HandCombinedConfig)]
    lib.hand_combined_result_init.argtypes = [ctypes.POINTER(HandCombinedResult)]
    lib.hand_combined_predict_features.argtypes = [
        ctypes.POINTER(ctypes.c_double), ctypes.c_int32, ctypes.POINTER(ctypes.c_double),
        ctypes.c_char_p, ctypes.c_size_t]
    lib.hand_combined_predict_features.restype = ctypes.c_int32

    def call(fn, *args):
        buf = ctypes.create_string_buffer(512)
        code = fn(*args, buf, len(buf))
        return code, buf.value.decode("utf-8", "replace")

    rng = np.random.RandomState(42)
    rows = rng.uniform(0.0, 180.0, size=(512, 24))
    rows[:, 15:] = rng.uniform(0.0, 4.0, size=(512, 9))
    for row in rows:
        a = (ctypes.c_double * 24)(*[float(v) for v in row])
        o = (ctypes.c_double * 7)()
        code, msg = call(lib.hand_combined_predict_features, a, 24, o)
        assert code == OK, msg
        probs = np.asarray(o, dtype=np.float64)
        assert bool(np.isfinite(probs).all()) and abs(float(probs.sum()) - 1.0) < 1e-6

    # Optional sklearn parity when the exact training version is installed.
    try:
        import joblib
        import sklearn
    except ImportError:
        print("PASS combined ABI + feature prediction (sklearn not installed; parity skipped)")
        return 0
    if sklearn.__version__ != "1.6.1":
        print(f"PASS combined ABI + feature prediction (sklearn {sklearn.__version__}; parity skipped)")
        return 0
    model = joblib.load(REPO_ROOT / "assets" / "hand7" / "model_c10.pkl")["model"]
    sk = np.asarray(model.predict_proba(rows), dtype=np.float64)
    preds = []
    for row in rows:
        a = (ctypes.c_double * 24)(*[float(v) for v in row])
        o = (ctypes.c_double * 7)()
        call(lib.hand_combined_predict_features, a, 24, o)
        preds.append(np.asarray(o, dtype=np.float64))
    preds = np.stack(preds)
    assert float(np.abs(preds - sk).max()) < 1e-6
    assert int(np.sum(preds.argmax(axis=1) == sk.argmax(axis=1))) == len(rows)
    print("PASS combined ABI + C10 forest parity")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
