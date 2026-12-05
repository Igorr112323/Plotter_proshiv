"""Application paths, physical units and runtime configuration.

All document coordinates inside InkFlow Studio are stored in **millimetres (mm)**
with origin `(0, 0)` at the **top-left corner** of the sheet, X to the right,
Y downwards. Conversion to PDF points or plotter coordinates happens only at
I/O boundaries (PDF importer/exporter and plotter drivers).
"""

from __future__ import annotations

import os
import platform
import sys
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "InkFlow Studio"
APP_SLUG = "inkflow-studio"
MM_PER_PT = 25.4 / 72.0
PT_PER_MM = 72.0 / 25.4

REPO_ROOT = Path(__file__).resolve().parents[3]


def pt_to_mm(value_pt: float) -> float:
    """Convert PDF points (1/72 inch) to millimetres."""
    return round(value_pt * MM_PER_PT, 4)


def mm_to_pt(value_mm: float) -> float:
    """Convert millimetres to PDF points."""
    return value_mm * PT_PER_MM


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def get_bundle_dir() -> Path:
    """Read-only resource directory (PyInstaller ``_MEIPASS`` or repo root)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return REPO_ROOT


def get_frontend_dist() -> Path:
    """Locate built React frontend in dev checkout or frozen bundle."""
    env_override = os.environ.get("INKFLOW_FRONTEND_DIST")
    if env_override:
        return Path(env_override)
    if is_frozen():
        return get_bundle_dir() / "frontend_dist"
    return REPO_ROOT / "frontend" / "dist"


def get_samples_dir() -> Path:
    """Locate bundled/repository ``samples/`` directory with real PDF fixtures."""
    for candidate in (get_bundle_dir() / "samples", REPO_ROOT / "samples"):
        if candidate.is_dir():
            return candidate
    return get_bundle_dir() / "samples"


def get_glyphs_dir() -> Path:
    """Locate bundled/repository ``backend/data/glyphs`` monoline glyph sets."""
    candidates = (
        get_bundle_dir() / "backend" / "data" / "glyphs",
        REPO_ROOT / "backend" / "data" / "glyphs",
    )
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return get_bundle_dir() / "backend" / "data" / "glyphs"


def get_default_data_dir() -> Path:
    """OS-specific writable user data directory."""
    env_override = os.environ.get("INKFLOW_DATA_DIR")
    if env_override:
        return Path(env_override)
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / APP_NAME
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / APP_NAME
    xdg_data = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
    return xdg_data / APP_SLUG


class Settings(BaseSettings):
    """Process-level runtime settings (overridable via ``INKFLOW_*`` env vars)."""

    model_config = SettingsConfigDict(env_prefix="INKFLOW_", extra="ignore")

    app_name: str = APP_NAME
    debug: bool = False
    host: str = "127.0.0.1"
    port: int = 0  # 0 -> pick a random free port
    data_dir: Path = get_default_data_dir()
    max_upload_mb: int = 120
    preview_dpi: int = 110

    def ensure_directories(self) -> None:
        for sub in ("projects", "session", "cache", "backups", "logs"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings


_WINDOWS_FORBIDDEN = set('<>:"/\\|?*')


def safe_disk_name(name: str, fallback: str = "file", max_length: int = 80) -> str:
    """Sanitise a user-supplied filename for Windows/macOS/Linux disk usage."""
    base = name.replace("\\", "/").split("/")[-1]
    cleaned = "".join("_" if ord(ch) < 32 or ch in _WINDOWS_FORBIDDEN else ch for ch in base).strip(" .")
    return (cleaned or fallback)[:max_length]


def content_disposition(filename: str) -> str:
    """RFC 6266 / RFC 5987 Content-Disposition supporting Cyrillic filenames."""
    from urllib.parse import quote

    safe = safe_disk_name(filename, "download")
    ascii_fallback = safe.encode("ascii", "ignore").decode("ascii").strip(" .") or "inkflow-download"
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(safe, safe='')}"


def runtime_summary() -> dict[str, str]:
    return {
        "platform": platform.system(),
        "platform_release": platform.release(),
        "python": platform.python_version(),
        "frozen": str(is_frozen()),
    }
