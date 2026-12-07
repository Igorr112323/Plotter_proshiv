"""Universal offline ``Font -> Single-Line StrokePack`` converter (no Inkscape required).

Supported inputs:
  * ``.ttf`` / ``.otf`` / ``.woff`` / ``.woff2`` — FreeType high-res raster (256 px x-height),
    Distance Transform + Lee skeletonization, geodesic junction clustering (no ``>--<`` diamonds
    on ``х/ж/к/ф``), radius-proportional spur pruning, minimum-turn continuation tracing,
    corner-preserving spline smoothing + RDP, post-pass diacritics, auto entry/exit anchors.
  * ``.svg`` — SVG 1.1 Font (``<font><glyph unicode=... d=...>``) with full path grammar
    ``M/L/H/V/C/S/Q/T/A/Z``; centerline paths are kept losslessly, filled outlines are skeletonized.
  * ``.jhf`` — Hershey / EMS single-line vector fonts (``" R"`` pen-up, left/right bearings).

All output glyphs are normalized to ``baseline_y = 0``, ``x_height = 1.0`` (Y down) and de-slanted
by the pack's measured stem slant so writer-level ``slant_deg`` applies uniformly across authors.
"""

from __future__ import annotations

import math
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter1d
from skimage.morphology import skeletonize

from backend.app.services.handwriting.models import AnchorType, Point2
from backend.app.services.handwriting.pack_models import (
    PackAllograph,
    PackInfo,
    StrokePack,
)

PixPt = tuple[int, int]  # (row, col)


@dataclass(frozen=True)
class ImporterOptions:
    x_height_px: int = 256
    junction_radius_ratio: float = 1.05
    spur_radius_ratio: float = 1.45
    smooth_sigma_px: float = 1.5
    rdp_eps_px: float = 0.60
    out_step: float = 0.055  # normalized x-height units between output samples
    axes: dict[str, float] | None = None


DEFAULT_OPTIONS = ImporterOptions()


# ---------------------------------------------------------------------------
# Polyline helpers
# ---------------------------------------------------------------------------


def _arc_lengths(pts: np.ndarray) -> np.ndarray:
    if len(pts) < 2:
        return np.zeros(len(pts), dtype=np.float64)
    d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(d)])


def resample_polyline(pts: np.ndarray, step: float, *, closed: bool = False) -> np.ndarray:
    pts = np.asarray(pts, dtype=np.float64)
    if len(pts) < 2 or step <= 0:
        return pts
    if closed and np.linalg.norm(pts[0] - pts[-1]) > 1e-9:
        pts = np.vstack([pts, pts[0]])
    s = _arc_lengths(pts)
    total = float(s[-1])
    if total < 1e-9:
        return pts[:1]
    n = max(2, round(total / step) + (0 if closed else 1))
    grid = np.linspace(0.0, total, n, endpoint=not closed)
    x = np.interp(grid, s, pts[:, 0])
    y = np.interp(grid, s, pts[:, 1])
    out = np.column_stack([x, y])
    if closed:
        out = np.vstack([out, out[0]])
    return out


def rdp(pts: np.ndarray, eps: float) -> np.ndarray:
    """Iterative Ramer–Douglas–Peucker (no recursion limit on dense skeletons)."""
    n = len(pts)
    if n <= 2 or eps <= 0:
        return pts
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    stack: list[tuple[int, int]] = [(0, n - 1)]
    while stack:
        i0, i1 = stack.pop()
        if i1 <= i0 + 1:
            continue
        a = pts[i0]
        b = pts[i1]
        ab = b - a
        seg = float(np.hypot(ab[0], ab[1]))
        mid = pts[i0 + 1 : i1]
        if seg < 1e-12:
            dists = np.linalg.norm(mid - a, axis=1)
        else:
            dists = np.abs(ab[0] * (a[1] - mid[:, 1]) - (a[0] - mid[:, 0]) * ab[1]) / seg
        k = int(np.argmax(dists))
        if float(dists[k]) > eps:
            idx = i0 + 1 + k
            keep[idx] = True
            stack.append((i0, idx))
            stack.append((idx, i1))
    return pts[keep]


def smooth_polyline(pts: np.ndarray, sigma: float, *, closed: bool = False) -> np.ndarray:
    """Corner-preserving Gaussian smoothing on uniformly resampled points."""
    if len(pts) < 5 or sigma <= 0:
        return pts
    core = pts[:-1] if closed and len(pts) > 3 else pts
    if len(core) < 5:
        return pts
    sm = gaussian_filter1d(core, sigma=sigma, axis=0, mode="wrap" if closed else "nearest")
    # Preserve intentional pen reversals / sharp cusps (п, т, 7 serifs)
    prev_v = core[1:-1] - core[:-2]
    next_v = core[2:] - core[1:-1]
    ln = np.maximum(1e-9, np.linalg.norm(prev_v, axis=1) * np.linalg.norm(next_v, axis=1))
    cos_a = np.clip(np.sum(prev_v * next_v, axis=1) / ln, -1.0, 1.0)
    sharp = cos_a < 0.35  # turn > ~70°
    blend = np.ones(len(core), dtype=np.float64)
    blend[1:-1] = np.where(sharp, 0.35, 1.0)
    out = core + (sm - core) * blend[:, None]
    if not closed:
        out[0] = pts[0]
        out[-1] = pts[-1]
        return out
    return np.vstack([out, out[0]])


# ---------------------------------------------------------------------------
# Skeleton graph: junction clustering, spur pruning & continuation tracing
# ---------------------------------------------------------------------------


def _build_adjacency(sk: np.ndarray) -> dict[PixPt, set[PixPt]]:
    pts = set(map(tuple, np.argwhere(sk)))
    adj: dict[PixPt, set[PixPt]] = {p: set() for p in pts}
    for y, x in pts:
        p = (y, x)
        for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
            q = (y + dy, x + dx)
            if q not in pts:
                continue
            if dy != 0 and dx != 0 and ((y + dy, x) in pts or (y, x + dx) in pts):
                continue  # suppress 2x2 diagonal triangle edges
            adj[p].add(q)
            adj[q].add(p)
    return adj


def _cluster_junctions(
    adj: dict[PixPt, set[PixPt]],
    dist: np.ndarray,
    ratio: float,
    max_radius_px: float = 13.5,
) -> tuple[dict[PixPt, int], list[set[PixPt]]]:
    junctions = sorted(p for p, nb in adj.items() if len(nb) >= 3)
    # Pre-merge touching junction pixels so staircase triples seed one BFS, not dozens
    jset = set(junctions)
    owner: dict[PixPt, int] = {}
    clusters: list[set[PixPt]] = []
    for seed in junctions:
        if seed in owner:
            continue
        cid = len(clusters)
        comp: set[PixPt] = set()
        core_q: deque[PixPt] = deque([seed])
        owner[seed] = cid
        comp.add(seed)
        while core_q:
            p = core_q.popleft()
            for q in adj[p]:
                if q in jset and q not in owner:
                    owner[q] = cid
                    comp.add(q)
                    core_q.append(q)
        queue: deque[tuple[PixPt, float]] = deque((p, 0.0) for p in sorted(comp))
        while queue:
            p, d = queue.popleft()
            r_lim = min(max_radius_px, max(1.6, ratio * float(dist[p])))
            for q in adj[p]:
                if q in owner:
                    continue
                nd = d + math.hypot(q[0] - p[0], q[1] - p[1])
                if nd <= r_lim:
                    owner[q] = cid
                    comp.add(q)
                    queue.append((q, nd))
        clusters.append(comp)
    return owner, clusters


@dataclass
class _Chain:
    pts: list[PixPt]  # (row, col), ordered a -> b
    node_a: tuple[str, Any]
    node_b: tuple[str, Any]
    used: bool = False

    @property
    def key(self) -> frozenset[PixPt]:
        return frozenset((self.pts[0], self.pts[-1]))


def _extract_chains(
    adj: dict[PixPt, set[PixPt]], owner: dict[PixPt, int]
) -> tuple[list[_Chain], dict[tuple[str, Any], list[int]]]:
    incident: dict[tuple[str, Any], list[int]] = {}

    def reg(idx: int, node: tuple[str, Any]) -> None:
        incident.setdefault(node, []).append(idx)

    def cl_node(p: PixPt) -> tuple[str, Any]:
        return ("cl", owner[p])

    visited_edges: set[frozenset[PixPt]] = set()
    chains: list[_Chain] = []

    # Isolated single-pixel dots
    for p in sorted(adj):
        if not adj[p]:
            idx = len(chains)
            chains.append(_Chain([p], ("end", p), ("end", p)))
            visited_edges.add(frozenset((p, p)))

    # Start from terminals (endpoints or cluster ports)
    terminals = [p for p in sorted(adj) if adj[p] and (len(adj[p]) != 2 or any(q in owner for q in adj[p]))]
    for start in terminals:
        for nxt in sorted(adj[start]):
            ekey = frozenset((start, nxt))
            if ekey in visited_edges:
                continue
            visited_edges.add(ekey)
            if start in owner and owner.get(nxt) == owner[start]:
                # Internal cluster edges are represented by the junction centre,
                # not independent tiny strokes (which produce loops and whiskers).
                continue
            path = [start, nxt]
            prev, cur = start, nxt
            while True:
                if cur in owner:
                    na = cl_node(start) if start in owner else ("end", start)
                    nb = cl_node(cur)
                    idx = len(chains)
                    chains.append(_Chain(path, na, nb))
                    reg(idx, na)
                    reg(idx, nb)
                    break
                nbors = [q for q in adj[cur] if q != prev]
                if len(adj[cur]) != 2 or not nbors:
                    na = cl_node(start) if start in owner else ("end", start)
                    nb = ("end", cur)
                    idx = len(chains)
                    chains.append(_Chain(path, na, nb))
                    reg(idx, na)
                    reg(idx, nb)
                    break
                q = nbors[0]
                ek = frozenset((cur, q))
                if ek in visited_edges:
                    break
                visited_edges.add(ek)
                path.append(q)
                prev, cur = cur, q

    # Remaining unvisited edges = pure closed loops (о, 0, 8)
    for start in sorted(adj):
        for nxt in sorted(adj[start]):
            ek = frozenset((start, nxt))
            if ek in visited_edges or start in owner or nxt in owner:
                continue
            visited_edges.add(ek)
            path = [start, nxt]
            prev, cur = start, nxt
            while True:
                nbors = [q for q in adj[cur] if q != prev]
                if not nbors:
                    break
                q = nbors[0]
                ek2 = frozenset((cur, q))
                if ek2 in visited_edges:
                    if q == start:
                        path.append(start)
                    break
                visited_edges.add(ek2)
                path.append(q)
                prev, cur = cur, q
            if len(path) >= 3:
                chains.append(_Chain(path, ("loop", start), ("loop", start)))
    return chains, incident


def _chain_xy(chain_pts: list[PixPt]) -> np.ndarray:
    return np.asarray([(float(x), float(y)) for y, x in chain_pts], dtype=np.float64)


def _prune_spur_chains(
    chains: list[_Chain],
    incident: dict[tuple[str, Any], list[int]],
    dist: np.ndarray,
    clusters: list[set[PixPt]],
    ratio: float,
) -> None:
    cl_radius = [float(np.mean([dist[p] for p in comp])) if comp else 1.0 for comp in clusters]
    bottom_y = max((p[0] for ch in chains for p in ch.pts), default=0)
    for _ in range(3):
        changed = False
        for idx, ch in enumerate(chains):
            if ch.used:
                continue
            for end_side, node_end, node_cl in (
                (True, ch.node_a, ch.node_b),
                (False, ch.node_b, ch.node_a),
            ):
                if node_end[0] != "end" or node_cl[0] != "cl":
                    continue
                tip: PixPt = node_end[1]
                if len(incident.get(node_end, [])) > 1:
                    continue
                xy = _chain_xy(ch.pts if end_side else ch.pts[::-1])
                length = float(_arc_lengths(xy)[-1])
                r_j = cl_radius[int(node_cl[1])]
                r_tip = float(dist[tip])
                # Never erase a genuine descender tail (ц/щ) or real short stroke
                if tip[0] >= bottom_y - 1 and length > 1.1 * r_j:
                    continue
                if length < max(3.2, ratio * r_j) and length < 2.1 * max(r_tip, r_j):
                    ch.used = True
                    incident[node_end] = [i for i in incident.get(node_end, []) if i != idx]
                    incident[node_cl] = [i for i in incident.get(node_cl, []) if i != idx]
                    changed = True
                    break
        if not changed:
            break


def _halfedge_vector(xy_from_node: np.ndarray, center: np.ndarray, reach: float) -> np.ndarray:
    s = _arc_lengths(xy_from_node)
    target = min(float(s[-1]), max(3.5, reach))
    k = int(np.searchsorted(s, target))
    k = max(1, min(len(xy_from_node) - 1, k))
    v = xy_from_node[k] - center
    if np.linalg.norm(v) < 1e-6:
        v = xy_from_node[-1] - xy_from_node[0]
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else np.asarray([1.0, 0.0])


def skeletonize_mask(
    mask: np.ndarray, *, options: ImporterOptions = DEFAULT_OPTIONS
) -> tuple[list[np.ndarray], list[bool]]:
    """Trace a binary ink component into smooth single-line polylines ``[(x, y), ...]`` px."""
    mask_u8 = (mask > 0).astype(np.uint8)
    if int(mask_u8.sum()) == 0:
        return [], []
    padded = np.pad(mask_u8, 2, mode="constant")
    dist = cv2.distanceTransform(padded, cv2.DIST_L2, 5)
    sk = skeletonize(padded > 0)
    adj = _build_adjacency(sk)
    if not adj:
        return [], []
    owner, clusters = _cluster_junctions(adj, dist, options.junction_radius_ratio)
    chains, incident = _extract_chains(adj, owner)
    _prune_spur_chains(chains, incident, dist, clusters, options.spur_radius_ratio)
    # Drop isolated single pixels unless the whole component is a dot
    nontrivial = [c for c in chains if not c.used and len(c.pts) >= 2]
    if nontrivial:
        for idx, c in enumerate(chains):
            if not c.used and len(c.pts) < 2:
                c.used = True
                for nd in (c.node_a, c.node_b):
                    incident[nd] = [i for i in incident.get(nd, []) if i != idx]

    # Cluster centres (in x, y px)
    cl_center: dict[int, np.ndarray] = {}
    cl_reach: dict[int, float] = {}
    for cid, comp in enumerate(clusters):
        arr = np.asarray([(float(x), float(y)) for y, x in comp], dtype=np.float64)
        w = np.asarray([max(0.5, float(dist[p])) for p in comp], dtype=np.float64)
        cl_center[cid] = (arr * w[:, None]).sum(axis=0) / max(1e-9, w.sum())
        cl_reach[cid] = max(3.0, 2.2 * float(w.mean()))

    # Oriented pieces: each active chain contributes directed segment(s)
    segments: list[tuple[np.ndarray, tuple[str, Any], tuple[str, Any]]] = []
    for c in chains:
        if c.used:
            continue
        xy = _chain_xy(c.pts)
        segments.append((xy, c.node_a, c.node_b))

    # Opposite outward tangents continue straight through a junction (minimum dot).
    active_at_cluster: dict[int, list[int]] = {}
    for seg_i, (_xy, na, nb) in enumerate(segments):
        for is_start, nd in ((True, na), (False, nb)):
            if nd[0] == "cl":
                active_at_cluster.setdefault(int(nd[1]), []).append(seg_i * 2 + (0 if is_start else 1))

    def he_segment(he: int) -> tuple[int, bool]:
        return he // 2, (he % 2 == 0)

    def he_node(he: int) -> tuple[str, Any]:
        si, at_start = he_segment(he)
        return segments[si][1] if at_start else segments[si][2]

    # Build continuation graph over half-edges: external nodes vs paired half-edges
    next_from_he: dict[int, tuple[int, np.ndarray | None]] = {}
    free_terminal_he: set[int] = set()
    for he in range(2 * len(segments)):
        nd = he_node(he)
        if nd[0] != "cl":
            free_terminal_he.add(he)

    for cid, hes in active_at_cluster.items():
        center = cl_center[cid]
        reach = cl_reach[cid]
        vecs: dict[int, np.ndarray] = {}
        for he in hes:
            si, at_start = he_segment(he)
            xy = segments[si][0]
            outward = xy if at_start else xy[::-1]
            vecs[he] = _halfedge_vector(outward, center, reach)
        remaining = set(hes)
        if len(remaining) == 4:
            rem = sorted(remaining)
            best4: tuple[int, int, int, int] | None = None
            best_score = 3.0
            for (a, b), (c, d) in (((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2))):
                h1, h2, h3, h4 = rem[a], rem[b], rem[c], rem[d]
                if h1 // 2 == h2 // 2 or h3 // 2 == h4 // 2:
                    continue
                sc = float(np.dot(vecs[h1], vecs[h2]) + np.dot(vecs[h3], vecs[h4]))
                if sc < best_score:
                    best_score = sc
                    best4 = (h1, h2, h3, h4)
            if best4 is not None:
                h1, h2, h3, h4 = best4
                next_from_he[h1] = (h2, center)
                next_from_he[h2] = (h1, center)
                next_from_he[h3] = (h4, center)
                next_from_he[h4] = (h3, center)
                remaining.clear()
        while len(remaining) >= 2:
            rem = sorted(remaining)
            vmat = np.vstack([vecs[h] for h in rem])
            dots = vmat @ vmat.T
            seg_ids = np.asarray([h // 2 for h in rem])
            dots[seg_ids[:, None] == seg_ids[None, :]] = 10.0
            flat = int(np.argmin(dots))
            i, j = divmod(flat, len(rem))
            if float(dots[i, j]) >= 5.0:
                break
            a, b = rem[i], rem[j]
            next_from_he[a] = (b, center)
            next_from_he[b] = (a, center)
            remaining.discard(a)
            remaining.discard(b)
        for he in remaining:
            free_terminal_he.add(he)

    # Assemble maximal polylines by walking segment -> paired half-edge -> segment ...
    visited_seg: set[int] = set()
    out_polys: list[np.ndarray] = []
    out_closed: list[bool] = []

    def walk(start_he: int) -> None:
        pts_acc: list[np.ndarray] = []
        he = start_he
        closed = False
        for _ in range(4 * len(segments) + 4):
            si, at_start = he_segment(he)
            if si in visited_seg:
                if si == start_he // 2 and he != start_he:
                    closed = True
                break
            visited_seg.add(si)
            xy = segments[si][0]
            directed = xy if at_start else xy[::-1]  # enter at `he` end, leave at opposite end
            pts_acc.append(directed)
            exit_he = si * 2 + (1 if at_start else 0)
            if exit_he == start_he:
                closed = True
                break
            if exit_he in next_from_he:
                other_he, bridge = next_from_he[exit_he]
                if bridge is not None:
                    pts_acc.append(bridge[None, :])
                he = other_he
                continue
            break
        if not pts_acc:
            return
        arr = np.vstack(pts_acc)
        # Deduplicate consecutive near-identical points
        if len(arr) >= 2:
            keep = np.ones(len(arr), dtype=bool)
            keep[1:] = np.linalg.norm(np.diff(arr, axis=0), axis=1) > 1e-6
            arr = arr[keep]
        if closed and len(arr) >= 3:
            if np.linalg.norm(arr[0] - arr[-1]) > 1e-6:
                arr = np.vstack([arr, arr[0]])
            arr = smooth_polyline(
                resample_polyline(arr, 1.0, closed=True), options.smooth_sigma_px, closed=True
            )
            arr = rdp(arr, options.rdp_eps_px)
        elif len(arr) >= 2 and float(_arc_lengths(arr)[-1]) > 2.5:
            arr = smooth_polyline(resample_polyline(arr, 1.0), options.smooth_sigma_px)
            arr = rdp(arr, options.rdp_eps_px)
        if len(arr) >= 2 or closed:
            out_polys.append(arr)
            out_closed.append(closed)

    for he in sorted(free_terminal_he):
        if he // 2 not in visited_seg:
            walk(he)
    for si in range(len(segments)):
        if si not in visited_seg:
            walk(si * 2)

    # Prune tiny closed corner triangles (< ~3r perimeter) left by thick brush corners
    if len(out_polys) > 1:
        mean_r = float(dist[sk].mean()) if int(sk.sum()) else 2.0
        min_perim = max(9.0, 3.2 * mean_r, 0.26 * float(options.x_height_px))
        kept_p: list[np.ndarray] = []
        kept_c: list[bool] = []
        for poly, cl in zip(out_polys, out_closed, strict=True):
            if cl and float(_arc_lengths(poly)[-1]) < min_perim:
                continue
            kept_p.append(poly)
            kept_c.append(cl)
        if kept_p:
            out_polys, out_closed = kept_p, kept_c

    # Shift back from 2-px padding
    out_polys = [p - 2.0 for p in out_polys]
    return out_polys, out_closed


# ---------------------------------------------------------------------------
# SVG path parser (M/L/H/V/C/S/Q/T/A/Z) & SVG 1.1 Font importer
# ---------------------------------------------------------------------------

_PATH_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_ARITY = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def _flatten_arc(
    p0: np.ndarray, rx: float, ry: float, phi_deg: float, large: int, sweep: int, p1: np.ndarray
) -> np.ndarray:
    """SVG 1.1 endpoint -> center elliptical arc parameterization."""
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-9 or ry < 1e-9 or np.linalg.norm(p1 - p0) < 1e-9:
        return np.asarray([p1])
    phi = math.radians(phi_deg)
    cp, sp = math.cos(phi), math.sin(phi)
    d2 = (p0 - p1) / 2.0
    x1 = cp * d2[0] + sp * d2[1]
    y1 = -sp * d2[0] + cp * d2[1]
    lam = (x1 / rx) ** 2 + (y1 / ry) ** 2
    if lam > 1.0:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    coef = math.sqrt(max(0.0, num / den)) if den > 1e-12 else 0.0
    if large == sweep:
        coef = -coef
    cx1 = coef * (rx * y1 / ry)
    cy1 = coef * (-ry * x1 / rx)
    cx = cp * cx1 - sp * cy1 + (p0[0] + p1[0]) / 2.0
    cy = sp * cx1 + cp * cy1 + (p0[1] + p1[1]) / 2.0
    u = np.asarray([(x1 - cx1) / rx, (y1 - cy1) / ry])
    v = np.asarray([(-x1 - cx1) / rx, (-y1 - cy1) / ry])
    th0 = math.atan2(u[1], u[0])
    dth = math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])
    if not sweep and dth > 0:
        dth -= 2.0 * math.pi
    elif sweep and dth < 0:
        dth += 2.0 * math.pi
    n = max(4, math.ceil(abs(dth) / (math.pi / 24.0)))
    ts = np.linspace(th0, th0 + dth, n + 1)[1:]
    xs = cx + rx * np.cos(ts) * cp - ry * np.sin(ts) * sp
    ys = cy + rx * np.cos(ts) * sp + ry * np.sin(ts) * cp
    return np.column_stack([xs, ys])


def parse_svg_path(d: str, *, curve_step: float = 1.0) -> tuple[list[np.ndarray], list[bool]]:
    tokens = _PATH_TOKEN.findall(d or "")
    polys: list[np.ndarray] = []
    closed_flags: list[bool] = []
    i = 0
    cmd = ""
    cur = np.zeros(2, dtype=np.float64)
    start = np.zeros(2, dtype=np.float64)
    last_cubic_c: np.ndarray | None = None
    last_quad_c: np.ndarray | None = None
    sub: list[np.ndarray] = []

    def flush(closed: bool = False) -> None:
        nonlocal sub
        if len(sub) >= 2:
            arr = np.vstack(sub)
            keep = np.ones(len(arr), dtype=bool)
            keep[1:] = np.linalg.norm(np.diff(arr, axis=0), axis=1) > 1e-9
            arr = arr[keep]
            if len(arr) >= 2:
                if closed and np.linalg.norm(arr[0] - arr[-1]) > 1e-9:
                    arr = np.vstack([arr, arr[0]])
                polys.append(arr)
                closed_flags.append(closed)
        sub = []

    while i < len(tokens):
        t = tokens[i]
        if re.match(r"^[A-Za-z]$", t):
            cmd = t
            i += 1
        elif not cmd:
            i += 1
            continue
        up = cmd.upper()
        rel = cmd.islower()
        if up == "Z":
            if len(sub) >= 2:
                sub.append(start[None, :])
            flush(closed=True)
            cur = start.copy()
            last_cubic_c = last_quad_c = None
            cmd = ""
            continue
        k = _ARITY[up]
        if i + k > len(tokens):
            break
        vals = [float(v) for v in tokens[i : i + k]]
        i += k
        if up == "M":
            flush(False)
            p = np.asarray(vals, dtype=np.float64) + (cur if rel else 0.0)
            cur = p.copy()
            start = p.copy()
            sub = [cur[None, :]]
            cmd = "l" if rel else "L"
            last_cubic_c = last_quad_c = None
            continue
        if not sub:
            sub = [cur[None, :]]
            start = cur.copy()
        if up == "L":
            p = np.asarray(vals) + (cur if rel else 0.0)
            sub.append(p[None, :])
            cur = p
            last_cubic_c = last_quad_c = None
        elif up == "H":
            p = np.asarray([cur[0] + vals[0] if rel else vals[0], cur[1]])
            sub.append(p[None, :])
            cur = p
            last_cubic_c = last_quad_c = None
        elif up == "V":
            p = np.asarray([cur[0], cur[1] + vals[0] if rel else vals[0]])
            sub.append(p[None, :])
            cur = p
            last_cubic_c = last_quad_c = None
        elif up in ("C", "S"):
            if up == "C":
                c1 = np.asarray(vals[0:2]) + (cur if rel else 0.0)
                c2 = np.asarray(vals[2:4]) + (cur if rel else 0.0)
                p = np.asarray(vals[4:6]) + (cur if rel else 0.0)
            else:
                c1 = 2.0 * cur - last_cubic_c if last_cubic_c is not None else cur.copy()
                c2 = np.asarray(vals[0:2]) + (cur if rel else 0.0)
                p = np.asarray(vals[2:4]) + (cur if rel else 0.0)
            est = float(np.linalg.norm(c1 - cur) + np.linalg.norm(c2 - c1) + np.linalg.norm(p - c2))
            n = max(4, math.ceil(est / max(0.25, curve_step)))
            ts = np.linspace(0.0, 1.0, n + 1)[1:, None]
            p0 = cur
            pts = (1 - ts) ** 3 * p0 + 3 * (1 - ts) ** 2 * ts * c1 + 3 * (1 - ts) * ts**2 * c2 + ts**3 * p
            sub.append(pts)
            cur = p
            last_cubic_c = c2
            last_quad_c = None
        elif up in ("Q", "T"):
            if up == "Q":
                c = np.asarray(vals[0:2]) + (cur if rel else 0.0)
                p = np.asarray(vals[2:4]) + (cur if rel else 0.0)
            else:
                c = 2.0 * cur - last_quad_c if last_quad_c is not None else cur.copy()
                p = np.asarray(vals[0:2]) + (cur if rel else 0.0)
            est = float(np.linalg.norm(c - cur) + np.linalg.norm(p - c))
            n = max(4, math.ceil(est / max(0.25, curve_step)))
            ts = np.linspace(0.0, 1.0, n + 1)[1:, None]
            pts = (1 - ts) ** 2 * cur + 2 * (1 - ts) * ts * c + ts**2 * p
            sub.append(pts)
            cur = p
            last_quad_c = c
            last_cubic_c = None
        elif up == "A":
            p = np.asarray(vals[5:7]) + (cur if rel else 0.0)
            arc = _flatten_arc(cur, vals[0], vals[1], vals[2], int(vals[3]), int(vals[4]), p)
            sub.append(arc)
            cur = p
            last_cubic_c = last_quad_c = None
    flush(False)
    return polys, closed_flags


_SVG_NAMED_GLYPHS = {
    "space": " ",
    "period": ".",
    "comma": ",",
    "colon": ":",
    "semicolon": ";",
    "hyphen": "-",
    "minus": "-",
    "endash": "–",
    "emdash": "—",
    "parenleft": "(",
    "parenright": ")",
    "bracketleft": "[",
    "bracketright": "]",
    "slash": "/",
    "percent": "%",
    "degree": "°",
    "plus": "+",
    "equal": "=",
    "multiply": "×",
    "exclam": "!",
    "question": "?",
    "guillemotleft": "«",
    "guillemotright": "»",
    "quotesingle": "'",
    "quotedbl": '"',
}
for _d in "0123456789":
    _SVG_NAMED_GLYPHS[
        ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"][int(_d)]
    ] = _d


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def import_svg_font(
    source: str | Path | bytes,
    *,
    pack_id: str = "svg_custom",
    name_ru: str = "SVG шрифт",
    options: ImporterOptions = DEFAULT_OPTIONS,
    info_kw: dict[str, Any] | None = None,
) -> StrokePack:
    raw = Path(source).read_bytes() if isinstance(source, (str, Path)) else source
    root = ET.fromstring(raw.decode("utf-8", errors="replace"))
    font_el = next((el for el in root.iter() if _strip_ns(el.tag) == "font"), root)
    face = next((el for el in font_el.iter() if _strip_ns(el.tag) == "font-face"), None)
    upm = float(face.get("units-per-em", "1000")) if face is not None else 1000.0
    ascent = float(face.get("ascent", str(0.8 * upm))) if face is not None else 0.8 * upm
    descent = abs(float(face.get("descent", str(-0.2 * upm)))) if face is not None else 0.2 * upm
    default_adv = float(font_el.get("horiz-adv-x", str(0.5 * upm)))
    family = face.get("font-family", name_ru) if face is not None else name_ru
    raw_glyphs: dict[str, tuple[float, list[np.ndarray], list[bool]]] = {}
    for g in font_el.iter():
        if _strip_ns(g.tag) != "glyph":
            continue
        uni = g.get("unicode")
        ch: str | None = None
        if uni:
            ch = unicodedata.normalize("NFC", uni)[0]
        else:
            gname = (g.get("glyph-name") or "").split(".")[0]
            if gname.startswith("uni") and len(gname) >= 7:
                try:
                    ch = chr(int(gname[3:7], 16))
                except ValueError:
                    ch = None
            ch = ch or _SVG_NAMED_GLYPHS.get(gname)
        if not ch:
            continue
        adv = float(g.get("horiz-adv-x", str(default_adv)))
        polys, closed = parse_svg_path(g.get("d", ""), curve_step=upm / 200.0)
        raw_glyphs[ch] = (adv, polys, closed)

    # SVG font Y axis points UP -> flip Y first. Determine x-height from «х»/«о» body height.
    flipped: dict[str, tuple[float, list[np.ndarray], list[bool]]] = {}
    all_closed_area = 0
    all_open = 0
    for ch, (adv, polys, closed) in raw_glyphs.items():
        fpolys = [np.column_stack([p[:, 0], -p[:, 1]]) for p in polys]
        flipped[ch] = (adv, fpolys, closed)
        for p, cl in zip(fpolys, closed, strict=True):
            if cl and len(p) >= 4:
                all_closed_area += 1
            else:
                all_open += 1
    outline_mode = all_closed_area > max(2, all_open // 2)

    def body_xh(polys_list: list[np.ndarray]) -> float | None:
        if not polys_list:
            return None
        pts = np.vstack(polys_list)
        ys = pts[:, 1]
        y_top = float(np.percentile(ys, 3))
        y_bot = float(np.percentile(ys, 97))
        return y_bot - y_top if y_bot > y_top + 1e-3 else None

    xh_units = None
    for probe in ("х", "о", "н", "x", "o"):
        if probe in flipped:
            xh_units = body_xh(flipped[probe][1])
            if xh_units:
                break
    if not xh_units:
        xh_units = 0.5 * upm

    glyphs: dict[str, list[PackAllograph]] = {}
    scale = options.x_height_px / max(1e-6, xh_units)
    for ch, (adv, polys, closed) in flipped.items():
        if ch == " " or not polys:
            continue
        if outline_mode:
            # Rasterize filled contours with winding parity at high resolution
            margin = int(0.35 * options.x_height_px) + 8
            w = int(max(adv * scale, max(float(p[:, 0].max()) for p in polys) * scale) + 2 * margin + 8)
            y_min = min(float(p[:, 1].min()) for p in polys) * scale
            y_max = max(0.0, max(float(p[:, 1].max()) for p in polys) * scale)
            h = int(y_max - y_min + 2 * margin + 8)
            w = max(16, min(w, 1400))
            h = max(16, min(h, 1600))
            canvas = np.zeros((h, w), dtype=bool)
            for p in polys:
                q = np.column_stack([p[:, 0] * scale + margin, p[:, 1] * scale - y_min + margin])
                if len(q) >= 3:
                    layer = Image.new("L", (w, h), 0)
                    ImageDraw.Draw(layer).polygon([tuple(pt) for pt in q], fill=1)
                    canvas ^= np.asarray(layer, dtype=bool)  # winding-direction-agnostic even-odd
            baseline_px = margin - y_min
            strokes, post, cls = _mask_to_normalized_strokes(
                canvas, baseline_px, float(options.x_height_px), options
            )
        else:
            strokes, post, cls = [], [], []
            for p, cl in zip(polys, closed, strict=True):
                q = np.column_stack([p[:, 0] / xh_units, p[:, 1] / xh_units])
                q = resample_polyline(q, options.out_step, closed=cl)
                if len(q) >= 2:
                    strokes.append(q)
                    cls.append(cl)
            strokes, post = _split_post_strokes(strokes, cls)
        glyphs[ch] = [
            _build_allograph(
                ch,
                f"{pack_id}_0",
                adv / max(1e-6, xh_units),
                strokes,
                post,
                cls,
                connected=False,
            )
        ]
    info = PackInfo(
        pack_id=pack_id,
        name_ru=name_ru if name_ru != "SVG шрифт" else family,
        source_format="svg",
        cap_height=(ascent / max(1e-6, xh_units)) if not outline_mode else 1.7,
        descender_depth=(descent / max(1e-6, xh_units)) if not outline_mode else 0.6,
        **(info_kw or {}),
    )
    pack = StrokePack(info=info, glyphs=glyphs)
    return _finalize_pack(pack)


# ---------------------------------------------------------------------------
# Hershey .jhf importer
# ---------------------------------------------------------------------------


def parse_hershey_jhf(text: str) -> dict[int, tuple[float, list[np.ndarray]]]:
    """Parse classic Hershey ``.jhf`` (5-digit glyph id, 3-digit pair count, RL bearings)."""
    out: dict[int, tuple[float, list[np.ndarray]]] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if len(line) < 10:
            continue
        try:
            gid = int(line[0:5])
            npairs = int(line[5:8])
        except ValueError:
            continue
        data = line[8:].strip("\n")
        need = 2 + 2 * (npairs - 1)
        if len(data) < need:
            continue
        left = ord(data[0]) - ord("R")
        right = ord(data[1]) - ord("R")
        coords = data[2:need]
        strokes: list[np.ndarray] = []
        cur: list[tuple[float, float]] = []
        for k in range(0, len(coords) - 1, 2):
            pair = coords[k : k + 2]
            if pair == " R":
                if len(cur) >= 2:
                    strokes.append(np.asarray(cur, dtype=np.float64))
                cur = []
                continue
            x = float(ord(pair[0]) - ord("R") - left)
            y = float(-(ord(pair[1]) - ord("R")))  # Y down
            cur.append((x, y))
        if len(cur) >= 2:
            strokes.append(np.asarray(cur, dtype=np.float64))
        out[gid] = (float(right - left), strokes)
    return out


# Standard Hershey / EMS mapping: 1..94 ASCII printable (gid 1->'!', ..., or 501..599 simplex)
# and Cyrillic block 2201..2266 (А..я) / 2271 (ё) used by EMS Hershey Cyrillic sets.
def import_hershey_jhf(
    source: str | Path | bytes,
    *,
    pack_id: str = "jhf_custom",
    name_ru: str = "Hershey шрифт",
    options: ImporterOptions = DEFAULT_OPTIONS,
    info_kw: dict[str, Any] | None = None,
) -> StrokePack:
    raw = Path(source).read_bytes() if isinstance(source, (str, Path)) else source
    parsed = parse_hershey_jhf(raw.decode("utf-8", errors="replace"))
    glyphs_raw: dict[str, tuple[float, list[np.ndarray]]] = {}
    for gid, (adv, strokes) in parsed.items():
        ch: str | None = None
        if 1 <= gid <= 94:
            ch = chr(32 + gid)  # Hershey 1..26 often A..Z in some tables; handled below if >=501
        if 501 <= gid <= 526:
            ch = chr(ord("A") + gid - 501)
        elif 527 <= gid <= 550:
            ch = chr(ord("0") + gid - 527) if gid <= 536 else chr(32 + gid - 527)
        elif 2201 <= gid <= 2232:
            ch = chr(ord("А") + gid - 2201)
        elif 2251 <= gid <= 2282:
            ch = chr(ord("а") + gid - 2251)
        if ch is not None:
            glyphs_raw[ch] = (adv, strokes)
    # Allow generic Hershey ASCII 501..599 to map via standard Hershey roman simplex order
    if any(501 <= g <= 599 for g in parsed):
        ascii_order = (
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.,!?\"'#$%&()*+-/:;<=>@[]\\^_{|}~"
        )
        for idx, ch in enumerate(ascii_order):
            gid = 501 + idx
            if gid in parsed:
                glyphs_raw[ch] = parsed[gid]
    # Measure x-height from «х»/«о»/«x»/«H»
    xh_units = None
    for probe in ("х", "о", "н", "x", "H"):
        if probe in glyphs_raw and glyphs_raw[probe][1]:
            pts = np.vstack(glyphs_raw[probe][1])
            h = float(np.percentile(pts[:, 1], 95) - np.percentile(pts[:, 1], 5))
            if h > 1e-3:
                xh_units = h
                break
    if not xh_units:
        xh_units = 14.0
    glyphs: dict[str, list[PackAllograph]] = {}
    for ch, (adv, strokes) in glyphs_raw.items():
        if ch == " " or not strokes:
            continue
        polys = [resample_polyline(s / xh_units, options.out_step) for s in strokes]
        polys = [p for p in polys if len(p) >= 2]
        body, post = _split_post_strokes(polys, [False] * len(polys))
        glyphs[ch] = [
            _build_allograph(
                ch, f"{pack_id}_0", adv / xh_units, body, post, [False] * len(body), connected=False
            )
        ]
    info = PackInfo(pack_id=pack_id, name_ru=name_ru, source_format="jhf", **(info_kw or {}))
    return _finalize_pack(StrokePack(info=info, glyphs=glyphs))


# ---------------------------------------------------------------------------
# TTF / OTF / WOFF contour font -> single-line StrokePack
# ---------------------------------------------------------------------------


def _split_post_strokes(
    strokes: list[np.ndarray], closed: list[bool]
) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Detached marks wholly above -0.95 x-height (ё/й dots & breve, т bar) are post-pass."""
    if not strokes:
        return [], []
    all_pts = np.vstack(strokes)
    low_y = float(np.percentile(all_pts[:, 1], 90))
    if low_y > -0.35:
        return strokes, []  # pure mark/punctuation glyph (., -, :, !): keep together
    body: list[np.ndarray] = []
    post: list[np.ndarray] = []
    for st in strokes:
        if float(st[:, 1].max()) < -1.02 and float(st[:, 1].min()) < -1.05:
            post.append(st)
        else:
            body.append(st)
    if not body:
        return strokes, []
    body.sort(key=lambda s: (float(s[:, 0].mean()), float(s[:, 1].mean())))
    post.sort(key=lambda s: float(s[:, 0].mean()))
    return body, post


def _mask_to_normalized_strokes(
    mask: np.ndarray,
    baseline_px: float,
    xh_px: float,
    options: ImporterOptions,
) -> tuple[list[np.ndarray], list[np.ndarray], list[bool]]:
    n_cc, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    body_all: list[np.ndarray] = []
    cls_all: list[bool] = []
    for cc in range(1, n_cc):
        x0 = int(stats[cc, cv2.CC_STAT_LEFT])
        y0 = int(stats[cc, cv2.CC_STAT_TOP])
        cw = int(stats[cc, cv2.CC_STAT_WIDTH])
        chh = int(stats[cc, cv2.CC_STAT_HEIGHT])
        area = int(stats[cc, cv2.CC_STAT_AREA])
        if area < 2:
            continue
        comp = labels[y0 : y0 + chh, x0 : x0 + cw] == cc
        polys: list[np.ndarray]
        closed: list[bool]
        dt = cv2.distanceTransform(comp.astype(np.uint8), cv2.DIST_L2, 5)
        r_max = float(dt.max())
        is_dot = area <= 14 and max(cw, chh) <= 6
        polys, closed = ([], []) if is_dot else skeletonize_mask(comp, options=options)
        if not is_dot and polys:
            max_len = max(float(_arc_lengths(p)[-1]) for p in polys)
            if max_len < max(3.0, 1.6 * r_max) and max(cw, chh) < 3.5 * max(1.0, r_max):
                is_dot = True  # round ink blob whose skeleton collapsed to a 1-px nub
        if is_dot or not polys:
            # Pen dot (., :, !, ё dots): short natural press-drag at distance-transform peak
            py_pk, px_pk = np.unravel_index(int(np.argmax(dt)), dt.shape)
            cx = x0 + (float(px_pk) if r_max > 0.5 else 0.5 * (cw - 1))
            cy = y0 + (float(py_pk) if r_max > 0.5 else 0.5 * (chh - 1))
            rd = max(2.4, 0.036 * xh_px)
            polys = [
                np.asarray(
                    [[cx - 0.6 * rd, cy + 0.35 * rd], [cx, cy], [cx + 0.7 * rd, cy - 0.4 * rd]],
                    dtype=np.float64,
                )
            ]
            closed = [False]
        else:
            polys = [p + np.asarray([float(x0), float(y0)]) for p in polys]
        for p, cl in zip(polys, closed, strict=True):
            q = np.column_stack([p[:, 0] / xh_px, (p[:, 1] - baseline_px) / xh_px])
            q = resample_polyline(q, options.out_step, closed=cl)
            if len(q) >= 2 and float(_arc_lengths(q)[-1]) >= 0.03:
                body_all.append(q)
                cls_all.append(cl)
    body, post = _split_post_strokes(body_all, cls_all)
    post_ids = {id(p) for p in post}
    cls = [cl for p, cl in zip(body_all, cls_all, strict=True) if id(p) not in post_ids]
    return body, post, cls


_UPPER_EXIT_CHARS = set("оёвбюОЁВБЮ")
_NO_EXIT_CONNECT = set("ъьыфрдуЪЬЫФРДУ.,;:!?()[]«»\"'—–-+=*/%°№×")
_HOOK_ENTRY_CHARS = set("лмяЛМЯ")
_TOP_START_CHARS = set("фФ23")


def _endpoint_tangent(pts: np.ndarray, at_start: bool) -> np.ndarray:
    s = _arc_lengths(pts if at_start else pts[::-1])
    k = int(np.searchsorted(s, min(float(s[-1]), 0.25)))
    k = max(1, min(len(pts) - 1, k))
    v = pts[k] - pts[0] if at_start else pts[-1] - pts[-1 - k]
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else np.asarray([0.8, -0.5])


def _build_allograph(
    ch: str,
    allo_id: str,
    advance: float,
    strokes: list[np.ndarray],
    post: list[np.ndarray],
    closed: list[bool],
    *,
    connected: bool,
    known_entry: tuple[float, float] | None = None,
    known_exit: tuple[float, float] | None = None,
    known_entry_tan: tuple[float, float] | None = None,
    known_exit_tan: tuple[float, float] | None = None,
) -> PackAllograph:
    body = [np.asarray(s, dtype=np.float64) for s in strokes if len(s) >= 2]
    all_body = np.vstack(body) if body else np.zeros((1, 2), dtype=np.float64)
    top_y = float(np.percentile(all_body[:, 1], 4)) if len(all_body) else -1.0
    if ch.isupper() or ch.isdigit() or ch in "б":
        natural_h = 1.0
    elif ch in "друцщф":
        # x-body height sits above baseline; descenders hang below
        above = all_body[all_body[:, 1] <= 0.05]
        body_top = float(np.percentile(above[:, 1], 4)) if len(above) else top_y
        natural_h = float(np.clip(-body_top, 0.85, 1.25))
    else:
        natural_h = float(np.clip(-top_y, 0.86, 1.18))

    # Candidate endpoints: leftmost lower/mid point for entry, rightmost for exit
    left_idx = int(np.argmin(all_body[:, 0] + 0.35 * np.clip(all_body[:, 1], -1.0, 0.2)))
    right_idx = int(np.argmin(-all_body[:, 0] + 0.35 * np.clip(all_body[:, 1], -1.0, 0.2)))
    entry = known_entry or (float(all_body[left_idx, 0]), float(np.clip(all_body[left_idx, 1], -1.0, 0.1)))
    exit_pt = known_exit or (
        float(all_body[right_idx, 0]),
        float(np.clip(all_body[right_idx, 1], -1.0, 0.1)),
    )
    entry_tan: np.ndarray = np.asarray(known_entry_tan or (0.72, -0.68), dtype=np.float64)
    exit_tan: np.ndarray = np.asarray(known_exit_tan or (0.88, -0.42), dtype=np.float64)

    # Find real stroke endpoints near the left/right extremes & rotate main stroke so it
    # starts near entry and ends near exit (keeps ligatures C0/C1 continuous)
    ends: list[tuple[int, bool, np.ndarray]] = []
    for si, st in enumerate(body):
        is_cl = closed[si] if si < len(closed) else False
        if not is_cl:
            ends.append((si, True, st[0]))
            ends.append((si, False, st[-1]))
    if ends and connected:
        if known_entry is None:
            # Prefer endpoints in lower 65% of x-body on the left side
            min_x = float(all_body[:, 0].min())
            cands = [e for e in ends if e[2][0] <= min_x + 0.45 * max(0.2, advance)]
            if cands:
                best = min(cands, key=lambda e: e[2][0] + 0.25 * abs(e[2][1]))
                si, at_start, pt = best
                entry = (float(pt[0]), float(pt[1]))
                entry_tan = _endpoint_tangent(body[si], at_start)
                # Put that stroke first & orient from entry
                st = body.pop(si)
                cl_flag = closed.pop(si)
                if not at_start:
                    st = st[::-1]
                body.insert(0, st)
                closed.insert(0, cl_flag)
        if known_exit is None and body:
            max_x = float(all_body[:, 0].max())
            cands = [e for e in ends if e[2][0] >= max_x - 0.40 * max(0.2, advance)]
            if cands:
                # Prefer the end of the main (longest / first) stroke when close to right edge
                main_end = body[0][-1]
                near_main = [e for e in cands if e[0] == 0 and not e[1]]
                best = (
                    near_main[0]
                    if near_main and main_end[0] >= max_x - 0.35 * advance
                    else max(cands, key=lambda e: e[2][0] - 0.25 * abs(e[2][1]))
                )
                si, at_start, pt = best
                if si == 0 and at_start:
                    # Entry and exit on opposite ends of same stroke: orient entry->exit
                    body[0] = body[0][::-1]
                    entry_tan = _endpoint_tangent(body[0], True)
                    exit_tan = _endpoint_tangent(body[0], False)
                    entry = (float(body[0][0, 0]), float(body[0][0, 1]))
                    exit_pt = (float(body[0][-1, 0]), float(body[0][-1, 1]))
                else:
                    exit_pt = (float(pt[0]), float(pt[1]))
                    exit_tan = _endpoint_tangent(body[si], at_start)

    if not ch.isalnum():
        entry_type = exit_type = AnchorType.NONE
    else:
        if ch in _HOOK_ENTRY_CHARS:
            entry_type = AnchorType.HOOK
        elif ch in _TOP_START_CHARS and not connected:
            entry_type = AnchorType.TOP
        elif entry[1] < -0.45:
            entry_type = AnchorType.UPPER
        else:
            entry_type = AnchorType.BOTTOM
        exit_type = AnchorType.UPPER if ch in _UPPER_EXIT_CHARS or exit_pt[1] < -0.38 else AnchorType.BOTTOM

    lig_allowed = ch.isalnum()
    adv = max(0.12, advance)
    if exit_pt[0] > adv - 0.04 and ch.isalnum():
        adv = max(adv, exit_pt[0] + 0.08)

    def to_pts(arr: np.ndarray) -> list[Point2]:
        return [(round(float(x), 4), round(float(y), 4)) for x, y in arr]

    et = np.asarray(entry_tan, dtype=np.float64)
    xt = np.asarray(exit_tan, dtype=np.float64)
    et = et / max(1e-9, float(np.linalg.norm(et)))
    xt = xt / max(1e-9, float(np.linalg.norm(xt)))
    return PackAllograph(
        id=allo_id,
        advance=round(float(adv), 4),
        natural_h=round(natural_h, 4),
        entry=(round(entry[0], 4), round(entry[1], 4)),
        exit=(round(exit_pt[0], 4), round(exit_pt[1], 4)),
        entry_type=entry_type,
        exit_type=exit_type,
        entry_tangent=(round(float(et[0]), 4), round(float(et[1]), 4)),
        exit_tangent=(round(float(xt[0]), 4), round(float(xt[1]), 4)),
        ligature_allowed=lig_allowed,
        strokes=[to_pts(s) for s in body],
        post=[to_pts(s) for s in post if len(s) >= 2],
        closed_loops=[i for i, c in enumerate(closed) if c],
    )


def import_outline_font(
    source: str | Path | bytes,
    *,
    pack_id: str = "ttf_custom",
    name_ru: str | None = None,
    options: ImporterOptions = DEFAULT_OPTIONS,
    chars: str | None = None,
    info_kw: dict[str, Any] | None = None,
) -> StrokePack:
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    raw = Path(source).read_bytes() if isinstance(source, (str, Path)) else source
    tt = TTFont(BytesIO(raw))
    if "fvar" in tt:
        axes_loc = options.axes
        if axes_loc is None:
            # Default to Regular weight, neutral informal/bounce axes
            axes_loc = {}
            for ax in tt["fvar"].axes:
                val = ax.defaultValue
                if ax.axisTag == "wght":
                    val = min(max(400.0, ax.minValue), ax.maxValue)
                axes_loc[ax.axisTag] = val
        tt = instantiateVariableFont(tt, axes_loc, inplace=False)
        buf = BytesIO()
        tt.save(buf)
        font_bytes = buf.getvalue()
        tt = TTFont(BytesIO(font_bytes))
    else:
        font_bytes = raw

    cmap = tt.getBestCmap() or {}
    upm = float(tt["head"].unitsPerEm)
    os2 = tt.get("OS/2")
    sxh = float(getattr(os2, "sxHeight", 0) or 0) if os2 is not None else 0.0
    scap = float(getattr(os2, "sCapHeight", 0) or 0) if os2 is not None else 0.0
    hmtx = tt["hmtx"].metrics
    glyf = tt.get("glyf")
    cff_bounds: dict[int, tuple[float, float, float, float]] = {}
    if sxh <= 0.0 or scap <= 0.0:
        from fontTools.pens.boundsPen import BoundsPen

        gs = tt.getGlyphSet()
        for code in (ord("х"), ord("x"), ord("Н"), ord("H")):
            if code in cmap:
                pen = BoundsPen(gs)
                gs[cmap[code]].draw(pen)
                if pen.bounds:
                    cff_bounds[code] = tuple(float(v) for v in pen.bounds)  # type: ignore[assignment]

    if sxh <= 0.0:
        b = cff_bounds.get(ord("х")) or cff_bounds.get(ord("x"))
        if b is None and glyf is not None and ord("x") in cmap:
            g = glyf[cmap[ord("x")]]
            if hasattr(g, "yMax"):
                b = (0, float(getattr(g, "yMin", 0)), 0, float(getattr(g, "yMax", 500)))
        sxh = (b[3] - b[1]) if b else 0.5 * upm
    if scap <= 0.0:
        b = cff_bounds.get(ord("Н")) or cff_bounds.get(ord("H"))
        scap = (b[3] - b[1]) if b else 1.65 * sxh

    family = name_ru
    author = ""
    if family is None:
        name_tbl = tt.get("name")
        if name_tbl is not None:
            rec = name_tbl.getDebugName(4) or name_tbl.getDebugName(1)
            family = rec or pack_id
            author = name_tbl.getDebugName(9) or ""
        else:
            family = pack_id

    font_size = max(16, round(options.x_height_px * upm / sxh))
    pil_font = ImageFont.truetype(BytesIO(font_bytes), font_size)
    # Pillow ignores axis setting from instanced static TTF? Instanced bytes are already static.
    target_chars = chars or (
        "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
        "0123456789.,;:!?()[]«»\"'—–-+=*/%°№×²³"
    )
    px_per_em = font_size / upm
    xh_px = sxh * px_per_em

    # Many Cyrillic script fonts (e.g. Marck Script) declare Latin sxHeight far smaller than
    # their actual Cyrillic lowercase body. Measure real Cyrillic ink height above baseline.
    cyr_heights: list[float] = []
    for probe in "аеикмнопстух":
        if ord(probe) not in cmap:
            continue
        pb = pil_font.getbbox(probe, anchor="ls")
        if not pb:
            continue
        pw = max(16, pb[2] - pb[0] + 16)
        ph = max(16, pb[3] - pb[1] + 16)
        pim = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(pim).text(
            (float(8 - pb[0]), float(8 - pb[1])), probe, font=pil_font, fill=255, anchor="ls"
        )
        ys = np.where(np.asarray(pim) > 100)[0]
        if len(ys) >= 8:
            top_px = float(np.percentile(ys, 2))
            cyr_heights.append((8.0 - pb[1]) - top_px)
    if cyr_heights:
        measured_xh = float(np.median(cyr_heights))
        if measured_xh > 8.0:
            xh_px = measured_xh

    glyphs: dict[str, list[PackAllograph]] = {}
    for ch in target_chars:
        code = ord(ch)
        if code not in cmap:
            continue
        adv_em = float(hmtx[cmap[code]][0])
        if ch == " ":
            continue
        bbox = pil_font.getbbox(ch, anchor="ls")
        if not bbox:
            continue
        x0, y0, x1, y1 = bbox
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            continue
        pad = 10
        w = int(max(x1 + pad + 8, adv_em * px_per_em + pad + 8, 24))
        h = int(y1 - y0 + 2 * pad + 8)
        baseline_px = float(pad - y0)
        im = Image.new("L", (w, h), 0)
        ImageDraw.Draw(im).text((float(pad - x0), baseline_px), ch, font=pil_font, fill=255, anchor="ls")
        arr = np.asarray(im)
        # Otsu-like threshold at 42% of peak anti-aliased ink (robust across light & bold hands)
        peak = float(arr.max())
        if peak < 40:
            continue
        mask = arr >= max(60.0, 0.42 * peak)
        body, post, cls = _mask_to_normalized_strokes(mask, baseline_px, xh_px, options)
        if not body and not post:
            continue
        glyphs[ch] = [
            _build_allograph(
                ch,
                f"{pack_id}_0",
                (adv_em * px_per_em) / max(1e-6, xh_px),
                body,
                post,
                cls,
                connected=True,
            )
        ]

    info = PackInfo(
        pack_id=pack_id,
        name_ru=family or pack_id,
        author=author,
        source_format=Path(source).suffix.lstrip(".").lower() if isinstance(source, (str, Path)) else "ttf",
        cap_height=round((scap * px_per_em) / max(1e-6, xh_px), 4),
        **(info_kw or {}),
    )
    pack = StrokePack(info=info, glyphs=glyphs)
    return _finalize_pack(pack)


# ---------------------------------------------------------------------------
# Pack finalization: inherent slant de-skew + metrics + coverage
# ---------------------------------------------------------------------------


def measure_inherent_slant_deg(pack: StrokePack) -> float:
    """Median angle of near-vertical lowercase stems (positive = leaning right)."""
    angles: list[float] = []
    weights: list[float] = []
    for ch in "инпштмлцщИНПШ":
        for allo in pack.glyphs.get(ch, [])[:1]:
            for st in allo.strokes:
                if len(st) < 3:
                    continue
                arr = np.asarray(st, dtype=np.float64)
                d = np.diff(arr, axis=0)
                seg_len = np.linalg.norm(d, axis=1)
                ok = (
                    (seg_len > 0.02)
                    & (np.abs(d[:, 1]) > 2.4 * np.abs(d[:, 0]))
                    & ((arr[:-1, 1] > -1.15) & (arr[1:, 1] < 0.10))
                )
                for vec, ln in zip(d[ok], seg_len[ok], strict=True):
                    if vec[1] < 0:
                        vec = -vec
                    # vec now points down: leaning right means dx < 0 going up => dx > 0 going up
                    ang = math.degrees(math.atan2(-float(vec[0]), float(vec[1])))
                    if -35.0 <= ang <= 35.0:
                        angles.append(ang)
                        weights.append(float(ln))
    if not angles:
        return 0.0
    order = np.argsort(angles)
    a = np.asarray(angles)[order]
    w = np.asarray(weights)[order]
    cw = np.cumsum(w)
    return float(a[int(np.searchsorted(cw, 0.5 * cw[-1]))])


def deslant_pack(pack: StrokePack, slant_deg: float) -> None:
    if abs(slant_deg) < 0.3:
        return
    t = math.tan(math.radians(slant_deg))

    def shear(pts: list[Point2]) -> list[Point2]:
        return [(round(x + y * t, 4), y) for x, y in pts]  # y<0 above baseline -> subtract h*tan

    for allos in pack.glyphs.values():
        for a in allos:
            a.strokes = [shear(s) for s in a.strokes]
            a.post = [shear(s) for s in a.post]
            a.entry = (round(a.entry[0] + a.entry[1] * t, 4), a.entry[1])
            a.exit = (round(a.exit[0] + a.exit[1] * t, 4), a.exit[1])
            # Horizontal advance at baseline (y=0) is invariant under shear x' = x + y*tan(θ)


def _finalize_pack(pack: StrokePack) -> StrokePack:
    slant = measure_inherent_slant_deg(pack)
    pack.info.inherent_slant_deg = round(slant, 2)
    deslant_pack(pack, slant)
    lowers = [a.advance for ch in "аеикмнопрсту" for a in pack.glyphs.get(ch, [])[:1]]
    if lowers:
        pack.info.mean_advance = round(float(np.median(lowers)), 4)
    desc_depths: list[float] = []
    asc_heights: list[float] = []
    for ch, allos in pack.glyphs.items():
        for a in allos[:1]:
            pts = [p for s in a.strokes for p in s]
            if not pts:
                continue
            ys = [p[1] for p in pts]
            if ch in "друцщф":
                desc_depths.append(max(ys))
            if ch in "бБВДФ":
                asc_heights.append(-min(ys))
    if desc_depths:
        pack.info.descender_depth = round(max(0.35, float(np.median(desc_depths))), 3)
    if asc_heights:
        pack.info.ascender_height = round(max(1.2, float(np.median(asc_heights))), 3)
    # RDP at 0.014 x-height (~0.026 mm at xh=1.85 mm, 10x finer than a 0.27 mm ballpoint):
    # cuts point count ~3x (faster warp + O(N^2) loop guard + smaller .npz) with invisible error.
    for allos in pack.glyphs.values():
        for a in allos:
            a.strokes = [
                [
                    (round(float(x), 4), round(float(y), 4))
                    for x, y in rdp(np.asarray(s, dtype=np.float64), 0.014)
                ]
                for s in a.strokes
            ]
            a.post = [
                [
                    (round(float(x), 4), round(float(y), 4))
                    for x, y in rdp(np.asarray(s, dtype=np.float64), 0.010)
                ]
                for s in a.post
            ]
    cov, missing = pack.coverage_of()
    pack.info.coverage = cov
    pack.info.missing_required = missing
    return pack


def import_stroke_pack(
    source: str | Path | bytes,
    *,
    filename: str | None = None,
    pack_id: str = "custom",
    name_ru: str | None = None,
    options: ImporterOptions = DEFAULT_OPTIONS,
    info_kw: dict[str, Any] | None = None,
) -> StrokePack:
    ext = (
        Path(filename).suffix.lower()
        if filename
        else (Path(source).suffix.lower() if isinstance(source, (str, Path)) else ".ttf")
    )
    if ext == ".svg":
        pack = import_svg_font(
            source, pack_id=pack_id, name_ru=name_ru or "SVG шрифт", options=options, info_kw=info_kw
        )
    elif ext == ".jhf":
        pack = import_hershey_jhf(
            source, pack_id=pack_id, name_ru=name_ru or "Hershey шрифт", options=options, info_kw=info_kw
        )
    elif ext in (".ttf", ".otf", ".woff", ".woff2"):
        pack = import_outline_font(source, pack_id=pack_id, name_ru=name_ru, options=options, info_kw=info_kw)
    else:
        raise ValueError(f"Неподдерживаемый формат шрифта: {ext or 'unknown'} (.ttf/.otf/.woff/.svg/.jhf)")
    from backend.app.services.handwriting.stroke_cleanup import remove_micro_fragments

    remove_micro_fragments(pack)
    return pack
