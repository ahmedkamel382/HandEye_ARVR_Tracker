# Benchmark Analyzer v2 — Explicit Operational Scope & Limitations Note

1. **Descriptive Analysis Tool Only:** `benchmark_analyzer_v2.py` is a **descriptive offline analysis helper** for `E4REC v2` traces, engine stdout summaries, and native `core_engine_timing_witness_v1` JSON files. It is **NOT sufficient as the sole operational benchmark acceptance authority**.
2. **Mandatory Operational Gate Prerequisites Before Real Benchmarking:** Before any authorized real benchmark run can be operationally accepted, the future separately versioned bound supervisor and operational acceptance gate MUST independently verify:
   - Actual OS process exit code (`0` for normal `duration_elapsed`),
   - Required recording duration and full lifecycle chronology (via an adopted B4B validator & frozen `contract_wire.py`),
   - Complete 11-field campaign identity and negotiated camera mode attestation,
   - Full recorder consistency, tray-log safety, and verified post-run AppData restoration.
3. **Capture-Cadence Estimate Caveat:** `cadence.capture_cadence_fps` in `benchmark_analyzer_v2.py` computes `captured / trace_span_s` (using the recorded processed-trace time span). It is an **estimate derived from the trace span** and MUST NOT be represented as a direct measurement of the complete raw camera capture interval (which starts at `first_capture` and ends at `final_capture`, potentially extending beyond recorded processed rows when frames are stale or evicted).
4. **No Statistical Equivalence / No Physical Cursor Latency:** One preliminary attempt per cell (`CELL-1` to `CELL-4`) supports descriptive comparison ONLY. Native witness metrics measure internal engine timing only — NEVER physical cursor or motion-to-photon latency.
