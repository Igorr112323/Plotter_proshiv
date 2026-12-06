"""Stage 4 OCR/HTR schemas (no secrets in persisted settings or project manifests)."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_base_url_no_secret(url: str) -> str:
    clean = url.strip()
    parts = urlsplit(clean)
    if parts.query or parts.fragment:
        raise ValueError("Base URL не должен содержать query-параметры или ключи в строке адреса")
    if parts.username or parts.password or "@" in parts.netloc:
        raise ValueError("Base URL не должен содержать логин/пароль — ключ хранится отдельно в хранилище")
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("Base URL должен начинаться с http:// или https://")
    return clean.rstrip("/")


OcrProviderKind = Literal["manual_edit", "vision_api", "direct_vectorize", "local_htr"]
VisionProtocol = Literal["openai_compatible", "gemini", "anthropic"]
ProtocolPreset = Literal[
    "openai",
    "openrouter",
    "groq",
    "qwen",
    "ollama",
    "lmstudio",
    "vllm",
    "gemini",
    "anthropic",
    "custom",
]


class OcrSettings(BaseModel):
    """Non-secret OCR preferences (``ocr_settings.json``). API key lives ONLY in ``KeyVault``."""

    model_config = ConfigDict(extra="forbid")

    provider: OcrProviderKind = "manual_edit"
    preset: ProtocolPreset = "openai"
    protocol: VisionProtocol = "openai_compatible"
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    timeout_s: float = Field(default=45.0, ge=5.0, le=180.0)
    max_retries: int = Field(default=3, ge=0, le=6)
    batch_size: int = Field(default=12, ge=1, le=12)
    crop_dpi: int = Field(default=200, ge=120, le=300)
    auto_run_preset_for_krn: bool = True

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, v: str) -> str:
        return _validate_base_url_no_secret(v)


class OcrSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: OcrProviderKind | None = None
    preset: ProtocolPreset | None = None
    protocol: VisionProtocol | None = None
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=160)
    timeout_s: float | None = Field(default=None, ge=5.0, le=180.0)
    max_retries: int | None = Field(default=None, ge=0, le=6)
    batch_size: int | None = Field(default=None, ge=1, le=12)
    crop_dpi: int | None = Field(default=None, ge=120, le=300)
    auto_run_preset_for_krn: bool | None = None
    # ``api_key``: non-empty string saves into KeyVault; "" clears it; None leaves unchanged.
    api_key: str | None = Field(default=None, max_length=512)

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, v: str | None) -> str | None:
        return _validate_base_url_no_secret(v) if v is not None else None


class OcrSettingsPublic(BaseModel):
    provider: OcrProviderKind
    preset: ProtocolPreset
    protocol: VisionProtocol
    base_url: str
    model: str
    timeout_s: float
    max_retries: int
    batch_size: int
    crop_dpi: int
    auto_run_preset_for_krn: bool
    has_api_key: bool = False
    masked_api_key: str | None = None
    vault_backend: Literal["dpapi", "fallback"] = "fallback"
    cached_entries: int = 0


class OcrBlockInput(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    block_id: str
    kind: str
    crop_png: bytes
    context_hint: str = ""


class OcrBlockResult(BaseModel):
    block_id: str
    text: str
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    provider: str


class OcrRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["page", "document", "block"] = "page"
    page_index: int = Field(default=0, ge=0, le=199)
    block_ids: list[str] | None = Field(default=None, max_length=200)
    provider: OcrProviderKind | None = None
    force_overwrite: bool = False
    use_cache: bool = True
    rebuild: bool = True


class OcrRunResponse(BaseModel):
    provider: str
    scope: str
    pages: list[int]
    requested: int
    recognized: int
    skipped_user_edited: int
    cache_hits: int
    api_requests: int
    elapsed_ms: float
    pending_manual: list[str] = Field(default_factory=list)
    rebuild_ms: float = 0.0


class OcrTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: VisionProtocol | None = None
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=160)
    api_key: str | None = Field(default=None, max_length=512)
    timeout_s: float | None = Field(default=None, ge=5.0, le=120.0)

    @field_validator("base_url")
    @classmethod
    def _check_base_url(cls, v: str | None) -> str | None:
        return _validate_base_url_no_secret(v) if v is not None else None


class OcrTestResponse(BaseModel):
    ok: bool
    message: str
    latency_ms: float = 0.0
    model: str = ""
