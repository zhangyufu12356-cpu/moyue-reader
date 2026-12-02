# -*- mode: python ; coding: utf-8 -*-

import os

from PyInstaller.utils.hooks import collect_data_files

rapidocr_datas = collect_data_files("rapidocr", includes=["**/*.onnx", "**/*.yaml", "**/*.txt"])

a = Analysis(
    ["run_moyue.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("assets", "assets"),
        ("samples", "samples"),
        *rapidocr_datas,
    ],
    hiddenimports=[
        "PySide6.QtSvg",
        "PySide6.QtTest",
        "pymupdf",
        "rapidocr",
        "onnxruntime",
        "cv2",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtQml",
        "PySide6.QtQuick",
    ],
    noarchive=False,
    optimize=0,
)

# OCR only performs still-image preprocessing; the FFmpeg video backend is not needed.
a.binaries = [
    item for item in a.binaries
    if not os.path.basename(item[0]).lower().startswith("opencv_videoio_ffmpeg")
]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MoYueReader",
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
    icon="assets/app.ico",
    version="version_info.txt",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MoYueReader",
)
