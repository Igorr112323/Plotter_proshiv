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
| `backend/app/api/routes/project.py` | Чтение/запись проекта `.inkflow` v2 (ZIP: `manifest.json`, `handwriting.json`, `blocks.json` со слотами `pipeline_pages`, PDF; миграция v1) | 1 / 3 / 4 |
| `backend/app/api/routes/exports.py` | SVG в реальных мм + синтезированный слой почерка; коммит активного профиля (G-code / HPGL / PDF — Этап 7) | 1 / 3 / 7 |
| `backend/app/services/pdf_analyzer/lines.py` | 3-источниковый детектор строк (`rawdict` `_`, `get_drawings`, OpenCV+Hough), субпиксельное уточнение, секции | 2 |
| `backend/app/services/pdf_analyzer/tables.py` | Сетка таблиц по Т-пересячениям, минимальные замкнутые ячейки, шапка/заголовок, виртуальные линейки | 2 |
| `backend/app/services/pdf_analyzer/registration.py` | Фазовая корреляция + квадрантный тест → ORB RANSAC → ECC градиентов; матрицы строго `filled → blank` | 2 |
| `backend/app/services/pdf_analyzer/segmentation.py` | `filled − blank` с дипольным подавлением ореолов и проекцией цветности; fallback по тонким структурам | 2 |
| `backend/app/services/pdf_analyzer/blocks.py` | Голосование компонент по зонам, 4 типа блоков, legacy-оценка зависания (для Stage 4 переоценивается модальным детектором), строки ячеек по baseline | 2 |
| `backend/app/services/pdf_analyzer/centerline.py` | `skeletonize` → обрезка шпор → обход графа → RDP в мм | 2 |
| `backend/app/services/pdf_analyzer/pipeline.py` | Двухпроходный оркестратор + RGBA-маска / выровненный скан / диагностический оверлей | 2 |
| `backend/app/services/handwriting/primitives.py`, `glyphs_*.py`, `glyphs.py` | Параметрические примитивы Безье, 158 знаков / 319 аллографов, JSON-сеты `backend/data/glyphs` + оверрайд `<data_dir>/glyphs`, кэш контуров по 5 shape-параметрам | 3 |
| `backend/app/services/handwriting/synthesizer.py`, `bezier.py`, `noise.py` | Контекстный RNG (`blake2b`), лигатуры по `entry/exit`, крючок `л/м/я`, повторы (78 % смена аллографа), post-pass диакритика/перекладины, Perlin2D + Smooth1D + тремор, Riskus-уплощение, `guard_small_loops(0.35 мм)` | 3 |
| `backend/app/services/handwriting/registry.py`, `models.py` | `HandwritingProfile` (34 параметра), SQLite `profiles.db` (WAL), LHS + блочный FPS, перцептивная дистанция `0.60·style_d + 0.40·sig_hamming` (порог `0.55`), commit/lock/fork/archive, `profile_usage`, бэкап | 3 |
| `backend/app/services/handwriting/sheet_synthesis.py`, `api/routes/handwriting.py` | Раскладка демо КРН-2.1 по реальной разметке бланка/таблицы, сессия активного профиля, REST `/api/handwriting/*` | 3 |
| `backend/app/services/baseline_gravity/config.py`, `detector.py` | Единый `BaselineGravityConfig` (`+0.15 мм`, `line_fill_ratio=0.32`, лимиты волны/шума/бюджета выносных от шага строки); взвешенная мода нижнего профиля по колонкам (хвосты > 0.65 мм исключены), Huber IRLS наклон ≤ 3°, `fit_x_height_mm`, `find_colliding_rows` | 4 |
| `backend/app/services/baseline_gravity/labels.py`, `models.py`, `store.py` | Якоря легенды Times (`extract_legend_anchors` из PDF) и полки выносок на схеме; `DocumentBlock` / `DocumentPagePipeline` (`rendered_text`, `source_mode`, `is_user_edited`, `baseline_override_mm`), атомарное хранилище `pipeline/` | 4 |
| `backend/app/services/baseline_gravity/engine.py` | `PagePipelineEngine`: OCR/правки → `section_flow` (перелив по слотам раздела с lookahead и pushback без потери слов) / `per_line` / `direct_vectorize` → посадка на линейку, таблицы 2×2 (`virtual_grid` / `match_source_y` / `bottom_gravity`), цифры легенды и выноски, флаги `overflow_warning` / `collision_warning` | 4 |
| `backend/app/services/ocr/` | `ManualEditProvider` + дословный эталон КРН-2.1 (`krn_preset.py` по SHA-256/геометрии), `VisionApiProvider` (OpenAI / Gemini / Anthropic / OpenAI-совместимый URL, `urllib` без тяжёлых SDK, ретраи с экспоненциальной паузой), `DirectVectorizeProvider` (мост разрыва на линейке ≤ 0.45 мм), `KeyVault` (Windows DPAPI `CryptProtectData` / fallback `0600`), SQLite/JSON SHA-256 кэш, выровненные кропы; `local_htr` явно недоступен в компактной сборке | 4 |
| `backend/app/api/routes/ocr.py`, `pipeline.py` | REST `/api/ocr/*` и `/api/pipeline/*`; `409 Conflict` при перезаписи ручной правки без `force_overwrite` / сбросе без `force`; `OcrError` редактирует секреты в ответах | 4 |
| `backend/app/services/photo_style/` | `PhotoStyleMatcher` (Топ-3 из БД + клонирование) | 6 |
| `backend/app/plotter/` | `PlotterDriver` ABC, `VirtualSimulatorDriver`, `GrblSerialDriver`, `BluetoothSerialDriver`, `CustomProtocolDriver`, RDP + 2-opt | 7 |
| `frontend/src/store/useAppStore.ts` | Zustand: навигация, тема, слои, документы, Undo/Redo (coalescing слайдеров) | 1 / 5 |
| `frontend/src/store/useHandwritingStore.ts`, `views/HandwritingView.tsx` | Zustand реестра почерков: мгновенный локальный драфт + `/render` без записи в БД при драге, debounce PATCH, автоветвление committed через `/fork`, seq-защита от гонок; 3-колоночная студия почерков | 3 |
| `frontend/src/components/canvas/` | Холст в мм, слои (штрихи пайплайна / демо `Pen Down` / `Pen Up`), кликабельные рамки всех блоков (включая пустой 8-й слот и оранжевую подсветку `⚠`), зона клипсы, шторка «До / После» | 1 / 3 / 4 / 5 |
| `frontend/src/store/usePipelineStore.ts` | Zustand Stage 4: `ensurePage` (однократный авто-OCR эталона КРН на `analysis_id:page`), `patchBlock` (`409 → conflict`), `runOcr` / `cancelOcr`, `setAllModes`, `rebuild`, `resetPage`, подписка на смену страницы/анализа; перезагрузка штрихов после сохранения `settings.gravity` на бэкенде | 4 |
| `frontend/src/components/layout/GravityInspector.tsx`, `OcrSettingsPanel.tsx` | Единый инспектор посадки (в редакторе и компактно в «Почерках») + вкладка «OCR» в настройках (пресеты, протокол, Base URL, модель; открытый ключ только в локальном состоянии поля и стирается при сохранении/тесте/unmount) | 4 |
| `frontend/src/components/layout/PipelineBlockEditor.tsx`, `ProofreadDrawer.tsx` | Инспектор выбранного блока (выровненный кроп `±6 мм`, `Синтез / Оригинал / Скрыть`, `По разделу / Построчно`, локальный отступ, подсказка перелива `rendered_text`) и правая шторка «Вычитка и OCR» с фильтрами `Все / Проверить / Правки / ⚠` | 4 |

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


## 3.3 Конвенции Stage 4 (Baseline Gravity + OCR + PagePipelineEngine)

- **Знак посадки:** `float = rule_y_mm − target_baseline_mm`. По умолчанию `baseline_offset_mm = +0.15 мм`: строчные стоят на `rule_y − 0.15 мм` (± живой дрейф), а выносные `р, у, д, ц, щ, ф` уходят ниже печатной линейки в пределах бюджета `min(1.95 мм, (pitch − gap) · 0.31)`. При `gravity.enabled = false` целевая базовая линия возвращается к исходному зависанию `+1.143 мм`.
- **Модальный детектор вместо перцентиля:** по каждому столбцу кропа маски чернил берётся нижний пиксель с весом `sqrt(run_length)`; сглаженная гистограмма ищется в окне вокруг медианы, колонки с провалом `> 0.65 мм` ниже моды (выносные) исключаются из наклона (Huber IRLS, `|наклон| ≤ 3°`). Для одиночных цифр (`< 4` бинов по `0.5 мм`) используется `target_baseline_mm` якоря.
- **Без потери слов:** в `section_flow` исходный `b.text` блоков раздела не перезаписывается перекладкой — фактически отрисованная строка слота сохраняется отдельно в `b.rendered_text`. Последний слот при нехватке ширины повторно рендерится с `min_squeeze = 0.55` и честно выставляет `overflow_warning = True` вместо молчаливого отбрасывания слов.
- **Секреты:** открытый API-ключ никогда не попадает в `settings.json`, `.inkflow`, URL query или тосты/логи. На Windows он шифруется DPAPI (`dpapi:` в `secrets.json` с правами владельца); на других ОС — явно помеченный в UI резерв `fb1:` (`0600`). Пустая строка `api_key=""` в `PATCH /api/ocr/settings` удаляет ключ, пропуск поля — сохраняет текущий.
- **Кэш OCR:** ключ = SHA-256 `(provider, protocol, model, prompt_version, crop_png_bytes)`. Попадание в кэш не требует сети и не считается API-запросом.

### REST `/api/ocr/*` и `/api/pipeline/*`

| Метод | Назначение |
|---|---|
| `GET/PATCH /api/ocr/settings` | Публичные настройки OCR (`has_api_key`, `masked_api_key`, `vault_backend`, `cached_entries`); `api_key`: пропуск = не менять, `""` = удалить, строка = сохранить в хранилище ОС |
| `GET /api/ocr/presets` | Пресеты (`openai`, `openrouter`, `groq`, `qwen`, `ollama`, `lmstudio`, `vllm`, `gemini`, `anthropic`, `custom`), список провайдеров и `vault_warning` |
| `POST /api/ocr/test` | Проверка подключения/ключа без сохранения открытого ключа; локальные `127.0.0.1` / `localhost` работают без ключа |
| `POST /api/ocr/run`, `POST /api/ocr/cancel` | Пакетное распознавание `page` / `document` / `block` (`force_overwrite`, `use_cache`, `rebuild`); ручные правки без `force_overwrite` пропускаются и считаются в `skipped_user_edited` |
| `DELETE /api/ocr/cache` | Очистка SHA-256 кэша распознавания |
| `GET /api/ocr/blocks/{id}/crop?page_index=&pad_mm=` | Выровненный RGB-кроп блока из `aligned_p{i}.png` с контекстом `pad_mm` (по умолчанию `0.35 мм`, в UI переключается `±6 мм`) |
| `POST /api/pipeline/build` | Создать/получить страницу конвейера (`run_ocr`, `force`) |
| `GET /api/pipeline/pages/{i}?create=` | Прочитать страницу конвейера (при `create=false` без построенной страницы — `404 «Пайплайн страницы ещё не построен») |
| `PATCH /api/pipeline/pages/{i}/blocks/{id}` | Правка `text` (`mark_user_edited`), `source_mode`, `auto_fit_mode`, `baseline_override_mm` / `clear_baseline_override`, `apply_ocr` (`409` поверх ручной правки без `force_overwrite`), `rebuild` |
| `POST /api/pipeline/pages/{i}/rebuild` | Пересчитать штрихи страницы активным профилем и текущим `settings.gravity` |
| `POST /api/pipeline/pages/{i}/reset` | Сброс страницы к результатам анализа PDF (`{"force": false}` → `409`, если есть ручные правки) |

## 4. Формат проекта `.inkflow`

Обычный ZIP-архив (безопасное чтение без распаковки путей — защита от zip-slip):

```
project.inkflow (version = 2)
├── manifest.json        # format="inkflow-project", version=2, name, canonical settings (+ settings.gravity), документы
├── handwriting.json     # version=2, активный HandwritingProfile целиком, demo_enabled, use_pipeline, gravity
├── blocks.json          # {"version": 2, "blocks": [...], "pipeline_pages": {"0": DocumentPagePipeline, ...}}
└── documents/
    ├── blank.pdf        # опционально
    └── filled.pdf       # опционально
```

При сохранении активный черновик фиксируется (`action="save"`), при открытии профиль вливается в локальный реестр (`merge`), восстанавливаются страницы `pipeline_pages` (включая OCR-тексты, ручные правки и `baseline_override_mm`). Архивы Этапа 1–3 (`blocks.json` как список, `float_above_line_mm = 1.15` без `gravity`) автоматически мигрируются: старое `1.15 мм` трактуется как legacy-дефолт и переводится в `baseline_offset_mm = 0.15 мм`.

## 5. Данные пользователя

По умолчанию на Windows: `%LOCALAPPDATA%\InkFlow Studio\`:

- `settings.json` — настройки UI, полей, клипсы и посадки на строку;
- `profiles.db` — SQLite-реестр профилей почерка (`profiles`, `profile_usage`, `session_state`, WAL);
- `glyphs/*.json` — пользовательские наборы глифов (`format="inkflow-glyphs"`), переопределяющие встроенные по символу;
- `projects/`, `backups/`, `cache/`, `session/`, `logs/`.

Переопределяется переменной окружения `INKFLOW_DATA_DIR` (используется в тестах для полной изоляции).
