"""Document-level Baseline Gravity configuration — single source of truth for line placement.

Replaces the Stage 3 split between ``AppSettings.baseline_offset_mm`` (+0.15 mm) and the demo
panel ``float_above_line_mm`` (+1.15 mm source defect). Legacy payloads are accepted on read.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TableAlignMode = Literal["virtual_grid", "match_source_y", "bottom_gravity"]
AutoFitMode = Literal["section_flow", "per_line"]

DEFAULT_BASELINE_OFFSET_MM = 0.15
# Measured x-baseline «парение» of the KRN-2.1 filled sample when gravity is switched off.
DEFAULT_SOURCE_FLOAT_MM = 1.143


class BaselineGravityConfig(BaseModel):
    """Single document-wide configuration for placing handwriting onto printed lines/shelves."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    baseline_offset_mm: float = Field(
        default=DEFAULT_BASELINE_OFFSET_MM,
        ge=-0.5,
        le=2.0,
        description="Насколько x-baseline стоит выше печатной линейки «___» (хвосты р,у,д идут ниже)",
    )
    baseline_jitter_mm: float = Field(default=0.12, ge=0.0, le=0.4)
    auto_fit_height: bool = True
    line_fill_ratio: float = Field(
        default=0.35,
        ge=0.22,
        le=0.48,
        description="Целевое отношение x-height к шагу строки (5.69 мм -> ~1.99 мм)",
    )
    auto_squeeze_min: float = Field(default=0.78, ge=0.60, le=1.0)
    deskew_line: bool = False
    table_align_mode: TableAlignMode = "virtual_grid"
    table_padding_mm: float = Field(default=2.5, ge=1.0, le=6.0)
    table_sync_rows: bool = True

    @model_validator(mode="before")
    @classmethod
    def _accept_legacy_keys(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if "enabled" not in out and "snap_to_baseline" in out:
            out["enabled"] = bool(out.pop("snap_to_baseline"))
        if "auto_fit_height" not in out and "auto_fit_line_height" in out:
            out["auto_fit_height"] = bool(out.pop("auto_fit_line_height"))
        if "baseline_offset_mm" not in out and "float_above_line_mm" in out:
            out["baseline_offset_mm"] = float(out.pop("float_above_line_mm"))
        return out

    @classmethod
    def from_legacy_float(cls, value: float | None) -> BaselineGravityConfig:
        """Map a legacy demo ``float_above_line_mm`` onto the unified config.

        ``None`` or the historical Stage 3 default ``1.15`` means "not customised" -> +0.15 mm.
        """
        cfg = cls()
        if value is not None and abs(value - 1.15) > 1e-6:
            cfg = cls(baseline_offset_mm=max(-0.5, min(2.0, float(value))))
        return cfg


class BaselineGravityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    baseline_offset_mm: float | None = Field(default=None, ge=-0.5, le=2.0)
    baseline_jitter_mm: float | None = Field(default=None, ge=0.0, le=0.4)
    auto_fit_height: bool | None = None
    line_fill_ratio: float | None = Field(default=None, ge=0.22, le=0.48)
    auto_squeeze_min: float | None = Field(default=None, ge=0.60, le=1.0)
    deskew_line: bool | None = None
    table_align_mode: TableAlignMode | None = None
    table_padding_mm: float | None = Field(default=None, ge=1.0, le=6.0)
    table_sync_rows: bool | None = None


def resolve_offset_mm(
    cfg: BaselineGravityConfig,
    override_mm: float | None = None,
    *,
    measured_float_mm: float | None = None,
) -> float:
    """Effective distance from printed rule up to x-baseline for one block/line."""
    if not cfg.enabled:
        return measured_float_mm if measured_float_mm is not None else DEFAULT_SOURCE_FLOAT_MM
    return override_mm if override_mm is not None else cfg.baseline_offset_mm


def fit_x_height_mm(
    line_pitch_mm: float,
    cfg: BaselineGravityConfig,
    *,
    profile_x_height_mm: float | None = None,
) -> float:
    """Choose x-height so 5.69 mm KRN rows stay in 1.75..2.05 mm without asc/desc collisions.

    Normalised glyph library: lowercase body ~[-1.04, 0], ascenders ~[-2.09, 0],
    descenders ~[0, +1.06]. Keeping ``(2.09 + 1.06) * xh <= pitch - 0.22`` prevents the
    vertical band of row ``i+1`` ascenders from touching row ``i`` descenders on tight grids.
    """
    pitch = max(3.2, float(line_pitch_mm))
    target = pitch * cfg.line_fill_ratio
    if not cfg.auto_fit_height and profile_x_height_mm is not None:
        target = float(profile_x_height_mm)
    if cfg.auto_fit_height:
        band_cap = (pitch - 0.12) / 3.04
        target = min(target, max(1.35, band_cap))
    return max(1.1, min(3.2, target))


def legacy_float_view(cfg: BaselineGravityConfig) -> float:
    """Compatibility read-only mirror for old Stage 3 clients (``float_above_line_mm``)."""
    return cfg.baseline_offset_mm if cfg.enabled else DEFAULT_SOURCE_FLOAT_MM
