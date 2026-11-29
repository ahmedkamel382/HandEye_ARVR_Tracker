"""Fixture matrix for HandLandmarkExtractor packing (NEW A / NEW B). Run: python -m pytest ai_pipeline/tests -q
MediaPipe is stubbed: only the validation/packing path is exercised."""
import os, sys, types
import numpy as np
try:
    import mediapipe  # noqa: F401  (use the real library when installed so the stubs never shadow it)
except ImportError:
    sys.modules.setdefault("mediapipe", types.ModuleType("mediapipe"))
    for m in ("mediapipe.tasks", "mediapipe.tasks.python", "mediapipe.tasks.python.vision"):
        sys.modules.setdefault(m, types.ModuleType(m))
    sys.modules["mediapipe.tasks"].python = sys.modules["mediapipe.tasks.python"]
    sys.modules["mediapipe.tasks.python"].vision = sys.modules["mediapipe.tasks.python.vision"]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))
import landmark_extractors as le

class LM:
    def __init__(s, x, y, z): s.x, s.y, s.z = x, y, z
def lms(n, v=0.5): return [LM(v, v, 0.0) for _ in range(n)]
def bad(n, field, val):
    l = lms(n); setattr(l[8], field, val); return l

def run(img, wld):
    packed, d = le.pack_hand(img, wld)
    print(f"n_image={d['n_image']} n_world={d['n_world']} packed_n={d['packed_n']} valid={d['valid']}")
    return packed, d

def test_valid_21_21():
    p, d = run(lms(21), lms(21)); assert p.shape == (42, 3) and d["valid"] and d["packed_n"] == 42

def test_malformed_counts_rejected():
    for a, b in [(20, 22), (22, 20), (21, 0), (0, 21), (0, 0)]:
        p, d = run(lms(a), lms(b)); assert p.shape == (0, 3) and not d["valid"] and d["packed_n"] == 0
    assert run(lms(21), None)[1]["has_world"] is False and run(None, lms(21))[1]["has_image"] is False

def test_nonfinite_rejected():
    for v in (float("nan"), float("inf"), float("-inf")):
        for f in "xyz":
            p, d = run(bad(21, f, v), lms(21)); assert p.shape == (0, 3) and d["reason"] == "nonfinite"
            p, d = run(lms(21), bad(21, f, v)); assert p.shape == (0, 3)

def test_exception_path_propagates():   # C++ PyLandmarker counts exceptions and treats the frame as "nothing detected"
    class Boom: pass
    try: le.pack_hand([Boom()] * 21, lms(21)); assert False
    except AttributeError: pass


class R:   # fake MediaPipe result
    def __init__(s, i, w): s.hand_landmarks = [i] if i is not None else []; s.hand_world_landmarks = [w] if w is not None else []

def _fixtures():
    nan = float("nan")
    return [(lms(21), lms(21)), (lms(20), lms(22)), (lms(21), None), (None, lms(21)), (None, None),
            (bad(21, "x", nan), lms(21)), (lms(21), bad(21, "z", float("inf")))]

def test_pack_hand_result_and_diag_reason():
    assert le._pack_hand(R(lms(21), lms(21))).shape == (42, 3)
    for i, w in _fixtures()[1:]:
        assert le._pack_hand(R(i, w)).shape == (0, 3)
    assert le._describe_hand(R(lms(20), lms(22)), 0, 0, "VIDEO")["n"] == 0
    assert le._describe_hand(R(bad(21, "x", float("inf")), lms(21)), 0, 0, "VIDEO")["reason"] == "NONFINITE"

def test_diag_on_off_equivalence():   # HAND_LANDMARK_DIAG writer must not change the returned array
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "d.csv")
    w = le._HandDiagWriter(path)
    for i, wl in _fixtures():
        a = le._pack_hand(R(i, wl)); b = le._pack_hand(R(i, wl), w, 1, 1, "VIDEO")
        assert a.shape == b.shape and np.array_equal(a, b, equal_nan=True)
    w.close(); assert os.path.getsize(path) > 0


# ---- [Engineer 1] Face packing validation & non-finite rejection ----

def test_pack_face_valid_and_malformed_counts():
    pose = np.eye(4, dtype=np.float32)
    packed, diag = le.pack_face(lms(478), pose)
    assert packed.shape == (484, 3) and packed.dtype == np.float32
    assert diag["valid"] and diag["packed_n"] == 484
    assert np.isfinite(packed).all()

    # Too few landmarks or missing pose -> empty (0, 3)
    for bad_face, bad_pose in (
        (lms(477), pose),
        ([], pose),
        (None, pose),
        (lms(478), None),
        (lms(478), np.eye(3, dtype=np.float32)),
        (lms(478), np.ones((2, 8), dtype=np.float32)),
        (lms(479), pose),
    ):
        p, d = le.pack_face(bad_face, bad_pose)
        assert p.shape == (0, 3) and not d["valid"] and d["packed_n"] == 0


def test_pack_face_rejects_nonfinite_and_recovers():
    pose = np.eye(4, dtype=np.float32)
    for bad_val in (float("nan"), float("inf"), float("-inf")):
        for coord in ("x", "y", "z"):
            face = lms(478)
            setattr(face[468], coord, bad_val)
            p, d = le.pack_face(face, pose)
            assert p.shape == (0, 3) and d["reason"] == "nonfinite" and not d["valid"]

        bad_pose = np.eye(4, dtype=np.float32)
        bad_pose[2, 1] = bad_val
        p, d = le.pack_face(lms(478), bad_pose)
        assert p.shape == (0, 3) and d["reason"] == "nonfinite" and not d["valid"]

    # Next clean frame recovers immediately
    p, d = le.pack_face(lms(478), pose)
    assert p.shape == (484, 3) and d["valid"] and d["packed_n"] == 484


class _BS:
    def __init__(self, category_name: str, score: float):
        self.category_name = category_name
        self.score = score


def _make_eye_blendshapes(**overrides: float):
    base = {
        "eyeBlinkRight": 0.05,
        "eyeBlinkLeft": 0.06,
        "eyeLookDownRight": 0.10,
        "eyeLookDownLeft": 0.11,
        "eyeSquintRight": 0.04,
        "eyeSquintLeft": 0.03,
        "eyeWideRight": 0.02,
        "eyeWideLeft": 0.01,
    }
    base.update(overrides)
    return [_BS(k, v) for k, v in base.items()]


def test_pack_face_with_eye_blendshapes_and_canonical_polarity():
    pose = np.eye(4, dtype=np.float32)
    bs = _make_eye_blendshapes(eyeBlinkRight=0.82, eyeBlinkLeft=0.14)
    packed, diag = le.pack_face(lms(478), pose, bs)
    assert packed.shape == (487, 3) and packed.dtype == np.float32
    assert diag["valid"] and diag["packed_n"] == 487 and diag["has_blendshapes"] is True
    assert np.isfinite(packed).all()

    # Canonical eye-aligned polarity lock (empirically verified on mirrored + unflipped frames):
    # slot 0 (bs_blink_l -> image-left LEFT_EYE -> state=1 Left Click) = eyeBlinkRight
    # slot 1 (bs_blink_r -> image-right RIGHT_EYE -> state=2 Right Click) = eyeBlinkLeft
    assert np.isclose(packed[484, 0], 0.82, atol=1e-6)
    assert np.isclose(packed[484, 1], 0.14, atol=1e-6)
    assert np.isclose(packed[484, 2], 0.10, atol=1e-6)  # eyeLookDownRight -> bs_look_down_l
    assert np.isclose(packed[485, 0], 0.11, atol=1e-6)  # eyeLookDownLeft  -> bs_look_down_r
    assert np.isclose(packed[486, 2], 1.0, atol=1e-6)   # blendshape validity sentinel


def test_pack_face_rejects_invalid_blendshapes_and_recovers():
    pose = np.eye(4, dtype=np.float32)

    # Missing required blendshape channel
    incomplete = [b for b in _make_eye_blendshapes() if b.category_name != "eyeBlinkRight"]
    p, d = le.pack_face(lms(478), pose, incomplete)
    assert p.shape == (0, 3) and not d["valid"] and d["reason"] == "blendshapes"

    # Non-finite and out-of-[0, 1] range blendshape values
    for bad_val in (float("nan"), float("inf"), float("-inf"), -0.01, 1.01):
        bs = _make_eye_blendshapes(eyeBlinkLeft=bad_val)
        p, d = le.pack_face(lms(478), pose, bs)
        assert p.shape == (0, 3) and not d["valid"] and d["reason"] == "blendshapes"

    # Clean recovery
    p, d = le.pack_face(lms(478), pose, _make_eye_blendshapes())
    assert p.shape == (487, 3) and d["valid"]


def test_pack_face_blendshape_float_tolerance_and_clamping():
    pose = np.eye(4, dtype=np.float32)

    # Minor TFLite / float32 rounding overshoot within [-1e-4, 1.0 + 1e-4] is accepted and clamped to [0, 1]
    bs_tol = _make_eye_blendshapes(eyeBlinkRight=-1e-6, eyeBlinkLeft=1.0000001)
    p, d = le.pack_face(lms(478), pose, bs_tol)
    assert p.shape == (487, 3) and d["valid"] and d["packed_n"] == 487
    assert p[484, 0] == 0.0 and p[484, 1] == 1.0
    assert np.isclose(p[486, 2], 1.0, atol=1e-6)

    # Genuine out-of-range values beyond +-1e-4 still reject the whole face observation
    for bad_val in (-0.01, -2e-4, 1.0 + 2e-4, 1.01):
        bs_bad = _make_eye_blendshapes(eyeBlinkRight=bad_val)
        p_bad, d_bad = le.pack_face(lms(478), pose, bs_bad)
        assert p_bad.shape == (0, 3) and not d_bad["valid"] and d_bad["reason"] == "blendshapes"

