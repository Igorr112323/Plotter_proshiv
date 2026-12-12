"""The handwriting writer: laid-out text -> ink polygons on paper.

The engine imitates the *motor* side of handwriting instead of laying a font
down with jitter on top:

* every letter instance is a real blend (morph) of two stored hand-written
  forms, picked by a context-aware scoring of several candidates (previous /
  next letter, word position, join geometry), with explicit memory of the last
  instance of that letter — repeated letters are never stamps;
* variability is parametric: a slow low-frequency "hand" drift of slant, size,
  width and rhythm along the line, plus per-letter width / height / aspect,
  oval openness, ascender / descender reach, entry / exit angle, loop phase
  and baseline breathing.  Nothing shakes individual points with white noise;
* the pen has dynamics: light touch-down, confident body, soft lift-off,
  slightly heavier down-strokes, thin connectors, round pen tips and a very
  light paper micro-texture on the ink edge;
* the letter is drawn as *one pen trace* per continuous chain of strokes; the
  rings of that trace are filled together with the winding rule, so the inner
  seams of «о», «а», «ш» never show up as notches;
* connectors continue the pen travel from the real pen-lift / pen-down
  tangents of the neighbouring letters (a natural arc with a hand sag, never a
  ruler arc) and may break where a real hand would lift the pen;
* the whole line gets a slow tilt / drift.

Everything is driven by seeded RNG streams: same seed + same input -> same page.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .config import HandwritingSettings
from .geometry import (Point, hermite, resample_evenly, smooth_sample,
                       stroke_outline)
from .glyphlib import GlyphForm, GlyphLibrary
from .layout import LayoutResult, Line
from .noise import LineDrift, Noise1D, Rng


@dataclass
class InkPolygon:
    pts: List[Point]
    shade: float = 1.0   # relative opacity/pressure shade hint (0..1)
    group: int = 0       # rings of one pen trace (filled together)


@dataclass
class PageInk:
    index: int
    polygons: List[InkPolygon]


# glyph-kind width multipliers (main strokes confident, connectors thin)
KIND_WIDTH = {"main": 1.0, "thin": 0.68, "dot": 1.14, "flag": 0.92}


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _norm(v: Point) -> Point:
    n = math.hypot(v[0], v[1])
    if n < 1e-9:
        return (1.0, 0.0)
    return (v[0] / n, v[1] / n)


def _lerp_pt(p: Point, q: Point, a: float) -> Point:
    return (p[0] + (q[0] - p[0]) * a, p[1] + (q[1] - p[1]) * a)


# ---------------------------------------------------------------------------
# morphing
# ---------------------------------------------------------------------------
def morph_forms(a: GlyphForm, b: GlyphForm, alpha: float) -> GlyphForm:
    """Смесь двух реальных вариантов буквы — непрерывное пространство форм.

    Both forms share the same stroke topology (canonical hand trajectories), so
    the pairwise blend is a new, never-repeating letter of the same hand.
    """
    alpha = _clamp(alpha, 0.0, 1.0)
    data = {
        "adv": a.adv + (b.adv - a.adv) * alpha,
        "entry": (_lerp_pt(a.entry, b.entry, alpha)
                  if (a.entry and b.entry) else (a.entry or b.entry)),
        "exit": (_lerp_pt(a.exit, b.exit, alpha)
                 if (a.exit and b.exit) else (a.exit or b.exit)),
        "join_in": a.join_in and b.join_in,
        "join_out": a.join_out and b.join_out,
        "strokes": [],
    }
    if a.entry_dir and b.entry_dir:
        data["entry_dir"] = _norm(_lerp_pt(a.entry_dir, b.entry_dir, alpha))
    else:
        data["entry_dir"] = a.entry_dir or b.entry_dir
    if a.exit_dir and b.exit_dir:
        data["exit_dir"] = _norm(_lerp_pt(a.exit_dir, b.exit_dir, alpha))
    else:
        data["exit_dir"] = a.exit_dir or b.exit_dir
    for sa, sb in zip(a.strokes, b.strokes):
        data["strokes"].append({
            "k": sa["k"],
            "w": sa["w"] + (sb["w"] - sa["w"]) * alpha,
            "p": [_lerp_pt(p, q, alpha) for p, q in zip(sa["p"], sb["p"])],
        })
    return GlyphForm(a.char, min(a.form_idx, b.form_idx), data)


# Backwards-compatible private alias (older tools / docs call it this way).
def _morph_form(rng: Rng, a: GlyphForm, b: GlyphForm) -> GlyphForm:
    return morph_forms(a, b, rng.uniform(0.30, 0.70))


def _compatible(a: GlyphForm, b: GlyphForm) -> bool:
    """Can two forms be morphed? (same stroke topology)"""
    if a.outlines or b.outlines:
        return len(a.outlines) == len(b.outlines) and not a.strokes
    if len(a.strokes) != len(b.strokes):
        return False
    for sa, sb in zip(a.strokes, b.strokes):
        if sa["k"] != sb["k"] or len(sa["p"]) != len(sb["p"]):
            return False
    return True


# ---------------------------------------------------------------------------
# motor state
# ---------------------------------------------------------------------------
@dataclass
class _Motor:
    """Per-instance motor parameters (dimensionless, glyph units)."""

    sx: float = 1.0          # width scale
    sy: float = 1.0          # height scale
    slant: float = 0.0       # extra slant (radians) on top of the style slant
    shear: float = 0.0       # full-height vertical shear (top vs baseline lean)
    bend: float = 0.0        # gentle bow of the whole letter
    asc: float = 0.0         # ascender reach offset (fraction)
    desc: float = 0.0        # descender reach offset (fraction)
    openness: float = 0.0    # oval / loop openness offset
    aspect: float = 0.0      # extra width/height aspect shift
    cap: float = 1.0         # capital height multiplier
    dy: float = 0.0          # baseline breathing, millimetres
    rot: float = 0.0         # rotation, radians
    wscale: float = 1.0      # pen pressure multiplier
    phase: float = 0.0       # loop phase shift (open/closed ovals, tails)

    def signature(self) -> Tuple[float, ...]:
        return (round(self.sx, 3), round(self.sy, 3), round(self.slant, 3),
                round(self.openness, 3), round(self.aspect, 3),
                round(self.asc, 3), round(self.desc, 3), round(self.phase, 3))


@dataclass
class _Plan:
    """A letter chosen for a word before its exact x position is fixed."""

    ch: str
    form: GlyphForm
    motor: _Motor
    advance: float
    careful: bool
    position: str


@dataclass
class _Placed:
    """A letter placed at its x position, with the page-space pen anchors."""

    plan: _Plan
    transform: object
    entry: Optional[Point]
    exit: Optional[Point]
    entry_dir: Point
    exit_dir: Point
    advance: float


class _HandLine:
    """Slow low-frequency "hand" behaviour shared by a whole written line.

    Slant, size, width and rhythm drift smoothly over tens of centimetres, so
    neighbouring letters look written by the same hand while still differing.
    """

    def __init__(self, rng: Rng, span_mm: float, variability: float) -> None:
        v = variability
        self._slant = Noise1D(rng.derive(1), wavelength=max(55.0, span_mm * 0.55),
                              amplitude=math.radians(0.9 + 1.2 * v), octaves=1)
        self._shear = Noise1D(rng.derive(2), wavelength=max(85.0, span_mm * 0.9),
                              amplitude=0.008 + 0.016 * v, octaves=1)
        self._size = Noise1D(rng.derive(3), wavelength=max(65.0, span_mm * 0.7),
                             amplitude=0.016 + 0.022 * v, octaves=1)
        self._width = Noise1D(rng.derive(4), wavelength=max(50.0, span_mm * 0.5),
                              amplitude=0.018 + 0.024 * v, octaves=1)
        self._rhythm = Noise1D(rng.derive(5), wavelength=max(38.0, span_mm * 0.35),
                               amplitude=0.022 + 0.032 * v, octaves=1)
        self._breath = Noise1D(rng.derive(6), wavelength=max(32.0, span_mm * 0.30),
                               amplitude=0.016 + 0.024 * v, octaves=1)

    def slant_at(self, x_mm: float) -> float:
        return self._slant(x_mm)

    def shear_at(self, x_mm: float) -> float:
        return self._shear(x_mm)

    def size_at(self, x_mm: float) -> float:
        return 1.0 + self._size(x_mm)

    def width_at(self, x_mm: float) -> float:
        return 1.0 + self._width(x_mm)

    def rhythm_at(self, x_mm: float) -> float:
        return self._rhythm(x_mm)

    def breath_at(self, x_mm: float) -> float:
        return self._breath(x_mm)


class Writer:
    def __init__(self, lib: GlyphLibrary, settings: HandwritingSettings,
                 seed: int) -> None:
        self.lib = lib
        self.s = settings
        self.seed = int(seed)
        self.xh = settings.x_height_mm
        self.pen_w = settings.pen_width_mm()
        self.var = max(0.0, min(1.0, settings.variability))
        # memory of the last instance drawn for every character (anti-stamp)
        self._last_motor: Dict[str, _Motor] = {}
        self._last_pair: Dict[str, Tuple[int, int, float]] = {}

    def instance_points(self, ch: str, rng: Rng,
                        position: str = "medial") -> List[List[Point]]:
        """One concrete instance of `ch` as the page engine draws it.

        Diagnostics helper (tools/selfcheck.py, tests): runs the very same
        form choice -> morph -> motor -> warp chain the engine uses, but returns
        the pen polyline in glyph space instead of ink polygons.
        """
        form = self._pick_form(rng, ch, "", None, "", position)
        if form is None:
            return []
        hand = _HandLine(rng.derive(31), 120.0, self.var)
        motor = self._motor(rng, form, hand, 0.0, position, "", False)
        warp = self._warp_fn(form, motor)
        return [[warp(tuple(p), si, i / max(1, len(st["p"]) - 1))
                 for i, p in enumerate(st["p"])]
                for si, st in enumerate(form.strokes)]

    # ==================================================================
    # form choice: allograf selection + morphing + context + anti-repeat
    # ==================================================================
    def _pick_form(self, rng: Rng, ch: str, prev_ch: str = "",
                   prev_form: Optional[GlyphForm] = None,
                   next_ch: str = "", position: str = "medial") -> Optional[GlyphForm]:
        """Choose and morph a form via context scoring of seeded candidates.

        A few random (form, partner, alpha) candidates are scored on how their
        pen-down / pen-up anchors and join capability fit the neighbours and
        the word position; a seeded preference keeps the choice from becoming
        rigid, and the memory of the previous instance of this letter keeps
        repeated letters from repeating.
        """
        forms = self.lib.forms_for(ch)
        if not forms:
            return None
        n = len(forms)
        if n == 1:
            return forms[0]

        best: Optional[Tuple[float, int, int, float]] = None
        last = self._last_pair.get(ch)
        for _ in range(8):
            ia = rng.randint(0, n - 1)
            ib = ia
            alpha = 1.0
            if n > 2:
                ib = rng.randint(0, n - 1)
                if ib == ia:
                    ib = (ia + 1 + rng.randint(0, n - 2)) % n
                alpha = rng.uniform(0.30, 0.70)
            a, b = forms[ia], forms[ib]
            if ib != ia and not _compatible(a, b):
                ib, alpha = ia, 1.0
                b = a
            adv = a.adv + (b.adv - a.adv) * alpha
            entry = (_lerp_pt(a.entry, b.entry, alpha)
                     if (a.entry and b.entry) else (a.entry or b.entry))
            exit_ = (_lerp_pt(a.exit, b.exit, alpha)
                     if (a.exit and b.exit) else (a.exit or b.exit))

            score = 0.55 * rng.uniform(0.0, 1.0)
            # word-initial letters stand a little taller, final ones relax
            if position == "initial":
                score += 0.25 * ((a.y_max + b.y_max) * 0.5 - 1.0)
            elif position == "final":
                score += 0.16 * (((a.x_max + b.x_max) * 0.5) - adv)
            # pen-down point: easy entry near the pen line of the previous letter
            if entry is not None:
                if prev_form is not None and prev_form.exit is not None:
                    score -= 0.55 * min(1.6, abs(entry[1] - prev_form.exit[1]))
                else:
                    score -= 0.30 * abs(entry[1] - 0.45)
            # pen-up point: hand the pen over around mid height
            if exit_ is not None:
                score -= 0.35 * abs(exit_[1] - 0.35)
            # join capability towards the next letter
            if next_ch and next_ch.isalpha() and not (a.join_out and b.join_out):
                score -= 0.40
            # anti-repeat: do not hand out the same form pair / alpha twice
            if last is not None:
                lia, lib_, la = last
                if ia == lia and ib == lib_:
                    score -= 0.80
                if abs(alpha - la) < 0.12:
                    score -= 0.30
            # same letter twice in a row: prefer a different topology trace
            if prev_form is not None and prev_form.char == ch:
                if prev_form.form_idx == ia:
                    score -= 0.40
            if best is None or score > best[0]:
                best = (score, ia, ib, alpha)

        _, ia, ib, alpha = best
        self._last_pair[ch] = (ia, ib, alpha)
        if ib == ia or alpha >= 0.999:
            return forms[ia]
        return morph_forms(forms[ia], forms[ib], alpha)

    # ==================================================================
    # motor parameters: low-frequency hand drift + per-letter detail
    # ==================================================================
    def _motor(self, rng: Rng, form: GlyphForm, hand: _HandLine,
               at_mm: float, position: str, prev_ch: str,
               careful: bool) -> _Motor:
        v = self.var
        m = _Motor()
        m.slant = hand.slant_at(at_mm)
        m.rot = math.radians(rng.gauss(0.0, 0.20 + 0.35 * v))
        m.shear = hand.shear_at(at_mm) + rng.gauss(0.0, 0.008 + 0.014 * v)
        m.sx = hand.width_at(at_mm) + rng.gauss(0.0, 0.022 + 0.026 * v)
        m.sy = hand.size_at(at_mm) + rng.gauss(0.0, 0.016 + 0.020 * v)
        m.dy = hand.breath_at(at_mm) * 0.30 * self.xh
        m.bend = rng.gauss(0.0, 0.007 + 0.011 * v)
        m.openness = rng.gauss(0.0, 0.042 + 0.052 * v)
        m.asc = rng.gauss(0.0, 0.040 + 0.042 * v)
        m.desc = rng.gauss(0.0, 0.040 + 0.042 * v)
        m.wscale = 1.0 + rng.gauss(0.0, 0.042 + 0.042 * v)
        # real shape parameters of the motor command — these carry the visible
        # difference between two instances of the same letter
        m.aspect = rng.gauss(0.0, 0.040 + 0.045 * v)
        m.phase = rng.gauss(0.0, 0.50 + 0.50 * v)
        m.cap = 1.0 + rng.gauss(0.0, 0.028 + 0.028 * v)
        if form.is_dot():
            m.phase *= 0.2
            m.aspect *= 0.4
        # word position: careful start, relaxed ending
        if position == "initial":
            m.sy += 0.010
            m.sx -= 0.006
            m.wscale += 0.012
        elif position == "final":
            m.sx += 0.008
            m.sy -= 0.006
            m.wscale -= 0.016
        if careful:                      # an occasional extra-careful letter
            m.sx *= 0.985
            m.sy *= 1.010
            m.openness *= 0.5
        if form.is_upper():
            m.sx *= 1.0 + rng.signed(0.022)
            m.sy *= 1.0 + rng.signed(0.016)
        # a repeat of the same letter gets a different hand state, always
        if prev_ch == form.char:
            m.sx += rng.signed(0.055 + 0.05 * v)
            m.sy += rng.signed(0.032 + 0.03 * v)
            m.openness += rng.signed(0.065 + 0.05 * v)
            m.aspect += rng.signed(0.045 + 0.04 * v)
            m.phase += rng.signed(0.85 + 0.50 * v)
            m.slant += rng.signed(0.016)
            m.asc += rng.signed(0.035)
            m.desc += rng.signed(0.035)
            m.cap += rng.signed(0.025)
        # anti-stamp memory: push the new instance away from the previous one
        last = self._last_motor.get(form.char)
        if last is not None:
            for _ in range(4):
                if _signature_distance(m, last) >= 0.13:
                    break
                m.sx = _clamp(m.sx + rng.signed(0.042), 0.80, 1.22)
                m.sy = _clamp(m.sy + rng.signed(0.024), 0.82, 1.20)
                m.openness += rng.signed(0.048)
                m.aspect += rng.signed(0.040)
                m.phase += rng.signed(0.55)
                m.asc += rng.signed(0.035)
                m.desc += rng.signed(0.035)
                m.slant += rng.signed(0.010)
        m.sx = _clamp(m.sx, 0.80, 1.22)
        m.sy = _clamp(m.sy, 0.82, 1.20)
        m.dy = _clamp(m.dy, -0.12, 0.12) * self.xh
        m.wscale = _clamp(m.wscale, 0.88, 1.14)
        m.openness = _clamp(m.openness, -0.17, 0.17)
        m.aspect = _clamp(m.aspect, -0.14, 0.14)
        m.phase = _clamp(m.phase, -1.35, 1.35)
        m.cap = _clamp(m.cap, 0.94, 1.07)
        m.asc = _clamp(m.asc, -0.16, 0.16)
        m.desc = _clamp(m.desc, -0.16, 0.16)
        self._last_motor[form.char] = m
        return m

    # ==================================================================
    # parametric warp of one letter instance
    # ==================================================================
    def _warp_fn(self, form: GlyphForm, motor: _Motor):
        """Parametric morph of one letter instance (the motor layer).

        Order matters: loop phase (topology-safe openness / tail length), then
        proportions (aspect / width / height / ascender / descender reach /
        capital height), then the hand pose (bow, slant, shear, rotation).
        Every parameter keeps the letter readable.
        """
        aspect = motor.aspect
        sx = motor.sx * (1.0 + aspect)
        sy = motor.sy / (1.0 + aspect)
        if form.is_upper():
            sy *= motor.cap
        slant = math.radians(self.s.slant_deg) + motor.slant
        tan_s = math.tan(slant)
        shear = motor.shear
        cos_r, sin_r = math.cos(motor.rot), math.sin(motor.rot)
        ax = form.x_min + 0.5 * (form.x_max - form.x_min)
        top = max(1.0, form.y_max)
        bot = min(0.0, form.y_min)
        asc_zone = (1.0, top) if top > 1.02 else None
        desc_zone = (bot, 0.0) if bot < -0.02 else None
        open_k = motor.openness
        asc_k = 1.0 + motor.asc
        desc_k = 1.0 + motor.desc
        bend = motor.bend
        width = max(0.30, form.fitted_adv())
        phase = motor.phase
        order = {}
        oi = 0
        for chain in (form.chains or [[i] for i in range(len(form.strokes))]):
            for si in chain:
                order[si] = oi
                oi += 1
        n_all = max(1, oi)

        def warp(p: Point, si: int = 0, t: float = 0.0) -> Point:
            x, y = p
            # 0) loop phase: the hand never closes an oval the same way twice —
            #    the stroke drifts up / down a little along the travel, and the
            #    final tail swings out / in with the same phase.
            if phase:
                frac = (order.get(si, 0) + t) / n_all
                y = y + phase * 0.075 * (0.35 + 0.65 * frac)
                if order.get(si, 0) == n_all - 1 and t > 0.55:
                    x = x + phase * 0.030 * (t - 0.55) / 0.45
            # 1) oval / loop openness: pull the middle band sideways
            if open_k:
                band = 1.0 - min(1.0, abs(y - 0.5) * 1.7)
                x = x + open_k * band * (x - ax)
            # 2) ascender / descender reach (protruding zones only)
            if asc_zone is not None and y > asc_zone[0]:
                y = asc_zone[0] + (y - asc_zone[0]) * asc_k
            if desc_zone is not None and y < 0.0:
                y = y * desc_k
            # 3) width / height
            #    The hand varies the *x-height* (the body of the letter) much
            #    more than the reach of its ascenders and descenders: a mast
            #    keeps its length while the bowl under it breathes.  Scaling
            #    the whole glyph with sy would let «д» grow to capital height
            #    in the middle of a word, which reads as a different letter.
            x = ax + (x - ax) * sx
            if y > 1.0:
                y = 1.0 + (y - 1.0) * sy * asc_k
            elif y < 0.0:
                y = y * sy * desc_k
            else:
                y *= sy
            # 4) a gentle whole-letter bow: the hand travels on an arc
            if bend:
                y = y + bend * math.sin(math.pi * _clamp(x / width, 0.0, 1.0))
            # 5) slant + shear (the top leans a hair more than the baseline)
            x = x + (tan_s + shear) * y
            # 6) tiny rotation around the lower middle
            if motor.rot:
                xr, yr = x - ax, y - 0.1
                x = ax + xr * cos_r - yr * sin_r
                y = 0.1 + xr * sin_r + yr * cos_r
            return (x, y)

        return warp

    def _place(self, rng: Rng, plan: _Plan, pen_x: float,
               baseline_fn) -> _Placed:
        xh = self.xh
        motor = plan.motor
        warp = self._warp_fn(plan.form, motor)

        def transform(p: Point, si: int = 0, t: float = 0.0) -> Point:
            x, y = warp(p, si, t)
            px = pen_x + x * xh
            py = baseline_fn(px) - y * xh + motor.dy
            return (px, py)

        def anchor_dir(gdir: Optional[Point], anchor: Optional[Point],
                       fallback: Point) -> Point:
            if anchor is None or gdir is None:
                return fallback
            step = 0.30
            p0 = transform(anchor)
            p1 = transform((anchor[0] + gdir[0] * step,
                            anchor[1] + gdir[1] * step))
            d = (p1[0] - p0[0], p1[1] - p0[1])
            if math.hypot(*d) < 1e-6:
                return fallback
            return _norm(d)

        entry = transform(plan.form.entry) if plan.form.entry else None
        exit_ = transform(plan.form.exit) if plan.form.exit else None
        entry_dir = anchor_dir(plan.form.entry_dir, plan.form.entry, (1.0, 0.30))
        exit_dir = anchor_dir(plan.form.exit_dir, plan.form.exit, (1.0, 0.16))
        inst = _Placed(plan=plan, transform=transform, entry=entry, exit=exit_,
                       entry_dir=entry_dir, exit_dir=exit_dir,
                       advance=plan.advance)
        return inst

    # ==================================================================
    # pen dynamics
    # ==================================================================
    def _width_profile(self, kind: str, base_hw: float, n: int,
                       taper_in: bool, taper_out: bool,
                       downstroke: bool) -> List[float]:
        """Half-width along a stroke: light touch-down, body, soft lift-off."""
        if n <= 0:
            return []
        if n == 1:
            return [base_hw]
        n_in = max(1, int(round(n * (0.16 if kind == "main" else 0.11))))
        n_out = max(1, int(round(n * (0.20 if kind == "main" else 0.13))))
        press = 0.055 if kind in ("main", "flag") else 0.035
        if downstroke:
            press += 0.045
        out: List[float] = []
        for i in range(n):
            t = i / (n - 1)
            if taper_in and i < n_in:
                u = i / n_in
                gain = 0.58 + 0.42 * (u ** 0.60)
            elif taper_out and (n - 1 - i) < n_out:
                u = (n - 1 - i) / n_out
                gain = 0.64 + 0.36 * (u ** 0.70)
            else:
                gain = 1.0
            gain *= 1.0 + press * math.sin(math.pi * t)
            out.append(max(0.0, base_hw * gain))
        return out

    def _ribbon(self, pts_mm: List[Point], rng: Rng, base_hw: float,
                taper_in: bool = True, taper_out: bool = True,
                pressure: float = 1.0, rough_amp: float = 0.0,
                samples_step: float = 0.16, kind: str = "main",
                downstroke: bool = False,
                caps: Tuple[bool, bool] = (True, True)) -> Optional[List[Point]]:
        """One ink ring: a variable-width ribbon with round pen tips."""
        if len(pts_mm) < 2:
            return None
        pts = (smooth_sample(pts_mm, samples_per_seg=4)
               if len(pts_mm) < 8 else list(pts_mm))
        pts = resample_evenly(pts, samples_step)
        if len(pts) < 2:
            return None
        n = len(pts)
        hw = self._width_profile(kind, base_hw * pressure, n,
                                 taper_in, taper_out, downstroke)
        rough = None
        if rough_amp > 1e-6:
            span = max(2.0, n * 0.35)
            rn = Noise1D(rng.derive(8), wavelength=span, amplitude=rough_amp,
                         octaves=1)
            rough = lambda t: rn(t * span)  # noqa: E731
        poly = stroke_outline(pts, half_widths=hw, roughness=rough, caps=caps)
        return poly if len(poly) >= 3 else None

    # ==================================================================
    # connectors: the pen keeps travelling from letter to letter
    # ==================================================================
    def _connector(self, exit_p: Point, exit_dir: Point, entry_p: Point,
                   entry_dir: Point, rng: Rng,
                   next_up: bool = False,
                   base_y: Optional[float] = None,
                   round_next: bool = False) -> List[Point]:
        """The pen's travel between two letters.

        Cursive joins are short *drops*: the pen leaves the letter where its own
        stroke ends and goes down into the next letter.  The curve is a cubic
        that starts along the real pen-lift tangent and arrives along the pen
        travel of the next letter, with a small arm sag and overshoot; it never
        climbs over the letters and never makes a loop.
        """
        dx = entry_p[0] - exit_p[0]
        dy = entry_p[1] - exit_p[1]
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return []
        xh = self.xh
        v = self.var
        gap = max(0.02 * xh, dx)
        # momentum: the pen leaves along its exit tangent and arrives along the
        # entry tangent of the next letter (the arrival velocity is its travel
        # direction, so the control point sits *behind* the pen).
        k_out = min(0.40 * dist, 0.10 * xh + 0.34 * gap)
        k_in = min(0.85 * dist, 0.18 * xh + 0.58 * gap)
        if next_up:
            # the next letter starts with an up-stroke: give the join room
            k_in = min(0.95 * dist, 0.26 * xh + 0.70 * gap)
        sag = xh * (0.016 + 0.024 * v) * rng.signed(1.0)
        # Hermite tangents are absolute vectors; the cubic basis pulls the
        # curve by ~0.15 of the tangent, so scale them to get a real, gentle
        # bend (bezier-equivalent control points at ~0.4 / 0.5 of the gap).
        m0 = (exit_dir[0] * dist * 1.15, exit_dir[1] * dist * 1.15 + sag)
        m1 = (entry_dir[0] * dist * 1.45, entry_dir[1] * dist * 1.45 + sag)
        # A join never climbs over the letters.  What matters is the curve's
        # excursion, not the tangent itself: a cubic Hermite rises about
        # 0.148 * |tangent| above the chord, so the vertical component of each
        # tangent is capped to keep the bow inside a plausible band.
        low_join = (base_y is not None
                    and (base_y - exit_p[1]) < 0.35 * xh
                    and (base_y - entry_p[1]) < 0.45 * xh)
        vy_max = 0.80 * xh if low_join else 1.55 * xh
        top = min(exit_p[1], entry_p[1]) - (0.12 * xh if low_join else 0.40 * xh)
        bot = max(exit_p[1], entry_p[1]) + 0.18 * xh

        def clamp_v(m: Point, base: float) -> Point:
            vy = _clamp(m[1], -vy_max, vy_max)
            return (m[0], _clamp(base + vy, top, bot) - base)

        m0 = clamp_v(m0, exit_p[1])
        m1 = clamp_v(m1, entry_p[1])
        # A real join is a *drop*: when the letter releases the pen high above
        # the line, the hand brings it down to the baseline first, lets it
        # brush the paper there and only then rises into the next letter.
        # a drop only makes sense when the *next* letter also starts low on the
        # line; if it begins at the top (р, в, б …) the hand rises straight into
        # it and never touches the baseline on the way
        entry_low = True
        if base_y is not None:
            # "низко" = вход следующей буквы у самой линии, а не наверху
            # (у «л», «р», «в» вход расположен ВЫШЕ линии: разница отрицательна)
            h = base_y - entry_p[1]
            entry_low = -0.15 * xh < h < 0.45 * xh
        high = (base_y is not None and (base_y - exit_p[1]) > 0.30 * xh
                and entry_low)
        if high and dx > 0.05 * xh:
            tx = exit_p[0] + max(0.24 * xh, 0.58 * dx)
            ty = base_y - xh * (0.02 + 0.04 * (1.0 - v))
            ty = min(ty, entry_p[1] - 0.015 * xh)
            d1 = max(0.22 * xh, math.hypot(tx - exit_p[0], ty - exit_p[1]))
            a0 = (exit_dir[0] * d1 * 1.10, exit_dir[1] * d1 * 1.10 + sag)
            a0 = clamp_v(a0, exit_p[1])
            # flat brush at the line: forward, with a tiny wrist tilt
            mt = (d1 * (0.30 + 0.10 * rng.uniform()), -0.08 * xh * rng.signed(1.0))
            d2 = max(0.20 * xh, math.hypot(entry_p[0] - tx, entry_p[1] - ty))
            a1 = (d2 * (0.34 + 0.10 * rng.uniform()),
                  xh * (0.05 + 0.05 * rng.uniform()))
            b1 = (entry_dir[0] * d2 * 1.25, entry_dir[1] * d2 * 1.25 + sag)
            b1 = clamp_v(b1, entry_p[1])
            pts = hermite(exit_p, a0, (tx, ty), mt, samples=12)
            pts += hermite((tx, ty), a1, entry_p, b1, samples=12)[1:]
        else:
            pts = hermite(exit_p, m0, entry_p, m1, samples=16)
            if low_join:
                # both ends sit near the line: the hand goes there directly.
                # A cubic would bow above the chord, so the vertical profile is
                # spread evenly over the chord and the pen never climbs.
                n = len(pts)
                y0, y1 = exit_p[1], entry_p[1]
                for i, (px, py) in enumerate(pts):
                    f = i / max(1, n - 1)
                    want = y0 + (y1 - y0) * f
                    # keep only a whisper of the natural bow, never beyond the
                    # straight line between the two pen anchors
                    bow = min(0.30 * xh, 0.22 * dist)
                    if py > want:
                        py = want + min(py - want, bow * 0.12 * math.sin(math.pi * f))
                    pts[i] = (px, py)
        # Связка в прописях — плоская волна ПО ЛИНИИ: перо выходит из буквы,
        # опускается к строке и идёт к следующей почти горизонтально, мягко
        # поднимаясь только у самого её входа.  Поэтому все точки связки
        # держим в узкой полосе над линией и категорически не пускаем ниже
        # обоих концов (раньше нырок рисовал петлю внутри «о» и «а»).
        # Связка в прописях — короткий ПОДЪЁМ от выхода буквы к входу
        # следующей.  Она никогда не ложится на строку и не тянется по ней
        # (это читалось как подчёркивание).  Поэтому её коридор — от чуть
        # выше линии до чуть выше верхнего из двух концов.
        # Связка идёт ОТ выхода буквы К входу следующей и не делает провалов:
        # её коридор отсчитывается от самих концов, а не от строки.  Провал
        # под строку рисовал петлю внутри «о», а плоская линия по строке
        # читалась как подчёркивание.
        y_lo_end = min(exit_p[1], entry_p[1])
        y_hi_end = max(exit_p[1], entry_p[1])
        lim = y_hi_end + 0.10 * xh
        # НЕ ниже самого низкого из концов: провал связки рисовал «зуб»
        # между буквами (виден на стыке «и→в»).
        floor = y_lo_end
        # Связка-ПОДЪЁМ: выход низко (у строки), вход высоко («з»→«и»,
        # «з»→«п», «з»→«т»).  Прямая от выхода к входу режет соседнюю букву
        # длинной диагональю, поэтому перо сначала идёт по линии до левого
        # края следующей буквы и только там круто поднимается в её вход.
        # Порог считаем по РАЗМАХУ подъёма, а не по доле xh: у строчных
        # букв выход у самой линии, вход под куполом — это всегда подъём.
        # ВНИМАНИЕ: y растёт ВНИЗ.  Подъём к входу следующей буквы — это
        # entry_p[1] < exit_p[1], то есть entry_y - exit_y отрицательно.
        rise = exit_p[1] - entry_p[1]
        # Ветка подъёма нужна только когда зазор широкий: на короткой
        # дистанции она успевает нырнуть и вынырнуть — получался крюк.
        if rise > 0.35 * xh and dx > 0.55 * xh:
            tx = exit_p[0] + max(0.26 * xh, 0.66 * dx)
            # Точка поворота — в ЗАЗОРЕ перед следующей буквой, чуть выше
            # строки.  y растёт ВНИЗ, поэтому «ниже» = больше.
            bx = base_y if base_y is not None else exit_p[1] + 0.55 * xh
            # поворот — В ЗАЗОРЕ, ЛЕВЕЕ левого края следующей буквы:
            # подъём идёт вдоль её левой ножки, не задевая её
            ty = bx - 0.10 * xh
            tx = exit_p[0] + 0.62 * dx
            # перо спускается от выхода к линии и идёт по ней до зазора
            pts = hermite(exit_p, (0.20 * xh, 0.60 * xh), (tx, ty),
                          (0.32 * xh, 0.02 * xh), samples=14)
            # затем короткий крутой подъём в вход следующей буквы
            d2 = max(0.16 * xh, math.hypot(entry_p[0] - tx, entry_p[1] - ty))
            pts += hermite((tx, ty), (0.10 * xh, -0.70 * d2),
                           entry_p, (entry_dir[0] * d2 * 1.10,
                                     entry_dir[1] * d2 * 1.10 + sag),
                           samples=14)[1:]
            # коридор: не выше входа (y больше = ниже), не ниже ty+запас
            hi = entry_p[1] + 0.02 * xh           # верхняя граница (наименьший y)
            # нижняя граница — не ниже строки: спуск под линию читался как
            # крюк под буквой
            lo = min(bx - 0.02 * xh, ty + 0.06 * xh)
            pts = [(px, _clamp(py, hi, lo)) for px, py in pts]
            n_pts = len(pts)
            # Коридор уже применён выше; общий клип должен быть максимально
            # широким, иначе он снова прижмёт связку к одной высоте.
            lim = max(exit_p[1], entry_p[1]) + 2.0 * xh
            floor = min(exit_p[1], entry_p[1]) - 0.20 * xh
            arch = 0.0
        else:
            if low_join:
                n = len(pts)
                y0, y1 = exit_p[1], entry_p[1]
                for i, (px, py) in enumerate(pts):
                    f = i / max(1, n - 1)
                    want = y0 + (y1 - y0) * f
                    bow = min(0.30 * xh, 0.22 * dist)
                    if py > want:
                        py = want + min(py - want, bow * 0.12 * math.sin(math.pi * f))
                    pts[i] = (px, py)
            y_lo_end = min(exit_p[1], entry_p[1])
            y_hi_end = max(exit_p[1], entry_p[1])
            lim = y_hi_end + 0.10 * xh
            floor = y_lo_end
            arch = 0.030 * xh
            n_pts = len(pts)
        clamped: List[Point] = []
        for i, (px, py) in enumerate(pts):
            py2 = py if py <= lim else lim
            if py2 < floor:
                py2 = floor
            f = i / max(1, n_pts - 1)
            # Связка к овалу идёт НИЗОМ: она не должна подниматься в тело
            # буквы (арка разрезала овал).  Держим её у линии, а у самого
            # входа плавно поднимаем на высоту входа буквы.
            hump = 0.0
            if round_next:
                # Связка к овалу: короткий плавный подъём от линии к его
                # ВЕРХНЕЙ точке входа.  Она не опускается ниже стартовой
                # точки овала (раньше низкие «провисания» читались как
                # лишние чёрточки под буквами).
                t_in = max(0.0, (f - 0.45) / 0.55)
                hump = -(entry_p[1] - py2) * (t_in ** 1.5)
            clamped.append((px, py2 - arch * math.sin(math.pi * f) - hump))
        pts = clamped
        if dist > 0.5 * xh:
            wn = Noise1D(rng.derive(9), wavelength=max(1.2, dist * 0.9),
                         amplitude=0.005 * xh * (0.4 + v), octaves=1)
            pts = [(x, min(y + wn(i * 0.55), lim))
                   for i, (x, y) in enumerate(pts)]
        return pts

    def _may_join(self, prev: _Placed, inst: _Placed, prev_ch: str) -> bool:
        if prev.exit is None or inst.entry is None:
            return False
        if not (inst.plan.form.join_in and prev.plan.form.join_out):
            return False
        # В прописях после прописной связка ЕСТЬ: правая ножка «П»/«Н»
        # перетекает прямо в первую строчную (см. эталон «Пп», «Нн»).
        # Прописная «Р», «В», «Б», «Т» заканчивают букву внизу — оттуда
        # тоже идёт короткая связка.  Поэтому здесь не запрещаем связку;
        # её длину и форму решает геометрия выхода/входа ниже.
        # digits, Latin and punctuation are written as separate signs: a real
        # hand lifts the pen between them instead of dragging a ligature
        if not (prev_ch.isalpha() and prev_ch.lower() != prev_ch.upper()
                and inst.plan.ch.isalpha() and inst.plan.ch.lower() != inst.plan.ch.upper()):
            return False

        # Повтор одной и той же буквы в прописях пишется как ОТДЕЛЬНЫЙ знак:
        # перо поднимается.  Длинная связка между одинаковыми буквами
        # склеивала повторы в сплошную линию («ааа», «ооо»).
        if inst.plan.ch == prev_ch:
            return False

        dx = inst.entry[0] - prev.exit[0]
        if dx <= 0.02 * self.xh:
            return False
        dy = abs(inst.entry[1] - prev.exit[1])
        if dy > 1.05 * self.xh:
            return False
        return True

    # ==================================================================
    # drawing one letter as a single pen trace
    # ==================================================================
    def _draw_letter(self, out: List[InkPolygon], inst: _Placed, crng: Rng,
                     arc: float, word_x: float, word_len: float,
                     sample_step: float, v: float) -> None:
        form = inst.plan.form
        motor = inst.plan.motor
        transform = inst.transform

        def to_page(p: Point, si: int, t: float) -> Point:
            px, py = transform(p, si, t)
            if arc:
                bow = math.sin(math.pi * (px - word_x) / word_len) * arc
                px += (t - 0.5) * arc * 0.10
                py += bow
            return (px, py)

        if form.outlines:
            # outline forms (font base): one ink contour each
            for oi, cont in enumerate(form.outlines):
                npts = len(cont)
                if npts < 3:
                    continue
                pts_mm = [to_page(p, 0, pi / max(1, npts))
                          for pi, p in enumerate(cont)]
                orng = crng.derive(300 + oi)
                nedge = Noise1D(orng.derive(1),
                                wavelength=max(2.0, npts * 0.16),
                                amplitude=self.pen_w * 0.030, octaves=1)
                cx = sum(x for x, _ in pts_mm) / npts
                cy = sum(y for _, y in pts_mm) / npts
                ring = []
                for pi, (x, y) in enumerate(pts_mm):
                    dx, dy = x - cx, y - cy
                    d = math.hypot(dx, dy) or 1.0
                    r = nedge(pi * 0.9)
                    ring.append((x + dx / d * r, y + dy / d * r))
                out.append(InkPolygon(ring, shade=1.0))
            return

        # stroke forms: chains of strokes the pen draws without lifting.
        # The chain is drawn as *one* ribbon along the joined travel path, which
        # is exactly how a hand moves — and it removes the seams that separate
        # ribbons leave inside «о», «а», «ш».
        chains = form.chains or [[i] for i in range(len(form.strokes))]
        for chain in chains:
            kind = "main"
            for si in chain:
                if form.strokes[si]["k"] != "dot":
                    kind = form.strokes[si]["k"]
                    break
            # dots always stay separate little touches
            if all(form.strokes[si]["k"] == "dot" for si in chain):
                for si in chain:
                    st = form.strokes[si]
                    srng = crng.derive(200 + si)
                    dense = smooth_sample(st["p"], samples_per_seg=8)
                    npts = len(dense)
                    pts_mm = [to_page(p, si, i / max(1, npts - 1))
                              for i, p in enumerate(dense)]
                    base_hw = (self.pen_w * 0.5 * KIND_WIDTH["dot"]
                               * st["w"] * motor.wscale
                               * (1.0 + 0.06 * srng.signed(1.0)))
                    poly = self._ribbon(pts_mm, srng, base_hw=base_hw,
                                        taper_in=False, taper_out=False,
                                        rough_amp=self.pen_w * 0.010,
                                        samples_step=sample_step, kind="dot",
                                        caps=(True, True))
                    if poly:
                        out.append(InkPolygon(poly, shade=1.0))
                continue
            # build one dense travel path through the chain
            poly_segs: List[Tuple[List[Point], str, dict, int]] = []
            last_end: Optional[Point] = None
            for si in chain:
                st = form.strokes[si]
                dense = smooth_sample(st["p"], samples_per_seg=10,
                                      closed=_is_closed(st["p"]))
                npts = len(dense)
                pts_mm = [to_page(p, si, i / max(1, npts - 1))
                          for i, p in enumerate(dense)]
                if len(pts_mm) < 2:
                    continue
                if last_end is not None:
                    # pen travel between two strokes of one chain: a short,
                    # natural continuation (never a jump)
                    gap = math.dist(last_end, pts_mm[0])
                    if gap > 0.08 * self.xh:
                        bridge = _bridge(last_end, pts_mm[0],
                                         pts_mm[min(6, len(pts_mm) - 1)])
                        pts_mm = bridge + pts_mm
                poly_segs.append((pts_mm, st["k"], st, si))
                last_end = pts_mm[-1]
            if not poly_segs:
                continue
            if len(poly_segs) == 1:
                pts_mm, kind, st, si = poly_segs[0]
                srng = crng.derive(200 + si)
                base_hw = (self.pen_w * 0.5 * KIND_WIDTH.get(kind, 1.0)
                           * st["w"] * motor.wscale)
                if kind == "main":
                    base_hw *= 1.0 + 0.040 * (0.4 + v)
                poly = self._ribbon(
                    pts_mm, srng, base_hw=base_hw,
                    taper_in=True, taper_out=True,
                    rough_amp=self.pen_w * (0.008 + 0.006 * v),
                    samples_step=sample_step, kind=kind,
                    downstroke=_is_downstroke(pts_mm), caps=(True, True))
                if poly:
                    out.append(InkPolygon(poly, shade=1.0))
                continue
            # several strokes in one chain: one ribbon, but each stroke keeps
            # its own share of the width profile
            joined: List[Point] = []
            for pts_mm, _, _, _ in poly_segs:
                joined.extend(pts_mm)
            srng = crng.derive(200 + poly_segs[0][3])
            base_hw = (self.pen_w * 0.5 * KIND_WIDTH.get(poly_segs[0][1], 1.0)
                       * max(st["w"] for _, _, st, _ in poly_segs)
                       * motor.wscale)
            if poly_segs[0][1] == "main":
                base_hw *= 1.0 + 0.040 * (0.4 + v)
            poly = self._ribbon(
                joined, srng, base_hw=base_hw,
                taper_in=True, taper_out=True,
                rough_amp=self.pen_w * (0.008 + 0.006 * v),
                samples_step=sample_step, kind=poly_segs[0][1],
                downstroke=_is_downstroke(joined), caps=(True, True))
            if poly:
                out.append(InkPolygon(poly, shade=1.0))

    # ==================================================================
    # per-line writing
    # ==================================================================
    def _write_line(self, line: Line, rng: Rng, sample_step: float) -> List[InkPolygon]:
        s = self.s
        xh = self.xh
        out: List[InkPolygon] = []
        tilt_deg = rng.uniform(0.25, 0.80) * (1 if rng.chance(0.66) else -1)
        drift = LineDrift(rng.derive(21), tilt_deg=tilt_deg,
                          wave_mm=s.line_uneven_mm, span_mm=s.page_w_mm)
        hand = _HandLine(rng.derive(31), s.page_w_mm, self.var)
        line_x0 = line.words[0].x if line.words else 0.0

        def baseline_fn(x_mm: float) -> float:
            return line.y + drift.offset(x_mm, line_x0)

        for wi, word in enumerate(line.words):
            word_rng = rng.derive(100 + wi)
            chars = list(word.text)
            arc = word.arc
            word_len = max(1e-6, word.width)

            # ---- pass 1: plan the whole word (forms, motors, advances) ----
            plans: List[_Plan] = []
            prev_form: Optional[GlyphForm] = None
            prev_ch = ""
            total_adv = 0.0
            for ci, ch in enumerate(chars):
                crng = word_rng.derive(ci * 7 + 1)
                careful = crng.chance(0.030 + 0.03 * self.var)
                position = ("initial" if ci == 0
                            else "final" if ci == len(chars) - 1 else "medial")
                next_ch = chars[ci + 1] if ci + 1 < len(chars) else ""
                form = self._pick_form(crng, ch, prev_ch, prev_form,
                                       next_ch=next_ch, position=position)
                if form is None:
                    plans.append(_Plan(ch=ch, form=None, motor=_Motor(),
                                       advance=0.85 * xh, careful=careful,
                                       position=position))
                    prev_form, prev_ch = None, ch
                    total_adv += 0.85 * xh
                    continue
                motor = self._motor(crng, form, hand, word.x + total_adv,
                                    position, prev_ch, careful)
                adv = (form.fitted_adv() * xh * GlyphLibrary.ADV_SCALE
                       * motor.sx
                       * (1.0 + crng.signed(0.015 + 0.035 * self.var)))
                if prev_ch and prev_ch.isalpha() and ch.isalpha():
                    adv *= 0.985
                adv *= 1.0 + hand.rhythm_at(word.x + total_adv) * 0.6
                if word.squeeze != 1.0:
                    adv *= word.squeeze
                plans.append(_Plan(ch=ch, form=form, motor=motor, advance=adv,
                                   careful=careful, position=position))
                prev_form, prev_ch = form, ch
                total_adv += adv

            # keep every word inside the box the layout reserved for it
            fit = 1.0
            if total_adv > 1e-6:
                fit = _clamp(word.width / total_adv, 0.84, 1.10)

            # ---- pass 2: place, join and render --------------------------
            pen_x = word.x
            prev: Optional[_Placed] = None
            prev_ch = ""
            for ci, plan in enumerate(plans):
                crng = word_rng.derive(ci * 7 + 1)
                ch = plan.ch
                if plan.form is None:
                    import logging
                    logging.getLogger("handwriter").warning(
                        "нет глифа для символа %r (U+%04X)", ch, ord(ch))
                    bx, by = pen_x, baseline_fn(pen_x)
                    hw, hh = 0.32 * xh, 0.46 * xh
                    box = [(bx - hw, by - hh * 0.15), (bx + hw, by - hh * 0.15),
                           (bx + hw, by + hh), (bx - hw, by + hh),
                           (bx - hw, by - hh * 0.15)]
                    poly = self._ribbon(
                        box, crng.derive(9), base_hw=self.pen_w * 0.5,
                        taper_in=True, taper_out=True, pressure=1.0,
                        rough_amp=self.pen_w * 0.04, samples_step=sample_step)
                    if poly:
                        out.append(InkPolygon(poly, shade=0.92))
                    pen_x += plan.advance * fit
                    prev = None
                    prev_ch = ch
                    continue

                inst = self._place(crng, plan, pen_x, baseline_fn)
                inst.advance = plan.advance * fit

                # connector from the previous letter
                if prev is not None and self._may_join(prev, inst, prev_ch):
                    p_connect = 0.96 - 0.06 * self.var
                    dy = abs(inst.entry[1] - prev.exit[1])
                    if dy > 0.50 * xh:
                        p_connect -= 0.18
                    if dy > 0.80 * xh:
                        p_connect -= 0.25
                    if crng.chance(p_connect):
                        next_up = inst.plan.form.entry_dir is not None and \
                            inst.plan.form.entry_dir[1] < -0.3
                        cpts = self._connector(prev.exit, prev.exit_dir,
                                               inst.entry, inst.entry_dir,
                                               crng.derive(ci),
                                               next_up=next_up,
                                               base_y=baseline_fn(
                                                   0.5 * (prev.exit[0] +
                                                          inst.entry[0])),
                                               round_next=(
                                                   inst.plan.ch in
                                                   "оасебдзъьОАСЕБДЗЪЬ"))
                        if len(cpts) >= 2:
                            poly = self._ribbon(
                                cpts, crng.derive(50 + ci),
                                base_hw=self.pen_w * 0.5 * 0.70,
                                taper_in=False, taper_out=False,
                                pressure=1.0, rough_amp=self.pen_w * 0.018,
                                samples_step=sample_step, kind="thin",
                                caps=(True, True))
                            if poly:
                                out.append(InkPolygon(poly, shade=0.94))

                self._draw_letter(out, inst, crng, arc, word.x, word_len,
                                  sample_step, self.var)
                pen_x += inst.advance
                prev = inst
                prev_ch = ch
        return out

    # ==================================================================
    # public API
    # ==================================================================
    def render_pages(self, layout: LayoutResult, sample_step_mm: float = 0.16,
                     progress=None) -> List[PageInk]:
        rng = Rng(self.seed)
        # fresh writer memory for every page set (determinism even on reuse)
        self._last_motor.clear()
        self._last_pair.clear()
        # distribute the seed over the page/line streams so that pages and
        # lines of one run are related but not identical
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


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
GLYPH_METRICS: Dict[str, Tuple[float, float, float, float]] = {}


def _glyph_metrics(form: GlyphForm) -> Tuple[float, float, float, float]:
    """(x_min, x_max, y_min, y_max) of the *transformed* ink of a form."""
    key = f"{form.char}#{id(form)}"
    m = GLYPH_METRICS.get(key)
    if m is None and form.points:
        m = (form.x_min, form.x_max, form.y_min, form.y_max)
        GLYPH_METRICS[key] = m
    return m or (0.0, form.adv, 0.0, 1.0)


def _signature_distance(a: _Motor, b: _Motor) -> float:
    return sum(abs(p - q) for p, q in zip(a.signature(), b.signature()))


def _is_closed(path: List[Point], tol: float = 0.06) -> bool:
    return len(path) > 3 and math.dist(path[0], path[-1]) < tol


def _bridge(p0: Point, p1: Point, target: Point) -> List[Point]:
    """Short in-air pen travel between two strokes of one chain."""
    mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
    d = _norm((target[0] - p0[0], target[1] - p0[1]))
    bend = math.dist(p0, p1) * 0.12
    mid = (mid[0] - d[1] * bend, mid[1] + d[0] * bend)
    out = []
    for i in range(1, 5):
        t = i / 5.0
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * mid[0] + t * t * p1[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * mid[1] + t * t * p1[1]
        out.append((x, y))
    return out


def _is_downstroke(pts: List[Point]) -> bool:
    """True if the ink mostly travels downward (page Y) in this stroke."""
    if len(pts) < 2:
        return False
    dy = pts[-1][1] - pts[0][1]
    dx = pts[-1][0] - pts[0][0]
    return dy > 0.0 and abs(dy) >= abs(dx) * 0.6
