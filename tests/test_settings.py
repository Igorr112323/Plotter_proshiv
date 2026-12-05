from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.core.settings_store import SettingsStore


def test_default_settings_match_spec(client: TestClient) -> None:
    body = client.get("/api/settings").json()
    assert body["theme"] == "light"
    assert body["page"] == {"width_mm": 210.0, "height_mm": 297.0, "name": "A4"}
    assert body["clip_top_mm"] == 20.0
    assert body["snap_to_baseline"] is True
    assert body["baseline_offset_mm"] == 0.15


def test_patch_settings_persists_to_disk(client: TestClient, isolated_data_dir: Path) -> None:
    response = client.patch(
        "/api/settings",
        json={"theme": "dark", "clip_top_mm": 22.5, "baseline_offset_mm": -0.2},
    )
    assert response.status_code == 200
    assert response.json()["clip_top_mm"] == 22.5

    reloaded = SettingsStore(isolated_data_dir / "settings.json").get()
    assert reloaded.theme == "dark"
    assert reloaded.clip_top_mm == 22.5
    assert reloaded.baseline_offset_mm == -0.2


def test_patch_rejects_out_of_range_and_unknown_keys(client: TestClient) -> None:
    assert client.patch("/api/settings", json={"baseline_offset_mm": 5.0}).status_code == 422
    assert client.patch("/api/settings", json={"baseline_jitter_mm": 1.5}).status_code == 422
    assert client.patch("/api/settings", json={"unknown_key": 1}).status_code == 422


def test_corrupted_settings_file_recovers_gracefully(isolated_data_dir: Path) -> None:
    isolated_data_dir.mkdir(parents=True, exist_ok=True)
    path = isolated_data_dir / "settings.json"
    path.write_text("{broken-json", encoding="utf-8")
    store = SettingsStore(path)
    recovered = store.get()
    assert recovered.theme == "light"
    assert (isolated_data_dir / "settings.corrupted.json").exists()


def test_reset_settings(client: TestClient) -> None:
    client.patch("/api/settings", json={"clip_top_mm": 30})
    reset = client.post("/api/settings/reset")
    assert reset.status_code == 200
    assert reset.json()["clip_top_mm"] == 20.0
