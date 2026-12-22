"""Re-export the shipped 7-class S5 model to a Windows x64 standalone DLL.

The generated C is patched so each input feature is rounded to float32 before
tree traversal, exactly as scikit-learn does internally. This is the fix that
produced the shipped ``assets/hand7/hand_gesture_7class_s5.dll``.

Usage (from the repo root):
    python ai_pipeline/hand_kinematics/hand7/export_hand7_dll.py \
        --model assets/hand7/model_s5.pkl --out <temp-dir> --json <report.json>

Heavy dependencies (numpy, joblib, sklearn, treelite, tl2cgen) are imported
inside main() so this module is safe to import in minimal CI environments.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
ASSETS = REPO_ROOT / "assets" / "hand7"
ROUND_SNIPPET = (
    "  /* scikit-learn casts inputs to float32 internally; match it exactly. */\n"
    "  for (int _fi = 0; _fi < 24; ++_fi) {\n"
    "    double _fv = data[_fi].fvalue;\n"
    "    if (_fv == _fv) data[_fi].fvalue = (double)(float)_fv;\n"
    "  }\n"
)
UNIT_RE = re.compile(r"(void predict_unit\d+\(union Entry\* data, double\* result\) \{\n)")


class Entry(ctypes.Union):
    _fields_ = [("missing", ctypes.c_int32), ("fvalue", ctypes.c_double), ("qvalue", ctypes.c_int32)]


def import_tl2cgen() -> Any:
    """Import tl2cgen despite its hard-coded, missing <venv>/Library/bin path."""
    import os
    real_add = os.add_dll_directory

    def guarded(path: str):
        return real_add(path) if os.path.isdir(path) else None

    try:
        os.add_dll_directory = guarded
        import sklearn  # noqa: F401  (provides the bundled VCOMP140 runtime)
        import numpy as _np
        import treelite
        import tl2cgen
        from treelite.sklearn.importer import ArrayOfArrays as _AoA

        def _add(self, array, *, expected_shape=None):
            if self.dtype != "void":
                assert array.dtype == self.dtype
            if expected_shape:
                assert array.shape == expected_shape
            self.collection.append(_np.array(array, copy=True, dtype=self.dtype, order="C"))

        _AoA.add = _add
        return treelite, tl2cgen
    finally:
        os.add_dll_directory = real_add


def patch_generated_c(folder: Path) -> int:
    """Insert the float32 rounding loop at the top of every generated unit."""
    patched = 0
    for path in sorted(folder.glob("tu*.c")):
        text = path.read_text(encoding="utf-8")
        new, count = UNIT_RE.subn(lambda m: m.group(1) + ROUND_SNIPPET, text)
        if count == 0:
            raise RuntimeError(f"no predict_unit function in {path.name}")
        path.write_text(new, encoding="utf-8")
        patched += count
    return patched


def api_predict(lib: ctypes.WinDLL, row: Any, n_features: int, n_classes: int) -> Any:
    import numpy as np
    entry = (ctypes.c_double * n_features)(*[float(v) for v in row])
    out = (ctypes.c_double * n_classes)()
    lib.predict(ctypes.cast(entry, ctypes.c_void_p), 0, ctypes.cast(out, ctypes.c_void_p))
    return np.asarray(out, dtype=np.float64)


def load_api(path: Path):
    lib = ctypes.WinDLL(str(path))
    for name in ("predict", "get_num_feature", "get_num_target", "get_num_class",
                 "get_threshold_type", "get_leaf_output_type"):
        if not hasattr(lib, name):
            raise RuntimeError(f"missing DLL export: {name}")
    lib.get_num_feature.restype = ctypes.c_int32
    lib.get_num_target.restype = ctypes.c_int32
    lib.get_num_class.argtypes = [ctypes.POINTER(ctypes.c_int32)]
    lib.get_threshold_type.restype = ctypes.c_char_p
    lib.get_leaf_output_type.restype = ctypes.c_char_p
    lib.predict.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    n_features = int(lib.get_num_feature())
    n_targets = int(lib.get_num_target())
    count = (ctypes.c_int32 * 8)()
    lib.get_num_class(count)
    n_classes = int(count[0])
    if (n_features, n_targets, n_classes) != (24, 1, 7):
        raise RuntimeError(f"unexpected DLL shape: {n_features}/{n_targets}/{n_classes}")
    types = (lib.get_threshold_type().decode(), lib.get_leaf_output_type().decode())
    if types != ("float64", "float64"):
        raise RuntimeError(f"unexpected DLL types: {types}")
    return lib, n_features, n_classes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=ASSETS / "model_s5.pkl")
    parser.add_argument("--out", type=Path, default=None, help="output folder (default: a temp folder)")
    parser.add_argument("--vectors", type=int, default=4300)
    parser.add_argument("--json", type=Path, default=None, help="optional parity report path")
    args = parser.parse_args()

    import joblib
    import numpy as np
    import sklearn
    treelite, tl2cgen = import_tl2cgen()
    bundle = joblib.load(args.model.resolve())
    if not isinstance(bundle, dict) or "model" not in bundle:
        raise SystemExit("model must be a bundle with a 'model' key")
    model = bundle["model"]
    if int(model.n_features_in_) != 24 or [int(c) for c in model.classes_] != list(range(7)):
        raise SystemExit("model must have 24 features and classes 0..6")

    out_dir = args.out.resolve() if args.out is not None else Path(
        __import__("tempfile").mkdtemp(prefix="hand7-export-"))
    out_dir.mkdir(parents=True, exist_ok=True)
    dll = out_dir / "hand_gesture_7class_reexport.dll"
    cdir = out_dir / "generated_c"
    cdir.mkdir(parents=True, exist_ok=True)

    started = time.perf_counter()
    tl_model = treelite.sklearn.import_model(model)
    tl2cgen.generate_c_code(tl_model, dirpath=str(cdir), params={"parallel_comp": 8})
    patched = patch_generated_c(cdir)
    built = Path(tl2cgen.create_shared(toolchain="msvc", dirpath=str(cdir)))
    if not built.is_file():
        built = next(cdir.glob("*.dll"))
    if built.resolve() != dll.resolve():
        dll.write_bytes(built.read_bytes())

    # Deterministic 24-feature vectors in the same scale as the real pipeline.
    rng = np.random.RandomState(42)
    features = rng.uniform(0.0, 180.0, size=(args.vectors, 24))
    features[:, 15:] = rng.uniform(0.0, 4.0, size=(args.vectors, 9))

    lib, nf, nc = load_api(dll)
    dll_probs = np.stack([api_predict(lib, row, nf, nc) for row in features])
    sk_probs = np.asarray(model.predict_proba(features), dtype=np.float64)
    max_err = float(np.abs(dll_probs - sk_probs).max())
    matches = int(np.sum(np.argmax(dll_probs, axis=1) == np.argmax(sk_probs, axis=1)))

    agreement = None
    shipped = ASSETS / "hand_gesture_7class_s5.dll"
    if shipped.is_file():
        orig, onf, onc = load_api(shipped)
        orig_probs = np.stack([api_predict(orig, row, onf, onc) for row in features])
        agreement = {
            "class_agreement": int(np.sum(np.argmax(dll_probs, axis=1) == np.argmax(orig_probs, axis=1))),
            "max_abs_probability_difference": float(np.abs(dll_probs - orig_probs).max()),
        }

    report = {
        "model": str(args.model), "exported_dll": str(dll),
        "dll_sha256": __import__("hashlib").sha256(dll.read_bytes()).hexdigest(),
        "sklearn_version": sklearn.__version__,
        "treelite_version": treelite.__version__, "tl2cgen_version": tl2cgen.__version__,
        "patched_units": patched, "vectors": args.vectors,
        "max_abs_error_vs_sklearn": max_err,
        "class_matches_vs_sklearn": f"{matches}/{args.vectors}",
        "vs_shipped_dll": agreement,
        "export_seconds": round(time.perf_counter() - started, 1),
    }
    text = json.dumps(report, indent=2) + "\n"
    if args.json is not None:
        args.json.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
