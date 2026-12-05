"""Extensible JSON monoline glyph library (bundled base sets + user custom sets from Stage 6)."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from backend.app.core.config import get_glyphs_dir, get_settings
from backend.app.services.handwriting.glyphs_cyrillic import (
    build_cyrillic_lowercase,
    build_cyrillic_uppercase,
)
from backend.app.services.handwriting.glyphs_latin_digits import (
    build_digits,
    build_latin,
    build_punctuation,
)
from backend.app.services.handwriting.models import (
    AllographDef,
    GlyphEntry,
    GlyphSet,
    StrokeSpec,
    StyleParams,
)
from backend.app.services.handwriting.primitives import Cubic, Stroke, evaluate_primitive

BASE_SET_FILENAMES = ("cyrillic_monoline.json", "latin_monoline.json", "digits_symbols_monoline.json")


def build_base_sets() -> list[GlyphSet]:
    lower = build_cyrillic_lowercase()
    upper = build_cyrillic_uppercase()
    latin = build_latin(lower, upper)
    digits = build_digits()
    punct = build_punctuation(digits)
    return [
        GlyphSet(
            set_id="ru_cursive_base",
            title="Русская пропись — кириллица А–Я, а–я, Ёё",
            script="cyrillic",
            glyphs={**lower, **upper},
        ),
        GlyphSet(
            set_id="latin_cursive_base",
            title="Латиница A–Z, a–z (рукописная)",
            script="latin",
            glyphs=latin,
        ),
        GlyphSet(
            set_id="digits_symbols_base",
            title="Цифры 0–9, пунктуация и знаки тетрадей",
            script="symbols",
            glyphs={**digits, **punct},
        ),
    ]


def export_base_sets(target_dir: Path) -> list[Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    manifest_sets = []
    for gs, filename in zip(build_base_sets(), BASE_SET_FILENAMES, strict=True):
        path = target_dir / filename
        path.write_text(gs.model_dump_json(indent=2) + "\n", encoding="utf-8")
        written.append(path)
        manifest_sets.append(
            {
                "file": filename,
                "set_id": gs.set_id,
                "title": gs.title,
                "script": gs.script,
                "chars": len(gs.glyphs),
                "allographs": sum(len(e.allographs) for e in gs.glyphs.values()),
            }
        )
    manifest = {
        "format": "inkflow-glyph-manifest",
        "version": 1,
        "units": "normalized: baseline y=0, x-height y=-1, ascender/caps y=-2.05, descender y=+1.05 (Y down)",
        "custom_override_dir": "{data_dir}/glyphs/*.json",
        "sets": manifest_sets,
    }
    mpath = target_dir / "manifest.json"
    mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    written.append(mpath)
    return written


def _join_strokes(strokes: list[Stroke], tolerance: float = 0.28) -> list[Stroke]:
    """Merge touching Bezier chains inside one glyph; heal tiny (<0.28) parametric seams."""
    if not strokes:
        return []
    out: list[Stroke] = [list(strokes[0])]
    for st in strokes[1:]:
        if not st:
            continue
        if not out[-1]:
            out[-1] = list(st)
            continue
        prev_end = out[-1][-1][3]
        cur_start = st[0][0]
        dist = math.hypot(prev_end[0] - cur_start[0], prev_end[1] - cur_start[1])
        if dist < 1e-6:
            merged_first: Cubic = (prev_end, st[0][1], st[0][2], st[0][3])
            out[-1].append(merged_first)
            out[-1].extend(st[1:])
        elif dist <= tolerance:
            # Snap joint and pull the first control handle slightly toward the incoming point
            c1 = (
                st[0][1][0] + 0.45 * (prev_end[0] - cur_start[0]),
                st[0][1][1] + 0.45 * (prev_end[1] - cur_start[1]),
            )
            out[-1].append((prev_end, c1, st[0][2], st[0][3]))
            out[-1].extend(st[1:])
        else:
            out.append(list(st))
    return [s for s in out if s]


class GlyphLibrary:
    """Merged view over bundled base JSON sets and user custom JSON sets."""

    def __init__(self, base_dir: Path | None = None, custom_dir: Path | None = None) -> None:
        self.base_dir = base_dir or get_glyphs_dir()
        self.custom_dir = custom_dir or (get_settings().data_dir / "glyphs")
        self.glyphs: dict[str, GlyphEntry] = {}
        self.set_sources: dict[str, str] = {}
        self.sets_loaded: list[str] = []
        self._resolve_cache: dict[
            tuple[int, float, float, float, float, float], tuple[list[Stroke], list[Stroke]]
        ] = {}
        self.reload()

    def reload(self) -> None:
        # Drop cached strokes BEFORE releasing strong refs to AllographDef (id() keys stay valid)
        self._resolve_cache.clear()
        self.glyphs.clear()
        self.set_sources.clear()
        self.sets_loaded.clear()
        loaded_any = False
        if self.base_dir.is_dir():
            for path in sorted(self.base_dir.glob("*.json")):
                if path.name == "manifest.json":
                    continue
                try:
                    gs = GlyphSet.model_validate_json(path.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001 - skip malformed optional set, keep app usable
                    continue
                self._merge(gs, source="base")
                loaded_any = True
        if not loaded_any:
            for gs in build_base_sets():
                self._merge(gs, source="builtin")
        if self.custom_dir.is_dir():
            for path in sorted(self.custom_dir.glob("*.json")):
                if path.name == "manifest.json":
                    continue
                try:
                    gs = GlyphSet.model_validate_json(path.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    continue
                gs.custom = True
                self._merge(gs, source=f"custom:{gs.set_id}")

    def _merge(self, gs: GlyphSet, source: str) -> None:
        self.sets_loaded.append(gs.set_id)
        for ch, entry in gs.glyphs.items():
            if ch in self.glyphs and source.startswith("custom"):
                # Custom sets can replace a whole char OR append allographs with new IDs
                existing = self.glyphs[ch]
                by_id = {a.id: a for a in entry.allographs}
                merged = [by_id.pop(a.id, a) for a in existing.allographs] + list(by_id.values())
                default = (
                    entry.default_allograph
                    if entry.default_allograph in {a.id for a in merged}
                    else existing.default_allograph
                )
                self.glyphs[ch] = GlyphEntry(
                    char=ch, name=entry.name or existing.name, default_allograph=default, allographs=merged
                )
            else:
                self.glyphs[ch] = entry
            self.set_sources[ch] = source

    def __contains__(self, ch: str) -> bool:
        return ch in self.glyphs

    def get(self, ch: str) -> GlyphEntry | None:
        return self.glyphs.get(ch)

    def save_custom_set(self, gs: GlyphSet) -> Path:
        """Stage 6 «Студия букв» hook: persist user glyph set in the exact same JSON schema."""
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        gs.custom = True
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in gs.set_id)
        path = self.custom_dir / f"{safe_id}.json"
        path.write_text(gs.model_dump_json(indent=2) + "\n", encoding="utf-8")
        self.reload()
        return path

    def resolve_allograph_strokes(
        self, allo: AllographDef, style: StyleParams
    ) -> tuple[list[Stroke], list[Stroke]]:
        # Pure function of (allograph, 5 shape knobs); per-instance per-letter jitter happens downstream.
        # self.glyphs holds a strong ref to every allo for the lifetime of this cache (cleared on reload).
        key = (
            id(allo),
            style.roundness,
            style.loop_openness,
            style.hook_size,
            style.overshoot,
            style.oval_tilt_deg,
        )
        cached = self._resolve_cache.get(key)
        if cached is not None:
            return cached
        overrides = {
            "roundness": style.roundness,
            "loop_openness": style.loop_openness,
            "hook_size": style.hook_size,
            "overshoot": style.overshoot,
            "oval_tilt_deg": style.oval_tilt_deg,
        }
        body_parts = [self._resolve_stroke(s, overrides) for s in allo.body]
        post_parts = [self._resolve_stroke(s, overrides) for s in allo.post]
        resolved = (_join_strokes(body_parts), [s for s in post_parts if s])
        if len(self._resolve_cache) >= 4096:
            self._resolve_cache.clear()
        self._resolve_cache[key] = resolved
        return resolved

    @staticmethod
    def _resolve_stroke(spec: StrokeSpec, overrides: dict[str, float]) -> Stroke:
        if spec.prim is not None:
            raw = evaluate_primitive(spec.prim.model_dump(), overrides)
            return [
                (
                    (float(a[0]), float(a[1])),
                    (float(b[0]), float(b[1])),
                    (float(c[0]), float(c[1])),
                    (float(d[0]), float(d[1])),
                )
                for a, b, c, d in raw
            ]
        return [
            (
                (float(a[0]), float(a[1])),
                (float(b[0]), float(b[1])),
                (float(c[0]), float(c[1])),
                (float(d[0]), float(d[1])),
            )
            for a, b, c, d in spec.beziers
        ]


@lru_cache(maxsize=1)
def get_glyph_library() -> GlyphLibrary:
    return GlyphLibrary()


def reset_glyph_library_cache() -> None:
    get_glyph_library.cache_clear()
