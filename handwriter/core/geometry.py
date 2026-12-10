"""Stroke geometry: smooth curves through knots and variable-width outlines.

All glyph geometry lives in "handwriting units": baseline y = 0, x-height = 1.
The writer transforms those units into millimetres on the page.

A stroke is a list of knots; the renderer converts knots to a smooth curve
(centripetal Catmull-Rom), resamples it evenly, and builds a filled outline
whose half-width varies along the stroke (pressure / taper / paper roughness).
"""

from __future__ import annotations

import math
from typing import Callable, List, Sequence, Tuple

Point = Tuple[float, float]


# ---------------------------------------------------------------------------
# Curve sampling
# ---------------------------------------------------------------------------

def _catmull_rom_segment(p0: Point, p1: Point, p2: Point, p3: Point, t: float) -> Point:
    t2 = t * t
    t3 = t2 * t
    x = 0.5 * (
        (2 * p1[0])
        + (-p0[0] + p2[0]) * t
        + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
        + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
    )
    y = 0.5 * (
        (2 * p1[1])
        + (-p0[1] + p2[1]) * t
        + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
        + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
    )
    return (x, y)


def smooth_sample(knots: Sequence[Point], samples_per_seg: int = 16) -> List[Point]:
    """Sample a smooth curve through `knots` (Catmull-Rom, uniform)."""
    pts = list(knots)
    n = len(pts)
    if n == 0:
        return []
    if n == 1:
        return [pts[0]]
    if n == 2:
        # Straight-ish: densify linearly.
        (x0, y0), (x1, y1) = pts[0], pts[1]
        k = max(2, samples_per_seg // 2)
        return [(x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k) for i in range(k + 1)]

    out: List[Point] = []
    padded = [pts[0]] + pts + [pts[-1]]
    for i in range(1, len(padded) - 2):
        p0, p1, p2, p3 = padded[i - 1], padded[i], padded[i + 1], padded[i + 2]
        segs = max(2, samples_per_seg)
        for s in range(segs):
            out.append(_catmull_rom_segment(p0, p1, p2, p3, s / segs))
    out.append(pts[-1])
    return out


def polyline_length(pts: Sequence[Point]) -> float:
    total = 0.0
    for i in range(1, len(pts)):
        dx = pts[i][0] - pts[i - 1][0]
        dy = pts[i][1] - pts[i - 1][1]
        total += math.hypot(dx, dy)
    return total


def resample_evenly(pts: Sequence[Point], step: float) -> List[Point]:
    """Resample a polyline at approximately even arc-length steps."""
    if len(pts) < 2:
        return list(pts)
    step = max(1e-6, step)
    out: List[Point] = [pts[0]]
    carry = 0.0
    for i in range(1, len(pts)):
        x0, y0 = out[-1] if carry else pts[i - 1]
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg < 1e-9:
            continue
        d = step - carry
        while d <= seg:
            t = d / seg
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
            d += step
        carry = (carry + seg) % step
    if out[-1] != pts[-1]:
        out.append(pts[-1])
    return out


def tangents_normals(pts: Sequence[Point]) -> List[Tuple[Point, Point]]:
    """Per-point unit tangent and normal (left side)."""
    n = len(pts)
    result: List[Tuple[Point, Point]] = []
    for i in range(n):
        if i == 0:
            dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
        elif i == n - 1:
            dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
        else:
            dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        ln = math.hypot(dx, dy)
        if ln < 1e-12:
            dx, dy, ln = 1.0, 0.0, 1.0
        tx, ty = dx / ln, dy / ln
        result.append(((tx, ty), (-ty, tx)))
    return result


# ---------------------------------------------------------------------------
# Variable-width outlines
# ---------------------------------------------------------------------------

def stroke_outline(
    pts: Sequence[Point],
    half_width: Callable[[float, Point], float],
    roughness: Callable[[float], float] | None = None,
) -> List[Point]:
    """Build a closed polygon around a centerline with varying half-width.

    `half_width(t, p)` receives the normalized arc position t in [0, 1] and the
    point; it returns the half-width at that position.  `roughness(t)` returns a
    small additive offset that perturbs the ink edge (paper / pen texture).
    """
    if len(pts) < 2:
        return []
    tn = tangents_normals(pts)
    left: List[Point] = []
    right: List[Point] = []
    n = len(pts)
    for i, (p, (_, nrm)) in enumerate(zip(pts, tn)):
        t = i / (n - 1)
        hw = half_width(t, p)
        if roughness is not None:
            hw = max(0.0, hw + roughness(t))
        nx, ny = nrm
        left.append((p[0] + nx * hw, p[1] + ny * hw))
        right.append((p[0] - nx * hw, p[1] - ny * hw))
    right.reverse()
    return left + right


def hermite(p0: Point, m0: Point, p1: Point, m1: Point, samples: int = 24) -> List[Point]:
    """Cubic Hermite curve from p0 (tangent m0) to p1 (tangent m1)."""
    out: List[Point] = []
    for i in range(samples + 1):
        t = i / samples
        t2 = t * t
        t3 = t2 * t
        h00 = 2 * t3 - 3 * t2 + 1
        h10 = t3 - 2 * t2 + t
        h01 = -2 * t3 + 3 * t2
        h11 = t3 - t2
        out.append((
            h00 * p0[0] + h10 * m0[0] + h01 * p1[0] + h11 * m1[0],
            h00 * p0[1] + h10 * m0[1] + h01 * p1[1] + h11 * m1[1],
        ))
    return out


# ---------------------------------------------------------------------------
# Affine helpers (used by the writer for glyph instances)
# ---------------------------------------------------------------------------

def apply_affine(p: Point, a: float, b: float, c: float, d: float, e: float, f: float) -> Point:
    """[x'] = [a c e] [x]   (b, d, f on the second row)."""
    x, y = p
    return (a * x + c * y + e, b * x + d * y + f)


def bbox(pts: Sequence[Point]) -> Tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)
