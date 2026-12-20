# MediStock — Database Documentation

**Application:** MediStock — Medical Inventory Management System  
**Schema Version:** `SCHEMA_VERSION = 2` (`config/constants.py`)  
**Document Date:** 20 December 2026  
**Source of Truth:** `database/schema.py`, `database/sqlite_manager.py`, `services/account_manager.py`, `firestore.rules`

---

## 1. Database Architecture & Files

MediStock uses an **offline-first multi-workspace SQLite 3 architecture**. Each workspace has its own isolated SQLite database file, plus a shared metadata registry database tracking registered accounts (up to 5) and last active profile.

### Root Data Directory (`DATA_DIR`)
- **Packaged (frozen `.exe`):** `%LOCALAPPDATA%\MediStock\`
- **Development (`python main.py`):** `<project_root>\data\`

### Exact File Paths
| Database / Directory | Path Pattern | Purpose |
|---|---|---|
| Guest Workspace DB | `DATA_DIR\guest\guest.db` | Permanent offline Guest Mode database |
| Account Workspace DB | `DATA_DIR\accounts\{sanitize_uid(uid)}\account.db` | Isolated per-Firebase-UID database |
| Account Registry DB | `DATA_DIR\metadata\account_registry.db` | Multi-account registry (max 5 in Python) & `app_state` |
| Guest Backups | `DATA_DIR\backups\guest\medistock_*.db` (+ `.sha256`) | Guest SQLite online backups |
| Account Backups | `DATA_DIR\backups\accounts\{sanitize_uid(uid)}\` | Per-account backups + `.sha256` |
| Legacy DB (pre-v2) | `DATA_DIR\medistock.db` | One-time migration source (kept untouched after copy) |
| Legacy Migration Backup | `DATA_DIR\backups\guest\legacy_medistock_backup_{ts}.db` | Safety backup before migrating legacy DB |

`sanitize_uid()` replaces characters outside `[A-Za-z0-9._-]` with `_` and truncates to 128 characters.

### Connection PRAGMAs & Transaction Handling
- **Workspace DB connections (`sqlite_manager.py`):** `threading.RLock()`, `timeout=15`, `check_same_thread=False`, `row_factory = sqlite3.Row`, `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL`.
- **Transactions:** `transaction()` executes `BEGIN IMMEDIATE` (rejects nested transactions with `RuntimeError`), committing on success and rolling back on exception. `checkpoint_database(mode="PASSIVE")` allowlists `{PASSIVE, FULL, RESTART, TRUNCATE}`.
- **Direct connections without WAL/FK PRAGMAs:** `AccountManager._connect_registry()` (`account_registry.db`), `get_pending_sync_count()`, `BackupService`, and read-only snapshot reads in `mobile_bridge.py`.

---

## 2. Entity-Relationship Diagrams

### Part 1: Core Inventory, Sales, Credit & Suppliers (12 Tables, 13 Enforced FKs)
![ER Diagram — Core Commerce Tables](../Assets/Diagrams/03_er_core_commerce.png)

### Part 2: Alerts, Audit, Sync & Account Registry (10 Workspace Tables + 2 Registry Tables, 3 FKs + Logical Refs)
![ER Diagram — Operations, Sync and Account Registry](../Assets/Diagrams/04_er_ops_sync_registry.png)

---

## 3. Workspace Database Schema (`guest.db` / `account.db`)

Totals: **22 physical tables**, **16 enforced foreign keys**, **22 indexes** (14 non-unique + 8 partial unique), **2 immutability triggers**, **3 compatibility views**.

### 3.1 `categories`
| Column | Type | Constraints / Default |
|---|---|---|
| `category_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable (no unique index) |
| `category_name` | `TEXT` | `NOT NULL UNIQUE` |
| `description` | `TEXT` | nullable |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` |
| `created_at` / `updated_at` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |
| `deleted_at` | `TEXT` | nullable |

### 3.2 `medicines`
| Column | Type | Constraints / Default |
|---|---|---|
| `medicine_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable (`idx_medicines_uuid` partial unique) |
| `medicine_name` | `TEXT` | `NOT NULL` |
| `category` | `TEXT` | nullable (plain text, **no FK** to `categories`) |
| `manufacturer`, `description` | `TEXT` | nullable |
| `barcode` | `TEXT` | nullable (`idx_medicines_barcode` partial unique) |
| `unit_name` | `TEXT` | `NOT NULL DEFAULT 'unit'` |
| `pack_name` | `TEXT` | `NOT NULL DEFAULT 'pack'` |
| `units_per_pack` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (units_per_pack > 0)` |
| `minimum_stock` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (minimum_stock >= 0)` |
| `is_active` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))` |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` |
| `last_modified_by`, `deleted_at` | `TEXT` | nullable |
| `created_at` / `updated_at` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |

### 3.3 `batches`
| Column | Type | Constraints / Default |
|---|---|---|
| `batch_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable (`idx_batches_uuid` partial unique) |
| `medicine_id` | `INTEGER` | `NOT NULL FK -> medicines(medicine_id)` |
| `batch_number` | `TEXT` | `NOT NULL`, `UNIQUE (medicine_id, batch_number)` |
| `manufacturing_date`, `received_date` | `TEXT` | nullable |
| `expiry_date` | `TEXT` | `NOT NULL` |
| `purchase_price`, `selling_price` | `REAL` | `NOT NULL CHECK (>= 0)` |
| `purchase_price_paise`, `selling_price_paise` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` |
| `quantity` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (quantity >= 0)` |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` |
| `last_modified_by`, `deleted_at` | `TEXT` | nullable |
| `created_at` / `updated_at` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |

### 3.4 `inventory`
| Column | Type | Constraints / Default |
|---|---|---|
| `inventory_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable |
| `medicine_id` | `INTEGER` | `NOT NULL UNIQUE FK -> medicines(medicine_id)` |
| `available_stock`, `total_stock` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` |
| `updated_at` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |

### 3.5 `customers`
| Column | Type | Constraints / Default |
|---|---|---|
| `customer_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable (`idx_customers_uuid` partial unique) |
| `customer_name` | `TEXT` | `NOT NULL` |
| `phone`, `email`, `address` | `TEXT` | nullable |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` |
| `last_modified_by`, `deleted_at` | `TEXT` | nullable |
| `created_at` / `updated_at` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |

### 3.6 `sales`
| Column | Type | Constraints / Default |
|---|---|---|
| `sale_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable (`idx_sales_uuid` partial unique) |
| `customer_id` | `INTEGER` | nullable `FK -> customers(customer_id) ON DELETE RESTRICT` |
| `payment_type` | `TEXT` | `NOT NULL CHECK (payment_type IN ('cash', 'credit'))` |
| `total_amount`, `total_cost` | `REAL` | `NOT NULL CHECK (>= 0)` |
| `total_profit` | `REAL` | `NOT NULL DEFAULT 0` |
| `total_amount_paise`, `total_cost_paise`, `discount_paise` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` |
| `total_profit_paise` | `INTEGER` | `NOT NULL DEFAULT 0` |
| `credit_due_date`, `notes`, `last_modified_by`, `deleted_at` | `TEXT` | nullable |
| `sale_date`, `updated_at` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` |

### 3.7 `sale_items`
| Column | Type | Constraints / Default |
|---|---|---|
| `sale_item_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable |
| `sale_id` | `INTEGER` | `NOT NULL FK -> sales(sale_id)` |
| `batch_id` | `INTEGER` | `NOT NULL FK -> batches(batch_id) ON DELETE RESTRICT` |
| `medicine_name_snapshot`, `batch_number_snapshot` | `TEXT` | `NOT NULL` |
| `quantity` | `INTEGER` | `NOT NULL CHECK (quantity > 0)` |
| `unit_selling_price`, `unit_cost_price`, `line_total` | `REAL` | `NOT NULL CHECK (>= 0)` |
| `unit_selling_price_paise`, `unit_cost_price_paise`, `line_total_paise` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` |

### 3.8 `sale_payments`
| Column | Type | Constraints / Default |
|---|---|---|
| `payment_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable |
| `sale_id` | `INTEGER` | `NOT NULL FK -> sales(sale_id)` |
| `amount` | `REAL` | `NOT NULL CHECK (amount > 0)` |
| `amount_paise` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (amount_paise >= 0)` |
| `payment_method` | `TEXT` | `NOT NULL` |
| `payment_date` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |
| `reference_number` | `TEXT` | nullable |

### 3.9 `credits`
| Column | Type | Constraints / Default |
|---|---|---|
| `credit_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable (`idx_credits_uuid` partial unique) |
| `sale_id` | `INTEGER` | `NOT NULL UNIQUE FK -> sales(sale_id)` |
| `customer_id` | `INTEGER` | `NOT NULL FK -> customers(customer_id) ON DELETE RESTRICT` |
| `total_amount`, `paid_amount`, `pending_amount` | `REAL` | `NOT NULL CHECK (>= 0)` (`paid` defaults `0`) |
| `total_amount_paise`, `paid_amount_paise`, `pending_amount_paise` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` |
| `due_date`, `last_modified_by`, `deleted_at` | `TEXT` | nullable |
| `status` | `TEXT` | `NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'partial', 'paid'))` |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` |
| `created_at` / `updated_at` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |

### 3.10 `credit_payments`
| Column | Type | Constraints / Default |
|---|---|---|
| `payment_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable |
| `credit_id` | `INTEGER` | `NOT NULL FK -> credits(credit_id) ON DELETE RESTRICT` |
| `amount` | `REAL` | `NOT NULL CHECK (amount > 0)` |
| `amount_paise` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (amount_paise >= 0)` |
| `payment_date` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |
| `payment_method` | `TEXT` | `NOT NULL` |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` |
| `last_modified_by` | `TEXT` | nullable |

### 3.11 `inventory_alerts`
| Column | Type | Constraints / Default |
|---|---|---|
| `alert_id` | `INTEGER` | `PK AUTOINCREMENT` |
| `uuid` | `TEXT` | nullable |
| `medicine_id` | `INTEGER` | `NOT NULL FK -> medicines(medicine_id)` |
| `batch_id` | `INTEGER` | nullable `FK -> batches(batch_id) ON DELETE RESTRICT` |
| `alert_type` | `TEXT` | `NOT NULL` (repo allowlist: `low_stock`, `critical_stock`, `expired`, `near_expiry`, `out_of_stock`; no SQL `CHECK`) |
| `message` | `TEXT` | `NOT NULL` |
| `created_at` | `TEXT` | `DEFAULT CURRENT_TIMESTAMP` |
| `is_active` | `INTEGER` | `NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))` |

### 3.12 `suppliers`, `purchase_orders`, `purchase_order_items`
- **`suppliers`**: `supplier_id` (PK), `uuid` (partial UQ), `supplier_name` (`NOT NULL`), `contact_person`, `phone`, `email`, `address`, `preferred_categories`, `lead_time_days` (`DEFAULT 3 CHECK >= 0`), `is_active` (`0|1`), `version`, `last_modified_by`, `created_at`, `updated_at`, `deleted_at`.
- **`purchase_orders`**: `po_id` (PK), `uuid` (partial UQ), `supplier_id` (`FK -> suppliers ON DELETE RESTRICT`), `status` (`CHECK IN ('draft','ordered','received','cancelled')`), `total_cost` / `total_cost_paise` (`>= 0`), `expected_date`, `notes`, `version`, `last_modified_by`, `created_at`, `updated_at`, `received_at`, `deleted_at`.
- **`purchase_order_items`**: `po_item_id` (PK), `uuid`, `po_id` (`FK -> purchase_orders ON DELETE CASCADE`), `medicine_id` (`FK -> medicines ON DELETE RESTRICT`), `quantity` (`CHECK > 0`), `unit_cost`, `line_total`, `unit_cost_paise`, `line_total_paise` (`>= 0`).

### 3.13 Operational, Logging, Sync & Metadata Tables
- **`branches`**: `branch_id` (PK), `branch_code` (`NOT NULL UNIQUE`), `branch_name` (`NOT NULL`), `location`, `is_current` (`0|1`), `last_synced_at`, `created_at`.
- **`sync_logs`**: `sync_id` (PK), `branch_code` (logical ref, no FK), `direction`, `status`, `records_synced` (`DEFAULT 0`), `details`, `synced_at`.
- **`notification_logs`**: `notification_id` (PK), `channel` (`CHECK IN ('email','sms')`), `recipient`, `subject`, `message`, `status`, `details`, `sent_at`.
- **`stock_movements`**: `movement_id` (PK), `uuid` (`NOT NULL`), `medicine_id` (`FK -> medicines`), `batch_id` (`FK? -> batches ON DELETE RESTRICT`), `movement_type` (`CHECK IN ('initial','sale','purchase','adjustment','expiry_writeoff','sync')`), `quantity_delta`, `balance_after` (`>= 0`), `reference_type`, `reference_uuid`, `notes`, `created_at`.
- **`audit_logs`**: `audit_id` (PK), `uuid` (`NOT NULL`), `account_uid` (`NOT NULL`), `user_identifier`, `operation`, `entity_type`, `entity_id`, `entity_uuid`, `previous_values`, `new_values`, `device_id`, `created_at`. **Protected by immutability triggers:**
  - `trg_audit_logs_no_update` (`BEFORE UPDATE` → `RAISE(ABORT, ...)`)
  - `trg_audit_logs_no_delete` (`BEFORE DELETE` → `RAISE(ABORT, ...)`)
- **`sync_queue`**: `event_id` (PK), `event_uuid` (`NOT NULL UNIQUE`), `account_uid`, `entity_type`, `entity_uuid`, `operation` (`'upsert'|'delete'|'stock_delta'`), `payload_json`, `base_version`, `status` (`'pending'|'synced'|'failed'|'conflict'`), `retry_count`, `next_retry_at`, `last_error`, `created_at`, `synced_at`.
- **`sync_metadata`**: `key` (PK), `value`, `updated_at` (stores `last_pull_at`, `last_synced_at`).
- **`database_metadata`**: `key` (PK), `value`, `updated_at` (stores `schema_version = "2"`, `workspace_uid`).

### 3.14 Compatibility Views
- `credit_transactions` → `SELECT * FROM credits`
- `purchases` → `SELECT * FROM purchase_orders`
- `purchase_items` → `SELECT * FROM purchase_order_items`

---

## 4. Account Registry Database (`metadata\account_registry.db`)

- **`accounts`**: `uid` (PK, raw Firebase UID), `email` (`NOT NULL`), `display_name`, `photo_url`, `provider`, `db_path`, `auth_status` (`DEFAULT 'authenticated'`), `sync_status` (`DEFAULT 'idle'`), `sync_mode` (`DEFAULT 'auto'`), `last_synced_at`, `last_active_at`, `created_at`. *(5-account limit enforced in `AccountManager`, not SQLite.)*
- **`app_state`**: `key` (PK), `value` (stores `'last_active_profile'`).

---

## 5. Complete Index List (22 Indexes in Workspace DB)

| Index Name | Table & Columns | Type |
|---|---|---|
| `idx_medicines_name` | `medicines(medicine_name)` | Non-unique |
| `idx_batches_medicine` | `batches(medicine_id)` | Non-unique |
| `idx_batches_expiry` | `batches(expiry_date)` | Non-unique |
| `idx_sales_date` | `sales(sale_date)` | Non-unique |
| `idx_sales_customer` | `sales(customer_id)` | Non-unique |
| `idx_sale_items_sale` | `sale_items(sale_id)` | Non-unique |
| `idx_payments_sale` | `sale_payments(sale_id)` | Non-unique |
| `idx_credits_customer` | `credits(customer_id)` | Non-unique |
| `idx_credit_payments_credit` | `credit_payments(credit_id)` | Non-unique |
| `idx_inventory_alerts_medicine` | `inventory_alerts(medicine_id)` | Non-unique |
| `idx_inventory_alerts_active` | `inventory_alerts(is_active)` | Non-unique |
| `idx_stock_movements_med` | `stock_movements(medicine_id, created_at)` | Composite |
| `idx_audit_logs_entity` | `audit_logs(account_uid, entity_type, created_at)` | Composite |
| `idx_sync_queue_pending` | `sync_queue(account_uid, status, next_retry_at)` | Composite |
| `idx_medicines_barcode` | `medicines(barcode) WHERE barcode IS NOT NULL AND barcode != ''` | Partial UNIQUE |
| `idx_medicines_uuid` | `medicines(uuid) WHERE uuid IS NOT NULL` | Partial UNIQUE |
| `idx_batches_uuid` | `batches(uuid) WHERE uuid IS NOT NULL` | Partial UNIQUE |
| `idx_customers_uuid` | `customers(uuid) WHERE uuid IS NOT NULL` | Partial UNIQUE |
| `idx_sales_uuid` | `sales(uuid) WHERE uuid IS NOT NULL` | Partial UNIQUE |
| `idx_credits_uuid` | `credits(uuid) WHERE uuid IS NOT NULL` | Partial UNIQUE |
| `idx_suppliers_uuid` | `suppliers(uuid) WHERE uuid IS NOT NULL` | Partial UNIQUE |
| `idx_po_uuid` | `purchase_orders(uuid) WHERE uuid IS NOT NULL` | Partial UNIQUE |

---

## 6. Initialization, Migrations & Backup / Restore

- **Legacy DB file migration (`migrate_legacy_database_if_needed()`):** Runs once when `DATA_DIR\medistock.db` exists and `guest\guest.db` does not. Uses SQLite online `.backup()` to create `backups\guest\legacy_medistock_backup_{ts}.db` first, then copies to `guest\guest.db` (falls back to `shutil.copy2` on `sqlite3.Error`).
- **In-place schema migration (`initialize_schema()`):** Executes **74** `_add_column_if_missing()` tuples across 14 tables inside a single transaction, backfills `updated_at`, backfills integer `*_paise` from legacy `REAL` columns on 6 tables (`batches`, `sales`, `sale_items`, `sale_payments`, `credits`, `credit_payments` — **not** `purchase_orders`/`purchase_order_items`), and assigns `uuid4()` to missing UUIDs on 14 tables. *(No automatic backup runs before in-place `ALTER TABLE` schema migrations.)*
- **`BackupService` safety backups:** `create_backup()` runs `PRAGMA integrity_check`, uses SQLite `.backup()`, and writes a `.sha256` sidecar. Invoked automatically on `pre_guest_migration`, `pre_account_removal`, and `pre_restore`. Note: `verify_backup()` silently skips SHA-256 verification if the `.sha256` sidecar is missing, and `restore_backup()` writes directly via `src_conn.backup(dst_conn)` rather than staging via a temp file + atomic `os.replace`.

## 7. Cloud Firestore Mapping

- Rules (`firestore.rules`, `rules_version = '2'`) protect 13 user-owned subcollections under `/users/{uid}/`: `profile`, `medicines`, `batches`, `inventory`, `suppliers`, `customers`, `sales` (immutable), `purchases`, `purchase_items`, `credit_transactions`, `stock_movements` (immutable), `audit_logs` (immutable), `sync_metadata`. All deletes denied; root catch-all denies everything else.
- Active push: `medicines`, `batches` (+ `stock_delta` atomic commit), `customers`, `suppliers`, `sales`, `credit_transactions`, `purchases`.
- Active pull: `medicines`, `batches`, `customers`, `suppliers` (insert-only). `sales` and `credit_transactions` are not pulled yet.
- Known mismatch: `BranchSyncService.sync_with_cloud()` attempts to write root `/branch_snapshots/{branch_code}`, which `firestore.rules` blocks.
