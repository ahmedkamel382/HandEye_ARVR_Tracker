# Index of Locally Preserved Authentic Component-Owner Approvals & Missing Approvals

This index distinguishes **authentic, cryptographically verified component-owner approvals already preserved locally on disk** from **missing approvals that remain required** before native Release binding or physical testing. No approval has been modified, extended beyond its stated scope, or fabricated.

---

## 1. Authentic Locally Preserved Approvals (Verified Unchanged)

| Component Owner | Document & Local Path | Verified Size | Verified SHA-256 | Exact Scope & Limitations |
|---|---|---:|---|---|
| **Engineer 5** (OS Integration & Tester Safety) | `E5_SUPERVISOR_REVIEW_02_RESPONSE.md` (`<LOCAL_ARCHIVED_E5_REVIEW_02_RESPONSE.md>` & preserved copy in `D:\GitHub\Antigravity_Evidence\...`) | `9,679` B | `8078f1799cc9970f554f48b9f9f901cdb42192ef6f723fe6d8aee8f7ae01d356` | **APPROVED in disposable scope ONLY** for Supervisor Candidate 02 (`d2abea9b...`). Closes B1 and B2 in disposable scope. Does **NOT** authorize native Release binding or live runs. |
| **Engineer 5** (OS Integration & Tester Safety) | `E5_PR17_REV4_AND_NATIVE_PLAN_RESPONSE.md` (preserved unchanged in supplemental evidence dir) | `7,543` B | `152a49e7d9c5e507ff97f1f08e4a8700d25f4fca3f995a7b3176b0b354b9b098` | Scoped **OS Integration & Tester Safety APPROVAL** for PR #17 **Rev 4** (`75593b1d6838bfe761989e3bcbbdf84e29b2c777`, tree `a353a17b22e2c1f8a7cabf946ee7f0f822881493`), offline review, plus authoritative native-binding ledger (`N1–N5, C1, T1, T2, K1, R1–R6`). Does **NOT** cover Rev 5 or authorize native runs. |
| **Engineer 3** (Gaze Tracking) | `E3_720P_GAZE_INVESTIGATION_CLOSURE_DISPOSITION.md` (`D:\GitHub\Antigravity_Evidence\E4_PR16_Final_Gaze_Investigation_Package_2026-12-03\...`) | `16,356` B | `0244c9eb8308e56f479f672fe93e5ce3535c6de90d4ae3f5960face084a130e3` | Closure disposition confirming `14/14` matched evidence hashes (`pq18689m`); formal gaze responsiveness remains **`NOT ESTABLISHED — documented project-scope limitation`**; `640x480` retained as primary mode. |

---

## 2. Missing Component-Owner Approvals & Inputs (Explicitly Outstanding)

| Missing Approval / Input | Required Owner(s) | Exact Blocking Impact |
|---|---|---|
| B4B lifecycle-contract disposition on `v1.1-A1-E4-Candidate03` (`d328fbe3...`) | **Karim (E1)** + **Ahmed** (acting implementer concurrence) | Blocks formal adoption of B4B reconciliation and PR #17 acceptance/merge. |
| Original direct written Engineer 5 approval artifact for PR #17 **Rev 5** (`0647f5dd...`) | **Engineer 5** | Blocks verified direct E5 record for Rev 5 / final Release commit. |
| Accepted & merged official Release on `first-full-working-demo` + `core_engine.exe` SHA-256 | **Ahmed** + **Karim** + **Engineer 4** | Blocks **R1** Release binding; unmerged Rev 5 remains ineligible. |
| **E5 pre-run exact-byte Gate A approval (separate from Final Item 3)** | **Engineer 5** | Gate A was approved on 2026-12-13 for the R3-compatible bound supervisor. Final Item 3 remains PENDING. Each run still requires dual R6 authorization. |
| Dual written individual run authorization (**R6**) for attended file-backed integration | **Ahmed (PO)** + **Engineer 5** | Blocks attended file-backed native integration run (`--video <hashed>`). |
| Dual written individual run authorization (**R6**) for 4-cell preliminary live-camera benchmarks | **Ahmed (PO)** + **Engineer 5** | Blocks all 4 preliminary camera benchmark cells (`process-all` remains unsigned). |
| Component-owner approval of Prospective FAST V2 Protocol -> Revision 03 + formal scoring authorization | **Engineer 2** + **Project Owner** + **E1/E5** | Blocks Revision 03 publication, formal FAST V2 scoring (`scored_responsiveness_authorized=false`), and any future formal 3-recording campaign. |
