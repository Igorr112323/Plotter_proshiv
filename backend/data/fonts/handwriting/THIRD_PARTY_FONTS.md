# THIRD_PARTY_FONTS.md — происхождение и лицензии баз почерков (Stage 4.5)

Все встроенные базы `Human Handwriting Engine v2` проверены на чистоту лицензии и 
совместимость с распространением в составе InkFlow Studio (включая `.exe`). 
Тексты лицензий лежат рядом с каждым файлом в `backend/data/fonts/handwriting/`.
Скрипт повторной загрузки/проверки: `python scripts/fetch_open_fonts.py` 
(использует только `api.github.com` и `codeload.github.com`; `raw.githubusercontent.com` не нужен).

## 1. Google Fonts — SIL Open Font License 1.1

| `pack_id` | Шрифт | Файл в репо | Источник | Лицензия | Примечание |
|---|---|---|---|---|---|
| `bad_script` | Bad Script | `bad_script/BadScript-Regular.ttf` | [google/fonts/ofl](https://github.com/google/fonts/tree/main/ofl/badscript) | OFL 1.1 (`OFL.txt`) | Сабсет КРН/лат/цифр/знаков (156 кодпойнтов) |
| `caveat` | Caveat | `caveat/Caveat-Regular.ttf` | [google/fonts/ofl](https://github.com/google/fonts/tree/main/ofl/caveat) | OFL 1.1 (`OFL.txt`) | Сабсет КРН/лат/цифр/знаков (156 кодпойнтов); инстанс `{'wght': 400.0}` |
| `neucha` | Neucha | `neucha/Neucha-Regular.ttf` | [google/fonts/ofl](https://github.com/google/fonts/tree/main/ofl/neucha) | OFL 1.1 (`OFL.txt`) | Сабсет КРН/лат/цифр/знаков (153 кодпойнтов) |
| `underdog` | Underdog | `underdog/Underdog-Regular.ttf` | [google/fonts/ofl](https://github.com/google/fonts/tree/main/ofl/underdog) | OFL 1.1 (`OFL.txt`) | Сабсет КРН/лат/цифр/знаков (156 кодпойнтов) |
| `bellota_italic` | Bellota Light Italic | `bellota_italic/Bellota-LightItalic.ttf` | [google/fonts/ofl](https://github.com/google/fonts/tree/main/ofl/bellota) | OFL 1.1 (`OFL.txt`) | Сабсет КРН/лат/цифр/знаков (156 кодпойнтов) |
| `shantell_italic` | Shantell Sans Italic | `shantell_italic/ShantellSans-Italic.ttf` | [google/fonts/ofl](https://github.com/google/fonts/tree/main/ofl/shantellsans) | OFL 1.1 (`OFL.txt`) | Сабсет КРН/лат/цифр/знаков (156 кодпойнтов); инстанс `{'wght': 400.0, 'INFM': 0.0, 'BNCE': 0.0, 'SPAC': 0.0}` |
| `pangolin` | Pangolin | `pangolin/Pangolin-Regular.ttf` | [google/fonts/ofl](https://github.com/google/fonts/tree/main/ofl/pangolin) | OFL 1.1 (`OFL.txt`) | Сабсет КРН/лат/цифр/знаков (156 кодпойнтов) |
| `balsamiq_italic` | Balsamiq Sans Italic | `balsamiq_italic/BalsamiqSans-Italic.ttf` | [google/fonts/ofl](https://github.com/google/fonts/tree/main/ofl/balsamiqsans) | OFL 1.1 (`OFL.txt`) | Сабсет КРН/лат/цифр/знаков (155 кодпойнтов) |

Информация об авторах (из таблицы `name` каждого шрифта и `OFL.txt`):
- **Bad Script** — Gaslight (вклад в кириллицу: Gaslight / Google Fonts).
- **Caveat** — Impallari Type (Pablo Impallari), кириллица — Alexei Vanyashin / Cyreal.
- **Neucha** — Jovanny Lemonad.
- **Underdog** — Jovanny Lemonad / Cyreal.
- **Bellota (Light Italic)** — Kemie Guaida / Pixilate.
- **Shantell Sans (Italic)** — Shantell Martin / ArrowType / Google Fonts.
- **Pangolin** — Kevin Burke / Google Fonts.
- **Balsamiq Sans Italic** — Michael Abink (OFL 1.1, без ограничения Reserved Font Name).

## 2. Kofein123/Plotterm — MIT и SIL OFL 1.1

| `pack_id` | Набор | Файл | Источник | Лицензия |
|---|---|---|---|---|
| `propis` | Пропись (связная) | `plotterm/propis.json` | [Plotterm](https://github.com/Kofein123/Plotterm/blob/main/src/fonts/data/propis.ts) | MIT (`plotterm/LICENSE_MIT.txt`) |
| `gost_a` | ГОСТ тип А (узкий) | `plotterm/gost_a.json` | [Plotterm](https://github.com/Kofein123/Plotterm/blob/main/src/fonts/data/gostA.ts) | SIL Open Font License 1.1 (`plotterm/OFL-1.1.txt`) |
| `gost_b` | ГОСТ тип Б (широкий) | `plotterm/gost_b.json` | [Plotterm](https://github.com/Kofein123/Plotterm/blob/main/src/fonts/data/gostB.ts) | SIL Open Font License 1.1 (`plotterm/OFL-1.1.txt`) |

- `propis` — параметрическая связная русская пропись автора Plotterm (© 2026 Dmark, MIT).
- `gost_a`, `gost_b` — OpenGOST (`lc_opengost-ar.lff`, `lc_opengost-br.lff`, SIL OFL 1.1).
- Сырой `caveat.ts` из редактора (`CustomFontRecord` со смещённой линией и направляющими бланка) не запекается: вместо него используется чистый контурный `caveat` из Google Fonts.
Принятые идеи архитектуры (без копирования кода приложения): хранение точек входа/выхода
`i`/`o` и номера главного штриха `oi` для слитного письма.

## 3. tvoiotchim12/handwrite_text_generator-plotter — MIT

- Источник: [https://github.com/tvoiotchim12/handwrite_text_generator-plotter](https://github.com/tvoiotchim12/handwrite_text_generator-plotter), лицензия **MIT** (`scan_student/LICENSE`).
- Содержимое: **285 реальных сканов** почерка живого человека шариковой ручкой
  (по 4 естественных аллографа на строчную/прописную букву кириллицы, `Ё/ё`, цифры `0–9` и знаки
  `.,;:!?()-«»—`), очищенные от рамки бланка маски `mask_*.png`, `index.json` и размеченные
  касательные входа/выхода `anchors.json`. Упакованы без потерь в `scan_student/scan_masks.npz`.
- Недостающие у сканов редкие знаки (`[]/+=*%°№×'` и латиница) добираются при запекании из
  совместимого человеческого набора `caveat` (SIL OFL 1.1) с нормировкой высоты и ширины.

## 4. Проверенные и ОТКЛОНЁННЫЕ источники (аудит лицензий и визуальной пригодности)

| Источник | Статус | Причина |
|---|---|---|
| `Pr0beel/GrafiX` | **Запрещён / не использовался** | Проприетарное происхождение глифов по условию задачи; не скачивался. |
| `Gobun66/Handwrite-plot` → `assets/fonts/Czizh Pen.svg` | **Исключён** | В `THIRD_PARTY.md` указано: конверсия `Czizh Body.ttf` (Dimitri Antonov, 2023) «bundled at the project author's request; see provenance before redistributing» — нет подтверждённой свободной лицензии на исходный шрифт; сам проект AGPL-3.0. |
| `Gobun66/Handwrite-plot` → `HersheySans.svg` | **Не нужен** | Только латиница (технический Hershey Sans); кириллицы нет. |
| `google/fonts`: `Amatic SC` | **Исключён по виду** | Нет настоящих строчных (капитель вместо строчных) — не похоже на тетрадь. |
| `google/fonts`: `Pacifico`, `Pattaya` | **Исключены по виду** | Жирные дисплейные/вывесочные кисти, не шариковая ручка. |
| `google/fonts`: `Great Vibes`, `Cormorant Infant Italic` | **Исключены по виду** | Каллиграфический китч / книжная антиква с сильным контрастом толщин. |
| `google/fonts`: `Comforter`, `Marck Script` | **Исключены после трассировки** | Толстая маркерная кисть: при скелетизации на слитных стыках `т/ц/щ/м` образуются микро-петли. |
| `Plotterm`: `caveat.ts` (editor record) | **Исключён** | Координаты холста редактора со смещённой опорной линией и направляющими бланка; заменён чистым контурным `caveat` + `Balsamiq Sans Italic`. |
| `Playwrite RU` | **Нет в google/fonts** | На момент проверки каталог `ofl/playwriteru` отсутствует (404). |

## 5. SHA-256 контрольных сумм апстрима

- `bad_script`: `40ec737eee65ec4efbc24ae636fa31d7d84d1ccca83ab54cd555edb72cb3eaf0`
- `caveat`: `0bdb6b660482d31531b3945849fba5916b3ef8695da7024a9e6b9ee3c4157988`
- `neucha`: `7927bd6ce090fa032857dcbc3ad0e8b765c462d0a72a8779068132496b4e087d`
- `underdog`: `33f9aee5b2aaeb85e1f433fb21916d0c6dbae74e23b94d978b8131bdbddc40c6`
- `bellota_italic`: `6f61044daac01399bd7d1fd00c2ccfeb6b916f10f4c96a303e1a1007bb48e17d`
- `shantell_italic`: `269eb72414b3e7eb66fe5159ce507a61266485c41dbcbc1b44a25fadeb4a2c71`
- `pangolin`: `cf4f0a46704c7859d4943320fce6c6d06cc7dc450ef971c3676ef36f9f482299`
- `balsamiq_italic`: `0a287472035409f556acd66c1c926047ee9829a62f88b0fa273591332a8606df`
- `propis`: `8af63bc6b41d0a87df2d2aeaeec92d79d1238a0cb20cab64630e814c27b046bd`
- `gost_a`: `534564f15648e47c2695f287d410a3dc10cfe612357c4708eaeba71e42b3d33f`
- `gost_b`: `4f780e9443ddfd6dd6102f7b024cb69e7cf3bd50332834f2bc1b90703bb314b0`
- `scan_student`: `fcf3d189f86418824fdd515fd9c0e01c937b8989a028292df4eaaba289e2691f`
