"""Main application window: text input left, live handwritten preview right.

Toolbar carries a single button («Открыть .docx»). Saving is available via
right-click on the page preview and Ctrl+S. The handwriting style is fixed.
"""

from __future__ import annotations

import os
import random
import traceback
from typing import Optional

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import (QAction, QDesktopServices, QGuiApplication,
                           QKeySequence)
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPlainTextEdit, QPushButton,
                               QSplitter, QVBoxLayout, QWidget)

from ..core.config import HandwritingSettings
from ..core.docx_reader import DocxError, load_docx
from ..core.document import DocText
from ..core.export import export_pdf, export_png
from ..core.glyphlib import get_library
from ..core.layout import LayoutEngine
from ..core.writer import Writer
from .preview import PreviewPanel


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PlotterText — рукописный текст")
        self.resize(1280, 820)
        self.setMinimumSize(920, 600)

        self.settings = HandwritingSettings()
        self.seed = random.randint(1, 2 ** 31 - 1)
        self.doc: Optional[DocText] = None
        self.doc_path: Optional[str] = None

        self._build_ui()
        self._schedule_render(immediate=True)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # -- toolbar: одна кнопка -----------------------------------------
        bar = QWidget()
        bar.setObjectName("toolbar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 10, 16, 10)
        bl.setSpacing(8)

        self.btn_open = QPushButton("Открыть .docx")
        self.btn_open.clicked.connect(self.open_docx)
        bl.addWidget(self.btn_open)
        bl.addStretch(1)

        root.addWidget(bar)

        # -- splitter -----------------------------------------------------
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(10)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(16, 12, 8, 12)
        lv.setSpacing(0)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText(
            "Печатный текст здесь превратится в рукописный…")
        self.editor.textChanged.connect(self._on_text_changed)
        lv.addWidget(self.editor, 1)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 12, 16, 12)
        rv.setSpacing(0)
        self.preview = PreviewPanel()
        rv.addWidget(self.preview, 1)
        split.addWidget(right)

        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 6)
        root.addWidget(split, 1)

        self.setCentralWidget(central)

        # -- status bar ---------------------------------------------------
        self.status_label = QLabel(
            "Правый клик по листу — сохранить PDF или PNG (или Ctrl+S)")
        self.status_label.setObjectName("statusText")
        self.statusBar().addWidget(self.status_label, 1)
        self.page_label = QLabel("")
        self.page_label.setObjectName("statusText")
        self.statusBar().addPermanentWidget(self.page_label)
        self.progress = QLabel("")
        self.progress.setObjectName("statusText")
        self.statusBar().addPermanentWidget(self.progress)

        # -- debounce timer ------------------------------------------------
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(650)
        self._timer.timeout.connect(self._do_render)

        # -- shortcuts -----------------------------------------------------
        act = QAction(self)
        act.setShortcut(QKeySequence.StandardKey.Open)
        act.triggered.connect(self.open_docx)
        self.addAction(act)

        act_save = QAction(self)
        act_save.setShortcut(QKeySequence.StandardKey.Save)
        act_save.triggered.connect(self.export)
        self.addAction(act_save)

        # -- экспорт через контекстное меню предпросмотра -------------------
        self.preview.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.preview.customContextMenuRequested.connect(self._preview_menu)

    def _preview_menu(self, pos) -> None:
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        act_pdf = menu.addAction("Сохранить как PDF…")
        act_png = menu.addAction("Сохранить как PNG (300 dpi)…")
        act_pdf.triggered.connect(lambda: self.export(prefer="pdf"))
        act_png.triggered.connect(lambda: self.export(prefer="png"))
        menu.exec(self.preview.mapToGlobal(pos))

    # ------------------------------------------------------------------ state
    def _on_text_changed(self) -> None:
        self._schedule_render()

    def _schedule_render(self, immediate: bool = False) -> None:
        if immediate:
            self._do_render()
        else:
            self._timer.start()

    def _current_doc(self) -> DocText:
        return DocText.from_plain(self.editor.toPlainText())

    def _preview_dpi(self) -> float:
        """Рендерим превью в 2× разрешения экрана — штрихи остаются чёткими."""
        w_px = self.preview.width()
        if w_px < 200:
            return 150.0
        dpi = (w_px * 2.0) / self.settings.page_w_mm * 25.4
        return max(130.0, min(300.0, dpi))

    def _do_render(self) -> None:
        doc = self._current_doc()
        if doc.is_empty:
            self.preview.render_async([], self.settings, dpi=self._preview_dpi())
            self.status_label.setText(
                "Введите текст — он появится на листе справа")
            self.page_label.setText("")
            return
        try:
            lib = get_library()
            layout = LayoutEngine(lib, self.settings).layout(doc)
            writer = Writer(lib, self.settings, self.seed)
            pages = writer.render_pages(layout, sample_step_mm=0.22)
            self.preview.render_async(pages, self.settings, dpi=self._preview_dpi())
            total = len(layout.pages)
            self.page_label.setText(f"Лист 1 из {total}")
            self.status_label.setText(
                f"Обработано: {layout.line_count} строк, {layout.word_count} слов")
        except Exception:
            self.status_label.setText(
                "Не удалось обработать текст. Попробуйте изменить его.")

    # ------------------------------------------------------------------ file
    def open_docx(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть документ Word", "",
            "Документы Word (*.docx);;Все файлы (*)")
        if not path:
            return
        try:
            doc = load_docx(path)
        except DocxError as exc:
            QMessageBox.warning(self, "Не удалось открыть файл", str(exc))
            return
        except Exception:
            QMessageBox.warning(
                self, "Не удалось открыть файл",
                "Произошла непредвиденная ошибка при чтении документа.")
            return

        # a freshly opened document gets a fresh hand
        self.seed = random.randint(1, 2 ** 31 - 1)
        self.doc = doc
        self.doc_path = path
        lines = [p.text if not p.empty else "" for p in doc.paragraphs]
        self.editor.blockSignals(True)
        self.editor.setPlainText("\n".join(lines))
        self.editor.blockSignals(False)
        self._do_render()
        self.status_label.setText(f"Открыт документ: {os.path.basename(path)}")

    def export(self, prefer: Optional[str] = None) -> None:
        doc = self._current_doc()
        if doc.is_empty:
            QMessageBox.information(self, "Сохранение", "Сначала введите текст.")
            return

        selected = ""
        if prefer == "pdf":
            path, _ = QFileDialog.getSaveFileName(
                self, "Куда сохранить результат", "handwritten.pdf",
                "PDF — все листы в одном файле (*.pdf)")
            selected = "PDF"
        elif prefer == "png":
            path, _ = QFileDialog.getSaveFileName(
                self, "Куда сохранить листы", "handwritten",
                "PNG — каждый лист отдельно (*.png)")
            selected = "PNG"
        else:
            path, selected = QFileDialog.getSaveFileName(
                self, "Куда сохранить результат", "handwritten.pdf",
                "PDF — все листы в одном файле (*.pdf);;"
                "PNG — каждый лист отдельно (*.png)")
        if not path:
            return

        is_pdf = selected.startswith("PDF") or path.lower().endswith(".pdf")
        try:
            lib = get_library()
            layout = LayoutEngine(lib, self.settings).layout(doc)
            writer = Writer(lib, self.settings, self.seed)

            def progress(i: int, total: int, msg: str) -> None:
                self.progress.setText(f"{msg} · {i}/{total}")
                QGuiApplication.processEvents()

            pages = writer.render_pages(layout, sample_step_mm=0.10,
                                        progress=lambda i, t: None)

            if is_pdf:
                if not path.lower().endswith(".pdf"):
                    path += ".pdf"
                export_pdf(pages, self.settings, path, progress=progress)
                self.status_label.setText(f"Готово: {os.path.basename(path)}")
            else:
                out_dir = path
                if out_dir.lower().endswith(".png"):
                    out_dir = os.path.dirname(out_dir) or "."
                export_png(pages, self.settings, out_dir, dpi=300,
                           progress=progress)
                self.status_label.setText(
                    f"Готово: {len(pages)} файлов PNG в папке "
                    f"{os.path.basename(out_dir.rstrip(os.sep))}")

            self.progress.setText("")
            answer = QMessageBox.question(
                self, "Сохранение завершено",
                "Файлы сохранены.\nОткрыть папку с результатом?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                if is_pdf:
                    folder = os.path.dirname(os.path.abspath(path))
                else:
                    folder = os.path.abspath(out_dir)
                QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
        except Exception:
            self.progress.setText("")
            traceback.print_exc()
            QMessageBox.warning(
                self, "Сохранение",
                "Не удалось сохранить результат. Проверьте, что папка доступна "
                "и на диске достаточно места.")

    def closeEvent(self, event) -> None:
        self.preview.stop()
        super().closeEvent(event)
