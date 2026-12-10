"""Main application window: text input left, live handwritten preview right."""

from __future__ import annotations

import os
import random
import traceback
from typing import List, Optional

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPlainTextEdit, QPushButton,
                               QSizePolicy, QSplitter, QVBoxLayout, QWidget)

from ..core.config import HandwritingSettings
from ..core.docx_reader import DocxError, load_docx
from ..core.document import DocText
from ..core.export import export_pdf, export_png
from ..core.glyphlib import get_library
from ..core.layout import LayoutEngine
from ..core.writer import Writer
from .preview import PreviewPanel
from .settings_dialog import SettingsDialog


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
        self._render_token = 0

        self._build_ui()
        self._schedule_render(immediate=True)

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # -- toolbar ------------------------------------------------------
        bar = QWidget()
        bar.setObjectName("toolbar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 10, 16, 10)
        bl.setSpacing(8)

        self.btn_open = QPushButton("Открыть .docx")
        self.btn_open.clicked.connect(self.open_docx)
        bl.addWidget(self.btn_open)

        self.btn_paste = QPushButton("Вставить текст")
        self.btn_paste.clicked.connect(self.paste_text)
        bl.addWidget(self.btn_paste)

        self.btn_reroll = QPushButton("Новое написание")
        self.btn_reroll.setObjectName("ghost")
        self.btn_reroll.setToolTip("Сделать новый вариант почерка (другое зерно)")
        self.btn_reroll.clicked.connect(self.reroll)
        bl.addWidget(self.btn_reroll)

        bl.addStretch(1)

        self.btn_settings = QPushButton("Настройки почерка")
        self.btn_settings.clicked.connect(self.edit_settings)
        bl.addWidget(self.btn_settings)

        self.btn_export = QPushButton("Экспорт")
        self.btn_export.setObjectName("accent")
        self.btn_export.clicked.connect(self.export)
        bl.addWidget(self.btn_export)

        root.addWidget(bar)

        # -- splitter -----------------------------------------------------
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(10)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(16, 14, 8, 12)
        lv.setSpacing(8)
        hint = QLabel("Введите текст или откройте документ Word")
        hint.setObjectName("hint")
        lv.addWidget(hint)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("Печатный текст здесь превратится в рукописный…")
        self.editor.textChanged.connect(self._on_text_changed)
        lv.addWidget(self.editor, 1)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 14, 16, 12)
        rv.setSpacing(8)
        rhint = QLabel("Предпросмотр листа")
        rhint.setObjectName("hint")
        rv.addWidget(rhint)
        self.preview = PreviewPanel()
        rv.addWidget(self.preview, 1)
        split.addWidget(right)

        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 6)
        root.addWidget(split, 1)

        self.setCentralWidget(central)

        # -- status bar ---------------------------------------------------
        self.status_label = QLabel("Готово")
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

        # keyboard shortcuts
        act = QAction(self)
        act.setShortcut(QKeySequence.StandardKey.Open)
        act.triggered.connect(self.open_docx)
        self.addAction(act)

    # ------------------------------------------------------------------
    def _on_text_changed(self) -> None:
        self._schedule_render()

    def _schedule_render(self, immediate: bool = False) -> None:
        if immediate:
            self._do_render()
        else:
            self._timer.start()

    def _current_doc(self) -> DocText:
        return DocText.from_plain(self.editor.toPlainText())

    def _do_render(self) -> None:
        self._render_token += 1
        doc = self._current_doc()
        if doc.is_empty:
            self.preview.render_async([], self.settings, dpi=110)
            self.status_label.setText("Введите текст слева — он появится на листе")
            self.page_label.setText("")
            return
        try:
            lib = get_library()
            layout = LayoutEngine(lib, self.settings).layout(doc)
            writer = Writer(lib, self.settings, self.seed)
            pages = writer.render_pages(layout, sample_step_mm=0.30)
            self.preview.render_async(pages, self.settings, dpi=110)
            total = len(layout.pages)
            self.page_label.setText(f"Лист 1 из {total}")
            self.status_label.setText(
                f"Обработано: {layout.line_count} строк, {layout.word_count} слов")
        except Exception:
            self.status_label.setText("Не удалось обработать текст. Попробуйте изменить его.")

    # ------------------------------------------------------------------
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

    def paste_text(self) -> None:
        text = QGuiApplication.clipboard().text()
        if not text:
            self.status_label.setText("Буфер обмена пуст")
            return
        self.editor.insertPlainText(text)
        self.editor.setFocus()
        self.status_label.setText("Текст вставлен")

    def reroll(self) -> None:
        self.seed = random.randint(1, 2 ** 31 - 1)
        self._do_render()
        self.status_label.setText("Готов новый вариант почерка")

    def edit_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec():
            self.settings = dlg.result_settings()
            if self.settings.seed is not None:
                self.seed = self.settings.seed
            self._do_render()
            self.status_label.setText("Настройки применены")

    # ------------------------------------------------------------------
    def export(self) -> None:
        doc = self._current_doc()
        if doc.is_empty:
            QMessageBox.information(self, "Экспорт", "Сначала введите текст.")
            return

        path, selected = QFileDialog.getSaveFileName(
            self, "Куда сохранить результат", "handwritten.pdf",
            "PDF — все листы в одном файле (*.pdf);;PNG — каждый лист отдельно (*.png)")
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
                export_png(pages, self.settings, out_dir, dpi=300, progress=progress)
                self.status_label.setText(
                    f"Готово: {len(pages)} файлов PNG в папке {os.path.basename(out_dir.rstrip(os.sep))}")

            self.progress.setText("")
            answer = QMessageBox.question(
                self, "Экспорт завершён",
                "Файлы сохранены.\nОткрыть папку с результатом?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                folder = path if not is_pdf else os.path.dirname(path)
                if is_pdf:
                    folder = os.path.dirname(os.path.abspath(path))
                else:
                    folder = os.path.abspath(out_dir)
                QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
        except Exception:
            self.progress.setText("")
            traceback.print_exc()
            QMessageBox.warning(
                self, "Экспорт",
                "Не удалось сохранить результат. Проверьте, что папка доступна "
                "и на диске достаточно места.")

    def closeEvent(self, event) -> None:
        self.preview.stop()
        super().closeEvent(event)
