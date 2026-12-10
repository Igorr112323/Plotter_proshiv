# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for InkFlowStudio-Preview.exe (minimal offline preview)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(SPECPATH).resolve()

datas: list[tuple[str, str]] = [
    (str(ROOT / "frontend" / "dist-preview"), "frontend/dist-preview"),
]

strokepacks_dir = ROOT / "backend" / "app" / "services" / "handwriting" / "strokepacks"
if strokepacks_dir.is_dir():
    datas.append((str(strokepacks_dir), "backend/app/services/handwriting/strokepacks"))

a = Analysis(
    [str(ROOT / "backend" / "preview_main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.lifespan.on",
        "webview",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["serial", "pyserial"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="InkFlowStudio-Preview",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
