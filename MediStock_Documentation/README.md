# MediStock Documentation Suite

Complete, source-verified commercial documentation for **MediStock v1.0.0** — Medical Inventory Management System.

**Single Source of Truth:** Every module name, database table, column, constraint, index, Firestore rule, dependency, packaging script, and test result in this suite was verified directly against the repository source code and executed tests on **20 December 2026**.

---

## Documentation Directory Structure

| # | Document | Editable Source | Printable PDF | Audience |
|---|---|---|---|---|
| 01 | **Project Overview** | [Project_Overview.md](01_Project_Overview/Project_Overview.md) | [Project_Overview.pdf](01_Project_Overview/Project_Overview.pdf) | Stakeholders, Owners, Devs |
| 02 | **Complete User Manual** | [User_Manual.md](02_User_Manual/User_Manual.md) | [User_Manual.pdf](02_User_Manual/User_Manual.pdf) | Medical Store Owners & Staff |
| 03 | **Installation & Deployment Guide** | [Installation_and_Deployment_Guide.md](03_Installation_Guide/Installation_and_Deployment_Guide.md) | [Installation_and_Deployment_Guide.pdf](03_Installation_Guide/Installation_and_Deployment_Guide.pdf) | Store Owners, IT Support |
| 04 | **Technical Documentation** | [Technical_Documentation.md](04_Technical_Documentation/Technical_Documentation.md) | [Technical_Documentation.pdf](04_Technical_Documentation/Technical_Documentation.pdf) | Developers, Architects |
| 05 | **Database Documentation** | [Database_Documentation.md](05_Database_Documentation/Database_Documentation.md) | [Database_Documentation.pdf](05_Database_Documentation/Database_Documentation.pdf) | DBAs, Developers |
| 06 | **Security Documentation** | [Security_Documentation.md](06_Security_Documentation/Security_Documentation.md) | [Security_Documentation.pdf](06_Security_Documentation/Security_Documentation.pdf) | Security Reviewers, IT |
| 07 | **Testing Documentation** | [Testing_Documentation.md](07_Testing_Documentation/Testing_Documentation.md) | [Testing_Documentation.pdf](07_Testing_Documentation/Testing_Documentation.pdf) | QA Engineers, Reviewers |
| 08 | **FAQ and Troubleshooting** | [FAQ_and_Troubleshooting.md](08_FAQ_and_Troubleshooting/FAQ_and_Troubleshooting.md) | [FAQ_and_Troubleshooting.pdf](08_FAQ_and_Troubleshooting/FAQ_and_Troubleshooting.pdf) | End Users, Support |
| 09 | **Release Notes** | [CHANGELOG.md](09_Release_Notes/CHANGELOG.md) | [CHANGELOG.pdf](09_Release_Notes/CHANGELOG.pdf) | All Audiences |

---

## Visual Assets (`Assets/`)

### Real Application Screenshots (`Assets/Screenshots/` — 16 Captures)
All application UI screenshots were captured directly from the live PyQt5 widgets using an isolated temporary database containing **sample demonstration data** (never real user data). The installation wizard screenshot was captured directly from `installer_output\MediStock_Setup.exe`.

- `01_login_screen.png` — Login / Create Account / Google OAuth dialog
- `02_dashboard.png` — Dashboard (Dark / Sage theme)
- `03_inventory.png` — Inventory Management (Medicines & Batches)
- `04_add_medicine_dialog.png` — Add Medicine dialog (with opening batch & pack conversion)
- `05_add_batch_dialog.png` — Add Batch / Restock dialog
- `06_suppliers_po.png` — Suppliers & Auto-PO panel
- `07_sales.png` — Sales & POS Checkout page (with sample item in cart)
- `08_customers.png` — Customers directory
- `09_credit.png` — Credit Management ledger
- `10_analytics_forecast.png` — ML Sales Forecast panel
- `11_reports.png` — Reports preview & TXT/CSV/PDF export controls
- `12_settings_appearance.png` — Settings → Appearance & Core
- `13_settings_notifications.png` — Settings → Email & SMS Alerts (Resend / Gmail SMTP)
- `14_settings_backups_audit.png` — Settings → Backups & Audit
- `15_dashboard_light_theme.png` — Dashboard (Light / Sage theme)
- `16_installation_wizard.png` — Live `MediStock_Setup.exe` Welcome Wizard

### Technical Diagrams (`Assets/Diagrams/` — 6 High-DPI PNGs)
- `01_system_architecture.png` — Layered system architecture
- `02_application_workflow.png` — Startup, modes, daily ops & safe shutdown workflow
- `03_er_core_commerce.png` — ER diagram Part 1: core inventory, sales, credit & suppliers (12 tables, 13 FKs)
- `04_er_ops_sync_registry.png` — ER diagram Part 2: alerts, audit, sync, metadata & `account_registry.db` (12 tables, 4 FKs/logical refs)
- `05_authentication_flow.png` — Firebase Auth, Google OAuth PKCE, Credential Manager & Guest Transition
- `06_sync_and_notification_flow.png` — Transactional outbox sync & independent dual-channel notifications

---

## Documentation Accuracy Checklist

### Verified Features (Confirmed in Source Code & Executed Tests)
- [x] Offline-first SQLite workspace architecture (`guest.db`, `account.db`, `account_registry.db`, `SCHEMA_VERSION = 2`)
- [x] Exact schema: 22 physical tables, 16 enforced FKs, 22 indexes (14 non-unique + 8 partial unique), 2 immutability triggers, 3 compatibility views, 2 registry tables
- [x] Integer paise precision (`database/money.py`), atomic transactions, WAL checkpoint on exit
- [x] 5 + 1 workspace isolation (`MAX_AUTHENTICATED_ACCOUNTS = 5`, permanent local Guest Mode)
- [x] Medicine/batch CRUD, multi-unit pack conversions, EAN-13 generator, soft deactivation, multi-batch independent expiry detection
- [x] Sales checkout (`cash`/`credit`), customer CRUD with unpaid-credit delete guard, partial credit payments (`cash`/`UPI`/`card`/`bank transfer`)
- [x] Barcode pipeline (`zxing-cpp` → OpenCV → CLAHE retries), continuous `QThread` camera, image scan
- [x] Suppliers & Auto-PO generation/ordering/receiving
- [x] Revenue forecasting (`Ridge λ=1.5 + EMA α=0.28`) & financial analytics
- [x] TXT, CSV (`utf-8-sig`), and PDF (ReportLab landscape A4) exports
- [x] Independent dual-channel desktop (AppUserModelID + staggered tray queue) + email (Resend SDK & Gmail SMTP STARTTLS) alerts
- [x] Windows Credential Manager secret storage, `.env` exclusion, secret redaction in logs/UI
- [x] Online SQLite backups + `.sha256` verification + safety snapshots (pre-legacy-migration, pre-guest-migration, pre-account-removal, pre-restore)
- [x] Themes (`dark`, `light`), accents (`sage`, `blue`, `violet`, `amber`), densities (`comfortable`, `compact`)
- [x] Portable build (`290.44 MB`, Python `3.15.3` + `python3t.dll`), Inno Setup installer (`85.83 MB`, wizard verified, upgrade & uninstall data preservation verified)
- [x] `pytest` suite: **114 passed in 41.75s** on Python `3.15.3`
- [x] Zero application source files modified during documentation generation; zero real secrets or credentials included

### Partially Implemented / Partially Verified
- [ ] `OutboxSyncService` pulls 4 of 6 collections (`sales` and `credit_transactions` pushed only; `suppliers` pull is insert-only)
- [ ] `BranchSyncService` cloud push targets root `/branch_snapshots/` (denied by `firestore.rules`); `import_branch_snapshot()` registers branch row only without importing inventory items
- [ ] `GuestMigrationService` migrates `medicines`, `batches`, `customers`, `suppliers` only (excludes `sales`, `credits`, `purchase_orders`)
- [ ] `BackupService.verify_backup()` skips SHA-256 check if `.sha256` sidecar is missing; `restore_backup()` writes directly instead of temp-file + `os.replace`
- [ ] Legacy `NotificationService.send_email()` reads stripped `smtp_password` (active path uses `EmailNotificationService` + Credential Manager)
- [ ] `MobileBridgeService` uses unencrypted HTTP, read-only GET endpoints, and unescaped `innerHTML` in embedded companion JS

### Unverified / Pending Manual Testing
- [ ] Clean Windows 10/11 PC without Python installed (`WindowsSandbox` unavailable on dev host)
- [ ] Live webcam & USB barcode scanner hardware test on the packaged executable
- [ ] Live Firebase Auth, Google OAuth browser flow, Firestore multi-device sync, and emulator rules test
- [ ] Live Gmail SMTP / Resend email delivery & visual Windows 11 toast popup on a target store PC

### Known Limitations
- Excel (`.xlsx`) export is **not implemented**
- Automatic backup retention/pruning is **not implemented**
- Email alerts operate only while MediStock is open
- Executables are unsigned (SmartScreen warning possible); Inno Setup `7.1.1` reports `Non-commercial use only`
- Minor literal `&&` typo in `BackupAuditPanel` `QLabel` titles (visible in screenshot `14_settings_backups_audit.png`)
- `README.md` at repo root lags behind the codebase (lists old `data/backups/{uid}/` path and Python `3.12+`); this documentation suite reflects the actual code
