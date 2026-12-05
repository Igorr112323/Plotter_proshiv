"""Thread-safe atomic JSON persistence for user settings."""

from __future__ import annotations

import contextlib
import json
import os
import threading
from pathlib import Path

from pydantic import ValidationError

from backend.app.core.config import get_settings
from backend.app.models.common import AppSettings, AppSettingsUpdate


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (get_settings().data_dir / "settings.json")
        self._lock = threading.RLock()
        self._cache: AppSettings | None = None

    @property
    def path(self) -> Path:
        return self._path

    def get(self) -> AppSettings:
        with self._lock:
            if self._cache is not None:
                return self._cache.model_copy(deep=True)
            if self._path.exists():
                try:
                    raw = json.loads(self._path.read_text(encoding="utf-8"))
                    self._cache = AppSettings.model_validate(raw)
                    return self._cache.model_copy(deep=True)
                except (OSError, json.JSONDecodeError, ValidationError):
                    # Corrupted settings must never crash startup; back up and reset.
                    with contextlib.suppress(OSError):
                        self._path.replace(self._path.with_suffix(".corrupted.json"))
            self._cache = AppSettings()
            return self._cache.model_copy(deep=True)

    def update(self, patch: AppSettingsUpdate) -> AppSettings:
        with self._lock:
            current = self.get()
            data = current.model_dump()
            for key, value in patch.model_dump(exclude_none=True).items():
                data[key] = value
            updated = AppSettings.model_validate(data)
            self.save(updated)
            return updated.model_copy(deep=True)

    def save(self, settings: AppSettings) -> None:
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self._path.with_suffix(".tmp")
            tmp_path.write_text(
                json.dumps(settings.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp_path, self._path)
            self._cache = settings.model_copy(deep=True)

    def reset(self) -> AppSettings:
        fresh = AppSettings()
        self.save(fresh)
        return fresh.model_copy(deep=True)


_settings_store: SettingsStore | None = None
_store_lock = threading.Lock()


def get_settings_store() -> SettingsStore:
    global _settings_store
    with _store_lock:
        if _settings_store is None:
            _settings_store = SettingsStore()
        return _settings_store
