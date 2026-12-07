# UNSIGNED Approval Request (v2) — Engineer 1 (Karim, Core Engine Owner)
## Prospective B4B Candidate `v1.1-A1-E4-Candidate04` (Acceptance-Corrected)

- **Document Status:** `UNSIGNED REQUEST — NO APPROVAL RECORDED`
- **Corrected Target Package:** `E4_B4B_EXTERNAL_CANDIDATE_04.zip` (`42,751` B, `14` members / `13` payload files)
  - **SHA-256:** `dee2a54e8c8bf2f75d961f96bcb1547fcaf4ff76d6d8f7dd97b57e08c1361772`
  - **Supersedes (while preserving untouched):** `E4_B4B_EXTERNAL_CANDIDATE_03.zip` (`d328fbe35f86ab361612a9a74f2bac8d161becf2d0d56f549a14f5d4c806aa4b`).
- **Native Code Preserved Unchanged:** PR #17 Rev 5 commit `0647f5dda5891f98bae7ad6956b234e9568028f1` (tree `965dc0ee8faec107bf5ae46654e3a5264eaa9f16`). No native Rev 6.

### Corrections Over Candidate03
1. Empty `expected_campaign = {}` now returns `unverified_no_expected_campaign` (never `attested_to_expected_campaign`); partial expectations return `partially_verified_campaign_expectations` listing exact missing required fields; wire-level prerequisites and complete 11-field campaign attestation are separated explicitly.
2. Caller-provided RC4 provenance labels alone (`provenance_kind == "independent_supervisor_record"`) NEVER establish `independent_launch_corroboration_established = True`; genuine independent corroboration requires verifiable external sealed custody (`seal.json` + `launch-intent.json` + SHA-256) at the composition boundary. Archived Rev 5 RC4 remains strictly `historical_compatibility_only`.
3. All 28 original Candidate02 positive & adverse test scenarios are restored alongside J1–J3 and Candidate04 tests (`34/34` × 4 Python modes = `136/136` PASS, `0` AST asserts).

```text
Reviewer: __________________________ (Engineer 1 — Core Engine Owner)   Date: ______________
Disposition: [ ] ADOPT v1.1-A1-E4-Candidate04   [ ] REQUEST CHANGES   [ ] REJECT
```
