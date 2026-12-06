from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fastapi.testclient import TestClient

from backend.app.core import config
from backend.app.core import settings_store as settings_store_module
from backend.app.main import create_app
from backend.app.services import document_store as document_store_module
from backend.app.services.baseline_gravity.store import reset_pipeline_store
from backend.app.services.demo_generator import DemoArtifacts, generate_demo_pair
from backend.app.services.handwriting.glyphs import reset_glyph_library_cache
from backend.app.services.handwriting.hybrid import clear_hybrid_cache
from backend.app.services.handwriting.pack_store import reset_pack_store_for_tests
from backend.app.services.handwriting.registry import reset_profile_registry
from backend.app.services.handwriting.sheet_synthesis import reset_handwriting_session
from backend.app.services.handwriting.synthesizer import reset_synthesizer_cache
from backend.app.services.ocr.cache import reset_ocr_cache
from backend.app.services.ocr.crops import reset_crop_cache
from backend.app.services.ocr.settings_store import reset_ocr_service, reset_ocr_settings_store
from backend.app.services.ocr.vault import reset_key_vault
from backend.app.services.pdf_analyzer import store as analysis_store_module
from backend.app.services.pdf_analyzer.models import AnalysisOptions, DocumentAnalysis
from backend.app.services.pdf_analyzer.pipeline import analyze_documents
from backend.app.services.pdf_analyzer.store import get_analysis_store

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
    reset_pipeline_store()
    reset_profile_registry()
    reset_handwriting_session()
    reset_synthesizer_cache()
    reset_glyph_library_cache()
    reset_pack_store_for_tests()
    clear_hybrid_cache()
    reset_ocr_service()
    reset_ocr_settings_store()
    reset_key_vault()
    reset_ocr_cache()
    reset_crop_cache()
    yield data_dir
    reset_profile_registry()
    reset_handwriting_session()
    reset_synthesizer_cache()
    reset_glyph_library_cache()
    reset_pack_store_for_tests()
    clear_hybrid_cache()
    reset_ocr_service()
    reset_ocr_settings_store()
    reset_key_vault()
    reset_ocr_cache()
    reset_crop_cache()
    reset_pipeline_store()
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


@pytest.fixture(scope="session")
def krn_analysis_snapshot(tmp_path_factory: pytest.TempPathFactory) -> tuple[DocumentAnalysis, Path]:
    """Run real KRN-2.1 Stage 2 analysis once per pytest session and keep artifact folder."""
    out_dir = tmp_path_factory.mktemp("krn-analysis")
    monkey_env = {"INKFLOW_DATA_DIR": str(out_dir)}
    import os

    prev = os.environ.get("INKFLOW_DATA_DIR")
    os.environ.update(monkey_env)
    config.get_settings.cache_clear()
    analysis_store_module._store = None
    try:
        ana = analyze_documents(
            REPO_ROOT / "samples" / "blank.pdf",
            REPO_ROOT / "samples" / "filled.pdf",
            options=AnalysisOptions(dpi=200),
        )
        art_dir = out_dir / "session" / "analyses" / ana.analysis_id
    finally:
        if prev is None:
            os.environ.pop("INKFLOW_DATA_DIR", None)
        else:
            os.environ["INKFLOW_DATA_DIR"] = prev
        config.get_settings.cache_clear()
        analysis_store_module._store = None
    return ana, art_dir


@pytest.fixture()
def krn_analysis(
    isolated_data_dir: Path,
    krn_analysis_snapshot: tuple[DocumentAnalysis, Path],
) -> DocumentAnalysis:
    """Install the cached real KRN analysis + PNG artifacts into the current test's store."""
    ana, art_dir = krn_analysis_snapshot
    store = get_analysis_store()
    dst = store.make_analysis_dir(ana.analysis_id)
    for png in art_dir.glob("*.png"):
        shutil.copy2(png, dst / png.name)
    store.set_current(ana)
    return ana
