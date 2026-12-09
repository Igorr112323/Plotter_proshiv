from __future__ import annotations

from pathlib import Path

import fitz
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.handwriting.worksheet import (
    _page_index,
    _rectify,
    extract_worksheet_pack,
    generate_worksheet_pdf,
    get_worksheet_layout,
)
from backend.app.services.handwriting.models import GenerateProfileRequest
from backend.app.services.handwriting.pack_models import CYR_LOWER, CYR_UPPER
from backend.app.services.handwriting.pack_store import get_pack_store
from backend.app.services.handwriting.registry import ARCHETYPES, get_profile_registry
from scripts.worksheet_fixture import image_bytes, render_sample_page


@pytest.mark.parametrize(("mode", "pages"), [("compact", 1), ("full", 2)])
def test_worksheet_a4_layout_and_markers(mode: str, pages: int) -> None:
    with fitz.open(stream=generate_worksheet_pdf("Новый почерк", mode), filetype="pdf") as doc:
        assert len(doc) == pages
        for page in doc:
            assert page.rect.width * 25.4 / 72 == pytest.approx(210, abs=0.01)
            assert page.rect.height * 25.4 / 72 == pytest.approx(297, abs=0.01)
            pix = page.get_pixmap(matrix=fitz.Matrix(200 / 72, 200 / 72), colorspace=fitz.csRGB)
            image = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
            for x, y in ((11.5, 11.5), (198.5, 11.5), (198.5, 285.5), (11.5, 285.5)):
                xp, yp = round(x * image.shape[1] / 210), round(y * image.shape[0] / 297)
                assert image[yp, xp + 15].mean() < 50
            assert image[round(11.5 * image.shape[0] / 297), round(11.5 * image.shape[1] / 210)].mean() > 220
    cells = [c for page in range(pages) for c in get_worksheet_layout(mode, page)]
    assert sum(c["char"] in CYR_LOWER for c in cells) == len(CYR_LOWER) * (2 if mode == "compact" else 4)
    assert sum(c["char"] in CYR_UPPER for c in cells) == len(CYR_UPPER) * (1 if mode == "compact" else 2)


def test_photo_e2e_imports_local_pack_and_previews(client: TestClient, isolated_data_dir: Path) -> None:
    _, photo = render_sample_page()
    response = client.post(
        "/api/handwriting/worksheet/import",
        data={"name": "Проба", "mode": "compact"},
        files=[("files", ("phone.png", image_bytes(photo), "image/png"))],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rotated_pages"] == 1
    assert body["cyrillic_coverage_pct"] >= 90
    assert "ё" not in body["missing_chars"]
    assert body["preview"]["strokes_mm"] and not body["preview"]["missing_chars"]
    assert "0.225" in body["preview"]["svg"] and "#28429C" in body["preview"]["svg"]
    pack = get_pack_store().get(body["pack_id"])
    assert all(ch in pack.glyphs for ch in CYR_LOWER)
    assert pack.info.pack_category == "cursive" and not pack.info.builtin
    assert get_pack_store().path_for(body["pack_id"]).is_relative_to(isolated_data_dir)
    assert any(
        p["info"]["pack_id"] == body["pack_id"] for p in client.get("/api/handwriting/packs").json()["packs"]
    )
    reg = get_profile_registry()
    _, _, _, specs = reg._sample_candidates(ARCHETYPES["school"], 16, np.random.default_rng(19))
    assert body["pack_id"] in {base for base, *_ in specs}
    assert reg.generate(GenerateProfileRequest(seed=123, candidates=16)).profile.base_pack_id in {
        "scan_student",
        body["pack_id"],
    }


def test_full_page_marks_survive_rotation_and_reverse_order(isolated_data_dir: Path) -> None:
    _, first = render_sample_page("full", 0)
    _, second = render_sample_page("full", 1)
    assert _page_index(_rectify(first)[0]) == 0
    assert _page_index(_rectify(second)[0]) == 1
    report = extract_worksheet_pack(
        [(image_bytes(second), "2.png"), (image_bytes(first), "1.png")], "Два листа", "full"
    )
    assert report["rotated_pages"] == 2
    assert report["cyrillic_coverage_pct"] >= 90
    assert report["total_variants"] >= 200


def test_invalid_and_empty_worksheet_are_reported(client: TestClient) -> None:
    pdf = client.get("/api/handwriting/worksheet/pdf?mode=compact")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert "attachment" in pdf.headers["content-disposition"]
    for filename, raw in (("bad.png", b"invalid"), ("blank.pdf", pdf.content)):
        result = client.post(
            "/api/handwriting/worksheet/import",
            data={"name": "Проба", "mode": "compact"},
            files={"files": (filename, raw, "application/octet-stream")},
        )
        assert result.status_code == 422
        assert isinstance(result.json()["detail"], str)
        assert any(word in result.json()["detail"] for word in ("фото", "чернила", "бланк"))
    img = np.full((1000, 700, 3), 255, np.uint8)
    result = client.post(
        "/api/handwriting/worksheet/import",
        data={"name": "Проба", "mode": "compact"},
        files={"files": ("empty.png", image_bytes(img), "image/png")},
    )
    assert result.status_code == 422 and "маркера" in result.json()["detail"]


def test_black_pen_under_gradient_is_extracted(isolated_data_dir: Path) -> None:
    _, image = render_sample_page()
    blue = (image[:, :, 0].astype(np.int16) - image[:, :, 2].astype(np.int16) > 20) & (image[:, :, 0] < 170)
    image[blue] = 25
    result = extract_worksheet_pack([(image_bytes(image), "black.png")], "Чёрная ручка", "compact")
    assert result["cyrillic_coverage_pct"] >= 90
    assert "ё" not in result["missing_chars"]


def test_low_resolution_full_worksheet(isolated_data_dir: Path) -> None:
    import cv2

    files = []
    for page in range(2):
        _, photo = render_sample_page("full", page)
        photo = cv2.resize(photo, (640, 876), interpolation=cv2.INTER_AREA)
        noise = np.random.default_rng(page).normal(0, 1.2, photo.shape)
        photo = np.uint8(np.clip(photo.astype(float) + noise, 0, 255))
        files.append((image_bytes(photo), f"{page}.png"))
    report = extract_worksheet_pack(files, "Низкое разрешение", "full")
    assert report["cyrillic_coverage_pct"] >= 95
    assert any("низкого разрешения" in w and "300 DPI" in w for w in report["warnings"])
    assert report["estimated_dpi"] == [77, 77]
    assert report["rotated_pages"] == 2


def test_rare_substitutions_and_missing_letters(isolated_data_dir: Path) -> None:
    import cv2

    omit = "ЪЫЬЭ%а"
    files = []
    for page in range(2):
        _, photo = render_sample_page("full", page, omit=omit)
        photo = cv2.resize(photo, (640, 876), interpolation=cv2.INTER_AREA)
        files.append((image_bytes(photo), f"{page}.png"))
    report = extract_worksheet_pack(files, "Пропуски", "full")
    assert set(report["substituted"]) == set("ЪЫЬЭ%")
    assert "а" in report["missing_chars"]
    assert "а:1" in report["missing_variants"]
    pack = get_pack_store().get(report["pack_id"])
    assert all(a.id.startswith("substituted_") for ch in "ЪЫЬЭ%" for a in pack.glyphs[ch])


def test_enhance_reduces_components_low_resolution(isolated_data_dir: Path) -> None:
    import cv2

    files = []
    for page in range(2):
        _, photo = render_sample_page("full", page)
        photo = cv2.resize(photo, (640, 876), interpolation=cv2.INTER_AREA)
        photo = np.uint8(
            np.clip(photo.astype(float) + np.random.default_rng(page).normal(0, 1.2, photo.shape), 0, 255)
        )
        files.append((image_bytes(photo), f"{page}.png"))
    before = extract_worksheet_pack(files, "Без улучшения", "full", False)
    after = extract_worksheet_pack(files, "Улучшение", "full", True)
    assert after["cyrillic_coverage_pct"] == 100
    assert after["extracted_chars"] == 87 and after["extracted_variants"] == 229
    assert after["ink_components_after"] < before["ink_components_after"]
    assert after["enhanced"] and not before["enhanced"]
    assert after["pack_id"] != before["pack_id"]
    assert "#28429C" in after["preview"]["svg"] and "0.225" in after["preview"]["svg"]
