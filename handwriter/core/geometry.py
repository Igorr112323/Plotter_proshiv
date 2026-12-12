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


def _centripetal_cr(p0: Point, p1: Point, p2: Point, p3: Point,
                    n: int = 12) -> List[Point]:
    """Centripetal Catmull-Rom segment p1->p2 (no cusps, no overshoot)."""
    def tj(ti: float, pa: Point, pb: Point) -> float:
        d = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
        return ti + max(1e-4, d) ** 0.5

    t0 = 0.0
    t1 = tj(t0, p0, p1)
    t2 = tj(t1, p1, p2)
    t3 = tj(t2, p2, p3)
    out: List[Point] = []
    for k in range(n):
        t = t1 + (t2 - t1) * (k / n)
        a1 = ((t1 - t) / (t1 - t0) * p0[0] + (t - t0) / (t1 - t0) * p1[0],
              (t1 - t) / (t1 - t0) * p0[1] + (t - t0) / (t1 - t0) * p1[1])
        a2 = ((t2 - t) / (t2 - t1) * p1[0] + (t - t1) / (t2 - t1) * p2[0],
              (t2 - t) / (t2 - t1) * p1[1] + (t - t1) / (t2 - t1) * p2[1])
        a3 = ((t3 - t) / (t3 - t2) * p2[0] + (t - t2) / (t3 - t2) * p3[0],
              (t3 - t) / (t3 - t2) * p2[1] + (t - t2) / (t3 - t2) * p3[1])
        b1 = ((t2 - t) / (t2 - t0) * a1[0] + (t - t0) / (t2 - t0) * a2[0],
              (t2 - t) / (t2 - t0) * a1[1] + (t - t0) / (t2 - t0) * a2[1])
        b2 = ((t3 - t) / (t3 - t1) * a2[0] + (t - t1) / (t3 - t1) * a3[0],
              (t3 - t) / (t3 - t1) * a2[1] + (t - t1) / (t3 - t1) * a3[1])
        c = ((t2 - t) / (t2 - t1) * b1[0] + (t - t1) / (t2 - t1) * b2[0],
             (t2 - t) / (t2 - t1) * b1[1] + (t - t1) / (t2 - t1) * b2[1])
        out.append(c)
    return out


def smooth_sample(knots: Sequence[Point], samples_per_seg: int = 16,
                  closed: bool = False) -> List[Point]:
    """Sample a smooth curve through `knots` (centripetal Catmull-Rom)."""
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
    if closed and math.dist(pts[0], pts[-1]) < 0.06:
        # drop the duplicate closing point, wrap the spline instead
        core = pts[:-1]
        m = len(core)
        pad = [core[-1]] + core + [core[0], core[1]]
        for i in range(1, m + 1):
            out.extend(_centripetal_cr(pad[i - 1], pad[i], pad[i + 1],
                                       pad[i + 2], n=max(2, samples_per_seg)))
        out.append(out[0])
        return out
    padded = [pts[0]] + pts + [pts[-1]]
    for i in range(1, len(padded) - 2):
        p0, p1, p2, p3 = padded[i - 1], padded[i], padded[i + 1], padded[i + 2]
        segs = max(2, samples_per_seg)
        out.extend(_centripetal_cr(p0, p1, p2, p3, n=segs))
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

def _cap_arc(center: Point, tangent: Point, normal: Point, hw: float,
             segs: int = 6, at_start: bool = False) -> List[Point]:
    """Semi-circular pen tip around a stroke end (round cap)."""
    if hw <= 1e-6:
        return []
    out: List[Point] = []
    tx, ty = tangent
    nx, ny = normal
    for k in range(segs + 1):
        a = math.pi * k / segs
        if at_start:
            # from -normal through -tangent back to +normal
            ox = -nx * math.cos(a) - tx * math.sin(a)
            oy = -ny * math.cos(a) - ty * math.sin(a)
        else:
            # from +normal through +tangent back to -normal
            ox = nx * math.cos(a) + tx * math.sin(a)
            oy = ny * math.cos(a) + ty * math.sin(a)
        out.append((center[0] + ox * hw, center[1] + oy * hw))
    return out


def stroke_outline(
    pts: Sequence[Point],
    half_width: Callable[[float, Point], float] | None = None,
    roughness: Callable[[float], float] | None = None,
    half_widths: Sequence[float] | None = None,
    caps: Tuple[bool, bool] = (True, True),
) -> List[Point]:
    """Build a closed polygon around a centerline with varying half-width.

    `half_width(t, p)` receives the normalized arc position t in [0, 1] and the
    point; it returns the half-width at that position.  Alternatively pass
    `half_widths`, one half-width per centre-line point (used by the writer's
    pressure profile).  `roughness(t)` returns a small additive offset that
    perturbs the ink edge (paper / pen texture).  `caps` adds round pen tips at
    the start / end so strokes never end as blunt cut ribbons.
    """
    if len(pts) < 2:
        return []
    tn = tangents_normals(pts)
    left: List[Point] = []
    right: List[Point] = []
    widths: List[float] = []
    n = len(pts)
    for i, (p, (_, nrm)) in enumerate(zip(pts, tn)):
        t = i / (n - 1)
        if half_widths is not None:
            hw = float(half_widths[i])
        elif half_width is not None:
            hw = half_width(t, p)
        else:
            hw = 0.0
        if roughness is not None:
            hw = max(0.0, hw + roughness(t))
        widths.append(max(0.0, hw))
        nx, ny = nrm
        left.append((p[0] + nx * hw, p[1] + ny * hw))
        right.append((p[0] - nx * hw, p[1] - ny * hw))
    (t0, n0) = tn[0]
    (t1, n1) = tn[-1]
    poly: List[Point] = list(left)
    if caps[1]:
        poly.extend(_cap_arc(pts[-1], t1, n1, widths[-1]))
    poly.extend(reversed(right))
    if caps[0]:
        poly.extend(_cap_arc(pts[0], t0, n0, widths[0], at_start=True))
    return poly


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
