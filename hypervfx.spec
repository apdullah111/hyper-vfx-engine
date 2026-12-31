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

# Files PyInstaller pulls in that this app never loads. opengl32sw alone is ~20 MB
# of software OpenGL that a widgets-only interface never touches.
DROP_BINARIES = {
    "opengl32sw.dll", "d3dcompiler_47.dll", "qt6network.dll", "qt6qml.dll",
    "qt6quick.dll", "qt6quickwidgets.dll", "qt6quickcontrols2.dll", "qt6svg.dll",
    "qt6opengl.dll", "qt6openglwidgets.dll", "qt6pdf.dll", "qt6multimedia.dll",
    "qt6sql.dll", "qt6test.dll", "qt6virtualkeyboard.dll", "qt6designer.dll",
    "qt6dbus.dll", "qt6concurrent.dll", "qt6printsupport.dll", "qt6positioning.dll",
    "qt6websockets.dll", "qt6texttospeech.dll",
}
KEEP_IMAGEFORMATS = {"qjpeg.dll", "qwebp.dll", "qico.dll", "qgif.dll"}
KEEP_PLATFORMS = {"qwindows.dll", "qoffscreen.dll", "qminimal.dll"}
KEEP_STYLES = {"qmodernwindowsstyle.dll", "qwindowsvistastyle.dll"}


def keep_binary(dest: str, src: str) -> bool:
    normalised = dest.replace("\\", "/").lower()
    name = normalised.rsplit("/", 1)[-1]
    if name in DROP_BINARIES:
        return False
    if "/translations/" in normalised:
        return False
    if "/plugins/" in normalised:
        rest = normalised.split("/plugins/", 1)[1]
        if rest.startswith("platforms/"):
            return name in KEEP_PLATFORMS
        if rest.startswith("imageformats/"):
            return name in KEEP_IMAGEFORMATS
        if rest.startswith("styles/"):
            return name in KEEP_STYLES
        if rest.startswith(("iconengines/", "platformthemes/", "platforminputcontexts/",
                            "generic/", "networkinformation/", "tls/", "imageformats/")):
            return False
        return True
    return True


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
a.binaries = [item for item in a.binaries if keep_binary(item[0], item[1])]
a.datas = [item for item in a.datas
           if "/translations/" not in item[0].replace("\\", "/").lower()
           and not item[0].lower().endswith(".qm")]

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
