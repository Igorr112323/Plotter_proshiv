"""Aligned original ``filled`` RGB crops for OCR & proofreading UI (never binary masks)."""

from __future__ import annotations

import threading
from pathlib import Path

import cv2
import fitz
import numpy as np

from backend.app.services.baseline_gravity.labels import (
    LegendAnchor,
    extract_legend_anchors,
    find_legend_anchor,
)
from backend.app.services.baseline_gravity.models import DocumentBlock
from backend.app.services.document_store import get_document_store
from backend.app.services.ocr.krn_preset import (
    KRN_BLANK_SHA256,
    LEGEND_BY_TEXT,
    SECTION_TEXTS,
    TABLE_LEFT_TEXT,
    TABLE_RIGHT_TEXT,
    is_krn_filled_sha,
    match_diagram_digit,
    pdf_sha256,
)
from backend.app.services.pdf_analyzer.models import DocumentAnalysis, PageAnalysis
from backend.app.services.pdf_analyzer.render import render_page_rgb
from backend.app.services.pdf_analyzer.store import get_analysis_store


class PageImageSource:
    """RGB page image in blank-template coordinates + px/mm scale."""

    def __init__(self, rgb: np.ndarray, px_per_mm: float, origin: str) -> None:
        self.rgb = rgb
        self.px_per_mm = px_per_mm
        self.origin = origin

    @property
    def gray(self) -> np.ndarray:
        return cv2.cvtColor(self.rgb, cv2.COLOR_RGB2GRAY)


_lock = threading.Lock()
_cache_key: tuple[str, int] | None = None
_cache_src: PageImageSource | None = None


def load_aligned_source(analysis: DocumentAnalysis, page_index: int) -> PageImageSource | None:
    """Prefer Stage 2 ``aligned_p{p}.png`` (registered filled RGB on blank coords)."""
    global _cache_key, _cache_src
    key = (analysis.analysis_id, page_index)
    with _lock:
        if _cache_key == key and _cache_src is not None:
            return _cache_src
    store = get_analysis_store()
    aligned = store.get_artifact_path(analysis.analysis_id, "aligned", page_index)
    src: PageImageSource | None = None
    if aligned is not None and aligned.is_file():
        bgr = cv2.imread(str(aligned), cv2.IMREAD_COLOR)
        if bgr is not None:
            pg = analysis.pages[page_index]
            src = PageImageSource(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), pg.dpi / 25.4, "aligned")
    if src is None:
        current = get_document_store().get_current()
        info = current.filled or current.blank
        if info is not None:
            pdf_path = get_document_store().get_pdf_path(info.document_id)
            if pdf_path is not None and pdf_path.is_file():
                pg = analysis.pages[page_index]
                rendered = render_page_rgb(pdf_path, page_index, dpi=pg.dpi)
                src = PageImageSource(rendered.rgb, rendered.px_per_mm, "filled_pdf")
    with _lock:
        _cache_key = key
        _cache_src = src
    return src


def reset_crop_cache() -> None:
    global _cache_key, _cache_src
    with _lock:
        _cache_key = None
        _cache_src = None


def block_crop_box_mm(
    block: DocumentBlock,
    width_mm: float,
    height_mm: float,
    *,
    pad_mm: float | None = None,
) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = block.bbox_mm
    if pad_mm is not None:
        pl = pt = pr = pb = pad_mm
    elif block.kind == "lined_text":
        pl, pt, pr, pb = 1.2, 1.4, 1.4, 0.9
    elif block.kind == "table_text":
        pl, pt, pr, pb = 0.6, 0.6, 0.6, 0.6
    elif block.kind == "short_label":
        pl, pt, pr, pb = 1.4, 1.2, 3.2 if block.label_role == "legend" else 1.8, 1.6
    else:
        pl, pt, pr, pb = 1.0, 1.0, 1.0, 1.0
    # Layout-only empty slots (no source ink) crop around their ruled line
    if block.ink_area_mm2 <= 0.0 and block.rule_y_mm is not None:
        y0, y1 = block.rule_y_mm - 4.6, block.rule_y_mm + 1.0
    return (
        max(0.0, x0 - pl),
        max(0.0, y0 - pt),
        min(width_mm, x1 + pr),
        min(height_mm, y1 + pb),
    )


def encode_block_crop_png(
    block: DocumentBlock,
    source: PageImageSource,
    width_mm: float,
    height_mm: float,
    *,
    pad_mm: float | None = None,
) -> bytes:
    bx0, by0, bx1, by1 = block_crop_box_mm(block, width_mm, height_mm, pad_mm=pad_mm)
    s = source.px_per_mm
    h, w = source.rgb.shape[:2]
    px0 = max(0, min(w - 1, round(bx0 * s)))
    py0 = max(0, min(h - 1, round(by0 * s)))
    px1 = max(px0 + 1, min(w, round(bx1 * s)))
    py1 = max(py0 + 1, min(h, round(by1 * s)))
    crop = source.rgb[py0:py1, px0:px1]
    ok, buf = cv2.imencode(".png", cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))
    if not ok:
        raise RuntimeError("Не удалось закодировать PNG кропа блока")
    return buf.tobytes()


def load_legend_anchors_for_page(page_index: int) -> list[LegendAnchor]:
    pdf_path = _resolve_blank_pdf_path(page_index)
    if pdf_path is None:
        return []
    try:
        with fitz.open(pdf_path) as doc:
            if 0 <= page_index < doc.page_count:
                return extract_legend_anchors(doc.load_page(page_index))
    except (OSError, RuntimeError, ValueError):
        return []
    return []


def _resolve_blank_pdf_path(page_index: int) -> Path | None:
    del page_index
    current = get_document_store().get_current()
    if current.blank is not None:
        p = get_document_store().get_pdf_path(current.blank.document_id)
        if p is not None and p.is_file():
            return p
    from backend.app.core.config import get_samples_dir

    sample = get_samples_dir() / "blank.pdf"
    return sample if sample.is_file() else None


def looks_like_krn_layout(pg: PageAnalysis, anchors: list[LegendAnchor]) -> bool:
    current = get_document_store().get_current()
    for info in (current.filled, current.blank):
        if info is None:
            continue
        p = get_document_store().get_pdf_path(info.document_id)
        if p is not None:
            sha = pdf_sha256(p)
            if is_krn_filled_sha(sha) or (sha or "").startswith(KRN_BLANK_SHA256[:16]):
                return True
    labels = {ln.label_prefix for ln in pg.lines if ln.label_prefix}
    step = pg.dominant_line_step_mm or 0.0
    return (
        {"Назначение", "Процесс работы"} <= labels
        and len(pg.lines) >= 10
        and abs(step - 5.69) < 0.25
        and len([a for a in anchors if a.index > 0]) >= 6
    )


def build_context_hint(
    block: DocumentBlock,
    pg: PageAnalysis,
    anchors: list[LegendAnchor],
    *,
    allow_krn_preset: bool = True,
) -> str:
    """Semantic hint for Vision API, or ``krn_preset:ok:...`` for offline reference matching."""
    is_krn = allow_krn_preset and looks_like_krn_layout(pg, anchors)
    if block.kind == "lined_text":
        lines_by_id = {ln.id: ln for ln in pg.lines}
        ln = lines_by_id.get(block.line_id or "")
        label = ln.label_prefix if ln and ln.label_prefix else None
        row = block.row_in_section if block.row_in_section is not None else (ln.row_in_section if ln else 0)
        sec_first_row = 0
        if block.section_id:
            sec_lines = sorted(
                [x for x in pg.lines if x.section_id == block.section_id],
                key=lambda x: x.row_in_section,
            )
            if sec_lines:
                sec_first_row = sec_lines[0].row_in_section
                if label is None:
                    label = sec_lines[0].label_prefix
        # A line carrying its own printed label («Агрегатирование» at section row 2) starts at 0
        rel_row = 0 if (ln is not None and ln.label_prefix) else max(0, int(row or 0) - sec_first_row)
        if is_krn and label in SECTION_TEXTS:
            escaped = SECTION_TEXTS[label].get(rel_row, "").replace("\n", "\\n")
            return f"krn_preset:ok:{escaped}"
        where = f"Раздел «{label}», строка {int(row or 0) + 1}" if label else f"Строка {int(row or 0) + 1}"
        return where
    if block.kind == "table_text":
        col = block.column_in_cell or 0
        if is_krn:
            txt = TABLE_LEFT_TEXT if col == 0 else TABLE_RIGHT_TEXT
            escaped = txt.replace("\n", "\\n")
            return f"krn_preset:ok:{escaped}"
        return f"Ячейка таблицы «Регулировки», столбец {col + 1}; пункты 1–4 разделяй переводом строки"
    if block.kind == "short_label":
        if block.label_role == "legend":
            anchor = find_legend_anchor(block.bbox_mm, anchors)
            if anchor is not None:
                key = anchor.following_text.lower().rstrip(";").strip()
                key2 = " ".join(key.split()[:2])
                if is_krn and (key in LEGEND_BY_TEXT or key2 in LEGEND_BY_TEXT):
                    digit = LEGEND_BY_TEXT.get(key) or LEGEND_BY_TEXT[key2]
                    return f"krn_preset:ok:{digit}"
                return f"Цифра позиции перед печатным «– {anchor.following_text}»"
            return "Цифра позиции в легенде перед тире"
        digit = match_diagram_digit(block.bbox_mm) if is_krn else None
        if digit is not None:
            return f"krn_preset:ok:{digit}"
        return "Цифра позиции на схеме над горизонтальной полкой выноски"
    return ""
