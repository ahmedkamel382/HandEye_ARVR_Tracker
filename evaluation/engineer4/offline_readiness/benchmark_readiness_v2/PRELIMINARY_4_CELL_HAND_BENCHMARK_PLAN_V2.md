# Preliminary Four-Cell Hand Benchmark Plan (v2 — Source-Verified CLI & Counter Semantics)

- **Status:** `PREPARED OFFLINE — NOT AUTHORIZED FOR EXECUTION` (`scored_responsiveness_authorized = false`, `process-all = UNSIGNED`, 1 attempt/cell, no 5th attempt)
- **Preserved Historical Plan:** `E4_NATIVE_INTEGRATION_AND_BENCHMARK_READINESS_01.zip` (`6710e933...`) remains unchanged on disk.

## Source-Verified CLI Flag Verification (`core_engine/src/main.cpp` + PR #17 Rev 5)
Every proposed benchmark CLI flag was re-verified directly against source (`main.cpp:615–679` & Rev 5 `evidence.py:16`):
- `--camera 0` (`main.cpp:615`)
- `--camera-backend msmf` (added in PR #17 Rev 5 `main.cpp` & verified in Candidate 02 `evidence.py:16`)
- `--width 640 --height 480 --fps 60` (`main.cpp:617–619`)
- `--seconds 55` (`main.cpp:621`)
- `--process-all` (CELL-3 and CELL-4 only, unsigned; `main.cpp:622`)
- `--no-gaze` (`main.cpp:623`)
- `--filter dsp` (`main.cpp:639`)
- `--os log` (`main.cpp:635`; starts PAUSED, zero physical mouse control)
- `--hand-filter 1.2,4,1` (`main.cpp:640` `parseTriple` -> `1.2,4.0,1.0` approved hand parameters)
- `--dsp-record-dir "<ATTEMPT_DIR>\trace"` (`main.cpp:642`)
- `--timing-witness "<ATTEMPT_DIR>\engine.json"` (CELL-2 and CELL-4 ONLY; omitted in CELL-1 and CELL-3)

## Verified Production Counter & Trace Semantics (Correction Over v1)
- Exact `E4REC v2` format verified against archived Rev 5 traces (`duration_5s_recorded`, `duration_55s_recorded`) and genuine physical traces (`H1 ap6rc50c`, `Exp 6A f7gx5gr8`, `Exp 6B pcbpjh34`):
  - `E4REC BEGIN version=2 channel=hand capacity=4096 min_cutoff=1.2 beta=4 derivative_cutoff=1 min_dt=... reset_gap=0.25`
  - `E4REC F frame=... ms=... cap=... t=...` (27 exact key=value fields, strictly monotonic `frame` and `t`)
  - `E4REC END submitted=... attempted=... stored=... overflow=0 config_changes=0 complete=1` + `COMPLETE` file.
- Exact production counter conservation (`main.cpp:959–974`, `evidence.py:74–78`, Rev 5 `duration_55s_recorded`):
  - `captured == processed + evicted + skipped + stale` (e.g. `1650 == 1634 + 0 + 0 + 16`)
  - `submitted == processed == os stage submitted == footer.submitted` (`1634`)
- Native timing witness schema: `core_engine_timing_witness_v1` (`clock`, `config`, `camera`, `lifecycle`, `anchors`, `capture_bounds`, `submission_and_drain.queue_drain.drain_duration_ms`, `counts`).
- **All actual benchmark commands remain `NOT AUTHORIZED FOR EXECUTION`.**
