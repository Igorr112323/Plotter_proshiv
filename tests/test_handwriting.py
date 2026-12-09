"""Stage 3 tests: monoline glyphs, ligatures, variation, anti-collision DB, API & export integration."""

from __future__ import annotations

import io
import itertools
import json
import math
import time
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_glyphs_dir
from backend.app.services.handwriting.bezier import (
    flatten_cubic,
    guard_small_loops,
    polyline_length,
)
from backend.app.services.handwriting.glyphs import GlyphLibrary, get_glyph_library
from backend.app.services.handwriting.models import (
    SIGNATURE_CHARS,
    STYLE_BOUNDS,
    CommitProfileRequest,
    GenerateProfileRequest,
    GlyphSet,
    HandwritingProfile,
    ProfilePatchRequest,
    RenderTextRequest,
    StyleParams,
)
from backend.app.services.handwriting.registry import (
    ARCHETYPES,
    FEATURE_KEYS,
    ProfileLockedError,
    ProfileRegistry,
    encode_feature_vector,
)
from backend.app.services.handwriting.sheet_synthesis import (
    get_handwriting_session,
)
from backend.app.services.handwriting.synthesizer import get_synthesizer

REQUIRED_CHARS = (
    "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz"
    "0123456789"
    ".,;:!?–—-()/«»\"'№%°+=*×²³_[]"
)
KEY_ALLOGRAPH_CHARS = "тдгвбру зкпеаосилмншщяэюжфхч".replace(" ", "") + "АВДКМНПРСТУ" + "123479"


# ---------------------------------------------------------------------------
# 1. Glyph library & JSON schema
# ---------------------------------------------------------------------------


def test_all_required_chars_present_and_nonempty() -> None:
    lib = get_glyph_library()
    missing = [c for c in REQUIRED_CHARS if c not in lib]
    assert missing == [], f"Отсутствуют символы: {missing}"
    for ch in REQUIRED_CHARS:
        entry = lib.get(ch)
        assert entry is not None
        ids = [a.id for a in entry.allographs]
        assert len(ids) == len(set(ids)), f"Дубли ID аллографов у {ch!r}"
        assert entry.default_allograph in ids
        for allo in entry.allographs:
            assert allo.body, f"Пустое тело {ch!r}/{allo.id}"
            for st in [*allo.body, *allo.post]:
                assert len(st.beziers) >= 1
                for seg in st.beziers:
                    assert len(seg) == 4
                    for px, py in seg:
                        assert math.isfinite(px) and math.isfinite(py)
                        assert -3.2 <= py <= 2.0, f"{ch}/{allo.id}: y={py} вне разумных пределов"


def test_key_chars_have_at_least_three_distinct_allographs() -> None:
    lib = get_glyph_library()
    for ch in KEY_ALLOGRAPH_CHARS:
        entry = lib.get(ch)
        assert entry is not None, ch
        assert len(entry.allographs) >= 3, f"{ch!r}: {len(entry.allographs)} < 3 аллографов"
        # Geometry must genuinely differ across allographs, not just renamed IDs
        dumps = {a.model_dump_json(include={"body", "post", "advance"}) for a in entry.allographs}
        assert len(dumps) >= 3, f"{ch!r}: аллографы геометрически совпадают"
    for ch in SIGNATURE_CHARS:
        assert lib.get(ch) is not None


def test_bundled_json_sets_match_schema_and_shared_primitives() -> None:
    gdir = get_glyphs_dir()
    files = sorted(p for p in gdir.glob("*.json") if p.name != "manifest.json")
    assert len(files) == 3
    prims_used: set[str] = set()
    total_allos = 0
    for path in files:
        gs = GlyphSet.model_validate_json(path.read_text(encoding="utf-8"))
        assert gs.version == 1
        assert gs.coordinate_system["curve"] == "cubic_bezier"
        for entry in gs.glyphs.values():
            for a in entry.allographs:
                total_allos += 1
                for st in a.body:
                    if st.prim:
                        prims_used.add(st.prim.prim)
    assert total_allos >= 300
    # Shared copybook primitives (not blind polylines per letter)
    assert {
        "oval",
        "u_turn",
        "down_retrace",
        "left_hook",
        "upper_loop",
        "lower_loop",
        "arch",
        "e_loop",
    } <= prims_used
    assert len(prims_used) >= 10


def test_style_params_cover_25_plus_independent_knobs() -> None:
    assert len(STYLE_BOUNDS) >= 30
    assert len(FEATURE_KEYS) == len(STYLE_BOUNDS)
    style = StyleParams()
    fv = encode_feature_vector(style)
    assert len(fv) == len(FEATURE_KEYS)
    assert all(0.0 <= v <= 1.0 for v in fv)


# ---------------------------------------------------------------------------
# 2. Synthesis: determinism, repeat variation, ligatures, stroke order, physics
# ---------------------------------------------------------------------------


def _profile(seed: int = 12345, **style_kw: float) -> HandwritingProfile:
    style = StyleParams(**style_kw)
    return HandwritingProfile(
        id="test-profile",
        name="Тест",
        seed=seed,
        style=style,
        feature_vector=encode_feature_vector(style),
    )


def test_full_krn_sentence_renders_all_chars_without_fallback() -> None:
    syn = get_synthesizer()
    p = _profile()
    text = (
        "предназначена для скашивания высокоурожайных и полеглых трав, а также мелкого кустарника "
        "с укладкой скошенной массы в прокос. "
        "МТЗ-80/82, Т-40, ВОМ 540 об/мин (40–80 мм), 65 м/с, 3000 Н, до 7°"
    )
    req = RenderTextRequest(profile_id=p.id, text=text, max_width_mm=180.0)
    res = syn.render(p, req)
    assert res.missing_chars == []
    assert res.metrics.line_count >= 2
    assert res.metrics.pen_down_mm > 800.0
    assert res.metrics.pen_up_mm > 0.0
    assert res.metrics.lift_count == res.metrics.stroke_count - 1
    assert '<g id="preview-ink"' in res.svg
    assert "<text" not in res.svg  # never font outlines or SVG text


def test_seed_determinism_and_context_sensitivity() -> None:
    syn = get_synthesizer()
    p = _profile(seed=777)
    req = RenderTextRequest(profile_id=p.id, text="длинношеее, масса, компрессор 111", max_width_mm=180.0)
    a = syn.render(p, req)
    b = syn.render(p, req)
    assert a.strokes_mm == b.strokes_mm, "Одинаковый seed+контекст обязан быть побитово повторяемым"

    other_seed = _profile(seed=778)
    c = syn.render(other_seed, req)
    assert c.strokes_mm != a.strokes_mm

    # Different page / line changes contextual RNG
    req_p1 = req.model_copy(update={"page_index": 1})
    d = syn.render(p, req_p1)
    shifted = [[(round(x, 4), round(y - 5.69, 4)) for x, y in s] for s in d.strokes_mm]
    assert shifted != a.strokes_mm


@pytest.mark.parametrize("word", ["нн", "мм", "сс", "ии", "шш", "111", "222", "777"])
def test_repeated_letters_and_digits_are_never_identical(word: str) -> None:
    syn = get_synthesizer()
    p = _profile(seed=99, size_jitter=0.06)
    single = syn.render(
        p, RenderTextRequest(profile_id=p.id, text=word[0], x_mm=0.0, baseline_y_mm=10.0, max_width_mm=50.0)
    )
    double = syn.render(
        p, RenderTextRequest(profile_id=p.id, text=word, x_mm=0.0, baseline_y_mm=10.0, max_width_mm=50.0)
    )
    # Same character repeated must produce strictly more ink & shifted, non-cloned geometry
    assert double.metrics.pen_down_mm > single.metrics.pen_down_mm * 1.5
    first_half_len = single.metrics.pen_down_mm
    second_half_len = double.metrics.pen_down_mm - first_half_len
    # Contextual allograph / jitter changes ink length measurably (not a translated copy)
    assert abs(second_half_len - first_half_len) > 0.02, f"{word}: повтор выглядит как клон"


def test_mandatory_hook_before_l_m_ya_and_upper_connection_after_o() -> None:
    syn = get_synthesizer()
    p = _profile(seed=5, connectivity=0.98, pen_lift_pause_prob=0.0)
    # In «ам ал им шл», the hook loop before л/м/я must dip below the baseline (+0.08..+0.35 mm)
    for phrase in ("ам", "ал", "им", "шл", "оя"):
        res = syn.render(
            p,
            RenderTextRequest(
                profile_id=p.id,
                text=phrase,
                x_mm=20.0,
                baseline_y_mm=30.0,
                max_width_mm=80.0,
                max_lines=1,
                baseline_wave_amp=0.0,
                baseline_jitter=0.0,
                hand_noise_amp=0.0,
                tremor_amp=0.0,
                entry_tail=0.0,
                exit_tail=0.0,
            ),
        )
        max_y = max(y for st in res.strokes_mm for _, y in st)
        assert max_y > 30.10, f"{phrase}: отсутствует нижний крючок под базовой линией (max_y={max_y})"
        # Whole two-letter pair should be mostly joined into few pen-down strokes
        assert res.metrics.stroke_count <= 4, f"{phrase}: слишком много отрывов ({res.metrics.stroke_count})"


def test_diacritics_and_crossbars_are_post_pass_after_word_body() -> None:
    syn = get_synthesizer()
    p = _profile(seed=11, connectivity=0.95, pen_lift_pause_prob=0.0).model_copy(
        update={
            "allograph_signature": {"т": "t_bar"},
            "allograph_weights": {"т": {"t_bar": 1.0, "t_cursive_m": 0.0, "t_high": 0.0}},
        }
    )
    # «ёжик» starts with ё, «тина» starts with т: dots/bars must be drawn AFTER the whole word body
    for word in ("ёжик", "тина", "йод"):
        res = syn.render(
            p,
            RenderTextRequest(
                profile_id=p.id,
                text=word,
                x_mm=0.0,
                baseline_y_mm=20.0,
                max_width_mm=80.0,
                max_lines=1,
                entry_tail=0.0,
                exit_tail=0.0,
            ),
        )
        assert len(res.strokes_mm) >= 2
        last_stroke = res.strokes_mm[-1]
        last_cy = sum(y for _, y in last_stroke) / len(last_stroke)
        if word == "ёжик":
            assert last_cy < 20.0 - 1.8, "Точки ё должны идти последним штрихом слова"
        elif word == "йод":
            assert last_cy < 20.0 - 1.8, "Кратка й должна идти последним штрихом слова"
        else:
            last_cx = sum(x for x, _ in last_stroke) / len(last_stroke)
            assert last_cx < 2.2 and last_cy < 20.0 - 1.6, "Перекладина т должна идти post-pass"


def test_adaptive_flattening_tolerance_and_small_loop_guard() -> None:
    # Curved cubic flattened within 0.12 mm Riskus bound; straight line stays 2 points if short
    straight = ((0.0, 0.0), (0.1, 0.0), (0.2, 0.0), (0.3, 0.0))
    assert len(flatten_cubic(straight, tolerance_mm=0.12, max_seg_mm=0.80)) == 2
    curve = ((0.0, 0.0), (0.0, -2.0), (2.0, -2.0), (2.0, 0.0))
    pts = flatten_cubic(curve, tolerance_mm=0.10, max_seg_mm=0.80)
    assert len(pts) >= 6
    # Chord deviation from true cubic stays well below tolerance + discretization step
    for a, b in itertools.pairwise(pts):
        assert math.hypot(b[0] - a[0], b[1] - a[1]) <= 0.80 + 1e-6

    # Deliberately narrow open self-crossing loop (eye width ~0.16 mm, height ~1.1 mm) widened vs blobs
    knots = np.array(
        [
            (0.0, 0.8),
            (0.0, 0.0),
            (0.08, -0.4),
            (0.08, -0.9),
            (0.0, -1.1),
            (-0.08, -0.9),
            (-0.08, -0.4),
            (0.0, 0.0),
            (0.35, 0.6),
        ]
    )
    seg_lens = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(knots, axis=0), axis=1))])
    samples = np.linspace(0.0, float(seg_lens[-1]), 120)
    narrow = [
        (float(x), float(y))
        for x, y in zip(
            np.interp(samples, seg_lens, knots[:, 0]),
            np.interp(samples, seg_lens, knots[:, 1]),
            strict=True,
        )
    ]
    widened = guard_small_loops(narrow, min_diameter_mm=0.35)
    w_before = max(x for x, y in narrow if y < -0.2) - min(x for x, y in narrow if y < -0.2)
    w_after = max(x for x, y in widened if y < -0.2) - min(x for x, y in widened if y < -0.2)
    assert w_before < 0.20
    assert w_after >= 0.30, f"Петля не расширена: {w_after:.3f} мм"
    assert polyline_length(widened) > polyline_length(narrow)

    # Real «у» at minimum x-height & closed loop_openness=0 keeps a >=0.35 mm descender loop eye
    syn = get_synthesizer()
    tiny = _profile(seed=1, x_height_mm=1.4, loop_openness=0.0, connectivity=0.1).model_copy(
        update={
            "allograph_signature": {"у": "y_loop"},
            "allograph_weights": {"у": {"y_loop": 1.0, "y_straight": 0.0, "y_open": 0.0}},
        }
    )
    r_y = syn.render(
        tiny,
        RenderTextRequest(
            profile_id=tiny.id,
            text="у",
            x_mm=0.0,
            baseline_y_mm=10.0,
            max_width_mm=30.0,
            entry_tail=0.0,
            exit_tail=0.0,
        ),
    )
    arr_y = np.asarray([pt for st in r_y.strokes_mm for pt in st])
    below = arr_y[arr_y[:, 1] > 10.25]
    assert len(below) > 4
    assert float(np.ptp(below, axis=0)[0]) >= 0.35


def test_connectivity_extremes_control_pen_lifts() -> None:
    syn = get_synthesizer()
    text = "предназначена для скашивания высокоурожайных трав"
    flowing = syn.render(
        _profile(seed=3, connectivity=0.96, pen_lift_pause_prob=0.05),
        RenderTextRequest(profile_id="a", text=text, max_width_mm=180.0),
    )
    broken = syn.render(
        _profile(seed=3, connectivity=0.15, pen_lift_pause_prob=0.35),
        RenderTextRequest(profile_id="b", text=text, max_width_mm=180.0),
    )
    assert broken.metrics.lift_count > flowing.metrics.lift_count * 1.8


# ---------------------------------------------------------------------------
# 3. Anti-collision generator & lifecycle (SQLite)
# ---------------------------------------------------------------------------


def test_regenerate_ten_times_does_not_pollute_history(tmp_path: Path) -> None:
    reg = ProfileRegistry(tmp_path / "profiles.db")
    ids = set()
    for _ in range(10):
        resp = reg.generate(GenerateProfileRequest())
        ids.add(resp.profile.id)
        assert resp.profile.status == "draft"
    assert len(ids) == 10
    lst = reg.list_profiles()
    assert lst.total == 1, "↻×10 не должен плодить черновики в истории"
    assert lst.committed_count == 0
    assert reg.list_profiles(status="draft").total == 1
    reg.close()


def test_200_sequential_profiles_unique_fast_and_clone_detected(tmp_path: Path) -> None:
    # Load packs, rendering machinery and SQLite before measuring 200 new hands.
    warmup = ProfileRegistry(tmp_path / "warmup.db")
    for seed in range(4):
        warmup.generate(GenerateProfileRequest(seed=seed, candidates=96))
    warmup.close()
    reg = ProfileRegistry(tmp_path / "profiles.db")
    times: list[float] = []
    seen_fv: set[tuple[float, ...]] = set()
    seen_sig: set[tuple[tuple[str, str], ...]] = set()
    last: HandwritingProfile | None = None
    for i in range(200):
        resp = reg.generate(GenerateProfileRequest(candidates=96))
        times.append(resp.uniqueness.generation_ms)
        p = resp.profile
        fv_key = tuple(p.feature_vector)
        sig_key = tuple(sorted(p.allograph_signature.items()))
        assert fv_key not in seen_fv, f"Дубликат feature_vector на #{i}"
        seen_fv.add(fv_key)
        seen_sig.add(sig_key)
        if i > 5:
            assert not resp.uniqueness.has_collision_warning, (
                f"Ложная коллизия на #{i}: d={resp.uniqueness.nearest_distance}"
            )
            assert resp.uniqueness.nearest_profile_id is not None
        committed = reg.commit(p.id, CommitProfileRequest(project_name=f"Документ {i + 1}"))
        assert committed is not None and committed.status == "committed"
        last = committed
    p50, p95 = np.percentile(times, [50, 95])
    assert p50 < 80.0, f"Превышен бюджет p50: {p50:.1f} мс"
    assert p95 < 150.0, f"Превышен бюджет p95: {p95:.1f} мс"
    if max(times) >= 500.0:
        # A single scheduler pause on a shared CI runner is not representative. Re-measure
        # three generations against the same fully populated database; p95 above still checks
        # the entire original 200-run series, while sustained slow generations fail this cap.
        retry_times = [
            reg.generate(GenerateProfileRequest(seed=91000 + i, candidates=96)).uniqueness.generation_ms
            for i in range(3)
        ]
        retry_median = float(np.median(retry_times))
        assert retry_median < 500.0, (
            f"Превышен потолок: исходный max={max(times):.1f} мс, "
            f"медиана повторов={retry_median:.1f} мс ({retry_times})"
        )
    assert len(seen_sig) >= 195
    assert reg.list_profiles().committed_count == 200

    # Honest collision warning when user manually clones an existing hand (+1°, +0.04 mm, same sig)
    assert last is not None
    draft = reg.generate(GenerateProfileRequest()).profile
    reg.patch(
        draft.id,
        ProfilePatchRequest(
            style=last.style.model_dump(),
            allograph_signature=last.allograph_signature,
            base_pack_id=last.base_pack_id,
            donor_pack_ids=last.donor_pack_ids,
            hybrid_mix=last.hybrid_mix,
            personal_letter_bias=last.personal_letter_bias,
        ),
    )
    clone = reg.patch(
        draft.id,
        ProfilePatchRequest(
            style={
                "slant_deg": min(28.0, last.style.slant_deg + 1.0),
                "x_height_mm": min(3.2, last.style.x_height_mm + 0.04),
            }
        ),
    )
    assert clone is not None
    assert clone.has_collision_warning is True
    assert clone.uniqueness_score < 35.0
    assert clone.nearest_profile_id == last.id
    reg.close()


def test_generation_stays_under_150ms_with_500_committed_profiles_cold_db(tmp_path: Path) -> None:
    db = tmp_path / "profiles.db"
    reg = ProfileRegistry(db)
    rng = np.random.default_rng(42)
    now = datetime.now(UTC)
    # Populate 500 committed rows directly (no preview rendering needed for DB-read benchmark)
    lib = get_glyph_library()
    for i in range(500):
        arch = ARCHETYPES[tuple(ARCHETYPES)[i % 5]]
        styles, sigs, _, pack_specs = reg._sample_candidates(arch, 1, rng)
        st = StyleParams.model_validate(styles[0])
        base_id, donors, mixes, bias = pack_specs[0]
        p = HandwritingProfile(
            id=uuid.uuid4().hex,
            name=f"Bulk {i}",
            status="committed",
            created_at=now,
            updated_at=now,
            seed=1000 + i,
            archetype=arch.key,
            style=st,
            allograph_signature=sigs[0],
            feature_vector=encode_feature_vector(st),
            base_pack_id=base_id,
            donor_pack_ids=donors,
            hybrid_mix=mixes,
            personal_letter_bias=bias,
        )
        reg._save(p)
    assert lib is not None
    reg.close()

    # Cold reopen: SQLite query + JSON decode of 500 profiles + FPS + preview SVG
    reg2 = ProfileRegistry(db)
    t0 = time.perf_counter()
    resp = reg2.generate(GenerateProfileRequest(candidates=96))
    wall_ms = (time.perf_counter() - t0) * 1000.0
    assert resp.uniqueness.compared_against >= 500
    assert wall_ms < 150.0, f"Холодная генерация при 500 профилях: {wall_ms:.1f} мс"
    assert resp.uniqueness.generation_ms < 150.0
    reg2.close()


def test_draft_commit_lock_archive_lifecycle(tmp_path: Path) -> None:
    reg = ProfileRegistry(tmp_path / "profiles.db")
    draft = reg.generate(GenerateProfileRequest(name="Рабочий тетрадный")).profile
    assert draft.status == "draft"
    committed = reg.commit(draft.id, CommitProfileRequest(project_name="КРН-2.1", action="apply"))
    assert committed is not None and committed.status == "committed"
    usage = reg.usage(draft.id)
    assert len(usage) == 1 and usage[0].project_name == "КРН-2.1"

    locked = reg.patch(draft.id, ProfilePatchRequest(is_locked=True))
    assert locked is not None and locked.is_locked
    with pytest.raises(ProfileLockedError):
        reg.patch(draft.id, ProfilePatchRequest(style={"slant_deg": 10.0}))
    with pytest.raises(ProfileLockedError):
        reg.delete(draft.id)

    reg.patch(draft.id, ProfilePatchRequest(is_locked=False))
    assert reg.delete(draft.id) == "archived"
    assert reg.get(draft.id).status == "archived"  # type: ignore[union-attr]
    assert reg.list_profiles().total == 0
    assert reg.list_profiles(status="archived").total == 1
    assert reg.delete(draft.id, hard=True) == "deleted"
    assert reg.get(draft.id) is None
    reg.close()


def test_backup_restore_roundtrip(tmp_path: Path) -> None:
    reg = ProfileRegistry(tmp_path / "a.db")
    p1 = reg.generate(GenerateProfileRequest(name="Первый")).profile
    reg.commit(p1.id, CommitProfileRequest(project_name="Проект А", pages_count=3))
    p2 = reg.generate(GenerateProfileRequest(name="Второй")).profile
    backup = reg.backup()
    raw = backup.model_dump_json()
    reg.close()

    fresh = ProfileRegistry(tmp_path / "b.db")
    from backend.app.services.handwriting.models import ProfileBackup

    parsed = ProfileBackup.model_validate_json(raw)
    res = fresh.restore(parsed, replace=True)
    assert res.imported == 2
    assert res.total_committed == 1
    assert res.usage_imported == 1
    restored = fresh.get(p1.id)
    assert restored is not None
    assert restored.style == p1.style
    assert restored.allograph_signature == p1.allograph_signature
    assert restored.sample_preview_svg == p1.sample_preview_svg
    assert fresh.get(p2.id).status == "draft"  # type: ignore[union-attr]
    # Re-import in merge mode must not duplicate usage rows
    res2 = fresh.restore(parsed, replace=False)
    assert res2.usage_imported == 0
    fresh.close()


# ---------------------------------------------------------------------------
# 4. HTTP API + KRN demo sheet + SVG & .inkflow integration
# ---------------------------------------------------------------------------


def test_handwriting_api_end_to_end(client: TestClient) -> None:
    r = client.post("/api/handwriting/profiles/generate", json={"candidates": 64})
    assert r.status_code == 200
    body = r.json()
    pid = body["profile"]["id"]
    assert body["profile"]["status"] == "draft"
    assert body["uniqueness"]["generation_ms"] < 150.0
    assert "<svg" in body["profile"]["sample_preview_svg"]

    r_state = client.get("/api/handwriting/state")
    assert r_state.status_code == 200
    st = r_state.json()
    assert st["active_profile_id"] == pid
    assert len(st["style_bounds"]) >= 30
    assert len(st["archetypes"]) == 5

    r_patch = client.patch(f"/api/handwriting/profiles/{pid}", json={"style": {"slant_deg": 21.5}})
    assert r_patch.status_code == 200
    assert r_patch.json()["style"]["slant_deg"] == pytest.approx(21.5)

    r_render = client.post(
        "/api/handwriting/render",
        json={"profile_id": pid, "text": "ам-ал-им-оя-шл 111", "max_width_mm": 120.0},
    )
    assert r_render.status_code == 200
    rr = r_render.json()
    assert rr["metrics"]["pen_down_mm"] > 20.0
    assert rr["missing_chars"] == []

    r_commit = client.post(
        f"/api/handwriting/profiles/{pid}/commit", json={"project_name": "Тест API", "action": "apply"}
    )
    assert r_commit.status_code == 200
    assert r_commit.json()["status"] == "committed"

    r_fork = client.post(f"/api/handwriting/profiles/{pid}/fork")
    assert r_fork.status_code == 200
    forked = r_fork.json()
    assert forked["id"] != pid and forked["status"] == "draft"
    assert forked["nearest_profile_id"] == pid and forked["has_collision_warning"] is True
    assert client.get("/api/handwriting/state").json()["active_profile_id"] == forked["id"]
    assert client.get(f"/api/handwriting/profiles/{pid}").json()["status"] == "committed"

    r_backup = client.get("/api/handwriting/backup")
    assert r_backup.status_code == 200
    backup_json = r_backup.json()
    assert len(backup_json["profiles"]) == 2

    r_restore = client.post("/api/handwriting/restore?mode=replace", json=backup_json)
    assert r_restore.status_code == 200
    assert r_restore.json()["total_committed"] == 1


def test_krn_demo_sheet_export_svg_and_project_roundtrip(client: TestClient) -> None:
    assert client.post("/api/documents/demo").status_code == 200
    r = client.post("/api/handwriting/preview-demo-sheet", json={"include_table": True})
    assert r.status_code == 200
    demo = r.json()
    assert demo["width_mm"] == pytest.approx(210.0, abs=0.1)
    assert demo["height_mm"] == pytest.approx(297.0, abs=0.1)
    # 11 main ruled lines + filled rows in both columns of «Регулировки»
    assert demo["metrics"]["line_count"] >= 20
    assert demo["metrics"]["pen_down_mm"] > 3000.0
    # Stage 4 unified Baseline Gravity: +0.15 mm above «___» (± half of 0.12 mm row jitter),
    # replacing the Stage 3 demo defect of +1.15 mm
    first = demo["lines"][0]
    assert first["x0_mm"] > 50.0
    assert demo["gravity"]["baseline_offset_mm"] == 0.15
    assert first["baseline_y_mm"] == pytest.approx(31.11 - 0.15, abs=0.12)
    # Table lines stay inside the adjustment table (y > 225 mm)
    table_lines = [ln for ln in demo["lines"] if ln["baseline_y_mm"] > 225.0]
    assert len(table_lines) >= 9

    # Exporting SVG injects real single-line paths AND auto-commits active draft
    r_svg = client.get("/api/exports/page.svg?page=0")
    assert r_svg.status_code == 200
    svg = r_svg.text
    assert 'id="handwriting"' in svg
    assert svg.count("<path") >= 300
    assert "<text" not in svg
    pid = demo["profile_id"]
    assert client.get(f"/api/handwriting/profiles/{pid}").json()["status"] == "committed"

    # .inkflow archive persists profile + demo state + blocks
    r_proj = client.get("/api/project/download?name=КРН-2.1%20проверка")
    assert r_proj.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_proj.content)) as zf:
        assert {"manifest.json", "handwriting.json", "blocks.json", "documents/blank.pdf"} <= set(
            zf.namelist()
        )
        hw = json.loads(zf.read("handwriting.json"))
        assert hw["active_profile_id"] == pid
        assert hw["profile"]["status"] == "committed"

    # Reset session via delete documents, then reopen project and verify restoration
    opened = client.post(
        "/api/project/open",
        files={"file": ("test.inkflow", r_proj.content, "application/zip")},
    )
    assert opened.status_code == 200
    ob = opened.json()
    assert ob["active_profile_id"] == pid
    assert ob["demo_enabled"] is True
    assert get_handwriting_session().demo_enabled is True


def test_new_document_generates_new_unique_profile_by_default(client: TestClient) -> None:
    r1 = client.post("/api/documents/demo")
    assert r1.status_code == 200
    p1 = client.get("/api/handwriting/state").json()["active_profile_id"]
    assert p1 is not None
    # Simulate fresh project start via upload when store is empty
    from backend.app.services.document_store import get_document_store
    from backend.app.services.handwriting.sheet_synthesis import reset_handwriting_session

    get_document_store().clear()
    reset_handwriting_session()
    pdf_bytes = Path("samples/blank.pdf").read_bytes()
    r2 = client.post(
        "/api/documents/upload?role=blank",
        files={"file": ("blank.pdf", pdf_bytes, "application/pdf")},
    )
    assert r2.status_code == 201
    p2 = client.get("/api/handwriting/state").json()["active_profile_id"]
    assert p2 is not None and p2 != p1


def test_custom_glyph_set_override_in_data_dir(isolated_data_dir: Path) -> None:
    from backend.app.services.handwriting.glyphs import reset_glyph_library_cache

    base = get_glyph_library().get("а")
    assert base is not None
    custom_dir = isolated_data_dir / "glyphs"
    lib = GlyphLibrary(base_dir=get_glyphs_dir(), custom_dir=custom_dir)
    gs = GlyphSet(
        set_id="user_studio",
        title="Студия букв — тест",
        glyphs={"а": base},
    )
    lib.save_custom_set(gs)
    reset_glyph_library_cache()
    merged = GlyphLibrary(base_dir=get_glyphs_dir(), custom_dir=custom_dir)
    assert "user_studio" in merged.sets_loaded
    assert merged.set_sources["а"] == "custom:user_studio"
    assert merged.get("а") is not None


def test_reference_cache_keeps_scan_signature_encodings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import backend.app.services.handwriting.registry as registry_module

    reg = ProfileRegistry(tmp_path / "cached-signatures.db")
    try:
        profile = reg.generate(GenerateProfileRequest(seed=13, candidates=16)).profile
        assert reg.commit(profile.id, CommitProfileRequest(project_name="cache"))

        def fail_encode(*_args: object) -> np.ndarray:
            raise AssertionError("previously encoded references must be cached")

        monkeypatch.setattr(registry_module, "_encode_signature", fail_encode)
        assert len(reg._reference_sets()[3]) >= 1
    finally:
        reg.close()
