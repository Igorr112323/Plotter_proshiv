"""Serialise tools/glyph_defs.py into handwriter/assets/glyphs/*.json.

Run:  .venv/bin/python tools/build_glyphs.py
The generated JSON files are the runtime glyph library and can be extended by
hand (new variants can be appended to the per-character form lists).
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import glyph_defs  # noqa: E402

OUT_DIR = os.path.join(ROOT, "handwriter", "assets", "glyphs")

GROUPS = {
    "cyrillic_lower.json": "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
    "cyrillic_upper.json": "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ",
    "latin_lower.json": "abcdefghijklmnopqrstuvwxyz",
    "latin_upper.json": "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "digits.json": "0123456789",
}


def _normalize_form(form: dict) -> dict:
    """Guarantee that entry == first stroke start and exit == a real stroke end.

    The writer connects letters by joining the previous exit to the next entry,
    so anchors must sit exactly on the drawn ink.
    """
    import math

    strokes = form["strokes"]
    first_p = strokes[0]["p"][0]
    form["entry"] = list(first_p)

    ex, ey = form["exit"]
    best = None
    best_d = 1e9
    for s in strokes:
        for pt in (s["p"][0], s["p"][-1]):
            d = math.hypot(pt[0] - ex, pt[1] - ey)
            if d < best_d:
                best_d = d
                best = pt
    form["exit"] = list(best)
    return form


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    seen = set()
    total_forms = 0
    total_glyphs = 0

    for fname, chars in GROUPS.items():
        data = {"style": "school-cursive-v1", "units": "x-height",
                "glyphs": {}}
        for ch in chars:
            forms = glyph_defs.GLYPHS.get(ch)
            if not forms:
                raise SystemExit(f"missing glyph definition for {ch!r}")
            data["glyphs"][ch] = [_normalize_form(dict(f)) for f in forms]
            seen.add(ch)
            total_glyphs += 1
            total_forms += len(forms)
        path = os.path.join(OUT_DIR, fname)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        print(f"wrote {os.path.relpath(path, ROOT)}  ({len(data['glyphs'])} glyphs)")

    # everything else (punctuation & symbols) goes into its own file
    punct = {}
    for ch, forms in glyph_defs.GLYPHS.items():
        if ch in seen or ch == " ":
            continue
        if isinstance(forms, dict):
            continue
        punct[ch] = [_normalize_form(dict(f)) for f in forms]
    data = {"style": "school-cursive-v1", "units": "x-height", "glyphs": punct}
    path = os.path.join(OUT_DIR, "punctuation.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"wrote {os.path.relpath(path, ROOT)}  ({len(punct)} glyphs)")
    total_glyphs += len(punct)
    total_forms += sum(len(v) for v in punct.values())

    print(f"total: {total_glyphs} glyphs, {total_forms} base forms")


if __name__ == "__main__":
    main()
