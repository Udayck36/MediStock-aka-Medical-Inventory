import threading
import time
from datetime import date, timedelta

import pytest
import requests

import database.sqlite_manager as sqlite_manager
from config.constants import GUEST_UID
from database.repositories.batch_repository import BatchRepository
from database.schema import initialize_schema
from firebase.session_manager import AuthSession, SessionManager
from services.desktop_notification_service import DesktopNotificationService
from services.email_notification_service import (
    EmailNotificationService,
    EmailProvider,
    ResendEmailProvider,
    sanitize_error_message,
)
from services.medicine_service import MedicineService
from services.sales_service import SalesService


class FakeEmailProvider(EmailProvider):
    def __init__(self, fail_with=None, delay_s=0.0):
        self.sent = []
        self.fail_with = fail_with
        self.delay_s = delay_s
        self.calls = 0
        self._lock = threading.Lock()

    def get_from_email(self):
        return "onboarding@resend.dev"

    def send(self, from_email, to_email, subject, html_body, text_body, idempotency_key=None):
        with self._lock:
            self.calls += 1
            call_num = self.calls
        if self.delay_s > 0:
            time.sleep(self.delay_s)
        if self.fail_with is not None:
            raise self.fail_with
        entry = {
            "from": from_email,
            "to": to_email,
            "subject": subject,
            "html": html_body,
            "text": text_body,
            "idempotency_key": idempotency_key,
        }
        with self._lock:
            self.sent.append(entry)
        return {"id": f"email_{call_num}"}


def _session(uid="uid_auth_1", email="owner@pharmacy.test"):
    return AuthSession(
        uid=uid,
        email=email,
        id_token="tok_id",
        refresh_token="tok_ref",
        expires_at=time.time() + 3600,
        provider="google",
    )


@pytest.fixture
def env_ws(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite_manager, "DATA_DIR", tmp_path)

    def open_ws(rel_path, uid):
        conn = sqlite_manager.open_workspace_database(tmp_path / rel_path, workspace_uid=uid)
        initialize_schema(conn, workspace_uid=uid)
        conn.commit()
        return conn

    open_ws("accounts/uid_auth_1/account.db", "uid_auth_1")
    sessions = SessionManager()
    sessions.set_restored_session(_session("uid_auth_1", "owner@pharmacy.test"))
    yield {"tmp_path": tmp_path, "open_ws": open_ws, "sessions": sessions}
    sqlite_manager.close_database_connection()


def test_authenticated_user_receives_all_five_alert_types(env_ws):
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

    m_exp = meds.add_medicine("MultiExpMed", minimum_stock=1)
    batches.add_batch(m_exp, "EX-OLD", (today - timedelta(days=4)).isoformat(), 2.0, 5.0, 6)
    batches.add_batch(m_exp, "EX-N1", (today + timedelta(days=5)).isoformat(), 2.0, 5.0, 12)
    batches.add_batch(m_exp, "EX-N2", (today + timedelta(days=20)).isoformat(), 2.0, 5.0, 18)

    provider = FakeEmailProvider()
    svc = EmailNotificationService(
        provider=provider,
        session_manager=env_ws["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    res = svc.check_and_notify(async_send=False)

    assert res["status"] == "sent"
    assert res["recipient"] == "owner@pharmacy.test"
    assert res["alert_count"] == 6
    assert len(provider.sent) == 1

    mail = provider.sent[0]
    assert mail["from"] == "onboarding@resend.dev"
    assert mail["to"] == "owner@pharmacy.test"
    assert mail["idempotency_key"]
    for token in (
        "LowMed",
        "CritMed",
        "OutMed",
        "MultiExpMed",
        "EX-OLD",
        "EX-N1",
        "EX-N2",
        "12",
        "18",
        "5 days",
        "20 days",
        "4 days ago",
    ):
        assert token in mail["text"]
        assert token in mail["html"]


def test_guest_user_gets_desktop_only_and_never_emails(env_ws):
    env_ws["open_ws"]("guest/guest.db", GUEST_UID)
    med = MedicineService().add_medicine("GuestMed", minimum_stock=10)
    BatchRepository().add_batch(
        med, "G1", (date.today() + timedelta(days=5)).isoformat(), 1.0, 3.0, 3
    )

    desktop_sent = []
    desktop_svc = DesktopNotificationService(
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
        desktop_backend=lambda t, m, a, s: desktop_sent.append((t, m, a, s)) or True,
    )
    d_res = desktop_svc.check_and_notify()
    assert d_res["notified"] == 2

    provider = FakeEmailProvider()
    email_svc = EmailNotificationService(
        provider=provider,
        session_manager=env_ws["sessions"],  # even if a cached session exists!
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    e_res = email_svc.check_and_notify(async_send=False)
    assert e_res["skipped"] is True
    assert e_res["reason"] == "guest_mode"
    assert provider.calls == 0
    assert not (env_ws["tmp_path"] / "guest" / "email_notifications.json").exists()


def test_duplicate_prevention_across_checks_and_restart(env_ws):
    med = MedicineService().add_medicine("Paracetamol", minimum_stock=10)
    b1 = BatchRepository().add_batch(
        med, "P-1", (date.today() + timedelta(days=120)).isoformat(), 2.0, 5.0, 8
    )

    provider = FakeEmailProvider()
    svc1 = EmailNotificationService(
        provider=provider,
        session_manager=env_ws["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    assert svc1.check_and_notify(async_send=False)["status"] == "sent"
    assert provider.calls == 1

    # Recheck / refresh / navigation
    r2 = svc1.check_and_notify(async_send=False)
    assert r2["alert_count"] == 0
    assert r2["suppressed"] == 1
    assert provider.calls == 1

    # App restart (fresh instance)
    svc2 = EmailNotificationService(
        provider=provider,
        session_manager=env_ws["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    r3 = svc2.check_and_notify(async_send=False)
    assert r3["alert_count"] == 0
    assert r3["suppressed"] == 1
    assert provider.calls == 1

    # Escalation: low_stock -> critical_stock triggers a new email
    BatchRepository().update_batch(b1, quantity=3)
    r4 = svc2.check_and_notify(async_send=False)
    assert r4["status"] == "sent"
    assert provider.calls == 2
    assert "Critical" in provider.sent[-1]["subject"]

    # Restock resolves, later drop emails again
    BatchRepository().update_batch(b1, quantity=25)
    assert svc2.check_and_notify(async_send=False)["resolved"] == 1
    BatchRepository().update_batch(b1, quantity=8)
    assert svc2.check_and_notify(async_send=False)["status"] == "sent"
    assert provider.calls == 3


def test_async_delivery_non_blocking_and_prevents_concurrent_duplicates(env_ws):
    med = MedicineService().add_medicine("AsyncMed", minimum_stock=10)
    BatchRepository().add_batch(
        med, "AS-1", (date.today() + timedelta(days=120)).isoformat(), 2.0, 5.0, 7
    )

    provider = FakeEmailProvider(delay_s=0.25)
    svc = EmailNotificationService(
        provider=provider,
        session_manager=env_ws["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )

    t0 = time.monotonic()
    r1 = svc.check_and_notify(async_send=True)
    elapsed = time.monotonic() - t0
    assert r1["queued_async"] is True
    assert elapsed < 0.15  # Must return immediately without blocking UI!

    # Second concurrent call while in-flight must NOT send a duplicate
    r2 = svc.check_and_notify(async_send=True)
    assert r2["alert_count"] == 0
    assert r2["suppressed"] == 1

    svc.wait_for_pending(timeout=3.0)
    assert provider.calls == 1
    assert len(svc.get_history()) == 1
    assert svc.get_history()[0]["status"] == "sent"


def test_retry_reuses_idempotency_key_and_failure_does_not_break_inventory(env_ws):
    med = MedicineService().add_medicine("RetryMed", minimum_stock=10)
    b1 = BatchRepository().add_batch(
        med, "RT-1", (date.today() + timedelta(days=120)).isoformat(), 2.0, 5.0, 6
    )

    provider = FakeEmailProvider(fail_with=RuntimeError("Network error contacting Resend"))
    svc = EmailNotificationService(
        provider=provider,
        session_manager=env_ws["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )

    r1 = svc.check_and_notify(async_send=False)
    assert r1["status"] == "failed"
    hist1 = svc.get_history()[0]
    first_key = hist1["idempotency_key"]
    assert first_key

    # Inventory & sales operations must remain completely unaffected
    sale = SalesService().create_sale([{"batch_id": b1, "quantity": 1}], payment_type="cash")
    assert sale["total_amount"] == 5.0

    # Retry succeeds and reuses the EXACT same idempotency_key
    # (restore stock to 6 so condition set hash matches the failed attempt)
    BatchRepository().update_batch(b1, quantity=6)
    provider.fail_with = None
    r2 = svc.check_and_notify(async_send=False)
    assert r2["status"] == "sent"
    assert provider.sent[-1]["idempotency_key"] == first_key


def test_resend_provider_sdk_call_and_secret_redaction():
    captured = {}

    class FakeEmails:
        @staticmethod
        def send(params, options=None):
            captured["params"] = params
            captured["options"] = options
            return {"id": "re_msg_123"}

    class FakeResendModule:
        api_key = None
        Emails = FakeEmails

    secret = "re_test_super_secret_123456"
    provider = ResendEmailProvider(
        config_loader=lambda: {"api_key": secret, "from_email": "onboarding@resend.dev"},
        resend_module=FakeResendModule,
    )
    res = provider.send(
        from_email="onboarding@resend.dev",
        to_email="owner@pharmacy.test",
        subject="Test Alert",
        html_body="<p>Alert</p>",
        text_body="Alert",
        idempotency_key="idem-abc",
    )
    assert res == {"id": "re_msg_123"}
    assert FakeResendModule.api_key == secret
    assert captured["params"]["from"] == "onboarding@resend.dev"
    assert captured["params"]["to"] == ["owner@pharmacy.test"]
    assert captured["options"] == {"idempotency_key": "idem-abc"}

    # Secret redaction
    assert secret not in sanitize_error_message(f"Auth failed with key {secret}", secret)
    assert "re_abc123456789" not in sanitize_error_message("Bad key re_abc123456789")


def test_resend_provider_maps_invalid_key_network_and_testing_restriction():
    class InvalidApiKeyError(Exception):
        pass

    class ValidationError(Exception):
        pass

    def make_fake_mod(exc):
        class FakeEmails:
            @staticmethod
            def send(params, options=None):
                raise exc

        class FakeMod:
            api_key = None
            Emails = FakeEmails

        return FakeMod

    cfg = lambda: {"api_key": "re_dummy_key_9999", "from_email": "onboarding@resend.dev"}

    p_bad = ResendEmailProvider(config_loader=cfg, resend_module=make_fake_mod(InvalidApiKeyError("bad re_dummy_key_9999")))
    with pytest.raises(RuntimeError, match="Invalid Resend API credentials"):
        p_bad.send("onboarding@resend.dev", "a@b.com", "S", "<p>H</p>", "T")

    p_net = ResendEmailProvider(config_loader=cfg, resend_module=make_fake_mod(requests.exceptions.ConnectionError("offline")))
    with pytest.raises(RuntimeError, match="Network error"):
        p_net.send("onboarding@resend.dev", "a@b.com", "S", "<p>H</p>", "T")

    p_restrict = ResendEmailProvider(
        config_loader=cfg,
        resend_module=make_fake_mod(
            ValidationError("You can only send testing emails to your own email address")
        ),
    )
    with pytest.raises(RuntimeError, match="onboarding@resend.dev"):
        p_restrict.send("onboarding@resend.dev", "other@example.com", "S", "<p>H</p>", "T")


def test_per_user_isolation_and_disabled_notifications(env_ws):
    future = (date.today() + timedelta(days=120)).isoformat()
    med1 = MedicineService().add_medicine("User1Med", minimum_stock=10)
    BatchRepository().add_batch(med1, "U1", future, 2.0, 5.0, 8)

    provider = FakeEmailProvider()
    svc = EmailNotificationService(
        provider=provider,
        session_manager=env_ws["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    assert svc.check_and_notify(async_send=False)["status"] == "sent"

    # Switch to User 2 with same local PK — must NOT be suppressed by User 1
    env_ws["open_ws"]("accounts/uid_auth_2/account.db", "uid_auth_2")
    env_ws["sessions"].set_restored_session(_session("uid_auth_2", "second@pharmacy.test"))
    med2 = MedicineService().add_medicine("User2Med", minimum_stock=10)
    BatchRepository().add_batch(med2, "U2", future, 2.0, 5.0, 8)
    assert med1 == med2
    res2 = svc.check_and_notify(async_send=False)
    assert res2["status"] == "sent"
    assert res2["recipient"] == "second@pharmacy.test"
    assert provider.calls == 2

    # Disabled notifications suppress email
    BatchRepository().update_batch(1, quantity=2)
    res_off = svc.check_and_notify(
        async_send=False,
        settings={"notifications_enabled": False, "expiry_warning_days": 30},
    )
    assert res_off["skipped"] is True
    assert res_off["reason"] == "disabled"
    assert provider.calls == 2


def test_html_escaping_in_email_body(env_ws):
    med = MedicineService().add_medicine("<script>alert(1)</script> Med", minimum_stock=10)
    BatchRepository().add_batch(
        med, "B<X>", (date.today() + timedelta(days=5)).isoformat(), 2.0, 5.0, 12
    )
    provider = FakeEmailProvider()
    svc = EmailNotificationService(
        provider=provider,
        session_manager=env_ws["sessions"],
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
    )
    assert svc.check_and_notify(async_send=False)["status"] == "sent"
    html_out = provider.sent[0]["html"]
    assert "<script>" not in html_out
    assert "&lt;script&gt;" in html_out
    assert "B&lt;X&gt;" in html_out
