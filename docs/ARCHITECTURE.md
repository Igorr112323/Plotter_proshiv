# Архитектура InkFlow Studio

**InkFlow Studio** — настольная студия подготовки, редактирования и генерации уникального рукописного почерка для перьевого XY-плоттера формата A4. Интерфейс полностью на русском языке, визуальный стиль — Apple Minimalism (macOS Sequoia).

## 1. Общая схема процессов

В packaged-сборке (`.exe`) работает **один процесс** без Node.js-рантайма:

```
┌─────────────────────────────────────────────────────────────┐
│  PyInstaller bundle (InkFlowStudio.exe)                     │
│                                                             │
│  Main thread (UI)          Background thread (daemon)       │
│  ┌────────────────────┐    ┌─────────────────────────────┐  │
│  │ pywebview          │    │ FastAPI + Uvicorn           │  │
│  │ Edge WebView2      │───▶│ 127.0.0.1:<random free port>│  │
│  │ React SPA (dist)   │HTTP│ /api/* + SPA static files   │  │
│  └────────────────────┘    └──────────────┬──────────────┘  │
│                                           │                 │
│                             PyMuPDF · OpenCV · NumPy/SciPy  │
│                             scikit-image · Shapely · SQLite │
└─────────────────────────────────────────────────────────────┘
```

- `backend/main.py` находит свободный порт на `127.0.0.1` (`find_free_port`), поднимает `EmbeddedServer` (`_ThreadSafeServer` без установки signal handlers вне главного потока; на Windows — `WindowsSelectorEventLoopPolicy`), ждёт готовности и открывает окно `pywebview` `1440×900`.
- В режиме разработки Vite (`:5173`) проксирует `/api/*` на backend (`:8765`) — браузер всегда обращается по относительным URL `/api/...`, без жёстко зашитого `localhost`.
- Импорт `webview` выполняется лениво внутри `run_desktop()`, поэтому headless-режим `--server` и `pytest` работают на Linux CI без GTK/Qt.

## 2. Система координат и единицы измерения

**Жёсткое правило:** все внутренние координаты листа, строк, ячеек, глифов после масштабирования и штрихов хранятся в **миллиметрах (`float`, мм)**:

- начало `(0, 0)` — **левый верхний угол** листа;
- `+X` — вправо, `+Y` — вниз;
- лист A4 — `210.0 × 297.0 мм`;
- конвертация PDF points (`1 pt = 25.4 / 72 мм`) выполняется только в `backend/app/core/config.py` (`pt_to_mm`, `mm_to_pt`);
- конвертация в машинные координаты плоттера (инверсия Y, `Origin(X, Y)`, компенсация шагов `scale_x/scale_y`) выполняется **только** внутри драйвера / экспортёра;
- на фронтенде `CSS_PX_PER_MM = 96 / 25.4`, масштаб `zoom` применяется только при отображении (`mmToPx` / `pxToMm`); SVG-слои используют `viewBox="0 0 210 297"` непосредственно в мм.

## 3. Структура модулей

| Путь | Назначение | Этап |
|---|---|---|
| `backend/main.py` | Точка входа: `pywebview` / `--server` / `--smoke` | 1 |
| `backend/app/core/config.py` | Пути (`AppData` / `_MEIPASS`), мм↔pt, `safe_disk_name`, RFC 5987 `Content-Disposition` | 1 |
| `backend/app/core/server.py` | Свободный порт + поток Uvicorn | 1 |
| `backend/app/core/settings_store.py` | Потокобезопасные атомарные настройки `settings.json` | 1 |
| `backend/app/api/routes/documents.py` | Загрузка PDF, превью страниц, загрузка демо-пары | 1 |
| `backend/app/services/document_store.py` | Реестр `blank`/`filled`, структурный осмотр PyMuPDF (`___`, растр, векторы) | 1 |
| `backend/app/services/demo_generator.py` | Синтетический A4 бланк (шаг 5.68 мм, синяя рама косилки, таблица) + растр 324 DPI | 1 |
| `backend/app/api/routes/project.py` | Чтение/запись проекта `.inkflow` (ZIP) | 1 (полный — 5) |
| `backend/app/api/routes/exports.py` | SVG в реальных мм (G-code / HPGL / PDF — Этап 7) | 1 / 7 |
| `backend/app/services/pdf_analyzer/lines.py` | 3-источниковый детектор строк (`rawdict` `_`, `get_drawings`, OpenCV+Hough), субпиксельное уточнение, секции | 2 |
| `backend/app/services/pdf_analyzer/tables.py` | Сетка таблиц по Т-пересячениям, минимальные замкнутые ячейки, шапка/заголовок, виртуальные линейки | 2 |
| `backend/app/services/pdf_analyzer/registration.py` | Фазовая корреляция + квадрантный тест → ORB RANSAC → ECC градиентов; матрицы строго `filled → blank` | 2 |
| `backend/app/services/pdf_analyzer/segmentation.py` | `filled − blank` с дипольным подавлением ореолов и проекцией цветности; fallback по тонким структурам | 2 |
| `backend/app/services/pdf_analyzer/blocks.py` | Голосование компонент по зонам, 4 типа блоков, 78-й перцентиль нижнего профиля, строки ячеек по baseline | 2 |
| `backend/app/services/pdf_analyzer/centerline.py` | `skeletonize` → обрезка шпор → обход графа → RDP в мм | 2 |
| `backend/app/services/pdf_analyzer/pipeline.py` | Двухпроходный оркестратор + RGBA-маска / выровненный скан / диагностический оверлей | 2 |
| `backend/app/services/handwriting/` | Однолинейные глифы, аллографы, лигатуры, jitter/Perlin, `HandwritingProfile` (25+ параметров) | 3 |
| `backend/app/services/registry/` | SQLite Anti-Collision (Farthest-Point / Poisson-disk) | 3 |
| `backend/app/services/baseline/` | Baseline Gravity (квантиль 70–85 % без хвостов `р, у, д, ц, щ, ф`) | 4 |
| `backend/app/services/ocr/` | `VisionApiProvider`, `ManualEditProvider`, `DirectVectorizeProvider`, хук ONNX | 4 |
| `backend/app/services/photo_style/` | `PhotoStyleMatcher` (Топ-3 из БД + клонирование) | 6 |
| `backend/app/plotter/` | `PlotterDriver` ABC, `VirtualSimulatorDriver`, `GrblSerialDriver`, `BluetoothSerialDriver`, `CustomProtocolDriver`, RDP + 2-opt | 7 |
| `frontend/src/store/useAppStore.ts` | Zustand: навигация, тема, слои, документы, Undo/Redo (coalescing слайдеров) | 1 / 5 |
| `frontend/src/components/canvas/` | Холст в мм, слои, зона клипсы, шторка «До / После», выносные линии | 1 / 5 |

## 3.1 Конвенции модуля `pdf_analyzer`

- Все матрицы регистрации хранятся в направлении **`filled → blank`** (`p_blank = H @ p_filled`) и применяются стандартным `cv2.warpPerspective(..., flags=cv2.INTER_LINEAR)` **без** `WARP_INVERSE_MAP`.
- `findTransformECC(template=blank, input=filled)` в OpenCV оценивает обратную матрицу `blank → filled`, поэтому её начальное приближение и результат инвертируются на границе вызова.
- `phaseCorrelate(blank, filled)` возвращает смещение `filled` относительно `blank`; трансляция `filled → blank` равна `(-dx, -dy)`.
- `ΔL = L_blank − L_filled`: для добавленных чернил `ΔL > 0`. Субпиксельные расхождения хинтинга печатного шрифта образуют диполь `ΔL < −22` рядом с `ΔL > 0` — такие ореолы подавляются в полосе `0.25 мм` вокруг печатной маски.

## 4. Формат проекта `.inkflow`

Обычный ZIP-архив (безопасное чтение без распаковки путей — защита от zip-slip):

```
project.inkflow
├── manifest.json        # format="inkflow-project", version, name, settings, список документов
├── blocks.json          # текстовые и графические блоки в мм (заполняется с Этапа 2/5)
├── profile.json         # HandwritingProfile + seed (Этап 3)
└── documents/
    ├── blank.pdf        # опционально
    └── filled.pdf       # опционально
```

## 5. Данные пользователя

По умолчанию на Windows: `%LOCALAPPDATA%\InkFlow Studio\`:

- `settings.json` — настройки UI, полей, клипсы и посадки на строку;
- `inkflow.db` — SQLite-реестр всех использованных профилей почерка (Этап 3);
- `projects/`, `backups/`, `cache/`, `session/`, `logs/`.

Переопределяется переменной окружения `INKFLOW_DATA_DIR` (используется в тестах для полной изоляции).
