"""Non-secret OCR settings store + provider registry + orchestrating ``OcrService``."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from backend.app.core.config import get_settings
from backend.app.services.baseline_gravity.models import DocumentBlock
from backend.app.services.baseline_gravity.store import get_pipeline_store
from backend.app.services.ocr.base import PROTOCOL_PRESETS, OcrError, OcrProvider, check_cancelled
from backend.app.services.ocr.cache import get_ocr_cache, make_cache_key
from backend.app.services.ocr.crops import (
    build_context_hint,
    encode_block_crop_png,
    load_aligned_source,
    load_legend_anchors_for_page,
)
from backend.app.services.ocr.manual_edit import LocalHtrProvider, ManualEditProvider
from backend.app.services.ocr.models import (
    OcrBlockInput,
    OcrBlockResult,
    OcrProviderKind,
    OcrRunRequest,
    OcrRunResponse,
    OcrSettings,
    OcrSettingsPublic,
    OcrSettingsUpdate,
    OcrTestRequest,
    OcrTestResponse,
)
from backend.app.services.ocr.vault import get_key_vault
from backend.app.services.ocr.vectorize import DirectVectorizeProvider
from backend.app.services.ocr.vision_api import VisionApiProvider
from backend.app.services.pdf_analyzer.models import DocumentAnalysis
from backend.app.services.pdf_analyzer.store import get_analysis_store


class OcrSettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (get_settings().data_dir / "ocr_settings.json")
        self._lock = threading.RLock()
        self._cache: OcrSettings | None = None

    @property
    def path(self) -> Path:
        return self._path

    def get(self) -> OcrSettings:
        with self._lock:
            if self._cache is not None:
                return self._cache.model_copy(deep=True)
            if self._path.is_file():
                try:
                    self._cache = OcrSettings.model_validate_json(self._path.read_text(encoding="utf-8"))
                    return self._cache.model_copy(deep=True)
                except (OSError, ValueError, ValidationError):
                    pass
            self._cache = OcrSettings()
            return self._cache.model_copy(deep=True)

    def save(self, settings: OcrSettings) -> OcrSettings:
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
            os.replace(tmp, self._path)
            self._cache = settings.model_copy(deep=True)
            return self.get()

    def update(self, patch: OcrSettingsUpdate) -> OcrSettingsPublic:
        if patch.api_key is not None:
            get_key_vault().set_api_key(patch.api_key)
        with self._lock:
            cur = self.get()
            data = cur.model_dump()
            updates = patch.model_dump(exclude_none=True, exclude={"api_key"})
            if patch.preset is not None and patch.preset != cur.preset and patch.preset != "custom":
                preset = PROTOCOL_PRESETS[patch.preset]
                data["preset"] = preset.key
                if patch.protocol is None:
                    data["protocol"] = preset.protocol
                if patch.base_url is None:
                    data["base_url"] = preset.base_url
                if patch.model is None:
                    data["model"] = preset.default_model
            for k, v in updates.items():
                if k in ("base_url", "model") and isinstance(v, str):
                    v = v.strip()
                data[k] = v
            if "base_url" not in data or not str(data["base_url"]).strip():
                raise OcrError("Base URL не может быть пустым", status_code=422)
            if not str(data.get("model", "")).strip():
                raise OcrError("Укажите имя модели", status_code=422)
            saved = self.save(OcrSettings.model_validate(data))
            return self.public(saved)

    def public(self, settings: OcrSettings | None = None) -> OcrSettingsPublic:
        s = settings or self.get()
        vault = get_key_vault()
        masked = vault.masked_api_key()
        try:
            cached = get_ocr_cache().count()
        except (OSError, ValueError, RuntimeError):
            cached = 0
        return OcrSettingsPublic(
            **s.model_dump(),
            has_api_key=masked is not None,
            masked_api_key=masked,
            vault_backend=vault.backend,  # type: ignore[arg-type]
            cached_entries=cached,
        )


_ocr_settings_store: OcrSettingsStore | None = None
_ocr_settings_lock = threading.Lock()


def get_ocr_settings_store() -> OcrSettingsStore:
    global _ocr_settings_store
    with _ocr_settings_lock:
        if _ocr_settings_store is None:
            _ocr_settings_store = OcrSettingsStore()
        return _ocr_settings_store


def reset_ocr_settings_store() -> None:
    global _ocr_settings_store
    with _ocr_settings_lock:
        _ocr_settings_store = None


_PROVIDERS: dict[str, OcrProvider] = {
    "manual_edit": ManualEditProvider(),
    "direct_vectorize": DirectVectorizeProvider(),
    "local_htr": LocalHtrProvider(),
}
_vision_provider = VisionApiProvider()


def get_ocr_provider(kind: OcrProviderKind | str) -> OcrProvider:
    if kind == "vision_api":
        return _vision_provider
    prov = _PROVIDERS.get(kind)
    if prov is None:
        raise OcrError(f"Неизвестный провайдер OCR: {kind}", status_code=422)
    return prov


_active_cancel: threading.Event | None = None
_active_lock = threading.Lock()


def cancel_active_ocr() -> bool:
    with _active_lock:
        if _active_cancel is not None and not _active_cancel.is_set():
            _active_cancel.set()
            return True
    return False


class OcrService:
    """Runs OCR over ``DocumentBlock``s, enforcing ``is_user_edited`` protection and SHA-256 cache."""

    def __init__(self) -> None:
        self._store = get_ocr_settings_store()
        self._vault = get_key_vault()
        self._cache = get_ocr_cache()

    @staticmethod
    def _require_analysis() -> DocumentAnalysis:
        analysis = get_analysis_store().get_current()
        if analysis is None:
            raise OcrError(
                "Сначала загрузите заполненный PDF и пустой бланк и выполните анализ страницы",
                status_code=409,
            )
        return analysis

    def _ensure_page(self, page_index: int):
        from backend.app.services.baseline_gravity.engine import get_pipeline_engine

        page = get_pipeline_store().get_page(page_index)
        if page is not None:
            return page
        return get_pipeline_engine().ensure_page(page_index)

    @staticmethod
    def _apply_result(
        block: DocumentBlock,
        result: OcrBlockResult,
        *,
        provider_kind: str,
        force_overwrite: bool,
    ) -> bool:
        # Hard invariant: manual user edits are never overwritten without force_overwrite=True
        if block.is_user_edited and not force_overwrite:
            return False
        if provider_kind == "direct_vectorize":
            block.source_mode = "vectorize"
            block.ocr_provider = "direct_vectorize"
            block.ocr_confidence = 1.0
            return True
        block.ocr_text = result.text
        block.ocr_confidence = result.confidence
        block.ocr_provider = result.provider
        block.text = result.text
        if force_overwrite:
            block.is_user_edited = False
        return True

    def run(self, req: OcrRunRequest, *, cancel_event: threading.Event | None = None) -> OcrRunResponse:
        global _active_cancel
        t0 = time.perf_counter()
        analysis = self._require_analysis()
        settings = self._store.get()
        provider_kind: OcrProviderKind = req.provider or settings.provider
        provider = get_ocr_provider(provider_kind)
        api_key = self._vault.get_api_key() if provider_kind == "vision_api" else None

        if req.scope == "document":
            pages = [p.page_index for p in analysis.pages]
        elif req.scope == "block":
            pages = [req.page_index]
        else:
            if req.page_index >= len(analysis.pages):
                raise OcrError(f"Страница {req.page_index + 1} вне диапазона анализа", status_code=404)
            pages = [req.page_index]

        event = cancel_event or threading.Event()
        with _active_lock:
            _active_cancel = event

        requested = 0
        recognized = 0
        skipped_edited = 0
        cache_hits = 0
        api_requests = 0
        pending_manual: list[str] = []
        cache_writes: list[tuple[str, str, OcrBlockResult]] = []
        touched_pages: list[int] = []

        try:
            for page_idx in pages:
                check_cancelled(event)
                page = self._ensure_page(page_idx)
                pg = analysis.pages[page_idx]
                anchors = load_legend_anchors_for_page(page_idx)
                wanted = set(req.block_ids) if req.block_ids else None
                if req.scope == "block" and wanted:
                    existing_ids = {b.id for b in page.blocks}
                    missing_ids = wanted - existing_ids
                    if missing_ids:
                        raise OcrError(
                            f"Блок не найден на странице {page_idx + 1}: {sorted(missing_ids)[0]}",
                            status_code=404,
                        )
                targets = [
                    b
                    for b in page.blocks
                    if (wanted is None or b.id in wanted)
                    and (provider_kind == "direct_vectorize" or b.kind != "callout_drawing")
                ]
                if not targets:
                    continue

                eligible: list[DocumentBlock] = []
                for b in targets:
                    requested += 1
                    if b.is_user_edited and not req.force_overwrite:
                        skipped_edited += 1
                        continue
                    if provider_kind != "direct_vectorize" and b.ink_area_mm2 <= 0.0 and not b.text:
                        # Pure layout slot (empty 8th line) — nothing to recognize
                        continue
                    eligible.append(b)

                if provider_kind == "direct_vectorize":
                    for b in eligible:
                        res = OcrBlockResult(
                            block_id=b.id, text=b.text, confidence=1.0, provider="direct_vectorize"
                        )
                        if self._apply_result(
                            b, res, provider_kind=provider_kind, force_overwrite=req.force_overwrite
                        ):
                            recognized += 1
                    get_pipeline_store().set_page(page, persist=False)
                    touched_pages.append(page_idx)
                    continue

                source = load_aligned_source(analysis, page_idx)
                if source is None and provider_kind == "vision_api":
                    raise OcrError(
                        "Нет выровненного изображения заполненного PDF для кропов OCR",
                        status_code=409,
                    )

                misses: list[tuple[DocumentBlock, OcrBlockInput, str]] = []
                for b in eligible:
                    check_cancelled(event)
                    hint = build_context_hint(
                        b, pg, anchors, allow_krn_preset=settings.auto_run_preset_for_krn
                    )
                    png = (
                        encode_block_crop_png(b, source, page.width_mm, page.height_mm)
                        if source is not None
                        else b""
                    )
                    if provider_kind == "vision_api":
                        key = make_cache_key(
                            provider="vision_api",
                            protocol=settings.protocol,
                            base_url=settings.base_url,
                            model=settings.model,
                            kind=b.kind,
                            png_bytes=png,
                            extra=hint if not hint.startswith("krn_preset:") else "",
                        )
                        if req.use_cache:
                            hit = self._cache.get(key, b.id)
                            if hit is not None:
                                if self._apply_result(
                                    b, hit, provider_kind=provider_kind, force_overwrite=req.force_overwrite
                                ):
                                    cache_hits += 1
                                    recognized += 1
                                continue
                        item = OcrBlockInput(block_id=b.id, kind=b.kind, crop_png=png, context_hint=hint)
                        misses.append((b, item, key))
                    else:
                        item = OcrBlockInput(block_id=b.id, kind=b.kind, crop_png=png, context_hint=hint)
                        misses.append((b, item, ""))

                batch_size = (
                    max(1, settings.batch_size) if provider_kind == "vision_api" else max(1, len(misses))
                )
                for start in range(0, len(misses), batch_size):
                    check_cancelled(event)
                    chunk = misses[start : start + batch_size]
                    results = provider.recognize_batch(
                        [item for _b, item, _k in chunk],
                        settings=settings,
                        api_key=api_key,
                        cancel_event=event,
                        on_request=lambda: None,
                    )
                    if provider_kind == "vision_api":
                        api_requests += 1
                    for b, _item, key in chunk:
                        res = results.get(b.id)
                        if res is None:
                            if provider_kind == "manual_edit" and not b.text:
                                pending_manual.append(b.id)
                            continue
                        if key and provider_kind == "vision_api":
                            cache_writes.append((key, b.id, res))
                        if self._apply_result(
                            b, res, provider_kind=provider_kind, force_overwrite=req.force_overwrite
                        ):
                            recognized += 1

                get_pipeline_store().set_page(page, persist=False)
                touched_pages.append(page_idx)

            if cache_writes:
                self._cache.put_many(cache_writes)

            rebuild_ms = 0.0
            if req.rebuild and touched_pages:
                from backend.app.services.baseline_gravity.engine import get_pipeline_engine
                from backend.app.services.handwriting.sheet_synthesis import get_handwriting_session

                tr = time.perf_counter()
                engine = get_pipeline_engine()
                for page_idx in touched_pages:
                    engine.rebuild_page(page_idx)
                get_handwriting_session().use_pipeline = True
                rebuild_ms = (time.perf_counter() - tr) * 1000.0
            elif touched_pages:
                for page_idx in touched_pages:
                    page = get_pipeline_store().get_page(page_idx)
                    if page is not None:
                        get_pipeline_store().set_page(page)
            return OcrRunResponse(
                provider=provider_kind,
                scope=req.scope,
                pages=touched_pages,
                requested=requested,
                recognized=recognized,
                skipped_user_edited=skipped_edited,
                cache_hits=cache_hits,
                api_requests=api_requests,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                pending_manual=pending_manual,
                rebuild_ms=rebuild_ms,
            )
        finally:
            with _active_lock:
                if _active_cancel is event:
                    _active_cancel = None

    def test_connection(self, req: OcrTestRequest) -> OcrTestResponse:
        settings = self._store.get()
        updates: dict[str, Any] = {}
        for k in ("protocol", "base_url", "model", "timeout_s"):
            v = getattr(req, k)
            if v is not None:
                updates[k] = v
        test_settings = settings.model_copy(update=updates)
        key = req.api_key if req.api_key and req.api_key.strip() else self._vault.get_api_key()
        t0 = time.perf_counter()
        ok, msg = _vision_provider.test_connection(settings=test_settings, api_key=key)
        return OcrTestResponse(
            ok=ok,
            message=msg,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            model=test_settings.model,
        )


_ocr_service: OcrService | None = None
_ocr_service_lock = threading.Lock()


def get_ocr_service() -> OcrService:
    global _ocr_service
    with _ocr_service_lock:
        if _ocr_service is None:
            _ocr_service = OcrService()
        return _ocr_service


def reset_ocr_service() -> None:
    global _ocr_service
    with _ocr_service_lock:
        _ocr_service = None
