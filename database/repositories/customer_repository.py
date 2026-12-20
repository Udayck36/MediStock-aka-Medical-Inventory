# MediStock - Customer Repository

from uuid import uuid4

from database.sqlite_manager import ensure_transaction, execute_query, fetch_all, fetch_one
from database.workspace_events import enqueue_sync_event, get_device_id, record_audit_log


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
        cust_uuid = str(uuid4())
        device = get_device_id()

        with ensure_transaction():
            cursor = execute_query(
                """
                INSERT INTO customers (
                    uuid,
                    customer_name,
                    phone,
                    email,
                    address,
                    version,
                    last_modified_by,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                """,
                (cust_uuid, customer_name, phone, email, address, device),
            )
            cust_id = cursor.lastrowid
            payload = {
                "document_id": cust_uuid,
                "customer_name": customer_name,
                "phone": phone,
                "email": email,
                "address": address,
                "version": 1,
            }
            record_audit_log("create", "customer", cust_id, cust_uuid, None, payload)
            enqueue_sync_event("customers", cust_uuid, "upsert", payload, base_version=1)
            return cust_id

    def get_all_customers(self):
        return fetch_all(
            """
            SELECT *
            FROM customers
            WHERE deleted_at IS NULL
            ORDER BY customer_name COLLATE NOCASE
            """
        )

    def get_customer_by_id(self, customer_id):
        return fetch_one(
            """
            SELECT *
            FROM customers
            WHERE customer_id = ?
            """,
            (customer_id,),
        )

    def search_customers(self, search_term):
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
            WHERE deleted_at IS NULL
              AND (customer_name LIKE ? OR phone LIKE ? OR email LIKE ?)
            ORDER BY customer_name COLLATE NOCASE
            """,
            (pattern, pattern, pattern),
        )

    def update_customer(self, customer_id, **updates):
        if not updates:
            raise ValueError("At least one field must be provided.")
        invalid_fields = set(updates) - self.ALLOWED_UPDATE_FIELDS
        if invalid_fields:
            raise ValueError(
                f"Invalid customer fields: {', '.join(sorted(invalid_fields))}"
            )
        if "customer_name" in updates:
            updates["customer_name"] = self._validate_name(updates["customer_name"])
        for field in ("phone", "email", "address"):
            if field in updates:
                updates[field] = self._clean_optional(updates[field])

        existing = self.get_customer_by_id(customer_id)
        if existing is None:
            return 0
        new_version = int(existing["version"] or 1) + 1
        set_clause = ", ".join(f"{field} = ?" for field in updates)
        values = list(updates.values()) + [new_version, get_device_id(), customer_id]

        with ensure_transaction():
            cursor = execute_query(
                f"""
                UPDATE customers
                SET {set_clause},
                    version = ?,
                    last_modified_by = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE customer_id = ?
                """,
                tuple(values),
            )
            updated = self.get_customer_by_id(customer_id)
            c_uuid = updated["uuid"]
            record_audit_log("update", "customer", customer_id, c_uuid, dict(existing), dict(updated))
            enqueue_sync_event("customers", c_uuid, "upsert", dict(updated), base_version=new_version)
            return cursor.rowcount

    def remove_customer(self, customer_id):
        """
        Soft-remove a customer while preserving historical sales/credit integrity.

        Blocks removal if the customer still has an unpaid pending/partial credit balance.
        Enqueues a Firestore soft-delete event for authenticated accounts only.
        """
        existing = self.get_customer_by_id(customer_id)
        if existing is None or existing["deleted_at"] is not None:
            raise ValueError("Customer not found.")

        outstanding = fetch_one(
            """
            SELECT COALESCE(SUM(pending_amount_paise), 0) AS pending_paise, COUNT(*) AS open_count
            FROM credits
            WHERE customer_id = ?
              AND deleted_at IS NULL
              AND status IN ('pending', 'partial')
              AND pending_amount_paise > 0
            """,
            (customer_id,),
        )
        if outstanding and int(outstanding["open_count"] or 0) > 0:
            pending_rs = int(outstanding["pending_paise"] or 0) / 100.0
            raise ValueError(
                f"Cannot remove '{existing['customer_name']}' because they have "
                f"{int(outstanding['open_count'])} unpaid credit account(s) totaling ₹{pending_rs:.2f}. "
                "Please settle the balance before removing this customer."
            )

        new_version = int(existing["version"] or 1) + 1
        device = get_device_id()
        with ensure_transaction():
            cursor = execute_query(
                """
                UPDATE customers
                SET deleted_at = CURRENT_TIMESTAMP,
                    version = ?,
                    last_modified_by = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE customer_id = ?
                  AND deleted_at IS NULL
                """,
                (new_version, device, customer_id),
            )
            if cursor.rowcount == 0:
                return 0
            updated = self.get_customer_by_id(customer_id)
            c_uuid = updated["uuid"]
            payload = {
                "document_id": c_uuid,
                "customer_name": updated["customer_name"],
                "phone": updated["phone"],
                "email": updated["email"],
                "address": updated["address"],
                "deleted_at": updated["deleted_at"],
                "version": new_version,
            }
            record_audit_log("delete", "customer", customer_id, c_uuid, dict(existing), payload)
            enqueue_sync_event("customers", c_uuid, "delete", payload, base_version=new_version)
            return cursor.rowcount
