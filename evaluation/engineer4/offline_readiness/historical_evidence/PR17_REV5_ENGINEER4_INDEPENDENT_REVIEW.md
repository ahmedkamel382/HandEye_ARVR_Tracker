# PR #17 Rev 5 — Independent Engineer 4 Technical Review

- **Date:** 2026-12-06
- **Reviewer:** Engineer 4 (DSP Verification & Physical Evaluation — Antigravity independent verification)
- **Repository:** `ahmedkamel382/HandEye_ARVR_Tracker`
- **Pull Request:** `https://github.com/ahmedkamel382/HandEye_ARVR_Tracker/pull/17` (`state=open`, `merged=false`, `mergeable=true`, `mergeable_state=clean`, `commits=5`, `changed_files=4`)
- **Branch:** `feat/e1-core-engine-timing-witness-v1`
- **Reviewed Rev 5 Head Commit:** `0647f5dda5891f98bae7ad6956b234e9568028f1`
- **Reviewed Rev 5 Tree:** `965dc0ee8faec107bf5ae46654e3a5264eaa9f16`
- **Previously Reviewed Rev 4 Commit / Tree:** `75593b1d6838bfe761989e3bcbbdf84e29b2c777` / `a353a17b22e2c1f8a7cabf946ee7f0f822881493` (Official E4 `CHANGES_REQUESTED` review `#6180540383`)
- **Official Integration Base (`first-full-working-demo`):** `95ef3d55047fbf07ad37303b3080ef25a4380055` / Tree `29020b14a1a46b723daf676d3937d7ae8e9c4755`
- **GitHub Actions CI (Run `47234692229` on exact head `0647f5dd`):** `completed / success` (`C++ Engine, Parity & E2E Pipeline`: `success`; `Python Suites & Asset Checks`: `success`)
- **Evidence Directory:** `<LOCAL_EVIDENCE_ROOT>/E4_PR17_Rev5_Independent_Review_2026-12-06`

> **Governance & Safety Notice:** This is an independent read-only technical review and deterministic test verification. No GitHub review, merge, or push was submitted. No production C++, DSP parameters, frozen contracts/tools, supplied RAR files, or approved Candidate 02 files were modified. `core_engine.exe` was **never executed**, the webcam was **never opened**, genuine `%APPDATA%` was **never touched**, and real-mouse control was **never activated**. The proposed B4B Lifecycle Chronology Addendum (`v1.1-A1`) remains **unsigned and prospective**; it is **not** adopted by this review.

---

## 1. Executive Summary & Overall Engineer 4 Technical Recommendation

### Overall Engineer 4 Recommendation
**`Technically acceptable subject to explicit prospective contract agreement and clearly identified prerequisites`**

1. **Native C++ PR #17 Rev 5 (`0647f5dd`) is technically sound — ZERO C++ defects were found.**
   - The `StopEligibility` (`2 + 58 + 4` packed atomic min-CAS) architecture, `notifyCaptureFault()`, `recordSignalAndStopWithHook()`, `resolveActiveExitCode()`, and `advancePastQpcTickBounded()` cleanly close all three Rev 4 pre-CAS B4A counterexamples (`B4A_1`, `B4A_2`, `B4A_3`), preserve post-CAS protection (`B4A_4`), eliminate the illegal `(duration_elapsed, exit_code=3)` pair, preserve earlier stop-transition timestamps (`B4B`), preserve all B1/B2/B3 fixes, close Engineer 5's teardown QPC spin observation, and keep all protected DSP, Core, and OS paths 100% invariant (`0` bytes changed).
   - No further C++ code changes are required on PR #17 Rev 5.
2. **Formal Engineer 4 `APPROVE` on PR #17 MUST await three explicit non-C++ prerequisites:**
   - **Prerequisite 1 (Contract Addendum v1.1-A1 Targeted Corrections + Explicit E1/E4 Agreement):** Before signing/adopting `E1_E4_PROPOSED_LIFECYCLE_CHRONOLOGY_ADDENDUM_V1_1_A1.md`, three written text corrections are required:
     1. **Clause 4 (Mixed-Owner Schedule F — Material Contract/Validator Mismatch Proven on Actual Rev 5 Output):** Clause 4 currently restricts `g_run_false_qpc < timer_stop_qpc` exclusively to `shutdown_reason == "signal_interrupt"` and explicitly prohibits it for `source_lost`, `frame_format_changed`, `ai_done`, and `tray_exit`. Independent C++ Schedule F proves that when `source_lost` (or another non-`g_run`-lowering fault) occurs at `T1`, an async `CTRL_BREAK` lowers `g_run` at `T2 > T1`, and main wakes at `T3 > T2`, Rev 5 C++ truthfully emits `shutdown_reason="source_lost"`, `process_exit_code=3`, `g_run_false_qpc = T2 < timer_stop_qpc = T3`, and `observed_stop_signals = [source_lost@T1, signal_interrupt@T2]` with `signal_subtype="CTRL_BREAK"`. Feeding this exact Rev 5 wire JSON into `proposed_b4b_chronology_validator.py` raises `ValueError: source_lost MUST satisfy timer_stop_qpc <= g_run_false_qpc <= cap_join_qpc (no general exception)`. Clause 4 must gate the `g_run_false_qpc < timer_stop_qpc` branch on **corroborated asynchronous `g_run`-transition ownership** (`signal_interrupt` present in `observed_stop_signals` with `qpc_ticks == g_run_false_qpc` and valid `signal_subtype`), not solely on `shutdown_reason == "signal_interrupt"`.
     2. **Clause 3 (`hotkey_f9` inequality — Schedule G1):** Change `timer_stop_qpc = g_run_false_qpc` to `timer_stop_qpc <= g_run_false_qpc` (matching `proposed_b4b_chronology_validator.py:286` and Schedule G1, where F9 records `timer_stop` and is preempted by an async signal winning `g_run.CAS` before `transitionGRunFalseFromProducer`).
     3. **Clause 10 (`50 ms` dequeue timeout):** Clarify that `50 ms` is the `wait_dequeue_timed` timeout, not a hard upper bound on OS scheduling / main-thread wakeup latency.
   - **Prerequisite 2 (Companion Validator Revision & Mandatory Composition Framing):** `proposed_b4b_chronology_validator.py` must **not** be presented or deployed as a standalone qualification gate. Before adoption, it must either be restricted explicitly to a chronology-only helper (renaming `eligible: true` to e.g. `chronology_valid: true`) composed strictly with frozen `contract_wire.check_lifecycle()` + `anchor_stats()` + prospective `recorder_refusal.py`, and fixed for the independently reproduced adverse gaps **V1** (`mid` anchor / `steady_clock_source` / `steady_rel_s`), **V2** (`duration_elapsed` + `rc=4` / `recorder_complete=False` / missing `counts` / `final_capture > cap_join`), **V3** (earliest-reason primary arbitration in `observed_stop_signals`), **V5** (non-empty `capture_bounds` / `final_result_submit` / non-zero `counts` on `pre_ready_abort`), and **Schedule F** (mixed-owner `signal_interrupt` corroboration).
   - **Prerequisite 3 (Direct Original Engineer 5 Rev 5 Approval Artifact):** Obtain and archive Engineer 5's direct original Rev 5 OS Integration & Tester Safety approval document; only Ahmed's relayed summary is present in `PR17_Rev5_Shutdown_Fixes.rar`.

---

## 2. Ten Explicit Independent Verdicts

| # | Evaluation Area | Explicit Verdict | Scope / Qualification |
|---|---|---|---|
| **1** | **B4A Native Correction** | **VERIFIED PASS** | All three Rev 4 pre-CAS races (`B4A_1`, `B4A_2`, `B4A_3`) closed deterministically; post-CAS protection (`B4A_4`) preserved; Schedules A–D, G–I verified in C++ on `0647f5dd`. |
| **2** | **B4B Proposed Normative Semantics (`v1.1-A1`)** | **PARTIALLY VERIFIED (CLARIFICATIONS REQUIRED BEFORE ADOPTION)** | Unsigned & prospective. Core `signal_interrupt` async-owner principle is sound, but **Clause 4 contradicts truthful Rev 5 Schedule F mixed-owner output**, **Clause 3 writes `=` instead of `<=` for Schedule G1 (`hotkey_f9`)**, and **Clause 10 overstates `50 ms` as a latency bound**. |
| **3** | **B4B Companion Validator & Qualification Composition** | **VERIFIED FAIL AS STANDALONE GATE; PARTIALLY VERIFIED ONLY WHEN COMPOSED + REVISED** | Supplied `19/19` tests pass (Py 3.11 & 3.13, normal & `-O`), **but** standalone validator rejects truthful Rev 5 Schedule F JSON and accepts adverse mutations **V1, V2, V3, V4 (uncorroborated), V5**, `recorder_complete=False/None`, missing `counts`, `final_capture > cap_join`, and forged `steady_clock_source`/`steady_rel_s`. Frozen `contract_wire` catches V1 & V2; `recorder_refusal.py` catches V4 & V5. |
| **4** | **B1 / B2 / B3 Regression Preservation** | **VERIFIED PASS** | Verified via Rev 5 `timing_witness_tests` (`16/16` functions, `ALL PASSED`), verbatim `shutdown_probe.cpp`, `boundary.cpp`, `signal_probe.cpp` + `signal_test.py`, and Schedule H in-flight drain. |
| **5** | **Actual Stop-Transition Ownership Semantics** | **VERIFIED PASS (C++), CONTRACT GAP (CLAUSE 4)** | C++ preserves true first `g_run` `true -> false` transition owner (`first_stop_transition_qpc_`, `pre_cas_qpc` strict lower bound when main wins, `sig_qpc` when signal wins, `hotkey_f9` when F9 wins, fallback for frozen `aiBody()` `'q'`). Addendum Clause 4 conflated primary stop reason with `g_run`-transition owner. |
| **6** | **Exit-Code Coherence (`resolveActiveExitCode`)** | **VERIFIED PASS** | Eliminates Rev 4 illegal `(duration_elapsed, rc=3)`. Verified `source_lost -> 3`, `duration_elapsed` + post-CAS `SourceLost -> 0`, `frame_format_changed -> 0`, `signal_interrupt -> 0`, `hotkey_f9 -> 0`, `recording_incomplete -> 4` (except `source_lost` remains `3`), pre-ready refusal path unchanged (`writePreReadyFailure` -> `4`). |
| **7** | **Raw Synthetic Evidence Validation (4 Archived Attempts)** | **VERIFIED PASS (SYNTHETIC ONLY — 0 FORMAL SEGMENTS)** | All 4 archived synthetic fake-AI attempts independently inventoried, hash-checked (`45/45` RAR manifest), and recalculated with exact match on counts, QPC ticks, `timer_elapsed_s`, `drain_duration_ms`, anchors (`duration_55s_recorded` passes frozen `anchor_stats` & `check_lifecycle` & 1,634-row trace import), and RC4-01 (`rc4_pre_ready_collision` passes `recorder_refusal.recognize()` in Py 3.11 normal & `-O`). Not formal physical evidence. |
| **8** | **Protected DSP / Core / OS Behavior & Invariance** | **VERIFIED PASS** | `0` bytes diff on all 10 protected paths; `aiBody()` (`11,765` B) & `openSource()` (`4,133` B) 100% byte-identical vs base `95ef3d55`; Hand `(1.2, 4.0, 1.0)` & Gaze `(0.8, 6.0, 1.5)` unchanged; `0` banned OS/AppData/SendInput symbol hits; `4/4` safe CTests PASS (`dsp_filter_tests` 60/60, `dsp_trace_recorder_tests` 13/13 [4,520 checks], `timing_witness_tests` 16/16, `core_dsp_adapter_tests` 9/9 [47 checks]); `0` unbounded QPC loops in `timing_witness.hpp`. |
| **9** | **RC4-01 Preservation** | **VERIFIED PASS** | Prospective RC4-01 `6/6` tests PASS (Py 3.11 normal & `-O`); direct `recorder_refusal.recognize()` on archived Rev 5 `rc4_pre_ready_collision` returns `pre_ready_recorder_collision`, `eligible=False`, `formal_qualified_segments=0`, `scored_responsiveness_authorized=False` (normal & `-O`); sentinel `a69f262d…` intact; rejects V5 (`missing or populated pre-ready field`). |
| **10** | **Engineer 5 Approval Scope & Original-Document Availability** | **PARTIALLY VERIFIED (RELAYED ONLY — ORIGINAL UNATTACHED)** | Relayed scope (OS Integration & Tester Safety only on `0647f5dd`, `130/130`, `10/10`, `3/3`, `179/179`, AppData untouched, `APPROVED`) is accurately bounded and does **not** cover E4 DSP/chronology/contract approval; however, Engineer 5's direct original Rev 5 report was **not attached** in the RAR and therefore could **not** be independently inspected or hash-verified. |

---

## 3. Archive, Git, CI & Independent Build Provenance

### 3.1 Supplied RAR & 45/45 Manifest Verification
- **Archive:** `PR17_Rev5_Shutdown_Fixes.rar` (`137,002` bytes, SHA-256 `9755d6984cc5c8863c80879fd20d0b6f138210863bb7b90f6b7d5c5209fcd35f` — **EXACT MATCH**).
- **Extraction:** `47` regular files total; **`45/45`** manifest-listed files verified (`863,275` bytes, `0` mismatches); only `MANIFEST_SHA256.txt` (`6,095` B, `96730b8809c441e825f6d635d6e1d36b228661f107484f26b3b09c6f894b28a7`) and `PR17_REV5_HANDOVER.md` (`30,132` B, `90f68f6ea2d5fb3e014e5509f11a9507120e3745f643e6122ab0ab4d93640a9fe`) excluded as declared.
- **Key Addendum Files Verified:**
  - `b4b_addendum/E1_E4_PROPOSED_LIFECYCLE_CHRONOLOGY_ADDENDUM_V1_1_A1.md`: `14,255` B, `a6516eaaa1417d57b6659e834406e2e45f1289bf4b8019728822750a691e2736`.
  - `b4b_addendum/proposed_b4b_chronology_validator.py`: `15,839` B, `7abd47949788b5df620cc44e6574c0c607b157a6258380b59c97a9483b72409f`.
  - `b4b_addendum/test_proposed_b4b_chronology.py`: `15,736` B, `c8dc70f21923632e10e3684152218c980cf92d57c90e1c67c10935d5e1320c2c`.

### 3.2 Incremental & Total PR #17 Diff Scope
- **Incremental Rev 4 -> Rev 5 (`75593b1d..0647f5dd`):** Strictly `3` files (`+694 / -111` lines):
  - `core_engine/include/timing_witness.hpp` (`381` changed lines)
  - `core_engine/src/main.cpp` (`26` changed lines)
  - `core_engine/tests/test_timing_witness.cpp` (`+398` lines)
- **Total PR #17 (`95ef3d55..0647f5dd`):** Strictly `4` files (the `3` above + `core_engine/tests/CMakeLists.txt`). `git diff --check` exited `0`.
- **Protected Path Invariance (`0` bytes changed):** `core_engine/src/dsp/`, `core_engine/include/dsp/`, `core_engine/src/os_bridge.cpp`, `core_engine/include/os_bridge.hpp`, `core_engine/src/dsp_trace_recorder.cpp`, `core_engine/include/dsp_trace_recorder.hpp`, `ai_models/`, `os_integration/`, `tester/`, `experiments/`.

### 3.3 Independent Isolated MSVC x64 Release Build & Safe Unit CTests
- **Local Toolchain:** MSVC `19.51.36260.0` (vs Ahmed's MSVC `14.52.37025`), CMake `4.3.1-msvc1`, Ninja `1.13.2`, OpenCV `4.12.0`, pybind11 `3.1.0`, shared PR #16 `vcpkg_installed` (`status` SHA-256 `88459f89cead33db48951bc92d20eda6193d54f49626da56b434efdf97f8fea9`).
- **Build Outcome:** `BUILD_EXIT=0`, `0` compiler warnings, `0` errors.
- **Local Isolated `core_engine.exe` (NEVER executed):** `4,695,040` bytes, SHA-256 `a736694f1d7fd5f6c6b2d19d42259f0a8dffea203be17546180979dd27bc693f` (expected toolchain delta vs Ahmed's `4,702,208` B / `6356cf8c…`).
- **Focused Safe CTest Suite (`4/4 PASS` in `1.11 s`):**
  1. `dsp_filter_tests`: **`60/60 PASS`** (`0.18 s`)
  2. `dsp_trace_recorder_tests`: **`13/13 PASS` (`4,520` checks)** (`0.25 s`)
  3. `timing_witness_tests`: **`16/16` test functions `ALL PASSED`** (`0.49 s`)
  4. `core_dsp_adapter_tests`: **`9/9 PASS` (`47` checks, `0` failed)** (`0.09 s`)

### 3.4 Three Acknowledged Handover Errata (Independently Confirmed)
1. **Unbounded QPC spin loop:** `timing_witness.hpp` has **`0`** unbounded loops (`advancePastQpcTickBounded()` caps at `kMaxAdvancePastQpcIterations = 2048`, verified in Schedule I). `main.cpp:1416` retains the single optional start-anchor loop (`while (core::queryQpcTicks() <= start_anchor.qpc_ticks) {}`), which is non-blocking on healthy Win32 QPC.
2. **Startup line-number reference:** `main.cpp:1377` is a comment; `core::OsBridge` construction is at `main.cpp:1390`, PAUSED banner at `main.cpp:1397`. Ordering verified: `witness.prepare` (`1194`) `< OutputSession` (`1246/1251`) `< OsBridge` (`1390`) `< PAUSED banner` (`1397`); `50 ms` dequeue at `1433`; `os->stop()` (`1525`) `< end anchor` (`1528`).
3. **Exit-code resolver scope:** `resolveActiveExitCode()` (`main.cpp:1556`) governs active-run teardown only; pre-ready failures remain on `writePreReadyFailure()` (preserving RC4-01 exit code `4`).

---

## 4. Deep C++ Analysis & Deterministic Schedules A–I Results

All deterministic C++ probes were compiled and executed independently from Rev 5 `0647f5dd` (`rev5_probes.log`):

- **Historical Regression Probes (Verbatim):**
  - `shutdown_probe.cpp`: `HISTORICAL_PROBE_EXIT=1` (B1/B2/B3 pass; async order `g_false=21152249899 < stop=21152249900`).
  - `boundary.cpp`: `BOUNDARY_EXIT=1` (armed pending-99 callback across cutoff/sealing = `1`; unmodified seam preserves earlier `recorded_g_false=21172285986 < post_store_upper=21172285988 < timer_stop=21172285992`, `main_changed=0`).
  - `signal_probe.cpp` + `signal_test.py`: `[] 0 signal_interrupt CTRL_BREAK` and `['c-signal'] 0 signal_interrupt SIGINT`.
- **Independent Rev 5 B4A & Schedules A–I (`rev5_independent_probes.cpp`):**
  - **`B4A_1_SourceLost_preCAS`:** `main_lowered=1`, `primary=source_lost`, `rc=3`, `PASS=1`.
  - **`B4A_2_FrameFmt_preCAS`:** `main_lowered=1`, `primary=frame_format_changed`, `rc=0`, `PASS=1`.
  - **`B4A_3_SchedC_Signal_pub_before_mainCAS`:** `main_lowered=1`, `primary=signal_interrupt`, `CTRL_BREAK`, `rc=0`, `PASS=1`.
  - **`B4A_4_PostCAS_sig_and_faults`:** `main_lowered=1`, `primary=duration_elapsed`, `CTRL_BREAK`, `rc=0` (frozen `contract_wire.signals()` `PASS`, confirming strict `tick > g_false` via `advancePastQpcTickBounded(pre_cas_qpc)` before `g_run.CAS`), `PASS=1`.
  - **Schedule A (Capture & Signal pause before QPC):** Both `PASS=1` (`source_lost/rc=3` and `signal_interrupt/SIGINT/rc=0`, even though `pre_cas_qpc < prod_qpc` because `pre_cas_qpc` is a strict lower bound before `g_run.CAS` and `PreStopConfirmed` governs arbitration).
  - **Schedule B (Capture & Signal pause before slot publication):** Both `PASS=1` (`source_lost/rc=3` and `signal_interrupt/CTRL_C/rc=0`).
  - **Schedule D (Producer wins CAS, pauses before `commitFirstStopTransition`):** `PASS=1` (`main_lowered=0`, `g_false=21240944341 < t_stop=21240944364`, `primary=signal_interrupt`, `CTRL_BREAK`, `rc=0`).
  - **Schedule E1/E2 (`StopEligibility` packed 64-bit min-CAS):** E1 (`Pre` vs `Post` & earlier tick): `qpc=99, SIGINT, PASS=1`. E2 (`CutoffEvaluated@99` vs `PreStopConfirmed@105`): retains `PreStopConfirmed@105` (`CTRL_BREAK`). **Non-blocking architectural nuance:** `PreStopConfirmed` (rank `0` in bits `[63..62]`) strictly dominates `CutoffEvaluated` (rank `1`) regardless of tick; safe in production because `main.cpp` never mixes them on `SignalInterrupt`, and `commitTeardownBoundary` intentionally uses `CutoffEvaluated` for `SourceLost`/`FrameFormatChanged` so it cannot clobber `notifyCaptureFault`'s `PreStopConfirmed`.
  - **Schedule F (`SourceLost` before async `CTRL_BREAK` — CRITICAL CONTRACT/VALIDATOR FINDING):**
    - Actual Rev 5 C++ output (`scratch/r5_sched_f_wire.json`): `main_lowered=0`, `shutdown_reason="source_lost"`, `signal_subtype="CTRL_BREAK"`, `process_exit_code=3`, `g_run_false_qpc=21240958955 < timer_stop_qpc=21240978979`, `observed_stop_signals=[source_lost@21240958950, signal_interrupt@21240958955]`.
    - Frozen `contract_wire.signals()` -> **`PASS`** (`reason="source_lost"`).
    - Ahmed's `proposed_b4b_chronology_validator.py` -> **`FAIL` (`SCHED_F_VALIDATOR_EXIT=1`)**: `ValueError: source_lost MUST satisfy timer_stop_qpc <= g_run_false_qpc <= cap_join_qpc (no general exception)`.
  - **Schedule G1 (`HotkeyF9` preempted by async signal before `transitionGRunFalseFromProducer`):** `main_lowered=0`, `t_stop=21241005365 < g_false=21241005372`, `primary=hotkey_f9`, `CTRL_BREAK`, `rc=0` — proves Clause 3 must write `timer_stop_qpc <= g_run_false_qpc` rather than strict `=`.
  - **Schedule G2 (Async signal before `HotkeyF9`):** `main_lowered=0`, `g_false=21241013502 < t_stop=21241013506`, `primary=signal_interrupt`, `CTRL_BREAK`, `rc=0`.
  - **Schedule H (In-flight callback during sealing):** `accepted=1`, `primary=signal_interrupt`, `CTRL_C`, `PASS=1`.
  - **Schedule I (Bounded QPC wait):** `null=0`, `fail=0`, `stall=0`, `stall_iters=2050`, `PASS=1`.

---

## 5. Companion B4B Validator & Qualification Composition Findings

### 5.1 Suite Regressions (All PASS)
- Supplied B4B suite (`test_proposed_b4b_chronology.py`): **`19/19 OK`** on Python `3.11.9` (normal & `-O`) and **`19/19 OK`** on Python `3.13.2` (normal & `-O`).
- Frozen Timing Lab v0.2 (`offline-timing-lab-v0.2-contract-v1.1`): **`35/35 OK`** on Python `3.11.9` (normal `7.579 s` & `-O` `5.427 s`).
- Prospective RC4-01 (`consumer-copy/rc4`): **`6/6 OK`** on Python `3.11.9` (normal `0.062 s` & `-O` `0.013 s`).

### 5.2 Independently Reproduced Adverse Mutations (`validator_and_synthetics_verification.json`)
| Case | Mutation Applied | Standalone B4B Validator Result | Composed Frozen / RC4 Check |
|---|---|---|---|
| **V1** | `mid` anchor set to `t_start + 1` | **ACCEPTED (`eligible=True`)** | **REJECTED** by frozen `contract_wire.anchor_stats()` (`live/post-shutdown witness mismatch`) |
| **V2** | `duration_elapsed` with `process_exit_code=4` | **ACCEPTED (`eligible=True`)** | **REJECTED** by frozen `contract_wire.check_lifecycle()` (`nonqualifying shutdown`) |
| **V3** | `signal_interrupt` primary while earlier `source_lost` at `g_false - 1` exists in `observed_stop_signals` | **ACCEPTED (`eligible=False`)** | Not rejected by validator (Clause 8 earliest-reason check missing) |
| **V4** | `init_failed` / `rc=4` with `allow_rc4_init_exit_4=True`, no external receipt/stderr/sentinel | **ACCEPTED (`pre_ready_abort`)** | Safe **only** when composed with external `recorder_refusal.recognize()` |
| **V5** | `init_failed` / `rc=4` with populated `capture_bounds.first_capture` | **ACCEPTED (`pre_ready_abort`)** | **REJECTED** by `recorder_refusal.recognize()` (`missing or populated pre-ready field`) |
| **EXT-1..3** | `recorder_complete=False`, `recorder_complete=None`, or missing `counts` key on `duration_elapsed` | **ACCEPTED (`eligible=True`)** | Caught only when composed with frozen `check_lifecycle()` |
| **EXT-4** | `final_capture > cap_join_qpc` | **ACCEPTED (`eligible=True`)** | Not checked by validator |
| **EXT-5** | `steady_clock_source="GetTickCount64"` + `steady_rel_s=999.0` | **ACCEPTED (`eligible=True`)** | Caught by frozen `anchor_stats()` |
| **EXT-6** | `first_capture > final_capture` | **REJECTED** (`ValueError`) | Properly enforced |
| **EXT-SchedF** | Truthful Rev 5 `source_lost` + async `CTRL_BREAK` (`g_false < t_stop`) | **REJECTED (`ValueError`)** | **ACCEPTED** by frozen `contract_wire.signals()` — **false rejection of truthful Rev 5 C++!** |

---

## 6. Independent Reconciliation of All 4 Archived Raw Synthetic Attempts

All four attempts are **synthetic fake-AI / `cv_mjpeg` runs** (`luma_mean=76.0`, `noise_sigma=0.0`, `0` formal physical segments):

1. **`active_ctrl_break`**
   - Present (`4`): `command_and_counts.json`, `engine.json`, `stderr.txt` (`0` B), `stdout.txt`. Absent (`4`): `receiver.json`, `trace/trace.txt`, `trace/COMPLETE`, `receipt.json`.
   - Recalculated exact match: `captured=19, processed=18, stale=1, submitted=18`, `signal_interrupt` / `CTRL_BREAK`, `rc=0`, `g_run_false=4404500677009 < timer_stop=4404500817229` (`14.0220 ms` exact), `timer_elapsed_s=0.6275934`, `drain_duration_ms=39.5061` exact, `anchors=2`.
   - Frozen `signals()` -> `PASS`; proposed B4B validator -> `PASS` (`ineligible_signal_interrupt`, `eligible=False`, `formal_qualified_segments=0`).
2. **`duration_5s_recorded`**
   - Present (`7`), absent (`1`: `receipt.json`).
   - Recalculated exact match: `captured=151, processed=150, stale=1, submitted=150, recorder_stored=150, recorder_attempted=150, overflow=0`, `timer_elapsed_s=5.030885`, `timer_stop <= g_run_false` (`-0.0024 ms`), `drain_duration_ms=26.9798`, `anchors=3`.
   - Frozen `check_lifecycle()` -> `PASS`; `trace.txt` import -> `PASS` (`150` rows, `frame_id 0..150`, matches `E4REC END` & `recorder_stored=150`); frozen `anchor_stats()` fails only as expected because `contract_wire.py:114` hardcodes `55 s` MID enclosure.
3. **`duration_55s_recorded`**
   - Present (`7`), absent (`1`: `receipt.json`).
   - Recalculated exact match: `captured=1650, processed=1634, stale=16, submitted=1634, recorder_stored=1634, recorder_attempted=1634, overflow=0`, `timer_elapsed_s=55.0005727`, `timer_stop <= g_run_false` (`-0.0182 ms`), `drain_duration_ms=13.3146`, `anchors=3`.
   - Frozen `check_lifecycle()` -> **`PASS`**; frozen **`anchor_stats()` -> `PASS`** (`freq=10 MHz`, `transit_ticks=[1943, 3042, 2123]`, `transit_spread_ticks=1099` [`109.9 us`], `offset_spread=0.0001102 s` [`110.2 us`], `internal_residual=[0.4, 0.1, 1.4] us`); `trace.txt` import -> **`PASS`** (`1,634` rows, `frame_id 0..1649`, matches `E4REC END` & `recorder_stored=1634`).
4. **`rc4_pre_ready_collision`**
   - Present (`7`, including `preexisting_recorder_dir/sentinel.txt` SHA-256 `a69f262dfd14d11d6936b966babb33cc6da825516c7d856749e5a4b5391a4928` intact), absent (`2`: `trace/trace.txt`, `trace/COMPLETE`).
   - Recalculated exact match: `init_failed`, `rc=4`, `anchors=0`, all counts `0`, `recorder_complete=False`, `stdout=""`, `stderr="[recording] startup failed: Recorder output directory already exists: ..."`.
   - Direct `recorder_refusal.recognize()` (Python 3.11 normal & `-O`) -> **`PASS`** (`pre_ready_recorder_collision`, `eligible=False`, `formal_qualified_segments=0`, `scored_responsiveness_authorized=False`).

---

## 7. Distinction of Issue Categories, Governance Constraints & Limitations

- **Material C++ Blockers on PR #17 Rev 5:** **NONE (`0`).**
- **Contract / Validator Clarifications Required Before Adopting `v1.1-A1` (Prerequisites to Formal E4 `APPROVE`):**
  1. Addendum Clause 4 mixed-owner (`Schedule F`) correction so truthful `source_lost`/`frame_format_changed`/`ai_done`/`tray_exit` + async `signal_interrupt` `g_run` ownership is accepted rather than falsely rejected.
  2. Addendum Clause 3 (`hotkey_f9` `<=` vs `=`) & Clause 10 (`50 ms` dequeue timeout clarification).
  3. Companion validator revision for V1, V2, V3, V5, Schedule F, and mandatory composition with frozen `contract_wire` + `recorder_refusal.py` (never standalone).
  4. Direct receipt and archival of Engineer 5's original PR #17 Rev 5 approval document (currently relayed only).
- **Non-Blocking Observations:**
  - `main.cpp:1416` retains the single optional start-anchor QPC spin loop (healthy Win32 QPC advances in `100 ns`).
  - `PreStopConfirmed` (rank `0`) dominates `CutoffEvaluated` (rank `1`) regardless of tick (Schedule E2); benign under current production call sites.
  - Three minor line-number/wording errata in `PR17_REV5_HANDOVER.md` (Section 3.4 above).
- **Preserved Governance & Operational Constraints:**
  - `N2` (`C:` custody, verified `D:` byte copies), `R1` (Rev 5 ineligible for formal runs while unmerged), `R6` (per-run written owner + E5 authorization), Engineer 5 Item 3 `PENDING`, Revision 03 unpublished, `process-all` unsigned, `scored_responsiveness_authorized=false`, No Trial 10.
  - Historical evidence preserved untouched: Rev 4 ZIP (`e8b7552f…`), E5 Rev 4 response (`152a49e7…`), Candidate 02 ZIP (`d2abea9b…`), frozen `contract_wire.py` (`5a8147f7…`), Antigravity workspace (`antigravity/e4-workspace` @ `f29b3e53…`, clean), `0` active `core_engine` processes.
