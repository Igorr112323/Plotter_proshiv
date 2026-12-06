"""Physically scaled, coverage-based rasterization of pen paths for audit images.

All paths are unioned into a single coverage mask before opacity is applied.  Rendering
in tiles limits memory usage on full A4 scans while retaining sub-pixel pen widths.
"""

from __future__ import annotations

import cv2
import numpy as np


def draw_physical_ink(
    image: np.ndarray,
    strokes: list[list[tuple[float, float]]],
    *,
    px_per_mm: float,
    ox_px: float = 0.0,
    oy_px: float = 0.0,
    color: tuple[int, int, int] = (159, 70, 42),
    width_mm: float = 0.21,
    opacity: float = 0.88,
    supersample: int = 12,
    tile_size: int = 256,
) -> None:
    """Composite BGR strokes in-place using supersampled diameter, not an integer radius."""
    if px_per_mm <= 0 or width_mm <= 0 or supersample < 2:
        raise ValueError("Positive scale and width and supersample >= 2 are required")
    height, width = image.shape[:2]
    # OpenCV's integer line raster covers approximately thickness + one sample.
    thickness = max(1, round(width_mm * px_per_mm * supersample) - 1)
    pad = max(2, int(np.ceil(width_mm * px_per_mm / 2)) + 2)
    paths = []
    tiles: dict[tuple[int, int], list[int]] = {}
    for stroke in strokes:
        if len(stroke) < 2:
            continue
        pts = np.asarray(stroke, dtype=np.float64) * px_per_mm + (ox_px, oy_px)
        if not np.isfinite(pts).all():
            continue
        x0 = max(0, int(np.floor(pts[:, 0].min())) - pad)
        x1 = min(width - 1, int(np.ceil(pts[:, 0].max())) + pad)
        y0 = max(0, int(np.floor(pts[:, 1].min())) - pad)
        y1 = min(height - 1, int(np.ceil(pts[:, 1].max())) + pad)
        if x0 > x1 or y0 > y1:
            continue
        index = len(paths)
        paths.append(pts)
        for ty in range(y0 // tile_size, y1 // tile_size + 1):
            for tx in range(x0 // tile_size, x1 // tile_size + 1):
                tiles.setdefault((tx, ty), []).append(index)
    ink = np.asarray(color, dtype=np.float32)
    for (tx, ty), indices in tiles.items():
        x0, y0 = tx * tile_size, ty * tile_size
        tw, th = min(tile_size, width - x0), min(tile_size, height - y0)
        mask = np.zeros(((th + 2 * pad) * supersample, (tw + 2 * pad) * supersample), np.uint8)
        for index in indices:
            points = np.rint((paths[index] - (x0 - pad, y0 - pad)) * supersample).astype(np.int32)
            cv2.polylines(mask, [points], False, 255, thickness, cv2.LINE_8)
        coverage = cv2.resize(mask, (tw + 2 * pad, th + 2 * pad), interpolation=cv2.INTER_AREA)
        alpha = coverage[pad : pad + th, pad : pad + tw].astype(np.float32) * (opacity / 255.0)
        region = image[y0 : y0 + th, x0 : x0 + tw]
        region[:] = np.rint(
            region.astype(np.float32) * (1 - alpha[..., None]) + ink * alpha[..., None]
        ).astype(np.uint8)
