"""Unified 3-source printed writing-line detector (underscores + vectors + OpenCV raster)."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

import cv2
import fitz
import numpy as np

from backend.app.core.config import pt_to_mm
from backend.app.services.pdf_analyzer.geometry import (
    SegmentMm,
    cluster_parallel_segments,
    estimate_dominant_step,
    interval_overlap_1d,
)
from backend.app.services.pdf_analyzer.models import DetectedLine, LineSource
from backend.app.services.pdf_analyzer.render import PageRender


@dataclass
class UnderscoreCandidate:
    x0_mm: float
    x1_mm: float
    y_est_mm: float
    label_prefix: str | None


def _px_to_mm(px: float, s: float) -> float:
    return round(px / s, 4)


def refine_rule_on_raster(
    render: PageRender,
    x0_mm: float,
    x1_mm: float,
    y_est_mm: float,
    search_up_mm: float = 2.6,
    search_down_mm: float = 1.6,
) -> tuple[float, float, float, bool]:
    """Snap PDF bbox estimate to the exact visual horizontal rule on rendered pixels."""
    s = render.px_per_mm
    h, w = render.gray.shape
    mid_x = int(((x0_mm + x1_mm) * 0.5) * s)
    r0 = max(0, int((y_est_mm - search_up_mm) * s))
    r1 = min(h, int((y_est_mm + search_down_mm) * s) + 1)
    inner_c0 = max(0, int((x0_mm + 3.0) * s))
    inner_c1 = min(w, int((x1_mm - 3.0) * s))
    if r1 - r0 < 2 or inner_c1 - inner_c0 < 10:
        return x0_mm, x1_mm, y_est_mm, False

    strip = render.gray[r0:r1, inner_c0:inner_c1]
    dark = strip < 205
    coverage = dark.mean(axis=1)
    best_rel = int(np.argmax(coverage))
    if coverage[best_rel] < 0.70:
        return x0_mm, x1_mm, y_est_mm, False

    lo = best_rel
    hi = best_rel
    while lo > 0 and coverage[lo - 1] >= 0.70:
        lo -= 1
    while hi + 1 < len(coverage) and coverage[hi + 1] >= 0.70:
        hi += 1
    band_rows = np.arange(lo, hi + 1, dtype=np.float64)
    weights = coverage[lo : hi + 1].astype(np.float64) + 1e-6
    y_px = r0 + float(np.sum(band_rows * weights) / np.sum(weights))
    y_mm = _px_to_mm(y_px + 0.5, s)

    # Extend left/right from centre along the peak rows to get true visual x extents
    r_lo = r0 + lo
    r_hi = r0 + hi + 1
    c_search0 = max(0, int((x0_mm - 1.2) * s))
    c_search1 = min(w, int((x1_mm + 1.2) * s))
    row_dark = (render.gray[r_lo:r_hi, c_search0:c_search1] < 205).any(axis=0)
    mid_rel = min(max(0, mid_x - c_search0), len(row_dark) - 1)
    if row_dark[mid_rel]:
        left = mid_rel
        right = mid_rel
        gap = 0
        while left > 0 and gap <= 1:
            left -= 1
            gap = 0 if row_dark[left] else gap + 1
        left += gap
        gap = 0
        while right < len(row_dark) - 1 and gap <= 1:
            right += 1
            gap = 0 if row_dark[right] else gap + 1
        right -= gap
        new_x0 = _px_to_mm(c_search0 + left, s)
        new_x1 = _px_to_mm(c_search0 + right + 1, s)
        if (new_x1 - new_x0) >= 0.75 * (x1_mm - x0_mm):
            x0_mm, x1_mm = max(x0_mm - 1.2, new_x0), min(x1_mm + 1.2, new_x1)

    return round(x0_mm, 4), round(x1_mm, 4), y_mm, True


def detect_underscore_candidates(page: fitz.Page | None) -> list[UnderscoreCandidate]:
    """Find runs of ``_____`` characters in the PDF text layer at char precision."""
    if page is None:
        return []
    candidates: list[UnderscoreCandidate] = []
    raw = page.get_text("rawdict")
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            chars: list[dict] = []
            for span in line.get("spans", []):
                chars.extend(span.get("chars", []))
            if not chars:
                continue
            run_start: int | None = None
            for idx in range(len(chars) + 1):
                is_under = idx < len(chars) and chars[idx].get("c") == "_"
                if is_under and run_start is None:
                    run_start = idx
                elif not is_under and run_start is not None:
                    run = chars[run_start:idx]
                    if len(run) >= 4:
                        x0 = pt_to_mm(min(c["bbox"][0] for c in run))
                        x1 = pt_to_mm(max(c["bbox"][2] for c in run))
                        if x1 - x0 >= 12.0:
                            prefix = "".join(c.get("c", "") for c in chars[:run_start]).strip(" _")
                            y_est = pt_to_mm(max(c["bbox"][3] for c in run))
                            # TNR underscore glyph sits ~0.55 mm below span baseline;
                            # span bbox bottom is ~0.9 mm below the visual rule.
                            candidates.append(
                                UnderscoreCandidate(
                                    x0_mm=x0,
                                    x1_mm=x1,
                                    y_est_mm=y_est - 0.75,
                                    label_prefix=prefix or None,
                                )
                            )
                    run_start = None
    return candidates


def extract_vector_segments(
    page: fitz.Page | None, min_len_mm: float = 8.0
) -> tuple[list[SegmentMm], list[SegmentMm]]:
    """Horizontal and vertical line/rect edges from ``page.get_drawings()`` in mm."""
    if page is None:
        return [], []
    horizontal: list[SegmentMm] = []
    vertical: list[SegmentMm] = []

    def add_segment(x0: float, y0: float, x1: float, y1: float) -> None:
        length = float(np.hypot(x1 - x0, y1 - y0))
        if length < min_len_mm:
            return
        if abs(y1 - y0) <= 0.25:
            horizontal.append(
                SegmentMm(start=min(x0, x1), end=max(x0, x1), pos=0.5 * (y0 + y1), source="vector")
            )
        elif abs(x1 - x0) <= 0.25:
            vertical.append(
                SegmentMm(start=min(y0, y1), end=max(y0, y1), pos=0.5 * (x0 + x1), source="vector")
            )

    for drawing in page.get_drawings():
        for item in drawing.get("items", []):
            op = item[0]
            if op == "l":
                p1, p2 = item[1], item[2]
                add_segment(pt_to_mm(p1.x), pt_to_mm(p1.y), pt_to_mm(p2.x), pt_to_mm(p2.y))
            elif op == "re":
                r = item[1]
                x0, y0, x1, y1 = (pt_to_mm(v) for v in (r.x0, r.y0, r.x1, r.y1))
                add_segment(x0, y0, x1, y0)
                add_segment(x0, y1, x1, y1)
                add_segment(x0, y0, x0, y1)
                add_segment(x1, y0, x1, y1)
            elif op == "qu":
                q = item[1]
                pts = [
                    (pt_to_mm(q.ul.x), pt_to_mm(q.ul.y)),
                    (pt_to_mm(q.ur.x), pt_to_mm(q.ur.y)),
                    (pt_to_mm(q.lr.x), pt_to_mm(q.lr.y)),
                    (pt_to_mm(q.ll.x), pt_to_mm(q.ll.y)),
                ]
                for i in range(4):
                    a, b = pts[i], pts[(i + 1) % 4]
                    add_segment(a[0], a[1], b[0], b[1])
    return horizontal, vertical


def detect_raster_segments(
    render: PageRender, min_h_mm: float = 12.0, min_v_mm: float = 8.0
) -> tuple[list[SegmentMm], list[SegmentMm]]:
    """Morphological horizontal/vertical rule extraction for scanned/raster templates."""
    s = render.px_per_mm
    adaptive = cv2.adaptiveThreshold(
        render.gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 35, 14
    )
    _, dark_global = cv2.threshold(render.gray, 175, 255, cv2.THRESH_BINARY_INV)
    binary = cv2.bitwise_or(adaptive, dark_global)

    kw = max(9, round(5.0 * s))
    kh = max(9, round(5.0 * s))
    h_open = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1)))
    v_open = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kh)))

    horizontal: list[SegmentMm] = []
    n_h, _, stats_h, cent_h = cv2.connectedComponentsWithStats(h_open, connectivity=8)
    for i in range(1, n_h):
        x, y, w, h, area = stats_h[i]
        w_mm, h_mm = w / s, h / s
        if w_mm >= min_h_mm and h_mm <= 3.2 and area / max(1, w * h) >= 0.40:
            horizontal.append(
                SegmentMm(
                    start=_px_to_mm(x, s),
                    end=_px_to_mm(x + w, s),
                    pos=_px_to_mm(cent_h[i][1] + 0.5, s),
                    source="raster",
                    weight=w_mm,
                )
            )

    vertical: list[SegmentMm] = []
    n_v, _, stats_v, cent_v = cv2.connectedComponentsWithStats(v_open, connectivity=8)
    for i in range(1, n_v):
        x, y, w, h, area = stats_v[i]
        w_mm, h_mm = w / s, h / s
        if h_mm >= min_v_mm and w_mm <= 3.2 and area / max(1, w * h) >= 0.40:
            vertical.append(
                SegmentMm(
                    start=_px_to_mm(y, s),
                    end=_px_to_mm(y + h, s),
                    pos=_px_to_mm(cent_v[i][0] + 0.5, s),
                    source="raster",
                    weight=h_mm,
                )
            )

    # Hough pass catches slightly tilted scanned rules broken by skew
    lines_p = cv2.HoughLinesP(
        h_open,
        rho=1,
        theta=np.pi / 720.0,
        threshold=max(20, int(10.0 * s)),
        minLineLength=max(30, int(min_h_mm * s)),
        maxLineGap=max(4, int(2.0 * s)),
    )
    if lines_p is not None:
        for x1, y1, x2, y2 in lines_p[:, 0, :]:
            dx_mm = abs(x2 - x1) / s
            dy_mm = abs(y2 - y1) / s
            if dx_mm >= min_h_mm and dy_mm <= max(0.6, dx_mm * 0.025):
                horizontal.append(
                    SegmentMm(
                        start=_px_to_mm(min(x1, x2), s),
                        end=_px_to_mm(max(x1, x2) + 1, s),
                        pos=_px_to_mm(0.5 * (y1 + y2) + 0.5, s),
                        source="raster",
                        weight=dx_mm * 0.5,
                    )
                )
    return horizontal, vertical


def detect_writing_lines(
    page_index: int,
    page: fitz.Page | None,
    render: PageRender,
    table_h_segments: list[SegmentMm] | None = None,
) -> tuple[list[DetectedLine], float | None]:
    """Combine all 3 sources, exclude table borders, group into sections."""
    table_h_segments = table_h_segments or []
    vec_h_raw, _ = extract_vector_segments(page)
    ras_h_raw, _ = detect_raster_segments(render)
    vec_h = cluster_parallel_segments(vec_h_raw, pos_tol_mm=0.45)
    ras_h = cluster_parallel_segments(ras_h_raw, pos_tol_mm=0.55)

    def is_table_border(start: float, end: float, pos: float) -> bool:
        return any(
            abs(pos - t.pos) <= 0.75
            and interval_overlap_1d(start, end, t.start, t.end) >= 0.55 * min(end - start, t.end - t.start)
            for t in table_h_segments
        )

    lines: list[DetectedLine] = []
    for cand in detect_underscore_candidates(page):
        x0, x1, y, raster_ok = refine_rule_on_raster(render, cand.x0_mm, cand.x1_mm, cand.y_est_mm)
        sources = ["underscore"] + (["raster"] if raster_ok else [])
        if any(abs(y - v.pos) <= 0.7 for v in vec_h):
            sources.append("vector")
        lines.append(
            DetectedLine(
                id=f"p{page_index}-line-{len(lines)}",
                page_index=page_index,
                x0_mm=x0,
                x1_mm=x1,
                y_bottom_mm=y,
                source="hybrid" if len(sources) > 1 else "underscore",
                sources=sources,
                confidence=0.99 if raster_ok else 0.92,
                label_prefix=cand.label_prefix,
            )
        )

    # Merge vector & raster rules not already represented by underscore candidates
    all_other = cluster_parallel_segments(vec_h + ras_h, pos_tol_mm=0.55)
    for seg in all_other:
        length = seg.end - seg.start
        if length < 18.0 or seg.pos < 15.0:
            continue
        if any(
            abs(seg.pos - ln.y_bottom_mm) <= 0.75
            and interval_overlap_1d(seg.start, seg.end, ln.x0_mm, ln.x1_mm)
            >= 0.45 * min(length, ln.x1_mm - ln.x0_mm)
            for ln in lines
        ):
            continue
        if is_table_border(seg.start, seg.end, seg.pos):
            continue
        x0, x1, y, raster_ok = refine_rule_on_raster(render, seg.start, seg.end, seg.pos, 1.2, 1.2)
        src_set = {"vector", "raster"} if seg.source == "hybrid" else {seg.source}
        if raster_ok:
            src_set.add("raster")
        src_list = sorted(src_set)
        source: LineSource = "hybrid" if len(src_list) > 1 else src_list[0]  # type: ignore[assignment]
        conf = 0.95 if len(src_list) > 1 else (0.86 if "vector" in src_list else 0.78)
        lines.append(
            DetectedLine(
                id=f"p{page_index}-line-{len(lines)}",
                page_index=page_index,
                x0_mm=x0,
                x1_mm=x1,
                y_bottom_mm=y,
                source=source,
                sources=src_list,
                confidence=conf,
            )
        )

    lines.sort(key=lambda ln: (ln.y_bottom_mm, ln.x0_mm))
    for idx, ln in enumerate(lines):
        ln.id = f"p{page_index}-line-{idx}"

    dominant_step = estimate_dominant_step([ln.y_bottom_mm for ln in lines])
    if lines:
        section_num = 0
        lines[0].section_id = f"p{page_index}-sec-{section_num}"
        lines[0].row_in_section = 0
        for prev, cur in pairwise(lines):
            dy = cur.y_bottom_mm - prev.y_bottom_mm
            same_section = (
                dominant_step is not None
                and abs(dy - dominant_step) <= 0.75
                and abs(cur.x0_mm - prev.x0_mm) <= 40.0
            )
            if not same_section:
                section_num += 1
                cur.row_in_section = 0
            else:
                cur.row_in_section = prev.row_in_section + 1
            cur.section_id = f"p{page_index}-sec-{section_num}"

    return lines, dominant_step
