# hand7/OS7 verification (PR A, rev 3) — isolated worktree

Baseline: `d679dae66b657996686f300e30a0f9e47cc132e0` (detached). Worktree: `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7`. No push, no PR, no camera, no real mouse input, nothing under `C:\HandEye*\`, no tokens printed. All work uncommitted (I briefly created a local trial branch `codex/trial-pr-a` only to run trial merges; it was reset back to detached/uncommitted; no merge into any branch).

## Build / tests (green)
- Build dir: `out\build\os7_pra` (VS 2022 BuildTools, Ninja, Release+tests). Rebuilt after the wire-encoding + interpreter gap fix + default changes.
- `ctest`: 4/4 passed (`os_integration_tests`, `os_integration_capi_tests`, `dsp_filter_tests`, `dsp_trace_recorder_tests`).
- `os_integration_tests.exe`: **148 passed, 0 failed** (includes all pre-existing tests; 2 version-literal assertions intentionally updated for the mandated settings-version bump to 3 — see “intentional test changes”).
- `os_integration_capi_tests.exe`: **11 passed, 0 failed**.
- Python: `ai_pipeline/hand_kinematics/hand7/tests/test_hand7_policy_chain.py` **9/9 passed** (with the worktree on PYTHONPATH / .venv python).
- Core unit (standalone compile): `core_unit_tests` **34 tests, 4412 checks, 0 failed** (includes updated `t_hand7_policy_stay_and_seven_class`).

## Mismatch-matrix (safety, blocking requirement) — PASS
Test: `hand7: mismatch matrix (old/new core vs old/new OS layer)` (os_integration_tests).
Covered cases (all prove no mismatched combination produces ButtonDown/Click/Pause from palm or fist; fail-closed → `unknown_states`/`hand7_state_mismatch`, only ButtonUp safety releases allowed):
- core seven_class + OS three_class (encoded 100+class seen by 3-class decoder) => no action, mismatch counted.
- core three_class + OS seven_class (legacy/raw ids 1/2 seen by 7-class decoder) => rejected as unknown_states, no action, mismatch counted.
- raw ids 1..6 fed into seven_class path => rejected (never misread as palm/fist), mismatch counted.
- matching seven_class + seven_class => fist produces ButtonDown (drag) and palm produces Pause; no mismatch.
- matching three_class + three_class => Pinch produces ButtonDown (unchanged).

Also: `hand7_gesture_from_int` unit rejects 1..6/100+out-of-range and accepts only 0 and 100..106. C API report carries `hand7_state_mismatch`; tray logs/notifies once.

## Replay (full chain, no camera/DLL/mouse)
- Data: 7 C10 guided CSVs (read-only) in `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7\live_runs\` (the 14 S5 compare CSVs in the same folder are secondary/not in the sweep). 7499 frames total, 5890 detected, 589 detected fist frames, 599 detected palm frames, ~9.3 FPS.
- Sweep (enter × stay, stay enabled, N=5, fist onset 0.10 s, fist release 0.20 s, palm onset 0.55 s, max hold 30 s): see `hand7/OS7/replay_report.md`.
- Result: recall 11/11 (100%) for enter ≤ 0.94; only cliff at enter ≥ 0.95 (10/11). False ButtonDown = 0 and false Pause = 0 for enter 0.70..0.94; at enter ≤ 0.65 one false palm pause (0.275/min). Premature ButtonUp = 0 in every setting (0 per 5 s hold). TTB median 0.559–0.560 s (p90 0.637 s).
- Chosen default (single-user derived): **enter 0.85, stay 0.55, stay enabled**, debounce N=5. (Mid-plateau; margin to 0.95 recall cliff and 0.65 false-pause edge.)

## Baseline-loader v3 rollback (static evidence; runtime harness not compiled)
- v1.0.0 loader source (tag `v1.0.0` = ffcc6ba): `kSettingsVersion = 2`; it rejects any `settings_version < 1 || > kSettingsVersion` with `"settings_version <n> is not supported by this version (newest: 2)"` and sets `result.error` (so the file is not applied/saved over). A v3 ini would therefore be **refused by the v1.0.0 loader** (fail-closed) — consistent with the v2->newer test pattern.
- Runtime compile of the extracted baseline harness was **not completed** in this environment (MSVC BuildTools present but CRT headers like `crtdbg.h` missing / vcvars environment not usable from the shell), so this is static source evidence, not an executed binary test.

## Trial merges (resolved on DETACHED temp worktrees; no merge into any branch)
- `origin/engineer5/joint-gaze-calibration` (4e8bed5, merge-base eb6f3a7): conflicts in 6 files (`README.md`, `include/os_integration/settings.hpp`, `src/settings.cpp`, `tester/tester_engine.py`, `tester/tests/test_tester.py`, `tests/test_os_integration.cpp`). Resolved in detached worktree `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_mrg_joint` (commit `12b3df6`, detached). Resolution: kept v3/hand7 semantics + HEAD’s richer gaze-migration flags/tests; kept their additive tray “settings migrated” log; aligned README version text to v3. `git diff --check` clean.
- `origin/engineer5/tester-input-validation` (b75e8aa, merge-base c61655f): conflicts in 3 files (`README.md`, `tester/tester_engine.py`, `tester/tests/test_tester.py`; `tester_app.py` auto-merged). Resolved in detached worktree `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_mrg_tiv` (commit `cd6a994`, detached). Resolution: kept HEAD (PR A use_hand7 + pack_face bridge-aligned validation + adaptive_ml blink); their side was the older pre-pack_face form. No conflict markers.
- Neither resolution was merged into any branch. Temp worktrees left in place for inspection (see “leftover temp worktrees”).

## Packaging / staged load / size delta
- `build_package.ps1 -SkipInstaller` **NOT executed to completion** in this session (it builds/bundles the full runtime + vcpkg OpenCV + python site-packages; heavy/risky here and “as far as toolchain allows”). The script was updated to enforce the C10 DLL SHA-256 (`155FD14D81AB2D539F08E021B0F0744228350ACD4F24EC3E6BF08D9BF9C833D9`) and to stage the seven_class profile + DLL.
- Staged-load/no-camera check performed: C10 DLL present and SHA-256 verified = `155FD14D81AB2D539F08E021B0F0744228350ACD4F24EC3E6BF08D9BF9C833D9`; `os_integration_capi.dll` built and ctests pass (DLL loads in tests). No camera/mouse started.
- Package size delta: **not measured** (package not assembled in this run).

## Intentional test changes (superseding)
- `settings_version = 2` -> `3` in the round-trip test, and "newer version refused" literal `3` -> `4` (because the mandated settings version is now 3). Reported as intentional supersession of “all existing tests unchanged”.

## 3-class removal status (DEFERRED by user decision)
- User decision (this session): **keep the 3-class path; ignore removal for now** (decide later). No 3-class code/tests/CI/assets were deleted.
- The 3-class path remains present and is protected by the fail-closed wire encoding + mismatch check so it cannot be mis-actuated by a seven_class core. `design.md` rev 3 §24 inventory and §25 governance remain documented for when/if removal is revisited.
- Main.cpp default hand7 DLL changed to the pinned C10 (`hand_gesture_7class_c10.dll`) to match the packaged/verified default (S5 remains selectable by arg).

## Leftover temp worktrees (no branches)
- `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_mrg_joint` (detached 12b3df6)
- `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_mrg_tiv` (detached cd6a994)
- `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_os7` is back to detached baseline with uncommitted work.
