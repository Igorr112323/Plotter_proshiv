# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for InkFlow Studio (Windows 10/11 x64).

Produces:
  - dist/InkFlowStudio.exe             (single-file portable executable)
  - dist/InkFlowStudio/InkFlowStudio.exe + _internal/  (fast-start onedir build)

Run AFTER `npm run build` inside frontend/ (or via scripts/build_windows.ps1).
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

if "SPECPATH" in globals():
    ROOT = Path(SPECPATH)
elif "__file__" in globals():
    ROOT = Path(__file__).resolve().parent
else:
    ROOT = Path.cwd()

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend_dist"),
    # Includes strokepacks/*.npz + manifest.json, fonts/handwriting/* (OFL TTFs + licenses), fonts/print/*
    (str(ROOT / "backend" / "data"), "backend/data"),
    (str(ROOT / "samples"), "samples"),
]

hiddenimports = (
    collect_submodules("uvicorn")
    + [
        "webview.platforms.edgechromium",
        "webview.platforms.winforms",
        "webview.platforms.win32",
        "fitz",
        "pymupdf",
        "multipart",
        "python_multipart",
        "fontTools.ttLib.woff2",
        "brotli",
        "_brotli",
        "skimage.morphology._skeletonize_cy",
        "backend.app.services.pdf_trace.content",
        "backend.app.services.pdf_trace.raster",
        "backend.app.services.handwriting.continuous_word",
        "pypdf",
    ]
)

excludes = [
    # Keep base .exe lean: optional HTR/ONNX hooks are installed separately.
    "onnxruntime",
    "torch",
    "torchvision",
    "transformers",
    "matplotlib",
    "tkinter",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "gi",
    "webview.platforms.qt",
    "webview.platforms.gtk",
    "webview.platforms.cocoa",
    "webview.platforms.cef",
]

a = Analysis(
    [str(ROOT / "backend" / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

icon_path = str(ROOT / "packaging" / "icon.ico")

# 1) Single-file executable
exe_onefile = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="InkFlowStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_path,
)

# 2) Onedir build (faster cold start, no temp extraction on each launch)
exe_onedir = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="InkFlowStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_path,
)

coll = COLLECT(
    exe_onedir,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="InkFlowStudio",
)
