
# MediStock - Firestore Batch Repository

from datetime import date, datetime, timezone, timedelta
from math import isfinite
from uuid import uuid4

from firebase.firestore_service import FirestoreService


class FirestoreBatchRepository:
    """Handles Firestore operations for medicine batches."""

    COLLECTION = "medicine_batches"
    MEDICINE_COLLECTION = "medicines"

    ALLOWED_UPDATE_FIELDS = {
        "batch_number",
        "manufacturing_date",
        "expiry_date",
        "received_date",
        "purchase_price",
        "selling_price",
        "quantity",
    }

    def __init__(self, firestore_service=None):
        self.firestore = firestore_service or FirestoreService()

    @staticmethod
    def _validate_batch_id(batch_id):
        if not isinstance(batch_id, str) or not batch_id.strip():
            raise ValueError("Batch ID is required.")
        return batch_id.strip()

    @staticmethod
    def _validate_medicine_id(medicine_id):
        if not isinstance(medicine_id, str) or not medicine_id.strip():
            raise ValueError("Medicine ID must be a non-empty string.")
        return medicine_id.strip()

    @staticmethod
    def _validate_date(value, field_name):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} cannot be empty.")

        try:
            return date.fromisoformat(value.strip()).isoformat()
        except ValueError as error:
            raise ValueError(
                f"{field_name} must use YYYY-MM-DD format."
            ) from error

    @staticmethod
    def _validate_price(value, field_name):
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

    @staticmethod
    def _validate_quantity(quantity, allow_zero=True):
        minimum = 0 if allow_zero else 1

        if type(quantity) is not int or quantity < minimum:
            if allow_zero:
                raise ValueError(
                    "Quantity must be a non-negative integer."
                )
            raise ValueError(
                "Quantity must be a positive integer."
            )

    @staticmethod
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _expiry_date(batch):
        expiry = batch.get("expiry_date")

        if not isinstance(expiry, str) or not expiry.strip():
            raise ValueError("Batch expiry date is invalid.")

        try:
            return date.fromisoformat(expiry.strip())
        except ValueError as error:
            raise ValueError(
                "Batch expiry date is invalid."
            ) from error

    def _get_medicine_name(self, medicine_id):
        if not medicine_id:
            return None

        medicine = self.firestore.get_document(
            self.MEDICINE_COLLECTION,
            str(medicine_id),
        )

        if not isinstance(medicine, dict):
            return None

        return medicine.get("medicine_name")

    def _enrich_batch(self, batch):
        if batch is None:
            return None

        if not isinstance(batch, dict):
            raise TypeError("Firestore batch must be a dictionary.")

        result = dict(batch)
        result["medicine_name"] = self._get_medicine_name(
            result.get("medicine_id")
        )
        return result

    def create_batch(self, batch_id, data):
        """Create a batch using a supplied Firestore document ID."""

        batch_id = self._validate_batch_id(batch_id)

        if not isinstance(data, dict) or not data:
            raise ValueError(
                "Batch data must be a non-empty dictionary."
            )

        # Low-level method: accepts partial batch data.
        # FirestoreService signature:
        # create_document(collection, data, document_id=None)
        return self.firestore.create_document(
            self.COLLECTION,
            data,
            batch_id,
        )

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
        """Create a fully validated batch with a generated document ID."""

        medicine_id = self._validate_medicine_id(medicine_id)

        if not isinstance(batch_number, str) or not batch_number.strip():
            raise ValueError("Batch number cannot be empty.")

        expiry_date = self._validate_date(
            expiry_date, "Expiry date"
        )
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
            if date.fromisoformat(manufacturing_date) >= date.fromisoformat(
                expiry_date
            ):
                raise ValueError(
                    "Manufacturing date must be earlier than expiry date."
                )

        if received_date is not None:
            received_date = self._validate_date(
                received_date, "Received date"
            )

        now = self._timestamp()
        document_id = str(uuid4())

        data = {
            "medicine_id": medicine_id,
            "batch_number": batch_number.strip(),
            "manufacturing_date": manufacturing_date,
            "expiry_date": expiry_date,
            "received_date": received_date,
            "purchase_price": purchase_price,
            "selling_price": selling_price,
            "quantity": quantity,
            "created_at": now,
            "updated_at": now,
        }

        self.firestore.create_document(
            self.COLLECTION,
            data,
            document_id,
        )

        return document_id

    def get_batch(self, batch_id):
        batch_id = self._validate_batch_id(batch_id)

        batch = self.firestore.get_document(
            self.COLLECTION,
            batch_id,
        )

        return self._enrich_batch(batch)

    def get_batch_by_id(self, batch_id):
        return self.get_batch(batch_id)

    def get_all_batches(self, page_size=100):
        batches = self.firestore.list_documents(
            self.COLLECTION,
            page_size=page_size,
        )

        if not isinstance(batches, list):
            raise TypeError("Firestore batch list must be a list.")

        medicine_cache = {}
        enriched_batches = []

        for batch in batches:
            if not isinstance(batch, dict):
                raise TypeError(
                    "Each Firestore batch must be a dictionary."
                )

            result = dict(batch)
            medicine_id = str(result.get("medicine_id", ""))

            if medicine_id not in medicine_cache:
                medicine_cache[medicine_id] = (
                    self._get_medicine_name(medicine_id)
                )

            result["medicine_name"] = medicine_cache[medicine_id]
            enriched_batches.append(result)

        return sorted(
            enriched_batches,
            key=lambda batch: (
                batch.get("created_at", ""),
                batch.get("batch_number", ""),
            ),
            reverse=True,
        )

    def get_batches_by_medicine(self, medicine_id):
        medicine_id = self._validate_medicine_id(medicine_id)

        batches = [
            batch
            for batch in self.get_all_batches()
            if str(batch.get("medicine_id")) == medicine_id
        ]

        return sorted(
            batches,
            key=lambda batch: batch.get("expiry_date", ""),
        )

    def search_batches(self, search_term):
        """Search by batch number, medicine name, or medicine ID."""

        if not isinstance(search_term, str):
            raise ValueError("Search term must be text.")

        search_term = search_term.strip().casefold()

        if not search_term:
            return []

        return [
            batch
            for batch in self.get_all_batches()
            if (
                search_term in str(
                    batch.get("batch_number", "")
                ).casefold()
                or search_term in str(
                    batch.get("medicine_name") or ""
                ).casefold()
                or search_term in str(
                    batch.get("medicine_id", "")
                ).casefold()
            )
        ]

    def update_batch(self, batch_id, data=None, **updates):
        """Update permitted batch fields after validating the changes."""

        batch_id = self._validate_batch_id(batch_id)

        if data is not None:
            if not isinstance(data, dict):
                raise ValueError(
                    "Batch updates must be a dictionary."
                )

            if updates:
                raise ValueError(
                    "Provide data or keyword updates, not both."
                )

            updates = dict(data)
        else:
            updates = dict(updates)

        if not updates:
            raise ValueError(
                "At least one field must be provided."
            )

        invalid_fields = set(updates) - self.ALLOWED_UPDATE_FIELDS

        if invalid_fields:
            raise ValueError(
                f"Invalid batch fields: {', '.join(sorted(invalid_fields))}"
            )

        if "batch_number" in updates:
            number = updates["batch_number"]

            if not isinstance(number, str) or not number.strip():
                raise ValueError("Batch number cannot be empty.")

            updates["batch_number"] = number.strip()

        if "expiry_date" in updates:
            updates["expiry_date"] = self._validate_date(
                updates["expiry_date"],
                "Expiry date",
            )

        for field in ("manufacturing_date", "received_date"):
            if field in updates and updates[field] is not None:
                updates[field] = self._validate_date(
                    updates[field],
                    field.replace("_", " ").title(),
                )

        if "quantity" in updates:
            self._validate_quantity(updates["quantity"])

        for field in ("purchase_price", "selling_price"):
            if field in updates:
                updates[field] = self._validate_price(
                    updates[field],
                    field.replace("_", " ").title(),
                )

        current_batch = self.firestore.get_document(
            self.COLLECTION,
            batch_id,
        )

        if current_batch is None:
            return 0

        if not isinstance(current_batch, dict):
            raise TypeError("Firestore batch must be a dictionary.")

        purchase_price = updates.get(
            "purchase_price",
            current_batch.get("purchase_price"),
        )
        selling_price = updates.get(
            "selling_price",
            current_batch.get("selling_price"),
        )

        if purchase_price is not None and selling_price is not None:
            purchase_price = self._validate_price(
                purchase_price, "Purchase price"
            )
            selling_price = self._validate_price(
                selling_price, "Selling price"
            )

            if selling_price < purchase_price:
                raise ValueError(
                    "Selling price cannot be less than purchase price."
                )

        manufacturing_date = updates.get(
            "manufacturing_date",
            current_batch.get("manufacturing_date"),
        )
        expiry_date = updates.get(
            "expiry_date",
            current_batch.get("expiry_date"),
        )

        if manufacturing_date is not None:
            manufacturing_date = self._validate_date(
                manufacturing_date,
                "Manufacturing date",
            )
            updates["manufacturing_date"] = manufacturing_date

            if date.fromisoformat(manufacturing_date) >= date.fromisoformat(
                self._validate_date(expiry_date, "Expiry date")
            ):
                raise ValueError(
                    "Manufacturing date must be earlier than expiry date."
                )
        elif "manufacturing_date" in updates:
            updates["manufacturing_date"] = None

        if "expiry_date" in updates:
            updates["expiry_date"] = self._validate_date(
                expiry_date,
                "Expiry date",
            )

        updates["updated_at"] = self._timestamp()

        return self.firestore.update_document(
            self.COLLECTION,
            batch_id,
            updates,
        )

    def delete_batch(self, batch_id):
        batch_id = self._validate_batch_id(batch_id)

        return self.firestore.delete_document(
            self.COLLECTION,
            batch_id,
        )

    def get_expired_batches(self):
        """Return expired batches that still have positive stock."""

        today = date.today()

        return [
            batch
            for batch in self.get_all_batches()
            if (
                self._expiry_date(batch) < today
                and type(batch.get("quantity")) is int
                and batch["quantity"] > 0
            )
        ]

    def get_expiring_batches(self, days=30):
        """Return positive-stock batches expiring within the period."""

        if type(days) is not int or days < 0:
            raise ValueError(
                "Days must be a non-negative integer."
            )

        today = date.today()
        end_date = today + timedelta(days=days)

        return [
            batch
            for batch in self.get_all_batches()
            if (
                today <= self._expiry_date(batch) <= end_date
                and type(batch.get("quantity")) is int
                and batch["quantity"] > 0
            )
        ]

    def get_near_expiry_batches(self, days=30):
        """Backward-compatible alias."""

        return self.get_expiring_batches(days)

    def get_available_stock(self, medicine_id):
        total_stock = 0

        for batch in self.get_batches_by_medicine(medicine_id):
            expiry = self._expiry_date(batch)
            quantity = batch.get("quantity", 0)

            if type(quantity) is not int or quantity < 0:
                raise ValueError(
                    "Batch stock quantity is invalid."
                )

            if expiry >= date.today():
                total_stock += quantity

        return total_stock

    def deduct_stock(self, transaction_context, batch_id, quantity):
        """
        Queue stock deduction in an active Firestore transaction.

        The caller must commit the transaction together with related writes.
        """

        batch_id = self._validate_batch_id(batch_id)
        self._validate_quantity(quantity, allow_zero=False)

        batch = self.firestore.get_document_in_transaction(
            transaction_context,
            self.COLLECTION,
            batch_id,
        )

        if batch is None:
            raise ValueError("Batch not found.")

        if not isinstance(batch, dict):
            raise TypeError("Firestore batch must be a dictionary.")

        if self._expiry_date(batch) < date.today():
            raise ValueError(
                "Cannot deduct stock from an expired batch."
            )

        current_quantity = batch.get("quantity")

        if type(current_quantity) is not int or current_quantity < 0:
            raise ValueError(
                "Batch stock quantity is invalid."
            )

        if current_quantity < quantity:
            raise ValueError("Insufficient stock in batch.")

        remaining_quantity = current_quantity - quantity

        self.firestore.update_document_in_transaction(
            transaction_context,
            self.COLLECTION,
            batch_id,
            {"quantity": remaining_quantity},
        )

        return {
            **batch,
            "quantity": remaining_quantity,
        }
