"""Fail-closed GRBL transport. Coordinates are work coordinates, in millimetres.

No command is sent by connect(). The controller can still reset electrically when a USB
adapter opens; operators must keep the pen raised and verify the machine before use.
"""

from __future__ import annotations

import contextlib
import errno
import math
import re
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

import serial
from serial.tools import list_ports


class GrblError(RuntimeError):
    """Operator-facing GRBL error."""


@dataclass(frozen=True)
class Bounds:
    min_x: float = 0
    min_y: float = 0
    max_x: float = 210
    max_y: float = 297
    max_feed: float = 5000

    def check(self, x: float, y: float) -> None:
        if not all(math.isfinite(v) for v in (x, y)) or not (
            self.min_x <= x <= self.max_x and self.min_y <= y <= self.max_y
        ):
            raise GrblError(f"Точка X{x:.3f} Y{y:.3f} за границами рабочей области")


PEN_CANDIDATES = ("G1 Z0 F8000", "G1 Z5 F8000")


@dataclass(frozen=True)
class PenConfig:
    mode: str = "disabled"  # disabled or calibrated custom Z
    up: float = 0
    down: float = 0
    up_command: str = "m3"  # legacy profile field, never used to produce a command
    z_min: float = -10
    z_max: float = 10
    custom_up: str = ""
    custom_down: str = ""

    def validate(self) -> None:
        if self.mode not in {"disabled", "custom"}:
            raise GrblError("Поддерживаются только проверенные команды Z; пройдите мастер пера")
        if not all(math.isfinite(v) for v in (self.up, self.down, self.z_min, self.z_max)):
            raise GrblError("Значения калибровки должны быть конечными")
        if self.z_min >= self.z_max:
            raise GrblError("Неверные пределы оси Z")
        if self.mode == "custom":
            if (self.custom_up, self.custom_down) != PEN_CANDIDATES:
                raise GrblError("Нужны проверенные команды подъёма Z0 и опускания Z5")
            if not (self.z_min <= 0 <= self.z_max and self.z_min <= 5 <= self.z_max):
                raise GrblError("Команда пера выходит за пределы оси Z")

    def command(self, up: bool) -> str:
        self.validate()
        if self.mode == "disabled":
            raise GrblError("Сначала настройте механизм пера")
        return self.custom_up if up else self.custom_down


def _fmt(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".") or "0"


def _vector(raw: str) -> tuple[float, float, float]:
    try:
        values = tuple(float(v) for v in raw.split(","))
    except ValueError as exc:
        raise GrblError("Некорректные координаты GRBL") from exc
    if len(values) != 3 or not all(math.isfinite(v) for v in values):
        raise GrblError("Некорректные координаты GRBL")
    return values  # type: ignore[return-value]


def parse_status(
    line: str, wco: tuple[float | None, float | None, float | None] | None = None
) -> dict[str, Any]:
    if not line.startswith("<") or not line.endswith(">"):
        raise GrblError("Некорректный ответ состояния GRBL")
    parts = line[1:-1].split("|")
    out: dict[str, Any] = {
        "state": parts[0],
        "mpos": None,
        "mpos_derived": False,
        "wpos": None,
        "wco": wco,
        "feed": None,
        "spindle": None,
        "pins": "",
    }
    for part in parts[1:]:
        key, sep, value = part.partition(":")
        if not sep:
            continue
        if key in {"MPos", "WPos", "WCO"}:
            out[key.lower()] = _vector(value)
        elif key == "FS":
            try:
                feed, spindle = (float(x) for x in value.split(","))
            except ValueError as exc:
                raise GrblError("Некорректный ответ FS от GRBL") from exc
            if not math.isfinite(feed) or not math.isfinite(spindle):
                raise GrblError("Некорректный ответ FS от GRBL")
            out["feed"], out["spindle"] = feed, spindle
        elif key == "Pn":
            out["pins"] = value
    mpos, wpos, offset = out["mpos"], out["wpos"], out["wco"]
    if mpos and wpos:
        out["wco"] = tuple(m - w for m, w in zip(mpos, wpos, strict=True))
    elif mpos and offset:
        out["wpos"] = tuple(m - off if off is not None else None for m, off in zip(mpos, offset, strict=True))
    elif wpos and offset:
        out["mpos"] = tuple(w + off if off is not None else None for w, off in zip(wpos, offset, strict=True))
        out["mpos_derived"] = True
    return out


def parse_settings(lines: list[str]) -> dict[int, float]:
    result: dict[int, float] = {}
    for line in lines:
        match = re.fullmatch(r"\$(\d+)\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(?:\(.*\))?", line.strip())
        if match:
            value = float(match[2])
            if math.isfinite(value):
                result[int(match[1])] = value
    return result


def list_serial_ports() -> list[dict[str, str]]:
    return [{"port": p.device, "description": p.description} for p in list_ports.comports()]


class _BluetoothSocket:
    def __init__(self, address: str, channel: int) -> None:
        if not re.fullmatch(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}", address) or not 1 <= channel <= 30:
            raise GrblError("Укажите MAC-адрес Bluetooth и RFCOMM-канал 1–30")
        family = getattr(socket, "AF_BTH", None) or getattr(socket, "AF_BLUETOOTH", None)
        protocol = getattr(socket, "BTPROTO_RFCOMM", None)
        if family is None or protocol is None:
            raise GrblError("RFCOMM недоступен в этой системе; используйте виртуальный COM-порт")
        self.sock = socket.socket(family, socket.SOCK_STREAM, protocol)
        try:
            self.sock.settimeout(5)
            self.sock.connect((address, channel))
            self.sock.settimeout(0.1)
        except OSError:
            self.sock.close()
            raise

    def read(self, size: int) -> bytes:
        try:
            data = self.sock.recv(size)
        except TimeoutError:
            return b""
        if not data:
            raise GrblError("Bluetooth-соединение закрыто")
        return data

    def write(self, data: bytes) -> int:
        self.sock.sendall(data)
        return len(data)

    def close(self) -> None:
        self.sock.close()


def _open_serial(port: str, baud: int) -> Any:
    # Configure modem control before opening; no GRBL commands or settings are sent.
    device = serial.Serial(
        port=None,
        baudrate=baud,
        timeout=0.1,
        write_timeout=1,
        bytesize=8,
        parity="N",
        stopbits=1,
        exclusive=True,
    )
    device.dtr = False
    device.rts = False
    device.port = port
    device.open()
    device.reset_input_buffer()
    return device


_WORDS = re.compile(r"([A-Z])([+-]?(?:\d+(?:\.\d*)?|\.\d+))")


def validate_job(lines: list[str], start: tuple[float, float], bounds: Bounds, pen: PenConfig) -> list[str]:
    """Accept only an auditable absolute-mm subset; reject modal/coordinate-system tricks."""
    if not lines or len(lines) > 100000:
        raise GrblError("Задание пусто или слишком велико")
    bounds.check(*start)
    pen.validate()
    x, y = start
    result: list[str] = []
    for index, source in enumerate(lines, 1):
        line = source.strip().upper()
        if not line or line.startswith(";"):
            continue
        if (
            len(line.encode("ascii", "ignore")) > 100
            or not line.isascii()
            or any(ch in line for ch in "\r\n()$!~?")
        ):
            raise GrblError(f"Недопустимая строка {index}")
        if pen.mode == "custom" and line in (pen.command(True), pen.command(False)):
            result.append(line)
            continue
        compact = line.replace(" ", "")
        words = _WORDS.findall(compact)
        if not words or "".join(k + v for k, v in words) != compact:
            raise GrblError(f"Некорректная строка {index}")
        if len({key for key, _ in words}) != len(words):
            raise GrblError(f"Повтор параметра в строке {index}")
        values = {key: float(value) for key, value in words}
        if not all(math.isfinite(v) for v in values.values()):
            raise GrblError(f"Некорректное число в строке {index}")
        code = words[0][0]
        command = values[code]
        if code == "G" and command in (90, 21) and len(words) == 1:
            pass
        elif code == "G" and command in (0, 1) and set(values) <= {"G", "X", "Y", "Z", "F"}:
            if command == 1 and "F" not in values:
                raise GrblError(f"Укажите скорость F для G1 в строке {index}")
            if "F" in values and not 0 < values["F"] <= bounds.max_feed:
                raise GrblError(f"Недопустимая скорость в строке {index}")
            if "Z" in values:
                if (
                    "X" in values
                    or "Y" in values
                    or command != 0
                    or pen.mode != "z"
                    or values["Z"] not in (pen.up, pen.down)
                ):
                    raise GrblError(f"Недопустимое движение Z в строке {index}")
            else:
                if "X" not in values and "Y" not in values:
                    raise GrblError(f"Нет координат в строке {index}")
                x, y = values.get("X", x), values.get("Y", y)
                bounds.check(x, y)
        else:
            raise GrblError(f"Неподдерживаемая команда в строке {index}: {line}")
        result.append(line)
    if not result:
        raise GrblError("Задание не содержит команд")
    return result


class GrblDriver:
    """One connection, one command reader, realtime controls may interrupt a running job."""

    def __init__(self, *, timeout: float = 3.0) -> None:
        self.device: Any = None
        self.connection_key: str | None = None
        self.connection_port: str | None = None
        self.connection_generation = 0
        self.timeout = timeout
        self.bounds = Bounds()
        self.pen = PenConfig()
        self.calibrated = False
        self.homing_enabled = False
        self.no_limit_switches = True
        self._settings: dict[int, float] = {}
        self._io = threading.RLock()
        self._write_lock = threading.Lock()
        self._state_lock = threading.RLock()
        self._abort = threading.Event()
        self._hold_requested = threading.Event()
        self._hold_confirmed = False
        self._paused = threading.Event()
        self._running = False
        self._desynced = False
        self._report_mm_verified = False
        self._rx = bytearray()
        self._wco: tuple[float | None, float | None, float | None] | None = None
        self._status: dict[str, Any] | None = None
        self._last_status_line = ""
        self._log: deque[str] = deque(maxlen=300)
        self._pen_state = "unknown"
        self._job: dict[str, Any] = {"state": "idle", "total": 0, "acked": 0, "error": None}

    def connect(self, port: str, baud: int = 115200, *, transport: str = "serial", channel: int = 1) -> None:
        with self._io:
            if self.device is not None:
                raise GrblError("Сначала отключите текущее устройство")
            if not port.strip() or any(c in port for c in "\r\n\x00") or not 1200 <= baud <= 1000000:
                raise GrblError("Неверный порт или скорость")
            try:
                if transport == "serial":
                    self.device = _open_serial(port, baud)
                elif transport == "bluetooth":
                    self.device = _BluetoothSocket(port, channel)
                else:
                    raise GrblError("Неизвестный транспорт")
            except (OSError, serial.SerialException) as exc:
                # pyserial sometimes wraps the original OSError without chaining it.
                text = str(exc).lower()
                busy = (
                    getattr(exc, "errno", None) in (errno.EBUSY, errno.EACCES, errno.EAGAIN)
                    or getattr(exc, "winerror", None) in (5, 32)
                    or any(
                        x in text
                        for x in (
                            "permissionerror(13",
                            "access is denied",
                            "resource busy",
                            "errno 11",
                            "errno 13",
                            "errno 16",
                            "permission denied",
                        )
                    )
                )
                if transport == "serial" and busy:
                    raise GrblError(
                        f"Порт {port} занят другим приложением или доступ к нему запрещён. "
                        "Закройте родную программу 写字机 и TREMA IDE, проверьте права доступа, "
                        "затем нажмите «Повторить»."
                    ) from exc
                raise GrblError(f"Не удалось открыть порт: {exc}") from exc
            self.connection_key = (
                f"{transport}:{port.strip()}:{channel if transport == 'bluetooth' else baud}"
            )
            self.connection_port = port.strip()
            self.connection_generation += 1
            self._rx.clear()
            self._log.clear()
            self._wco = None
            self._status = None
            self._desynced = False
            self._report_mm_verified = False
            self._settings = {}
            self.calibrated = False
            self._pen_state = "unknown"
            self._abort.clear()
            self._hold_requested.clear()
            self._hold_confirmed = False
            self._paused.clear()
            self._job = {"state": "idle", "total": 0, "acked": 0, "error": None}

    def disconnect(self) -> None:
        if self._running:
            raise GrblError("Сначала остановите задание и дождитесь завершения отправки")
        with self._io, self._write_lock:
            if self._running:
                raise GrblError("Сначала остановите задание и дождитесь завершения отправки")
            if self.device is not None:
                self.device.close()
                self.device = None
            self.connection_key = None
            self.connection_port = None
            self._hold_confirmed = False
            self._pen_state = "unknown"
            self._wco = None
            self._status = None
            self._rx.clear()

    def _write(self, data: bytes, *, job: bool = False) -> None:
        while True:
            with self._write_lock:
                if self.device is None:
                    raise GrblError("Плоттер не подключён")
                if self._abort.is_set():
                    raise GrblError("Остановлено: переподключите плоттер")
                if self._hold_requested.is_set() and data not in (b"?", b"!"):
                    raise GrblError("Запрошена остановка: новые команды заблокированы до переподключения")
                # Status queries are realtime-safe during hold; never enqueue motion on pause.
                if not (job and data != b"?" and self._paused.is_set()):
                    try:
                        if self.device.write(data) != len(data):
                            self._desynced = True
                            raise GrblError("Неполная отправка данных в плоттер; переподключите устройство")
                    except (OSError, serial.SerialException) as exc:
                        self._desynced = True
                        raise GrblError(f"Ошибка передачи: {exc}") from exc
                    with self._state_lock:
                        label = (
                            "Ctrl-X" if data == b"\x18" else data.decode("ascii", errors="replace").strip()
                        )
                        self._log.append(f"> {label}")
                    return
            time.sleep(0.02)

    def _line(self, deadline: float, *, pause_aware: bool = False) -> str:
        while time.monotonic() < deadline or (pause_aware and self._paused.is_set()):
            if pause_aware and self._paused.is_set():
                deadline = time.monotonic() + self.timeout
            if self._abort.is_set() and self._running:
                raise GrblError("Задание остановлено")
            if b"\n" in self._rx:
                data, _, rest = self._rx.partition(b"\n")
                self._rx = bytearray(rest)
                line = data.decode("ascii", errors="replace").strip()
                if line:
                    with self._state_lock:
                        self._log.append(f"< {line}")
                    return line
                continue
            try:
                data = self.device.read(256)
            except (OSError, serial.SerialException) as exc:
                self._desynced = True
                raise GrblError(f"Ошибка чтения: {exc}") from exc
            self._rx.extend(data)
            if len(self._rx) > 65536:
                self._desynced = True
                raise GrblError("Слишком длинный ответ устройства")
        self._desynced = True
        raise GrblError("Плоттер не ответил вовремя; переподключите устройство")

    def _handle(self, line: str) -> str:
        if line.startswith("<") and line.endswith(">"):
            status = parse_status(line, self._wco)
            self._last_status_line = line
            with self._state_lock:
                self._status = status
                self._wco = status["wco"]
                if not status["state"].lower().startswith("hold"):
                    self._hold_confirmed = False
                if status["state"].lower().startswith(("alarm", "sleep", "hold", "door")):
                    self._pen_state = "unknown"
            if self._running:
                self._require_clear_limits(status)
            return "status"
        if line.lower().startswith("grbl "):
            self._pen_state = "unknown"
            self._hold_confirmed = False
            initial_banner = (
                not self._report_mm_verified
                and self._wco is None
                and self._status is None
                and not self._running
            )
            self._report_mm_verified = False
            self._wco = None
            self._status = None
            if initial_banner:
                return "other"
            self._desynced = True
            raise GrblError("Контроллер перезапустился; переподключите плоттер и установите ноль")
        if line.upper().startswith("ALARM"):
            self._pen_state = "unknown"
            self._hold_confirmed = False
            self._wco = None
            self._desynced = True
            raise GrblError(f"Авария плоттера: {line}")
        if line.lower().startswith("error:"):
            self._pen_state = "unknown"
            raise GrblError(f"Ошибка GRBL: {line}")
        if line.lower() == "ok":
            return "ok"
        return "other"

    def _check_ready(self) -> None:
        if self.device is None:
            raise GrblError("Плоттер не подключён")
        if self._desynced:
            raise GrblError("Связь рассинхронизирована: остановите и переподключите плоттер")
        if self._running:
            raise GrblError("Дождитесь завершения задания")

    def _require_report_mm(self) -> None:
        if not self._report_mm_verified:
            raise GrblError("Сначала вручную прочитайте $$ и убедитесь, что $13=0 (отчёт в мм)")

    def _exchange(self, command: str, *, timeout: float | None = None, job: bool = False) -> list[str]:
        if not command.isascii() or any(c in command for c in "\r\n") or len(command) > 100:
            raise GrblError("Недопустимая команда")
        self._write((command + "\n").encode("ascii"), job=job)
        lines = []
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            line = self._line(deadline)
            kind = self._handle(line)
            if kind == "ok":
                return lines
            if kind == "other":
                lines.append(line)

    def send_line(self, line: str) -> list[str]:
        """Send a validated line; unsafe raw modal commands are deliberately not accepted."""
        with self._io:
            self._check_ready()
            self._require_report_mm()
            status = self._status_locked()
            x, y = self._idle_xy(status)
            self._require_clear_limits(status)
            clean = validate_job([line], (x, y), self.bounds, self.pen)
            self._exchange("G21")
            self._exchange("G90")
            return self._exchange(clean[0])

    def terminal(self, command: str) -> list[str]:
        """Diagnostic terminal with a safe allowlist: raw modal changes cannot bypass limits."""
        line = command.strip().upper()
        if not line or not line.isascii() or any(ch in line for ch in "\r\n"):
            raise GrblError("Нужна одна ASCII-команда")
        if line == "?":
            with self._io:
                self._check_ready()
                self._status_locked()
                return [self._last_status_line]
        if line == "$$":
            return [f"${key}={_fmt(value)}" for key, value in sorted(self.read_settings().items())] + ["ok"]
        if line in {"$I", "$G", "$#", "$N"}:
            with self._io:
                self._check_ready()
                return [*self._exchange(line), "ok"]
        raise GrblError("Команда терминала не поддерживается безопасной проверкой границ; она не отправлена")

    def _status_locked(self, timeout: float | None = None) -> dict[str, Any]:
        self._write(b"?", job=self._running)
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            line = self._line(deadline)
            if self._handle(line) == "status":
                assert self._status is not None
                return dict(self._status)

    def status(self) -> dict[str, Any]:
        if self._running or self._desynced:
            return self.snapshot()
        with self._io:
            self._check_ready()
            self._status_locked()
            return self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        with self._state_lock:
            return {
                "connected": self.device is not None,
                "status": self._status,
                "job": dict(self._job),
                "desynced": self._desynced,
                "report_mm_verified": self._report_mm_verified,
                "settings": dict(self._settings),
                "no_limit_switches": self.no_limit_switches,
                "pen_calibrated": self.calibrated,
                "pen_state": self._pen_state,
                "hold_confirmed": self._hold_confirmed,
                "log": list(self._log),
                "pen_z_bounds": {"min": self.pen.z_min, "max": self.pen.z_max},
                "pen_commands": {"up": self.pen.command(True), "down": self.pen.command(False)}
                if self.calibrated
                else None,
            }

    @staticmethod
    def _idle_xy(status: dict[str, Any]) -> tuple[float, float]:
        if status["state"].lower() != "idle":
            raise GrblError(f"Плоттер не в состоянии Idle: {status['state']}")
        wpos = status.get("wpos")
        if not wpos or wpos[0] is None or wpos[1] is None:
            raise GrblError("Рабочая позиция неизвестна: запросите WCO или установите ноль здесь")
        return float(wpos[0]), float(wpos[1])

    def _require_clear_limits(self, status: dict[str, Any], axes: str = "XYZ") -> None:
        # With disconnected switches XY inputs may float; never interpret them as trips
        # if the user explicitly says they are absent or GRBL hard limits are disabled.
        if self.no_limit_switches or self._settings.get(21) == 0:
            axes = axes.replace("X", "").replace("Y", "")
        elif self._settings.get(21) != 1 and any(axis in axes for axis in "XY"):
            raise GrblError("Неизвестно состояние $21; прочитайте настройки контроллера")
        active = "".join(axis for axis in axes if axis in status.get("pins", ""))
        if active:
            raise GrblError(f"Активны входы концевиков {active}; проверьте проводку и состояние до движения")

    def read_settings(self) -> dict[int, float]:
        with self._io:
            self._check_ready()
            settings = parse_settings(self._exchange("$$"))
            self._settings = settings
            self._report_mm_verified = settings.get(13) == 0
            return settings

    def write_setting(self, number: int, value: float) -> None:
        # Bounds cover documented GRBL settings; unknown and non-finite values are rejected.
        ranges: dict[int, tuple[float, float]] = {
            0: (1, 255),
            1: (0, 255),
            2: (0, 7),
            3: (0, 7),
            4: (0, 1),
            5: (0, 1),
            6: (0, 1),
            10: (0, 3),
            11: (0, 1000),
            12: (0, 1000),
            13: (0, 1),
            20: (0, 1),
            21: (0, 1),
            22: (0, 1),
            23: (0, 7),
            24: (0.001, 100000),
            25: (0.001, 100000),
            26: (0, 10000),
            27: (0, 1000),
            30: (0, 100000),
            31: (0, 100000),
            32: (0, 1),
            **{n: (0.001, 100000) for n in (100, 101, 102, 110, 111, 112, 120, 121, 122, 130, 131, 132)},
        }
        integer = {0, 1, 2, 3, 4, 5, 6, 10, 13, 20, 21, 22, 23, 26, 32}
        if (
            number not in ranges
            or not math.isfinite(value)
            or not ranges[number][0] <= value <= ranges[number][1]
            or (number in integer and value != int(value))
        ):
            raise GrblError("Номер настройки или значение вне допустимого диапазона")
        with self._io:
            self._check_ready()
            status = self._status_locked()
            if status["state"].lower() != "idle":
                raise GrblError("Менять настройки можно только в состоянии Idle")
            self._exchange(f"${number}={_fmt(value)}")
            self._settings.pop(number, None)
            if number == 13:
                self._report_mm_verified = False
                self._wco = None
                self._status = None

    def configure(
        self, bounds: Bounds, pen: PenConfig, homing_enabled: bool, no_limit_switches: bool = True
    ) -> None:
        values = (bounds.min_x, bounds.min_y, bounds.max_x, bounds.max_y, bounds.max_feed)
        if (
            not all(math.isfinite(v) for v in values)
            or bounds.min_x >= bounds.max_x
            or bounds.min_y >= bounds.max_y
            or not 0 < bounds.max_feed <= 100000
        ):
            raise GrblError("Неверные границы листа или максимальная скорость")
        bounds.check(0, 0)
        pen.validate()
        with self._io:
            if self._running:
                raise GrblError("Нельзя менять профиль во время задания")
            self.bounds, self.homing_enabled = bounds, homing_enabled
            self.no_limit_switches = no_limit_switches
            # Applying old manual values must never silently bypass the wizard.
            if not self.calibrated:
                self.pen = pen

    def capture_machine_xy(self) -> tuple[float, float]:
        """Read current Idle MPos only; no pen or axis movement is issued."""
        with self._io:
            self._check_ready()
            self._require_report_mm()
            status = self._status_locked()
            if status["state"].lower() != "idle" or status["mpos"] is None:
                raise GrblError("Для отметки угла нужны состояние Idle и машинные координаты")
            return float(status["mpos"][0]), float(status["mpos"][1])

    def capture_report_xy(self) -> tuple[float, float, str, tuple[float, float] | None]:
        """Capture the field selected by $10; WPos requires known XY work offsets."""
        with self._io:
            self._check_ready()
            self._require_report_mm()
            report = self._settings.get(10)
            if report is None or not report.is_integer() or report < 0:
                raise GrblError("Неизвестен $10: прочитайте настройки $$")
            frame = "MPos" if int(report) & 1 else "WPos"
            status = self._status_locked()
            if status["state"].lower() != "idle":
                raise GrblError("Для отметки угла нужно состояние Idle")
            # The selected field must really be present, not reconstructed from a cache.
            if not re.search(rf"(?:<|\|){frame}:", self._last_status_line):
                raise GrblError(f"$10 указывает {frame}, но поле {frame} отсутствует в ответе ?")
            position = status[frame.lower()]
            if position is None or position[0] is None or position[1] is None:
                raise GrblError(f"Нет координат {frame}")
            offset = status.get("wco")
            if frame == "WPos":
                if not offset or offset[0] is None or offset[1] is None:
                    raise GrblError("Для WPos нужно известное смещение WCO X/Y; дождитесь его в статусе")
                xy_offset = (float(offset[0]), float(offset[1]))
            else:
                xy_offset = None
            return float(position[0]), float(position[1]), frame, xy_offset

    def sheet_relative_jog(
        self,
        dx: float,
        dy: float,
        corners: list[tuple[float, float]],
        frame: str | None,
        offset: tuple[float, float] | None,
    ) -> None:
        """A single relative XY move. Uncalibrated data or ambiguous frames fail closed."""
        if (dx == 0) == (dy == 0) or max(abs(dx), abs(dy)) not in (0.1, 1, 10):
            raise GrblError("Выберите направление и шаг 0.1, 1 или 10 мм")
        with self._io:
            self._check_ready()
            self._require_report_mm()
            if not self.calibrated:
                raise GrblError("Перед перемещением пройдите калибровку пера Z0/Z5")
            if any(self._settings.get(n) != 300 for n in (130, 131, 132)):
                raise GrblError("Для движения нужно подтвердить в $$ значения $130, $131, $132 = 300")
            if any(
                self._settings.get(n, 0) < required for n, required in ((110, 1000), (111, 1000), (112, 8000))
            ):
                raise GrblError("Для движения нужны $110/$111 ≥ 1000 и $112 ≥ 8000 в $$")

            def target() -> None:
                x, y, current_frame, current_offset = self.capture_report_xy()
                if corners and (current_frame != frame or current_offset != offset):
                    raise GrblError("Система координат или WCO изменились: начните калибровку заново")
                if current_frame == "WPos":
                    assert current_offset is not None
                    machine_x, machine_y = x + current_offset[0], y + current_offset[1]
                else:
                    machine_x, machine_y = x, y
                if not (
                    1 <= machine_x <= 299
                    and 1 <= machine_y <= 299
                    and 1 <= machine_x + dx <= 299
                    and 1 <= machine_y + dy <= 299
                ):
                    raise GrblError(
                        "Текущая или целевая машинная позиция вне [1, 299] мм (отступ от краёв 1 мм)"
                    )
                self._require_clear_limits(self._status or {}, "XYZ")

            target()
            self.set_pen(True)  # awaits Idle: ok is only an acknowledgement
            target()  # position and frame can have changed while lifting
            self._exchange("G91")
            try:
                self._exchange(f"G1 X{_fmt(dx)} Y{_fmt(dy)} F1000")
            except GrblError:
                if not self._desynced and not self._abort.is_set():
                    try:
                        self._exchange("G90")
                    except GrblError:
                        self._desynced = True
                raise
            try:
                self._exchange("G90")
                self._wait_idle(job=False)
            except GrblError:
                self._desynced = True
                raise

    def zero_here(self) -> None:
        with self._io:
            self._check_ready()
            self._require_report_mm()
            status = self._status_locked()
            if status["state"].lower() != "idle" or status["mpos"] is None:
                raise GrblError("Для установки нуля нужны Idle и машинные координаты MPos")
            self._exchange("G21")
            self._exchange("G92 X0 Y0")
            mpos = status["mpos"]
            z = self._wco[2] if self._wco else None
            self._wco = (mpos[0], mpos[1], z)
            self._status = None

    def jog(self, dx: float, dy: float, feed: float) -> None:
        if not all(math.isfinite(v) for v in (dx, dy, feed)) or not 0 < feed <= self.bounds.max_feed:
            raise GrblError("Неверная скорость или шаг перемещения")
        with self._io:
            self._check_ready()
            self._require_report_mm()
            status = self._status_locked()
            x, y = self._idle_xy(status)
            self._require_clear_limits(status, "XY")
            target_x, target_y = x + dx, y + dy
            self.bounds.check(target_x, target_y)
            self._exchange("G21")
            self._exchange("G90")
            self._exchange(f"G1 X{_fmt(target_x)} Y{_fmt(target_y)} F{_fmt(feed)}")

    def return_to_zero(self) -> None:
        with self._io:
            self._check_ready()
            self._require_report_mm()
            status = self._status_locked()
            self._idle_xy(status)
            self._require_clear_limits(status, "XY")
            self.bounds.check(0, 0)
            self._exchange("G21")
            self._exchange("G90")
            self._exchange("G0 X0 Y0")

    def set_pen(self, up: bool) -> None:
        with self._io:
            self._check_ready()
            if not self.calibrated:
                raise GrblError("Сначала пройдите мастер калибровки пера")
            command = self.pen.command(up)
            self._require_report_mm()
            status = self._status_locked()
            self._idle_xy(status)
            if self.pen.mode == "z" or command.startswith("G"):
                self._require_clear_limits(status, "Z")
                if not status.get("wpos") or status["wpos"][2] is None:
                    raise GrblError("Для движения пера по Z нужны рабочие координаты Z и WCO")
                if not self.pen.z_min <= status["wpos"][2] <= self.pen.z_max:
                    raise GrblError("Текущая позиция Z вне границ профиля")
            self._exchange("G21")
            self._exchange("G90")
            self._pen_state = "unknown"
            self._exchange(command)
            self._wait_idle(job=False)
            self._pen_state = "up" if up else "down"

    def try_pen_candidate(self, command: str) -> list[str]:
        if command not in PEN_CANDIDATES:
            raise GrblError("Неизвестный кандидат калибровки")
        with self._io:
            self._check_ready()
            self._require_report_mm()
            status = self._status_locked()
            if status["state"].lower() != "idle":
                raise GrblError("Калибровка доступна только в состоянии Idle")
            if command.startswith("G"):
                wpos = status.get("wpos")
                if not wpos or wpos[2] is None:
                    raise GrblError("Для проверки оси Z нужны достоверные рабочие координаты Z и WCO")
                if not self.pen.z_min <= wpos[2] <= self.pen.z_max:
                    raise GrblError("Текущая позиция Z вне границ профиля")
                self._require_clear_limits(status, "Z")
                match = re.search(r"Z(-?\d+)", command)
                assert match is not None
                target = float(match[1])
                if not self.pen.z_min <= target <= self.pen.z_max:
                    raise GrblError("Кандидат Z выходит за границы профиля")
                self._exchange("G21")
                self._exchange("G90")
            self._pen_state = "unknown"
            result = self._exchange(command)
            self._wait_idle(job=False)
            return result

    def install_calibration(
        self, up: str, down: str, *, z_min: float | None = None, z_max: float | None = None
    ) -> None:
        with self._io:
            self._check_ready()
            calibrated = PenConfig(
                mode="custom",
                custom_up=up,
                custom_down=down,
                z_min=self.pen.z_min if z_min is None else z_min,
                z_max=self.pen.z_max if z_max is None else z_max,
            )
            calibrated.validate()
            self.pen = calibrated
            self.calibrated = True

    def clear_calibration(self) -> None:
        with self._io:
            self._check_ready()
            self.calibrated = False
            self._pen_state = "unknown"
            self.pen = PenConfig(z_min=self.pen.z_min, z_max=self.pen.z_max)

    def home(self) -> None:
        if not self.homing_enabled:
            raise GrblError("Homing отключён в профиле; сначала включите его вручную")
        with self._io:
            self._check_ready()
            self._require_report_mm()
            status = self._status_locked()
            state = status["state"].lower()
            self._require_clear_limits(status)
            if state not in {"idle", "alarm"}:
                raise GrblError("Homing доступен только при остановленном станке")
            self._exchange("$H", timeout=120)
            self._wco = None
            self._status = None

    def stream(self, lines: list[str]) -> None:
        """Start an asynchronous job; inspect snapshot() for acknowledgements and outcome."""
        self.start_stream(lines)

    def start_stream(self, lines: list[str]) -> None:
        with self._io:
            self._check_ready()
            self._require_report_mm()
            status = self._status_locked()
            start = self._idle_xy(status)
            self._require_clear_limits(status)
            if (
                self.pen.mode == "custom"
                and any(c.startswith("G") for c in (self.pen.custom_up, self.pen.custom_down))
                and (not status.get("wpos") or status["wpos"][2] is None)
            ):
                raise GrblError("Для движения пера по Z нужны рабочие координаты Z и WCO")
            if (
                self.pen.mode == "custom"
                and any(c.startswith("G") for c in (self.pen.custom_up, self.pen.custom_down))
                and not self.pen.z_min <= status["wpos"][2] <= self.pen.z_max
            ):
                raise GrblError("Текущая позиция Z вне границ профиля")
            if not self.calibrated or self.pen.mode == "disabled":
                raise GrblError("Перед заданием пройдите мастер калибровки пера")
            clean = validate_job(lines, start, self.bounds, self.pen)
            self._paused.clear()
            with self._state_lock:
                self._running = True
                self._job = {"state": "running", "total": len(clean), "acked": 0, "error": None}
            threading.Thread(
                target=self._stream_worker, args=(clean,), daemon=True, name="grbl-stream"
            ).start()

    def _stream_worker(self, lines: list[str]) -> None:
        try:
            with self._io:
                self._exchange("G21", job=True)
                self._exchange("G90", job=True)
                pending: deque[int] = deque()
                index = 0
                last_poll = time.monotonic()
                while index < len(lines) or pending:
                    if self._abort.is_set():
                        raise GrblError("Задание остановлено")
                    while not self._paused.is_set() and index < len(lines) and len(pending) < 4:
                        payload = (lines[index] + "\n").encode("ascii")
                        if pending and sum(pending) + len(payload) > 120:
                            break
                        self._write(payload, job=True)
                        pending.append(len(payload))
                        index += 1
                    if self._paused.is_set() and not pending:
                        time.sleep(0.05)
                        continue
                    if time.monotonic() - last_poll > 0.5:
                        self._write(b"?", job=True)
                        last_poll = time.monotonic()
                    line = self._line(time.monotonic() + self.timeout, pause_aware=True)
                    kind = self._handle(line)
                    if kind == "ok":
                        if not pending:
                            self._desynced = True
                            raise GrblError("Неожиданный ответ ok; соединение рассинхронизировано")
                        pending.popleft()
                        with self._state_lock:
                            self._job["acked"] += 1
                self._wait_idle(job=True)
                self._exchange(self.pen.command(True), job=True)
                self._wait_idle(job=True)
                self.bounds.check(0, 0)
                self._exchange("G0 X0 Y0", job=True)
                self._wait_idle(job=True)
                with self._state_lock:
                    self._job["state"] = "completed"
        except Exception as exc:  # noqa: BLE001 - any worker failure must stop queued motion
            stopped = self._abort.is_set()
            # A buffer can already contain motion when an error arrives. Stop it, never return home.
            with self._write_lock:
                if not self._abort.is_set() and self.device is not None:
                    self._abort.set()
                    with contextlib.suppress(OSError, serial.SerialException):
                        self.device.write(b"\x18")
            self._desynced = True
            self._pen_state = "unknown"
            self._wco = None
            self._status = None
            with self._state_lock:
                self._job["state"] = "stopped" if stopped else "error"
                self._job["error"] = str(exc)
        finally:
            with self._state_lock:
                self._running = False
            self._paused.clear()

    def _wait_idle(self, *, job: bool) -> None:
        # ok acknowledges buffering, not completion. Do not return to zero until motion finishes.
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            status = self._status_locked()
            if self._paused.is_set():
                deadline = time.monotonic() + 600
                time.sleep(0.1)
                continue
            if status["state"].lower() == "idle":
                self._idle_xy(status)
                return
            if status["state"].lower().startswith(("alarm", "door", "hold", "sleep")):
                raise GrblError(f"Плоттер остановлен: {status['state']}")
            time.sleep(0.1)
        raise GrblError("Истекло время ожидания завершения движения")

    def request_hold(self) -> None:
        """Send feed hold and confirm an actual Hold report; do not resume or reset."""
        deadline = time.monotonic() + 3.0
        with self._write_lock:
            if self.device is None:
                raise GrblError("Плоттер не подключён")
            self._hold_requested.set()
            self._hold_confirmed = False
            self._pen_state = "unknown"
            try:
                if self.device.write(b"!") != 1:
                    self._desynced = True
                    raise GrblError("Не удалось полностью отправить запрос удержания")
            except (OSError, serial.SerialException) as exc:
                self._desynced = True
                raise GrblError(f"Не удалось отправить запрос удержания: {exc}") from exc
            with self._state_lock:
                self._log.append("> !")
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not self._io.acquire(timeout=remaining):
            raise GrblError("Удержание запрошено, но состояние Hold не подтверждено за 3 секунды")
        try:
            while time.monotonic() < deadline:
                remaining = deadline - time.monotonic()
                status = self._status_locked(timeout=remaining)
                state = status["state"].lower()
                if state.startswith("hold"):
                    self._hold_confirmed = True
                    return
                if state.startswith(("alarm", "sleep", "door")):
                    raise GrblError(f"Плоттер сообщает {status['state']}, а не Hold")
                time.sleep(min(0.1, max(0, deadline - time.monotonic())))
            raise GrblError("Удержание запрошено, но состояние Hold не подтверждено за 3 секунды")
        finally:
            self._io.release()

    def pause(self) -> None:
        if not self._running or self._abort.is_set():
            raise GrblError("Нет выполняемого задания")
        self._paused.set()
        self._write(b"!")
        with self._state_lock:
            self._job["state"] = "paused"

    def resume(self) -> None:
        if not self._running or not self._paused.is_set() or self._abort.is_set():
            raise GrblError("Задание не на паузе")
        self._write(b"~")
        self._paused.clear()
        with self._state_lock:
            self._job["state"] = "running"

    def stop(self) -> None:
        with self._write_lock:
            if self.device is None:
                raise GrblError("Плоттер не подключён")
            self._abort.set()
            self._desynced = True
            self._pen_state = "unknown"
            self._wco = None
            self._status = None
            try:
                if self.device.write(b"\x18") != 1:
                    raise GrblError("Не удалось полностью отправить остановку")
            except (OSError, serial.SerialException) as exc:
                raise GrblError(f"Не удалось отправить остановку: {exc}") from exc
        with self._state_lock:
            if not self._running:
                self._job["state"] = "stopped"
