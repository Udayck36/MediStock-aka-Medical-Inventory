import sqlite3
from datetime import date, timedelta

import pytest
import requests
from PyQt5.QtWidgets import QApplication

import database.sqlite_manager as sqlite_manager
import services.mode_manager as mode_module
from analytics.financial_analytics import compute_financial_analytics
from analytics.forecasting import SalesForecastEngine
from barcode.scanner import BarcodeScannerService, generate_ean13
from config.constants import MODE_OFFLINE, MODE_ONLINE
from database.repositories.batch_repository import BatchRepository
from database.repositories.customer_repository import CustomerRepository
from database.schema import initialize_schema
from firebase.session_manager import SessionManager
from reports.csv_export import export_rows
from reports.pdf_export import export_table
from reports.txt_export import export_text
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.mobile_bridge import MobileBridgeService
from services.mode_manager import ModeManager
from services.notification_service import NotificationService
from services.sales_service import SalesService
from services.supplier_service import SupplierService
from services.sync_service import BranchSyncService
from ui.main_window import MainWindow
from ui.pages.backend_pages import ReportsPage


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    conn = sqlite3.connect(tmp_path / "adv.db")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    sqlite_manager.database_connection = conn
    initialize_schema(conn)
    conn.commit()
    yield conn
    sqlite_manager.close_database_connection()


def test_reports_page_includes_healthy_inventory_and_exports_txt_csv_pdf(db, tmp_path):
    app = QApplication.instance() or QApplication([])
    med_id = MedicineService().add_medicine(
        "Azithromycin 500mg",
        category="Tablet",
        manufacturer="SunPharma",
        minimum_stock=5,
        barcode="8900000000016",
    )
    BatchRepository().add_batch(
        med_id,
        "AZM-900",
        (date.today() + timedelta(days=300)).isoformat(),
        10.0,
        15.0,
        40,
    )

    page = ReportsPage()
    assert len(page.report_rows) == 1
    assert page.report_rows[0][0] == "In Stock"
    assert page.report_rows[0][1] == "Azithromycin 500mg"

    txt_path = tmp_path / "rep.txt"
    csv_path = tmp_path / "rep.csv"
    pdf_path = tmp_path / "rep.pdf"
    export_text(txt_path, "MediStock Report", page.headers, page.report_rows, summary=page.summary.text())
    export_rows(csv_path, page.headers, page.report_rows)
    export_table(pdf_path, "MediStock Report", page.headers, page.report_rows, summary=page.summary.text())

    assert "Azithromycin 500mg" in txt_path.read_text(encoding="utf-8")
    assert "Azithromycin 500mg" in csv_path.read_text(encoding="utf-8-sig")
    assert pdf_path.exists() and pdf_path.stat().st_size > 500
    page.close()
    app.processEvents()


def test_barcode_lookup_and_sales_quick_scan(db):
    app = QApplication.instance() or QApplication([])
    code = generate_ean13(42)
    assert len(code) == 13 and code.isdigit()

    med_id = MedicineService().add_medicine(
        "Dolo 650",
        category="Tablet",
        minimum_stock=5,
        barcode=code,
    )
    batch_id = BatchRepository().add_batch(
        med_id,
        "DOLO-B1",
        (date.today() + timedelta(days=120)).isoformat(),
        1.5,
        2.5,
        30,
    )

    res = BarcodeScannerService().lookup_medicine(code)
    assert res is not None
    assert res["medicine"]["medicine_id"] == med_id
    assert res["recommended_batch"]["batch_id"] == batch_id

    window = MainWindow()
    sales_page = window.pages["sales"]
    sales_page.refresh_sources()
    sales_page.barcode_input.setText(code)
    sales_page.scan_barcode_to_cart()
    assert len(sales_page.cart) == 1
    assert sales_page.cart[0]["batch_id"] == batch_id
    window.close()
    app.processEvents()


def test_ml_sales_forecast_and_financial_analytics(db):
    med_id = MedicineService().add_medicine("Metformin 500mg", "Tablet", minimum_stock=10)
    batch_id = BatchRepository().add_batch(
        med_id,
        "MET-11",
        (date.today() + timedelta(days=180)).isoformat(),
        3.0,
        6.0,
        100,
    )
    cust_id = CustomerRepository().add_customer("Care Clinic")
    SalesService().create_sale([{"batch_id": batch_id, "quantity": 10}], payment_type="cash")
    SalesService().create_sale(
        [{"batch_id": batch_id, "quantity": 5}],
        payment_type="credit",
        customer_id=cust_id,
        credit_due_date=(date.today() + timedelta(days=10)).isoformat(),
    )

    engine = SalesForecastEngine()
    rev_fc = engine.forecast_revenue(days_ahead=7)
    assert len(rev_fc["forecast"]) == 7
    assert rev_fc["projected_total"] >= 0.0
    assert rev_fc["trend"] in {"Growing", "Steady", "Declining"}

    demands = engine.forecast_medicine_demand(days_ahead=14)
    assert len(demands) == 1
    assert demands[0]["daily_velocity"] > 0

    fin = compute_financial_analytics()
    assert fin["revenue"] == pytest.approx(90.0)
    assert fin["cogs"] == pytest.approx(45.0)
    assert fin["gross_profit"] == pytest.approx(45.0)
    assert fin["net_margin_pct"] == pytest.approx(50.0)
    assert fin["cost_valuation"] == pytest.approx(85 * 3.0)
    assert fin["retail_valuation"] == pytest.approx(85 * 6.0)
    assert fin["top_medicines"][0]["medicine_name"] == "Metformin 500mg"


def test_automated_supplier_po_generation_and_receiving(db):
    med_id = MedicineService().add_medicine("Ibuprofen 400mg", "Tablet", minimum_stock=50)
    BatchRepository().add_batch(
        med_id,
        "IBU-01",
        (date.today() + timedelta(days=100)).isoformat(),
        2.0,
        4.0,
        10,
    )

    sup_service = SupplierService()
    sup_service.add_supplier(
        "Apex Pharma Distributors",
        contact_person="Riya",
        phone="9990001112",
        preferred_categories="Tablet, Capsule",
        lead_time_days=2,
    )

    po_ids = sup_service.auto_generate_purchase_orders()
    assert len(po_ids) == 1
    details = sup_service.get_purchase_order_details(po_ids[0])
    assert details["order"]["status"] == "draft"
    assert details["items"][0]["quantity"] == 40

    sup_service.receive_purchase_order(po_ids[0])
    updated_stock = InventoryService().get_medicine_inventory(med_id)["available_stock"]
    assert updated_stock == 50


def test_branch_sync_offline_and_online(db, tmp_path, monkeypatch):
    sessions = SessionManager()
    settings = {"mode": MODE_OFFLINE}
    monkeypatch.setattr(mode_module, "save_settings", lambda s: settings.update(s) or True)
    mgr = ModeManager(settings_loader=lambda: settings.copy(), session_store=sessions)

    class FakeResp:
        status_code = 200

    class FakeHTTP:
        def __init__(self):
            self.calls = []

        def patch(self, url, **kwargs):
            self.calls.append((url, kwargs))
            return FakeResp()

    http = FakeHTTP()
    sync = BranchSyncService(mode_mgr=mgr, session_store=sessions, http_client=http)
    MedicineService().add_medicine("Aspirin 75mg", "Tablet")

    # Blocked in Offline Mode
    with pytest.raises(RuntimeError, match="Online Mode"):
        sync.sync_with_cloud()

    # Offline JSON export & peer import works
    snap_path = tmp_path / "peer_branch.json"
    sync.export_branch_snapshot(snap_path)
    assert snap_path.exists()
    imported = sync.import_branch_snapshot(snap_path)
    assert imported["medicine_count"] == 1

    # Online Mode sync succeeds
    sessions.set_session({
        "localId": "u1",
        "email": "b@medistock.test",
        "idToken": "tok-123",
        "refreshToken": "ref-123",
        "expiresIn": "3600",
    }, "password")
    mgr.set_mode(MODE_ONLINE)
    sync.sync_with_cloud()
    assert len(http.calls) == 1
    assert "branch_snapshots/MAIN-01" in http.calls[0][0]


def test_mobile_bridge_endpoints_and_token_auth(db):
    snapshot = {
        "inventory": [{"medicine_id": 1, "medicine_name": "Paracetamol", "barcode": "890001", "available_stock": 25}],
        "alerts": [],
        "sales": {"count": 2, "revenue": 120.0},
    }
    bridge = MobileBridgeService(snapshot_provider=lambda: snapshot)
    port = bridge.start(host="127.0.0.1", port=0, token="secret-tok")
    try:
        unauth = requests.get(f"http://127.0.0.1:{port}/api/health", timeout=3)
        assert unauth.status_code == 401

        health = requests.get(
            f"http://127.0.0.1:{port}/api/health",
            headers={"X-MediStock-Token": "secret-tok"},
            timeout=3,
        )
        assert health.status_code == 200
        assert health.json()["inventory_count"] == 1

        bc = requests.get(
            f"http://127.0.0.1:{port}/api/barcode/890001",
            headers={"X-MediStock-Token": "secret-tok"},
            timeout=3,
        )
        assert bc.status_code == 200
        assert bc.json()["medicine"]["medicine_name"] == "Paracetamol"

        html_page = requests.get(f"http://127.0.0.1:{port}/", timeout=3)
        assert html_page.status_code == 200
        assert "MediStock Mobile Companion" in html_page.text

        # Query-string tokens must be rejected for security
        query_auth = requests.get(f"http://127.0.0.1:{port}/api/health?token=secret-tok", timeout=3)
        assert query_auth.status_code == 401

        info = bridge.pairing_info()
        assert "token=" not in info["local_url"]
        assert "token=" not in info["lan_url"]
        assert info["host"] == "127.0.0.1"
    finally:
        bridge.stop()


def test_google_oauth_env_and_command_palette(db):
    from config.settings import get_google_oauth_credentials
    from ui.components.command_palette import CommandPaletteDialog

    creds = get_google_oauth_credentials()
    assert creds["client_id"].endswith(".apps.googleusercontent.com")
    assert bool(creds["client_secret"])

    app = QApplication.instance() or QApplication([])
    dlg = CommandPaletteDialog([
        {"label": "Dashboard", "subtitle": "Overview", "action": ("page", "dashboard")},
        {"label": "ML Sales Forecast", "subtitle": "Forecast", "action": ("subtab", "analytics", 1)},
    ])
    dlg.query.setText("Forecast")
    assert dlg.results.count() == 1
    dlg._accept_current()
    assert dlg.selected_entry["action"] == ("subtab", "analytics", 1)
    app.processEvents()


def test_automated_email_and_sms_notifications(db):
    med_id = MedicineService().add_medicine("Amoxicillin", "Capsule", minimum_stock=20)
    BatchRepository().add_batch(
        med_id,
        "AMX-LOW",
        (date.today() + timedelta(days=5)).isoformat(),
        2.0,
        4.0,
        3,
    )

    sent_emails = []
    sent_sms = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=10):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            sent_emails.append((msg["To"], msg["Subject"]))

    class FakeHTTP:
        def post(self, url, json=None, timeout=None):
            sent_sms.append((url, json))

            class R:
                status_code = 200

            return R()

    svc = NotificationService(http_client=FakeHTTP())
    cfg = {
        "expiry_warning_days": 30,
        "alert_email_to": "owner@pharmacy.test",
        "smtp_host": "smtp.pharmacy.test",
        "smtp_port": 587,
        "smtp_user": "bot@pharmacy.test",
        "smtp_password": "pw",
        "sms_to": "+919999999999",
        "sms_webhook_url": "https://sms.pharmacy.test/send",
    }
    res = svc.dispatch_inventory_alerts(settings=cfg, smtp_factory=FakeSMTP)
    assert res["dispatched"] == 2
    assert len(sent_emails) == 1
    assert len(sent_sms) == 1
    logs = svc.get_logs()
    assert len(logs) == 2
    assert all(l["status"] == "sent" for l in logs)


def test_all_new_ui_subtabs_navigate_cleanly(db):
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.show()

    window.switch_page("inventory")
    window.pages["inventory"].tab_bar.set_current_index(1)
    app.processEvents()

    window.switch_page("analytics")
    window.pages["analytics"].tab_bar.set_current_index(1)
    window.pages["analytics"].tab_bar.set_current_index(2)
    app.processEvents()

    window.switch_page("settings")
    for i in range(4):
        window.pages["settings"].tab_bar.set_current_index(i)
    app.processEvents()

    window.close()
    app.processEvents()
