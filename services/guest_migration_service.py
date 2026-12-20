"""Safe Guest-to-Authenticated-Account inventory inspection, reconciliation & migration."""

import json
import sqlite3
from uuid import uuid4

from config.constants import GUEST_UID
from database.money import from_paise, to_paise
from database.schema import initialize_schema
from database.sqlite_manager import (
    get_account_db_path,
    get_guest_db_path,
    open_workspace_database,
    verify_database_integrity,
)
from database.workspace_events import enqueue_sync_event, get_device_id, record_audit_log, sync_inventory_summary
from firebase.firestore_service import FirestoreError, FirestoreService
from services.backup_service import BackupService
from services.sync_service import OutboxSyncService


class GuestMigrationService:
    """Detect Guest Mode data and safely migrate or isolate upon authentication."""

    def __init__(self, firestore=None):
        self.firestore = firestore or FirestoreService()

    @staticmethod
    def inspect_guest_inventory():
        guest_path = get_guest_db_path()
        if not guest_path.exists():
            return {"has_data": False, "medicines": 0, "batches": 0, "customers": 0, "sales": 0}
        conn = sqlite3.connect(str(guest_path), timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            def _cnt(tbl):
                row = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()
                return int(row[0]) if row else 0

            meds = conn.execute("SELECT COUNT(*) FROM medicines WHERE is_active = 1 AND deleted_at IS NULL").fetchone()[0]
            batches = _cnt("batches")
            customers = _cnt("customers")
            sales = _cnt("sales")
            has_data = any((meds, batches, customers, sales))
            return {
                "has_data": bool(has_data),
                "medicines": int(meds),
                "batches": int(batches),
                "customers": int(customers),
                "sales": int(sales),
            }
        except sqlite3.Error:
            return {"has_data": False, "medicines": 0, "batches": 0, "customers": 0, "sales": 0}
        finally:
            conn.close()

    def prepare_migration_plan(self, account_uid, session=None):
        """Validate guest DB, inspect destination account + cloud records, and detect duplicates."""
        guest_path = get_guest_db_path()
        if not guest_path.exists():
            raise FileNotFoundError("Guest workspace database was not found.")

        g_conn = sqlite3.connect(str(guest_path), timeout=10)
        g_conn.row_factory = sqlite3.Row
        try:
            ok, msg = verify_database_integrity(g_conn)
            if not ok:
                raise RuntimeError(f"Guest database integrity check failed: {msg}")
            initialize_schema(g_conn, workspace_uid=GUEST_UID)

            guest_meds = [dict(r) for r in g_conn.execute("SELECT * FROM medicines WHERE is_active = 1 AND deleted_at IS NULL").fetchall()]
            guest_batches = [dict(r) for r in g_conn.execute("SELECT * FROM batches WHERE deleted_at IS NULL").fetchall()]
            guest_customers = [dict(r) for r in g_conn.execute("SELECT * FROM customers WHERE deleted_at IS NULL").fetchall()]
            guest_sales = [dict(r) for r in g_conn.execute("SELECT * FROM sales WHERE deleted_at IS NULL").fetchall()]
        finally:
            g_conn.close()

        account_path = get_account_db_path(account_uid)
        existing_med_keys = set()
        existing_cust_keys = set()
        if account_path.exists():
            a_conn = sqlite3.connect(str(account_path), timeout=10)
            a_conn.row_factory = sqlite3.Row
            try:
                initialize_schema(a_conn, workspace_uid=account_uid)
                for m in a_conn.execute("SELECT uuid, medicine_name FROM medicines WHERE deleted_at IS NULL").fetchall():
                    existing_med_keys.add(m["medicine_name"].strip().casefold())
                    if m["uuid"]:
                        existing_med_keys.add(m["uuid"])
                for c in a_conn.execute("SELECT uuid, customer_name FROM customers WHERE deleted_at IS NULL").fetchall():
                    existing_cust_keys.add(c["customer_name"].strip().casefold())
                    if c["uuid"]:
                        existing_cust_keys.add(c["uuid"])
            finally:
                a_conn.close()

        cloud_meds = []
        if session is not None and session.id_token:
            try:
                cloud_meds = self.firestore.list_collection(account_uid, "medicines", session.id_token)
                for cm in cloud_meds:
                    if cm.get("medicine_name"):
                        existing_med_keys.add(str(cm["medicine_name"]).strip().casefold())
                    if cm.get("document_id"):
                        existing_med_keys.add(cm["document_id"])
            except FirestoreError:
                pass

        dup_meds = [
            m for m in guest_meds
            if m["medicine_name"].strip().casefold() in existing_med_keys or m.get("uuid") in existing_med_keys
        ]
        new_meds = [m for m in guest_meds if m not in dup_meds]
        dup_custs = [
            c for c in guest_customers
            if c["customer_name"].strip().casefold() in existing_cust_keys or c.get("uuid") in existing_cust_keys
        ]
        new_custs = [c for c in guest_customers if c not in dup_custs]

        return {
            "guest_medicines": len(guest_meds),
            "guest_batches": len(guest_batches),
            "guest_customers": len(guest_customers),
            "guest_sales": len(guest_sales),
            "cloud_medicines": len(cloud_meds),
            "new_medicines": len(new_meds),
            "duplicate_medicines": len(dup_meds),
            "new_customers": len(new_custs),
            "duplicate_customers": len(dup_custs),
        }

    def execute_guest_migration(self, account_uid, session=None, sync_to_cloud=True):
        """
        Migrate guest records into the authenticated account workspace atomically.

        Keeps the original guest database intact and preserves existing account/cloud records.
        """
        guest_path = get_guest_db_path()
        account_path = get_account_db_path(account_uid)

        BackupService.create_backup(reason="pre_guest_migration", uid=GUEST_UID, source_path=guest_path)
        if account_path.exists():
            BackupService.create_backup(reason="pre_guest_migration", uid=account_uid, source_path=account_path)

        g_conn = sqlite3.connect(str(guest_path), timeout=10)
        g_conn.row_factory = sqlite3.Row
        try:
            ok, msg = verify_database_integrity(g_conn)
            if not ok:
                raise RuntimeError(f"Guest database failed integrity check: {msg}")
            initialize_schema(g_conn, workspace_uid=GUEST_UID)
            guest_meds = [dict(r) for r in g_conn.execute("SELECT * FROM medicines WHERE is_active = 1 AND deleted_at IS NULL").fetchall()]
            guest_batches = [dict(r) for r in g_conn.execute("SELECT * FROM batches WHERE deleted_at IS NULL").fetchall()]
            guest_customers = [dict(r) for r in g_conn.execute("SELECT * FROM customers WHERE deleted_at IS NULL").fetchall()]
            guest_suppliers = [dict(r) for r in g_conn.execute("SELECT * FROM suppliers WHERE deleted_at IS NULL").fetchall()]
        finally:
            g_conn.close()

        conn = open_workspace_database(account_path, workspace_uid=account_uid)
        initialize_schema(conn, workspace_uid=account_uid)

        med_id_map = {}
        imported_meds = 0
        imported_batches = 0
        imported_customers = 0
        device = get_device_id()

        try:
            conn.execute("BEGIN IMMEDIATE")

            for m in guest_meds:
                existing = conn.execute(
                    "SELECT medicine_id, uuid FROM medicines WHERE LOWER(medicine_name) = LOWER(?) AND deleted_at IS NULL",
                    (m["medicine_name"],),
                ).fetchone()
                if existing is not None:
                    med_id_map[m["medicine_id"]] = existing["medicine_id"]
                    continue

                med_uuid = m.get("uuid") or str(uuid4())
                if conn.execute("SELECT 1 FROM medicines WHERE uuid = ?", (med_uuid,)).fetchone():
                    med_uuid = str(uuid4())

                cur = conn.execute(
                    """
                    INSERT INTO medicines (
                        uuid, medicine_name, category, manufacturer, description,
                        barcode, unit_name, pack_name, units_per_pack, minimum_stock,
                        is_active, version, last_modified_by, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, CURRENT_TIMESTAMP)
                    """,
                    (
                        med_uuid,
                        m["medicine_name"],
                        m.get("category"),
                        m.get("manufacturer"),
                        m.get("description"),
                        m.get("barcode"),
                        m.get("unit_name", "unit"),
                        m.get("pack_name", "pack"),
                        int(m.get("units_per_pack") or 1),
                        int(m.get("minimum_stock") or 0),
                        device,
                    ),
                )
                new_med_id = cur.lastrowid
                med_id_map[m["medicine_id"]] = new_med_id
                imported_meds += 1
                sync_inventory_summary(new_med_id)
                payload = {
                    "document_id": med_uuid,
                    "medicine_name": m["medicine_name"],
                    "category": m.get("category"),
                    "manufacturer": m.get("manufacturer"),
                    "unit_name": m.get("unit_name", "unit"),
                    "pack_name": m.get("pack_name", "pack"),
                    "units_per_pack": int(m.get("units_per_pack") or 1),
                    "minimum_stock": int(m.get("minimum_stock") or 0),
                    "barcode": m.get("barcode"),
                    "is_active": 1,
                    "version": 1,
                }
                record_audit_log("migrate_guest", "medicine", new_med_id, med_uuid, None, payload)
                enqueue_sync_event("medicines", med_uuid, "upsert", payload, base_version=1)

            for b in guest_batches:
                dest_med_id = med_id_map.get(b["medicine_id"])
                if not dest_med_id:
                    continue
                existing_b = conn.execute(
                    "SELECT batch_id FROM batches WHERE medicine_id = ? AND batch_number = ? AND deleted_at IS NULL",
                    (dest_med_id, b["batch_number"]),
                ).fetchone()
                if existing_b is not None:
                    continue

                batch_uuid = b.get("uuid") or str(uuid4())
                if conn.execute("SELECT 1 FROM batches WHERE uuid = ?", (batch_uuid,)).fetchone():
                    batch_uuid = str(uuid4())

                p_paise = int(b.get("purchase_price_paise") or to_paise(b.get("purchase_price", 0)))
                s_paise = int(b.get("selling_price_paise") or to_paise(b.get("selling_price", 0)))
                cur = conn.execute(
                    """
                    INSERT INTO batches (
                        uuid, medicine_id, batch_number, manufacturing_date, expiry_date,
                        received_date, purchase_price, selling_price, purchase_price_paise,
                        selling_price_paise, quantity, version, last_modified_by, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                    """,
                    (
                        batch_uuid,
                        dest_med_id,
                        b["batch_number"],
                        b.get("manufacturing_date"),
                        b["expiry_date"],
                        b.get("received_date"),
                        from_paise(p_paise),
                        from_paise(s_paise),
                        p_paise,
                        s_paise,
                        int(b.get("quantity") or 0),
                        device,
                    ),
                )
                new_batch_id = cur.lastrowid
                imported_batches += 1
                sync_inventory_summary(dest_med_id)
                med_row = conn.execute("SELECT uuid FROM medicines WHERE medicine_id = ?", (dest_med_id,)).fetchone()
                payload = {
                    "document_id": batch_uuid,
                    "medicine_id": dest_med_id,
                    "medicine_uuid": med_row["uuid"] if med_row else None,
                    "batch_number": b["batch_number"],
                    "expiry_date": b["expiry_date"],
                    "purchase_price": from_paise(p_paise),
                    "selling_price": from_paise(s_paise),
                    "purchase_price_paise": p_paise,
                    "selling_price_paise": s_paise,
                    "quantity": int(b.get("quantity") or 0),
                    "version": 1,
                }
                record_audit_log("migrate_guest", "batch", new_batch_id, batch_uuid, None, payload)
                enqueue_sync_event("batches", batch_uuid, "upsert", payload, base_version=1)

            for c in guest_customers:
                existing_c = conn.execute(
                    "SELECT customer_id FROM customers WHERE LOWER(customer_name) = LOWER(?) AND deleted_at IS NULL",
                    (c["customer_name"],),
                ).fetchone()
                if existing_c is not None:
                    continue
                cust_uuid = c.get("uuid") or str(uuid4())
                if conn.execute("SELECT 1 FROM customers WHERE uuid = ?", (cust_uuid,)).fetchone():
                    cust_uuid = str(uuid4())
                cur = conn.execute(
                    """
                    INSERT INTO customers (uuid, customer_name, phone, email, address, version, last_modified_by, updated_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                    """,
                    (cust_uuid, c["customer_name"], c.get("phone"), c.get("email"), c.get("address"), device),
                )
                imported_customers += 1
                payload = {
                    "document_id": cust_uuid,
                    "customer_name": c["customer_name"],
                    "phone": c.get("phone"),
                    "email": c.get("email"),
                    "address": c.get("address"),
                    "version": 1,
                }
                enqueue_sync_event("customers", cust_uuid, "upsert", payload, base_version=1)

            for s in guest_suppliers:
                existing_s = conn.execute(
                    "SELECT supplier_id FROM suppliers WHERE LOWER(supplier_name) = LOWER(?) AND deleted_at IS NULL",
                    (s["supplier_name"],),
                ).fetchone()
                if existing_s is not None:
                    continue
                sup_uuid = s.get("uuid") or str(uuid4())
                conn.execute(
                    """
                    INSERT INTO suppliers (uuid, supplier_name, contact_person, phone, email, address, preferred_categories, lead_time_days, version, last_modified_by, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
                    """,
                    (sup_uuid, s["supplier_name"], s.get("contact_person"), s.get("phone"), s.get("email"), s.get("address"), s.get("preferred_categories"), int(s.get("lead_time_days") or 3), device),
                )

            conn.commit()
        except Exception:
            conn.rollback()
            raise

        sync_result = {"pushed": 0, "pulled": 0, "failed": 0, "conflicts": 0}
        if sync_to_cloud and session is not None and session.id_token:
            sync_svc = OutboxSyncService(firestore=self.firestore)
            sync_result = sync_svc.sync_account_now(uid=account_uid, session=session)

        return {
            "imported_medicines": imported_meds,
            "imported_batches": imported_batches,
            "imported_customers": imported_customers,
            "sync_result": sync_result,
        }
