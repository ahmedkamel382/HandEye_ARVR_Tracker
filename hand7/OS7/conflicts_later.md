# hand7 / OS7 - conflicts with Engineer 5 branches (recorded only, not resolved here)

This file **only records** which files conflict when `local/os7-final` is merged with the two
Engineer 5 branches. Nothing is resolved or merged on this branch. Resolving them is deferred to
whoever integrates the branches later (with Haitham and Ahmed).

How the lists below were obtained (no working tree or branch was modified):

```
git merge-tree --write-tree --name-only local/os7-final origin/engineer5/joint-gaze-calibration
git merge-tree --write-tree --name-only local/os7-final origin/engineer5/tester-input-validation
```

(The command was run at `local/os7-final` commit `c58dbf0`, the last code/docs commit before this
file was added; adding `hand7/OS7/FINAL.md` and this file cannot add conflicts.)

## 1. `origin/engineer5/joint-gaze-calibration`

- Tip: `4e8bed5835e0fded99521e6d4155f321bd89d8c3` ("fix(os_integration): convert settings saved before the gaze Y-sign fix")
- Merge-base with `local/os7-final`: `eb6f3a7f6140e8d17eb73a73ba2f6701b2cd56ec`
- Conflicting files (6):

| # | File | Why the sides collide (recorded, not resolved) |
| ---: | --- | --- |
| 1 | `core_engine/os_integration/README.md` | both sides rewrite the settings/migration and feature sections; this branch documents settings v3 and the 7-class default |
| 2 | `core_engine/os_integration/include/os_integration/settings.hpp` | both sides edit the settings version comment/constant area (their v2 migration flags vs `kSettingsVersion = 3` and hand7 settings declarations) |
| 3 | `core_engine/os_integration/src/settings.cpp` | both sides edit the settings loader/migration and validation (gaze Y-sign migration from pre-v2 files vs v2 -> v3 silent migration and new `[gestures]`/`[hand7]` keys) |
| 4 | `core_engine/os_integration/tester/tester_engine.py` | both sides edit tester engine settings handling / migration and hand model wiring |
| 5 | `core_engine/os_integration/tester/tests/test_tester.py` | both sides add/modify tests around settings migration, defaults and the tester engine |
| 6 | `core_engine/os_integration/tests/test_os_integration.cpp` | both sides add tests near the settings/defaults tests (their gaze-migration tests vs the hand7/settings-v3 tests) |

Auto-merged without conflict (for information): `core_engine/os_integration/app/tray_app.cpp`,
`core_engine/os_integration/tester/tester_app.py` and the remaining changed files.

## 2. `origin/engineer5/tester-input-validation`

- Tip: `b75e8aa049d8af8230d849b7b43ba66f856e4405` ("fix(tester): reject invalid landmarks like core_engine's bridge (team #6, #4 tester side)")
- Merge-base with `local/os7-final`: `c61655f523f5ef3ba77efca1e16be0852512abe2`
- Conflicting files (3):

| # | File | Why the sides collide (recorded, not resolved) |
| ---: | --- | --- |
| 1 | `core_engine/os_integration/README.md` | both sides rewrite the tester/settings sections; this branch documents the 7-class default and the updated test counts |
| 2 | `core_engine/os_integration/tester/tester_engine.py` | both sides edit the tester engine: their branch is the older pre-`pack_face` validation shape, this branch carries the bridge-aligned validation plus `use_hand7` / C10 default and 7-class labels |
| 3 | `core_engine/os_integration/tester/tests/test_tester.py` | both sides change the same fake hand/controller tests: this branch sends the 7-class wire fist `102` and opts into `three_class` only for the dormant toggle-pause path |

Auto-merged without conflict (for information): `core_engine/os_integration/tester/tester_app.py`
and the remaining changed files.

## 3. Earlier trial-merge worktrees (historical context, NOT part of this branch)

Before this consolidation, trial merges of the PR A baseline were resolved on detached temp
worktrees to understand the conflicts. They are **not** merged into `local/os7-final`, not on any
branch, and were not used to produce this branch:

- `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_mrg_joint` (detached `12b3df6`):
  trial merge of PR A with `origin/engineer5/joint-gaze-calibration`; 6 conflicting files, same
  list as section 1.
- `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7_mrg_tiv` (detached `cd6a994`):
  trial merge of PR A with `origin/engineer5/tester-input-validation`; 3 conflicting files, same
  list as section 2.

Those trial resolutions were never verified against this final branch; treat the lists above as
the current conflict set for `local/os7-final`. No resolution is proposed or applied here.
