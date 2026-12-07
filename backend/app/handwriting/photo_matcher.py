"""Experimental image preparation for the Stage 6B photo matcher.

The mask is only an input to a future matcher: it does not identify writers.
"""

from __future__ import annotations

import cv2
import fitz
import numpy as np

_MAX_BYTES = 20 * 1024 * 1024
_MAX_PIXELS = 40_000_000


def decode_photo(data: bytes) -> np.ndarray:
    """Decode an image or the first page of a PDF as BGR at approximately 200 DPI."""
    if not data or len(data) > _MAX_BYTES:
        raise ValueError("Файл пуст или превышает 20 МБ")
    if data.startswith(b"%PDF-"):
        try:
            with fitz.open(stream=data, filetype="pdf") as doc:
                if not len(doc):
                    raise ValueError("PDF не содержит страниц")
                page = doc[0]
                scale = 200 / 72
                if page.rect.width * page.rect.height * scale**2 > _MAX_PIXELS:
                    raise ValueError("Страница PDF слишком большая")
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
                rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
                return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        except (RuntimeError, fitz.FileDataError) as exc:
            raise ValueError("Не удалось прочитать PDF") from exc
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Не удалось прочитать изображение; выберите JPG, PNG или PDF")
    if image.shape[0] * image.shape[1] > _MAX_PIXELS:
        raise ValueError("Изображение слишком большое")
    return image


def extract_ink_mask(image: np.ndarray) -> tuple[np.ndarray, str]:
    """Separate blue ink where present; use locally normalized dark ink otherwise.

    Black-only scans cannot reliably distinguish handwriting from print, so callers
    must not treat the fallback as a handwriting classifier.
    """
    if image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("Неверный формат изображения")
    b, g, r = cv2.split(image)
    blue = (
        (b.astype(np.int16) - r.astype(np.int16) >= 18)
        & (b.astype(np.int16) - g.astype(np.int16) >= 5)
        & (r < 210)
    )
    if np.count_nonzero(blue) >= 100:
        mask = blue.astype(np.uint8) * 255
        kind = "blue"
    else:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        background = cv2.GaussianBlur(gray, (0, 0), 15)
        normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
        mask = (normalized < 165).astype(np.uint8) * 255
        kind = "dark"
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = np.zeros(n, dtype=np.uint8)
    for i in range(1, n):
        _, _, w, h, area = stats[i]
        if area >= 3 and w < image.shape[1] * 0.8 and h < image.shape[0] * 0.8:
            keep[i] = 255
    mask = keep[labels]
    if np.count_nonzero(mask) < 100 or np.count_nonzero(keep) < 3:
        raise ValueError("Слишком мало чернил: загрузите чёткий фрагмент с несколькими словами")
    return mask, kind
