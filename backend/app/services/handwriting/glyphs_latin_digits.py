"""Latin, handwritten digits and workbook punctuation/symbols on shared monoline primitives."""

from __future__ import annotations

from backend.app.services.handwriting.glyphs_cyrillic import A, P, _lead
from backend.app.services.handwriting.models import AnchorType, GlyphEntry, StrokeSpec


def _sub_allo(allo, allo_id: str, label: str, tags: list[str] | None = None):
    """Clone an existing Cyrillic allograph under a Latin alias (shared anatomy)."""
    data = allo.model_dump()
    data["id"] = allo_id
    data["label"] = label
    if tags:
        data["tags"] = tags
    from backend.app.services.handwriting.models import AllographDef

    return AllographDef.model_validate(data)


def build_latin(cyr_lower: dict[str, GlyphEntry], cyr_upper: dict[str, GlyphEntry]) -> dict[str, GlyphEntry]:
    g: dict[str, GlyphEntry] = {}

    def put(ch: str, name: str, allos: list) -> None:
        g[ch] = GlyphEntry(char=ch, name=name, default_allograph=allos[0].id, allographs=allos)

    # Shared lowercase shapes with Cyrillic cursive
    put(
        "a",
        "a латинская",
        [
            _sub_allo(cyr_lower["а"].allographs[1], "la_double", "одноэтажная прописная"),
            A(
                "la_single",
                "с коротким хвостом",
                0.80,
                cyr_lower["а"].allographs[0].body,
                exit_pt=(0.80, -0.28),
            ),
        ],
    )
    put(
        "b",
        "b латинская",
        [
            A(
                "lb_loop",
                "высокая петля с нижней чашей",
                0.82,
                [
                    P(
                        "upper_loop",
                        x0=0.0,
                        y0=0.0,
                        x_top=0.26,
                        y_top=-2.05,
                        x_join=0.24,
                        y_join=-0.85,
                        width=0.22,
                    ),
                    P(
                        "arc",
                        cx=0.42,
                        cy=-0.50,
                        rx=0.26,
                        ry=0.50,
                        start_deg=-140.0,
                        sweep_deg=300.0,
                        overshoot=0.03,
                    ),
                    P("u_turn", x0=0.30, y_top=-0.05, xb=0.58, y_bot=0.0, x1=0.82, y_next=-0.28),
                ],
                exit_pt=(0.82, -0.28),
            ),
            A(
                "lb_plain",
                "прямая стойка с чашей",
                0.80,
                [
                    P(
                        "down_retrace",
                        x_top=0.20,
                        y_top=-2.05,
                        x_bot=0.22,
                        y_bot=0.0,
                        x_next_top=0.24,
                        y_next_top=-0.90,
                    ),
                    P(
                        "arc",
                        cx=0.42,
                        cy=-0.50,
                        rx=0.26,
                        ry=0.50,
                        start_deg=-130.0,
                        sweep_deg=295.0,
                        overshoot=0.03,
                    ),
                    P("u_turn", x0=0.28, y_top=-0.05, xb=0.58, y_bot=0.0, x1=0.80, y_next=-0.28),
                ],
                exit_pt=(0.80, -0.28),
            ),
        ],
    )
    put(
        "c",
        "c латинская",
        [_sub_allo(a, f"lc_{i}", a.label) for i, a in enumerate(cyr_lower["с"].allographs)],
    )
    put(
        "d",
        "d латинская",
        [
            A(
                "ld_asc",
                "овал с высокой правой стойкой",
                0.84,
                [
                    P("smooth_spline", points=[(0.0, 0.0), (0.16, -0.45), (0.39, -0.94)], tension=0.32),
                    P("oval", cx=0.29, cy=-0.50, rx=0.27, ry=0.50, start_deg=-68.0, sweep_deg=-290.0),
                    P("u_turn", x0=0.54, y_top=-2.05, xb=0.56, y_bot=0.0, x1=0.84, y_next=-0.28),
                ],
                exit_pt=(0.84, -0.28),
            ),
            A(
                "ld_loop",
                "с верхней петлёй",
                0.84,
                [
                    P("smooth_spline", points=[(0.0, 0.0), (0.16, -0.45), (0.39, -0.94)], tension=0.32),
                    P("oval", cx=0.29, cy=-0.50, rx=0.27, ry=0.50, start_deg=-68.0, sweep_deg=-290.0),
                    P(
                        "upper_loop",
                        x0=0.55,
                        y0=-0.45,
                        x_top=0.58,
                        y_top=-2.05,
                        x_join=0.55,
                        y_join=-0.30,
                        width=0.22,
                    ),
                    P("u_turn", x0=0.55, y_top=-0.30, xb=0.56, y_bot=0.0, x1=0.84, y_next=-0.28),
                ],
                exit_pt=(0.84, -0.28),
            ),
        ],
    )
    put(
        "e",
        "e латинская",
        [_sub_allo(a, f"le_{i}", a.label) for i, a in enumerate(cyr_lower["е"].allographs)],
    )
    put(
        "f",
        "f латинская",
        [
            A(
                "lf_loop",
                "с верхней и нижней петлями",
                0.78,
                [
                    P(
                        "upper_loop",
                        x0=0.10,
                        y0=-0.50,
                        x_top=0.48,
                        y_top=-2.02,
                        x_join=0.30,
                        y_join=-1.40,
                        width=0.24,
                    ),
                    P(
                        "lower_loop",
                        x0=0.30,
                        y0=-1.40,
                        x_bot=0.24,
                        y_bot=1.0,
                        x_exit=0.78,
                        y_exit=-0.10,
                        width=0.22,
                    ),
                ],
                post=[P("line", role="crossbar", p0=(0.06, -1.0), p1=(0.62, -1.0))],
                entry=(0.10, -0.50),
                entry_type=AnchorType.TOP,
                exit_pt=(0.78, -0.10),
            ),
        ],
    )
    put(
        "g",
        "g латинская",
        [
            _sub_allo(cyr_lower["д"].allographs[0], "lg_loop", "овал с нижней петлёй"),
            A(
                "lg_hook",
                "овал с открытым крючком",
                0.82,
                [
                    P("smooth_spline", points=[(0.0, 0.0), (0.16, -0.45), (0.38, -0.94)], tension=0.32),
                    P("oval", cx=0.28, cy=-0.50, rx=0.26, ry=0.50, start_deg=-68.0, sweep_deg=-280.0),
                    P(
                        "smooth_spline",
                        points=[
                            (0.52, -0.80),
                            (0.54, 0.40),
                            (0.40, 1.0),
                            (0.18, 0.85),
                            (0.30, 0.55),
                            (0.80, -0.05),
                        ],
                    ),
                ],
                exit_pt=(0.80, -0.05),
            ),
        ],
    )
    put(
        "h",
        "h латинская",
        [
            A(
                "lh_loop",
                "высокая петля и арка",
                0.84,
                [
                    P(
                        "upper_loop",
                        x0=0.0,
                        y0=0.0,
                        x_top=0.25,
                        y_top=-2.05,
                        x_join=0.23,
                        y_join=-1.0,
                        width=0.22,
                    ),
                    P(
                        "arch",
                        x0=0.23,
                        y0=-1.0,
                        xl=0.32,
                        xr=0.52,
                        y_top=-1.02,
                        x1=0.58,
                        y1=0.0,
                        roundness=0.85,
                    ),
                    P("u_turn", x0=0.58, y_top=-0.05, xb=0.59, y_bot=0.0, x1=0.84, y_next=-0.28),
                ],
                exit_pt=(0.84, -0.28),
            ),
            A(
                "lh_plain",
                "прямая стойка и арка",
                0.82,
                [
                    P(
                        "down_retrace",
                        x_top=0.20,
                        y_top=-2.05,
                        x_bot=0.22,
                        y_bot=0.0,
                        x_next_top=0.25,
                        y_next_top=-0.85,
                    ),
                    P(
                        "arch",
                        x0=0.25,
                        y0=-0.85,
                        xl=0.32,
                        xr=0.50,
                        y_top=-1.0,
                        x1=0.58,
                        y1=0.0,
                        roundness=0.75,
                    ),
                    P("u_turn", x0=0.58, y_top=-0.05, xb=0.59, y_bot=0.0, x1=0.82, y_next=-0.28),
                ],
                exit_pt=(0.82, -0.28),
            ),
        ],
    )
    i_dot = [P("dot", role="diacritic", cx=0.22, cy=-1.36, r=0.055)]
    put(
        "i",
        "i латинская",
        [
            A(
                "li_dot",
                "с точкой в конце слова",
                0.50,
                [
                    _lead(0.20, -1.0),
                    P("u_turn", x0=0.20, y_top=-1.0, xb=0.24, y_bot=0.0, x1=0.50, y_next=-0.28),
                ],
                post=i_dot,
                exit_pt=(0.50, -0.28),
            ),
            A(
                "li_dotless",
                "без точки (для формул)",
                0.50,
                [
                    _lead(0.20, -1.0),
                    P("u_turn", x0=0.20, y_top=-1.0, xb=0.24, y_bot=0.0, x1=0.50, y_next=-0.28),
                ],
                exit_pt=(0.50, -0.28),
                tags=["dotless"],
            ),
        ],
    )
    put(
        "j",
        "j латинская",
        [
            A(
                "lj_loop",
                "с нижней петлёй и точкой",
                0.62,
                [
                    _lead(0.28, -1.0),
                    P(
                        "lower_loop",
                        x0=0.28,
                        y0=-1.0,
                        x_bot=0.20,
                        y_bot=1.02,
                        x_exit=0.62,
                        y_exit=-0.10,
                        width=0.24,
                    ),
                ],
                post=[P("dot", role="diacritic", cx=0.30, cy=-1.36, r=0.055)],
                exit_pt=(0.62, -0.10),
            ),
        ],
    )
    put(
        "k",
        "k латинская",
        [
            A(
                "lk_tall",
                "высокая стойка с ветвями",
                0.84,
                [
                    _lead(0.20, -2.05),
                    P(
                        "down_retrace",
                        x_top=0.20,
                        y_top=-2.05,
                        x_bot=0.22,
                        y_bot=0.0,
                        x_next_top=0.24,
                        y_next_top=-0.60,
                    ),
                    P(
                        "smooth_spline",
                        points=[(0.24, -0.60), (0.58, -1.0), (0.30, -0.52), (0.62, 0.0)],
                        sharp={2},
                    ),
                    P("u_turn", x0=0.62, y_top=-0.05, xb=0.63, y_bot=0.0, x1=0.84, y_next=-0.26),
                ],
                exit_pt=(0.84, -0.26),
            ),
            _sub_allo(cyr_lower["к"].allographs[0], "lk_cursive", "курсивная с петлёй"),
        ],
    )
    put(
        "l",
        "l латинская",
        [
            A(
                "ll_loop",
                "высокая петля",
                0.56,
                [
                    P(
                        "upper_loop",
                        x0=0.0,
                        y0=0.0,
                        x_top=0.26,
                        y_top=-2.05,
                        x_join=0.24,
                        y_join=-0.30,
                        width=0.24,
                    ),
                    P("u_turn", x0=0.24, y_top=-0.30, xb=0.26, y_bot=0.0, x1=0.56, y_next=-0.28),
                ],
                exit_pt=(0.56, -0.28),
            ),
            A(
                "ll_plain",
                "прямая высокая",
                0.50,
                [
                    _lead(0.22, -2.05),
                    P("u_turn", x0=0.22, y_top=-2.05, xb=0.24, y_bot=0.0, x1=0.50, y_next=-0.28),
                ],
                exit_pt=(0.50, -0.28),
            ),
        ],
    )
    put(
        "m",
        "m латинская",
        [
            A(
                "lm_arch",
                "три стойки с арками",
                1.18,
                [
                    _lead(0.18, -1.0),
                    P(
                        "down_retrace",
                        x_top=0.18,
                        y_top=-1.0,
                        x_bot=0.20,
                        y_bot=0.0,
                        x_next_top=0.22,
                        y_next_top=-0.85,
                    ),
                    P(
                        "arch",
                        x0=0.22,
                        y0=-0.85,
                        xl=0.30,
                        xr=0.48,
                        y_top=-1.0,
                        x1=0.54,
                        y1=0.0,
                        roundness=0.85,
                    ),
                    P("smooth_spline", points=[(0.54, 0.0), (0.56, -0.85)], sharp={0}),
                    P(
                        "arch",
                        x0=0.56,
                        y0=-0.85,
                        xl=0.64,
                        xr=0.82,
                        y_top=-1.0,
                        x1=0.88,
                        y1=0.0,
                        roundness=0.85,
                    ),
                    P("u_turn", x0=0.88, y_top=-0.05, xb=0.90, y_bot=0.0, x1=1.18, y_next=-0.28),
                ],
                exit_pt=(1.18, -0.28),
            ),
            _sub_allo(cyr_lower["т"].allographs[0], "lm_cursive", "быстрая курсивная m"),
        ],
    )
    put(
        "n",
        "n латинская",
        [
            A(
                "ln_arch",
                "две стойки с аркой",
                0.84,
                [
                    _lead(0.18, -1.0),
                    P(
                        "down_retrace",
                        x_top=0.18,
                        y_top=-1.0,
                        x_bot=0.20,
                        y_bot=0.0,
                        x_next_top=0.23,
                        y_next_top=-0.85,
                    ),
                    P(
                        "arch",
                        x0=0.23,
                        y0=-0.85,
                        xl=0.30,
                        xr=0.50,
                        y_top=-1.0,
                        x1=0.58,
                        y1=0.0,
                        roundness=0.85,
                    ),
                    P("u_turn", x0=0.58, y_top=-0.05, xb=0.60, y_bot=0.0, x1=0.84, y_next=-0.28),
                ],
                exit_pt=(0.84, -0.28),
            ),
            A(
                "ln_fast",
                "быстрая как русская и",
                0.80,
                cyr_lower["и"].allographs[0].body,
                exit_pt=(0.80, -0.28),
                tags=["fast"],
            ),
        ],
    )
    put(
        "o",
        "o латинская",
        [_sub_allo(a, f"lo_{i}", a.label) for i, a in enumerate(cyr_lower["о"].allographs)],
    )
    put(
        "p",
        "p латинская",
        [
            A(
                "lp_bowl",
                "нижняя стойка с замкнутой чашей",
                0.82,
                [
                    _lead(0.20, -1.0),
                    P(
                        "down_retrace",
                        x_top=0.20,
                        y_top=-1.0,
                        x_bot=0.20,
                        y_bot=1.0,
                        x_next_top=0.23,
                        y_next_top=-0.90,
                    ),
                    P(
                        "arc",
                        cx=0.42,
                        cy=-0.50,
                        rx=0.26,
                        ry=0.48,
                        start_deg=-130.0,
                        sweep_deg=-290.0,
                        overshoot=0.03,
                    ),
                    P("u_turn", x0=0.30, y_top=-0.05, xb=0.60, y_bot=0.0, x1=0.82, y_next=-0.28),
                ],
                exit_pt=(0.82, -0.28),
            ),
        ],
    )
    put(
        "q",
        "q латинская",
        [
            A(
                "lq_tail",
                "овал с правым хвостом",
                0.84,
                [
                    P("smooth_spline", points=[(0.0, 0.0), (0.16, -0.45), (0.39, -0.94)], tension=0.32),
                    P("oval", cx=0.29, cy=-0.50, rx=0.27, ry=0.50, start_deg=-68.0, sweep_deg=-355.0),
                    P("smooth_spline", points=[(0.54, -1.0), (0.54, 0.50), (0.58, 0.95), (0.84, 0.60)]),
                ],
                exit_pt=(0.84, 0.60),
                exit_type=AnchorType.NONE,
                lig=False,
            ),
        ],
    )
    put(
        "r",
        "r латинская",
        [
            A(
                "lr_arch",
                "короткая с плечиком",
                0.62,
                [
                    _lead(0.18, -1.0),
                    P(
                        "down_retrace",
                        x_top=0.18,
                        y_top=-1.0,
                        x_bot=0.20,
                        y_bot=0.0,
                        x_next_top=0.22,
                        y_next_top=-0.80,
                    ),
                    P("smooth_spline", points=[(0.22, -0.80), (0.42, -1.02), (0.62, -0.88)]),
                ],
                exit_pt=(0.62, -0.88),
                exit_type=AnchorType.UPPER,
            ),
            A(
                "lr_print",
                "полупечатная r",
                0.60,
                [
                    _lead(0.18, -1.0),
                    P(
                        "smooth_spline",
                        points=[(0.18, -1.0), (0.20, -0.50), (0.22, 0.0), (0.42, -0.05), (0.60, -0.25)],
                    ),
                    P("smooth_spline", points=[(0.20, -0.65), (0.42, -1.02), (0.60, -0.90)]),
                ],
                exit_pt=(0.60, -0.25),
            ),
        ],
    )
    put(
        "s",
        "s латинская",
        [
            A(
                "ls_curve",
                "S-образная",
                0.64,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (0.0, 0.0),
                            (0.14, -0.45),
                            (0.46, -0.92),
                            (0.50, -0.72),
                            (0.16, -0.42),
                            (0.12, -0.12),
                            (0.38, 0.0),
                            (0.64, -0.24),
                        ],
                    )
                ],
                exit_pt=(0.64, -0.24),
            ),
            A(
                "ls_top",
                "начинающаяся сверху справа",
                0.64,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (0.50, -0.92),
                            (0.22, -1.02),
                            (0.14, -0.72),
                            (0.46, -0.35),
                            (0.42, -0.04),
                            (0.18, 0.0),
                            (0.62, -0.24),
                        ],
                    )
                ],
                entry=(0.50, -0.92),
                entry_type=AnchorType.TOP,
                exit_pt=(0.62, -0.24),
            ),
        ],
    )
    put(
        "t",
        "t латинская",
        [
            A(
                "lt_cross",
                "высокий крючок с перекладиной",
                0.62,
                [
                    _lead(0.22, -1.75),
                    P("u_turn", x0=0.22, y_top=-1.75, xb=0.26, y_bot=0.0, x1=0.62, y_next=-0.28),
                ],
                post=[P("line", role="crossbar", p0=(0.04, -1.0), p1=(0.52, -1.0))],
                exit_pt=(0.62, -0.28),
            ),
        ],
    )
    put(
        "u",
        "u латинская",
        [
            A(
                "lu_cup",
                "чаша с правой стойкой",
                0.82,
                [
                    _lead(0.18, -1.0),
                    P("u_turn", x0=0.18, y_top=-1.0, xb=0.22, y_bot=0.0, x1=0.56, y_next=-1.0, up_taper=0.12),
                    P("u_turn", x0=0.56, y_top=-1.0, xb=0.58, y_bot=0.0, x1=0.82, y_next=-0.28),
                ],
                exit_pt=(0.82, -0.28),
            ),
            A(
                "lu_upper",
                "с верхним выходом",
                0.74,
                [
                    _lead(0.18, -1.0),
                    P("u_turn", x0=0.18, y_top=-1.0, xb=0.24, y_bot=0.0, x1=0.56, y_next=-1.0, up_taper=0.12),
                    P("smooth_spline", points=[(0.56, -1.0), (0.58, -0.60), (0.74, -0.75)]),
                ],
                exit_pt=(0.74, -0.75),
                exit_type=AnchorType.UPPER,
            ),
        ],
    )
    put(
        "v",
        "v латинская",
        [
            A(
                "lv_knot",
                "V с верхним узелком",
                0.72,
                [
                    _lead(0.16, -1.0),
                    P(
                        "smooth_spline",
                        points=[(0.16, -1.0), (0.34, 0.0), (0.60, -0.95)],
                        sharp={1},
                        roundness=0.4,
                    ),
                    P("smooth_spline", points=[(0.60, -0.95), (0.72, -0.82), (0.66, -0.72)]),
                ],
                exit_pt=(0.66, -0.72),
                exit_type=AnchorType.UPPER,
            ),
        ],
    )
    put(
        "w",
        "w латинская",
        [
            A(
                "lw_double",
                "двойная V с узелком",
                1.10,
                [
                    _lead(0.14, -1.0),
                    P(
                        "smooth_spline",
                        points=[(0.14, -1.0), (0.30, 0.0), (0.52, -0.85), (0.72, 0.0), (0.96, -0.95)],
                        sharp={1, 3},
                        roundness=0.4,
                    ),
                    P("smooth_spline", points=[(0.96, -0.95), (1.10, -0.82), (1.04, -0.72)]),
                ],
                exit_pt=(1.04, -0.72),
                exit_type=AnchorType.UPPER,
            ),
        ],
    )
    put(
        "x",
        "x латинская",
        [_sub_allo(a, f"lx_{i}", a.label) for i, a in enumerate(cyr_lower["х"].allographs)],
    )
    put(
        "y",
        "y латинская",
        [
            A(
                "ly_loop",
                "V с нижней петлёй",
                0.82,
                [
                    _lead(0.16, -1.0),
                    P("smooth_spline", points=[(0.16, -1.0), (0.32, 0.0)], roundness=0.4),
                    P(
                        "lower_loop",
                        x0=0.56,
                        y0=-1.0,
                        x_bot=0.36,
                        y_bot=1.04,
                        x_exit=0.82,
                        y_exit=-0.06,
                        width=0.28,
                    ),
                ],
                exit_pt=(0.82, -0.06),
            ),
            _sub_allo(cyr_lower["у"].allographs[0], "ly_u", "как русская у"),
        ],
    )
    put(
        "z",
        "z латинская",
        [
            A(
                "lz_print",
                "зигзаг",
                0.70,
                [
                    _lead(0.10, -0.96),
                    P(
                        "smooth_spline",
                        points=[(0.10, -0.96), (0.54, -0.96), (0.10, 0.0), (0.56, 0.0), (0.70, -0.24)],
                        sharp={1, 2},
                        roundness=0.2,
                    ),
                ],
                exit_pt=(0.70, -0.24),
            ),
            _sub_allo(cyr_lower["з"].allographs[0], "lz_loop", "курсивная с нижней петлёй"),
        ],
    )

    # Uppercase Latin — reuse matching Cyrillic capitals + distinct Latin letters
    for ch, src in (
        ("A", "А"),
        ("B", "В"),
        ("C", "С"),
        ("E", "Е"),
        ("H", "Н"),
        ("K", "К"),
        ("M", "М"),
        ("O", "О"),
        ("P", "Р"),
        ("T", "Т"),
        ("X", "Х"),
    ):
        put(
            ch,
            f"{ch} латинская",
            [_sub_allo(a, f"L{ch}_{i}", a.label) for i, a in enumerate(cyr_upper[src].allographs)],
        )

    put(
        "D",
        "D латинская",
        [
            A(
                "LD_bowl",
                "стойка и широкая чаша",
                1.55,
                [
                    P(
                        "down_retrace",
                        x_top=0.22,
                        y_top=-2.05,
                        x_bot=0.24,
                        y_bot=0.0,
                        x_next_top=0.26,
                        y_next_top=-2.02,
                    ),
                    P(
                        "arc",
                        cx=0.55,
                        cy=-1.02,
                        rx=0.85,
                        ry=1.02,
                        start_deg=-110.0,
                        sweep_deg=225.0,
                        overshoot=0.0,
                    ),
                    P("u_turn", x0=0.26, y_top=-0.05, xb=1.20, y_bot=0.0, x1=1.55, y_next=-0.28),
                ],
                entry=(0.22, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.55, -0.28),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "F",
        "F латинская",
        [
            A(
                "LF_spine",
                "стойка и две перекладины",
                1.20,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (1.00, -2.0),
                            (0.22, -2.05),
                            (0.24, -1.02),
                            (0.85, -1.02),
                            (0.25, -1.0),
                            (0.26, 0.0),
                            (0.60, -0.10),
                            (0.90, -0.28),
                        ],
                        sharp={1, 3, 4},
                        roundness=0.3,
                    )
                ],
                entry=(1.00, -2.0),
                entry_type=AnchorType.TOP,
                exit_pt=(0.90, -0.28),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "G",
        "G латинская",
        [
            A(
                "LG_bar",
                "полуовал с внутренней чертой",
                1.35,
                [
                    P(
                        "arc",
                        cx=0.62,
                        cy=-1.02,
                        rx=0.56,
                        ry=1.02,
                        start_deg=-45.0,
                        sweep_deg=-285.0,
                        overshoot=0.02,
                    ),
                    P("smooth_spline", points=[(1.15, -0.85), (1.10, -0.20), (0.85, 0.0), (1.35, -0.25)]),
                    P("line", p0=(1.14, -0.88), p1=(0.80, -0.88)),
                ],
                entry=(1.02, -1.75),
                entry_type=AnchorType.TOP,
                exit_pt=(1.35, -0.25),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "I",
        "I латинская",
        [
            A(
                "LI_serif",
                "стойка с засечками",
                0.90,
                [P("u_turn", x0=0.45, y_top=-2.05, xb=0.45, y_bot=0.0, x1=0.90, y_next=-0.25)],
                post=[
                    P("line", role="crossbar", p0=(0.15, -2.05), p1=(0.75, -2.05)),
                    P("line", role="crossbar", p0=(0.15, 0.0), p1=(0.75, 0.0)),
                ],
                entry=(0.45, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(0.90, -0.25),
                lower=False,
                lig=False,
            ),
            A(
                "LI_plain",
                "одиночная стойка",
                0.60,
                [P("u_turn", x0=0.30, y_top=-2.05, xb=0.30, y_bot=0.0, x1=0.60, y_next=-0.28)],
                entry=(0.30, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(0.60, -0.28),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "J",
        "J латинская",
        [
            A(
                "LJ_hook",
                "высокий крючок влево",
                1.05,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (0.80, -2.05),
                            (0.78, -0.40),
                            (0.55, 0.02),
                            (0.25, -0.05),
                            (0.15, -0.35),
                            (0.45, -0.15),
                            (0.95, -0.25),
                        ],
                    )
                ],
                entry=(0.80, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(0.95, -0.25),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "L",
        "L латинская",
        [
            A(
                "LL_foot",
                "стойка с нижней базой",
                1.20,
                [
                    P(
                        "smooth_spline",
                        points=[(0.25, -2.05), (0.26, -1.0), (0.26, 0.0), (1.05, 0.0), (1.20, -0.28)],
                        sharp={2},
                    )
                ],
                entry=(0.25, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.20, -0.28),
                lower=False,
                lig=False,
            ),
            A(
                "LL_loop",
                "курсивная с нижней петлёй",
                1.25,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (0.25, -2.05),
                            (0.26, -0.40),
                            (0.15, -0.05),
                            (0.40, 0.0),
                            (1.10, -0.10),
                            (1.25, -0.30),
                        ],
                    )
                ],
                entry=(0.25, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.25, -0.30),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "N",
        "N латинская",
        [
            A(
                "LN_print",
                "диагональ сверху вниз",
                1.50,
                [
                    P(
                        "down_retrace",
                        x_top=0.22,
                        y_top=-2.05,
                        x_bot=0.24,
                        y_bot=0.0,
                        x_next_top=0.25,
                        y_next_top=-2.02,
                    ),
                    P("line", p0=(0.25, -2.02), p1=(1.18, 0.0)),
                    P("line", p0=(1.18, 0.0), p1=(1.18, -2.05)),
                    P("smooth_spline", points=[(1.18, -2.05), (1.35, -1.90), (1.50, -1.75)]),
                ],
                entry=(0.22, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.50, -1.75),
                exit_type=AnchorType.UPPER,
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "Q",
        "Q латинская",
        [
            A(
                "LQ_tail",
                "овал с хвостиком",
                1.35,
                [
                    P("oval", cx=0.58, cy=-1.02, rx=0.55, ry=1.02, start_deg=-60.0, sweep_deg=-350.0),
                    P("smooth_spline", points=[(0.70, -0.55), (0.95, -0.10), (1.35, 0.05)]),
                ],
                entry=(0.86, -1.90),
                entry_type=AnchorType.TOP,
                exit_pt=(1.35, 0.05),
                exit_type=AnchorType.NONE,
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "R",
        "R латинская",
        [
            A(
                "LR_leg",
                "P с диагональной ножкой",
                1.45,
                [
                    P(
                        "down_retrace",
                        x_top=0.22,
                        y_top=-2.05,
                        x_bot=0.24,
                        y_bot=0.0,
                        x_next_top=0.26,
                        y_next_top=-2.0,
                    ),
                    P("arc", cx=0.58, cy=-1.52, rx=0.48, ry=0.50, start_deg=-125.0, sweep_deg=250.0),
                    P("smooth_spline", points=[(0.55, -1.05), (0.85, -0.50), (1.12, 0.0)]),
                    P("u_turn", x0=1.12, y_top=-0.05, xb=1.14, y_bot=0.0, x1=1.45, y_next=-0.28),
                ],
                entry=(0.22, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.45, -0.28),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "S",
        "S латинская",
        [
            A(
                "LS_curve",
                "большая S",
                1.20,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (1.02, -1.78),
                            (0.65, -2.08),
                            (0.22, -1.80),
                            (0.30, -1.25),
                            (0.92, -0.80),
                            (1.00, -0.25),
                            (0.55, 0.02),
                            (0.15, -0.20),
                            (0.60, -0.05),
                            (1.20, -0.28),
                        ],
                    )
                ],
                entry=(1.02, -1.78),
                entry_type=AnchorType.TOP,
                exit_pt=(1.20, -0.28),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "U",
        "U латинская",
        [
            A(
                "LU_cup",
                "широкая чаша с правой стойкой",
                1.50,
                [
                    P(
                        "u_turn",
                        x0=0.20,
                        y_top=-2.05,
                        xb=0.35,
                        y_bot=0.0,
                        x1=1.12,
                        y_next=-2.05,
                        roundness=0.85,
                        up_taper=0.10,
                    ),
                    P("u_turn", x0=1.12, y_top=-2.05, xb=1.16, y_bot=0.0, x1=1.50, y_next=-0.30),
                ],
                entry=(0.20, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.50, -0.30),
                lower=False,
                lig=False,
            ),
            A(
                "LU_open",
                "чаша с выходом наверх вправо",
                1.40,
                [
                    P(
                        "u_turn",
                        x0=0.20,
                        y_top=-2.05,
                        xb=0.40,
                        y_bot=0.0,
                        x1=1.15,
                        y_next=-2.05,
                        roundness=0.85,
                        up_taper=0.10,
                    ),
                    P("smooth_spline", points=[(1.15, -2.05), (1.28, -1.90), (1.40, -1.75)]),
                ],
                entry=(0.20, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.40, -1.75),
                exit_type=AnchorType.UPPER,
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "V",
        "V латинская",
        [
            A(
                "LV_vee",
                "широкая V",
                1.40,
                [
                    P(
                        "smooth_spline",
                        points=[(0.12, -2.05), (0.62, 0.0), (1.18, -2.05)],
                        sharp={1},
                        roundness=0.35,
                    ),
                    P("smooth_spline", points=[(1.18, -2.05), (1.32, -1.90), (1.40, -1.75)]),
                ],
                entry=(0.12, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.40, -1.75),
                exit_type=AnchorType.UPPER,
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "W",
        "W латинская",
        [
            A(
                "LW_double",
                "двойная V",
                1.95,
                [
                    P(
                        "smooth_spline",
                        points=[(0.10, -2.05), (0.48, 0.0), (0.92, -1.85), (1.38, 0.0), (1.85, -2.05)],
                        sharp={1, 3},
                        roundness=0.35,
                    )
                ],
                entry=(0.10, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.85, -2.05),
                exit_type=AnchorType.UPPER,
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "Y",
        "Y латинская",
        [
            A(
                "LY_fork",
                "развилка со стойкой",
                1.40,
                [
                    P("smooth_spline", points=[(0.12, -2.05), (0.62, -1.0), (1.15, -2.05)], sharp={1}),
                    P(
                        "smooth_spline",
                        points=[(1.15, -2.05), (0.64, -1.0), (0.64, 0.0), (1.10, -0.28)],
                        sharp={1},
                    ),
                ],
                entry=(0.12, -2.05),
                entry_type=AnchorType.TOP,
                exit_pt=(1.10, -0.28),
                lower=False,
                lig=False,
            ),
        ],
    )
    put(
        "Z",
        "Z латинская",
        [
            A(
                "LZ_zig",
                "зигзаг с нижней базой",
                1.35,
                [
                    P(
                        "smooth_spline",
                        points=[(0.12, -2.0), (1.15, -2.05), (0.15, 0.0), (1.20, 0.0), (1.35, -0.26)],
                        sharp={1, 2},
                        roundness=0.2,
                    )
                ],
                entry=(0.12, -2.0),
                entry_type=AnchorType.TOP,
                exit_pt=(1.35, -0.26),
                lower=False,
                lig=False,
            ),
        ],
    )

    return g


def build_digits() -> dict[str, GlyphEntry]:
    """Живые рукописные цифры (высота ~1.9 x-height, стоят на базовой линии y=0)."""
    g: dict[str, GlyphEntry] = {}

    def put(ch: str, name: str, allos: list) -> None:
        g[ch] = GlyphEntry(char=ch, name=name, default_allograph=allos[0].id, allographs=allos)

    common = dict(entry_type=AnchorType.TOP, lower=False, lig=False)

    put(
        "0",
        "ноль",
        [
            A(
                "d0_oval",
                "вытянутый овал",
                0.88,
                [P("oval", cx=0.40, cy=-0.95, rx=0.36, ry=0.95, start_deg=-80.0, sweep_deg=-350.0)],
                entry=(0.50, -1.88),
                exit_pt=(0.68, -1.55),
                exit_type=AnchorType.UPPER,
                **common,
            ),
            A(
                "d0_slash",
                "с диагональной чертой",
                0.90,
                [
                    P("oval", cx=0.40, cy=-0.95, rx=0.36, ry=0.95, start_deg=-80.0, sweep_deg=-352.0),
                    P("line", p0=(0.62, -1.45), p1=(0.18, -0.45)),
                ],
                entry=(0.50, -1.88),
                exit_pt=(0.18, -0.45),
                exit_type=AnchorType.NONE,
                tags=["slashed"],
                **common,
            ),
        ],
    )

    put(
        "1",
        "единица",
        [
            A(
                "d1_nose",
                "с носиком",
                0.72,
                [
                    P(
                        "smooth_spline",
                        points=[(0.08, -1.42), (0.42, -1.90), (0.38, 0.0)],
                        sharp={1},
                        roundness=0.25,
                    ),
                    P("smooth_spline", points=[(0.38, 0.0), (0.56, -0.05), (0.72, -0.22)]),
                ],
                entry=(0.08, -1.42),
                exit_pt=(0.72, -0.22),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d1_stick",
                "одиночная палочка",
                0.58,
                [P("smooth_spline", points=[(0.36, -1.90), (0.33, -0.90), (0.30, 0.0)], roundness=0.4)],
                entry=(0.36, -1.90),
                exit_pt=(0.30, 0.0),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d1_base",
                "с носиком и подставкой",
                0.82,
                [
                    P(
                        "smooth_spline",
                        points=[(0.08, -1.40), (0.42, -1.90), (0.38, 0.0)],
                        sharp={1},
                        roundness=0.25,
                    ),
                    P("smooth_spline", points=[(0.10, 0.0), (0.45, 0.02), (0.82, 0.0)]),
                ],
                entry=(0.08, -1.40),
                exit_pt=(0.82, 0.0),
                exit_type=AnchorType.NONE,
                tags=["serif_base"],
                **common,
            ),
        ],
    )

    put(
        "2",
        "двойка",
        [
            A(
                "d2_loop",
                "с петелькой у основания",
                0.92,
                [
                    P(
                        "smooth_spline",
                        points=[(0.06, -1.55), (0.35, -1.95), (0.72, -1.80), (0.70, -1.30), (0.12, -0.02)],
                    ),
                    P(
                        "smooth_spline",
                        points=[(0.12, -0.02), (0.04, 0.02), (0.20, -0.12), (0.55, 0.0), (0.92, -0.05)],
                    ),
                ],
                entry=(0.06, -1.55),
                exit_pt=(0.92, -0.05),
                exit_type=AnchorType.NONE,
                loops=[(0.12, -0.04, 0.07, 0.07)],
                **common,
            ),
            A(
                "d2_zigzag",
                "с острым углом (зигзаг)",
                0.90,
                [
                    P(
                        "smooth_spline",
                        points=[(0.06, -1.55), (0.35, -1.95), (0.72, -1.80), (0.68, -1.25), (0.08, 0.0)],
                        roundness=0.75,
                    ),
                    P("smooth_spline", points=[(0.08, 0.0), (0.50, 0.02), (0.90, 0.0)], sharp={0}),
                ],
                entry=(0.06, -1.55),
                exit_pt=(0.90, 0.0),
                exit_type=AnchorType.NONE,
                tags=["angular"],
                **common,
            ),
            A(
                "d2_wave",
                "с волнистой базой",
                0.94,
                [
                    P("arc", cx=0.40, cy=-1.45, rx=0.34, ry=0.48, start_deg=-145.0, sweep_deg=215.0),
                    P(
                        "smooth_spline",
                        points=[(0.62, -1.15), (0.30, -0.45), (0.10, 0.0), (0.45, -0.06), (0.94, 0.0)],
                    ),
                ],
                entry=(0.11, -1.68),
                exit_pt=(0.94, 0.0),
                exit_type=AnchorType.NONE,
                **common,
            ),
        ],
    )

    put(
        "3",
        "тройка",
        [
            A(
                "d3_round",
                "круглая (два полуовала)",
                0.86,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (0.10, -1.68),
                            (0.42, -1.95),
                            (0.70, -1.65),
                            (0.32, -1.0),
                            (0.76, -0.72),
                            (0.70, -0.15),
                            (0.32, 0.02),
                            (0.08, -0.15),
                        ],
                    )
                ],
                entry=(0.10, -1.68),
                exit_pt=(0.08, -0.15),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d3_flat",
                "с плоским верхом",
                0.88,
                [
                    P(
                        "smooth_spline",
                        points=[(0.10, -1.90), (0.76, -1.92), (0.34, -1.02)],
                        sharp={1, 2},
                        roundness=0.2,
                    ),
                    P(
                        "smooth_spline",
                        points=[(0.34, -1.02), (0.78, -0.85), (0.74, -0.20), (0.35, 0.02), (0.08, -0.14)],
                    ),
                ],
                entry=(0.10, -1.90),
                exit_pt=(0.08, -0.14),
                exit_type=AnchorType.NONE,
                tags=["flat_top"],
                **common,
            ),
            A(
                "d3_open",
                "широкая открытая",
                0.88,
                [
                    P("arc", cx=0.38, cy=-1.48, rx=0.34, ry=0.45, start_deg=-140.0, sweep_deg=240.0),
                    P(
                        "arc",
                        cx=0.40,
                        cy=-0.50,
                        rx=0.38,
                        ry=0.50,
                        start_deg=-100.0,
                        sweep_deg=235.0,
                        overshoot=0.02,
                    ),
                ],
                entry=(0.09, -1.71),
                exit_pt=(0.11, -0.19),
                exit_type=AnchorType.NONE,
                **common,
            ),
        ],
    )

    put(
        "4",
        "четвёрка",
        [
            A(
                "d4_open",
                "открытая",
                0.96,
                [
                    P(
                        "smooth_spline",
                        points=[(0.62, -1.92), (0.06, -0.62), (0.88, -0.62)],
                        sharp={1},
                        roundness=0.25,
                    ),
                    P("smooth_spline", points=[(0.64, -1.55), (0.62, -0.30), (0.60, 0.0)]),
                ],
                entry=(0.62, -1.92),
                exit_pt=(0.60, 0.0),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d4_closed",
                "замкнутая (треугольник)",
                0.96,
                [
                    P(
                        "smooth_spline",
                        points=[(0.62, -1.92), (0.06, -0.62), (0.82, -0.62)],
                        sharp={1},
                        roundness=0.25,
                    ),
                    P("smooth_spline", points=[(0.88, -0.62), (0.62, -0.62), (0.62, -1.92)], sharp={1}),
                    P("smooth_spline", points=[(0.62, -1.92), (0.62, -0.62), (0.60, 0.0), (0.96, -0.18)]),
                ],
                entry=(0.62, -1.92),
                exit_pt=(0.96, -0.18),
                exit_type=AnchorType.NONE,
                tags=["closed"],
                **common,
            ),
            A(
                "d4_cursive",
                "курсивная с петелькой",
                0.98,
                [
                    P(
                        "smooth_spline",
                        points=[(0.58, -1.95), (0.08, -0.65), (0.85, -0.60)],
                        sharp={1},
                        roundness=0.4,
                    ),
                    P(
                        "smooth_spline",
                        points=[(0.65, -1.90), (0.58, -0.40), (0.56, 0.02), (0.70, -0.10), (0.98, -0.15)],
                    ),
                ],
                entry=(0.58, -1.95),
                exit_pt=(0.98, -0.15),
                exit_type=AnchorType.NONE,
                **common,
            ),
        ],
    )

    put(
        "5",
        "пятёрка",
        [
            A(
                "d5_flag",
                "с верхним флажком",
                0.90,
                [
                    P(
                        "smooth_spline",
                        points=[(0.78, -1.92), (0.28, -1.92), (0.22, -1.05)],
                        sharp={1},
                        roundness=0.2,
                    ),
                    P(
                        "smooth_spline",
                        points=[
                            (0.22, -1.05),
                            (0.62, -1.18),
                            (0.78, -0.65),
                            (0.60, -0.08),
                            (0.25, 0.02),
                            (0.06, -0.15),
                        ],
                    ),
                ],
                entry=(0.78, -1.92),
                exit_pt=(0.06, -0.15),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d5_two_stroke",
                "в два штриха (стойка + перекладина)",
                0.90,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (0.30, -1.92),
                            (0.22, -1.05),
                            (0.62, -1.18),
                            (0.78, -0.65),
                            (0.60, -0.08),
                            (0.25, 0.02),
                            (0.06, -0.15),
                        ],
                        sharp={1},
                    ),
                    P("line", p0=(0.20, -1.92), p1=(0.80, -1.92)),
                ],
                entry=(0.30, -1.92),
                exit_pt=(0.80, -1.92),
                exit_type=AnchorType.NONE,
                **common,
            ),
        ],
    )

    put(
        "6",
        "шестёрка",
        [
            A(
                "d6_loop",
                "с нижней петлёй",
                0.88,
                [
                    P("smooth_spline", points=[(0.68, -1.90), (0.35, -1.65), (0.14, -0.85), (0.16, -0.25)]),
                    P("oval", cx=0.44, cy=-0.46, rx=0.30, ry=0.46, start_deg=-165.0, sweep_deg=-340.0),
                ],
                entry=(0.68, -1.90),
                exit_pt=(0.25, -0.82),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d6_curl",
                "с завитком сверху",
                0.88,
                [
                    P(
                        "smooth_spline",
                        points=[(0.74, -1.75), (0.55, -1.95), (0.25, -1.55), (0.12, -0.75), (0.16, -0.25)],
                    ),
                    P("oval", cx=0.44, cy=-0.46, rx=0.30, ry=0.46, start_deg=-165.0, sweep_deg=-345.0),
                ],
                entry=(0.74, -1.75),
                exit_pt=(0.26, -0.84),
                exit_type=AnchorType.NONE,
                **common,
            ),
        ],
    )

    put(
        "7",
        "семёрка",
        [
            A(
                "d7_plain",
                "без перекладины",
                0.88,
                [
                    P("smooth_spline", points=[(0.06, -1.82), (0.40, -1.92), (0.80, -1.90)], roundness=0.5),
                    P("smooth_spline", points=[(0.80, -1.90), (0.55, -0.95), (0.34, 0.0)], roundness=0.25),
                ],
                entry=(0.06, -1.82),
                exit_pt=(0.34, 0.0),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d7_bar",
                "с перекладиной посередине",
                0.88,
                [
                    P("smooth_spline", points=[(0.06, -1.82), (0.40, -1.92), (0.80, -1.90)], roundness=0.5),
                    P("smooth_spline", points=[(0.80, -1.90), (0.55, -0.95), (0.34, 0.0)], roundness=0.25),
                ],
                post=[P("line", role="crossbar", p0=(0.28, -0.95), p1=(0.72, -0.95))],
                entry=(0.06, -1.82),
                exit_pt=(0.34, 0.0),
                exit_type=AnchorType.NONE,
                tags=["crossbar"],
                **common,
            ),
            A(
                "d7_hook",
                "с загнутым носиком и перекладиной",
                0.90,
                [
                    P(
                        "smooth_spline",
                        points=[(0.08, -1.60), (0.04, -1.88), (0.80, -1.90)],
                        sharp={1},
                        roundness=0.3,
                    ),
                    P("smooth_spline", points=[(0.80, -1.90), (0.52, -0.90), (0.36, 0.0)]),
                ],
                post=[P("line", role="crossbar", p0=(0.28, -0.92), p1=(0.70, -0.92))],
                entry=(0.08, -1.60),
                exit_pt=(0.36, 0.0),
                exit_type=AnchorType.NONE,
                tags=["crossbar"],
                **common,
            ),
        ],
    )

    put(
        "8",
        "восьмёрка",
        [
            A(
                "d8_figure",
                "восьмёрка-перекрёсток",
                0.86,
                [
                    P("arc", cx=0.40, cy=-1.45, rx=0.27, ry=0.45, start_deg=90.0, sweep_deg=-360.0),
                    P(
                        "smooth_spline",
                        points=[
                            (0.40, -1.0),
                            (0.72, -0.65),
                            (0.68, -0.15),
                            (0.40, 0.0),
                            (0.10, -0.20),
                            (0.12, -0.65),
                            (0.40, -1.0),
                        ],
                    ),
                ],
                entry=(0.40, -1.0),
                exit_pt=(0.40, -1.0),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d8_s",
                "S-образная непрерывная",
                0.86,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (0.66, -1.65),
                            (0.30, -1.92),
                            (0.12, -1.55),
                            (0.68, -0.45),
                            (0.68, -0.10),
                            (0.35, 0.02),
                            (0.10, -0.30),
                            (0.20, -0.80),
                            (0.66, -1.65),
                        ],
                    )
                ],
                entry=(0.66, -1.65),
                exit_pt=(0.66, -1.65),
                exit_type=AnchorType.NONE,
                **common,
            ),
        ],
    )

    put(
        "9",
        "девятка",
        [
            A(
                "d9_loop",
                "с петелькой внизу хвоста",
                0.88,
                [
                    P("oval", cx=0.42, cy=-1.45, rx=0.31, ry=0.46, start_deg=15.0, sweep_deg=-355.0),
                    P(
                        "smooth_spline",
                        points=[
                            (0.72, -1.40),
                            (0.66, -0.60),
                            (0.50, -0.05),
                            (0.22, 0.0),
                            (0.18, -0.12),
                            (0.42, -0.12),
                            (0.82, -0.10),
                        ],
                    ),
                ],
                entry=(0.72, -1.37),
                exit_pt=(0.82, -0.10),
                exit_type=AnchorType.NONE,
                **common,
            ),
            A(
                "d9_straight",
                "с прямым хвостом",
                0.86,
                [
                    P("oval", cx=0.42, cy=-1.45, rx=0.31, ry=0.46, start_deg=10.0, sweep_deg=-355.0),
                    P("smooth_spline", points=[(0.73, -1.48), (0.64, -0.70), (0.52, 0.0)]),
                ],
                entry=(0.73, -1.40),
                exit_pt=(0.52, 0.0),
                exit_type=AnchorType.NONE,
                tags=["straight"],
                **common,
            ),
            A(
                "d9_curve",
                "с плавным изгибом хвоста влево",
                0.86,
                [
                    P("oval", cx=0.42, cy=-1.45, rx=0.31, ry=0.46, start_deg=10.0, sweep_deg=-355.0),
                    P("smooth_spline", points=[(0.73, -1.48), (0.68, -0.55), (0.45, 0.0), (0.12, -0.10)]),
                ],
                entry=(0.73, -1.40),
                exit_pt=(0.12, -0.10),
                exit_type=AnchorType.NONE,
                **common,
            ),
        ],
    )

    return g


def _scaled_strokes(
    strokes: list[StrokeSpec], scale: float, dy: float, role: str = "body"
) -> list[StrokeSpec]:
    """Bake scaled/shifted superscript variants (², ³) as explicit cubic Beziers."""
    out: list[StrokeSpec] = []
    for st in strokes:
        b = [
            tuple((round(pt[0] * scale, 4), round(pt[1] * scale + dy, 4)) for pt in seg)  # type: ignore[misc]
            for seg in st.beziers
        ]
        out.append(StrokeSpec(role=role if st.role == "body" else st.role, beziers=b, prim=None))
    return out


def build_punctuation(digits: dict[str, GlyphEntry]) -> dict[str, GlyphEntry]:
    g: dict[str, GlyphEntry] = {}

    def put(ch: str, name: str, allos: list) -> None:
        g[ch] = GlyphEntry(char=ch, name=name, default_allograph=allos[0].id, allographs=allos)

    sym = dict(entry_type=AnchorType.NONE, exit_type=AnchorType.NONE, lower=False, lig=False)

    g[" "] = GlyphEntry(
        char=" ",
        name="пробел",
        default_allograph="space",
        allographs=[A("space", "пробел", 1.0, [], exit_pt=(1.0, 0.0), **sym)],
    )
    g["\t"] = GlyphEntry(
        char="\t",
        name="табуляция",
        default_allograph="tab",
        allographs=[A("tab", "табуляция", 2.0, [], exit_pt=(2.0, 0.0), **sym)],
    )

    put(
        ".",
        "точка",
        [
            A(
                "dot_pt",
                "точка-кружок",
                0.42,
                [P("dot", cx=0.14, cy=-0.07, r=0.06)],
                entry=(0.14, -0.07),
                exit_pt=(0.42, 0.0),
                **sym,
            ),
        ],
    )
    put(
        ",",
        "запятая",
        [
            A(
                "comma",
                "запятая с хвостиком",
                0.46,
                [
                    P("arc", cx=0.16, cy=-0.08, rx=0.07, ry=0.07, start_deg=-90.0, sweep_deg=300.0),
                    P("smooth_spline", points=[(0.18, -0.03), (0.14, 0.20), (0.02, 0.38)]),
                ],
                exit_pt=(0.46, 0.0),
                **sym,
            ),
        ],
    )
    put(
        ";",
        "точка с запятой",
        [
            A(
                "semicolon",
                "точка и запятая",
                0.48,
                [
                    P("arc", cx=0.16, cy=-0.08, rx=0.07, ry=0.07, start_deg=-90.0, sweep_deg=300.0),
                    P("smooth_spline", points=[(0.18, -0.03), (0.14, 0.20), (0.02, 0.38)]),
                ],
                post=[P("dot", role="diacritic", cx=0.18, cy=-0.88, r=0.06)],
                exit_pt=(0.48, 0.0),
                **sym,
            ),
        ],
    )
    put(
        ":",
        "двоеточие",
        [
            A(
                "colon",
                "две точки",
                0.44,
                [P("dot", cx=0.16, cy=-0.10, r=0.06)],
                post=[P("dot", role="diacritic", cx=0.16, cy=-0.85, r=0.06)],
                exit_pt=(0.44, 0.0),
                **sym,
            ),
        ],
    )
    put(
        "!",
        "восклицательный знак",
        [
            A(
                "excl",
                "штрих и точка",
                0.50,
                [P("smooth_spline", points=[(0.24, -1.92), (0.22, -1.10), (0.18, -0.35)])],
                post=[P("dot", role="diacritic", cx=0.16, cy=-0.05, r=0.065)],
                exit_pt=(0.50, 0.0),
                **sym,
            ),
        ],
    )
    put(
        "?",
        "вопросительный знак",
        [
            A(
                "quest",
                "крючок и точка",
                0.82,
                [
                    P(
                        "smooth_spline",
                        points=[
                            (0.06, -1.58),
                            (0.32, -1.95),
                            (0.64, -1.80),
                            (0.60, -1.30),
                            (0.32, -0.85),
                            (0.30, -0.35),
                        ],
                    )
                ],
                post=[P("dot", role="diacritic", cx=0.28, cy=-0.05, r=0.065)],
                exit_pt=(0.82, 0.0),
                **sym,
            ),
        ],
    )
    for ch, w, name in (("-", 0.42, "дефис"), ("–", 0.78, "среднее тире"), ("—", 1.15, "длинное тире")):
        put(
            ch,
            name,
            [
                A(
                    f"dash_{w}",
                    name,
                    w + 0.20,
                    [P("smooth_spline", points=[(0.08, -0.58), (w * 0.5, -0.60), (w, -0.57)])],
                    exit_pt=(w + 0.20, -0.58),
                    **sym,
                ),
            ],
        )
    put(
        "_",
        "подчёркивание",
        [
            A(
                "under",
                "нижняя черта",
                1.00,
                [P("line", p0=(0.02, 0.38), p1=(0.92, 0.38))],
                exit_pt=(1.0, 0.38),
                **sym,
            ),
        ],
    )
    put(
        "(",
        "левая скобка",
        [
            A(
                "lparen",
                "левая дуга",
                0.62,
                [P("arc", cx=0.52, cy=-0.48, rx=0.36, ry=1.45, start_deg=-48.0, sweep_deg=-264.0)],
                exit_pt=(0.44, 0.96),
                **sym,
            ),
        ],
    )
    put(
        ")",
        "правая скобка",
        [
            A(
                "rparen",
                "правая дуга",
                0.62,
                [P("arc", cx=0.10, cy=-0.48, rx=0.36, ry=1.45, start_deg=-132.0, sweep_deg=264.0)],
                exit_pt=(0.18, 0.96),
                **sym,
            ),
        ],
    )
    put(
        "[",
        "левая квадратная скобка",
        [
            A(
                "lbrack",
                "левая квадратная",
                0.58,
                [
                    P(
                        "smooth_spline",
                        points=[(0.44, -1.92), (0.16, -1.92), (0.16, 0.35), (0.44, 0.35)],
                        sharp={1, 2},
                    )
                ],
                exit_pt=(0.44, 0.35),
                **sym,
            ),
        ],
    )
    put(
        "]",
        "правая квадратная скобка",
        [
            A(
                "rbrack",
                "правая квадратная",
                0.58,
                [
                    P(
                        "smooth_spline",
                        points=[(0.12, -1.92), (0.40, -1.92), (0.40, 0.35), (0.12, 0.35)],
                        sharp={1, 2},
                    )
                ],
                exit_pt=(0.12, 0.35),
                **sym,
            ),
        ],
    )
    put(
        "«",
        "левая кавычка-ёлочка",
        [
            A(
                "lguill",
                "две левые галочки",
                0.96,
                [
                    P("smooth_spline", points=[(0.38, -0.88), (0.12, -0.52), (0.38, -0.16)], sharp={1}),
                    P("smooth_spline", points=[(0.78, -0.88), (0.52, -0.52), (0.78, -0.16)], sharp={1}),
                ],
                exit_pt=(0.96, -0.52),
                **sym,
            ),
        ],
    )
    put(
        "»",
        "правая кавычка-ёлочка",
        [
            A(
                "rguill",
                "две правые галочки",
                0.96,
                [
                    P("smooth_spline", points=[(0.18, -0.88), (0.44, -0.52), (0.18, -0.16)], sharp={1}),
                    P("smooth_spline", points=[(0.58, -0.88), (0.84, -0.52), (0.58, -0.16)], sharp={1}),
                ],
                exit_pt=(0.96, -0.52),
                **sym,
            ),
        ],
    )
    put(
        '"',
        "кавычка",
        [
            A(
                "dquote",
                "двойная верхняя кавычка",
                0.62,
                [
                    P("line", p0=(0.20, -1.95), p1=(0.12, -1.48)),
                    P("line", p0=(0.46, -1.95), p1=(0.38, -1.48)),
                ],
                exit_pt=(0.62, -1.50),
                **sym,
            ),
        ],
    )
    put(
        "'",
        "апостроф",
        [
            A(
                "squote",
                "одиночная верхняя",
                0.36,
                [P("line", p0=(0.18, -1.95), p1=(0.10, -1.48))],
                exit_pt=(0.36, -1.50),
                **sym,
            ),
        ],
    )
    put(
        "№",
        "знак номера",
        [
            A(
                "numero",
                "N и малое о с чертой",
                1.85,
                [
                    P(
                        "down_retrace",
                        x_top=0.16,
                        y_top=-1.88,
                        x_bot=0.18,
                        y_bot=0.0,
                        x_next_top=0.20,
                        y_next_top=-1.85,
                    ),
                    P("line", p0=(0.20, -1.85), p1=(0.88, 0.0)),
                    P("line", p0=(0.88, 0.0), p1=(0.88, -1.88)),
                    P("oval", cx=1.38, cy=-1.48, rx=0.22, ry=0.28, start_deg=-60.0, sweep_deg=-350.0),
                    P("smooth_spline", points=[(1.06, -0.78), (1.40, -0.80), (1.78, -0.78)]),
                ],
                exit_pt=(1.85, -0.78),
                **sym,
            ),
        ],
    )
    put(
        "%",
        "процент",
        [
            A(
                "percent",
                "два кружка и косая черта",
                1.25,
                [
                    P("line", p0=(0.98, -1.95), p1=(0.12, 0.0)),
                    P("oval", cx=0.24, cy=-1.68, rx=0.17, ry=0.20, start_deg=-90.0, sweep_deg=-355.0),
                    P("oval", cx=0.86, cy=-0.26, rx=0.17, ry=0.20, start_deg=-90.0, sweep_deg=-355.0),
                ],
                exit_pt=(1.25, -0.26),
                **sym,
            ),
        ],
    )
    put(
        "°",
        "градус",
        [
            A(
                "degree",
                "маленький кружок сверху",
                0.56,
                [P("oval", cx=0.24, cy=-1.74, rx=0.17, ry=0.18, start_deg=-90.0, sweep_deg=-355.0)],
                exit_pt=(0.56, -1.74),
                **sym,
            ),
        ],
    )
    put(
        "+",
        "плюс",
        [
            A(
                "plus",
                "крест",
                0.96,
                [P("line", p0=(0.46, -1.30), p1=(0.46, -0.10))],
                post=[P("line", role="crossbar", p0=(0.10, -0.70), p1=(0.84, -0.70))],
                exit_pt=(0.96, -0.70),
                **sym,
            ),
        ],
    )
    put(
        "=",
        "равно",
        [
            A(
                "equals",
                "две черты",
                0.96,
                [P("smooth_spline", points=[(0.10, -0.90), (0.48, -0.92), (0.86, -0.90)])],
                post=[
                    P("smooth_spline", role="crossbar", points=[(0.10, -0.45), (0.48, -0.47), (0.86, -0.45)])
                ],
                exit_pt=(0.96, -0.45),
                **sym,
            ),
        ],
    )
    put(
        "*",
        "звёздочка",
        [
            A(
                "asterisk",
                "три перекрестных штриха",
                0.80,
                [
                    P("line", p0=(0.38, -1.85), p1=(0.38, -1.05)),
                    P("line", p0=(0.06, -1.68), p1=(0.70, -1.22)),
                    P("line", p0=(0.06, -1.22), p1=(0.70, -1.68)),
                ],
                exit_pt=(0.80, -1.45),
                **sym,
            ),
        ],
    )
    put(
        "×",
        "знак умножения",
        [
            A(
                "times",
                "косой крест",
                0.92,
                [P("line", p0=(0.14, -1.26), p1=(0.78, -0.18))],
                post=[P("line", role="crossbar", p0=(0.78, -1.26), p1=(0.14, -0.18))],
                exit_pt=(0.92, -0.72),
                **sym,
            ),
        ],
    )
    put(
        "/",
        "косая черта",
        [
            A(
                "slash",
                "диагональ снизу вверх",
                0.78,
                [P("smooth_spline", points=[(0.06, 0.15), (0.36, -0.90), (0.66, -1.95)])],
                exit_pt=(0.78, -1.95),
                **sym,
            ),
        ],
    )

    # Superscripts ² and ³ (raised by 1.05, scale 0.56)
    for sup, base in (("²", "2"), ("³", "3")):
        src = digits[base].allographs[0]
        sc, dy = 0.56, -1.08
        put(
            sup,
            f"верхний индекс {base}",
            [
                A(
                    f"sup_{base}",
                    f"надстрочная {base}",
                    round(src.advance * sc + 0.14, 3),
                    _scaled_strokes(src.body, sc, dy),
                    exit_pt=(round(src.advance * sc + 0.14, 3), -1.08),
                    **{**sym, "entry": (round(src.entry[0] * sc, 4), round(src.entry[1] * sc + dy, 4))},
                ),
            ],
        )

    return g
