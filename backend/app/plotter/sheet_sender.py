"""Serial one-command-at-a-time sender for calibrated sheet jobs.

This module is intentionally not reachable from the API until session and control
integration is complete. It takes generated plans, never raw user G-code.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any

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
            if state == "idle":
                return
            if state.startswith(("alarm", "sleep", "door", "hold")):
                raise GrblError(f"Плоттер остановлен: {state}")
            time.sleep(0.1)
        raise GrblError("Истекло время ожидания Idle")

    def run(self, lines: list[str]) -> None:
        """Execute a previously generated plan synchronously; not an API entrypoint."""
        with self._lock:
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
            with self._lock:
                self.state["state"] = "completed"
        except Exception as exc:  # noqa: BLE001 - any sender failure must prevent further lines
            self.driver._pen_state = "unknown"
            with self._lock:
                self.state["state"] = "stopped" if self._stop.is_set() else "error"
                self.state["error"] = explain_error(str(exc))
