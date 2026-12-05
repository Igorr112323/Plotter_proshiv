"""Health-check and runtime diagnostics."""

from __future__ import annotations

import platform
from datetime import UTC, datetime

import cv2
import fitz
import numpy as np
from fastapi import APIRouter

from backend import __version__
from backend.app.core.config import (
    APP_NAME,
    get_frontend_dist,
    get_settings,
    is_frozen,
)
from backend.app.models.common import HealthResponse, SystemInfo

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        app_name=APP_NAME,
        version=__version__,
        platform=platform.system(),
        python_version=platform.python_version(),
        frozen=is_frozen(),
        timestamp=datetime.now(UTC),
        capabilities={
            "pdf_engine": "PyMuPDF",
            "opencv": True,
            "virtual_simulator": True,
            "hardware_plotter": "driver_stub_ready",
            "ui_language": "ru",
            "units": "mm",
        },
    )


@router.get("/system/info", response_model=SystemInfo)
async def system_info() -> SystemInfo:
    settings = get_settings()
    dist = get_frontend_dist()
    return SystemInfo(
        app_name=APP_NAME,
        version=__version__,
        data_dir=str(settings.data_dir),
        frontend_dist=str(dist),
        frontend_built=(dist / "index.html").is_file(),
        libraries={
            "pymupdf": getattr(fitz, "VersionBind", "unknown"),
            "opencv": cv2.__version__,
            "numpy": np.__version__,
        },
    )
