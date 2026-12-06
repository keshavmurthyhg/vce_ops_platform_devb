# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller spec for the Excel Merge desktop build.
# Build with (from project root, inside the venv):
#     pyinstaller excel_merge/excel_merge_desktop.spec --noconfirm
#
# Output: dist/ExcelMerge/ExcelMerge.exe (onedir — one folder, not a single
# self-extracting exe; starts faster and is less likely to be flagged by
# corporate antivirus/EDR than --onefile).

import os

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(SPEC), ".."))

datas = [
    (os.path.join(PROJECT_ROOT, "excel_merge", "templates"), "excel_merge/templates"),
    (os.path.join(PROJECT_ROOT, "excel_merge", "statics"), "excel_merge/statics"),
    (os.path.join(PROJECT_ROOT, "common", "templates"), "common/templates"),
    (os.path.join(PROJECT_ROOT, "common", "static"), "common/static"),
]

a = Analysis(
    [os.path.join(PROJECT_ROOT, "excel_merge", "app_desktop.py")],
    pathex=[PROJECT_ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "webview.platforms.edgechromium",
        "clr_loader",
        "pythonnet",
        # pandas picks these Excel engines by string name at runtime
        # (engine="openpyxl"), so static analysis won't see the import.
        "openpyxl",
        "openpyxl.cell._writer",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Only flask/pandas/openpyxl are needed at runtime for this module —
        # exclude the rest of the platform's (much heavier) dependency list
        # so PyInstaller doesn't pull it in via transitive imports.
        "streamlit", "selenium", "webdriver_manager", "pytesseract",
        "pdf2image", "reportlab", "pptx", "docx", "fitz", "pyzipper",
        "nltk", "bs4", "win32com", "pythoncom",
        # pandas optional deps this module never exercises (pulled in by
        # pandas's own PyInstaller hook otherwise) — cuts ~160MB off the
        # bundle (pyarrow 80M, scipy 67M, PIL 11M, cryptography/lxml ~16M).
        "pyarrow", "scipy", "PIL", "cryptography", "lxml", "matplotlib",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ExcelMerge",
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
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ExcelMerge",
)
