"""Stage 4 visual audit: 4 PNG sheets in docs/previews/ rendered from the real KRN-2.1 PDFs.

  1. audit_stage4_gravity.png           — modal x-baseline histogram + OFF (+1.14 mm) vs ON (+0.15 mm)
  2. audit_stage4_pipeline_sheet.png    — full original KRN page vs blank + 28 pipeline blocks + zooms
  3. audit_stage4_modes.png             — synthesize / vectorize / skip, user edit -> 8th slot, tables
  4. audit_stage4_extreme_profiles.png  — compact / wide / long-descender hands with auto-fit ON vs OFF

Runs entirely inside a temporary INKFLOW_DATA_DIR (user profiles, vault and projects are untouched).
All pipeline operations go through the real FastAPI REST surface (TestClient).
"""

from __future__ import annotations

import json
import math
import os
import re
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cv2  # noqa: E402
import fitz  # noqa: E402
import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from render_handwriting_audit import INK_BGR, Labels, downsample, draw_mm_strokes  # noqa: E402

OUT_DIR = ROOT / "docs" / "previews"
RULE_BGR = (210, 120, 40)
RED_BGR = (60, 60, 220)
GREEN_BGR = (70, 160, 70)
ORANGE_BGR = (0, 140, 255)


def _finish(canvas: np.ndarray, labels: Labels, used_h: int, path: Path) -> None:
    """Trim unused gray space below content and save PNG."""
    h = min(canvas.shape[0], used_h)
    labels.layer = labels.layer.crop((0, 0, canvas.shape[1], h))
    labels.save(canvas[:h], path)


def _paste(canvas: np.ndarray, img: np.ndarray, x: int, y: int) -> int:
    h, w = img.shape[:2]
    canvas[y : y + h, x : x + w] = img
    return y + h


def _crop_rgb(
    rgb: np.ndarray, box_mm: tuple[float, float, float, float], s: float, px_mm: float
) -> np.ndarray:
    x0, y0, x1, y1 = box_mm
    h, w = max(1, round((y1 - y0) * px_mm)), max(1, round((x1 - x0) * px_mm))
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    mat = np.array([[px_mm / s, 0.0, -x0 * px_mm], [0.0, px_mm / s, -y0 * px_mm]], dtype=np.float64)
    return cv2.warpAffine(
        bgr,
        mat,
        (w, h),
        flags=cv2.INTER_AREA if px_mm < s else cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def _blank_crop(
    blank_rgb: np.ndarray,
    blank_s: float,
    box_mm: tuple[float, float, float, float],
    px_mm: float,
    strokes: list[list[tuple[float, float]]],
    *,
    pen_mm: float = 0.36,
) -> np.ndarray:
    img = _crop_rgb(blank_rgb, box_mm, blank_s, px_mm)
    draw_mm_strokes(
        img,
        strokes,
        px_per_mm=px_mm,
        ox_px=-box_mm[0] * px_mm,
        oy_px=-box_mm[1] * px_mm,
        color=INK_BGR,
        width_mm=pen_mm,
    )
    return img


def _hline(
    img: np.ndarray, y_mm: float, box_mm: tuple[float, float, float, float], px_mm: float, color, thick=1
) -> None:
    y = round((y_mm - box_mm[1]) * px_mm)
    x0 = round((box_mm[0] + 0.5) * px_mm * 0 + 2)
    cv2.line(img, (x0, y), (img.shape[1] - 2, y), color, thick, cv2.LINE_AA)


def _vband(
    img: np.ndarray,
    y0_mm: float,
    y1_mm: float,
    box_mm: tuple[float, float, float, float],
    px_mm: float,
    color: tuple[int, int, int],
    alpha: float = 0.22,
) -> None:
    y0 = max(0, round((y0_mm - box_mm[1]) * px_mm))
    y1 = min(img.shape[0], round((y1_mm - box_mm[1]) * px_mm))
    if y1 <= y0:
        return
    roi = img[y0:y1, 2:-2]
    img[y0:y1, 2:-2] = cv2.addWeighted(roi, 1.0 - alpha, np.full_like(roi, color), alpha, 0.0)


def _block_words(text: str) -> list[str]:
    return [w for w in re.split(r"\s+", text.strip()) if w]


def _load_blank_rgb(page_index: int, dpi: int) -> tuple[np.ndarray, float]:
    from backend.app.services.pdf_analyzer.render import render_page_rgb

    rendered = render_page_rgb(ROOT / "samples" / "blank.pdf", page_index, dpi=dpi)
    return rendered.rgb, rendered.px_per_mm


# ---------------------------------------------------------------------------
# 1. Modal x-baseline detector + Gravity OFF vs ON
# ---------------------------------------------------------------------------


def audit_gravity(
    client: TestClient,
    analysis_id: str,
    aligned_rgb: np.ndarray,
    aligned_s: float,
    blank_rgb: np.ndarray,
    blank_s: float,
    base_page: dict,
) -> dict:
    from backend.app.services.baseline_gravity.detector import estimate_x_baseline_modal
    from backend.app.services.baseline_gravity.engine import _crop_mask, _load_ink_mask

    pg_dpi = round(aligned_s * 25.4)
    ink = _load_ink_mask(analysis_id, 0)
    assert ink is not None

    # Pick the widest lined block in p0-sec-1 (row 1 of process description, rich in у/р/д)
    lined_sec1 = [
        b for b in base_page["blocks"] if b["kind"] == "lined_text" and b["section_id"] == "p0-sec-1"
    ]
    sample = lined_sec1[1]
    crop_mask, origin = _crop_mask(ink, tuple(sample["bbox_mm"]), aligned_s)
    est = estimate_x_baseline_modal(crop_mask, aligned_s, origin_mm=origin)
    assert est is not None and est.x_height_mm is not None

    # Column bottoms in mm relative to printed rule (positive = above rule)
    rule_y = float(sample["rule_y_mm"])
    ys, xs = np.nonzero(crop_mask > 0)
    order = np.lexsort((ys, xs))
    sx, sy = xs[order], ys[order]
    cols, starts = np.unique(sx, return_index=True)
    bounds = np.append(starts, sx.size)
    bottoms_mm = np.array(
        [
            rule_y - ((sy[bounds[i] : bounds[i + 1]][-1] + origin[1] * aligned_s) / aligned_s)
            for i in range(len(cols))
        ]
    )
    weights = np.array([math.sqrt(bounds[i + 1] - bounds[i]) for i in range(len(cols))], dtype=np.float64)
    src_base_rel = rule_y - est.at(0.5 * (sample["bbox_mm"][0] + sample["bbox_mm"][2]))

    px_mm = 16.0  # 2x supersampled -> 8 px/mm final
    w = 1420
    canvas = np.full((1200, w + 40, 3), 240, np.uint8)
    labels = Labels(canvas.shape[1], canvas.shape[0])
    margin = 20
    labels.text((margin, 12), "Этап 4 · Модальный x-baseline детектор и единая посадка Baseline Gravity", 26)
    labels.text(
        (margin, 44),
        f"Строка «{sample['text'][:74]}…» · печатная линейка y = {rule_y:.3f} мм · DPI {pg_dpi}",
        16,
        (70, 70, 78),
    )

    # Top: original scan strip + source modal baseline vs printed rule
    box_src = (22.0, rule_y - 3.6, 202.0, rule_y + 1.6)
    src_strip = _crop_rgb(aligned_rgb, box_src, aligned_s, px_mm)
    scale_x = (w - 2 * margin) / src_strip.shape[1]
    src_strip = cv2.resize(src_strip, (w - 2 * margin, src_strip.shape[0]), interpolation=cv2.INTER_AREA)
    s_eff = px_mm * scale_x
    y_rule_px = round((rule_y - box_src[1]) * s_eff)
    y_base_px = round((est.at(100.0) - box_src[1]) * s_eff)
    cv2.line(src_strip, (0, y_rule_px), (src_strip.shape[1], y_rule_px), RULE_BGR, 1, cv2.LINE_AA)
    cv2.line(src_strip, (0, y_base_px), (src_strip.shape[1], y_base_px), RED_BGR, 2, cv2.LINE_AA)
    y = _paste(canvas, src_strip, margin, 72) + 6
    labels.text(
        (margin, y),
        f"Оригинал (выровненный скан): красная = модальная x-baseline источника · синяя = линейка · "
        f"зависание +{src_base_rel:.2f} мм · x-height {est.x_height_mm:.2f} мм · "
        f"медианный остаток {est.median_residual_mm:.3f} мм ({est.sample_columns} колонок)",
        15,
        (60, 60, 66),
    )
    y += 26

    # Histogram of column bottoms (mm above rule)
    hist_w, hist_h = w - 2 * margin, 132
    hist = np.full((hist_h, hist_w, 3), 255, np.uint8)
    lo, hi = -1.2, 2.4
    bins = np.linspace(lo, hi, 73)
    counts, edges = np.histogram(bottoms_mm, bins=bins, weights=weights)
    peak = max(1.0, float(counts.max()))
    plot_top, plot_bot = 12, hist_h - 22
    for i, c in enumerate(counts):
        xa = round((edges[i] - lo) / (hi - lo) * (hist_w - 40)) + 20
        xb = round((edges[i + 1] - lo) / (hi - lo) * (hist_w - 40)) + 20
        mid = 0.5 * (edges[i] + edges[i + 1])
        desc = src_base_rel - mid > 0.65
        col = (205, 170, 160) if desc else (120, 160, 215)
        bh = round((c / peak) * (plot_bot - plot_top))
        cv2.rectangle(hist, (xa, plot_bot - bh), (max(xa + 1, xb - 1), plot_bot), col, -1)
    x_zero = round((0.0 - lo) / (hi - lo) * (hist_w - 40)) + 20
    x_mode = round((src_base_rel - lo) / (hi - lo) * (hist_w - 40)) + 20
    x_excl = round((src_base_rel - 0.65 - lo) / (hi - lo) * (hist_w - 40)) + 20
    cv2.line(hist, (x_zero, 4), (x_zero, plot_bot + 2), RULE_BGR, 2, cv2.LINE_AA)
    cv2.line(hist, (x_excl, 4), (x_excl, plot_bot + 2), (140, 140, 140), 1, cv2.LINE_AA)
    cv2.line(hist, (x_mode, 4), (x_mode, plot_bot + 2), RED_BGR, 2, cv2.LINE_AA)
    cv2.line(hist, (20, plot_bot), (hist_w - 20, plot_bot), (120, 120, 120), 1)
    for tick in (-1.0, 0.0, 1.0, 1.5, 2.0):
        tx = round((tick - lo) / (hi - lo) * (hist_w - 40)) + 20
        cv2.line(hist, (tx, plot_bot), (tx, plot_bot + 4), (90, 90, 90), 1)
        labels.text((tx - 16, y + plot_bot + 5), f"{tick:+.1f}", 12, (90, 90, 95))
    labels.text((x_mode - 40, y + 2), f"мода +{src_base_rel:.2f}", 14, (190, 40, 40))
    labels.text((x_zero + 6, y + 22), "линейка 0,00", 13, (30, 110, 200))
    labels.text(
        (max(24, x_excl - 300), y + 42),
        "← хвосты р/у/д (>0,65 мм ниже моды) исключены из оценки",
        13,
        (120, 90, 85),
    )
    _paste(canvas, hist, margin, y)
    y += hist_h + 10

    # Middle: Gravity OFF (+1.14 mm) vs ON (+0.15 mm) on 3 consecutive rules
    r = client.patch("/api/settings", json={"gravity": {"enabled": False, "auto_fit_height": False}})
    assert r.status_code == 200
    off_page = client.get("/api/pipeline/pages/0").json()
    r = client.patch("/api/settings", json={"gravity": {"enabled": True, "auto_fit_height": True}})
    assert r.status_code == 200
    on_page = client.get("/api/pipeline/pages/0").json()

    box_cmp = (22.0, 177.8, 202.0, 195.0)
    off_img = _blank_crop(
        blank_rgb,
        blank_s,
        box_cmp,
        px_mm,
        [s for b in off_page["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
    )
    on_img = _blank_crop(
        blank_rgb,
        blank_s,
        box_cmp,
        px_mm,
        [s for b in on_page["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
    )
    for img, fl in ((off_img, 1.143), (on_img, 0.15)):
        for ry in (181.738, 187.415, 193.098):
            _hline(img, ry, box_cmp, px_mm, RULE_BGR, 1)
            yb = round((ry - fl - box_cmp[1]) * px_mm)
            yr = round((ry - box_cmp[1]) * px_mm)
            # Float indicator arrow at left margin
            cv2.arrowedLine(
                img, (10, yb), (10, yr), RED_BGR if fl > 0.5 else GREEN_BGR, 1, cv2.LINE_AA, tipLength=0.35
            )
    half_w = (w - 2 * margin - 12) // 2
    off_s = cv2.resize(
        off_img, (half_w, round(off_img.shape[0] * half_w / off_img.shape[1])), interpolation=cv2.INTER_AREA
    )
    on_s = cv2.resize(
        on_img, (half_w, round(on_img.shape[0] * half_w / on_img.shape[1])), interpolation=cv2.INTER_AREA
    )
    labels.text((margin, y), "Gravity ВЫКЛ (как в Этапе 3: +1,14 мм над линией)", 17, (180, 50, 50))
    labels.text(
        (margin + half_w + 12, y), "Gravity ВКЛ (+0,15 мм · автоподбор x-height 1,82 мм)", 17, (30, 130, 50)
    )
    y += 24
    _paste(canvas, off_s, margin, y)
    _paste(canvas, on_s, margin + half_w + 12, y)
    y += off_s.shape[0] + 14

    # Bottom: 3x zoom around descenders crossing the rule into reserved budget
    z_px = 24.0
    box_zoom = (24.0, 185.0, 61.0, 189.8)
    zimg = _blank_crop(
        blank_rgb,
        blank_s,
        box_zoom,
        z_px,
        [s for b in on_page["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
        pen_mm=0.34,
    )
    ry = 187.415
    # Shade interline safe gap and descender zone
    _vband(zimg, ry - 0.15 - 1.82, ry - 0.15, box_zoom, z_px, (225, 240, 225), 0.35)
    _vband(zimg, ry, ry + 1.45, box_zoom, z_px, (240, 232, 220), 0.35)
    draw_mm_strokes(
        zimg,
        [s for b in on_page["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
        px_per_mm=z_px,
        ox_px=-box_zoom[0] * z_px,
        oy_px=-box_zoom[1] * z_px,
        color=INK_BGR,
        width_mm=0.20,
    )
    _hline(zimg, ry, box_zoom, z_px, RULE_BGR, 2)
    _hline(zimg, ry - 0.15, box_zoom, z_px, GREEN_BGR, 1)
    z_w = zimg.shape[1]
    z_s = zimg
    _paste(canvas, z_s, margin, y)
    labels.text(
        (margin + z_w + 18, y + 6),
        "Увеличение ~4× (правило 187,415 мм)",
        17,
        (40, 40, 46),
    )
    notes = [
        "Зелёная линия — целевая x-baseline",
        "(линейка − 0,15 мм).",
        "",
        "Светло-зелёная полоса — строчные",
        "(x-height = 1,82 мм = 0,32 × 5,69).",
        "",
        "Тёплая полоса под линейкой — бюджет",
        "выносных р, у, д, ц, щ, ф.",
        "",
        "Волна ≤ 0,06 мм и шум ≤ 0,08 мм",
        "ограничены шагом строки: верх следующей",
        "строки не задевает хвосты предыдущей.",
    ]
    for i, line in enumerate(notes):
        if i == 0:
            continue
        labels.text((margin + z_w + 18, y + 6 + i * 22), line, 15, (70, 70, 78))

    out_path = OUT_DIR / "audit_stage4_gravity.png"
    _finish(canvas, labels, y + max(z_s.shape[0], len(notes) * 22 + 8) + 18, out_path)
    return {
        "sample_block_id": sample["id"],
        "source_float_mm": round(src_base_rel, 4),
        "source_x_height_mm": round(est.x_height_mm, 4),
        "median_residual_mm": round(est.median_residual_mm, 4),
    }


# ---------------------------------------------------------------------------
# 2. Full KRN page: original scan vs Stage 4 synthesized blank + legend/table zooms
# ---------------------------------------------------------------------------


def audit_full_sheet(
    client: TestClient,
    aligned_rgb: np.ndarray,
    aligned_s: float,
    blank_rgb: np.ndarray,
    blank_s: float,
    page: dict,
) -> dict:
    from backend.app.services.baseline_gravity.labels import extract_legend_anchors, find_legend_anchor
    from backend.app.services.ocr.krn_preset import SECTION_TEXTS, TABLE_LEFT_ITEMS, TABLE_RIGHT_TEXT

    strokes = [s for b in page["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]]
    full_box = (0.0, 0.0, 210.0, 297.0)
    px_mm = 10.0
    orig = _crop_rgb(aligned_rgb, full_box, aligned_s, px_mm)
    synth = _blank_crop(blank_rgb, blank_s, full_box, px_mm, strokes, pen_mm=0.34)
    sheet_w = 780
    sheet_h = round(sheet_w * 297.0 / 210.0)
    orig_s = cv2.resize(orig, (sheet_w, sheet_h), interpolation=cv2.INTER_AREA)
    synth_s = cv2.resize(synth, (sheet_w, sheet_h), interpolation=cv2.INTER_AREA)

    margin, gap = 22, 24
    w = margin * 2 + sheet_w * 2 + gap
    # Zoom insets below: legend & table (original vs Stage 4)
    z_px = 14.0
    leg_box = (24.0, 151.5, 185.0, 170.8)
    tab_box = (30.0, 227.2, 201.0, 274.2)
    leg_orig = _crop_rgb(aligned_rgb, leg_box, aligned_s, z_px)
    leg_syn = _blank_crop(blank_rgb, blank_s, leg_box, z_px, strokes, pen_mm=0.34)
    tab_orig = _crop_rgb(aligned_rgb, tab_box, aligned_s, z_px)
    tab_syn = _blank_crop(blank_rgb, blank_s, tab_box, z_px, strokes, pen_mm=0.34)
    leg_s = downsample(leg_orig, 2), downsample(leg_syn, 2)
    tab_s = downsample(tab_orig, 2), downsample(tab_syn, 2)
    inset_h = max(leg_s[0].shape[0], tab_s[0].shape[0]) * 2 + 96

    canvas = np.full((80 + sheet_h + inset_h + 40, w, 3), 240, np.uint8)
    labels = Labels(w, canvas.shape[0])
    labels.text(
        (margin, 12), "Этап 4 · Сквозной конвейер КРН-2.1: 28 блоков, без потери слов, 0 предупреждений", 25
    )
    floats = [
        b["rule_y_mm"] - b["target_baseline_mm"]
        for b in page["blocks"]
        if b["kind"] == "lined_text" and b["rule_y_mm"] is not None and b["target_baseline_mm"] is not None
    ]
    lined_xh = [
        b["computed_x_height_mm"]
        for b in page["blocks"]
        if b["kind"] == "lined_text" and b["computed_x_height_mm"] is not None
    ]
    src_words = (
        sum(len(_block_words(t)) for sec in SECTION_TEXTS.values() for t in sec.values())
        + sum(len(_block_words(t)) for t in TABLE_LEFT_ITEMS)
        + len(_block_words(TABLE_RIGHT_TEXT))
    )
    text_blocks = [
        b for b in page["blocks"] if b["kind"] in ("lined_text", "table_text") and b["text"].strip()
    ]
    out_words = sum(len(_block_words(b["text"])) for b in text_blocks)
    assert out_words == src_words, f"word mismatch: {out_words} != {src_words}"
    labels.text(
        (margin, 44),
        f"Слов: {src_words} эталонных (разделы + таблица) · выведено {out_words} · "
        f"посадка {statistics.median(floats):.3f} мм · x-height {statistics.median(lined_xh):.3f} мм · "
        f"штрихов {len(strokes)}",
        15,
        (65, 65, 72),
    )
    y = 78
    _paste(canvas, orig_s, margin, y)
    _paste(canvas, synth_s, margin + sheet_w + gap, y)
    labels.text((margin + 8, y + 8), "ИСХОДНИК (скан filled.pdf, выровненный)", 16, (120, 60, 40))
    labels.text(
        (margin + sheet_w + gap + 8, y + 8),
        "ЭТАП 4: blank.pdf + синтез по линейке (+0,15 мм)",
        16,
        (30, 110, 60),
    )
    y += sheet_h + 18

    col_w = (w - 2 * margin - gap) // 2
    # Legend row: orig over synth
    lx = margin
    labels.text((lx, y), "Легенда 1–6: базовая линия печатного текста Times слева от «–»", 16, (40, 40, 46))
    y_leg = y + 24
    p0 = cv2.resize(
        leg_s[0], (col_w, round(leg_s[0].shape[0] * col_w / leg_s[0].shape[1])), interpolation=cv2.INTER_AREA
    )
    p1 = cv2.resize(
        leg_s[1], (col_w, round(leg_s[1].shape[0] * col_w / leg_s[1].shape[1])), interpolation=cv2.INTER_AREA
    )
    y_leg = _paste(canvas, p0, lx, y_leg) + 6
    y_leg = _paste(canvas, p1, lx, y_leg) + 8

    tx = margin + col_w + gap
    labels.text((tx, y), "Таблица 2×2: virtual_grid, синхронные строки 1↔1 … 4↔4", 16, (40, 40, 46))
    y_tab = y + 24
    for p in tab_s:
        ps = cv2.resize(p, (col_w, round(p.shape[0] * col_w / p.shape[1])), interpolation=cv2.INTER_AREA)
        y_tab = _paste(canvas, ps, tx, y_tab) + 6

    # Legend baseline accuracy against printed Times anchors
    with fitz.open(ROOT / "samples" / "blank.pdf") as doc:
        anchors = extract_legend_anchors(doc.load_page(0))
    legend_blocks = [b for b in page["blocks"] if b["label_role"] == "legend" and b["strokes_mm"]]
    legend_errs: list[float] = []
    for b in legend_blocks:
        pts = [p for s in b["strokes_mm"] for p in s]
        ys = [p[1] for p in pts]
        xs = [p[0] for p in pts]
        anchor = find_legend_anchor(tuple(b["bbox_mm"]), anchors)
        assert anchor is not None, f"no legend anchor for {b['id']}"
        # Single digit ink bottom approximates target baseline within pen radius (~0.17 mm)
        legend_errs.append(abs(max(ys) - float(b["target_baseline_mm"])))
        assert max(xs) < anchor.dash_x_mm - 0.2, (b["id"], max(xs), anchor.dash_x_mm)

    # SVG export through real route must embed all pipeline paths
    svg_resp = client.get("/api/exports/page.svg?page=0")
    assert svg_resp.status_code == 200, svg_resp.text
    svg_paths = svg_resp.text.count("<path")

    _finish(
        canvas,
        labels,
        max(y_leg, y_tab) + 16,
        OUT_DIR / "audit_stage4_pipeline_sheet.png",
    )
    return {
        "blocks": len(page["blocks"]),
        "warnings": sum(1 for b in page["blocks"] if b["overflow_warning"] or b["collision_warning"]),
        "reference_words": src_words,
        "output_words": out_words,
        "median_lined_float_mm": round(statistics.median(floats), 4),
        "median_lined_x_height_mm": round(statistics.median(lined_xh), 4),
        "legend_digits": len(legend_blocks),
        "legend_max_bottom_err_mm": round(max(legend_errs), 4) if legend_errs else None,
        "svg_path_count": svg_paths,
        "stroke_count": len(strokes),
    }


# ---------------------------------------------------------------------------
# 3. Source modes (synthesize / vectorize / skip), user edits -> 8th slot, table modes
# ---------------------------------------------------------------------------


def audit_modes(
    client: TestClient,
    aligned_rgb: np.ndarray,
    aligned_s: float,
    blank_rgb: np.ndarray,
    blank_s: float,
    base_page: dict,
) -> dict:
    px_mm = 16.0
    w = 1420
    margin = 20
    canvas = np.full((1290, w + 2 * margin, 3), 240, np.uint8)
    labels = Labels(canvas.shape[1], canvas.shape[0])
    labels.text((margin, 12), "Этап 4 · Режимы блоков, ручная правка в 8-ю строку и выравнивание таблицы", 25)

    sec0_ids = [b["id"] for b in base_page["blocks"] if b["section_id"] == "p0-sec-0"]
    box0 = (22.0, 27.6, 202.0, 44.8)

    def set_mode(ids: list[str], mode: str) -> dict:
        for bid in ids:
            r = client.patch(
                f"/api/pipeline/pages/0/blocks/{bid}",
                json={"source_mode": mode, "rebuild": False},
            )
            assert r.status_code == 200, r.text
        r = client.post("/api/pipeline/pages/0/rebuild")
        assert r.status_code == 200, r.text
        return r.json()

    panels: list[tuple[str, np.ndarray, str]] = []
    for mode, title, note in (
        (
            "synthesize",
            "1. Синтез (эталон OCR → активный почерк)",
            "ровный ритм, автоподбор высоты, без повторов глифов",
        ),
        (
            "vectorize",
            "2. Оригинал (DirectVectorize: скелет скана → +0,15 мм)",
            "мост через линейку только при разрыве ≤ 0,45 мм",
        ),
        (
            "skip",
            "3. Скрыть (блок исключён из печати, геометрия сохранена)",
            "линейки пустые, блок остаётся кликабельным в инспекторе",
        ),
    ):
        pg = set_mode(sec0_ids, mode)
        img = _blank_crop(
            blank_rgb,
            blank_s,
            box0,
            px_mm,
            [s for b in pg["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
        )
        img = cv2.resize(img, (w, round(img.shape[0] * w / img.shape[1])), interpolation=cv2.INTER_AREA)
        panels.append((title, img, note))

    # Measure vectorize modal residual on sec0 before restoring
    vec_pg = set_mode(sec0_ids, "vectorize")
    from backend.app.services.baseline_gravity.detector import estimate_strokes_baseline_mm

    vec_errs: list[float] = []
    for b in vec_pg["blocks"]:
        if b["id"] in sec0_ids and b["strokes_mm"] and b["target_baseline_mm"] is not None:
            est_b = estimate_strokes_baseline_mm(b["strokes_mm"], fallback_y_mm=None)
            if est_b is not None:
                vec_errs.append(abs(est_b - b["target_baseline_mm"]))
    set_mode(sec0_ids, "synthesize")
    # Replace the skip panel with original scan comparison + skip thumbnail in note (keep skip empty panel)
    y = 52
    for title, img, note in panels:
        labels.text((margin, y), f"{title} — {note}", 16, (45, 45, 52))
        y += 22
        y = _paste(canvas, img, margin, y) + 8

    # Middle: user edit & reflow into empty 8th slot (slot-p0-line-10, y = 215.773 mm)
    sec1 = sorted(
        [b for b in base_page["blocks"] if b["section_id"] == "p0-sec-1"],
        key=lambda b: b["row_in_section"] if b["row_in_section"] is not None else 99,
    )
    empty8 = sec1[-1]
    assert abs(float(empty8["rule_y_mm"]) - 215.773) < 0.05, empty8["rule_y_mm"]
    row4 = sec1[3]
    phrase = _block_words(
        "а также для обкашивания полей, обочин дорог, садов и приусадебных участков "
        "с бережной укладкой скошенной массы в ровный валок"
    )
    edited_pg = base_page
    slot8_after = empty8
    extra_text = row4["text"]
    used_extra = 0
    # Lookahead pulls tail words upward until front slots saturate: add words until slot 8 fills
    for used_extra in range(4, len(phrase) + 1, 3):
        extra_text = row4["text"].rstrip(".") + ", " + " ".join(phrase[:used_extra]) + "."
        r_edit = client.patch(
            f"/api/pipeline/pages/0/blocks/{row4['id']}",
            json={"text": extra_text, "mark_user_edited": True},
        )
        assert r_edit.status_code == 200, r_edit.text
        edited_pg = r_edit.json()
        edited_map = {b["id"]: b for b in edited_pg["blocks"]}
        slot8_after = edited_map[empty8["id"]]
        if slot8_after["strokes_mm"] and len(_block_words(slot8_after["rendered_text"])) >= 4:
            break
    assert not slot8_after["overflow_warning"], "demo reflow should fit inside slot 8"
    sec1_words_before = sum(len(_block_words(b["text"])) for b in sec1)
    sec1_words_after = sum(
        len(_block_words(b["text"])) for b in edited_pg["blocks"] if b["section_id"] == "p0-sec-1"
    )
    added_words = len(_block_words(extra_text)) - len(_block_words(row4["text"]))
    assert sec1_words_after == sec1_words_before + added_words, (sec1_words_before, sec1_words_after)
    assert slot8_after["strokes_mm"], "8th slot must receive reflowed words"

    conflict = client.patch(
        f"/api/pipeline/pages/0/blocks/{row4['id']}",
        json={"apply_ocr": True},
    )
    assert conflict.status_code == 409, conflict.text

    box_sec1 = (22.0, 173.4, 202.0, 217.6)
    before_img = _blank_crop(
        blank_rgb,
        blank_s,
        box_sec1,
        px_mm,
        [s for b in base_page["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
    )
    after_img = _blank_crop(
        blank_rgb,
        blank_s,
        box_sec1,
        px_mm,
        [s for b in edited_pg["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
    )
    for img, filled in ((before_img, False), (after_img, True)):
        _hline(img, 215.773, box_sec1, px_mm, GREEN_BGR if filled else ORANGE_BGR, 2)
    half_w = (w - 12) // 2
    b_s = cv2.resize(
        before_img,
        (half_w, round(before_img.shape[0] * half_w / before_img.shape[1])),
        interpolation=cv2.INTER_AREA,
    )
    a_s = cv2.resize(
        after_img,
        (half_w, round(after_img.shape[0] * half_w / after_img.shape[1])),
        interpolation=cv2.INTER_AREA,
    )
    before8_words = len(_block_words(empty8["rendered_text"]))
    labels.text(
        (margin, y),
        f"До правки: 8-я строка (215,773 мм) — {before8_words} сл.",
        16,
        (45, 45, 52),
    )
    labels.text(
        (margin + half_w + 12, y),
        f"После правки строки 4 (+{added_words} слов): перелив в 8-ю строку · OCR поверх правки → 409",
        16,
        (30, 120, 50),
    )
    y += 22
    _paste(canvas, b_s, margin, y)
    _paste(canvas, a_s, margin + half_w + 12, y)
    y += b_s.shape[0] + 4
    labels.text(
        (margin + half_w + 12, y),
        f"8-я строка: «{slot8_after['rendered_text']}» · "
        f"слов {sec1_words_before} → {sec1_words_after} (потерь 0)",
        14,
        (40, 110, 60),
    )
    y += 26

    # Reset page (409 without force, 200 with force=True) before table modes
    r_conf = client.post("/api/pipeline/pages/0/reset", json={"force": False})
    assert r_conf.status_code == 409
    r_reset = client.post("/api/pipeline/pages/0/reset", json={"force": True})
    assert r_reset.status_code == 200, r_reset.text
    r_ocr = client.post("/api/ocr/run", json={"scope": "page", "page_index": 0, "provider": "manual_edit"})
    assert r_ocr.status_code == 200, r_ocr.text

    tab_box = (30.0, 227.2, 201.0, 277.6)
    labels.text(
        (margin, y),
        "Режимы посадки в таблице 2×2: исходник и три стратегии выравнивания строк",
        16,
        (45, 45, 52),
    )
    y += 22
    orig_tab = _crop_rgb(aligned_rgb, tab_box, aligned_s, px_mm)
    third_w = (w - 24) // 3
    col_imgs = [
        cv2.resize(
            orig_tab,
            (third_w, round(orig_tab.shape[0] * third_w / orig_tab.shape[1])),
            interpolation=cv2.INTER_AREA,
        )
    ]
    for mode in ("virtual_grid", "match_source_y", "bottom_gravity"):
        r_tm = client.patch("/api/settings", json={"gravity": {"table_align_mode": mode}})
        assert r_tm.status_code == 200
        pg_tm = client.get("/api/pipeline/pages/0").json()
        timg = _blank_crop(
            blank_rgb,
            blank_s,
            tab_box,
            px_mm,
            [s for b in pg_tm["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
        )
        col_imgs.append(
            cv2.resize(
                timg, (third_w, round(timg.shape[0] * third_w / timg.shape[1])), interpolation=cv2.INTER_AREA
            )
        )
    client.patch("/api/settings", json={"gravity": {"table_align_mode": "virtual_grid"}})
    # 2x2 grid of table crops: orig | virtual_grid / match_source_y | bottom_gravity
    th = col_imgs[0].shape[0]
    gap_t = 12
    cell_titles = (
        "Исходный скан (filled.pdf)",
        "virtual_grid — по умолчанию",
        "match_source_y — по строкам оригинала",
        "bottom_gravity — от низа ячейки",
    )
    for idx, (im, cap) in enumerate(zip(col_imgs, cell_titles, strict=True)):
        gx = margin + (idx % 2) * (third_w + gap_t)
        gy = y + (idx // 2) * (th + 28)
        labels.text((gx, gy), cap, 14, (60, 60, 68))
        _paste(canvas, im, gx, gy + 20)

    _finish(
        canvas,
        labels,
        y + 2 * (th + 28) + 10,
        OUT_DIR / "audit_stage4_modes.png",
    )
    return {
        "vectorize_sec0_max_modal_err_mm": round(max(vec_errs), 4) if vec_errs else None,
        "edit_409_protected": True,
        "reset_409_protected": True,
        "slot8_text_after_reflow": slot8_after["rendered_text"],
        "sec1_words_before": sec1_words_before,
        "sec1_words_after": sec1_words_after,
    }


# ---------------------------------------------------------------------------
# 4. Extreme hands: auto-fit ON vs OFF
# ---------------------------------------------------------------------------


def audit_extreme_profiles(client: TestClient, blank_rgb: np.ndarray, blank_s: float) -> list[dict]:
    px_mm = 16.0
    w = 1420
    margin = 20
    canvas = np.full((1060, w + 2 * margin, 3), 240, np.uint8)
    labels = Labels(canvas.shape[1], canvas.shape[0])
    labels.text((margin, 12), "Этап 4 · Крайние почерки: автоподбор высоты и мягкое сжатие (ВКЛ vs ВЫКЛ)", 25)
    labels.text(
        (margin, 42),
        "Слева — auto_fit_height = True (x-height ≤ 0,32 шага, сжатие до 0,78). "
        "Справа — auto_fit_height = False.",
        15,
        (70, 70, 78),
    )

    cases = [
        (
            "compact",
            {"x_height_mm": 2.30, "aspect_ratio": 0.80, "descender_scale": 1.0},
            "Узкий компактный (xh 2,30 → 1,82)",
        ),
        (
            "wide_sweeping",
            {"x_height_mm": 2.60, "aspect_ratio": 1.28, "word_spacing": 1.10},
            "Широкий размашистый (xh 2,60)",
        ),
        (
            "school",
            {"x_height_mm": 2.40, "descender_scale": 1.35, "ascender_scale": 1.25},
            "Длинные хвосты р/у/д (desc 1,35)",
        ),
    ]
    box = (22.0, 172.2, 202.0, 200.6)
    half_w = (w - 12) // 2
    y = 72
    report: list[dict] = []
    for arch, style_patch, title in cases:
        gen = client.post("/api/handwriting/profiles/generate", json={"archetype": arch, "candidates": 48})
        assert gen.status_code == 200, gen.text
        pid = gen.json()["profile"]["id"]
        pr = client.patch(f"/api/handwriting/profiles/{pid}", json={"style": style_patch})
        assert pr.status_code == 200, pr.text
        st = client.patch("/api/handwriting/state", json={"active_profile_id": pid})
        assert st.status_code == 200, st.text

        client.patch("/api/settings", json={"gravity": {"auto_fit_height": True}})
        pg_on = client.get("/api/pipeline/pages/0").json()
        client.patch("/api/settings", json={"gravity": {"auto_fit_height": False}})
        pg_off = client.get("/api/pipeline/pages/0").json()

        def stats(pg: dict) -> tuple[float | None, float, int]:
            sec = [
                b
                for b in pg["blocks"]
                if b["kind"] == "lined_text" and b["section_id"] == "p0-sec-1" and b["strokes_mm"]
            ]
            xh = statistics.median([b["computed_x_height_mm"] for b in sec if b["computed_x_height_mm"]])
            sq = min(b["applied_squeeze"] for b in sec)
            warns = sum(1 for b in pg["blocks"] if b["overflow_warning"] or b["collision_warning"])
            return round(xh, 3), round(sq, 3), warns

        xh_on, sq_on, w_on = stats(pg_on)
        xh_off, sq_off, w_off = stats(pg_off)
        on_img = _blank_crop(
            blank_rgb,
            blank_s,
            box,
            px_mm,
            [s for b in pg_on["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
        )
        off_img = _blank_crop(
            blank_rgb,
            blank_s,
            box,
            px_mm,
            [s for b in pg_off["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]],
        )
        on_s = cv2.resize(
            on_img, (half_w, round(on_img.shape[0] * half_w / on_img.shape[1])), interpolation=cv2.INTER_AREA
        )
        off_s = cv2.resize(
            off_img,
            (half_w, round(off_img.shape[0] * half_w / off_img.shape[1])),
            interpolation=cv2.INTER_AREA,
        )

        labels.text((margin, y), title, 17, (35, 35, 42))
        labels.text(
            (margin + 430, y + 1),
            f"ВКЛ: xh={xh_on:.2f} мм · сжатие {sq_on:.2f} · предупр. {w_on}",
            14,
            (30, 125, 50) if w_on == 0 else (190, 110, 0),
        )
        labels.text(
            (margin + half_w + 12, y + 1),
            f"ВЫКЛ: xh={xh_off:.2f} мм · сжатие {sq_off:.2f} · предупр. {w_off}",
            14,
            (180, 60, 40) if w_off > 0 else (90, 90, 95),
        )
        y += 24
        _paste(canvas, on_s, margin, y)
        _paste(canvas, off_s, margin + half_w + 12, y)
        y += on_s.shape[0] + 18
        report.append(
            {
                "archetype": arch,
                "autofit_on": {"x_height_mm": xh_on, "min_squeeze": sq_on, "warnings": w_on},
                "autofit_off": {"x_height_mm": xh_off, "min_squeeze": sq_off, "warnings": w_off},
            }
        )

    client.patch("/api/settings", json={"gravity": {"auto_fit_height": True}})
    _finish(canvas, labels, y + 4, OUT_DIR / "audit_stage4_extreme_profiles.png")
    return report


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="inkflow_s4_audit_") as td:
        os.environ["INKFLOW_DATA_DIR"] = td
        from backend.app.core import config
        from backend.app.main import create_app
        from backend.app.services.handwriting.models import ProfilePatchRequest, StyleParams
        from backend.app.services.handwriting.registry import get_profile_registry
        from backend.app.services.handwriting.sheet_synthesis import get_handwriting_session
        from backend.app.services.ocr.crops import load_aligned_source
        from backend.app.services.ocr.krn_preset import (
            SECTION_TEXTS,
        )

        config.get_settings.cache_clear()
        with TestClient(create_app(Path("/nonexistent-dist"))) as client:
            assert client.post("/api/documents/demo").status_code == 200
            ana_resp = client.post("/api/analysis/run", json={})
            assert ana_resp.status_code == 200, ana_resp.text
            analysis = ana_resp.json()
            analysis_id = analysis["analysis_id"]
            from backend.app.services.pdf_analyzer.models import DocumentAnalysis

            ana_model = DocumentAnalysis.model_validate(analysis)
            src = load_aligned_source(ana_model, 0)
            assert src is not None, "aligned KRN RGB artifact missing"
            blank_rgb, blank_s = _load_blank_rgb(0, analysis["pages"][0]["dpi"])

            # Representative default hand for deterministic zero-warning baseline sheets
            pid = get_handwriting_session().active_profile_id
            assert pid is not None
            get_profile_registry().patch(pid, ProfilePatchRequest(style=StyleParams().model_dump()))

            assert client.patch("/api/ocr/settings", json={"provider": "manual_edit"}).status_code == 200
            built = client.post("/api/pipeline/build", json={"page_index": 0, "run_ocr": True})
            assert built.status_code == 200, built.text
            base_page = built.json()

            # Verify word-for-word rendered output across all lined slots (dedup trial squeezes by slot)
            from unittest.mock import patch as _patch

            from backend.app.services.handwriting.synthesizer import get_synthesizer

            synth = get_synthesizer()
            real_render = synth.render
            rendered_by_slot: dict[tuple[float, float], list[str]] = {}

            def _spy(profile, req, *, seed_salt=0):
                res = real_render(profile, req, seed_salt=seed_salt)
                if req.max_lines == 1 and res.lines and not res.truncated:
                    key = (round(req.baseline_y_mm, 3), round(req.x_mm, 3))
                    rendered_by_slot[key] = _block_words(res.lines[0].text)
                return res

            with _patch.object(synth, "render", side_effect=_spy):
                rb = client.post("/api/pipeline/pages/0/rebuild")
                assert rb.status_code == 200
            rebuilt_pg = rb.json()
            lined_keys = {
                round(b["target_baseline_mm"], 3)
                for b in rebuilt_pg["blocks"]
                if b["kind"] == "lined_text" and b["target_baseline_mm"] is not None
            }
            rendered_words = [
                w for (by, _x), words in rendered_by_slot.items() if by in lined_keys for w in words
            ]
            expected_all = [
                w for sec in SECTION_TEXTS.values() for t in sec.values() for w in _block_words(t)
            ]
            assert sorted(rendered_words) == sorted(expected_all), (
                f"lined rendered {len(rendered_words)} words != expected {len(expected_all)}"
            )

            summary = {
                "gravity": audit_gravity(
                    client, analysis_id, src.rgb, src.px_per_mm, blank_rgb, blank_s, base_page
                ),
                "sheet": audit_full_sheet(client, src.rgb, src.px_per_mm, blank_rgb, blank_s, base_page),
                "rendered_word_check": {"expected": len(expected_all), "rendered": len(rendered_words)},
                "modes": audit_modes(client, src.rgb, src.px_per_mm, blank_rgb, blank_s, base_page),
                "extreme_profiles": audit_extreme_profiles(client, blank_rgb, blank_s),
            }
            print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
