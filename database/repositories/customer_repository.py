# MediStock - Customer Repository

from database.sqlite_manager import execute_query, fetch_one, fetch_all


class CustomerRepository:
    """Handles all SQLite database operations for customers."""

    ALLOWED_UPDATE_FIELDS = {
        "customer_name",
        "phone",
        "email",
        "address",
    }

    @staticmethod
    def _clean_optional(value):
        """Convert blank optional strings to None."""
        if value is None:
            return None

        if not isinstance(value, str):
            raise ValueError("Optional customer details must be strings.")

        value = value.strip()
        return value if value else None

    @staticmethod
    def _validate_name(customer_name):
        if not isinstance(customer_name, str) or not customer_name.strip():
            raise ValueError("Customer name cannot be empty.")

        return customer_name.strip()

    def add_customer(
        self,
        customer_name,
        phone=None,
        email=None,
        address=None,
    ):
        """Add a new customer and return the generated customer ID."""

        customer_name = self._validate_name(customer_name)
        phone = self._clean_optional(phone)
        email = self._clean_optional(email)
        address = self._clean_optional(address)

        cursor = execute_query(
            """
            INSERT INTO customers (
                customer_name,
                phone,
                email,
                address
            )
            VALUES (?, ?, ?, ?)
            """,
            (customer_name, phone, email, address),
        )

        return cursor.lastrowid

    def get_all_customers(self):
        """Return all customers ordered by name."""

        return fetch_all(
            """
            SELECT *
            FROM customers
            ORDER BY customer_name COLLATE NOCASE
            """
        )

    def get_customer_by_id(self, customer_id):
        """Return a customer using their ID."""

        return fetch_one(
            """
            SELECT *
            FROM customers
            WHERE customer_id = ?
            """,
            (customer_id,),
        )

    def search_customers(self, search_term):
        """Search customers by name, phone number, or email."""

        if not isinstance(search_term, str):
            raise ValueError("Search term must be a string.")

        search_term = search_term.strip()

        if not search_term:
            return []

        pattern = f"%{search_term}%"

        return fetch_all(
            """
            SELECT *
            FROM customers
            WHERE customer_name LIKE ?
               OR phone LIKE ?
               OR email LIKE ?
            ORDER BY customer_name COLLATE NOCASE
            """,
            (pattern, pattern, pattern),
        )

    def update_customer(self, customer_id, **updates):
        """Update the supplied customer fields."""

        if not updates:
            raise ValueError("At least one field must be provided.")

        invalid_fields = set(updates) - self.ALLOWED_UPDATE_FIELDS

        if invalid_fields:
            raise ValueError(
                f"Invalid customer fields: {', '.join(sorted(invalid_fields))}"
            )

        if "customer_name" in updates:
            updates["customer_name"] = self._validate_name(
                updates["customer_name"]
            )

        for field in ("phone", "email", "address"):
            if field in updates:
                updates[field] = self._clean_optional(updates[field])

        set_clause = ", ".join(
            f"{field} = ?" for field in updates
        )

        values = list(updates.values())
        values.append(customer_id)

        cursor = execute_query(
            f"""
            UPDATE customers
            SET {set_clause}
            WHERE customer_id = ?
            """,
            tuple(values),
        )

        return cursor.rowcount

