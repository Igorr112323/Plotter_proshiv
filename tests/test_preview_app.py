"""Tests for minimal offline InkFlow Preview backend."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

from backend.preview_app import create_preview_app


def test_preview_builtin_profile_ready_without_db(tmp_path: Path) -> None:
    missing_db = tmp_path / "nonexistent" / "profiles.db"
    app = create_preview_app(db_path=missing_db)
    client = TestClient(app)

    resp = client.get("/api/preview/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is True
    assert data["status"] == "ready"
    assert not missing_db.exists()


def test_preview_renders_privet_mir_via_vector_engine_without_serial(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "serial", None)

    app = create_preview_app(db_path=tmp_path / "profiles.db")
    client = TestClient(app)

    render_resp = client.post("/api/preview/render", json={"text": "Привет, мир!"})
    assert render_resp.status_code == 200
    data = render_resp.json()
    assert data["available"] is True
    assert len(data["strokes_mm"]) > 0
    assert data["missing_chars"] == []
    assert data["truncated"] is False


def test_preview_reports_unsupported_chars(tmp_path: Path) -> None:
    app = create_preview_app(db_path=tmp_path / "profiles.db")
    client = TestClient(app)

    render_resp = client.post("/api/preview/render", json={"text": "Привет 🌟"})
    assert render_resp.status_code == 200
    data = render_resp.json()
    assert "🌟" in data["missing_chars"]
