# Engineer 4 — Final Step 4A & Step 4B Evidence Handover (For Graduation Technical Report)

- **Date:** 2026-12-03
- **Scope:** Consolidated provenance, accepted verdicts, numerical evidence, qualitative real-mouse demonstration record, explicit limitations, and SHA-256 artifact index for **Step 4A (Matched-Input DSP Comparison)** and **Step 4B (Bounded Hand-Only Real-Mouse Demonstration)**.
- **Locked Production DSP Parameters (Unchanged Throughout):**
  - Hand Adaptive 1 Euro Filter: `min_cutoff = 1.2`, `beta = 4.0`, `d_cutoff = 1.0`, `reset_gap = 0.25 s`
  - Gaze Adaptive 1 Euro Filter: `min_cutoff = 0.8`, `beta = 6.0`, `d_cutoff = 1.5`, `reset_gap = 0.25 s`
- **Pinned Builds:**
  - PR #16 Release `core_engine.exe` (`f986383b…`, tree `fc97f76f…`, SHA-256 `17218765C9079D9EAB86AACD59E617FAF75462817E8438E26CB27473D4B0512D`) — used for PR #16 gaze, Experiment 7, and Step 4B real-mouse sessions.
  - Prior main Release `core_engine.exe` (SHA-256 `3E867D5279003743B297C6BC607ABAA4DCFE0350CA3DE05D8C3282A44D38C0B2`) — preserved cohort for H1, Trials 5–9, Exp 6A, and Exp 6B.
- **Standing Constraints Preserved:** `scored_responsiveness_authorized = false`; no production code or DSP equation edits; FAST V2 Revision 02 untouched; 720p gaze experiment deferred; no Trial 10; all historical successes, failures, and interrupted attempts preserved.

---

## 1. Step 4A — Offline Matched-Input Raw vs. Filtered DSP Comparison (`ACCEPTED` — v2 Clarified)

### Methodological Boundaries
- Compares recorded raw coordinates (`raw_x, raw_y`) against live production filtered coordinates (`filtered_x, filtered_y`) on the **identical verified physical `E4REC v2` frames and monotonic timestamps**, preserving full uninterrupted session DSP history.
- **Not** a live runtime `--no-filter` physical run (`main.cpp:1000` disallows `--dsp-record-dir` when `--no-filter` is set). Runtime `--no-filter` retains non-finite rejection, `[0, 1]` clamping, `Held` cached-point replay, and `Lost` suppression, so recorded raw coordinates are not claimed identical to every runtime bypass publication across all tracker states.
- Existing matched-input evidence is accepted as sufficient for numerical DSP comparison; no additional DSP ON/OFF physical recording was executed.

### Verified Numerical Summary (Strictly Separated by Verification Tier)
- **Full-Session Mathematical Replay:** **10,067 accepted samples** across 9 physical sessions, **0 status mismatches**, maximum absolute error `<= 3.33e-16` (X) and `<= 4.44e-16` (Y).
- **Stationary Dispersion (Time-Domain Only — No Frequency-Band Claim):**
  - *Accepted Unscored Hand Qualification (`H1`, `ap6rc50c`, not a formally scored campaign):*
    - `Hold 1 (4–12 s)`: Total 2D RMS SD `0.004812 → 0.004612` (`+4.17%`), successive-sample 2D step-difference RMS `0.001346 → 0.000516` (`+61.68%`).
    - `Hold 2 (18–26 s)`: Total SD `0.005272 → 0.005055` (`+4.12%`), step-difference RMS `+55.70%`.
    - `Hold 3 (33–45 s)` *(Preserved Unfavorable Measurement)*: Total SD `0.005453 → 0.005510` (**`-1.04%`**), step-difference RMS `+65.13%`.
  - *Formal Accepted PASS (`Exp 6A` Hand `f7gx5gr8`, `Exp 6B` Gaze `pcbpjh34`):*
    - `Exp 6A Pre (2–8 s)`: Total SD `+2.39%`, step-difference RMS `+70.50%`.
    - `Exp 6B Pre (1.8–5.2 s)`: Total SD `+18.90%`, step-difference RMS `+61.69%`.
  - *Unscored Diagnostic Only (`PR #16 25 s`, `7zl1teza`, not formal fixation):* Total SD `+8.65%`, step-difference RMS `+34.81%`.
  - *PR #16 Gaze Fixation (`9tfk63o2` Formal `FAIL`, `2/6 PASS`; `5ubaq7da` preserved separately as `qualify.py:67` readiness exception + anchor-62 diagnostic `FAIL`, `2/6 PASS`):* Mean Total 2D RMS SD reduction `+18.93%` (Att 1) / `+21.84%` (Att 2); mean successive-sample 2D step-difference RMS reduction `+60.42%` / `+59.97%`; **6 of 12 windows** showed steeper filtered linear slopes (`|flt_slope| > |raw_slope|`, preserved).
- **Movement Responsiveness:**
  - *Hand (5 Supplementary Tier A Legs — `H1 L1/L2`, `Trial 6 L2`, `Trial 7 L2`, `Trial 9 L1`; original Trials 5–9 remain `INCONCLUSIVE_INPUT_NOT_QUALIFIED`; **NOT formal FAST V2 PASS**):* Amplitude preserved `99.21%–100.77%`, overshoot reduced `5/5`, `0` recrossings, conservative V5 brackets `[0.0, 94.36–111.22] ms` (50%), `[0.0, 95.47–96.75] ms` (90%), `[0.0, 93.85–111.45] ms` (settling).
  - *Gaze (Diagnostic Coordinate-Domain Only — NOT End-to-End System Latency):* LEFT→RIGHT transition amplitude preserved `100.29%` (Att 1) / `100.59%` (Att 2), coordinate 50% crossing diff `+11.33 ms / +13.34 ms`, 90% crossing diff `+21.35 ms / +17.34 ms`, settling diff `+16.13 ms` (Att 1) and `-1126.57 ms` (Att 2 raw post-arrival excursion outside `±5%`).
- **Tracking-Loss & Recovery (Formal PASS):** `Exp 6A` (2 hand loss episodes, 6 `Held` → `Lost`, `0` lost publications, `[0.0, 0.0]` reacquisition error) & `Exp 6B` (2 gaze loss episodes, immediate `Lost`, `0` lost publications, `[0.0, 0.0]` reacquisition error).
- **Reporting Caveats Preserved:** Median half-frame spacing (`±dt_med/2`) is descriptive only (not a guaranteed bound under irregular/burst sampling); drift + finite-window filter-lag attributions are explicitly labeled proposed explanations rather than experimentally proven causes.

---

## 2. Step 4B — Bounded Hand-Only Real-Mouse Demonstration (`PRIMARY ACTIVITY COMPLETE WITH DOCUMENTED LIMITATIONS` — `PARTIALLY VERIFIED`)

### Complete Chronological Attempt Record (All Preserved Untouched)
1. **Attempt 1 (`step4b-hand-real-mouse-demo-640x480-auto-2bxs6unm`, v1 supervisor `595ABDC6…`):** Incomplete functional demonstration — `TrayApp` logged `ERROR could not add the tray icon` under non-interactive agent execution; `--os win32` safely failed closed after 3 frames (`rc=0`, `8/8` slots returned, real-mouse never activated, AppData restored `restored-6b9effa3…`).
2. **Interrupted v2 Attempt (tag `E4-step4b-hand-mouse-demo-v2-20261203-d4e7b219`, v2 supervisor `A5F10FC8…`):** Host laptop unexpectedly powered off after `SWAP` while paused at `RECORD` (webcam never opened, real-mouse never activated); recovered cleanly via `recover` with SHA-256 verification (`restored-024c6bcf…`).
3. **Completed Interactive-Desktop v2b Run (`step4b-v2-hand-real-mouse-demo-640x480-auto-dijohpxd`, v2b supervisor `2628FEB5…`, fixed ASCII/CRLF launcher `F2171434…`):**
   - **Configuration:** PR #16 Release EXE (`17218765…`), `--filter dsp --os win32 --no-gaze --hand-filter 1.2,4,1 --hand-forest treelite --camera 0 --camera-backend auto --width 640 --height 480 --fps 60 --seconds 45`, `latest-only`, startup `PAUSED`, no `--start-active`, no `--dsp-record-dir`, offline blank canvas (`320D69B4…`).
   - **Machine-Verified Results:** `rc=0`, `READY`, tray icon + `Ctrl+Alt+P` hotkey initialized (`0` errors, `0` hotkey conflicts), `Starts PAUSED`, `control enabled (hotkey)` at `15:58:21.822`, `first tracker frame received` at `15:58:22.748`, `---- HandEye tray stopped` at `15:59:08.221` (`45.473 s`), `1,352` captured / `1,351` processed & submitted, `1` stale (sec 1 only; `0` stale secs 2–45), `0` evicted, `0` skipped, `0` Python errors, `8/8` pool slots returned (`no leaks`), internal pipeline latency `avg 12.2–21.8 ms, max 46.9 ms`, `8/8` spoken cues played (readiness-anchored), steady center hold (`0.50, 0.51`) + horizontal open-hand sweeps (`0.32 ↔ 0.67`) + 2 loss/reacquisition cycles observed in 1 Hz `console.log`, AppData restored (`restored-5c960042…`) and independently verified on live disk.
   - **Subjective Operator Evidence (Preserved Separately):** Open-hand Windows mouse control worked; movement generally smooth with occasional noticeable stuttering; cursor stopped when hand was removed from camera view; spoken audio instructions were audible but too fast; operator could not confidently confirm every recovery and manual pause action; no unexpected clicking was noticed.

### Explicitly Preserved Step 4B Limitations & Hypotheses
- Startup `PAUSED` configuration is verified, but because `Ctrl+Alt+P` was pressed `0.926 s` before frame #1, **live paused-cursor immobility was not exercised**.
- Manual hotkey activation (`control enabled (hotkey)`) is verified; **manual pause-back (`tray_control_paused_by_hotkey = false`) is NOT verified**.
- Hand loss and reacquisition were observed in 1 Hz tracking logs; operator confirmed real mouse control and cursor stopping during hand removal, noticed occasional cursor stuttering, and reported audio pacing was too fast.
- No unexpected clicks were noticed, **but machine evidence cannot establish zero unintended clicks** (specifically around line 50 re-entry `hand(0.38, 0.84 s=2)`, since `win32::InputInjector` does not log successful `SendInput` button events, `console.log` is 1 Hz only, and the safe canvas suppresses `contextmenu`).
- Reported pipeline latency (`max 46.9 ms`) is **internal capture-to-AI-dequeue latency only** and must not be represented as end-to-end cursor latency.
- **Possible Contributors to Occasional Stuttering (Hypotheses Only — Not Experimentally Proven Root Causes):** Known MSMF `~57–63 ms` hardware burst-pair frame intervals on this camera, `CursorLock` immediate `0.10 s` lookback freeze (`+0.15 s` hold / `30 px` escape) on any transient non-Neutral frame (`s != 0`), intermittent `46.9 ms` AI inference spikes, brief `1–6` frame `Held` dropouts, or unlogged physical-mouse yield (`1.5 s`). `stale = 1` occurred only in second 1; no DSP defect is indicated.

---

## 3. Exact Artifact Locations & SHA-256 Index

### Step 4A Artifacts (`<LOCAL_EVIDENCE_ROOT>/E4_Step4_DSP_Comparison_and_Demo_2026-12-02/`)
| File | SHA-256 |
| :--- | :--- |
| `STEP4A_DSP_ON_OFF_COMPARISON_REPORT_v2.md` *(Accepted clarified report)* | `241FD93263BC225231E4ED33F87E050273F341A8CA26F8A3D1C0958A8504E5B7` |
| `STEP4A_DSP_ON_OFF_COMPARISON_REPORT.md` *(Preserved v1)* | `2B1F8E3EDC76FF52A5DFD77647BFA62A04185478EE862A1C440971CD4AC389EC` |
| `step4a_numerical_summary.json` | `90453B792E05F1FF3C3237A3ABB3A547088EA91DD739C6827F07F1F5A201963B` |
| `generate_step4a_dsp_comparison.py` | `B291E6C57522D76978E9F8195FAE35CD6779AB83D37F54CF1A0BB7F3398449CE` |
| `generate_fig1_v2_labels.py` | `3C65055C4EA56F5FE572D309F6245459CB3D01F534BF31D4A72E60A1DDE270B5` |
| `fig1_stationary_jitter_reduction_hand_gaze_v2.png` *(Clarified 300 DPI)* | `19E8F40954492D563416105AA1E8B208AA02AFE96DCF8803681B45954F950C6A` |
| `fig1_stationary_jitter_reduction_hand_gaze.png` *(Preserved v1 300 DPI)* | `14F50F434157E503511892CDF19B0505B78E2EC234090C884887EF7916D492BD` |
| `fig2_hand_responsiveness_raw_vs_filtered.png` *(300 DPI)* | `25CC8C9688A6D5B14C62015B1F2D7C57B73183261E693E316615999AEACEA6CA` |
| `fig3_gaze_fixation_and_saccade_pr16.png` *(300 DPI)* | `045BA742D524DEB76EE2CD5F0526B2F93A894375647F9A6B6E28ED815C887C30` |
| `fig4_tracking_loss_and_recovery_6a_6b.png` *(300 DPI)* | `74CDFC2662FE84AC869D793F421CA0D899FD38F2CC7379E67F0F6F448F821B02` |

### Step 4B Harnesses, Plans & Offline Tests (`<LOCAL_EVIDENCE_ROOT>/E4_Step4_DSP_Comparison_and_Demo_2026-12-02/`)
| File | SHA-256 |
| :--- | :--- |
| `STEP4B_REAL_MOUSE_DEMO_PLAN.md` *(Preserved v1)* | `8F062C69B88995674B0107A937DD925C5054DE84D0D9485E5450C074E0EBC5B5` |
| `STEP4B_REAL_MOUSE_DEMO_PLAN_v2.md` *(Source-verified hand-only audit)* | `827B66EFDA09B4369621A975D043F98570C3CC6FEBCD456FA702841D175A7449` |
| `step4b_safe_blank_canvas.html` | `320D69B4457E0CCB042F05DDCA9B83E9D34B02B027FA6822DEDF2077F56FD1A6` |
| `step4b_hand_real_mouse_demo_control.py` *(Preserved v1)* | `595ABDC6E09A2D0BB5C2F4A87A29AE248DBFA7CCA889E5D966ED2EF32022DB0A` |
| `step4b_hand_real_mouse_demo_v2_control.py` *(Preserved v2 — interrupted)* | `A5F10FC855C74235706192D4411E2247557ACB177E691923C0CD89A6BCC52E0E` |
| `step4b_hand_real_mouse_demo_v2b_control.py` *(Executed v2b)* | `2628FEB5275543BEA28CCF78234BE34EDBBD59F1A41526F335129DAD692FC325` |
| `Run_Step4B_Hand_Real_Mouse_Demo.cmd` *(Corrected ASCII/CRLF launcher; prior `BBDDFE7F…`)* | `F217143418A27EDB5981B6D0511C9108ECF847537CBF129DE2BD3D3E86E6C4B4` |
| `test_step4b_v2_supervisor.py` *(10/10 OK)* | `95E9068BA36BD60B8133E7D5ADB86D4AF1259DCD9D1E13A690CD067D22EBEE3D` |
| `step4b_v2_cues\manifest.json` *(8 per-cue WAV clips)* | `29B78CA8B50B5C2A5F3AD2874B84012422BDBD4A09F55694CA0F889CB3263BF1` |
| `make_step4b_v2_audio_clips.py` | `E332895D3B24422F35EA42462195B1EFB6B957AEE9D80243F7F4A97B59878F28` |

### Step 4B Session Logs & Verified AppData Restoration Receipts
| File | SHA-256 |
| :--- | :--- |
| `<LOCAL_PHYSICAL_ARCHIVE>/step4b-v2-hand-real-mouse-demo-640x480-auto-dijohpxd\console.log` | `8CCBCD856836168F17DD2BDEF4CBDF185A3853BD7FA81ECCB1F1EF5088FBE810` |
| `<LOCAL_PHYSICAL_ARCHIVE>/step4b-v2-hand-real-mouse-demo-640x480-auto-dijohpxd\tray_snapshot.log` | `BF7664FAA82B43E76C92F87F8FDFFD5E2ECCE38ACE02D52B8C20633EB7BB1C02` |
| `<LOCAL_PHYSICAL_ARCHIVE>/step4b-v2-hand-real-mouse-demo-640x480-auto-dijohpxd\demo_summary.json` | `357D3AE7714266B7E38E398F491EC11703FC93A0D2DC656284AD7DF8BDC2E289` |
| `<LOCAL_PHYSICAL_ARCHIVE>/step4b-v2-hand-real-mouse-demo-640x480-auto-dijohpxd\command.json` | `C2F8C9CDEF5D0BE86A97109D561140ACF4EB5253CFEE4DCF4CD5313A93D6E61C` |
| `<LOCAL_PHYSICAL_ARCHIVE>/step4b-hand-real-mouse-demo-640x480-auto-2bxs6unm\console.log` *(Attempt 1)* | `1E7A384DCECCF13CEBD57138A1C5329F2E391EF4F851BD42291841934E707A46` |
| `<LOCAL_PHYSICAL_ARCHIVE>/step4b-hand-real-mouse-demo-640x480-auto-2bxs6unm\demo_summary.json` *(Attempt 1)* | `46EF19565A3BE909FF8A0E5830EF04EDC7FB4F0081085AC1906A83F48EFC7BCD` |
| `%LOCALAPPDATA%\E4-step4b-hand-mouse-demo-20261202-a8c3d914.transaction\restored-6b9effa385224162ba766028be3b85a7.json` | `F17A6075CAA6F8B5CB5EB81C8E5881F2CC4483C6B564B55405A5CB1BBAE04CB2` |
| `%LOCALAPPDATA%\E4-step4b-hand-mouse-demo-v2-20261203-d4e7b219.transaction\restored-024c6bcf4a9a48a6b9fe63647a1a82a7.json` | `F17A6075CAA6F8B5CB5EB81C8E5881F2CC4483C6B564B55405A5CB1BBAE04CB2` |
| `%LOCALAPPDATA%\E4-step4b-hand-mouse-demo-v2b-20261203-f8a2c517.transaction\restored-5c9600426ee54734bbf2bac8e493d58d.json` | `F17A6075CAA6F8B5CB5EB81C8E5881F2CC4483C6B564B55405A5CB1BBAE04CB2` |
