"""SHA-256 content-addressed OCR cache in ``{data_dir}/ocr_cache.db`` (SQLite, WAL)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from backend.app.core.config import get_settings
from backend.app.services.ocr.models import OcrBlockResult

PROMPT_VERSION = "krn-ru-vision-v1"


def image_sha256(png_bytes: bytes) -> str:
    return hashlib.sha256(png_bytes).hexdigest()


def make_cache_key(
    *,
    provider: str,
    protocol: str,
    base_url: str,
    model: str,
    kind: str,
    png_bytes: bytes,
    extra: str = "",
) -> str:
    normalized_url = base_url.strip().rstrip("/").lower()
    payload = "\x1f".join(
        [
            PROMPT_VERSION,
            provider,
            protocol,
            normalized_url,
            model.strip(),
            kind,
            image_sha256(png_bytes),
            extra,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class OcrCache:
    def __init__(self, db_path: Path | None = None) -> None:
        self._path = db_path or (get_settings().data_dir / "ocr_cache.db")
        self._lock = threading.RLock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @property
    def path(self) -> Path:
        return self._path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # ``with sqlite3.connect(...)`` commits/rolls back but NEVER closes the handle; on Windows
        # an unclosed WAL handle keeps ocr_cache.db-wal/-shm locked (WinError 32 on cleanup).
        conn = sqlite3.connect(self._path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ocr_cache (
                    cache_key TEXT PRIMARY KEY,
                    block_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    text TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def get(self, cache_key: str, block_id: str) -> OcrBlockResult | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT block_id, provider, text, confidence FROM ocr_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if row is None:
            return None
        return OcrBlockResult(
            block_id=block_id,
            text=str(row["text"]),
            confidence=float(row["confidence"]),
            provider=str(row["provider"]),
        )

    def put_many(self, entries: list[tuple[str, str, OcrBlockResult]]) -> None:
        if not entries:
            return
        now = datetime.now(UTC).isoformat()
        rows = [
            (key, block_id, res.provider, res.provider, res.text, res.confidence, now)
            for key, block_id, res in entries
        ]
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO ocr_cache (cache_key, block_id, provider, model, text, confidence, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    text = excluded.text,
                    confidence = excluded.confidence,
                    created_at = excluded.created_at
                """,
                rows,
            )

    def count(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM ocr_cache").fetchone()
        return int(row["n"]) if row else 0

    def clear(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM ocr_cache")
            return int(cur.rowcount or 0)

    def debug_dump_keys(self) -> list[str]:
        with self._lock, self._connect() as conn:
            return [json.dumps(dict(r)) for r in conn.execute("SELECT cache_key, provider FROM ocr_cache")]


_cache: OcrCache | None = None
_cache_lock = threading.Lock()


def get_ocr_cache() -> OcrCache:
    global _cache
    with _cache_lock:
        if _cache is None:
            _cache = OcrCache()
        return _cache


def reset_ocr_cache() -> None:
    global _cache
    with _cache_lock:
        _cache = None
