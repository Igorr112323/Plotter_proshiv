"""PDF rasterisation and printed text span extraction via PyMuPDF."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import fitz
import numpy as np

from backend.app.core.config import pt_to_mm


@dataclass
class PageRender:
    page_index: int
    width_mm: float
    height_mm: float
    dpi: int
    rgb: np.ndarray  # H x W x 3, uint8, RGB
    gray: np.ndarray  # H x W, uint8
    lab: np.ndarray  # H x W x 3, float32 (OpenCV 0..255 encoding)
    printed_mask: np.ndarray  # H x W, uint8 {0, 1}

    @property
    def px_per_mm(self) -> float:
        return self.dpi / 25.4


@dataclass
class PrintedSpan:
    text: str
    bbox_mm: tuple[float, float, float, float]
    bold: bool
    size_pt: float
    baseline_y_mm: float | None = None
    font: str = ""


def render_page_rgb(pdf_path: Path, page_index: int, dpi: int) -> PageRender:
    """Render a PDF page at ``dpi`` into RGB / gray / Lab / printed-foreground arrays."""
    with fitz.open(pdf_path) as doc:
        if page_index < 0 or page_index >= doc.page_count:
            raise IndexError(f"Страница {page_index} вне диапазона документа {pdf_path.name}")
        page = doc.load_page(page_index)
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        width_mm = pt_to_mm(page.rect.width)
        height_mm = pt_to_mm(page.rect.height)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2Lab).astype(np.float32)
    printed = (gray < 225).astype(np.uint8)
    return PageRender(
        page_index=page_index,
        width_mm=width_mm,
        height_mm=height_mm,
        dpi=dpi,
        rgb=rgb,
        gray=gray,
        lab=lab,
        printed_mask=printed,
    )


def extract_printed_spans(page: fitz.Page) -> list[PrintedSpan]:
    spans: list[PrintedSpan] = []
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = (span.get("text") or "").strip()
                if not text or set(text) <= {"_", " "}:
                    continue
                x0, y0, x1, y1 = (pt_to_mm(v) for v in span["bbox"])
                spans.append(
                    PrintedSpan(
                        text=text,
                        bbox_mm=(x0, y0, x1, y1),
                        bold="Bold" in (span.get("font") or "") or bool(span.get("flags", 0) & 16),
                        size_pt=float(span.get("size", 0.0)),
                        baseline_y_mm=(pt_to_mm(float(span["origin"][1])) if span.get("origin") else None),
                        font=str(span.get("font") or ""),
                    )
                )
    return spans
