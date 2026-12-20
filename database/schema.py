# ==========================================
# MediStock - Database Schema & Migration
# ==========================================

import sqlite3
from uuid import uuid4

from config.constants import GUEST_UID, SCHEMA_VERSION
from database.sqlite_manager import get_active_workspace_uid, get_database_connection


def _table_exists(connection, table_name):
    """Check whether a database table exists."""
    result = connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = ?
        """,
        (table_name,),
    ).fetchone()
    return result is not None


def _get_columns(connection, table_name):
    """Return the existing column names of a table."""
    rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def _add_column_if_missing(connection, table_name, column_name, definition):
    """Safely add a column to an existing table."""
    existing_columns = _get_columns(connection, table_name)
    if column_name not in existing_columns:
        connection.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
        )


def _backfill_uuids(connection, table_name, pk_col):
    """Assign deterministic-free UUIDv4 values to any existing rows missing uuid."""
    rows = connection.execute(
        f"SELECT {pk_col} FROM {table_name} WHERE uuid IS NULL OR uuid = ''"
    ).fetchall()
    for row in rows:
        connection.execute(
            f"UPDATE {table_name} SET uuid = ? WHERE {pk_col} = ?",
            (str(uuid4()), row[pk_col]),
        )


def initialize_schema(connection=None, workspace_uid=None):
    """
    Create MediStock tables and migrate existing databases safely.

    Existing tables and records are preserved.
    """
    if connection is None:
        connection = get_database_connection()
    effective_uid = workspace_uid or get_active_workspace_uid() or GUEST_UID

    try:
        connection.execute("PRAGMA foreign_keys = ON")

        # 1. CATEGORIES
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS categories (
                category_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                category_name TEXT NOT NULL UNIQUE,
                description TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT
            )
            """
        )

        # 2. MEDICINES
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS medicines (
                medicine_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                medicine_name TEXT NOT NULL,
                category TEXT,
                manufacturer TEXT,
                description TEXT,
                barcode TEXT,
                unit_name TEXT NOT NULL DEFAULT 'unit',
                pack_name TEXT NOT NULL DEFAULT 'pack',
                units_per_pack INTEGER NOT NULL DEFAULT 1
                    CHECK (units_per_pack > 0),
                minimum_stock INTEGER NOT NULL DEFAULT 0
                    CHECK (minimum_stock >= 0),
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT
            )
            """
        )

        # 3. BATCHES
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS batches (
                batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                medicine_id INTEGER NOT NULL,
                batch_number TEXT NOT NULL,
                manufacturing_date TEXT,
                expiry_date TEXT NOT NULL,
                received_date TEXT,
                purchase_price REAL NOT NULL
                    CHECK (purchase_price >= 0),
                selling_price REAL NOT NULL
                    CHECK (selling_price >= 0),
                purchase_price_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (purchase_price_paise >= 0),
                selling_price_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (selling_price_paise >= 0),
                quantity INTEGER NOT NULL DEFAULT 0
                    CHECK (quantity >= 0),
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT,
                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(medicine_id),
                UNIQUE (medicine_id, batch_number)
            )
            """
        )

        # 4. INVENTORY SUMMARY SNAPSHOT
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory (
                inventory_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                medicine_id INTEGER NOT NULL UNIQUE,
                available_stock INTEGER NOT NULL DEFAULT 0
                    CHECK (available_stock >= 0),
                total_stock INTEGER NOT NULL DEFAULT 0
                    CHECK (total_stock >= 0),
                version INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(medicine_id)
            )
            """
        )

        # 5. CUSTOMERS
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS customers (
                customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                customer_name TEXT NOT NULL,
                phone TEXT,
                email TEXT,
                address TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT
            )
            """
        )

        # 6. SALES
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sales (
                sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                customer_id INTEGER,
                payment_type TEXT NOT NULL
                    CHECK (payment_type IN ('cash', 'credit')),
                total_amount REAL NOT NULL
                    CHECK (total_amount >= 0),
                total_cost REAL NOT NULL DEFAULT 0
                    CHECK (total_cost >= 0),
                total_profit REAL NOT NULL DEFAULT 0,
                total_amount_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (total_amount_paise >= 0),
                total_cost_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (total_cost_paise >= 0),
                total_profit_paise INTEGER NOT NULL DEFAULT 0,
                discount_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (discount_paise >= 0),
                credit_due_date TEXT,
                notes TEXT,
                sale_date TEXT DEFAULT CURRENT_TIMESTAMP,
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT,
                FOREIGN KEY (customer_id)
                    REFERENCES customers(customer_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # 7. SALE ITEMS
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sale_items (
                sale_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                sale_id INTEGER NOT NULL,
                batch_id INTEGER NOT NULL,
                medicine_name_snapshot TEXT NOT NULL,
                batch_number_snapshot TEXT NOT NULL,
                quantity INTEGER NOT NULL
                    CHECK (quantity > 0),
                unit_selling_price REAL NOT NULL
                    CHECK (unit_selling_price >= 0),
                unit_cost_price REAL NOT NULL
                    CHECK (unit_cost_price >= 0),
                line_total REAL NOT NULL
                    CHECK (line_total >= 0),
                unit_selling_price_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (unit_selling_price_paise >= 0),
                unit_cost_price_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (unit_cost_price_paise >= 0),
                line_total_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (line_total_paise >= 0),
                FOREIGN KEY (sale_id)
                    REFERENCES sales(sale_id),
                FOREIGN KEY (batch_id)
                    REFERENCES batches(batch_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # 8. SALE PAYMENTS
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sale_payments (
                payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                sale_id INTEGER NOT NULL,
                amount REAL NOT NULL
                    CHECK (amount > 0),
                amount_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (amount_paise >= 0),
                payment_method TEXT NOT NULL,
                payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
                reference_number TEXT,
                FOREIGN KEY (sale_id)
                    REFERENCES sales(sale_id)
            )
            """
        )

        # 9. CREDITS (logical credit_transactions + compatibility alias)
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS credits (
                credit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                sale_id INTEGER NOT NULL UNIQUE,
                customer_id INTEGER NOT NULL,
                total_amount REAL NOT NULL
                    CHECK (total_amount >= 0),
                paid_amount REAL NOT NULL DEFAULT 0
                    CHECK (paid_amount >= 0),
                pending_amount REAL NOT NULL
                    CHECK (pending_amount >= 0),
                total_amount_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (total_amount_paise >= 0),
                paid_amount_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (paid_amount_paise >= 0),
                pending_amount_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (pending_amount_paise >= 0),
                due_date TEXT,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'partial', 'paid')),
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT,
                FOREIGN KEY (sale_id)
                    REFERENCES sales(sale_id),
                FOREIGN KEY (customer_id)
                    REFERENCES customers(customer_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # 10. CREDIT PAYMENTS
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS credit_payments (
                payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                credit_id INTEGER NOT NULL,
                amount REAL NOT NULL
                    CHECK (amount > 0),
                amount_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (amount_paise >= 0),
                payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
                payment_method TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                FOREIGN KEY (credit_id)
                    REFERENCES credits(credit_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # 11. INVENTORY ALERTS
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory_alerts (
                alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                medicine_id INTEGER NOT NULL,
                batch_id INTEGER,
                alert_type TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),
                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(medicine_id),
                FOREIGN KEY (batch_id)
                    REFERENCES batches(batch_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # 12. SUPPLIERS & PURCHASES
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS suppliers (
                supplier_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                supplier_name TEXT NOT NULL,
                contact_person TEXT,
                phone TEXT,
                email TEXT,
                address TEXT,
                preferred_categories TEXT,
                lead_time_days INTEGER NOT NULL DEFAULT 3
                    CHECK (lead_time_days >= 0),
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS purchase_orders (
                po_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                supplier_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'ordered', 'received', 'cancelled')),
                total_cost REAL NOT NULL DEFAULT 0
                    CHECK (total_cost >= 0),
                total_cost_paise INTEGER NOT NULL DEFAULT 0
                    CHECK (total_cost_paise >= 0),
                expected_date TEXT,
                notes TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                received_at TEXT,
                deleted_at TEXT,
                FOREIGN KEY (supplier_id)
                    REFERENCES suppliers(supplier_id)
                    ON DELETE RESTRICT
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS purchase_order_items (
                po_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT,
                po_id INTEGER NOT NULL,
                medicine_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                unit_cost REAL NOT NULL DEFAULT 0 CHECK (unit_cost >= 0),
                line_total REAL NOT NULL DEFAULT 0 CHECK (line_total >= 0),
                unit_cost_paise INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_paise >= 0),
                line_total_paise INTEGER NOT NULL DEFAULT 0 CHECK (line_total_paise >= 0),
                FOREIGN KEY (po_id)
                    REFERENCES purchase_orders(po_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(medicine_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # 13. BRANCHES, SYNC LOGS & NOTIFICATION LOGS
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS branches (
                branch_id INTEGER PRIMARY KEY AUTOINCREMENT,
                branch_code TEXT NOT NULL UNIQUE,
                branch_name TEXT NOT NULL,
                location TEXT,
                is_current INTEGER NOT NULL DEFAULT 0
                    CHECK (is_current IN (0, 1)),
                last_synced_at TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_logs (
                sync_id INTEGER PRIMARY KEY AUTOINCREMENT,
                branch_code TEXT NOT NULL,
                direction TEXT NOT NULL,
                status TEXT NOT NULL,
                records_synced INTEGER NOT NULL DEFAULT 0,
                details TEXT,
                synced_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS notification_logs (
                notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel TEXT NOT NULL CHECK (channel IN ('email', 'sms')),
                recipient TEXT NOT NULL,
                subject TEXT,
                message TEXT NOT NULL,
                status TEXT NOT NULL,
                details TEXT,
                sent_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # 14. STOCK MOVEMENTS, IMMUTABLE AUDIT LOGS, SYNC OUTBOX & METADATA
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS stock_movements (
                movement_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT NOT NULL,
                medicine_id INTEGER NOT NULL,
                batch_id INTEGER,
                movement_type TEXT NOT NULL
                    CHECK (movement_type IN (
                        'initial', 'sale', 'purchase', 'adjustment', 'expiry_writeoff', 'sync'
                    )),
                quantity_delta INTEGER NOT NULL,
                balance_after INTEGER NOT NULL CHECK (balance_after >= 0),
                reference_type TEXT,
                reference_uuid TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (medicine_id) REFERENCES medicines(medicine_id),
                FOREIGN KEY (batch_id) REFERENCES batches(batch_id) ON DELETE RESTRICT
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT NOT NULL,
                account_uid TEXT NOT NULL,
                user_identifier TEXT,
                operation TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                entity_uuid TEXT,
                previous_values TEXT,
                new_values TEXT,
                device_id TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        # Enforce immutability of audit logs at the database level
        connection.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
            BEFORE UPDATE ON audit_logs
            BEGIN
                SELECT RAISE(ABORT, 'Audit logs are immutable and cannot be modified.');
            END
            """
        )
        connection.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
            BEFORE DELETE ON audit_logs
            BEGIN
                SELECT RAISE(ABORT, 'Audit logs are immutable and cannot be deleted.');
            END
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_queue (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_uuid TEXT NOT NULL UNIQUE,
                account_uid TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_uuid TEXT NOT NULL,
                operation TEXT NOT NULL CHECK (operation IN ('upsert', 'delete', 'stock_delta')),
                payload_json TEXT NOT NULL,
                base_version INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'synced', 'failed', 'conflict')),
                retry_count INTEGER NOT NULL DEFAULT 0,
                next_retry_at TEXT,
                last_error TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                synced_at TEXT
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_metadata (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS database_metadata (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # 14b. CUSTOMER FEEDBACK
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS customer_feedback (
                feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid TEXT NOT NULL,
                account_uid TEXT NOT NULL,
                customer_name TEXT,
                contact_number TEXT,
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                category TEXT NOT NULL CHECK (category IN (
                    'Product Availability',
                    'Billing Experience',
                    'Staff Behaviour',
                    'Service Quality',
                    'Overall Experience',
                    'Other'
                )),
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'New'
                    CHECK (status IN ('New', 'Reviewed', 'Resolved')),
                version INTEGER NOT NULL DEFAULT 1,
                last_modified_by TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                deleted_at TEXT
            )
            """
        )

        # 15. MIGRATE EXISTING TABLES SAFELY
        migrations = [
            ("categories", "uuid", "TEXT"),
            ("categories", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("categories", "updated_at", "TEXT"),
            ("categories", "deleted_at", "TEXT"),

            ("medicines", "minimum_stock", "INTEGER NOT NULL DEFAULT 0 CHECK (minimum_stock >= 0)"),
            ("medicines", "updated_at", "TEXT"),
            ("medicines", "unit_name", "TEXT NOT NULL DEFAULT 'unit'"),
            ("medicines", "pack_name", "TEXT NOT NULL DEFAULT 'pack'"),
            ("medicines", "units_per_pack", "INTEGER NOT NULL DEFAULT 1 CHECK (units_per_pack > 0)"),
            ("medicines", "barcode", "TEXT"),
            ("medicines", "uuid", "TEXT"),
            ("medicines", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("medicines", "last_modified_by", "TEXT"),
            ("medicines", "deleted_at", "TEXT"),

            ("batches", "manufacturing_date", "TEXT"),
            ("batches", "uuid", "TEXT"),
            ("batches", "purchase_price_paise", "INTEGER NOT NULL DEFAULT 0 CHECK (purchase_price_paise >= 0)"),
            ("batches", "selling_price_paise", "INTEGER NOT NULL DEFAULT 0 CHECK (selling_price_paise >= 0)"),
            ("batches", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("batches", "last_modified_by", "TEXT"),
            ("batches", "updated_at", "TEXT"),
            ("batches", "deleted_at", "TEXT"),

            ("inventory", "uuid", "TEXT"),
            ("inventory", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("inventory", "updated_at", "TEXT"),

            ("customers", "uuid", "TEXT"),
            ("customers", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("customers", "last_modified_by", "TEXT"),
            ("customers", "updated_at", "TEXT"),
            ("customers", "deleted_at", "TEXT"),

            ("sales", "total_cost", "REAL NOT NULL DEFAULT 0 CHECK (total_cost >= 0)"),
            ("sales", "total_profit", "REAL NOT NULL DEFAULT 0"),
            ("sales", "uuid", "TEXT"),
            ("sales", "total_amount_paise", "INTEGER NOT NULL DEFAULT 0 CHECK (total_amount_paise >= 0)"),
            ("sales", "total_cost_paise", "INTEGER NOT NULL DEFAULT 0 CHECK (total_cost_paise >= 0)"),
            ("sales", "total_profit_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("sales", "discount_paise", "INTEGER NOT NULL DEFAULT 0 CHECK (discount_paise >= 0)"),
            ("sales", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("sales", "last_modified_by", "TEXT"),
            ("sales", "updated_at", "TEXT"),
            ("sales", "deleted_at", "TEXT"),

            ("sale_items", "uuid", "TEXT"),
            ("sale_items", "unit_selling_price_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("sale_items", "unit_cost_price_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("sale_items", "line_total_paise", "INTEGER NOT NULL DEFAULT 0"),

            ("sale_payments", "uuid", "TEXT"),
            ("sale_payments", "amount_paise", "INTEGER NOT NULL DEFAULT 0"),

            ("credits", "uuid", "TEXT"),
            ("credits", "total_amount_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("credits", "paid_amount_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("credits", "pending_amount_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("credits", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("credits", "last_modified_by", "TEXT"),
            ("credits", "updated_at", "TEXT"),
            ("credits", "deleted_at", "TEXT"),

            ("credit_payments", "uuid", "TEXT"),
            ("credit_payments", "amount_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("credit_payments", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("credit_payments", "last_modified_by", "TEXT"),

            ("inventory_alerts", "uuid", "TEXT"),

            ("suppliers", "uuid", "TEXT"),
            ("suppliers", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("suppliers", "last_modified_by", "TEXT"),
            ("suppliers", "updated_at", "TEXT"),
            ("suppliers", "deleted_at", "TEXT"),

            ("purchase_orders", "uuid", "TEXT"),
            ("purchase_orders", "total_cost_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("purchase_orders", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("purchase_orders", "last_modified_by", "TEXT"),
            ("purchase_orders", "updated_at", "TEXT"),
            ("purchase_orders", "deleted_at", "TEXT"),

            ("purchase_order_items", "uuid", "TEXT"),
            ("purchase_order_items", "unit_cost_paise", "INTEGER NOT NULL DEFAULT 0"),
            ("purchase_order_items", "line_total_paise", "INTEGER NOT NULL DEFAULT 0"),
        ]
        for tbl, col, defn in migrations:
            _add_column_if_missing(connection, tbl, col, defn)

        # Backfill timestamps, UUIDs, and integer paise on existing legacy rows
        connection.execute(
            "UPDATE categories SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"
        )
        connection.execute(
            "UPDATE medicines SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"
        )
        connection.execute(
            "UPDATE batches SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"
        )
        connection.execute(
            "UPDATE inventory SET updated_at = CURRENT_TIMESTAMP WHERE updated_at IS NULL"
        )
        connection.execute(
            "UPDATE customers SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"
        )
        connection.execute(
            "UPDATE sales SET updated_at = COALESCE(sale_date, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"
        )
        connection.execute(
            "UPDATE credits SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"
        )
        connection.execute(
            "UPDATE suppliers SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"
        )
        connection.execute(
            "UPDATE purchase_orders SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE updated_at IS NULL"
        )

        connection.execute(
            """
            UPDATE batches
            SET purchase_price_paise = CAST(ROUND(purchase_price * 100) AS INTEGER),
                selling_price_paise = CAST(ROUND(selling_price * 100) AS INTEGER)
            WHERE purchase_price_paise = 0 AND selling_price_paise = 0
              AND (purchase_price > 0 OR selling_price > 0)
            """
        )
        connection.execute(
            """
            UPDATE sales
            SET total_amount_paise = CAST(ROUND(total_amount * 100) AS INTEGER),
                total_cost_paise = CAST(ROUND(total_cost * 100) AS INTEGER),
                total_profit_paise = CAST(ROUND(total_profit * 100) AS INTEGER)
            WHERE total_amount_paise = 0 AND total_amount > 0
            """
        )
        connection.execute(
            """
            UPDATE sale_items
            SET unit_selling_price_paise = CAST(ROUND(unit_selling_price * 100) AS INTEGER),
                unit_cost_price_paise = CAST(ROUND(unit_cost_price * 100) AS INTEGER),
                line_total_paise = CAST(ROUND(line_total * 100) AS INTEGER)
            WHERE line_total_paise = 0 AND line_total > 0
            """
        )
        connection.execute(
            """
            UPDATE sale_payments
            SET amount_paise = CAST(ROUND(amount * 100) AS INTEGER)
            WHERE amount_paise = 0 AND amount > 0
            """
        )
        connection.execute(
            """
            UPDATE credits
            SET total_amount_paise = CAST(ROUND(total_amount * 100) AS INTEGER),
                paid_amount_paise = CAST(ROUND(paid_amount * 100) AS INTEGER),
                pending_amount_paise = CAST(ROUND(pending_amount * 100) AS INTEGER)
            WHERE total_amount_paise = 0 AND total_amount > 0
            """
        )
        connection.execute(
            """
            UPDATE credit_payments
            SET amount_paise = CAST(ROUND(amount * 100) AS INTEGER)
            WHERE amount_paise = 0 AND amount > 0
            """
        )

        for tbl, pk in (
            ("categories", "category_id"),
            ("medicines", "medicine_id"),
            ("batches", "batch_id"),
            ("inventory", "inventory_id"),
            ("customers", "customer_id"),
            ("sales", "sale_id"),
            ("sale_items", "sale_item_id"),
            ("sale_payments", "payment_id"),
            ("credits", "credit_id"),
            ("credit_payments", "payment_id"),
            ("inventory_alerts", "alert_id"),
            ("suppliers", "supplier_id"),
            ("purchase_orders", "po_id"),
            ("purchase_order_items", "po_item_id"),
        ):
            _backfill_uuids(connection, tbl, pk)

        # Compatibility views matching logical entity names
        connection.execute(
            "CREATE VIEW IF NOT EXISTS credit_transactions AS SELECT * FROM credits"
        )
        connection.execute(
            "CREATE VIEW IF NOT EXISTS purchases AS SELECT * FROM purchase_orders"
        )
        connection.execute(
            "CREATE VIEW IF NOT EXISTS purchase_items AS SELECT * FROM purchase_order_items"
        )

        # Record database metadata
        for key, value in (
            ("schema_version", str(SCHEMA_VERSION)),
            ("workspace_uid", str(effective_uid)),
        ):
            connection.execute(
                """
                INSERT INTO database_metadata (key, value, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
                """,
                (key, value),
            )

        # 16. INDEXES
        indexes = [
            "CREATE INDEX IF NOT EXISTS idx_medicines_name ON medicines(medicine_name)",
            "CREATE INDEX IF NOT EXISTS idx_batches_medicine ON batches(medicine_id)",
            "CREATE INDEX IF NOT EXISTS idx_batches_expiry ON batches(expiry_date)",
            "CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(sale_date)",
            "CREATE INDEX IF NOT EXISTS idx_sales_customer ON sales(customer_id)",
            "CREATE INDEX IF NOT EXISTS idx_sale_items_sale ON sale_items(sale_id)",
            "CREATE INDEX IF NOT EXISTS idx_payments_sale ON sale_payments(sale_id)",
            "CREATE INDEX IF NOT EXISTS idx_credits_customer ON credits(customer_id)",
            "CREATE INDEX IF NOT EXISTS idx_credit_payments_credit ON credit_payments(credit_id)",
            "CREATE INDEX IF NOT EXISTS idx_inventory_alerts_medicine ON inventory_alerts(medicine_id)",
            "CREATE INDEX IF NOT EXISTS idx_inventory_alerts_active ON inventory_alerts(is_active)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_medicines_barcode ON medicines(barcode) WHERE barcode IS NOT NULL AND barcode != ''",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_medicines_uuid ON medicines(uuid) WHERE uuid IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_batches_uuid ON batches(uuid) WHERE uuid IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_customers_uuid ON customers(uuid) WHERE uuid IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_sales_uuid ON sales(uuid) WHERE uuid IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_credits_uuid ON credits(uuid) WHERE uuid IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_suppliers_uuid ON suppliers(uuid) WHERE uuid IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_po_uuid ON purchase_orders(uuid) WHERE uuid IS NOT NULL",
            "CREATE INDEX IF NOT EXISTS idx_stock_movements_med ON stock_movements(medicine_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_audit_logs_entity ON audit_logs(account_uid, entity_type, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_sync_queue_pending ON sync_queue(account_uid, status, next_retry_at)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_feedback_uuid ON customer_feedback(uuid) WHERE uuid IS NOT NULL",
            "CREATE INDEX IF NOT EXISTS idx_feedback_account_created ON customer_feedback(account_uid, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_feedback_filter ON customer_feedback(rating, category, status)",
        ]
        for index_sql in indexes:
            connection.execute(index_sql)

        connection.commit()
        print("MediStock database schema initialized successfully.")
        return True

    except Exception:
        connection.rollback()
        raise
