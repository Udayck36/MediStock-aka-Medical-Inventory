# ==========================================
# MediStock - Batch Repository
# ==========================================

from uuid import uuid4

from database.money import from_paise, to_paise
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
    record_stock_movement,
    sync_inventory_summary,
)


class BatchRepository:
    """Handle database operations related to medicine batches."""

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
        movement_type="initial",
    ):
        """Add a new batch for an existing medicine."""
        if not isinstance(batch_number, str) or not batch_number.strip():
            raise ValueError("Batch number cannot be empty.")

        if not isinstance(expiry_date, str) or not expiry_date.strip():
            raise ValueError("Expiry date cannot be empty.")

        purchase_paise = to_paise(purchase_price)
        selling_paise = to_paise(selling_price)

        if purchase_paise < 0 or selling_paise < 0:
            raise ValueError("Prices cannot be negative.")

        if type(quantity) is not int or quantity < 0:
            raise ValueError("Quantity must be a non-negative integer.")

        if selling_paise < purchase_paise:
            raise ValueError(
                "Selling price cannot be less than purchase price."
            )

        batch_uuid = str(uuid4())
        device = get_device_id()
        purchase_val = from_paise(purchase_paise)
        selling_val = from_paise(selling_paise)

        with ensure_transaction():
            cursor = execute_query(
                """
                INSERT INTO batches (
                    uuid,
                    medicine_id,
                    batch_number,
                    manufacturing_date,
                    expiry_date,
                    received_date,
                    purchase_price,
                    selling_price,
                    purchase_price_paise,
                    selling_price_paise,
                    quantity,
                    version,
                    last_modified_by,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                """,
                (
                    batch_uuid,
                    medicine_id,
                    batch_number.strip(),
                    manufacturing_date,
                    expiry_date.strip(),
                    received_date,
                    purchase_val,
                    selling_val,
                    purchase_paise,
                    selling_paise,
                    quantity,
                    device,
                ),
            )
            batch_id = cursor.lastrowid
            med = fetch_one("SELECT uuid FROM medicines WHERE medicine_id = ?", (medicine_id,))
            med_uuid = med["uuid"] if med else None

            if quantity > 0:
                record_stock_movement(
                    medicine_id=medicine_id,
                    batch_id=batch_id,
                    movement_type=movement_type if movement_type in ("initial", "purchase") else "initial",
                    quantity_delta=quantity,
                    balance_after=quantity,
                    reference_type="batch",
                    reference_uuid=batch_uuid,
                    notes=f"Added batch {batch_number.strip()}",
                )
            else:
                sync_inventory_summary(medicine_id)

            payload = {
                "document_id": batch_uuid,
                "medicine_id": medicine_id,
                "medicine_uuid": med_uuid,
                "batch_number": batch_number.strip(),
                "manufacturing_date": manufacturing_date,
                "expiry_date": expiry_date.strip(),
                "received_date": received_date,
                "purchase_price": purchase_val,
                "selling_price": selling_val,
                "purchase_price_paise": purchase_paise,
                "selling_price_paise": selling_paise,
                "quantity": quantity,
                "version": 1,
            }
            record_audit_log("create", "batch", batch_id, batch_uuid, None, payload)
            enqueue_sync_event("batches", batch_uuid, "upsert", payload, base_version=1)
            return batch_id

    def get_all_batches(self, include_inactive=False):
        """Retrieve all batches with their medicine names."""
        where_clause = "WHERE b.deleted_at IS NULL" if include_inactive else "WHERE m.is_active = 1 AND m.deleted_at IS NULL AND b.deleted_at IS NULL"
        return fetch_all(
            f"""
            SELECT
                b.*,
                m.medicine_name,
                m.unit_name,
                m.pack_name,
                m.units_per_pack
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            {where_clause}
            ORDER BY b.created_at DESC
            """
        )

    def get_batch_by_id(self, batch_id):
        """Retrieve a batch using its ID."""
        return fetch_one(
            """
            SELECT
                b.*,
                m.medicine_name,
                m.unit_name,
                m.pack_name,
                m.units_per_pack
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            WHERE b.batch_id = ?
            """,
            (batch_id,),
        )

    def get_batches_by_medicine(self, medicine_id):
        """Retrieve all batches belonging to a medicine."""
        return fetch_all(
            """
            SELECT *
            FROM batches
            WHERE medicine_id = ?
              AND deleted_at IS NULL
            ORDER BY expiry_date ASC
            """,
            (medicine_id,),
        )

    def search_batches(self, search_term):
        """Search batches using batch number or medicine name."""
        if not isinstance(search_term, str):
            raise ValueError("Search term must be text.")

        search_pattern = f"%{search_term.strip()}%"
        return fetch_all(
            """
            SELECT
                b.*,
                m.medicine_name,
                m.unit_name,
                m.pack_name,
                m.units_per_pack
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            WHERE b.deleted_at IS NULL
              AND (b.batch_number LIKE ? OR m.medicine_name LIKE ?)
            ORDER BY b.created_at DESC
            """,
            (search_pattern, search_pattern),
        )

    def update_batch(self, batch_id, **updates):
        """Update selected batch details."""
        allowed_fields = {
            "batch_number",
            "manufacturing_date",
            "expiry_date",
            "received_date",
            "purchase_price",
            "selling_price",
            "quantity",
        }

        if not updates:
            raise ValueError("No batch details provided for updating.")

        invalid_fields = set(updates) - allowed_fields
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
            expiry = updates["expiry_date"]
            if not isinstance(expiry, str) or not expiry.strip():
                raise ValueError("Expiry date cannot be empty.")
            updates["expiry_date"] = expiry.strip()

        if "quantity" in updates:
            quantity = updates["quantity"]
            if type(quantity) is not int or quantity < 0:
                raise ValueError("Quantity must be a non-negative integer.")

        for field in ("purchase_price", "selling_price"):
            if field in updates:
                price = updates[field]
                if isinstance(price, bool) or not isinstance(price, (int, float)):
                    raise ValueError(f"{field} must be a number.")
                if price < 0:
                    raise ValueError(f"{field} cannot be negative.")
                paise_val = to_paise(price)
                updates[field] = from_paise(paise_val)
                updates[f"{field}_paise"] = paise_val

        current_batch = self.get_batch_by_id(batch_id)
        if current_batch is None:
            return 0

        purchase_paise = updates.get("purchase_price_paise", to_paise(current_batch["purchase_price"]))
        selling_paise = updates.get("selling_price_paise", to_paise(current_batch["selling_price"]))
        if selling_paise < purchase_paise:
            raise ValueError("Selling price cannot be less than purchase price.")

        new_version = int(current_batch["version"] or 1) + 1
        set_clause = ", ".join(f"{field} = ?" for field in updates)
        values = list(updates.values()) + [new_version, get_device_id(), batch_id]

        with ensure_transaction():
            cursor = execute_query(
                f"""
                UPDATE batches
                SET {set_clause},
                    version = ?,
                    last_modified_by = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE batch_id = ?
                """,
                tuple(values),
            )
            if "quantity" in updates:
                delta = int(updates["quantity"]) - int(current_batch["quantity"])
                if delta != 0:
                    record_stock_movement(
                        medicine_id=current_batch["medicine_id"],
                        batch_id=batch_id,
                        movement_type="adjustment",
                        quantity_delta=delta,
                        balance_after=int(updates["quantity"]),
                        reference_type="batch_update",
                        reference_uuid=current_batch["uuid"],
                    )
                else:
                    sync_inventory_summary(current_batch["medicine_id"])
            elif "expiry_date" in updates or "batch_number" in updates:
                sync_inventory_summary(current_batch["medicine_id"])
            updated = self.get_batch_by_id(batch_id)
            b_uuid = updated["uuid"]
            record_audit_log("update", "batch", batch_id, b_uuid, dict(current_batch), dict(updated))
            enqueue_sync_event("batches", b_uuid, "upsert", dict(updated), base_version=new_version)
            return cursor.rowcount

    def remove_batch(self, batch_id):
        """Soft-remove a batch while preserving sales history and refreshing inventory."""
        current_batch = self.get_batch_by_id(batch_id)
        if current_batch is None or current_batch["deleted_at"] is not None:
            return 0
        new_version = int(current_batch["version"] or 1) + 1
        with ensure_transaction():
            cursor = execute_query(
                """
                UPDATE batches
                SET deleted_at = CURRENT_TIMESTAMP,
                    version = ?,
                    last_modified_by = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE batch_id = ? AND deleted_at IS NULL
                """,
                (new_version, get_device_id(), batch_id),
            )
            sync_inventory_summary(current_batch["medicine_id"])
            b_uuid = current_batch["uuid"]
            record_audit_log(
                "delete",
                "batch",
                batch_id,
                b_uuid,
                dict(current_batch),
                {"deleted_at": "removed", "version": new_version},
            )
            enqueue_sync_event(
                "batches",
                b_uuid,
                "delete",
                {
                    "document_id": b_uuid,
                    "medicine_id": current_batch["medicine_id"],
                    "batch_number": current_batch["batch_number"],
                    "version": new_version,
                },
                base_version=new_version,
            )
            return cursor.rowcount

    def get_expired_batches(self):
        """Retrieve all active batches whose expiry date is before today."""
        return fetch_all(
            """
            SELECT
                b.*,
                m.medicine_name,
                m.unit_name
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            WHERE date(trim(b.expiry_date)) < date('now', 'localtime')
              AND b.quantity > 0
              AND m.is_active = 1
              AND m.deleted_at IS NULL
              AND b.deleted_at IS NULL
            ORDER BY date(trim(b.expiry_date)) ASC, b.batch_id ASC
            """
        )

    def get_expiring_batches(self, days=30):
        """Retrieve all active batches expiring within the specified number of days."""
        if type(days) is not int or days < 0:
            raise ValueError("Days must be a non-negative integer.")

        return fetch_all(
            """
            SELECT
                b.*,
                m.medicine_name,
                m.unit_name
            FROM batches b
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            WHERE date(trim(b.expiry_date)) >= date('now', 'localtime')
              AND date(trim(b.expiry_date)) <= date('now', 'localtime', ?)
              AND b.quantity > 0
              AND m.is_active = 1
              AND m.deleted_at IS NULL
              AND b.deleted_at IS NULL
            ORDER BY date(trim(b.expiry_date)) ASC, b.batch_id ASC
            """,
            (f"+{days} days",),
        )

    def get_available_stock(self, medicine_id):
        """Calculate sellable stock, excluding expired batches."""
        result = fetch_one(
            """
            SELECT COALESCE(SUM(quantity), 0) AS available_quantity
            FROM batches
            WHERE medicine_id = ?
              AND quantity > 0
              AND deleted_at IS NULL
              AND date(trim(expiry_date)) >= date('now', 'localtime')
            """,
            (medicine_id,),
        )
        return result["available_quantity"]

    def deduct_stock(self, batch_id, quantity, reference_type="sale", reference_uuid=None):
        """Safely deduct stock from a non-expired batch and log stock movement + outbox delta."""
        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Quantity must be a positive integer.")

        with ensure_transaction():
            before = fetch_one("SELECT * FROM batches WHERE batch_id = ?", (batch_id,))
            cursor = execute_query(
                """
                UPDATE batches
                SET quantity = quantity - ?,
                    version = version + 1,
                    last_modified_by = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE batch_id = ?
                  AND quantity >= ?
                  AND deleted_at IS NULL
                  AND date(trim(expiry_date)) >= date('now', 'localtime')
                """,
                (quantity, get_device_id(), batch_id, quantity),
            )

            if cursor.rowcount == 0 or before is None:
                raise ValueError(
                    "Insufficient stock, expired batch, or batch not found."
                )

            after = fetch_one("SELECT * FROM batches WHERE batch_id = ?", (batch_id,))
            record_stock_movement(
                medicine_id=after["medicine_id"],
                batch_id=batch_id,
                movement_type="sale" if reference_type == "sale" else "adjustment",
                quantity_delta=-quantity,
                balance_after=int(after["quantity"]),
                reference_type=reference_type,
                reference_uuid=reference_uuid,
            )
            enqueue_sync_event(
                "batches",
                after["uuid"],
                "stock_delta",
                {
                    "document_id": after["uuid"],
                    "medicine_id": after["medicine_id"],
                    "batch_number": after["batch_number"],
                    "quantity_delta": -quantity,
                    "quantity": int(after["quantity"]),
                    "version": int(after["version"]),
                    "reference_uuid": reference_uuid,
                },
                base_version=int(before["version"] or 1),
            )
            return True
