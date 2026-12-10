"""Tests for minimal offline InkFlow Preview backend."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.services.handwriting.models import HandwritingProfile
from backend.app.services.handwriting.registry import ProfileRegistry
from backend.preview_app import TARGET_PROFILE_NAME, create_preview_app


def _make_test_db(tmp_path: Path, name: str = TARGET_PROFILE_NAME) -> Path:
    db_path = tmp_path / "profiles.db"
    reg = ProfileRegistry(db_path=db_path)
    profile = HandwritingProfile(
        id="test-my-handwriting",
        name=name,
        seed=12345,
        engine_version=1,
    )
    reg._save(profile)
    reg.close()
    return db_path


def test_preview_missing_profile_does_not_create_db(tmp_path: Path) -> None:
    missing_db = tmp_path / "nonexistent" / "profiles.db"
    app = create_preview_app(db_path=missing_db)
    client = TestClient(app)

    resp = client.get("/api/preview/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is False
    assert data["status"] == "missing_profile"
    assert "Мой почерк" in data["message"]
    assert not missing_db.exists()


def test_preview_renders_privet_mir_via_vector_engine_without_serial(tmp_path: Path, monkeypatch) -> None:
    # Ensure no serial module is imported or used
    monkeypatch.setitem(sys.modules, "serial", None)

    db_path = _make_test_db(tmp_path)
    app = create_preview_app(db_path=db_path)
    client = TestClient(app)

    status_resp = client.get("/api/preview/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["available"] is True

    render_resp = client.post("/api/preview/render", json={"text": "Привет, мир!"})
    assert render_resp.status_code == 200
    data = render_resp.json()
    assert data["available"] is True
    assert len(data["strokes_mm"]) > 0
    assert data["missing_chars"] == []
    assert data["truncated"] is False


def test_preview_reports_unsupported_chars(tmp_path: Path) -> None:
    db_path = _make_test_db(tmp_path)
    app = create_preview_app(db_path=db_path)
    client = TestClient(app)

    render_resp = client.post("/api/preview/render", json={"text": "Привет 🌟"})
    assert render_resp.status_code == 200
    data = render_resp.json()
    assert "🌟" in data["missing_chars"]
