# ==========================================
# MediStock - Batch Repository
# ==========================================

from database.sqlite_manager import (
    execute_query,
    fetch_one,
    fetch_all
)


class BatchRepository:
    """Handle database operations related to medicine batches."""

    def add_batch(
        self,
        medicine_id,
        batch_number,
        expiry_date,
        purchase_price,
        selling_price,
        quantity=0,
        manufacturing_date=None,
        received_date=None
    ):
        """Add a new batch for an existing medicine."""

        if not isinstance(batch_number, str) or not batch_number.strip():
            raise ValueError("Batch number cannot be empty.")

        if not isinstance(expiry_date, str) or not expiry_date.strip():
            raise ValueError("Expiry date cannot be empty.")

        if purchase_price < 0 or selling_price < 0:
            raise ValueError("Prices cannot be negative.")

        if type(quantity) is not int or quantity < 0:
            raise ValueError("Quantity must be a non-negative integer.")

        if selling_price < purchase_price:
            raise ValueError(
                "Selling price cannot be less than purchase price."
            )

        cursor = execute_query(
            """
            INSERT INTO batches (
                medicine_id,
                batch_number,
                manufacturing_date,
                expiry_date,
                received_date,
                purchase_price,
                selling_price,
                quantity
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                medicine_id,
                batch_number.strip(),
                manufacturing_date,
                expiry_date.strip(),
                received_date,
                purchase_price,
                selling_price,
                quantity
            )
        )

        return cursor.lastrowid

    def get_all_batches(self):
        """Retrieve all batches with their medicine names."""

        return fetch_all(
            """
            SELECT
                b.*,
                m.medicine_name,
                m.unit_name,
                m.pack_name,
                m.units_per_pack
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            ORDER BY b.created_at DESC
            """
        )

    def get_batch_by_id(self, batch_id):
        """Retrieve a batch using its ID."""

        return fetch_one(
            """
            SELECT
                b.*,
                m.medicine_name,
                m.unit_name,
                m.pack_name,
                m.units_per_pack
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            WHERE b.batch_id = ?
            """,
            (batch_id,)
        )

    def get_batches_by_medicine(self, medicine_id):
        """Retrieve all batches belonging to a medicine."""

        return fetch_all(
            """
            SELECT *
            FROM batches
            WHERE medicine_id = ?
            ORDER BY expiry_date ASC
            """,
            (medicine_id,)
        )

    def search_batches(self, search_term):
        """Search batches using batch number or medicine name."""

        if not isinstance(search_term, str):
            raise ValueError("Search term must be text.")

        search_pattern = f"%{search_term.strip()}%"

        return fetch_all(
            """
            SELECT
                b.*,
                m.medicine_name,
                m.unit_name,
                m.pack_name,
                m.units_per_pack
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            WHERE b.batch_number LIKE ?
               OR m.medicine_name LIKE ?
            ORDER BY b.created_at DESC
            """,
            (search_pattern, search_pattern)
        )

    def update_batch(self, batch_id, **updates):
        """Update selected batch details."""

        allowed_fields = {
            "batch_number",
            "manufacturing_date",
            "expiry_date",
            "received_date",
            "purchase_price",
            "selling_price",
            "quantity"
        }

        if not updates:
            raise ValueError("No batch details provided for updating.")

        invalid_fields = set(updates) - allowed_fields

        if invalid_fields:
            raise ValueError(
                f"Invalid batch fields: {', '.join(sorted(invalid_fields))}"
            )

        if "batch_number" in updates:
            number = updates["batch_number"]

            if not isinstance(number, str) or not number.strip():
                raise ValueError("Batch number cannot be empty.")

            updates["batch_number"] = number.strip()

        if "expiry_date" in updates:
            expiry = updates["expiry_date"]

            if not isinstance(expiry, str) or not expiry.strip():
                raise ValueError("Expiry date cannot be empty.")

            updates["expiry_date"] = expiry.strip()

        if "quantity" in updates:
            quantity = updates["quantity"]

            if type(quantity) is not int or quantity < 0:
                raise ValueError(
                    "Quantity must be a non-negative integer."
                )

        for field in ("purchase_price", "selling_price"):
            if field in updates:
                price = updates[field]

                if isinstance(price, bool) or not isinstance(price, (int, float)):
                    raise ValueError(f"{field} must be a number.")

                if price < 0:
                    raise ValueError(f"{field} cannot be negative.")

        current_batch = self.get_batch_by_id(batch_id)

        if current_batch is None:
            return 0

        purchase_price = updates.get(
            "purchase_price",
            current_batch["purchase_price"]
        )

        selling_price = updates.get(
            "selling_price",
            current_batch["selling_price"]
        )

        if selling_price < purchase_price:
            raise ValueError(
                "Selling price cannot be less than purchase price."
            )

        set_clause = ", ".join(
            f"{field} = ?" for field in updates
        )

        values = list(updates.values())
        values.append(batch_id)

        cursor = execute_query(
            f"""
            UPDATE batches
            SET {set_clause}
            WHERE batch_id = ?
            """,
            tuple(values)
        )

        return cursor.rowcount

    def get_expired_batches(self):
        """Retrieve batches whose expiry date is before today."""

        return fetch_all(
            """
            SELECT
                b.*,
                m.medicine_name
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            WHERE date(b.expiry_date) < date('now', 'localtime')
              AND b.quantity > 0
            ORDER BY b.expiry_date ASC
            """
        )

    def get_expiring_batches(self, days=30):
        """Retrieve batches expiring within the specified number of days."""

        if type(days) is not int or days < 0:
            raise ValueError("Days must be a non-negative integer.")

        return fetch_all(
            """
            SELECT
                b.*,
                m.medicine_name
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            WHERE date(b.expiry_date) >= date('now', 'localtime')
              AND date(b.expiry_date) <= date(
                  'now',
                  'localtime',
                  ?
              )
              AND b.quantity > 0
            ORDER BY b.expiry_date ASC
            """,
            (f"+{days} days",)
        )

    def get_available_stock(self, medicine_id):
        """Calculate sellable stock, excluding expired batches."""

        result = fetch_one(
            """
            SELECT COALESCE(SUM(quantity), 0) AS available_quantity
            FROM batches
            WHERE medicine_id = ?
              AND quantity > 0
              AND date(expiry_date) >= date('now', 'localtime')
            """,
            (medicine_id,)
        )

        return result["available_quantity"]
    def deduct_stock(self, batch_id, quantity):
        """Safely deduct stock from a non-expired batch."""

        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Quantity must be a positive integer.")

        cursor = execute_query(
            """
            UPDATE batches
            SET quantity = quantity - ?
            WHERE batch_id = ?
              AND quantity >= ?
              AND date(expiry_date) >= date('now', 'localtime')
            """,
            (quantity, batch_id, quantity)
        )

        if cursor.rowcount == 0:
            raise ValueError(
                "Insufficient stock, expired batch, or batch not found."
            )

        return True
