"""Stage 4 OCR/HTR REST API: non-secret settings, key vault, connection test, runs & crops."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response

from backend.app.services.ocr.base import PROTOCOL_PRESETS, OcrError
from backend.app.services.ocr.cache import get_ocr_cache
from backend.app.services.ocr.crops import encode_block_crop_png, load_aligned_source
from backend.app.services.ocr.models import (
    OcrRunRequest,
    OcrRunResponse,
    OcrSettingsPublic,
    OcrSettingsUpdate,
    OcrTestRequest,
    OcrTestResponse,
)
from backend.app.services.ocr.settings_store import (
    cancel_active_ocr,
    get_ocr_service,
    get_ocr_settings_store,
)
from backend.app.services.ocr.vault import get_key_vault
from backend.app.services.pdf_analyzer.store import get_analysis_store

router = APIRouter(prefix="/ocr", tags=["ocr"])


@router.get("/settings", response_model=OcrSettingsPublic)
async def read_ocr_settings() -> OcrSettingsPublic:
    return get_ocr_settings_store().public()


@router.patch("/settings", response_model=OcrSettingsPublic)
async def update_ocr_settings(patch: OcrSettingsUpdate) -> OcrSettingsPublic:
    return get_ocr_settings_store().update(patch)


@router.get("/presets")
async def list_ocr_presets() -> dict[str, object]:
    vault = get_key_vault()
    return {
        "presets": [asdict(p) for p in PROTOCOL_PRESETS.values()],
        "providers": [
            {
                "id": "manual_edit",
                "label_ru": "Ручная вычитка / эталон КРН-2.1",
                "offline": True,
                "available": True,
                "description_ru": (
                    "Без сети: эталон КРН-2.1 подставляется автоматически, остальное — вручную."
                ),
            },
            {
                "id": "vision_api",
                "label_ru": "Vision API (облако / локальный сервер)",
                "offline": False,
                "available": True,
                "description_ru": "OpenAI-совместимый API, Gemini или Anthropic по выровненным кропам.",
            },
            {
                "id": "direct_vectorize",
                "label_ru": "Прямая векторизация оригинала",
                "offline": True,
                "available": True,
                "description_ru": (
                    "Скелет оригинальных чернил с точечным соединением разрывов на линейке ≤ 0,45 мм."
                ),
            },
            {
                "id": "local_htr",
                "label_ru": "Локальная HTR-модель",
                "offline": True,
                "available": False,
                "description_ru": "Не входит в .exe (onnxruntime/torch добавили бы сотни МБ).",
            },
        ],
        "vault_backend": vault.backend,
        "vault_warning": (
            None
            if vault.backend == "dpapi"
            else (
                "Windows DPAPI недоступен в этой ОС: используется резервное обфусцированное "
                "хранилище с правами 0600. Это НЕ шифрование DPAPI — на Windows ключ защищается "
                "через CryptProtectData."
            )
        ),
    }


@router.post("/test", response_model=OcrTestResponse)
async def test_ocr_connection(req: OcrTestRequest) -> OcrTestResponse:
    return get_ocr_service().test_connection(req)


@router.post("/run", response_model=OcrRunResponse)
async def run_ocr(req: OcrRunRequest) -> OcrRunResponse:
    return get_ocr_service().run(req)


@router.post("/cancel")
async def cancel_ocr() -> dict[str, object]:
    cancelled = cancel_active_ocr()
    return {
        "cancelled": cancelled,
        "message": (
            "Запрошена отмена распознавания" if cancelled else "Нет активного распознавания для отмены"
        ),
    }


@router.delete("/cache")
async def clear_ocr_cache() -> dict[str, object]:
    removed = get_ocr_cache().clear()
    return {"removed": removed, "cached_entries": get_ocr_cache().count()}


def _render_block_crop(page_index: int, block_id: str, pad_mm: float | None) -> Response:
    from backend.app.services.baseline_gravity.engine import get_pipeline_engine
    from backend.app.services.baseline_gravity.store import get_pipeline_store

    analysis = get_analysis_store().get_current()
    if analysis is None:
        raise HTTPException(status_code=409, detail="Сначала выполните анализ заполненного PDF")
    if page_index < 0 or page_index >= len(analysis.pages):
        raise HTTPException(status_code=404, detail=f"Страница {page_index + 1} не найдена")
    page = get_pipeline_store().get_page(page_index)
    if page is None:
        try:
            page = get_pipeline_engine().ensure_page(page_index)
        except (ValueError, IndexError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    block = page.block_map().get(block_id)
    if block is None:
        raise HTTPException(status_code=404, detail=f"Блок {block_id} не найден на странице")
    source = load_aligned_source(analysis, page_index)
    if source is None:
        raise HTTPException(status_code=409, detail="Нет выровненного изображения заполненного PDF")
    try:
        png = encode_block_crop_png(block, source, page.width_mm, page.height_mm, pad_mm=pad_mm)
    except (OcrError, RuntimeError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/blocks/{block_id}/crop", response_class=Response)
async def get_ocr_block_crop(
    block_id: str,
    page_index: Annotated[int, Query(ge=0, le=199)] = 0,
    pad_mm: Annotated[float | None, Query(ge=0.0, le=15.0)] = None,
) -> Response:
    return _render_block_crop(page_index, block_id, pad_mm)
