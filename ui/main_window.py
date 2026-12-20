import time

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtGui import QIcon, QKeySequence
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QShortcut,
    QVBoxLayout,
    QWidget,
)

from config.constants import (
    APP_ICON_PATH,
    GUEST_UID,
    MAX_AUTHENTICATED_ACCOUNTS,
    MODE_OFFLINE,
    MODE_ONLINE,
    SYNC_MODE_AUTO,
    SYNC_MODE_MANUAL,
)
from config.settings import load_settings
from database import sqlite_manager
from database.sqlite_manager import get_active_workspace_uid
from firebase.auth_service import FirebaseAuthError, auth_service as default_auth_service
from firebase.session_manager import session_manager as default_session_manager
from services.account_manager import MaxAccountsReachedError, account_manager as default_account_manager
from services.desktop_notification_service import DesktopNotificationService
from services.email_notification_service import EmailNotificationService
from services.exit_manager import (
    ACTION_AUTO_SYNC_AND_EXIT,
    ACTION_EXIT_IMMEDIATELY,
    CHOICE_CANCEL,
    CHOICE_SAVE_LOCAL_AND_EXIT,
    CHOICE_SYNC_AND_EXIT,
    ExitManager,
)
from services.guest_migration_service import GuestMigrationService
from services.mobile_bridge import mobile_bridge_service
from services.mode_manager import (
    AuthenticationRequiredError,
    mode_manager as default_mode_manager,
)
from services.sync_coordinator import SyncCoordinator
from services.sync_service import outbox_sync_service
from ui.components.animations import SmoothStackedWidget
from ui.components.command_palette import CommandPaletteDialog
from ui.components.cursor_glow import CursorGlow
from ui.components.exit_dialog import ExitConfirmDialog, SyncOnExitProgressDialog
from ui.components.sidebar import Sidebar
from ui.components.toast import ToastManager
from ui.login import AccountSwitcherDialog, GuestTransitionDialog, LoginDialog
from ui.pages.backend_pages import (
    AnalyticsPage,
    CreditPage,
    CustomerPage,
    InventoryPage,
    ReportsPage,
    SalesPage,
    SettingsPage,
)
from ui.pages.dashboard_page import DashboardPage


class MainWindow(QMainWindow):
    mode_changed = pyqtSignal(str)
    _refresh_finished = pyqtSignal(object, object)

    def __init__(
        self,
        mode_manager=None,
        auth_service=None,
        session_manager=None,
        login_dialog_factory=None,
        account_switcher_factory=None,
        account_manager=None,
        outbox_sync=None,
        migration_service=None,
        connectivity_monitor=None,
        exit_dialog_factory=None,
        sync_progress_factory=None,
        desktop_notifications=None,
        email_notifications=None,
    ):
        super().__init__()
        self.mode_manager = mode_manager or default_mode_manager
        self.auth_service = auth_service or default_auth_service
        self.session_manager = session_manager or default_session_manager
        self._manage_workspaces = (
            account_manager is not None
            or sqlite_manager.database_connection is None
            or get_active_workspace_uid() is not None
        )
        self.account_manager = account_manager or default_account_manager
        self.outbox_sync = outbox_sync or outbox_sync_service
        self.migration_service = migration_service or GuestMigrationService
        self._login_dialog_factory = login_dialog_factory or LoginDialog
        self._account_switcher_factory = account_switcher_factory or AccountSwitcherDialog
        self._exit_dialog_factory = exit_dialog_factory
        self._sync_progress_factory = sync_progress_factory or SyncOnExitProgressDialog
        self._mode_switch_busy = False
        self._exit_in_progress = False
        self._force_close_confirmed = False
        self._refresh_finished.connect(self._on_session_refresh_finished)

        self.sync_coordinator = SyncCoordinator(
            account_manager=self.account_manager,
            outbox_sync=self.outbox_sync,
            auth_service=self.auth_service,
            session_manager=self.session_manager,
            connectivity_monitor=connectivity_monitor,
            manage_workspaces=self._manage_workspaces,
            parent=self,
        )
        self._connectivity_injected = connectivity_monitor is not None

        self.setWindowTitle("MediStock - Medical Inventory Management")
        self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.setMinimumSize(980, 680)
        self.resize(1280, 820)

        container = QWidget()
        container.setObjectName("appContainer")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar()
        self.sidebar.navigation_requested.connect(self.switch_page)
        self.sidebar.mode_toggle_requested.connect(self.toggle_mode)
        self.sidebar.quick_jump_requested.connect(self.open_command_palette)
        self.sidebar.switch_account_requested.connect(self.switch_account)
        self.sidebar.logout_requested.connect(self.logout_account)
        self.sidebar.sync_now_requested.connect(self._on_manual_sync_clicked)
        self.sidebar.sync_mode_changed.connect(self.set_sync_mode)
        self.sync_coordinator.state_changed.connect(self._on_sync_state_changed)
        self.sync_coordinator.sync_finished.connect(self._on_bg_sync_finished)
        self.sync_coordinator.sync_failed.connect(self._on_bg_sync_failed)
        self.sync_coordinator.connectivity_changed.connect(self._on_connectivity_changed)
        layout.addWidget(self.sidebar)

        self._palette_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self._palette_shortcut.activated.connect(self.open_command_palette)

        content = QWidget()
        content.setObjectName("contentContainer")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 10)
        self.page_stack = SmoothStackedWidget()
        content_layout.addWidget(self.page_stack)
        layout.addWidget(content, 1)
        self.content_container = content
        self.setCentralWidget(container)

        self.toast = ToastManager(self)
        self.cursor_glow = CursorGlow(self)
        self.desktop_notifications = desktop_notifications or DesktopNotificationService(
            fallback_notifier=self.show_toast,
            workspace_uid_provider=lambda: self._active_uid() or GUEST_UID,
            parent=self,
        )
        self.desktop_notifications.notification_clicked.connect(self._bring_to_front)
        self.email_notifications = email_notifications or EmailNotificationService(
            session_manager=self.session_manager,
            workspace_uid_provider=lambda: self._active_uid() or GUEST_UID,
            parent=self,
        )
        self.email_notifications.email_dispatched.connect(self._on_email_dispatched)

        self.pages = {
            "dashboard": DashboardPage(),
            "inventory": InventoryPage(),
            "sales": SalesPage(),
            "customers": CustomerPage(),
            "credit": CreditPage(),
            "analytics": AnalyticsPage(),
            "reports": ReportsPage(),
            "settings": SettingsPage(),
        }
        for page in self.pages.values():
            self.page_stack.addWidget(page)

        self.pages["sales"].inventory_requested.connect(
            lambda: self.switch_page("inventory")
        )
        if hasattr(self.pages["sales"], "sale_completed"):
            self.pages["sales"].sale_completed.connect(self._on_sale_completed)
        if hasattr(self.pages["settings"], "settings_saved"):
            self.pages["settings"].settings_saved.connect(self.reload_active_workspace)
        if hasattr(self.pages["settings"], "notifications_panel") and hasattr(
            self.pages["settings"].notifications_panel, "set_email_service"
        ):
            self.pages["settings"].notifications_panel.set_email_service(self.email_notifications)
        if hasattr(self.pages["dashboard"], "navigate_requested"):
            self.pages["dashboard"].navigate_requested.connect(
                self._navigate_from_dashboard
            )

        settings = load_settings()
        self.sidebar.set_density(settings.get("ui_density", "comfortable"))
        app = QApplication.instance()
        if app is not None and app.property("medistock_accent"):
            self.sidebar.set_accent(app.property("medistock_accent"))

        self._initialize_offline_first_mode()
        if QApplication.platformName() != "offscreen" or self._connectivity_injected:
            self.sync_coordinator.start()
        else:
            self.sync_coordinator.emit_state()
        if QApplication.platformName() != "offscreen":
            self.desktop_notifications.start()
            self.email_notifications.start()
        self.current_page = None
        self.switch_page("dashboard")
        self.statusBar().showMessage("MediStock is ready · Offline Mode")

    def _active_uid(self):
        if self._manage_workspaces:
            return get_active_workspace_uid() or GUEST_UID
        session = self.session_manager.get_session()
        return getattr(session, "uid", None)

    def _sync_sidebar_mode(self, mode, busy=False):
        session = self.session_manager.get_session()
        email = getattr(session, "email", None) if session is not None else None
        saved = bool(self.session_manager.get_saved_accounts())
        workspace_uid = self._active_uid()
        operational_status = None
        pending_sync = 0
        last_synced_at = None

        if self._manage_workspaces and workspace_uid:
            acc = self.account_manager.get_account(workspace_uid) if workspace_uid != GUEST_UID else None
            if acc is not None:
                email = email or acc.get("email")
                last_synced_at = acc.get("last_synced_at")
                pending_sync = self.account_manager.get_pending_sync_count(workspace_uid)
                sync_failed = acc.get("sync_status") == "failed"
                auth_expired = acc.get("auth_status") == "expired"
            else:
                sync_failed = False
                auth_expired = False

            operational_status = self.mode_manager.get_operational_status(
                workspace_uid=workspace_uid,
                is_authenticated=bool(
                    session is not None
                    or (acc is not None and acc.get("auth_status") == "authenticated")
                ),
                session_expired=auth_expired,
                online_enabled=(mode == MODE_ONLINE),
                pending_count=pending_sync,
                sync_failed=sync_failed,
            )

        sync_state = self.sync_coordinator.get_state() if hasattr(self, "sync_coordinator") else None
        self.sidebar.set_mode_state(
            mode,
            user_email=email,
            busy=busy,
            authenticated=self.session_manager.is_authenticated(),
            has_saved_accounts=saved,
            workspace_uid=workspace_uid,
            operational_status=operational_status,
            pending_sync=pending_sync,
            last_synced_at=last_synced_at,
            sync_state=sync_state,
        )

    def _on_sync_state_changed(self, state):
        if hasattr(self, "sidebar"):
            self.sidebar.update_sync_panel(state)

    def _on_connectivity_changed(self, connected):
        if self.sync_coordinator.is_guest():
            return
        if connected:
            if self.sync_coordinator.get_sync_mode() == SYNC_MODE_AUTO and self.sync_coordinator.get_pending_count() > 0:
                self.show_toast("Internet reconnected — retrying pending sync automatically…", kind="info")
        else:
            self.show_toast("Internet offline — changes will be stored locally in SQLite", kind="warning")

    def _on_bg_sync_finished(self, result):
        pushed = int(result.get("pushed", 0))
        pulled = int(result.get("pulled", 0))
        failed = int(result.get("failed", 0))
        conflicts = int(result.get("conflicts", 0))
        if pulled > 0:
            self.reload_active_workspace()
        if failed > 0:
            self.sidebar.flash_feedback("error")
            self.show_toast(
                f"Partial sync · {pushed} synced, {failed} retained locally",
                kind="warning",
                duration_ms=4000,
            )
        elif pushed > 0 or pulled > 0 or conflicts > 0:
            self.sidebar.flash_feedback("error" if conflicts else "success")
            self.show_toast(
                f"Synced · Pushed: {pushed} · Pulled: {pulled}"
                + (f" · Conflicts: {conflicts}" if conflicts else ""),
                kind="warning" if conflicts else "success",
            )
        else:
            self.sidebar.flash_feedback("success")
            self.show_toast("All changes are already synchronized with cloud", kind="success")

    def _on_bg_sync_failed(self, message):
        self.sidebar.flash_feedback("error")
        self.show_toast(
            f"Sync failed (changes preserved locally): {message}",
            kind="error",
            duration_ms=4200,
        )

    def set_sync_mode(self, mode):
        """Switch Auto Sync / Manual Sync preference for the active authenticated user."""
        if self.sync_coordinator.is_guest():
            return None
        updated = self.sync_coordinator.set_sync_mode(mode)
        if updated == SYNC_MODE_AUTO:
            self.show_toast("Auto Sync enabled — changes sync automatically when online", kind="info")
        elif updated == SYNC_MODE_MANUAL:
            self.show_toast("Manual Sync enabled — changes stay local until you click Sync Now", kind="info")
        return updated

    def _on_manual_sync_clicked(self):
        uid = self._active_uid()
        if not uid or uid == GUEST_UID:
            self.show_toast("Guest Mode is strictly local — sign in to sync with cloud.", kind="info")
            return False
        started = self.sync_coordinator.start_sync_async(ignore_backoff=True, is_manual=True)
        if started:
            self.show_toast("Synchronizing pending changes…", kind="info", duration_ms=1800)
        return started

    def _bring_to_front(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def _on_email_dispatched(self, _result):
        settings_page = self.pages.get("settings") if hasattr(self, "pages") else None
        if (
            settings_page is not None
            and hasattr(settings_page, "notifications_panel")
            and getattr(self, "current_page", None) == "settings"
        ):
            try:
                settings_page.notifications_panel.refresh()
            except Exception:
                pass

    def _on_sale_completed(self):
        """Keep Dashboard/Inventory counts fresh and re-evaluate alerts after a sale."""
        for name in ("dashboard", "inventory"):
            page = self.pages.get(name)
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception:
                    pass
        if hasattr(self, "desktop_notifications"):
            self.desktop_notifications.schedule_check()
        if hasattr(self, "email_notifications"):
            self.email_notifications.schedule_check()

    def reload_active_workspace(self):
        """Refresh all UI pages after switching workspaces or restoring a backup."""
        for name, page in self.pages.items():
            refresh = getattr(page, "refresh", None)
            try:
                if callable(refresh):
                    refresh()
                elif name == "sales" and hasattr(page, "refresh_sources"):
                    page.refresh_sources()
            except Exception:
                pass
        if hasattr(self, "desktop_notifications"):
            self.desktop_notifications.schedule_check()
        if hasattr(self, "email_notifications"):
            self.email_notifications.schedule_check()

    def _initialize_offline_first_mode(self):
        """Restore last active workspace without forcing login; default to Guest Offline."""
        if self._manage_workspaces:
            active_uid = get_active_workspace_uid() or GUEST_UID
            if active_uid != GUEST_UID:
                acc = self.account_manager.get_account(active_uid)
                cached = self.session_manager.get_account_session(active_uid)
                if acc is not None and cached is not None:
                    self.session_manager.switch_account(active_uid)
                    settings = load_settings()
                    restored_mode = (
                        MODE_ONLINE
                        if settings.get("mode") == MODE_ONLINE and cached.expires_at > time.time() + 30
                        else MODE_OFFLINE
                    )
                    self.mode_manager.set_mode(restored_mode)
                    self._sync_sidebar_mode(restored_mode)
                    return

        try:
            current = self.mode_manager.get_mode()
        except AuthenticationRequiredError:
            current = None
        if current != MODE_OFFLINE:
            self.mode_manager.set_mode(MODE_OFFLINE)
        self._sync_sidebar_mode(MODE_OFFLINE)

    def current_mode(self):
        try:
            return self.mode_manager.get_mode()
        except AuthenticationRequiredError:
            return MODE_OFFLINE

    def is_online_mode(self):
        try:
            return self.mode_manager.is_online()
        except AuthenticationRequiredError:
            return False

    def toggle_mode(self):
        if self._mode_switch_busy:
            return
        if self.current_mode() == MODE_ONLINE:
            self.switch_to_offline_mode()
        else:
            self.switch_to_online_mode()

    def switch_to_offline_mode(self):
        """Switch immediately to Offline Mode without clearing any existing Firebase session."""
        self.mode_manager.set_mode(MODE_OFFLINE)
        self._sync_sidebar_mode(MODE_OFFLINE)
        self.statusBar().showMessage(
            f"MediStock | {(self.current_page or 'dashboard').title()} · Offline Mode"
        )
        self.show_toast("Offline Mode active — using local SQLite database", kind="info")
        self.mode_changed.emit(MODE_OFFLINE)
        return True

    def logout_account(self):
        """Sign out only the current Firebase account and switch cleanly to Guest / Offline Mode."""
        if self._manage_workspaces:
            uid = self._active_uid()
            if uid and uid != GUEST_UID:
                pending = self.account_manager.get_pending_sync_count(uid)
                if pending > 0 and self.isVisible():
                    choice = QMessageBox.question(
                        self,
                        "Unsynchronized Changes Detected",
                        f"You have {pending} unsynchronized local change(s) in this account.\n\n"
                        "Would you like to log out anyway? Your cloud data, Guest workspace, and other "
                        "saved accounts remain untouched.",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    if choice != QMessageBox.Yes:
                        return False
                self.account_manager.logout_account(uid)
                self.reload_active_workspace()
        else:
            self.auth_service.logout(forget_account=True)

        self.mode_manager.set_mode(MODE_OFFLINE)
        self._sync_sidebar_mode(MODE_OFFLINE)
        self.statusBar().showMessage(
            f"MediStock | {(self.current_page or 'dashboard').title()} · Offline Mode"
        )
        self.show_toast("Signed out of current account — Guest Mode active", kind="info")
        self.mode_changed.emit(MODE_OFFLINE)
        return True

    def remove_account(self, uid):
        """Remove an account from this device after creating a verified backup; preserves cloud data."""
        if not self._manage_workspaces or not uid or uid == GUEST_UID:
            return False
        pending = self.account_manager.get_pending_sync_count(uid)
        acc = self.account_manager.get_account(uid) or {}
        label = acc.get("email") or uid
        warn = (
            f"Remove '{label}' from this device?\n\n"
            "• A local database backup will be created automatically before removal.\n"
            "• Your Firebase cloud data and other saved accounts remain completely intact.\n"
            "• Guest Mode remains available."
        )
        if pending > 0:
            warn += f"\n\nWARNING: This account currently has {pending} unsynchronized local change(s)."
        reply = QMessageBox.question(
            self,
            "Remove Account from Device",
            warn,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return False

        self.account_manager.remove_account_from_device(uid)
        self.reload_active_workspace()
        self.mode_manager.set_mode(MODE_OFFLINE)
        self._sync_sidebar_mode(MODE_OFFLINE)
        self.show_toast(f"Removed {label} from this device (cloud data preserved)", kind="info")
        self.mode_changed.emit(MODE_OFFLINE)
        return True

    def sync_now(self):
        """Synchronize the active authenticated account workspace incrementally with Firestore."""
        uid = self._active_uid()
        if not self._manage_workspaces or not uid or uid == GUEST_UID:
            self.show_toast("Guest Mode is strictly local — sign in to sync with cloud.", kind="info")
            return False
        ok, info = self.sync_coordinator.sync_blocking(ignore_backoff=True)
        if ok:
            self.sidebar.flash_feedback("success")
            self.reload_active_workspace()
            self._sync_sidebar_mode(self.current_mode())
            self.show_toast(
                f"Synced · Pushed: {info['pushed']} · Pulled: {info['pulled']} · Conflicts: {info['conflicts']}",
                kind="warning" if info.get("conflicts") else "success",
            )
            return True
        self.sidebar.flash_feedback("error")
        self._sync_sidebar_mode(self.current_mode())
        self.show_toast(f"Sync failed (local changes preserved): {info}", kind="error", duration_ms=4200)
        return False

    def _complete_authenticated_login(self, session):
        """Register new account, handle Guest-to-Account transition if populated, and activate workspace."""
        if not self._manage_workspaces:
            return self._activate_online_session(session)

        existing = self.account_manager.get_account(session.uid)
        try:
            self.account_manager.register_account(session)
        except MaxAccountsReachedError as limit_err:
            self.session_manager.forget_account(session.uid)
            QMessageBox.warning(self, "MediStock — Account Limit", str(limit_err))
            self._sync_sidebar_mode(self.current_mode())
            return False

        if existing is None:
            summary = self.migration_service.inspect_guest_inventory()
            if summary.get("has_data"):
                dlg = GuestTransitionDialog(
                    summary,
                    account_email=session.email,
                    plan_provider=lambda: self.migration_service.prepare_migration_plan(session.uid, session),
                    parent=self,
                )
                if dlg.exec_() == QDialog.Accepted and dlg.choice == GuestTransitionDialog.CHOICE_MIGRATE:
                    try:
                        mig = self.migration_service.execute_guest_migration(
                            session.uid, session=session, sync_to_cloud=True
                        )
                        pushed = (mig.get("sync_result") or {}).get("pushed", 0)
                        imported = mig.get("imported_medicines", 0)
                        self.show_toast(
                            f"Migrated Guest inventory ({imported} medicines, {pushed} synced)",
                            kind="success",
                        )
                    except Exception as err:
                        QMessageBox.warning(
                            self,
                            "MediStock — Migration Notice",
                            f"Workspace created, backup saved, cloud sync deferred: {err}",
                        )
                else:
                    self.account_manager.activate_account_workspace(session.uid)
            else:
                self.account_manager.activate_account_workspace(session.uid)
        else:
            self.account_manager.activate_account_workspace(session.uid)

        self.reload_active_workspace()
        return self._activate_online_session(session)

    def switch_account(self):
        """Switch between saved Firebase accounts, Guest Mode, or add a new account."""
        if self._mode_switch_busy:
            return False
        accounts_arg = (
            self.account_manager.get_all_profiles()
            if self._manage_workspaces
            else self.session_manager.get_saved_accounts()
        )
        dialog = self._account_switcher_factory(
            accounts=accounts_arg,
            current_session=self.session_manager.get_session(),
            parent=self,
        )
        if dialog.exec_() != QDialog.Accepted or not dialog.selected_action:
            return False

        action, uid = dialog.selected_action
        if action == "logout":
            return self.logout_account()
        if action == "remove":
            return self.remove_account(uid)
        if action == "add":
            if (
                self._manage_workspaces
                and len(self.account_manager.get_registered_accounts()) >= MAX_AUTHENTICATED_ACCOUNTS
            ):
                QMessageBox.warning(
                    self,
                    "MediStock — Account Limit",
                    "You have reached the maximum of 5 authenticated accounts. Remove an existing account from this device to add another.",
                )
                return False
            login_dlg = self._login_dialog_factory(
                auth_service=self.auth_service,
                parent=self,
            )
            if login_dlg.exec_() == QDialog.Accepted and self.session_manager.is_authenticated():
                return self._complete_authenticated_login(self.session_manager.get_session())
            return False
        if action == "switch" and uid == GUEST_UID:
            if self._manage_workspaces:
                self.account_manager.activate_guest_workspace()
                self.reload_active_workspace()
            self.mode_manager.set_mode(MODE_OFFLINE)
            self._sync_sidebar_mode(MODE_OFFLINE)
            self.show_toast("Guest Mode active — isolated local workspace", kind="info")
            self.mode_changed.emit(MODE_OFFLINE)
            return True
        if action == "switch" and uid:
            if self._manage_workspaces:
                self.account_manager.activate_account_workspace(uid)
                self.reload_active_workspace()
            self.session_manager.switch_account(uid)
            return self.switch_to_online_mode()
        return False

    def switch_to_online_mode(self):
        """Activate Online Mode after validating, refreshing, or obtaining a Firebase session."""
        if self._mode_switch_busy:
            return False

        session = self.session_manager.get_session()
        if session is None:
            saved = self.session_manager.get_saved_accounts()
            if saved:
                self.session_manager.switch_account(saved[-1].uid)
                session = self.session_manager.get_session()

        if session is None:
            if (
                self._manage_workspaces
                and len(self.account_manager.get_registered_accounts()) >= MAX_AUTHENTICATED_ACCOUNTS
            ):
                QMessageBox.warning(
                    self,
                    "MediStock — Account Limit",
                    "You have reached the maximum of 5 authenticated accounts. Remove an existing account from this device to add another.",
                )
                return False
            dialog = self._login_dialog_factory(
                auth_service=self.auth_service,
                parent=self,
            )
            if dialog.exec_() == QDialog.Accepted and self.session_manager.is_authenticated():
                active_session = self.session_manager.get_session()
                return self._complete_authenticated_login(active_session)
            self.mode_manager.set_mode(MODE_OFFLINE)
            self._sync_sidebar_mode(MODE_OFFLINE)
            return False

        if self._manage_workspaces and get_active_workspace_uid() != session.uid:
            self.account_manager.register_account(session)
            self.account_manager.activate_account_workspace(session.uid)
            self.reload_active_workspace()

        if session.expires_at > time.time() + 60:
            try:
                valid_session = self.auth_service.get_valid_session()
                return self._activate_online_session(valid_session)
            except FirebaseAuthError as error:
                self._handle_online_auth_failure(error)
                return False

        # Session expired or near expiry: attempt async token refresh without freezing UI
        self._mode_switch_busy = True
        self._sync_sidebar_mode(MODE_OFFLINE, busy=True)
        try:
            future = self.auth_service.refresh_session_async()
        except Exception as error:
            self._on_session_refresh_finished(None, error)
            return False

        if hasattr(future, "add_done_callback"):
            def _on_done(completed_future):
                try:
                    refreshed = completed_future.result()
                    self._refresh_finished.emit(refreshed, None)
                except Exception as error:
                    self._refresh_finished.emit(None, error)

            future.add_done_callback(_on_done)
        else:
            self._on_session_refresh_finished(future, None)
        return True

    def _on_session_refresh_finished(self, session, error):
        self._mode_switch_busy = False
        if error is not None or session is None:
            self._handle_online_auth_failure(
                error or FirebaseAuthError("Your Firebase session expired. Please sign in again.")
            )
            return
        self._activate_online_session(session)

    def _activate_online_session(self, session):
        if self._manage_workspaces and session is not None:
            self.account_manager.update_auth_status(session.uid, "authenticated")
        self.mode_manager.set_mode(MODE_ONLINE)
        email = getattr(session, "email", None) or None
        if QApplication.platformName() != "offscreen" or self._connectivity_injected:
            self.sync_coordinator.check_connectivity_async()
        self._sync_sidebar_mode(MODE_ONLINE)
        self.statusBar().showMessage(
            f"MediStock | {(self.current_page or 'dashboard').title()} · Online Mode"
        )
        label = f"Online Mode active — {email}" if email else "Online Mode active"
        self.show_toast(label, kind="success")
        if hasattr(self, "desktop_notifications"):
            self.desktop_notifications.schedule_check()
        if hasattr(self, "email_notifications"):
            self.email_notifications.schedule_check()
        self.mode_changed.emit(MODE_ONLINE)
        return True

    def _handle_online_auth_failure(self, error):
        if self._manage_workspaces:
            uid = self._active_uid()
            if uid and uid != GUEST_UID:
                self.account_manager.update_auth_status(uid, "expired")
            self.session_manager.clear()
        else:
            self.auth_service.logout(forget_account=True)
        self.mode_manager.set_mode(MODE_OFFLINE)
        self._sync_sidebar_mode(MODE_OFFLINE)
        message = str(error)
        self.show_toast(message, kind="error", duration_ms=4200)
        if self.isVisible():
            QMessageBox.warning(self, "MediStock — Online Mode", message)
        self.mode_changed.emit(MODE_OFFLINE)

    def open_command_palette(self):
        entries = [
            {"label": "Dashboard", "subtitle": "Overview & KPIs", "action": ("page", "dashboard")},
            {"label": "Inventory Management", "subtitle": "Medicines & batches", "action": ("page", "inventory")},
            {"label": "Suppliers & Auto-PO", "subtitle": "Automated restock orders", "action": ("subtab", "inventory", 1)},
            {"label": "Sales & Checkout", "subtitle": "POS & barcode billing", "action": ("page", "sales")},
            {"label": "Customers", "subtitle": "Customer profiles", "action": ("page", "customers")},
            {"label": "Feedback Dashboard", "subtitle": "Ratings & satisfaction metrics", "action": ("subtab", "customers", 1)},
            {"label": "Customer Feedback", "subtitle": "Record, filter & manage feedback", "action": ("subtab", "customers", 2)},
            {"label": "Credit Management", "subtitle": "Balances & payments", "action": ("page", "credit")},
            {"label": "Analytics Overview", "subtitle": "Live KPIs", "action": ("page", "analytics")},
            {"label": "ML Sales Forecast", "subtitle": "Ridge Seasonal Regression", "action": ("subtab", "analytics", 1)},
            {"label": "Financial Analytics", "subtitle": "Margins, valuation & risk", "action": ("subtab", "analytics", 2)},
            {"label": "Product Movement Analytics", "subtitle": "Fast, moderate & slow-moving medicines", "action": ("subtab", "analytics", 3)},
            {"label": "Reports (TXT / CSV / PDF)", "subtitle": "Export live reports", "action": ("page", "reports")},
            {"label": "Settings — Multi-Branch Sync", "subtitle": "Firebase & JSON snapshots", "action": ("subtab", "settings", 1)},
            {"label": "Settings — Mobile App Bridge", "subtitle": "REST API & Companion UI", "action": ("subtab", "settings", 2)},
            {"label": "Settings — Email & SMS Alerts", "subtitle": "Automated alert channels", "action": ("subtab", "settings", 3)},
            {"label": "Settings — Backups & Audit", "subtitle": "SQLite backup/restore & audit logs", "action": ("subtab", "settings", 4)},
            {"label": "Sync Account Now", "subtitle": "Push outbox & pull Firestore updates", "action": ("fn", "sync_now")},
            {"label": "Scan Medicine Barcode", "subtitle": "Open barcode scanner", "action": ("fn", "scan_barcode")},
            {"label": "Toggle Offline / Online Mode", "subtitle": "Switch local SQLite vs Firebase", "action": ("fn", "toggle_mode")},
            {"label": "Switch Firebase Account", "subtitle": "Switch or add signed-in account", "action": ("fn", "switch_account")},
            {"label": "Logout Current Account", "subtitle": "Sign out and return to Offline Mode", "action": ("fn", "logout")},
        ]
        try:
            for med in self.pages["inventory"].medicines.get_all_medicines():
                bc = med["barcode"] if "barcode" in med.keys() and med["barcode"] else ""
                entries.append({
                    "label": med["medicine_name"],
                    "subtitle": f"Medicine{(' · ⌁ ' + bc) if bc else ''}",
                    "keywords": f"{med['category'] or ''} {med['manufacturer'] or ''} {bc}",
                    "action": ("medicine", med["medicine_id"]),
                })
        except Exception:
            pass

        dlg = CommandPaletteDialog(entries, parent=self)
        if dlg.exec_() != QDialog.Accepted or not dlg.selected_entry:
            return
        act = dlg.selected_entry["action"]
        kind = act[0]
        if kind == "page":
            self.switch_page(act[1])
        elif kind == "subtab":
            _, page_name, tab_idx = act
            self.switch_page(page_name)
            page = self.pages[page_name]
            if hasattr(page, "tab_bar"):
                page.tab_bar.set_current_index(tab_idx)
        elif kind == "fn":
            if act[1] == "scan_barcode":
                self.switch_page("inventory")
                self.pages["inventory"].scan_barcode()
            elif act[1] == "toggle_mode":
                self.toggle_mode()
            elif act[1] == "switch_account":
                self.switch_account()
            elif act[1] == "sync_now":
                self._on_manual_sync_clicked()
            elif act[1] == "logout":
                self.logout_account()
        elif kind == "medicine":
            self.switch_page("inventory")
            inv = self.pages["inventory"]
            inv.tab_bar.set_current_index(0)
            target_id = act[1]
            visible_ids = {item["medicine_id"] for item in getattr(inv, "visible_rows", [])}
            if target_id not in visible_ids:
                inv.search.blockSignals(True)
                inv.search.clear()
                inv.search.blockSignals(False)
                inv.category_filter.blockSignals(True)
                inv.category_filter.setCurrentIndex(0)
                inv.category_filter.blockSignals(False)
                inv.apply_quick_filter("all")
            inv._select_medicine(target_id)

    def show_toast(self, message, kind="success", duration_ms=3000):
        self.toast.show(message, kind=kind, duration_ms=duration_ms)
        self.cursor_glow.raise_()

    def _navigate_from_dashboard(self, page_name, filter_mode=""):
        if page_name == "inventory" and hasattr(self.pages["inventory"], "apply_quick_filter"):
            self.pages["inventory"].apply_quick_filter(filter_mode)
        self.switch_page(page_name)

    def switch_page(self, page_name):
        page = self.pages.get(page_name)
        if page is None:
            return

        refresh = getattr(page, "refresh", None)
        try:
            if callable(refresh):
                refresh()
            elif page_name == "sales":
                page.refresh_sources()
        except Exception as error:
            error_handler = getattr(page, "error", None)
            if callable(error_handler):
                error_handler(page, error)
            else:
                QMessageBox.warning(self, "MediStock", str(error))

        self.page_stack.switch_to(page)
        self.sidebar.set_active_page(page_name)
        self.content_container.setProperty(
            "inventoryMode", page_name == "inventory"
        )
        self.content_container.style().unpolish(self.content_container)
        self.content_container.style().polish(self.content_container)
        self.current_page = page_name

        mode_label = "Online Mode" if self.is_online_mode() else "Offline Mode"
        self.statusBar().showMessage(f"MediStock | {page_name.title()} · {mode_label}")
        self.cursor_glow.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.toast.reposition()
        if hasattr(self, "cursor_glow"):
            self.cursor_glow.setGeometry(self.rect())
            self.cursor_glow.raise_()

    def _run_exit_sync_with_progress(self, heading, total):
        """Run sync during exit with a live progress dialog; preserves local data on failure."""
        dlg = self._sync_progress_factory(
            self.sync_coordinator,
            heading=heading,
            total=total,
            parent=self,
        )
        dlg.start_sync(ignore_backoff=True)
        dlg.exec_()
        if dlg.sync_succeeded:
            return True
        # Sync failed — preserve all local data and inform the user
        error_text = getattr(dlg, "error_message", "") or "Unable to reach Firebase Firestore."
        if self.isVisible() or self._exit_dialog_factory is not None:
            QMessageBox.warning(
                self,
                "Changes Stored Locally",
                f"Synchronization could not be completed:\n{error_text}\n\n"
                "All your changes remain safely stored locally on this device and have NOT been discarded.",
            )
        return False

    def _should_prompt_on_close(self, event):
        if self._force_close_confirmed:
            return False
        if self._exit_dialog_factory is not None:
            return True
        if event.spontaneous():
            return True
        if self.isVisible() and QApplication.platformName() != "offscreen":
            return True
        return False

    def _finalize_close(self):
        if hasattr(self, "email_notifications"):
            self.email_notifications.stop()
        if hasattr(self, "desktop_notifications"):
            self.desktop_notifications.stop()
        if hasattr(self, "sync_coordinator"):
            self.sync_coordinator.stop()
        if mobile_bridge_service.is_running():
            mobile_bridge_service.stop()
        ExitManager.flush_local_database()

    def closeEvent(self, event):
        if self._exit_in_progress:
            event.ignore()
            return

        if not self._should_prompt_on_close(event):
            self._finalize_close()
            super().closeEvent(event)
            return

        self._exit_in_progress = True
        try:
            ctx = ExitManager.build_context(
                self.sync_coordinator,
                self.session_manager,
                connectivity_check=(not self.sync_coordinator.is_guest()),
            )
            plan = ExitManager.plan_exit(ctx)

            if plan.action == ACTION_EXIT_IMMEDIATELY:
                self._finalize_close()
                super().closeEvent(event)
                return

            if plan.action == ACTION_AUTO_SYNC_AND_EXIT:
                if ctx.sync_in_progress:
                    # Wait briefly / avoid cancelling active sync silently
                    QMessageBox.information(
                        self,
                        "Synchronization in Progress",
                        "MediStock is currently synchronizing your changes.\n"
                        "Please wait a moment for it to finish, then close again.",
                    )
                    event.ignore()
                    return
                self._run_exit_sync_with_progress(plan.heading, ctx.pending_count)
                # Whether sync succeeded or failed (with local preservation notice), close cleanly
                self._finalize_close()
                super().closeEvent(event)
                return

            # Interactive confirmation dialog (Manual Online / Auto Offline / Manual Offline / Guest)
            factory = self._exit_dialog_factory or ExitConfirmDialog
            dialog = factory(plan, parent=self)
            result = dialog.exec_()
            choice = getattr(dialog, "choice", CHOICE_CANCEL)

            if result != QDialog.Accepted or choice == CHOICE_CANCEL:
                event.ignore()
                return

            if choice == CHOICE_SYNC_AND_EXIT:
                if ctx.sync_in_progress:
                    QMessageBox.information(
                        self,
                        "Synchronization in Progress",
                        "MediStock is currently synchronizing your changes. Please wait and try closing again.",
                    )
                    event.ignore()
                    return
                self._run_exit_sync_with_progress("Synchronizing Pending Changes…", ctx.pending_count)
                self._finalize_close()
                super().closeEvent(event)
                return

            if choice == CHOICE_SAVE_LOCAL_AND_EXIT:
                self._finalize_close()
                super().closeEvent(event)
                return

            event.ignore()
        finally:
            self._exit_in_progress = False
