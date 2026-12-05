from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_BLANK = REPO_ROOT / "samples" / "blank.pdf"
REAL_FILLED = REPO_ROOT / "samples" / "filled.pdf"

pytestmark = pytest.mark.skipif(
    not (REAL_BLANK.is_file() and REAL_FILLED.is_file()),
    reason="Real KRN-2.1 sample PDFs are not present",
)


def test_analysis_requires_at_least_one_document(client: TestClient) -> None:
    response = client.post("/api/analysis/run", json={})
    assert response.status_code == 400
    assert "Загрузите хотя бы один PDF" in response.json()["detail"]


def test_analysis_api_run_artifacts_and_exclusions(client: TestClient) -> None:
    for role, path in (("blank", REAL_BLANK), ("filled", REAL_FILLED)):
        up = client.post(
            f"/api/documents/upload?role={role}",
            files={"file": (path.name, path.read_bytes(), "application/pdf")},
        )
        assert up.status_code == 201

    run = client.post("/api/analysis/run", json={"dpi": 200})
    assert run.status_code == 200
    analysis = run.json()
    analysis_id = analysis["analysis_id"]
    assert analysis["mode"] == "subtract_blank"
    assert analysis["summary"]["lined_text"] == 10
    assert analysis["summary"]["table_text"] == 2
    assert analysis["summary"]["callout_drawing"] == 3

    current = client.get("/api/analysis/current")
    assert current.status_code == 200
    assert current.json()["analysis_id"] == analysis_id

    artifacts = analysis["pages"][0]["artifacts"]
    for kind in ("mask", "overlay", "aligned"):
        resp = client.get(artifacts[kind])
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/png"
        assert resp.content.startswith(b"\x89PNG\r\n\x1a\n")

    assert client.get(f"/api/analysis/{analysis_id}/artifact/mask/99.png").status_code == 404
    assert client.get(f"/api/analysis/{analysis_id}/artifact/unknown/0.png").status_code == 404

    # Exclude table region via API -> table_text blocks disappear
    rerun = client.post(
        f"/api/analysis/{analysis_id}/exclusions",
        json={"dpi": 200, "exclusions": [{"x0": 30, "y0": 220, "x1": 201, "y1": 275}]},
    )
    assert rerun.status_code == 200
    assert rerun.json()["summary"]["table_text"] == 0
    assert rerun.json()["summary"]["lined_text"] == 10
