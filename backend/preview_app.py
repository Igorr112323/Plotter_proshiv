"""Minimal offline preview backend for InkFlow Studio.

Read-only access to the user's existing "Мой почерк" profile and vector
handwriting synthesizer. No COM/serial, no G-code, no plotter, no settings,
no PDF/OCR, no profile creation or DB migration.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.app.core.config import get_frontend_dist, get_settings
from backend.app.services.handwriting.models import HandwritingProfile, RenderTextRequest
from backend.app.services.handwriting.pack_models import resolve_effective_pen
from backend.app.services.handwriting.pack_store import get_pack_store
from backend.app.services.handwriting.registry import ProfileRegistry
from backend.app.services.handwriting.synthesizer import HandwritingSynthesizer

logger = logging.getLogger("inkflow.preview")

TARGET_PROFILE_NAME = "Мой почерк"
PREVIEW_PAGE_WIDTH_MM = 170.0
PREVIEW_MAX_LINES = 40
PREVIEW_LINE_SPACING_MM = 9.0


class PreviewRenderRequest(BaseModel):
    text: str = Field(default="", max_length=4000)


class ProfileLookupResult(BaseModel):
    available: bool
    status: str
    message: str
    profile: HandwritingProfile | None = None


def get_preview_frontend_dist() -> Path:
    return get_frontend_dist().parent / "dist-preview"


def find_my_handwriting_profile(db_path: Path | None = None) -> ProfileLookupResult:
    """Read-only lookup of the single existing 'Мой почерк' profile.

    Never creates or migrates profiles.db, never invents a fallback profile.
    """
    path = db_path if db_path is not None else (get_settings().data_dir / "profiles.db")
    if not path.exists():
        return ProfileLookupResult(
            available=False,
            status="missing_profile",
            message="Профиль «Мой почерк» пока не подключён.",
        )

    uri = f"{path.resolve().as_uri()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return ProfileLookupResult(
            available=False,
            status="missing_profile",
            message="Не удалось открыть базу профилей для чтения.",
        )

    try:
        rows = conn.execute(
            "SELECT * FROM profiles WHERE name = ?",
            (TARGET_PROFILE_NAME,),
        ).fetchall()
    except sqlite3.Error:
        return ProfileLookupResult(
            available=False,
            status="missing_profile",
            message="Профиль «Мой почерк» пока не подключён.",
        )
    finally:
        conn.close()

    if not rows:
        return ProfileLookupResult(
            available=False,
            status="missing_profile",
            message="Профиль «Мой почерк» пока не подключён.",
        )
    if len(rows) > 1:
        return ProfileLookupResult(
            available=False,
            status="ambiguous_profile",
            message="Найдено несколько профилей с именем «Мой почерк». Оставьте один основной профиль.",
        )

    try:
        profile = ProfileRegistry._row_to_profile(rows[0])
    except (ValueError, KeyError, TypeError):
        return ProfileLookupResult(
            available=False,
            status="invalid_profile",
            message="Профиль «Мой почерк» повреждён и не может быть загружен.",
        )

    # Prevent silent fallback in HandwritingSynthesizer._v2_renderer()
    if profile.engine_version >= 2 and (
        not profile.base_pack_id or get_pack_store().get_pack(profile.base_pack_id) is None
    ):
            return ProfileLookupResult(
                available=False,
                status="missing_pack",
                message="Профиль «Мой почерк» найден, но его пакет траекторий не загружен.",
            )

    return ProfileLookupResult(
        available=True,
        status="ready",
        message="Профиль «Мой почерк» подключён.",
        profile=profile,
    )


def create_preview_app(
    *,
    db_path: Path | None = None,
    frontend_dist: Path | None = None,
) -> FastAPI:
    app = FastAPI(title="InkFlow — Предпросмотр", docs_url=None, redoc_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    synthesizer = HandwritingSynthesizer()

    @app.get("/api/preview/status")
    def preview_status() -> dict[str, Any]:
        lookup = find_my_handwriting_profile(db_path=db_path)
        pen_width_mm = 0.27
        ink_color = "#1D3C96"
        ink_opacity = 0.92
        if lookup.profile is not None:
            _, pen_width_mm, ink_color, ink_opacity = resolve_effective_pen(lookup.profile)
        return {
            "available": lookup.available,
            "status": lookup.status,
            "message": lookup.message,
            "profile_name": TARGET_PROFILE_NAME if lookup.available else None,
            "pen_width_mm": pen_width_mm,
            "ink_color": ink_color,
            "ink_opacity": ink_opacity,
        }

    @app.post("/api/preview/render")
    def preview_render(req: PreviewRenderRequest) -> JSONResponse:
        lookup = find_my_handwriting_profile(db_path=db_path)
        if not lookup.available or lookup.profile is None:
            return JSONResponse(
                status_code=200,
                content={
                    "available": False,
                    "status": lookup.status,
                    "message": lookup.message,
                    "strokes_mm": [],
                    "missing_chars": [],
                    "truncated": False,
                    "lines": 0,
                    "page_width_mm": PREVIEW_PAGE_WIDTH_MM,
                    "page_height_mm": 60.0,
                },
            )

        text = req.text
        _, pen_width_mm, ink_color, ink_opacity = resolve_effective_pen(lookup.profile)
        if not text.strip():
            return JSONResponse(
                status_code=200,
                content={
                    "available": True,
                    "status": "ready",
                    "message": "",
                    "strokes_mm": [],
                    "missing_chars": [],
                    "truncated": False,
                    "lines": 0,
                    "pen_width_mm": pen_width_mm,
                    "ink_color": ink_color,
                    "ink_opacity": ink_opacity,
                    "page_width_mm": PREVIEW_PAGE_WIDTH_MM,
                    "page_height_mm": 60.0,
                },
            )

        render_req = RenderTextRequest(
            profile_id=lookup.profile.id,
            text=text,
            max_width_mm=PREVIEW_PAGE_WIDTH_MM,
            max_lines=PREVIEW_MAX_LINES,
            line_spacing_mm=PREVIEW_LINE_SPACING_MM,
        )
        result = synthesizer.render(lookup.profile, render_req)
        max_y = 0.0
        for st in result.strokes_mm:
            for _, y in st:
                if y > max_y:
                    max_y = y
        page_height_mm = max(60.0, max_y + 12.0)

        return JSONResponse(
            status_code=200,
            content={
                "available": True,
                "status": "ready",
                "message": "",
                "strokes_mm": result.strokes_mm,
                "missing_chars": result.missing_chars,
                "truncated": result.truncated,
                "lines": len(result.lines),
                "pen_width_mm": pen_width_mm,
                "ink_color": ink_color,
                "ink_opacity": ink_opacity,
                "page_width_mm": PREVIEW_PAGE_WIDTH_MM,
                "page_height_mm": page_height_mm,
            },
        )

    dist = frontend_dist if frontend_dist is not None else get_preview_frontend_dist()
    if dist.is_dir():
        assets_dir = dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="preview-assets")

        @app.get("/")
        def serve_index() -> FileResponse:
            return FileResponse(dist / "preview.html")

    return app
