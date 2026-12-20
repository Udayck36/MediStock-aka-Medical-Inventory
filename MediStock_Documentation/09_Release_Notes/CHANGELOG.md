# MediStock — Changelog / Release Notes

All notable features, packaging milestones, known limitations, and planned improvements for the current release are documented below. No historical release dates or unverified past versions are invented.

---

## [1.0.0] — Current Release

**Release Metadata:**
- **Application Name:** MediStock (`APP_VERSION = "1.0.0"` in `config/constants.py`)
- **Schema Version:** `SCHEMA_VERSION = 2`
- **Build Runtime:** Python `3.15.3` (64-bit Windows), PyInstaller `6.22.3`, Inno Setup `7.1.1`
- **Distribution Artifacts:**
  - Portable folder: `dist\MediStock_Portable\` (`290.44 MB`, 272 files)
  - Windows installer: `installer_output\MediStock_Setup.exe` (`85.83 MB`, `89,998,574` bytes)
- **Persistent User Data Path (Packaged):** `%LOCALAPPDATA%\MediStock\`

### Included Modules & Capabilities

#### Core Inventory & Batch Management
- Offline-first SQLite workspace architecture with WAL mode, `PRAGMA foreign_keys = ON`, `RLock` thread safety, and atomic `BEGIN IMMEDIATE` transactions.
- Exact integer **paise** financial precision (`database/money.py`, `Decimal` `ROUND_HALF_UP`) alongside legacy `REAL` rupee columns.
- Medicine catalog with multi-unit conversions (`unit_name`, `pack_name`, `units_per_pack`), minimum stock thresholds, soft deactivation, and EAN-13 barcode generation (`890...`).
- Independent multi-batch tracking with FEFO selection and 4-card lot intelligence panel (`BATCH ID`, `EXPIRY`, `QUANTITY & UNIT ECONOMICS`, `TRACEABILITY`).
- Suppliers directory and automated draft Purchase Order generation, ordering, and receiving.

#### Sales, Customers & Credit
- Point-of-sale checkout (`cash` and `credit`) with unexpired-stock guard, atomic batch deduction, cart quantity reconciliation, and `sale_items` snapshots.
- Customer directory with unpaid-credit deletion protection.
- Credit ledger (`pending`, `partial`, `paid`) supporting partial payments via `cash`, `UPI`, `card`, or `bank transfer`.

#### Barcode Scanning
- Multi-engine pipeline (`barcode/scanner.py`): `zxing-cpp` primary → OpenCV QR/Barcode fallback → CLAHE contrast-enhanced grayscale retry on both engines.
- Continuous `QThread` webcam scanner (DirectShow on Windows, polygon/corner bracket overlay, 2.0s duplicate cooldown), image file scanning, and USB keyboard-wedge input.

#### Analytics, Forecasting & Reports
- Dashboard featuring 4 clickable KPI cards, 7-day Sales Overview spline chart, 6-category responsive Stock Health donut chart with enlarged legends, Recent Activities, and Order Status invoice viewer.
- Revenue forecast (`SalesForecastEngine`: Ridge Seasonal Regression `λ = 1.5` + EMA `α = 0.28`, confidence bands) and per-medicine demand/stockout estimates.
- Financial analytics (gross profit, margin %, AOV, valuation, expiry risk value, credit collection rate, top 8 profitable medicines).
- Report exports in **TXT**, **CSV** (UTF-8 with BOM), and **PDF** (ReportLab landscape A4).

#### Dual-Channel Notifications & Multi-Batch Alerts
- Five alert types: `out_of_stock`, `expired`, `critical_stock`, `near_expiry`, `low_stock`.
- Independent batch-level expiry detection (`{type}:med:{medicine_id}:batch:{batch_id}`) so healthy batches never mask expiring or expired batches.
- Windows native desktop notifications (`AppUserModelID = "MediStock.Desktop.App"`, HKCU registration, `QSystemTrayIcon` staggered `deque` queue with 3.5s cooldown and ≥5s display duration) for both Guest and authenticated users.
- Asynchronous email alerts for **authenticated users only** with selectable **Resend API** (`.env` credentials, idempotency keys) and **Gmail SMTP** (`smtp.gmail.com:587`, STARTTLS, Google App Password stored in Windows Credential Manager).
- Independent enable/disable toggles, isolated failure handling, persistent deduplication (`desktop_notifications.json`, `email_notifications.json`), and optional legacy SMS HTTP webhook.

#### Multi-Account, Cloud Sync & Security
- Permanent local **Guest Mode** (`guest\guest.db`) + up to **5 Firebase-authenticated accounts** (`accounts\{uid}\account.db`) tracked in `metadata\account_registry.db`.
- Firebase Auth REST (email/password login, register, password reset), Google OAuth 2.0 Desktop PKCE flow, token refresh, and Windows Credential Manager persistence (`advapi32.dll`).
- `GuestTransitionDialog` (Option A: migrate eligible catalog records with backup; Option B: start fresh).
- Transactional outbox (`sync_queue`), `SyncCoordinator` (`AUTO SYNC` / `MANUAL`), optimistic concurrency (`updateTime` precondition + `applied_event_uuids` idempotency), and `ExitManager` safe close/checkpoint flow.
- Immutable `audit_logs` enforced by SQLite `BEFORE UPDATE` / `BEFORE DELETE` triggers.
- Hardened loopback-default Mobile App Bridge (`127.0.0.1:8765`, read-only GET API, `X-MediStock-Token`, constant-time compare, 120 req/60s rate limit).
- Online SQLite backups (`BackupService`) with `.sha256` sidecars and automatic safety snapshots before legacy migration, guest migration, account removal, and restore.

#### UI, Themes & Windows Distribution
- Dark/Light themes, 4 accents (`Sage`, `Ocean blue`, `Soft violet`, `Warm amber`), 2 densities (`Comfortable`, `Compact`), `Ctrl+K` Quick Jump Command Palette, smooth animations, cursor glow, and toast notifications.
- Standalone PyInstaller portable build (including Python `3.15.3` `abi3t-compat\python3t.dll` for `cryptography._rust`).
- Inno Setup `7.1.1` installer (`MediStock_Setup.exe`) with Welcome page (`DisableWelcomePage=no`), user-selectable directory (blocking `%LOCALAPPDATA%\MediStock\`), selectable Desktop & Start Menu shortcuts, Launch checkbox, upgrades (`UsePreviousAppDir=yes`), and uninstaller preserving user data.
- Fixed Guest Mode workspace path display in `Settings → Backups & Audit` to show `%LOCALAPPDATA%\MediStock\guest\guest.db` in packaged builds.

---

### Known Limitations (v1.0.0)

1. **No Excel (`.xlsx`) export** — Reports export to TXT, CSV (Excel-compatible UTF-8 BOM), and PDF only.
2. **Partial cloud pull** — `OutboxSyncService.pull_incremental_changes()` pulls `medicines`, `batches`, `customers`, and `suppliers` (insert-only for suppliers); `sales` and `credit_transactions` are pushed only.
3. **Partial multi-branch sync** — `BranchSyncService.sync_with_cloud()` targets root `/branch_snapshots/{branch_code}` (blocked by `firestore.rules`), and `import_branch_snapshot()` registers branch metadata only without importing inventory items.
4. **Partial guest migration** — Option A migrates `medicines`, `batches`, `customers`, and `suppliers` only (does not migrate `sales`, `sale_items`, `credits`, or `purchase_orders`, and does not enqueue sync events for migrated `suppliers`).
5. **No automatic backup retention pruning** — Old backups accumulate until removed manually.
6. **Emails require MediStock running** — No background Windows service or Firebase Cloud Functions scheduler.
7. **Mobile Bridge HTTP & JS escaping** — Local HTTP (no TLS) and read-only GET endpoints; embedded JS `renderList()` injects fields into `innerHTML` without HTML escaping.
8. **Unsigned executables & Inno Setup 7 license** — `MediStock.exe` and `MediStock_Setup.exe` are unsigned (SmartScreen warning possible). Inno Setup `7.1.1` prints `Non-commercial use only`; check licensing before commercial distribution.
9. **Clean-machine verification pending** — Automated suite (114/114 passed) and live installer/GUI/uninstall tests passed on the development Windows PC with isolated `LOCALAPPDATA`, but separate clean Windows PC testing without Python remains pending.
10. **Minor UI cosmetic issue** — `BackupAuditPanel` titles display literal `&&` in `QLabel` headers (`"Workspace Backups && Integrity Recovery"`, `"Immutable Audit Log && Sync Outbox Status"`).

---

### Planned / Future Improvements

- Complete bidirectional sync for `sales`, `credit_transactions`, and supplier updates/tombstones.
- Align `BranchSyncService` paths under `/users/{uid}/` and import snapshot items into inventory.
- Expand `GuestMigrationService` to include sales/credits/POs if requested.
- Add `.xlsx` Excel export alongside TXT, CSV, and PDF.
- Proxy Resend email delivery through a secure backend service.
- Add backup retention limits and temp-file atomic restore (`os.replace`).
- Escape HTML in Mobile Bridge companion JS and add optional local TLS.
- Obtain Authenticode code signing and complete clean Windows 10/11 PC testing.
