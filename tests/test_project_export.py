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


def test_v3_editor_roundtrip_and_v2_migration(client: TestClient) -> None:
    doc = {
        "pages": [
            {
                "id": "a4-page",
                "name": "Страница 1",
                "guides": [70.2],
                "layers": [
                    {
                        "id": "t",
                        "name": "Текст",
                        "type": "text",
                        "visible": True,
                        "locked": False,
                        "x": 20,
                        "baseline": 70.3,
                        "width": 80,
                        "text": "Пример",
                        "profileId": "",
                        "xHeight": 1.9,
                        "ascender": 1,
                        "descender": 0.8,
                        "letterSpacing": 0.14,
                        "wordSpacing": 0.85,
                        "linePitch": 5.69,
                        "align": "center",
                    },
                    {
                        "id": "l",
                        "name": "Выноска",
                        "type": "line",
                        "visible": True,
                        "locked": True,
                        "points": [{"x": 5, "y": 7}, {"x": 9, "y": 13}, {"x": 16, "y": 15}],
                        "arrow": True,
                    },
                ],
            },
            {"id": "page2", "name": "Страница 2", "guides": [], "layers": []},
        ],
        "activePageId": "a4-page",
    }
    response = client.post("/api/project/download-with-editor", json={"name": "Пример", "editor": doc})
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert "editor.json" in archive.namelist()
        assert archive.read("manifest.json")
    opened = client.post(
        "/api/project/open", files={"file": ("v3.inkflow", response.content, "application/zip")}
    )
    assert opened.status_code == 200
    assert opened.json()["editor"] == doc
    assert opened.json()["manifest"]["format_version"] == 3
    old = client.get("/api/project/download").content
    opened_old = client.post("/api/project/open", files={"file": ("v2.inkflow", old, "application/zip")})
    assert opened_old.status_code == 200 and opened_old.json()["editor"] is None
    updated = client.post("/api/project/download-with-editor", json={"name": "Обновлённый", "editor": doc})
    assert updated.status_code == 200


def test_v3_rejects_bad_editor_document(client: TestClient) -> None:
    bad = {"pages": [{"id": "p", "name": "1", "guides": [], "layers": []}], "activePageId": "other"}
    assert (
        client.post("/api/project/download-with-editor", json={"name": "Ошибка", "editor": bad}).status_code
        == 422
    )


def test_editor_exports_after_project_roundtrip(client: TestClient) -> None:
    import json

    import fitz

    from backend.app.services.handwriting.online_export import offsets_to_strokes

    generated = client.post("/api/handwriting/profiles/generate", json={"candidates": 64})
    assert generated.status_code == 200
    profile_id = generated.json()["profile"]["id"]
    doc = {
        "pages": [
            {
                "id": "p",
                "name": "Страница",
                "guides": [50],
                "layers": [
                    {
                        "id": "t",
                        "name": "Текст",
                        "type": "text",
                        "visible": True,
                        "locked": False,
                        "x": 20,
                        "baseline": 70,
                        "width": 80,
                        "text": "Пример",
                        "profileId": profile_id,
                        "xHeight": 1.9,
                        "ascender": 1,
                        "descender": 0.8,
                    },
                    {
                        "id": "line",
                        "name": "Стрелка",
                        "type": "line",
                        "visible": True,
                        "locked": False,
                        "points": [{"x": 10, "y": 10}, {"x": 20, "y": 10}, {"x": 30, "y": 20}],
                        "arrow": True,
                    },
                    {
                        "id": "hidden",
                        "name": "Скрытый",
                        "type": "line",
                        "visible": False,
                        "locked": False,
                        "points": [{"x": 1, "y": 1}, {"x": 3, "y": 3}],
                        "arrow": False,
                    },
                ],
            }
        ],
        "activePageId": "p",
    }
    saved = client.post("/api/project/download-with-editor", json={"name": "Тест", "editor": doc})
    assert saved.status_code == 200
    opened = client.post("/api/project/open", files={"file": ("x.inkflow", saved.content, "application/zip")})
    assert opened.status_code == 200
    body = {"editor": opened.json()["editor"], "page": 0}
    svg = client.post("/api/exports/editor/svg", json=body)
    assert svg.status_code == 200, svg.text
    assert (
        svg.text.index('data-layer-id="guide-0"')
        < svg.text.index('data-layer-id="t"')
        < svg.text.index('data-layer-id="line"')
    )
    assert 'data-layer-id="hidden"' not in svg.text
    trajectories = client.post("/api/exports/editor/jsonl", json=body)
    assert trajectories.status_code == 200
    records = [json.loads(line) for line in trajectories.text.splitlines()]
    assert [r["block_id"] for r in records] == ["guide-0", "t", "line"]
    decoded = offsets_to_strokes(records[2]["start_mm"], records[2]["offsets"])
    assert len(decoded) == 2
    assert decoded[0] == [(10, 10), (20, 10), (30, 20)]
    pdf = client.post("/api/exports/editor/pdf", json=body)
    assert pdf.status_code == 200
    with fitz.open(stream=pdf.content, filetype="pdf") as document:
        assert len(document[0].get_drawings()) >= 3
    png = client.post("/api/exports/editor/png", json=body)
    assert png.status_code == 200
    pix = fitz.Pixmap(png.content)
    assert pix.width in (2480, 2481) and pix.height in (3507, 3508)
    assert pix.xres == 300 and pix.yres == 300


def test_explicit_v2_archive_migration_and_legacy_manifest_reader(client: TestClient) -> None:
    import json

    from backend.app.models.common import ProjectManifest

    legacy = client.get("/api/project/download").content
    old = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(legacy)) as source, zipfile.ZipFile(old, "w") as dest:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "manifest.json":
                manifest = json.loads(data)
                manifest["format_version"] = 2
                data = json.dumps(manifest).encode()
            dest.writestr(item.filename, data)
    opened = client.post(
        "/api/project/open", files={"file": ("old.inkflow", old.getvalue(), "application/zip")}
    )
    assert opened.status_code == 200 and opened.json()["editor"] is None
    doc = {"pages": [{"id": "p", "name": "1", "guides": [], "layers": []}], "activePageId": "p"}
    migrated = client.post("/api/project/download-with-editor", json={"name": "Новый", "editor": doc})
    assert migrated.status_code == 200
    with zipfile.ZipFile(io.BytesIO(migrated.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format_version"] == 3
        # The legacy manifest schema allows unknown fields and unknown archive members.
        manifest["future_field"] = {"ignored": True}
        assert ProjectManifest.model_validate(manifest).name == "Новый"
        assert "editor.json" in archive.namelist()
