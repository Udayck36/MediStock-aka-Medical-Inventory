"""Centralized desktop notification service for MediStock (Phase 1).

Provides native Windows desktop notifications via PyQt5's QSystemTrayIcon
for both Guest (offline SQLite) and Authenticated (per-user isolated)
workspaces, with persistent duplicate prevention and notification history.

Email notifications are intentionally out of scope (Phase 2).
"""

import ctypes
import json
import os
import sys
import threading
from collections import deque
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from PyQt5.QtCore import QObject, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon

from config.constants import (
    APP_ICON_PATH,
    APP_NAME,
    EXPIRY_WARNING_DAYS,
    GUEST_UID,
    NOTIFICATION_DURATION,
)
from config.settings import load_settings
from database.sqlite_manager import (
    get_account_db_path,
    get_active_workspace_path,
    get_active_workspace_uid,
    get_guest_db_path,
    sanitize_uid,
)
from database.workspace_events import (
    register_inventory_change_listener,
    unregister_inventory_change_listener,
)
from services.alert_service import AlertService

STATE_FILENAME = "desktop_notifications.json"
STATE_VERSION = 1
MAX_HISTORY_ITEMS = 200
DEFAULT_CHECK_INTERVAL_MS = 5 * 60 * 1000  # 5 minutes
DEFAULT_DEBOUNCE_MS = 800
DEFAULT_INITIAL_DELAY_MS = 800
DEFAULT_TRAY_SETTLE_MS = 450
DEFAULT_TRAY_STAGGER_MS = 3500
DEFAULT_WINDOWS_DURATION_MS = 5000
MAX_INDIVIDUAL_NOTIFICATIONS = 3
WINDOWS_APP_USER_MODEL_ID = "MediStock.Desktop.App"

_win_identity_registered = False


def register_windows_app_identity(app_id=WINDOWS_APP_USER_MODEL_ID, icon_path=APP_ICON_PATH):
    """Register MediStock's explicit Windows AppUserModelID for Action Center notifications."""
    global _win_identity_registered
    if _win_identity_registered or sys.platform != "win32":
        return False
    app = QApplication.instance()
    if app is not None and app.platformName() == "offscreen":
        return False
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(str(app_id))
    except Exception:
        pass
    try:
        import winreg

        key_path = rf"Software\Classes\AppUserModelId\{app_id}"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            if icon_path and Path(icon_path).exists():
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(Path(icon_path).resolve()))
    except Exception:
        pass
    _win_identity_registered = True
    return True

ALERT_TYPE_ORDER = (
    "out_of_stock",
    "expired",
    "critical_stock",
    "near_expiry",
    "low_stock",
)

ALERT_TYPE_METADATA = {
    "out_of_stock": {
        "title": f"{APP_NAME} — Out of Stock",
        "group_label": "Out of Stock",
        "severity": "critical",
        "tray_icon": QSystemTrayIcon.Critical,
        "toast_kind": "error",
    },
    "critical_stock": {
        "title": f"{APP_NAME} — Critical Stock",
        "group_label": "Critical Stock",
        "severity": "critical",
        "tray_icon": QSystemTrayIcon.Critical,
        "toast_kind": "error",
    },
    "expired": {
        "title": f"{APP_NAME} — Expired Medicine",
        "group_label": "Expired",
        "severity": "critical",
        "tray_icon": QSystemTrayIcon.Critical,
        "toast_kind": "error",
    },
    "low_stock": {
        "title": f"{APP_NAME} — Low Stock Alert",
        "group_label": "Low Stock",
        "severity": "warning",
        "tray_icon": QSystemTrayIcon.Warning,
        "toast_kind": "warning",
    },
    "near_expiry": {
        "title": f"{APP_NAME} — Expiry Warning",
        "group_label": "Expiring Soon",
        "severity": "warning",
        "tray_icon": QSystemTrayIcon.Warning,
        "toast_kind": "warning",
    },
}


def build_condition_key(alert_type, medicine_id, batch_id=None):
    """Build a stable duplicate-prevention key for an inventory alert condition."""
    if batch_id is not None:
        return f"{alert_type}:med:{medicine_id}:batch:{batch_id}"
    return f"{alert_type}:med:{medicine_id}"


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _extract_subject_name(message):
    """Extract a short medicine/batch summary from an alert message for grouping."""
    text = str(message or "").strip()
    for marker in (
        " is out of stock",
        " has critical stock",
        " has low stock",
        " has expired",
        " is nearing expiry",
    ):
        idx = text.find(marker)
        if idx > 0:
            return text[:idx].strip()
    return text[:45] if text else "Item"


def _default_state_dict(workspace_uid):
    return {
        "version": STATE_VERSION,
        "workspace_uid": sanitize_uid(workspace_uid),
        "active_conditions": {},
        "history": [],
    }


def resolve_state_path(workspace_uid=None, explicit_path=None):
    """Resolve the isolated notification state JSON path for the active workspace."""
    if explicit_path is not None:
        return Path(explicit_path)

    uid = sanitize_uid(workspace_uid or get_active_workspace_uid() or GUEST_UID)
    active_db = get_active_workspace_path()
    if active_db is not None and (workspace_uid is None or uid == sanitize_uid(get_active_workspace_uid())):
        return Path(active_db).parent / STATE_FILENAME

    if uid == GUEST_UID:
        return get_guest_db_path().parent / STATE_FILENAME
    return get_account_db_path(uid).parent / STATE_FILENAME


class NotificationStateStore:
    """Persist per-workspace desktop notification state and history safely as JSON."""

    def __init__(self, state_path=None):
        self._explicit_path = Path(state_path) if state_path is not None else None
        self._lock = threading.RLock()

    def _path_for(self, workspace_uid=None):
        return resolve_state_path(workspace_uid=workspace_uid, explicit_path=self._explicit_path)

    def load(self, workspace_uid=None):
        uid = sanitize_uid(workspace_uid or get_active_workspace_uid() or GUEST_UID)
        path = self._path_for(uid)
        with self._lock:
            if not path.exists():
                return _default_state_dict(uid)
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return _default_state_dict(uid)
                active = raw.get("active_conditions")
                history = raw.get("history")
                return {
                    "version": STATE_VERSION,
                    "workspace_uid": sanitize_uid(raw.get("workspace_uid") or uid),
                    "active_conditions": active if isinstance(active, dict) else {},
                    "history": history if isinstance(history, list) else [],
                }
            except (OSError, json.JSONDecodeError, ValueError):
                return _default_state_dict(uid)

    def save(self, state, workspace_uid=None):
        uid = sanitize_uid(workspace_uid or state.get("workspace_uid") or get_active_workspace_uid() or GUEST_UID)
        path = self._path_for(uid)
        payload = {
            "version": STATE_VERSION,
            "workspace_uid": uid,
            "active_conditions": dict(state.get("active_conditions") or {}),
            "history": list(state.get("history") or [])[-MAX_HISTORY_ITEMS:],
        }
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = path.with_suffix(path.suffix + ".tmp")
            tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp_path, path)
        return path

    def get_history(self, limit=50, workspace_uid=None):
        state = self.load(workspace_uid=workspace_uid)
        items = list(reversed(state.get("history") or []))
        if limit is not None:
            return items[: max(0, int(limit))]
        return items

    def get_active_conditions(self, workspace_uid=None):
        state = self.load(workspace_uid=workspace_uid)
        return dict(state.get("active_conditions") or {})

    def clear(self, workspace_uid=None):
        uid = sanitize_uid(workspace_uid or get_active_workspace_uid() or GUEST_UID)
        empty = _default_state_dict(uid)
        self.save(empty, workspace_uid=uid)
        return empty


class DesktopNotificationService(QObject):
    """Centralized desktop alert evaluator, deduplicator, and native OS notifier."""

    notifications_dispatched = pyqtSignal(dict)
    notification_clicked = pyqtSignal()
    _internal_inventory_changed = pyqtSignal(str)

    def __init__(
        self,
        alert_service=None,
        settings_loader=None,
        state_store=None,
        desktop_backend=None,
        fallback_notifier=None,
        workspace_uid_provider=None,
        check_interval_ms=DEFAULT_CHECK_INTERVAL_MS,
        debounce_ms=DEFAULT_DEBOUNCE_MS,
        max_individual_notifications=MAX_INDIVIDUAL_NOTIFICATIONS,
        notification_duration_ms=NOTIFICATION_DURATION,
        tray_stagger_ms=DEFAULT_TRAY_STAGGER_MS,
        parent=None,
    ):
        super().__init__(parent)
        self.alert_service = alert_service or AlertService()
        self._settings_loader = settings_loader or load_settings
        self.state_store = state_store or NotificationStateStore()
        self._desktop_backend = desktop_backend
        self._fallback_notifier = fallback_notifier
        self._workspace_uid_provider = workspace_uid_provider or (
            lambda: sanitize_uid(get_active_workspace_uid() or GUEST_UID)
        )
        self._max_individual = max(1, int(max_individual_notifications))
        self._duration_ms = max(DEFAULT_WINDOWS_DURATION_MS, int(notification_duration_ms))
        self._tray_stagger_ms = max(100, int(tray_stagger_ms))

        self._tray_icon = None
        self._tray_just_shown = False
        self._tray_queue = deque()
        self._tray_dispatch_timer = QTimer(self)
        self._tray_dispatch_timer.setSingleShot(True)
        self._tray_dispatch_timer.timeout.connect(self._flush_next_tray_message)
        self._running = False
        self._check_lock = threading.RLock()

        self._internal_inventory_changed.connect(self._on_inventory_changed_main)

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(max(50, int(debounce_ms)))
        self._debounce_timer.timeout.connect(self._run_scheduled_check)

        self._periodic_timer = QTimer(self)
        self._periodic_timer.setInterval(max(5000, int(check_interval_ms)))
        self._periodic_timer.timeout.connect(self._run_scheduled_check)

        self._inventory_cb = self._handle_inventory_changed

    def start(self, initial_delay_ms=DEFAULT_INITIAL_DELAY_MS):
        """Start automatic monitoring for inventory and expiry alerts."""
        if self._running:
            return
        self._running = True
        self._ensure_tray_icon()
        register_inventory_change_listener(self._inventory_cb)
        self._periodic_timer.start()
        if initial_delay_ms is not None and initial_delay_ms >= 0:
            QTimer.singleShot(int(initial_delay_ms), self._run_scheduled_check)

    def stop(self):
        """Stop timers, detach listeners, and cleanly hide the system tray icon."""
        self._running = False
        unregister_inventory_change_listener(self._inventory_cb)
        self._periodic_timer.stop()
        self._debounce_timer.stop()
        self._tray_dispatch_timer.stop()
        self._tray_queue.clear()
        if self._tray_icon is not None:
            try:
                self._tray_icon.hide()
            except Exception:
                pass

    def schedule_check(self, delay_ms=None):
        """Schedule a debounced non-blocking alert check on the Qt event loop."""
        if delay_ms is not None:
            self._debounce_timer.start(max(0, int(delay_ms)))
        else:
            self._debounce_timer.start()

    def _handle_inventory_changed(self, account_uid, _medicine_id):
        if not self._running:
            return
        self._internal_inventory_changed.emit(str(account_uid or GUEST_UID))

    def _on_inventory_changed_main(self, account_uid):
        if not self._running:
            return
        if sanitize_uid(account_uid) != self.active_workspace_uid():
            return
        self.schedule_check()

    def _run_scheduled_check(self):
        if not self._running:
            return
        try:
            self.check_and_notify()
        except Exception:
            # Never allow background notification checks to disrupt the app UI.
            pass

    def active_workspace_uid(self):
        return sanitize_uid(self._workspace_uid_provider() or GUEST_UID)

    def is_enabled(self, settings=None):
        cfg = settings if settings is not None else self._settings_loader()
        if not bool(cfg.get("notifications_enabled", True)):
            return False
        return bool(cfg.get("desktop_notifications_enabled", True))

    def _get_expiry_warning_days(self, settings):
        raw = settings.get("expiry_warning_days", EXPIRY_WARNING_DAYS)
        try:
            days = int(raw)
            return days if days >= 0 else EXPIRY_WARNING_DAYS
        except (TypeError, ValueError):
            return EXPIRY_WARNING_DAYS

    def _ensure_tray_icon(self):
        if self._desktop_backend is not None:
            return None
        app = QApplication.instance()
        if app is None:
            return None
        if not QSystemTrayIcon.isSystemTrayAvailable() or not QSystemTrayIcon.supportsMessages():
            return None
        register_windows_app_identity()
        if self._tray_icon is None:
            icon = QIcon(str(APP_ICON_PATH)) if Path(APP_ICON_PATH).exists() else app.windowIcon()
            tray = QSystemTrayIcon(icon, self)
            tray.setToolTip(f"{APP_NAME} — Inventory Alerts")
            tray.messageClicked.connect(self.notification_clicked.emit)
            self._tray_icon = tray
        if not self._tray_icon.isVisible():
            try:
                self._tray_icon.show()
                self._tray_just_shown = True
            except Exception:
                return None
        return self._tray_icon

    def _enqueue_tray_message(self, title, message, message_icon):
        """Stagger Windows tray notifications so back-to-back alerts do not overwrite each other."""
        was_idle = not self._tray_dispatch_timer.isActive() and not self._tray_queue
        self._tray_queue.append((title, message, message_icon))
        if was_idle:
            if self._tray_just_shown:
                self._tray_just_shown = False
                self._tray_dispatch_timer.start(DEFAULT_TRAY_SETTLE_MS)
            else:
                self._flush_next_tray_message()

    def _flush_next_tray_message(self):
        if not self._tray_queue:
            return
        title, message, message_icon = self._tray_queue.popleft()
        tray = self._tray_icon
        if tray is not None:
            try:
                tray.showMessage(title, message, message_icon, self._duration_ms)
            except Exception:
                if callable(self._fallback_notifier):
                    try:
                        self._fallback_notifier(
                            f"{title}: {message}",
                            kind="warning",
                            duration_ms=self._duration_ms,
                        )
                    except Exception:
                        pass
        # Always start a single-shot cooldown so rapid follow-up messages never overwrite on Windows.
        self._tray_dispatch_timer.start(self._tray_stagger_ms)

    def _deliver_notification(self, title, message, alert_type):
        """Deliver a single desktop notification and return status string."""
        meta = ALERT_TYPE_METADATA.get(alert_type, ALERT_TYPE_METADATA["low_stock"])

        if self._desktop_backend is not None:
            try:
                result = self._desktop_backend(title, message, alert_type, meta["severity"])
                if result is False:
                    return "unavailable", "desktop"
                return "sent", "desktop"
            except Exception:
                return "failed", "desktop"

        tray = self._ensure_tray_icon()
        if tray is not None:
            try:
                self._enqueue_tray_message(title, message, meta["tray_icon"])
                return "sent", "desktop"
            except Exception:
                pass

        if callable(self._fallback_notifier):
            try:
                self._fallback_notifier(f"{title}: {message}", kind=meta["toast_kind"], duration_ms=self._duration_ms)
                return "sent", "in_app"
            except Exception:
                return "failed", "in_app"

        return "unavailable", "desktop"

    def _build_dispatch_items(self, new_alerts):
        """Format alerts so every batch expiry alert notifies independently with full details.

        Stock alerts are emitted individually up to max_individual_notifications and
        grouped by alert type only when a burst of stock alerts occurs at once.
        """
        ordered = sorted(
            new_alerts,
            key=lambda item: (
                ALERT_TYPE_ORDER.index(item["alert_type"])
                if item["alert_type"] in ALERT_TYPE_ORDER
                else len(ALERT_TYPE_ORDER),
                item.get("expiry_date") or "",
                item["condition_key"],
            ),
        )
        expiry_alerts = [a for a in ordered if a["alert_type"] in ("expired", "near_expiry")]
        stock_alerts = [a for a in ordered if a["alert_type"] not in ("expired", "near_expiry")]

        items = []

        # Expiry alerts always notify individually per batch so no batch is ever hidden.
        for alert in expiry_alerts:
            meta = ALERT_TYPE_METADATA.get(alert["alert_type"], ALERT_TYPE_METADATA["near_expiry"])
            items.append({
                "title": meta["title"],
                "message": alert["message"],
                "alert_type": alert["alert_type"],
                "grouped": False,
                "alerts": [alert],
            })

        if len(stock_alerts) <= self._max_individual:
            for alert in stock_alerts:
                meta = ALERT_TYPE_METADATA.get(alert["alert_type"], ALERT_TYPE_METADATA["low_stock"])
                items.append({
                    "title": meta["title"],
                    "message": alert["message"],
                    "alert_type": alert["alert_type"],
                    "grouped": False,
                    "alerts": [alert],
                })
        else:
            grouped = {}
            for alert in stock_alerts:
                grouped.setdefault(alert["alert_type"], []).append(alert)

            for alert_type in ALERT_TYPE_ORDER:
                bucket = grouped.get(alert_type)
                if not bucket:
                    continue
                meta = ALERT_TYPE_METADATA.get(alert_type, ALERT_TYPE_METADATA["low_stock"])
                if len(bucket) == 1:
                    items.append({
                        "title": meta["title"],
                        "message": bucket[0]["message"],
                        "alert_type": alert_type,
                        "grouped": False,
                        "alerts": bucket,
                    })
                    continue
                names = [
                    a.get("medicine_name") or _extract_subject_name(a["message"])
                    for a in bucket
                ]
                preview = ", ".join(names[:2])
                remaining = len(names) - 2
                if remaining > 0:
                    summary = f"{len(bucket)} items: {preview}, +{remaining} more."
                else:
                    summary = f"{len(bucket)} items: {preview}."
                items.append({
                    "title": f"{APP_NAME} — {meta['group_label']} ({len(bucket)})",
                    "message": summary,
                    "alert_type": alert_type,
                    "grouped": True,
                    "alerts": bucket,
                })

        # Keep critical alerts prioritized first in the dispatch order.
        items.sort(
            key=lambda entry: (
                ALERT_TYPE_ORDER.index(entry["alert_type"])
                if entry["alert_type"] in ALERT_TYPE_ORDER
                else len(ALERT_TYPE_ORDER)
            )
        )
        return items

    def check_and_notify(self, near_expiry_days=None, workspace_uid=None, settings=None):
        """Evaluate active inventory alerts and emit desktop notifications for new conditions."""
        with self._check_lock:
            cfg = settings if settings is not None else self._settings_loader()
            uid = sanitize_uid(workspace_uid or self.active_workspace_uid())

            if not self.is_enabled(cfg):
                return {
                    "enabled": False,
                    "workspace_uid": uid,
                    "checked": 0,
                    "notified": 0,
                    "suppressed": 0,
                    "resolved": 0,
                    "failed": 0,
                    "notifications": [],
                }

            days = (
                int(near_expiry_days)
                if near_expiry_days is not None
                else self._get_expiry_warning_days(cfg)
            )
            raw_alerts = self.alert_service.evaluate_alerts(near_expiry_days=days)

            current_by_key = {}
            for alert_data in raw_alerts.values():
                cond_key = build_condition_key(
                    alert_data["alert_type"],
                    alert_data["medicine_id"],
                    alert_data.get("batch_id"),
                )
                current_by_key[cond_key] = {
                    "condition_key": cond_key,
                    "alert_type": alert_data["alert_type"],
                    "medicine_id": alert_data["medicine_id"],
                    "batch_id": alert_data.get("batch_id"),
                    "medicine_name": alert_data.get("medicine_name"),
                    "batch_number": alert_data.get("batch_number"),
                    "expiry_date": alert_data.get("expiry_date"),
                    "quantity": alert_data.get("quantity"),
                    "days_remaining": alert_data.get("days_remaining"),
                    "message": alert_data["message"],
                }

            state = self.state_store.load(workspace_uid=uid)
            active_conditions = dict(state.get("active_conditions") or {})
            history = list(state.get("history") or [])

            # Prune conditions that have been resolved or transitioned to another severity.
            resolved_keys = [k for k in active_conditions if k not in current_by_key]
            for key in resolved_keys:
                active_conditions.pop(key, None)

            # Determine strictly new conditions not previously notified while active.
            new_alerts = [
                alert for key, alert in current_by_key.items()
                if key not in active_conditions
            ]
            suppressed_count = len(current_by_key) - len(new_alerts)

            dispatch_items = self._build_dispatch_items(new_alerts)
            now = _now_iso()
            sent_notifications = []
            notified_count = 0
            failed_count = 0

            for item in dispatch_items:
                status, channel = self._deliver_notification(
                    item["title"],
                    item["message"],
                    item["alert_type"],
                )
                if status == "sent":
                    notified_count += len(item["alerts"])
                elif status == "failed":
                    failed_count += len(item["alerts"])

                sent_notifications.append({
                    "title": item["title"],
                    "message": item["message"],
                    "alert_type": item["alert_type"],
                    "status": status,
                    "channel": channel,
                    "grouped": item["grouped"],
                    "count": len(item["alerts"]),
                })

                for alert in item["alerts"]:
                    if status in ("sent", "unavailable"):
                        active_conditions[alert["condition_key"]] = {
                            "condition_key": alert["condition_key"],
                            "alert_type": alert["alert_type"],
                            "medicine_id": alert["medicine_id"],
                            "batch_id": alert["batch_id"],
                            "medicine_name": alert.get("medicine_name"),
                            "batch_number": alert.get("batch_number"),
                            "expiry_date": alert.get("expiry_date"),
                            "quantity": alert.get("quantity"),
                            "days_remaining": alert.get("days_remaining"),
                            "message": alert["message"],
                            "first_seen_at": now,
                            "last_notified_at": now,
                        }
                    history.append({
                        "id": str(uuid4()),
                        "condition_key": alert["condition_key"],
                        "alert_type": alert["alert_type"],
                        "medicine_id": alert["medicine_id"],
                        "batch_id": alert["batch_id"],
                        "medicine_name": alert.get("medicine_name"),
                        "batch_number": alert.get("batch_number"),
                        "expiry_date": alert.get("expiry_date"),
                        "quantity": alert.get("quantity"),
                        "days_remaining": alert.get("days_remaining"),
                        "title": item["title"],
                        "message": alert["message"],
                        "status": status,
                        "channel": channel,
                        "workspace_uid": uid,
                        "grouped": item["grouped"],
                        "created_at": now,
                    })

            state["workspace_uid"] = uid
            state["active_conditions"] = active_conditions
            state["history"] = history[-MAX_HISTORY_ITEMS:]
            if resolved_keys or new_alerts:
                self.state_store.save(state, workspace_uid=uid)

            summary = {
                "enabled": True,
                "workspace_uid": uid,
                "checked": len(current_by_key),
                "notified": notified_count,
                "suppressed": suppressed_count,
                "resolved": len(resolved_keys),
                "failed": failed_count,
                "notifications": sent_notifications,
            }
            if sent_notifications:
                self.notifications_dispatched.emit(summary)
            return summary

    def get_history(self, limit=50, workspace_uid=None):
        """Return recent desktop notification history for the active or given workspace."""
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        return self.state_store.get_history(limit=limit, workspace_uid=uid)

    def get_active_conditions(self, workspace_uid=None):
        """Return currently tracked active alert conditions for duplicate prevention."""
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        return self.state_store.get_active_conditions(workspace_uid=uid)

    def clear_history(self, workspace_uid=None):
        """Clear persisted notification state and history for the active or given workspace."""
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        return self.state_store.clear(workspace_uid=uid)
