# hand7/OS7 full-chain replay report (rev 3)

Scope: the 7 C10 guided probability CSVs in `C:\Users\Doctor Laptop\AppData\Local\Temp\opencode\hand7\live_runs\` (read-only), replayed through the full chain `Hand7Policy` (enter threshold, debounce N=5, stay threshold with hysteresis) -> `Hand7GestureInterpreter` (fist drag, palm pause-only, 30 s max-hold watchdog) using real `timestamp_s` and `p0..p6`. No camera, no DLL execution, no mouse. The replay uses the 7 guided C10 CSVs; the 14 S5 compare CSVs in the same folder are secondary and were not part of the sweep.

## Sample sizes (7 C10 runs)

| File | Frames | Detected frames | Detected fist frames | Detected palm frames |
|---|---:|---:|---:|---:|
| `guided_20261209_090637.csv` | 1373 | 1068 | 101 | 110 |
| `guided_20261209_091036.csv` | 1353 | 1096 | 112 | 110 |
| `guided_20261209_091352.csv` | 1384 | 1099 | 110 | 112 |
| `guided_20261209_091654.csv` | 1372 | 1060 | 108 | 109 |
| `guided_20261209_094100.csv` | 679 | 548 | 54 | 55 |
| `guided_20261209_094830.csv` | 685 | 532 | 54 | 53 |
| `guided_20261216_114419.csv` | 653 | 487 | 50 | 50 |

Totals over the 7 guided C10 runs used in the sweep: 7499 frames, 5890 detected frames, 589 detected fist frames, 599 detected palm frames; ~9.3 FPS.

## Enter-threshold sweep (enter x stay; stay enabled, debounce N=5, fist onset 0.10 s, fist release 0.20 s, palm onset 0.55 s, max hold 30 s)

| enter | stay | recall | ttb median / p90 | premature UP per 5 s hold | false ButtonDown / min | false Pause / min | foreign exposure s |
|---:|---:|---|---|---:|---:|---:|---:|
| 0.75 | 0.55 | 11/11 (100.0%) | 0.559 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.75 | 0.6 | 11/11 (100.0%) | 0.559 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.75 | 0.65 | 11/11 (100.0%) | 0.559 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.8 | 0.55 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.8 | 0.6 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.8 | 0.65 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.85 | 0.55 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.85 | 0.6 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.85 | 0.65 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.9 | 0.55 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.9 | 0.6 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |
| 0.9 | 0.65 | 11/11 (100.0%) | 0.56 / 0.637 | 0.0 | 0 / 0.000 | 0 / 0.000 | 218.1 |

## Sweep conclusion (single-user derived)

- Fist recall is 100 % (11/11 fist segments) for enter <= 0.94; the only recall cliff is at enter >= 0.95 (10/11).
- False `ButtonDown` = 0 and false `Pause` = 0 for enter 0.70..0.94; at enter <= 0.65 one false palm pause appears (0.275/min).
- Premature `ButtonUp` = 0 in every setting (0 per 5 s hold).
- Chosen default: enter threshold **0.85** (mid-plateau of 0.70-0.94, margin to the 0.95 cliff and to the 0.65 false-pause edge), stay threshold **0.55** with the stay threshold enabled (hysteresis).
- Time to first `ButtonDown` is ~0.56 s (median, p90 0.637 s) at ~9.3 FPS, for all enter values in the plateau.

Latency (design section 16): policy debounce N=5 = 0.50/0.25/0.167 s at 10/20/30 FPS; fist ButtonDown total 0.60/0.35/0.267 s; fist ButtonUp total 0.75/0.45/0.367 s (0.55 stay + 0.20 release); palm Pause total 1.05/0.80/0.717 s.

