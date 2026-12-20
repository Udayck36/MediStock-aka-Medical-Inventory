# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for the standalone Windows portable build of MediStock.

Builds dist/MediStock_Portable/ containing:
  - MediStock.exe  (windowed GUI, no console prompt)
  - _internal/     (bundled Python runtime, PyQt5, Qt plugins, SQLite, OpenCV, ZXing, ReportLab, Resend, Firebase REST deps, assets)

Security note:
  This spec NEVER bundles .env, data/, test files, API keys, passwords, or private service-account keys.
  Persistent user data is stored externally in %LOCALAPPDATA%\\MediStock\\.
"""

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

PROJECT_ROOT = Path(SPECPATH).resolve()
ASSETS_DIR = PROJECT_ROOT / "assets"
ICON_PATH = ASSETS_DIR / "medistock.ico"

# Read APP_VERSION directly from config/constants.py so EXE metadata always stays in sync.
_const_text = (PROJECT_ROOT / "config" / "constants.py").read_text(encoding="utf-8")
_ver_match = re.search(r'^\s*APP_VERSION\s*=\s*"([^"]+)"', _const_text, re.MULTILINE)
APP_VERSION = _ver_match.group(1) if _ver_match else "1.0.0"
_ver_parts = [int(p) for p in APP_VERSION.split(".") if p.isdigit()]
while len(_ver_parts) < 4:
    _ver_parts.append(0)
_ver_tuple = tuple(_ver_parts[:4])

_version_info = VSVersionInfo(
    ffi=FixedFileInfo(
        filevers=_ver_tuple,
        prodvers=_ver_tuple,
        mask=0x3F,
        flags=0x0,
        OS=0x40004,
        fileType=0x1,
        subtype=0x0,
        date=(0, 0),
    ),
    kids=[
        StringFileInfo([
            StringTable("040904B0", [
                StringStruct("CompanyName", "MediStock Team"),
                StringStruct("FileDescription", "MediStock - Medical Inventory Management"),
                StringStruct("FileVersion", ".".join(str(x) for x in _ver_tuple)),
                StringStruct("InternalName", "MediStock"),
                StringStruct("OriginalFilename", "MediStock.exe"),
                StringStruct("ProductName", "MediStock"),
                StringStruct("ProductVersion", APP_VERSION),
            ])
        ]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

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
    version=_version_info,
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
