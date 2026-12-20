# MediStock - Sales Repository

from uuid import uuid4

from database.money import from_paise, to_paise
from database.sqlite_manager import ensure_transaction, execute_query, fetch_all, fetch_one
from database.workspace_events import enqueue_sync_event, get_device_id


class SalesRepository:
    """Handles SQLite database operations for sales and sale items."""

    ALLOWED_PAYMENT_TYPES = {"cash", "credit"}

    def add_sale(
        self,
        payment_type,
        total_amount,
        total_cost=0,
        total_profit=0,
        customer_id=None,
        credit_due_date=None,
        notes=None,
        sale_uuid=None,
        discount_paise=0,
    ):
        """Create a sale and return its generated ID."""
        if payment_type not in self.ALLOWED_PAYMENT_TYPES:
            raise ValueError("Payment type must be cash or credit.")

        amount_paise = to_paise(total_amount)
        cost_paise = to_paise(total_cost)
        profit_paise = to_paise(total_profit)

        if amount_paise < 0 or cost_paise < 0:
            raise ValueError("Sale amounts cannot be negative.")

        doc_uuid = sale_uuid or str(uuid4())
        device = get_device_id()

        with ensure_transaction():
            cursor = execute_query(
                """
                INSERT INTO sales (
                    uuid,
                    customer_id,
                    payment_type,
                    total_amount,
                    total_cost,
                    total_profit,
                    total_amount_paise,
                    total_cost_paise,
                    total_profit_paise,
                    discount_paise,
                    credit_due_date,
                    notes,
                    version,
                    last_modified_by,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                """,
                (
                    doc_uuid,
                    customer_id,
                    payment_type,
                    from_paise(amount_paise),
                    from_paise(cost_paise),
                    from_paise(profit_paise),
                    amount_paise,
                    cost_paise,
                    profit_paise,
                    int(discount_paise),
                    credit_due_date,
                    notes,
                    device,
                ),
            )
            return cursor.lastrowid

    def get_sale_by_id(self, sale_id):
        return fetch_one("SELECT * FROM sales WHERE sale_id = ?", (sale_id,))

    def get_all_sales(self):
        return fetch_all(
            """
            SELECT *
            FROM sales
            WHERE deleted_at IS NULL
            ORDER BY sale_date DESC, sale_id DESC
            """
        )

    def get_sales_by_customer(self, customer_id):
        return fetch_all(
            """
            SELECT *
            FROM sales
            WHERE customer_id = ?
              AND deleted_at IS NULL
            ORDER BY sale_date DESC
            """,
            (customer_id,),
        )

    def get_sales_by_date_range(self, start_date, end_date):
        if not start_date or not end_date:
            raise ValueError("Start date and end date are required.")
        if start_date > end_date:
            raise ValueError("Start date cannot be after end date.")
        return fetch_all(
            """
            SELECT *
            FROM sales
            WHERE deleted_at IS NULL
              AND date(sale_date) >= date(?)
              AND date(sale_date) <= date(?)
            ORDER BY sale_date DESC, sale_id DESC
            """,
            (start_date, end_date),
        )

    def get_sale_items(self, sale_id):
        return fetch_all(
            """
            SELECT *
            FROM sale_items
            WHERE sale_id = ?
            ORDER BY sale_item_id
            """,
            (sale_id,),
        )

    def add_sale_item(
        self,
        sale_id,
        batch_id,
        medicine_name_snapshot,
        batch_number_snapshot,
        quantity,
        unit_selling_price,
        unit_cost_price,
        line_total,
    ):
        """Add an item to an existing sale."""
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
            raise ValueError("Quantity must be a positive integer.")

        if not medicine_name_snapshot or not medicine_name_snapshot.strip():
            raise ValueError("Medicine name snapshot is required.")

        if not batch_number_snapshot or not batch_number_snapshot.strip():
            raise ValueError("Batch number snapshot is required.")

        sell_paise = to_paise(unit_selling_price)
        cost_paise = to_paise(unit_cost_price)
        line_paise = to_paise(line_total)

        if sell_paise < 0 or cost_paise < 0 or line_paise < 0:
            raise ValueError("Sale item prices cannot be negative.")

        item_uuid = str(uuid4())
        cursor = execute_query(
            """
            INSERT INTO sale_items (
                uuid,
                sale_id,
                batch_id,
                medicine_name_snapshot,
                batch_number_snapshot,
                quantity,
                unit_selling_price,
                unit_cost_price,
                line_total,
                unit_selling_price_paise,
                unit_cost_price_paise,
                line_total_paise
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_uuid,
                sale_id,
                batch_id,
                medicine_name_snapshot.strip(),
                batch_number_snapshot.strip(),
                quantity,
                from_paise(sell_paise),
                from_paise(cost_paise),
                from_paise(line_paise),
                sell_paise,
                cost_paise,
                line_paise,
            ),
        )
        return cursor.lastrowid
