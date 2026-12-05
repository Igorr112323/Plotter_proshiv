from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

from backend.app.core import config
from backend.app.core import settings_store as settings_store_module
from backend.app.main import create_app
from backend.app.services import document_store as document_store_module
from backend.app.services.demo_generator import DemoArtifacts, generate_demo_pair
from backend.app.services.handwriting.glyphs import reset_glyph_library_cache
from backend.app.services.handwriting.registry import reset_profile_registry
from backend.app.services.handwriting.sheet_synthesis import reset_handwriting_session
from backend.app.services.handwriting.synthesizer import reset_synthesizer_cache
from backend.app.services.pdf_analyzer import store as analysis_store_module

if TYPE_CHECKING:
    from collections.abc import Iterator


REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point all stores at an isolated temp directory and clear cached singletons."""
    data_dir = tmp_path / "inkflow-data"
    monkeypatch.setenv("INKFLOW_DATA_DIR", str(data_dir))
    config.get_settings.cache_clear()
    settings_store_module._settings_store = None
    document_store_module._store = None
    analysis_store_module._store = None
    reset_profile_registry()
    reset_handwriting_session()
    reset_synthesizer_cache()
    reset_glyph_library_cache()
    yield data_dir
    reset_profile_registry()
    reset_handwriting_session()
    reset_synthesizer_cache()
    reset_glyph_library_cache()
    config.get_settings.cache_clear()
    settings_store_module._settings_store = None
    document_store_module._store = None
    analysis_store_module._store = None


@pytest.fixture()
def client(isolated_data_dir: Path) -> TestClient:
    dist = REPO_ROOT / "frontend" / "dist"
    return TestClient(create_app(dist if dist.is_dir() else Path("/nonexistent-dist")))


@pytest.fixture(scope="session")
def demo_pdfs(tmp_path_factory: pytest.TempPathFactory) -> DemoArtifacts:
    out_dir = tmp_path_factory.mktemp("demo-pdfs")
    return generate_demo_pair(out_dir)
