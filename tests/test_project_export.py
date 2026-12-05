from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient


def test_inkflow_project_roundtrip(client: TestClient) -> None:
    client.post("/api/documents/demo")
    client.patch("/api/settings", json={"theme": "dark", "clip_top_mm": 24.0})

    download = client.get("/api/project/download", params={"name": "Косилка КРН"})
    assert download.status_code == 200
    assert "attachment" in download.headers["content-disposition"]

    with zipfile.ZipFile(io.BytesIO(download.content)) as zf:
        assert {"manifest.json", "blocks.json", "documents/blank.pdf", "documents/filled.pdf"} <= set(
            zf.namelist()
        )

    # Mutate state, then reopen archive
    client.patch("/api/settings", json={"theme": "light", "clip_top_mm": 10.0})
    opened = client.post(
        "/api/project/open",
        files={"file": ("Косилка КРН.inkflow", download.content, "application/zip")},
    )
    assert opened.status_code == 200
    body = opened.json()
    assert body["manifest"]["name"] == "Косилка КРН"
    assert body["manifest"]["settings"]["theme"] == "dark"
    assert body["documents"]["blank"]["page_count"] == 1
    assert body["documents"]["filled"]["pages"][0]["is_raster_scan"] is True
    assert client.get("/api/settings").json()["clip_top_mm"] == 24.0


def test_open_project_rejects_invalid_archive(client: TestClient) -> None:
    bad = client.post(
        "/api/project/open",
        files={"file": ("bad.inkflow", b"not a zip", "application/zip")},
    )
    assert bad.status_code == 422

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("other.txt", "hello")
    missing_manifest = client.post(
        "/api/project/open",
        files={"file": ("empty.inkflow", buf.getvalue(), "application/zip")},
    )
    assert missing_manifest.status_code == 422


def test_svg_export_uses_real_millimetres(client: TestClient) -> None:
    client.patch("/api/settings", json={"clip_top_mm": 21.5})
    response = client.get("/api/exports/page.svg", params={"include_safe_zone": "true"})
    assert response.status_code == 200
    svg = response.text
    assert 'width="210mm"' in svg
    assert 'height="297mm"' in svg
    assert 'viewBox="0 0 210 297"' in svg
    assert 'id="plotter-safe-zone"' in svg
    assert 'y="21.5"' in svg
    assert 'id="handwriting"' in svg
