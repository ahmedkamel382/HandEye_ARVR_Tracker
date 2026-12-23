"""Non-camera smoke test: random 24-feature vectors through DLL vs pkl."""
from __future__ import annotations

import argparse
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


from ctypes import c_int32

BASE = BASE
REPO = REPO_ROOT
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(REPO / "ai_pipeline" / "hand_kinematics"))
from hand_features import FEATURE_NAMES, extract_features  # noqa: F401
import export_hand7_dll as E  # noqa: E402


def main() -> None:
    global joblib, np
    import joblib
    import numpy as np
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dll", type=Path, required=True)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--n", type=int, default=50)
    args = p.parse_args()

    bundle = joblib.load(args.model.resolve())
    model = bundle["model"]
    lib, _nf, _nc = E.load_api(args.dll.resolve())
    n_classes_buf = (c_int32 * 8)()
    lib.get_num_class(n_classes_buf)
    if int(lib.get_num_feature()) != len(FEATURE_NAMES) or int(n_classes_buf[0]) != 7:
        raise SystemExit("DLL shape mismatch")
    types = (lib.get_threshold_type().decode("utf-8"), lib.get_leaf_output_type().decode("utf-8"))

    rng = np.random.RandomState(42)
    X = rng.normal(size=(args.n, len(FEATURE_NAMES))).astype(np.float64)
    t0 = time.perf_counter()
    pk = np.asarray(model.predict_proba(X), dtype=np.float64)
    dll = np.stack([E.api_predict(lib, row, 24, 7)
                    for row in X])
    elapsed = time.perf_counter() - t0

    diff = float(np.max(np.abs(dll - pk)))
    matches = int(np.sum(np.argmax(dll, axis=1) == np.argmax(pk, axis=1)))
    result = {
        "vectors": args.n, "max_abs_prob_diff": diff, "class_matches": matches,
        "elapsed_s": elapsed, "dll": str(args.dll), "model": str(args.model),
    }
    print(json.dumps(result, indent=2), flush=True)
    if matches != args.n or diff > 1e-6:
        raise SystemExit("SMOKE FAILED")
    print("SMOKE OK", flush=True)


if __name__ == "__main__":
    main()
