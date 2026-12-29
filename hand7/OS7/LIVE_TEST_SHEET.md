# hand7 / OS7 - Live Tester Test Sheet (branch `local/os7-final`)

Worktree: `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7`
Goal: verify the live tester behaviour for ~10 minutes. NO product code is changed; this sheet only records what you observe.
Safety: the tester opens your webcam and can move/click the real mouse. Read the Emergency section first.

## References (from source, not memory)

- Tester entry: `core_engine\os_integration\tester\handeye_tester.py` (docstring line 4 shows the exact command)
- Tester engine: `core_engine\os_integration\tester\tester_engine.py`
- C API binding: `core_engine\os_integration\tester\osi_capi.py`
- C sink / injection: `core_engine\os_integration\capi\osi_capi.cpp`, `core_engine\os_integration\src\win32_input.cpp`
- OS controller: `core_engine\os_integration\src\os_controller.cpp`, `include\os_integration\os_controller.hpp`
- 7-class interpreter + defaults: `core_engine\os_integration\src\gesture_interpreter.cpp`, `include\os_integration\types.hpp` (`Hand7GestureSettings` lines 61-85), `include\os_integration\settings.hpp` (`kSettingsVersion = 3` line 26)
- Settings keys parsed: `core_engine\os_integration\src\settings.cpp` (hand7 keys lines 281-327)
- ActionType enum: `include\os_integration\types.hpp` lines 150-153 (ButtonDown, ButtonUp, Click, TogglePause, Pause=4, ScrollUp=5, ScrollDown=6)

## 0. Before you start (emergency)

- **Stop everything immediately:** press **Esc** in the tester window (pauses output instantly; tester_engine.py line 744-747), or click the **Pause output / Activate** button (tester_app.py line 414, `toggle_active` line 704), or click **■ Stop** (toggle_run line 669), or close the window.
- The tester log is at: `%LOCALAPPDATA%\HandEyeTracker\tester.log` (handeye_tester.py line 22)
- User settings: `%APPDATA%\HandEyeTracker\os_integration.ini` (tester_engine.py `user_settings_path` line 148-149)
- Do NOT run the tester and `core_engine.exe` at the same time (one camera) — tester_app.py help line 552.
- **Real mouse mode is opt-in only:** default is **Simulation** (real_mouse=False, tester_engine.py line 169) — the real mouse is never touched. Switching to "Real mouse" shows a warning confirmation dialog first (tester_app.py `_output_changed` lines 655-666).

## 1. Set-up (~1 minute)

1. Open a PowerShell window in the worktree root:
   ```powershell
   Set-Location "C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7"
   ```
2. Start the tester (default = Simulation, no real mouse/keyboard injection):
   ```powershell
   "C:\Users\Doctor Laptop\Downloads\HandEye_ARVR_Tracker\.venv\Scripts\python.exe" core_engine\os_integration\tester\handeye_tester.py
   ```
   - Interpreter: `.venv\Scripts\python.exe` (Python 3.11.9)
   - Working directory: worktree root (so `REPO` = parents[3] of tester_engine.py line 27 resolves and `assets/hand7/hand_gesture_7class_c10.dll` is found — tester_engine.py lines 376-382)
   - `os_integration_capi.dll` is found via `OSI_CAPI_DLL` env var if set, else the newest `out/build/**/os_integration_capi.dll` by mtime (osi_capi.py `find_dll` lines 101-113). DLL must be version 5 (osi_capi.py line 153-154).
   - The tester uses `use_hand7=True` by default (tester_engine.py line 175) → the 7-class C10 model (lines 376-382). `clicks=True` by default (line 172).
3. In the tester: choose mode **"Hand + gestures"** (MODES line 48-50). Keep **Simulation** on (Output pill will say "Simulation"). Tick **"Allow clicks (fist drag, palm pause, winks)"** (tester_app.py line 379).
4. Press **Start (F5)** (toggle_run line 669). The camera opens; Output pill shows "Simulation active" (tester_app.py `_update_pills` lines 995-996).
5. Position your hand so landmark 8 (index fingertip) is tracked ("Freshness = tracked", Live tab). The cursor should follow your fingertip.

> Pass/fail box — set-up: [ ] Camera opens & hand tracked [ ] Output pill = "Simulation active" [ ] Cursor follows fingertip [ ] No real mouse moved

## 2. Safe test window

Do these gestures one at a time, ~3-5 seconds each, watching the **Live data** tab and the **Log** tab. The Log tab records events (tester_engine.py `_count` lines 1057-1081: DOWN/UP/CLICK/pause). Note: scroll actions appear in `report.actions`/CSV (line 1240) but there is no dedicated scroll line in the event log (source fact).

## 3. Per-gesture tests

| # | Gesture (state) | What to do | Hold | What to see (Live + Log) | Expected result | Pass/Fail |
|---|-----------------|------------|------|--------------------------|-----------------|-----------|
| 1 | no_gesture (0) / one (106) | Open hand, index pointing; or show "one" | 3 s | "Gesture" = no_gesture/one; "Confirmed gesture" follows; cursor moves freely; NO click | No action; cursor follows fingertip | [ ] |
| 2 | fist (102) | Close a fist | 3 s | After ~0.10s+policy debounce: "Left button DOWN" (log), "Stuck button = YES", cursor **freezes** at drag start (snap-back lookback 0.10s); on opening fist: "Left button UP" | Hold-to-drag: down on fist, up on release; cursor frozen while held | [ ] |
| 3 | palm (101) | Open palm flat | ~2 s | After ~0.55s onset (~0.80s total at 20 FPS w/ N=5): "Pause gesture: output paused" (log line 1069), Output pill = "paused", cursor frozen; **palm_paused = true** | Pause only; never resumes by itself | [ ] |
| 4 | Resume | (from paused) Press Activate / Space | — | Output pill = "active"; cursor moves again | Resume via explicit command only | [ ] |
| 5 | peace (105) | Show peace sign, once | 1 s | `peace_right_click` is **OFF by default** (types.hpp line 75): NO right click even if held | No action while switch OFF | [ ] |
| 6 | like (104) | Thumbs-up / like | 3 s | `like_dislike_scroll` is **OFF by default** (types.hpp line 76): NO scroll | No scroll while switch OFF | [ ] |
| 7 | dislike (103) | Thumbs-down / dislike | 3 s | Same as like: NO scroll while switch OFF | No scroll while switch OFF | [ ] |
| 8 | one->fist->open | Quickly: "one" then fist then open | 1 s each | "Confirmed gesture" switches; fist gives DOWN then UP on open; no double-press after resume | Clean transitions; no re-press after release | [ ] |
| 9 | hide hand mid-drag | Fist (drag), then briefly hide hand from camera | ~2 s | Hand lost → `force_release` (os_controller.cpp line 148), ButtonUp, drag ends; next tracked frame starts new episode | Drag released on hand loss | [ ] |

> Timing/source notes: fist onset 0.10s / release 0.20s / watchdog 30s (types.hpp lines 62-63, 66); palm onset 0.55s one-shot Pause never resumes (types.hpp line 64; gesture_interpreter.cpp lines 238-242); peace onset 0.45s / refractory 1.2s (types.hpp lines 77-79); scroll onset 0.20s / period 0.25s / delta 120 (types.hpp lines 80-83). `can_output()` = active && !inhibited (os_controller.hpp line 101); when paused the move block is skipped (os_controller.cpp line 245) and actions are not executed (line 278-313).

### Palm pause detail check (from source)
- Cursor stops moving? Yes — `can_output()` false → move block skipped (os_controller.cpp:101, 245).
- Clicks/drags/scrolls blocked? Yes — actions loop only inside `can_output()` (line 245-313); `execute()` returns Skipped for Pause (line 362-364).
- Gestures still recognized/shown while paused? `hand7_.update` still runs (line 150); Live shows "Confirmed gesture" (tester_app.py line 1026). Pause cannot re-trigger while paused (line 238 requires `active_ && !inhibited_`).
- Any timeout? **No timeout** — pause lasts until explicit resume (os_controller.cpp line 235 comment: "only an explicit command resumes it").
- Resume ways: tester Activate button / Space (tester_app.py lines 414, 696-702, toggle_active line 704). Product-level: Ctrl+Alt+P / tray Start / main-window Start (help text line 544).
- Palm held again resume? **No** — one-shot; `palm_fired_` cleared only on reset/force_release (gesture_interpreter.cpp lines 241, 293-302).
- Button held when pause begins released first? **Yes** — `set_active(false)` calls `release_all_buttons()` + `hand7_.force_release()` (os_controller.cpp lines 369-379).

## 4. PR B switches ON for a test session only

Default OFF in code (types.hpp lines 75-76: `peace_right_click = false`, `like_dislike_scroll = false`) and in the packaged profile. The tester tuning tab exposes 3-class sliders only (tester_app.py lines 456-471) — there is **no dedicated tester UI toggle** for peace/scroll.

To switch ON for a test session only (edit the settings ini the tester loads; defaults in code/packaged profile unchanged):

- `[hand7] peace_right_click = true`  (parsed settings.cpp lines 299-300)
- `[hand7] like_dislike_scroll = true` (parsed settings.cpp lines 301-302)
- Optional: `[hand7] scroll_wheel_delta = 120` (int key, validated 1..10000 — settings.cpp lines 315-327); `[hand7] scroll_period_seconds = 0.25`; `[hand7] scroll_onset_seconds = 0.20`

The tester applies the ini via `apply_settings` (tester_engine.py line 707); the default ini comes from `default_settings_ini()` (line 563) or user settings at `user_settings_path()` = `%APPDATA%\HandEyeTracker\os_integration.ini` (line 148-149).

- Scroll direction/sign: `input_sink.hpp` line 50 (`scroll_delta`, positive = up); `win32_input.cpp` line 60-61 (`MOUSEEVENTF_WHEEL`, `mouseData = delta`); `os_controller.cpp` lines 359-361 (ScrollUp = `+scroll_wheel_delta`, ScrollDown = `-scroll_wheel_delta`). So **like → ScrollUp → +120 (up); dislike → ScrollDown → −120 (down)**.
- Rate limit: gesture_interpreter.cpp lines 282-287 (onset 0.20s, then 1 notch per `scroll_period_seconds` = 0.25s); stops on release/hand-loss/pause.
- Peace refractory: `peace_refractory_seconds = 1.2` (types.hpp line 79); one-shot, must release before re-fire (gesture_interpreter.cpp lines 254-262).
- How to see scroll in the log: tester_engine.py `_count` (lines 1057-1066) logs DOWN/UP/CLICK/pause but **not scroll**; scroll is in `report.actions` and the CSV recording "actions" column (line 1240). Save the CSV recording (tester_app.py `toggle_record` line 708) to review scroll notches.

## 5. Emergency section

- **Stop everything immediately:** press **Esc** in the tester window (tester_engine.py line 744-747: output paused), or click **Pause output / Activate** (tester_app.py line 414 / `toggle_active` line 704), or click **■ Stop** (line 669), or close the tester window.
- If a button seems stuck: the watchdog releases on hand loss / max hold (os_controller.cpp lines 155-161, 217-226); `release_all_buttons()` is called on pause/inhibit/clicks-off (lines 374-376, 389-391, 401-403).
- Log file: `%LOCALAPPDATA%\HandEyeTracker\tester.log` (handeye_tester.py line 22). Save a screenshot + the log if anything looks wrong.
- Recording: press **Record CSV** (tester_app.py line 708) to save every frame to `Documents\HandEyeTests` (help text line 556-557) for later analysis.
