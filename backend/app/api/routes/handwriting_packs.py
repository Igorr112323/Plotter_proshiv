"""Stage 4.5 StrokePack bases API: list, preview, drag-and-drop import & user pack deletion."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from backend.app.services.handwriting.font_importer import (
    DEFAULT_OPTIONS,
    deslant_pack,
    import_stroke_pack,
)
from backend.app.services.handwriting.hybrid import (
    ALL_BASE_POOL,
    FAMILY_GROUPS,
    clear_hybrid_cache,
    packs_compatible,
)
from backend.app.services.handwriting.models import (
    HandwritingProfile,
    RenderTextRequest,
    RenderTextResponse,
    StyleParams,
)
from backend.app.services.handwriting.pack_models import (
    PEN_PRESETS,
    REQUIRED_KRN_CHARS,
    PackInfo,
    StrokePack,
)
from backend.app.services.handwriting.pack_store import get_pack_store, safe_pack_id
from backend.app.services.handwriting.synthesizer import get_synthesizer

router = APIRouter(prefix="/handwriting/packs", tags=["handwriting-packs"])

_ALLOWED_EXTS = {".ttf", ".otf", ".woff", ".woff2", ".svg", ".jhf"}
_MAX_UPLOAD_BYTES = 20 * 1024 * 1024
PREVIEW_TEXT = "Съешь ещё этих мягких булок — 7"


class PackSummary(BaseModel):
    info: PackInfo
    krn_coverage: int
    krn_total: int = len(REQUIRED_KRN_CHARS)
    missing_krn: list[str] = Field(default_factory=list)
    allographs: int
    max_variants_per_char: int
    size_bytes: int
    compatible_with: list[str] = Field(default_factory=list)


class PackListResponse(BaseModel):
    packs: list[PackSummary]
    family_groups: list[str]
    pen_presets: dict[str, dict[str, Any]]
    allowed_extensions: list[str]


def _summarize(pack: StrokePack) -> PackSummary:
    store = get_pack_store()
    path = store.path_for(pack.info.pack_id)
    cov, missing = pack.coverage_of(REQUIRED_KRN_CHARS)
    all_ids = [i.pack_id for i in store.list_packs()]
    return PackSummary(
        info=pack.info,
        krn_coverage=cov,
        missing_krn=missing,
        allographs=sum(len(v) for v in pack.glyphs.values()),
        max_variants_per_char=max((len(v) for v in pack.glyphs.values()), default=0),
        size_bytes=path.stat().st_size if path is not None else 0,
        compatible_with=[p for p in all_ids if packs_compatible(pack.info.pack_id, p)],
    )


@router.get("", response_model=PackListResponse)
async def list_packs() -> PackListResponse:
    store = get_pack_store()
    summaries = [_summarize(store.get(info.pack_id)) for info in store.list_packs()]
    return PackListResponse(
        packs=summaries,
        family_groups=list(FAMILY_GROUPS),
        pen_presets=PEN_PRESETS,
        allowed_extensions=sorted(_ALLOWED_EXTS),
    )


@router.get("/sample-bias")
async def sample_bias(seed: Annotated[int | None, Query()] = None) -> dict[str, float]:
    import uuid

    import numpy as np

    from backend.app.services.handwriting.hybrid import sample_personal_bias

    actual = seed if seed is not None else int.from_bytes(uuid.uuid4().bytes[:8], "little")
    return sample_personal_bias(np.random.default_rng(actual))


@router.get("/{pack_id}/preview", response_model=RenderTextResponse)
async def preview_pack(
    pack_id: str,
    text: Annotated[str, Query(min_length=1, max_length=240)] = PREVIEW_TEXT,
    slant_deg: Annotated[float, Query(ge=-12.0, le=30.0)] = 12.0,
    hurry: Annotated[float, Query(ge=0.0, le=1.0)] = 0.25,
    pen_preset: str = "ballpoint",
) -> RenderTextResponse:
    store = get_pack_store()
    try:
        pack = store.get(pack_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="База почерка не найдена") from exc
    conn = 0.70 if pack.info.connected else 0.30
    style = StyleParams(slant_deg=slant_deg, connectivity=conn, hurry=hurry)
    profile = HandwritingProfile(
        id=f"pack-preview-{pack.info.pack_id}",
        name=pack.info.name_ru,
        seed=4242,
        style=style,
        base_pack_id=pack.info.pack_id,
        pen_preset=pen_preset if pen_preset in PEN_PRESETS else "ballpoint",
    )
    req = RenderTextRequest(
        profile_id=profile.id,
        text=text,
        x_mm=0.0,
        baseline_y_mm=5.5,
        max_width_mm=170.0,
        max_lines=2,
        pen_preset=profile.pen_preset,
        pen_width_mm=float(PEN_PRESETS[profile.pen_preset]["pen_width_mm"]),
        ink_opacity=float(PEN_PRESETS[profile.pen_preset]["ink_opacity"]),
    )
    return await run_in_threadpool(get_synthesizer().render, profile, req)


def fill_missing_krn(pack: StrokePack, donor: StrokePack) -> int:
    """Fill missing KRN characters from a compatible donor, scaled to target advance/cap height."""
    from backend.app.services.handwriting.hybrid import measure_upper_height, transform_allograph

    sx = float(np.clip(pack.info.mean_advance / max(0.1, donor.info.mean_advance), 0.88, 1.12))
    sy_upper = float(np.clip(measure_upper_height(pack) / max(0.5, measure_upper_height(donor)), 0.86, 1.14))
    added = 0
    for ch in REQUIRED_KRN_CHARS:
        if ch not in pack.glyphs and ch in donor.glyphs:
            sy = sy_upper if ch.isalpha() and ch.isupper() else 1.0
            pack.glyphs[ch] = [
                transform_allograph(a, sx=sx, sy=sy, new_id=f"{donor.info.pack_id}:{a.id}")
                for a in donor.glyphs[ch][:2]
            ]
            added += 1
    cov, missing = pack.coverage_of(REQUIRED_KRN_CHARS)
    pack.info.coverage = cov
    pack.info.missing_required = missing
    if added:
        pack.info.license = f"{pack.info.license}; +{added} glyphs from {donor.info.pack_id}"
    return added


def _import_bytes(
    data: bytes,
    *,
    filename: str,
    name_ru: str | None,
    connected: bool | None,
    deslant: bool,
    fill_missing: bool,
    donor_pack_id: str,
) -> StrokePack:
    stem = safe_pack_id(Path(filename).stem)
    pack = import_stroke_pack(
        data,
        filename=filename,
        pack_id=stem,
        name_ru=name_ru or Path(filename).stem,
        options=DEFAULT_OPTIONS,
        info_kw={"license": "User-imported (verify font license before redistribution)"},
    )
    if not deslant and abs(pack.info.inherent_slant_deg) >= 0.3:
        deslant_pack(pack, -pack.info.inherent_slant_deg)
    if connected is not None:
        pack.info.connected = connected
    if fill_missing:
        store = get_pack_store()
        donor_id = donor_pack_id if store.path_for(donor_pack_id) else "caveat"
        if store.path_for(donor_id):
            fill_missing_krn(pack, store.get(donor_id))
    return pack


class BatchImportResult(BaseModel):
    filename: str
    summary: PackSummary | None = None
    cyrillic_coverage: int = 0
    cyrillic_total: int = 33
    preview: RenderTextResponse | None = None
    warning: str | None = None
    error: str | None = None


@router.post("/import-batch", response_model=list[BatchImportResult])
async def import_pack_batch(
    files: Annotated[list[UploadFile], File()],
    mark_cursive: Annotated[bool, Form()] = False,
) -> list[BatchImportResult]:
    """Import independently; invalid files do not prevent other files succeeding."""
    results: list[BatchImportResult] = []
    for file in files:
        filename = file.filename or "upload"
        try:
            if Path(filename).suffix.lower() not in _ALLOWED_EXTS:
                raise ValueError("Неподдерживаемый формат файла")
            data = await file.read(_MAX_UPLOAD_BYTES + 1)
            if not data or len(data) > _MAX_UPLOAD_BYTES:
                raise ValueError("Пустой файл или файл больше 20 МБ")
            pack = await run_in_threadpool(
                _import_bytes,
                data,
                filename=filename,
                name_ru=None,
                connected=True if mark_cursive else None,
                deslant=True,
                fill_missing=False,
                donor_pack_id="scan_student",
            )
            if mark_cursive:
                pack.info.pack_category = "cursive"
            cyrillic = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
            coverage = sum(ch in pack.glyphs for ch in cyrillic)
            stored = get_pack_store().put_user_pack(pack, source_bytes=data)
            clear_hybrid_cache()
            profile = HandwritingProfile(
                id="batch-preview",
                name=stored.info.name_ru,
                seed=4242,
                base_pack_id=stored.info.pack_id,
                style=StyleParams(),
            )
            req = RenderTextRequest(
                profile_id=profile.id,
                text="предназначена",
                baseline_y_mm=5.5,
                max_width_mm=170,
                pen_width_mm=0.225,
                ink_color="#28429C",
                ink_opacity=0.88,
            )
            preview = await run_in_threadpool(get_synthesizer().render, profile, req)
            warning = "Качество скелета и связок требует визуальной проверки"
            if coverage < 33:
                warning += f"; кириллица: {coverage}/33"
            results.append(
                BatchImportResult(
                    filename=filename,
                    summary=_summarize(stored),
                    cyrillic_coverage=coverage,
                    preview=preview,
                    warning=warning,
                )
            )
        except Exception as exc:  # noqa: BLE001 - isolate failures between uploaded files
            results.append(BatchImportResult(filename=filename, error=str(exc)))
        finally:
            await file.close()
    return results


@router.post("/import", response_model=PackSummary)
async def import_pack(
    file: Annotated[UploadFile, File()],
    name_ru: Annotated[str | None, Form(max_length=120)] = None,
    connected: Annotated[bool | None, Form()] = None,
    deslant: Annotated[bool, Form()] = True,
    fill_missing: Annotated[bool, Form()] = True,
    donor_pack_id: Annotated[str, Form()] = "caveat",
) -> PackSummary:
    filename = file.filename or "upload.ttf"
    ext = Path(filename).suffix.lower()
    if ext not in _ALLOWED_EXTS:
        raise HTTPException(
            status_code=415,
            detail=f"Неподдерживаемый формат {ext}: нужны .ttf/.otf/.woff/.woff2/.svg/.jhf",
        )
    data = await file.read(_MAX_UPLOAD_BYTES + 1)
    if len(data) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Файл шрифта больше 20 МБ")
    if not data:
        raise HTTPException(status_code=422, detail="Пустой файл")
    try:
        pack = await run_in_threadpool(
            _import_bytes,
            data,
            filename=filename,
            name_ru=name_ru,
            connected=connected,
            deslant=deslant,
            fill_missing=fill_missing,
            donor_pack_id=donor_pack_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Не удалось импортировать шрифт: {exc}") from exc
    stored = get_pack_store().put_user_pack(pack, source_bytes=data)
    clear_hybrid_cache()
    return _summarize(stored)


@router.delete("/{pack_id}")
async def delete_pack(pack_id: str) -> dict[str, Any]:
    store = get_pack_store()
    try:
        deleted = store.delete_user_pack(pack_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="База почерка не найдена")
    clear_hybrid_cache()
    return {"pack_id": safe_pack_id(pack_id), "result": "deleted", "fallback_pool": list(ALL_BASE_POOL[:3])}
