"""Corrected Four-Cell Preliminary Hand Benchmark Analyzer (v2 — Actual Frozen E4REC v2 & Native Witness Schema).

Replaces the incompatible v1 parser with exact verification against:
1. Actual frozen E4REC v2 trace format (`E4REC BEGIN version=2 ...`, `E4REC F ...`, `E4REC END ...`,
   `COMPLETE` marker, no `INCOMPLETE` marker), aligned with reviewed `import_vs_trace.py` / `evidence.py`.
2. Actual production Core Engine stdout summary & counter semantics (`captured == processed + evicted + skipped + stale`,
   `submitted == processed == os stage submitted == recorder footer submitted`), verified against `main.cpp:959-974`.
3. Actual native `core_engine_timing_witness_v1` schema (`engine.json`) — rejects invented schemas.
4. Strict fail-closed classification: missing approved DSP filter banner, nonzero Python errors, malformed
   trace rows, duplicate/backward timestamps, incomplete footer, missing COMPLETE, contradictory counts, or
   invalid witness schema NEVER classify as `UNSCORED_COMPARISON_ONLY`.

Governance locks:
- `scored_responsiveness_authorized = False`, `formal_qualified_segments = 0`.
- Distinguishes capture cadence, processed/submitted trace cadence, and reported camera FPS.
- Never treats synthetic fake-AI native recordings as physical camera measurements.
- Never claims statistical equivalence from one preliminary attempt per cell.
- Never describes internal engine timing as physical cursor or motion-to-photon latency.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import statistics

SUMMARY_RE = re.compile(
    r"^captured (\d+) \| processed (\d+) \| evicted (\d+) \| skipped (\d+) \| stale (\d+) \| python errors (\d+)$",
    re.M,
)
OS_SUBMIT_RE = re.compile(r"^os stage: (\d+) frames submitted$", re.M)
SOURCE_RE = re.compile(
    r"^Source: (\d+)x(\d+) backend=(\w+) FOURCC=(\w+) @ ([\d.]+) FPS .*\| policy=(latest-only|process-all)$",
    re.M,
)
FILTER_BANNER_APPROVED = "Filter: dsp_filter (Eng 4) hand 1.2/4/1 gaze 0.8/6/1.5"
PAUSED_BANNER = (
    "OS: OS integration (dry run, mouse untouched). "
    "Starts PAUSED (Ctrl+Alt+P or the tray menu to pause/resume)."
)

BEGIN_REQUIRED_KEYS = {
    "version", "channel", "capacity", "min_cutoff", "beta", "derivative_cutoff", "min_dt", "reset_gap",
}
FRAME_REQUIRED_KEYS = {
    "frame", "ms", "cap", "t", "n", "ok", "x", "y", "state", "trk", "missed", "adapter", "called",
    "input_t", "ix", "iy", "status", "has", "dx", "dy", "outcome", "resets", "pub", "px", "py",
    "out_trk", "generation",
}
END_REQUIRED_KEYS = {"submitted", "attempted", "stored", "overflow", "config_changes", "complete"}
WITNESS_TOP_KEYS = {
    "schema_version", "clock", "config", "camera", "lifecycle", "anchors",
    "capture_bounds", "submission_and_drain", "counts",
}


def _parse_kv_tokens(tokens: list[str], expected_keys: set[str], label: str) -> dict[str, str]:
    kv: dict[str, str] = {}
    for tok in tokens:
        if "=" not in tok:
            raise ValueError(f"{label}: malformed non-key=value token {tok!r}")
        k, v = tok.split("=", 1)
        if k in kv:
            raise ValueError(f"{label}: duplicate key {k!r}")
        if not v:
            raise ValueError(f"{label}: empty value for key {k!r}")
        kv[k] = v
    missing = expected_keys - set(kv.keys())
    extra = set(kv.keys()) - expected_keys
    if missing or extra:
        raise ValueError(f"{label}: key mismatch (missing={sorted(missing)}, extra={sorted(extra)})")
    return kv


def _percentiles(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "min": None, "median": None, "p95": None, "p99": None, "max": None, "mean": None}
    s = sorted(values)
    n = len(s)

    def _pct(p: float) -> float:
        idx = min(n - 1, max(0, int(math.ceil(p * n)) - 1))
        return round(s[idx], 6)

    return {
        "count": n,
        "min": round(s[0], 6),
        "median": round(statistics.median(s), 6),
        "p95": _pct(0.95),
        "p99": _pct(0.99),
        "max": round(s[-1], 6),
        "mean": round(statistics.fmean(s), 6),
    }


def parse_e4rec_v2_trace(trace_path: Path, *, require_complete_marker: bool = True) -> dict:
    """Strictly parse and validate an actual native E4REC v2 trace.txt without silently skipping rows."""
    p = Path(trace_path)
    if not p.is_file():
        raise ValueError(f"Missing trace file: {p}")
    trace_dir = p.parent
    complete_marker = (trace_dir / "COMPLETE").is_file()
    incomplete_marker = (trace_dir / "INCOMPLETE").exists()
    if require_complete_marker and (not complete_marker or incomplete_marker):
        raise ValueError(
            f"Recorder completion marker check failed (COMPLETE={complete_marker}, INCOMPLETE={incomplete_marker})"
        )

    lines = p.read_text(encoding="utf-8-sig").splitlines()
    if len(lines) < 3:
        raise ValueError(f"E4REC v2 trace too short ({len(lines)} lines) in {p}")

    # 1. Exact BEGIN header
    hdr_parts = lines[0].split()
    if len(hdr_parts) < 3 or hdr_parts[0] != "E4REC" or hdr_parts[1] != "BEGIN":
        raise ValueError(f"Unsupported or missing E4REC v2 BEGIN header: {lines[0]!r}")
    begin_kv = _parse_kv_tokens(hdr_parts[2:], BEGIN_REQUIRED_KEYS, "E4REC BEGIN")
    if begin_kv["version"] != "2":
        raise ValueError(f"Unsupported E4REC version: {begin_kv['version']!r}")
    channel = begin_kv["channel"]
    if channel not in ("hand", "gaze"):
        raise ValueError(f"Unsupported E4REC channel: {channel!r}")
    capacity = int(begin_kv["capacity"])
    min_cutoff = float(begin_kv["min_cutoff"])
    beta = float(begin_kv["beta"])
    d_cutoff = float(begin_kv["derivative_cutoff"])
    min_dt = float(begin_kv["min_dt"])
    reset_gap = float(begin_kv["reset_gap"])
    for nm, val in (("min_cutoff", min_cutoff), ("beta", beta), ("derivative_cutoff", d_cutoff), ("min_dt", min_dt), ("reset_gap", reset_gap)):
        if not math.isfinite(val):
            raise ValueError(f"Non-finite header value {nm}={val}")

    # 2. Exact END footer
    ftr_parts = lines[-1].split()
    if len(ftr_parts) < 3 or ftr_parts[0] != "E4REC" or ftr_parts[1] != "END":
        raise ValueError(f"Missing or incomplete E4REC v2 END footer: {lines[-1]!r}")
    end_kv = _parse_kv_tokens(ftr_parts[2:], END_REQUIRED_KEYS, "E4REC END")
    footer = {k: int(v) for k, v in end_kv.items()}

    # 3. Every intermediate line MUST be a valid E4REC F record (zero silent skipping!)
    frame_ids: list[int] = []
    timestamps_s: list[float] = []
    dt_ms_list: list[float] = []
    prev_frame = -1
    prev_t = -1.0
    prev_cap = -1
    prev_ms = -1
    reset_total = 0

    for line_no, line in enumerate(lines[1:-1], start=2):
        parts = line.split()
        if len(parts) < 3 or parts[0] != "E4REC" or parts[1] != "F":
            raise ValueError(f"Line {line_no}: malformed E4REC F record: {line!r}")
        fkv = _parse_kv_tokens(parts[2:], FRAME_REQUIRED_KEYS, f"E4REC F line {line_no}")
        fid = int(fkv["frame"])
        ms = int(fkv["ms"])
        cap = int(fkv["cap"])
        t = float(fkv["t"])
        if not math.isfinite(t) or t < 0.0:
            raise ValueError(f"Line {line_no}: non-finite or negative timestamp t={fkv['t']!r}")
        if fid <= prev_frame:
            raise ValueError(f"Line {line_no}: duplicate or non-increasing frame_id {fid} <= {prev_frame}")
        if t <= prev_t:
            raise ValueError(f"Line {line_no}: duplicate or backward timestamp t={t} <= {prev_t}")
        if cap < 0 or cap < prev_cap or ms < cap or ms <= prev_ms:
            raise ValueError(f"Line {line_no}: inconsistent ms/cap chronology (cap={cap}, ms={ms})")
        for num_k in ("x", "y", "input_t", "ix", "iy", "dx", "dy", "px", "py"):
            fv = float(fkv[num_k])
            if not math.isfinite(fv):
                raise ValueError(f"Line {line_no}: non-finite float {num_k}={fkv[num_k]!r}")
        resets_v = int(fkv["resets"])
        if resets_v < 0:
            raise ValueError(f"Line {line_no}: negative reset count {resets_v}")
        reset_total = max(reset_total, resets_v)

        if timestamps_s:
            dt_ms_list.append((t - timestamps_s[-1]) * 1000.0)
        frame_ids.append(fid)
        timestamps_s.append(t)
        prev_frame, prev_t, prev_cap, prev_ms = fid, t, cap, ms

    # Cross-check row count vs footer.stored
    if len(frame_ids) != footer["stored"]:
        raise ValueError(f"Trace row count ({len(frame_ids)}) != footer.stored ({footer['stored']})")
    if footer["overflow"] == 0 and footer["attempted"] != footer["stored"]:
        raise ValueError(f"Contradictory footer: overflow=0 but attempted={footer['attempted']} != stored={footer['stored']}")
    if footer["complete"] == 1 and footer["submitted"] != footer["attempted"]:
        raise ValueError(f"Contradictory footer: complete=1 but submitted={footer['submitted']} != attempted={footer['attempted']}")

    span_s = (timestamps_s[-1] - timestamps_s[0]) if len(timestamps_s) >= 2 else 0.0
    processed_trace_fps = ((len(timestamps_s) - 1) / span_s) if span_s > 0.0 else 0.0
    missing_ids = sum(max(0, b - a - 1) for a, b in zip(frame_ids, frame_ids[1:]))

    return {
        "channel": channel,
        "capacity": capacity,
        "filter_params": {"min_cutoff": min_cutoff, "beta": beta, "derivative_cutoff": d_cutoff, "min_dt": min_dt, "reset_gap": reset_gap},
        "complete_marker": complete_marker,
        "incomplete_marker": incomplete_marker,
        "rows": len(frame_ids),
        "first_frame_id": frame_ids[0] if frame_ids else None,
        "last_frame_id": frame_ids[-1] if frame_ids else None,
        "missing_frame_ids_between": missing_ids,
        "span_s": round(span_s, 7),
        "processed_trace_fps": round(processed_trace_fps, 6),
        "dt_ms_stats": _percentiles(dt_ms_list),
        "max_frame_gap_ms": round(max(dt_ms_list), 6) if dt_ms_list else 0.0,
        "gaps_over_100ms": sum(1 for x in dt_ms_list if x > 100.0),
        "footer": footer,
        "overflow": footer["overflow"] > 0,
        "config_changes": footer["config_changes"],
        "max_reset_count": reset_total,
    }


def parse_native_timing_witness(witness_path: Path) -> dict:
    """Validate and extract metrics from actual native `core_engine_timing_witness_v1` JSON."""
    p = Path(witness_path)
    doc = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("Timing witness root must be a JSON object")
    if doc.get("schema_version") != "core_engine_timing_witness_v1":
        raise ValueError(f"Unsupported timing witness schema_version: {doc.get('schema_version')!r}")
    missing = WITNESS_TOP_KEYS - set(doc.keys())
    if missing:
        raise ValueError(f"Timing witness missing mandatory top-level keys: {sorted(missing)}")

    clock = doc["clock"]
    qpc_freq = int(clock["qpc_freq_hz"])
    if qpc_freq <= 0:
        raise ValueError(f"Invalid qpc_freq_hz: {qpc_freq}")

    sub_drain = doc["submission_and_drain"]
    qd = sub_drain.get("queue_drain")
    drain_ms = float(qd["drain_duration_ms"]) if isinstance(qd, dict) and qd.get("drain_duration_ms") is not None else None
    counts = doc["counts"]
    required_count_keys = {
        "captured", "processed", "evicted", "skipped", "stale", "py_errors", "submitted",
        "recorder_complete", "recorder_stored", "recorder_attempted", "recorder_overflow",
    }
    miss_c = required_count_keys - set(counts.keys())
    if miss_c:
        raise ValueError(f"Timing witness counts missing keys: {sorted(miss_c)}")

    return {
        "present": True,
        "schema_version": doc["schema_version"],
        "qpc_freq_hz": qpc_freq,
        "config": doc["config"],
        "camera": doc["camera"],
        "shutdown_reason": doc["lifecycle"].get("shutdown_reason"),
        "process_exit_code": doc["lifecycle"].get("process_exit_code"),
        "timer_elapsed_s": doc["lifecycle"].get("timer_elapsed_s"),
        "anchor_count": len(doc.get("anchors", [])),
        "drain_duration_ms": drain_ms,
        "counts": counts,
        "internal_timing_note": "Native witness metrics measure internal engine lifecycle & drain timing ONLY — NOT physical cursor or motion-to-photon latency.",
    }


def analyze_preliminary_cell(
    attempt_dir: Path,
    *,
    cell_id: str,
    expected_policy: str,
    witness_enabled: bool,
    expected_backend: str = "msmf",
    evidence_origin: str = "SYNTHETIC_TEST_FIXTURE",
) -> dict:
    """Analyze a single preliminary benchmark or archived recording directory fail-closed."""
    att = Path(attempt_dir)
    stdout_path = att / "stdout.bin" if (att / "stdout.bin").is_file() else (att / "stdout.txt")
    stderr_path = att / "stderr.bin" if (att / "stderr.bin").is_file() else (att / "stderr.txt")
    stdout = stdout_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n") if stdout_path.is_file() else ""
    stderr = stderr_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n") if stderr_path.is_file() else ""

    issues: list[str] = []
    trace_stats = None
    trace_path = att / "trace" / "trace.txt"
    try:
        trace_stats = parse_e4rec_v2_trace(trace_path, require_complete_marker=True)
    except Exception as exc:
        issues.append(f"trace_validation_failed:{exc}")

    src_matches = SOURCE_RE.findall(stdout)
    sum_matches = SUMMARY_RE.findall(stdout)
    os_sub_matches = OS_SUBMIT_RE.findall(stdout)
    paused_ok = stdout.splitlines().count(PAUSED_BANNER) == 1 and "Starts ACTIVE" not in stdout
    filter_ok = stdout.splitlines().count(FILTER_BANNER_APPROVED) == 1

    if not paused_ok:
        issues.append("paused_banner_missing_or_active_detected")
    if not filter_ok:
        issues.append("approved_hand_filter_banner_missing")
    if stderr.strip():
        issues.append("non_empty_stderr")

    source_info = None
    if len(src_matches) == 1:
        w, h, backend, fourcc, rep_fps, pol = src_matches[0]
        source_info = {
            "width": int(w),
            "height": int(h),
            "backend": backend.lower(),
            "fourcc": fourcc,
            "reported_camera_fps": float(rep_fps),
            "policy": pol,
        }
        if (source_info["width"], source_info["height"], source_info["policy"]) != (640, 480, expected_policy):
            issues.append("source_resolution_or_policy_mismatch")
        if source_info["backend"] != expected_backend.lower():
            issues.append(f"source_backend_mismatch:got={source_info['backend']},expected={expected_backend.lower()}")
    else:
        issues.append("missing_or_ambiguous_source_banner")

    counts = None
    capture_cadence_fps = None
    if len(sum_matches) == 1 and len(os_sub_matches) == 1:
        cap, proc, evict, skip, stale, pyerr = map(int, sum_matches[0])
        submitted = int(os_sub_matches[0])
        counts = {
            "captured": cap,
            "processed": proc,
            "evicted": evict,
            "skipped": skip,
            "stale": stale,
            "py_errors": pyerr,
            "submitted": submitted,
        }
        # Exact production counter invariants (verified against main.cpp:959-974 & evidence.py:78)
        if cap != proc + evict + skip + stale:
            issues.append(f"counter_conservation_failed:cap={cap}!=proc+evict+skip+stale={proc+evict+skip+stale}")
        if submitted != proc:
            issues.append(f"counter_submitted_mismatch:submitted={submitted}!=processed={proc}")
        if pyerr > 0:
            issues.append(f"python_errors_nonzero:{pyerr}")
        if trace_stats is not None:
            if trace_stats["footer"]["submitted"] != submitted:
                issues.append(f"trace_footer_submitted_mismatch:{trace_stats['footer']['submitted']}!={submitted}")
            if trace_stats["span_s"] > 0.0:
                capture_cadence_fps = round(cap / trace_stats["span_s"], 6)
    else:
        issues.append("missing_or_ambiguous_stdout_summary_or_os_submitted")

    if trace_stats is not None:
        if trace_stats["overflow"]:
            issues.append("recorder_overflow_nonzero")
        if trace_stats["config_changes"] != 0:
            issues.append("recorder_config_changes_nonzero")
        if trace_stats["footer"]["complete"] != 1:
            issues.append("recorder_footer_complete_not_1")

    witness_path = att / "engine.json" if (att / "engine.json").is_file() else (att / "timing_witness.json")
    witness_metrics: dict
    if witness_enabled:
        if witness_path.is_file():
            try:
                witness_metrics = parse_native_timing_witness(witness_path)
                if counts is not None:
                    for k in ("captured", "processed", "evicted", "skipped", "stale", "py_errors", "submitted"):
                        if witness_metrics["counts"][k] != counts[k]:
                            issues.append(f"witness_stdout_count_mismatch:{k}")
                if witness_metrics["counts"]["recorder_complete"] is not True:
                    issues.append("witness_recorder_complete_false")
                if witness_metrics["counts"]["recorder_overflow"] != 0:
                    issues.append("witness_recorder_overflow_nonzero")
            except Exception as exc:
                witness_metrics = {"present": True, "valid": False, "error": str(exc)}
                issues.append(f"invalid_timing_witness_schema:{exc}")
        else:
            witness_metrics = {"present": False, "error": "missing_witness_json_on_ON_cell"}
            issues.append("missing_witness_file")
    else:
        unexpected = witness_path.is_file() or ("[timing-anchor]" in stdout)
        witness_metrics = {
            "present": False,
            "unavailable_by_design": True,
            "unexpected_witness_artifact_or_anchor": unexpected,
            "note": "Witness OFF cell omits --timing-witness; native QPC metrics are UNAVAILABLE and never fabricated.",
        }
        if unexpected:
            issues.append("unexpected_witness_in_OFF_cell")

    # Strict fail-closed classification: ANY material defect prevents UNSCORED_COMPARISON_ONLY!
    recorder_only_issues = {"recorder_overflow_nonzero", "recorder_footer_complete_not_1", "witness_recorder_complete_false", "witness_recorder_overflow_nonzero"}
    if issues:
        if all(i in recorder_only_issues or i.startswith("trace_validation_failed:Recorder completion marker") for i in issues):
            classification = "RECORDER_INCOMPLETE_OR_OVERFLOW"
        else:
            classification = "INCOMPLETE_OR_CONTRADICTORY"
    elif trace_stats is not None and trace_stats["max_frame_gap_ms"] > 100.0:
        classification = "CADENCE_OR_GAP_DEGRADATION"
    else:
        classification = "UNSCORED_COMPARISON_ONLY"

    return {
        "cell_id": cell_id,
        "evidence_origin": evidence_origin,
        "expected_policy": expected_policy,
        "process_all_status": "UNSIGNED_PROVISIONAL" if expected_policy == "process-all" else "DEFAULT_POLICY",
        "witness_enabled": witness_enabled,
        "classification": classification,
        "issues": issues,
        "source": source_info,
        "cadence": {
            "reported_camera_fps": source_info["reported_camera_fps"] if source_info else None,
            "capture_cadence_fps": capture_cadence_fps,
            "processed_trace_fps": trace_stats["processed_trace_fps"] if trace_stats else None,
        },
        "counts": counts,
        "trace": trace_stats,
        "witness_metrics": witness_metrics,
        "physical_cursor_latency_ms": None,
        "scored_responsiveness_authorized": False,
        "formal_qualified_segments": 0,
    }


def compare_instrumentation_overhead(off_cell: dict, on_cell: dict) -> dict:
    """Compare ONLY metrics genuinely present and comparable across valid OFF and ON cells."""
    if off_cell["expected_policy"] != on_cell["expected_policy"]:
        raise ValueError("Cannot compare overhead across different acquisition policies")
    if off_cell["witness_enabled"] is not False or on_cell["witness_enabled"] is not True:
        raise ValueError("Overhead comparison requires one witness-OFF cell and one witness-ON cell")
    for tag, cell in (("OFF", off_cell), ("ON", on_cell)):
        if cell["classification"] in ("INCOMPLETE_OR_CONTRADICTORY", "RECORDER_INCOMPLETE_OR_OVERFLOW"):
            raise ValueError(f"Cannot compare overhead with invalid {tag} cell ({cell['classification']})")

    off_fps = off_cell["cadence"]["processed_trace_fps"]
    on_fps = on_cell["cadence"]["processed_trace_fps"]
    off_gap = off_cell["trace"]["max_frame_gap_ms"]
    on_gap = on_cell["trace"]["max_frame_gap_ms"]
    return {
        "policy": off_cell["expected_policy"],
        "sample_size_per_cell": 1,
        "statistical_equivalence_claimed": False,
        "statistical_note": "Single preliminary attempt per cell: descriptive comparison ONLY; no statistical equivalence claimed.",
        "comparable_metrics": {
            "off_processed_trace_fps": off_fps,
            "on_processed_trace_fps": on_fps,
            "delta_trace_fps_on_minus_off": round(on_fps - off_fps, 6),
            "off_max_frame_gap_ms": off_gap,
            "on_max_frame_gap_ms": on_gap,
            "delta_max_gap_ms_on_minus_off": round(on_gap - off_gap, 6),
            "off_captured": off_cell["counts"]["captured"],
            "on_captured": on_cell["counts"]["captured"],
            "off_processed": off_cell["counts"]["processed"],
            "on_processed": on_cell["counts"]["processed"],
            "off_stale": off_cell["counts"]["stale"],
            "on_stale": on_cell["counts"]["stale"],
            "off_evicted": off_cell["counts"]["evicted"],
            "on_evicted": on_cell["counts"]["evicted"],
        },
        "unavailable_metrics_not_compared": [
            "native_qpc_drain_duration_ms (unavailable in witness OFF cell)",
            "native_qpc_anchor_transport_delta (unavailable in witness OFF cell)",
            "physical_cursor_or_motion_to_photon_latency (never measured by internal timing)",
        ],
    }
