"""Comprehensive tests for benchmark_analyzer_v2.py against ACTUAL archived E4REC v2 recordings,
ACTUAL historical physical E4REC v2 traces, and ALL 10 targeted adverse failure cases.

Preserves strict separation between synthetic fake-AI native recordings and genuine physical recordings.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import benchmark_analyzer_v2 as ba

REV5_SYNTH_ROOT = Path(
    r"D:\GitHub\Antigravity_Evidence\E4_PR17_Rev5_Independent_Review_2026-12-06\attached_rar_extracted\PR17_Rev5_Shutdown_Fixes\raw_synthetic_evidence"
)
PHYS_ROOT = Path(r"D:\GitHub\E4-Physical-20261129-1795968221626")


class TestBenchmarkAnalyzerV2RealAndAdverse(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = Path(tempfile.mkdtemp(prefix="e4_ba_v2_"))

    def tearDown(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)

    # --- 1. ACTUAL archived Rev 5 synthetic 55-second & 5-second recordings ---
    def test_01_actual_rev5_55s_and_5s_archived_synthetic_recordings(self) -> None:
        d55 = REV5_SYNTH_ROOT / "duration_55s_recorded"
        d5 = REV5_SYNTH_ROOT / "duration_5s_recorded"
        if not d55.is_dir() or not d5.is_dir():
            raise unittest.SkipTest("BLOCKED: archived Rev 5 synthetic directories unavailable")

        # 55-second archived Rev 5 synthetic recording
        res55 = ba.analyze_preliminary_cell(
            d55,
            cell_id="ARCHIVED_REV5_55S_SYNTH",
            expected_policy="latest-only",
            witness_enabled=True,
            expected_backend="cv_mjpeg",
            evidence_origin="SYNTHETIC_FAKE_AI_NATIVE_REV5_NOT_PHYSICAL_CAMERA",
        )
        self.assertEqual(res55["issues"], [], res55["issues"])
        # Note: max_frame_gap_ms == 246.2561 ms > 100 ms -> accurately classified as CADENCE_OR_GAP_DEGRADATION!
        self.assertEqual(res55["classification"], "CADENCE_OR_GAP_DEGRADATION")
        self.assertEqual(res55["counts"]["captured"], 1650)
        self.assertEqual(res55["counts"]["processed"], 1634)
        self.assertEqual(res55["counts"]["stale"], 16)
        self.assertEqual(res55["counts"]["submitted"], 1634)
        self.assertEqual(res55["trace"]["rows"], 1634)
        self.assertAlmostEqual(res55["trace"]["span_s"], 54.9739619, places=4)
        self.assertAlmostEqual(res55["cadence"]["processed_trace_fps"], 29.704972, places=3)
        self.assertAlmostEqual(res55["trace"]["max_frame_gap_ms"], 246.2561, places=3)
        self.assertEqual(res55["witness_metrics"]["schema_version"], "core_engine_timing_witness_v1")
        self.assertIsNone(res55["physical_cursor_latency_ms"])
        self.assertFalse(res55["scored_responsiveness_authorized"])

        # 5-second archived Rev 5 synthetic recording
        res5 = ba.analyze_preliminary_cell(
            d5,
            cell_id="ARCHIVED_REV5_5S_SYNTH",
            expected_policy="latest-only",
            witness_enabled=True,
            expected_backend="cv_mjpeg",
            evidence_origin="SYNTHETIC_FAKE_AI_NATIVE_REV5_NOT_PHYSICAL_CAMERA",
        )
        self.assertEqual(res5["issues"], [], res5["issues"])
        self.assertGreater(res5["trace"]["rows"], 100)
        self.assertEqual(res5["counts"]["submitted"], res5["counts"]["processed"])
        self.assertEqual(
            res5["counts"]["captured"],
            res5["counts"]["processed"] + res5["counts"]["evicted"] + res5["counts"]["skipped"] + res5["counts"]["stale"],
        )

    # --- 2. ACTUAL historical physical E4REC v2 traces (H1 Hand, Exp 6A Hand, Exp 6B Gaze) ---
    def test_02_actual_historical_physical_e4rec_v2_traces(self) -> None:
        h1_tr = PHYS_ROOT / "main-h1-640x480-unscored-ap6rc50c" / "recording" / "trace.txt"
        e6a_tr = PHYS_ROOT / "main-hand-loss-recovery-640x480-f7gx5gr8" / "recording" / "trace.txt"
        e6b_tr = PHYS_ROOT / "main-gaze-loss-recovery-640x480-pcbpjh34" / "recording" / "trace.txt"
        if not h1_tr.is_file():
            raise unittest.SkipTest("BLOCKED: historical physical campaign directory unavailable")

        r_h1 = ba.parse_e4rec_v2_trace(h1_tr, require_complete_marker=True)
        self.assertEqual(r_h1["channel"], "hand")
        self.assertEqual(r_h1["filter_params"]["min_cutoff"], 1.2)
        self.assertEqual(r_h1["filter_params"]["beta"], 4.0)
        self.assertEqual(r_h1["filter_params"]["derivative_cutoff"], 1.0)
        self.assertFalse(r_h1["overflow"])
        self.assertGreater(r_h1["rows"], 1000)

        r_6a = ba.parse_e4rec_v2_trace(e6a_tr, require_complete_marker=True)
        self.assertEqual(r_6a["channel"], "hand")
        self.assertGreaterEqual(r_6a["max_reset_count"], 1)

        r_6b = ba.parse_e4rec_v2_trace(e6b_tr, require_complete_marker=True)
        self.assertEqual(r_6b["channel"], "gaze")
        self.assertEqual(r_6b["filter_params"]["min_cutoff"], 0.8)
        self.assertEqual(r_6b["filter_params"]["beta"], 6.0)
        self.assertEqual(r_6b["filter_params"]["derivative_cutoff"], 1.5)

    # --- 3. Helper: copy real archived 5s recording into temp dir for controlled adverse mutations ---
    def _clone_5s(self, name: str) -> Path:
        src = REV5_SYNTH_ROOT / "duration_5s_recorded"
        if not src.is_dir():
            raise unittest.SkipTest("BLOCKED: archived duration_5s_recorded unavailable")
        dst = self._tmp / name
        shutil.copytree(src, dst)
        return dst

    # --- 4. ALL 10 targeted adverse failure cases ---
    def test_03_adverse_malformed_record_duplicate_backward_time_missing_field_footer_complete(self) -> None:
        # (a) Malformed row MUST NOT be silently skipped
        d_mal = self._clone_5s("malformed_row")
        tp = d_mal / "trace" / "trace.txt"
        lines = tp.read_text(encoding="utf-8").splitlines()
        lines.insert(5, "GARBAGE_ROW_NOT_E4REC")
        tp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            ba.parse_e4rec_v2_trace(tp)

        # (b) Duplicate / backward timestamp rejected
        d_bt = self._clone_5s("backward_time")
        tp2 = d_bt / "trace" / "trace.txt"
        l2 = tp2.read_text(encoding="utf-8").splitlines()
        # Replace t= on line 3 with smaller t= from line 2
        t_first = [tok for tok in l2[1].split() if tok.startswith("t=")][0]
        l2[2] = " ".join(t_first if tok.startswith("t=") else tok for tok in l2[2].split())
        tp2.write_text("\n".join(l2) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            ba.parse_e4rec_v2_trace(tp2)

        # (c) Missing required field in frame record rejected
        d_mf = self._clone_5s("missing_field")
        tp3 = d_mf / "trace" / "trace.txt"
        l3 = tp3.read_text(encoding="utf-8").splitlines()
        l3[1] = " ".join(tok for tok in l3[1].split() if not tok.startswith("generation="))
        tp3.write_text("\n".join(l3) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            ba.parse_e4rec_v2_trace(tp3)

        # (d) Incomplete footer rejected
        d_ft = self._clone_5s("incomplete_footer")
        tp4 = d_ft / "trace" / "trace.txt"
        l4 = tp4.read_text(encoding="utf-8").splitlines()[:-1]
        tp4.write_text("\n".join(l4) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            ba.parse_e4rec_v2_trace(tp4)

        # (e) Missing COMPLETE marker rejected
        d_nc = self._clone_5s("missing_complete")
        (d_nc / "trace" / "COMPLETE").unlink()
        with self.assertRaises(ValueError):
            ba.parse_e4rec_v2_trace(d_nc / "trace" / "trace.txt", require_complete_marker=True)

    def test_04_adverse_invalid_filter_python_errors_contradictory_counters_and_bad_witness_schema(self) -> None:
        # (f) Invalid filter banner -> NEVER UNSCORED_COMPARISON_ONLY!
        d_flt = self._clone_5s("bad_filter")
        so = (d_flt / "stdout.txt").read_text(encoding="utf-8").replace(ba.FILTER_BANNER_APPROVED, "Filter: builtin (WRONG)")
        (d_flt / "stdout.txt").write_text(so, encoding="utf-8")
        r_flt = ba.analyze_preliminary_cell(d_flt, cell_id="BAD_FLT", expected_policy="latest-only", witness_enabled=True, expected_backend="cv_mjpeg")
        self.assertEqual(r_flt["classification"], "INCOMPLETE_OR_CONTRADICTORY")
        self.assertIn("approved_hand_filter_banner_missing", r_flt["issues"])

        # (g) Nonzero python errors -> NEVER UNSCORED_COMPARISON_ONLY!
        d_py = self._clone_5s("nonzero_pyerr")
        so2 = (d_py / "stdout.txt").read_text(encoding="utf-8").replace("python errors 0", "python errors 3")
        (d_py / "stdout.txt").write_text(so2, encoding="utf-8")
        r_py = ba.analyze_preliminary_cell(d_py, cell_id="BAD_PY", expected_policy="latest-only", witness_enabled=True, expected_backend="cv_mjpeg")
        self.assertEqual(r_py["classification"], "INCOMPLETE_OR_CONTRADICTORY")
        self.assertTrue(any(i.startswith("python_errors_nonzero:") for i in r_py["issues"]))

        # (h) Contradictory counter conservation -> INCOMPLETE_OR_CONTRADICTORY
        d_cnt = self._clone_5s("bad_counts")
        so3 = (d_cnt / "stdout.txt").read_text(encoding="utf-8").replace("evicted 0", "evicted 99")
        (d_cnt / "stdout.txt").write_text(so3, encoding="utf-8")
        r_cnt = ba.analyze_preliminary_cell(d_cnt, cell_id="BAD_CNT", expected_policy="latest-only", witness_enabled=True, expected_backend="cv_mjpeg")
        self.assertEqual(r_cnt["classification"], "INCOMPLETE_OR_CONTRADICTORY")
        self.assertTrue(any(i.startswith("counter_conservation_failed:") for i in r_cnt["issues"]))

        # (i) Invented witness schema (old internal_timing_ms/queue_depth_max) -> rejected!
        d_ws = self._clone_5s("bad_witness_schema")
        (d_ws / "engine.json").write_text(json.dumps({"internal_timing_ms": {}, "queue_depth_max": 1}), encoding="utf-8")
        r_ws = ba.analyze_preliminary_cell(d_ws, cell_id="BAD_WS", expected_policy="latest-only", witness_enabled=True, expected_backend="cv_mjpeg")
        self.assertEqual(r_ws["classification"], "INCOMPLETE_OR_CONTRADICTORY")
        self.assertTrue(any(i.startswith("invalid_timing_witness_schema:") for i in r_ws["issues"]))

        # (j) Unexpected witness / timing anchor on witness-OFF cell -> rejected!
        d_off = self._clone_5s("unexpected_witness_off")
        r_off = ba.analyze_preliminary_cell(d_off, cell_id="BAD_OFF", expected_policy="latest-only", witness_enabled=False, expected_backend="cv_mjpeg")
        self.assertEqual(r_off["classification"], "INCOMPLETE_OR_CONTRADICTORY")
        self.assertIn("unexpected_witness_in_OFF_cell", r_off["issues"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
