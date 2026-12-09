"""Read-only MPos capture for a 7C sheet draft; never moves a physical machine."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from backend.app.plotter.grbl import GrblDriver, GrblError
from backend.app.plotter.sheet_calibration import (
    CORNER_ORDER,
    Corners,
    MachinePoint,
    SheetCalibration,
    geometry_issues,
    load_calibration,
    reset_calibration,
    save_calibration,
)


class SheetWizard:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._draft: dict[str, Any] | None = None
        self._generation: int | None = None

    def state(self, driver: GrblDriver) -> dict[str, Any]:
        with self._lock:
            saved = load_calibration()
            draft = self._draft.copy() if self._draft else None
            if draft:
                draft["corners"] = dict(draft["corners"])
                draft["session_valid"] = (
                    self._generation == driver.connection_generation and driver.connection_port is not None
                )
            return {"saved": saved.model_dump(mode="json") if saved else None, "draft": draft}

    def start(self, driver: GrblDriver, width: float, height: float) -> dict[str, Any]:
        with self._lock, driver._io:
            if not driver.connection_port or not driver.snapshot()["report_mm_verified"]:
                raise GrblError("Подключите плоттер и проверьте, что координаты выдаются в миллиметрах")
            self._generation = driver.connection_generation
            self._draft = {
                "width": width,
                "height": height,
                "port": driver.connection_port,
                "corners": {},
                "errors": [],
                "frame": None,
                "work_offset_xy": None,
            }
            return self.state(driver)

    def capture(self, driver: GrblDriver, corner: str) -> dict[str, Any]:
        with self._lock, driver._io:
            if (
                self._draft is None
                or self._generation != driver.connection_generation
                or not driver.connection_port
            ):
                raise GrblError("Подключение изменилось: начните калибровку заново")
            points = self._draft["corners"]
            next_corner = next((name for name in CORNER_ORDER if name not in points), None)
            if corner not in CORNER_ORDER or (corner not in points and corner != next_corner):
                raise GrblError("Отмечайте углы по порядку или перезапишите уже отмеченный угол")
            x, y, frame, offset = driver.capture_report_xy()
            old_frame, old_offset = self._draft["frame"], self._draft["work_offset_xy"]
            if old_frame is not None and (frame != old_frame or offset != old_offset):
                raise GrblError("Система координат или WCO изменились: начните калибровку заново")
            self._draft["frame"], self._draft["work_offset_xy"] = frame, offset
            points[corner] = {"x": x, "y": y}
            if len(points) == 4:
                corners = Corners.model_validate(points)
                self._draft["errors"] = geometry_issues(corners, self._draft["width"], self._draft["height"])
            else:
                self._draft["errors"] = []
            return self.state(driver)

    def jog(self, driver: GrblDriver, dx: float, dy: float) -> dict[str, Any]:
        with self._lock, driver._io:
            if (
                self._draft is None
                or self._generation != driver.connection_generation
                or not driver.connection_port
            ):
                raise GrblError("Подключение изменилось: начните калибровку заново")
            corners = [(p["x"], p["y"]) for p in self._draft["corners"].values()]
            driver.sheet_relative_jog(dx, dy, corners, self._draft["frame"], self._draft["work_offset_xy"])
            return self.state(driver)

    def finish(self, driver: GrblDriver) -> dict[str, Any]:
        with self._lock, driver._io:
            if (
                self._draft is None
                or self._generation != driver.connection_generation
                or not driver.connection_port
            ):
                raise GrblError("Подключение изменилось: начните калибровку заново")
            if len(self._draft["corners"]) != 4:
                raise GrblError("Отметьте все четыре угла")
            if self._draft["errors"]:
                raise GrblError("Исправьте ошибки геометрии листа перед сохранением")
            try:
                result = SheetCalibration(
                    sheetWidthMm=self._draft["width"],
                    sheetHeightMm=self._draft["height"],
                    corners=Corners.model_validate(self._draft["corners"]),
                    coordinateFrame=self._draft["frame"],
                    workOffsetXY=MachinePoint(
                        x=self._draft["work_offset_xy"][0], y=self._draft["work_offset_xy"][1]
                    )
                    if self._draft["work_offset_xy"] is not None
                    else None,
                    penUpZ=0,
                    penDownZ=5,
                    createdAt=datetime.now(UTC),
                    port=self._draft["port"],
                )
                save_calibration(result)
            except (ValueError, ValidationError, OSError) as exc:
                raise GrblError(f"Не удалось сохранить калибровку: {exc}") from exc
            self._draft = None
            return self.state(driver)

    def reset(self, driver: GrblDriver) -> dict[str, Any]:
        with self._lock:
            try:
                reset_calibration()
            except OSError as exc:
                raise GrblError("Не удалось удалить калибровку") from exc
            self._draft, self._generation = None, None
            return self.state(driver)
