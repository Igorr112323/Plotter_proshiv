"""Stage 4.5 visual audit: 3 PNG sheets in docs/previews/ for critical human eye inspection.

  1. audit_v2_5_profiles.png   — 5 generated v2 «people» (5 archetypes, real pen presets, AR(1) stats,
                                 repeated-pair torture row «нн мм сс 11 … скошенной сумма россия 111»)
  2. audit_v2_vs_original.png  — Original KRN scan vs Stage 3 procedural v1 vs Stage 4.5 v2 (zooms)
  3. audit_v2_full_page.png    — Full A4 KRN-2.1 blank + 28 Stage 4 pipeline blocks in v2 + 3 detail zooms

Runs inside a temporary INKFLOW_DATA_DIR (never touches user profiles/projects).
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from render_handwriting_audit import Labels  # noqa: E402
from render_stage4_audit import _crop_rgb, _finish, _load_blank_rgb, _paste  # noqa: E402

OUT_DIR = ROOT / "docs" / "previews"

KRN_SENTENCE = (
    "предназначена для скашивания высокоурожайных и полеглых трав, "
    "а также мелкого кустарника с укладкой скошенной массы в прокос."
)
REPEAT_TORTURE = "нн мм сс 11 — скошенной сумма россия 111 — ам-ал-им-оя-шл — ВОМ 540 об/мин, 2,1 кг"


def hex_to_bgr(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16))


def draw_pen(
    img: np.ndarray,
    strokes: list[list[tuple[float, float]]],
    *,
    px_per_mm: float,
    box_mm: tuple[float, float, float, float],
    ink_color: str = "#28429C",
    width_mm: float = 0.225,
    opacity: float = 0.88,
) -> None:
    """Anti-aliased physical pen rendering honoring tip width (mm) and ink opacity."""
    from backend.app.services.handwriting.raster_ink import draw_physical_ink

    draw_physical_ink(
        img,
        strokes,
        px_per_mm=px_per_mm,
        ox_px=-box_mm[0] * px_per_mm,
        oy_px=-box_mm[1] * px_per_mm,
        color=hex_to_bgr(ink_color),
        width_mm=width_mm,
        opacity=opacity,
    )


def blank_with_pen(
    blank_rgb: np.ndarray,
    blank_s: float,
    box_mm: tuple[float, float, float, float],
    px_mm: float,
    strokes: list[list[tuple[float, float]]],
    *,
    ink_color: str = "#28429C",
    width_mm: float = 0.225,
    opacity: float = 0.88,
) -> np.ndarray:
    img = _crop_rgb(blank_rgb, box_mm, blank_s, px_mm)
    draw_pen(
        img,
        strokes,
        px_per_mm=px_mm,
        box_mm=box_mm,
        ink_color=ink_color,
        width_mm=width_mm,
        opacity=opacity,
    )
    return img


def paper_strip(
    width_px: int,
    height_px: int,
    lines: list,
    strokes: list[list[tuple[float, float]]],
    *,
    px_mm: float,
    ink_color: str,
    width_mm: float,
    opacity: float,
    float_mm: float = 0.15,
) -> np.ndarray:
    img = np.full((height_px, width_px, 3), 255, np.uint8)
    # Lined paper rules + subtle target-baseline ticks
    for ln in lines:
        ry = round((ln.baseline_y_mm + float_mm) * px_mm)
        by = round(ln.baseline_y_mm * px_mm)
        if 0 <= ry < height_px:
            thick = max(1, round(0.16 * px_mm))
            cv2.line(img, (8, ry), (width_px - 8, ry), (228, 218, 200), thick, cv2.LINE_AA)
        if 0 <= by < height_px:
            for gx in range(10, width_px - 10, 14):
                cv2.line(img, (gx, by), (gx + 5, by), (242, 215, 190), 1, cv2.LINE_AA)
    draw_pen(
        img,
        strokes,
        px_per_mm=px_mm,
        box_mm=(0.0, 0.0, width_px / px_mm, height_px / px_mm),
        ink_color=ink_color,
        width_mm=width_mm,
        opacity=opacity,
    )
    return img


def _kinematic_stats(profile, pack, text: str) -> tuple[float, float]:
    from backend.app.services.handwriting.human_kinematics import resolve_fatigue
    from backend.app.services.handwriting.synth_pack import PackTextRenderer

    r = PackTextRenderer(pack, profile)
    plans = r.plan_words(
        text,
        page_index=0,
        seed_salt=5,
        fatigue=resolve_fatigue(profile.style, 0.3, 11),
        missing=set(),
    )
    chars = [pc for ln in plans for wp in ln for pc in wp.chars if pc.ch.isalpha() and pc.ch.islower()]
    sizes = np.asarray([pc.sy / profile.style.x_height_mm for pc in chars], dtype=np.float64)
    if sizes.size < 4:
        return 0.0, 0.0
    rms = float(np.std(sizes)) * 100.0
    ac1 = float(np.corrcoef(sizes[:-1], sizes[1:])[0, 1])
    return rms, ac1


# ---------------------------------------------------------------------------
# 1. Five generated v2 people + repeated-pair torture test
# ---------------------------------------------------------------------------


def audit_5_profiles(reg) -> dict:
    from backend.app.services.handwriting.hybrid import resolve_profile_pack
    from backend.app.services.handwriting.models import (
        CommitProfileRequest,
        GenerateProfileRequest,
        ProfilePatchRequest,
        RenderTextRequest,
    )
    from backend.app.services.handwriting.pack_store import get_pack_store
    from backend.app.services.handwriting.synth_pack import PackTextRenderer, measure_stroke_continuity

    store = get_pack_store()
    pen_choices = [("pdf_ballpoint", "#28429C")] * 5
    pack_choices = [
        ("propis", []),
        ("scan_student", []),
        ("propis", ["scan_student"]),
        ("scan_student", ["propis"]),
        ("propis", ["scan_student"]),
    ]
    archetypes = ["school", "compact", "angular", "wide_sweeping", "fast_note"]
    margin, w = 28, 1760
    canvas = np.full((2350, w, 3), 242, np.uint8)
    labels = Labels(w, canvas.shape[0])
    labels.text(
        (margin, 14),
        "Этап 4.6 — 5 предварительных прописных профилей (propis и scan_student)",
        26,
    )
    labels.text(
        (margin, 48),
        "Каждая генерация: 96 кандидатов LHS + Farthest-Point по 38D стилю + 37D привычкам — "
        "линейка КРН 5,69 мм — посадка +0,15 мм",
        15,
        (70, 70, 78),
    )
    y = 82
    px_mm = 8.4
    strip_w = w - 2 * margin
    records = []
    for idx, (arch, (pen_id, color)) in enumerate(zip(archetypes, pen_choices, strict=True)):
        t0 = time.perf_counter()
        gen = reg.generate(GenerateProfileRequest(archetype=arch, seed=4100 + idx * 97, candidates=96))
        gen_ms = (time.perf_counter() - t0) * 1000.0
        p = reg.patch(
            gen.profile.id,
            ProfilePatchRequest(
                pen_preset=pen_id,
                ink_color=color,
                pen_width_mm=0.225,
                base_pack_id=pack_choices[idx][0],
                donor_pack_ids=pack_choices[idx][1],
                hybrid_mix=[0.35] if pack_choices[idx][1] else [],
                personal_letter_bias={},
            ),
        )
        assert p is not None
        p = reg.commit(p.id, CommitProfileRequest(project_name="audit-v2", action="save")) or p
        pack = resolve_profile_pack(p, store)
        base_name = (
            store.get(p.base_pack_id).info.name_ru if store.path_for(p.base_pack_id) else p.base_pack_id
        )
        donors_txt = (
            " + " + ", ".join(store.get(d).info.name_ru for d in p.donor_pack_ids if store.path_for(d))
            if p.donor_pack_ids
            else ""
        )
        rms, ac1 = _kinematic_stats(p, pack, KRN_SENTENCE + " " + REPEAT_TORTURE)
        card_h = 368
        cv2.rectangle(canvas, (margin, y), (w - margin, y + card_h), (255, 255, 255), -1)
        cv2.rectangle(canvas, (margin, y), (w - margin, y + card_h), (212, 212, 218), 1)
        title = (
            f"{idx + 1}. {arch} — база: {base_name}{donors_txt} — перо {p.pen_preset} "
            f"{p.pen_width_mm:.3f} мм ({p.ink_color}, α=0.88)"
        )
        labels.text((margin + 14, y + 8), title, 18, (30, 35, 48))
        sub = (
            f"x-height {p.style.x_height_mm:.2f} мм — наклон {p.style.slant_deg:+.1f}° — "
            f"ширина {p.style.aspect_ratio:.2f}× — "
            f"спешка {p.style.hurry:.2f} — AR(1) кегля: RMS {rms:.1f}% "
            f"(слайдер {p.style.size_variability * 100:.0f}%), "
            f"ρ̂₁={ac1:+.2f} — уникальность {p.uniqueness_score:.0f}% — генерация {gen_ms:.0f} мс"
        )
        trace: list[tuple[str, list[set[int]]]] = []
        renderer = PackTextRenderer(pack, p)
        res1 = renderer.render(
            RenderTextRequest(
                profile_id=p.id,
                text=KRN_SENTENCE,
                x_mm=1.2,
                baseline_y_mm=6.0,
                max_width_mm=(strip_w - 28) / px_mm - 2.4,
                line_pitch_mm=5.69,
                max_lines=3,
            ),
            seed_salt=idx * 13,
            stroke_audit=trace,
        )
        connected, chars_per_stroke = measure_stroke_continuity(trace)
        sub += f" — факт: {100 * connected:.1f}% пар, {chars_per_stroke:.2f} букв/штрих"
        labels.text((margin + 14, y + 32), sub, 14, (85, 85, 95))
        s1 = paper_strip(
            strip_w - 28,
            178,
            res1.lines,
            res1.strokes_mm,
            px_mm=px_mm,
            ink_color=p.ink_color,
            width_mm=p.pen_width_mm,
            opacity=0.88,
        )
        # Shift strip down so line 1 baseline (5.4mm) sits near top rule
        canvas[y + 56 : y + 56 + 174, margin + 14 : margin + 14 + strip_w - 28] = s1[0:174]

        res2 = renderer.render(
            RenderTextRequest(
                profile_id=p.id,
                text=REPEAT_TORTURE,
                x_mm=1.2,
                baseline_y_mm=6.0,
                max_width_mm=(strip_w - 28) / px_mm - 2.4,
                line_pitch_mm=5.69,
                max_lines=2,
            ),
            seed_salt=idx * 13 + 500,
        )
        s2 = paper_strip(
            strip_w - 28,
            122,
            res2.lines,
            res2.strokes_mm,
            px_mm=px_mm,
            ink_color=p.ink_color,
            width_mm=p.pen_width_mm,
            opacity=0.88,
        )
        canvas[y + 238 : y + 238 + 118, margin + 14 : margin + 14 + strip_w - 28] = s2[0:118]
        labels.text(
            (margin + 14, y + 222),
            "Повторы:",
            13,
            (120, 70, 40),
        )
        assert not res1.missing_chars and not res2.missing_chars
        assert not res1.truncated and not res2.truncated, f"{arch}: audit strip truncated"
        records.append(
            {
                "archetype": arch,
                "base_pack_id": p.base_pack_id,
                "donors": p.donor_pack_ids,
                "pen_preset": p.pen_preset,
                "size_rms_pct": round(rms, 2),
                "size_ac1": round(ac1, 3),
                "uniqueness": round(p.uniqueness_score, 1),
                "gen_ms": round(gen_ms, 1),
                "actual_connected_ratio": round(connected, 4),
                "letters_per_body_stroke": round(chars_per_stroke, 3),
            }
        )
        y += card_h + 14
    _finish(canvas, labels, y + 4, OUT_DIR / "audit_v2_5_profiles.png")
    return {"profiles": records}


# ---------------------------------------------------------------------------
# 2. Original scan vs Stage 3 procedural v1 vs Stage 4.5 v2 (full pipeline zooms)
# ---------------------------------------------------------------------------


def pipeline_zoom_boxes(pg: dict) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Derive exact text regions from Stage 4 block geometry (never hardcode scan pixel guesses)."""
    lined = [b for b in pg["blocks"] if b["kind"] == "lined_text" and b["target_baseline_mm"] is not None]
    legend = [
        b for b in pg["blocks"] if b.get("label_role") == "legend" and b.get("target_baseline_mm") is not None
    ]
    tables = [b for b in pg["blocks"] if b["kind"] == "table_text" and b["strokes_mm"]]
    leg_y0 = min(b["target_baseline_mm"] for b in legend)
    leg_y1 = max(b["target_baseline_mm"] for b in legend)
    top = [b for b in lined if b["target_baseline_mm"] < leg_y0 - 5.0]
    proc = sorted(
        [b for b in lined if b["target_baseline_mm"] > leg_y1 + 2.0],
        key=lambda b: b["target_baseline_mm"],
    )
    boxes: list[tuple[str, tuple[float, float, float, float]]] = []
    if top:
        y0 = min(b["bbox_mm"][1] for b in top) - 1.2  # start below printed «2. Косилка» heading
        y1 = max(b["target_baseline_mm"] for b in top) + 4.5
        boxes.append(("Разделы 1–2: «Назначение» и «Агрегатирование»", (24.0, y0, 203.0, y1)))
    boxes.append(
        ("Выноски 1–6: цифры на базовой линии Times перед «–»", (24.0, leg_y0 - 5.5, 190.0, leg_y1 + 3.5))
    )
    if proc:
        y0 = proc[0]["bbox_mm"][1] - 1.5
        y1 = max(b["target_baseline_mm"] for b in proc) + 3.5
        boxes.append(("Раздел 3 «Процесс работы»: ритм AR(1), наклон и интервалы", (24.0, y0, 190.0, y1)))
    if tables:
        y0 = min(b["bbox_mm"][1] for b in tables) - 0.8  # just above table border, below «Регулировки»
        y1 = max(b["bbox_mm"][3] for b in tables) + 2.5
        boxes.append(("Таблица 2×2: синхронные строки и «ВОМ 540 об/мин.»", (28.0, y0, 203.0, y1)))
    return boxes


def count_warnings(pg: dict) -> int:
    return sum(1 for b in pg["blocks"] if b["overflow_warning"] or b["collision_warning"])


def _build_pipeline_page(client: TestClient, profile_id: str) -> dict:
    st = client.patch("/api/handwriting/state", json={"active_profile_id": profile_id})
    assert st.status_code == 200, st.text
    rb = client.post("/api/pipeline/pages/0/rebuild")
    assert rb.status_code == 200, rb.text
    return rb.json()


def audit_vs_original(
    client: TestClient,
    reg,
    aligned_rgb: np.ndarray,
    aligned_s: float,
    blank_rgb: np.ndarray,
    blank_s: float,
) -> dict:
    from backend.app.services.handwriting.models import (
        GenerateProfileRequest,
        ProfilePatchRequest,
        StyleParams,
    )

    # Stage 3 procedural v1 hand (engine_version=1, no base pack)
    v1 = reg.generate(GenerateProfileRequest(seed=8181, candidates=32)).profile
    v1 = reg.patch(
        v1.id,
        ProfilePatchRequest(
            base_pack_id="",
            style=StyleParams(
                x_height_mm=1.85,
                slant_deg=16.0,
                aspect_ratio=0.95,
                connectivity=0.80,
                baseline_wave_amp=0.08,
            ).model_dump(),
        ),
    )
    assert v1 is not None
    v1 = reg.commit(v1.id) or v1
    # Stage 4.5 v2 hand: school cursive Bellota base (closest proportions to original student hand)
    v2 = reg.generate(GenerateProfileRequest(seed=9292, candidates=32)).profile
    v2 = reg.patch(
        v2.id,
        ProfilePatchRequest(
            base_pack_id="propis",
            donor_pack_ids=[],
            personal_letter_bias={},
            style=StyleParams(
                x_height_mm=1.95,
                slant_deg=12.0,
                aspect_ratio=1.0,
                connectivity=0.72,
                letter_spacing=0.12,
                word_spacing=0.80,
                size_variability=0.09,
                word_taper=0.10,
                spacing_variability=0.22,
                baseline_wave_amp=0.10,
                baseline_jitter=0.05,
            ).model_dump(),
        ),
    )
    assert v2 is not None
    v2 = reg.commit(v2.id) or v2
    scan = reg.generate(GenerateProfileRequest(seed=9393, candidates=32)).profile
    scan = reg.patch(
        scan.id,
        ProfilePatchRequest(
            base_pack_id="scan_student",
            donor_pack_ids=[],
            hybrid_mix=[],
            personal_letter_bias={},
            style=v2.style.model_dump(),
        ),
    )
    assert scan is not None
    scan = reg.commit(scan.id) or scan
    pg_v1 = _build_pipeline_page(client, v1.id)
    pg_v2 = _build_pipeline_page(client, v2.id)
    pg_scan = _build_pipeline_page(client, scan.id)

    def all_strokes(pg: dict) -> list[list[tuple[float, float]]]:
        return [s for b in pg["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]]

    st_v1, st_v2, st_scan = all_strokes(pg_v1), all_strokes(pg_v2), all_strokes(pg_scan)
    margin, gap = 24, 18
    sheet_w = 560
    sheet_h = round(sheet_w * 297.0 / 210.0)
    w = margin * 2 + sheet_w * 4 + gap * 3

    full_box = (0.0, 0.0, 210.0, 297.0)
    orig_crop = _crop_rgb(aligned_rgb, full_box, aligned_s, 8.0)
    full_orig = cv2.resize(orig_crop, (sheet_w, sheet_h), interpolation=cv2.INTER_AREA)
    full_v1 = cv2.resize(
        blank_with_pen(blank_rgb, blank_s, full_box, 8.0, st_v1, width_mm=0.225),
        (sheet_w, sheet_h),
        interpolation=cv2.INTER_AREA,
    )
    full_v2 = cv2.resize(
        blank_with_pen(blank_rgb, blank_s, full_box, 8.0, st_v2, width_mm=0.225),
        (sheet_w, sheet_h),
        interpolation=cv2.INTER_AREA,
    )

    full_scan = cv2.resize(
        blank_with_pen(blank_rgb, blank_s, full_box, 8.0, st_scan, width_mm=0.225),
        (sheet_w, sheet_h),
        interpolation=cv2.INTER_AREA,
    )

    # Detail rows use the same document scale in all four columns
    zoom_boxes = pipeline_zoom_boxes(pg_v2)
    z_px = 14.0
    col_w = (w - 2 * margin - 3 * gap) // 4
    rows: list[tuple[str, list[np.ndarray]]] = []
    for caption, box in zoom_boxes:
        zo = _crop_rgb(aligned_rgb, box, aligned_s, z_px)
        z1 = blank_with_pen(blank_rgb, blank_s, box, z_px, st_v1, width_mm=0.225)
        z2 = blank_with_pen(blank_rgb, blank_s, box, z_px, st_v2, width_mm=0.225)
        zs = blank_with_pen(blank_rgb, blank_s, box, z_px, st_scan, width_mm=0.225)
        resized = [
            cv2.resize(im, (col_w, round(im.shape[0] * col_w / im.shape[1])), interpolation=cv2.INTER_AREA)
            for im in (zo, z1, z2, zs)
        ]
        rows.append((caption, resized))

    total_h = 120 + sheet_h + sum(r[1][0].shape[0] + 48 for r in rows) + 30
    canvas = np.full((total_h, w, 3), 240, np.uint8)
    labels = Labels(w, total_h)
    labels.text(
        (margin, 12),
        "Этап 4.6 — предварительное сравнение оригинала, v1, propis и scan_student",
        25,
    )
    labels.text(
        (margin, 44),
        "Один и тот же Stage 4 конвейер (28 блоков, 164 слова, Gravity +0,15 мм) — "
        "общее перо 0,225 мм #28429C α=0,88",
        15,
        (70, 70, 78),
    )
    headers = [
        ("ОРИГИНАЛ (filled.pdf, скан)", (130, 60, 40)),
        ("STAGE 3 v1 — процедурные Безье", (90, 90, 100)),
        ("v2 — propis", (30, 115, 60)),
        ("v2 — scan_student", (30, 115, 60)),
    ]
    y = 78
    for ci, ((cap, col), im) in enumerate(
        zip(headers, [full_orig, full_v1, full_v2, full_scan], strict=True)
    ):
        x = margin + ci * (sheet_w + gap)
        _paste(canvas, im, x, y)
        labels.text((x + 8, y + 8), cap, 16, col)
    y += sheet_h + 18

    for caption, ims in rows:
        labels.text((margin, y), caption, 17, (40, 40, 48))
        y += 26
        row_h = ims[0].shape[0]
        for ci, im in enumerate(ims):
            _paste(canvas, im, margin + ci * (col_w + gap), y)
        y += row_h + 14

    _finish(canvas, labels, y + 8, OUT_DIR / "audit_v2_vs_original.png")
    return {
        "v1_warnings": count_warnings(pg_v1),
        "v2_warnings": count_warnings(pg_v2),
        "scan_warnings": count_warnings(pg_scan),
        "v2_blocks": len(pg_v2["blocks"]),
        "v2_strokes": len(st_v2),
    }


# ---------------------------------------------------------------------------
# 3. Full A4 page in v2 hybrid + high-res detail zooms
# ---------------------------------------------------------------------------


def audit_full_page(
    client: TestClient,
    reg,
    blank_rgb: np.ndarray,
    blank_s: float,
) -> dict:
    from backend.app.services.handwriting.models import (
        GenerateProfileRequest,
        ProfilePatchRequest,
        StyleParams,
    )

    p = reg.generate(GenerateProfileRequest(archetype="school", seed=20261205, candidates=64)).profile
    p = reg.patch(
        p.id,
        ProfilePatchRequest(
            base_pack_id="propis",
            donor_pack_ids=["scan_student"],
            hybrid_mix=[0.35],
            pen_preset="pdf_ballpoint",
            ink_color="#28429C",
            pen_width_mm=0.225,
            style=StyleParams(
                x_height_mm=2.05,
                slant_deg=14.0,
                aspect_ratio=0.96,
                connectivity=0.78,
                size_variability=0.10,
                word_taper=0.10,
                spacing_variability=0.24,
            ).model_dump(),
        ),
    )
    assert p is not None
    p = reg.commit(p.id) or p
    t0 = time.perf_counter()
    pg = _build_pipeline_page(client, p.id)
    rebuild_ms = (time.perf_counter() - t0) * 1000.0

    strokes = [s for b in pg["blocks"] if b["source_mode"] != "skip" for s in b["strokes_mm"]]
    pen_down = 0.0
    for st in strokes:
        arr = np.asarray(st, dtype=np.float64)
        if len(arr) >= 2:
            pen_down += float(np.hypot(*np.diff(arr, axis=0).T).sum())

    sheet_w = 1180
    sheet_h = round(sheet_w * 297.0 / 210.0)
    margin, gap = 28, 28
    full_box = (0.0, 0.0, 210.0, 297.0)
    full = blank_with_pen(
        blank_rgb,
        blank_s,
        full_box,
        12.0,
        strokes,
        ink_color=p.ink_color,
        width_mm=p.pen_width_mm,
        opacity=0.88,
    )
    full_s = cv2.resize(full, (sheet_w, sheet_h), interpolation=cv2.INTER_AREA)

    all_boxes = pipeline_zoom_boxes(pg)
    mid_box = all_boxes[1]
    proc_lined = sorted(
        [
            b
            for b in pg["blocks"]
            if b["kind"] == "lined_text" and (b["target_baseline_mm"] or 0) > mid_box[1][3]
        ],
        key=lambda b: b["target_baseline_mm"],
    )[:2]
    mid_y1 = (proc_lined[-1]["target_baseline_mm"] + 2.6) if proc_lined else mid_box[1][3]
    mid_merged = (
        "Середина: выноски 1–6 и начало раздела 3 «Процесс работы»",
        (24.0, mid_box[1][1], 190.0, mid_y1),
    )
    zooms = [all_boxes[0], mid_merged, all_boxes[3]]
    z_px = 15.0
    right_x = margin + sheet_w + gap
    right_w = 980
    zoom_imgs: list[tuple[str, np.ndarray]] = []
    for cap, box in zooms:
        zi = blank_with_pen(
            blank_rgb,
            blank_s,
            box,
            z_px,
            strokes,
            ink_color=p.ink_color,
            width_mm=p.pen_width_mm,
            opacity=0.88,
        )
        zi = cv2.resize(
            zi, (right_w, round(zi.shape[0] * right_w / zi.shape[1])), interpolation=cv2.INTER_AREA
        )
        zoom_imgs.append((cap, zi))

    w = margin * 2 + sheet_w + gap + right_w
    h = max(130 + sheet_h + 40, 150 + sum(zi.shape[0] + 44 for _, zi in zoom_imgs) + 30)
    canvas = np.full((h, w, 3), 240, np.uint8)
    labels = Labels(w, h)
    labels.text(
        (margin, 14),
        "Этап 4.6 — Предварительная страница КРН-2.1: propis + scan_student",
        27,
    )
    floats = [
        b["rule_y_mm"] - b["target_baseline_mm"]
        for b in pg["blocks"]
        if b["kind"] == "lined_text" and b["rule_y_mm"] is not None and b["target_baseline_mm"] is not None
    ]
    xhs = [
        b["computed_x_height_mm"]
        for b in pg["blocks"]
        if b["kind"] == "lined_text" and b["computed_x_height_mm"] is not None
    ]
    sqs = [b["applied_squeeze"] for b in pg["blocks"] if b.get("applied_squeeze") is not None]
    labels.text(
        (margin, 50),
        f"Предупреждений: {count_warnings(pg)} — штрихов {len(strokes)} — "
        f"перо вниз {pen_down / 1000:.2f} м — "
        f"посадка {statistics.median(floats):+.3f} мм — x-height {statistics.median(xhs):.3f} мм — "
        f"мин. сжатие {min(sqs):.3f} — перестройка {rebuild_ms:.0f} мс",
        16,
        (60, 65, 75),
    )
    labels.text(
        (margin, 76),
        "Шариковая 0,225 мм #28429C (α=0,88) — привычки 16 букв — конверт слова 10% — "
        "дуга запястья с опорой в точке касания",
        15,
        (85, 85, 95),
    )
    y0 = 112
    _paste(canvas, full_s, margin, y0)
    zy = 112
    for cap, zi in zoom_imgs:
        labels.text((right_x, zy), cap, 17, (35, 40, 52))
        zy += 26
        zy = _paste(canvas, zi, right_x, zy) + 18

    _finish(canvas, labels, max(y0 + sheet_h, zy) + 12, OUT_DIR / "audit_v2_full_page.png")
    return {
        "warnings": count_warnings(pg),
        "blocks": len(pg["blocks"]),
        "strokes": len(strokes),
        "pen_down_m": round(pen_down / 1000.0, 3),
        "median_float_mm": round(statistics.median(floats), 4),
        "median_xh_mm": round(statistics.median(xhs), 4),
        "min_squeeze": round(min(sqs), 4),
        "rebuild_ms": round(rebuild_ms, 1),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="inkflow_v2_audit_") as td:
        os.environ["INKFLOW_DATA_DIR"] = td
        from backend.app.core import config
        from backend.app.main import create_app
        from backend.app.services.handwriting.models import ProfilePatchRequest, StyleParams
        from backend.app.services.handwriting.registry import get_profile_registry
        from backend.app.services.handwriting.sheet_synthesis import get_handwriting_session
        from backend.app.services.ocr.crops import load_aligned_source
        from backend.app.services.pdf_analyzer.models import DocumentAnalysis

        config.get_settings.cache_clear()
        with TestClient(create_app(Path("/nonexistent-dist"))) as client:
            assert client.post("/api/documents/demo").status_code == 200
            ana_resp = client.post("/api/analysis/run", json={})
            assert ana_resp.status_code == 200, ana_resp.text
            analysis = ana_resp.json()
            ana_model = DocumentAnalysis.model_validate(analysis)
            src = load_aligned_source(ana_model, 0)
            assert src is not None
            blank_rgb, blank_s = _load_blank_rgb(0, analysis["pages"][0]["dpi"])

            pid = get_handwriting_session().active_profile_id
            assert pid is not None
            reg = get_profile_registry()
            reg.patch(pid, ProfilePatchRequest(style=StyleParams().model_dump()))
            assert client.patch("/api/ocr/settings", json={"provider": "manual_edit"}).status_code == 200
            built = client.post("/api/pipeline/build", json={"page_index": 0, "run_ocr": True})
            assert built.status_code == 200, built.text

            summary = {
                "five_profiles": audit_5_profiles(reg),
                "vs_original": audit_vs_original(client, reg, src.rgb, src.px_per_mm, blank_rgb, blank_s),
                "full_page": audit_full_page(client, reg, blank_rgb, blank_s),
            }
            print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
