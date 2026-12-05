"""Session document registry and PyMuPDF structural inspection."""

from __future__ import annotations

import re
import shutil
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

import fitz

from backend.app.core.config import get_settings, pt_to_mm, safe_disk_name
from backend.app.models.common import (
    CurrentDocuments,
    DocumentInfo,
    DocumentPageInfo,
    DocumentRole,
)

_UNDERSCORE_RUN = re.compile(r"_{3,}")
_MAX_PAGES = 100


class PdfInspectionError(ValueError):
    """Raised when an uploaded file cannot be processed as a PDF document."""


def detect_page_format_name(width_mm: float, height_mm: float) -> str:
    known = (("A4", 210.0, 297.0), ("A5", 148.0, 210.0), ("B5", 176.0, 250.0))
    for name, w, h in known:
        if (abs(width_mm - w) < 1.5 and abs(height_mm - h) < 1.5) or (
            abs(width_mm - h) < 1.5 and abs(height_mm - w) < 1.5
        ):
            suffix = " (альбомная)" if width_mm > height_mm else ""
            return f"{name}{suffix}"
    return f"{width_mm:.0f}×{height_mm:.0f} мм"


def inspect_page_structure(page: fitz.Page) -> tuple[int, int, int, bool]:
    """Return ``(text_chars, underscore_spans, drawing_count, is_raster_scan)``."""
    text = page.get_text("text") or ""
    text_chars = len(text.strip())
    underscore_spans = 0
    try:
        blocks = page.get_text("dict").get("blocks", [])
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    underscore_spans += len(_UNDERSCORE_RUN.findall(span.get("text", "")))
    except (RuntimeError, ValueError):
        underscore_spans = len(_UNDERSCORE_RUN.findall(text))

    try:
        drawing_count = len(page.get_drawings())
    except (RuntimeError, ValueError):
        drawing_count = 0

    images = page.get_images(full=True)
    is_raster_scan = False
    if text_chars == 0 and images:
        page_area = max(page.rect.width * page.rect.height, 1.0)
        max_coverage = 0.0
        for img in images:
            xref = img[0]
            try:
                for rect in page.get_image_rects(xref):
                    coverage = (rect.width * rect.height) / page_area
                    max_coverage = max(max_coverage, coverage)
            except (RuntimeError, ValueError):
                continue
        is_raster_scan = max_coverage >= 0.70

    return text_chars, underscore_spans, drawing_count, is_raster_scan


class DocumentStore:
    """Holds the active blank/filled PDFs and their rendered page previews."""

    def __init__(self, root_dir: Path | None = None) -> None:
        self._root = root_dir or (get_settings().data_dir / "session")
        self._root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._by_role: dict[DocumentRole, DocumentInfo] = {}
        self._dirs: dict[str, Path] = {}
        self._role_by_id: dict[str, DocumentRole] = {}

    def register_pdf(self, pdf_path: Path, role: DocumentRole, filename: str) -> DocumentInfo:
        if not pdf_path.exists():
            raise PdfInspectionError("Файл PDF не найден на диске")
        if pdf_path.stat().st_size == 0:
            raise PdfInspectionError("Файл PDF пуст")

        document_id = uuid.uuid4().hex[:12]
        doc_dir = self._root / document_id
        doc_dir.mkdir(parents=True, exist_ok=True)
        stored_pdf = doc_dir / "source.pdf"
        if pdf_path.resolve() != stored_pdf.resolve():
            shutil.copyfile(pdf_path, stored_pdf)

        try:
            doc = fitz.open(stored_pdf)
        except Exception as exc:
            shutil.rmtree(doc_dir, ignore_errors=True)
            raise PdfInspectionError(
                "Не удалось открыть PDF: файл повреждён или имеет другой формат"
            ) from exc

        try:
            if doc.needs_pass:
                raise PdfInspectionError("PDF защищён паролем — снимите защиту перед импортом")
            if doc.page_count == 0:
                raise PdfInspectionError("PDF не содержит страниц")
            if doc.page_count > _MAX_PAGES:
                raise PdfInspectionError(f"Слишком много страниц ({doc.page_count}); максимум — {_MAX_PAGES}")
            if not doc.is_pdf:
                raise PdfInspectionError("Ожидался файл формата PDF")

            dpi = get_settings().preview_dpi
            pages: list[DocumentPageInfo] = []
            formats: list[str] = []
            for index in range(doc.page_count):
                page = doc.load_page(index)
                width_mm = pt_to_mm(page.rect.width)
                height_mm = pt_to_mm(page.rect.height)
                fmt = detect_page_format_name(width_mm, height_mm)
                if fmt not in formats:
                    formats.append(fmt)
                text_chars, underscores, drawings, is_scan = inspect_page_structure(page)
                preview_name = f"page_{index}.png"
                pix = page.get_pixmap(dpi=dpi, alpha=False)
                pix.save(doc_dir / preview_name)
                pages.append(
                    DocumentPageInfo(
                        page_index=index,
                        width_mm=width_mm,
                        height_mm=height_mm,
                        rotation=page.rotation,
                        text_chars=text_chars,
                        underscore_spans=underscores,
                        image_count=len(page.get_images(full=True)),
                        drawing_count=drawings,
                        is_raster_scan=is_scan,
                        preview_url=f"/api/documents/{document_id}/preview/{index}.png",
                    )
                )
        except PdfInspectionError:
            doc.close()
            shutil.rmtree(doc_dir, ignore_errors=True)
            raise
        except Exception as exc:
            doc.close()
            shutil.rmtree(doc_dir, ignore_errors=True)
            raise PdfInspectionError(f"Ошибка чтения PDF: {exc}") from exc
        finally:
            if not doc.is_closed:
                doc.close()

        info = DocumentInfo(
            document_id=document_id,
            role=role,
            filename=safe_disk_name(filename, f"{role}.pdf", max_length=180),
            size_bytes=stored_pdf.stat().st_size,
            page_count=len(pages),
            page_formats=formats,
            pages=pages,
            uploaded_at=datetime.now(UTC),
        )
        with self._lock:
            previous = self._by_role.get(role)
            self._by_role[role] = info
            self._dirs[document_id] = doc_dir
            self._role_by_id[document_id] = role
        if previous is not None:
            self._remove_files(previous.document_id)
        return info

    def get_current(self) -> CurrentDocuments:
        with self._lock:
            return CurrentDocuments(
                blank=self._by_role.get("blank"),
                filled=self._by_role.get("filled"),
            )

    def get(self, document_id: str) -> DocumentInfo | None:
        with self._lock:
            role = self._role_by_id.get(document_id)
            return self._by_role.get(role) if role else None

    def make_temp_pdf_path(self, prefix: str = "restore") -> Path:
        return self._root / f"_{prefix}_{uuid.uuid4().hex[:8]}.pdf"

    def get_preview_path(self, document_id: str, page_index: int) -> Path | None:
        with self._lock:
            doc_dir = self._dirs.get(document_id)
            info = self.get(document_id)
        if not doc_dir or not info or page_index < 0 or page_index >= info.page_count:
            return None
        return doc_dir / f"page_{page_index}.png"

    def get_pdf_path(self, document_id: str) -> Path | None:
        with self._lock:
            doc_dir = self._dirs.get(document_id)
        return (doc_dir / "source.pdf") if doc_dir else None

    def remove(self, document_id: str) -> bool:
        with self._lock:
            role = self._role_by_id.pop(document_id, None)
            if role is None:
                return False
            current = self._by_role.get(role)
            if current and current.document_id == document_id:
                self._by_role.pop(role, None)
        self._remove_files(document_id)
        return True

    def clear(self) -> None:
        with self._lock:
            ids = list(self._dirs.keys())
            self._by_role.clear()
            self._role_by_id.clear()
        for document_id in ids:
            self._remove_files(document_id)

    def _remove_files(self, document_id: str) -> None:
        with self._lock:
            self._dirs.pop(document_id, None)
        shutil.rmtree(self._root / document_id, ignore_errors=True)


_store: DocumentStore | None = None
_store_lock = threading.Lock()


def get_document_store() -> DocumentStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = DocumentStore()
        return _store
