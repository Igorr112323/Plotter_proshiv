"""Regenerate backend/data/glyphs/*.json from the shared parametric propisi primitives.

Usage: python scripts/build_glyph_library.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.services.handwriting.glyphs import export_base_sets  # noqa: E402


def main() -> int:
    out = ROOT / "backend" / "data" / "glyphs"
    paths = export_base_sets(out)
    for p in paths:
        print(f"wrote {p.relative_to(ROOT)} ({p.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
