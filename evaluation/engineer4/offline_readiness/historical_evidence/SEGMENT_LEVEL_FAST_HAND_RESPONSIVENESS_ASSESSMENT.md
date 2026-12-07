# Segment-Level FAST Hand Responsiveness — Feasibility, Scientific Validity & Supplementary Exploratory Assessment

- **Assessment Date:** `2026-11-30` (`+02:00`)
- **Author Role:** Engineer 4 (DSP Filtering & Experimental Evaluation)
- **Mode:** Strictly Read-Only Feasibility & Supplementary Exploratory Analysis
- **Authorization Gate:** `scored_responsiveness_authorized = false` (unchanged; no new recording or Trial 10 launched)
- **Locked Scorer Integrity Verified:** [score_fast_responsiveness.py](./verifiers/score_fast_responsiveness.py) — SHA-256 `6080CBB865683AE0ACA58CDF4A718E5AB58FCB8BB6164F827E76EB51C98BF273` (**UNCHANGED**, invoked read-only for mathematical replay and single-leg metric functions only; never bypassed or modified)
- **Supporting Machine-Readable Dataset:** [segment_fast_responsiveness_analysis.json](./segment_fast_responsiveness_analysis.json) (`analyzer script` *(preserved local archive)*)
- **Unmodified Production & Campaign Assets Confirmed Intact:**
  - Pinned verified Release executable: `core_engine.exe` SHA-256 `3E867D5279003743B297C6BC607ABAA4DCFE0350CA3DE05D8C3282A44D38C0B2` (official `first-full-working-demo @ 56cb628aadcec0be99b4f281e4b356296a910545`, tree `0f6105bc8be0d23f59c20920a67bfa2bc858722b`)
  - Hand DSP parameters: `min_cutoff = 1.2`, `beta = 4.0`, `d_cutoff = 1.0`, `reset_gap = 0.25 s`, `min_dt = 1e-6 s`
  - Hand gesture model: `gesture_model.dll` SHA-256 `457C3BE8…` (Treelite native, PR #7 `candidate_models_v2`)
  - Experiment 6A offline preparation & Engineer 3 gaze stability handover (`E4_TO_E3_GAZE_STABILITY_INVESTIGATION_HANDOVER.md` `424D47AA…` & ZIP `631ED76B…`) preserved completely untouched.

---

## Executive Verdict

**Question:** Do the existing H1 and FAST Trials 1–9 recordings collectively provide scientifically defensible **supplementary** DSP responsiveness evidence without running additional physical trials?

**Answer:** **YES — strictly as supplementary exploratory segment-level evidence, NOT as a retroactive formal complete-trial `PASS`.**

1. **Exhaustive 10-Trial / 20-Leg Audit (Zero Cherry-Picking):**
   - Across all **10** existing FAST hand recordings (**20** directional movement legs total):
     - **Historical Debug Cohort (`Trials 1–4`, 8 legs, older Debug EXE `3A3F0547…`, commit `6354a143`):** **`0` independently qualified segments** (confirmed even after diagnosing and safely bypassing a Python 3.13 `NaN`-in-`Held` crash in `check_protocol_readiness_exact.py` on Trials 3 & 4).
     - **Verified Release `640×480` Cohort (`H1` + `Trials 5–9`, 12 legs, Release EXE `3E867D52…`, `6,638` frames total, `100.0%` valid Neutral, `0` Held/Lost, `0` gaps `> 100 ms`, `0.0` bit-exact 1 Euro replay on every recording):**
       - **Tier A — `5` V5-Certified Independently Qualified Segments:** **`H1 Leg 1 (L→R)`**, **`H1 Leg 2 (R→L)`**, **`Trial 6 Leg 2 (R→L)`**, **`Trial 7 Leg 2 (R→L)`**, and **`Trial 9 Leg 1 (L→R)`** — every one received `verdict == "PASS"` directly from the unmodified Engineer 2 V5 readiness scorer (`check_protocol_readiness_exact.py`). They cover **both movement directions** (`2× LEFT_TO_RIGHT`, `3× RIGHT_TO_LEFT`), including **both directions strictly within the scored trials** (`Trial 9 L1` `L→R`, `Trial 6 L2` & `Trial 7 L2` `R→L`).
       - **Tier B — `1` Additional Non-V5-Reached Segment Candidate (`Trial 8 Leg 2, R→L`):** Unmodified V5 exited early on Trial 8's `[3, 5)` LEFT baseline (`slope = 0.007365/s > 0.005/s`) and never reached Leg 2. In our exhaustive 20-leg audit, Trial 8 Leg 2 physically satisfies every single-leg input criterion under both its earliest post-Leg-1 RIGHT hold (`[17.091, 19.044) s`) and its immediate pre-departure RIGHT hold (`[27.0, 29.0) s`). It is reported separately from Tier A for total transparency and anti-cherry-picking completeness.
2. **Supplementary Exploratory DSP Responsiveness Performance (`5/5` Tier A + `1/1` Tier B `PASS`):**
   - Analyzed strictly within each segment's **original recording and uninterrupted filter history** (zero splicing, zero artificial filter transitions):
     - **50% Crossing Added Delay Upper Bound:** `94.36 – 111.22 ms` across all 5 Tier-A segments (`97.75 ms` Tier B) — well below the **`≤ 200 ms`** protocol acceptance limit.
     - **90% Crossing Added Delay Upper Bound:** `95.47 – 96.75 ms` across all 5 Tier-A segments (`93.87 ms` / `45.56 ms` Tier B) — well below **`≤ 200 ms`**.
     - **Settling Time Added Delay Upper Bound (`5%` band, `0.5 s` dwell):** `93.85 – 111.45 ms` across all 5 Tier-A segments (`97.68 ms` Tier B) — well below **`≤ 250 ms`**.
     - **Overshoot Reduction:** Filtered overshoot was strictly **lower than raw overshoot** on **`5/5` Tier-A** (and `1/1` Tier-B) segments (`raw 0.00303–0.03351 → filtered 0.00257–0.02945`).
     - **Monotonicity:** **`0` recrossings** across raw and filtered `10%`, `50%`, and `90%` thresholds on all segments.
     - **1-Frame Lag Floor:** Every segment's lower added-delay bound was `0.00 ms` (or `-45.56 ms` under Trial 8 Ref B), and upper bounds of `~94–111 ms` are governed primarily by the `~20 Hz` (`~48–50 ms`) sampling bracket width (`2 × Δt`) rather than excessive DSP phase lag.
3. **Strict Preserved Distinction:**
   - **Zero complete-trial scored FAST hand `PASS` exists under v1.** All original `FAIL` and `INCONCLUSIVE_INPUT_NOT_QUALIFIED` trial verdicts are preserved permanently unchanged.
   - `score_fast_responsiveness.py` legitimately blocks single-segment scoring (`v5['verdict'] == 'PASS'` gate at line 415) under the approved complete-trial v1 protocol (`RESPONSIVENESS_PROTOCOL.md`). Any formal future segment-level acceptance rule requires team approval (proposed as v2 in Section 4).

---

## 1. Original Complete-Trial Qualification Verdicts (Preserved Unchanged)

No historical verdict is altered or re-labeled. Every existing FAST hand recording is accounted for below:

| # | Trial / Session | Cohort & Executable SHA-256 | Frames / Cadence / Max Gap | Held / Lost | 1 Euro `(1.2, 4.0, 1.0)` Replay Max Err | Original E2 V5 Complete-Trial Verdict | Original Locked Scorer Verdict | Root Reason Trial Did Not Complete-Pass |
|---|---|---|---|---:|---:|---|---|---|
| 1 | **Trial 1 (Historical)** `Engineer4-HandAudio-fast-2ovbjth5` | Historical Debug `3A3F0547…` (`6354a143`) | `1,100` / `19.96 Hz` / `70.28 ms` | `0 / 0` | `0.0 / 0.0` | `INCONCLUSIVE` | `N/A` (pre-locked) | L1 early leftward departure (`t=5.34 s`), no arrival; L2 `dur [909.3, 1007.7] ms > 800 ms` & `\|ΔY\| = 0.0615 > 0.05` |
| 2 | **Trial 2 (Historical)** `Engineer4-HandAudio-fast-delpnvpr` | Historical Debug `3A3F0547…` (`6354a143`) | `1,055` / `19.15 Hz` / `86.41 ms` | `5 / 0` | `0.0 / 0.0` | `FAIL` | `N/A` (pre-locked) | `[3,5)` baseline `slope = 0.00828/s > 0.005/s`; 4 `Held` frames (`284–287`, `256.3 ms` gap → `ReinitializedAfterGap`); L2 `Held` frame `596` & `\|ΔY\| = 0.0523` |
| 3 | **Trial 3 (Historical)** `Engineer4-HandAudio-fast-uippxoia` | Historical Debug `3A3F0547…` (`6354a143`) | `826` / `14.99 Hz` / `85.78 ms` | `4 / 0` | `0.0 / 0.0` | `FAIL` *(V5 script raised `AttributeError` on `NaN` in `Held`)* | `N/A` (pre-locked) | NaN-safe audit: L1 `\|ΔY\| = 0.0639`, `Held` `[204, 206]`, `dur [125.7, 333.5] ms`; L2 `Held` `[413, 414]`, `max_fresh_gap = 206.8 ms` |
| 4 | **Trial 4 (Historical)** `Engineer4-HandAudio-fast-c_cr_7up` | Historical Debug `3A3F0547…` (`6354a143`) | `1,645` / `29.87 Hz` / `69.98 ms` | `5 / 0` | `0.0 / 0.0` | `FAIL` *(V5 script raised `AttributeError` on `NaN` in `Held`)* | `N/A` (pre-locked) | NaN-safe audit: L1 `\|ΔY\| = 0.0615 > 0.05` (`dur [370.0, 448.1] ms`); L2 5 `Held` `[889–893]`, `\|ΔY\| = 0.1073`, `dur [47.6, 288.7] ms` |
| 5 | **H1 (Unscored Qual)** `main-h1-640x480-unscored-ap6rc50c` | **Release `640×480`** `3E867D52…` | `1,100` / `19.97 Hz` / `69.36 ms` | `0 / 0` | `0.0 / 0.0` | **`PASS`** *(both legs)* | `NOT SCORED` (`unscored qual`) | Unscored input-qualification trial (`scored_responsiveness_authorized = false`); not a prospective scored run |
| 6 | **Trial 5 (Scored)** `main-hand-fast-trial5-scored-640x480-uj9dyrxn` | **Release `640×480`** `3E867D52…` | `1,086` / `19.71 Hz` / `81.37 ms` | `0 / 0` | `0.0 / 0.0` | `FAIL` | `INCONCLUSIVE_INPUT_NOT_QUALIFIED` | `[3,5)` baseline `SD = 0.01426`, `rng = 0.04131`, `slope = 0.02297/s`; L2 `\|ΔY\| = 0.0924 > 0.05` |
| 7 | **Trial 6 (Scored)** `main-hand-fast-trial6-scored-640x480-fr6zilcd` | **Release `640×480`** `3E867D52…` | `1,151` / `20.89 Hz` / `68.49 ms` | `0 / 0` | `0.0 / 0.0` | `INCONCLUSIVE` | `INCONCLUSIVE_INPUT_NOT_QUALIFIED` | L1 `10–90%` duration `[144.24, 239.24] ms` crossed `< 150 ms` lower bound by `5.76 ms` (L2 **`PASS`**) |
| 8 | **Trial 7 (Scored)** `main-hand-fast-trial7-scored-640x480-yfwj4pi0` | **Release `640×480`** `3E867D52…` | `1,107` / `20.09 Hz` / `67.82 ms` | `0 / 0` | `0.0 / 0.0` | `FAIL` | `INCONCLUSIVE_INPUT_NOT_QUALIFIED` | L1 `10–90%` duration `[1,488.39, 1,564.12] ms > 800 ms` (L2 **`PASS`**) |
| 9 | **Trial 8 (Scored)** `main-hand-fast-trial8-scored-640x480-dbagvjte` | **Release `640×480`** `3E867D52…` | `1,095` / `19.86 Hz` / `79.81 ms` | `0 / 0` | `0.0 / 0.0` | `FAIL` | `INCONCLUSIVE_INPUT_NOT_QUALIFIED` | `[3,5)` baseline `slope = 0.007365/s > 0.005/s` (V5 exited before L1/L2) |
| 10 | **Trial 9 (Scored)** `main-hand-fast-trial9-scored-640x480-vr4vphsg` | **Release `640×480`** `3E867D52…` | `1,099` / `19.94 Hz` / `78.57 ms` | `0 / 0` | `0.0 / 0.0` | `FAIL` | `INCONCLUSIVE_INPUT_NOT_QUALIFIED` | L1 **`PASS`**; L2 `10–90%` duration `[897.19, 989.63] ms > 800 ms` by `97.19 ms` |

> **Diagnostic Note on V5 `rc=1` for Historical Trials 3 & 4:** In `check_protocol_readiness_exact.py:134`, `stable()` invokes `statistics.pstdev(xs)` before rejecting windows that contain `Held` rows with `NaN` coordinates, causing Python 3.13 to raise `AttributeError: 'float' object has no attribute 'numerator'`. Re-evaluating Trials 3 & 4 in a separate read-only NaN-safe audit confirmed that **all 4 legs of Trials 3 & 4 genuinely fail input qualification** (Trial 3: `Held` frames inside both legs + `|ΔY| = 0.0639`; Trial 4: L1 `|ΔY| = 0.0615 > 0.05`, L2 5 `Held` frames + `|ΔY| = 0.1073` + duration `[47.6, 288.7] ms`).

---

## 2. Independently Qualified Movement Segments (11-Criterion Verification)

### Eligibility Classification
- **Tier A — Strictly V5-Certified Independently Qualified Release `640×480` Segments (`5` segments):** Passed every single-leg input gate directly inside the unmodified Engineer 2 V5 scorer (`v5_leg_verdict == "PASS"`), with a V5-established starting reference window, identical verified Release executable `3E867D52…`, `640×480 YUY2`, and `(1.2, 4.0, 1.0)` Hand DSP.
- **Tier B — Non-V5-Reached Release `640×480` Segment Candidate (`1` segment — Trial 8 Leg 2):** Unmodified V5 never inspected Leg 2 because `[3, 5)` LEFT baseline failed `slope = 0.007365/s`. Included in its own explicitly separated tier so no qualifying segment is hidden.
- **Disqualified Legs (`14` legs across all 10 trials):** All 8 legs of Historical Trials 1–4 + 6 legs of Release Trials 5–9 (`T5 L1`, `T5 L2`, `T6 L1`, `T7 L1`, `T8 L1`, `T9 L2`).

### Complete 11-Criterion Audit Matrix (All 5 Tier-A + 1 Tier-B Segments)

| Criterion | Protocol Requirement | **H1 L1** (`L→R`, Unscored) | **H1 L2** (`R→L`, Unscored) | **Trial 6 L2** (`R→L`, Scored) | **Trial 7 L2** (`R→L`, Scored) | **Trial 9 L1** (`L→R`, Scored) | **Tier B: Trial 8 L2** (`R→L`, Scored, Non-V5-Reached) |
|---|---|---|---|---|---|---|---|
| **1. Initial Stationary Stability** | `n≥25`, `SD≤0.010`, `rng≤0.030`, `\|slope\|≤0.005/s` | **PASS** `[3.023,4.977)` `n=40`, `SD=0.00154`, `rng=0.00492`, `slp=0.00024` | **PASS** `[15.201,17.199)` `n=41`, `SD=0.00459`, `rng=0.02203`, `slp=0.00463` | **PASS** `[16.163,18.115)` `n=40`, `SD=0.00352`, `rng=0.01247`, `slp=0.00496` | **PASS** `[18.680,20.679)` `n=41`, `SD=0.00353`, `rng=0.01437`, `slp=0.00454` | **PASS** `[3.037,4.987)` `n=40`, `SD=0.00242`, `rng=0.01526`, `slp=0.00056` | **PASS*** `[17.091,19.044)` `n=40`, `SD=0.00318`, `rng=0.01173`, `slp=0.00479` *(pre-dep `[27,29)`: `SD=0.00159`, `slp=0.00074`)* |
| **2. Movement Amplitude** | `\|ΔX\| ≥ 0.15` | **PASS** `0.39487` | **PASS** `0.44664` | **PASS** `0.35662` | **PASS** `0.35854` | **PASS** `0.27932` | **PASS** `0.27893` *(Ref B: `0.29836`)* |
| **3. Vertical Displacement** | `\|ΔY\| ≤ 0.05` | **PASS** `0.01084` | **PASS** `0.00591` | **PASS** `0.00966` | **PASS** `0.03453` | **PASS** `0.04877` | **PASS** `0.01669` *(Ref B: `0.02903`)* |
| **4. Duration Uncertainty (`10–90%`)** | Bracket inside `[150, 800] ms`, `≥ 3` intervals | **PASS** `[301.70, 400.89] ms` (`8` int) | **PASS** `[350.70, 445.64] ms` (`9` int) | **PASS** `[449.07, 546.81] ms` (`11` int) | **PASS** `[305.81, 400.12] ms` (`8` int) | **PASS** `[655.36, 749.93] ms` (`15` int) | **PASS** `[562.17, 651.47] ms` (`13` int) |
| **5. Arrival Stability** | `n≥25`, `SD≤0.010`, `rng≤0.030`, `\|slope\|≤0.005/s` | **PASS** `[15.201,17.199)` `n=41`, `SD=0.00459`, `rng=0.02203`, `slp=0.00463` | **PASS** `[29.425,31.376)` `n=40`, `SD=0.00334`, `rng=0.01222`, `slp=0.00354` | **PASS** `[30.451,32.403)` `n=40`, `SD=0.00305`, `rng=0.01071`, `slp=0.00473` | **PASS** `[29.304,31.257)` `n=40`, `SD=0.00416`, `rng=0.02140`, `slp=0.00487` | **PASS** `[16.411,18.379)` `n=40`, `SD=0.00412`, `rng=0.02023`, `slp=0.00481` | **PASS** `[29.715,31.669)` `n=40`, `SD=0.00359`, `rng=0.02196`, `slp=0.00350` |
| **6. Continuous Tracking & Neutral** | `100%` `Tracked`, `42` lmks, `State 0`, `0` Held/Lost | **PASS** `1,100/1,100`, `0` intr | **PASS** `1,100/1,100`, `0` intr | **PASS** `1,151/1,151`, `0` intr | **PASS** `1,107/1,107`, `0` intr | **PASS** `1,099/1,099`, `0` intr | **PASS** `1,095/1,095`, `0` intr |
| **7. Camera Cadence** | `640×480 YUY2`, `0` gaps `> 100 ms` | **PASS** `19.97 Hz`, leg max `67.31 ms` | **PASS** `19.97 Hz`, leg max `67.86 ms` | **PASS** `20.89 Hz`, leg max `67.61 ms` | **PASS** `20.09 Hz`, leg max `67.71 ms` | **PASS** `19.94 Hz`, leg max `69.06 ms` | **PASS** `19.86 Hz`, session max `79.81 ms` |
| **8. Timestamp Integrity** | Strictly increasing `dsp_timestamp_seconds` & `frame_id` | **PASS** (`0` id_gaps) | **PASS** (`0` id_gaps) | **PASS** (`0` id_gaps) | **PASS** (`0` id_gaps) | **PASS** (`1` cold-start stale frame before t=0) | **PASS** (`0` id_gaps) |
| **9. Recorder Integrity** | `COMPLETE`, `v2`, `overflow=0`, `cfg_chg=0`, `100%` stored | **PASS** `1,100/1,100` | **PASS** `1,100/1,100` | **PASS** `1,151/1,151` | **PASS** `1,107/1,107` | **PASS** `1,099/1,099` | **PASS** `1,095/1,095` |
| **10. DSP Init & Preceding History** | Frame 0 `Initialized == raw`, uninterrupted `Filtered` history, `0.0` replay | **PASS** `~14.3 s` uninterrupted `Filtered`; `0.0` replay | **PASS** `~28.8 s` uninterrupted (`>11 s` steady RIGHT); `0.0` replay | **PASS** `~28.8 s` uninterrupted (`>10 s` steady RIGHT); `0.0` replay | **PASS** `~28.9 s` uninterrupted (`>8 s` steady RIGHT); `0.0` replay | **PASS** `~15.6 s` uninterrupted `Filtered`; `0.0` replay | **PASS** `~29.1 s` uninterrupted (`>10 s` steady RIGHT); `0.0` replay |
| **11. Provenance (EXE, Model, DSP)** | Release `3E867D52…`, `gesture_model.dll` `457C3BE8…`, Hand `(1.2,4,1)`, `--os log` | **PASS** Exact match | **PASS** Exact match | **PASS** Exact match | **PASS** Exact match | **PASS** Exact match | **PASS** Exact match |

### Scientific Validity Check on Preceding Filter History (Why No Splicing or Filter Contamination Exists)
- Every segment was analyzed **strictly inside its own original recording** from `frame_id = 0` (`status = Initialized`, `filtered == raw`) through the end of the arrival dwell window, with **`0` `Held`**, **`0` `Lost`**, **`0` resets**, **`0` `ReinitializedAfterGap`**, and **`0.0` maximum floating-point replay error** against an independent `(1.2, 4.0, 1.0)` 1 Euro Filter implementation.
- **Important Methodological Caveat for `Trial 6 Leg 2` and `Trial 7 Leg 2`:** Although Leg 1 failed its speed bracket (`144.24–239.24 ms` in Trial 6; `1,488.39–1,564.12 ms` in Trial 7), Leg 1 did reach a **V5-qualified 2-second stationary RIGHT arrival window** (`t = 16.16–18.12 s` in Trial 6; `t = 18.68–20.68 s` in Trial 7), and the hand then remained continuously tracked and stationary on the RIGHT target for **8 to 10+ seconds** before Leg 2 departed near `t = 28.8 s`. Because the 1 Euro Filter at stationary rest (`min_cutoff = 1.2 Hz`, `d_cutoff = 1.0 Hz`) has a time constant of `τ = 1 / (2π · 1.2) ≈ 0.133 s` (`~75` time constants elapsed over `10 s`!), any transient filter state from Leg 1's speed had decayed by more than `e^{-75}` (`< 10^{-32}`) — far below IEEE-754 double precision — well before Leg 2 began. Thus Leg 2's DSP filter history is mathematically clean and physically uncontaminated.

---

## 3. Supplementary Exploratory Segment-Level DSP Responsiveness Results

Computed read-only via `score_fast_responsiveness.score_leg()` inside each segment's original recording and timestamp history. Protocol acceptance targets: **50% crossing added delay upper bound `≤ 200 ms`**, **90% crossing added delay upper bound `≤ 200 ms`**, **settling added delay upper bound `≤ 250 ms`** (`5%` amplitude band, `0.5 s` dwell).

### Summary Metrics Table (All 5 Tier-A V5-Certified Segments + 1 Tier-B Candidate)

| Tier | Segment | Dir | Raw `10–90%` Duration (ms) | `50%` Added Delay `[lo, hi]` (ms) | `90%` Added Delay `[lo, hi]` (ms) | Settling Band (`5%`) & Delay `[lo, hi]` (ms) | Overshoot `Raw → Flt` | Fidelity `X RMS` / `2D RMS` / `Max Disp` | Endpoint Mean `dx` / `dy` | Recrossings | Exploratory Verdict |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **A** | **H1 L1** *(Unscored)* | `L→R` | `[301.70, 400.89]` | `[0.00, 97.21]` (**PASS**) | `[0.00, 96.35]` (**PASS**) | `±0.01974`: `[0.00, 93.85]` (**PASS**) | `0.03351 → 0.02945` | `0.02569` / `0.02799` / `0.03311` | `+0.00106` / `-0.00092` | `0` | **EXPLORATORY PASS** |
| **A** | **H1 L2** *(Unscored)* | `R→L` | `[350.70, 445.64]` | `[0.00, 94.36]` (**PASS**) | `[0.00, 96.05]` (**PASS**) | `±0.02233`: `[0.00, 97.44]` (**PASS**) | `0.00644 → 0.00440` | `0.02647` / `0.02925` / `0.06234` | `+0.00073` / `-0.00000` | `0` | **EXPLORATORY PASS** |
| **A** | **Trial 6 L2** *(Scored)* | `R→L` | `[449.07, 546.81]` | `[0.00, 95.31]` (**PASS**) | `[0.00, 95.70]` (**PASS**) | `±0.01783`: `[0.00, 95.98]` (**PASS**) | `0.02254 → 0.01937` | `0.02019` / `0.02144` / `0.03311` | `-0.00066` / `-0.00005` | `0` | **EXPLORATORY PASS** |
| **A** | **Trial 7 L2** *(Scored)* | `R→L` | `[305.81, 400.12]` | `[0.00, 111.22]` (**PASS**) | `[0.00, 95.47]` (**PASS**) | `±0.01793`: `[0.00, 95.18]` (**PASS**) | `0.00972 → 0.00655` | `0.02437` / `0.02490` / `0.03653` | `+0.00033` / `-0.00121` | `0` | **EXPLORATORY PASS** |
| **A** | **Trial 9 L1** *(Scored)* | `L→R` | `[655.36, 749.93]` | `[0.00, 94.84]` (**PASS**) | `[0.00, 96.75]` (**PASS**) | `±0.01397`: `[0.00, 111.45]` (**PASS**) | `0.00303 → 0.00257` | `0.01509` / `0.01590` / `0.02150` | `-0.00123` / `+0.00082` | `0` | **EXPLORATORY PASS** |
| **B** | **Trial 8 L2** *(Scored, Ref A)* | `R→L` | `[562.17, 651.47]` | `[0.00, 97.75]` (**PASS**) | `[0.00, 93.87]` (**PASS**) | `±0.01395`: `[0.00, 97.68]` (**PASS**) | `0.00535 → 0.00346` | `0.01706` / `0.01759` / `0.02490` | — | `0` | **EXPLORATORY PASS** |
| **B** | **Trial 8 L2** *(Scored, Ref B)* | `R→L` | `[562.17, 651.47]` | `[0.00, 97.75]` (**PASS**) | `[-45.56, 45.56]` (**PASS**) | `±0.01492`: `[0.00, 97.68]` (**PASS**) | `0.00535 → 0.00346` | `0.01746` / `0.01802` / `0.02490` | — | `0` | **EXPLORATORY PASS** |

### Raw-versus-Filtered Trajectory Highlights (`10% → 90%` Crossing Profiles)
Full frame-by-frame trajectories for all 5 Tier-A segments are archived in [segment_fast_responsiveness_analysis.json](./segment_fast_responsiveness_analysis.json). Key physical behavior observed across every segment:

1. **Consistent ~1-Frame (`~48 ms`) Adaptive Lag:** Across speeds ranging from **`~350 ms` (`H1 L1`, `Trial 7 L2`)** up to **`~700 ms` (`Trial 9 L1`)**, the filtered trajectory trails raw progress by exactly **1 sample interval** at the `10%`, `50%`, `90%`, and settling thresholds (`flt_prog_pct` lagging `raw_prog_pct` by `~4%–11%` mid-sweep and closing to `~2%–6%` by `90%`):
   - **H1 L1 (`L→R`, `frames 287–296`, `14.35–14.80 s`):** Raw `7.9% → 54.9% → 91.9% → 102.0%`; Filtered `3.2% → 48.6% → 85.9% → 96.3%` (`dx` peak `-0.0310` at frame 289, settling by `15.20 s`).
   - **H1 L2 (`R→L`, `frames 576–586`, `28.83–29.33 s`):** Raw `5.2% → 52.6% → 91.3% → 92.8%`; Filtered `-0.6% → 46.3% → 88.0% → 90.9%` (notably damped a single-frame raw Y glitch `0.4883` at frame 579 to `0.4530`, accounting for `max_disp_diff = 0.0623`).
   - **Trial 6 L2 (`R→L`, `frames 574–586`, `28.80–29.40 s`):** Raw `5.7% → 54.9% → 90.7% → 95.6%`; Filtered `3.0% → 46.8% → 86.9% → 91.8%` (`dx` peak `+0.0288` at frame 580).
   - **Trial 7 L2 (`R→L`, `frames 583–592`, `28.86–29.30 s`):** Raw `6.9% → 54.9% → 91.5% → 96.7%`; Filtered `4.0% → 45.9% → 86.8% → 92.8%` (`dx` peak `+0.0363` at frame 585).
   - **Trial 9 L1 (`L→R`, `frames 312–328`, `15.61–16.41 s`):** Slower FAST sweep (`~700 ms`): Raw `5.4% → 51.3% → 90.3% → 99.6%`; Filtered `1.3% → 45.6% → 85.8% → 94.2%` (smallest tracking difference `X RMS = 0.01509`, `max disp = 0.02150`, lowest overshoot `0.00257`).
2. **Adaptive Cutoff Working as Designed:** Because `beta = 4.0` scales cutoff frequency proportionally with velocity, faster sweeps (`~350 ms` in H1 L1 & Trial 7 L2) show virtually the **same ~1-frame crossing lag** (`≤ 97–111 ms` bracket upper bound) as slower sweeps (`~700 ms` in Trial 9 L1), while still smoothing high-frequency jitter and reducing endpoint overshoot on every single segment.

---

## 4. Locked Scorer Safeguard & Proposed Future Segment-Level Protocol (v2 — Requires Team Approval)

### Why the Locked Scorer Legitimately Refuses Single-Segment Scoring
- In [score_fast_responsiveness.py](./verifiers/score_fast_responsiveness.py) (line 415), `score_session()` enforces:
  1. `v5['verdict'] == 'PASS'` (requiring `[3, 5)` LEFT baseline + **both** `LEFT_TO_RIGHT` and `RIGHT_TO_LEFT` legs to pass in the *same* 55-second recording per `RESPONSIVENESS_PROTOCOL.md`), and
  2. `baseline['qualified'] == True`.
- This safeguard is scientifically sound under v1 because it prevents post-hoc cherry-picking of lucky individual movements. It must **NOT** be bypassed or edited retroactively.

### Proposed Future Segment-Level Scoring Protocol (`v2 Proposal` — Requires Formal Team Approval Before Any Formal Use)
If the team decides in a future milestone to formally authorize segment-level FAST responsiveness evaluation, a pre-registered v2 protocol should mandate ALL of the following safeguards:
1. **Pre-Declared Eligibility & Zero Cherry-Picking:** Every recording collected under the protocol must be logged; **100%** of segments meeting pre-declared input criteria must be scored (no selective inclusion/exclusion based on DSP output).
2. **Independent Starting Reference Per Leg:** Each leg must be anchored on its own qualified 2-second stationary window (`n ≥ 25`, `SD ≤ 0.010`, `range ≤ 0.030`, `|slope| ≤ 0.005/s`) immediately preceding departure (e.g., `[t_dep − 2.5 s, t_dep − 0.5 s]` or earliest qualified hold with verified pre-departure steadiness), eliminating failure cascades where an early `[3, 5)` baseline drift invalidates an unrelated clean return sweep 24 seconds later.
3. **Intact Uninterrupted Filter History:** No splicing across recordings and no artificial filter resets; `0` `Held`/`Lost`/resets from the start of the pre-segment stationary hold through the end of the arrival dwell window, plus bit-exact `0.0` independent mathematical replay across the entire recording.
4. **Directional Balance & Minimum Replication:** Require at least `N ≥ 2` independently qualified segments in **each** direction (`LEFT_TO_RIGHT` and `RIGHT_TO_LEFT`) on the same pinned Release build and camera mode, with **100%** passing all DSP acceptance thresholds (`50% ≤ 200 ms`, `90% ≤ 200 ms`, settling `≤ 250 ms`).
5. **Non-Retroactive Governance:** Any v2 protocol must be approved and hash-locked before formal v2 scoring; all v1 complete-trial verdicts (`H1`, `Trials 1–9`) remain permanently preserved under v1 as originally scored.

---

## 5. Honest Remaining Limitations

1. **No Complete-Trial Prospective Scored `PASS` Under v1:** None of Scored Trials 5–9 qualified both legs within a single 55-second run (each failed on a distinct human-kinematic input gate, never on DSP behavior).
2. **Sampling Resolution Floor (`~20 Hz`):** At `~48–50 ms` per sample, exact interval bracketing creates an irreducible `~94–111 ms` uncertainty width (`2 × Δt`), meaning true added DSP lag lies between `0 ms` and `~95–111 ms` (consistent with `~1` frame `≈ 48 ms`), not zero.
3. **Unscored vs Scored Provenance Mix:** Two of the five Tier-A segments come from `H1` (`ap6rc50c`), which was run as an unscored qualification trial (`scored_responsiveness_authorized = false`) prior to scored Trials 5–9. Even excluding `H1`, however, the three Tier-A scored-trial segments (`Trial 6 L2`, `Trial 7 L2`, `Trial 9 L1`) still cover **both directions** and pass every metric by a wide margin.
4. **Cross-Leg Caveat in Trials 6 & 7 (and Tier-B Trial 8):** `Trial 6 L2` and `Trial 7 L2` occurred after an outward leg whose speed failed, and `Trial 8 L2` occurred after a `[3, 5)` baseline slope failure; while mathematical filter convergence over `8–10+ s` of stationary hold renders their filter history mathematically clean (`< 10^{-32}` residual transient), they do not constitute v1 complete-trial passes.
5. **Historical Debug Trials 1–4 Excluded:** All 4 historical trials used an older Debug executable (`3A3F0547…`), and none produced a qualified segment.
