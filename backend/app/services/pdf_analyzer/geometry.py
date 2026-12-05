"""Pure geometric helpers in millimetres (unit-tested without OpenCV)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise

from backend.app.services.pdf_analyzer.models import BBoxMm, PointMm


@dataclass
class SegmentMm:
    """Horizontal or vertical segment in mm."""

    start: float  # x for horizontal, y for vertical
    end: float
    pos: float  # y for horizontal, x for vertical
    source: str
    weight: float = 1.0

    @property
    def length(self) -> float:
        return abs(self.end - self.start)


def rdp_simplify(points: list[PointMm], epsilon_mm: float) -> list[PointMm]:
    """Ramer–Douglas–Peucker polyline simplification in mm."""
    if len(points) < 3 or epsilon_mm <= 0:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack: list[tuple[int, int]] = [(0, len(points) - 1)]
    eps2 = epsilon_mm * epsilon_mm
    while stack:
        i0, i1 = stack.pop()
        if i1 <= i0 + 1:
            continue
        ax, ay = points[i0]
        bx, by = points[i1]
        dx, dy = bx - ax, by - ay
        seg_len2 = dx * dx + dy * dy
        max_d2 = -1.0
        max_idx = i0
        for i in range(i0 + 1, i1):
            px, py = points[i]
            if seg_len2 <= 1e-12:
                d2 = (px - ax) ** 2 + (py - ay) ** 2
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len2))
                proj_x = ax + t * dx
                proj_y = ay + t * dy
                d2 = (px - proj_x) ** 2 + (py - proj_y) ** 2
            if d2 > max_d2:
                max_d2 = d2
                max_idx = i
        if max_d2 > eps2:
            keep[max_idx] = True
            stack.append((i0, max_idx))
            stack.append((max_idx, i1))
    return [pt for pt, k in zip(points, keep, strict=True) if k]


def polyline_length_mm(points: list[PointMm]) -> float:
    return sum(
        math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1])
        for i in range(1, len(points))
    )


def bbox_union(boxes: list[BBoxMm]) -> BBoxMm:
    if not boxes:
        return (0.0, 0.0, 0.0, 0.0)
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def bbox_iou(a: BBoxMm, b: BBoxMm) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 1e-9 else 0.0


def point_in_bbox(x: float, y: float, box: BBoxMm, pad_mm: float = 0.0) -> bool:
    return (box[0] - pad_mm) <= x <= (box[2] + pad_mm) and (box[1] - pad_mm) <= y <= (box[3] + pad_mm)


def interval_overlap_1d(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def cluster_parallel_segments(segments: list[SegmentMm], pos_tol_mm: float = 0.5) -> list[SegmentMm]:
    """Merge near-collinear parallel segments (e.g. double-stroked table borders)."""
    if not segments:
        return []
    ordered = sorted(segments, key=lambda s: (s.pos, s.start))
    pos_groups: list[list[SegmentMm]] = [[ordered[0]]]
    for seg in ordered[1:]:
        ref = sum(s.pos * s.weight for s in pos_groups[-1]) / sum(s.weight for s in pos_groups[-1])
        if abs(seg.pos - ref) <= pos_tol_mm:
            pos_groups[-1].append(seg)
        else:
            pos_groups.append([seg])

    merged: list[SegmentMm] = []
    for group in pos_groups:
        by_start = sorted(group, key=lambda s: s.start)
        cur_start, cur_end = by_start[0].start, by_start[0].end
        members = [by_start[0]]
        for seg in by_start[1:]:
            if seg.start <= cur_end + 1.2:
                cur_end = max(cur_end, seg.end)
                members.append(seg)
            else:
                merged.append(_merge_member_group(members, cur_start, cur_end))
                cur_start, cur_end = seg.start, seg.end
                members = [seg]
        merged.append(_merge_member_group(members, cur_start, cur_end))
    return merged


def _merge_member_group(members: list[SegmentMm], start: float, end: float) -> SegmentMm:
    total_w = sum(m.weight for m in members)
    pos = sum(m.pos * m.weight for m in members) / total_w
    sources = {m.source for m in members}
    source = "hybrid" if len(sources) > 1 else next(iter(sources))
    return SegmentMm(start=start, end=end, pos=round(pos, 4), source=source, weight=total_w)


def cluster_values(values: list[float], tol: float) -> list[list[float]]:
    if not values:
        return []
    ordered = sorted(values)
    groups: list[list[float]] = [[ordered[0]]]
    for v in ordered[1:]:
        if v - (sum(groups[-1]) / len(groups[-1])) <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return groups


def estimate_dominant_step(
    y_positions_mm: list[float], min_step: float = 3.5, max_step: float = 12.0
) -> float | None:
    """Median step between consecutive writing lines within plausible handwriting pitch."""
    if len(y_positions_mm) < 2:
        return None
    ys = sorted(y_positions_mm)
    diffs = [b - a for a, b in pairwise(ys) if min_step <= (b - a) <= max_step]
    if not diffs:
        return None
    diffs.sort()
    mid = len(diffs) // 2
    median = diffs[mid] if len(diffs) % 2 else 0.5 * (diffs[mid - 1] + diffs[mid])
    # Refine with steps close to median (ignore 1-px raster quantisation & merged lines)
    close = [d for d in diffs if abs(d - median) <= 0.25]
    return round(sum(close) / len(close), 4) if close else round(median, 4)
