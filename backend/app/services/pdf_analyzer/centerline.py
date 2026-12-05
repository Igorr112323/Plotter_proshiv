"""Skeletonization & graph-based centerline tracing into single-line mm polylines."""

from __future__ import annotations

import cv2
import numpy as np
from skimage.morphology import skeletonize

from backend.app.services.pdf_analyzer.geometry import polyline_length_mm, rdp_simplify
from backend.app.services.pdf_analyzer.models import PointMm

_NEIGHBORS: tuple[tuple[int, int], ...] = (
    (-1, -1),
    (-1, 0),
    (-1, 1),
    (0, -1),
    (0, 1),
    (1, -1),
    (1, 0),
    (1, 1),
)


def _prune_spurs(skel: np.ndarray, min_spur_px: float, iterations: int = 3) -> np.ndarray:
    skel = skel.copy()
    for _ in range(iterations):
        coords = np.argwhere(skel)
        if len(coords) == 0:
            break
        pts = {(int(r), int(c)) for r, c in coords}

        def neighbors(p: tuple[int, int], current_pts: set[tuple[int, int]] = pts) -> list[tuple[int, int]]:
            return [(p[0] + dr, p[1] + dc) for dr, dc in _NEIGHBORS if (p[0] + dr, p[1] + dc) in current_pts]

        endpoints = [p for p in pts if len(neighbors(p)) == 1]
        to_remove: set[tuple[int, int]] = set()
        for start in endpoints:
            path = [start]
            visited = {start}
            cur = start
            length = 0.0
            while True:
                nbs = [n for n in neighbors(cur) if n not in visited]
                if not nbs:
                    break
                nxt = nbs[0]
                length += float(np.hypot(nxt[0] - cur[0], nxt[1] - cur[1]))
                visited.add(nxt)
                path.append(nxt)
                cur = nxt
                if len(neighbors(cur)) != 2:
                    break
                if length > min_spur_px * 2:
                    break
            if len(neighbors(cur)) >= 3 and length <= min_spur_px:
                to_remove.update(path[:-1])  # keep junction pixel
        if not to_remove:
            break
        for r, c in to_remove:
            skel[r, c] = False
    return skel


def trace_binary_centerlines(
    crop_mask: np.ndarray,
    origin_mm: tuple[float, float],
    px_per_mm: float,
    epsilon_mm: float = 0.08,
    min_len_mm: float = 0.6,
) -> list[list[PointMm]]:
    """Trace all branches of a binary crop into simplified single-line polylines in mm."""
    if crop_mask.size == 0 or not np.any(crop_mask):
        return []
    padded = np.pad(crop_mask > 0, 1, mode="constant", constant_values=False)
    skel = skeletonize(padded)
    skel = _prune_spurs(skel, min_spur_px=0.45 * px_per_mm)
    coords = np.argwhere(skel)
    if len(coords) < 2:
        return []

    pts = {(int(r), int(c)) for r, c in coords}
    adj: dict[tuple[int, int], list[tuple[int, int]]] = {
        p: [(p[0] + dr, p[1] + dc) for dr, dc in _NEIGHBORS if (p[0] + dr, p[1] + dc) in pts] for p in pts
    }
    visited_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    raw_paths_px: list[list[tuple[int, int]]] = []

    def mark_edge(a: tuple[int, int], b: tuple[int, int]) -> None:
        visited_edges.add((a, b))
        visited_edges.add((b, a))

    nodes = [p for p, nbs in adj.items() if len(nbs) != 2]
    for node in nodes:
        for nb in adj[node]:
            if (node, nb) in visited_edges:
                continue
            path = [node, nb]
            mark_edge(node, nb)
            prev, cur = node, nb
            while len(adj[cur]) == 2:
                nxt = adj[cur][0] if adj[cur][1] == prev else adj[cur][1]
                if (cur, nxt) in visited_edges:
                    break
                mark_edge(cur, nxt)
                path.append(nxt)
                prev, cur = cur, nxt
            raw_paths_px.append(path)

    # Remaining unvisited edges belong to closed loops (all degree 2)
    for start in sorted(pts):
        for nb in adj[start]:
            if (start, nb) in visited_edges:
                continue
            path = [start, nb]
            mark_edge(start, nb)
            prev, cur = start, nb
            while cur != start:
                nbs = [n for n in adj[cur] if n != prev]
                if not nbs:
                    break
                nxt = nbs[0]
                if (cur, nxt) in visited_edges:
                    path.append(nxt)
                    break
                mark_edge(cur, nxt)
                path.append(nxt)
                prev, cur = cur, nxt
            raw_paths_px.append(path)

    ox_mm, oy_mm = origin_mm
    polylines: list[list[PointMm]] = []
    for path in raw_paths_px:
        if len(path) < 2:
            continue
        mm_pts: list[PointMm] = [
            (round(ox_mm + (c - 1 + 0.5) / px_per_mm, 4), round(oy_mm + (r - 1 + 0.5) / px_per_mm, 4))
            for r, c in path
        ]
        simplified = rdp_simplify(mm_pts, epsilon_mm)
        if len(simplified) >= 2 and polyline_length_mm(simplified) >= min_len_mm:
            polylines.append(simplified)

    polylines.sort(key=lambda p: -polyline_length_mm(p))
    return polylines


def morphology_bridge_gaps(mask: np.ndarray, px_per_mm: float, max_gap_mm: float = 0.22) -> np.ndarray:
    """Close tiny breaks along strokes (e.g. crossing a printed rule) without merging letters."""
    r = max(1, round(max_gap_mm * px_per_mm * 0.5))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    return (cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, kernel) > 0).astype(np.uint8)
