"""Monoline handwriting synthesizer: ligatures, contextual variation, Perlin hand noise & mm layout.

Pipeline (all output strictly in millimetres, origin top-left, Y down):
  text -> contextual allograph & per-glyph size/slant resolve (deterministic seed)
       -> greedy mm word-wrap with end-of-line squeeze
       -> shared-primitive cubic evaluation + C0 ligatures (bottom / hook / upper / top)
       -> micro-lift pauses & post-pass diacritics/crossbars at word end
       -> adaptive Riskus flattening (0.08–0.18 mm) + >=0.35 mm anti-blob loop guard
       -> baseline wave / slope / jitter + low-frequency 2D Perlin drift + arc-length tremor
"""

from __future__ import annotations

import math
import time
import unicodedata
from dataclasses import dataclass
from html import escape
from typing import Any

import numpy as np

from backend.app.services.handwriting.bezier import (
    dedupe_points,
    flatten_cubic,
    guard_small_loops,
    polyline_length,
)
from backend.app.services.handwriting.glyphs import GlyphLibrary, get_glyph_library
from backend.app.services.handwriting.models import (
    AllographDef,
    AnchorType,
    HandwritingProfile,
    Point2,
    RenderTextRequest,
    RenderTextResponse,
    StrokeMetrics,
    StyleParams,
    SynthesizedLine,
)
from backend.app.services.handwriting.noise import Perlin2D, Smooth1D, rng_for
from backend.app.services.handwriting.primitives import Cubic, Stroke

PointMm = tuple[float, float]

# Characters that never join across a boundary with letters/digits
_HARD_BREAK_CHARS = set(".,;:!?()[]«»\"'—–-+=*×/%°_ \t")
_DESC_ONLY_BREAK = set(".,;:!?()[]«»\"'—–-+=*×/%°_")


def _is_digit(ch: str) -> bool:
    return ch.isdigit() or ch in "²³"


def _normalize_char(ch: str) -> str:
    # Normalize decomposed ё/й (e + combining diaeresis) into precomposed forms
    if ord(ch) >= 0x300 and ord(ch) <= 0x36F:
        return ""
    return ch


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")


def _extract_lead_top(allo: AllographDef) -> Point2 | None:
    """Detect a copybook lead-in ``(0,0) -> (x_top, y_top<=-0.8)`` that fuses with incoming ligatures."""
    if allo.entry_type != AnchorType.BOTTOM or not allo.body:
        return None
    s0 = allo.body[0]
    if s0.prim is not None and s0.prim.prim == "smooth_spline":
        pts = s0.prim.params.get("points", [])
        if (
            isinstance(pts, list)
            and len(pts) == 3
            and abs(float(pts[0][0])) < 1e-4
            and abs(float(pts[0][1])) < 1e-4
            and float(pts[-1][1]) <= -0.80
        ):
            return (float(pts[-1][0]), float(pts[-1][1]))
    return None


@dataclass
class _ResolvedChar:
    ch: str
    allo: AllographDef
    sx: float
    sy: float
    tan_slant: float
    asc_scale: float
    desc_scale: float
    spacing_mm: float
    body: list[Stroke]
    post: list[Stroke]
    lead_top: Point2 | None = None

    @property
    def advance_mm(self) -> float:
        return self.allo.advance * self.sx


@dataclass
class _PlacedChar:
    rc: _ResolvedChar
    ox: float
    char_idx: int
    connect_from_prev: bool


def _transform_local(rc: _ResolvedChar, pt: Point2, ox: float, sx_mul: float = 1.0) -> PointMm:
    x, y = pt
    sy = rc.sy
    if y < -1.0 and rc.asc_scale != 1.0:
        yy = -sy + (y + 1.0) * sy * rc.asc_scale
    elif y > 0.0 and rc.desc_scale != 1.0:
        yy = y * sy * rc.desc_scale
    else:
        yy = y * sy
    xx = ox + x * rc.sx * sx_mul + (-yy) * rc.tan_slant
    return (xx, yy)


def _transform_stroke_local(
    rc: _ResolvedChar,
    stroke: Stroke,
    ox: float,
    rng: np.random.Generator,
    cp_jitter_norm: float,
    sx_mul: float = 1.0,
) -> Stroke:
    out: Stroke = []
    jx = rc.sx * sx_mul * cp_jitter_norm * 0.55
    jy = rc.sy * cp_jitter_norm * 0.55
    for p0, c1, c2, p1 in stroke:
        a = _transform_local(rc, p0, ox, sx_mul)
        d = _transform_local(rc, p1, ox, sx_mul)
        if out:
            a = out[-1][3]
        b0 = _transform_local(rc, c1, ox, sx_mul)
        c0 = _transform_local(rc, c2, ox, sx_mul)
        if cp_jitter_norm > 0.0:
            j = rng.normal(0.0, 1.0, 4)
            b = (b0[0] + float(j[0]) * jx, b0[1] + float(j[1]) * jy)
            c = (c0[0] + float(j[2]) * jx, c0[1] + float(j[3]) * jy)
        else:
            b, c = b0, c0
        out.append((a, b, c, d))
    return out


def _ligature_cubic(prev: _PlacedChar, curr: _PlacedChar, sx_mul: float) -> Cubic:
    """Build an anatomically faithful Russian copybook connector between two glyphs."""
    pr, cr = prev.rc, curr.rc
    ex, ey = _transform_local(pr, pr.allo.exit, prev.ox, sx_mul)
    nx, ny = _transform_local(cr, cr.allo.entry, curr.ox, sx_mul)
    sx = (pr.sx + cr.sx) * 0.5 * sx_mul
    sy = (pr.sy + cr.sy) * 0.5
    span = max(0.08 * sx, nx - ex)
    et = pr.allo.exit_type
    nt = cr.allo.entry_type

    if et == AnchorType.UPPER:
        if nt == AnchorType.HOOK:
            # о/в/б -> л/м/я: upper arc descending into the mandatory bottom-left hook loop
            c1 = (ex + 0.16 * sx, ey - 0.04 * sy)
            c2 = (nx - 0.14 * sx, ny - 0.22 * sy)
        elif nt == AnchorType.TOP:
            c1 = (ex + 0.25 * span + 0.05 * sx, ey - 0.05 * sy)
            c2 = (nx - 0.25 * span - 0.05 * sx, ny - 0.05 * sy)
        else:
            # о/в/б -> н/и/п/т: нижнее соединение — swing down-right to baseline entry
            c1 = (ex + 0.18 * sx + 0.20 * span, ey + 0.18 * sy)
            c2 = (nx - 0.08 * sx, ny - 0.30 * sy)
    else:
        if nt == AnchorType.HOOK:
            # bottom exit -> mandatory hook before л/м/я (ам, ал, им, шл)
            c1 = (ex + 0.35 * span + 0.04 * sx, -0.03 * sy)
            c2 = (nx - 0.09 * sx, ny - 0.05 * sy)
        elif nt == AnchorType.TOP:
            # а/и/ш -> о/2/3: верхнее соединение up to the top start of the oval
            c1 = (ex + 0.16 * sx + 0.25 * span, ey - 0.16 * sy)
            c2 = (nx - 0.22 * sx - 0.20 * span, ny - 0.04 * sy)
        else:
            # bottom -> bottom: shallow glide at baseline into next lead-in
            c1 = (ex + 0.40 * span, min(-0.02 * sy, ey * 0.35))
            c2 = (nx - 0.10 * sx, ny - 0.06 * sy)
    return ((ex, ey), c1, c2, (nx, ny))


class HandwritingSynthesizer:
    def __init__(self, library: GlyphLibrary | None = None) -> None:
        self._lib = library
        self._lead_top_cache: dict[int, Point2 | None] = {}

    @property
    def lib(self) -> GlyphLibrary:
        if self._lib is None:
            self._lib = get_glyph_library()
        return self._lib

    # -- allograph choice ---------------------------------------------------
    def _choose_allograph(
        self,
        profile: HandwritingProfile,
        ch: str,
        rng: np.random.Generator,
        recent_chars: list[str],
        recent_allo_ids: list[str],
    ) -> AllographDef:
        entry = self.lib.get(ch)
        assert entry is not None
        allos = entry.allographs
        if len(allos) == 1:
            return allos[0]

        by_id = {a.id: a for a in allos}
        sig_id = profile.allograph_signature.get(ch)
        primary = by_id.get(sig_id) if sig_id else None
        weights_map = profile.allograph_weights.get(ch, {})

        weights = np.zeros(len(allos), dtype=np.float64)
        for i, a in enumerate(allos):
            if primary is not None:
                w = 1.0 if a.id == primary.id else 0.12
            else:
                w = 1.0 if a.id == entry.default_allograph else 0.35
            if a.id in weights_map:
                w *= max(0.0, float(weights_map[a.id]))
            weights[i] = max(1e-4, w)

        # Immediate or near repeat (нн, мм, сс, 111, шеше): strongly prefer a different form
        if recent_allo_ids and ch == recent_chars[-1]:
            last_id = recent_allo_ids[-1]
            alternatives = [i for i, a in enumerate(allos) if a.id != last_id and weights[i] > 0.01]
            if alternatives and float(rng.random()) < 0.78:
                sub = weights[alternatives]
                sub = sub / sub.sum()
                return allos[int(rng.choice(alternatives, p=sub))]
            for i, a in enumerate(allos):
                if a.id == last_id:
                    weights[i] *= 0.22
        elif len(recent_allo_ids) >= 2 and ch == recent_chars[-2]:
            weights[[a.id == recent_allo_ids[-2] for a in allos]] *= 0.45

        probs = weights / weights.sum()
        return allos[int(rng.choice(len(allos), p=probs))]

    # -- per-word resolution (independent of line wrap) ---------------------
    def _resolve_word(
        self,
        profile: HandwritingProfile,
        word: str,
        page_index: int,
        word_idx: int,
        seed_salt: int,
        missing: set[str],
        line_count_hint: int = 6,
    ) -> list[_ResolvedChar]:
        style = profile.style
        lib = self.lib
        out: list[_ResolvedChar] = []
        recent_chars: list[str] = []
        recent_ids: list[str] = []
        for ci, raw_ch in enumerate(word):
            ch = _normalize_char(raw_ch)
            if not ch:
                continue
            if ch not in lib:
                missing.add(ch)
                ch = "?"
                if ch not in lib:
                    continue
            rng = rng_for(profile.seed, page_index, 0, word_idx, ci, seed_salt + 11)
            allo = self._choose_allograph(profile, ch, rng, recent_chars, recent_ids)
            body, post = lib.resolve_allograph_strokes(allo, style)

            is_cap = ch.isalpha() and ch.isupper()
            is_dig = _is_digit(ch)
            # Page-level mild fatigue is estimated from word position for wrap stability
            fat = style.fatigue_factor * min(1.0, word_idx / max(8.0, line_count_hint * 6.0))
            w_scale = 1.0 + float(rng.uniform(-1.0, 1.0)) * style.size_jitter * (1.0 + 0.2 * fat)
            h_scale = 1.0 + float(rng.uniform(-1.0, 1.0)) * style.size_jitter * 0.85
            slant = (
                style.slant_deg
                + fat * 1.2
                + float(rng.uniform(-1.0, 1.0)) * style.slant_jitter_deg * (1.0 + 0.25 * fat)
            )
            sy = style.x_height_mm * h_scale
            sx = style.x_height_mm * style.aspect_ratio * w_scale
            asc = style.ascender_scale
            desc = style.descender_scale
            if is_cap:
                sy *= style.capital_scale
                sx *= style.capital_scale * (1.0 + 0.10 * style.capital_flourish)
                asc = 1.0
                desc = 1.0
            elif is_dig:
                sy *= style.digit_scale
                sx *= style.digit_scale
                slant += style.digit_slant_delta
                asc = 1.0
                desc = 1.0

            spacing = style.letter_spacing * style.x_height_mm
            if ch in _DESC_ONLY_BREAK:
                spacing *= 0.35
            out.append(
                _ResolvedChar(
                    ch=ch,
                    allo=allo,
                    sx=sx,
                    sy=sy,
                    tan_slant=math.tan(math.radians(slant)),
                    asc_scale=asc,
                    desc_scale=desc,
                    spacing_mm=spacing,
                    body=body,
                    post=post,
                    lead_top=self._lead_top(allo),
                )
            )
            recent_chars.append(ch)
            recent_ids.append(allo.id)
            if len(recent_chars) > 3:
                recent_chars.pop(0)
                recent_ids.pop(0)
        return out

    def _lead_top(self, allo: AllographDef) -> Point2 | None:
        key = id(allo)
        if key not in self._lead_top_cache:
            if len(self._lead_top_cache) >= 2048:
                self._lead_top_cache.clear()
            self._lead_top_cache[key] = _extract_lead_top(allo)
        return self._lead_top_cache[key]

    @staticmethod
    def _word_natural_width(chars: list[_ResolvedChar]) -> float:
        if not chars:
            return 0.0
        total = sum(rc.advance_mm for rc in chars)
        total += sum(chars[i].spacing_mm for i in range(len(chars) - 1))
        return total

    # -- public render ------------------------------------------------------
    def measure_words_mm(
        self,
        profile: HandwritingProfile,
        text: str,
        *,
        page_index: int = 0,
        seed_salt: int = 0,
    ) -> tuple[list[tuple[str, float]], float]:
        """Natural mm widths of whitespace-separated words + inter-word space width.

        Uses the exact same glyph resolution/advances as ``render`` so multi-slot section
        reflow (short first line after a printed label, full-width following lines) is exact.
        """
        v2 = self._v2_renderer(profile)
        if v2 is not None:
            from backend.app.services.handwriting.human_kinematics import resolve_fatigue
            from backend.app.services.handwriting.noise import contextual_seed

            fat = resolve_fatigue(
                profile.style,
                0.7,
                contextual_seed(profile.seed, page_index, 0xF47),
            )
            missing: set[str] = set()
            lines = v2.plan_words(
                normalize_text(text).replace("\n", " "),
                page_index=page_index,
                seed_salt=seed_salt,
                fatigue=fat,
                missing=missing,
            )
            plans = [wp for ln in lines for wp in ln]
            space_w = profile.style.word_spacing * profile.style.x_height_mm
            return [(wp.text, wp.natural_w) for wp in plans], space_w
        clean = normalize_text(text).replace("\n", " ")
        words = [w for w in clean.split(" ") if w]
        missing: set[str] = set()
        out: list[tuple[str, float]] = []
        for wi, w in enumerate(words):
            chars = self._resolve_word(profile, w, page_index, wi, seed_salt, missing, 8)
            out.append((w, self._word_natural_width(chars)))
        space_w = profile.style.word_spacing * profile.style.x_height_mm
        return out, space_w

    def _v2_renderer(self, profile: HandwritingProfile) -> Any | None:
        if profile.engine_version < 2 or not profile.base_pack_id:
            return None
        try:
            from backend.app.services.handwriting.hybrid import resolve_profile_pack
            from backend.app.services.handwriting.pack_store import get_pack_store
            from backend.app.services.handwriting.synth_pack import PackTextRenderer

            pack = resolve_profile_pack(profile, get_pack_store())
        except (FileNotFoundError, OSError, ValueError):
            return None  # missing user-imported pack -> honest Stage 3 legacy fallback
        return PackTextRenderer(pack, profile)

    def render(
        self,
        profile: HandwritingProfile,
        req: RenderTextRequest,
        *,
        seed_salt: int = 0,
    ) -> RenderTextResponse:
        from backend.app.services.handwriting.pack_models import resolve_effective_pen

        preset, pen_w, ink_col, pen_op = resolve_effective_pen(
            profile,
            pen_preset=req.pen_preset,
            pen_width_mm=req.pen_width_mm,
            ink_color=req.ink_color,
            ink_opacity=req.ink_opacity,
            fields_set=req.model_fields_set,
        )
        req = req.model_copy(
            update={
                "pen_preset": preset,
                "pen_width_mm": pen_w,
                "ink_color": ink_col,
                "ink_opacity": pen_op,
            }
        )
        v2 = self._v2_renderer(profile)
        if v2 is not None:
            return v2.render(req, seed_salt=seed_salt)
        if req.continuous:
            from backend.app.services.handwriting.continuous_word import ContinuousWordError

            raise ContinuousWordError("Этот профиль не поддерживает безопасное слитное письмо")
        return self.render_v1(profile, req, seed_salt=seed_salt)

    def render_v1(
        self,
        profile: HandwritingProfile,
        req: RenderTextRequest,
        *,
        seed_salt: int = 0,
    ) -> RenderTextResponse:
        """Stage 3 procedural engine — kept verbatim for legacy DB profiles & rare symbols."""
        t0 = time.perf_counter()
        style = profile.style
        text = normalize_text(req.text)
        raw_lines = text.split("\n")
        space_w = style.word_spacing * style.x_height_mm
        missing: set[str] = set()

        # 1) Resolve words once (deterministic under width/slider preview changes)
        resolved_lines: list[list[tuple[int, str, list[_ResolvedChar], float]]] = []
        global_word_idx = 0
        total_words_hint = max(1, sum(len(ln.split()) for ln in raw_lines))
        est_lines = max(1, math.ceil(total_words_hint * 4.2 * style.x_height_mm / req.max_width_mm))
        for raw_ln in raw_lines:
            words = raw_ln.replace("\t", "    ").split(" ")
            items: list[tuple[int, str, list[_ResolvedChar], float]] = []
            extra_spaces = 0
            for w in words:
                if w == "":
                    extra_spaces += 1
                    continue
                chars = self._resolve_word(
                    profile, w, req.page_index, global_word_idx, seed_salt, missing, est_lines
                )
                if chars:
                    lead_pad = extra_spaces * space_w
                    extra_spaces = 0
                    items.append((global_word_idx, w, chars, lead_pad))
                global_word_idx += 1
            resolved_lines.append(items)

        # 2) Greedy mm wrap with bounded end-of-line squeeze
        min_squeeze = (
            req.min_squeeze if req.min_squeeze is not None else 1.0 - 0.15 * style.end_of_line_squeeze
        )
        wrapped: list[tuple[list[tuple[int, str, list[_ResolvedChar], float]], float]] = []
        truncated = False
        for items in resolved_lines:
            if not items:
                wrapped.append(([], 1.0))
                continue
            cur: list[tuple[int, str, list[_ResolvedChar], float]] = []
            cur_w = 0.0
            for item_pos, item in enumerate(items):
                wwidth = self._word_natural_width(item[2])
                if not cur:
                    if wwidth <= req.max_width_mm:
                        cur = [item]
                        cur_w = wwidth
                    elif wwidth * min_squeeze <= req.max_width_mm:
                        wrapped.append(([item], req.max_width_mm / wwidth))
                        cur, cur_w = [], 0.0
                    else:
                        # Extremely long token (URL / serial): hard-split by characters
                        part: list[_ResolvedChar] = []
                        pw = 0.0
                        for rc in item[2]:
                            add = rc.advance_mm + (rc.spacing_mm if part else 0.0)
                            if part and pw + add > req.max_width_mm:
                                wrapped.append(([(item[0], "", part, 0.0)], req.max_width_mm / max(pw, 1e-3)))
                                part, pw = [], 0.0
                                add = rc.advance_mm
                            part.append(rc)
                            pw += add
                        if part:
                            cur = [(item[0], "", part, 0.0)]
                            cur_w = pw
                    continue
                gap = space_w + item[3]
                needed = cur_w + gap + wwidth
                if needed <= req.max_width_mm:
                    cur.append(item)
                    cur_w = needed
                elif (
                    style.end_of_line_squeeze > 0.0 or req.min_squeeze is not None
                ) and needed * min_squeeze <= req.max_width_mm:
                    # Human squeeze near the right margin: fit short last word cleanly
                    factor = max(min_squeeze, req.max_width_mm / needed)
                    cur.append(item)
                    wrapped.append((cur, factor))
                    cur, cur_w = [], 0.0
                else:
                    wrapped.append((cur, 1.0))
                    if wwidth <= req.max_width_mm:
                        cur = [(item[0], item[1], item[2], 0.0)]
                        cur_w = wwidth
                    else:
                        wrapped.append(([(item[0], item[1], item[2], 0.0)], req.max_width_mm / wwidth))
                        cur, cur_w = [], 0.0
                if len(wrapped) >= req.max_lines:
                    if item_pos < len(items) - 1 or cur:
                        truncated = True
                    break
            if truncated:
                break
            if cur and len(wrapped) < req.max_lines:
                wrapped.append((cur, 1.0))
            elif cur:
                truncated = True
            if len(wrapped) >= req.max_lines and items is not resolved_lines[-1]:
                if any(later for later in resolved_lines[resolved_lines.index(items) + 1 :]):
                    truncated = True
                break
        if len(wrapped) > req.max_lines:
            wrapped = wrapped[: req.max_lines]
            truncated = True

        # 3) Render each line with context-aware noise & micro-pauses
        perlin_x = Perlin2D((profile.seed ^ 0x5A17C9) & 0xFFFFFFFFFFFFFFFF)
        perlin_y = Perlin2D((profile.seed ^ 0x9E3779B9) & 0xFFFFFFFFFFFFFFFF)
        all_strokes: list[list[PointMm]] = []
        line_models: list[SynthesizedLine] = []
        char_total = 0

        for li, (line_items, line_squeeze) in enumerate(wrapped):
            if not line_items:
                continue
            natural_w = sum(self._word_natural_width(it[2]) for it in line_items) + space_w * max(
                0, len(line_items) - 1
            )
            fill_t = min(1.0, max(0.0, (natural_w / req.max_width_mm - 0.80) / 0.20))
            sx_mul = line_squeeze * (1.0 - 0.04 * style.end_of_line_squeeze * fill_t)
            base_y0 = req.baseline_y_mm + li * req.line_pitch_mm
            fat = style.fatigue_factor * (li / max(1, len(wrapped) - 1))
            line_rng = rng_for(profile.seed, req.page_index, li, 0, 0, seed_salt + 101)
            phase = float(line_rng.uniform(0.0, 2.0 * math.pi))
            wave_amp = style.baseline_wave_amp * (1.0 + 0.30 * fat)
            slope = style.baseline_slope + float(line_rng.normal(0.0, 0.006))
            jitter_gen = Smooth1D(int(line_rng.integers(0, 2**63 - 1)), wavelength_mm=22.0)
            tremor_gen = Smooth1D(
                int(line_rng.integers(0, 2**63 - 1)), wavelength_mm=1.0 / max(0.3, style.tremor_freq)
            )
            noise_scale = max(3.0, style.hand_noise_scale_mm)
            noise_amp = style.hand_noise_amp * (1.0 + 0.25 * fat)
            line_start_idx = len(all_strokes)
            x_cursor = req.x_mm
            x_start_line = x_cursor
            line_text_parts: list[str] = []

            for wi_in_line, (w_idx, w_text, chars, lead_pad) in enumerate(line_items):
                if wi_in_line > 0:
                    x_cursor += (space_w + lead_pad) * sx_mul
                line_text_parts.append(w_text)
                placed = self._place_word(
                    profile,
                    chars,
                    x_cursor,
                    req.page_index,
                    li,
                    w_idx,
                    seed_salt,
                    sx_mul,
                )
                word_strokes, end_x = self._emit_word(
                    profile, placed, req.flatten_tolerance_mm, req.page_index, li, w_idx, seed_salt, sx_mul
                )
                for pts in word_strokes:
                    all_strokes.append(
                        self._apply_line_field(
                            pts,
                            base_y0=base_y0,
                            x0=req.x_mm,
                            style=style,
                            wave_amp=wave_amp,
                            wave_freq=style.baseline_wave_freq,
                            phase=phase,
                            slope=slope,
                            jitter_gen=jitter_gen,
                            tremor_gen=tremor_gen,
                            perlin_x=perlin_x,
                            perlin_y=perlin_y,
                            noise_scale=noise_scale,
                            noise_amp=noise_amp,
                            page_offset=float(req.page_index) * 37.1 + float(li) * 5.3,
                        )
                    )
                x_cursor = end_x
                char_total += len(chars)

            line_slice = all_strokes[line_start_idx:]
            bbox = _strokes_bbox(line_slice) or (req.x_mm, base_y0, req.x_mm, base_y0)
            line_models.append(
                SynthesizedLine(
                    line_index=li,
                    text=" ".join(p for p in line_text_parts if p),
                    x0_mm=round(x_start_line, 3),
                    x1_mm=round(x_cursor, 3),
                    baseline_y_mm=round(base_y0, 3),
                    bbox_mm=tuple(round(v, 3) for v in bbox),  # type: ignore[arg-type]
                    stroke_indices=list(range(line_start_idx, len(all_strokes))),
                    applied_squeeze=round(sx_mul, 4),
                )
            )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        metrics = compute_metrics(
            all_strokes, char_count=char_total, line_count=len(line_models), elapsed_ms=elapsed_ms
        )
        bbox = metrics.bbox_mm or (
            req.x_mm,
            req.baseline_y_mm - 4.0,
            req.x_mm + req.max_width_mm,
            req.baseline_y_mm + 2.0,
        )
        svg = strokes_to_standalone_svg(
            all_strokes, bbox, req.ink_color, req.pen_width_mm, pad_mm=1.5, opacity=req.ink_opacity
        )
        return RenderTextResponse(
            profile_id=profile.id,
            strokes_mm=[[(round(x, 4), round(y, 4)) for x, y in s] for s in all_strokes if len(s) >= 2],
            lines=line_models,
            svg=svg,
            metrics=metrics,
            missing_chars=sorted(missing),
            truncated=truncated,
        )

    # -- placement & micro-lifts -------------------------------------------
    def _place_word(
        self,
        profile: HandwritingProfile,
        chars: list[_ResolvedChar],
        x0: float,
        page_index: int,
        line_index: int,
        word_index: int,
        seed_salt: int,
        sx_mul: float,
    ) -> list[_PlacedChar]:
        style = profile.style
        placed: list[_PlacedChar] = []
        ox = x0
        last_lift = 0
        for i, rc in enumerate(chars):
            connect = False
            if placed:
                prev = placed[-1].rc
                pause_rng = rng_for(profile.seed, page_index, line_index, word_index, i, seed_salt + 77)
                can_join = (
                    prev.allo.ligature_allowed
                    and rc.allo.ligature_allowed
                    and prev.allo.exit_type != AnchorType.NONE
                    and rc.allo.entry_type != AnchorType.NONE
                    and prev.ch not in _HARD_BREAK_CHARS
                    and rc.ch not in _HARD_BREAK_CHARS
                    and not (rc.ch.isupper() and not prev.ch.isupper())
                )
                if can_join:
                    p_break = max(0.0, (1.0 - style.connectivity) * 0.62)
                    if style.connectivity <= 0.22:
                        p_break = min(0.92, p_break * 1.55)
                    if i - last_lift >= 3:
                        # Natural pen-lift micro-pause every 3–7 letters in flowing hands
                        p_break += style.pen_lift_pause_prob * (0.20 if i - last_lift < 6 else 0.35)
                    connect = float(pause_rng.random()) >= p_break
                if not connect:
                    last_lift = i
            if placed:
                ox += placed[-1].rc.spacing_mm * sx_mul
            placed.append(_PlacedChar(rc=rc, ox=ox, char_idx=i, connect_from_prev=connect))
            ox += rc.advance_mm * sx_mul
        return placed

    def _emit_word(
        self,
        profile: HandwritingProfile,
        placed: list[_PlacedChar],
        tolerance_mm: float,
        page_index: int,
        line_index: int,
        word_index: int,
        seed_salt: int,
        sx_mul: float,
    ) -> tuple[list[list[PointMm]], float]:
        style = profile.style
        strokes: list[list[PointMm]] = []
        deferred_posts: list[tuple[_PlacedChar, Stroke]] = []
        current_chains: list[Stroke] = []

        for idx, pc in enumerate(placed):
            rc = pc.rc
            rng = rng_for(profile.seed, page_index, line_index, word_index, pc.char_idx, seed_salt + 303)
            local_chains = [
                _transform_stroke_local(rc, st, pc.ox, rng, style.cp_jitter, sx_mul) for st in rc.body if st
            ]
            if (
                idx == 0
                and local_chains
                and style.entry_tail > 0.03
                and rc.allo.entry_type in (AnchorType.BOTTOM, AnchorType.HOOK)
            ):
                first = local_chains[0][0]
                nx, ny = first[0]
                tl = style.entry_tail * rc.sx * 0.70
                # Short diagonal pen-approach from lower-left (never a flat underline dash)
                tail: Cubic = (
                    (nx - 0.55 * tl, ny + 0.48 * tl),
                    (nx - 0.32 * tl, ny + 0.32 * tl),
                    (nx - 0.08 * tl, ny + 0.02 * rc.sy),
                    (nx, ny),
                )
                local_chains[0].insert(0, tail)

            if pc.connect_from_prev and current_chains and local_chains:
                prev = placed[idx - 1]
                if (
                    rc.lead_top is not None
                    and prev.rc.allo.exit_type
                    in (
                        AnchorType.BOTTOM,
                        AnchorType.UPPER,
                    )
                    and len(local_chains[0]) >= 1
                ):
                    # Fuse incoming ligature directly into the top of the first stem:
                    # avoids a redundant second dip to y=0 between u_turn exit and _lead.
                    sx = (prev.rc.sx + rc.sx) * 0.5 * sx_mul
                    sy = (prev.rc.sy + rc.sy) * 0.5
                    start = current_chains[-1][-1][3] if current_chains[-1] else local_chains[0][0][0]
                    target = local_chains[0][0][3]
                    if prev.rc.allo.exit_type == AnchorType.BOTTOM:
                        c1 = (start[0] + 0.18 * sx, start[1] - 0.10 * sy)
                        c2 = (target[0] - 0.13 * sx, target[1] + 0.36 * sy)
                    else:
                        # о/в/б -> н/и/п/т: smooth нижнее S-соединение dipping near baseline once
                        c1 = (start[0] + 0.24 * sx, start[1] + 0.62 * sy)
                        c2 = (target[0] - 0.11 * sx, target[1] + 0.28 * sy)
                    current_chains[-1].append((start, c1, c2, target))
                    current_chains[-1].extend(local_chains[0][1:])
                    current_chains.extend(local_chains[1:])
                else:
                    lig = _ligature_cubic(prev, pc, sx_mul)
                    if current_chains[-1]:
                        lig = (current_chains[-1][-1][3], lig[1], lig[2], local_chains[0][0][0])
                        current_chains[-1].append(lig)
                        current_chains[-1].extend(local_chains[0])
                        current_chains.extend(local_chains[1:])
                    else:
                        current_chains.extend(local_chains)
            else:
                if current_chains:
                    strokes.extend(self._flatten_chains(current_chains, tolerance_mm, guard=True))
                current_chains = local_chains

            for pst in rc.post:
                is_dot = pst and pst[0] and self._is_tiny_dot(rc, pst)
                tpost = _transform_stroke_local(
                    rc, pst, pc.ox, rng, style.cp_jitter * (0.5 if is_dot else 1.0), sx_mul
                )
                deferred_posts.append((pc, tpost))

        if current_chains and placed:
            last = placed[-1]
            if style.exit_tail > 0.03 and last.rc.allo.exit_type in (
                AnchorType.BOTTOM,
                AnchorType.UPPER,
            ):
                last_chain = current_chains[-1]
                if last_chain:
                    p_end = last_chain[-1][3]
                    p_prev = last_chain[-1][2]
                    dx, dy = p_end[0] - p_prev[0], p_end[1] - p_prev[1]
                    ln = max(1e-4, math.hypot(dx, dy))
                    ux, uy = dx / ln, dy / ln
                    uy = min(uy, -0.30)  # word-final flick always lifts up-right, never into next word
                    tl = style.exit_tail * last.rc.sx * 0.62
                    end_pt = (p_end[0] + tl * 0.80, p_end[1] + uy * tl * 0.55)
                    last_chain.append(
                        (
                            p_end,
                            (p_end[0] + ux * tl * 0.35, p_end[1] + min(uy, 0.0) * tl * 0.35),
                            (end_pt[0] - tl * 0.25, end_pt[1] + tl * 0.05),
                            end_pt,
                        )
                    )
            strokes.extend(self._flatten_chains(current_chains, tolerance_mm, guard=True))

        # Real hand order: diacritics (й, ё) & bars (т, х, 7) after finishing the word body
        for pc, tpost in deferred_posts:
            guard = not self._is_tiny_dot(pc.rc, tpost)
            strokes.extend(self._flatten_chains([tpost], tolerance_mm, guard=guard))

        end_x = placed[-1].ox + placed[-1].rc.advance_mm * sx_mul if placed else 0.0
        return strokes, end_x

    @staticmethod
    def _is_tiny_dot(rc: _ResolvedChar, st: Stroke) -> bool:
        if not st:
            return False
        xs = [pt[0] for seg in st for pt in seg]
        ys = [pt[1] for seg in st for pt in seg]
        return (max(xs) - min(xs)) < 0.22 * rc.sx and (max(ys) - min(ys)) < 0.22 * rc.sy

    @staticmethod
    def _flatten_chains(chains: list[Stroke], tolerance_mm: float, *, guard: bool) -> list[list[PointMm]]:
        out: list[list[PointMm]] = []
        max_seg = max(0.35, min(0.80, tolerance_mm * 5.0))
        for ch in chains:
            if not ch:
                continue
            pts: list[PointMm] = []
            for seg in ch:
                sub = flatten_cubic(seg, tolerance_mm=tolerance_mm, max_seg_mm=max_seg)
                if pts and sub:
                    if math.hypot(pts[-1][0] - sub[0][0], pts[-1][1] - sub[0][1]) > 1e-4:
                        # Separate pen-down pieces that stayed in one chain
                        if len(pts) >= 2:
                            out.append(dedupe_points(pts))
                        pts = list(sub)
                    else:
                        pts.extend(sub[1:])
                else:
                    pts.extend(sub)
            pts = dedupe_points(pts)
            if len(pts) >= 2:
                if guard:
                    pts = guard_small_loops(pts, min_diameter_mm=0.35)
                out.append(pts)
        return out

    @staticmethod
    def _apply_line_field(
        pts: list[PointMm],
        *,
        base_y0: float,
        x0: float,
        style: StyleParams,
        wave_amp: float,
        wave_freq: float,
        phase: float,
        slope: float,
        jitter_gen: Smooth1D,
        tremor_gen: Smooth1D,
        perlin_x: Perlin2D,
        perlin_y: Perlin2D,
        noise_scale: float,
        noise_amp: float,
        page_offset: float,
    ) -> list[PointMm]:
        if len(pts) < 2:
            return pts
        arr = np.asarray(pts, dtype=np.float64)
        x = arr[:, 0]
        y = arr[:, 1] + base_y0
        dx = x - x0
        if wave_amp > 0.0 and wave_freq > 0.0:
            y = y + wave_amp * np.sin(2.0 * math.pi * wave_freq * dx + phase)
        if slope != 0.0:
            y = y + slope * dx
        if style.baseline_jitter > 0.0:
            y = y + style.baseline_jitter * 0.45 * jitter_gen.sample(x)
        if noise_amp > 0.0:
            nx = x / noise_scale
            ny = (y + page_offset) / noise_scale
            x = x + noise_amp * 0.55 * perlin_x.sample(nx, ny)
            y = y + noise_amp * perlin_y.sample(nx + 11.7, ny - 4.3)
        if style.tremor_amp > 0.0 and len(x) >= 3:
            seg = np.diff(np.column_stack([x, y]), axis=0)
            lens = np.linalg.norm(seg, axis=1)
            s = np.concatenate([[0.0], np.cumsum(lens)])
            total = float(s[-1])
            if total > 0.4:
                tang = np.gradient(np.column_stack([x, y]), axis=0)
                tl = np.maximum(1e-6, np.linalg.norm(tang, axis=1))
                normal = np.column_stack([-tang[:, 1] / tl, tang[:, 0] / tl])
                env = np.sin(np.pi * np.clip(s / total, 0.0, 1.0)) ** 0.35
                disp = style.tremor_amp * 0.55 * env * tremor_gen.sample(s)
                x = x + normal[:, 0] * disp
                y = y + normal[:, 1] * disp
        return [(round(float(px), 4), round(float(py), 4)) for px, py in zip(x, y, strict=True)]


# ---------------------------------------------------------------------------
# SVG & metrics helpers (shared by API, SVG export and audit scripts)
# ---------------------------------------------------------------------------


def _strokes_bbox(strokes: list[list[PointMm]]) -> tuple[float, float, float, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for st in strokes:
        if not st:
            continue
        for px, py in st:
            xs.append(px)
            ys.append(py)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def compute_metrics(
    strokes: list[list[PointMm]],
    *,
    char_count: int = 0,
    line_count: int = 0,
    elapsed_ms: float = 0.0,
) -> StrokeMetrics:
    pen_down = sum(polyline_length(s) for s in strokes)
    pen_up = 0.0
    prev_end: PointMm | None = None
    for s in strokes:
        if len(s) < 2:
            continue
        if prev_end is not None:
            pen_up += math.hypot(s[0][0] - prev_end[0], s[0][1] - prev_end[1])
        prev_end = s[-1]
    valid = [s for s in strokes if len(s) >= 2]
    bbox = _strokes_bbox(valid)
    return StrokeMetrics(
        pen_down_mm=round(pen_down, 3),
        pen_up_mm=round(pen_up, 3),
        lift_count=max(0, len(valid) - 1),
        stroke_count=len(valid),
        point_count=sum(len(s) for s in valid),
        char_count=char_count,
        line_count=line_count,
        elapsed_ms=round(elapsed_ms, 3),
        bbox_mm=tuple(round(v, 3) for v in bbox) if bbox else None,  # type: ignore[arg-type]
    )


def path_d(pts: list[PointMm]) -> str:
    if not pts:
        return ""
    chunks = [f"M{pts[0][0]:.2f} {pts[0][1]:.2f}"]
    chunks.extend(f"L{px:.2f} {py:.2f}" for px, py in pts[1:])
    return "".join(chunks)


def strokes_to_svg_group(
    strokes: list[list[PointMm]],
    *,
    ink_color: str = "#1E3F99",
    pen_width_mm: float = 0.36,
    group_id: str = "handwriting",
    indent: str = "  ",
    opacity: float = 1.0,
) -> str:
    safe_ink = escape(ink_color, quote=True)
    open_tag = (
        f'{indent}<g id="{escape(group_id, quote=True)}" fill="none" stroke="{safe_ink}" '
        f'stroke-width="{pen_width_mm:.3f}" stroke-linecap="round" stroke-linejoin="round" '
        f'opacity="{opacity:.3f}">'
    )
    lines = [open_tag]
    for s in strokes:
        if len(s) >= 2:
            lines.append(f'{indent}  <path d="{path_d(s)}"/>')
    lines.append(f"{indent}</g>")
    return "\n".join(lines)


def strokes_to_standalone_svg(
    strokes: list[list[PointMm]],
    bbox: tuple[float, float, float, float],
    ink_color: str = "#1D3C96",
    pen_width_mm: float = 0.27,
    *,
    pad_mm: float = 1.0,
    opacity: float = 1.0,
) -> str:
    x0, y0, x1, y1 = bbox
    vx = x0 - pad_mm
    vy = y0 - pad_mm
    vw = max(1.0, (x1 - x0) + 2.0 * pad_mm)
    vh = max(1.0, (y1 - y0) + 2.0 * pad_mm)
    group = strokes_to_svg_group(
        strokes,
        ink_color=ink_color,
        pen_width_mm=pen_width_mm,
        group_id="preview-ink",
        indent="  ",
        opacity=opacity,
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx:.2f} {vy:.2f} {vw:.2f} {vh:.2f}" '
        f'width="{vw:.2f}mm" height="{vh:.2f}mm" preserveAspectRatio="xMidYMid meet">\n'
        f"{group}\n</svg>"
    )


_synth: HandwritingSynthesizer | None = None


def get_synthesizer() -> HandwritingSynthesizer:
    global _synth
    if _synth is None:
        _synth = HandwritingSynthesizer()
    return _synth


def reset_synthesizer_cache() -> None:
    global _synth
    _synth = None
