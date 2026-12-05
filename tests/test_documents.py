from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_samples_dir
from backend.app.services.demo_generator import DemoArtifacts


def test_demo_pair_matches_real_world_structure(client: TestClient, demo_pdfs: DemoArtifacts) -> None:
    response = client.post("/api/documents/demo")
    assert response.status_code == 200
    body = response.json()

    blank = body["blank"]
    assert blank["page_formats"] == ["A4"]
    b_page = blank["pages"][0]
    assert b_page["width_mm"] == pytest.approx(210.0, abs=0.05)
    assert b_page["height_mm"] == pytest.approx(297.0, abs=0.05)
    assert b_page["is_raster_scan"] is False
    expected_underscores = 11 if (get_samples_dir() / "blank.pdf").is_file() else 20
    assert b_page["underscore_spans"] == expected_underscores
    assert b_page["drawing_count"] > 0

    filled = body["filled"]
    f_page = filled["pages"][0]
    assert f_page["is_raster_scan"] is True
    assert f_page["text_chars"] == 0
    assert f_page["image_count"] == 1
    assert f_page["drawing_count"] == 0

    preview = client.get(f_page["preview_url"])
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/png"
    assert preview.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_upload_pdf_and_replace_role(client: TestClient, demo_pdfs: DemoArtifacts) -> None:
    pdf_bytes = demo_pdfs.blank_pdf.read_bytes()
    first = client.post(
        "/api/documents/upload?role=blank",
        files={"file": ("шаблон.pdf", pdf_bytes, "application/pdf")},
    )
    assert first.status_code == 201
    first_id = first.json()["document_id"]
    assert first.json()["filename"] == "шаблон.pdf"

    second = client.post(
        "/api/documents/upload?role=blank",
        files={"file": ("blank2.pdf", pdf_bytes, "application/pdf")},
    )
    assert second.status_code == 201
    second_id = second.json()["document_id"]
    assert second_id != first_id

    # Old replaced preview must be gone, new one available
    assert client.get(f"/api/documents/{first_id}/preview/0.png").status_code == 404
    assert client.get(f"/api/documents/{second_id}/preview/0.png").status_code == 200

    current = client.get("/api/documents/current").json()
    assert current["blank"]["document_id"] == second_id
    assert current["filled"] is None

    deleted = client.delete(f"/api/documents/{second_id}")
    assert deleted.status_code == 200
    assert deleted.json()["blank"] is None


def test_upload_rejects_non_pdf_and_corrupt_content(client: TestClient) -> None:
    wrong_ext = client.post(
        "/api/documents/upload?role=filled",
        files={"file": ("notes.txt", b"%PDF-1.4\nhello", "text/plain")},
    )
    assert wrong_ext.status_code == 400

    bad_magic = client.post(
        "/api/documents/upload?role=filled",
        files={"file": ("fake.pdf", b"NOT_A_PDF_AT_ALL", "application/pdf")},
    )
    assert bad_magic.status_code == 400

    truncated = client.post(
        "/api/documents/upload?role=filled",
        files={"file": ("broken.pdf", b"%PDF-1.4\nbroken", "application/pdf")},
    )
    assert truncated.status_code == 422
    assert "PDF" in truncated.json()["detail"]


def test_demo_endpoint_loads_both_roles(client: TestClient) -> None:
    body = client.post("/api/documents/demo").json()
    current = client.get("/api/documents/current").json()
    assert current == body
    assert current["blank"] is not None
    assert current["filled"] is not None
