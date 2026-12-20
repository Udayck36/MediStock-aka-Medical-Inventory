# MediStock — Testing Documentation

**Application:** MediStock — Medical Inventory Management System  
**Version:** 1.0.0  
**Document Date:** 20 December 2026  
**Test Policy:** Every result below reflects **actually executed** commands and live tests in this environment. Untested items are explicitly marked **Pending / Not Verified**.

---

## 1. Testing Environment

| Attribute | Value |
|---|---|
| **OS** | Windows 11 (64-bit, build `29716`) |
| **Python Interpreter** | Python `3.15.3` (`C:\Python315\python.exe`) |
| **Test Framework** | `pytest 9.2.0` (`pluggy 1.7.0`), `QT_QPA_PLATFORM=offscreen` |
| **Packaged Artifact Tested** | `dist\MediStock_Portable\MediStock.exe` (`290.44 MB`, PyInstaller `6.22.3`) |
| **Installer Tested** | `installer_output\MediStock_Setup.exe` (`85.83 MB`, Inno Setup `7.1.1`) |
| **Isolation Strategy** | Temporary `LOCALAPPDATA` directory + `PATH=C:\Windows\System32;C:\Windows` + SHA-256 snapshot of real `%LOCALAPPDATA%\MediStock\` |
| **Windows Sandbox / Clean VM** | **NOT available** on this host (`WindowsSandbox` command absent) |

---

## 2. Automated Test Suite Results (`pytest`)

Fresh verification run on **20 December 2026** (`python -m pytest -v --tb=short` with `QT_QPA_PLATFORM=offscreen`):

- **Result:** **114 passed, 0 failed, 0 skipped in 41.75s**
- **Note on count:** 13 test files contain **112 `def test_*` functions**; parametrized Firebase Auth error cases expand to **114 collected pytest items**.

| Test File | Functions | Scope / Category | Status |
|---|---|---|---|
| `tests/test_advanced_features.py` | 9 | Reports (TXT/CSV/PDF), barcode quick-scan, ML forecast, financial analytics, Auto-PO, branch sync, mobile bridge, OAuth/command palette, email/SMS, sub-tabs | **PASS** |
| `tests/test_architecture_overhaul.py` | 11 | Integer paise, UUID FK rollback, Guest isolation, 5-account limit, Guest migration A/B, outbox sync/conflicts, backup/restore/remove, mobile bridge rate limit, Firestore rules check, legacy migration | **PASS** |
| `tests/test_core_workflows.py` | 8 | Firebase config, medicine/batch creation, stock reporting, sale deduction, MainWindow pages, dark button contrast, Dashboard live data, Inventory filters | **PASS** |
| `tests/test_desktop_notifications.py` | 13 | Guest 5 alert types, offline without Firebase, per-user isolation, dedup, near→expired transition, disabled toggle, burst grouping, retry, alert repo, listener lifecycle, corrupt JSON recovery, Qt fallback | **PASS** |
| `tests/test_dual_channel_notifications.py` | 7 | Independent desktop + email trigger, isolated failure/dedup, independent toggles, guest desktop-only, Windows tray stagger queue, Settings toggle persistence | **PASS** |
| `tests/test_email_notifications.py` | 9 | All 5 email alert types, guest blocked, restart dedup, async non-blocking, idempotency keys, Resend SDK + redaction, error mapping, isolation, HTML escaping | **PASS** |
| `tests/test_email_providers.py` | 7 | Credential Manager Gmail App Password, no plaintext `smtp_password` in `settings.json`, STARTTLS multipart, 5 alerts, provider switching, async failure, dynamic Settings UI + SMS preserved | **PASS** |
| `tests/test_firebase_auth.py` | 8 (10 items) | Registration validation, error mapping (3 parametrized codes), network error redaction, Google OAuth exchange & cancel, token refresh & logout, online session gate | **PASS** |
| `tests/test_mode_switching_ui.py` | 8 | Startup offline default, unauth toggle prompts login, Google login, offline preserves session, refresh online, failed refresh stays offline, registration dialog, account switch & logout | **PASS** |
| `tests/test_multi_batch_and_ui_fixes.py` | 9 | 4 batches (1 expiring), multiple expiring, 1 expired + healthy, all healthy, qty=0/update/remove/restock, isolation, sales/restock, 6-category Stock Health donut, UI bug fixes | **PASS** |
| `tests/test_sidebar_themes_ui.py` | 5 | Sidebar adapts to all themes/accents/densities, guest vs auth sync controls, toast QSS validity, toggle button height, remove customer unpaid credit guard | **PASS** |
| `tests/test_ui_interactions.py` | 7 | Cursor glow & ripple, smooth page transitions, chart hover/paint, toast/iOS toggle/themes, CSV & PDF export, sales cart reconciliation, inventory card layout | **PASS** |
| `tests/test_upgrade_features.py` | 11 | Multi-format barcode + bbox, OpenCV fallback, continuous camera no timeout & release, unavailable camera, preview mapping, auto/manual sync, idempotent stock delta, PO sync enqueue, guest zero-Firebase, ExitManager matrix, sidebar exit | **PASS** |

*Note:* External HTTP/Firebase/Resend/SMTP calls are mocked inside automated tests; no real emails or cloud writes are sent during `pytest`.

---

## 3. Standalone Portable Build Validation

| Test Case | Expected Result | Actual Result | Status |
|---|---|---|---|
| **Build security scan** (`build_portable.ps1`) | No `.env`, DBs, `settings.json`, or private keys inside `dist\MediStock_Portable\` | Passed (`290.44 MB`, `272` files; only public `certifi\cacert.pem` `.pem` file present) | **PASS** |
| **PE DLL dependency audit** | No missing Python/third-party DLLs | Caught missing `python3t.dll` (`cryptography._rust`); fixed in `MediStock.spec` & rebuilt. Remaining external DLLs are OS system DLLs only (`imagehlp.dll`, `PROPSYS.dll`) | **PASS** |
| **Isolated startup test** (stripped `PATH`, temp `LOCALAPPDATA`) | Opens `MainWindow`, loads only `_internal\` + OS DLLs, initializes SQLite, zero error log | `Responding=True`, `119` loaded modules, `0` dev Python modules, `guest.db` (23 tables incl. `sqlite_sequence`, `integrity=ok`), `account_registry.db` (2 tables, `integrity=ok`), no `medistock_error.log` | **PASS** |

---

## 4. End-to-End Installer, Live GUI & Uninstallation Test Cases

All 11 cases executed live against `installer_output\MediStock_Setup.exe` (`85.83 MB`) on **20 December 2026** using UI Automation + real mouse/keyboard input + isolated `LOCALAPPDATA`:

| # | Test Case | Expected Result | Actual Result | Status |
|---|---|---|---|---|
| 1–2 | Run `MediStock_Setup.exe` & walk wizard GUI | Welcome → Dir → Shortcuts → Ready → Progress → Completion with Launch option | Verified live: `"Welcome to MediStock Setup"`, default `%LOCALAPPDATA%\Programs\MediStock`, Desktop & Start Menu checkboxes, `"MediStock has been successfully installed."`, `"Launch MediStock"`. *(Caught & fixed Inno Setup 7 default `DisableWelcomePage=yes` and `DisableProgramGroupPage=auto` before final compile.)* | **PASS** |
| 3 | Install into test folder | Copies `MediStock.exe`, `_internal\`, `README_PORTABLE.txt`, `unins000.exe` | All present in `%TEMP%\MediStock_FullTest_Active\App` | **PASS** |
| 4 | Desktop & Start Menu shortcuts | Both `.lnk` files point to installed `MediStock.exe` | Both created (`OneDrive\Desktop\MediStock.lnk` & `Start Menu\Programs\MediStock.lnk`) with matching target & working dir | **PASS** |
| 5 | Launch from installed location | Opens cleanly with stripped `PATH` & isolated `LOCALAPPDATA` | `Responding=True`, title `MediStock - Medical Inventory Management`, `119` modules, `0` dev Python modules, no error log | **PASS** |
| 6 | Guest Mode verification | Shows Guest Mode, Local Mode badge, and correct frozen DB path | Sidebar showed `Guest Mode · Local Workspace` & `● LOCAL MODE`; `Settings → Backups & Audit` showed `Active Workspace: Guest Mode (%LOCALAPPDATA%\MediStock\guest\guest.db)` | **PASS** |
| 7 | Add medicine & record test sale (live UI) | Medicine + batch saved; sale deducts stock atomically | Added `Paracetamol 500mg` (`BATCH-T01`, 3 packs = 45 units); recorded `Sale #0001` (`cash`, `₹ 10.00`, 1 unit sold, stock `45 → 44`) | **PASS** |
| 8 | Restart & database persistence | Dashboard reloads stock/sales; `PRAGMA integrity_check = ok` | Restarted UI showed `44` available stock, `₹ 10.00` monthly sales, `Sale #0001 recorded`, `Paracetamol 500mg · ₹ 10.00`; DB integrity `ok` | **PASS** |
| 9 | PDF export (live UI) | Valid PDF saved by bundled ReportLab | `Reports → Generate Report → Download PDF` wrote `MediStock_Test_Report.pdf` (`2,138` bytes, `%PDF-` header) | **PASS** |
| 10 | Settings persistence (live UI) | Saved setting persists in `settings.json` & reloads | Changed `Low-stock limit` to `15`, clicked `Save settings`, confirmed `settings.json` = `15`, reloaded UI showed `15` | **PASS** |
| 11 | Uninstaller & data preservation | Removes app/shortcuts/registry; preserves `%LOCALAPPDATA%\MediStock\` | `unins000.exe` exited `0`; exe, `_internal\`, shortcuts & `HKCU` registry entry removed; isolated `guest.db` (`Paracetamol 500mg`, `BATCH-T01` qty `44`, `Sale #1`, `integrity=ok`), `account_registry.db`, & `settings.json` (`15`) preserved | **PASS** |
| 12 | Earlier in-place upgrade test (no `/DIR`) | Re-running installer keeps prior folder & preserves data | Seeded `SetupPersistCheck` + `settings.json`, re-ran `MediStock_Setup.exe` (`exit code 0`), relaunched cleanly, data & `settings.json` intact | **PASS** |

### Existing User Data Safety Audit
- **Real `C:\Users\udaysck\AppData\Local\MediStock\` SHA-256 before & after testing:**
  - `guest\guest.db`: `245,760` bytes, SHA-256 prefix `0C723493426D` — **unchanged**.
  - `metadata\account_registry.db`: `20,480` bytes, SHA-256 prefix `F131851CF1F5` — **unchanged**.
  - *Transparency note:* During the live wizard walk, clicking `Finish` left `Launch MediStock` checked (Inno Setup exposes it as a `ListItem`), launching once briefly and creating WAL sidecars (`guest.db-shm`, `guest.db-wal`) without modifying existing DB records.

---

## 5. Known Limitations & Items Requiring Manual Verification

| Item | Status | Notes |
|---|---|---|
| **Clean Windows PC without Python installed** | **NOT VERIFIED** | Windows Sandbox is unavailable on this development laptop. Independent testing on a separate clean Windows 10/11 PC remains pending. |
| **Live webcam barcode scanning** | **MANUAL CHECK PENDING** | Automated tests cover decoding & mocked camera; physical webcam hardware test not run on packaged exe. |
| **Live USB barcode scanner** | **MANUAL CHECK PENDING** | Keyboard-wedge input path works via text field; physical scanner test not run. |
| **Live Firebase Auth & Firestore sync** | **MANUAL CHECK PENDING** | Unit/integration tests mock REST calls; live multi-device cloud sync & `firestore.rules` emulator suite not executed here. |
| **Live Google OAuth browser flow** | **MANUAL CHECK PENDING** | Tested with mocked flow; requires external `.env` OAuth credentials for live check. |
| **Live Gmail SMTP & Resend delivery** | **MANUAL CHECK PENDING** | Automated tests mock providers; live packaged delivery remains for manual confirmation. |
| **Live Windows 11 toast popup** | **MANUAL CHECK PENDING** | Verified queuing & AppUserModelID logic in tests; visual confirmation on a fresh PC remains manual. |
| **UI label typo in Backups panel** | **NOTED (MINOR)** | `14_settings_backups_audit.png` shows literal `&&` in `"Workspace Backups && Integrity Recovery"` and `"Immutable Audit Log && Sync Outbox Status"` (`QLabel` does not escape `&&` like `QPushButton`). |
