# -*- mode: python ; coding: utf-8 -*-
# Опис збірки PyInstaller (Windows і macOS).  Запуск з кореня проєкту:
#     pyinstaller --noconfirm --workpath work --distpath dist build/cs2tracker.spec
# Windows: dist/CS2SkinTracker/CS2SkinTracker.exe (+ бібліотеки поруч)
# macOS:   dist/CS2 Skin Tracker.app
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
IS_MAC = sys.platform == "darwin"
with open(os.path.join(ROOT, "main.py"), encoding="utf-8") as f:
    VERSION = re.search(r'^APP_VERSION = "(.+)"', f.read(), re.M).group(1)
ICON = os.path.join(ROOT, "assets", "app.png" if IS_MAC else "app.ico")

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "assets", "app.ico"), "assets")],
    hiddenimports=["PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineCore"],
    excludes=["tkinter", "matplotlib", "numpy.tests", "PIL", "PySide6.Qt3DCore",
              "PySide6.QtQuick3D", "PySide6.QtMultimedia", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtBluetooth", "PySide6.QtSql"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CS2SkinTracker",
    console=False,                       # без чорного вікна консолі
    icon=ICON,
    upx=False,
    argv_emulation=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="CS2SkinTracker")

if IS_MAC:
    app = BUNDLE(
        coll,
        name="CS2 Skin Tracker.app",
        icon=ICON,
        bundle_identifier="ua.dezo.cs2skintracker",
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": "CS2 Skin Tracker",
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
