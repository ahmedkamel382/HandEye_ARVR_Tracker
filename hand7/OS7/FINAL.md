# hand7 / OS7 - FINAL consolidation (local branch `local/os7-final`)

Worktree: `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7` (isolated worktree).
Branch: `local/os7-final` (created from baseline `d679dae`; not pushed, no PR opened).
Nothing under `C:\HandEye*` was touched; the main working tree was not modified; the shipped
v1.0.0 installer/tag was not touched; no camera, no real mouse input, no tokens printed.
Approvals: this is a breaking change. **Haitham** (`os_integration` owner) and **Ahmed** (project
owner) must approve before merge to `first-full-working-demo`, and it must **not** be merged
before the defense without their explicit approval.

---

## 1. What the product does now

- **7-class C10 is the only relied-on hand model and the default everywhere.**
  - `GestureSettings::hand_model` default = `SevenClass`; `HandModel` is `ThreeClass | SevenClass`.
  - `core_engine.exe` default = 7-class C10 DLL (`hand_gesture_7class_c10.dll`), hysteresis
    enter 0.85 / stay 0.55 / stay on / debounce N=5, wire states `0` / `100 + class`.
  - Packaged profile `os_integration_hand7.ini` (staged next to the install as a reference /
    recovery copy; the engine's built-in defaults are identical and a missing
    `%APPDATA%\HandEyeTracker\os_integration.ini` is created with these values):
    `settings_version = 3`, `[gestures] hand_model = seven_class`,
    `[hand7] peace_right_click = false`, `like_dislike_scroll = false`. `handeye.iss` copies
    the whole stage into the install folder; it does **not** copy this file to `%APPDATA%`.
  - `HandEye.exe` launcher always passes `--hand-model-backend seven-class` and passes
    `--hand7-dll <install>\assets\hand7\hand_gesture_7class_c10.dll` only after checking the
    pinned SHA-256 `155FD14D81AB2D539F08E021B0F0744228350ACD4F24EC3E6BF08D9BF9C833D9`.
    If the DLL is missing/damaged it warns (unless `--check`) and passes a deliberately invalid
    path so the engine fails closed. User arguments are appended last and win.
  - HandEye Tester defaults to `use_hand7 = True` and resolves the same C10 DLL.
  - Python `HandTracker(use_hand7=True)` (default) loads the same DLL and uses
    threshold 0.85, stay 0.55, stay on, debounce N=5, seven-class wire encoding.
- **Fail-closed handshake.** `FramePayload.hand.state` keeps its struct; `0` = no gesture,
  `100 + class` = 101 palm, 102 fist, 103 dislike, 104 like, 105 peace, 106 one. Legacy/raw ids
  `1..6` are rejected (`unknown_states`, `hand7_state_mismatch`) and never misread as palm/fist;
  a core/OS mismatch allows only `ButtonUp` safety releases. **A missing or invalid C10 DLL**
  gives a visible `[FAIL] hand model` in `--check`/`[FATAL]` in the engine, a tray warning
  balloon + AppLog error (`HandModelUnavailable`), **gesture actions (click/drag/pause) off**,
  and **cursor movement still works**. There is no silent fallback to 3-class.
- **Pinch click/drag is gone from the product default.** The 3-class model
  (`assets/hand_gesture_rf.pkl`, Pinch click/drag, `fist_action`, `pinch_onset_seconds`,
  `pinch_release_seconds`) is **dormant, not deleted**: it is only used when the user explicitly
  selects `three_class` on both sides (engine backend and OS setting, see section 6). Deleting
  it is deferred and needs Haitham + Ahmed sign-off (inventory: `design.md` section 24; no
  deletion was done here).
- **PR B (peace right-click, like/dislike scroll) is implemented and tested but OFF by
  default** in code, in the packaged profile, and in the gesture rows of the interpreter
  (switch false -> row onset 0 -> no action, no cursor freeze, no effect on cursor movement).
- **S5 is selectable, not default.** `--hand7-dll FILE.dll` (for example
  `assets\hand7\hand_gesture_7class_s5.dll`, SHA-256
  `F7509E56E482C30F390A02AEA513E32F812F50AAA8B0C8FF0344AF4373FBDEE2`) loads another 7-class
  DLL. Starting `core_engine.exe` directly also honours `[hand7] dll_path` from the INI;
  through `HandEye.exe` the launcher's own `--hand7-dll <c10>` is passed first, so pass
  `--hand7-dll <s5>` as a user argument to override it (last flag wins).
- **Settings v3.** Loader always reads/writes `settings_version = 3`; a v2 file migrates
  silently to v3 with every value preserved (including the dormant three_class keys
  `pinch_onset_seconds`, `pinch_release_seconds`, `fist_action`, which stay active for
  `three_class` and are not retired; only `[app] udp_port` is retired) and its gaze region is
  never rewritten. Files with no `hand_model` key load as `seven_class` (the new default), so
  the old Pinch/fist-action keys have no effect until `three_class` is chosen explicitly.
- **Launcher held-button safety.** `OsController` persists a small held-button ledger whenever
  the buttons it pressed change; after `core_engine.exe` exits, `HandEye.exe` injects UP only
  for buttons in the ledger that are still physically down (`GetAsyncKeyState`), then clears
  it. Unit tests cover the pure decision helper; the manual physical-button procedure was not
  run (no real mouse input).

## 2. Gesture -> action map (product defaults, seven_class C10)

| Input (confirmed after policy debounce) | Action | Timing / safety |
| --- | --- | --- |
| `no_gesture` (100), `one` (106) | none | cursor follows landmark 8 normally |
| **Fist** (102), held | Left `ButtonDown` on onset, `ButtonUp` on release = **hold-to-drag** | onset 0.10 s after policy confirmation; release 0.20 s after the fist ends; 30 s watchdog releases and latches until the fist clearly ends; a fist still held after pause / inhibit / settings apply / hand loss must end before it can press again; cursor freezes/snaps back 0.10 s look-back and returns after 0.15 s post-hold |
| **Open palm** (101), held | **Pause only** (`ActionType::Pause`, never resumes) | onset 0.55 s after policy confirmation (~0.80 s total at 20 FPS at N=5); one-shot per palm episode; ignored while already paused/inhibited; cursor frozen with its own 0.10 s look-back lock. Resume only with Ctrl+Alt+P, tray Start, main-window Start, or tester Activate/Space |
| **Peace** (105) - **OFF by default** | Right `Click`, one-shot (only when `[hand7] peace_right_click = true`) | onset 0.45 s, release 0.10 s, refractory 1.2 s, must release before re-firing; no action while hand lost; refractory survives hand loss; cursor freezes only when the switch is on |
| **Like** (104) / **Dislike** (103) - **OFF by default** | Scroll up / down while held (only when `[hand7] like_dislike_scroll = true`) | onset 0.20 s, 1 notch = `WHEEL_DELTA` 120 per 0.25 s, Win32 `MOUSEEVENTF_WHEEL`; stops on release, hand loss, pause; allowed even when the cursor is off target; cursor freezes only when the switch is on |
| **Left wink** | Left click | existing eye settings unchanged |
| **Right wink** | Right click | existing eye settings unchanged |
| **Eyes closed** (held 1.0 s) | Pause | existing eye path; a gesture never resumes control |
| Hand lost (`TrackerState::Lost`) | release held button, drop hand-gesture episode, no click/scroll/pause | cursor stays put; next tracked frame starts a new episode |
| Core/OS model mismatch or legacy/raw hand state | no action (fail closed), `unknown_states` + mismatch flag | only safety `ButtonUp` releases remain; tray logs/notifies once |

Dormant `three_class` path (only when explicitly selected on both sides): unchanged old
behaviour - state 0 neutral / 1 pinch / 2 fist, Pinch = left button down/up (pinch-and-move
drag), Fist held `fist_onset_seconds` (0.30 s default) = `fist_action` (none / middle click /
toggle pause / right click).

## 3. Defaults and thresholds (single-user-derived values are marked)

| Setting | Default | Source |
| --- | --- | --- |
| `hand_model` | `seven_class` | product decision (this branch) |
| `Hand7Policy` enter threshold | **0.85** | **single-user derived**: 7 C10 guided runs, 7,499 frames (589 fist, 599 palm), sweep in `replay_report.md`; recall 11/11 for enter <= 0.94, cliff at >= 0.95 (10/11), false ButtonDown/Pause 0 for 0.70..0.94, one false pause at <= 0.65; 0.85 is mid-plateau |
| `Hand7Policy` stay threshold / enabled | **0.55 / on** | **single-user derived**: same 7 guided runs, 0 premature ButtonUp in every swept setting; hysteresis absorbs dips |
| policy debounce N | 5 frames | design / C10 live analysis (not swept in the replay; fixed input to the sweep) |
| policy rejection threshold (Python `DEFAULT_THRESHOLD`) | 0.80 | C10 live analysis (legacy default; Host uses 0.85 enter + 0.55 stay with `seven_class=True`) |
| fist onset / release | 0.10 s / 0.20 s | design-chosen to avoid triple-counting the 5-frame debounce; release > onset; configurable, not replay-swept |
| fist max hold watchdog | 30 s | generous safety value, design-chosen, configurable |
| palm onset | 0.55 s | design-chosen (~0.80 s total at 20 FPS with N=5), configurable, not replay-swept |
| look-back fist / palm / peace / scroll, post-hold | 0.10 s / 0.15 s | design-chosen (existing anchor mechanism), configurable |
| glitch tolerance / max gap | 0.05 s / 0.25 s | interpreter defaults, configurable |
| `peace_right_click` / `like_dislike_scroll` | **false / false** | PR B gated off until live validation |
| peace onset / release / refractory | 0.45 s / 0.10 s / 1.2 s | design-chosen conservative safety values (PR B off) |
| scroll onset / release / period / wheel delta | 0.20 s / 0.10 s / 0.25 s / 120 | design-chosen conservative values (PR B off); 120 = `WHEEL_DELTA` |
| dormant three_class `fist_action`, pinch/fist timings | unchanged from v1.0.0 | old keys preserved and active only in `three_class` |

The thresholds 0.85 / 0.55 and the sweep numbers come from **one user's seven guided C10
recordings**; they are not a population calibration. The C10 offline confusion matrix supplied
separately (about 23% of true fist frames rejected to `no_gesture` at 0.75) disagrees with the
1.2% seen in the guided CSVs (different data cut) and is documented in `design.md` section 9.1.
Peak risk from the same offline matrix: `two_up` folds leak into `peace` ~40% and
`no_gesture -> peace` 278 frames - one reason PR B stays off by default.

## 4. Verified in this worktree (what was actually run)

Logs are in the worktree under `out\build\` (ignored by git, not in the backup zip) and
`out\build\py_ci\`. Python: `.venv` Python 3.11.9 with pybind11 3.1.0.

### C++ build and tests

| Check | Result |
| --- | --- |
| Clean Release configure + build, Ninja, MSVC 19.51 (`out\build\final_release`) | success, **0 warnings**; all targets incl. `core_engine.exe`, `HandEye.exe`, `HandEyeTester.exe`, `handeye_tray.exe`, test executables, benchmarks (`final_configure.log`, `final_build.log`) |
| `ctest --output-on-failure --timeout 180` (CI-equivalent) | **10/10 passed** (`final_ctest.log`): dsp_filter_tests, dsp_trace_recorder_tests, os_integration_tests, os_integration_capi_tests, core_unit_tests, timing_witness_tests, gaze_hand_parity (~105 s), adaptive_blink_parity (~20 s), core_e2e (~40 s), core_dsp_adapter_tests |
| `os_integration_tests.exe` | **154 passed, 0 failed** (`final_osi_tests.log`) |
| `os_integration_capi_tests.exe` | **12 passed, 0 failed** (`final_capi_tests.log`) |
| `core_unit_tests.exe` | **34 tests, 4412 checks, 0 failed** (`final_core_unit.log`) |
| `core_engine.exe --selftest-hand-forest core_engine\generated\hand_forest\parity_cases.csv` | exit 0, `6000/6000 predictions match scikit-learn (PASS)` (`py_ci\selftest_hand_forest.log`) |
| `core_engine.exe --check --video <tmp avi>` for `--blink-mode hybrid`, `legacy`, `adaptive_ml` | exit 0 for all three; `[ OK ] hand model hand7 dll (hand_gesture_7class_c10.dll)`; adaptive_ml log has `[ OK ] adaptive blink blink_adaptive_et.dll verified ...` (`check_*.log`) |
| negative checks | `--blink-mode invalid` exit 1; `--check --hand7-dll <missing>` exit 1 with `[FAIL] hand model ... missing or invalid` and hint; `--check --hand-model-backend three-class` exit 0 with `[ OK ] hand model treelite (compiled)` (`check_missing_dll.log`, `check_three.log`, `check_invalid_mode.log`) |

### Python CI steps (same scripts as `.github/workflows/ci.yml`)

| Step | Result |
| --- | --- |
| `python -m compileall -q ai_pipeline core_engine/tests core_engine/tools core_engine/os_integration/tester dsp_filter/evaluation evaluation/engineer4/offline_readiness` | exit 0 |
| `pytest ai_pipeline/tests -q` | **11 passed** in 2.54 s |
| `python ai_pipeline/bridge/tests/check_hand_landmark_diag.py` | ALL CHECKS PASSED |
| `pytest ai_pipeline/hand_kinematics/tests/test_hand_input_validation.py -q` | **23 passed** |
| `python ai_pipeline/hand_kinematics/tests/check_index_tracker.py` | ALL PASS |
| `python ai_pipeline/hand_kinematics/tests/check_tracker_logic.py` | ALL PASS |
| `python ai_pipeline/hand_kinematics/tests/check_tracking_observability.py` | ALL PASS |
| `pytest ai_pipeline/gaze_intent/tests -q` | **158 passed** in 87.97 s |
| `python -m unittest discover -s dsp_filter/evaluation -p "test_*.py"` | **138 tests: 1 failure + 3 errors** - exact list below; **pre-existing** |
| `python -B dsp_filter/evaluation/check_unscored_fast_readiness.py --self-test` | SELF-TEST OK |
| Engineer 4 offline readiness: `fast_v2_prospective_protocol/test_physical_measurement_analyzer_v2.py` (normal and `-O`) | OK both |
| `score_fast_responsiveness.py --self-test` | SELF_TEST PASS |
| `b4b_candidate04/test_e4_b4b_candidate04.py` (normal and `-O`) | OK (skipped=9) both |
| `pytest ai_pipeline/hand_kinematics/hand7/tests -q` | **33 passed, 1 skipped** in 28.43 s |
| `pytest core_engine/os_integration/tester/tests -q` with `OSI_CAPI_DLL=out\build\final_release\...\os_integration_capi.dll` | **187 passed**, 1 warning (`PytestCollectionWarning` for `TesterConfig`, harmless) in 88.72 s |
| `python dsp_filter/evaluation/check_recorder_pipeline.py --exe out\build\final_release\core_engine.exe` | exit 0 (`check_recorder_pipeline.log`) |

Exact DSP evaluation failures (unchanged `dsp_filter/` tree; CI step would fail on them here):

- `FAIL test_run_cued_responsiveness.PreparedSessionTests.test_unreadable_settings_are_refused`
- `ERROR test_run_cued_responsiveness.PreparedSessionTests.test_slow_rehearsal_logs_both_spoken_pairs_without_starting_tracker`
- `ERROR test_run_cued_responsiveness.PreparedSessionTests.test_synthetic_wav_manifest_roundtrip_uses_no_audio_or_process`
- `ERROR test_run_cued_responsiveness.PreparedSessionTests.test_vertical_session_binds_its_own_protocol_and_rehearses_without_tracker`

They were reproduced on a clean extraction of baseline `d679dae` (`git archive d679dae
dsp_filter/evaluation`, `test_run_cued_responsiveness.py`: 63 tests, same 1 failure + 3 errors),
so they are pre-existing Windows-environment failures, not caused by this branch. No C++ or
Python test in the other suites failed.

Note: `ai_pipeline/hand_kinematics/test_hand_tracker.py` is a script, not a pytest module
(`pytest` exits 5 "no tests ran"); it is not a CI step.

### Packaging (`build_package.ps1 -SkipInstaller`, C10 SHA enforced)

Command (run with `VCPKG_INSTALLATION_ROOT`/`VCPKG_ROOT=C:\vcpkg`, reusing the dependency folder):

```
powershell -ExecutionPolicy Bypass -File core_engine\os_integration\packaging\build_package.ps1 `
  -SkipInstaller -Venv <repo-venv> -VcpkgInstalled <worktree>\out\build\final_release\vcpkg_installed
```

- Exit 0, log `out\build\final_package.log`: configure + build in `out\pkg`, assemble, verify.
  The script checked C10 SHA-256, staged DLL SHA, staged profile (`hand_model = seven_class`,
  `peace_right_click = false`, `like_dislike_scroll = false`), and its own probe printed
  `FaceLandmarkExtractor ran, output (0, 3)`, `HandLandmarkExtractor ran, output (0, 3)`,
  `AdaptiveBlinkDetector loaded`, `everything was loaded from inside the package`.
- Staged package `out\package\HandEye`: **8,939 files, 655,269,242 B = 624.91 MiB** (script
  prints `8939 files, 625 MB`).
- Baseline comparison: the same command run on a clean detached baseline worktree at `d679dae`
  (`C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_pkg_base`, log
  `out\build\baseline_package.log`) produced **8,937 files, 586,315,921 B = 559.15 MiB**.
- **Uncompressed staged size delta: +2 files, +68,953,321 B = +65.76 MiB (+11.76%).** New
  files: `assets\hand7\hand_gesture_7class_c10.dll` (68,670,976 B) and
  `os_integration_hand7.ini` (602 B); binary growth: `core_engine.exe` +142,336 B,
  `HandEye.exe` +10,240 B, `os_integration_capi.dll` +134,144 B, `HandEyeTester.exe` unchanged;
  the rest is small per-file variance. No compressed installer size was measured (`-SkipInstaller`;
  no Inno Setup build was run).
- Staged-package checks without camera or mouse:
  - Staged C10 SHA-256 = `155FD14D81AB2D539F08E021B0F0744228350ACD4F24EC3E6BF08D9BF9C833D9`.
  - Staged `runtime\python\python.exe -I` ctypes load of the staged C10 DLL
    (`out\build\staged_c10_load.log`): 24 features, 1 target, 7 classes reported, threshold/leaf
    `float64`, zero-input dummy vector produced 7 finite probabilities summing to 1 (argmax 2 =
    fist 0.8429); **this is only an ABI/load probe, not a gesture-accuracy check**.
  - Staged `core_engine.exe --check --video <tmp avi>` run from the stage folder with minimal
    `PATH` (log `out\build\staged_engine_check.log`): `[ OK ] python 3.11.9 prefix runtime/python`,
    `[ OK ] hand model hand7 dll (hand_gesture_7class_c10.dll), test class 0 ...`,
    `[ OK ] hand landmarker`, gaze/face models OK, **ALL CHECKS PASSED**, exit 0.
  - No camera was opened and no mouse input was injected; the staged profile was verified by
    reading `out\package\HandEye\os_integration_hand7.ini`.

## 5. Not verified (what remains open)

- **Live camera / real gestures / real mouse**: no camera and no real mouse input were used.
  Fist drag feel, palm accidental pauses, peace false right-clicks (including `two_up` leakage),
  scroll direction/feel, cursor look-back/snap-back quality and pointing accuracy need Haitham's
  live test plan (`design.md` section 11). PR B stays off until then.
- **Other users / unguided conditions / rare events**: thresholds are single-user derived from
  7 guided runs (~9.3 FPS); 11 fist segments and 589 fist frames cannot prove rare false
  positives/negatives over long use. The 23% offline fist-rejection discrepancy is unresolved.
- **Installer build and upgrade path**: `build_package.ps1 -SkipInstaller` was used; no Inno
  Setup installer was compiled, signed or upgrade-tested. `handeye.iss` copies the whole stage
  (including `assets\hand7\hand_gesture_7class_c10.dll` and `os_integration_hand7.ini`) into
  the install folder, but it does **not** copy `os_integration_hand7.ini` to `%APPDATA%`; the
  engine's built-in defaults already equal that profile (`hand_model = seven_class`, PR B
  off), so a first run without an INI behaves the same. None of the installer steps were
  executed here.
- **GUI end-to-end run of the staged package**: `HandEye.exe`/`HandEyeTester.exe` GUI windows,
  tray balloon on `HandModelUnavailable`, and live tray behaviour were not exercised (staged
  checks above are headless). `HandEyeTester` remains a Tkinter GUI not started here.
- **Process-kill held-button ledger**: unit-tested decision helper and code paths only; the
  manual procedure (kill `core_engine.exe` while holding a physical mouse button and confirm no
  interference) was not run.
- **v1.0.0 loader on a v3 INI**: static source evidence only (see section 6); the extracted
  baseline loader was not compiled/run in this environment.
- **`--check` with a real camera**, microphone/audio, and elevated windows: not exercised.
- **Report and defense deck**: not edited (out of scope); statements that become false are
  listed in section 7.
- **Python host path in the packaged app**: the packaged engine resolves C10 in C++
  (`Hand7DllModel`); the Python `HandTracker(use_hand7=True)` path was tested via its pytest
  suite, not via a live camera in the packaged app.

## 6. Rollback

### A. Reinstall v1.0.0 (full rollback to the shipped product)

1. Uninstall the new build (or install v1.0.0 over it) and run the v1.0.0
   `HandEye-Setup-1.0.0.exe` (tag `v1.0.0`, baseline `d679dae`). v1.0.0 does not use the C10
   DLL, the new packaged profile or settings v3.
2. **v1.0.0 loader behaviour on a new-version INI** (static source evidence from tag `v1.0.0`:
   `kSettingsVersion = 2`; loader rejects `settings_version < 1 || > kSettingsVersion` with
   `settings_version 3 is not supported by this version (newest: 2)` and sets `result.error`,
   so the file is not applied and not saved over; the v1.0.0 app keeps its defaults). Every
   file saved by the new build is version 3, so **v1.0.0 will refuse the existing
   `%APPDATA%\HandEyeTracker\os_integration.ini` and start with defaults**. Before first start,
   rename or delete that file (or re-run v1.0.0 calibration) so setup is clean. The runtime
   harness for this baseline check was **not compiled** in this environment (toolchain limits
   in the earlier session); the evidence is the source above, not an executed binary test.
3. Keep the C10 DLL or delete it; v1.0.0 ignores it.

### B. In-place gesture rollback without reinstalling (dormant three_class)

- Only if you want the old gesture behaviour in the new build: the core and the OS layer must
  both be switched, or the wire mismatch fails closed (cursor moves, no click/drag/pause):
  - Engine backend: `--hand-model-backend three-class` (or `--hand-model FILE.pkl`). The
    packaged `HandEye.exe` always passes `--hand-model-backend seven-class` first, so pass
    `--hand-model-backend three-class` as a user argument to `HandEye.exe` (user arguments are
    last and win); starting `core_engine.exe` directly needs only the flag.
  - OS layer: `[gestures] hand_model = three_class` in `%APPDATA%\HandEyeTracker\os_integration.ini`
    (or the "Hand model: 3-class Pinch/Fist (legacy)" choice in the main window).
  - With both set, the old 3-class model (compiled forest / `hand_gesture_rf.pkl`) and the old
    Pinch click/drag + `fist_action` behaviour run exactly as before (raw states 0/1/2).
- The settings UI "Hand model" choice alone does **not** change the packaged engine backend
  (the launcher forces seven-class); use both switches above.
- This rollback does not revert the launcher SHA check, the held-button ledger, the tester
  labels/C10 default, or settings v3.

## 7. Statements in the report / defense deck that become false if this is merged

Not edited from this branch (the report and deck are outside this repository). Places to fix
before the defense, from `design.md` section 25 and the implemented behaviour:

- **"The 3-class path is the production path / keeps Pinch"** (rev 2 section 22; design changelog
  rev 3). Now 7-class C10 is the default everywhere and Pinch click/drag is gone from the
  product; 3-class is dormant, explicit opt-in only.
- **"91.0% 3-class CV is the shipped model"** (report/deck). The shipped hand model is now the
  7-class C10 model; the 3-class CV number no longer describes the shipped default.
- **"Default 3-class path keeps Pinch"** (design section 22). The default is `seven_class`.
- **Table 4.2-1 / slide texts about the 3-class hand model** (report/deck, not in this repo):
  any row saying Neutral/Pinch/Fist, "Pinch = left click/drag", "Fist held 0.3 s = right click",
  or listing only 3 hand classes is now wrong; the product map is section 2 above (fist
  hold-to-drag, open palm pause-only, left/right wink unchanged, peace/like/dislike off).
- **Package/installer size claims** in the report/deck: any figure from v1.0.0 is now stale. The
  staged package grew from 559.15 MiB (8,937 files) to 624.91 MiB (8,939 files), i.e.
  **+65.76 MiB (+11.76%)** uncompressed, almost all of it the new C10 DLL (68,670,976 B); a
  compressed installer size has not been measured for the new package.
- Any statement that the old 3-class model or `fist_action` settings are removed/retired would
  also be false: they are kept dormant and preserved by the v3 migration.

## 8. Conflict record

Conflicts with `origin/engineer5/joint-gaze-calibration` (6 files) and
`origin/engineer5/tester-input-validation` (3 files) are listed, unresolved, in
`hand7/OS7/conflicts_later.md`. They were only recorded with `git merge-tree`; no merge was
performed and no conflict was resolved on `local/os7-final`.

## 9. Approval and merge gate

- Needs explicit approval from **Haitham** (`@Heithamreal`, `os_integration` owner) and **Ahmed**
  (`@ahmedkamel382`, project owner).
- Draft PR only; do **not** merge to `first-full-working-demo` before the defense without their
  explicit approval.
- Deletion of the dormant 3-class path remains deferred and needs the same sign-off.
- Branch is local (`local/os7-final`); push to `feature/os7-seven-class` and DRAFT PR creation
  are prepared but not run until the owner replies exactly "push".
