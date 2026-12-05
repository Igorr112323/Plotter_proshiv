"""Bundled Unicode fonts (Cyrillic-capable) for PDF generation and export."""

from __future__ import annotations

from pathlib import Path

from backend.app.core.config import get_bundle_dir


def get_fonts_dir() -> Path:
    candidates = [
        get_bundle_dir() / "backend" / "data" / "fonts",
        get_bundle_dir() / "data" / "fonts",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


def get_serif_font(bold: bool = False, italic: bool = False) -> Path:
    """Return path to bundled Tinos (Times New Roman metric-compatible, OFL/Apache)."""
    fonts_dir = get_fonts_dir()
    name = "Tinos-Regular.ttf"
    if bold and (fonts_dir / "Tinos-Bold.ttf").exists():
        name = "Tinos-Bold.ttf"
    elif italic and (fonts_dir / "Tinos-Italic.ttf").exists():
        name = "Tinos-Italic.ttf"
    path = fonts_dir / name
    if path.exists():
        return path
    # Linux dev fallback
    fallback = Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")
    if fallback.exists():
        return fallback
    raise FileNotFoundError(f"Bundled Cyrillic font not found: {path}")
