
# ==========================================
# MediStock - Sales Service
# ==========================================

from datetime import date
from math import isfinite

from database.sqlite_manager import transaction

from database.repositories.sales_repository import SalesRepository
from database.repositories.batch_repository import BatchRepository
from database.repositories.medicine_repository import MedicineRepository
from database.repositories.customer_repository import CustomerRepository
from database.repositories.credit_repository import CreditRepository


class SalesService:
    """Handle sales, sale items, stock deduction, and credit creation."""

    def __init__(self):
        self.sales_repository = SalesRepository()
        self.batch_repository = BatchRepository()
        self.medicine_repository = MedicineRepository()
        self.customer_repository = CustomerRepository()
        self.credit_repository = CreditRepository()

    @staticmethod
    def _validate_positive_integer(value, field_name):
        if type(value) is not int or value <= 0:
            raise ValueError(f"{field_name} must be a positive integer.")

    @staticmethod
    def _validate_due_date(due_date):
        if due_date is None:
            return None

        if not isinstance(due_date, str):
            raise ValueError("Due date must be in YYYY-MM-DD format.")

        try:
            parsed_date = date.fromisoformat(due_date)
        except ValueError:
            raise ValueError("Invalid due date. Use YYYY-MM-DD format.")

        if parsed_date < date.today():
            raise ValueError("Due date cannot be in the past.")

        return parsed_date.isoformat()

    def create_sale(
        self,
        items,
        payment_type="cash",
        customer_id=None,
        credit_due_date=None,
        notes=None
    ):
        """Create a sale and deduct stock in one transaction.

        Each item must contain:
            {
                "batch_id": 1,
                "quantity": 2
            }
        """

        if payment_type not in {"cash", "credit"}:
            raise ValueError("Payment type must be cash or credit.")

        if not isinstance(items, list) or not items:
            raise ValueError("At least one sale item is required.")

        if payment_type == "credit" and customer_id is None:
            raise ValueError("A customer is required for credit sales.")

        if customer_id is not None:
            customer = self.customer_repository.get_customer_by_id(
                customer_id
            )
            if customer is None:
                raise ValueError("Customer not found.")

        due_date = self._validate_due_date(credit_due_date)

        # Combine repeated batch entries.
        requested_items = {}

        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Each sale item must be a dictionary.")

            if "batch_id" not in item or "quantity" not in item:
                raise ValueError(
                    "Each item must contain batch_id and quantity."
                )

            batch_id = item["batch_id"]
            quantity = item["quantity"]

            self._validate_positive_integer(batch_id, "Batch ID")
            self._validate_positive_integer(quantity, "Quantity")

            requested_items[batch_id] = (
                requested_items.get(batch_id, 0) + quantity
            )

        prepared_items = []
        total_amount = 0.0
        total_cost = 0.0

        # Validate batches and calculate sale totals.
        for batch_id, quantity in requested_items.items():

            batch = self.batch_repository.get_batch_by_id(batch_id)

            if batch is None:
                raise ValueError(f"Batch {batch_id} not found.")

            expiry_date = date.fromisoformat(
                str(batch["expiry_date"])[:10]
            )

            if expiry_date < date.today():
                raise ValueError(
                    f"Batch {batch_id} has expired and cannot be sold."
                )

            medicine = self.medicine_repository.get_medicine_by_id(
                batch["medicine_id"]
            )

            if medicine is None or not medicine["is_active"]:
                raise ValueError(
                    f"Medicine for batch {batch_id} is unavailable."
                )

            if quantity > batch["quantity"]:
                raise ValueError(
                    f"Insufficient stock in batch {batch_id}. "
                    f"Available: {batch['quantity']}."
                )

            selling_price = float(batch["selling_price"])
            purchase_price = float(batch["purchase_price"])

            if (
                not isfinite(selling_price)
                or not isfinite(purchase_price)
                or selling_price < 0
                or purchase_price < 0
            ):
                raise ValueError("Invalid batch price.")

            line_total = selling_price * quantity
            line_cost = purchase_price * quantity

            total_amount += line_total
            total_cost += line_cost

            prepared_items.append({
                "batch_id": batch_id,
                "quantity": quantity,
                "medicine_name": batch["medicine_name"],
                "batch_number": batch["batch_number"],
                "selling_price": selling_price,
                "purchase_price": purchase_price,
                "line_total": line_total
            })

        total_profit = total_amount - total_cost

        # Save the complete sale atomically.
        with transaction():

            sale_id = self.sales_repository.add_sale(
                payment_type=payment_type,
                total_amount=total_amount,
                total_cost=total_cost,
                total_profit=total_profit,
                customer_id=customer_id,
                credit_due_date=due_date,
                notes=notes
            )

            for item in prepared_items:

                self.sales_repository.add_sale_item(
                    sale_id=sale_id,
                    batch_id=item["batch_id"],
                    medicine_name_snapshot=item["medicine_name"],
                    batch_number_snapshot=item["batch_number"],
                    quantity=item["quantity"],
                    unit_selling_price=item["selling_price"],
                    unit_cost_price=item["purchase_price"],
                    line_total=item["line_total"]
                )

                self.batch_repository.deduct_stock(
                    item["batch_id"],
                    item["quantity"]
                )

            credit_id = None

            if payment_type == "credit":
                credit_id = self.credit_repository.add_credit(
                    sale_id=sale_id,
                    customer_id=customer_id,
                    total_amount=total_amount,
                    due_date=due_date
                )

        return {
            "sale_id": sale_id,
            "payment_type": payment_type,
            "customer_id": customer_id,
            "total_amount": total_amount,
            "total_cost": total_cost,
            "total_profit": total_profit,
            "credit_id": credit_id,
            "items": prepared_items
        }

    def get_sale_by_id(self, sale_id):
        """Get a sale and its items."""

        sale = self.sales_repository.get_sale_by_id(sale_id)

        if sale is None:
            raise ValueError("Sale not found.")

        return {
            "sale": sale,
            "items": self.sales_repository.get_sale_items(sale_id)
        }

    def get_all_sales(self):
        """Get all recorded sales."""
        return self.sales_repository.get_all_sales()

    def get_sales_by_customer(self, customer_id):
        """Get sales belonging to a customer."""

        customer = self.customer_repository.get_customer_by_id(
            customer_id
        )

        if customer is None:
            raise ValueError("Customer not found.")

        return self.sales_repository.get_sales_by_customer(customer_id)

    def get_sales_by_date_range(self, start_date, end_date):
        """Get sales within a date range."""

        try:
            start = date.fromisoformat(str(start_date))
            end = date.fromisoformat(str(end_date))
        except ValueError:
            raise ValueError("Dates must use YYYY-MM-DD format.")

        if start > end:
            raise ValueError("Start date cannot be after end date.")

        return self.sales_repository.get_sales_by_date_range(
            start.isoformat(),
            end.isoformat()
        )
