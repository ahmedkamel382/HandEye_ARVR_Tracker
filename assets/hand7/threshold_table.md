# S5 threshold table (VAL-selected, TEST measured once)

Threshold **0.75** was selected on VAL only (step2_results.json). TEST was evaluated **once** at 0.75 with no re-tuning.

## Validation (VAL) — S5

| Metric | Value |
|---|---:|
| Threshold | 0.75 |
| Macro-F1 | 0.8739 |
| Folded false-gesture rate | 4.79% |
| Real no_gesture FGR | 2.72% |
| Target macro-recall | 80.83% |

| Target class | VAL recall |
|---|---:|
| palm | 91.31% |
| fist | 74.98% |
| dislike | 74.56% |
| like | 79.97% |
| peace | 83.06% |
| one | 81.08% |

## Held-out TEST at 0.75 — S5 vs C10

| Metric | S5_f32round | C10 (original) |
|---|---:|---:|
| Macro-F1 | 0.8618 | 0.8683 |
| Accuracy | 87.73% | 88.26% |
| Folded false-gesture rate | 4.52% | 4.65% |
| Real no_gesture FGR | 2.51% | 2.53% |
| Target macro-recall | 78.75% | 79.91% |

| Target class | S5 TEST recall | C10 TEST recall |
|---|---:|---:|
| palm | 90.34% | 91.14% |
| fist | 74.90% | 75.97% |
| dislike | 72.74% | 74.03% |
| like | 74.56% | 76.52% |
| peace | 81.31% | 82.32% |
| one | 78.62% | 79.48% |

## Folded (unknown) label false-gesture breakdown on TEST

| Unknown label | Rows | S5 FGR | S5 leaks to | C10 FGR | C10 leaks to |
|---|---:|---:|---|---:|---|
| call | 627 | 0.48% | like:3 | 0.64% | like:4 |
| four | 660 | 0.00% | - | 0.00% | - |
| mute | 615 | 9.11% | dislike:3, like:2, one:51 | 9.59% | dislike:3, like:2, one:54 |
| ok | 678 | 0.00% | - | 0.00% | - |
| peace_inverted | 574 | 1.05% | peace:6 | 1.05% | peace:6 |
| rock | 600 | 1.33% | one:7, peace:1 | 1.17% | one:6, peace:1 |
| stop | 625 | 0.48% | palm:3 | 0.48% | palm:3 |
| stop_inverted | 640 | 0.16% | peace:1 | 0.16% | peace:1 |
| three | 599 | 0.83% | peace:5 | 0.67% | peace:4 |
| three2 | 615 | 0.81% | peace:5 | 1.14% | peace:7 |
| two_up | 630 | 39.84% | fist:1, one:2, peace:248 | 40.63% | fist:1, one:2, peace:253 |
| two_up_inverted | 637 | 0.16% | peace:1 | 0.31% | peace:2 |

Note: folded labels are out-of-scope classes deliberately folded into `no_gesture` (call, dislike-derived, four, mute, ok, peace_inverted, rock, stop, stop_inverted, three, three2, two_up, two_up_inverted). A false gesture here means the model predicted class 1-6 for an unknown gesture.

Measured_on_test: true. No threshold sweep or re-tuning was performed on TEST.
