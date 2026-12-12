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
def _fix_e(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«е» / «Е» по эталону прописей.

    Строчная «е»: маленькая верхняя петелька (треть высоты), от неё перо
    идёт вниз по левой стороне, закругляется и делает широкий НИЗ, который
    почти замыкается, но остаётся открытым сверху — затем выход вправо.
    """
    if not upper:
        loop_w, loop_h, loop_cy = 0.200, 0.245, 0.852
        bx, by, brx, bry = 0.100, 0.345, 0.275, 0.300
    else:
        loop_w, loop_h, loop_cy = 0.200, 0.34, 1.130
        bx, by, brx, bry = 0.120, 0.425, 0.350, 0.375
    foot = 0.03
    lcx = bx + loop_w * 0.52

    path: List[Point] = []
    # 1) верхняя петелька: перо СТАВИТСЯ на верхушке петли (это и есть
    #    точка входа буквы — связка приходит сюда сверху и не режет тело),
    #    обходит петлю и выходит вниз по левому склону
    n = 30
    for i in range(n + 1):
        a = math.radians(150.0 + 300.0 * (i / n))
        path.append((lcx + loop_w * 0.5 * math.sin(a),
                     loop_cy - loop_h * 0.5 * math.cos(a)))
    # 2) с петли перо уходит вниз по левому склону
    path += [(lcx - loop_w * 0.50, loop_cy + loop_h * 0.34),
             (bx + 0.008, loop_cy - loop_h * 0.72),
             (bx + 0.002, 0.64),
             (bx + 0.010, by + bry * 0.72)]
    # 3) широкий низ: одна гладкая кубическая дуга (лево-низ-право)
    # дуга идёт ВНИЗ: начало у левого склона, провал к линии, подъём вправо
    x_a, y_a = bx + 0.008, by + bry * 0.35
    x_b, y_b = bx + brx * 1.86, by + bry * 0.30
    c1 = (bx + 0.020, by - bry * 1.00)
    c2 = (bx + brx * 1.80, by - bry * 1.00)
    n2 = 34
    for i in range(n2 + 1):
        t = i / n2
        u = 1.0 - t
        path.append((u*u*u*x_a + 3*u*u*t*c1[0] + 3*u*t*t*c2[0] + t*t*t*x_b,
                     u*u*u*y_a + 3*u*u*t*c1[1] + 3*u*t*t*c2[1] + t*t*t*y_b))
    # 4) выход вправо ПО ЛИНИИ: перо уходит почти горизонтально, кончик
    #    поднимается совсем чуть-чуть.  Крутой подъём читался как лишняя
    #    палочка перед следующей буквой (из-за неё «т» выглядела как «ы»).
    end = path[-1]
    path += [(end[0] + 0.058, foot + 0.004),
             (end[0] + 0.112, foot + 0.014),
             (end[0] + 0.166, foot + 0.034)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_er(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«р» / «Р» по эталону прописей.

    Эталонная строчная «р» — это мачта с МАЛЕНЬКИМ ушком наверху (петля
    уходит выше строки всего на ~0.3 x-height) и узкая чаша у линии.
    Правая ножка идёт НИЖЕ линии, как выносной элемент — именно это
    отличает прописную «р» от латинской «p»/«g».  Заглавная «Р» — крупная
    чаша в верхней половине и прямая ножка с крючком внизу.
    """
    foot = 0.03
    if not upper:
        stem_x = 0.115
        top = 1.185             # макушка ушка (эталон: выше строки ~0.2 xh)
        loop_rx, loop_ry = 0.072, 0.135
        bowl_cy, bowl_rx, bowl_ry = 0.430, 0.235, 0.255
        tail_y = -0.105         # ножка чуть ниже линии (выносной элемент)
    else:
        stem_x = 0.135
        top = 1.36
        loop_rx, loop_ry = 0.095, 0.135
        bowl_cy, bowl_rx, bowl_ry = 0.845, 0.255, 0.275
        tail_y = 0.02

    def circ(cx: float, cy: float, rx: float, ry: float,
             a0: float, a1: float, n: int = 40) -> List[Point]:
        out: List[Point] = []
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * (i / n))
            out.append((cx - rx * math.cos(a), cy + ry * math.sin(a)))
        return out

    lcx = stem_x + loop_rx * 1.30 + 0.022
    path: List[Point] = []
    if not upper:
        # 1) вход снизу-слева: перо ставится у линии и идёт вверх по мачте
        path += [(stem_x - 0.030, foot + 0.135),
                 (stem_x - 0.010, foot + 0.060),
                 (stem_x + 0.002, foot + 0.140),
                 (stem_x, 0.30), (stem_x + 0.002, 0.55),
                 (stem_x + 0.004, 0.80), (stem_x + 0.008, top - loop_ry)]
        # 2) маленькое ушко наверх: вправо-вверх, круг, обратно на мачту
        path += circ(lcx, top - loop_ry, loop_rx, loop_ry, 178.0, 538.0, 34)
        # 3) спуск по мачте к чаше
        path += [(stem_x + 0.010, top - loop_ry - 0.04),
                 (stem_x + 0.008, bowl_cy + bowl_ry * 0.9)]
        # 4) чаша: круг вправо, замыкается на мачте
        bcx = stem_x + bowl_rx
        path += circ(bcx, bowl_cy, bowl_rx, bowl_ry, 0.0, 360.0, 42)
        # 5) ножка ниже линии (выносной элемент) и выход вправо
        # ножка идёт вниз к линии, слегка ниже её — и сразу вправо:
        # низкий хвост даёт короткую связку в следующую букву
        # ножка: уходит чуть ниже строки и возвращается на неё мягким
        # подъёмом — никакого крючка в сторону (он читался как «j»)
        path += [(stem_x + 0.012, bowl_cy - bowl_ry * 0.60),
                 (stem_x + 0.004, 0.060),
                 (stem_x - 0.002, tail_y + 0.026),
                 (stem_x + 0.016, tail_y),
                 (stem_x + 0.042, tail_y + 0.052),
                 (stem_x + 0.062, foot + 0.090),
                 (stem_x + 0.078, foot + 0.165)]
    else:
        path += [(stem_x - 0.038, foot + 0.030),
                 (stem_x - 0.008, foot + 0.008),
                 (stem_x, 0.30), (stem_x + 0.004, 0.72),
                 (stem_x + 0.008, top - loop_ry)]
        path += circ(lcx, top - loop_ry, loop_rx, loop_ry, 178.0, 538.0, 30)
        path += [(stem_x + 0.012, top - loop_ry - 0.05),
                 (stem_x + 0.010, bowl_cy + bowl_ry * 0.92)]
        bcx = stem_x + bowl_rx
        path += circ(bcx, bowl_cy, bowl_rx, bowl_ry, 0.0, 360.0, 40)
        path += [(stem_x + 0.014, bowl_cy - bowl_ry * 0.60),
                 (stem_x + 0.010, 0.30), (stem_x + 0.008, foot + 0.02),
                 (stem_x + 0.052, foot + 0.006),
                 (stem_x + 0.132, foot + 0.048),
                 (stem_x + 0.208, foot + 0.118)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_che(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«ч» / «Ч» по эталону прописей.

    В прописях «ч» — это чаша (короткий овал) на левой ножке и ПРАВАЯ
    ножка, которая доходит до линии и заканчивается крючком вправо.
    Сверху правая ножка загибается влево-вверх, образуя «плечо».
    Прописная «Ч» — то же во всю высоту, чаша шире.
    """
    foot = 0.035
    if not upper:
        left_x, right_x = 0.100, 0.360
        top, cup_y = 0.985, 0.470
        hook = 0.115
    else:
        left_x, right_x = 0.130, 0.430
        top, cup_y = 1.330, 0.640
        hook = 0.150
    ry = (top - cup_y) * 0.5
    cy = (top + cup_y) * 0.5
    rx = (right_x - left_x) * 0.5

    path: List[Point] = []
    # вход: перо ставится у линии слева и идёт вверх по левой ножке
    path += [(left_x - 0.045, foot + 0.100),
             (left_x - 0.020, foot + 0.030),
             (left_x + 0.004, foot + 0.120),
             (left_x + 0.002, 0.28),
             (left_x, cy - ry * 0.35)]
    # чаша: полукруг вправо
    n = 26
    for i in range(n + 1):
        a = math.pi * (i / n)
        path.append((left_x + rx * 0.5 * (1.0 - math.cos(a)),
                     cy - ry * math.cos(math.pi * 0.5 - a * 0.5) * 0.0
                     + (ry * 0.38) * math.sin(a)))
    # плечо: от правого края чаши вверх и вправо
    path += [(right_x - 0.010, cy + ry * 0.30),
             (right_x + 0.006, cy + ry * 0.75),
             (right_x + 0.030, top - 0.055)]
    # правая ножка вниз и крючок вправо
    for i in range(9):
        t = (i + 1) / 9.0
        path.append((right_x + 0.030 - 0.020 * t,
                     (top - 0.055) + (foot + 0.030 - top + 0.055) * t))
    hx, hy = path[-1]
    for i in range(1, 6):
        t = i / 5.0
        a = math.pi * 0.5 * t
        path.append((hx + hook * math.sin(a), hy - 0.006
                     + 0.040 * (1.0 - math.cos(a))))
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_ze(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«з» / «З» по эталону прописей.

    Эталонная «з» = «ʒ»: небольшой верхний крючок (перо ставится на
    верхушке), обвод вправо по куполу, спуск по правой стороне, затем
    ДИАГОНАЛЬ вниз-влево к строке, острый нижний изгиб и нижний завиток,
    который заканчивается хвостиком ВЛЕВО.  Хвост влево — то, что
    отличает «з» от «g»; выход вправо даёт связку со следующей буквой.
    """
    foot = 0.035
    if not upper:
        top, bot = 0.960, foot + 0.020
        w, dip = 0.560, 0.055
    else:
        top, bot = 1.330, foot + 0.020
        w, dip = 0.620, 0.030
    x0 = 0.105

    def P(fx: float, fy: float) -> Point:
        return (x0 + w * fx, bot + (top - bot) * fy)

    path: List[Point] = []
    # 1) верхний крючок: перо ставится на верхушке и уходит вправо
    path += [P(0.30, 1.00), P(0.16, 0.99), P(0.08, 0.94), P(0.10, 0.87),
             P(0.22, 0.84), P(0.38, 0.855), P(0.52, 0.90), P(0.60, 0.95)]
    # 2) правый спуск и диагональ вниз-влево — по ВНЕШНЕЙ стороне,
    #    без захода внутрь буквы (заход читался как длинная игла)
    path += [P(0.86, 0.83), P(0.92, 0.70), P(0.90, 0.56), P(0.80, 0.44),
             P(0.64, 0.34), P(0.46, 0.24), P(0.28, 0.14), P(0.14, 0.05)]
    # 3) нижний завиток: острый клин у строки, затем УЗКАЯ петля
    #    влево-вверх и короткий хвост влево — как в эталоне
    path += [P(0.08, -dip / (top - bot)),
             P(0.18, -dip * 0.45 / (top - bot)),
             P(0.34, -dip * 0.15 / (top - bot)),
             P(0.50, 0.07), P(0.54, 0.16), P(0.48, 0.22),
             P(0.36, 0.245), P(0.24, 0.225), P(0.16, 0.180),
             P(0.135, 0.135)]
    # 4) выход — маленький подхват прямо от хвостика, БЕЗ подъёма вверх:
    #    высокий выход «з» рисовал длинную диагональ через соседнюю букву
    path += [P(0.135, 0.130), P(0.180, 0.155)]
    out = [_make(path, "main", 1.0)]
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out

def _fix_ge(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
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
    """«в» / «В» строго по эталону прописей.

    Эталонная строчная «в»:
      1) перо ставится у линии и поднимается по мачте (мачта наклонена);
      2) НА МАКУШКЕ мачты выписан узкий завиток-ушко — он сидит прямо над
         мачтой и выходит чуть выше строки (не вбок!);
      3) перо снова идёт по мачте вниз до высоты овала;
      4) ОДИН открытый овал: вправо, вниз, влево — и замыкается на мачте
         у самой линии;
      5) короткий плоский выход вправо.
    Именно «ушко над мачтой + один овал» даёт «в»; два овала — это «B»,
    ушко вбок — это «ь».
    """
    foot = 0.03
    if not upper:
        stem_x = 0.100
        loop_rx, loop_ry = 0.105, 0.132      # завиток на макушке
        top = 1.120                            # макушка мачты (выше строки)
        bowl_cy, bowl_rx, bowl_ry = 0.370, 0.300, 0.205
    else:
        stem_x = 0.125
        loop_rx, loop_ry = 0.120, 0.210
        top = 1.230
        bowl_cy, bowl_rx, bowl_ry = 0.395, 0.330, 0.350

    def circ(cx: float, cy: float, rx: float, ry: float,
             a0: float, a1: float, n: int = 40) -> List[Point]:
        out: List[Point] = []
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * (i / n))
            out.append((cx - rx * math.cos(a), cy + ry * math.sin(a)))
        return out

    path: List[Point] = []
    # 1) постановка пера у линии и подъём по мачте
    path += [(stem_x + 0.050, foot + 0.105),
             (stem_x + 0.024, foot + 0.048),
             (stem_x + 0.008, foot + 0.135),
             (stem_x, 0.44), (stem_x + 0.002, 0.74),
             (stem_x + 0.004, top - loop_ry * 0.55)]
    # завиток-ушко по эталону прописей: с мачты перо уходит вправо,
    # обходит верх и возвращается вниз-влево, но НЕ замыкается — остаётся
    # открытый крючок, повёрнутый внутрь.  Замкнутый кружок даёт «ь»,
    # разомкнутый крючок — «в».
    lcy = top - loop_ry * 0.50
    lcx = stem_x + loop_rx
    hook: List[Point] = []
    a0, a1 = -50.0, -300.0
    for i in range(35):
        a = math.radians(a0 + (a1 - a0) * (i / 34.0))
        hook.append((lcx - loop_rx * math.cos(a),
                     lcy + loop_ry * math.sin(a)))
    path += hook
    # крючок заканчивается у левого края петли; перо СПУСКАЕТСЯ ВНИЗ
    # ВНУТРИ петли, чуть правее мачты, и уже ниже петли сходится на мачту.
    # Раньше оно шло прямо по мачте — и мачта прочерчивала тело петли.
    path += [(stem_x + 0.020, lcy + loop_ry * 0.10),
             (stem_x + 0.019, lcy + loop_ry * 0.62),
             (stem_x + 0.012, lcy + loop_ry * 1.25),
             (stem_x + 0.004, 0.86), (stem_x + 0.004, 0.62)]
    # 4) ОДИН овал, прижатый к мачте
    bcx = stem_x + bowl_rx * 1.02
    path += circ(bcx, bowl_cy, bowl_rx, bowl_ry, 0.0, 356.0, 46)
    # 5) овал замыкается на мачте; далее перо ПРОХОДИТ ПО НИЖНЕМУ КРАЮ
    #    овала (повторно, по тому же следу — это не видно) и выходит у его
    #    правого низа.  Так выход оказывается справа от овала, и связка со
    #    следующей буквой не режет овал и не рисует подчёркивание.
    path += [(stem_x + 0.020, bowl_cy - bowl_ry * 0.85),
             (stem_x + 0.012, 0.110), (stem_x + 0.004, foot + 0.008)]
    # circ(): угол 0° — левая точка, 90° — низ, 180° — правая точка
    path += circ(bcx, bowl_cy, bowl_rx, bowl_ry, 8.0, 168.0, 22)
    end = path[-1]
    path += [(end[0] + 0.052, end[1] + 0.012),
             (end[0] + 0.110, end[1] + 0.062)]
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
    """«д» / «Д» строго по эталону прописей.

    Строчная «д» — как латинская «g»: круглый овал на строке, от него
    правая ножка идёт вниз ПОД строку и закручивается в петлю влево,
    а затем перо выходит вправо по линии.  Именно петля (а не прямая
    «ступня») отличает прописную д от латинской «d»/«a».
    Прописная «Д» — крупная чаша на строке, две ножки вниз и мостик;
    хвосты ножек закручены влево, как в эталоне.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    src = max(mains, key=lambda s: _trace_length(_path(s)))
    bp = _path(src)
    if len(bp) < 8:
        return None
    xs = [q[0] for q in bp]
    ys = [q[1] for q in bp]
    x0, x1 = min(xs), max(xs)
    foot = 0.03

    if not upper:
        # --- строчная «д»: овал + ножка с петлёй под строкой ---
        rx = max(0.30, 0.5 * (x1 - x0) * 0.92)
        ry = 0.47
        cx = x0 + rx
        cy = 0.50
        n = 84
        start = math.radians(38.0)
        path: List[Point] = []
        for i in range(n + 1):
            a = start + 2 * math.pi * (i / n)
            path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
        # ножка вниз под строку и петля
        leg_x = cx + rx * 0.94
        path += [(leg_x + 0.010, 0.22),
                 (leg_x + 0.004, -0.10),
                 (leg_x - 0.020, -0.26),
                 (leg_x - 0.075, -0.33),      # низ петли
                 (leg_x - 0.130, -0.26),
                 (leg_x - 0.140, -0.15),
                 (leg_x - 0.108, -0.075),
                 (leg_x - 0.055, -0.070),     # петля замыкается
                 (leg_x + 0.020, -0.010),
                 (leg_x + 0.095, foot + 0.040),
                 (leg_x + 0.175, foot + 0.100)]
        out = [_make(path, "main", 1.0)]
        for s_ in strokes:
            if s_["k"] == "dot":
                out.append(s_)
        return out

    # --- прописная «Д»: чаша, две ножки с крючками влево, мостик ---
    left_x = x0 + 0.085
    right_x = max(x1, x0 + 0.70) - 0.030
    bowl_top = 1.34
    leg = -0.15
    path = [
        # левая ножка: от чаши вниз под строку, крючок влево
        (left_x + 0.062, bowl_top - 0.06), (left_x + 0.016, bowl_top - 0.22),
        (left_x - 0.004, 0.80), (left_x - 0.012, 0.42),
        (left_x - 0.016, leg + 0.060), (left_x - 0.078, leg + 0.008),
        (left_x - 0.140, leg + 0.034),
        # по линии вправо к чаше
        (left_x - 0.070, foot + 0.012), (left_x + 0.040, foot + 0.020),
        (left_x + 0.115, bowl_top - 0.10),
        # чаша
        (left_x + 0.235, bowl_top + 0.020),
        (left_x + 0.350, bowl_top + 0.048),
        (right_x - 0.020, bowl_top + 0.040), (right_x, bowl_top - 0.020),
        # правая ножка вниз и крючок влево
        (right_x - 0.014, 0.72), (right_x - 0.018, 0.34),
        (right_x - 0.022, leg + 0.055), (right_x - 0.082, leg + 0.006),
        (right_x - 0.145, leg + 0.030),
        # выход вправо по линии
        (right_x - 0.062, foot + 0.014), (right_x + 0.038, foot + 0.048),
        (right_x + 0.120, foot + 0.120),
    ]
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
    """«а» / «А» по эталону прописей.

    Строчная «а» пишется ОДНИМ следом: перо ставится в верхней точке,
    обходит овал против часовой стрелки, возвращается наверх, затем по
    правому краю спускается ножкой на линию и уходит вправо.  Вход и выход
    у овала — сверху и снизу-справа, поэтому связки не режут тело буквы.
    Прописная «А» — то же во всю высоту, с более крупным овалом.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    src = max(mains, key=lambda s: _trace_length(_path(s)))
    bp = _path(src)
    if len(bp) < 8:
        return None
    xs = [q[0] for q in bp]
    ys = [q[1] for q in bp]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    foot = 0.03
    cy = 0.5 * (y0 + y1)
    ry = max(0.30, 0.5 * (y1 - y0))
    rx = max(0.26, 0.5 * (x1 - x0) * (1.02 if not upper else 1.00))
    cx = x0 + rx * 0.98
    n = 90
    path: List[Point] = []
    # овал: старт в ВЕРХНЕЙ точке, обход по часовой стрелке НЕ ДО КОНЦА
    # (330° из 360°): перо не возвращается в макушку второй раз — от этого
    # на куполе оставался бугорок двойного штриха
    for i in range(n + 1):
        a = 2 * math.pi * 0.917 * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    # из макушки плавно уходим на правый край и спускаемся ножкой:
    # это плечо «а», а не отдельная палочка.  Никаких точек повторно на
    # самой макушке — от них оставался «горбик» из двойного штриха.
    sx = cx + rx * 0.92
    path += [(cx + rx * 0.56, cy - ry * 0.88),
             (cx + rx * 0.82, cy - ry * 0.70),
             (sx + 0.004, cy - ry * 0.20),
             (sx + 0.006, cy + 0.12),
             (sx + 0.006, 0.30),
             (sx + 0.004, foot + 0.050),
             (sx + 0.036, foot + 0.016),
             (sx + 0.104, foot + 0.056),
             (sx + 0.168, foot + 0.126)]
    out = [{"k": "main", "w": src["w"],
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


def _fix_pi(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«П» / «п» по эталону прописей.

    Строчная «п» — узкая арка с двумя ножками, как заборчик; петли нет.
    Прописная «П» — входной крючок-завиток у линии слева, затем наклонная
    ножка вверх, КОРОТКАЯ перекладина по верху и правая ножка вниз на линию,
    которая сразу уходит в следующую букву.  В эталоне перекладина не шире
    корпуса буквы — это и отличает прописную П от латинской Pi.
    """
    if not upper:
        foot = 0.035
        left, right = 0.085, 0.520
        top = 0.94
        arch_h = 0.180
        lead = 0.075

        path: List[Point] = [(left - lead, foot + 0.045),
                             (left - lead * 0.45, foot + 0.012),
                             (left + 0.020, foot + 0.010)]
        # подъём по левой ножке
        n = 10
        for i in range(n + 1):
            t = i / n
            path.append((left + 0.020 + (left + 0.030 - left - 0.020) * t,
                         (foot + 0.010) + (top - arch_h - foot) * t))
        # округлая арка (полукруг) к правой ножке
        n2 = 18
        cx = (left + right) * 0.5
        rx = (right - left) * 0.5 - 0.010
        for i in range(n2 + 1):
            a = math.pi * (i / n2)
            path.append((cx - rx * math.cos(a), top - arch_h + arch_h * math.sin(a)))
        # правая ножка вниз, у линии — круглый крючок влево (как в
        # прописях), а не острая «галочка»
        n3 = 12
        for i in range(n3 + 1):
            t = i / n3
            path.append((right - 0.010 + 0.010 * t,
                         (top - arch_h) + (foot + 0.020 - top + arch_h) * t))
        # крючок: короткий заворот влево и вниз
        hx, hy = path[-1]
        for i in range(1, 7):
            t = i / 6.0
            a = math.pi * (0.15 + 0.85 * t)
            path.append((hx - 0.048 * math.sin(a),
                         hy - 0.012 + 0.030 * (1.0 - math.cos(a))))
        # выход: плавная дуга вправо-вверх, как в прописях (без ступеньки)
        end = path[-1]
        for i in range(1, 11):
            t = i / 10.0
            path.append((end[0] + 0.165 * t,
                         end[1] + 0.058 * (t * t * (3.0 - 2.0 * t))))
    else:
        foot = 0.04
        # по эталону: П занимает ~0.95 x-height по ширине
        x_hook, x_top, x_bar_end, x_leg = 0.232, 0.286, 0.610, 0.672
        top = 1.34
        path = [
            # входной завиток у линии: перо приходит слева, закручивается
            (x_hook - 0.105, foot + 0.130),
            (x_hook - 0.090, foot + 0.048),
            (x_hook - 0.042, foot + 0.006),
            (x_hook + 0.022, foot + 0.026),
            (x_hook + 0.048, foot + 0.115),
        ]
        # левая ножка: наклонная, вверх к перекладине
        n = 16
        for i in range(n + 1):
            t = i / n
            x = (x_hook + 0.048) + (x_top - x_hook - 0.048) * t
            y = (foot + 0.120) + (top - foot - 0.160 - 0.120) * t
            path.append((x, y))
        # короткая перекладина по верху (почти горизонтальная, чуть волнистая)
        n2 = 14
        for i in range(n2 + 1):
            t = i / n2
            path.append((x_top + (x_bar_end - x_top) * t,
                         top + 0.012 * math.sin(math.pi * t)))
        # правая ножка: плавный спуск без излома на стыке с перекладиной
        n3 = 20
        for i in range(n3 + 1):
            t = i / n3
            # x: мягкая кривая (быстро уходит с перекладины, потом ровно)
            xt = t * t * (3.0 - 2.0 * t)
            x = x_bar_end + (x_leg - x_bar_end) * xt - 0.026 * t
            y = top + (foot + 0.030 - top) * t
            path.append((x, y))
        # выход вправо по линии
        # выход: короткий, почти по линии — из него связка идёт в следующую
        # строчную; в эталоне правая ножка «П» прямо перетекает в «п»
        end = path[-1]
        path += [(end[0] + 0.058, foot + 0.016),
                 (end[0] + 0.118, foot + 0.046)]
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
    """«и» / «й» строго по эталону прописей.

    Эталонная «и» — это две наклонные ножки, соединённые НИЗОМ:
      1) первая ножка идёт сверху вниз по наклону руки;
      2) внизу — узкая скруглённая чаша-дно (не широкая «u»);
      3) вторая ножка идёт вверх, почти параллельно первой;
      4) наверху — маленький плоский крючок, и перо уходит вправо по линии.
    Вершины в прописях ОСТРЫЕ (кончики пера), низ — округлый.
    """
    foot = 0.03
    if not upper:
        x1, x2 = 0.135, 0.385
        top = 0.985
        bot = foot - 0.010
        tip = 0.075          # длина верхнего крючка
        exit_x, exit_y = 0.150, 0.055
    else:
        x1, x2 = 0.165, 0.470
        top = 1.300
        bot = foot - 0.010
        tip = 0.090
        exit_x, exit_y = 0.180, 0.062

    def seg(a: Point, b: Point, n: int = 12) -> List[Point]:
        return [(a[0] + (b[0] - a[0]) * (i / n),
                 a[1] + (b[1] - a[1]) * (i / n)) for i in range(n + 1)]

    path: List[Point] = []
    # 0) входной крючок наверху первой ножки (перо ставится справа сверху)
    path += [(x1 + tip, top - 0.012), (x1 + tip * 0.45, top + 0.006),
             (x1 - 0.004, top - 0.010)]
    # 1) первая ножка вниз
    path += seg((x1 - 0.002, top - 0.020), (x1 + 0.006, bot + 0.020), 12)
    # 2) узкое круглое дно
    path += [(x1 + 0.030, bot), ((x1 + x2) * 0.5, bot - 0.016),
             (x2 - 0.028, bot + 0.004)]
    # 3) вторая ножка вверх
    path += seg((x2 - 0.014, bot + 0.020), (x2 + 0.004, top - 0.020), 12)
    # 4) верхний крючок: маленький плоский загиб вправо И выход У ВЕРХА —
    #    как в прописях, перо уходит вправо на высоте крючка, а не тащится
    #    по низу (иначе связка «идёт под низом» и цепляет следующую букву)
    # выход: от крючка мягко вниз и вправо ОДНОЙ дугой (без ступеньки)
    kx = x2 + tip + 0.030
    path += [(x2 + tip * 0.55, top + 0.004), (kx, top - 0.030)]
    n3 = 16
    for i in range(1, n3 + 1):
        t = i / n3
        # четверть эллипса: из вершины крючка вниз-вправо на линию
        a = math.pi * 0.5 * t
        path.append((kx + math.sin(a) * (exit_x + 0.030),
                     (top - 0.030) - (1.0 - math.cos(a)) * ((top - 0.030) - exit_y)))
    out = [_make(path, "main", 1.0)]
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
        # «т» = m: два свода, три ножки.  Высота тела — 0.62 xh: у эталонной
        # «т» своды заметно ниже, чем у «и»/«п».  Более высокие своды
        # делали последнюю ножку похожей на «ы».
        h = 0.62
        # по эталону строчная «т» занимает ~1.15 x-height вместе с ножками;
        # тело (два свода) — около 0.62
        span = min(0.58, max(0.44, ink_w * 0.58))
        x0 = x_lo + 0.02
        leg = [x0, x0 + span * 0.5, x0 + span]
        path: List[Point] = [(leg[0] - 0.03, foot + 0.10),
                             (leg[0], foot + 0.22)]
        path += arch(leg[0], leg[1], foot + 0.02, h)[1:]
        path.append((leg[1], foot + 0.02))
        path += arch(leg[1], leg[2], foot + 0.02, h)[1:]
        path.append((leg[2], foot + 0.02))
        # выход: плавная дуга вправо с подъёмом (как в прописях: перо
        # уходит с линии мягко, а не плоской ступенькой)
        tail = max(0.14, min(0.28, ink_w * 0.28))
        _bx, _by = path[-1]
        for i in range(1, 11):
            t = i / 10.0
            path.append((_bx + tail * 1.45 * t,
                         _by + 0.088 * (t * t * (3.0 - 2.0 * t))))
    else:
        # «Т» строго по эталону: входной крючок слева-снизу, затем
        # перекладина с лёгкой волной вправо, возврат к середине и
        # вертикальная ножка на линию с крючком-хвостом.
        bar = 1.345
        x_l = x_lo + 0.055
        x_r = x_l + min(0.72, max(0.50, ink_w * 0.82))
        stem_x = x_l + 0.52 * (x_r - x_l)
        path = [
            # крючок: перо приходит слева-снизу и ставится на перекладину
            (x_l - 0.085, bar - 0.235),
            (x_l - 0.062, bar - 0.120),
            (x_l - 0.020, bar - 0.032),
            (x_l + 0.030, bar + 0.004),
            # перекладина: плоская, с еле заметной волной
            (x_l + 0.135, bar + 0.020),
            (x_l + 0.265, bar + 0.026),
            (x_l + 0.400, bar + 0.024),
            (x_l + 0.530, bar + 0.014),
            (x_r - 0.050, bar + 0.002),
            (x_r, bar - 0.022),
            (x_r - 0.016, bar - 0.062),
            # возврат по перекладине к середине
            (stem_x + 0.030, bar - 0.048),
            (stem_x + 0.008, bar - 0.090),
        ]
        # ножка вниз, почти вертикальная, и крючок у линии
        path += [(stem_x + 0.002, bar - 0.30),
                 (stem_x - 0.002, 0.86),
                 (stem_x - 0.004, 0.44),
                 (stem_x, foot + 0.070),
                 (stem_x + 0.038, foot + 0.018),
                 (stem_x + 0.105, foot + 0.052),
                 (stem_x + 0.168, foot + 0.128)]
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


def _fix_zh(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«ж» / «Ж» по эталону прописей.

    Три ножки веером: левая идёт сверху-слева вниз-вправо, средняя
    вертикальна, правая — сверху-справа вниз-влево.  Внизу ножки сходятся
    у строки, вверху широко разведены — именно это и читается как «ж».
    Перекладина — отдельный тонкий штрих посередине высоты.
    """
    foot = 0.035
    if not upper:
        top, bot = 0.945, foot + 0.012
        spread, mid_y, slant = 0.300, 0.450, 0.130
    else:
        top, bot = 1.310, foot + 0.012
        spread, mid_y, slant = 0.360, 0.640, 0.160
    x_m = 0.335 if not upper else 0.365

    def leg(x_bot: float, x_top: float, n: int = 14) -> List[Point]:
        return [(x_bot + (x_top - x_bot) * (i / n),
                 bot + (top - bot) * (i / n)) for i in range(n + 1)]

    # низ ножек: левая чуть левее центра, правая чуть правее
    xb_l, xb_m, xb_r = x_m - 0.055, x_m, x_m + 0.060
    xt_l, xt_r = x_m - spread, x_m + spread
    path: List[Point] = []
    path += leg(xb_l, xt_l)[1:]                    # левая: снизу вверх-влево
    path += leg(xb_m, xb_m)[::-1][1:]              # средняя: сверху вниз
    path += leg(xb_r, xt_r)[1:]                    # правая: снизу вверх-вправо
    path += [(xt_r + 0.055, top - 0.185),
             (xt_r + 0.100, top - 0.085),
             (xt_r + 0.135, foot + 0.055),
             (xt_r + 0.172, foot + 0.125)]
    out = [_make(path, "main", 1.0)]
    bar: List[Point] = []
    xb0 = xb_l + (xt_l - xb_l) * (mid_y - bot) / (top - bot)
    xb1 = xb_r + (xt_r - xb_r) * (mid_y - bot) / (top - bot)
    for i in range(15):
        t = i / 14.0
        bar.append((xb0 + (xb1 - xb0) * t, mid_y + 0.007 * math.sin(math.pi * t)))
    out.append(_make(bar, "thin", 0.66))
    for s_ in strokes:
        if s_["k"] == "dot":
            out.append(s_)
    return out


def _fix_o(strokes: List[Stroke], upper: bool) -> Optional[List[Stroke]]:
    """«о» / «О» по эталону прописей.

    Овал рисуется как в прописях: перо ставится на верхне-правом плече,
    обходит oval против часовой стрелки и возвращается к той же точке —
    овал замкнут.  Выход в следующую букву идёт от правого бока НА ЛИНИЮ
    (в эталоне овал «о» заканчивается у строки), поэтому связка идёт по
    низу и не режет овал.
    """
    mains = [s for s in strokes if s["k"] == "main"]
    if not mains:
        return None
    src = max(mains, key=lambda s: _trace_length(_path(s)))
    pts = _path(src)
    if len(pts) < 8:
        return [src]
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    foot = 0.03
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    rx = max(0.33, 0.5 * (x1 - x0) * (1.20 if not upper else 1.10))
    ry = 0.5 * (y1 - y0)
    n = 96
    # Старт — на САМОМ ВЕРХУ овала: в прописях «о» закрывается в верхней
    # точке, и связка от предыдущей буквы приходит именно туда, а не внутрь
    # тела овала (иначе коннектор прочерчивал овал насквозь).
    start = math.radians(4.0)
    path: List[Point] = []
    for i in range(n + 1):
        a = start + 2 * math.pi * (i / n)
        path.append((cx + rx * math.sin(a), cy - ry * math.cos(a)))
    # замыкание: короткий доворот по кольцу (без хвоста в сторону)
    a0 = math.atan2(ry * math.sin(start), rx * math.cos(start))
    for i in range(1, 7):
        t = i / 7.0
        a = a0 + 0.55 * t
        prev = path[-1]
        path.append((prev[0] + math.cos(a) * 0.050 * (1.0 - 0.5 * t),
                     prev[1] + math.sin(a) * 0.050 * (1.0 - 0.5 * t)))
    # ВЫХОД: от правого бока мягко ВНИЗ на линию и короткий плоский хвост —
    # именно отсюда связка уходит в следующую букву, не пересекая овал
    rx_pt = cx + rx * 0.90
    path += [(rx_pt, cy - ry * 0.55),
             (rx_pt + 0.016, cy + ry * 0.30),
             (rx_pt + 0.030, foot + 0.060),
             (rx_pt + 0.082, foot + 0.032),
             (rx_pt + 0.146, foot + 0.076)]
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
    "ж": ("zh", False), "Ж": ("zh", True),
    "е": ("e", False), "Е": ("e", True),
    "л": ("hook", "л"), "Л": ("hook", "Л"),
    "м": ("hook", "м"), "М": ("hook", "М"),
    "ы": ("soft", "ы"), "Ы": ("soft", "Ы"),
    **{d: ("digit", d) for d in "0123456789"},
    # two-stroke letters whose traveller stroke starts where the first ends:
    # the pen does not lift inside them, so the second stroke is the drop of
    # the pen into the connector (and the letter joins from its right side
    # instead of from a hook drawn in mid-air)
    "н": ("chain", 0), "Н": ("chain", 0),
    "п": ("chain", 0), "П": ("pi", 1),
    "и": ("i", False), "И": ("i", True),
    "й": ("i", False), "Й": ("i", True),
    "ц": ("chain", 0), "Ц": ("chain", 0),
    "ч": ("che", False), "Ч": ("che", True),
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
    if kind == "che":
        return _fix_che(strokes, spec[1])
    if kind == "zh":
        return _fix_zh(strokes, spec[1])
    if kind == "ze":
        return _fix_ze(strokes, spec[1])
    if kind == "hook":
        return _fix_hook_letter(strokes, spec[1])
    if kind == "i":
        return _fix_i(strokes, spec[1])
    if kind == "e":
        return _fix_e(strokes, spec[1])
    if kind == "digit":
        return _fix_digit(strokes, spec[1])
    if kind == "pi":
        return _fix_pi(strokes, spec[1])
    if kind == "chain":
        return _fix_chain(strokes, spec[1])
    return None
