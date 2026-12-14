"""Pinned branch-specific composition entry point for E4 Prospective Candidate v1.1-A1-E4-Candidate04.

STATUS: PROPOSED — NOT YET ADOPTED.
  - Engineer 1 (Karim Hossam) approval: PENDING.
  - Engineer 4 (Basselad) final acceptance: PENDING.
  - Project-owner disposition: PENDING.

Targeted Acceptance Corrections over Candidate03 (preserving all verified J1-J3 fixes):
  1. Complete Campaign Attestation Gate:
     - Explicitly defines REQUIRED_CAMPAIGN_ATTESTATION_FIELDS (11 independent expectation fields).
     - Empty expected_campaign={} or None returns `unverified_no_expected_campaign` (NEVER attested).
     - Partial expected_campaign returns `partially_verified_campaign_expectations` listing exact
       missing fields (NEVER attested).
     - Unknown expectation keys fail closed.
     - Separates `wire_level_prerequisites_met` from `complete_campaign_attestation_met`;
       `qualification_prerequisites_met` requires BOTH.
  2. External Custody Verification for RC4 Independent Launch Provenance:
     - Caller-supplied provenance labels (`provenance_kind == "independent_supervisor_record"`)
       ALONE NEVER establish `independent_launch_corroboration_established = True`.
     - Genuine independent corroboration requires verifiable external sealed custody artifacts
       (`external_custody_bundle`: `seal_path`, `launch_intent_path`, `expected_seal_sha256`)
       verified byte-for-byte via SHA-256 at the composition boundary against `receiver.identity`
       and `receipt.argv`.
     - Without external custody verification, reports `caller_claimed_independent_unverified_requires_external_custody`
       with `independent_launch_corroboration_established = False` and explicit limitation.
     - Preserves mandatory `actual_process_exit_code`, pinned unchanged `contract_wire.py` (11,158 B)
       and `recorder_refusal.py` (4,692 B), and keeps archived Rev 5 RC4 strictly historical compatibility.
  3. Zero runtime `assert` statements (safe under Python -O).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import types
from typing import Any, Dict, List, Optional, Tuple

from e4_b4b_chronology_validator_candidate04 import (
    ADOPTION_STATUS,
    CANDIDATE_ID,
    PRE_READY_REASONS,
    require,
    require_dict,
    require_int,
    validate_witness_candidate04,
)

PINNED_CONTRACT_WIRE_SIZE = 11158
PINNED_CONTRACT_WIRE_SHA256 = "5a8147f74d9459cd49da7fd6974c1784c0dee59bfc51a64e28ba6900269ec18a"

PINNED_RECORDER_REFUSAL_SIZE = 4692
PINNED_RECORDER_REFUSAL_SHA256 = "73702df0d82bd02092d52ac3ffdabf968cee3e5a5c3be99a3ed7e0b947d1378b"

DEFAULT_CONTRACT_WIRE_PATH = Path(
    r"D:\GitHub\E4_FAST_HAND_V2_TEAM_REVIEW\offline-timing-lab-v0.2-contract-v1.1\contract_wire.py"
)
DEFAULT_RECORDER_REFUSAL_PATH = Path(
    r"D:\GitHub\E4_PR17_Rev3_independent_1796334552937\consumer-copy\rc4\recorder_refusal.py"
)

ALLOWED_PROVENANCE_KINDS = (
    "independent_supervisor_record",
    "historical_archive_compatibility_only",
    "synthetic_test_fixture",
)

CONFIG_CAMPAIGN_FIELDS = (
    "requested_seconds",
    "frame_policy",
    "os_mode",
    "filter_mode",
    "hand_enabled",
    "gaze_enabled",
)
CAMERA_CAMPAIGN_FIELDS = (
    "requested_backend",
    "negotiated_backend",
    "width",
    "height",
)
REQUIRED_CAMPAIGN_ATTESTATION_FIELDS = CONFIG_CAMPAIGN_FIELDS + CAMERA_CAMPAIGN_FIELDS + ("require_live_camera",)


def resolve_contract_wire_path(override: Optional[Path] = None) -> Path:
    if override is not None:
        return Path(override)
    env_val = os.environ.get("E4_CONTRACT_WIRE_PATH")
    return Path(env_val) if env_val else DEFAULT_CONTRACT_WIRE_PATH


def resolve_recorder_refusal_path(override: Optional[Path] = None) -> Path:
    if override is not None:
        return Path(override)
    env_val = os.environ.get("E4_RECORDER_REFUSAL_PATH")
    return Path(env_val) if env_val else DEFAULT_RECORDER_REFUSAL_PATH


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def load_pinned_module(
    file_path: Path,
    *,
    expected_size: int,
    expected_sha256: str,
    label: str,
) -> Tuple[types.ModuleType, Dict[str, Any]]:
    p = Path(file_path)
    require(p.exists() and p.is_file(), f"pinned dependency '{label}' missing: {p}")
    raw_bytes = p.read_bytes()
    actual_size = len(raw_bytes)
    actual_sha256 = hashlib.sha256(raw_bytes).hexdigest().lower()

    require(
        actual_size == expected_size and actual_sha256 == expected_sha256.lower(),
        f"pinned dependency '{label}' identity mismatch at {p}: "
        f"got size={actual_size} sha256={actual_sha256}, "
        f"expected size={expected_size} sha256={expected_sha256.lower()}",
    )

    source_text = raw_bytes.decode("utf-8")
    mod = types.ModuleType(f"_pinned_{label}_{actual_sha256[:12]}")
    mod.__file__ = str(p)
    exec(compile(source_text, str(p), "exec"), mod.__dict__)

    return mod, {
        "label": label,
        "path": str(p),
        "size": actual_size,
        "sha256": actual_sha256,
        "pinned_verified": True,
    }


def _validate_receiver_shape(receiver: Any) -> Dict[str, Any]:
    rx = require_dict(receiver, "receiver")
    require(isinstance(rx.get("identity"), str) and bool(rx["identity"]), "malformed receiver.identity")
    _ = require_int(rx.get("frequency"), "receiver.frequency")
    require(isinstance(rx.get("packets"), list), "malformed receiver.packets")
    return rx


def _validate_receipt_shape(receipt: Any) -> Dict[str, Any]:
    rec = require_dict(receipt, "receipt")
    require(isinstance(rec.get("exe"), str) and bool(rec["exe"]), "malformed receipt.exe")
    require(
        isinstance(rec.get("argv"), list) and len(rec["argv"]) > 0 and all(type(x) is str for x in rec["argv"]),
        "malformed receipt.argv",
    )
    _ = require_int(rec.get("exit_code"), "receipt.exit_code")
    require(isinstance(rec.get("shutdown_reason"), str), "malformed receipt.shutdown_reason")
    require(isinstance(rec.get("counts"), dict), "malformed receipt.counts")
    return rec


def _verify_rc4_return_contract(rc4_result: Any) -> Dict[str, Any]:
    d = require_dict(rc4_result, "recorder_refusal.recognize() return value")
    require(d.get("classification") == "pre_ready_recorder_collision", "unexpected RC4 return classification")
    require(d.get("eligible") is False, "RC4 return eligible must be False")
    require(
        type(d.get("formal_qualified_segments")) is int and d["formal_qualified_segments"] == 0,
        "RC4 return formal_qualified_segments must be 0",
    )
    require(
        d.get("scored_responsiveness_authorized") is False,
        "RC4 return scored_responsiveness_authorized must be False",
    )
    require(
        isinstance(d.get("attempt_accounting"), str) and bool(d["attempt_accounting"].strip()),
        "RC4 return attempt_accounting missing",
    )
    return d


def _check_campaign_attestation(
    witness: Dict[str, Any],
    source_mode: str,
    expected_campaign: Optional[Dict[str, Any]],
) -> Tuple[str, List[str], List[str]]:
    """Verify independently established campaign expectations.

    Returns (status, mismatches, missing_required_fields):
      - `unverified_no_expected_campaign`: expected_campaign is None or empty {}
      - `campaign_attestation_mismatch`: one or more supplied fields disagree with witness
      - `partially_verified_campaign_expectations`: supplied fields match, but required fields omitted
      - `attested_to_expected_campaign`: ALL 11 required fields supplied and matched
    """
    if expected_campaign is None:
        return "unverified_no_expected_campaign", [], list(REQUIRED_CAMPAIGN_ATTESTATION_FIELDS)

    exp = require_dict(expected_campaign, "expected_campaign")
    unknown_keys = sorted(set(exp.keys()) - set(REQUIRED_CAMPAIGN_ATTESTATION_FIELDS))
    require(not unknown_keys, f"unsupported expected_campaign field(s): {unknown_keys}")

    if len(exp) == 0:
        return "unverified_no_expected_campaign", [], list(REQUIRED_CAMPAIGN_ATTESTATION_FIELDS)

    cfg = witness["config"]
    cam = witness["camera"]
    mismatches: List[str] = []
    missing_fields = [k for k in REQUIRED_CAMPAIGN_ATTESTATION_FIELDS if k not in exp]

    for k in CONFIG_CAMPAIGN_FIELDS:
        if k in exp and cfg.get(k) != exp[k]:
            mismatches.append(f"config.{k}: got {cfg.get(k)!r}, expected {exp[k]!r}")
    for k in CAMERA_CAMPAIGN_FIELDS:
        if k in exp and cam.get(k) != exp[k]:
            mismatches.append(f"camera.{k}: got {cam.get(k)!r}, expected {exp[k]!r}")
    if "require_live_camera" in exp:
        require(type(exp["require_live_camera"]) is bool, "expected_campaign.require_live_camera must be bool")
        if exp["require_live_camera"] is True and source_mode != "live_camera_reported":
            mismatches.append(f"source_mode={source_mode} is not live_camera_reported")

    if mismatches:
        return "campaign_attestation_mismatch", mismatches, missing_fields
    if missing_fields:
        return "partially_verified_campaign_expectations", [], missing_fields
    return "attested_to_expected_campaign", [], []


def _verify_external_sealed_custody_for_rc4(
    custody_bundle: Any,
    *,
    expected_identity: str,
    expected_argv: List[str],
) -> Dict[str, Any]:
    """Verify separately preserved sealed external launch-intent custody artifacts at composition boundary."""
    cb = require_dict(custody_bundle, "external_custody_bundle")
    seal_path = Path(str(cb.get("seal_path", "")))
    intent_path = Path(str(cb.get("launch_intent_path", "")))
    expected_seal_sha = str(cb.get("expected_seal_sha256", "")).lower()
    require(len(expected_seal_sha) == 64 and all(c in "0123456789abcdef" for c in expected_seal_sha), "invalid expected_seal_sha256")
    require(seal_path.is_file() and intent_path.is_file(), "external custody seal_path or launch_intent_path missing")

    actual_seal_sha = _sha256_file(seal_path)
    require(actual_seal_sha == expected_seal_sha, f"external seal SHA-256 mismatch: {actual_seal_sha} != {expected_seal_sha}")

    seal_doc = require_dict(json.loads(seal_path.read_text(encoding="utf-8")), "seal.json")
    require(seal_doc.get("identity") == expected_identity, "external seal identity mismatch")
    seal_files = require_dict(seal_doc.get("files"), "seal.json files")
    intent_entry = require_dict(seal_files.get(intent_path.name), f"seal.json missing {intent_path.name}")
    actual_intent_sha = _sha256_file(intent_path)
    require(
        actual_intent_sha == str(intent_entry.get("sha256", "")).lower()
        and intent_path.stat().st_size == intent_entry.get("size"),
        "external launch-intent SHA-256 or size disagrees with verified seal.json",
    )

    intent_doc = require_dict(json.loads(intent_path.read_text(encoding="utf-8")), "launch-intent.json")
    require(intent_doc.get("attempt") == expected_identity, "external launch-intent attempt identity mismatch")
    require(intent_doc.get("argv") == expected_argv, "external launch-intent argv disagrees with expected_argv")
    require(intent_doc.get("synthetic") is not True and intent_doc.get("is_disposable_mock") is not True, "synthetic/mock launch-intent refused")
    return {
        "verified": True,
        "seal_sha256": actual_seal_sha,
        "launch_intent_sha256": actual_intent_sha,
        "identity": expected_identity,
    }


def compose_branch_a_duration(
    witness: Dict[str, Any],
    *,
    receiver: Optional[Dict[str, Any]] = None,
    expected_campaign: Optional[Dict[str, Any]] = None,
    contract_wire_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Branch A: Normal duration_elapsed completion composed with pinned unchanged frozen contract_wire.py."""
    base = validate_witness_candidate04(witness)
    require(
        base["shutdown_reason"] == "duration_elapsed",
        f"Branch A accepts only duration_elapsed, got {base['shutdown_reason']}",
    )

    cw_path = resolve_contract_wire_path(contract_wire_path)
    cw, dep_prov = load_pinned_module(
        cw_path,
        expected_size=PINNED_CONTRACT_WIRE_SIZE,
        expected_sha256=PINNED_CONTRACT_WIRE_SHA256,
        label="contract_wire",
    )

    frozen_lifecycle_ok = False
    frozen_lifecycle_err: Optional[str] = None
    try:
        cw.check_lifecycle(witness)
        frozen_lifecycle_ok = True
    except Exception as exc:
        frozen_lifecycle_err = f"{type(exc).__name__}: {exc}"

    frozen_anchor_ok: Optional[bool] = None
    frozen_anchor_err: Optional[str] = None
    frozen_anchor_metrics: Optional[Dict[str, Any]] = None
    if receiver is not None:
        _validate_receiver_shape(receiver)
        try:
            frozen_anchor_metrics = cw.anchor_stats(witness, receiver)
            frozen_anchor_ok = True
        except Exception as exc:
            frozen_anchor_ok = False
            frozen_anchor_err = f"{type(exc).__name__}: {exc}"

    attest_status, attest_mismatches, attest_missing = _check_campaign_attestation(
        witness, base["source_mode"], expected_campaign
    )

    nonqual = list(base["nonqualifying_reasons"])
    limitations = list(base["limitations"])
    if not frozen_lifecycle_ok:
        nonqual.append(f"frozen_check_lifecycle_failed:{frozen_lifecycle_err}")
    if receiver is None:
        nonqual.append("receiver_missing_for_frozen_anchor_stats")
        limitations.append("frozen_anchor_stats_unverified_missing_receiver")
    elif not frozen_anchor_ok:
        nonqual.append(f"frozen_anchor_stats_failed:{frozen_anchor_err}")
    if attest_status == "unverified_no_expected_campaign":
        limitations.append("campaign_attestation_unverified_no_expected_campaign")
    elif attest_status == "partially_verified_campaign_expectations":
        limitations.append(f"campaign_attestation_partial_missing:{','.join(attest_missing)}")
    elif attest_status == "campaign_attestation_mismatch":
        nonqual.extend([f"campaign_mismatch:{m}" for m in attest_mismatches])

    wire_prereqs_met = bool(
        base["chronology_valid"]
        and base["witness_valid"]
        and base["metadata_valid"]
        and base["qualification_prerequisites_met"]
        and frozen_lifecycle_ok
        and (frozen_anchor_ok is True)
        and attest_status != "campaign_attestation_mismatch"
    )
    complete_campaign_attestation_met = bool(attest_status == "attested_to_expected_campaign")
    prereqs_met = bool(wire_prereqs_met and complete_campaign_attestation_met)

    return {
        "candidate_id": CANDIDATE_ID,
        "adoption_status": ADOPTION_STATUS,
        "composed_branch": "Branch_A_duration_elapsed",
        "shutdown_reason": "duration_elapsed",
        "process_exit_code": base["process_exit_code"],
        "chronology_valid": base["chronology_valid"],
        "chronology_disposition": base["chronology_disposition"],
        "evidence_completeness": base["evidence_completeness"],
        "missing_evidence": base["missing_evidence"],
        "metadata_valid": base["metadata_valid"],
        "source_mode": base["source_mode"],
        "campaign_attestation_status": attest_status,
        "campaign_attestation_mismatches": attest_mismatches,
        "campaign_attestation_missing_fields": attest_missing,
        "witness_valid": base["witness_valid"],
        "rc4_corroboration_outcome": "not_applicable",
        "external_corroboration_established": False,
        "independent_launch_corroboration_established": False,
        "historical_rc4_compatibility_verified": False,
        "frozen_check_lifecycle_passed": frozen_lifecycle_ok,
        "frozen_check_lifecycle_error": frozen_lifecycle_err,
        "frozen_anchor_stats_passed": frozen_anchor_ok,
        "frozen_anchor_stats_error": frozen_anchor_err,
        "frozen_anchor_stats_metrics": frozen_anchor_metrics,
        "wire_level_prerequisites_met": wire_prereqs_met,
        "complete_campaign_attestation_met": complete_campaign_attestation_met,
        "qualification_prerequisites_met": prereqs_met,
        "formal_scoring_authorized": False,
        "formal_qualified_segments": 0,
        "limitations": limitations,
        "nonqualifying_reasons": nonqual,
        "pinned_dependencies": [dep_prov],
        "governance_notice": (
            "Wire-level prerequisites and complete campaign attestation are reported separately. "
            "Synthetic/file-backed/unscored duration attempts are NEVER promoted to formal physical "
            "responsiveness qualification."
        ),
        "chronology_result": base,
    }


def compose_branch_b_abnormal(witness: Dict[str, Any]) -> Dict[str, Any]:
    """Branch B: Active abnormal shutdown (Clauses 2, 3, 4a, 4b). Always ineligible for scoring."""
    base = validate_witness_candidate04(witness)
    require(
        base["branch"] == "B_active_abnormal",
        f"Branch B accepts only active abnormal shutdowns, got {base['branch']}",
    )
    return {
        "candidate_id": CANDIDATE_ID,
        "adoption_status": ADOPTION_STATUS,
        "composed_branch": "Branch_B_active_abnormal",
        "shutdown_reason": base["shutdown_reason"],
        "signal_subtype": base["signal_subtype"],
        "process_exit_code": base["process_exit_code"],
        "chronology_branch": base["chronology_branch"],
        "chronology_disposition": base["chronology_disposition"],
        "chronology_valid": base["chronology_valid"],
        "evidence_completeness": base["evidence_completeness"],
        "missing_evidence": base["missing_evidence"],
        "metadata_valid": base["metadata_valid"],
        "source_mode": base["source_mode"],
        "campaign_attestation_status": "not_applicable_abnormal",
        "witness_valid": base["witness_valid"],
        "rc4_corroboration_outcome": "not_applicable",
        "external_corroboration_established": False,
        "independent_launch_corroboration_established": False,
        "historical_rc4_compatibility_verified": False,
        "frozen_check_lifecycle_passed": None,
        "frozen_anchor_stats_passed": None,
        "ownership_evidence_level": base["ownership_evidence_level"],
        "inferred_g_run_transition_owner": base["inferred_g_run_transition_owner"],
        "wire_level_prerequisites_met": False,
        "complete_campaign_attestation_met": False,
        "qualification_prerequisites_met": False,
        "formal_scoring_authorized": False,
        "formal_qualified_segments": 0,
        "limitations": base["limitations"],
        "nonqualifying_reasons": base["nonqualifying_reasons"],
        "pinned_dependencies": [],
        "chronology_result": base,
    }


def compose_branch_c_pre_ready(
    witness: Dict[str, Any],
    *,
    receiver: Optional[Dict[str, Any]] = None,
    receipt: Optional[Dict[str, Any]] = None,
    actual_process_exit_code: Optional[int] = None,
    stderr: Optional[str] = None,
    stdout: Optional[str] = None,
    launch_expectations: Optional[Dict[str, Any]] = None,
    external_custody_bundle: Optional[Dict[str, Any]] = None,
    recorder_refusal_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Branch C: Pre-ready abort / RC4-01 recorder refusal with external custody verification."""
    base = validate_witness_candidate04(witness)
    require(
        base["branch"] == "C_pre_ready_abort",
        f"Branch C accepts only pre-ready aborts, got {base['branch']}",
    )
    reason = base["shutdown_reason"]
    rc = base["process_exit_code"]

    if reason == "init_failed" and rc == 4:
        if (
            receiver is None
            or receipt is None
            or actual_process_exit_code is None
            or not isinstance(stderr, str)
            or not isinstance(stdout, str)
            or not isinstance(launch_expectations, dict)
        ):
            raise ValueError(
                "EXTERNAL CORROBORATION NOT ESTABLISHED: RC4-01 init_failed exit_code=4 requires "
                "receiver, receipt, mandatory actual_process_exit_code, stderr, stdout, and structured "
                "launch_expectations (expected_identity, expected_argv, provenance_kind, provenance_source)"
            )

        actual_rc = require_int(actual_process_exit_code, "actual_process_exit_code")
        rx = _validate_receiver_shape(receiver)
        rec = _validate_receipt_shape(receipt)
        require(
            actual_rc == 4 and rec["exit_code"] == 4,
            f"EXTERNAL CORROBORATION NOT ESTABLISHED: actual_process_exit_code={actual_rc} or receipt.exit_code={rec['exit_code']} != 4",
        )

        exp_id = launch_expectations.get("expected_identity")
        exp_argv = launch_expectations.get("expected_argv")
        prov_kind = launch_expectations.get("provenance_kind")
        prov_src = launch_expectations.get("provenance_source")
        if (
            not isinstance(exp_id, str)
            or not exp_id.strip()
            or not isinstance(exp_argv, list)
            or len(exp_argv) == 0
            or not all(type(x) is str and bool(x) for x in exp_argv)
            or not isinstance(prov_kind, str)
            or prov_kind not in ALLOWED_PROVENANCE_KINDS
            or not isinstance(prov_src, str)
            or not prov_src.strip()
        ):
            raise ValueError(
                "EXTERNAL CORROBORATION NOT ESTABLISHED: malformed launch_expectations "
                "(requires non-empty expected_identity, expected_argv, valid provenance_kind, and provenance_source)"
            )

        rc4_path = resolve_recorder_refusal_path(recorder_refusal_path)
        rc4_mod, dep_prov = load_pinned_module(
            rc4_path,
            expected_size=PINNED_RECORDER_REFUSAL_SIZE,
            expected_sha256=PINNED_RECORDER_REFUSAL_SHA256,
            label="recorder_refusal",
        )
        raw_rc4_res = rc4_mod.recognize(
            witness,
            rx,
            rec,
            stderr,
            stdout,
            expected_identity=exp_id,
            expected_argv=exp_argv,
        )
        verified_rc4 = _verify_rc4_return_contract(raw_rc4_res)

        custody_proof: Optional[Dict[str, Any]] = None
        if prov_kind == "independent_supervisor_record":
            if external_custody_bundle is not None:
                custody_proof = _verify_external_sealed_custody_for_rc4(
                    external_custody_bundle,
                    expected_identity=exp_id,
                    expected_argv=exp_argv,
                )
                outcome = "independently_corroborated_rc4_via_verified_external_custody"
                classification = "pre_ready_recorder_collision_independently_corroborated"
                ind_corrob = True
                witness_valid = True
                completeness = "empty_pre_ready_independently_corroborated"
                lims: List[str] = []
            else:
                # Caller label ALONE never establishes independent corroboration!
                outcome = "caller_claimed_independent_unverified_requires_external_custody"
                classification = "pre_ready_recorder_collision_unverified_caller_provenance_label"
                ind_corrob = False
                witness_valid = False
                completeness = "empty_pre_ready_external_custody_unverified"
                lims = [
                    "caller_provenance_label_alone_cannot_establish_independent_launch_record",
                    "independent_provenance_requires_external_trusted_custody_check",
                ]
        elif prov_kind == "historical_archive_compatibility_only":
            outcome = "historical_compatibility_only"
            classification = "pre_ready_recorder_collision_historical_compatibility_only"
            ind_corrob = False
            witness_valid = False
            completeness = "empty_pre_ready_historical_compatibility_only"
            lims = ["independent_supervisor_launch_record_absent_historical_compatibility_only"]
        else:
            outcome = "synthetic_test_fixture_only"
            classification = "pre_ready_recorder_collision_synthetic_fixture_only"
            ind_corrob = False
            witness_valid = False
            completeness = "empty_pre_ready_synthetic_fixture_only"
            lims = ["synthetic_test_fixture_cannot_establish_real_launch_corroboration"]

        return {
            "candidate_id": CANDIDATE_ID,
            "adoption_status": ADOPTION_STATUS,
            "composed_branch": "Branch_C_pre_ready_abort",
            "classification": classification,
            "shutdown_reason": reason,
            "process_exit_code": rc,
            "chronology_valid": True,
            "chronology_disposition": "valid_empty_pre_ready_rc4",
            "evidence_completeness": completeness,
            "missing_evidence": [] if ind_corrob else ["verified_external_sealed_launch_custody"],
            "metadata_valid": base["metadata_valid"],
            "source_mode": base["source_mode"],
            "campaign_attestation_status": "not_applicable_pre_ready",
            "witness_valid": witness_valid,
            "rc4_corroboration_outcome": outcome,
            "launch_expectations_provenance": {"kind": prov_kind, "source": prov_src},
            "external_custody_verification": custody_proof,
            "external_corroboration_established": ind_corrob,
            "independent_launch_corroboration_established": ind_corrob,
            "historical_rc4_compatibility_verified": True,
            "rc4_recognize_result": verified_rc4,
            "frozen_check_lifecycle_passed": None,
            "frozen_anchor_stats_passed": None,
            "wire_level_prerequisites_met": False,
            "complete_campaign_attestation_met": False,
            "qualification_prerequisites_met": False,
            "formal_scoring_authorized": False,
            "formal_qualified_segments": 0,
            "limitations": lims,
            "nonqualifying_reasons": ["pre_ready_recorder_collision:init_failed:rc=4"],
            "pinned_dependencies": [dep_prov],
            "chronology_result": base,
        }

    return {
        "candidate_id": CANDIDATE_ID,
        "adoption_status": ADOPTION_STATUS,
        "composed_branch": "Branch_C_pre_ready_abort",
        "classification": "pre_ready_abort",
        "shutdown_reason": reason,
        "process_exit_code": rc,
        "chronology_valid": base["chronology_valid"],
        "chronology_disposition": base["chronology_disposition"],
        "evidence_completeness": base["evidence_completeness"],
        "missing_evidence": base["missing_evidence"],
        "metadata_valid": base["metadata_valid"],
        "source_mode": base["source_mode"],
        "campaign_attestation_status": "not_applicable_pre_ready",
        "witness_valid": base["witness_valid"],
        "rc4_corroboration_outcome": "not_applicable",
        "external_corroboration_established": False,
        "independent_launch_corroboration_established": False,
        "historical_rc4_compatibility_verified": False,
        "rc4_recognize_result": None,
        "frozen_check_lifecycle_passed": None,
        "frozen_anchor_stats_passed": None,
        "wire_level_prerequisites_met": False,
        "complete_campaign_attestation_met": False,
        "qualification_prerequisites_met": False,
        "formal_scoring_authorized": False,
        "formal_qualified_segments": 0,
        "limitations": base["limitations"],
        "nonqualifying_reasons": base["nonqualifying_reasons"],
        "pinned_dependencies": [],
        "chronology_result": base,
    }


def evaluate_witness_composed(
    witness: Dict[str, Any],
    *,
    receiver: Optional[Dict[str, Any]] = None,
    receipt: Optional[Dict[str, Any]] = None,
    actual_process_exit_code: Optional[int] = None,
    stderr: Optional[str] = None,
    stdout: Optional[str] = None,
    launch_expectations: Optional[Dict[str, Any]] = None,
    external_custody_bundle: Optional[Dict[str, Any]] = None,
    expected_campaign: Optional[Dict[str, Any]] = None,
    contract_wire_path: Optional[Path] = None,
    recorder_refusal_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Dispatch a timing-witness JSON dict strictly to Branch A, B, or C."""
    w = require_dict(witness, "witness")
    life = require_dict(w.get("lifecycle"), "lifecycle")
    reason = life.get("shutdown_reason")

    if reason == "duration_elapsed":
        return compose_branch_a_duration(
            witness,
            receiver=receiver,
            expected_campaign=expected_campaign,
            contract_wire_path=contract_wire_path,
        )
    if reason in PRE_READY_REASONS:
        return compose_branch_c_pre_ready(
            witness,
            receiver=receiver,
            receipt=receipt,
            actual_process_exit_code=actual_process_exit_code,
            stderr=stderr,
            stdout=stdout,
            launch_expectations=launch_expectations,
            external_custody_bundle=external_custody_bundle,
            recorder_refusal_path=recorder_refusal_path,
        )
    return compose_branch_b_abnormal(witness)
