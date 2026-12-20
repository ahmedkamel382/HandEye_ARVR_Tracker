# Engineer 4 results and limitations

[Technical definitions](ENGINEER4_GRADUATION_TECHNICAL_REPORT_V2.md) and [future scope](../DEFERRED_MILESTONES_18_TO_21_HANDOFF.md). In normalized units, S is successive-sample 2D step RMS and D is centered radial dispersion. Neither is mean displacement, band-isolated noise or physical accuracy. Percent reduction = 100 × (1 − filtered/raw). Display rounding follows calculation. Historical trials retain their original verdicts.

## Software and synthetic evidence

| Evidence and population | Metric and result | Qualification and limit |
|---|---|---|
| [DSP](../../../../dsp_filter/README.md) and [integration history](../historical_evidence/HISTORICAL_VERIFICATION_AND_SUPERVISOR_SUMMARY.md), historical builds | DSP 60/60, recorder 13/13 (4,520 checks), adapter 9/9 (47 checks) | PASS in the cited snapshots. Different suites and builds cannot be added |
| R1 target, Stage 2 Phase 5 report, rebuilt from b12e9184 | Restricted CTests 7/8 first attempt, gaze_hand_parity blocked by absent library directory. Isolated retry after approved correction 8/8 | Historical PASS, core_e2e excluded. No tracker launch, CLI self-check, camera or new CI claim |
| [Step 4A JSON](../historical_evidence/step4a_numerical_summary.json), nine sessions | 10,067 accepted calls, 0 status differences, maximum absolute X/Y 3.3306690738754696e−16 / 4.440892098500626e−16 | Numerical agreement. Contract v1.1 Option B requires finite per-axis absolute error strictly below 1e−12 and zero status mismatches. Exact zero is separate |
| [DSP Release timing](../../../../dsp_filter/README.md), Sep 27 and Nov 18, MSVC 19.51 /O2 on i7-1255U | Means 74.02–87.34 ns/update scalar, 135.40–204.22 ns/update 2D. 10,000 warm-ups, 100 × 10,000 measured calls per workload | Historical compute cost only. Excludes capture, inference, queues, OS and display |
| [Rev 5 witness](../historical_evidence/PR17_REV5_ENGINEER4_INDEPENDENT_REVIEW.md), duration_55s_recorded | 1,634 processed over 54.9739619 s, about 29.705 processed frames/s. 1,650 captured, 16 stale. Max interval 246.2561 ms | Synthetic video with fake AI. Source reports 30 FPS. No physical cadence inference |

## Recorded inputs

The [matched recording summary](../historical_evidence/step4a_numerical_summary.json) identifies the populations. The coordinates and original recovery records resolve rounding and status labels. Archived percentage figures derived from rounded operands are historical only.

| Recording and population | Result | Interpretation and qualification |
|---|---|---|
| H1 ap6rc50c, 1,100 stored. Hold 1, 4–12 s, n=160 | S 0.001345724 → 0.000515629, down 61.68%. D down 4.17% | Supported within this unscored stationary window |
| H1 hold 2, 18–26 s, n=159 | S 0.001076941 → 0.000477083, down 55.70%. D down 4.12% | Lowest S reduction of three |
| H1 hold 3, 33–45 s, n=239 | S 0.001567244 → 0.000546448, down 65.13%. D 0.005452955 → 0.005509829, **up 1.04%** | S range 55.70%–65.13%. Drift remains possible. Three dependent windows |
| 6A hand f7gx5gr8, pre-loss 2–8 s, n=119 | S 0.000754185 → 0.000222514, down 70.50%. D down 2.39% | Verified pre-loss only. Rounded source operands distort the percentage |
| 6A recovery, 701 = 442 fresh + 12 Held + 247 Lost | 6.719 / 6.352 s occlusions. Six Held per episode, seventh miss reset. 127 / 120 Lost. Both returns Initialized, absolute X/Y difference 0/0 | Verified across two episodes. 133 / 126 include Held. No physical recovery-time claim |
| 6B gaze pcbpjh34, pre-loss 1.8–5.2 s, n=68 | S 0.007567881 → 0.002898993, down 61.69%. D down 18.90% | Verified pre-loss only |
| 6B recovery, 862 = 605 active + 257 Lost | 30 startup plus 106 / 121 Lost, 4.0134 / 4.6057 s. No Held or recalibration. Both Initialized returns gave absolute X/Y difference 0/0 | Verified first output only. Channel policy differs from hand |
| PR #16 [18 windows](../historical_evidence/combined_18_window_statistics.json), 5,758 accepted, 1,074 in windows | Mean X population SD 0.00772954 → 0.00602897 (22.00% lower), span 0.03216514 → 0.02237896 (30.42% lower). Absolute slope worsened in 9/18 | Ratios of means. Raw passes 7/18, failures 11/18. SD ≤0.010, span ≤0.030 and absolute slope ≤0.005/s |
| [Gaze investigation](../historical_evidence/E4_PR16_FINAL_GAZE_INVESTIGATION_REPORT_v2.md), six 2 s windows each | 9tfk63o2 2/6, 5ubaq7da 2/6 diagnostic after Initialized anchor, pq18689m 3/6 supplementary | Only first formal attempt completed. No six-window pass. Formal gaze responsiveness NOT ESTABLISHED |
| [Horizontal SLOW](../../../../dsp_filter/evaluation/RESPONSIVENESS_PROTOCOL.md), irdkaczv 826 and mq8agnpg 1,100 rows | First outward PASS, return 7.024–7.151 s outside 1.5–3.5 s. Repeat both PASS | First return inconclusive. Raw-relative brackets only |
| [Vertical SLOW](../../../../dsp_filter/evaluation/VERTICAL_RESPONSIVENESS_PROTOCOL.md), 6dbylpyt 1,100 rows | Both directions PASS. Maximum crossing upper 144.90 ms and settling upper 113.95 ms | Input-relative only, no vertical FAST result |
| [FAST V1](../historical_evidence/SEGMENT_LEVEL_FAST_HAND_RESPONSIVENESS_ASSESSMENT.md), T5–9, 5,538 rows, 6,638 including unscored H1 | Five Tier A legs (H1 both, T6/T7 return, T9 outward) upper endpoints in ms, 50% 94.36–111.22, 90% 95.47–96.75, settling 93.85–111.45 | All five trials INCONCLUSIVE_INPUT_NOT_QUALIFIED. Supplementary. T8 return excluded. H1 is outside the numbered series |
| [Step 4B](../historical_evidence/E4_STEP4_FINAL_EVIDENCE_HANDOVER.md), three demonstration attempts | Qualitative movement, pauses and interruptions | PARTIALLY VERIFIED. No physical end-to-end cursor latency established |

## Supplementary offline comparison

Protocol 7.1 SHA-256 `28ab4507221b94f2b60f5e062be9903fd0e1a24f27a7e70a54107df48a364edd`. Study manifest SHA-256 `f058d774bfe16fb3eb001d779251d396333c21bfb398cf297dc42c551322be61`. The study stays outside this PR. Its validation, physical and synthetic tables supply the rows below. Fixed controls match the 1.2 Hz low-speed design. Raw adds zero filter delay. Each cell compares the same observations and timestamps.

| Dataset and measure | One Euro | EMA | Trailing mean | Interpretation and limit |
|---|---:|---:|---:|---|
| 13 sessions, 14,290 rows, 14 Held | 14,276 accepted, zero status differences, max absolute X/Y 0.0/0.0 | Control | Control | Replay passes for observed inputs. Do not add to Step 4A |
| H1 S reduction, three equal-window means | 61.42% | 62.70% | 60.63% | EMA lower S in every hold. Mean individual adaptive reduction is 60.84% |
| H1 D reduction, same three holds | 2.32% | 2.44% | 1.25% | All increased D in Hold 3 |
| Uniform XY noise ±0.005, 20 seeds, 18 s at 60 Hz per seed | S down 91.30% | 91.87% | 94.09% | Synthetic. Trailing mean also lowest primary S at 20 Hz |
| 60 Hz step 0.2 → 0.8, t90 from first change | 33.333 ms | 316.667 ms | 150.000 ms | One initial sample. Sampled crossing, no interpolation |
| 60 Hz step 0.2 → 0.22, t90 | 166.67 ms | 316.67 ms | 133.33 ms | Short MA startup. Binary rounding at progress 0.9 changes reported MA time by one sample between steps |
| SLOW five eligible legs, median upper 90% delay | 140.86 ms | 192.35 ms | 191.75 ms | Relative to raw. Medians of bounds, not point latencies |
| FAST V1 five selected legs, same measure | 96.05 ms | 254.91 ms | 240.26 ms | Supplementary, both T8 references excluded |
| 5 Hz tone at 60 Hz, amplitude 0.2, 12 s fit | 73.47% | 22.30% | 21.95% | Fundamental gain. Adaptive waveform distortion and 102.17% gain at 1 Hz |

## Owner disposition and unmeasured outcomes

Milestone 17 closed with documented limitations. R3B stopped before SWAP with exit 64, no genuine tracker mutation or launch and no native qualification. F-1 separately verified clean. No retry. The four benchmark cells and three FAST V2 sessions remain **PENDING AUTHORIZED MEASUREMENT** outside current scope. Final Engineer 5 Item 3 remains PENDING. No adopted V2 scorer, scoring permission, Trial 10 or new physical result.
