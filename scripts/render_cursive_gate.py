"""Render the two built-in cursive bases for manual Stage 4.6 inspection."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from render_handwriting_audit import Labels  # noqa: E402

from backend.app.services.handwriting.models import (  # noqa: E402
    GenerateProfileRequest,
    ProfilePatchRequest,
    RenderTextRequest,
    StyleParams,
)
from backend.app.services.handwriting.pdf_ink import extract_pdf_ink_style  # noqa: E402
from backend.app.services.handwriting.raster_ink import draw_physical_ink  # noqa: E402
from backend.app.services.handwriting.registry import ProfileRegistry  # noqa: E402
from backend.app.services.handwriting.synthesizer import get_synthesizer  # noqa: E402


def main() -> None:
    style = extract_pdf_ink_style(ROOT / "samples" / "filled.pdf")
    scale = 10.0
    width, height = 2200, 1420
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    labels = Labels(width, height)
    labels.text((30, 12), "Этап 4.6 — предварительная проверка баз: пропись и сканы", 27)
    labels.text(
        (30, 50),
        f"Одно перо PDF: {style.pen_width_mm:.3f} мм · {style.ink_color} · α={style.ink_opacity}",
        18,
    )
    rows = [
        " ".join("абвгдеёжзийклмнопрстуфхцчшщъыьэюя"),
        " ".join("АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"),
        "0123456789",
        "предназначена для скашивания высокоурожайных и полеглых трав,",
        "а также мелкого кустарника с укладкой скошенной массы в прокос.",
    ]
    with tempfile.TemporaryDirectory(prefix="inkflow-cursive-gate-") as tmp:
        reg = ProfileRegistry(Path(tmp) / "profiles.db")
        synth = get_synthesizer()
        for index, pack_id in enumerate(("propis", "scan_student")):
            profile = reg.generate(GenerateProfileRequest(seed=2020 + index, candidates=32)).profile
            profile = reg.patch(
                profile.id,
                ProfilePatchRequest(
                    base_pack_id=pack_id,
                    donor_pack_ids=[],
                    hybrid_mix=[],
                    personal_letter_bias={},
                    style=StyleParams(
                        x_height_mm=2.0, slant_deg=12, aspect_ratio=1.0, connectivity=0.75
                    ).model_dump(),
                ),
            )
            assert profile is not None
            top = 105 + index * 545
            labels.text((30, top), f"{pack_id} — без гибридизации", 23)
            for row_i, text in enumerate(rows):
                base_px = top + 97 + row_i * 89
                cv2.line(image, (30, base_px + 2), (width - 30, base_px + 2), (228, 228, 228), 1)
                result = synth.render(
                    profile,
                    RenderTextRequest(
                        profile_id=profile.id,
                        text=text,
                        x_mm=5,
                        baseline_y_mm=base_px / scale,
                        max_width_mm=(width - 100) / scale,
                        line_pitch_mm=8,
                        max_lines=1,
                        ink_color=style.ink_color,
                        pen_width_mm=style.pen_width_mm,
                        ink_opacity=style.ink_opacity,
                    ),
                    seed_salt=row_i * 101,
                )
                if result.truncated or result.missing_chars:
                    raise RuntimeError(
                        f"{pack_id}: {text}: truncated={result.truncated}, missing={result.missing_chars}"
                    )
                color = tuple(bytes.fromhex(style.ink_color[1:])[::-1])
                draw_physical_ink(
                    image,
                    result.strokes_mm,
                    px_per_mm=scale,
                    color=color,
                    width_mm=style.pen_width_mm,
                    opacity=style.ink_opacity,
                )
        reg.close()
    labels.text((30, 1205), "Отклонены: Miama — нет кириллицы; Chancery — печатные формы;", 19)
    labels.text(
        (30, 1235),
        "Marck Script и Pecita — грязная скелетизация; Wikimedia — нужна реконструкция цепочек.",
        19,
    )
    labels.text((30, 1280), "Предварительный аудит: качество глифов и связок требует проверки.", 19)
    target = ROOT / "docs" / "previews" / "audit_v2_all_cursive_bases.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    labels.save(image, target)
    print(target)


if __name__ == "__main__":
    main()
