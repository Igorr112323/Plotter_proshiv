"""Built-in verbatim reference transcription of ``samples/filled.pdf`` (КРН-2.1, page 7).

Used by ``ManualEditProvider`` for a 100% offline end-to-end run (button «Подставить эталон КРН»
or automatic match by filled PDF SHA-256 / layout geometry). Transcribed from 260–380 DPI crops;
author spelling («Пьезовый», «соприкосновение») is preserved verbatim.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

KRN_FILLED_SHA256 = "461a76ba564c3214789d16c70bc9965845de7997831bb28416375340bb26bc9a"
KRN_BLANK_SHA256 = "e163a9ac9bfcdffffa5b3b4112d04db5168fd93cffb7058d8eb6e1d194a3df2d"

SECTION_TEXTS: dict[str, dict[int, str]] = {
    "Назначение": {
        0: "предназначена для скашивания высокоурожайных и полеглых трав, а также",
        1: "мелкого кустарника с укладкой скошенной массы в прокос.",
    },
    "Агрегатирование": {
        0: "с тракторами тягового класса 0,9–1,4 (МТЗ-80/82, Т-40), ВОМ 540 об/мин.",
    },
    "Процесс работы": {
        0: "При движении агрегата крутящий момент от ВОМ трактора через",
        1: "карданную и клиноременную передачи, конический редуктор и цилиндрические шестерни внутри",
        2: "бруса передаётся четырём роторам, вращающимся попарно навстречу друг другу (2040 об/мин).",
        3: "Шарнирно закреплённые пластинчатые ножи под действием центробежной силы выходят в рабочее",
        4: "положение, выполняют беспородный срез стеблей со скоростью 65 м/с, подхватывают массу и выносят",
        5: "её над брусом. Ударившись о щиток полевого делителя, трава укладывается в ровный прокос,",
        6: "освобождая полосу для прохода колёс трактора.",
        7: "",
    },
}

LEGEND_BY_TEXT: dict[str, str] = {
    "режущий аппарат": "1",
    "внутренний башмак": "2",
    "делитель": "3",
    "наружный башмак": "4",
    "карданная передача": "5",
    "нож": "6",
}

# Diagram digit centroids (mm) in KRN-2.1 page 7
DIAGRAM_DIGITS: tuple[tuple[float, float, str], ...] = (
    (155.64, 127.00, "1"),
    (80.45, 128.27, "2"),
    (119.70, 143.32, "3"),
    (173.86, 142.30, "4"),
    (101.10, 61.72, "5"),
    (124.72, 110.10, "6"),
)

TABLE_LEFT_ITEMS: tuple[str, ...] = (
    "1. Высота среза трав (40–80 мм)",
    "2. Давление башмаков на почву",
    "3. Натяжение клиновых ремней",
    "4. Пьезовый предохранитель и прокос",
)

TABLE_RIGHT_ITEMS: tuple[str, ...] = (
    "Изменением длины центральной тяги навески (наклон\nдо 7°) и перестановкой башмаков.",
    "Натяжением пружин механизма уравновешивания\nнатяжными болтами (300–700 и 100–200 Н).",
    "Перемещением натяжного болта пружины привода до\nсоприкосновение витков.",
    "Затяжкой гайки пружины (на усилие 3000 Н);\nповоротом щитка полевого делителя.",
)

TABLE_LEFT_TEXT = "\n".join(TABLE_LEFT_ITEMS)
TABLE_RIGHT_TEXT = "\n".join(f"{i}. {t}" for i, t in enumerate(TABLE_RIGHT_ITEMS, start=1))

_ITEM_RE = re.compile(r"(?m)(?=^\s*[1-9]\d*[.)]\s+)|(?=\b[1-4]\.\s+[А-ЯЁA-Z])")


def pdf_sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def is_krn_filled_sha(sha256_hex: str | None) -> bool:
    return bool(sha256_hex) and sha256_hex.startswith(KRN_FILLED_SHA256[:16])


def match_diagram_digit(bbox_mm: tuple[float, float, float, float]) -> str | None:
    cx = 0.5 * (bbox_mm[0] + bbox_mm[2])
    cy = 0.5 * (bbox_mm[1] + bbox_mm[3])
    best: tuple[float, str] | None = None
    for rx, ry, label in DIAGRAM_DIGITS:
        d = (cx - rx) ** 2 + (cy - ry) ** 2
        if d <= 6.0**2 and (best is None or d < best[0]):
            best = (d, label)
    return best[1] if best else None


def split_numbered_items(text: str, expected: int = 4) -> list[str]:
    """Split cell text like ``1. ...\\n2. ...`` (or single-line ``1. А .. 2. Б ..``) into items."""
    clean = (text or "").replace("\r\n", "\n").strip()
    if not clean:
        return [""] * expected
    parts = [p.strip() for p in _ITEM_RE.split(clean) if p.strip()]
    items: list[str] = []
    for p in parts:
        norm = re.sub(r"^\s*[1-9]\d*[.)]\s*", "", p)
        norm = re.sub(r"\s*\n\s*", " ", norm).strip()
        items.append(norm)
    if len(items) < expected:
        items.extend([""] * (expected - len(items)))
    return items[:expected]
