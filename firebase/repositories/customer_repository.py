
# MediStock - Firestore Customer Repository

from datetime import datetime, timezone
from uuid import uuid4

from firebase.firestore_service import FirestoreService


class CustomerRepository:
    """Handles Firestore operations for customers."""

    COLLECTION = "customers"

    ALLOWED_UPDATE_FIELDS = {
        "customer_name",
        "phone",
        "email",
        "address",
    }

    def __init__(self):
        self.firestore = FirestoreService()

    @staticmethod
    def _clean_optional(value):
        """Convert blank optional strings to None."""

        if value is None:
            return None

        if not isinstance(value, str):
            raise ValueError(
                "Optional customer details must be strings."
            )

        value = value.strip()
        return value if value else None

    @staticmethod
    def _validate_name(customer_name):
        """Validate and clean the customer name."""

        if (
            not isinstance(customer_name, str)
            or not customer_name.strip()
        ):
            raise ValueError("Customer name cannot be empty.")

        return customer_name.strip()

    @staticmethod
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    def add_customer(
        self,
        customer_name,
        phone=None,
        email=None,
        address=None,
    ):
        """Add a customer and return the generated document ID."""

        customer_name = self._validate_name(customer_name)
        phone = self._clean_optional(phone)
        email = self._clean_optional(email)
        address = self._clean_optional(address)

        now = self._timestamp()

        data = {
            "customer_name": customer_name,
            "phone": phone,
            "email": email,
            "address": address,
            "created_at": now,
            "updated_at": now,
        }

        customer_id = str(uuid4())

        self.firestore.create_document(
            collection=self.COLLECTION,
            data=data,
            document_id=customer_id,
        )

        return customer_id

    def get_all_customers(self):
        """Return all customers ordered by name."""

        customers = self.firestore.list_documents(
            collection=self.COLLECTION
        )

        return sorted(
            customers,
            key=lambda customer: customer.get(
                "customer_name", ""
            ).casefold(),
        )

    def get_customer_by_id(self, customer_id):
        """Return a customer using their document ID."""

        return self.firestore.get_document(
            collection=self.COLLECTION,
            document_id=str(customer_id),
        )

    def search_customers(self, search_term):
        """Search customers by name, phone number, or email."""

        if not isinstance(search_term, str):
            raise ValueError("Search term must be a string.")

        search_term = search_term.strip().casefold()

        if not search_term:
            return []

        customers = self.get_all_customers()

        return [
            customer
            for customer in customers
            if search_term in (
                customer.get("customer_name") or ""
            ).casefold()
            or search_term in (
                customer.get("phone") or ""
            ).casefold()
            or search_term in (
                customer.get("email") or ""
            ).casefold()
        ]

    def update_customer(self, customer_id, **updates):
        """Update the supplied customer fields."""

        if not updates:
            raise ValueError("At least one field must be provided.")

        invalid_fields = (
            set(updates) - self.ALLOWED_UPDATE_FIELDS
        )

        if invalid_fields:
            raise ValueError(
                f"Invalid customer fields: "
                f"{', '.join(sorted(invalid_fields))}"
            )

        if "customer_name" in updates:
            updates["customer_name"] = self._validate_name(
                updates["customer_name"]
            )

        for field in ("phone", "email", "address"):
            if field in updates:
                updates[field] = self._clean_optional(
                    updates[field]
                )

        updates["updated_at"] = self._timestamp()

        return self.firestore.update_document(
            collection=self.COLLECTION,
            document_id=str(customer_id),
            data=updates,
        )
