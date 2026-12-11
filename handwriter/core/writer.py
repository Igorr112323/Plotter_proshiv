"""The handwriting writer: laid-out text -> ink polygons on paper.

Every glyph instance passes through a variation layer:

* base-form choice (avoiding immediate repeats),
* slant / size / rotation jitter around the configured style,
* per-instance vertical offset (the baseline "breathes"),
* smooth contour noise deforming the glyph outline,
* variable stroke width along each stroke (pressure imitation) with tapering
  pen-down/pen-lift ends and micro-roughness on the ink edge,
* context-dependent connector strokes between letters (sometimes broken),
* line-level tilt and slow drift.

Everything is driven by a seeded RNG: same seed + same input -> same page.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .config import HandwritingSettings
from .geometry import (Point, hermite, polyline_length, resample_evenly,
                       smooth_sample, stroke_outline, tangents_normals)
from .glyphlib import GlyphForm, GlyphLibrary
from .layout import LayoutResult, Line
from .noise import LineDrift, Noise1D, Rng


@dataclass
class InkPolygon:
    pts: List[Point]
    shade: float = 1.0   # relative opacity/pressure shade hint (0..1)


@dataclass
class PageInk:
    index: int
    polygons: List[InkPolygon]


# glyph-kind width multipliers (main strokes confident, connectors thin)
KIND_WIDTH = {"main": 1.0, "thin": 0.68, "dot": 1.12}


def _morph_form(rng: Rng, a: GlyphForm, b: GlyphForm) -> GlyphForm:
    """Смесь двух реальных вариантов буквы — непрерывное пространство форм.

    Оба варианта имеют одинаковую структуру штрихов (канонические 28 точек),
    поэтому смешивание попарно даёт новую, никогда не повторяющуюся букву.
    """
    alpha = rng.uniform(0.32, 0.68)

    def lerp(p, q):
        return (p[0] + (q[0] - p[0]) * alpha,
                p[1] + (q[1] - p[1]) * alpha)

    data = {
        "adv": a.adv + (b.adv - a.adv) * alpha,
        "entry": lerp(a.entry, b.entry) if (a.entry and b.entry)
                 else (a.entry or b.entry),
        "exit": lerp(a.exit, b.exit) if (a.exit and b.exit)
                else (a.exit or b.exit),
        "join_in": a.join_in,
        "join_out": a.join_out,
        "strokes": [],
    }
    if a.entry_dir and b.entry_dir:
        d = lerp(a.entry_dir, b.entry_dir)
        n = math.hypot(*d) or 1.0
        data["entry_dir"] = (d[0] / n, d[1] / n)
    else:
        data["entry_dir"] = a.entry_dir or b.entry_dir
    if a.exit_dir and b.exit_dir:
        d = lerp(a.exit_dir, b.exit_dir)
        n = math.hypot(*d) or 1.0
        data["exit_dir"] = (d[0] / n, d[1] / n)
    else:
        data["exit_dir"] = a.exit_dir or b.exit_dir
    for sa, sb in zip(a.strokes, b.strokes):
        data["strokes"].append({
            "k": sa["k"],
            "w": sa["w"] + (sb["w"] - sa["w"]) * alpha,
            "p": [lerp(p, q) for p, q in zip(sa["p"], sb["p"])],
        })
    return GlyphForm(a.char, a.form_idx, data)


class Writer:
    def __init__(self, lib: GlyphLibrary, settings: HandwritingSettings, seed: int) -> None:
        self.lib = lib
        self.s = settings
        self.seed = int(seed)
        self.xh = settings.x_height_mm
        self.pen_w = settings.pen_width_mm()
        self.var = max(0.0, min(1.0, settings.variability))
        self._cycle: dict = {}   # счётчик экземпляров каждой буквы (детерминированный цикл)

    # ------------------------------------------------------------------
    # glyph instance placement
    # ------------------------------------------------------------------
    def _pick_form(self, rng: Rng, ch: str, prev_ch: str, prev_form: Optional[GlyphForm]) -> Optional[GlyphForm]:
        forms = self.lib.forms_for(ch)
        if not forms:
            return None
        # детерминированный цикл вариантов: серия «аааа» проходит по разным
        # скелетным путям, а не выпадает случайно (иначе — «штампы»)
        n = len(forms)
        k = self._cycle.get(ch, 0)
        self._cycle[ch] = k + 1
        form = forms[(self.seed + k) % n]
        return form

    def _instance_transform(self, rng: Rng, form: GlyphForm, pen_x: float, baseline_fn,
                            careful: bool):
        """Return (points_transform_fn, width_scale, advance)."""
        v = self.var
        slant = math.radians(self.s.slant_deg + rng.signed(2.0))
        rot = math.radians(rng.signed(0.3 + 0.6 * v))
        sx = 1.0 + rng.signed(0.04) - (0.02 if careful else 0.0)
        sy = 1.0 + rng.signed(0.04)
        dy = rng.gauss(0.0, 0.045 + 0.08 * v) * self.xh * 0.28  # baseline breathing
        width_scale = 1.0 + 0.3 * rng.uniform(0, 1)  # давление: 1.0-1.3 от базы

        # contour noise in glyph units — длинная волна, без «дрожи»
        wob_amp = (0.0010 + 0.002 * v) * (1.6 if careful else 1.0)
        n1 = Noise1D(rng.derive(3), wavelength=0.55, amplitude=wob_amp, octaves=1)
        n2 = Noise1D(rng.derive(4), wavelength=0.55, amplitude=wob_amp, octaves=1)

        cos_r, sin_r = math.cos(rot), math.sin(rot)

        def transform(p: Point, t: float = 0.0) -> Point:
            x, y = p[0], p[1]
            # 1) smooth outline wobble
            x = x + n1(x * 2.1 + y * 1.3 + 7.0)
            y = y + n2(x * 1.7 - y * 2.2 + 3.0)
            # 2) scale
            x *= sx
            y *= sy
            # 3) slant shear around the baseline
            x += math.tan(slant) * y
            # 4) small rotation around the glyph's lower middle
            xr, yr = x - 0.45, y - 0.1
            x = 0.45 + xr * cos_r - yr * sin_r
            y = 0.1 + xr * sin_r + yr * cos_r
            # 5) to page space (page Y grows downward, glyph Y grows upward)
            px = pen_x + x * self.xh
            py = baseline_fn(px) - y * self.xh + dy
            return (px, py)

        adv = form.adv * self.xh * sx * GlyphLibrary.ADV_SCALE * (1.0 + rng.signed(0.02 + 0.05 * v))
        return transform, width_scale, adv

    # ------------------------------------------------------------------
    # stroke rendering
    # ------------------------------------------------------------------
    def _stroke_polygon(self, pts_mm: List[Point], rng: Rng, base_hw: float,
                        taper_in: bool, taper_out: bool, pressure: float,
                        rough_amp: float, samples_step: float) -> Optional[List[Point]]:
        if len(pts_mm) < 2:
            return None
        pts = smooth_sample(pts_mm, samples_per_seg=4) if len(pts_mm) < 8 else list(pts_mm)
        pts = resample_evenly(pts, samples_step)
        if len(pts) < 2:
            return None
        n = len(pts)
        pn = Noise1D(rng.derive(7), wavelength=max(2, n * 0.45), amplitude=0.7, octaves=1)
        rn = Noise1D(rng.derive(8), wavelength=max(2, n * 0.22), amplitude=rough_amp, octaves=1)

        def hw(t: float, p: Point) -> float:
            # нажатие постоянное: толщина неизменна по всей длине штриха
            return base_hw

        poly = stroke_outline(pts, hw, roughness=rn)
        return poly if len(poly) >= 3 else None

    # ------------------------------------------------------------------
    # connectors
    # ------------------------------------------------------------------
    def _connector(self, exit_p: Point, exit_dir: Point, entry_p: Point,
                   entry_dir: Point, rng: Rng, first_in_word: bool) -> List[Point]:
        dx = entry_p[0] - exit_p[0]
        dy = entry_p[1] - exit_p[1]
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return []
        # дуга связи — плавное продолжение движения пера: вышли из буквы
        # по её касательной, вошли в следующую по её касательной.
        # Без случайных провисов — только живая траектория.
        k = dist * (0.55 + 0.15 * rng.uniform(0, 1))
        # лёгкий случайный прогиб — как у руки
        sag = rng.signed(0.03 + 0.03 * self.var) * self.xh
        # никаких гигантских петель: высота дуги ограничена зоной стыка
        lo = min(exit_p[1], entry_p[1]) - 0.30 * self.xh
        hi = max(exit_p[1], entry_p[1]) + 0.55 * self.xh

        def ctl(anchor, d):
            y = max(lo, min(hi, anchor[1] + d[1] * k + sag))
            return (d[0] * k, y - anchor[1])

        m0 = ctl(exit_p, exit_dir)
        m1 = ctl(entry_p, entry_dir)
        pts = hermite(exit_p, m0, entry_p, m1, samples=18)
        # tiny lateral wobble on the connector
        n = Noise1D(rng.derive(9), wavelength=dist * 0.6,
                    amplitude=0.006 * self.xh * (0.6 + self.var), octaves=1)
        out = []
        for i, (x, y) in enumerate(pts):
            t = i / (len(pts) - 1)
            out.append((x, y + n(t * dist)))
        return out

    # ------------------------------------------------------------------
    # per-line writing
    # ------------------------------------------------------------------
    def _write_line(self, line: Line, rng: Rng, sample_step: float) -> List[InkPolygon]:
        s = self.s
        xh = self.xh
        out: List[InkPolygon] = []
        tilt_deg = rng.uniform(0.45, 1.0) * (1 if rng.chance(0.72) else -1)
        drift = LineDrift(rng.derive(21), tilt_deg=tilt_deg,
                          wave_mm=s.line_uneven_mm, span_mm=s.page_w_mm)

        def baseline_fn(x_mm: float) -> float:
            return line.y + drift.offset(x_mm, line.words[0].x if line.words else 0.0)

        # per-word pen-down boost ("утолщение в начале слова")
        for wi, word in enumerate(line.words):
            first_in_word = True
            prev_exit: Optional[Point] = None
            prev_exit_dir: Optional[Point] = None
            prev_form: Optional[GlyphForm] = None
            prev_ch = ""

            # words longer than the line curve gently along the baseline
            word_rng = rng.derive(100 + wi)
            arc = word.arc

            chars = list(word.text)
            for ci, ch in enumerate(chars):
                crng = word_rng.derive(ci * 7 + 1)
                careful = crng.chance(0.035 + 0.03 * self.var)

                form = self._pick_form(crng, ch, prev_ch, prev_form)
                if form is None:
                    # неизвестный символ: прямоугольная заглушка, ошибка в лог
                    import logging
                    logging.getLogger("handwriter").warning(
                        "нет глифа для символа %r (U+%04X)", ch, ord(ch))
                    if ci == 0:
                        pen_x = word.x
                    else:
                        pen_x = pen_x + prev_adv
                    prev_adv = 0.85 * self.xh
                    bx, by = pen_x, baseline_fn(pen_x)
                    hw, hh = 0.32 * self.xh, 0.46 * self.xh
                    box = [(bx - hw, by - hh * 0.15), (bx + hw, by - hh * 0.15),
                           (bx + hw, by + hh), (bx - hw, by + hh),
                           (bx - hw, by - hh * 0.15)]
                    poly = self._stroke_polygon(
                        box, crng.derive(9), base_hw=self.pen_w * 0.5,
                        taper_in=False, taper_out=False, pressure=1.0,
                        rough_amp=0.0, samples_step=sample_step)
                    if poly:
                        out.append(InkPolygon(poly, shade=0.92))
                    prev_exit = None
                    prev_form = None
                    prev_ch = ch
                    first_in_word = False
                    continue

                # horizontal position: advance tracking with slight squeeze
                if ci == 0:
                    pen_x = word.x
                else:
                    pen_x = pen_x + prev_adv

                transform, wscale, adv = self._instance_transform(
                    crng, form, pen_x, baseline_fn, careful)
                # keep the same connected-letter tightening the layout measures
                if prev_ch and prev_ch.isalpha() and ch.isalpha():
                    adv *= 0.97
                if word.squeeze != 1.0:
                    adv *= word.squeeze
                prev_adv = adv

                # entry/exit anchors in page space
                entry_p = transform(form.entry) if form.entry else None
                exit_p = transform(form.exit) if form.exit else None
                # направление пера из реальной траектории (в координатах листа)
                def _page_dir(anchor_pt, gdir, fallback):
                    if anchor_pt is None or gdir is None:
                        return fallback
                    p0 = transform(anchor_pt)
                    p1 = transform((anchor_pt[0] + gdir[0],
                                    anchor_pt[1] + gdir[1]))
                    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                    n = math.hypot(dx, dy) or 1.0
                    return (dx / n, dy / n)

                exit_dir = _page_dir(form.exit, form.exit_dir,
                                     (1.0, -(0.20 + rng.signed(0.16))))
                entry_dir = _page_dir(form.entry, form.entry_dir,
                                      (1.0, -(0.18 + rng.signed(0.16))))

                # connector from the previous letter
                if prev_exit is not None and prev_form is not None and entry_p is not None:
                    can_join = (prev_form.join_out and form.join_in
                                and not first_in_word)
                    # capitals usually do not connect forward
                    if prev_ch.isupper() and not prev_ch.islower():
                        can_join = can_join and crng.chance(0.12)
                    p_connect = 0.90 + 0.08 * (1.0 - self.var)
                    if self.var > 0.72:
                        p_connect = 0.80
                    if can_join and crng.chance(p_connect):
                        cpts = self._connector(prev_exit,
                                               prev_exit_dir or exit_dir,
                                               entry_p,
                                               entry_dir, crng.derive(ci),
                                               first_in_word=False)
                        if cpts:
                            # одна и та же толщина пера — связка как часть буквы
                            poly = self._stroke_polygon(
                                cpts, crng.derive(50 + ci),
                                base_hw=self.pen_w * 0.5,
                                taper_in=False, taper_out=False,
                                pressure=1.0, rough_amp=self.pen_w * 0.06,
                                samples_step=sample_step)
                            if poly:
                                out.append(InkPolygon(poly, shade=0.92))

                # draw the glyph: outline forms (font base) or stroke forms
                word_len = max(1e-6, word.width)
                if form.outlines:
                    for oi, cont in enumerate(form.outlines):
                        npts = len(cont)
                        if npts < 3:
                            continue
                        pts_mm = []
                        for pi, p in enumerate(cont):
                            t = pi / max(1, npts)
                            px, py = transform(p, t)
                            if arc:
                                bow = math.sin(math.pi * (px - word.x) / word_len) * arc
                                py += bow
                                px += (t - 0.5) * arc * 0.12
                            pts_mm.append((px, py))
                        # subtle pen/paper edge texture (very low amplitude)
                        orng = crng.derive(300 + oi)
                        nedge = Noise1D(orng.derive(1),
                                        wavelength=max(2.0, npts * 0.16),
                                        amplitude=self.pen_w * 0.035, octaves=1)
                        cx = sum(x for x, _ in pts_mm) / npts
                        cy = sum(y for _, y in pts_mm) / npts
                        cont_pts = []
                        for pi, (x, y) in enumerate(pts_mm):
                            dx, dy = x - cx, y - cy
                            d = math.hypot(dx, dy) or 1.0
                            r = nedge(pi * 0.9)
                            cont_pts.append((x + dx / d * r, y + dy / d * r))
                        out.append(InkPolygon(cont_pts, shade=1.0))

                for si, st in enumerate(form.strokes):
                    srng = crng.derive(200 + si)
                    # smooth the knots into a dense curve first, then transform
                    dense = smooth_sample(st["p"], samples_per_seg=10)
                    pts_mm = []
                    npts = len(dense)
                    for pi, p in enumerate(dense):
                        t = pi / max(1, npts - 1)
                        px, py = transform(p, t)
                        if arc:
                            bow = math.sin(math.pi * (px - word.x) / word_len) * arc
                            py += bow
                            px += (t - 0.5) * arc * 0.12
                        pts_mm.append((px, py))

                    kind = st["k"]
                    base_hw = self.pen_w * 0.5 * KIND_WIDTH.get(kind, 1.0) * st["w"] * wscale
                    if first_in_word and kind == "main":
                        base_hw *= 1.0 + 0.05 * (0.4 + self.var)
                    poly = self._stroke_polygon(
                        pts_mm, srng, base_hw=base_hw,
                        taper_in=False,
                        taper_out=False,
                        pressure=1.0,
                        rough_amp=self.pen_w * (0.005 + 0.005 * self.var),
                        samples_step=sample_step)
                    if poly:
                        out.append(InkPolygon(poly, shade=1.0))

                prev_exit = exit_p
                prev_exit_dir = exit_dir
                prev_form = form
                prev_ch = ch
                first_in_word = False

            # end of word: bigger gap is handled by layout advance
        return out

    # ------------------------------------------------------------------
    # public API
    # ------------------------------------------------------------------
    def render_pages(self, layout: LayoutResult, sample_step_mm: float = 0.16,
                     progress=None) -> List[PageInk]:
        rng = Rng(self.seed)
        pages: List[PageInk] = []
        total = len(layout.pages)
        for pi, page in enumerate(layout.pages):
            prng = rng.derive(500 + pi)
            polys: List[InkPolygon] = []
            for li, line in enumerate(page.lines):
                lrng = prng.derive(li * 13 + 1)
                polys.extend(self._write_line(line, lrng, sample_step_mm))
            pages.append(PageInk(index=page.index, polygons=polys))
            if progress is not None:
                progress(pi + 1, total)
        return pages
