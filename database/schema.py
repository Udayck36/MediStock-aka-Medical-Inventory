
# ==========================================
# MediStock - Database Schema
# ==========================================

from database.sqlite_manager import get_database_connection


def initialize_schema():
    """Create all MediStock database tables."""

    connection = get_database_connection()

    schema = """

    -- 1. MEDICINES TABLE
    CREATE TABLE IF NOT EXISTS medicines (
        medicine_id INTEGER PRIMARY KEY AUTOINCREMENT,
        medicine_name TEXT NOT NULL,
        category TEXT,
        manufacturer TEXT,
        description TEXT,
        is_active INTEGER NOT NULL DEFAULT 1
            CHECK (is_active IN (0, 1)),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );


    -- 2. BATCHES TABLE
    CREATE TABLE IF NOT EXISTS batches (
        batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
        medicine_id INTEGER NOT NULL,
        batch_number TEXT NOT NULL,
        expiry_date TEXT NOT NULL,
        received_date TEXT,
        purchase_price REAL NOT NULL CHECK (purchase_price >= 0),
        selling_price REAL NOT NULL CHECK (selling_price >= 0),
        quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,

        FOREIGN KEY (medicine_id)
            REFERENCES medicines(medicine_id),

        UNIQUE (medicine_id, batch_number)
    );


    -- 3. CUSTOMERS TABLE
    CREATE TABLE IF NOT EXISTS customers (
        customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT NOT NULL,
        phone TEXT,
        email TEXT,
        address TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );


    -- 4. SALES TABLE
    CREATE TABLE IF NOT EXISTS sales (
        sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id INTEGER,
        payment_type TEXT NOT NULL
            CHECK (payment_type IN ('cash', 'credit')),
        total_amount REAL NOT NULL CHECK (total_amount >= 0),
        credit_due_date TEXT,
        notes TEXT,
        sale_date TEXT DEFAULT CURRENT_TIMESTAMP,

        FOREIGN KEY (customer_id)
            REFERENCES customers(customer_id)
            ON DELETE RESTRICT
    );


    -- 5. SALE ITEMS TABLE
    CREATE TABLE IF NOT EXISTS sale_items (
        sale_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_id INTEGER NOT NULL,
        batch_id INTEGER NOT NULL,
        medicine_name_snapshot TEXT NOT NULL,
        batch_number_snapshot TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK (quantity > 0),
        unit_selling_price REAL NOT NULL CHECK (unit_selling_price >= 0),
        unit_cost_price REAL NOT NULL CHECK (unit_cost_price >= 0),
        line_total REAL NOT NULL CHECK (line_total >= 0),

        FOREIGN KEY (sale_id)
            REFERENCES sales(sale_id),

        FOREIGN KEY (batch_id)
            REFERENCES batches(batch_id)
            ON DELETE RESTRICT
    );


    -- 6. SALE PAYMENTS TABLE
    CREATE TABLE IF NOT EXISTS sale_payments (
        payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_id INTEGER NOT NULL,
        amount REAL NOT NULL CHECK (amount > 0),
        payment_method TEXT NOT NULL,
        payment_date TEXT DEFAULT CURRENT_TIMESTAMP,
        reference_number TEXT,

        FOREIGN KEY (sale_id)
            REFERENCES sales(sale_id)
    );


    -- DATABASE INDEXES

    CREATE INDEX IF NOT EXISTS idx_medicines_name
        ON medicines(medicine_name);

    CREATE INDEX IF NOT EXISTS idx_batches_medicine
        ON batches(medicine_id);

    CREATE INDEX IF NOT EXISTS idx_batches_expiry
        ON batches(expiry_date);

    CREATE INDEX IF NOT EXISTS idx_sales_date
        ON sales(sale_date);

    CREATE INDEX IF NOT EXISTS idx_sales_customer
        ON sales(customer_id);

    CREATE INDEX IF NOT EXISTS idx_sale_items_sale
        ON sale_items(sale_id);

    CREATE INDEX IF NOT EXISTS idx_payments_sale
        ON sale_payments(sale_id);

    """

    try:
        connection.executescript(schema)
        connection.commit()

        print("MediStock database schema created successfully.")

        return True

    except Exception:
        connection.rollback()
        raise
