import socket
from datetime import date, timedelta

import pytest
from PyQt5.QtWidgets import QApplication

import database.sqlite_manager as sqlite_manager
from config.constants import GUEST_UID
from database.repositories.batch_repository import BatchRepository
from database.repositories.inventory_alert_repository import InventoryAlertRepository
from database.schema import initialize_schema
from database.workspace_events import (
    register_inventory_change_listener,
    unregister_inventory_change_listener,
)
from services.alert_service import AlertService
from services.desktop_notification_service import (
    DesktopNotificationService,
    NotificationStateStore,
    build_condition_key,
)
from services.medicine_service import MedicineService


@pytest.fixture
def isolated_workspaces(tmp_path, monkeypatch):
    """Provide isolated SQLite workspaces for guest and two authenticated users."""
    monkeypatch.setattr(sqlite_manager, "DATA_DIR", tmp_path)
    guest_db = tmp_path / "guest" / "guest.db"
    user_a_db = tmp_path / "accounts" / "user_a" / "account.db"
    user_b_db = tmp_path / "accounts" / "user_b" / "account.db"

    def open_ws(db_path, uid):
        conn = sqlite_manager.open_workspace_database(db_path, workspace_uid=uid)
        initialize_schema(conn, workspace_uid=uid)
        conn.commit()
        return conn

    open_ws(guest_db, GUEST_UID)
    yield {
        "tmp_path": tmp_path,
        "guest_db": guest_db,
        "user_a_db": user_a_db,
        "user_b_db": user_b_db,
        "open_ws": open_ws,
    }
    sqlite_manager.close_database_connection()


def _make_service(sent_list, settings=None, workspace_uid_provider=None):
    cfg = {"notifications_enabled": True, "expiry_warning_days": 30}
    if settings is not None:
        cfg.update(settings)

    def fake_backend(title, message, alert_type, severity):
        sent_list.append({
            "title": title,
            "message": message,
            "alert_type": alert_type,
            "severity": severity,
        })
        return True

    return DesktopNotificationService(
        settings_loader=lambda: dict(cfg),
        desktop_backend=fake_backend,
        workspace_uid_provider=workspace_uid_provider,
    ), cfg


def test_guest_receives_low_critical_and_out_of_stock_notifications(isolated_workspaces):
    meds = MedicineService()
    batches = BatchRepository()
    future = (date.today() + timedelta(days=120)).isoformat()

    # Low stock: min=10, critical=5, available=8
    med_low = meds.add_medicine("Paracetamol 500mg", minimum_stock=10)
    batches.add_batch(med_low, "P-LOW", future, 2.0, 5.0, quantity=8)

    # Critical stock: min=10, critical=5, available=3
    med_crit = meds.add_medicine("Amoxicillin 250mg", minimum_stock=10)
    batches.add_batch(med_crit, "A-CRIT", future, 3.0, 6.0, quantity=3)

    # Out of stock: min=10, available=0
    med_oos = meds.add_medicine("Ibuprofen 400mg", minimum_stock=10)
    batches.add_batch(med_oos, "I-OOS", future, 2.0, 4.0, quantity=0)

    # Healthy stock: min=10, available=50
    med_ok = meds.add_medicine("Cetirizine 10mg", minimum_stock=10)
    batches.add_batch(med_ok, "C-OK", future, 1.0, 3.0, quantity=50)

    sent = []
    svc, _ = _make_service(sent)
    result = svc.check_and_notify()

    assert result["enabled"] is True
    assert result["workspace_uid"] == GUEST_UID
    assert result["checked"] == 3
    assert result["notified"] == 3
    assert result["suppressed"] == 0
    assert {n["alert_type"] for n in sent} == {"low_stock", "critical_stock", "out_of_stock"}

    history = svc.get_history()
    assert len(history) == 3
    assert all(item["status"] == "sent" for item in history)
    assert all(item["workspace_uid"] == GUEST_UID for item in history)


def test_guest_receives_near_expiry_and_expired_notifications(isolated_workspaces):
    meds = MedicineService()
    batches = BatchRepository()

    med = meds.add_medicine("Azithromycin", minimum_stock=2)
    batches.add_batch(
        med,
        "AZ-EXP",
        (date.today() - timedelta(days=5)).isoformat(),
        10.0,
        15.0,
        quantity=10,
    )
    batches.add_batch(
        med,
        "AZ-NEAR",
        (date.today() + timedelta(days=12)).isoformat(),
        10.0,
        15.0,
        quantity=10,
    )
    # Valid far-future batch so medicine is NOT out_of_stock
    batches.add_batch(
        med,
        "AZ-OK",
        (date.today() + timedelta(days=180)).isoformat(),
        10.0,
        15.0,
        quantity=20,
    )

    sent = []
    svc, _ = _make_service(sent)
    result = svc.check_and_notify()

    assert result["checked"] == 2
    assert result["notified"] == 2
    assert {n["alert_type"] for n in sent} == {"expired", "near_expiry"}
    assert any("AZ-EXP" in n["message"] for n in sent)
    assert any("AZ-NEAR" in n["message"] for n in sent)


def test_guest_notifications_work_completely_offline_without_firebase(isolated_workspaces, monkeypatch):
    def block_network(*args, **kwargs):
        raise AssertionError("Guest mode must not make network connections!")

    monkeypatch.setattr(socket, "create_connection", block_network)
    monkeypatch.setattr(socket.socket, "connect", block_network)

    meds = MedicineService()
    batches = BatchRepository()
    med = meds.add_medicine("Metformin", minimum_stock=10)
    batches.add_batch(
        med,
        "MET-01",
        (date.today() + timedelta(days=10)).isoformat(),
        5.0,
        8.0,
        quantity=4,
    )

    sent = []
    svc, _ = _make_service(sent)
    result = svc.check_and_notify()

    assert result["notified"] == 2  # critical_stock + near_expiry
    assert {n["alert_type"] for n in sent} == {"critical_stock", "near_expiry"}

    # Confirm zero guest events were ever queued for Firebase upload
    row = sqlite_manager.fetch_one("SELECT COUNT(*) AS c FROM sync_queue")
    assert int(row["c"]) == 0


def test_authenticated_users_receive_isolated_per_user_notifications(isolated_workspaces):
    open_ws = isolated_workspaces["open_ws"]
    future = (date.today() + timedelta(days=120)).isoformat()

    # User A has low-stock Paracetamol
    open_ws(isolated_workspaces["user_a_db"], "user_a")
    med_a = MedicineService().add_medicine("Paracetamol", minimum_stock=10)
    BatchRepository().add_batch(med_a, "UA-1", future, 2.0, 5.0, quantity=8)

    # User B has the SAME medicine ID (1) & name, also low stock
    open_ws(isolated_workspaces["user_b_db"], "user_b")
    med_b = MedicineService().add_medicine("Paracetamol", minimum_stock=10)
    BatchRepository().add_batch(med_b, "UB-1", future, 2.0, 5.0, quantity=7)

    assert med_a == med_b  # Same local SQLite PK must still stay isolated by user!

    sent = []
    svc, _ = _make_service(sent)

    # Check User B first
    res_b1 = svc.check_and_notify()
    assert res_b1["workspace_uid"] == "user_b"
    assert res_b1["notified"] == 1

    # Switch to User A — must STILL receive User A's notification
    open_ws(isolated_workspaces["user_a_db"], "user_a")
    res_a1 = svc.check_and_notify()
    assert res_a1["workspace_uid"] == "user_a"
    assert res_a1["notified"] == 1

    # Switch back to User B — must NOT duplicate User B's notification
    open_ws(isolated_workspaces["user_b_db"], "user_b")
    res_b2 = svc.check_and_notify()
    assert res_b2["workspace_uid"] == "user_b"
    assert res_b2["notified"] == 0
    assert res_b2["suppressed"] == 1

    # Guest workspace state must be completely separate & untouched
    open_ws(isolated_workspaces["guest_db"], GUEST_UID)
    assert svc.get_history(workspace_uid=GUEST_UID) == []
    assert len(svc.get_history(workspace_uid="user_a")) == 1
    assert len(svc.get_history(workspace_uid="user_b")) == 1


def test_duplicate_prevention_and_renotification_on_new_condition(isolated_workspaces):
    meds = MedicineService()
    batches = BatchRepository()
    future = (date.today() + timedelta(days=120)).isoformat()

    med = meds.add_medicine("Omeprazole", minimum_stock=10)
    batch = batches.add_batch(med, "OMP-1", future, 2.0, 5.0, quantity=8)

    sent = []
    svc, _ = _make_service(sent)

    # 1. First check -> low_stock notification sent
    r1 = svc.check_and_notify()
    assert r1["notified"] == 1
    assert sent[-1]["alert_type"] == "low_stock"

    # 2. Repeated check (unchanged condition / simulated page switch) -> no duplicate
    r2 = svc.check_and_notify()
    assert r2["notified"] == 0
    assert r2["suppressed"] == 1

    # 3. Stock decreases within same low_stock tier (8 -> 7) -> no duplicate
    batches.update_batch(batch, quantity=7)
    r3 = svc.check_and_notify()
    assert r3["notified"] == 0
    assert r3["suppressed"] == 1

    # 4. Fresh service instance (simulated app restart) -> still no duplicate
    sent_restart = []
    svc_restarted, _ = _make_service(sent_restart)
    r4 = svc_restarted.check_and_notify()
    assert r4["notified"] == 0
    assert r4["suppressed"] == 1

    # 5. Drops to critical stock (7 -> 3) -> NEW condition notifies!
    batches.update_batch(batch, quantity=3)
    r5 = svc_restarted.check_and_notify()
    assert r5["notified"] == 1
    assert r5["resolved"] == 1  # low_stock resolved
    assert sent_restart[-1]["alert_type"] == "critical_stock"

    # 6. Drops to out of stock (3 -> 0) -> NEW condition notifies!
    batches.update_batch(batch, quantity=0)
    r6 = svc_restarted.check_and_notify()
    assert r6["notified"] == 1
    assert r6["resolved"] == 1  # critical_stock resolved
    assert sent_restart[-1]["alert_type"] == "out_of_stock"

    # 7. Restocked above minimum (0 -> 25) -> condition resolves silently
    batches.update_batch(batch, quantity=25)
    r7 = svc_restarted.check_and_notify()
    assert r7["notified"] == 0
    assert r7["resolved"] == 1

    # 8. Later drops back to low stock (25 -> 8) -> notifies again!
    batches.update_batch(batch, quantity=8)
    r8 = svc_restarted.check_and_notify()
    assert r8["notified"] == 1
    assert sent_restart[-1]["alert_type"] == "low_stock"


def test_expiry_transition_near_to_expired_notifies_again(isolated_workspaces):
    meds = MedicineService()
    batches = BatchRepository()

    med = meds.add_medicine("Doxycycline", minimum_stock=1)
    b_target = batches.add_batch(
        med,
        "DX-01",
        (date.today() + timedelta(days=5)).isoformat(),
        4.0,
        7.0,
        quantity=10,
    )
    batches.add_batch(
        med,
        "DX-OK",
        (date.today() + timedelta(days=180)).isoformat(),
        4.0,
        7.0,
        quantity=20,
    )

    sent = []
    svc, _ = _make_service(sent)
    assert svc.check_and_notify()["notified"] == 1
    assert sent[-1]["alert_type"] == "near_expiry"

    # Unchanged -> suppressed
    assert svc.check_and_notify()["notified"] == 0

    # Batch crosses expiry date -> new expired alert notifies!
    batches.update_batch(b_target, expiry_date=(date.today() - timedelta(days=1)).isoformat())
    res = svc.check_and_notify()
    assert res["notified"] == 1
    assert res["resolved"] == 1
    assert sent[-1]["alert_type"] == "expired"


def test_disabled_notifications_suppress_alerts_and_app_works_normally(isolated_workspaces):
    meds = MedicineService()
    batches = BatchRepository()
    med = meds.add_medicine("Aspirin", minimum_stock=10)
    batches.add_batch(
        med,
        "ASP-1",
        (date.today() + timedelta(days=5)).isoformat(),
        1.0,
        2.0,
        quantity=2,
    )

    sent = []
    svc, cfg = _make_service(sent, settings={"notifications_enabled": False})

    res_disabled = svc.check_and_notify()
    assert res_disabled["enabled"] is False
    assert res_disabled["notified"] == 0
    assert sent == []
    assert svc.get_history() == []

    # Re-enabling works seamlessly and detects existing alerts
    cfg["notifications_enabled"] = True
    res_enabled = svc.check_and_notify()
    assert res_enabled["enabled"] is True
    assert res_enabled["notified"] == 2
    assert len(sent) == 2


def test_burst_alerts_are_grouped_without_losing_dedup_tracking(isolated_workspaces):
    meds = MedicineService()
    batches = BatchRepository()
    future = (date.today() + timedelta(days=120)).isoformat()

    for i in range(5):
        m = meds.add_medicine(f"LowMed-{i}", minimum_stock=10)
        batches.add_batch(m, f"LM-{i}", future, 1.0, 2.0, quantity=8)

    sent = []
    svc, _ = _make_service(sent)
    res = svc.check_and_notify()

    assert res["checked"] == 5
    assert res["notified"] == 5
    assert len(sent) == 1  # Grouped into a single summary toast!
    assert "5" in sent[0]["title"] or "5" in sent[0]["message"]
    assert len(svc.get_active_conditions()) == 5
    assert len(svc.get_history()) == 5

    # Next check must emit zero duplicates
    res2 = svc.check_and_notify()
    assert res2["notified"] == 0
    assert res2["suppressed"] == 5


def test_failed_delivery_retries_on_next_check(isolated_workspaces):
    meds = MedicineService()
    batches = BatchRepository()
    med = meds.add_medicine("Vitamin D3", minimum_stock=10)
    batches.add_batch(
        med,
        "VD-1",
        (date.today() + timedelta(days=120)).isoformat(),
        1.0,
        2.0,
        quantity=8,
    )

    attempts = {"count": 0}

    def flaky_backend(title, message, alert_type, severity):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("Transient OS notification error")
        return True

    svc = DesktopNotificationService(
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
        desktop_backend=flaky_backend,
    )

    r1 = svc.check_and_notify()
    assert r1["failed"] == 1
    assert r1["notified"] == 0
    assert build_condition_key("low_stock", med) not in svc.get_active_conditions()

    # Retries and succeeds on next check
    r2 = svc.check_and_notify()
    assert r2["failed"] == 0
    assert r2["notified"] == 1
    assert build_condition_key("low_stock", med) in svc.get_active_conditions()


def test_alert_service_and_repository_support_all_five_alert_types(isolated_workspaces):
    meds = MedicineService()
    batches = BatchRepository()
    future = (date.today() + timedelta(days=120)).isoformat()

    m_low = meds.add_medicine("MedLow", minimum_stock=10)
    batches.add_batch(m_low, "ML", future, 1.0, 2.0, quantity=8)

    m_crit = meds.add_medicine("MedCrit", minimum_stock=10)
    batches.add_batch(m_crit, "MC", future, 1.0, 2.0, quantity=3)

    m_oos = meds.add_medicine("MedOOS", minimum_stock=10)
    batches.add_batch(m_oos, "MO", future, 1.0, 2.0, quantity=0)

    m_exp = meds.add_medicine("MedExp", minimum_stock=1)
    batches.add_batch(m_exp, "ME1", (date.today() - timedelta(days=2)).isoformat(), 1.0, 2.0, quantity=5)
    batches.add_batch(m_exp, "ME2", (date.today() + timedelta(days=10)).isoformat(), 1.0, 2.0, quantity=5)

    alert_svc = AlertService()
    sync_summary = alert_svc.generate_alerts(near_expiry_days=30)
    assert sync_summary["created"] == 5

    active_types = {row["alert_type"] for row in InventoryAlertRepository().get_all_alerts()}
    assert active_types == {"low_stock", "critical_stock", "out_of_stock", "near_expiry", "expired"}

    # Calling again creates zero duplicates
    sync_summary_2 = alert_svc.generate_alerts(near_expiry_days=30)
    assert sync_summary_2["created"] == 0
    assert sync_summary_2["deactivated"] == 0


def test_inventory_change_listener_fires_and_unregisters(isolated_workspaces):
    events = []

    def listener(account_uid, medicine_id):
        events.append((account_uid, medicine_id))

    register_inventory_change_listener(listener)
    try:
        med = MedicineService().add_medicine("Losartan", minimum_stock=5)
        BatchRepository().add_batch(
            med,
            "LOS-1",
            (date.today() + timedelta(days=90)).isoformat(),
            3.0,
            6.0,
            quantity=4,
        )
        assert len(events) >= 2
        assert all(uid == GUEST_UID and mid == med for uid, mid in events)
    finally:
        unregister_inventory_change_listener(listener)

    before_count = len(events)
    MedicineService().add_medicine("Amlodipine", minimum_stock=5)
    assert len(events) == before_count


def test_state_store_recovers_from_corrupt_json(tmp_path):
    state_file = tmp_path / "desktop_notifications.json"
    state_file.write_text("{corrupt json!!!", encoding="utf-8")

    store = NotificationStateStore(state_path=state_file)
    state = store.load(workspace_uid=GUEST_UID)
    assert state["active_conditions"] == {}
    assert state["history"] == []


def test_qt_fallback_and_unavailable_handling(isolated_workspaces):
    app = QApplication.instance() or QApplication([])
    assert app is not None

    med = MedicineService().add_medicine("Enalapril", minimum_stock=10)
    BatchRepository().add_batch(
        med,
        "ENA-1",
        (date.today() + timedelta(days=120)).isoformat(),
        2.0,
        4.0,
        quantity=6,
    )

    fallback_messages = []

    def fake_toast(message, kind="warning", duration_ms=3000):
        fallback_messages.append((message, kind))

    svc = DesktopNotificationService(
        settings_loader=lambda: {"notifications_enabled": True, "expiry_warning_days": 30},
        fallback_notifier=fake_toast,
    )
    # In offscreen tests, force tray check to return None to verify fallback path
    svc._ensure_tray_icon = lambda: None
    res = svc.check_and_notify()
    assert res["notified"] == 1
    assert len(fallback_messages) == 1
    assert svc.get_history()[0]["channel"] == "in_app"
