"""Loader/ABI test for the shipped 7-class DLL (ctypes only, always runs on Windows)."""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
DLL = REPO_ROOT / "assets" / "hand7" / "hand_gesture_7class_s5.dll"

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows DLL")


def test_dll_exists():
    assert DLL.is_file() and DLL.stat().st_size > 0


def test_six_public_symbols_and_contract():
    lib = ctypes.WinDLL(str(DLL))
    for name in ("predict", "get_num_feature", "get_num_target", "get_num_class",
                 "get_threshold_type", "get_leaf_output_type"):
        assert hasattr(lib, name), f"missing export: {name}"
    lib.get_num_feature.restype = ctypes.c_int32
    lib.get_num_target.restype = ctypes.c_int32
    lib.get_num_class.argtypes = [ctypes.POINTER(ctypes.c_int32)]
    lib.get_threshold_type.restype = ctypes.c_char_p
    lib.get_leaf_output_type.restype = ctypes.c_char_p
    assert int(lib.get_num_feature()) == 24
    assert int(lib.get_num_target()) == 1
    count = (ctypes.c_int32 * 8)()
    lib.get_num_class(count)
    assert int(count[0]) == 7
    assert lib.get_threshold_type().decode() == "float64"
    assert lib.get_leaf_output_type().decode() == "float64"


def test_predict_writes_seven_probabilities():
    np = pytest.importorskip("numpy")
    lib = ctypes.WinDLL(str(DLL))
    lib.predict.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    row = np.linspace(0.0, 1.0, 24, dtype=np.float64)
    entry = (ctypes.c_double * 24)(*[float(v) for v in row])
    out = (ctypes.c_double * 7)()
    lib.predict(ctypes.cast(entry, ctypes.c_void_p), 0, ctypes.cast(out, ctypes.c_void_p))
    probabilities = np.asarray(out, dtype=np.float64)
    assert probabilities.shape == (7,)
    assert bool(np.isfinite(probabilities).all())
    assert abs(float(probabilities.sum()) - 1.0) < 1e-6
