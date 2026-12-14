# Engineer 4 — Historical Cross-Team Verification, Physical Milestones & Disposable Supervisor Summary

- **Author Role:** Engineer 4 (`Basselad`) — DSP Filtering, Experimental Evaluation & Integration Verification
- **Purpose:** Publication-safe consolidated summary of historical verification workstreams preserved in local evidence archives (cross-team PRs #3–#12 & #15–#16 verification, H1/H2 readiness, physical Experiments 6A/6B/7, and disposable Windows Supervisor Candidate 02).
- **Governance Note:** Historical evidence only. Does not modify production code, DSP parameters (`Hand 1.2/4.0/1.0`, `Gaze 0.8/6.0/1.5`), frozen baselines, or any historical experiment verdict.

---

## 1. Cross-Team Integration Verification (PRs #3–#12 & PR #16)

### A. Integrated PR #3–#12 Verification Campaign (`2026-11-28` – `2026-11-29`)
- **Verified Integrated Basis:** Candidate commit `db4efebf17dd6707cb82c53e7e6a6adee1dc6257` / merged `origin/first-full-working-demo` commit `56cb628aadcec0be99b4f281e4b356296a910545`, tree `0f6105bc8be0d23f59c20920a67bfa2bc858722b`.
- **DSP Subtree Protection:** `dsp_filter/` subtree hash `9d7f0afa5b33ae460a9a150c9e7d42965f1e94c5` verified `0` bytes diff vs baseline `f29b3e53f2b655b2ec80e6f407636beafca1e3aa`.
- **Pinned Pre-PR#16 Release Binary:** `core_engine.exe` SHA-256 `3E867D5279003743B297C6BC607ABAA4DCFE0350CA3DE05D8C3282A44D38C0B2` (`4,629,504` B).
- **Executed Offline Verification Suites (Release & Debug):**
  - CTest full suites: **`8/8 PASS`** (Debug and Release)
  - `dsp_filter_tests.exe`: **`60/60 PASS`** (includes `hand_gaze_state_independence`, `xy_state_independence`, analytical canonical reference, 1,000,000-observation stress test)
  - `dsp_trace_recorder_tests.exe`: **`13/13 PASS`** (`4,520` checks)
  - `core_dsp_adapter_tests.exe`: **`9/9 PASS`** (`47` checks)
  - `core_unit_tests.exe`: **`24/24` – `25/25 PASS`** (`2,688` checks)
  - `os_integration_tests.exe`: **`128/128` – `130/130 PASS`**
  - `os_integration_capi_tests.exe`: **`10/10 PASS`**
  - Tester & Smoother parity: **`179/179` Tester**, **`8,000/8,000` Smoother parity**, **`3,000/3,000` gaze + `3,000/3,000` hand** parity
  - Offline Python evaluation suites: **`138/138` (`156` subtests) PASS** under `dsp_filter/evaluation/`

### B. PR #15 Official Review & PR #16 Isolated Release Integration (`2026-11-30` – `2026-12-01`)
- **PR #15 (`engineer2/pr14-clean`, head `058b0c43844de01c54e6159ed9e8bc54b45f941c` -> merged `95ef3d55047fbf07ad37303b3080ef25a4380055`):**
  - Formally **`APPROVED`** by `Basselad` (`pullrequestreview-6120504988`, `2026-11-30T21:02:56Z`) after verifying byte-identical E2 V5 scorer (`check_protocol_readiness_exact.py`, blob `2c18e957f7a62f6262e832ec7d3fce93dca4cfba`, SHA-256 `6B37875DB7C7E51600272830A4B1BE345EEED9126048A45B2BCE71A3C04ADDDC`), `5/5` `py_compile`, `--self-test` pass, and zero production changes.
- **PR #16 (`f986383bd8e2631cd0e7aecd6b1d2110af009aa1`, tree `fc97f76f5ad847f5fd8d9d04938a4bb0be6cff55`):**
  - Isolated Release executable built and pinned: `core_engine.exe` SHA-256 `17218765C9079D9EAB86AACD59E617FAF75462817E8438E26CB27473D4B0512D` (`4,638,208` B).
  - Offline regressions: **`8/8` CTest Release (`198.56 s`)**, `60/60` DSP, `13/13` recorder, `9/9` adapter, `25/25` core unit, `130/130` OS integration, `10/10` C API, `122/122` `ai_pipeline/gaze_intent/tests`, `138/138` evaluation tests, `36/36` E4 contract verifier unit tests.

---

## 2. Camera Preflights, Pilots, H1 & H2 Readiness Milestones (`2026-11-29` – `2026-11-30`)

| Milestone | Session ID | Config / Build | Key Measured Metrics | Verdict |
|---|---|---|---|---|
| Camera Preflight #1 | `camera-dzrs5hcj` | `1280×720 MJPG` DShow | `19.9477 FPS`, max gap `72.01 ms`, `0` gaps `> 100 ms` | **PASS (Camera-only)** |
| Exp 1 Pilot #1 | `main-hand-unscored-__f83_79` | `1280×720 YUY2` (Release `3E867D52…`) | `203` frames, `10.0393 Hz`, `66/202` gaps `> 100 ms`, `[3,5)` `n=20 < 25` | **FAIL (Insufficient cadence)** |
| Camera Preflight #2 | `camera-gtlihjf4` | `640×480 YUY2` DShow | `398` frames, `19.9465 FPS`, max gap `66.54 ms`, `0` gaps `> 100 ms` | **PASS (Camera-only)** |
| Exp 1b Pilot #2 | `main-hand-640x480-unscored-5tk83jwn` | `640×480 YUY2` (Release `3E867D52…`) | `401/401` valid Neutral, `19.9594 Hz`, max gap `69.24 ms`, `0` gaps `> 100 ms`, `[3,5)` `n=40`, `SD=0.000654` | **PASS (H1 cadence sufficient)** |
| **Exp 2 — H1 Unscored FAST** | `main-h1-640x480-unscored-ap6rc50c` | `640×480 YUY2` (Release `3E867D52…`), 55 s | `1,100/1,100` valid Neutral, `19.9671 Hz`, max gap `69.36 ms`, `0` gaps `> 100 ms`; E2 V5 `PASS` (Baseline + Leg 1 `301.70–400.89 ms` + Leg 2 `350.70–445.64 ms`); independent `(1.2,4.0,1.0)` replay **`0.0 / 0.0`** | **`VERIFIED PASS`** |
| **Exp 2b — H2 Readiness** | `h2_readiness_verification.json` | Offline Release Identity Gate | `33/33` exact SHA-256 artifact pins verified, clean Git tree `0f6105bc…`, E2 V5 scorer pin, audio PCM pins, bit-exact H1 replay | **`VERIFIED PASS` (Offline)** |

---

## 3. Physical Tracking Loss & Recovery (Exp 6A & Exp 6B) and Dual-Channel Independence (Exp 7)

### A. Experiment 6A — Physical Hand Tracking Loss & Recovery (`VERIFIED PASS`, `2026-11-30`)
- **Session ID:** `main-hand-loss-recovery-640x480-f7gx5gr8` (Release `3E867D52…`, `640×480 YUY2`, 35 s, `--no-gaze --filter dsp --os log --hand-filter 1.2,4,1`).
- **Verifier:** `historical_evidence/verifiers/verify_hand_loss_recovery.py` (SHA-256 `77c8943127325c50ba80de4e80e42f91f1d313fe696a16c0110e5a15329f455a`; offline unit test suite `9/9 PASS`).
- **Verified Metrics (`7/7` contracts PASS):**
  - `701/701` stored (`COMPLETE`, `overflow=0`, `evicted=0`, `stale=0`, `19.9630 Hz`, max gap `67.14 ms`, `0` gaps `> 100 ms`).
  - `Tracked = 442` (`Initialized: 3`, `Filtered: 439`), `Held = 12` (`6 + 6`), `Lost = 247` (`127 + 120`).
  - **Episode 1** (`6.719 s` measured occlusion vs `3.5 s` intended cue window; `+0.3402` X / `0.3415` 2D spatial jump): exact `6` consecutive `Held` (`miss 1..6`, `dsp_called=0`, cached filtered point `(0.482086, 0.775029)` republished verbatim) → 7th miss `Lost` (`reset_count=1`, `published=0`) → `126` further `Lost` (`reset_count=0`) → reacquired `Initialized` at `(0.822298, 0.745702)` with `abs_err = [0.0, 0.0]` (zero pre-loss pull).
  - **Episode 2** (`6.352 s` measured occlusion; `-0.4975` X / `0.5919` 2D spatial jump): identical `6` `Held` → 7th miss `Lost` (`reset_count=1`) → `119` `Lost` (`reset_count=0`) → reacquired `Initialized` at `(0.332551, 0.968413)` with `abs_err = [0.0, 0.0]`.
  - Independent `(1.2, 4.0, 1.0)` mathematical replay across all `442` Tracked + `12` Held + `247` Lost frames: `0` status mismatches, **`max_abs_err_x = 0.0`, `max_abs_err_y = 0.0`**.

### B. Experiment 6B — Physical Gaze Tracking Loss & Recovery (`VERIFIED PASS`, `2026-11-30`)
- **Session ID:** `main-gaze-loss-recovery-640x480-pcbpjh34` (Release `3E867D52…`, `640×480 YUY2`, 38 s, `--no-hand --blink-mode hybrid --filter dsp --os log --gaze-filter 0.8,6,1.5`).
- **Verifier:** `historical_evidence/verifiers/verify_gaze_loss_recovery.py` (SHA-256 `5c3a9658a4d2a68dea4964ff460620ca126ede2619c246e63b31a7ee6578f94e`; offline unit + real-data test suite `11/11 PASS`).
- **Verified Metrics (`7/7` contract groups PASS):**
  - `862/862` stored (`COMPLETE`, `22.6339 Hz`, max gap `68.62 ms`, `0` gaps `> 100 ms`), PR #4 `verify_gaze_recording.py` `alignment_ok = True` (`max_abs_diff = 4.98e-10`).
  - `30` startup `calibrating` frames → `605` active `hybrid_bs_ear` frames (`Initialized: 3`, `Filtered: 602`), `257` `Lost` (`30` cal + `106` Ep 1 + `121` Ep 2), **`Held = 0`**, **`post_cal_recalibration_rows = 0`**.
  - **Episode 1** (`4.0134 s` / `106` Lost frames; `+0.1953` X jump) & **Episode 2** (`4.6057 s` / `121` Lost frames; `-0.4117` X jump): immediate `Lost` (`reset_count=1`, `published=0`, `detector_mode=invalid`), `0` repeated resets on subsequent `Lost` frames, `base_ear_l/r` frozen exact during each loss (`(0.305245, 0.304546)` Ep 1; `(0.299543, 0.297092)` Ep 2), immediate `hybrid_bs_ear` reacquisition with `Initialized == raw` (`abs_err = [0.0, 0.0]`).
  - Independent `(0.8, 6.0, 1.5)` mathematical replay across all `605` active + `257` Lost frames: `0` status mismatches, **`max_abs_err_x = 2.22e-16`, `max_abs_err_y = 3.33e-16`**.

### C. Experiment 7 — Physical Dual-Channel Hand/Gaze Independence (`VERIFIED PASS`, `2026-12-02`)
- **Session ID:** `pr16-dual-channel-indep-640x480-auto-v3-r9u1omlo` (PR #16 Release `17218765…`, `640×480 --camera-backend auto` -> `MSMF`, `policy=latest-only`, 56 s, both hand & gaze enabled).
- **Verifier:** `historical_evidence/verifiers/verify_dual_channel_independence_pr16_v3.py` (SHA-256 `caca931a95779ac11d903fa78e9b9cb1cebe3410d551f282181e9faf9449d236`; offline test suite `9/9 PASS`).
- **Verified Metrics (`5/5` contracts PASS):**
  - Exact accounting (`accounting_ok = True`): `captured = 1,684`, `processed = 1,545`, `evicted = 0`, `skipped = 0`, `stale = 139`, `pyerr = 0`, `pool_slots = 8/8` (`strict_capture_complete = False` and `strict_zero_stale_and_skipped = False` explicitly disclosed).
  - Sustained cadence `27.5382 Hz`, max gap `88.91 ms`, `0` gaps `> 100 ms`; exact `1,545 == 1,545` `gaze.csv`/`blink.csv` parity; `0` post-calibration recalibrations.
  - Phase 4 (Hand-only loss, `sec 33–37`): `5` consecutive 1 Hz hand-lost lines while `139/139` per-frame gaze rows remained `100%` tracked.
  - Phase 5 (Face-only loss, `4.4604 s`, `131` invalid gaze frames): `base_ear_l/r` frozen exact at `[0.281795, 0.280891]` while `4/4` 1 Hz lines showed hand continuously tracked (`0.41–0.46`); immediate recovery in `hybrid_bs_ear`.
  - **Architectural Limitation Explicitly Preserved:** Production `--dsp-record-dir` requires single-channel mode (`use_hand ^ use_gaze`); simultaneous per-frame post-DSP mathematical replay of both channels in one live dual-channel run is not supported and is not claimed.

---

## 4. Disposable Windows Supervisor Candidate 02 Verification (`2026-12-03` – `2026-12-04`)

- **Archive Identity (Preserved Locally):** `E5_WINDOWS_FAST_V2_SUPERVISOR_REVIEW_02.zip` (SHA-256 `d2abea9b437fb0f3aa47f8645276d23805232b6d9048f3e3b482707a6779964ef`).
- **Frozen Timing Lab Baseline (Preserved Locally):** `E4_OFFLINE_TIMING_LAB_v0.2_CONTRACT_v1.1_20261203.zip` (SHA-256 `032985c2559dc615e5159c7cc4d9a2232c19100a2bf14dd31c90f6794848292b`).
- **Verified Results:**
  - Offline test suite: **`41/41 PASS`** inside disposable temp/lab directories.
  - Human-visible interactive stop verification: **`8.672 s`** clean stop check (preserved evidence hash `14235cad…`).
  - Engineer 5 Scoped Approval: recorded in preserved local response `E5_SUPERVISOR_REVIEW_02_RESPONSE.md` (`SHA-256: 4332a3c74a4f3474d61f8efec642661bf97489056775c102883692492184dd15`) — strictly limited to the **disposable Windows lab supervisor** (does NOT authorize native `core_engine.exe` execution, genuine AppData operations, Engineer 5 pre-run exact-byte bound-supervisor approval, or Final Engineer 5 Item 3 operational acceptance).
- **Superseded by Prospective Unbound Native-Binding Design:** `../native_binding_unbound_candidate02/` (`NATIVE_EXECUTION_ENABLED = False`, `KNOWN_FOLDER_PROBING_ENABLED = False`) carries forward the safety architecture for future post-merge native binding.
