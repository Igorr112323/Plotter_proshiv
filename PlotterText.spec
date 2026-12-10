# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for PlotterText (Windows onefile EXE)."""
import os

block_cipher = None
root = os.path.abspath(SPECPATH)

a = Analysis(
    [os.path.join(root, "launcher.py")],
    pathex=[root],
    binaries=[],
    datas=[
        (os.path.join(root, "handwriter", "assets"), "handwriter/assets"),
    ],
    hiddenimports=[
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
        "docx",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore",
        "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtMultimedia",
        "PySide6.QtNetwork", "PySide6.QtSql", "PySide6.QtTest",
        "tkinter", "matplotlib", "numpy", "PIL",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PlotterText",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,          # GUI application, no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(root, "handwriter", "assets", "icon.ico"),
)
