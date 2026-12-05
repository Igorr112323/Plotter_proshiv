"""Persistence for document analysis results and rendered diagnostic artifacts."""

from __future__ import annotations

import threading
from pathlib import Path

from backend.app.core.config import get_settings
from backend.app.services.pdf_analyzer.models import DocumentAnalysis

_KIND_TO_PREFIX = {"mask": "mask", "overlay": "overlay", "aligned": "aligned"}


class AnalysisStore:
    def __init__(self, root_dir: Path | None = None) -> None:
        self._root = root_dir or (get_settings().data_dir / "session" / "analyses")
        self._root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._current: DocumentAnalysis | None = None

    def make_analysis_dir(self, analysis_id: str) -> Path:
        # Strict ID check: hex/uuid only, never user-controlled path segments
        safe = "".join(ch for ch in analysis_id if ch.isalnum() or ch in "-_")[:48]
        path = self._root / safe
        path.mkdir(parents=True, exist_ok=True)
        return path

    def set_current(self, analysis: DocumentAnalysis) -> None:
        out_dir = self.make_analysis_dir(analysis.analysis_id)
        (out_dir / "analysis.json").write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
        with self._lock:
            self._current = analysis

    def get_current(self) -> DocumentAnalysis | None:
        with self._lock:
            return self._current

    def get(self, analysis_id: str) -> DocumentAnalysis | None:
        with self._lock:
            if self._current and self._current.analysis_id == analysis_id:
                return self._current
        path = self.make_analysis_dir(analysis_id) / "analysis.json"
        if not path.is_file():
            return None
        return DocumentAnalysis.model_validate_json(path.read_text(encoding="utf-8"))

    def get_artifact_path(self, analysis_id: str, kind: str, page_index: int) -> Path | None:
        prefix = _KIND_TO_PREFIX.get(kind)
        if prefix is None or page_index < 0 or page_index >= 200:
            return None
        path = self.make_analysis_dir(analysis_id) / f"{prefix}_p{page_index}.png"
        return path if path.is_file() else None


_store: AnalysisStore | None = None
_store_lock = threading.Lock()


def get_analysis_store() -> AnalysisStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = AnalysisStore()
        return _store
