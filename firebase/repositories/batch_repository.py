
# MediStock - Firestore Batch Repository

from datetime import date, datetime, timedelta
from math import isfinite
from uuid import uuid4

from firebase.firestore_service import FirestoreService


class BatchRepository:
    """Handles Firestore operations for medicine batches."""

    COLLECTION = "medicine_batches"

    ALLOWED_UPDATE_FIELDS = {
        "batch_number",
        "manufacturing_date",
        "expiry_date",
        "received_date",
        "purchase_price",
        "selling_price",
        "quantity",
    }

    def __init__(self):
        self.firestore = FirestoreService()

    @staticmethod
    def _validate_positive_id(value, field_name):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} is required.")

        return value.strip()

    @staticmethod
    def _validate_date(value, field_name):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} is required.")

        try:
            return date.fromisoformat(value.strip()).isoformat()
        except ValueError:
            raise ValueError(f"{field_name} must use YYYY-MM-DD format.")

    @staticmethod
    def _validate_price(value, field_name):
        if isinstance(value, bool):
            raise ValueError(f"{field_name} must be a non-negative number.")

        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field_name} must be a non-negative number.")

        if not isfinite(value) or value < 0:
            raise ValueError(f"{field_name} must be a non-negative number.")

        return value

    @staticmethod
    def _validate_quantity(quantity):
        if type(quantity) is not int or quantity < 0:
            raise ValueError("Quantity must be a non-negative integer.")

    def _get_medicine_name(self, medicine_id):
        medicine = self.firestore.get_document(
            collection="medicines",
            document_id=str(medicine_id),
        )

        if medicine is None:
            return None

        return medicine.get("medicine_name")

    def add_batch(
        self,
        medicine_id,
        batch_number,
        expiry_date,
        purchase_price,
        selling_price,
        quantity=0,
        manufacturing_date=None,
        received_date=None,
    ):
        """Add a batch and return its generated document ID."""

        medicine_id = self._validate_positive_id(
            str(medicine_id), "Medicine ID"
        )

        if not isinstance(batch_number, str) or not batch_number.strip():
            raise ValueError("Batch number cannot be empty.")

        expiry_date = self._validate_date(expiry_date, "Expiry date")
        purchase_price = self._validate_price(
            purchase_price, "Purchase price"
        )
        selling_price = self._validate_price(
            selling_price, "Selling price"
        )
        self._validate_quantity(quantity)

        if selling_price < purchase_price:
            raise ValueError(
                "Selling price cannot be less than purchase price."
            )

        if self._get_medicine_name(medicine_id) is None:
            raise ValueError("Medicine not found.")

        if manufacturing_date is not None:
            manufacturing_date = self._validate_date(
                manufacturing_date, "Manufacturing date"
            )

        if received_date is not None:
            received_date = self._validate_date(
                received_date, "Received date"
            )

        data = {
            "medicine_id": medicine_id,
            "batch_number": batch_number.strip(),
            "manufacturing_date": manufacturing_date,
            "expiry_date": expiry_date,
            "received_date": received_date,
            "purchase_price": purchase_price,
            "selling_price": selling_price,
            "quantity": quantity,
            "created_at": datetime.now().isoformat(),
        }

        document_id = str(uuid4())

        self.firestore.create_document(
            collection=self.COLLECTION,
            data=data,
            document_id=document_id,
        )

        return document_id

    def get_all_batches(self):
        """Retrieve all batches with their medicine names."""

        batches = self.firestore.list_documents(
            collection=self.COLLECTION
        )

        medicines = self.firestore.list_documents(
            collection="medicines"
        )

        medicine_names = {
            str(medicine["id"]): medicine.get("medicine_name")
            for medicine in medicines
        }

        for batch in batches:
            batch["medicine_name"] = medicine_names.get(
                str(batch.get("medicine_id"))
            )

        return sorted(
            batches,
            key=lambda batch: (
                batch.get("expiry_date", ""),
                batch.get("batch_number", ""),
            ),
        )

    def get_batch_by_id(self, batch_id):
        """Retrieve a batch by document ID."""

        batch = self.firestore.get_document(
            collection=self.COLLECTION,
            document_id=str(batch_id),
        )

        if batch is None:
            return None

        batch["medicine_name"] = self._get_medicine_name(
            batch.get("medicine_id")
        )

        return batch

    def get_batches_by_medicine(self, medicine_id):
        """Retrieve all batches belonging to a medicine."""

        medicine_id = str(medicine_id)

        batches = self.firestore.list_documents(
            collection=self.COLLECTION
        )

        result = [
            batch for batch in batches
            if str(batch.get("medicine_id")) == medicine_id
        ]

        return sorted(
            result,
            key=lambda batch: batch.get("expiry_date", ""),
        )

    def search_batches(self, search_term):
        """Search batches by batch number or medicine name."""

        if not isinstance(search_term, str):
            raise ValueError("Search term must be a string.")

        search_term = search_term.strip().casefold()

        if not search_term:
            return []

        return [
            batch for batch in self.get_all_batches()
            if search_term in batch.get("batch_number", "").casefold()
            or search_term in (
                batch.get("medicine_name") or ""
            ).casefold()
        ]

    def update_batch(self, batch_id, **updates):
        """Update permitted batch fields."""

        if not updates:
            raise ValueError("At least one field must be provided.")

        invalid_fields = set(updates) - self.ALLOWED_UPDATE_FIELDS

        if invalid_fields:
            raise ValueError(
                f"Invalid batch fields: {', '.join(sorted(invalid_fields))}"
            )

        current_batch = self.get_batch_by_id(batch_id)

        if current_batch is None:
            raise ValueError("Batch not found.")

        if "batch_number" in updates:
            value = updates["batch_number"]

            if not isinstance(value, str) or not value.strip():
                raise ValueError("Batch number cannot be empty.")

            updates["batch_number"] = value.strip()

        for field in (
            "expiry_date",
            "manufacturing_date",
            "received_date",
        ):
            if field in updates and updates[field] is not None:
                updates[field] = self._validate_date(
                    updates[field], field.replace("_", " ").title()
                )

        if "quantity" in updates:
            self._validate_quantity(updates["quantity"])

        for field in ("purchase_price", "selling_price"):
            if field in updates:
                updates[field] = self._validate_price(
                    updates[field], field.replace("_", " ").title()
                )

        purchase_price = updates.get(
            "purchase_price", current_batch["purchase_price"]
        )
        selling_price = updates.get(
            "selling_price", current_batch["selling_price"]
        )

        if selling_price < purchase_price:
            raise ValueError(
                "Selling price cannot be less than purchase price."
            )

        return self.firestore.update_document(
            collection=self.COLLECTION,
            document_id=str(batch_id),
            data=updates,
        )

    def get_expired_batches(self):
        """Retrieve expired batches that still have stock."""

        today = date.today()

        return [
            batch for batch in self.get_all_batches()
            if date.fromisoformat(str(batch["expiry_date"])[:10]) < today
            and batch.get("quantity", 0) > 0
        ]

    def get_expiring_batches(self, days=30):
        """Retrieve batches expiring within the requested number of days."""

        if type(days) is not int or days < 0:
            raise ValueError("Days must be a non-negative integer.")

        today = date.today()
        end_date = today + timedelta(days=days)

        return [
            batch for batch in self.get_all_batches()
            if today <= date.fromisoformat(
                str(batch["expiry_date"])[:10]
            ) <= end_date
            and batch.get("quantity", 0) > 0
        ]

    def get_available_stock(self, medicine_id):
        """Calculate non-expired stock for a medicine."""

        today = date.today()
        total_stock = 0

        for batch in self.get_batches_by_medicine(medicine_id):
            expiry = date.fromisoformat(
                str(batch["expiry_date"])[:10]
            )

            if expiry >= today:
                total_stock += batch.get("quantity", 0)

        return total_stock

    def deduct_stock(self, batch_id, quantity):
        """Stock deduction must be performed through a Firestore transaction."""

        raise NotImplementedError(
            "Use the atomic Firestore sales transaction for stock deduction."
        )
