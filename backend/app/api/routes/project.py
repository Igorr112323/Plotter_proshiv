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
from backend.app.models.common import LEGACY_GRAVITY_FIELDS, CurrentDocuments, ProjectManifest
from backend.app.models.editor import EditorDocument, EditorSaveRequest
from backend.app.services.baseline_gravity.config import (
    BaselineGravityConfig,
    legacy_float_view,
)
from backend.app.services.baseline_gravity.store import get_pipeline_store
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
    use_pipeline: bool = False
    pipeline_pages: list[int] = []
    editor: EditorDocument | None = None


@router.get("/download")
async def download_project(name: Annotated[str, Query(max_length=120)] = "Без названия") -> StreamingResponse:
    return _download_project(name)


@router.post("/download-with-editor")
async def download_with_editor(body: EditorSaveRequest) -> StreamingResponse:
    return _download_project(body.name, body.editor)


def _download_project(name: str, editor: EditorDocument | None = None) -> StreamingResponse:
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
        format_version=3 if editor else 1,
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
        "version": 2,
        "active_profile_id": active.id if active else None,
        "profile": json.loads(active.model_dump_json()) if active else None,
        "demo_enabled": session.demo_enabled,
        "use_pipeline": session.use_pipeline,
        "include_table": session.include_table,
        "float_above_line_mm": legacy_float_view(settings.gravity),
        "ink_color": session.ink_color,
        "pen_width_mm": session.pen_width_mm,
        "seed_salt": session.seed_salt,
    }
    extra_blocks = [
        {"page_index": page_idx, "request": json.loads(req.model_dump_json())}
        for page_idx, reqs in session.extra_blocks.items()
        for req in reqs
    ]
    blocks_payload = {
        "version": 2,
        "extra_blocks": extra_blocks,
        "pipeline_pages": get_pipeline_store().export_payload(),
    }
    manifest_dict = manifest.model_dump(mode="json", exclude={"settings": set(LEGACY_GRAVITY_FIELDS)})

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest_dict, ensure_ascii=False, indent=2))
        if editor is not None:
            archive.writestr("editor.json", editor.model_dump_json(exclude_none=True, indent=2))
            ids = {
                layer.profileId
                for page in editor.pages
                for layer in page.layers
                if getattr(layer, "type", None) == "text" and layer.profileId
            }
            saved_profiles = [p.model_dump(mode="json") for pid in sorted(ids) if (p := reg.get(pid))]
            archive.writestr("editor_profiles.json", json.dumps(saved_profiles, ensure_ascii=False, indent=2))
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
            manifest_raw = json.loads(archive.read("manifest.json"))
            manifest = ProjectManifest.model_validate(manifest_raw)
            settings_had_gravity = isinstance(manifest_raw.get("settings"), dict) and (
                "gravity" in manifest_raw["settings"]
            )
            editor = (
                EditorDocument.model_validate_json(archive.read("editor.json"))
                if "editor.json" in names
                else None
            )
            editor_profiles = (
                [
                    HandwritingProfile.model_validate(p)
                    for p in json.loads(archive.read("editor_profiles.json"))
                ]
                if "editor_profiles.json" in names
                else []
            )
            hw_data = json.loads(archive.read("handwriting.json")) if "handwriting.json" in names else None
            blocks_data = json.loads(archive.read("blocks.json")) if "blocks.json" in names else []
            restored_profile = (
                HandwritingProfile.model_validate(hw_data["profile"])
                if isinstance(hw_data, dict) and hw_data.get("profile")
                else None
            )
            if isinstance(blocks_data, list):
                extra_raw = blocks_data
                pipeline_raw: list[dict] = []
            elif isinstance(blocks_data, dict):
                extra_raw = blocks_data.get("extra_blocks", [])
                pipeline_raw = blocks_data.get("pipeline_pages", [])
            else:
                extra_raw, pipeline_raw = [], []
            restored_blocks = [
                (int(b["page_index"]), RenderTextRequest.model_validate(b["request"])) for b in extra_raw
            ]
            if not settings_had_gravity and isinstance(hw_data, dict) and "float_above_line_mm" in hw_data:
                legacy_val = hw_data.get("float_above_line_mm")
                migrated = BaselineGravityConfig.from_legacy_float(
                    float(legacy_val) if legacy_val is not None else None
                )
                # Preserve explicit offset/auto-fit from manifest while migrating demo float
                merged_g = manifest.settings.gravity.model_dump()
                merged_g["baseline_offset_mm"] = migrated.baseline_offset_mm
                manifest = manifest.model_copy(
                    update={
                        "settings": manifest.settings.model_copy(
                            update={"gravity": BaselineGravityConfig.model_validate(merged_g)}
                        )
                    }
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
    pipeline_store = get_pipeline_store()
    pipeline_store.clear()
    restored_page_count = pipeline_store.import_payload(pipeline_raw) if pipeline_raw else 0
    session = get_handwriting_session()
    session.project_name = manifest.name
    if editor_profiles:
        get_profile_registry().restore(backup=ProfileBackup(profiles=editor_profiles), replace=False)
    if restored_profile is not None:
        get_profile_registry().restore(backup=ProfileBackup(profiles=[restored_profile]), replace=False)
        session.active_profile_id = restored_profile.id
        session.demo_enabled = bool(hw_data.get("demo_enabled", False))
        session.include_table = bool(hw_data.get("include_table", True))
        session.ink_color = str(hw_data.get("ink_color", "#1E3F99"))
        session.pen_width_mm = float(hw_data.get("pen_width_mm", 0.36))
        session.seed_salt = int(hw_data.get("seed_salt", 0))
    if isinstance(hw_data, dict) and "use_pipeline" in hw_data:
        session.use_pipeline = bool(hw_data["use_pipeline"])
    else:
        session.use_pipeline = restored_page_count > 0
    for page_idx, req in restored_blocks:
        session.extra_blocks.setdefault(page_idx, []).append(req)

    return OpenProjectResponse(
        manifest=manifest,
        documents=get_document_store().get_current(),
        active_profile_id=session.active_profile_id,
        demo_enabled=session.demo_enabled,
        use_pipeline=session.use_pipeline,
        pipeline_pages=pipeline_store.list_pages(),
        editor=editor,
    )
