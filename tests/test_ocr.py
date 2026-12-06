"""Stage 4 OCR/HTR: key vault (DPAPI + fallback), SHA-256 cache, Vision protocols/retries, REST."""

from __future__ import annotations

import json
import logging
import os
import stat
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.services.ocr.base import OcrCancelledError, OcrError
from backend.app.services.ocr.cache import OcrCache, make_cache_key
from backend.app.services.ocr.models import (
    OcrBlockInput,
    OcrBlockResult,
    OcrSettings,
    OcrSettingsUpdate,
)
from backend.app.services.ocr.settings_store import (
    OcrSettingsStore,
    VisionApiProvider,
    get_ocr_service,
    get_ocr_settings_store,
)
from backend.app.services.ocr.vault import KeyVault, mask_secret
from backend.app.services.ocr.vision_api import make_test_png, parse_vision_json
from backend.app.services.pdf_analyzer.models import DocumentAnalysis


def test_parse_vision_json_fences_think_confidence_and_shapes() -> None:
    raw = """<think>рассуждения модели</think>
    ```json
    {"blocks": {
      "b1": {"text": "  При движении\\nагрегата ", "confidence": 92},
      "2": "3",
      "b3": {"text": "ё й", "confidence": 150}
    }}
    ```"""
    out = parse_vision_json(raw, ["b1", "b2", "b3"])
    assert out["b1"].text == "При движении\nагрегата"
    assert out["b1"].confidence == pytest.approx(0.92)
    assert out["b2"].text == "3"
    assert out["b3"].confidence == 1.0

    with pytest.raises(OcrError, match="без JSON"):
        parse_vision_json("извините, я не вижу руку", ["b1"])


def test_vision_request_headers_and_no_key_in_url() -> None:
    item = OcrBlockInput(block_id="b1", kind="lined_text", crop_png=make_test_png())
    key = "sk-test-abcdef1234567890"

    oa = OcrSettings(protocol="openai_compatible", base_url="https://api.openai.com/v1/")
    url, headers, payload = VisionApiProvider.build_request(oa, [item], key)
    assert url == "https://api.openai.com/v1/chat/completions"
    assert headers["Authorization"] == f"Bearer {key}"
    assert key not in url
    assert any(c.get("type") == "image_url" for c in payload["messages"][1]["content"])

    gm = OcrSettings(
        preset="gemini",
        protocol="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        model="gemini-2.0-flash",
    )
    url, headers, payload = VisionApiProvider.build_request(gm, [item], key)
    assert headers["x-goog-api-key"] == key
    assert "Authorization" not in headers
    assert key not in url and "?" not in url
    assert url.endswith("/models/gemini-2.0-flash:generateContent")
    assert payload["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/png"

    an = OcrSettings(
        preset="anthropic",
        protocol="anthropic",
        base_url="https://api.anthropic.com/v1",
        model="claude-3-5-haiku-latest",
    )
    url, headers, payload = VisionApiProvider.build_request(an, [item], key)
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == key
    assert headers["anthropic-version"] == "2023-06-01"
    assert key not in url
    assert payload["messages"][0]["content"][1]["type"] == "image"


def test_key_vault_dpapi_mock_and_permissions(tmp_path: Path) -> None:
    calls: list[bytes] = []

    def fake_protect(data: bytes) -> bytes:
        calls.append(data)
        return b"DPAPI" + data[::-1]

    def fake_unprotect(data: bytes) -> bytes:
        assert data.startswith(b"DPAPI")
        return data[5:][::-1]

    path = tmp_path / "secrets.json"
    vault = KeyVault(path, protect_fn=fake_protect, unprotect_fn=fake_unprotect)
    secret = "sk-live-SuperSecret987654321"
    vault.set_api_key(secret)
    assert vault.backend == "dpapi"
    assert calls == [secret.encode()]
    raw = path.read_text(encoding="utf-8")
    assert secret not in raw
    assert secret[::-1] not in raw
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert vault.get_api_key() == secret
    assert vault.masked_api_key() == mask_secret(secret)
    assert secret not in (vault.masked_api_key() or "")
    vault.set_api_key("")
    assert not path.exists()
    assert vault.get_api_key() is None


def test_key_vault_non_windows_fallback_warns_explicitly(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "secrets.json"
    vault = KeyVault(path, force_backend="fallback")
    secret = "sk-fallback-secret-000111222"
    with caplog.at_level(logging.WARNING):
        vault.set_api_key(secret)
    assert vault.backend == "fallback"
    assert "DPAPI недоступен" in caplog.text
    raw = path.read_text(encoding="utf-8")
    assert secret not in raw
    import base64

    token = base64.b64decode(json.loads(raw)["secrets"]["ocr_vision_api_key"])
    assert token.startswith(b"fb1:")
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    # New instance on same machine can read it back
    vault2 = KeyVault(path, force_backend="fallback")
    assert vault2.get_api_key() == secret


def test_ocr_settings_rest_never_persists_or_returns_api_key(
    client: TestClient, isolated_data_dir: Path
) -> None:
    secret = "sk-never-persist-me-99887766"
    r = client.patch(
        "/api/ocr/settings",
        json={"provider": "vision_api", "preset": "openai", "api_key": secret},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["has_api_key"] is True
    assert secret not in r.text
    assert body["masked_api_key"].endswith("7766")

    settings_file = isolated_data_dir / "ocr_settings.json"
    assert settings_file.is_file()
    assert secret not in settings_file.read_text(encoding="utf-8")
    assert "api_key" not in json.loads(settings_file.read_text(encoding="utf-8"))

    for endpoint in ("/api/ocr/settings", "/api/settings"):
        resp = client.get(endpoint)
        assert resp.status_code == 200
        assert secret not in resp.text

    # None keeps key; "" clears it
    r2 = client.patch("/api/ocr/settings", json={"model": "gpt-4o"})
    assert r2.json()["has_api_key"] is True
    r3 = client.patch("/api/ocr/settings", json={"api_key": ""})
    assert r3.json()["has_api_key"] is False
    assert r3.json()["masked_api_key"] is None

    # Secrets in URLs are rejected
    for bad in (
        "https://api.example.com/v1?api_key=abc",
        "https://user:pass@api.example.com/v1",
        "ftp://api.example.com/v1",
    ):
        rb = client.patch("/api/ocr/settings", json={"base_url": bad})
        assert rb.status_code == 422


def test_presets_and_local_htr_informative_stub(client: TestClient) -> None:
    r = client.get("/api/ocr/presets")
    assert r.status_code == 200
    data = r.json()
    assert len(data["presets"]) == 10
    if data["vault_backend"] != "dpapi":
        assert "DPAPI" in (data["vault_warning"] or "")


def test_vision_provider_retries_429_5xx_timeout_and_cancel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(VisionApiProvider, "_sleep_backoff", staticmethod(lambda s, c: None))
    item = OcrBlockInput(block_id="b1", kind="short_label", crop_png=make_test_png())
    settings = OcrSettings(max_retries=3, timeout_s=5.0)
    key = "sk-retry-key-123456789"
    ok_json = {"choices": [{"message": {"content": '{"b1": {"text": "5", "confidence": 0.97}}'}}]}

    # 429 -> 503 -> 200
    seen: list[httpx.Request] = []

    def flaky(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if len(seen) == 1:
            return httpx.Response(429, json={"error": {"message": "rate limit"}})
        if len(seen) == 2:
            return httpx.Response(503, json={"error": {"message": "unavailable"}})
        return httpx.Response(200, json=ok_json)

    prov = VisionApiProvider(transport=httpx.MockTransport(flaky))
    out = prov.recognize_batch([item], settings=settings, api_key=key)
    assert len(seen) == 3
    assert out["b1"].text == "5"
    assert all(req.headers["Authorization"] == f"Bearer {key}" for req in seen)

    # Timeout exhausts retries with Russian message
    calls = 0

    def always_timeout(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("slow", request=req)

    prov_to = VisionApiProvider(transport=httpx.MockTransport(always_timeout))
    with pytest.raises(OcrError, match="Превышено время ожидания"):
        prov_to.recognize_batch([item], settings=settings, api_key=key)
    assert calls == 4

    # 401 is NOT retried
    auth_calls = 0

    def bad_auth(_: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        auth_calls += 1
        return httpx.Response(401, json={"error": {"message": "invalid key"}})

    with pytest.raises(OcrError, match="API-ключ"):
        VisionApiProvider(transport=httpx.MockTransport(bad_auth)).recognize_batch(
            [item], settings=settings, api_key=key
        )
    assert auth_calls == 1

    # Cancellation between retries -> OcrCancelledError
    ev = threading.Event()
    cancel_calls = 0

    def slow_429(_: httpx.Request) -> httpx.Response:
        nonlocal cancel_calls
        cancel_calls += 1
        ev.set()
        return httpx.Response(429, json={"error": {"message": "rate"}})

    with pytest.raises(OcrCancelledError):
        VisionApiProvider(transport=httpx.MockTransport(slow_429)).recognize_batch(
            [item], settings=settings, api_key=key, cancel_event=ev
        )
    assert cancel_calls == 1


def test_secret_echo_from_server_is_redacted_in_provider_and_rest(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(VisionApiProvider, "_sleep_backoff", staticmethod(lambda s, c: None))
    secret = "sk-live-ECHOEDSECRET556677"
    item = OcrBlockInput(block_id="b1", kind="short_label", crop_png=make_test_png())
    settings = OcrSettings(max_retries=0)

    def echo(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": f"bad request with Bearer {secret}"}})

    prov = VisionApiProvider(transport=httpx.MockTransport(echo))
    with pytest.raises(OcrError) as ei:
        prov.recognize_batch([item], settings=settings, api_key=secret)
    assert secret not in str(ei.value)
    assert "***" in str(ei.value)

    # Through /api/ocr/test (key passed only in request body, not vault)
    import backend.app.services.ocr.settings_store as ss

    monkeypatch.setattr(ss, "_vision_provider", prov)
    r = client.post(
        "/api/ocr/test",
        json={"api_key": secret, "timeout_s": 5},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert secret not in r.text


def test_sha256_cache_excludes_api_key_and_tracks_content(tmp_path: Path) -> None:
    png = make_test_png()
    base = make_cache_key(
        provider="vision_api",
        protocol="openai_compatible",
        base_url="https://api.openai.com/v1/",
        model="gpt-4o-mini",
        kind="lined_text",
        png_bytes=png,
    )
    same = make_cache_key(
        provider="vision_api",
        protocol="openai_compatible",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        kind="lined_text",
        png_bytes=png,
    )
    diff_img = make_cache_key(
        provider="vision_api",
        protocol="openai_compatible",
        base_url="https://api.openai.com/v1",
        model="gpt-4o-mini",
        kind="lined_text",
        png_bytes=png + b"x",
    )
    diff_model = make_cache_key(
        provider="vision_api",
        protocol="openai_compatible",
        base_url="https://api.openai.com/v1",
        model="gpt-4o",
        kind="lined_text",
        png_bytes=png,
    )
    assert base == same
    assert len({base, diff_img, diff_model}) == 3

    db = OcrCache(tmp_path / "ocr_cache.db")
    res = OcrBlockResult(block_id="b1", text="проверка", confidence=0.9, provider="vision_api")
    assert db.get(base, "b1") is None
    db.put_many([(base, "b1", res)])
    assert db.count() == 1
    assert db.get(base, "b1").text == "проверка"  # type: ignore[union-attr]
    assert db.clear() == 1
    assert db.count() == 0


def test_ocr_rest_run_cache_hit_user_edit_guard_and_cancel(
    client: TestClient,
    krn_analysis: DocumentAnalysis,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert client.post("/api/documents/demo").status_code == 200
    assert client.patch("/api/ocr/settings", json={"provider": "manual_edit"}).status_code == 200
    run = client.post(
        "/api/ocr/run", json={"scope": "block", "page_index": 0, "block_ids": ["p0-blk-001-lined_text"]}
    )
    assert run.status_code == 200, run.text
    assert run.json()["recognized"] == 1

    # Mark user edited, then verify OCR run skips it unless force_overwrite=True
    patched = client.patch(
        "/api/pipeline/pages/0/blocks/p0-blk-001-lined_text",
        json={"text": "Моя ручная правка", "rebuild": False},
    )
    assert patched.status_code == 200

    import backend.app.services.ocr.settings_store as ss

    captured: list[httpx.Request] = []

    def fake_openai(req: httpx.Request) -> httpx.Response:
        captured.append(req)
        payload = json.loads(req.content.decode("utf-8"))
        prompt = payload["messages"][1]["content"][0]["text"]
        assert "p0-blk-001-lined_text" in prompt
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": (
                                '{"p0-blk-001-lined_text": {"text": "текст от сети", "confidence": 0.88}}'
                            )
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(ss, "_vision_provider", VisionApiProvider(transport=httpx.MockTransport(fake_openai)))
    assert (
        client.patch(
            "/api/ocr/settings",
            json={
                "provider": "vision_api",
                "api_key": "sk-cache-test-12345678",
                "auto_run_preset_for_krn": False,
            },
        ).status_code
        == 200
    )

    r_skip = client.post(
        "/api/ocr/run",
        json={"scope": "block", "page_index": 0, "block_ids": ["p0-blk-001-lined_text"], "rebuild": False},
    )
    assert r_skip.json()["skipped_user_edited"] == 1
    assert r_skip.json()["recognized"] == 0
    assert len(captured) == 0

    r1 = client.post(
        "/api/ocr/run",
        json={
            "scope": "block",
            "page_index": 0,
            "block_ids": ["p0-blk-001-lined_text"],
            "force_overwrite": True,
            "rebuild": False,
        },
    )
    assert r1.json()["api_requests"] == 1
    assert r1.json()["cache_hits"] == 0

    r2 = client.post(
        "/api/ocr/run",
        json={
            "scope": "block",
            "page_index": 0,
            "block_ids": ["p0-blk-001-lined_text"],
            "force_overwrite": True,
            "rebuild": False,
        },
    )
    assert r2.json()["api_requests"] == 0
    assert r2.json()["cache_hits"] == 1
    assert len(captured) == 1

    # Crop endpoint returns PNG of aligned filled original
    crop = client.get("/api/ocr/blocks/p0-blk-001-lined_text/crop?page_index=0")
    assert crop.status_code == 200
    assert crop.headers["content-type"] == "image/png"
    assert crop.content.startswith(b"\x89PNG\r\n\x1a\n")

    # Clear cache
    assert client.get("/api/ocr/settings").json()["cached_entries"] == 1
    deleted = client.delete("/api/ocr/cache")
    assert deleted.status_code == 200
    assert deleted.json()["removed"] == 1

    # Cancel with no active run is graceful
    c = client.post("/api/ocr/cancel")
    assert c.status_code == 200 and c.json()["cancelled"] is False

    # local_htr stub returns 422 in Russian via exception handler
    r_htr = client.post("/api/ocr/run", json={"scope": "page", "page_index": 0, "provider": "local_htr"})
    assert r_htr.status_code == 422
    assert "onnxruntime" in r_htr.json()["detail"]

    # SettingsStore direct update also validates
    store: OcrSettingsStore = get_ocr_settings_store()
    pub = store.update(OcrSettingsUpdate(preset="ollama"))
    assert pub.base_url == "http://127.0.0.1:11434/v1"
    assert get_ocr_service() is not None


def test_ocr_cache_closes_every_sqlite_connection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows teardown deletes tmp_path: any leaked SQLite/WAL handle triggers WinError 32."""
    import sqlite3

    from backend.app.services.ocr import cache as cache_mod

    real_connect = sqlite3.connect
    opened: list[sqlite3.Connection] = []

    def recording_connect(*args: object, **kwargs: object) -> sqlite3.Connection:
        conn = real_connect(*args, **kwargs)
        opened.append(conn)
        return conn

    monkeypatch.setattr(cache_mod.sqlite3, "connect", recording_connect)
    cache = OcrCache(tmp_path / "ocr_cache.db")
    key = make_cache_key(
        provider="vision_api",
        protocol="openai_compatible",
        base_url="https://api.example.com/v1",
        model="m",
        kind="lined_section",
        png_bytes=make_test_png(),
    )
    res = OcrBlockResult(block_id="b1", text="жнея", confidence=0.98, provider="vision_api")
    cache.put_many([(key, "b1", res)])
    assert cache.get(key, block_id="b1") == res
    assert cache.count() == 1
    assert cache.debug_dump_keys()
    assert cache.clear() == 1

    assert len(opened) >= 6
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            conn.execute("SELECT 1")


def test_dpapi_win32_abi_prototypes_and_64bit_localfree() -> None:
    """Exercise real ctypes prototypes: LPCWSTR desc, fixed DWORD/BOOL, untruncated HLOCAL free."""
    import ctypes
    from types import SimpleNamespace

    from backend.app.services.ocr import vault as vault_mod

    blob_ptr = ctypes.POINTER(vault_mod._DataBlob)
    # Native WinDLL prototypes must use the concrete pointer, not an unresolved
    # ctypes string forward declaration (which can segfault during conversion).
    assert vault_mod._BlobPtr is blob_ptr
    protect_proto = ctypes.CFUNCTYPE(
        ctypes.c_int32,
        blob_ptr,
        ctypes.c_wchar_p,
        blob_ptr,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        blob_ptr,
    )
    unprotect_proto = ctypes.CFUNCTYPE(
        ctypes.c_int32,
        blob_ptr,
        ctypes.POINTER(ctypes.c_wchar_p),
        blob_ptr,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        blob_ptr,
    )
    free_proto = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)

    allocated: dict[int, ctypes.Array] = {}
    freed: list[int] = []
    descriptions: list[str | None] = []
    fail_next = {"protect": False}

    def _read_blob(ptr: object) -> bytes:
        b = ctypes.cast(ptr, blob_ptr).contents
        return ctypes.string_at(b.pbData, b.cbData)

    @protect_proto
    def fake_protect(p_in, desc, p_ent, _reserved, _prompt, flags, p_out):
        expected_size = 16 if ctypes.sizeof(ctypes.c_void_p) == 8 else 8
        assert ctypes.sizeof(vault_mod._DataBlob) == expected_size
        assert flags == 1
        assert _read_blob(p_ent) == vault_mod._ENTROPY
        descriptions.append(desc)
        if fail_next["protect"]:
            return 0
        raw = bytes(b ^ 0xA5 for b in _read_blob(p_in))
        buf = (ctypes.c_ubyte * max(1, len(raw)))(*(raw or b"\x00"))
        addr = ctypes.addressof(buf)
        allocated[addr] = buf
        out = ctypes.cast(p_out, blob_ptr).contents
        out.cbData = len(raw)
        out.pbData = ctypes.cast(buf, vault_mod._BytePtr)
        return 1

    @unprotect_proto
    def fake_unprotect(p_in, p_desc, p_ent, _reserved, _prompt, flags, p_out):
        if p_desc:
            p_desc[0] = "InkFlow Studio OCR API key"
        assert flags == 1
        assert _read_blob(p_ent) == vault_mod._ENTROPY
        raw = bytes(b ^ 0xA5 for b in _read_blob(p_in))
        buf = (ctypes.c_ubyte * max(1, len(raw)))(*(raw or b"\x00"))
        addr = ctypes.addressof(buf)
        allocated[addr] = buf
        out = ctypes.cast(p_out, blob_ptr).contents
        out.cbData = len(raw)
        out.pbData = ctypes.cast(buf, vault_mod._BytePtr)
        return 1

    @free_proto
    def fake_free(addr):
        freed.append(int(addr or 0))
        allocated.pop(int(addr or 0), None)
        return None

    protect, unprotect = vault_mod._bind_dpapi(
        SimpleNamespace(CryptProtectData=fake_protect, CryptUnprotectData=fake_unprotect),
        SimpleNamespace(LocalFree=fake_free),
    )
    for secret in ("sk-live-Жнея-КРН-2.1-998877", ""):
        plain = secret.encode("utf-8")
        blob = protect(plain)
        assert blob != plain or not plain
        assert unprotect(blob) == plain

    assert descriptions == ["InkFlow Studio OCR API key"] * 2
    assert allocated == {}
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert all(a > 0xFFFFFFFF for a in freed), "Expected real 64-bit heap addresses"

    fail_next["protect"] = True
    with pytest.raises(OSError, match="CryptProtectData failed"):
        protect(b"x")


def test_krn_preset_reference_spelling_typos_fixed() -> None:
    from backend.app.services.ocr.krn_preset import SECTION_TEXTS, TABLE_LEFT_ITEMS

    assert "бесподпорный срез стеблей" in SECTION_TEXTS["Процесс работы"][4]
    assert "беспородный" not in str(SECTION_TEXTS)
    assert TABLE_LEFT_ITEMS[3] == "4. Тяговый предохранитель и прокос"
    assert "Пьезовый" not in str(TABLE_LEFT_ITEMS)
