
"""Firestore repository for customer credits and credit payments."""

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4
import math


from firebase.firestore_service import FirestoreService


class CreditRepository:
    """Handles Firestore operations for customer credits and payments."""

    CREDITS_COLLECTION = "credits"
    PAYMENTS_COLLECTION = "credit_payments"
    SALES_COLLECTION = "sales"

    PAYMENT_STATUSES = {"pending", "partial", "paid"}

    def __init__(self, firestore=None):
        self.firestore = firestore or FirestoreService()

    @staticmethod
    def _validate_amount(value, field_name):
        """Validate and normalize a positive monetary amount."""

        if isinstance(value, bool):
            raise ValueError(f"{field_name} must be a valid positive amount.")

        try:
            amount = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(
                f"{field_name} must be a valid positive amount."
            )

        if not amount.is_finite() or amount <= 0:
            raise ValueError(
                f"{field_name} must be greater than zero."
            )

        return float(amount)

    @staticmethod
    def _validate_due_date(due_date):
        """Validate an optional ISO date."""

        if due_date is None:
            return None

        if not isinstance(due_date, str) or not due_date.strip():
            raise ValueError("Due date must be a valid ISO date.")

        try:
            date.fromisoformat(due_date.strip())
        except ValueError:
            raise ValueError("Due date must be a valid ISO date.")

        return due_date.strip()

    @staticmethod
    def _now():
        """Return a timezone-aware UTC timestamp."""

        return datetime.now(timezone.utc).isoformat()

    def _rollback_safely(self, transaction_context):
        """Roll back only a transaction that is still active."""

        if (
            isinstance(transaction_context, dict)
            and transaction_context.get("state") == "active"
        ):
            try:
                self.firestore.rollback_transaction(
                    transaction_context
                )
            except Exception:
                # Preserve the original operation error.
                pass

    def add_credit(
        self,
        sale_id,
        customer_id,
        total_amount,
        due_date=None,
        transaction_context=None,
    ):
        """
        Create a credit record.

        When transaction_context is supplied, the credit creation is queued
        in the caller's transaction. This is the intended path when creating
        a credit together with its sale.

        Without a supplied transaction, the sale is read and validated
        before the credit document is created in a new transaction.
        """

        if not sale_id:
            raise ValueError("Sale ID is required.")

        if not customer_id:
            raise ValueError("Customer ID is required.")

        total_amount = self._validate_amount(
            total_amount,
            "Credit amount",
        )

        due_date = self._validate_due_date(due_date)

        sale_id = str(sale_id)
        customer_id = str(customer_id)

        # Using the sale ID as the credit ID guarantees one credit
        # document per sale.
        credit_id = sale_id

        owns_transaction = transaction_context is None

        if owns_transaction:
            transaction_context = self.firestore.begin_transaction()

        try:
            if owns_transaction:
                sale = self.firestore.get_document_in_transaction(
                    transaction_context,
                    self.SALES_COLLECTION,
                    sale_id,
                )

                if not sale:
                    raise ValueError("The referenced sale does not exist.")

                if sale.get("payment_type") != "credit":
                    raise ValueError(
                        "A credit record can only be created for a "
                        "credit sale."
                    )

                if str(sale.get("customer_id")) != customer_id:
                    raise ValueError(
                        "Customer ID does not match the sale."
                    )

                try:
                    sale_total = Decimal(
                        str(sale.get("total_amount"))
                    )
                except (InvalidOperation, TypeError, ValueError):
                    raise ValueError(
                        "The sale has an invalid total amount."
                    )

                if (
                    not sale_total.is_finite()
                    or sale_total != Decimal(str(total_amount))
                ):
                    raise ValueError(
                        "Credit amount does not match the sale total."
                    )

            credit_data = {
                "id": credit_id,
                "sale_id": sale_id,
                "customer_id": customer_id,
                "total_amount": total_amount,
                "paid_amount": 0.0,
                "pending_amount": total_amount,
                "due_date": due_date,
                "status": "pending",
                "created_at": self._now(),
            }

            self.firestore.create_document_in_transaction(
                transaction_context,
                self.CREDITS_COLLECTION,
                credit_id,
                credit_data,
            )

            if owns_transaction:
                self.firestore.commit_transaction(
                    transaction_context
                )

            return credit_data

        except Exception:
            if owns_transaction:
                self._rollback_safely(transaction_context)
            raise

    def get_credit_by_id(self, credit_id):
        """Retrieve a credit by its document ID."""

        if not credit_id:
            raise ValueError("Credit ID is required.")

        return self.firestore.get_document(
            self.CREDITS_COLLECTION,
            str(credit_id),
        )

    def get_all_credits(self):
        """Retrieve all credits, newest first."""

        credits = self.firestore.list_documents(
            self.CREDITS_COLLECTION
        )

        return sorted(
            credits,
            key=lambda credit: (
                credit.get("created_at") or "",
                credit.get("id") or "",
            ),
            reverse=True,
        )

    def get_credits_by_customer(self, customer_id):
        """Retrieve credits belonging to a customer."""

        if not customer_id:
            raise ValueError("Customer ID is required.")

        credits = self.firestore.list_documents(
            self.CREDITS_COLLECTION
        )

        matching = [
            credit
            for credit in credits
            if str(credit.get("customer_id")) == str(customer_id)
        ]

        return sorted(
            matching,
            key=lambda credit: credit.get("created_at") or "",
            reverse=True,
        )

    def get_pending_credits(self):
        """Retrieve unpaid and partially paid credits."""

        credits = self.firestore.list_documents(
            self.CREDITS_COLLECTION
        )

        pending = [
            credit
            for credit in credits
            if credit.get("status") in {"pending", "partial"}
        ]

        return sorted(
            pending,
            key=lambda credit: (
                credit.get("due_date") is None,
                credit.get("due_date") or "",
            ),
        )

    def add_credit_payment(
        self,
        credit_id,
        amount,
        payment_method,
    ):
        """Record a payment and update the credit atomically."""

        if not credit_id:
            raise ValueError("Credit ID is required.")

        amount = self._validate_amount(
            amount,
            "Payment amount",
        )

        if (
            not isinstance(payment_method, str)
            or not payment_method.strip()
        ):
            raise ValueError("Payment method is required.")

        credit_id = str(credit_id)
        payment_method = payment_method.strip()

        transaction_context = self.firestore.begin_transaction()

        try:
            # All reads must happen before transaction writes.
            credit = self.firestore.get_document_in_transaction(
                transaction_context,
                self.CREDITS_COLLECTION,
                credit_id,
            )

            if not credit:
                raise ValueError("Credit record does not exist.")

            try:
                total_amount = Decimal(
                    str(credit.get("total_amount"))
                )
                paid_amount = Decimal(
                    str(credit.get("paid_amount", 0))
                )
                pending_amount = Decimal(
                    str(credit.get("pending_amount"))
                )
            except (InvalidOperation, TypeError, ValueError):
                raise ValueError(
                    "Credit record contains invalid balance information."
                )

            if not all(
                value.is_finite()
                for value in (
                    total_amount,
                    paid_amount,
                    pending_amount,
                )
            ):
                raise ValueError(
                    "Credit record contains invalid balance information."
                )

            if (
                total_amount <= 0
                or paid_amount < 0
                or pending_amount < 0
            ):
                raise ValueError(
                    "Credit record contains invalid balance information."
                )

            if credit.get("status") not in self.PAYMENT_STATUSES:
                raise ValueError("Credit record has an invalid status.")

            if pending_amount == 0:
                raise ValueError("This credit has already been fully paid.")

            payment_amount = Decimal(str(amount))

            if payment_amount > pending_amount:
                raise ValueError(
                    "Payment amount cannot exceed the pending balance."
                )

            new_paid_amount = paid_amount + payment_amount
            new_pending_amount = pending_amount - payment_amount

            if new_pending_amount == 0:
                new_status = "paid"
            elif new_paid_amount > 0:
                new_status = "partial"
            else:
                new_status = "pending"

            payment_id = str(uuid4())
            payment_date = self._now()

            payment_data = {
                "id": payment_id,
                "credit_id": credit_id,
                "amount": float(payment_amount),
                "payment_date": payment_date,
                "payment_method": payment_method,
            }

            credit_update = {
                "paid_amount": float(new_paid_amount),
                "pending_amount": float(new_pending_amount),
                "status": new_status,
            }

            # Queue both writes in the same transaction.
            self.firestore.create_document_in_transaction(
                transaction_context,
                self.PAYMENTS_COLLECTION,
                payment_id,
                payment_data,
            )

            self.firestore.update_document_in_transaction(
                transaction_context,
                self.CREDITS_COLLECTION,
                credit_id,
                credit_update,
            )

            self.firestore.commit_transaction(
                transaction_context
            )

            return {
                "payment": payment_data,
                "credit": {
                    **credit,
                    **credit_update,
                },
            }

        except Exception:
            self._rollback_safely(transaction_context)
            raise

    def get_credit_payments(self, credit_id):
        """Retrieve payment history for a credit."""

        if not credit_id:
            raise ValueError("Credit ID is required.")

        payments = self.firestore.list_documents(
            self.PAYMENTS_COLLECTION
        )

        matching = [
            payment
            for payment in payments
            if str(payment.get("credit_id")) == str(credit_id)
        ]

        return sorted(
            matching,
            key=lambda payment: (
                payment.get("payment_date") or "",
                payment.get("id") or "",
            ),
            reverse=True,
        )
