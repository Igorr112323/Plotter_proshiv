# Встроенные шрифты для PDF

- **Tinos** (`Tinos-Regular.ttf`, `Tinos-Bold.ttf`, `Tinos-Italic.ttf`) — свободный шрифт от Steve Matteson, метрически совместимый с Times New Roman, с полной поддержкой кириллицы (включая `Ё/ё`).
- Источник: `google/fonts` (`ofl/tinos`).
- Лицензия: Apache License 2.0 (указана в `METADATA.pb` upstream-репозитория Google Fonts).

Используется **только** для генерации демо-бланков и печатной подложки при PDF-экспорте. Рукописный слой никогда не рендерится контурным TTF — для него используется однолинейная библиотека глифов (`backend/data/glyphs/`, Этап 3).
