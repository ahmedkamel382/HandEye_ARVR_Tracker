# E2 -> Haitham (OS) Handoff: Hand7 7-Class C10 Model (Python + Spec)

**Owner of this handoff:** Engineer 2 (Python / hand_kinematics / assets)  
**Implementation owner (C++/UI/Tester/Packaging/CI):** Haitham (Engineer 5), with Karim for the small `core_engine` hook  
**Base:** `origin/first-full-working-demo` (this document is intended for that branch)  
**Status:** Python reference + assets + spec ready for Haitham; C++/OS integration NOT implemented in this branch.

This is a single, clean, contradiction-free implementation guide. It contains only facts verified in this repo/recorded evidence, plus clearly labeled decisions for Haitham/Ahmed.

## 0. Scope and guardrails (this branch)

- Changed/added only:
  - `ai_pipeline/hand_kinematics/**` (Python hand tracker/mapping reference + tests)
  - `assets/hand7/**` (already present model artifacts/checksums/reports; no C10 DLL committed)
  - `docs/internal/E2_HAND7_OS_HANDOFF_FOR_HAITHAM.md` (this file)
- **No C/C++/packaging/CI edits** in this branch.
- Existing Python/hand tests kept passing (see Verification section).

## 1. Goal: what to remove / retire and what replaces it

### What to retire from default product behavior
- Retire the legacy 3-class hand model as the **default**: `Neutral / Pinch / Fist` (`assets/hand_gesture_rf.pkl`, static `hand_forest` path in C++).
- Retire old 3-class default gesture/UI controls from the **active Hand settings UI** so the fixed `940x600` Hand page does not overflow or show confusing dormant sliders:
  - Pinch click/drag controls (`pinch_onset_seconds`, `pinch_release_seconds`)
  - legacy `fist_action` (right-click/middle-click/pause) as the 7-class default UI
- Reason to state (documented): HaGRID has no `pinch` class, so the 7-class HaGRID model cannot emit Pinch. Removing pinch click/drag from the default product is a **product decision for Haitham and Ahmed** (Haitham chose the 3-class model for the demo precisely because of pinch drag). Fist hold-to-drag is the proposed replacement.

### What replaces it (default proposal for Haitham)
- 7-class HaGRID C10 model (`hand_gesture_7class_c10.dll`) as the default hand model.
- 7-class policy + fail-closed wire contract (Section 4).
- 7-class gesture semantics (Section 2).

### Deletion vs dormant 3-class code (decision for Haitham & Ahmed)
- Option A: keep 3-class code dormant behind an explicit CLI/debug flag only (not a broken GUI toggle).
- Option B: delete 3-class C++ code completely.
- This handoff does **not** make that decision.

## 2. Proposed 7-class gesture plan (PC actions)

### 2.1 Master table (all 7 classes)

| Class | Name | PC action (proposed) | Cursor behavior | Timing/safety defaults (proposed) | Notes |
|---:|---|---|---|---|---|
| 0 | `no_gesture` | No action | Normal cursor movement (index fingertip landmark 8) | N/A | Safe default |
| 6 | `one` | No action (recognized only) | Normal cursor movement (index fingertip landmark 8) | N/A | Reserved/no-op |
| 2 | `fist` | **Hold-to-drag** (left mouse hold) | Cursor frozen for drag stability with look-back anchor + post-hold | Onset `0.10s` after N=5 policy confirmation; release `0.20s` after fist ends; max-hold watchdog `30.0s`; look-back `0.25s` (first fist-candidate frame; >= 5-frame wait at 20 FPS); post-hold `0.15s` | `ButtonDown` on onset, `ButtonUp` on release/watchdog/safety. Immediately release on hand loss, pause, inhibit, or shutdown. |
| 1 | `palm` | **One-shot Left Click** (see 2.2) | Cursor frozen at look-back anchor (`0.35-0.40s` proposed, >= onset; anchor recorded from the **first palm frame/candidate**, not from click fire time); resume after short post-click hold | Onset `0.30s` after N=5 policy confirmation; refractory `>= 1.0s`; post-click hold `0.15s` (proposed) | One-shot only; never repeats while palm held; must leave palm class before refire; after hand loss/gap reset do not click again until a non-palm class is seen. |
| 5 | `peace` | One-shot Right Click (PR B candidate) | Cursor frozen (no 30 px escape unfreeze) | Onset `0.45s`, release `0.10s`, refractory `1.2s`, must release before re-firing | **Honest risk flag:** offline HaGRID C10 test matrix showed ~40% `two_up -> peace` leakage and 278 `no_gesture -> peace` frames. Haitham decides ON by default or behind toggle after live desktop testing. |
| 4 | `like` | Vertical scroll up (PR B candidate) | Cursor frozen while active (no 30 px escape unfreeze) | Onset `0.20s`, release `0.10s`, 1 notch per `0.25s`, delta `+120` (`WHEEL_DELTA`, `MOUSEEVENTF_WHEEL`) | Stops immediately on release, hand loss, or pause. |
| 3 | `dislike` | Vertical scroll down (PR B candidate) | Cursor frozen while active (no 30 px escape unfreeze) | Onset `0.20s`, release `0.10s`, 1 notch per `0.25s`, delta `-120` (`MOUSEEVENTF_WHEEL`) | Stops immediately on release, hand loss, or pause. |

### 2.2 Palm (class 1) = LEFT CLICK (C' spec; replaces earlier freeze/pause ideas)

**Requested/selected behavior:** Palm is a one-shot **Left Click**. No 3-second freeze. No palm pause/freeze behavior.

Specification for Haitham:
1. **Action:** one-shot Left Click (`ButtonDown` + `ButtonUp`, no hold).
2. **Onset:** `0.30 s` after the N=5 policy confirmation (longer than fist onset).
3. **Refractory:** `>= 1.0 s`.
4. **Episode rule:** must leave the palm class (`state != palm`) before it can fire again; never repeats while the open hand is held. After hand loss or frame-gap reset, palm must not click again until a non-palm class has been observed (an open palm surviving a short dropout must not auto-click).
5. **Cursor stabilization:** cursor frozen with a look-back anchor longer than the onset (record cursor position when palm candidate first appears and use it, not the finger position at fire time). Concrete palm look-back anchor duration: `0.35-0.40 s` (proposed; must be >= palm onset). Note: N=5 debounce adds ~`0.17-0.50 s` on top depending on FPS; total is still inside `PositionHistory`'s 64-entry buffer at 30 FPS. Resume after a short post-click hold (`0.15 s` proposed).
6. **Mandatory interaction rules:**
   - (a) No palm click while fist is held or for a configurable lockout after every fist release (default `1.0 s`), because opening the fist after a drag shows an open palm.
   - (b) No palm click while paused, inhibited, hand lost, or when the hand was just (re)acquired (min `0.3 s` after Detected). After hand loss/gap reset, require a non-palm class before allowing palm click again.
   - (c) A palm click must not start a drag.
   - (d) Physical-mouse and refused-move guards apply as for other actions.
   - (e) Add a settings toggle for palm click (default ON in Finger-only mode; in Finger-and-eyes mode left wink already clicks, so Haitham decides the default) so users who rest an open hand can disable it. (The Python reference `Config.palm_click_enabled` default is `True` for convenience; real mode-specific default must follow this product decision.)

**Evidence to cite (single-user, label it):** replay data (single user, one camera, 7 runs, 218.1 s RELAXED+foreign exposure) should be re-run from the recorded CSVs by the evidence owner if CSVs are available: report false palm triggers/min at the chosen thresholds (expected from prior replay summary: 0 at enter >= 0.70 and 1 event / 0.275/min at <= 0.65, **only if re-confirmed**). Palm recall in replay: 599 palm frames (single-user). Offline HaGRID C10 reference (quantitative): palm recall 0.9114 on the test split at threshold 0.75; 12 of 14,681 `no_gesture` frames predicted palm (from existing hand7 evaluation artifacts). 

**Limits (must be stated):** one user, one camera, 218 s, no live click-accuracy or rest-hand data, and the post-fist-release case was NOT measured live.

### 2.3 Explicit UX question for Haitham - Left-click without Pinch

- In multimodal mode (*Finger and eyes*), **Left Wink** handles effortless left-clicks while `fist` handles drag.
- In **Finger only** mode (or when wink-clicks are off), a brief `fist` (`ButtonDown` + `ButtonUp` without moving `> 30 px`) acts as a slow left-click. **Estimate (computed from timing parameters, not measured):** ~`0.63 s` at 30 FPS / ~`0.80 s` at 20 FPS (`N=5` debounce + `0.10 s` onset + `0.20 s` release; actual latency depends on frame rate and model confidence).
- C' adds **Palm = left click** as another hand left-click option; Haitham must decide defaults/mode interaction so users are not surprised (see Open Decisions).
- Haitham should document/tune this clearly in UI.

### 2.4 Eye gestures unchanged
- **Left Wink, Right Wink, 1.0 s Eyes-Closed Pause** remain unchanged.

## 3. Exact model artifacts, paths, checksums & runtime dependencies

### 3.1 Primary model (C10 high-accuracy) - release asset, NOT in git
- GitHub Release: `hand7-assets-v1` -> `hand_gesture_7class_c10.dll`
- Size: `68,670,976` bytes (`65.49 MiB`) (release asset fact provided; verify by hash after download)
- Direct download URL: `https://github.com/ahmedkamel382/HandEye_ARVR_Tracker/releases/download/hand7-assets-v1/hand_gesture_7class_c10.dll`
- Expected SHA-256: `155FD14D81AB2D539F08E021B0F0744228350ACD4F24EC3E6BF08D9BF9C833D9` (also recorded in `assets/hand7/SHA256SUMS.txt` as release-only)
- Expected repo/staged relative path: `assets/hand7/hand_gesture_7class_c10.dll`

**Behavior change (verified in clean-room):** HandTracker(use_hand7=True) now defaults to hand_gesture_7class_c10.dll. If C10 is absent, constructor raises FileNotFoundError with a clear message (fail-closed, no fallback to S5). HandTracker(use_hand7=False) is unaffected. The committed S5 still works when passed explicitly: HandTracker(use_hand7=True, hand7_dll='assets/hand7/hand_gesture_7class_s5.dll').
Compared with origin/first-full-working-demo, a caller that passed use_hand7=True with no hand7_dll previously loaded the committed S5 by default; after this change that same call requires C10 to be present (or an explicit hand7_dll).
*Proposed alternative (not applied):* default to C10 if present, otherwise raise an explicit error that also mentions the S5 explicit path (or optionally accept an explicit fallback policy) - Haitham/product decides.

### 3.2 Committed compact fallback (S5) - in repo
- Path: `assets/hand7/hand_gesture_7class_s5.dll`
- Size: `34,679,808` bytes (`33.07 MiB`)
- SHA-256: `F7509E56E482C30F390A02AEA513E32F812F50AAA8B0C8FF0344AF4373FBDEE2` (matches `assets/hand7/SHA256SUMS.txt`)

### 3.3 Other committed hand7 assets (verified present)
- `assets/hand7/model_c10.pkl` (SHA-256 in `assets/hand7/SHA256SUMS.txt`: `af63d1966e10ed25f36803f11137782cdb1d6e7f887b7333afc069c96115c1ef`)
- `assets/hand7/model_s5.pkl` (SHA-256 in `assets/hand7/SHA256SUMS.txt`: `6ffb62e02a255465391735fcf9d7f875e661be6834cb9410d6b12a51e3f2ee74`)
- Reports: `assets/hand7/c10_parity_report.json`, `assets/hand7/parity_report.json`, `assets/hand7/threshold_summary.json`, `assets/hand7/threshold_table.md`, `assets/hand7/val_test_metrics.json`, `assets/hand7/README.md`

### 3.4 TL2cgen DLL C ABI (verified by existing assets/reports)
- Exports: `predict`, `get_num_feature` (`24`), `get_num_target` (`1`), `get_num_class` (`7`), `get_threshold_type` (`"float64"`), `get_leaf_output_type` (`"float64"`).
- Dependency: `KERNEL32.dll` only (per asset record).
- Input: `double[24]` (same 24 kinematic 3D world-landmark features from `ai_pipeline/hand_kinematics/hand_features.py` / `core_engine/include/hand_math.hpp`).
- C10 DLL already rounds features to `float32` internally - verified `4,300/4,300` parity, max abs err `4.44e-16` in `assets/hand7/c10_parity_report.json`.

### 3.5 Required Python runtime files for packaging & HandEye Tester (DO NOT MISS)
Haitham must include these when `use_hand7=True` is enabled:
- `ai_pipeline/hand_kinematics/hand_tracker.py`
- `ai_pipeline/hand_kinematics/hand_features.py`
- `ai_pipeline/hand_kinematics/hand_preprocess.py` (verified present)
- `ai_pipeline/hand_kinematics/index_tracker.py` (verified present)
- **`ai_pipeline/hand_kinematics/hand7/hand7_mapping.py`** (required by `hand_tracker.py` when `use_hand7=True`; must be staged by `build_package.ps1`)
- `ai_pipeline/hand_kinematics/hand7/__init__.py` does **not** exist in this branch (optional; only add if package layout/import style needs it)

`ai_pipeline/hand_kinematics/hand7/gesture_actions_reference.py` is a **reference spec only** (for porting semantics to C++); it is **not required at runtime** in `build_package.ps1` and is not wired into the C++ path.

Also stage the model DLL under `assets/hand7/` (C10 primary). Note: `hand_tracker.py` fails closed with `FileNotFoundError` when the default C10 DLL is absent (no S5 fallback); SHA-256 is enforced by launcher/packaging policy (Haitham-owned).

## 4. Exact host policy math & proposed core <-> OS wire contract

### 4.1 Host policy (reference: `ai_pipeline/hand_kinematics/hand7/hand7_mapping.py`)

```text
classes: 0=no_gesture, 1=palm, 2=fist, 3=dislike, 4=like, 5=peace, 6=one

inputs: probabilities[7] (finite), optional debounce state
constants:
  DEFAULT_THRESHOLD = 0.80        (legacy-compatible)
  DEFAULT_ENTER_THRESHOLD = 0.85  (single-user derived, C10 guided replay)
  DEFAULT_STAY_THRESHOLD = 0.55   (single-user derived, C10 guided replay)
  DEFAULT_DEBOUNCE = 5

best = argmax(probabilities)  # first maximum
confidence = probabilities[best]

if stay_enabled and stable_raw_class > 0 and probabilities[stable_raw_class] >= stay_threshold:
    raw = stable_raw_class      # hysteresis hold
else:
    raw = best if confidence >= enter_threshold else 0

mapped_legacy = 2 if raw == 2 else 0           # legacy mode (default)
mapped_wire   = 0 if raw == 0 else 100 + raw   # encoded mode (additive opt-in)

state = debounce.update(mapped_legacy or mapped_wire)
reset debounce on hand loss or non-finite features/probabilities
```

Compatibility note (Addition A): `HandTracker(use_hand7=True)` default output remains **legacy `{0,2}`** (`hand7_wire="legacy"`) until Haitham explicitly switches to encoded wire mode (`hand7_wire="encoded"`).

### 4.2 Proposed fail-closed wire encoding for `FramePayload.hand.state`
- `0` = no gesture
- `100 + class` = `101..106` for classes 1..6
- Reject raw/legacy `1..6` as invalid on the wire (`decode_state` returns `-1`) so legacy 3-class IDs can never be misread as palm/fist.
- Proposed helper names (Python reference): `encode_state()` / `decode_state()` in `ai_pipeline/hand_kinematics/hand7/hand7_mapping.py`.

### 4.3 Fail-closed startup / runtime behavior
- If C10 DLL is missing or fails SHA-256/ABI verification: visible error, **gestures disabled**, **cursor movement continues**.
- On wire mismatch (legacy/raw 1..6 or unknown encoded value): no new gesture action; only safe release behavior where needed.
- On hand loss / non-finite features: reset debounce and emit no gesture action.

### 4.4 Cursor-lock & safety invariants (must follow; avoids PR #32 bugs)

- **Palm look-back anchor duration (concrete):** `0.35-0.40 s` (proposed), and must be >= palm onset. Record cursor position when the palm candidate first appears; fire click at that anchor (not at fire-time fingertip position). N=5 debounce adds ~`0.17-0.50 s` depending on FPS; total remains inside `PositionHistory`'s 64-entry buffer at 30 FPS.
- **Non-drag gestures must not be unfrozen by `CursorLock` 30 px escape:** `Palm`, `Peace`, `Like`, `Dislike` gesture-lock states must NOT be released by the existing 30 px escape check used for drag stabilization. Only explicit gesture release / safety release may unlock them.
- **Any separate gesture lock (e.g. Palm lock) must be updated every tracked frame and reset on `apply_settings()` / `reset_tracking_state()`.**
- **Safety rules (explicit):**
  - `TrackerState::Held` frames may only keep an already-held `Fist` drag alive - never advance onset timers or trigger new clicks/scrolls.
  - `hand7_state_mismatch` must call `release_all_buttons()` alongside `force_release()` so `VK_LBUTTON` can never stay stuck down.
  - `max_gap_seconds` must reset all onset timers (`fist_since_`, `palm_since_`, `peace_since_`, `scroll_since_`).
  - `set_clicks_enabled(false)`, `refused_target_`, `Yielding`, and `apply_settings()` must be respected across all 7-class actions.
  - Hand7 crash-recovery ledger writes should be atomic (`.tmp` + rename) and must avoid using raw `GetTickCount64()` uptime as a boot ID.

### 4.5 C-API (`osi_capi.h`) & wire contract additions (append-only v5)

**`osi_report` v5 append-only fields (proposed names/types):**

| Field | Type | Meaning |
|---|---|---|
| `hand_model` | `int32`/enum (ABI-stable) | active hand model (`legacy_3class` / `hand7`) |
| `confirmed_hand7` | `int32` | confirmed decoded hand7 class/state (fail-closed; 0/1..6 or encoded as decided, but must be unambiguous) |
| `palm_clicked` | `bool`/`uint8` | one-shot palm click fired this report/tick |
| `hand7_max_hold_fired` | `bool`/`uint8` | fist max-hold watchdog fired |
| `hand7_state_mismatch` | `bool`/`uint8` | invalid/unexpected hand7 wire/state observed (fail-closed path taken) |

Add matching Python ctypes bindings and tester display fields. Keep append-only ABI discipline.

**Action constants (must match actual `osi_capi.h` / `ActionType` / Python bindings):**
- `OSI_ACTION_BUTTON_DOWN = 0` (existing)
- `OSI_ACTION_BUTTON_UP = 1` (existing)
- `OSI_ACTION_CLICK = 2` (existing)
- `OSI_ACTION_TOGGLE_PAUSE = 3` (existing)
- `OSI_ACTION_SCROLL_UP = 4` (add, proposed; append-only after existing 0-3)
- `OSI_ACTION_SCROLL_DOWN = 5` (add, proposed; append-only after existing 0-3)

> Verified against `core_engine/os_integration/capi/osi_capi.h` (existing 0-3) and `core_engine/os_integration/include/os_integration/types.hpp` (`ActionType {ButtonDown, ButtonUp, Click, TogglePause}`). If a reserved pause/action id is added later, keep scroll ids append-only and update Python bindings/tester together.

### 4.6 Exact INI schema & migration rules (proposed, grouped by section)

**Migration / versioning:**
- **Keep `settings_version` at 2.** v1.0.0 treats version 3 as an error and will not save settings. New keys do not require a version bump.
- Keep old keys intact (do not delete unknown/legacy keys).
- Never rewrite calibrated `gaze_region`.
- `parse_settings()` must validate cross-field rules on load; invalid values fall back to safe defaults (clean startup, no throw/crash).

**Proposed keys/defaults/ranges (grouped):**

| Section | Key | Type | Default | Valid range / rule |
|---|---|---|---:|---|
| `[app]` | `settings_version` | int | `2` (keep) | do not bump to 3; v1.0.0 rejects 3 |
| `[hand7]` | `hand_model` | enum/string | `hand7` (proposed) | `legacy_3class` or `hand7`; invalid -> safe default |
| `[hand7]` | `dll_path` | string | empty / default C10 path | optional override; empty = default C10; missing/invalid DLL => fail closed (no gestures) |
| `[hand7]` | `palm_click_enabled` | bool | mode-dependent (see Open Decisions) | hand7 only; Haitham pick: ON in Finger only, OFF in Finger and eyes |
| `[hand7]` | `palm_onset_seconds` | float | `0.30` | `> 0`; recommend `>= 0.20` |
| `[hand7]` | `palm_refractory_seconds` | float | `1.0` | `>= 0` (recommend `>= 1.0`) |
| `[hand7]` | `palm_post_fist_lockout_seconds` | float | `1.0` | `>= 0` |
| `[hand7]` | `palm_reacquire_guard_seconds` | float | `0.30` | `>= 0` |
| `[hand7]` | `palm_post_click_hold_seconds` | float | `0.15` | `>= 0` |
| `[hand7]` | `palm_lookback_seconds` | float | `0.35` (or `0.40`) | must be `>= palm_onset_seconds`; anchor counted from **first palm frame/candidate**, not click time |
| `[hand7]` | `fist_onset_seconds` | float | `0.10` | `> 0` (hand7-specific; do NOT reuse `[gestures].fist_onset_seconds`) |
| `[hand7]` | `fist_release_seconds` | float | `0.20` | must satisfy `fist_release_seconds > fist_onset_seconds` |
| `[hand7]` | `fist_lookback_seconds` | float | `0.25` | `>= 0`; must cover 5-frame debounce wait at 20 FPS (0.10s is too short) |
| `[hand7]` | `max_hold_seconds` | float | `30.0` | `>= 1.0` |
| `[hand7]` | `peace_right_click` | bool | `false` (Haitham pick) | hand7 only; off by default with switch until live-tested |
| `[hand7]` | `peace_onset_seconds` | float | `0.45` | `> 0` |
| `[hand7]` | `peace_release_seconds` | float | `0.10` | `>= 0` |
| `[hand7]` | `peace_refractory_seconds` | float | `1.2` | `>= 0` |
| `[hand7]` | `like_dislike_scroll` | bool | `false` (Haitham pick) | hand7 only; off by default with switch until live-tested |
| `[hand7]` | `scroll_onset_seconds` | float | `0.20` | `> 0` |
| `[hand7]` | `scroll_release_seconds` | float | `0.10` | `>= 0` |
| `[hand7]` | `scroll_period_seconds` | float | `0.25` | `> 0` |
| `[hand7]` | `scroll_wheel_delta` | int | `120` | `1..10000` (Windows `WHEEL_DELTA` units per notch; default 120) |
| `[gestures]` | `max_gap_seconds` | float | `0.25` (already exists in `settings.cpp`) | `> 0`; keep existing key/location; on gap reset all onset timers/state (fail closed) |

**Cross-field / load validation rules (must enforce on load):**
- `fist_release_seconds > fist_onset_seconds` (for hand7 keys)
- `max_hold_seconds >= 1.0`
- `scroll_period_seconds > 0`
- `scroll_wheel_delta` in `1..10000`
- `palm_lookback_seconds >= palm_onset_seconds` (and non-negative)
- no negative durations; bad INI values => fallback to defaults + visible warning/log (no throw)

> Notes:
> - Do **not** place new hand7 gesture keys in `[gestures]`. `[gestures].fist_onset_seconds` already exists for the 3-class model and may be saved as `0.30` in user files; reusing it would break hand7 validation (`release 0.20 > onset`).
> - Keep `[gestures].max_gap_seconds` at its existing location/default (`0.25`).

## 5. Haitham's C++ / UI / Tester / Packaging implementation checklist

> Names/paths below are verified against `first-full-working-demo` base where noted; items marked NOT FOUND are proposed additions.

1. **`core_engine`**
   - `core_engine/include/hand7_dll_model.hpp` (FOUND): add wire encoding/hysteresis policy support and fail-closed loading path.
   - `core_engine/include/hand7_state_encoding.hpp` (NOT FOUND in base): add shared wire encode/decode helpers/constants (proposed).
   - `core_engine/src/main.cpp` (FOUND): wire 7-class default selection, DLL SHA/path checks, `DisabledHandModel`-style fallback (name NOT FOUND in base; implement fail-closed equivalent), and encoded wire state emission.
   - Policy: `enter=0.85`, `stay=0.55`, `N=5`, stay enabled for 7-class mode.

2. **`os_integration`**
   - `core_engine/os_integration/src/gesture_interpreter.cpp` (FOUND): 7-class interpreter (fist hold-to-drag, palm left click per C', peace/like/dislike as decided).
   - `core_engine/os_integration/src/os_controller.cpp` (FOUND): wire decode/fail-closed mismatch handling, cursor-lock rules for non-drag gestures, safety releases on mismatch/loss/pause/inhibit/exit.
   - `core_engine/os_integration/src/win32_input.cpp` (FOUND): `MOUSEEVENTF_WHEEL` scroll support.
   - `core_engine/os_integration/src/settings.cpp` (FOUND): `settings_version` migration to v3 (preserve calibrated `gaze_region`), new hand7 settings.
   - Freshness rule: `Held` frames must never start/confirm new actions or scroll (verify exact naming in code before implementation).

3. **`app/` UI**
   - `core_engine/os_integration/app/settings_model.cpp` (FOUND), `main_window.cpp` (FOUND), `tray_app.cpp` (FOUND): replace retired 3-class controls on Hand page so everything fits inside fixed `940x600`; expose palm/peace/scroll toggles as decided; update `how_to_use` and live preview labels.
   - `MainWindow` is fixed/non-scrollable `940x600` (fits ~8 rows above footer): hide dormant 3-class controls when `SevenClass` is active (or add scrolling) and expose PR B / Palm toggles cleanly.
   - Do not leave broken dormant GUI toggle for 3-class if 3-class is dormant.

4. **`capi/` & `tester/`**
   - `core_engine/os_integration/capi/osi_capi.h` / `.cpp` (FOUND): add scroll action constants/events as needed (NOT FOUND in base: `OSI_ACTION_SCROLL_UP/DOWN`), implement `TeeSink::scroll()` (NOT FOUND in base).
   - `core_engine/os_integration/tester/tester_engine.py` (FOUND): add `use_hand7` / `hand7_wire` selection and scroll counters/logging (NOT FOUND in base).

5. **`packaging/` & `.github/workflows/`** (Haitham-owned; no edits in this branch)
   - Download & SHA-verify C10 via `Invoke-WebRequest` (matching `ci.yml`; no `gh` CLI dependency in installer build step where appropriate).
   - Stage `assets/hand7/hand_gesture_7class_c10.dll` AND `ai_pipeline/hand_kinematics/hand7/hand7_mapping.py` in `build_package.ps1` stage list. `gesture_actions_reference.py` is reference-only and NOT needed at runtime.
   - Add/extend `build_package.ps1` Verify probe to check `HandTracker(use_hand7=True)` can load/validate the packaged DLL (or fail with clear error).

## 6. Honest evidence summary & reproduction commands

### 6.1 Evidence (labeled)
- **Offline HaGRID (quantitative reference):** 23,807 unseen subjects, 29,109 test frames, C10 macro-F1 `0.8683` @ threshold `0.75`, `93.5%` of missed targets fail safely to `no_gesture`, `13.7 us` median latency (from recorded hand7 evaluation artifacts).
- **Single-user live replay (single-user derived, not general proof):** 7 C10 guided runs, 7,499 frames, 589 fist / 599 palm frames; confidence plateau `0.70-0.94` -> chosen `enter = 0.85`, `stay = 0.55` (single user, one camera). Live recall is optimistic by construction.
- **Palm click evidence for C':** offline C10 palm recall 0.9114 (test, threshold 0.75) and 12 of 14,681 `no_gesture` frames predicted palm (artifact-derived). Replay false-trigger note is single-user and must be re-run from recorded CSVs if/when used for final threshold claims.
- **C10 confusion breakdown (per PR review note / c10 report evidence):** Row-0 (`no_gesture`) -> `palm` = 12 frames (9 real `no_gesture` + 3 `stop`); Row-0 -> `peace` = 278 frames (4 real `no_gesture` + 274 folded, including 253/630 = 40.63% FGR from `two_up`). Haitham should treat peace default as an explicit risk/toggle decision.

Do not state anything as verified that was not verified.

### 6.2 Reproduction commands (repo-relative)
Run from repo root:

```powershell
# Hand7 Python tests
.\.venv\Scripts\python.exe -m pytest ai_pipeline/hand_kinematics/hand7/tests -q

# Existing hand tracker checks (Python-only)
.\.venv\Scripts\python.exe -m pytest ai_pipeline/hand_kinematics/tests/test_hand_input_validation.py -q
.\.venv\Scripts\python.exe ai_pipeline/hand_kinematics/tests/check_index_tracker.py
.\.venv\Scripts\python.exe ai_pipeline/hand_kinematics/tests/check_tracker_logic.py
.\.venv\Scripts\python.exe ai_pipeline/hand_kinematics/tests/check_tracking_observability.py

# Live Python diagnostic (requires camera + DLL/model assets as available)
.\.venv\Scripts\python.exe ai_pipeline/hand_kinematics/hand7/live_test_hand7.py
```

## 7. Palm click live test plan (for Haitham)

1. **Click lands on target:** point at a target, then open palm to click; verify the click lands on the intended target (cursor should be frozen at look-back anchor).
2. **No click after drag release:** drag with fist, release by opening the hand; verify this does **NOT** produce a palm click (post-fist lockout).
3. **Resting open hand:** leave hand open and idle for 10 s; verify at most **one** click fires.
4. **Fast transitions:** test `one -> palm -> fist` and other quick transitions; verify no accidental click/drag.
5. **Paused/inhibited/lost/reacquire:** verify no palm click while paused, inhibited, hand lost, or immediately after reacquire (<0.3 s guard).
6. **Mode interaction:** test Finger-only and Finger-and-eyes (left wink) to confirm defaults are not surprising.

## 8. Reference implementation (optional)

An earlier, tested prototype exists as a patch set/zip that can be sent to Haitham (not included in this branch; no local machine paths). 

Validated by that prototype (reported at the time): os_integration tests + ctest passed, package `+65.76 MiB` (C10 DLL). Haitham is building fresh on top of the current baseline (`149/149` on PR #30), not by copying the prototype.
Not validated by that prototype: no live camera/mouse end-to-end tests, installer not built/signed.

**Warning:** PR #32 is closed/superseded. Do not carry over its prototype C++ quirks when porting fresh (examples reported in review: `hand7_state_mismatch` missing `release_all_buttons()`, `Held` frames advancing onset timers, 13-control Hand page clipping, ledger `GetTickCount64()`). Use this PR #33 Python/spec handoff as the source of truth.

This section is informational only; Haitham implements/owns C++/UI/packaging on `first-full-working-demo`.

## 9. Open decisions for Haitham (numbered, one line each)

1. **Palm click default ON/OFF per mode (DECIDED by Haitham):** ON in Finger-only; OFF in Finger-and-eyes. Timings OK to start (`0.30s` onset, `>=1.0s` refractory, `1.0s` post-fist lockout, `0.3s` reacquire guard, `0.15s` post-click hold).
2. **Peace/scroll defaults (DECIDED by Haitham):** `peace_right_click` OFF by default (with switch) until live-tested; `like_dislike_scroll` OFF by default (with switch) until live-tested.
3. **3-class code fate (DECIDED by Haitham):** keep 3-class model, command-line only (not GUI toggle).
4. **Finger-only left click UX (DECIDED by Haitham):** palm is the main one; a short fist also works.
5. **Earlier palm pause/freeze ideas:** dropped (confirmed). Pause stays via hotkey/tray/eyes-closed `1.0s`.
6. **Remaining implementation detail:** keep all new hand7 gesture keys in `[hand7]` (not `[gestures]`), keep `settings_version` at 2, and keep `[gestures].max_gap_seconds` at existing `0.25` (per Haitham review).

## 10. Proposed PR title / description (for handoff PR, not opened)

**Title:** `E2 handoff: 7-class hand7 C10 Python mapping + Haitham OS integration spec`

**Description (draft):**
- Adds/updates Python-only hand7 reference for Haitham: `hand7_mapping` encode/decode + hysteresis helpers and `HandTracker` additive `hand7_wire` mode (`legacy` default, `encoded` opt-in) with C10 default DLL path/fail-closed ABI checks.
- Adds `docs/internal/E2_HAND7_OS_HANDOFF_FOR_HAITHAM.md` with full C++/UI/tester/packaging checklist, wire contract, artifact hashes/paths, evidence (labeled), palm-left-click spec, and open decisions.
- No C++/packaging/CI changes. Existing hand Python tests pass.

## 11. Self-audit checklist (for this branch)

- `git diff --name-status origin/first-full-working-demo...HEAD` shows only `ai_pipeline/hand_kinematics/**`, `assets/hand7/**` (if changed), and `docs/internal/E2_HAND7_OS_HANDOFF_FOR_HAITHAM.md`.
- No personal local machine paths in this doc.
- No internal contradiction: palm is LEFT CLICK (one-shot), no 3s freeze, no palm pause-only recommendation.
- Python 3.11-compatible syntax.




