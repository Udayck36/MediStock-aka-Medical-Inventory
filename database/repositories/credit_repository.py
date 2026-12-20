
# MediStock - Credit Repository

from database.sqlite_manager import (
    execute_query,
    fetch_one,
    fetch_all,
    transaction,
)


class CreditRepository:
    """Handles SQLite operations for customer credits and payments."""

    PAYMENT_STATUSES = {"pending", "partial", "paid"}

    def add_credit(
        self,
        sale_id,
        customer_id,
        total_amount,
        due_date=None,
    ):
        """Create a credit record and return its generated ID."""

        if total_amount <= 0:
            raise ValueError("Credit amount must be greater than zero.")

        cursor = execute_query(
            """
            INSERT INTO credits (
                sale_id,
                customer_id,
                total_amount,
                paid_amount,
                pending_amount,
                due_date,
                status
            )
            VALUES (?, ?, ?, 0, ?, ?, 'pending')
            """,
            (
                sale_id,
                customer_id,
                total_amount,
                total_amount,
                due_date,
            ),
        )

        return cursor.lastrowid

    def get_credit_by_id(self, credit_id):
        """Retrieve a credit using its ID."""

        return fetch_one(
            """
            SELECT *
            FROM credits
            WHERE credit_id = ?
            """,
            (credit_id,),
        )

    def get_all_credits(self):
        """Retrieve all credits, newest first."""

        return fetch_all(
            """
            SELECT *
            FROM credits
            ORDER BY created_at DESC, credit_id DESC
            """
        )

    def get_credits_by_customer(self, customer_id):
        """Retrieve all credits belonging to a customer."""

        return fetch_all(
            """
            SELECT *
            FROM credits
            WHERE customer_id = ?
            ORDER BY created_at DESC
            """,
            (customer_id,),
        )

    def get_pending_credits(self):
        """Retrieve unpaid and partially paid credits."""

        return fetch_all(
            """
            SELECT *
            FROM credits
            WHERE status IN ('pending', 'partial')
            ORDER BY due_date ASC
            """
        )

    def add_credit_payment(
        self,
        credit_id,
        amount,
        payment_method,
    ):
        """Record a payment and update the credit balance atomically."""

        if amount <= 0:
            raise ValueError("Payment amount must be greater than zero.")

        if not payment_method or not payment_method.strip():
            raise ValueError("Payment method is required.")

        with transaction():
            credit = fetch_one(
                """
                SELECT *
                FROM credits
                WHERE credit_id = ?
                """,
                (credit_id,),
            )

            if credit is None:
                raise ValueError("Credit record not found.")

            pending_amount = credit["pending_amount"]

            if amount > pending_amount:
                raise ValueError(
                    "Payment cannot exceed the pending credit amount."
                )

            new_paid_amount = credit["paid_amount"] + amount
            new_pending_amount = pending_amount - amount

            if new_pending_amount == 0:
                new_status = "paid"
            elif new_paid_amount > 0:
                new_status = "partial"
            else:
                new_status = "pending"

            cursor = execute_query(
                """
                INSERT INTO credit_payments (
                    credit_id,
                    amount,
                    payment_method
                )
                VALUES (?, ?, ?)
                """,
                (credit_id, amount, payment_method.strip()),
            )

            execute_query(
                """
                UPDATE credits
                SET paid_amount = ?,
                    pending_amount = ?,
                    status = ?
                WHERE credit_id = ?
                """,
                (
                    new_paid_amount,
                    new_pending_amount,
                    new_status,
                    credit_id,
                ),
            )

            return cursor.lastrowid

    def get_credit_payments(self, credit_id):
        """Retrieve payment history for a credit."""

        return fetch_all(
            """
            SELECT *
            FROM credit_payments
            WHERE credit_id = ?
            ORDER BY payment_date DESC, payment_id DESC
            """,
            (credit_id,),
        )
