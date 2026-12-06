"""Offline Core + DSP Hand Tracking Loss & Recovery Contract Verifier (Experiment 6A).
Read-only: inspects a completed E4REC v2 recording directory and its paired.csv without modifying them."""
import csv
import json
import math
from pathlib import Path
import sys

K_PI = 3.141592653589793238462643383279502884
K_INV_TWO_PI = 1.0 / (2.0 * K_PI)
HAND_MIN_CUTOFF = 1.2
HAND_BETA = 4.0
HAND_D_CUTOFF = 1.0
MIN_DT = 1e-6
RESET_GAP = 0.25
GRACE_FRAMES = 6


def _smoothing_alpha(cutoff: float, dt: float) -> float:
    tau = K_INV_TWO_PI / cutoff
    if dt >= tau:
        return 1.0 / (1.0 + tau / dt)
    ratio = dt / tau
    return ratio / (1.0 + ratio)


def _low_pass(current: float, previous: float, alpha: float) -> float:
    if alpha == 1.0 or current == previous:
        return current
    if math.copysign(1.0, current) == math.copysign(1.0, previous):
        return previous + alpha * (current - previous)
    return alpha * current + (1.0 - alpha) * previous


class ReplayOneEuro1D:
    """Bit-exact Python mirror of dsp::OneEuroFilter1D (one_euro_filter.cpp)."""

    def __init__(self, min_cutoff: float, beta: float, d_cutoff: float,
                 min_dt: float = MIN_DT, reset_gap: float = RESET_GAP):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.min_dt = min_dt
        self.reset_gap = reset_gap
        self.reset()

    def reset(self) -> None:
        self.prev_val = 0.0
        self.prev_deriv = 0.0
        self.prev_t = 0.0
        self.initialized = False

    def update(self, value: float, t: float) -> tuple[float | None, str]:
        if not self.initialized:
            self.prev_val = value
            self.prev_deriv = 0.0
            self.prev_t = t
            self.initialized = True
            return value, 'Initialized'
        dt = t - self.prev_t
        if dt <= 0.0 or dt < self.min_dt:
            return None, 'RejectedTimestamp'
        if dt > self.reset_gap:
            self.prev_val = value
            self.prev_deriv = 0.0
            self.prev_t = t
            self.initialized = True
            return value, 'ReinitializedAfterGap'
        deriv = (value - self.prev_val) / dt
        d_alpha = _smoothing_alpha(self.d_cutoff, dt)
        f_deriv = _low_pass(deriv, self.prev_deriv, d_alpha)
        cutoff = self.min_cutoff + self.beta * abs(f_deriv)
        s_alpha = _smoothing_alpha(cutoff, dt)
        f_val = _low_pass(value, self.prev_val, s_alpha)
        self.prev_val = f_val
        self.prev_deriv = f_deriv
        self.prev_t = t
        return f_val, 'Filtered'


def parse_trace_meta(recording_dir: Path) -> dict:
    trace_path = recording_dir / 'trace.txt'
    lines = [ln for ln in trace_path.read_text(encoding='utf-8').splitlines() if ln.strip()]
    header_parts = dict(p.split('=', 1) for p in lines[0].split()[2:])
    footer_parts = dict(p.split('=', 1) for p in lines[-1].split()[2:])
    return {
        'complete_marker': (recording_dir / 'COMPLETE').is_file(),
        'incomplete_marker': (recording_dir / 'INCOMPLETE').exists(),
        'header_line': lines[0],
        'footer_line': lines[-1],
        'header': header_parts,
        'footer': footer_parts,
        'frame_lines': len(lines) - 2,
    }


def verify_session(recording_dir: Path, paired_csv: Path, min_full_episodes: int = 2) -> dict:
    meta = parse_trace_meta(recording_dir)
    with paired_csv.open('r', encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))

    failures: list[str] = []

    # 1. Recorder & header/footer integrity
    hdr = meta['header']
    ftr = meta['footer']
    recorder_ok = (
        meta['complete_marker']
        and not meta['incomplete_marker']
        and hdr.get('version') == '2'
        and hdr.get('channel') == 'hand'
        and abs(float(hdr.get('min_cutoff', -1)) - HAND_MIN_CUTOFF) < 1e-12
        and abs(float(hdr.get('beta', -1)) - HAND_BETA) < 1e-12
        and abs(float(hdr.get('derivative_cutoff', -1)) - HAND_D_CUTOFF) < 1e-12
        and abs(float(hdr.get('min_dt', -1)) - MIN_DT) < 1e-15
        and abs(float(hdr.get('reset_gap', -1)) - RESET_GAP) < 1e-12
        and ftr.get('complete') == '1'
        and int(ftr.get('overflow', -1)) == 0
        and int(ftr.get('config_changes', -1)) == 0
        and int(ftr.get('submitted', -1)) == int(ftr.get('attempted', -2)) == int(ftr.get('stored', -3)) == len(rows) > 0
    )
    if not recorder_ok:
        failures.append('Recorder header/footer/marker integrity check failed.')

    # 2. Timestamp & generation monotonicity + full-trace independent 1 Euro replay
    fx = ReplayOneEuro1D(HAND_MIN_CUTOFF, HAND_BETA, HAND_D_CUTOFF)
    fy = ReplayOneEuro1D(HAND_MIN_CUTOFF, HAND_BETA, HAND_D_CUTOFF)

    prev_fid = -1
    prev_ms = -1
    prev_t = -1.0
    id_gaps = 0
    ts_monotonic_ok = True
    gen_ok = True

    cached_xy: tuple[float, float] | None = None
    last_accepted_t: float | None = None
    replay_tracked = 0
    replay_held = 0
    replay_lost = 0
    replay_status_mismatches = 0
    max_err_x = 0.0
    max_err_y = 0.0
    held_violations: list[str] = []
    lost_violations: list[str] = []
    init_violations: list[str] = []

    status_counts: dict[str, int] = {}
    trk_counts: dict[str, int] = {}
    pub_trk_counts: dict[str, int] = {}

    for i, r in enumerate(rows):
        fid = int(r['frame_id'])
        ms = int(r['observation_ms'])
        t_s = float(r['dsp_timestamp_seconds'])
        n = int(r['landmarks'])
        trk = r['tracking_state']
        missed = int(r['missed_frames'])
        pub = int(r['published'])
        pub_trk = r['published_tracking']
        adapter = int(r['adapter_called'])
        called = int(r['dsp_called'])
        outcome = r['adapter_outcome']
        resets = int(r['reset_count'])
        gen = int(r['filter_generation'])
        st = r['status']

        status_counts[st] = status_counts.get(st, 0) + 1
        trk_counts[trk] = trk_counts.get(trk, 0) + 1
        pub_trk_counts[pub_trk] = pub_trk_counts.get(pub_trk, 0) + 1

        if prev_fid >= 0:
            if fid <= prev_fid or ms <= prev_ms or t_s <= prev_t:
                ts_monotonic_ok = False
            if fid != prev_fid + 1:
                id_gaps += 1
        prev_fid, prev_ms, prev_t = fid, ms, t_s
        if gen != 1:
            gen_ok = False

        if trk == 'Tracked':
            replay_tracked += 1
            if not (n == 42 and missed == 0 and adapter == 1 and called == 1 and outcome == 'Ok' and pub == 1 and pub_trk == 'Tracked'):
                failures.append(f'Row {i} (frame {fid}): invalid Tracked metadata.')
            rx = float(r['raw_x'])
            ry = float(r['raw_y'])
            ox = float(r['filtered_x'])
            oy = float(r['filtered_y'])
            dx = float(r['dsp_x'])
            dy = float(r['dsp_y'])
            ex, st_x = fx.update(rx, t_s)
            ey, st_y = fy.update(ry, t_s)
            if st_x != st or st_y != st:
                replay_status_mismatches += 1
            if ex is not None and ey is not None:
                err_x = max(abs(ox - ex), abs(dx - ex))
                err_y = max(abs(oy - ey), abs(dy - ey))
                max_err_x = max(max_err_x, err_x)
                max_err_y = max(max_err_y, err_y)
                if st in ('Initialized', 'ReinitializedAfterGap') and (ox != rx or oy != ry):
                    init_violations.append(f'frame {fid}: {st} filtered ({ox},{oy}) != raw ({rx},{ry})')
                cached_xy = (ox, oy)
                last_accepted_t = t_s
        elif trk == 'Held':
            replay_held += 1
            if not (n == 0 and 1 <= missed <= GRACE_FRAMES and adapter == 0 and called == 0
                    and outcome == 'NotCalled' and resets == 0 and pub == 1 and pub_trk == 'Held'
                    and st == 'Held' and r['raw_x'] == '' and r['raw_y'] == ''
                    and r['dsp_x'] == '' and r['dsp_y'] == ''):
                held_violations.append(f'frame {fid}: Held contract fields violated (missed={missed}, adapter={adapter}, called={called}, resets={resets}, pub={pub}, st={st})')
            elif cached_xy is not None:
                ox, oy = float(r['filtered_x']), float(r['filtered_y'])
                if (ox, oy) != cached_xy:
                    held_violations.append(f'frame {fid}: Held published ({ox},{oy}) != cached filtered {cached_xy}')
            # Confirm replay filter's last accepted timestamp did not advance
            if fx.initialized and last_accepted_t is not None and fx.prev_t != last_accepted_t:
                held_violations.append(f'frame {fid}: replay timestamp advanced on Held')
        elif trk == 'Lost':
            replay_lost += 1
            if not (n in (0, -1) and adapter == 0 and called == 0 and outcome == 'NotCalled'
                    and pub == 0 and pub_trk == 'Lost' and st == 'Lost'
                    and r['filtered_x'] == '' and r['filtered_y'] == ''
                    and float(r['tracker_x']) == -1.0 and float(r['tracker_y']) == -1.0):
                lost_violations.append(f'frame {fid}: Lost contract fields violated (missed={missed}, adapter={adapter}, pub={pub}, resets={resets})')
            if cached_xy is not None:
                # First Lost frame after an active/held track MUST reset filter exactly once
                if resets != 1:
                    lost_violations.append(f'frame {fid}: first Lost frame after track had reset_count={resets} (expected 1)')
                fx.reset()
                fy.reset()
                cached_xy = None
                last_accepted_t = None
            else:
                if resets != 0:
                    lost_violations.append(f'frame {fid}: already-Lost frame had reset_count={resets} (expected 0)')
        else:
            failures.append(f'Row {i} (frame {fid}): unexpected tracking_state={trk!r}')

    if not ts_monotonic_ok:
        failures.append('Timestamps/frame_ids are not strictly increasing.')
    if not gen_ok:
        failures.append('filter_generation != 1 observed.')
    if replay_status_mismatches != 0 or max_err_x > 1e-12 or max_err_y > 1e-12:
        failures.append(f'Independent 1 Euro replay failed: status_mismatches={replay_status_mismatches}, max_err=({max_err_x}, {max_err_y})')
    failures.extend(held_violations)
    failures.extend(lost_violations)
    failures.extend(init_violations)

    # 3. Extract and verify all occlusion episodes after initial Tracked acquisition
    first_tracked_idx = next((i for i, r in enumerate(rows) if r['tracking_state'] == 'Tracked'), None)
    initial_acq_ok = False
    initial_acq = None
    if first_tracked_idx is not None:
        r0 = rows[first_tracked_idx]
        r1 = rows[first_tracked_idx + 1] if first_tracked_idx + 1 < len(rows) else None
        initial_acq = {
            'row_index': first_tracked_idx,
            'frame_id': int(r0['frame_id']),
            't_s': float(r0['dsp_timestamp_seconds']),
            'status': r0['status'],
            'raw_xy': [float(r0['raw_x']), float(r0['raw_y'])],
            'filtered_xy': [float(r0['filtered_x']), float(r0['filtered_y'])],
            'init_equals_raw': float(r0['filtered_x']) == float(r0['raw_x']) and float(r0['filtered_y']) == float(r0['raw_y']),
            'next_status': r1['status'] if r1 else None,
        }
        initial_acq_ok = (r0['status'] == 'Initialized' and initial_acq['init_equals_raw'])
    if not initial_acq_ok:
        failures.append('Initial Tracked acquisition did not satisfy Initialized & filtered==raw.')

    full_episodes = []
    brief_dropouts = []
    trailing_loss = None

    if first_tracked_idx is not None:
        i = first_tracked_idx
        n_rows = len(rows)
        while i < n_rows:
            if rows[i]['tracking_state'] != 'Tracked':
                pre_idx = i - 1
                j = i
                while j < n_rows and rows[j]['tracking_state'] != 'Tracked':
                    j += 1
                seg = rows[i:j]
                pre = rows[pre_idx]
                pre_filt_xy = [float(pre['filtered_x']), float(pre['filtered_y'])]
                pre_raw_xy = [float(pre['raw_x']), float(pre['raw_y'])]
                pre_t = float(pre['dsp_timestamp_seconds'])

                held_seg = [r for r in seg if r['tracking_state'] == 'Held']
                lost_seg = [r for r in seg if r['tracking_state'] == 'Lost']
                missed_seq = [int(r['missed_frames']) for r in seg]

                if j == n_rows:
                    trailing_loss = {
                        'start_frame_id': int(seg[0]['frame_id']),
                        'total_missed': len(seg),
                        'held_count': len(held_seg),
                        'lost_count': len(lost_seg),
                    }
                elif len(seg) <= GRACE_FRAMES:
                    rec = rows[j]
                    dt_gap = float(rec['dsp_timestamp_seconds']) - pre_t
                    expected_rec_status = 'ReinitializedAfterGap' if dt_gap > RESET_GAP else 'Filtered'
                    brief_dropouts.append({
                        'start_frame_id': int(seg[0]['frame_id']),
                        'missed_frames': missed_seq,
                        'held_count': len(held_seg),
                        'lost_count': len(lost_seg),
                        'gap_s': round(dt_gap, 6),
                        'resume_frame_id': int(rec['frame_id']),
                        'resume_status': rec['status'],
                        'expected_resume_status': expected_rec_status,
                        'contract_ok': (
                            len(held_seg) == len(seg)
                            and len(lost_seg) == 0
                            and missed_seq == list(range(1, len(seg) + 1))
                            and rec['status'] == expected_rec_status
                        ),
                    })
                    if not brief_dropouts[-1]['contract_ok']:
                        failures.append(f"Brief dropout at frame {seg[0]['frame_id']} failed Held/resume contract.")
                else:
                    rec = rows[j]
                    rec_next = rows[j + 1] if j + 1 < n_rows and rows[j + 1]['tracking_state'] == 'Tracked' else None
                    first_6 = seg[:GRACE_FRAMES]
                    seventh = seg[GRACE_FRAMES]
                    rest_lost = seg[GRACE_FRAMES + 1:]

                    six_held_ok = (
                        len(first_6) == GRACE_FRAMES
                        and all(r['tracking_state'] == 'Held' and int(r['missed_frames']) == k
                                and int(r['adapter_called']) == 0 and int(r['dsp_called']) == 0
                                and int(r['reset_count']) == 0 and int(r['published']) == 1
                                and r['published_tracking'] == 'Held'
                                and [float(r['filtered_x']), float(r['filtered_y'])] == pre_filt_xy
                                for k, r in enumerate(first_6, 1))
                    )
                    seventh_lost_ok = (
                        seventh['tracking_state'] == 'Lost'
                        and int(seventh['missed_frames']) == GRACE_FRAMES + 1
                        and int(seventh['reset_count']) == 1
                        and int(seventh['published']) == 0
                        and seventh['published_tracking'] == 'Lost'
                        and int(seventh['adapter_called']) == 0
                        and int(seventh['dsp_called']) == 0
                    )
                    rest_lost_ok = all(
                        r['tracking_state'] == 'Lost'
                        and int(r['missed_frames']) == GRACE_FRAMES + 1 + k
                        and int(r['reset_count']) == 0
                        and int(r['published']) == 0
                        and r['published_tracking'] == 'Lost'
                        for k, r in enumerate(rest_lost, 1)
                    )
                    rec_raw_xy = [float(rec['raw_x']), float(rec['raw_y'])]
                    rec_filt_xy = [float(rec['filtered_x']), float(rec['filtered_y'])]
                    reacq_init_ok = (
                        rec['status'] == 'Initialized'
                        and rec_filt_xy == rec_raw_xy
                        and int(rec['adapter_called']) == 1
                        and int(rec['dsp_called']) == 1
                        and rec['adapter_outcome'] == 'Ok'
                        and int(rec['published']) == 1
                        and rec['published_tracking'] == 'Tracked'
                    )
                    # Only applicable when the very next frame is also Tracked; a physical one-frame
                    # flicker after reacquisition is governed by the Held contract instead.
                    next_filtered_ok = (
                        rec_next is None
                        or float(rec_next['dsp_timestamp_seconds']) - float(rec['dsp_timestamp_seconds']) > RESET_GAP
                        or rec_next['status'] == 'Filtered'
                    )
                    ep_ok = six_held_ok and seventh_lost_ok and rest_lost_ok and reacq_init_ok and next_filtered_ok
                    dx_jump = rec_raw_xy[0] - pre_filt_xy[0]
                    dy_jump = rec_raw_xy[1] - pre_filt_xy[1]
                    ep = {
                        'episode_index': len(full_episodes) + 1,
                        'pre_loss_frame_id': int(pre['frame_id']),
                        'pre_loss_t_s': round(pre_t, 6),
                        'pre_loss_raw_xy': [round(v, 6) for v in pre_raw_xy],
                        'pre_loss_filtered_xy': [round(v, 6) for v in pre_filt_xy],
                        'first_held_frame_id': int(first_6[0]['frame_id']),
                        'last_held_frame_id': int(first_6[-1]['frame_id']),
                        'held_frames_count': len(held_seg),
                        'seventh_miss_lost_frame_id': int(seventh['frame_id']),
                        'seventh_miss_t_s': round(float(seventh['dsp_timestamp_seconds']), 6),
                        'seventh_miss_reset_count': int(seventh['reset_count']),
                        'total_lost_frames': len(lost_seg),
                        'total_occlusion_frames': len(seg),
                        'occlusion_duration_s': round(float(rec['dsp_timestamp_seconds']) - pre_t, 4),
                        'reacquired_frame_id': int(rec['frame_id']),
                        'reacquired_t_s': round(float(rec['dsp_timestamp_seconds']), 6),
                        'reacquired_status': rec['status'],
                        'reacquired_raw_xy': [round(v, 6) for v in rec_raw_xy],
                        'reacquired_filtered_xy': [round(v, 6) for v in rec_filt_xy],
                        'reacquired_abs_err_xy': [abs(rec_filt_xy[0] - rec_raw_xy[0]), abs(rec_filt_xy[1] - rec_raw_xy[1])],
                        'spatial_jump_dx': round(dx_jump, 6),
                        'spatial_jump_dy': round(dy_jump, 6),
                        'spatial_jump_2d': round(math.hypot(dx_jump, dy_jump), 6),
                        'next_frame_status': rec_next['status'] if rec_next else None,
                        'checks': {
                            'exact_6_held_before_lost': six_held_ok,
                            'seventh_miss_lost_and_single_reset': seventh_lost_ok,
                            'subsequent_lost_no_extra_resets': rest_lost_ok,
                            'reacquired_initialized_equals_raw': reacq_init_ok,
                            'next_frame_filtered': next_filtered_ok,
                        },
                        'episode_pass': ep_ok,
                    }
                    full_episodes.append(ep)
                    if not ep_ok:
                        failures.append(f"Full occlusion episode #{ep['episode_index']} failed checks: {ep['checks']}")
                i = j
            else:
                i += 1

    enough_episodes = len(full_episodes) >= min_full_episodes
    if not enough_episodes:
        failures.append(f'Only {len(full_episodes)} full loss/recovery episodes observed (expected >= {min_full_episodes}).')

    verdict = 'VERIFIED PASS' if not failures else 'VERIFIED FAIL'
    return {
        'verdict': verdict,
        'recorder_integrity': {
            'pass': recorder_ok,
            'complete_marker': meta['complete_marker'],
            'incomplete_marker': meta['incomplete_marker'],
            'header': meta['header_line'],
            'footer': meta['footer_line'],
            'total_rows': len(rows),
            'id_gaps': id_gaps,
            'timestamps_strictly_increasing': ts_monotonic_ok,
            'filter_generation_all_1': gen_ok,
        },
        'counts': {
            'status': status_counts,
            'tracking_state': trk_counts,
            'published_tracking': pub_trk_counts,
        },
        'independent_replay': {
            'params': [HAND_MIN_CUTOFF, HAND_BETA, HAND_D_CUTOFF],
            'tracked_frames': replay_tracked,
            'held_frames_skipped_dsp': replay_held,
            'lost_frames': replay_lost,
            'status_mismatches': replay_status_mismatches,
            'max_abs_err_x': max_err_x,
            'max_abs_err_y': max_err_y,
            'pass': replay_status_mismatches == 0 and max_err_x <= 1e-12 and max_err_y <= 1e-12,
        },
        'initial_acquisition': initial_acq,
        'full_loss_recovery_episodes': full_episodes,
        'brief_held_dropouts': brief_dropouts,
        'trailing_loss': trailing_loss,
        'contract_summary': {
            'fresh_tracking_initialized_and_filtered': initial_acq_ok and status_counts.get('Filtered', 0) > 0,
            'six_consecutive_misses_held': len(full_episodes) >= min_full_episodes and all(e['checks']['exact_6_held_before_lost'] for e in full_episodes),
            'seventh_miss_transitions_to_lost_and_resets': len(full_episodes) >= min_full_episodes and all(e['checks']['seventh_miss_lost_and_single_reset'] and e['checks']['subsequent_lost_no_extra_resets'] for e in full_episodes),
            'held_does_not_advance_dsp_sample': not held_violations and replay_status_mismatches == 0 and max_err_x <= 1e-12 and max_err_y <= 1e-12,
            'lost_clears_filter_state': len(full_episodes) >= min_full_episodes and all(e['checks']['seventh_miss_lost_and_single_reset'] and e['checks']['reacquired_initialized_equals_raw'] for e in full_episodes),
            'reacquired_initializes_and_equals_raw': len(full_episodes) >= min_full_episodes and all(e['checks']['reacquired_initialized_equals_raw'] and e['checks']['next_frame_filtered'] for e in full_episodes),
            'timestamps_and_recorder_integrity': recorder_ok and ts_monotonic_ok and gen_ok and id_gaps == 0,
        },
        'failures': failures,
    }


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit('Usage: verify_hand_loss_recovery.py <recording_dir> <paired_csv>')
    res = verify_session(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(res, indent=2))
    raise SystemExit(0 if res['verdict'] == 'VERIFIED PASS' else 1)


if __name__ == '__main__':
    main()
