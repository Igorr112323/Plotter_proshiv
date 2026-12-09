"""Offline sheet calibration and validated bilinear mapping (no hardware I/O)."""

from __future__ import annotations

import json
import math
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError, model_validator

from backend.app.core.config import get_settings

CornerName = Literal["br", "bl", "tl", "tr"]
CORNER_ORDER: tuple[CornerName, ...] = ("bl", "br", "tl", "tr")


class MachinePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: FiniteFloat = Field(ge=-100000, le=100000)
    y: FiniteFloat = Field(ge=-100000, le=100000)


class Corners(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bl: MachinePoint
    br: MachinePoint
    tl: MachinePoint
    tr: MachinePoint


def geometry_issues(corners: Corners, width: float, height: float) -> list[str]:
    """Validate all four sides, strict convexity and area, allowing either orientation."""
    edges = (
        ("bl", "br", width, "нижняя"),
        ("tl", "tr", width, "верхняя"),
        ("bl", "tl", height, "левая"),
        ("br", "tr", height, "правая"),
    )
    errors = []
    for a, b, expected, label in edges:
        p, q = getattr(corners, a), getattr(corners, b)
        length = math.hypot(q.x - p.x, q.y - p.y)
        if not 0.9 * expected <= length <= 1.1 * expected:
            errors.append(
                f"{label}: углы {a.upper()}–{b.upper()}, {length:.2f} мм (нужно {expected:.2f} ±10%)"
            )
    poly = [corners.bl, corners.br, corners.tr, corners.tl]
    crosses = []
    area_twice = 0.0
    for i, point in enumerate(poly):
        nxt, end = poly[(i + 1) % 4], poly[(i + 2) % 4]
        crosses.append((nxt.x - point.x) * (end.y - nxt.y) - (nxt.y - point.y) * (end.x - nxt.x))
        area_twice += point.x * nxt.y - point.y * nxt.x
    if not (all(c > 1e-8 for c in crosses) or all(c < -1e-8 for c in crosses)):
        errors.append("Углы BL, BR, TR, TL образуют невыпуклый или пересекающийся четырёхугольник")
    if abs(area_twice) / 2 <= 0.5 * width * height:
        errors.append("Площадь четырёхугольника должна превышать половину площади листа")
    return errors


def sheet_machine_fit(corners: Corners, frame: str, offset: MachinePoint | None) -> dict[str, object]:
    """Report the measured envelope against the stated 0..300 machine range."""
    if frame not in ("MPos", "WPos") or (frame == "WPos" and offset is None):
        raise ValueError("Неизвестная система координат или смещение WCO")
    ox = offset.x if frame == "WPos" and offset else 0.0
    oy = offset.y if frame == "WPos" and offset else 0.0
    points = [getattr(corners, name) for name in CORNER_ORDER]
    xs = [p.x + ox for p in points]
    ys = [p.y + oy for p in points]
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    angle = math.degrees(math.atan2(corners.br.y - corners.bl.y, corners.br.x - corners.bl.x))
    fits = min(xs) >= 0 and min(ys) >= 0 and max(xs) <= 300 and max(ys) <= 300
    message = None
    if not fits:
        message = (
            f"Лист повёрнут на {angle:.1f}°. Габариты {width:.1f}×{height:.1f} мм или расположение "
            "выходят за пределы машины 300×300 мм. Положите лист ровнее и внутри рабочей области; "
            "для A4 допустимый поворот около 0,8° при полном ходе."
        )
    return {
        "angleDegrees": angle,
        "widthMm": width,
        "heightMm": height,
        "minX": min(xs),
        "maxX": max(xs),
        "minY": min(ys),
        "maxY": max(ys),
        "fits": fits,
        "message": message,
    }


class RawCornerRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    point: MachinePoint
    coordinateFrame: Literal["MPos", "WPos"]
    workOffsetXY: MachinePoint | None = None


class SheetCalibration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    sheetWidthMm: FiniteFloat = Field(gt=0, le=1000)
    sheetHeightMm: FiniteFloat = Field(gt=0, le=1000)
    corners: Corners
    coordinateFrame: Literal["MPos", "WPos"] = "MPos"
    workOffsetXY: MachinePoint | None = None
    machineOriginBL: MachinePoint | None = None
    offsetsFromBL: Corners | None = None
    rawObservations: dict[CornerName, RawCornerRecord] | None = None
    penUpZ: FiniteFloat = Field(default=0, ge=-1000, le=1000)
    penDownZ: FiniteFloat = Field(default=5, ge=-1000, le=1000)
    createdAt: datetime
    port: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_calibration(self) -> SheetCalibration:
        if self.coordinateFrame == "WPos" and self.workOffsetXY is None:
            raise ValueError("Для WPos нужно известное смещение WCO")
        if self.offsetsFromBL is not None:
            for name in CORNER_ORDER:
                p = getattr(self.corners, name)
                off = getattr(self.offsetsFromBL, name)
                if not (
                    math.isclose(off.x, p.x - self.corners.bl.x, abs_tol=1e-6)
                    and math.isclose(off.y, p.y - self.corners.bl.y, abs_tol=1e-6)
                ):
                    raise ValueError("Смещения углов не соответствуют сохранённым координатам")
        errors = geometry_issues(self.corners, self.sheetWidthMm, self.sheetHeightMm)
        if errors:
            raise ValueError("; ".join(errors))
        if self.penUpZ == self.penDownZ:
            raise ValueError("Значения подъёма и опускания пера должны различаться")
        if self.createdAt.utcoffset() is None:
            raise ValueError("Дата калибровки должна содержать часовой пояс")
        return self

    def machine_point(self, x: float, y_up: float) -> MachinePoint:
        """Bilinear interpolation: page origin is bottom-left, Y points upward."""
        if not all(math.isfinite(v) for v in (x, y_up)) or not (
            0 <= x <= self.sheetWidthMm and 0 <= y_up <= self.sheetHeightMm
        ):
            raise ValueError("Точка за пределами листа")
        u, v = x / self.sheetWidthMm, y_up / self.sheetHeightMm
        c = self.corners
        return MachinePoint(
            x=(1 - v) * ((1 - u) * c.bl.x + u * c.br.x) + v * ((1 - u) * c.tl.x + u * c.tr.x),
            y=(1 - v) * ((1 - u) * c.bl.y + u * c.br.y) + v * ((1 - u) * c.tl.y + u * c.tr.y),
        )

    def work_offset(self, x: float, y_up: float) -> tuple[float, float]:
        point = self.machine_point(x, y_up)
        return point.x - self.corners.bl.x, point.y - self.corners.bl.y


def calibration_path() -> Path:
    return get_settings().data_dir / "calibration.json"


def load_calibration(path: Path | None = None) -> SheetCalibration | None:
    """Corrupt, invalid or absent files never cause application startup to fail."""
    try:
        return SheetCalibration.model_validate_json((path or calibration_path()).read_bytes())
    except (OSError, ValueError, ValidationError):
        return None


def save_calibration(calibration: SheetCalibration, path: Path | None = None) -> None:
    destination = path or calibration_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Unique temp file and atomic replace; old valid calibration remains on failure.
    name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, delete=False
        ) as tmp:
            name = tmp.name
            json.dump(calibration.model_dump(mode="json"), tmp, ensure_ascii=False, indent=2)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(name, destination)
    finally:
        if name is not None:
            Path(name).unlink(missing_ok=True)


def reset_calibration(path: Path | None = None) -> None:
    (path or calibration_path()).unlink(missing_ok=True)
