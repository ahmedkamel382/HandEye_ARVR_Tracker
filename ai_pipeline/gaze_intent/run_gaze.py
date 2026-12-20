import argparse
import sys
import cv2
import time
import math
import numpy as np
from sklearn.linear_model import Ridge
from gaze_intent import GazeIntent, is_valid_output, angle_to_norm_coord

STATE_LABELS = {
    -1: ("INITIALIZING...", (0, 165, 255)),
    0: ("NEUTRAL", (0, 255, 0)),
    1: ("LEFT WINK", (255, 191, 0)),
    2: ("RIGHT WINK", (255, 0, 255)),
    3: ("BLINK (DOUBLE)", (0, 0, 255))
}


def draw_hud_text(frame, text, pos, font_scale=0.8, color=(0, 255, 0), thickness=2):
    x, y = int(pos[0]), int(pos[1])
    cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 0, 0), thickness + 3, cv2.LINE_AA)
    cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, font_scale, color, thickness, cv2.LINE_AA)


def build_poly_features(yaw, pitch):
    return np.array([1.0, float(yaw), float(pitch)], dtype=np.float64)


def get_face_area(landmarks, frame_w, frame_h) -> float:
    if not landmarks:
        return 0.0
    x_coords = [float(lm.x * frame_w) for lm in landmarks]
    y_coords = [float(lm.y * frame_h) for lm in landmarks]
    return (max(x_coords) - min(x_coords)) * (max(y_coords) - min(y_coords))


def recalibrate_eye_baseline(tracker) -> None:
    """Reset the active eye baseline detector cleanly across hybrid, adaptive_ml, and legacy modes."""
    ear_state = getattr(tracker, "ear_state", None)
    if ear_state is None:
        return
    recalib_fn = getattr(ear_state, "recalibrate", None)
    if callable(recalib_fn):
        recalib_fn()
        return
    ear_state.is_calibrated = False
    if hasattr(ear_state, "baseline_left_ear"):
        ear_state.baseline_left_ear = 1.0
    if hasattr(ear_state, "baseline_right_ear"):
        ear_state.baseline_right_ear = 1.0
    reset_fn = getattr(ear_state, "reset_tracking_state", None)
    if callable(reset_fn):
        reset_fn()


def get_detector_mode_label(tracker, blink_mode: str) -> str:
    """Return the active runtime detector_mode label for HUD display."""
    ear_state = getattr(tracker, "ear_state", None)
    fallback = "legacy_rf" if blink_mode == "legacy" else str(blink_mode)
    if ear_state is None:
        return fallback
    return str(getattr(ear_state, "last_detector_mode", fallback) or fallback)


def parse_args():
    parser = argparse.ArgumentParser(description="Live Gaze & Intent Visualizer and Diagnostic Telemetry Runner")
    parser.add_argument(
        "--diag-log",
        type=str,
        default=None,
        help="Optional CSV file path to record per-frame GazeDiagnosticPayload telemetry (zero overhead if omitted)."
    )
    parser.add_argument(
        "--skip-calib",
        action="store_true",
        help="Skip the 9-point UI screen-mapping calibration and immediately track after the 30-frame EAR baseline."
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Optional duration in seconds (after EAR baseline completes) to auto-stop the run (0 = run until 'q')."
    )
    parser.add_argument(
        "--camera",
        type=int,
        default=0,
        help="Webcam device index (default: 0)."
    )
    parser.add_argument(
        "--blink-mode",
        choices=("hybrid", "adaptive_ml", "legacy"),
        default="hybrid",
        help="Blink/wink intent detector mode: 'hybrid' (default production v2), 'adaptive_ml' (gated 51-feature C DLL), or 'legacy'."
    )
    parser.add_argument(
        "--blink-diag-log",
        type=str,
        default=None,
        help="Optional CSV file path to record per-frame BlinkDiagnosticPayload telemetry."
    )
    return parser.parse_args()


def main():
    args = parse_args()
    tracker = GazeIntent(
        diag_log_path=args.diag_log,
        blink_diag_log_path=args.blink_diag_log,
        blink_mode=args.blink_mode,
    )
    print(f"[BLINK-MODE] Active blink_mode={args.blink_mode!r}")
    if args.blink_mode == "adaptive_ml" and tracker.adaptive_blink is not None:
        if tracker.adaptive_blink.ml_active:
            print(f"[BLINK-MODE] Loaded native C DLL: {tracker.adaptive_blink.dll_path}")
        else:
            print(f"[BLINK-MODE] WARNING: adaptive_ml fell back to HybridBlinkDetector v2 ({tracker.adaptive_blink.fallback_reason})")
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"[ERROR] Could not open camera index {args.camera}.")
        tracker.shutdown()
        sys.exit(1)

    if args.diag_log:
        print(f"[DIAG-LOG] Recording per-frame gaze telemetry to: {args.diag_log}")
    if args.skip_calib:
        print("Skipping 9-Point UI Calibration (--skip-calib). Look straight ahead for 30-frame EAR baseline...")
    else:
        print("Starting 9-Point Calibration... Follow the dots.")
    start_time = time.perf_counter()
    last_timestamp_ms = -1

    # 9-point calibration setup
    calib_active = not args.skip_calib
    calib_step = 0
    calib_duration = 3.0  # seconds per dot
    step_timer = time.perf_counter()
    post_baseline_start = None

    # Data collection containers
    current_dot_samples = []
    collected_features = []  # Poly feature vectors
    target_screen_pts = []  # (x, y) ground-truth screen pixels

    # Regression models
    reg_x = None
    reg_y = None
    baseline_areas = []
    baseline_face_area = 1.0

    calib_grid = None  # Will compute once frame dimensions are known
    smooth_cx, smooth_cy, smooth_size, face_bbox = None, None, None, None
    cursor_smooth_x, cursor_smooth_y = None, None
    last_cursor_x, last_cursor_y = None, None
    CROP_SIZE = 500

    # EMA Variables
    smooth_yaw = None
    smooth_pitch = None
    ema_alpha = 0.20

    while cap.isOpened():
        success, frame = cap.read()
        if not success:
            break

        frame = cv2.flip(frame, 1)
        raw_h, raw_w, _ = frame.shape
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        elapsed_s = time.perf_counter() - start_time
        timestamp_ms = max(last_timestamp_ms + 1, int(elapsed_s * 1000))
        last_timestamp_ms = timestamp_ms

        # 1. RUN TRACKER ON RAW FRAME (Outputs raw Absolute Gaze; NaN angles when invalid)
        raw_yaw, raw_pitch, head_yaw, head_pitch, state, landmarks = tracker.process_frame(
            rgb_frame, timestamp_ms, capture_s=elapsed_s
        )
        state_text, state_color = STATE_LABELS.get(state, (f"STATE: {state}", (0, 255, 0)))

        if state >= 0 and post_baseline_start is None:
            post_baseline_start = time.perf_counter()

        # Apply EMA smoothing locally for the visualizer only when gaze is valid.
        # NaN must never reach the EMA: a single NaN would poison the smoothed value permanently.
        is_valid_gaze = (landmarks is not None and state >= 0 and is_valid_output(raw_yaw, raw_pitch))
        if is_valid_gaze:
            if smooth_yaw is None or smooth_pitch is None:
                smooth_yaw = float(raw_yaw)
                smooth_pitch = float(raw_pitch)
            else:
                smooth_yaw = (ema_alpha * float(raw_yaw)) + ((1.0 - ema_alpha) * smooth_yaw)
                smooth_pitch = (ema_alpha * float(raw_pitch)) + ((1.0 - ema_alpha) * smooth_pitch)
        else:
            smooth_yaw = None
            smooth_pitch = None

        # 2. CALCULATE UI CROP
        if landmarks:
            raw_x_coords = [float(lm.x * raw_w) for lm in landmarks]
            raw_y_coords = [float(lm.y * raw_h) for lm in landmarks]

            target_cx = (min(raw_x_coords) + max(raw_x_coords)) / 2.0
            target_cy = (min(raw_y_coords) + max(raw_y_coords)) / 2.0
            target_size = max(max(raw_x_coords) - min(raw_x_coords), max(raw_y_coords) - min(raw_y_coords)) * 1.5

            smooth_factor = 0.15
            if smooth_cx is None:
                smooth_cx, smooth_cy, smooth_size = target_cx, target_cy, target_size
            else:
                smooth_cx = (smooth_cx * (1.0 - smooth_factor)) + (target_cx * smooth_factor)
                smooth_cy = (smooth_cy * (1.0 - smooth_factor)) + (target_cy * smooth_factor)
                smooth_size = (smooth_size * (1.0 - smooth_factor)) + (target_size * smooth_factor)

            crop_w = max(1, int(smooth_size))
            crop_x1 = int(smooth_cx - (crop_w / 2.0))
            crop_y1 = int(smooth_cy - (crop_w / 2.0))
        else:
            smooth_cx, smooth_cy, smooth_size = None, None, None
            cursor_smooth_x, cursor_smooth_y = None, None
            last_cursor_x, last_cursor_y = None, None
            crop_x1, crop_y1, crop_w = 0, 0, max(1, raw_w)

        # 3. EXTRACT AND PAD SQUARE CROP
        safe_x1, safe_y1 = max(0, crop_x1), max(0, crop_y1)
        safe_x2, safe_y2 = min(raw_w, crop_x1 + crop_w), min(raw_h, crop_y1 + crop_w)
        crop_bgr = frame[safe_y1:safe_y2, safe_x1:safe_x2]

        pad_top = max(0, -crop_y1)
        pad_bot = max(0, (crop_y1 + crop_w) - raw_h)
        pad_left = max(0, -crop_x1)
        pad_right = max(0, (crop_x1 + crop_w) - raw_w)

        if pad_top > 0 or pad_bot > 0 or pad_left > 0 or pad_right > 0:
            crop_bgr = cv2.copyMakeBorder(crop_bgr, pad_top, pad_bot, pad_left, pad_right, cv2.BORDER_CONSTANT,
                                          value=(0, 0, 0))

        cropped_frame = cv2.resize(crop_bgr, (CROP_SIZE, CROP_SIZE)) if crop_bgr.size > 0 else cv2.resize(frame,
                                                                                                          (CROP_SIZE,
                                                                                                           CROP_SIZE))

        def map_to_crop(rx, ry):
            return int(((float(rx) - crop_x1) / crop_w) * CROP_SIZE), int(((float(ry) - crop_y1) / crop_w) * CROP_SIZE)

        if calib_grid is None:
            margin_x, margin_y = int(CROP_SIZE * 0.10), int(CROP_SIZE * 0.15)
            mid_x, mid_y = CROP_SIZE // 2, CROP_SIZE // 2
            right_x, bot_y = CROP_SIZE - margin_x, CROP_SIZE - margin_y
            calib_grid = [(margin_x, margin_y), (mid_x, margin_y), (right_x, margin_y), (margin_x, mid_y),
                          (mid_x, mid_y), (right_x, mid_y), (margin_x, bot_y), (mid_x, bot_y), (right_x, bot_y)]

        if landmarks:
            for idx in [33, 160, 158, 133, 153, 144, 362, 385, 387, 263, 373, 380]:
                cx, cy = map_to_crop(landmarks[idx].x * raw_w, landmarks[idx].y * raw_h)
                cv2.circle(cropped_frame, (cx, cy), 2, (0, 255, 0), -1)
            for idx in [468, 473]:
                cx, cy = map_to_crop(landmarks[idx].x * raw_w, landmarks[idx].y * raw_h)
                cv2.circle(cropped_frame, (cx, cy), 3, (0, 0, 255), -1)

        overlay = cropped_frame.copy()
        cv2.rectangle(overlay, (0, 0), (CROP_SIZE, 102), (20, 20, 20), -1)
        cv2.addWeighted(overlay, 0.6, cropped_frame, 0.4, 0, cropped_frame)

        if state == -1:
            draw_hud_text(cropped_frame, "STATUS: INITIALIZING EYE SENSORS...", (20, 50), 0.85, (0, 165, 255), 2)
            step_timer = time.perf_counter()
        elif calib_active:
            elapsed = time.perf_counter() - step_timer
            remain = max(0.0, calib_duration - elapsed)
            tx, ty = int(calib_grid[calib_step][0]), int(calib_grid[calib_step][1])
            pulse = int(5.0 * math.sin(time.perf_counter() * 8.0))

            cv2.circle(cropped_frame, (tx, ty), 22 + pulse, (0, 255, 255), 2, cv2.LINE_AA)
            cv2.circle(cropped_frame, (tx, ty), 12, (0, 0, 255), -1, cv2.LINE_AA)
            cv2.circle(cropped_frame, (tx, ty), 3, (255, 255, 255), -1, cv2.LINE_AA)
            draw_hud_text(cropped_frame, f"CALIBRATION: DOT {calib_step + 1}/9  ({remain:.1f}s)", (20, 50), 0.85,
                          (0, 255, 255), 2)

            if elapsed > 1.2 and is_valid_gaze:
                current_dot_samples.append((smooth_yaw, smooth_pitch))
                baseline_areas.append(get_face_area(landmarks, raw_w, raw_h))

            if elapsed >= calib_duration:
                if not current_dot_samples:
                    # No valid gaze while this dot was shown (face lost / re-calibrating):
                    # retry the same dot rather than fabricating a 0.0 deg sample for the fit.
                    step_timer = time.perf_counter()
                else:
                    med_yaw = float(np.median([s[0] for s in current_dot_samples]))
                    med_pitch = float(np.median([s[1] for s in current_dot_samples]))
                    collected_features.append(build_poly_features(med_yaw, med_pitch))
                    target_screen_pts.append([tx, ty])
                    current_dot_samples = []
                    calib_step += 1
                    step_timer = time.perf_counter()

                if calib_step >= len(calib_grid):
                    baseline_face_area = float(np.median(baseline_areas))
                    A = np.array(collected_features, dtype=np.float64)
                    targets = np.array(target_screen_pts, dtype=np.float64)
                    reg_x, reg_y = Ridge(alpha=0.5).fit(A, targets[:, 0]), Ridge(alpha=0.5).fit(A, targets[:, 1])
                    calib_active = False
        else:
            if smooth_yaw is not None and smooth_pitch is not None:
                if reg_x is not None and reg_y is not None:
                    feat = build_poly_features(smooth_yaw, smooth_pitch).reshape(1, -1)
                    raw_cx, raw_cy = float(reg_x.predict(feat)[0]), float(reg_y.predict(feat)[0])

                    current_area = get_face_area(landmarks, raw_w, raw_h)
                    raw_multiplier = float(np.sqrt(baseline_face_area / current_area)) if current_area > 0 else 1.0
                    multiplier = min(raw_multiplier, 2.0)

                    mid_x, mid_y = CROP_SIZE // 2, CROP_SIZE // 2
                    scaled_cx = mid_x + ((raw_cx - mid_x) * multiplier)
                    scaled_cy = mid_y + ((raw_cy - mid_y) * multiplier)
                else:
                    # Direct normalized mapping matching GazeNative::setPointer when --skip-calib is used
                    scaled_cx = angle_to_norm_coord(smooth_yaw) * CROP_SIZE
                    scaled_cy = angle_to_norm_coord(smooth_pitch, invert=True) * CROP_SIZE

                if cursor_smooth_x is None:
                    cursor_smooth_x, cursor_smooth_y = scaled_cx, scaled_cy
                else:
                    c_alpha = 0.20
                    cursor_smooth_x = (c_alpha * scaled_cx) + ((1.0 - c_alpha) * cursor_smooth_x)
                    cursor_smooth_y = (c_alpha * scaled_cy) + ((1.0 - c_alpha) * cursor_smooth_y)

                cursor_x = int(np.clip(cursor_smooth_x, 15, CROP_SIZE - 15))
                cursor_y = int(np.clip(cursor_smooth_y, 15, CROP_SIZE - 15))

                if last_cursor_x is None:
                    last_cursor_x, last_cursor_y = cursor_x, cursor_y
                else:
                    dist = math.hypot(float(cursor_x - last_cursor_x), float(cursor_y - last_cursor_y))
                    if dist < 8.0:
                        cursor_x, cursor_y = last_cursor_x, last_cursor_y
                    else:
                        last_cursor_x, last_cursor_y = cursor_x, cursor_y

                # Cast explicitly to native Python int to satisfy PyCharm and OpenCV
                cx, cy = int(cursor_x), int(cursor_y)
                cv2.circle(cropped_frame, (cx, cy), 15, (0, 0, 255), -1, cv2.LINE_AA)
                cv2.circle(cropped_frame, (cx, cy), 18, (255, 255, 255), 3, cv2.LINE_AA)
                cv2.circle(cropped_frame, (cx, cy), 2, (0, 0, 0), -1, cv2.LINE_AA)

                draw_hud_text(cropped_frame,
                              f"EYE: (Y:{smooth_yaw:.1f} P:{smooth_pitch:.1f}) | HEAD: (Y:{head_yaw:.1f} P:{head_pitch:.1f})",
                              (20, 35), 0.65, (255, 255, 255), 2)

            draw_hud_text(cropped_frame, f"STATE: {state_text}", (20, 70), 0.85, state_color, 2)

        det_mode = get_detector_mode_label(tracker, args.blink_mode)
        draw_hud_text(cropped_frame, f"MODE: {det_mode}  |  [r: recalib | q: quit]", (20, 94), 0.50, (200, 220, 255), 1)

        cv2.imshow('Gaze Intent Test', cropped_frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        if key == ord('r'):
            recalibrate_eye_baseline(tracker)
            smooth_yaw = smooth_pitch = None
            cursor_smooth_x = cursor_smooth_y = None
            last_cursor_x = last_cursor_y = None
            print("[CALIB] Eye baseline recalibration triggered ('r').")
        if args.duration > 0.0 and post_baseline_start is not None:
            if (time.perf_counter() - post_baseline_start) >= args.duration:
                print(f"[DIAG-LOG] Reached requested duration ({args.duration:.1f}s post-baseline). Stopping...")
                break

    cap.release()
    cv2.destroyAllWindows()
    tracker.shutdown()


if __name__ == "__main__":
    main()