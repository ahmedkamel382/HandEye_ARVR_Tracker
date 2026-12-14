"""Integrated offline safety regression suite for E4_NATIVE_BINDING_CANDIDATE02_UNBOUND.

Directly tests S1 (pre-SWAP stop-check gate before any relocation, zero-hash/synthetic refusal),
S2 (live integrated process-tree grandchild detection, controlled external-writer detection during
RECORD, and live unsafe tray-log monitoring inside run_disposable_mock_child()),
S3 (independently pinned mock_child.py SHA-256 verification & tamper rejection), and
S4 (R1/R6 schema-only honesty, restoration-before-permanent-archival ordering, path containment,
disposable boundaries, T1 under NoDefaultCurrentDirectoryInExePath=1, zero AST asserts).
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import binding_gates as gates
import custody_transaction as txmod
import known_folders_design as k1mod
import unbound_supervisor as sup
import win_primitives as wp


class TestUnboundSupervisor02Integrated(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = Path(tempfile.mkdtemp(prefix="e4_unbound02_")).resolve()
        self.lab_root = self._tmp / "disposable_lab"
        self.clean_pre = {"enumerated": 1, "conflicts": [], "tray_mutex": "absent"}

    def tearDown(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _expect(self, code: str, fn, *args, **kwargs):
        with self.assertRaises(wp.GateFailure) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code, f"Expected {code}, got {ctx.exception}")
        return ctx.exception

    # --- S1: Pre-SWAP stop check enforced STRICTLY BEFORE SWAP ---
    def test_s1_missing_zero_archived_and_synthetic_stop_receipts_block_swap(self) -> None:
        session = txmod.create_disposable_session(self.lab_root, seed_roaming_files={"os_integration.ini": b"[orig]\nx=1\n"})
        tx = txmod.DisposableTransaction(session, self.lab_root)
        with tx.lease():
            tx.prepare()
            # 1. Missing stop receipt prevents SWAP
            self._expect("B1_MISSING_STOP_CHECK", tx.swap, "SWAP", stop_check_receipt=None, preflight_receipt=self.clean_pre)
            self.assertFalse(tx.swapped)
            # 2. Zero-hash receipt unconditionally refused before SWAP
            zero_rec = {
                "receipt_kind": "OPERATOR_CONSOLE_SIGINT_RECEIPT",
                "synthetic_test_only": False,
                "genuine_operator_sigint_proven": True,
                "session_id": session.name,
                "passed": True,
                "sigint_received_count": 1,
                "console_ignore_cleared": True,
                "elapsed_s": 1.2,
                "receipt_sha256": "0" * 64,
            }
            self._expect("B1_ZERO_HASH_RECEIPT_REFUSED", tx.swap, "SWAP", stop_check_receipt=zero_rec, preflight_receipt=self.clean_pre)
            # 3. Archived 8.672 s receipt refused before SWAP
            arch_rec = dict(zero_rec, receipt_sha256=gates.ARCHIVED_HUMAN_STOP_CHECK_SHA256)
            self._expect("B1_ARCHIVED_RECEIPT_REUSE_REFUSED", tx.swap, "SWAP", stop_check_receipt=arch_rec, preflight_receipt=self.clean_pre)
            # 4. Synthetic disposable receipt refused when allow_disposable_synthetic_receipt=False
            synth = sup.make_disposable_synthetic_stop_receipt(session.name)
            self._expect("B1_SYNTHETIC_RECEIPT_REFUSED", tx.swap, "SWAP", stop_check_receipt=synth, allow_disposable_synthetic_receipt=False, preflight_receipt=self.clean_pre)
            # 5. Wrong session ID refused before SWAP
            wrong_sess = sup.make_disposable_synthetic_stop_receipt("f" * 32)
            self._expect("B1_SESSION_MISMATCH", tx.swap, "SWAP", stop_check_receipt=wrong_sess, allow_disposable_synthetic_receipt=True, preflight_receipt=self.clean_pre)
            # Original live file still completely untouched!
            self.assertEqual((session / "Roaming" / "HandEyeTracker" / "os_integration.ini").read_bytes(), b"[orig]\nx=1\n")

            # 6. Valid disposable synthetic receipt explicitly allowed -> SWAP succeeds
            tx.swap("SWAP", stop_check_receipt=synth, allow_disposable_synthetic_receipt=True, preflight_receipt=self.clean_pre)
            self.assertTrue(tx.swapped)
            # Restore cleanly
            rest = tx.restore_and_verify(preflight_receipt=self.clean_pre)
            self.assertTrue(rest["restored"])

    # --- S2a: LIVE integrated mock child spawning an ACTUAL unexpected mock grandchild ---
    def test_s2_live_unexpected_grandchild_caught_inside_mock_monitor_loop(self) -> None:
        session = txmod.create_disposable_session(self.lab_root, seed_roaming_files={"os_integration.ini": b"[orig]\nx=1\n"})
        tx = txmod.DisposableTransaction(session, self.lab_root)
        with tx.lease():
            tx.prepare()
            synth = sup.make_disposable_synthetic_stop_receipt(session.name)
            tx.swap("SWAP", stop_check_receipt=synth, allow_disposable_synthetic_receipt=True, preflight_receipt=self.clean_pre)
            tx.record_gate("RECORD", preflight_receipt=self.clean_pre)
            # Live Win32_Process monitor catches the real grandchild spawned by mock_child.py!
            res = sup.run_disposable_mock_child(
                tx,
                mode="unexpected-grandchild",
                enable_live_process_monitor=True,
                monitor_interval_s=0.15,
            )
            self.assertEqual(res["classification"], "unexpected_process_tree", res)
            self.assertEqual(res["signal_subtype"], "CTRL_BREAK")
            self.assertFalse(res["recovery_required"])
            self.assertGreaterEqual(len(res["monitor_violations"]), 1)
            self.assertEqual(res["monitor_violations"][0]["code"], "UNEXPECTED_PROCESS_TREE")
            rest = tx.restore_and_verify(preflight_receipt=self.clean_pre)
            self.assertTrue(rest["restored"])

    # --- S2b: Integrated controlled external-writer detection during simulated RECORD ---
    def test_s2_controlled_external_writer_caught_during_simulated_record(self) -> None:
        session = txmod.create_disposable_session(self.lab_root, seed_roaming_files={"os_integration.ini": b"[orig]\nx=1\n"})
        tx = txmod.DisposableTransaction(session, self.lab_root)
        calls = [0]

        def _inject_external_writer(child_pid: int, _child_ft: int):
            calls[0] += 1
            rows = [
                {"ProcessId": os.getpid(), "ParentProcessId": 1, "Name": "python.exe", "CommandLine": "python supervisor"},
                {"ProcessId": child_pid, "ParentProcessId": os.getpid(), "Name": Path(sys.executable).name, "CommandLine": "python mock_child.py"},
            ]
            if calls[0] >= 2:
                rows.append({"ProcessId": 99991, "ParentProcessId": 1, "Name": "core_engine.exe", "CommandLine": "core_engine.exe --os log"})
            return rows

        with tx.lease():
            tx.prepare()
            synth = sup.make_disposable_synthetic_stop_receipt(session.name)
            tx.swap("SWAP", stop_check_receipt=synth, allow_disposable_synthetic_receipt=True, preflight_receipt=self.clean_pre)
            tx.record_gate("RECORD", preflight_receipt=self.clean_pre)
            res = sup.run_disposable_mock_child(
                tx,
                mode="break",
                enable_live_process_monitor=True,
                process_rows_provider=_inject_external_writer,
                monitor_interval_s=0.10,
            )
            self.assertEqual(res["classification"], "external_writer_detected", res)
            self.assertEqual(res["signal_subtype"], "CTRL_BREAK")
            self.assertEqual(res["monitor_violations"][0]["code"], "EXTERNAL_WRITER_DETECTED")
            rest = tx.restore_and_verify(preflight_receipt=self.clean_pre)
            self.assertTrue(rest["restored"])

    # --- S2c: Integrated live unsafe tray-log detection inside mock loop ---
    def test_s2_unsafe_mock_tray_log_triggers_controlled_stop(self) -> None:
        session = txmod.create_disposable_session(self.lab_root, seed_roaming_files={"os_integration.ini": b"[orig]\nx=1\n"})
        tx = txmod.DisposableTransaction(session, self.lab_root)
        with tx.lease():
            tx.prepare()
            synth = sup.make_disposable_synthetic_stop_receipt(session.name)
            tx.swap("SWAP", stop_check_receipt=synth, allow_disposable_synthetic_receipt=True, preflight_receipt=self.clean_pre)
            tx.record_gate("RECORD", preflight_receipt=self.clean_pre)
            res = sup.run_disposable_mock_child(tx, mode="unsafe", enable_live_process_monitor=False)
            self.assertEqual(res["classification"], "unsafe_tray_log", res)
            self.assertEqual(res["signal_subtype"], "CTRL_BREAK")
            self.assertIn("control enabled", res["tray_violations"])
            rest = tx.restore_and_verify(preflight_receipt=self.clean_pre)
            self.assertTrue(rest["restored"])

    # --- S2d: Deadline expiry -> RECOVERY_REQUIRED, no force-kill, blocks restore ---
    def test_s2_timeout_enters_recovery_required_and_blocks_restore(self) -> None:
        session = txmod.create_disposable_session(self.lab_root, seed_roaming_files={"os_integration.ini": b"[orig]\nx=1\n"})
        tx = txmod.DisposableTransaction(session, self.lab_root)
        with tx.lease():
            tx.prepare()
            synth = sup.make_disposable_synthetic_stop_receipt(session.name)
            tx.swap("SWAP", stop_check_receipt=synth, allow_disposable_synthetic_receipt=True, preflight_receipt=self.clean_pre)
            tx.record_gate("RECORD", preflight_receipt=self.clean_pre)
            res = sup.run_disposable_mock_child(
                tx,
                mode="timeout",
                deadlines_s={"startup_and_run": 0.25, "grace": 0.20, "recovery_wait": 2.5},
                enable_live_process_monitor=False,
            )
            self.assertEqual(res["classification"], "RECOVERY_REQUIRED")
            self.assertTrue(res["recovery_required"])
            self._expect("RECOVERY_REQUIRED_ACTIVE", tx.restore_and_verify, preflight_receipt=self.clean_pre)

    # --- S3: Pinned mock_child.py SHA-256 verification ---
    def test_s3_pinned_mock_child_identity_verified_and_tamper_rejected(self) -> None:
        self.assertEqual(sup.verify_pinned_mock_child_bytes(), sup.EXPECTED_MOCK_CHILD_SHA256)
        self._expect("MOCK_CHILD_HASH_MISMATCH", sup.verify_pinned_mock_child_bytes, expected_sha256="f" * 64)
        self._expect("NATIVE_EXECUTION_DISABLED", sup.launch_native, "core_engine.exe")
        self._expect("ARBITRARY_EXECUTABLE_REFUSED", sup.launch_arbitrary_executable, r"C:\Windows\System32\cmd.exe")

    # --- S4: Approval honesty, restoration-before-archive ordering, N2, T1, K1, zero asserts ---
    def test_s4_approval_honesty_restoration_before_archive_t1_and_zero_asserts(self) -> None:
        # R1/R6 explicitly report schema-only (not owner authenticity proof)
        rel = {
            "commit_sha": "a" * 40, "tree_sha": "b" * 40, "merged_into_branch": "first-full-working-demo",
            "merge_commit_sha": "c" * 40, "merge_status": "MERGED", "e4_acceptance_status": "ACCEPTED",
            "e4_acceptance_ref": "E4-ACCEPT-REL01", "e4_acceptance_artifact_sha256": "d" * 64,
            "exe_sha256": "1" * 64, "build_evidence_sha256": "e" * 64,
        }
        r1 = gates.validate_release_acceptance_r1(rel, observed_exe_sha256="1" * 64)
        self.assertTrue(r1["r1_schema_syntax_valid_not_authenticity_proof"])
        self.assertFalse(r1["genuine_owner_or_cryptographic_authenticity_verified"])
        self.assertTrue(r1["native_launch_still_disabled"])

        # Permanent archive copy REFUSED without verified restoration receipt
        src = self._tmp / "ev_src"
        src.mkdir()
        (src / "a.txt").write_text("ok\n", encoding="utf-8")
        self._expect(
            "RESTORATION_MUST_PRECEDE_ARCHIVE",
            txmod.copy_permanent_evidence_verified,
            src,
            self._tmp / "ev_dst",
            restoration_receipt={"restored": False, "transaction": "a" * 32},
            expected_transaction_id="a" * 32,
        )
        ok_copy = txmod.copy_permanent_evidence_verified(
            src,
            self._tmp / "ev_dst",
            restoration_receipt={"restored": True, "transaction": "a" * 32},
            expected_transaction_id="a" * 32,
        )
        self.assertTrue(ok_copy["permanent_copy_verified"])
        self.assertTrue(ok_copy["restoration_preceded_copy"])

        # N2 volume mismatch fails closed
        session = txmod.create_disposable_session(self.lab_root)
        bad_vols = {
            "roaming": {"mount_root": "C:\\", "volume_serial_hex": "0xD2C014E3", "filesystem": "NTFS"},
            "local": {"mount_root": "C:\\", "volume_serial_hex": "0xD2C014E3", "filesystem": "NTFS"},
            "custody": {"mount_root": "D:\\", "volume_serial_hex": "0xAAAA1111", "filesystem": "NTFS"},
        }
        tx_bad_vol = txmod.DisposableTransaction(session, self.lab_root, injected_volumes=bad_vols)
        with tx_bad_vol.lease():
            self._expect("N2_CUSTODY_VOLUME_MISMATCH", tx_bad_vol.prepare)

        # K1 probing disabled
        self._expect("KNOWN_FOLDER_PROBING_DISABLED", k1mod.resolve_genuine_known_folders)

        # T1 absolute launcher under NoDefaultCurrentDirectoryInExePath=1
        env = dict(os.environ, NoDefaultCurrentDirectoryInExePath="1")
        p_st = subprocess.run(["cmd.exe", "/c", sup.REHEARSE_LAUNCHER_CMD, "status"], cwd=str(self._tmp), env=env, capture_output=True, text=True, timeout=25)
        self.assertEqual(p_st.returncode, 0, p_st.stderr)
        st_doc = json.loads(p_st.stdout)
        self.assertEqual(st_doc["candidate_id"], "E4_NATIVE_BINDING_CANDIDATE02_UNBOUND")
        self.assertFalse(st_doc["native_execution_enabled"])
        self.assertEqual(st_doc["pinned_mock_child_sha256"], sup.EXPECTED_MOCK_CHILD_SHA256)

        p_nat = subprocess.run(["cmd.exe", "/c", sup.REHEARSE_LAUNCHER_CMD, "run-native"], cwd=str(self._tmp), env=env, capture_output=True, text=True, timeout=25)
        self.assertEqual(p_nat.returncode, 64)

        # CLI rehearse-mock runs end-to-end with pre-SWAP synthetic receipt verified BEFORE SWAP
        p_reh = subprocess.run(
            [sys.executable, "-B", str(HERE / "unbound_supervisor.py"), "rehearse-mock", "--lab-root", str(self._tmp / "cli_lab")],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(p_reh.returncode, 0, p_reh.stderr)
        reh_doc = json.loads(p_reh.stdout)
        self.assertTrue(reh_doc["restored"])
        self.assertEqual(reh_doc["receipt_kind"], "DISPOSABLE_TEST_SYNTHETIC_RECEIPT")

        # Zero AST asserts in all modules
        for pyf in sorted(HERE.glob("*.py")):
            if pyf.name.startswith("test_"):
                continue
            tree = ast.parse(pyf.read_text(encoding="utf-8"), filename=pyf.name)
            asserts = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Assert)]
            self.assertEqual(asserts, [], f"Forbidden AST assert in {pyf.name}: {asserts}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
