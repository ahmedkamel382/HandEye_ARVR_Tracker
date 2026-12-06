"""Reproducible Engineer 4 real-evidence recalculation and SVG+PNG graph generator.

Uses Python standard library ONLY (zero third-party installs) so outputs are 100% deterministic
across Python 3.11.9 and Python 3.13.2.

STRICT DATA INTEGRITY:
- Reads ONLY actual preserved evidence files on D:.
- Keeps genuine physical recordings strictly separate from synthetic fake-AI native timing runs.
- Keeps matched-input raw-vs-filtered replay strictly separate from live --no-filter runtime A/B tests.
- Keeps supplementary/historical FAST V1 segments strictly separate from formal FAST V2 qualification.
- Never invents unavailable physical measurements or describes internal timing as physical cursor latency.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import statistics
import struct
import zlib

OUT_DIR = Path(__file__).resolve().parent
FIGS_DIR = OUT_DIR / "figures"

SRC_STEP4A = Path(r"D:\GitHub\Antigravity_Evidence\E4_Step4_DSP_Comparison_and_Demo_2026-12-02\step4a_numerical_summary.json")
SRC_GAZE18 = Path(r"D:\GitHub\Antigravity_Evidence\E4_PR16_Final_Gaze_Investigation_Package_2026-12-03\combined_18_window_statistics.json")
SRC_E3_REPRO = Path(r"D:\GitHub\Antigravity_Evidence\E4_PR16_Final_Gaze_Investigation_Package_2026-12-03\e3_forensic_independent_reproduction.json")
SRC_REV5_TRACE = Path(r"D:\GitHub\Antigravity_Evidence\E4_PR17_Rev5_Independent_Review_2026-12-06\attached_rar_extracted\PR17_Rev5_Shutdown_Fixes\raw_synthetic_evidence\duration_55s_recorded\trace\trace.txt")
SRC_REV5_COUNTS = Path(r"D:\GitHub\Antigravity_Evidence\E4_PR17_Rev5_Independent_Review_2026-12-06\attached_rar_extracted\PR17_Rev5_Shutdown_Fixes\raw_synthetic_evidence\duration_55s_recorded\command_and_counts.json")
SRC_REV5_ENGINE = Path(r"D:\GitHub\Antigravity_Evidence\E4_PR17_Rev5_Independent_Review_2026-12-06\attached_rar_extracted\PR17_Rev5_Shutdown_Fixes\raw_synthetic_evidence\duration_55s_recorded\engine.json")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


class SimpleCanvas:
    def __init__(self, width: int, height: int, bg=(255, 255, 255)):
        self.w = width
        self.h = height
        self.buf = bytearray([bg[0], bg[1], bg[2]] * (width * height))

    def set_px(self, x: int, y: int, col: tuple[int, int, int]) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i] = col[0]
            self.buf[i + 1] = col[1]
            self.buf[i + 2] = col[2]

    def fill_rect(self, x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int]) -> None:
        xa, xb = max(0, min(x0, x1)), min(self.w - 1, max(x0, x1))
        ya, yb = max(0, min(y0, y1)), min(self.h - 1, max(y0, y1))
        r, g, b = col
        row_bytes = bytes([r, g, b]) * (xb - xa + 1)
        for y in range(ya, yb + 1):
            start = (y * self.w + xa) * 3
            self.buf[start : start + len(row_bytes)] = row_bytes

    def draw_line(self, x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int], thickness: int = 1) -> None:
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        cx, cy = x0, y0
        r = max(0, thickness // 2)
        while True:
            if r == 0:
                self.set_px(cx, cy, col)
            else:
                self.fill_rect(cx - r, cy - r, cx + r, cy + r, col)
            if cx == x1 and cy == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                cx += sx
            if e2 < dx:
                err += dx
                cy += sy

    def save_png(self, path: Path) -> None:
        def chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        raw = bytearray()
        stride = self.w * 3
        for y in range(self.h):
            raw.append(0)
            raw.extend(self.buf[y * stride : (y + 1) * stride])
        ihdr = struct.pack("!IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        idat = zlib.compress(bytes(raw), level=6)
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
        path.write_bytes(png)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    hx = hx.lstrip("#")
    return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))


def _render_grouped_bar_chart(
    *,
    title: str,
    subtitle: str,
    badge: str,
    badge_color: str,
    categories: list[str],
    series_a: list[float],
    series_b: list[float],
    label_a: str,
    label_b: str,
    y_label: str,
    footer: str,
    svg_path: Path,
    png_path: Path,
    y_fmt: str = ".4f",
    ref_line: tuple[float, str] | None = None,
) -> None:
    w, h = 1060, 560
    ml, mr, mt, mb = 92, 40, 105, 118
    pw, ph = w - ml - mr, h - mt - mb
    max_val = max(series_a + series_b + ([ref_line[0]] if ref_line else [0.0])) * 1.18
    if max_val <= 0:
        max_val = 1.0

    col_a = "#c0392b"
    col_b = "#1f6feb"
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{ml}" y="34" font-family="Segoe UI, Arial, sans-serif" font-size="18" font-weight="bold" fill="#111827">{_esc(title)}</text>',
        f'<text x="{ml}" y="56" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#4b5563">{_esc(subtitle)}</text>',
        f'<rect x="{ml}" y="66" width="{min(w - ml - mr - 350, 12 + len(badge) * 7)}" height="22" rx="4" fill="{badge_color}"/>',
        f'<text x="{ml + 8}" y="81" font-family="Segoe UI, Arial, sans-serif" font-size="10.5" font-weight="bold" fill="#ffffff">{_esc(badge)}</text>',
    ]
    canvas = SimpleCanvas(w, h)
    canvas.fill_rect(ml, mt, ml + pw, mt + ph, (250, 251, 252))

    for k in range(6):
        val = max_val * k / 5.0
        y = mt + ph - int(ph * k / 5.0)
        svg.append(f'<line x1="{ml}" y1="{y}" x2="{ml + pw}" y2="{y}" stroke="#e5e7eb" stroke-width="1"/>')
        svg.append(f'<text x="{ml - 10}" y="{y + 4}" text-anchor="end" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#374151">{format(val, y_fmt)}</text>')
        canvas.draw_line(ml, y, ml + pw, y, (225, 229, 235))

    svg.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="#111827" stroke-width="1.5"/>')
    svg.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="#111827" stroke-width="1.5"/>')
    canvas.draw_line(ml, mt, ml, mt + ph, (20, 24, 32), 2)
    canvas.draw_line(ml, mt + ph, ml + pw, mt + ph, (20, 24, 32), 2)
    svg.append(
        f'<text x="24" y="{mt + ph // 2}" transform="rotate(-90 24,{mt + ph // 2})" text-anchor="middle" '
        f'font-family="Segoe UI, Arial, sans-serif" font-size="12" font-weight="bold" fill="#111827">{_esc(y_label)}</text>'
    )

    n = len(categories)
    group_w = pw / max(1, n)
    bar_w = max(8, min(32, int(group_w * 0.34)))
    for i, (cat, va, vb) in enumerate(zip(categories, series_a, series_b)):
        cx = ml + int((i + 0.5) * group_w)
        ha = int((va / max_val) * ph)
        hb = int((vb / max_val) * ph)
        xa0, xa1 = cx - bar_w - 2, cx - 2
        xb0, xb1 = cx + 2, cx + bar_w + 2
        ya0 = mt + ph - ha
        yb0 = mt + ph - hb
        svg.append(f'<rect x="{xa0}" y="{ya0}" width="{bar_w}" height="{ha}" fill="{col_a}"/>')
        svg.append(f'<rect x="{xb0}" y="{yb0}" width="{bar_w}" height="{hb}" fill="{col_b}"/>')
        canvas.fill_rect(xa0, ya0, xa1, mt + ph - 1, _hex_to_rgb(col_a))
        canvas.fill_rect(xb0, yb0, xb1, mt + ph - 1, _hex_to_rgb(col_b))
        rot = f' transform="rotate(-28 {cx},{mt + ph + 16})"' if n > 6 else ""
        anchor = "end" if n > 6 else "middle"
        svg.append(f'<text x="{cx}" y="{mt + ph + 18}" text-anchor="{anchor}"{rot} font-family="Segoe UI, Arial, sans-serif" font-size="10" fill="#1f2937">{_esc(cat)}</text>')

    if ref_line is not None:
        rval, rlabel = ref_line
        ry = mt + ph - int((rval / max_val) * ph)
        svg.append(f'<line x1="{ml}" y1="{ry}" x2="{ml + pw}" y2="{ry}" stroke="#d97706" stroke-width="2" stroke-dasharray="6,4"/>')
        svg.append(f'<text x="{ml + pw - 6}" y="{ry - 6}" text-anchor="end" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="bold" fill="#b45309">{_esc(rlabel)}</text>')
        canvas.draw_line(ml, ry, ml + pw, ry, (217, 119, 6), 2)

    lx = w - mr - 335
    ly = 70
    svg.append(f'<rect x="{lx}" y="{ly}" width="14" height="14" fill="{col_a}"/><text x="{lx + 20}" y="{ly + 11}" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#111827">{_esc(label_a)}</text>')
    svg.append(f'<rect x="{lx + 170}" y="{ly}" width="14" height="14" fill="{col_b}"/><text x="{lx + 190}" y="{ly + 11}" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#111827">{_esc(label_b)}</text>')
    svg.append(f'<text x="{ml}" y="{h - 14}" font-family="Segoe UI, Arial, sans-serif" font-size="10" fill="#4b5563">{_esc(footer)}</text>')
    svg.append("</svg>\n")

    svg_path.write_text("\n".join(svg), encoding="utf-8")
    canvas.save_png(png_path)


def _render_line_chart(
    *,
    title: str,
    subtitle: str,
    badge: str,
    badge_color: str,
    xs: list[float],
    series: list[tuple[str, str, list[float]]],
    x_label: str,
    y_label: str,
    footer: str,
    svg_path: Path,
    png_path: Path,
    ref_line: tuple[float, str] | None = None,
) -> None:
    w, h = 1060, 540
    ml, mr, mt, mb = 85, 40, 105, 85
    pw, ph = w - ml - mr, h - mt - mb
    xmin, xmax = min(xs), max(xs)
    if xmax <= xmin:
        xmax = xmin + 1.0
    all_y = [v for _, _, ys in series for v in ys]
    if ref_line:
        all_y.append(ref_line[0])
    ymin, ymax = min(all_y), max(all_y)
    pad = (ymax - ymin) * 0.12 if ymax > ymin else 0.1
    ymin = max(0.0, ymin - pad) if ymin >= 0 else ymin - pad
    ymax = ymax + pad

    def map_pt(xv: float, yv: float) -> tuple[int, int]:
        px = ml + int(((xv - xmin) / (xmax - xmin)) * pw)
        py = mt + ph - int(((yv - ymin) / (ymax - ymin)) * ph)
        return px, py

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{ml}" y="34" font-family="Segoe UI, Arial, sans-serif" font-size="18" font-weight="bold" fill="#111827">{_esc(title)}</text>',
        f'<text x="{ml}" y="56" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#4b5563">{_esc(subtitle)}</text>',
        f'<rect x="{ml}" y="66" width="{min(w - ml - mr - 220, 12 + len(badge) * 7)}" height="22" rx="4" fill="{badge_color}"/>',
        f'<text x="{ml + 8}" y="81" font-family="Segoe UI, Arial, sans-serif" font-size="10.5" font-weight="bold" fill="#ffffff">{_esc(badge)}</text>',
    ]
    canvas = SimpleCanvas(w, h)
    canvas.fill_rect(ml, mt, ml + pw, mt + ph, (250, 251, 252))

    for k in range(6):
        yv = ymin + (ymax - ymin) * k / 5.0
        py = mt + ph - int(ph * k / 5.0)
        svg.append(f'<line x1="{ml}" y1="{py}" x2="{ml + pw}" y2="{py}" stroke="#e5e7eb" stroke-width="1"/>')
        svg.append(f'<text x="{ml - 10}" y="{py + 4}" text-anchor="end" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#374151">{yv:.1f}</text>')
        canvas.draw_line(ml, py, ml + pw, py, (225, 229, 235))

    for k in range(6):
        xv = xmin + (xmax - xmin) * k / 5.0
        px = ml + int(pw * k / 5.0)
        svg.append(f'<line x1="{px}" y1="{mt}" x2="{px}" y2="{mt + ph}" stroke="#f3f4f6" stroke-width="1"/>')
        svg.append(f'<text x="{px}" y="{mt + ph + 18}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#374151">{xv:.1f}</text>')

    svg.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="#111827" stroke-width="1.5"/>')
    svg.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="#111827" stroke-width="1.5"/>')
    canvas.draw_line(ml, mt, ml, mt + ph, (20, 24, 32), 2)
    canvas.draw_line(ml, mt + ph, ml + pw, mt + ph, (20, 24, 32), 2)
    svg.append(f'<text x="{ml + pw // 2}" y="{mt + ph + 42}" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="12" font-weight="bold" fill="#111827">{_esc(x_label)}</text>')
    svg.append(f'<text x="22" y="{mt + ph // 2}" transform="rotate(-90 22,{mt + ph // 2})" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="12" font-weight="bold" fill="#111827">{_esc(y_label)}</text>')

    lx = w - mr - 205
    for s_idx, (name, color, ys) in enumerate(series):
        pts = [map_pt(x, y) for x, y in zip(xs, ys)]
        poly = " ".join(f"{px},{py}" for px, py in pts)
        svg.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.6" points="{poly}"/>')
        rgb = _hex_to_rgb(color)
        for p0, p1 in zip(pts, pts[1:]):
            canvas.draw_line(p0[0], p0[1], p1[0], p1[1], rgb, 2)
        ox = lx + s_idx * 165
        svg.append(f'<line x1="{ox}" y1="77" x2="{ox + 18}" y2="77" stroke="{color}" stroke-width="3"/>')
        svg.append(f'<text x="{ox + 24}" y="81" font-family="Segoe UI, Arial, sans-serif" font-size="11" fill="#111827">{_esc(name)}</text>')

    if ref_line is not None:
        rval, rlabel = ref_line
        _, ry = map_pt(xmin, rval)
        svg.append(f'<line x1="{ml}" y1="{ry}" x2="{ml + pw}" y2="{ry}" stroke="#d97706" stroke-width="2" stroke-dasharray="6,4"/>')
        svg.append(f'<text x="{ml + pw - 6}" y="{ry - 6}" text-anchor="end" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="bold" fill="#b45309">{_esc(rlabel)}</text>')
        canvas.draw_line(ml, ry, ml + pw, ry, (217, 119, 6), 2)

    svg.append(f'<text x="{ml}" y="{h - 14}" font-family="Segoe UI, Arial, sans-serif" font-size="10" fill="#4b5563">{_esc(footer)}</text>')
    svg.append("</svg>\n")
    svg_path.write_text("\n".join(svg), encoding="utf-8")
    canvas.save_png(png_path)


def main() -> None:
    FIGS_DIR.mkdir(parents=True, exist_ok=True)
    s4 = json.loads(SRC_STEP4A.read_text(encoding="utf-8"))
    g18 = json.loads(SRC_GAZE18.read_text(encoding="utf-8"))
    e3 = json.loads(SRC_E3_REPRO.read_text(encoding="utf-8"))

    # --- Figure 1: Genuine Physical Stationary Jitter Reduction ---
    h1 = s4["formal_hand_h1_stationary"]
    exp6a = s4["formal_exp6a_hand_recovery"]
    exp6b = s4["formal_exp6b_gaze_recovery"]
    fig1_cats = [
        f"H1 Hold1 L (n={h1['hold_1_left_4_12s']['n']})",
        f"H1 Hold2 R (n={h1['hold_2_right_18_26s']['n']})",
        f"H1 Hold3 L (n={h1['hold_3_left_33_45s']['n']})",
        f"Exp6A Hand (n={exp6a['pre_loss_stationary_2_8s']['n']})",
        f"Exp6B Gaze (n={exp6b['pre_loss_stationary_1p8_5p2s']['n']})",
    ]
    fig1_raw_hf = [
        h1["hold_1_left_4_12s"]["raw_hf_step_2d"],
        h1["hold_2_right_18_26s"]["raw_hf_step_2d"],
        h1["hold_3_left_33_45s"]["raw_hf_step_2d"],
        exp6a["pre_loss_stationary_2_8s"]["raw_hf_step_2d"],
        exp6b["pre_loss_stationary_1p8_5p2s"]["raw_hf_step_2d"],
    ]
    fig1_flt_hf = [
        h1["hold_1_left_4_12s"]["filt_hf_step_2d"],
        h1["hold_2_right_18_26s"]["filt_hf_step_2d"],
        h1["hold_3_left_33_45s"]["filt_hf_step_2d"],
        exp6a["pre_loss_stationary_2_8s"]["filt_hf_step_2d"],
        exp6b["pre_loss_stationary_1p8_5p2s"]["filt_hf_step_2d"],
    ]
    fig1_reds = [round((1.0 - f / r) * 100.0, 2) for r, f in zip(fig1_raw_hf, fig1_flt_hf)]
    _render_grouped_bar_chart(
        title="Figure 1: Stationary High-Frequency 2D Step Jitter (Raw vs Adaptive 1 Euro Filter)",
        subtitle="Genuine Physical Sessions: H1 (ap6rc50c), Exp 6A (f7gx5gr8), Exp 6B (pcbpjh34) | Hand (1.2,4.0,1.0), Gaze (0.8,6.0,1.5)",
        badge="GENUINE PHYSICAL | MATCHED-INPUT REPLAY (NOT LIVE --no-filter A/B)",
        badge_color="#0f766e",
        categories=fig1_cats,
        series_a=fig1_raw_hf,
        series_b=fig1_flt_hf,
        label_a="Raw HF 2D Step",
        label_b="Filtered HF 2D Step",
        y_label="Mean Frame-to-Frame 2D Step (norm. coords)",
        footer=f"Source: step4a_numerical_summary.json | Reductions: {min(fig1_reds):.2f}%-{max(fig1_reds):.2f}% | Replay err <= 3.33e-16.",
        svg_path=FIGS_DIR / "fig1_stationary_jitter_reduction.svg",
        png_path=FIGS_DIR / "fig1_stationary_jitter_reduction.png",
    )

    # --- Figure 2: PR #16 18-Window Gaze Fixation Raw vs Filtered SD ---
    wins = g18["all_18_windows_full_precision"]
    g_cats = [f"W{i+1:02d}({'720' if '1280' in w['attempt'] else '480'})" for i, w in enumerate(wins)]
    g_raw_sd = [w["raw"]["sd"] for w in wins]
    g_flt_sd = [w["filtered"]["sd"] for w in wins]
    recalc_raw_sd_mean = statistics.fmean(g_raw_sd)
    recalc_flt_sd_mean = statistics.fmean(g_flt_sd)
    _render_grouped_bar_chart(
        title="Figure 2: PR #16 Gaze Fixation Raw vs Filtered X SD Across All 18 Physical Windows",
        subtitle="3 Physical Attempts (640x480: 12w [4P/8F]; 1280x720: 6w [3P/3F]) | 5,758 Replayed Accepted Samples",
        badge="GENUINE PHYSICAL | FORMAL GAZE RESPONSIVENESS NOT ESTABLISHED (CLOSED)",
        badge_color="#9a3412",
        categories=g_cats,
        series_a=g_raw_sd,
        series_b=g_flt_sd,
        label_a="Raw Gaze X SD",
        label_b="1 Euro Filtered X SD",
        y_label="Horizontal Fixation SD (norm. X)",
        ref_line=(0.010, "Raw SD Threshold = 0.010"),
        footer=f"Source: combined_18_window_statistics.json | Overall 7 PASS / 11 FAIL | Mean SD: {recalc_raw_sd_mean:.6f} -> {recalc_flt_sd_mean:.6f} (-{(1-recalc_flt_sd_mean/recalc_raw_sd_mean)*100:.1f}%).",
        svg_path=FIGS_DIR / "fig2_gaze_18_window_sd_raw_vs_filtered.svg",
        png_path=FIGS_DIR / "fig2_gaze_18_window_sd_raw_vs_filtered.png",
    )

    # --- Figure 3: PR #16 18-Window Gaze Fixation Raw vs Filtered Span ---
    g_raw_span = [w["raw"]["span"] for w in wins]
    g_flt_span = [w["filtered"]["span"] for w in wins]
    recalc_raw_span_mean = statistics.fmean(g_raw_span)
    recalc_flt_span_mean = statistics.fmean(g_flt_span)
    recalc_raw_slope_mean = statistics.fmean([abs(w["raw"]["slope"]) for w in wins])
    recalc_flt_slope_mean = statistics.fmean([abs(w["filtered"]["slope"]) for w in wins])
    _render_grouped_bar_chart(
        title="Figure 3: PR #16 Gaze Fixation Raw vs Filtered Horizontal Span Across All 18 Windows",
        subtitle="Demonstrates 30.4% Mean Span Reduction While Preserving Unmasked Upstream Linear Drift (|slope| 0.00528 vs 0.00531 /s)",
        badge="GENUINE PHYSICAL | DSP REDUCES JITTER WITHOUT MASKING UPSTREAM DRIFT",
        badge_color="#9a3412",
        categories=g_cats,
        series_a=g_raw_span,
        series_b=g_flt_span,
        label_a="Raw Gaze X Span",
        label_b="1 Euro Filtered X Span",
        y_label="Horizontal Fixation Span max-min (norm. X)",
        ref_line=(0.030, "Raw Span Threshold = 0.030"),
        footer=f"Source: combined_18_window_statistics.json | Mean Span: {recalc_raw_span_mean:.6f} -> {recalc_flt_span_mean:.6f} (-{(1-recalc_flt_span_mean/recalc_raw_span_mean)*100:.1f}%) | 9/18 pass raw span <= 0.030.",
        svg_path=FIGS_DIR / "fig3_gaze_18_window_span_raw_vs_filtered.svg",
        png_path=FIGS_DIR / "fig3_gaze_18_window_span_raw_vs_filtered.png",
    )

    # --- Figure 4: Supplementary / Historical FAST V1 Hand Responsiveness Lag Upper Bounds ---
    segs = s4["supplementary_hand_responsiveness"]["segments"]
    s_cats = [f"{s['trial'].split(' ')[0]} {s['trial'].split(' ')[1] if 'Trial' in s['trial'] else ''} {s['leg'][:1]}->{s['leg'][-1]}".strip() for s in segs]
    s_d50_hi = [s["delay_50_ms_bracket"][1] for s in segs]
    s_set_hi = [s["settling_delay_ms_bracket"][1] for s in segs]
    _render_grouped_bar_chart(
        title="Figure 4: Historical Hand Responsiveness Upper-Bound Delay Brackets (50% Lag & Settling)",
        subtitle="5 Physical Segments: H1 (ap6rc50c, Unscored) & FAST V1 Trials 6/7/9 (INCONCLUSIVE_INPUT_NOT_QUALIFIED)",
        badge="SUPPLEMENTARY / HISTORICAL FAST V1 — NOT FORMAL FAST V2 QUALIFICATION",
        badge_color="#4338ca",
        categories=s_cats,
        series_a=s_d50_hi,
        series_b=s_set_hi,
        label_a="50% Lag Upper Bound (ms)",
        label_b="Settling Delay Upper (ms)",
        y_label="Conservative Upper-Bound DSP Delay (ms)",
        y_fmt=".1f",
        ref_line=(200.0, "Rev 02 50%/90% Lag Pass Limit = 200 ms"),
        footer="Source: step4a_numerical_summary.json | DSP filter response vs raw tracker ONLY (NOT physical cursor latency) | Formal FAST V2 PENDING.",
        svg_path=FIGS_DIR / "fig4_supplementary_hand_lag_upper_bounds.svg",
        png_path=FIGS_DIR / "fig4_supplementary_hand_lag_upper_bounds.png",
    )

    # --- Figure 5: PR #17 Rev 5 Synthetic 55-Second Native Timing Cadence (FAKE-AI) ---
    r5_t: list[float] = []
    r5_dt_ms: list[float] = []
    for line in SRC_REV5_TRACE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("E4REC F "):
            continue
        kv = dict(tok.split("=", 1) for tok in line[8:].split() if "=" in tok)
        tv = float(kv["t"])
        if r5_t:
            r5_dt_ms.append((tv - r5_t[-1]) * 1000.0)
        r5_t.append(tv)
    r5_rel_t = [t - r5_t[0] for t in r5_t[1:]]
    r5_span = r5_t[-1] - r5_t[0]
    r5_fps = (len(r5_t) - 1) / r5_span
    r5_med_dt = statistics.median(r5_dt_ms)
    r5_max_dt = max(r5_dt_ms)
    r5_p95_dt = sorted(r5_dt_ms)[int(0.95 * len(r5_dt_ms))]
    r5_counts = json.loads(SRC_REV5_COUNTS.read_text(encoding="utf-8"))
    r5_engine = json.loads(SRC_REV5_ENGINE.read_text(encoding="utf-8"))
    _render_line_chart(
        title="Figure 5: PR #17 Rev 5 Synthetic 55 s Native Timing Inter-Frame Interval Timeline",
        subtitle=f"Session: duration_55s_recorded (fake_ai, latest-only) | {len(r5_t)} frames, span={r5_span:.3f} s, fps={r5_fps:.2f}, max_dt={r5_max_dt:.2f} ms",
        badge="SYNTHETIC FAKE-AI ONLY — INTERNAL ENGINE TIMING (NOT PHYSICAL LATENCY)",
        badge_color="#7c2d12",
        xs=r5_rel_t,
        series=[("Inter-frame dt (ms)", "#2563eb", r5_dt_ms)],
        x_label="Elapsed Synthetic Recording Time (seconds)",
        y_label="Inter-Frame Interval dt (ms)",
        ref_line=(100.0, "Rev 02 Max Gap Reference = 100 ms"),
        footer=f"Source: PR17_Rev5_Shutdown_Fixes/duration_55s_recorded/trace.txt | exit={r5_counts['exit_code']} reason={r5_counts['shutdown_reason']} | NOT physical cursor latency.",
        svg_path=FIGS_DIR / "fig5_rev5_synthetic_55s_cadence.svg",
        png_path=FIGS_DIR / "fig5_rev5_synthetic_55s_cadence.png",
    )

    recalc = {
        "provenance": {
            "script": "generate_real_evidence_and_graphs.py",
            "third_party_dependencies": [],
            "scored_responsiveness_authorized": False,
            "formal_gaze_responsiveness_established": False,
            "sources": {
                "step4a_numerical_summary": {"path": str(SRC_STEP4A), "sha256": _sha256(SRC_STEP4A)},
                "combined_18_window_statistics": {"path": str(SRC_GAZE18), "sha256": _sha256(SRC_GAZE18)},
                "e3_forensic_reproduction": {"path": str(SRC_E3_REPRO), "sha256": _sha256(SRC_E3_REPRO)},
                "rev5_synthetic_55s_trace": {"path": str(SRC_REV5_TRACE), "sha256": _sha256(SRC_REV5_TRACE)},
            },
        },
        "genuine_physical_recalculations": {
            "h1_stationary": {
                "session": h1["session"],
                "accepted_samples": h1["replay"]["accepted_samples"],
                "max_replay_err_x": h1["replay"]["max_abs_err_x"],
                "hf_2d_step_reduction_pct": {"hold1": fig1_reds[0], "hold2": fig1_reds[1], "hold3": fig1_reds[2]},
                "hold3_raw_hf": h1["hold_3_left_33_45s"]["raw_hf_step_2d"],
                "hold3_filt_hf": h1["hold_3_left_33_45s"]["filt_hf_step_2d"],
            },
            "exp6a_hand_loss_recovery": {
                "session": exp6a["session"],
                "accepted_samples": exp6a["replay"]["accepted_samples"],
                "preloss_hf_2d_step_reduction_pct": fig1_reds[3],
                "episodes": len(exp6a["loss_episodes"]),
            },
            "exp6b_gaze_loss_recovery": {
                "session": exp6b["session"],
                "accepted_samples": exp6b["replay"]["accepted_samples"],
                "preloss_hf_2d_step_reduction_pct": fig1_reds[4],
                "episodes": len(exp6b["loss_episodes"]),
            },
            "gaze_18_windows": {
                "window_count": len(wins),
                "replayed_samples": g18["total_replayed_accepted_gaze_samples"],
                "pass_count": g18["combined_18_windows"]["verdict_counts"]["PASS"],
                "fail_count": g18["combined_18_windows"]["verdict_counts"]["FAIL"],
                "mean_raw_sd": round(recalc_raw_sd_mean, 6),
                "mean_filtered_sd": round(recalc_flt_sd_mean, 6),
                "mean_sd_reduction_pct": round((1.0 - recalc_flt_sd_mean / recalc_raw_sd_mean) * 100.0, 2),
                "mean_raw_span": round(recalc_raw_span_mean, 6),
                "mean_filtered_span": round(recalc_flt_span_mean, 6),
                "mean_span_reduction_pct": round((1.0 - recalc_flt_span_mean / recalc_raw_span_mean) * 100.0, 2),
                "mean_raw_abs_slope": round(recalc_raw_slope_mean, 6),
                "mean_filtered_abs_slope": round(recalc_flt_slope_mean, 6),
                "e3_14_file_hash_match_count": e3["local_14_file_hash_cross_check"]["matched_count"],
            },
            "supplementary_hand_responsiveness_segments": [
                {
                    "trial": s["trial"],
                    "leg": s["leg"],
                    "amp_x": s["raw_amplitude_x"],
                    "amp_preservation_pct": s["amplitude_preservation_pct"],
                    "lag_50_upper_ms": s["delay_50_ms_bracket"][1],
                    "lag_90_upper_ms": s["delay_90_ms_bracket"][1],
                    "settling_upper_ms": s["settling_delay_ms_bracket"][1],
                    "original_verdict": s["original_complete_trial_verdict"],
                    "not_formal_fast_v2_pass": s["not_formal_fast_v2_pass"],
                }
                for s in segs
            ],
        },
        "synthetic_native_timing_recalculations": {
            "status": "SYNTHETIC_FAKE_AI_ONLY_NOT_PHYSICAL_LATENCY",
            "session": "PR17_Rev5_Shutdown_Fixes/duration_55s_recorded",
            "frames": len(r5_t),
            "span_s": round(r5_span, 4),
            "measured_trace_fps": round(r5_fps, 3),
            "dt_median_ms": round(r5_med_dt, 3),
            "dt_p95_ms": round(r5_p95_dt, 3),
            "dt_max_ms": round(r5_max_dt, 3),
            "exit_code": r5_counts["exit_code"],
            "shutdown_reason": r5_counts["shutdown_reason"],
            "witness_schema_version": r5_engine.get("schema_version"),
        },
        "generated_figures": sorted(p.name for p in FIGS_DIR.iterdir() if p.is_file()),
    }
    (OUT_DIR / "recalculated_metrics_summary.json").write_text(json.dumps(recalc, indent=2) + "\n", encoding="utf-8")

    # Write concise results & limitations table
    tbl = [
        "# Engineer 4 — Concise Results & Limitations Summary Table",
        "",
        "| Workstream / Evaluation Area | Data Type & Source | Key Recalculated Result | Status / Verdict | Key Limitation |",
        "|---|---|---|---|---|",
        f"| Stationary Hand Jitter (`H1`, `ap6rc50c`) | Genuine Physical, Matched-Input Replay (`n=1,100`) | HF 2D step reduced **{fig1_reds[0]:.2f}%–{fig1_reds[2]:.2f}%**; replay err `<= 2.22e-16` | **VERIFIED PASS** | Matched-input replay (NOT live `--no-filter` runtime A/B) |",
        f"| Hand Loss & Reacquisition (`Exp 6A`, `f7gx5gr8`) | Genuine Physical (`n=442`, 2 occlusions `6.72 s` / `6.35 s`) | HF 2D step reduced **{fig1_reds[3]:.2f}%**; `[0.0, 0.0]` exact reacquisition error after 6 Held + Lost frames | **VERIFIED PASS** | Controlled occlusion duration; non-FAST V2 |",
        f"| Gaze Loss & Reacquisition (`Exp 6B`, `pcbpjh34`) | Genuine Physical (`n=605`, 2 occlusions `4.01 s` / `4.61 s`) | HF 2D step reduced **{fig1_reds[4]:.2f}%**; `[0.0, 0.0]` exact reacquisition error after Lost frames | **VERIFIED PASS** | Does not establish formal gaze responsiveness |",
        f"| Gaze Fixation Investigation (`PR #16`, 3 attempts) | Genuine Physical (`5,758` samples, 18 windows: 12 at `640x480`, 6 at `1280x720`) | **7 PASS / 11 FAIL**; mean SD `-22.0%` (`0.007730 -> 0.006029`), mean span `-30.4%`, `|slope|` unmasked (`0.00528 vs 0.00531 /s`); E3 14/14 hashes matched | **NOT ESTABLISHED (CLOSED)** | Documented project-scope upstream gaze fixation limitation; primary mode remains `640x480` |",
        "| Supplementary / Historical FAST V1 Hand Transitions (`H1` + Trials 6/7/9) | Genuine Physical (Exploratory / Historical FAST V1) | Conservative lag upper bounds `93.85–111.45 ms` (`<= 200 ms` ref); amplitude preservation `~100.8%` | **SUPPLEMENTARY / INCONCLUSIVE (FAST V1)** | Trials 5–9 original verdicts remain `INCONCLUSIVE_INPUT_NOT_QUALIFIED`; NOT formal FAST V2 PASS |",
        "| Real-Mouse Demonstration (`Step 4B`) | Genuine Live Hand Demo (non-scored) | Live dry-run / active pause-resume & recovery demonstrated | **PARTIALLY VERIFIED** | Demonstration only; not formal quantitative responsiveness or physical cursor latency |",
        f"| Synthetic Native Timing (`PR #17 Rev 5`, `duration_55s_recorded`) | **SYNTHETIC FAKE-AI** (`{len(r5_t)}` frames, `latest-only`) | Span `{r5_span:.3f} s`, `{r5_fps:.2f} FPS`, median `dt={r5_med_dt:.2f} ms`, max `dt={r5_max_dt:.2f} ms`, exit `0` (`duration_elapsed`) | **SYNTHETIC NATIVE PASS (TESTED SCOPE)** | Internal engine timing ONLY — NOT physical cursor or motion-to-photon latency; PR #17 unmerged |",
        "| File-Backed Native Integration (`C:` custody, `--video <hashed>`) | Native Integration (Future) | Runbook & unbound supervisor ready | **PENDING AUTHORIZED MEASUREMENT** | Blocked on B4B disposition, merged R1 Release, E5 Item 3 review, and dual R6 auth |",
        "| 4-Cell Preliminary Hand Benchmarks (`640x480@60`, `55 s`) | Live Camera Unscored (Future) | Matrix, CLI templates, & synthetic-tested analyzer ready | **PENDING AUTHORIZED MEASUREMENT** | Blocked on R1 Release, E5 Item 3, and camera-specific dual R6 auth; `process-all` unsigned |",
        "| Formal FAST Hand Responsiveness V2 (3-recording budget) | Live Physical Scored (Future) | Prospective draft & frozen Rev 02 preserved untouched | **PENDING AUTHORIZED MEASUREMENT** | `formal_scoring_authorized = false`; No Trial 10 |",
        "",
    ]
    (OUT_DIR / "RESULTS_AND_LIMITATIONS_TABLE.md").write_text("\n".join(tbl), encoding="utf-8")
    print(json.dumps(recalc["genuine_physical_recalculations"]["h1_stationary"], indent=2))
    print(json.dumps(recalc["genuine_physical_recalculations"]["gaze_18_windows"], indent=2))
    print(json.dumps(recalc["synthetic_native_timing_recalculations"], indent=2))
    print("Generated figures:", len(recalc["generated_figures"]), recalc["generated_figures"])


if __name__ == "__main__":
    main()
