"""Human StrokePack v2 schema: real single-line human handwriting bases.

Coordinate system matches ``GlyphSet``: baseline ``y = 0``, x-height top ``y = -1``,
Y axis points down, ``1.0 unit = x_height_mm``. All built-in packs are de-slanted to 0°
inherent stem slant so ``StyleParams.slant_deg`` controls every author uniformly.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.services.handwriting.models import AnchorType, Point2

CYR_UPPER = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
CYR_LOWER = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
DIGITS = "0123456789"
KRN_PUNCT = " .,;:!?()[]«»\"'—–-+=*/%°№×"
REQUIRED_KRN_CHARS: str = CYR_UPPER + CYR_LOWER + DIGITS + KRN_PUNCT.replace(" ", "")

PenPreset = Literal["fine", "ballpoint", "gel", "fineliner"]

PEN_PRESETS: dict[str, dict[str, Any]] = {
    "pdf_ballpoint": {"label_ru": "Ручка как в PDF", "pen_width_mm": 0.21, "ink_opacity": 0.88},
    "fine": {"label_ru": "Тонкая игла", "pen_width_mm": 0.22, "ink_opacity": 0.90},
    "ballpoint": {"label_ru": "Шариковая", "pen_width_mm": 0.27, "ink_opacity": 0.92},
    "gel": {"label_ru": "Гелевая", "pen_width_mm": 0.38, "ink_opacity": 0.94},
    "fineliner": {"label_ru": "Линер", "pen_width_mm": 0.45, "ink_opacity": 0.96},
}
DEFAULT_INK_COLOR = "#1D3C96"
DEFAULT_PEN_WIDTH_MM = 0.27


def resolve_pen_params(
    pen_preset: str | None,
    pen_width_mm: float | None,
    ink_opacity: float | None,
    *,
    fields_set: set[str] | frozenset[str] = (),
) -> tuple[str, float, float]:
    """Resolve (preset_id, width_mm, opacity); explicit width/opacity beat preset defaults."""
    preset = pen_preset if pen_preset in PEN_PRESETS else "ballpoint"
    defaults = PEN_PRESETS[preset]
    width = float(pen_width_mm) if pen_width_mm is not None else float(defaults["pen_width_mm"])
    if "pen_preset" in fields_set and "pen_width_mm" not in fields_set:
        width = float(defaults["pen_width_mm"])
    opacity = float(ink_opacity) if ink_opacity is not None else float(defaults["ink_opacity"])
    if "pen_preset" in fields_set and "ink_opacity" not in fields_set:
        opacity = float(defaults["ink_opacity"])
    return preset, width, opacity


def resolve_effective_pen(
    profile: Any | None = None,
    *,
    pen_preset: str | None = None,
    pen_width_mm: float | None = None,
    ink_color: str | None = None,
    ink_opacity: float | None = None,
    fields_set: set[str] | frozenset[str] = (),
) -> tuple[str, float, str, float]:
    """Merge profile pen defaults with explicitly supplied request fields.

    Returns ``(preset_id, pen_width_mm, ink_color, ink_opacity)``. Unset request fields inherit
    from ``profile``; an explicit ``pen_preset`` without explicit ``pen_width_mm`` applies that
    preset's physical tip width.
    """
    prof_preset = (
        profile.pen_preset if profile is not None and profile.pen_preset in PEN_PRESETS else "ballpoint"
    )
    preset = pen_preset if "pen_preset" in fields_set and pen_preset in PEN_PRESETS else prof_preset
    defaults = PEN_PRESETS[preset]
    if "pen_width_mm" in fields_set and pen_width_mm is not None:
        width = float(pen_width_mm)
    elif "pen_preset" in fields_set or profile is None:
        width = float(defaults["pen_width_mm"])
    else:
        width = float(profile.pen_width_mm)
    if "ink_opacity" in fields_set and ink_opacity is not None:
        opacity = float(ink_opacity)
    else:
        opacity = float(defaults["ink_opacity"])
    color = (
        str(ink_color)
        if "ink_color" in fields_set and ink_color
        else (str(profile.ink_color) if profile is not None and profile.ink_color else "#1D3C96")
    )
    return preset, width, color, opacity


class PackAllograph(BaseModel):
    model_config = ConfigDict(extra="forbid")

    """One real single-line variant of a character in normalized x-height units."""

    id: str
    advance: float = Field(gt=0.02, description="Normalized advance width (×x-height)")
    natural_h: float = Field(
        default=1.0, ge=0.5, le=2.5, description="Body height above baseline relative to pack x-height"
    )
    entry: Point2 = (0.0, 0.0)
    exit: Point2 = (0.0, 0.0)
    entry_type: AnchorType = AnchorType.BOTTOM
    exit_type: AnchorType = AnchorType.BOTTOM
    entry_tangent: Point2 = (0.7, -0.7)
    exit_tangent: Point2 = (0.9, -0.4)
    ligature_allowed: bool = True
    # Main strokes (in writing order); each stroke is [(x, y), ...] with >= 2 points
    strokes: list[list[Point2]] = Field(default_factory=list)
    # Post-pass strokes (diacritics й/ё, detached crossbars) drawn after the whole word body
    post: list[list[Point2]] = Field(default_factory=list)
    closed_loops: list[int] = Field(default_factory=list)
    # Cached ink x-extent (min_x, max_x) in normalized units — computed once on first layout
    bbox_x: tuple[float, float] | None = None


class PackInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pack_id: str
    name_ru: str
    pack_category: Literal["cursive", "semi_print", "drafting"] = "semi_print"
    author: str = ""
    source_format: str = "ttf"
    source_url: str = ""
    license: str = "OFL-1.1"
    license_file: str = ""
    builtin: bool = True
    connected: bool = True
    inherent_slant_deg: float = 0.0
    cap_height: float = 1.7
    ascender_height: float = 1.65
    descender_depth: float = 0.65
    mean_advance: float = 0.8
    coverage: int = 0
    missing_required: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    description_ru: str = ""

    @model_validator(mode="before")
    @classmethod
    def classify_legacy_builtin(cls, value: Any) -> Any:
        # Old NPZ headers lack categories; do not relabel arbitrary user imports as cursive.
        if isinstance(value, dict) and "pack_category" not in value:
            value = dict(value)
            if value.get("builtin", True):
                if value.get("pack_id") in {"propis", "scan_student"}:
                    value["pack_category"] = "cursive"
                elif value.get("pack_id") in {"gost_a", "gost_b"}:
                    value["pack_category"] = "drafting"
        return value


class StrokePack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["inkflow-strokepack"] = "inkflow-strokepack"
    version: int = 2
    info: PackInfo
    glyphs: dict[str, list[PackAllograph]]

    def coverage_of(self, chars: str = REQUIRED_KRN_CHARS) -> tuple[int, list[str]]:
        missing = [ch for ch in chars if ch not in self.glyphs or not self.glyphs[ch]]
        return len(chars) - len(missing), missing
