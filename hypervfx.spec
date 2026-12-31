# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: one standalone exe, wrappers embedded as data."""
from pathlib import Path

block_cipher = None
root = Path(SPECPATH)

datas = []
assets = root / "hypervfx" / "assets"
if assets.is_dir():
    for item in assets.rglob("*"):
        if item.is_file():
            target = Path("hypervfx") / "assets" / item.relative_to(assets).parent
            datas.append((str(item), str(target)))

a = Analysis(
    ["main.py"],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQuick",
        "PySide6.QtQml", "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtCharts",
        "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtSql", "PySide6.QtTest",
        "tkinter", "unittest", "pydoc", "pytest", "numpy", "pandas",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="HYPER-VFX-ENGINE",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(root / "hypervfx" / "assets" / "icon.ico") if (root / "hypervfx" / "assets" / "icon.ico").exists() else None,
)
