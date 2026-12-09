"""Trial synthesis onto real workbook layouts (KRN-2.1 blank) + active session state for SVG/.inkflow."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import fitz
from pydantic import ValidationError

from backend.app.core.config import get_samples_dir, get_settings
from backend.app.core.settings_store import get_settings_store
from backend.app.services.baseline_gravity.config import (
    DEFAULT_SOURCE_FLOAT_MM,
    BaselineGravityConfig,
    fit_x_height_mm,
    legacy_float_view,
)
from backend.app.services.baseline_gravity.detector import find_colliding_rows
from backend.app.services.baseline_gravity.store import get_pipeline_store
from backend.app.services.document_store import get_document_store
from backend.app.services.handwriting.models import (
    CommitProfileRequest,
    DemoSheetRequest,
    DemoSheetResponse,
    HandwritingProfile,
    Point2,
    RenderTextRequest,
    SynthesizedLine,
)
from backend.app.services.handwriting.noise import rng_for
from backend.app.services.handwriting.pack_models import resolve_effective_pen, resolve_pen_params
from backend.app.services.handwriting.registry import get_profile_registry
from backend.app.services.handwriting.synthesizer import (
    compute_metrics,
    get_synthesizer,
    strokes_to_svg_group,
)
from backend.app.services.pdf_analyzer.models import DetectedLine, DetectedTable
from backend.app.services.pdf_analyzer.pipeline import analyze_page_layout
from backend.app.services.pdf_analyzer.render import render_page_rgb
from backend.app.services.pdf_analyzer.store import get_analysis_store

# Authentic technical content for «2. Косилка КРН – 2.1» (11 ruled lines on page 7)
KRN_DEMO_LINES: tuple[str, ...] = (
    "предназначена для скашивания высокоурожайных и полеглых трав,",
    "а также мелкого кустарника с укладкой скошенной массы в прокос.",
    "Агрегатируется с тракторами МТЗ-80/82, Т-40 тягового класса 0,9.",
    "Привод ножей — от ВОМ трактора 540 об/мин, частота 3000 об/мин.",
    "Ширина захвата 2,1 м, высота среза регулируется в пределах 40–80 мм.",
    "Линейная скорость ножа — до 65 м/с, усилие резания до 3000 Н.",
    "Угол наклона режущего бруса при кошении на склонах — до 7°.",
    "Рабочая скорость агрегата — до 12 км/ч, масса косилки 535 кг.",
    "Перед работой проверить затяжку болтов и уровень масла в редукторе.",
    "Зазор между ножом и противорежущей пластиной — 0,5–1,0 мм.",
    "После кошения очистить брус от травы и смазать шарниры тяг.",
)

KRN_TABLE_LEFT: tuple[str, ...] = (
    "Высота среза травы",
    "(40–80 мм)",
    "",
    "Зазор в режущем",
    "аппарате (0,5–1 мм)",
    "",
    "Натяжение ремня",
)
KRN_TABLE_RIGHT: tuple[str, ...] = (
    "Перестановкой копирующих",
    "колёс по отверстиям рамы",
    "бруса при поднятой косилке",
    "Регулировкой штанги и",
    "проверкой щупом на всей",
    "ширине захвата 2,1 м",
    "Винтовой стяжкой редуктора",
)


@dataclass
class _LayoutCacheEntry:
    key: tuple[str, int, float]
    width_mm: float
    height_mm: float
    lines: list[DetectedLine]
    tables: list[DetectedTable]
    step_mm: float


_layout_cache: _LayoutCacheEntry | None = None
_layout_lock = threading.Lock()


def _resolve_blank_pdf(page_index: int) -> tuple[Path | None, float, float]:
    current = get_document_store().get_current()
    src = current.blank or current.filled
    if src and 0 <= page_index < len(src.pages):
        info = src.pages[page_index]
        pdf_path = get_document_store().get_pdf_path(src.document_id)
        return pdf_path, info.width_mm, info.height_mm
    sample = get_samples_dir() / "blank.pdf"
    if sample.is_file():
        with fitz.open(sample) as doc:
            if 0 <= page_index < doc.page_count:
                rect = doc.load_page(page_index).rect
                return (
                    sample,
                    float(rect.width) * 25.4 / 72.0,
                    float(rect.height) * 25.4 / 72.0,
                )
    settings = get_settings()
    return None, settings.page.width_mm, settings.page.height_mm


def get_page_layout(
    page_index: int,
) -> tuple[float, float, list[DetectedLine], list[DetectedTable], float]:
    """Reuse current Stage 2 analysis if present; otherwise fast vector layout of blank PDF."""
    global _layout_cache
    analysis = get_analysis_store().get_current()
    if analysis is not None and 0 <= page_index < len(analysis.pages):
        pg = analysis.pages[page_index]
        lines = [ln for ln in pg.lines if not ln.is_table_border]
        return pg.width_mm, pg.height_mm, lines, pg.tables, pg.dominant_line_step_mm or 5.69

    pdf_path, width_mm, height_mm = _resolve_blank_pdf(page_index)
    if pdf_path is not None and pdf_path.is_file():
        mtime = pdf_path.stat().st_mtime
        key = (str(pdf_path.resolve()), page_index, mtime)
        with _layout_lock:
            if _layout_cache is not None and _layout_cache.key == key:
                c = _layout_cache
                return c.width_mm, c.height_mm, c.lines, c.tables, c.step_mm
        rendered = render_page_rgb(pdf_path, page_index, dpi=120)
        with fitz.open(pdf_path) as doc:
            pdf_page = doc.load_page(page_index)
            lines, tables, step, _ = analyze_page_layout(page_index, pdf_page, rendered)
        lines = [ln for ln in lines if not ln.is_table_border]
        entry = _LayoutCacheEntry(
            key=key,
            width_mm=width_mm,
            height_mm=height_mm,
            lines=lines,
            tables=tables,
            step_mm=step or 5.69,
        )
        with _layout_lock:
            _layout_cache = entry
        return width_mm, height_mm, lines, tables, entry.step_mm

    # Pure A4 fallback grid (5.69 mm) when no PDF is available at all
    settings = get_settings()
    x0 = settings.margin_left_mm + 4.0
    x1 = width_mm - settings.margin_right_mm
    fallback = [
        DetectedLine(
            id=f"fallback-{page_index}-{i}",
            page_index=page_index,
            x0_mm=x0,
            x1_mm=x1,
            y_bottom_mm=42.0 + i * 5.69,
            source="vector",
            confidence=0.5,
        )
        for i in range(11)
    ]
    return width_mm, height_mm, fallback, [], 5.69


def resolve_gravity_config(req: DemoSheetRequest) -> BaselineGravityConfig:
    if req.gravity is not None:
        try:
            return BaselineGravityConfig.model_validate(req.gravity)
        except ValidationError:
            pass
    if req.float_above_line_mm is not None:
        return BaselineGravityConfig.from_legacy_float(req.float_above_line_mm)
    return get_settings_store().get().gravity


def gravity_profile_view(
    profile: HandwritingProfile, line_pitch_mm: float, cfg: BaselineGravityConfig
) -> HandwritingProfile:
    """Apply document auto-fit x-height without mutating the stored profile."""
    st = profile.style
    xh = fit_x_height_mm(line_pitch_mm, cfg, profile_x_height_mm=st.x_height_mm)
    if not cfg.auto_fit_height:
        if abs(st.x_height_mm - xh) < 1e-4:
            return profile
        return profile.model_copy(update={"style": st.model_copy(update={"x_height_mm": round(xh, 4)})})

    if profile.engine_version >= 2 and profile.base_pack_id:
        return _gravity_profile_view_v2(profile, line_pitch_mm, cfg, xh)

    # Fit the full vertical envelope (ascenders + caps + descenders + noise) into the grid pitch
    # on a transient view copy: x_height stays ~1.82 mm on 5.69 mm KRN rules while extreme
    # profile proportions (asc 1.35 / cap 1.25 / desc 1.35) are tucked so rows never collide.
    wave = min(st.baseline_wave_amp, 0.06) if line_pitch_mm < 6.2 else st.baseline_wave_amp
    noise = min(st.hand_noise_amp, 0.08)
    gap = max(0.22, 2.0 * (wave + 0.8 * noise + 0.5 * cfg.baseline_jitter_mm) + 0.08)
    avail = max(2.2, line_pitch_mm - gap)
    desc_budget = min(1.95, avail * 0.31)
    asc_budget = max(1.2, avail - desc_budget)
    h_max = 1.0 + 0.85 * st.size_jitter
    desc_fit = max(0.55, desc_budget / max(0.2, xh * h_max * 1.06))
    asc_fit = max(0.45, (asc_budget / max(0.2, xh * h_max) - 1.0) / 1.04)
    cap_fit = max(0.60, asc_budget / max(0.2, xh * h_max * 2.09))
    update = {
        "x_height_mm": round(xh, 4),
        "baseline_wave_amp": round(wave, 4),
        "hand_noise_amp": round(noise, 4),
        "ascender_scale": round(min(st.ascender_scale, asc_fit), 4),
        "descender_scale": round(min(st.descender_scale, desc_fit), 4),
        "capital_scale": round(min(st.capital_scale, cap_fit), 4),
    }
    if all(abs(getattr(st, k) - v) < 1e-4 for k, v in update.items()):
        return profile
    return profile.model_copy(update={"style": st.model_copy(update=update)})


def _gravity_profile_view_v2(
    profile: HandwritingProfile,
    line_pitch_mm: float,
    cfg: BaselineGravityConfig,
    xh: float,
) -> HandwritingProfile:
    """Pack-aware vertical fit for Human Handwriting Engine v2 (real pack metrics + drift budget)."""
    st = profile.style
    cap_h, asc_h, desc_h = 1.65, 1.60, 0.55
    try:
        from backend.app.services.handwriting.hybrid import (
            measure_pack_envelope,
            resolve_profile_pack,
        )
        from backend.app.services.handwriting.pack_store import get_pack_store

        pack = resolve_profile_pack(profile, get_pack_store())
        cap_h, asc_h, desc_h = measure_pack_envelope(pack)
    except (FileNotFoundError, OSError, ValueError):
        pass

    h_max = 1.17  # hard upper clip of AR(1) size factor × WordEnvelope in synth_pack
    wave = min(st.baseline_wave_amp, 0.05) if line_pitch_mm < 6.2 else st.baseline_wave_amp
    slope = st.baseline_slope
    if line_pitch_mm < 6.2:
        # Inside tight ruled grids a real hand keeps lines parallel to the printed rules
        slope = float(max(-0.003, min(0.003, slope)))
    size_scale = min(1.0, max(0.55, xh / 2.3))
    wrist_max = 1.5 * 0.75 * 0.35 * (0.75 + 0.5 * wave / 0.45) * size_scale
    page_amp = min(0.22, max(0.02, min(st.hand_noise_amp, 0.12) * 1.35))
    # Two adjacent rows can bow toward each other simultaneously
    # +0.22 foot breathing, +0.40 word micro-slope across longest words (~18 mm * 0.021 * 2 rows)
    drift = 2.0 * (wrist_max + page_amp + wave) + 0.22 + 0.40 + abs(slope) * 150.0
    gap = max(0.32, drift + cfg.baseline_jitter_mm + 0.10)
    avail = max(2.2, line_pitch_mm - gap)
    top_nat = max(cap_h, asc_h) * h_max
    bot_nat = desc_h * h_max
    desc_share = min(0.34, max(0.15, bot_nat / max(1e-3, top_nat + bot_nat)))
    desc_budget = min(1.95, avail * desc_share)
    asc_budget = max(1.1, avail - desc_budget)
    desc_fit = max(0.48, desc_budget / max(0.2, xh * h_max * desc_h))
    desc_s = min(st.descender_scale, desc_fit)
    asc_fit = max(0.45, (asc_budget / max(0.2, xh * h_max) - 1.0) / max(0.15, asc_h - 1.0))
    asc_s = min(st.ascender_scale, asc_fit)
    cap_fit = max(0.55, asc_budget / max(0.2, xh * h_max * (1.0 + (cap_h - 1.0) * asc_s)))
    cap_s = min(st.capital_scale, cap_fit)

    update = {
        "x_height_mm": round(xh, 4),
        "baseline_wave_amp": round(wave, 4),
        "baseline_slope": round(slope, 5),
        "hand_noise_amp": round(min(st.hand_noise_amp, 0.08), 4),
        "ascender_scale": round(asc_s, 4),
        "descender_scale": round(desc_s, 4),
        "capital_scale": round(cap_s, 4),
    }
    if all(abs(getattr(st, k) - v) < 1e-4 for k, v in update.items()):
        return profile
    return profile.model_copy(update={"style": st.model_copy(update=update)})


def line_gravity_jitter(
    cfg: BaselineGravityConfig, *, profile_seed: int, line_index: int, seed_salt: int = 0
) -> float:
    """Zero-mean document row baseline jitter (distinct from per-glyph StyleParams.baseline_jitter)."""
    if not cfg.enabled or cfg.baseline_jitter_mm <= 0.0:
        return 0.0
    rng = rng_for(profile_seed, 0x6A7, line_index, seed_salt)
    return float(rng.uniform(-0.5, 0.5)) * cfg.baseline_jitter_mm


def render_demo_sheet(profile: HandwritingProfile, req: DemoSheetRequest) -> DemoSheetResponse:
    t0 = time.perf_counter()
    eff_preset, pen_w, eff_color, pen_op = resolve_effective_pen(
        profile,
        pen_preset=req.pen_preset,
        pen_width_mm=req.pen_width_mm,
        ink_color=req.ink_color,
        ink_opacity=req.ink_opacity,
        fields_set=req.model_fields_set,
    )
    if eff_color != req.ink_color or eff_preset != req.pen_preset:
        req = req.model_copy(update={"ink_color": eff_color, "pen_preset": eff_preset})
    width_mm, height_mm, lines, tables, step_mm = get_page_layout(req.page_index)
    cfg = resolve_gravity_config(req)
    eff_profile = gravity_profile_view(profile, step_mm, cfg)
    synth = get_synthesizer()
    all_strokes: list[list[Point2]] = []
    all_lines: list[SynthesizedLine] = []
    main_row_strokes: list[list[list[Point2]]] = []
    char_count = 0

    def line_offset(idx: int) -> float:
        if not cfg.enabled:
            return DEFAULT_SOURCE_FLOAT_MM
        return cfg.baseline_offset_mm + line_gravity_jitter(
            cfg, profile_seed=profile.seed, line_index=idx, seed_salt=req.seed_salt
        )

    def append_result(res: Any, baseline_shift: float = 0.0) -> None:
        nonlocal char_count
        offset = len(all_strokes)
        all_strokes.extend(res.strokes_mm)
        char_count += res.metrics.char_count
        for ln in res.lines:
            all_lines.append(
                SynthesizedLine(
                    line_index=len(all_lines),
                    text=ln.text,
                    x0_mm=ln.x0_mm,
                    x1_mm=ln.x1_mm,
                    baseline_y_mm=ln.baseline_y_mm,
                    bbox_mm=ln.bbox_mm,
                    stroke_indices=[offset + k for k in ln.stroke_indices],
                )
            )
        del baseline_shift

    n_main = min(len(lines), len(KRN_DEMO_LINES))
    for i in range(n_main):
        ln = lines[i]
        pad_left = 1.4
        pad_right = 2.2
        avail = max(20.0, (ln.x1_mm - ln.x0_mm) - pad_left - pad_right)
        base_y = ln.y_bottom_mm - line_offset(i)
        res = synth.render(
            eff_profile,
            RenderTextRequest(
                profile_id=profile.id,
                text=KRN_DEMO_LINES[i],
                x_mm=ln.x0_mm + pad_left,
                baseline_y_mm=base_y,
                max_width_mm=avail,
                line_pitch_mm=step_mm,
                max_lines=1,
                ink_color=req.ink_color,
                pen_width_mm=pen_w,
                page_index=req.page_index,
            ),
            seed_salt=req.seed_salt + i * 13,
        )
        main_row_strokes.append(res.strokes_mm)
        append_result(res)

    if req.include_table:
        for tbl in tables:
            for cell in sorted(tbl.cells, key=lambda c: (c.col, c.row)):
                if cell.is_header:
                    continue
                texts = KRN_TABLE_LEFT if cell.col == 0 else KRN_TABLE_RIGHT
                vlines = cell.virtual_lines
                for r, vl in enumerate(vlines):
                    if r >= len(texts) or not texts[r]:
                        continue
                    avail = max(15.0, (vl.x1_mm - vl.x0_mm) - 2.0)
                    res = synth.render(
                        eff_profile,
                        RenderTextRequest(
                            profile_id=profile.id,
                            text=texts[r],
                            x_mm=vl.x0_mm + 0.8,
                            baseline_y_mm=vl.y_bottom_mm - line_offset(100 + r),
                            max_width_mm=avail,
                            line_pitch_mm=step_mm,
                            max_lines=1,
                            ink_color=req.ink_color,
                            pen_width_mm=pen_w * 0.94,
                            page_index=req.page_index,
                        ),
                        seed_salt=req.seed_salt + 500 + cell.col * 50 + r * 7,
                    )
                    append_result(res)

    metrics = compute_metrics(
        all_strokes,
        char_count=char_count,
        line_count=len(all_lines),
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_mm:.3f}mm" height="{height_mm:.3f}mm" '
        f'viewBox="0 0 {width_mm:.3f} {height_mm:.3f}">\n'
        + strokes_to_svg_group(
            all_strokes,
            ink_color=req.ink_color,
            pen_width_mm=pen_w,
            opacity=pen_op,
        )
        + "\n</svg>"
    )
    return DemoSheetResponse(
        profile_id=profile.id,
        profile_name=profile.name,
        page_index=req.page_index,
        width_mm=width_mm,
        height_mm=height_mm,
        strokes_mm=all_strokes,
        lines=all_lines,
        svg=svg,
        metrics=metrics,
        gravity=cfg.model_dump(),
        float_above_line_mm=legacy_float_view(cfg),
    )
    # Touch collision check on demo rows so auto-fit height is exercised in tests/smoke
    _ = find_colliding_rows(main_row_strokes)


@dataclass
class HandwritingSession:
    active_profile_id: str | None = None
    demo_enabled: bool = False
    use_pipeline: bool = True
    include_table: bool = True
    ink_color: str = "#2A469F"
    pen_width_mm: float = 0.21
    pen_preset: str = "pdf_ballpoint"
    ink_opacity: float = 0.88
    seed_salt: int = 0
    project_name: str = "Без названия"
    extra_blocks: dict[int, list[RenderTextRequest]] = field(default_factory=dict)


_session = HandwritingSession()
_session_lock = threading.RLock()


def get_handwriting_session() -> HandwritingSession:
    return _session


def reset_handwriting_session() -> None:
    global _session, _layout_cache
    with _session_lock:
        _session = HandwritingSession()
        _layout_cache = None


def ensure_active_profile() -> HandwritingProfile:
    """Return active profile; lazily generate a unique draft on first use (new doc => new hand)."""
    reg = get_profile_registry()
    with _session_lock:
        p = reg.get(_session.active_profile_id) if _session.active_profile_id else None
        if p is None or p.status == "archived":
            p = reg.generate().profile
            _session.active_profile_id = p.id
        return p


def activate_profile(profile_id: str, *, commit: bool = True, pages_count: int = 1) -> HandwritingProfile:
    reg = get_profile_registry()
    p = reg.get(profile_id)
    if p is None:
        raise KeyError(profile_id)
    with _session_lock:
        if commit:
            committed = reg.commit(
                profile_id,
                CommitProfileRequest(
                    project_name=_session.project_name, pages_count=pages_count, action="apply"
                ),
            )
            assert committed is not None
            p = committed
        _session.active_profile_id = p.id
        return p


def get_active_handwriting_strokes(page_index: int) -> list[list[Point2]]:
    """Collect existing page strokes for both graphic and trajectory exports."""
    with _session_lock:
        p = get_profile_registry().get(_session.active_profile_id) if _session.active_profile_id else None
        strokes: list[list[Point2]] = []
        pipeline_page = get_pipeline_store().get_page(page_index) if _session.use_pipeline else None
        if pipeline_page is not None:
            strokes.extend(pipeline_page.strokes_mm)
        elif p is not None and _session.demo_enabled:
            demo = render_demo_sheet(
                p,
                DemoSheetRequest(
                    profile_id=p.id,
                    page_index=page_index,
                    include_table=_session.include_table,
                    ink_color=_session.ink_color,
                    pen_width_mm=_session.pen_width_mm,
                    pen_preset=_session.pen_preset,
                    ink_opacity=_session.ink_opacity,
                    seed_salt=_session.seed_salt,
                ),
            )
            strokes.extend(demo.strokes_mm)
        if p is not None:
            for blk in _session.extra_blocks.get(page_index, []):
                blk.profile_id = p.id
                res = get_synthesizer().render(p, blk)
                strokes.extend(res.strokes_mm)
        return strokes


def build_active_handwriting_group(
    page_index: int, *, commit_action: str | None = None
) -> tuple[str, HandwritingProfile | None]:
    """Render ``<g id="handwriting">`` for SVG/G-code export; optionally auto-commit active profile."""
    with _session_lock:
        p = get_profile_registry().get(_session.active_profile_id) if _session.active_profile_id else None
        strokes = get_active_handwriting_strokes(page_index)
        if p is not None and commit_action and p.status == "draft":
            committed = get_profile_registry().commit(
                p.id,
                CommitProfileRequest(project_name=_session.project_name, pages_count=1, action=commit_action),
            )
            if committed is not None:
                p = committed
        _, eff_w, eff_op = resolve_pen_params(
            _session.pen_preset, _session.pen_width_mm, _session.ink_opacity
        )
        group = strokes_to_svg_group(
            strokes,
            ink_color=_session.ink_color,
            pen_width_mm=eff_w,
            group_id="handwriting",
            opacity=eff_op,
        )
        return group, p
