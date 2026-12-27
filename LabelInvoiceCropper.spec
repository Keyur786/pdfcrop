# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for building a portable single-file Windows 7+ executable.
Run on Windows with Python 3.8.10:
    python -m PyInstaller --clean --noconfirm LabelInvoiceCropper.spec
"""

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[
        "fitz",
        "pymupdf",
        "pdf_engine",
        "image_generator",
        "meesho_tab",
        "app_gui",
        "PyQt5.QtCore",
        "PyQt5.QtGui",
        "PyQt5.QtWidgets",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "matplotlib",
        "numpy",
        "pandas",
        "scipy",
        "PIL",
        "pytest",
        "tkinter",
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
    a.zipfiles,
    a.datas,
    [],
    name="LabelInvoiceCropper",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # Keep UPX disabled to reduce false antivirus flags on Windows 7
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # Pure GUI app (no black cmd window)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
