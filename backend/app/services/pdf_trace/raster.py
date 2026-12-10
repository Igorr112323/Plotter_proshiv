"""Experimental centreline extraction from RGB scans, never contour tracing.

A scan does not encode the author's stroke order, direction, or number of pen lifts.
These estimates cannot guarantee an exact reconstruction; inspect before use.
"""

from __future__ import annotations

import cv2
import fitz
import numpy as np
from scipy.spatial import cKDTree
from skimage.morphology import skeletonize

from backend.app.services.pdf_analyzer.geometry import rdp_simplify
from backend.app.services.pdf_trace.vector import InkColor, Point

DPI = 600
PX_PER_MM = DPI / 25.4
MAX_PIXELS = 80_000_000
MAX_SKELETON_PIXELS = 500_000
MAX_PATHS = 20_000
DEFAULT_INK = InkColor()


def color_mask(rgb: np.ndarray, color: InkColor = DEFAULT_INK) -> np.ndarray:
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("Ожидается RGB-изображение с восьмибитными каналами")
    if color.rgb is None:
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        return (hsv[:, :, 0] >= 100) & (hsv[:, :, 0] <= 125) & (hsv[:, :, 1] > 51) & (hsv[:, :, 2] < 204)
    # Work a channel at a time to avoid a full-page float RGB temporary.
    distance = np.zeros(rgb.shape[:2], dtype=np.float32)
    for i, channel in enumerate(color.rgb):
        component = rgb[:, :, i].astype(np.float32) / 255 - channel / 255
        distance += component * component
    return distance <= color.tolerance**2


def _nearest_neighbor(paths: list[list[Point]]) -> list[list[Point]]:
    if not paths:
        return []
    if len(paths) > MAX_PATHS:
        raise ValueError("Слишком много отдельных ветвей для трассировки")
    points = np.asarray([point for path in paths for point in (path[0], path[-1])], dtype=np.float64)
    tree = cKDTree(points)
    unused = set(range(len(paths)))
    result: list[list[Point]] = []
    current = (0.0, 0.0)
    while unused:
        k = min(8, len(points))
        while True:
            _, ids = tree.query(current, k=k)
            choices = np.atleast_1d(ids).tolist()
            hit = next((int(index) for index in choices if int(index) // 2 in unused), None)
            if hit is not None:
                break
            k = min(k * 2, len(points))
        index = hit // 2
        unused.remove(index)
        path = paths[index][::-1] if hit % 2 else paths[index]
        result.append(path)
        current = path[-1]
    return result


def trace_centerlines(mask: np.ndarray, px_per_mm: float = PX_PER_MM) -> list[list[Point]]:
    """Trace skeleton edges once, retaining every branch and isolated pixel."""
    if mask.ndim != 2 or px_per_mm <= 0:
        raise ValueError("Некорректная маска или разрешение")
    skeleton = skeletonize(mask.astype(bool))
    coordinates = np.argwhere(skeleton)
    if len(coordinates) > MAX_SKELETON_PIXELS:
        raise ValueError("Слишком много пикселей чернил; уточните цвет или выберите меньшую область")
    pixels = {(int(y), int(x)) for y, x in coordinates}

    def neighbors(p: tuple[int, int]) -> list[tuple[int, int]]:
        y, x = p
        result = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if not (dx or dy) or (y + dy, x + dx) not in pixels:
                    continue
                # Avoid diagonal shortcuts where the orthogonal connection exists.
                if dx and dy and ((y, x + dx) in pixels or (y + dy, x) in pixels):
                    continue
                result.append((y + dy, x + dx))
        return result

    adjacency = {p: neighbors(p) for p in pixels}
    visited: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    paths: list[list[tuple[int, int]]] = []

    def edge(a: tuple[int, int], b: tuple[int, int]) -> tuple[tuple[int, int], tuple[int, int]]:
        return (a, b) if a < b else (b, a)

    def walk(start: tuple[int, int], following: tuple[int, int]) -> list[tuple[int, int]]:
        path = [start, following]
        visited.add(edge(start, following))
        previous, current = start, following
        while len(adjacency[current]) == 2:
            nxt = next(n for n in adjacency[current] if n != previous)
            if edge(current, nxt) in visited:
                break
            path.append(nxt)
            visited.add(edge(current, nxt))
            previous, current = current, nxt
        return path

    for node in sorted(pixels):
        if len(adjacency[node]) == 0:
            paths.append([node])
        elif len(adjacency[node]) != 2:
            for other in adjacency[node]:
                if edge(node, other) not in visited:
                    paths.append(walk(node, other))
    for node in sorted(pixels):
        for other in adjacency[node]:
            if edge(node, other) not in visited:
                paths.append(walk(node, other))
    result: list[list[Point]] = []
    for path in paths:
        points = [((x + 0.5) / px_per_mm, (y + 0.5) / px_per_mm) for y, x in path]
        result.append(rdp_simplify(points, 0.1))
    return _nearest_neighbor(result)


def trace_page(page: fitz.Page, color: InkColor = DEFAULT_INK) -> list[list[Point]]:
    if page.rotation:
        raise ValueError("Поворот страницы PDF пока не поддерживается")
    if page.rect.width * page.rect.height * (DPI / 72) ** 2 > MAX_PIXELS:
        raise ValueError("Страница слишком велика для обработки при 600 DPI")
    pix = page.get_pixmap(matrix=fitz.Matrix(DPI / 72, DPI / 72), colorspace=fitz.csRGB, alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return trace_centerlines(color_mask(rgb, color))
