"""Stage 4 PagePipelineEngine E2E on real KRN-2.1: reflow, edits, vectorize bridge, tables, anchors."""

from __future__ import annotations

import math
import statistics
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.core.settings_store import get_settings_store
from backend.app.models.common import AppSettingsUpdate
from backend.app.services.baseline_gravity.config import BaselineGravityConfig
from backend.app.services.baseline_gravity.detector import (
    estimate_strokes_baseline_mm,
)
from backend.app.services.baseline_gravity.engine import get_pipeline_engine
from backend.app.services.baseline_gravity.labels import extract_legend_anchors
from backend.app.services.baseline_gravity.models import DocumentPagePipeline
from backend.app.services.baseline_gravity.store import get_pipeline_store
from backend.app.services.handwriting.models import ProfilePatchRequest
from backend.app.services.handwriting.registry import get_profile_registry
from backend.app.services.handwriting.sheet_synthesis import get_handwriting_session
from backend.app.services.handwriting.synthesizer import get_synthesizer
from backend.app.services.ocr.krn_preset import LEGEND_BY_TEXT, SECTION_TEXTS
from backend.app.services.ocr.vectorize import transform_vectorized_strokes, vectorize_ink_crop
from backend.app.services.pdf_analyzer.models import DocumentAnalysis

REPO_ROOT = Path(__file__).resolve().parents[1]


def _prepare_krn_with_ocr(client: TestClient) -> DocumentPagePipeline:
    r = client.post("/api/pipeline/build", json={"page_index": 0, "run_ocr": True})
    assert r.status_code == 200, r.text
    return DocumentPagePipeline.model_validate(r.json())


def _bbox(strokes: list[list[tuple[float, float]]]) -> tuple[float, float, float, float]:
    pts = [p for st in strokes for p in st]
    assert pts, "expected non-empty strokes"
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def test_krn_offline_e2e_zero_warnings_and_no_word_loss(
    client: TestClient,
    krn_analysis: DocumentAnalysis,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Generate before opening the demo: its random draft would otherwise enter the
    # anti-collision history and make a seeded representative hand non-deterministic.
    from backend.app.services.handwriting.models import GenerateProfileRequest, StyleParams

    registry = get_profile_registry()
    profile = registry.generate(GenerateProfileRequest(seed=20261205)).profile
    registry.patch(
        profile.id,
        ProfilePatchRequest(
            base_pack_id="bellota_italic",
            donor_pack_ids=[],
            personal_letter_bias={},
            style=StyleParams().model_dump(),
        ),
    )
    assert registry.commit(profile.id) is not None
    assert client.post("/api/documents/demo").status_code == 200
    assert client.patch("/api/ocr/settings", json={"provider": "manual_edit"}).status_code == 200
    assert client.patch("/api/handwriting/state", json={"active_profile_id": profile.id}).status_code == 200
    page = _prepare_krn_with_ocr(client)

    assert len(page.blocks) == 28
    assert page.warnings_count == 0, [
        (b.id, b.overflow_warning, b.collision_warning)
        for b in page.blocks
        if b.overflow_warning or b.collision_warning
    ]
    lined = [b for b in page.blocks if b.kind == "lined_text"]
    for b in lined:
        if b.strokes_mm:
            assert b.computed_x_height_mm is not None
            assert 1.75 <= b.computed_x_height_mm <= 2.05
            assert b.target_baseline_mm is not None and b.rule_y_mm is not None
            # +0.15 mm default float (±0.06 mm jitter)
            fl = b.rule_y_mm - b.target_baseline_mm
            assert 0.08 <= fl <= 0.22

    # Spy on actual single-line render calls: every section word must appear exactly once
    synth = get_synthesizer()
    real_render = synth.render
    rendered_by_slot: dict[tuple[float, float], list[str]] = {}

    def spy_render(profile, req, *, seed_salt=0):
        res = real_render(profile, req, seed_salt=seed_salt)
        if req.max_lines == 1 and res.lines and not res.truncated:
            rendered_by_slot[(round(req.baseline_y_mm, 3), round(req.x_mm, 3))] = res.lines[0].text.split()
        return res

    monkeypatch.setattr(synth, "render", spy_render)
    rebuilt = get_pipeline_engine().rebuild_page(0)
    lined_keys = {(round(b.target_baseline_mm or 0.0, 3)) for b in rebuilt.blocks if b.kind == "lined_text"}
    rendered_words = [w for (by, _x), words in rendered_by_slot.items() if by in lined_keys for w in words]
    expected_words = (
        SECTION_TEXTS["Назначение"][0].split()
        + SECTION_TEXTS["Назначение"][1].split()
        + SECTION_TEXTS["Агрегатирование"][0].split()
    )
    for k in range(7):
        expected_words += SECTION_TEXTS["Процесс работы"][k].split()
    assert sorted(rendered_words) == sorted(expected_words)

    # Gravity setting change via /api/settings auto-rebuilds existing pipeline page
    rev_before = get_pipeline_store().get_page(0).revision  # type: ignore[union-attr]
    r = client.patch("/api/settings", json={"gravity": {"baseline_offset_mm": 0.45}})
    assert r.status_code == 200
    after = get_pipeline_store().get_page(0)
    assert after is not None and after.revision > rev_before
    b1 = after.block_map()["p0-blk-001-lined_text"]
    assert b1.rule_y_mm is not None and b1.target_baseline_mm is not None
    assert 0.39 <= b1.rule_y_mm - b1.target_baseline_mm <= 0.51


def test_user_edit_protection_apply_ocr_and_reset_guards(
    client: TestClient, krn_analysis: DocumentAnalysis
) -> None:
    assert client.post("/api/documents/demo").status_code == 200
    page = _prepare_krn_with_ocr(client)
    bid = "p0-blk-001-lined_text"
    original = page.block_map()[bid].text

    r = client.patch(
        f"/api/pipeline/pages/0/blocks/{bid}",
        json={"text": "Ручная правка пользователя для проверки защиты"},
    )
    assert r.status_code == 200

    # OCR run without force_overwrite preserves user edit
    run = client.post("/api/ocr/run", json={"scope": "page", "page_index": 0, "provider": "manual_edit"})
    assert run.status_code == 200
    assert run.json()["skipped_user_edited"] >= 1
    cur = get_pipeline_store().get_page(0)
    assert cur is not None
    assert cur.block_map()[bid].text == "Ручная правка пользователя для проверки защиты"

    # Per-block apply_ocr requires force_overwrite
    conflict = client.patch(f"/api/pipeline/pages/0/blocks/{bid}", json={"apply_ocr": True})
    assert conflict.status_code == 409

    # Page reset requires force when edits exist
    rst_conflict = client.post("/api/pipeline/pages/0/reset", json={})
    assert rst_conflict.status_code == 409

    forced = client.patch(
        f"/api/pipeline/pages/0/blocks/{bid}",
        json={"apply_ocr": True, "force_overwrite": True},
    )
    assert forced.status_code == 200
    assert forced.json()["blocks"][0]["text"] == original or any(
        b["id"] == bid and b["text"] == original for b in forced.json()["blocks"]
    )
    assert not get_pipeline_store().get_page(0).block_map()[bid].is_user_edited  # type: ignore[union-attr]

    # Re-edit then reset with force=True clears everything back to analysis
    client.patch(f"/api/pipeline/pages/0/blocks/{bid}", json={"text": "ещё правка"})
    rst = client.post("/api/pipeline/pages/0/reset", json={"force": True})
    assert rst.status_code == 200
    fresh = DocumentPagePipeline.model_validate(rst.json())
    assert not any(b.is_user_edited for b in fresh.blocks)
    assert fresh.block_map()[bid].text == ""


def test_vectorize_rule_bridge_only_repairs_real_crossings_up_to_045mm() -> None:
    s = 200.0 / 25.4  # px per mm
    # Canvas 20 mm x 8 mm; rule at y = 6.0 mm
    h, w = round(8 * s), round(20 * s)
    rule_y = 6.0
    rule_py = round(rule_y * s)

    def make_mask(gap_mm: float) -> np.ndarray:
        m = np.zeros((h, w), dtype=np.uint8)
        # Vertical pen stroke ends gap_mm above the rule; resumes 0.05 mm below the rule
        x = round(10 * s)
        y_stop = rule_py - round(gap_mm * s)
        cv2.line(m, (x - 6, round(2.0 * s)), (x, y_stop), 1, thickness=2)
        cv2.line(m, (x + 1, rule_py + 1), (x + 6, round(7.4 * s)), 1, thickness=2)
        # Isolated small stroke far from the rule (must never be extended/invented)
        cv2.circle(m, (round(4 * s), round(2.0 * s)), 2, 1, thickness=-1)
        return m

    bridged = vectorize_ink_crop(
        make_mask(0.30), s, origin_mm=(0.0, 0.0), rule_y_mm=rule_y, max_bridge_mm=0.45
    )
    unbridged = vectorize_ink_crop(
        make_mask(0.90), s, origin_mm=(0.0, 0.0), rule_y_mm=rule_y, max_bridge_mm=0.45
    )

    def crosses_rule(strokes: list[list[tuple[float, float]]]) -> bool:
        for st in strokes:
            ys = [p[1] for p in st]
            if ys and min(ys) < rule_y - 0.1 and max(ys) > rule_y + 0.1:
                return True
        return False

    assert crosses_rule(bridged), "0.30 mm rule crossing gap must be bridged"
    assert not crosses_rule(unbridged), "0.90 mm gap exceeds 0.45 mm limit and must NOT be bridged"

    # Strokes near the isolated dot are unchanged (no invented geometry away from the rule)
    for st in unbridged:
        for x, y in st:
            if x < 6.0:
                assert abs(x - 4.0) < 0.6 and abs(y - 2.0) < 0.6

    placed = transform_vectorized_strokes(bridged, baseline_y_mm=5.8)
    assert len(placed) == len(bridged)


def test_vectorize_all_ten_krn_lines_modal_baseline_error_within_025mm(
    client: TestClient, krn_analysis: DocumentAnalysis
) -> None:
    assert client.post("/api/documents/demo").status_code == 200
    _prepare_krn_with_ocr(client)
    page = get_pipeline_store().get_page(0)
    assert page is not None
    lined_ids = [b.id for b in page.blocks if b.kind == "lined_text" and b.ink_area_mm2 > 0]
    assert len(lined_ids) == 10

    r = client.post(
        "/api/ocr/run",
        json={"scope": "page", "page_index": 0, "provider": "direct_vectorize", "rebuild": True},
    )
    assert r.status_code == 200, r.text

    vpage = get_pipeline_store().get_page(0)
    assert vpage is not None
    errors: list[float] = []
    for bid in lined_ids:
        b = vpage.block_map()[bid]
        assert b.source_mode == "vectorize"
        assert b.strokes_mm, bid
        assert b.target_baseline_mm is not None
        measured = estimate_strokes_baseline_mm(b.strokes_mm)
        assert measured is not None, bid
        err = abs(measured - b.target_baseline_mm)
        errors.append(err)
        assert err <= 0.25, f"{bid}: modal baseline error {err:.3f} mm > 0.25 mm"
        # Float above rule stays near 0.15 mm (never the Stage 3 1.15 mm defect)
        assert b.rule_y_mm is not None
        assert 0.0 <= b.rule_y_mm - measured <= 0.35
    assert statistics.median(errors) <= 0.15


def test_wide_handwriting_spills_to_8th_slot_and_autofit_prevents_collisions(
    client: TestClient, krn_analysis: DocumentAnalysis
) -> None:
    assert client.post("/api/documents/demo").status_code == 200
    _prepare_krn_with_ocr(client)
    reg = get_profile_registry()
    pid = get_handwriting_session().active_profile_id
    assert pid is not None

    # Deterministic starting hand (random session archetype must not skew 8-slot capacity)
    from backend.app.services.handwriting.models import StyleParams

    base_style = StyleParams(x_height_mm=2.05, aspect_ratio=1.18, word_spacing=0.75).model_dump()
    reg.patch(
        pid,
        ProfilePatchRequest(
            base_pack_id="bellota_italic",
            donor_pack_ids=[],
            personal_letter_bias={},
            style=base_style,
        ),
    )
    # Wide hand WITHOUT auto-fit: 73 words spill onto the empty 8th ruled slot
    get_settings_store().update(AppSettingsUpdate(gravity={"auto_fit_height": False}))
    wide = get_pipeline_engine().rebuild_page(0)
    spill = wide.block_map()["slot-p0-line-10"]
    assert spill.strokes_mm, "wide handwriting must reflow onto the 8th empty ruled slot"
    assert spill.overflow_warning is False
    assert wide.warnings_count > 0  # collisions honestly flagged when auto-fit is off

    # Extreme ascenders/descenders WITH auto-fit: transient profile view tucks proportions
    extreme_style = StyleParams(ascender_scale=1.35, descender_scale=1.35, capital_scale=1.25).model_dump()
    reg.patch(pid, ProfilePatchRequest(style=extreme_style))
    get_settings_store().update(AppSettingsUpdate(gravity={"auto_fit_height": True}))
    fitted = get_pipeline_engine().rebuild_page(0)
    collisions = [b.id for b in fitted.blocks if b.collision_warning]
    assert collisions == []
    # Stored profile itself is NOT mutated by gravity_profile_view
    after = reg.get(pid)
    assert after is not None
    assert after.style.ascender_scale == 1.35
    assert after.style.descender_scale == 1.35


def test_table_virtual_grid_sync_and_match_source_sync_toggle(
    client: TestClient,
    krn_analysis: DocumentAnalysis,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert client.post("/api/documents/demo").status_code == 200
    pid0 = get_handwriting_session().active_profile_id
    if pid0:
        from backend.app.services.handwriting.models import StyleParams

        get_profile_registry().patch(
            pid0,
            ProfilePatchRequest(
                base_pack_id="bellota_italic",
                donor_pack_ids=[],
                personal_letter_bias={},
                style=StyleParams().model_dump(),
            ),
        )
    page = _prepare_krn_with_ocr(client)
    tbl = [b for b in page.blocks if b.kind == "table_text"]
    assert len(tbl) == 2
    for b in tbl:
        assert b.overflow_warning is False
        assert b.collision_warning is False
        assert b.strokes_mm

    synth = get_synthesizer()
    real_render = synth.render
    by_x: dict[str, list[float]] = {"left": [], "right": []}

    def spy_render(profile, req, *, seed_salt=0):
        # Table right column starts at x >= 115 mm; lined rules also start at x ~16 mm.
        # Distinguish table rows by y > 225 mm.
        if req.baseline_y_mm > 225.0:
            side = "right" if req.x_mm > 115.0 else "left"
            by_x[side].append(round(req.baseline_y_mm, 3))
        return real_render(profile, req, seed_salt=seed_salt)

    monkeypatch.setattr(synth, "render", spy_render)

    # match_source_y + sync_rows=True -> both columns share identical item-start baselines
    get_settings_store().update(
        AppSettingsUpdate(gravity={"table_align_mode": "match_source_y", "table_sync_rows": True})
    )
    get_pipeline_engine().rebuild_page(0)
    assert len(by_x["left"]) == 4 and len(by_x["right"]) == 4
    assert by_x["right"] == by_x["left"]

    # sync_rows=False -> each column keeps its own measured source item starts
    by_x["left"].clear()
    by_x["right"].clear()
    get_settings_store().update(AppSettingsUpdate(gravity={"table_sync_rows": False}))
    get_pipeline_engine().rebuild_page(0)
    assert len(by_x["left"]) == 4 and len(by_x["right"]) == 4
    assert by_x["right"] != by_x["left"]

    # Default virtual_grid keeps everything inside cell bounds without warnings
    get_settings_store().update(AppSettingsUpdate(gravity=BaselineGravityConfig().model_dump()))
    vg = get_pipeline_engine().rebuild_page(0)
    assert all(
        not b.overflow_warning and not b.collision_warning for b in vg.blocks if b.kind == "table_text"
    )


def test_legend_and_diagram_shelf_anchors_exact(client: TestClient, krn_analysis: DocumentAnalysis) -> None:
    import fitz

    assert client.post("/api/documents/demo").status_code == 200
    page = _prepare_krn_with_ocr(client)
    with fitz.open(REPO_ROOT / "samples" / "blank.pdf") as doc:
        anchors = [a for a in extract_legend_anchors(doc.load_page(0)) if a.index > 0]
    assert len(anchors) == 9  # 9 printed «– …» legend entries; author hand-labelled 1..6

    legend_blocks = [
        b for b in page.blocks if b.kind == "short_label" and b.label_role == "legend" and b.text
    ]
    diagram_blocks = [
        b for b in page.blocks if b.kind == "short_label" and b.label_role == "diagram" and b.text
    ]
    assert {b.text for b in legend_blocks} == set(LEGEND_BY_TEXT.values())
    assert {b.text for b in diagram_blocks} == set(LEGEND_BY_TEXT.values())

    digit_to_phrase = {v: k for k, v in LEGEND_BY_TEXT.items()}
    for b in legend_blocks:
        phrase = digit_to_phrase[b.text]
        anchor = next(a for a in anchors if a.following_text.lower().startswith(phrase))
        x0, _y0, x1, y1 = _bbox(b.strokes_mm)
        assert x1 <= anchor.dash_x_mm - 0.80, f"legend {b.text} overlaps printed dash"
        assert x0 < anchor.dash_x_mm - 1.5
        assert b.target_baseline_mm is not None
        assert abs(b.target_baseline_mm - anchor.baseline_y_mm) <= 0.25
        # Digits 1..6 have no descenders: ink bottom sits on the target baseline
        assert abs(y1 - b.target_baseline_mm) <= 0.35, (b.text, y1, b.target_baseline_mm)

    shelves = {b.text: b.shelf_y_mm for b in diagram_blocks}
    # Printed leader shelves (5, 6, 1) vs handwritten shelves (2, 3, 4)
    for d in ("5", "6", "1"):
        assert shelves[d] is not None
    assert shelves["5"] == pytest.approx(64.580, abs=0.25)
    assert shelves["6"] == pytest.approx(111.697, abs=0.25)
    assert shelves["1"] == pytest.approx(128.143, abs=0.25)
    assert shelves["2"] == pytest.approx(130.175, abs=0.60)
    assert shelves["3"] == pytest.approx(145.225, abs=0.60)
    assert shelves["4"] is not None and math.isfinite(shelves["4"])

    for b in diagram_blocks:
        _x0, _y0, _x1, y1 = _bbox(b.strokes_mm)
        assert b.shelf_y_mm is not None
        # Digit bottom sits just above its leader shelf (+0.15 mm offset)
        assert -0.35 <= b.shelf_y_mm - y1 <= 0.65, (b.text, b.shelf_y_mm, y1)
