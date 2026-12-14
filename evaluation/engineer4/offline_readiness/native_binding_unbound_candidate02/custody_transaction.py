"""Disposable-root profile custody transaction for E4_NATIVE_BINDING_CANDIDATE02_UNBOUND.

Integrated corrections (Part 4 S1 & S4):
- S1: Enforces verified individual pre-SWAP stop-check gate STRICTLY BEFORE any SWAP relocation.
      Missing, invalid, zero-hash, reused, archived, wrong-session, or unpermitted synthetic stop
      receipts prevent SWAP and leave original disposable profiles untouched.
- S4: Enforces path containment strictly within lab_root and requires a verified restoration receipt
      before copy_permanent_evidence_verified() may copy permanent evidence.
"""
from __future__ import annotations

import contextlib
import ctypes as C
from pathlib import Path
import re
import shutil
import uuid

from binding_gates import validate_custody_volume_n2, validate_stop_check_receipt_b1
from process_tree import preflight_snapshot, require_clean_preflight
from win_primitives import (
    GateFailure,
    dir_identity,
    durable_copy,
    durable_json,
    exists,
    guard_directory,
    inventory,
    move_file_ex,
    named_mutex,
    plain_path,
    private_directory,
    read_json,
    require,
    sha256_file,
)

CHANNELS = ("Roaming", "Local")


def create_disposable_session(lab_root: Path, *, seed_roaming_files: dict[str, bytes] | None = None, seed_local_files: dict[str, bytes] | None = None) -> Path:
    lab = Path(lab_root).resolve()
    plain_path(lab)
    if not exists(lab):
        private_directory(lab)
    session_root = lab / uuid.uuid4().hex
    private_directory(session_root)
    for ch in CHANNELS:
        private_directory(session_root / ch)
    private_directory(session_root / "custody")
    for ch, seeds in (("Roaming", seed_roaming_files), ("Local", seed_local_files)):
        if seeds:
            live = session_root / ch / "HandEyeTracker"
            private_directory(live)
            for rel, content in seeds.items():
                target = (live / rel).resolve()
                require(live in target.parents, f"Seed path escapes live dir: {rel}", code="PATH_CONTAINMENT_VIOLATION")
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as f:
                    f.write(content)
    return session_root


class DisposableTransaction:
    def __init__(self, session_root: Path, lab_root: Path, *, custody_root: Path | None = None, injected_volumes: dict | None = None):
        self.lab_root = Path(lab_root).resolve()
        self.root = Path(session_root).resolve()
        require(
            self.root.parent == self.lab_root and bool(re.fullmatch(r"[0-9a-f]{32}", self.root.name)),
            f"Disposable boundary violation: {self.root} must be a 32-hex session under {self.lab_root}",
            code="DISPOSABLE_BOUNDARY_VIOLATION",
        )
        plain_path(self.root)
        self.tx = Path(custody_root).resolve() if custody_root is not None else (self.root / "custody")
        if custody_root is not None:
            require(self.lab_root in self.tx.parents or self.tx == self.root / "custody", "Custody path escapes disposable lab", code="PATH_CONTAINMENT_VIOLATION")
        self.injected_volumes = injected_volumes
        self.held = False
        self.prepared = False
        self.stop_check_verified_receipt: dict | None = None
        self.swapped = False
        self.record_confirmed = False
        self.recovery_required = False
        self.restoration_verified_receipt: dict | None = None
        self._event_seq = 0

    def paths(self, ch: str) -> dict[str, Path]:
        return {
            "live": self.root / ch / "HandEyeTracker",
            "park": self.root / ch / f"park-{self.root.name}",
            "work": self.root / ch / f"work-{self.root.name}",
            "archive": self.root / ch / f"archive-{self.root.name}",
        }

    @contextlib.contextmanager
    def lease(self, *, lock_name: str | None = None):
        require(not self.held, "Lease already active", code="LEASE_ACTIVE")
        mutex_name = lock_name or f"Local\\HandEye_E4_Unbound02_{self.root.name}"
        with named_mutex(mutex_name), guard_directory(self.root), guard_directory(self.tx):
            self.held = True
            try:
                yield self
            finally:
                self.held = False

    def event(self, kind: str, **data) -> Path:
        require(self.held, "Exclusive lease required", code="LEASE_REQUIRED")
        existing = list(self.tx.glob("event-*.json"))
        idx = max(self._event_seq, len(existing))
        self._event_seq = idx + 1
        out = self.tx / f"event-{idx:04d}.json"
        durable_json(out, {"event": kind, "transaction": self.root.name, **data})
        return out

    def check_preflight(self, *, injected_rows=None, injected_tray_mutex=None) -> dict:
        return preflight_snapshot((self.root,), injected_rows=injected_rows, injected_tray_mutex=injected_tray_mutex)

    def verify_pre_swap_stop_check(
        self,
        receipt: dict,
        *,
        used_receipt_hashes: set[str] | None = None,
        allow_disposable_synthetic_receipt: bool = False,
    ) -> dict:
        """S1: Verify and record individual pre-SWAP stop-check receipt BEFORE SWAP."""
        require(self.held, "Lease required for pre-SWAP stop check", code="LEASE_REQUIRED")
        require(not self.swapped, "Pre-SWAP stop check cannot run after SWAP", code="POST_SWAP_STOP_CHECK_REFUSED")
        verified = validate_stop_check_receipt_b1(
            receipt,
            session_id=self.root.name,
            used_receipt_hashes=used_receipt_hashes,
            allow_disposable_synthetic_receipt=allow_disposable_synthetic_receipt,
        )
        self.stop_check_verified_receipt = verified
        self.event("pre-swap-stop-check-verified", **verified)
        return verified

    def prepare(self) -> dict:
        require(self.held, "Lease required for prepare", code="LEASE_REQUIRED")
        n2_receipt = validate_custody_volume_n2(
            self.root / "Roaming",
            self.root / "Local",
            self.tx,
            injected_volumes=self.injected_volumes,
        )
        before_channels: dict = {}
        for ch in CHANNELS:
            p = self.paths(ch)
            require(all(not exists(v) for k, v in p.items() if k != "live"), f"Occupied sibling slot in {ch}", code="OCCUPIED_SIBLING")
            orig_inv = inventory(p["live"]) if exists(p["live"]) else None
            backup_dir = self.tx / f"backup-{ch}"
            if orig_inv is not None:
                shutil.copytree(p["live"], backup_dir, copy_function=durable_copy)
            backup_inv = inventory(backup_dir) if exists(backup_dir) else None
            require(backup_inv == orig_inv, f"Independent backup mismatch in {ch}", code="BACKUP_MISMATCH")
            private_directory(p["work"])
            require(inventory(p["work"]) == {".": {"type": "dir"}}, f"N1 failure: work tree {ch} must start empty", code="N1_WORK_NOT_EMPTY")
            before_channels[ch] = {
                "files": orig_inv,
                "original": dir_identity(p["live"]) if orig_inv is not None else None,
                "work": dir_identity(p["work"]),
            }
        before_doc = {
            "transaction": self.root.name,
            "initialization_policy": "empty-defaults",
            "n2_custody_volume": n2_receipt,
            "channels": before_channels,
        }
        durable_json(self.tx / "before.json", before_doc)
        durable_json(self.tx / "before-hash.json", {"sha256": sha256_file(self.tx / "before.json")})
        self.prepared = True
        self.event("prepared", n2_volume_serial=n2_receipt["volume_serial_hex"])
        return before_doc

    def positions(self) -> dict:
        require(self.held, "Lease required", code="LEASE_REQUIRED")
        b_path = self.tx / "before.json"
        require(sha256_file(b_path) == read_json(self.tx / "before-hash.json")["sha256"], "Altered before.json", code="BEFORE_HASH_MISMATCH")
        doc = read_json(b_path)
        require(doc["transaction"] == self.root.name, "Wrong transaction receipt", code="WRONG_TX")
        result: dict = {}
        for ch in CHANNELS:
            rec = doc["channels"][ch]
            found: dict[str, str] = {}
            backup_dir = self.tx / f"backup-{ch}"
            backup_inv = inventory(backup_dir) if exists(backup_dir) else None
            require(backup_inv == rec["files"], f"Backup altered for {ch}", code="BACKUP_ALTERED")
            for key, p in self.paths(ch).items():
                plain_path(p)
                if not exists(p):
                    continue
                ident = dir_identity(p)
                if ident == rec["work"] and key in ("work", "live", "archive"):
                    owner = "work"
                elif ident == rec["original"] and key in ("live", "park"):
                    owner = "original"
                else:
                    raise GateFailure("UNKNOWN_OCCUPANT", f"Unknown directory occupant preserved: {p}")
                require(owner not in found, f"Duplicate directory identity in {ch}", code="DUPLICATE_DIR_ID")
                found[owner] = key
                if owner == "original":
                    require(inventory(p) == rec["files"], f"Original tree altered for {ch}", code="ORIGINAL_TREE_ALTERED")
            require(
                "work" in found and ("original" in found) == (rec["original"] is not None),
                f"Missing tracked tree in {ch}: {found}",
                code="MISSING_TREE",
            )
            result[ch] = found
        return result

    def _relocate(self, ch: str, src: str, dst: str) -> None:
        p = self.paths(ch)
        plain_path(p[src])
        plain_path(p[dst])
        self.event("rename-intent", channel=ch, source=src, destination=dst, identity=dir_identity(p[src]))
        if not move_file_ex(str(p[src]), str(p[dst]), 8):
            raise C.WinError(C.get_last_error())
        self.event("rename-complete", channel=ch, source=src, destination=dst)

    def swap(
        self,
        operator_word: str,
        *,
        stop_check_receipt: dict | None = None,
        used_receipt_hashes: set[str] | None = None,
        allow_disposable_synthetic_receipt: bool = False,
        preflight_receipt: dict | None = None,
    ) -> None:
        """S1: Enforces verified pre-SWAP stop-check gate STRICTLY BEFORE any profile relocation."""
        require(self.held and self.prepared, "Transaction must be leased and prepared before SWAP", code="NOT_PREPARED")
        require(not self.swapped, "SWAP already executed for this transaction", code="ALREADY_SWAPPED")

        if self.stop_check_verified_receipt is None:
            # Must verify stop-check BEFORE SWAP; missing or bad receipt fails closed before any rename!
            self.verify_pre_swap_stop_check(
                stop_check_receipt,
                used_receipt_hashes=used_receipt_hashes,
                allow_disposable_synthetic_receipt=allow_disposable_synthetic_receipt,
            )

        receipt = preflight_receipt if preflight_receipt is not None else self.check_preflight()
        self.event("preflight", stage="SWAP", result=receipt, confirmed=(operator_word == "SWAP"))
        require_clean_preflight(receipt)
        if operator_word != "SWAP":
            self.event("operator-cancelled", phase="before-SWAP")
            raise GateFailure("OPERATOR_CANCELLED_BEFORE_SWAP", "Operator cancelled before SWAP; live profiles untouched")
        for owner, src, dst in (("original", "live", "park"), ("work", "work", "live")):
            for ch in CHANNELS:
                pos = self.positions()[ch]
                if owner not in pos:
                    continue
                require(pos[owner] == src, f"Unexpected swap position for {ch}/{owner}: {pos[owner]}", code="BAD_SWAP_POS")
                self._relocate(ch, src, dst)
        self.swapped = True
        self.event("swapped")

    def record_gate(self, operator_word: str, *, preflight_receipt: dict | None = None) -> None:
        require(self.swapped and self.stop_check_verified_receipt is not None, "SWAP and pre-SWAP stop check required before RECORD", code="SWAP_REQUIRED_BEFORE_RECORD")
        receipt = preflight_receipt if preflight_receipt is not None else self.check_preflight()
        self.event("preflight", stage="RECORD", result=receipt, confirmed=(operator_word == "RECORD"))
        require_clean_preflight(receipt)
        if operator_word != "RECORD":
            self.event("operator-cancelled", phase="between-SWAP-and-RECORD")
            raise GateFailure("OPERATOR_CANCELLED_BEFORE_RECORD", "Operator cancelled before RECORD")
        require(all(pos["work"] == "live" for pos in self.positions().values()), "Work trees not isolated", code="NOT_ISOLATED")
        self.record_confirmed = True
        self.event("record-confirmed")

    def mark_recovery_required(self, reason: str, **details) -> None:
        self.recovery_required = True
        self.event("RECOVERY_REQUIRED", reason=reason, force_kill_attempted=False, **details)

    def restore_and_verify(self, *, preflight_receipt: dict | None = None, tamper_after_restore_hook=None) -> dict:
        require(self.held, "Lease required for restore", code="LEASE_REQUIRED")
        require(
            not self.recovery_required,
            "RECOVERY_REQUIRED active: refusing automatic restoration beneath potentially live writer",
            code="RECOVERY_REQUIRED_ACTIVE",
        )
        receipt = preflight_receipt if preflight_receipt is not None else self.check_preflight()
        self.event("quiescence", result=receipt)
        require_clean_preflight(receipt)

        for ch in CHANNELS:
            p = self.paths(ch)
            pos = self.positions()[ch]
            if pos["work"] == "live":
                self.event("generated-tree", channel=ch, files=inventory(p["live"]))
                self._relocate(ch, "live", "archive")
            if self.positions()[ch].get("original") == "park":
                self._relocate(ch, "park", "live")

        if tamper_after_restore_hook is not None:
            tamper_after_restore_hook(self)

        before = read_json(self.tx / "before.json")["channels"]
        after = {ch: (inventory(self.paths(ch)["live"]) if exists(self.paths(ch)["live"]) else None) for ch in CHANNELS}
        for ch in CHANNELS:
            if after[ch] != before[ch]["files"]:
                self.event("RESTORATION_VERIFICATION_FAILED", channel=ch)
                raise GateFailure(
                    "RESTORATION_MISMATCH",
                    f"Post-restore inventory mismatch in {ch}; parked backup preserved for recovery",
                    {"channel": ch},
                )
        self.positions()
        restore_receipt = {
            "restored": True,
            "transaction": self.root.name,
            "channels_verified": list(CHANNELS),
            "after": after,
        }
        self.restoration_verified_receipt = restore_receipt
        self.event("restored_and_verified", channels=list(CHANNELS))
        return restore_receipt


def copy_permanent_evidence_verified(
    source_dir: Path,
    permanent_dest_dir: Path,
    *,
    restoration_receipt: dict,
    expected_transaction_id: str,
    corrupt_after_copy_hook=None,
) -> dict:
    """N2/S4 permanent archival: REQUIRES verified restoration receipt BEFORE copying evidence."""
    require(
        isinstance(restoration_receipt, dict)
        and restoration_receipt.get("restored") is True
        and restoration_receipt.get("transaction") == expected_transaction_id,
        "S4 failure: Verified restoration receipt for this transaction is mandatory BEFORE permanent archive copy",
        code="RESTORATION_MUST_PRECEDE_ARCHIVE",
    )
    src = Path(source_dir).resolve()
    dst = Path(permanent_dest_dir).resolve()
    plain_path(src)
    plain_path(dst)
    require(exists(src) and src.is_dir(), f"Source evidence directory missing: {src}", code="ARCHIVE_SRC_MISSING")
    require(not exists(dst), f"Permanent destination already exists (no overwrite): {dst}", code="ARCHIVE_DST_EXISTS")

    src_inv = inventory(src)
    shutil.copytree(src, dst, copy_function=durable_copy)

    if corrupt_after_copy_hook is not None:
        corrupt_after_copy_hook(dst)

    dst_inv = inventory(dst)
    if dst_inv != src_inv:
        raise GateFailure(
            "PERMANENT_ARCHIVE_CORRUPTED",
            f"Permanent evidence copy SHA-256 verification failed between {src} and {dst}",
            {"source_files": len(src_inv), "dest_files": len(dst_inv)},
        )
    file_count = sum(1 for v in dst_inv.values() if v["type"] == "file")
    return {
        "permanent_copy_verified": True,
        "restoration_preceded_copy": True,
        "source_dir": str(src),
        "destination_dir": str(dst),
        "verified_files": file_count,
        "manifest": dst_inv,
    }
