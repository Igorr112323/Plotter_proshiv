from __future__ import annotations

import platform

from fastapi.testclient import TestClient

from backend import __version__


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


def test_spa_is_served_when_frontend_is_built(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert 'lang="ru"' in response.text
    assert "InkFlow Studio" in response.text
