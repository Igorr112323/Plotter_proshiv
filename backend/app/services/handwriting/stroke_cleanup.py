"""Conservative removal of tiny detached artifacts in normalized glyph coordinates."""

from __future__ import annotations

import itertools
import math

from backend.app.services.handwriting.pack_models import StrokePack

# These glyphs may contain legitimate detached dot/diacritic strokes.
_DOT_GLYPHS = frozenset("ёЁйЙ.,:;!?ijIJ")


def remove_micro_fragments(pack: StrokePack) -> int:
    """Remove short 1–2 point fragments without deleting the only body stroke.

    Keep all components of dot-bearing glyphs. Longer polylines are deliberately
    untouched: removing loops or retracing requires a graph/topology audit.
    """
    removed = 0
    for ch, allographs in pack.glyphs.items():
        if ch in _DOT_GLYPHS:
            continue
        for allo in allographs:

            def tiny(stroke: list[tuple[float, float]]) -> bool:
                return len(stroke) <= 2 and sum(math.dist(a, b) for a, b in itertools.pairwise(stroke)) < 0.08

            keep = [i for i, stroke in enumerate(allo.strokes) if not tiny(stroke)]
            if not keep:
                continue
            removed += len(allo.strokes) - len(keep)
            allo.strokes = [allo.strokes[i] for i in keep]
            old_closed = set(allo.closed_loops)
            allo.closed_loops = [j for j, i in enumerate(keep) if i in old_closed]
            post = [stroke for stroke in allo.post if not tiny(stroke)]
            removed += len(allo.post) - len(post)
            allo.post = post
            allo.bbox_x = None
    return removed
