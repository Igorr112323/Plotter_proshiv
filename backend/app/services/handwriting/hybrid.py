"""Compatible 2–3 StrokePack hybridization + per-writer personal letter habits (Stage 4.5).

Donor glyphs are substituted by *coherent graphic families* (``и/й/н/п``, ``м/л/я``, ``ш/щ/ц``,
``о/а/е/ё/с``, ...) rather than independently per letter — real people keep related letters
consistent. Every donor pack is normalized to the blended x-height (already 1.0), cap-height
ratio and mean advance before mixing, then ``personal_letter_bias`` shapes individual habits
(``о,е,с`` narrower/smaller, ``к,р,в`` wider/taller, etc.).
"""

from __future__ import annotations

import hashlib
import math
import threading
from typing import TYPE_CHECKING

import numpy as np

from backend.app.services.handwriting.models import AnchorType, Point2
from backend.app.services.handwriting.pack_models import PackAllograph, PackInfo, StrokePack

if TYPE_CHECKING:
    from backend.app.services.handwriting.models import HandwritingProfile
    from backend.app.services.handwriting.pack_store import PackStore

# Characters tracked in anti-collision personal-habit fingerprint (16 perceptual axes)
BIAS_CHARS: tuple[str, ...] = (
    "а",
    "о",
    "е",
    "с",
    "к",
    "р",
    "в",
    "т",
    "н",
    "м",
    "л",
    "д",
    "у",
    "ш",
    "ф",
    "я",
)

# Default writer tendency before individual jitter: ovals slightly compact, diagonals wider
_BIAS_PRIOR: dict[str, float] = {
    "о": -0.08,
    "е": -0.07,
    "с": -0.08,
    "к": 0.09,
    "р": 0.08,
    "в": 0.07,
    "м": 0.03,
    "ш": -0.03,
    "щ": -0.03,
    "т": -0.04,
}

FAMILY_GROUPS: tuple[str, ...] = (
    "ийнпИЙНП",
    "мляМЛЯ",
    "шщцШЩЦ",
    "оаеёсОАЕЁС",
    "тргТРГ",
    "вбфВБФ",
    "хжкХЖК",
    "дузчДУЗЧ",
    "ъыьэюЪЫЬЭЮ",
    "0123456789",
)

# Compatibility matrix between built-in bases: >0.5 allows hybridization without visual clash
_CONNECTED_FAST = {"caveat", "bad_script", "bellota_italic", "scan_student"}
_SEMI_PRINT = {"neucha", "underdog", "pangolin", "balsamiq_italic", "shantell_italic"}
_TECH = {"gost_a", "gost_b"}

ARCHETYPE_PACK_POOLS: dict[str, tuple[str, ...]] = {
    "school": ("propis", "bellota_italic", "caveat", "balsamiq_italic"),
    "compact": ("caveat", "shantell_italic", "scan_student", "neucha"),
    "angular": ("gost_a", "gost_b", "underdog", "pangolin"),
    "wide_sweeping": ("bad_script", "caveat", "bellota_italic", "balsamiq_italic"),
    "fast_note": ("shantell_italic", "scan_student", "caveat", "underdog"),
}

ALL_BASE_POOL: tuple[str, ...] = (
    "balsamiq_italic",
    "scan_student",
    "shantell_italic",
    "neucha",
    "underdog",
    "bellota_italic",
    "bad_script",
    "caveat",
    "pangolin",
    "gost_a",
    "gost_b",
    "propis",
)


def sample_personal_bias_batch(rng: np.random.Generator, k: int) -> list[dict[str, float]]:
    """Vectorized personal letter-habit sampler for ``k`` writers (one RNG draw per axis)."""
    n = len(BIAS_CHARS)
    priors = np.asarray([_BIAS_PRIOR.get(ch, 0.0) for ch in BIAS_CHARS], dtype=np.float64)
    oval_idx = [i for i, ch in enumerate(BIAS_CHARS) if ch in "оес"]
    diag_idx = [i for i, ch in enumerate(BIAS_CHARS) if ch in "крв"]
    priors_mat = np.broadcast_to(priors, (k, n)).copy()
    priors_mat[:, oval_idx] += rng.uniform(-0.03, 0.03, size=(k, 1))
    priors_mat[:, diag_idx] += rng.uniform(-0.03, 0.04, size=(k, 1))
    vals = np.round(np.clip(priors_mat + rng.normal(0.0, 0.028, size=(k, n)), -0.12, 0.14), 4)
    return [{ch: float(vals[j, i]) for i, ch in enumerate(BIAS_CHARS)} for j in range(k)]


def sample_personal_bias(rng: np.random.Generator) -> dict[str, float]:
    """One writer's stable per-letter width/height habit (−12%..+14%)."""
    return sample_personal_bias_batch(rng, 1)[0]


def packs_compatible(a: str, b: str) -> bool:
    if a == b:
        return True
    # No other base has been explicitly validated against these handwriting
    # sources (or user imports). Avoid silently blending unrelated hands.
    if {a, b} & {"propis", "scan_student"} or a.startswith("user_") or b.startswith("user_"):
        return False
    sa = "c" if a in _CONNECTED_FAST or a in ("propis", "user") else ("s" if a in _SEMI_PRINT else "t")
    sb = "c" if b in _CONNECTED_FAST or b in ("propis", "user") else ("s" if b in _SEMI_PRINT else "t")
    if a.startswith("user_") or b.startswith("user_"):
        return {sa, sb} != {"c", "t"}
    if {sa, sb} == {"c", "t"}:
        return False  # copybook cursive + rigid technical GOST clash
    if {sa, sb} == {"s", "t"}:
        return True  # Underdog/Pangolin blend naturally with technical print
    if sa == "c" and sb == "c":
        # scan_student has real non-uniform per-letter widths: blend gently only
        return True
    return True


def sample_donors_for_base(
    base: str,
    pool: tuple[str, ...],
    rng: np.random.Generator,
    available: set[str] | None = None,
    *,
    hybrid_prob: float = 0.38,
    compat_override: list[str] | None = None,
) -> tuple[list[str], list[float]]:
    cands = [p for p in pool if available is None or p in available]
    u = float(rng.uniform())
    if u >= hybrid_prob:
        return [], []
    n_donors = 3 if u < 0.04 else (2 if u < 0.13 else 1)
    if compat_override is not None:
        compat = compat_override
    else:
        compat = [p for p in ALL_BASE_POOL if p != base and (available is None or p in available)]
        compat = [p for p in compat if packs_compatible(base, p)] or [p for p in cands if p != base]
    if not compat:
        return [], []
    # Prefer donors from the same archetype pool 70% of the time
    in_pool = [p for p in compat if p in cands]
    if in_pool and float(rng.uniform()) < 0.70:
        compat = in_pool
    idx = rng.choice(len(compat), size=min(n_donors, len(compat)), replace=False)
    donors = [str(compat[int(i)]) for i in idx]
    if len(donors) == 1:
        mixes = [round(float(rng.uniform(0.22, 0.42)), 3)]
    elif len(donors) == 2:
        mixes = [round(float(rng.uniform(0.18, 0.30)), 3), round(float(rng.uniform(0.14, 0.24)), 3)]
    else:
        mixes = [
            round(float(rng.uniform(0.18, 0.26)), 3),
            round(float(rng.uniform(0.12, 0.20)), 3),
            round(float(rng.uniform(0.08, 0.14)), 3),
        ]
    return donors, mixes


def sample_pack_spec(
    pool: tuple[str, ...],
    rng: np.random.Generator,
    available: set[str] | None = None,
    *,
    hybrid_prob: float = 0.38,
) -> tuple[str, list[str], list[float]]:
    cands = [p for p in pool if available is None or p in available]
    if not cands:
        cands = [p for p in ALL_BASE_POOL if available is None or p in available] or ["balsamiq_italic"]
    base = str(cands[int(rng.integers(0, len(cands)))])
    donors, mixes = sample_donors_for_base(base, tuple(cands), rng, available, hybrid_prob=hybrid_prob)
    return base, donors, mixes


def _scale_pts(pts: list[Point2], sx: float, sy: float) -> list[Point2]:
    if abs(sx - 1.0) < 1e-6 and abs(sy - 1.0) < 1e-6:
        return [(float(x), float(y)) for x, y in pts]
    return [(float(x * sx), float(y * sy)) for x, y in pts]


def transform_allograph(
    a: PackAllograph,
    *,
    sx: float,
    sy: float,
    new_id: str | None = None,
) -> PackAllograph:
    """Anisotropic scale in normalized x-height coordinates (y=0 baseline invariant)."""
    ex, ey = a.entry
    xx, xy = a.exit
    etx, ety = a.entry_tangent
    xtx, xty = a.exit_tangent
    etx, ety = etx * sx, ety * sy
    xtx, xty = xtx * sx, xty * sy
    en = max(1e-9, math.hypot(etx, ety))
    xn = max(1e-9, math.hypot(xtx, xty))
    return PackAllograph.model_construct(
        id=new_id or a.id,
        advance=round(max(0.04, a.advance * sx), 4),
        natural_h=round(max(0.5, min(2.5, a.natural_h * sy)), 4),
        entry=(round(ex * sx, 4), round(ey * sy, 4)),
        exit=(round(xx * sx, 4), round(xy * sy, 4)),
        entry_type=a.entry_type,
        exit_type=a.exit_type,
        entry_tangent=(round(etx / en, 4), round(ety / en, 4)),
        exit_tangent=(round(xtx / xn, 4), round(xty / xn, 4)),
        ligature_allowed=a.ligature_allowed,
        strokes=[_scale_pts(s, sx, sy) for s in a.strokes],
        post=[_scale_pts(s, sx, sy) for s in a.post],
        closed_loops=list(a.closed_loops),
        bbox_x=None,
    )


def _apply_bias(a: PackAllograph, ch: str, bias: dict[str, float]) -> PackAllograph:
    b = bias.get(ch)
    if b is None and ch.isupper():
        b = bias.get(ch.lower(), 0.0) * 0.65
    if b is None or abs(b) < 1e-4:
        return a
    # Personal habit affects width fully and height at 60% (hand pressure + oval habit)
    return transform_allograph(a, sx=1.0 + b, sy=1.0 + 0.60 * b, new_id=f"{a.id}_b{b:+.3f}")


_HYBRID_CACHE: dict[tuple[object, ...], StrokePack] = {}
_HYBRID_LOCK = threading.Lock()
_MAX_HYBRIDS = 96


def clear_hybrid_cache() -> None:
    with _HYBRID_LOCK:
        _HYBRID_CACHE.clear()
    with _ENVELOPE_LOCK:
        _ENVELOPE_CACHE.clear()


def measure_upper_height(pack: StrokePack) -> float:
    """Median ink top height of Cyrillic uppercase АВЕКМНОРТ in normalized x-height units."""
    hs: list[float] = []
    for ch in "АВЕКМНОРТ":
        for a in pack.glyphs.get(ch, []):
            ys = [pt[1] for st in a.strokes for pt in st]
            if ys:
                hs.append(-min(ys))
    return float(np.median(hs)) if hs else float(pack.info.cap_height)


def measure_lower_body_height(pack: StrokePack) -> float:
    """Median visible body height, clipping ascenders and descenders."""
    heights: list[float] = []
    for ch in "аеимнопрстш":
        for allo in pack.glyphs.get(ch, []):
            ys = [y for st in allo.strokes for _, y in st if -1.2 <= y <= 0.15]
            if ys:
                heights.append(max(ys) - min(ys))
    return float(np.median(heights)) if heights else 1.0


def resolve_profile_pack(profile: HandwritingProfile, store: PackStore) -> StrokePack:
    """Materialize pure base or compatible 2–3 pack hybrid + personal letter bias (cached)."""
    base_id = profile.base_pack_id or "balsamiq_italic"
    donors = tuple(profile.donor_pack_ids[:3])
    mixes = tuple(round(float(w), 4) for w in profile.hybrid_mix[: len(donors)])
    bias_items = tuple(sorted((k, round(float(v), 4)) for k, v in profile.personal_letter_bias.items()))
    if store.path_for(base_id) is None:
        # Deleted user-imported pack: stay on real StrokePack v2 contours instead of procedural v1
        base_id = "balsamiq_italic"
        donors = ()
        mixes = ()
    else:
        # Filter paired ids and weights together: old profiles may already
        # contain combinations which are no longer visually compatible.
        available = [
            (d, mixes[i] if i < len(mixes) else 0.0)
            for i, d in enumerate(donors)
            if store.path_for(d) is not None and packs_compatible(base_id, d)
        ]
        donors = tuple(d for d, _ in available)
        mixes = tuple(w for _, w in available)
    if not donors and not bias_items:
        return store.get(base_id)
    key = (base_id, donors, mixes, bias_items, int(profile.seed) % 4099)
    with _HYBRID_LOCK:
        if key in _HYBRID_CACHE:
            return _HYBRID_CACHE[key]

    base = store.get(base_id)
    if not donors:
        glyphs = {
            ch: [_apply_bias(a, ch, profile.personal_letter_bias) for a in allos]
            for ch, allos in base.glyphs.items()
        }
        info = base.info.model_copy(update={"pack_id": f"{base_id}+bias"})
        pack = StrokePack(info=info, glyphs=glyphs)
    else:
        donor_packs = [store.get(d) for d in donors]
        weights = list(mixes) + [0.0] * (len(donor_packs) - len(mixes))
        total_d = min(0.65, max(0.0, sum(weights)))
        if total_d > sum(weights) and sum(weights) > 0:
            weights = [w * total_d / sum(weights) for w in weights]

        # All StrokePacks already share normalized x-height (lowercase body top y = -1.0).
        # PackInfo.cap_height is a 95th-percentile metric polluted by ф/б/д ascenders — never
        # rescale lowercase by it (caused 32% capitel jumps between base and donor letters).
        src_packs = [base, *donor_packs]
        src_weights = [max(0.0, 1.0 - sum(weights)), *weights]
        uppers = [measure_upper_height(sp) for sp in src_packs]
        target_cap = sum(w * u for w, u in zip(src_weights, uppers, strict=True))
        target_adv = sum(w * sp.info.mean_advance for w, sp in zip(src_weights, src_packs, strict=True))
        cursive_mix = all(sp.info.pack_category == "cursive" for sp in src_packs)
        lower_heights = [measure_lower_body_height(sp) for sp in src_packs]
        target_lower = sum(w * h for w, h in zip(src_weights, lower_heights, strict=True))
        lower_scales = [target_lower / max(0.1, h) if cursive_mix else 1.0 for h in lower_heights]
        # (sx_all, sy_upper) per source; lowercase uses measured body heights.
        src_scales: list[tuple[float, float]] = [
            (
                float(np.clip(target_adv / max(0.1, sp.info.mean_advance), 0.90, 1.10)),
                float(np.clip((target_cap / max(0.5, up)) ** 0.55, 0.86, 1.12)),
            )
            for sp, up in zip(src_packs, uppers, strict=True)
        ]
        base_sx, base_sy_upper = src_scales[0]
        donor_scales = src_scales[1:]

        # Stable group -> source choice derived from profile seed (independent of text)
        group_pick: dict[str, int] = {}
        for gi, fam in enumerate(FAMILY_GROUPS):
            h = hashlib.blake2b(f"{profile.seed}:{gi}:{fam}".encode(), digest_size=8).digest()
            u = int.from_bytes(h, "little") / float(2**64)
            src = -1  # -1 = base
            acc = 0.0
            for di, w in enumerate(weights):
                acc += w
                if u < acc:
                    src = di
                    break
            for ch in fam:
                group_pick[ch] = src

        all_chars = set(base.glyphs)
        for dp in donor_packs:
            all_chars |= set(dp.glyphs)
        glyphs: dict[str, list[PackAllograph]] = {}
        for ch in sorted(all_chars):
            src = group_pick.get(ch, -1)
            if not ch.isalnum():
                src = -1  # punctuation & digits of the main writer keep rhythm consistent
            if ch in "0123456789":
                src = group_pick.get("0", -1)
            is_upper = ch.isalpha() and ch.isupper()
            if src >= 0 and ch in donor_packs[src].glyphs:
                dsx, dsy_upper = donor_scales[src]
                dsy = dsy_upper if is_upper else (lower_scales[src + 1] if ch.islower() else 1.0)
                allos = [transform_allograph(a, sx=dsx, sy=dsy) for a in donor_packs[src].glyphs[ch]]
            elif ch in base.glyphs:
                bsy = base_sy_upper if is_upper else (lower_scales[0] if ch.islower() else 1.0)
                allos = [transform_allograph(a, sx=base_sx, sy=bsy) for a in base.glyphs[ch]]
            else:
                continue
            glyphs[ch] = [_apply_bias(a, ch, profile.personal_letter_bias) for a in allos]

        # Upper exits (о/в/б) must stay coherent across the hybrid
        for ch in "оёвбОЁВБ":
            for a in glyphs.get(ch, []):
                if a.exit[1] < -0.22 or ch in "оёв":
                    a.exit_type = AnchorType.UPPER

        w_base = 1.0 - sum(weights)
        conn_score = w_base * float(base.info.connected) + sum(
            w * float(dp.info.connected) for dp, w in zip(donor_packs, weights, strict=False)
        )
        info = PackInfo(
            pack_id=f"hyb_{base_id}_{'_'.join(donors)}",
            name_ru=f"{base.info.name_ru} (гибрид)",
            author=f"{base_id} + {', '.join(donors)}",
            source_format="hybrid",
            license="; ".join(dict.fromkeys([base.info.license, *(dp.info.license for dp in donor_packs)])),
            builtin=base.info.builtin and all(dp.info.builtin for dp in donor_packs),
            pack_category=(
                "cursive"
                if all(sp.info.pack_category == "cursive" for sp in src_packs)
                else base.info.pack_category
            ),
            connected=conn_score >= 0.45,
            cap_height=round(target_cap, 4),
            ascender_height=base.info.ascender_height,
            descender_depth=base.info.descender_depth,
            mean_advance=round(target_adv, 4),
            coverage=len(glyphs),
        )
        pack = StrokePack(info=info, glyphs=glyphs)

    with _HYBRID_LOCK:
        if len(_HYBRID_CACHE) >= _MAX_HYBRIDS:
            _HYBRID_CACHE.pop(next(iter(_HYBRID_CACHE)))
        _HYBRID_CACHE[key] = pack
    return pack


_ENVELOPE_CACHE: dict[int, tuple[StrokePack, tuple[float, float, float]]] = {}
_ENVELOPE_LOCK = threading.Lock()


def measure_pack_envelope(pack: StrokePack) -> tuple[float, float, float]:
    """True baked ink bounds ``(cap_top, asc_top, desc_bot)`` in normalized x-height units.

    Unlike 95th-percentile font metrics, includes ``Й/Ё`` diacritics and real ``з/ц/щ/р/у`` tails
    so Baseline Gravity budgets the actual worst-case vertical span of synthesized rows.
    """
    key = id(pack)
    with _ENVELOPE_LOCK:
        hit = _ENVELOPE_CACHE.get(key)
        if hit is not None and hit[0] is pack:
            return hit[1]
    cap_top = max(1.10, pack.info.cap_height)
    asc_top = max(1.28, pack.info.ascender_height)
    desc_bot = max(0.25, pack.info.descender_depth)
    for ch, allos in pack.glyphs.items():
        if not ch.isalpha():
            continue
        for a in allos:
            ymin, ymax = 0.0, 0.0
            for poly in (*a.strokes, *a.post):
                if poly:
                    arr = np.asarray(poly, dtype=np.float64)
                    ymin = min(ymin, float(arr[:, 1].min()))
                    ymax = max(ymax, float(arr[:, 1].max()))
            if ch.isupper():
                cap_top = max(cap_top, -ymin)
            elif ch.islower():
                asc_top = max(asc_top, -ymin)
            desc_bot = max(desc_bot, ymax)
    env = (round(cap_top, 4), round(asc_top, 4), round(desc_bot, 4))
    with _ENVELOPE_LOCK:
        if len(_ENVELOPE_CACHE) >= 64:
            _ENVELOPE_CACHE.pop(next(iter(_ENVELOPE_CACHE)))
        _ENVELOPE_CACHE[key] = (pack, env)
    return env
