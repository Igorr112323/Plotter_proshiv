"""Synthetic demo fixtures matching the real-world PDF structure from the spec.

Generates:
- ``blank.pdf``: native vector+text A4 PDF with Times-compatible Cyrillic text,
  ``_____`` writing lines at a 5.68 mm step, a colour illustration containing a
  *blue* mower frame (regression trap for naive blue-ink segmentation), and a
  2-column "Регулировки" table (x = 32.1 / 115.0 / 199.5 mm, y = 221.6..273.3 mm).
- ``filled.pdf``: pure raster A4 PDF (single JPEG ~2679x3789 px @ ~324 DPI, no
  text layer) with simulated blue ballpoint strokes floating ~1.0 mm above
  printed baselines, free table text, short labels and hand-drawn callouts.
"""

from __future__ import annotations

import contextlib
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import fitz
import numpy as np

from backend.app.core.config import mm_to_pt
from backend.app.services.fonts import get_serif_font

LINE_STEP_MM = 5.68
DEMO_DPI = 324


@dataclass(frozen=True)
class DemoArtifacts:
    blank_pdf: Path
    filled_pdf: Path
    line_baselines_mm: tuple[float, ...]


def _draw_mower_illustration(page: fitz.Page) -> int:
    """Draw colour mower scheme including a blue frame; returns vector line count."""
    # Illustration bounding area in mm: x=108..198, y=24..86
    shape = page.new_shape()
    lines = 0

    # Green body
    body = fitz.Rect(mm_to_pt(124), mm_to_pt(52), mm_to_pt(180), mm_to_pt(68))
    shape.draw_rect(body)
    shape.finish(color=(0.2, 0.45, 0.15), fill=(0.45, 0.72, 0.32), width=1.2)

    # Red engine cover
    engine = fitz.Rect(mm_to_pt(142), mm_to_pt(40), mm_to_pt(166), mm_to_pt(53))
    shape.draw_rect(engine)
    shape.finish(color=(0.65, 0.15, 0.12), fill=(0.86, 0.32, 0.25), width=1.0)

    # Blue mower frame — deliberately blue like ballpoint ink
    blue = (0.16, 0.32, 0.72)
    p0 = fitz.Point(mm_to_pt(118), mm_to_pt(68))
    p1 = fitz.Point(mm_to_pt(186), mm_to_pt(68))
    p2 = fitz.Point(mm_to_pt(190), mm_to_pt(74))
    p3 = fitz.Point(mm_to_pt(116), mm_to_pt(74))
    for a, b in ((p0, p1), (p1, p2), (p2, p3), (p3, p0)):
        shape.draw_line(a, b)
        lines += 1
    shape.finish(color=blue, fill=None, width=2.2)

    # Handle
    shape.draw_line(
        fitz.Point(mm_to_pt(176), mm_to_pt(52)),
        fitz.Point(mm_to_pt(193), mm_to_pt(30)),
    )
    shape.draw_line(
        fitz.Point(mm_to_pt(188), mm_to_pt(30)),
        fitz.Point(mm_to_pt(196), mm_to_pt(30)),
    )
    shape.finish(color=(0.15, 0.15, 0.15), width=1.6)
    lines += 2

    # Wheels
    for cx in (128, 176):
        shape.draw_circle(fitz.Point(mm_to_pt(cx), mm_to_pt(74)), mm_to_pt(5.5))
        shape.finish(color=(0.1, 0.1, 0.1), fill=(0.25, 0.25, 0.28), width=1.2)

    shape.commit()
    return lines


def _build_blank_pdf(blank_path: Path) -> tuple[float, ...]:
    doc = fitz.open()
    page = doc.new_page(width=mm_to_pt(210.0), height=mm_to_pt(297.0))
    regular_path = str(get_serif_font())
    bold_path = str(get_serif_font(bold=True))
    page.insert_font(fontname="TNR", fontfile=regular_path)
    page.insert_font(fontname="TNRB", fontfile=bold_path)

    def text(x_mm: float, baseline_y_mm: float, s: str, size: float = 10.5, bold: bool = False) -> None:
        page.insert_text(
            fitz.Point(mm_to_pt(x_mm), mm_to_pt(baseline_y_mm)),
            s,
            fontname="TNRB" if bold else "TNR",
            fontsize=size,
            color=(0.08, 0.08, 0.09),
        )

    text(18, 14, "КАРТА ТЕХНИЧЕСКОГО ОСМОТРА И РЕГУЛИРОВКИ", size=12, bold=True)
    text(18, 19.5, "Машина косилочная роторная КРН-2.1 · Лист 1 из 1", size=9.5)

    vector_lines = _draw_mower_illustration(page)

    # Printed legend with short labels before dash (type: short_label)
    for idx, caption in enumerate(("нож режущего аппарата", "рама навески", "карданная передача"), start=1):
        y = 92.0 + (idx - 1) * LINE_STEP_MM
        text(118, y, f"  – {caption}", size=10)

    # Lined sections built from underscore characters in the TEXT layer
    sections = [
        ("Назначение:", 18.0, 28.0, 3),
        ("Агрегатирование:", 18.0, 49.0, 2),
        ("Процесс работы:", 18.0, 65.0, 3),
    ]
    baselines: list[float] = []
    for title, x0, y_start, rows in sections:
        text(x0, y_start, title, size=10.5, bold=True)
        for row in range(rows):
            yb = round(y_start + LINE_STEP_MM * (row + 1), 2)
            # Underscore run spanning x0 .. 103 mm in the text layer
            underscores = "_" * 56
            text(x0, yb, underscores, size=10.5)
            baselines.append(yb)

    # Additional full-width notes block
    text(18, 106.0, "Техническое обслуживание и замечания:", size=10.5, bold=True)
    for row in range(12):
        yb = round(106.0 + LINE_STEP_MM * (row + 1), 2)
        text(18, yb, "_" * 108, size=10.5)
        baselines.append(yb)

    # "Регулировки" table: x = 32.1 .. 115.0 .. 199.5 mm, y = 221.6 .. 273.3 mm
    text(32.1, 217.5, "Регулировки:", size=11, bold=True)
    x_cols = (32.1, 115.0, 199.5)
    y_top = 221.6
    y_bottom = 273.3
    row_h = (y_bottom - y_top) / 6
    shape = page.new_shape()
    # 7 horizontal + 3 vertical + 5 inner row splitters = 15 lines -> 6 + 15 + 4 = 25
    for r in range(7):
        y = y_top + r * row_h
        shape.draw_line(
            fitz.Point(mm_to_pt(x_cols[0]), mm_to_pt(y)), fitz.Point(mm_to_pt(x_cols[2]), mm_to_pt(y))
        )
        vector_lines += 1
    for x in x_cols:
        shape.draw_line(fitz.Point(mm_to_pt(x), mm_to_pt(y_top)), fitz.Point(mm_to_pt(x), mm_to_pt(y_bottom)))
        vector_lines += 1
    for r in range(1, 6):
        y = y_top + r * row_h + row_h * 0.5
        shape.draw_line(
            fitz.Point(mm_to_pt(x_cols[1]), mm_to_pt(y)), fitz.Point(mm_to_pt(x_cols[2]), mm_to_pt(y))
        )
        vector_lines += 1
    shape.finish(color=(0.15, 0.15, 0.15), width=0.7)
    shape.commit()

    text(34.0, y_top + 5.5, "Узел / параметр", size=9.5, bold=True)
    text(117.0, y_top + 5.5, "Значение / примечание", size=9.5, bold=True)

    # Footer rule: 25 vector lines total (6 illustration + 15 table + 4 footer)
    foot = page.new_shape()
    for k in range(4):
        y = 279.0 + k * 2.5
        foot.draw_line(fitz.Point(mm_to_pt(32.1), mm_to_pt(y)), fitz.Point(mm_to_pt(199.5), mm_to_pt(y)))
    foot.finish(color=(0.35, 0.35, 0.35), width=0.5)
    foot.commit()

    doc.set_metadata({"title": "InkFlow Demo Blank", "creator": "InkFlow Studio"})
    with contextlib.suppress(Exception):
        doc.subset_fonts()
    doc.save(blank_path, deflate=True, garbage=3)
    doc.close()
    return tuple(baselines)


def _draw_hand_stroke(
    canvas: np.ndarray,
    pts_mm: list[tuple[float, float]],
    rng: np.random.Generator,
    scale: float,
) -> None:
    """Draw a slightly irregular blue ballpoint polyline on the raster canvas."""
    pts = np.array([(x * scale, y * scale) for x, y in pts_mm], dtype=np.float64)
    dense: list[tuple[float, float]] = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        dist = float(np.linalg.norm(b - a))
        steps = max(2, int(dist / 2.2))
        phase = rng.uniform(0, math.tau)
        for t in np.linspace(0.0, 1.0, steps, endpoint=False):
            p = a * (1 - t) + b * t
            wobble = math.sin(t * math.pi) * math.sin(t * 6.0 + phase) * 0.9
            dense.append((float(p[0]), float(p[1] + wobble)))
    dense.append((float(pts[-1][0]), float(pts[-1][1])))
    arr = np.array(dense, dtype=np.int32)
    # Outer ink halo RGB ~ (78,100,175) and darker core ~ (37,63,149)
    cv2.polylines(canvas, [arr], False, (175, 100, 78), thickness=5, lineType=cv2.LINE_AA)
    cv2.polylines(canvas, [arr], False, (149, 63, 37), thickness=2, lineType=cv2.LINE_AA)


def _draw_scribble_word(
    canvas: np.ndarray,
    x_mm: float,
    baseline_y_mm: float,
    length_mm: float,
    rng: np.random.Generator,
    scale: float,
    x_height_mm: float = 2.5,
) -> None:
    """Connected cursive-like wave with ascenders/descenders (placeholder handwriting)."""
    pts: list[tuple[float, float]] = []
    x = x_mm
    step = 0.42
    slant = 0.32
    while x < x_mm + length_mm:
        t = (x - x_mm) / 2.1 * math.pi
        y = baseline_y_mm - x_height_mm * 0.5 - math.sin(t) * x_height_mm * 0.48
        x_s = x + (baseline_y_mm - y) * slant
        pts.append((x_s, y))
        x += step
    # Occasional ascender / descender loops
    if len(pts) > 12 and rng.random() < 0.8:
        idx = int(rng.integers(3, len(pts) - 3))
        bx, by = pts[idx]
        pts[idx : idx + 1] = [
            (bx - 0.4, by - 1.9),
            (bx + 0.3, by - 2.4),
            (bx + 0.5, by),
        ]
    _draw_hand_stroke(canvas, pts, rng, scale)


def _build_filled_pdf(blank_path: Path, filled_path: Path, baselines_mm: tuple[float, ...]) -> None:
    src = fitz.open(blank_path)
    page = src[0]
    pix = page.get_pixmap(dpi=DEMO_DPI, alpha=False)
    scale = pix.width / 210.0  # px per mm (~12.75)
    canvas = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()
    canvas = cv2.cvtColor(canvas, cv2.COLOR_RGB2BGR)
    src.close()

    rng = np.random.default_rng(20261205)
    # Original handwriting floats ~1.0 mm ABOVE the printed baseline (tests Baseline Gravity)
    float_above_mm = 1.05
    for i, yb in enumerate(baselines_mm):
        if i >= 14:
            break
        x = 19.5 + float(rng.uniform(0.0, 1.8))
        end_x = 96.0 if i < 8 else 182.0
        while x < end_x:
            word_len = float(rng.uniform(7.0, 19.0))
            _draw_scribble_word(canvas, x, yb - float_above_mm, word_len, rng, scale)
            x += word_len + float(rng.uniform(1.8, 3.2))

    # Short labels (digits 1, 2, 3) before printed dashes in legend
    for idx in range(3):
        y = 92.0 + idx * LINE_STEP_MM - 0.8
        x0 = 114.6
        strokes = [
            [(x0 - 0.4, y - 1.4), (x0 + 0.2, y - 2.5), (x0, y)],
        ]
        if idx == 1:
            strokes = [[(x0 - 0.8, y - 2.2), (x0 + 0.6, y - 2.5), (x0 - 0.7, y), (x0 + 0.9, y)]]
        elif idx == 2:
            strokes = [[(x0 - 0.8, y - 2.2), (x0 + 0.7, y - 2.3), (x0 - 0.2, y - 1.2), (x0 + 0.8, y)]]
        for st in strokes:
            _draw_hand_stroke(canvas, st, rng, scale)

    # Hand-drawn callout lines (callout_drawing) pointing to mower parts
    callouts = [
        [(108.0, 42.0), (118.0, 46.0), (132.0, 58.0), (129.5, 56.5), (132.0, 58.0), (130.5, 59.5)],
        [(108.0, 68.0), (113.0, 70.5), (120.0, 71.5), (118.0, 70.0), (120.0, 71.5), (118.2, 73.0)],
    ]
    for st in callouts:
        _draw_hand_stroke(canvas, st, rng, scale)

    # Free multi-line text inside table cells (table_text)
    for r in range(1, 6):
        cell_top = 221.6 + r * (273.3 - 221.6) / 6
        for line in range(2):
            yb = cell_top + 4.2 + line * 4.6
            _draw_scribble_word(canvas, 34.2, yb, 26.0 + r * 4.0, rng, scale, x_height_mm=2.1)
            _draw_scribble_word(canvas, 117.2, yb, 38.0, rng, scale, x_height_mm=2.1)

    # Subtle camera/JPEG illumination & noise
    noise = rng.normal(0, 1.4, canvas.shape).astype(np.float32)
    canvas = np.clip(canvas.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    ok, encoded = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    if not ok:
        raise RuntimeError("Failed to encode demo filled scan")

    out = fitz.open()
    out_page = out.new_page(width=mm_to_pt(210.0), height=mm_to_pt(297.0))
    out_page.insert_image(out_page.rect, stream=encoded.tobytes())
    out.set_metadata({"title": "InkFlow Demo Filled (Raster)", "creator": "InkFlow Studio"})
    out.save(filled_path, deflate=True)
    out.close()


def generate_demo_pair(target_dir: Path) -> DemoArtifacts:
    target_dir.mkdir(parents=True, exist_ok=True)
    blank_path = target_dir / "blank.pdf"
    filled_path = target_dir / "filled.pdf"
    baselines = _build_blank_pdf(blank_path)
    _build_filled_pdf(blank_path, filled_path, baselines)
    return DemoArtifacts(blank_pdf=blank_path, filled_pdf=filled_path, line_baselines_mm=baselines)
