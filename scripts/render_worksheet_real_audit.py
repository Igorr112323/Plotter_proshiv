"""Audit user-supplied worksheet photos. Input files are never copied into the repository."""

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
        raise SystemExit("Укажите два пути к фотографиям бланка")
    images = [Path(arg).read_bytes() for arg in sys.argv[1:]]
    with tempfile.TemporaryDirectory(prefix="inkflow-real-worksheet-") as temp:
        os.environ["INKFLOW_DATA_DIR"] = temp
        from backend.app.core import config
        from backend.app.handwriting.worksheet import extract_worksheet_pack
        from backend.app.services.handwriting.raster_ink import draw_physical_ink

        config.get_settings.cache_clear()
        result = extract_worksheet_pack(
            list(zip(images, ["1.png", "2.png"], strict=True)), "Реальный бланк", "full"
        )
        photo = cv2.imdecode(np.frombuffer(images[0], np.uint8), cv2.IMREAD_COLOR)
        fragment = photo[85:370, 25:610]
        w, h = 1920, 850
        canvas = np.full((h, w, 3), 245, np.uint8)
        labels = Labels(w, h)
        labels.text((25, 16), "Этап 6A.2 · реальные фото заполненного бланка", 25)
        labels.text((25, 65), "Фрагмент фото · ~77 DPI", 20)
        labels.text((670, 65), "Извлечённая база · единое перо", 20)
        labels.text((1315, 65), "Покрытие и предупреждения", 20)
        canvas[110:402, 25:625] = cv2.resize(fragment, (600, 292), interpolation=cv2.INTER_CUBIC)
        canvas[110:710, 670:1270] = 255
        for y in (230, 320, 410, 500, 590):
            cv2.line(canvas, (690, y), (1250, y), (228, 225, 218), 1, cv2.LINE_AA)
        strokes = result["preview"]["strokes_mm"]
        draw_physical_ink(
            canvas,
            strokes,
            px_per_mm=8,
            ox_px=570,
            oy_px=150,
            color=(156, 66, 40),
            width_mm=0.225,
            opacity=0.88,
        )
        labels.text((690, 640), "0,225 мм · #28429C · α = 0,88", 17)
        labels.text((1315, 115), f"Символов: {result['extracted_chars']} / 87", 20)
        labels.text((1315, 155), f"Вариантов: {result['total_variants']} / 229", 20)
        labels.text((1315, 195), f"Кириллица: {result['cyrillic_coverage_pct']}%", 20)
        labels.text((1315, 235), f"Пропуски: {', '.join(result['missing_chars']) or 'нет'}", 18)
        labels.text((1315, 270), f"Подставлены: {', '.join(result['substituted']) or 'нет'}", 18)
        labels.text((1315, 320), "Низкое разрешение: возможны", 18)
        labels.text((1315, 348), "рваные и искажённые буквы.", 18)
        labels.text((1315, 385), "Для лучшего качества: 300 DPI.", 18)
        labels.text((25, 770), "Число извлечённых клеток не гарантирует качество каждого глифа.", 18)
        labels.save(canvas, ROOT / "docs/previews/audit_worksheet_real_photos.png")
        print({k: v for k, v in result.items() if k != "preview"})


if __name__ == "__main__":
    main()
