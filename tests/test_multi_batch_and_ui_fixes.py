import socket
from datetime import date, timedelta

import pytest
from PyQt5.QtWidgets import QApplication

import database.sqlite_manager as sqlite_manager
from config.constants import GUEST_UID
from config.settings import load_settings, save_settings
from database.repositories.batch_repository import BatchRepository
from database.schema import initialize_schema
from database.workspace_events import (
    register_inventory_change_listener,
    unregister_inventory_change_listener,
)
from services.alert_service import AlertService
from services.desktop_notification_service import DesktopNotificationService
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.sales_service import SalesService
from services.supplier_service import SupplierService
from ui.pages.backend_pages import AnalyticsPage, InventoryPage, SalesPage, SettingsPage
from ui.pages.dashboard_page import DashboardPage, StockDonutWidget
from ui.styles import apply_application_theme


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite_manager, "DATA_DIR", tmp_path)

    def open_ws(rel_path, uid=GUEST_UID):
        conn = sqlite_manager.open_workspace_database(tmp_path / rel_path, workspace_uid=uid)
        initialize_schema(conn, workspace_uid=uid)
        conn.commit()
        return conn

    open_ws("guest/guest.db", GUEST_UID)
    yield {"tmp_path": tmp_path, "open_ws": open_ws}
    sqlite_manager.close_database_connection()


def _notifier(sent, settings=None):
    cfg = {"notifications_enabled": True, "expiry_warning_days": 30}
    if settings:
        cfg.update(settings)

    def backend(title, message, alert_type, severity):
        sent.append({
            "title": title,
            "message": message,
            "alert_type": alert_type,
            "severity": severity,
        })
        return True

    return DesktopNotificationService(
        settings_loader=lambda: dict(cfg),
        desktop_backend=backend,
    ), cfg


def test_four_batches_only_one_expiring_within_30_days(ws):
    med = MedicineService().add_medicine("Paracetamol", minimum_stock=5)
    batches = BatchRepository()
    today = date.today()

    batches.add_batch(med, "B-001", (today + timedelta(days=90)).isoformat(), 2.0, 5.0, 30)
    batches.add_batch(med, "B-002", (today + timedelta(days=180)).isoformat(), 2.0, 5.0, 40)
    batches.add_batch(med, "B-003", (today + timedelta(days=240)).isoformat(), 2.0, 5.0, 50)
    b4_exp = (today + timedelta(days=14)).isoformat()
    batches.add_batch(med, "B-004", b4_exp, 2.0, 5.0, 17)

    sent = []
    svc, _ = _notifier(sent)
    res = svc.check_and_notify()

    assert res["checked"] == 1
    assert res["notified"] == 1
    assert len(sent) == 1
    msg = sent[0]["message"]
    assert "Paracetamol" in msg
    assert "B-004" in msg
    assert b4_exp in msg
    assert "17" in msg
    assert "14 days" in msg

    # Repeating check / page refresh must not duplicate
    res2 = svc.check_and_notify()
    assert res2["notified"] == 0
    assert res2["suppressed"] == 1


def test_multiple_batches_expiring_independently_not_collapsed(ws):
    med = MedicineService().add_medicine("Paracetamol", minimum_stock=5)
    batches = BatchRepository()
    today = date.today()

    batches.add_batch(med, "B-HEALTHY", (today + timedelta(days=200)).isoformat(), 2.0, 5.0, 100)
    exp1 = (today + timedelta(days=5)).isoformat()
    exp2 = (today + timedelta(days=12)).isoformat()
    exp3 = (today + timedelta(days=20)).isoformat()
    exp4 = (today + timedelta(days=28)).isoformat()
    batches.add_batch(med, "B-EXP-1", exp1, 2.0, 5.0, 11)
    batches.add_batch(med, "B-EXP-2", exp2, 2.0, 5.0, 22)
    batches.add_batch(med, "B-EXP-3", exp3, 2.0, 5.0, 33)
    batches.add_batch(med, "B-EXP-4", exp4, 2.0, 5.0, 44)

    sent = []
    svc, _ = _notifier(sent)
    res = svc.check_and_notify()

    # Every single expiring batch MUST produce its own notification (even > 3!)
    assert res["notified"] == 4
    assert len(sent) == 4
    messages = "\n".join(item["message"] for item in sent)
    for b_no, exp, qty, days in (
        ("B-EXP-1", exp1, "11", "5 days"),
        ("B-EXP-2", exp2, "22", "12 days"),
        ("B-EXP-3", exp3, "33", "20 days"),
        ("B-EXP-4", exp4, "44", "28 days"),
    ):
        assert b_no in messages
        assert exp in messages
        assert qty in messages
        assert days in messages


def test_one_expired_batch_with_multiple_healthy_batches(ws):
    med = MedicineService().add_medicine("Amoxicillin", minimum_stock=5)
    batches = BatchRepository()
    today = date.today()

    old_exp = (today - timedelta(days=7)).isoformat()
    batches.add_batch(med, "AMX-OLD", old_exp, 3.0, 6.0, 9)
    batches.add_batch(med, "AMX-H1", (today + timedelta(days=120)).isoformat(), 3.0, 6.0, 50)
    batches.add_batch(med, "AMX-H2", (today + timedelta(days=240)).isoformat(), 3.0, 6.0, 60)

    sent = []
    svc, _ = _notifier(sent)
    res = svc.check_and_notify()

    assert res["checked"] == 1
    assert res["notified"] == 1
    assert sent[0]["alert_type"] == "expired"
    assert "Amoxicillin" in sent[0]["message"]
    assert "AMX-OLD" in sent[0]["message"]
    assert old_exp in sent[0]["message"]
    assert "9" in sent[0]["message"]
    assert "7 days ago" in sent[0]["message"]


def test_all_batches_healthy_generates_no_expiry_alerts(ws):
    med = MedicineService().add_medicine("Cetirizine", minimum_stock=5)
    batches = BatchRepository()
    today = date.today()

    batches.add_batch(med, "CTZ-1", (today + timedelta(days=60)).isoformat(), 1.0, 3.0, 30)
    batches.add_batch(med, "CTZ-2", (today + timedelta(days=180)).isoformat(), 1.0, 3.0, 40)

    sent = []
    svc, _ = _notifier(sent)
    res = svc.check_and_notify()
    assert res["checked"] == 0
    assert res["notified"] == 0
    assert sent == []


def test_batch_quantity_zero_expiry_update_remove_and_restock(ws):
    med = MedicineService().add_medicine("Ibuprofen", minimum_stock=5)
    batches = BatchRepository()
    today = date.today()

    b_healthy = batches.add_batch(med, "IBU-H", (today + timedelta(days=180)).isoformat(), 2.0, 5.0, 40)
    b_near = batches.add_batch(med, "IBU-N", (today + timedelta(days=10)).isoformat(), 2.0, 5.0, 12)

    events = []
    listener = lambda uid, mid: events.append((uid, mid))
    register_inventory_change_listener(listener)
    try:
        sent = []
        svc, _ = _notifier(sent)

        # Initial near-expiry notification
        assert svc.check_and_notify()["notified"] == 1
        assert "IBU-N" in sent[-1]["message"]

        # Restocking with a new healthy batch must NOT duplicate or hide IBU-N
        batches.add_batch(med, "IBU-NEW", (today + timedelta(days=300)).isoformat(), 2.0, 5.0, 60)
        res_restock = svc.check_and_notify()
        assert res_restock["notified"] == 0
        assert res_restock["suppressed"] == 1

        # Selling / zeroing IBU-N resolves its alert
        batches.update_batch(b_near, quantity=0)
        res_zero = svc.check_and_notify()
        assert res_zero["notified"] == 0
        assert res_zero["resolved"] == 1

        # Updating expiry date on healthy batch (without changing qty!) MUST fire observer & notify
        events.clear()
        batches.update_batch(b_healthy, expiry_date=(today + timedelta(days=8)).isoformat())
        assert len(events) >= 1
        res_upd = svc.check_and_notify()
        assert res_upd["notified"] == 1
        assert "IBU-H" in sent[-1]["message"]
        assert "8 days" in sent[-1]["message"]

        # Removing that batch resolves its alert cleanly
        batches.remove_batch(b_healthy)
        res_rm = svc.check_and_notify()
        assert res_rm["notified"] == 0
        assert res_rm["resolved"] == 1
    finally:
        unregister_inventory_change_listener(listener)


def test_guest_offline_and_authenticated_isolation(ws, monkeypatch):
    def block_net(*args, **kwargs):
        raise AssertionError("Network must not be used in Guest offline mode!")

    monkeypatch.setattr(socket, "create_connection", block_net)
    monkeypatch.setattr(socket.socket, "connect", block_net)

    today = date.today()
    med_g = MedicineService().add_medicine("GuestMed", minimum_stock=5)
    BatchRepository().add_batch(med_g, "GM-1", (today + timedelta(days=9)).isoformat(), 1.0, 3.0, 10)

    sent = []
    svc, _ = _notifier(sent)
    assert svc.check_and_notify()["notified"] == 1
    assert int(sqlite_manager.fetch_one("SELECT COUNT(*) AS c FROM sync_queue")["c"]) == 0

    ws["open_ws"]("accounts/uid_auth/account.db", "uid_auth")
    med_a = MedicineService().add_medicine("AuthMed", minimum_stock=5)
    BatchRepository().add_batch(med_a, "AM-1", (today + timedelta(days=6)).isoformat(), 1.0, 3.0, 15)
    res_auth = svc.check_and_notify()
    assert res_auth["workspace_uid"] == "uid_auth"
    assert res_auth["notified"] == 1
    assert "AuthMed" in sent[-1]["message"]


def test_sales_deduction_and_supplier_restock_still_work(ws):
    today = date.today()
    med = MedicineService().add_medicine("Azithromycin", minimum_stock=20)
    b1 = BatchRepository().add_batch(med, "AZ-1", (today + timedelta(days=120)).isoformat(), 5.0, 10.0, 10)

    sale = SalesService().create_sale([{"batch_id": b1, "quantity": 4}], payment_type="cash")
    assert sale["total_amount"] == 40.0
    assert BatchRepository().get_batch_by_id(b1)["quantity"] == 6

    sup_svc = SupplierService()
    sup_svc.add_supplier("Apex Pharma", lead_time_days=2)
    po_ids = sup_svc.auto_generate_purchase_orders()
    assert po_ids
    sup_svc.receive_purchase_order(po_ids[0])
    assert InventoryService().get_medicine_inventory(med)["available_stock"] >= 20


def test_dashboard_stock_health_six_categories_and_responsive_sizing(ws):
    app = QApplication.instance() or QApplication([])
    today = date.today()
    meds = MedicineService()
    batches = BatchRepository()

    # Healthy
    m1 = meds.add_medicine("HealthyMed", minimum_stock=10)
    batches.add_batch(m1, "H1", (today + timedelta(days=180)).isoformat(), 2.0, 5.0, 40)

    # Low (min=10, crit=5, qty=8)
    m2 = meds.add_medicine("LowMed", minimum_stock=10)
    batches.add_batch(m2, "L1", (today + timedelta(days=180)).isoformat(), 2.0, 5.0, 8)

    # Critical (min=10, crit=5, qty=3)
    m3 = meds.add_medicine("CritMed", minimum_stock=10)
    batches.add_batch(m3, "C1", (today + timedelta(days=180)).isoformat(), 2.0, 5.0, 3)

    # Expiring Soon (healthy stock qty=25, batch expiring in 10d)
    m4 = meds.add_medicine("ExpiringMed", minimum_stock=10)
    batches.add_batch(m4, "E1", (today + timedelta(days=10)).isoformat(), 2.0, 5.0, 25)

    # Expired Stock (healthy batch + expired batch)
    m5 = meds.add_medicine("ExpiredMed", minimum_stock=10)
    batches.add_batch(m5, "EX-OLD", (today - timedelta(days=4)).isoformat(), 2.0, 5.0, 5)
    batches.add_batch(m5, "EX-NEW", (today + timedelta(days=180)).isoformat(), 2.0, 5.0, 25)

    # Out of Stock
    m6 = meds.add_medicine("OutMed", minimum_stock=10)
    batches.add_batch(m6, "O1", (today + timedelta(days=180)).isoformat(), 2.0, 5.0, 0)

    page = DashboardPage()
    assert page.stock_donut.segments == [1, 1, 1, 1, 1, 1]
    assert len(page.stock_legend_rows) == 6
    assert page.stock_donut.segment_names == [
        "Healthy Stock",
        "Low Stock",
        "Critical Stock",
        "Expiring Soon",
        "Expired Stock",
        "Out of Stock",
    ]
    assert page.refresh_button is not None

    # Verify responsive growth beyond old 196px cap
    page.stock_donut.resize(400, 360)
    size_large, _, _, _ = page.stock_donut._ring_geometry()
    assert size_large > 250.0

    # Verify theme switching works on both themes & all accents
    for theme in ("dark", "light"):
        for accent in ("sage", "blue", "violet", "amber"):
            apply_application_theme(app, theme, accent, "comfortable")
            page.refresh_stock_legend_theme()
            page.stock_donut.repaint()

    # Verify Refresh button picks up newly added medicine
    m7 = meds.add_medicine("FreshMed", minimum_stock=5)
    batches.add_batch(m7, "F1", (today + timedelta(days=180)).isoformat(), 2.0, 5.0, 20)
    page.refresh_button.click()
    assert page.stock_donut.segments[0] == 2


def test_ui_bug_fixes_inventory_sales_analytics_settings(ws):
    app = QApplication.instance() or QApplication([])
    assert app is not None
    today = date.today()
    med = MedicineService().add_medicine("MultiBatchMed", minimum_stock=5)
    batches = BatchRepository()
    batches.add_batch(med, "OLD-EXP", (today - timedelta(days=3)).isoformat(), 2.0, 5.0, 4)
    batches.add_batch(med, "NEW-OK", (today + timedelta(days=200)).isoformat(), 2.0, 5.0, 50)

    # Inventory card must flag Expired Batch even when a newer healthy batch exists
    inv_page = InventoryPage()
    card = inv_page.medicine_cards[med]
    assert "Expired" in card.status_label.text()

    # SalesPage refresh(), non-orphan quantity_label, preserved selection, sale_completed signal
    sales_page = SalesPage()
    assert sales_page.quantity_label.parentWidget() is not None
    completed = []
    sales_page.sale_completed.connect(lambda: completed.append(True))
    sales_page.refresh()
    assert sales_page.batch.count() == 1
    sales_page.quantity.setValue(2)
    sales_page.add_item()
    sales_page.complete_sale()
    assert completed == [True]

    # AnalyticsPage uses active tab only on refresh
    analytics_page = AnalyticsPage()
    analytics_page.refresh()
    assert analytics_page.tab_stack.currentIndex() == 0

    # SettingsPage refresh syncs tab 0 values
    settings_page = SettingsPage()
    orig = load_settings()
    try:
        modified = dict(orig)
        modified["expiry_warning_days"] = 45
        save_settings(modified)
        settings_page.refresh()
        assert settings_page.expiry.value() == 45
    finally:
        save_settings(orig)
