"""Transactional audit logging, stock movement tracking, and sync outbox helpers."""

import json
import socket
import threading
from datetime import datetime, timezone
from uuid import uuid4

from config.constants import GUEST_UID
from database.sqlite_manager import execute_query, fetch_one, get_active_workspace_uid

_sync_listeners = []
_sync_listeners_lock = threading.RLock()
_inventory_listeners = []
_inventory_listeners_lock = threading.RLock()


def register_sync_enqueue_listener(callback):
    """Register a lightweight callback invoked when an authenticated outbox event is enqueued."""
    if not callable(callback):
        return
    with _sync_listeners_lock:
        if callback not in _sync_listeners:
            _sync_listeners.append(callback)


def unregister_sync_enqueue_listener(callback):
    """Remove a previously registered sync enqueue listener."""
    with _sync_listeners_lock:
        try:
            _sync_listeners.remove(callback)
        except ValueError:
            pass


def _notify_sync_enqueued(account_uid, entity_type, entity_uuid):
    with _sync_listeners_lock:
        listeners = list(_sync_listeners)
    for listener in listeners:
        try:
            listener(account_uid, entity_type, entity_uuid)
        except Exception:
            pass


def register_inventory_change_listener(callback):
    """Register a lightweight callback invoked when inventory summary changes."""
    if not callable(callback):
        return
    with _inventory_listeners_lock:
        if callback not in _inventory_listeners:
            _inventory_listeners.append(callback)


def unregister_inventory_change_listener(callback):
    """Remove a previously registered inventory change listener."""
    with _inventory_listeners_lock:
        try:
            _inventory_listeners.remove(callback)
        except ValueError:
            pass


def _notify_inventory_changed(medicine_id):
    account_uid = get_active_workspace_uid() or GUEST_UID
    with _inventory_listeners_lock:
        listeners = list(_inventory_listeners)
    for listener in listeners:
        try:
            listener(account_uid, medicine_id)
        except Exception:
            pass


def _utc_now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_device_id():
    """Return a stable local device identifier without exposing secrets."""
    return socket.gethostname() or "medistock-desktop"


def sync_inventory_summary(medicine_id):
    """Keep the materialized inventory summary table synchronized for a medicine."""
    row = fetch_one(
        """
        SELECT
            COALESCE(SUM(quantity), 0) AS total_stock,
            COALESCE(SUM(
                CASE WHEN quantity > 0 AND date(expiry_date) >= date('now', 'localtime')
                     THEN quantity ELSE 0 END
            ), 0) AS available_stock
        FROM batches
        WHERE medicine_id = ? AND deleted_at IS NULL
        """,
        (medicine_id,),
    )
    total_stock = int(row["total_stock"]) if row else 0
    available_stock = int(row["available_stock"]) if row else 0
    now = _utc_now_iso()
    execute_query(
        """
        INSERT INTO inventory (uuid, medicine_id, available_stock, total_stock, version, updated_at)
        VALUES (?, ?, ?, ?, 1, ?)
        ON CONFLICT(medicine_id) DO UPDATE SET
            available_stock = excluded.available_stock,
            total_stock = excluded.total_stock,
            version = inventory.version + 1,
            updated_at = excluded.updated_at
        """,
        (str(uuid4()), medicine_id, available_stock, total_stock, now),
    )
    _notify_inventory_changed(medicine_id)


def record_stock_movement(
    medicine_id,
    batch_id,
    movement_type,
    quantity_delta,
    balance_after,
    reference_type=None,
    reference_uuid=None,
    notes=None,
):
    """Append a stock movement record inside the active SQLite transaction."""
    execute_query(
        """
        INSERT INTO stock_movements (
            uuid, medicine_id, batch_id, movement_type,
            quantity_delta, balance_after, reference_type, reference_uuid, notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid4()),
            medicine_id,
            batch_id,
            movement_type,
            int(quantity_delta),
            int(balance_after),
            reference_type,
            reference_uuid,
            notes,
        ),
    )
    sync_inventory_summary(medicine_id)


def record_audit_log(
    operation,
    entity_type,
    entity_id=None,
    entity_uuid=None,
    previous_values=None,
    new_values=None,
    user_identifier=None,
):
    """Append an immutable audit log record inside the active SQLite transaction."""
    account_uid = get_active_workspace_uid() or GUEST_UID
    prev_json = json.dumps(previous_values, default=str) if previous_values is not None else None
    new_json = json.dumps(new_values, default=str) if new_values is not None else None
    execute_query(
        """
        INSERT INTO audit_logs (
            uuid, account_uid, user_identifier, operation,
            entity_type, entity_id, entity_uuid,
            previous_values, new_values, device_id
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid4()),
            account_uid,
            user_identifier or account_uid,
            operation,
            entity_type,
            str(entity_id) if entity_id is not None else None,
            entity_uuid,
            prev_json,
            new_json,
            get_device_id(),
        ),
    )


def enqueue_sync_event(
    entity_type,
    entity_uuid,
    operation,
    payload,
    base_version=1,
):
    """
    Record an incremental synchronization outbox event in the same SQLite transaction.

    Guest Mode workspaces NEVER enqueue cloud synchronization events.
    """
    account_uid = get_active_workspace_uid() or GUEST_UID
    if account_uid == GUEST_UID:
        return None
    if not entity_uuid:
        return None

    event_uuid = str(uuid4())
    enriched = dict(payload)
    enriched.setdefault("document_id", entity_uuid)
    enriched.setdefault("last_modified_by", get_device_id())
    enriched.setdefault("schema_version", 2)

    execute_query(
        """
        INSERT INTO sync_queue (
            event_uuid, account_uid, entity_type, entity_uuid,
            operation, payload_json, base_version, status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
        """,
        (
            event_uuid,
            account_uid,
            entity_type,
            entity_uuid,
            operation,
            json.dumps(enriched, default=str),
            int(base_version or 1),
        ),
    )
    _notify_sync_enqueued(account_uid, entity_type, entity_uuid)
    return event_uuid
