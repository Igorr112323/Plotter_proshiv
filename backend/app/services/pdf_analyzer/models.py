"""Schemas for PDF layout & handwriting analysis. All coordinates in mm (top-left origin)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

LineSource = Literal["underscore", "vector", "raster", "hybrid"]
BlockKind = Literal["lined_text", "table_text", "short_label", "callout_drawing"]
AnalysisMode = Literal["subtract_blank", "ink_color_fallback", "clean_blank"]

BBoxMm = tuple[float, float, float, float]  # (x0, y0, x1, y1)
PointMm = tuple[float, float]


class RectMm(BaseModel):
    """Axis-aligned exclusion / inclusion rectangle in mm."""

    x0: float
    y0: float
    x1: float
    y1: float


class AnalysisOptions(BaseModel):
    dpi: int = Field(default=200, ge=96, le=400)
    force_registration: bool = False
    exclusions: list[RectMm] = Field(default_factory=list)
    ink_hint: Literal["auto", "blue", "black"] = "auto"


class DetectedLine(BaseModel):
    id: str
    page_index: int
    x0_mm: float
    x1_mm: float
    y_bottom_mm: float
    source: LineSource
    sources: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    label_prefix: str | None = None
    section_id: str | None = None
    row_in_section: int = 0
    is_table_border: bool = False


class VirtualLine(BaseModel):
    x0_mm: float
    x1_mm: float
    y_bottom_mm: float
    row_index: int


class TableCell(BaseModel):
    id: str
    table_id: str
    row: int
    col: int
    bbox_mm: BBoxMm
    is_header: bool = False
    header_text: str | None = None
    virtual_lines: list[VirtualLine] = Field(default_factory=list)


class DetectedTable(BaseModel):
    id: str
    page_index: int
    bbox_mm: BBoxMm
    source: Literal["vector", "raster", "hybrid"]
    rows: int
    cols: int
    title: str | None = None
    cells: list[TableCell] = Field(default_factory=list)


class BlockLine(BaseModel):
    bbox_mm: BBoxMm
    baseline_y_mm: float | None = None
    target_line_id: str | None = None
    float_above_baseline_mm: float | None = None


class HandwritingBlock(BaseModel):
    id: str
    page_index: int
    kind: BlockKind
    bbox_mm: BBoxMm
    line_id: str | None = None
    cell_id: str | None = None
    section_id: str | None = None
    lines: list[BlockLine] = Field(default_factory=list)
    text: str = ""
    strokes_mm: list[list[PointMm]] = Field(default_factory=list)
    component_count: int = 0
    ink_area_mm2: float = 0.0
    float_above_baseline_mm: float | None = None
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)


class RegistrationResult(BaseModel):
    applied: bool = False
    method: Literal[
        "identity",
        "phase_translation",
        "orb_affine",
        "orb_ecc_affine",
        "orb_homography",
        "orb_ecc_homography",
        "failed_fallback_identity",
    ] = "identity"
    dx_mm: float = 0.0
    dy_mm: float = 0.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    rotation_deg: float = 0.0
    phase_response: float = 0.0
    inlier_ratio: float = 0.0
    correlation_before: float = 0.0
    correlation_after: float = 0.0
    matrix_filled_to_blank: list[list[float]] = Field(
        default_factory=lambda: [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    )
    elapsed_ms: float = 0.0


class SegmentationStats(BaseModel):
    mode: AnalysisMode
    ink_rgb: tuple[int, int, int] | None = None
    chromatic_ink: bool = False
    ink_pixels: int = 0
    ink_area_mm2: float = 0.0
    component_count: int = 0
    excluded_regions: int = 0


class PageAnalysis(BaseModel):
    page_index: int
    width_mm: float
    height_mm: float
    dpi: int
    lines: list[DetectedLine] = Field(default_factory=list)
    tables: list[DetectedTable] = Field(default_factory=list)
    blocks: list[HandwritingBlock] = Field(default_factory=list)
    dominant_line_step_mm: float | None = None
    registration: RegistrationResult | None = None
    segmentation: SegmentationStats
    artifacts: dict[str, str] = Field(default_factory=dict)


class AnalysisSummary(BaseModel):
    page_count: int = 0
    writing_lines: int = 0
    tables: int = 0
    table_cells: int = 0
    dominant_line_step_mm: float | None = None
    total_blocks: int = 0
    lined_text: int = 0
    table_text: int = 0
    short_label: int = 0
    callout_drawing: int = 0
    vectorized_polylines: int = 0
    mean_float_above_baseline_mm: float | None = None


class DocumentAnalysis(BaseModel):
    analysis_id: str
    created_at: datetime
    mode: AnalysisMode
    elapsed_ms: float
    blank_document_id: str | None = None
    filled_document_id: str | None = None
    pages: list[PageAnalysis] = Field(default_factory=list)
    summary: AnalysisSummary = Field(default_factory=AnalysisSummary)
