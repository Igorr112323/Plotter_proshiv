"""PDF upload, structural inspection and demo fixture loading."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse

from backend.app.core.config import get_samples_dir, get_settings, safe_disk_name
from backend.app.models.common import CurrentDocuments, DocumentInfo, DocumentRole
from backend.app.services.demo_generator import generate_demo_pair
from backend.app.services.document_store import PdfInspectionError, get_document_store
from backend.app.services.handwriting.pdf_ink import extract_pdf_ink_style
from backend.app.services.handwriting.registry import get_profile_registry
from backend.app.services.handwriting.sheet_synthesis import (
    get_handwriting_session,
    reset_handwriting_session,
)

router = APIRouter(prefix="/documents", tags=["documents"])

_PDF_MAGIC = b"%PDF-"


@router.get("/current", response_model=CurrentDocuments)
async def get_current_documents() -> CurrentDocuments:
    return get_document_store().get_current()


@router.post("/upload", response_model=DocumentInfo, status_code=status.HTTP_201_CREATED)
async def upload_document(
    role: Annotated[DocumentRole, Query(description="blank — пустой шаблон, filled — заполненный образец")],
    file: Annotated[UploadFile, File()],
) -> DocumentInfo:
    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    filename = file.filename or f"{role}.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Поддерживаются только файлы .pdf")

    incoming_dir = settings.data_dir / "cache" / "uploads"
    incoming_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = incoming_dir / f"upload_{role}_{safe_disk_name(filename, role)}.part"
    written = 0
    try:
        with tmp_path.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Файл больше {settings.max_upload_mb} МБ",
                    )
                out.write(chunk)
        with tmp_path.open("rb") as head_check:
            if not head_check.read(5).startswith(_PDF_MAGIC):
                raise HTTPException(status_code=400, detail="Файл не является PDF (%PDF заголовок не найден)")

        store = get_document_store()
        is_fresh_project = store.get_current().blank is None and store.get_current().filled is None
        info = await asyncio.to_thread(store.register_pdf, tmp_path, role, filename)
        session = get_handwriting_session()
        if role == "filled":
            ink = await asyncio.to_thread(extract_pdf_ink_style, tmp_path)
            session.ink_color, session.pen_width_mm = ink.ink_color, ink.pen_width_mm
            session.ink_opacity, session.pen_preset = ink.ink_opacity, "pdf_ballpoint"
        session.extra_blocks.clear()
        session.project_name = filename.rsplit(".", 1)[0]
        if is_fresh_project:
            # New document => new unique handwriting draft by default
            session.active_profile_id = get_profile_registry().generate().profile.id
        return info
    except PdfInspectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)
        await file.close()


@router.post("/demo", response_model=CurrentDocuments)
async def load_demo_documents() -> CurrentDocuments:
    """Load real KRN-2.1 samples if bundled, otherwise generate synthetic demo pair."""
    samples = get_samples_dir()
    real_blank = samples / "blank.pdf"
    real_filled = samples / "filled.pdf"
    store = get_document_store()
    reset_handwriting_session()
    session = get_handwriting_session()
    session.active_profile_id = get_profile_registry().generate().profile.id
    if real_blank.is_file() and real_filled.is_file():
        session.project_name = "Косилка КРН-2.1"
        blank = await asyncio.to_thread(store.register_pdf, real_blank, "blank", "КРН-2.1_пустой_бланк.pdf")
        filled = await asyncio.to_thread(
            store.register_pdf, real_filled, "filled", "КРН-2.1_заполненный_образец.pdf"
        )
        ink = await asyncio.to_thread(extract_pdf_ink_style, real_filled)
        session.ink_color, session.pen_width_mm = ink.ink_color, ink.pen_width_mm
        session.ink_opacity, session.pen_preset = ink.ink_opacity, "pdf_ballpoint"
        return CurrentDocuments(blank=blank, filled=filled)

    demo_dir = get_settings().data_dir / "cache" / "demo"
    artifacts = await asyncio.to_thread(generate_demo_pair, demo_dir)
    blank = await asyncio.to_thread(store.register_pdf, artifacts.blank_pdf, "blank", "demo_blank.pdf")
    filled = await asyncio.to_thread(store.register_pdf, artifacts.filled_pdf, "filled", "demo_filled.pdf")
    return CurrentDocuments(blank=blank, filled=filled)


@router.get("/{document_id}/preview/{page_index}.png")
async def get_page_preview(document_id: str, page_index: int) -> FileResponse:
    path = get_document_store().get_preview_path(document_id, page_index)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="Превью страницы не найдено")
    return FileResponse(Path(path), media_type="image/png", headers={"Cache-Control": "no-cache"})


@router.delete("/{document_id}", response_model=CurrentDocuments)
async def delete_document(document_id: str) -> CurrentDocuments:
    store = get_document_store()
    if not store.remove(document_id):
        raise HTTPException(status_code=404, detail="Документ не найден")
    current = store.get_current()
    if current.blank is None and current.filled is None:
        reset_handwriting_session()
    return current
