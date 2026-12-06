"""Stage 4 unified page pipeline REST API (build / inspect / edit block / rebuild / reset)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.app.api.routes.ocr import _render_block_crop
from backend.app.services.baseline_gravity.config import AutoFitMode
from backend.app.services.baseline_gravity.engine import get_pipeline_engine
from backend.app.services.baseline_gravity.models import DocumentPagePipeline, SourceMode
from backend.app.services.baseline_gravity.store import get_pipeline_store
from backend.app.services.handwriting.sheet_synthesis import get_handwriting_session
from backend.app.services.ocr.models import OcrRunRequest
from backend.app.services.ocr.settings_store import get_ocr_service
from backend.app.services.pdf_analyzer.store import get_analysis_store

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


class PipelineBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_index: int = Field(default=0, ge=0, le=199)
    run_ocr: bool = False
    force: bool = False


class BlockPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, max_length=4000)
    source_mode: SourceMode | None = None
    auto_fit_mode: AutoFitMode | None = None
    baseline_override_mm: float | None = Field(default=None, ge=-0.5, le=2.0)
    clear_baseline_override: bool = False
    mark_user_edited: bool = True
    # Re-apply OCR / KRN preset to this block; requires force_overwrite when is_user_edited=True
    apply_ocr: bool = False
    force_overwrite: bool = False
    rebuild: bool = True


class PipelineResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False


class PipelineSummaryResponse(BaseModel):
    pages: list[int]
    analysis_id: str | None
    use_pipeline: bool


def _translate_engine_error(exc: Exception) -> HTTPException:
    if isinstance(exc, IndexError):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=409, detail=str(exc))


@router.post("/build", response_model=DocumentPagePipeline)
async def build_pipeline(req: PipelineBuildRequest) -> DocumentPagePipeline:
    analysis = get_analysis_store().get_current()
    if analysis is None:
        raise HTTPException(status_code=409, detail="Сначала загрузите PDF и выполните анализ страницы")
    if req.page_index >= len(analysis.pages):
        raise HTTPException(status_code=404, detail="Страница вне диапазона анализа")
    store = get_pipeline_store()
    existing = store.get_page(req.page_index)
    engine = get_pipeline_engine()
    try:
        if existing is not None and req.force:
            if any(b.is_user_edited for b in existing.blocks):
                # force=True on build resets layout from analysis while keeping user edits via
                # build_fresh_page's _LAYOUT_PRESERVE_FIELDS; explicit reset clears edits instead.
                pass
            engine.build_fresh_page(req.page_index)
        page = engine.ensure_page(req.page_index)
    except (ValueError, IndexError) as exc:
        raise _translate_engine_error(exc) from exc
    if req.run_ocr:
        get_ocr_service().run(OcrRunRequest(scope="page", page_index=req.page_index, rebuild=True))
        page = store.get_page(req.page_index) or page
    return page


@router.get("", response_model=PipelineSummaryResponse)
async def pipeline_summary() -> PipelineSummaryResponse:
    ana = get_analysis_store().get_current()
    return PipelineSummaryResponse(
        pages=get_pipeline_store().list_pages(),
        analysis_id=ana.analysis_id if ana is not None else None,
        use_pipeline=get_handwriting_session().use_pipeline,
    )


@router.get("/pages/{page_index}", response_model=DocumentPagePipeline)
async def get_pipeline_page(
    page_index: int,
    create: Annotated[bool, Query()] = True,
) -> DocumentPagePipeline:
    page = get_pipeline_store().get_page(page_index)
    if page is not None:
        return page
    if not create:
        raise HTTPException(status_code=404, detail="Пайплайн страницы ещё не построен")
    try:
        return get_pipeline_engine().ensure_page(page_index)
    except (ValueError, IndexError) as exc:
        raise _translate_engine_error(exc) from exc


@router.patch("/pages/{page_index}/blocks/{block_id}", response_model=DocumentPagePipeline)
async def patch_pipeline_block(
    page_index: int,
    block_id: str,
    patch: BlockPatchRequest,
) -> DocumentPagePipeline:
    store = get_pipeline_store()
    engine = get_pipeline_engine()
    try:
        page = store.get_page(page_index) or engine.ensure_page(page_index)
    except (ValueError, IndexError) as exc:
        raise _translate_engine_error(exc) from exc
    block = page.block_map().get(block_id)
    if block is None:
        raise HTTPException(status_code=404, detail=f"Блок {block_id} не найден на странице")

    if patch.apply_ocr:
        if block.is_user_edited and not patch.force_overwrite:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Блок отредактирован вручную. Повторное распознавание перезапишет правку — "
                    "подтвердите force_overwrite=true."
                ),
            )
        get_ocr_service().run(
            OcrRunRequest(
                scope="block",
                page_index=page_index,
                block_ids=[block_id],
                force_overwrite=patch.force_overwrite,
                rebuild=patch.rebuild,
            )
        )
        page = store.get_page(page_index) or page
        block = page.block_map()[block_id]

    if patch.source_mode is not None and patch.source_mode != block.source_mode:
        block.source_mode = patch.source_mode
    if patch.auto_fit_mode is not None and patch.auto_fit_mode != block.auto_fit_mode:
        block.auto_fit_mode = patch.auto_fit_mode
    if patch.clear_baseline_override:
        if block.baseline_override_mm is not None:
            block.baseline_override_mm = None
    elif patch.baseline_override_mm is not None and patch.baseline_override_mm != block.baseline_override_mm:
        block.baseline_override_mm = patch.baseline_override_mm
    if patch.text is not None and patch.text != block.text:
        block.text = patch.text
        if patch.mark_user_edited:
            block.is_user_edited = True

    if not patch.rebuild:
        store.update_block(page_index, block)
        return store.get_page(page_index) or page
    # get_page() returns a deep copy: persist in-memory mutations before rebuild_page re-reads it
    store.set_page(page, persist=False)
    try:
        return engine.rebuild_page(page_index)
    except (ValueError, IndexError) as exc:
        raise _translate_engine_error(exc) from exc


@router.post("/pages/{page_index}/rebuild", response_model=DocumentPagePipeline)
async def rebuild_pipeline_page(page_index: int) -> DocumentPagePipeline:
    try:
        return get_pipeline_engine().rebuild_page(page_index)
    except (ValueError, IndexError) as exc:
        raise _translate_engine_error(exc) from exc


@router.post("/pages/{page_index}/reset", response_model=DocumentPagePipeline)
async def reset_pipeline_page(
    page_index: int, req: PipelineResetRequest | None = None
) -> DocumentPagePipeline:
    store = get_pipeline_store()
    existing = store.get_page(page_index)
    force = bool(req and req.force)
    if existing is not None and not force:
        edited = [b.id for b in existing.blocks if b.is_user_edited]
        if edited:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"На странице есть ручные правки ({len(edited)} блок.). "
                    "Сброс удалит их — подтвердите force=true."
                ),
            )
    ana = get_analysis_store().get_current()
    if ana is None:
        raise HTTPException(status_code=409, detail="Нет результатов анализа для сброса страницы")
    # Drop cached page so build_fresh_page starts clean without preserved user edits
    store.clear_page(page_index)
    try:
        return get_pipeline_engine().rebuild_page(page_index)
    except (ValueError, IndexError) as exc:
        raise _translate_engine_error(exc) from exc


@router.get("/pages/{page_index}/blocks/{block_id}/crop", response_class=Response)
async def get_pipeline_block_crop(
    page_index: int,
    block_id: str,
    pad_mm: Annotated[float | None, Query(ge=0.0, le=15.0)] = None,
) -> Response:
    return _render_block_crop(page_index, block_id, pad_mm)


@router.get("/blocks/{page_index}/{block_id}/crop", response_class=Response, include_in_schema=False)
async def get_pipeline_block_crop_legacy(
    page_index: int,
    block_id: str,
    pad_mm: Annotated[float | None, Query(ge=0.0, le=15.0)] = None,
) -> Response:
    return _render_block_crop(page_index, block_id, pad_mm)
