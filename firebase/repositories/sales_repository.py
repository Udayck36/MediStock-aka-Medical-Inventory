
# MediStock - Firestore Sales Repository

from datetime import datetime, timezone, date
from math import isfinite, isclose
from uuid import uuid4

from firebase.firestore_service import FirestoreService
from firebase.repositories.credit_repository import CreditRepository


class SalesRepository:
    """Handles atomic Firestore sales, sale items, and credit operations."""

    SALES_COLLECTION = "sales"
    ITEMS_COLLECTION = "sale_items"
    BATCHES_COLLECTION = "medicine_batches"

    ALLOWED_PAYMENT_TYPES = {"cash", "credit"}

    def __init__(self):
        self.firestore = FirestoreService()

    @staticmethod
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _validate_id(value, field_name):
        if value is None or isinstance(value, bool):
            raise ValueError(f"{field_name} is required.")

        value = str(value).strip()

        if not value or "/" in value or value in (".", ".."):
            raise ValueError(f"{field_name} is invalid.")

        return value

    @staticmethod
    def _validate_number(value, field_name, allow_negative=False):
        if isinstance(value, bool):
            raise ValueError(f"{field_name} must be a valid number.")

        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field_name} must be a valid number.")

        if not isfinite(value):
            raise ValueError(f"{field_name} must be a valid number.")

        if not allow_negative and value < 0:
            raise ValueError(
                f"{field_name} must be a non-negative number."
            )

        return value

    @classmethod
    def _validate_amount(cls, value, field_name):
        return cls._validate_number(value, field_name)

    @staticmethod
    def _validate_quantity(quantity):
        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Quantity must be a positive integer.")

        return quantity

    @staticmethod
    def _validate_date(value, field_name):
        if isinstance(value, datetime):
            return value.date()

        if isinstance(value, date):
            return value

        if not isinstance(value, str):
            raise ValueError(
                f"{field_name} must be a valid ISO date."
            )

        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError as error:
            raise ValueError(
                f"{field_name} must be a valid ISO date."
            ) from error

    @classmethod
    def _validate_expiry(cls, expiry_value):
        expiry = cls._validate_date(
            expiry_value,
            "Batch expiry date",
        )

        if expiry < date.today():
            raise ValueError(
                "Cannot sell stock from an expired batch."
            )

        return expiry

    def _validate_sale_item(self, item):
        if not isinstance(item, dict):
            raise ValueError("Each sale item must be a dictionary.")

        batch_id = self._validate_id(
            item.get("batch_id"),
            "Batch ID",
        )

        medicine_name = item.get("medicine_name_snapshot")
        batch_number = item.get("batch_number_snapshot")

        if not isinstance(medicine_name, str) or not medicine_name.strip():
            raise ValueError("Medicine name snapshot is required.")

        if not isinstance(batch_number, str) or not batch_number.strip():
            raise ValueError("Batch number snapshot is required.")

        quantity = self._validate_quantity(item.get("quantity"))

        selling_price = self._validate_amount(
            item.get("unit_selling_price"),
            "Unit selling price",
        )

        cost_price = self._validate_amount(
            item.get("unit_cost_price"),
            "Unit cost price",
        )

        line_total = self._validate_amount(
            item.get("line_total"),
            "Line total",
        )

        expected_total = quantity * selling_price

        if not isclose(line_total, expected_total, abs_tol=0.01):
            raise ValueError(
                "Line total does not match quantity and selling price."
            )

        return {
            "batch_id": batch_id,
            "medicine_name_snapshot": medicine_name.strip(),
            "batch_number_snapshot": batch_number.strip(),
            "quantity": quantity,
            "unit_selling_price": selling_price,
            "unit_cost_price": cost_price,
            "line_total": line_total,
        }

    def add_sale(
        self,
        payment_type,
        total_amount,
        total_cost=None,
        total_profit=None,
        customer_id=None,
        credit_due_date=None,
        notes=None,
        items=None,
    ):
        """Atomically create sale, items, stock deductions and credit."""

        if payment_type not in self.ALLOWED_PAYMENT_TYPES:
            raise ValueError("Payment type must be cash or credit.")

        if payment_type == "credit" and not customer_id:
            raise ValueError(
                "A customer is required for credit sales."
            )

        if customer_id is not None:
            customer_id = self._validate_id(
                customer_id,
                "Customer ID",
            )

        if not isinstance(items, list) or not items:
            raise ValueError(
                "At least one sale item is required. "
                "Pass all items through the items argument."
            )

        validated_items = [
            self._validate_sale_item(item)
            for item in items
        ]

        calculated_amount = sum(
            item["line_total"] for item in validated_items
        )

        calculated_cost = sum(
            item["quantity"] * item["unit_cost_price"]
            for item in validated_items
        )

        calculated_profit = calculated_amount - calculated_cost

        supplied_amount = self._validate_amount(
            total_amount,
            "Total amount",
        )

        if not isclose(
            supplied_amount,
            calculated_amount,
            abs_tol=0.01,
        ):
            raise ValueError(
                "Total amount does not match the sale items."
            )

        if total_cost is not None:
            total_cost = self._validate_amount(
                total_cost,
                "Total cost",
            )

            if not isclose(
                total_cost,
                calculated_cost,
                abs_tol=0.01,
            ):
                raise ValueError(
                    "Total cost does not match the sale items."
                )

        if total_profit is not None:
            total_profit = self._validate_number(
                total_profit,
                "Total profit",
                allow_negative=True,
            )

            if not isclose(
                total_profit,
                calculated_profit,
                abs_tol=0.01,
            ):
                raise ValueError(
                    "Total profit does not match the sale items."
                )

        total_cost = calculated_cost
        total_profit = calculated_profit

        if credit_due_date is not None:
            credit_due_date = self._validate_date(
                credit_due_date,
                "Credit due date",
            ).isoformat()

        if notes is not None and not isinstance(notes, str):
            raise ValueError("Notes must be a string or None.")

        sale_id = str(uuid4())
        timestamp = self._timestamp()

        sale_document = {
            "id": sale_id,
            "customer_id": customer_id,
            "payment_type": payment_type,
            "total_amount": supplied_amount,
            "total_cost": total_cost,
            "total_profit": total_profit,
            "credit_due_date": credit_due_date,
            "notes": notes,
            "sale_date": timestamp,
            "created_at": timestamp,
        }

        required_stock = {}

        for item in validated_items:
            batch_id = item["batch_id"]
            required_stock[batch_id] = (
                required_stock.get(batch_id, 0)
                + item["quantity"]
            )

        transaction = None

        try:
            transaction = self.firestore.begin_transaction()

            # Read and validate all batches before any writes.
            batches = {}

            for batch_id, required_quantity in required_stock.items():
                batch = self.firestore.get_document_in_transaction(
                    transaction,
                    self.BATCHES_COLLECTION,
                    batch_id,
                )

                if batch is None:
                    raise ValueError(f"Batch not found: {batch_id}.")

                self._validate_expiry(batch.get("expiry_date"))

                current_quantity = batch.get("quantity")

                if (
                    type(current_quantity) is not int
                    or current_quantity < 0
                ):
                    raise ValueError(
                        f"Invalid stock quantity for batch {batch_id}."
                    )

                if current_quantity < required_quantity:
                    raise ValueError(
                        f"Insufficient stock in batch {batch_id}."
                    )

                batches[batch_id] = batch

            for item in validated_items:
                actual_batch_number = batches[
                    item["batch_id"]
                ].get("batch_number")

                if actual_batch_number != item["batch_number_snapshot"]:
                    raise ValueError(
                        f"Batch number snapshot does not match "
                        f"batch {item['batch_id']}."
                    )

            # Queue stock deductions.
            for batch_id, batch in batches.items():
                remaining_quantity = (
                    batch["quantity"] - required_stock[batch_id]
                )

                self.firestore.update_document_in_transaction(
                    transaction,
                    self.BATCHES_COLLECTION,
                    batch_id,
                    {"quantity": remaining_quantity},
                )

            # Queue sale creation.
            self.firestore.create_document_in_transaction(
                transaction,
                self.SALES_COLLECTION,
                sale_id,
                sale_document,
            )

            # Queue sale-item creation.
            sale_item_documents = []

            for item in validated_items:
                item_id = str(uuid4())

                item_document = {
                    "id": item_id,
                    "sale_id": sale_id,
                    **item,
                    "created_at": timestamp,
                }

                self.firestore.create_document_in_transaction(
                    transaction,
                    self.ITEMS_COLLECTION,
                    item_id,
                    item_document,
                )

                sale_item_documents.append(item_document)

            # Queue credit creation in the same transaction.
            credit_document = None

            if payment_type == "credit":
                credit_repository = CreditRepository(self.firestore)

                credit_document = credit_repository.add_credit(
                    sale_id=sale_id,
                    customer_id=customer_id,
                    total_amount=supplied_amount,
                    due_date=credit_due_date,
                    transaction_context=transaction,
                )

            # Commit sale, items, stock and credit together.
            self.firestore.commit_transaction(transaction)

            result = {
                **sale_document,
                "items": sale_item_documents,
            }

            if credit_document is not None:
                result["credit"] = credit_document

            return result

        except Exception:
            if (
                transaction is not None
                and transaction.get("state") == "active"
            ):
                try:
                    self.firestore.rollback_transaction(transaction)
                except Exception:
                    pass

            raise

    def get_sale_by_id(self, sale_id):
        sale_id = self._validate_id(sale_id, "Sale ID")

        return self.firestore.get_document(
            collection=self.SALES_COLLECTION,
            document_id=sale_id,
        )

    def get_all_sales(self):
        sales = self.firestore.list_documents(
            collection=self.SALES_COLLECTION
        )

        return sorted(
            sales,
            key=lambda sale: (
                sale.get("sale_date", ""),
                sale.get("created_at", ""),
                sale.get("id", ""),
            ),
            reverse=True,
        )

    def get_sales_by_customer(self, customer_id):
        customer_id = self._validate_id(
            customer_id,
            "Customer ID",
        )

        sales = self.firestore.list_documents(
            collection=self.SALES_COLLECTION
        )

        return sorted(
            [
                sale for sale in sales
                if str(sale.get("customer_id")) == customer_id
            ],
            key=lambda sale: sale.get(
                "sale_date",
                sale.get("created_at", ""),
            ),
            reverse=True,
        )

    def get_sales_by_date_range(self, start_date, end_date):
        if not start_date or not end_date:
            raise ValueError(
                "Start date and end date are required."
            )

        start = self._validate_date(start_date, "Start date")
        end = self._validate_date(end_date, "End date")

        if start > end:
            raise ValueError(
                "Start date cannot be after end date."
            )

        sales = self.get_all_sales()

        return [
            sale for sale in sales
            if sale.get("sale_date")
            and start
            <= self._validate_date(
                sale["sale_date"],
                "Sale date",
            )
            <= end
        ]

    def get_sale_items(self, sale_id):
        sale_id = self._validate_id(sale_id, "Sale ID")

        items = self.firestore.list_documents(
            collection=self.ITEMS_COLLECTION
        )

        result = [
            item for item in items
            if str(item.get("sale_id")) == sale_id
        ]

        return sorted(
            result,
            key=lambda item: item.get("created_at", ""),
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
        """Standalone item creation is disabled."""

        self._validate_id(sale_id, "Sale ID")

        self._validate_sale_item({
            "batch_id": batch_id,
            "medicine_name_snapshot": medicine_name_snapshot,
            "batch_number_snapshot": batch_number_snapshot,
            "quantity": quantity,
            "unit_selling_price": unit_selling_price,
            "unit_cost_price": unit_cost_price,
            "line_total": line_total,
        })

        raise ValueError(
            "Standalone sale-item creation is not allowed. "
            "Pass all sale items through add_sale(items=[...])."
        )
