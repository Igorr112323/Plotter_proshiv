"""FastAPI application factory (ASGI ``app`` + SPA static hosting)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from backend import __version__
from backend.app.api.router import api_router
from backend.app.core.config import APP_NAME, get_frontend_dist, get_settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings().ensure_directories()
    # Pre-warm glyph JSON (1.66 MB) & synthesizer so the first interactive ↻/render stays <150 ms.
    from backend.app.services.handwriting.synthesizer import get_synthesizer

    get_synthesizer()
    yield


def create_app(frontend_dist: Path | None = None) -> FastAPI:
    dist = (frontend_dist or get_frontend_dist()).resolve()
    application = FastAPI(
        title=APP_NAME,
        version=__version__,
        description="Локальное ядро студии подготовки рукописных документов для XY-плоттера",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    # Same-origin in production (pywebview). Dev origins allowed for Vite / diagnostics.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8765",
            "http://127.0.0.1:8765",
        ],
        allow_origin_regex=r"https://[a-zA-Z0-9-]+\.e2b\.app",
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router)

    from backend.app.services.ocr.base import OcrError
    from backend.app.services.ocr.vault import get_key_vault

    @application.exception_handler(OcrError)
    async def ocr_error_handler(_request: Request, exc: OcrError) -> JSONResponse:
        # Defense-in-depth: never let an API key escape in an error payload, even if a remote
        # server echoed the Authorization header back in its error body.
        msg = exc.message_ru
        try:
            secret = get_key_vault().get_api_key()
        except Exception:  # noqa: BLE001 - error handler must never fail on vault I/O
            secret = None
        if secret and len(secret) >= 4:
            msg = msg.replace(secret, "***")
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": msg, "retryable": exc.retryable},
        )

    @application.exception_handler(404)
    async def not_found_handler(request: Request, exc: Exception) -> Response:
        if request.url.path.startswith("/api/"):
            detail = getattr(exc, "detail", None)
            if isinstance(detail, str) and detail and detail != "Not Found":
                return JSONResponse(status_code=404, content={"detail": detail})
            return JSONResponse(status_code=404, content={"detail": "Маршрут API не найден"})
        index_file = dist / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Frontend не собран. Выполните `npm run build` в папке frontend/ "
                "или запустите Vite dev-сервер."
            },
        )

    if dist.is_dir():
        assets_dir = dist / "assets"
        if assets_dir.is_dir():
            application.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @application.get("/", include_in_schema=False)
        async def spa_index() -> FileResponse:
            return FileResponse(dist / "index.html")

        @application.get("/{full_path:path}", include_in_schema=False, response_model=None)
        async def spa_fallback(full_path: str) -> Response:
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Маршрут API не найден"})
            candidate = (dist / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(dist):
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return application


app = create_app()
