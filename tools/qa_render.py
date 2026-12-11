"""Dev QA: render sample sheets via the production Qt pipeline.

Usage:  .venv/bin/python tools/qa_render.py out.png
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

from handwriter.core.config import HandwritingSettings  # noqa: E402
from handwriter.core.document import DocText  # noqa: E402
from handwriter.core.export import render_page_image  # noqa: E402
from handwriter.core.glyphlib import get_library  # noqa: E402
from handwriter.core.layout import LayoutEngine  # noqa: E402
from handwriter.core.writer import Writer  # noqa: E402

DPI = 160


def render_to_image(text: str, settings: HandwritingSettings, seed: int,
                    sample_step: float = 0.12) -> Image.Image:
    lib = get_library()
    doc = DocText.from_plain(text)
    layout = LayoutEngine(lib, settings).layout(doc)
    writer = Writer(lib, settings, seed)
    pages = writer.render_pages(layout, sample_step_mm=sample_step)

    w_px = int(settings.page_w_mm / 25.4 * DPI)
    h_px = int(settings.page_h_mm / 25.4 * DPI)

    n = len(pages)
    img = Image.new("RGB", (w_px * 2 if n > 1 else w_px,
                            h_px * ((n + 1) // 2)), "white")
    for i, page in enumerate(pages):
        qimg = render_page_image(page, settings, dpi=DPI)
        data = qimg.constBits()
        # QImage -> PIL
        buf = bytes(data)
        pil = Image.frombytes("RGBA", (qimg.width(), qimg.height()), buf,
                              "raw", "BGRA").convert("RGB")
        ox = (i % 2) * w_px
        oy = (i // 2) * h_px
        img.paste(pil, (ox, oy))
    return img


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else ".tmp_qa/qa.png"
    text = sys.argv[2] if len(sys.argv) > 2 else (
        "Сегодня я проверяю работу приложения. Оно аккуратно превращает\n"
        "печатный текст в живой рукописный почерк.\n\n"
        "Проверка цифр: 1234567890, дат — 9 декабря 2026 года.\n"
        "Пунктуация: запятая, точка с запятой; тире — вот так!\n")
    img = render_to_image(text, HandwritingSettings(), seed=5)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    img.save(out)
    print("saved", out, img.size)
