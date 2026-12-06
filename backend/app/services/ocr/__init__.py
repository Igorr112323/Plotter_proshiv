"""Stage 4 OCR/HTR providers: Vision API (httpx), manual/KRN preset, direct vectorize, HTR stub."""

from backend.app.services.ocr.base import PROTOCOL_PRESETS, OcrCancelledError, OcrError, OcrProvider
from backend.app.services.ocr.manual_edit import LocalHtrProvider, ManualEditProvider
from backend.app.services.ocr.models import (
    OcrBlockInput,
    OcrBlockResult,
    OcrRunRequest,
    OcrRunResponse,
    OcrSettings,
    OcrSettingsPublic,
    OcrSettingsUpdate,
    OcrTestRequest,
    OcrTestResponse,
)
from backend.app.services.ocr.vectorize import DirectVectorizeProvider, vectorize_ink_crop
from backend.app.services.ocr.vision_api import VisionApiProvider

__all__ = [
    "PROTOCOL_PRESETS",
    "DirectVectorizeProvider",
    "LocalHtrProvider",
    "ManualEditProvider",
    "OcrBlockInput",
    "OcrBlockResult",
    "OcrCancelledError",
    "OcrError",
    "OcrProvider",
    "OcrRunRequest",
    "OcrRunResponse",
    "OcrSettings",
    "OcrSettingsPublic",
    "OcrSettingsUpdate",
    "OcrTestRequest",
    "OcrTestResponse",
    "VisionApiProvider",
    "vectorize_ink_crop",
]
