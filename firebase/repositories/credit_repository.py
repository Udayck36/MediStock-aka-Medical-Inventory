
"""Firestore repository for customer credits and credit payments."""

from uuid import uuid4

from firebase.firestore_service import FirestoreService


class CreditRepository:
    """Handles Firestore operations for customer credits and payments."""

    CREDITS_COLLECTION = "credits"
    PAYMENTS_COLLECTION = "credit_payments"

    PAYMENT_STATUSES = {"pending", "partial", "paid"}

    def __init__(self, firestore=None):
        self.firestore = firestore or FirestoreService()

    def add_credit(
        self,
        sale_id,
        customer_id,
        total_amount,
        due_date=None,
    ):
        """Create a credit record as part of an atomic sale operation."""

        if not sale_id:
            raise ValueError("Sale ID is required.")

        if not customer_id:
            raise ValueError("Customer ID is required.")

        if total_amount <= 0:
            raise ValueError("Credit amount must be greater than zero.")

        raise NotImplementedError(
            "Credit creation must be implemented together with "
            "atomic sale creation."
        )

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
        """Record a payment using an atomic Firestore transaction."""

        if not credit_id:
            raise ValueError("Credit ID is required.")

        if amount <= 0:
            raise ValueError("Payment amount must be greater than zero.")

        if not isinstance(payment_method, str) or not payment_method.strip():
            raise ValueError("Payment method is required.")

        raise NotImplementedError(
            "Credit payment recording requires an atomic Firestore "
            "transaction to update the credit and create payment history."
        )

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

