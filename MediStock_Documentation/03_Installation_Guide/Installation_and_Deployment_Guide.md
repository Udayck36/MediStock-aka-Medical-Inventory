# MediStock — Installation and Deployment Guide

**Application:** MediStock — Medical Inventory Management System  
**Version:** 1.0.0  
**Document Date:** 20 December 2026  
**Audience:** Store Owners, IT Support Staff, Deployment Administrators

---

## 1. Standalone Distribution Overview

MediStock is distributed as a **completely standalone Windows application**. End users **do not** need to install:
- Python
- SQLite
- `pip` or any Python packages
- OpenCV, ZXing, ReportLab, PyQt5, or Firebase SDKs
- Visual C++ Redistributable (required `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `MSVCP140.dll`, `MSVCP140_1.dll`, and NumPy's `msvcp140-*.dll` are bundled inside `_internal\`)

Only standard Windows OS system libraries are used externally (`imagehlp.dll`, `PROPSYS.dll`, and Windows API-set DLLs).

Two deployment formats are available:

| Format | Location | Size | Best For |
|---|---|---|---|
| **Windows Installer** | `installer_output\MediStock_Setup.exe` | **85.83 MB** (`89,998,574` bytes) | Recommended for all medical store owners (wizard, shortcuts, uninstaller). |
| **Portable Folder** | `dist\MediStock_Portable\` | **290.44 MB** (`272` files) | IT testing or running without installing shortcuts. Keep `MediStock.exe` and `_internal\` together. |

---

## 2. System Requirements & Supported Windows Environment

| Requirement | Minimum / Supported |
|---|---|
| **Operating System** | Windows 10 / Windows 11, **64-bit** (`x64compatible`) |
| **CPU / Architecture** | 64-bit x86_64 processor |
| **Disk Space (Install)** | At least **295 MB** free (Inno Setup reports `294.7 MB` required) + space for SQLite backups/data |
| **RAM** | 4 GB recommended (2 GB minimum typical for desktop PyQt5 + OpenCV) |
| **Admin Privileges** | **Not required** for default per-user install (`PrivilegesRequired=lowest`) |
| **Internet Connection** | **Optional** — required only for Firebase Auth, Firestore sync, Google OAuth, and email/SMS alerts |
| **Hardware (Optional)** | USB keyboard-wedge barcode scanner or standard webcam (DirectShow) for barcode scanning |

> **32-bit Windows** and **macOS/Linux** installers are not built or packaged in this release.

---

## 3. Installing via `MediStock_Setup.exe`

![MediStock Installation Wizard — Welcome Page](../Assets/Screenshots/16_installation_wizard.png)

1. Double-click **`MediStock_Setup.exe`**.
   - *SmartScreen notice:* Because the executable is currently unsigned (`codesign_identity=None`), Windows Defender SmartScreen may warn about an unknown publisher. Verify the file came from your trusted source before choosing **More info → Run anyway**.
2. **Welcome Page:** Displays *"Welcome to MediStock Setup"*, confirms no Python/SQLite installation is needed, and reminds you data is saved separately at `%LOCALAPPDATA%\MediStock\`. Click **Next**.
3. **Select Destination Location:**
   - Default per-user installation directory: **`%LOCALAPPDATA%\Programs\MediStock\`** (e.g., `C:\Users\<User>\AppData\Local\Programs\MediStock\`).
   - Click **Browse...** to pick another directory.
   - **Data safety guard:** Setup's `[Code]` check blocks selecting `%LOCALAPPDATA%\MediStock` or any subfolder inside it so application binaries never mix with store databases.
4. **Select Additional Tasks:** Choose either or both shortcuts (both checked by default):
   - **Create a Desktop shortcut** (`<Desktop>\MediStock.lnk`)
   - **Create a Start Menu shortcut** (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\MediStock.lnk`)
5. **Ready to Install → Install:** Copies `MediStock.exe`, `_internal\`, and `README_PORTABLE.txt` (~290.44 MB uncompressed), creates shortcuts, and writes the uninstaller entry (`HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{8C4F2B6A-3E19-4D5A-9C7E-2A8B6F1D4E90}_is1`).
6. **Completion Screen:** Displays *"MediStock has been successfully installed."* with an optional **Launch MediStock** checkbox. Click **Finish**.

### Silent / IT Deployment Flags
Inno Setup supports standard unattended flags for administrators:
```powershell
# Per-user silent install with custom folder and both shortcuts
.\MediStock_Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="C:\Apps\MediStock" /TASKS="desktopicon,startmenuicon"

# System-wide install (requires elevated Administrator terminal)
.\MediStock_Setup.exe /ALLUSERS
```

---

## 4. Portable Folder Deployment (`MediStock_Portable`)

1. Copy or extract the **entire** `MediStock_Portable\` folder to a writable or read-only local directory (e.g., `Desktop\MediStock_Portable` or `C:\MediStock_Portable`).
2. **Do not** separate, rename, or delete the `_internal\` folder sitting next to `MediStock.exe`.
3. Double-click **`MediStock.exe`**. User data is still saved outside the folder in `%LOCALAPPDATA%\MediStock\`.

---

## 5. Installed Files & Shortcuts

| Item | Default Location |
|---|---|
| **Main Executable** | `%LOCALAPPDATA%\Programs\MediStock\MediStock.exe` |
| **Bundled Runtime & Assets** | `%LOCALAPPDATA%\Programs\MediStock\_internal\` |
| **End-User Readme** | `%LOCALAPPDATA%\Programs\MediStock\README_PORTABLE.txt` |
| **Uninstaller** | `%LOCALAPPDATA%\Programs\MediStock\unins000.exe` |
| **Desktop Shortcut** | `<Desktop>\MediStock.lnk` (OneDrive Desktop if redirected) |
| **Start Menu Shortcut** | `%APPDATA%\Microsoft\Windows\Start Menu\Programs\MediStock.lnk` |
| **Uninstall Registry Key** | `HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{8C4F2B6A-3E19-4D5A-9C7E-2A8B6F1D4E90}_is1` |

---

## 6. Local Persistent Data Storage

All writable user data is stored strictly **outside** the application folder under **`%LOCALAPPDATA%\MediStock\`** (`C:\Users\<User>\AppData\Local\MediStock\`):

```text
%LOCALAPPDATA%\MediStock\
├── guest\
│   ├── guest.db                        # Guest Mode SQLite database (auto-created)
│   └── desktop_notifications.json      # Guest desktop alert history & dedup state
├── accounts\
│   └── {sanitized_uid}\
│       ├── account.db                  # Isolated authenticated user SQLite DB
│       ├── desktop_notifications.json  # Per-user desktop alert state
│       ├── email_notifications.json    # Per-user email alert state & history
│       └── email_config.json           # Non-secret provider config (no password)
├── backups\
│   ├── guest\                          # Guest .db backups + .sha256 checksums
│   └── accounts\{sanitized_uid}\       # Per-account .db backups + .sha256
├── metadata\
│   └── account_registry.db             # Registered accounts (max 5) & last active profile
├── logs\
│   └── medistock_error.log             # Redacted crash tracebacks (created on error)
├── settings.json                       # Non-secret appearance & threshold settings
└── .env                                # Optional user-supplied file for Resend / Google OAuth
```

---

## 7. Optional External `.env` Configuration (Resend & Google OAuth)

Secrets are **never** packaged inside `MediStock_Setup.exe` or `MediStock_Portable`.
- **Gmail SMTP** needs **no `.env` file** — configure directly in **Settings → Email & SMS Alerts** (App Password stored in Windows Credential Manager).
- **Resend API** or **Google OAuth** require creating a plain text `.env` file in `%LOCALAPPDATA%\MediStock\.env` (or next to `MediStock.exe`) containing only the keys you use:
  ```dotenv
  GOOGLE_CLIENT_ID=<your-google-oauth-client-id>
  GOOGLE_CLIENT_SECRET=<your-google-oauth-client-secret>
  RESEND_API_KEY=<your-resend-api-key>
  RESEND_FROM_EMAIL=onboarding@resend.dev
  ```

---

## 8. Updating MediStock (Upgrade Procedure)

1. Recommended best practice: inside MediStock, open **Settings → Backups & Audit → Create Backup Now** before upgrading.
2. Close MediStock (if running, the installer's `CloseApplications=yes` will also prompt/close it cleanly).
3. Run the newer **`MediStock_Setup.exe`**.
4. Because `AppId` (`{8C4F2B6A-3E19-4D5A-9C7E-2A8B6F1D4E90}`) is fixed and `UsePreviousAppDir=yes`, Setup automatically targets your existing installation directory, replaces application binaries, and **leaves `%LOCALAPPDATA%\MediStock\` completely untouched**.
5. Launch MediStock; your medicines, batches, sales, accounts, and settings load automatically.

---

## 9. Uninstallation & User Data Preservation

1. Uninstall via **Windows Settings → Apps → Installed apps → MediStock → Uninstall**, or run `<install_dir>\unins000.exe`.
2. **Removed:** `MediStock.exe`, `_internal\`, `README_PORTABLE.txt`, `unins000.exe`, Desktop shortcut, Start Menu shortcut, and the Uninstall registry entry.
3. **Preserved:** `%LOCALAPPDATA%\MediStock\` (all databases, backups, settings, notification histories, logs, and optional `.env`) is **never** deleted by the uninstaller.
4. *Manual complete data wipe (only if permanently decommissioning):* Back up anything needed, then manually delete `%LOCALAPPDATA%\MediStock\` and remove any `MediStock/*` entries inside Windows Credential Manager.

---

## 10. Troubleshooting Deployment Issues

| Issue | Likely Cause | Resolution |
|---|---|---|
| **"Windows protected your PC" SmartScreen popup** | Unsigned installer (`codesign_identity=None`) | Confirm file provenance, click **More info → Run anyway**. |
| **"Please choose a different installation folder"** | User picked `%LOCALAPPDATA%\MediStock` | Keep default `%LOCALAPPDATA%\Programs\MediStock` (or another separate folder). |
| **App fails to start after moving portable folder** | `_internal\` folder separated from `MediStock.exe` | Keep `MediStock.exe` and `_internal\` together in the same directory. |
| **Unexpected crash on launch** | Corrupted DLL, blocked write permission, or antivirus quarantine | Check `%LOCALAPPDATA%\MediStock\logs\medistock_error.log`; verify antivirus did not quarantine `_internal\` files. |
| **Windows notifications do not appear** | Do Not Disturb / Focus Assist enabled | Turn off Do Not Disturb in Windows Settings and confirm notifications are enabled in MediStock Settings. |
| **Google OAuth / Resend says unconfigured** | Optional external `.env` missing | Place `.env` in `%LOCALAPPDATA%\MediStock\` or use Email/Password login and Gmail SMTP instead. |
| **Inno Setup license notice** | Built with Inno Setup 7.1.1 (`Non-commercial use only` banner) | Check Inno Setup 7 licensing terms before commercial redistribution. |
| **Rebuilding from source** | Developer build scripts | Run `.\build_portable.ps1` then `.\build_installer.ps1` (requires Python 3.15.3 + Inno Setup). |
