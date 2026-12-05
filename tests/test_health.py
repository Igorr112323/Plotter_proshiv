from __future__ import annotations

import platform
from pathlib import Path

from fastapi.testclient import TestClient

from backend import __version__
from backend.app.main import create_app


def test_health_returns_ok_and_capabilities(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app_name"] == "InkFlow Studio"
    assert body["version"] == __version__
    assert body["platform"] == platform.system()
    assert body["python_version"] == platform.python_version()
    assert body["capabilities"]["units"] == "mm"
    assert body["capabilities"]["ui_language"] == "ru"
    assert body["capabilities"]["virtual_simulator"] is True


def test_system_info_reports_library_versions(client: TestClient) -> None:
    response = client.get("/api/system/info")
    assert response.status_code == 200
    body = response.json()
    assert body["libraries"]["pymupdf"]
    assert body["libraries"]["opencv"].startswith("4.")
    assert "data_dir" in body


def test_unknown_api_route_returns_json_404(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json()["detail"] == "Маршрут API не найден"


def test_spa_is_served_from_dist_with_fallback(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><html lang="ru"><head><title>InkFlow Studio</title></head><body></body></html>',
        encoding="utf-8",
    )
    (dist / "icon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
    secret = tmp_path / "secret.txt"
    secret.write_text("do-not-serve", encoding="utf-8")

    spa_client = TestClient(create_app(dist))
    for route in ("/", "/editor", "/projects/123"):
        resp = spa_client.get(route)
        assert resp.status_code == 200
        assert 'lang="ru"' in resp.text
        assert "InkFlow Studio" in resp.text

    assert spa_client.get("/assets/app.js").status_code == 200
    assert spa_client.get("/icon.svg").headers["content-type"].startswith("image/svg+xml")
    # Unknown API routes must stay JSON 404 even when SPA fallback is mounted
    assert spa_client.get("/api/missing").status_code == 404
    assert spa_client.get("/api/missing").json()["detail"] == "Маршрут API не найден"
    # Path traversal outside dist is never served as a file (falls back to index.html)
    traversal = spa_client.get("/..%2Fsecret.txt")
    assert "do-not-serve" not in traversal.text


def test_missing_frontend_dist_returns_helpful_503(tmp_path: Path) -> None:
    empty_client = TestClient(create_app(tmp_path / "not-built"))
    resp = empty_client.get("/")
    assert resp.status_code == 503
    assert "Frontend не собран" in resp.json()["detail"]
