"""User preferences & safe-zone settings endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from backend.app.core.settings_store import get_settings_store
from backend.app.models.common import AppSettings, AppSettingsUpdate

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=AppSettings)
async def read_settings() -> AppSettings:
    return get_settings_store().get()


@router.patch("", response_model=AppSettings)
async def update_settings(patch: AppSettingsUpdate) -> AppSettings:
    saved = get_settings_store().update(patch)
    if "gravity" in patch.model_fields_set and patch.gravity is not None:
        from backend.app.services.baseline_gravity.engine import rebuild_existing_pipeline_pages

        rebuild_existing_pipeline_pages()
    return saved


@router.post("/reset", response_model=AppSettings)
async def reset_settings() -> AppSettings:
    fresh = get_settings_store().reset()
    from backend.app.services.baseline_gravity.engine import rebuild_existing_pipeline_pages

    rebuild_existing_pipeline_pages()
    return fresh
