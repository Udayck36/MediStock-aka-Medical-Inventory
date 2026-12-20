
# ==========================================
# MediStock - Database Schema
# ==========================================

import sqlite3

from database.sqlite_manager import get_database_connection


def _table_exists(connection, table_name):
    """Check whether a database table exists."""

    result = connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = ?
        """,
        (table_name,)
    ).fetchone()

    return result is not None


def _get_columns(connection, table_name):
    """Return the existing column names of a table."""

    rows = connection.execute(
        f"PRAGMA table_info({table_name})"
    ).fetchall()

    return {row["name"] for row in rows}


def _add_column_if_missing(connection, table_name, column_name, definition):
    """Safely add a column to an existing table."""

    existing_columns = _get_columns(connection, table_name)

    if column_name not in existing_columns:
        connection.execute(
            f"ALTER TABLE {table_name} ADD COLUMN "
            f"{column_name} {definition}"
        )

        print(f"Added column: {table_name}.{column_name}")


def initialize_schema(connection=None):
    """
    Create MediStock tables and migrate existing databases.

    Existing tables and records are preserved.
    """

    if connection is None:
        connection = get_database_connection()

    try:
        # --------------------------------------
        # 1. MEDICINES
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS medicines (
                medicine_id INTEGER PRIMARY KEY AUTOINCREMENT,
                medicine_name TEXT NOT NULL,
                category TEXT,
                manufacturer TEXT,
                description TEXT,
                unit_name TEXT NOT NULL DEFAULT 'unit',
                pack_name TEXT NOT NULL DEFAULT 'pack',
                units_per_pack INTEGER NOT NULL DEFAULT 1
                    CHECK (units_per_pack > 0),

                minimum_stock INTEGER NOT NULL DEFAULT 0
                    CHECK (minimum_stock >= 0),

                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # --------------------------------------
        # 2. BATCHES
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS batches (
                batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
                medicine_id INTEGER NOT NULL,
                batch_number TEXT NOT NULL,
                manufacturing_date TEXT,
                expiry_date TEXT NOT NULL,
                received_date TEXT,

                purchase_price REAL NOT NULL
                    CHECK (purchase_price >= 0),

                selling_price REAL NOT NULL
                    CHECK (selling_price >= 0),

                quantity INTEGER NOT NULL DEFAULT 0
                    CHECK (quantity >= 0),

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (medicine_id)
                    REFERENCES medicines(medicine_id),

                UNIQUE (medicine_id, batch_number)
            )
            """
        )

        # --------------------------------------
        # 3. CUSTOMERS
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS customers (
                customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name TEXT NOT NULL,
                phone TEXT,
                email TEXT,
                address TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # --------------------------------------
        # 4. SALES
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sales (
                sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER,

                payment_type TEXT NOT NULL
                    CHECK (payment_type IN ('cash', 'credit')),

                total_amount REAL NOT NULL
                    CHECK (total_amount >= 0),

                total_cost REAL NOT NULL DEFAULT 0
                    CHECK (total_cost >= 0),

                total_profit REAL NOT NULL DEFAULT 0,

                credit_due_date TEXT,
                notes TEXT,
                sale_date TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (customer_id)
                    REFERENCES customers(customer_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # --------------------------------------
        # 5. SALE ITEMS
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sale_items (
                sale_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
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

                FOREIGN KEY (sale_id)
                    REFERENCES sales(sale_id),

                FOREIGN KEY (batch_id)
                    REFERENCES batches(batch_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # --------------------------------------
        # 6. EXISTING SALE PAYMENTS
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sale_payments (
                payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                sale_id INTEGER NOT NULL,

                amount REAL NOT NULL
                    CHECK (amount > 0),

                payment_method TEXT NOT NULL,
                payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
                reference_number TEXT,

                FOREIGN KEY (sale_id)
                    REFERENCES sales(sale_id)
            )
            """
        )

        # --------------------------------------
        # 7. CREDITS
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS credits (
                credit_id INTEGER PRIMARY KEY AUTOINCREMENT,

                sale_id INTEGER NOT NULL UNIQUE,
                customer_id INTEGER NOT NULL,

                total_amount REAL NOT NULL
                    CHECK (total_amount >= 0),

                paid_amount REAL NOT NULL DEFAULT 0
                    CHECK (paid_amount >= 0),

                pending_amount REAL NOT NULL
                    CHECK (pending_amount >= 0),

                due_date TEXT,

                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (
                        status IN ('pending', 'partial', 'paid')
                    ),

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (sale_id)
                    REFERENCES sales(sale_id),

                FOREIGN KEY (customer_id)
                    REFERENCES customers(customer_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # --------------------------------------
        # 8. CREDIT PAYMENTS
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS credit_payments (
                payment_id INTEGER PRIMARY KEY AUTOINCREMENT,

                credit_id INTEGER NOT NULL,

                amount REAL NOT NULL
                    CHECK (amount > 0),

                payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
                payment_method TEXT NOT NULL,

                FOREIGN KEY (credit_id)
                    REFERENCES credits(credit_id)
                    ON DELETE RESTRICT
            )
            """
        )

        # --------------------------------------
        # 9. INVENTORY ALERTS
        # --------------------------------------

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory_alerts (
                alert_id INTEGER PRIMARY KEY AUTOINCREMENT,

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

        # --------------------------------------
        # 10. MIGRATE EXISTING TABLES
        # --------------------------------------

        _add_column_if_missing(
            connection,
            "medicines",
            "minimum_stock",
            "INTEGER NOT NULL DEFAULT 0 CHECK (minimum_stock >= 0)"
        )

        _add_column_if_missing(
            connection,
            "medicines",
            "updated_at",
            "TEXT"
        )

        _add_column_if_missing(
            connection,
            "medicines",
            "unit_name",
            "TEXT NOT NULL DEFAULT 'unit'"
        )

        _add_column_if_missing(
            connection,
            "medicines",
            "pack_name",
            "TEXT NOT NULL DEFAULT 'pack'"
        )

        _add_column_if_missing(
            connection,
            "medicines",
            "units_per_pack",
            "INTEGER NOT NULL DEFAULT 1 CHECK (units_per_pack > 0)"
        )

        _add_column_if_missing(
            connection,
            "batches",
            "manufacturing_date",
            "TEXT"
        )

        _add_column_if_missing(
            connection,
            "sales",
            "total_cost",
            "REAL NOT NULL DEFAULT 0 CHECK (total_cost >= 0)"
        )

        _add_column_if_missing(
            connection,
            "sales",
            "total_profit",
            "REAL NOT NULL DEFAULT 0"
        )

        # Fill missing timestamps on existing medicine records.
        connection.execute(
            """
            UPDATE medicines
            SET updated_at = COALESCE(created_at, CURRENT_TIMESTAMP)
            WHERE updated_at IS NULL
            """
        )

        # --------------------------------------
        # 11. DATABASE INDEXES
        # --------------------------------------

        indexes = [
            """
            CREATE INDEX IF NOT EXISTS idx_medicines_name
            ON medicines(medicine_name)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_batches_medicine
            ON batches(medicine_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_batches_expiry
            ON batches(expiry_date)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_sales_date
            ON sales(sale_date)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_sales_customer
            ON sales(customer_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_sale_items_sale
            ON sale_items(sale_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_payments_sale
            ON sale_payments(sale_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_credits_customer
            ON credits(customer_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_credit_payments_credit
            ON credit_payments(credit_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_inventory_alerts_medicine
            ON inventory_alerts(medicine_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS idx_inventory_alerts_active
            ON inventory_alerts(is_active)
            """
        ]

        for index_sql in indexes:
            connection.execute(index_sql)

        connection.commit()

        print("MediStock database schema initialized successfully.")

        return True

    except Exception:
        connection.rollback()
        raise
