"""Offline manual proofreading provider + built-in KRN-2.1 reference preset."""

from __future__ import annotations

import threading
from collections.abc import Callable

from backend.app.services.ocr.base import OcrProvider, check_cancelled
from backend.app.services.ocr.models import OcrBlockInput, OcrBlockResult, OcrSettings


class ManualEditProvider(OcrProvider):
    """Supplies verbatim KRN reference text when ``context_hint`` carries a preset match.

    Unknown blocks return ``confidence=0.0`` so the UI can flag them for manual proofreading
    without inventing text.
    """

    name = "manual_edit"

    def recognize_batch(
        self,
        items: list[OcrBlockInput],
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
        on_request: Callable[[], None] | None = None,
    ) -> dict[str, OcrBlockResult]:
        del settings, api_key
        check_cancelled(cancel_event)
        if on_request is not None:
            on_request()
        out: dict[str, OcrBlockResult] = {}
        for item in items:
            check_cancelled(cancel_event)
            hint = item.context_hint
            if hint.startswith("krn_preset:"):
                txt = hint.split(":", 2)[-1] if hint.startswith("krn_preset:ok:") else ""
                if hint.startswith("krn_preset:ok:"):
                    out[item.block_id] = OcrBlockResult(
                        block_id=item.block_id,
                        text=txt.replace("\\n", "\n"),
                        confidence=0.99,
                        provider="krn_reference",
                    )
            elif hint.startswith("manual:"):
                out[item.block_id] = OcrBlockResult(
                    block_id=item.block_id,
                    text=hint[len("manual:") :],
                    confidence=1.0,
                    provider=self.name,
                )
        return out


class LocalHtrProvider(OcrProvider):
    """Honest stub: heavy onnxruntime/torch wheels are deliberately excluded from the .exe."""

    name = "local_htr"

    def recognize_batch(
        self,
        items: list[OcrBlockInput],
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
        on_request: Callable[[], None] | None = None,
    ) -> dict[str, OcrBlockResult]:
        from backend.app.services.ocr.base import OcrError

        del items, settings, api_key, cancel_event, on_request
        raise OcrError(
            "Локальная HTR-модель не установлена. Чтобы не раздувать InkFlowStudio.exe на сотни МБ "
            "(onnxruntime/torch), выберите Vision API, «Ручная вычитка / эталон КРН» "
            "или «Прямая векторизация».",
            status_code=422,
        )

    def test_connection(
        self,
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[bool, str]:
        del settings, api_key, cancel_event
        return False, "Локальная HTR-модель не установлена (заглушка без onnxruntime/torch)"
