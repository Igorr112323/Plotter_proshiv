"""Physical-mm vector page exports."""

from __future__ import annotations

from typing import Annotated

import fitz
from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.app.core.config import content_disposition
from backend.app.core.settings_store import get_settings_store
from backend.app.models.common import CurrentDocuments
from backend.app.models.editor import EditorDocument
from backend.app.services.document_store import get_document_store
from backend.app.services.handwriting.sheet_synthesis import build_active_handwriting_group

router = APIRouter(prefix="/exports", tags=["exports"])


def _fmt(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def build_sheet_svg(
    current: CurrentDocuments,
    page_index: int,
    include_safe_zone: bool,
    include_guides: bool,
    *,
    commit_profile: bool = False,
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
    handwriting_group, profile = build_active_handwriting_group(
        page_index, commit_action="export" if commit_profile else None
    )
    if profile is not None:
        parts.append(f"  <!-- profile: {profile.name} · id={profile.id} · seed={profile.seed} -->")
    parts.extend([handwriting_group, "</svg>", ""])
    return "\n".join(parts)


@router.get("/page.svg")
async def export_page_svg(
    page: Annotated[int, Query(ge=0)] = 0,
    include_safe_zone: Annotated[bool, Query()] = False,
) -> Response:
    from backend.app.services.baseline_gravity.engine import get_pipeline_engine
    from backend.app.services.handwriting.sheet_synthesis import get_handwriting_session
    from backend.app.services.pdf_analyzer.store import get_analysis_store

    analysis = get_analysis_store().get_current()
    session = get_handwriting_session()
    if analysis is not None and 0 <= page < len(analysis.pages) and not session.demo_enabled:
        try:
            get_pipeline_engine().ensure_page(page)
            session.use_pipeline = True
        except (ValueError, IndexError):
            pass
    svg = build_sheet_svg(
        get_document_store().get_current(),
        page,
        include_safe_zone,
        include_guides=True,
        commit_profile=True,
    )
    filename = f"inkflow-page-{page + 1}.svg"
    return Response(
        content=svg.encode("utf-8"),
        media_type="image/svg+xml",
        headers={"Content-Disposition": content_disposition(filename)},
    )


@router.get("/page.pdf")
async def export_page_pdf(
    page: Annotated[int, Query(ge=0)] = 0,
    include_safe_zone: Annotated[bool, Query()] = False,
) -> Response:
    """Convert the same vector page as SVG to PDF, preserving physical units and ink."""
    svg = await export_page_svg(page=page, include_safe_zone=include_safe_zone)
    with fitz.open(stream=svg.body, filetype="svg") as doc:
        pdf = doc.convert_to_pdf()
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": content_disposition(f"inkflow-page-{page + 1}.pdf")},
    )


class EditorExportRequest(BaseModel):
    editor: EditorDocument
    page: int = Field(default=0, ge=0, le=49)
    include_guides: bool = True


@router.post("/editor/{format_name}")
async def export_editor(format_name: str, request: EditorExportRequest) -> Response:
    """Export editor-only A4 content from the current client document, not stale server state."""
    import json
    from html import escape

    from fastapi import HTTPException

    from backend.app.services.handwriting.editor_export import editor_page_strokes
    from backend.app.services.handwriting.online_export import sample_from_strokes

    if format_name not in {"svg", "png", "pdf", "jsonl"}:
        raise HTTPException(status_code=404, detail="Формат не поддерживается")
    if request.page >= len(request.editor.pages):
        raise HTTPException(status_code=422, detail="Страница не найдена")
    groups = editor_page_strokes(request.editor.pages[request.page], include_guides=request.include_guides)
    filename = f"inkflow-editor-{request.page + 1}.{format_name}"
    headers = {"Content-Disposition": content_disposition(filename)}
    if format_name == "jsonl":
        samples = [
            sample_from_strokes(
                group.layer_id, group.text, group.strokes, page_index=request.page, block_id=group.layer_id
            )
            for group in groups
            if any(group.strokes)
        ]
        lines = [
            json.dumps(
                {
                    "format": "inkflow-online-dxdy-penup",
                    "version": 1,
                    "units": "mm",
                    "y_down": True,
                    **sample.model_dump(),
                },
                ensure_ascii=False,
            )
            for sample in samples
        ]
        return Response(
            "\n".join(lines) + ("\n" if lines else ""), media_type="application/x-ndjson", headers=headers
        )
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297">',
        '<rect width="210" height="297" fill="white"/>',
    ]
    for group in groups:
        parts.append(
            f'<g data-layer-id="{escape(group.layer_id, quote=True)}" fill="none" '
            'stroke="#28429C" stroke-width="0.225" stroke-opacity="0.88" '
            'stroke-linecap="round" stroke-linejoin="round">'
        )
        for stroke in group.strokes:
            if stroke:
                points = " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in stroke)
                parts.append(f'<polyline points="{points}"/>')
        parts.append("</g>")
    parts.append("</svg>")
    svg = "\n".join(parts).encode()
    if format_name == "svg":
        return Response(svg, media_type="image/svg+xml", headers=headers)
    with fitz.open(stream=svg, filetype="svg") as doc:
        if format_name == "pdf":
            return Response(doc.convert_to_pdf(), media_type="application/pdf", headers=headers)
        pix = doc[0].get_pixmap(dpi=300, alpha=False)
        return Response(pix.tobytes("png"), media_type="image/png", headers=headers)
