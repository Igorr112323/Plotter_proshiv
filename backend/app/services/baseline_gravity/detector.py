"""Quantile-modal x-baseline + small-tilt estimation and collision metrics.

Designed for real cursive Russian workbook lines where ``р, у, д, з, ц, щ, ф`` tails hang below
the x-baseline and ``й / ё`` marks float above the x-height. The baseline is estimated from the
dense modal band of column bottoms (with IRLS line fit), never from the lowest ink pixel.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np

from backend.app.services.handwriting.models import Point2

MAX_LINE_TILT_DEG = 3.5


@dataclass(frozen=True)
class BaselineEstimate:
    """Modal x-baseline ``y(x) = intercept_y_mm + slope * (x - origin_x_mm)`` in page mm."""

    baseline_y_mm: float
    slope: float = 0.0
    x_height_mm: float | None = None
    origin_x_mm: float = 0.0
    median_residual_mm: float = 0.0
    sample_columns: int = 0

    @property
    def tilt_deg(self) -> float:
        return math.degrees(math.atan(self.slope))

    def at(self, x_mm: float) -> float:
        return self.baseline_y_mm + self.slope * (x_mm - self.origin_x_mm)


def _modal_value(values: np.ndarray, weights: np.ndarray, bin_width: float) -> float:
    """Smoothed 1D weighted histogram mode near the weighted median (outlier resistant)."""
    if values.size == 0:
        return 0.0
    if values.size < 4:
        return float(np.median(values))
    med = float(np.median(values))
    # Restrict mode search to a window around the median so long descender clusters cannot win.
    half = max(bin_width * 4.0, float(np.ptp(values)) * 0.35, 1e-6)
    keep = (values >= med - half) & (values <= med + half)
    v = values[keep]
    w = weights[keep]
    if v.size == 0:
        # Even-sized bimodal sample: median sits in a gap wider than `half` between the two
        # central points — anchor the window on the point closest to the median instead of [].
        nearest = int(np.argmin(np.abs(values - med)))
        v = values[nearest : nearest + 1]
        w = weights[nearest : nearest + 1]
    lo = float(v.min()) - bin_width
    n_bins = max(8, math.ceil((float(v.max()) - lo + 2 * bin_width) / bin_width))
    hist, edges = np.histogram(v, bins=n_bins, range=(lo, lo + n_bins * bin_width), weights=w)
    # Gaussian smoothing (~1.6 bins)
    kernel_x = np.arange(-3, 4, dtype=np.float64)
    kernel = np.exp(-0.5 * (kernel_x / 1.5) ** 2)
    kernel /= kernel.sum()
    smooth = np.convolve(hist, kernel, mode="same")
    idx = int(np.argmax(smooth))
    centers = 0.5 * (edges[:-1] + edges[1:])
    peak = float(centers[idx])
    near = np.abs(v - peak) <= bin_width * 1.5
    if np.any(near) and float(w[near].sum()) > 0:
        order = np.argsort(v[near])
        vv, ww = v[near][order], w[near][order]
        cum = np.cumsum(ww)
        return float(vv[int(np.searchsorted(cum, 0.5 * cum[-1]))])
    return peak


def estimate_x_baseline_modal(
    ink_mask: np.ndarray,
    px_per_mm: float,
    *,
    origin_mm: tuple[float, float] = (0.0, 0.0),
) -> BaselineEstimate | None:
    """Estimate x-baseline and line tilt from a binary ink mask crop (H x W, nonzero = ink).

    ``origin_mm`` is the page-mm coordinate of pixel ``(0, 0)`` of ``ink_mask``.
    """
    if ink_mask.ndim != 2 or px_per_mm <= 0:
        return None
    ys, xs = np.nonzero(ink_mask > 0)
    if xs.size < 12 or int(xs.max() - xs.min()) < max(6, int(2.0 * px_per_mm)):
        return None

    ox_mm, oy_mm = float(origin_mm[0]), float(origin_mm[1])
    cols = np.unique(xs)
    bottoms = np.empty(cols.size, dtype=np.float64)
    tops = np.empty(cols.size, dtype=np.float64)
    weights = np.empty(cols.size, dtype=np.float64)
    # Column-wise bottom/top in px (vectorised via sorting by x then y)
    order = np.lexsort((ys, xs))
    sx, sy = xs[order], ys[order]
    splits = np.searchsorted(sx, cols)
    bounds = np.append(splits, sx.size)
    for i in range(cols.size):
        col_y = sy[bounds[i] : bounds[i + 1]]
        bottoms[i] = col_y[-1]
        tops[i] = col_y[0]
        weights[i] = math.sqrt(float(col_y.size))

    bin_px = max(1.0, 0.08 * px_per_mm)
    base_px = _modal_value(bottoms, weights, bin_px)

    # Local modal bottoms along the line for small-angle tilt (descenders > 0.65 mm excluded).
    band_px = 0.65 * px_per_mm
    bin_w = max(6, round(6.0 * px_per_mm))
    x_min, x_max = int(cols[0]), int(cols[-1])
    bx_list: list[float] = []
    by_list: list[float] = []
    bw_list: list[float] = []
    for start in range(x_min, x_max + 1, bin_w):
        sel = (cols >= start) & (cols < start + bin_w) & (np.abs(bottoms - base_px) <= band_px)
        if int(sel.sum()) < 3:
            continue
        bx_list.append(float(np.mean(cols[sel])))
        by_list.append(_modal_value(bottoms[sel], weights[sel], bin_px))
        bw_list.append(float(weights[sel].sum()))

    slope_px = 0.0
    intercept_px = base_px
    max_slope = math.tan(math.radians(MAX_LINE_TILT_DEG))
    if len(bx_list) >= 3 and (bx_list[-1] - bx_list[0]) >= 4.0 * px_per_mm:
        bx = np.asarray(bx_list)
        by = np.asarray(by_list)
        w = np.asarray(bw_list, dtype=np.float64)
        x_ref = float(np.mean(bx))
        dx = bx - x_ref
        for _ in range(3):
            sw = np.sqrt(w)
            design = np.column_stack([np.ones_like(dx), dx]) * sw[:, None]
            coef, *_ = np.linalg.lstsq(design, by * sw, rcond=None)
            resid = by - (coef[0] + coef[1] * dx)
            scale = max(bin_px * 1.5, 1.4826 * float(np.median(np.abs(resid))))
            huber = np.minimum(1.0, scale / np.maximum(np.abs(resid), 1e-9))
            w = np.asarray(bw_list) * huber
        slope_px = max(-max_slope, min(max_slope, float(coef[1])))
        intercept_px = float(coef[0]) - slope_px * x_ref

    body_cols = np.abs(bottoms - (intercept_px + slope_px * cols)) <= 0.45 * px_per_mm
    resid_px = (
        np.abs(bottoms[body_cols] - (intercept_px + slope_px * cols[body_cols]))
        if np.any(body_cols)
        else np.array([bin_px])
    )

    # x-height from modal lowercase tops on body columns (ignores sparse й/ё diacritics above)
    x_height_mm: float | None = None
    if int(body_cols.sum()) >= 6:
        depth_px = intercept_px + slope_px * cols[body_cols] - tops[body_cols]
        body_w = weights[body_cols]
        keep = (depth_px >= 0.6 * px_per_mm) & (depth_px <= 2.4 * px_per_mm)
        plausible = depth_px[keep]
        if plausible.size >= 4:
            x_height_mm = float(_modal_value(plausible, body_w[keep], bin_px)) / px_per_mm

    origin_x_px = float(np.median(cols))
    base_at_origin = intercept_px + slope_px * origin_x_px
    return BaselineEstimate(
        baseline_y_mm=oy_mm + base_at_origin / px_per_mm,
        slope=slope_px,
        x_height_mm=x_height_mm,
        origin_x_mm=ox_mm + origin_x_px / px_per_mm,
        median_residual_mm=float(np.median(resid_px)) / px_per_mm,
        sample_columns=int(body_cols.sum()),
    )


def shift_strokes_to_baseline(
    strokes: list[list[Point2]],
    est: BaselineEstimate | None,
    target_baseline_y_mm: float,
    *,
    deskew: bool = False,
    reference_x_mm: float | None = None,
) -> tuple[list[list[Point2]], float]:
    """Translate (and optionally de-tilt) strokes onto ``target_baseline_y_mm``.

    Descenders are never clipped or lifted: every point moves by the same baseline shift,
    so ``р, у, д`` legs cross the printed rule intact.
    """
    if not strokes:
        return [], 0.0
    if est is None:
        return [list(s) for s in strokes], 0.0
    xs = [p[0] for s in strokes for p in s]
    if not xs:
        return [list(s) for s in strokes], 0.0
    x_ref = float(reference_x_mm if reference_x_mm is not None else 0.5 * (min(xs) + max(xs)))
    y_ref = est.at(x_ref)
    dy = target_baseline_y_mm - y_ref
    if not deskew or abs(est.slope) < 1e-5:
        return [[(round(x, 4), round(y + dy, 4)) for x, y in s] for s in strokes], dy

    # Remove line slope around (x_ref, y_ref), then translate by dy
    ang = -math.atan(est.slope)
    ca, sa = math.cos(ang), math.sin(ang)
    out: list[list[Point2]] = []
    for s in strokes:
        pts: list[Point2] = []
        for x, y in s:
            rx, ry = x - x_ref, y - y_ref
            nx = x_ref + rx * ca - ry * sa
            ny = y_ref + rx * sa + ry * ca + dy
            pts.append((round(nx, 4), round(ny, 4)))
        out.append(pts)
    return out, dy


def densify_strokes(strokes: list[list[Point2]], step_mm: float = 0.25) -> list[tuple[float, float]]:
    """Sample polylines every ``step_mm`` so diagonal strokes participate in bin metrics."""
    pts: list[tuple[float, float]] = []
    for s in strokes:
        if not s:
            continue
        pts.append((float(s[0][0]), float(s[0][1])))
        for (x0, y0), (x1, y1) in itertools.pairwise(s):
            dist = math.hypot(x1 - x0, y1 - y0)
            n = max(1, math.ceil(dist / step_mm))
            for k in range(1, n + 1):
                t = k / n
                pts.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return pts


def measure_stroke_x_height_mm(strokes: list[list[Point2]], baseline_y_mm: float) -> float | None:
    """Modal lowercase body height above ``baseline_y_mm`` (excludes descenders & tall caps)."""
    pts = densify_strokes(strokes, step_mm=0.2)
    if len(pts) < 4:
        return None
    arr = np.asarray(pts, dtype=np.float64)
    near_base = arr[(arr[:, 1] >= baseline_y_mm - 2.6) & (arr[:, 1] <= baseline_y_mm + 0.35)]
    if near_base.shape[0] < 4:
        return None
    heights = baseline_y_mm - near_base[:, 1]
    # Upper envelope in 0.5 mm x-bins gives local letter tops
    x0 = float(near_base[:, 0].min())
    bins = np.floor((near_base[:, 0] - x0) / 0.5).astype(int)
    tops: list[float] = []
    for b in np.unique(bins):
        col = heights[bins == b]
        if col.size >= 2:
            tops.append(float(np.max(col)))
    top_arr = np.asarray(tops, dtype=np.float64)
    top_arr = top_arr[(top_arr >= 0.7) & (top_arr <= 2.4)]
    if top_arr.size == 0:
        return None
    val = _modal_value(top_arr, np.ones_like(top_arr), 0.08)
    return round(float(val), 3)


def estimate_strokes_baseline_mm(
    strokes: list[list[Point2]],
    *,
    fallback_y_mm: float | None = None,
) -> float | None:
    """Modal bottom of vector polylines in 0.5 mm x-bins (compensates skeleton inset vs ink edge)."""
    if not strokes:
        return fallback_y_mm
    xs_all = [p[0] for s in strokes for p in s]
    if not xs_all:
        return fallback_y_mm
    x0 = min(xs_all)
    sampled = densify_strokes(strokes, step_mm=0.15)
    arr = np.asarray(sampled, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] == 0:
        return fallback_y_mm
    bins = np.floor((arr[:, 0] - x0) / 0.5).astype(int)
    bottoms: list[float] = []
    weights: list[float] = []
    for b in np.unique(bins):
        col = arr[bins == b, 1]
        if col.size >= 2:
            bottoms.append(float(col.max()))
            weights.append(float(col.size))
    if len(bottoms) < 4:
        return fallback_y_mm
    b_arr = np.asarray(bottoms)
    w_arr = np.sqrt(np.asarray(weights))
    return float(_modal_value(b_arr, w_arr, 0.08))


def find_colliding_rows(
    row_strokes: list[list[list[Point2]]],
    *,
    clearance_mm: float = 0.08,
    bin_mm: float = 0.25,
) -> set[int]:
    """Return row indices whose ink touches/overlaps the next row at the same x-bin.

    Checks actual sampled stroke points (descenders of row ``i`` vs ascenders of row ``i+1``),
    not full-line bounding boxes, so sparse tails on a 5.69 mm grid do not cause false alarms.
    """
    colliding: set[int] = set()
    sampled = [densify_strokes(s) for s in row_strokes]
    for i in range(len(sampled) - 1):
        upper, lower = sampled[i], sampled[i + 1]
        if not upper or not lower:
            continue
        u = np.asarray(upper, dtype=np.float64)
        v = np.asarray(lower, dtype=np.float64)
        x0 = min(float(u[:, 0].min()), float(v[:, 0].min()))
        ub = np.floor((u[:, 0] - x0) / bin_mm).astype(int)
        vb = np.floor((v[:, 0] - x0) / bin_mm).astype(int)
        common = np.intersect1d(np.unique(ub), np.unique(vb))
        for b in common:
            u_low = float(u[ub == b, 1].max())
            v_high = float(v[vb == b, 1].min())
            if u_low > v_high - clearance_mm:
                colliding.update((i, i + 1))
                break
    return colliding
