# Hand7 / OS7 report to Heithem

Date: 2026-12-29
Worktree: `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7`
Branch: `local/os7-final` (tracking work for hand7/OS7)
Remote hand7 branch used for push: `origin/feature/hand7-gesture-model` (the only existing hand7 remote branch; local `local/os7-final` is ahead of it)
PR target (to be opened): `first-full-working-demo` (reviewer: @Heithamreal / Heithem)
Main working tree was not modified. Nothing under `C:\HandEye*\` was touched. No camera/mouse automation used during code work; live tester was run by the user manually.

## 1) Yesterday (OS7 final consolidation) - commits already on this branch

These commits were the OS7 consolidation on top of baseline `d679dae` (first-full-working-demo / DSP merged baseline):

1. `c27a7ef` `core: 7-class wire encoding + hysteresis policy, default C10 backend, fail-closed DLL`
   - Added `core_engine/include/hand7_state_encoding.hpp` (wire encoding: 0 = no gesture, 100+class = 100..106).
   - 7-class policy in core: hysteresis enter=0.85, stay=0.55, stay enabled, debounce N=5 (C10).
   - `core_engine` default is 7-class C10 DLL (`assets/hand7/hand_gesture_7class_c10.dll`, SHA-256 `155FD14D81AB2D539F08E021B0F0744228350ACD4F24EC3E6BF08D9BF9C833D9`).
   - Fail-closed: missing/invalid DLL => visible error, gesture actions off, cursor movement still works. No silent fallback to 3-class.
   - S5 selectable by `--hand7-dll` / saved setting; explicit `--hand-model-backend three-class` keeps dormant 3-class path.
   - Python hand7 mapping/tracker aligned (wire encoding, defaults).

2. `6af7f1b` `os_integration: seven_class default, settings v3, fist drag + palm pause, PR B behind off-by-default switches`
   - `GestureSettings::hand_model` default = SevenClass; 3-class kept dormant (not deleted).
   - Settings v3: silent migration from v2, old keys preserved (including pinch/fist_action for dormant three_class), gaze region not rewritten. `settings_version` written as 3.
   - 7-class actions: fist = hold-to-drag (left button down/up) with onset/release/watchdog; palm = pause-only (one-shot). PR B (peace right-click, like/dislike scroll) wired and tested but OFF by default.
   - Wire mismatch / legacy raw states 1..6 fail closed (only ButtonUp safety releases allowed).
   - Held-button ledger for launcher safety (release on exit only if owned & physically down).
   - C API v5 fields/events updated.

3. `5d30cef` `tester: default to 7-class C10, wire-encoded states, PR B switches off`
   - Tester defaults to 7-class C10, uses wire-encoded states, shows 7-class labels.
   - Tester tests updated (187 passed at the time).

4. `9795177` `packaging/launcher: pin C10 by SHA-256, stage seven_class profile with PR B off`
   - Launcher pins C10 by SHA-256, fails closed on bad/missing DLL.
   - Packaged profile staged (`os_integration_hand7.ini`) with seven_class + PR B off.

5. `c58dbf0` `docs: document 7-class C10 default, fist drag/palm pause, PR B off, settings v3`
6. `df5f374` `docs: add OS7 FINAL/conflict record and clarify packaged profile copy`
7. `cbadd14` `docs: include OS7 design/verification/replay/yesterday evidence notes`

Evidence docs already in tree: `hand7/OS7/FINAL.md`, `hand7/OS7/conflicts_later.md`, `hand7/OS7/design.md`, `hand7/OS7/replay_report.md`, `hand7/OS7/verification.md`, `hand7/OS7/yesterday_report.md`.

## 2) Today (live-test fixes requested by user) - this commit

User live-tested the tester and asked for: (A) activate peace/like/dislike, (B) palm should freeze cursor movement for 3 seconds (mouse cannot move) but during those 3 seconds right click / scroll up / scroll down / drag must still work; after 3 seconds movement resumes. Also a bug was found: like/dislike did not scroll.

### Changes made

- **Peace + like/dislike enabled by default**
  - `core_engine/os_integration/include/os_integration/types.hpp`: `Hand7GestureSettings::peace_right_click = true`, `like_dislike_scroll = true` (defaults). Added `palm_freeze_seconds = 3.0`.
  - `core_engine/os_integration/src/settings.cpp`: serializes/parses `palm_freeze_seconds` (`[hand7] palm_freeze_seconds`).
  - `core_engine/os_integration/packaging/build_package.ps1`: staged profile now sets `peace_right_click = true`, `like_dislike_scroll = true`, and includes `palm_freeze_seconds = 3.0`.

- **Palm behavior changed from pause-only to 3-second movement freeze (actions still allowed)**
  - `core_engine/os_integration/src/os_controller.cpp`: on palm `ActionType::Pause` (while active & not inhibited) the controller now sets `palm_freeze_until_ = t + palm_freeze_seconds`, reports `palm_paused`/pause_toggled for UI, releases any held buttons, and force-releases hand7 state; it does **not** call `set_active(false)`.
  - Movement is gated by `!is_palm_frozen(t)`: while frozen, cursor movement is blocked but the action loop still runs, so right click / scroll up / scroll down / drag can execute. After freeze expires, `last_sent_` is reset so movement resumes automatically.
  - `core_engine/os_integration/include/os_integration/os_controller.hpp`: added `is_palm_frozen()` and `palm_freeze_until_`; reset in `reset_tracking_state()`.
  - Note: this is a behavior change from the earlier "palm pause-only, never resumes" spec. It was requested explicitly by the user during live testing.

- **Bug fix (real cause of "like/dislike don't scroll")**
  - `core_engine/os_integration/capi/osi_capi.cpp`: `TeeSink` did not override `scroll(int)`; default returned `false`, so OsController treated every scroll as failed (and real mode never injected). Fixed by overriding `scroll()` to return `!real_mouse_ || injector_.scroll(delta)` (simulation = success, real mode injects via Win32).
  - This was the actual reason scroll did not work in the tester.

- **Tester visibility for scroll**
  - `core_engine/os_integration/tester/osi_capi.py`: added `ACTION_SCROLL_UP=5, ACTION_SCROLL_DOWN=6`.
  - `core_engine/os_integration/tester/tester_engine.py`: counts/logs `SCROLL UP (like)` / `SCROLL DOWN (dislike)`; added counters.
  - `core_engine/os_integration/tester/tester_app.py`: shows Scroll up/down counters and updated Hand+gestures help text.

- **Docs/UI text updated to match new behavior**
  - `core_engine/os_integration/README.md`, `SETUP_AND_RUN_GUIDE.md`, `hand7/OS7/FINAL.md`, `core_engine/os_integration/app/settings_model.cpp`, tester mode/help strings, `hand7/OS7/LIVE_TEST_SHEET.md`.

## 3) Current gesture behavior (as built now)

- Fist (102): hold-to-drag (left button down on confirm, up on release). 30s watchdog.
- Palm (101): on confirm, freezes cursor movement for 3 seconds (`palm_freeze_seconds`, default 3.0). During freeze: cannot move cursor, but can right click / scroll up / scroll down / drag. After 3 seconds movement resumes automatically.
- Peace (105): right click (one-shot, refractory) — ON by default.
- Like (104): scroll up (rate-limited, `WHEEL_DELTA` 120) — ON by default.
- Dislike (103): scroll down — ON by default.
- One (106) / no_gesture (0): no action.
- Hand lost: fail-safe release/drop behavior preserved by controller.
- Core/OS wire mismatch or bad DLL: fail closed (actions off; cursor movement still works). 3-class remains dormant explicit opt-in.

## 4) Verification run today (after these changes)

- Rebuilt targets: `os_integration_tests`, `os_integration_capi` (MSVC Build Tools, `out\build\final_release`).
- `os_integration_tests.exe`: **154 passed, 0 failed**.
- `os_integration_capi_tests.exe`: **12 passed, 0 failed**.
- User live-tested in HandEyeTester (Simulation): confirmed all gestures work; like/dislike scroll worked after CAPI scroll fix + tester restart.

Not rerun in this session: full ctest 10/10, Python suites, package build, installer, real-mouse live validation of scroll/peace on desktop apps (user tested in tester simulation). PR B live-validation risk noted in FINAL.md (peace false positives incl. two_up leakage, scroll feel/direction in real apps).

## 5) Important notes / risks for Heithem

- **Behavior change from yesterday's OS7 FINAL**: palm is now 3s movement-freeze (not pause-only), and PR B is ON by default. `hand7/OS7/FINAL.md` was updated to reflect this.
- Existing user `%APPDATA%\HandEyeTracker\os_integration.ini` files that already contain `peace_right_click=false` / `like_dislike_scroll=false` will keep those values (settings preserve keys). New/default/missing keys use new defaults. The tester "Reset to defaults" or removing those keys will pick up new defaults.
- The CAPI TeeSink scroll bug affected scroll in the CAPI/tester path; this is fixed. Real-mouse injection path uses `Win32InputInjector::scroll` which was already implemented.
- Branch was not pushed to `first-full-working-demo`. No force push.
- Tester live run was done by user manually (not automated).

## 6) Files changed today (this commit)

- `core_engine/os_integration/include/os_integration/types.hpp`
- `core_engine/os_integration/include/os_integration/os_controller.hpp`
- `core_engine/os_integration/src/os_controller.cpp`
- `core_engine/os_integration/src/settings.cpp`
- `core_engine/os_integration/capi/osi_capi.cpp`
- `core_engine/os_integration/app/settings_model.cpp`
- `core_engine/os_integration/packaging/build_package.ps1`
- `core_engine/os_integration/tester/osi_capi.py`
- `core_engine/os_integration/tester/tester_engine.py`
- `core_engine/os_integration/tester/tester_app.py`
- `core_engine/os_integration/tests/test_os_integration.cpp`
- `core_engine/os_integration/tests/test_tray_app.cpp`
- `core_engine/os_integration/README.md`
- `SETUP_AND_RUN_GUIDE.md`
- `hand7/OS7/FINAL.md`
- `hand7/OS7/LIVE_TEST_SHEET.md`
- `hand7/OS7/REPORT_TO_HEITHEM.md` (this report)
