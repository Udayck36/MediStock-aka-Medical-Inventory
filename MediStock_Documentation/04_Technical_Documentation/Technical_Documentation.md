# MediStock — Technical Documentation

**Application:** MediStock — Medical Inventory Management System  
**Version:** 1.0.0  
**Document Date:** 20 December 2026  
**Audience:** Software Engineers, Architects, Maintainers

---

## 1. Application Architecture

MediStock is a layered PyQt5 desktop application using an **offline-first SQLite architecture** with optional Firebase Authentication and Cloud Firestore REST synchronization.

![MediStock System Architecture](../Assets/Diagrams/01_system_architecture.png)

### Architectural Principles
1. **Local SQLite is always authoritative for UI reads and writes.** Firestore never blocks normal store operations.
2. **Thread-safe atomic mutations:** `database/sqlite_manager.py` serializes DB calls with `threading.RLock()` and atomic `BEGIN IMMEDIATE` transactions.
3. **Strict workspace isolation:** Every workspace (`guest` vs `{uid}`) gets its own SQLite database, backup directory, and notification state files.
4. **Zero embedded secrets:** Runtime secrets stay in Windows Credential Manager (`advapi32.dll`) or optional external `.env` files.
5. **Non-blocking UI:** Auth REST requests (`AUTH_EXECUTOR`), email dispatch (daemon threads), camera capture (`QThread`), connectivity probes, and sync workers run off the Qt main thread and marshal updates via Qt signals.

---

## 2. Project Folder Structure

```text
MediStock-aka-Medical-Inventory/
├── main.py                      # Application entry point
├── MediStock.spec               # PyInstaller 6.22.3 onedir specification
├── build_portable.ps1           # Automated portable build + security check
├── build_installer.ps1          # Auto-locates ISCC.exe & compiles installer
├── installer/MediStock.iss      # Inno Setup 7.1.1 script
├── firebase.json                # Firestore rules & indexes pointers
├── firestore.rules              # Cloud Firestore Security Rules (v2)
├── firestore.indexes.json       # Empty index config
├── requirements.txt             # Python dependencies
├── .env.example                 # Template for optional OAuth/Resend vars
├── README.md / README_PORTABLE.txt
├── assets/                      # medistock.ico, medistock_logo.png, .svg, background.webp
├── config/                      # constants.py, settings.py
├── database/                    # sqlite_manager.py, schema.py, money.py, workspace_events.py
│   └── repositories/            # 7 repository modules
├── firebase/                    # firebase_config.py, auth_service.py, credential_store.py,
│                                # firestore_service.py, session_manager.py
├── services/                    # 20 active service modules (+ empty exceptions.py)
├── barcode/                     # scanner.py
├── analytics/                   # forecasting.py, financial_analytics.py, inventory/profit/sales
├── reports/                     # txt_export.py, csv_export.py, pdf_export.py, expiry_report.py
├── ui/                          # main_window.py, login.py, styles.py
│   ├── components/              # sidebar, animations, cursor_glow, toast, barcode_camera,
│   │                            # command_palette, exit_dialog (+ empty alerts.py)
│   └── pages/                   # dashboard_page.py, backend_pages.py, feature_panels.py
└── tests/                       # 13 pytest files (112 test funcs -> 114 collected cases)
```

> **Legacy / unused files:** Empty 0-byte placeholders exist at `analytics/chart_manager.py`, `services/exceptions.py`, `ui/components/alerts.py`, `ui/credit.py`, `ui/dashboard.py`, `ui/inventory.py`, `ui/medicine_form.py`, `ui/mode_switch.py`, and `ui/sales.py`. `ui/pages/inventory_page.py` is an unused static mockup; `MainWindow` imports the live `InventoryPage` from `ui/pages/backend_pages.py`.

---

## 3. Main Application Entry Point (`main.py`)

Exact startup sequence executed in `main.py`:

1. Redirect `sys.stdout` / `sys.stderr` to `os.devnull` when `None` (PyInstaller `console=False`).
2. Create `DATA_DIR` and `LOGS_DIR` (`%LOCALAPPDATA%\MediStock\` when frozen; `<repo>\data\` in dev).
3. Install `sys.excepthook` via `_install_exception_hook()`, redacting `_SECRET_LOG_RE` (`re_[A-Za-z0-9_]{8,}`, `AIza[0-9A-Za-z\-_]{20,}`) before appending tracebacks to `LOGS_DIR / "medistock_error.log"` (shows `QMessageBox.critical` when frozen).
4. Call `register_windows_app_identity()` before creating `QApplication`.
5. Initialize `QApplication`, set `APP_NAME` (`"MediStock"`), `APP_ORGANIZATION` (`"MediStock Team"`), and `APP_ICON_PATH` (`sys._MEIPASS` when frozen).
6. Call `account_manager.restore_cached_sessions()` and `account_manager.startup_restore()`.
7. Connect `app.aboutToQuit` to `close_database_connection`.
8. Apply initial mode via `mode_manager.set_mode(...)` (`MODE_OFFLINE` for Guest or missing session; `MODE_ONLINE` only if persisted `"online"` and session exists).
9. Call `apply_application_theme(app, theme, accent_color, ui_density)` (defaults: `"dark"`, `"sage"`, `"comfortable"`).
10. Instantiate and show `MainWindow(account_manager=account_manager)` and enter `app.exec_()`.

---

## 4. UI Architecture (`ui/`)

| Module | Key Classes | Responsibility |
|---|---|---|
| `ui/main_window.py` | `MainWindow` | Hosts `Sidebar`, `SmoothStackedWidget` (8 pages), `Ctrl+K` shortcut, `ToastManager`, `CursorGlow`, `DesktopNotificationService`, `EmailNotificationService`, `SyncCoordinator`, `closeEvent` → `ExitManager`. Skips starting background services when `platformName() == "offscreen"`. |
| `ui/components/sidebar.py` | `Sidebar`, `_SidebarNavButton`, `_GlidingPill`, `ModeToggleButton`, `SidebarSyncToggle`, `_SyncStatusCard` | Fixed `232px` sidebar: Quick Jump, 8 nav pages, mode toggle, profile card, Guest `● LOCAL MODE` badge vs authenticated sync status panel (`AUTO SYNC`/`MANUAL`, `Sync Now`), Switch/Logout buttons. |
| `ui/components/animations.py` | `SmoothStackedWidget`, `_TransitionOverlay`, `InteractiveCard`, `IOSToggleSwitch`, `AnimatedProgressBar`, `SegmentedTabBar` | Hardware-friendly page transitions (`OutQuart`), cursor spotlight cards, pill toggle switches, segmented tab bars. |
| `ui/components/cursor_glow.py` | `CursorGlow` | Dirty-rect throttled cursor aura, ribbon trail, and click ripple overlay. |
| `ui/components/toast.py` | `ToastBanner`, `ToastManager` | Floating pill toast notifications (`success`, `info`, `warning`, `error`). |
| `ui/components/barcode_camera.py` | `CameraScanWorker`, `LiveCameraPreviewWidget` | Continuous `QThread` webcam scanner (no timeout, 2.0s dup cooldown) with green polygon/corner bracket rendering. |
| `ui/components/command_palette.py` | `CommandPaletteDialog` | `Ctrl+K` searchable jump palette across pages, tabs, actions, and medicines. |
| `ui/components/exit_dialog.py` | `ExitConfirmDialog`, `SyncOnExitProgressDialog` | Exit confirmation & `_ExitSyncWorker` progress dialog for pending sync events. |
| `ui/login.py` | `LoginDialog` (`LoginWindow`), `GuestTransitionDialog`, `AccountSwitcherDialog` | Auth tabs (`Sign In`, `Create Account`), Google OAuth button, Forgot Password, Guest migration A/B prompt, 5+1 account switcher. *(Uses hardcoded dark navy + `#39FF14` QSS.)* |
| `ui/pages/dashboard_page.py` | `DashboardPage`, `MetricCard`, `SalesChartWidget`, `StockDonutWidget`, `_LegendRowWidget` | 4 clickable KPIs, 7-day spline chart, 6-state responsive Stock Health donut & legend, Recent Activities, Order Status table + inline invoice dialog. |
| `ui/pages/backend_pages.py` | `InventoryPage`, `SalesPage`, `CustomerPage`, `CreditPage`, `AnalyticsPage`, `ReportsPage`, `SettingsPage` | Primary operational workspace pages + inline CRUD dialogs (`Add Medicine`, `Edit Medicine`, `Add Batch`, `Edit Batch`, `Edit Quantity`, `Customer`, `Record Payment`). |
| `ui/pages/feature_panels.py` | `BarcodeScannerDialog`, `SuppliersPanel`, `ForecastPanel`, `FinancialAnalyticsPanel`, `BranchSyncPanel`, `MobileIntegrationPanel`, `NotificationsPanel`, `BackupAuditPanel` | Sub-tab panels embedded inside Inventory, Analytics, and Settings, plus standalone barcode scanner dialog. |
| `ui/styles.py` | `THEMES`, `ACCENTS`, `get_theme_palette`, `get_application_stylesheet`, `apply_application_theme` | Two themes (`dark`, `light`), four accents (`sage`, `blue`, `violet`, `amber`), two densities (`comfortable`, `compact`). *(Note: helper function fallback args are `"light"/"violet"`, while app defaults are `"dark"/"sage"`.)* |

---

## 5. Services & Business Logic (`services/`)

| Module | Primary Class / Singleton | Key Responsibilities |
|---|---|---|
| `account_manager.py` | `AccountManager` / `account_manager` | `account_registry.db` management, 5-account cap (`MaxAccountsReachedError`), session restore, workspace switching, logout, safe account removal with backup. |
| `mode_manager.py` | `ModeManager` / `mode_manager` | `MODE_OFFLINE` / `MODE_ONLINE` state and operational status constants (`STATUS_GUEST`, `STATUS_AUTH_ONLINE`, `STATUS_AUTH_OFFLINE`, `STATUS_SYNC_PENDING`, `STATUS_SYNC_FAILED`, `STATUS_AUTH_EXPIRED`). |
| `exit_manager.py` | `ExitManager` / `exit_manager` | `build_context()`, `plan_exit()` decision matrix, `flush_local_database()` WAL checkpoint. |
| `medicine_service.py` | `MedicineService` | Medicine CRUD, barcode lookup, available stock helper. |
| `inventory_service.py` | `InventoryService` | Aggregated stock view, low/out-of-stock/expired/expiring queries. |
| `expiry_service.py` | `ExpiryService` | Date parsing, `get_days_until_expiry()`, `get_expired_batches()`, `get_expiring_batches()`, `get_expiry_summary()`. |
| `alert_service.py` | `AlertService` | Evaluates 5 alert types (`out_of_stock`, `expired`, `critical_stock`, `near_expiry`, `low_stock`), derives critical limit = `0.5 × minimum_stock`, persists active rows into `inventory_alerts`. |
| `sales_service.py` | `SalesService` | Atomic checkout (`create_sale()`), batch deduction, `sale_items` snapshots, `sale_payments` / `credits`, audit logging, and `sync_queue` enqueueing. |
| `credit_service.py` | `CreditService` | Credit creation, partial payment validation, overdue queries, summary stats. |
| `restock_service.py` | `RestockService` | Restock recommendations & cost estimates. |
| `supplier_service.py` | `SupplierService` | Suppliers CRUD, `auto_generate_purchase_orders()`, `mark_ordered()`, `receive_purchase_order()`. |
| `backup_service.py` | `BackupService` | Online SQLite `.backup()`, `.sha256` sidecar, verification, pre-restore snapshot & restore. |
| `guest_migration_service.py` | `GuestMigrationService` | `inspect_guest_inventory()`, `prepare_migration_plan()`, `execute_guest_migration()` (backs up first; migrates `medicines`, `batches`, `customers`, `suppliers` only). |
| `connectivity.py` | `ConnectivityMonitor` | TCP reachability checks to `firestore.googleapis.com:443`, `identitytoolkit.googleapis.com:443`, `1.1.1.1:53` (2.0s timeout). |
| `sync_service.py` | `OutboxSyncService` / `BranchSyncService` | Transactional outbox push, `documents:commit` stock delta safety, incremental pull (4 collections), exponential backoff, conflict marking, branch snapshot export. |
| `sync_coordinator.py` | `SyncCoordinator` | Qt-timer orchestrator (15s poll, 1.5s debounce, `auto`/`manual` modes, `sync_blocking()`). |
| `desktop_notification_service.py` | `DesktopNotificationService`, `NotificationStateStore` | Windows AppUserModelID + HKCU reg, `QSystemTrayIcon` staggered `deque` queue, per-batch expiry alerts, `desktop_notifications.json` dedup, in-app toast fallback. |
| `email_notification_service.py` | `EmailNotificationService`, `ResendEmailProvider`, `GmailSMTPEmailProvider`, `EmailNotificationStateStore` | Modular `EmailProvider` ABC, async daemon workers, Resend SDK + Gmail SMTP STARTTLS, HTML/plain-text batch tables, `email_notifications.json` dedup + idempotency keys, `email_config.json`. |
| `notification_service.py` | `NotificationService`, `send_smtp_email` | Shared `send_smtp_email()` helper + legacy SMS webhook dispatcher (`notification_logs`). |
| `mobile_bridge.py` | `MobileBridgeService` / `mobile_bridge_service` | Loopback-default `ThreadingHTTPServer` (`:8765`), read-only GET API (`/`, `/api/health`, `/api/inventory`, `/api/alerts`, `/api/sales/summary`, `/api/barcode/<code>`), `X-MediStock-Token`, 120 req/60s rate limit. |

---

## 6. Database Layer (`database/`)

See **Document 5: Database Documentation** for full DDL, tables, FKs, indexes, and triggers.
- `sqlite_manager.py`: shared connection + `RLock()`, `WAL` mode, `PRAGMA foreign_keys = ON`, `transaction()`, `verify_database_integrity()`, `checkpoint_database()`, `migrate_legacy_database_if_needed()`.
- `money.py`: `to_paise()`, `from_paise()`, `mul_paise()` using `Decimal` + `ROUND_HALF_UP`.
- `workspace_events.py`: `sync_inventory_summary()`, `record_stock_movement()`, `record_audit_log()`, `enqueue_sync_event()` (no-op for Guest Mode), listener registries for UI/notification refresh.
- 7 repositories under `database/repositories/`: `MedicineRepository`, `BatchRepository`, `CustomerRepository`, `SalesRepository`, `CreditRepository`, `SupplierRepository`, `InventoryAlertRepository`.

---

## 7. Firebase, Auth & Synchronization Workflows

MediStock calls **Firebase REST APIs directly** via `requests` (no `firebase-admin` or Pyrebase SDK). Project ID: `medistock-8217`.

![Authentication and Multi-Account Flow](../Assets/Diagrams/05_authentication_flow.png)

![Offline-First Sync and Dual-Channel Notification Architecture](../Assets/Diagrams/06_sync_and_notification_flow.png)

### Notable Implementation Details & Gaps
- **`OutboxSyncService.pull_incremental_changes()`:** Pulls `medicines`, `batches`, `customers`, and `suppliers` (`suppliers` is insert-only — existing local suppliers are not updated). Does **not** pull `sales` or `credit_transactions` yet.
- **`BranchSyncService.sync_with_cloud()`:** Attempts to PATCH root `/branch_snapshots/{branch_code}`, which is denied by `firestore.rules` default rule (`allow read, write: if false;`).
- **`BranchSyncService.import_branch_snapshot()`:** Registers/updates the branch row and logs the import without importing snapshot `items` into `medicines`/`batches`.

---

## 8. Notification Architecture (Dual-Channel & Multi-Batch)

- **Shared detection (`AlertService`):** Generates stock keys `{type}:med:{medicine_id}` and independent per-batch expiry keys `{type}:med:{medicine_id}:batch:{batch_id}`.
- **Channel 1 (`DesktopNotificationService`):** Runs in both Guest and authenticated modes. Registers `AppUserModelID = "MediStock.Desktop.App"` + HKCU registry entry. Enqueues popups into a `deque` dispatched by `_tray_dispatch_timer` (`450ms` settle, `3500ms` stagger, `≥5000ms` duration). Expiry alerts always fire individually per batch; stock alerts group when `> 3`.
- **Channel 2 (`EmailNotificationService`):** Runs **only** for authenticated Firebase accounts (Guest Mode raises `ValueError` on config/state paths). Supports `ResendEmailProvider` (official `resend` SDK + idempotency key + `_sdk_lock`) and `GmailSMTPEmailProvider` (`smtplib.SMTP` + `STARTTLS` + Windows Credential Manager App Password). Runs on daemon threads with `_in_flight_keys` duplicate protection.
- **Channel independence:** Separate toggles (`desktop_notifications_enabled`, `email_notifications_enabled`), separate JSON state files (max 200 history entries, atomic `.tmp` + `os.replace`), separate timers, and isolated error handling.

---

## 9. Barcode Scanning (`barcode/scanner.py`)

Exact fallback pipeline inside `BarcodeScannerService.detect_barcodes()`:
1. **`zxing-cpp`** (`try_rotate=True, try_downscale=True, try_invert=True`) on original BGR frame.
2. **OpenCV** (`QRCodeDetector.detectAndDecodeMulti` → `detectAndDecode`; `barcode.BarcodeDetector.detectAndDecodeWithType` → `detectAndDecode`).
3. **CLAHE grayscale preprocessing** (`clipLimit=2.0, tileGridSize=(8, 8)`) → retry **`zxing-cpp`**.
4. **CLAHE grayscale preprocessing** → retry **OpenCV**.

`open_camera_capture()` prefers `cv2.CAP_DSHOW` on Windows (`1280×720`, `BUFFERSIZE=1`). `scan_from_camera()` runs continuously with no default timeout, cancellable via `threading.Event`, releasing capture in `finally`. `generate_ean13()` creates valid `890...` EAN-13 codes. USB scanners work as keyboard-wedge input fed into `lookup_medicine()`.

---

## 10. Analytics, Forecasting & Reports

- **`SalesForecastEngine` (`analytics/forecasting.py`):**
  - `forecast_revenue()`: 6-feature design matrix `[1, t_norm, sin/cos(2πw/7), sin/cos(4πw/7)]`, closed-form Ridge regression (`λ = 1.5`, unpenalized intercept) via `np.linalg.solve()`, blended with EMA (`α = 0.28`), `1.645 * rmse * sqrt(1 + idx * 0.06)` confidence bands.
  - `forecast_medicine_demand()`: exponentially recency-weighted velocity (`exp(-0.07 * age)`), stockout days, reorder target, risk classification (`Critical`, `Warning`, `Healthy`).
- **`compute_financial_analytics()` (`analytics/financial_analytics.py`):** Gross profit, margin %, AOV, cash/credit split, cost/retail valuation, expiry risk value, credit collection rate, top 8 profitable medicines.
- **Reports (`reports/`):**
  - `txt_export.py`: UTF-8 fixed-width ASCII table.
  - `csv_export.py`: `utf-8-sig` (Excel-compatible BOM) CSV.
  - `pdf_export.py`: ReportLab `SimpleDocTemplate`, landscape A4, repeating `#151E30` header, `xml.sax.saxutils.escape`, replaces `₹` with `Rs.`.
  - **No `.xlsx` Excel export exists.**

---

## 11. Configuration, Error Handling & Logging

- `config/settings.py` defines **25 default keys** in `get_default_settings()`. `load_settings()` and `save_settings()` strip `mobile_api_token` and `smtp_password`.
- `_load_external_env()` loads `%LOCALAPPDATA%\MediStock\.env` and `<exe_dir>\.env` when frozen (never inside `_MEIPASS`).
- No module in `config/`, `firebase/`, `services/`, `barcode/`, `analytics/`, or `reports/` uses Python's stdlib `logging`. Instead:
  - Uncaught exceptions append redacted tracebacks to `LOGS_DIR / "medistock_error.log"` (`main.py`).
  - Operational logs reside in SQLite (`notification_logs`, `sync_logs`, `audit_logs`) and per-workspace JSON histories (`desktop_notifications.json`, `email_notifications.json`).

---

## 12. Dependencies & Build / Packaging Pipeline

### `MediStock.spec` + `build_portable.ps1`
- Uses **Python 3.15.3** + **PyInstaller 6.22.3** (`onedir`, `console=False`, `upx=False`, `icon=assets/medistock.ico`).
- Bundles `assets/`, `certifi`, `reportlab`, `zxingcpp`, `cv2` DLLs/XML data, `resend` submodules, hidden imports (`cv2`, `zxingcpp`, `numpy`, `google_auth_oauthlib`, `sqlite3`, `smtplib`, `ssl`, `ctypes.wintypes`, `winreg`, `http.server`, `socketserver`), and **Python 3.15's `abi3t-compat\python3t.dll`** (required by `cryptography._rust`!).
- Excludes `pytest`, `_pytest`, `tkinter`, `IPython`, `jupyter` (and unused `pandas`/`matplotlib`).
- Refuses to bundle `.env` or `\data\`. `build_portable.ps1` runs a post-build forbidden-file scan.
- Output: `dist\MediStock_Portable\` (**290.44 MB**, 272 files).

### `installer/MediStock.iss` + `build_installer.ps1`
- `build_installer.ps1` auto-detects `ISCC.exe` (`-InnoSetupPath`, `PATH`, Uninstall Registry, standard folders for Inno Setup 7/6/5), validates 11 required files, performs a strict forbidden-file check, reads `APP_VERSION` from `config\constants.py`, and compiles `installer\MediStock.iss`.
- Output: `installer_output\MediStock_Setup.exe` (**85.83 MB**, `89,998,574` bytes, Inno Setup 7.1.1, `lzma2/max` solid compression).
- Fixed `AppId={{8C4F2B6A-3E19-4D5A-9C7E-2A8B6F1D4E90}`, per-user default (`PrivilegesRequired=lowest`), `DisableWelcomePage=no`, `DisableProgramGroupPage=yes`, selectable `desktopicon`/`startmenuicon` tasks, `CloseApplications=yes`, `UsePreviousAppDir=yes`, `[Code]` guard blocking installs into `%LOCALAPPDATA%\MediStock`.
