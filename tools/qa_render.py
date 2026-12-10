"""Dev QA: render sample sheets with PIL for visual inspection.

Usage:  .venv/bin/python tools/qa_render.py out.png
"""

from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw  # noqa: E402

from handwriter.core.config import HandwritingSettings  # noqa: E402
from handwriter.core.document import DocText  # noqa: E402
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
    scale = DPI / 25.4

    n = len(pages)
    img = Image.new("L", (w_px * 2 if n > 1 else w_px,
                          h_px * ((n + 1) // 2)), 255)
    draw = ImageDraw.Draw(img)
    for i, page in enumerate(pages):
        ox = (i % 2) * w_px
        oy = (i // 2) * h_px
        # frame
        draw.rectangle([ox + 1, oy + 1, ox + w_px - 2, oy + h_px - 2], outline=210)
        for ink in page.polygons:
            poly = ink.pts
            if len(poly) < 3:
                continue
            m = len(poly) // 2
            # ribbon = left offsets + reversed right offsets -> recover centerline
            centers, radii = [], []
            for j in range(m):
                a = poly[j]
                b = poly[len(poly) - 1 - j]
                centers.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
                radii.append(max(0.02, math.hypot(a[0] - b[0], a[1] - b[1]) / 2))
            pts = [(ox + x * scale, oy + y * scale) for x, y in centers]
            rr = [r * scale for r in radii]
            for j in range(len(pts)):
                r = rr[j]
                if j:
                    d0 = pts[j - 1]
                    d1 = pts[j]
                    w = max(1, int(round(min(rr[j - 1], r) * 2)))
                    draw.line([d0, d1], fill=40, width=w)
                draw.ellipse([pts[j][0] - r, pts[j][1] - r,
                              pts[j][0] + r, pts[j][1] + r], fill=40)
    return img


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/qa.png"
    s = HandwritingSettings(x_height_mm=4.0, line_height_mm=11.0,
                            margin_left_mm=18, margin_right_mm=18,
                            margin_top_mm=16, margin_bottom_mm=14)
    text = (
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя\n"
        "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ\n"
        "ко ку ка ке ки бы вы мы на он но ты\n"
        "Это рукописный текст, который выглядит так,\n"
        "будто его написал живой человек от руки.\n"
        "Съешь ещё этих мягких французских булок.\n"
        "0123456789 — тире, запятая, точка; вопрос?\n"
    )
    img = render_to_image(text, s, seed=42)
    img.save(out)
    print("saved", out, img.size)


if __name__ == "__main__":
    main()
