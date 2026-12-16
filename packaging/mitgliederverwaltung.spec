# PyInstaller-Bauanleitung für das eigenständige Windows-Programm.
# Aufruf aus dem Projektordner:  pyinstaller packaging/mitgliederverwaltung.spec
# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent

RES = ROOT / "src" / "waldbad" / "resources"
datas = [(str(f), "waldbad/resources") for f in RES.iterdir() if f.is_file() and f.suffix != ".pyc"]
datas += collect_data_files("reportlab")

# Nicht benötigte Qt-Teile weglassen, damit die Datei kleiner wird.
excludes = [
    "tkinter",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtQuick", "PySide6.QtQml",
    "PySide6.QtQuick3D", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtBluetooth",
    "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors", "PySide6.QtSerialPort",
    "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtSpatialAudio",
]

a = Analysis(
    [str(ROOT / "packaging" / "start.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=["pyodbc", "waldbad.resources"],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = ROOT / "src" / "waldbad" / "resources" / "icon.ico"

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Mitgliederverwaltung",
    console=False,
    upx=False,
    icon=str(icon) if icon.exists() else None,
    version=str(ROOT / "packaging" / "version_info.txt"),
)
