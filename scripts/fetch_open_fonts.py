"""Fetch, verify licenses, subset & vendor open Cyrillic handwriting sources.

Network hosts used (sandbox-allowlisted only): ``api.github.com`` and ``codeload.github.com``.
``raw.githubusercontent.com`` is NOT required. Every vendored asset carries its verbatim
license text, upstream URL, commit/SHA-256 and is documented in ``THIRD_PARTY_FONTS.md``.

Usage:
    .venv/bin/python scripts/fetch_open_fonts.py [--from-cache /tmp/font_cache]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import numpy as np
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "backend" / "data" / "fonts" / "handwriting"
UA = {
    "User-Agent": "InkFlowStudio-FontFetcher/2.0",
    "Accept": "application/vnd.github.raw+json",
}

SUBSET_TEXT = (
    "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    "0123456789 .,;:!?()[]«»\"'—–-+=*/%°№×²³"
)


@dataclass(frozen=True)
class GoogleFontSpec:
    pack_id: str
    ofl_dir: str
    filename: str
    out_filename: str
    name_ru: str
    axes: dict[str, float] | None = None


GOOGLE_FONTS: tuple[GoogleFontSpec, ...] = (
    GoogleFontSpec("bad_script", "badscript", "BadScript-Regular.ttf", "BadScript-Regular.ttf", "Bad Script"),
    GoogleFontSpec("caveat", "caveat", "Caveat[wght].ttf", "Caveat-Regular.ttf", "Caveat", {"wght": 400.0}),
    GoogleFontSpec("neucha", "neucha", "Neucha.ttf", "Neucha-Regular.ttf", "Neucha"),
    GoogleFontSpec("underdog", "underdog", "Underdog-Regular.ttf", "Underdog-Regular.ttf", "Underdog"),
    GoogleFontSpec(
        "bellota_italic",
        "bellota",
        "Bellota-LightItalic.ttf",
        "Bellota-LightItalic.ttf",
        "Bellota Light Italic",
    ),
    GoogleFontSpec(
        "shantell_italic",
        "shantellsans",
        "ShantellSans-Italic[BNCE,INFM,SPAC,wght].ttf",
        "ShantellSans-Italic.ttf",
        "Shantell Sans Italic",
        {"wght": 400.0, "INFM": 0.0, "BNCE": 0.0, "SPAC": 0.0},
    ),
    GoogleFontSpec("pangolin", "pangolin", "Pangolin-Regular.ttf", "Pangolin-Regular.ttf", "Pangolin"),
    GoogleFontSpec(
        "balsamiq_italic",
        "balsamiqsans",
        "BalsamiqSans-Italic.ttf",
        "BalsamiqSans-Italic.ttf",
        "Balsamiq Sans Italic",
    ),
)


def _http_get(url: str, *, raw: bool = True) -> bytes:
    headers = dict(UA)
    if not raw:
        headers["Accept"] = "application/vnd.github+json"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch_google_font(spec: GoogleFontSpec, cache: Path | None) -> dict[str, object]:
    dest = OUT_DIR / spec.pack_id
    dest.mkdir(parents=True, exist_ok=True)
    base = f"https://api.github.com/repos/google/fonts/contents/ofl/{spec.ofl_dir}"
    if cache and (cache / spec.ofl_dir / spec.filename).is_file():
        ttf_raw = (cache / spec.ofl_dir / spec.filename).read_bytes()
        ofl_raw = (cache / spec.ofl_dir / "OFL.txt").read_bytes()
    else:
        ttf_raw = _http_get(f"{base}/{urllib.parse.quote(spec.filename)}")
        ofl_raw = _http_get(f"{base}/OFL.txt")
    tt = TTFont(BytesIO(ttf_raw))
    if "fvar" in tt and spec.axes:
        tt = instantiateVariableFont(tt, spec.axes, inplace=False)
    buf = BytesIO()
    tt.save(buf)
    inst_bytes = buf.getvalue()

    opts = subset.Options()
    opts.name_IDs = ["*"]  # keep copyright, designer, vendor & OFL license records intact
    opts.name_legacy = True
    opts.name_languages = ["*"]
    opts.layout_features = ["kern", "liga", "calt", "locl"]
    opts.notdef_outline = True
    sub = subset.Subsetter(options=opts)
    font = TTFont(BytesIO(inst_bytes))
    sub.populate(text=SUBSET_TEXT)
    sub.subset(font)
    out_buf = BytesIO()
    font.save(out_buf)
    subset_bytes = out_buf.getvalue()
    (dest / spec.out_filename).write_bytes(subset_bytes)
    (dest / "OFL.txt").write_bytes(ofl_raw)
    cmap = font.getBestCmap() or {}
    meta = {
        "pack_id": spec.pack_id,
        "name_ru": spec.name_ru,
        "font_file": spec.out_filename,
        "source_url": f"https://github.com/google/fonts/tree/main/ofl/{spec.ofl_dir}",
        "upstream_file": spec.filename,
        "upstream_sha256": _sha256(ttf_raw),
        "vendored_sha256": _sha256(subset_bytes),
        "axes": spec.axes or {},
        "license": "SIL Open Font License 1.1",
        "license_file": "OFL.txt",
        "codepoints": len(cmap),
    }
    (dest / "METADATA.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def _download_repo_zip(repo: str, cache: Path | None) -> bytes:
    if cache:
        zpath = cache / f"{repo.replace('/', '_')}.zip"
        if zpath.is_file():
            return zpath.read_bytes()
    return _http_get(f"https://codeload.github.com/{repo}/zip/refs/heads/main")


def _extract_ts_json(text: str) -> dict[str, object]:
    start = text.index("= {") + 2
    end = text.index("};", start) + 1
    return json.loads(text[start:end])  # type: ignore[no-any-return]


def fetch_plotterm(cache: Path | None) -> list[dict[str, object]]:
    zbytes = _download_repo_zip("Kofein123/Plotterm", cache)
    dest = OUT_DIR / "plotterm"
    dest.mkdir(parents=True, exist_ok=True)
    metas: list[dict[str, object]] = []
    with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
        names = zf.namelist()
        root = names[0].split("/")[0]
        (dest / "LICENSE_MIT.txt").write_bytes(zf.read(f"{root}/LICENSE"))
        (dest / "OFL-1.1.txt").write_bytes(zf.read(f"{root}/fonts-src/OFL-1.1.txt"))
        specs = (
            ("propis", "propis.ts", "Пропись (связная)", "MIT", "LICENSE_MIT.txt"),
            ("gost_a", "gostA.ts", "ГОСТ тип А (узкий)", "SIL Open Font License 1.1", "OFL-1.1.txt"),
            ("gost_b", "gostB.ts", "ГОСТ тип Б (широкий)", "SIL Open Font License 1.1", "OFL-1.1.txt"),
        )
        for pid, ts_name, name_ru, lic, lic_file in specs:
            raw = zf.read(f"{root}/src/fonts/data/{ts_name}")
            data = _extract_ts_json(raw.decode("utf-8"))
            out_name = f"{pid}.json"
            payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            (dest / out_name).write_bytes(payload)
            metas.append(
                {
                    "pack_id": pid,
                    "name_ru": name_ru,
                    "json_file": out_name,
                    "source_url": f"https://github.com/Kofein123/Plotterm/blob/main/src/fonts/data/{ts_name}",
                    "upstream_sha256": _sha256(raw),
                    "license": lic,
                    "license_file": lic_file,
                    "glyphs": len(data.get("glyphs", {})),
                }
            )
    (dest / "METADATA.json").write_text(json.dumps(metas, ensure_ascii=False, indent=2), encoding="utf-8")
    return metas


def fetch_scans(cache: Path | None) -> dict[str, object]:
    zbytes = _download_repo_zip("tvoiotchim12/handwrite_text_generator-plotter", cache)
    dest = OUT_DIR / "scan_student"
    dest.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, np.ndarray] = {}
    with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
        names = zf.namelist()
        root = names[0].split("/")[0]
        (dest / "LICENSE").write_bytes(zf.read(f"{root}/LICENSE"))
        gprefix = f"{root}/data/glyphs/"
        for name in names:
            if not name.startswith(gprefix):
                continue
            base = name[len(gprefix) :]
            if base == "index.json":
                # Store only needed metadata fields (cell page coords are irrelevant after crop)
                idx = json.loads(zf.read(name).decode("utf-8"))
                slim = [
                    {k: g[k] for k in ("char", "variant", "file", "width", "height") if k in g} for g in idx
                ]
                arrays["index_json"] = np.asarray(json.dumps(slim, ensure_ascii=False))
            elif base == "anchors.json":
                arrays["anchors_json"] = np.asarray(zf.read(name).decode("utf-8"))
            elif base.startswith("mask_") and base.endswith(".png"):
                import cv2

                png = np.frombuffer(zf.read(name), dtype=np.uint8)
                img = cv2.imdecode(png, cv2.IMREAD_GRAYSCALE)
                if img is not None:
                    arrays[f"mask__{base[5:]}"] = (img > 40).astype(np.uint8) * 255
    npz_path = dest / "scan_masks.npz"
    np.savez_compressed(npz_path, **arrays)
    meta = {
        "pack_id": "scan_student",
        "name_ru": "Живой студенческий конспект (сканы)",
        "source_url": "https://github.com/tvoiotchim12/handwrite_text_generator-plotter",
        "upstream_zip_sha256": _sha256(zbytes),
        "vendored_sha256": _sha256(npz_path.read_bytes()),
        "license": "MIT",
        "license_file": "LICENSE",
        "masks": sum(1 for k in arrays if k.startswith("mask__")),
    }
    (dest / "METADATA.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def write_third_party_doc(
    g_metas: list[dict[str, object]], p_metas: list[dict[str, object]], s_meta: dict[str, object]
) -> None:
    lines = [
        "# THIRD_PARTY_FONTS.md — происхождение и лицензии баз почерков (Stage 4.5)",
        "",
        "Все встроенные базы `Human Handwriting Engine v2` проверены на чистоту лицензии и ",
        "совместимость с распространением в составе InkFlow Studio (включая `.exe`). ",
        "Тексты лицензий лежат рядом с каждым файлом в `backend/data/fonts/handwriting/`.",
        "Скрипт повторной загрузки/проверки: `python scripts/fetch_open_fonts.py` ",
        "(использует только `api.github.com` и `codeload.github.com`; `raw.githubusercontent.com` не нужен).",
        "",
        "## 1. Google Fonts — SIL Open Font License 1.1",
        "",
        "| `pack_id` | Шрифт | Файл в репо | Источник | Лицензия | Примечание |",
        "|---|---|---|---|---|---|",
    ]
    for m in g_metas:
        axes = f"; инстанс `{m['axes']}`" if m["axes"] else ""
        lines.append(
            f"| `{m['pack_id']}` | {m['name_ru']} | `{m['pack_id']}/{m['font_file']}` | "
            f"[google/fonts/ofl]({m['source_url']}) | OFL 1.1 (`OFL.txt`) | "
            f"Сабсет КРН/лат/цифр/знаков ({m['codepoints']} кодпойнтов){axes} |"
        )
    lines += [
        "",
        "Информация об авторах (из таблицы `name` каждого шрифта и `OFL.txt`):",
        "- **Bad Script** — Gaslight (вклад в кириллицу: Gaslight / Google Fonts).",
        "- **Caveat** — Impallari Type (Pablo Impallari), кириллица — Alexei Vanyashin / Cyreal.",
        "- **Neucha** — Jovanny Lemonad.",
        "- **Underdog** — Jovanny Lemonad / Cyreal.",
        "- **Bellota (Light Italic)** — Kemie Guaida / Pixilate.",
        "- **Shantell Sans (Italic)** — Shantell Martin / ArrowType / Google Fonts.",
        "- **Pangolin** — Kevin Burke / Google Fonts.",
        "- **Balsamiq Sans Italic** — Michael Abink (OFL 1.1, без ограничения Reserved Font Name).",
        "",
        "## 2. Kofein123/Plotterm — MIT и SIL OFL 1.1",
        "",
        "| `pack_id` | Набор | Файл | Источник | Лицензия |",
        "|---|---|---|---|---|",
    ]
    for m in p_metas:
        lines.append(
            f"| `{m['pack_id']}` | {m['name_ru']} | `plotterm/{m['json_file']}` | "
            f"[Plotterm]({m['source_url']}) | {m['license']} (`plotterm/{m['license_file']}`) |"
        )
    lines += [
        "",
        "- `propis` — параметрическая связная русская пропись автора Plotterm (© 2026 Dmark, MIT).",
        "- `gost_a`, `gost_b` — OpenGOST (`lc_opengost-ar.lff`, `lc_opengost-br.lff`, SIL OFL 1.1).",
        (
            "- Сырой `caveat.ts` из редактора (`CustomFontRecord` со смещённой линией и направляющими бланка)"
            " не запекается: вместо него используется чистый контурный `caveat` из Google Fonts."
        ),
        "Принятые идеи архитектуры (без копирования кода приложения): хранение точек входа/выхода",
        "`i`/`o` и номера главного штриха `oi` для слитного письма.",
        "",
        "## 3. tvoiotchim12/handwrite_text_generator-plotter — MIT",
        "",
        (
            f"- Источник: [{s_meta['source_url']}]({s_meta['source_url']}), "
            "лицензия **MIT** (`scan_student/LICENSE`)."
        ),
        f"- Содержимое: **{s_meta['masks']} реальных сканов** почерка живого человека шариковой ручкой",
        "  (по 4 естественных аллографа на строчную/прописную букву кириллицы, `Ё/ё`, цифры `0–9` и знаки",
        "  `.,;:!?()-«»—`), очищенные от рамки бланка маски `mask_*.png`, `index.json` и размеченные",
        "  касательные входа/выхода `anchors.json`. Упакованы без потерь в `scan_student/scan_masks.npz`.",
        "- Недостающие у сканов редкие знаки (`[]/+=*%°№×'` и латиница) добираются при запекании из",
        "  совместимого человеческого набора `caveat` (SIL OFL 1.1) с нормировкой высоты и ширины.",
        "",
        "## 4. Проверенные и ОТКЛОНЁННЫЕ источники (аудит лицензий и визуальной пригодности)",
        "",
        "| Источник | Статус | Причина |",
        "|---|---|---|",
        (
            "| `Pr0beel/GrafiX` | **Запрещён / не использовался** | "
            "Проприетарное происхождение глифов по условию задачи; не скачивался. |"
        ),
        (
            "| `Gobun66/Handwrite-plot` → `assets/fonts/Czizh Pen.svg` | **Исключён** | "
            "В `THIRD_PARTY.md` указано: конверсия `Czizh Body.ttf` (Dimitri Antonov, 2023) "
            "«bundled at the project author's request; see provenance before redistributing» — "
            "нет подтверждённой свободной лицензии на исходный шрифт; сам проект AGPL-3.0. |"
        ),
        (
            "| `Gobun66/Handwrite-plot` → `HersheySans.svg` | **Не нужен** | "
            "Только латиница (технический Hershey Sans); кириллицы нет. |"
        ),
        (
            "| `google/fonts`: `Amatic SC` | **Исключён по виду** | "
            "Нет настоящих строчных (капитель вместо строчных) — не похоже на тетрадь. |"
        ),
        (
            "| `google/fonts`: `Pacifico`, `Pattaya` | **Исключены по виду** | "
            "Жирные дисплейные/вывесочные кисти, не шариковая ручка. |"
        ),
        (
            "| `google/fonts`: `Great Vibes`, `Cormorant Infant Italic` | **Исключены по виду** | "
            "Каллиграфический китч / книжная антиква с сильным контрастом толщин. |"
        ),
        (
            "| `google/fonts`: `Comforter`, `Marck Script` | **Исключены после трассировки** | "
            "Толстая маркерная кисть: при скелетизации на слитных стыках `т/ц/щ/м` образуются микро-петли. |"
        ),
        (
            "| `Plotterm`: `caveat.ts` (editor record) | **Исключён** | "
            "Координаты холста редактора со смещённой опорной линией и направляющими бланка; "
            "заменён чистым контурным `caveat` + `Balsamiq Sans Italic`. |"
        ),
        (
            "| `Playwrite RU` | **Нет в google/fonts** | "
            "На момент проверки каталог `ofl/playwriteru` отсутствует (404). |"
        ),
        "",
        "## 5. SHA-256 контрольных сумм апстрима",
        "",
    ]
    for m in [*g_metas, *p_metas, s_meta]:
        lines.append(f"- `{m['pack_id']}`: `{m.get('upstream_sha256') or m.get('upstream_zip_sha256')}`")
    lines.append("")
    (OUT_DIR / "THIRD_PARTY_FONTS.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--from-cache", type=Path, default=None)
    ap.add_argument("--skip-download", action="store_true", help="Только пересобрать THIRD_PARTY_FONTS.md")
    args = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.skip_download:
        g = [
            json.loads((OUT_DIR / s.pack_id / "METADATA.json").read_text(encoding="utf-8"))
            for s in GOOGLE_FONTS
        ]
        p = json.loads((OUT_DIR / "plotterm" / "METADATA.json").read_text(encoding="utf-8"))
        s = json.loads((OUT_DIR / "scan_student" / "METADATA.json").read_text(encoding="utf-8"))
        write_third_party_doc(g, p, s)
        return

    cache = args.from_cache
    g_metas = []
    for spec in GOOGLE_FONTS:
        meta = fetch_google_font(spec, cache)
        size_kb = (OUT_DIR / spec.pack_id / spec.out_filename).stat().st_size // 1024
        print(f"[google] {spec.pack_id:16s} subset={size_kb:4d} KB  codepoints={meta['codepoints']}")
        g_metas.append(meta)
    p_metas = fetch_plotterm(cache)
    print(f"[plotterm] {len(p_metas)} packs vendored")
    s_meta = fetch_scans(cache)
    npz_kb = (OUT_DIR / "scan_student" / "scan_masks.npz").stat().st_size // 1024
    print(f"[scans] masks={s_meta['masks']} npz={npz_kb} KB")
    write_third_party_doc(g_metas, p_metas, s_meta)
    total = sum(f.stat().st_size for f in OUT_DIR.rglob("*") if f.is_file())
    print(f"Total vendored fonts dir: {total / 1024:.0f} KB -> {OUT_DIR}")


if __name__ == "__main__":
    main()
