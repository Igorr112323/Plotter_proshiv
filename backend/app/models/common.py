"""Shared API schemas. Distances are always millimetres unless suffixed otherwise."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from backend.app.services.baseline_gravity.config import (
    BaselineGravityConfig,
    BaselineGravityUpdate,
)


class PageFormat(BaseModel):
    """Physical page dimensions in mm (top-left origin)."""

    width_mm: float = Field(default=210.0, gt=10, le=2000)
    height_mm: float = Field(default=297.0, gt=10, le=2000)
    name: str = "A4"


ThemeMode = Literal["light", "dark", "system"]
InkPreset = Literal["ballpoint_blue", "gel_navy", "violet", "black"]
DocumentRole = Literal["blank", "filled"]


LEGACY_GRAVITY_FIELDS: tuple[str, ...] = (
    "snap_to_baseline",
    "baseline_offset_mm",
    "baseline_jitter_mm",
    "auto_fit_line_height",
)


class AppSettings(BaseModel):
    """Persisted user preferences & plotter safe-zone defaults.

    ``gravity`` is the single source of truth for baseline placement; the four flat
    ``snap_to_baseline / baseline_offset_mm / ...`` mirrors exist only for read compatibility.
    Never store API keys here — ``AppSettings`` is embedded into ``.inkflow`` manifests.
    """

    model_config = ConfigDict(extra="ignore")

    theme: ThemeMode = "light"
    page: PageFormat = Field(default_factory=PageFormat)
    clip_top_mm: float = Field(default=20.0, ge=0.0, le=80.0)
    margin_left_mm: float = Field(default=5.0, ge=0.0, le=50.0)
    margin_right_mm: float = Field(default=5.0, ge=0.0, le=50.0)
    margin_bottom_mm: float = Field(default=8.0, ge=0.0, le=50.0)
    ink_preset: InkPreset = "ballpoint_blue"
    gravity: BaselineGravityConfig = Field(default_factory=BaselineGravityConfig)
    show_left_sidebar: bool = True
    show_inspector: bool = True

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_gravity(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if "gravity" not in out:
            legacy: dict[str, Any] = {}
            if "snap_to_baseline" in out:
                legacy["enabled"] = out["snap_to_baseline"]
            if "baseline_offset_mm" in out:
                legacy["baseline_offset_mm"] = out["baseline_offset_mm"]
            if "float_above_line_mm" in out:
                legacy["baseline_offset_mm"] = out["float_above_line_mm"]
            if "baseline_jitter_mm" in out:
                legacy["baseline_jitter_mm"] = out["baseline_jitter_mm"]
            if "auto_fit_line_height" in out:
                legacy["auto_fit_height"] = out["auto_fit_line_height"]
            if legacy:
                out["gravity"] = BaselineGravityConfig.model_validate(legacy).model_dump()
        return out

    @computed_field  # type: ignore[prop-decorator]
    @property
    def snap_to_baseline(self) -> bool:
        return self.gravity.enabled

    @computed_field  # type: ignore[prop-decorator]
    @property
    def baseline_offset_mm(self) -> float:
        return self.gravity.baseline_offset_mm

    @computed_field  # type: ignore[prop-decorator]
    @property
    def baseline_jitter_mm(self) -> float:
        return self.gravity.baseline_jitter_mm

    @computed_field  # type: ignore[prop-decorator]
    @property
    def auto_fit_line_height(self) -> bool:
        return self.gravity.auto_fit_height

    def canonical_dump(self) -> dict[str, Any]:
        """Persisted representation without computed legacy mirrors."""
        return self.model_dump(mode="json", exclude=set(LEGACY_GRAVITY_FIELDS))


class AppSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: ThemeMode | None = None
    page: PageFormat | None = None
    clip_top_mm: float | None = Field(default=None, ge=0.0, le=80.0)
    margin_left_mm: float | None = Field(default=None, ge=0.0, le=50.0)
    margin_right_mm: float | None = Field(default=None, ge=0.0, le=50.0)
    margin_bottom_mm: float | None = Field(default=None, ge=0.0, le=50.0)
    ink_preset: InkPreset | None = None
    gravity: BaselineGravityUpdate | None = None
    # Legacy Stage 1-3 flat gravity keys (mapped onto ``gravity``)
    snap_to_baseline: bool | None = None
    baseline_offset_mm: float | None = Field(default=None, ge=-0.5, le=2.0)
    baseline_jitter_mm: float | None = Field(default=None, ge=0.0, le=0.4)
    auto_fit_line_height: bool | None = None
    show_left_sidebar: bool | None = None
    show_inspector: bool | None = None

    def merge_into(self, current: AppSettings) -> AppSettings:
        data = current.canonical_dump()
        gravity = current.gravity.model_dump()
        if self.snap_to_baseline is not None:
            gravity["enabled"] = self.snap_to_baseline
        if self.baseline_offset_mm is not None:
            gravity["baseline_offset_mm"] = self.baseline_offset_mm
        if self.baseline_jitter_mm is not None:
            gravity["baseline_jitter_mm"] = self.baseline_jitter_mm
        if self.auto_fit_line_height is not None:
            gravity["auto_fit_height"] = self.auto_fit_line_height
        if self.gravity is not None:
            gravity.update(self.gravity.model_dump(exclude_none=True))
        data["gravity"] = gravity
        for key, value in self.model_dump(
            exclude_none=True, exclude={"gravity", *LEGACY_GRAVITY_FIELDS}
        ).items():
            data[key] = value
        return AppSettings.model_validate(data)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    app_name: str
    version: str
    platform: str
    python_version: str
    frozen: bool
    timestamp: datetime
    capabilities: dict[str, str | bool]


class SystemInfo(BaseModel):
    app_name: str
    version: str
    data_dir: str
    frontend_dist: str
    frontend_built: bool
    libraries: dict[str, str]


class DocumentPageInfo(BaseModel):
    page_index: int
    width_mm: float
    height_mm: float
    rotation: int
    text_chars: int
    underscore_spans: int
    image_count: int
    drawing_count: int
    is_raster_scan: bool
    preview_url: str


class DocumentInfo(BaseModel):
    document_id: str
    role: DocumentRole
    filename: str
    size_bytes: int
    page_count: int
    page_formats: list[str]
    pages: list[DocumentPageInfo]
    uploaded_at: datetime


class CurrentDocuments(BaseModel):
    blank: DocumentInfo | None = None
    filled: DocumentInfo | None = None


class ProjectManifest(BaseModel):
    format: Literal["inkflow-project"] = "inkflow-project"
    format_version: int = 1
    app_version: str
    name: str
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentRole] = Field(default_factory=list)
    settings: AppSettings
