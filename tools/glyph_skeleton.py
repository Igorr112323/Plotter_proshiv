#!/usr/bin/env python
"""Convert font glyph outlines into pen-trajectory stroke forms.

This mirrors what neural generators (Graves / DiffInk) output: ordered pen
trajectories, which the writer then inks with smooth pressure dynamics.

Pipeline: rasterize outline -> Zhang-Suen thinning -> trace skeleton into
polyline strokes -> RDP simplify -> normalize to x-height units.
"""
from __future__ import annotations

import json
import math
import sys

import numpy as np

sys.path.insert(0, "tools")
from font2glyphs import (CHARS, JOINABLE, PolyPen, anchor, rdp,  # noqa: E402
                         signed_area)
from fontTools.ttLib import TTFont  # noqa: E402


# ---------------------------------------------------------------- rasterize
def rasterize(contours, res: int = 220):
    """Fill contours in a res×res box. Returns (grid, transform)."""
    pts = [p for c in contours for p in c]
    x0 = min(p[0] for p in pts); x1 = max(p[0] for p in pts)
    y0 = min(p[1] for p in pts); y1 = max(p[1] for p in pts)
    pad = 0.06 * max(x1 - x0, y1 - y0, 0.3)
    x0 -= pad; x1 += pad; y0 -= pad; y1 += pad
    scale = (res - 1) / max(x1 - x0, y1 - y0)

    def to_px(p):
        return ((p[0] - x0) * scale, res - 1 - (p[1] - y0) * scale)

    grid = np.zeros((res, res), dtype=np.uint8)
    outer_sign = 1.0 if signed_area(max(contours, key=lambda c: abs(signed_area(c)))) > 0 else -1.0
    # outer contours filled, holes carved
    ordered = sorted(contours,
                     key=lambda c: (-abs(signed_area(c))))  # biggest first
    from PIL import Image, ImageDraw
    img = Image.new("L", (res, res), 0)
    d = ImageDraw.Draw(img)
    for cont in ordered:
        area = signed_area(cont)
        is_outer = (1.0 if area > 0 else -1.0) == outer_sign
        color = 255 if is_outer else 0
        d.polygon([to_px(p) for p in cont], fill=color)
    grid = np.array(img) > 127
    return grid, (x0, y0, scale, res)


# ---------------------------------------------------------------- thinning
def zhang_suen(img: np.ndarray) -> np.ndarray:
    img = img.astype(np.uint8).copy()
    changed = True
    while changed:
        changed = False
        for step in (0, 1):
            p = np.pad(img, 1)
            # neighbours: p2..p9 clockwise from north
            n = [p[0:-2, 1:-1], p[0:-2, 2:], p[1:-1, 2:], p[2:, 2:],
                 p[2:, 1:-1], p[2:, 0:-2], p[1:-1, 0:-2], p[0:-2, 0:-2]]
            b = sum(x.astype(np.uint8) for x in n)
            seq = n + [n[0]]
            a = sum(((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.uint8)
                    for i in range(8))
            if step == 0:
                cond = ((n[0] * n[2] * n[4] == 0) & (n[2] * n[4] * n[6] == 0))
            else:
                cond = ((n[0] * n[2] * n[6] == 0) & (n[0] * n[4] * n[6] == 0))
            remove = (img == 1) & (b >= 2) & (b <= 6) & (a == 1) & cond
            if remove.any():
                img[remove] = 0
                changed = True
    return img.astype(bool)


# ---------------------------------------------------------------- trace
def trace_strokes(skel: np.ndarray):
    """Walk the skeleton into polyline strokes.

    Continues through junctions along the most-collinear neighbour (the pen
    crosses intersections), splitting only at true endpoints.
    """
    res = skel.shape[0]
    pts = set(zip(*np.nonzero(skel)))

    def neigh(p):
        y, x = p
        out = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                q = (y + dy, x + dx)
                if (dy or dx) and q in pts:
                    out.append(q)
        return out

    def degree(p):
        return len(neigh(p))

    endpoints = sorted(p for p in pts if degree(p) == 1)

    used_edges = set()

    def walk(start, first):
        path = [start, first]
        used_edges.add((start, first)); used_edges.add((first, start))
        cur, prev = first, start
        while True:
            if degree(cur) == 1:
                break
            cand = [q for q in neigh(cur)
                    if q != prev and (cur, q) not in used_edges]
            if not cand:
                break
            # продолжаем в самом «прямо» направлении
            v1 = (cur[0] - prev[0], cur[1] - prev[1])
            def turn(q):
                v2 = (q[0] - cur[0], q[1] - cur[1])
                dot = v1[0] * v2[0] + v1[1] * v2[1]
                n1 = math.hypot(*v1) or 1.0
                n2 = math.hypot(*v2) or 1.0
                return -dot / (n1 * n2)
            cand.sort(key=turn)
            q = cand[0]
            used_edges.add((cur, q)); used_edges.add((q, cur))
            path.append(q)
            prev, cur = cur, q
        return path

    strokes = []
    for s in endpoints:
        for nb in neigh(s):
            if (s, nb) in used_edges:
                continue
            strokes.append(walk(s, nb))
    # замкнутые петли (о, с-формы)
    for p in sorted(pts):
        for nb in neigh(p):
            if (p, nb) not in used_edges:
                strokes.append(walk(p, nb))
    return strokes


def anchor_stroke(points, side: str):
    """Якорь соединения у базовой линии — как в человеческой скорописи.

    Точка входа/выхода выбирается среди точек у нижней трети буквы:
    связки идут низко и плавно, а не режут букву по диагонали.
    """
    if not points:
        return None
    zone = [p for p in points if -0.2 <= p[1] <= 0.55]
    cand = zone or points
    if side == "in":
        return min(cand, key=lambda p: (p[0], abs(p[1] - 0.20)))
    return max(cand, key=lambda p: (p[0], -abs(p[1] - 0.20)))


def rdp_safe(poly, eps: float):
    """RDP, устойчивый к замкнутым полилиниям (петли «о», «с» и т.п.)."""
    if len(poly) < 3:
        return poly
    if math.dist(poly[0], poly[-1]) < 1e-9:
        # замкнутая петля: формула отрезка вырождается — размыкаем на дальней точке
        i = max(range(1, len(poly) - 1),
                key=lambda k: math.dist(poly[k], poly[0]))
        left = rdp(poly[:i + 1], eps)
        right = rdp(poly[i:], eps)
        return left[:-1] + right
    return rdp(poly, eps)


def smooth_polyline(poly, passes: int = 3):
    """Moving-average smoothing that keeps the endpoints."""
    pts = [list(p) for p in poly]
    for _ in range(passes):
        new = [pts[0]]
        for i in range(1, len(pts) - 1):
            new.append([(pts[i - 1][j] + 2 * pts[i][j] + pts[i + 1][j]) / 4
                        for j in (0, 1)])
        new.append(pts[-1])
        pts = new
    return [tuple(p) for p in pts]


def to_polyline(stroke_px, tr):
    x0, y0, scale, res = tr
    out = []
    for (y, x) in stroke_px:
        gx = x / scale + x0
        gy = (res - 1 - y) / scale + y0
        out.append((gx, gy))
    return out


def build(font_path: str) -> dict:
    f = TTFont(font_path)
    cmap = f.getBestCmap()
    gs = f.getGlyphSet()
    hmtx = f["hmtx"]
    xh_units = f["OS/2"].sxHeight

    glyphs_out = {}
    for ch in CHARS:
        gname = cmap.get(ord(ch))
        if gname is None:
            continue
        pen = PolyPen(gs)
        try:
            gs[gname].draw(pen)
        except Exception:
            continue
        if not pen.contours:
            if ch in (" ", "\u00a0"):
                glyphs_out.setdefault(ch, []).append(
                    {"adv": hmtx[gname][0] / xh_units, "space": True})
            continue

        adv = hmtx[gname][0] / xh_units
        contours = [[(x / xh_units, y / xh_units) for x, y in cont]
                    for cont in pen.contours]

        grid, tr = rasterize(contours)
        skel = zhang_suen(grid)
        strokes_px = trace_strokes(skel)
        if not strokes_px:
            continue

        # главный штрих + отдельные метки (точки ё/й), осколки отбрасываем
        strokes_px = [s for s in strokes_px if len(s) >= 2]
        if not strokes_px:
            continue
        strokes_px.sort(key=len, reverse=True)
        main_len = len(strokes_px[0])
        thr = max(20, int(main_len * 0.12)) if main_len >= 20 else 2
        longs = [s for s in strokes_px if len(s) >= thr]
        kept_px = list(longs)
        dots = []
        for s in strokes_px:
            if len(s) >= thr:
                continue
            if longs:
                far = min(min(abs(p[0] - q[0]) + abs(p[1] - q[1])
                              for p in s for q in lng) for lng in longs)
            else:
                far = 999
            if far > 12:
                dots.append(s)   # диакритика / точка
        dots.sort(key=len, reverse=True)
        kept_px += dots[:4]

        strokes_variants = []
        for rdp_eps, sm1, sm2 in ((0.045, 10, 3), (0.030, 6, 2)):
            strokes = []
            for st in kept_px:
                poly = to_polyline(st, tr)
                if len(poly) < 2:
                    continue
                poly = smooth_polyline(poly, passes=sm1)
                poly = rdp_safe(poly, rdp_eps)
                if len(poly) < 2:
                    continue
                is_dot = len(st) < thr
                strokes.append((
                    "dot" if is_dot else "main",
                    1.35 if is_dot else 1.0,
                    [(round(x, 4), round(y, 4)) for x, y in poly],
                ))
            if not strokes:
                continue
            # order strokes: по левому верхнему углу (хаотично, как перо)
            strokes.sort(key=lambda s: (min(p[0] for p in s[2]),
                                        min(p[1] for p in s[2])))
            strokes_variants.append(strokes)

        if not strokes_variants:
            continue

        join = ch in JOINABLE
        for strokes in strokes_variants:
            vpts = [p for (k, w, pts) in strokes for p in pts]
            entry = anchor_stroke(vpts, "in")
            exit_ = anchor_stroke(vpts, "out")
            # шаг не меньше ширины чернил — буквы не слипаются
            ink_w = max(p[0] for p in vpts) - min(p[0] for p in vpts)
            adv_eff = max(adv, ink_w + 0.24)
            glyphs_out.setdefault(ch, []).append({
                "adv": round(adv_eff, 4),
                "entry": [round(entry[0], 4), round(entry[1], 4)] if entry else None,
                "exit": [round(exit_[0], 4), round(exit_[1], 4)] if exit_ else None,
                "join_in": join,
                "join_out": join,
                "strokes": [
                    {"k": k, "w": w, "p": pts} for (k, w, pts) in strokes
                ],
            })
    return {"style": "pen-traj-v1", "units": "x-height", "glyphs": glyphs_out}


if __name__ == "__main__":
    font_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/fonts/ttf/BadScript.ttf"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "handwriter/assets/glyphs/pen_badscript.json"
    data = build(font_path)
    n_chars = len(data["glyphs"])
    n_forms = sum(len(v) for v in data["glyphs"].values())
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"{out_path}: {n_chars} символов, {n_forms} форм")
