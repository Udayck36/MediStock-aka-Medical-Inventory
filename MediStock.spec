# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for the standalone Windows portable build of MediStock.

Builds dist/MediStock_Portable/ containing:
  - MediStock.exe  (windowed GUI, no console prompt)
  - _internal/     (bundled Python runtime, PyQt5, Qt plugins, SQLite, OpenCV, ZXing, ReportLab, Resend, Firebase REST deps, assets)

Security note:
  This spec NEVER bundles .env, data/, test files, API keys, passwords, or private service-account keys.
  Persistent user data is stored externally in %LOCALAPPDATA%\\MediStock\\.
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

PROJECT_ROOT = Path(SPECPATH).resolve()
ASSETS_DIR = PROJECT_ROOT / "assets"
ICON_PATH = ASSETS_DIR / "medistock.ico"

# Bundle read-only assets ONLY (never bundle .env or data/)
datas = [
    (str(ASSETS_DIR), "assets"),
]
datas += collect_data_files("certifi")
datas += collect_data_files("reportlab")
datas += collect_data_files("zxingcpp")
datas += collect_data_files("cv2", includes=["*.xml", "data/*"])

binaries = []
binaries += collect_dynamic_libs("cv2")
binaries += collect_dynamic_libs("zxingcpp")

# Python 3.15 ships python3t.dll under abi3t-compat/ for abi3t wheels (e.g. cryptography._rust).
_python3t_dll = Path(sys.base_prefix) / "abi3t-compat" / "python3t.dll"
if _python3t_dll.exists():
    binaries.append((str(_python3t_dll), "."))

hiddenimports = [
    # Lazy-imported barcode scanning stack
    "cv2",
    "zxingcpp",
    "numpy",
    # Lazy-imported email & OAuth stacks
    "resend",
    "google_auth_oauthlib",
    "google_auth_oauthlib.flow",
    "google.auth.exceptions",
    "google.auth.transport.requests",
    "oauthlib.oauth2.rfc6749.errors",
    # Stdlib modules used dynamically or by SMTP/TLS/Windows Credential Manager
    "sqlite3",
    "smtplib",
    "ssl",
    "email.message",
    "ctypes.wintypes",
    "winreg",
    "http.server",
    "socketserver",
]
hiddenimports += collect_submodules("resend")

# Safety guard: ensure no secret files ever enter datas
for src, _dest in list(datas):
    low = src.lower()
    if low.endswith(".env") or "\\data\\" in low or low.endswith("\\data"):
        raise RuntimeError(f"Refusing to bundle sensitive/user path: {src}")

a = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "_pytest",
        "tkinter",
        "IPython",
        "jupyter",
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
    name="MediStock",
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
    icon=str(ICON_PATH) if ICON_PATH.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MediStock_Portable",
)
