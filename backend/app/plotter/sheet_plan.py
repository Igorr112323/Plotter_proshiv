"""Offline 7C plan generation; deliberately does not send commands to hardware.

Document points are top-left-origin/Y-down, whereas sheet calibration uses Y-up.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence

from backend.app.plotter.sheet_calibration import SheetCalibration

Point = tuple[float, float]
MAX_SEGMENTS = 100000
MAX_INPUT_POINTS = 100000


def _num(value: float) -> str:
    # Avoid negative zero in commands and do not use exponent notation.
    if abs(value) < 0.0005:
        value = 0
    return f"{value:.3f}".rstrip("0").rstrip(".") or "0"


def _check_page_point(point: Point, calibration: SheetCalibration) -> None:
    x, y = point
    if not all(math.isfinite(v) for v in point) or not (
        0 <= x <= calibration.sheetWidthMm and 0 <= y <= calibration.sheetHeightMm
    ):
        raise ValueError("Штрих выходит за пределы листа")


def _mapped(point: Point, calibration: SheetCalibration) -> tuple[float, float]:
    _check_page_point(point, calibration)
    return calibration.work_offset(point[0], calibration.sheetHeightMm - point[1])


def _subdivide(a: Point, b: Point) -> list[Point]:
    count = max(1, math.ceil(math.dist(a, b)))  # sample at most one millimetre per segment
    if count > MAX_SEGMENTS:
        raise ValueError("Слишком длинный сегмент")
    return [(a[0] + (b[0] - a[0]) * i / count, a[1] + (b[1] - a[1]) * i / count) for i in range(1, count + 1)]


def build_sheet_plan(calibration: SheetCalibration, strokes: Sequence[Sequence[Point]]) -> list[str]:
    """Return one ASCII command per line; this function cannot start a physical job.

    Preconditions for a future sender (not implemented here): real calibrated sheet and pen,
    session-specific position confirmation at BL, state-safe one-at-a-time acknowledgements.
    """
    if calibration.penUpZ != 0 or calibration.penDownZ != 5:
        raise ValueError("Для этого режима ожидаются подтверждённые положения пера Z0 и Z5")
    if not strokes or not any(strokes):
        raise ValueError("Нет штрихов для печати")
    if sum(len(stroke) for stroke in strokes) > MAX_INPUT_POINTS:
        raise ValueError("Слишком много точек")
    lines = ["G21", "G90", "G1 Z0 F8000"]
    segments = 0
    for stroke in strokes:
        if not stroke:
            continue
        # Validate whole input, including a late out-of-sheet point, before returning any plan.
        for point in stroke:
            _check_page_point(point, calibration)
        x, y = _mapped(stroke[0], calibration)
        lines.extend((f"G0 X{_num(x)} Y{_num(y)} F5000", "G1 Z5 F8000", "G4 P0.2"))
        for a, b in itertools.pairwise(stroke):
            for point in _subdivide(a, b):
                segments += 1
                if segments > MAX_SEGMENTS:
                    raise ValueError("Слишком много сегментов задания")
                x, y = _mapped(point, calibration)
                lines.append(f"G1 X{_num(x)} Y{_num(y)} F1000")
        lines.extend(("G1 Z0 F8000", "G4 P0.2"))
    lines.extend(("G1 Z0 F8000", "G0 X0 Y0 F5000"))
    if any(not line or not line.isascii() or len(line) > 79 or "\n" in line for line in lines):
        raise ValueError("Недопустимая длина или формат команды")
    return lines
