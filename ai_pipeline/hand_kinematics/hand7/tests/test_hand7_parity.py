"""Optional parity test: shipped DLL vs model_s5.pkl.

The DLL-only checks always run. The sklearn comparison skips itself unless the
exact training version (1.6.1) is installed, because CI uses Python 3.11 and may
not ship scikit-learn at all.
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
DLL = REPO_ROOT / "assets" / "hand7" / "hand_gesture_7class_s5.dll"
MODEL = REPO_ROOT / "assets" / "hand7" / "model_s5.pkl"

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows DLL")


def _dll_probabilities(np, rows):
    lib = ctypes.WinDLL(str(DLL))
    lib.predict.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    out = []
    for row in rows:
        entry = (ctypes.c_double * 24)(*[float(v) for v in row])
        result = (ctypes.c_double * 7)()
        lib.predict(ctypes.cast(entry, ctypes.c_void_p), 0,
                    ctypes.cast(result, ctypes.c_void_p))
        out.append(np.asarray(result, dtype=np.float64))
    return np.stack(out)


def test_dll_outputs_are_valid():
    np = pytest.importorskip("numpy")
    rng = np.random.RandomState(42)
    rows = rng.uniform(0.0, 180.0, size=(64, 24))
    rows[:, 15:] = rng.uniform(0.0, 4.0, size=(64, 9))
    probs = _dll_probabilities(np, rows)
    assert probs.shape == (64, 7)
    assert bool(np.isfinite(probs).all())
    assert bool((probs >= 0).all())
    assert float(np.abs(probs.sum(axis=1) - 1.0).max()) < 1e-6


def test_parity_with_sklearn_when_available():
    np = pytest.importorskip("numpy")
    sklearn = pytest.importorskip("sklearn")
    if sklearn.__version__ != "1.6.1":
        pytest.skip(f"model trained with sklearn 1.6.1, found {sklearn.__version__}")
    joblib = pytest.importorskip("joblib")
    rng = np.random.RandomState(7)
    rows = rng.uniform(0.0, 180.0, size=(256, 24))
    rows[:, 15:] = rng.uniform(0.0, 4.0, size=(256, 9))
    model = joblib.load(MODEL)["model"]
    expected = np.asarray(model.predict_proba(rows), dtype=np.float64)
    actual = _dll_probabilities(np, rows)
    assert float(np.abs(actual - expected).max()) < 1e-6
    assert int(np.sum(actual.argmax(axis=1) == expected.argmax(axis=1))) == len(rows)
