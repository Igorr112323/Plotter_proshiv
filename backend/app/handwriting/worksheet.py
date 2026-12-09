"""Printable handwriting worksheets and local scan extraction (Stage 6A)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import cv2
import fitz
import numpy as np

from backend.app.core.config import get_bundle_dir, mm_to_pt
from backend.app.services.handwriting.font_importer import (
    DEFAULT_OPTIONS,
    _build_allograph,
    _finalize_pack,
    _mask_to_normalized_strokes,
)
from backend.app.services.handwriting.hybrid import clear_hybrid_cache
from backend.app.services.handwriting.models import HandwritingProfile, RenderTextRequest, StyleParams
from backend.app.services.handwriting.pack_models import CYR_LOWER, CYR_UPPER, PackInfo, StrokePack
from backend.app.services.handwriting.pack_store import get_pack_store
from backend.app.services.handwriting.stroke_cleanup import remove_micro_fragments
from backend.app.services.handwriting.synthesizer import get_synthesizer

WorksheetMode = Literal["compact", "full"]
_WIDTH, _HEIGHT = 1654, 2339
_SX, _SY = _WIDTH / 210.0, _HEIGHT / 297.0
_MARKERS = ((11.5, 11.5), (198.5, 11.5), (198.5, 285.5), (11.5, 285.5))
_SIGNS = ".,-!?:;()/%"


def get_worksheet_layout(mode: WorksheetMode, page: int) -> list[dict]:
    """Return deterministic cell rectangles and writing guides, in A4 millimetres."""
    if mode not in ("compact", "full") or page < 0 or page >= (1 if mode == "compact" else 2):
        raise ValueError("Неизвестный режим или номер страницы бланка")
    lower_n, upper_n, digit_n = (2, 1, 1) if mode == "compact" else (4, 2, 2)
    entries = (
        [(ch, i + 1) for ch in CYR_LOWER for i in range(lower_n)]
        + [(ch, i + 1) for ch in CYR_UPPER for i in range(upper_n)]
        + [(ch, i + 1) for ch in "0123456789" for i in range(digit_n)]
        + [(ch, 1) for ch in _SIGNS]
    )
    selected = entries[page * 120 : (page + 1) * 120]
    cells = []
    for index, (ch, variant) in enumerate(selected):
        x, y = 10.0 + (index % 12) * (190.0 / 12), 25.0 + (index // 12) * 25.0
        cells.append(
            {
                "char": ch,
                "variant": variant,
                "x": x,
                "y": y,
                "w": 190.0 / 12,
                "h": 25.0,
                "write_rect": [x + 0.8, y + 6.0, x + 190.0 / 12 - 0.8, y + 23.8],
                "baseline": y + 18.7,
                "x_height": y + 13.2,
            }
        )
    return cells


def generate_worksheet_pdf(title: str, mode: WorksheetMode = "compact") -> bytes:
    doc = fitz.open()
    font = get_bundle_dir() / "backend/data/fonts/handwriting/neucha/Neucha-Regular.ttf"
    if not font.is_file():
        raise ValueError("Не найден встроенный шрифт для бланка")
    for page_index in range(1 if mode == "compact" else 2):
        cells = get_worksheet_layout(mode, page_index)
        page = doc.new_page(width=mm_to_pt(210), height=mm_to_pt(297))
        page.insert_font(fontname="worksheet", fontfile=str(font))
        for idx, (cx, cy) in enumerate(_MARKERS):
            r = fitz.Rect(*(mm_to_pt(v) for v in (cx - 3.5, cy - 3.5, cx + 3.5, cy + 3.5)))
            page.draw_rect(r, color=(0, 0, 0), fill=(0, 0, 0))
            if idx == 0:
                page.draw_circle(
                    fitz.Point(mm_to_pt(cx), mm_to_pt(cy)), mm_to_pt(1.1), color=(1, 1, 1), fill=(1, 1, 1)
                )
        page.insert_text(
            (mm_to_pt(17), mm_to_pt(9)),
            (title.strip() or "Мой почерк")[:48],
            fontname="worksheet",
            fontsize=11,
        )
        page.insert_text(
            (mm_to_pt(17), mm_to_pt(15)),
            "Пишите синей или чёрной шариковой ручкой, не закрывая чёрные угловые квадраты.",
            fontname="worksheet",
            fontsize=7.5,
        )
        page.insert_text(
            (mm_to_pt(17), mm_to_pt(20)),
            f"Страница {page_index + 1} / {1 if mode == 'compact' else 2} · Заполните каждую клетку",
            fontname="worksheet",
            fontsize=8,
        )
        # Small binary page marks allow full-mode sheets to be uploaded in either order.
        for mark in range(page_index + 1):
            page.draw_circle(
                fitz.Point(mm_to_pt(183 + mark * 3), mm_to_pt(21)),
                mm_to_pt(0.8),
                color=(0, 0, 0),
                fill=(0, 0, 0),
            )
        for cell in cells:
            x, y, w, h = (cell[k] for k in ("x", "y", "w", "h"))
            page.draw_rect(
                fitz.Rect(*(mm_to_pt(v) for v in (x, y, x + w, y + h))), color=(0.81, 0.88, 0.92), width=0.35
            )
            for ly in (cell["baseline"], cell["x_height"]):
                page.draw_line(
                    (mm_to_pt(x + 0.8), mm_to_pt(ly)),
                    (mm_to_pt(x + w - 0.8), mm_to_pt(ly)),
                    color=(0.78, 0.88, 0.94),
                    width=0.4,
                )
            page.insert_text(
                (mm_to_pt(x + 1.3), mm_to_pt(y + 4.4)),
                f"{cell['char']}  {cell['variant']}",
                fontname="worksheet",
                fontsize=8,
                color=(0.25, 0.28, 0.32),
            )
    data = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return data


def _decode_images(files: list[tuple[bytes, str]]) -> list[np.ndarray]:
    pages: list[np.ndarray] = []
    for raw, filename in files:
        if not raw or len(raw) > 20 * 1024 * 1024:
            raise ValueError("Пустой файл или размер больше 20 МБ")
        if Path(filename).suffix.lower() == ".pdf":
            try:
                doc = fitz.open(stream=raw, filetype="pdf")
                if not 1 <= len(doc) <= 2:
                    raise ValueError("PDF должен содержать одну или две страницы")
                for page in doc:
                    pix = page.get_pixmap(
                        matrix=fitz.Matrix(200 / 72, 200 / 72), colorspace=fitz.csRGB, alpha=False
                    )
                    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
                    pages.append(cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))
                doc.close()
            except (RuntimeError, fitz.FileDataError) as exc:
                raise ValueError("Не удалось открыть PDF бланка") from exc
        else:
            if Path(filename).suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                raise ValueError("Поддерживаются фотографии JPG, PNG и PDF")
            img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                raise ValueError("Не удалось прочитать фото. Загрузите JPG, PNG или PDF.")
            if img.shape[0] * img.shape[1] > 40_000_000:
                raise ValueError("Слишком большое изображение; уменьшите размер фото")
            pages.append(img)
    return pages


def _rectify(image: np.ndarray, enhance: bool = False) -> tuple[np.ndarray, bool]:
    h, w = image.shape[:2]
    if min(h, w) < 300:
        raise ValueError("Фото слишком маленькое. Снимите весь бланк и четыре угловых маркера.")
    if w / 210 * 25.4 < 150:
        factor = 4 if enhance else 2
        image = cv2.resize(image, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    mask = cv2.threshold(gray, 105, 255, cv2.THRESH_BINARY_INV)[1]
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for c in contours:
        area = cv2.contourArea(c)
        if not h * w * 0.00012 < area < h * w * 0.008:
            continue
        x, y, cw, ch = cv2.boundingRect(c)
        if not 0.55 < cw / max(ch, 1) < 1.8 or area / max(cw * ch, 1) < 0.55:
            continue
        candidates.append((x + cw / 2, y + ch / 2))
    if len(candidates) < 4:
        raise ValueError("Не найдены четыре угловых маркера. Сфотографируйте весь лист без обрезки.")
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    ordered = [
        min(candidates, key=lambda p: (p[0] - x) ** 2 / w**2 + (p[1] - y) ** 2 / h**2) for x, y in corners
    ]
    if len(set(ordered)) != 4:
        raise ValueError("Не найдены четыре угловых маркера. Проверьте освещение и края листа.")
    dst = np.float32([[x * _SX, y * _SY] for x, y in _MARKERS])
    matrix = cv2.getPerspectiveTransform(np.float32(ordered), dst)
    result = cv2.warpPerspective(
        image,
        matrix,
        (_WIDTH, _HEIGHT),
        flags=cv2.INTER_LANCZOS4 if enhance else cv2.INTER_LINEAR,
        borderValue=(255, 255, 255),
    )
    result_gray = cv2.cvtColor(result, cv2.COLOR_BGR2GRAY)
    holes = []
    for x, y in _MARKERS:
        cx, cy = round(x * _SX), round(y * _SY)
        holes.append(float(np.mean(result_gray[cy - 4 : cy + 5, cx - 4 : cx + 5])))
    if max(holes) < 130:
        raise ValueError("Не распознан белый центр ориентационного маркера. Проверьте чёткость фото.")
    which = int(np.argmax(holes))
    if which not in (0, 2):
        raise ValueError("Поверните фотографию вертикально: поддерживается поворот листа на 180°.")
    if which == 2:
        result = cv2.rotate(result, cv2.ROTATE_180)
    return result, which == 2


def _page_index(image: np.ndarray) -> int:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    marks = []
    for x in (183, 186):
        cx, cy = round(x * _SX), round(21 * _SY)
        marks.append(float(np.mean(gray[cy - 3 : cy + 4, cx - 3 : cx + 4])) < 130)
    if not marks[0]:
        raise ValueError("Не удалось определить номер страницы бланка; проверьте края и качество фото.")
    return int(marks[1])


def extract_worksheet_pack(
    files: list[tuple[bytes, str]], pack_name: str, mode: WorksheetMode, enhance: bool = True
) -> dict:
    if mode not in ("compact", "full"):
        raise ValueError("Неизвестный режим бланка")
    if not files or len(files) > 2:
        raise ValueError("Выберите одну или две фотографии или PDF-файла")
    pages = _decode_images(files)
    source_dpis = [image.shape[1] * 25.4 / 210 for image in pages]
    expected = 1 if mode == "compact" else 2
    if len(pages) != expected:
        raise ValueError(f"Для этого режима нужно страниц: {expected}")
    glyphs: dict[str, list] = {}
    missing_variants: list[str] = []
    edge_clipped: list[str] = []
    rotated = 0
    components_before = components_after = 0
    tiny_before = tiny_after = 0
    rectified: dict[int, np.ndarray] = {}
    low_resolution: dict[int, bool] = {}
    for image, dpi in zip(pages, source_dpis, strict=True):
        image, was_rotated = _rectify(image, enhance=enhance and dpi < 150)
        rotated += int(was_rotated)
        number = _page_index(image)
        if number >= expected or number in rectified:
            raise ValueError("Страницы бланка повторяются или не соответствуют выбранному режиму.")
        rectified[number] = image
        low_resolution[number] = dpi < 150
    for page_index, image in sorted(rectified.items()):
        for cell in get_worksheet_layout(mode, page_index):
            x0, y0, x1, y1 = cell["write_rect"]
            x0p, y0p, x1p, y1p = round(x0 * _SX), round(y0 * _SY), round(x1 * _SX), round(y1 * _SY)
            crop = image[y0p:y1p, x0p:x1p]
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            background = cv2.GaussianBlur(gray, (0, 0), 15)
            normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
            # Blue ink is often faint on low-resolution scans. Compare Lab blue/yellow
            # chroma to the local paper instead of treating pale blue rules as writing.
            lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
            chroma = lab[:, :, 2].astype(np.float32)
            local_chroma = cv2.GaussianBlur(chroma, (0, 0), 15)
            blue = (local_chroma - chroma > 5) & (normalized < 220)
            threshold = 215 if low_resolution[page_index] else 165
            ink = ((normalized < threshold) | blue).astype(np.uint8) * 255
            if low_resolution[page_index]:

                def component_stats(mask: np.ndarray) -> tuple[int, int]:
                    _, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
                    areas = stats[1:, cv2.CC_STAT_AREA]
                    return int(np.count_nonzero(areas >= 3)), int(
                        np.count_nonzero((areas >= 3) & (areas < 16))
                    )

                before_count, before_tiny = component_stats(ink)
                components_before += before_count
                tiny_before += before_tiny
                if enhance:
                    # One-pixel gaps only at 200 DPI (~0.127 mm); never dilate a stroke in isolation.
                    ink = cv2.morphologyEx(
                        ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
                    )
                after_count, after_tiny = component_stats(ink)
                components_after += after_count
                tiny_after += after_tiny
            if np.count_nonzero(ink[:2]) + np.count_nonzero(ink[-2:]) > 2:
                edge_clipped.append(f"{cell['char']}:{cell['variant']}")
            if int(np.count_nonzero(ink)) < 6:
                missing_variants.append(f"{cell['char']}:{cell['variant']}")
                continue
            xh_px = (cell["baseline"] - cell["x_height"]) * _SY
            baseline_px = cell["baseline"] * _SY - y0p
            body, post, closed = _mask_to_normalized_strokes(ink, baseline_px, xh_px, DEFAULT_OPTIONS)
            if not body:
                missing_variants.append(f"{cell['char']}:{cell['variant']}")
                continue
            # Crop x is arbitrary whitespace; shift to a compact, natural left origin.
            x_min = min(float(st[:, 0].min()) for st in body)
            body = [st - np.asarray([x_min, 0.0]) for st in body]
            post = [st - np.asarray([x_min, 0.0]) for st in post]
            width = max(float(st[:, 0].max()) for st in body) + 0.15
            ch = cell["char"]
            a = _build_allograph(
                ch, f"worksheet_{ord(ch):04x}_{cell['variant']}", width, body, post, closed, connected=True
            )
            glyphs.setdefault(ch, []).append(a)
    if not glyphs:
        raise ValueError("В клетках не найдены чернила. Проверьте, что бланк заполнен и хорошо освещён.")
    # Substitute only wholly absent rare symbols, never fabricate an individual
    # variant or hide missing ordinary letters.
    substituted: list[str] = []
    donor = get_pack_store().get("scan_student")
    for ch in "ЪЫЬЭ%":
        if not glyphs.get(ch) and donor.glyphs.get(ch):
            glyphs[ch] = [
                a.model_copy(deep=True, update={"id": f"substituted_{ord(ch):04x}_{i}"})
                for i, a in enumerate(donor.glyphs[ch])
            ]
            substituted.append(ch)
    pack = StrokePack(
        info=PackInfo(
            pack_id="worksheet",
            name_ru=pack_name.strip() or "Мой почерк",
            pack_category="cursive",
            builtin=False,
            connected=True,
            source_format="worksheet",
            license="User handwriting",
            tags=["user", "worksheet"],
        ),
        glyphs=glyphs,
    )
    remove_micro_fragments(pack)
    pack = _finalize_pack(pack)
    source_bytes = b"".join(raw for raw, _ in files)
    if enhance and min(source_dpis) < 150:
        source_bytes += b"\0worksheet-enhance-v1"
    stored = get_pack_store().put_user_pack(pack, source_bytes=source_bytes)
    clear_hybrid_cache()
    from backend.app.services.handwriting.registry import get_profile_registry

    get_profile_registry().invalidate_fingerprint_cache()
    profile = HandwritingProfile(
        id="worksheet-preview",
        name=stored.info.name_ru,
        seed=4242,
        base_pack_id=stored.info.pack_id,
        style=StyleParams(),
        pen_width_mm=0.225,
        ink_color="#28429C",
        ink_opacity=0.88,
    )
    req = RenderTextRequest(
        profile_id=profile.id,
        text="предназначена для скашивания",
        baseline_y_mm=5.5,
        max_width_mm=170,
        ink_color="#28429C",
        pen_width_mm=0.225,
        ink_opacity=0.88,
    )
    preview = get_synthesizer().render(profile, req)
    expected_chars = CYR_LOWER + CYR_UPPER + "0123456789" + _SIGNS
    missing = [ch for ch in expected_chars if not stored.glyphs.get(ch)]
    missing_lower = [ch for ch in CYR_LOWER if not stored.glyphs.get(ch)]
    cyrillic = CYR_LOWER + CYR_UPPER
    covered = sum(bool(stored.glyphs.get(ch)) for ch in cyrillic)
    warnings = ["Проверьте читаемость извлечённых букв и разрешение фотографии."]
    if min(source_dpis) < 150:
        warnings.append(
            f"Фото низкого разрешения (~{min(source_dpis):.0f} DPI) — возможны рваные буквы; "
            "для лучшего результата переснимите в 300 DPI."
        )
    if enhance and min(source_dpis) < 150:
        warnings.append(
            "Программное улучшение не восстанавливает отсутствующие детали; проверьте буквы и диакритику."
        )
    if substituted:
        warnings.append("Из scan_student подставлены отсутствующие знаки: " + ", ".join(substituted))
    if missing_variants:
        warnings.append("Не извлечены варианты клеток: " + ", ".join(missing_variants))
    if edge_clipped:
        warnings.append("Чернила у края зоны письма, возможна обрезка: " + ", ".join(edge_clipped))
    if missing_lower:
        warnings.append("Не заполнены строчные буквы: " + ", ".join(missing_lower))
    return {
        "pack_id": stored.info.pack_id,
        "extracted_chars": len(stored.glyphs) - len(substituted),
        "extracted_variants": sum(len(a) for ch, a in stored.glyphs.items() if ch not in substituted),
        "total_variants": sum(len(a) for a in stored.glyphs.values()),
        "cyrillic_coverage_pct": round(100 * covered / len(cyrillic), 1),
        "missing_chars": missing,
        "missing_variants": missing_variants,
        "edge_clipped": edge_clipped,
        "substituted": substituted,
        "estimated_dpi": [round(dpi) for dpi in source_dpis],
        "enhanced": enhance and min(source_dpis) < 150,
        "ink_components_before": components_before,
        "ink_components_after": components_after,
        "micro_components_before": tiny_before,
        "micro_components_after": tiny_after,
        "warnings": warnings,
        "rotated_pages": rotated,
        "preview": preview.model_dump(mode="json"),
    }
