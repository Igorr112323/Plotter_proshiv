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
| `backend/app/api/routes/project.py` | Чтение/запись проекта `.inkflow` (ZIP: `manifest.json`, `handwriting.json`, `blocks.json`, PDF) | 1 / 3 (инлайн — 5) |
| `backend/app/api/routes/exports.py` | SVG в реальных мм + синтезированный слой почерка; коммит активного профиля (G-code / HPGL / PDF — Этап 7) | 1 / 3 / 7 |
| `backend/app/services/pdf_analyzer/lines.py` | 3-источниковый детектор строк (`rawdict` `_`, `get_drawings`, OpenCV+Hough), субпиксельное уточнение, секции | 2 |
| `backend/app/services/pdf_analyzer/tables.py` | Сетка таблиц по Т-пересячениям, минимальные замкнутые ячейки, шапка/заголовок, виртуальные линейки | 2 |
| `backend/app/services/pdf_analyzer/registration.py` | Фазовая корреляция + квадрантный тест → ORB RANSAC → ECC градиентов; матрицы строго `filled → blank` | 2 |
| `backend/app/services/pdf_analyzer/segmentation.py` | `filled − blank` с дипольным подавлением ореолов и проекцией цветности; fallback по тонким структурам | 2 |
| `backend/app/services/pdf_analyzer/blocks.py` | Голосование компонент по зонам, 4 типа блоков, 78-й перцентиль нижнего профиля, строки ячеек по baseline | 2 |
| `backend/app/services/pdf_analyzer/centerline.py` | `skeletonize` → обрезка шпор → обход графа → RDP в мм | 2 |
| `backend/app/services/pdf_analyzer/pipeline.py` | Двухпроходный оркестратор + RGBA-маска / выровненный скан / диагностический оверлей | 2 |
| `backend/app/services/handwriting/primitives.py`, `glyphs_*.py`, `glyphs.py` | Параметрические примитивы Безье, 158 знаков / 319 аллографов, JSON-сеты `backend/data/glyphs` + оверрайд `<data_dir>/glyphs`, кэш контуров по 5 shape-параметрам | 3 |
| `backend/app/services/handwriting/synthesizer.py`, `bezier.py`, `noise.py` | Контекстный RNG (`blake2b`), лигатуры по `entry/exit`, крючок `л/м/я`, повторы (78 % смена аллографа), post-pass диакритика/перекладины, Perlin2D + Smooth1D + тремор, Riskus-уплощение, `guard_small_loops(0.35 мм)` | 3 |
| `backend/app/services/handwriting/registry.py`, `models.py` | `HandwritingProfile` (34 параметра), SQLite `profiles.db` (WAL), LHS + блочный FPS, перцептивная дистанция `0.60·style_d + 0.40·sig_hamming` (порог `0.55`), commit/lock/fork/archive, `profile_usage`, бэкап | 3 |
| `backend/app/services/handwriting/sheet_synthesis.py`, `api/routes/handwriting.py` | Раскладка демо КРН-2.1 по реальной разметке бланка/таблицы, сессия активного профиля, REST `/api/handwriting/*` | 3 |
| `backend/app/services/baseline/` | Baseline Gravity (квантиль 70–85 % без хвостов `р, у, д, ц, щ, ф`) | 4 |
| `backend/app/services/ocr/` | `VisionApiProvider`, `ManualEditProvider`, `DirectVectorizeProvider`, хук ONNX | 4 |
| `backend/app/services/photo_style/` | `PhotoStyleMatcher` (Топ-3 из БД + клонирование) | 6 |
| `backend/app/plotter/` | `PlotterDriver` ABC, `VirtualSimulatorDriver`, `GrblSerialDriver`, `BluetoothSerialDriver`, `CustomProtocolDriver`, RDP + 2-opt | 7 |
| `frontend/src/store/useAppStore.ts` | Zustand: навигация, тема, слои, документы, Undo/Redo (coalescing слайдеров) | 1 / 5 |
| `frontend/src/store/useHandwritingStore.ts`, `views/HandwritingView.tsx` | Zustand реестра почерков: мгновенный локальный драфт + `/render` без записи в БД при драге, debounce PATCH, автоветвление committed через `/fork`, seq-защита от гонок; 3-колоночная студия почерков | 3 |
| `frontend/src/components/canvas/` | Холст в мм, слои (включая демо `Pen Down` / `Pen Up` и панель посадки КРН), зона клипсы, шторка «До / После», выносные линии | 1 / 3 / 5 |

## 3.1 Конвенции модуля `pdf_analyzer`

- Все матрицы регистрации хранятся в направлении **`filled → blank`** (`p_blank = H @ p_filled`) и применяются стандартным `cv2.warpPerspective(..., flags=cv2.INTER_LINEAR)` **без** `WARP_INVERSE_MAP`.
- `findTransformECC(template=blank, input=filled)` в OpenCV оценивает обратную матрицу `blank → filled`, поэтому её начальное приближение и результат инвертируются на границе вызова.
- `phaseCorrelate(blank, filled)` возвращает смещение `filled` относительно `blank`; трансляция `filled → blank` равна `(-dx, -dy)`.
- `ΔL = L_blank − L_filled`: для добавленных чернил `ΔL > 0`. Субпиксельные расхождения хинтинга печатного шрифта образуют диполь `ΔL < −22` рядом с `ΔL > 0` — такие ореолы подавляются в полосе `0.25 мм` вокруг печатной маски.

## 3.2 Конвенции модуля `handwriting`

- **Координаты глифов:** нормализованные, ось Y направлена **вниз**; `baseline = 0`, строчные `x-height = -1`, верхние выносные `≈ -2.05`, нижние `≈ +1.05`. Масштаб `1 ед. = x_height_mm` применяется в `_transform_stroke_local` вместе с `aspect_ratio`, наклоном (`tan(slant)`), масштабами прописных/цифр и индивидуальным `size_jitter`/`slant_jitter_deg`.
- **Штрихи:** `body` рисуется в порядке письма внутри слова и соединяется лигатурами (`bottom → bottom`, `bottom → hook(л/м/я)`, `o/top → mid/top`); `post` (`diacritic`, `crossbar`) накапливается по слову и испускается **после** завершения тела всего слова.
- **Чистота кэша:** `GlyphLibrary.resolve_allograph_strokes(allo, style)` — чистая функция `(allograph, roundness, loop_openness, hook_size, overshoot, oval_tilt_deg)`; кэш живёт на экземпляре `GlyphLibrary` по `id(allo)` (объекты удерживаются в `self.glyphs`) и очищается в `reload()` **до** освобождения ссылок. Позиционный шум и трансформация применяются ниже и кэшем не обезличиваются.
- **Детерминизм:** `rng_for(seed, page, line, word, char, salt)` на `blake2b-64`; никакого глобального `random`. Параметр `salt` передаётся позиционно.
- **Anti-Collision:** `style_d = 7.0 · sqrt(Σ wᵢ·Δᵢ² / Σ wᵢ)` (масштабирование `_W` не меняет RMS — калибровка `7.0` вынесена за корень по p99 внутриархетипных пар ~0.58), `sig_d = 1.5 · hamming(26 знаков)`, итог `d = 0.60·style_d + 0.40·sig_d`. Эталоны: все `committed` + `locked` + последние 12 отклонённых черновиков из `session_state.recent_draft_fingerprints`. Бюджет генерации `< 150 мс`: библиотека глифов прогревается в `lifespan` и `ProfileRegistry.__init__`.

### REST `/api/handwriting/*`

| Метод | Назначение |
|---|---|
| `GET/PATCH /state` | Активный профиль, флаги демо-листа (`demo_enabled`, `include_table`, `float_above_line_mm`, `ink_color`, `pen_width_mm`), границы/дефолты 34 параметров, архетипы и опции аллографов (`?ensure_profile=true`) |
| `GET /profiles` | Список с фильтрами `status`, `search`, `tag`, пагинацией и `committed_count` |
| `POST /profiles/generate` | LHS + FPS генерация уникального черновика; становится активным, заменяет предыдущий незалоченный черновик |
| `GET/PATCH/DELETE /profiles/{id}` | Чтение; правка имени/тегов/заметок/замка/`style`/`allograph_signature`/`allograph_weights` (409 при замке); `DELETE` — в архив для committed, `?hard=true` — полное удаление |
| `POST /profiles/{id}/commit` | Перевод в `committed` + запись в `profile_usage` (`apply` / `save` / `export` / `restore`) |
| `POST /profiles/{id}/fork` | Ветвление committed/locked в новый незалоченный черновик без изменения оригинала |
| `GET /profiles/{id}/usage` | История использований профиля |
| `POST /render` | Синтез текста (`profile` или `profile_id` + `style_override`) → `strokes_mm`, строки, SVG, метрики `Pen Down/Up` |
| `POST /preview-demo-sheet` | Раскладка КРН-2.1 на странице (`?activate=true` включает отображение на холсте) |
| `GET /backup`, `POST /restore` | JSON-бэкап (`?download=true` с RFC 5987 `Content-Disposition`) и восстановление `?mode=merge\|replace` |

## 4. Формат проекта `.inkflow`

Обычный ZIP-архив (безопасное чтение без распаковки путей — защита от zip-slip):

```
project.inkflow
├── manifest.json        # format="inkflow-project", version, name, settings, список документов
├── handwriting.json     # version=1, активный HandwritingProfile целиком + параметры демо-листа (Этап 3)
├── blocks.json          # [{page_index, request: RenderTextRequest}] текстовых блоков в мм
└── documents/
    ├── blank.pdf        # опционально
    └── filled.pdf       # опционально
```

При сохранении активный черновик фиксируется (`action="save"`), при открытии профиль вливается в локальный реестр (`merge`) и восстанавливается сессия демо-листа.

## 5. Данные пользователя

По умолчанию на Windows: `%LOCALAPPDATA%\InkFlow Studio\`:

- `settings.json` — настройки UI, полей, клипсы и посадки на строку;
- `profiles.db` — SQLite-реестр профилей почерка (`profiles`, `profile_usage`, `session_state`, WAL);
- `glyphs/*.json` — пользовательские наборы глифов (`format="inkflow-glyphs"`), переопределяющие встроенные по символу;
- `projects/`, `backups/`, `cache/`, `session/`, `logs/`.

Переопределяется переменной окружения `INKFLOW_DATA_DIR` (используется в тестах для полной изоляции).
