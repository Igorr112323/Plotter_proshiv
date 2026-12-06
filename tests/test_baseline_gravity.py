"""Stage 4 Baseline Gravity: modal detector, shelves/legend anchors, auto-fit & single config."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import cv2
import fitz
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.core.settings_store import get_settings_store
from backend.app.models.common import AppSettings
from backend.app.services.baseline_gravity.config import (
    DEFAULT_SOURCE_FLOAT_MM,
    BaselineGravityConfig,
    fit_x_height_mm,
)
from backend.app.services.baseline_gravity.detector import (
    densify_strokes,
    estimate_x_baseline_modal,
    find_colliding_rows,
    shift_strokes_to_baseline,
)
from backend.app.services.baseline_gravity.labels import (
    detect_leader_shelf,
    extract_legend_anchors,
    find_legend_anchor,
)
from backend.app.services.pdf_analyzer.models import DocumentAnalysis
from backend.app.services.pdf_analyzer.store import get_analysis_store

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_ink_mask(ana: DocumentAnalysis) -> tuple[np.ndarray, float]:
    path = get_analysis_store().get_artifact_path(ana.analysis_id, "mask", 0)
    assert path is not None
    rgba = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    assert rgba is not None and rgba.shape[2] == 4
    return (rgba[:, :, 3] > 80).astype(np.uint8), ana.pages[0].dpi / 25.4


def _crop_mask(mask: np.ndarray, bbox: tuple[float, ...], s: float, pad_mm: float = 0.3):
    x0, y0, x1, y1 = bbox
    px0 = max(0, int((x0 - pad_mm) * s))
    py0 = max(0, int((y0 - pad_mm) * s))
    px1 = min(mask.shape[1], int((x1 + pad_mm) * s) + 1)
    py1 = min(mask.shape[0], int((y1 + pad_mm) * s) + 1)
    return mask[py0:py1, px0:px1], (px0 / s, py0 / s)


def _mask_to_strokes_mm(crop: np.ndarray, origin: tuple[float, float], s: float) -> list:
    ys, xs = np.nonzero(crop > 0)
    pts = [(round(origin[0] + x / s, 4), round(origin[1] + y / s, 4)) for x, y in zip(xs, ys, strict=False)]
    return [pts] if pts else []


def test_modal_baseline_ten_real_krn_lines_post_gravity_error_and_descenders(
    krn_analysis: DocumentAnalysis,
) -> None:
    """10 real KRN lines: after gravity shift the measured x-baseline error <= 0.25 mm (in fact < 0.08)."""
    ink, s = _load_ink_mask(krn_analysis)
    pg = krn_analysis.pages[0]
    rules = {ln.id: ln for ln in pg.lines}
    lined = [b for b in pg.blocks if b.kind == "lined_text"]
    assert len(lined) == 10

    errors: list[float] = []
    lines_with_descenders = 0
    for blk in lined:
        crop, origin = _crop_mask(ink, blk.bbox_mm, s)
        est = estimate_x_baseline_modal(crop, s, origin_mm=origin)
        assert est is not None
        assert est.median_residual_mm < 0.25
        assert abs(est.tilt_deg) <= 1.5
        assert est.x_height_mm is not None and 1.1 <= est.x_height_mm <= 2.2

        rule_y = rules[blk.line_id].y_bottom_mm  # type: ignore[index]
        target_y = rule_y - 0.15
        raw_strokes = _mask_to_strokes_mm(crop, origin, s)
        placed, dy = shift_strokes_to_baseline(raw_strokes, est, target_y)

        # Re-measure the shifted strokes through the SAME detector: unbiased round-trip
        shifted_mask = np.zeros_like(crop)
        for x_mm, y_mm in placed[0]:
            px = round((x_mm - origin[0]) * s)
            py = round((y_mm - origin[1]) * s)
            if 0 <= py < shifted_mask.shape[0] and 0 <= px < shifted_mask.shape[1]:
                shifted_mask[py, px] = 1
        est_after = estimate_x_baseline_modal(shifted_mask, s, origin_mm=origin)
        assert est_after is not None
        cx = 0.5 * (blk.bbox_mm[0] + blk.bbox_mm[2])
        err = abs(est_after.at(cx) - target_y)
        errors.append(err)
        assert err <= 0.25

        # Descenders preserved: point-for-point translation, zero clipping below the rule
        before_max_y = max(p[1] for p in raw_strokes[0])
        after_max_y = max(p[1] for p in placed[0])
        assert after_max_y == pytest.approx(before_max_y + dy, abs=1e-3)
        assert len(placed[0]) == len(raw_strokes[0])
        if before_max_y > est.at(cx) + 0.8:
            lines_with_descenders += 1
            assert after_max_y > rule_y + 0.4  # tails genuinely cross below the printed rule

    assert float(np.median(errors)) <= 0.08
    assert lines_with_descenders >= 8


def test_modal_baseline_ignores_diareses_and_sparse_descenders() -> None:
    s = 10.0  # 10 px / mm
    canvas = np.zeros((80, 600), dtype=np.uint8)
    baseline_px = 50  # y = 5.0 mm
    # Draw 12 lowercase bodies sitting at baseline 50, one й breve + ё dots way above, 2 tails below
    for k in range(12):
        x = 30 + k * 45
        cv2.rectangle(canvas, (x, baseline_px - 14), (x + 12, baseline_px), 1, thickness=2)
    cv2.circle(canvas, (75, baseline_px - 24), 2, 1, -1)  # ё diaeresis
    cv2.circle(canvas, (82, baseline_px - 24), 2, 1, -1)
    cv2.line(canvas, (30, baseline_px), (26, baseline_px + 12), 1, 2)  # р tail
    cv2.line(canvas, (525, baseline_px), (520, baseline_px + 11), 1, 2)  # у tail
    est = estimate_x_baseline_modal(canvas, s)
    assert est is not None
    assert est.baseline_y_mm == pytest.approx(5.05, abs=0.12)
    assert est.x_height_mm == pytest.approx(1.4, abs=0.25)
    assert abs(est.slope) < 0.01


def test_legend_anchors_times_baseline_and_all_six_shelves(krn_analysis: DocumentAnalysis) -> None:
    with fitz.open(REPO_ROOT / "samples" / "blank.pdf") as doc:
        page = doc.load_page(0)
        anchors = extract_legend_anchors(page)
        pix = page.get_pixmap(dpi=krn_analysis.pages[0].dpi, alpha=False)
    blank_rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    blank_gray = cv2.cvtColor(blank_rgb, cv2.COLOR_RGB2GRAY)
    s = krn_analysis.pages[0].dpi / 25.4

    legend = [a for a in anchors if a.index > 0]
    # «2. Косилка КРН – 2.1» must NOT become a legend anchor
    assert len(legend) == 9
    assert all(a.following_text != "2.1" for a in legend)
    bases = sorted({round(a.baseline_y_mm, 2) for a in legend})
    assert bases == [155.38, 161.94, 168.47]

    pg = krn_analysis.pages[0]
    callouts = [b.strokes_mm for b in pg.blocks if b.kind == "callout_drawing"]
    diagram_blocks = [
        b for b in pg.blocks if b.kind == "short_label" and find_legend_anchor(b.bbox_mm, anchors) is None
    ]
    legend_blocks = [
        b for b in pg.blocks if b.kind == "short_label" and find_legend_anchor(b.bbox_mm, anchors) is not None
    ]
    assert len(diagram_blocks) == 6
    assert len(legend_blocks) == 6

    sources: list[str] = []
    for blk in diagram_blocks:
        shelf = detect_leader_shelf(blk.bbox_mm, blank_gray=blank_gray, px_per_mm=s, callout_strokes=callouts)
        assert shelf is not None, blk.id
        assert -0.45 <= shelf.y_mm - blk.bbox_mm[3] <= 3.2
        assert shelf.x0_mm <= 0.5 * (blk.bbox_mm[0] + blk.bbox_mm[2]) + 0.8
        assert shelf.x1_mm >= blk.bbox_mm[0] - 0.8
        sources.append(shelf.source)
    assert sorted(sources) == ["handwritten", "handwritten", "handwritten", "printed", "printed", "printed"]

    for blk in legend_blocks:
        a = find_legend_anchor(blk.bbox_mm, anchors)
        assert a is not None
        assert 0.0 <= a.dash_x_mm - blk.bbox_mm[2] <= 4.5


def test_fit_x_height_and_row_collision_detector() -> None:
    cfg = BaselineGravityConfig()
    xh = fit_x_height_mm(5.69, cfg)
    assert 1.75 <= xh <= 2.05
    # Tighter 4.2 mm grid shrinks x-height automatically
    assert fit_x_height_mm(4.2, cfg) < xh
    # Disabled auto-fit honours profile x-height
    no_fit = BaselineGravityConfig(auto_fit_height=False)
    assert fit_x_height_mm(5.69, no_fit, profile_x_height_mm=2.4) == pytest.approx(2.4)

    # Clean rows 5.69 mm apart at xh=1.83: no x-overlap between tail (x=10) and cap (x=30)
    row0 = [[(10.0, 20.0), (10.0, 21.83)], [(30.0, 20.0), (30.0, 18.2)]]
    row1 = [[(10.0, 23.75), (10.0, 25.69)], [(30.0, 21.96), (30.0, 25.69)]]
    assert find_colliding_rows([row0, row1]) == set()
    # Direct x-aligned collision between row 0 descender and row 1 ascender
    bad_row1 = [[(10.0, 21.5), (10.0, 25.69)]]
    assert find_colliding_rows([row0, bad_row1]) == {0, 1}
    # Diagonal strokes between sparse vertices must also be sampled (cross at x=12)
    diag0 = [[(10.0, 20.0), (14.0, 22.4)]]
    diag1 = [[(14.0, 22.0), (10.0, 20.6)]]
    assert find_colliding_rows([diag0, diag1]) == {0, 1}
    assert len(densify_strokes([[(0.0, 0.0), (5.0, 0.0)]], 0.25)) >= 20


def test_single_source_of_truth_settings_and_legacy_migration(client: TestClient) -> None:
    body = client.get("/api/settings").json()
    assert body["gravity"]["enabled"] is True
    assert body["gravity"]["baseline_offset_mm"] == 0.15
    assert body["gravity"]["auto_squeeze_min"] == 0.78
    assert body["baseline_offset_mm"] == 0.15
    assert body["snap_to_baseline"] is True

    # Legacy flat patch updates the unified config
    r = client.patch("/api/settings", json={"baseline_offset_mm": 0.4, "snap_to_baseline": False})
    assert r.status_code == 200
    assert r.json()["gravity"]["baseline_offset_mm"] == 0.4
    assert r.json()["gravity"]["enabled"] is False

    # Canonical nested patch wins and updates flat mirrors
    r2 = client.patch(
        "/api/settings",
        json={"gravity": {"enabled": True, "baseline_offset_mm": 0.25, "table_align_mode": "bottom_gravity"}},
    )
    assert r2.status_code == 200
    assert r2.json()["baseline_offset_mm"] == 0.25
    assert r2.json()["gravity"]["table_align_mode"] == "bottom_gravity"

    # Persisted settings.json stores ONLY the nested gravity object (no duplicated flat knobs)
    raw = json.loads(get_settings_store().path.read_text(encoding="utf-8"))
    assert "gravity" in raw
    for k in ("snap_to_baseline", "baseline_offset_mm", "baseline_jitter_mm", "auto_fit_line_height"):
        assert k not in raw

    # Old Stage 1-3 settings JSON without `gravity` migrates transparently
    legacy = AppSettings.model_validate(
        {"snap_to_baseline": False, "baseline_offset_mm": 0.6, "auto_fit_line_height": False}
    )
    assert legacy.gravity.enabled is False
    assert legacy.gravity.baseline_offset_mm == 0.6
    assert legacy.gravity.auto_fit_height is False
    assert BaselineGravityConfig.from_legacy_float(1.15).baseline_offset_mm == 0.15
    assert BaselineGravityConfig.from_legacy_float(0.8).baseline_offset_mm == 0.8


def test_demo_state_uses_unified_gravity_and_disabled_keeps_source_float(client: TestClient) -> None:
    st = client.get("/api/handwriting/state").json()
    assert st["gravity"]["baseline_offset_mm"] == 0.15
    assert st["float_above_line_mm"] == 0.15

    from backend.app.services.handwriting.sheet_synthesis import get_page_layout

    rule_y = get_page_layout(0)[2][0].y_bottom_mm
    r = client.post("/api/handwriting/preview-demo-sheet", json={"include_table": False})
    assert r.status_code == 200
    on_lines = [ln["baseline_y_mm"] for ln in r.json()["lines"]]
    assert on_lines[0] == pytest.approx(rule_y - 0.15, abs=0.065)

    client.patch("/api/settings", json={"gravity": {"enabled": False}})
    r_off = client.post("/api/handwriting/preview-demo-sheet", json={"include_table": False})
    off_lines = [ln["baseline_y_mm"] for ln in r_off.json()["lines"]]
    assert off_lines[0] == pytest.approx(rule_y - DEFAULT_SOURCE_FLOAT_MM, abs=1e-3)

    # Legacy Stage 3 demo slider PATCH maps onto AppSettings.gravity
    st2 = client.patch("/api/handwriting/state", json={"float_above_line_mm": 0.3}).json()
    assert st2["gravity"]["baseline_offset_mm"] == 0.3
    assert get_settings_store().get().gravity.baseline_offset_mm == 0.3


def test_patch_state_switches_active_profile_and_rebuilds_pipeline(
    client: TestClient, krn_analysis: object
) -> None:
    del krn_analysis
    client.post("/api/documents/demo")
    first = client.post("/api/handwriting/profiles/generate", json={"candidates": 16}).json()["profile"]
    client.post(f"/api/handwriting/profiles/{first['id']}/commit", json={})
    second = client.post("/api/handwriting/profiles/generate", json={"candidates": 16}).json()["profile"]
    client.patch("/api/handwriting/state", json={"use_pipeline": True})
    client.post("/api/pipeline/build", json={"page_index": 0, "run_ocr": True})

    missing = client.patch("/api/handwriting/state", json={"active_profile_id": "no-such-profile"})
    assert missing.status_code == 404

    st = client.patch("/api/handwriting/state", json={"active_profile_id": first["id"]})
    assert st.status_code == 200
    assert st.json()["active_profile_id"] == first["id"]
    pg = client.get("/api/pipeline/pages/0").json()
    rendered = {
        b["rendered_with_profile_id"]
        for b in pg["blocks"]
        if b["source_mode"] == "synthesize" and b["strokes_mm"]
    }
    assert rendered == {first["id"]}
    assert second["id"] != first["id"]


def test_inkflow_manifest_canonical_and_legacy_archive_open(client: TestClient) -> None:
    client.post("/api/documents/demo")
    client.post("/api/handwriting/preview-demo-sheet", json={"include_table": False})
    resp = client.get("/api/project/download?name=gravity")
    assert resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["settings"]["gravity"]["baseline_offset_mm"] == 0.15
        assert "baseline_offset_mm" not in manifest["settings"]
        blocks = json.loads(zf.read("blocks.json"))
        assert blocks["version"] == 2

        # Forge a Stage 3 archive: list blocks.json + float_above_line_mm=1.15 + no gravity
        old_manifest = json.loads(json.dumps(manifest))
        old_manifest["settings"].pop("gravity")
        old_manifest["settings"]["baseline_offset_mm"] = 0.15
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as old:
            old.writestr("manifest.json", json.dumps(old_manifest))
            old.writestr(
                "handwriting.json",
                json.dumps({"float_above_line_mm": 1.15, "demo_enabled": True}),
            )
            old.writestr("blocks.json", "[]")
            old.write(REPO_ROOT / "samples" / "blank.pdf", "documents/blank.pdf")
    opened = client.post(
        "/api/project/open", files={"file": ("old.inkflow", buf.getvalue(), "application/zip")}
    )
    assert opened.status_code == 200
    assert opened.json()["manifest"]["settings"]["gravity"]["baseline_offset_mm"] == 0.15


def test_modal_value_survives_even_bimodal_median_gap() -> None:
    """4 bins [39.97, 39.65, 38.34, 38.23]: median 38.998 sits in a gap wider than ±0.612 window."""
    import numpy as np

    from backend.app.services.baseline_gravity.detector import _modal_value

    values = np.array([39.97261745, 39.65190123, 38.34491249, 38.2253572])
    weights = np.array([5.29150262, 4.89897949, 2.64575131, 1.41421356])
    out = _modal_value(values, weights, 0.08)
    assert np.isfinite(out)
    assert float(values.min()) - 0.08 <= out <= float(values.max()) + 0.08
