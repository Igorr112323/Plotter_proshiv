"""Unified ``DocumentBlock`` pipeline models (backward-compatible with Stage 2 analysis)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.services.baseline_gravity.config import AutoFitMode
from backend.app.services.handwriting.models import Point2
from backend.app.services.pdf_analyzer.models import BlockKind, HandwritingBlock

SourceMode = Literal["synthesize", "vectorize", "skip"]
LabelRole = Literal["legend", "diagram"]


def default_source_mode(kind: BlockKind | str) -> SourceMode:
    return "vectorize" if kind == "callout_drawing" else "synthesize"


class DocumentBlock(BaseModel):
    """One extracted handwriting block flowing through OCR -> edit -> gravity -> SVG/.inkflow."""

    model_config = ConfigDict(extra="ignore")

    id: str
    page_index: int = 0
    kind: BlockKind
    bbox_mm: tuple[float, float, float, float]
    line_id: str | None = None
    cell_id: str | None = None
    section_id: str | None = None
    row_in_section: int | None = None
    column_in_cell: int | None = None
    label_role: LabelRole | None = None

    # Source selection & OCR / manual proofreading state
    source_mode: SourceMode = "synthesize"
    ocr_text: str = ""
    ocr_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    ocr_provider: str | None = None
    text: str = ""
    rendered_text: str = ""
    is_user_edited: bool = False

    # Gravity geometry (all mm, page top-left origin; float = rule_y - x_baseline_y)
    target_baseline_mm: float | None = None
    rule_y_mm: float | None = None
    measured_source_baseline_mm: float | None = None
    measured_float_mm: float | None = None
    applied_shift_mm: float = 0.0
    baseline_override_mm: float | None = Field(default=None, ge=-0.5, le=2.0)
    measured_tilt_deg: float = 0.0
    shelf_y_mm: float | None = None
    auto_fit_mode: AutoFitMode = "section_flow"

    # Layout diagnostics
    computed_x_height_mm: float | None = None
    applied_squeeze: float = 1.0
    overflow_warning: bool = False
    collision_warning: bool = False

    # Output single-line vector strokes (page mm) & source ink area
    strokes_mm: list[list[Point2]] = Field(default_factory=list)
    ink_area_mm2: float = 0.0
    vectorized_at: str | None = None
    rendered_with_profile_id: str | None = None

    @property
    def crop_url(self) -> str:
        return f"/api/ocr/blocks/{self.id}/crop?page_index={self.page_index}"

    @classmethod
    def from_analysis_block(
        cls,
        blk: HandwritingBlock,
        *,
        page_index: int = 0,
        rule_y_mm: float | None = None,
    ) -> DocumentBlock:
        measured_base = None
        if blk.lines:
            bases = [ln.baseline_y_mm for ln in blk.lines if ln.baseline_y_mm is not None]
            if bases:
                measured_base = float(bases[0]) if blk.kind == "lined_text" else sum(bases) / len(bases)
        measured_float = blk.float_above_baseline_mm
        if measured_float is None and rule_y_mm is not None and measured_base is not None:
            measured_float = rule_y_mm - measured_base
        return cls(
            id=blk.id,
            page_index=page_index,
            kind=blk.kind,
            bbox_mm=blk.bbox_mm,
            line_id=blk.line_id,
            cell_id=blk.cell_id,
            section_id=blk.section_id,
            source_mode=default_source_mode(blk.kind),
            text=blk.text or "",
            rule_y_mm=rule_y_mm,
            measured_source_baseline_mm=measured_base,
            measured_float_mm=measured_float,
            strokes_mm=blk.strokes_mm if blk.kind == "callout_drawing" else [],
            ink_area_mm2=blk.ink_area_mm2,
        )


class DocumentPagePipeline(BaseModel):
    """All unified blocks + gravity output for a single page."""

    model_config = ConfigDict(extra="ignore")

    page_index: int
    analysis_id: str
    width_mm: float
    height_mm: float
    blocks: list[DocumentBlock] = Field(default_factory=list)
    revision: int = 0
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def block_map(self) -> dict[str, DocumentBlock]:
        return {b.id: b for b in self.blocks}

    @property
    def warnings_count(self) -> int:
        return sum(1 for b in self.blocks if b.overflow_warning or b.collision_warning)

    @property
    def strokes_mm(self) -> list[list[Point2]]:
        out: list[list[Point2]] = []
        for b in self.blocks:
            if b.source_mode != "skip":
                out.extend(b.strokes_mm)
        return out
