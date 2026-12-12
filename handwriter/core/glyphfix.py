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
    """«р» / «Р» по прописям: мачта с петлёй сверху + круглая чаша справа.

    Траектория пера у строчной «р» (снизу вверх, как в прописях):
      1) вход по линии слева, подъём вверх по мачте;
      2) наверху — маленькая петля: вправо, вниз, влево и обратно на мачту;
      3) спуск по мачте до уровня чаши;
      4) чаша — окружность вправо, замыкается на мачте;
      5) короткий хвостик вниз и выход вправо по строке.
    Заглавная «Р» — то же, но чаша в верхней половине и крупнее.
    """
    if not upper:
        stem_x, top = 0.10, 1.32
        bowl_cy, bowl_ry, bowl_rx = 0.55, 0.255, 0.245
    else:
        stem_x, top = 0.13, 1.36
        bowl_cy, bowl_ry, bowl_rx = 0.98, 0.275, 0.275
    cx = stem_x + bowl_rx + 0.012
    loop_r = 0.082 if not upper else 0.095
    foot = 0.03

    path: List[Point] = [
        # перо ставится у основания мачты и идёт вверх
        (stem_x + 0.016, foot + 0.018), (stem_x + 0.004, foot + 0.085),
        (stem_x, 0.40), (stem_x - 0.002, 0.80),
        (stem_x + 0.004, 1.12), (stem_x + 0.012, top - 0.14),
        (stem_x + 0.048, top + 0.032),
        (stem_x + loop_r + 0.062, top + 0.006),
        (stem_x + loop_r + 0.096, top - 0.125),
        (stem_x + loop_r + 0.058, top - 0.258),
        (stem_x + 0.076, top - 0.276),
        (stem_x + 0.030, top - 0.186),
        (stem_x + 0.022, top - 0.320),
        (stem_x + 0.016, 1.02 if not upper else 1.18),
        (stem_x + 0.012, bowl_cy),
    ]
    n = 48
    for i in range(n + 1):
        a = math.radians(360.0 * (i / n))
        path.append((cx - bowl_rx * math.cos(a), bowl_cy + bowl_ry * math.sin(a)))
    if not upper:
        path += [(stem_x + 0.028, 0.30), (stem_x + 0.038, 0.10),
                 (stem_x + 0.085, foot - 0.012),
                 (stem_x + 0.175, foot + 0.018),
                 (stem_x + 0.265, foot + 0.105)]
    else:
        path += [(stem_x + 0.032, 0.62), (stem_x + 0.042, 0.28),
                 (stem_x + 0.078, 0.035),
                 (stem_x + 0.168, 0.018), (stem_x + 0.258, 0.058),
                 (stem_x + 0.335, 0.132)]
    out = [_make(path, "main", 1.0)]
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
    """«в» / «В» по эталону прописи: верхний завиток + ОДНА нижняя чаша.

    В прописях строчная «в» — это мачта, наверху которой выписан узкий
    завиток-петля (он поднимается выше строки), а ниже, на высоте строки,
    лежит одна круглая чаша справа.  Обе части замыкаются на мачте.
    Вторая чаша превращает букву в латинскую «B», поэтому её нет.
    """
    if not upper:
        stem_x = 0.085
        loop_rx, loop_ry = 0.078, 0.115
        loop_cy = 0.800
        bowl_cy, bowl_r = 0.285, 0.215
    else:
        stem_x = 0.105
        loop_rx, loop_ry = 0.125, 0.205
        loop_cy = 1.015
        bowl_cy, bowl_r = 0.40, 0.325
    foot = 0.03

    def circ(cx: float, cy: float, rx: float, ry: float,
             a0: float, a1: float, n: int = 44) -> List[Point]:
        out: List[Point] = []
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * (i / n))
            out.append((cx - rx * math.cos(a), cy + ry * math.sin(a)))
        return out

    path: List[Point] = [
        # перо ставится чуть правее мачты, плавно приходит на неё и идёт
        # вверх: связка от предыдущей буквы не упирается в ту же точку
        (stem_x + 0.062, foot + 0.018),
        (stem_x + 0.026, foot + 0.062),
        (stem_x + 0.004, foot + 0.150),
        (stem_x, 0.40), (stem_x + 0.002, loop_cy - loop_ry + 0.05),
    ]
    lcx = stem_x + loop_rx * 0.92
    path += circ(lcx, loop_cy, loop_rx, loop_ry, 0.0, 356.0, 40)
    path += [(stem_x + 0.008, loop_cy - loop_ry - 0.045),
             (stem_x + 0.010, bowl_cy + bowl_r * 0.55)]
    bcx = stem_x + bowl_r + 0.004
    path += circ(bcx, bowl_cy, bowl_r, bowl_r, 0.0, 360.0, 46)
    path += [(stem_x + 0.028, 0.098), (stem_x + 0.075, foot + 0.008),
             (stem_x + 0.150, foot + 0.038),
             (stem_x + 0.225, foot + 0.100)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_hook_letter(strokes: List[Stroke], ch: str) -> Optional[List[Stroke]]:
    """«л» / «м» по прописям: входной крючок, затем 1-2 округлых пика.

    В прописях «л» начинается с крючка-засечки по линии (перо идёт вправо,
    чуть поднимается и возвращается вниз-влево), из него — вверх в главную
    петлю, вниз почти вертикальной ножкой к линии, и выход вправо.  «м» —
    то же с двумя пиками.  Пики округлые, не острые зубцы.
    """
    lower = ch.lower()
    if lower not in ("л", "м"):
        return None
    upper = ch.isupper()
    foot = 0.035
    if not upper:
        h = 0.84
        hook_w = 0.145
        peak_gap = 0.470 if lower == "л" else 0.385
        leg_dx = 0.115
        x0 = 0.105
    else:
        h = 1.32
        hook_w = 0.175
        peak_gap = 0.620 if lower == "л" else 0.510
        leg_dx = 0.155
        x0 = 0.135

    def up_arc(x_from: float, x_tip: float, y_from: float, y_tip: float,
               steps: int = 22) -> List[Point]:
        """Округлый пик прописи: склон, скруглённая вершина, склон.

        Ключ — скругление у самой вершины: несколько точек проходят по
        малой дуге, поэтому пик не выглядит остриём-клином.
        """
        out: List[Point] = []
        span = x_tip - x_from
        rise = y_tip - y_from
        for i in range(steps + 1):
            t = i / steps
            # x: почти линейно, чуть замедляясь у вершины
            x = x_from + span * (0.5 - 0.5 * math.cos(math.pi * t))
            # y: синус даёт пологий верх и крутые бока, но сглаженный
            y = y_from + rise * math.sin(math.pi * t * 0.5)
            out.append((x, y))
        # собственная вершина: маленькая дуга вместо одной точки
        top_x, top_y = x_tip, y_tip
        crown = max(0.022, span * 0.10)
        out += [(top_x + crown, top_y - crown * 0.22),
                (top_x + crown * 1.5, top_y - crown * 0.75),
                (top_x + crown * 1.4, top_y - crown * 1.35),
                (top_x + crown * 0.7, top_y - crown * 1.7)]
        return out

    path: List[Point] = [
        # крючок: по линии вправо, подъём и возврат вниз-влево
        (x0 - hook_w, foot + 0.062), (x0 - hook_w * 0.45, foot + 0.026),
        (x0 + 0.010, foot + 0.070), (x0 + 0.058, foot + 0.190),
        (x0 + 0.062, foot + 0.330),
    ]
    for k in range(1 if lower == "л" else 2):
        tip_x = x0 + 0.075 + peak_gap * k
        x_from = path[-1][0]
        y_from = path[-1][1] if k == 0 else foot + 0.24
        path += up_arc(x_from, tip_x, y_from, h)[1:]
        leg_x = tip_x + leg_dx
        path += [(tip_x + leg_dx * 0.40, foot + 0.44),
                 (tip_x + leg_dx * 0.80, foot + 0.16),
                 (leg_x, foot + 0.04)]
    end_x = path[-1][0]
    path += [(end_x + 0.080, foot + 0.065), (end_x + 0.170, foot + 0.145)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_de(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«д» / «Д»: bowl on the line + a stick whose foot swings out to the right.

    In the Russian propisi «д» has no closed loop under the baseline: the stick
    comes down, stops just under the line and the pen swings forward into a
    short open foot.  That foot is what keeps the letter from reading as a
    Latin «g».  The bowl is a real ellipse on the line.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if len(mains) < 2:
        return None
    bowl_src = max(mains, key=lambda s: _trace_length(_path(s)))
    bp = _path(bowl_src)
    if len(bp) < 8:
        return None
    xs = [q[0] for q in bp]
    x0, x1 = min(xs), max(xs)
    if upper:
        # «Д» по эталону: широкая чаша на строке, из неё две ножки вниз и
        # «золотой» перекладина-мостик.  Начинаем с правой ножки, выходим
        # влево по линии, поднимаемся в левую ножку и замыкаем чашу.
        left_x = x0 + 0.10
        right_x = max(x1, x0 + 0.78) - 0.02
        bowl_top = 0.86
        leg = -0.16              # насколько ножки уходят под строку
        # каждая ножка: сверху вниз и крючок вправо
        path = [
            # левая ножка: сверху (от чаши) вниз под строку, крючок влево
            (left_x + 0.070, bowl_top - 0.02), (left_x + 0.020, bowl_top - 0.16),
            (left_x - 0.006, 0.50), (left_x - 0.010, 0.18),
            (left_x - 0.014, leg + 0.050), (left_x - 0.070, leg + 0.010),
            (left_x - 0.125, leg + 0.030),
            # по линии вправо и снова вверх в чашу
            (left_x - 0.060, 0.030), (left_x + 0.045, 0.045),
            (left_x + 0.120, bowl_top - 0.02),
            (left_x + 0.240, bowl_top + 0.055),
            (left_x + 0.360, bowl_top + 0.080),
            (right_x - 0.020, bowl_top + 0.070), (right_x, bowl_top + 0.010),
            # правая ножка вниз под строку и крючок вправо
            (right_x - 0.012, 0.46), (right_x - 0.010, 0.10),
            (right_x - 0.008, leg + 0.045), (right_x + 0.055, leg + 0.005),
            (right_x + 0.125, leg + 0.020),
            # выход вправо по линии
            (right_x + 0.205, 0.075), (right_x + 0.280, 0.150),
        ]
        out = [_make(path, "main", 1.0)]
        for s_ in strokes:
            if s_["k"] == "dot":
                out.append(s_)
        return out
    y1, y0 = 0.96, 0.03
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    # the bowl is a touch narrower than «о» so the open foot stays visible
    rx = max(0.27, 0.5 * (x1 - x0) * 0.86)
    ry = 0.5 * (y1 - y0)
    n = 84
    path: List[Point] = []
    start = math.radians(34.0)
    for i in range(n + 1):
        a = start + 2 * math.pi * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    sh = path[-1]                     # closes on the upper-right shoulder
    sx = sh[0] + 0.02
    # the stick stops just under the line, then the pen swings forward: no deep
    # dip and no closed ring (that is what separates «д» from a Latin «g»)
    path += [(sx + 0.005, sh[1] + 0.14), (sx, 0.72), (sx - 0.004, 0.40),
             (sx - 0.002, 0.16), (sx + 0.010, -0.030)]
    foot = [
        (sx + 0.255, -0.075), (sx + 0.320, -0.090), (sx + 0.385, -0.072),
        (sx + 0.440, -0.020), (sx + 0.485, 0.045), (sx + 0.530, 0.100),
        (sx + 0.600, 0.150),
    ]
    path += foot
    out = [{"k": "main", "w": bowl_src["w"],
            "p": [[round(x, 4), round(y, 4)] for x, y in path]}]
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
    px = [p[0] for p in pts]
    ink_w = max(0.42, max(px) - min(px))
    top = 1.42 if not upper else 1.46
    # «Б» отличается от «В» тем, что нижняя чаша большая и во всю ширину,
    # а верхняя — маленький козырёк у мачты.  Иначе буква читается как «В»/«б».
    bowl_h = 0.70 if not upper else 0.70
    bw = 0.44 if not upper else max(0.72, ink_w * 0.86)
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
    if upper:
        # «Б»: мачта вверх, короткий козырёк вправо, и большая нижняя чаша
        path += [(sx, sh[1] + 0.10), (sx + 0.005, 0.86),
                 (sx + 0.010, 1.16), (sx + 0.012, top - 0.18),
                 (sx + 0.016, top), (sx + 0.14, top + 0.006),
                 (sx + 0.30, top - 0.030), (sx + 0.40, top - 0.105)]
    else:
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
    top = 1.28 if not upper else 1.40
    bot = -0.20 if not upper else -0.16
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


def _fix_i(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«и» / «Й» по прописям: две ножки и округлое дно, один непрерывный след.

    Хранимая «и» разбита на два штриха, и перо «поднимается» на вершине
    между ними: связка от предыдущей буквы упирается в разрыв и рисует
    узел.  В прописях «и» пишется одним движением — вниз по первой ножке,
    округлое дно, вверх по второй, и выход по линии вправо.
    """
    lower = "и" if not upper else "й"
    top = 0.98 if not upper else 1.30
    foot = 0.03
    if not upper:
        x1, x2 = 0.115, 0.395
        leg_w = 0.055
        bowl = 0.075
    else:
        x1, x2 = 0.155, 0.520
        leg_w = 0.070
        bowl = 0.095
    down_top = top - 0.02

    def seg(a: Point, b: Point, n: int = 10) -> List[Point]:
        return [(a[0] + (b[0] - a[0]) * (i / n),
                 a[1] + (b[1] - a[1]) * (i / n)) for i in range(n + 1)]

    # первая ножка: сверху вниз
    path: List[Point] = seg((x1, down_top), (x1 + leg_w * 0.35, foot + 0.02), 12)
    # округлое дно между ножками
    path += [(x1 + leg_w * 1.05, foot - 0.012),
             (x1 + (x2 - x1) * 0.50, foot - 0.030),
             (x2 - leg_w * 0.55, foot + 0.010)]
    # вторая ножка: вверх
    path += seg((x2 - leg_w * 0.30, foot + 0.035), (x2, down_top), 12)
    # выход: вторая ножка мягко разворачивается вправо и ложится на линию
    path += [(x2 + 0.024, 0.66), (x2 + 0.048, 0.36),
             (x2 + 0.082, 0.150), (x2 + 0.140, 0.070),
             (x2 + 0.225, 0.075), (x2 + 0.315, 0.140)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    if upper and lower == "й":
        # breve над «й» — берём то, что уже есть в хранении
        for s_ in strokes:
            if s_["k"] not in ("main", "dot"):
                out.append(s_)
        for s_ in strokes:
            if s_["k"] == "dot":
                out.append(s_)
    return out


def _fix_te(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«т» / «Т» по прописям.

    Строчная «т» — это курсивная «m»: вход снизу, два округлых свода на
    высоте строки, три ножки, и крючок-выход вправо по линии.  Заглавная
    «Т» — перекладина с завитком слева и центральная ножка на линию.
    Ширина обеих берётся из хранимого глифа: из неё же выведен его advance,
    поэтому буква не вылезает в соседа.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    src = max(mains, key=lambda s_: len(s_["p"]))
    px = [p[0] for s_ in mains for p in _path(s_)]
    x_lo, x_hi = min(px), max(px)
    ink_w = max(0.42, x_hi - x_lo)
    foot = 0.05

    def arch(x0: float, x1: float, y_base: float, y_top: float,
             steps: int = 14) -> List[Point]:
        """Один округлый свод: подъём, купол, спуск; никаких острых зубцов."""
        out_: List[Point] = []
        for i in range(steps + 1):
            t = i / steps
            x = x0 + (x1 - x0) * t
            h = math.sin(math.pi * t) ** 0.42
            out_.append((x, y_base + (y_top - y_base) * h))
        return out_

    if not upper:
        # «т» = m: два свода, три ножки; занимает свою же ширину
        h = 0.80
        span = min(0.50, ink_w * 0.68)
        x0 = x_lo + 0.02
        leg = [x0, x0 + span * 0.5, x0 + span]
        path: List[Point] = [(leg[0] - 0.03, foot + 0.10),
                             (leg[0], foot + 0.22)]
        path += arch(leg[0], leg[1], foot + 0.02, h)[1:]
        path.append((leg[1], foot + 0.02))
        path += arch(leg[1], leg[2], foot + 0.02, h)[1:]
        path.append((leg[2], foot + 0.02))
        # выход: крючок вправо вдоль линии
        tail = max(0.10, min(0.22, ink_w * 0.22))
        path += [(leg[2] + tail * 0.4, foot + 0.03),
                 (leg[2] + tail * 0.9, foot + 0.09),
                 (leg[2] + tail * 1.4, foot + 0.15)]
    else:
        # «Т»: завиток слева, перекладина, центральная ножка с крючком
        bar = 1.36
        x_r = x_lo + min(0.80, ink_w * 0.90)
        stem_x = x_lo + 0.46 * (x_r - x_lo)
        path = [
            (x_lo + 0.02, bar - 0.16), (x_lo + 0.05, bar - 0.05),
            (x_lo + 0.12, bar + 0.005), (x_lo + 0.26, bar + 0.028),
            (x_lo + 0.46, bar + 0.038), (x_lo + 0.66, bar + 0.036),
            (x_r - 0.06, bar + 0.020), (x_r, bar - 0.02),
            (x_r - 0.02, bar - 0.10),
            # спуск к центральной ножке (по перекладине назад)
            (stem_x + 0.02, bar - 0.02),
        ]
        path += [(stem_x + 0.004, bar - 0.30), (stem_x, 0.80),
                 (stem_x - 0.004, 0.30), (stem_x, foot + 0.06),
                 (stem_x + 0.045, foot + 0.02),
                 (stem_x + 0.11, foot + 0.06),
                 (stem_x + 0.17, foot + 0.14)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_sha(strokes: List[Stroke], upper: bool,
             tail: bool = False) -> Optional[List[Stroke]]:
    """«ш» / «Ш» / «щ» / «Щ» по прописям.

    Три ножки с округлыми сводами между ними — то же движение, что у «т»,
    но с третьим сводом; у «щ» под линией остаётся хвостик-крючок.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    top = 0.80 if not upper else 1.20

    def arch(x0: float, x1: float, y_base: float, y_top: float,
             steps: int = 14) -> List[Point]:
        out_: List[Point] = []
        for i in range(steps + 1):
            t = i / steps
            x = x0 + (x1 - x0) * t
            hh = math.sin(math.pi * t) ** 0.42
            out_.append((x, y_base + (y_top - y_base) * hh))
        return out_

    foot = 0.03
    # Ширину берём у хранимого глифа: его advance выведен из этой же ширины,
    # поэтому буква не вылезает в соседа и не рвёт ритм строки.
    px = [p[0] for s_ in mains for p in _path(s_)]
    x_lo, x_hi = min(px), max(px)
    ink_w = max(0.42, x_hi - x_lo)
    spread = min(0.78, ink_w * (1.0 if not upper else 0.86))
    span = spread / (3.0 if not upper else 3.0)
    if not upper:
        leg = [x_lo + 0.02 + span * i for i in range(4)]
    else:
        leg = [x_lo + 0.02 + span * i for i in range(4)]
    tail_len = max(0.10, min(0.24, ink_w * 0.22))
    path: List[Point] = [(leg[0] - 0.03, foot + 0.12), (leg[0], foot + 0.24)]
    for k in range(3):
        path += arch(leg[k], leg[k + 1], foot, top)[1:]
        path.append((leg[k + 1], foot))
    if tail:
        # «щ»: хвост под линией — вниз и крючком вправо
        path += [(leg[3] + 0.015, foot - 0.06), (leg[3] + 0.005, foot - 0.16),
                 (leg[3] + 0.03, foot - 0.235), (leg[3] + 0.09, foot - 0.245),
                 (leg[3] + 0.14, foot - 0.20), (leg[3] + 0.16, foot - 0.13)]
    else:
        path += [(leg[3] + tail_len * 0.45, foot + 0.035),
                 (leg[3] + tail_len * 0.95, foot + 0.10),
                 (leg[3] + tail_len * 1.55, foot + 0.17)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_ze(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«з» / «З»: верхний завиток, правый спуск, диагональ и нижняя петля.

    В прописях «з» — это «ʒ»: маленькая петля-крючок вверху слева, обвод по
    верху вправо, спуск по правой стороне до середины, диагональ вниз-влево к
    строке и нижняя петля, которая у строчной чуть уходит под линию, а у
    прописной лежит на строке.  Хранимый глиф уходит под линию на пол-буквы и
    читается как «g»; здесь форма строится заново.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    pts = [p for s_ in mains for p in s_["p"]]
    px_lo, px_hi = min(p[0] for p in pts), max(p[0] for p in pts)
    x0 = px_lo

    # ширину берём из хранимой буквы — из неё же выведен её advance
    ink_w = max(px_hi - px_lo, 0.40)
    if not upper:
        k, w, dip = 1.0, max(0.54, ink_w - 0.06), 0.17
    else:
        k, w, dip = 1.36, max(0.60, ink_w - 0.08), 0.06

    # множители формы заданы в долях «ширины следа» (максимум 0.56);
    # нормируем их на единицу, чтобы буква заняла всю свою ширину
    def X(f: float) -> float:
        return x0 + 0.02 + (f / 0.56) * w

    def Y(f: float) -> float:
        return f * k

    path: List[Point] = [
        (X(0.20), Y(0.86)), (X(0.10), Y(0.96)), (X(0.16), Y(1.00)),
        (X(0.34), Y(0.99)), (X(0.50), Y(0.92)), (X(0.56), Y(0.80)),
        (X(0.55), Y(0.66)), (X(0.48), Y(0.53)), (X(0.36), Y(0.42)),
        (X(0.24), Y(0.32)), (X(0.14), Y(0.20)), (X(0.10), Y(0.08)),
        # нижняя петля: вниз, вправо, круг и замыкание сверху
        (X(0.10), -dip * 0.55), (X(0.22), -dip * 0.85), (X(0.36), -dip * 0.80),
        (X(0.46), -dip * 0.40), (X(0.48), Y(0.04)), (X(0.44), Y(0.16)),
        (X(0.36), Y(0.22)), (X(0.28), Y(0.24)), (X(0.22), Y(0.22)),
        (X(0.19), Y(0.18)),
        # выход вправо к следующей букве
        (X(0.24), Y(0.12)), (X(0.36), Y(0.10)), (X(0.50), Y(0.10)),
        (X(0.62), Y(0.14)),
    ]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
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
    # The tail leaves the shoulder *along the oval's own edge* and then swings
    # smoothly into the shallow join direction.  Its first samples sit exactly
    # on the ring, so the closing seam is continuous and no bump appears.
    seg = rx * 0.60
    nseg = 14
    # the oval direction at the closure point (page Y down)
    a0 = math.atan2(math.sin(start), math.cos(start)) + math.pi / 2.0
    # travel direction of the ring at that point is tangent to the ellipse
    tvec = (-math.sin(start) * ry * math.sin(start) - rx * math.sin(start) * 0.0,
            )
    # tangent of (cx + rx sin a, cy - ry cos a) in a: (rx cos a, ry sin a)
    a0 = math.atan2(ry * math.sin(start), rx * math.cos(start))
    a1 = math.atan2(0.42, 1.0)
    for i in range(1, nseg + 1):
        t = i / nseg
        prev = path[-1]
        a = a0 + (a1 - a0) * (t * t * (3.0 - 2.0 * t))
        path.append((prev[0] + math.cos(a) * seg / nseg,
                     prev[1] + math.sin(a) * seg / nseg))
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
    "з": ("ze", False), "З": ("ze", True),
    "л": ("hook", "л"), "Л": ("hook", "Л"),
    "м": ("hook", "м"), "М": ("hook", "М"),
    "ы": ("soft", "ы"), "Ы": ("soft", "Ы"),
    **{d: ("digit", d) for d in "0123456789"},
    # two-stroke letters whose traveller stroke starts where the first ends:
    # the pen does not lift inside them, so the second stroke is the drop of
    # the pen into the connector (and the letter joins from its right side
    # instead of from a hook drawn in mid-air)
    "н": ("chain", 0), "Н": ("chain", 0),
    "п": ("chain", 0), "П": ("chain", 0),
    "и": ("i", False), "И": ("i", True),
    "й": ("i", False), "Й": ("i", True),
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
    if kind == "ze":
        return _fix_ze(strokes, spec[1])
    if kind == "hook":
        return _fix_hook_letter(strokes, spec[1])
    if kind == "i":
        return _fix_i(strokes, spec[1])
    if kind == "digit":
        return _fix_digit(strokes, spec[1])
    if kind == "chain":
        return _fix_chain(strokes, spec[1])
    return None
