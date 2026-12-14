"""Tests for physical_measurement_analyzer_v2.py (Revision 02 non-interpolated brackets, mandatory
eligibility fields with zero default=True, and all 5 Contract v1.1 §8.2 Decision #6 Option B criteria).
"""
from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import physical_measurement_analyzer_v2 as pma2


def _sim_one_euro(ts: list[float], xs: list[float], min_cutoff=1.2, beta=4.0, d_cutoff=1.0) -> list[float]:
    def alpha(dt: float, cutoff: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    out = [xs[0]]
    xp, dxp = xs[0], 0.0
    for i in range(1, len(ts)):
        dt = ts[i] - ts[i - 1]
        dx = (xs[i] - xp) / dt
        ad = alpha(dt, d_cutoff)
        dxh = ad * dx + (1.0 - ad) * dxp
        a = alpha(dt, min_cutoff + beta * abs(dxh))
        xh = a * xs[i] + (1.0 - a) * xp
        out.append(xh)
        xp, dxp = xh, dxh
    return out


def _make_full_rev02_synthetic_rows(*, transit_s: float = 0.45, fps: float = 30.0) -> list[dict]:
    dt = 1.0 / fps
    ts = []
    t = 2.8
    while t <= 10.5:
        ts.append(t)
        t += dt
    rxs, rys = [], []
    a, b = 0.25, 0.75
    t0, t1 = 5.5, 5.5 + transit_s
    for idx, tv in enumerate(ts):
        if tv <= t0:
            x = a + 0.0005 * math.sin(idx)
        elif tv >= t1:
            x = b + 0.0005 * math.sin(idx)
        else:
            u = (tv - t0) / transit_s
            x = a + (b - a) * (0.5 - 0.5 * math.cos(math.pi * u))
        rxs.append(x)
        rys.append(0.50)
    fxs = _sim_one_euro(ts, rxs)
    return [
        {
            "frame_id": idx,
            "t": tv,
            "raw_x": rx,
            "raw_y": ry,
            "filt_x": fx,
            "filt_y": ry,
            "landmarks": 42,
            "raw_tracking": "Tracked",
            "out_tracking": "Tracked",
            "gesture_state": 0,
            "published": True,
            "status": "Filtered",
            "filter_generation": 1,
            "reset_count": 0,
        }
        for idx, (tv, rx, ry, fx) in enumerate(zip(ts, rxs, rys, fxs))
    ]


class TestPhysicalMeasurementAnalyzerV2(unittest.TestCase):
    def test_01_missing_mandatory_eligibility_fields_fail_closed(self) -> None:
        rows = _make_full_rev02_synthetic_rows()
        # Removing ANY mandatory eligibility field (reproducing ChatGPT's adverse test!) MUST fail closed!
        stripped = [{k: v for k, v in r.items() if k != "landmarks"} for r in rows]
        res = pma2.diagnose_segment_non_interpolated(stripped, dep_window=(3.0, 5.0), arr_window=(7.5, 9.5), direction=+1, is_synthetic_fixture=True)
        self.assertFalse(res["diagnostic_checks_passed"])
        self.assertFalse(res["complete_rev02_compatibility_established"])
        self.assertTrue(res["limited_descriptive_diagnostic_only"])
        self.assertTrue(any("MANDATORY_ELIGIBILITY_FAILED:missing_mandatory_field:landmarks" in e for e in res["exclusions"]))

    def test_02_non_interpolated_brackets_and_honest_scope_labels(self) -> None:
        rows = _make_full_rev02_synthetic_rows(transit_s=0.45, fps=30.0)
        res = pma2.diagnose_segment_non_interpolated(rows, dep_window=(3.0, 5.0), arr_window=(7.5, 9.5), direction=+1, is_synthetic_fixture=True)
        self.assertFalse(res["formal_scoring_authorized"])
        self.assertEqual(res["formal_fast_v2_verdict"], "NOT_AUTHORIZED")
        self.assertFalse(res["interpolation_used"])
        self.assertTrue(res["limited_descriptive_diagnostic_only"])
        # Even when descriptive checks pass, complete Rev 02 compatibility is NOT claimed without full scorer
        self.assertFalse(res["complete_rev02_compatibility_established"])
        self.assertTrue(res["diagnostic_checks_passed"], res)
        self.assertGreaterEqual(res["raw_10_90_duration_bracket_ms"][0], 150.0)
        self.assertLessEqual(res["raw_10_90_duration_bracket_ms"][1], 800.0)
        self.assertGreaterEqual(res["transition_intervals"], 3)
        self.assertLessEqual(res["lag_50_bracket_ms"][1], 200.0)
        self.assertLessEqual(res["lag_90_bracket_ms"][1], 200.0)
        self.assertLessEqual(res["settling_lag_bracket_ms"][1], 250.0)

    def test_03_option_b_all_five_criteria_strict_lt_1e12(self) -> None:
        # 1. Machine epsilon (2.22e-16) < 1e-12 -> PASS, exact_zero_bit_equality_diagnostic=False (non-blocking!)
        r_ok = pma2.check_option_b_replay_gate(max_abs_err_x=2.22e-16, max_abs_err_y=1.11e-16, status_mismatches=0)
        self.assertTrue(r_ok["option_b_replay_pass"])
        self.assertTrue(r_ok["strict_lt_1e12_per_axis"])
        self.assertFalse(r_ok["exact_zero_bit_equality_diagnostic"])

        # 2. Exact boundary 1e-12 MUST FAIL because Option B requires STRICTLY < 1e-12!
        r_eq = pma2.check_option_b_replay_gate(max_abs_err_x=1e-12, max_abs_err_y=0.0, status_mismatches=0)
        self.assertFalse(r_eq["option_b_replay_pass"])
        self.assertFalse(r_eq["strict_lt_1e12_per_axis"])

        # 3. Exact 0.0 -> PASS and exact_zero_bit_equality_diagnostic=True
        r_zero = pma2.check_option_b_replay_gate(max_abs_err_x=0.0, max_abs_err_y=0.0, status_mismatches=0)
        self.assertTrue(r_zero["option_b_replay_pass"])
        self.assertTrue(r_zero["exact_zero_bit_equality_diagnostic"])

        # 4. Nonzero status mismatch -> FAIL
        r_mm = pma2.check_option_b_replay_gate(max_abs_err_x=0.0, max_abs_err_y=0.0, status_mismatches=1)
        self.assertFalse(r_mm["option_b_replay_pass"])

        # 5. NaN / Inf -> strictly invalid
        r_nan = pma2.check_option_b_replay_gate(max_abs_err_x=float("nan"), max_abs_err_y=0.0, status_mismatches=0)
        self.assertFalse(r_nan["option_b_replay_pass"])
        r_inf = pma2.check_option_b_replay_gate(max_abs_err_x=float("inf"), max_abs_err_y=0.0, status_mismatches=0)
        self.assertFalse(r_inf["option_b_replay_pass"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
