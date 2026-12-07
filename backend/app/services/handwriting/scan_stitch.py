"""Reorder scan fragments without replacing the original ink geometry."""

from __future__ import annotations

import itertools
import math

from backend.app.services.handwriting.models import AnchorType
from backend.app.services.handwriting.pack_models import PackAllograph


def _direction(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    return (dx / length, dy / length) if length > 1e-9 else (1.0, 0.0)


def stitch_scan_allograph(allo: PackAllograph) -> PackAllograph:
    """Join only nearby, similarly directed endpoints; retain every source fragment.

    The longest left-to-right path becomes the primary body. Other fragments
    stay separate, never silently removed. Closed strokes retain their geometry.
    """
    paths = [list(st) for st in allo.strokes if len(st) >= 2]
    while len(paths) > 1:
        best: tuple[float, int, int, list, list] | None = None
        for i, first in enumerate(paths):
            for j, second in enumerate(paths):
                if i == j:
                    continue
                for rev_a in (False, True):
                    a = first[::-1] if rev_a else first
                    for rev_b in (False, True):
                        b = second[::-1] if rev_b else second
                        distance = math.dist(a[-1], b[0])
                        if distance > 0.10:
                            continue
                        ta, tb = _direction(a[-2], a[-1]), _direction(b[0], b[1])
                        cosine = ta[0] * tb[0] + ta[1] * tb[1]
                        if cosine < 0.0:
                            continue
                        score = cosine - 1.5 * distance
                        if best is None or score > best[0]:
                            best = score, i, j, a, b
        if best is None:
            break
        _, i, j, a, b = best
        merged = a + (b[1:] if math.dist(a[-1], b[0]) < 1e-6 else b)
        paths = [p for k, p in enumerate(paths) if k not in (i, j)] + [merged]
    if not paths:
        return allo

    def score(path: list[tuple[float, float]]) -> float:
        length = sum(math.dist(a, b) for a, b in itertools.pairwise(path))
        return length + max(0.0, path[-1][0] - path[0][0], path[0][0] - path[-1][0])

    main = max(paths, key=score)
    paths.remove(main)
    if main[-1][0] < main[0][0]:
        main.reverse()
    # Rotate a genuinely closed loop to a body-side point; do not fabricate
    # an internal diagonal by crossing it to reach a nominal anchor.
    if len(main) > 3 and math.dist(main[0], main[-1]) < 1e-5:
        ring = main[:-1]
        start = min(range(len(ring)), key=lambda i: (ring[i][0], abs(ring[i][1] + 0.5)))
        ring = ring[start:] + ring[:start]
        # Enter on the left and exit on the right without a synthetic line
        # through the oval. The remaining arc is drawn as a secondary path.
        end = max(range(1, len(ring)), key=lambda i: ring[i][0])
        main = ring[: end + 1]
        paths.append([*ring[end:], ring[0]])
    result = allo.model_copy(deep=True)
    result.strokes = [main, *paths]
    result.closed_loops = [i for i, path in enumerate(result.strokes) if math.dist(path[0], path[-1]) < 1e-5]
    result.entry, result.exit = main[0], main[-1]
    result.entry_tangent = _direction(main[0], main[1])
    result.exit_tangent = _direction(main[-2], main[-1])
    result.entry_type = AnchorType.BOTTOM if result.entry[1] > -0.45 else AnchorType.UPPER
    result.exit_type = AnchorType.BOTTOM if result.exit[1] > -0.45 else AnchorType.UPPER
    result.bbox_x = None
    return result
