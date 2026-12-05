from __future__ import annotations

from pathlib import Path

import cv2
import fitz
import numpy as np
import pytest

from backend.app.services.pdf_analyzer import AnalysisOptions, RectMm, analyze_documents
from backend.app.services.pdf_analyzer.centerline import trace_binary_centerlines
from backend.app.services.pdf_analyzer.geometry import (
    SegmentMm,
    cluster_parallel_segments,
    polyline_length_mm,
    rdp_simplify,
)
from backend.app.services.pdf_analyzer.models import DocumentAnalysis
from backend.app.services.pdf_analyzer.registration import align_filled_to_blank
from backend.app.services.pdf_analyzer.render import render_page_rgb
from backend.app.services.pdf_analyzer.store import AnalysisStore

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_BLANK = REPO_ROOT / "samples" / "blank.pdf"
REAL_FILLED = REPO_ROOT / "samples" / "filled.pdf"

pytestmark = pytest.mark.skipif(
    not (REAL_BLANK.is_file() and REAL_FILLED.is_file()),
    reason="Real KRN-2.1 sample PDFs are not present",
)


@pytest.fixture(scope="module")
def analysis_store(tmp_path_factory: pytest.TempPathFactory) -> AnalysisStore:
    return AnalysisStore(tmp_path_factory.mktemp("analysis-store"))


@pytest.fixture(scope="module")
def real_pair(analysis_store: AnalysisStore) -> DocumentAnalysis:
    return analyze_documents(REAL_BLANK, REAL_FILLED, store=analysis_store)


def _mask_pixels_in_mm(
    analysis: DocumentAnalysis,
    store: AnalysisStore,
    box: tuple[float, float, float, float],
) -> int:
    page = analysis.pages[0]
    mask_path = store.get_artifact_path(analysis.analysis_id, "mask", 0)
    assert mask_path is not None
    rgba = cv2.imread(str(mask_path), cv2.IMREAD_UNCHANGED)
    s = page.dpi / 25.4
    x0, y0, x1, y1 = (round(v * s) for v in box)
    return int(np.count_nonzero(rgba[y0:y1, x0:x1, 3]))


def test_real_pair_layout_lines_and_dominant_step(real_pair: DocumentAnalysis) -> None:
    page = real_pair.pages[0]
    assert real_pair.mode == "subtract_blank"
    assert page.width_mm == pytest.approx(210.0, abs=0.05)
    assert page.height_mm == pytest.approx(297.0, abs=0.05)
    assert len(page.lines) == 11  # 3 top + 8 "Процесс работы"; table borders excluded
    assert page.dominant_line_step_mm == pytest.approx(5.70, abs=0.05)

    first = page.lines[0]
    assert first.label_prefix == "Назначение"
    # Writing starts AFTER printed bold label "Назначение"
    assert first.x0_mm == pytest.approx(56.2, abs=1.0)
    process_lines = [ln for ln in page.lines if ln.section_id == page.lines[3].section_id]
    assert len(process_lines) == 8
    assert page.lines[3].label_prefix == "Процесс работы"
    assert page.lines[3].x0_mm == pytest.approx(65.3, abs=1.0)
    assert all("underscore" in ln.sources for ln in page.lines)


def test_real_pair_regulirovki_table_and_virtual_grid(real_pair: DocumentAnalysis) -> None:
    page = real_pair.pages[0]
    assert len(page.tables) == 1
    table = page.tables[0]
    assert table.title == "Регулировки"
    assert (table.rows, table.cols) == (2, 2)
    x0, y0, x1, y1 = table.bbox_mm
    assert x0 == pytest.approx(32.1, abs=0.3)
    assert x1 == pytest.approx(199.4, abs=0.3)
    assert y0 == pytest.approx(221.7, abs=0.3)
    assert y1 == pytest.approx(273.3, abs=0.3)

    headers = sorted((c.header_text for c in table.cells if c.is_header), key=lambda s: s or "")
    assert headers == ["Как регулируется", "Что регулируется"]
    body = [c for c in table.cells if not c.is_header]
    assert len(body) == 2
    assert all(len(c.virtual_lines) >= 6 for c in body)
    # Central divider near x = 115 mm
    assert body[0].bbox_mm[2] == pytest.approx(115.0, abs=0.3)
    assert body[1].bbox_mm[0] == pytest.approx(115.0, abs=0.3)


def test_real_pair_fast_registration_and_ink_profile(real_pair: DocumentAnalysis) -> None:
    reg = real_pair.pages[0].registration
    assert reg is not None
    assert reg.method == "identity"
    assert reg.applied is False
    assert reg.elapsed_ms < 250  # fast check skips heavy ECC on digital PDFs
    assert reg.correlation_before > 0.70

    seg = real_pair.pages[0].segmentation
    assert seg.ink_rgb is not None
    assert seg.chromatic_ink is True
    for got, expected in zip(seg.ink_rgb, (78, 100, 175), strict=True):
        assert got == pytest.approx(expected, abs=6)


def test_real_pair_blue_mower_and_printed_ghosts_excluded(
    real_pair: DocumentAnalysis, analysis_store: AnalysisStore
) -> None:
    # Blue wheel cap (no handwriting there at all)
    assert _mask_pixels_in_mm(real_pair, analysis_store, (66.0, 100.0, 75.0, 107.0)) == 0
    # Blue cutter bar section between callouts 2 and 3 (x=106..118, y=116..124)
    assert _mask_pixels_in_mm(real_pair, analysis_store, (106.0, 116.0, 118.0, 124.0)) == 0
    # Printed headings must not leave subpixel-hinting ghosts
    assert _mask_pixels_in_mm(real_pair, analysis_store, (99.0, 48.0, 129.0, 54.5)) == 0
    assert _mask_pixels_in_mm(real_pair, analysis_store, (116.0, 150.5, 143.0, 156.5)) == 0
    # Real handwriting IS retained
    assert _mask_pixels_in_mm(real_pair, analysis_store, (60.0, 25.5, 180.0, 32.5)) > 4000
    assert _mask_pixels_in_mm(real_pair, analysis_store, (117.0, 228.0, 196.0, 269.0)) > 15000


def test_real_pair_four_block_types_and_baseline_float(real_pair: DocumentAnalysis) -> None:
    page = real_pair.pages[0]
    by_kind: dict[str, list] = {}
    for b in page.blocks:
        by_kind.setdefault(b.kind, []).append(b)

    assert len(by_kind["lined_text"]) == 10  # 8th "Процесс работы" line is empty
    assert len(by_kind["table_text"]) == 2
    assert len(by_kind["short_label"]) == 12  # 6 on mower + 6 in legend
    assert len(by_kind["callout_drawing"]) == 3  # leaders 2, 3, 4 (1 is printed)

    left_cell = next(b for b in by_kind["table_text"] if b.bbox_mm[0] < 60)
    right_cell = next(b for b in by_kind["table_text"] if b.bbox_mm[0] > 100)
    assert len(left_cell.lines) == 4
    assert len(right_cell.lines) == 8

    floats = [b.float_above_baseline_mm for b in by_kind["lined_text"]]
    assert all(f is not None and 0.6 <= f <= 1.8 for f in floats)
    assert real_pair.summary.mean_float_above_baseline_mm == pytest.approx(1.14, abs=0.15)

    for callout in by_kind["callout_drawing"]:
        assert len(callout.strokes_mm) >= 1
        longest = max(callout.strokes_mm, key=polyline_length_mm)
        assert polyline_length_mm(longest) >= 8.0
        for x, y in longest:
            assert 0 <= x <= page.width_mm
            assert 0 <= y <= page.height_mm


def test_callouts_3_and_4_reach_tips_across_color_boundaries(real_pair: DocumentAnalysis) -> None:
    """Leader 3 crosses white->orange-brown shield (ink turns near-black); leader 4 ends on blue bar.

    Regression: chroma projection onto blue ink used to truncate leader 3 at the shield border
    (~x=128.5 mm) because black ink over orange absorbs all channels instead of adding blue chroma.
    """
    callouts = [b for b in real_pair.pages[0].blocks if b.kind == "callout_drawing"]
    leader3 = next(b for b in callouts if b.bbox_mm[0] < 125 and b.bbox_mm[1] > 135)
    leader4 = next(b for b in callouts if b.bbox_mm[0] > 150)

    # Leader 3 must be ONE unbroken polyline reaching the tip inside the brown shield (~135.1, 138.0)
    assert len(leader3.strokes_mm) == 1
    poly3 = leader3.strokes_mm[0]
    ends3 = [poly3[0], poly3[-1]]
    assert any(x < 119.0 and y > 145.0 for x, y in ends3)
    tip3 = next((x, y) for x, y in ends3 if x > 130.0)
    assert tip3[0] == pytest.approx(135.1, abs=0.35)
    assert tip3[1] == pytest.approx(138.0, abs=0.35)
    assert polyline_length_mm(poly3) >= 18.5

    # Leader 4 must reach its tip inside the blue cutter bar (~158.4, 139.6)
    assert len(leader4.strokes_mm) == 1
    poly4 = leader4.strokes_mm[0]
    tip4 = min(poly4, key=lambda p: p[0])
    assert tip4[0] == pytest.approx(158.43, abs=0.35)
    assert tip4[1] == pytest.approx(139.64, abs=0.35)

    # No parasitic dipole/orange-shield fragments anywhere inside the shield interior
    assert real_pair.summary.vectorized_polylines == 3


def test_clean_blank_mode_has_layout_without_blocks(analysis_store: AnalysisStore) -> None:
    result = analyze_documents(REAL_BLANK, None, store=analysis_store)
    assert result.mode == "clean_blank"
    assert len(result.pages[0].lines) == 11
    assert len(result.pages[0].tables) == 1
    assert result.summary.total_blocks == 0
    assert result.pages[0].segmentation.ink_pixels == 0


def test_fallback_single_pdf_mode_and_exclusion_rect(analysis_store: AnalysisStore) -> None:
    fallback = analyze_documents(None, REAL_FILLED, store=analysis_store)
    page = fallback.pages[0]
    assert fallback.mode == "ink_color_fallback"
    assert page.segmentation.ink_rgb is not None
    assert page.segmentation.ink_rgb[2] > page.segmentation.ink_rgb[0] + 40  # blue ink auto-detected
    assert len(page.lines) >= 11  # raster-only line detection
    assert len(page.tables) == 1  # raster-only table detection
    assert fallback.summary.lined_text >= 9
    assert fallback.summary.table_text == 2

    # User exclusion rectangle over the illustration removes any residual blue parts
    excluded = analyze_documents(
        None,
        REAL_FILLED,
        options=AnalysisOptions(exclusions=[RectMm(x0=55, y0=57, x1=180, y1=147)]),
        store=analysis_store,
    )
    assert _mask_pixels_in_mm(excluded, analysis_store, (65.0, 95.0, 80.0, 112.0)) == 0
    assert excluded.summary.table_text == 2  # table below illustration untouched


def test_shifted_rotated_scan_registration_and_subtraction(
    analysis_store: AnalysisStore, tmp_path: Path
) -> None:
    blank_render = render_page_rgb(REAL_BLANK, 0, 200)
    filled_render = render_page_rgb(REAL_FILLED, 0, 200)
    h, w = filled_render.gray.shape
    s = 200.0 / 25.4
    cx, cy = w / 2.0, h / 2.0
    theta = np.radians(1.4)
    scale = 1.004
    rot = scale * np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
    trans = np.array([cx, cy]) - rot @ np.array([cx, cy]) + np.array([2.3 * s, -1.7 * s])
    h_b2f = np.vstack([np.hstack([rot, trans[:, None]]), [0.0, 0.0, 1.0]])

    warped_rgb = cv2.warpPerspective(
        filled_render.rgb, h_b2f, (w, h), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255)
    )
    aligned, reg = align_filled_to_blank(blank_render, warped_rgb)
    assert reg.method in ("orb_ecc_affine", "orb_affine", "orb_ecc_homography")
    assert reg.dx_mm == pytest.approx(-2.25, abs=0.15)
    assert reg.dy_mm == pytest.approx(1.75, abs=0.15)
    assert reg.rotation_deg == pytest.approx(-1.4, abs=0.05)
    assert reg.scale_x == pytest.approx(1 / scale, abs=0.002)
    assert reg.correlation_after > reg.correlation_before + 0.35
    del aligned

    # End-to-end on a warped raster PDF saved to disk
    ok, jpg = cv2.imencode(
        ".jpg", cv2.cvtColor(warped_rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92]
    )
    assert ok
    warped_pdf = tmp_path / "warped_scan.pdf"
    with fitz.open() as out:
        pg = out.new_page(width=595.32, height=841.92)
        pg.insert_image(pg.rect, stream=jpg.tobytes())
        out.save(warped_pdf)

    result = analyze_documents(REAL_BLANK, warped_pdf, store=analysis_store)
    assert result.summary.lined_text == 10
    assert result.summary.table_text == 2
    assert result.summary.short_label >= 11
    assert result.summary.callout_drawing == 3
    assert _mask_pixels_in_mm(result, analysis_store, (106.0, 116.0, 118.0, 124.0)) == 0


def test_multipage_pdf_analysis(analysis_store: AnalysisStore, tmp_path: Path) -> None:
    blank2 = tmp_path / "blank2.pdf"
    filled2 = tmp_path / "filled2.pdf"
    with fitz.open(REAL_BLANK) as src, fitz.open() as dst:
        dst.insert_pdf(src)
        dst.insert_pdf(src)
        dst.save(blank2)
    with fitz.open(REAL_FILLED) as src, fitz.open() as dst:
        dst.insert_pdf(src)
        dst.insert_pdf(src)
        dst.save(filled2)

    result = analyze_documents(blank2, filled2, store=analysis_store)
    assert result.summary.page_count == 2
    assert result.summary.writing_lines == 22
    assert result.summary.lined_text == 20
    assert result.summary.table_text == 4


def test_geometry_and_centerline_helpers() -> None:
    noisy: list[tuple[float, float]] = [(x, 0.0) for x in range(11)]
    assert rdp_simplify(noisy, 0.05) == [(0, 0.0), (10, 0.0)]

    merged = cluster_parallel_segments(
        [
            SegmentMm(32.2, 115.0, 221.64, "vector"),
            SegmentMm(115.1, 199.3, 221.64, "vector"),
            SegmentMm(32.2, 115.0, 221.81, "vector"),
            SegmentMm(32.0, 199.5, 221.70, "raster"),
        ],
        pos_tol_mm=0.45,
    )
    assert len(merged) == 1
    assert merged[0].source == "hybrid"
    assert merged[0].start == pytest.approx(32.0)
    assert merged[0].end == pytest.approx(199.5)

    # L-shaped thick stroke -> single simplified polyline with ~3 corners
    img = np.zeros((120, 160), dtype=np.uint8)
    cv2.line(img, (10, 100), (60, 100), 255, thickness=5)
    cv2.line(img, (60, 100), (140, 20), 255, thickness=5)
    polys = trace_binary_centerlines(img, origin_mm=(10.0, 20.0), px_per_mm=8.0, epsilon_mm=0.1)
    assert len(polys) == 1
    assert polyline_length_mm(polys[0]) == pytest.approx((50 + np.hypot(80, 80)) / 8.0, rel=0.08)
