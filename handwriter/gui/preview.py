"""Live preview widget: renders handwriting pages in a background thread."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QFrame, QLabel, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from ..core.config import HandwritingSettings
from ..core.export import render_page_image
from ..core.writer import PageInk


class RenderWorker(QObject):
    """Renders PageInk lists to QImages off the UI thread."""

    page_ready = Signal(int, QImage)      # index, image
    finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._pages: List[PageInk] = []
        self._settings = HandwritingSettings()
        self._dpi = 110.0
        self._active = False

    def request(self, pages: List[PageInk], settings: HandwritingSettings,
                dpi: float) -> None:
        self._pages = pages
        self._settings = settings.copy()
        self._dpi = dpi

    def run(self) -> None:
        self._active = True
        for i, page in enumerate(self._pages):
            if not self._active:
                break
            img = render_page_image(page, self._settings, dpi=self._dpi)
            self.page_ready.emit(i, img)
        self._active = False
        self.finished.emit()

    def cancel(self) -> None:
        self._active = False


class PreviewPanel(QWidget):
    """Scrollable column of A4 pages with handwriting."""

    page_changed = Signal(int, int)   # current page (1-based), total

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._images: List[QImage] = []
        self._labels: List[QLabel] = []
        self._current = 1

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("previewScroll")
        self.scroll.setWidgetResizable(True)
        self.inner = QWidget()
        self.inner_lay = QVBoxLayout(self.inner)
        self.inner_lay.setContentsMargins(8, 8, 8, 20)
        self.inner_lay.setSpacing(18)
        self.inner_lay.addStretch(1)
        self.scroll.setWidget(self.inner)
        lay.addWidget(self.scroll)

        self._thread: Optional[QThread] = None
        self._worker: Optional[RenderWorker] = None

    # -- rendering ---------------------------------------------------------
    def render_async(self, pages: List[PageInk], settings: HandwritingSettings,
                     dpi: float = 110.0) -> None:
        self.stop()
        self._ensure_slots(len(pages))
        self._thread = QThread()
        self._worker = RenderWorker()
        self._worker.moveToThread(self._thread)
        self._worker.request(pages, settings, dpi)
        self._thread.started.connect(self._worker.run)
        self._worker.page_ready.connect(self._on_page)
        self._worker.finished.connect(self._thread.quit)
        self._thread.start()

    def stop(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(200)
        self._thread = None
        self._worker = None

    def _ensure_slots(self, n: int) -> None:
        while len(self._labels) < n:
            box = QFrame()
            box.setObjectName("card")
            v = QVBoxLayout(box)
            v.setContentsMargins(2, 2, 2, 2)
            cap = QLabel()
            cap.setObjectName("pageTitle")
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            img = QLabel()
            img.setObjectName("pageImg")
            img.setAlignment(Qt.AlignmentFlag.AlignCenter)
            img.setMinimumSize(200, 280)
            img.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            v.addWidget(cap)
            v.addWidget(img)
            self.inner_lay.insertWidget(self.inner_lay.count() - 1, box)
            self._labels.append(img)
        for i, lbl in enumerate(self._labels):
            box = lbl.parentWidget()
            if i < n:
                box.show()
                box.layout().itemAt(0).widget().setText(f"Лист {i + 1} из {n}")
            else:
                box.hide()

    def _on_page(self, index: int, img: QImage) -> None:
        if index < len(self._images):
            self._images[index] = img
        else:
            self._images.extend([QImage()] * (index - len(self._images) + 1))
            self._images[index] = img
        if index < len(self._labels):
            self._update_label(index)

    def _update_label(self, i: int) -> None:
        img = self._images[i]
        if img.isNull():
            return
        lbl = self._labels[i]
        avail_w = max(200, self.scroll.viewport().width() - 36)
        pix = QPixmap.fromImage(img)
        scaled = pix.scaledToWidth(avail_w, Qt.TransformationMode.SmoothTransformation)
        lbl.setPixmap(scaled)
        lbl.setMinimumHeight(int(avail_w * 297 / 210 * 0.55))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        for i in range(len(self._images)):
            self._update_label(i)

    def set_current_page(self, n: int, total: int) -> None:
        self._current = n
        self.page_changed.emit(n, total)

    @property
    def current_page(self) -> int:
        return self._current
