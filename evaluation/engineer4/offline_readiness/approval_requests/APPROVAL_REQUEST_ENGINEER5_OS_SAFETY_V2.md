# UNSIGNED Approval Request (v2) — Engineer 5 (OS Integration & Tester Safety)
## Direct Rev 5 Artifact, Pre-Run Exact-Byte Bound-Supervisor Review vs Final Item 3 Operational Acceptance

- **Document Status:** `UNSIGNED REQUEST — NO APPROVAL RECORDED`
- **Corrected Unbound Candidate Package:** `E4_NATIVE_BINDING_UNBOUND_CANDIDATE_02.zip` (`40,439` B, `17` members / `16` payload files)
  - **SHA-256:** `824453c973abf446ec9b1a5125536639589a538c36c43dfb4285521a21b6c345`
  - **Supersedes (while preserving untouched):** `E4_NATIVE_BINDING_UNBOUND_CANDIDATE_01.zip` (`c4421b54...`).
- **Corrected Runbook & Benchmark Analyzer Package:** `E4_NATIVE_INTEGRATION_AND_BENCHMARK_READINESS_02.zip` (`15,592` B, SHA-256 `6f97dafd97f0a9af977e32c0d881caf679daedadc5a8fec7e26b37cbf3193b33`).
- **Preserved Authentic Prior Approvals (Unchanged):** Disposable Candidate 02 (`8078f719...`), PR #17 Rev 4 Scoped OS/Safety (`152a49e7...`).

### Explicit Non-Circular Separation of Engineer 5 Approvals
To prevent any circular dependency demanding operational evidence prior to the first authorized evidence-generating run, Engineer 5's review is explicitly split into **two distinct, sequential gates**:
1. **Pre-Run Exact-Byte Bound-Supervisor Approval (Required BEFORE First Native Run):**
   - After an Engineer 4-accepted, merged official Release exists (`R1`), Engineer 4 will produce a separately versioned **bound** supervisor derived from `E4_NATIVE_BINDING_CANDIDATE02_UNBOUND` (`824453c9...`) and submit it for Engineer 5's exact-byte code & safety review.
   - Together with separate individual written **R6** authorization (co-signed by Ahmed + Engineer 5), this pre-run exact-byte approval permits executing the authorized evidence-generating file-backed integration and preliminary benchmark runs.
2. **Final Engineer 5 Item 3 Operational Acceptance (Remains `PENDING` Until Real Evidence Exists):**
   - Granted **ONLY AFTER** genuine authorized integration/benchmark sessions produce verified AppData restoration manifests, tray-log/stop-chronology records, and permanent `D:` archive verification evidence.

### Corrections Verified in `E4_NATIVE_BINDING_CANDIDATE02_UNBOUND` (`7/7` × 4 Python Modes = `28/28` Integrated PASS)
- **S1:** Pre-SWAP stop-check gate enforced strictly **before** SWAP; zero-hash, archived `8.672 s`, reused, wrong-session, or unpermitted synthetic receipts prevent SWAP.
- **S2:** Live integrated `verify_process_tree()`, `verify_during_record_phase()`, and live `handeye_tray.log` monitoring inside `run_disposable_mock_child()` (verified with live unexpected mock grandchild, controlled external writer, unsafe tray log, and `RECOVERY_REQUIRED` with zero force-kill).
- **S3:** Independently pinned `mock_child.py` SHA-256 (`cea50300...`); `NATIVE_EXECUTION_ENABLED = False`.
- **S4:** R1/R6 explicitly report schema syntax only (not signer authenticity); verified restoration receipt mandatory before permanent archive copying.

```text
Reviewer: __________________________ (Engineer 5 — OS Integration & Tester Safety)   Date: ______________
1. Direct PR #17 Rev 5 Written Approval Attached: [ ] YES   [ ] PENDING
2. Advisory Feedback on Unbound Candidate02:      [ ] ALIGNED   [ ] CHANGES REQUIRED
3. Pre-Run Exact-Byte Bound-Supervisor Review:    [X] PENDING MERGED R1 RELEASE & BOUND CANDIDATE
4. Final Item 3 Operational Acceptance:           [X] PENDING GENUINE AUTHORIZED RUN & RESTORATION EVIDENCE
```
