# MediStock - Sales Repository

from database.sqlite_manager import execute_query, fetch_one, fetch_all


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
    ):
        """Create a sale and return its generated ID."""

        if payment_type not in self.ALLOWED_PAYMENT_TYPES:
            raise ValueError("Payment type must be cash or credit.")

        if total_amount < 0 or total_cost < 0:
            raise ValueError("Sale amounts cannot be negative.")

        cursor = execute_query(
            """
            INSERT INTO sales (
                customer_id,
                payment_type,
                total_amount,
                total_cost,
                total_profit,
                credit_due_date,
                notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                customer_id,
                payment_type,
                total_amount,
                total_cost,
                total_profit,
                credit_due_date,
                notes,
            ),
        )

        return cursor.lastrowid

    def get_sale_by_id(self, sale_id):
        """Retrieve a sale using its ID."""

        return fetch_one(
            """
            SELECT *
            FROM sales
            WHERE sale_id = ?
            """,
            (sale_id,),
        )

    def get_all_sales(self):
        """Retrieve all sales, newest first."""

        return fetch_all(
            """
            SELECT *
            FROM sales
            ORDER BY sale_date DESC, sale_id DESC
            """
        )

    def get_sales_by_customer(self, customer_id):
        """Retrieve all sales belonging to a customer."""

        return fetch_all(
            """
            SELECT *
            FROM sales
            WHERE customer_id = ?
            ORDER BY sale_date DESC
            """,
            (customer_id,),
        )

    def get_sales_by_date_range(self, start_date, end_date):
        """Retrieve sales between two dates."""

        if not start_date or not end_date:
            raise ValueError("Start date and end date are required.")

        if start_date > end_date:
            raise ValueError("Start date cannot be after end date.")

        return fetch_all(
            """
            SELECT *
            FROM sales
            WHERE sale_date >= ?
              AND sale_date <= ?
            ORDER BY sale_date DESC
            """,
            (start_date, end_date),
        )

    def get_sale_items(self, sale_id):
        """Retrieve all items belonging to a particular sale."""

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

        if unit_selling_price < 0 or unit_cost_price < 0 or line_total < 0:
            raise ValueError("Sale item prices cannot be negative.")

        cursor = execute_query(
            """
            INSERT INTO sale_items (
                sale_id,
                batch_id,
                medicine_name_snapshot,
                batch_number_snapshot,
                quantity,
                unit_selling_price,
                unit_cost_price,
                line_total
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sale_id,
                batch_id,
                medicine_name_snapshot.strip(),
                batch_number_snapshot.strip(),
                quantity,
                unit_selling_price,
                unit_cost_price,
                line_total,
            ),
        )

        return cursor.lastrowid
