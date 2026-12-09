"""Compare worksheet imports from two local photos without copying photos to the repository."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from render_handwriting_audit import Labels  # noqa: E402


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("Укажите два пути к фото")
    images = [Path(arg).read_bytes() for arg in sys.argv[1:]]
    with tempfile.TemporaryDirectory(prefix="worksheet-enhance-audit-") as temp:
        os.environ["INKFLOW_DATA_DIR"] = temp
        from backend.app.core import config
        from backend.app.handwriting.worksheet import (
            _SX,
            _SY,
            _rectify,
            extract_worksheet_pack,
            get_worksheet_layout,
        )
        from backend.app.services.handwriting.raster_ink import draw_physical_ink

        config.get_settings.cache_clear()
        files = list(zip(images, ["1.png", "2.png"], strict=True))
        results = [extract_worksheet_pack(files, "Пример", "full", enhance) for enhance in (False, True)]
        photo = cv2.imdecode(np.frombuffer(images[0], np.uint8), cv2.IMREAD_COLOR)
        canvas = np.full((1040, 1920, 3), 245, np.uint8)
        labels = Labels(1920, 1040)
        labels.text((30, 20), "Этап 6A.3 · те же клетки и фраза до и после обработки", 26)
        cells = get_worksheet_layout("full", 0)[:8]
        for i, enhanced in enumerate((False, True)):
            x = 30 + i * 950
            r = results[i]
            labels.text(
                (x, 80), "После · программное улучшение" if enhanced else "До · импорт 6A.2 (~77 DPI)", 22
            )
            sheet, _ = _rectify(photo, enhance=enhanced)
            masks = []
            for cell in cells:
                x0, y0, x1, y1 = cell["write_rect"]
                crop = sheet[round(y0 * _SY) : round(y1 * _SY), round(x0 * _SX) : round(x1 * _SX)]
                gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                background = cv2.GaussianBlur(gray, (0, 0), 15)
                normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
                chroma = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)[:, :, 2].astype(np.float32)
                blue = (cv2.GaussianBlur(chroma, (0, 0), 15) - chroma > 5) & (normalized < 220)
                ink = ((normalized < 215) | blue).astype(np.uint8) * 255
                if enhanced:
                    ink = cv2.morphologyEx(
                        ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
                    )
                masks.append(cv2.cvtColor(255 - ink, cv2.COLOR_GRAY2BGR))
            strip = cv2.resize(np.hstack(masks), (880, 140), interpolation=cv2.INTER_NEAREST)
            canvas[130:270, x : x + 880] = strip
            labels.text((x, 295), "Фраза извлечённой базой · 0,225 мм / #28429C / α=0,88", 18)
            canvas[330:520, x : x + 880] = 255
            draw_physical_ink(
                canvas,
                r["preview"]["strokes_mm"],
                px_per_mm=10,
                ox_px=x - 120,
                oy_px=360,
                color=(156, 66, 40),
                width_mm=0.225,
                opacity=0.88,
            )
            labels.text(
                (x, 555), f"Знаков: {r['extracted_chars']}/87 · вариантов: {r['extracted_variants']}/229", 19
            )
            labels.text(
                (x, 590),
                f"Компонентов масок: {r['ink_components_after']} · мелких: {r['micro_components_after']}",
                19,
            )
            labels.text((x, 625), f"Клетки у края: {', '.join(r['edge_clipped']) or 'нет'}", 17)
        labels.text(
            (30, 740), "Меньше компонент — индикатор непрерывности, но не гарантия правильных форм.", 19
        )
        labels.text((30, 775), "Разрывы размером до одного пикселя маски могут быть соединены ошибочно.", 19)
        labels.text(
            (30, 810), "Новые детали не создаются: исходник по-прежнему ~77 DPI, возможны искажения.", 19
        )
        labels.save(canvas, ROOT / "docs/previews/audit_worksheet_enhance.png")
        for result in results:
            print({k: v for k, v in result.items() if k != "preview"})


if __name__ == "__main__":
    main()
