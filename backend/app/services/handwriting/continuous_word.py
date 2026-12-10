"""Experimental checked connector for an already-generated word.

No glyph is replaced or retraced; a word is refused if an unobstructed
left-to-right connection cannot be found. Not wired into generation or printing.
"""

from __future__ import annotations

import math

from shapely.geometry import LineString, Point
from shapely.ops import unary_union

Coord = tuple[float, float]
MAX_CONNECTOR_MM = 1.5


class ContinuousWordError(ValueError):
    """The original strokes cannot be joined under the stated constraints."""

    def __init__(self, message: str, pair_index: int | None = None) -> None:
        super().__init__(message)
        self.pair_index = pair_index


def connect_word(strokes: list[list[Coord]], *, secondary: list[list[Coord]] | None = None) -> list[Coord]:
    """Connect original ordered paths if all joins are short, forward and collision-free.

    Coordinates are in mm, with Y increasing downwards. Endpoints are never
    relocated and original stroke direction and contents are retained. This
    deliberately rejects disconnected diacritics that cannot be visited safely.
    """
    if not strokes or any(len(path) < 2 for path in strokes):
        raise ContinuousWordError("Для каждого штриха нужны как минимум две точки")
    if any(not all(math.isfinite(v) for v in pt) for path in strokes for pt in path):
        raise ContinuousWordError("Координаты штриха должны быть конечными")
    if len(strokes) == 1:
        return list(strokes[0])
    if len(strokes) > 2000:
        raise ContinuousWordError("Слишком много штрихов в слове")
    obstacle = unary_union([LineString(path) for path in [*strokes, *(secondary or [])] if len(path) >= 2])
    result = list(strokes[0])
    connectors: list[LineString] = []
    for index, next_stroke in enumerate(strokes[1:], 1):
        a, b = result[-1], next_stroke[0]
        if b[0] < a[0] - 1e-9:
            raise ContinuousWordError("Следующий штрих требует движения справа налево", index - 1)
        if math.dist(a, b) > MAX_CONNECTOR_MM:
            raise ContinuousWordError("Расстояние между штрихами превышает 1,5 мм", index - 1)
        if math.dist(a, b) <= 1e-9:
            result.extend(next_stroke[1:])
            continue
        chosen = None
        for lift in (0.15, 0.08, 0.0):
            control = ((a[0] + b[0]) / 2, min(a[1], b[1]) - lift)
            curve = [
                (
                    (1 - t) ** 2 * a[0] + 2 * (1 - t) * t * control[0] + t**2 * b[0],
                    (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * control[1] + t**2 * b[1],
                )
                for t in (i / 16 for i in range(17))
            ]
            candidate = LineString(curve)
            if candidate.length > MAX_CONNECTOR_MM:
                continue
            intersections = candidate.intersection(obstacle)
            # A connector may touch its two endpoints, never other glyph geometry.
            permitted = Point(a).buffer(1e-7).union(Point(b).buffer(1e-7))
            if not intersections.difference(permitted).is_empty:
                continue
            if any(not candidate.intersection(other).difference(permitted).is_empty for other in connectors):
                continue
            chosen = (curve, candidate)
            break
        if chosen is None:
            raise ContinuousWordError("Не найден короткий соединитель без пересечения штрихов", index - 1)
        curve, candidate = chosen
        connectors.append(candidate)
        result.extend(curve[1:])
        result.extend(next_stroke[1:])
    return result
