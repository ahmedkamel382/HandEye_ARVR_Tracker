"""Strict governance and safety gate validators for E4_NATIVE_BINDING_CANDIDATE02_UNBOUND.

Upgrades over Candidate01_UNBOUND (Part 4 S1, S3, S4):
- S1: Explicitly distinguishes genuine operator Ctrl+C receipts (`OPERATOR_CONSOLE_SIGINT_RECEIPT`)
      from disposable test synthetic receipts (`DISPOSABLE_TEST_SYNTHETIC_RECEIPT`). Refuses zero-hash
      receipts (`00..00`), archived Candidate 02 8.672 s receipts, reused receipts, wrong-session receipts,
      or unpermitted synthetic receipts BEFORE SWAP.
- S3: Independently pinned SHA-256 verification for designated mock_child.py.
- S4: R1/R6 validators explicitly state `schema_syntax_valid_not_authenticity_proof` and
      `genuine_owner_or_cryptographic_authenticity_verified = False`, preserving hard-disabled native launch.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

from win_primitives import (
    GateFailure,
    NATIVE_EXECUTION_ENABLED,
    exists,
    plain_path,
    require,
    sha256_file,
    volume_identity,
)

HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

UNMERGED_REV5_COMMIT = "0647f5dda5891f98bae7ad6956b234e9568028f1"
ARCHIVED_HUMAN_STOP_CHECK_SHA256 = "14235cad1377d5fd5e83a1487312e57c0f15d9d0c19d7041db6574c903647f9d"
ZERO_HASH_64 = "0" * 64
SYNTHETIC_SENTINELS = (
    "SYNTHETIC",
    "TEST_ONLY",
    "MOCK",
    "PLACEHOLDER",
    "UNABLE_TO_AUTHORIZE_REAL_EXECUTION",
    "DO_NOT_USE_FOR_LIVE_RUN",
)

ADMIN_WINDOW_CLOSURE_CHECKLIST = (
    "Close all elevated (Administrator) PowerShell windows (powershell.exe / pwsh.exe).",
    "Close all elevated (Administrator) Command Prompt and Windows Terminal windows.",
    "Close all elevated (Administrator) Python processes and IDEs.",
    "Close all settings/INI/config editors (Notepad, Notepad++, VS Code, WordPad, WinWord, Registry Editor).",
    "Close all HandEyeTracker tray, tester, and calibration applications.",
    "Verify standard non-elevated session in dedicated standard local Windows test account.",
)

CAMERA_APP_CLOSURE_CHECKLIST = (
    "Close Windows Camera (WindowsCamera.exe / Camera.exe).",
    "Close OBS Studio (obs64.exe), ffmpeg (ffmpeg.exe), Zoom, Teams, Discord, and browser webcam tabs.",
    "Verify zero camera-capture helper processes are running before pre-SWAP gate.",
)


def assert_native_execution_disabled(caller_context: str = "unspecified") -> None:
    require(
        NATIVE_EXECUTION_ENABLED is False,
        "Invariant violation: NATIVE_EXECUTION_ENABLED must be False",
        code="NATIVE_LOCK_VIOLATION",
    )
    raise GateFailure(
        "NATIVE_EXECUTION_DISABLED",
        f"Native execution is hard-disabled in E4_NATIVE_BINDING_CANDIDATE02_UNBOUND (caller={caller_context}). "
        "A separately versioned future bound candidate and exact-byte E5 pre-run review are required.",
    )


def _contains_synthetic_marker(obj) -> bool:
    if isinstance(obj, bool):
        return False
    if isinstance(obj, str):
        upper = obj.upper()
        return any(m in upper for m in SYNTHETIC_SENTINELS)
    if isinstance(obj, dict):
        if obj.get("synthetic") is True or obj.get("fixture_only") is True:
            return True
        return any(_contains_synthetic_marker(k) or _contains_synthetic_marker(v) for k, v in obj.items())
    if isinstance(obj, (list, tuple)):
        return any(_contains_synthetic_marker(x) for x in obj)
    return False


def validate_custody_volume_n2(
    roaming_parent: Path,
    local_parent: Path,
    custody_root: Path,
    *,
    injected_volumes: dict[str, dict] | None = None,
) -> dict:
    if injected_volumes is not None:
        v_roaming = injected_volumes["roaming"]
        v_local = injected_volumes["local"]
        v_custody = injected_volumes["custody"]
    else:
        v_roaming = volume_identity(roaming_parent)
        v_local = volume_identity(local_parent)
        v_custody = volume_identity(custody_root)

    require(
        v_roaming["volume_serial_hex"] == v_local["volume_serial_hex"],
        f"N2 failure: Roaming volume ({v_roaming['mount_root']} {v_roaming['volume_serial_hex']}) != "
        f"Local volume ({v_local['mount_root']} {v_local['volume_serial_hex']})",
        code="N2_APPDATA_VOLUME_SPLIT",
    )
    require(
        v_custody["volume_serial_hex"] == v_roaming["volume_serial_hex"]
        and v_custody["mount_root"].casefold() == v_roaming["mount_root"].casefold(),
        f"N2 failure: Custody volume ({v_custody['mount_root']} {v_custody['volume_serial_hex']}) != "
        f"AppData parent volume ({v_roaming['mount_root']} {v_roaming['volume_serial_hex']}). "
        "Same-volume custody is mandatory with zero 'where applicable' exceptions.",
        code="N2_CUSTODY_VOLUME_MISMATCH",
    )
    return {
        "n2_verified": True,
        "volume_mount": v_custody["mount_root"],
        "volume_serial_hex": v_custody["volume_serial_hex"],
        "filesystem": v_custody["filesystem"],
        "permanent_archive_policy": "independent_verified_byte_copy_after_restoration_verified",
    }


def validate_release_acceptance_r1(
    release_record: dict,
    *,
    observed_exe_sha256: str,
) -> dict:
    """R1 schema check ONLY — does NOT verify cryptographic authenticity of external acceptance."""
    require(isinstance(release_record, dict), "Release record must be a dict", code="R1_SCHEMA")
    require(
        not isinstance(release_record.get("e4_accepted"), bool) or release_record.get("e4_acceptance_ref"),
        "Caller-supplied Boolean cannot substitute for genuine E4 acceptance artifact",
        code="R1_BOOLEAN_SUBSTITUTION_REFUSED",
    )
    require(
        not _contains_synthetic_marker(release_record),
        "Synthetic Release fixture cannot authorize or bind a genuine Release",
        code="R1_SYNTHETIC_REFUSED",
    )
    commit_sha = str(release_record.get("commit_sha", "")).lower()
    tree_sha = str(release_record.get("tree_sha", "")).lower()
    merge_commit = str(release_record.get("merge_commit_sha", "")).lower()
    exe_sha = str(release_record.get("exe_sha256", "")).lower()
    build_sha = str(release_record.get("build_evidence_sha256", "")).lower()

    require(bool(HEX40_RE.fullmatch(commit_sha)), "Invalid or missing Release commit SHA", code="R1_BAD_COMMIT")
    require(commit_sha != UNMERGED_REV5_COMMIT, "Unmerged PR #17 Rev 5 commit is ineligible for binding (R1)", code="R1_UNMERGED_REV5_REJECTED")
    require(bool(HEX40_RE.fullmatch(tree_sha)), "Invalid or missing Release tree SHA", code="R1_BAD_TREE")
    require(
        release_record.get("merged_into_branch") == "first-full-working-demo"
        and bool(HEX40_RE.fullmatch(merge_commit))
        and release_record.get("merge_status") == "MERGED",
        "R1 failure: Release is not merged into official integration branch first-full-working-demo",
        code="R1_UNMERGED_RELEASE",
    )
    require(
        release_record.get("e4_acceptance_status") == "ACCEPTED"
        and isinstance(release_record.get("e4_acceptance_ref"), str)
        and len(release_record["e4_acceptance_ref"].strip()) >= 8
        and bool(HEX64_RE.fullmatch(str(release_record.get("e4_acceptance_artifact_sha256", "")).lower())),
        "R1 failure: Missing genuine Engineer 4 Release acceptance record and SHA-256",
        code="R1_MISSING_E4_ACCEPTANCE",
    )
    require(bool(HEX64_RE.fullmatch(exe_sha)), "Invalid Release executable SHA-256", code="R1_BAD_EXE_SHA")
    require(bool(HEX64_RE.fullmatch(build_sha)), "Missing reproducible build evidence SHA-256", code="R1_MISSING_BUILD_EVIDENCE")
    require(
        exe_sha == str(observed_exe_sha256).lower(),
        f"R1 failure: Observed executable SHA-256 ({observed_exe_sha256}) != Release SHA-256 ({exe_sha})",
        code="R1_EXE_HASH_MISMATCH",
    )
    return {
        "r1_schema_syntax_valid_not_authenticity_proof": True,
        "genuine_owner_or_cryptographic_authenticity_verified": False,
        "commit_sha": commit_sha,
        "tree_sha": tree_sha,
        "merge_commit_sha": merge_commit,
        "exe_sha256": exe_sha,
        "native_launch_still_disabled": True,
    }


def _validate_single_signer_auth(
    doc: dict,
    *,
    expected_signer_role: str,
    expected_date: str,
    expected_account: str,
    expected_exe_sha256: str,
    expected_operation: str,
    expected_video_sha256: str | None,
    expected_camera_protocol: str | None,
    used_auth_ids: set[str],
) -> str:
    require(isinstance(doc, dict), f"Missing {expected_signer_role} authorization record", code="R6_MISSING_AUTH")
    require(
        not _contains_synthetic_marker(doc),
        f"Synthetic {expected_signer_role} fixture cannot substitute for genuine written authorization (R6)",
        code="R6_SYNTHETIC_AUTH_REFUSED",
    )
    require(
        doc.get("authorization_type") == "INDIVIDUAL_RUN_AUTHORIZATION",
        f"R6 failure: {expected_signer_role} record is '{doc.get('authorization_type')}', not INDIVIDUAL_RUN_AUTHORIZATION",
        code="R6_CODE_REVIEW_NOT_RUN_AUTH",
    )
    require(
        doc.get("signer_role") == expected_signer_role
        and isinstance(doc.get("signer_identity"), str)
        and len(doc["signer_identity"].strip()) >= 3,
        f"R6 failure: Signer role/identity mismatch for {expected_signer_role}",
        code="R6_SIGNER_MISMATCH",
    )
    require(
        doc.get("decision") == "AUTHORIZED",
        f"R6 failure: {expected_signer_role} decision is not AUTHORIZED ({doc.get('decision')!r})",
        code="R6_NOT_AUTHORIZED",
    )
    auth_id = str(doc.get("authorization_id", "")).strip()
    require(len(auth_id) >= 12, f"R6 failure: Missing unique authorization_id for {expected_signer_role}", code="R6_BAD_AUTH_ID")
    require(auth_id not in used_auth_ids, f"R6 failure: Reused authorization_id refused: {auth_id}", code="R6_REUSED_AUTH")

    run_date = str(doc.get("authorized_date", ""))
    require(bool(DATE_ISO_RE.fullmatch(run_date)) and run_date == expected_date, f"R6 failure: Date mismatch ({run_date} != {expected_date})", code="R6_DATE_MISMATCH")
    require(doc.get("authorized_account") == expected_account, f"R6 failure: Account mismatch ({doc.get('authorized_account')} != {expected_account})", code="R6_ACCOUNT_MISMATCH")
    require(str(doc.get("exe_sha256", "")).lower() == expected_exe_sha256.lower(), "R6 failure: Authorized executable SHA-256 mismatch", code="R6_EXE_MISMATCH")
    require(doc.get("authorized_operation") == expected_operation, f"R6 failure: Authorized operation mismatch", code="R6_OPERATION_MISMATCH")

    if expected_operation == "file-backed-integration":
        vid_sha = str(doc.get("video_sha256", "")).lower()
        require(
            bool(expected_video_sha256) and bool(HEX64_RE.fullmatch(vid_sha)) and vid_sha == expected_video_sha256.lower(),
            "R6 failure: File-backed integration requires exact matching video SHA-256",
            code="R6_VIDEO_HASH_MISMATCH",
        )
        require(doc.get("camera_permitted") is False, "R6 failure: File-backed integration must set camera_permitted=false", code="R6_CAMERA_FORBIDDEN_IN_FILE_BACKED")
    elif expected_operation == "camera-backed-benchmark":
        require(doc.get("video_sha256") is None, "R6 failure: Camera-backed benchmark must NOT invent a video SHA-256", code="R6_CAMERA_INVENTED_VIDEO_HASH")
        require(
            bool(expected_camera_protocol)
            and doc.get("camera_protocol_id") == expected_camera_protocol
            and isinstance(doc.get("camera_device_spec"), str)
            and len(doc["camera_device_spec"].strip()) >= 3,
            "R6 failure: Camera-backed benchmark requires exact camera_device_spec and owner-approved camera_protocol_id",
            code="R6_CAMERA_PROTOCOL_MISMATCH",
        )
    else:
        raise GateFailure("R6_UNKNOWN_OPERATION", f"Unsupported operation mode: {expected_operation}")

    require(
        isinstance(doc.get("written_artifact_sha256"), str) and bool(HEX64_RE.fullmatch(doc["written_artifact_sha256"].lower())),
        f"R6 failure: Missing written_artifact_sha256 for {expected_signer_role}",
        code="R6_MISSING_ARTIFACT_HASH",
    )
    return auth_id


def validate_dual_run_authorization_r6(
    *,
    project_owner_auth: dict,
    engineer5_auth: dict,
    expected_date: str,
    expected_account: str,
    expected_exe_sha256: str,
    expected_operation: str,
    expected_video_sha256: str | None = None,
    expected_camera_protocol: str | None = None,
    used_auth_ids: set[str] | None = None,
) -> dict:
    """R6 schema & consistency check ONLY — does NOT prove external signer authenticity."""
    used = set(used_auth_ids or set())
    require(
        not isinstance(project_owner_auth, bool) and not isinstance(engineer5_auth, bool),
        "Caller-supplied Boolean cannot substitute for dual written component-owner authorization (R6)",
        code="R6_BOOLEAN_SUBSTITUTION_REFUSED",
    )
    po_id = _validate_single_signer_auth(
        project_owner_auth,
        expected_signer_role="PROJECT_OWNER",
        expected_date=expected_date,
        expected_account=expected_account,
        expected_exe_sha256=expected_exe_sha256,
        expected_operation=expected_operation,
        expected_video_sha256=expected_video_sha256,
        expected_camera_protocol=expected_camera_protocol,
        used_auth_ids=used,
    )
    e5_id = _validate_single_signer_auth(
        engineer5_auth,
        expected_signer_role="ENGINEER_5_OS_SAFETY",
        expected_date=expected_date,
        expected_account=expected_account,
        expected_exe_sha256=expected_exe_sha256,
        expected_operation=expected_operation,
        expected_video_sha256=expected_video_sha256,
        expected_camera_protocol=expected_camera_protocol,
        used_auth_ids=used,
    )
    require(po_id != e5_id, "R6 failure: Project Owner and Engineer 5 must issue distinct authorization IDs", code="R6_DUPLICATE_DUAL_ID")
    require(
        project_owner_auth["signer_identity"].strip().casefold() != engineer5_auth["signer_identity"].strip().casefold(),
        "R6 failure: Project Owner and Engineer 5 signers must be distinct individuals",
        code="R6_SAME_SIGNER_CONFLICT",
    )
    return {
        "r6_schema_syntax_valid_not_signer_authenticity_proof": True,
        "genuine_owner_or_cryptographic_authenticity_verified": False,
        "project_owner_auth_id": po_id,
        "engineer5_auth_id": e5_id,
        "operation": expected_operation,
        "native_launch_still_disabled": True,
    }


def verify_base_python_interpreter_t2(
    *,
    executable: str | Path | None = None,
    prefix: str | None = None,
    base_prefix: str | None = None,
) -> dict:
    exe = Path(executable if executable is not None else sys.executable).resolve()
    pref = Path(prefix if prefix is not None else sys.prefix).resolve()
    bpref = Path(base_prefix if base_prefix is not None else sys.base_prefix).resolve()
    require(pref == bpref, f"T2 failure: Virtual environment detected (prefix={pref} != base_prefix={bpref})", code="T2_VENV_REFUSED")
    for candidate_cfg in (exe.parent / "pyvenv.cfg", exe.parent.parent / "pyvenv.cfg"):
        require(not exists(candidate_cfg), f"T2 failure: pyvenv.cfg adjacent to interpreter ({candidate_cfg})", code="T2_PYVENV_CFG_FOUND")
    require(exe.name.casefold() in ("python.exe", "python3.exe"), f"T2 failure: Unexpected Python binary name ({exe.name})", code="T2_BAD_INTERPRETER_NAME")
    require(exists(exe), f"T2 failure: Interpreter does not exist ({exe})", code="T2_INTERPRETER_MISSING")
    return {"t2_verified": True, "base_python": str(exe), "base_prefix": str(bpref)}


def validate_exclusive_witness_destination_r2(witness_path: Path, attempt_dir: Path) -> dict:
    w = Path(witness_path)
    att = Path(attempt_dir)
    plain_path(att)
    plain_path(w)
    require(att in w.parents, f"R2 failure: Witness path {w} must reside inside attempt dir {att}", code="R2_OUTSIDE_ATTEMPT")
    require(not exists(w), f"R2 failure: Witness destination already exists (no overwrite permitted): {w}", code="R2_WITNESS_ALREADY_EXISTS")
    return {"r2_verified": True, "witness_path": str(w)}


def validate_no_camera_evidence_r3(evidence: dict, *, expected_video_path: Path, expected_video_sha256: str) -> dict:
    require(isinstance(evidence, dict), "R3 failure: Missing affirmative no-camera evidence record", code="R3_MISSING_EVIDENCE")
    vid = Path(str(evidence.get("video_path", "")))
    require(vid.is_absolute() and exists(vid), f"R3 failure: Video file missing or non-absolute: {vid}", code="R3_VIDEO_MISSING")
    actual_sha = sha256_file(vid)
    require(
        actual_sha.lower() == expected_video_sha256.lower() and vid.resolve() == Path(expected_video_path).resolve(),
        f"R3 failure: Video file identity mismatch",
        code="R3_VIDEO_HASH_MISMATCH",
    )
    require(
        evidence.get("cli_has_video_flag") is True and evidence.get("cli_has_camera_flag") is False,
        "R3 failure: CLI must specify --video and omit --camera",
        code="R3_CLI_SOURCE_INVALID",
    )
    method = str(evidence.get("affirmative_check_method", ""))
    require(
        method in ("win32_device_audit_and_stdout_video_banner", "os_camera_handle_audit_and_stdout_video_banner"),
        f"R3 failure: Weak or missing affirmative no-camera check method ({method!r})",
        code="R3_WEAK_NO_CAMERA_CHECK",
    )
    require(
        evidence.get("camera_app_handles_detected") == 0
        and evidence.get("engine_camera_backend_opened") is False
        and evidence.get("stdout_source_kind") == "video_file",
        "R3 failure: Affirmative zero-camera evidence conditions not satisfied",
        code="R3_CAMERA_ACTIVITY_OR_UNVERIFIED",
    )
    return {"r3_verified": True, "video_sha256": actual_sha, "affirmative_check_method": method}


def validate_stop_check_receipt_b1(
    receipt: dict,
    *,
    session_id: str,
    used_receipt_hashes: set[str] | None = None,
    allow_disposable_synthetic_receipt: bool = False,
) -> dict:
    """B1/S1: Mandatory pre-SWAP stop-check gate.

    Explicitly separates `OPERATOR_CONSOLE_SIGINT_RECEIPT` from `DISPOSABLE_TEST_SYNTHETIC_RECEIPT`.
    Rejects zero-hash receipts, archived 8.672 s Candidate 02 receipt, reused receipts, wrong session,
    and synthetic receipts unless explicitly allowed ONLY for disposable offline tests.
    """
    require(isinstance(receipt, dict), "B1/S1 failure: Missing pre-SWAP stop-check receipt", code="B1_MISSING_STOP_CHECK")
    kind = receipt.get("receipt_kind")
    require(
        kind in ("OPERATOR_CONSOLE_SIGINT_RECEIPT", "DISPOSABLE_TEST_SYNTHETIC_RECEIPT"),
        f"B1/S1 failure: Missing or invalid receipt_kind ({kind!r})",
        code="B1_INVALID_RECEIPT_KIND",
    )
    if kind == "DISPOSABLE_TEST_SYNTHETIC_RECEIPT":
        require(
            allow_disposable_synthetic_receipt is True,
            "B1/S1 failure: Synthetic test stop-check receipt CANNOT satisfy a genuine pre-SWAP gate",
            code="B1_SYNTHETIC_RECEIPT_REFUSED",
        )
        require(
            receipt.get("genuine_operator_sigint_proven") is False and receipt.get("synthetic_test_only") is True,
            "B1/S1 failure: Disposable synthetic receipt must explicitly declare genuine_operator_sigint_proven=False",
            code="B1_SYNTHETIC_LABEL_MISSING",
        )
    else:
        require(
            receipt.get("genuine_operator_sigint_proven") is True and receipt.get("synthetic_test_only") is False,
            "B1/S1 failure: Operator receipt flags inconsistent",
            code="B1_OPERATOR_FLAG_MISMATCH",
        )

    receipt_hash = str(receipt.get("receipt_sha256", "")).lower()
    require(bool(HEX64_RE.fullmatch(receipt_hash)), "B1/S1 failure: Invalid receipt_sha256", code="B1_BAD_RECEIPT_HASH")
    require(
        receipt_hash != ZERO_HASH_64,
        "B1/S1 failure: Zero-hash receipt (00..00) is unconditionally refused",
        code="B1_ZERO_HASH_RECEIPT_REFUSED",
    )
    require(
        receipt_hash != ARCHIVED_HUMAN_STOP_CHECK_SHA256,
        "B1/S1 failure: Archived 8.672 s Candidate 02 receipt is reference-only and NEVER reusable",
        code="B1_ARCHIVED_RECEIPT_REUSE_REFUSED",
    )
    if used_receipt_hashes and receipt_hash in used_receipt_hashes:
        raise GateFailure("B1_REUSED_RECEIPT", f"Stop-check receipt already used: {receipt_hash}")

    require(receipt.get("session_id") == session_id, "B1/S1 failure: Stop-check receipt session_id mismatch", code="B1_SESSION_MISMATCH")
    require(receipt.get("passed") is True and receipt.get("sigint_received_count") == 1, "B1/S1 failure: Stop check did not record exactly one SIGINT", code="B1_STOP_CHECK_FAILED")
    require(receipt.get("console_ignore_cleared") is True, "B1/S1 failure: SetConsoleCtrlHandler(NULL, FALSE) not confirmed", code="B1_IGNORE_STATE_NOT_CLEARED")
    require(
        isinstance(receipt.get("elapsed_s"), (int, float)) and 0.0 < float(receipt["elapsed_s"]) <= 30.0,
        "B1/S1 failure: Invalid stop-check elapsed duration",
        code="B1_BAD_ELAPSED",
    )
    return {
        "b1_verified": True,
        "receipt_kind": kind,
        "genuine_operator_sigint_proven": (kind == "OPERATOR_CONSOLE_SIGINT_RECEIPT"),
        "session_id": session_id,
        "receipt_sha256": receipt_hash,
        "elapsed_s": float(receipt["elapsed_s"]),
    }


def enforce_no_qualification_bypass(result_record: dict) -> dict:
    require(isinstance(result_record, dict), "Result record must be a dict", code="QUAL_SCHEMA")
    require(result_record.get("scored_responsiveness_authorized") is False, "Qualification bypass refused", code="QUALIFICATION_BYPASS_REFUSED")
    require(result_record.get("formal_qualified_segments") == 0, "Qualification bypass refused", code="QUALIFICATION_BYPASS_REFUSED")
    require(
        result_record.get("formal_fast_v2_verdict") in (None, "NOT_AUTHORIZED", "UNSCORED_ONLY"),
        "Qualification bypass refused",
        code="QUALIFICATION_BYPASS_REFUSED",
    )
    return {"qualification_lock_verified": True}


def validate_admin_checklist_n4(checklist_ack: dict) -> dict:
    require(isinstance(checklist_ack, dict), "N4 checklist acknowledgment missing", code="N4_MISSING")
    confirmed = checklist_ack.get("confirmed_items")
    require(
        isinstance(confirmed, list) and all(item in confirmed for item in ADMIN_WINDOW_CLOSURE_CHECKLIST),
        "N4 failure: Not all administrator-window closure checklist items were confirmed",
        code="N4_INCOMPLETE_CHECKLIST",
    )
    require(checklist_ack.get("elevated_token_detected") is False, "N4 failure: Elevated token detected", code="N4_ELEVATED_SESSION_REFUSED")
    return {"n4_verified": True, "items_confirmed": len(ADMIN_WINDOW_CLOSURE_CHECKLIST)}
