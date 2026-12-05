"""Cyrillic monoline cursive glyph definitions built from shared propisi primitives.

Coordinates are unslanted normalized units (baseline y=0, x-height y=-1, cap y=-2.05).
Downstrokes are near-vertical here; the synthesizer applies the profile's slant shear,
aspect ratio, ascender/descender scaling, baseline wave and hand noise in millimetres.
"""

from __future__ import annotations

import math
from typing import Any

from backend.app.services.handwriting.models import (
    AllographDef,
    AnchorType,
    GlyphEntry,
    Point2,
    PrimitiveSpec,
    StrokeSpec,
)
from backend.app.services.handwriting.primitives import (
    STYLE_PRIMITIVE_KEYS,
    evaluate_primitive,
)

_DEFAULT_STYLE: dict[str, float] = {
    "roundness": 0.55,
    "loop_openness": 0.55,
    "hook_size": 1.0,
    "overshoot": 0.03,
    "oval_tilt_deg": 8.0,
}


def P(prim: str, role: str = "body", lock_style: bool = False, **params: Any) -> StrokeSpec:
    """Create a parametric StrokeSpec and bake its default cubic Beziers into JSON."""
    clean = {
        k: ([tuple(pt) for pt in v] if k == "points" and isinstance(v, list) else v)
        for k, v in params.items()
    }
    spec = PrimitiveSpec(prim=prim, params=clean)
    overrides = dict(_DEFAULT_STYLE)
    for k in [*list(STYLE_PRIMITIVE_KEYS), "oval_tilt_deg"]:
        if k in clean:
            overrides[k] = clean[k]
    if lock_style:
        overrides = dict(_DEFAULT_STYLE)
    beziers = evaluate_primitive(spec.model_dump(), overrides)
    rounded = [
        tuple((round(pt[0], 4), round(pt[1], 4)) for pt in seg)  # type: ignore[misc]
        for seg in beziers
    ]
    return StrokeSpec(role=role, beziers=rounded, prim=spec)


def A(
    allo_id: str,
    label: str,
    advance: float,
    body: list[StrokeSpec],
    *,
    exit_pt: Point2,
    exit_type: AnchorType = AnchorType.BOTTOM,
    entry: Point2 = (0.0, 0.0),
    entry_type: AnchorType = AnchorType.BOTTOM,
    post: list[StrokeSpec] | None = None,
    lower: bool = True,
    lig: bool = True,
    tags: list[str] | None = None,
    loops: list[tuple[float, float, float, float]] | None = None,
) -> AllographDef:
    return AllographDef(
        id=allo_id,
        label=label,
        tags=tags or [],
        advance=advance,
        entry=entry,
        entry_type=entry_type,
        exit=exit_pt,
        exit_type=exit_type,
        is_lowercase=lower,
        ligature_allowed=lig,
        body=body,
        post=post or [],
        loop_zones=loops or [],
    )


def _lead(x_top: float = 0.22, y_top: float = -1.0) -> StrokeSpec:
    return P("smooth_spline", points=[(0.0, 0.0), (x_top * 0.45, y_top * 0.45), (x_top, y_top)], tension=0.30)


def _oval_a(
    cx: float = 0.31,
    rx: float = 0.30,
    sweep: float = -285.0,
    start: float = -65.0,
    roundness: float | None = None,
) -> list[StrokeSpec]:
    extra = {} if roundness is None else {"roundness": roundness}
    lead_end = (
        round(cx + rx * math.cos(math.radians(start)), 4),
        round(-0.5 + 0.5 * math.sin(math.radians(start)), 4),
    )
    return [
        P(
            "smooth_spline",
            points=[(0.0, 0.0), (lead_end[0] * 0.40, lead_end[1] * 0.48), lead_end],
            tension=0.32,
        ),
        P("oval", cx=cx, cy=-0.5, rx=rx, ry=0.5, start_deg=start, sweep_deg=sweep, **extra),
    ]


# fmt: off
def build_cyrillic_lowercase() -> dict[str, GlyphEntry]:
    g: dict[str, GlyphEntry] = {}

    def put(ch: str, name: str, allos: list[AllographDef]) -> None:
        g[ch] = GlyphEntry(char=ch, name=name, default_allograph=allos[0].id, allographs=allos)

    put("а", "а строчная", [
        A("a_cursive", "прописная слитная", 0.84,
          [*_oval_a(0.31, 0.30),
           P("u_turn", x0=0.59, y_top=-0.58, xb=0.58, y_bot=0.0, x1=0.84, y_next=-0.28)],
          exit_pt=(0.84, -0.28)),
        A("a_full_oval", "с полным овалом сверху", 0.86,
          [*_oval_a(0.30, 0.29, sweep=-350.0, start=-60.0),
           P("u_turn", x0=0.47, y_top=-0.94, xb=0.60, y_bot=0.0, x1=0.86, y_next=-0.28)],
          exit_pt=(0.86, -0.28), tags=["school"]),
        A("a_upper", "с верхним выходом", 0.82,
          [*_oval_a(0.31, 0.30, sweep=-280.0),
           P("smooth_spline", points=[(0.60, -0.52), (0.58, -0.20), (0.68, -0.34), (0.84, -0.74)])],
          exit_pt=(0.84, -0.74), exit_type=AnchorType.UPPER, tags=["fast"]),
        A("a_wide", "широкая округлая", 0.94,
          [*_oval_a(0.35, 0.33, roundness=0.85),
           P("u_turn", x0=0.66, y_top=-0.58, xb=0.64, y_bot=0.0, x1=0.94, y_next=-0.26, roundness=0.85)],
          exit_pt=(0.94, -0.26)),
    ])

    def b_body() -> list[StrokeSpec]:
        return [
            P("upper_loop", x0=0.0, y0=0.0, x_top=0.30, y_top=-2.02, x_join=0.18, y_join=-0.98, width=0.22),
            P("arc", cx=0.42, cy=-0.50, rx=0.27, ry=0.50, start_deg=-155.0, sweep_deg=305.0, tilt_deg=6.0, overshoot=0.03),
        ]

    put("б", "б строчная", [
        A("b_loop_left", "с петлёй влево", 0.82, b_body(),
          exit_pt=(0.68, -0.78), exit_type=AnchorType.UPPER, loops=[(0.28, -1.75, 0.15, 0.28)]),
        A("b_cap_right", "с хвостом вправо", 0.86, b_body(),
          exit_pt=(0.68, -0.78), exit_type=AnchorType.UPPER,
          post=[P("smooth_spline", role="crossbar", points=[(0.26, -1.98), (0.50, -1.98), (0.76, -1.86)])],
          tags=["cap_tail"]),
        A("b_bottom_exit", "с нижним выходом", 0.82,
          [P("upper_loop", x0=0.0, y0=0.0, x_top=0.28, y_top=-1.98, x_join=0.18, y_join=-0.98, width=0.20),
           P("arc", cx=0.42, cy=-0.50, rx=0.27, ry=0.50, start_deg=-155.0, sweep_deg=342.0, tilt_deg=6.0, overshoot=0.03),
           P("smooth_spline", points=[(0.36, 0.02), (0.58, -0.05), (0.80, -0.28)])],
          exit_pt=(0.80, -0.28)),
    ])

    put("в", "в строчная", [
        A("v_loop", "с верхней петлёй", 0.78,
          [P("upper_loop", x0=0.0, y0=0.0, x_top=0.27, y_top=-2.02, x_join=0.20, y_join=-0.95, width=0.21),
           P("smooth_spline", points=[(0.20, -0.95), (0.52, -0.88), (0.58, -0.48), (0.42, -0.04), (0.22, -0.38), (0.42, -0.72), (0.68, -0.80)])],
          exit_pt=(0.68, -0.80), exit_type=AnchorType.UPPER, loops=[(0.26, -1.75, 0.14, 0.26)]),
        A("v_no_loop", "без верхней петли", 0.76,
          [P("smooth_spline", points=[(0.0, 0.0), (0.22, -1.45), (0.18, -0.95)], sharp={1}),
           P("smooth_spline", points=[(0.18, -0.95), (0.52, -0.90), (0.58, -0.45), (0.40, -0.03), (0.20, -0.40), (0.45, -0.72), (0.68, -0.78)])],
          exit_pt=(0.68, -0.78), exit_type=AnchorType.UPPER, tags=["no_loop"]),
        A("v_bottom", "с нижним выходом", 0.78,
          [P("upper_loop", x0=0.0, y0=0.0, x_top=0.27, y_top=-2.0, x_join=0.20, y_join=-0.95, width=0.20),
           P("smooth_spline", points=[(0.20, -0.95), (0.54, -0.85), (0.58, -0.42), (0.42, 0.0), (0.62, -0.08), (0.80, -0.26)])],
          exit_pt=(0.80, -0.26)),
    ])

    put("г", "г строчная", [
        A("g_wave", "волнистая", 0.70,
          [P("smooth_spline", points=[(0.0, 0.0), (0.18, -0.92), (0.38, -0.98), (0.52, -0.82)], roundness=0.8),
           P("u_turn", x0=0.52, y_top=-0.82, xb=0.52, y_bot=0.0, x1=0.72, y_next=-0.26)],
          exit_pt=(0.72, -0.26)),
        A("g_angular", "угловатая полупечатная", 0.72,
          [P("arch", x0=0.0, y0=0.0, xl=0.20, xr=0.50, y_top=-1.0, x1=0.52, y1=0.0, roundness=0.08),
           P("u_turn", x0=0.52, y_top=-0.05, xb=0.53, y_bot=0.0, x1=0.74, y_next=-0.24, roundness=0.25)],
          exit_pt=(0.74, -0.24), tags=["angular"]),
        A("g_hook", "короткая с крючком", 0.68,
          [P("smooth_spline", points=[(0.0, 0.0), (0.18, -0.98), (0.42, -0.96), (0.50, -0.55), (0.48, 0.0), (0.68, -0.26)])],
          exit_pt=(0.68, -0.26), tags=["fast"]),
    ])

    put("д", "д строчная", [
        A("d_lower_loop", "с нижней петлёй", 0.84,
          [*_oval_a(0.29, 0.28, sweep=-275.0),
           P("lower_loop", x0=0.54, y0=-0.62, x_bot=0.42, y_bot=1.02, x_exit=0.84, y_exit=-0.05, width=0.28)],
          exit_pt=(0.84, -0.05), loops=[(0.38, 0.78, 0.16, 0.24)]),
        A("d_upper_loop", "с верхней петлёй", 0.84,
          [*_oval_a(0.29, 0.28, sweep=-270.0),
           P("upper_loop", x0=0.54, y0=-0.55, x_top=0.44, y_top=-1.95, x_join=0.50, y_join=-0.35, width=0.22),
           P("u_turn", x0=0.50, y_top=-0.35, xb=0.55, y_bot=0.0, x1=0.84, y_next=-0.26)],
          exit_pt=(0.84, -0.26), tags=["ascender_loop"]),
        A("d_semi_print", "полупечатная с ножками", 0.88,
          [P("smooth_spline", points=[(0.02, 0.0), (0.0, 0.34), (0.10, 0.32), (0.10, -0.06)], sharp={2}),
           P("line", p0=(0.10, -0.06), p1=(0.54, -0.06)),
           P("oval", cx=0.31, cy=-0.53, rx=0.25, ry=0.45, start_deg=75.0, sweep_deg=-355.0, overshoot=0.0),
           P("smooth_spline", points=[(0.54, -0.15), (0.56, 0.34), (0.70, 0.30), (0.86, -0.05)])],
          exit_pt=(0.86, -0.05), tags=["print_like"]),
    ])

    e_dots = [
        P("dot", role="diacritic", cx=0.18, cy=-1.26, r=0.055),
        P("dot", role="diacritic", cx=0.44, cy=-1.26, r=0.055),
    ]
    put("е", "е строчная", [
        A("e_loop", "с петлёй", 0.66, [P("e_loop", x0=0.0, y0=0.0)], exit_pt=(0.60, -0.22),
          loops=[(0.28, -0.72, 0.14, 0.16)]),
        A("e_open", "открытая широкая", 0.68,
          [P("e_loop", x0=0.0, y0=0.0, loop_openness=0.95, scale=1.05)], exit_pt=(0.64, -0.22)),
        A("e_narrow", "узкая быстрая", 0.58,
          [P("e_loop", x0=0.0, y0=0.0, scale=0.88, loop_openness=0.30, roundness=0.35)],
          exit_pt=(0.54, -0.20), tags=["fast"]),
    ])
    put("ё", "ё строчная", [
        A("yo_loop", "с петлёй и точками", 0.66, [P("e_loop", x0=0.0, y0=0.0)], post=e_dots, exit_pt=(0.60, -0.22)),
        A("yo_open", "открытая с точками", 0.68,
          [P("e_loop", x0=0.0, y0=0.0, loop_openness=0.95, scale=1.05)], post=e_dots, exit_pt=(0.64, -0.22)),
        A("yo_narrow", "узкая с точками", 0.58,
          [P("e_loop", x0=0.0, y0=0.0, scale=0.88, loop_openness=0.30)], post=e_dots, exit_pt=(0.54, -0.20)),
    ])

    put("ж", "ж строчная", [
        A("zh_cursive", "слитная с центральной стойкой", 1.10,
          [_lead(0.12, -1.0),
           P("smooth_spline", points=[(0.12, -1.0), (0.47, -0.50), (0.12, 0.0), (0.48, -0.52)], sharp={1, 2}, roundness=0.35),
           P("smooth_spline", points=[(0.48, -0.52), (0.48, -1.06), (0.51, -0.50), (0.51, 0.06), (0.52, -0.50)], sharp={1, 3}, roundness=0.25),
           P("smooth_spline", points=[(0.52, -0.50), (0.86, -1.0), (0.54, -0.48), (0.86, 0.0)], sharp={1, 2}, roundness=0.35),
           P("u_turn", x0=0.86, y_top=-0.05, xb=0.87, y_bot=0.0, x1=1.10, y_next=-0.26)],
          exit_pt=(1.10, -0.26)),
        A("zh_loop", "с центральной петлёй вниз", 1.10,
          [_lead(0.12, -1.0),
           P("smooth_spline", points=[(0.12, -1.0), (0.47, -0.48), (0.12, 0.0), (0.49, -0.50), (0.86, -1.0)], sharp={1, 2}),
           P("smooth_spline", points=[(0.86, -1.0), (0.51, -0.52), (0.40, -0.14), (0.54, -0.14), (0.55, -0.45), (0.86, 0.0)], sharp={4}),
           P("u_turn", x0=0.86, y_top=-0.05, xb=0.87, y_bot=0.0, x1=1.10, y_next=-0.26)],
          post=[P("line", role="detail", p0=(0.49, -1.05), p1=(0.49, -0.62))],
          exit_pt=(1.10, -0.26), loops=[(0.47, -0.25, 0.08, 0.12)]),
        A("zh_print", "полупечатная трёхштриховая", 1.08,
          [P("line", p0=(0.48, -1.06), p1=(0.50, 0.04)),
           P("smooth_spline", points=[(0.06, -1.0), (0.46, -0.50), (0.06, 0.0)], sharp={1}),
           P("smooth_spline", points=[(0.52, -0.50), (0.90, -1.0)], sharp={0}),
           P("u_turn", x0=0.52, y_top=-0.50, xb=0.90, y_bot=0.0, x1=1.08, y_next=-0.24, roundness=0.2)],
          exit_pt=(1.08, -0.24), tags=["print_like"]),
    ])

    put("з", "з строчная", [
        A("z_loop", "с нижней петлёй", 0.72,
          [P("smooth_spline", points=[(0.0, 0.0), (0.06, -0.82), (0.30, -1.0), (0.48, -0.80), (0.22, -0.50)]),
           P("lower_loop", x0=0.22, y0=-0.50, x_bot=0.30, y_bot=0.88, x_exit=0.72, y_exit=-0.05, width=0.26)],
          exit_pt=(0.72, -0.05), loops=[(0.26, 0.68, 0.15, 0.20)]),
        A("z_open", "открытая без петли (как 3)", 0.68,
          [P("smooth_spline", points=[(0.0, 0.0), (0.06, -0.85), (0.30, -1.0), (0.48, -0.78), (0.20, -0.52),
                                      (0.48, -0.32), (0.44, 0.0), (0.66, -0.22)])],
          exit_pt=(0.66, -0.22), tags=["no_descender"]),
        A("z_flat", "с плоским верхом и петлёй", 0.72,
          [P("smooth_spline", points=[(0.0, 0.0), (0.08, -0.96), (0.44, -0.96), (0.22, -0.52)], sharp={1, 2}),
           P("lower_loop", x0=0.22, y0=-0.52, x_bot=0.30, y_bot=0.85, x_exit=0.72, y_exit=-0.05, width=0.25)],
          exit_pt=(0.72, -0.05)),
    ])

    def i_strokes(sharp_bottom: bool = False) -> list[StrokeSpec]:
        r = 0.15 if sharp_bottom else 0.55
        return [
            _lead(0.20, -1.0),
            P("u_turn", x0=0.20, y_top=-1.0, xb=0.22, y_bot=0.0, x1=0.56, y_next=-1.0, roundness=r, up_taper=0.15),
            P("u_turn", x0=0.56, y_top=-1.0, xb=0.58, y_bot=0.0, x1=0.80, y_next=-0.28),
        ]

    put("и", "и строчная", [
        A("i_cursive", "прописная", 0.80, i_strokes(False), exit_pt=(0.80, -0.28)),
        A("i_sharp", "с острым низом", 0.78, i_strokes(True), exit_pt=(0.80, -0.28), tags=["angular"]),
        A("i_wide", "широкая размашистая", 0.94,
          [_lead(0.24, -1.0),
           P("u_turn", x0=0.24, y_top=-1.0, xb=0.26, y_bot=0.0, x1=0.66, y_next=-1.0, roundness=0.75, up_taper=0.15),
           P("u_turn", x0=0.66, y_top=-1.0, xb=0.68, y_bot=0.0, x1=0.94, y_next=-0.28, roundness=0.75)],
          exit_pt=(0.94, -0.28)),
    ])
    breve_post = [P("breve", role="diacritic", cx=0.38, cy=-1.24, w=0.22, depth=0.11)]
    put("й", "й строчная", [
        A("ii_cursive", "прописная с краткой", 0.80, i_strokes(False), post=breve_post, exit_pt=(0.80, -0.28)),
        A("ii_sharp", "острая с краткой", 0.78, i_strokes(True), post=breve_post, exit_pt=(0.80, -0.28)),
        A("ii_wide", "широкая с краткой", 0.94,
          [_lead(0.24, -1.0),
           P("u_turn", x0=0.24, y_top=-1.0, xb=0.26, y_bot=0.0, x1=0.66, y_next=-1.0, roundness=0.75, up_taper=0.15),
           P("u_turn", x0=0.66, y_top=-1.0, xb=0.68, y_bot=0.0, x1=0.94, y_next=-0.28, roundness=0.75)],
          post=[P("breve", role="diacritic", cx=0.44, cy=-1.24, w=0.24, depth=0.11)], exit_pt=(0.94, -0.28)),
    ])

    put("к", "к строчная", [
        A("k_cursive", "рукописная с петелькой", 0.84,
          [_lead(0.20, -1.0),
           P("down_retrace", x_top=0.20, y_top=-1.0, x_bot=0.22, y_bot=0.0, x_next_top=0.24, y_next_top=-0.52),
           P("smooth_spline", points=[(0.24, -0.52), (0.56, -0.96), (0.60, -0.78), (0.30, -0.46), (0.62, 0.0)], sharp={3}),
           P("u_turn", x0=0.62, y_top=-0.05, xb=0.63, y_bot=0.0, x1=0.84, y_next=-0.26)],
          exit_pt=(0.84, -0.26), loops=[(0.48, -0.68, 0.12, 0.16)]),
        A("k_print", "полупечатная", 0.84,
          [_lead(0.20, -1.0),
           P("line", p0=(0.20, -1.0), p1=(0.22, 0.0)),
           P("smooth_spline", points=[(0.60, -1.0), (0.25, -0.50), (0.64, 0.0)], sharp={1}),
           P("u_turn", x0=0.64, y_top=-0.05, xb=0.65, y_bot=0.0, x1=0.84, y_next=-0.24, roundness=0.25)],
          exit_pt=(0.84, -0.24), tags=["print_like"]),
        A("k_open", "быстрая открытая", 0.82,
          [_lead(0.20, -1.0),
           P("down_retrace", x_top=0.20, y_top=-1.0, x_bot=0.22, y_bot=0.0, x_next_top=0.25, y_next_top=-0.55),
           P("smooth_spline", points=[(0.25, -0.55), (0.58, -0.98), (0.32, -0.48), (0.64, 0.0)], sharp={1, 2}),
           P("u_turn", x0=0.64, y_top=-0.05, xb=0.65, y_bot=0.0, x1=0.84, y_next=-0.26)],
          exit_pt=(0.84, -0.26)),
    ])

    put("л", "л строчная", [
        A("l_hook", "с крючком и округлой вершиной", 0.82,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.34, y_apex=-1.0),
           P("smooth_spline", points=[(0.34, -1.0), (0.42, -1.02), (0.56, -0.30)], roundness=0.8),
           P("u_turn", x0=0.56, y_top=-0.30, xb=0.58, y_bot=0.0, x1=0.82, y_next=-0.28)],
          exit_pt=(0.82, -0.28), entry_type=AnchorType.HOOK, loops=[(0.10, 0.08, 0.09, 0.09)]),
        A("l_sharp", "с крючком и острой вершиной", 0.80,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.36, y_apex=-1.02, hook_size=0.9),
           P("u_turn", x0=0.36, y_top=-1.02, xb=0.56, y_bot=0.0, x1=0.80, y_next=-0.28, roundness=0.35)],
          exit_pt=(0.80, -0.28), entry_type=AnchorType.HOOK, tags=["angular"]),
        A("l_arc", "с плавной аркой", 0.84,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.30, y_apex=-0.92, hook_size=1.15),
           P("arch", x0=0.30, y0=-0.92, xl=0.36, xr=0.48, y_top=-1.02, x1=0.60, y1=0.0, roundness=0.95),
           P("u_turn", x0=0.60, y_top=-0.05, xb=0.60, y_bot=0.0, x1=0.84, y_next=-0.28, roundness=0.8)],
          exit_pt=(0.84, -0.28), entry_type=AnchorType.HOOK),
    ])

    put("м", "м строчная", [
        A("m_cursive", "с верхними уголками", 1.04,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.30, y_apex=-1.02),
           P("smooth_spline", points=[(0.30, -1.02), (0.40, -0.92), (0.46, -0.15)]),
           P("smooth_spline", points=[(0.46, -0.15), (0.47, 0.0), (0.56, -0.85), (0.64, -1.02)], sharp={1}),
           P("smooth_spline", points=[(0.64, -1.02), (0.74, -0.94), (0.80, -0.20)]),
           P("u_turn", x0=0.80, y_top=-0.20, xb=0.81, y_bot=0.0, x1=1.04, y_next=-0.28)],
          exit_pt=(1.04, -0.28), entry_type=AnchorType.HOOK),
        A("m_round", "округлая (арочная)", 1.08,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.28, y_apex=-0.92),
           P("u_turn", x0=0.28, y_top=-0.92, xb=0.46, y_bot=0.0, x1=0.64, y_next=-0.96, roundness=0.35),
           P("u_turn", x0=0.64, y_top=-0.96, xb=0.82, y_bot=0.0, x1=1.08, y_next=-0.28, roundness=0.65)],
          exit_pt=(1.08, -0.28), entry_type=AnchorType.HOOK),
        A("m_sharp", "угловатая компактная", 0.98,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.30, y_apex=-1.02, hook_size=0.85),
           P("smooth_spline", points=[(0.30, -1.02), (0.46, 0.0), (0.62, -1.02), (0.78, 0.0)], sharp={1, 2, 3}, roundness=0.1),
           P("u_turn", x0=0.78, y_top=-0.05, xb=0.79, y_bot=0.0, x1=0.98, y_next=-0.26, roundness=0.3)],
          exit_pt=(0.98, -0.26), entry_type=AnchorType.HOOK, tags=["angular"]),
    ])

    put("н", "н строчная", [
        A("n_cursive", "с горизонтальной перемычкой", 0.82,
          [_lead(0.20, -1.0),
           P("down_retrace", x_top=0.20, y_top=-1.0, x_bot=0.22, y_bot=0.0, x_next_top=0.24, y_next_top=-0.55),
           P("smooth_spline", points=[(0.24, -0.55), (0.38, -0.56), (0.50, -0.55), (0.56, -1.0)], sharp={2}, roundness=0.35),
           P("u_turn", x0=0.56, y_top=-1.0, xb=0.58, y_bot=0.0, x1=0.82, y_next=-0.28)],
          exit_pt=(0.82, -0.28)),
        A("n_print", "полупечатная (перекладина посередине)", 0.84,
          [_lead(0.20, -1.0),
           P("line", p0=(0.20, -1.0), p1=(0.22, 0.0)),
           P("u_turn", x0=0.56, y_top=-1.0, xb=0.58, y_bot=0.0, x1=0.84, y_next=-0.26, roundness=0.3)],
          post=[P("line", role="crossbar", p0=(0.21, -0.55), p1=(0.57, -0.55))],
          exit_pt=(0.84, -0.26), tags=["print_like"]),
        A("n_high", "быстрая с высокой аркой", 0.82,
          [_lead(0.20, -1.0),
           P("down_retrace", x_top=0.20, y_top=-1.0, x_bot=0.22, y_bot=0.0, x_next_top=0.25, y_next_top=-0.82),
           P("arch", x0=0.25, y0=-0.82, xl=0.32, xr=0.50, y_top=-0.96, x1=0.58, y1=0.0, roundness=0.85),
           P("u_turn", x0=0.58, y_top=-0.05, xb=0.59, y_bot=0.0, x1=0.82, y_next=-0.28)],
          exit_pt=(0.82, -0.28), tags=["fast"]),
    ])

    put("о", "о строчная", [
        A("o_upper", "с верхним соединением", 0.66,
          [P("oval", cx=0.30, cy=-0.50, rx=0.28, ry=0.50, start_deg=-55.0, sweep_deg=-332.0)],
          entry=(0.42, -0.92), entry_type=AnchorType.TOP,
          exit_pt=(0.53, -0.80), exit_type=AnchorType.UPPER),
        A("o_closed", "полностью замкнутая", 0.66,
          [P("oval", cx=0.30, cy=-0.50, rx=0.28, ry=0.50, start_deg=-65.0, sweep_deg=-352.0, roundness=0.75)],
          entry=(0.39, -0.94), entry_type=AnchorType.TOP,
          exit_pt=(0.40, -0.94), exit_type=AnchorType.UPPER),
        A("o_bottom", "с нижним выходом", 0.74,
          [P("oval", cx=0.29, cy=-0.50, rx=0.27, ry=0.50, start_deg=-60.0, sweep_deg=-295.0),
           P("u_turn", x0=0.55, y_top=-0.45, xb=0.55, y_bot=0.0, x1=0.76, y_next=-0.26)],
          entry=(0.40, -0.92), entry_type=AnchorType.TOP,
          exit_pt=(0.76, -0.26), tags=["fast"]),
    ])

    def p_strokes(r: float) -> list[StrokeSpec]:
        return [
            _lead(0.20, -1.0),
            P("down_retrace", x_top=0.20, y_top=-1.0, x_bot=0.22, y_bot=0.0, x_next_top=0.24, y_next_top=-1.0),
            P("arch", x0=0.24, y0=-1.0, xl=0.28, xr=0.54, y_top=-1.0, x1=0.58, y1=0.0, roundness=r),
            P("u_turn", x0=0.58, y_top=-0.05, xb=0.59, y_bot=0.0, x1=0.82, y_next=-0.28, roundness=max(0.3, r)),
        ]

    put("п", "п строчная", [
        A("p_round", "округлая арка", 0.82, p_strokes(0.85), exit_pt=(0.82, -0.28)),
        A("p_print", "полупечатная угловатая", 0.84, p_strokes(0.05), exit_pt=(0.82, -0.28), tags=["print_like"]),
        A("p_wave", "с мягкой волной сверху", 0.84,
          [_lead(0.20, -1.0),
           P("down_retrace", x_top=0.20, y_top=-1.0, x_bot=0.22, y_bot=0.0, x_next_top=0.24, y_next_top=-0.98),
           P("smooth_spline", points=[(0.24, -0.98), (0.42, -1.02), (0.58, -0.94), (0.59, 0.0)], sharp={3}),
           P("u_turn", x0=0.59, y_top=-0.05, xb=0.60, y_bot=0.0, x1=0.84, y_next=-0.28)],
          exit_pt=(0.84, -0.28)),
    ])

    put("р", "р строчная", [
        A("r_arc", "с округлой дугой", 0.80,
          [_lead(0.20, -1.0),
           P("down_retrace", x_top=0.20, y_top=-1.0, x_bot=0.20, y_bot=1.0, x_next_top=0.23, y_next_top=-0.98),
           P("arc", cx=0.36, cy=-0.62, rx=0.24, ry=0.36, start_deg=-115.0, sweep_deg=265.0, tilt_deg=5.0),
           P("u_turn", x0=0.26, y_top=-0.30, xb=0.54, y_bot=0.0, x1=0.80, y_next=-0.26)],
          exit_pt=(0.80, -0.26)),
        A("r_sharp", "с острой петлёй", 0.78,
          [_lead(0.20, -1.0),
           P("down_retrace", x_top=0.20, y_top=-1.0, x_bot=0.20, y_bot=0.98, x_next_top=0.23, y_next_top=-0.98),
           P("smooth_spline", points=[(0.23, -0.98), (0.58, -0.88), (0.25, -0.32)], sharp={1, 2}, roundness=0.15),
           P("u_turn", x0=0.25, y_top=-0.32, xb=0.52, y_bot=0.0, x1=0.78, y_next=-0.26)],
          exit_pt=(0.78, -0.26), tags=["angular"]),
        A("r_open", "с открытой дугой", 0.80,
          [_lead(0.20, -1.0),
           P("line", p0=(0.20, -1.0), p1=(0.20, 1.0)),
           P("arc", cx=0.36, cy=-0.62, rx=0.25, ry=0.37, start_deg=-110.0, sweep_deg=235.0, tilt_deg=5.0),
           P("u_turn", x0=0.40, y_top=-0.28, xb=0.56, y_bot=0.0, x1=0.80, y_next=-0.26)],
          exit_pt=(0.80, -0.26), tags=["fast"]),
    ])

    put("с", "с строчная", [
        A("c_knot", "с верхним узелком", 0.70,
          [_lead(0.44, -0.86),
           P("arc", cx=0.50, cy=-0.84, rx=0.07, ry=0.07, start_deg=-40.0, sweep_deg=-310.0),
           P("arc", cx=0.30, cy=-0.50, rx=0.28, ry=0.50, start_deg=-48.0, sweep_deg=-262.0, tilt_deg=6.0, overshoot=0.03),
           P("smooth_spline", points=[(0.50, -0.13), (0.60, -0.12), (0.72, -0.28)])],
          exit_pt=(0.72, -0.28), loops=[(0.50, -0.84, 0.06, 0.06)]),
        A("c_plain", "чистый полуовал", 0.68,
          [_lead(0.46, -0.86),
           P("arc", cx=0.29, cy=-0.50, rx=0.28, ry=0.50, start_deg=-45.0, sweep_deg=-265.0, tilt_deg=6.0, overshoot=0.03),
           P("smooth_spline", points=[(0.49, -0.12), (0.58, -0.10), (0.70, -0.26)])],
          exit_pt=(0.70, -0.26)),
        A("c_upper", "с верхним выходом", 0.68,
          [_lead(0.46, -0.86),
           P("arc", cx=0.29, cy=-0.50, rx=0.28, ry=0.50, start_deg=-45.0, sweep_deg=-220.0, tilt_deg=6.0, overshoot=0.03)],
          exit_pt=(0.56, -0.40), exit_type=AnchorType.UPPER, tags=["fast"]),
    ])

    put("т", "т строчная", [
        A("t_cursive_m", "классическая рукописная «m»", 1.04,
          [_lead(0.18, -1.0),
           P("down_retrace", x_top=0.18, y_top=-1.0, x_bot=0.20, y_bot=0.0, x_next_top=0.40, y_next_top=-1.0),
           P("down_retrace", x_top=0.40, y_top=-1.0, x_bot=0.50, y_bot=0.0, x_next_top=0.66, y_next_top=-1.0),
           P("u_turn", x0=0.66, y_top=-1.0, xb=0.80, y_bot=0.0, x1=1.04, y_next=-0.28)],
          exit_pt=(1.04, -0.28), tags=["school"]),
        A("t_bar", "трёхарочная с перекладиной", 1.06,
          [_lead(0.18, -0.92),
           P("u_turn", x0=0.18, y_top=-0.92, xb=0.22, y_bot=0.0, x1=0.44, y_next=-0.90),
           P("u_turn", x0=0.44, y_top=-0.90, xb=0.50, y_bot=0.0, x1=0.72, y_next=-0.90),
           P("u_turn", x0=0.72, y_top=-0.90, xb=0.78, y_bot=0.0, x1=1.06, y_next=-0.28)],
          post=[P("smooth_spline", role="crossbar", points=[(0.10, -1.02), (0.50, -1.04), (0.86, -1.0)])],
          exit_pt=(1.06, -0.28), tags=["crossbar"]),
        A("t_high", "высокая с верхней аркой", 1.04,
          [_lead(0.20, -1.12),
           P("down_retrace", x_top=0.20, y_top=-1.12, x_bot=0.22, y_bot=0.0, x_next_top=0.24, y_next_top=-1.12),
           P("arch", x0=0.24, y0=-1.12, xl=0.30, xr=0.74, y_top=-1.14, x1=0.80, y1=0.0, roundness=0.65),
           P("u_turn", x0=0.80, y_top=-0.05, xb=0.81, y_bot=0.0, x1=1.04, y_next=-0.28)],
          post=[P("line", role="detail", p0=(0.52, -1.12), p1=(0.52, 0.0))],
          exit_pt=(1.04, -0.28), tags=["tall"]),
    ])

    put("у", "у строчная", [
        A("y_loop", "с нижней петлёй", 0.82,
          [_lead(0.18, -1.0),
           P("u_turn", x0=0.18, y_top=-1.0, xb=0.20, y_bot=0.0, x1=0.48, y_next=-0.98, up_taper=0.15),
           P("lower_loop", x0=0.48, y0=-0.98, x_bot=0.38, y_bot=1.04, x_exit=0.82, y_exit=-0.06, width=0.28)],
          exit_pt=(0.82, -0.06), loops=[(0.34, 0.80, 0.16, 0.24)]),
        A("y_straight", "с прямым хвостом", 0.62,
          [_lead(0.18, -1.0),
           P("u_turn", x0=0.18, y_top=-1.0, xb=0.20, y_bot=0.0, x1=0.50, y_next=-1.0, up_taper=0.15),
           P("smooth_spline", points=[(0.50, -1.0), (0.40, 0.10), (0.26, 1.02), (0.18, 0.98)], sharp={2})],
          exit_pt=(0.18, 0.98), exit_type=AnchorType.NONE, lig=False, tags=["straight_tail"]),
        A("y_open", "с открытым крючком внизу", 0.80,
          [_lead(0.18, -1.0),
           P("u_turn", x0=0.18, y_top=-1.0, xb=0.20, y_bot=0.0, x1=0.48, y_next=-0.98, up_taper=0.15),
           P("smooth_spline", points=[(0.48, -0.98), (0.42, 0.30), (0.30, 0.98), (0.22, 0.88), (0.48, 0.20), (0.78, -0.06)])],
          exit_pt=(0.78, -0.06), tags=["no_loop"]),
    ])

    put("ф", "ф строчная", [
        A("f_loops", "с верхней и нижней петлями", 0.92,
          [P("oval", cx=0.42, cy=-0.50, rx=0.30, ry=0.50, start_deg=-90.0, sweep_deg=-358.0),
           P("upper_loop", x0=0.42, y0=-1.0, x_top=0.46, y_top=-2.02, x_join=0.43, y_join=-0.95, width=0.24),
           P("lower_loop", x0=0.43, y0=-0.95, x_bot=0.40, y_bot=1.0, x_exit=0.90, y_exit=-0.10, width=0.22)],
          entry=(0.42, -1.0), entry_type=AnchorType.TOP,
          exit_pt=(0.90, -0.10), loops=[(0.43, -1.72, 0.15, 0.26), (0.37, 0.78, 0.13, 0.22)]),
        A("f_print", "полупечатная двухштриховая", 0.90,
          [P("line", p0=(0.42, -2.0), p1=(0.40, 1.0)),
           P("oval", cx=0.42, cy=-0.50, rx=0.32, ry=0.50, start_deg=-60.0, sweep_deg=-335.0)],
          entry=(0.42, -2.0), entry_type=AnchorType.TOP,
          exit_pt=(0.68, -0.82), exit_type=AnchorType.UPPER, tags=["print_like"]),
        A("f_fast", "быстрая без верхней петли", 0.90,
          [P("oval", cx=0.42, cy=-0.50, rx=0.30, ry=0.50, start_deg=-90.0, sweep_deg=-355.0),
           P("smooth_spline", points=[(0.42, -1.0), (0.50, -1.85), (0.44, -1.95), (0.41, -0.50), (0.36, 0.95)], sharp={2}),
           P("smooth_spline", points=[(0.36, 0.95), (0.30, 0.85), (0.58, 0.10), (0.88, -0.10)])],
          entry=(0.42, -1.0), entry_type=AnchorType.TOP,
          exit_pt=(0.88, -0.10)),
    ])

    put("х", "х строчная", [
        A("x_two_curve", "два полуовала (штрих в конце слова)", 0.78,
          [_lead(0.14, -1.0),
           P("smooth_spline", points=[(0.14, -1.0), (0.42, -0.50), (0.58, 0.0)], roundness=0.85),
           P("u_turn", x0=0.58, y_top=-0.05, xb=0.59, y_bot=0.0, x1=0.78, y_next=-0.26)],
          post=[P("smooth_spline", role="crossbar", points=[(0.60, -1.0), (0.34, -0.50), (0.12, 0.0)], roundness=0.85)],
          exit_pt=(0.78, -0.26)),
        A("x_angular", "угловатая (крест)", 0.76,
          [_lead(0.14, -1.0),
           P("smooth_spline", points=[(0.14, -1.0), (0.60, 0.0)], roundness=0.2),
           P("u_turn", x0=0.60, y_top=-0.05, xb=0.61, y_bot=0.0, x1=0.78, y_next=-0.24, roundness=0.3)],
          post=[P("line", role="crossbar", p0=(0.60, -1.0), p1=(0.12, 0.0))],
          exit_pt=(0.78, -0.24), tags=["angular"]),
        A("x_loop", "слитная с центральной петлёй", 0.80,
          [_lead(0.14, -1.0),
           P("smooth_spline", points=[(0.14, -1.0), (0.44, -0.45), (0.36, -0.55), (0.60, -1.0), (0.32, -0.48), (0.14, 0.0),
                                      (0.40, -0.35), (0.60, 0.0)], sharp={3, 5}),
           P("u_turn", x0=0.60, y_top=-0.05, xb=0.61, y_bot=0.0, x1=0.80, y_next=-0.26)],
          exit_pt=(0.80, -0.26)),
    ])

    put("ц", "ц строчная", [
        A("ts_loop", "с петелькой-хвостом", 0.94,
          [_lead(0.20, -1.0),
           P("u_turn", x0=0.20, y_top=-1.0, xb=0.22, y_bot=0.0, x1=0.56, y_next=-1.0, up_taper=0.15),
           P("u_turn", x0=0.56, y_top=-1.0, xb=0.58, y_bot=0.0, x1=0.72, y_next=-0.30),
           P("lower_loop", x0=0.72, y0=-0.30, x_bot=0.78, y_bot=0.68, x_exit=0.94, y_exit=-0.05, width=0.18)],
          exit_pt=(0.94, -0.05), loops=[(0.75, 0.50, 0.10, 0.16)]),
        A("ts_hook", "с открытым хвостиком", 0.90,
          [_lead(0.20, -1.0),
           P("u_turn", x0=0.20, y_top=-1.0, xb=0.22, y_bot=0.0, x1=0.56, y_next=-1.0, up_taper=0.15),
           P("u_turn", x0=0.56, y_top=-1.0, xb=0.58, y_bot=0.0, x1=0.74, y_next=-0.35),
           P("smooth_spline", points=[(0.74, -0.35), (0.80, 0.55), (0.68, 0.55), (0.90, -0.05)])],
          exit_pt=(0.90, -0.05)),
        A("ts_sharp", "угловатая", 0.92,
          [_lead(0.20, -1.0),
           P("u_turn", x0=0.20, y_top=-1.0, xb=0.22, y_bot=0.0, x1=0.56, y_next=-1.0, roundness=0.15, up_taper=0.15),
           P("u_turn", x0=0.56, y_top=-1.0, xb=0.58, y_bot=0.0, x1=0.74, y_next=-0.35, roundness=0.15),
           P("lower_loop", x0=0.74, y0=-0.35, x_bot=0.78, y_bot=0.62, x_exit=0.92, y_exit=-0.05, width=0.14)],
          exit_pt=(0.92, -0.05), tags=["angular"]),
    ])

    put("ч", "ч строчная", [
        A("ch_round", "чаша с плечиком на полувысоте", 0.80,
          [_lead(0.16, -0.98),
           P("smooth_spline", points=[(0.16, -0.98), (0.18, -0.56), (0.34, -0.52), (0.52, -0.56)], roundness=0.75),
           P("smooth_spline", points=[(0.52, -0.56), (0.55, -1.0)], sharp={0}, roundness=0.3),
           P("u_turn", x0=0.55, y_top=-1.0, xb=0.58, y_bot=0.0, x1=0.80, y_next=-0.28)],
          exit_pt=(0.80, -0.28)),
        A("ch_angular", "угловатая полупечатная", 0.80,
          [_lead(0.16, -1.0),
           P("smooth_spline", points=[(0.16, -1.0), (0.18, -0.52), (0.54, -0.52)], sharp={1, 2}, roundness=0.2),
           P("u_turn", x0=0.55, y_top=-1.02, xb=0.58, y_bot=0.0, x1=0.80, y_next=-0.26, roundness=0.3)],
          exit_pt=(0.80, -0.26), tags=["print_like"]),
        A("ch_wave", "быстрая волнистая", 0.78,
          [_lead(0.16, -0.92),
           P("smooth_spline", points=[(0.16, -0.92), (0.28, -0.58), (0.54, -0.98)]),
           P("u_turn", x0=0.54, y_top=-0.98, xb=0.55, y_bot=0.0, x1=0.78, y_next=-0.28)],
          exit_pt=(0.78, -0.28), tags=["fast"]),
    ])

    def sh_strokes(r: float) -> list[StrokeSpec]:
        return [
            _lead(0.18, -1.0),
            P("u_turn", x0=0.18, y_top=-1.0, xb=0.20, y_bot=0.0, x1=0.44, y_next=-1.0, roundness=r, up_taper=0.12),
            P("u_turn", x0=0.44, y_top=-1.0, xb=0.46, y_bot=0.0, x1=0.72, y_next=-1.0, roundness=r, up_taper=0.12),
            P("u_turn", x0=0.72, y_top=-1.0, xb=0.74, y_bot=0.0, x1=0.98, y_next=-0.28, roundness=max(0.4, r)),
        ]

    put("ш", "ш строчная", [
        A("sh_cursive", "прописная трёхарочная", 0.98, sh_strokes(0.55), exit_pt=(0.98, -0.28)),
        A("sh_retrace", "слитная с возвратами (как т)", 1.00,
          [_lead(0.18, -1.0),
           P("down_retrace", x_top=0.18, y_top=-1.0, x_bot=0.20, y_bot=0.0, x_next_top=0.42, y_next_top=-1.0),
           P("down_retrace", x_top=0.42, y_top=-1.0, x_bot=0.46, y_bot=0.0, x_next_top=0.70, y_next_top=-1.0),
           P("u_turn", x0=0.70, y_top=-1.0, xb=0.76, y_bot=0.0, x1=1.00, y_next=-0.28)],
          exit_pt=(1.00, -0.28)),
        A("sh_sharp", "с острыми низами", 0.96, sh_strokes(0.10), exit_pt=(0.98, -0.28), tags=["angular"]),
    ])

    put("щ", "щ строчная", [
        A("sch_loop", "с петелькой-хвостом", 1.14,
          [_lead(0.18, -1.0),
           P("u_turn", x0=0.18, y_top=-1.0, xb=0.20, y_bot=0.0, x1=0.42, y_next=-1.0, up_taper=0.12),
           P("u_turn", x0=0.42, y_top=-1.0, xb=0.44, y_bot=0.0, x1=0.68, y_next=-1.0, up_taper=0.12),
           P("u_turn", x0=0.68, y_top=-1.0, xb=0.70, y_bot=0.0, x1=0.88, y_next=-0.30),
           P("lower_loop", x0=0.88, y0=-0.30, x_bot=0.94, y_bot=0.68, x_exit=1.14, y_exit=-0.05, width=0.18)],
          exit_pt=(1.14, -0.05), loops=[(0.91, 0.50, 0.10, 0.16)]),
        A("sch_hook", "с открытым хвостиком", 1.10,
          [*sh_strokes(0.55)[:-1],
           P("u_turn", x0=0.72, y_top=-1.0, xb=0.74, y_bot=0.0, x1=0.90, y_next=-0.35),
           P("smooth_spline", points=[(0.90, -0.35), (0.96, 0.55), (0.84, 0.55), (1.10, -0.05)])],
          exit_pt=(1.10, -0.05)),
        A("sch_sharp", "угловатая с хвостом", 1.12,
          [*sh_strokes(0.10)[:-1],
           P("u_turn", x0=0.72, y_top=-1.0, xb=0.74, y_bot=0.0, x1=0.90, y_next=-0.35, roundness=0.15),
           P("lower_loop", x0=0.90, y0=-0.35, x_bot=0.94, y_bot=0.64, x_exit=1.12, y_exit=-0.05, width=0.15)],
          exit_pt=(1.12, -0.05), tags=["angular"]),
    ])

    hard_sign_body = [
        _lead(0.22, -1.0),
        P("smooth_spline", points=[(0.22, -1.0), (0.24, -0.45), (0.50, -0.42), (0.50, -0.05), (0.24, -0.05)], roundness=0.65),
        P("u_turn", x0=0.24, y_top=-0.05, xb=0.54, y_bot=0.0, x1=0.74, y_next=-0.26),
    ]
    put("ъ", "ъ твёрдый знак", [
        A("hard_tick", "с верхней чертой", 0.76, hard_sign_body,
          post=[P("line", role="crossbar", p0=(0.02, -1.0), p1=(0.30, -1.0))], exit_pt=(0.74, -0.26)),
        A("hard_arch", "с арочным верхом", 0.78,
          [P("arch", x0=0.0, y0=0.0, xl=0.10, xr=0.24, y_top=-1.02, x1=0.25, y1=-0.45, roundness=0.6),
           P("smooth_spline", points=[(0.25, -0.45), (0.52, -0.42), (0.52, -0.05), (0.25, -0.05)]),
           P("u_turn", x0=0.25, y_top=-0.05, xb=0.56, y_bot=0.0, x1=0.78, y_next=-0.26)],
          exit_pt=(0.78, -0.26)),
    ])
    put("ы", "ы строчная", [
        A("yeri_cursive", "прописная", 1.06,
          [_lead(0.20, -1.0),
           P("smooth_spline", points=[(0.20, -1.0), (0.22, -0.45), (0.48, -0.42), (0.48, -0.05), (0.22, -0.05)], roundness=0.65),
           P("u_turn", x0=0.22, y_top=-0.05, xb=0.48, y_bot=0.0, x1=0.76, y_next=-1.0, up_taper=0.12),
           P("u_turn", x0=0.76, y_top=-1.0, xb=0.80, y_bot=0.0, x1=1.06, y_next=-0.28)],
          exit_pt=(1.06, -0.28)),
        A("yeri_two_stroke", "двухштриховая", 1.04,
          [_lead(0.20, -1.0),
           P("smooth_spline", points=[(0.20, -1.0), (0.22, -0.45), (0.48, -0.42), (0.48, -0.05), (0.22, -0.05)]),
           P("smooth_spline", points=[(0.22, -0.05), (0.44, 0.0), (0.58, -0.25)]),
           P("u_turn", x0=0.78, y_top=-1.0, xb=0.80, y_bot=0.0, x1=1.04, y_next=-0.28)],
          exit_pt=(1.04, -0.28)),
    ])
    put("ь", "ь мягкий знак", [
        A("soft_cursive", "прописная", 0.72,
          [_lead(0.20, -1.0),
           P("smooth_spline", points=[(0.20, -1.0), (0.22, -0.45), (0.48, -0.42), (0.48, -0.05), (0.22, -0.05)], roundness=0.65),
           P("u_turn", x0=0.22, y_top=-0.05, xb=0.50, y_bot=0.0, x1=0.72, y_next=-0.26)],
          exit_pt=(0.72, -0.26)),
        A("soft_sharp", "с угловатым животиком", 0.70,
          [_lead(0.20, -1.0),
           P("smooth_spline", points=[(0.20, -1.0), (0.22, -0.45), (0.48, -0.40), (0.46, 0.0), (0.22, -0.05)], sharp={4}, roundness=0.25),
           P("u_turn", x0=0.22, y_top=-0.05, xb=0.50, y_bot=0.0, x1=0.70, y_next=-0.26, roundness=0.3)],
          exit_pt=(0.70, -0.26), tags=["angular"]),
    ])

    put("э", "э строчная", [
        A("e_rev_continuous", "слитная со средней чертой", 0.74,
          [_lead(0.14, -0.86),
           P("arc", cx=0.36, cy=-0.50, rx=0.28, ry=0.50, start_deg=-135.0, sweep_deg=135.0, overshoot=0.0),
           P("line", p0=(0.64, -0.50), p1=(0.30, -0.50)),
           P("line", p0=(0.30, -0.50), p1=(0.64, -0.50)),
           P("arc", cx=0.36, cy=-0.50, rx=0.28, ry=0.50, start_deg=0.0, sweep_deg=132.0, overshoot=0.03),
           P("smooth_spline", points=[(0.16, -0.13), (0.42, 0.0), (0.72, -0.24)])],
          exit_pt=(0.72, -0.24)),
        A("e_rev_post", "с чертой в конце слова", 0.74,
          [_lead(0.14, -0.86),
           P("arc", cx=0.36, cy=-0.50, rx=0.28, ry=0.50, start_deg=-135.0, sweep_deg=268.0, overshoot=0.03),
           P("smooth_spline", points=[(0.16, -0.13), (0.42, 0.0), (0.72, -0.24)])],
          post=[P("line", role="crossbar", p0=(0.64, -0.50), p1=(0.28, -0.50))],
          exit_pt=(0.72, -0.24)),
        A("e_rev_open", "широкая открытая", 0.78,
          [_lead(0.12, -0.84),
           P("arc", cx=0.38, cy=-0.50, rx=0.30, ry=0.50, start_deg=-130.0, sweep_deg=125.0, overshoot=0.0),
           P("smooth_spline", points=[(0.68, -0.50), (0.30, -0.48), (0.68, -0.50)], sharp={1}),
           P("arc", cx=0.38, cy=-0.50, rx=0.30, ry=0.50, start_deg=0.0, sweep_deg=128.0, overshoot=0.03),
           P("smooth_spline", points=[(0.17, -0.14), (0.45, 0.0), (0.76, -0.24)])],
          exit_pt=(0.76, -0.24)),
    ])

    put("ю", "ю строчная", [
        A("yu_upper", "с верхним выходом из овала", 1.10,
          [_lead(0.16, -1.0),
           P("down_retrace", x_top=0.16, y_top=-1.0, x_bot=0.18, y_bot=0.0, x_next_top=0.20, y_next_top=-0.50),
           P("smooth_spline", points=[(0.20, -0.50), (0.36, -0.55), (0.51, -0.85)]),
           P("oval", cx=0.74, cy=-0.50, rx=0.30, ry=0.50, start_deg=-135.0, sweep_deg=-275.0)],
          exit_pt=(0.98, -0.79), exit_type=AnchorType.UPPER),
        A("yu_bottom", "с нижним выходом", 1.14,
          [_lead(0.16, -1.0),
           P("down_retrace", x_top=0.16, y_top=-1.0, x_bot=0.18, y_bot=0.0, x_next_top=0.20, y_next_top=-0.50),
           P("smooth_spline", points=[(0.20, -0.50), (0.38, -0.52), (0.52, -0.85)]),
           P("oval", cx=0.74, cy=-0.50, rx=0.30, ry=0.50, start_deg=-135.0, sweep_deg=-225.0),
           P("u_turn", x0=1.02, y_top=-0.40, xb=1.00, y_bot=0.0, x1=1.16, y_next=-0.26)],
          exit_pt=(1.16, -0.26)),
        A("yu_loop", "с петелькой на перемычке", 1.12,
          [_lead(0.16, -1.0),
           P("down_retrace", x_top=0.16, y_top=-1.0, x_bot=0.18, y_bot=0.0, x_next_top=0.20, y_next_top=-0.55),
           P("smooth_spline", points=[(0.20, -0.55), (0.40, -0.62), (0.44, -0.42), (0.52, -0.85)]),
           P("oval", cx=0.75, cy=-0.50, rx=0.30, ry=0.50, start_deg=-135.0, sweep_deg=-275.0)],
          exit_pt=(0.99, -0.79), exit_type=AnchorType.UPPER, loops=[(0.42, -0.52, 0.06, 0.10)]),
    ])

    put("я", "я строчная", [
        A("ya_two_stroke", "с крючком, замкнутой чашей и ножкой", 0.84,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.28, y_apex=-1.0),
           P("arc", cx=0.40, cy=-0.73, rx=0.22, ry=0.27, start_deg=-118.0, sweep_deg=255.0),
           P("smooth_spline", points=[(0.28, -0.52), (0.18, -0.25), (0.08, 0.0)], roundness=0.35),
           P("smooth_spline", points=[(0.58, -0.56), (0.60, -0.25), (0.61, 0.0)]),
           P("u_turn", x0=0.61, y_top=-0.05, xb=0.62, y_bot=0.0, x1=0.84, y_next=-0.28)],
          exit_pt=(0.84, -0.28), entry_type=AnchorType.HOOK),
        A("ya_one_stroke", "слитная одним росчерком", 0.84,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.28, y_apex=-1.0),
           P("arc", cx=0.40, cy=-0.73, rx=0.22, ry=0.27, start_deg=-118.0, sweep_deg=250.0),
           P("smooth_spline", points=[(0.30, -0.52), (0.10, 0.0), (0.38, 0.01), (0.61, 0.0)], sharp={1}),
           P("u_turn", x0=0.61, y_top=-0.05, xb=0.62, y_bot=0.0, x1=0.84, y_next=-0.28)],
          exit_pt=(0.84, -0.28), entry_type=AnchorType.HOOK, tags=["one_stroke"]),
        A("ya_loop_leg", "с петелькой на ножке", 0.84,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.28, y_apex=-1.0, hook_size=0.9),
           P("arc", cx=0.40, cy=-0.73, rx=0.22, ry=0.27, start_deg=-118.0, sweep_deg=235.0),
           P("smooth_spline", points=[(0.40, -0.48), (0.16, -0.50), (0.10, -0.06), (0.28, 0.0), (0.61, 0.0)]),
           P("u_turn", x0=0.61, y_top=-0.05, xb=0.62, y_bot=0.0, x1=0.84, y_next=-0.28)],
          exit_pt=(0.84, -0.28), entry_type=AnchorType.HOOK),
    ])

    return g


def build_cyrillic_uppercase() -> dict[str, GlyphEntry]:
    g: dict[str, GlyphEntry] = {}

    def put(ch: str, name: str, allos: list[AllographDef]) -> None:
        g[ch] = GlyphEntry(char=ch, name=name, default_allograph=allos[0].id, allographs=allos)

    put("А", "А прописная", [
        A("Ac_arch", "арочная с входным крючком", 1.42,
          [P("smooth_spline", points=[(0.0, -0.35), (0.08, 0.0), (0.34, -1.20), (0.60, -2.02)], roundness=0.55),
           P("arch", x0=0.60, y0=-2.02, xl=0.64, xr=0.74, y_top=-2.06, x1=1.18, y1=0.0, roundness=0.75),
           P("u_turn", x0=1.18, y_top=-0.05, xb=1.20, y_bot=0.0, x1=1.42, y_next=-0.28)],
          post=[P("smooth_spline", role="crossbar", points=[(0.28, -0.72), (0.62, -0.78), (0.96, -0.72)])],
          entry=(0.0, -0.35), entry_type=AnchorType.TOP, exit_pt=(1.42, -0.28), lower=False, lig=False),
        A("Ac_print", "полупечатная с перекладиной", 1.40,
          [P("smooth_spline", points=[(0.05, 0.0), (0.62, -2.05), (1.18, 0.0)], sharp={1}, roundness=0.15),
           P("u_turn", x0=1.18, y_top=-0.05, xb=1.20, y_bot=0.0, x1=1.40, y_next=-0.28, roundness=0.3)],
          post=[P("line", role="crossbar", p0=(0.28, -0.75), p1=(0.94, -0.75))],
          entry=(0.05, 0.0), entry_type=AnchorType.TOP, exit_pt=(1.40, -0.28), lower=False, lig=False, tags=["print_like"]),
        A("Ac_loop", "прописная школьная (овал + высокая ножка)", 1.35,
          [P("oval", cx=0.42, cy=-0.55, rx=0.38, ry=0.55, start_deg=-65.0, sweep_deg=-300.0),
           P("smooth_spline", points=[(0.72, -2.05), (0.82, -1.0), (0.88, 0.0)], roundness=0.4),
           P("u_turn", x0=0.88, y_top=-0.05, xb=0.90, y_bot=0.0, x1=1.35, y_next=-0.30)],
          entry=(0.58, -1.02), entry_type=AnchorType.TOP, exit_pt=(1.35, -0.30), lower=False, lig=False, tags=["school"]),
    ])

    put("Б", "Б прописная", [
        A("Bc_print", "с полной левой стойкой", 1.32,
          [P("smooth_spline", points=[(0.98, -1.98), (0.20, -2.02), (0.22, 0.0)], sharp={1}),
           P("line", p0=(0.22, 0.0), p1=(0.22, -1.05)),
           P("arc", cx=0.56, cy=-0.53, rx=0.45, ry=0.52, start_deg=-178.0, sweep_deg=335.0, overshoot=0.02),
           P("u_turn", x0=0.24, y_top=-0.12, xb=0.96, y_bot=0.0, x1=1.32, y_next=-0.28)],
          entry=(0.98, -1.98), entry_type=AnchorType.TOP, exit_pt=(1.32, -0.28), lower=False, lig=False),
        A("Bc_cursive", "курсивная с волной сверху", 1.34,
          [P("smooth_spline", points=[(0.05, -1.80), (0.25, -2.05), (0.98, -1.98), (0.20, -1.95), (0.22, 0.0), (0.23, -1.05)]),
           P("arc", cx=0.56, cy=-0.53, rx=0.44, ry=0.52, start_deg=-178.0, sweep_deg=330.0, overshoot=0.02),
           P("u_turn", x0=0.25, y_top=-0.12, xb=0.98, y_bot=0.0, x1=1.34, y_next=-0.28)],
          entry=(0.05, -1.80), entry_type=AnchorType.TOP, exit_pt=(1.34, -0.28), lower=False, lig=False),
    ])

    put("В", "В прописная", [
        A("Vc_cursive", "курсивная с верхней петлёй и левой стойкой", 1.30,
          [P("upper_loop", x0=0.0, y0=-1.0, x_top=0.30, y_top=-2.10, x_join=0.20, y_join=-1.05, width=0.24),
           P("down_retrace", x_top=0.20, y_top=-1.95, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-1.95),
           P("smooth_spline", points=[(0.26, -1.95), (0.90, -1.95), (0.92, -1.45), (0.26, -1.05)], roundness=0.7),
           P("smooth_spline", points=[(0.26, -1.05), (1.02, -1.00), (1.04, -0.40), (0.70, 0.0), (0.26, -0.05)], roundness=0.7),
           P("u_turn", x0=0.26, y_top=-0.05, xb=0.95, y_bot=0.0, x1=1.30, y_next=-0.28)],
          entry=(0.0, -1.1), entry_type=AnchorType.TOP, exit_pt=(1.30, -0.28), lower=False),
        A("Vc_print", "полупечатная", 1.28,
          [P("down_retrace", x_top=0.20, y_top=-2.05, x_bot=0.22, y_bot=0.0, x_next_top=0.22, y_next_top=-2.0),
           P("smooth_spline", points=[(0.22, -2.0), (0.90, -1.95), (0.88, -1.45), (0.25, -1.05)], roundness=0.45),
           P("smooth_spline", points=[(0.25, -1.05), (1.00, -1.0), (1.02, -0.40), (0.70, 0.0), (0.25, -0.05)], roundness=0.45),
           P("u_turn", x0=0.25, y_top=-0.05, xb=0.95, y_bot=0.0, x1=1.28, y_next=-0.28)],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.28, -0.28), lower=False, tags=["print_like"]),
        A("Vc_open", "быстрая с открытым низом", 1.28,
          [P("line", p0=(0.20, -2.05), p1=(0.22, 0.0)),
           P("smooth_spline", points=[(0.20, -2.0), (0.90, -1.95), (0.88, -1.45), (0.24, -1.05),
                                      (1.00, -1.0), (1.00, -0.35), (0.80, 0.0), (1.28, -0.26)])],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.28, -0.26), lower=False),
    ])

    put("Г", "Г прописная", [
        A("Gc_print", "угловатая", 1.15,
          [P("smooth_spline", points=[(1.00, -1.95), (0.20, -2.05), (0.24, 0.0)], sharp={1}),
           P("smooth_spline", points=[(0.24, 0.0), (0.45, -0.05), (0.65, -0.30)])],
          entry=(1.00, -1.95), entry_type=AnchorType.TOP, exit_pt=(0.65, -0.30), lower=False, lig=False),
        A("Gc_wave", "курсивная волнистая", 1.15,
          [P("smooth_spline", points=[(0.05, -1.80), (0.30, -2.05), (1.00, -1.95), (0.24, -2.0), (0.28, 0.0), (0.65, -0.28)])],
          entry=(0.05, -1.80), entry_type=AnchorType.TOP, exit_pt=(0.65, -0.28), lower=False, lig=False),
    ])

    put("Д", "Д прописная", [
        A("Dc_cursive", "курсивная (большой овал с петлёй)", 1.40,
          [P("oval", cx=0.55, cy=-0.95, rx=0.48, ry=0.95, start_deg=-65.0, sweep_deg=-280.0),
           P("lower_loop", x0=1.0, y0=-1.10, x_bot=0.80, y_bot=1.0, x_exit=1.40, y_exit=-0.05, width=0.32)],
          entry=(0.80, -1.80), entry_type=AnchorType.TOP, exit_pt=(1.40, -0.05), lower=False),
        A("Dc_print", "полупечатная с ножками", 1.45,
          [P("smooth_spline", points=[(0.02, 0.35), (0.12, 0.32), (0.28, -0.20), (0.42, -2.0), (1.12, -2.0), (1.15, -0.20)],
            sharp={3, 4}, roundness=0.35),
           P("smooth_spline", points=[(1.15, -0.20), (1.18, 0.35), (1.32, 0.32), (1.45, -0.05)])],
          post=[P("line", role="detail", p0=(0.12, -0.20), p1=(1.15, -0.20))],
          entry=(0.02, 0.35), entry_type=AnchorType.TOP, exit_pt=(1.45, -0.05), lower=False, lig=False, tags=["print_like"]),
        A("Dc_arch", "арочная с широкой базой", 1.45,
          [P("smooth_spline", points=[(0.05, 0.30), (0.30, -0.50), (0.50, -2.0), (1.10, -2.0), (1.20, -0.30)], sharp={2, 3}, roundness=0.5),
           P("smooth_spline", points=[(0.05, 0.30), (0.60, 0.15), (1.20, 0.30), (1.45, -0.05)])],
          entry=(0.05, 0.30), entry_type=AnchorType.TOP, exit_pt=(1.45, -0.05), lower=False, lig=False),
    ])

    put("Е", "Е прописная", [
        A("Ec_spine", "со сплошной спинкой", 1.25,
          [P("smooth_spline", points=[(1.00, -2.0), (0.20, -2.02), (0.24, -1.02), (0.85, -1.02), (0.25, -1.0), (0.28, 0.0), (1.05, 0.0)],
            sharp={1, 3, 4}, roundness=0.35),
           P("smooth_spline", points=[(1.05, 0.0), (1.25, -0.25)])],
          entry=(1.00, -2.0), entry_type=AnchorType.TOP, exit_pt=(1.25, -0.25), lower=False, lig=False),
        A("Ec_cursive", "курсивная (как большая е с петлёй)", 1.15,
          [P("e_loop", x0=0.10, y0=0.0, scale=1.85, loop_openness=0.65)],
          entry=(0.10, 0.0), entry_type=AnchorType.TOP, exit_pt=(1.20, -0.40), lower=False, lig=False),
    ])
    put("Ё", "Ё прописная", [
        A("Yoc_spine", "Е с двумя точками", 1.25,
          [P("smooth_spline", points=[(1.00, -2.0), (0.20, -2.02), (0.24, -1.02), (0.85, -1.02), (0.25, -1.0), (0.28, 0.0), (1.05, 0.0)],
            sharp={1, 3, 4}, roundness=0.35),
           P("smooth_spline", points=[(1.05, 0.0), (1.25, -0.25)])],
          post=[P("dot", role="diacritic", cx=0.40, cy=-2.32, r=0.065),
                P("dot", role="diacritic", cx=0.72, cy=-2.32, r=0.065)],
          entry=(1.00, -2.0), entry_type=AnchorType.TOP, exit_pt=(1.25, -0.25), lower=False, lig=False),
    ])

    put("Ж", "Ж прописная", [
        A("Zhc_print", "трёхштриховая", 1.65,
          [P("line", p0=(0.80, -2.05), p1=(0.82, 0.0)),
           P("smooth_spline", points=[(0.08, -2.0), (0.76, -1.0), (0.08, 0.0)], sharp={1}),
           P("smooth_spline", points=[(0.86, -1.0), (1.52, -2.0)], sharp={0}),
           P("u_turn", x0=0.86, y_top=-1.0, xb=1.52, y_bot=0.0, x1=1.65, y_next=-0.25, roundness=0.25)],
          entry=(0.80, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.65, -0.25), lower=False, lig=False),
        A("Zhc_cursive", "курсивная бабочка", 1.65,
          [P("smooth_spline", points=[(0.08, -2.0), (0.80, -1.0), (0.08, 0.0), (1.50, -2.0)], sharp={1}),
           P("smooth_spline", points=[(1.50, -2.0), (0.84, -1.0), (1.50, 0.0)], sharp={1}),
           P("u_turn", x0=1.50, y_top=-0.05, xb=1.52, y_bot=0.0, x1=1.65, y_next=-0.25),
           P("line", p0=(0.81, -2.05), p1=(0.82, -0.15))],
          entry=(0.08, -2.0), entry_type=AnchorType.TOP, exit_pt=(1.65, -0.25), lower=False, lig=False),
    ])

    put("З", "З прописная", [
        A("Zc_open", "два полуовала", 1.20,
          [P("smooth_spline", points=[(0.10, -1.75), (0.50, -2.05), (0.90, -1.70), (0.35, -1.05),
                                      (0.98, -0.75), (0.85, -0.10), (0.35, 0.02), (0.75, -0.10), (1.15, -0.28)])],
          entry=(0.10, -1.75), entry_type=AnchorType.TOP, exit_pt=(1.15, -0.28), lower=False, lig=False),
        A("Zc_loop", "с нижней петлёй", 1.22,
          [P("smooth_spline", points=[(0.10, -1.75), (0.50, -2.05), (0.90, -1.70), (0.35, -1.05)]),
           P("lower_loop", x0=0.35, y0=-1.05, x_bot=0.55, y_bot=0.85, x_exit=1.20, y_exit=-0.05, width=0.30)],
          entry=(0.10, -1.75), entry_type=AnchorType.TOP, exit_pt=(1.20, -0.05), lower=False, lig=False),
    ])

    put("И", "И прописная", [
        A("Ic_cursive", "курсивная с диагональю снизу вверх", 1.45,
          [P("u_turn", x0=0.20, y_top=-2.05, xb=0.24, y_bot=0.0, x1=1.12, y_next=-2.05, up_taper=0.10),
           P("u_turn", x0=1.12, y_top=-2.05, xb=1.16, y_bot=0.0, x1=1.45, y_next=-0.30)],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.45, -0.30), lower=False),
        A("Ic_print", "полупечатная (диагональ /)", 1.45,
          [P("line", p0=(0.20, -2.05), p1=(0.22, 0.0)),
           P("line", p0=(0.22, 0.0), p1=(1.12, -2.05)),
           P("u_turn", x0=1.12, y_top=-2.05, xb=1.16, y_bot=0.0, x1=1.45, y_next=-0.28, roundness=0.30)],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.45, -0.28), lower=False, tags=["print_like"]),
    ])
    put("Й", "Й прописная", [
        A("Yic_cursive", "И с краткой", 1.45,
          [P("u_turn", x0=0.20, y_top=-2.05, xb=0.24, y_bot=0.0, x1=1.12, y_next=-2.05, up_taper=0.10),
           P("u_turn", x0=1.12, y_top=-2.05, xb=1.16, y_bot=0.0, x1=1.45, y_next=-0.30)],
          post=[P("breve", role="diacritic", cx=0.68, cy=-2.32, w=0.30, depth=0.14)],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.45, -0.30), lower=False),
        A("Yic_print", "полупечатная с краткой", 1.45,
          [P("line", p0=(0.20, -2.05), p1=(0.22, 0.0)),
           P("line", p0=(0.22, 0.0), p1=(1.12, -2.05)),
           P("u_turn", x0=1.12, y_top=-2.05, xb=1.16, y_bot=0.0, x1=1.45, y_next=-0.28, roundness=0.30)],
          post=[P("breve", role="diacritic", cx=0.68, cy=-2.32, w=0.30, depth=0.14)],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.45, -0.28), lower=False, tags=["print_like"]),
    ])

    put("К", "К прописная", [
        A("Kc_cursive", "курсивная с петелькой", 1.40,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.28, y_next_top=-1.05),
           P("smooth_spline", points=[(0.28, -1.05), (1.05, -1.98), (1.08, -1.70), (0.36, -0.98), (1.12, 0.0)], sharp={3}),
           P("u_turn", x0=1.12, y_top=-0.05, xb=1.14, y_bot=0.0, x1=1.40, y_next=-0.28)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.40, -0.28), lower=False),
        A("Kc_print", "полупечатная", 1.40,
          [P("line", p0=(0.22, -2.05), p1=(0.24, 0.0)),
           P("smooth_spline", points=[(1.08, -2.05), (0.28, -1.02), (1.14, 0.0)], sharp={1}),
           P("u_turn", x0=1.14, y_top=-0.05, xb=1.16, y_bot=0.0, x1=1.40, y_next=-0.28, roundness=0.3)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.40, -0.28), lower=False, tags=["print_like"]),
        A("Kc_tall_arm", "с высокой ветвью от верха", 1.42,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.28, y_next_top=-1.80),
           P("smooth_spline", points=[(0.28, -1.80), (1.05, -2.05), (0.30, -0.95), (1.15, 0.0)], sharp={1, 2}),
           P("u_turn", x0=1.15, y_top=-0.05, xb=1.17, y_bot=0.0, x1=1.42, y_next=-0.28)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.42, -0.28), lower=False),
    ])

    put("Л", "Л прописная", [
        A("Lc_hook", "с нижним левым крючком", 1.45,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.60, y_apex=-2.05, hook_size=1.3),
           P("smooth_spline", points=[(0.60, -2.05), (0.78, -2.08), (1.12, -0.30)]),
           P("u_turn", x0=1.12, y_top=-0.30, xb=1.15, y_bot=0.0, x1=1.45, y_next=-0.30)],
          entry=(0.0, 0.0), entry_type=AnchorType.HOOK, exit_pt=(1.45, -0.30), lower=False, lig=False),
        A("Lc_arch", "с округлой аркой", 1.48,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.52, y_apex=-1.90, hook_size=1.3),
           P("arch", x0=0.52, y0=-1.90, xl=0.62, xr=0.88, y_top=-2.08, x1=1.16, y1=0.0, roundness=0.9),
           P("u_turn", x0=1.16, y_top=-0.05, xb=1.18, y_bot=0.0, x1=1.48, y_next=-0.30)],
          entry=(0.0, 0.0), entry_type=AnchorType.HOOK, exit_pt=(1.48, -0.30), lower=False, lig=False),
    ])

    put("М", "М прописная", [
        A("Mc_cursive", "курсивная с крючком и арками", 1.85,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.50, y_apex=-2.08, hook_size=1.25),
           P("smooth_spline", points=[(0.50, -2.08), (0.65, -1.95), (0.72, -0.20), (0.74, 0.0), (1.05, -1.95), (1.18, -2.08)], sharp={3}),
           P("u_turn", x0=1.18, y_top=-2.08, xb=1.50, y_bot=0.0, x1=1.85, y_next=-0.30, up_taper=0.15)],
          entry=(0.0, 0.0), entry_type=AnchorType.HOOK, exit_pt=(1.85, -0.30), lower=False, lig=False),
        A("Mc_print", "полупечатная угловатая", 1.80,
          [P("smooth_spline", points=[(0.15, 0.0), (0.22, -2.05), (0.85, -0.20), (1.45, -2.05), (1.52, 0.0)],
            sharp={1, 2, 3}, roundness=0.10),
           P("u_turn", x0=1.52, y_top=-0.05, xb=1.54, y_bot=0.0, x1=1.80, y_next=-0.28, roundness=0.3)],
          entry=(0.15, 0.0), entry_type=AnchorType.TOP, exit_pt=(1.80, -0.28), lower=False, lig=False, tags=["print_like"]),
        A("Mc_round", "округлая двухарочная", 1.88,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.48, y_apex=-1.95, hook_size=1.25),
           P("u_turn", x0=0.48, y_top=-1.95, xb=0.72, y_bot=0.0, x1=1.12, y_next=-2.0, roundness=0.4),
           P("u_turn", x0=1.12, y_top=-2.0, xb=1.52, y_bot=0.0, x1=1.88, y_next=-0.30, roundness=0.7)],
          entry=(0.0, 0.0), entry_type=AnchorType.HOOK, exit_pt=(1.88, -0.30), lower=False, lig=False),
    ])

    put("Н", "Н прописная", [
        A("Hc_print", "полупечатная", 1.48,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-1.02),
           P("smooth_spline", points=[(0.26, -1.02), (1.15, -1.02), (1.18, 0.0)], sharp={1}, roundness=0.15),
           P("u_turn", x0=1.18, y_top=-0.05, xb=1.20, y_bot=0.0, x1=1.48, y_next=-0.28, roundness=0.35)],
          post=[P("line", role="detail", p0=(1.15, -1.02), p1=(1.12, -2.05))],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.48, -0.28), lower=False, tags=["print_like"]),
        A("Hc_cursive", "курсивная с волной", 1.50,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.28, y_next_top=-1.35),
           P("smooth_spline", points=[(0.28, -1.35), (0.70, -0.95), (1.10, -1.30)]),
           P("u_turn", x0=1.10, y_top=-1.30, xb=1.18, y_bot=0.0, x1=1.50, y_next=-0.30),
           P("line", p0=(1.08, -1.30), p1=(1.06, -2.05))],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.50, -0.30), lower=False),
        A("Hc_connected", "слитная непрерывная", 1.48,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-1.0),
           P("line", p0=(0.26, -1.0), p1=(1.12, -1.0)),
           P("line", p0=(1.12, -1.0), p1=(1.10, -2.05)),
           P("smooth_spline", points=[(1.10, -2.05), (1.12, -1.0), (1.16, 0.0), (1.48, -0.28)], sharp={1})],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.48, -0.28), lower=False),
    ])

    put("О", "О прописная", [
        A("Oc_oval", "большой овал", 1.25,
          [P("oval", cx=0.58, cy=-1.02, rx=0.55, ry=1.02, start_deg=-60.0, sweep_deg=-338.0)],
          entry=(0.86, -1.90), entry_type=AnchorType.TOP,
          exit_pt=(1.04, -1.55), exit_type=AnchorType.UPPER, lower=False),
        A("Oc_loop", "с петелькой наверху", 1.28,
          [P("oval", cx=0.58, cy=-1.02, rx=0.55, ry=1.02, start_deg=-80.0, sweep_deg=-330.0),
           P("smooth_spline", points=[(0.98, -1.70), (1.15, -1.85), (1.28, -1.60)])],
          entry=(0.69, -2.02), entry_type=AnchorType.TOP,
          exit_pt=(1.28, -1.60), exit_type=AnchorType.UPPER, lower=False),
    ])

    put("П", "П прописная", [
        A("Pc_print", "полупечатная угловатая", 1.48,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-2.02),
           P("arch", x0=0.26, y0=-2.02, xl=0.30, xr=1.10, y_top=-2.05, x1=1.16, y1=0.0, roundness=0.05),
           P("u_turn", x0=1.16, y_top=-0.05, xb=1.18, y_bot=0.0, x1=1.48, y_next=-0.28, roundness=0.3)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.48, -0.28), lower=False, tags=["print_like"]),
        A("Pc_round", "с округлой аркой", 1.50,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-1.95),
           P("arch", x0=0.26, y0=-1.95, xl=0.36, xr=1.02, y_top=-2.08, x1=1.16, y1=0.0, roundness=0.9),
           P("u_turn", x0=1.16, y_top=-0.05, xb=1.18, y_bot=0.0, x1=1.50, y_next=-0.30)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.50, -0.30), lower=False),
        A("Pc_hook", "с входным крючком", 1.52,
          [P("left_hook", x0=0.0, y0=-0.20, x_apex=0.26, y_apex=-2.02, hook_size=1.0),
           P("line", p0=(0.26, -2.02), p1=(0.26, -0.20)),
           P("line", p0=(0.26, -0.20), p1=(0.28, -2.02)),
           P("arch", x0=0.28, y0=-2.02, xl=0.34, xr=1.08, y_top=-2.05, x1=1.18, y1=0.0, roundness=0.5),
           P("u_turn", x0=1.18, y_top=-0.05, xb=1.20, y_bot=0.0, x1=1.52, y_next=-0.28)],
          entry=(0.0, -0.20), entry_type=AnchorType.TOP, exit_pt=(1.52, -0.28), lower=False, lig=False),
    ])

    put("Р", "Р прописная", [
        A("Rc_cursive", "курсивная с выходом от ножки", 1.35,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-2.0),
           P("arc", cx=0.58, cy=-1.52, rx=0.48, ry=0.50, start_deg=-125.0, sweep_deg=250.0),
           P("smooth_spline", points=[(0.24, -1.05), (0.25, -0.40), (0.55, 0.0), (1.05, -0.10), (1.35, -0.30)])],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.35, -0.30), lower=False, lig=False),
        A("Rc_print", "полупечатная двухштриховая", 1.30,
          [P("line", p0=(0.22, -2.05), p1=(0.24, 0.0)),
           P("arc", cx=0.58, cy=-1.53, rx=0.48, ry=0.50, start_deg=-135.0, sweep_deg=270.0)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(0.24, 0.0), exit_type=AnchorType.NONE, lower=False, lig=False, tags=["print_like"]),
        A("Rc_wide", "с широкой верхней чашей", 1.38,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-2.02),
           P("arc", cx=0.60, cy=-1.50, rx=0.52, ry=0.52, start_deg=-130.0, sweep_deg=260.0),
           P("u_turn", x0=0.25, y_top=-0.98, xb=0.95, y_bot=0.0, x1=1.38, y_next=-0.28)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.38, -0.28), lower=False),
    ])

    put("С", "С прописная", [
        A("Sc_open", "широкий полуовал", 1.25,
          [P("arc", cx=0.60, cy=-1.02, rx=0.55, ry=1.02, start_deg=-45.0, sweep_deg=-265.0, overshoot=0.02),
           P("smooth_spline", points=[(0.95, -0.25), (1.08, -0.18), (1.25, -0.30)])],
          entry=(0.99, -1.74), entry_type=AnchorType.TOP, exit_pt=(1.25, -0.30), lower=False, lig=False),
        A("Sc_knot", "с верхним узелком", 1.28,
          [P("arc", cx=1.02, cy=-1.78, rx=0.10, ry=0.10, start_deg=-30.0, sweep_deg=-320.0),
           P("arc", cx=0.60, cy=-1.02, rx=0.55, ry=1.02, start_deg=-42.0, sweep_deg=-268.0, overshoot=0.02),
           P("smooth_spline", points=[(0.95, -0.25), (1.10, -0.18), (1.28, -0.30)])],
          entry=(1.10, -1.72), entry_type=AnchorType.TOP, exit_pt=(1.28, -0.30), lower=False, lig=False),
        A("Sc_narrow", "узкая вытянутая", 1.12,
          [P("arc", cx=0.52, cy=-1.02, rx=0.46, ry=1.02, start_deg=-50.0, sweep_deg=-260.0, overshoot=0.02),
           P("smooth_spline", points=[(0.85, -0.22), (0.98, -0.15), (1.12, -0.28)])],
          entry=(0.85, -1.80), entry_type=AnchorType.TOP, exit_pt=(1.12, -0.28), lower=False, lig=False),
    ])

    put("Т", "Т прописная", [
        A("Tc_m", "курсивная трёхстоечная с перекладиной", 1.75,
          [P("u_turn", x0=0.20, y_top=-1.95, xb=0.24, y_bot=0.0, x1=0.78, y_next=-1.95, up_taper=0.10),
           P("u_turn", x0=0.78, y_top=-1.95, xb=0.82, y_bot=0.0, x1=1.35, y_next=-1.95, up_taper=0.10),
           P("u_turn", x0=1.35, y_top=-1.95, xb=1.42, y_bot=0.0, x1=1.75, y_next=-0.30)],
          post=[P("smooth_spline", role="crossbar", points=[(0.08, -2.08), (0.80, -2.12), (1.50, -2.06)])],
          entry=(0.20, -1.95), entry_type=AnchorType.TOP, exit_pt=(1.75, -0.30), lower=False, lig=False),
        A("Tc_print", "полупечатная Т с перекладиной", 1.50,
          [P("smooth_spline", points=[(0.75, -2.05), (0.77, -1.0), (0.78, 0.0), (1.10, -0.25)])],
          post=[P("smooth_spline", role="crossbar", points=[(0.08, -2.05), (0.75, -2.08), (1.42, -2.05)])],
          entry=(0.75, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.10, -0.25), lower=False, lig=False, tags=["print_like"]),
        A("Tc_arch", "с наклонной центральной стойкой и волной", 1.55,
          [P("smooth_spline", points=[(0.85, -2.05), (0.70, -0.90), (0.68, 0.0), (0.95, -0.05), (1.20, -0.28)])],
          post=[P("smooth_spline", role="crossbar", points=[(0.05, -1.95), (0.75, -2.10), (1.48, -1.98)])],
          entry=(0.85, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.20, -0.28), lower=False, lig=False),
    ])

    put("У", "У прописная", [
        A("Uc_loop", "курсивная с нижней петлёй", 1.45,
          [P("u_turn", x0=0.18, y_top=-2.05, xb=0.24, y_bot=-0.80, x1=0.95, y_next=-2.05, up_taper=0.10),
           P("lower_loop", x0=0.95, y0=-2.05, x_bot=0.65, y_bot=1.04, x_exit=1.45, y_exit=-0.10, width=0.34)],
          entry=(0.18, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.45, -0.10), lower=False, lig=False),
        A("Uc_straight", "с прямым хвостом", 1.15,
          [P("u_turn", x0=0.18, y_top=-2.05, xb=0.24, y_bot=-0.85, x1=0.95, y_next=-2.05, up_taper=0.10),
           P("smooth_spline", points=[(0.95, -2.05), (0.72, -0.40), (0.42, 1.0), (0.30, 0.95)], sharp={2})],
          entry=(0.18, -2.05), entry_type=AnchorType.TOP, exit_pt=(0.30, 0.95), exit_type=AnchorType.NONE, lower=False, lig=False),
        A("Uc_v", "V-образная с хвостом", 1.40,
          [P("smooth_spline", points=[(0.15, -2.05), (0.40, -1.0), (0.95, -2.05)], sharp={1}, roundness=0.4),
           P("lower_loop", x0=0.95, y0=-2.05, x_bot=0.62, y_bot=1.0, x_exit=1.40, y_exit=-0.10, width=0.30)],
          entry=(0.15, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.40, -0.10), lower=False, lig=False),
    ])

    put("Ф", "Ф прописная", [
        A("Fc_two_bowls", "две боковые чаши", 1.85,
          [P("line", p0=(0.90, -2.25), p1=(0.88, 1.0)),
           P("arc", cx=0.50, cy=-1.15, rx=0.40, ry=0.62, start_deg=0.0, sweep_deg=-355.0),
           P("arc", cx=1.28, cy=-1.15, rx=0.40, ry=0.62, start_deg=-180.0, sweep_deg=355.0),
           P("smooth_spline", points=[(1.28, -0.53), (1.55, -0.30), (1.85, -0.35)])],
          entry=(0.90, -2.25), entry_type=AnchorType.TOP, exit_pt=(1.85, -0.35), lower=False, lig=False),
        A("Fc_cursive", "курсивная (большая ф)", 1.55,
          [P("oval", cx=0.72, cy=-1.0, rx=0.52, ry=0.95, start_deg=-90.0, sweep_deg=-355.0),
           P("upper_loop", x0=0.72, y0=-1.95, x_top=0.78, y_top=-2.35, x_join=0.74, y_join=-1.90, width=0.26),
           P("lower_loop", x0=0.74, y0=-1.90, x_bot=0.70, y_bot=1.0, x_exit=1.55, y_exit=-0.15, width=0.26)],
          entry=(0.72, -1.95), entry_type=AnchorType.TOP, exit_pt=(1.55, -0.15), lower=False, lig=False),
    ])

    put("Х", "Х прописная", [
        A("Xc_curves", "два полуовала", 1.40,
          [P("smooth_spline", points=[(0.15, -2.05), (0.65, -1.0), (1.10, 0.0)], roundness=0.8),
           P("u_turn", x0=1.10, y_top=-0.05, xb=1.12, y_bot=0.0, x1=1.40, y_next=-0.28)],
          post=[P("smooth_spline", role="crossbar", points=[(1.12, -2.05), (0.62, -1.0), (0.15, 0.0)], roundness=0.8)],
          entry=(0.15, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.40, -0.28), lower=False, lig=False),
        A("Xc_cross", "прямой крест", 1.38,
          [P("line", p0=(0.15, -2.05), p1=(1.12, 0.0)),
           P("u_turn", x0=1.12, y_top=-0.05, xb=1.14, y_bot=0.0, x1=1.38, y_next=-0.28, roundness=0.3)],
          post=[P("line", role="crossbar", p0=(1.12, -2.05), p1=(0.15, 0.0))],
          entry=(0.15, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.38, -0.28), lower=False, lig=False),
    ])

    put("Ц", "Ц прописная", [
        A("Tsc_cursive", "П с хвостиком-петлёй", 1.55,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.28, y_next_top=-2.02),
           P("arch", x0=0.28, y0=-2.02, xl=0.34, xr=1.10, y_top=-2.05, x1=1.16, y1=0.0, roundness=0.5),
           P("u_turn", x0=1.16, y_top=-0.05, xb=1.18, y_bot=0.0, x1=1.32, y_next=-0.35),
           P("lower_loop", x0=1.32, y0=-0.35, x_bot=1.38, y_bot=0.68, x_exit=1.55, y_exit=-0.05, width=0.18)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.55, -0.05), lower=False),
    ])

    put("Ч", "Ч прописная", [
        A("Chc_cursive", "курсивная чаша", 1.40,
          [P("smooth_spline", points=[(0.18, -2.05), (0.22, -1.15), (0.65, -1.05), (1.08, -2.05)], roundness=0.8),
           P("u_turn", x0=1.08, y_top=-2.05, xb=1.12, y_bot=0.0, x1=1.40, y_next=-0.30)],
          entry=(0.18, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.40, -0.30), lower=False, lig=False),
        A("Chc_angular", "угловатая", 1.40,
          [P("smooth_spline", points=[(0.18, -2.05), (0.20, -1.05), (1.05, -1.05)], sharp={1, 2}, roundness=0.2),
           P("u_turn", x0=1.08, y_top=-2.05, xb=1.12, y_bot=0.0, x1=1.40, y_next=-0.28, roundness=0.3)],
          entry=(0.18, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.40, -0.28), lower=False, lig=False),
    ])

    put("Ш", "Ш прописная", [
        A("Shc_cursive", "три высокие стойки", 1.95,
          [P("u_turn", x0=0.20, y_top=-2.05, xb=0.24, y_bot=0.0, x1=0.92, y_next=-2.05, up_taper=0.10),
           P("u_turn", x0=0.92, y_top=-2.05, xb=0.96, y_bot=0.0, x1=1.60, y_next=-2.05, up_taper=0.10),
           P("u_turn", x0=1.60, y_top=-2.05, xb=1.65, y_bot=0.0, x1=1.95, y_next=-0.30)],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.95, -0.30), lower=False),
        A("Shc_bar", "с верхней волной", 1.95,
          [P("down_retrace", x_top=0.20, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-2.02),
           P("smooth_spline", points=[(0.26, -2.02), (0.92, -2.08), (0.96, 0.0), (0.98, -2.02), (1.60, -2.08), (1.65, 0.0)],
            sharp={2, 4}),
           P("u_turn", x0=1.65, y_top=-0.05, xb=1.67, y_bot=0.0, x1=1.95, y_next=-0.30)],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.95, -0.30), lower=False),
    ])

    put("Щ", "Щ прописная", [
        A("Schc_loop", "Ш с хвостиком-петлёй", 2.12,
          [P("u_turn", x0=0.20, y_top=-2.05, xb=0.24, y_bot=0.0, x1=0.90, y_next=-2.05, up_taper=0.10),
           P("u_turn", x0=0.90, y_top=-2.05, xb=0.94, y_bot=0.0, x1=1.58, y_next=-2.05, up_taper=0.10),
           P("u_turn", x0=1.58, y_top=-2.05, xb=1.62, y_bot=0.0, x1=1.85, y_next=-0.35),
           P("lower_loop", x0=1.85, y0=-0.35, x_bot=1.92, y_bot=0.68, x_exit=2.12, y_exit=-0.05, width=0.18)],
          entry=(0.20, -2.05), entry_type=AnchorType.TOP, exit_pt=(2.12, -0.05), lower=False, lig=False),
    ])

    put("Ъ", "Ъ прописный", [
        A("Hardc", "с верхней перекладиной", 1.35,
          [P("down_retrace", x_top=0.24, y_top=-2.05, x_bot=0.26, y_bot=0.0, x_next_top=0.28, y_next_top=-1.10),
           P("smooth_spline", points=[(0.28, -1.10), (1.05, -1.05), (1.05, -0.20), (0.75, 0.0), (0.30, -0.05)]),
           P("u_turn", x0=0.30, y_top=-0.05, xb=1.00, y_bot=0.0, x1=1.35, y_next=-0.28)],
          post=[P("line", role="crossbar", p0=(0.02, -2.05), p1=(0.55, -2.05))],
          entry=(0.24, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.35, -0.28), lower=False, lig=False),
    ])

    put("Ы", "Ы прописная", [
        A("Yeric", "мягкий знак + стойка", 1.95,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-1.10),
           P("smooth_spline", points=[(0.26, -1.10), (1.00, -1.05), (1.00, -0.20), (0.70, 0.0), (0.28, -0.05)]),
           P("u_turn", x0=0.28, y_top=-0.05, xb=0.95, y_bot=0.0, x1=1.58, y_next=-2.05, up_taper=0.10),
           P("u_turn", x0=1.58, y_top=-2.05, xb=1.65, y_bot=0.0, x1=1.95, y_next=-0.30)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.95, -0.30), lower=False),
    ])

    put("Ь", "Ь прописный", [
        A("Softc", "стойка с нижней чашей", 1.30,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-1.10),
           P("smooth_spline", points=[(0.26, -1.10), (1.02, -1.05), (1.02, -0.20), (0.70, 0.0), (0.28, -0.05)]),
           P("u_turn", x0=0.28, y_top=-0.05, xb=0.98, y_bot=0.0, x1=1.30, y_next=-0.28)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP, exit_pt=(1.30, -0.28), lower=False, lig=False),
    ])

    put("Э", "Э прописная", [
        A("Erc", "обратный полуовал с чертой", 1.30,
          [P("arc", cx=0.62, cy=-1.02, rx=0.55, ry=1.02, start_deg=-135.0, sweep_deg=135.0, overshoot=0.0),
           P("smooth_spline", points=[(1.17, -1.02), (0.55, -1.02), (1.17, -1.02)], sharp={1}),
           P("arc", cx=0.62, cy=-1.02, rx=0.55, ry=1.02, start_deg=0.0, sweep_deg=132.0, overshoot=0.02),
           P("smooth_spline", points=[(0.22, -0.25), (0.70, 0.0), (1.30, -0.28)])],
          entry=(0.23, -1.74), entry_type=AnchorType.TOP, exit_pt=(1.30, -0.28), lower=False, lig=False),
    ])

    put("Ю", "Ю прописная", [
        A("Yuc", "стойка с перемычкой и овалом", 1.95,
          [P("down_retrace", x_top=0.22, y_top=-2.05, x_bot=0.24, y_bot=0.0, x_next_top=0.26, y_next_top=-1.02),
           P("smooth_spline", points=[(0.26, -1.02), (0.60, -1.05), (0.80, -1.68)]),
           P("oval", cx=1.28, cy=-1.02, rx=0.55, ry=1.02, start_deg=-135.0, sweep_deg=-272.0)],
          entry=(0.22, -2.05), entry_type=AnchorType.TOP,
          exit_pt=(1.74, -1.57), exit_type=AnchorType.UPPER, lower=False),
    ])

    put("Я", "Я прописная", [
        A("Yac_hook", "с крючком, замкнутой чашей и ножкой", 1.50,
          [P("left_hook", x0=0.0, y0=0.0, x_apex=0.45, y_apex=-2.05, hook_size=1.25),
           P("arc", cx=0.74, cy=-1.50, rx=0.38, ry=0.55, start_deg=-120.0, sweep_deg=255.0),
           P("smooth_spline", points=[(0.48, -1.05), (0.30, -0.50), (0.14, 0.0)], roundness=0.35),
           P("smooth_spline", points=[(1.08, -1.05), (1.12, -0.50), (1.14, 0.0)]),
           P("u_turn", x0=1.14, y_top=-0.05, xb=1.16, y_bot=0.0, x1=1.50, y_next=-0.30)],
          entry=(0.0, 0.0), entry_type=AnchorType.HOOK, exit_pt=(1.50, -0.30), lower=False, lig=False),
        A("Yac_print", "полупечатная", 1.45,
          [P("arch", x0=0.15, y0=-1.05, xl=0.40, xr=1.05, y_top=-2.05, x1=1.10, y1=0.0, roundness=0.20),
           P("u_turn", x0=1.10, y_top=-0.05, xb=1.12, y_bot=0.0, x1=1.45, y_next=-0.28, roundness=0.3),
           P("line", p0=(0.95, -1.02), p1=(0.20, 0.0))],
          entry=(0.15, -1.05), entry_type=AnchorType.TOP, exit_pt=(1.45, -0.28), lower=False, lig=False, tags=["print_like"]),
    ])

    return g
# fmt: on
