"""Handwriting settings dialog (настройки почерка)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QSlider, QVBoxLayout,
                               QWidget)

from ..core.config import HandwritingSettings


class _LabeledSlider(QWidget):
    def __init__(self, lo: int, hi: int, value: int, suffix: str = "",
                 decimals_div: float = 1.0, parent=None) -> None:
        super().__init__(parent)
        self.decimals_div = decimals_div
        self.suffix = suffix
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setValue(value)
        self.label = QLabel()
        self.label.setMinimumWidth(64)
        self.label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.label)
        self.slider.valueChanged.connect(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        v = self.slider.value() / self.decimals_div
        self.label.setText(f"{v:.1f}{self.suffix}" if self.decimals_div != 1 else f"{int(v)}{self.suffix}")

    def value(self) -> float:
        return self.slider.value() / self.decimals_div

    def set_value(self, v: float) -> None:
        self.slider.setValue(int(round(v * self.decimals_div)))


class SettingsDialog(QDialog):
    """Все настройки почерка и страницы."""

    def __init__(self, settings: HandwritingSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Настройки почерка")
        self.setMinimumWidth(460)
        self._s = settings.copy()

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # --- почерк -----------------------------------------------------
        hand = QGroupBox("Почерк")
        form = QFormLayout(hand)
        form.setSpacing(10)

        self.slant = _LabeledSlider(0, 250, int(settings.slant_deg * 10), "°", 10.0)
        form.addRow("Наклон", self.slant)

        self.size = _LabeledSlider(25, 70, int(settings.x_height_mm * 10), " мм", 10.0)
        form.addRow("Размер письма", self.size)

        self.density = _LabeledSlider(70, 180, int(settings.line_height_mm * 10), " мм", 10.0)
        form.addRow("Плотность строки", self.density)

        self.uneven = _LabeledSlider(0, 25, int(settings.line_uneven_mm * 10), " мм", 10.0)
        form.addRow("Неровность строки", self.uneven)

        self.varia = _LabeledSlider(0, 100, int(settings.variability * 100), "%")
        form.addRow("Вариативность букв", self.varia)

        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.calm = QLabel("аккуратно")
        self.calm.setObjectName("hint")
        self.fast = QLabel("бегло")
        self.fast.setObjectName("hint")
        h.addWidget(self.calm)
        h.addStretch(1)
        h.addWidget(self.fast)
        form.addRow("", row)

        self.ink = QComboBox()
        self.ink.addItem("синие", "blue")
        self.ink.addItem("чёрные", "black")
        self.ink.addItem("тёмно-синие", "navy")
        idx = self.ink.findData(settings.ink)
        self.ink.setCurrentIndex(max(0, idx))
        form.addRow("Цвет чернил", self.ink)

        self.pen_w = QDoubleSpinBox()
        self.pen_w.setRange(0.0, 1.5)
        self.pen_w.setSingleStep(0.05)
        self.pen_w.setDecimals(2)
        self.pen_w.setSpecialValueText("авто")
        self.pen_w.setValue(settings.stroke_width_mm)
        self.pen_w.setSuffix(" мм")
        form.addRow("Толщина пера", self.pen_w)

        root.addWidget(hand)

        # --- страница ---------------------------------------------------
        page = QGroupBox("Страница")
        pform = QFormLayout(page)
        pform.setSpacing(10)

        self.ml = QDoubleSpinBox()
        self.ml.setRange(5, 60)
        self.ml.setValue(settings.margin_left_mm)
        self.ml.setSuffix(" мм")
        self.mr = QDoubleSpinBox()
        self.mr.setRange(5, 60)
        self.mr.setValue(settings.margin_right_mm)
        self.mr.setSuffix(" мм")
        self.mt = QDoubleSpinBox()
        self.mt.setRange(5, 60)
        self.mt.setValue(settings.margin_top_mm)
        self.mt.setSuffix(" мм")
        self.mb = QDoubleSpinBox()
        self.mb.setRange(5, 60)
        self.mb.setValue(settings.margin_bottom_mm)
        self.mb.setSuffix(" мм")

        margins = QWidget()
        mh = QHBoxLayout(margins)
        mh.setContentsMargins(0, 0, 0, 0)
        for lbl, w in (("Левое", self.ml), ("Правое", self.mr),
                       ("Верхнее", self.mt), ("Нижнее", self.mb)):
            box = QWidget()
            bh = QVBoxLayout(box)
            bh.setContentsMargins(0, 0, 0, 0)
            cap = QLabel(lbl)
            cap.setObjectName("hint")
            bh.addWidget(cap)
            bh.addWidget(w)
            mh.addWidget(box)
        pform.addRow("Поля", margins)

        self.seed_fixed = QCheckBox("Фиксированное зерно (детерминированный результат)")
        self.seed_fixed.setChecked(settings.seed is not None)
        self.seed_box = QDoubleSpinBox()
        self.seed_box.setDecimals(0)
        self.seed_box.setRange(1, 2 ** 31 - 1)
        self.seed_box.setValue(settings.seed if settings.seed is not None else 1)
        self.seed_box.setEnabled(settings.seed is not None)
        self.seed_fixed.toggled.connect(self.seed_box.setEnabled)
        pform.addRow(self.seed_fixed)
        pform.addRow("Зерно", self.seed_box)

        root.addWidget(page)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Reset |
                                   QDialogButtonBox.StandardButton.Cancel |
                                   QDialogButtonBox.StandardButton.Ok)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Применить")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
        buttons.button(QDialogButtonBox.StandardButton.Reset).setText("Сбросить")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Reset).clicked.connect(self._reset)
        root.addWidget(buttons)

    def _reset(self) -> None:
        d = HandwritingSettings()
        self.slant.set_value(d.slant_deg)
        self.size.set_value(d.x_height_mm)
        self.density.set_value(d.line_height_mm)
        self.uneven.set_value(d.line_uneven_mm)
        self.varia.set_value(d.variability * 100)
        self.ink.setCurrentIndex(0)
        self.pen_w.setValue(0.0)
        self.ml.setValue(d.margin_left_mm)
        self.mr.setValue(d.margin_right_mm)
        self.mt.setValue(d.margin_top_mm)
        self.mb.setValue(d.margin_bottom_mm)

    def result_settings(self) -> HandwritingSettings:
        s = self._s
        s.slant_deg = self.slant.value()
        s.x_height_mm = self.size.value()
        s.line_height_mm = self.density.value()
        s.line_uneven_mm = self.uneven.value()
        s.variability = self.varia.value() / 100.0
        s.ink = self.ink.currentData()
        s.stroke_width_mm = self.pen_w.value()
        s.margin_left_mm = self.ml.value()
        s.margin_right_mm = self.mr.value()
        s.margin_top_mm = self.mt.value()
        s.margin_bottom_mm = self.mb.value()
        s.seed = int(self.seed_box.value()) if self.seed_fixed.isChecked() else None
        return s
