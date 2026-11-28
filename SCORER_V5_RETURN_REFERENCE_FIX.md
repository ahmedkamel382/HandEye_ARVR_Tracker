# Scorer v5 — narrow return-reference consistency fix (28 Nov 2026)

Fix pass 5. Output scorer_version = 4.0, as requested by Engineer 4.

Responding to Engineer 4's two edge cases in `e2_return_edge_cases.json`. No scorer redesign, no protocol/DSP/threshold/verdict change.

## Commit and blob identity
| Item | Value |
|---|---|
| Branch | `engineer2/dsp-report-and-preview-overlays` |
| Fix commit (full 40-char SHA) | `3cb4716527b331d9b09b09dd5a49f0b0917e4b7e` |
| Previous commit used for "before" test (full SHA) | `b4685b2c797b7023d5d4dbdc5da0732bf2377823` |
| Git blob SHA of `dsp_filter/evaluation/check_protocol_readiness_exact.py` at fix commit | `2c18e957f7a62f6262e832ec7d3fce93dca4cfba` |

Local and origin refs matched at `3cb4716` before this documentation update; no push was performed for this finalization (pending approval).

## Failing-before / passing-after (temp worktree at the previous commit)
Both new regressions were run against the OLD scorer in an isolated worktree at `b4685b2` and against the fixed scorer at `3cb4716`:
- BEFORE: `EDGE1 ... FAIL`, `EDGE2 ... FAIL`, `OVERALL: FAIL`, exit **1** (old scorer allowed a return PASS after wrong-direction outward).
- AFTER: `EDGE1 ... PASS`, `EDGE2 ... PASS`, `OVERALL: PASS`, exit **0**.
Actual captured output: `C:\Users\Doctor Laptop\Downloads\SCORER_V5_FOCUSED_TEST_OUTPUT.txt`.

## Fix
- Replaced the boolean `right_reference_established` with an actual `right_reference` object, assigned to the accepted RIGHT arrival window **only after** the outward leg passes direction and crossing validation (and `ref = arr`).
- Wrong-direction outward movement can no longer establish the RIGHT reference; the return leg is classified INCONCLUSIVE "return leg not independently established: no qualifying RIGHT reference".
- Outward early exits (no arrival / missing crossings) leave `right_reference = None`; return analysis cannot reuse the LEFT baseline (the 4.950 s departure artifact is eliminated).
- `scorer_version` updated to **4.0** in all report dicts.
- Missing required regression fixtures now raise a RuntimeError instead of being silently skipped.

## New regressions (failing-before / passing-after)
- `v5 edge1`: synthetic wrong-direction outward with a stable arrival → return INCONCLUSIVE, reference not established.
- `v5 edge2`: synthetic outward missing-crossings early exit → return INCONCLUSIVE, no 4.95 s LEFT-baseline departure reuse.
- Existing B test now requires the RUN_03_THIRD fixture (explicit failure if absent).

## Actual results (exit codes)
- `--tests`: P1, P2, P6, P3, P4, A, B, v5 edge1, v5 edge2, C → `ALL V5 REGRESSION TESTS PASSED`, exit **0**.
- `--self-test`: `SELF-TEST run 10: PASS`, exit **0**.
- Historical verdicts unchanged: run 06-09 FAIL, run 10 PASS (baseline slope 0.00122968, brackets [495.0986, 656.1693]/[640.5350, 799.9113] ms, 0.0887 ms margin), RUN_02_SECOND INCONCLUSIVE, RUN_03_THIRD INCONCLUSIVE with explicit return reason.
- Re-scored Engineer 4's three confirmation recordings (all remain INCONCLUSIVE; no verdict changed):
  - `RUN_01_BEST` (orig `E2D_UNSCORED_20261125_02`): outward PASS, return INCONCLUSIVE — "no qualifying arrival window" (returned short).
  - `RUN_02_SECOND` (orig `E2D_UNSCORED_20261125_06`): outward PASS, return INCONCLUSIVE — duration bracket [0.6562, 0.8169] s straddles the 800 ms limit.
  - `RUN_03_THIRD` (orig `E2D_UNSCORED_20261125_03`): outward INCONCLUSIVE — "no qualifying arrival window"; return INCONCLUSIVE — "return leg not independently established: no qualifying RIGHT reference" (no reused LEFT departure).

## H2
Candidate `first-full-working-demo @ f29b3e5`, Debug, SHA `1AA31B9D…` accepted for local runtime qualification; scored authorization still pending Engineer 4's H1 qualification. No new executable, launcher change, scored trial, or real mouse.
