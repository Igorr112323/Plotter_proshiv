"""Human Handwriting Engine v2 — StrokePack renderer driven by ``HumanKinematics``.

All output coordinates are strictly in millimetres (origin top-left, Y down).
Pipeline:
  text -> NFC -> per-char allograph pick (anti-repeat on doubles) + AR(1) size/slant/spacing
       -> anchor-aware mm word layout (exit -> entry gap, not blind advance)
       -> greedy wrap with Stage 4 bounded ``min_squeeze`` / end-of-line squeeze
       -> single-line glyph strokes + anatomical ligatures + word-end deferred diacritics
       -> per-instance C1 smooth 2D warp + foot breathing + word micro-slope + wrist-pivot arc
       -> ballpoint screen SVG (0.27 mm default, #1D3C96, opacity 0.92); plotter stays single-line.
"""

from __future__ import annotations

import itertools
import math
import time
from dataclasses import dataclass, field

import numpy as np

from backend.app.services.handwriting.bezier import flatten_cubic, guard_small_loops
from backend.app.services.handwriting.human_kinematics import (
    FatigueState,
    LineKinematics,
    SmoothInstanceWarp,
    WordEnvelope,
    resolve_fatigue,
    simplify_loops_for_hurry,
)
from backend.app.services.handwriting.models import (
    AnchorType,
    HandwritingProfile,
    Point2,
    RenderTextRequest,
    RenderTextResponse,
    SynthesizedLine,
)
from backend.app.services.handwriting.noise import contextual_seed, rng_for
from backend.app.services.handwriting.pack_models import PackAllograph, StrokePack
from backend.app.services.handwriting.synthesizer import (
    _strokes_bbox,
    compute_metrics,
    normalize_text,
    strokes_to_standalone_svg,
)

PointMm = tuple[float, float]

_UPPER_CONNECT_SOURCES = set("оёвбОЁВБсСеЕ")
_HARD_PUNCT = set(".,;:!?()[]«»\"'—–-+=*/%°№×")


@dataclass
class _PackChar:
    ch: str
    allo: PackAllograph
    size_f: float
    sx: float
    sy: float
    tan_slant: float
    asc_scale: float
    desc_scale: float
    foot_drop_mm: float
    gap_after_mm: float
    connect_from_prev: bool = False
    break_reason: str = ""
    letter_ord: int = 0
    ox: float = 0.0
    min_x_norm: float = 0.0
    max_x_norm: float = 1.0
    # Real slant-transformed extents relative to ox (sx_mul=1.0): accounts for h*tan(slant)
    rel_left_mm: float = 0.0
    rel_right_mm: float = 1.0
    core_left_mm: float = 0.0
    core_right_mm: float = 1.0
    entry_rel_x: float = 0.0
    exit_rel_x: float = 0.0
    advance_rel_x: float = 1.0


@dataclass
class _WordPlan:
    word_index: int
    text: str
    chars: list[_PackChar]
    lead_pad: float = 0.0
    natural_w: float = 0.0
    micro_slope: float = 0.0
    _layout_key: float = field(default=0.0, repr=False)


def _class_scales(profile: HandwritingProfile, ch: str) -> tuple[float, float]:
    st = profile.style
    if ch.isupper():
        return st.capital_scale, st.capital_scale
    if ch.isdigit():
        return st.digit_scale, st.digit_scale
    return 1.0, 1.0


def _measure_norm_x(allo: PackAllograph) -> tuple[float, float]:
    if allo.bbox_x is not None:
        return allo.bbox_x
    arr = np.asarray([p for s in allo.strokes for p in s], dtype=np.float64)
    if len(arr) == 0:
        allo.bbox_x = (0.0, max(0.1, allo.advance))
    else:
        mn = round(min(float(arr[:, 0].min()), allo.entry[0]), 4)
        mx = round(max(float(arr[:, 0].max()), allo.exit[0]), 4)
        allo.bbox_x = (mn, mx)
    return allo.bbox_x


def _synthetic_allograph(pack: StrokePack, ch: str) -> PackAllograph | None:
    """Geometry-derived rare symbols missing from font packs: ``_``, superscript ``²`` / ``³``."""
    if ch == "_":
        return PackAllograph.model_construct(
            id="underscore_rule",
            advance=0.62,
            natural_h=1.0,
            entry=(0.0, 0.16),
            exit=(0.52, 0.16),
            entry_type=AnchorType.NONE,
            exit_type=AnchorType.NONE,
            entry_tangent=(1.0, 0.0),
            exit_tangent=(1.0, 0.0),
            ligature_allowed=False,
            strokes=[[(0.0, 0.16), (0.52, 0.16)]],
            post=[],
            closed_loops=[],
            bbox_x=(0.0, 0.52),
        )
    src_list = pack.glyphs.get("2" if ch == "²" else "3")
    if not src_list:
        return None
    from backend.app.services.handwriting.hybrid import transform_allograph

    a = transform_allograph(src_list[0], sx=0.62, sy=0.62, new_id=f"sup_{ch}")
    dy = -0.78
    a.strokes = [[(x, y + dy) for x, y in s] for s in a.strokes]
    a.entry = (a.entry[0], a.entry[1] + dy)
    a.exit = (a.exit[0], a.exit[1] + dy)
    a.entry_type = AnchorType.NONE
    a.exit_type = AnchorType.NONE
    a.ligature_allowed = False
    return a


def _pick_allograph(
    pack: StrokePack,
    ch: str,
    *,
    rng: np.random.Generator,
    prev_same_allo_id: str | None,
    sig_pref: str | None = None,
) -> PackAllograph | None:
    allos = pack.glyphs.get(ch)
    if not allos and ch in ("_", "²", "³"):
        synth = _synthetic_allograph(pack, ch)
        if synth is not None:
            return synth
    if not allos:
        return None
    if len(allos) == 1:
        return allos[0]
    pool = allos
    if prev_same_allo_id is not None and len(allos) > 1:
        pool = [a for a in allos if a.id != prev_same_allo_id] or allos
    if sig_pref:
        preferred = [a for a in pool if sig_pref in a.id]
        if preferred and float(rng.uniform()) < 0.72:
            pool = preferred
    return pool[int(rng.integers(0, len(pool)))]


def _physical_copybook_path(a: PackAllograph) -> bool:
    if not a.id.startswith("propis_") or len(a.strokes) != 1 or len(a.strokes[0]) < 2:
        return False
    st = a.strokes[0]
    return math.dist(a.entry, st[0]) < 1e-4 and math.dist(a.exit, st[-1]) < 1e-4


def _physical_scan_path(a: PackAllograph) -> bool:
    if not a.id.startswith("scan_student_") or not a.strokes or len(a.strokes[0]) < 2:
        return False
    st = a.strokes[0]
    return math.dist(a.entry, st[0]) < 1e-4 and math.dist(a.exit, st[-1]) < 1e-4


def _physical_cursive_path(a: PackAllograph) -> bool:
    return _physical_copybook_path(a) or _physical_scan_path(a)


def _can_join(
    pack: StrokePack,
    prev: _PackChar,
    curr: _PackChar,
    style_conn: float,
    pause_prob: float,
    rng: np.random.Generator,
    word_len: int,
) -> bool:
    if not (prev.allo.ligature_allowed and curr.allo.ligature_allowed):
        return False
    # Native copybook paths with real endpoint anchors can be concatenated
    # directly; nominal advance boxes must not silently veto a wide hand.
    if (
        pack.info.pack_category == "cursive"
        and prev.ch in "абвгдеёзийклмнопрстуцыьэюя"
        and curr.ch in "абвгдеёзийклмнопрстуцыьэюя"
        and _physical_copybook_path(prev.allo)
        and _physical_copybook_path(curr.allo)
    ):
        return float(rng.uniform()) < style_conn
    et, nt = prev.allo.exit_type, curr.allo.entry_type
    if et == AnchorType.NONE or nt == AnchorType.NONE:
        return False
    if not (prev.ch.isalpha() and curr.ch.isalpha()):
        return False
    if nt == AnchorType.TOP:
        return False
    # Anatomical guard: a connector must leave near the right edge of the previous glyph and
    # arrive near the left edge of the next one — never slice across a glyph's interior strokes.
    pw = max(0.1, prev.max_x_norm - prev.min_x_norm)
    cw = max(0.1, curr.max_x_norm - curr.min_x_norm)
    ex_frac = (prev.allo.exit[0] - prev.min_x_norm) / pw
    en_frac = (curr.allo.entry[0] - curr.min_x_norm) / cw
    min_ex_frac = 0.48 if prev.allo.exit_type == AnchorType.UPPER else 0.72
    max_en_frac = 0.50 if nt == AnchorType.UPPER else 0.34
    if ex_frac < min_ex_frac or en_frac > max_en_frac:
        return False
    if pack.info.connected:
        if et == AnchorType.UPPER and nt == AnchorType.UPPER:
            p = style_conn * 0.92
        elif et == AnchorType.UPPER:
            p = style_conn * 0.80  # real adults often lift after «о/в» instead of every air-loop
        else:
            p = style_conn
    else:
        # Semi-print / technical hands: only occasional bottom-to-bottom accidental joins
        if et != AnchorType.BOTTOM or nt not in (AnchorType.BOTTOM, AnchorType.HOOK):
            return False
        p = max(0.0, (style_conn - 0.58) * 1.6)
    if word_len >= 7:
        p *= 1.0 - 0.65 * pause_prob
    return float(rng.uniform()) < p


def measure_stroke_continuity(audit: list[tuple[str, list[set[int]]]]) -> tuple[float, float]:
    """Conservative continuity from ownership of final emitted pen-down paths.

    Only pairs sharing an actual output polyline count as joined. Separate
    paths that happen to touch are deliberately not counted as continuous.
    Detached diacritics and entry-only tails have no letter ownership.
    """
    pairs = joined = letters = body_strokes = 0
    for text, owners in audit:
        lowercase = {i for i, ch in enumerate(text) if ch.isalpha() and ch.islower()}
        letters += len(lowercase)
        body_strokes += sum(bool(owner & lowercase) for owner in owners)
        for i in range(len(text) - 1):
            if i not in lowercase or i + 1 not in lowercase:
                continue
            pairs += 1
            joined += int(any(i in owner and i + 1 in owner for owner in owners))
    return (joined / pairs if pairs else 0.0, letters / body_strokes if body_strokes else 0.0)


class PackTextRenderer:
    """Stateless two-pass mm layout + StrokePack stroke emitter."""

    def __init__(self, pack: StrokePack, profile: HandwritingProfile) -> None:
        self.pack = pack
        self.profile = profile
        self.style = profile.style

    # -- pass 1: resolve characters & measure natural word widths ----------
    def plan_words(
        self,
        text: str,
        *,
        page_index: int,
        seed_salt: int,
        fatigue: FatigueState,
        missing: set[str],
        line_seed_offset: int = 0,
    ) -> list[list[_WordPlan]]:
        style = self.style
        raw_lines = text.split("\n")
        out: list[list[_WordPlan]] = []
        g_wi = 0
        xh = style.x_height_mm
        for li_raw, raw_ln in enumerate(raw_lines):
            kin = LineKinematics(
                seed=contextual_seed(
                    self.profile.seed, page_index, li_raw + line_seed_offset, seed_salt, 0x51
                ),
                x_start_mm=0.0,
                style=style,
                fatigue=fatigue,
            )
            tokens = raw_ln.replace("\t", "    ").split(" ")
            plans: list[_WordPlan] = []
            extra_spaces = 0
            for tok in tokens:
                if tok == "":
                    extra_spaces += 1
                    continue
                chars: list[_PackChar] = []
                n_alpha = sum(1 for c in tok if c.isalpha())
                w_rng = rng_for(self.profile.seed, page_index, li_raw, g_wi, seed_salt + 0x31)
                env = WordEnvelope(n_alpha, style.word_taper, fatigue.hurry_eff, w_rng)
                prev_ch: str | None = None
                prev_allo_id: str | None = None
                alpha_ord = 0
                chain_length = 1
                pause_rng = rng_for(self.profile.seed, page_index, li_raw, g_wi, seed_salt + 0x33)
                wrist_limit = int(pause_rng.integers(4, 8))
                for ci, ch in enumerate(tok):
                    rng = rng_for(self.profile.seed, page_index, li_raw, g_wi, ci, seed_salt + 0x32)
                    allo = _pick_allograph(
                        self.pack,
                        ch,
                        rng=rng,
                        prev_same_allo_id=prev_allo_id if ch == prev_ch else None,
                        sig_pref=self.profile.allograph_signature.get(ch),
                    )
                    if allo is None:
                        if ord(ch) >= 0x300 and ord(ch) <= 0x36F:
                            continue
                        missing.add(ch)
                        continue
                    is_alpha = ch.isalpha()
                    size_f = kin.next_size_factor()
                    if is_alpha:
                        size_f = float(np.clip(size_f * env.at(alpha_ord), 0.76, 1.24))
                        alpha_ord += 1
                    slant = kin.next_slant_deg()
                    if ch.isdigit():
                        slant += style.digit_slant_delta
                    cap_sx, cap_sy = _class_scales(self.profile, ch)
                    sx = xh * style.aspect_ratio * size_f * cap_sx
                    sy = xh * size_f * cap_sy
                    if not ch.isalnum():
                        size_f = 1.0
                        sx = xh * style.aspect_ratio
                        sy = xh
                        slant = style.slant_deg * 0.5
                    sp_f = kin.next_spacing_factor()
                    gap_after = (
                        style.letter_spacing * xh * sp_f * (0.62 if self.pack.info.connected else 0.75)
                    )
                    pc = _PackChar(
                        ch=ch,
                        allo=allo,
                        size_f=size_f,
                        sx=sx,
                        sy=sy,
                        tan_slant=math.tan(math.radians(slant)),
                        asc_scale=style.ascender_scale,
                        desc_scale=style.descender_scale,
                        foot_drop_mm=kin.next_breathing_mm() if is_alpha else 0.0,
                        gap_after_mm=gap_after,
                        letter_ord=ci,
                    )
                    pc.min_x_norm, pc.max_x_norm = _measure_norm_x(allo)
                    self._compute_transformed_extents(pc)
                    if chars:
                        pc.connect_from_prev = _can_join(
                            self.pack,
                            chars[-1],
                            pc,
                            style.connectivity,
                            style.pen_lift_pause_prob,
                            rng,
                            n_alpha,
                        )
                        prev = chars[-1]
                        if (
                            self.pack.info.pack_category == "cursive"
                            and prev.ch in "абвгдеёзийклмнопрстуцыьшщчюя"
                            and pc.ch in "абвгдеёзийклмнопрстуцыьшщчюя"
                            and prev.allo.ligature_allowed
                            and pc.allo.ligature_allowed
                            and _physical_cursive_path(prev.allo)
                            and _physical_cursive_path(pc.allo)
                        ):
                            pc.connect_from_prev = chain_length < wrist_limit
                            if not pc.connect_from_prev:
                                pc.break_reason = "wrist_chunk"
                        if pc.connect_from_prev:
                            chain_length += 1
                        else:
                            chain_length = 1
                            wrist_limit = int(pause_rng.integers(4, 8))
                    chars.append(pc)
                    prev_ch, prev_allo_id = ch, allo.id
                if chars:
                    for i, pc in enumerate(chars):
                        if i + 1 < len(chars) and chars[i + 1].connect_from_prev:
                            pc.gap_after_mm *= 0.55
                    lead_pad = extra_spaces * style.word_spacing * xh
                    extra_spaces = 0
                    slope_deg = float(w_rng.uniform(0.5, 1.2)) * float(w_rng.choice([-1.0, 1.0]))
                    wp = _WordPlan(
                        word_index=g_wi,
                        text=tok,
                        chars=chars,
                        lead_pad=lead_pad,
                        micro_slope=math.tan(math.radians(slope_deg)),
                    )
                    wp.natural_w = self._layout_word(wp, 0.0, 1.0)
                    plans.append(wp)
                g_wi += 1
            out.append(plans)
        return out

    def _compute_transformed_extents(self, pc: _PackChar) -> None:
        """Exact slanted x-extents relative to ``ox=0`` at ``sx_mul=1`` (linear in sx_mul)."""
        xs: list[float] = []
        core_xs: list[float] = []
        for st in pc.allo.strokes:
            if len(st) >= 2:
                arr = self._poly_local(pc, st, 1.0)
                xs.extend((float(arr[:, 0].min()), float(arr[:, 0].max())))
                # Clip every segment to the body belt. Interpolate crossings as
                # well as vertices, since sparse strokes can span the whole belt.
                for a, b in itertools.pairwise(st):
                    dy = b[1] - a[1]
                    if abs(dy) < 1e-9:
                        if -0.9 <= a[1] <= -0.1:
                            core_xs.extend((self._pt_local(pc, a)[0], self._pt_local(pc, b)[0]))
                        continue
                    lo, hi = sorted(((-0.9 - a[1]) / dy, (-0.1 - a[1]) / dy))
                    lo, hi = max(0.0, lo), min(1.0, hi)
                    if lo <= hi:
                        for t in (lo, hi):
                            point = (a[0] + t * (b[0] - a[0]), a[1] + t * dy)
                            core_xs.append(self._pt_local(pc, point)[0])
        en = self._pt_local(pc, pc.allo.entry, 1.0)
        ex = self._pt_local(pc, pc.allo.exit, 1.0)
        adv = self._pt_local(pc, (pc.allo.advance, 0.0), 1.0)
        pc.entry_rel_x = en[0]
        pc.exit_rel_x = ex[0]
        pc.advance_rel_x = adv[0]
        if xs:
            pc.rel_left_mm = min(min(xs), en[0])
            pc.rel_right_mm = max(max(xs), ex[0])
        else:
            pc.rel_left_mm = min(0.0, en[0])
            pc.rel_right_mm = max(adv[0], ex[0])
        if core_xs and pc.ch.islower():
            pc.core_left_mm = min(core_xs)
            pc.core_right_mm = max(core_xs)
        else:
            pc.core_left_mm = pc.rel_left_mm
            pc.core_right_mm = pc.rel_right_mm

    def _pt_local(self, pc: _PackChar, pt: Point2, sx_mul: float = 1.0) -> PointMm:
        x, y = pt
        if y < -1.0 and pc.asc_scale != 1.0:
            yy = -pc.sy + (y + 1.0) * pc.sy * pc.asc_scale
        elif y > 0.0 and pc.desc_scale != 1.0:
            yy = y * pc.sy * pc.desc_scale
        else:
            yy = y * pc.sy
        # Foot breathing: 100% at baseline (y=0), fades to 25% at x-height top so heads stay fluid
        fw = 1.0 - 0.75 * max(0.0, -y)
        foot_w = min(1.0, max(0.25, fw))
        yy += pc.foot_drop_mm * foot_w
        xx = pc.ox + x * pc.sx * sx_mul + (-yy) * pc.tan_slant
        return (xx, yy)

    def _poly_local(self, pc: _PackChar, pts: list[Point2], sx_mul: float) -> np.ndarray:
        """Vectorized transform of a whole normalized stroke into line-local mm (baseline y=0)."""
        arr = np.asarray(pts, dtype=np.float64)
        x = arr[:, 0]
        y = arr[:, 1]
        yy = y * pc.sy
        if pc.asc_scale != 1.0:
            m = y < -1.0
            if np.any(m):
                yy[m] = -pc.sy + (y[m] + 1.0) * pc.sy * pc.asc_scale
        if pc.desc_scale != 1.0:
            m = y > 0.0
            if np.any(m):
                yy[m] = y[m] * pc.sy * pc.desc_scale
        if pc.foot_drop_mm != 0.0:
            yy = yy + pc.foot_drop_mm * np.clip(1.0 - 0.75 * np.maximum(0.0, -y), 0.25, 1.0)
        xx = pc.ox + x * (pc.sx * sx_mul) - yy * pc.tan_slant
        return np.column_stack([xx, yy])

    @staticmethod
    def _copybook_lead_split(st: list[Point2], entry: Point2) -> int:
        """If first stroke begins with a bottom lead-in ``entry -> top(y<=-0.82)``, return top index.

        Russian copybook fonts (propis) draw an identical lead-in hook on every letter; when a
        ligature already arrives from the previous letter we fuse them at the top of that lead-in
        instead of drawing a doubled fence of hooks.
        """
        if len(st) < 4:
            return 0
        arr = np.asarray(st, dtype=np.float64)
        if math.hypot(arr[0, 0] - entry[0], arr[0, 1] - entry[1]) > 0.25:
            return 0
        seg = np.linalg.norm(np.diff(arr, axis=0), axis=1)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        total = float(cum[-1])
        if total < 0.5:
            return 0
        # Look only in first 55% of stroke length for the top of the lead-in
        lim = min(len(arr) - 1, int(np.searchsorted(cum, 0.55 * total)))
        for k in range(1, max(2, lim + 1)):
            if arr[k, 1] <= -0.82 and (k == lim or arr[k + 1, 1] >= arr[k, 1] - 0.02):
                return k
        return 0

    def _scan_body_x(self, pc: _PackChar, sx_mul: float) -> tuple[float, float]:
        """Body belt extents at the current scale, including slant and breathing."""
        xs: list[float] = []
        for st in pc.allo.strokes:
            for a, b in itertools.pairwise(st):
                dy = b[1] - a[1]
                if abs(dy) < 1e-9:
                    if -0.9 <= a[1] <= -0.1:
                        xs.extend((self._pt_local(pc, a, sx_mul)[0], self._pt_local(pc, b, sx_mul)[0]))
                else:
                    lo, hi = sorted(((-0.9 - a[1]) / dy, (-0.1 - a[1]) / dy))
                    lo, hi = max(0.0, lo), min(1.0, hi)
                    if lo <= hi:
                        for t in (lo, hi):
                            pt = (a[0] + t * (b[0] - a[0]), a[1] + t * dy)
                            xs.append(self._pt_local(pc, pt, sx_mul)[0])
        if xs:
            return min(xs), max(xs)
        pts = [self._poly_local(pc, st, sx_mul) for st in pc.allo.strokes if len(st) >= 2]
        return (
            (min(float(p[:, 0].min()) for p in pts), max(float(p[:, 0].max()) for p in pts))
            if pts
            else (pc.ox, pc.ox)
        )

    def _layout_word(self, wp: _WordPlan, x0: float, sx_mul: float) -> float:
        chars = wp.chars
        if not chars:
            return x0
        xh = self.style.x_height_mm
        first = chars[0]
        first.ox = x0 - min(0.0, first.rel_left_mm * sx_mul)
        prev_right = first.ox + max(first.advance_rel_x, first.rel_right_mm) * sx_mul
        for i in range(1, len(chars)):
            prev, cur = chars[i - 1], chars[i]
            if self.profile.base_pack_id == "scan_student" and prev.ch.islower() and cur.ch.islower():
                # Layout body bounds first, independently of any desired join.
                # Never spread glyphs to force anchors into a bridge.
                body_gap = 0.04 * xh * sx_mul
                _, prev_body_right = self._scan_body_x(prev, sx_mul)
                cur_body_left, _ = self._scan_body_x(cur, sx_mul)
                cur.ox += prev_body_right + body_gap - cur_body_left
                prev_right = cur.ox + max(cur.advance_rel_x, cur.rel_right_mm) * sx_mul
                continue
            if self.pack.info.pack_category == "cursive" and prev.ch.islower() and cur.ch.islower():
                # Space by the body rather than a descender or a decorative
                # entry/exit flourish. At small sizes reserve extra pen clearance.
                min_air = max(0.06 * xh, 0.17)
                target_air = max(min_air, min(0.12 * xh, prev.gap_after_mm))
                if xh < 1.35:
                    target_air += 0.06 * xh
                cur.ox = (
                    prev.ox + prev.core_right_mm * sx_mul + target_air * sx_mul - cur.core_left_mm * sx_mul
                )
                if cur.connect_from_prev:
                    # A backwards connector slices through the preceding letter.
                    cur.ox = max(
                        cur.ox,
                        prev.ox + (prev.exit_rel_x - cur.entry_rel_x) * sx_mul + 0.04 * xh * sx_mul,
                    )
                prev_right = cur.ox + max(cur.advance_rel_x, cur.rel_right_mm) * sx_mul
                continue
            if cur.connect_from_prev:
                prev_exit = prev.ox + prev.exit_rel_x * sx_mul
                cur_entry = cur.entry_rel_x * sx_mul
                gap = prev.gap_after_mm * sx_mul
                if prev.allo.exit_type == AnchorType.UPPER:
                    gap *= 0.80
                ox_anchor = prev_exit + max(0.05 * xh, gap) - cur_entry
                # Non-overlap in TRUE slanted ink coordinates (allow only 0.10 xh touch at tips)
                core_right = prev.ox + max(prev.exit_rel_x, prev.rel_right_mm - 0.10 * xh) * sx_mul
                ox_floor = core_right + 0.04 * xh - cur.rel_left_mm * sx_mul
                cur.ox = max(ox_anchor, ox_floor)
            else:
                # Disconnected letters need visible paper between ink edges (warp eats ~0.12 mm)
                min_air = (0.11 if (prev.ch.isalpha() and cur.ch.isalpha()) else 0.07) * xh
                gap = max(min_air, prev.gap_after_mm * 0.85) * sx_mul
                cur.ox = prev_right + gap - min(0.0, cur.rel_left_mm * sx_mul)
            right = cur.ox + max(cur.advance_rel_x, cur.rel_right_mm) * sx_mul
            prev_right = max(prev_right + 0.01, right)
        last = chars[-1]
        return max(
            last.ox + last.exit_rel_x * sx_mul,
            last.ox + min(last.advance_rel_x, last.rel_right_mm + 0.05 * xh) * sx_mul,
        )

    # -- ligatures ----------------------------------------------------------
    def _ligature_points(self, prev: _PackChar, cur: _PackChar, sx_mul: float, hurry: float) -> list[PointMm]:
        p0 = self._pt_local(prev, prev.allo.exit, sx_mul)
        p3 = self._pt_local(cur, cur.allo.entry, sx_mul)
        xh = self.style.x_height_mm
        span = max(0.12 * xh, p3[0] - p0[0])
        et, nt = prev.allo.exit_type, cur.allo.entry_type
        ext = prev.allo.exit_tangent
        ent = cur.allo.entry_tangent
        # Transform tangents through local slant/scale approximately
        tx0 = ext[0] * prev.sx * sx_mul - ext[1] * prev.sy * prev.tan_slant
        ty0 = ext[1] * prev.sy
        tx1 = ent[0] * cur.sx * sx_mul - ent[1] * cur.sy * cur.tan_slant
        ty1 = ent[1] * cur.sy
        n0 = max(1e-6, math.hypot(tx0, ty0))
        n1 = max(1e-6, math.hypot(tx1, ty1))
        h = span * (0.48 + 0.22 * hurry)

        if (
            self.pack.info.pack_category == "cursive"
            and _physical_cursive_path(prev.allo)
            and _physical_cursive_path(cur.allo)
        ):
            # Preserve endpoint tangent directions and use bounded handles;
            # the following glyph starts at the exact end of this curve.
            handle = min(0.18 * xh, span * 0.35)
            c1 = (p0[0] + tx0 / n0 * handle, p0[1] + ty0 / n0 * handle)
            c2 = (p3[0] - tx1 / n1 * handle, p3[1] - ty1 / n1 * handle)
        elif et == AnchorType.UPPER and nt == AnchorType.UPPER:
            c1 = (p0[0] + h * 0.85, min(p0[1], p3[1]) - 0.05 * xh)
            c2 = (p3[0] - h * 0.85, min(p0[1], p3[1]) + 0.02 * xh)
        elif et == AnchorType.UPPER:
            # Air-loop from upper exit of «о/в/с» down to lower entry: rises slightly then dips
            c1 = (p0[0] + h * 0.80, p0[1] - 0.10 * xh + ty0 / n0 * 0.10 * xh)
            c2 = (p3[0] - h * 0.70, p3[1] - 0.34 * xh)
        else:
            c1 = (p0[0] + tx0 / n0 * h, p0[1] + ty0 / n0 * h)
            # Keep bottom connector gliding near baseline, never digging deep below it
            c1 = (c1[0], min(max(c1[1], p0[1] - 0.12 * xh), 0.16 * xh))
            c2 = (p3[0] - tx1 / n1 * h, p3[1] - ty1 / n1 * h)
            if nt == AnchorType.HOOK:
                c2 = (p3[0] - h * 0.55, p3[1] + 0.10 * xh)
        seg = ((p0[0], p0[1]), c1, c2, (p3[0], p3[1]))
        return flatten_cubic(seg, tolerance_mm=0.08, max_seg_mm=0.45)

    def _scan_lower_bridge(self, prev: _PackChar, cur: _PackChar, sx_mul: float) -> np.ndarray | None:
        """Return a short monotone bottom bridge only when it stays outside both ink boxes."""
        xh = self.style.x_height_mm
        p0 = self._pt_local(prev, prev.allo.exit, sx_mul)
        p3 = self._pt_local(cur, cur.allo.entry, sx_mul)
        dx, dy = p3[0] - p0[0], p3[1] - p0[1]
        if not (0.02 * xh <= dx <= 0.35 * xh and abs(dy) <= 0.25 * xh):
            return None
        # Glyph y grows downward: the lower zone above the baseline is negative.
        if not (-0.35 * xh <= p0[1] <= 0 and -0.35 * xh <= p3[1] <= 0):
            return None
        # The whole bridge lies between full transformed x extents. This is
        # conservative but proves it cannot cut through either glyph bbox.
        prev_strokes = [self._poly_local(prev, st, sx_mul) for st in prev.allo.strokes if len(st) >= 2]
        cur_strokes = [self._poly_local(cur, st, sx_mul) for st in cur.allo.strokes if len(st) >= 2]
        if not prev_strokes or not cur_strokes:
            return None
        if p0[0] < max(float(st[:, 0].max()) for st in prev_strokes) - 1e-7:
            return None
        if p3[0] > min(float(st[:, 0].min()) for st in cur_strokes) + 1e-7:
            return None
        segment = (p0, (p0[0] + dx / 3, p0[1]), (p3[0] - dx / 3, p3[1]), p3)
        points = np.asarray(flatten_cubic(segment, tolerance_mm=0.025, max_seg_mm=0.15))
        length = float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())
        return points if length <= 0.4 * xh else None

    # -- pass 2: emit word strokes ------------------------------------------
    def emit_word(
        self,
        wp: _WordPlan,
        *,
        x0: float,
        base_y: float,
        x_center: float,
        sx_mul: float,
        warp: SmoothInstanceWarp,
        kin: LineKinematics,
        seed_salt: int,
        li: int,
        stroke_owners: list[set[int]] | None = None,
        primary_count: list[int] | None = None,
    ) -> tuple[list[list[PointMm]], float]:
        style = self.style
        end_x = self._layout_word(wp, x0, sx_mul)
        hurry = kin.hurry
        strokes: list[list[PointMm]] = []
        deferred: list[tuple[_PackChar, np.ndarray]] = []
        deferred_body: list[tuple[_PackChar, np.ndarray, int]] = []
        chars = wp.chars
        line_slope = style.baseline_slope
        word_slope = wp.micro_slope
        word_cx = 0.5 * (x0 + end_x)

        def flush_piece(arr: np.ndarray, pc: _PackChar) -> None:
            if len(arr) < 2:
                return
            if line_slope != 0.0 or word_slope != 0.0:
                arr = arr.copy()
                arr[:, 1] += line_slope * (arr[:, 0] - x_center) + word_slope * (arr[:, 0] - word_cx)
            arr = simplify_loops_for_hurry(arr, hurry=hurry, x_height_mm=style.x_height_mm)
            key = id(pc)
            cached_w = warp_cache.get(key)
            if cached_w is None:
                cx = float(pc.ox + 0.5 * pc.allo.advance * pc.sx * sx_mul)
                cy = -0.5 * pc.sy
                cached_w = (cx, cy, warp.prepare_glyph(cx, cy))
                warp_cache[key] = cached_w
            cx, cy, coeffs = cached_w
            arr = warp.apply_prepared(arr, glyph_cx=cx, glyph_cy=cy, coeffs=coeffs)
            arr[:, 1] += base_y + kin.wrist_arc_mm(arr[:, 0])
            if style.baseline_wave_amp > 1e-4:
                arr += self._line_wave_offset(arr[:, 0], x_center, kin)
            # Fast vector dedupe (>= 0.012 mm)
            d2 = np.sum(np.diff(arr, axis=0) ** 2, axis=1)
            keep = np.concatenate([[True], d2 >= 1.44e-4])
            keep[-1] = True
            arr = arr[keep]
            if len(arr) < 2:
                return
            clean: list[PointMm] = [(float(x), float(y)) for x, y in arr]
            guarded = guard_small_loops(clean, min_diameter_mm=0.18, max_loop_span_mm=1.3)
            strokes.append([(float(x), float(y)) for x, y in guarded])

        open_chain: np.ndarray | None = None
        open_owner: _PackChar | None = None
        open_chars: set[int] = set()
        warp_cache: dict[int, tuple[float, float, tuple[float, ...]]] = {}

        def close_open() -> None:
            nonlocal open_chain, open_owner
            if open_chain is not None and open_owner is not None:
                before = len(strokes)
                flush_piece(open_chain, open_owner)
                if stroke_owners is not None and len(strokes) > before:
                    stroke_owners.append(set(open_chars))
            open_chars.clear()
            open_chain = None
            open_owner = None

        def append_chain(pts: np.ndarray) -> None:
            nonlocal open_chain
            open_chain = pts if open_chain is None else np.vstack([open_chain, pts])

        for i, pc in enumerate(chars):
            fused = False
            lead_k = 0
            if (
                i == 0
                and style.entry_tail > 0.04
                and pc.allo.entry_type in (AnchorType.BOTTOM, AnchorType.HOOK)
            ):
                en = self._pt_local(pc, pc.allo.entry, sx_mul)
                tl = style.entry_tail * style.x_height_mm * 0.55 * sx_mul
                open_chain = np.array([(en[0] - tl, en[1] + 0.10 * style.x_height_mm), en], dtype=np.float64)
                open_owner = pc

            if pc.connect_from_prev and i > 0:
                prev = chars[i - 1]
                if (
                    self.pack.info.pack_category != "cursive"
                    and pc.allo.strokes
                    and pc.allo.entry_type in (AnchorType.BOTTOM, AnchorType.HOOK)
                    and prev.allo.exit_type == AnchorType.BOTTOM
                ):
                    lead_k = self._copybook_lead_split(pc.allo.strokes[0], pc.allo.entry)
                if lead_k > 0:
                    # Fuse incoming ligature directly to the top of the copybook lead-in
                    top_pt = self._pt_local(pc, pc.allo.strokes[0][lead_k], sx_mul)
                    p0 = self._pt_local(prev, prev.allo.exit, sx_mul)
                    xh = style.x_height_mm
                    mid_x = 0.5 * (p0[0] + top_pt[0])
                    lig_arr = np.asarray(
                        flatten_cubic(
                            (
                                p0,
                                (mid_x - 0.15 * xh, min(0.12 * xh, p0[1] + 0.06 * xh)),
                                (top_pt[0] - 0.28 * xh, top_pt[1] + 0.18 * xh),
                                top_pt,
                            ),
                            tolerance_mm=0.08,
                            max_seg_mm=0.45,
                        ),
                        dtype=np.float64,
                    )
                    fused = True
                else:
                    if self.profile.base_pack_id == "scan_student":
                        checked = self._scan_lower_bridge(prev, pc, sx_mul)
                        if checked is None:
                            close_open()
                        lig_arr = checked
                    else:
                        lig_arr = np.asarray(self._ligature_points(prev, pc, sx_mul, hurry), dtype=np.float64)
                # The previous glyph can consist of several separate strokes;
                # its last emitted stroke need not end at the exit anchor. Never
                # draw an implicit straight bridge across the glyph interior.
                touches_exit = (
                    lig_arr is not None
                    and open_chain is not None
                    and open_owner is prev
                    and float(np.linalg.norm(open_chain[-1] - lig_arr[0])) <= 0.07 * style.x_height_mm
                )
                if self.profile.base_pack_id == "scan_student" and touches_exit:
                    first = self._poly_local(pc, pc.allo.strokes[0], sx_mul) if pc.allo.strokes else None
                    touches_exit = (
                        first is not None
                        and float(np.linalg.norm(first[0] - lig_arr[-1])) < 1e-6
                        and float(np.linalg.norm(open_chain[-1] - lig_arr[0])) < 1e-6
                    )
                if touches_exit and lig_arr is not None:
                    append_chain(lig_arr[1:])
                    open_owner = pc
                else:
                    close_open()
                    if self.profile.base_pack_id != "scan_student":
                        open_chain = lig_arr
                        open_owner = pc
            else:
                close_open()

            for si, st in enumerate(pc.allo.strokes):
                if len(st) < 2:
                    continue
                sub = st[lead_k:] if (si == 0 and fused and lead_k > 0) else st
                pts = self._poly_local(pc, sub, sx_mul)
                if si > 0 and self.pack.info.pack_category == "cursive" and _physical_scan_path(pc.allo):
                    # Preserve all secondary scan fragments, but draw them after
                    # the word's primary body so they cannot interrupt a join.
                    deferred_body.append((pc, pts, i))
                    continue
                if open_chain is not None and open_owner is pc:
                    if fused and si == 0:
                        append_chain(pts[1:])
                    else:
                        dx = pts[0, 0] - open_chain[-1, 0]
                        dy = pts[0, 1] - open_chain[-1, 1]
                        if dx * dx + dy * dy <= (0.07 * style.x_height_mm) ** 2:
                            append_chain(pts)
                        else:
                            close_open()
                            open_chain = pts
                            open_owner = pc
                else:
                    close_open()
                    open_chain = pts
                    open_owner = pc
                if stroke_owners is not None:
                    open_chars.add(i)

            for pst in pc.allo.post:
                if len(pst) >= 2:
                    deferred.append((pc, self._poly_local(pc, pst, sx_mul)))

        # Word-final upward flick
        if chars and style.exit_tail > 0.04:
            last = chars[-1]
            if last.allo.exit_type in (AnchorType.BOTTOM, AnchorType.UPPER):
                ex = self._pt_local(last, last.allo.exit, sx_mul)
                tl = style.exit_tail * style.x_height_mm * (0.48 + 0.35 * hurry) * sx_mul
                tip = (ex[0] + tl * 0.85, ex[1] - tl * 0.52)
                mid = (ex[0] + tl * 0.40, ex[1] - tl * 0.06)
                tail_arr = np.asarray(
                    flatten_cubic(
                        (ex, mid, (tip[0] - tl * 0.25, tip[1] + tl * 0.10), tip),
                        tolerance_mm=0.08,
                        max_seg_mm=0.40,
                    ),
                    dtype=np.float64,
                )
                if open_chain is not None and open_owner is last:
                    dx = open_chain[-1, 0] - ex[0]
                    dy = open_chain[-1, 1] - ex[1]
                    if dx * dx + dy * dy <= (0.20 * style.x_height_mm) ** 2:
                        append_chain(tail_arr[1:])
                    else:
                        close_open()
                        open_chain = tail_arr
                        open_owner = last
        close_open()

        for pc_owner, body, owner_index in deferred_body:
            before = len(strokes)
            flush_piece(body, pc_owner)
            if stroke_owners is not None and len(strokes) > before:
                stroke_owners.append({owner_index})

        if primary_count is not None:
            primary_count.append(len(strokes))
        # Human writing order: dots of «ё», breve of «й», detached bars after the word body
        for pc_owner, tpost in deferred:
            before = len(strokes)
            flush_piece(tpost, pc_owner)
            if stroke_owners is not None and len(strokes) > before:
                stroke_owners.append(set())

        return strokes, end_x

    def _line_wave_offset(self, x: np.ndarray, x_center: float, kin: LineKinematics) -> np.ndarray:
        amp = self.style.baseline_wave_amp * 0.45 * kin.fatigue.wave_boost
        out = np.zeros((len(x), 2), dtype=np.float64)
        if amp <= 1e-4:
            return out
        freq = max(0.015, self.style.baseline_wave_freq * 0.6)
        out[:, 1] = amp * np.sin(2.0 * math.pi * freq * (x - x_center) + kin.wrist_phase * 0.7)
        return out

    # -- public render ------------------------------------------------------
    def render(
        self,
        req: RenderTextRequest,
        *,
        seed_salt: int = 0,
        stroke_audit: list[tuple[str, list[set[int]]]] | None = None,
    ) -> RenderTextResponse:
        t0 = time.perf_counter()
        style = self.style
        text = normalize_text(req.text)
        # Page progress estimate: Stage 4 passes explicit page_index; within-block line ramp too
        page_prog = min(1.0, (req.page_index % 2) * 0.45 + 0.55)
        fatigue = resolve_fatigue(style, page_prog, contextual_seed(self.profile.seed, req.page_index, 0xF47))
        missing: set[str] = set()
        resolved = self.plan_words(
            text,
            page_index=req.page_index,
            seed_salt=seed_salt,
            fatigue=fatigue,
            missing=missing,
        )

        space_w = style.word_spacing * style.x_height_mm
        min_squeeze = (
            req.min_squeeze if req.min_squeeze is not None else 1.0 - 0.15 * style.end_of_line_squeeze
        )
        wrapped: list[tuple[list[_WordPlan], float]] = []
        truncated = False

        def line_factor(width: float) -> float:
            if width <= req.max_width_mm:
                return 1.0
            return max(min_squeeze, min(1.0, req.max_width_mm / max(width, 1e-4)))

        for items in resolved:
            if not items:
                wrapped.append(([], 1.0))
                continue
            cur: list[_WordPlan] = []
            cur_w = 0.0
            for item_pos, item in enumerate(items):
                wwidth = item.natural_w
                if not cur:
                    if wwidth <= req.max_width_mm:
                        cur = [item]
                        cur_w = wwidth
                    elif wwidth * min_squeeze <= req.max_width_mm:
                        wrapped.append(([item], line_factor(wwidth)))
                        cur, cur_w = [], 0.0
                    else:
                        # Hard-split very long token by characters
                        part_chars: list[_PackChar] = []
                        pw = 0.0
                        for pc in item.chars:
                            add = (pc.max_x_norm - min(0.0, pc.min_x_norm)) * pc.sx + pc.gap_after_mm
                            if part_chars and pw + add > req.max_width_mm:
                                sub = _WordPlan(item.word_index, "", part_chars, 0.0, pw, item.micro_slope)
                                wrapped.append(([sub], line_factor(pw)))
                                part_chars, pw = [], 0.0
                            part_chars.append(pc)
                            pw += add
                        if part_chars:
                            sub = _WordPlan(item.word_index, "", part_chars, 0.0, pw, item.micro_slope)
                            cur, cur_w = [sub], pw
                else:
                    gap = space_w + item.lead_pad
                    needed = cur_w + gap + wwidth
                    if needed <= req.max_width_mm:
                        cur.append(item)
                        cur_w = needed
                    elif (
                        style.end_of_line_squeeze > 0.0 or req.min_squeeze is not None
                    ) and needed * min_squeeze <= req.max_width_mm:
                        # Keep filling within the squeeze budget; flush only when the NEXT word
                        # would breach min_squeeze so emergency retries never strand tail words.
                        cur.append(item)
                        cur_w = needed
                    else:
                        wrapped.append((cur, line_factor(cur_w)))
                        if wwidth <= req.max_width_mm:
                            cur, cur_w = [item], wwidth
                        elif wwidth * min_squeeze <= req.max_width_mm:
                            wrapped.append(([item], line_factor(wwidth)))
                            cur, cur_w = [], 0.0
                        else:
                            wrapped.append(([item], max(0.45, req.max_width_mm / max(1e-4, wwidth))))
                            cur, cur_w = [], 0.0
                if len(wrapped) >= req.max_lines:
                    if item_pos < len(items) - 1 or cur:
                        truncated = True
                    break
            if truncated:
                break
            if cur and len(wrapped) < req.max_lines:
                wrapped.append((cur, line_factor(cur_w)))
            elif cur:
                truncated = True
            if len(wrapped) >= req.max_lines and items is not resolved[-1]:
                if any(later for later in resolved[resolved.index(items) + 1 :]):
                    truncated = True
                break
        if len(wrapped) > req.max_lines:
            wrapped = wrapped[: req.max_lines]
            truncated = True

        all_strokes: list[list[PointMm]] = []
        line_models: list[SynthesizedLine] = []
        char_total = 0
        for li, (line_items, line_squeeze) in enumerate(wrapped):
            if not line_items:
                continue
            fat = resolve_fatigue(
                style,
                min(1.0, page_prog * 0.75 + 0.25 * li / max(1, len(wrapped) - 1)),
                contextual_seed(self.profile.seed, req.page_index, li, seed_salt + 0xF48),
            )
            kin = LineKinematics(
                seed=contextual_seed(self.profile.seed, req.page_index, li, seed_salt, 0x71),
                x_start_mm=req.x_mm,
                style=style,
                fatigue=fat,
            )
            base_y0 = req.baseline_y_mm + li * req.line_pitch_mm
            # Pre-draw inter-word space factors (kin.ar_space is dedicated to spaces in render)
            # so exact line width is known before choosing sx_mul and the right margin never spills.
            sp_factors = [1.0] + [
                float(np.clip(1.0 + kin.space_sigma * kin.ar_space.next(), 0.65, 1.40))
                for _ in line_items[1:]
            ]
            # Human hand never collapses inter-word air below ~0.5 xh even at the right margin:
            # pre-divide floor by min_squeeze so post-squeeze gap >= 0.5*xh and width stays linear.
            space_floor_pre = 0.50 * style.x_height_mm / max(0.70, min_squeeze)
            spaces_mm = [
                0.0,
                *(
                    max(space_floor_pre, space_w * sp_factors[k]) + line_items[k].lead_pad
                    for k in range(1, len(line_items))
                ),
            ]
            space_sum = sum(spaces_mm)
            word_w_sum = sum(it.natural_w for it in line_items)
            exact_nat_w = word_w_sum + space_sum
            sx_mul = line_squeeze
            if exact_nat_w * sx_mul > req.max_width_mm:
                sx_mul = req.max_width_mm / max(1e-4, exact_nat_w)
            elif line_squeeze >= 0.999:
                natural_w0 = word_w_sum + space_w * max(0, len(line_items) - 1)
                fill_t = min(1.0, max(0.0, (natural_w0 / req.max_width_mm - 0.80) / 0.20))
                sx_mul = 1.0 - 0.03 * style.end_of_line_squeeze * fill_t
            kin.ground_for_width(exact_nat_w * sx_mul)
            warp = SmoothInstanceWarp(
                contextual_seed(self.profile.seed, req.page_index, li, seed_salt + 0x72),
                style,
                fat.hurry_eff,
            )
            line_start_idx = len(all_strokes)
            x_cursor = req.x_mm
            x_start_line = x_cursor
            x_center = req.x_mm + 0.5 * min(req.max_width_mm, exact_nat_w * sx_mul)
            parts: list[str] = []
            for wi_in_line, wp in enumerate(line_items):
                if wi_in_line > 0:
                    x_cursor += spaces_mm[wi_in_line] * sx_mul
                parts.append(wp.text)
                owners: list[set[int]] | None = [] if stroke_audit is not None or req.continuous else None
                primary_count: list[int] | None = [] if req.continuous else None
                word_strokes, end_x = self.emit_word(
                    wp,
                    x0=x_cursor,
                    base_y=base_y0,
                    x_center=x_center,
                    sx_mul=sx_mul,
                    warp=warp,
                    kin=kin,
                    seed_salt=seed_salt,
                    li=li,
                    stroke_owners=owners,
                    primary_count=primary_count,
                )
                if req.continuous and primary_count is not None:
                    from backend.app.services.handwriting.continuous_word import (
                        ContinuousWordError,
                        connect_word,
                    )

                    body = word_strokes[: primary_count[0]]
                    secondary = word_strokes[primary_count[0] :]
                    try:
                        word_strokes = [connect_word(body, secondary=secondary), *secondary]
                    except ContinuousWordError as exc:
                        detail = ""
                        if owners is not None and exc.pair_index is not None:
                            indices = owners[exc.pair_index] | owners[exc.pair_index + 1]
                            labels = [f"{wp.chars[i].ch} ({wp.chars[i].allo.id})" for i in sorted(indices)]
                            if labels:
                                detail = f"; глифы: {', '.join(labels)}"
                        raise ContinuousWordError(
                            f"Не удалось написать слитно слово «{wp.text}»: {exc}{detail}"
                        ) from exc
                    if owners is not None:
                        owners = [set().union(*owners[: primary_count[0]]), *owners[primary_count[0] :]]
                if stroke_audit is not None and owners is not None:
                    assert len(owners) == len(word_strokes)
                    stroke_audit.append(("".join(pc.ch for pc in wp.chars), owners))
                all_strokes.extend(word_strokes)
                x_cursor = end_x
                char_total += len(wp.chars)

            line_slice = all_strokes[line_start_idx:]
            bbox = _strokes_bbox(line_slice) or (req.x_mm, base_y0, req.x_mm, base_y0)
            line_models.append(
                SynthesizedLine(
                    line_index=li,
                    text=" ".join(p for p in parts if p),
                    x0_mm=round(x_start_line, 3),
                    x1_mm=round(x_cursor, 3),
                    baseline_y_mm=round(base_y0, 3),
                    bbox_mm=tuple(round(v, 3) for v in bbox),  # type: ignore[arg-type]
                    stroke_indices=list(range(line_start_idx, len(all_strokes))),
                    applied_squeeze=round(sx_mul, 4),
                )
            )

        metrics = compute_metrics(
            all_strokes,
            char_count=char_total,
            line_count=len(line_models),
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )
        bbox = metrics.bbox_mm or (
            req.x_mm,
            req.baseline_y_mm - 4.0,
            req.x_mm + req.max_width_mm,
            req.baseline_y_mm + 2.0,
        )
        svg = strokes_to_standalone_svg(
            all_strokes,
            bbox,
            req.ink_color,
            req.pen_width_mm,
            pad_mm=1.5,
            opacity=req.ink_opacity,
        )
        return RenderTextResponse(
            profile_id=self.profile.id,
            strokes_mm=all_strokes,
            lines=line_models,
            svg=svg,
            metrics=metrics,
            missing_chars=sorted(missing),
            truncated=truncated,
        )
