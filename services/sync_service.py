import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from config.constants import GUEST_UID
from config.settings import load_settings
from database.money import from_paise, to_paise
from database.sqlite_manager import (
    ensure_transaction,
    execute_query,
    fetch_all,
    fetch_one,
    get_active_workspace_uid,
)
from database.workspace_events import sync_inventory_summary
from firebase.firebase_config import FIREBASE_FIRESTORE_BASE_URL
from firebase.firestore_service import FirestoreError, FirestoreService, SyncConflictError
from firebase.session_manager import session_manager
from services.inventory_service import InventoryService
from services.mode_manager import AuthenticationRequiredError, mode_manager


def _utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _utc_iso(dt=None):
    return (dt or _utc_now()).isoformat().replace("+00:00", "Z")


class OutboxSyncService:
    """Centralized Transactional Outbox incremental synchronization engine."""

    SYNC_COLLECTIONS = (
        "medicines",
        "batches",
        "customers",
        "suppliers",
        "sales",
        "credit_transactions",
        "customer_feedback",
    )

    def __init__(self, firestore=None, session_store=None, mode_mgr=None):
        self.firestore = firestore or FirestoreService()
        self.session_store = session_store or session_manager
        self.mode_manager = mode_mgr or mode_manager
        self._sync_lock = threading.RLock()

    def get_last_synced_at(self):
        """Return the last successful synchronization timestamp from sync_metadata."""
        return self._get_checkpoint("last_synced_at")

    def get_pending_count(self, uid=None):
        """Return total pending/failed/conflict events waiting in sync_queue for this account."""
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        if target_uid == GUEST_UID:
            return 0
        row = fetch_one(
            """
            SELECT COUNT(*) AS cnt
            FROM sync_queue
            WHERE account_uid = ?
              AND status IN ('pending', 'failed', 'conflict')
            """,
            (target_uid,),
        )
        return int(row["cnt"]) if row else 0

    def _get_checkpoint(self, key):
        row = fetch_one("SELECT value FROM sync_metadata WHERE key = ?", (key,))
        return row["value"] if row else None

    def _set_checkpoint(self, key, value):
        execute_query(
            """
            INSERT INTO sync_metadata (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
            """,
            (key, value),
        )

    def get_pending_events(self, uid=None, ignore_backoff=False):
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        if target_uid == GUEST_UID:
            return []
        if ignore_backoff:
            return [
                dict(row)
                for row in fetch_all(
                    """
                    SELECT *
                    FROM sync_queue
                    WHERE account_uid = ?
                      AND status IN ('pending', 'failed')
                    ORDER BY event_id ASC
                    """,
                    (target_uid,),
                )
            ]
        return [
            dict(row)
            for row in fetch_all(
                """
                SELECT *
                FROM sync_queue
                WHERE account_uid = ?
                  AND status IN ('pending', 'failed')
                  AND retry_count < 8
                  AND (next_retry_at IS NULL OR next_retry_at <= ?)
                ORDER BY event_id ASC
                """,
                (target_uid, _utc_iso()),
            )
        ]

    def get_conflict_events(self, uid=None):
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        if target_uid == GUEST_UID:
            return []
        return [
            dict(row)
            for row in fetch_all(
                "SELECT * FROM sync_queue WHERE account_uid = ? AND status = 'conflict' ORDER BY event_id ASC",
                (target_uid,),
            )
        ]

    def process_outbox(self, uid=None, session=None, ignore_backoff=False, progress_callback=None):
        """Incrementally push pending outbox events for the active authenticated account."""
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        if target_uid == GUEST_UID:
            return {"pushed": 0, "failed": 0, "conflicts": 0, "total": 0}

        with self._sync_lock:
            active_session = (
                session
                or self.session_store.get_account_session(target_uid)
                or self.session_store.get_session()
            )
            if active_session is None or not active_session.id_token:
                raise FirestoreError("Sign in to synchronize pending changes.")

            events = self.get_pending_events(target_uid, ignore_backoff=ignore_backoff)
            total = len(events)
            pushed = 0
            failed = 0
            conflicts = 0

            for idx, event in enumerate(events, start=1):
                payload = json.loads(event["payload_json"])
                entity_type = event["entity_type"]
                entity_uuid = event["entity_uuid"]
                operation = event["operation"]
                event_uuid = event.get("event_uuid")

                if event_uuid:
                    payload.setdefault("event_uuid", event_uuid)

                try:
                    if operation == "stock_delta":
                        fallback = dict(payload)
                        try:
                            self.firestore.apply_stock_delta_safe(
                                target_uid,
                                entity_uuid,
                                delta=int(payload.get("quantity_delta", 0)),
                                expected_base_version=int(event["base_version"] or 1),
                                id_token=active_session.id_token,
                                fallback_payload=fallback,
                                event_uuid=event_uuid,
                            )
                        except TypeError:
                            # Backward compatibility for mock/fake Firestore clients without event_uuid kwarg
                            self.firestore.apply_stock_delta_safe(
                                target_uid,
                                entity_uuid,
                                delta=int(payload.get("quantity_delta", 0)),
                                expected_base_version=int(event["base_version"] or 1),
                                id_token=active_session.id_token,
                                fallback_payload=fallback,
                            )
                    else:
                        self.firestore.upsert_document(
                            target_uid,
                            entity_type,
                            entity_uuid,
                            payload,
                            id_token=active_session.id_token,
                            expected_base_version=int(event["base_version"] or 1) if operation == "upsert" else None,
                        )

                    # Mark synced ONLY after Firestore confirms success (never delete prematurely)
                    execute_query(
                        """
                        UPDATE sync_queue
                        SET status = 'synced',
                            synced_at = CURRENT_TIMESTAMP,
                            last_error = NULL
                        WHERE event_id = ?
                        """,
                        (event["event_id"],),
                    )
                    pushed += 1

                except SyncConflictError as error:
                    execute_query(
                        """
                        UPDATE sync_queue
                        SET status = 'conflict',
                            last_error = ?
                        WHERE event_id = ?
                        """,
                        (str(error), event["event_id"]),
                    )
                    conflicts += 1

                except (FirestoreError, OSError) as error:
                    retries = int(event["retry_count"] or 0) + 1
                    backoff_sec = min(300, 5 * (2 ** min(retries, 6)))
                    next_retry = _utc_iso(_utc_now() + timedelta(seconds=backoff_sec))
                    execute_query(
                        """
                        UPDATE sync_queue
                        SET status = 'failed',
                            retry_count = ?,
                            next_retry_at = ?,
                            last_error = ?
                        WHERE event_id = ?
                        """,
                        (retries, next_retry, str(error), event["event_id"]),
                    )
                    failed += 1

                if callable(progress_callback):
                    try:
                        progress_callback(idx, total, event)
                    except Exception:
                        pass

            return {"pushed": pushed, "failed": failed, "conflicts": conflicts, "total": total}

    def pull_incremental_changes(self, uid=None, session=None):
        """Pull incremental remote changes and soft-deletes into local SQLite without re-enqueuing."""
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        if target_uid == GUEST_UID:
            return {"pulled": 0}

        active_session = session or self.session_store.get_account_session(target_uid) or self.session_store.get_session()
        if active_session is None or not active_session.id_token:
            raise FirestoreError("Sign in to download cloud changes.")

        last_pull = self._get_checkpoint("last_pull_at")
        pulled = 0
        max_seen = last_pull or ""

        with ensure_transaction():
            # 1. Medicines
            for doc in self.firestore.list_collection(target_uid, "medicines", active_session.id_token):
                updated_at = str(doc.get("updated_at") or "")
                if last_pull and updated_at <= last_pull:
                    continue
                pulled += self._apply_remote_medicine(doc)
                if updated_at > max_seen:
                    max_seen = updated_at

            # 2. Batches
            for doc in self.firestore.list_collection(target_uid, "batches", active_session.id_token):
                updated_at = str(doc.get("updated_at") or "")
                if last_pull and updated_at <= last_pull:
                    continue
                pulled += self._apply_remote_batch(doc)
                if updated_at > max_seen:
                    max_seen = updated_at

            # 3. Customers
            for doc in self.firestore.list_collection(target_uid, "customers", active_session.id_token):
                updated_at = str(doc.get("updated_at") or "")
                if last_pull and updated_at <= last_pull:
                    continue
                pulled += self._apply_remote_customer(doc)
                if updated_at > max_seen:
                    max_seen = updated_at

            # 4. Suppliers
            for doc in self.firestore.list_collection(target_uid, "suppliers", active_session.id_token):
                updated_at = str(doc.get("updated_at") or "")
                if last_pull and updated_at <= last_pull:
                    continue
                pulled += self._apply_remote_supplier(doc)
                if updated_at > max_seen:
                    max_seen = updated_at

            # 5. Customer Feedback
            for doc in self.firestore.list_collection(target_uid, "customer_feedback", active_session.id_token):
                updated_at = str(doc.get("updated_at") or "")
                if last_pull and updated_at <= last_pull:
                    continue
                pulled += self._apply_remote_feedback(doc, target_uid)
                if updated_at > max_seen:
                    max_seen = updated_at

            if max_seen:
                self._set_checkpoint("last_pull_at", max_seen)
            else:
                self._set_checkpoint("last_pull_at", _utc_iso())

        return {"pulled": pulled}

    @staticmethod
    def _apply_remote_medicine(doc):
        doc_uuid = doc.get("document_id")
        if not doc_uuid:
            return 0
        existing = fetch_one("SELECT * FROM medicines WHERE uuid = ?", (doc_uuid,))
        remote_ver = int(doc.get("version") or 1)
        deleted_at = doc.get("deleted_at")
        is_active = 0 if deleted_at else int(doc.get("is_active", 1))
        if existing is None:
            execute_query(
                """
                INSERT INTO medicines (
                    uuid, medicine_name, category, manufacturer, description,
                    unit_name, pack_name, units_per_pack, minimum_stock, barcode,
                    is_active, version, last_modified_by, updated_at, deleted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_uuid,
                    doc.get("medicine_name", "Medicine"),
                    doc.get("category"),
                    doc.get("manufacturer"),
                    doc.get("description"),
                    doc.get("unit_name", "unit"),
                    doc.get("pack_name", "pack"),
                    int(doc.get("units_per_pack") or 1),
                    int(doc.get("minimum_stock") or 0),
                    doc.get("barcode"),
                    is_active,
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("updated_at"),
                    deleted_at,
                ),
            )
            return 1
        if remote_ver > int(existing["version"] or 1) or deleted_at:
            execute_query(
                """
                UPDATE medicines
                SET medicine_name = ?, category = ?, manufacturer = ?, description = ?,
                    unit_name = ?, pack_name = ?, units_per_pack = ?, minimum_stock = ?,
                    barcode = ?, is_active = ?, version = ?, last_modified_by = ?,
                    updated_at = ?, deleted_at = ?
                WHERE uuid = ?
                """,
                (
                    doc.get("medicine_name", existing["medicine_name"]),
                    doc.get("category"),
                    doc.get("manufacturer"),
                    doc.get("description"),
                    doc.get("unit_name", existing["unit_name"]),
                    doc.get("pack_name", existing["pack_name"]),
                    int(doc.get("units_per_pack") or existing["units_per_pack"]),
                    int(doc.get("minimum_stock") or 0),
                    doc.get("barcode"),
                    is_active,
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("updated_at"),
                    deleted_at,
                    doc_uuid,
                ),
            )
            return 1
        return 0

    @staticmethod
    def _apply_remote_batch(doc):
        doc_uuid = doc.get("document_id")
        if not doc_uuid:
            return 0
        med_uuid = doc.get("medicine_uuid")
        med = fetch_one("SELECT medicine_id FROM medicines WHERE uuid = ?", (med_uuid,)) if med_uuid else None
        med_id = med["medicine_id"] if med else doc.get("medicine_id")
        if not med_id:
            return 0

        existing = fetch_one("SELECT * FROM batches WHERE uuid = ?", (doc_uuid,))
        remote_ver = int(doc.get("version") or 1)
        p_paise = int(doc.get("purchase_price_paise") or to_paise(doc.get("purchase_price", 0)))
        s_paise = int(doc.get("selling_price_paise") or to_paise(doc.get("selling_price", 0)))
        qty = max(0, int(doc.get("quantity") or 0))
        deleted_at = doc.get("deleted_at")

        if existing is None:
            execute_query(
                """
                INSERT INTO batches (
                    uuid, medicine_id, batch_number, manufacturing_date, expiry_date,
                    received_date, purchase_price, selling_price, purchase_price_paise,
                    selling_price_paise, quantity, version, last_modified_by, updated_at, deleted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_uuid,
                    med_id,
                    doc.get("batch_number", "CLOUD"),
                    doc.get("manufacturing_date"),
                    doc.get("expiry_date", "2099-12-31"),
                    doc.get("received_date"),
                    from_paise(p_paise),
                    from_paise(s_paise),
                    p_paise,
                    s_paise,
                    qty,
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("updated_at"),
                    deleted_at,
                ),
            )
            sync_inventory_summary(med_id)
            return 1
        if remote_ver > int(existing["version"] or 1) or deleted_at:
            execute_query(
                """
                UPDATE batches
                SET batch_number = ?, manufacturing_date = ?, expiry_date = ?, received_date = ?,
                    purchase_price = ?, selling_price = ?, purchase_price_paise = ?,
                    selling_price_paise = ?, quantity = ?, version = ?,
                    last_modified_by = ?, updated_at = ?, deleted_at = ?
                WHERE uuid = ?
                """,
                (
                    doc.get("batch_number", existing["batch_number"]),
                    doc.get("manufacturing_date"),
                    doc.get("expiry_date", existing["expiry_date"]),
                    doc.get("received_date"),
                    from_paise(p_paise),
                    from_paise(s_paise),
                    p_paise,
                    s_paise,
                    qty,
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("updated_at"),
                    deleted_at,
                    doc_uuid,
                ),
            )
            sync_inventory_summary(med_id)
            return 1
        return 0

    @staticmethod
    def _apply_remote_customer(doc):
        doc_uuid = doc.get("document_id")
        if not doc_uuid:
            return 0
        existing = fetch_one("SELECT * FROM customers WHERE uuid = ?", (doc_uuid,))
        remote_ver = int(doc.get("version") or 1)
        if existing is None:
            execute_query(
                """
                INSERT INTO customers (uuid, customer_name, phone, email, address, version, last_modified_by, updated_at, deleted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_uuid,
                    doc.get("customer_name", "Customer"),
                    doc.get("phone"),
                    doc.get("email"),
                    doc.get("address"),
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("updated_at"),
                    doc.get("deleted_at"),
                ),
            )
            return 1
        if remote_ver > int(existing["version"] or 1) or doc.get("deleted_at"):
            execute_query(
                """
                UPDATE customers
                SET customer_name = ?, phone = ?, email = ?, address = ?,
                    version = ?, last_modified_by = ?, updated_at = ?, deleted_at = ?
                WHERE uuid = ?
                """,
                (
                    doc.get("customer_name", existing["customer_name"]),
                    doc.get("phone"),
                    doc.get("email"),
                    doc.get("address"),
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("updated_at"),
                    doc.get("deleted_at"),
                    doc_uuid,
                ),
            )
            return 1
        return 0

    @staticmethod
    def _apply_remote_supplier(doc):
        doc_uuid = doc.get("document_id")
        if not doc_uuid:
            return 0
        existing = fetch_one("SELECT * FROM suppliers WHERE uuid = ?", (doc_uuid,))
        remote_ver = int(doc.get("version") or 1)
        if existing is None:
            execute_query(
                """
                INSERT INTO suppliers (uuid, supplier_name, contact_person, phone, email, address, preferred_categories, lead_time_days, version, last_modified_by, updated_at, deleted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_uuid,
                    doc.get("supplier_name", "Supplier"),
                    doc.get("contact_person"),
                    doc.get("phone"),
                    doc.get("email"),
                    doc.get("address"),
                    doc.get("preferred_categories"),
                    int(doc.get("lead_time_days") or 3),
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("updated_at"),
                    doc.get("deleted_at"),
                ),
            )
            return 1
        return 0

    @staticmethod
    def _apply_remote_feedback(doc, target_uid):
        doc_uuid = doc.get("document_id")
        if not doc_uuid:
            return 0
        allowed_cats = {
            "Product Availability",
            "Billing Experience",
            "Staff Behaviour",
            "Service Quality",
            "Overall Experience",
            "Other",
        }
        allowed_statuses = {"New", "Reviewed", "Resolved"}
        try:
            rating = max(1, min(5, int(doc.get("rating") or 3)))
        except (TypeError, ValueError):
            return 0
        category = str(doc.get("category") or "Other")
        if category not in allowed_cats:
            category = "Other"
        status = str(doc.get("status") or "New")
        if status not in allowed_statuses:
            status = "New"
        owner_uid = str(doc.get("account_uid") or target_uid)
        if owner_uid != target_uid:
            return 0
        existing = fetch_one("SELECT * FROM customer_feedback WHERE uuid = ?", (doc_uuid,))
        remote_ver = int(doc.get("version") or 1)
        deleted_at = doc.get("deleted_at")
        if existing is None:
            execute_query(
                """
                INSERT INTO customer_feedback (
                    uuid, account_uid, customer_name, contact_number,
                    rating, category, description, status,
                    version, last_modified_by, created_at, updated_at, deleted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_uuid,
                    target_uid,
                    doc.get("customer_name"),
                    doc.get("contact_number"),
                    rating,
                    category,
                    str(doc.get("description") or ""),
                    status,
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("created_at") or _utc_iso(),
                    doc.get("updated_at") or _utc_iso(),
                    deleted_at,
                ),
            )
            return 1
        if remote_ver > int(existing["version"] or 1) or (deleted_at and not existing["deleted_at"]):
            execute_query(
                """
                UPDATE customer_feedback
                SET customer_name = ?, contact_number = ?, rating = ?, category = ?,
                    description = ?, status = ?, version = ?, last_modified_by = ?,
                    updated_at = ?, deleted_at = ?
                WHERE uuid = ? AND account_uid = ?
                """,
                (
                    doc.get("customer_name"),
                    doc.get("contact_number"),
                    rating,
                    category,
                    str(doc.get("description") or ""),
                    status,
                    remote_ver,
                    doc.get("last_modified_by"),
                    doc.get("updated_at") or _utc_iso(),
                    deleted_at,
                    doc_uuid,
                    target_uid,
                ),
            )
            return 1
        return 0

    def sync_account_now(self, uid=None, session=None, ignore_backoff=False, progress_callback=None):
        """Push pending outbox events and pull incremental cloud changes."""
        target_uid = uid or get_active_workspace_uid() or GUEST_UID
        if target_uid == GUEST_UID:
            raise RuntimeError("Guest Mode is offline-only and never synchronizes to Firebase.")
        with self._sync_lock:
            push_res = self.process_outbox(
                uid=target_uid,
                session=session,
                ignore_backoff=ignore_backoff,
                progress_callback=progress_callback,
            )
            pull_res = self.pull_incremental_changes(uid=target_uid, session=session)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if push_res["failed"] == 0:
                self._set_checkpoint("last_synced_at", now_str)
            return {
                "pushed": push_res["pushed"],
                "failed": push_res["failed"],
                "conflicts": push_res["conflicts"],
                "total": push_res.get("total", push_res["pushed"]),
                "pulled": pull_res["pulled"],
                "last_synced_at": now_str if push_res["failed"] == 0 else self._get_checkpoint("last_synced_at"),
            }


outbox_sync_service = OutboxSyncService()


class BranchSyncService:
    """Manage branch registry and synchronize inventory snapshots across branches."""

    def __init__(
        self,
        mode_mgr=None,
        session_store=None,
        inventory_service=None,
        http_client=None,
    ):
        self.mode_manager = mode_mgr or mode_manager
        self.session_store = session_store or session_manager
        self.inventory_service = inventory_service or InventoryService()
        self._http = http_client or requests

    def ensure_current_branch(self):
        settings = load_settings()
        code = (settings.get("branch_code") or "MAIN-01").strip()
        name = (settings.get("branch_name") or "Main Pharmacy").strip()
        location = (settings.get("branch_location") or "Primary Store").strip()

        existing = fetch_one("SELECT * FROM branches WHERE branch_code = ?", (code,))
        if existing is None:
            execute_query(
                "INSERT INTO branches (branch_code, branch_name, location, is_current) VALUES (?, ?, ?, 1)",
                (code, name, location),
            )
            existing = fetch_one("SELECT * FROM branches WHERE branch_code = ?", (code,))
        return dict(existing)

    def add_branch(self, branch_code, branch_name, location=""):
        if not isinstance(branch_code, str) or not branch_code.strip():
            raise ValueError("Branch code cannot be empty.")
        if not isinstance(branch_name, str) or not branch_name.strip():
            raise ValueError("Branch name cannot be empty.")
        cursor = execute_query(
            "INSERT INTO branches (branch_code, branch_name, location, is_current) VALUES (?, ?, ?, 0)",
            (branch_code.strip().upper(), branch_name.strip(), (location or "").strip() or None),
        )
        return cursor.lastrowid

    def get_all_branches(self):
        self.ensure_current_branch()
        return [dict(r) for r in fetch_all("SELECT * FROM branches ORDER BY is_current DESC, branch_name ASC")]

    def get_sync_logs(self, limit=25):
        return [
            dict(r)
            for r in fetch_all("SELECT * FROM sync_logs ORDER BY sync_id DESC LIMIT ?", (int(limit),))
        ]

    def build_inventory_snapshot(self):
        branch = self.ensure_current_branch()
        inventory = self.inventory_service.get_all_inventory()
        return {
            "branch_code": branch["branch_code"],
            "branch_name": branch["branch_name"],
            "location": branch["location"],
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "medicine_count": len(inventory),
            "total_available_units": sum(int(i["available_stock"]) for i in inventory),
            "items": [
                {
                    "medicine_id": int(i["medicine_id"]),
                    "medicine_name": i["medicine_name"],
                    "available_stock": int(i["available_stock"]),
                    "total_stock": int(i["total_stock"]),
                    "minimum_stock": int(i["minimum_stock"]),
                }
                for i in inventory
            ],
        }

    def _log_sync(self, branch_code, direction, status, records_synced, details):
        execute_query(
            "INSERT INTO sync_logs (branch_code, direction, status, records_synced, details) VALUES (?, ?, ?, ?, ?)",
            (branch_code, direction, status, int(records_synced), str(details)),
        )

    def sync_with_cloud(self):
        branch = self.ensure_current_branch()
        snapshot = self.build_inventory_snapshot()
        try:
            online = self.mode_manager.is_online()
        except AuthenticationRequiredError:
            online = False

        session = self.session_store.get_session()
        if not online or session is None:
            msg = "Online Mode with an active Firebase sign-in is required for cloud branch sync."
            self._log_sync(branch["branch_code"], "cloud", "blocked", 0, msg)
            raise RuntimeError(msg)

        doc_url = f"{FIREBASE_FIRESTORE_BASE_URL}/branch_snapshots/{branch['branch_code']}"
        firestore_doc = {
            "fields": {
                "branch_code": {"stringValue": snapshot["branch_code"]},
                "branch_name": {"stringValue": snapshot["branch_name"]},
                "generated_at": {"stringValue": snapshot["generated_at"]},
                "medicine_count": {"integerValue": str(snapshot["medicine_count"])},
                "total_available_units": {"integerValue": str(snapshot["total_available_units"])},
                "payload_json": {"stringValue": json.dumps(snapshot["items"])},
            }
        }
        headers = {
            "Authorization": f"Bearer {session.id_token}",
            "Content-Type": "application/json",
        }
        try:
            resp = self._http.patch(doc_url, json=firestore_doc, headers=headers, timeout=(5, 15))
            if getattr(resp, "status_code", 200) >= 400:
                raise RuntimeError(f"Firestore returned HTTP {resp.status_code}")
        except Exception as error:
            self._log_sync(branch["branch_code"], "push", "failed", 0, str(error))
            raise RuntimeError(f"Cloud sync failed: {error}") from error

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        execute_query(
            "UPDATE branches SET last_synced_at = ? WHERE branch_code = ?",
            (now_str, branch["branch_code"]),
        )
        self._log_sync(
            branch["branch_code"],
            "push",
            "success",
            len(snapshot["items"]),
            f"Synced {len(snapshot['items'])} medicines to Firebase branch_snapshots",
        )
        return snapshot

    def export_branch_snapshot(self, file_path):
        snapshot = self.build_inventory_snapshot()
        target = Path(file_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        self._log_sync(
            snapshot["branch_code"],
            "export",
            "success",
            len(snapshot["items"]),
            f"Exported snapshot to {target.name}",
        )
        return str(target)

    def import_branch_snapshot(self, file_path):
        source = Path(file_path)
        data = json.loads(source.read_text(encoding="utf-8"))
        branch_code = str(data.get("branch_code") or "").strip().upper()
        branch_name = str(data.get("branch_name") or branch_code).strip()
        if not branch_code:
            raise ValueError("Invalid branch snapshot: missing branch_code.")

        existing = fetch_one("SELECT * FROM branches WHERE branch_code = ?", (branch_code,))
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if existing is None:
            execute_query(
                "INSERT INTO branches (branch_code, branch_name, location, is_current, last_synced_at) VALUES (?, ?, ?, 0, ?)",
                (branch_code, branch_name, data.get("location"), now_str),
            )
        else:
            execute_query(
                "UPDATE branches SET branch_name = ?, last_synced_at = ? WHERE branch_code = ?",
                (branch_name, now_str, branch_code),
            )

        items = data.get("items") or []
        self._log_sync(
            branch_code,
            "import",
            "success",
            len(items),
            f"Imported {len(items)} item records from {branch_name}",
        )
        return data
