"""Deterministic post-processing of the shipped glyph library.

The stored library (`assets/glyphs/pen_real.json`) is a hand-authored set of pen
trajectories.  A few letters carry structural artifacts that cannot be fixed by
parameter variation and that read as "computer artifacts" on the page:

* «р»: the bowl and the descender overlap the stem as separate sticks, and the
  stored exit sits *inside* the bowl, so the connector starts in the middle of
  the letter.  Rebuilt as stem + closed bowl + descender tail.
* «ф»: the bowls are stored as "flag" strokes floating above the baseline and
  the stem breaks mid-air.  Rebuilt as a long stem through the line, two bowls
  closed on the stem, and an exit tail.
* «т»: the trace has three humps and an odd wave.  Rebuilt as the school "m"
  with two humps and the small flag above.
* «ш»/«щ»: three pillars in one trace with a real exit to the right.
* «а»: the bowl starts with a free spur above the stick.  The spur is snapped
  onto the stick so the letter reads as one closed bowl + stick.

Rebuilds follow the letter canon (baseline y = 0, x-height y = 1), are pure and
deterministic, and run at load time.  Letters that are not listed are used
exactly as stored.
"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

Point = Tuple[float, float]
Stroke = dict


def _pt(v) -> Point:
    return (float(v[0]), float(v[1]))


def _path(stroke: dict) -> List[Point]:
    return [_pt(p) for p in stroke["p"]]


def _resample(pts: List[Point], step: float = 0.035) -> List[Point]:
    if len(pts) < 2:
        return list(pts)
    out = [pts[0]]
    for i in range(1, len(pts)):
        x0, y0 = out[-1]
        x1, y1 = pts[i]
        seg = math.hypot(x1 - x0, y1 - y0)
        k = max(1, int(seg / step))
        for j in range(1, k + 1):
            t = j / k
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return out


def _smooth(path: List[Point], passes: int = 3) -> List[Point]:
    """Chaikin smoothing that keeps the end points fixed."""
    core = list(path)
    for _ in range(passes):
        if len(core) < 4:
            break
        new = [core[0]]
        for i in range(len(core) - 1):
            p, q = core[i], core[i + 1]
            new.append((0.75 * p[0] + 0.25 * q[0], 0.75 * p[1] + 0.25 * q[1]))
            new.append((0.25 * p[0] + 0.75 * q[0], 0.25 * p[1] + 0.75 * q[1]))
        new.append(core[-1])
        core = new
    return core


def _make(points: List[Point], kind: str, weight: float) -> Stroke:
    pts = _resample(_smooth(_resample(points), passes=3), step=0.030)
    clean: List[Point] = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, clean[-1]) > 1e-4:
            clean.append(p)
    return {"k": kind, "w": weight,
            "p": [[round(x, 4), round(y, 4)] for x, y in clean]}


def _main_strokes(strokes: List[Stroke]) -> List[Stroke]:
    return [s for s in strokes if s["k"] == "main"]


def _close_bow(bowl: List[Point], k: float = 0.30,
               toward: Optional[Point] = None) -> List[Point]:
    """Finish a round letter the way a hand does: bow up and over the oval,
    then come back so the letter joins the next one from its lower right."""
    if len(bowl) < 6:
        return bowl
    xs = [p[0] for p in bowl]
    ys = [p[1] for p in bowl]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    h = y1 - y0
    end = bowl[-1]
    right = x1 - x0
    # start the bow from the bowl's top-right shoulder, not from mid-air
    top_right = min(bowl, key=lambda p: (  # closest to the upper-right corner
        (p[0] - (x0 + right * 0.70)) ** 2 * 1.0
        + (p[1] - (y0 + h * 0.86)) ** 2 * 1.0))
    idx = bowl.index(top_right)
    tail = bowl[idx:]
    start = tail[0]
    # small overshoot to the right, then the joining stroke down to the right
    peak_x = (toward[0] if toward is not None else end[0]) + right * 0.06
    bow = [
        (start[0] + right * 0.10, y1 + h * 0.10),
        (start[0] + right * k, y1 + h * 0.14),
        (peak_x, end[1] + h * 0.62),
        (peak_x - right * 0.02, end[1] + h * 0.28),
    ]
    return bowl + bow


def _chain_at_end(points: List[Point], target: Point,
                  tol: float = 0.14) -> Optional[List[Point]]:
    """Re-orient a stroke so the pen enter it at `target` and lift at its end."""
    if len(points) < 3:
        return None
    best = None
    for i, p in enumerate(points):
        d = math.dist(p, target)
        if d < tol and (best is None or d < best[0]):
            best = (d, i)
    if best is None:
        return None
    i = best[1]
    if i == 0:
        return points
    if i >= len(points) - 2:
        return list(reversed(points))
    return points[i:]


def _trace_length(pts: List[Point]) -> float:
    return sum(math.dist(pts[i - 1], pts[i]) for i in range(1, len(pts)))





def _join_tail(strokes: List[Stroke]) -> Optional[List[Stroke]]:
    """Bring the pen-up stroke down to the join seam.

    A hand leaves «н», «и», «п», «к» … by running the last stroke down to the
    baseline and only then rising into the next letter.  When a stored form
    hands the pen over while it is still high above the baseline, the connector
    starts in mid-air and the join looks bitten.  Here the tail is continued
    along its own final direction down to the seam (just above the baseline).
    Descender letters and dots are left untouched.
    """
    travel = [i for i, st in enumerate(strokes) if st["k"] == "main"]
    if not travel:
        return None
    idx = travel[-1]
    st = strokes[idx]
    pts = _path(st)
    if len(pts) < 6:
        return None
    y_end = pts[-1][1]
    y_min = min(p[1] for p in pts)
    if y_min < -0.03:          # descender letter: it already ends under the line
        return None
    if y_end <= 0.10 or y_end < y_min + 0.12:
        return None
    # final direction of the trace
    a, b = pts[-4], pts[-1]
    d = (b[0] - a[0], b[1] - a[1])
    n = math.hypot(*d) or 1.0
    dx, dy = d[0] / n, d[1] / n
    if dy > -0.1:
        # the stroke does not travel downwards at all: bend it softly instead
        dy = -0.55
        n2 = math.hypot(dx, dy) or 1.0
        dx, dy = dx / n2, dy / n2
    # walk from the current end down to the seam, easing into the vertical
    seam = 0.05
    tail: List[Point] = []
    steps = 10
    x, y = b
    sx = max(0.05, min(0.18, abs(dx) * 0.5 + 0.05))
    for i in range(1, steps + 1):
        t = i / steps
        y2 = y + (seam - y) * t
        x2 = x + sx * (t ** 0.8)
        tail.append((x2, y2))
    new = {"k": st["k"], "w": st["w"],
           "p": [[round(px, 4), round(py, 4)] for px, py in pts + tail]}
    out = list(strokes)
    out[idx] = new
    return out


# ---------------------------------------------------------------------------
# «р» / «Р»
# ---------------------------------------------------------------------------
def _fix_er(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«р» / «Р»: one continuous school-cursive trace.

    Lowercase: the pen arrives at the baseline, runs *up* the stem to the
    ascender, retraces down (a real hand does not lift here), rounds the bowl
    on the waistline and finally drops into the descender loop that comes back
    to the line and releases to the right.  That is why «р» can be joined from
    the previous letter at the line instead of being climbed onto from above.
    """
    mains = _main_strokes(strokes)
    if not mains:
        return None
    pts = [p for s_ in mains for p in _path(s_)]
    x0 = min(p[0] for p in pts)
    top = 1.34 if not upper else 1.42
    bottom = 0.03
    b_top = 1.00 if not upper else 1.30
    b_bot = 0.04 if not upper else 0.60
    bw = 0.58 if not upper else 0.54
    n = 48

    def arc(cx: float, cy: float, rx: float, ry: float,
            a_from: float, a_to: float, steps: int = n) -> List[Point]:
        out_: List[Point] = []
        for i in range(steps + 1):
            a = math.radians(a_from + (a_to - a_from) * (i / steps))
            out_.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
        return out_

    cy = 0.5 * (b_top + b_bot)
    ry = 0.5 * (b_top - b_bot)
    rx = 0.5 * bw
    cx = x0 + 0.055 + rx
    if upper:
        # capital «Р»: a stem from the cap top down to the line, then the belly
        # on the right, closed back onto the stem, and the leg along the line
        path: List[Point] = [
            (x0 + 0.048, top), (x0 + 0.040, top - 0.22),
            (x0 + 0.034, 0.86), (x0 + 0.032, 0.62),
            (x0 + 0.034, 0.38), (x0 + 0.040, 0.16),
            (x0 + 0.062, b_bot - 0.02),
        ]
        path += arc(cx, cy, rx, ry, 196.0, -30.0, 42)
        path += [(x0 + 0.060, b_bot + 0.06), (x0 + 0.058, 0.30),
                 (x0 + 0.060, 0.14), (x0 + 0.085, bottom + 0.01),
                 (x0 + 0.160, bottom + 0.02), (x0 + 0.245, 0.055),
                 (x0 + 0.320, 0.135)]
    else:
        # «верхнее соединение»: the pen arrives at the top of the ascender (that
        # is where a hand joins «р»), comes down the stem, then rounds the bowl
        path: List[Point] = [
            (x0 + 0.030, top), (x0 + 0.024, top - 0.16),
            (x0 + 0.020, 0.86), (x0 + 0.024, 0.60),
            (x0 + 0.030, 0.36), (x0 + 0.038, 0.18),
            (x0 + 0.060, b_bot - 0.02),
        ]
        path += arc(cx, cy, rx, ry, 196.0, -28.0, 46)
        path += [(x0 + 0.070, b_top - 0.12), (x0 + 0.052, 0.62),
                 (x0 + 0.045, 0.30), (x0 + 0.050, 0.10),
                 (x0 + 0.085, -0.070)]
        lcx, lcy, lrx, lry = x0 + 0.215, -0.235, 0.172, 0.172
        for i in range(49):
            t = math.radians(112.0 + 276.0 * (i / 48.0))
            path.append((lcx + lrx * math.cos(t), lcy + lry * math.sin(t)))
        path += [(x0 + 0.430, 0.085), (x0 + 0.520, 0.165), (x0 + 0.615, 0.230)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_be(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«б»: bowl on the line, then one continuous stem up into the flag."""
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    pts = [p for s in mains for p in _path(s)]
    x0 = min(p[0] for p in pts)
    top = 1.44 if not upper else 1.52
    bowl_h = 0.70 if not upper else 0.80
    bw = 0.44 if not upper else 0.50
    bottom = 0.03
    n = 96
    cx = x0 + 0.06 + 0.5 * bw
    cy = 0.5 * (bottom + bowl_h)
    rx = 0.5 * bw
    ry = 0.5 * (bowl_h - bottom)
    path: List[Point] = []
    # like «о», the bowl starts (and closes) on its upper-right shoulder, so a
    # join from the previous letter arrives where a hand would put it down
    start = math.radians(40.0)
    for i in range(n + 1):
        a = start + 2 * math.pi * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    # the bowl closes on the shoulder; the pen slides off to the right of it
    # and runs *up* the stem into the flag above the line
    sh = path[-1]
    sx = sh[0] + 0.012
    path += [(sx, sh[1] + 0.10), (sx + 0.005, 0.62),
             (sx + 0.010, 1.02), (sx + 0.012, top - 0.14),
             (sx + 0.014, top), (sx + 0.10, top + 0.005),
             (sx + 0.20, top - 0.055)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_a(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«а»: round bowl closed at the shoulder + stick down on the right."""
    mains = [s for s in strokes if s["k"] == "main"]
    if len(mains) < 2:
        return None
    bowl_src = max(mains, key=lambda s: _trace_length(_path(s)))
    stick = mains[1] if bowl_src is mains[0] else mains[0]
    bp = _path(bowl_src)
    sp = _path(stick)
    if len(bp) < 8 or len(sp) < 3:
        return None
    xs = [q[0] for q in bp]
    ys = [q[1] for q in bp]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    rx = max(0.31, 0.5 * (x1 - x0) * 1.30)
    ry = 0.5 * (y1 - y0)
    start = math.radians(36.0)       # top-right shoulder, page Y down
    n = 84
    path: List[Point] = []
    for i in range(n + 1):
        a = start + 2 * math.pi * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    # the oval closes on the right shoulder; the pen then slides down that same
    # right edge as the stick and runs out into the join stroke at the line
    sh = path[-1]
    sx = sh[0] + 0.015
    path += [(sx, sh[1] + 0.12), (sx + 0.005, 0.55),
             (sx, 0.30), (sx - 0.005, 0.09),
             (sx + 0.04, 0.02), (sx + 0.12, 0.03),
             (sx + 0.21, 0.10)]
    out = [{"k": "main", "w": bowl_src["w"],
            "p": [[round(x, 4), round(y, 4)] for x, y in path]}]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_ge(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«Г» / «г»: one movement — the top bar, then the stem down to the line.

    The stored capital is a hook that stops in mid-air and reads as a Latin «L».
    A capital «Г» is drawn as a single stroke: down-left along the top bar and
    then straight down the stem, ending with the small join at the line.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    pts = [p for s_ in mains for p in _path(s_)]
    x0 = min(p[0] for p in pts)
    top = 1.34 if not upper else 1.40
    if not upper:
        path: List[Point] = [
            (x0 + 0.40, top - 0.02), (x0 + 0.28, top + 0.01),
            (x0 + 0.16, top - 0.04), (x0 + 0.10, top - 0.16),
            (x0 + 0.075, top - 0.34), (x0 + 0.065, 0.52),
            (x0 + 0.070, 0.24), (x0 + 0.075, 0.07),
            (x0 + 0.11, 0.02), (x0 + 0.20, 0.03), (x0 + 0.30, 0.10)]
    else:
        path = [
            (x0 + 0.56, top - 0.03), (x0 + 0.42, top + 0.01),
            (x0 + 0.26, top - 0.02), (x0 + 0.14, top - 0.12),
            (x0 + 0.095, top - 0.30), (x0 + 0.080, 1.02),
            (x0 + 0.075, 0.66), (x0 + 0.075, 0.32),
            (x0 + 0.080, 0.07), (x0 + 0.12, 0.02),
            (x0 + 0.21, 0.03), (x0 + 0.31, 0.10)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_soft(strokes: List[Stroke], ch: str) -> Optional[List[Stroke]]:
    """«ь», «ъ», «ы»: a stem with one round closed bowl, «ы» plus its second stem.

    The stored glyphs draw the bowl as two open hooks that never meet, so the
    letter reads as a squiggle.  Here the bowl is a real loop that starts and
    ends on the stem, the way a hand writes these letters.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    upper = ch in "ЬЪЫ"
    pts = [p for s_ in mains for p in _path(s_)]
    x0 = min(p[0] for p in pts)
    top = 1.36 if upper else 0.98

    def arc(cx: float, cy: float, rx: float, ry: float,
            a0: float, a1: float, steps: int = 34) -> List[Point]:
        out_: List[Point] = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * (i / steps))
            out_.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
        return out_

    bowl_cy = 0.5 * 0.62 if not upper else 0.46
    bowl_ry = 0.30 if not upper else 0.40

    def one(px: float, with_bowl: bool) -> List[Point]:
        p: List[Point] = [(px, top), (px - 0.008, top - 0.22),
                          (px - 0.012, 0.70), (px - 0.012, 0.48),
                          (px - 0.010, 0.24), (px - 0.004, 0.06),
                          (px + 0.020, 0.02)]
        if with_bowl:
            p += arc(px + 0.180, bowl_cy, 0.180, bowl_ry, 190.0, -26.0, 40)
            p += [(px + 0.050, 0.10), (px + 0.130, 0.055), (px + 0.230, 0.05)]
        return p

    if ch in "ыЫ":
        # the bowl part first, then its tail, and only then the free stem on the
        # right with its little lift-off — that is the real order of the pen
        first = one(x0 + 0.030, True)
        sx = first[-1][0] + 0.260
        second = [(sx + 0.030, top), (sx + 0.020, top - 0.22),
                  (sx + 0.014, 0.70), (sx + 0.014, 0.48),
                  (sx + 0.016, 0.24), (sx + 0.022, 0.06),
                  (sx + 0.050, 0.02), (sx + 0.110, 0.03)]
        path = first + second
    elif ch in "ъЪ":
        # «ъ» is «ь» with a short bar on top of the stem
        px = x0 + 0.170
        path = [(px + 0.010, top), (px - 0.060, top - 0.015), (px - 0.130, top - 0.030),
                (px - 0.120, top - 0.075), (px - 0.060, top - 0.085),
                (px - 0.020, top - 0.24), (px - 0.018, 0.70), (px - 0.016, 0.48),
                (px - 0.012, 0.24), (px - 0.004, 0.06), (px + 0.020, 0.02)]
        path += arc(px + 0.180, bowl_cy, 0.180, bowl_ry, 190.0, -26.0, 40)
        path += [(px + 0.050, 0.10), (px + 0.130, 0.055), (px + 0.230, 0.05)]
    else:
        path = one(x0 + 0.030, True)
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_ve(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«в» / «В»: a stem with two round bowls stacked on its right.

    The stored glyph is two open hooks that never close, so the letter reads as
    a Latin «B» or as a squiggle.  A hand writes «в» as one movement: stem down,
    small upper bowl, big lower bowl, both closing on the stem, then the join.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    pts = [p for s_ in mains for p in _path(s_)]
    x0 = min(p[0] for p in pts)
    top = 1.32 if not upper else 1.40
    bottom = 0.03

    def arc(cx: float, cy: float, rx: float, ry: float,
            a0: float, a1: float, steps: int = 34) -> List[Point]:
        out_: List[Point] = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * (i / steps))
            out_.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
        return out_

    # bowls: two round loops on the right of the stem
    if upper:
        up_cy, up_ry, up_rx = 0.98, 0.21, 0.245
        lo_cy, lo_ry, lo_rx = 0.46, 0.30, 0.305
        stem0, stem_mid = x0 + 0.050, (0.60, 1.02, 0.40)
        tail_y = (0.18, 0.055, 0.045)
    else:
        up_cy, up_ry, up_rx = 0.66, 0.20, 0.235
        lo_cy, lo_ry, lo_rx = 0.30, 0.265, 0.275
        stem0, stem_mid = x0 + 0.045, (0.78, 0.56, 0.30)
        tail_y = (0.14, 0.06, 0.045)
    path: List[Point] = [
        (stem0, top), (stem0 - 0.013, top - 0.22),
        (x0 + 0.024, stem_mid[0]), (x0 + 0.022, stem_mid[1]),
        (x0 + 0.028, stem_mid[2]), (x0 + 0.036, 0.10),
        (x0 + 0.055, bottom)]
    # lower bowl first (stem goes down, then rounds the big bowl), then the
    # upper one on the way back — both close on the stem
    path += arc(x0 + 0.02 + lo_rx, lo_cy, lo_rx, lo_ry, 186.0, -24.0, 40)
    path += [(x0 + 0.030, lo_cy + lo_ry + 0.02)]
    path += arc(x0 + 0.02 + up_rx, up_cy, up_rx, up_ry, 196.0, -34.0, 36)
    path += [(x0 + 0.060, up_cy - 0.10), (x0 + 0.090, tail_y[0]),
             (x0 + 0.150, tail_y[1]), (x0 + 0.230, tail_y[2]),
             (x0 + 0.310, tail_y[2] + 0.07)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_de(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«д»: bowl on the line + stick that drops into a rounded descender.

    Two stored strokes are joined into one trace: the pen finishes the bowl,
    comes down the stick, rounds the descender loop under the line and lifts
    off to the right — the way «д» is written by hand.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if len(mains) < 2:
        return None
    bowl_src = max(mains, key=lambda s: _trace_length(_path(s)))
    other = mains[1] if bowl_src is mains[0] else mains[0]
    bp = _path(bowl_src)
    op = _path(other)
    if len(bp) < 8 or len(op) < 4:
        return None
    xs = [q[0] for q in bp]
    ys = [q[1] for q in bp]
    x0, x1 = min(xs), max(xs)
    y1 = 0.96                       # the bowl sits on the waistline
    y0 = 0.03
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    rx = max(0.30, 0.5 * (x1 - x0))
    ry = 0.5 * (y1 - y0)
    n = 84
    path: List[Point] = []
    start = math.radians(34.0)
    for i in range(n + 1):
        a = start + 2 * math.pi * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    sh = path[-1]                     # closes on the upper-right shoulder
    sx = sh[0] + 0.02
    path += [(sx + 0.005, sh[1] + 0.14), (sx, 0.72), (sx - 0.005, 0.40),
             (sx, 0.06), (sx + 0.005, -0.10)]
    # rounded descender: a real arc, not a polygon
    lcx, lcy, lrx, lry = sx + 0.005, -0.30, 0.185, 0.190
    for i in range(41):
        t = math.radians(-96.0 + 250.0 * (i / 40.0))
        path.append((lcx + lrx * math.sin(t), lcy - lry * math.cos(t)))
    path += [(sx + 0.15, 0.02), (sx + 0.24, 0.055), (sx + 0.32, 0.115)]
    out = [{"k": "main", "w": bowl_src["w"],
            "p": [[round(x, 4), round(y, 4)] for x, y in path]}]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_digit(strokes: List[Stroke], ch: str) -> Optional[List[Stroke]]:
    """Handwritten digits, rebuilt as clean single traces.

    The stored digits (3, 4, 5, 6, 7, 8, 9) are cut into unrelated fragments:
    strokes stop in mid-air, some hang half a character under the baseline and
    one even carries a stray horizontal bar.  A hand writes each digit as one
    continuous movement from the line back to the line, so each one is redrawn
    here on a fixed grid (baseline = 0, digit height = 1.0).
    """
    if ch not in "0123456789":
        return None
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    w = mains[0]["w"]

    def arc(cx: float, cy: float, rx: float, ry: float,
            a0: float, a1: float, steps: int = 32) -> List[Point]:
        out_: List[Point] = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * (i / steps))
            out_.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
        return out_

    if ch == "0":
        path = arc(0.30, 0.50, 0.30, 0.50, 24.0, 24.0 + 360.0, 52)
        tail = [(0.45, 0.18), (0.52, 0.28)]
    elif ch == "1":
        path = [(0.02, 0.74), (0.12, 0.86), (0.26, 0.99), (0.30, 0.92),
                (0.28, 0.70), (0.26, 0.44), (0.26, 0.20), (0.24, 0.06),
                (0.16, 0.03), (0.06, 0.04)]
        tail = [(0.06, 0.04), (0.12, 0.05)]
    elif ch == "2":
        path = [(0.03, 0.72), (0.10, 0.88), (0.26, 0.98), (0.44, 0.94),
                (0.54, 0.80), (0.54, 0.62), (0.44, 0.42), (0.28, 0.24),
                (0.10, 0.10), (0.02, 0.04), (0.22, 0.04), (0.46, 0.05),
                (0.62, 0.08)]
        tail = [(0.62, 0.08), (0.68, 0.16)]
    elif ch == "3":
        # two upper humps and one big lower bowl, like the propisi «3»
        path = [(0.05, 0.88), (0.18, 0.98), (0.36, 0.97), (0.48, 0.87),
                (0.48, 0.73), (0.38, 0.62), (0.24, 0.57)]
        path += arc(0.37, 0.32, 0.235, 0.27, 116.0, -156.0, 32)
        path += [(0.13, 0.12), (0.17, 0.04), (0.30, 0.02), (0.40, 0.04)]
        tail = [(0.40, 0.04), (0.50, 0.06)]
    elif ch == "4":
        # down-left diagonal, across the crossbar, then the small foot
        path = [(0.46, 1.00), (0.32, 0.72), (0.16, 0.44), (0.03, 0.24),
                (0.07, 0.22), (0.28, 0.22), (0.50, 0.22), (0.49, 0.08),
                (0.47, 0.02), (0.54, 0.02), (0.60, 0.08)]
        tail = [(0.60, 0.08), (0.62, 0.18)]
    elif ch == "5":
        path = [(0.52, 0.96), (0.30, 0.97), (0.14, 0.97), (0.12, 0.78),
                (0.11, 0.60), (0.14, 0.56)]
        path += arc(0.30, 0.34, 0.22, 0.24, -78.0, 200.0, 34)
        path += [(0.16, 0.08), (0.22, 0.03), (0.34, 0.03)]
        tail = [(0.34, 0.03), (0.44, 0.09)]
    elif ch == "6":
        path = [(0.48, 0.96), (0.32, 0.99), (0.18, 0.90), (0.10, 0.70),
                (0.08, 0.46), (0.12, 0.22), (0.22, 0.07), (0.36, 0.03),
                (0.50, 0.10), (0.56, 0.26), (0.52, 0.44), (0.38, 0.53),
                (0.22, 0.50), (0.12, 0.38)]
        tail = [(0.12, 0.38), (0.10, 0.28)]
    elif ch == "7":
        path = [(0.04, 0.92), (0.16, 0.97), (0.36, 0.96), (0.50, 0.92),
                (0.50, 0.74), (0.44, 0.50), (0.36, 0.26), (0.28, 0.08),
                (0.26, 0.03)]
        tail = [(0.26, 0.03), (0.33, 0.08)]
    elif ch == "8":
        path = arc(0.30, 0.76, 0.17, 0.21, 150.0, 150.0 + 360.0, 40)
        path += [(0.30, 0.55)]
        path += arc(0.30, 0.29, 0.22, 0.26, 176.0, 176.0 + 360.0, 44)
        path += [(0.30, 0.55)]
        tail = [(0.40, 0.10), (0.48, 0.16)]
    else:  # "9"
        # round head, then one continuous stroke down and round to the left
        path = [(0.22, 0.97), (0.36, 0.91), (0.47, 0.76), (0.49, 0.60),
                (0.42, 0.45), (0.28, 0.40), (0.15, 0.47), (0.11, 0.61),
                (0.16, 0.75), (0.28, 0.81)]
        path += [(0.44, 0.74), (0.48, 0.52), (0.49, 0.26), (0.47, 0.08),
                 (0.40, 0.02), (0.30, 0.03)]
        tail = [(0.30, 0.03), (0.22, 0.08)]
    full = path + tail
    out = [{"k": "main", "w": w,
            "p": [[round(x, 4), round(y, 4)] for x, y in full]}]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_ef(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«ф» / «Ф»: stem + two round bowls on the waistline, one pen trace.

    The school cursive writes «ф» as a long vertical stem with an oval on each
    side, both sitting on the line.  The stored glyph had the bowls stamped as
    flat flags; here they are real ellipse arcs, so the letter stops looking
    like an «X».
    """
    mains = _main_strokes(strokes)
    if not mains:
        return None
    pts = [p for p in _path(mains[0])]
    x = sum(p[0] for p in pts) / len(pts)
    top = 1.40 if not upper else 1.52
    bot = -0.26 if not upper else -0.20
    lh = 0.58 if not upper else 0.66          # bowl height on the waistline
    rx_o = 0.235 if not upper else 0.27
    rx_l = 0.200 if not upper else 0.23

    def arc(cx: float, cy: float, rx: float, ry: float,
            a_from: float, a_to: float, steps: int) -> List[Point]:
        out_: List[Point] = []
        for i in range(steps + 1):
            a = math.radians(a_from + (a_to - a_from) * (i / steps))
            out_.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
        return out_

    cy = 0.5 * lh
    ry = 0.5 * lh
    # The pen comes down the stem, rises a little to the crossing point and then
    # writes each bowl as a *closed* loop that starts and ends on the stem, so
    # the curve never leaves a notch: right bowl (up over the top, down the right
    # side, back under to the stem), then left bowl the same way round.
    path: List[Point] = [
        (x + 0.020, top), (x + 0.008, top - 0.30), (x, 0.52),
        (x - 0.004, 0.16), (x, bot),
        (x + 0.008, bot + 0.10),
    ]
    # both bowls are full closed loops that begin and end on the stem at the
    # same crossing point, so the pen never makes a dead-end stroke there
    path += arc(x + rx_o, cy, rx_o, ry, -90.0, 270.0, 48)
    path += arc(x - rx_l, cy, rx_l, ry, 90.0, 450.0, 48)
    path += [(x + 0.02, cy - 0.05), (x + 0.06, 0.22), (x + 0.12, 0.10),
             (x + 0.20, 0.07), (x + 0.28, 0.14)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_be(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«б»: bowl on the line, then one continuous stem up into the flag."""
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    pts = [p for s in mains for p in _path(s)]
    x0 = min(p[0] for p in pts)
    top = 1.44 if not upper else 1.52
    bowl_h = 0.70 if not upper else 0.80
    bw = 0.44 if not upper else 0.50
    bottom = 0.03
    n = 96
    cx = x0 + 0.06 + 0.5 * bw
    cy = 0.5 * (bottom + bowl_h)
    rx = 0.5 * bw
    ry = 0.5 * (bowl_h - bottom)
    path: List[Point] = []
    # like «о», the bowl starts (and closes) on its upper-right shoulder, so a
    # join from the previous letter arrives where a hand would put it down
    start = math.radians(40.0)
    for i in range(n + 1):
        a = start + 2 * math.pi * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    # the bowl closes on the shoulder; the pen slides off to the right of it
    # and runs *up* the stem into the flag above the line
    sh = path[-1]
    sx = sh[0] + 0.012
    path += [(sx, sh[1] + 0.10), (sx + 0.005, 0.62),
             (sx + 0.010, 1.02), (sx + 0.012, top - 0.14),
             (sx + 0.014, top), (sx + 0.10, top + 0.005),
             (sx + 0.20, top - 0.055)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_a(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«а»: round bowl closed at the shoulder + stick down on the right."""
    mains = [s for s in strokes if s["k"] == "main"]
    if len(mains) < 2:
        return None
    bowl_src = max(mains, key=lambda s: _trace_length(_path(s)))
    stick = mains[1] if bowl_src is mains[0] else mains[0]
    bp = _path(bowl_src)
    sp = _path(stick)
    if len(bp) < 8 or len(sp) < 3:
        return None
    xs = [q[0] for q in bp]
    ys = [q[1] for q in bp]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    rx = max(0.31, 0.5 * (x1 - x0) * 1.30)
    ry = 0.5 * (y1 - y0)
    start = math.radians(36.0)       # top-right shoulder, page Y down
    n = 84
    path: List[Point] = []
    for i in range(n + 1):
        a = start + 2 * math.pi * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    # the oval closes on the right shoulder; the pen then slides down that same
    # right edge as the stick and runs out into the join stroke at the line
    sh = path[-1]
    sx = sh[0] + 0.015
    path += [(sx, sh[1] + 0.12), (sx + 0.005, 0.55),
             (sx, 0.30), (sx - 0.005, 0.09),
             (sx + 0.04, 0.02), (sx + 0.12, 0.03),
             (sx + 0.21, 0.10)]
    out = [{"k": "main", "w": bowl_src["w"],
            "p": [[round(x, 4), round(y, 4)] for x, y in path]}]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_de(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«д»: bowl on the line + stick that drops into a rounded descender.

    Two stored strokes are joined into one trace: the pen finishes the bowl,
    comes down the stick, rounds the descender loop under the line and lifts
    off to the right — the way «д» is written by hand.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if len(mains) < 2:
        return None
    bowl_src = max(mains, key=lambda s: _trace_length(_path(s)))
    other = mains[1] if bowl_src is mains[0] else mains[0]
    bp = _path(bowl_src)
    op = _path(other)
    if len(bp) < 8 or len(op) < 4:
        return None
    xs = [q[0] for q in bp]
    ys = [q[1] for q in bp]
    x0, x1 = min(xs), max(xs)
    y1 = 0.96                       # the bowl sits on the waistline
    y0 = 0.03
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    rx = max(0.30, 0.5 * (x1 - x0))
    ry = 0.5 * (y1 - y0)
    n = 84
    path: List[Point] = []
    start = math.radians(34.0)
    for i in range(n + 1):
        a = start + 2 * math.pi * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    sh = path[-1]                     # closes on the upper-right shoulder
    sx = sh[0] + 0.02
    path += [(sx + 0.005, sh[1] + 0.14), (sx, 0.72), (sx - 0.005, 0.40),
             (sx, 0.06), (sx + 0.005, -0.10)]
    # rounded descender: a real arc, not a polygon
    lcx, lcy, lrx, lry = sx + 0.005, -0.30, 0.185, 0.190
    for i in range(41):
        t = math.radians(-96.0 + 250.0 * (i / 40.0))
        path.append((lcx + lrx * math.sin(t), lcy - lry * math.cos(t)))
    path += [(sx + 0.15, 0.02), (sx + 0.24, 0.055), (sx + 0.32, 0.115)]
    out = [{"k": "main", "w": bowl_src["w"],
            "p": [[round(x, 4), round(y, 4)] for x, y in path]}]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_digit(strokes: List[Stroke], ch: str) -> Optional[List[Stroke]]:
    """Handwritten digits, rebuilt as clean single traces.

    The stored digits (3, 4, 5, 6, 7, 8, 9) are cut into unrelated fragments:
    strokes stop in mid-air, some hang half a character under the baseline and
    one even carries a stray horizontal bar.  A hand writes each digit as one
    continuous movement from the line back to the line, so each one is redrawn
    here on a fixed grid (baseline = 0, digit height = 1.0).
    """
    if ch not in "0123456789":
        return None
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    w = mains[0]["w"]

    def arc(cx: float, cy: float, rx: float, ry: float,
            a0: float, a1: float, steps: int = 32) -> List[Point]:
        out_: List[Point] = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * (i / steps))
            out_.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
        return out_

    if ch == "0":
        path = arc(0.30, 0.50, 0.30, 0.50, 24.0, 24.0 + 360.0, 52)
        tail = [(0.45, 0.18), (0.52, 0.28)]
    elif ch == "1":
        path = [(0.02, 0.74), (0.12, 0.86), (0.26, 0.99), (0.30, 0.92),
                (0.28, 0.70), (0.26, 0.44), (0.26, 0.20), (0.24, 0.06),
                (0.16, 0.03), (0.06, 0.04)]
        tail = [(0.06, 0.04), (0.12, 0.05)]
    elif ch == "2":
        path = [(0.03, 0.72), (0.10, 0.88), (0.26, 0.98), (0.44, 0.94),
                (0.54, 0.80), (0.54, 0.62), (0.44, 0.42), (0.28, 0.24),
                (0.10, 0.10), (0.02, 0.04), (0.22, 0.04), (0.46, 0.05),
                (0.62, 0.08)]
        tail = [(0.62, 0.08), (0.68, 0.16)]
    elif ch == "3":
        # two upper humps and one big lower bowl, like the propisi «3»
        path = [(0.05, 0.88), (0.18, 0.98), (0.36, 0.97), (0.48, 0.87),
                (0.48, 0.73), (0.38, 0.62), (0.24, 0.57)]
        path += arc(0.37, 0.32, 0.235, 0.27, 116.0, -156.0, 32)
        path += [(0.13, 0.12), (0.17, 0.04), (0.30, 0.02), (0.40, 0.04)]
        tail = [(0.40, 0.04), (0.50, 0.06)]
    elif ch == "4":
        # down-left diagonal, across the crossbar, then the small foot
        path = [(0.46, 1.00), (0.32, 0.72), (0.16, 0.44), (0.03, 0.24),
                (0.07, 0.22), (0.28, 0.22), (0.50, 0.22), (0.49, 0.08),
                (0.47, 0.02), (0.54, 0.02), (0.60, 0.08)]
        tail = [(0.60, 0.08), (0.62, 0.18)]
    elif ch == "5":
        path = [(0.52, 0.96), (0.30, 0.97), (0.14, 0.97), (0.12, 0.78),
                (0.11, 0.60), (0.14, 0.56)]
        path += arc(0.30, 0.34, 0.22, 0.24, -78.0, 200.0, 34)
        path += [(0.16, 0.08), (0.22, 0.03), (0.34, 0.03)]
        tail = [(0.34, 0.03), (0.44, 0.09)]
    elif ch == "6":
        path = [(0.48, 0.96), (0.32, 0.99), (0.18, 0.90), (0.10, 0.70),
                (0.08, 0.46), (0.12, 0.22), (0.22, 0.07), (0.36, 0.03),
                (0.50, 0.10), (0.56, 0.26), (0.52, 0.44), (0.38, 0.53),
                (0.22, 0.50), (0.12, 0.38)]
        tail = [(0.12, 0.38), (0.10, 0.28)]
    elif ch == "7":
        path = [(0.04, 0.92), (0.16, 0.97), (0.36, 0.96), (0.50, 0.92),
                (0.50, 0.74), (0.44, 0.50), (0.36, 0.26), (0.28, 0.08),
                (0.26, 0.03)]
        tail = [(0.26, 0.03), (0.33, 0.08)]
    elif ch == "8":
        path = arc(0.30, 0.76, 0.17, 0.21, 150.0, 150.0 + 360.0, 40)
        path += [(0.30, 0.55)]
        path += arc(0.30, 0.29, 0.22, 0.26, 176.0, 176.0 + 360.0, 44)
        path += [(0.30, 0.55)]
        tail = [(0.40, 0.10), (0.48, 0.16)]
    else:  # "9"
        # round head, then one continuous stroke down and round to the left
        path = [(0.22, 0.97), (0.36, 0.91), (0.47, 0.76), (0.49, 0.60),
                (0.42, 0.45), (0.28, 0.40), (0.15, 0.47), (0.11, 0.61),
                (0.16, 0.75), (0.28, 0.81)]
        path += [(0.44, 0.74), (0.48, 0.52), (0.49, 0.26), (0.47, 0.08),
                 (0.40, 0.02), (0.30, 0.03)]
        tail = [(0.30, 0.03), (0.22, 0.08)]
    full = path + tail
    out = [{"k": "main", "w": w,
            "p": [[round(x, 4), round(y, 4)] for x, y in full]}]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_ef(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«ф» / «Ф»: stem + two round bowls on the waistline, one pen trace.

    The school cursive writes «ф» as a long vertical stem with an oval on each
    side, both sitting on the line.  The stored glyph had the bowls stamped as
    flat flags; here they are real ellipse arcs, so the letter stops looking
    like an «X».
    """
    mains = _main_strokes(strokes)
    if not mains:
        return None
    pts = [p for p in _path(mains[0])]
    x = sum(p[0] for p in pts) / len(pts)
    top = 1.40 if not upper else 1.52
    bot = -0.26 if not upper else -0.20
    lh = 0.58 if not upper else 0.66          # bowl height on the waistline
    rx_o = 0.235 if not upper else 0.27
    rx_l = 0.200 if not upper else 0.23

    def arc(cx: float, cy: float, rx: float, ry: float,
            a_from: float, a_to: float, steps: int) -> List[Point]:
        out_: List[Point] = []
        for i in range(steps + 1):
            a = math.radians(a_from + (a_to - a_from) * (i / steps))
            out_.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
        return out_

    stem_top_to_bottom: List[Point] = [
        (x + 0.020, top), (x + 0.008, top - 0.30), (x, 0.52),
        (x - 0.004, 0.10), (x, bot),
    ]
    cy = 0.5 * lh
    ry = 0.5 * lh
    # right bowl: from the stem bottom round the right side and back to the top
    right = arc(x + rx_o, cy, rx_o, ry, 194.0, -22.0, 40)
    # left bowl: from the top of the stem round the left side and back down
    left = arc(x - rx_l, cy, rx_l, ry, -168.0, 172.0, 40)
    # The pen comes down the stem into the right bowl, rounds it and comes back
    # to the stem; from there it crosses into the left bowl on the same level
    # (a hand does not climb the stem again) and closes onto the stem.
    path = stem_top_to_bottom + [(x + 0.012, bot + 0.12), (x + 0.02, 0.18)]
    path += right
    path += [(x + 0.005, lh * 0.46), (x - 0.005, lh * 0.50)]
    path += left
    path += [(x + 0.03, 0.22), (x + 0.10, 0.10), (x + 0.18, 0.07),
             (x + 0.26, 0.13)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_chain(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """Two-stroke letters: the second stroke continues the first one.

    In «н», «и», «п», «л», «м», «я», «ч» the pen does not lift between the
    strokes; the stored second stroke starts exactly at the end of the first
    (or at its top).  Re-orienting it so it starts where the first ends turns
    the letter into one continuous trace, and the letter then hands the pen
    over from its real x-height drop instead of from a hook in mid-air.
    """
    main = [s for s in strokes if s["k"] == "main"]
    if len(main) < 2:
        return None
    a = _path(main[0])
    b = _path(main[1])
    if len(a) < 3 or len(b) < 3:
        return None
    chain = _chain_at_end(b, a[-1], tol=0.16)
    if chain is None or _trace_length(chain) < 0.25:
        # the second stroke may start at the *top* of the short stem
        chain = _chain_at_end(b, main[0]["p"][-1], tol=0.16)
    if chain is None or _trace_length(chain) < 0.25:
        return None
    fixed = dict(strokes[0])
    fixed["p"] = [[round(x, 4), round(y, 4)] for x, y in a]
    second = dict(strokes[1])
    second["p"] = [[round(x, 4), round(y, 4)] for x, y in chain]
    out = [fixed, second]
    for s_ in strokes[2:]:
        out.append(s_)
    return out


def _fix_o(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«о»: a true cursive oval that closes at its top-right shoulder.

    The stored oval is too narrow to read as a round letter, closes at the
    bottom left and carries a stamped hook that starts in mid-air.  The oval is
    rebuilt as one open ring whose start point *is* its visual closure at the
    top right (the classic "верхнее соединение" of the Russian cursive
    propisi): the pen either starts there or arrives there from the join, and
    leaves from there into the next letter.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    src = max(mains, key=lambda s: _trace_length(_path(s)))
    pts = _path(src)
    if len(pts) < 8:
        return [src]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    rx = max(0.33, 0.5 * (x1 - x0) * (1.45 if not upper else 1.25))
    ry = 0.5 * (y1 - y0)
    n = 96
    start = math.radians(40.0)          # closure on the upper-right shoulder
    path: List[Point] = []
    for i in range(n + 1):
        frac = i / n
        a = start + 2 * math.pi * frac      # one full turn
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    # the oval must close *and* hand the pen to the join: after closing at the
    # shoulder the stroke continues a little to the right, so the join leaves
    # from there instead of from the middle of the letter
    sh = path[-1]
    for i in range(1, 9):
        t = i / 8.0
        path.append((sh[0] + rx * 0.20 * t, sh[1] + ry * 0.16 * t * t))
    fixed = {"k": "main", "w": src["w"],
             "p": [[round(x, 4), round(y, 4)] for x, y in path]}
    out = [fixed]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


_REBUILD = {
    "р": ("er", False), "Р": ("er", True),
    "ф": ("ef", False), "Ф": ("ef", True),
    "т": ("te", False), "Т": ("te", True),
    "ш": ("sha", False, False), "Ш": ("sha", True, False),
    "щ": ("sha", False, True), "Щ": ("sha", True, True),
    "о": ("o", False), "О": ("o", True),
    "б": ("be", False), "Б": ("be", True),
    "а": ("a", False), "А": ("a", True),
    "д": ("de", False), "Д": ("de", True),
    "в": ("ve", False), "В": ("ve", True),
    "ь": ("soft", "ь"), "ъ": ("soft", "ъ"),
    "г": ("ge", False), "Г": ("ge", True),
    "ы": ("soft", "ы"), "Ы": ("soft", "Ы"),
    **{d: ("digit", d) for d in "0123456789"},
    # two-stroke letters whose traveller stroke starts where the first ends:
    # the pen does not lift inside them, so the second stroke is the drop of
    # the pen into the connector (and the letter joins from its right side
    # instead of from a hook drawn in mid-air)
    "н": ("chain", 0), "Н": ("chain", 0),
    "п": ("chain", 0), "П": ("chain", 0),
    "и": ("chain", 0), "И": ("chain", 0),
    "й": ("chain", 0), "Й": ("chain", 0),
    "ц": ("chain", 0), "Ц": ("chain", 0),
    "ч": ("chain", 0), "Ч": ("chain", 0),
}


def join_tail(strokes: List[Stroke]) -> Optional[List[Stroke]]:
    """Public wrapper used by the glyph loader."""
    return _join_tail(strokes)


def rebuild_char(char: str, strokes: List[Stroke]) -> Optional[List[Stroke]]:
    spec = _REBUILD.get(char)
    if spec is None:
        return None
    kind = spec[0]
    if kind == "er":
        return _fix_er(strokes, spec[1])
    if kind == "ef":
        return _fix_ef(strokes, spec[1])
    if kind == "te":
        return _fix_te(strokes, spec[1])
    if kind == "sha":
        return _fix_sha(strokes, spec[1], spec[2])
    if kind == "o":
        return _fix_o(strokes, spec[1])
    if kind == "be":
        return _fix_be(strokes, spec[1])
    if kind == "a":
        return _fix_a(strokes, spec[1])
    if kind == "de":
        return _fix_de(strokes, spec[1])
    if kind == "ve":
        return _fix_ve(strokes, spec[1])
    if kind == "soft":
        return _fix_soft(strokes, spec[1])
    if kind == "ge":
        return _fix_ge(strokes, spec[1])
    if kind == "digit":
        return _fix_digit(strokes, spec[1])
    if kind == "chain":
        return _fix_chain(strokes, spec[1])
    return None
