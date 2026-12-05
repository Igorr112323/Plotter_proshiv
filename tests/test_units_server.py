from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from backend.app.core.config import mm_to_pt, pt_to_mm
from backend.app.core.server import EmbeddedServer, find_free_port
from backend.app.main import create_app


def test_pdf_points_to_mm_for_a4() -> None:
    assert pt_to_mm(595.2756) == 210.0
    assert pt_to_mm(841.8898) == 297.0
    assert abs(mm_to_pt(210.0) - 595.27559055) < 1e-4
    assert abs(pt_to_mm(mm_to_pt(5.68)) - 5.68) < 1e-4


def test_embedded_server_starts_on_random_port_and_stops(isolated_data_dir: Path) -> None:
    app = create_app(Path("/nonexistent-dist"))
    server = EmbeddedServer(app, host="127.0.0.1", port=0, log_level="error")
    url = server.start(timeout=10)
    try:
        assert server.port > 1024
        assert url.startswith("http://127.0.0.1:")
        with urllib.request.urlopen(f"{url}/api/health", timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            assert resp.status == 200
            assert payload["status"] == "ok"
    finally:
        server.stop()


def test_find_free_port_returns_valid_port() -> None:
    port = find_free_port()
    assert 1024 < port < 65536
