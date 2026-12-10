from __future__ import annotations

import fitz
import pytest

from backend.app.services.pdf_trace.vector import PT_TO_MM, InkColor, _flatten_cubic, extract_vector_paths


def test_vector_extracts_order_direction_and_excludes_black() -> None:
    doc = fitz.open()
    page = doc.new_page(width=200, height=300)
    shape = page.new_shape()
    shape.draw_line((20, 30), (40, 35))
    shape.finish(color=(0.1, 0.2, 0.6), width=1, closePath=False)
    shape.commit()
    shape = page.new_shape()
    shape.draw_bezier((100, 80), (110, 30), (130, 30), (140, 80))
    shape.finish(color=(0.1, 0.2, 0.6), width=1, closePath=False)
    shape.commit()
    shape = page.new_shape()
    shape.draw_line((0, 0), (100, 0))
    shape.finish(color=(0, 0, 0), width=1, closePath=False)
    shape.commit()
    paths = extract_vector_paths(page)
    assert len(paths) == 2
    assert paths[0][0] == pytest.approx((20 * PT_TO_MM, 30 * PT_TO_MM))
    assert paths[0][-1] == pytest.approx((40 * PT_TO_MM, 35 * PT_TO_MM))
    assert paths[1][0] == pytest.approx((100 * PT_TO_MM, 80 * PT_TO_MM))
    assert paths[1][-1] == pytest.approx((140 * PT_TO_MM, 80 * PT_TO_MM))
    assert len(paths[1]) > 2
    doc.close()


def test_manual_color_and_overshooting_cubic() -> None:
    assert InkColor().matches((0.1, 0.2, 0.6))
    assert not InkColor().matches((0, 0, 0))
    assert InkColor((255, 0, 0), 0.01).matches((1, 0, 0))
    path = _flatten_cubic(((0, 0), (10, 0), (10, 0), (1, 0)))
    assert max(x for x, _ in path) > 5


def test_raster_traces_centerline_without_outlining() -> None:
    import cv2
    import numpy as np

    from backend.app.services.pdf_trace.raster import color_mask, trace_centerlines

    image = np.full((100, 160, 3), 255, dtype=np.uint8)
    cv2.line(image, (20, 50), (140, 50), (30, 50, 150), 9)
    cv2.line(image, (20, 80), (140, 80), (0, 0, 0), 3)
    paths = trace_centerlines(color_mask(image), px_per_mm=10)
    assert len(paths) == 1
    assert all(abs(y - 5.05) <= 0.2 for _, y in paths[0])
    assert max(x for x, _ in paths[0]) - min(x for x, _ in paths[0]) > 10


def test_raster_trace_keeps_branches_and_isolated_points() -> None:
    import numpy as np

    from backend.app.services.pdf_trace.raster import trace_centerlines

    image = np.zeros((30, 30), dtype=bool)
    image[5:20, 15] = True
    image[12, 7:23] = True
    image[25, 25] = True
    paths = trace_centerlines(image, px_per_mm=10)
    assert len(paths) == 5
    assert sum(len(p) == 1 for p in paths) == 1
    assert all(
        abs(x - 1.55) < 0.11 or abs(y - 1.25) < 0.11 or (x, y) == (2.55, 2.55)
        for path in paths
        for x, y in path
    )


def test_trace_page_at_600_dpi_from_embedded_scan() -> None:
    import cv2
    import numpy as np

    from backend.app.services.pdf_trace.raster import trace_page

    img = np.full((240, 240, 3), 255, dtype=np.uint8)
    cv2.line(img, (30, 120), (210, 120), (30, 50, 150), 7)
    ok, png = cv2.imencode(".png", cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    assert ok
    doc = fitz.open()
    page = doc.new_page(width=72, height=72)
    page.insert_image(page.rect, stream=png.tobytes())
    paths = trace_page(page)
    assert len(paths) == 1
    assert all(abs(y - 12.7) < 0.3 for _, y in paths[0])
    assert max(x for x, _ in paths[0]) - min(x for x, _ in paths[0]) > 17
    doc.close()


@pytest.mark.xfail(strict=True, reason="MuPDF drawings do not expose moveto boundaries at shared endpoints")
def test_vector_separate_subpaths_sharing_an_endpoint_remain_separate() -> None:
    doc = fitz.open()
    page = doc.new_page(width=200, height=300)
    shape = page.new_shape()
    shape.draw_line((20, 30), (40, 35))
    shape.draw_line((40, 35), (60, 40))
    shape.finish(color=(0.1, 0.2, 0.6), width=1, closePath=False)
    shape.commit()
    assert len(extract_vector_paths(page)) == 2
    doc.close()
