"""Export endpoints. Stage 1 ships a real physical-mm SVG page export."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import Response

from backend.app.core.settings_store import get_settings_store
from backend.app.models.common import CurrentDocuments
from backend.app.services.document_store import get_document_store

router = APIRouter(prefix="/exports", tags=["exports"])


def _fmt(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def build_sheet_svg(
    current: CurrentDocuments,
    page_index: int,
    include_safe_zone: bool,
    include_guides: bool,
) -> str:
    settings = get_settings_store().get()
    width_mm = settings.page.width_mm
    height_mm = settings.page.height_mm

    source_doc = current.blank or current.filled
    if source_doc and 0 <= page_index < len(source_doc.pages):
        page_info = source_doc.pages[page_index]
        width_mm = page_info.width_mm
        height_mm = page_info.height_mm

    svg_open = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(width_mm)}mm" '
        f'height="{_fmt(height_mm)}mm" viewBox="0 0 {_fmt(width_mm)} {_fmt(height_mm)}">'
    )
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        svg_open,
        f"  <!-- InkFlow Studio · units: mm · origin: top-left (0,0) · page {page_index + 1} -->",
    ]
    if include_safe_zone:
        left = settings.margin_left_mm
        right = width_mm - settings.margin_right_mm
        top = settings.clip_top_mm
        bottom = height_mm - settings.margin_bottom_mm
        safe_rect = (
            f'    <rect x="{_fmt(left)}" y="{_fmt(top)}" width="{_fmt(max(0.0, right - left))}" '
            f'height="{_fmt(max(0.0, bottom - top))}" />'
        )
        safe_group = (
            '  <g id="plotter-safe-zone" fill="none" stroke="#FF9500" '
            'stroke-width="0.2" stroke-dasharray="1.5,1">'
        )
        parts.extend([safe_group, safe_rect, "  </g>"])
    if include_guides:
        parts.append('  <g id="writing-guides" stroke="#D1D1D6" stroke-width="0.15" />')
    handwriting_group = (
        '  <g id="handwriting" fill="none" stroke="#1E3F99" stroke-width="0.32" '
        'stroke-linecap="round" stroke-linejoin="round">'
    )
    parts.extend(
        [
            handwriting_group,
            "    <!-- Single-line strokes (mm) are written here by the handwriting engine -->",
            "  </g>",
            "</svg>",
            "",
        ]
    )
    return "\n".join(parts)


@router.get("/page.svg")
async def export_page_svg(
    page: Annotated[int, Query(ge=0)] = 0,
    include_safe_zone: Annotated[bool, Query()] = False,
) -> Response:
    svg = build_sheet_svg(get_document_store().get_current(), page, include_safe_zone, include_guides=True)
    filename = f"inkflow-page-{page + 1}.svg"
    return Response(
        content=svg.encode("utf-8"),
        media_type="image/svg+xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
