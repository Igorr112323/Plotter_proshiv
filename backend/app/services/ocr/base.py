"""Provider ABC, typed Russian errors and protocol presets for Vision APIs."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass

from backend.app.services.ocr.models import (
    OcrBlockInput,
    OcrBlockResult,
    OcrSettings,
    ProtocolPreset,
    VisionProtocol,
)


class OcrError(Exception):
    """User-facing OCR failure with a safe Russian message (never contains the API key)."""

    def __init__(self, message_ru: str, *, status_code: int = 502, retryable: bool = False) -> None:
        super().__init__(message_ru)
        self.message_ru = message_ru
        self.status_code = status_code
        self.retryable = retryable


class OcrCancelledError(OcrError):
    def __init__(self) -> None:
        super().__init__("Распознавание отменено пользователем", status_code=499, retryable=False)


@dataclass(frozen=True)
class ProtocolPresetInfo:
    key: ProtocolPreset
    label_ru: str
    protocol: VisionProtocol
    base_url: str
    default_model: str
    requires_key: bool = True


PROTOCOL_PRESETS: dict[str, ProtocolPresetInfo] = {
    "openai": ProtocolPresetInfo(
        "openai", "OpenAI (GPT-4o)", "openai_compatible", "https://api.openai.com/v1", "gpt-4o-mini"
    ),
    "openrouter": ProtocolPresetInfo(
        "openrouter",
        "OpenRouter",
        "openai_compatible",
        "https://openrouter.ai/api/v1",
        "openai/gpt-4o-mini",
    ),
    "groq": ProtocolPresetInfo(
        "groq",
        "Groq (Llama Vision)",
        "openai_compatible",
        "https://api.groq.com/openai/v1",
        "meta-llama/llama-4-scout-17b-16e-instruct",
    ),
    "qwen": ProtocolPresetInfo(
        "qwen",
        "Qwen-VL (DashScope)",
        "openai_compatible",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "qwen-vl-plus",
    ),
    "ollama": ProtocolPresetInfo(
        "ollama",
        "Ollama (локально)",
        "openai_compatible",
        "http://127.0.0.1:11434/v1",
        "qwen2.5vl:7b",
        requires_key=False,
    ),
    "lmstudio": ProtocolPresetInfo(
        "lmstudio",
        "LM Studio (локально)",
        "openai_compatible",
        "http://127.0.0.1:1234/v1",
        "qwen2.5-vl-7b-instruct",
        requires_key=False,
    ),
    "vllm": ProtocolPresetInfo(
        "vllm",
        "vLLM / OpenAI-совместимый",
        "openai_compatible",
        "http://127.0.0.1:8000/v1",
        "Qwen/Qwen2.5-VL-7B-Instruct",
        requires_key=False,
    ),
    "gemini": ProtocolPresetInfo(
        "gemini",
        "Google Gemini",
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta",
        "gemini-2.0-flash",
    ),
    "anthropic": ProtocolPresetInfo(
        "anthropic",
        "Anthropic Claude",
        "anthropic",
        "https://api.anthropic.com/v1",
        "claude-3-5-haiku-latest",
    ),
    "custom": ProtocolPresetInfo(
        "custom", "Свой endpoint", "openai_compatible", "https://api.openai.com/v1", "gpt-4o-mini"
    ),
}


class OcrProvider(ABC):
    """Uniform batch recognizer over aligned original ``filled`` RGB crops."""

    name: str = "base"

    @abstractmethod
    def recognize_batch(
        self,
        items: list[OcrBlockInput],
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
        on_request: Callable[[], None] | None = None,
    ) -> dict[str, OcrBlockResult]:
        """Recognize a batch (1..N crops) and return ``{block_id: OcrBlockResult}``."""

    def test_connection(
        self,
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[bool, str]:
        if self.name == "local_htr":
            return False, "Локальная HTR-модель не установлена (onnxruntime/torch не входят в сборку)"
        return True, "Офлайн-провайдер готов к работе без сети и API-ключа"


def check_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise OcrCancelledError()
