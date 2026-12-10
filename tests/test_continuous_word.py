from __future__ import annotations

import pytest
from shapely.geometry import LineString, Point

from backend.app.services.handwriting.continuous_word import ContinuousWordError, connect_word


def test_connector_is_forward_short_and_does_not_cross_body() -> None:
    strokes = [[(0, 1), (0.5, 0)], [(1, 0), (1.5, 1)], [(2, 1), (2.5, 0)]]
    joined = connect_word(strokes)
    assert joined[:2] == strokes[0]
    assert joined[-1] == strokes[-1][-1]
    first_connector = LineString(joined[1:18])
    assert first_connector.length < 1.5
    for glyph in strokes:
        intersection = first_connector.intersection(LineString(glyph))
        permitted = Point((0.5, 0)).buffer(1e-7).union(Point((1, 0)).buffer(1e-7))
        assert intersection.difference(permitted).is_empty


def test_invalid_connectors_are_rejected_not_replaced() -> None:
    with pytest.raises(ContinuousWordError, match="1,5"):
        connect_word([[(0, 0), (0.5, 0)], [(2.1, 0), (2.5, 0)]])
    with pytest.raises(ContinuousWordError, match="справа налево"):
        connect_word([[(0, 0), (1, 0)], [(0, 1), (1, 1)]])
    # A vertical barrier intersects every candidate curve.
    with pytest.raises(ContinuousWordError, match="пересечения"):
        connect_word([[(0, 0), (0.5, 0)], [(1, 0), (1, 1)], [(0.75, -1), (0.75, 1)]])
