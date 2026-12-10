"""Serial one-command-at-a-time sender for calibrated sheet jobs.

This module is intentionally not reachable from the API until session and control
integration is complete. It takes generated plans, never raw user G-code.
"""

from __future__ import annotations

import contextlib
import re
import threading
import time
from typing import Any

from backend.app.models.editor import EditorDocument, TextLayer
from backend.app.plotter.grbl import GrblDriver, GrblError
from backend.app.plotter.sheet_calibration import SheetCalibration, sheet_machine_fit
from backend.app.plotter.sheet_plan import Point, build_sheet_plan

ERRORS = {
    1: "ожидалась буква команды",
    9: "команда недоступна при блокировке GRBL",
    11: "слишком длинная строка",
    20: "неподдерживаемая команда",
    21: "повтор команд одной модальной группы",
    22: "подача не задана",
    24: "неверная команда с несколькими осями",
}


def explain_error(error: str) -> str:
    match = re.search(r"error:(\d+)", error, re.IGNORECASE)
    if not match:
        return error
    code = int(match[1])
    return f"{error}: {ERRORS.get(code, 'неизвестная ошибка GRBL')}"


def plan_editor_strokes(calibration: SheetCalibration, strokes: list[list[Point]]) -> list[str]:
    """Build and check a plan before any hardware command is sent."""
    fit = sheet_machine_fit(calibration.corners, calibration.coordinateFrame, calibration.workOffsetXY)
    if (
        not fit["fits"]
        or any(float(fit[key]) < 1 for key in ("minX", "minY"))
        or any(float(fit[key]) > 299 for key in ("maxX", "maxY"))
    ):
        raise GrblError(
            "Лист сдвинут: не хватает хода. Сдвиньте лист к левому нижнему краю стола и откалибруйте заново."
        )
    try:
        return build_sheet_plan(calibration, strokes)
    except ValueError as exc:
        raise GrblError(str(exc)) from exc


def preflight_editor_job(
    driver: GrblDriver, calibration: SheetCalibration, editor: EditorDocument
) -> list[str]:
    """Build the active page's plan; this does not lift, zero or start the machine."""
    from backend.app.services.handwriting.editor_export import editor_page_strokes

    try:
        calibration = SheetCalibration.model_validate(calibration.model_dump())
    except ValueError as exc:
        raise GrblError(f"Некорректная калибровка листа: {exc}") from exc
    if driver.device is None or driver._desynced:
        raise GrblError("Подключите плоттер")
    if not driver._report_mm_verified:
        raise GrblError("Проверьте $13=0 в настройках контроллера")
    if (
        not driver.calibrated
        or driver.pen.command(True) != "G1 Z0 F8000"
        or driver.pen.command(False) != "G1 Z5 F8000"
    ):
        raise GrblError("Пройдите калибровку пера Z0/Z5")
    if driver.connection_port != calibration.port:
        raise GrblError("Калибровка листа относится к другому порту")
    if any(driver._settings.get(k) != 300 for k in (130, 131, 132)):
        raise GrblError("Проверьте $130/$131/$132 = 300")
    if any(driver._settings.get(k, 0) < v for k, v in ((110, 5000), (111, 5000), (112, 8000))):
        raise GrblError("Проверьте $110/$111 ≥ 5000 и $112 ≥ 8000")
    page = next(page for page in editor.pages if page.id == editor.activePageId)
    if not any(
        isinstance(layer, TextLayer) and layer.visible and layer.text.strip() for layer in page.layers
    ):
        raise GrblError("Добавьте текст на активную страницу редактора")
    strokes = [
        stroke
        for group in editor_page_strokes(page, include_guides=False)
        for stroke in group.strokes
        if stroke
    ]
    return plan_editor_strokes(calibration, strokes)


class SheetSender:
    def __init__(self, driver: GrblDriver) -> None:
        self.driver = driver
        self._lock = threading.RLock()
        self._pause = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.state: dict[str, Any] = {
            "state": "idle",
            "sent": 0,
            "total": 0,
            "stroke": 0,
            "strokes": 0,
            "error": None,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.state)

    def _wait_permission(self) -> None:
        while self._pause.is_set():
            if self._stop.wait(0.05):
                raise GrblError("Задание остановлено")
        if self._stop.is_set():
            raise GrblError("Задание остановлено")

    def _send(self, line: str) -> None:
        driver = self.driver
        while True:
            self._wait_permission()
            with driver._io:
                with driver._write_lock:
                    if self._stop.is_set():
                        raise GrblError("Задание остановлено")
                    if self._pause.is_set():
                        continue
                    if driver._hold_requested.is_set():
                        raise GrblError("Запрошена остановка; отправка заблокирована")
                    if driver.device is None or driver._abort.is_set() or driver._desynced:
                        raise GrblError("Соединение недоступно или рассинхронизировано")
                    if driver.device.write((line + "\n").encode("ascii")) != len(line) + 1:
                        driver._desynced = True
                        raise GrblError("Неполная отправка строки")
                    with driver._state_lock:
                        driver._log.append(f"> {line}")
                # Release write lock before waiting for the controller so ! can interrupt.
                deadline = time.monotonic() + 5
                while True:
                    response = driver._line(deadline)
                    kind = driver._handle(response)
                    if kind == "ok":
                        return

    def _idle(self) -> None:
        driver = self.driver
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            self._wait_permission()
            with driver._io:
                if self._pause.is_set():
                    continue
                state = driver._status_locked()["state"].lower()
            if self._pause.is_set():
                continue
            if state == "idle":
                return
            if state.startswith(("alarm", "sleep", "door", "hold")):
                raise GrblError(f"Плоттер остановлен: {state}")
            time.sleep(0.1)
        raise GrblError("Истекло время ожидания Idle")

    def start(self, lines: list[str]) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise GrblError("Задание уже выполняется")
            self._stop.clear()
            self._pause.clear()
            self.state = {
                "state": "running",
                "sent": 0,
                "total": len(lines),
                "stroke": 0,
                "strokes": sum(line == "G1 Z5 F8000" for line in lines),
                "error": None,
            }
            self._thread = threading.Thread(target=self.run, args=(list(lines),), daemon=True)
            self._thread.start()

    def pause(self) -> None:
        with self._lock:
            if self.state["state"] != "running":
                raise GrblError("Нет выполняемого задания")
            self.state["state"] = "pausing"
            self._pause.set()
        try:
            self.driver.request_hold()
        except GrblError:
            self._stop.set()
            with self._lock:
                self.state["state"] = "error"
                self.state["error"] = "Hold не подтверждён; отправка заблокирована"
            raise
        with self._lock:
            self.state["state"] = "paused"

    def resume(self) -> None:
        driver = self.driver
        with self._lock:
            if self.state["state"] != "paused" or not driver._hold_confirmed:
                raise GrblError("Пауза не подтверждена")
            self.state["state"] = "resuming"
        with driver._write_lock:
            if driver.device is None or driver.device.write(b"~") != 1:
                raise GrblError("Не удалось отправить продолжение")
            with driver._state_lock:
                driver._log.append("> ~")
        deadline = time.monotonic() + 3
        try:
            with driver._io:
                while time.monotonic() < deadline:
                    status = driver._status_locked(timeout=deadline - time.monotonic())
                    if status["state"].lower() in ("idle", "run"):
                        driver._hold_requested.clear()
                        self._pause.clear()
                        with self._lock:
                            self.state["state"] = "running"
                        return
                    time.sleep(0.1)
            raise GrblError("Продолжение не подтверждено статусом Idle или Run")
        except GrblError:
            # Resume may have taken effect; immediately request hold, without resetting.
            self._stop.set()
            with contextlib.suppress(GrblError):
                driver.request_hold()
            with self._lock:
                self.state["state"] = "error"
                self.state["error"] = "Продолжение не подтверждено; запрошена остановка"
            raise

    def stop(self) -> None:
        with self._lock:
            if self.state["state"] not in ("running", "paused", "pausing"):
                raise GrblError("Нет выполняемого задания")
            self.state["state"] = "stopping"
            self._pause.set()
            self._stop.set()
        self.driver.request_hold()
        with self._lock:
            self.state["state"] = "stopped"

    def run(self, lines: list[str]) -> None:
        """Execute a previously generated plan synchronously; not an API entrypoint."""
        with self._lock:
            if self.state["state"] == "idle":
                self.state = {
                    "state": "running",
                    "sent": 0,
                    "total": len(lines),
                    "stroke": 0,
                    "strokes": sum(line == "G1 Z5 F8000" for line in lines),
                    "error": None,
                }
        try:
            for line in lines:
                if line.startswith("G0 ") and self.driver._pen_state != "up":
                    raise GrblError("Холостой ход запрещён: подъём пера не подтверждён Idle")
                if line in ("G1 Z0 F8000", "G1 Z5 F8000"):
                    self.driver._pen_state = "unknown"
                self._send(line)
                with self._lock:
                    self.state["sent"] += 1
                if line.startswith(("G0 ", "G1 ", "G4 ")):
                    self._idle()
                if line == "G1 Z0 F8000":
                    self.driver._pen_state = "up"
                elif line == "G1 Z5 F8000":
                    self.driver._pen_state = "down"
                    with self._lock:
                        self.state["stroke"] += 1
            while True:
                self._wait_permission()
                with self._lock:
                    if not self._pause.is_set() and not self._stop.is_set():
                        self.state["state"] = "completed"
                        break
        except Exception as exc:  # noqa: BLE001 - any sender failure must prevent further lines
            self.driver._pen_state = "unknown"
            if not self._stop.is_set():
                # The last accepted command may still be moving even if the response failed.
                with contextlib.suppress(GrblError):
                    self.driver.request_hold()
            with self._lock:
                if not self._stop.is_set():
                    self.state["state"] = "error"
                    self.state["error"] = explain_error(str(exc))
        finally:
            with self.driver._state_lock:
                self.driver._running = False


class SheetJobSession:
    """Session and BL preflight for the provisional sender, not yet wired to API."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._prepared: tuple[int, str, list[str]] | None = None
        self.sender: SheetSender | None = None

    def prepare(self, driver: GrblDriver, calibration: SheetCalibration, editor: EditorDocument) -> None:
        with self._lock, driver._io:
            self._prepared = None
            driver._check_ready()
            if driver._hold_requested.is_set():
                raise GrblError("После остановки переподключите плоттер")
            plan = preflight_editor_job(driver, calibration, editor)
            driver.set_pen(True)
            self._prepared = (driver.connection_generation, calibration.model_dump_json(), plan)

    def cancel(self) -> None:
        with self._lock:
            self._prepared = None

    def confirm(self, driver: GrblDriver, calibration: SheetCalibration, *, confirmed: bool) -> SheetSender:
        with self._lock, driver._io:
            prepared = self._prepared
            self._prepared = None
            if not confirmed or prepared is None:
                raise GrblError("Подтвердите левый нижний угол текущего сеанса")
            driver._check_ready()
            if prepared[0] != driver.connection_generation or prepared[1] != calibration.model_dump_json():
                raise GrblError("Подключение или калибровка изменились; повторите подготовку")
            if driver._pen_state != "up" or not driver.calibrated:
                raise GrblError("Подъём пера не подтверждён Idle")
            x, y, frame, offset = driver.capture_report_xy()
            if frame == "WPos":
                assert offset is not None
                machine_x, machine_y = x + offset[0], y + offset[1]
            else:
                machine_x, machine_y = x, y
            if calibration.machineOriginBL:
                bl = calibration.machineOriginBL
            elif calibration.coordinateFrame == "MPos":
                bl = calibration.corners.bl
            elif calibration.workOffsetXY:
                from backend.app.plotter.sheet_calibration import MachinePoint

                bl = MachinePoint(
                    x=calibration.corners.bl.x + calibration.workOffsetXY.x,
                    y=calibration.corners.bl.y + calibration.workOffsetXY.y,
                )
            else:
                raise GrblError("Для BL неизвестны машинные координаты")
            if abs(machine_x - bl.x) > 0.1 or abs(machine_y - bl.y) > 0.1:
                raise GrblError("Перо не находится у сохранённого BL: проверьте положение листа и координаты")
            driver.zero_here()
            x2, y2, frame2, offset2 = driver.capture_report_xy()
            if frame2 == "WPos":
                if abs(x2) > 0.02 or abs(y2) > 0.02 or offset2 is None:
                    raise GrblError("Ноль BL не подтверждён")
                actual_x, actual_y = x2 + offset2[0], y2 + offset2[1]
            else:
                actual_x, actual_y = x2, y2
            if abs(actual_x - machine_x) > 0.02 or abs(actual_y - machine_y) > 0.02:
                raise GrblError("Позиция изменилась при установке нуля BL")
            sender = SheetSender(driver)
            self.sender = sender
            with driver._state_lock:
                driver._running = True
            try:
                sender.start(prepared[2])
            except Exception:
                driver._running = False
                raise
            return sender
