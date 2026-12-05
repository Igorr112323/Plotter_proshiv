"""``.inkflow`` project archive save/open (ZIP: manifest.json + settings + handwriting + blocks + PDFs)."""

from __future__ import annotations

import io
import json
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
from backend.app.services.handwriting.models import (
    CommitProfileRequest,
    HandwritingProfile,
    ProfileBackup,
    RenderTextRequest,
)
from backend.app.services.handwriting.registry import get_profile_registry
from backend.app.services.handwriting.sheet_synthesis import (
    get_handwriting_session,
    reset_handwriting_session,
)

router = APIRouter(prefix="/project", tags=["project"])


class OpenProjectResponse(BaseModel):
    manifest: ProjectManifest
    documents: CurrentDocuments
    active_profile_id: str | None = None
    demo_enabled: bool = False


@router.get("/download")
async def download_project(name: Annotated[str, Query(max_length=120)] = "Без названия") -> StreamingResponse:
    store = get_document_store()
    current = store.get_current()
    settings = get_settings_store().get()
    now = datetime.now(UTC)
    present_roles = [role for role, doc in (("blank", current.blank), ("filled", current.filled)) if doc]
    clean_name = name.strip() or "Без названия"

    manifest = ProjectManifest(
        app_version=__version__,
        name=clean_name,
        created_at=now,
        updated_at=now,
        documents=present_roles,  # type: ignore[arg-type]
        settings=settings,
    )

    session = get_handwriting_session()
    session.project_name = clean_name
    reg = get_profile_registry()
    active = reg.get(session.active_profile_id) if session.active_profile_id else None
    if active is not None and active.status == "draft":
        # Saving a project commits the active draft so history reflects real usage
        active = reg.commit(
            active.id,
            CommitProfileRequest(project_name=clean_name, pages_count=1, action="save"),
        )
    hw_payload = {
        "version": 1,
        "active_profile_id": active.id if active else None,
        "profile": json.loads(active.model_dump_json()) if active else None,
        "demo_enabled": session.demo_enabled,
        "include_table": session.include_table,
        "float_above_line_mm": session.float_above_line_mm,
        "ink_color": session.ink_color,
        "pen_width_mm": session.pen_width_mm,
        "seed_salt": session.seed_salt,
    }
    blocks_payload = [
        {"page_index": page_idx, "request": json.loads(req.model_dump_json())}
        for page_idx, reqs in session.extra_blocks.items()
        for req in reqs
    ]

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", manifest.model_dump_json(indent=2))
        archive.writestr("handwriting.json", json.dumps(hw_payload, ensure_ascii=False, indent=2))
        archive.writestr("blocks.json", json.dumps(blocks_payload, ensure_ascii=False, indent=2) + "\n")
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
            hw_data = json.loads(archive.read("handwriting.json")) if "handwriting.json" in names else None
            blocks_data = json.loads(archive.read("blocks.json")) if "blocks.json" in names else []
            restored_profile = (
                HandwritingProfile.model_validate(hw_data["profile"])
                if isinstance(hw_data, dict) and hw_data.get("profile")
                else None
            )
            restored_blocks = (
                [(int(b["page_index"]), RenderTextRequest.model_validate(b["request"])) for b in blocks_data]
                if isinstance(blocks_data, list)
                else []
            )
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
    except (ValidationError, KeyError, ValueError, TypeError) as exc:
        detail = (
            f"Некорректные данные проекта: {exc.error_count()} ошибок"
            if isinstance(exc, ValidationError)
            else f"Некорректные данные проекта: {exc}"
        )
        raise HTTPException(status_code=422, detail=detail) from exc
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=422, detail="Архив проекта повреждён") from exc

    reset_handwriting_session()
    session = get_handwriting_session()
    session.project_name = manifest.name
    if restored_profile is not None:
        get_profile_registry().restore(backup=ProfileBackup(profiles=[restored_profile]), replace=False)
        session.active_profile_id = restored_profile.id
        session.demo_enabled = bool(hw_data.get("demo_enabled", False))
        session.include_table = bool(hw_data.get("include_table", True))
        session.float_above_line_mm = float(hw_data.get("float_above_line_mm", 1.15))
        session.ink_color = str(hw_data.get("ink_color", "#1E3F99"))
        session.pen_width_mm = float(hw_data.get("pen_width_mm", 0.36))
        session.seed_salt = int(hw_data.get("seed_salt", 0))
    for page_idx, req in restored_blocks:
        session.extra_blocks.setdefault(page_idx, []).append(req)

    return OpenProjectResponse(
        manifest=manifest,
        documents=get_document_store().get_current(),
        active_profile_id=session.active_profile_id,
        demo_enabled=session.demo_enabled,
    )
