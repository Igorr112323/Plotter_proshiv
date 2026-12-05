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
    return get_settings_store().update(patch)


@router.post("/reset", response_model=AppSettings)
async def reset_settings() -> AppSettings:
    return get_settings_store().reset()
