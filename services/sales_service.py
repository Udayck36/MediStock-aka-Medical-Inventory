# ==========================================
# MediStock - Sales Service
# ==========================================

from datetime import date
from uuid import uuid4

from database.money import from_paise, mul_paise, to_paise
from database.repositories.batch_repository import BatchRepository
from database.repositories.credit_repository import CreditRepository
from database.repositories.customer_repository import CustomerRepository
from database.repositories.medicine_repository import MedicineRepository
from database.repositories.sales_repository import SalesRepository
from database.sqlite_manager import ensure_transaction
from database.workspace_events import enqueue_sync_event, record_audit_log


class SalesService:
    """Handle sales, sale items, atomic stock deduction, paise totals, and credit creation."""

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
        notes=None,
        discount=0,
    ):
        """Create a sale and deduct stock atomically in one SQLite transaction."""
        if payment_type not in {"cash", "credit"}:
            raise ValueError("Payment type must be cash or credit.")

        if not isinstance(items, list) or not items:
            raise ValueError("At least one sale item is required.")

        if payment_type == "credit" and customer_id is None:
            raise ValueError("A customer is required for credit sales.")

        if customer_id is not None:
            customer = self.customer_repository.get_customer_by_id(customer_id)
            if customer is None:
                raise ValueError("Customer not found.")

        due_date = self._validate_due_date(credit_due_date)
        discount_paise = to_paise(discount)
        if discount_paise < 0:
            raise ValueError("Discount cannot be negative.")

        requested_items = {}
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Each sale item must be a dictionary.")
            if "batch_id" not in item or "quantity" not in item:
                raise ValueError("Each item must contain batch_id and quantity.")
            batch_id = item["batch_id"]
            quantity = item["quantity"]
            self._validate_positive_integer(batch_id, "Batch ID")
            self._validate_positive_integer(quantity, "Quantity")
            requested_items[batch_id] = requested_items.get(batch_id, 0) + quantity

        prepared_items = []
        total_amount_paise = 0
        total_cost_paise = 0

        for batch_id, quantity in requested_items.items():
            batch = self.batch_repository.get_batch_by_id(batch_id)
            if batch is None or batch["deleted_at"] is not None:
                raise ValueError(f"Batch {batch_id} not found.")

            expiry_date = date.fromisoformat(str(batch["expiry_date"])[:10])
            if expiry_date < date.today():
                raise ValueError(f"Batch {batch_id} has expired and cannot be sold.")

            medicine = self.medicine_repository.get_medicine_by_id(batch["medicine_id"])
            if medicine is None or not medicine["is_active"]:
                raise ValueError(f"Medicine for batch {batch_id} is unavailable.")

            if quantity > batch["quantity"]:
                raise ValueError(
                    f"Insufficient stock in batch {batch_id}. Available: {batch['quantity']}."
                )

            sell_paise = (
                int(batch["selling_price_paise"])
                if batch["selling_price_paise"]
                else to_paise(batch["selling_price"])
            )
            cost_paise = (
                int(batch["purchase_price_paise"])
                if batch["purchase_price_paise"]
                else to_paise(batch["purchase_price"])
            )
            if sell_paise < 0 or cost_paise < 0:
                raise ValueError("Invalid batch price.")

            line_paise = mul_paise(sell_paise, quantity)
            line_cost_paise = mul_paise(cost_paise, quantity)
            total_amount_paise += line_paise
            total_cost_paise += line_cost_paise

            prepared_items.append({
                "batch_id": batch_id,
                "batch_uuid": batch["uuid"],
                "quantity": quantity,
                "medicine_name": batch["medicine_name"],
                "batch_number": batch["batch_number"],
                "selling_price": from_paise(sell_paise),
                "purchase_price": from_paise(cost_paise),
                "selling_price_paise": sell_paise,
                "purchase_price_paise": cost_paise,
                "line_total": from_paise(line_paise),
                "line_total_paise": line_paise,
            })

        if discount_paise > total_amount_paise:
            raise ValueError("Discount cannot exceed the sale subtotal.")

        net_amount_paise = total_amount_paise - discount_paise
        total_profit_paise = net_amount_paise - total_cost_paise

        total_amount = from_paise(net_amount_paise)
        total_cost = from_paise(total_cost_paise)
        total_profit = from_paise(total_profit_paise)
        sale_uuid = str(uuid4())

        with ensure_transaction():
            sale_id = self.sales_repository.add_sale(
                payment_type=payment_type,
                total_amount=total_amount,
                total_cost=total_cost,
                total_profit=total_profit,
                customer_id=customer_id,
                credit_due_date=due_date,
                notes=notes,
                sale_uuid=sale_uuid,
                discount_paise=discount_paise,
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
                    line_total=item["line_total"],
                )
                self.batch_repository.deduct_stock(
                    item["batch_id"],
                    item["quantity"],
                    reference_type="sale",
                    reference_uuid=sale_uuid,
                )

            credit_id = None
            if payment_type == "credit":
                credit_id = self.credit_repository.add_credit(
                    sale_id=sale_id,
                    customer_id=customer_id,
                    total_amount=total_amount,
                    due_date=due_date,
                )

            sale_payload = {
                "document_id": sale_uuid,
                "sale_id": sale_id,
                "payment_type": payment_type,
                "customer_id": customer_id,
                "total_amount": total_amount,
                "total_cost": total_cost,
                "total_profit": total_profit,
                "total_amount_paise": net_amount_paise,
                "total_cost_paise": total_cost_paise,
                "total_profit_paise": total_profit_paise,
                "discount_paise": discount_paise,
                "credit_due_date": due_date,
                "items": prepared_items,
                "version": 1,
            }
            record_audit_log("create", "sale", sale_id, sale_uuid, None, sale_payload)
            enqueue_sync_event("sales", sale_uuid, "upsert", sale_payload, base_version=1)

        return {
            "sale_id": sale_id,
            "sale_uuid": sale_uuid,
            "payment_type": payment_type,
            "customer_id": customer_id,
            "total_amount": total_amount,
            "total_cost": total_cost,
            "total_profit": total_profit,
            "total_amount_paise": net_amount_paise,
            "total_cost_paise": total_cost_paise,
            "total_profit_paise": total_profit_paise,
            "credit_id": credit_id,
            "items": prepared_items,
        }

    def get_sale_by_id(self, sale_id):
        sale = self.sales_repository.get_sale_by_id(sale_id)
        if sale is None:
            raise ValueError("Sale not found.")
        return {
            "sale": sale,
            "items": self.sales_repository.get_sale_items(sale_id),
        }

    def get_all_sales(self):
        return self.sales_repository.get_all_sales()

    def get_sales_by_customer(self, customer_id):
        customer = self.customer_repository.get_customer_by_id(customer_id)
        if customer is None:
            raise ValueError("Customer not found.")
        return self.sales_repository.get_sales_by_customer(customer_id)

    def get_sales_by_date_range(self, start_date, end_date):
        try:
            start = date.fromisoformat(str(start_date))
            end = date.fromisoformat(str(end_date))
        except ValueError:
            raise ValueError("Dates must use YYYY-MM-DD format.")
        if start > end:
            raise ValueError("Start date cannot be after end date.")
        return self.sales_repository.get_sales_by_date_range(
            start.isoformat(),
            end.isoformat(),
        )
