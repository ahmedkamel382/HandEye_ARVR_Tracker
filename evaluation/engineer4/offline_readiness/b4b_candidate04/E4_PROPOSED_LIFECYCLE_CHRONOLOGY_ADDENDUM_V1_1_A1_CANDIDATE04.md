# Proposed Lifecycle-Chronology Addendum — `v1.1-A1-E4-Candidate04` (Targeted Acceptance Corrections)

- **Candidate ID:** `v1.1-A1-E4-Candidate04`
- **Status:** `PROPOSED — NOT YET ADOPTED` (Pending Engineer 1 Karim disposition, Engineer 3/Ahmed acting-implementer concurrence, Engineer 4 final acceptance)
- **Preserved Native Revision:** PR #17 Rev 5 commit `0647f5dda5891f98bae7ad6956b234e9568028f1` (tree `965dc0ee8faec107bf5ae46654e3a5264eaa9f16`). No native C++ changes.
- **Preserved Historical Candidates:** `Candidate01`, `Candidate02`, and `Candidate03` (`d328fbe3...`) remain unchanged on disk.

## Summary of Bounded Corrections Over `Candidate03` (Preserving All Verified `J1–J3` Fixes)

1. **Explicit Complete Campaign Attestation Gate (`_check_campaign_attestation`):**
   - Complete campaign attestation (`attested_to_expected_campaign`) now requires **all 11 independently established fields** in `expected_campaign`: `requested_seconds`, `frame_policy`, `os_mode`, `filter_mode`, `hand_enabled`, `gaze_enabled`, `requested_backend`, `negotiated_backend`, `width`, `height`, and `require_live_camera`.
   - `expected_campaign = None` or `expected_campaign = {}` returns **`unverified_no_expected_campaign`** (NEVER `attested_to_expected_campaign`).
   - Supplying only a subset of matching fields returns **`partially_verified_campaign_expectations`** with exact `campaign_attestation_missing_fields`.
   - Unsupported expectation keys fail closed.
   - Branch A explicitly separates **`wire_level_prerequisites_met`** from **`complete_campaign_attestation_met`**; `qualification_prerequisites_met` requires BOTH.
2. **External Custody Verification for RC4 Independent Provenance (`compose_branch_c_pre_ready`):**
   - Caller-supplied provenance labels (`provenance_kind == "independent_supervisor_record"`) **alone NEVER** establish `independent_launch_corroboration_established = True`.
   - Independent launch corroboration requires a separately preserved sealed external custody bundle (`seal.json` + `launch-intent.json` + `expected_seal_sha256`) verified byte-for-byte via SHA-256 at the composition boundary against `receiver.identity` and `receipt.argv`.
   - Without verified external custody, the composer reports `caller_claimed_independent_unverified_requires_external_custody`, sets `independent_launch_corroboration_established = False`, and emits `independent_provenance_requires_external_trusted_custody_check`.
   - Mandatory `actual_process_exit_code == 4` and pinned unchanged `recorder_refusal.py` (`4,692` B, `73702df0...`) remain enforced. Archived Rev 5 RC4 remains strictly `historical_compatibility_only`.
3. **Full Regression Coverage Restoration (`CANDIDATE02_TO_04_TEST_MAPPING.md`):**
   - Restores every single one of Candidate02's 28 original positive & adverse test scenarios alongside all J1–J3 and Candidate04 attestation/custody scenarios (`0` AST `assert`s; verified in Python 3.11.9 & 3.13.2 normal & `-O`).
