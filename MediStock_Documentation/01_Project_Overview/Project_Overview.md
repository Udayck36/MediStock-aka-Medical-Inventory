# MediStock — Project Overview

**Application:** MediStock — Medical Inventory Management System  
**Version:** 1.0.0  
**Document Date:** 20 December 2026  
**Audience:** Stakeholders, Pharmacy Owners, Developers, QA Engineers

---

## 1. Introduction

MediStock is an offline-first Windows desktop application built for pharmacies and medical stores to manage medicine catalogs, multi-unit pack conversions, batch-level expiry tracking, point-of-sale checkout, customers, credit ledgers, suppliers, purchase orders, analytics, demand forecasting, printable reports, backups, and automated desktop/email inventory alerts.

Every daily operational read and write commits atomically to a local **SQLite** database first, so a pharmacy can run without an active internet connection. Authenticated users may optionally connect up to **five independent Firebase accounts** alongside **one permanently available local Guest Mode workspace**, with transactional outbox synchronization to Cloud Firestore.

MediStock is distributed both as a standalone Windows portable folder (`MediStock_Portable`) and as a per-user Windows installer (`MediStock_Setup.exe`), bundling Python **3.15.3**, SQLite, PyQt5, OpenCV, ZXing-C++, ReportLab, Resend, and required runtime DLLs so end users never need to install Python or development packages.

![MediStock Dashboard (Sample Demo Data)](../Assets/Screenshots/02_dashboard.png)

## 2. Problem Statement

Small and mid-sized medical stores commonly face these operational challenges:

- **Manual stock tracking errors:** Paper registers or spreadsheets fail to reflect real-time stock deductions during busy counter sales, causing stockouts or over-ordering.
- **Hidden batch expiry risks:** Tracking only a medicine's total quantity or single earliest expiry date hides near-expiry or already-expired lots sitting behind healthier batches.
- **Internet dependency:** Cloud-only tools halt billing whenever broadband drops or is unstable.
- **Financial rounding mistakes:** Floating-point arithmetic introduces rounding drift across pack-to-tablet pricing, profit margins, and partial credit payments.
- **Account mixing on shared PCs:** Multiple pharmacists or store branches using one desktop risk overwriting each other's inventory or exposing credentials.
- **Complex software setup:** Requiring non-technical store owners to install Python, database servers, or command-line tools blocks adoption.

## 3. Proposed Solution

MediStock solves these challenges through a single cohesive desktop application:

- **Offline-first SQLite core:** Every medicine, batch, sale, credit entry, supplier, and purchase order executes inside local atomic SQLite transactions with Write-Ahead Logging (WAL) and foreign-key enforcement.
- **Independent multi-batch tracking:** Every batch carries its own expiry date, quantity, purchase price, and selling price. `AlertService` evaluates each batch independently so one healthy batch never masks an expiring or expired batch.
- **Integer paise financial precision:** Monetary values are stored in both legacy `REAL` rupee columns and exact integer `*_paise` columns (`₹1.00 = 100 paise`) via `database/money.py` using Python `Decimal` (`ROUND_HALF_UP`).
- **5 + 1 isolated workspaces:** One permanent local Guest Mode workspace (`guest\guest.db`) plus up to five Firebase-authenticated account workspaces (`accounts\{uid}\account.db`), each isolated at the SQLite, backup, notification-state, and Firestore rule levels.
- **Independent dual-channel alerts:** Windows native desktop notifications (for Guest and authenticated users) and asynchronous email alerts via Resend or Gmail SMTP (for authenticated users only) operate independently with persistent deduplication.
- **Zero-prerequisite Windows packaging:** PyInstaller 6.22.3 + Inno Setup 7.1.1 produce a self-contained desktop installer (`MediStock_Setup.exe`, 85.83 MB) storing persistent user data safely outside the program directory at `%LOCALAPPDATA%\MediStock\`.

## 4. Project Objectives

1. Provide reliable offline pharmacy operations (inventory, batch management, billing, credit, reporting, backups).
2. Detect low stock, critical stock, out-of-stock, near-expiry, and expired conditions per medicine and per batch.
3. Prevent silent data loss via atomic transactions, immutable audit logs, verified SQLite backups with SHA-256 checksums, and conflict-aware cloud sync.
4. Protect credentials using Windows Credential Manager (`advapi32.dll`) rather than plaintext SQLite or JSON files.
5. Deliver a clean, responsive PyQt5 interface supporting Dark/Light themes, four accent palettes, and Comfortable/Compact density.
6. Enable one-click Windows installation for non-technical store owners without separate Python or SQLite setup.

## 5. Application Scope

### In Scope (Implemented)
- Standalone Windows desktop GUI (`MainWindow` with 8 workspace pages and sub-tab panels).
- Guest Mode offline workspace and up to 5 Firebase-authenticated workspaces.
- Email/password login, registration, password reset, and Google OAuth 2.0 Desktop flow.
- Medicine CRUD, multi-unit pack conversion (`pack_name` ↔ `unit_name`), EAN-13 generation, and batch/FEFO management.
- Barcode scanning via `zxing-cpp` and OpenCV (webcam DirectShow, image files, and USB keyboard-wedge input).
- Point-of-sale billing (`cash` and `credit`), customer directory, and partial credit payments (`cash`, `UPI`, `card`, `bank transfer`).
- Suppliers directory and automated draft Purchase Order generation and receiving.
- Revenue/demand analytics (`SalesForecastEngine`: Ridge Seasonal Regression + EMA) and financial analytics.
- TXT, CSV (UTF-8 BOM), and PDF (ReportLab landscape A4) report exports.
- Dual-channel desktop + email notifications (Resend SDK and Gmail SMTP STARTTLS) plus optional SMS HTTP webhook.
- Verified online SQLite backups, restore with pre-restore safety snapshot, and immutable audit log.
- Read-only local Mobile App Bridge HTTP server (`127.0.0.1:8765`, `X-MediStock-Token`, rate-limited).
- Standalone portable build (`dist\MediStock_Portable\`) and Inno Setup installer (`installer_output\MediStock_Setup.exe`).

### Partially Implemented / Outside Current Scope
- **Excel (`.xlsx`) export:** Not implemented; reports export to TXT, CSV, and PDF only.
- **Multi-branch cloud snapshot sync & peer import:** Local branch registration and JSON snapshot export work, but `BranchSyncService.sync_with_cloud()` targets root `/branch_snapshots/{branch_code}` (blocked by `firestore.rules`), and `import_branch_snapshot()` registers metadata only without importing snapshot inventory items.
- **Sales & credit cloud pull:** `OutboxSyncService` pushes `sales` and `credit_transactions`, but `pull_incremental_changes()` pulls only `medicines`, `batches`, `customers`, and `suppliers` (insert-only for suppliers).
- **Guest-to-account migration scope:** Migrates `medicines`, `batches`, `customers`, and `suppliers` (creates backups first); does **not** migrate `sales`, `sale_items`, `credits`, `purchase_orders`, or `inventory_alerts`.
- **Automatic backup retention/pruning:** Not implemented; backups accumulate until manually managed.
- **Background email delivery when closed:** Email alerts run only while MediStock is open and running.
- **Clean-machine testing & code signing:** Installer tested on the development Windows PC with isolated `LOCALAPPDATA` and stripped `PATH`; separate clean Windows PC testing and code signing remain pending.

## 6. Target Users

| User Group | How They Use MediStock |
|---|---|
| **Independent Medical Store Owners** | Install `MediStock_Setup.exe`, run entirely offline in Guest Mode or sign in for cloud sync/email alerts, track stock, profit, and expiry risks. |
| **Pharmacy Counter Staff** | Scan medicine barcodes, record cash/credit sales, check batch availability, and monitor low-stock prompts. |
| **Store Managers / Accountants** | Track customer credit balances, record partial payments, generate TXT/CSV/PDF reports, review financial margins, and maintain SQLite backups. |
| **Multi-Account Operators** | Switch cleanly among up to 5 isolated Firebase accounts plus 1 Guest Mode on a single Windows workstation. |
| **Developers & QA Engineers** | Extend modular PyQt5/service/repository layers, deploy `firestore.rules`, run the `pytest` suite, and rebuild portable/installer artifacts. |

## 7. Key Features Summary

| Category | Implemented Capabilities |
|---|---|
| **Inventory & Batches** | Medicine catalog, `pack_name`/`unit_name`/`units_per_pack` conversions, minimum stock limits, EAN-13 generator, soft deactivation, multi-batch tracking, FEFO selection, 6-state Dashboard Stock Health chart. |
| **Barcode Scanning** | `zxing-cpp` primary + OpenCV QR/Barcode fallback + CLAHE contrast enhancement retry; webcam (`QThread` continuous scan), image file scan, USB keyboard-wedge input. |
| **Sales & Credit** | Atomic FIFO/batch deduction, cart quantity reconciliation, cash & credit checkout, customer profiles, credit ledger (`pending`, `partial`, `paid`), partial payments (`cash`, `UPI`, `card`, `bank transfer`). |
| **Suppliers & Auto-PO** | Supplier directory with preferred categories & lead time; automatic draft PO generation for low-stock items; mark ordered; receive & restock directly into batches. |
| **Analytics & Reports** | 7-day Sales Overview chart, Revenue Forecast (Ridge Seasonal Regression + EMA, 1–90 days), per-medicine demand & stockout estimates, financial valuation/expiry-risk analytics, TXT/CSV/PDF exports. |
| **Notifications** | 5 alert types (`out_of_stock`, `expired`, `critical_stock`, `near_expiry`, `low_stock`), independent batch-level expiry detection, Windows tray queue with AppUserModelID, Resend SDK + Gmail SMTP STARTTLS, independent toggles & dedup, optional SMS webhook. |
| **Accounts & Sync** | Permanent Guest Mode + max 5 Firebase accounts, Email/Password & Google OAuth PKCE, Windows Credential Manager tokens, `AUTO SYNC` / `MANUAL` toggle, transactional outbox (`sync_queue`), optimistic concurrency (`updateTime`), intelligent exit handling (`ExitManager`). |
| **Security & Backups** | Per-UID SQLite & Firestore isolation, immutable `audit_logs` triggers, online SQLite `.backup()` with `.sha256` sidecars, pre-restore/pre-migration/pre-removal safety backups, secret redaction, hardened loopback Mobile Bridge. |
| **UI & Themes** | Dark/Light themes, 4 accents (`Sage`, `Ocean blue`, `Soft violet`, `Warm amber`), 2 densities (`Comfortable`, `Compact`), `Ctrl+K` Quick Jump Command Palette, smooth transitions, cursor glow & toast notifications. |

## 8. Technology Stack

Verified directly from `requirements.txt`, source imports, and the Python 3.15.3 build environment:

| Layer | Technology | Bundled / Installed Version |
|---|---|---|
| **Runtime** | Python (64-bit Windows) | `3.15.3` (`python315.dll`, `python3.dll`, `python3t.dll`) |
| **Desktop GUI** | PyQt5 / Qt5 | `PyQt5 5.15.11` (`PyQt5-Qt5 5.15.2`, `PyQt5_sip 12.20.2`) |
| **Local Database** | SQLite 3 (Python stdlib + `sqlite3.dll`) | Bundled with Python 3.15.3 (WAL mode, FK ON) |
| **Cloud Backend** | Firebase Auth REST, Cloud Firestore REST | REST via `requests 2.34.2` (no `firebase-admin` SDK) |
| **Google OAuth** | `google-auth`, `google-auth-oauthlib`, `oauthlib` | `2.63.7` / `1.6.0` / `4.0.1` |
| **Barcode Scanning** | `zxing-cpp`, `opencv-python` (`cv2`), `numpy` | `3.2.2` / `5.1.0.95` / `2.5.5` |
| **PDF & Imaging** | `reportlab`, `pillow` | `5.1.3` / `13.0.0` |
| **Email & TLS** | `resend` SDK, stdlib `smtplib`/`ssl`, `certifi`, `cryptography` | `2.60.0` / `2026.11.20` / `51.0.1` |
| **Configuration** | `python-dotenv` | `1.2.4` |
| **Packaging** | PyInstaller + Inno Setup | `PyInstaller 6.22.3` + `Inno Setup 7.1.1` |
| **Testing** | `pytest` (excluded from release bundle) | `9.2.0` |

> **Note on unused dependencies:** `requirements.txt` also lists `pandas>=2.2.0` and `matplotlib>=3.8.0`, but neither is imported by `main.py` or `analytics/`, so PyInstaller omits them from the standalone bundle to save size.

## 9. System Architecture

MediStock follows a strict four-layer desktop architecture with OS and cloud integrations isolated cleanly on the right-hand boundary.

![MediStock System Architecture](../Assets/Diagrams/01_system_architecture.png)

## 10. Database Architecture Summary

- **Workspace databases:** Each workspace (`guest\guest.db` and `accounts\{uid}\account.db`) uses `SCHEMA_VERSION = 2` with **22 physical tables**, **16 enforced foreign keys**, **22 indexes** (14 non-unique + 8 partial unique), **2 immutability triggers** on `audit_logs`, and **3 compatibility views** (`credit_transactions`, `purchases`, `purchase_items`).
- **Account registry database:** `metadata\account_registry.db` stores **2 tables** (`accounts`, `app_state`) tracking registered Firebase profiles, sync mode, and `last_active_profile`.
- **Storage root:** `%LOCALAPPDATA%\MediStock\` in portable/installed builds, or `<project_root>\data\` during development.

See **Document 5: Database Documentation** for the complete schema and ER diagrams.

## 11. Application Workflow

The diagram below traces execution from launching `MediStock.exe` through session restoration, Guest vs Authenticated mode selection, daily atomic operations, and safe database shutdown via `ExitManager`.

![MediStock Application Workflow](../Assets/Diagrams/02_application_workflow.png)

## 12. Future Scope

Based directly on current code comments, empty placeholder modules, and documented gaps:

1. **Pull `sales` and `credit_transactions` in `OutboxSyncService`**, plus full update/tombstone handling for remote `suppliers`.
2. **Complete `BranchSyncService`:** align cloud path with `firestore.rules` (under `/users/{uid}/...`) and implement inventory item import in `import_branch_snapshot()`.
3. **Extend `GuestMigrationService`:** migrate historical `sales`, `sale_items`, `credits`, `purchase_orders`, and enqueue sync events for migrated `suppliers`.
4. **Add `.xlsx` Excel export** (e.g., via `openpyxl`) alongside TXT, CSV, and PDF.
5. **Move Resend email dispatch to a secure backend proxy** so end users do not need an external `.env` API key.
6. **Add automatic backup retention pruning** and staged temp-file + `os.replace` restore atomicity.
7. **Harden Mobile Bridge:** optional TLS, HTML-escaping in embedded companion JS `renderList()`, and cross-platform OS keyring support beyond Windows.
8. **Code-sign binaries** (`MediStock.exe`, `MediStock_Setup.exe`), review Inno Setup licensing for commercial distribution, and verify on a clean Windows machine without Python.
