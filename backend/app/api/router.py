"""Root API router mounted at ``/api``."""

from fastapi import APIRouter

from backend.app.api.routes import (
    analysis,
    documents,
    exports,
    handwriting,
    handwriting_packs,
    health,
    ocr,
    pipeline,
    plotter,
    project,
    settings,
    worksheet,
)

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(settings.router)
api_router.include_router(documents.router)
api_router.include_router(project.router)
api_router.include_router(analysis.router)
api_router.include_router(handwriting.router)
api_router.include_router(handwriting_packs.router)
api_router.include_router(worksheet.router)
api_router.include_router(ocr.router)
api_router.include_router(pipeline.router)
api_router.include_router(plotter.router)
api_router.include_router(exports.router)
