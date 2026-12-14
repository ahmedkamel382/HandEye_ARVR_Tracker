# Engineer 4 — DSP Evaluation, B4B Reconciliation & Offline Integration Readiness

> **Historical snapshot as of 2026-12-06.** The text below reflects that date.
> PR #17 merged on 2026-12-07 as `b12e9184ca2b8c0d7e28d171e697dee3ff6c8c7b`.
> R1 was accepted on 2026-12-12 (Engineer 5 acceptance SHA-256 `c05130914726c91c8160645054dfbd500b821ac6ede854f7f5c6e09a9a85c6c4`).
> On 2026-12-13, Engineer 5 approved the R3-compatible bound supervisor under Gate A (ZIP SHA-256 `4ec93409dbf5cee9c56cb19cad894d6728c646525838d2f312a7f2d854efe1ba`, approval SHA-256 `b1c76fd5cbeb9eca384a41623cce248fe759379beba2744960cd949419e9cabb`).
> **Unbound Candidate 02 is superseded and must never be used for native execution. Final Item 3 remains PENDING.**

- **Author Role:** Engineer 4 (Basselad) — Digital Signal Processing (DSP), Adaptive Filtering, Integration Verification & Experimental Evaluation
- **Complete Project-Wide Contribution Index:** **[ENGINEER4_COMPLETE_CONTRIBUTION_INDEX.md](./ENGINEER4_COMPLETE_CONTRIBUTION_INDEX.md)** *(covers all 33 historical and prospective Engineer 4 workstreams from project inception through today)*
- **Target Integration Branch:** `first-full-working-demo` (Base commit `95ef3d55047fbf07ad37303b3080ef25a4380055`, Tree `29020b14a1a46b723daf676d3937d7ae8e9c4755`)
- **Reviewed Native PR #17 Rev 5 Identity (Preserved Unmerged & Untouched):**
  - Branch: `feat/e1-core-engine-timing-witness-v1` (PR #17)
  - Commit: `0647f5dda5891f98bae7ad6956b234e9568028f1`
  - Tree: `965dc0ee8faec107bf5ae46654e3a5264eaa9f16`
  - *No native C++ code, no production DSP parameters, no frozen baselines, and no files from PR #17 are modified or merged by this branch.*

> **IMPORTANT GOVERNANCE & EXECUTION NOTICE:**
> This Draft Pull Request publishes **sanitized historical Engineer 4 evaluation deliverables (under `historical_evidence/`)** alongside **prospective offline evaluation, safety design, analysis tools, real-data technical documentation, and unsigned approval requests** for team review. **It does NOT authorize merging, native Release binding, `core_engine.exe` execution, webcam activation, physical benchmarks, or formal FAST V2 scoring.**

---

## Honest Technical Status & Scope Boundaries

1. **Not 100% Project Completion:** Historical DSP implementation, mathematical proofs, physical recovery/independence/gaze/Step-4 campaigns, and offline readiness acceptance corrections are complete, while component-owner approvals, merged official Release binding, attended file-backed native integration, 4-cell preliminary hand benchmarks, and formal FAST V2 physical qualification remain **`PENDING AUTHORIZED MEASUREMENT`**.
2. **External B4B Candidate04 (`b4b_candidate04/`):** Prospective and **UNADOPTED** pending Engineer 1 (Karim) disposition and Acting Implementer (Ahmed) concurrence. Preserves `J1–J3`, closes empty/partial campaign attestation (`11` required fields), separates wire-level prerequisites from complete campaign attestation, refuses caller-label-only RC4 provenance without verified external sealed custody, and restores all `28` Candidate02 scenarios (`34/34` tests).
3. **Unbound Native-Binding Supervisor Candidate02 (`native_binding_unbound_candidate02/`):** **UNAPPROVED FOR NATIVE EXECUTION** (`NATIVE_EXECUTION_ENABLED = False`, `KNOWN_FOLDER_PROBING_ENABLED = False`). The disposable CLI rehearsal uses a simulated preflight and limited monitoring behavior inside disposable lab roots only; genuine native safeguards (real `core_engine.exe` process tree, live `SHGetKnownFolderPath` in a standard local Windows test account, live `C:` AppData swap, live Ctrl+C) must be enforced and exact-byte reviewed in a **separately versioned bound supervisor** after an accepted merged Release exists.
4. **Benchmark Analyzer v2 (`benchmark_readiness_v2/`):** A **descriptive analysis tool**, NOT sufficient as the sole operational benchmark acceptance authority. Before real benchmarking, the operational gate MUST independently verify actual process exit code, required recording duration, complete lifecycle evidence, campaign identity, and recorder consistency. The analyzer's `capture_cadence_fps` (`captured / trace_span_s`) is a trace-span ratio and MUST NOT be represented as direct measurement of the complete capture interval.
5. **FAST V2 Descriptive Analyzer (`fast_v2_prospective_protocol/`):** Strictly a **limited descriptive diagnostic** (`limited_descriptive_diagnostic_only = True`, `complete_rev02_compatibility_established = False`, `formal_scoring_authorized = False`), NOT the authoritative frozen Revision 02 scorer (`score_fast_responsiveness_v2_candidate.py`). Reconciles unanimous Contract v1.1 §8.2 Decision #6 **Option B** (strictly `< 1e-12` per axis, `0` status mismatches, full-precision reporting, separate non-blocking `== 0.0` diagnostic, non-finite invalid). Revision 03 remains **UNPUBLISHED**; **No Trial 10**; `process-all` remains **UNSIGNED**.
6. **Preserved Historical Verdicts:**
   - **Formal Gaze Responsiveness:** **`NOT ESTABLISHED — documented project-scope limitation`** (closed after 18-window investigation; `640x480` primary mode retained).
   - **Real-Mouse Demonstration (Step 4B):** **`PARTIALLY VERIFIED`** (qualitative end-to-end live demo only).
   - **Pending Native Integration, 4-Cell Preliminary Benchmarks & Formal FAST V2:** **`PENDING AUTHORIZED MEASUREMENT`**.

---

## Directory Layout

| Path | Contents | Primary Reviewer(s) |
|---|---|---|
| `ENGINEER4_COMPLETE_CONTRIBUTION_INDEX.md` | **Complete 33-workstream historical-to-current Engineer 4 contribution index** with GitHub refs, exact numbers, sample counts, publication status, limitations, and dependencies | All Engineers, AI Agents & Graduation Evaluators |
| `historical_evidence/` | **Sanitized historical Engineer 4 evidence previously available only locally:** Step 4A matched-input report v2 + JSON + 4 300-DPI figures, Step 4B real-mouse handover (`PARTIALLY VERIFIED`), FAST V1 segment assessment across 10 historical recordings (9 numbered trials + 1 separate unscored H1; no Trial 10) + JSON, PR #16 18-window gaze closure report v2 + JSON, PR #17 Rev 5 independent technical review, cross-team/H1/H2/Exp 6A/6B/7/disposable-supervisor summary, and 4 byte-exact offline Python verifiers (`score_fast_responsiveness.py`, `verify_hand_loss_recovery.py`, `verify_gaze_loss_recovery.py`, `verify_dual_channel_independence_pr16_v3.py`) | All Engineers & Faculty/Evaluation Reviewers |
| `b4b_candidate04/` | Prospective B4B Candidate04 addendum, chronology validator, branch composer, 34-test suite, Candidate02->04 coverage mapping, compact fixtures | Karim (`@Karim-killer14`), Ahmed (`@ahmedkamel382`) |
| `native_binding_unbound_candidate02/` | Execution-disabled unbound supervisor (`NATIVE_EXECUTION_ENABLED=False`), S1–S4 integrated safety, pinned `mock_child.py`, integrated test suite, design spec | Engineer 5 (`@Heithamreal`) |
| `benchmark_readiness_v2/` | Frozen-format `E4REC v2` & `core_engine_timing_witness_v1` analyzer v2, real-format & adverse tests, 4-cell plan v2, attended runbook (sanitized), operational scope note | Ahmed (`@ahmedkamel382`), Engineer 5 (`@Heithamreal`) |
| `fast_v2_prospective_protocol/` | Prospective FAST V2 protocol draft 02 (Option B reconciled), non-interpolated limited descriptive analyzer v2, tests | Engineer 2 (`@AmoryCR`), Team Owners |
| `technical_report/` | Acceptance-corrected Technical Report v2, concise results/limitations table, recalculated metrics JSON, reproducible zero-dependency graph generator, 10 deterministic SVG/PNG figures | All Engineers & Faculty/Evaluation Reviewers |
| `approval_requests/` | Unsigned approval requests (Karim, Ahmed, Engineer 5, Engineer 2), non-circular R6 dual run-authorization template v2, preserved local approvals index | All Component Owners |
| `verification/` | Master acceptance-correction supplement, before/after defect ledger, raw before-fix reproduction receipt, sanitized 4-mode test summary, publication manifest & sanitization record | All Reviewers & AI Agents |

---

## Safe Offline & Portable Reproduction

- **Portable (OS-independent, zero third-party deps):**
  ```bash
  python3 -B evaluation/engineer4/offline_readiness/fast_v2_prospective_protocol/test_physical_measurement_analyzer_v2.py
  python3 -O -B evaluation/engineer4/offline_readiness/fast_v2_prospective_protocol/test_physical_measurement_analyzer_v2.py
  python3 -B evaluation/engineer4/offline_readiness/historical_evidence/verifiers/score_fast_responsiveness.py --self-test
  ```
- **B4B Candidate04 (requires pinned external frozen dependencies configured via env vars):**
  - `E4_CONTRACT_WIRE_PATH` -> frozen `contract_wire.py` (`11,158` B, SHA-256 `5a8147f74d9459cd49da7fd6974c1784c0dee59bfc51a64e28ba6900269ec18a`)
  - `E4_RECORDER_REFUSAL_PATH` -> frozen `recorder_refusal.py` (`4,692` B, SHA-256 `73702df0d82bd02092d52ac3ffdabf968cee3e5a5c3be99a3ed7e0b947d1378b`)
  - `E4_REV5_EVIDENCE_DIR` -> archived PR #17 Rev 5 synthetic evidence directory
  - Tests missing those external local artifacts explicitly report `BLOCKED` (skipped) rather than silently passing or substituting mocks.
- **Unbound Supervisor Candidate02 (Windows-only Win32 APIs, disposable temp dirs only, zero genuine AppData / zero `core_engine.exe`):**
  ```powershell
  py -3.11 -B evaluation/engineer4/offline_readiness/native_binding_unbound_candidate02/test_unbound_supervisor_02_integrated.py
  ```
- **Benchmark Analyzer v2:** Requires local archived Rev 5 `E4REC v2` traces (`duration_5s_recorded`, `duration_55s_recorded`) and historical physical `E4REC v2` traces (`H1`, `Exp 6A`, `Exp 6B`); skips cleanly as `BLOCKED` when local archives are absent.
