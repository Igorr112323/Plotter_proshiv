"""Synthetic filled worksheet used by Stage 6A tests and the visual audit."""

from __future__ import annotations

import cv2
import fitz
import numpy as np

from backend.app.handwriting.worksheet import generate_worksheet_pdf, get_worksheet_layout
from backend.app.services.handwriting.pack_store import get_pack_store


def render_sample_page(mode: str = "compact", page: int = 0, omit: str = "") -> tuple[np.ndarray, np.ndarray]:
    pdf = generate_worksheet_pdf("Мой почерк", mode)
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        pix = doc[page].get_pixmap(matrix=fitz.Matrix(200 / 72, 200 / 72), colorspace=fitz.csRGB, alpha=False)
        sheet = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        blank = cv2.cvtColor(sheet, cv2.COLOR_RGB2BGR)
    image = blank.copy()
    h, w = image.shape[:2]
    pack = get_pack_store().get("scan_student")
    for cell in get_worksheet_layout(mode, page):
        if cell["char"] in omit:
            continue
        allos = pack.glyphs.get(cell["char"])
        if not allos:
            continue
        glyph = allos[(cell["variant"] - 1) % len(allos)]
        xh = 5.5 * w / 210
        baseline = cell["baseline"] * h / 297
        xmin = min(x for st in glyph.strokes for x, _ in st)
        xmax = max(x for st in glyph.strokes for x, _ in st)
        sx = min(xh, 12 * w / 210 / max(0.1, xmax - xmin))
        ox = (cell["x"] + 1.5) * w / 210 - xmin * sx
        for stroke in glyph.strokes + glyph.post:
            pts = np.asarray([(round(ox + x * sx), round(baseline + y * xh)) for x, y in stroke], np.int32)
            if len(pts) >= 2:
                cv2.polylines(image, [pts], False, (156, 66, 40), 2, cv2.LINE_AA)
    source = np.float32([(0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1)])
    dest = np.float32([(30, 70), (w - 60, 10), (w - 10, h - 20), (70, h - 65)])
    image = cv2.warpPerspective(
        image, cv2.getPerspectiveTransform(source, dest), (w, h), borderValue=(230,) * 3
    )
    grad = np.linspace(0.67, 1.0, w)[None, :, None]
    image = np.clip(image.astype(np.float32) * grad, 0, 255).astype(np.uint8)
    image = cv2.GaussianBlur(image, (3, 3), 0.4)
    return blank, cv2.rotate(image, cv2.ROTATE_180)


def image_bytes(image: np.ndarray) -> bytes:
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("Не удалось кодировать тестовое изображение")
    return encoded.tobytes()
