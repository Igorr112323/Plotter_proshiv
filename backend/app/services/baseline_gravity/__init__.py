"""Stage 4 Baseline Gravity: single config, modal baseline detection, unified document blocks."""

from backend.app.services.baseline_gravity.config import (
    DEFAULT_BASELINE_OFFSET_MM,
    DEFAULT_SOURCE_FLOAT_MM,
    AutoFitMode,
    BaselineGravityConfig,
    BaselineGravityUpdate,
    TableAlignMode,
    fit_x_height_mm,
    legacy_float_view,
    resolve_offset_mm,
)
from backend.app.services.baseline_gravity.models import (
    DocumentBlock,
    DocumentPagePipeline,
    SourceMode,
    default_source_mode,
)

__all__ = [
    "DEFAULT_BASELINE_OFFSET_MM",
    "DEFAULT_SOURCE_FLOAT_MM",
    "AutoFitMode",
    "BaselineGravityConfig",
    "BaselineGravityUpdate",
    "DocumentBlock",
    "DocumentPagePipeline",
    "SourceMode",
    "TableAlignMode",
    "default_source_mode",
    "fit_x_height_mm",
    "legacy_float_view",
    "resolve_offset_mm",
]
