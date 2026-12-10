"""Extract stroked PDF paths in document order, without handwriting regeneration.

A coloured graphic is not necessarily handwriting. The caller must review results.
Only explicit stroked vector paths are supported; text, fill outlines, images, clipping
and transparency can affect the rendered result and cannot be reconstructed here.
MuPDF's drawing abstraction also loses explicit moveto boundaries, so adjacent
subpaths with identical endpoints can be merged. Do not use this prototype to print.
"""

from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass

import fitz

Point = tuple[float, float]
PT_TO_MM = 25.4 / 72


@dataclass(frozen=True)
class InkColor:
    rgb: tuple[int, int, int] | None = None
    tolerance: float = 0.2

    def __post_init__(self) -> None:
        if not math.isfinite(self.tolerance) or not 0 <= self.tolerance <= math.sqrt(3):
            raise ValueError("Некорректный допуск цвета")
        if self.rgb is not None and (len(self.rgb) != 3 or any(not 0 <= v <= 255 for v in self.rgb)):
            raise ValueError("Некорректный цвет чернил")

    def matches(self, rgb: tuple[float, ...] | None) -> bool:
        if rgb is None or len(rgb) != 3 or any(not math.isfinite(v) or v < 0 or v > 1 for v in rgb):
            return False
        if self.rgb is not None:
            return math.dist(rgb, tuple(v / 255 for v in self.rgb)) <= self.tolerance
        hue, sat, value = colorsys.rgb_to_hsv(*rgb)
        return 200 <= hue * 360 <= 250 and sat > 0.2 and value < 0.8


def _flatness(points: tuple[Point, Point, Point, Point]) -> float:
    a, b, c, d = points
    vx, vy = d[0] - a[0], d[1] - a[1]
    length = math.hypot(vx, vy)
    if length < 1e-12:
        return max(math.dist(a, b), math.dist(a, c))

    def distance(p: Point) -> float:
        t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / (length * length)))
        return math.dist(p, (a[0] + t * vx, a[1] + t * vy))

    return max(distance(b), distance(c))


def _flatten_cubic(points: tuple[Point, Point, Point, Point], tolerance: float = 0.05) -> list[Point]:
    """Adaptive de Casteljau; all points in mm, endpoints retained."""
    result = [points[0]]
    stack = [(points, 0)]
    while stack:
        (a, b, c, d), depth = stack.pop()
        if _flatness((a, b, c, d)) <= tolerance:
            result.append(d)
            continue
        if depth >= 24:
            raise ValueError("Кривая PDF слишком сложна для точной трассировки")
        mid = lambda p, q: ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)  # noqa: E731
        ab, bc, cd = mid(a, b), mid(b, c), mid(c, d)
        abc, bcd = mid(ab, bc), mid(bc, cd)
        center = mid(abc, bcd)
        stack.append(((center, bcd, cd, d), depth + 1))
        stack.append(((a, ab, abc, center), depth + 1))
    return result


def _xy(p: fitz.Point) -> Point:
    return (p.x * PT_TO_MM, p.y * PT_TO_MM)


def extract_vector_paths(page: fitz.Page, color: InkColor = InkColor()) -> list[list[Point]]:
    """Extract connected stroked paths in order, retaining direction where available.

    Identical endpoints may conceal an explicit moveto; this function cannot
    guarantee the number of source subpaths. It must not be used for printing.
    Unsupported path items are rejected, never silently skipped.
    """
    if page.rotation:
        raise ValueError("Поворот страницы PDF пока не поддерживается")
    result: list[list[Point]] = []
    for drawing in page.get_drawings():
        if "s" not in drawing["type"] or not color.matches(drawing.get("color")):
            continue
        path: list[Point] = []
        operation_paths: list[list[Point]] = []

        def append_segment(segment: list[Point], target: list[list[Point]] = operation_paths) -> None:
            nonlocal path
            if path and math.dist(path[-1], segment[0]) > 1e-5:
                target.append(path)
                path = []
            path.extend(segment[1:] if path else segment)

        for item in drawing["items"]:
            if item[0] == "l":
                append_segment([_xy(item[1]), _xy(item[2])])
            elif item[0] == "c":
                append_segment(_flatten_cubic(tuple(_xy(p) for p in item[1:5])))  # type: ignore[arg-type]
            elif item[0] == "re":
                r = item[1]
                # Orientation reflects the PDF rectangle direction as returned by MuPDF.
                corners = [_xy(r.tl), _xy(r.tr), _xy(r.br), _xy(r.bl)]
                if item[2] < 0:
                    corners = [corners[0], corners[3], corners[2], corners[1]]
                append_segment([*corners, corners[0]])
            elif item[0] == "qu":
                q = item[1]
                corners = [_xy(q.ul), _xy(q.ur), _xy(q.lr), _xy(q.ll)]
                append_segment([*corners, corners[0]])
            else:
                raise ValueError(f"Неподдерживаемый векторный элемент PDF: {item[0]}")
        if path:
            operation_paths.append(path)
        if drawing.get("closePath") and operation_paths:
            last = operation_paths[-1]
            if math.dist(last[0], last[-1]) > 1e-5:
                last.append(last[0])
        result.extend(operation_paths)
    return result
