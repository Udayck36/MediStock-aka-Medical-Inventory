
# MediStock - Firestore Sales Repository

from datetime import datetime, timezone
from math import isfinite

from firebase.firestore_service import FirestoreService


class SalesRepository:
    """Handles Firestore operations for sales and sale items."""

    SALES_COLLECTION = "sales"
    ITEMS_COLLECTION = "sale_items"

    ALLOWED_PAYMENT_TYPES = {"cash", "credit"}

    def __init__(self):
        self.firestore = FirestoreService()

    @staticmethod
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _validate_amount(value, field_name):
        """Validate a non-negative finite monetary amount."""

        if isinstance(value, bool):
            raise ValueError(
                f"{field_name} must be a non-negative number."
            )

        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(
                f"{field_name} must be a non-negative number."
            )

        if not isfinite(value) or value < 0:
            raise ValueError(
                f"{field_name} must be a non-negative number."
            )

        return value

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
        """Create a sale only through an atomic Firestore transaction."""

        if payment_type not in self.ALLOWED_PAYMENT_TYPES:
            raise ValueError("Payment type must be cash or credit.")

        total_amount = self._validate_amount(
            total_amount, "Total amount"
        )

        total_cost = self._validate_amount(
            total_cost, "Total cost"
        )

        total_profit = self._validate_amount(
            total_profit, "Total profit"
        )

        if payment_type == "credit" and not customer_id:
            raise ValueError(
                "A customer is required for credit sales."
            )

        raise NotImplementedError(
            "Sales must be created through the atomic Firestore "
            "sales transaction."
        )

    def get_sale_by_id(self, sale_id):
        """Retrieve a sale using its document ID."""

        return self.firestore.get_document(
            collection=self.SALES_COLLECTION,
            document_id=str(sale_id),
        )

    def get_all_sales(self):
        """Retrieve all sales, newest first."""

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
        """Retrieve sales belonging to a customer."""

        sales = self.firestore.list_documents(
            collection=self.SALES_COLLECTION
        )

        return sorted(
            [
                sale for sale in sales
                if str(sale.get("customer_id")) == str(customer_id)
            ],
            key=lambda sale: sale.get(
                "sale_date",
                sale.get("created_at", ""),
            ),
            reverse=True,
        )

    def get_sales_by_date_range(self, start_date, end_date):
        """Retrieve sales between two date values."""

        if not start_date or not end_date:
            raise ValueError(
                "Start date and end date are required."
            )

        if start_date > end_date:
            raise ValueError(
                "Start date cannot be after end date."
            )

        sales = self.get_all_sales()

        return [
            sale for sale in sales
            if start_date <= sale.get("sale_date", "")[:10] <= end_date
        ]

    def get_sale_items(self, sale_id):
        """Retrieve items belonging to a particular sale."""

        items = self.firestore.list_documents(
            collection=self.ITEMS_COLLECTION
        )

        result = [
            item for item in items
            if str(item.get("sale_id")) == str(sale_id)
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
        """Add a sale item only through an atomic sales transaction."""

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            raise ValueError(
                "Quantity must be a positive integer."
            )

        if (
            not isinstance(medicine_name_snapshot, str)
            or not medicine_name_snapshot.strip()
        ):
            raise ValueError(
                "Medicine name snapshot is required."
            )

        if (
            not isinstance(batch_number_snapshot, str)
            or not batch_number_snapshot.strip()
        ):
            raise ValueError(
                "Batch number snapshot is required."
            )

        self._validate_amount(
            unit_selling_price, "Unit selling price"
        )

        self._validate_amount(
            unit_cost_price, "Unit cost price"
        )

        self._validate_amount(
            line_total, "Line total"
        )

        raise NotImplementedError(
            "Sale items must be created through the atomic "
            "Firestore sales transaction."
        )
