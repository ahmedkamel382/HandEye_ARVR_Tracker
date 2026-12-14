# Engineer 4 — Consolidated Final PR #16 Gaze Fixation Investigation Report (v2 — Incorporating Final Engineer 3 Forensic Audit & Closing Disposition)

- **Date:** 2026-12-03
- **Version Relationship:** Supersedes `E4_PR16_FINAL_GAZE_INVESTIGATION_REPORT.md` *(preserved local archive)* (v1, preserved untouched at `SHA-256: 508D5FA16839FD0DC2B3423E5A9BA9069A0D848C26867606AF9A431BE7209AA3`) by incorporating Engineer 3's formal final forensic audit & component-owner closing disposition (`E3_720P_GAZE_INVESTIGATION_CLOSURE_DISPOSITION.md` *(preserved local archive)*, preserved byte-identical at `16,356` B, `SHA-256: 0244C9EB8308E56F479F672FE93E5CE3535C6DE90D4AE3F5960FACE084A130E3`), Engineer 4's independent offline reproduction of Engineer 3's forensic calculations (`e3_forensic_independent_reproduction.json` *(preserved local archive)*), and formal scientific reporting clarifications.
- **Documentation Precedence:** Ahmed Khalid's formal report `E3_720P_GAZE_INVESTIGATION_CLOSURE_DISPOSITION.md` consolidates and supersedes his earlier informal gaze disposition messages for documentation purposes.
- **Pinned Executable & Source Provenance:**
  - Executable: `<LOCAL_PR16_RELEASE_BUILD>/core_engine.exe` (`SHA-256: 17218765C9079D9EAB86AACD59E617FAF75462817E8438E26CB27473D4B0512D`)
  - Source Commit / Tree: `f986383bd8e2631cd0e7aecd6b1d2110af009aa1` / `fc97f76f5ad847f5fd8d9d04938a4bb0be6cff55` (`9/9` pinned models/DLLs verified)
  - 720p Exact CLI: `--filter dsp --os log --hand-forest treelite --blink-mode hybrid --camera 0 --camera-backend msmf --process-all --width 1280 --height 720 --fps 60 --hand-filter 1.2,4,1 --gaze-filter 0.8,6.0,1.5 --seconds 65 --no-hand`
- **Locked Production DSP Parameters (Unchanged):** Gaze Adaptive 1 Euro Filter `(min_cutoff = 0.8, beta = 6.0, d_cutoff = 1.5, reset_gap = 0.25 s)`; `--os log` (real-mouse OFF); `--no-hand`; `--blink-mode hybrid`; `--process-all`.
- **Locked Original Protocol & Scorer Assets (Untouched):** `fixation.py` (`1BAA20AE…`), `qualify.py` (`CF95BEAF…`), `targets.html` (`59AA654D…`), `fixation_plan.md` (`7F1C2777…`), `gaze-cues.wav` (`1927B787…`).
  - Acceptance criteria preserved verbatim: six 2 s windows (`LEFT [6–8, 12–14, 18–20] s`, `RIGHT [30–32, 36–38, 42–44] s`), `>= 25` eligible samples, `boundaries_covered = True`, `0.5 s` wash-in, raw `sd <= 0.010`, **raw `span <= 0.030`**, `|raw slope| <= 0.005`, `|dx| >= 0.15`, `|dy| <= 0.05`, mathematical replay `<= 1e-12`.
- **Standing Governance & Scope State:** `scored_responsiveness_authorized = false`; **gaze physical testing is COMPLETE and CLOSED**; **formal gaze responsiveness is `NOT ESTABLISHED` and CLOSED as a documented project-scope limitation**; PR #17 timing-witness re-review and FAST V2 hand responsiveness remain strictly separate; no Trial 10.

---

## 1. Joint Final Disposition (Engineer 4 & Engineer 3 Component-Owner Closure)

Both Engineer 4 (DSP & Experimental Evaluation) and Engineer 3 (Ahmed Khalid, `@ahmedkamel382`, Gaze Tracking, AI Models & PR #16 Camera Backend) formally record the following approved closure decisions:

1. **Single Supplementary 1280×720 Investigation Accepted & Closed at 1/1:** No additional physical gaze recordings are requested or permitted under the stopping rule.
2. **Primary Operating Mode Retained at `640×480`:** `1280×720` (`921,600` px = exactly `3×` the `307,200` px of `640×480`) did not consistently resolve raw gaze fixation instability while tripling frame-pool memory (`21.1 MB` vs `~7.0 MB`).
3. **Formal Gaze Responsiveness Closed as Documented Limitation:** Formal gaze responsiveness qualification is **`NOT ESTABLISHED`** and is formally **CLOSED as an explicitly documented current-project limitation**.
4. **No Further Physical Gaze Qualification Campaign Essential:** No additional physical gaze recordings or repeat-until-pass attempts are requested within current project scope.
5. **Zero Retroactive Edits:** No retrospective fixation threshold changes, historical verdict changes, or DSP equation/parameter changes (`0.8, 6.0, 1.5` preserved unchanged).
6. **Future Work Boundary:** Specialized gaze sensing and estimation improvements (e.g., infrared corneal-reflection / glint eye tracking, head stabilization, dedicated high-resolution eye-crop estimators, multi-point per-user calibration, and gaze-specific qualification protocols) are documented strictly as **future work**.

### Separate Component Verdicts (Supplementary 1280×720 Investigation)

1. **Infrastructure and recording integrity:** **`VERIFIED PASS`** (`1,951/1,951` frames, `0` evicted/stale/skipped/pyerr, `0` ID gaps, `0` gaps `> 100 ms`, `8/8` pool slots returned, `COMPLETE`, internal pipeline latency `26.31 → 25.67 ms` with zero queue-backlog drift).
2. **Mathematical DSP replay:** **`VERIFIED PASS`** (`1,921` accepted samples, max abs error `1.11e-16` X / `0.0` Y).
3. **Gaze direction and separation:** **`PASS`** (`signed_dx = +0.3406`, `|dy| = 0.00137`).
4. **DSP jitter reduction (reported separately from fixation qualification):** **Verified** (`25.91%` mean SD reduction; SD and coordinate-span reductions across all `6/6` windows).
5. **Raw gaze fixation qualification:** **`FAIL`** (`3/6` passing windows: `LEFT 2/3, RIGHT 1/3`, `0/6 INCONCLUSIVE`).
6. **Formal gaze responsiveness:** **`NOT ESTABLISHED` (CLOSED AS PROJECT-SCOPE LIMITATION)**.
7. **AppData restoration:** **`VERIFIED`** (`restored-faa7f84f2353406ea98223122d04bace.json` + live-disk SHA-256 verification).

---

## 2. Preserved Three-Attempt Inventory, Camera Configuration, Alignment, Blink & Replay

Every original classification is preserved verbatim — Attempt 2's original `qualify.py:67` readiness-anchor exception is **not** replaced by its anchor-62 diagnostic evaluation:

| Property | Attempt 1 (`9tfk63o2`) | Attempt 2 (`5ubaq7da`) | Supplementary 720p (`pq18689m`) |
| :--- | :--- | :--- | :--- |
| **Preserved Classification** | **Formal `FAIL`** (`2/6 PASS`) | **Original `qualify.py:67` Readiness Exception** + separate **Anchor-62 Diagnostic `FAIL`** (`2/6 PASS`) | **Supplementary Investigation `FAIL`** (`3/6 PASS`; closed at `1/1`) |
| **Requested / Negotiated Camera** | `640×480` `--camera-backend auto` → `MSMF` `0x00000016` @ `30.0 FPS` (`luma 109.5, noise 0.46`) | `640×480` `--camera-backend auto` → `MSMF` `0x00000016` @ `30.0 FPS` (`luma 101.7, noise 0.48`) | `1280×720` `--camera-backend msmf` → `MSMF` `0x00000016` @ `30.0 FPS` (`auto_exposure=0, luma 114.7, noise 0.43`) |
| **Queue Policy & Pool** | `process-every-frame`, `pool=8 (~7.0 MB)` | `process-every-frame`, `pool=8 (~7.0 MB)` | `process-every-frame`, `pool=8 (21.1 MB)` (`3×` pixel count & RAM) |
| **Captured / Processed / Submitted** | `1,954 / 1,954 / 1,954` (`0` evict/skip/stale/pyerr) | `1,954 / 1,954 / 1,954` (`0` evict/skip/stale/pyerr) | `1,951 / 1,951 / 1,951` (`0` evict/skip/stale/pyerr) |
| **Cadence & Continuity** | `30.04 Hz`, `0` ID gaps, max gap `93.06 ms`, `0` >100 ms | `30.03 Hz`, `0` ID gaps, max gap `94.88 ms`, `0` >100 ms | `29.9820 Hz` (`65.039015 s`), `0` ID gaps, `min 4.953 / p50 24.344 / p95 63.409 / max 94.192 ms`, `0` >100 ms |
| **Readiness Anchor Outcome** | `anchors=[61, 92]` (both `Filtered`), legacy `OK` | `anchors=[31 (Initialized), 62 (Filtered)]` → legacy `qualify.py:67` `ValueError`; evaluated read-only at `n=62` | `anchors=[60, 89]` (both `Filtered`), `anchor_frame=88`, `anchor_capture_s=12.5389091`, `receipt_to_request_ms=0.1619 ms`, both v2 (`1E1D4DF8…`) and legacy `OK` |
| **PR #4 Alignment (`verify_gaze_recording.py`)** | `alignment_ok = True` (`0` mismatches) | `alignment_ok = True` (`0` mismatches, max diff `5.0e-10`) | `alignment_ok = True` (`1,951/1,951`, `0` mismatches, max diff `[5.00e-10, 5.00e-10]`) |
| **Hybrid Blink v2 Stability** | `41` cal, `1,913` `hybrid_bs_ear`, `0` post-cal recal | `30` cal, `1,924` `hybrid_bs_ear`, `0` post-cal recal | `30` cal, `0` post-cal recal/loss, `1,917` neutral (`state=0`), `4` natural blink frames (`state=3`) all outside windows |
| **Mathematical DSP Replay (`0.8, 6.0, 1.5`)** | `1,913` samples, max `1.11e-16 / 1.11e-16` | `1,924` samples, max `1.11e-16 / 0.0` | `1,921` samples, max `1.11e-16 / 0.0` |
| **Direction & Separation (`PASS`)** | `dx = +0.3214`, `\|dy\| = 0.00074` | `dx = +0.3155`, `\|dy\| = 0.01435` | `dx = +0.3406`, `\|dy\| = 0.00137` |
| **AppData Restoration Receipt** | `restored-8e4b40c1…json` (Verified) | `restored-e65b4ea5…json` (Verified) | `restored-faa7f84f…json` (Verified) |

- **Total Independently Replayed Gaze Samples Across All 3 Sessions:** **`5,758`** accepted frames (`0` mismatches, max abs error **`1.11e-16` X / `1.11e-16` Y**).
- **Prospective Versioned Readiness-Anchor Correction (`gaze_fixation_anchor_v2.py`, `1E1D4DF8…`):** Preserves `anchors[-1]` strictly `Filtered` while allowing preceding confirmation report `anchors[0]` to be `Initialized | Filtered`. Verified by `test_gaze_720p_investigation.py` (`4350756C…`, **`6/6 OK`**) without altering historical verdicts.

---

## 3. Engineer 3 Forensic Audit Findings & Engineer 4 Independent Offline Reproduction (`pq18689m`)

Engineer 4 independently verified Engineer 3's forensic calculations directly against the preserved local raw CSV/trace files using `reproduce_e3_forensic_findings.py` *(preserved local archive)* (`e3_forensic_independent_reproduction.json` *(preserved local archive)*). Engineer 3's reported values and Engineer 4's independently reproduced values are explicitly separated below.

### 3.1 Cryptographic Custody & 14-File Hash Cross-Check

- **Archive Reviewed by Engineer 3 (E3 Reported):** `<E3_REVIEWED_ARCHIVE>/E4_720P_GAZE_INVESTIGATION_20261203.zip.zip`, `710,020` B, `SHA-256: 378B4BCAA8D47F8B6A22C5B007911B03BA70B94C752DB6735E80FED9DB326F0F` (`16` ZIP entries, `14` regular files under `pr16-gaze-fixation-1280x720-msmf-procall-supp-pq18689m/`).
- **Engineer 4 Independent Local Cross-Check (`14/14` Exact Byte & SHA-256 Match):** Every single one of the `14` files in Ahmed's Section 1 manifest (`blink.csv` `B6D2F90F…`, `cadence_report.json` `B1B7786C…`, `command.json` `EA42B45C…`, `comparison_vs_640x480.json` `1B23CD95…`, `console.log` `31F220B6…`, `cue-log.json` `62F1F333…`, `cue-mapping-v2.json` `F37CE372…`, `fixation-results.json` `B2C38080…`, `gaze.csv` `60FC9F22…`, `gaze_720p_investigation_summary.json` `5F1C829C…`, `paired.csv` `E654EA48…`, `recording/COMPLETE` `6FC13DBA…`, `recording/trace.txt` `862E8837…`, `verify_gaze_recording.json` `C3D4C76A…`) matches Engineer 4's local session directory **byte-for-byte (`14/14` exact matches)**.

### 3.2 Subsystem & Signal-Integrity Forensic Cross-Checks

| Verification Item | Engineer 3 Reported (`E3_720P_GAZE_INVESTIGATION_CLOSURE_DISPOSITION.md`) | Engineer 4 Independently Reproduced (`e3_forensic_independent_reproduction.json`) | Agreement |
| :--- | :--- | :--- | :--- |
| **`trace.txt` Accounting** | `1,953` lines (`1` BEGIN, `1,951` `F` `0..1950`, `0` gaps, `1` END `complete=1`) | `1,953` lines, `1,951` rows (`0..1950`), `0` gaps, `complete=1` | **Exact** |
| **Trace Cadence (`dt`)** | Span `65.039015 s`, `29.9820 Hz`, `min 4.953 / p50 24.344 / p95 63.409 / max 94.192 ms`, `0` >100 ms | Span `65.039015 s`, `29.9820 Hz`, `min 4.953 / p50 24.344 / p95 63.409 / max 94.192 ms`, `0` >100 ms | **Exact** |
| **Natural Blink Non-Contamination** | `4` `state=3` frames (`901–904`), `t_rel = +27.1062..+27.1997 s`, all outside all 6 fixation windows | `4` `state=3` frames (`901–904`), `t_rel = +27.1062..+27.1997 s`, `all_blinks_outside_fixation_windows = True` (`0` in-window blinks) | **Exact** |
| **`GazeNative` Algebraic Identity (`1,921` detected rows)** | `max \|abs_yaw - (head_yaw + rel_yaw)\| = 1.000e-7 deg`; `max \|norm_x - clamp01(0.5 + abs_yaw/60)\| = 3.067e-8`; `max \|norm_y - clamp01(0.5 - abs_pitch/60)\| = 3.100e-8` | `max_abs_yaw_err = 1.000e-7 deg`; `max_norm_x_err = 3.067e-8`; `max_norm_y_err = 3.100e-8` | **Exact** |
| **Eye-Corner Width (`1,921` detected rows, `1280×720`)** | Left `49.90 px` (`2D 49.92`, `48.08–52.33`); Right `49.25 px` (`2D 49.33`, `48.39–51.43`); mean horizontal `49.57 px` | Left `49.90 px` (`2D 49.92`, `48.08–52.33`); Right `49.25 px` (`2D 49.33`, `48.39–51.43`); combined horizontal mean `49.57 px` | **Exact** |
| **Empirical `gaze_yaw.dll` Sensitivity (`rel_yaw_deg` vs `sx`)** | All `1,921`: `+197.18 deg/sx` (`r=+0.9999`, `3.977 deg/px`, `0.06629 norm/px`); LEFT `+205.62` (`r=+0.9997`, `4.148 deg/px`); RIGHT `+184.37` (`r=+0.9864`, `3.719 deg/px`) | All `1,921`: `+197.18 deg/sx` (`r=+0.9999`, `3.977 deg/px`, `0.06629 norm/px`); LEFT `+205.62` (`r=+0.9997`, `4.148 deg/px`); RIGHT `+184.37` (`r=+0.9864`, `3.719 deg/px`) | **Exact** |

- **Exact 4 Natural Blink Frames (`blink.csv`, `state=3`, `hybrid_bs_ear`, all during transition between `[18,20]` and `[30,32]`):**
  - Frame `901`: `capture_s = 39.6451283`, `t_rel = +27.1062 s`, `score_l = 0.3605`, `score_r = 0.4844`
  - Frame `902`: `capture_s = 39.7078081`, `t_rel = +27.1689 s`, `score_l = 0.3403`, `score_r = 0.4520`
  - Frame `903`: `capture_s = 39.7231794`, `t_rel = +27.1843 s`, `score_l = 0.3496`, `score_r = 0.4511`
  - Frame `904`: `capture_s = 39.7386315`, `t_rel = +27.1997 s`, `score_l = 0.3502`, `score_r = 0.4483`

### 3.3 Per-Window `head_yaw_deg` & `rel_yaw_deg` Decomposition (Independently Reproduced)

*(Note: Engineer 3's Section 3.1 table used sample SD [`N-1`] for `head_yaw` and `rel_yaw` while `fixation.py` uses population SD [`N`] for `norm_x`. Both sample and population SDs are reported below; every single value reproduces Engineer 3's table to all reported decimal places.)*

| Window (`n`) | Verdict | Raw `norm_x` Pop-SD / Span / Slope | `head_yaw` Sample(Pop) SD / Span / Slope (`deg`) | **`rel_yaw` Sample(Pop) SD / Span / Slope (`deg`)** | `corr(h, r)` | `sx` Span (`equiv. px` on `49.57 px` eye) |
| :--- | :--- | :--- | :--- | :--- | ---: | :--- |
| `LEFT [6,8]` (`59`) | PASS | `0.006257` / `0.022837` (`1.370°`) / `+0.003844/s` | `0.063° (0.062°)` / `0.215°` / `-0.072°/s` | `0.405° (0.402°)` / `1.513°` / `+0.303°/s` | `-0.487` | `0.00755` (`0.37 px`) |
| **`LEFT [12,14]` (`60`)** | **FAIL** | `0.007945` / **`0.034485` (`2.069°`)** / **`-0.008559/s`** | `0.087° (0.087°)` / `0.390°` / `+0.123°/s` | `0.529° (0.524°)` / **`2.363°`** / **`-0.637°/s`** | `-0.607` | `0.01097` (**`0.54 px`**) |
| `LEFT [18,20]` (`60`) | PASS | `0.006826` / `0.028023` (`1.681°`) / `-0.000466/s` | `0.149° (0.148°)` / `0.495°` / `+0.241°/s` | `0.429° (0.425°)` / `1.581°` / `-0.269°/s` | `-0.280` | `0.00847` (`0.42 px`) |
| **`RIGHT [30,32]` (`60`)** | **FAIL** | `0.008434` / **`0.036916` (`2.215°`)** / **`-0.005876/s`** | `0.102° (0.101°)` / `0.461°` / `-0.103°/s` | `0.466° (0.462°)` / **`2.017°`** / **`-0.249°/s`** | `+0.345` | `0.01115` (**`0.55 px`**) |
| **`RIGHT [36,38]` (`59`)** | **FAIL** | `0.009408` / **`0.044912` (`2.695°`)** / **`+0.009877/s`** | `0.160° (0.159°)` / `0.597°` / `+0.245°/s` | `0.491° (0.487°)` / **`2.174°`** / **`+0.348°/s`** | `+0.363` | `0.01279` (**`0.63 px`**) |
| `RIGHT [42,44]` (`59`) | PASS | `0.006786` / `0.029232` (`1.754°`) / `+0.003395/s` | `0.090° (0.089°)` / `0.313°` / `-0.131°/s` | `0.434° (0.431°)` / `1.810°` / `+0.334°/s` | `-0.360` | `0.00879` (`0.44 px`) |

### 3.4 Boundary-Response Observations on the 3 Unfavorable Filtered `|Slope|` Windows (`pq18689m`)

Both Engineer 3's analysis and Engineer 4's independent reproduction on `paired.csv` confirm the exact pre-window raw means and window-boundary `(filtered - raw)` offsets:

- **`LEFT [18,20]` (PASS):** raw slope `-0.000466 /s` → filtered `+0.000857 /s`; `pre-0.5s` raw mean `0.34377` vs window mean `0.34847`; `entry(f-r) = +0.00452 → exit(f-r) = +0.00530` (SD reduced `37.51%`, span `40.84%`).
- **`RIGHT [30,32]` (FAIL):** raw slope `-0.005876 /s` → filtered `-0.008084 /s`; `pre-0.5s` raw mean `0.72098` vs window mean `0.70639`; `entry(f-r) = +0.00575 → exit(f-r) = -0.00447` (SD reduced `20.28%`, span `27.58%`).
- **`RIGHT [42,44]` (PASS):** raw slope `+0.003395 /s` → filtered `+0.004070 /s`; `pre-0.5s` raw mean `0.71955` vs window mean `0.71246`; `entry(f-r) = +0.00564 → exit(f-r) = -0.00004` (SD reduced `31.32%`, span `42.11%`).

---

## 4. Full-Precision 18-Window Results Across All 3 Preserved PR #16 Attempts

Computed directly from full-precision IEEE-754 `fixation-results*.json` files ([combined_18_window_statistics.json](./combined_18_window_statistics.json), `SHA-256: D9459428…`, reused unchanged):

### 4.1 Per-Window Full-Precision Table (`18` Windows)

| Attempt & Window | Target | Verdict | Raw SD | Raw Span | Raw Slope | Filtered SD (% Red.) | Filtered Span (% Red.) | Filtered Slope | Unfav. `\|Slope\|`? |
| :--- | :--- | :--- | ---: | ---: | ---: | :--- | :--- | ---: | :--- |
| Att 1 (`9tfk63o2`) `[6–8]` | LEFT | FAIL | `0.010930` | `0.047269` | `+0.012652` | `0.009060` (-17.10%) | `0.033136` (-29.90%) | `+0.013226` | **YES** |
| Att 1 (`9tfk63o2`) `[12–14]` | LEFT | FAIL | `0.012124` | `0.044926` | `+0.007372` | `0.010112` (-16.60%) | `0.031870` (-29.06%) | `+0.007960` | **YES** |
| Att 1 (`9tfk63o2`) `[18–20]` | LEFT | FAIL | `0.008402` | `0.028836` | `+0.007200` | `0.006840` (-18.59%) | `0.022009` (-23.67%) | `+0.004672` | No |
| Att 1 (`9tfk63o2`) `[30–32]` | RIGHT | PASS | `0.006512` | `0.027198` | `-0.004701` | `0.005147` (-20.95%) | `0.018831` (-30.76%) | `-0.003497` | No |
| Att 1 (`9tfk63o2`) `[36–38]` | RIGHT | PASS | `0.004412` | `0.018679` | `-0.000354` | `0.003865` (-12.40%) | `0.015895` (-14.90%) | `-0.002579` | **YES** |
| Att 1 (`9tfk63o2`) `[42–44]` | RIGHT | FAIL | `0.006769` | `0.032524` | `-0.003217` | `0.004785` (-29.31%) | `0.019376` (-40.42%) | `-0.002777` | No |
| Att 2 (`5ubaq7da`) `[6–8]` | LEFT | FAIL | `0.006285` | `0.030095` | `-0.000531` | `0.004864` (-22.61%) | `0.017514` (-41.80%) | `+0.000224` | No |
| Att 2 (`5ubaq7da`) `[12–14]` | LEFT | PASS | `0.004932` | `0.020484` | `-0.003594` | `0.003245` (-34.20%) | `0.011891` (-41.95%) | `-0.003189` | No |
| Att 2 (`5ubaq7da`) `[18–20]` | LEFT | PASS | `0.005779` | `0.023921` | `+0.004706` | `0.004229` (-26.82%) | `0.022769` (-4.82%) | `+0.005104` | **YES** |
| Att 2 (`5ubaq7da`) `[30–32]` | RIGHT | FAIL | `0.008857` | `0.042525` | `-0.005385` | `0.007543` (-14.84%) | `0.027751` (-34.74%) | `-0.005725` | **YES** |
| Att 2 (`5ubaq7da`) `[36–38]` | RIGHT | FAIL | `0.009360` | `0.029409` | `-0.006853` | `0.007843` (-16.20%) | `0.023253` (-20.93%) | `-0.008987` | **YES** |
| Att 2 (`5ubaq7da`) `[42–44]` | RIGHT | FAIL | `0.009114` | `0.036703` | `+0.006447` | `0.006847` (-24.88%) | `0.026087` (-28.93%) | `+0.004727` | No |
| 720p (`pq18689m`) `[6–8]` | LEFT | PASS | `0.006257` | `0.022837` | `+0.003844` | `0.004461` (-28.69%) | `0.015313` (-32.95%) | `+0.003115` | No |
| 720p (`pq18689m`) `[12–14]` | LEFT | FAIL | `0.007945` | `0.034485` | `-0.008559` | `0.006748` (-15.07%) | `0.025939` (-24.78%) | `-0.007905` | No |
| 720p (`pq18689m`) `[18–20]` | LEFT | PASS | `0.006826` | `0.028023` | `-0.000466` | `0.004265` (-37.51%) | `0.016578` (-40.84%) | `+0.000857` | **YES** |
| 720p (`pq18689m`) `[30–32]` | RIGHT | FAIL | `0.008434` | `0.036916` | `-0.005876` | `0.006724` (-20.28%) | `0.026734` (-27.58%) | `-0.008084` | **YES** |
| 720p (`pq18689m`) `[36–38]` | RIGHT | FAIL | `0.009408` | `0.044912` | `+0.009877` | `0.007281` (-22.61%) | `0.030951` (-31.09%) | `+0.008847` | No |
| 720p (`pq18689m`) `[42–44]` | RIGHT | PASS | `0.006786` | `0.029232` | `+0.003395` | `0.004661` (-31.32%) | `0.016923` (-42.11%) | `+0.004070` | **YES** |

### 4.2 Combined 18-Window Full-Precision Descriptive Summary

*(DSP jitter reduction is reported strictly separately from raw fixation qualification and formal physical responsiveness.)*

| Cohort | Windows (`P/F/I`) | Raw `sd<=0.010` / `span<=0.030` / `\|slope\|<=0.005` | Raw Mean / Med SD | Raw Mean / Med Span | Raw Mean / Med `\|Slope\|` | *Filtered Mean SD* *(Mean Win % / Ratio %)* | *Filtered Mean Span* *(Mean Win % / Ratio %)* | *Unfav. `\|Slope\|` Inc.* |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | ---: |
| **Combined 18 Windows** | `7 / 11 / 0` (`L 4/9, R 3/9`) | **`16/18` / `9/18` / `9/18`** | `0.007730` / `0.007385` | `0.032165` / `0.029752` | `0.005279` / `0.005045` | `0.006029` (**-22.78%** / -22.00%) | `0.022379` (**-30.07%** / -30.42%) | **`9 / 18`** |
| **640×480 (12 Windows)** | `4 / 8 / 0` | `10/12` / `6/12` / `6/12` | `0.007790` / `0.007585` | `0.031881` / `0.029752` | `0.005251` / `0.005045` | `0.006198` (-21.21% / -20.43%) | `0.022532` (-28.49% / -29.32%) | `6 / 12` |
| **1280×720 (6 Windows)** | `3 / 3 / 0` | `6/6` / `3/6` / `3/6` | `0.007609` / `0.007385` | `0.032734` / `0.031858` | `0.005336` / `0.004860` | `0.005690` (-25.91% / -25.22%) | `0.022073` (-33.22% / -32.57%) | `3 / 6` |

---

## 5. Scientific Reporting Clarifications & Final Gaze Limitations

To ensure exact scientific accuracy in graduation reporting without altering Engineer 3's supplied document (`0244C9EB…`, preserved byte-identical), the following clarifications govern this consolidated report:

1. **Exact Resolution Pixel Ratio (`3×`, Not `4×`):** `1280×720` (`921,600` pixels) contains **exactly `3×`** as many pixels as `640×480` (`307,200` pixels), matching the observed `~3×` frame-pool RAM scaling (`21.1 MB` vs `~7.0 MB`). *(Clarifies the phrasing "Quadrupling camera pixels" in Engineer 3's original Section 3.3.)*
2. **Exact Locked Raw Span Threshold (`0.030`, Not `0.033`):** The locked fixation acceptance threshold in `fixation.py` (`1BAA20AE…`) is `raw span <= 0.030` (alongside `raw sd <= 0.010` and `|raw slope| <= 0.005`). *(Clarifies the reference to `0.033` in Engineer 3's original Section 3.3.)*
3. **Scoped Defect Finding (No Unconditional Zero-Defect Claim):** No relevant camera, alignment, Hybrid Blink v2, `GazeNative`, or DSP defects were identified **within the tested conditions and verified components**; this does not constitute an unconditional proof of zero software, camera, or model defects outside tested conditions.
4. **Dominant Observed Contribution (`rel_yaw`):** The per-window `abs_yaw_deg = head_yaw_deg + rel_yaw_deg` decomposition identifies **`rel_yaw` variation** (`2.017°–2.363°` span, `0.249°–0.637°/s` slope in failing windows) as the **dominant observed contribution** to raw horizontal gaze instability, compared with relatively small `head_yaw` variation (`0.390°–0.597°` span).
5. **Plausible Contributing Mechanisms (Not Individually Isolated Causal Proof):** Natural involuntary fixational drift, iris-landmark estimation uncertainty, and fixed-ROI `FaceLandmarker` model input resizing are **plausible contributing mechanisms**. The current recordings do **not** independently isolate their individual causal shares or establish an irreducible hardware ceiling.
6. **Empirical Coordinate Sensitivity (Not Physical Eye-Movement or Sensor-Error Measurement):** The estimated `3.977 deg/px` (`~3.98 deg/px`) sensitivity and equivalent `0.54–0.63 px` variation across a `49.57 px` eye-corner width represent **empirical coordinate sensitivity** of the `gaze_yaw.dll` mapping on `sx`, **not** independently measured physical eye movement or ground-truth optical sensor error.
7. **Unfavorable Filtered `|Slope|` Observations & Boundary-Response Interpretation:** Unfavorable `|filtered_slope| > |raw_slope|` increases occurred in `3/6` 720p windows and `9/18` combined windows and are preserved transparently. The causal 1 Euro filter's boundary response to pre-window levels and slow drift (`pre-0.5s` raw mean vs window mean, entry/exit `f-r` offsets) is a **supported interpretation**, without claiming unperformed frequency-domain spectral attenuation measurements.
8. **Internal Software Latency vs. Physical End-to-End Gaze Responsiveness:** Internal software processing metrics (`20.24 ms` mean gaze AI time, `25.67–26.31 ms` internal pipeline latency, `83.1 ms` max) measure **internal software pipeline execution only** and must **not** be represented as physical end-to-end gaze responsiveness.
9. **Preservation of All Unsuccessful Qualification Results:** All three PR #16 gaze attempts (`9tfk63o2` formal `FAIL`, `5ubaq7da` original `qualify.py:67` readiness-anchor exception + separate anchor-62 diagnostic `FAIL`, `pq18689m` supplementary `FAIL`) remain preserved untouched; **formal gaze responsiveness remains `NOT ESTABLISHED` and CLOSED as a documented project-scope limitation**.

---

## 6. Final Evidence Package & Provenance Links

- **Preserved Unchanged Engineer 3 Closure Report:** `E3_720P_GAZE_INVESTIGATION_CLOSURE_DISPOSITION.md` *(preserved local archive)* (`16,356` B, `SHA-256: 0244C9EB8308E56F479F672FE93E5CE3535C6DE90D4AE3F5960FACE084A130E3`)
- **Independent Forensic Reproduction JSON:** `e3_forensic_independent_reproduction.json` *(preserved local archive)*
- **Full-Precision 18-Window Statistics JSON:** [combined_18_window_statistics.json](./combined_18_window_statistics.json) (`SHA-256: D94594286C692B6E166CE056DB4F1157E94529308A277B1063C1E28BE0EDEC17`)
- **v2 Complete Cryptographic Manifest:** `artifact_sha256_manifest_v2.json` *(preserved local archive)*
- **Updated Final Evidence Package ZIP (v2 With E3 Disposition):** `E4_PR16_Final_Gaze_Investigation_Evidence_Package_v2_With_E3_Disposition.zip` *(preserved local archive)*
- **Preserved Earlier v1 Evidence Package ZIP (Untouched):** `E4_PR16_Final_Gaze_Investigation_Evidence_Package.zip` *(preserved local archive)* (`SHA-256: DB8D94A1A62C0B6CFDE1306D3D046EE7C9CFFFDEBBC78AEB794C962EFA26A863`)
