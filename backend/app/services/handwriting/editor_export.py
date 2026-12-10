"""Convert editor layers to ordered, physical-mm single-line strokes."""

from __future__ import annotations

import math
from dataclasses import dataclass

from fastapi import HTTPException

from backend.app.models.editor import Page, TextLayer
from backend.app.services.handwriting.models import RenderTextRequest, StyleParams
from backend.app.services.handwriting.registry import get_profile_registry
from backend.app.services.handwriting.synthesizer import get_synthesizer

Point = tuple[float, float]


@dataclass
class EditorStrokes:
    layer_id: str
    strokes: list[list[Point]]
    text: str = ""


def _text_strokes(layer: TextLayer, *, continuous: bool = False) -> list[list[Point]]:
    if not layer.text:
        return []
    profile = get_profile_registry().get(layer.profileId) if layer.profileId else None
    if profile is None:
        raise HTTPException(status_code=422, detail=f"Не выбран или не найден почерк слоя «{layer.name}»")
    style = profile.style.model_dump()
    style.update(
        x_height_mm=layer.xHeight,
        letter_spacing=layer.letterSpacing if layer.letterSpacing is not None else 0.14,
        word_spacing=layer.wordSpacing if layer.wordSpacing is not None else 0.85,
    )
    profile = profile.model_copy(update={"style": StyleParams.model_validate(style)})
    req = RenderTextRequest(
        profile_id=profile.id,
        continuous=continuous,
        text=layer.text,
        x_mm=0,
        baseline_y_mm=6,
        max_width_mm=layer.width,
        max_lines=20,
        line_pitch_mm=layer.linePitch or 5.69,
        pen_width_mm=0.225,
        ink_color="#28429C",
        ink_opacity=0.88,
    )
    from backend.app.services.handwriting.continuous_word import ContinuousWordError

    try:
        result = get_synthesizer().render(profile, req)
    except ContinuousWordError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result.truncated or result.missing_chars:
        raise HTTPException(
            status_code=422, detail=f"Текст слоя «{layer.name}» обрезан или содержит отсутствующие знаки"
        )
    shifts = {}
    for line in result.lines:
        free = max(0.0, layer.width - (line.x1_mm - line.x0_mm))
        shift = free / 2 if layer.align == "center" else free if layer.align == "right" else 0
        shifts.update({i: shift for i in line.stroke_indices})
    return [
        [(x + layer.x + shifts.get(i, 0), y + layer.baseline - 6) for x, y in stroke]
        for i, stroke in enumerate(result.strokes_mm)
    ]


def editor_page_strokes(
    page: Page, *, include_guides: bool = True, continuous: bool = False
) -> list[EditorStrokes]:
    groups = []
    if include_guides:
        groups.extend(EditorStrokes(f"guide-{i}", [[(0, y), (210, y)]]) for i, y in enumerate(page.guides))
    for layer in page.layers:
        if not layer.visible:
            continue
        if isinstance(layer, TextLayer):
            strokes = _text_strokes(layer, continuous=continuous)
            groups.append(EditorStrokes(layer.id, strokes, layer.text))
            continue
        points = [(p.x, p.y) for p in layer.points]
        strokes = [points]
        if layer.arrow:
            tip = points[-1]
            anchor = next((p for p in reversed(points[:-1]) if math.dist(tip, p) > 1e-9), None)
            if anchor is not None:
                angle = math.atan2(tip[1] - anchor[1], tip[0] - anchor[0])
                # The editor marker is 3 mm long and 4 mm wide.
                back = (tip[0] - 3 * math.cos(angle), tip[1] - 3 * math.sin(angle))
                normal = (-math.sin(angle) * 2, math.cos(angle) * 2)
                strokes.append(
                    [
                        (back[0] + normal[0], back[1] + normal[1]),
                        tip,
                        (back[0] - normal[0], back[1] - normal[1]),
                    ]
                )
        groups.append(EditorStrokes(layer.id, strokes))
    return groups
