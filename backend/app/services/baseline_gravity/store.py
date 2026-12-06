"""Session persistence for Stage 4 ``DocumentPagePipeline`` state (and ``.inkflow`` round-trip)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from backend.app.core.config import get_settings
from backend.app.services.baseline_gravity.models import DocumentBlock, DocumentPagePipeline


class PipelineStore:
    """Holds built page pipelines in memory and atomically mirrors them to ``session/pipeline.json``."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (get_settings().data_dir / "session" / "pipeline.json")
        self._lock = threading.RLock()
        self._pages: dict[int, DocumentPagePipeline] = {}
        self._loaded = False

    @property
    def path(self) -> Path:
        return self._path

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self._path.is_file():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            for item in raw.get("pages", []):
                page = DocumentPagePipeline.model_validate(item)
                self._pages[page.page_index] = page
        except (OSError, json.JSONDecodeError, ValidationError, AttributeError, TypeError):
            self._pages.clear()

    def _persist(self) -> None:
        payload = {
            "version": 1,
            "pages": [self._pages[k].model_dump(mode="json") for k in sorted(self._pages)],
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self._path)

    def get_page(self, page_index: int) -> DocumentPagePipeline | None:
        with self._lock:
            self._ensure_loaded()
            page = self._pages.get(page_index)
            return page.model_copy(deep=True) if page is not None else None

    def set_page(self, page: DocumentPagePipeline, *, persist: bool = True) -> None:
        with self._lock:
            self._ensure_loaded()
            self._pages[page.page_index] = page.model_copy(deep=True)
            if persist:
                self._persist()

    def list_pages(self) -> list[int]:
        with self._lock:
            self._ensure_loaded()
            return sorted(self._pages)

    def get_block(self, page_index: int, block_id: str) -> DocumentBlock | None:
        page = self.get_page(page_index)
        if page is None:
            return None
        for b in page.blocks:
            if b.id == block_id:
                return b
        return None

    def update_block(self, page_index: int, block: DocumentBlock) -> None:
        with self._lock:
            page = self.get_page(page_index)
            if page is None:
                raise KeyError(f"Страница {page_index} ещё не построена конвейером")
            for i, b in enumerate(page.blocks):
                if b.id == block.id:
                    page.blocks[i] = block.model_copy(deep=True)
                    break
            else:
                raise KeyError(block.id)
            self.set_page(page)

    def clear_page(self, page_index: int) -> None:
        with self._lock:
            self._ensure_loaded()
            if self._pages.pop(page_index, None) is not None:
                self._persist()

    def clear(self) -> None:
        with self._lock:
            self._pages.clear()
            self._loaded = True
            self._path.unlink(missing_ok=True)

    def export_payload(self) -> list[dict[str, Any]]:
        with self._lock:
            self._ensure_loaded()
            return [json.loads(self._pages[k].model_dump_json()) for k in sorted(self._pages)]

    def import_payload(self, items: list[dict[str, Any]]) -> int:
        with self._lock:
            self._ensure_loaded()
            count = 0
            for item in items:
                page = DocumentPagePipeline.model_validate(item)
                self._pages[page.page_index] = page
                count += 1
            if count:
                self._persist()
            return count

    def reset_memory(self) -> None:
        with self._lock:
            self._pages.clear()
            self._loaded = False


_store: PipelineStore | None = None
_store_lock = threading.Lock()


def get_pipeline_store() -> PipelineStore:
    global _store
    with _store_lock:
        if _store is None:
            _store = PipelineStore()
        return _store


def reset_pipeline_store() -> None:
    global _store
    with _store_lock:
        _store = None
