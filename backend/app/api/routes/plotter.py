"""Explicit, user-initiated GRBL operations. No discovery command is sent on connect."""

from __future__ import annotations

import threading
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, FiniteFloat

from backend.app.models.editor import EditorDocument
from backend.app.plotter.calibration import CalibrationWizard
from backend.app.plotter.grbl import Bounds, GrblDriver, GrblError, PenConfig, list_serial_ports
from backend.app.plotter.sheet_calibration import load_calibration
from backend.app.plotter.sheet_plan import build_sheet_plan
from backend.app.plotter.sheet_sender import SheetJobSession
from backend.app.plotter.sheet_wizard import SheetWizard

router = APIRouter(prefix="/plotter", tags=["plotter"])
driver = GrblDriver()
wizard = CalibrationWizard()
sheet_wizard = SheetWizard()
sheet_job = SheetJobSession()


def _call(function: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return function(*args, **kwargs)
    except GrblError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


class ConnectRequest(BaseModel):
    port: str = Field(min_length=1, max_length=256)
    baud: int = Field(default=115200, ge=1200, le=1000000)
    transport: Literal["serial", "bluetooth"] = "serial"
    channel: int = Field(default=1, ge=1, le=30)
    pen_raised_confirmed: bool = False


class ProfileRequest(BaseModel):
    min_x: FiniteFloat = 0
    min_y: FiniteFloat = 0
    max_x: FiniteFloat = 210
    max_y: FiniteFloat = 297
    max_feed: FiniteFloat = 5000
    pen_mode: Literal["disabled", "servo", "z"] = "disabled"
    pen_up: FiniteFloat = 0
    pen_down: FiniteFloat = 0
    up_command: Literal["m3", "m5"] = "m3"
    z_min: FiniteFloat = -10
    z_max: FiniteFloat = 10
    homing_enabled: bool = False
    no_limit_switches: bool = True


class SettingRequest(BaseModel):
    number: int
    value: FiniteFloat


class JogRequest(BaseModel):
    x: FiniteFloat = 0
    y: FiniteFloat = 0
    feed: FiniteFloat = 500


class PenRequest(BaseModel):
    action: Literal["up", "down"]


class RunRequest(BaseModel):
    lines: list[str] = Field(min_length=1, max_length=100000)
    confirmed: bool = False


@router.get("/ports")
def ports() -> list[dict[str, str]]:
    return list_serial_ports()


@router.post("/connect")
def connect(body: ConnectRequest) -> dict[str, Any]:
    if not body.pen_raised_confirmed:
        raise HTTPException(status_code=400, detail="Убедитесь, что перо поднято, и подтвердите подключение")
    _call(driver.connect, body.port, body.baud, transport=body.transport, channel=body.channel)
    try:
        _call(wizard.restore, driver)
    except HTTPException:
        driver.disconnect()
        raise
    return driver.snapshot()


@router.post("/disconnect")
def disconnect() -> dict[str, Any]:
    _call(driver.disconnect)
    sheet_job.cancel()
    return driver.snapshot()


@router.get("/snapshot")
def snapshot() -> dict[str, Any]:
    """Read cached state without transmitting to the controller."""
    return driver.snapshot()


@router.get("/status")
def status() -> dict[str, Any]:
    if not driver.snapshot()["connected"]:
        return driver.snapshot()
    return _call(driver.status)


@router.post("/profile")
def profile(body: ProfileRequest) -> dict[str, str]:
    _call(
        driver.configure,
        Bounds(body.min_x, body.min_y, body.max_x, body.max_y, body.max_feed),
        PenConfig(body.pen_mode, body.pen_up, body.pen_down, body.up_command, body.z_min, body.z_max),
        body.homing_enabled,
        body.no_limit_switches,
    )
    return {"status": "ok"}


@router.get("/settings")
def read_settings() -> dict[int, float]:
    return _call(driver.read_settings)


@router.post("/settings")
def write_setting(body: SettingRequest) -> dict[str, str]:
    _call(driver.write_setting, body.number, body.value)
    return {"status": "ok"}


@router.post("/jog")
def jog(body: JogRequest) -> dict[str, str]:
    raise HTTPException(
        status_code=409, detail="Старое движение отключено до реализации безопасного машинного jog"
    )


@router.post("/pen")
def pen(body: PenRequest) -> dict[str, str]:
    _call(driver.set_pen, body.action == "up")
    return {"status": "ok"}


@router.post("/zero")
def zero() -> dict[str, str]:
    _call(driver.zero_here)
    return {"status": "ok"}


@router.post("/return")
def return_to_zero() -> dict[str, str]:
    raise HTTPException(status_code=409, detail="Возврат отключён до реализации безопасного шлюза")


@router.post("/home")
def home() -> dict[str, str]:
    raise HTTPException(status_code=409, detail="Homing отключён до реализации безопасного шлюза")


@router.post("/run")
def run(body: RunRequest) -> dict[str, Any]:
    if not body.confirmed:
        raise HTTPException(status_code=400, detail="Подтвердите запуск задания")
    raise HTTPException(status_code=409, detail="Старый запуск отключён: шлюз печати 7C ещё не готов")


@router.post("/pause")
def pause() -> dict[str, Any]:
    if sheet_job.sender:
        _call(sheet_job.sender.pause)
        return sheet_job.sender.snapshot()
    _call(driver.pause)
    return driver.snapshot()


@router.post("/resume")
def resume() -> dict[str, Any]:
    if sheet_job.sender:
        _call(sheet_job.sender.resume)
        return sheet_job.sender.snapshot()
    _call(driver.resume)
    return driver.snapshot()


@router.post("/stop")
def stop() -> dict[str, Any]:
    if sheet_job.sender and sheet_job.sender.snapshot()["state"] in {"running", "paused", "pausing"}:
        _call(sheet_job.sender.stop)
    else:
        _call(driver.request_hold)
    return driver.snapshot()


class CalibrationStart(BaseModel):
    initial: Literal["up", "down", "unknown"]


class CalibrationTest(BaseModel):
    index: int = Field(ge=0, le=14)
    confirmed: bool = False


class CalibrationObservation(BaseModel):
    result: Literal["up", "down", "no_move"]


class CalibrationFinish(BaseModel):
    up: str
    down: str


@router.get("/calibration")
def calibration_state() -> dict:
    return wizard.state()


@router.post("/calibration/start")
def calibration_start(body: CalibrationStart) -> dict:
    return _call(wizard.start, driver, body.initial)


@router.post("/calibration/test")
def calibration_test(body: CalibrationTest) -> dict:
    if not body.confirmed:
        raise HTTPException(status_code=400, detail="Подтвердите проверку команды: механизм может двигаться")
    return _call(wizard.test, driver, body.index)


@router.post("/calibration/observe")
def calibration_observe(body: CalibrationObservation) -> dict:
    return _call(wizard.observe, driver, body.result)


@router.post("/calibration/skip")
def calibration_skip() -> dict:
    return _call(wizard.skip, driver)


@router.post("/calibration/finish")
def calibration_finish(body: CalibrationFinish) -> dict:
    return _call(wizard.finish, driver, body.up, body.down)


class TerminalRequest(BaseModel):
    command: str = Field(min_length=1, max_length=100)


@router.post("/terminal")
def terminal(body: TerminalRequest) -> dict:
    return {"lines": _call(driver.terminal, body.command)}


class SheetStart(BaseModel):
    width: FiniteFloat = Field(default=210, gt=0, le=1000)
    height: FiniteFloat = Field(default=297, gt=0, le=1000)


class SheetCapture(BaseModel):
    corner: Literal["br", "bl", "tl", "tr"]
    pen_manually_raised: bool = False


class SheetJog(BaseModel):
    x: FiniteFloat = 0
    y: FiniteFloat = 0


class SheetReset(BaseModel):
    confirmed: bool = False


@router.get("/sheet")
def sheet_state() -> dict:
    return sheet_wizard.state(driver)


@router.post("/sheet/start")
def sheet_start(body: SheetStart) -> dict:
    return _call(sheet_wizard.start, driver, body.width, body.height)


@router.post("/sheet/capture")
def sheet_capture(body: SheetCapture) -> dict:
    if not body.pen_manually_raised:
        raise HTTPException(status_code=400, detail="Подтвердите, что перо поднято вручную")
    return _call(sheet_wizard.capture, driver, body.corner)


@router.post("/sheet/jog")
def sheet_jog(body: SheetJog) -> dict:
    return _call(sheet_wizard.jog, driver, body.x, body.y)


@router.post("/sheet/finish")
def sheet_finish() -> dict:
    return _call(sheet_wizard.finish, driver)


@router.post("/sheet/reset")
def sheet_reset(body: SheetReset) -> dict:
    if not body.confirmed:
        raise HTTPException(status_code=400, detail="Подтвердите сброс калибровки")
    return _call(sheet_wizard.reset, driver)


class SheetPreviewRequest(BaseModel):
    editor: EditorDocument
    continuous: bool = False


@router.post("/sheet/preview")
def sheet_preview(body: SheetPreviewRequest) -> dict:
    """Read-only preview of editor strokes; never sends anything to the controller."""
    from backend.app.services.handwriting.editor_export import editor_page_strokes

    page = next(page for page in body.editor.pages if page.id == body.editor.activePageId)
    strokes = [
        stroke
        for group in (
            editor_page_strokes(page, include_guides=False, continuous=True)
            if body.continuous
            else editor_page_strokes(page, include_guides=False)
        )
        for stroke in group.strokes
        if stroke
    ]
    if sum(map(len, strokes)) > 100000:
        raise HTTPException(status_code=422, detail="Слишком много точек для предпросмотра")
    calibration = load_calibration()
    offsets = None
    if calibration and strokes:
        try:
            build_sheet_plan(calibration, strokes)
            offsets = [
                [calibration.work_offset(x, calibration.sheetHeightMm - y) for x, y in stroke]
                for stroke in strokes
            ]
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"page_id": page.id, "strokes": strokes, "work_offsets": offsets}


class SheetConfirmRequest(BaseModel):
    confirmed: bool = False


@router.post("/sheet/prepare")
def sheet_prepare(body: SheetPreviewRequest) -> dict:
    calibration = load_calibration()
    if calibration is None:
        raise HTTPException(status_code=409, detail="Сначала откалибруйте лист")
    _call(sheet_job.prepare, driver, calibration, body.editor, continuous=body.continuous)
    return {"prepared": True}


@router.post("/sheet/confirm")
def sheet_confirm(body: SheetConfirmRequest) -> dict:
    with sheet_job._lock, driver._io:
        calibration = load_calibration()
        if calibration is None:
            sheet_job.cancel()
            raise HTTPException(status_code=409, detail="Калибровка листа отсутствует")
        sender = _call(sheet_job.confirm, driver, calibration, confirmed=body.confirmed)
        return sender.snapshot()


@router.post("/sheet/cancel")
def sheet_cancel() -> dict:
    sheet_job.cancel()
    return {"prepared": False}


@router.get("/sheet/job")
def sheet_job_status() -> dict:
    return (
        sheet_job.sender.snapshot()
        if sheet_job.sender
        else {"state": "idle", "sent": 0, "total": 0, "stroke": 0, "strokes": 0, "error": None}
    )


@router.post("/sheet/raise-after-stop")
def sheet_raise_after_stop(body: SheetConfirmRequest) -> dict:
    if not body.confirmed or sheet_job.sender is None:
        raise HTTPException(status_code=400, detail="Подтвердите сброс и подъём пера")
    _call(sheet_job.sender.raise_after_stop)
    return sheet_job.sender.snapshot()


# One reviewed trace at a time; tokens never contain PDF data or file paths.
_pdf_trace_lock = threading.RLock()
_pdf_traces: dict[str, list[list[tuple[float, float]]]] = {}


def _pdf_document(data: bytes) -> Any:
    import fitz

    try:
        doc = fitz.open(stream=data, filetype="pdf")
        if doc.needs_pass or len(doc) < 1 or len(doc) > 100:
            doc.close()
            raise ValueError("PDF защищён паролем, пуст или содержит больше 100 страниц")
        return doc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Не удалось открыть PDF: {exc}") from exc


@router.post("/sheet/pdf/info")
async def pdf_info(file: Annotated[UploadFile, File()]) -> dict:
    data = await file.read(25 * 1024 * 1024 + 1)
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDF превышает 25 МБ")
    with _pdf_document(data) as doc:
        return {"pages": len(doc)}


@router.post("/sheet/pdf/trace")
async def pdf_trace(
    file: Annotated[UploadFile, File()],
    page_number: Annotated[int, Form(ge=1, le=100)],
    mode: Annotated[Literal["vector", "scan"], Form()],
    ink: str = Form(default="", max_length=7),
    tolerance: float = Form(default=0.2, ge=0, le=1),
) -> dict:
    import base64
    import re
    import secrets

    import fitz
    from fastapi.concurrency import run_in_threadpool

    from backend.app.services.pdf_trace.content import extract_content_paths
    from backend.app.services.pdf_trace.raster import trace_page
    from backend.app.services.pdf_trace.vector import InkColor

    data = await file.read(25 * 1024 * 1024 + 1)
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDF превышает 25 МБ")
    if ink and not re.fullmatch(r"#[0-9a-fA-F]{6}", ink):
        raise HTTPException(status_code=422, detail="Некорректный цвет")
    color = InkColor(tuple(int(ink[i : i + 2], 16) for i in (1, 3, 5)) if ink else None, tolerance)

    def build() -> dict:
        with _pdf_document(data) as doc:
            if page_number > len(doc):
                raise HTTPException(status_code=422, detail="Страница отсутствует в PDF")
            page = doc[page_number - 1]
            try:
                strokes = extract_content_paths(page, color) if mode == "vector" else trace_page(page, color)
                if sum(map(len, strokes)) > 100000:
                    raise ValueError("Слишком много точек; уточните цвет или выберите другую страницу")
                pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), colorspace=fitz.csRGB, alpha=False)
                image = base64.b64encode(pix.tobytes("png")).decode("ascii")
            except (ValueError, RuntimeError) as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            token = secrets.token_urlsafe(24)
            with _pdf_trace_lock:
                _pdf_traces.clear()
                _pdf_traces[token] = strokes
            return {
                "id": token,
                "page": page_number,
                "pages": len(doc),
                "width_mm": page.rect.width * 25.4 / 72,
                "height_mm": page.rect.height * 25.4 / 72,
                "strokes": strokes,
                "count": len(strokes),
                "image": image,
                "mode": mode,
                "warning": "Цвет не доказывает, что линии написаны от руки. Проверьте всю страницу."
                if mode == "vector"
                else (
                    "Скан: трассировка приблизительная; исходные порядок и число росчерков неизвестны. "
                    "Проверьте все линии."
                ),
            }

    return await run_in_threadpool(build)


class PdfPrepareRequest(BaseModel):
    trace_id: str = Field(min_length=10, max_length=128)
    reviewed: bool = False


@router.post("/sheet/pdf/prepare")
def pdf_prepare(body: PdfPrepareRequest) -> dict:
    if not body.reviewed:
        raise HTTPException(status_code=400, detail="Просмотрите трассировку и подтвердите её")
    with _pdf_trace_lock:
        strokes = _pdf_traces.get(body.trace_id)
        if not strokes:
            raise HTTPException(
                status_code=409, detail="Трассировка пуста или устарела; обновите предпросмотр"
            )
        strokes = [[tuple(p) for p in path] for path in strokes]
    calibration = load_calibration()
    if calibration is None:
        raise HTTPException(status_code=409, detail="Сначала откалибруйте лист")
    _call(sheet_job.prepare_paths, driver, calibration, strokes)
    return {"prepared": True}
