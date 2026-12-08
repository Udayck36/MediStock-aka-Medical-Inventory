# ==========================================
# MediStock - Medicine Repository
# ==========================================

from database.sqlite_manager import (
    execute_query,
    fetch_one,
    fetch_all
)


class MedicineRepository:
    """Handle database operations related to medicines."""

    def add_medicine(
        self,
        medicine_name,
        category=None,
        manufacturer=None,
        description=None,
        minimum_stock=0,
        unit_name="unit",
        pack_name="pack",
        units_per_pack=1,
    ):
        """Add a new medicine to the database."""

        if not isinstance(medicine_name, str) or not medicine_name.strip():
            raise ValueError("Medicine name cannot be empty.")

        if type(minimum_stock) is not int or minimum_stock < 0:
            raise ValueError("Minimum stock must be a non-negative integer.")

        for field_name, value in (("unit_name", unit_name), ("pack_name", pack_name)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name.replace('_', ' ').title()} cannot be empty.")

        if type(units_per_pack) is not int or units_per_pack < 1:
            raise ValueError("Units per pack must be a positive integer.")

        cursor = execute_query(
            """
            INSERT INTO medicines (
                medicine_name,
                category,
                manufacturer,
                description,
                unit_name,
                pack_name,
                units_per_pack,
                minimum_stock,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (
                medicine_name.strip(),
                category,
                manufacturer,
                description,
                unit_name.strip(),
                pack_name.strip(),
                units_per_pack,
                minimum_stock
            )
        )

        return cursor.lastrowid

    def get_all_medicines(self, include_inactive=False):
        """Retrieve all medicines, active by default."""

        if include_inactive:
            return fetch_all(
                """
                SELECT *
                FROM medicines
                ORDER BY medicine_name
                """
            )

        return fetch_all(
            """
            SELECT *
            FROM medicines
            WHERE is_active = 1
            ORDER BY medicine_name
            """
        )

    def get_medicine_by_id(self, medicine_id):
        """Retrieve one medicine using its ID."""

        return fetch_one(
            """
            SELECT *
            FROM medicines
            WHERE medicine_id = ?
            """,
            (medicine_id,)
        )

    def search_medicines(self, search_term):
        """Search active medicines by name."""

        if not isinstance(search_term, str):
            raise ValueError("Search term must be text.")

        return fetch_all(
            """
            SELECT *
            FROM medicines
            WHERE is_active = 1
              AND medicine_name LIKE ?
            ORDER BY medicine_name
            """,
            (f"%{search_term.strip()}%",)
        )

    def update_medicine(self, medicine_id, **updates):
        """Update selected medicine fields."""

        allowed_fields = {
            "medicine_name",
            "category",
            "manufacturer",
            "description",
            "unit_name",
            "pack_name",
            "units_per_pack",
            "minimum_stock"
        }

        if not updates:
            raise ValueError("No medicine details provided for updating.")

        invalid_fields = set(updates) - allowed_fields

        if invalid_fields:
            raise ValueError(
                f"Invalid medicine fields: {', '.join(sorted(invalid_fields))}"
            )

        if "medicine_name" in updates:
            name = updates["medicine_name"]

            if not isinstance(name, str) or not name.strip():
                raise ValueError("Medicine name cannot be empty.")

            updates["medicine_name"] = name.strip()

        if "minimum_stock" in updates:
            stock = updates["minimum_stock"]

            if type(stock) is not int or stock < 0:
                raise ValueError(
                    "Minimum stock must be a non-negative integer."
                )

        for field_name in ("unit_name", "pack_name"):
            if field_name in updates:
                value = updates[field_name]
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(
                        f"{field_name.replace('_', ' ').title()} cannot be empty."
                    )
                updates[field_name] = value.strip()

        if "units_per_pack" in updates:
            units_per_pack = updates["units_per_pack"]
            if type(units_per_pack) is not int or units_per_pack < 1:
                raise ValueError("Units per pack must be a positive integer.")

        set_clause = ", ".join(
            f"{field} = ?" for field in updates
        )

        values = list(updates.values())
        values.append(medicine_id)

        cursor = execute_query(
            f"""
            UPDATE medicines
            SET {set_clause},
                updated_at = CURRENT_TIMESTAMP
            WHERE medicine_id = ?
            """,
            tuple(values)
        )

        return cursor.rowcount

    def deactivate_medicine(self, medicine_id):
        """Deactivate a medicine without deleting historical records."""

        cursor = execute_query(
            """
            UPDATE medicines
            SET is_active = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE medicine_id = ?
            """,
            (medicine_id,)
        )

        return cursor.rowcount
