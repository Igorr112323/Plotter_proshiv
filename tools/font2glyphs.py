#!/usr/bin/env python
"""Build the glyph library from a handwriting TTF (Caveat) — world-class base.

Each letter gets several base forms (variable-font weight instances); the
writer adds per-instance variation on top (the "human layer").

Usage: .venv/bin/python tools/font2glyphs.py /path/font.ttf out.json
"""
from __future__ import annotations

import json
import sys

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont


class PolyPen(BasePen):
    """Flatten glyph outlines into polylines (TrueType quadratics sampled)."""

    def __init__(self, glyph_set, steps: int = 12):
        super().__init__(glyph_set)
        self.steps = steps
        self.contours: list[list[tuple[float, float]]] = []
        self._cur: list[tuple[float, float]] | None = None

    def _moveTo(self, pt):
        self._cur = [tuple(pt)]

    def _lineTo(self, pt):
        assert self._cur is not None
        self._cur.append(tuple(pt))

    def _curveToOne(self, p1, p2, p3):
        assert self._cur is not None
        p0 = self._cur[-1]
        for i in range(1, self.steps + 1):
            t = i / self.steps
            u = 1 - t
            x = u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0]
            y = u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1]
            self._cur.append((x, y))

    def _qCurveToOne(self, p1, p2):
        assert self._cur is not None
        p0 = self._cur[-1]
        for i in range(1, self.steps + 1):
            t = i / self.steps
            u = 1 - t
            x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
            y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
            self._cur.append((x, y))

    def _closePath(self):
        if self._cur and len(self._cur) >= 3:
            self.contours.append(self._cur)
        self._cur = None

    def _endPath(self):
        self._closePath()


CHARS = (
    [chr(c) for c in range(0x0410, 0x0450)]        # А-Я (includes Ё 0x0401? no)
    + [chr(0x0401), chr(0x0451)]                   # Ё ё
    + [chr(c) for c in range(0x0430, 0x0450)]      # а-я
    + [chr(c) for c in range(ord("a"), ord("z") + 1)]
    + [chr(c) for c in range(ord("A"), ord("Z") + 1)]
    + [chr(c) for c in range(ord("0"), ord("9") + 1)]
    + list(".,:;!?…-–—\"«»()[]/+=%№@#&*'_~|<>$°§©®™")
    + [" ", "\u00a0"]
)
CHARS = list(dict.fromkeys(CHARS))  # unique, keep order

JOINABLE = set(chr(c) for c in range(0x0430, 0x0450)) | {chr(0x0451)}
JOINABLE |= set(chr(c) for c in range(ord("a"), ord("z") + 1))

ERODE = 0.0  # толщина «съедания» контура (xh units), 0 — выключено
WIDTH_FACTORS = (0.965, 1.0, 1.04)  # базовые варианты ширины буквы


def rdp(points, eps: float):
    """Ramer–Douglas–Peucker simplification of a polyline."""
    if len(points) < 3:
        return points
    x0, y0 = points[0]
    x1, y1 = points[-1]
    dx, dy = x1 - x0, y1 - y0
    denom = (dx * dx + dy * dy) ** 0.5 or 1.0
    dmax, idx = 0.0, 0
    for i in range(1, len(points) - 1):
        px, py = points[i]
        d = abs(dy * px - dx * py + x1 * y0 - y1 * x0) / denom
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return rdp(points[:idx + 1], eps)[:-1] + rdp(points[idx:], eps)
    return [points[0], points[-1]]


def signed_area(points) -> float:
    a = 0.0
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def erode_contour(contour, delta: float, outer_sign: float):
    """Shrink the ink: move boundary into the solid material by delta."""
    n = len(contour)
    area = signed_area(contour)
    is_ccw = area > 0
    is_outer = (1.0 if area > 0 else -1.0) == outer_sign
    flip = 1.0 if (is_outer == is_ccw) else -1.0
    out = []
    for i in range(n):
        x0, y0 = contour[i - 1]
        x1, y1 = contour[(i + 1) % n]
        tx, ty = x1 - x0, y1 - y0
        L = (tx * tx + ty * ty) ** 0.5 or 1.0
        nx, ny = -ty / L, tx / L       # left normal
        x, y = contour[i]
        out.append((x + nx * delta * flip, y + ny * delta * flip))
    return out


def anchor(points, adv: float, side: str):
    """Heuristic entry (left) / exit (right) anchor near the baseline."""
    if not points:
        return None
    if side == "in":
        cand = [p for p in points if p[0] <= adv * 0.55] or points
        return min(cand, key=lambda p: (p[0], abs(p[1] - 0.30)))
    cand = [p for p in points if p[0] >= adv * 0.45] or points
    return min(cand, key=lambda p: (-p[0], abs(p[1] - 0.30)))


def build(font_path: str, weights: list[float]) -> dict:
    base = TTFont(font_path)
    is_var = "fvar" in base
    units = base["head"].unitsPerEm
    xh_units = base["OS/2"].sxHeight if hasattr(base["OS/2"], "sxHeight") and base["OS/2"].sxHeight else units * 0.5

    glyphs_out: dict[str, list] = {}
    for w in weights:
        f = instantiateVariableFont(TTFont(font_path), {"wght": w}) if is_var else TTFont(font_path)
        cmap = f.getBestCmap()
        gs = f.getGlyphSet()
        hmtx = f["hmtx"]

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
            contours = []
            pts_all = []
            for cont in pen.contours:
                norm = [(x / xh_units, y / xh_units) for x, y in cont]
                if len(norm) < 3:
                    continue
                # closed contour: split at the farthest point, simplify arcs
                far_i = max(range(len(norm)),
                            key=lambda i: (norm[i][0] - norm[0][0]) ** 2
                            + (norm[i][1] - norm[0][1]) ** 2)
                if far_i == 0 or far_i == len(norm) - 1:
                    simp = rdp(norm, 0.010)
                else:
                    simp = (rdp(norm[:far_i + 1], 0.010)[:-1]
                            + rdp(norm[far_i:] + [norm[0]], 0.010)[:-1])
                if len(simp) < 3:
                    continue
                simp = [(round(x, 4), round(y, 4)) for x, y in simp]
                contours.append(simp)
                pts_all.extend(simp)

            # тонкая «шариковая» линия: слегка «съедаем» контур (delta=0 — выкл)
            if contours and ERODE > 0:
                outer_sign = 1.0 if signed_area(max(contours, key=lambda c: abs(signed_area(c)))) > 0 else -1.0
                contours = [
                    [(round(x, 4), round(y, 4)) for x, y in erode_contour(c, ERODE, outer_sign)]
                    for c in contours
                ]

            entry = anchor(pts_all, adv, "in")
            exit_ = anchor(pts_all, adv, "out")
            join = ch in JOINABLE
            for wf in WIDTH_FACTORS:
                scaled = [
                    [(round(x * wf, 4), round(y, 4)) for x, y in cont]
                    for cont in contours
                ]
                glyphs_out.setdefault(ch, []).append({
                    "adv": round(adv * wf, 4),
                    "entry": [round(entry[0] * wf, 4), round(entry[1], 4)] if entry else None,
                    "exit": [round(exit_[0] * wf, 4), round(exit_[1], 4)] if exit_ else None,
                    "join_in": join,
                    "join_out": join,
                    "outlines": scaled,
                })

    # keep only chars that have real ink (or space)
    glyphs_out = {ch: forms for ch, forms in glyphs_out.items()
                  if forms and (forms[0].get("space") or forms[0].get("outlines"))}
    return {"style": "font-caveat-v1", "units": "x-height", "glyphs": glyphs_out}


if __name__ == "__main__":
    font_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/fonts/ttf/BadScript.ttf"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "handwriter/assets/glyphs/font_badscript.json"
    ERODE = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    weights = [400.0] if "BadScript" in font_path else [400.0, 455.0, 515.0]
    data = build(font_path, weights)
    n_chars = len(data["glyphs"])
    n_forms = sum(len(v) for v in data["glyphs"].values())
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"{out_path}: {n_chars} символов, {n_forms} форм")
