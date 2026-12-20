import json
import smtplib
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
from services.email_notification_service import (
    PROVIDER_GMAIL_SMTP,
    PROVIDER_RESEND,
    EmailNotificationService,
    GmailSMTPEmailProvider,
    ResendEmailProvider,
)
from services.medicine_service import MedicineService
from services.sales_service import SalesService
from ui.pages.feature_panels import NotificationsPanel


class FakeSMTPClient:
    """Thread-safe mock SMTP client capturing STARTTLS, login, and EmailMessage."""

    def __init__(self, host, port, timeout=15, behavior=None, record=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.behavior = behavior or {}
        self.record = record if record is not None else []
        self.tls_called = False
        self.tls_context = None
        self.logged_in = None

    def __enter__(self):
        if self.behavior.get("connect_error"):
            raise self.behavior["connect_error"]
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context=None):
        self.tls_called = True
        self.tls_context = context

    def login(self, user, password):
        if self.behavior.get("auth_error"):
            raise self.behavior["auth_error"]
        self.logged_in = (user, password)

    def send_message(self, msg):
        if self.behavior.get("delay_s"):
            time.sleep(self.behavior["delay_s"])
        if self.behavior.get("send_error"):
            raise self.behavior["send_error"]
        self.record.append({
            "host": self.host,
            "port": self.port,
            "tls": self.tls_called,
            "tls_context": self.tls_context is not None,
            "login_user": self.logged_in[0] if self.logged_in else None,
            "from": msg["From"],
            "to": msg["To"],
            "subject": msg["Subject"],
            "body": msg.get_body(preferencelist=("plain",)).get_content() if msg.is_multipart() else msg.get_content(),
            "html": msg.get_body(preferencelist=("html",)).get_content() if msg.is_multipart() else "",
        })


class FakeResendModule:
    def __init__(self, record=None):
        self.api_key = None
        self.record = record if record is not None else []

        outer = self

        class _Emails:
            @staticmethod
            def send(params, options=None):
                outer.record.append({"params": params, "options": options})
                return {"id": f"re_test_{len(outer.record)}"}

        self.Emails = _Emails


def _session(uid="uid_u1", email="user1@pharmacy.test"):
    return AuthSession(
        uid=uid,
        email=email,
        id_token="tok_id",
        refresh_token="tok_ref",
        expires_at=time.time() + 3600,
        provider="google",
    )


@pytest.fixture
def provider_env(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite_manager, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")

    def open_ws(rel_path, uid):
        conn = sqlite_manager.open_workspace_database(tmp_path / rel_path, workspace_uid=uid)
        initialize_schema(conn, workspace_uid=uid)
        conn.commit()
        return conn

    open_ws("accounts/uid_u1/account.db", "uid_u1")
    sessions = SessionManager()
    sessions.set_restored_session(_session("uid_u1", "user1@pharmacy.test"))
    creds = CredentialStore(backend=InMemoryCredentialBackend())
    yield {
        "tmp_path": tmp_path,
        "open_ws": open_ws,
        "sessions": sessions,
        "creds": creds,
    }
    sqlite_manager.close_database_connection()


def test_credential_store_secures_gmail_app_password_and_blocks_guest(provider_env):
    creds = provider_env["creds"]

    # Google displays 16-char app passwords with spaces — stripped on save
    creds.save_smtp_password("uid_u1", "sender@gmail.com", "abcd efgh ijkl mnop")
    assert creds.has_smtp_password("uid_u1") is True
    assert creds.load_smtp_password("uid_u1") == "abcdefghijklmnop"
    assert creds.has_smtp_password("uid_u2") is False

    # Guest mode strictly refused
    with pytest.raises(ValueError, match="Guest Mode"):
        creds.save_smtp_password(GUEST_UID, "g@gmail.com", "abcdefghijklmnop")
    assert creds.load_smtp_password(GUEST_UID) == ""

    creds.delete_smtp_password("uid_u1")
    assert creds.has_smtp_password("uid_u1") is False


def test_settings_json_never_persists_smtp_password(provider_env):
    cfg = settings_mod.get_default_settings()
    cfg["smtp_password"] = "SUPER_SECRET_APP_PW"
    cfg["email_provider"] = PROVIDER_GMAIL_SMTP
    assert settings_mod.save_settings(cfg) is True

    raw_text = (provider_env["tmp_path"] / "settings.json").read_text(encoding="utf-8")
    assert "SUPER_SECRET_APP_PW" not in raw_text
    assert "smtp_password" not in json.loads(raw_text)


def test_gmail_smtp_provider_starttls_multipart_and_error_redaction():
    sent = []
    secret_pw = "zxwvutsrqponmlkj"

    provider = GmailSMTPEmailProvider(
        host="smtp.gmail.com",
        port=587,
        username="pharmacy@gmail.com",
        password_provider=lambda: secret_pw,
        smtp_factory=lambda h, p, timeout=15: FakeSMTPClient(h, p, timeout, record=sent),
    )
    res = provider.send(
        from_email="pharmacy@gmail.com",
        to_email="owner@pharmacy.test",
        subject="Alert",
        html_body="<b>Expiring soon</b>",
        text_body="Expiring soon",
    )
    assert res["id"].startswith("smtp:")
    assert len(sent) == 1
    assert sent[0]["host"] == "smtp.gmail.com"
    assert sent[0]["port"] == 587
    assert sent[0]["tls"] is True
    assert sent[0]["tls_context"] is True
    assert sent[0]["login_user"] == "pharmacy@gmail.com"
    assert "Expiring soon" in sent[0]["body"]
    assert "<b>Expiring soon</b>" in sent[0]["html"]

    # Auth failure produces helpful App Password error without leaking password
    bad_auth = GmailSMTPEmailProvider(
        host="smtp.gmail.com",
        port=587,
        username="pharmacy@gmail.com",
        password_provider=lambda: secret_pw,
        smtp_factory=lambda h, p, timeout=15: FakeSMTPClient(
            h, p, timeout, behavior={"auth_error": smtplib.SMTPAuthenticationError(535, b"Bad creds " + secret_pw.encode())}
        ),
    )
    with pytest.raises(RuntimeError, match="Google App Password") as exc_info:
        bad_auth.send("pharmacy@gmail.com", "owner@pharmacy.test", "S", "<p>H</p>", "T")
    assert secret_pw not in str(exc_info.value)

    # Connection error handled cleanly without leaking password
    bad_conn = GmailSMTPEmailProvider(
        host="smtp.gmail.com",
        port=587,
        username="pharmacy@gmail.com",
        password_provider=lambda: secret_pw,
        smtp_factory=lambda h, p, timeout=15: FakeSMTPClient(
            h, p, timeout, behavior={"connect_error": TimeoutError(f"timed out {secret_pw}")}
        ),
    )
    with pytest.raises(RuntimeError, match="Unable to connect to Gmail SMTP") as conn_exc:
        bad_conn.send("pharmacy@gmail.com", "owner@pharmacy.test", "S", "<p>H</p>", "T")
    assert secret_pw not in str(conn_exc.value)


def test_gmail_smtp_all_alert_types_dedup_and_async_isolation(provider_env):
    smtp_sent = []
    meds = MedicineService()
    batches = BatchRepository()
    today = date.today()
    future = (today + timedelta(days=120)).isoformat()

    m_low = meds.add_medicine("LowMed", minimum_stock=10)
    batches.add_batch(m_low, "L1", future, 2.0, 5.0, 8)
    m_crit = meds.add_medicine("CritMed", minimum_stock=10)
    batches.add_batch(m_crit, "C1", future, 2.0, 5.0, 3)
    m_oos = meds.add_medicine("OutMed", minimum_stock=10)
    batches.add_batch(m_oos, "O1", future, 2.0, 5.0, 0)
    m_exp = meds.add_medicine("MultiMed", minimum_stock=2)
    b_old = batches.add_batch(m_exp, "M-EXP", (today - timedelta(days=2)).isoformat(), 2.0, 5.0, 4)
    batches.add_batch(m_exp, "M-NEAR", (today + timedelta(days=10)).isoformat(), 2.0, 5.0, 9)

    svc = EmailNotificationService(
        smtp_factory=lambda h, p, timeout=15: FakeSMTPClient(h, p, timeout, record=smtp_sent),
        credential_store=provider_env["creds"],
        session_manager=provider_env["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    svc.save_email_config(
        workspace_uid="uid_u1",
        email_provider=PROVIDER_GMAIL_SMTP,
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_user="sender@gmail.com",
        smtp_app_password="abcd efgh ijkl mnop",
    )

    # Confirm email_config.json contains NO plaintext password
    cfg_path = provider_env["tmp_path"] / "accounts" / "uid_u1" / "email_config.json"
    cfg_text = cfg_path.read_text(encoding="utf-8")
    assert "abcdefghijklmnop" not in cfg_text
    assert "smtp_password" not in json.loads(cfg_text)

    # Send inventory alerts synchronously
    res = svc.check_and_notify(async_send=False)
    assert res["status"] == "sent"
    assert res["provider"] == PROVIDER_GMAIL_SMTP
    assert len(smtp_sent) == 1
    for token in ("LowMed", "CritMed", "OutMed", "MultiMed", "M-EXP", "M-NEAR", "10 days"):
        assert token in smtp_sent[0]["body"]
        assert token in smtp_sent[0]["html"]

    # Duplicate prevented even on fresh service instance (simulated restart)
    svc_restart = EmailNotificationService(
        smtp_factory=lambda h, p, timeout=15: FakeSMTPClient(h, p, timeout, record=smtp_sent),
        credential_store=provider_env["creds"],
        session_manager=provider_env["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    r2 = svc_restart.check_and_notify(async_send=False)
    assert r2["alert_count"] == 0
    assert r2["suppressed"] == 5
    assert len(smtp_sent) == 1

    # Sales still work seamlessly
    b_healthy = batches.add_batch(m_exp, "M-OK", future, 2.0, 5.0, 10)
    sale = SalesService().create_sale([{"batch_id": b_healthy, "quantity": 2}], payment_type="cash")
    assert sale["total_amount"] == 10.0


def test_switching_providers_preserves_both_configs_and_user_isolation(provider_env):
    resend_sent = []
    smtp_sent = []
    fake_resend = FakeResendModule(record=resend_sent)
    resend_provider = ResendEmailProvider(
        config_loader=lambda: {"api_key": "re_test_key_123456", "from_email": "onboarding@resend.dev"},
        resend_module=fake_resend,
    )

    svc = EmailNotificationService(
        resend_provider=resend_provider,
        smtp_factory=lambda h, p, timeout=15: FakeSMTPClient(h, p, timeout, record=smtp_sent),
        credential_store=provider_env["creds"],
        session_manager=provider_env["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )

    # Configure Gmail SMTP on User 1 & test it
    svc.save_email_config(
        workspace_uid="uid_u1",
        email_provider=PROVIDER_GMAIL_SMTP,
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_user="u1@gmail.com",
        smtp_app_password="pw11 2233 4455 6677",
    )
    t_gmail = svc.send_test_email(workspace_uid="uid_u1", async_send=False)
    assert t_gmail["status"] == "sent"
    assert t_gmail["is_test"] is True
    assert t_gmail["provider"] == PROVIDER_GMAIL_SMTP
    assert len(smtp_sent) == 1
    assert svc.get_active_conditions("uid_u1") == {}  # Test email never touches alert dedup state!

    # Switch User 1 to Resend — Gmail credentials remain preserved!
    svc.save_email_config(workspace_uid="uid_u1", email_provider=PROVIDER_RESEND)
    assert provider_env["creds"].has_smtp_password("uid_u1") is True
    t_resend = svc.send_test_email(workspace_uid="uid_u1", async_send=False)
    assert t_resend["status"] == "sent"
    assert t_resend["provider"] == PROVIDER_RESEND
    assert len(resend_sent) == 1

    # Switch to User 2 — User 1's Gmail config must NOT leak to User 2
    provider_env["open_ws"]("accounts/uid_u2/account.db", "uid_u2")
    provider_env["sessions"].set_restored_session(_session("uid_u2", "user2@pharmacy.test"))
    cfg_u2 = svc.get_email_config("uid_u2")
    assert cfg_u2["email_provider"] == PROVIDER_RESEND
    assert cfg_u2["smtp_user"] == ""
    assert cfg_u2["has_smtp_password"] is False

    # Guest mode blocked from test email too
    provider_env["open_ws"]("guest/guest.db", GUEST_UID)
    t_guest = svc.send_test_email(workspace_uid=GUEST_UID, async_send=False)
    assert t_guest["skipped"] is True
    assert t_guest["reason"] == "guest_mode"


def test_async_smtp_failure_never_freezes_ui_or_breaks_desktop_notifications(provider_env):
    med = MedicineService().add_medicine("SlowMed", minimum_stock=10)
    BatchRepository().add_batch(
        med, "SL-1", (date.today() + timedelta(days=5)).isoformat(), 2.0, 5.0, 4
    )

    desktop_sent = []
    d_svc = DesktopNotificationService(
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
        desktop_backend=lambda t, m, a, s: desktop_sent.append(m) or True,
    )
    assert d_svc.check_and_notify()["notified"] == 2

    svc = EmailNotificationService(
        smtp_factory=lambda h, p, timeout=15: FakeSMTPClient(
            h, p, timeout, behavior={"delay_s": 0.25, "connect_error": ConnectionError("SMTP down")}
        ),
        credential_store=provider_env["creds"],
        session_manager=provider_env["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    svc.save_email_config(
        workspace_uid="uid_u1",
        email_provider=PROVIDER_GMAIL_SMTP,
        smtp_user="sender@gmail.com",
        smtp_app_password="abcd efgh ijkl mnop",
    )

    t0 = time.monotonic()
    r = svc.check_and_notify(async_send=True)
    assert r["queued_async"] is True
    assert (time.monotonic() - t0) < 0.15
    svc.wait_for_pending(timeout=3.0)
    hist = svc.get_history("uid_u1")
    assert hist[0]["status"] == "failed"
    assert "Unable to connect" in hist[0]["error"]
    assert "abcdefghijklmnop" not in hist[0]["error"]


def test_settings_notifications_panel_dynamic_provider_ui_and_sms_preserved(provider_env):
    app = QApplication.instance() or QApplication([])
    assert app is not None

    fake_resend = FakeResendModule()
    resend_provider = ResendEmailProvider(
        config_loader=lambda: {"api_key": "re_hidden_secret_99999", "from_email": "onboarding@resend.dev"},
        resend_module=fake_resend,
    )
    email_svc = EmailNotificationService(
        resend_provider=resend_provider,
        smtp_factory=lambda h, p, timeout=15: FakeSMTPClient(h, p, timeout),
        credential_store=provider_env["creds"],
        session_manager=provider_env["sessions"],
    )
    panel = NotificationsPanel(email_service=email_svc)

    # Default: Resend selected -> only Resend container visible, API key NEVER exposed
    assert not panel.resend_container.isHidden()
    assert panel.gmail_container.isHidden()
    assert panel.resend_status_value.text() == "Configured"
    assert panel.resend_from_value.text() == "onboarding@resend.dev"
    assert "re_hidden_secret" not in panel.resend_status_value.text()
    assert "re_hidden_secret" not in panel.resend_from_value.text()

    # SMS fields remain present & usable
    panel.sms_to.setText("+919999999999")
    panel.sms_webhook.setText("https://sms.example/send")

    # Switch to Gmail SMTP -> only Gmail container visible
    gmail_idx = panel.email_provider_combo.findData(PROVIDER_GMAIL_SMTP)
    panel.email_provider_combo.setCurrentIndex(gmail_idx)
    assert panel.resend_container.isHidden()
    assert not panel.gmail_container.isHidden()
    assert panel.smtp_host.text() == "smtp.gmail.com"
    assert panel.smtp_port.value() == 587
    assert panel.smtp_pass.echoMode() == panel.smtp_pass.Password

    # Save Gmail config -> password stored securely and input box cleared
    panel.smtp_user.setText("shop@gmail.com")
    panel.smtp_pass.setText("abcd efgh ijkl mnop")
    panel.save_channels()
    assert panel.smtp_pass.text() == ""
    assert provider_env["creds"].load_smtp_password("uid_u1") == "abcdefghijklmnop"
    saved_settings = settings_mod.load_settings()
    assert saved_settings["sms_to"] == "+919999999999"
    assert "smtp_password" not in saved_settings

    # In Guest Mode -> provider selector & test buttons disabled
    provider_env["open_ws"]("guest/guest.db", GUEST_UID)
    panel.refresh()
    assert not panel.email_provider_combo.isEnabled()
    assert not panel.resend_test_btn.isEnabled()
    assert not panel.gmail_test_btn.isEnabled()
    assert "Guest Mode" in panel.recipient_label.text()
