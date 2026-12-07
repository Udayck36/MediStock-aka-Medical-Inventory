
# ==========================================
# MediStock - Credit Service
# ==========================================

from datetime import date
from math import isfinite

from database.repositories.credit_repository import CreditRepository
from database.repositories.customer_repository import CustomerRepository
from database.repositories.sales_repository import SalesRepository


class CreditService:
    """Handle customer credit and payment-related business logic."""

    def __init__(self):
        self.credit_repository = CreditRepository()
        self.customer_repository = CustomerRepository()
        self.sales_repository = SalesRepository()

    @staticmethod
    def _validate_amount(amount, field_name="Amount"):
        """Validate a positive monetary amount."""

        if (
            isinstance(amount, bool)
            or not isinstance(amount, (int, float))
            or not isfinite(amount)
            or amount <= 0
        ):
            raise ValueError(
                f"{field_name} must be a positive number."
            )

    @staticmethod
    def _validate_due_date(due_date):
        """Validate an optional due date."""

        if due_date is None:
            return

        if not isinstance(due_date, str):
            raise ValueError("Due date must use YYYY-MM-DD format.")

        try:
            date.fromisoformat(due_date)
        except ValueError:
            raise ValueError(
                "Invalid due date. Use YYYY-MM-DD format."
            )

    def create_credit(
        self,
        sale_id,
        customer_id,
        total_amount,
        due_date=None
    ):
        """Create a credit record for an existing credit sale."""

        self._validate_amount(total_amount, "Credit amount")
        self._validate_due_date(due_date)

        customer = self.customer_repository.get_customer_by_id(
            customer_id
        )

        if customer is None:
            raise ValueError("Customer not found.")

        sale = self.sales_repository.get_sale_by_id(sale_id)

        if sale is None:
            raise ValueError("Sale not found.")

        if sale["payment_type"] != "credit":
            raise ValueError("Credit can only be created for credit sales.")

        if sale["customer_id"] != customer_id:
            raise ValueError(
                "Customer does not match the customer recorded in the sale."
            )

        if abs(float(sale["total_amount"]) - float(total_amount)) > 0.000001:
            raise ValueError(
                "Credit amount must match the sale total amount."
            )

        existing_credits = self.credit_repository.get_all_credits()

        if any(credit["sale_id"] == sale_id for credit in existing_credits):
            raise ValueError("A credit record already exists for this sale.")

        return self.credit_repository.add_credit(
            sale_id=sale_id,
            customer_id=customer_id,
            total_amount=total_amount,
            due_date=due_date
        )

    def record_payment(self, credit_id, amount, payment_method):
        """Record a partial or full credit payment."""

        self._validate_amount(amount, "Payment amount")

        if (
            not isinstance(payment_method, str)
            or not payment_method.strip()
        ):
            raise ValueError("Payment method is required.")

        credit = self.credit_repository.get_credit_by_id(credit_id)

        if credit is None:
            raise ValueError("Credit record not found.")

        if credit["status"] == "paid":
            raise ValueError("This credit has already been fully paid.")

        return self.credit_repository.add_credit_payment(
            credit_id=credit_id,
            amount=amount,
            payment_method=payment_method.strip()
        )

    def get_credit_by_id(self, credit_id):
        """Retrieve credit details with payment history."""

        credit = self.credit_repository.get_credit_by_id(credit_id)

        if credit is None:
            raise ValueError("Credit record not found.")

        result = dict(credit)

        result["payments"] = (
            self.credit_repository.get_credit_payments(credit_id)
        )

        return result

    def get_all_credits(self):
        """Retrieve all customer credit records."""

        return self.credit_repository.get_all_credits()

    def get_customer_credit_history(self, customer_id):
        """Retrieve all credit records belonging to a customer."""

        customer = self.customer_repository.get_customer_by_id(
            customer_id
        )

        if customer is None:
            raise ValueError("Customer not found.")

        return self.credit_repository.get_credits_by_customer(
            customer_id
        )

    def get_pending_credits(self):
        """Retrieve unpaid and partially paid credit records."""

        return self.credit_repository.get_pending_credits()

    def get_overdue_credits(self):
        """Retrieve unpaid credits whose due date has passed."""

        today = date.today()
        overdue_credits = []

        for credit in self.get_pending_credits():
            due_date = credit["due_date"]

            if due_date is None:
                continue

            try:
                due = date.fromisoformat(due_date)
            except ValueError:
                raise ValueError(
                    f"Invalid due date in credit record "
                    f"{credit['credit_id']}."
                )

            if due < today:
                overdue_credits.append(credit)

        return overdue_credits

    def get_payment_history(self, credit_id):
        """Retrieve payment history for a credit record."""

        credit = self.credit_repository.get_credit_by_id(credit_id)

        if credit is None:
            raise ValueError("Credit record not found.")

        return self.credit_repository.get_credit_payments(credit_id)

    def get_credit_summary(self):
        """Calculate overall customer credit statistics."""

        credits = self.get_all_credits()

        total_credit = sum(
            credit["total_amount"] for credit in credits
        )

        total_paid = sum(
            credit["paid_amount"] for credit in credits
        )

        total_pending = sum(
            credit["pending_amount"] for credit in credits
        )

        return {
            "total_credit": total_credit,
            "total_paid": total_paid,
            "total_pending": total_pending,
            "total_records": len(credits),
            "pending_records": sum(
                credit["status"] == "pending" for credit in credits
            ),
            "partial_records": sum(
                credit["status"] == "partial" for credit in credits
            ),
            "paid_records": sum(
                credit["status"] == "paid" for credit in credits
            ),
            "overdue_records": len(self.get_overdue_credits())
        }
