
# MediStock - Firestore Medicine Repository

from datetime import datetime, timezone
from uuid import uuid4

from firebase.firestore_service import FirestoreService


class MedicineRepository:
    """Handles Firestore operations for medicines."""

    COLLECTION = "medicines"

    ALLOWED_UPDATE_FIELDS = {
        "medicine_name",
        "category",
        "manufacturer",
        "description",
        "minimum_stock",
    }

    def __init__(self):
        self.firestore = FirestoreService()

    @staticmethod
    def _validate_name(medicine_name):
        if not isinstance(medicine_name, str) or not medicine_name.strip():
            raise ValueError("Medicine name cannot be empty.")

        return medicine_name.strip()

    @staticmethod
    def _validate_minimum_stock(minimum_stock):
        if type(minimum_stock) is not int or minimum_stock < 0:
            raise ValueError("Minimum stock must be a non-negative integer.")

    @staticmethod
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    def add_medicine(
        self,
        medicine_name,
        category=None,
        manufacturer=None,
        description=None,
        minimum_stock=0,
    ):
        """Add a medicine and return its generated document ID."""

        medicine_name = self._validate_name(medicine_name)
        self._validate_minimum_stock(minimum_stock)

        now = self._timestamp()

        data = {
            "medicine_name": medicine_name,
            "category": category,
            "manufacturer": manufacturer,
            "description": description,
            "minimum_stock": minimum_stock,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }

        document_id = str(uuid4())

        self.firestore.create_document(
            collection=self.COLLECTION,
            data=data,
            document_id=document_id,
        )

        return document_id

    def get_all_medicines(self, include_inactive=False):
        """Retrieve medicines, optionally including inactive records."""

        medicines = self.firestore.list_documents(
            collection=self.COLLECTION
        )

        if not include_inactive:
            medicines = [
                medicine
                for medicine in medicines
                if medicine.get("is_active", True)
            ]

        return sorted(
            medicines,
            key=lambda medicine: medicine.get("medicine_name", "").casefold(),
        )

    def get_medicine_by_id(self, medicine_id):
        """Retrieve a medicine by its document ID."""

        return self.firestore.get_document(
            collection=self.COLLECTION,
            document_id=str(medicine_id),
        )

    def search_medicines(self, search_term):
        """Search active medicines by name."""

        if not isinstance(search_term, str) or not search_term.strip():
            raise ValueError("Enter a medicine name to search.")

        search_term = search_term.strip().casefold()

        medicines = self.get_all_medicines()

        return [
            medicine
            for medicine in medicines
            if search_term in medicine.get("medicine_name", "").casefold()
        ]

    def update_medicine(self, medicine_id, **updates):
        """Update permitted medicine fields."""

        if not updates:
            raise ValueError("At least one field must be provided.")

        invalid_fields = set(updates) - self.ALLOWED_UPDATE_FIELDS

        if invalid_fields:
            raise ValueError(
                f"Invalid medicine fields: {', '.join(sorted(invalid_fields))}"
            )

        if "medicine_name" in updates:
            updates["medicine_name"] = self._validate_name(
                updates["medicine_name"]
            )

        if "minimum_stock" in updates:
            self._validate_minimum_stock(updates["minimum_stock"])

        updates["updated_at"] = self._timestamp()

        return self.firestore.update_document(
            collection=self.COLLECTION,
            document_id=str(medicine_id),
            data=updates,
        )

    def deactivate_medicine(self, medicine_id):
        """Mark a medicine as inactive."""

        return self.firestore.update_document(
            collection=self.COLLECTION,
            document_id=str(medicine_id),
            data={
                "is_active": False,
                "updated_at": self._timestamp(),
            },
        )
