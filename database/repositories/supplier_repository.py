from uuid import uuid4

from database.money import from_paise, mul_paise, to_paise
from database.sqlite_manager import ensure_transaction, execute_query, fetch_all, fetch_one
from database.workspace_events import enqueue_sync_event, get_device_id, record_audit_log


class SupplierRepository:
    """Handle SQLite operations for suppliers and purchase orders."""

    def add_supplier(
        self,
        supplier_name,
        contact_person=None,
        phone=None,
        email=None,
        address=None,
        preferred_categories=None,
        lead_time_days=3,
    ):
        if not isinstance(supplier_name, str) or not supplier_name.strip():
            raise ValueError("Supplier name cannot be empty.")
        if type(lead_time_days) is not int or lead_time_days < 0:
            raise ValueError("Lead time days must be a non-negative integer.")

        sup_uuid = str(uuid4())
        with ensure_transaction():
            cursor = execute_query(
                """
                INSERT INTO suppliers (
                    uuid,
                    supplier_name,
                    contact_person,
                    phone,
                    email,
                    address,
                    preferred_categories,
                    lead_time_days,
                    version,
                    last_modified_by,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                """,
                (
                    sup_uuid,
                    supplier_name.strip(),
                    contact_person.strip() if isinstance(contact_person, str) and contact_person.strip() else None,
                    phone.strip() if isinstance(phone, str) and phone.strip() else None,
                    email.strip() if isinstance(email, str) and email.strip() else None,
                    address.strip() if isinstance(address, str) and address.strip() else None,
                    preferred_categories.strip() if isinstance(preferred_categories, str) and preferred_categories.strip() else None,
                    lead_time_days,
                    get_device_id(),
                ),
            )
            sup_id = cursor.lastrowid
            record_audit_log("create", "supplier", sup_id, sup_uuid, None, {"supplier_name": supplier_name.strip()})
            enqueue_sync_event("suppliers", sup_uuid, "upsert", {"document_id": sup_uuid, "supplier_name": supplier_name.strip(), "lead_time_days": lead_time_days, "version": 1}, base_version=1)
            return sup_id

    def get_all_suppliers(self, include_inactive=False):
        where = "" if include_inactive else "WHERE is_active = 1"
        return fetch_all(
            f"""
            SELECT *
            FROM suppliers
            {where}
            ORDER BY supplier_name ASC
            """
        )

    def get_supplier_by_id(self, supplier_id):
        return fetch_one(
            "SELECT * FROM suppliers WHERE supplier_id = ?",
            (supplier_id,),
        )

    def deactivate_supplier(self, supplier_id):
        cursor = execute_query(
            "UPDATE suppliers SET is_active = 0 WHERE supplier_id = ?",
            (supplier_id,),
        )
        return cursor.rowcount

    def create_purchase_order(
        self,
        supplier_id,
        total_cost,
        expected_date=None,
        notes=None,
        status="draft",
    ):
        total_paise = to_paise(total_cost)
        po_uuid = str(uuid4())
        with ensure_transaction():
            cursor = execute_query(
                """
                INSERT INTO purchase_orders (
                    uuid,
                    supplier_id,
                    status,
                    total_cost,
                    total_cost_paise,
                    expected_date,
                    notes,
                    version,
                    last_modified_by,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                """,
                (po_uuid, supplier_id, status, from_paise(total_paise), total_paise, expected_date, notes, get_device_id()),
            )
            po_id = cursor.lastrowid
            po_payload = {
                "document_id": po_uuid,
                "po_id": po_id,
                "supplier_id": supplier_id,
                "status": status,
                "total_cost": from_paise(total_paise),
                "total_cost_paise": total_paise,
                "expected_date": expected_date,
                "notes": notes,
                "version": 1,
            }
            record_audit_log("create", "purchase_order", po_id, po_uuid, None, po_payload)
            enqueue_sync_event("purchases", po_uuid, "upsert", po_payload, base_version=1)
            return po_id

    def add_purchase_order_item(self, po_id, medicine_id, quantity, unit_cost):
        unit_paise = to_paise(unit_cost)
        line_paise = mul_paise(unit_paise, quantity)
        cursor = execute_query(
            """
            INSERT INTO purchase_order_items (
                uuid,
                po_id,
                medicine_id,
                quantity,
                unit_cost,
                line_total,
                unit_cost_paise,
                line_total_paise
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (str(uuid4()), po_id, medicine_id, int(quantity), from_paise(unit_paise), from_paise(line_paise), unit_paise, line_paise),
        )
        return cursor.lastrowid

    def get_all_purchase_orders(self):
        return fetch_all(
            """
            SELECT
                po.*,
                s.supplier_name,
                (
                    SELECT COUNT(*)
                    FROM purchase_order_items poi
                    WHERE poi.po_id = po.po_id
                ) AS item_count
            FROM purchase_orders po
            JOIN suppliers s ON po.supplier_id = s.supplier_id
            ORDER BY po.po_id DESC
            """
        )

    def get_purchase_order_by_id(self, po_id):
        return fetch_one(
            """
            SELECT po.*, s.supplier_name
            FROM purchase_orders po
            JOIN suppliers s ON po.supplier_id = s.supplier_id
            WHERE po.po_id = ?
            """,
            (po_id,),
        )

    def get_purchase_order_items(self, po_id):
        return fetch_all(
            """
            SELECT
                poi.*,
                m.medicine_name,
                m.unit_name
            FROM purchase_order_items poi
            JOIN medicines m ON poi.medicine_id = m.medicine_id
            WHERE poi.po_id = ?
            ORDER BY poi.po_item_id ASC
            """,
            (po_id,),
        )

    def update_purchase_order_status(self, po_id, status, received_at=None):
        with ensure_transaction():
            existing = self.get_purchase_order_by_id(po_id)
            if existing is None:
                return 0
            new_version = int(existing["version"] or 1) + 1
            if received_at is not None:
                cursor = execute_query(
                    """
                    UPDATE purchase_orders
                    SET status = ?, received_at = ?, version = ?, last_modified_by = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE po_id = ?
                    """,
                    (status, received_at, new_version, get_device_id(), po_id),
                )
            else:
                cursor = execute_query(
                    """
                    UPDATE purchase_orders
                    SET status = ?, version = ?, last_modified_by = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE po_id = ?
                    """,
                    (status, new_version, get_device_id(), po_id),
                )
            updated = self.get_purchase_order_by_id(po_id)
            po_uuid = updated["uuid"]
            po_payload = {
                "document_id": po_uuid,
                "po_id": po_id,
                "supplier_id": updated["supplier_id"],
                "status": updated["status"],
                "received_at": updated["received_at"],
                "total_cost": updated["total_cost"],
                "total_cost_paise": updated["total_cost_paise"],
                "expected_date": updated["expected_date"],
                "notes": updated["notes"],
                "version": new_version,
            }
            record_audit_log("update", "purchase_order", po_id, po_uuid, {"status": existing["status"]}, po_payload)
            enqueue_sync_event("purchases", po_uuid, "upsert", po_payload, base_version=new_version)
            return cursor.rowcount
