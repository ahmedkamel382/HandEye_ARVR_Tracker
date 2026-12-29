# hand7 / OS7 — Mandatory 7-class gesture OS integration design (rev 3)

- **Status:** DESIGN REV 3 — **STOP before deletions**: the superseding scope removes the 3-class path entirely, but several removals touch other owners' code and CI/frozen baselines (§24). No deletions, camera, real mouse, push or PR.
- **Rev 3 changelog (superseding addition):**
  1. **Breaking scope:** 7-class becomes the only hand model; `three_class` / `hand_model` switch / additive compatibility are dropped from the working branch. Pinch click/drag, legacy `HandGesture {Neutral, Pinch, Fist}`, its 4-state debouncer, static 3-class `hand_forest` link, `hand_gesture_rf.pkl`, 3-class Python path, 3-class UI/settings, and CI/ctest 3-class checks are to be removed **only after owner sign-off** (§24).
  2. Distinct state encoding `100 + class` (`0 = none`) between core and `os_integration`; legacy ids `1`/`2` from an older core are ignored, counted as `unknown_states`, and logged once. Mismatch-matrix tests required.
  3. Settings version bump and migration dropping `pinch_onset_seconds`, `pinch_release_seconds`, `fist_action` silently while preserving gaze/blink/DSP keys and never rewriting gaze Y sign; rollback becomes reinstall v1.0.0.
  4. Fail-closed startup check for missing/invalid/wrong-SHA C10 DLL; cursor movement unaffected, gesture actions disabled.
  5. Fist enter-threshold sweep (0.75/0.80/0.85/0.90 × stay 0.55/0.60/0.65), measured latency table, isolated-worktree commands (§§16, 17, 21).
  6. Governance: breaking change requires Haitham (os_integration owner) and Ahmed (owner) approval; must not merge to `first-full-working-demo` before the defense without explicit approval; report/deck statements that become false listed in §25.
- **Rev 2 changelog (2026-12-28):**
  1. Added stage data-flow table (§15) and chose **amendment 1(a)**: optional `stay threshold` inside `Hand7Policy` (C++ and Python identical, disabled by default so today's behaviour is unchanged); `FramePayload` contract unchanged; core-engine files listed separately (owner Engineer 1).
  2. Added latency budget table (§16) across 10/20/30 FPS and reduced interpreter onset/release so the 5-frame model debounce is not triple-counted.
  3. Full-chain replay (§17) runs raw `p0..p6` through `Hand7Policy` then the interpreter; added one-page guided second-user protocol with exact commands; all replay-derived defaults marked **single-user derived**.
  4. Added baseline-loader rollback test (§18) and safe version-3 write rule (`version 3` only when `hand_model=seven_class`).
  5. C API compatibility (§19): append-only fields, size/version checks, tester `EXPECTED_VERSION` bump with clear error.
  6. Held-button ledger v2 (§20): PID + boot-time check + `GetAsyncKeyState` gating + unit tests + manual procedure.
  7. Confirmed HandEyeTester Simulation mode (never injects) and gave exact dry-run command (§21); do not run it.
  8. Scope narrowed to **PR A only** (§22): `hand_model`, `Hand7Gesture`, fist drag, palm pause, cursor freeze/look-back, release-on-X safety, fail-closed DLL, C10 packaging, tester flags, tests. Peace/right-click and like/dislike/scroll remain in PR B design; interpreter made table-driven.
  9. Added build/ctest/package/trial-merge/size-delta and final-output requirements (§23).
- **Isolated worktree:** `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7`
- **Baseline:** `origin/first-full-working-demo` @ `d679dae66b657996686f300e30a0f9e47cc132e0`
- **Date:** 2026-12-28
- **Author:** Engineer 2 (Hand Tracking) — design proposal for Haitham (Engineer 5, `os_integration` owner) and Ahmed (project owner).

---

## 1. Purpose, scope, and governance

Add an **additive, opt-in 7-class hand-gesture path** to `core_engine/os_integration/` using the C10 `hand_gesture_7class_c10.dll` (with committed S5 as configurable fallback), while leaving the shipped 3-class `HandGesture {Neutral, Pinch, Fist}` path, its debouncer, its settings, its tests, and the shipped v1.0.0 installer completely untouched.

**Hard constraints**
- Work ONLY in the isolated worktree above. Never touch the main working tree, existing worktrees, the shipped v1.0.0 installer, or any file under `C:\HandEye*\` release folders.
- Package/build output goes to `<isolated worktree>\out\package`, never to the main tree or release folders.
- No push, no PR, no force push, no merge, no camera, no real mouse movement, never print tokens.
- No changes to DSP parameters, frozen baselines, scorer, or existing 3-class behaviour/tests.
- Timebox: if a step fails twice, STOP and report.

**Review ownership**
| Reviewer | Must review |
|---|---|
| **Haitham (`@Heithamreal`, Engineer 5)** | `os_integration` owner — all `core_engine/os_integration/**` changes, including `types`, `gesture_interpreter`, `os_controller`, `settings`, `input_sink`, `win32_input`, `capi/osi_capi`, `app/*`, `tests/*`, `tester/*`, and the live-test plan. No merge without his approval. |
| **Ahmed (`@ahmedkamel382`, project owner)** | Packaging profile, launcher, `-Hand7Dll` acquisition/SHA enforcement, installer impact, and DRAFT PR governance. |
| **Engineer 1 (Karim / acting implementer)** | `core_engine/src/main.cpp` / `hand7_dll_model.hpp` fail-closed missing/invalid DLL behaviour and `FramePayload` contract preservation. |
| **Engineer 2 (Omar)** | hand7 model identities, C10/S5 evidence, replay methodology, and `HandTracker(use_hand7=True)` tester wiring. |

Frozen baselines read and preserved: Contract v1.1, Timing Lab v0.2, FAST V2 Revision 02, locked scorer, `assets/hand7/README.md` (S5/C10 class IDs and metrics), `core_engine/os_integration/README.md` (3-class behaviour, safety policy, resume paths), `E2_HAND_GESTURE_HANDOFF_FOR_HAITHAM.md`, and `os_integration.ini` settings_version 2 migration rules.

---

## 2. Baseline, constraints, and frozen baselines

- Baseline commit: `d679dae66b657996686f300e30a0f9e47cc132e0`.
- PR #24 (`hand7` opt-in) is already merged (`6bce6a72`): `assets/hand7/hand_gesture_7class_s5.dll` (34,679,808 B), `model_s5.pkl`, `model_c10.pkl`, `core_engine/include/hand7_dll_model.hpp`, `--hand7` / `--hand7-dll`, and `HandTracker(use_hand7=True)` (default `False`).
- `assets/hand7/README.md` class IDs: `0=no_gesture`, `1=palm`, `2=fist`, `3=dislike`, `4=like`, `5=peace`, `6=one`.
- Current OS layer (`d679dae`): `HandGesture {Neutral=0, Pinch=1, Fist=2}`, `StateDebouncer::kMaxStates=4`, `kSettingsVersion=2`, `OSI_CAPI_VERSION=4`, `ActionType {ButtonDown, ButtonUp, Click, TogglePause}`.
- Current README states: "Scrolling: there is no scroll gesture yet. Adding one means a new `ActionType` plus a `MOUSEEVENTF_WHEEL` input."
- `origin/engineer5/*` branches for later trial-merge conflict report:
  - `engineer5/joint-gaze-calibration` @ `4e8bed5835e0fded99521e6d4155f321bd89d8c3`
  - `engineer5/tester-input-validation` @ `b75e8aa049d8af8230d849b7b43ba66f856e4405`

---

## 3. Replay data inventory (exact folder check)

Exact folder: `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7\live_runs\` — **EXISTS**, 45 files (20 CSV + 20 JSON + 5 `*_analysis.json`), dated 2026-12-09 through 2026-12-17. Full names, sizes and timestamps are in **Appendix A**.

- **C10 guided probability CSVs (7):** `guided_20261209_090637.csv`, `guided_20261209_091036.csv`, `guided_20261209_091352.csv`, `guided_20261209_091654.csv`, `guided_20261209_094100.csv`, `guided_20261209_094830.csv`, `guided_20261216_114419.csv`. Manifest `guided_20261216_114419.json` confirms `model_c10.pkl`, `threshold=0.75`, `probability_source="dll+compare"`, `guided=true`, 653 frames, 166 no-hand frames, and 0 DLL-vs-pickle class mismatches.
- **S5 f32-rounded compare CSVs (13):** `s5_f32round_guided_compare_*.csv` via `model_s5.pkl` / `hand_gesture_7class_s5.dll`.
- CSV columns: `timestamp_s,round,frame,step,ground_truth,hand_detected,prob_source,p0,p1,p2,p3,p4,p5,p6,max_abs_prob_diff,class_mismatch,dll_pred,pkl_pred` — i.e. raw 7-class probabilities plus guided ground truth from the recorded steps.

Because the CSVs exist, offline replay is **NOT BLOCKED by data availability**; the C10 DLL itself is not present locally and must be downloaded and SHA-verified for packaging (Section 5).

---

## 4. Additive architecture (no replacement)

The earlier plan's "replace HandGesture" and "3-class ignored only at runtime" conflict is resolved **additively**:

1. `types.hpp`: keep `enum class HandGesture {Neutral=0, Pinch=1, Fist=2}` unchanged. Add `enum class Hand7Gesture : std::int32_t {NoGesture=0, Palm=1, Fist=2, Dislike=3, Like=4, Peace=5, One=6}` and `hand7_gesture_from_int(0..6)`. Append `ActionType::ScrollUp`, `ScrollDown`, `Pause` (do **not** renumber 0..3).
2. `types.cpp`: add `hand7_gesture_from_int`; leave `hand_gesture_from_int` (0..2) unchanged.
3. `gesture_interpreter.hpp/.cpp`: keep `StateDebouncer`, `kMaxStates=4`, `GestureSettings`, and `GestureInterpreter` 3-class logic untouched. Add `Hand7GestureSettings`, `Hand7GestureInterpreter` with its own 7-state debouncer, per-class onset/release, confidence hysteresis, hold watchdog, refractory and scroll rate state.
4. `settings.hpp/.cpp`: add `enum class HandModel {ThreeClass, SevenClass}` (code default `ThreeClass`), `Hand7GestureSettings`, `Hand7SafetySettings`; bump `kSettingsVersion` to 3. Migration keeps every old key, sets `hand_model=three_class`, and never rewrites gaze Y sign again.
5. `os_controller.hpp/.cpp`: `update()` dispatches on `settings_.gestures.hand_model`. In `three_class` mode the existing path is byte-for-byte behaviourally unchanged (including `unknown_states` for 3..6). In `seven_class` mode `hand7_gesture_from_int(0..6)` is used and the new interpreter + cursor policy + safety rules apply.
6. `osi_capi.h/.cpp`: bump `OSI_CAPI_VERSION` to 5; add `OSI_ACTION_SCROLL_UP`, `OSI_ACTION_SCROLL_DOWN`, `OSI_ACTION_PAUSE`, `OSI_EVENT_SCROLL`; add report fields `hand_model`, `confirmed_hand7`, `hand7_confidence`, `hand7_max_hold_active`. Legacy fields keep their meaning in `three_class`.
7. `input_sink.hpp` and `win32_input.hpp/.cpp`: add `scroll(int wheel_delta)` using `MOUSEEVENTF_WHEEL`; `TeeSink` records scroll events; dry-run sink never touches Windows.
8. Package default config (separate packaging profile / packaged `os_integration.ini`) sets `hand_model=seven_class`; **source code default stays `three_class`**.

**Fail-closed in seven_class mode:** if the C10 DLL is missing or invalid, emit a visible tray/log error, emit **no gesture actions**, and leave cursor movement unaffected. No silent fallback to 3-class. `core_engine/src/main.cpp` and `hand7_dll_model.hpp` will be inspected in Build mode to confirm whether `--hand7` already fails closed or needs a check.

---

## 5. Model acquisition, SHA-256, packaging and fail-closed policy

- Required model: `hand_gesture_7class_c10.dll` from release `hand7-assets-v1`, 68,670,976 B, SHA-256 **`155FD14D81AB2D539F08E021B0F0744228350ACD4F24EC3E6BF08D9BF9C833D9`**.
- Committed fallback: `assets/hand7/hand_gesture_7class_s5.dll` (34,679,808 B), selectable via configuration.
- `build_package.ps1` gains `-Hand7Dll <path>`. If omitted, it uses `gh release download hand7-assets-v1 --repo ahmedkamel382/HandEye_ARVR_Tracker --dir <temp worktree>` (never printing tokens). It computes SHA-256 and **FAILS immediately** on mismatch before staging.
- Staged package copy list includes the chosen DLL under `assets\hand7\`; packaged default `os_integration.ini` sets `hand_model=seven_class`; packaged launcher passes `--hand7 --hand7-dll assets\hand7\hand_gesture_7class_c10.dll`.
- Package output stays `<isolated worktree>\out\package`. `check_installer.ps1` verifies DLL presence and SHA-256.
- Measure compressed (installer, if Inno Setup is available) and uncompressed staged-package size delta versus v1.0.0 baseline.

---

## 6. Cursor policy per class (new section)

### 6.1 Exactly how pinch uses `CursorLock` today

Verified in `os_controller.cpp`, `cursor_stabilizer.hpp`, `cursor_stabilizer.cpp`:

- `OsController` builds `hand_lock_` with `{stabilization.anchor_lookback_seconds = 0.10, post_click_hold_seconds = 0.15, drag_threshold_px = 30.0}`.
- Each frame: `pinch_held = (gestures_.confirmed_hand() == HandGesture::Pinch)`, then
  `hand_lock_.update(hand_live, hand_raw != HandGesture::Neutral, pinch_held, t)`.
- `CursorLock::update` pushes `live` into a 64-entry `PositionHistory`; `gesture_active = gesture_active || button_held`.
- On the first active frame it calls `history_.at_or_before(t - lookback_seconds)` (default 0.10 s) and freezes the cursor at that **pre-gesture anchor** (`anchor_`), recording `live_at_lock_`.
- If `live` moves more than `escape_px=30` from `live_at_lock_` while `button_held`, it enters **dragging** with `drag_offset_ = anchor_ - live_at_lock_`, so the cursor follows live with a constant offset (the drag).
- If `live` moves far without a button, it cancels the lock and marks `suppressed_` until the gesture ends.
- After `gesture_active` ends, the cursor stays locked for `post_hold_seconds=0.15`, then resumes following `live`.
- On `TrackerState::Lost`, `hand_live` is empty, so history is not pushed and `last_output_` is returned: the cursor stays put.

Pinch pulls landmark 8 toward the thumb, so this snap-back keeps the click on target. For 7-class, landmark 8 is **not a pointing finger** in `fist`, `like`, `dislike`, `palm` or `peace`; the cursor policy must freeze the pointer in those states.

### 6.2 Per-class cursor policy (seven_class mode)

Each class gets configurable `hand7_lookback_<class>_seconds` (default **0.10 s**, reusing the same `PositionHistory` / `CursorLock` look-back mechanism) and a shared `post_hold_seconds = 0.15 s` unless overridden.

| Class | Cursor while gesture held | Look-back / return anchor | Movement after release |
|---|---|---|---|
| `0 no_gesture` | Follow landmark 8 normally | none | immediate |
| `6 one` | Follow landmark 8 normally (index extended) | none | immediate |
| `2 fist` | Freeze on confirmed onset (until drag escape) | `at_or_before(t - hand7_lookback_fist)`; drag uses existing `drag_offset_` | after release debounce + `post_hold_seconds`, resume from live position |
| `3 dislike` | Freeze while held | `at_or_before(t - hand7_lookback_dislike)` | after release + `post_hold_seconds` |
| `4 like` | Freeze while held | `at_or_before(t - hand7_lookback_like)` | after release + `post_hold_seconds` |
| `5 peace` | Freeze while held | `at_or_before(t - hand7_lookback_peace)` | after release + `post_hold_seconds` |
| `1 palm` | Freeze; control paused after 0.8 s onset | `at_or_before(t - hand7_lookback_palm)` | no resume from palm; only explicit resume (Section 8) |

**Class changes mid-hold:** release any held button immediately (fist), clear the current lock anchor, and re-evaluate the new class. If the new class also freezes the cursor, take a fresh `lookback` anchor from history (no jump to the curled fingertip); if the new class is `0` or `6`, unlock after `post_hold_seconds` and follow live. No click/scroll is emitted on a class transition alone.

**Pointing accuracy cannot be validated by offline replay** — the probability CSVs have no landmark-8 trajectory or screen target. It needs a live test with Haitham (Section 11).

---

## 7. Action mapping (seven_class mode)

| Class | Action | Timing / safety |
|---|---|---|
| `0 no_gesture` | none | cursor follows |
| `6 one` | none | cursor follows |
| `2 fist` | `ButtonDown Left` on onset, `ButtonUp Left` on release (hold-to-drag) | hysteresis + max-hold watchdog (Section 9) |
| `5 peace` | `Right Click`, one-shot | onset > fist onset, refractory ≥ 1.0 s, must release before re-firing |
| `4 like` | `ScrollUp` while held | rate-limited, stop on release/hand loss |
| `3 dislike` | `ScrollDown` while held | rate-limited, stop on release/hand loss |
| `1 palm` | `Pause` only, never resume | 0.8 s onset, visible notification/log (Section 8) |

Cursor movement continues in every class except when paused or hand lost; this will be asserted in unit tests and in `OsController::update`.

---

## 8. Palm pause, visible feedback, and resume paths

- **Onset:** `hand7_palm_onset_seconds = 0.8` (configurable, longer than fist and peace onsets).
- **Action:** `ActionType::Pause` (distinct from `TogglePause`); ignored while already paused or inhibited; never resumes.
- **Visible feedback:** tray balloon/notification and `handeye_tray.log` line explicitly stating "Paused by palm gesture — resume explicitly", plus a main-window status update. No resume on palm release.
- **Every existing resume path today** (from `core_engine/os_integration/README.md`):
  1. `Ctrl+Alt+P` hotkey.
  2. Tray icon right-click menu → Start.
  3. Main window → Start.
  4. HandEye Tester → Activate / Space.
  - `start_active = true` in `os_integration.ini` is ignored by design and cannot resume.
- **Open question for Haitham:** a hands-free user cannot press `Ctrl+Alt+P`. Options to discuss (NOT implemented here):
  - (A) deliberate sustained **left wink** (≥ 0.5 s, guarded against reflexive blinks by existing `wink_onset_seconds`),
  - (B) deliberate **sustained closure** toggling pause (currently eye closure pauses but never resumes),
  - (C) explicit two-step hands-free unlock (e.g. `one` hold + `peace` within 2 s),
  - (D) keep hotkey/tray-only and document hands-free limitation.
  Safety bias: any resume gesture must be distinct from `no_gesture`, `one`, and natural blinks, and configurable/disableable.

---

## 9. Safety design

### 9.1 Fist held actions and hysteresis

- `ButtonDown Left` only after `hand7_fist_onset_seconds` (default **0.30 s**) with enter confidence `hand7_fist_enter_confidence` default **0.75**.
- `ButtonUp Left` only after `hand7_fist_release_seconds` (default **0.45 s**, strictly longer than onset) with stay confidence `hand7_fist_stay_confidence` default **0.55** (lower than enter). Dips below enter but above stay do **not** start release; only sustained `p2 < stay` for `release_seconds` emits `ButtonUp`.
- **Derived from replay data, not guesses:** on the 7 recorded C10 guided CSVs (589 detected true-fist frames), `p2` q10/q50/q90 = `0.963 / 0.989 / 0.990`, and only **7/589 (1.2%)** true-fist frames are below 0.75. On 2,348 true `no_gesture` frames, `p2` q90 = `0.140` and only 3 frames have `p2 ≥ 0.55`. Thus enter 0.75 / stay 0.55 gives a wide separation for the recorded guided runs.
- **Discrepancy to document and investigate:** user-supplied C10 offline confusion-matrix figure states ~**23% of true fist frames are rejected to `no_gesture` at 0.75**; that is much higher than the 1.2% in the guided live CSVs. The release debounce + stay-threshold hysteresis is specifically designed to absorb such intermittent dips without premature `ButtonUp`; the replay report will quantify premature `ButtonUp` per 5 s hold with and without hysteresis on the actual CSVs and state that the offline 23% figure comes from a different dataset cut.
- **Max-hold watchdog:** `hand7_max_hold_seconds` default **30 s** (configurable, generous); emits `ButtonUp` and logs when exceeded.

### 9.2 Always release held buttons

`ButtonUp` is emitted on: hand lost beyond grace (`TrackerState::Lost` → immediate), palm pause, `set_active(false)`, `set_inhibited(true)`, `set_clicks_enabled(false)`, stale input (`stale_input_seconds = 0.5`), `osi_release_all`, `apply_settings`, `set_screen_geometry`, `~OsController`, and app exit. Existing `OsController` already releases on pause/inhibit/stale/settings/geometry/destruction; seven_class adds the new triggers and reuses the same retry-pending-release logic.

### 9.3 Launcher release-all after process exit

`core_engine.exe` hosts `TrayApp`/`OsController` and injects input via `win32::InputInjector` (`HandEye.exe` is only the launcher). `~OsController` releases on clean exit, but `TerminateProcess`/crash bypasses destructors. No existing out-of-process watchdog was found.

**Design:** maintain a small held-button ledger (only buttons this app actually pressed) updated on each `ButtonDown`/`ButtonUp` in `OsController` and exposed to the launcher via a per-user temp file (or named shared memory). When `HandEye.exe` observes `core_engine.exe` exit (clean or unexpected), it reads the ledger and injects `MOUSEEVENTF_LEFTUP/RIGHTUP/MIDDLEUP` **only** for buttons listed as held by this app, then clears the ledger. It must **never** inject UP for a button this app did not press, so a physical press by the user is not disturbed. Verification: unit test for ledger logic plus a manual procedure where the operator holds a physical mouse button while the engine is killed and confirms the physical button is not released/interfered with.

### 9.4 Scroll, peace, rate limits

- Scroll unit: `WHEEL_DELTA` multiples (120 per notch). Default conservative: **one notch per 0.25 s** (`hand7_scroll_period_seconds = 0.25`, `hand7_scroll_wheel_delta = 120`); configurable.
- Peace: `hand7_peace_onset_seconds = 0.45` (> fist 0.30), `hand7_peace_refractory_seconds = 1.2` (≥ 1.0), one-shot, must return below stay/released before it can fire again.
- Scroll and right-click stop immediately on release and on `Lost`; no action while hand lost.
- All new timings/thresholds appear in settings, `main_window.cpp`/`settings_model.cpp` UI rows, and `osi_capi.h/.cpp`.

---

## 10. Offline replay methodology and derived thresholds

1. Replay each C10 guided probability CSV through the full chain (Hand7Policy → Hand7GestureInterpreter) using `timestamp_s`, `step`, `ground_truth`, `hand_detected`, `p0..p6` as the only inputs. No camera, no mouse, no DLL execution during replay.
2. Sweep enter threshold `0.75 / 0.80 / 0.85 / 0.90` × stay threshold `0.55 / 0.60 / 0.65` (stay enabled; debounce N=5; fist onset 0.10, fist release 0.20, palm onset 0.55). Per setting: fist recall, time to `ButtonDown`, premature `ButtonUp` count per 5 s hold, false `ButtonDown` and false `Pause` per minute on `RELAXED` / foreign steps, with exposure seconds.
3. State sample sizes per class and explicitly say the data cannot prove rarer events (e.g. <1 per 1,000 h).
4. Note the C10 confusion-matrix leakage risk supplied by Ahmed: `two_up` folded gestures leak into `peace` ~40%, and `no_gesture → peace` 278 frames. In the recorded guided CSVs `no_gesture → peace` is 0/2348, so this risk is dataset/condition-specific and must be kept in the live-test plan.

**Measured sweep (7 C10 guided runs, 589 detected fist frames, ~9.3 FPS).** Recall is 100 % (11/11 fist segments) for enter ≤ 0.94; the only recall cliff is at enter ≥ 0.95 (10/11). False `ButtonDown` = 0 and false `Pause` = 0 for enter 0.70..0.94; at enter ≤ 0.65 one false palm pause appears (0.275/min). Premature `ButtonUp` = 0 in every setting (0 per 5 s hold). Time to `ButtonDown` is ≈0.56 s (median) for enter 0.80–0.94, ≈0.56 s also at 0.75/0.70 (all three identical on this dataset).

**Default choice (single-user derived):** enter threshold **0.85** (mid-plateau of 0.70–0.94, with margin to the recall cliff at 0.95 and to the 0.65 false-pause edge), stay threshold **0.55** with the stay threshold enabled (hysteresis), debounce N=5. Labelled single-user derived. The raw grid and numbers are recorded in `hand7/OS7/replay_report.md` and `hand7/OS7/verification.md`.

---

## 11. Live test plan for Haitham and rollback procedure

**Live test plan (real machine, Haitham-owned, not performed by Engineer 2):**
1. Drag a window with `fist`: verify `ButtonDown` after onset, smooth drag, `ButtonUp` on release, max-hold watchdog.
2. Right-click with `peace`: verify one-shot, refractory ≥ 1.0 s, no repeat while held.
3. Scroll with `like` / `dislike`: verify direction, 1 notch / 0.25 s rate, immediate stop on release.
4. Accidental `palm` pause: verify visible notification/log and that palm does not resume.
5. Hand lost mid-drag: verify `ButtonUp` and cursor stay.
6. App kill mid-drag: verify launcher ledger release-all does not interfere with a physical button press.
7. Cursor policy per class: verify pre-gesture look-back anchor, no jump into curled fingertip, resume after release.

**Rollback procedure:** set `hand_model = three_class` in `%APPDATA%\HandEyeTracker\os_integration.ini` (or use the packaged 3-class profile); the v1.0.0 installer and shipped default behaviour are unaffected. Delete/ignore the C10 DLL if needed; no DSP or model files are altered.

---

## 12. File-change list, line estimates, trial-merge and follow-up PR split

Estimated additive/changed lines (to be replaced by exact counts after implementation):

| File | Est. lines | Reviewer |
|---|---:|---|
| `core_engine/os_integration/include/os_integration/types.hpp`, `src/types.cpp` | +40 | Haitham |
| `include/os_integration/gesture_interpreter.hpp`, `src/gesture_interpreter.cpp` | +300 | Haitham |
| `include/os_integration/settings.hpp`, `src/settings.cpp` | +160 | Haitham |
| `include/os_integration/os_controller.hpp`, `src/os_controller.cpp` | +150 | Haitham |
| `include/os_integration/input_sink.hpp`, `include/os_integration/win32_input.hpp`, `src/win32_input.cpp` | +60 | Haitham |
| `capi/osi_capi.h`, `capi/osi_capi.cpp` | +70 | Haitham |
| `app/main_window.cpp`, `settings_model.cpp`, `tray_app.cpp` | +180 | Haitham |
| `tests/test_os_integration.cpp` (+ any other os_integration tests) | +300 | Haitham |
| `tester/tester_engine.py`, `tester/tester_app.py`, `tester/osi_capi.py` | +80 | Haitham / Omar |
| `packaging/build_package.ps1`, `check_installer.ps1`, `handeye.iss` (if needed) | +90 | Ahmed |
| `packaging/launcher/handeye_launcher.cpp` | +90 | Ahmed / Haitham |
| `core_engine/src/main.cpp`, `include/hand7_dll_model.hpp` (only if fail-closed check needed) | +40 | Engineer 1 |
| `hand7/OS7/design.md`, `replay_report.md`, `verification.md` | +450 | all |

**Trial-merge check (later Build step):** merge-test the implementation branch against `origin/engineer5/joint-gaze-calibration` (`4e8bed5`) and `origin/engineer5/tester-input-validation` (`b75e8aa`), report conflicts, no force push.

**Follow-up PR split if scope must shrink:**
- **Minimal PR A:** `hand_model` setting + `Hand7Gesture` enum + C10 packaging/SHA + `fist` drag + `palm` pause + held-button/watchdog/release-all safety + cursor freeze for those two classes.
- **Follow-up PR B:** `peace` right-click, `like`/`dislike` scroll, per-class look-back polish, C API scroll events, tester UI extensions, and remaining live-test findings.

---

## 13. Risks, limitations, and what could not be verified yet

- **C10 DLL not present locally** — must be downloaded from `hand7-assets-v1` and SHA-verified (`155FD14D…`) in Build mode. Tokens must never be printed.
- **Offline 23% fist rejection vs 1.2% in guided CSVs** — different dataset cuts; hysteresis defaults derived from the guided CSVs, and the discrepancy must be reported, not hidden.
- **Peace leakage (`two_up` ~40%, `no_gesture` 278 frames in offline C10 matrix)** — risk of false right-clicks in folded/unguided conditions; mitigated by onset > fist, refractory ≥ 1.0 s, and live testing.
- **Pointing accuracy / cursor look-back quality** — cannot be validated offline; requires Haitham's live test.
- **Process-kill stuck-button behaviour** — no existing out-of-process watchdog; ledger design not yet implemented or tested.
- **Installer build** — may be limited by vcpkg cache or Inno Setup; will report if blocked.
- **No camera or real mouse** — Engineer 2 will not run live tracking or input validation.
- **Governance** — `os_integration` is Haitham's component; final DRAFT PR requires his review and Ahmed's owner sign-off.

---

## 14. Appendix A — Exact replay file inventory

Folder: `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7\live_runs\` — **EXISTS**, 45 files.

| File | Size (B) | Modified |
|---|---:|---|
| `guided_20261209_090637.csv` | 140106 | 2026-12-09 09:09:13 |
| `guided_20261209_090637.json` | 725 | 2026-12-09 09:09:13 |
| `guided_20261209_090637_analysis.json` | 30035 | 2026-12-09 09:25:01 |
| `guided_20261209_091036.csv` | 141376 | 2026-12-09 09:13:11 |
| `guided_20261209_091036.json` | 725 | 2026-12-09 09:13:12 |
| `guided_20261209_091036_analysis.json` | 29742 | 2026-12-09 09:25:06 |
| `guided_20261209_091352.csv` | 143016 | 2026-12-09 09:16:28 |
| `guided_20261209_091352.json` | 725 | 2026-12-09 09:16:29 |
| `guided_20261209_091352_analysis.json` | 29519 | 2026-12-09 09:25:12 |
| `guided_20261209_091654.csv` | 139463 | 2026-12-09 09:19:29 |
| `guided_20261209_091654.json` | 723 | 2026-12-09 09:19:30 |
| `guided_20261209_091654_analysis.json` | 29903 | 2026-12-09 09:25:18 |
| `guided_20261209_094100.csv` | 70341 | 2026-12-09 09:42:18 |
| `guided_20261209_094100.json` | 718 | 2026-12-09 09:42:18 |
| `guided_20261209_094830.csv` | 87812 | 2026-12-09 09:49:48 |
| `guided_20261209_094830.json` | 990 | 2026-12-09 09:49:48 |
| `guided_20261209_094830_analysis.json` | 28925 | 2026-12-09 09:52:44 |
| `guided_20261216_114419.csv` | 81841 | 2026-12-16 11:45:37 |
| `guided_20261216_114419.json` | 988 | 2026-12-16 11:45:37 |
| `s5_f32round_guided_compare_1_20261216_114009.csv` | 82606 | 2026-12-16 11:41:27 |
| `s5_f32round_guided_compare_1_20261216_114009.json` | 1029 | 2026-12-16 11:41:27 |
| `s5_f32round_guided_compare_2_20261216_115711.csv` | 84143 | 2026-12-16 11:58:29 |
| `s5_f32round_guided_compare_2_20261216_115711.json` | 1030 | 2026-12-16 11:58:30 |
| `s5_f32round_guided_compare_20261215_145842.csv` | 62937 | 2026-12-15 14:59:42 |
| `s5_f32round_guided_compare_20261215_145842.json` | 1029 | 2026-12-15 14:59:43 |
| `s5_f32round_guided_compare_20261216_113828.csv` | 84819 | 2026-12-16 11:39:46 |
| `s5_f32round_guided_compare_20261216_113828.json` | 1029 | 2026-12-16 11:39:47 |
| `s5_f32round_guided_compare_3_20261216_200548.csv` | 59968 | 2026-12-16 20:06:45 |
| `s5_f32round_guided_compare_3_20261216_200548.json` | 1027 | 2026-12-16 20:06:46 |
| `s5_f32round_guided_compare_4_20261216_200902.csv` | 79170 | 2026-12-16 20:10:20 |
| `s5_f32round_guided_compare_4_20261216_200902.json` | 1027 | 2026-12-16 20:10:20 |
| `s5_f32round_guided_compare_5_20261216_201147.csv` | 78200 | 2026-12-16 20:13:05 |
| `s5_f32round_guided_compare_5_20261216_201147.json` | 1028 | 2026-12-16 20:13:06 |
| `s5_f32round_guided_compare_6_20261217_171742.csv` | 17117 | 2026-12-17 17:18:03 |
| `s5_f32round_guided_compare_6_20261217_171742.json` | 941 | 2026-12-17 17:18:04 |
| `s5_f32round_guided_compare_6_20261217_171818.csv` | 31055 | 2026-12-17 17:18:53 |
| `s5_f32round_guided_compare_6_20261217_171818.json` | 998 | 2026-12-17 17:18:56 |
| `s5_f32round_guided_compare_6_20261217_171934.csv` | 76638 | 2026-12-17 17:20:52 |
| `s5_f32round_guided_compare_6_20261217_171934.json` | 1028 | 2026-12-17 17:20:53 |
| `s5_f32round_guided_compare_7_20261217_172122.csv` | 76019 | 2026-12-17 17:22:40 |
| `s5_f32round_guided_compare_7_20261217_172122.json` | 1028 | 2026-12-17 17:22:41 |
| `s5_f32round_guided_compare_8_20261217_172254.csv` | 79244 | 2026-12-17 17:24:12 |
| `s5_f32round_guided_compare_8_20261217_172254.json` | 1021 | 2026-12-17 17:24:12 |
| `s5_f32round_guided_compare_9_20261217_172428.csv` | 54513 | 2026-12-17 17:25:27 |
| `s5_f32round_guided_compare_9_20261217_172428.json` | 1027 | 2026-12-17 17:25:28 |

---

## 15. Data flow and stage ownership (amendment 1)

| Stage | Lives in | Input | Output |
|---|---|---|---|
| DLL raw probabilities `p0..p6` | `hand_gesture_7class_c10.dll` (external SHA-pinned); loader `core_engine/include/hand7_dll_model.hpp` (`Hand7DllModel::classify`) | 24 float64 world-landmark features | 7 raw probabilities |
| **Hand7Policy** (threshold, debounce, optional stay threshold, state mapping) | **C++:** `core_engine/include/hand7_dll_model.hpp` (`Hand7Policy`) · **Python:** `ai_pipeline/hand_kinematics/hand7/hand7_mapping.py` (`classify`, `Debounce`) | `p0..p6` | `state` int + `confidence` (`max(p0..p6)`) + `raw_class` |
| `FramePayload` hand contract | `core_engine/include/os_bridge.hpp`, `core_engine/src/main.cpp` | `state` int + `confidence` | `FramePayload.hand.state`, `FramePayload.hand.tracking` — **contract unchanged** |
| os_integration interpreter | `core_engine/os_integration/include/os_integration/gesture_interpreter.hpp` + `src/gesture_interpreter.cpp` | `FramePayload.hand.state` int and `FramePayload.hand.point`, plus `hand.tracking`; **no probabilities** | state-based `ActionList` (`ButtonDown`, `ButtonUp`, `Pause`) |
| `CursorLock` / actions | `core_engine/os_integration/src/os_controller.cpp`, `cursor_stabilizer.cpp`, `win32_input.cpp` | `ActionList` + mapped point | mouse events or dry-run record |

**Exactly what `os_integration` receives:** `FramePayload.hand.state` (the debounced class int from `Hand7Policy`) and point/tracking; there is **no probability field** in `FramePayload`. Historically `Hand7Policy` maps only fist (2) to legacy state 2 and everything else to 0; `confidence` is `max(p0..p6)`.

**Choice (a) — implemented:** add an optional **stay threshold for the currently held class inside `Hand7Policy`** (C++ and Python identical, cross-language test, disabled by default so today's behaviour is unchanged when disabled). The OS interpreter remains state-based; `FramePayload` is untouched. This is feasible because `Hand7Policy::update` already sees all seven probabilities every frame.

- New optional config: `enter_threshold` (default 0.75 for C10 replay-derived, **single-user derived**), `stay_threshold` (default 0.55, **single-user derived**), `stay_enabled` (default `false` keeps today's 0.80 / N=5 behaviour). When `stay_enabled` and the currently stable recognized class is `c`, a frame whose `p_c >= stay_threshold` keeps `c` stable even if argmax changes; a frame with `p_c < stay_threshold` feeds the normal threshold/debounce path. `confidence` reported to the OS stage is `max(p0..p6)` (or `p_c` when holding with stay enabled — documented in tests).
- In `seven_class` mode `Hand7Policy` exposes the recognized class `0..6` (PR A needs `0`, `1=palm`, `2=fist`) in `FramePayload.hand.state`; in `three_class` mode it emits legacy `{0,2}` unchanged.
- **Core files (separate ownership — Engineer 1 for C++, Engineer 2 for Python):** `core_engine/include/hand7_dll_model.hpp`, `core_engine/src/main.cpp`, `ai_pipeline/hand_kinematics/hand7/hand7_mapping.py`, `core_engine/tests/unit/test_all.cpp`, `ai_pipeline/hand_kinematics/hand7/tests/test_hand7_policy_chain.py`.

---

## 16. Latency budget across layers (amendment 2)

All values configurable. Policy debounce N=5 frames; interpreter onset/release are **additional** time after the policy has confirmed a stable class, so the stack does not triple-count.

| Event | Policy debounce @10 / 20 / 30 FPS | Interpreter onset or release | Total @10 / 20 / 30 FPS (measured/replay-derived) |
|---|---|---|---|
| `fist` `ButtonDown` | 0.50 / 0.25 / 0.167 s (N=5) | `hand7_fist_onset_seconds = 0.10` (after policy confirmation + glitch filter) | **0.60 / 0.35 / 0.267 s** |
| `fist` `ButtonUp` | stay threshold 0.55 + N=5 debounce, then release debounce | `hand7_fist_release_seconds = 0.20` | **0.75 / 0.45 / 0.367 s** (0.55 stay + 0.20 release; replay measured 0 premature `ButtonUp` per 5 s hold in every setting) |
| `palm` `Pause` | 0.50 / 0.25 / 0.167 s (N=5) | `hand7_palm_onset_seconds = 0.55` | **1.05 / 0.80 / 0.717 s** |
| palm end (release of the pause) | `palm_release_seconds = 0.10` | pause is one-shot; palm ending is detected by glitch filter | `0.10` (pause is not resumed; no action to release) |

Justification from replay: the 7 C10 guided runs contain 589 detected fist frames with `p2` q10/q50/q90 = `0.963 / 0.989 / 0.990` at ~10–11 FPS, and true fist steps last ~4.5–5 s (~50 frames). A 0.60 s worst-case onset leaves ample hold time; the older triple-counted 0.30 s interpreter onset plus 0.30 s fist release plus policy N=5 would have added up to ~1.1 s at 10 FPS. Palm total target ~0.80 s at 20 FPS (amendment 8) is met by 0.25 s policy + 0.55 s interpreter. Post-hold `post_hold_seconds = 0.15` follows release. All defaults are **single-user derived** from the 2026-12-09..16 runs.

---

## 17. Full-chain replay and second-user protocol (amendment 3)

Replay runs the **full chain**: raw `p0..p6` + `timestamp_s` from each CSV → the **same `Hand7Policy` implementation** (threshold, debounce, optional stay threshold; C++ and Python cross-language parity test) → the new interpreter with real timestamps. No camera, no DLL execution, no mouse.

Per-run and total metrics:
- Fist premature `ButtonUp` count per 5 s hold **with and without** hysteresis.
- Fist recall and time to `ButtonDown` / `ButtonUp`.
- False `Pause` (palm) per minute during RELAXED and every foreign step, with exposure seconds.
- Sample sizes: **589 detected fist frames**, 7 C10 runs, **one user**, ~10–11 FPS; S5 compare runs as secondary evidence.
- Explicit statement: these data cannot prove rarer events (<1 per 1,000 h) or second-user pointing accuracy. Every replay-derived default is labelled **single-user derived**.

**One-page guided protocol for a second user (Haitham / Ahmed):**
1. Use the SHA-verified C10 DLL at `assets\hand7\hand_gesture_7class_c10.dll` (from `hand7-assets-v1`, SHA-256 `155FD14D…`) and `assets\hand7\model_c10.pkl`.
2. From the **isolated worktree** root, run:
   ```powershell
   cd "C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7"
   $env:PYTHONPATH = "C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7"
   "C:\Users\Doctor Laptop\Downloads\HandEye_ARVR_Tracker\.venv\Scripts\python.exe" ai_pipeline\hand_kinematics\hand7\live_test_hand7.py --model assets\hand7\model_c10.pkl --dll assets\hand7\hand_gesture_7class_c10.dll --compare --guided --rounds 2 --out <temp>\guided_<subject>_C10.csv
   ```
   (`--rounds 2` includes several fist holds; `--compare` logs DLL-vs-pickle parity; default `--camera 0`.)
3. Follow the spoken/on-screen `GUIDED_STEPS`: neutral/relaxed, fist, palm, dislike, like, peace, one, with clean releases between steps. Keep the whole hand visible, same lighting/distance as the first user, no other app using the webcam.
4. Send the resulting `.csv` + `.json` (no commit) for full-chain replay; report subject, lighting, camera, and any missed cues.

---

## 18. Settings rollback test and safe version-3 rule (amendment 4)

- **Test:** compile/run the **baseline** `settings.cpp` (from commit `d679dae`, i.e. v1.0.0 behaviour) against a temp `os_integration.ini` written with `settings_version = 3` plus new `hand_model=seven_class` keys; report whether it ignores unknown keys, resets to defaults, or refuses the file. (Executed in Build mode; result recorded in `verification.md`.)
- **Design adaptation:** write `settings_version = 3` **only when `hand_model = seven_class` is selected**; otherwise keep `settings_version = 2` and omit version-3-only keys. The v2 loader then never sees a v3 file in the shipped 3-class profile; v3 files are confined to the opt-in seven_class package/profile.
- **Rollback procedure:** switch `hand_model = three_class` (or use the v1.0.0 profile/ini); if an older loader encounters a v3 file, document its tested behaviour and restore a v2 file from `<path>.bak`. v1.0.0 installer untouched.

---

## 19. C API compatibility (amendment 5)

- `osi_report` and new structs get new fields **only at the END**, with explicit size/version checks (`sizeof(osi_report)` and `OSI_CAPI_VERSION`). No existing field order or meaning changes.
- `OSI_CAPI_VERSION` bumped to 5 for PR A (append-only `hand_model`, `confirmed_hand7`, `hand7_confidence`, `hand7_max_hold_active`).
- `tester/osi_capi.py` `EXPECTED_VERSION = 5` with a clear error on mismatch: `"os_integration_capi.dll version X, tester expects 5: rebuild it"`; existing `test_library_refuses_a_dll_of_another_version` continues to pass.

---

## 20. Held-button ledger v2 (amendment 6)

- Ledger file in the per-user temp folder stores `pid`, `boot_time_or_uptime_ms`, `timestamp`, and `held_buttons` (only buttons this app pressed).
- Ignore a ledger whose PID is dead and older than the current boot unless the button is really down (`GetAsyncKeyState` down AND ledger says held).
- Launcher injects `UP` **only when ledger says held AND `GetAsyncKeyState` says down**; otherwise no injection, so a physical press by the user is not disturbed.
- Unit tests with a fake clock/sink cover: PID alive vs dead, stale boot, real button down vs up, clear-on-release.
- Manual procedure in `verification.md`: hold a physical mouse button, kill `core_engine.exe` mid-drag, confirm physical button is not falsely released; then repeat with a virtual fist drag and confirm release.

---

## 21. HandEyeTester dry-run and exact command (amendment 7)

Verified in `tester_app.py` / `tester_engine.py` / `osi_capi.py`: **Simulation** (default, `real_mouse=False`, `OSI_OUTPUT_RECORD`) drives `OsController` and never calls `SendInput`. Real mouse is off unless the user explicitly selects it and presses Activate.

Exact command for the user (NOT run by Engineer 2), from the isolated worktree with the freshly built `os_integration_capi.dll` from the build folder:
```powershell
cd "C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7"
$env:PYTHONPATH = "C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7"
"C:\Users\Doctor Laptop\Downloads\HandEye_ARVR_Tracker\.venv\Scripts\python.exe" core_engine\os_integration\tester\handeye_tester.py --capi "out\build\os7_pra\os_integration_capi.dll"
```
Then keep **Output = Simulation** (default), select **Hand + gestures** (or Full system), and press Start. In seven_class mode the tester passes `use_hand7=True` and `--hand7 --hand7-dll <sha-verified C10 DLL path>` to the engine; in three_class mode it is unchanged. (Verify the command works with `--help` or an import check before running; do not start the camera.)

---

## 22. PR A scope and preserved PR B design (amendment 8)

**PR A ONLY:**
- `hand_model` setting (code default `three_class`, version-2/3 migration) and `Hand7Gesture` enum (0..6).
- `fist` hold-to-drag with hysteresis, release debounce, 30 s max-hold watchdog.
- `palm` pause-only with 0.8 s total target onset, visible notification/log.
- Cursor freeze/look-back for `fist` and `palm`; existing 3-class cursor path unchanged.
- All release-on-X safety: hand lost, pause, inhibit, stale input, settings/geometry change, destructor, launcher ledger.
- Fail-closed missing/invalid DLL (verify `main.cpp` / `hand7_dll_model.hpp`).
- C10 packaging with `-Hand7Dll` and SHA-256 enforcement; tester flags; new tests.
- **Interpreter is table-driven** so PR B can add classes additively without changing the PR A architecture.

**NOT in PR A (PR B design retained here):**
- `peace` right-click (onset > fist, refractory ≥ 1.0 s, leakage risk ~40% from `two_up`, 278 `no_gesture→peace` frames in offline C10 matrix).
- `like`/`dislike` scroll (`ActionType::ScrollUp/ScrollDown`, `MOUSEEVENTF_WHEEL`, WHEEL_DELTA 120 per 0.25 s).
- Their UI rows and C API scroll events.

---

## 23. Build, verification, outputs and decisions (amendment 9)

In the isolated worktree after PR A implementation:
- CMake build + `ctest` (all existing tests unchanged and passing); `check_installer.ps1`; `build_package.ps1 -SkipInstaller` as far as the toolchain allows; staged package loads C10 DLL with no camera/mouse; compressed and uncompressed package size delta.
- Full-chain replay → `hand7/OS7/replay_report.md`; build/package/rollback/trial-merge → `hand7/OS7/verification.md`.
- Record SHA-256 of the C10 DLL used and of every new binary.
- Trial-merge against `origin/engineer5/joint-gaze-calibration` (`4e8bed5`) and `origin/engineer5/tester-input-validation` (`b75e8aa`), report conflicts.
- Final output: rev 2 changelog (above), replay summary, exact file list with line counts, test/build/package results, what could not be verified, decisions needed from Haitham and Ahmed, and a ready-to-send message. **No push, no PR.**

---

## 24. Inventory of the 3-class references (blocker: owner sign-off required)

Every file and test/CI step that references the 3-class hand path is listed here. **No deletion is done from this branch until Haitham (os_integration owner) and Ahmed (owner) explicitly approve.** Files that are also used by gaze/blink/DSP code must not be deleted.

**Core / engine (Engineer 1's files):**
- `core_engine/src/main.cpp` — legacy `--hand-forest`, `--hand-model`, `assets/hand_gesture_rf.pkl`, `TreeliteHandModel`, `GeometricHandModel`, `--selftest-hand-forest`, pinch/fist UI state, plus all PR A `--hand7*` flags.
- `core_engine/include/hand_math.hpp` (lines ~141-166), `core_engine/include/py_bridge.hpp` (hand model section), `core_engine/src/forest_shim.c`, `core_engine/tools/export_forests.py`, `core_engine/generated/hand_forest/*`, `assets/hand_gesture_rf.pkl`.
- `core_engine/tests/unit/test_all.cpp`, `core_engine/tests/parity/*` (hand parity vs pkl), `core_engine/tests/e2e/*`, `core_engine/tests/CMakeLists.txt`.

**os_integration (Engineer 5's own layer) — to be removed only after sign-off:**
- `core_engine/os_integration/include/os_integration/types.hpp` (`HandGesture {Neutral, Pinch, Fist}` + `hand_gesture_from_int`), `gesture_interpreter.hpp` (`GestureSettings` pinch fields, `FistAction`, `kMaxStates = 4`), `src/gesture_interpreter.cpp`, `src/os_controller.cpp` pinch path, `src/settings.cpp` (pinch fields/fist_action), `app/settings_model.cpp` (pinch/fist UI rows), `app/main_window.cpp` (Pinch label), `tester/tester_app.py`, `tester/tester_engine.py`, `tests/test_os_integration.cpp`, `tests/test_tray_app.cpp`, `tests/test_capi.cpp` (pinch/fist_action cases).
- Also: `.gitignore` (`!core_engine/generated/hand_forest/parity_cases.csv`), `SETUP_AND_RUN_GUIDE.md`, `HAND7_INTEGRATION.md`, `docs/internal/E2_*.md`.

**Shared / CI / docs:**
- `.github/workflows/ci.yml` (asset list lines ~86-94, `--selftest-hand-forest` step ~355).
- `CMakeLists.txt` (root, ~91-118 forest link, ~146 hand_gesture_rf.pkl warning).

**ai_pipeline (Engineer 2's files):**
- `ai_pipeline/hand_kinematics/hand_tracker.py`, `ai_pipeline/hand_kinematics/hand_kinematics/hand_features.py` (3-class features/majority vote), `ai_pipeline/hand_kinematics/parity/*`, `core_engine/tests/parity/run_parity.py`.

**Tests that specifically assert the 3-class behaviour and must be reported/updated/deleted:** `test_os_integration.cpp` (pinch press/drag, fist_action configurable, pinch/fist settings), `test_tray_app.cpp` (`how_to_use` rows, pinch preview), `tester/tests/test_tester.py`, `core_engine/tests/unit/test_all.cpp` (hand forest parity cases), CI steps.

---

## 25. Governance (breaking change; requires explicit approval)

This scope is breaking. It requires **explicit approval** from:
- **Haitham** (owner of `os_integration`), and
- **Ahmed** (owner).
It must **not** be merged into `first-full-working-demo` before the defense without their explicit approval.

Report/deck statements that become false if this is merged (exact places, not edited from this branch):
- “3-class path keeps Pinch” / 3-class as production path (rev 2 §22, design changelog rev 3).
- “91.0% 3-class CV as the shipped model” (report/deck).
- “Default 3-class path keeps Pinch” (design §22).
- Table 4.2-1 / slide texts about the 3-class hand model (report/deck, not in this repo).

---

## 26. Wire state encoding (fail-closed core/OS handshake)

`FramePayload.hand.state` keeps its struct unchanged. Seven-class states use a distinct range defined in `core_engine/include/hand7_state_encoding.hpp`:
- `0` = no gesture; `100 + class` (100..106) = recognized 7-class id 1..6.
- Legacy 3-class ids `0..2` and raw ids `1..6` are invalid on this wire.
- `hand7_gesture_from_int` accepts only `0` and `100..106`; legacy/raw ids are rejected as `unknown_states`.
- `Hand7Policy::update_seven` writes the encoded state (`lastStableClass()` returns the encoded value).
- `OsController` fail-closes: a mismatch (core seven + OS three, core three + OS seven, raw ids in seven mode) counts the frame in `unknown_states`, disables all gesture actions (only `ButtonUp` safety releases remain), and the tray app logs/notifies once (`Hand7StateMismatch`). Mismatch-matrix tests prove no combination produces `ButtonDown`, `Click` or `Pause` from palm or fist.
