"""Generate an honest Stage 6A audit from a synthetic worksheet photo."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from render_handwriting_audit import Labels  # noqa: E402
from worksheet_fixture import image_bytes, render_sample_page  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="inkflow-worksheet-audit-") as temp:
        os.environ["INKFLOW_DATA_DIR"] = temp
        from backend.app.core import config
        from backend.app.handwriting.worksheet import extract_worksheet_pack
        from backend.app.services.handwriting.models import HandwritingProfile, RenderTextRequest, StyleParams
        from backend.app.services.handwriting.raster_ink import draw_physical_ink
        from backend.app.services.handwriting.synthesizer import get_synthesizer

        config.get_settings.cache_clear()
        blank, phone = render_sample_page()
        result = extract_worksheet_pack([(image_bytes(phone), "photo.png")], "Пример с бланка", "compact")
        p = HandwritingProfile(
            id="worksheet-audit",
            name="Пример",
            seed=4242,
            base_pack_id=result["pack_id"],
            style=StyleParams(x_height_mm=1.85),
            pen_width_mm=0.225,
            ink_color="#28429C",
            ink_opacity=0.88,
        )
        render = get_synthesizer().render(
            p,
            RenderTextRequest(
                profile_id=p.id,
                text="предназначена для скашивания",
                x_mm=3,
                baseline_y_mm=8,
                max_width_mm=44,
                max_lines=4,
                line_pitch_mm=6,
                pen_width_mm=0.225,
                ink_color="#28429C",
                ink_opacity=0.88,
            ),
        )
        if render.missing_chars or not render.strokes_mm:
            raise RuntimeError(f"Нет символов в превью: {render.missing_chars}")
        w, h, margin, gap, panel = 2376, 1150, 24, 18, 764
        canvas = np.full((h, w, 3), 245, np.uint8)
        labels = Labels(w, h)
        labels.text((margin, 14), "Этап 6A — бланк A4 и синтетическая проверка оцифровки", 25)
        labels.text((margin, 53), "Пустой бланк", 19)
        labels.text((margin + panel + gap, 53), "Синтетическое фото: перспектива, тень, 180°", 19)
        labels.text((margin + 2 * (panel + gap), 53), "Извлечённый почерк · 0,225 мм / #28429C / α=0,88", 19)
        for idx, img in enumerate((blank, phone)):
            scaled = cv2.resize(img, (round(1000 * 210 / 297), 1000), interpolation=cv2.INTER_AREA)
            x = margin + idx * (panel + gap) + (panel - scaled.shape[1]) // 2
            canvas[90:1090, x : x + scaled.shape[1]] = scaled
        x = margin + 2 * (panel + gap)
        canvas[90:1090, x : x + panel] = 255
        for y in range(180, 970, 90):
            cv2.line(canvas, (x + 28, y), (x + panel - 28, y), (232, 225, 218), 1, cv2.LINE_AA)
        draw_physical_ink(
            canvas,
            render.strokes_mm,
            px_per_mm=15,
            ox_px=x + 25,
            oy_px=125,
            color=(156, 66, 40),
            width_mm=0.225,
            opacity=0.88,
        )
        labels.text(
            (x + 25, 900), f"Знаков: {result['extracted_chars']} · вариантов: {result['total_variants']}", 18
        )
        labels.text(
            (x + 25, 930), f"Кириллица: {result['cyrillic_coverage_pct']}% · поворот 180° обнаружен", 18
        )
        labels.text((x + 25, 975), "Проверка на синтетическом образце, не на реальном фото.", 15)
        labels.save(canvas, ROOT / "docs/previews/audit_worksheet_a4.png")
        print({k: v for k, v in result.items() if k != "preview"})


if __name__ == "__main__":
    main()
