"""Fail-closed subset of PDF content streams with explicit subpath boundaries.

Not every PDF preserves individual pen movements. Unsupported operators are rejected
rather than silently producing a partial trace. No OCR or text synthesis is used.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import fitz
from pypdf.generic import ContentStream, DecodedStreamObject

from backend.app.services.pdf_trace.vector import InkColor, Point, _flatten_cubic

DEFAULT_INK = InkColor()


@dataclass
class Graphics:
    transform: fitz.Matrix = field(default_factory=lambda: fitz.Matrix(1, 1))
    stroke: tuple[float, float, float] = (0, 0, 0)
    fill: tuple[float, float, float] = (0, 0, 0)

    def copy(self) -> Graphics:
        return Graphics(fitz.Matrix(self.transform), self.stroke, self.fill)


def extract_content_paths(page: fitz.Page, color: InkColor = DEFAULT_INK) -> list[list[Point]]:
    """Read supported vector paths in stream order; reject unmodelled PDF features."""
    if page.rotation and page.cropbox != page.mediabox:
        raise ValueError("Поворот вместе с обрезанной страницей PDF пока не поддерживается")
    if page.first_annot or page.first_widget:
        raise ValueError("Аннотации PDF не поддерживаются в векторном режиме")
    contents = page.get_contents()
    if not contents:
        return []
    stream = DecodedStreamObject()
    stream.set_data(b"\n".join(page.parent.xref_stream(xref) for xref in contents))
    try:
        operations = ContentStream(stream, None).operations
    except Exception as exc:
        raise ValueError("Не удалось разобрать содержимое страницы PDF") from exc
    if len(operations) > 1_000_000:
        raise ValueError("Слишком много команд в PDF")
    state = Graphics()
    stack: list[Graphics] = []
    paths: list[list[Point]] = []
    pending: list[list[Point]] = []
    current: list[Point] | None = None

    def numbers(values: list, n: int) -> list[float]:
        if len(values) != n:
            raise ValueError("Некорректные параметры команды PDF")
        try:
            result = [float(v) for v in values]
        except (TypeError, ValueError) as exc:
            raise ValueError("Некорректные числа в PDF") from exc
        if any(not math.isfinite(v) or abs(v) > 1e7 for v in result):
            raise ValueError("Некорректные координаты в PDF")
        return result

    def point(x: float, y: float) -> Point:
        p = fitz.Point(x, y) * state.transform * page.transformation_matrix * page.rotation_matrix
        return (p.x * 25.4 / 72, p.y * 25.4 / 72)

    def require_path() -> list[Point]:
        if current is None or not current:
            raise ValueError("PDF содержит траекторию без начальной точки")
        return current

    for operands, operator in operations:
        op = operator.decode("latin1")
        if op == "q":
            if operands:
                raise ValueError("Некорректная команда сохранения PDF")
            stack.append(state.copy())
        elif op == "Q":
            if not stack or operands:
                raise ValueError("Нарушен стек графического состояния PDF")
            state = stack.pop()
        elif op == "cm":
            state.transform = fitz.Matrix(*numbers(operands, 6)) * state.transform
        elif op in ("RG", "rg"):
            rgb = tuple(numbers(operands, 3))
            if any(v < 0 or v > 1 for v in rgb):
                raise ValueError("Некорректный цвет PDF")
            if op == "RG":
                state.stroke = rgb  # type: ignore[assignment]
            else:
                state.fill = rgb  # type: ignore[assignment]
        elif op in ("G", "g"):
            gray = numbers(operands, 1)[0]
            if not 0 <= gray <= 1:
                raise ValueError("Некорректный цвет PDF")
            if op == "G":
                state.stroke = (gray,) * 3
            else:
                state.fill = (gray,) * 3
        elif op == "m":
            x, y = numbers(operands, 2)
            current = [point(x, y)]
            pending.append(current)
        elif op == "l":
            x, y = numbers(operands, 2)
            require_path().append(point(x, y))
        elif op in ("c", "v", "y"):
            start = require_path()[-1]
            values = numbers(operands, 6 if op == "c" else 4)
            if op == "c":
                a, b, end = (point(*values[i : i + 2]) for i in (0, 2, 4))
            elif op == "v":
                a, b, end = start, point(*values[:2]), point(*values[2:])
            else:
                a, end = point(*values[:2]), point(*values[2:])
                b = end
            require_path().extend(_flatten_cubic((start, a, b, end))[1:])
        elif op == "re":
            x, y, w, h = numbers(operands, 4)
            current = [point(x, y), point(x + w, y), point(x + w, y + h), point(x, y + h), point(x, y)]
            pending.append(current)
        elif op == "h":
            path = require_path()
            if path[-1] != path[0]:
                path.append(path[0])
        elif op in ("S", "s", "f", "F", "f*", "B", "B*", "b", "b*", "n"):
            if op in ("s", "b", "b*"):
                path = require_path()
                if path[-1] != path[0]:
                    path.append(path[0])
            if op in ("f", "F", "f*", "B", "B*", "b", "b*") and color.matches(state.fill):
                raise ValueError("Залитые элементы выбранного цвета не являются векторными штрихами")
            if op in ("S", "s", "B", "B*", "b", "b*") and color.matches(state.stroke):
                paths.extend(path for path in pending if len(path) >= 2)
            pending = []
            current = None
        elif op == "d":
            if len(operands) != 2 or operands[0]:
                raise ValueError("Пунктирные линии PDF не поддерживаются")
        elif op in ("w", "J", "j", "M", "i"):
            # Line styling changes visual width, not the centreline geometry.
            continue
        else:
            raise ValueError(f"Неподдерживаемая конструкция PDF: {op}. Используйте растровую трассировку")
    if stack or pending:
        raise ValueError("Незавершённое графическое состояние или траектория PDF")
    return paths
