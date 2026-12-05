"""Group handwriting components and classify into lined_text / table_text / short_label / callout_drawing."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from backend.app.services.pdf_analyzer.centerline import (
    morphology_bridge_gaps,
    trace_binary_centerlines,
)
from backend.app.services.pdf_analyzer.geometry import bbox_union, interval_overlap_1d, point_in_bbox
from backend.app.services.pdf_analyzer.models import (
    BBoxMm,
    BlockKind,
    BlockLine,
    DetectedLine,
    DetectedTable,
    HandwritingBlock,
    TableCell,
)
from backend.app.services.pdf_analyzer.render import PrintedSpan


@dataclass
class ComponentInfo:
    label: int
    bbox_mm: BBoxMm
    pixel_count: int
    raw_labels: set[int]

    @property
    def width_mm(self) -> float:
        return self.bbox_mm[2] - self.bbox_mm[0]

    @property
    def height_mm(self) -> float:
        return self.bbox_mm[3] - self.bbox_mm[1]

    @property
    def center_mm(self) -> tuple[float, float]:
        return (0.5 * (self.bbox_mm[0] + self.bbox_mm[2]), 0.5 * (self.bbox_mm[1] + self.bbox_mm[3]))


def estimate_baseline_quantile(mask: np.ndarray, px_per_mm: float, quantile: float = 0.78) -> float | None:
    """Robust x-baseline from column-wise lowest ink pixels (ignores sparse descenders)."""
    if mask.size == 0 or not np.any(mask):
        return None
    cols_with_ink = np.any(mask > 0, axis=0)
    col_indices = np.flatnonzero(cols_with_ink)
    if len(col_indices) < 3:
        return None
    bottoms = np.array([np.flatnonzero(mask[:, c] > 0)[-1] for c in col_indices], dtype=np.float64)
    return float(np.percentile(bottoms, quantile * 100.0) + 0.5) / px_per_mm


def _crop_mm(
    mask: np.ndarray, box: BBoxMm, s: float, pad_px: int = 2
) -> tuple[np.ndarray, tuple[float, float]]:
    h, w = mask.shape
    x0 = max(0, int(np.floor(box[0] * s)) - pad_px)
    y0 = max(0, int(np.floor(box[1] * s)) - pad_px)
    x1 = min(w, int(np.ceil(box[2] * s)) + 1 + pad_px)
    y1 = min(h, int(np.ceil(box[3] * s)) + 1 + pad_px)
    if x1 <= x0 or y1 <= y0:
        return np.zeros((1, 1), dtype=np.uint8), (0.0, 0.0)
    return mask[y0:y1, x0:x1], (x0 / s, y0 / s)


def _line_band_bounds(lines: list[DetectedLine], idx: int) -> tuple[float, float]:
    ln = lines[idx]
    lower = ln.y_bottom_mm + 1.9
    prev_line = lines[idx - 1] if idx > 0 else None
    next_line = lines[idx + 1] if idx + 1 < len(lines) else None
    upper = ln.y_bottom_mm - 8.8
    if prev_line is not None and 0 < (ln.y_bottom_mm - prev_line.y_bottom_mm) <= 12.0:
        upper = max(upper, 0.5 * (prev_line.y_bottom_mm + ln.y_bottom_mm) - 1.4)
    if next_line is not None and 0 < (next_line.y_bottom_mm - ln.y_bottom_mm) <= 12.0:
        lower = min(lower, 0.5 * (ln.y_bottom_mm + next_line.y_bottom_mm) + 1.6)
    return upper, lower


def classify_handwriting_blocks(
    page_index: int,
    mask: np.ndarray,
    px_per_mm: float,
    lines: list[DetectedLine],
    tables: list[DetectedTable],
    printed_spans: list[PrintedSpan],
) -> list[HandwritingBlock]:
    """Partition ink components into zones and emit typed blocks in mm."""
    if not np.any(mask):
        return []
    s = px_per_mm
    px_area = 1.0 / (s * s)
    bridged = morphology_bridge_gaps(mask, s, max_gap_mm=0.20)

    _n_raw, raw_labels, raw_stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    # Word-level dilation joins letters of a word without merging distinct words
    rx = max(1, round(0.42 * s))
    ry = max(1, round(0.18 * s))
    word_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rx + 1, 2 * ry + 1))
    word_mask = cv2.dilate(bridged, word_kernel)
    n_word, word_labels, word_stats, _ = cv2.connectedComponentsWithStats(word_mask, connectivity=8)

    components: list[ComponentInfo] = []
    for i in range(1, n_word):
        x, y, w, h, _ = word_stats[i]
        sub_raw = raw_labels[y : y + h, x : x + w][word_labels[y : y + h, x : x + w] == i]
        r_labels = {int(v) for v in np.unique(sub_raw) if v > 0}
        if not r_labels:
            continue
        boxes: list[BBoxMm] = []
        px_count = 0
        for rl in r_labels:
            rx0, ry0, rw, rh, rarea = raw_stats[rl]
            px_count += int(rarea)
            boxes.append((rx0 / s, ry0 / s, (rx0 + rw) / s, (ry0 + rh) / s))
        components.append(
            ComponentInfo(label=i, bbox_mm=bbox_union(boxes), pixel_count=px_count, raw_labels=r_labels)
        )

    body_cells: list[TableCell] = [c for t in tables for c in t.cells if not c.is_header]

    def raw_pixel_overlap(comp: ComponentInfo, box: BBoxMm) -> int:
        x0 = max(0, int(np.floor(box[0] * s)))
        y0 = max(0, int(np.floor(box[1] * s)))
        x1 = min(mask.shape[1], int(np.ceil(box[2] * s)) + 1)
        y1 = min(mask.shape[0], int(np.ceil(box[3] * s)) + 1)
        if x1 <= x0 or y1 <= y0:
            return 0
        sub_raw = raw_labels[y0:y1, x0:x1]
        count = 0
        for rl in comp.raw_labels:
            count += int(np.count_nonzero(sub_raw == rl))
        return count

    cell_buckets: dict[str, list[ComponentInfo]] = {c.id: [] for c in body_cells}
    line_buckets: dict[str, list[ComponentInfo]] = {ln.id: [] for ln in lines}
    remaining: list[ComponentInfo] = []

    for comp in components:
        # 1) Table body cells
        best_cell: TableCell | None = None
        best_cell_overlap = 0
        for cell in body_cells:
            b = cell.bbox_mm
            inner = (b[0] + 0.35, b[1] + 0.35, b[2] - 0.35, b[3] - 0.35)
            ov = raw_pixel_overlap(comp, inner)
            if ov > best_cell_overlap:
                best_cell_overlap = ov
                best_cell = cell
        if best_cell is not None and best_cell_overlap >= 0.45 * comp.pixel_count:
            cell_buckets[best_cell.id].append(comp)
            continue

        # 2) Printed writing lines (overlap voting handles ascenders/descenders)
        best_line: DetectedLine | None = None
        best_line_overlap = 0
        for idx, ln in enumerate(lines):
            y_top, y_bot = _line_band_bounds(lines, idx)
            # Do not swallow printed legend rows / headings sitting between sections
            for sp in printed_spans:
                sp_bottom = sp.bbox_mm[3]
                if (
                    sp.text != ln.label_prefix
                    and y_top < sp_bottom < (ln.y_bottom_mm - 3.2)
                    and interval_overlap_1d(ln.x0_mm, ln.x1_mm, sp.bbox_mm[0], sp.bbox_mm[2]) > 0
                ):
                    y_top = max(y_top, sp_bottom + 0.3)
            band = (ln.x0_mm - 2.2, y_top, ln.x1_mm + 2.2, y_bot)
            ov = raw_pixel_overlap(comp, band)
            if ov > best_line_overlap:
                best_line_overlap = ov
                best_line = ln
        if best_line is not None and best_line_overlap >= max(4, int(0.45 * comp.pixel_count)):
            line_buckets[best_line.id].append(comp)
            continue

        remaining.append(comp)

    blocks: list[HandwritingBlock] = []
    seq = 0

    def next_id(kind: BlockKind) -> str:
        nonlocal seq
        seq += 1
        return f"p{page_index}-blk-{seq:03d}-{kind}"

    def make_raw_union_mask(
        comps: list[ComponentInfo], box: BBoxMm
    ) -> tuple[np.ndarray, tuple[float, float]]:
        crop, origin = _crop_mm(mask, box, s, pad_px=2)
        wanted = np.zeros(mask.shape, dtype=bool)
        cx0, cy0 = round(origin[0] * s), round(origin[1] * s)
        ch, cw = crop.shape
        sub = raw_labels[cy0 : cy0 + ch, cx0 : cx0 + cw]
        keep_sub = np.zeros_like(crop, dtype=bool)
        for c in comps:
            for rl in c.raw_labels:
                keep_sub |= sub == rl
        wanted[cy0 : cy0 + ch, cx0 : cx0 + cw] = keep_sub
        return keep_sub.astype(np.uint8), origin

    # A) lined_text blocks (one per occupied printed line)
    for ln in lines:
        comps = line_buckets[ln.id]
        if not comps:
            continue
        box = bbox_union([c.bbox_mm for c in comps])
        raw_crop, origin = make_raw_union_mask(comps, box)
        rel_baseline = estimate_baseline_quantile(raw_crop, s, quantile=0.78)
        baseline_mm = round(origin[1] + rel_baseline, 3) if rel_baseline is not None else None
        float_mm = round(ln.y_bottom_mm - baseline_mm, 3) if baseline_mm is not None else None
        ink_px = sum(c.pixel_count for c in comps)
        blocks.append(
            HandwritingBlock(
                id=next_id("lined_text"),
                page_index=page_index,
                kind="lined_text",
                bbox_mm=tuple(round(v, 3) for v in box),  # type: ignore[arg-type]
                line_id=ln.id,
                section_id=ln.section_id,
                lines=[
                    BlockLine(
                        bbox_mm=tuple(round(v, 3) for v in box),  # type: ignore[arg-type]
                        baseline_y_mm=baseline_mm,
                        target_line_id=ln.id,
                        float_above_baseline_mm=float_mm,
                    )
                ],
                component_count=len(comps),
                ink_area_mm2=round(ink_px * px_area, 3),
                float_above_baseline_mm=float_mm,
                confidence=0.95,
            )
        )

    # B) table_text blocks (one per occupied body cell, split into text rows)
    for cell in body_cells:
        comps = cell_buckets[cell.id]
        if not comps:
            continue
        box = bbox_union([c.bbox_mm for c in comps])
        # Cluster word components by local column-bottom baseline: robust to cursive
        # ascenders/descenders overlapping across rows in full-width projection.
        word_bases: list[tuple[float, ComponentInfo]] = []
        tiny_dots: list[tuple[float, ComponentInfo]] = []
        for c in comps:
            if (c.width_mm < 1.8 and c.height_mm < 1.2) or (c.pixel_count * px_area) < 0.55:
                tiny_dots.append((c.bbox_mm[3], c))
                continue
            c_crop, c_origin = make_raw_union_mask([c], c.bbox_mm)
            rel_b = estimate_baseline_quantile(c_crop, s, quantile=0.78)
            base_y = c_origin[1] + rel_b if rel_b is not None else c.bbox_mm[3]
            word_bases.append((base_y, c))
        word_bases.sort(key=lambda item: item[0])

        row_groups: list[list[ComponentInfo]] = []
        group_bases: list[list[float]] = []
        for base_y, c in word_bases:
            if not row_groups or (base_y - float(np.median(group_bases[-1]))) > 2.2:
                row_groups.append([c])
                group_bases.append([base_y])
            else:
                row_groups[-1].append(c)
                group_bases[-1].append(base_y)

        # Re-attach detached diacritics/dots (й, ё, i) to the row just below them
        for dot_bottom, dot in tiny_dots:
            cx = 0.5 * (dot.bbox_mm[0] + dot.bbox_mm[2])
            best_row: int | None = None
            best_dist = 3.6
            for r_idx, bases in enumerate(group_bases):
                med = float(np.median(bases))
                r_box = bbox_union([c.bbox_mm for c in row_groups[r_idx]])
                dist = med - dot_bottom
                if 0.0 <= dist < best_dist and (r_box[0] - 3.0) <= cx <= (r_box[2] + 3.0):
                    best_dist = dist
                    best_row = r_idx
            if best_row is not None:
                row_groups[best_row].append(dot)
            elif row_groups:
                nearest = min(
                    range(len(row_groups)),
                    key=lambda i: abs(float(np.median(group_bases[i])) - dot_bottom),
                )
                row_groups[nearest].append(dot)

        block_lines: list[BlockLine] = []
        for group in row_groups:
            gbox = bbox_union([c.bbox_mm for c in group])
            sub, origin = make_raw_union_mask(group, gbox)
            lx0, ly0, lx1, ly1 = gbox
            rel_base = estimate_baseline_quantile(sub, s, quantile=0.78)
            base_mm = round(origin[1] + rel_base, 3) if rel_base is not None else None
            nearest_v = (
                min(cell.virtual_lines, key=lambda vl: abs(vl.y_bottom_mm - base_mm))
                if (base_mm and cell.virtual_lines)
                else None
            )
            float_v = round(nearest_v.y_bottom_mm - base_mm, 3) if (nearest_v and base_mm) else None
            block_lines.append(
                BlockLine(
                    bbox_mm=(round(lx0, 3), round(ly0, 3), round(lx1, 3), round(ly1, 3)),
                    baseline_y_mm=base_mm,
                    target_line_id=None,
                    float_above_baseline_mm=float_v,
                )
            )

        mean_float = (
            round(
                sum(
                    bl.float_above_baseline_mm for bl in block_lines if bl.float_above_baseline_mm is not None
                )
                / max(1, sum(1 for bl in block_lines if bl.float_above_baseline_mm is not None)),
                3,
            )
            if any(bl.float_above_baseline_mm is not None for bl in block_lines)
            else None
        )
        ink_px = sum(c.pixel_count for c in comps)
        blocks.append(
            HandwritingBlock(
                id=next_id("table_text"),
                page_index=page_index,
                kind="table_text",
                bbox_mm=tuple(round(v, 3) for v in box),  # type: ignore[arg-type]
                cell_id=cell.id,
                lines=block_lines,
                component_count=len(comps),
                ink_area_mm2=round(ink_px * px_area, 3),
                float_above_baseline_mm=mean_float,
                confidence=0.93,
            )
        )

    # C) Remaining components on illustrations / legend -> short_label vs callout_drawing
    # First group raw sub-components within each remaining word-component so a touching digit+leader splits.
    atomic: list[ComponentInfo] = []
    for comp in remaining:
        if len(comp.raw_labels) == 1:
            atomic.append(comp)
            continue
        by_raw: list[ComponentInfo] = []
        for rl in sorted(comp.raw_labels):
            x, y, w, h, area = raw_stats[rl]
            by_raw.append(
                ComponentInfo(
                    label=rl,
                    bbox_mm=(x / s, y / s, (x + w) / s, (y + h) / s),
                    pixel_count=int(area),
                    raw_labels={rl},
                )
            )
        # Merge compact raw pieces (e.g. digit '4' split into two strokes) within 1.2 mm
        by_raw.sort(key=lambda c: -max(c.width_mm, c.height_mm))
        used: set[int] = set()
        for i, base_c in enumerate(by_raw):
            if i in used:
                continue
            group = [base_c]
            used.add(i)
            if max(base_c.width_mm, base_c.height_mm) < 7.0:
                for j in range(i + 1, len(by_raw)):
                    if j in used:
                        continue
                    other = by_raw[j]
                    if max(other.width_mm, other.height_mm) >= 7.0:
                        continue
                    gbox = bbox_union([c.bbox_mm for c in group])
                    if point_in_bbox(*other.center_mm, gbox, pad_mm=1.4):
                        group.append(other)
                        used.add(j)
            gbox = bbox_union([c.bbox_mm for c in group])
            atomic.append(
                ComponentInfo(
                    label=base_c.label,
                    bbox_mm=gbox,
                    pixel_count=sum(c.pixel_count for c in group),
                    raw_labels=set().union(*(c.raw_labels for c in group)),
                )
            )

    dash_spans = [sp for sp in printed_spans if sp.text.startswith(("–", "-", "—"))]
    for comp in atomic:
        box = comp.bbox_mm
        w_mm, h_mm = comp.width_mm, comp.height_mm
        _cx, cy = comp.center_mm
        area_mm2 = comp.pixel_count * px_area

        near_dash = any(
            0.0 <= (sp.bbox_mm[0] - box[2]) <= 5.5 and abs(cy - 0.5 * (sp.bbox_mm[1] + sp.bbox_mm[3])) <= 3.5
            for sp in dash_spans
        )
        is_compact = w_mm <= 6.0 and h_mm <= 7.5 and area_mm2 <= 14.0
        aspect = max(w_mm, h_mm) / max(0.3, min(w_mm, h_mm))

        if is_compact and (near_dash or max(w_mm, h_mm) <= 5.5):
            kind: BlockKind = "short_label"
            strokes = []
            conf = 0.96 if near_dash else 0.88
        elif max(w_mm, h_mm) >= 6.0 or aspect >= 2.0:
            kind = "callout_drawing"
            raw_crop, origin = make_raw_union_mask([comp], box)
            strokes = trace_binary_centerlines(raw_crop, origin, s, epsilon_mm=0.08, min_len_mm=0.7)
            conf = 0.92 if strokes else 0.75
            if not strokes and is_compact:
                kind = "short_label"
                conf = 0.75
        else:
            # Small orphan mark (superscript/tick) -> short_label
            kind = "short_label"
            strokes = []
            conf = 0.70

        blocks.append(
            HandwritingBlock(
                id=next_id(kind),
                page_index=page_index,
                kind=kind,
                bbox_mm=tuple(round(v, 3) for v in box),  # type: ignore[arg-type]
                component_count=len(comp.raw_labels),
                ink_area_mm2=round(area_mm2, 3),
                strokes_mm=strokes,
                confidence=conf,
            )
        )

    kind_order: dict[BlockKind, int] = {
        "lined_text": 0,
        "table_text": 1,
        "short_label": 2,
        "callout_drawing": 3,
    }
    blocks.sort(key=lambda b: (kind_order[b.kind], b.bbox_mm[1], b.bbox_mm[0]))
    return blocks
