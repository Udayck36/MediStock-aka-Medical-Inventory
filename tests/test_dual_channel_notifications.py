import time
from datetime import date, timedelta

import pytest
from PyQt5.QtWidgets import QApplication

import config.settings as settings_mod
import database.sqlite_manager as sqlite_manager
from config.constants import GUEST_UID
from database.repositories.batch_repository import BatchRepository
from database.schema import initialize_schema
from firebase.credential_store import CredentialStore, InMemoryCredentialBackend
from firebase.session_manager import AuthSession, SessionManager
from services.desktop_notification_service import DesktopNotificationService
from services.email_notification_service import EmailNotificationService, EmailProvider
from services.medicine_service import MedicineService
from ui.pages.feature_panels import NotificationsPanel


class FakeEmailProvider(EmailProvider):
    def __init__(self, fail=False):
        self.fail = fail
        self.sent = []

    def get_from_email(self):
        return "onboarding@resend.dev"

    def send(self, from_email, to_email, subject, html_body, text_body, idempotency_key=None):
        if self.fail:
            raise RuntimeError("Simulated Resend API failure")
        self.sent.append({
            "to": to_email,
            "subject": subject,
            "text": text_body,
            "html": html_body,
        })
        return {"id": f"re_{len(self.sent)}"}


def _session(uid="uid_dual", email="dual@pharmacy.test"):
    return AuthSession(
        uid=uid,
        email=email,
        id_token="tok_id",
        refresh_token="tok_ref",
        expires_at=time.time() + 3600,
        provider="google",
    )


@pytest.fixture
def dual_env(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite_manager, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")

    def open_ws(rel_path, uid):
        conn = sqlite_manager.open_workspace_database(tmp_path / rel_path, workspace_uid=uid)
        initialize_schema(conn, workspace_uid=uid)
        conn.commit()
        return conn

    open_ws("accounts/uid_dual/account.db", "uid_dual")
    sessions = SessionManager()
    sessions.set_restored_session(_session("uid_dual", "dual@pharmacy.test"))
    creds = CredentialStore(backend=InMemoryCredentialBackend())
    yield {"tmp_path": tmp_path, "open_ws": open_ws, "sessions": sessions, "creds": creds}
    sqlite_manager.close_database_connection()


def _seed_all_five_alerts():
    meds = MedicineService()
    batches = BatchRepository()
    today = date.today()
    future = (today + timedelta(days=120)).isoformat()

    m_low = meds.add_medicine("Dolo 650", minimum_stock=10)
    batches.add_batch(m_low, "D-LOW", future, 2.0, 5.0, 8)
    m_crit = meds.add_medicine("Amox 250", minimum_stock=10)
    batches.add_batch(m_crit, "A-CRIT", future, 2.0, 5.0, 3)
    m_oos = meds.add_medicine("Ibu 400", minimum_stock=10)
    batches.add_batch(m_oos, "I-OOS", future, 2.0, 5.0, 0)
    m_exp = meds.add_medicine("Azithro", minimum_stock=2)
    batches.add_batch(m_exp, "AZ-OLD", (today - timedelta(days=3)).isoformat(), 2.0, 5.0, 5)
    batches.add_batch(m_exp, "AZ-NEAR", (today + timedelta(days=7)).isoformat(), 2.0, 5.0, 12)


def test_both_desktop_and_email_triggered_independently_with_full_metadata(dual_env):
    _seed_all_five_alerts()
    desktop_sent = []
    email_provider = FakeEmailProvider()
    cfg = {
        "notifications_enabled": True,
        "desktop_notifications_enabled": True,
        "email_notifications_enabled": True,
        "expiry_warning_days": 30,
    }

    d_svc = DesktopNotificationService(
        settings_loader=lambda: dict(cfg),
        desktop_backend=lambda t, m, a, s: desktop_sent.append((t, m, a, s)) or True,
    )
    e_svc = EmailNotificationService(
        provider=email_provider,
        session_manager=dual_env["sessions"],
        settings_loader=lambda: dict(cfg),
    )

    d_res = d_svc.check_and_notify()
    e_res = e_svc.check_and_notify(async_send=False)

    assert d_res["notified"] == 5
    assert e_res["status"] == "sent"
    assert e_res["alert_count"] == 5

    # Verify stock alerts now include medicine_name and quantity metadata too
    d_active = d_svc.get_active_conditions()
    low_entry = next(v for k, v in d_active.items() if k.startswith("low_stock:"))
    assert low_entry["medicine_name"] == "Dolo 650"
    assert low_entry["quantity"] == 8

    # Both expiry batches present in both channels
    desktop_text = "\n".join(x[1] for x in desktop_sent)
    assert "AZ-OLD" in desktop_text and "AZ-NEAR" in desktop_text
    assert "AZ-OLD" in email_provider.sent[0]["text"]
    assert "AZ-NEAR" in email_provider.sent[0]["text"]


def test_email_failure_does_not_prevent_desktop_and_dedup_is_independent(dual_env):
    med = MedicineService().add_medicine("Dolo 650", minimum_stock=10)
    BatchRepository().add_batch(
        med, "B-1", (date.today() + timedelta(days=5)).isoformat(), 2.0, 5.0, 8
    )

    desktop_sent = []
    email_provider = FakeEmailProvider(fail=True)
    d_svc = DesktopNotificationService(
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
        desktop_backend=lambda t, m, a, s: desktop_sent.append((t, m)) or True,
    )
    e_svc = EmailNotificationService(
        provider=email_provider,
        session_manager=dual_env["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )

    e_res1 = e_svc.check_and_notify(async_send=False)
    assert e_res1["status"] == "failed"

    d_res1 = d_svc.check_and_notify()
    assert d_res1["notified"] == 2  # low_stock + near_expiry

    # Retry email when provider recovers -> email sends while desktop stays suppressed!
    email_provider.fail = False
    e_res2 = e_svc.check_and_notify(async_send=False)
    assert e_res2["status"] == "sent"
    d_res2 = d_svc.check_and_notify()
    assert d_res2["notified"] == 0
    assert d_res2["suppressed"] == 2


def test_desktop_failure_does_not_prevent_email(dual_env):
    med = MedicineService().add_medicine("Metformin", minimum_stock=10)
    BatchRepository().add_batch(
        med, "M-1", (date.today() + timedelta(days=120)).isoformat(), 2.0, 5.0, 4
    )

    def broken_desktop(t, m, a, s):
        raise RuntimeError("Windows tray unavailable")

    email_provider = FakeEmailProvider()
    d_svc = DesktopNotificationService(
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
        desktop_backend=broken_desktop,
    )
    e_svc = EmailNotificationService(
        provider=email_provider,
        session_manager=dual_env["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )

    d_res = d_svc.check_and_notify()
    assert d_res["failed"] == 1
    e_res = e_svc.check_and_notify(async_send=False)
    assert e_res["status"] == "sent"
    assert len(email_provider.sent) == 1


def test_independent_enable_disable_toggles(dual_env):
    med = MedicineService().add_medicine("Aspirin", minimum_stock=10)
    BatchRepository().add_batch(
        med, "ASP-1", (date.today() + timedelta(days=120)).isoformat(), 2.0, 5.0, 6
    )

    desktop_sent = []
    email_provider = FakeEmailProvider()

    d_svc = DesktopNotificationService(
        settings_loader=lambda: {
            "notifications_enabled": True,
            "desktop_notifications_enabled": True,
            "email_notifications_enabled": False,
        },
        desktop_backend=lambda t, m, a, s: desktop_sent.append(m) or True,
    )
    e_svc = EmailNotificationService(
        provider=email_provider,
        session_manager=dual_env["sessions"],
        settings_loader=lambda: {
            "notifications_enabled": True,
            "desktop_notifications_enabled": True,
            "email_notifications_enabled": False,
        },
    )

    assert d_svc.check_and_notify()["notified"] == 1
    assert e_svc.check_and_notify(async_send=False)["reason"] == "disabled"
    assert len(desktop_sent) == 1
    assert len(email_provider.sent) == 0

    # Reverse: desktop disabled, email enabled
    d_svc._settings_loader = lambda: {
        "notifications_enabled": True,
        "desktop_notifications_enabled": False,
        "email_notifications_enabled": True,
    }
    e_svc._settings_loader = d_svc._settings_loader
    d_svc.clear_history()

    assert d_svc.check_and_notify()["enabled"] is False
    assert e_svc.check_and_notify(async_send=False)["status"] == "sent"
    assert len(desktop_sent) == 1
    assert len(email_provider.sent) == 1


def test_guest_receives_desktop_only_without_email(dual_env):
    dual_env["open_ws"]("guest/guest.db", GUEST_UID)
    med = MedicineService().add_medicine("GuestMed", minimum_stock=10)
    BatchRepository().add_batch(
        med, "G-1", (date.today() + timedelta(days=5)).isoformat(), 1.0, 3.0, 4
    )

    desktop_sent = []
    email_provider = FakeEmailProvider()
    d_svc = DesktopNotificationService(
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
        desktop_backend=lambda t, m, a, s: desktop_sent.append(m) or True,
    )
    e_svc = EmailNotificationService(
        provider=email_provider,
        session_manager=dual_env["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )

    assert d_svc.check_and_notify()["notified"] == 2
    assert e_svc.check_and_notify(async_send=False)["reason"] == "guest_mode"
    assert len(email_provider.sent) == 0


def test_windows_tray_queue_staggers_multiple_notifications(dual_env):
    app = QApplication.instance() or QApplication([])
    shown = []

    class FakeTray:
        def showMessage(self, title, message, icon, duration):
            shown.append((title, message, duration))

    d_svc = DesktopNotificationService(tray_stagger_ms=100)
    d_svc._tray_icon = FakeTray()
    d_svc._tray_just_shown = False

    # Enqueue two back-to-back alerts (e.g., Expiry Warning + Low Stock)
    d_svc._enqueue_tray_message("Expiry Warning", "Dolo batch 1 expires today", 2)
    d_svc._enqueue_tray_message("Low Stock", "Dolo has 8 left", 2)

    # First displays immediately; second waits in queue so Windows doesn't overwrite it!
    assert len(shown) == 1
    assert shown[0][0] == "Expiry Warning"
    assert shown[0][2] >= 5000
    assert len(d_svc._tray_queue) == 1

    # Flush queued item
    d_svc._flush_next_tray_message()
    assert len(shown) == 2
    assert shown[1][0] == "Low Stock"
    assert app is not None


def test_settings_panel_persists_independent_channel_toggles(dual_env):
    app = QApplication.instance() or QApplication([])
    assert app is not None
    email_svc = EmailNotificationService(
        provider=FakeEmailProvider(),
        credential_store=dual_env["creds"],
        session_manager=dual_env["sessions"],
    )
    panel = NotificationsPanel(email_service=email_svc)
    panel.desktop_enabled_toggle.setChecked(True)
    panel.email_enabled_toggle.setChecked(False)
    panel.save_channels()

    saved = settings_mod.load_settings()
    assert saved["desktop_notifications_enabled"] is True
    assert saved["email_notifications_enabled"] is False
