# HandEye AR/VR Tracker — Engineer 4 Technical Report (v2 — Milestone 22 handoff)
### Digital Signal Processing, Adaptive Filtering, Integration Verification & Experimental Evaluation

- **Author Role:** Bassel Adel, Engineer 4 — Digital Signal Processing (DSP), Filtering, Experimental Evaluation & DSP Integration Verification
- **Repository:** `ahmedkamel382/HandEye_ARVR_Tracker` (Official Integration Branch: `first-full-working-demo`)
- **Version Relationship:** Supersedes historical draft `E4_TECHNICAL_REPORT_AND_EVIDENCE_01.zip` (`ca73f25a...`, preserved byte-for-byte untouched) with Part 7 & Part 8 acceptance corrections.
- **Formal FAST V2 Scoring Status:** `formal_scoring_authorized = false` (`scored_responsiveness_authorized = false`)
- **Formal Gaze Responsiveness Status:** `Formal gaze responsiveness NOT ESTABLISHED — documented project-scope limitation`
- **Real-Mouse Demonstration (Step 4B):** `PARTIALLY VERIFIED` (qualitative end-to-end demonstration only)

---

## 1. Scope and evidence rules

Bassel designed and implemented the guarded C++17 filter, recorder and evaluation tools. He verified the Core interface and team integration. Karim retains Core and adapter ownership. E2 and E3 supply hand and gaze estimates, and E5 owns OS behavior. See the [contribution index](../ENGINEER4_COMPLETE_CONTRIBUTION_INDEX.md).

The earlier offline readiness PR #18 merged at `998e6032`. This documentation handoff records later verification and owner decisions separately. No further live, native, physical or cross-engineer DSP test is mandatory for E4. Final acceptance belongs to the Project Owner.


1. **Contract v1.1 §8.2 Decision #6 Option B Reconciled:** Unanimously accepted prospectively across Engineers 1, 2, 3, and 4: (1) primary replay eligibility strictly **`< 1e-12`** per axis, (2) `0` DSP status mismatches, (3) full-precision `max_abs_err_x` / `max_abs_err_y` reporting, (4) separate non-blocking exact-zero (`== 0.0`) coordinate equality diagnostic, and (5) non-finite values strictly invalid.
2. **Numerical Agreement vs Exact Bit Equality:** Nonzero floating-point replay errors below the strict threshold are reported as **numerical agreement strictly `< 1e-12`** (Option B PASS), NEVER as "exact equality"; exact-zero (`== 0.0`) is tracked separately as a non-blocking diagnostic.
3. **Trace Cadence vs Physical Camera Capture Cadence:** Throughout Section 17 and all benchmark descriptions, processed/submitted trace cadence (`29.705 FPS` on synthetic Rev 5 `duration_55s_recorded`) is explicitly distinguished from captured count divided by trace span (`1,650 / 54.974 s = 30.014 FPS`), reported source FPS (`30.000 FPS`), and physical webcam capture cadence.
4. **Honest Profile-Protection Claim:** The supervisor transaction architecture is **designed to prevent user-profile corruption and checked in disposable offline simulation**. Native protection remains unqualified.
5. **Four-Tier Evidence Separation:** Clearly distinguishes (a) completed offline implementation, (b) standalone helper tests, (c) integrated disposable-mock simulation, and (d) unverified future genuine native/physical behavior.

---

## 2–10. Protected DSP Architecture, One Euro Filter Equations, Interface & Semantics

- **Production Algorithm:** Adaptive 1 Euro Filter (Casiez et al., CHI 2012) per axis `(x, y)` independently:
  $$\tau(f_c) = \frac{1}{2\pi f_c}, \quad \alpha(\Delta t, f_c) = \frac{1}{1 + \tau(f_c)/\Delta t}, \quad \hat{\dot{x}}_i = \alpha(\Delta t_i, f_{c,d})\frac{x_i - \hat{x}_{i-1}}{\Delta t_i} + (1-\alpha(\Delta t_i, f_{c,d}))\hat{\dot{x}}_{i-1}$$
  $$f_{c,i} = f_{c,\min} + \beta\lvert\hat{\dot{x}}_i\rvert, \qquad \hat{x}_i = \alpha(\Delta t_i, f_{c,i})\,x_i + \bigl(1-\alpha(\Delta t_i, f_{c,i})\bigr)\hat{x}_{i-1}$$
- **Protected production parameters** Hand `(1.2, 4.0, 1.0)`, Gaze `(0.8, 6.0, 1.5)`, `reset_gap = 0.25 s`, independent channels, fail-closed input validation (`NaN`/`±Inf`/out-of-range/non-monotonic timestamps rejected), `Fresh`/`Held`/`Lost` semantics, `E4REC v2` recorder (`kCapacity = 4096`, `E4REC BEGIN/F/END` + `COMPLETE` marker).
- **Verified Production Counter Conservation (`core_engine/src/main.cpp:959–974`):** `captured == processed + evicted + skipped + stale`, and `submitted == processed == os stage submitted == recorder footer submitted` (verified against archived Rev 5 `duration_55s_recorded`, `captured=1650, processed=1634, stale=16, evicted=0, skipped=0, submitted=1634`).

---


The [filter](../../../../dsp_filter/src/one_euro_filter.cpp) uses the previous **filtered** coordinate in the derivative. The triplets give minimum cutoff (Hz), speed coefficient and derivative cutoff (Hz). A first observation or accepted gap strictly over 250 ms seeds position at raw with zero derivative. A rejected clock (nonfinite, nonpositive interval or interval below 1 µs) leaves state unchanged. Direct `TrackingFilter2D` calls reject nonfinite or out-of-range coordinates and reset both axes. The Core [DSP adapter](../../../../core_engine/include/dsp_adapter.hpp) clamps finite inputs to [0, 1] first and resets on nonfinite inputs without calling the library update. [FreshnessGate](../../../../core_engine/include/freshness_gate.hpp) can reuse a cached Held point without a filter call and clears active history on loss. [OsBridge](../../../../core_engine/include/os_bridge.hpp) submits the gated point when available and the tracking state in `FramePayload`. Optional E4REC v2 records the internal DSP outcome separately. The [interface](../../../../dsp_filter/include/one_euro_filter.hpp) keeps axes independent in calculation and commits the pair together.

## 11–16. Recorded hand and gaze evidence

For positions p, **S** is the square root of the mean squared Euclidean distance over n−1 consecutive eligible pairs. **D** is the square root of the sum of population X and Y variances over n points. Both use normalized coordinates. S describes change per step without frequency selection. D describes positional dispersion. Neither measures physical accuracy. Reduction is 100 × (1 − filtered/raw). Compute with full-precision inputs before rounding. [Detailed results, sources and limitations](RESULTS_AND_LIMITATIONS_TABLE.md) take precedence over labels and percentages derived from rounded coordinates in archived graphs.

| Recording | Population | Measured outcome | Boundary |
|---|---|---|---|
| H1 ap6rc50c | 1,100 stored, 160 / 159 / 239 in three holds | S fell 61.68%, 55.70%, 65.13% (55.70%–65.13%). D fell 4.17%, 4.12%, then **rose 1.04%** | One unscored session. Matched replay only |
| Hand 6A f7gx5gr8 | 701 rows, 442 fresh, 12 Held and 247 Lost | Pre-loss S fell 70.50% (119). Six cached publications per occlusion preceded reset on miss seven, then 127 / 120 Lost rows | 133 / 126 count entire occlusions including Held. Durations 6.719 / 6.352 s |
| Gaze 6B pcbpjh34 | 862 rows, 605 active and 257 Lost including 30 startup | Pre-loss S fell 61.69% (68). No Held. Losses of 106 / 121 rows lasted 4.0134 / 4.6057 s | No renewed calibration. All four 6A/6B first returns initialized at raw, absolute error (0, 0) |
| Gaze PR #16 | 5,758 accepted across three recordings, 1,074 observations in 18 windows | 7/18 passed raw gates. Mean X SD and span fell 22.00% and 30.42%. Absolute slope worsened in 9/18 | A1 formal, A2 alternate anchor diagnostic, 720p supplementary. Formal gaze responsiveness NOT ESTABLISHED |
| Horizontal and vertical SLOW | Three recordings, six directions | mq8agnpg and 6dbylpyt both PASS in both directions. irdkaczv outward PASS, return inconclusive (7.024–7.151 s) | Timing relative to raw observations |
| FAST V1 | Trials 5–9, 5,538 rows. With unscored H1, 6,638 | All five trials INCONCLUSIVE_INPUT_NOT_QUALIFIED. Five selected legs gave 90% crossing upper endpoints 95.47–96.75 ms and settling upper endpoints 93.85–111.45 ms | Supplementary. Two T8 return reference choices excluded |
| Step 4B | Three hand demonstration attempts | PARTIALLY VERIFIED, qualitative operation and interruptions | No quantitative cursor latency or complete recovery proof |

## 17–21. Verification and supplementary comparison

Historical software evidence records DSP 60/60, recorder 13/13 and adapter 9/9. Separate Step 4A replay over nine recordings had 10,067 accepted calls, zero status mismatches and maximum axis error 4.440892098500626e−16. These counts are distinct from the later comparison.

E4 independently approved [PR #17 Rev 5](../historical_evidence/PR17_REV5_ENGINEER4_INDEPENDENT_REVIEW.md) in its synthetic scope at `0647f5dd`, merged at `b12e9184`. Target R1 used that merged tree and a separate rebuild. Its first restricted CTest attempt passed 7/8. A missing library directory blocked gaze_hand_parity. After approved environment correction, the isolated second attempt passed 8/8. The allowlist excluded core_e2e. No tracker launch, command-mode probe or camera test formed part of R1. Ahmed accepted Stage 3A and Haitham Stage 3B.

- **Synthetic Native Timing (`PR #17 Rev 5`, `duration_55s_recorded` — FAKE-AI ONLY):**
  - `1,634` stored E4REC v2 rows over `54.9739619 s` trace span -> **processed trace cadence (1,633 intervals) `29.704972 FPS`**, **captured count divided by trace span `30.014 FPS`** (`1,650` captured, `16` stale), **reported source FPS `30.000 FPS`**, median inter-frame interval `31.286 ms`, maximum interval `246.2561 ms` (`> 100 ms` gap reference), exit code `0` (`duration_elapsed`, `core_engine_timing_witness_v1`).
  - **CRITICAL:** Internal engine timing from fake-AI video replay is **NEVER** physical webcam capture cadence, **NEVER** physical cursor latency, and **NEVER** motion-to-photon latency.
- **Verification Tier Separation:**
  1. *Completed Offline Implementation:* `v1.1-A1-E4-Candidate04` (`34/34` × 4 tests), `E4_NATIVE_BINDING_CANDIDATE02_UNBOUND` (integrated S1–S4 safety), `benchmark_analyzer_v2.py` (real `E4REC v2` + `core_engine_timing_witness_v1`), `physical_measurement_analyzer_v2.py` (non-interpolated brackets + Option B).
  2. *Standalone Helper Tests:* Unit tests on R1/R6 schemas, N2 volume checks, Option B `< 1e-12` strict boundary, adverse trace mutations.
  3. *Integrated Disposable Simulation:* Live designated `mock_child.py` (pinned SHA-256) spawning a real unexpected grandchild caught by `verify_process_tree()`, live external-writer injection during `RECORD`, live unsafe tray-log stop, pre-SWAP stop-check gate blocking SWAP before any relocation, `RECOVERY_REQUIRED` with zero force-kill and blocked restoration, restoration-before-archive enforcement.
  4. *Qualification boundary.* Approval of a later bound package was scope-specific. The disabled unbound snapshot is superseded. The historical tests do not establish genuine native operation.

### Supplementary matched-input study, protocol 7.1

All 13 hand sessions used full causal history. The 14,290 rows contain 14,276 accepted calls and 14 cached Held publications. Observed maximum replay error was 0.0 on X and Y with zero status mismatches. The protocol fixed a 1.2 Hz EMA (equivalent to β = 0) and trailing arithmetic mean with support 1/(πf) + Δ/2 seconds, for nominal spacing Δ and cutoff f. This approximates equal low-speed variance and mean age at regular cadence. The sensitivity sweep used 0.8 and 1.8 Hz without changing production.

| Outcome | One Euro | EMA | Trailing mean |
|---|---:|---:|---:|
| H1 S reduction, ratio of equal-window means | 61.42% | 62.70% | 60.63% |
| Synthetic t90 at 60 Hz, 0.2 to 0.8 | 33.333 ms | 316.667 ms | 150.000 ms |
| SLOW median upper endpoint of added 90% delay, 5 legs | 140.86 ms | 192.35 ms | 191.75 ms |
| FAST V1 corresponding median, 5 selected legs | 96.05 ms | 254.91 ms | 240.26 ms |
| 5 Hz fundamental gain, amplitude 0.2 at 60 Hz | 73.47% | 22.30% | 21.95% |

EMA suppressed S more in all three H1 holds. The trailing mean minimized primary S on controlled stationary noise and reached 90% earlier on the 0.2 to 0.22 step at 60 Hz. Its single pre-step sample shortened startup. Rounding at exactly 90% progress shifts the measured threshold by one sample between amplitudes. Adaptive output showed distortion and 102.17% fitted gain at 1 Hz. Performance depends on the task. These results neither justify retuning nor measure end-to-end cursor latency.

## 22. Closure and outstanding scope

**Milestone 17 closed with documented limitations.** R3B failed closed before SWAP at B1_STOP_CHECK_FAILED (received=0, signal=None, elapsed_s=30.000, exit 64). The cause is unresolved. Zero native child launch, zero genuine tracker AppData mutation, no native qualification and no score. Both December 16 R6 grants were consumed. R3B is spent. No R3C or retry is authorized.

Ahmed and Haitham confirmed separate F-1 recovery clean (pre-status 66, recovery 0, post-status 0, no residual work directory or tracker presence). This resolves recovery only. [Milestones 18–21](../DEFERRED_MILESTONES_18_TO_21_HANDOFF.md) are outside current graduation work. Final Engineer 5 Item 3 remains PENDING. FAST V2 Revision 03 is UNPUBLISHED, B4B Candidate04 UNADOPTED, `--process-all` UNSIGNED and `scored_responsiveness_authorized=false`. No Trial 10. Physical end-to-end cursor latency remains NOT ESTABLISHED. Milestone 22 is prepared for review.
