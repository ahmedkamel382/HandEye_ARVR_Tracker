# UNSIGNED Template (v2) — Dual Written Individual Run Authorization (R6 — Non-Circular Pre-Run Bound-Supervisor Reference)

> **BLANK UNSIGNED TEMPLATE ONLY — INCAPABLE OF AUTHORIZING REAL EXECUTION.**
> Requires TWO separate signed written authorizations (Project Owner AND Engineer 5), PLUS Engineer 5's **pre-run exact-byte approval** of the separately versioned bound supervisor package. Final Engineer 5 **Item 3 operational acceptance** is evaluated **AFTER** genuine authorized run & restoration evidence is collected (no circular dependency).

```json
{
  "authorization_type": "INDIVIDUAL_RUN_AUTHORIZATION",
  "authorization_id": "AUTH-<PO_OR_E5>-<YYYYMMDD>-<UNIQUE_SEQ>",
  "decision": "UNSIGNED_TEMPLATE_DO_NOT_EXECUTE",
  "signer_role": "<PROJECT_OWNER | ENGINEER_5_OS_SAFETY>",
  "signer_identity": "<FULL_NAME_AND_GITHUB_HANDLE>",
  "authorized_date": "<YYYY-MM-DD>",
  "authorized_account": "<DEDICATED_STANDARD_LOCAL_WINDOWS_TEST_ACCOUNT>",
  "authorized_operation": "<file-backed-integration | camera-backed-benchmark>",
  "bound_release_commit_sha": "<40_HEX_MERGED_COMMIT_ON_first-full-working-demo>",
  "exe_sha256": "<64_HEX_BOUND_CORE_ENGINE_EXE_SHA256>",
  "video_sha256": "<64_HEX_FOR_FILE_BACKED_OR_null_FOR_CAMERA>",
  "camera_permitted": "<false_FOR_FILE_BACKED_OR_true_FOR_CAMERA>",
  "camera_device_spec": "<null_FOR_FILE_BACKED_OR_MSMF_INDEX0_640x480_REQ60FPS>",
  "camera_protocol_id": "<null_FOR_FILE_BACKED_OR_OWNER_APPROVED_PROTOCOL_ID>",
  "e5_prerun_exact_byte_bound_supervisor_zip_sha256": "<64_HEX_E5_PRERUN_APPROVED_BOUND_SUPERVISOR>",
  "e5_final_item3_status_at_launch": "PENDING_GENUINE_AUTHORIZED_EVIDENCE",
  "written_artifact_sha256": "<64_HEX_OF_SIGNED_AUTHORIZATION_DOCUMENT>"
}
```
