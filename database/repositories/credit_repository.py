# MediStock - Credit Repository

from uuid import uuid4

from database.money import from_paise, to_paise
from database.sqlite_manager import ensure_transaction, execute_query, fetch_all, fetch_one
from database.workspace_events import enqueue_sync_event, get_device_id, record_audit_log


class CreditRepository:
    """Handles SQLite operations for customer credits and payments with paise precision."""

    PAYMENT_STATUSES = {"pending", "partial", "paid"}

    def add_credit(
        self,
        sale_id,
        customer_id,
        total_amount,
        due_date=None,
    ):
        """Create a credit record and return its generated ID."""
        total_paise = to_paise(total_amount)
        if total_paise <= 0:
            raise ValueError("Credit amount must be greater than zero.")

        credit_uuid = str(uuid4())
        total_val = from_paise(total_paise)
        device = get_device_id()

        with ensure_transaction():
            cursor = execute_query(
                """
                INSERT INTO credits (
                    uuid,
                    sale_id,
                    customer_id,
                    total_amount,
                    paid_amount,
                    pending_amount,
                    total_amount_paise,
                    paid_amount_paise,
                    pending_amount_paise,
                    due_date,
                    status,
                    version,
                    last_modified_by,
                    updated_at
                )
                VALUES (?, ?, ?, ?, 0, ?, ?, 0, ?, ?, 'pending', 1, ?, CURRENT_TIMESTAMP)
                """,
                (
                    credit_uuid,
                    sale_id,
                    customer_id,
                    total_val,
                    total_val,
                    total_paise,
                    total_paise,
                    due_date,
                    device,
                ),
            )
            credit_id = cursor.lastrowid
            payload = {
                "document_id": credit_uuid,
                "sale_id": sale_id,
                "customer_id": customer_id,
                "total_amount": total_val,
                "total_amount_paise": total_paise,
                "paid_amount": 0.0,
                "paid_amount_paise": 0,
                "pending_amount": total_val,
                "pending_amount_paise": total_paise,
                "due_date": due_date,
                "status": "pending",
                "version": 1,
            }
            record_audit_log("create", "credit", credit_id, credit_uuid, None, payload)
            enqueue_sync_event("credit_transactions", credit_uuid, "upsert", payload, base_version=1)
            return credit_id

    def get_credit_by_id(self, credit_id):
        return fetch_one("SELECT * FROM credits WHERE credit_id = ?", (credit_id,))

    def get_all_credits(self):
        return fetch_all(
            """
            SELECT *
            FROM credits
            WHERE deleted_at IS NULL
            ORDER BY created_at DESC, credit_id DESC
            """
        )

    def get_credits_by_customer(self, customer_id):
        return fetch_all(
            """
            SELECT *
            FROM credits
            WHERE customer_id = ?
              AND deleted_at IS NULL
            ORDER BY created_at DESC
            """,
            (customer_id,),
        )

    def get_pending_credits(self):
        return fetch_all(
            """
            SELECT *
            FROM credits
            WHERE status IN ('pending', 'partial')
              AND deleted_at IS NULL
            ORDER BY due_date ASC
            """
        )

    def add_credit_payment(
        self,
        credit_id,
        amount,
        payment_method,
    ):
        """Record a payment and update the credit balance atomically in paise."""
        amount_paise = to_paise(amount)
        if amount_paise <= 0:
            raise ValueError("Payment amount must be greater than zero.")

        if not payment_method or not payment_method.strip():
            raise ValueError("Payment method is required.")

        with ensure_transaction():
            credit = fetch_one(
                "SELECT * FROM credits WHERE credit_id = ?",
                (credit_id,),
            )
            if credit is None:
                raise ValueError("Credit record not found.")

            pending_paise = (
                int(credit["pending_amount_paise"])
                if credit["pending_amount_paise"]
                else to_paise(credit["pending_amount"])
            )
            paid_paise = (
                int(credit["paid_amount_paise"])
                if credit["paid_amount_paise"]
                else to_paise(credit["paid_amount"])
            )

            if amount_paise > pending_paise:
                raise ValueError("Payment cannot exceed the pending credit amount.")

            new_paid_paise = paid_paise + amount_paise
            new_pending_paise = pending_paise - amount_paise
            new_paid = from_paise(new_paid_paise)
            new_pending = from_paise(new_pending_paise)

            if new_pending_paise == 0:
                new_status = "paid"
            elif new_paid_paise > 0:
                new_status = "partial"
            else:
                new_status = "pending"

            pay_uuid = str(uuid4())
            device = get_device_id()
            cursor = execute_query(
                """
                INSERT INTO credit_payments (
                    uuid,
                    credit_id,
                    amount,
                    amount_paise,
                    payment_method,
                    version,
                    last_modified_by
                )
                VALUES (?, ?, ?, ?, ?, 1, ?)
                """,
                (pay_uuid, credit_id, from_paise(amount_paise), amount_paise, payment_method.strip(), device),
            )

            new_version = int(credit["version"] or 1) + 1
            execute_query(
                """
                UPDATE credits
                SET paid_amount = ?,
                    pending_amount = ?,
                    paid_amount_paise = ?,
                    pending_amount_paise = ?,
                    status = ?,
                    version = ?,
                    last_modified_by = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE credit_id = ?
                """,
                (
                    new_paid,
                    new_pending,
                    new_paid_paise,
                    new_pending_paise,
                    new_status,
                    new_version,
                    device,
                    credit_id,
                ),
            )

            updated = self.get_credit_by_id(credit_id)
            record_audit_log(
                "credit_payment",
                "credit",
                credit_id,
                updated["uuid"],
                {"pending_amount_paise": pending_paise, "status": credit["status"]},
                {"pending_amount_paise": new_pending_paise, "status": new_status, "payment_paise": amount_paise},
            )
            enqueue_sync_event(
                "credit_transactions",
                updated["uuid"],
                "upsert",
                dict(updated),
                base_version=new_version,
            )
            return cursor.lastrowid

    def get_credit_payments(self, credit_id):
        return fetch_all(
            """
            SELECT *
            FROM credit_payments
            WHERE credit_id = ?
            ORDER BY payment_date DESC, payment_id DESC
            """,
            (credit_id,),
        )
