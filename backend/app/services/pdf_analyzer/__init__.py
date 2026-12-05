"""Stage 2 PDF layout analyzer & handwriting segmentation/vectorization."""

from backend.app.services.pdf_analyzer.models import (
    AnalysisOptions,
    BlockKind,
    DetectedLine,
    DetectedTable,
    DocumentAnalysis,
    HandwritingBlock,
    PageAnalysis,
    RectMm,
)
from backend.app.services.pdf_analyzer.pipeline import analyze_documents

__all__ = [
    "AnalysisOptions",
    "BlockKind",
    "DetectedLine",
    "DetectedTable",
    "DocumentAnalysis",
    "HandwritingBlock",
    "PageAnalysis",
    "RectMm",
    "analyze_documents",
]
