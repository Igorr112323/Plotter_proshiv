# Подключение реального XY-плоттера A4 (интеграция драйвера)

Документ описывает, как после получения физического плоттера (планшетный декартов XY A4 `210×297 мм`, NEMA 17, верхняя металлическая клипса, USB Serial и/или Bluetooth) подключить его к InkFlow Studio **без изменения остального приложения**.

> **Статус на Этапе 1:** аппаратный протокол ещё неизвестен. Приложение на 100 % работает автономно. Полная реализация `PlotterDriver` ABC, `VirtualSimulatorDriver` и каркасов аппаратных драйверов планируется на **Этапе 7**; этот документ фиксирует контракт заранее, чтобы слой ядра и UI проектировались без привязки к конкретной прошивке.

---

## 1. Принцип изоляции (`PlotterDriver` ABC)

Ядро документа оперирует исключительно **траекториями в мм** (`Stroke` = список точек `(x_mm, y_mm)` с началом в левом верхнем углу листа). Ни редактор, ни движок почерка не знают о G-code, COM-портах или Bluetooth.

Единая точка интеграции — абстрактный класс `backend/app/plotter/base.py`:

```python
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from typing import Literal

PointMm = tuple[float, float]  # (x_mm, y_mm), top-left origin


@dataclass(frozen=True)
class Calibration:
    bed_width_mm: float = 210.0
    bed_height_mm: float = 297.0
    origin_x_mm: float = 0.0
    origin_y_mm: float = 0.0
    invert_x: bool = False
    invert_y: bool = True       # лист: Y вниз -> станок: Y вверх
    scale_x: float = 1.0        # компенсация шагов/reвольвера ремня
    scale_y: float = 1.0
    pen_up_command: str = "M3 S0"
    pen_down_command: str = "M3 S40"
    z_delay_ms: int = 120
    draw_feed_mm_min: float = 2400.0
    travel_feed_mm_min: float = 6000.0


@dataclass(frozen=True)
class PlotterProgress:
    command_index: int          # для возобновления после обрыва связи
    total_commands: int
    pen_state: Literal["up", "down"]
    position_mm: PointMm        # обратно в систему листа для маркера на холсте
    elapsed_s: float
    estimated_total_s: float


class PlotterError(RuntimeError): ...


class PlotterDriver(ABC):
    driver_id: str
    display_name: str

    @abstractmethod
    async def list_ports(self) -> list[str]: ...

    @abstractmethod
    async def connect(self, port: str | None, calibration: Calibration) -> None: ...

    @abstractmethod
    async def disconnect(self) -> None: ...

    @abstractmethod
    async def home(self) -> None: ...

    @abstractmethod
    async def set_pen(self, down: bool) -> None: ...

    @abstractmethod
    async def jog(self, dx_mm: float, dy_mm: float, feed_mm_min: float | None = None) -> None: ...

    @abstractmethod
    async def frame_test(self, bbox_mm: tuple[float, float, float, float]) -> None: ...

    @abstractmethod
    async def run_strokes(
        self,
        strokes: Sequence[Sequence[PointMm]],
        *,
        start_index: int = 0,
        on_progress: Callable[[PlotterProgress], None] | None = None,
    ) -> AsyncIterator[PlotterProgress]: ...

    @abstractmethod
    async def pause(self) -> None: ...

    @abstractmethod
    async def resume(self) -> None: ...

    @abstractmethod
    async def stop(self) -> int:
        """Аварийная/штатная остановка: поднять перо и вернуть command_index."""
        ...
```

### Реестр драйверов

`backend/app/plotter/registry.py` возвращает экземпляр по `driver_id`:

| ID в UI | Класс | Назначение |
|---|---|---|
| `simulator` | `VirtualSimulatorDriver` | Полностью рабочий без железа: учёт ускорений NEMA 17 (трапецеидальный профиль), Z-задержки, ускорение `1× / 5× / 20×`, пауза/продолжить/стоп, события прогресса через WebSocket/SSE |
| `grbl` | `GrblSerialDriver` | GRBL 0.9 / 1.1 по USB COM (`pyserial-asyncio`), посимвольный буфер RX (128 байт) или построчный `ok`, `$H`, `$X`, soft-reset `Ctrl-X` |
| `bluetooth` | `BluetoothSerialDriver` | BT SPP как виртуальный COM в Windows (тот же поток команд) и/или BLE GATT UART (`bleak`) |
| `custom` | `CustomProtocolDriver` | Проприетарный бинарный/текстовый протокол китайского контроллера |

---

## 2. Преобразование координат листа → машинных координат

Выполняется внутри базового миксина `CoordinateMapper` (единый для всех драйверов):

```
x_m = origin_x_mm + (bed_width_mm  - x_mm if invert_x else x_mm) * scale_x
y_m = origin_y_mm + (bed_height_mm - y_mm if invert_y else y_mm) * scale_y
```

**Проверка перед первым письмом:**
1. Положите обычный лист A4 под клипсу, зажмите верхний край.
2. Задайте `clip_top_mm` по фактической высоте клипсы (обычно `15–25 мм`) — холст сразу подсветит опасную зону оранжевым.
3. Нажмите **«Обвести границы листа» (Frame Test)** с поднятым пером, затем с опущенным на черновике.
4. Если движение вправо уходит влево — включите `invert_x`; если вниз уходит вверх — измените `invert_y`.
5. Измерьте линейкой фактический прямоугольник `200×200 мм`: если получили `199.2 мм`, `scale = 200.0 / 199.2 ≈ 1.004016`.

---

## 3. Пошаговый план после получения плоттера

### Шаг A. Идентификация интерфейса (15–30 минут)
1. **USB:** подключите кабель, откройте *Диспетчер устройств Windows* → *Порты (COM и LPT)*:
   - Появился `USB-SERIAL CH340 (COMx)` / `USB Serial Device (COMx)` → это последовательный протокол (почти всегда `115200 8N1`, реже `9600`/`57600`).
   - Запишите `VID:PID` из свойств устройства → *ИД оборудования*.
2. **Bluetooth:** выполните сопряжение в Windows (*Устройства Bluetooth*):
   - если Windows создала *Исходящий COM-порт SPP* — используем `GrblSerialDriver`/`CustomProtocolDriver` поверх этого COM;
   - если устройство BLE-only — снимаем список GATT-сервисов/характеристик (`bleak` / `nRF Connect` на телефоне) и ищем Nordic UART (`6E400001-B5A3-F393-E0A9-E50E24DCCA9E`) или аналог.
3. **Первое рукопожатие:** откройте COM в мониторе порта (`115200`, `CR+LF`) и отправьте `?`, `$$`, `M114`, `G0 X0`:
   - ответ `Grbl 1.1h ['$' for help]` → это **GRBL**, ничего реверсить не нужно;
   - ответ `ok` / `M105` / `Marlin` → адаптируем `GrblSerialDriver` (Z вместо M3 S: `G0 Z5` / `G1 Z0`);
   - молчание или бинарные пакеты → переходим к шагу B.

### Шаг B. Снятие проприетарного протокола (если не GRBL)
1. Если есть родная утилита производителя:
   - поставьте **USBPcap + Wireshark** (для USB CDC) или **Serial Port Monitor / Free Serial Analyzer** (для COM/BT SPP);
   - запишите короткие эталонные сеансы: *подключение*, *перо вниз*, *перо вверх*, *движение +10 мм по X*, *движение +10 мм по Y*, *линия 20 мм*, *стоп*.
2. Сравните дампы: обычно сразу видны кадры вида `[HEADER][CMD][X_int32][Y_int32][PEN][CRC16]`.
3. Проверьте масштаб: часто координаты передаются в `0.01 мм` (`int32`, 100 ед/мм) или шагах (`80 шагов/мм` для GT2 + 16 микрошагов NEMA 17).

### Шаг C. Реализация в одном модуле
1. Откройте `backend/app/plotter/custom_protocol.py` (или `grbl_serial.py`).
2. Заполните только транспорт и кодирование команд:
   - `_handshake()` — стартовый пакет / проверка версии прошивки;
   - `_encode_pen(down: bool) -> bytes`;
   - `_encode_move(x_m: float, y_m: float, feed: float, pen_down: bool) -> bytes`;
   - `_await_ack()` — ожидание подтверждения контроллера перед следующим кадром (чтобы не переполнить буфер).
3. Зарегистрируйте VID:PID / имя сервиса в `list_ports()`, чтобы плоттер находился автоматически.
4. Прогоните `pytest tests/plotter/` (unit-тесты кодирования кадров на записанных дампах) и Frame Test на реальном столе.

**Важно:** никакие файлы в `frontend/`, `pdf_analyzer/`, `handwriting/` или `registry/` при этом менять не требуется — UI уже общается с драйвером через `PlotterDriver`.

---

## 4. Защита механики и восстановление после сбоя

- **Клипса:** перед отправкой задания оптимизатор проверяет пересечение всех штрихов с `clip_top_mm` и боковыми полями; при пересечении показывается предупреждение с подсветкой проблемных блоков.
- **Лимиты:** программные пределы `0..bed_width_mm`, `0..bed_height_mm` проверяются до открытия порта.
- **Обрыв связи / Стоп:** драйвер сохраняет `last_ack_command_index` в `session/job_state.json`; после переподключения можно поднять перо, сделать Home (или задать текущую позицию вручную) и продолжить с сохранённой команды.
- **Консоль команд:** по умолчанию скрыта; раскрывается для диагностики RX/TX (hex/ASCII, таймстампы) и экспортируется в `.log`.
