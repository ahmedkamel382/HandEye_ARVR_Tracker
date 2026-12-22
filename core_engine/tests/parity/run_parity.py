#!/usr/bin/env python
"""Parity test: the C++ ports versus the team's REAL Python files, frame by frame.

  gaze: ai_pipeline/gaze_intent/gaze_intent.py   (GazeIntent.process_frame + the real wink / pitch / yaw .dll models,
        random head-pose matrices; compares final_yaw, final_pitch and the state)
  adaptive: the same with blink_mode="adaptive_ml" (blink_adaptive_et.dll), including frames without blendshapes
        (hybrid fallback), stalls and clock jumps: also compares the detector used, scores and probabilities;
        plus blink_adaptive_features.py on its own, feature by feature, and the constants / model digest
  hand: ai_pipeline/hand_kinematics/hand_tracker.py (HandTracker.process_frame: world-landmark features,
        the real hand_gesture_rf.pkl in assets/, 5-frame vote, 0.55 gate, 6-frame dropout grace)

MediaPipe is replaced by a stub that simply hands the Python code the same synthetic landmarks the C++
side receives, so no camera, no .task files and no MediaPipe install are needed. Everything else in those
files (EAR, calibration, features, head pose, the Treelite models, scikit-learn, thresholds) is the real code.
Needs Windows (the gaze models are .dll files) and the tl2cgen package.

  python run_parity.py --exe core_parity_check --ai-root <repo>/ai_pipeline [--frames 3000] [--seed 1] [--part gaze_hand|adaptive]

If this fails after someone edits hand_tracker.py / gaze_intent.py (new threshold, new feature...),
the C++ in core_engine/include/{hand_math,gaze_math}.hpp must be updated to match.
"""
import argparse
import collections
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "fake_ai", "bridge"))
import synthetic_landmarks as syn  # noqa: E402

W, H = 640, 480
W2, H2 = 1280, 720          # a second resolution: the pixel-area feature and the pixel distances depend on it


# ---------------------------------------------------------------- MediaPipe stub -------------------------
class _Detector:
    def __init__(self):
        self.next_face = []          # list of landmark objects, or []
        self.next_hand = []          # image landmarks of the hand
        self.next_world = []         # world landmarks of the hand
        self.next_pose = np.eye(4, dtype=np.float32)   # facial transformation matrix of the face
        self.next_blendshapes = None  # optional list of blendshape category objects, or None

    def detect_for_video(self, image, ts):
        has_bs = bool(self.next_face) and (self.next_blendshapes is not None)
        return types.SimpleNamespace(
            face_landmarks=[self.next_face] if self.next_face else [],
            facial_transformation_matrixes=[self.next_pose] if self.next_face else [],
            face_blendshapes=[self.next_blendshapes] if has_bs else [],
            hand_landmarks=[self.next_hand] if self.next_hand else [],
            hand_world_landmarks=[self.next_world] if self.next_world else [])

    def detect(self, image):
        return types.SimpleNamespace(
            hand_landmarks=[self.next_hand] if self.next_hand else [],
            hand_world_landmarks=[self.next_world] if self.next_world else [])

    def close(self):
        pass


def install_mediapipe_stub():
    det = _Detector()
    mp = types.ModuleType("mediapipe")
    mp.Image = lambda image_format=None, data=None: types.SimpleNamespace(data=data)
    mp.ImageFormat = types.SimpleNamespace(SRGB=1)
    tasks = types.ModuleType("mediapipe.tasks")
    python = types.ModuleType("mediapipe.tasks.python")
    vision = types.ModuleType("mediapipe.tasks.python.vision")
    python.BaseOptions = lambda **kw: types.SimpleNamespace(**kw)
    python.vision = vision
    tasks.python = python
    mp.tasks = tasks
    vision.RunningMode = types.SimpleNamespace(IMAGE=0, VIDEO=1)
    vision.FaceLandmarkerOptions = vision.HandLandmarkerOptions = lambda **kw: types.SimpleNamespace(**kw)
    vision.FaceLandmarker = types.SimpleNamespace(create_from_options=lambda o: det)
    vision.HandLandmarker = types.SimpleNamespace(create_from_options=lambda o: det)
    for name, mod in (("mediapipe", mp), ("mediapipe.tasks", tasks),
                      ("mediapipe.tasks.python", python), ("mediapipe.tasks.python.vision", vision)):
        sys.modules[name] = mod
    return det


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def as_objs(arr):
    return [types.SimpleNamespace(x=float(a), y=float(b), z=float(c)) for a, b, c in arr.tolist()]


def fmt(arr):
    return " ".join("%.9g" % v for v in arr.reshape(-1).tolist())


# Canonical eye-aligned blendshape order matching landmark_extractors.EYE_BLENDSHAPE_NAMES
_BS_NAMES = (
    "eyeBlinkRight",      # slot 0: bs_blink_l (image-left LEFT_EYE)
    "eyeBlinkLeft",       # slot 1: bs_blink_r (image-right RIGHT_EYE)
    "eyeLookDownRight",   # slot 2: bs_look_down_l
    "eyeLookDownLeft",    # slot 3: bs_look_down_r
    "eyeSquintRight",     # slot 4: bs_squint_l
    "eyeSquintLeft",      # slot 5: bs_squint_r
    "eyeWideRight",       # slot 6: bs_wide_l
    "eyeWideLeft",        # slot 7: bs_wide_r
)


def make_bs_objs(vals):
    return [types.SimpleNamespace(category_name=name, score=float(v)) for name, v in zip(_BS_NAMES, vals)]


def pack_face_with_optional_bs(lm, pose, bs_vals):
    base = syn.pack_face(lm, pose)
    if bs_vals is None:
        return base
    extra = np.zeros((3, 3), dtype=np.float32)
    extra[0, 0], extra[0, 1], extra[0, 2] = bs_vals[0], bs_vals[1], bs_vals[2]
    extra[1, 0], extra[1, 1], extra[1, 2] = bs_vals[3], bs_vals[4], bs_vals[5]
    extra[2, 0], extra[2, 1], extra[2, 2] = bs_vals[6], bs_vals[7], 1.0
    return np.vstack((base, extra)).astype(np.float32)


# ---------------------------------------------------------------- scenario generators --------------------
def gen_face_sequences(rng, frames):
    """Yield sequences of (lm_or_None, bs_vals_or_None, dt_ms) covering both n=484 (EAR-only)
    and n=487 (blendshape + EAR) hybrid blink regimes, including poisoned startup, winks,
    sympathetic squint, symmetric blinks, downward gaze, threshold jitter, degenerate eye corners,
    dropouts, and irregular 15/30/60 FPS timestamps."""
    seqs = []
    per_seq = max(220, frames // 4)
    for seq_idx in range(4):
        use_bs = (seq_idx % 2 == 1)
        seq, kl, kr, iris = [], 1.0, 1.0, np.array([0.5, 0.5])
        bs = [0.06, 0.06, 0.10, 0.10, 0.04, 0.04, 0.02, 0.02]
        left = 0
        for i in range(per_seq):
            # Variable FPS: 15 FPS (66ms), 30 FPS (33ms), 60 FPS (16ms)
            dt_ms = (16, 33, 66)[(seq_idx + i // 40) % 3]
            if i < 40 and seq_idx == 1 and (i % 5 == 0):
                # Blink-poisoned startup frame
                lm_f = syn.make_face(0.25, 0.25, tuple(iris), rng=rng, noise=0.0005)
                bs_f = [0.85, 0.85, 0.10, 0.10, 0.10, 0.10, 0.0, 0.0]
                seq.append((lm_f, bs_f, dt_ms))
                continue
            if left == 0:
                left = int(rng.integers(12, 45))
                if i > 45:
                    mode = int(rng.integers(0, 9))
                    if mode == 0:      # open neutral
                        kl, kr = 1.0, 1.0
                        bs = [0.05, 0.05, 0.10, 0.10, 0.04, 0.04, 0.02, 0.02]
                    elif mode == 1:    # firm left wink
                        kl, kr = 0.25, 1.0
                        bs = [0.85, 0.08, 0.10, 0.10, 0.25, 0.05, 0.01, 0.02]
                    elif mode == 2:    # firm right wink
                        kl, kr = 1.0, 0.25
                        bs = [0.08, 0.85, 0.10, 0.10, 0.05, 0.25, 0.02, 0.01]
                    elif mode == 3:    # symmetric blink / closure
                        kl, kr = 0.22, 0.22
                        bs = [0.88, 0.88, 0.15, 0.15, 0.10, 0.10, 0.0, 0.0]
                    elif mode == 4:    # sympathetic-squint left wink
                        kl, kr = 0.25, 0.65
                        bs = [0.88, 0.50, 0.10, 0.10, 0.30, 0.20, 0.0, 0.0]
                    elif mode == 5:    # downward gaze with heavy lid droop
                        kl, kr = 0.62, 0.62
                        bs = [0.22, 0.22, 0.68, 0.68, 0.05, 0.05, 0.0, 0.0]
                    elif mode == 6:    # near-threshold +-0.02 jitter around 0.52
                        kl, kr = 0.50, 1.0
                        bs = [0.54, 0.06, 0.10, 0.10, 0.05, 0.05, 0.0, 0.0]
                    elif mode == 7:    # random openness
                        kl = float(rng.uniform(0.15, 1.15))
                        kr = float(rng.uniform(0.15, 1.15))
                        bs = [
                            float(np.clip(1.0 - kl, 0.0, 1.0)),
                            float(np.clip(1.0 - kr, 0.0, 1.0)),
                            float(rng.uniform(0.0, 0.7)),
                            float(rng.uniform(0.0, 0.7)),
                            0.05, 0.05, 0.02, 0.02,
                        ]
                    else:              # occasional degenerate / closed right eye
                        kl, kr = 1.0, (0.0 if rng.random() < 0.2 else 1.0)
                        bs = [0.05, 0.05, 0.10, 0.10, 0.04, 0.04, 0.02, 0.02]
            left -= 1
            iris = np.clip(iris + rng.normal(0, 0.04, 2), 0.0, 1.0)
            if i > 45 and rng.random() < 0.03:
                seq.append((None, None, dt_ms))
                continue
            lm_f = syn.make_face(kl, kr, tuple(iris), center=(0.5 + rng.normal(0, .02), 0.5 + rng.normal(0, .02)),
                                 size=float(rng.uniform(0.18, 0.3)), rng=rng, noise=0.0008)
            # Inject occasional degenerate collapsed eye corner (h_dist == 0) post-calibration
            if i > 60 and rng.random() < 0.01:
                lm_f[133] = lm_f[33]
            bs_out = None
            if use_bs:
                jitter = rng.normal(0.0, 0.015, 2)
                bs_out = list(bs)
                bs_out[0] = float(np.clip(bs_out[0] + jitter[0], 0.0, 1.0))
                bs_out[1] = float(np.clip(bs_out[1] + jitter[1], 0.0, 1.0))
            seq.append((lm_f, bs_out, dt_ms))
        seqs.append(seq)
    return seqs


def gen_adaptive_sequence(rng, frames, seq_idx):
    """[(lm, bs, ts_ms, capture_s or -1)]: believable winks, blinks, half-shut eyes and looking down, long enough to
    leave the 2.5 s start-up phase, with lost faces, stretches without blendshapes, stalls over 250 ms, repeated and
    backward clocks."""
    out, t, no_bs, left = [], 5000.0 * seq_idx, 0, 0
    shut, down = (0.0, 0.0), 0.0
    for i in range(max(220, frames)):
        dt_ms = (16, 33, 66)[(seq_idx + i // 40) % 3]
        r = rng.random()
        if left == 0:
            left = int(rng.integers(8, 40))
            shut, down = ((0.0, 0.0), 0.0)
            if i > 40:
                shut = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.4), (0.5, 0.5),
                        tuple(rng.random(2))][int(rng.integers(0, 7))]
                down = 0.6 if rng.random() < 0.15 else 0.0
        left -= 1
        lm = bs = None
        if i <= 45 or rng.random() >= 0.02:                                        # else: no face
            sl, sr = (min(1.0, max(0.0, s + rng.normal(0.0, 0.03))) for s in shut)
            lm = syn.make_face(1.0 - 0.77 * sl, 1.0 - 0.77 * sr, tuple(0.5 + rng.normal(0.0, 0.02, 2)),
                               size=0.25, rng=rng, noise=0.0004)
            lm[:, 2] = 0.0                       # make_face's fixed depths keep a shut eye's 3D EAR at 90 % of an open one's
            bs = [0.05 + 0.80 * sl, 0.05 + 0.80 * sr, 0.10 + down, 0.10 + down, 0.04 + 0.20 * sl, 0.04 + 0.20 * sr, 0.02, 0.02]
        if i > 45:
            if r < 0.006:
                dt_ms = int(rng.integers(251, 900))                                # stall
            elif r < 0.009:
                dt_ms = -int(rng.integers(0, 40))                                  # same or earlier time
            elif no_bs == 0 and r < 0.03:
                no_bs = int(rng.integers(1, 25))                                   # blendshapes missing for a while
        t = max(0.0, t + dt_ms + float(rng.uniform(-0.4, 0.4)))
        if no_bs > 0:
            no_bs -= 1
            bs = None
        use_capture = seq_idx % 2 == 0 and not (i > 45 and r > 0.99)               # sometimes the clock source changes
        out.append((lm, bs, int(t), t / 1000.0 if use_capture else -1.0))
    return out


def check_adaptive_constants(feat_mod, spec, cpp_line):
    """The C++ constants, the Python module's and the shipped model's spec must all agree."""
    cpp = cpp_line.split()
    fe, hy = spec["feature_extractor"], spec["hysteresis"]
    python = [feat_mod.ADAPTIVE_STARTUP_S, feat_mod.ADAPTIVE_EMA_TAU_S, feat_mod.ADAPTIVE_FAST_CATCHUP_TAU_S,
              feat_mod.ADAPTIVE_FAST_CATCHUP_MIN_OPEN, feat_mod.ADAPTIVE_STARTUP_MIN_OPEN, feat_mod.ADAPTIVE_MAX_GAP_S,
              feat_mod.ADAPTIVE_HYST_WINK_ENTER, feat_mod.ADAPTIVE_HYST_CL_ENTER, feat_mod.ADAPTIVE_HYST_EXIT_THRESH,
              feat_mod.ADAPTIVE_HYST_EMA_TAU_S]
    shipped = [fe["startup_s"], fe["ema_tau_s"], python[2], python[3], python[4], fe["max_gap_s"],
               hy["wink_enter"], hy["cl_enter"], hy["exit_thresh"], hy["ema_tau_s"]]
    ok = [float(v) for v in cpp[:10]] == [float(v) for v in python] == [float(v) for v in shipped]
    ok = ok and hy["max_gap_s"] == fe["max_gap_s"] and fe["adaptive"] is True and fe["gate_startup"] is True
    ok = ok and cpp[10] == spec["sha256"] and spec["num_feature"] == 51 and spec["num_classes"] == 4
    ok = ok and list(spec["feature_names"]) == list(feat_mod.ADAPTIVE_51_FEAT_NAMES)
    if not ok:
        print(f"  MISMATCH constants: c++={cpp}\n    python={python}\n    spec={shipped} {spec['sha256']}")
    return ok


def random_pose(rng, scale=1.0):
    """4x4 float32 head-pose matrix (what MediaPipe returns): a random rotation, now and then gimbal-locked
    (yaw = +-90 deg) to exercise the singular branch of the Euler-angle code."""
    pitch, yaw, roll = np.radians(rng.uniform([-35.0, -45.0, -20.0], [35.0, 45.0, 20.0]) * scale)
    if rng.random() < 0.02:
        yaw = np.radians(90.0 if rng.random() < 0.5 else -90.0)
    cp, sp, cy, sy, cr, sr = np.cos(pitch), np.sin(pitch), np.cos(yaw), np.sin(yaw), np.cos(roll), np.sin(roll)
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    m = np.eye(4, dtype=np.float32)
    m[:3, :3] = rz @ ry @ rx
    m[:3, 3] = rng.uniform(-5.0, 5.0, 3)
    return m


def gen_hand_frames(rng, n):
    """Frames are None (no hand) or a (42,3) packed array: image landmarks + world landmarks."""
    frames = []
    miss_run = 0
    while len(frames) < n:
        r = rng.random()
        if miss_run > 0:                                                         # a run of detection misses
            frames.append(None); miss_run -= 1
        elif r < 0.03:
            miss_run = int(rng.integers(1, 12))                                  # exercises the 6-frame grace period
        elif r < 0.04:
            img = np.full((syn.N_HAND, 3), 0.5, dtype=np.float32)               # degenerate: palm size 0
            frames.append(syn.pack_hand(img, np.zeros((syn.N_HAND, 3), dtype=np.float32)))
        else:
            tip = (float(rng.uniform(0.05, 0.95)), float(rng.uniform(0.05, 0.6)))
            curled = tuple(bool(c) for c in (rng.random(4) < 0.5))
            scale = float(rng.uniform(0.6, 1.6))
            thumb = None
            if rng.random() < 0.6:                                              # straddle the pinch threshold
                thumb = (tip[0] + rng.normal(0, 0.05), tip[1] + rng.normal(0, 0.05))
            img = syn.make_hand(tip, curled, thumb, pinch=bool(rng.random() < 0.3), scale=scale, rng=rng, noise=0.002)
            frames.append(syn.pack_hand(img, syn.make_hand_world(img, rng, noise=0.003)))
            # hold the same pose for a few frames so the 5-frame vote sees runs, like a real hand does
            for _ in range(int(rng.integers(0, 6))):
                img2 = img + rng.normal(0.0, 0.0005, img.shape).astype(np.float32)
                frames.append(syn.pack_hand(img2, syn.make_hand_world(img2, rng, noise=0.003)))
    return frames[:n]


# ---------------------------------------------------------------- main ----------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--ai-root", required=True, help="the repo's ai_pipeline folder")
    ap.add_argument("--frames", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--part", choices=("all", "gaze_hand", "adaptive"), default="all", help="run one half only")
    a = ap.parse_args()

    gaze_py = os.path.join(a.ai_root, "gaze_intent", "gaze_intent.py")
    hand_py = os.path.join(a.ai_root, "hand_kinematics", "hand_tracker.py")
    hand_pkl = os.path.abspath(os.path.join(a.ai_root, "..", "assets", "hand_gesture_rf.pkl"))
    models_dir = os.path.join(a.ai_root, "gaze_intent", "models")
    for p in (gaze_py, hand_py, os.path.join(os.path.dirname(hand_py), "hand_features.py"), hand_pkl,
              os.path.join(models_dir, "gesture_model.dll"), os.path.join(models_dir, "gaze_pitch.dll"),
              os.path.join(models_dir, "gaze_yaw.dll"), os.path.join(models_dir, "blink_adaptive_et.dll"),
              os.path.join(models_dir, "blink_adaptive_et_spec.json")):
        if not os.path.exists(p):
            print(f"PARITY: missing {p}", file=sys.stderr)
            return 2

    tmp = tempfile.TemporaryDirectory()
    os.makedirs(os.path.join(tmp.name, "ai_pipeline"))
    os.makedirs(os.path.join(tmp.name, "assets"))
    for f in ("hand_landmarker.task", "face_landmarker.task"):
        open(os.path.join(tmp.name, "assets", f), "wb").close()           # only has to exist
    shutil.copy(hand_pkl, os.path.join(tmp.name, "assets", "hand_gesture_rf.pkl"))   # the REAL hand model
    os.environ["AI_PIPELINE_ROOT"] = os.path.join(tmp.name, "ai_pipeline")
    detector = install_mediapipe_stub()
    sys.path.insert(0, os.path.dirname(hand_py))                              # hand_tracker.py does "from hand_features import ..."
    gaze_mod = load_module(gaze_py, "real_gaze_intent")
    hand_mod = load_module(hand_py, "real_hand_tracker")

    rng = np.random.default_rng(a.seed)
    lines, expected, kinds = [], [], []

    if a.part != "adaptive":
        # ---- gaze: 4 sequences x 2 resolutions (both n=484 EAR-only and n=487 blendshapes+EAR) ----
        for (w, h) in ((W, H), (W2, H2)):
            for seq in gen_face_sequences(rng, a.frames // 2):
                gi = gaze_mod.GazeIntent()
                lines.append("S")
                blank = np.zeros((h, w, 3), dtype=np.uint8)
                ts_ms = 0
                for lm, bs_vals, dt_ms in seq:
                    ts_ms += int(dt_ms)
                    pose = random_pose(rng)
                    bs_f32 = [float(np.float32(v)) for v in bs_vals] if bs_vals is not None else None
                    detector.next_face = as_objs(lm) if lm is not None else []
                    detector.next_pose = pose
                    detector.next_blendshapes = make_bs_objs(bs_f32) if (lm is not None and bs_f32 is not None) else None
                    final_yaw, final_pitch, head_yaw, head_pitch, state, landmarks = gi.process_frame(blank, ts_ms)
                    expected.append((final_yaw, final_pitch, state)); kinds.append("gaze")
                    packed = pack_face_with_optional_bs(lm, pose, bs_f32) if lm is not None else None
                    n = 0 if packed is None else len(packed)
                    lines.append(f"FT {w} {h} {ts_ms} {n} " + (fmt(packed) if packed is not None else ""))
                gi.shutdown()
                detector.next_blendshapes = None

    if a.part != "gaze_hand":
        rng_a = np.random.default_rng([a.seed, 1])      # its own generator: the other parts see the same data as without it
        # ---- adaptive_ml: the whole gaze stage ----
        for k in range(4):
            w, h = ((W, H), (W2, H2))[k // 2]
            gi = gaze_mod.GazeIntent(blink_mode="adaptive_ml")
            ad = gi.adaptive_blink
            if not ad.ml_active:
                print(f"PARITY: Python could not load blink_adaptive_et.dll: {ad.fallback_reason}", file=sys.stderr)
                return 2
            lines.append("SA")
            blank = np.zeros((h, w, 3), dtype=np.uint8)
            for lm, bs_vals, ts_ms, cap in gen_adaptive_sequence(rng_a, a.frames // 4, k):
                pose = random_pose(rng_a, 0.15)         # a mostly still head: the model must also see clear winks
                bs_f32 = [float(np.float32(v)) for v in bs_vals] if bs_vals is not None else None
                detector.next_face = as_objs(lm) if lm is not None else []
                detector.next_pose = pose
                detector.next_blendshapes = make_bs_objs(bs_f32) if (lm is not None and bs_f32 is not None) else None
                yaw, pitch, _, _, state, landmarks = gi.process_frame(blank, ts_ms, capture_s=cap if cap >= 0.0 else None)
                nan4 = (math.nan,) * 4
                if landmarks is None:
                    mode, values = "invalid", nan4
                elif state == -1:
                    mode, values = "calibrating", nan4
                else:
                    mode, values = ad.last_detector_mode, (ad.last_norm_l, ad.last_norm_r, ad.score_l, ad.score_r)
                expected.append((yaw, pitch, state, mode, *values, *ad._hysteresis.ema.tolist())); kinds.append("adaptive")
                packed = pack_face_with_optional_bs(lm, pose, bs_f32) if lm is not None else None
                n = 0 if packed is None else len(packed)
                lines.append(f"FA {w} {h} {ts_ms} {cap!r} {n} " + (fmt(packed) if packed is not None else ""))
            gi.shutdown()
            detector.next_blendshapes = None

        # ---- adaptive_ml: features and hysteresis alone (tree models hide small feature errors, so compare them directly) ----
        feat_mod = sys.modules[gaze_mod.Adaptive51StreamExtractor.__module__]
        with open(os.path.join(models_dir, "blink_adaptive_et_spec.json"), encoding="utf-8") as f:
            spec = json.load(f)
        clf = feat_mod.NativeTreeliteClassifier(os.path.join(models_dir, "blink_adaptive_et.dll"), expected_features=51,
                                                expected_classes=4, expected_sha256=spec["sha256"])
        for k in range(6):
            ext, hyst = feat_mod.Adaptive51StreamExtractor(), feat_mod.MulticlassProbHysteresis()
            lines.append("X")
            t, level = 100.0 * k, np.zeros(13)
            for i in range(a.frames // 6):
                if i % 15 == 0:                                                 # k = 1, 4: eyes shut at the start
                    shut = (True, True) if i < 90 and k % 3 == 1 else \
                        ((False, False), (True, False), (False, True), (True, True))[int(rng_a.integers(0, 4))]
                    level = np.concatenate(([0.3 if s else 1.0 for s in shut], [0.8 if s else 0.08 for s in shut],
                                            rng_a.uniform(0.0, 0.6, 2), rng_a.uniform(0.0, 0.3, 4), rng_a.normal(0.0, [0.1, 8.0, 15.0])))
                v = level + rng_a.normal(0.0, 0.02, 13) * np.array([1.0] * 11 + [20.0, 20.0])
                v[2:10] = np.clip(v[2:10], 0.0, 1.0)
                r = rng_a.random()
                t += rng_a.uniform(0.26, 1.0) if r < 0.004 else (-0.01 if r < 0.006 else (0.0 if r < 0.008 else rng_a.uniform(0.008, 0.07)))
                if r > 0.995:
                    ext.reset_temporal_windows(); hyst.reset(); lines.append("XR")
                nl, nr, bs, (sy, hp, hy) = float(v[0]), float(v[1]), v[2:10].tolist(), v[10:].tolist()
                feats = ext.step(t, nl, nr, bs, sy, hp, hy)
                probs = clf.predict_proba_one(feats)
                state, _ = hyst.step(probs, t)
                expected.append((feats.tolist(), list(probs), state)); kinds.append("features")
                lines.append("XF " + " ".join(repr(float(x)) for x in (t, nl, nr, *bs, sy, hp, hy)))
        lines.append("K")
        expected.append(None); kinds.append("constants")

    if a.part != "adaptive":
        # ---- hand ----
        # HandNative (the C++ side under test) does not run Python ROI recovery,
        # so the Python reference must use the same full-frame-only configuration.
        ht = hand_mod.HandTracker(enable_roi_recovery=False)
        for (w, h) in ((W, H), (W2, H2)):
            blank = np.zeros((h, w, 3), dtype=np.uint8)
            for lm in gen_hand_frames(rng, a.frames // 2):
                detector.next_hand = as_objs(lm[:syn.N_HAND]) if lm is not None else []
                detector.next_world = as_objs(lm[syn.N_HAND:]) if lm is not None else []
                x, y, s = ht.process_frame(blank)
                expected.append((x, y, s)); kinds.append("hand")
                n = 0 if lm is None else len(lm)
                lines.append(f"H {w} {h} {n} " + (fmt(lm) if lm is not None else ""))

    rec = os.path.join(tmp.name, "recording.txt")
    with open(rec, "w") as f:
        f.write("\n".join(lines) + "\n")
    proc = subprocess.run([a.exe, rec, models_dir], capture_output=True, text=True)
    if proc.returncode != 0:
        print("PARITY: core_parity_check failed:\n" + proc.stderr, file=sys.stderr)
        return 2
    got = [ln.split() for ln in proc.stdout.splitlines() if ln.strip()]
    if len(got) != len(expected):
        print(f"PARITY: expected {len(expected)} result lines, got {len(got)}", file=sys.stderr)
        return 2

    bad = collections.Counter()
    shown = 0
    states = {k: collections.Counter() for k in ("gaze", "adaptive", "features", "hand")}
    modes = collections.Counter()
    worst = {"adaptive": 0.0, "features": 0.0}

    def differs(kind, a_vals, b_vals):
        """Largest difference; NaN only equals NaN."""
        d = max(0.0 if (math.isnan(x) and math.isnan(y)) else (abs(x - y) if math.isfinite(x - y) else math.inf)
                for x, y in zip(a_vals, b_vals))
        worst[kind] = max(worst[kind], d)
        return d >= 1e-12

    for i, (kind, exp, g) in enumerate(zip(kinds, expected, got)):
        if kind == "constants":
            bad[kind] += not check_adaptive_constants(feat_mod, spec, " ".join(g))
            continue
        if kind == "features":
            feats, probs, es = exp
            states[kind][es] += 1
            wrong = [n for n, x, y in zip(spec["feature_names"], feats, g) if np.float32(x) != np.float32(y)]
            if wrong or differs(kind, probs, [float(v) for v in g[51:55]]) or int(g[55]) != es or len(g) != 56:
                bad[kind] += 1
                if shown < 8:
                    shown += 1
                    print(f"  MISMATCH {kind} #{i}: state python={es} c++={g[55]}, differing features {wrong[:6]}")
            continue
        ex, ey, es = exp[:3]
        gx, gy, gs = float(g[0]), float(g[1]), int(g[2])
        states[kind][es] += 1
        # NaN != NaN under IEEE-754: the gaze angles are NaN while calibrating / without a face (INVALID_ANGLE),
        # so two NaNs count as a match; a NaN against a number is still a mismatch (abs(nan) < eps is False).
        def same(a, b):
            return (math.isnan(a) and math.isnan(b)) or abs(a - b) < 2e-6
        ok = (gs == es) and same(gx, ex) and same(gy, ey)
        if kind == "adaptive":
            modes[exp[3]] += 1
            ok = ok and g[3] == exp[3] and not differs(kind, exp[4:], [float(v) for v in g[4:]])
        if not ok:
            bad[kind] += 1
            if shown < 8:
                shown += 1
                print(f"  MISMATCH {kind} #{i}: python=({ex:.6f},{ey:.6f},{es})  c++=({gx:.6f},{gy:.6f},{gs})")

    for kind in ("gaze", "adaptive", "features", "hand"):
        total = sum(states[kind].values())
        if not total:
            continue
        print(f"{kind}: {total} frames, states {dict(sorted(states[kind].items()))}, mismatches {bad[kind]}")
    if a.part != "gaze_hand":
        print(f"adaptive: detectors {dict(sorted(modes.items()))}; largest difference {worst['adaptive']:.3g} "
              f"(whole stage), {worst['features']:.3g} (probabilities alone); constants {'differ' if bad['constants'] else 'agree'}")
        # The adaptive comparison is only worth something if both detectors and all four states really occurred.
        for need in ("adaptive_ml_dll", "adaptive_fallback_hybrid_ear_only"):
            if not modes[need]:
                print(f"PARITY: no '{need}' frames were tested", file=sys.stderr)
                bad["coverage"] += 1
        for kind in ("adaptive", "features"):
            if not {0, 1, 2, 3} <= set(states[kind]):
                print(f"PARITY: {kind} did not reach every state: {dict(states[kind])}", file=sys.stderr)
                bad["coverage"] += 1
    fail = sum(bad.values()) > 0
    # Guard against a vacuous test: the hand must not be stuck in one state.
    if a.part != "adaptive" and len(states["hand"]) < 2:
        print("PARITY: warning - the real hand model gave a single state on the synthetic hands "
              "(parity of the classes is covered by --selftest-hand-forest)", file=sys.stderr)
    if a.part != "adaptive" and len(states["gaze"]) < 2:
        print("PARITY: warning - the wink model gave a single gaze state on the synthetic data", file=sys.stderr)
    print("PARITY", "FAIL" if fail else "PASS")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())