# -*- mode: python ; coding: utf-8 -*-
# Опис збірки PyInstaller.  Запуск з кореня проєкту:
#     pyinstaller --noconfirm build/cs2tracker.spec
# Результат: dist/CS2SkinTracker/CS2SkinTracker.exe (+ бібліотеки поруч)
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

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
    icon=os.path.join(ROOT, "assets", "app.ico"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="CS2SkinTracker")
