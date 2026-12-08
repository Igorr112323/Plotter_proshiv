"""Render Stage 6B audit using real measured candidates and the real PDF."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from render_handwriting_audit import Labels  # noqa: E402

from backend.app.handwriting.photo_matcher import (  # noqa: E402
    clone_style_from_photo,
    decode_photo,
    extract_photo_style_features,
    match_saved_profiles,
    render_reference,
)
from backend.app.services.handwriting.models import HandwritingProfile, StyleParams  # noqa: E402
from backend.app.services.handwriting.registry import ProfileRegistry  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory() as temp:
        reg = ProfileRegistry(Path(temp) / "profiles.db")
        profiles = []
        for i, (slant, aspect, height, hurry) in enumerate(
            [
                (-5, 0.7, 1.5, 0.1),
                (2, 0.8, 2, 0.3),
                (8, 1, 2.4, 0.5),
                (15, 1.2, 3, 0.7),
                (22, 1.3, 1.7, 0.9),
                (28, 0.9, 2.8, 0.2),
            ]
        ):
            p = HandwritingProfile(
                id=str(i),
                name=f"Профиль {i + 1}",
                seed=123 + i,
                status="committed",
                base_pack_id="scan_student",
                style=StyleParams(slant_deg=slant, aspect_ratio=aspect, x_height_mm=height, hurry=hurry),
            )
            reg._save(p)
            profiles.append(p)
        raw, _ = render_reference(profiles[2])
        img = decode_photo(raw)
        h, w = img.shape[:2]
        img = cv2.warpAffine(
            img, cv2.getRotationMatrix2D((w / 2, h / 2), 3, 1), (w, h), borderValue=(255, 255, 255)
        )
        img = np.uint8(
            np.clip(
                img * np.linspace(0.65, 1, w)[None, :, None]
                + np.random.default_rng(1).normal(0, 1, img.shape),
                0,
                255,
            )
        )
        img = cv2.GaussianBlur(img, (3, 3), 0.6)
        _, enc = cv2.imencode(".png", img)
        result = match_saved_profiles(extract_photo_style_features(enc.tobytes()), reg)
        real = extract_photo_style_features((ROOT / "samples/filled.pdf").read_bytes())
        clone = clone_style_from_photo(real, "Клон манеры", reg, "scan_student")
        clone_img = decode_photo(render_reference(reg.get(clone["profile"]["id"]))[0])
        canvas = np.full((900, 1920, 3), 246, np.uint8)
        labels = Labels(1920, 900)
        labels.text((30, 20), "Этап 6B · сравнение геометрии почерка", 26)
        labels.text((30, 75), "Синтетическое фото · тень и поворот 3°", 20)
        labels.text((660, 75), "Три найденных профиля · эвристическое сходство", 20)
        labels.text((1290, 75), "Манера с реального samples/filled.pdf", 20)
        canvas[125:210, 30:630] = cv2.resize(img, (600, 85))
        labels.text((30, 240), "Целевой профиль: Профиль 3", 18)
        labels.text((30, 275), f"Наклон: {result['features']['slant_deg']:.1f}°", 18)
        for i, c in enumerate(result["candidates"]):
            y = 125 + i * 180
            labels.text((660, y), f"{i + 1}. {c['name']} — {c['confidence_pct']:.1f}%", 20)
            sample = decode_photo(render_reference(reg.get(c["profile_id"]))[0])
            canvas[y + 40 : y + 110, 660:1260] = cv2.resize(sample, (600, 70))
        labels.text((1290, 125), f"Наклон в скане: {real['slant_deg']:.1f}°", 18)
        canvas[170:240, 1290:1890] = cv2.resize(clone_img, (600, 70))
        labels.text((1290, 280), "База: scan_student · перо 0,225 мм", 18)
        labels.text((1290, 315), "Клонируется манера, не формы букв.", 17)
        labels.text((30, 820), "Перо #28429C · α=0,88. Проценты не являются вероятностью идентификации.", 19)
        labels.save(canvas, ROOT / "docs/previews/audit_photo_matcher.png")
        print([(c["name"], c["confidence_pct"]) for c in result["candidates"]])
        reg.close()


if __name__ == "__main__":
    main()
