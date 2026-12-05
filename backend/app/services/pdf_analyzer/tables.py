"""Vector + raster table grid & cell detection with virtual writing lines."""

from __future__ import annotations

import fitz

from backend.app.services.pdf_analyzer.geometry import (
    SegmentMm,
    bbox_iou,
    cluster_parallel_segments,
    cluster_values,
    interval_overlap_1d,
)
from backend.app.services.pdf_analyzer.lines import detect_raster_segments, extract_vector_segments
from backend.app.services.pdf_analyzer.models import (
    BBoxMm,
    DetectedTable,
    TableCell,
    VirtualLine,
)
from backend.app.services.pdf_analyzer.render import PageRender, PrintedSpan


def _coverage_1d(
    segments: list[SegmentMm], start: float, end: float, pos: float, pos_tol: float = 0.7
) -> float:
    """Fraction of ``[start, end]`` covered by segments near ``pos``."""
    target = max(1e-6, end - start)
    intervals = sorted(
        (max(start, s.start), min(end, s.end))
        for s in segments
        if abs(s.pos - pos) <= pos_tol and interval_overlap_1d(start, end, s.start, s.end) > 0
    )
    if not intervals:
        return 0.0
    covered = 0.0
    cur_s, cur_e = intervals[0]
    for s, e in intervals[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            covered += cur_e - cur_s
            cur_s, cur_e = s, e
    covered += cur_e - cur_s
    return min(1.0, covered / target)


def _enclosed_cells(all_h: list[SegmentMm], all_v: list[SegmentMm]) -> list[BBoxMm]:
    """Find minimal enclosed orthogonal grid cells robust to illustration struts/noise."""
    long_h = [h for h in all_h if h.length >= 15.0]

    def crosses(v: SegmentMm, h: SegmentMm, tol: float = 1.0) -> bool:
        return (v.start - tol) <= h.pos <= (v.end + tol) and (h.start - tol) <= v.pos <= (h.end + tol)

    # Count T-junctions anywhere along the segment (robust to text touching border ends)
    grid_v = [v for v in all_v if v.length >= 8.0 and sum(1 for h in long_h if crosses(v, h, 1.0)) >= 2]
    if len(grid_v) < 2:
        return []
    grid_h = [h for h in long_h if sum(1 for v in grid_v if crosses(v, h, 0.8)) >= 2]
    if len(grid_h) < 2:
        return []

    y_levels: list[float] = [h.pos for h in grid_h]
    y_min, y_max = min(y_levels) - 0.8, max(y_levels) + 0.8
    for v in grid_v:
        for y_end in (v.start, v.end):
            if y_min <= y_end <= y_max:
                y_levels.append(y_end)

    xs = [sum(g) / len(g) for g in cluster_values([v.pos for v in grid_v], tol=0.8)]
    ys = [sum(g) / len(g) for g in cluster_values(y_levels, tol=0.8)]

    scored: list[tuple[float, float, BBoxMm]] = []
    for r1 in range(len(ys) - 1):
        for r2 in range(r1 + 1, len(ys)):
            y_top, y_bot = ys[r1], ys[r2]
            if y_bot - y_top < 3.5:
                continue
            if y_bot - y_top > 180.0:
                break
            for c1 in range(len(xs) - 1):
                for c2 in range(c1 + 1, len(xs)):
                    x_left, x_right = xs[c1], xs[c2]
                    if x_right - x_left < 15.0:
                        continue
                    if x_right - x_left > 205.0:
                        break
                    top_cov = _coverage_1d(all_h, x_left, x_right, y_top)
                    bot_cov = _coverage_1d(all_h, x_left, x_right, y_bot)
                    if min(top_cov, bot_cov) < 0.80:
                        continue
                    left_cov = _coverage_1d(all_v, y_top, y_bot, x_left)
                    right_cov = _coverage_1d(all_v, y_top, y_bot, x_right)
                    score = min(top_cov, bot_cov, left_cov, right_cov)
                    if score >= 0.80:
                        box: BBoxMm = (
                            round(x_left, 3),
                            round(y_top, 3),
                            round(x_right, 3),
                            round(y_bot, 3),
                        )
                        area = (x_right - x_left) * (y_bot - y_top)
                        scored.append((area, -score, box))

    cells: list[BBoxMm] = []
    for _, _, box in sorted(scored, key=lambda item: (item[0], item[1])):
        cx = 0.5 * (box[0] + box[2])
        cy = 0.5 * (box[1] + box[3])
        overlaps = any(
            bbox_iou(box, kept) > 0.30
            or (kept[0] + 0.5 < cx < kept[2] - 0.5 and kept[1] + 0.5 < cy < kept[3] - 0.5)
            or (
                box[0] + 0.5 < 0.5 * (kept[0] + kept[2]) < box[2] - 0.5
                and box[1] + 0.5 < 0.5 * (kept[1] + kept[3]) < box[3] - 0.5
            )
            for kept in cells
        )
        if not overlaps:
            cells.append(box)
    return cells


def detect_tables(
    page_index: int,
    page: fitz.Page | None,
    render: PageRender,
    printed_spans: list[PrintedSpan],
    line_step_mm: float | None,
) -> tuple[list[DetectedTable], list[SegmentMm]]:
    vec_h_raw, vec_v_raw = extract_vector_segments(page, min_len_mm=4.0)
    ras_h_raw, ras_v_raw = detect_raster_segments(render, min_h_mm=12.0, min_v_mm=6.0)

    vec_h = cluster_parallel_segments(vec_h_raw, pos_tol_mm=0.45)
    vec_v = cluster_parallel_segments(vec_v_raw, pos_tol_mm=0.45)
    ras_h = cluster_parallel_segments(ras_h_raw, pos_tol_mm=0.55)
    ras_v = cluster_parallel_segments(ras_v_raw, pos_tol_mm=0.55)

    all_h = cluster_parallel_segments(vec_h + ras_h, pos_tol_mm=0.55)
    all_v = cluster_parallel_segments(vec_v + ras_v, pos_tol_mm=0.55)

    raw_cells = _enclosed_cells(all_h, all_v)
    if not raw_cells:
        return [], []

    # Connected components of edge-adjacent cells form tables
    n = len(raw_cells)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    for i in range(n):
        a = raw_cells[i]
        for j in range(i + 1, n):
            b = raw_cells[j]
            share_v = (abs(a[2] - b[0]) <= 0.9 or abs(b[2] - a[0]) <= 0.9) and interval_overlap_1d(
                a[1], a[3], b[1], b[3]
            ) >= 0.5 * min(a[3] - a[1], b[3] - b[1])
            share_h = (abs(a[3] - b[1]) <= 0.9 or abs(b[3] - a[1]) <= 0.9) and interval_overlap_1d(
                a[0], a[2], b[0], b[2]
            ) >= 0.5 * min(a[2] - a[0], b[2] - b[0])
            if share_v or share_h:
                union(i, j)

    grouped: dict[int, list[BBoxMm]] = {}
    for i, cell in enumerate(raw_cells):
        grouped.setdefault(find(i), []).append(cell)

    has_vector = bool(vec_v and vec_h)
    has_raster = bool(ras_v and ras_h)
    source = "hybrid" if has_vector and has_raster else ("vector" if has_vector else "raster")
    step = line_step_mm or 5.68

    tables: list[DetectedTable] = []
    for t_idx, cells in enumerate(grouped.values()):
        table_id = f"p{page_index}-table-{t_idx}"
        cell_ys = sorted({round(c[1], 1) for c in cells} | {round(c[3], 1) for c in cells})
        cell_xs = sorted({round(c[0], 1) for c in cells} | {round(c[2], 1) for c in cells})
        row_count = max(1, len(cell_ys) - 1)
        col_count = max(1, len(cell_xs) - 1)

        heights = [cell_ys[i + 1] - cell_ys[i] for i in range(len(cell_ys) - 1)]
        header_row_present = len(heights) >= 2 and heights[0] <= 12.0 and heights[1] >= heights[0] * 1.6

        table_cells: list[TableCell] = []
        for box in sorted(cells, key=lambda b: (round(b[1], 1), round(b[0], 1))):
            row_idx = min(range(len(cell_ys) - 1), key=lambda i: abs(cell_ys[i] - box[1]))
            col_idx = min(range(len(cell_xs) - 1), key=lambda i: abs(cell_xs[i] - box[0]))
            inside_spans = [
                sp
                for sp in printed_spans
                if box[0] - 0.5 <= (sp.bbox_mm[0] + sp.bbox_mm[2]) / 2 <= box[2] + 0.5
                and box[1] - 0.5 <= (sp.bbox_mm[1] + sp.bbox_mm[3]) / 2 <= box[3] + 0.5
            ]
            is_header = header_row_present and row_idx == 0
            if (
                not header_row_present
                and row_idx == 0
                and len(cells) == col_count
                and inside_spans
                and (box[3] - box[1]) <= 10.0
            ):
                is_header = True
            header_text = " ".join(sp.text for sp in inside_spans) if is_header and inside_spans else None

            virtual_lines: list[VirtualLine] = []
            if not is_header and (box[3] - box[1]) >= 6.0:
                x_pad = 2.2
                y = box[1] + max(4.6, step * 0.92)
                row_i = 0
                while y <= box[3] - 2.0:
                    virtual_lines.append(
                        VirtualLine(
                            x0_mm=round(box[0] + x_pad, 3),
                            x1_mm=round(box[2] - x_pad, 3),
                            y_bottom_mm=round(y, 3),
                            row_index=row_i,
                        )
                    )
                    row_i += 1
                    y += step

            table_cells.append(
                TableCell(
                    id=f"{table_id}-r{row_idx}c{col_idx}",
                    table_id=table_id,
                    row=row_idx,
                    col=col_idx,
                    bbox_mm=box,
                    is_header=is_header,
                    header_text=header_text,
                    virtual_lines=virtual_lines,
                )
            )

        x0 = min(c[0] for c in cells)
        y0 = min(c[1] for c in cells)
        x1 = max(c[2] for c in cells)
        y1 = max(c[3] for c in cells)
        title_spans = [
            sp
            for sp in printed_spans
            if (y0 - 8.5) <= sp.bbox_mm[3] <= (y0 + 0.8)
            and (x0 - 10.0) <= (sp.bbox_mm[0] + sp.bbox_mm[2]) / 2 <= (x1 + 10.0)
        ]
        title = " ".join(sp.text for sp in title_spans) if title_spans else None

        tables.append(
            DetectedTable(
                id=table_id,
                page_index=page_index,
                bbox_mm=(x0, y0, x1, y1),
                source=source,  # type: ignore[arg-type]
                rows=row_count,
                cols=col_count,
                title=title,
                cells=table_cells,
            )
        )

    table_h_segments = [
        SegmentMm(start=t.bbox_mm[0], end=t.bbox_mm[2], pos=y, source="vector")
        for t in tables
        for y in {round(c.bbox_mm[1], 2) for c in t.cells} | {round(c.bbox_mm[3], 2) for c in t.cells}
    ]
    return tables, table_h_segments
