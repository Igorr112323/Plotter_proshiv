"""``.inkflow`` project archive save/open (ZIP: manifest.json + settings + PDFs)."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError

from backend import __version__
from backend.app.core.config import content_disposition
from backend.app.core.settings_store import get_settings_store
from backend.app.models.common import CurrentDocuments, ProjectManifest
from backend.app.services.document_store import get_document_store

router = APIRouter(prefix="/project", tags=["project"])


class OpenProjectResponse(BaseModel):
    manifest: ProjectManifest
    documents: CurrentDocuments


@router.get("/download")
async def download_project(name: Annotated[str, Query(max_length=120)] = "Без названия") -> StreamingResponse:
    store = get_document_store()
    current = store.get_current()
    settings = get_settings_store().get()
    now = datetime.now(UTC)
    present_roles = [role for role, doc in (("blank", current.blank), ("filled", current.filled)) if doc]

    manifest = ProjectManifest(
        app_version=__version__,
        name=name.strip() or "Без названия",
        created_at=now,
        updated_at=now,
        documents=present_roles,  # type: ignore[arg-type]
        settings=settings,
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", manifest.model_dump_json(indent=2))
        archive.writestr("blocks.json", "[]\n")
        for role, doc in (("blank", current.blank), ("filled", current.filled)):
            if doc is None:
                continue
            pdf_path = store.get_pdf_path(doc.document_id)
            if pdf_path and pdf_path.is_file():
                archive.write(pdf_path, f"documents/{role}.pdf")
    buffer.seek(0)
    safe_name = "".join(ch if ch.isalnum() or ch in " -_." else "_" for ch in name).strip() or "project"
    headers = {"Content-Disposition": content_disposition(f"{safe_name}.inkflow")}
    return StreamingResponse(buffer, media_type="application/zip", headers=headers)


@router.post("/open", response_model=OpenProjectResponse)
async def open_project(file: Annotated[UploadFile, File()]) -> OpenProjectResponse:
    raw = await file.read()
    await file.close()
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        raise HTTPException(
            status_code=422, detail="Файл не является проектом .inkflow (ZIP-архив повреждён)"
        )

    try:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as archive:
            names = set(archive.namelist())
            if "manifest.json" not in names:
                raise HTTPException(status_code=422, detail="В архиве отсутствует manifest.json")
            manifest = ProjectManifest.model_validate_json(archive.read("manifest.json"))
            # Guard against zip-slip: we never extract paths directly, only known member names.
            get_settings_store().save(manifest.settings)
            store = get_document_store()
            for role in ("blank", "filled"):
                member = f"documents/{role}.pdf"
                if member in names:
                    tmp = store.make_temp_pdf_path(f"restore_{role}")
                    tmp.write_bytes(archive.read(member))
                    try:
                        store.register_pdf(tmp, role, f"{role}.pdf")  # type: ignore[arg-type]
                    finally:
                        tmp.unlink(missing_ok=True)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail=f"Некорректный manifest.json: {exc.error_count()} ошибок"
        ) from exc
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=422, detail="Архив проекта повреждён") from exc

    return OpenProjectResponse(manifest=manifest, documents=get_document_store().get_current())
