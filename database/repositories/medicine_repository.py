# ==========================================
# MediStock - Medicine Repository
# ==========================================

from uuid import uuid4

from database.sqlite_manager import (
    ensure_transaction,
    execute_query,
    fetch_all,
    fetch_one,
)
from database.workspace_events import (
    enqueue_sync_event,
    get_device_id,
    record_audit_log,
    sync_inventory_summary,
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
        barcode=None,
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

        clean_barcode = barcode.strip() if isinstance(barcode, str) and barcode.strip() else None
        med_uuid = str(uuid4())
        device = get_device_id()

        with ensure_transaction():
            cursor = execute_query(
                """
                INSERT INTO medicines (
                    uuid,
                    medicine_name,
                    category,
                    manufacturer,
                    description,
                    unit_name,
                    pack_name,
                    units_per_pack,
                    minimum_stock,
                    barcode,
                    version,
                    last_modified_by,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                """,
                (
                    med_uuid,
                    medicine_name.strip(),
                    category,
                    manufacturer,
                    description,
                    unit_name.strip(),
                    pack_name.strip(),
                    units_per_pack,
                    minimum_stock,
                    clean_barcode,
                    device,
                ),
            )
            med_id = cursor.lastrowid
            sync_inventory_summary(med_id)
            payload = {
                "document_id": med_uuid,
                "medicine_name": medicine_name.strip(),
                "category": category,
                "manufacturer": manufacturer,
                "description": description,
                "unit_name": unit_name.strip(),
                "pack_name": pack_name.strip(),
                "units_per_pack": units_per_pack,
                "minimum_stock": minimum_stock,
                "barcode": clean_barcode,
                "is_active": 1,
                "version": 1,
            }
            record_audit_log("create", "medicine", med_id, med_uuid, None, payload)
            enqueue_sync_event("medicines", med_uuid, "upsert", payload, base_version=1)
            return med_id

    def get_all_medicines(self, include_inactive=False):
        """Retrieve all medicines, active by default."""
        if include_inactive:
            return fetch_all(
                """
                SELECT *
                FROM medicines
                WHERE deleted_at IS NULL
                ORDER BY medicine_name
                """
            )

        return fetch_all(
            """
            SELECT *
            FROM medicines
            WHERE is_active = 1 AND deleted_at IS NULL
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
            (medicine_id,),
        )

    def get_medicine_by_uuid(self, med_uuid):
        return fetch_one(
            "SELECT * FROM medicines WHERE uuid = ?",
            (med_uuid,),
        )

    def get_medicine_by_barcode(self, barcode):
        """Retrieve an active medicine by its barcode."""
        if not isinstance(barcode, str) or not barcode.strip():
            return None
        return fetch_one(
            """
            SELECT *
            FROM medicines
            WHERE is_active = 1
              AND deleted_at IS NULL
              AND barcode = ?
            """,
            (barcode.strip(),),
        )

    def search_medicines(self, search_term):
        """Search active medicines by name or barcode."""
        if not isinstance(search_term, str):
            raise ValueError("Search term must be text.")

        pattern = f"%{search_term.strip()}%"
        return fetch_all(
            """
            SELECT *
            FROM medicines
            WHERE is_active = 1
              AND deleted_at IS NULL
              AND (medicine_name LIKE ? OR COALESCE(barcode, '') LIKE ?)
            ORDER BY medicine_name
            """,
            (pattern, pattern),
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
            "minimum_stock",
            "barcode",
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
                raise ValueError("Minimum stock must be a non-negative integer.")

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

        if "barcode" in updates:
            raw_barcode = updates["barcode"]
            updates["barcode"] = (
                raw_barcode.strip()
                if isinstance(raw_barcode, str) and raw_barcode.strip()
                else None
            )

        existing = self.get_medicine_by_id(medicine_id)
        if existing is None:
            return 0

        new_version = int(existing["version"] or 1) + 1
        set_clause = ", ".join(f"{field} = ?" for field in updates)
        values = list(updates.values()) + [new_version, get_device_id(), medicine_id]

        with ensure_transaction():
            cursor = execute_query(
                f"""
                UPDATE medicines
                SET {set_clause},
                    version = ?,
                    last_modified_by = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE medicine_id = ?
                """,
                tuple(values),
            )
            updated = self.get_medicine_by_id(medicine_id)
            med_uuid = updated["uuid"]
            payload = dict(updated)
            record_audit_log("update", "medicine", medicine_id, med_uuid, dict(existing), payload)
            enqueue_sync_event("medicines", med_uuid, "upsert", payload, base_version=new_version)
            return cursor.rowcount

    def deactivate_medicine(self, medicine_id):
        """Soft-deactivate a medicine without deleting historical records."""
        existing = self.get_medicine_by_id(medicine_id)
        if existing is None:
            return 0
        new_version = int(existing["version"] or 1) + 1
        with ensure_transaction():
            cursor = execute_query(
                """
                UPDATE medicines
                SET is_active = 0,
                    deleted_at = CURRENT_TIMESTAMP,
                    version = ?,
                    last_modified_by = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE medicine_id = ?
                """,
                (new_version, get_device_id(), medicine_id),
            )
            updated = self.get_medicine_by_id(medicine_id)
            med_uuid = updated["uuid"]
            record_audit_log(
                "delete",
                "medicine",
                medicine_id,
                med_uuid,
                {"is_active": existing["is_active"]},
                {"is_active": 0, "deleted_at": updated["deleted_at"]},
            )
            enqueue_sync_event(
                "medicines",
                med_uuid,
                "delete",
                {"document_id": med_uuid, "is_active": 0, "deleted_at": updated["deleted_at"], "version": new_version},
                base_version=new_version,
            )
            return cursor.rowcount
