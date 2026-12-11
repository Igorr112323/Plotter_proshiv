"""Runtime loader of the glyph library (handwriter/assets/glyphs/*.json).

Two form schemas are supported:
  - stroke forms: {"adv","entry","exit","strokes":[{"k","w","p"}]}
  - outline forms (from a handwriting font): {"adv","entry","exit","outlines":[[pts]]}
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "assets", "glyphs")


class GlyphForm:
    __slots__ = ("adv", "entry", "exit", "strokes", "outlines",
                 "join_in", "join_out", "char", "form_idx",
                 "entry_dir", "exit_dir")

    def __init__(self, char: str, form_idx: int, data: dict) -> None:
        self.char = char
        self.form_idx = form_idx
        self.adv = float(data["adv"])
        entry = data.get("entry")
        exit_ = data.get("exit")
        self.entry = tuple(entry) if entry else None
        self.exit = tuple(exit_) if exit_ else None
        ed = data.get("entry_dir")
        xd = data.get("exit_dir")
        self.entry_dir = tuple(ed) if ed else None
        self.exit_dir = tuple(xd) if xd else None
        self.join_in = bool(data.get("join_in", True))
        self.join_out = bool(data.get("join_out", True))
        self.strokes = [
            {
                "k": s.get("k", "main"),
                "w": float(s.get("w", 1.0)),
                "p": [tuple(p) for p in s["p"]],
            }
            for s in data.get("strokes", [])
        ]
        self.outlines = [
            [tuple(p) for p in cont]
            for cont in data.get("outlines", [])
        ]


class GlyphLibrary:
    """All glyph forms, indexed by character."""

    def __init__(self) -> None:
        self.forms: Dict[str, List[GlyphForm]] = {}
        self.space_adv = 0.55
        self._load_all()

    def _load_all(self) -> None:
        if not os.path.isdir(ASSET_DIR):
            raise FileNotFoundError(
                f"Не найдена библиотека глифов: {ASSET_DIR}"
            )
        for fname in sorted(os.listdir(ASSET_DIR)):
            if not fname.endswith(".json"):
                continue
            with open(os.path.join(ASSET_DIR, fname), "r", encoding="utf-8") as f:
                data = json.load(f)
            for ch, forms in data.get("glyphs", {}).items():
                if isinstance(forms, dict) and forms.get("space"):
                    continue
                for form in forms:
                    if form.get("space"):
                        try:
                            self.space_adv = float(form["adv"])
                        except Exception:
                            pass
                        continue
                    if not (form.get("strokes") or form.get("outlines")):
                        continue
                    bucket = self.forms.setdefault(ch, [])
                    bucket.append(GlyphForm(ch, len(bucket), form))

    def forms_for(self, ch: str) -> Optional[List[GlyphForm]]:
        return self.forms.get(ch)

    def has(self, ch: str) -> bool:
        return ch in self.forms

    ADV_SCALE = 1.09   # global letterspacing of the style

    def adv_of(self, ch: str) -> float:
        """Average advance used for text measurement."""
        forms = self.forms.get(ch)
        if not forms:
            return self.space_adv
        return sum(f.adv for f in forms) / len(forms) * self.ADV_SCALE


_LIB: Optional[GlyphLibrary] = None


def get_library() -> GlyphLibrary:
    global _LIB
    if _LIB is None:
        _LIB = GlyphLibrary()
    return _LIB
