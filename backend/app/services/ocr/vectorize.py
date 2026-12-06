"""Offline ``DirectVectorizeProvider``: ink mask -> skeleton -> spur prune -> targeted rule-crossing
micro-gap bridging (<= 0.45 mm) -> smoothing -> RDP -> single-line mm polylines.

Why targeted bridging matters: Stage 2 subtracts the black printed rule ``___``; where a blue
descender leg (``р, у, д``) crosses that black rule, colour subtraction can leave a ~0.2–0.45 mm
gap at the intersection. A blind morphological close would fuse neighbouring letters; instead we
pair opposite-side skeleton endpoints across ``rule_y_mm`` by distance AND tangent alignment.
"""

from __future__ import annotations

import itertools
import math
import threading
from collections.abc import Callable

import cv2
import numpy as np
from scipy.ndimage import convolve
from skimage.morphology import skeletonize

from backend.app.services.handwriting.models import Point2
from backend.app.services.ocr.base import OcrProvider, check_cancelled
from backend.app.services.ocr.models import OcrBlockInput, OcrBlockResult, OcrSettings
from backend.app.services.pdf_analyzer.geometry import polyline_length_mm, rdp_simplify

_NEIGHBOR_KERNEL = np.array([[1, 1, 1], [1, 0, 1], [1, 1, 1]], dtype=np.uint8)


def _degree_map(skel: np.ndarray) -> np.ndarray:
    return convolve(skel.astype(np.uint8), _NEIGHBOR_KERNEL, mode="constant", cval=0) * skel


def _neighbors(y: int, x: int, skel: np.ndarray) -> list[tuple[int, int]]:
    h, w = skel.shape
    out: list[tuple[int, int]] = []
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and skel[ny, nx]:
                out.append((ny, nx))
    return out


def _walk_branch(
    skel: np.ndarray, start: tuple[int, int], max_steps: int = 400
) -> tuple[list[tuple[int, int]], tuple[int, int]]:
    path = [start]
    prev: tuple[int, int] | None = None
    cur = start
    for _ in range(max_steps):
        nbs = [n for n in _neighbors(cur[0], cur[1], skel) if n != prev]
        if not nbs:
            return path, cur  # endpoint
        if len(nbs) >= 2 and len(path) > 1:
            return path, cur  # junction (or loop back to branch)
        nxt = nbs[0]
        if nxt in path:
            return path, nxt
        prev, cur = cur, nxt
        path.append(cur)
    return path, cur


def _prune_spurs(skel: np.ndarray, px_per_mm: float, spur_mm: float = 0.28) -> np.ndarray:
    out = skel.copy()
    max_spur_px = max(2, round(spur_mm * px_per_mm))
    for _ in range(4):
        deg = _degree_map(out)
        endpoints = list(zip(*np.nonzero((out > 0) & (deg == 1)), strict=False))
        to_remove: set[tuple[int, int]] = set()
        for ey, ex in endpoints:
            path, _end = _walk_branch(out, (int(ey), int(ex)), max_steps=max_spur_px + 2)
            if 2 <= len(path) <= max_spur_px + 1:
                end_deg = int(deg[path[-1][0], path[-1][1]])
                # Remove short spurs ending at a junction (never delete whole isolated dots)
                if end_deg >= 3:
                    to_remove.update(path[:-1])
        if not to_remove:
            break
        for y, x in to_remove:
            out[y, x] = 0
    return out


def _outward_tangent(skel: np.ndarray, tip: tuple[int, int], look_px: int = 4) -> tuple[float, float] | None:
    path = [tip]
    prev: tuple[int, int] | None = None
    cur = tip
    for _ in range(look_px):
        nbs = [n for n in _neighbors(cur[0], cur[1], skel) if n != prev]
        if len(nbs) != 1:
            break
        prev, cur = cur, nbs[0]
        path.append(cur)
    if len(path) < 2:
        return None
    # Outward direction from stroke body toward tip: tip - back_point
    dx = float(tip[1] - path[-1][1])
    dy = float(tip[0] - path[-1][0])
    norm = math.hypot(dx, dy)
    return (dx / norm, dy / norm) if norm > 1e-6 else None


def _bridge_rule_crossings(
    skel: np.ndarray,
    px_per_mm: float,
    *,
    rule_y_px: float | None,
    max_gap_mm: float = 0.45,
) -> int:
    """Connect skeleton endpoints across the printed rule (and tiny pen micro-gaps elsewhere)."""
    deg = _degree_map(skel)
    ys, xs = np.nonzero((skel > 0) & (deg == 1))
    if ys.size < 2:
        return 0
    tangents = [_outward_tangent(skel, (int(y), int(x))) for y, x in zip(ys, xs, strict=False)]
    used: set[int] = set()
    bridged = 0
    candidates: list[tuple[float, int, int]] = []
    for i in range(ys.size):
        for j in range(i + 1, ys.size):
            dy_mm = float(ys[j] - ys[i]) / px_per_mm
            dx_mm = float(xs[j] - xs[i]) / px_per_mm
            dist_mm = math.hypot(dx_mm, dy_mm)
            if dist_mm > max_gap_mm or dist_mm < 0.06:
                continue
            across_rule = False
            if rule_y_px is not None:
                ra = float(ys[i]) - rule_y_px
                rb = float(ys[j]) - rule_y_px
                in_band = abs(ra) <= 1.4 * px_per_mm and abs(rb) <= 1.4 * px_per_mm
                opposite = (ra * rb < 0.0) or (abs(ra) <= 0.15 * px_per_mm) or (abs(rb) <= 0.15 * px_per_mm)
                across_rule = in_band and opposite and abs(dx_mm) <= 0.38
            if not across_rule and dist_mm > 0.24:
                continue
            # Direction from tip i toward tip j must align with tip i's outward tangent
            ta, tb = tangents[i], tangents[j]
            ux, uy = dx_mm / dist_mm, dy_mm / dist_mm
            if across_rule:
                if abs(dy_mm) < 0.04:
                    continue
                if ta is not None and (ta[0] * ux + ta[1] * uy) < -0.05:
                    continue
                if tb is not None and (tb[0] * (-ux) + tb[1] * (-uy)) < -0.05:
                    continue
                # Prefer near-vertical rule crossings
                score = dist_mm + abs(dx_mm) * 0.8 - 0.15
            else:
                if ta is None or tb is None:
                    continue
                if (ta[0] * ux + ta[1] * uy) < 0.55 or (tb[0] * (-ux) + tb[1] * (-uy)) < 0.55:
                    continue
                score = dist_mm + 0.2
            candidates.append((score, i, j))
    candidates.sort()
    for _score, i, j in candidates:
        if i in used or j in used:
            continue
        cv2.line(skel, (int(xs[i]), int(ys[i])), (int(xs[j]), int(ys[j])), 1, thickness=1)
        used.update((i, j))
        bridged += 1
    return bridged


def _trace_polylines(skel: np.ndarray) -> list[list[tuple[int, int]]]:
    deg = _degree_map(skel)
    visited: set[tuple[tuple[int, int], tuple[int, int]]] = set()

    def edge_key(a: tuple[int, int], b: tuple[int, int]):
        return (a, b) if a <= b else (b, a)

    def walk(start: tuple[int, int], nxt: tuple[int, int]) -> list[tuple[int, int]]:
        path = [start]
        prev, cur = start, nxt
        visited.add(edge_key(start, nxt))
        path.append(cur)
        while True:
            if deg[cur[0], cur[1]] != 2:
                break
            nbs = [n for n in _neighbors(cur[0], cur[1], skel) if n != prev]
            if not nbs:
                break
            cand = [n for n in nbs if edge_key(cur, n) not in visited]
            if not cand:
                break
            n2 = cand[0]
            visited.add(edge_key(cur, n2))
            prev, cur = cur, n2
            path.append(cur)
        return path

    polylines: list[list[tuple[int, int]]] = []
    ys, xs = np.nonzero(skel > 0)
    if ys.size == 0:
        return []
    # 1) Endpoints first
    for y, x in zip(ys, xs, strict=False):
        if deg[y, x] == 1:
            for nb in _neighbors(int(y), int(x), skel):
                if edge_key((int(y), int(x)), nb) not in visited:
                    polylines.append(walk((int(y), int(x)), nb))
    # 2) Junction branches
    for y, x in zip(ys, xs, strict=False):
        if deg[y, x] >= 3:
            for nb in _neighbors(int(y), int(x), skel):
                if edge_key((int(y), int(x)), nb) not in visited:
                    polylines.append(walk((int(y), int(x)), nb))
    # 3) Closed loops / isolated dots
    for y, x in zip(ys, xs, strict=False):
        node = (int(y), int(x))
        nbs = _neighbors(node[0], node[1], skel)
        if not nbs:
            polylines.append([node])
            continue
        for nb in nbs:
            if edge_key(node, nb) not in visited:
                polylines.append(walk(node, nb))
    return polylines


def _smooth_px_path(path: list[tuple[int, int]]) -> list[tuple[float, float]]:
    if len(path) <= 2:
        return [(float(x), float(y)) for y, x in path]
    if len(path) == 1:
        y, x = path[0]
        return [(float(x) - 0.4, float(y)), (float(x) + 0.4, float(y))]
    # Sub-sample dense pixel staircases first (every ~2 px), then light [0.25, 0.5, 0.25] smoothing
    pts = [(float(x), float(y)) for y, x in path]
    if len(pts) >= 6:
        reduced = [pts[0]]
        acc = 0.0
        for a, b in itertools.pairwise(pts):
            acc += math.hypot(b[0] - a[0], b[1] - a[1])
            if acc >= 1.8:
                reduced.append(b)
                acc = 0.0
        if reduced[-1] != pts[-1]:
            reduced.append(pts[-1])
        pts = reduced
    if len(pts) >= 4:
        sm = [pts[0]]
        for i in range(1, len(pts) - 1):
            px, py = pts[i - 1]
            cx, cy = pts[i]
            nx, ny = pts[i + 1]
            sm.append((0.25 * px + 0.5 * cx + 0.25 * nx, 0.25 * py + 0.5 * cy + 0.25 * ny))
        sm.append(pts[-1])
        pts = sm
    return pts


def transform_vectorized_strokes(
    strokes: list[list[Point2]],
    *,
    slant_delta_deg: float = 0.0,
    scale_x: float = 1.0,
    micro_wobble: float = 0.0,
    baseline_y_mm: float | None = None,
    seed_salt: int = 0,
) -> list[list[Point2]]:
    if not strokes or (abs(slant_delta_deg) < 1e-6 and abs(scale_x - 1.0) < 1e-6 and micro_wobble <= 1e-6):
        return strokes
    xs = [p[0] for s in strokes for p in s]
    if not xs:
        return strokes
    x_anchor = min(xs)
    base_y = (
        baseline_y_mm
        if baseline_y_mm is not None
        else sum(p[1] for s in strokes for p in s) / max(1, sum(len(s) for s in strokes))
    )
    tan_d = math.tan(math.radians(slant_delta_deg))
    phase = (seed_salt % 628) / 100.0
    out: list[list[Point2]] = []
    for s in strokes:
        pts: list[Point2] = []
        for x, y in s:
            nx = x_anchor + (x - x_anchor) * scale_x + (base_y - y) * tan_d
            ny = y + micro_wobble * math.sin(nx * (2.0 * math.pi / 4.3) + phase)
            pts.append((round(nx, 4), round(ny, 4)))
        out.append(pts)
    return out


def vectorize_ink_crop(
    mask_crop: np.ndarray,
    px_per_mm: float,
    *,
    origin_mm: tuple[float, float] = (0.0, 0.0),
    rule_y_mm: float | None = None,
    max_bridge_mm: float = 0.45,
    cut_below_mm: float | None = None,
    min_len_mm: float = 0.14,
    epsilon_mm: float = 0.055,
) -> list[list[Point2]]:
    """Full offline vectorization pipeline on a binary mask crop -> page-mm single-line strokes."""
    if mask_crop.ndim != 2 or mask_crop.size == 0:
        return []
    mask = (mask_crop > 0).astype(np.uint8)
    if cut_below_mm is not None:
        cut_py = math.floor((cut_below_mm - origin_mm[1]) * px_per_mm)
        if cut_py <= 0:
            return []
        if cut_py < mask.shape[0]:
            mask[cut_py:, :] = 0
    # Drop isolated 1-2 px noise specks (< 0.08 mm diameter)
    n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    min_area = max(2, int((0.06 * px_per_mm) ** 2))
    clean = np.zeros_like(mask)
    for lbl in range(1, n_labels):
        if int(stats[lbl, cv2.CC_STAT_AREA]) >= min_area:
            clean[labels == lbl] = 1
    if not np.any(clean):
        return []

    skel = skeletonize(clean > 0).astype(np.uint8)
    skel = _prune_spurs(skel, px_per_mm, spur_mm=0.28)
    rule_y_px = (rule_y_mm - origin_mm[1]) * px_per_mm if rule_y_mm is not None else None
    _bridge_rule_crossings(skel, px_per_mm, rule_y_px=rule_y_px, max_gap_mm=max_bridge_mm)
    skel = _prune_spurs(skel, px_per_mm, spur_mm=0.16)

    ox, oy = origin_mm
    strokes: list[list[Point2]] = []
    for path in _trace_polylines(skel):
        sm = _smooth_px_path(path)
        mm_pts: list[Point2] = [
            (round(ox + (x + 0.5) / px_per_mm, 4), round(oy + (y + 0.5) / px_per_mm, 4)) for x, y in sm
        ]
        simplified = rdp_simplify(mm_pts, epsilon_mm=epsilon_mm)
        if len(simplified) < 2:
            continue
        if polyline_length_mm(simplified) >= min_len_mm:
            strokes.append(simplified)
    strokes.sort(key=lambda s: (min(p[0] for p in s), min(p[1] for p in s)))
    return strokes


class DirectVectorizeProvider(OcrProvider):
    """Offline provider entry: marks blocks for direct single-line vectorization (no text OCR)."""

    name = "direct_vectorize"

    def recognize_batch(
        self,
        items: list[OcrBlockInput],
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
        on_request: Callable[[], None] | None = None,
    ) -> dict[str, OcrBlockResult]:
        del settings, api_key
        check_cancelled(cancel_event)
        if on_request is not None:
            on_request()
        return {
            item.block_id: OcrBlockResult(block_id=item.block_id, text="", confidence=1.0, provider=self.name)
            for item in items
        }

    def test_connection(
        self,
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[bool, str]:
        del settings, api_key, cancel_event
        return True, "Прямая векторизация готова: скелетизация + сшивание хвостов <= 0.45 мм офлайн"
