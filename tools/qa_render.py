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


CONTROL_TEXTS = {
    # the acceptance words: repeated letters inside a word
    "words": (
        "программа хорошо алло касса тонна\n"
        "длинный координата параллельно молоко ошибки\n"
    ),
    # repeated letters inside one word — the main acceptance case
    "repeats": (
        "программа хорошо алло касса тонна\n"
        "параллельно молоко ошибки шишкин\n"
        "ммм ллл ннн ооо ааа ппп ттт иии шшш ддд ууу ввв\n"
    ),
    # running text: capitals, digits, dates, punctuation
    "text": (
        "Сегодня я проверяю работу приложения. Оно аккуратно\n"
        "превращает печатный текст в живой рукописный почерк.\n\n"
        "Проверка цифр: 1234567890, дат — 9 декабря 2026 года.\n"
        "Пунктуация: запятая, точка с запятой; тире — вот так!\n"
    ),
    # the full alphabet + digits, one letter at a time
    "alphabet": (
        "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ\n"
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя\n"
        "0123456789 .,;:!?—()\n"
    ),
}


def _render_pages(text, seed, settings=None, step=0.08):
    settings = settings or HandwritingSettings()
    lib = get_library()
    layout = LayoutEngine(lib, settings).layout(DocText.from_plain(text))
    pages = Writer(lib, settings, seed).render_pages(layout,
                                                    sample_step_mm=step)
    out = []
    for page in pages:
        qimg = render_page_image(page, settings, dpi=DPI)
        buf = bytes(qimg.constBits())
        out.append(Image.frombytes("RGBA", (qimg.width(), qimg.height()),
                                   buf, "raw", "BGRA").convert("RGB"))
    return out


if __name__ == "__main__":
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "out/base"
    os.makedirs(out_dir, exist_ok=True)
    for name, text in CONTROL_TEXTS.items():
        pages = _render_pages(text, seed=12345)
        for i, img in enumerate(pages):
            suffix = "" if len(pages) == 1 else f"_{i + 1}"
            img.save(os.path.join(out_dir, f"{name}{suffix}.png"))
            if i == 0:
                img.save(os.path.join(out_dir, f"{name}.pdf"), "PDF",
                         resolution=DPI)
            print("saved", os.path.join(out_dir, f"{name}{suffix}.png"))
