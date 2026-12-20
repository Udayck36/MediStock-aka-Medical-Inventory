<div align="center">

<img src="assets/medistock_logo.png" alt="MediStock Logo" width="112" />

# MediStock

**Offline-First Multi-Account Medical Inventory Management System**

*Smarter Inventory. Reliable Billing. Safe Cloud Sync.*

<p>
  <img src="https://img.shields.io/badge/version-1.0.0-36C6A7?style=flat-square" alt="Version 1.0.0" />
  <img src="https://img.shields.io/badge/python-3.15.3-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.15.3" />
  <img src="https://img.shields.io/badge/platform-Windows%20x64-0078D6?style=flat-square&logo=windows&logoColor=white" alt="Platform Windows x64" />
  <img src="https://img.shields.io/badge/GUI-PyQt5-41CD52?style=flat-square&logo=qt&logoColor=white" alt="GUI PyQt5" />
  <img src="https://img.shields.io/badge/database-SQLite%203%20(Offline--First)-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="Database SQLite 3" />
  <img src="https://img.shields.io/badge/pytest-114%20passed-2C8C6F?style=flat-square&logo=pytest&logoColor=white" alt="pytest 114 passed" />
</p>

<p>
  <a href="#features">Features</a> •
  <a href="#screenshots">Screenshots</a> •
  <a href="#installation">Installation</a> •
  <a href="#technology-stack">Tech Stack</a> •
  <a href="#architecture-overview">Architecture</a> •
  <a href="#data-storage-and-privacy">Data &amp; Privacy</a> •
  <a href="#documentation">Documentation</a> •
  <a href="#testing">Testing</a>
</p>

</div>

---

## Project Overview

**MediStock** (`v1.0.0`) is a desktop-based medical inventory management application designed for pharmacies and medical stores. Built on **PyQt5** and isolated per-account **SQLite** databases, it works completely offline for daily counter operations while offering optional **Firebase Authentication** and **Cloud Firestore** synchronization when internet access is available.

### Problems MediStock Addresses

- **Internet dependency at the counter:** Every normal read and write commits atomically to a local SQLite database first—billing, stock lookups, expiry checks, and reports never stall when Wi-Fi drops.
- **Batch and expiry blind spots:** Medicines often carry multiple lots with different expiry dates. MediStock tracks batches independently so a healthy lot never masks an expiring or expired batch, and excludes expired stock from sellable totals.
- **Manual credit and billing errors:** Monetary values use exact integer **paise** arithmetic (`Decimal` with `ROUND_HALF_UP`) rather than floating-point math, and sales deduct stock inside atomic SQLite transactions.
- **Single-user vs. multi-store mixing:** Up to **5 authenticated Firebase workspaces** and **1 permanently available local Guest Mode** workspace stay strictly isolated on the same PC, with separate databases and backup directories.

---

## Features

Features marked **External config** require credentials or external services documented under [Optional External Configuration](#optional-external-configuration). All core inventory, billing, alert, backup, and reporting features work offline out of the box.

| Category | Implemented Capabilities | External Config |
|---|---|---|
| **Dashboard & Overview** | 4 clickable KPI cards (Total Medicines, Available Stock, Low Stock, Expired/Expiring), 7-day Sales Overview spline chart, 6-category responsive Stock Health donut chart, Recent Activities feed, and Order Status table | None |
| **Medicine & Batch Management** | Add/edit/soft-deactivate medicines, multi-unit pack conversions (`unit_name`, `pack_name`, `units_per_pack`), minimum stock thresholds, EAN-13 barcode generation (`890...`), and multi-batch tracking with FEFO selection and 4-card lot intelligence | None |
| **Stock Tracking & Expiry** | Live sellable vs. total stock tracking (expired lots excluded from sellable stock), automatic expiry status detection (`expired`, `expires_today`, `valid`), and independent per-batch expiry evaluation (`{type}:med:{medicine_id}:batch:{batch_id}`) | None |
| **Barcode Scanning** | Multi-engine decoding pipeline (`zxing-cpp` primary → OpenCV fallback → CLAHE contrast-enhanced grayscale retry), continuous `QThread` webcam scanner with overlay and 2.0s duplicate cooldown, image file scanning, and USB keyboard-wedge input | None *(camera/USB hardware for live scan)* |
| **Sales Management (POS)** | Cash and credit checkout, barcode quick-add, cart quantity adjustment/reconciliation, unit-or-pack quantity entry, unexpired-stock guard, atomic batch deduction, and immutable `sale_items` snapshots | None |
| **Restocking & Suppliers** | Restock recommendations for medicines at or below minimum stock (with latest batch cost estimates), supplier directory (lead times & preferred categories), and automated draft Purchase Order generation, ordering, and receiving | None |
| **Customers & Credit** | Customer directory with unpaid-credit deletion protection; credit ledger (`pending`, `partial`, `paid`) supporting partial payments via `cash`, `UPI`, `card`, or `bank transfer`, plus overdue tracking | None |
| **Low-Stock & Expiry Alerts** | Five managed alert types (`out_of_stock`, `critical_stock`, `low_stock`, `expired`, `near_expiry`) stored in `inventory_alerts` with configurable low-stock and expiry-warning thresholds | None |
| **Desktop Notifications** | Native Windows tray/Action Center notifications (`AppUserModelID = "MediStock.Desktop.App"`, `QSystemTrayIcon` staggered queue with 3.5s cooldown and ≥5s display duration), persistent deduplication (`desktop_notifications.json`), and burst grouping for both Guest and authenticated workspaces | None *(Windows Notifications / DND off)* |
| **Email & SMS Alerts** | Asynchronous background email alerts for **authenticated accounts only** (Guest Mode is blocked) with selectable **Resend** API or **Gmail SMTP** (`smtp.gmail.com:587`, STARTTLS). Independent enable/disable toggles and persistent deduplication (`email_notifications.json`). Also includes an optional legacy SMS HTTP webhook field | **Yes** — Resend (`RESEND_API_KEY`, `RESEND_FROM_EMAIL`), Gmail App Password, or SMS webhook |
| **Analytics & Forecasting** | Financial analytics (gross profit, net margin %, COGS, AOV, cash share %, cost vs. retail valuation, expired/expiring risk value, credit collection rate, top 8 profitable medicines) plus revenue/demand forecasting (`SalesForecastEngine`: Ridge seasonal regression `λ = 1.5` + EMA `α = 0.28`) | None |
| **Reports & Exports** | On-screen preview across inventory, alert, expiry, restock, and sales scopes; export to **TXT**, **CSV** (UTF-8 with BOM for Excel compatibility), and **PDF** (ReportLab landscape A4, converts `₹` to `Rs.` for built-in Helvetica compatibility). *(Excel `.xlsx` is not implemented.)* | None |
| **Backup & Restoration** | Online SQLite backups (`Connection.backup`) paired with `.sha256` sidecar checksums, workspace-isolated storage, manual Create/Verify/Restore/Restore File actions, and automatic safety backups before legacy migration, guest migration, account removal, and restore | None |
| **Offline-First SQLite** | WAL mode, `PRAGMA foreign_keys = ON`, `RLock` thread safety, atomic `BEGIN IMMEDIATE` transactions, exact integer paise storage, UUID keys across syncable entities, and WAL checkpointing on safe exit (`ExitManager`) | None |
| **Guest Mode** | Permanently available local offline workspace (`guest/guest.db`) with zero login, zero internet requirement, and zero automatic Firebase uploads; never deleted when switching accounts, signing in, logging out, or restarting Windows | None |
| **Account Management & Sync** | Up to **5 Firebase-authenticated accounts** keyed by Firebase UID alongside Guest Mode; email/password sign-in, registration, password reset, Google OAuth 2.0 Desktop PKCE flow, Windows Credential Manager token persistence, `GuestTransitionDialog` (Option A migrate / Option B start fresh), Switch / Logout / Remove Account, `AUTO SYNC` / `MANUAL` modes, and transactional outbox (`sync_queue`) | **Yes** — Firebase Auth/Firestore *(Google OAuth also requires `.env` client ID & secret)* |
| **Appearance & Themes** | Dark and Light themes, 4 accent colors (`Sage`, `Ocean blue`, `Soft violet`, `Warm amber`), 2 UI densities (`Comfortable`, `Compact`), live preview before saving, `Ctrl+K` Quick Jump Command Palette, smooth transitions, cursor glow, and toast notifications | None |
| **Audit & Activity Tracking** | Immutable `audit_logs` enforced by SQLite `BEFORE UPDATE` / `BEFORE DELETE` triggers (`ABORT`), `stock_movements` history, and sync outbox status viewer under **Settings → Backups & Audit** | None |
| **Local Mobile Bridge** | Optional read-only HTTP companion server (`ThreadingHTTPServer`) bound to `127.0.0.1:8765` by default (LAN exposure disabled by default and gated by confirmation), protected by a per-installation `X-MediStock-Token` header stored in Windows Credential Manager, token rotation, and sliding-window rate limiting | None *(same-Wi-Fi access requires enabling remote mode)* |

---

## Screenshots

All application screenshots below were captured directly from the live PyQt5 UI using an isolated temporary database populated with **sample demonstration data** (no real user data). The installer screenshot was captured directly from `installer_output/MediStock_Setup.exe`.

<table>
  <tr>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/02_dashboard.png">
        <img src="MediStock_Documentation/Assets/Screenshots/02_dashboard.png" alt="Dashboard (Dark Theme)" width="100%" />
      </a>
      <br /><sub><strong>Dashboard</strong> — Dark / Sage Theme</sub>
    </td>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/15_dashboard_light_theme.png">
        <img src="MediStock_Documentation/Assets/Screenshots/15_dashboard_light_theme.png" alt="Dashboard (Light Theme)" width="100%" />
      </a>
      <br /><sub><strong>Dashboard</strong> — Light / Sage Theme</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/03_inventory.png">
        <img src="MediStock_Documentation/Assets/Screenshots/03_inventory.png" alt="Inventory Management" width="100%" />
      </a>
      <br /><sub><strong>Inventory Management</strong> — Medicines &amp; Batches</sub>
    </td>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/06_suppliers_po.png">
        <img src="MediStock_Documentation/Assets/Screenshots/06_suppliers_po.png" alt="Suppliers and Auto-PO" width="100%" />
      </a>
      <br /><sub><strong>Suppliers &amp; Auto-PO</strong> — Directory &amp; Draft Orders</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/07_sales.png">
        <img src="MediStock_Documentation/Assets/Screenshots/07_sales.png" alt="Sales and POS Checkout" width="100%" />
      </a>
      <br /><sub><strong>Sales &amp; POS Checkout</strong> — Cart &amp; Barcode Quick-Add</sub>
    </td>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/09_credit.png">
        <img src="MediStock_Documentation/Assets/Screenshots/09_credit.png" alt="Credit Management Ledger" width="100%" />
      </a>
      <br /><sub><strong>Credit Management</strong> — Ledger &amp; Partial Payments</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/10_analytics_forecast.png">
        <img src="MediStock_Documentation/Assets/Screenshots/10_analytics_forecast.png" alt="Analytics and ML Sales Forecast" width="100%" />
      </a>
      <br /><sub><strong>Analytics</strong> — ML Revenue &amp; Demand Forecast</sub>
    </td>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/11_reports.png">
        <img src="MediStock_Documentation/Assets/Screenshots/11_reports.png" alt="Reports and Exports" width="100%" />
      </a>
      <br /><sub><strong>Reports</strong> — Preview &amp; TXT / CSV / PDF Export</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/12_settings_appearance.png">
        <img src="MediStock_Documentation/Assets/Screenshots/12_settings_appearance.png" alt="Settings - Appearance and Core" width="100%" />
      </a>
      <br /><sub><strong>Settings</strong> — Appearance &amp; Core Operations</sub>
    </td>
    <td align="center" width="50%">
      <a href="MediStock_Documentation/Assets/Screenshots/16_installation_wizard.png">
        <img src="MediStock_Documentation/Assets/Screenshots/16_installation_wizard.png" alt="MediStock Windows Setup Wizard" width="88%" />
      </a>
      <br /><sub><strong>Windows Installer</strong> — <code>MediStock_Setup.exe</code></sub>
    </td>
  </tr>
</table>

<p align="center">
  <strong>Additional captures:</strong>
  <a href="MediStock_Documentation/Assets/Screenshots/01_login_screen.png">Login / Registration</a> ·
  <a href="MediStock_Documentation/Assets/Screenshots/04_add_medicine_dialog.png">Add Medicine Dialog</a> ·
  <a href="MediStock_Documentation/Assets/Screenshots/05_add_batch_dialog.png">Add Batch Dialog</a> ·
  <a href="MediStock_Documentation/Assets/Screenshots/08_customers.png">Customers Directory</a> ·
  <a href="MediStock_Documentation/Assets/Screenshots/13_settings_notifications.png">Email &amp; SMS Settings</a> ·
  <a href="MediStock_Documentation/Assets/Screenshots/14_settings_backups_audit.png">Backups &amp; Audit Panel</a>
</p>

---

## Installation

MediStock `v1.0.0` targets **64-bit Windows** (`x64compatible`). Both packaged distributions include the bundled Python runtime, PyQt5/Qt plugins, SQLite, OpenCV, ZXing, ReportLab, Resend, and assets—**Python does not need to be installed separately.**

> **Distribution artifact paths in this repository:**
> - Installer output: `installer_output\MediStock_Setup.exe` (`85.83 MB`, `89,998,589` bytes)
> - Portable build folder: `dist\MediStock_Portable\` (`290.44 MB`, `272` files; gitignored in source checkouts and generated by `build_portable.ps1`)
>
> *(Both executables are currently unsigned, so Windows SmartScreen may show a warning on first launch.)*

### Option A: Windows Installer (Recommended)

1. Obtain `MediStock_Setup.exe` (generated at `installer_output\MediStock_Setup.exe`).
2. Double-click `MediStock_Setup.exe` to launch the **MediStock Setup** wizard.
3. Select an installation directory (defaults to a per-user path, `%LOCALAPPDATA%\Programs\MediStock\`, requiring no administrator rights; `/ALLUSERS` is supported for machine-wide installs). The installer prevents choosing `%LOCALAPPDATA%\MediStock\` to protect user databases.
4. Choose optional **Desktop** and **Start Menu** shortcuts.
5. Finish the installation and launch **MediStock** from the completion screen or shortcuts.

**Upgrades & Uninstallation:** Re-running a newer `MediStock_Setup.exe` reuses your previous install directory (`UsePreviousAppDir=yes`). Uninstalling removes application files, shortcuts, and registry entries while **preserving** `%LOCALAPPDATA%\MediStock\`.

### Option B: Portable Version

1. Obtain the complete `MediStock_Portable` folder (built at `dist\MediStock_Portable\`).
2. Extract or copy the **entire** `MediStock_Portable` folder to a convenient location (such as Desktop or Documents).
3. Double-click `MediStock.exe`.
4. **Do not separate `MediStock.exe` from the `_internal` folder.** Both must stay together in the same directory. See `README_PORTABLE.txt` inside the folder for quick-start notes.

### Option C: Running from Source & Rebuilding (Developers)

1. **Prerequisites:** Windows 64-bit, Python `3.15.3` (used for the `v1.0.0` packaged build; `cpython-312` bytecode is also present from prior dev runs), Git.
2. **Create a virtual environment and install dependencies:**
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. **Run MediStock from source:**
   ```powershell
   .venv\Scripts\python.exe main.py
   ```
4. **Rebuild the standalone portable bundle (PyInstaller):**
   ```powershell
   .\build_portable.ps1
   ```
   Outputs `dist\MediStock_Portable\` and runs a security check verifying no `.env`, database, `settings.json`, or private key files entered the bundle.
5. **Rebuild the Windows installer (Inno Setup 6 / 7):**
   ```powershell
   .\build_installer.ps1
   ```
   Auto-detects `ISCC.exe`, validates `dist\MediStock_Portable\`, compiles `installer\MediStock.iss`, and writes `installer_output\MediStock_Setup.exe`.

### Optional External Configuration

MediStock never bundles `.env`, passwords, or private service-account keys inside `MediStock.exe` or `MediStock_Setup.exe`. Configure optional external integrations only if you use them:

| Integration | Where to Configure | Required Settings / Keys |
|---|---|---|
| **Google OAuth Sign-In** | External `.env` in `%LOCALAPPDATA%\MediStock\.env` (or next to `MediStock.exe`; project root in dev) | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (template in `.env.example`) |
| **Email Alerts — Resend** | External `.env` (same locations as above) | `RESEND_API_KEY`, `RESEND_FROM_EMAIL` (template in `.env.example`) |
| **Email Alerts — Gmail SMTP** | **Settings → Email & SMS Alerts** (authenticated accounts only) | Gmail address + 16-character Google App Password (stored in Windows Credential Manager) |
| **Firestore Security Rules** | Firebase CLI (for your own Firebase project) | `firebase deploy --only firestore:rules` using `firebase.json` and `firestore.rules` |

---

## Technology Stack

Verified against `requirements.txt`, `MediStock.spec`, `installer/MediStock.iss`, and the repository source code:

| Layer / Role | Technology |
|---|---|
| **Language & Runtime** | Python `3.15.3` (packaged Windows x64 build; `python3t.dll` bundled for `abi3t` wheels) |
| **Desktop GUI** | PyQt5 (`>=5.15.10`) — custom dark/light themes, vector sidebar icons, animations, toast & tray integration |
| **Primary Local Database** | SQLite 3 — WAL mode, `PRAGMA foreign_keys = ON`, `SCHEMA_VERSION = 2`, integer paise precision |
| **Cloud Authentication** | Firebase Authentication REST API + Google OAuth 2.0 Desktop flow (`google-auth-oauthlib>=1.2.2`, `requests>=2.31.0`) |
| **Cloud Sync Database** | Cloud Firestore REST API + Security Rules (`firestore.rules`, `rules_version = '2'`) |
| **OS Secret Storage** | Windows Credential Manager (`advapi32.dll` `CredWriteW` / `CredReadW` / `CredDeleteW`) |
| **Barcode Scanning** | ZXing (`zxing-cpp>=2.2.0`) primary + OpenCV (`opencv-python>=4.9.0`) fallback & webcam capture |
| **Analytics & Forecasting** | Pandas (`>=2.2.0`), NumPy, Matplotlib (`>=3.8.0`) |
| **Reports & Exports** | ReportLab (`>=4.0.0`) landscape A4 PDF, Python `csv` (`utf-8-sig`), formatted plain-text (`TXT`) |
| **Email Notifications** | Resend Python SDK (`resend>=2.0.0`) and Python stdlib `smtplib` + `ssl` (STARTTLS) |
| **Environment Config** | `python-dotenv` (`>=1.0.0`) — external `.env` loader only |
| **Local Mobile Bridge** | Python stdlib `ThreadingHTTPServer` (`127.0.0.1:8765` default, `X-MediStock-Token` header auth) |
| **Packaging & Installer** | PyInstaller (`MediStock.spec` / `build_portable.ps1`, `6.22.3` in v1.0.0 release) & Inno Setup (`installer/MediStock.iss` / `build_installer.ps1`, `7.1.1` in v1.0.0 release) |
| **Automated Testing** | `pytest` (`>=8.0.0`; `9.2.0` used in v1.0.0 verification) |

---

## Architecture Overview

MediStock separates presentation (`ui/`), business logic and background coordination (`services/`, `analytics/`, `barcode/`, `reports/`), data access (`database/`, `firebase/`), and persistent local storage. **SQLite is the primary operational database for every user**—both Guest Mode and authenticated accounts. Cloud Firestore never replaces SQLite for normal reads or writes.

<p align="center">
  <a href="MediStock_Documentation/Assets/Diagrams/01_system_architecture.png">
    <img src="MediStock_Documentation/Assets/Diagrams/01_system_architecture.png" alt="MediStock System Architecture Diagram" width="100%" />
  </a>
</p>

### Core Architectural Guarantees

- **5 + 1 Isolated Workspaces:** `AccountManager` (`services/account_manager.py`) manages **1 permanent Guest Mode** workspace plus up to **5 Firebase-authenticated accounts**, keyed strictly by Firebase UID. Switching accounts changes the active SQLite connection without deleting other workspaces or logging other accounts out.
- **Transactional Outbox Sync (`OutboxSyncService`):** For authenticated accounts, local writes append JSON events to `sync_queue` in the same SQLite transaction. `process_outbox()` pushes events idempotently with exponential backoff; `apply_stock_delta_safe()` uses Firestore `updateTime` preconditions to flag conflicts (`status = 'conflict'`) instead of silently overwriting stock counts.
- **Guest-to-Account Transition:** Signing into a new account when Guest Mode has data opens `GuestTransitionDialog`: **Option A** validates integrity, inspects duplicates, backs up `guest.db`, and migrates eligible catalog records (`medicines`, `batches`, `customers`, `suppliers`); **Option B** keeps Guest Mode untouched and opens a fresh isolated workspace.
- **Financial Precision & Immutability:** `database/money.py` stores exact integer paise (`₹150.50` = `15050` paise) alongside legacy `REAL` columns. Syncable entities carry UUIDv4 keys. `audit_logs` enforces `BEFORE UPDATE` and `BEFORE DELETE` SQLite triggers (`ABORT`).
- **Firestore Collection Structure** (enforced by `firestore.rules`, `rules_version = '2'`):
  `users/{uid}/` contains `profile`, `medicines`, `batches`, `inventory`, `suppliers`, `customers`, `sales` *(append-only)*, `purchases`, `purchase_items`, `credit_transactions`, `stock_movements` *(append-only)*, `audit_logs` *(append-only)*, and `sync_metadata`.
- **Hardened Mobile Bridge (`services/mobile_bridge.py`):** Binds to `127.0.0.1` by default, stores its cryptographic token (`secrets.token_urlsafe(32)`) in Windows Credential Manager, validates `X-MediStock-Token` headers only (rejecting query-string tokens), and applies sliding-window per-IP rate limiting.

Additional architecture diagrams (application workflow, ER diagrams, authentication flow, sync & notification flow) are available in [`MediStock_Documentation/Assets/Diagrams/`](MediStock_Documentation/Assets/Diagrams/).

---

## Data Storage and Privacy

`config/settings.py` separates persistent user data from read-only application binaries:

- **Packaged Windows builds** (Installer & Portable): `%LOCALAPPDATA%\MediStock\`
- **Development runs from source:** `<project_root>\data\`

```text
%LOCALAPPDATA%\MediStock\                # (or <project_root>\data\ in dev mode)
├── settings.json                        # Non-secret preferences (secrets stripped on save)
├── guest\
│   ├── guest.db                         # Permanent isolated Guest Mode SQLite database
│   └── desktop_notifications.json       # Guest desktop alert deduplication & history
├── accounts\
│   └── {firebase_uid}\
│       ├── account.db                   # Isolated per-account SQLite database
│       ├── desktop_notifications.json   # Per-account desktop notification state
│       ├── email_config.json            # Non-secret per-account email provider settings
│       └── email_notifications.json     # Per-account email deduplication & history
├── backups\
│   ├── guest\                           # Guest .db backups + .sha256 sidecars
│   └── accounts\
│       └── {firebase_uid}\              # Account-isolated .db backups + .sha256 sidecars
├── metadata\
│   └── account_registry.db              # Saved accounts registry (max 5 + last active state)
├── logs\
│   └── medistock_error.log              # Diagnostic error log (Resend/AIza keys redacted)
└── medistock.db                         # Legacy DB, if present (auto-backed-up & migrated once to guest.db)
```

### Privacy & Data Lifecycle

- **Offline functionality:** Guest Mode and offline authenticated sessions operate entirely on local SQLite files with zero cloud traffic.
- **Online synchronization:** Only authenticated accounts in Online Mode communicate with Firebase Auth and Cloud Firestore. Guest inventory is never uploaded automatically.
- **Secret isolation:** Firebase refresh/ID tokens, Gmail App Passwords, and the Mobile Bridge pairing token are stored in **Windows Credential Manager**—never in `settings.json`, SQLite, or the PyInstaller bundle. Error logs redact Resend API keys (`re_*`) and Google API keys (`AIza*`).
- **Uninstall & upgrade safety:** Neither `MediStock_Setup.exe` upgrades nor `unins000.exe` uninstallation delete `%LOCALAPPDATA%\MediStock\`. Replacing `MediStock_Portable` also leaves your data untouched.

---

## Documentation

Complete, source-verified documentation for **MediStock v1.0.0** lives in [`MediStock_Documentation/`](MediStock_Documentation/README.md) (each guide is provided in both Markdown and printable PDF formats):

| # | Document | Markdown | PDF |
|---|---|---|---|
| 1 | **Project Overview** | [Project_Overview.md](MediStock_Documentation/01_Project_Overview/Project_Overview.md) | [Project_Overview.pdf](MediStock_Documentation/01_Project_Overview/Project_Overview.pdf) |
| 2 | **User Manual** | [User_Manual.md](MediStock_Documentation/02_User_Manual/User_Manual.md) | [User_Manual.pdf](MediStock_Documentation/02_User_Manual/User_Manual.pdf) |
| 3 | **Installation & Deployment Guide** | [Installation_and_Deployment_Guide.md](MediStock_Documentation/03_Installation_Guide/Installation_and_Deployment_Guide.md) | [Installation_and_Deployment_Guide.pdf](MediStock_Documentation/03_Installation_Guide/Installation_and_Deployment_Guide.pdf) |
| 4 | **Technical Documentation** | [Technical_Documentation.md](MediStock_Documentation/04_Technical_Documentation/Technical_Documentation.md) | [Technical_Documentation.pdf](MediStock_Documentation/04_Technical_Documentation/Technical_Documentation.pdf) |
| 5 | **Database Documentation** | [Database_Documentation.md](MediStock_Documentation/05_Database_Documentation/Database_Documentation.md) | [Database_Documentation.pdf](MediStock_Documentation/05_Database_Documentation/Database_Documentation.pdf) |
| 6 | **Security Documentation** | [Security_Documentation.md](MediStock_Documentation/06_Security_Documentation/Security_Documentation.md) | [Security_Documentation.pdf](MediStock_Documentation/06_Security_Documentation/Security_Documentation.pdf) |
| 7 | **Testing Documentation** | [Testing_Documentation.md](MediStock_Documentation/07_Testing_Documentation/Testing_Documentation.md) | [Testing_Documentation.pdf](MediStock_Documentation/07_Testing_Documentation/Testing_Documentation.pdf) |
| 8 | **FAQ & Troubleshooting** | [FAQ_and_Troubleshooting.md](MediStock_Documentation/08_FAQ_and_Troubleshooting/FAQ_and_Troubleshooting.md) | [FAQ_and_Troubleshooting.pdf](MediStock_Documentation/08_FAQ_and_Troubleshooting/FAQ_and_Troubleshooting.pdf) |
| 9 | **Release Notes** | [CHANGELOG.md](MediStock_Documentation/09_Release_Notes/CHANGELOG.md) | [CHANGELOG.pdf](MediStock_Documentation/09_Release_Notes/CHANGELOG.pdf) |

---

## Testing

### Automated Test Suite (`pytest`)

- **Documented host verification (`v1.0.0`, Python `3.15.3`, `pytest 9.2.0`, `QT_QPA_PLATFORM=offscreen`):** **114 passed, 0 failed, 0 skipped in 41.75s** across **13 test files** (**112 `def test_*` functions**, expanding to **114 collected items** with parametrized Firebase Auth error cases). See [Testing_Documentation.md](MediStock_Documentation/07_Testing_Documentation/Testing_Documentation.md) for the full test matrix.
- **Test scope:** Core inventory/batch/sale workflows, multi-batch independent expiry detection, integer paise precision & UUID rollback, Guest Mode & 5+1 account isolation, Guest migration options A/B, outbox sync & conflict handling, backups & restore, Firebase Auth & mode switching UI, dual-channel desktop/email/provider notifications, barcode decoding & camera lifecycle, Mobile Bridge security & rate limiting, analytics/forecasting/Auto-PO, reports (TXT/CSV/PDF), themes/sidebar/UI interactions, and `ExitManager`. *(External HTTP, Firebase, Resend, and SMTP calls are mocked during `pytest`.)*

Run locally:

```powershell
.venv\Scripts\python.exe -m compileall -q .
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -v
```

*(Note: Running `pytest` inside a restricted sandbox environment without Windows Credential Manager or localhost socket permissions will fail the 20 `CredWriteW` and 2 Mobile Bridge socket tests; run in a normal user terminal for the full 114-test suite.)*

### Packaging & Installer Verification

Recorded in [Testing_Documentation.md](MediStock_Documentation/07_Testing_Documentation/Testing_Documentation.md) using an isolated temporary `LOCALAPPDATA` and stripped `PATH`:

- **Portable bundle (`dist\MediStock_Portable\`):** Secret-exclusion check passed (`290.44 MB`, `272` files), PE DLL dependency audit resolved (`python3t.dll` bundled), clean startup with `guest.db` and `account_registry.db` integrity `ok`.
- **Installer (`installer_output\MediStock_Setup.exe`):** Live wizard walkthrough, shortcuts creation, Guest Mode path display (`%LOCALAPPDATA%\MediStock\guest\guest.db`), add medicine/sale persistence across restart, PDF export, settings persistence, in-place upgrade, and uninstaller data preservation verified.

### Still Requiring Manual Verification

- Clean Windows 10/11 PC **without Python installed** (`WindowsSandbox` was unavailable on the development host).
- Physical **webcam** and **USB keyboard-wedge barcode scanner** hardware tests on the packaged executable.
- Live **Firebase Auth**, **Google OAuth browser flow**, **Firestore multi-device sync**, and local Firebase Emulator `firestore.rules` execution.
- Live **Gmail SMTP** and **Resend** email delivery, plus visual confirmation of native **Windows 11 toast popups** on a target store PC.

---

## Known Limitations

- **No Excel (`.xlsx`) export:** Reports export to TXT, CSV (UTF-8 with BOM), and PDF only.
- **Partial cloud pull:** `OutboxSyncService` pulls `medicines`, `batches`, `customers`, and `suppliers` (insert-only for suppliers); `sales` and `credit_transactions` are pushed only.
- **Partial multi-branch sync:** `BranchSyncService.sync_with_cloud()` targets root `/branch_snapshots/{branch_code}` (denied by `firestore.rules`), and `import_branch_snapshot()` registers branch metadata only without importing inventory items.
- **Partial guest migration:** Option A migrates `medicines`, `batches`, `customers`, and `suppliers` (does not migrate `sales`, `sale_items`, `credits`, or `purchase_orders`, and does not enqueue sync events for migrated suppliers).
- **No automatic backup pruning:** Old backups accumulate in the workspace backup folder until removed manually.
- **Email alerts require MediStock running:** No background Windows service or cloud scheduler runs while the app is closed.
- **Mobile Bridge transport & escaping:** Local HTTP only (no TLS), read-only GET endpoints, and unescaped `innerHTML` rendering in the embedded companion HTML/JS.
- **Unsigned executables & Inno Setup notice:** `MediStock.exe` and `MediStock_Setup.exe` are unsigned (SmartScreen warnings possible). Inno Setup `7.1.1` reports `Non-commercial use only`; review installer licensing before commercial distribution.
- **Minor UI label typo:** Two `QLabel` headers in `BackupAuditPanel` (`ui/pages/feature_panels.py`) display literal `&&` (`"Workspace Backups && Integrity Recovery"` and `"Immutable Audit Log && Sync Outbox Status"`).

---

## Project Structure

Simplified overview of the repository layout (excludes local environments, `.env` secrets, user databases, caches, and intermediate PyInstaller `build/` artifacts):

```text
MediStock/
├── main.py                           # Application entry point & startup hook
├── requirements.txt                  # Python dependencies
├── .env.example                      # Empty template for optional OAuth / Resend keys
├── firebase.json                     # Firebase CLI configuration
├── firestore.rules                   # Firestore Security Rules (rules_version = '2')
├── firestore.indexes.json            # Firestore index definitions
├── MediStock.spec                    # PyInstaller spec for portable Windows build
├── build_portable.ps1                # Portable build & secret-check script
├── build_installer.ps1               # Inno Setup installer build script
├── README_PORTABLE.txt               # End-user guide bundled in portable builds
├── assets/                           # App icon, logo, and background image
├── config/
│   ├── constants.py                  # Version (1.0.0), paths, limits, theme defaults
│   └── settings.py                   # %LOCALAPPDATA%\MediStock\ paths & settings I/O
├── database/
│   ├── sqlite_manager.py             # Workspace connections, WAL, transactions
│   ├── schema.py                     # Schema v2 tables, triggers, views, migrations
│   ├── money.py                      # Exact integer-paise Decimal helpers
│   ├── workspace_events.py           # Audit logs, stock movements, sync outbox helpers
│   └── repositories/                 # Medicine, batch, sales, customer, credit, supplier, alert repos
├── firebase/
│   ├── firebase_config.py            # Firebase REST endpoints & client configuration
│   ├── auth_service.py               # Email/password, reset, and Google OAuth client
│   ├── credential_store.py           # Windows Credential Manager wrapper (advapi32)
│   ├── firestore_service.py          # Firestore REST client & conflict-safe writes
│   └── session_manager.py            # Active multi-account session cache
├── services/                         # Inventory, sales, credit, expiry, restock, supplier,
│                                     # alert, account, sync, backup, mobile bridge, exit,
│                                     # desktop & email notification services
├── analytics/                        # Financial analytics, forecasting, charts
├── barcode/                          # ZXing + OpenCV decoder & EAN-13 generator
├── reports/                          # TXT, CSV (UTF-8 BOM), and ReportLab PDF exporters
├── ui/
│   ├── main_window.py                # Main shell, navigation, shortcuts, lifecycle
│   ├── login.py                      # Login, AccountSwitcher, GuestTransition dialogs
│   ├── styles.py                     # Dark/Light themes, accents, densities
│   ├── components/                   # Sidebar, camera widget, command palette, toasts, exit dialog
│   └── pages/                        # Dashboard, Inventory, Sales, Customers, Credit,
│                                     # Analytics, Reports, Settings & feature panels
├── installer/
│   └── MediStock.iss                 # Inno Setup installer script
├── installer_output/
│   └── MediStock_Setup.exe           # Compiled Windows installer (v1.0.0)
├── MediStock_Documentation/          # 9 guides (.md + .pdf), 16 screenshots, 6 diagrams
└── tests/                            # 13 pytest modules (114 collected tests)
```

---

## Contributing

Contributions, bug reports, and documentation improvements are welcome.

1. Fork the repository and create a feature or fix branch.
2. Keep changes focused and follow the existing layered architecture (`ui/` → `services/` → `database/` / `firebase/`).
3. Run compile checks and the test suite in a normal terminal before submitting a pull request:
   ```powershell
   .venv\Scripts\python.exe -m compileall -q .
   $env:QT_QPA_PLATFORM = "offscreen"
   .venv\Scripts\python.exe -m pytest -v
   ```
4. **Never commit** `.env` files, API keys, service-account JSON files, local SQLite databases (`*.db`), `settings.json`, or real customer/pharmacy data.

---

## License

No open-source license file (`LICENSE`) is currently defined in this repository. All rights remain with the repository owner unless a license is explicitly added.

*Packaging note:* The `v1.0.0` Windows installer was built with Inno Setup `7.1.1`, which reports non-commercial use only; confirm tool licensing before commercial redistribution.
