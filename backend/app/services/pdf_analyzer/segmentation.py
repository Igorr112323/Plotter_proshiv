"""Handwriting mask extraction: template subtraction + HSV/Lab single-PDF fallback."""

from __future__ import annotations

import cv2
import numpy as np

from backend.app.services.pdf_analyzer.models import RectMm, SegmentationStats
from backend.app.services.pdf_analyzer.render import PageRender


def _ellipse(radius_px: int) -> np.ndarray:
    r = max(1, int(radius_px))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def _apply_exclusions(mask: np.ndarray, exclusions: list[RectMm], px_per_mm: float) -> np.ndarray:
    if not exclusions:
        return mask
    out = mask.copy()
    h, w = out.shape[:2]
    for rect in exclusions:
        x0 = max(0, round(min(rect.x0, rect.x1) * px_per_mm))
        x1 = min(w, round(max(rect.x0, rect.x1) * px_per_mm))
        y0 = max(0, round(min(rect.y0, rect.y1) * px_per_mm))
        y1 = min(h, round(max(rect.y0, rect.y1) * px_per_mm))
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = 0
    return out


def _chroma_projection_ok(
    rgb: np.ndarray, seed_rgb: np.ndarray, min_ratio: float = 0.32
) -> tuple[np.ndarray, bool]:
    """Project pixel chroma onto estimated ink chroma direction (works for blue/violet/red/green)."""
    c_seed = seed_rgb.astype(np.float32) - float(seed_rgb.mean())
    norm2 = float(np.dot(c_seed, c_seed))
    if norm2 < 18.0**2:
        return np.ones(rgb.shape[:2], dtype=bool), False
    c_pix = rgb.astype(np.float32) - rgb.astype(np.float32).mean(axis=2, keepdims=True)
    proj = (c_pix @ c_seed) / (norm2 + 1e-6)
    return proj >= min_ratio, True


def _hysteresis_components(
    strong: np.ndarray,
    weak: np.ndarray,
    exterior: np.ndarray,
    px_per_mm: float,
) -> tuple[np.ndarray, int]:
    s = px_per_mm
    n, labels, stats, _ = cv2.connectedComponentsWithStats(weak.astype(np.uint8), connectivity=8)
    if n <= 1:
        return np.zeros_like(weak, dtype=np.uint8), 0
    strong_counts = np.bincount(labels.ravel(), weights=strong.ravel().astype(np.float64), minlength=n)
    ext_counts = np.bincount(labels.ravel(), weights=exterior.ravel().astype(np.float64), minlength=n)
    min_area = max(3, round(0.05 * s * s))
    min_strong = max(2, round(0.03 * s))
    min_ext = max(2, round(0.025 * s * s))
    keep = (strong_counts >= min_strong) & (stats[:, cv2.CC_STAT_AREA] >= min_area) & (ext_counts >= min_ext)
    keep[0] = False
    mask = keep[labels].astype(np.uint8)
    return mask, int(keep.sum())


def subtract_handwriting(
    blank: PageRender,
    aligned_filled_rgb: np.ndarray,
    exclusions: list[RectMm] | None = None,
) -> tuple[np.ndarray, SegmentationStats]:
    """Extract handwriting via ``filled - blank`` with dipole-fringe & JPEG noise suppression."""
    exclusions = exclusions or []
    s = blank.px_per_mm
    fl = cv2.cvtColor(aligned_filled_rgb, cv2.COLOR_RGB2Lab).astype(np.float32)
    d_l = blank.lab[:, :, 0] - fl[:, :, 0]  # >0: filled darker than blank (added ink)
    d_e = np.linalg.norm(fl - blank.lab, axis=2)

    fringe = cv2.dilate(blank.printed_mask, _ellipse(round(0.25 * s)))

    white_seeds = (blank.lab[:, :, 0] > 235.0) & (fringe == 0) & (d_l > 60.0)
    if int(white_seeds.sum()) < 25:
        white_seeds = (fringe == 0) & (d_l > 50.0)
    if int(white_seeds.sum()) < 10:
        empty = np.zeros(blank.gray.shape, dtype=np.uint8)
        return empty, SegmentationStats(mode="subtract_blank", excluded_regions=len(exclusions))

    seed_rgb = np.median(aligned_filled_rgb[white_seeds], axis=0)
    color_ok, chromatic = _chroma_projection_ok(aligned_filled_rgb, seed_rgb)

    # Sub-pixel hinting/registration differences produce a dark+bright dipole along printed edges.
    # Real pen ink never brightens the page (dL < -22 fraction ~ 0 on real strokes).
    brighter = (d_l < -22.0).astype(np.uint8)
    dipole = cv2.dilate(brighter, _ellipse(round(0.20 * s))) & fringe

    # Over saturated non-blue fills (e.g. orange-brown mower shield RGB~[185,82,5]) ballpoint ink
    # absorbs light toward black (RGB~[24,19,0], dL~+100) instead of adding blue chroma, so chroma
    # projection onto blue fails. Shifted dark printed edges always have a bright dipole partner
    # within a stroke width; real deposited ink never brightens nearby pixels.
    bright_near = cv2.dilate((d_l < -18.0).astype(np.uint8), _ellipse(round(0.30 * s))) > 0
    absorbed_ink = (
        chromatic & (d_l > 60.0) & (d_e > 50.0) & (fl[:, :, 0] < 85.0) & (~bright_near) & (dipole == 0)
    )
    ink_color_ok = color_ok | absorbed_ink

    strong = (
        (d_l > 35.0) & (d_e > 30.0) & ink_color_ok & (dipole == 0) & ((fringe == 0) | (d_l > 60.0))
    ).astype(np.uint8)
    weak = (
        ((d_l > 15.0) & (d_e > 17.0) & color_ok & (dipole == 0))
        | (absorbed_ink & (d_l > 30.0) & (d_e > 28.0))
    ).astype(np.uint8)

    if exclusions:
        strong = _apply_exclusions(strong, exclusions, s)
        weak = _apply_exclusions(weak, exclusions, s)

    mask, kept = _hysteresis_components(strong, weak, fringe == 0, s)
    px_area_mm2 = (25.4 / blank.dpi) ** 2
    ink_px = int(mask.sum())
    return mask, SegmentationStats(
        mode="subtract_blank",
        ink_rgb=(int(seed_rgb[0]), int(seed_rgb[1]), int(seed_rgb[2])),
        chromatic_ink=chromatic,
        ink_pixels=ink_px,
        ink_area_mm2=round(ink_px * px_area_mm2, 3),
        component_count=kept,
        excluded_regions=len(exclusions),
    )


def fallback_ink_color(
    filled: PageRender,
    exclusions: list[RectMm] | None = None,
    ink_hint: str = "auto",
) -> tuple[np.ndarray, SegmentationStats]:
    """Single-PDF fallback: HSV/Lab ink range + solid-fill rejection + user exclusions."""
    exclusions = exclusions or []
    s = filled.px_per_mm
    rgb = filled.rgb
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h_ch, s_ch, v_ch = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    # Estimate dominant ink hue from THIN dark structures only: morphological opening
    # removes thick colour illustration fills while preserving ballpoint strokes.
    sat_mask = (s_ch >= 45).astype(np.uint8)
    rad = max(2, round(1.0 * s))
    disk = _ellipse(rad)
    thick_fills = cv2.dilate(cv2.morphologyEx(sat_mask, cv2.MORPH_OPEN, disk), disk)
    thin_dark = (sat_mask > 0) & (thick_fills == 0) & (v_ch <= 225) & (filled.gray < 195)
    source_sel = thin_dark if int(thin_dark.sum()) >= 200 else ((s_ch >= 45) & (v_ch <= 225))
    hue_hist = np.bincount(h_ch[source_sel].ravel(), minlength=180).astype(np.float64)
    smooth_hist = np.convolve(
        np.concatenate([hue_hist[-8:], hue_hist, hue_hist[:8]]), np.ones(9), mode="same"
    )[8:-8]
    dom_hue = int(np.argmax(smooth_hist)) if smooth_hist.max() > 50 else 112

    if ink_hint == "blue":
        dom_hue = 112

    hue_near = np.minimum(np.abs(h_ch.astype(int) - dom_hue), 180 - np.abs(h_ch.astype(int) - dom_hue))
    dark_sat_pixels = rgb[source_sel & (hue_near <= 10)]
    if ink_hint == "black" or len(dark_sat_pixels) < 80:
        # Achromatic pen: adaptive local darkness on paper
        bg_est = cv2.morphologyEx(filled.gray, cv2.MORPH_CLOSE, _ellipse(round(3.0 * s)))
        local_dark = (bg_est.astype(np.int16) - filled.gray.astype(np.int16)) >= 32
        candidate = local_dark & (s_ch < 70) & (filled.gray < 190)
        seed_rgb = np.median(rgb[candidate], axis=0) if candidate.any() else np.array([30.0, 30.0, 34.0])
        chromatic = False
    else:
        seed_rgb = np.median(dark_sat_pixels, axis=0)
        color_ok, chromatic = _chroma_projection_ok(rgb, seed_rgb, min_ratio=0.30)
        hue_diff = np.minimum(np.abs(h_ch.astype(int) - dom_hue), 180 - np.abs(h_ch.astype(int) - dom_hue))
        hue_ok = hue_diff <= 14 if ink_hint != "blue" else ((h_ch >= 96) & (h_ch <= 132))
        candidate = color_ok & hue_ok & (s_ch >= 32) & (v_ch <= 235) & (rgb.min(axis=2) < 175)

    mask = candidate.astype(np.uint8)

    # Reject large solid colour fills (e.g. blue mower bar in fallback mode without blank):
    # thick interior (distance transform > 0.9 mm) + large area + high solidity.
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    drop = np.zeros(n, dtype=bool)
    for i in range(1, n):
        area_px = stats[i, cv2.CC_STAT_AREA]
        area_mm2 = area_px * (25.4 / filled.dpi) ** 2
        if area_mm2 < 12.0:
            continue
        x, y, w, h = stats[i, :4]
        comp = (labels[y : y + h, x : x + w] == i).astype(np.uint8)
        dist = cv2.distanceTransform(comp, cv2.DIST_L2, 5)
        max_thick_mm = float(2.0 * dist.max() / s)
        contours, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        hull_area = sum(cv2.contourArea(cv2.convexHull(c)) for c in contours if len(c) >= 3) + 1e-6
        solidity = float(cv2.contourArea(max(contours, key=cv2.contourArea)) / hull_area) if contours else 0.0
        if max_thick_mm >= 1.4 and solidity >= 0.35:
            drop[i] = True
    if drop.any():
        mask[drop[labels]] = 0

    mask = _apply_exclusions(mask, exclusions, s)
    # Speck cleanup
    _n2, lab2, st2, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    min_area = max(3, round(0.05 * s * s))
    keep = st2[:, cv2.CC_STAT_AREA] >= min_area
    keep[0] = False
    mask = keep[lab2].astype(np.uint8)

    ink_px = int(mask.sum())
    return mask, SegmentationStats(
        mode="ink_color_fallback",
        ink_rgb=(int(seed_rgb[0]), int(seed_rgb[1]), int(seed_rgb[2])),
        chromatic_ink=chromatic,
        ink_pixels=ink_px,
        ink_area_mm2=round(ink_px * (25.4 / filled.dpi) ** 2, 3),
        component_count=int(keep.sum()),
        excluded_regions=len(exclusions),
    )
