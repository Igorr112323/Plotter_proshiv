"""Document-wide estimate of blue ballpoint ink from a filled PDF page."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from skimage.morphology import skeletonize

from backend.app.services.pdf_analyzer.render import render_page_rgb


@dataclass(frozen=True)
class PdfInkStyle:
    ink_color: str = "#2A469F"
    pen_width_mm: float = 0.21
    ink_opacity: float = 0.88
    calibrated: bool = False


def extract_pdf_ink_style(pdf_path: str | Path, *, page_index: int = 0, dpi: int = 324) -> PdfInkStyle:
    """Estimate pen ink from blue components; return safe defaults if evidence is insufficient.

    Large coloured diagram regions are excluded by connected-component size.  The median of
    interior skeleton pixels estimates stroke-centre colour. Red-channel absorption
    summed over the ink mask divided by skeleton length gives black-equivalent width.
    This is an estimate, not a guarantee for coloured scans.
    """
    fallback = PdfInkStyle()
    try:
        page = render_page_rgb(Path(pdf_path), page_index, dpi)
    except (OSError, RuntimeError, ValueError, IndexError):
        return fallback
    rgb = page.rgb
    red, green, blue = (rgb[:, :, i].astype(np.int16) for i in range(3))
    candidate = (
        (blue - red > 25)
        & (blue - green > 12)
        & ((blue - green) * 10 > (blue - red) * 6)
        & (red < 215)
        & (blue > 65)
    ).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(candidate, 8)
    if n <= 1:
        return fallback
    area = stats[:, cv2.CC_STAT_AREA]
    w = stats[:, cv2.CC_STAT_WIDTH]
    h = stats[:, cv2.CC_STAT_HEIGHT]
    scale = page.px_per_mm
    # Avoid large illustrations while retaining isolated dots, ascenders and handwriting words.
    keep = (area >= 4) & (area <= int(31 * scale * scale)) & (h <= 8 * scale) & (w <= 19 * scale)
    keep[0] = False
    mask = keep[labels]
    if np.count_nonzero(mask) < 500:
        return fallback
    skeleton = skeletonize(mask)
    length = int(np.count_nonzero(skeleton))
    if length < max(200, round(160 * scale)):
        return fallback
    dist = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
    center = rgb[skeleton & (dist >= 1.3)]
    if len(center) < 100:
        return fallback
    color = np.median(center, axis=0).astype(int)
    # Red-channel ink mass in black-equivalent pixel units, not binary area.
    # Keep the same connected-component mask used to construct the skeleton so
    # nearby black print or coloured graphics do not inflate the estimate.
    ink_mass = float(np.sum((255.0 - red[mask]) / 255.0, dtype=np.float64))
    width_mm = ink_mass / length / scale
    # Broad blue graphics on a blank form are not pen strokes.
    if not np.isfinite(width_mm) or width_mm <= 0 or width_mm > 0.55:
        return fallback
    return PdfInkStyle(
        ink_color=f"#{color[0]:02X}{color[1]:02X}{color[2]:02X}",
        pen_width_mm=round(float(np.clip(width_mm, 0.17, 0.26)), 3),
        ink_opacity=0.88,
        calibrated=True,
    )
