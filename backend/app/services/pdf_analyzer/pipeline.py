"""End-to-end Stage 2 analysis pipeline: layout, registration, segmentation, blocks."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import cv2
import fitz
import numpy as np

from backend.app.services.pdf_analyzer.blocks import classify_handwriting_blocks
from backend.app.services.pdf_analyzer.lines import detect_writing_lines
from backend.app.services.pdf_analyzer.models import (
    AnalysisMode,
    AnalysisOptions,
    AnalysisSummary,
    DocumentAnalysis,
    PageAnalysis,
    RegistrationResult,
    SegmentationStats,
)
from backend.app.services.pdf_analyzer.registration import align_filled_to_blank
from backend.app.services.pdf_analyzer.render import (
    PageRender,
    extract_printed_spans,
    render_page_rgb,
)
from backend.app.services.pdf_analyzer.segmentation import fallback_ink_color, subtract_handwriting
from backend.app.services.pdf_analyzer.store import AnalysisStore, get_analysis_store
from backend.app.services.pdf_analyzer.tables import detect_tables

_BLOCK_COLORS_RGB: dict[str, tuple[int, int, int]] = {
    "lined_text": (0, 122, 255),
    "table_text": (175, 82, 222),
    "short_label": (255, 149, 0),
    "callout_drawing": (255, 45, 85),
}


def _save_mask_rgba(mask: np.ndarray, ink_rgb: tuple[int, int, int] | None, out_path: Path) -> None:
    color = ink_rgb or (30, 63, 153)
    rgba = np.zeros((mask.shape[0], mask.shape[1], 4), dtype=np.uint8)
    sel = mask > 0
    rgba[sel, 0] = color[0]
    rgba[sel, 1] = color[1]
    rgba[sel, 2] = color[2]
    rgba[sel, 3] = 235
    cv2.imwrite(str(out_path), cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))


def _draw_rect_mm(
    img: np.ndarray,
    box: tuple[float, float, float, float],
    s: float,
    color: tuple[int, int, int],
    thickness: int = 2,
) -> None:
    p1 = (round(box[0] * s), round(box[1] * s))
    p2 = (round(box[2] * s), round(box[3] * s))
    cv2.rectangle(img, p1, p2, color, thickness, lineType=cv2.LINE_AA)


def _save_overlay(page: PageAnalysis, base_rgb: np.ndarray, out_path: Path) -> None:
    s = page.dpi / 25.4
    canvas = base_rgb.copy()
    w = canvas.shape[1]
    for ln in page.lines:
        p1 = (round(ln.x0_mm * s), round(ln.y_bottom_mm * s))
        p2 = (round(ln.x1_mm * s), round(ln.y_bottom_mm * s))
        cv2.line(canvas, p1, p2, (40, 185, 80), 2, lineType=cv2.LINE_AA)
        cv2.putText(
            canvas,
            f"{ln.row_in_section + 1}",
            (max(2, p1[0] - 18), max(12, p1[1] + 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.38,
            (25, 140, 60),
            1,
            cv2.LINE_AA,
        )
    for tbl in page.tables:
        _draw_rect_mm(canvas, tbl.bbox_mm, s, (0, 122, 255), 2)
        for cell in tbl.cells:
            if cell.is_header:
                continue
            for vl in cell.virtual_lines:
                p1 = (round(vl.x0_mm * s), round(vl.y_bottom_mm * s))
                p2 = (round(vl.x1_mm * s), round(vl.y_bottom_mm * s))
                for x in range(p1[0], p2[0], 8):
                    cv2.line(canvas, (x, p1[1]), (min(x + 3, p2[0]), p1[1]), (150, 200, 255), 1)
    for blk in page.blocks:
        color = _BLOCK_COLORS_RGB[blk.kind]
        _draw_rect_mm(canvas, blk.bbox_mm, s, color, 2)
        label_y = max(12, round(blk.bbox_mm[1] * s) - 3)
        label_x = min(w - 90, max(0, round(blk.bbox_mm[0] * s)))
        cv2.putText(
            canvas,
            blk.kind,
            (label_x, label_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.36,
            color,
            1,
            cv2.LINE_AA,
        )
        for poly in blk.strokes_mm:
            pts = np.array([(round(x * s), round(y * s)) for x, y in poly], dtype=np.int32)
            if len(pts) >= 2:
                cv2.polylines(canvas, [pts], False, (0, 200, 220), 2, lineType=cv2.LINE_AA)
    cv2.imwrite(str(out_path), cv2.cvtColor(canvas, cv2.COLOR_RGB2BGR))


def analyze_page_layout(
    page_index: int,
    page: fitz.Page | None,
    render: PageRender,
) -> tuple[list, list, float | None, list]:
    """Two-pass layout detection: estimate line pitch, detect tables, exclude table borders from lines."""
    printed_spans = extract_printed_spans(page) if page is not None else []
    _, step_pass1 = detect_writing_lines(page_index, page, render, table_h_segments=[])
    tables, table_h = detect_tables(page_index, page, render, printed_spans, step_pass1)
    lines, dominant_step = detect_writing_lines(page_index, page, render, table_h_segments=table_h)
    return lines, tables, dominant_step or step_pass1, printed_spans


def analyze_documents(
    blank_pdf: Path | None,
    filled_pdf: Path | None,
    *,
    blank_document_id: str | None = None,
    filled_document_id: str | None = None,
    options: AnalysisOptions | None = None,
    store: AnalysisStore | None = None,
) -> DocumentAnalysis:
    """Run full analysis for a blank/filled pair, single filled PDF, or clean blank."""
    t0 = time.perf_counter()
    options = options or AnalysisOptions()
    store = store or get_analysis_store()
    if blank_pdf is None and filled_pdf is None:
        raise ValueError("Загрузите хотя бы один PDF (пустой шаблон или заполненный документ)")

    mode: AnalysisMode = (
        "subtract_blank"
        if (blank_pdf and filled_pdf)
        else ("ink_color_fallback" if filled_pdf else "clean_blank")
    )
    reference_pdf = blank_pdf or filled_pdf
    assert reference_pdf is not None

    with fitz.open(reference_pdf) as ref_doc:
        ref_page_count = ref_doc.page_count
    filled_page_count = 0
    if filled_pdf is not None:
        with fitz.open(filled_pdf) as f_doc:
            filled_page_count = f_doc.page_count

    analysis_id = uuid.uuid4().hex[:12]
    out_dir = store.make_analysis_dir(analysis_id)
    pages: list[PageAnalysis] = []

    with fitz.open(reference_pdf) as ref_doc:
        for p in range(ref_page_count):
            ref_render = render_page_rgb(reference_pdf, p, options.dpi)
            pdf_page = ref_doc.load_page(p)
            lines, tables, dominant_step, printed_spans = analyze_page_layout(p, pdf_page, ref_render)

            registration: RegistrationResult | None = None
            artifacts: dict[str, str] = {}
            base_url = f"/api/analysis/{analysis_id}/artifact"

            if mode == "subtract_blank" and filled_pdf is not None and p < filled_page_count:
                filled_render = render_page_rgb(filled_pdf, p, options.dpi)
                aligned_rgb, registration = align_filled_to_blank(
                    ref_render, filled_render.rgb, force_full=options.force_registration
                )
                mask, seg_stats = subtract_handwriting(ref_render, aligned_rgb, options.exclusions)
                aligned_path = out_dir / f"aligned_p{p}.png"
                cv2.imwrite(str(aligned_path), cv2.cvtColor(aligned_rgb, cv2.COLOR_RGB2BGR))
                artifacts["aligned"] = f"{base_url}/aligned/{p}.png"
            elif mode == "ink_color_fallback":
                aligned_rgb = ref_render.rgb
                mask, seg_stats = fallback_ink_color(ref_render, options.exclusions, options.ink_hint)
            else:
                aligned_rgb = None
                mask = np.zeros(ref_render.gray.shape, dtype=np.uint8)
                seg_stats = SegmentationStats(mode="clean_blank", excluded_regions=len(options.exclusions))

            blocks = classify_handwriting_blocks(p, mask, ref_render.px_per_mm, lines, tables, printed_spans)

            mask_path = out_dir / f"mask_p{p}.png"
            _save_mask_rgba(mask, seg_stats.ink_rgb, mask_path)
            artifacts["mask"] = f"{base_url}/mask/{p}.png"
            artifacts["overlay"] = f"{base_url}/overlay/{p}.png"

            page_analysis = PageAnalysis(
                page_index=p,
                width_mm=ref_render.width_mm,
                height_mm=ref_render.height_mm,
                dpi=options.dpi,
                lines=lines,
                tables=tables,
                blocks=blocks,
                dominant_line_step_mm=dominant_step,
                registration=registration,
                segmentation=seg_stats,
                artifacts=artifacts,
            )
            overlay_base = (
                cv2.addWeighted(ref_render.rgb, 0.45, aligned_rgb, 0.55, 0)
                if aligned_rgb is not None
                else ref_render.rgb
            )
            overlay_path = out_dir / f"overlay_p{p}.png"
            _save_overlay(page_analysis, overlay_base, overlay_path)
            pages.append(page_analysis)

    all_blocks = [b for pg in pages for b in pg.blocks]
    floats = [
        b.float_above_baseline_mm
        for b in all_blocks
        if b.kind == "lined_text" and b.float_above_baseline_mm is not None
    ]
    summary = AnalysisSummary(
        page_count=len(pages),
        writing_lines=sum(len(pg.lines) for pg in pages),
        tables=sum(len(pg.tables) for pg in pages),
        table_cells=sum(len(t.cells) for pg in pages for t in pg.tables),
        dominant_line_step_mm=next(
            (pg.dominant_line_step_mm for pg in pages if pg.dominant_line_step_mm), None
        ),
        total_blocks=len(all_blocks),
        lined_text=sum(1 for b in all_blocks if b.kind == "lined_text"),
        table_text=sum(1 for b in all_blocks if b.kind == "table_text"),
        short_label=sum(1 for b in all_blocks if b.kind == "short_label"),
        callout_drawing=sum(1 for b in all_blocks if b.kind == "callout_drawing"),
        vectorized_polylines=sum(len(b.strokes_mm) for b in all_blocks),
        mean_float_above_baseline_mm=round(sum(floats) / len(floats), 3) if floats else None,
    )

    result = DocumentAnalysis(
        analysis_id=analysis_id,
        created_at=datetime.now(UTC),
        mode=mode,
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        blank_document_id=blank_document_id,
        filled_document_id=filled_document_id,
        pages=pages,
        summary=summary,
    )
    store.set_current(result)
    return result
