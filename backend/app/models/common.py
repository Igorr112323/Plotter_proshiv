"""Shared API schemas. Distances are always millimetres unless suffixed otherwise."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PageFormat(BaseModel):
    """Physical page dimensions in mm (top-left origin)."""

    width_mm: float = Field(default=210.0, gt=10, le=2000)
    height_mm: float = Field(default=297.0, gt=10, le=2000)
    name: str = "A4"


ThemeMode = Literal["light", "dark", "system"]
InkPreset = Literal["ballpoint_blue", "gel_navy", "violet", "black"]
DocumentRole = Literal["blank", "filled"]


class AppSettings(BaseModel):
    """Persisted user preferences & plotter safe-zone defaults."""

    model_config = ConfigDict(extra="ignore")

    theme: ThemeMode = "light"
    page: PageFormat = Field(default_factory=PageFormat)
    clip_top_mm: float = Field(default=20.0, ge=0.0, le=80.0)
    margin_left_mm: float = Field(default=5.0, ge=0.0, le=50.0)
    margin_right_mm: float = Field(default=5.0, ge=0.0, le=50.0)
    margin_bottom_mm: float = Field(default=8.0, ge=0.0, le=50.0)
    ink_preset: InkPreset = "ballpoint_blue"
    snap_to_baseline: bool = True
    baseline_offset_mm: float = Field(default=0.15, ge=-0.5, le=2.0)
    baseline_jitter_mm: float = Field(default=0.12, ge=0.0, le=0.4)
    auto_fit_line_height: bool = True
    show_left_sidebar: bool = True
    show_inspector: bool = True


class AppSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: ThemeMode | None = None
    page: PageFormat | None = None
    clip_top_mm: float | None = Field(default=None, ge=0.0, le=80.0)
    margin_left_mm: float | None = Field(default=None, ge=0.0, le=50.0)
    margin_right_mm: float | None = Field(default=None, ge=0.0, le=50.0)
    margin_bottom_mm: float | None = Field(default=None, ge=0.0, le=50.0)
    ink_preset: InkPreset | None = None
    snap_to_baseline: bool | None = None
    baseline_offset_mm: float | None = Field(default=None, ge=-0.5, le=2.0)
    baseline_jitter_mm: float | None = Field(default=None, ge=0.0, le=0.4)
    auto_fit_line_height: bool | None = None
    show_left_sidebar: bool | None = None
    show_inspector: bool | None = None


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
