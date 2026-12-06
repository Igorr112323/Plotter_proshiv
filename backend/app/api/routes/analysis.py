"""Stage 2 PDF layout & handwriting analysis endpoints."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from backend.app.services.document_store import get_document_store
from backend.app.services.pdf_analyzer.models import AnalysisOptions, DocumentAnalysis
from backend.app.services.pdf_analyzer.pipeline import analyze_documents
from backend.app.services.pdf_analyzer.store import get_analysis_store

router = APIRouter(prefix="/analysis", tags=["analysis"])


def _run_current_analysis(options: AnalysisOptions) -> DocumentAnalysis:
    docs = get_document_store()
    current = docs.get_current()
    blank_path = docs.get_pdf_path(current.blank.document_id) if current.blank else None
    filled_path = docs.get_pdf_path(current.filled.document_id) if current.filled else None
    try:
        result = analyze_documents(
            blank_path,
            filled_path,
            blank_document_id=current.blank.document_id if current.blank else None,
            filled_document_id=current.filled.document_id if current.filled else None,
            options=options,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Re-map already-built pipeline pages onto fresh geometry (user edits preserved by geo key)
    from backend.app.services.baseline_gravity.engine import get_pipeline_engine
    from backend.app.services.baseline_gravity.store import get_pipeline_store

    engine = get_pipeline_engine()
    for p in get_pipeline_store().list_pages():
        if 0 <= p < len(result.pages):
            try:
                engine.build_fresh_page(p)
                engine.rebuild_page(p)
            except (ValueError, IndexError):
                continue
    return result


@router.post("/run", response_model=DocumentAnalysis)
async def run_analysis(options: AnalysisOptions | None = None) -> DocumentAnalysis:
    return await asyncio.to_thread(_run_current_analysis, options or AnalysisOptions())


@router.get("/current", response_model=DocumentAnalysis | None)
async def get_current_analysis() -> DocumentAnalysis | None:
    return get_analysis_store().get_current()


@router.post("/{analysis_id}/exclusions", response_model=DocumentAnalysis)
async def update_exclusions(analysis_id: str, options: AnalysisOptions) -> DocumentAnalysis:
    store = get_analysis_store()
    if store.get(analysis_id) is None:
        raise HTTPException(status_code=404, detail="Анализ не найден")
    return await asyncio.to_thread(_run_current_analysis, options)


@router.get("/{analysis_id}/artifact/{kind}/{page_index}.png")
async def get_analysis_artifact(analysis_id: str, kind: str, page_index: int) -> FileResponse:
    path = get_analysis_store().get_artifact_path(analysis_id, kind, page_index)
    if path is None:
        raise HTTPException(status_code=404, detail="Артефакт анализа не найден")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})
