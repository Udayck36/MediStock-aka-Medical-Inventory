"""Background Auto Sync / Manual Sync coordinator for authenticated MediStock accounts."""

import threading

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from config.constants import GUEST_UID, SYNC_MODE_AUTO, SYNC_MODE_MANUAL
from config.settings import load_settings, save_settings
from database.sqlite_manager import get_active_workspace_uid
from database.workspace_events import (
    register_sync_enqueue_listener,
    unregister_sync_enqueue_listener,
)
from services.connectivity import ConnectivityMonitor


class SyncCoordinator(QObject):
    """
    Centralizes Auto Sync vs Manual Sync behavior, connectivity monitoring,
    debounced background uploads, automatic reconnection retries, and progress reporting.

    Guest Mode is strictly excluded from all cloud synchronization and probes.
    """

    state_changed = pyqtSignal(dict)
    connectivity_changed = pyqtSignal(bool)
    sync_started = pyqtSignal(int)
    sync_progress = pyqtSignal(int, int)
    sync_finished = pyqtSignal(dict)
    sync_failed = pyqtSignal(str)
    _internal_connectivity = pyqtSignal(bool, bool)
    _internal_enqueue = pyqtSignal(str)
    _internal_progress = pyqtSignal(int, int)
    _internal_done = pyqtSignal(object, object, str)

    def __init__(
        self,
        account_manager,
        outbox_sync,
        auth_service,
        session_manager,
        connectivity_monitor=None,
        check_interval_ms=15000,
        debounce_ms=1500,
        manage_workspaces=True,
        parent=None,
    ):
        super().__init__(parent)
        self.account_manager = account_manager
        self.outbox_sync = outbox_sync
        self.auth_service = auth_service
        self.session_manager = session_manager
        self.connectivity = connectivity_monitor or ConnectivityMonitor()
        self._manage_workspaces = bool(manage_workspaces)

        self._sync_in_progress = False
        self._sync_lock = threading.RLock()
        self._last_error = None
        self._progress_done = 0
        self._progress_total = 0
        self._active_sync_status = "idle"
        self._stopped = False

        # Connect thread-safe internal relay signals
        self._internal_connectivity.connect(self._on_connectivity_result)
        self._internal_enqueue.connect(self._on_enqueue_on_main)
        self._internal_progress.connect(self._on_worker_progress)
        self._internal_done.connect(self._on_worker_done)

        # Listen to SQLite outbox enqueue events so Auto Sync responds quickly
        self._enqueue_cb = self._handle_sync_enqueued
        register_sync_enqueue_listener(self._enqueue_cb)

        # Debounce timer for rapid edits/sales before auto-pushing
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(max(100, int(debounce_ms)))
        self._debounce_timer.timeout.connect(self._on_debounce_timeout)

        # Periodic connectivity & retry timer
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(max(1000, int(check_interval_ms)))
        self._poll_timer.timeout.connect(self._on_poll_tick)

    def start(self):
        if self._stopped:
            return
        self._poll_timer.start()
        if not self.is_guest():
            self.check_connectivity_async()
        self.emit_state()

    def stop(self):
        self._stopped = True
        self._poll_timer.stop()
        self._debounce_timer.stop()
        unregister_sync_enqueue_listener(self._enqueue_cb)

    def active_uid(self):
        if self._manage_workspaces:
            return get_active_workspace_uid() or GUEST_UID
        session = self.session_manager.get_session()
        return getattr(session, "uid", None) or GUEST_UID

    def is_guest(self):
        uid = self.active_uid()
        return not uid or uid == GUEST_UID

    def is_connected(self):
        return self.connectivity.is_connected()

    def is_syncing(self):
        with self._sync_lock:
            return self._sync_in_progress

    def get_sync_mode(self, uid=None):
        target = uid or self.active_uid()
        if not target or target == GUEST_UID:
            return None
        if self._manage_workspaces and hasattr(self.account_manager, "get_sync_mode"):
            return self.account_manager.get_sync_mode(target)
        saved = str(load_settings().get("sync_mode") or SYNC_MODE_AUTO).lower()
        return saved if saved in (SYNC_MODE_AUTO, SYNC_MODE_MANUAL) else SYNC_MODE_AUTO

    def set_sync_mode(self, mode, uid=None):
        target = uid or self.active_uid()
        if not target or target == GUEST_UID:
            return None
        clean = SYNC_MODE_AUTO if str(mode).lower() == SYNC_MODE_AUTO else SYNC_MODE_MANUAL
        if self._manage_workspaces and hasattr(self.account_manager, "set_sync_mode"):
            self.account_manager.set_sync_mode(target, clean)
        settings = load_settings()
        settings["sync_mode"] = clean
        save_settings(settings)
        self._last_error = None
        self.emit_state()

        # When switching to Auto Sync while online with pending changes, trigger sync automatically
        if clean == SYNC_MODE_AUTO and self.is_connected() and self.get_pending_count(target) > 0:
            self.trigger_auto_sync()
        elif clean == SYNC_MODE_MANUAL:
            self._debounce_timer.stop()
        return clean

    def toggle_sync_mode(self):
        if self.is_guest():
            return None
        current = self.get_sync_mode()
        nxt = SYNC_MODE_MANUAL if current == SYNC_MODE_AUTO else SYNC_MODE_AUTO
        return self.set_sync_mode(nxt)

    def get_pending_count(self, uid=None):
        target = uid or self.active_uid()
        if not target or target == GUEST_UID:
            return 0
        if self._manage_workspaces and hasattr(self.account_manager, "get_pending_sync_count"):
            return int(self.account_manager.get_pending_sync_count(target))
        if hasattr(self.outbox_sync, "get_pending_count"):
            return int(self.outbox_sync.get_pending_count(target))
        return 0

    def get_last_synced_at(self, uid=None):
        target = uid or self.active_uid()
        if not target or target == GUEST_UID:
            return None
        if self._manage_workspaces:
            acc = self.account_manager.get_account(target)
            if acc and acc.get("last_synced_at"):
                return acc["last_synced_at"]
        if hasattr(self.outbox_sync, "get_last_synced_at"):
            return self.outbox_sync.get_last_synced_at()
        return None

    def get_state(self):
        uid = self.active_uid()
        guest = not uid or uid == GUEST_UID
        if guest:
            return {
                "is_guest": True,
                "workspace_uid": GUEST_UID,
                "is_connected": False,
                "connectivity_checked": False,
                "sync_mode": None,
                "pending_count": 0,
                "last_synced_at": None,
                "sync_status": "local_only",
                "is_syncing": False,
                "progress_done": 0,
                "progress_total": 0,
                "last_error": None,
            }

        pending = self.get_pending_count(uid)
        connected = self.connectivity.is_connected()
        sync_mode = self.get_sync_mode(uid)
        last_synced = self.get_last_synced_at(uid)
        syncing = self.is_syncing()

        if syncing:
            status = "syncing"
        elif self._last_error:
            status = "failed"
        elif not connected:
            status = "offline"
        elif pending > 0:
            status = "pending"
        elif last_synced:
            status = "synced"
        else:
            status = "idle"

        return {
            "is_guest": False,
            "workspace_uid": uid,
            "is_connected": connected,
            "connectivity_checked": self.connectivity.has_checked(),
            "sync_mode": sync_mode,
            "pending_count": pending,
            "last_synced_at": last_synced,
            "sync_status": status,
            "is_syncing": syncing,
            "progress_done": self._progress_done,
            "progress_total": self._progress_total,
            "last_error": self._last_error,
        }

    def emit_state(self):
        self.state_changed.emit(self.get_state())

    def check_connectivity_sync(self):
        changed, connected = self.connectivity.check_now()
        if changed:
            self.connectivity_changed.emit(connected)
        self.emit_state()
        return connected

    def check_connectivity_async(self):
        if self._stopped or self.is_guest():
            return
        self.connectivity.check_async(
            on_result=lambda changed, connected: self._internal_connectivity.emit(changed, connected)
        )

    def _on_connectivity_result(self, changed, connected):
        if self._stopped:
            return
        if changed:
            self.connectivity_changed.emit(connected)
        self.emit_state()
        # Automatic retry ONLY in Auto Sync mode for authenticated users
        if (
            connected
            and not self.is_guest()
            and self.get_sync_mode() == SYNC_MODE_AUTO
            and self.get_pending_count() > 0
            and not self.is_syncing()
        ):
            self.trigger_auto_sync()

    def _handle_sync_enqueued(self, account_uid, _entity_type, _entity_uuid):
        if self._stopped or not account_uid or account_uid == GUEST_UID:
            return
        self._internal_enqueue.emit(str(account_uid))

    def _on_enqueue_on_main(self, account_uid):
        if self._stopped or account_uid != self.active_uid():
            return
        self.emit_state()
        if self.get_sync_mode(account_uid) == SYNC_MODE_AUTO:
            self._debounce_timer.start()

    def _on_debounce_timeout(self):
        if self._stopped or self.is_guest():
            return
        if self.get_sync_mode() != SYNC_MODE_AUTO:
            return
        if self.get_pending_count() == 0:
            return
        if not self.connectivity.has_checked():
            self.check_connectivity_async()
            return
        if self.connectivity.is_connected():
            self.trigger_auto_sync()

    def _on_poll_tick(self):
        if self._stopped or self.is_guest():
            return
        self.check_connectivity_async()

    def trigger_auto_sync(self):
        """Start a non-blocking background sync ONLY if Auto Sync is active for an auth user."""
        if self.is_guest() or self.get_sync_mode() != SYNC_MODE_AUTO:
            return False
        if not self.is_connected():
            return False
        return self.start_sync_async(ignore_backoff=False, is_manual=False)

    def start_sync_async(self, ignore_backoff=True, is_manual=True):
        """Execute outbox sync + incremental pull on a background thread without blocking UI."""
        uid = self.active_uid()
        if not uid or uid == GUEST_UID:
            return False

        with self._sync_lock:
            if self._sync_in_progress:
                return False
            self._sync_in_progress = True

        total = self.get_pending_count(uid)
        self._progress_done = 0
        self._progress_total = total
        self._last_error = None
        self.sync_started.emit(total)
        self.emit_state()

        def _worker():
            try:
                session = self.auth_service.get_valid_session()
            except Exception as auth_err:
                self._internal_done.emit(None, auth_err, uid)
                return

            def _progress(done, grand_total, _event):
                self._internal_progress.emit(int(done), int(grand_total))

            try:
                result = self.outbox_sync.sync_account_now(
                    uid=uid,
                    session=session,
                    ignore_backoff=ignore_backoff,
                    progress_callback=_progress,
                )
                self._internal_done.emit(result, None, uid)
            except TypeError:
                # Backward compatibility with mock outbox implementations
                try:
                    result = self.outbox_sync.sync_account_now(uid=uid, session=session)
                    self._internal_done.emit(result, None, uid)
                except Exception as err:
                    self._internal_done.emit(None, err, uid)
            except Exception as err:
                self._internal_done.emit(None, err, uid)

        thread = threading.Thread(
            target=_worker,
            name="medistock-sync-worker",
            daemon=True,
        )
        thread.start()
        return True

    def sync_blocking(self, ignore_backoff=True, progress_callback=None):
        """
        Synchronously flush pending changes (used by ExitManager on shutdown).

        Returns (success: bool, result_or_error).
        """
        uid = self.active_uid()
        if not uid or uid == GUEST_UID:
            return False, "Guest Mode is local-only and never syncs to Firebase."

        with self._sync_lock:
            if self._sync_in_progress:
                return False, "A synchronization operation is already in progress."
            self._sync_in_progress = True

        self._last_error = None
        self.emit_state()
        try:
            session = self.auth_service.get_valid_session()
            try:
                result = self.outbox_sync.sync_account_now(
                    uid=uid,
                    session=session,
                    ignore_backoff=ignore_backoff,
                    progress_callback=progress_callback,
                )
            except TypeError:
                result = self.outbox_sync.sync_account_now(uid=uid, session=session)

            if int(result.get("failed", 0)) > 0:
                self._last_error = f"{result['failed']} change(s) could not be synchronized."
                if self._manage_workspaces:
                    self.account_manager.update_sync_status(uid, "failed")
                return False, self._last_error

            if self._manage_workspaces:
                self.account_manager.update_sync_status(
                    uid, "synced", last_synced_at=result.get("last_synced_at")
                )
            self.connectivity.set_connected_state(True)
            return True, result
        except Exception as err:
            self._last_error = str(err)
            if self._manage_workspaces:
                self.account_manager.update_sync_status(uid, "failed")
            return False, str(err)
        finally:
            with self._sync_lock:
                self._sync_in_progress = False
            self.emit_state()

    def _on_worker_progress(self, done, total):
        self._progress_done = done
        self._progress_total = total
        self.sync_progress.emit(done, total)
        self.emit_state()

    def _on_worker_done(self, result, error, uid):
        with self._sync_lock:
            self._sync_in_progress = False

        if error is not None or result is None:
            msg = str(error or "Synchronization failed.")
            self._last_error = msg
            if self._manage_workspaces and uid and uid != GUEST_UID:
                if "expired" in msg.lower() or "sign in" in msg.lower():
                    self.account_manager.update_auth_status(uid, "expired")
                else:
                    self.account_manager.update_sync_status(uid, "failed")
            self.sync_failed.emit(msg)
            self.emit_state()
            return

        if int(result.get("failed", 0)) > 0:
            self._last_error = f"{result['failed']} change(s) failed to sync — retained locally."
            if self._manage_workspaces and uid and uid != GUEST_UID:
                self.account_manager.update_sync_status(uid, "failed")
        else:
            self._last_error = None
            self.connectivity.set_connected_state(True)
            if self._manage_workspaces and uid and uid != GUEST_UID:
                self.account_manager.update_sync_status(
                    uid, "synced", last_synced_at=result.get("last_synced_at")
                )
        self._progress_done = int(result.get("pushed", 0))
        self._progress_total = int(result.get("total", self._progress_done))
        self.sync_finished.emit(dict(result))
        self.emit_state()
