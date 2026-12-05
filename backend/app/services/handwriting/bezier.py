"""Adaptive curvature-based cubic Bezier flattening + small-loop anti-blob guard for 0.5 mm pens."""

from __future__ import annotations

import itertools
import math

import numpy as np

from backend.app.services.handwriting.primitives import Cubic, Point, Stroke

PointMm = tuple[float, float]


def _eval_cubic(p0: Point, c1: Point, c2: Point, p1: Point, t: float) -> PointMm:
    mt = 1.0 - t
    a = mt * mt * mt
    b = 3.0 * mt * mt * t
    c = 3.0 * mt * t * t
    d = t * t * t
    return (
        a * p0[0] + b * c1[0] + c * c2[0] + d * p1[0],
        a * p0[1] + b * c1[1] + c * c2[1] + d * p1[1],
    )


def flatten_cubic(
    seg: Cubic,
    *,
    tolerance_mm: float = 0.12,
    max_seg_mm: float = 0.80,
    max_depth: int = 12,
) -> list[PointMm]:
    """Subdivide a cubic until chord error <= ``tolerance_mm`` AND chord length <= ``max_seg_mm``.

    Straight strokes keep very few points unless longer than ``max_seg_mm`` (needed so that
    low-frequency hand noise and micro-tremor can bend long stems smoothly).
    """
    p0, c1, c2, p1 = seg
    out: list[PointMm] = [p0]

    def recurse(a: Point, b: Point, c: Point, d: Point, depth: int) -> None:
        chord = math.hypot(d[0] - a[0], d[1] - a[1])
        if depth >= max_depth:
            out.append(d)
            return
        # Riskus flatness criterion (proportional to squared control-point deviation)
        ux = 3.0 * b[0] - 2.0 * a[0] - d[0]
        uy = 3.0 * b[1] - 2.0 * a[1] - d[1]
        vx = 3.0 * c[0] - 2.0 * d[0] - a[0]
        vy = 3.0 * c[1] - 2.0 * d[1] - a[1]
        flat_err2 = (max(ux * ux, vx * vx) + max(uy * uy, vy * vy)) / 16.0
        if flat_err2 <= tolerance_mm * tolerance_mm and chord <= max_seg_mm:
            out.append(d)
            return
        # De Casteljau split at t = 0.5
        ab = (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]))
        bc = (0.5 * (b[0] + c[0]), 0.5 * (b[1] + c[1]))
        cd = (0.5 * (c[0] + d[0]), 0.5 * (c[1] + d[1]))
        abc = (0.5 * (ab[0] + bc[0]), 0.5 * (ab[1] + bc[1]))
        bcd = (0.5 * (bc[0] + cd[0]), 0.5 * (bc[1] + cd[1]))
        mid = (0.5 * (abc[0] + bcd[0]), 0.5 * (abc[1] + bcd[1]))
        recurse(a, ab, abc, mid, depth + 1)
        recurse(mid, bcd, cd, d, depth + 1)

    recurse(p0, c1, c2, p1, 0)
    return out


def flatten_stroke(
    stroke: Stroke,
    *,
    tolerance_mm: float = 0.12,
    max_seg_mm: float = 0.80,
) -> list[PointMm]:
    pts: list[PointMm] = []
    for seg in stroke:
        sub = flatten_cubic(seg, tolerance_mm=tolerance_mm, max_seg_mm=max_seg_mm)
        if pts and sub:
            pts.extend(sub[1:])
        else:
            pts.extend(sub)
    return dedupe_points(pts)


def dedupe_points(pts: list[PointMm], min_dist_mm: float = 0.015) -> list[PointMm]:
    if len(pts) <= 2:
        return pts
    out = [pts[0]]
    md2 = min_dist_mm * min_dist_mm
    for p in pts[1:-1]:
        q = out[-1]
        if (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 >= md2:
            out.append(p)
    if (pts[-1][0] - out[-1][0]) ** 2 + (pts[-1][1] - out[-1][1]) ** 2 > 1e-10:
        out.append(pts[-1])
    return out


def _first_loop_hit(arr: np.ndarray, max_loop_span_mm: float) -> tuple[int, int, np.ndarray] | None:
    """Earliest proper interior self-intersection within bounded arc-length window."""
    n_seg = len(arr) - 1
    if n_seg < 4:
        return None
    cumulative = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(arr, axis=0), axis=1))])
    idx = np.arange(n_seg)
    span = cumulative[idx[None, :] + 1] - cumulative[idx[:, None]]
    mask = (idx[None, :] >= idx[:, None] + 3) & (span >= 0.18) & (span <= max_loop_span_mm)
    if not mask.any():
        return None
    ii, jj = np.nonzero(mask)
    a, b, c, d = arr[ii], arr[ii + 1], arr[jj], arr[jj + 1]
    overlap = (
        (np.maximum(a[:, 0], b[:, 0]) >= np.minimum(c[:, 0], d[:, 0]))
        & (np.maximum(c[:, 0], d[:, 0]) >= np.minimum(a[:, 0], b[:, 0]))
        & (np.maximum(a[:, 1], b[:, 1]) >= np.minimum(c[:, 1], d[:, 1]))
        & (np.maximum(c[:, 1], d[:, 1]) >= np.minimum(a[:, 1], b[:, 1]))
    )
    if not overlap.any():
        return None
    ii, jj, a, b, c, d = ii[overlap], jj[overlap], a[overlap], b[overlap], c[overlap], d[overlap]
    r = b - a
    s = d - c
    denom = r[:, 0] * s[:, 1] - r[:, 1] * s[:, 0]
    ca = c - a
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (ca[:, 0] * s[:, 1] - ca[:, 1] * s[:, 0]) / denom
        u = (ca[:, 0] * r[:, 1] - ca[:, 1] * r[:, 0]) / denom
    # Exclude only exact shared vertices (retraces); crossings near segment ends (t=0.003) are real!
    eps = 1e-4
    hit = (np.abs(denom) > 1e-9) & (t > eps) & (t < 1.0 - eps) & (u > eps) & (u < 1.0 - eps)
    if not hit.any():
        return None
    k = int(np.argmax(hit))
    return int(ii[k]), int(jj[k]), a[k] + t[k] * r[k]


def guard_small_loops(
    pts: list[PointMm],
    *,
    min_diameter_mm: float = 0.35,
    max_loop_span_mm: float = 4.5,
    strength: float = 1.0,
) -> list[PointMm]:
    """Widen self-intersection loops narrower than ``min_diameter_mm`` so a 0.5 mm pen doesn't blob.

    Handles up to 4 loops per continuous stroke (e.g. «ф» upper+lower, «в», «шл»).
    Diacritic dots bypass this guard in the synthesizer.
    """
    if len(pts) < 6 or strength <= 0.0:
        return pts
    arr = np.asarray(pts, dtype=np.float64)
    changed = False
    for _ in range(4):
        found = _first_loop_hit(arr, max_loop_span_mm)
        if found is None:
            break
        i, j, x = found
        loop = arr[i : j + 2].copy()
        loop[0] = x
        loop[-1] = x
        wh = loop.max(axis=0) - loop.min(axis=0)
        minor = int(np.argmin(wh))
        if wh[minor] >= min_diameter_mm or wh[1 - minor] < 0.12:
            break
        target = min(min_diameter_mm, max(min_diameter_mm * 0.85, 0.45 * float(wh[1 - minor])))
        target = min(target, 0.60)
        if wh[minor] < 1e-4:
            sign = 1.0 if loop[len(loop) // 2][minor] >= x[minor] else -1.0
            delta = sign * target * 0.5 * strength
            arr[i + 1 : j + 1, minor] += delta * np.sin(np.linspace(0.0, math.pi, j - i, endpoint=False))
        else:
            factor = 1.0 + (target / float(wh[minor]) - 1.0) * strength
            center = x[minor]
            arr[i + 1 : j + 1, minor] = center + (arr[i + 1 : j + 1, minor] - center) * factor
        changed = True
    if not changed:
        return pts
    return [(round(float(px), 4), round(float(py), 4)) for px, py in arr]


def polyline_length(pts: list[PointMm]) -> float:
    if len(pts) < 2:
        return 0.0
    return float(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in itertools.pairwise(pts)))


def resample_polyline(pts: list[PointMm], step_mm: float) -> list[PointMm]:
    """Uniform arc-length resampling (used for applying smooth arc-length tremor)."""
    if len(pts) < 2:
        return pts
    total = polyline_length(pts)
    if total <= step_mm:
        return [pts[0], pts[-1]]
    n = max(2, math.ceil(total / step_mm) + 1)
    arr = np.asarray(pts, dtype=np.float64)
    cum = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(arr, axis=0), axis=1))])
    targets = np.linspace(0.0, total, n)
    xs = np.interp(targets, cum, arr[:, 0])
    ys = np.interp(targets, cum, arr[:, 1])
    return [(float(x), float(y)) for x, y in zip(xs, ys, strict=True)]
