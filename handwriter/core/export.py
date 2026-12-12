"""Qt painting backend: preview images, PNG export, vector PDF export.

Stroke ribbons are filled with the winding rule so self-overlapping variable
width strokes stay solid ink.
"""

from __future__ import annotations

import os
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QRectF, Qt, QMarginsF
from PySide6.QtGui import (QColor, QImage, QPageLayout, QPageSize, QPainter,
                           QPainterPath, QPdfWriter, QPen, QPolygonF)
from PySide6.QtCore import QPointF

from .config import INK_COLORS, HandwritingSettings
from .writer import PageInk

ProgressFn = Optional[Callable[[int, int, str], None]]


def _ink_color(settings: HandwritingSettings) -> QColor:
    r, g, b = INK_COLORS.get(settings.ink, INK_COLORS["blue"])
    return QColor(r, g, b)


def _poly_path(pts) -> QPainterPath:
    path = QPainterPath()
    poly = QPolygonF([QPointF(x, y) for x, y in pts])
    path.addPolygon(poly)
    path.closeSubpath()
    path.setFillRule(Qt.FillRule.WindingFill)
    return path


def paint_page(painter: QPainter, page: PageInk, scale: float,
               color: QColor, origin: Tuple[float, float] = (0.0, 0.0)) -> None:
    """Draw one page's ink. `scale` maps mm to painter units; origin in units."""
    ox, oy = origin
    painter.save()
    painter.translate(ox, oy)
    painter.scale(scale, scale)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for ink in page.polygons:
        if len(ink.pts) >= 3:
            painter.drawPath(_poly_path(ink.pts))
    painter.restore()


def render_page_image(page: PageInk, settings: HandwritingSettings,
                      dpi: float = 110.0) -> QImage:
    w_px = max(1, int(round(settings.page_w_mm / 25.4 * dpi)))
    h_px = max(1, int(round(settings.page_h_mm / 25.4 * dpi)))
    img = QImage(w_px, h_px, QImage.Format.Format_RGB32)
    img.fill(QColor(255, 255, 255))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # subtle paper edge
    painter.setPen(QPen(QColor(228, 228, 232), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(0.5, 0.5, w_px - 1.0, h_px - 1.0))
    paint_page(painter, page, dpi / 25.4, _ink_color(settings))
    painter.end()
    return img


def export_png(pages: List[PageInk], settings: HandwritingSettings,
               out_dir: str, dpi: float = 300.0,
               progress: ProgressFn = None,
               basename: str = "page") -> List[str]:
    os.makedirs(out_dir, exist_ok=True)
    paths: List[str] = []
    total = len(pages)
    for i, page in enumerate(pages):
        if progress is not None:
            progress(i + 1, total, f"Сохранение листа {i + 1} из {total}")
        img = render_page_image(page, settings, dpi=dpi)
        path = os.path.join(out_dir, f"{basename}_{i + 1:03d}.png")
        if not img.save(path, "PNG"):
            raise RuntimeError("Не удалось сохранить изображение.")
        paths.append(path)
    return paths


def export_pdf(pages: List[PageInk], settings: HandwritingSettings,
               out_path: str, progress: ProgressFn = None) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    writer = QPdfWriter(out_path)
    writer.setResolution(1200)  # vector coordinates; keeps curves crisp
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
    writer.setTitle("Рукописный текст")

    painter = QPainter(writer)
    if not painter.isActive():
        raise RuntimeError("Не удалось создать файл PDF.")
    color = _ink_color(settings)
    scale = 1200 / 25.4   # mm -> device units (1/1200 inch)
    total = len(pages)
    try:
        for i, page in enumerate(pages):
            if progress is not None:
                progress(i + 1, total, f"Запись страницы {i + 1} из {total}")
            if i > 0:
                writer.newPage()
            paint_page(painter, page, scale, color)
    finally:
        painter.end()
    return out_path
