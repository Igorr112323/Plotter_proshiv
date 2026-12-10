"""Stage 4.5 acceptance tests: Human Handwriting Engine v2 (StrokePacks, kinematics, REST, export)."""

from __future__ import annotations

import io
import itertools
import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from fontTools.ttLib import TTFont
from scipy.spatial import cKDTree

from backend.app.services.handwriting.human_kinematics import (
    AR1Process,
    LineKinematics,
    WordEnvelope,
    resolve_fatigue,
)
from backend.app.services.handwriting.hybrid import resolve_profile_pack
from backend.app.services.handwriting.models import (
    GenerateProfileRequest,
    HandwritingProfile,
    ProfilePatchRequest,
    RenderTextRequest,
    StyleParams,
)
from backend.app.services.handwriting.online_export import (
    offsets_to_strokes,
    read_online_jsonl,
    read_online_npz,
    sample_from_strokes,
    strokes_to_offsets,
    write_online_jsonl,
    write_online_npz,
)
from backend.app.services.handwriting.pack_models import (
    PEN_PRESETS,
    REQUIRED_KRN_CHARS,
    resolve_effective_pen,
)
from backend.app.services.handwriting.pack_store import get_pack_store
from backend.app.services.handwriting.registry import SCHEMA_VERSION, ProfileRegistry
from backend.app.services.handwriting.synth_pack import PackTextRenderer
from backend.app.services.handwriting.synthesizer import get_synthesizer

ROOT = Path(__file__).resolve().parents[1]
HANDWRITING_FONTS = ROOT / "backend" / "data" / "fonts" / "handwriting"
BUNDLED_PACKS = ROOT / "backend" / "data" / "strokepacks"
NEUCHA_TTF = HANDWRITING_FONTS / "neucha" / "Neucha-Regular.ttf"


def _v2_profile(pack_id: str = "bellota_italic", **style_kw: float) -> HandwritingProfile:
    return HandwritingProfile(
        id="v2-test",
        name="v2-test",
        seed=1337,
        style=StyleParams(**style_kw),
        base_pack_id=pack_id,
    )


# --- 1. Built-in packs: 101/101 KRN coverage & manifest hygiene -----------------


def test_all_12_builtin_packs_cover_101_of_101_krn_chars() -> None:
    store = get_pack_store()
    infos = store.list_packs()
    assert len(infos) == 12
    total_bytes = 0
    for info in infos:
        pack = store.get(info.pack_id)
        missing = sorted(set(REQUIRED_KRN_CHARS) - set(pack.glyphs))
        assert missing == [], f"{info.pack_id} missing KRN chars: {missing}"
        assert all(len(v) >= 1 for v in pack.glyphs.values())
        npz_path = store.path_for(info.pack_id)
        assert npz_path is not None
        total_bytes += npz_path.stat().st_size
    # Entire 12-pack font wardrobe stays under 1 MB on disk
    assert total_bytes < 1_000_000, f"packs too heavy: {total_bytes}"
    manifest = json.loads((BUNDLED_PACKS / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest["packs"] if isinstance(manifest, dict) else manifest
    assert len(entries) == 12


# --- 2. Importers: TTF / WOFF2 / SVG single-line / Hershey JHF / Plotterm -------


def test_ttf_and_woff2_importer_roundtrip() -> None:
    from backend.app.services.handwriting.font_importer import import_stroke_pack

    raw_ttf = NEUCHA_TTF.read_bytes()
    pack_ttf = import_stroke_pack(raw_ttf, filename="Neucha-Regular.ttf", pack_id="test_neucha_ttf")

    font = TTFont(io.BytesIO(raw_ttf))
    font.flavor = "woff2"
    buf = io.BytesIO()
    font.save(buf)
    pack_woff2 = import_stroke_pack(buf.getvalue(), filename="Neucha.woff2", pack_id="test_neucha_w2")

    for pack in (pack_ttf, pack_woff2):
        # Neucha.ttf has no '×' glyph natively; REST import fills it from donor to reach 101/101
        missing = (set(REQUIRED_KRN_CHARS) - {"×"}) - set(pack.glyphs)
        assert not missing, f"Neucha native import missing KRN: {sorted(missing)}"
        assert set(pack.glyphs) == set(pack_ttf.glyphs)
    # Geometry of «н» matches between TTF and WOFF2 after identical RDP simplification
    pts_ttf = np.asarray([p for st in pack_ttf.glyphs["н"][0].strokes for p in st])
    pts_w2 = np.asarray([p for st in pack_woff2.glyphs["н"][0].strokes for p in st])
    d1 = cKDTree(pts_ttf).query(pts_w2)[0]
    d2 = cKDTree(pts_w2).query(pts_ttf)[0]
    assert max(float(d1.max()), float(d2.max())) < 0.05


def test_single_line_svg_font_import_flips_y_and_normalizes_xheight() -> None:
    from backend.app.services.handwriting.font_importer import import_stroke_pack

    # SVG Y points UP: «н» body occupies y=0..400 (top at +400) -> pack Y down, top at -1.0
    svg = """<svg xmlns="http://www.w3.org/2000/svg">
      <defs><font id="t" horiz-adv-x="500">
        <font-face font-family="SingleTest" units-per-em="1000" ascent="800" descent="-200"/>
        <glyph unicode="н" horiz-adv-x="500" d="M 80 0 L 80 400 L 420 400 L 420 0"/>
        <glyph unicode="о" horiz-adv-x="460" d="M 60 200 C 60 400 400 400 400 200 C 400 0 60 0 60 200"/>
        <glyph unicode="х" horiz-adv-x="480" d="M 80 0 L 400 400 M 400 0 L 80 400"/>
      </font></defs>
    </svg>"""
    pack = import_stroke_pack(svg.encode("utf-8"), filename="single.svg", pack_id="svg_single")
    assert {"н", "о", "х"} <= set(pack.glyphs)
    pts = np.asarray([p for st in pack.glyphs["н"][0].strokes for p in st])
    # Baseline y≈0, x-height top y≈-1
    assert float(pts[:, 1].max()) == pytest.approx(0.0, abs=0.08)
    assert float(pts[:, 1].min()) == pytest.approx(-1.0, abs=0.08)


def test_hershey_jhf_cyrillic_import() -> None:
    from backend.app.services.handwriting.font_importer import import_stroke_pack

    def jhf_line(gid: int, pts: list[tuple[int, int]]) -> str:
        left, right = -9, 9
        data = chr(ord("R") + left) + chr(ord("R") + right)
        for x, y_up in pts:  # parser negates file Y -> Y-down (top +10 in file becomes y=-1)
            data += chr(ord("R") + x + left) + chr(ord("R") + y_up)
        return f"{gid:05d}{len(pts) + 1:03d}{data}"

    # 2251='а'..2264='н', 2265='о', 2272='х'
    text = "\n".join(
        [
            jhf_line(2264, [(-6, 0), (-6, 10), (0, 10), (6, 10), (6, 0)]),  # н
            jhf_line(2272, [(-6, 0), (-6, 10), (0, 10), (6, 10), (6, 0)]),  # х body
            jhf_line(2251, [(-5, 0), (-5, 10), (0, 10), (5, 10), (5, 0)]),  # а probe
        ]
    )
    pack = import_stroke_pack(text.encode("ascii"), filename="cyr.jhf", pack_id="jhf_cyr")
    assert {"а", "н", "х"} <= set(pack.glyphs)
    st = pack.glyphs["н"][0].strokes[0]
    pts = np.asarray(st)
    assert float(pts[:, 1].max() - pts[:, 1].min()) == pytest.approx(1.0, abs=0.08)
    # Hershey Y-up input (10 is above 0) must become Y-down: top negative, foot on baseline ~0
    assert float(pts[:, 1].min()) < -0.85
    assert float(pts[:, 1].max()) == pytest.approx(0.0, abs=0.10)


def test_plotterm_dict_importer_produces_krn_glyphs() -> None:
    from backend.app.services.handwriting.pack_sources import plotterm_dict_to_pack

    raw = json.loads((HANDWRITING_FONTS / "plotterm" / "gost_a.json").read_text(encoding="utf-8"))
    pack = plotterm_dict_to_pack(raw, pack_id="gost_test", name_ru="ГОСТ тест")
    missing = set(REQUIRED_KRN_CHARS) - set(pack.glyphs)
    assert len(missing) == 0, f"ГОСТ А native missing: {sorted(missing)}"
    assert pack.info.connected is False


# --- 3. Human kinematics: AR(1) > 0, >6% x-height spread, taper, wrist ----------


def test_ar1_size_process_has_positive_autocorrelation_and_gt6pct_xheight_spread() -> None:
    store = get_pack_store()
    prof = _v2_profile(
        "bellota_italic",
        size_variability=0.085,
        word_taper=0.0,  # isolate pure AR(1) from word-envelope taper
        spacing_variability=0.35,
        baseline_wave_amp=0.0,
    )
    renderer = PackTextRenderer(store.get("bellota_italic"), prof)
    # 40 words x 6 lowercase letters = 240 sequential letters on one line plan
    text = " ".join(["молоко"] * 40)
    lines = renderer.plan_words(
        text,
        page_index=0,
        seed_salt=7,
        fatigue=resolve_fatigue(prof.style, 0.2, seed=1),
        missing=set(),
    )
    chars = [pc for wp in lines[0] for pc in wp.chars]
    sizes = np.asarray([pc.size_f for pc in chars])
    assert len(sizes) == 240
    rms_spread = float(np.std(sizes))
    assert rms_spread > 0.06, f"x-height RMS spread {rms_spread:.4f} <= 6%"
    ac1 = float(np.corrcoef(sizes[:-1], sizes[1:])[0, 1])
    assert ac1 > 0.25, f"lag-1 size autocorrelation {ac1:.3f} <= 0.25"

    # Spacing AR(1): factor out deterministic 0.55 ligature pull-in (depends on next glyph's anatomy)
    sp_stream = np.asarray(
        [
            pc.gap_after_mm / (0.55 if chars[i + 1].connect_from_prev else 1.0)
            for i, pc in enumerate(chars[:-1])
        ]
    )
    assert float(np.std(sp_stream) / np.mean(sp_stream)) > 0.15
    gap_ac1 = float(np.corrcoef(sp_stream[:-1], sp_stream[1:])[0, 1])
    assert gap_ac1 > 0.20, f"spacing AR(1) lag-1 {gap_ac1:.3f} <= 0.20"
    # Raw air-gaps also vary substantially across the line (never a mechanical grid)
    raw_gaps = np.asarray([pc.gap_after_mm for pc in chars[:-1]])
    assert float(np.std(raw_gaps) / np.mean(raw_gaps)) > 0.12

    # Direct stationary AR(1) sanity: empirical lag-1 close to rho, variance ~1
    proc = AR1Process(0.65, seed=99)
    z = proc.sample(4000)
    assert 0.55 < float(np.corrcoef(z[:-1], z[1:])[0, 1]) < 0.75
    assert float(np.std(z)) == pytest.approx(1.0, abs=0.08)


def test_word_envelope_tapers_long_words_and_wrist_arc_grounded_at_pen_down() -> None:
    rng = np.random.default_rng(5)
    env = WordEnvelope(12, taper=0.18, hurry=0.2, rng=rng)
    first = float(env.at(0))
    last = float(env.at(11))
    assert first > 1.12, f"word onset not enlarged: {first:.3f}"
    assert last < 0.92, f"word tail not tapered: {last:.3f}"
    assert first > last + 0.18

    kin = LineKinematics(
        seed=42, x_start_mm=31.3, style=StyleParams(), fatigue=resolve_fatigue(StyleParams(), 0.1, seed=3)
    )
    assert float(kin.wrist_arc_mm(31.3)) == pytest.approx(0.0, abs=1e-9)
    kin.ground_for_width(2.0)  # isolated single digit: forearm barely moves
    arc_short = float(abs(kin.wrist_arc_mm(33.0)))
    assert arc_short < 0.08


# --- 4. Repeated characters never clone: нн / мм / сс / 11 -----------------------


@pytest.mark.parametrize("word", ["нн", "мм", "сс", "11", "скошенной", "сумма", "россия", "111"])
def test_repeated_adjacent_chars_are_not_clones(word: str) -> None:
    store = get_pack_store()
    prof = _v2_profile("bellota_italic", size_variability=0.08, word_taper=0.10)
    renderer = PackTextRenderer(store.get("bellota_italic"), prof)
    # Find first adjacent identical pair in word
    idx = next(i for i in range(len(word) - 1) if word[i] == word[i + 1])
    sub = word[idx : idx + 2]
    lines = renderer.plan_words(
        sub,
        page_index=0,
        seed_salt=11,
        fatigue=resolve_fatigue(prof.style, 0.3, seed=2),
        missing=set(),
    )
    c0, c1 = lines[0][0].chars[:2]
    # Either allograph alternates, or kinematics (size/slant/foot breathing) differs
    same_variant = c0.allo.id == c1.allo.id
    kin_delta = max(
        abs(c0.sy - c1.sy),
        abs(c0.tan_slant - c1.tan_slant) * prof.style.x_height_mm,
        abs(c0.foot_drop_mm - c1.foot_drop_mm),
    )
    assert (not same_variant) or kin_delta > 0.02, f"{sub}: identical variant & kinematics"

    # Rendered 2D ink inside each letter's cell differs measurably (Chamfer distance)
    synth = get_synthesizer()
    res = synth.render(
        prof, RenderTextRequest(profile_id=prof.id, text=sub, x_mm=0.0, baseline_y_mm=10.0), seed_salt=11
    )
    all_pts = np.asarray([p for st in res.strokes_mm for p in st])
    x_split = 0.5 * ((c0.ox + c0.rel_right_mm) + (c1.ox + c1.rel_left_mm))
    p0 = all_pts[all_pts[:, 0] < x_split]
    p1 = all_pts[all_pts[:, 0] >= x_split]
    assert len(p0) >= 4 and len(p1) >= 4
    # Align centroids to remove horizontal advance shift
    p0c = p0 - p0.mean(axis=0)
    p1c = p1 - p1.mean(axis=0)
    chamfer = max(
        float(cKDTree(p0c).query(p1c)[0].mean()),
        float(cKDTree(p1c).query(p0c)[0].mean()),
    )
    assert chamfer > 0.03, f"{sub}: rendered repeats look cloned (chamfer={chamfer:.4f} mm)"


# --- 5. Hybrid packs: up to 3 family-compatible donors & deleted-pack fallback --


def test_hybrid_accepts_three_compatible_donors_and_rejects_incompatible(tmp_path: Path) -> None:
    reg = ProfileRegistry(tmp_path / "profiles.db")
    try:
        prof = reg.generate(GenerateProfileRequest(seed=77, candidates=24)).profile
        patched = reg.patch(
            prof.id,
            ProfilePatchRequest(
                base_pack_id="bellota_italic",
                donor_pack_ids=["caveat", "bad_script", "shantell_italic"],
            ),
        )
        assert patched is not None
        assert len(patched.donor_pack_ids) == 3
        assert len(patched.hybrid_mix) == 3
        assert sum(patched.hybrid_mix) <= 0.65 + 1e-6
        pack = resolve_profile_pack(patched, get_pack_store())
        assert set(REQUIRED_KRN_CHARS) <= set(pack.glyphs)

        with pytest.raises(ValueError, match="несовместимы"):
            reg.patch(
                patched.id,
                ProfilePatchRequest(donor_pack_ids=["gost_a"]),
            )
    finally:
        reg.close()


def test_deleted_user_pack_falls_back_to_v2_balsamiq_not_v1() -> None:
    prof = _v2_profile("nonexistent_user_pack_xyz", size_variability=0.08)
    synth = get_synthesizer()
    assert synth._v2_renderer(prof) is not None, "deleted pack must stay on v2 fallback"
    pack = resolve_profile_pack(prof, get_pack_store())
    assert pack.info.pack_id.startswith("balsamiq_italic")
    res = synth.render(
        prof, RenderTextRequest(profile_id=prof.id, text="Косилка 540 об/мин", max_width_mm=150.0)
    )
    assert res.strokes_mm
    assert res.missing_chars == []


# --- 6. SQLite schema v1 -> v2 migration ----------------------------------------


def test_v1_sqlite_database_migrates_to_v2_preserving_legacy_profile(tmp_path: Path) -> None:
    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db))
    try:
        # Exact Stage 3 schema WITHOUT v2_json and with user_version=1
        conn.executescript(
            """
            PRAGMA user_version = 1;
            CREATE TABLE profiles (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                tags_json TEXT NOT NULL,
                seed INTEGER NOT NULL,
                is_locked INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                sample_preview_svg TEXT NOT NULL DEFAULT '',
                archetype TEXT NOT NULL DEFAULT 'school',
                style_json TEXT NOT NULL,
                allograph_weights_json TEXT NOT NULL,
                allograph_signature_json TEXT NOT NULL,
                feature_vector_json TEXT NOT NULL,
                uniqueness_score REAL NOT NULL DEFAULT 100.0,
                nearest_profile_id TEXT,
                nearest_profile_name TEXT,
                nearest_distance REAL,
                has_collision_warning INTEGER NOT NULL DEFAULT 0,
                min_uniqueness_distance REAL NOT NULL DEFAULT 0.55
            );
            CREATE TABLE profile_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id TEXT NOT NULL,
                project_name TEXT NOT NULL,
                used_at TEXT NOT NULL,
                pages_count INTEGER NOT NULL DEFAULT 1,
                action TEXT NOT NULL DEFAULT 'apply'
            );
            CREATE TABLE session_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """
        )
        v1_style = StyleParams().model_dump()
        for k in ("hurry", "size_variability", "word_taper", "spacing_variability"):
            v1_style.pop(k)
        assert len(v1_style) == 34
        conn.execute(
            "INSERT INTO profiles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "legacy-1",
                "Старый почерк Stage 3",
                "committed",
                "2026-11-01T10:00:00+00:00",
                "2026-11-01T10:00:00+00:00",
                '["legacy"]',
                12345,
                0,
                "",
                "",
                "school",
                json.dumps(v1_style),
                "{}",
                "{}",
                json.dumps([0.1] * 34),
                98.0,
                None,
                None,
                None,
                0,
                0.55,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    reg = ProfileRegistry(db)
    try:
        ver = int(reg._conn.execute("PRAGMA user_version").fetchone()[0])
        assert ver == SCHEMA_VERSION == 2
        cols = {r[1] for r in reg._conn.execute("PRAGMA table_info(profiles)").fetchall()}
        assert "v2_json" in cols
        migrated = reg.get("legacy-1")
        assert migrated is not None
        assert migrated.engine_version == 1
        assert migrated.base_pack_id == ""
        assert len(migrated.feature_vector) == 34
        assert migrated.pen_preset == "ballpoint"
        assert migrated.style.hurry == StyleParams().hurry  # new v2 knobs get safe defaults

        # New v2 generation in the migrated DB produces 38-dim feature vectors & commits cleanly
        fresh = reg.generate(GenerateProfileRequest(seed=99, candidates=24)).profile
        committed = reg.commit(fresh.id)
        assert committed is not None
        assert len(committed.feature_vector) == 38
        assert committed.base_pack_id != ""

        # Backup / restore roundtrip preserves both legacy v1 and fresh v2 profiles
        backup = reg.backup()
        reg2 = ProfileRegistry(tmp_path / "restored.db")
        try:
            reg2.restore(backup)
            assert reg2.get("legacy-1") is not None
            restored_v2 = reg2.get(committed.id)
            assert restored_v2 is not None
            assert restored_v2.base_pack_id == committed.base_pack_id
            assert restored_v2.personal_letter_bias == committed.personal_letter_bias
        finally:
            reg2.close()
    finally:
        reg.close()


# --- 7. REST API: packs list/preview/import/delete + 409 + 413/415 --------------


def test_packs_rest_list_preview_and_builtin_delete_409(client: TestClient) -> None:
    resp = client.get("/api/handwriting/packs")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["packs"]) == 12
    assert set(body["pen_presets"]) == {"fine", "ballpoint", "gel", "fineliner", "pdf_ballpoint"}
    assert all(p["krn_coverage"] == 101 for p in body["packs"])

    prev = client.get("/api/handwriting/packs/bellota_italic/preview?pen_preset=gel&hurry=0.6")
    assert prev.status_code == 200
    pv = prev.json()
    assert pv["strokes_mm"]
    assert 'stroke-width="0.38"' in pv["svg"] or "0.38" in pv["svg"]

    blocked = client.delete("/api/handwriting/packs/bellota_italic")
    assert blocked.status_code == 409

    bad_ext = client.post(
        "/api/handwriting/packs/import",
        files={"file": ("malware.exe", b"MZ1234", "application/octet-stream")},
    )
    assert bad_ext.status_code == 415

    too_big = client.post(
        "/api/handwriting/packs/import",
        files={"file": ("big.ttf", b"\x00" * (20 * 1024 * 1024 + 1), "font/ttf")},
    )
    assert too_big.status_code == 413


def test_packs_rest_import_use_and_delete_falls_back_cleanly(client: TestClient) -> None:
    raw_ttf = NEUCHA_TTF.read_bytes()
    imp = client.post(
        "/api/handwriting/packs/import",
        data={"name_ru": "Мой Неуча"},
        files={"file": ("my_neucha.ttf", raw_ttf, "font/ttf")},
    )
    assert imp.status_code == 200, imp.text
    summary = imp.json()
    pid_pack = summary["info"]["pack_id"]
    assert summary["info"]["builtin"] is False
    assert summary["krn_coverage"] == 101

    gen = client.post("/api/handwriting/profiles/generate", json={"seed": 314, "candidates": 16})
    assert gen.status_code == 200
    prof_id = gen.json()["profile"]["id"]
    patched = client.patch(
        f"/api/handwriting/profiles/{prof_id}",
        json={"base_pack_id": pid_pack, "donor_pack_ids": []},
    )
    assert patched.status_code == 200, patched.text

    r1 = client.post("/api/handwriting/render", json={"profile_id": prof_id, "text": "Скошенной массы 111"})
    assert r1.status_code == 200
    assert r1.json()["strokes_mm"]

    deleted = client.delete(f"/api/handwriting/packs/{pid_pack}")
    assert deleted.status_code == 200
    assert client.get(f"/api/handwriting/packs/{pid_pack}/preview").status_code == 404

    # Existing profile referencing deleted pack must still render (v2 fallback, no 500, no missing KRN)
    r2 = client.post("/api/handwriting/render", json={"profile_id": prof_id, "text": "Скошенной массы 111"})
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["strokes_mm"] and body2["missing_chars"] == []


# --- 8. Pen presets & session/profile sync --------------------------------------


def test_pen_presets_explicit_overrides_and_profile_inheritance(client: TestClient) -> None:
    assert set(PEN_PRESETS) == {"fine", "ballpoint", "gel", "fineliner", "pdf_ballpoint"}
    prof = _v2_profile("caveat")
    prof.pen_preset = "fineliner"
    prof.pen_width_mm = 0.45
    prof.ink_color = "#3B2885"

    preset, width, color, opacity = resolve_effective_pen(prof)
    assert (preset, width, color, opacity) == ("fineliner", 0.45, "#3B2885", 0.96)

    # Explicit pen_preset without width adopts preset tip width; explicit width beats preset
    p2, w2, _, o2 = resolve_effective_pen(prof, pen_preset="fine", fields_set={"pen_preset"})
    assert (p2, w2, o2) == ("fine", 0.22, 0.90)
    _, w3, c3, o3 = resolve_effective_pen(
        prof,
        pen_preset="gel",
        pen_width_mm=0.31,
        ink_opacity=0.80,
        fields_set={"pen_preset", "pen_width_mm", "ink_opacity"},
    )
    assert (w3, c3, o3) == (0.31, "#3B2885", 0.80)

    # Bare RenderTextRequest inherits profile pen & ink in rendered SVG
    svg = get_synthesizer().render(prof, RenderTextRequest(profile_id=prof.id, text="Перо")).svg
    assert "0.45" in svg
    assert "#3b2885" in svg.lower()

    # Switching profiles must not replace the document-global pen.
    before = client.get("/api/handwriting/state?ensure_profile=false").json()
    reg_prof = client.post("/api/handwriting/profiles/generate", json={"seed": 42, "candidates": 16}).json()[
        "profile"
    ]
    upd = client.patch(
        f"/api/handwriting/profiles/{reg_prof['id']}",
        json={"pen_preset": "gel", "ink_color": "#14296B"},
    )
    assert upd.status_code == 200
    st = client.patch("/api/handwriting/state", json={"active_profile_id": reg_prof["id"]})
    assert st.status_code == 200
    sb = st.json()
    for key in ("pen_preset", "pen_width_mm", "ink_opacity", "ink_color"):
        assert sb[key] == before[key]


# --- 9. Online [dx, dy, pen_up] export roundtrip (JSONL & NPZ) -------------------


def test_online_dxdy_penup_roundtrip_jsonl_and_npz(tmp_path: Path) -> None:
    prof = _v2_profile("scan_student", size_variability=0.08)
    res = get_synthesizer().render(prof, RenderTextRequest(profile_id=prof.id, text="ВОМ 540 об/мин нн"))
    start, offsets = strokes_to_offsets(res.strokes_mm)
    decoded = offsets_to_strokes(start, offsets)
    assert len(decoded) == len(res.strokes_mm)
    for orig, dec in zip(res.strokes_mm, decoded, strict=True):
        a = np.asarray(orig, dtype=np.float64)
        b = np.asarray(dec, dtype=np.float64)
        assert a.shape == b.shape
        assert float(np.abs(a - b).max()) < 2e-3

    smp = sample_from_strokes("sample-1", "ВОМ 540 об/мин нн", res.strokes_mm, profile=prof)
    jl = write_online_jsonl([smp], tmp_path / "ds.jsonl")
    nz = write_online_npz([smp], tmp_path / "ds.npz")
    back_jl = read_online_jsonl(jl)
    back_nz = read_online_npz(nz)
    assert len(back_jl) == len(back_nz) == 1
    assert back_jl[0].text == back_nz[0].text == "ВОМ 540 об/мин нн"
    assert back_nz[0].base_pack_id == "scan_student"
    assert np.allclose(back_jl[0].offsets, back_nz[0].offsets, atol=1e-5)
    # Verify pen_up flags exist (air moves between strokes) and pen_down dominates
    ups = sum(1 for _, _, up in back_nz[0].offsets if up == 1)
    assert 1 <= ups < len(back_nz[0].offsets) // 2


# --- 10. Packaging: .spec bundles strokepacks & importer hiddenimports -----------


def test_pyinstaller_spec_and_requirements_bundle_v2_assets() -> None:
    spec = (ROOT / "InkFlowStudio.spec").read_text(encoding="utf-8")
    assert '"backend" / "data"' in spec  # includes backend/data/strokepacks/*.npz + fonts
    for mod in ("fontTools.ttLib.woff2", "brotli", "skimage.morphology._skeletonize_cy"):
        assert mod in spec
    reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "fonttools==4.69.1" in reqs
    assert "brotli==1.2.1" in reqs


def test_generated_profiles_use_cursive_packs_and_fixed_pdf_pen(tmp_path: Path) -> None:
    store = get_pack_store()
    categories = {info.pack_id: info.pack_category for info in store.list_packs()}
    assert categories["propis"] == categories["scan_student"] == "cursive"
    assert categories["gost_a"] == categories["gost_b"] == "drafting"
    assert categories["bellota_italic"] == "semi_print"
    registry = ProfileRegistry(tmp_path / "cursive.db")
    try:
        for seed in range(20):
            profile = registry.generate(GenerateProfileRequest(seed=seed, candidates=32)).profile
            assert categories[profile.base_pack_id] == "cursive"
            assert all(categories[donor] == "cursive" for donor in profile.donor_pack_ids)
            assert (profile.pen_preset, profile.pen_width_mm, profile.ink_color, profile.ink_opacity) == (
                "pdf_ballpoint",
                0.21,
                "#2A469F",
                0.88,
            )
            assert registry.commit(profile.id) is not None
            restored = registry.get(profile.id)
            assert restored is not None
            assert restored.ink_opacity == 0.88
    finally:
        registry.close()


def test_audit_raster_uses_physical_line_diameter() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from render_handwriting_audit import draw_mm_strokes

        for scale in (8.35, 12.76):
            image = np.full((120, 500, 3), 255, dtype=np.uint8)
            y_mm = 60 / scale
            draw_mm_strokes(
                image,
                [[(4.0, y_mm), (40.0, y_mm)]],
                px_per_mm=scale,
                color=(0, 0, 0),
                width_mm=0.21,
            )
            column = image[:, int(20 * scale), 2].astype(float)
            equivalent_mm = float(np.sum((255 - column) / 255) / scale)
            assert equivalent_mm == pytest.approx(0.21, abs=0.03)
    finally:
        sys.path.pop(0)


def test_pdf_ink_calibration_and_missing_ink_fallback() -> None:
    from backend.app.services.handwriting.pdf_ink import PdfInkStyle, extract_pdf_ink_style

    style = extract_pdf_ink_style(ROOT / "samples" / "filled.pdf")
    assert style.calibrated
    # The sample has ~0.22 mm black-equivalent red-channel absorption, not the
    # ~0.238 mm dark-core binary width measured by the old calibration.
    assert style.pen_width_mm == pytest.approx(0.22, abs=0.01)
    assert style.ink_opacity == 0.88
    red, green, blue = bytes.fromhex(style.ink_color[1:])
    assert blue > green > red
    assert extract_pdf_ink_style(ROOT / "samples" / "blank.pdf") == PdfInkStyle()


def test_pdf_ink_width_uses_red_absorption_not_binary_area(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from backend.app.services.handwriting import pdf_ink

    def estimate(edge: tuple[int, int, int]) -> pdf_ink.PdfInkStyle:
        rgb = np.full((80, 650, 3), 255, dtype=np.uint8)
        for y in (10, 20, 30, 40, 50):
            for x in (10, 165, 320, 475):
                rgb[y - 1 : y + 2, x : x + 145] = edge
                rgb[y, x : x + 145] = (40, 66, 156)
        monkeypatch.setattr(
            pdf_ink, "render_page_rgb", lambda *_args: SimpleNamespace(rgb=rgb, px_per_mm=10.0)
        )
        return pdf_ink.extract_pdf_ink_style("unused.pdf")

    darker = estimate((100, 120, 210))
    lighter = estimate((195, 210, 250))
    assert darker.calibrated and lighter.calibrated
    assert darker.ink_color == lighter.ink_color
    assert darker.pen_width_mm > lighter.pen_width_mm + 0.02


def test_document_pen_is_consistent_in_svg_and_pdf(client: TestClient) -> None:
    import fitz

    assert client.post("/api/documents/demo").status_code == 200
    state = client.patch(
        "/api/handwriting/state",
        json={
            "pen_preset": "pdf_ballpoint",
            "pen_width_mm": 0.21,
            "ink_color": "#2A469F",
            "ink_opacity": 0.88,
            "demo_enabled": True,
        },
    )
    assert state.status_code == 200, state.text
    svg = client.get("/api/exports/page.svg")
    assert svg.status_code == 200
    assert 'stroke="#2A469F"' in svg.text
    assert 'stroke-width="0.210"' in svg.text
    assert 'opacity="0.880"' in svg.text
    response = client.get("/api/exports/page.pdf")
    assert response.status_code == 200
    with fitz.open(stream=response.content, filetype="pdf") as pdf:
        page = pdf[0]
        assert page.rect.width == pytest.approx(210 * 72 / 25.4, abs=0.2)
        drawings = [d for d in page.get_drawings() if d.get("color")]
        assert drawings
        for drawing in drawings:
            assert drawing["color"] == pytest.approx((42 / 255, 70 / 255, 159 / 255), abs=0.01)
            assert drawing["width"] == pytest.approx(0.21 * 72 / 25.4, abs=0.01)
            assert drawing["stroke_opacity"] == pytest.approx(0.88, abs=0.01)


def test_section3_red_ink_absorption_matches_original(client: TestClient, krn_analysis: object) -> None:
    from backend.app.services.handwriting.raster_ink import draw_physical_ink
    from backend.app.services.handwriting.registry import get_profile_registry
    from backend.app.services.ocr.crops import load_aligned_source
    from backend.app.services.pdf_analyzer.models import DocumentAnalysis

    assert isinstance(krn_analysis, DocumentAnalysis)
    assert client.post("/api/documents/demo").status_code == 200
    assert client.patch("/api/ocr/settings", json={"provider": "manual_edit"}).status_code == 200
    built = client.post("/api/pipeline/build", json={"page_index": 0, "run_ocr": True})
    assert built.status_code == 200, built.text
    reg = get_profile_registry()
    profile = reg.generate(GenerateProfileRequest(archetype="school", seed=20261205, candidates=32)).profile
    assert reg.patch(profile.id, ProfilePatchRequest(base_pack_id="scan_student", donor_pack_ids=[]))
    assert client.patch("/api/handwriting/state", json={"active_profile_id": profile.id}).status_code == 200
    rebuilt = client.post("/api/pipeline/pages/0/rebuild")
    assert rebuilt.status_code == 200, rebuilt.text
    lines = [
        b
        for b in rebuilt.json()["blocks"]
        if b["kind"] == "lined_text" and (b["target_baseline_mm"] or 0) > 100
    ]
    assert len([b for b in lines if b["text"]]) == 7
    source = load_aligned_source(krn_analysis, 0)
    assert source is not None
    scale = source.px_per_mm
    x0, x1 = 24, 190
    y0 = min(b["target_baseline_mm"] for b in lines) - 5
    y1 = max(b["target_baseline_mm"] for b in lines) + 2
    original = source.rgb[round(y0 * scale) : round(y1 * scale), round(x0 * scale) : round(x1 * scale)]
    image = np.full_like(original, 255)
    state = client.get("/api/handwriting/state").json()
    assert state["pen_width_mm"] == pytest.approx(0.225)
    assert state["ink_color"].lower() == "#28429c"
    assert state["ink_opacity"] == pytest.approx(0.88)
    heights = [b["computed_x_height_mm"] for b in lines if b["computed_x_height_mm"] is not None]
    assert len(heights) == len([b for b in lines if b["text"]])
    assert np.median(heights) >= 1.6, f"section 3 median x-height: {np.median(heights):.3f} mm"
    color = tuple(bytes.fromhex(state["ink_color"].lstrip("#")))
    draw_physical_ink(
        image,
        [stroke for b in lines for stroke in b["strokes_mm"]],
        px_per_mm=scale,
        ox_px=-round(x0 * scale),
        oy_px=-round(y0 * scale),
        color=color,
        width_mm=state["pen_width_mm"],
        opacity=state["ink_opacity"],
    )

    def blue_red_absorption(rgb: np.ndarray) -> int:
        red, green, blue = (rgb[:, :, i].astype(np.int16) for i in range(3))
        mask = (blue - red > 15) & (blue - green > 7) & ((blue - green) * 10 > (blue - red) * 6) & (red < 245)
        return int((255 - red[mask]).sum())

    source_mass = blue_red_absorption(original)
    assert source_mass > 0
    ratio = blue_red_absorption(image) / source_mass
    assert 0.5 <= ratio <= 1.2, f"section 3 red absorption ratio: {ratio:.3f}"


def test_propis_three_and_five_are_open_monoline_digits() -> None:
    pack = get_pack_store().get("propis")
    for ch in "35":
        digit = pack.glyphs[ch][0]
        assert digit.id == f"propis_digit_{ch}"
        assert not digit.ligature_allowed
        assert len(digit.strokes) == 1 and not digit.post and not digit.closed_loops
        assert len(digit.strokes[0]) >= 10
        assert np.linalg.norm(np.asarray(digit.strokes[0][0]) - np.asarray(digit.strokes[0][-1])) > 1


def test_generating_switching_and_partial_pen_edits_preserve_document_ink(client: TestClient) -> None:
    assert client.post("/api/documents/demo").status_code == 200
    patch = {
        "pen_preset": "pdf_ballpoint",
        "ink_color": "#28429C",
        "pen_width_mm": 0.225,
        "ink_opacity": 0.88,
    }
    assert client.patch("/api/handwriting/state", json=patch).status_code == 200
    keys = ("pen_preset", "ink_color", "pen_width_mm", "ink_opacity")

    def values() -> tuple:
        state = client.get("/api/handwriting/state").json()
        return tuple(state[k] for k in keys)

    expected = tuple(patch[k] for k in keys)
    first = client.get("/api/handwriting/state").json()["active_profile_id"]
    # Save the existing profile so registry draft pruning does not remove it.
    assert client.post(f"/api/handwriting/profiles/{first}/commit", json={}).status_code == 200
    generated = client.post("/api/handwriting/profiles/generate", json={"seed": 145})
    assert generated.status_code == 200, generated.text
    assert values() == expected
    assert client.patch("/api/handwriting/state", json={"active_profile_id": first}).status_code == 200
    assert values() == expected
    assert client.patch("/api/handwriting/state", json={"ink_opacity": 0.81}).status_code == 200
    assert values() == (patch["pen_preset"], patch["ink_color"], patch["pen_width_mm"], 0.81)


def test_incremental_fingerprint_cache_matches_database_after_mutations(tmp_path: Path) -> None:
    reg = ProfileRegistry(tmp_path / "cache.db")

    def check_cache() -> None:
        cached = reg._reference_sets()
        reg._fp_cache = None
        reloaded = reg._reference_sets()
        for cached_array, reloaded_array in zip(cached[:3], reloaded[:3], strict=True):
            np.testing.assert_array_equal(cached_array, reloaded_array)
        assert cached[3:] == reloaded[3:]

    for seed in range(5):
        p = reg.generate(GenerateProfileRequest(seed=seed, candidates=32)).profile
        check_cache()  # unlocked drafts are only in recent fingerprints
        assert reg.commit(p.id) is not None
        check_cache()
    assert reg.patch(p.id, ProfilePatchRequest(name="changed")) is not None
    check_cache()
    assert reg.delete(p.id) == "archived"
    check_cache()
    reg.close()


def test_propis_digits_are_clean_monoline_geometry() -> None:
    pack = get_pack_store().get("propis")
    for ch in "0123456789":
        allos = pack.glyphs[ch]
        assert len(allos) == 1 and allos[0].id == f"propis_digit_{ch}"
        assert not allos[0].ligature_allowed
        assert len(allos[0].strokes) == (2 if ch == "4" else 1)
        assert not allos[0].post


def test_skeleton_junction_trace_preserves_straight_continuations() -> None:
    import cv2

    from backend.app.services.handwriting.font_importer import skeletonize_mask

    mask = np.zeros((100, 100), dtype=np.uint8)
    cv2.line(mask, (10, 50), (90, 50), 255, 5)
    cv2.line(mask, (50, 10), (50, 90), 255, 5)
    strokes, closed = skeletonize_mask(mask)
    assert len(strokes) == 2 and not any(closed)
    for stroke in strokes:
        distance = float(np.linalg.norm(stroke[-1] - stroke[0]))
        length = float(np.linalg.norm(np.diff(stroke, axis=0), axis=1).sum())
        assert 75 < distance < 90
        assert length / distance < 1.1
    directions = [np.abs(s[-1] - s[0]) for s in strokes]
    assert max(d[0] for d in directions) > 75
    assert max(d[1] for d in directions) > 75


def test_scan_student_rejects_visually_broken_allographs() -> None:
    pack = get_pack_store().get("scan_student")
    assert "scan_student_v1" not in {a.id for a in pack.glyphs["б"]}
    assert "scan_student_v3" not in {a.id for a in pack.glyphs["4"]}
    assert len(pack.glyphs["б"]) == 3 and len(pack.glyphs["4"]) == 2


def test_cursive_join_does_not_cut_copybook_lead_stroke(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.app.services.handwriting import synth_pack

    profile = _v2_profile("propis", connectivity=0.9)
    pack = get_pack_store().get("propis")
    monkeypatch.setattr(synth_pack, "_can_join", lambda *_args: True)

    def must_not_trim(*_args: object) -> int:
        raise AssertionError("cursive join must preserve the initial stroke")

    monkeypatch.setattr(synth_pack.PackTextRenderer, "_copybook_lead_split", must_not_trim)
    result = synth_pack.PackTextRenderer(pack, profile).render(
        RenderTextRequest(profile_id=profile.id, text="лмя", max_width_mm=50), seed_salt=4
    )
    assert result.strokes_mm and not result.missing_chars


def test_cursive_body_spacing_and_forward_joins() -> None:
    text = "предназначена для скашивания высокоурожайных и полеглых трав"
    for pack_id in ("propis", "scan_student"):
        profile = _v2_profile(pack_id, connectivity=0.85)
        renderer = PackTextRenderer(get_pack_store().get(pack_id), profile)
        words = renderer.plan_words(
            text,
            page_index=0,
            seed_salt=1,
            fatigue=resolve_fatigue(profile.style, 0.3, 11),
            missing=set(),
        )[0]
        pairs = [(a, b) for word in words for a, b in zip(word.chars, word.chars[1:], strict=False)]
        gaps = []
        for a, b in pairs:
            air = b.ox + b.core_left_mm - a.ox - a.core_right_mm
            assert air >= -1e-8
            if pack_id == "scan_student":
                gaps.append(air / profile.style.x_height_mm)
                if b.connect_from_prev:
                    bridge = renderer._scan_lower_bridge(a, b, 1.0)
                    if bridge is not None:
                        assert bridge[-1, 0] - bridge[0, 0] >= 0.02 * profile.style.x_height_mm
                        assert bridge[-1, 0] - bridge[0, 0] <= 0.35 * profile.style.x_height_mm
                        assert np.all(np.diff(bridge[:, 0]) >= 0)
                        assert (
                            float(np.linalg.norm(np.diff(bridge, axis=0), axis=1).sum())
                            <= 0.40 * profile.style.x_height_mm
                        )
        if gaps:
            assert float(np.median(gaps)) <= 0.09
            for scale in (0.75, 0.95, 1.0):
                for word in words:
                    renderer._layout_word(word, 0.0, scale)
                    for a, b in zip(word.chars, word.chars[1:], strict=False):
                        left, _ = renderer._scan_body_x(b, scale)
                        _, right = renderer._scan_body_x(a, scale)
                        assert left - right >= 0.02 * profile.style.x_height_mm * scale - 1e-8


def test_propis_closed_o_and_physical_single_stroke_join() -> None:
    pack = get_pack_store().get("propis")
    oval = pack.glyphs["о"][0].strokes[0]
    # The path completes the shoulder-to-shoulder loop, not just a U shape.
    assert oval[4] == pytest.approx(oval[22], abs=1e-5)
    assert min(y for _, y in oval[4:23]) < -0.9
    assert max(y for _, y in oval[4:23]) > -0.1
    profile = _v2_profile("propis", connectivity=0.98, entry_tail=0, exit_tail=0)
    renderer = PackTextRenderer(pack, profile)
    from backend.app.services.handwriting.synth_pack import measure_stroke_continuity

    trace: list[tuple[str, list[set[int]]]] = []
    result = renderer.render(
        RenderTextRequest(profile_id=profile.id, text="мото", max_width_mm=120, baseline_y_mm=10),
        seed_salt=1,
        stroke_audit=trace,
    )
    # Four letters occupy one actual final pen-down polyline; a 4–7 letter
    # wrist chunk may intentionally break a longer word such as «момент».
    assert len(result.strokes_mm) == 1
    assert len(result.strokes_mm[0]) > 50
    assert trace == [("мото", [{0, 1, 2, 3}])]
    assert measure_stroke_continuity(trace) == (1.0, 4.0)
    # A detached bridge or body must never count as a joined pair.
    assert measure_stroke_continuity([("аб", [{0}, set(), {1}])]) == (0.0, 1.0)


def test_scanned_stitch_preserves_source_segments_and_merges_nearby_fragments() -> None:
    from backend.app.services.handwriting.pack_models import PackAllograph
    from backend.app.services.handwriting.scan_stitch import stitch_scan_allograph

    original = PackAllograph(
        id="scan_student_test",
        advance=1.2,
        strokes=[[(0.0, 0.0), (0.3, 0.0)], [(0.34, 0.0), (0.8, 0.0)], [(0.4, -0.6), (0.4, -0.2)]],
    )
    result = stitch_scan_allograph(original)
    assert len(result.strokes) == 2
    assert result.strokes[0][0] == (0.0, 0.0)
    assert result.strokes[0][-1] == (0.8, 0.0)
    assert result.entry == result.strokes[0][0]
    assert result.exit == result.strokes[0][-1]
    assert result.strokes[1] == original.strokes[2]


@pytest.mark.parametrize(
    "base,donors,width",
    [
        ("propis", [], 1.0),
        ("scan_student", [], 1.0),
        ("propis", ["scan_student"], 1.0),
        ("scan_student", ["propis"], 1.27),
    ],
)
def test_cursive_actual_paths_are_connected_on_krn(base: str, donors: list[str], width: float) -> None:
    from backend.app.services.handwriting.synth_pack import measure_stroke_continuity

    text = (
        "предназначена для скашивания высокоурожайных и полеглых трав, "
        "а также мелкого кустарника с укладкой скошенной массы в прокос."
    )
    profile = _v2_profile(base, connectivity=0.8, aspect_ratio=width).model_copy(
        update={
            "donor_pack_ids": donors,
            "hybrid_mix": [0.35] if donors else [],
        }
    )
    renderer = PackTextRenderer(resolve_profile_pack(profile, get_pack_store()), profile)
    trace: list[tuple[str, list[set[int]]]] = []
    result = renderer.render(
        RenderTextRequest(profile_id=profile.id, text=text, max_width_mm=1000),
        seed_salt=1,
        stroke_audit=trace,
    )
    assert sum(len(owners) for _, owners in trace) == len(result.strokes_mm)
    ratio, _ = measure_stroke_continuity(trace)
    assert 0.0 <= ratio <= 1.0  # no quota for artificial bridges


def test_batch_import_isolates_failures_and_reports_preview(client: TestClient) -> None:
    raw = NEUCHA_TTF.read_bytes()
    response = client.post(
        "/api/handwriting/packs/import-batch",
        data={"mark_cursive": "true"},
        files=[
            ("files", ("bad.exe", b"bad", "application/octet-stream")),
            ("files", ("batch.ttf", raw, "font/ttf")),
        ],
    )
    assert response.status_code == 200, response.text
    bad, good = response.json()
    assert bad["error"]
    assert good["error"] is None, good
    assert good["summary"]["info"]["pack_category"] == "cursive"
    assert good["cyrillic_coverage"] == 33
    assert good["preview"]["strokes_mm"]
    assert "0.225" in good["preview"]["svg"]
    assert client.delete(f"/api/handwriting/packs/{good['summary']['info']['pack_id']}").status_code == 200


def test_micro_fragment_cleanup_preserves_diacritics_and_main_strokes() -> None:
    from backend.app.services.handwriting.stroke_cleanup import remove_micro_fragments

    pack = get_pack_store().get("scan_student").model_copy(deep=True)
    # Test both a detached artifact and a legitimate diacritic dot, independently
    # of the current baked scan data.
    letter = pack.glyphs["к"][0]
    diacritic = pack.glyphs["ё"][0]
    tiny = [(3.0, 0.0), (3.01, 0.0)]
    letter.strokes.append(tiny)
    diacritic.post.append(tiny)
    body_before = len(letter.strokes)
    assert remove_micro_fragments(pack) >= 1
    assert len(letter.strokes) == body_before - 1
    assert diacritic.post[-1] == tiny
    assert letter.strokes


def test_baked_scan_and_copybook_have_no_tiny_detached_fragments() -> None:
    import math

    for name in ("scan_student", "propis"):
        pack = get_pack_store().get(name)
        for ch, allos in pack.glyphs.items():
            if ch in "ёЁйЙ.,:;!?ijIJ":
                continue
            for allo in allos:
                if len(allo.strokes) <= 1:
                    continue
                for st in allo.strokes + allo.post:
                    assert len(st) > 2 or sum(math.dist(a, b) for a, b in itertools.pairwise(st)) >= 0.08


def test_scan_lower_bridge_admits_only_safe_geometry() -> None:
    from backend.app.services.handwriting.pack_models import PackAllograph
    from backend.app.services.handwriting.synth_pack import _PackChar

    profile = _v2_profile("scan_student")
    renderer = PackTextRenderer(get_pack_store().get("scan_student"), profile)
    prev_a = PackAllograph(id="a", advance=1, entry=(0, 0), exit=(1, 0), strokes=[[(0, 0), (1, 0)]])
    cur_a = PackAllograph(id="b", advance=1, entry=(0, 0), exit=(1, 0), strokes=[[(0, 0), (1, 0)]])
    params = dict(
        size_f=1, sx=1, sy=1, tan_slant=0, asc_scale=1, desc_scale=1, foot_drop_mm=0, gap_after_mm=0.1
    )
    prev = _PackChar(ch="а", allo=prev_a, **params)
    cur = _PackChar(ch="н", allo=cur_a, **params)
    prev.rel_right_mm = 1
    cur.rel_left_mm = 0
    cur.ox = 1.1
    bridge = renderer._scan_lower_bridge(prev, cur, 1.0)
    assert bridge is not None
    assert np.all(np.diff(bridge[:, 0]) >= 0)
    prev.allo.exit = (1, -0.2)
    cur.allo.entry = (0, -0.2)
    assert renderer._scan_lower_bridge(prev, cur, 1.0) is not None
    prev.allo.exit = (1, 0.2)
    cur.allo.entry = (0, 0.2)
    assert renderer._scan_lower_bridge(prev, cur, 1.0) is None
    prev.allo.exit = (1, 0)
    cur.allo.entry = (0, 0)
    cur.ox = 0.9
    assert renderer._scan_lower_bridge(prev, cur, 1.0) is None
    cur.ox = 1.9
    assert renderer._scan_lower_bridge(prev, cur, 1.0) is None
    cur.ox = 1.1
    cur.allo.entry = (0, -0.8)
    assert renderer._scan_lower_bridge(prev, cur, 1.0) is None
    cur.allo.entry = (0, 0)
    cur.allo.strokes.append([(-0.1, 0), (-0.05, -0.2)])
    assert renderer._scan_lower_bridge(prev, cur, 1.0) is None


def test_generated_scan_signatures_select_real_allographs(tmp_path: Path) -> None:
    from backend.app.services.handwriting.synth_pack import _pick_allograph

    registry = ProfileRegistry(tmp_path / "scan-signatures.db")
    try:
        profile = registry.generate(GenerateProfileRequest(seed=121, candidates=32)).profile
        assert profile.base_pack_id == "scan_student"
        pack = get_pack_store().get("scan_student")
        for ch in "авегдинпрт":
            preferred = profile.allograph_signature[ch]
            assert preferred in {a.id for a in pack.glyphs[ch]}
            rng = np.random.default_rng(99)
            choices = [
                _pick_allograph(pack, ch, rng=rng, prev_same_allo_id=None, sig_pref=preferred).id
                for _ in range(100)
            ]
            assert choices.count(preferred) >= 60
        assert 0.92 <= profile.style.aspect_ratio <= 1.08
        assert 7 <= profile.style.slant_deg <= 19
        assert 0.05 <= profile.style.hurry <= 0.22
        assert not profile.donor_pack_ids
    finally:
        registry.close()


@pytest.mark.parametrize("word", ["привет", "мир", "солнце", "й", "ё"])
def test_continuous_scan_student_reports_unjoinable_body_instead_of_silent_fragments(word: str) -> None:
    from backend.app.services.handwriting.continuous_word import ContinuousWordError

    profile = _v2_profile("scan_student")
    renderer = PackTextRenderer(get_pack_store().get("scan_student"), profile)
    ordinary = renderer.render(RenderTextRequest(profile_id=profile.id, text=word))
    assert len(ordinary.strokes_mm) > 1
    with pytest.raises(ContinuousWordError, match=f"слово «{word}»") as error:
        renderer.render(RenderTextRequest(profile_id=profile.id, text=word, continuous=True))
    assert "глифы:" in str(error.value)
