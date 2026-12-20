import sqlite3
import time
from datetime import date, timedelta

import pytest
import requests
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication, QDialog, QMessageBox

import database.sqlite_manager as sqlite_manager
import services.mode_manager as mode_module
from config.constants import MODE_OFFLINE, MODE_ONLINE
from database.repositories.batch_repository import BatchRepository
from database.schema import initialize_schema
from firebase.auth_service import FirebaseAuthService
from firebase.session_manager import SessionManager
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.mode_manager import ModeManager
from ui.login import LoginDialog
from ui.main_window import MainWindow


class FakeResponse:
    def __init__(self, body, status_code=200):
        self._body = body
        self.status_code = status_code

    def json(self):
        return self._body


class FakeHTTP:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def firebase_response(**overrides):
    data = {
        "localId": "uid-101",
        "email": "pharmacist@medistock.test",
        "idToken": "id-tok-1",
        "refreshToken": "ref-tok-1",
        "expiresIn": "3600",
    }
    data.update(overrides)
    return data


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    connection = sqlite3.connect(tmp_path / "mode_test.db")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    sqlite_manager.database_connection = connection
    initialize_schema(connection)
    connection.commit()

    settings_state = {"mode": MODE_OFFLINE}

    def fake_load():
        return settings_state.copy()

    def fake_save(new_settings):
        settings_state.clear()
        settings_state.update(new_settings)
        return True

    monkeypatch.setattr(mode_module, "save_settings", fake_save)
    sessions = SessionManager()
    manager = ModeManager(settings_loader=fake_load, session_store=sessions)
    yield settings_state, sessions, manager
    sqlite_manager.close_database_connection()


def _wait_until(app, predicate, timeout_ms=2000):
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_startup_defaults_to_offline_even_when_persisted_online(isolated_env):
    settings_state, sessions, manager = isolated_env
    settings_state["mode"] = MODE_ONLINE
    app = QApplication.instance() or QApplication([])

    auth = FirebaseAuthService(http_client=FakeHTTP(), session_store=sessions)
    window = MainWindow(
        mode_manager=manager,
        auth_service=auth,
        session_manager=sessions,
    )

    assert window.current_page == "dashboard"
    assert window.current_mode() == MODE_OFFLINE
    assert not window.is_online_mode()
    assert window.sidebar.mode_toggle_button.mode() == MODE_OFFLINE
    assert window.sidebar.mode_toggle_button.text() == "OFFLINE MODE"
    window.close()
    app.processEvents()


def test_unauthenticated_online_switch_prompts_login_and_email_login_succeeds(isolated_env):
    _, sessions, manager = isolated_env
    app = QApplication.instance() or QApplication([])
    http = FakeHTTP(FakeResponse(firebase_response()))
    auth = FirebaseAuthService(http_client=http, session_store=sessions)

    prompted = []

    def dialog_factory(auth_service=None, parent=None):
        dlg = LoginDialog(auth_service=auth_service, parent=parent)
        prompted.append(dlg)
        dlg.login_email.setText("pharmacist@medistock.test")
        dlg.login_password.setText("secret123")
        QTimer.singleShot(20, dlg.submit_login)
        return dlg

    window = MainWindow(
        mode_manager=manager,
        auth_service=auth,
        session_manager=sessions,
        login_dialog_factory=dialog_factory,
    )
    window.sidebar.mode_toggle_button.click()

    assert len(prompted) == 1
    assert window.current_mode() == MODE_ONLINE
    assert window.is_online_mode()
    assert window.sidebar.mode_toggle_button.mode() == MODE_ONLINE
    assert window.sidebar.mode_toggle_button.text() == "ONLINE MODE"
    assert "pharmacist@medistock.test" in window.sidebar.mode_account_label.text()
    window.close()
    app.processEvents()


def test_google_login_activates_online_mode(isolated_env, monkeypatch):
    import firebase.auth_service as auth_module

    _, sessions, manager = isolated_env
    app = QApplication.instance() or QApplication([])
    http = FakeHTTP(FakeResponse(firebase_response(email="google.user@medistock.test")))
    auth = FirebaseAuthService(http_client=http, session_store=sessions)

    monkeypatch.setattr(
        auth_module,
        "get_google_oauth_credentials",
        lambda: {"client_id": "id", "client_secret": "secret"},
    )

    class FakeCreds:
        id_token = "google-id-token"

    class FakeFlow:
        def run_local_server(self, **_kwargs):
            return FakeCreds()

    monkeypatch.setattr(
        auth,
        "sign_in_with_google",
        lambda: sessions.set_session(firebase_response(email="google.user@medistock.test"), "google.com"),
    )

    def dialog_factory(auth_service=None, parent=None):
        dlg = LoginDialog(auth_service=auth_service, parent=parent)
        QTimer.singleShot(20, dlg.submit_google_login)
        return dlg

    window = MainWindow(
        mode_manager=manager,
        auth_service=auth,
        session_manager=sessions,
        login_dialog_factory=dialog_factory,
    )
    window.sidebar.mode_toggle_button.click()

    assert window.current_mode() == MODE_ONLINE
    assert sessions.get_session().provider == "google.com"
    assert window.sidebar.mode_toggle_button.mode() == MODE_ONLINE
    window.close()
    app.processEvents()


def test_offline_toggle_switches_immediately_and_reuses_valid_session_on_return(isolated_env):
    _, sessions, manager = isolated_env
    app = QApplication.instance() or QApplication([])
    sessions.set_session(firebase_response(), "password")
    auth = FirebaseAuthService(http_client=FakeHTTP(), session_store=sessions)

    login_calls = []
    window = MainWindow(
        mode_manager=manager,
        auth_service=auth,
        session_manager=sessions,
        login_dialog_factory=lambda **kw: login_calls.append(kw),
    )

    # First switch to Online reuses existing valid session without opening LoginDialog
    window.sidebar.mode_toggle_button.click()
    assert window.current_mode() == MODE_ONLINE
    assert not login_calls

    # Switch back to Offline immediately without logging out
    window.sidebar.mode_toggle_button.click()
    assert window.current_mode() == MODE_OFFLINE
    assert sessions.is_authenticated()
    assert window.sidebar.mode_toggle_button.mode() == MODE_OFFLINE

    # Switch to Online again -> still reuses valid session with zero prompts
    window.sidebar.mode_toggle_button.click()
    assert window.current_mode() == MODE_ONLINE
    assert not login_calls
    window.close()
    app.processEvents()


def test_expired_session_attempts_refresh_and_activates_online(isolated_env):
    _, sessions, manager = isolated_env
    app = QApplication.instance() or QApplication([])
    sessions.set_session(firebase_response(expiresIn="0"), "password")
    http = FakeHTTP(
        FakeResponse({
            "user_id": "uid-101",
            "id_token": "refreshed-id-tok",
            "refresh_token": "rotated-ref-tok",
            "expires_in": "3600",
        })
    )
    auth = FirebaseAuthService(http_client=http, session_store=sessions)

    window = MainWindow(
        mode_manager=manager,
        auth_service=auth,
        session_manager=sessions,
    )
    window.sidebar.mode_toggle_button.click()

    assert _wait_until(app, lambda: window.current_mode() == MODE_ONLINE)
    assert sessions.get_session().id_token == "refreshed-id-tok"
    assert window.sidebar.mode_toggle_button.mode() == MODE_ONLINE
    window.close()
    app.processEvents()


def test_failed_refresh_or_no_internet_stays_offline_and_preserves_sqlite(isolated_env, monkeypatch):
    _, sessions, manager = isolated_env
    app = QApplication.instance() or QApplication([])

    # Seed SQLite inventory before mode switches
    med_id = MedicineService().add_medicine("Cetirizine 10mg", "Tablet", "Cipla", minimum_stock=5)
    BatchRepository().add_batch(
        med_id,
        "CTZ-01",
        (date.today() + timedelta(days=200)).isoformat(),
        1.5,
        3.0,
        50,
    )

    # Expired session + network failure on refresh
    sessions.set_session(firebase_response(expiresIn="0"), "password")
    http = FakeHTTP(requests.ConnectionError("offline"))
    auth = FirebaseAuthService(http_client=http, session_store=sessions)

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))

    login_opened = []

    class CancelledLogin(QDialog):
        def __init__(self, auth_service=None, parent=None):
            super().__init__(parent)
            login_opened.append(True)

        def exec_(self):
            return QDialog.Rejected

    window = MainWindow(
        mode_manager=manager,
        auth_service=auth,
        session_manager=sessions,
        login_dialog_factory=CancelledLogin,
    )
    window.show()
    window.sidebar.mode_toggle_button.click()

    assert _wait_until(app, lambda: not window._mode_switch_busy)
    assert window.current_mode() == MODE_OFFLINE
    assert not sessions.is_authenticated()
    assert window.sidebar.mode_toggle_button.mode() == MODE_OFFLINE
    assert warnings

    # Next Online Mode click should request authentication again since refresh failed
    window.sidebar.mode_toggle_button.click()
    assert login_opened == [True]
    assert window.current_mode() == MODE_OFFLINE

    # Offline SQLite inventory data must remain completely unchanged and usable
    rows = InventoryService().get_all_inventory()
    assert len(rows) == 1
    assert rows[0]["medicine_id"] == med_id
    assert rows[0]["available_stock"] == 50

    window.close()
    app.processEvents()


def test_login_dialog_registration_and_error_display(isolated_env):
    _, sessions, _ = isolated_env
    app = QApplication.instance() or QApplication([])
    http = FakeHTTP(
        FakeResponse({"error": {"message": "INVALID_PASSWORD"}}, 400),
        FakeResponse(firebase_response(email="newuser@medistock.test")),
    )
    auth = FirebaseAuthService(http_client=http, session_store=sessions)

    dlg = LoginDialog(auth_service=auth)
    dlg.login_email.setText("newuser@medistock.test")
    dlg.login_password.setText("wrongpass")
    dlg.submit_login()

    assert _wait_until(app, lambda: not dlg._busy)
    assert dlg.error_label.isVisibleTo(dlg)
    assert "incorrect" in dlg.error_label.text().lower()

    dlg._set_auth_tab("register")
    dlg.register_email.setText("newuser@medistock.test")
    dlg.register_password.setText("strongpass1")
    dlg.register_confirm.setText("strongpass1")
    dlg.submit_register()

    assert _wait_until(app, lambda: dlg.result() == QDialog.Accepted)
    assert sessions.is_authenticated()
    assert sessions.get_session().email == "newuser@medistock.test"


def test_switch_account_without_relogin_and_logout_returns_offline(isolated_env):
    from config.constants import APP_ICON_PATH
    from ui.login import AccountSwitcherDialog

    assert APP_ICON_PATH.name == "medistock_logo.png"
    assert APP_ICON_PATH.exists()

    _, sessions, manager = isolated_env
    app = QApplication.instance() or QApplication([])
    sessions.set_session(firebase_response(localId="uid-a", email="alpha@medistock.test"), "password")
    sessions.set_session(firebase_response(localId="uid-b", email="beta@medistock.test"), "google.com")
    auth = FirebaseAuthService(http_client=FakeHTTP(), session_store=sessions)

    class SwitchToAlpha(QDialog):
        def __init__(self, accounts, current_session=None, parent=None):
            super().__init__(parent)
            assert len(accounts) == 2
            self.selected_action = ("switch", "uid-a")

        def exec_(self):
            return QDialog.Accepted

    window = MainWindow(
        mode_manager=manager,
        auth_service=auth,
        session_manager=sessions,
        account_switcher_factory=SwitchToAlpha,
    )
    window.show()
    app.processEvents()

    # Switch to Online -> currently uid-b
    window.sidebar.mode_toggle_button.click()
    assert window.current_mode() == MODE_ONLINE
    assert sessions.get_session().email == "beta@medistock.test"
    assert window.sidebar.switch_account_button.isVisible()
    assert window.sidebar.logout_button.isVisible()

    # Switch account to alpha@medistock.test WITHOUT re-entering credentials
    window.sidebar.switch_account_button.click()
    assert window.current_mode() == MODE_ONLINE
    assert sessions.get_session().email == "alpha@medistock.test"
    assert "alpha@medistock.test" in window.sidebar.mode_account_label.text()

    # Verify AccountSwitcherDialog itself renders cached accounts properly
    real_switcher = AccountSwitcherDialog(sessions.get_saved_accounts(), sessions.get_session())
    assert real_switcher.current_uid == "uid-a"

    # Logout current account -> clears active session, forgets uid-a, returns to Offline Mode
    window.sidebar.logout_button.click()
    assert window.current_mode() == MODE_OFFLINE
    assert not sessions.is_authenticated()
    assert [a.uid for a in sessions.get_saved_accounts()] == ["uid-b"]
    assert not window.sidebar.logout_button.isVisible()
    assert window.sidebar.switch_account_button.isVisible()

    window.close()
    app.processEvents()
