"""Stage 3 handwriting API: profiles, anti-collision generation, synthesis & KRN demo sheet."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError

from backend.app.core.config import content_disposition
from backend.app.core.settings_store import get_settings_store
from backend.app.models.common import AppSettingsUpdate
from backend.app.services.baseline_gravity.config import (
    BaselineGravityConfig,
    BaselineGravityUpdate,
    legacy_float_view,
)
from backend.app.services.baseline_gravity.store import get_pipeline_store
from backend.app.services.handwriting.models import (
    SIGNATURE_CHARS,
    STYLE_BOUNDS,
    STYLE_DESCRIPTIONS_RU,
    CommitProfileRequest,
    DemoSheetRequest,
    DemoSheetResponse,
    GenerateProfileRequest,
    GenerateProfileResponse,
    HandwritingProfile,
    ProfileBackup,
    ProfileListResponse,
    ProfilePatchRequest,
    ProfileStatus,
    ProfileUsageEntry,
    RenderTextRequest,
    RenderTextResponse,
    RestoreBackupResponse,
    StyleParams,
)
from backend.app.services.handwriting.pack_models import (
    PEN_PRESETS,
    resolve_effective_pen,
    resolve_pen_params,
)
from backend.app.services.handwriting.registry import (
    ARCHETYPES,
    ProfileLockedError,
    get_profile_registry,
)
from backend.app.services.handwriting.sheet_synthesis import (
    activate_profile,
    ensure_active_profile,
    get_handwriting_session,
    render_demo_sheet,
)
from backend.app.services.handwriting.synthesizer import get_synthesizer

router = APIRouter(prefix="/handwriting", tags=["handwriting"])


class HandwritingStateResponse(BaseModel):
    active_profile_id: str | None
    active_profile: HandwritingProfile | None
    demo_enabled: bool
    use_pipeline: bool
    has_pipeline_page: bool
    include_table: bool
    gravity: BaselineGravityConfig
    float_above_line_mm: float
    ink_color: str
    pen_width_mm: float
    pen_preset: str
    ink_opacity: float
    pen_presets: dict[str, dict[str, Any]]
    style_bounds: dict[str, tuple[float, float]]
    style_defaults: dict[str, float]
    style_descriptions_ru: dict[str, str]
    archetypes: list[dict[str, str]]
    signature_chars: list[str]
    allograph_options: dict[str, list[dict[str, str]]]


class DemoStatePatch(BaseModel):
    model_config = {"extra": "forbid"}

    active_profile_id: str | None = None
    demo_enabled: bool | None = None
    use_pipeline: bool | None = None
    include_table: bool | None = None
    gravity: BaselineGravityUpdate | None = None
    float_above_line_mm: float | None = Field(default=None, ge=-0.5, le=2.5)
    ink_color: str | None = None
    pen_width_mm: float | None = Field(default=None, gt=0.05, le=1.5)
    pen_preset: str | None = None
    ink_opacity: float | None = Field(default=None, ge=0.3, le=1.0)
    project_name: str | None = None


@router.get("/state", response_model=HandwritingStateResponse)
async def get_state(ensure_profile: Annotated[bool, Query()] = False) -> HandwritingStateResponse:
    reg = get_profile_registry()
    session = get_handwriting_session()
    gravity = get_settings_store().get().gravity
    active = (
        ensure_active_profile()
        if ensure_profile
        else (reg.get(session.active_profile_id) if session.active_profile_id else None)
    )
    lib = get_synthesizer().lib
    options: dict[str, list[dict[str, str]]] = {}
    for ch in SIGNATURE_CHARS:
        entry = lib.get(ch)
        if entry is not None:
            options[ch] = [{"id": a.id, "label": a.label} for a in entry.allographs]
    return HandwritingStateResponse(
        active_profile_id=active.id if active else None,
        active_profile=active,
        demo_enabled=session.demo_enabled,
        use_pipeline=session.use_pipeline,
        has_pipeline_page=get_pipeline_store().get_page(0) is not None,
        include_table=session.include_table,
        gravity=gravity,
        float_above_line_mm=legacy_float_view(gravity),
        ink_color=session.ink_color,
        pen_width_mm=session.pen_width_mm,
        pen_preset=session.pen_preset,
        ink_opacity=session.ink_opacity,
        pen_presets=PEN_PRESETS,
        style_bounds=STYLE_BOUNDS,
        style_defaults=StyleParams().model_dump(),
        style_descriptions_ru=STYLE_DESCRIPTIONS_RU,
        archetypes=[{"id": a.key, "label": a.label_ru} for a in ARCHETYPES.values()],
        signature_chars=list(SIGNATURE_CHARS),
        allograph_options=options,
    )


@router.patch("/state", response_model=HandwritingStateResponse)
async def patch_state(patch: DemoStatePatch) -> HandwritingStateResponse:
    session = get_handwriting_session()
    if patch.active_profile_id is not None:
        try:
            activate_profile(patch.active_profile_id, commit=False)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Почерк не найден") from exc
        if session.use_pipeline:
            from backend.app.services.baseline_gravity.engine import rebuild_existing_pipeline_pages

            rebuild_existing_pipeline_pages()
    if patch.demo_enabled is not None:
        session.demo_enabled = patch.demo_enabled
        if patch.demo_enabled:
            session.use_pipeline = False
            ensure_active_profile()
    if patch.use_pipeline is not None:
        session.use_pipeline = patch.use_pipeline
    if patch.include_table is not None:
        session.include_table = patch.include_table
    if patch.gravity is not None or patch.float_above_line_mm is not None:
        legacy_offset = min(2.0, patch.float_above_line_mm) if patch.float_above_line_mm is not None else None
        get_settings_store().update(
            AppSettingsUpdate(
                gravity=patch.gravity,
                baseline_offset_mm=legacy_offset,
                snap_to_baseline=True if legacy_offset is not None else None,
            )
        )
        if session.use_pipeline:
            from backend.app.services.baseline_gravity.engine import rebuild_existing_pipeline_pages

            rebuild_existing_pipeline_pages()
    if patch.ink_color is not None:
        session.ink_color = patch.ink_color
    if patch.pen_preset is not None or patch.pen_width_mm is not None or patch.ink_opacity is not None:
        if patch.pen_preset is not None and patch.pen_preset not in PEN_PRESETS:
            raise HTTPException(status_code=422, detail=f"Неизвестный пресет ручки: {patch.pen_preset}")
        preset, width, opacity = resolve_pen_params(
            patch.pen_preset or session.pen_preset,
            patch.pen_width_mm if patch.pen_width_mm is not None else session.pen_width_mm,
            patch.ink_opacity if patch.ink_opacity is not None else session.ink_opacity,
            fields_set=patch.model_fields_set,
        )
        session.pen_preset = preset
        session.pen_width_mm = width
        session.ink_opacity = opacity
    if patch.project_name is not None:
        session.project_name = patch.project_name.strip() or "Без названия"
    return await get_state(ensure_profile=False)


@router.get("/profiles", response_model=ProfileListResponse)
async def list_profiles(
    status: Annotated[ProfileStatus | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    tag: Annotated[str | None, Query(max_length=60)] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProfileListResponse:
    return get_profile_registry().list_profiles(
        status=status, search=search, tag=tag, limit=limit, offset=offset
    )


@router.post("/profiles/generate", response_model=GenerateProfileResponse)
async def generate_profile(req: GenerateProfileRequest | None = None) -> GenerateProfileResponse:
    resp = get_profile_registry().generate(req)
    # New unique hand becomes the active draft immediately (committed only on apply/save/export)
    session = get_handwriting_session()
    # Geometry changes with the new profile; document ink remains independent.
    session.active_profile_id = resp.profile.id
    return resp


@router.get("/profiles/{profile_id}", response_model=HandwritingProfile)
async def get_profile(profile_id: str) -> HandwritingProfile:
    p = get_profile_registry().get(profile_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Почерк не найден")
    return p


@router.post("/profiles/{profile_id}/commit", response_model=HandwritingProfile)
async def commit_profile(profile_id: str, req: CommitProfileRequest | None = None) -> HandwritingProfile:
    req = req or CommitProfileRequest()
    session = get_handwriting_session()
    if req.project_name == "Без названия" and session.project_name != "Без названия":
        req.project_name = session.project_name
    try:
        return activate_profile(profile_id, commit=True, pages_count=req.pages_count)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Почерк не найден") from exc


@router.post("/profiles/{profile_id}/fork", response_model=HandwritingProfile)
async def fork_profile(profile_id: str) -> HandwritingProfile:
    child = get_profile_registry().fork(profile_id)
    if child is None:
        raise HTTPException(status_code=404, detail="Почерк не найден")
    get_handwriting_session().active_profile_id = child.id
    return child


@router.patch("/profiles/{profile_id}", response_model=HandwritingProfile)
async def patch_profile(profile_id: str, patch: ProfilePatchRequest) -> HandwritingProfile:
    try:
        updated = get_profile_registry().patch(profile_id, patch)
    except ProfileLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Почерк не найден")
    return updated


@router.delete("/profiles/{profile_id}")
async def delete_profile(profile_id: str, hard: Annotated[bool, Query()] = False) -> dict[str, str]:
    try:
        result = get_profile_registry().delete(profile_id, hard=hard)
    except ProfileLockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Почерк не найден")
    session = get_handwriting_session()
    if session.active_profile_id == profile_id and result == "deleted":
        session.active_profile_id = None
    return {"id": profile_id, "result": result}


@router.get("/profiles/{profile_id}/usage", response_model=list[ProfileUsageEntry])
async def profile_usage(
    profile_id: str, limit: Annotated[int, Query(ge=1, le=500)] = 50
) -> list[ProfileUsageEntry]:
    if get_profile_registry().get(profile_id) is None:
        raise HTTPException(status_code=404, detail="Почерк не найден")
    return get_profile_registry().usage(profile_id, limit=limit)


def _resolve_render_profile(req: RenderTextRequest | DemoSheetRequest) -> HandwritingProfile:
    if req.profile is not None:
        return req.profile
    if req.profile_id is not None:
        p = get_profile_registry().get(req.profile_id)
        if p is None:
            raise HTTPException(status_code=404, detail="Почерк не найден")
        return p
    return ensure_active_profile()


def _with_document_pen(req: RenderTextRequest | DemoSheetRequest) -> RenderTextRequest | DemoSheetRequest:
    """Inherit missing pen fields from the document session, never from the selected writer."""
    session = get_handwriting_session()
    names = ("pen_preset", "pen_width_mm", "ink_color", "ink_opacity")
    missing = {name: getattr(session, name) for name in names if name not in req.model_fields_set}
    return req.model_copy(update=missing)


@router.post("/render", response_model=RenderTextResponse)
async def render_text(req: RenderTextRequest) -> RenderTextResponse:
    profile = _resolve_render_profile(req)
    req = _with_document_pen(req)
    if req.style_override:
        merged = profile.style.model_dump()
        merged.update(req.style_override)
        try:
            profile = profile.model_copy(update={"style": StyleParams.model_validate(merged)})
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    from backend.app.services.handwriting.continuous_word import ContinuousWordError

    try:
        return get_synthesizer().render(profile, req)
    except ContinuousWordError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/preview-demo-sheet", response_model=DemoSheetResponse)
async def preview_demo_sheet(
    req: DemoSheetRequest,
    activate: Annotated[bool, Query(description="Показать штрихи на листе редактора")] = True,
) -> DemoSheetResponse:
    profile = _resolve_render_profile(req)
    req = _with_document_pen(req)
    session = get_handwriting_session()
    if activate:
        session.demo_enabled = True
        session.use_pipeline = False
        session.active_profile_id = profile.id
        session.include_table = req.include_table
        if req.gravity is not None:
            try:
                cfg = BaselineGravityConfig.model_validate(req.gravity)
            except ValidationError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            get_settings_store().update(AppSettingsUpdate(gravity=BaselineGravityUpdate(**cfg.model_dump())))
        elif req.float_above_line_mm is not None:
            get_settings_store().update(
                AppSettingsUpdate(baseline_offset_mm=min(2.0, req.float_above_line_mm), snap_to_baseline=True)
            )
        preset, pen_w, ink_col, pen_op = resolve_effective_pen(
            profile,
            pen_preset=req.pen_preset,
            pen_width_mm=req.pen_width_mm,
            ink_color=req.ink_color,
            ink_opacity=req.ink_opacity,
            fields_set=req.model_fields_set,
        )
        session.ink_color = ink_col
        session.pen_preset = preset
        session.pen_width_mm = pen_w
        session.ink_opacity = pen_op
        session.seed_salt = req.seed_salt
    return render_demo_sheet(profile, req)


@router.get("/backup", response_model=ProfileBackup)
async def backup_profiles(download: Annotated[bool, Query()] = False) -> Any:
    backup = get_profile_registry().backup()
    if not download:
        return backup
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    return Response(
        content=backup.model_dump_json(indent=2).encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": content_disposition(f"inkflow-profiles-{stamp}.json")},
    )


@router.post("/restore", response_model=RestoreBackupResponse)
async def restore_profiles(
    backup: ProfileBackup,
    mode: Annotated[Literal["merge", "replace"], Query()] = "merge",
) -> RestoreBackupResponse:
    result = get_profile_registry().restore(backup, replace=(mode == "replace"))
    session = get_handwriting_session()
    if session.active_profile_id and get_profile_registry().get(session.active_profile_id) is None:
        session.active_profile_id = None
    return result


@router.post("/match-photo")
async def match_photo(
    file: Annotated[UploadFile, File()], top_k: Annotated[int, Form(ge=1, le=3)] = 3
) -> dict:
    from fastapi.concurrency import run_in_threadpool

    from backend.app.handwriting.photo_matcher import extract_photo_style_features, match_saved_profiles

    try:
        data = await file.read(20 * 1024 * 1024 + 1)
        features = await run_in_threadpool(extract_photo_style_features, data)
        return await run_in_threadpool(match_saved_profiles, features, get_profile_registry(), top_k)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()


@router.post("/clone-from-photo")
async def clone_photo(
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(min_length=1, max_length=120)],
    base_pack_id: Annotated[str, Form()] = "",
) -> dict:
    from fastapi.concurrency import run_in_threadpool

    from backend.app.handwriting.photo_matcher import clone_style_from_photo, extract_photo_style_features

    try:
        data = await file.read(20 * 1024 * 1024 + 1)
        features = await run_in_threadpool(extract_photo_style_features, data)
        return await run_in_threadpool(
            clone_style_from_photo, features, name, get_profile_registry(), base_pack_id or None
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()


@router.post("/profiles/{profile_id}/select-reuse")
async def select_reuse(profile_id: str) -> dict:
    reg = get_profile_registry()
    profile = reg.commit(profile_id, CommitProfileRequest(action="explicit_reuse"))
    if profile is None:
        raise HTTPException(status_code=404, detail="Почерк не найден")
    activate_profile(profile_id, commit=False)
    return {"profile": profile, "explicit_reuse": True}
