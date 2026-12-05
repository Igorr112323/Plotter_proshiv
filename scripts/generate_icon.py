"""Regenerate packaging/icon.{png,ico} and frontend touch icon from packaging/icon.svg.

Uses PyMuPDF (already a runtime dependency) for anti-aliased SVG rasterisation
combined with an Apple-blue vertical gradient.
"""

from __future__ import annotations

from pathlib import Path

import fitz
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    svg_path = ROOT / "packaging" / "icon.svg"
    svg = svg_path.read_text(encoding="utf-8").replace('fill="url(#bg)"', 'fill="none"')
    doc = fitz.open(stream=svg.encode("utf-8"), filetype="svg")
    pix = doc[0].get_pixmap(matrix=fitz.Matrix(8, 8), alpha=True)
    strokes = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
    size = pix.width

    rect_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">'
        '<rect x="4" y="4" width="120" height="120" rx="28" fill="#FFFFFF"/></svg>'
    )
    rdoc = fitz.open(stream=rect_svg.encode("utf-8"), filetype="svg")
    rpix = rdoc[0].get_pixmap(matrix=fitz.Matrix(8, 8), alpha=True)
    mask = Image.frombytes("RGBA", (rpix.width, rpix.height), rpix.samples).getchannel("A")

    t = np.linspace(0, 1, size)[:, None, None]
    top = np.array([26, 140, 255])[None, None, :]
    bot = np.array([0, 98, 224])[None, None, :]
    grad_rgb = np.broadcast_to((top * (1 - t) + bot * t).astype(np.uint8), (size, size, 3)).copy()
    icon = Image.fromarray(np.dstack([grad_rgb, np.array(mask)]), "RGBA")
    icon.alpha_composite(strokes)

    public_dir = ROOT / "frontend" / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    (public_dir / "icon.svg").write_text(svg_path.read_text(encoding="utf-8"), encoding="utf-8")
    icon.save(ROOT / "packaging" / "icon.png")
    icon.save(
        ROOT / "packaging" / "icon.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    icon.resize((180, 180), Image.LANCZOS).save(public_dir / "apple-touch-icon.png")
    print("Icons regenerated in packaging/ and frontend/public/")


if __name__ == "__main__":
    main()
