# Step 4A (v2 — Clarified Reporting) — Offline Matched-Input Raw vs. Filtered DSP Comparison Report

- **Date:** 2026-12-02
- **Revision Status:** Version 2 reporting clarification (preserves original v1 report `STEP4A_DSP_ON_OFF_COMPARISON_REPORT.md` *(local archive)* `SHA-256: 2B1F8E3E…`, original `step4a_numerical_summary.json` `90453B79…`, original generator `generate_step4a_dsp_comparison.py` `B291E6C5…`, and all four original 300-DPI figures untouched).
- **Pinned Production Builds Referenced:**
  - PR #16 Release `core_engine.exe` (`f986383b…`, tree `fc97f76f…`, SHA-256 `17218765C9079D9EAB86AACD59E617FAF75462817E8438E26CB27473D4B0512D`) for PR #16 gaze & dual-channel sessions.
  - Prior main Release `core_engine.exe` (SHA-256 `3E867D5279003743B297C6BC607ABAA4DCFE0350CA3DE05D8C3282A44D38C0B2`) for H1, Trials 5–9, Exp 6A, and Exp 6B sessions.
- **Locked Production DSP Parameters (Unchanged):**
  - Hand Adaptive 1 Euro Filter: `min_cutoff = 1.2`, `beta = 4.0`, `d_cutoff = 1.0`, `reset_gap = 0.25 s`
  - Gaze Adaptive 1 Euro Filter: `min_cutoff = 0.8`, `beta = 6.0`, `d_cutoff = 1.5`, `reset_gap = 0.25 s`
- **Physical Testing Decision (Finalized):** Existing matched-input `E4REC v2` evidence is sufficient for numerical DSP comparison. No additional physical DSP ON/OFF recording and no optional 20-second runtime `--no-filter` run are executed.
- **Authorization State:** `scored_responsiveness_authorized = false`; webcam OFF; real-mouse OFF.

---

## 1. Methodological Distinction: Offline Matched-Input Analysis vs. Live Runtime `--no-filter`

1. **Offline Matched-Input Raw-vs-Filtered Comparison (What This Report Measures):**
   - All numerical results compare the recorded per-frame raw tracker coordinates (`raw_x, raw_y`) against the live production filtered coordinates (`filtered_x, filtered_y`) captured on the **identical physical `E4REC v2` frames and monotonic timestamps (`dsp_timestamp_seconds`)**, preserving uninterrupted full-session filter state history.
   - This report **does not** represent an actual live runtime `--no-filter` physical recording.
2. **Exact Behavior of Runtime `--no-filter` (`core_engine/src/main.cpp:965, 1000, 1252, 1263`, `freshness_gate.hpp:77–102`):**
   - Runtime `--no-filter` disables `flt.update(x, y, t_sec)` inside `FreshnessGate::fresh()`, while **retaining**:
     - Non-finite coordinate rejection (`!std::isfinite(x) || !std::isfinite(y)` → `lose(flt)`, nothing published),
     - `[0, 1]` boundary clamping (`std::min(1.0, std::max(0.0, ...))`),
     - `Held` cached-point replay across short dropouts (`<= 6` hand frames),
     - `Lost` cache clearing and suppression (nothing published while `Lost`).
   - Consequently, **recorded `raw_x, raw_y` coordinates are NOT claimed to be equivalent to every runtime `--no-filter` OS publication under all tracker states** (particularly during `Held`, `Lost`, non-finite, or out-of-range frames). On valid in-range `Tracked` (`Filtered`/`Initialized`) rows, `FreshnessGate` with `--no-filter` forwards the clamped raw point directly without 1 Euro smoothing.
3. **Why Paired `E4REC v2` Analysis Is Used for Numerical Comparison:**
   - `main.cpp:1000` explicitly rejects `--dsp-record-dir` when `--no-filter` is set, and two separate physical runs never have identical human trajectories. Matched-input comparison on identical `E4REC v2` frames eliminates human trial-to-trial variability.

---

## 2. Evidence Inventory (Strict Verification-Tier Separation)

Every original session verdict and scope boundary is preserved verbatim:

| Evidence Tier | Session ID | Channel / Build | Preserved Original Verdict / Status | Role in Step 4A |
| :--- | :--- | :--- | :--- | :--- |
| **Accepted Unscored Qualification** | `main-h1-640x480-unscored-ap6rc50c` | Hand (`3E867D52…`, 640×480) | **Accepted Unscored Numerical Qualification (`PASS`)** — *not a formally scored responsiveness campaign* | Stationary holds (`Hold 1/2/3`) + L1/L2 responsiveness |
| **Formal Accepted PASS** | `main-hand-loss-recovery-640x480-f7gx5gr8` | Hand (`3E867D52…`, 640×480) | **Formal VERIFIED PASS (Exp 6A)** | Pre-loss stationary + 2 loss/recovery episodes |
| **Formal Accepted PASS** | `main-gaze-loss-recovery-640x480-pcbpjh34` | Gaze (`3E867D52…`, 640×480) | **Formal VERIFIED PASS (Exp 6B)** | Pre-loss stationary (`1.8–5.2 s`) + 2 loss/recovery episodes |
| **Formal Accepted PASS** | `pr16-dual-channel-indep-640x480-auto-v3-r9u1omlo` | Dual (`17218765…`, 640×480) | **Formal VERIFIED PASS (Exp 7 v3)** | Dual-channel independence reference (no simultaneous paired `E4REC v2` replay) |
| **Supplementary Exploratory Only** | `main-hand-fast-trial6/7/9-scored-640x480-*` | Hand (`3E867D52…`, 640×480) | **Original Complete Trials 5–9: `INCONCLUSIVE_INPUT_NOT_QUALIFIED`** | 5 Tier A V5-certified legs (`H1 L1/L2`, `Trial 6 L2`, `Trial 7 L2`, `Trial 9 L1`); **NOT formal FAST V2 PASS** |
| **Unscored Diagnostic Only** | `pr16-process-all-val-640x480-7zl1teza` | Gaze (`17218765…`, 640×480 `--process-all`) | **Evaluation-Only Pipeline PASS** (*not formal fixation*) | 25 s neutral gaze dispersion |
| **Formal FAIL (Preserved)** | `pr16-gaze-fixation-640x480-auto-procall-unscored-9tfk63o2` | Gaze (`17218765…`, 640×480 `--process-all`) | **Formal FAIL** (`2/6 PASS`, `4/6 FAIL`, `0/6 INCONCLUSIVE`) | Six 2 s fixation windows + diagnostic LEFT→RIGHT transition |
| **Readiness Exception + Separate Diagnostic FAIL (Preserved)** | `pr16-gaze-fixation-640x480-auto-procall-unscored-5ubaq7da` | Gaze (`17218765…`, 640×480 `--process-all`) | **Original `qualify.py:67` readiness exception (`Initialized` at `n=31`)**; separate **anchor-62 diagnostic fixation `FAIL`** (`2/6 PASS`, `4/6 FAIL`) — *NOT a completed formal end-to-end qualification* | Six 2 s fixation windows (anchor `n=62`) + diagnostic LEFT→RIGHT transition |

---

## 3. Uninterrupted Full-Session Mathematical Replay Verification

Independent Python replay of all 9 paired traces from frame 0 through the final frame (no window-level filter re-initialization):
- **Total replayed accepted frames:** **10,067** (`H1`: 1,100; `Trial 6`: 1,151; `Trial 7`: 1,107; `Trial 9`: 1,099; `Exp 6A`: 442; `Exp 6B`: 605; `7zl1teza`: 726; `Att 1`: 1,913; `Att 2`: 1,924).
- **Status mismatches:** **0** across all 9 sessions.
- **Maximum absolute coordinate error:** `<= 3.33e-16` (X) and `<= 4.44e-16` (Y) across all 9 sessions (double-precision machine epsilon).

---

## 4. Stationary Dispersion Comparison (Time-Domain Metrics Only)

Two strictly **time-domain** dispersion metrics are reported on `Filtered` rows (no frequency-domain / PSD analysis was performed, so no frequency-band-specific attenuation claim is made):
1. **Total Window 2D RMS SD (`sqrt(sd_x² + sd_y²)`):** Overall coordinate spread around the window mean across the full window duration.
2. **Successive-Sample 2D Step-Difference RMS (`sqrt(mean((x[i]-x[i-1])² + (y[i]-y[i-1])²))`):** Root-mean-square Euclidean coordinate step between consecutive recorded frames (a time-domain first-difference jitter metric).

*Timing Uncertainty Note:* `dt_med / 2` listed below is a **descriptive** summary of median inter-frame spacing; it is **not a guaranteed measurement bound** under irregular or burst-pair sampling (e.g., MSMF burst-pair delivery or jittered ~20 Hz hand gaps up to `69–95 ms`).

| Window & Preserved Tier | `n` | Raw 2D RMS SD | Filt 2D RMS SD | Total SD Red. | Raw Step-Diff RMS | Filt Step-Diff RMS | Step-Diff Red. | Raw→Filt Range X | Descriptive `dt_med` (`±dt_med/2`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |
| **H1 Hold 1** (Hand, 4–12 s, Unscored Qual) | 160 | 0.004812 | 0.004612 | **+4.17%** | 0.001346 | 0.000516 | **+61.68%** | 0.01345 → 0.01193 | 48.23 ms (±24.11) |
| **H1 Hold 2** (Hand, 18–26 s, Unscored Qual) | 159 | 0.005272 | 0.005055 | **+4.12%** | 0.001077 | 0.000477 | **+55.70%** | 0.01270 → 0.01081 | 48.23 ms (±24.12) |
| **H1 Hold 3** (Hand, 33–45 s, *Unfavorable Total SD*) | 239 | 0.005453 | 0.005510 | **-1.04%** | 0.001567 | 0.000546 | **+65.13%** | 0.02264 → 0.02271 | 48.16 ms (±24.08) |
| **Exp 6A Pre** (Hand, 2–8 s, Formal PASS) | 119 | 0.003086 | 0.003012 | **+2.39%** | 0.000754 | 0.000223 | **+70.50%** | 0.00878 → 0.00818 | 48.21 ms (±24.10) |
| **Exp 6B Pre** (Gaze, 1.8–5.2 s, Formal PASS) | 68 | 0.011354 | 0.009207 | **+18.90%** | 0.007568 | 0.002899 | **+61.69%** | 0.04966 → 0.03460 | 48.21 ms (±24.11) |
| **PR #16 25 s Neutral** (Gaze, Diag Only) | 714 | 0.020629 | 0.018845 | **+8.65%** | 0.004967 | 0.003238 | **+34.81%** | 0.18334 → 0.16542 | 51.45 ms (±25.73) |
| **PR #16 Att 1 Avg** (Gaze, 6×2 s, Formal FAIL) | 6×~60 | 0.008661 | 0.007025 | **+18.93%** | 0.004569 | 0.001808 | **+60.42%** | Mean span **-28.12%** | ~33.3 ms (±16.6) |
| **PR #16 Att 2 Avg** (Gaze, 6×2 s, Diag FAIL; `qualify.py:67` exc.) | 6×~60 | 0.007852 | 0.006141 | **+21.84%** | 0.004224 | 0.001686 | **+59.97%** | Mean span **-28.86%** | ~33.3 ms (±16.6) |

- **Clarified Figure 1 (v2):** [fig1_stationary_jitter_reduction_hand_gaze_v2.png](./figures/fig1_stationary_jitter_reduction_hand_gaze_v2.png) (original v1 `fig1_stationary_jitter_reduction_hand_gaze.png` *(v1 local archive)* preserved untouched).

### Per-Window PR #16 Gaze Fixation Results (Including All Six Unfavorable Slope Windows)

All 12 windows across Attempt 1 (`9tfk63o2`, Formal `FAIL`) and Attempt 2 (`5ubaq7da`, `qualify.py:67` readiness exception + separate anchor-62 diagnostic `FAIL`) are retained in full in [step4a_numerical_summary.json](./step4a_numerical_summary.json):
- **SD X reduction:** `+12.40%` to `+29.31%` (Att 1); `+14.84%` to `+34.20%` (Att 2).
- **Successive-sample 2D step-difference reduction:** `+53.50%` to `+63.68%` (Att 1); `+57.11%` to `+64.59%` (Att 2).
- **Unfavorable slope measurements (`6/12` windows where `|filtered_slope| > |raw_slope|`):**
  - Att 1 `LEFT [6, 8] s`: `+0.01265 → +0.01323`
  - Att 1 `LEFT [12, 14] s`: `+0.00737 → +0.00796`
  - Att 1 `RIGHT [36, 38] s`: `-0.00035 → -0.00258`
  - Att 2 `LEFT [18, 20] s`: `+0.00471 → +0.00510`
  - Att 2 `RIGHT [30, 32] s`: `-0.00538 → -0.00572`
  - Att 2 `RIGHT [36, 38] s`: `-0.00685 → -0.00899`

---

## 5. Movement Responsiveness Comparison

### 5.1 Hand Responsiveness (5 Supplementary Tier A Segments — NOT Formal FAST V2 PASS)

All five segments preserve uninterrupted full-trial DSP history and their original complete-trial verdicts (`H1`: accepted unscored numerical qualification; `Trials 6, 7, 9`: `INCONCLUSIVE_INPUT_NOT_QUALIFIED`; FAST V2 Revision 02 untouched):

| Segment & Original Verdict | Leg | Raw Amp X | Amp Pres. | V5 50% Delay Bracket | V5 90% Delay Bracket | V5 Settling Bracket | Raw → Filt Overshoot | Max Gap |
| :--- | :--- | ---: | ---: | :--- | :--- | :--- | :--- | ---: |
| **H1 L1** (Unscored Qual PASS) | L→R | 0.39487 | **100.77%** | `[0.0, 97.21] ms` | `[0.0, 96.35] ms` | `[0.0, 93.85] ms` | `0.03351 → 0.02945` | 67.31 ms |
| **H1 L2** (Unscored Qual PASS) | R→L | 0.44664 | **99.57%** | `[0.0, 94.36] ms` | `[0.0, 96.05] ms` | `[0.0, 97.44] ms` | `0.00644 → 0.00440` | 67.86 ms |
| **Trial 6 L2** (*Orig: INCONCLUSIVE*) | R→L | 0.35662 | **99.99%** | `[0.0, 95.31] ms` | `[0.0, 95.70] ms` | `[0.0, 95.98] ms` | `0.02254 → 0.01937` | 67.61 ms |
| **Trial 7 L2** (*Orig: INCONCLUSIVE*) | R→L | 0.35854 | **99.74%** | `[0.0, 111.22] ms` | `[0.0, 95.47] ms` | `[0.0, 95.18] ms` | `0.00972 → 0.00655` | 67.71 ms |
| **Trial 9 L1** (*Orig: INCONCLUSIVE*) | L→R | 0.27932 | **99.21%** | `[0.0, 94.84] ms` | `[0.0, 96.75] ms` | `[0.0, 111.45] ms` | `0.00303 → 0.00257` | 69.06 ms |

*Figure:* [fig2_hand_responsiveness_raw_vs_filtered.png](./figures/fig2_hand_responsiveness_raw_vs_filtered.png).

### 5.2 Gaze Transition Measurements (Diagnostic Coordinate-Domain Only — Not End-to-End System Latency)

The crossing and settling figures below are **diagnostic coordinate-domain measurements** comparing recorded raw vs. filtered gaze X traces across the `+24 s` LEFT→RIGHT transition (`[18, 20] s` pre-baseline, `[30, 32] s` post-baseline). They **do not** measure or independently verify total end-to-end camera-to-display system latency (which also includes camera exposure, capture transport, AI inference, and OS rendering):

| PR #16 Session (Preserved Status) | Raw Amp X | Filt Amp X | Amp Pres. | Coord. 50% Crossing Diff | Coord. 90% Crossing Diff | Coord. Settling Diff (±5%) | Descriptive `dt_med` (`±dt_med/2`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **Attempt 1 (`9tfk63o2`)** (Formal FAIL) | 0.33660 | 0.33757 | **100.29%** | **+11.33 ms** | **+21.35 ms** | **+16.13 ms** | 23.56 ms (±11.78) |
| **Attempt 2 (`5ubaq7da`)** (`qualify.py:67` exc. + Diag FAIL) | 0.32991 | 0.33184 | **100.59%** | **+13.34 ms** | **+17.34 ms** | **-1126.57 ms*** | 16.89 ms (±8.45) |

*\*Attempt 2 settling observation:* Raw gaze briefly exceeded the `±5%` band (`±0.0165`) ~1.13 s after arrival while filtered gaze stayed inside the band; this reflects a post-arrival raw excursion rather than acausal filter lead.

*Figure:* [fig3_gaze_fixation_and_saccade_pr16.png](./figures/fig3_gaze_fixation_and_saccade_pr16.png).

---

## 6. Tracking-Loss Reset & Reacquisition (Formal VERIFIED PASS)

- **Exp 6A (`f7gx5gr8`, Hand, Formal PASS):** 2 loss episodes (`6.719 s` / 133 `Lost` frames; `6.352 s` / 126 `Lost` frames), 6 `Held` frames before each `Lost`, `0` publications while `Lost`, exact `[0.0, 0.0]` `Initialized == Raw` reacquisition error, full replay `<= 2.22e-16`.
- **Exp 6B (`pcbpjh34`, Gaze, Formal PASS):** 2 loss episodes (`4.0134 s` / 106 `Lost` frames; `4.6057 s` / 121 `Lost` frames), `0` `Held` frames, `0` publications while `Lost`, exact `[0.0, 0.0]` `Initialized == Raw` reacquisition error, full replay `<= 3.33e-16`.
- *Figure:* [fig4_tracking_loss_and_recovery_6a_6b.png](./figures/fig4_tracking_loss_and_recovery_6a_6b.png).

---

## 7. Experimentally Established Facts vs. Proposed Explanations

| Category | Statement |
| :--- | :--- |
| **Experimentally Established** | Uninterrupted full-session replay matches production C++ output to `<= 4.44e-16` with `0` status mismatches across `10,067` accepted frames. |
| **Experimentally Established** | Time-domain successive-sample 2D step-difference RMS decreases by `+55.7%` to `+70.5%` (hand) and `+34.8%` to `+61.7%` (gaze) across all measured stationary windows. |
| **Experimentally Established** | Total window 2D RMS SD degraded by `-1.04%` on `H1 Hold 3 (33–45 s)`, and `6/12` PR #16 gaze windows exhibited larger `|filtered_slope|` than `|raw_slope|`. |
| **Experimentally Established** | PR #16 Attempt 1 (`9tfk63o2`) failed formal fixation (`2/6 PASS`); Attempt 2 (`5ubaq7da`) hit `qualify.py:67` readiness exception and separately failed anchor-62 diagnostic fixation (`2/6 PASS`) with reversed LEFT/RIGHT side outcomes. |
| **Experimentally Established** | Hand amplitude preservation across the 5 Tier A legs was `99.21%–100.77%` with `0` recrossings; gaze diagnostic transition amplitude preservation was `100.29%–100.59%`. |
| **Proposed Explanation (Not Independently Proven)** | Low-frequency human posture/gaze drift interacting with finite-window causal low-pass filter phase lag is a **plausible proposed explanation** for why total window SD increased slightly on `H1 Hold 3` (`-1.04%`) and why `6/12` 2 s gaze windows showed slightly steeper filtered linear slopes despite lower successive-sample step differences. No frequency-domain decomposition or controlled ground-truth motion isolation was executed to prove this attribution experimentally. |
