"""Shared parametric primitives of Russian school/adult cursive (система элементов прописи).

Coordinate system (normalized, Y axis points DOWN — same orientation as the document):
  y =  0.0  -> x-baseline (опорная строка)
  y = -1.0  -> x-height (верх строчных букв)
  y = -2.1  -> ascender / capitals (верхние выносные и прописные)
  y = +1.05 -> descender (нижние выносные: р, у, д, з, ц, щ, ф)

Every primitive returns a continuous chain of cubic Bezier segments:
    [((x0, y0), (c1x, c1y), (c2x, c2y), (x1, y1)), ...]
so all glyphs share the same anatomy and react coherently to ``roundness``,
``loop_openness``, ``hook_size`` and ``oval_tilt_deg`` of a HandwritingProfile.
"""

from __future__ import annotations

import inspect
import math

Point = tuple[float, float]
Cubic = tuple[Point, Point, Point, Point]
Stroke = list[Cubic]

KAPPA = 0.5522847498307936


def _lerp(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def line(p0: Point, p1: Point) -> Stroke:
    """Straight segment expressed as a cubic Bezier (uniform downstream jitter/noise)."""
    return [(p0, _lerp(p0, p1, 1.0 / 3.0), _lerp(p0, p1, 2.0 / 3.0), p1)]


def quad(p0: Point, c: Point, p1: Point) -> Cubic:
    """Exact quadratic -> cubic elevation."""
    return (p0, _lerp(p0, c, 2.0 / 3.0), _lerp(c, p1, 2.0 / 3.0), p1)


def cubic(p0: Point, c1: Point, c2: Point, p1: Point) -> Stroke:
    return [(p0, c1, c2, p1)]


def chain(*parts: Stroke) -> Stroke:
    """Concatenate continuous Bezier chains, snapping shared joints to the exact endpoint."""
    out: Stroke = []
    for part in parts:
        for seg in part:
            if out:
                seg = (out[-1][3], seg[1], seg[2], seg[3])
            out.append(seg)
    return out


def smooth_spline(
    points: list[Point],
    *,
    roundness: float = 0.55,
    sharp: set[int] | None = None,
    tension: float = 0.36,
) -> Stroke:
    """Cubic spline through points with controllable corner sharpness.

    ``roundness=0`` keeps crisp pen-angle corners (except smooth extrema marked non-sharp);
    ``roundness=1`` blends tangents into a flowing Catmull-Rom-like curve.
    Indices in ``sharp`` stay angular regardless of ``roundness`` (used sparingly).
    """
    sharp = sharp or set()
    n = len(points)
    if n < 2:
        return []
    if n == 2:
        return line(points[0], points[1])

    in_tan: list[Point] = [(0.0, 0.0)] * n
    out_tan: list[Point] = [(0.0, 0.0)] * n
    for i in range(1, n - 1):
        prev_p, cur_p, next_p = points[i - 1], points[i], points[i + 1]
        l0 = max(1e-6, math.hypot(cur_p[0] - prev_p[0], cur_p[1] - prev_p[1]))
        l1 = max(1e-6, math.hypot(next_p[0] - cur_p[0], next_p[1] - cur_p[1]))
        u0 = ((cur_p[0] - prev_p[0]) / l0, (cur_p[1] - prev_p[1]) / l0)
        u1 = ((next_p[0] - cur_p[0]) / l1, (next_p[1] - cur_p[1]) / l1)
        # Smooth bisector tangent (Catmull-Rom direction)
        bx, by = next_p[0] - prev_p[0], next_p[1] - prev_p[1]
        bl = max(1e-6, math.hypot(bx, by))
        bx, by = bx / bl, by / bl
        r = 0.0 if i in sharp else roundness
        # Clamp blended tangent so direction never reverses at near-180° turns
        ix = (1.0 - r) * u0[0] + r * bx
        iy = (1.0 - r) * u0[1] + r * by
        ox = (1.0 - r) * u1[0] + r * bx
        oy = (1.0 - r) * u1[1] + r * by
        il = max(1e-6, math.hypot(ix, iy))
        ol = max(1e-6, math.hypot(ox, oy))
        in_tan[i] = (ix / il * l0 * tension, iy / il * l0 * tension)
        out_tan[i] = (ox / ol * l1 * tension, oy / ol * l1 * tension)

    segs: Stroke = []
    for i in range(n - 1):
        p0, p1 = points[i], points[i + 1]
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        seg_len = max(1e-6, math.hypot(dx, dy))
        c1 = (p0[0] + out_tan[i][0], p0[1] + out_tan[i][1]) if i > 0 else (p0[0] + dx / 3.0, p0[1] + dy / 3.0)
        c2 = (
            (p1[0] - in_tan[i + 1][0], p1[1] - in_tan[i + 1][1])
            if i + 1 < n - 1
            else (p1[0] - dx / 3.0, p1[1] - dy / 3.0)
        )
        del seg_len
        segs.append((p0, c1, c2, p1))
    return segs


def arc(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    start_deg: float,
    sweep_deg: float,
    *,
    tilt_deg: float = 0.0,
    top_squeeze: float = 0.0,
    overshoot: float = 0.0,
) -> Stroke:
    """Elliptical arc as exact-piecewise cubic Beziers (<=90° per segment).

    Angles follow screen coordinates (Y down): -90° = top, 0° = right, +90° = bottom.
    Negative sweep = counter-clockwise visually (standard Russian oval direction).
    """
    n = max(1, math.ceil(abs(sweep_deg) / 88.0))
    step = math.radians(sweep_deg) / n
    t0 = math.radians(start_deg)
    tilt = math.radians(tilt_deg)
    ct, st = math.cos(tilt), math.sin(tilt)

    def pt(t: float) -> Point:
        squeeze = 1.0 - top_squeeze * max(0.0, -math.sin(t))
        x = rx * math.cos(t) * squeeze
        y = ry * math.sin(t) - overshoot * max(0.0, math.sin(t))
        return (cx + x * ct - y * st, cy + x * st + y * ct)

    k = (4.0 / 3.0) * math.tan(step / 4.0)
    segs: Stroke = []
    for i in range(n):
        a0 = t0 + i * step
        a1 = a0 + step
        p0, p1 = pt(a0), pt(a1)
        da0 = ((pt(a0 + 1e-4)[0] - pt(a0 - 1e-4)[0]) / 2e-4, (pt(a0 + 1e-4)[1] - pt(a0 - 1e-4)[1]) / 2e-4)
        da1 = ((pt(a1 + 1e-4)[0] - pt(a1 - 1e-4)[0]) / 2e-4, (pt(a1 + 1e-4)[1] - pt(a1 - 1e-4)[1]) / 2e-4)
        c1 = (p0[0] + k * da0[0], p0[1] + k * da0[1])
        c2 = (p1[0] - k * da1[0], p1[1] - k * da1[1])
        segs.append((p0, c1, c2, p1))
    return segs


def oval(
    cx: float,
    cy: float = -0.5,
    rx: float = 0.31,
    ry: float = 0.5,
    *,
    start_deg: float = -58.0,
    sweep_deg: float = -360.0,
    roundness: float = 0.55,
    tilt_deg: float = 8.0,
    overshoot: float = 0.03,
) -> Stroke:
    """Овал (а, о, д, б, ф, ю): counter-clockwise, slightly egg-shaped, baseline overshoot."""
    squeeze = 0.10 * (1.0 - 0.5 * roundness)
    return arc(
        cx,
        cy,
        rx,
        ry,
        start_deg,
        sweep_deg,
        tilt_deg=tilt_deg,
        top_squeeze=squeeze,
        overshoot=overshoot,
    )


def u_turn(
    x0: float,
    y_top: float,
    xb: float,
    y_bot: float,
    x1: float,
    y_next: float,
    *,
    roundness: float = 0.55,
    overshoot: float = 0.03,
    up_taper: float = 0.32,
) -> Stroke:
    """Наклонный штрих с нижним закруглением (и, ш, щ, ц, н, п, а, я).

    ``roundness=0`` -> crisp V-turn at the baseline; ``roundness=1`` -> wide soft U-turn.
    """
    rw = 0.025 + 0.14 * roundness
    rh = 0.03 + 0.26 * roundness
    yb = y_bot + overshoot
    mid = (xb + rw, yb)
    seg1: Cubic = (
        (x0, y_top),
        (x0 + 0.62 * (xb - x0), y_top + 0.72 * (yb - y_top)),
        (xb - 0.15 * rw, yb - rh),
        mid,
    )
    rise = yb - y_next
    seg2: Cubic = (
        mid,
        (mid[0] + rw * (0.8 + 0.8 * roundness), yb + 0.01),
        (x1 - up_taper * max(0.08, x1 - xb), y_next + 0.30 * rise),
        (x1, y_next),
    )
    return [seg1, seg2]


def down_retrace(
    x_top: float,
    y_top: float,
    x_bot: float,
    y_bot: float,
    x_next_top: float,
    y_next_top: float,
    *,
    roundness: float = 0.55,
) -> Stroke:
    """Downstroke followed by an upward return along/near itself (м, т, ш, н, п, р).

    Real hands do not retrace pixel-perfectly: the upward stroke is offset slightly right
    by ``0.025..0.05`` so the double stem stays airy at plotter pen width 0.4–0.5 mm.
    """
    off = 0.035
    down = smooth_spline(
        [(x_top, y_top), ((x_top + x_bot) * 0.5 - 0.01, (y_top + y_bot) * 0.5), (x_bot, y_bot)],
        roundness=roundness,
        sharp={1, 2},
        tension=0.30,
    )
    up = smooth_spline(
        [
            (x_bot, y_bot),
            ((x_bot + x_next_top) * 0.5 + off, (y_bot + y_next_top) * 0.5),
            (x_next_top, y_next_top),
        ],
        roundness=roundness,
        sharp={0},
        tension=0.30,
    )
    return chain(down, up)


def arch(
    x0: float,
    y0: float,
    xl: float,
    xr: float,
    y_top: float,
    x1: float,
    y1: float,
    *,
    roundness: float = 0.55,
    dome: float = 0.0,
) -> Stroke:
    """«Мостик» / верхняя арка (г, п, т, р, н, м): sharp П at roundness=0, smooth ∩ at 1."""
    r = roundness
    corner_dx = 0.03 + 0.22 * r
    corner_dy = 0.03 + 0.22 * r
    yt = y_top - dome
    s1: Cubic = (
        (x0, y0),
        (x0 + 0.65 * (xl - x0), y0 + 0.60 * (yt - y0)),
        (xl - 0.2 * corner_dx, yt + corner_dy),
        (xl + corner_dx * 0.6, yt),
    )
    s2: Cubic = (
        s1[3],
        ((xl + xr) * 0.5, yt - 0.04 * r - dome * 0.3),
        (xr - corner_dx * 0.6, yt),
        (xr + 0.15 * corner_dx, yt + corner_dy * 0.5),
    )
    s3: Cubic = (
        s2[3],
        (xr + 0.35 * corner_dx, yt + corner_dy),
        (x1 - 0.15 * (x1 - xr), y1 - 0.65 * (y1 - yt)),
        (x1, y1),
    )
    return [s1, s2, s3]


def left_hook(
    x0: float,
    y0: float,
    x_apex: float,
    y_apex: float,
    *,
    hook_size: float = 1.0,
    roundness: float = 0.55,
) -> Stroke:
    """Левый нижний крючок / подсечка перед л, м, я (и заглавными Л, М, Я)."""
    hs = hook_size * (0.85 + 0.3 * roundness)
    p0 = (x0, y0)
    p1 = (x0 + 0.13 * hs, y0 + 0.13 * hs)
    s1: Cubic = (p0, (x0 + 0.07 * hs, y0 + 0.01 * hs), (x0 + 0.19 * hs, y0 + 0.13 * hs), p1)
    s2: Cubic = (
        p1,
        (x0 + 0.03 * hs, y0 + 0.15 * hs),
        (x_apex - 0.26, y_apex + 0.42),
        (x_apex, y_apex),
    )
    return [s1, s2]


def upper_loop(
    x0: float,
    y0: float,
    x_top: float,
    y_top: float,
    x_join: float,
    y_join: float,
    *,
    width: float = 0.24,
    loop_openness: float = 0.55,
    roundness: float = 0.55,
) -> Stroke:
    """Верхняя петля (б, в, д): upstroke curling counter-clockwise over the ascender top."""
    w = width * (0.45 + 0.95 * loop_openness)
    p0 = (x0, y0)
    crest = (x_top + 0.04, y_top + 0.06)
    s1: Cubic = (
        p0,
        (x0 + 0.45 * (x_top - x0), y0 + 0.45 * (y_top - y0)),
        (x_top + w * 0.55, y_top + 0.12),
        crest,
    )
    s2: Cubic = (
        crest,
        (x_top - w * 0.55, y_top - 0.02),
        (x_top - w * 1.05, y_top + 0.35 * (y_join - y_top)),
        (x_top - w * 0.35, y_top + 0.58 * (y_join - y_top)),
    )
    s3: Cubic = (
        s2[3],
        (x_top - w * 0.05 + 0.05 * roundness, y_top + 0.78 * (y_join - y_top)),
        (x_join - 0.06, y_join - 0.08),
        (x_join, y_join),
    )
    return [s1, s2, s3]


def lower_loop(
    x0: float,
    y0: float,
    x_bot: float,
    y_bot: float,
    x_exit: float,
    y_exit: float,
    *,
    width: float = 0.30,
    loop_openness: float = 0.55,
    roundness: float = 0.55,
) -> Stroke:
    """Нижняя петля (у, д, з, ц, щ): descender looping left and returning to baseline exit."""
    w = width * (0.40 + 1.05 * loop_openness)
    p0 = (x0, y0)
    bottom = (x_bot, y_bot)
    s1: Cubic = (
        p0,
        (x0 + 0.55 * (x_bot - x0) + 0.08, y0 + 0.55 * (y_bot - y0)),
        (x_bot + w * 0.45, y_bot + 0.02),
        bottom,
    )
    s2: Cubic = (
        bottom,
        (x_bot - w * 0.75, y_bot - 0.02),
        (x_bot - w * 1.05, y_bot - 0.42),
        (x_bot - w * 0.35, y_bot - 0.48),
    )
    s3: Cubic = (
        s2[3],
        (x_bot + w * (0.35 + 0.35 * roundness), y_bot - 0.55),
        (x_exit - 0.22 * max(0.1, x_exit - x_bot), y_exit + 0.22),
        (x_exit, y_exit),
    )
    return [s1, s2, s3]


def e_loop(
    x0: float,
    y0: float = 0.0,
    *,
    scale: float = 1.0,
    loop_openness: float = 0.55,
    roundness: float = 0.55,
    overshoot: float = 0.03,
) -> Stroke:
    """Полуовал с верхней петлёй для русской «е»: always keeps a visible inner eye."""
    s = scale
    op = loop_openness
    p0 = (x0, y0)
    eye_r = (x0 + (0.44 - 0.06 * op) * s, -0.68 * s)
    eye_t = (x0 + 0.24 * s, -(0.88 + 0.04 * (1.0 - op)) * s)
    eye_l = (x0 + (0.09 + 0.05 * op) * s, -0.62 * s)
    bot = (x0 + 0.30 * s, overshoot)
    out = (x0 + (0.58 + 0.06 * roundness) * s, -0.22 * s)
    return [
        (p0, (x0 + 0.14 * s, -0.10 * s), (eye_r[0] - 0.08 * s, eye_r[1] + 0.06 * s), eye_r),
        (
            eye_r,
            (eye_r[0] + 0.02 * s, eye_r[1] - 0.16 * s),
            (eye_t[0] + 0.12 * s, eye_t[1] - 0.02 * s),
            eye_t,
        ),
        (eye_t, (eye_t[0] - 0.14 * s, eye_t[1]), (eye_l[0] - 0.04 * s, -0.78 * s), eye_l),
        (eye_l, (eye_l[0] - 0.04 * s, -0.34 * s), (x0 + 0.10 * s, overshoot + 0.02), bot),
        (bot, (x0 + 0.46 * s, overshoot), (out[0] - 0.10 * s, out[1] + 0.06 * s), out),
    ]


def dot(cx: float, cy: float, r: float = 0.055) -> Stroke:
    """Tiny closed loop for dots (ё, :, ;, !, ?) — monoline, never a filled disc."""
    return arc(cx, cy, r, r * 0.85, -90.0, 355.0, tilt_deg=15.0)


def breve(cx: float, cy: float = -1.28, w: float = 0.24, depth: float = 0.12) -> Stroke:
    """Кратка над «й» (drawn in post-pass at word end, like a real hand)."""
    return arc(cx, cy, w, depth / 0.7, -160.0, 140.0)


def _quad_stroke(*, p0: Point, c: Point, p1: Point) -> Stroke:
    return [quad(p0, c, p1)]


# Registry used by the JSON glyph runtime to re-evaluate parametric strokes.
PRIMITIVE_DISPATCH = {
    "line": line,
    "smooth_spline": smooth_spline,
    "arc": arc,
    "oval": oval,
    "u_turn": u_turn,
    "down_retrace": down_retrace,
    "arch": arch,
    "left_hook": left_hook,
    "upper_loop": upper_loop,
    "lower_loop": lower_loop,
    "e_loop": e_loop,
    "dot": dot,
    "breve": breve,
    "quad": _quad_stroke,
}

STYLE_PRIMITIVE_KEYS = {"roundness", "loop_openness", "hook_size", "overshoot"}

_PARAM_NAMES = {name: frozenset(inspect.signature(fn).parameters) for name, fn in PRIMITIVE_DISPATCH.items()}


def evaluate_primitive(spec: dict, style_overrides: dict[str, float]) -> Stroke:
    """Rebuild a parametric stroke from JSON ``{"prim": name, "params": {...}}`` with style knobs."""
    name = spec["prim"]
    fn = PRIMITIVE_DISPATCH[name]
    allowed = _PARAM_NAMES[name]
    params = {k: v for k, v in spec.get("params", {}).items() if k in allowed}
    for key, val in style_overrides.items():
        if key not in allowed or key not in STYLE_PRIMITIVE_KEYS:
            continue
        if key in ("roundness", "loop_openness") and key in params:
            # Explicit per-allograph value is an intrinsic trait (e.g. angular vs round 'п');
            # the profile slider shifts it around the neutral 0.55 midpoint.
            params[key] = min(1.0, max(0.0, float(params[key]) + (val - 0.55) * 0.70))
        elif key == "hook_size" and key in params:
            params[key] = min(2.0, max(0.3, float(params[key]) * val))
        else:
            params[key] = val
    if "tilt_deg" in allowed and "tilt_deg" in params and "oval_tilt_deg" in style_overrides:
        params["tilt_deg"] = style_overrides["oval_tilt_deg"]
    return fn(**params)
