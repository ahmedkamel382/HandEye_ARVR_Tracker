# Verification Log - hand7 (sanitized)

Checked in a fresh shallow clone of `origin/feature/hand7-gesture-model` outside the repo
(`core.autocrlf=true`, base `origin/first-full-working-demo`). No camera was run.
Runtime: Python 3.11.9 (repo venv) and Python 3.13.0 (training venv), AMD64 (x86-64).

| # | Check | Result |
|---:|---|---|
| 1 | `git diff --stat origin/first-full-working-demo...HEAD` | 74 files, 42,085 insertions, 3 deletions (before the docs commit) |
| 2 | Binary SHA-256 vs `assets/hand7/SHA256SUMS.txt` | 3/3 committed OK; 2/2 release assets OK |
| 3 | `dumpbin /headers /dependents /exports` (S5, C10_f32round, combined) | all x64; S5 and C10 `KERNEL32.dll` only, 6 exports; combined 17 exports with `python313.dll` + MSVC/UCRT |
| 4 | Six-symbol probe (S5, C10) | 24 features, 1 target, 7 classes, float64/float64 |
| 5 | `compileall` (Python 3.11) | PASS |
| 6 | `pytest ai_pipeline/hand_kinematics/hand7/tests ai_pipeline/hand_kinematics/combined/tests` | PASS (1 skip: sklearn version guard) |
| 7 | `smoke_dll_compare_hand7.py --n 1000` | PASS, max abs prob diff 2.22e-16, 1000/1000 classes |
| 8 | CMake configure + Release build | PASS |
| 9 | `core_engine.exe --check --hand7 ... --video <synthetic.avi>` | PASS |
| 10 | `ctest -R "core_unit_tests\|os_integration_tests\|core_e2e"` | 3/3 PASS |
| 11 | 10,000-call latency, 4,300-vector parity | S5 p50 0.0105 ms / mean 0.0124 ms; C10 p50 0.0137 / 0.0168 ms; combined 0.0106 / 0.0132 ms; parity 4300/4300 for all |
