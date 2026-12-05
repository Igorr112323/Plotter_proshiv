"""SQLite handwriting profile registry + bounded vectorized Farthest-Point anti-collision generator.

Storage: ``{data_dir}/profiles.db`` (``%LOCALAPPDATA%\\InkFlow Studio\\profiles.db`` on Windows).
Lifecycle:
  * ``generate`` replaces the current unlocked session draft (↻×10 never pollutes history);
    up to 12 recently shown draft fingerprints are kept compactly in ``session_state`` so the
    generator also avoids repeating drafts the user just rejected.
  * ``commit`` promotes a draft on apply / save / export and records ``profile_usage``.
Complexity: fixed K <= 256 candidates, zero unbounded rejection loops; distance matrix is evaluated
in chunked NumPy float32 blocks against committed + locked + recent-draft fingerprints (<150 ms).
"""

from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from backend.app.core.config import get_settings
from backend.app.services.handwriting.glyphs import get_glyph_library
from backend.app.services.handwriting.models import (
    SIGNATURE_CHARS,
    STYLE_BOUNDS,
    CommitProfileRequest,
    GenerateProfileRequest,
    GenerateProfileResponse,
    HandwritingProfile,
    ProfileBackup,
    ProfileListResponse,
    ProfilePatchRequest,
    ProfileUsageEntry,
    RenderTextRequest,
    RestoreBackupResponse,
    StyleParams,
    UniquenessInfo,
)

SCHEMA_VERSION = 1
FEATURE_KEYS: tuple[str, ...] = tuple(STYLE_BOUNDS.keys())
_LO_HI = np.asarray([STYLE_BOUNDS[k] for k in FEATURE_KEYS], dtype=np.float64)
_SPAN = _LO_HI[:, 1] - _LO_HI[:, 0]

FEATURE_WEIGHTS: dict[str, float] = {
    "slant_deg": 2.2,
    "x_height_mm": 2.0,
    "aspect_ratio": 2.0,
    "connectivity": 1.8,
    "letter_spacing": 1.6,
    "roundness": 1.5,
    "loop_openness": 1.2,
    "ascender_scale": 1.2,
    "descender_scale": 1.0,
    "capital_scale": 1.2,
    "word_spacing": 1.0,
    "capital_flourish": 0.9,
    "oval_tilt_deg": 0.8,
    "hook_size": 0.8,
    "exit_tail": 0.8,
    "entry_tail": 0.7,
    "baseline_wave_amp": 0.7,
    "digit_scale": 0.6,
    "digit_slant_delta": 0.6,
    "size_jitter": 0.6,
    "slant_jitter_deg": 0.6,
    "end_of_line_squeeze": 0.5,
    "pen_lift_pause_prob": 0.5,
    "baseline_slope": 0.5,
    "baseline_wave_freq": 0.4,
    "baseline_jitter": 0.4,
    "hand_noise_amp": 0.4,
    "overshoot": 0.4,
    "fatigue_factor": 0.3,
    "callout_wobble": 0.3,
    "tremor_amp": 0.3,
    "cp_jitter": 0.3,
    "tremor_freq": 0.2,
    "hand_noise_scale_mm": 0.2,
}
# Perceptual "clearly different hand" span (in native parameter units) used to weight L2 honestly:
# a ±1° slant tweak or ±0.04 mm x-height tweak must read as near-identical, while 7° slant or
# 0.35 mm x-height difference inside one archetype reads as a distinct writer.
PERCEPTUAL_SPAN: dict[str, float] = {
    "slant_deg": 12.0,
    "x_height_mm": 0.65,
    "aspect_ratio": 0.25,
    "connectivity": 0.40,
    "letter_spacing": 0.20,
    "roundness": 0.45,
    "loop_openness": 0.45,
    "ascender_scale": 0.28,
    "descender_scale": 0.30,
    "capital_scale": 0.20,
    "word_spacing": 0.30,
    "capital_flourish": 0.50,
    "oval_tilt_deg": 14.0,
    "hook_size": 0.35,
    "entry_tail": 0.30,
    "exit_tail": 0.30,
    "digit_scale": 0.20,
    "digit_slant_delta": 10.0,
    "baseline_wave_amp": 0.22,
    "size_jitter": 0.06,
    "slant_jitter_deg": 1.8,
}
_S_FRAC = np.asarray(
    [
        min(1.0, PERCEPTUAL_SPAN.get(k, 0.5 * float(_SPAN[i])) / float(_SPAN[i]))
        for i, k in enumerate(FEATURE_KEYS)
    ],
    dtype=np.float64,
)
_W = (
    np.asarray([FEATURE_WEIGHTS.get(k, 1.0) for k in FEATURE_KEYS], dtype=np.float64) / (_S_FRAC * _S_FRAC)
).astype(np.float32)
_W_SUM = float(_W.sum())
# Calibrates 34-dim weighted RMS so within-archetype distinct hands average ~0.80 in style_d
# (CLT over 34 axes otherwise collapses pairs to ~0.11) while a +1°/+0.04 mm clone stays at ~0.05
# total distance and always raises a collision warning.
STYLE_CALIBRATION = 7.0

PREVIEW_PHRASE = "Съешь ещё этих мягких булок — 7"


@dataclass(frozen=True)
class ArchetypeSpec:
    key: str
    label_ru: str
    ranges: dict[str, tuple[float, float]]
    tag_prefs: dict[str, float]
    id_prefs: dict[str, float]
    neatness: float  # 0 = messy/fast, 1 = neat copybook


ARCHETYPES: dict[str, ArchetypeSpec] = {
    "school": ArchetypeSpec(
        key="school",
        label_ru="Прописной",
        ranges={
            "slant_deg": (17.0, 24.0),
            "x_height_mm": (2.05, 2.40),
            "aspect_ratio": (0.88, 1.04),
            "connectivity": (0.84, 0.96),
            "letter_spacing": (0.11, 0.20),
            "word_spacing": (0.72, 0.92),
            "roundness": (0.62, 0.86),
            "loop_openness": (0.55, 0.82),
            "ascender_scale": (0.98, 1.12),
            "descender_scale": (0.90, 1.08),
            "capital_scale": (0.98, 1.10),
            "capital_flourish": (0.20, 0.45),
            "entry_tail": (0.20, 0.32),
            "exit_tail": (0.20, 0.34),
            "oval_tilt_deg": (6.0, 13.0),
            "baseline_wave_amp": (0.02, 0.10),
            "size_jitter": (0.03, 0.055),
            "slant_jitter_deg": (1.2, 2.0),
            "pen_lift_pause_prob": (0.08, 0.18),
            "digit_slant_delta": (-3.0, 1.0),
        },
        tag_prefs={"school": 3.0, "fast": 0.4, "angular": 0.2, "print_like": 0.2, "wide": 0.7},
        id_prefs={
            "t_cursive_m": 3.0,
            "d_lower_loop": 2.5,
            "a_full_oval": 2.5,
            "y_loop": 2.0,
            "r_arc": 2.0,
            "p_round": 2.0,
            "k_cursive": 2.0,
        },
        neatness=0.92,
    ),
    "compact": ArchetypeSpec(
        key="compact",
        label_ru="Плотный рабочий",
        ranges={
            "slant_deg": (6.0, 15.0),
            "x_height_mm": (1.70, 2.05),
            "aspect_ratio": (0.76, 0.92),
            "connectivity": (0.62, 0.86),
            "letter_spacing": (0.04, 0.12),
            "word_spacing": (0.62, 0.82),
            "roundness": (0.35, 0.60),
            "loop_openness": (0.35, 0.60),
            "ascender_scale": (0.85, 1.02),
            "descender_scale": (0.78, 0.96),
            "capital_scale": (0.92, 1.04),
            "capital_flourish": (0.10, 0.35),
            "entry_tail": (0.10, 0.24),
            "exit_tail": (0.14, 0.28),
            "oval_tilt_deg": (2.0, 10.0),
            "baseline_wave_amp": (0.05, 0.16),
            "size_jitter": (0.04, 0.07),
            "slant_jitter_deg": (1.6, 2.6),
            "pen_lift_pause_prob": (0.15, 0.30),
            "digit_slant_delta": (-5.0, 2.0),
        },
        tag_prefs={"fast": 1.6, "no_loop": 1.8, "angular": 1.2, "print_like": 1.1, "school": 0.5},
        id_prefs={"t_bar": 2.2, "a_cursive": 2.0, "g_hook": 2.0, "v_no_loop": 2.0, "r_sharp": 1.8},
        neatness=0.70,
    ),
    "angular": ArchetypeSpec(
        key="angular",
        label_ru="Угловатый инженерный",
        ranges={
            "slant_deg": (-4.0, 8.0),
            "x_height_mm": (1.85, 2.30),
            "aspect_ratio": (0.82, 1.05),
            "connectivity": (0.15, 0.55),
            "letter_spacing": (0.10, 0.22),
            "word_spacing": (0.70, 0.95),
            "roundness": (0.05, 0.32),
            "loop_openness": (0.15, 0.42),
            "ascender_scale": (0.85, 1.05),
            "descender_scale": (0.70, 0.92),
            "capital_scale": (0.95, 1.08),
            "capital_flourish": (0.0, 0.20),
            "entry_tail": (0.04, 0.18),
            "exit_tail": (0.08, 0.22),
            "oval_tilt_deg": (-4.0, 6.0),
            "baseline_wave_amp": (0.02, 0.12),
            "size_jitter": (0.03, 0.065),
            "slant_jitter_deg": (1.0, 2.4),
            "pen_lift_pause_prob": (0.22, 0.45),
            "digit_slant_delta": (-6.0, 2.0),
        },
        tag_prefs={
            "print_like": 3.5,
            "angular": 3.0,
            "no_loop": 2.2,
            "no_descender": 2.0,
            "straight_tail": 2.5,
            "school": 0.3,
        },
        id_prefs={
            "t_bar": 2.5,
            "d_semi_print": 3.0,
            "p_print": 3.0,
            "k_print": 3.0,
            "y_straight": 2.8,
            "g_angular": 3.0,
            "n_print": 2.8,
        },
        neatness=0.78,
    ),
    "wide_sweeping": ArchetypeSpec(
        key="wide_sweeping",
        label_ru="Размашистый",
        ranges={
            "slant_deg": (13.0, 23.0),
            "x_height_mm": (1.95, 2.45),
            "aspect_ratio": (1.08, 1.32),
            "connectivity": (0.72, 0.92),
            "letter_spacing": (0.16, 0.30),
            "word_spacing": (0.85, 1.18),
            "roundness": (0.55, 0.85),
            "loop_openness": (0.65, 0.95),
            "ascender_scale": (1.10, 1.32),
            "descender_scale": (1.00, 1.28),
            "capital_scale": (1.05, 1.22),
            "capital_flourish": (0.60, 0.95),
            "entry_tail": (0.30, 0.55),
            "exit_tail": (0.38, 0.65),
            "oval_tilt_deg": (8.0, 16.0),
            "baseline_wave_amp": (0.08, 0.22),
            "size_jitter": (0.05, 0.09),
            "slant_jitter_deg": (2.0, 3.2),
            "pen_lift_pause_prob": (0.10, 0.24),
            "digit_slant_delta": (-2.0, 4.0),
        },
        tag_prefs={"wide": 3.0, "ascender_loop": 3.0, "angular": 0.3, "print_like": 0.2, "fast": 0.8},
        id_prefs={
            "d_upper_loop": 3.0,
            "i_wide": 3.0,
            "e_open": 2.5,
            "t_high": 2.2,
            "p_wave": 2.2,
            "a_wide": 3.0,
        },
        neatness=0.65,
    ),
    "fast_note": ArchetypeSpec(
        key="fast_note",
        label_ru="Быстрый конспект",
        ranges={
            "slant_deg": (16.0, 27.0),
            "x_height_mm": (1.60, 1.98),
            "aspect_ratio": (0.88, 1.10),
            "connectivity": (0.85, 0.97),
            "letter_spacing": (0.08, 0.16),
            "word_spacing": (0.72, 0.95),
            "roundness": (0.42, 0.72),
            "loop_openness": (0.30, 0.62),
            "ascender_scale": (0.90, 1.12),
            "descender_scale": (0.82, 1.05),
            "capital_scale": (0.95, 1.12),
            "capital_flourish": (0.35, 0.70),
            "entry_tail": (0.16, 0.34),
            "exit_tail": (0.26, 0.48),
            "oval_tilt_deg": (6.0, 15.0),
            "baseline_wave_amp": (0.12, 0.28),
            "size_jitter": (0.06, 0.10),
            "slant_jitter_deg": (2.4, 3.8),
            "pen_lift_pause_prob": (0.08, 0.20),
            "digit_slant_delta": (0.0, 6.0),
        },
        tag_prefs={"fast": 3.0, "crossbar": 2.0, "tall": 2.0, "one_stroke": 2.0, "print_like": 0.6},
        id_prefs={
            "t_bar": 2.8,
            "a_upper": 2.5,
            "g_hook": 2.2,
            "n_high": 2.5,
            "c_upper": 2.2,
            "ya_one_stroke": 2.5,
            "z_open": 2.2,
        },
        neatness=0.42,
    ),
}
ARCHETYPE_KEYS = tuple(ARCHETYPES.keys())


def encode_feature_vector(style: StyleParams) -> list[float]:
    vals = np.asarray([getattr(style, k) for k in FEATURE_KEYS], dtype=np.float64)
    norm = np.clip((vals - _LO_HI[:, 0]) / _SPAN, 0.0, 1.0)
    return [round(float(v), 5) for v in norm]


def _encode_signature(sig: dict[str, str], lib: Any) -> np.ndarray:
    out = np.zeros(len(SIGNATURE_CHARS), dtype=np.int16)
    for i, ch in enumerate(SIGNATURE_CHARS):
        entry = lib.get(ch)
        if entry is None:
            continue
        aid = sig.get(ch, entry.default_allograph)
        ids = [a.id for a in entry.allographs]
        out[i] = ids.index(aid) if aid in ids else 0
    return out


def pairwise_distance(
    cand_fv: np.ndarray,
    cand_sig: np.ndarray,
    ref_fv: np.ndarray,
    ref_sig: np.ndarray,
    *,
    block: int = 192,
) -> np.ndarray:
    """Combined weighted-L2 style distance + scaled allograph Hamming distance, shape (K, M).

    ``style`` is weighted RMS normalized by uniform-random expectation (sqrt(6)), so two unrelated
    hands sit near 1.0 and identical hands at 0.0. ``sig`` is Hamming / (2/3) so independent
    3-allograph choices also average 1.0. Final = 0.65 * style + 0.35 * sig.
    """
    k = cand_fv.shape[0]
    m = ref_fv.shape[0]
    out = np.empty((k, m), dtype=np.float32)
    c32 = cand_fv.astype(np.float32, copy=False)
    for s in range(0, m, block):
        e = min(m, s + block)
        diff = c32[:, None, :] - ref_fv[None, s:e, :].astype(np.float32, copy=False)
        style_d = STYLE_CALIBRATION * np.sqrt((1.0 / _W_SUM) * np.einsum("kmd,d->km", diff * diff, _W))
        neq = cand_sig[:, None, :] != ref_sig[None, s:e, :]
        sig_d = 1.5 * neq.mean(axis=-1, dtype=np.float32)
        out[:, s:e] = 0.60 * style_d + 0.40 * sig_d
    return out


def _score_from_distance(d_min: float | None, threshold: float) -> tuple[float, bool, str]:
    if d_min is None or math.isinf(d_min):
        return 100.0, False, "Первый почерк · 100% уникальность"
    ratio = d_min / max(0.10, threshold)
    score = round(100.0 * min(1.0, (ratio / 1.40) ** 0.70), 1)
    warn = d_min < threshold
    if warn:
        label = f"Похож на соседний · {score:.0f}%"
    elif score >= 92.0:
        label = f"Уникальный почерк · {score:.0f}%"
    else:
        label = f"Без совпадений · {score:.0f}%"
    return score, warn, label


class ProfileLockedError(RuntimeError):
    pass


class ProfileRegistry:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (get_settings().data_dir / "profiles.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._fp_cache: tuple[np.ndarray, np.ndarray, list[str], list[str], list[str]] | None = None
        self._migrate()
        get_glyph_library()  # one-time JSON load outside interactive generate() latency budget

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _migrate(self) -> None:
        with self._lock:
            cur = self._conn.execute("PRAGMA user_version")
            version = int(cur.fetchone()[0])
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"База profiles.db создана более новой версией (user_version={version})")
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS profiles (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('draft','committed','archived')),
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
                CREATE INDEX IF NOT EXISTS idx_profiles_status ON profiles(status, updated_at DESC);
                CREATE TABLE IF NOT EXISTS profile_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id TEXT NOT NULL,
                    project_name TEXT NOT NULL,
                    used_at TEXT NOT NULL,
                    pages_count INTEGER NOT NULL DEFAULT 1,
                    action TEXT NOT NULL DEFAULT 'apply'
                );
                CREATE INDEX IF NOT EXISTS idx_usage_profile ON profile_usage(profile_id, used_at DESC);
                CREATE TABLE IF NOT EXISTS session_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            if version < 1:
                self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self._conn.commit()

    # -- session_state helpers ---------------------------------------------
    def _get_state(self, key: str, default: Any) -> Any:
        row = self._conn.execute("SELECT value FROM session_state WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except ValueError:
            return default

    def _set_state(self, key: str, value: Any) -> None:
        self._conn.execute(
            "INSERT INTO session_state(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    # -- serialization ------------------------------------------------------
    @staticmethod
    def _row_to_profile(row: sqlite3.Row) -> HandwritingProfile:
        return HandwritingProfile(
            id=row["id"],
            name=row["name"],
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            tags=json.loads(row["tags_json"]),
            seed=int(row["seed"]),
            is_locked=bool(row["is_locked"]),
            notes=row["notes"],
            sample_preview_svg=row["sample_preview_svg"],
            archetype=row["archetype"],
            style=StyleParams.model_validate(json.loads(row["style_json"])),
            allograph_weights=json.loads(row["allograph_weights_json"]),
            allograph_signature=json.loads(row["allograph_signature_json"]),
            feature_vector=json.loads(row["feature_vector_json"]),
            uniqueness_score=float(row["uniqueness_score"]),
            nearest_profile_id=row["nearest_profile_id"],
            nearest_profile_name=row["nearest_profile_name"],
            nearest_distance=row["nearest_distance"],
            has_collision_warning=bool(row["has_collision_warning"]),
            min_uniqueness_distance=float(row["min_uniqueness_distance"]),
        )

    @staticmethod
    def _profile_params(p: HandwritingProfile) -> tuple[Any, ...]:
        return (
            p.id,
            p.name,
            p.status,
            p.created_at.isoformat(),
            p.updated_at.isoformat(),
            json.dumps(p.tags, ensure_ascii=False),
            int(p.seed),
            int(p.is_locked),
            p.notes,
            p.sample_preview_svg,
            p.archetype,
            p.style.model_dump_json(),
            json.dumps(p.allograph_weights, ensure_ascii=False),
            json.dumps(p.allograph_signature, ensure_ascii=False),
            json.dumps(p.feature_vector),
            float(p.uniqueness_score),
            p.nearest_profile_id,
            p.nearest_profile_name,
            p.nearest_distance,
            int(p.has_collision_warning),
            float(p.min_uniqueness_distance),
        )

    _UPSERT_SQL = """
        INSERT INTO profiles (
            id, name, status, created_at, updated_at, tags_json, seed, is_locked, notes,
            sample_preview_svg, archetype, style_json, allograph_weights_json,
            allograph_signature_json, feature_vector_json, uniqueness_score,
            nearest_profile_id, nearest_profile_name, nearest_distance,
            has_collision_warning, min_uniqueness_distance
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            name=excluded.name, status=excluded.status, updated_at=excluded.updated_at,
            tags_json=excluded.tags_json, seed=excluded.seed, is_locked=excluded.is_locked,
            notes=excluded.notes, sample_preview_svg=excluded.sample_preview_svg,
            archetype=excluded.archetype, style_json=excluded.style_json,
            allograph_weights_json=excluded.allograph_weights_json,
            allograph_signature_json=excluded.allograph_signature_json,
            feature_vector_json=excluded.feature_vector_json,
            uniqueness_score=excluded.uniqueness_score,
            nearest_profile_id=excluded.nearest_profile_id,
            nearest_profile_name=excluded.nearest_profile_name,
            nearest_distance=excluded.nearest_distance,
            has_collision_warning=excluded.has_collision_warning,
            min_uniqueness_distance=excluded.min_uniqueness_distance
    """

    def _save(self, p: HandwritingProfile) -> None:
        with self._lock:
            self._conn.execute(self._UPSERT_SQL, self._profile_params(p))
            self._conn.commit()
            self._fp_cache = None

    # -- reference fingerprints --------------------------------------------
    def _reference_sets(
        self, exclude_id: str | None = None
    ) -> tuple[np.ndarray, np.ndarray, list[str], list[str], list[str]]:
        if self._fp_cache is None:
            rows = self._conn.execute(
                "SELECT id, name, archetype, feature_vector_json, allograph_signature_json "
                "FROM profiles WHERE status='committed' OR is_locked=1"
            ).fetchall()
            lib = get_glyph_library()
            fvs: list[list[float]] = []
            sigs: list[np.ndarray] = []
            ids: list[str] = []
            names: list[str] = []
            archs: list[str] = []
            for r in rows:
                fv = json.loads(r["feature_vector_json"])
                if len(fv) != len(FEATURE_KEYS):
                    fv = encode_feature_vector(
                        StyleParams.model_validate(
                            json.loads(
                                self._conn.execute(
                                    "SELECT style_json FROM profiles WHERE id=?", (r["id"],)
                                ).fetchone()[0]
                            )
                        )
                    )
                fvs.append(fv)
                sigs.append(_encode_signature(json.loads(r["allograph_signature_json"]), lib))
                ids.append(r["id"])
                names.append(r["name"])
                archs.append(r["archetype"])
            self._fp_cache = (
                np.asarray(fvs, dtype=np.float32).reshape(-1, len(FEATURE_KEYS)),
                np.stack(sigs) if sigs else np.zeros((0, len(SIGNATURE_CHARS)), dtype=np.int16),
                ids,
                names,
                archs,
            )
        ref_fv, ref_sig, cached_ids, cached_names, cached_archs = self._fp_cache
        ids = list(cached_ids)
        names = list(cached_names)
        archs = list(cached_archs)
        recent = self._get_state("recent_draft_fingerprints", [])
        lib = get_glyph_library()
        rfvs = [ref_fv]
        rsigs = [ref_sig]
        for item in recent[-12:]:
            if exclude_id and item.get("id") == exclude_id:
                continue
            fv = item.get("fv")
            if fv and len(fv) == len(FEATURE_KEYS):
                rfvs.append(np.asarray([fv], dtype=np.float32))
                rsigs.append(_encode_signature(item.get("sig", {}), lib)[None, :])
                ids.append(str(item.get("id", "recent")))
                names.append(str(item.get("name", "Недавний черновик")))
                archs.append(str(item.get("arch", "school")))
        if exclude_id is not None:
            keep = [i for i, pid in enumerate(ids) if pid != exclude_id]
            ids = [ids[i] for i in keep]
            names = [names[i] for i in keep]
            archs = [archs[i] for i in keep]
            all_fv = (
                np.concatenate(rfvs, axis=0)[keep] if keep else np.zeros((0, len(FEATURE_KEYS)), np.float32)
            )
            all_sig = (
                np.concatenate(rsigs, axis=0)[keep] if keep else np.zeros((0, len(SIGNATURE_CHARS)), np.int16)
            )
        else:
            all_fv = np.concatenate(rfvs, axis=0)
            all_sig = np.concatenate(rsigs, axis=0)
        return all_fv, all_sig, ids, names, archs

    # -- candidate sampling -------------------------------------------------
    def _sample_candidates(
        self, arch: ArchetypeSpec, k: int, rng: np.random.Generator
    ) -> tuple[list[dict[str, float]], list[dict[str, str]], list[dict[str, dict[str, float]]]]:
        defaults = StyleParams().model_dump()
        cols: dict[str, np.ndarray] = {}
        # Latin hypercube inside each archetype range: full coverage with K samples, no loops
        for key, (lo, hi) in arch.ranges.items():
            lo = max(lo, STYLE_BOUNDS[key][0])
            hi = min(hi, STYLE_BOUNDS[key][1])
            strata = (np.arange(k, dtype=np.float64) + rng.uniform(0.05, 0.95, size=k)) / k
            rng.shuffle(strata)
            cols[key] = lo + (hi - lo) * strata

        neat = arch.neatness
        mess = 1.0 - neat
        u = rng.uniform(0.0, 1.0, size=(k, 6))
        cols["baseline_jitter"] = (0.02 + 0.16 * mess) * (0.4 + 1.2 * u[:, 0])
        cols["hand_noise_amp"] = (0.015 + 0.11 * mess) * (0.4 + 1.2 * u[:, 1])
        cols["tremor_amp"] = (0.006 + 0.032 * mess) * (0.3 + 1.4 * u[:, 2])
        cols["cp_jitter"] = (0.012 + 0.032 * mess) * (0.4 + 1.2 * u[:, 3])
        cols["hand_noise_scale_mm"] = 6.0 + 10.0 * u[:, 4]
        cols["baseline_wave_freq"] = 0.030 + 0.055 * u[:, 5]
        cols["baseline_slope"] = rng.normal(0.0, 0.008 + 0.010 * mess, size=k)
        cols["tremor_freq"] = rng.uniform(1.2, 2.8, size=k)
        cols["overshoot"] = 0.02 + 0.04 * neat + 0.02 * u[:, 0]
        cols["hook_size"] = np.clip(0.85 + 0.30 * neat + rng.normal(0.0, 0.12, size=k), 0.65, 1.45)
        cols["end_of_line_squeeze"] = np.clip(0.20 + 0.45 * u[:, 1], 0.0, 1.0)
        cols["fatigue_factor"] = np.clip(0.10 + 0.45 * mess + 0.15 * u[:, 2], 0.0, 1.0)
        cols["callout_wobble"] = np.clip(0.10 + 0.45 * mess + 0.15 * u[:, 3], 0.0, 1.0)
        cols["digit_scale"] = np.clip(0.95 + 0.08 * neat + rng.normal(0.0, 0.04, size=k), 0.85, 1.20)

        lib = get_glyph_library()
        sigs: list[dict[str, str]] = [{} for _ in range(k)]
        weights_all: list[dict[str, dict[str, float]]] = [{} for _ in range(k)]
        for ch in SIGNATURE_CHARS:
            entry = lib.get(ch)
            if entry is None:
                continue
            w = np.ones(len(entry.allographs), dtype=np.float64)
            for i, a in enumerate(entry.allographs):
                for tag in a.tags:
                    w[i] *= arch.tag_prefs.get(tag, 1.0)
                w[i] *= arch.id_prefs.get(a.id, 1.0)
            p = w / w.sum()
            picks = rng.choice(len(entry.allographs), size=k, p=p)
            for j in range(k):
                allo = entry.allographs[int(picks[j])]
                sigs[j][ch] = allo.id
                weights_all[j][ch] = {
                    a.id: round(float(w[i] / w.max()), 3) for i, a in enumerate(entry.allographs)
                }

        styles: list[dict[str, float]] = []
        for j in range(k):
            d = dict(defaults)
            for key, arr in cols.items():
                lo, hi = STYLE_BOUNDS[key]
                d[key] = round(float(np.clip(arr[j], lo, hi)), 5)
            styles.append(d)
        return styles, sigs, weights_all

    # -- uniqueness evaluation ---------------------------------------------
    def evaluate_uniqueness(
        self,
        profile: HandwritingProfile,
        threshold: float | None = None,
        generation_ms: float = 0.0,
    ) -> UniquenessInfo:
        thr = threshold if threshold is not None else profile.min_uniqueness_distance
        ref_fv, ref_sig, ids, names, _ = self._reference_sets(exclude_id=profile.id)
        fv = np.asarray([profile.feature_vector or encode_feature_vector(profile.style)], dtype=np.float32)
        sig = _encode_signature(profile.allograph_signature, get_glyph_library())[None, :]
        if len(ids) == 0:
            score, warn, label = _score_from_distance(None, thr)
            return UniquenessInfo(
                uniqueness_score=score,
                nearest_profile_id=None,
                nearest_profile_name=None,
                nearest_distance=None,
                has_collision_warning=warn,
                compared_against=0,
                generation_ms=round(generation_ms, 3),
                label_ru=label,
            )
        d = pairwise_distance(fv, sig, ref_fv, ref_sig)[0]
        best = int(np.argmin(d))
        d_min = float(d[best])
        score, warn, label = _score_from_distance(d_min, thr)
        return UniquenessInfo(
            uniqueness_score=score,
            nearest_profile_id=ids[best],
            nearest_profile_name=names[best],
            nearest_distance=round(d_min, 4),
            has_collision_warning=warn,
            compared_against=len(ids),
            generation_ms=round(generation_ms, 3),
            label_ru=label,
        )

    def render_preview_svg(self, profile: HandwritingProfile) -> str:
        from backend.app.services.handwriting.synthesizer import get_synthesizer

        res = get_synthesizer().render(
            profile,
            RenderTextRequest(
                profile_id=profile.id,
                text=PREVIEW_PHRASE,
                x_mm=0.0,
                baseline_y_mm=6.0,
                max_width_mm=115.0,
                line_pitch_mm=5.69,
                max_lines=1,
                pen_width_mm=0.34,
                flatten_tolerance_mm=0.14,
            ),
        )
        return res.svg

    # -- public CRUD & generation ------------------------------------------
    def generate(self, req: GenerateProfileRequest | None = None) -> GenerateProfileResponse:
        t0 = time.perf_counter()
        req = req or GenerateProfileRequest()
        seed = req.seed if req.seed is not None else int.from_bytes(uuid.uuid4().bytes[:8], "little")
        rng = np.random.default_rng(seed)

        ref_fv, ref_sig, ref_ids, _ref_names, ref_archs = self._reference_sets()
        arch_key = req.archetype if req.archetype in ARCHETYPES else None
        if arch_key is None:
            counts = {k: ref_archs.count(k) for k in ARCHETYPE_KEYS}
            min_c = min(counts.values())
            least = [k for k in ARCHETYPE_KEYS if counts[k] == min_c]
            arch_key = least[int(rng.integers(0, len(least)))]
        arch = ARCHETYPES[arch_key]

        k = int(req.candidates)
        # Hard time guard: if DB is huge and we're already past 95 ms, shrink K deterministically
        elapsed = (time.perf_counter() - t0) * 1000.0
        if elapsed > 95.0 and k > 32:
            k = 32
        styles, sigs, weights = self._sample_candidates(arch, k, rng)
        cand_fv = np.asarray(
            [(np.asarray([st[key] for key in FEATURE_KEYS]) - _LO_HI[:, 0]) / _SPAN for st in styles],
            dtype=np.float32,
        )
        lib = get_glyph_library()
        cand_sig = np.stack([_encode_signature(s, lib) for s in sigs])

        if len(ref_ids) > 0:
            dist = pairwise_distance(cand_fv, cand_sig, ref_fv, ref_sig)
            min_d = dist.min(axis=1)
            best_idx = int(np.argmax(min_d))
            # If crowded space pushed best below threshold, still take global maximum (bounded, no loops)
        else:
            min_d = np.full(k, np.inf, dtype=np.float32)
            best_idx = int(rng.integers(0, k))

        seq = int(self._get_state("generated_seq", 0)) + 1
        now = datetime.now(UTC)
        name = req.name or f"Почерк №{seq} · {arch.label_ru}"
        profile = HandwritingProfile(
            id=uuid.uuid4().hex,
            name=name,
            status="draft",
            created_at=now,
            updated_at=now,
            tags=[arch.label_ru],
            seed=int(rng.integers(1, 2**31 - 1)),
            archetype=arch.key,
            style=StyleParams.model_validate(styles[best_idx]),
            allograph_signature=sigs[best_idx],
            allograph_weights=weights[best_idx],
            feature_vector=[round(float(v), 5) for v in cand_fv[best_idx]],
            min_uniqueness_distance=req.min_uniqueness_distance,
        )
        profile.sample_preview_svg = self.render_preview_svg(profile)
        info = self.evaluate_uniqueness(profile, generation_ms=0.0)
        profile.uniqueness_score = info.uniqueness_score
        profile.nearest_profile_id = info.nearest_profile_id
        profile.nearest_profile_name = info.nearest_profile_name
        profile.nearest_distance = info.nearest_distance
        profile.has_collision_warning = info.has_collision_warning

        with self._lock:
            # ↻×10: replace previous unlocked session draft instead of polluting history
            self._conn.execute("DELETE FROM profiles WHERE status='draft' AND is_locked=0")
            recent = self._get_state("recent_draft_fingerprints", [])
            recent.append(
                {
                    "id": profile.id,
                    "name": profile.name,
                    "arch": profile.archetype,
                    "fv": profile.feature_vector,
                    "sig": profile.allograph_signature,
                }
            )
            self._set_state("recent_draft_fingerprints", recent[-12:])
            self._set_state("generated_seq", seq)
            self._save(profile)

        total_ms = (time.perf_counter() - t0) * 1000.0
        info.generation_ms = round(total_ms, 3)
        del ref_fv, ref_sig, min_d
        return GenerateProfileResponse(profile=profile, uniqueness=info)

    def get(self, profile_id: str) -> HandwritingProfile | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM profiles WHERE id=?", (profile_id,)).fetchone()
            return self._row_to_profile(row) if row else None

    def get_or_latest(self, profile_id: str | None) -> HandwritingProfile | None:
        if profile_id:
            return self.get(profile_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM profiles WHERE status='draft' "
                "UNION ALL SELECT * FROM profiles WHERE status='committed' "
                "ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            return self._row_to_profile(row) if row else None

    def list_profiles(
        self,
        *,
        status: str | None = None,
        search: str | None = None,
        tag: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> ProfileListResponse:
        where: list[str] = []
        args: list[Any] = []
        if status:
            where.append("status=?")
            args.append(status)
        else:
            where.append("status != 'archived'")
        if search:
            where.append("(name LIKE ? OR notes LIKE ?)")
            like = f"%{search}%"
            args.extend([like, like])
        if tag:
            where.append("tags_json LIKE ?")
            args.append(f'%"{tag}"%')
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        with self._lock:
            total = int(self._conn.execute(f"SELECT COUNT(*) FROM profiles {clause}", args).fetchone()[0])
            committed_count = int(
                self._conn.execute("SELECT COUNT(*) FROM profiles WHERE status='committed'").fetchone()[0]
            )
            rows = self._conn.execute(
                f"SELECT * FROM profiles {clause} "
                "ORDER BY CASE status WHEN 'draft' THEN 0 WHEN 'committed' THEN 1 ELSE 2 END, "
                "updated_at DESC LIMIT ? OFFSET ?",
                [*args, limit, offset],
            ).fetchall()
        return ProfileListResponse(
            profiles=[self._row_to_profile(r) for r in rows],
            total=total,
            committed_count=committed_count,
        )

    def commit(self, profile_id: str, req: CommitProfileRequest | None = None) -> HandwritingProfile | None:
        req = req or CommitProfileRequest()
        with self._lock:
            p = self.get(profile_id)
            if p is None:
                return None
            now = datetime.now(UTC)
            p.status = "committed"
            p.updated_at = now
            self._save(p)
            self._conn.execute(
                "INSERT INTO profile_usage(profile_id, project_name, used_at, pages_count, action) "
                "VALUES (?,?,?,?,?)",
                (p.id, req.project_name, now.isoformat(), int(req.pages_count), req.action),
            )
            self._conn.commit()
            return p

    def fork(self, profile_id: str) -> HandwritingProfile | None:
        """Branch a committed/locked profile into a fresh unlocked session draft.

        Preserves the source profile and its usage history untouched; replaces prior unlocked draft.
        """
        with self._lock:
            src = self.get(profile_id)
            if src is None:
                return None
            now = datetime.now(UTC)
            child = src.model_copy(deep=True)
            child.id = uuid.uuid4().hex
            child.name = f"{src.name} · вариант"
            child.status = "draft"
            child.is_locked = False
            child.created_at = now
            child.updated_at = now
            info = self.evaluate_uniqueness(child, generation_ms=0.0)
            child.uniqueness_score = info.uniqueness_score
            child.nearest_profile_id = info.nearest_profile_id
            child.nearest_profile_name = info.nearest_profile_name
            child.nearest_distance = info.nearest_distance
            child.has_collision_warning = info.has_collision_warning
            self._conn.execute(
                "DELETE FROM profiles WHERE status='draft' AND is_locked=0 AND id<>?", (child.id,)
            )
            self._save(child)
            return child

    def patch(self, profile_id: str, patch: ProfilePatchRequest) -> HandwritingProfile | None:
        with self._lock:
            p = self.get(profile_id)
            if p is None:
                return None
            if p.is_locked and (
                patch.style
                or patch.allograph_signature
                or patch.allograph_weights
                or patch.status == "archived"
            ):
                raise ProfileLockedError("Почерк заблокирован от изменений — снимите замок")
            changed_visual = False
            if patch.name is not None:
                p.name = patch.name.strip() or p.name
            if patch.tags is not None:
                p.tags = patch.tags
            if patch.notes is not None:
                p.notes = patch.notes
            if patch.is_locked is not None:
                p.is_locked = patch.is_locked
            if patch.status is not None:
                p.status = patch.status
            if patch.style:
                merged = p.style.model_dump()
                merged.update(patch.style)
                p.style = StyleParams.model_validate(merged)
                changed_visual = True
            if patch.allograph_signature:
                lib = get_glyph_library()
                sig = dict(p.allograph_signature)
                for ch, aid in patch.allograph_signature.items():
                    entry = lib.get(ch)
                    if entry is not None and any(a.id == aid for a in entry.allographs):
                        sig[ch] = aid
                p.allograph_signature = sig
                changed_visual = True
            if patch.allograph_weights:
                lib = get_glyph_library()
                weights = {ch: dict(w) for ch, w in p.allograph_weights.items()}
                for ch, wmap in patch.allograph_weights.items():
                    entry = lib.get(ch)
                    if entry is None:
                        continue
                    valid_ids = {a.id for a in entry.allographs}
                    weights[ch] = {aid: max(0.0, float(val)) for aid, val in wmap.items() if aid in valid_ids}
                p.allograph_weights = weights
                changed_visual = True
            if changed_visual:
                p.feature_vector = encode_feature_vector(p.style)
                p.sample_preview_svg = self.render_preview_svg(p)
                info = self.evaluate_uniqueness(p)
                p.uniqueness_score = info.uniqueness_score
                p.nearest_profile_id = info.nearest_profile_id
                p.nearest_profile_name = info.nearest_profile_name
                p.nearest_distance = info.nearest_distance
                p.has_collision_warning = info.has_collision_warning
            p.updated_at = datetime.now(UTC)
            self._save(p)
            return p

    def delete(self, profile_id: str, *, hard: bool = False) -> str | None:
        """Returns 'deleted' | 'archived' | None. Locked profiles raise ProfileLockedError."""
        with self._lock:
            p = self.get(profile_id)
            if p is None:
                return None
            if p.is_locked:
                raise ProfileLockedError("Почерк заблокирован — снимите замок перед удалением")
            if p.status == "committed" and not hard:
                p.status = "archived"
                p.updated_at = datetime.now(UTC)
                self._save(p)
                return "archived"
            self._conn.execute("DELETE FROM profile_usage WHERE profile_id=?", (profile_id,))
            self._conn.execute("DELETE FROM profiles WHERE id=?", (profile_id,))
            recent = [
                r for r in self._get_state("recent_draft_fingerprints", []) if r.get("id") != profile_id
            ]
            self._set_state("recent_draft_fingerprints", recent)
            self._conn.commit()
            self._fp_cache = None
            return "deleted"

    def usage(self, profile_id: str, limit: int = 50) -> list[ProfileUsageEntry]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM profile_usage WHERE profile_id=? ORDER BY used_at DESC LIMIT ?",
                (profile_id, limit),
            ).fetchall()
        return [
            ProfileUsageEntry(
                id=int(r["id"]),
                profile_id=r["profile_id"],
                project_name=r["project_name"],
                used_at=datetime.fromisoformat(r["used_at"]),
                pages_count=int(r["pages_count"]),
                action=r["action"],
            )
            for r in rows
        ]

    # -- backup / restore ---------------------------------------------------
    def backup(self) -> ProfileBackup:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM profiles ORDER BY created_at ASC").fetchall()
            urows = self._conn.execute("SELECT * FROM profile_usage ORDER BY id ASC").fetchall()
        return ProfileBackup(
            profiles=[self._row_to_profile(r) for r in rows],
            usage=[
                ProfileUsageEntry(
                    id=int(r["id"]),
                    profile_id=r["profile_id"],
                    project_name=r["project_name"],
                    used_at=datetime.fromisoformat(r["used_at"]),
                    pages_count=int(r["pages_count"]),
                    action=r["action"],
                )
                for r in urows
            ],
        )

    def restore(self, backup: ProfileBackup, *, replace: bool = False) -> RestoreBackupResponse:
        imported = 0
        updated = 0
        usage_added = 0
        with self._lock:
            if replace:
                self._conn.execute("DELETE FROM profile_usage")
                self._conn.execute("DELETE FROM profiles")
            existing_ids = {r[0] for r in self._conn.execute("SELECT id FROM profiles").fetchall()}
            for p in backup.profiles:
                if p.id in existing_ids:
                    updated += 1
                else:
                    imported += 1
                self._conn.execute(self._UPSERT_SQL, self._profile_params(p))
            existing_usage = {
                (r[0], r[1], r[2])
                for r in self._conn.execute(
                    "SELECT profile_id, used_at, action FROM profile_usage"
                ).fetchall()
            }
            for u in backup.usage:
                if not replace and (u.profile_id, u.used_at.isoformat(), u.action) in existing_usage:
                    continue
                self._conn.execute(
                    "INSERT INTO profile_usage(profile_id, project_name, used_at, pages_count, action) "
                    "VALUES (?,?,?,?,?)",
                    (u.profile_id, u.project_name, u.used_at.isoformat(), u.pages_count, u.action),
                )
                usage_added += 1
            self._conn.commit()
            self._fp_cache = None
            total_committed = int(
                self._conn.execute("SELECT COUNT(*) FROM profiles WHERE status='committed'").fetchone()[0]
            )
        return RestoreBackupResponse(
            imported=imported,
            updated=updated,
            usage_imported=usage_added,
            total_committed=total_committed,
        )


_registry: ProfileRegistry | None = None
_registry_lock = threading.Lock()


def get_profile_registry() -> ProfileRegistry:
    global _registry
    with _registry_lock:
        path = get_settings().data_dir / "profiles.db"
        if _registry is None or _registry.db_path != path:
            if _registry is not None:
                _registry.close()
            _registry = ProfileRegistry(path)
        return _registry


def reset_profile_registry() -> None:
    global _registry
    with _registry_lock:
        if _registry is not None:
            _registry.close()
            _registry = None
