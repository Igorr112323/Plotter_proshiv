"""Handwriting settings and page configuration."""

from __future__ import annotations

import random
from dataclasses import dataclass, field, asdict


INK_COLORS = {
    "blue": (28, 52, 140),     # ballpoint blue
    "black": (32, 32, 36),     # soft black
    "navy": (18, 34, 88),
}


@dataclass
class HandwritingSettings:
    """All knobs of the handwriting engine and the page layout."""

    # почерк
    slant_deg: float = 16.0         # наклон письма (прописи: 15-18°)
    x_height_mm: float = 5.0         # размер письма (высота строчной)
    line_height_mm: float = 12.0     # плотность строки (шаг строк)
    line_uneven_mm: float = 1.5      # неровность строки
    variability: float = 0.45        # вариативность букв 0 (аккуратно) .. 1 (бегло)
    ink: str = "blue"                # цвет чернил

    # страница
    page_w_mm: float = 210.0
    page_h_mm: float = 297.0
    margin_left_mm: float = 25.0
    margin_right_mm: float = 22.0
    margin_top_mm: float = 24.0
    margin_bottom_mm: float = 20.0

    # зерно: None -> новое при каждом открытии документа
    seed: int | None = None

    # толщина пера; 0 -> автоматически от размера письма
    stroke_width_mm: float = 0.0

    def effective_seed(self) -> int:
        if self.seed is None:
            return random.randint(1, 2 ** 31 - 1)
        return int(self.seed)

    def pen_width_mm(self) -> float:
        if self.stroke_width_mm > 0:
            return self.stroke_width_mm
        # Тонкое перо прописей: линия ≈ 0.075 высоты строчной.  Прежние
        # 0.125 давали жирный «маркер» и буквы слипались в кашу.
        return round(self.x_height_mm * 0.075, 3)

    def content_width_mm(self) -> float:
        return self.page_w_mm - self.margin_left_mm - self.margin_right_mm

    def content_height_mm(self) -> float:
        return self.page_h_mm - self.margin_top_mm - self.margin_bottom_mm

    def copy(self) -> "HandwritingSettings":
        return HandwritingSettings(**asdict(self))


@dataclass
class RenderRequest:
    """A render job: settings + text pages produced by the layout."""

    settings: HandwritingSettings = field(default_factory=HandwritingSettings)
    seed: int = 0
