"""Adapters from open single-line / scanned Russian handwriting sources into ``StrokePack``.

Sources (see ``backend/data/fonts/handwriting/THIRD_PARTY_FONTS.md``):
  * ``tvoiotchim12/handwrite_text_generator-plotter`` (MIT): 285 real ballpoint scans,
    4 natural allographs per Cyrillic letter + digit, clean ink masks + tuned entry/exit tangents.
  * ``Kofein123/Plotterm`` (MIT / SIL OFL 1.1): ``propis`` copybook cursive, ``OpenGOST`` type A/B
    technical hands, and multi-variant single-line ``Caveat``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.app.services.handwriting.font_importer import (
    DEFAULT_OPTIONS,
    ImporterOptions,
    _build_allograph,
    _finalize_pack,
    _mask_to_normalized_strokes,
    resample_polyline,
)
from backend.app.services.handwriting.hybrid import transform_allograph
from backend.app.services.handwriting.pack_models import PackAllograph, PackInfo, StrokePack

# Typographic height/baseline classes of the real scanned writer (hf, bf):
# total normalized height = hf * x_height, baseline sits at bf * height from crop top.
_LOWER_ASC = set("б")
_LOWER_DESC = set("друцщ")
_LOWER_BOTH = set("ф")
_UPPER_DESC = set("ДЦЩУФ")
_SCAN_PUNCT: dict[str, tuple[float, float]] = {
    ".": (0.22, 1.05),
    ",": (0.34, 0.95),
    ":": (0.65, 1.05),
    ";": (0.75, 0.95),
    "!": (1.65, 1.00),
    "?": (1.65, 1.00),
    "-": (0.12, 5.2),
    "—": (0.12, 5.2),
    "(": (1.55, 0.82),
    ")": (1.55, 0.82),
    "«": (0.60, 1.55),
    "»": (0.60, 1.55),
}


def scan_glyph_class(ch: str) -> tuple[float, float]:
    if ch in _SCAN_PUNCT:
        return _SCAN_PUNCT[ch]
    if ch.isdigit():
        return (1.62, 1.00)
    if ch.isupper():
        return (1.95, 0.86) if ch in _UPPER_DESC else (1.85, 1.00)
    if ch in _LOWER_ASC:
        return (1.55, 1.00)
    if ch in _LOWER_DESC:
        return (1.55, 0.68)
    if ch in _LOWER_BOTH:
        return (1.80, 0.56)
    if ch in "ёй":
        return (1.22, 1.00)
    return (1.00, 1.00)


def scanned_dir_to_pack(
    glyphs_dir: Path,
    *,
    pack_id: str = "scan_student",
    name_ru: str = "Живой конспект (сканы)",
    options: ImporterOptions = DEFAULT_OPTIONS,
    info_kw: dict[str, Any] | None = None,
) -> StrokePack:
    npz_data: Any = None
    if glyphs_dir.is_file() and glyphs_dir.suffix == ".npz":
        npz_data = np.load(glyphs_dir, allow_pickle=False)
        index = json.loads(str(npz_data["index_json"]))
        anchors = json.loads(str(npz_data["anchors_json"])) if "anchors_json" in npz_data else {}
    elif (glyphs_dir / "scan_masks.npz").is_file():
        npz_data = np.load(glyphs_dir / "scan_masks.npz", allow_pickle=False)
        index = json.loads(str(npz_data["index_json"]))
        anchors = json.loads(str(npz_data["anchors_json"])) if "anchors_json" in npz_data else {}
    else:
        index = json.loads((glyphs_dir / "index.json").read_text(encoding="utf-8"))
        anchors_path = glyphs_dir / "anchors.json"
        anchors = json.loads(anchors_path.read_text(encoding="utf-8")) if anchors_path.is_file() else {}

    # Per-letter natural height factor of real hand (и is naturally shorter than е)
    raw_heights: dict[str, list[int]] = {}
    for g in index:
        if g.get("file") and g.get("height"):
            raw_heights.setdefault(g["char"], []).append(int(g["height"]))
    lower_x = set("авгдежийклмнопстухчшъыьэюя")
    refs = [float(np.median(v)) for c, v in raw_heights.items() if c in lower_x]
    ref_h = float(np.median(refs)) if refs else 39.0

    glyphs: dict[str, list[PackAllograph]] = {}
    for g in index:
        fname = g.get("file")
        ch = g.get("char")
        if not fname or not ch:
            continue
        if npz_data is not None:
            key = f"mask__{fname}"
            if key not in npz_data:
                continue
            mask = npz_data[key] > 40
        else:
            mask_file = glyphs_dir / f"mask_{fname}"
            src_file = mask_file if mask_file.is_file() else glyphs_dir / fname
            if not src_file.is_file():
                continue
            raw = cv2.imread(str(src_file), cv2.IMREAD_GRAYSCALE)
            if raw is None:
                continue
            mask = raw > 40 if mask_file.is_file() else raw < 200
        ys, xs = np.where(mask)
        if len(xs) < 3:
            continue
        crop = mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1].astype(np.uint8) * 255
        hf, bf = scan_glyph_class(ch)
        if ch in lower_x and ch in raw_heights:
            nat = float(np.clip(np.median(raw_heights[ch]) / ref_h, 0.88, 1.16))
            hf *= nat
        # Upscale tiny ~50 px scans x3.2 with cubic interpolation so Lee skeleton follows real pen
        # curvature smoothly instead of staircase pixels
        up = 3.2
        big = cv2.resize(crop, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC) > 110
        eff_opts = ImporterOptions(
            x_height_px=options.x_height_px,
            junction_radius_ratio=options.junction_radius_ratio,
            spur_radius_ratio=options.spur_radius_ratio,
            smooth_sigma_px=options.smooth_sigma_px * up * 0.6,
            rdp_eps_px=options.rdp_eps_px * up * 0.8,
            out_step=options.out_step,
        )
        xh_px = (crop.shape[0] * up) / max(0.2, hf)
        baseline_px = float(big.shape[0]) * bf
        body, post, cls = _mask_to_normalized_strokes(big, baseline_px, xh_px, eff_opts)
        if not body and not post:
            continue

        w_norm = crop.shape[1] / max(1.0, crop.shape[0]) * hf
        # Upstream anchors.json stores fractions of the *untrimmed grid cell* (165x244 px), NOT of
        # the tight ink bbox — positions cannot be reused after cropping, only tangent directions.
        anc = anchors.get(ch) or {}
        ket = kxt = None
        if isinstance(anc.get("entry"), dict):
            e = anc["entry"]
            ket = (abs(float(e["dx"])) + 0.15, float(e["dy"]))
        if isinstance(anc.get("exit"), dict):
            x = anc["exit"]
            kxt = (abs(float(x["dx"])) + 0.15, float(x["dy"]))

        var = int(g.get("variant", 1))
        allo = _build_allograph(
            ch,
            f"{pack_id}_v{var}",
            w_norm + 0.14,
            body,
            post,
            cls,
            connected=True,
            known_entry=None,
            known_exit=None,
            known_entry_tan=ket,
            known_exit_tan=kxt,
        )
        # Real scan variants differ in height by up to +-20%; HumanKinematics AR(1) already
        # supplies live +-10..18% size variation, so compress scan-internal spread to ~+-7%.
        if ch in lower_x and abs(allo.natural_h - 1.0) > 0.07:
            target = 1.0 + 0.35 * (allo.natural_h - 1.0)
            k = float(np.clip(target / max(0.5, allo.natural_h), 0.86, 1.16))
            allo = transform_allograph(allo, sx=1.0 / math.sqrt(k), sy=k)
        glyphs.setdefault(ch, []).append(allo)

    info = PackInfo(
        pack_id=pack_id,
        name_ru=name_ru,
        source_format="scan",
        connected=True,
        cap_height=1.85,
        ascender_height=1.55,
        descender_depth=0.55,
        **(info_kw or {}),
    )
    return _finalize_pack(StrokePack(info=info, glyphs=glyphs))


def plotterm_dict_to_pack(
    data: dict[str, Any],
    *,
    pack_id: str,
    name_ru: str | None = None,
    default_x_height: float = 100.0,
    options: ImporterOptions = DEFAULT_OPTIONS,
    info_kw: dict[str, Any] | None = None,
) -> StrokePack:
    """Convert Plotterm ``FontData`` (y-up) into StrokePack with measured baseline & x-height.

    Some upstream JSON sets have baseline slightly above y=0 (e.g. propis ``y_base ~= 3``);
    calibrating both ``y_base`` and ``x_height`` from the 5th/95th percentiles of ``аеикмнопсх``
    keeps every source exactly on baseline=0 / x-top=-1.
    """
    raw_glyphs = data.get("glyphs") or {}
    bottoms: list[float] = []
    tops: list[float] = []
    for ch in "аеикмнопсх":
        rg = raw_glyphs.get(ch)
        if not rg:
            continue
        g0 = rg[0] if isinstance(rg, list) else rg
        ys = np.asarray([y for st in (g0.get("s") or []) for y in st[1::2]], dtype=np.float64)
        if len(ys) >= 4:
            bottoms.append(float(np.percentile(ys, 5)))
            tops.append(float(np.percentile(ys, 95)))
    declared_xh = float(data.get("xHeight") or default_x_height)
    y_base = float(np.median(bottoms)) if bottoms else 0.0
    y_top = float(np.median(tops)) if tops else y_base + declared_xh
    xh = max(1e-3, y_top - y_base)
    cap_h = float(data.get("capHeight") or 1.65 * declared_xh) * (xh / declared_xh)
    desc = abs(float(data.get("descender") or 0.55 * declared_xh)) * (xh / declared_xh)
    connected = pack_id in ("propis", "caveat_sl") or bool((info_kw or {}).get("connected", False))
    glyphs: dict[str, list[PackAllograph]] = {}
    for ch, raw_g in raw_glyphs.items():
        if not ch or ch == " ":
            continue
        variants = raw_g if isinstance(raw_g, list) else [raw_g]
        allos: list[PackAllograph] = []
        for vi, g in enumerate(variants):
            flat_strokes = g.get("s") or []
            polys: list[np.ndarray] = []
            for flat in flat_strokes:
                arr = np.asarray(flat, dtype=np.float64).reshape(-1, 2)
                if len(arr) < 2:
                    continue
                q = np.column_stack([arr[:, 0] / xh, (y_base - arr[:, 1]) / xh])  # y-up -> y-down
                q = resample_polyline(q, options.out_step)
                if len(q) >= 2:
                    polys.append(q)
            if not polys:
                continue
            oi = int(g.get("oi", 0))
            main_idx = min(max(0, oi), len(polys) - 1)
            ordered = [polys[main_idx]] + [p for i, p in enumerate(polys) if i != main_idx]
            if ch in "ёйЁЙ" and len(ordered) > 1:
                body = ordered[:1]
                post = ordered[1:]
            else:
                body = ordered
                post = []
            ke = kx = None
            if g.get("i"):
                ke = (float(g["i"][0]) / xh, (y_base - float(g["i"][1])) / xh)
            if g.get("o"):
                kx = (float(g["o"][0]) / xh, (y_base - float(g["o"][1])) / xh)
            adv = float(g.get("w", 0.7 * xh)) / xh
            spacing = float(data.get("letterSpacing", 0.12 * declared_xh)) / declared_xh
            allo = _build_allograph(
                ch,
                f"{pack_id}_v{vi}",
                max(0.15, adv + (0.35 * spacing if ch.isalnum() else 0.0)),
                body,
                post,
                [False] * len(body),
                connected=connected,
                known_entry=ke,
                known_exit=kx,
                known_entry_tan=None,
                known_exit_tan=None,
            )
            allos.append(allo)
        if allos:
            glyphs[ch] = allos

    info = PackInfo(
        pack_id=pack_id,
        name_ru=name_ru or str(data.get("name") or pack_id),
        source_format="json",
        connected=connected,
        cap_height=round(cap_h / max(1e-6, xh), 4),
        descender_depth=round(desc / max(1e-6, xh), 4),
        **(info_kw or {}),
    )
    return _finalize_pack(StrokePack(info=info, glyphs=glyphs))
