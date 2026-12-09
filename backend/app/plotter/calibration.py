"""Explicit, one-command-at-a-time pen calibration and per-connection persistence."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from backend.app.core.config import get_settings
from backend.app.plotter.grbl import PEN_CANDIDATES, GrblDriver, GrblError, PenConfig


class CalibrationWizard:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.initial: str | None = None
        self.next_index = 0
        self.pending: str | None = None
        self.observations: list[dict[str, str]] = []
        self.connection_key: str | None = None

    def _path(self) -> Path:
        return get_settings().data_dir / "plotter-calibrations.json"

    def _load(self) -> dict[str, dict[str, Any]]:
        path = self._path()
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("bad root")
            return data
        except (OSError, ValueError) as exc:
            raise GrblError(
                "Не удалось прочитать файл калибровки; проверьте его или создайте заново"
            ) from exc

    def _save(self, records: dict[str, dict[str, Any]]) -> None:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temporary, path)
        except OSError as exc:
            raise GrblError("Не удалось сохранить калибровку") from exc
        finally:
            temporary.unlink(missing_ok=True)

    def restore(self, driver: GrblDriver) -> None:
        with self._lock:
            self.initial, self.pending, self.connection_key = None, None, None
            entry = self._load().get(driver.connection_key or "")
            if not entry:
                return
            if (
                not isinstance(entry, dict)
                or not isinstance(entry.get("up"), str)
                or not isinstance(entry.get("down"), str)
            ):
                raise GrblError("Сохранённая калибровка повреждена")
            # Legacy M/S or nonstandard Z records cannot drive this machine.
            if (entry["up"], entry["down"]) != PEN_CANDIDATES:
                return
            try:
                z_min, z_max = float(entry.get("z_min", -10)), float(entry.get("z_max", 10))
            except (TypeError, ValueError) as exc:
                raise GrblError("Повреждены границы оси Z в калибровке") from exc
            driver.install_calibration(entry["up"], entry["down"], z_min=z_min, z_max=z_max)

    def start(self, driver: GrblDriver, initial: str) -> dict:
        if initial not in {"up", "down", "unknown"}:
            raise GrblError("Укажите текущее положение пера")
        with self._lock:
            if not driver.connection_key:
                raise GrblError("Плоттер не подключён")
            driver.clear_calibration()
            records = self._load()
            records.pop(driver.connection_key, None)
            self._save(records)
            self.initial, self.next_index, self.pending = initial, 0, None
            self.observations = []
            self.connection_key = driver.connection_key
            return self.state()

    def _check(self, driver: GrblDriver) -> None:
        if self.initial is None or self.connection_key != driver.connection_key or not driver.connection_key:
            raise GrblError("Начните калибровку для текущего подключения")

    def state(self) -> dict:
        return {
            "initial": self.initial,
            "next_index": self.next_index,
            "pending": self.pending,
            "candidates": list(PEN_CANDIDATES),
            "observations": list(self.observations),
        }

    def test(self, driver: GrblDriver, index: int) -> dict:
        with self._lock:
            self._check(driver)
            if self.pending is not None:
                raise GrblError("Сначала укажите результат предыдущей команды")
            if index != self.next_index or not 0 <= index < len(PEN_CANDIDATES):
                raise GrblError("Кандидаты проверяются по порядку")
            command = PEN_CANDIDATES[index]
            driver.try_pen_candidate(command)
            self.pending = command
            return self.state()

    def skip(self, driver: GrblDriver) -> dict:
        with self._lock:
            self._check(driver)
            if self.pending is not None or self.next_index >= len(PEN_CANDIDATES):
                raise GrblError("Нельзя пропустить текущий шаг")
            self.observations.append({"command": PEN_CANDIDATES[self.next_index], "result": "skipped"})
            self.next_index += 1
            return self.state()

    def observe(self, driver: GrblDriver, result: str) -> dict:
        with self._lock:
            self._check(driver)
            if self.pending is None or result not in {"up", "down", "no_move"}:
                raise GrblError("Сначала отправьте кандидат и укажите его результат")
            self.observations.append({"command": self.pending, "result": result})
            self.pending = None
            self.next_index += 1
            return self.state()

    def finish(self, driver: GrblDriver, up: str, down: str) -> dict:
        with self._lock:
            self._check(driver)
            if self.pending is not None:
                raise GrblError("Сначала отметьте результат текущего кандидата")
            if not any(o["command"] == up and o["result"] == "up" for o in self.observations) or not any(
                o["command"] == down and o["result"] == "down" for o in self.observations
            ):
                raise GrblError("Нужно явно наблюдать подъём и опускание на разных командах")
            PenConfig(
                mode="custom", custom_up=up, custom_down=down, z_min=driver.pen.z_min, z_max=driver.pen.z_max
            ).validate()
            records = self._load()
            records[driver.connection_key or ""] = {
                "up": up,
                "down": down,
                "z_min": driver.pen.z_min,
                "z_max": driver.pen.z_max,
            }
            self._save(records)
            driver.install_calibration(up, down)
            self.initial = None
            return {"up": up, "down": down, "calibrated": True}
