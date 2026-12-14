# Engineer 4 — Prospective FAST Hand Responsiveness Protocol V2 (Candidate Draft 02 — Reconciled With Revision 02 & Contract v1.1 §8.2 Option B)

- **Document ID:** `E4_PROSPECTIVE_FAST_HAND_V2_PROTOCOL_CANDIDATE_02`
- **Status:** `SEPARATELY VERSIONED PROSPECTIVE DRAFT — NOT PUBLISHED AS REVISION 03 — NOT APPROVED FOR FORMAL SCORING`
- **Formal Scoring Authorization:** `formal_scoring_authorized = false` (`scored_responsiveness_authorized = false`)
- **Frozen Baselines Preserved Unchanged:**
  - Frozen Protocol Revision 02 (`FAST_HAND_RESPONSIVENESS_PROTOCOL_V2_DRAFT.md`, `22,843` B)
  - Frozen Scorer (`score_fast_responsiveness_v2_candidate.py`, `32,684` B)
  - Frozen Contract v1.1 (`E1_TIMING_INSTRUMENTATION_CONTRACT_V1_1_FINAL.md`, `42,358` B)
  - Preserved Historical Draft 01 (`E4_FAST_V2_PROSPECTIVE_PROTOCOL_AND_ANALYSIS_01.zip`, `3a77ae54...`) remains unchanged on disk.
- **Unadopted Prospective Lifecycle Dependency:** `v1.1-A1-E4-Candidate04` (`E4_B4B_EXTERNAL_CANDIDATE_04.zip`) — **PROPOSED / UNADOPTED** pending Karim (Engineer 1) and Ahmed concurrence.
- **Trial Discipline:** **No Trial 10**; `process-all` remains **UNSIGNED**; historical FAST V1 inconclusive trials and unscored benchmarks never constitute formal FAST V2 qualification.

---

## 1. Corrections Applied Over Prospective Draft 01 (Parts 6 & 7)

1. **Contract v1.1 Section 8.2 Decision #6 Option B Reconciled (No Longer Described as Unresolved):**
   - Section 8.2 of `E1_TIMING_INSTRUMENTATION_CONTRACT_V1_1_FINAL.md` records **unanimous prospective acceptance across Engineers 1, 2, 3, and 4** of **Decision #6 Option B** with all five exact criteria:
     1. Primary replay eligibility gate: **strictly `< 1e-12`** per axis (`x` and `y`) — **NOT `<= 1e-12`**.
     2. **`0`** DSP status mismatches.
     3. **Full-precision** error reporting retained (`max_abs_err_x`, `max_abs_err_y`).
     4. **Separate non-blocking exact-zero (`== 0.0`)** bit-equality diagnostic reported.
     5. **Non-finite values (`NaN` / `±Inf`)** remain strictly invalid.
2. **Exact Non-Interpolated Frozen Revision 02 Methodology Restored Explicitly:**
   - Frozen Revision 02 and its frozen scorer (`score_fast_responsiveness_v2_candidate.py`) are the **sole authoritative scoring specification**.
   - Any standalone helper script (`physical_measurement_analyzer_v2.py`) is strictly a **limited descriptive diagnostic** and NEVER substitutes for or competes with the frozen scorer.
   - Revision 02 explicitly requires:
     - **Strictly chronological sample-time crossing brackets** (`[t_{i-1}, t_i]`) — **NO linear interpolation**.
     - **Movement duration uncertainty interval wholly inside `[150, 800] ms`** inclusive, spanning **`>= 3` observed transition intervals**.
     - **Upper delay uncertainty bound `<= 200 ms`** for PASS on both 50% and 90% crossings.
     - **Separate raw and filtered bracketed settling entry and continuous dwell (`>= 500 ms`)** with **`<= 250 ms`** settling lag limit.
     - **First chronological departure** (`3` consecutive eligible rows beyond `max(0.03, 6 * ref_SD)`) and **first qualifying arrival** (never caller-chosen post-hoc arrival windows).
     - **Verified cue association** (`<= 100 ms` cue bracket width, `>= 0.5 s` MOVE->STOP, `[MOVE_upper, STOP_upper + 0.8 s]` association) and **common readiness epoch**.
     - **Strict frame ID and timestamp continuity** (`max_gap <= 100 ms`, boundary distance `<= 100 ms`).
     - **Mandatory recorded eligibility evidence** on every evaluated row (`42` landmarks, fresh `Tracked` in & out, Neutral `0`, `published`, `Filtered`, `generation == 1`, `0` resets, finite unsaturated `0 < x, y < 1`) — missing eligibility fields NEVER default to `True`.
     - **Original-order full-precision replay** evaluated against Decision #6 Option B (`< 1e-12` strict per axis, `0` status mismatches).
     - **Fixed 3-recording budget** (`LEFT [3, 5) s` in `[3, 20) s`, `RIGHT [20, 22) s` in `[20, 55) s`, `>= 25` samples, `pop_SD <= 0.010`, `span <= 0.030`, `|OLS slope| <= 0.005/s`, `|b - a| >= 0.15`, `|ΔY| <= 0.05`, `>= 2` qualified segments per direction else `INCONCLUSIVE`, all failed/aborted attempts preserved intact, zero stitching, zero cherry-picking, zero unauthorized retakes).

---

## 2. Explicit Comparison Table: Frozen Revision 02 vs Prospective Candidate 02

| Requirement | Frozen Revision 02 Baseline | Prospective Candidate 02 | Governance Status |
|---|---|---|---|
| Crossing, duration `[150,800] ms` (`>= 3` intervals), lag upper `<= 200 ms`, settling `<= 250 ms` (`>= 500 ms` dwell), chronology, cue mapping, first-arrival, continuity, eligibility, fixed 3-recording budget | Frozen in `r02/FAST_HAND_RESPONSIVENESS_PROTOCOL_V2_DRAFT.md` & `r02/score_fast_responsiveness_v2_candidate.py` | **Preserved unchanged; frozen scorer remains sole scoring authority** | Frozen baseline untouched |
| Replay tolerance (Decision #6) | Open decision A vs B in Revision 02 | **Reconciled to unanimously accepted Contract v1.1 §8.2 Option B** (`< 1e-12` strict per axis, 0 status mismatches, full-precision reporting, separate non-blocking `== 0.0` diagnostic, non-finite invalid) | Unanimously accepted prospectively in Contract v1.1 §8.2; Rev 03 remains unpublished |
| External lifecycle chronology dependency | Frozen Contract v1.1 | References `v1.1-A1-E4-Candidate04` as **unadopted prospective dependency** | Pending E1 Karim & Ahmed |
| Formal scoring enablement | `formal_scoring_authorized = false` | **`formal_scoring_authorized = false`** | Locked disabled; No Trial 10 |
