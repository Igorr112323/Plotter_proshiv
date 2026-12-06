"""Lightweight Vision LLM OCR over ``httpx`` (OpenAI-compatible / Gemini / Anthropic).

No vendor SDKs. Sends aligned original ``filled`` RGB crops (smooth blue ink + printed context),
batches up to ``batch_size`` blocks per request, strips ```json fences, retries 429/5xx/timeouts
with exponential backoff, supports cancellation and reports safe Russian error messages.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import random
import re
import threading
import time
from collections.abc import Callable
from typing import Any

import cv2
import httpx
import numpy as np

from backend.app.services.ocr.base import OcrError, OcrProvider, check_cancelled
from backend.app.services.ocr.models import OcrBlockInput, OcrBlockResult, OcrSettings, VisionProtocol

logger = logging.getLogger("inkflow.ocr.vision")

SYSTEM_PROMPT = (
    "Ты — точный распознаватель русского рукописного текста в инженерной рабочей тетради. "
    "На каждом изображении синие чернила поверх печатного бланка. Переписывай ТОЛЬКО рукописный "
    "текст дословно: сохраняй орфографию, цифры, единицы измерения, знаки препинания и букву ё "
    "именно как написано, не исправляй автора и не додумывай обрезанные слова. "
    "Печатные заголовки, линейки и подписи бланка в ответ не включай. "
    "Для короткой метки (цифра позиции на схеме или в легенде) верни только саму метку, например «3»."
)

FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)
THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
SECRET_ECHO_RE = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._~+/=-]{6,}|\b(?:sk|key|AIza)[-_][A-Za-z0-9_-]{8,}|AIza[0-9A-Za-z_-]{20,})"
)


def redact_secret_text(text: str, api_key: str | None = None) -> str:
    out = SECRET_ECHO_RE.sub("***", text)
    if api_key and len(api_key.strip()) >= 4:
        out = out.replace(api_key.strip(), "***")
    return out


def _b64_png(png_bytes: bytes) -> str:
    return base64.b64encode(png_bytes).decode("ascii")


def _user_prompt(items: list[OcrBlockInput]) -> str:
    lines = [
        (
            f"На входе {len(items)} изображени(й/я) в порядке списка ниже. "
            "Верни строго один JSON-объект без markdown и пояснений вида:\n"
            '{"<block_id>": {"text": "<рукописный текст>", "confidence": <0..1>}}'
        ),
        "Блоки:",
    ]
    for idx, item in enumerate(items, start=1):
        kind_hint = {
            "short_label": "короткая цифра/метка",
            "table_text": "текст ячейки таблицы (строки через \\n)",
            "lined_text": "одна строка рукописного текста",
            "callout_drawing": "выноска/линия на схеме (текст может отсутствовать -> пустая строка)",
        }.get(item.kind, item.kind)
        extra = f" Контекст: {item.context_hint}" if item.context_hint else ""
        lines.append(f"{idx}. block_id={item.block_id!r} ({kind_hint}).{extra}")
    return "\n".join(lines)


def parse_vision_json(
    raw_text: str, ordered_block_ids: list[str], *, provider: str = "vision_api"
) -> dict[str, OcrBlockResult]:
    """Parse strict JSON, tolerating markdown ```json fences and reasoning <think> blocks."""
    text = THINK_RE.sub("", raw_text).strip()
    fence = FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        raise OcrError(
            "Vision API вернул ответ без JSON-объекта. Проверьте, что выбрана мультимодальная модель.",
            retryable=True,
        )
    candidate = text[start : end + 1]
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise OcrError(
            f"Не удалось разобрать JSON ответа Vision API (строка {exc.lineno}). Повторяем запрос…",
            retryable=True,
        ) from exc
    if isinstance(data, dict) and isinstance(data.get("blocks"), dict):
        data = data["blocks"]
    if not isinstance(data, dict):
        raise OcrError("Vision API вернул JSON неожиданной структуры (ожидался объект)", retryable=True)
    if "error" in data and isinstance(data["error"], dict):
        raise OcrError("Vision API вернул ошибку внутри ответа модели", retryable=False)

    out: dict[str, OcrBlockResult] = {}
    for idx, block_id in enumerate(ordered_block_ids, start=1):
        entry = (
            data.get(block_id)
            if block_id in data
            else data.get(str(idx), data.get(f"block_{idx}", data.get(f"blk_{idx}")))
        )
        if entry is None:
            continue
        if isinstance(entry, str):
            txt, conf = entry, 0.9
        elif isinstance(entry, dict):
            txt = str(entry.get("text", ""))
            try:
                conf = float(entry.get("confidence", 0.9))
            except (TypeError, ValueError):
                conf = 0.85
        else:
            continue
        if conf > 1.0 and conf <= 100.0:
            conf /= 100.0
        conf = max(0.0, min(1.0, conf))
        clean = txt.replace("\r\n", "\n").strip()
        out[block_id] = OcrBlockResult(block_id=block_id, text=clean, confidence=conf, provider=provider)
    if not out and ordered_block_ids:
        raise OcrError("Vision API вернул JSON без ожидаемых block_id. Повторяем запрос…", retryable=True)
    return out


class VisionApiProvider(OcrProvider):
    name = "vision_api"

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    # -- request construction ----------------------------------------------
    @staticmethod
    def build_request(
        settings: OcrSettings, items: list[OcrBlockInput], api_key: str | None
    ) -> tuple[str, dict[str, str], dict[str, Any]]:
        base = (settings.base_url or "").strip().rstrip("/")
        model = settings.model.strip()
        if not base:
            raise OcrError("Не задан Base URL для Vision API", status_code=422)
        if not model:
            raise OcrError("Не указано имя модели для Vision API", status_code=422)
        prompt = _user_prompt(items)
        max_tokens = max(300, 160 * max(1, len(items)))
        headers = {"Content-Type": "application/json", "User-Agent": "InkFlowStudio/0.1"}

        if settings.protocol == "openai_compatible":
            url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
            for item in items:
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{_b64_png(item.crop_png)}"},
                    }
                )
            payload = {
                "model": model,
                "temperature": 0.0,
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": content},
                ],
            }
            return url, headers, payload

        if settings.protocol == "gemini":
            url = f"{base}/models/{model}:generateContent"
            # Header instead of ?key= query so the key never appears in proxy/access logs
            if api_key:
                headers["x-goog-api-key"] = api_key
            parts: list[dict[str, Any]] = [{"text": prompt}]
            for item in items:
                parts.append({"inline_data": {"mime_type": "image/png", "data": _b64_png(item.crop_png)}})
            payload = {
                "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {
                    "temperature": 0.0,
                    "maxOutputTokens": max_tokens,
                    "responseMimeType": "application/json",
                },
            }
            return url, headers, payload

        if settings.protocol == "anthropic":
            url = base if base.endswith("/messages") else f"{base}/messages"
            if api_key:
                headers["x-api-key"] = api_key
            headers["anthropic-version"] = "2023-06-01"
            blocks: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
            for item in items:
                blocks.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": _b64_png(item.crop_png),
                        },
                    }
                )
            payload = {
                "model": model,
                "max_tokens": max_tokens,
                "temperature": 0.0,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": blocks}],
            }
            return url, headers, payload

        raise OcrError(f"Неподдерживаемый протокол Vision API: {settings.protocol}", status_code=422)

    @staticmethod
    def extract_text(protocol: VisionProtocol, data: dict[str, Any]) -> str:
        if isinstance(data.get("error"), dict):
            err_msg = str(data["error"].get("message", ""))[:160]
            raise OcrError(f"Ошибка Vision API: {err_msg or 'неизвестная ошибка модели'}")
        try:
            if protocol == "openai_compatible":
                content = data["choices"][0]["message"]["content"]
                if isinstance(content, list):
                    return "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
                return str(content or "")
            if protocol == "gemini":
                candidates = data.get("candidates") or []
                if not candidates:
                    feedback = data.get("promptFeedback", {})
                    reason = feedback.get("blockReason")
                    if reason:
                        raise OcrError(f"Gemini заблокировал запрос ({reason})", status_code=400)
                    raise OcrError("Gemini вернул пустой список candidates", retryable=True)
                return "".join(
                    str(part.get("text", ""))
                    for cand in candidates
                    for part in cand.get("content", {}).get("parts", [])
                    if "text" in part
                )
            if protocol == "anthropic":
                return "".join(
                    str(b.get("text", "")) for b in data.get("content", []) if b.get("type") == "text"
                )
        except (KeyError, IndexError, TypeError) as exc:
            raise OcrError("Неожиданная структура ответа Vision API", retryable=True) from exc
        return ""

    @staticmethod
    def _http_error(status: int, body: bytes, model: str) -> OcrError:
        detail = ""
        try:
            parsed = json.loads(body.decode("utf-8", errors="replace"))
            err = parsed.get("error", parsed)
            if isinstance(err, dict):
                detail = redact_secret_text(str(err.get("message") or err.get("code") or ""))[:220]
        except (ValueError, AttributeError):
            detail = ""
        low = detail.lower()
        if status in (401, 403):
            return OcrError(
                f"Неверный, отозванный или недействительный API-ключ (HTTP {status}). "
                "Проверьте ключ в Настройках → Распознавание (OCR).",
                status_code=401,
            )
        if status == 402 or (
            status == 429 and any(w in low for w in ("quota", "insufficient", "billing", "credit"))
        ):
            return OcrError(
                "Закончилась квота или баланс Vision API. Пополните баланс или выберите другого провайдера.",
                status_code=402,
            )
        if status == 429:
            return OcrError(
                "Превышен лимит запросов Vision API (HTTP 429). Повторяем с паузой…",
                status_code=429,
                retryable=True,
            )
        if status in (400, 404, 422) and any(
            w in low
            for w in ("model", "vision", "image", "multimodal", "not found", "does not exist", "unsupported")
        ):
            return OcrError(
                f"Модель «{model}» недоступна или не поддерживает изображения (vision). "
                f"Выберите мультимодальную модель.{f' ({detail})' if detail else ''}",
                status_code=400,
            )
        if status >= 500:
            return OcrError(
                f"Сервер Vision API временно недоступен (HTTP {status}). Повторяем…",
                status_code=status,
                retryable=True,
            )
        return OcrError(
            f"Vision API отклонил запрос (HTTP {status})."
            f"{f' {detail}' if detail else ' Проверьте Base URL, модель и параметры.'}",
            status_code=400,
        )

    @staticmethod
    def _sleep_backoff(seconds: float, cancel_event: threading.Event | None) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            check_cancelled(cancel_event)
            time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))

    def _post_with_retry(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        *,
        settings: OcrSettings,
        cancel_event: threading.Event | None,
    ) -> dict[str, Any]:
        attempts = max(1, settings.max_retries + 1)
        last_err: OcrError | None = None
        rng = random.Random(0)
        timeout = httpx.Timeout(settings.timeout_s, connect=min(15.0, settings.timeout_s))
        with httpx.Client(timeout=timeout, transport=self._transport, follow_redirects=False) as client:
            for attempt in range(attempts):
                check_cancelled(cancel_event)
                try:
                    resp = client.post(url, headers=headers, json=payload)
                except httpx.TimeoutException:
                    last_err = OcrError(
                        f"Превышено время ожидания ответа Vision API ({settings.timeout_s:.0f} с).",
                        retryable=True,
                    )
                except httpx.ConnectError:
                    last_err = OcrError(
                        "Нет сети или сервер Vision API недоступен. "
                        "Проверьте интернет-соединение и Base URL.",
                        retryable=True,
                    )
                except httpx.HTTPError:
                    last_err = OcrError("Ошибка сети при обращении к Vision API.", retryable=True)
                else:
                    if resp.status_code >= 400:
                        last_err = self._http_error(resp.status_code, resp.content, settings.model)
                        if resp.status_code == 429:
                            retry_after = resp.headers.get("Retry-After", "")
                            if retry_after.replace(".", "", 1).isdigit():
                                delay = min(10.0, float(retry_after))
                            else:
                                delay = min(8.0, 0.4 * (2**attempt)) + rng.uniform(0.0, 0.15)
                        else:
                            delay = min(8.0, 0.4 * (2**attempt)) + rng.uniform(0.0, 0.15)
                        if not last_err.retryable:
                            raise last_err
                        if attempt + 1 < attempts:
                            self._sleep_backoff(delay, cancel_event)
                            continue
                        if resp.status_code == 429:
                            raise OcrError(
                                "Vision API не принял запрос после повторов: превышен лимит (HTTP 429). "
                                "Подождите минуту и попробуйте снова.",
                                status_code=429,
                            )
                        raise last_err
                    try:
                        data = resp.json()
                    except ValueError as exc:
                        last_err = OcrError(
                            "Vision API вернул не-JSON HTTP-ответ (проверьте Base URL).",
                            retryable=attempt + 1 < attempts,
                        )
                        if attempt + 1 < attempts:
                            self._sleep_backoff(0.3 * (2**attempt), cancel_event)
                            continue
                        raise last_err from exc
                    if not isinstance(data, dict):
                        raise OcrError("Неожиданный формат HTTP-ответа Vision API")
                    return data

                if attempt + 1 < attempts:
                    self._sleep_backoff(min(6.0, 0.35 * (2**attempt)) + rng.uniform(0.0, 0.1), cancel_event)
        assert last_err is not None
        last_err.retryable = False
        raise last_err

    # -- OcrProvider API ----------------------------------------------------
    def recognize_batch(
        self,
        items: list[OcrBlockInput],
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
        on_request: Callable[[], None] | None = None,
    ) -> dict[str, OcrBlockResult]:
        if not items:
            return {}
        check_cancelled(cancel_event)
        preset_local = settings.base_url.startswith(("http://127.0.0.1", "http://localhost"))
        if not api_key and not preset_local:
            raise OcrError(
                "Не задан API-ключ для Vision API. Откройте Настройки → Распознавание (OCR) "
                "или выберите офлайн-режим «Ручная вычитка / эталон КРН».",
                status_code=400,
            )
        url, headers, payload = self.build_request(settings, items, api_key)
        if on_request is not None:
            on_request()
        try:
            data = self._post_with_retry(url, headers, payload, settings=settings, cancel_event=cancel_event)
            check_cancelled(cancel_event)
            raw_text = self.extract_text(settings.protocol, data)
            ids = [it.block_id for it in items]
            return parse_vision_json(raw_text, ids, provider=self.name)
        except OcrError as exc:
            safe = redact_secret_text(exc.message_ru, api_key)
            if safe != exc.message_ru:
                raise OcrError(safe, status_code=exc.status_code, retryable=exc.retryable) from None
            raise

    def test_connection(
        self,
        *,
        settings: OcrSettings,
        api_key: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[bool, str]:
        preset_local = settings.base_url.startswith(("http://127.0.0.1", "http://localhost"))
        if not api_key and not preset_local:
            return False, "Введите и сохраните API-ключ перед проверкой подключения"
        # Tiny real image verifies the selected model actually accepts vision input
        img = np.full((48, 96, 3), 255, dtype=np.uint8)
        cv2.line(img, (18, 30), (78, 30), (153, 63, 30), 2)
        ok, buf = cv2.imencode(".png", img)
        probe = OcrBlockInput(
            block_id="ping",
            kind="short_label",
            crop_png=buf.tobytes() if ok else b"",
            context_hint="Тест подключения: верни text='ok'",
        )
        try:
            res = self.recognize_batch([probe], settings=settings, api_key=api_key, cancel_event=cancel_event)
        except OcrError as exc:
            return False, exc.message_ru
        if "ping" in res:
            return True, f"Подключено: {settings.model} принимает изображения и отвечает JSON"
        return False, "Модель ответила, но не вернула ожидаемый JSON"


def make_test_png(width: int = 64, height: int = 32) -> bytes:
    buf_io = io.BytesIO()
    img = np.full((height, width, 3), 255, dtype=np.uint8)
    ok, enc = cv2.imencode(".png", img)
    del buf_io
    return enc.tobytes() if ok else b""
