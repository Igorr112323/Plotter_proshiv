"""Experimental image preparation for the Stage 6B photo matcher.

The mask is only an input to a future matcher: it does not identify writers.
"""

from __future__ import annotations

import itertools

import cv2
import fitz
import numpy as np

_MAX_BYTES = 20 * 1024 * 1024
_MAX_PIXELS = 40_000_000


def decode_photo(data: bytes) -> np.ndarray:
    """Decode an image or the first page of a PDF as BGR at approximately 200 DPI."""
    if not data or len(data) > _MAX_BYTES:
        raise ValueError("Файл пуст или превышает 20 МБ")
    if data.startswith(b"%PDF-"):
        try:
            with fitz.open(stream=data, filetype="pdf") as doc:
                if not len(doc):
                    raise ValueError("PDF не содержит страниц")
                page = doc[0]
                scale = 200 / 72
                if page.rect.width * page.rect.height * scale**2 > _MAX_PIXELS:
                    raise ValueError("Страница PDF слишком большая")
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
                rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
                return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        except (RuntimeError, fitz.FileDataError) as exc:
            raise ValueError("Не удалось прочитать PDF") from exc
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Не удалось прочитать изображение; выберите JPG, PNG или PDF")
    if image.shape[0] * image.shape[1] > _MAX_PIXELS:
        raise ValueError("Изображение слишком большое")
    return image


def extract_ink_mask(image: np.ndarray) -> tuple[np.ndarray, str]:
    """Separate blue ink where present; use locally normalized dark ink otherwise.

    Black-only scans cannot reliably distinguish handwriting from print, so callers
    must not treat the fallback as a handwriting classifier.
    """
    if image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("Неверный формат изображения")
    b, g, r = cv2.split(image)
    blue = (
        (b.astype(np.int16) - r.astype(np.int16) >= 18)
        & (b.astype(np.int16) - g.astype(np.int16) >= 5)
        & (r < 210)
    )
    if np.count_nonzero(blue) >= 100:
        mask = blue.astype(np.uint8) * 255
        kind = "blue"
    else:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        background = cv2.GaussianBlur(gray, (0, 0), 15)
        normalized = cv2.divide(gray, np.maximum(background, 1), scale=255)
        mask = (normalized < 165).astype(np.uint8) * 255
        kind = "dark"
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = np.zeros(n, dtype=np.uint8)
    for i in range(1, n):
        _, _, w, h, area = stats[i]
        if area >= 3 and w < image.shape[1] * 0.8 and h < image.shape[0] * 0.8:
            keep[i] = 255
    mask = keep[labels]
    if np.count_nonzero(mask) < 100 or np.count_nonzero(keep) < 3:
        raise ValueError("Слишком мало чернил: загрузите чёткий фрагмент с несколькими словами")
    return mask, kind


DARK_WARNING = (
    "Синие чернила не найдены — использован режим тёмного текста; "
    "для лучшей точности сфотографируйте рукописную строку без печатного текста."
)


def extract_photo_style_features(image_bytes: bytes) -> dict:
    """Measure approximate image-space handwriting traits, not writer identity."""
    from skimage.morphology import skeletonize

    image = decode_photo(image_bytes)
    # Avoid a large full-page skeleton and keep all measures relative to component height.
    scale = min(1.0, 1800 / max(image.shape[:2]))
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    mask, kind = extract_ink_mask(image)
    lines = cv2.HoughLinesP(
        mask, 1, np.pi / 720, threshold=45, minLineLength=max(40, mask.shape[1] // 12), maxLineGap=10
    )
    angles = []
    if lines is not None:
        for x1, y1, x2, y2 in lines[:, 0]:
            a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
            if abs(a) <= 10:
                angles.append(float(a))
    skew = float(np.median(angles)) if len(angles) >= 3 else 0.0
    if abs(skew) > 0.2:
        h, w = mask.shape
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), skew, 1)
        mask = cv2.warpAffine(mask, matrix, (w, h), flags=cv2.INTER_NEAREST)
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    boxes = [s for s in stats[1:n] if s[4] >= 5 and s[3] >= 3 and s[2] < mask.shape[1] * 0.5]
    if len(boxes) < 3:
        raise ValueError("Слишком мало разборчивых штрихов; загрузите несколько рукописных слов")
    heights = np.asarray([s[3] for s in boxes], dtype=float)
    xh = max(float(np.median(heights)), 1.0)
    boxes = [s for s in boxes if s[3] >= xh * 0.25 and s[3] <= xh * 5]
    heights = np.asarray([s[3] for s in boxes], dtype=float)
    widths = np.asarray([s[2] for s in boxes], dtype=float)
    xh = max(float(np.median(heights)), 1.0)
    skel = skeletonize(mask > 0)
    # Local skeleton structure tensor estimates stroke directions, including curved strokes.
    f = skel.astype(np.float32)
    dx = cv2.Sobel(f, cv2.CV_32F, 1, 0, ksize=3)
    dy = cv2.Sobel(f, cv2.CV_32F, 0, 1, ksize=3)
    k = max(3, int(xh / 3) | 1)
    xx = cv2.boxFilter(dx * dx, -1, (k, k))
    yy = cv2.boxFilter(dy * dy, -1, (k, k))
    xy = cv2.boxFilter(dx * dy, -1, (k, k))
    theta = 0.5 * np.arctan2(2 * xy, xx - yy) + np.pi / 2
    angle = (np.degrees(theta) + 90) % 180 - 90
    vals = angle[skel & ((xx + yy) > 0.02)]
    hist, _edges = np.histogram(vals, bins=12, range=(-90, 90))
    hist = hist.astype(float) / max(1, hist.sum())
    # Angle measured clockwise from vertical; positive = right-leaning.
    vertical = vals[np.abs(vals) > 45]
    slants = 90 - np.abs(vertical)
    slants *= -np.sign(vertical)
    slant = float(np.median(slants)) if len(slants) else 0.0
    count_neighbors = cv2.filter2D(skel.astype(np.uint8), cv2.CV_16U, np.ones((3, 3), np.uint8)) - skel
    angularity = float(np.mean(count_neighbors[skel] >= 3)) if np.any(skel) else 0.0
    ordered = sorted(boxes, key=lambda s: (int(s[1] / max(xh * 2, 1)), s[0]))
    gaps = [
        max(0, b[0] - (a[0] + a[2])) / xh
        for a, b in itertools.pairwise(ordered)
        if abs(int(a[1]) - int(b[1])) < xh
    ]
    bottoms = np.asarray([s[1] + s[3] for s in boxes], float)
    # Baseline dispersion estimated locally in horizontal strips, not across page rows.
    groups = {}
    for b in boxes:
        groups.setdefault(round((b[1] + b[3]) / (xh * 2)), []).append(b[1] + b[3])
    jitters = [np.std(v) / xh for v in groups.values() if len(v) >= 3]
    features = {
        "slant_deg": round(slant, 2),
        "angle_histogram": hist.round(4).tolist(),
        "x_height_px": round(xh / scale, 2),
        "ascender_ratio": float(np.percentile(heights, 90) / xh),
        "descender_ratio": float(np.percentile(heights, 75) / xh),
        "aspect_ratio": float(np.median(widths / np.maximum(heights, 1))),
        "ink_density": float(np.count_nonzero(mask) / max(1, sum(s[2] * s[3] for s in boxes))),
        "size_cv": float(np.std(heights) / max(np.mean(heights), 1)),
        "baseline_jitter": float(np.median(jitters)) if jitters else float(np.std(bottoms) / max(xh, 1)),
        "angularity": angularity,
        "spacing_ratio": float(np.median(gaps)) if gaps else 0.0,
        "deskew_deg": round(skew, 2),
        "ink_kind": kind,
        "warnings": [DARK_WARNING] if kind == "dark" else [],
    }
    features["style_descriptor"] = [
        *features["angle_histogram"],
        *[
            round(float(features[k]), 4)
            for k in (
                "ascender_ratio",
                "descender_ratio",
                "aspect_ratio",
                "ink_density",
                "size_cv",
                "baseline_jitter",
                "angularity",
                "spacing_ratio",
            )
        ],
    ]
    return features


def render_reference(profile):
    """Render a fixed phrase using the same image pipeline as a user photograph."""
    from backend.app.services.handwriting.models import RenderTextRequest
    from backend.app.services.handwriting.raster_ink import draw_physical_ink
    from backend.app.services.handwriting.synthesizer import get_synthesizer

    result = get_synthesizer().render(
        profile,
        RenderTextRequest(
            profile_id=profile.id,
            text="предназначена для скашивания высокоурожайных трав",
            x_mm=3,
            baseline_y_mm=8,
            max_width_mm=110,
            max_lines=1,
            pen_width_mm=0.225,
            ink_color="#28429C",
            ink_opacity=0.88,
        ),
    )
    image = np.full((160, 1150, 3), 255, np.uint8)
    draw_physical_ink(
        image, result.strokes_mm, px_per_mm=10, color=(156, 66, 40), width_mm=0.225, opacity=0.88
    )
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("Не удалось построить эталон почерка")
    return encoded.tobytes(), result.svg


# Key includes the complete profile, so edits do not leave stale descriptors.
_photo_cache: dict[str, tuple[dict, str]] = {}


def match_saved_profiles(features: dict, registry, top_k: int = 3) -> dict:
    import hashlib
    import math

    candidates = []
    for profile in registry.list_profiles(status="committed", limit=10000).profiles:
        key = hashlib.sha256(profile.model_dump_json().encode()).hexdigest()
        if key not in _photo_cache:
            try:
                raw, svg = render_reference(profile)
                reference = extract_photo_style_features(raw)
            except ValueError:
                continue
            if len(_photo_cache) >= 512:
                _photo_cache.pop(next(iter(_photo_cache)))
            _photo_cache[key] = (reference, svg)
        ref, svg = _photo_cache[key]
        a = np.asarray(features["angle_histogram"])
        b = np.asarray(ref["angle_histogram"])
        angle_dist = float(np.sum(np.abs(a - b)))
        terms = [
            abs(np.log((float(features[k]) + 0.1) / (float(ref[k]) + 0.1)))
            for k in ("aspect_ratio", "ink_density", "size_cv", "angularity", "spacing_ratio")
        ]
        distance = 0.65 * angle_dist + 0.35 * float(np.mean(terms))
        score = round(100 * math.exp(-distance), 1)
        status = "possible_match" if score >= 72 else "unknown"
        candidates.append(
            {
                "profile_id": profile.id,
                "name": profile.name,
                "base_pack_id": profile.base_pack_id,
                "confidence_pct": score,
                "status": status,
                "explanation": "Оценка сходства ориентации штрихов и пропорций; не подтверждает личность.",
                "preview_svg": svg,
            }
        )
    candidates.sort(key=lambda x: x["confidence_pct"], reverse=True)
    candidates = candidates[: max(1, min(int(top_k), 3))]
    return {
        "features": features,
        "status": candidates[0]["status"] if candidates else "unknown",
        "candidates": candidates,
        "warnings": [
            *features.get("warnings", []),
            "Процент — эвристическая оценка геометрического сходства, не вероятность идентификации.",
        ],
    }


def clone_style_from_photo(features: dict, name: str, registry, base_pack_id: str | None = None) -> dict:
    import uuid

    from backend.app.services.handwriting.models import HandwritingProfile, StyleParams
    from backend.app.services.handwriting.pack_store import get_pack_store
    from backend.app.services.handwriting.registry import encode_feature_vector

    if not name.strip():
        raise ValueError("Укажите название почерка")
    if base_pack_id:
        try:
            get_pack_store().get(base_pack_id)
        except (FileNotFoundError, ValueError) as exc:
            raise ValueError("Выбранная база почерка не найдена") from exc
    clamp = lambda value, lo, hi: max(lo, min(hi, float(value)))  # noqa: E731
    style = StyleParams(
        slant_deg=clamp(features["slant_deg"], -6, 28),
        x_height_mm=2.05,
        aspect_ratio=clamp(features["aspect_ratio"] * 0.7, 0.7, 1.35),
        hurry=clamp(features["angularity"] * 2, 0, 1),
        size_jitter=clamp(features["size_cv"] * 0.1, 0, 0.12),
        baseline_jitter=clamp(features["baseline_jitter"] * 0.15, 0, 0.4),
        letter_spacing=clamp(features["spacing_ratio"] * 0.2, -0.05, 0.45),
        roundness=clamp(1 - features["angularity"] * 2, 0, 1),
    )
    p = HandwritingProfile(
        id="photo_" + uuid.uuid4().hex,
        name=name.strip()[:120],
        seed=uuid.uuid4().int % 2147483647,
        status="committed",
        style=style,
        base_pack_id=base_pack_id or "",
        ink_color="#28429C",
        pen_width_mm=0.225,
        pen_preset="pdf_ballpoint",
        ink_opacity=0.88,
        feature_vector=encode_feature_vector(style),
        notes="Клонирована манера поверх выбранной базы; для точных форм букв заполните бланк A4.",
    )
    _, svg = render_reference(p)
    registry._save(p)
    return {
        "profile": p.model_dump(mode="json"),
        "preview_svg": svg,
        "warnings": [
            p.notes,
            "Физический масштаб фото неизвестен: высота письма установлена в 2,05 мм.",
            *features.get("warnings", []),
        ],
    }
