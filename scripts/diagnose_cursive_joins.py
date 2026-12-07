"""Diagnose planned and physical breaks on the KRN phrase; no user data is touched."""

from __future__ import annotations

import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from render_v2_audit import KRN_SENTENCE  # noqa: E402

from backend.app.services.handwriting.human_kinematics import resolve_fatigue  # noqa: E402
from backend.app.services.handwriting.hybrid import resolve_profile_pack  # noqa: E402
from backend.app.services.handwriting.models import (  # noqa: E402
    AnchorType,
    GenerateProfileRequest,
    ProfilePatchRequest,
    RenderTextRequest,
)
from backend.app.services.handwriting.noise import contextual_seed  # noqa: E402
from backend.app.services.handwriting.pack_store import get_pack_store  # noqa: E402
from backend.app.services.handwriting.registry import ProfileRegistry  # noqa: E402
from backend.app.services.handwriting.synth_pack import (  # noqa: E402
    PackTextRenderer,
    _physical_copybook_path,
    _physical_scan_path,
    measure_stroke_continuity,
)


def reason(a, b, renderer: PackTextRenderer) -> str:
    if b.connect_from_prev:
        threshold = 0.07 * renderer.style.x_height_mm
        last_body = a.allo.strokes[0] if _physical_scan_path(a.allo) else a.allo.strokes[-1]
        prev_end = renderer._pt_local(a, last_body[-1])
        prev_anchor = renderer._pt_local(a, a.allo.exit)
        next_start = renderer._pt_local(b, b.allo.strokes[0][0])
        next_anchor = renderer._pt_local(b, b.allo.entry)
        import math

        exit_gap, entry_gap = math.dist(prev_end, prev_anchor), math.dist(next_start, next_anchor)
        if exit_gap > threshold and entry_gap > threshold:
            return f"эмиссия: несовпадение выхода {exit_gap:.2f} мм и входа {entry_gap:.2f} мм"
        if exit_gap > threshold:
            return f"эмиссия: выход вне последнего штриха ({exit_gap:.2f} мм)"
        if entry_gap > threshold:
            return f"эмиссия: вход вне первого штриха ({entry_gap:.2f} мм)"
        return "эмиссия: фрагментация/смена открытой цепи"
    if b.break_reason == "wrist_chunk":
        return "планирование: осознанный отрыв после порции 4–7 букв"
    if not (a.allo.ligature_allowed and b.allo.ligature_allowed):
        return "планирование: лигатура запрещена метаданными"
    if (
        renderer.pack.info.pack_category == "cursive"
        and a.ch in "абвгдеёзийклмнопрстуцыьэюя"
        and b.ch in "абвгдеёзийклмнопрстуцыьэюя"
        and _physical_copybook_path(a.allo)
        and _physical_copybook_path(b.allo)
    ):
        return "планирование: вероятностный отрыв для физической propis-пары"
    if a.allo.exit_type == AnchorType.NONE or b.allo.entry_type == AnchorType.NONE:
        return "планирование: отсутствует тип якоря"
    if b.allo.entry_type == AnchorType.TOP:
        return "планирование: запрещён верхний вход TOP"
    pw, cw = max(0.1, a.max_x_norm - a.min_x_norm), max(0.1, b.max_x_norm - b.min_x_norm)
    ex = (a.allo.exit[0] - a.min_x_norm) / pw
    en = (b.allo.entry[0] - b.min_x_norm) / cw
    ex_min = 0.48 if a.allo.exit_type == AnchorType.UPPER else 0.72
    en_max = 0.50 if b.allo.entry_type == AnchorType.UPPER else 0.34
    if ex < ex_min or en > en_max:
        return f"планирование: фильтр края (выход {ex:.2f}/{ex_min:.2f}, вход {en:.2f}/{en_max:.2f})"
    return "планирование: вероятностный отрыв"


def main() -> None:
    specs = [
        ("school", "propis", []),
        ("compact", "scan_student", []),
        ("angular", "propis", ["scan_student"]),
        ("wide_sweeping", "scan_student", ["propis"]),
    ]
    with tempfile.TemporaryDirectory(prefix="cursive-diagnosis-") as tmp:
        reg = ProfileRegistry(Path(tmp) / "profiles.db")
        for idx, (arch, base, donors) in enumerate(specs):
            p = reg.generate(
                GenerateProfileRequest(archetype=arch, seed=4100 + idx * 97, candidates=96)
            ).profile
            p = reg.patch(
                p.id,
                ProfilePatchRequest(
                    base_pack_id=base,
                    donor_pack_ids=donors,
                    hybrid_mix=[0.35] if donors else [],
                    personal_letter_bias={},
                ),
            )
            assert p is not None
            p = reg.commit(p.id) or p
            r = PackTextRenderer(resolve_profile_pack(p, get_pack_store()), p)
            seed_salt = idx * 13
            audit: list[tuple[str, list[set[int]]]] = []
            response = r.render(
                RenderTextRequest(
                    profile_id=p.id,
                    text=KRN_SENTENCE,
                    x_mm=1.2,
                    baseline_y_mm=6.0,
                    max_width_mm=(1704 - 28) / 8.4 - 2.4,
                    line_pitch_mm=5.69,
                    max_lines=3,
                ),
                seed_salt=seed_salt,
                stroke_audit=audit,
            )
            fat = resolve_fatigue(p.style, 0.55, contextual_seed(p.seed, 0, 0xF47))
            words = [
                w
                for line in r.plan_words(
                    KRN_SENTENCE, page_index=0, seed_salt=seed_salt, fatigue=fat, missing=set()
                )
                for w in line
            ]
            assert len(words) == len(audit) and sum(len(x[1]) for x in audit) == len(response.strokes_mm)
            counts: Counter[tuple[str, str]] = Counter()
            for word, (text, owners) in zip(words, audit, strict=True):
                assert text == "".join(c.ch for c in word.chars)
                for i in range(len(text) - 1):
                    if not (text[i].islower() and text[i + 1].islower()):
                        continue
                    if not any(i in o and i + 1 in o for o in owners):
                        counts[(text[i : i + 2], reason(word.chars[i], word.chars[i + 1], r))] += 1
            ratio, letters_per_path = measure_stroke_continuity(audit)
            print(
                f"\n{idx + 1}: {arch} ({base}+{donors}) ratio={ratio:.1%}, "
                f"букв/штрих={letters_per_path:.3f}, штрихов тела/букву={1 / letters_per_path:.3f}"
            )
            for (pair, why), n in counts.most_common(10):
                print(f"  {pair} ×{n}: {why}")
        reg.close()


if __name__ == "__main__":
    main()
