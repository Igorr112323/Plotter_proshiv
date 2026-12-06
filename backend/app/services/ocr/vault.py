"""OS-protected API key vault: Windows DPAPI via ``ctypes`` (zero extra packages).

Non-Windows platforms use an explicit machine-bound HMAC/XOR fallback (file mode 0600) and log a
clear warning so behaviour is never silently mistaken for DPAPI. Secrets never enter
``AppSettings``, ``.inkflow`` archives, profile backups or logs.
"""

from __future__ import annotations

import base64
import ctypes
import getpass
import hashlib
import hmac
import json
import logging
import os
import secrets
import sys
import threading
import uuid
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path

from backend.app.core.config import get_settings

logger = logging.getLogger("inkflow.vault")

_ENTROPY = b"InkFlowStudio.OcrKeyVault.v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01
_VAULT_SLOT = "ocr_vision_api_key"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _make_blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buf = ctypes.create_string_buffer(data, max(1, len(data)))
    blob = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    return blob, buf


def _windows_dpapi_protect(plaintext: bytes) -> bytes:
    in_blob, _in_buf = _make_blob(plaintext)
    ent_blob, _ent_buf = _make_blob(_ENTROPY)
    out_blob = _DataBlob()
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "InkFlow Studio OCR API key",
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError(f"CryptProtectData failed: {ctypes.GetLastError()}")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _windows_dpapi_unprotect(ciphertext: bytes) -> bytes:
    in_blob, _in_buf = _make_blob(ciphertext)
    ent_blob, _ent_buf = _make_blob(_ENTROPY)
    out_blob = _DataBlob()
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise OSError(f"CryptUnprotectData failed: {ctypes.GetLastError()}")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def mask_secret(secret: str | None) -> str | None:
    if not secret:
        return None
    s = secret.strip()
    if not s:
        return None
    if len(s) <= 7:
        return "••••"
    head = "sk-" if s.startswith("sk-") else s[:2]
    return f"{head}••••{s[-4:]}"


class KeyVault:
    """Stores encrypted secrets in ``{data_dir}/secrets.json`` (never world-readable)."""

    def __init__(
        self,
        path: Path | None = None,
        *,
        force_backend: str | None = None,
        protect_fn: Callable[[bytes], bytes] | None = None,
        unprotect_fn: Callable[[bytes], bytes] | None = None,
    ) -> None:
        self._path = path or (get_settings().data_dir / "secrets.json")
        self._lock = threading.RLock()
        self._warned = False
        if protect_fn and unprotect_fn:
            self._backend = "dpapi"
            self._protect = protect_fn
            self._unprotect = unprotect_fn
        elif force_backend == "fallback" or sys.platform != "win32":
            self._backend = "fallback"
            self._protect = self._fallback_protect
            self._unprotect = self._fallback_unprotect
        else:
            self._backend = "dpapi"
            self._protect = _windows_dpapi_protect
            self._unprotect = _windows_dpapi_unprotect

    @property
    def path(self) -> Path:
        return self._path

    @property
    def backend(self) -> str:
        return self._backend

    def _warn_fallback(self) -> None:
        if self._backend == "fallback" and not self._warned:
            self._warned = True
            logger.warning(
                "Windows DPAPI недоступен на этой ОС (%s): ключ OCR хранится в %s (права 0600, "
                "машинно-зависимое шифрование-заглушка). Не переносите secrets.json между ПК.",
                sys.platform,
                self._path.name,
            )

    @staticmethod
    def _machine_key() -> bytes:
        machine_id = ""
        for candidate in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                machine_id = Path(candidate).read_text(encoding="utf-8").strip()
                if machine_id:
                    break
            except OSError:
                continue
        seed = f"{machine_id}|{uuid.getnode()}|{getpass.getuser()}|inkflow-fallback-v1"
        return hashlib.sha256(seed.encode("utf-8")).digest()

    @classmethod
    def _keystream(cls, key: bytes, nonce: bytes, length: int) -> bytes:
        out = bytearray()
        counter = 0
        while len(out) < length:
            out.extend(hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
            counter += 1
        return bytes(out[:length])

    def _fallback_protect(self, plaintext: bytes) -> bytes:
        self._warn_fallback()
        key = self._machine_key()
        nonce = secrets.token_bytes(16)
        ct = bytes(
            a ^ b for a, b in zip(plaintext, self._keystream(key, nonce, len(plaintext)), strict=False)
        )
        tag = hmac.new(key, nonce + ct, hashlib.sha256).digest()[:16]
        return b"fb1:" + base64.urlsafe_b64encode(nonce + ct + tag)

    def _fallback_unprotect(self, token: bytes) -> bytes:
        self._warn_fallback()
        if not token.startswith(b"fb1:"):
            raise ValueError("Неизвестный формат защищённого ключа")
        raw = base64.urlsafe_b64decode(token[4:])
        if len(raw) < 32:
            raise ValueError("Повреждённый secrets.json")
        nonce, ct, tag = raw[:16], raw[16:-16], raw[-16:]
        key = self._machine_key()
        expected = hmac.new(key, nonce + ct, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, expected):
            raise ValueError("Ключ зашифрован на другой машине или повреждён")
        return bytes(a ^ b for a, b in zip(ct, self._keystream(key, nonce, len(ct)), strict=False))

    def _read_all(self) -> dict[str, str]:
        if not self._path.is_file():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data.get("secrets", {}) if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_all(self, secrets_map: dict[str, str]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "backend": self._backend, "secrets": secrets_map}, fh, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)

    def set_api_key(self, value: str | None) -> None:
        with self._lock:
            data = self._read_all()
            if value is None or not value.strip():
                data.pop(_VAULT_SLOT, None)
            else:
                # Never log `value`
                protected = self._protect(value.strip().encode("utf-8"))
                data[_VAULT_SLOT] = base64.b64encode(protected).decode("ascii")
            if data:
                self._write_all(data)
            else:
                self._path.unlink(missing_ok=True)

    def get_api_key(self) -> str | None:
        with self._lock:
            data = self._read_all()
            raw = data.get(_VAULT_SLOT)
            if not raw:
                return None
            try:
                token = base64.b64decode(raw.encode("ascii"))
                if self._backend == "dpapi" and token.startswith(b"fb1:"):
                    plain = self._fallback_unprotect(token)
                else:
                    plain = self._unprotect(token)
                return plain.decode("utf-8")
            except (ValueError, OSError, UnicodeDecodeError) as exc:
                logger.warning("Не удалось расшифровать сохранённый ключ OCR: %s", type(exc).__name__)
                return None

    def masked_api_key(self) -> str | None:
        return mask_secret(self.get_api_key())

    def has_api_key(self) -> bool:
        return bool(self.get_api_key())


_vault: KeyVault | None = None
_vault_lock = threading.Lock()


def get_key_vault() -> KeyVault:
    global _vault
    with _vault_lock:
        if _vault is None:
            _vault = KeyVault()
        return _vault


def reset_key_vault() -> None:
    global _vault
    with _vault_lock:
        _vault = None
