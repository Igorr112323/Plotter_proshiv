"""Printable worksheet download and local handwriting extraction API."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool

from backend.app.core.config import content_disposition
from backend.app.handwriting.worksheet import extract_worksheet_pack, generate_worksheet_pdf

router = APIRouter(prefix="/handwriting/worksheet", tags=["handwriting-worksheet"])


@router.get("/pdf")
async def worksheet_pdf(
    mode: Literal["compact", "full"] = "compact",
    title: Annotated[str, Query(max_length=120)] = "Мой почерк",
) -> Response:
    data = await run_in_threadpool(generate_worksheet_pdf, title, mode)
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition("Бланк почерка.pdf"),
            "Cache-Control": "no-store",
        },
    )


@router.post("/import")
async def import_worksheet(
    files: Annotated[list[UploadFile], File()],
    name: Annotated[str, Form(min_length=1, max_length=120)],
    mode: Annotated[Literal["compact", "full"], Form()] = "compact",
    enhance: Annotated[bool, Form()] = True,
) -> dict:
    if not 1 <= len(files) <= 2:
        raise HTTPException(status_code=422, detail="Выберите одну или две фотографии или PDF-файла")
    payload = []
    for file in files:
        try:
            payload.append((await file.read(20 * 1024 * 1024 + 1), file.filename or ""))
        finally:
            await file.close()
    try:
        return await run_in_threadpool(extract_worksheet_pack, payload, name, mode, enhance)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
