<div align="center">
  <img src="packaging/icon.png" width="96" height="96" alt="InkFlow Studio" />
  <h1>InkFlow Studio</h1>
  <p><b>Студия подготовки и генерации уникального рукописного почерка для перьевого XY-плоттера A4</b></p>
  <p>Windows 10/11 · Python 3.11 + FastAPI + OpenCV + PyMuPDF · pywebview (Edge WebView2) · React + TypeScript</p>
</div>

---

**InkFlow Studio** превращает заполненные вручную сканы/фото (или пустые PDF-бланки) в живые однолинейные векторные траектории для плоттера: вычитает печатный шаблон, распознаёт строки `_____` и ячейки таблиц, сохраняет рукописные выносные линии как вектор, прижимает текст к нижней строчке и синтезирует **уникальный почерк без повторов** по локальной SQLite-базе.

Интерфейс полностью на русском языке в стиле **Apple Minimalism (macOS Sequoia)**: светлая и тёмная темы, полупрозрачное стекло, сегментные переключатели, тонкие слайдеры и `tabular-nums` для всех миллиметров и процентов.

> **Плоттер ещё в пути?** Приложение полностью автономно. Управление железом изолировано за `PlotterDriver` ABC (`VirtualSimulatorDriver`, `GrblSerialDriver`, `BluetoothSerialDriver`, `CustomProtocolDriver`). См. [`docs/PLOTTER_INTEGRATION.md`](docs/PLOTTER_INTEGRATION.md).

---

## Что уже работает (Этап 1 — каркас)

- **Десктопная оболочка:** `backend/main.py` поднимает FastAPI/Uvicorn в фоновом потоке на случайном свободном порту `127.0.0.1` и открывает окно `pywebview` (в Windows используется встроенный Edge WebView2 — без второго Chromium и без Node.js в `.exe`).
- **Экран «Импорт»:**
  - две Drag-and-Drop карточки (`Заполненный PDF`, `Пустой шаблон PDF`) с валидацией `%PDF-`, лимитом размера, структурным осмотром через PyMuPDF (формат в мм, число страниц, строки `___`, векторные группы, определение чистого растрового скана) и PNG-превью страниц;
  - автоматический выбор режима: `filled − blank`, один заполненный PDF (HSV/Lab fallback) или «Чистый бланк»;
  - **«Загрузить демо-пример»** — генерирует пару A4 PDF по структуре из ТЗ: шаг строк `5.68 мм`, синяя рама косилки (ловушка для цветовой сегментации), таблица «Регулировки» `x=32.1..115.0..199.5 мм`, `y=221.6..273.3 мм`, и растровый `filled.pdf` ~324 DPI с синими чернилами `RGB(78,100,175)/(37,63,149)`;
  - **«Открыть проект»** (`.inkflow`) и сохранение проекта (`Ctrl+S`) — ZIP с `manifest.json`, настройками и PDF, поддержка русских имён файлов (RFC 5987).
- **Экран «Редактор»:**
  - лист A4/A5/B5/свой формат в **реальных миллиметрах** (`viewBox` в мм, начало координат — левый верхний угол);
  - левый сайдбар `220 px` (миниатюры страниц, документы, 6 слоёв с видимостью и прозрачностью);
  - правый Инспектор `296 px`: поля, **зона металлической клипсы** (по умолчанию `20 мм`) с живой штриховкой и предупреждением о выходе за безопасную зону, **Baseline Gravity** (`Прижать к строчке`, `Отступ от нижней линии` `-0.5..+2.0 мм`, по умолчанию `+0.15 мм`, `Живой дрейф строки` `±0..0.4 мм`, автоподбор высоты) с мини-превью посадки в реальном времени, пресеты чернил;
  - инструмент **выносной линии-стрелки** с регулируемой «живостью руки» в мм, слой траекторий `Pen Up` (пунктир + маркеры старта/финиша);
  - плавный зум (`Ctrl + колесо`), панорамирование (колесо / инструмент «Рука» / средняя кнопка), шторка **«До / После»** и просмотр оригинала удержанием `Space`/`Tab`;
  - `Undo / Redo` со склейкой непрерывного перетаскивания слайдеров в один шаг истории.
- **Экраны «Почерки» и «Плоттер»:** рабочая загрузка фото для будущего `PhotoStyleMatcher`, переключение драйверов с честным статусом «Готово к подключению драйвера плоттера», расчёт длины пути `Pen Down / Pen Up` в мм и проверка связи с локальным ядром (задержка в мс).
- **Экспорт:** однолинейный `SVG` в физических `mm` (`width="210mm" height="297mm"`), с контуром безопасной зоны или без, плюс `.inkflow`.
- **CI/CD:** `.github/workflows/build-windows.yml` — линт и unit-тесты на Ubuntu → сборка `.exe` на `windows-latest` (PyInstaller onefile + onedir, smoke-тест собранного `.exe`, portable `.zip`, опциональный Inno Setup) → Artifacts и Release при теге `v*`.

---

## Быстрый старт (разработка)

### Требования
- **Python 3.11+**
- **Node.js 20 / 22+** и npm
- Для запуска нативного окна на Windows — Edge WebView2 Runtime (предустановлен в Windows 10/11).

### Вариант A. Два терминала (горячая перезагрузка UI)

```bash
# Терминал 1 — локальное ядро FastAPI на :8765
./scripts/dev_backend.sh          # Windows PowerShell: .\scripts\dev_backend.ps1

# Терминал 2 — Vite dev-сервер на :5173 (проксирует /api -> 127.0.0.1:8765)
./scripts/dev_frontend.sh         # Windows PowerShell: .\scripts\dev_frontend.ps1
```

Откройте `http://localhost:5173`.

### Вариант B. Одно настольное окно `pywebview`

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # Windows: .venv\Scripts\pip install -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..
python -m backend.main                          # старт сервера в потоке + окно pywebview
```

Полезные флаги:
- `python -m backend.main --server --port 8765` — только backend + уже собранный SPA;
- `INKFLOW_DEV_URL=http://localhost:5173 python -m backend.main` — окно `pywebview` поверх Vite dev-сервера;
- `python -m backend.main --smoke` — поднять сервер, проверить `/api/health` и отдачу `index.html`, выйти.

---

## Сборка Windows `.exe`

### Локально (PowerShell на Windows)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
# С инсталлятором (требуется Inno Setup 6):
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Installer
```

Результат в `dist/`:
- `InkFlowStudio.exe` — одиночный portable `.exe`;
- `InkFlowStudio-portable-win-x64.zip` — папка с быстрым холодным стартом (без распаковки во временный каталог при каждом запуске);
- `InkFlowStudio-Setup.exe` — инсталлятор (с флагом `-Installer`).

> **Почему `.exe` компактный:** в `requirements.txt` зафиксирован `PyMuPDF < 2` (ветка 2.x принудительно тянет `onnxruntime` и layout-пакеты), `opencv-python-headless`, а в `InkFlowStudio.spec` исключены `torch`, `transformers`, `onnxruntime`, `matplotlib` и Qt/GTK-бэкенды. Локальные ONNX/TrOCR-модели для HTR будут подключаться опциональным плагином на Этапе 4.

### Через GitHub Actions
Workflow `.github/workflows/build-windows.yml` запускается на пуш в `main` / `arena/**` и вручную (`workflow_dispatch`). Готовые файлы лежат в **Actions → артефакт `InkFlowStudio-Windows-x64`**. При пуше тега `v*` (например, `git tag v0.1.0 && git push origin v0.1.0`) автоматически создаётся GitHub Release.

---

## Проверка качества

```bash
# Backend: линтер + 19 pytest-тестов
ruff check backend tests
pytest

# Frontend: типы, ESLint, Vitest (11 тестов), production build
cd frontend
npm run lint
npm test
npm run build
```

---

## Горячие клавиши

| Сочетание | Действие |
|---|---|
| `Ctrl + S` / `Cmd + S` | Сохранить проект `.inkflow` |
| `Ctrl + Z` / `Ctrl + Shift + Z` (или `Ctrl + Y`) | Отменить / повторить |
| `V` / `A` / `H` | Выделение / Выносная стрелка / Панорамирование |
| `Space` или `Tab` (удерживать) | Показать исходный заполненный PDF |
| `Ctrl + колесо мыши` | Плавный зум холста |
| `Ctrl + 0` / `Ctrl + +/-` | Вписать лист / масштаб |
| `Esc` | Закрыть диалог / сбросить инструмент и шторку |

---

## Дорожная карта (поэтапная разработка)

- [x] **Этап 1** — Структура репозитория, `pywebview` + FastAPI health-check, React/Tailwind/Zustand Apple UI, импорт/осмотр PDF, демо-фикстуры, холст в мм, `.inkflow`, SVG-экспорт, `build_windows.ps1` + GitHub Actions.
- [ ] **Этап 2** — Автовыравнивание (быстрая проверка `0,0` → ORB/ECC гомография), вычитание `filled − blank` (тест на синей раме косилки), детектор строк из 3 источников (`___`, векторы, OpenCV морфология + Hough), детектор таблиц, классификация в `lined_text / table_text / short_label / callout_drawing`, centerline-векторизация.
- [ ] **Этап 3** — Однолинейный кириллический/латинский движок (3–5 аллографов, `entry/exit_anchor` лигатуры, контекстный jitter + низкочастотный шум руки), `HandwritingProfile` (25+ параметров), SQLite Anti-Collision (Farthest-Point / Poisson-disk + allograph Hamming).
- [ ] **Этап 4** — Baseline Gravity (квантиль 70–85 % нижних экстремумов без искажения от `р, у, д, з, ц, щ, ф`, автоподбор под `5.68 мм`), провайдеры `VisionApiProvider` / `ManualEditProvider` / `DirectVectorizeProvider` + хук ONNX.
- [ ] **Этап 5** — Полноценный инлайн-редактор блоков на холсте: автоперенос по `x0..x1`, автоужатие, перетаскивание, ластик/маска выносок, виртуальная сетка строк в таблицах, стрелки `↑/↓` по `0.1 мм`.
- [ ] **Этап 6** — Библиотека «Мои почерки» (поиск/теги/экспорт БД), «Студия букв», `PhotoStyleMatcher` (препроцессинг фото → Топ-3 из БД с визуальным сравнением → fallback клонирование).
- [ ] **Этап 7** — RDP + оптимизатор маршрута (Nearest Neighbor / 2-opt), `VirtualSimulatorDriver` (`1×/5×/20×`), каркасы GRBL/BT/Custom, Jog/Home/Frame Test, экспорт `G-code / SVG / HPGL / PDF`.
- [ ] **Этап 8** — Финальная полировка UI/производительности, проверка Windows-релиза и артефактов.

Подробнее: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/PLOTTER_INTEGRATION.md`](docs/PLOTTER_INTEGRATION.md) · [`samples/README.md`](samples/README.md).
