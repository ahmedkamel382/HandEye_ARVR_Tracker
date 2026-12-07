"""Prospective FAST Hand Responsiveness Scorer & Independent 1 Euro Filter Replay.
Implements dsp_filter/evaluation/RESPONSIVENESS_PROTOCOL.md verbatim without changing
any threshold, window rule, or acceptance criterion.

Usage:
  python -B score_fast_responsiveness.py --self-test
  python -B score_fast_responsiveness.py --paired paired.csv --v5 trial5-v5.json --out trial5-responsiveness.json
"""
import argparse
import csv
import json
import math
from pathlib import Path

INV_TWO_PI = 1.0 / (2.0 * math.pi)
MAX_GAP_S = 0.100
DWELL_S = 0.500
CROSSING_LIMIT_MS = 200.0
SETTLING_LIMIT_MS = 250.0
FAST_LO_MS = 150.0
FAST_HI_MS = 800.0
MIN_AMPLITUDE = 0.15
MAX_Y_DIFF = 0.05
MIN_CROSSING_INTERVALS = 3
EPS_S = 1e-9
EPS_MS = 1e-6


def smoothing_alpha(cutoff: float, dt: float) -> float:
    tau = INV_TWO_PI / cutoff
    if dt >= tau:
        return 1.0 / (1.0 + tau / dt)
    ratio = dt / tau
    return ratio / (1.0 + ratio)


def low_pass(current: float, previous: float, alpha: float) -> float:
    if alpha == 1.0 or current == previous:
        return current
    if math.copysign(1.0, current) == math.copysign(1.0, previous):
        return previous + alpha * (current - previous)
    return alpha * current + (1.0 - alpha) * previous


class ReplayOneEuro1D:
    def __init__(self, min_cutoff: float = 1.2, beta: float = 4.0, d_cutoff: float = 1.0,
                 min_dt: float = 1e-6, reset_gap: float = 0.25):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.min_dt = min_dt
        self.reset_gap = reset_gap
        self.init = False
        self.prev_x = 0.0
        self.prev_dx = 0.0
        self.prev_t = 0.0

    def reset(self):
        self.init = False
        self.prev_x = 0.0
        self.prev_dx = 0.0
        self.prev_t = 0.0

    def update(self, x: float, t: float):
        if not self.init:
            self.prev_x = x
            self.prev_dx = 0.0
            self.prev_t = t
            self.init = True
            return x, 'Initialized'
        dt = t - self.prev_t
        if dt <= 0.0 or dt < self.min_dt:
            return None, 'RejectedTimestamp'
        if dt > self.reset_gap:
            self.prev_x = x
            self.prev_dx = 0.0
            self.prev_t = t
            return x, 'ReinitializedAfterGap'
        dx = (x - self.prev_x) / dt
        ad = smoothing_alpha(self.d_cutoff, dt)
        dx_hat = low_pass(dx, self.prev_dx, ad)
        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        ax = smoothing_alpha(cutoff, dt)
        x_hat = low_pass(x, self.prev_x, ax)
        self.prev_x = x_hat
        self.prev_dx = dx_hat
        self.prev_t = t
        return x_hat, 'Filtered'


def replay_rows(rows):
    fx = ReplayOneEuro1D(1.2, 4.0, 1.0)
    fy = ReplayOneEuro1D(1.2, 4.0, 1.0)
    max_ex = 0.0
    max_ey = 0.0
    mismatches = 0
    replayed = 0
    for r in rows:
        st = r['status']
        if st in ('Lost', 'Bypassed'):
            fx.reset()
            fy.reset()
            continue
        if st in ('Held', 'HeldNoCache'):
            continue
        if st in ('Initialized', 'Filtered', 'ReinitializedAfterGap'):
            replayed += 1
            t = float(r['dsp_timestamp_seconds'])
            rx = float(r['raw_x'])
            ry = float(r['raw_y'])
            rec_fx = float(r['filtered_x'])
            rec_fy = float(r['filtered_y'])
            px, sx = fx.update(rx, t)
            py, sy = fy.update(ry, t)
            if sx != st or sy != st:
                mismatches += 1
            else:
                max_ex = max(max_ex, abs(px - rec_fx))
                max_ey = max(max_ey, abs(py - rec_fy))
    passed = (replayed > 0 and mismatches == 0 and max_ex < 1e-12 and max_ey < 1e-12)
    return {
        'rows_replayed': replayed,
        'status_mismatches': mismatches,
        'max_abs_err_x': max_ex,
        'max_abs_err_y': max_ey,
        'pass': passed,
    }


def is_eligible(r):
    try:
        if int(r['landmarks']) != 42:
            return False
        if int(r['state']) != 0:
            return False
        if int(r['published']) != 1:
            return False
        if r['tracking_state'] != 'Tracked' or r['published_tracking'] != 'Tracked':
            return False
        if r['status'] != 'Filtered':
            return False
        if int(r['reset_count']) != 0 or int(r['filter_generation']) != 1:
            return False
        vals = [float(r[k]) for k in ('raw_x', 'raw_y', 'filtered_x', 'filtered_y', 'dsp_timestamp_seconds')]
        if not all(math.isfinite(v) for v in vals):
            return False
        if not all(0.0 <= v <= 1.0 for v in vals[:4]):
            return False
        # Check for boundary saturation on movement axis X
        if vals[0] in (0.0, 1.0) or vals[2] in (0.0, 1.0):
            return False
        return True
    except (KeyError, ValueError):
        return False


def find_first_crossing(indices, times, progress, threshold):
    """Locate first directional crossing where progress transitions from < threshold to >= threshold."""
    hit = None
    recrossings = 0
    for pos in range(1, len(indices)):
        p_prev = progress[pos - 1]
        p_curr = progress[pos]
        if hit is None:
            if p_prev < threshold <= p_curr:
                hit = (indices[pos - 1], indices[pos], times[pos - 1], times[pos])
        else:
            if p_prev >= threshold > p_curr:
                recrossings += 1
    return hit, recrossings


def find_settling_bracket(indices, times, xs, eligible_flags, start_pos, b, band):
    """After 90% crossing (start_pos), find first entry into b +/- band followed by >= 500 ms
    of continuous observed eligible in-band samples with no adjacent gap > 100 ms."""
    n = len(indices)
    for pos in range(start_pos, n):
        if not eligible_flags[pos] or abs(xs[pos] - b) > band:
            continue
        t_enter = times[pos]
        # Walk forward checking continuity & dwell
        ok_dwell = False
        end_pos = pos
        for j in range(pos, n):
            if not eligible_flags[j] or abs(xs[j] - b) > band:
                break
            if j > pos and (times[j] - times[j - 1]) > MAX_GAP_S + EPS_S:
                break
            end_pos = j
            if (times[j] - t_enter) >= DWELL_S - EPS_S:
                ok_dwell = True
                break
        if ok_dwell:
            if pos == 0:
                return {'bracketed': False, 'reason': 'already_in_band_at_search_start', 'entry_t': t_enter}
            if not eligible_flags[pos - 1] or abs(xs[pos - 1] - b) <= band:
                return {'bracketed': False, 'reason': 'previous_sample_already_in_band_or_ineligible', 'entry_t': t_enter}
            if (times[pos] - times[pos - 1]) > MAX_GAP_S + EPS_S:
                return {'bracketed': False, 'reason': 'gap_exceeds_100ms_at_entry', 'entry_t': t_enter}
            return {
                'bracketed': True,
                'lo_idx': indices[pos - 1],
                'hi_idx': indices[pos],
                'bracket_s': [times[pos - 1], times[pos]],
                'dwell_observed_s': times[end_pos] - t_enter,
                'dwell_end_idx': indices[end_pos],
            }
    return {'bracketed': False, 'reason': 'no_500ms_in_band_dwell_before_arrival_end'}


def classify_delay(interval_ms, limit_ms):
    lo, hi = interval_ms
    if hi <= limit_ms + EPS_MS:
        return 'PASS'
    if lo > limit_ms + EPS_MS:
        return 'FAIL'
    return 'INCONCLUSIVE'


def score_leg(rows, zero, ref_win, leg_v5):
    name = leg_v5['leg']
    arr = leg_v5['arrival']
    a = float(ref_win['mean_x'])
    b = float(arr['mean_x'])
    amplitude = abs(b - a)
    y_diff = abs(float(arr['mean_y']) - float(ref_win['mean_y']))
    sign = 1.0 if b > a else -1.0

    # Candidate search range: end of starting reference window through end of arrival window
    ref_end_t = float(ref_win['t1'])
    arr_start_t = float(arr['t0'])
    arr_end_t = float(arr['t1'])

    # Build chronological slice (keep one sample at/before ref_end_t if needed? No: protocol says
    # "search from the end of its starting reference window through the end of its arrival window")
    # Include the last sample of ref_win as position 0 only to bracket crossings right after ref_end_t.
    rel_t = [float(r['dsp_timestamp_seconds']) - zero for r in rows]
    win_indices = [i for i, t in enumerate(rel_t) if ref_end_t - 1e-9 <= t <= arr_end_t + 1e-9]
    if len(win_indices) < 4:
        return {'leg': name, 'verdict': 'UNMEASURABLE', 'reason': 'insufficient_samples_in_search_window'}

    times = [rel_t[i] for i in win_indices]
    elig = [is_eligible(rows[i]) for i in win_indices]
    raw_x = [float(rows[i]['raw_x']) if elig[k] else float('nan') for k, i in enumerate(win_indices)]
    raw_y = [float(rows[i]['raw_y']) if elig[k] else float('nan') for k, i in enumerate(win_indices)]
    flt_x = [float(rows[i]['filtered_x']) if elig[k] else float('nan') for k, i in enumerate(win_indices)]
    flt_y = [float(rows[i]['filtered_y']) if elig[k] else float('nan') for k, i in enumerate(win_indices)]

    # Check integrity across the entire search window (from ref_end_t through arr_end_t)
    integrity_problems = []
    if not all(elig):
        bad = [win_indices[k] for k, ok in enumerate(elig) if not ok]
        integrity_problems.append(f'ineligible_rows_in_leg:{len(bad)}')
    max_gap = max(times[k] - times[k - 1] for k in range(1, len(times)))
    if max_gap > MAX_GAP_S + EPS_S:
        integrity_problems.append(f'max_gap_s={max_gap:.6f}>0.100')
    if leg_v5.get('verdict') != 'PASS' or not arr.get('qualified'):
        integrity_problems.append(f"v5_leg_not_qualified:{leg_v5.get('verdict')}")

    raw_prog = [(x - a) / (b - a) for x in raw_x]
    flt_prog = [(x - a) / (b - a) for x in flt_x]

    r10, r10_rec = find_first_crossing(win_indices, times, raw_prog, 0.10)
    r50, r50_rec = find_first_crossing(win_indices, times, raw_prog, 0.50)
    r90, r90_rec = find_first_crossing(win_indices, times, raw_prog, 0.90)
    f10, f10_rec = find_first_crossing(win_indices, times, flt_prog, 0.10)
    f50, f50_rec = find_first_crossing(win_indices, times, flt_prog, 0.50)
    f90, f90_rec = find_first_crossing(win_indices, times, flt_prog, 0.90)

    if not (r10 and r50 and r90):
        return {'leg': name, 'verdict': 'UNMEASURABLE', 'reason': 'missing_raw_crossing', 'integrity_problems': integrity_problems}
    if not (f50 and f90):
        v_missing = 'FAIL' if not integrity_problems else 'INCONCLUSIVE'
        return {'leg': name, 'verdict': v_missing, 'reason': 'filtered_failed_to_reach_threshold', 'integrity_problems': integrity_problems}

    raw_10_90_ms = [(r90[2] - r10[3]) * 1000.0, (r90[3] - r10[2]) * 1000.0]
    raw_10_pos = win_indices.index(r10[0])
    raw_90_hi_pos = win_indices.index(r90[1])
    flt_90_hi_pos = win_indices.index(f90[1])
    crossing_intervals = raw_90_hi_pos - raw_10_pos

    if raw_10_90_ms[0] >= FAST_LO_MS - EPS_MS and raw_10_90_ms[1] <= FAST_HI_MS + EPS_MS:
        speed_verdict = 'PASS'
    elif raw_10_90_ms[1] < FAST_LO_MS - EPS_MS or raw_10_90_ms[0] > FAST_HI_MS + EPS_MS:
        speed_verdict = 'OUT_OF_CATEGORY'
    else:
        speed_verdict = 'INCONCLUSIVE'

    delay_50_ms = [(f50[2] - r50[3]) * 1000.0, (f50[3] - r50[2]) * 1000.0]
    delay_90_ms = [(f90[2] - r90[3]) * 1000.0, (f90[3] - r90[2]) * 1000.0]
    v50 = classify_delay(delay_50_ms, CROSSING_LIMIT_MS)
    v90 = classify_delay(delay_90_ms, CROSSING_LIMIT_MS)

    # Settling
    band = max(0.05 * amplitude, 3.0 * float(arr['sd']))
    band_ok = band <= 0.10 * amplitude + EPS_S
    if not band_ok:
        raw_settle = {'bracketed': False, 'reason': 'band_exceeds_10pct_amplitude'}
        flt_settle = {'bracketed': False, 'reason': 'band_exceeds_10pct_amplitude'}
        settle_delay_ms = None
        v_settle = 'UNMEASURABLE'
    else:
        raw_settle = find_settling_bracket(win_indices, times, raw_x, elig, raw_90_hi_pos, b, band)
        flt_settle = find_settling_bracket(win_indices, times, flt_x, elig, flt_90_hi_pos, b, band)
        if raw_settle.get('bracketed') and flt_settle.get('bracketed'):
            rs0, rs1 = raw_settle['bracket_s']
            fs0, fs1 = flt_settle['bracket_s']
            settle_delay_ms = [(fs0 - rs1) * 1000.0, (fs1 - rs0) * 1000.0]
            v_settle = classify_delay(settle_delay_ms, SETTLING_LIMIT_MS)
        elif raw_settle.get('bracketed') and not flt_settle.get('bracketed'):
            settle_delay_ms = None
            v_settle = 'FAIL' if (not integrity_problems and flt_settle.get('reason') == 'no_500ms_in_band_dwell_before_arrival_end') else 'UNMEASURABLE'
        else:
            settle_delay_ms = None
            v_settle = 'UNMEASURABLE'

    # Descriptive fidelity metrics
    fid_end_pos = max(raw_90_hi_pos, flt_90_hi_pos)
    valid_fid = [k for k in range(raw_10_pos, fid_end_pos + 1) if elig[k]]
    if valid_fid:
        dx_sq = [(flt_x[k] - raw_x[k]) ** 2 for k in valid_fid]
        d2_sq = [(flt_x[k] - raw_x[k]) ** 2 + (flt_y[k] - raw_y[k]) ** 2 for k in valid_fid]
        x_rms_diff = math.sqrt(sum(dx_sq) / len(dx_sq))
        rms_2d_diff = math.sqrt(sum(d2_sq) / len(d2_sq))
        max_disp_diff = math.sqrt(max(d2_sq))
    else:
        x_rms_diff = rms_2d_diff = max_disp_diff = None

    arr_positions = [k for k, t in enumerate(times) if arr_start_t - 1e-9 <= t <= arr_end_t + 1e-9 and elig[k]]
    if arr_positions:
        ep_dx = sum(flt_x[k] - raw_x[k] for k in arr_positions) / len(arr_positions)
        ep_dy = sum(flt_y[k] - raw_y[k] for k in arr_positions) / len(arr_positions)
    else:
        ep_dx = ep_dy = None

    valid_os = [k for k in range(raw_90_hi_pos, len(times)) if elig[k]]
    if valid_os:
        raw_overshoot = max(0.0, max(sign * (raw_x[k] - b) for k in valid_os))
        flt_overshoot = max(0.0, max(sign * (flt_x[k] - b) for k in valid_os))
    else:
        raw_overshoot = flt_overshoot = None

    # Leg verdict
    checks_pass = (
        not integrity_problems
        and amplitude >= MIN_AMPLITUDE - EPS_S
        and y_diff <= MAX_Y_DIFF + EPS_S
        and crossing_intervals >= MIN_CROSSING_INTERVALS
        and speed_verdict == 'PASS'
        and v50 == 'PASS'
        and v90 == 'PASS'
        and v_settle == 'PASS'
    )
    if integrity_problems:
        leg_verdict = 'INCONCLUSIVE'
    elif 'FAIL' in (v50, v90, v_settle):
        leg_verdict = 'FAIL'
    elif checks_pass:
        leg_verdict = 'PASS'
    else:
        leg_verdict = 'INCONCLUSIVE'

    return {
        'leg': name,
        'verdict': leg_verdict,
        'a_raw_mean_x': a,
        'b_raw_mean_x': b,
        'amplitude': amplitude,
        'endpoint_abs_dy': y_diff,
        'max_adjacent_gap_ms': max_gap * 1000.0,
        'integrity_problems': integrity_problems,
        'crossing_intervals': crossing_intervals,
        'raw_10_90_duration_ms': raw_10_90_ms,
        'speed_category_verdict': speed_verdict,
        'crossings_s': {
            'raw_10': [r10[2], r10[3]], 'raw_50': [r50[2], r50[3]], 'raw_90': [r90[2], r90[3]],
            'flt_10': [f10[2], f10[3]] if f10 else None, 'flt_50': [f50[2], f50[3]], 'flt_90': [f90[2], f90[3]],
        },
        'recrossings': {
            'raw_10': r10_rec, 'raw_50': r50_rec, 'raw_90': r90_rec,
            'flt_10': f10_rec, 'flt_50': f50_rec, 'flt_90': f90_rec,
        },
        'added_delay_50_ms': delay_50_ms,
        'added_delay_50_verdict': v50,
        'added_delay_90_ms': delay_90_ms,
        'added_delay_90_verdict': v90,
        'settling': {
            'band': band,
            'band_fraction_of_amplitude': band / amplitude,
            'band_ok': band_ok,
            'raw': raw_settle,
            'filtered': flt_settle,
            'added_delay_ms': settle_delay_ms,
            'verdict': v_settle,
        },
        'descriptive_fidelity': {
            'movement_rows': fid_end_pos - raw_10_pos + 1,
            'x_rms_diff': x_rms_diff,
            'rms_2d_diff': rms_2d_diff,
            'max_displacement_diff': max_disp_diff,
            'arrival_endpoint_mean_dx': ep_dx,
            'arrival_endpoint_mean_dy': ep_dy,
            'raw_overshoot': raw_overshoot,
            'filtered_overshoot': flt_overshoot,
        },
    }


def score_session(paired_csv: Path, v5_json: Path):
    with paired_csv.open('r', encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    v5 = json.loads(v5_json.read_text(encoding='utf-8'))
    replay = replay_rows(rows)
    zero = float(v5['zero'])
    if v5.get('verdict') != 'PASS' or not v5.get('baseline', {}).get('qualified'):
        return {
            'protocol': 'RESPONSIVENESS_PROTOCOL.md',
            'mode': 'fast',
            'v5_input_verdict': v5.get('verdict'),
            'independent_replay': replay,
            'legs': [],
            'overall_verdict': 'INCONCLUSIVE_INPUT_NOT_QUALIFIED',
        }
    leg0 = score_leg(rows, zero, v5['baseline'], v5['legs'][0])
    leg1 = score_leg(rows, zero, v5['legs'][0]['arrival'], v5['legs'][1])
    legs = [leg0, leg1]
    if not replay['pass']:
        overall = 'FAIL_REPLAY'
    elif all(l['verdict'] == 'PASS' for l in legs):
        overall = 'PASS'
    elif any(l['verdict'] == 'FAIL' for l in legs):
        overall = 'FAIL'
    else:
        overall = 'INCONCLUSIVE'
    return {
        'protocol': 'RESPONSIVENESS_PROTOCOL.md',
        'mode': 'fast',
        'limits_ms': {
            'fast_duration': [FAST_LO_MS, FAST_HI_MS],
            'added_delay_50_max': CROSSING_LIMIT_MS,
            'added_delay_90_max': CROSSING_LIMIT_MS,
            'added_settling_delay_max': SETTLING_LIMIT_MS,
            'settling_dwell_min': DWELL_S * 1000.0,
            'max_adjacent_gap': MAX_GAP_S * 1000.0,
        },
        'zero': zero,
        'v5_input_verdict': v5['verdict'],
        'independent_replay': replay,
        'legs': legs,
        'overall_verdict': overall,
    }


def self_test():
    """Synthetic deterministic 20 Hz step test verifying replay, delay brackets, settling, and verdicts."""
    fx = ReplayOneEuro1D(1.2, 4.0, 1.0)
    fy = ReplayOneEuro1D(1.2, 4.0, 1.0)
    rows = []
    dt = 0.05  # 20 Hz
    for i in range(900):  # 45 s
        t = 1.0 + i * dt
        rel = t - 1.0
        if rel < 12.0:
            rx = 0.25
        elif rel < 12.4:
            rx = 0.25 + 0.40 * ((rel - 12.0) / 0.4)
        elif rel < 26.0:
            rx = 0.65
        elif rel < 26.4:
            rx = 0.65 - 0.40 * ((rel - 26.0) / 0.4)
        else:
            rx = 0.25
        ry = 0.45
        px, st = fx.update(rx, t)
        py, _ = fy.update(ry, t)
        rows.append({
            'frame_id': str(i), 'landmarks': '42', 'state': '0', 'published': '1',
            'tracking_state': 'Tracked', 'published_tracking': 'Tracked',
            'status': st, 'reset_count': '0', 'filter_generation': '1',
            'dsp_timestamp_seconds': repr(t),
            'raw_x': repr(rx), 'raw_y': repr(ry),
            'filtered_x': repr(px), 'filtered_y': repr(py),
        })
    v5 = {
        'zero': 1.0,
        'verdict': 'PASS',
        'baseline': {'mean_x': 0.25, 'mean_y': 0.45, 'sd': 0.0, 't0': 3.0, 't1': 5.0, 'qualified': True},
        'legs': [
            {'leg': 'LEFT_TO_RIGHT', 'verdict': 'PASS', 'arrival': {'mean_x': 0.65, 'mean_y': 0.45, 'sd': 0.0, 't0': 14.0, 't1': 16.0, 'qualified': True}},
            {'leg': 'RIGHT_TO_LEFT', 'verdict': 'PASS', 'arrival': {'mean_x': 0.25, 'mean_y': 0.45, 'sd': 0.0, 't0': 28.0, 't1': 30.0, 'qualified': True}},
        ],
    }
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p_csv = Path(td) / 'paired.csv'
        p_v5 = Path(td) / 'v5.json'
        with p_csv.open('w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        p_v5.write_text(json.dumps(v5), encoding='utf-8')
        res = score_session(p_csv, p_v5)
    assert res['independent_replay']['pass'] is True
    assert res['independent_replay']['max_abs_err_x'] == 0.0
    assert res['overall_verdict'] == 'PASS', res
    for leg in res['legs']:
        assert leg['verdict'] == 'PASS'
        assert leg['added_delay_50_ms'][1] <= 200.0
        assert leg['added_delay_90_ms'][1] <= 200.0
        assert leg['settling']['added_delay_ms'][1] <= 250.0
    print('SELF_TEST PASS', json.dumps({
        'overall_verdict': res['overall_verdict'],
        'leg0_50ms': res['legs'][0]['added_delay_50_ms'],
        'leg0_90ms': res['legs'][0]['added_delay_90_ms'],
        'leg0_settle_ms': res['legs'][0]['settling']['added_delay_ms'],
        'leg1_50ms': res['legs'][1]['added_delay_50_ms'],
        'leg1_90ms': res['legs'][1]['added_delay_90_ms'],
        'leg1_settle_ms': res['legs'][1]['settling']['added_delay_ms'],
    }))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--self-test', action='store_true')
    ap.add_argument('--paired', type=Path)
    ap.add_argument('--v5', type=Path)
    ap.add_argument('--out', type=Path)
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    if not (args.paired and args.v5 and args.out):
        raise SystemExit('Specify --self-test OR --paired, --v5, and --out')
    if args.out.exists():
        raise SystemExit(f'Refusing to overwrite existing verdict: {args.out}')
    res = score_session(args.paired, args.v5)
    args.out.write_text(json.dumps(res, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(json.dumps(res, indent=2, allow_nan=False))
    if res['overall_verdict'] != 'PASS':
        raise SystemExit(2)


if __name__ == '__main__':
    main()
