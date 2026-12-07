from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.app.handwriting.photo_matcher import decode_photo, extract_ink_mask


def test_real_document_uses_blue_ink() -> None:
    image = decode_photo(Path("samples/filled.pdf").read_bytes())
    mask, kind = extract_ink_mask(image)
    assert kind == "blue"
    assert np.count_nonzero(mask) > 1000
    assert mask.shape == image.shape[:2]


def test_empty_and_bad_data() -> None:
    with pytest.raises(ValueError, match="изображение"):
        decode_photo(b"bad")
    blank = np.full((300, 300, 3), 255, np.uint8)
    with pytest.raises(ValueError, match="мало чернил"):
        extract_ink_mask(blank)


def test_black_fallback_and_blue_excludes_print() -> None:
    page = np.full((200, 500, 3), 255, np.uint8)
    cv2.putText(page, "PRINT", (10, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 2)
    cv2.putText(page, "ink", (10, 160), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (156, 66, 40), 2)
    mask, kind = extract_ink_mask(page)
    assert kind == "blue"
    assert not np.any(mask[:90])
    assert np.count_nonzero(mask[90:]) > 100
    page[90:] = 255
    mask, kind = extract_ink_mask(page)
    assert kind == "dark"
    assert np.count_nonzero(mask[:90]) > 100
