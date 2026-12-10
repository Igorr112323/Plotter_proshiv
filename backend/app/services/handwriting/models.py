"""Pydantic schemas for glyphs, HandwritingProfile (34 style params), synthesis & anti-collision."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

# ---------------------------------------------------------------------------
# Glyph JSON schema (shared with Stage 6 «Студия букв»)
# ---------------------------------------------------------------------------

Point2 = tuple[float, float]
CubicTuple = tuple[Point2, Point2, Point2, Point2]


class AnchorType(StrEnum):
    BOTTOM = "bottom"  # нижнее соединение на опорной строке (y=0)
    HOOK = "hook"  # нижнее с левым нижним крючком (л, м, я)
    UPPER = "upper"  # верхнее/среднее соединение (после о, в, б, с, е)
    TOP = "top"  # начало сверху без нижнего подвода (о, ф, цифры 2, 3, 5, 7)
    NONE = "none"  # без связки (пробел, знаки препинания, разрыв)


class PrimitiveSpec(BaseModel):
    prim: str
    params: dict[str, Any] = Field(default_factory=dict)


class StrokeSpec(BaseModel):
    """One continuous pen-down chain of cubic Beziers in normalized glyph units."""

    role: Literal["body", "detail", "diacritic", "crossbar"] = "body"
    beziers: list[CubicTuple]
    prim: PrimitiveSpec | None = None


class AllographDef(BaseModel):
    id: str
    label: str
    tags: list[str] = Field(default_factory=list)
    advance: float = Field(gt=0.05, description="Normalized advance width (1 unit = x_height_mm)")
    entry: Point2 = (0.0, 0.0)
    entry_type: AnchorType = AnchorType.BOTTOM
    exit: Point2
    exit_type: AnchorType = AnchorType.BOTTOM
    is_lowercase: bool = True
    ligature_allowed: bool = True
    body: list[StrokeSpec] = Field(default_factory=list)
    post: list[StrokeSpec] = Field(default_factory=list)
    # (cx, cy, rx, ry) of narrow loops protected against ballpoint blobbing (< 0.35 mm)
    loop_zones: list[tuple[float, float, float, float]] = Field(default_factory=list)


class GlyphEntry(BaseModel):
    char: str
    name: str
    default_allograph: str
    allographs: list[AllographDef]

    def get_allograph(self, allo_id: str | None = None) -> AllographDef:
        if allo_id:
            for a in self.allographs:
                if a.id == allo_id:
                    return a
        for a in self.allographs:
            if a.id == self.default_allograph:
                return a
        return self.allographs[0]


class GlyphSet(BaseModel):
    format: Literal["inkflow-glyphs"] = "inkflow-glyphs"
    version: int = 1
    set_id: str
    title: str
    script: str = "cyrillic"
    author: str = "InkFlow Studio"
    custom: bool = False
    coordinate_system: dict[str, Any] = Field(
        default_factory=lambda: {
            "baseline_y": 0.0,
            "x_height_y": -1.0,
            "ascender_y": -2.1,
            "descender_y": 1.05,
            "y_axis": "down",
            "curve": "cubic_bezier",
        }
    )
    glyphs: dict[str, GlyphEntry]


# ---------------------------------------------------------------------------
# HandwritingProfile — 34 independent style parameters
# ---------------------------------------------------------------------------


class StyleParams(BaseModel):
    """Physical & stylistic knobs of one writer's hand."""

    slant_deg: float = Field(default=16.0, ge=-6.0, le=28.0, description="Наклон, градусы вправо")
    x_height_mm: float = Field(default=2.05, ge=1.4, le=3.2, description="Высота строчных, мм")
    aspect_ratio: float = Field(default=0.95, ge=0.70, le=1.35, description="Ширина/высота букв")
    ascender_scale: float = Field(default=1.0, ge=0.75, le=1.35, description="Верхние выносные")
    descender_scale: float = Field(default=0.95, ge=0.70, le=1.35, description="Нижние выносные")
    roundness: float = Field(default=0.55, ge=0.0, le=1.0, description="Округлость поворотов и арок")
    loop_openness: float = Field(default=0.55, ge=0.0, le=1.0, description="Раскрытие петель")
    hook_size: float = Field(default=1.0, ge=0.60, le=1.50, description="Нижний левый крючок (л, м, я)")
    oval_tilt_deg: float = Field(default=8.0, ge=-10.0, le=20.0, description="Наклон оси овалов")
    connectivity: float = Field(default=0.78, ge=0.10, le=0.98, description="Слитность письма 0..1")
    letter_spacing: float = Field(
        default=0.14, ge=-0.05, le=0.45, description="Межбуквенный интервал (×x-height)"
    )
    word_spacing: float = Field(default=0.85, ge=0.45, le=1.25, description="Межсловный интервал (×x-height)")
    end_of_line_squeeze: float = Field(default=0.35, ge=0.0, le=1.0, description="Сжатие у правого края")
    baseline_wave_amp: float = Field(default=0.08, ge=0.0, le=0.45, description="Волна строки, мм")
    baseline_wave_freq: float = Field(default=0.06, ge=0.0, le=0.30, description="Частота волны, цикл/мм")
    baseline_slope: float = Field(default=0.0, ge=-0.04, le=0.04, description="Наклон строки dy/dx")
    baseline_jitter: float = Field(default=0.06, ge=0.0, le=0.40, description="Дрожание строки, мм")
    tremor_amp: float = Field(default=0.018, ge=0.0, le=0.12, description="Микро-тремор пера, мм")
    tremor_freq: float = Field(default=1.8, ge=0.30, le=6.0, description="Частота тремора, цикл/мм")
    hand_noise_amp: float = Field(default=0.045, ge=0.0, le=0.25, description="Низкочастотный дрейф руки, мм")
    hand_noise_scale_mm: float = Field(
        default=9.0, ge=3.0, le=25.0, description="Длина волны дрейфа руки, мм"
    )
    overshoot: float = Field(default=0.03, ge=0.0, le=0.12, description="Выход овалов за линию (×x-height)")
    entry_tail: float = Field(default=0.22, ge=0.0, le=0.65, description="Входной хвост слова (×x-height)")
    exit_tail: float = Field(default=0.25, ge=0.0, le=0.70, description="Выходной хвост слова (×x-height)")
    capital_scale: float = Field(default=1.0, ge=0.85, le=1.25, description="Масштаб прописных")
    capital_flourish: float = Field(default=0.35, ge=0.0, le=1.0, description="Росчерк прописных")
    digit_scale: float = Field(default=1.0, ge=0.85, le=1.25, description="Масштаб цифр")
    digit_slant_delta: float = Field(default=-2.0, ge=-12.0, le=12.0, description="Дельта наклона цифр, °")
    fatigue_factor: float = Field(default=0.25, ge=0.0, le=1.0, description="Усталость руки к концу страницы")
    callout_wobble: float = Field(default=0.20, ge=0.0, le=1.0, description="Живость выносных линий")
    pen_lift_pause_prob: float = Field(
        default=0.18, ge=0.0, le=0.60, description="Микро-паузы в длинных словах"
    )
    size_jitter: float = Field(default=0.06, ge=0.0, le=0.12, description="Разброс кегля ±4–8%")
    slant_jitter_deg: float = Field(default=2.2, ge=0.0, le=4.0, description="Локальный наклон ±1.5–3°")
    cp_jitter: float = Field(default=0.028, ge=0.0, le=0.08, description="Дрожание контрольных точек Безье")
    # --- Stage 4.5: Human Handwriting Engine v2 ---
    hurry: float = Field(default=0.25, ge=0.0, le=1.0, description="Торопливость (0 — спокойно, 1 — бегло)")
    size_variability: float = Field(
        default=0.13, ge=0.02, le=0.25, description="Живой разброс высоты строчных (±10–18%)"
    )
    word_taper: float = Field(
        default=0.10, ge=0.0, le=0.22, description="Конверт слова: крупнее начало, мельче хвост"
    )
    spacing_variability: float = Field(
        default=0.25, ge=0.0, le=0.40, description="Живой разброс межбуквенных и межсловных пробелов"
    )


def _extract_bounds(field_info: Any) -> tuple[float, float] | None:
    lo = next((float(m.ge) for m in field_info.metadata if getattr(m, "ge", None) is not None), None)
    hi = next((float(m.le) for m in field_info.metadata if getattr(m, "le", None) is not None), None)
    if lo is not None and hi is not None:
        return (lo, hi)
    return None


STYLE_BOUNDS: dict[str, tuple[float, float]] = {
    name: b for name, f in StyleParams.model_fields.items() if (b := _extract_bounds(f)) is not None
}

STYLE_DESCRIPTIONS_RU: dict[str, str] = {
    name: str(f.description or name) for name, f in StyleParams.model_fields.items()
}

# Key letters whose natural allograph choice forms a writer's «Natural Allograph Signature»
SIGNATURE_CHARS: tuple[str, ...] = (
    "а",
    "б",
    "в",
    "г",
    "д",
    "е",
    "ж",
    "з",
    "и",
    "к",
    "л",
    "м",
    "н",
    "п",
    "р",
    "т",
    "у",
    "ф",
    "х",
    "я",
    "1",
    "2",
    "3",
    "4",
    "7",
    "9",
)

ProfileStatus = Literal["draft", "committed", "archived"]


class HandwritingProfile(BaseModel):
    id: str
    name: str
    status: ProfileStatus = "draft"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    tags: list[str] = Field(default_factory=list)
    seed: int
    is_locked: bool = False
    notes: str = ""
    sample_preview_svg: str = ""
    style: StyleParams = Field(default_factory=StyleParams)
    allograph_weights: dict[str, dict[str, float]] = Field(default_factory=dict)
    allograph_signature: dict[str, str] = Field(default_factory=dict)
    feature_vector: list[float] = Field(default_factory=list)
    archetype: str = "cursive"

    # --- Stage 4.5: real human StrokePack bases (empty base_pack_id => legacy Stage 3 engine) ---
    engine_version: int = Field(default=2, ge=1, le=2)
    base_pack_id: str = ""
    donor_pack_ids: list[str] = Field(default_factory=list)
    hybrid_mix: list[float] = Field(default_factory=list, description="Веса доноров 0..0.5 каждый")
    personal_letter_bias: dict[str, float] = Field(
        default_factory=dict, description="Личная привычка к ширине/высоте букв, доля (−0.15..+0.18)"
    )
    pen_preset: str = "ballpoint"
    ink_color: str = "#1D3C96"
    pen_width_mm: float = Field(default=0.27, gt=0.05, le=1.5)
    ink_opacity: float = Field(default=0.92, ge=0.3, le=1.0)

    # Anti-collision diagnostics (persisted at generation; recomputed on DB queries)
    uniqueness_score: float = Field(default=100.0, ge=0.0, le=100.0)
    nearest_profile_id: str | None = None
    nearest_profile_name: str | None = None
    nearest_distance: float | None = None
    has_collision_warning: bool = False
    min_uniqueness_distance: float = 0.55


class UniquenessInfo(BaseModel):
    uniqueness_score: float
    nearest_profile_id: str | None
    nearest_profile_name: str | None
    nearest_distance: float | None
    has_collision_warning: bool
    compared_against: int
    generation_ms: float
    label_ru: str


class GenerateProfileRequest(BaseModel):
    name: str | None = None
    archetype: str | None = None
    candidates: int = Field(default=96, ge=16, le=256)
    min_uniqueness_distance: float = Field(default=0.55, ge=0.10, le=1.50)
    seed: int | None = None


class GenerateProfileResponse(BaseModel):
    profile: HandwritingProfile
    uniqueness: UniquenessInfo


class ProfilePatchRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    tags: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_locked: bool | None = None
    status: ProfileStatus | None = None
    style: dict[str, float] | None = None
    allograph_signature: dict[str, str] | None = None
    allograph_weights: dict[str, dict[str, float]] | None = None
    base_pack_id: str | None = None
    donor_pack_ids: list[str] | None = None
    hybrid_mix: list[float] | None = None
    personal_letter_bias: dict[str, float] | None = None
    pen_preset: str | None = None
    ink_color: str | None = None
    pen_width_mm: float | None = Field(default=None, gt=0.05, le=1.5)


class CommitProfileRequest(BaseModel):
    project_name: str = "Без названия"
    pages_count: int = Field(default=1, ge=0, le=10000)
    action: str = "apply"


class ProfileUsageEntry(BaseModel):
    id: int
    profile_id: str
    project_name: str
    used_at: datetime
    pages_count: int
    action: str


class ProfileListResponse(BaseModel):
    profiles: list[HandwritingProfile]
    total: int
    committed_count: int


# ---------------------------------------------------------------------------
# Synthesis requests / results (all output coordinates strictly in mm)
# ---------------------------------------------------------------------------


class RenderTextRequest(BaseModel):
    continuous: bool = False
    profile_id: str | None = None
    profile: HandwritingProfile | None = None
    style_override: dict[str, float] | None = None
    text: str = "предназначена для скашивания высокоурожайных и полеглых трав"
    x_mm: float = 15.0
    baseline_y_mm: float = 40.0
    max_width_mm: float = Field(default=180.0, gt=10.0, le=1000.0)
    line_pitch_mm: float = Field(default=5.69, gt=3.0, le=30.0)
    max_lines: int = Field(default=12, ge=1, le=200)
    min_squeeze: float | None = Field(
        default=None, ge=0.55, le=1.0, description="Нижний предел мягкого сжатия строки (Stage 4)"
    )
    ink_color: str = "#1D3C96"
    pen_width_mm: float = Field(default=0.27, gt=0.05, le=1.5)
    pen_preset: str = "ballpoint"
    ink_opacity: float = Field(default=0.92, ge=0.3, le=1.0)
    flatten_tolerance_mm: float = Field(default=0.12, ge=0.04, le=0.40)
    page_index: int = 0

    @model_validator(mode="after")
    def _check_profile(self) -> RenderTextRequest:
        if self.profile_id is None and self.profile is None:
            raise ValueError("Укажите profile_id или передайте объект profile")
        return self


class StrokeMetrics(BaseModel):
    pen_down_mm: float = 0.0
    pen_up_mm: float = 0.0
    lift_count: int = 0
    stroke_count: int = 0
    point_count: int = 0
    char_count: int = 0
    line_count: int = 0
    elapsed_ms: float = 0.0
    bbox_mm: tuple[float, float, float, float] | None = None


class SynthesizedLine(BaseModel):
    line_index: int
    text: str
    x0_mm: float
    x1_mm: float
    baseline_y_mm: float
    bbox_mm: tuple[float, float, float, float]
    stroke_indices: list[int] = Field(default_factory=list)
    applied_squeeze: float = 1.0


class RenderTextResponse(BaseModel):
    profile_id: str
    strokes_mm: list[list[Point2]]
    lines: list[SynthesizedLine]
    svg: str
    metrics: StrokeMetrics
    missing_chars: list[str] = Field(default_factory=list)
    truncated: bool = False


class DemoSheetRequest(BaseModel):
    profile_id: str | None = None
    profile: HandwritingProfile | None = None
    page_index: int = 0
    include_table: bool = True
    gravity: dict[str, Any] | None = Field(
        default=None, description="Явный BaselineGravityConfig (иначе берётся из AppSettings.gravity)"
    )
    float_above_line_mm: float | None = Field(
        default=None,
        ge=-0.5,
        le=2.5,
        description="Устаревший алиас Stage 3 -> gravity.baseline_offset_mm",
    )
    ink_color: str = "#1D3C96"
    pen_width_mm: float = Field(default=0.27, gt=0.05, le=1.5)
    pen_preset: str = "ballpoint"
    ink_opacity: float = Field(default=0.92, ge=0.3, le=1.0)
    seed_salt: int = 0


class DemoSheetResponse(BaseModel):
    profile_id: str
    profile_name: str
    page_index: int
    width_mm: float
    height_mm: float
    strokes_mm: list[list[Point2]]
    lines: list[SynthesizedLine]
    svg: str
    metrics: StrokeMetrics
    gravity: dict[str, Any] = Field(default_factory=dict)
    float_above_line_mm: float


class ProfileBackup(BaseModel):
    format: Literal["inkflow-profiles-backup"] = "inkflow-profiles-backup"
    version: int = 1
    exported_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    profiles: list[HandwritingProfile]
    usage: list[ProfileUsageEntry] = Field(default_factory=list)


class RestoreBackupResponse(BaseModel):
    imported: int
    updated: int
    usage_imported: int
    total_committed: int
