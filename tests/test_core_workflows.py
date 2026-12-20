<<<<<<< Updated upstream
import sqlite3
from datetime import date, timedelta

import pytest
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication, QFrame

import database.sqlite_manager as sqlite_manager
from database.repositories.batch_repository import BatchRepository
from database.repositories.customer_repository import CustomerRepository
from database.schema import initialize_schema
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.sales_service import SalesService
from ui.pages.backend_pages import InventoryPage
from ui.pages.dashboard_page import DashboardPage


@pytest.fixture
def database(tmp_path):
    connection = sqlite3.connect(tmp_path / "test.db")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    sqlite_manager.database_connection = connection
    initialize_schema(connection)
    connection.commit()
    yield connection
    sqlite_manager.close_database_connection()


def test_firebase_project_config_matches_new_web_app():
    from firebase.firebase_config import (
        FIREBASE_APP_ID,
        FIREBASE_AUTH_DOMAIN,
        FIREBASE_CONFIG,
        FIREBASE_FIRESTORE_BASE_URL,
        FIREBASE_PROJECT_ID,
        FIREBASE_STORAGE_BUCKET,
    )

    assert FIREBASE_CONFIG["apiKey"] == "AIzaSyDGsPLDOoA7eMS4eA-LVcbXPpzYDJ2beIo"
    assert FIREBASE_AUTH_DOMAIN == "medistock-8217.firebaseapp.com"
    assert FIREBASE_PROJECT_ID == "medistock-8217"
    assert FIREBASE_STORAGE_BUCKET == "medistock-8217.firebasestorage.app"
    assert FIREBASE_APP_ID == "1:128228770635:web:7b4800e03530b997cedece"
    assert "medistock-8217" in FIREBASE_FIRESTORE_BASE_URL


def add_medicine_with_batch(database, quantity=10, expiry=None):
    medicine_id = MedicineService().add_medicine(
        "Test Medicine",
        category="Tablet",
        manufacturer="Test Pharma",
        minimum_stock=3,
    )
    batch_id = BatchRepository().add_batch(
        medicine_id=medicine_id,
        batch_number="BATCH-001",
        expiry_date=(expiry or date.today() + timedelta(days=365)).isoformat(),
        purchase_price=4.0,
        selling_price=6.0,
        quantity=quantity,
    )
    return medicine_id, batch_id


def test_medicine_and_batch_creation(database):
    medicine_id, batch_id = add_medicine_with_batch(database)

    medicine = MedicineService().get_medicine_by_id(medicine_id)
    batch = BatchRepository().get_batch_by_id(batch_id)

    assert medicine["medicine_name"] == "Test Medicine"
    assert batch["quantity"] == 10
    assert batch["selling_price"] == 6.0


def test_inventory_reports_available_stock(database):
    medicine_id, _ = add_medicine_with_batch(database, quantity=10)

    inventory = next(
        row
        for row in InventoryService().get_all_inventory()
        if row["medicine_id"] == medicine_id
    )

    assert inventory["available_stock"] == 10
    assert inventory["minimum_stock"] == 3


def test_sale_deducts_stock(database):
    _, batch_id = add_medicine_with_batch(database, quantity=10)

    sale = SalesService().create_sale(
        [{"batch_id": batch_id, "quantity": 2}],
        payment_type="cash",
    )

    batch = BatchRepository().get_batch_by_id(batch_id)
    assert sale["total_amount"] == 12.0
    assert batch["quantity"] == 8


def test_window_has_all_application_pages(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.main_window import MainWindow

    window = MainWindow()
    assert set(window.pages) == {
        "dashboard",
        "inventory",
        "sales",
        "customers",
        "credit",
        "analytics",
        "reports",
        "settings",
    }
    assert window.current_page == "dashboard"
    for page_name in window.pages:
        window.switch_page(page_name)
        assert window.current_page == page_name
        assert window.content_container.property("inventoryMode") == (
            page_name == "inventory"
        )
        page = window.pages[page_name]
        if page_name == "dashboard":
            assert page.objectName() == "dashboardPage"
            assert len(page.metric_cards) == 4
        elif page_name == "inventory":
            assert page.objectName() == "inventoryPage"
        else:
            assert page.objectName() == "workspacePage"
            assert page.findChildren(QFrame, "workspacePanel")
    window.close()
    app.processEvents()


def test_dark_button_contrast_and_cursor_pulse(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.main_window import MainWindow
    from ui.styles import apply_application_theme

    apply_application_theme(app, "dark", "sage", "comfortable")
    window = MainWindow()
    stylesheet = app.styleSheet()
    assert "color: #08251F;" in stylesheet
    assert window.cursor_glow.testAttribute(Qt.WA_TransparentForMouseEvents)

    window.show()
    app.processEvents()
    assert window.cursor_glow._timer.isActive()
    window.cursor_glow._pulse_at(QPoint(42, 36))
    assert window.cursor_glow._position == QPoint(42, 36)
    image = QImage(
        window.cursor_glow.size(),
        QImage.Format_ARGB32_Premultiplied,
    )
    image.fill(Qt.transparent)
    window.cursor_glow.render(image)
    assert any(
        image.pixelColor(x, y).alpha()
        for x in range(25, 60)
        for y in range(19, 54)
    )
    window.close()
    app.processEvents()


def test_dashboard_has_reference_layout_and_live_sale_data(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    _, batch_id = add_medicine_with_batch(database)
    customer_id = CustomerRepository().add_customer("Sample Customer")
    SalesService().create_sale(
        [{"batch_id": batch_id, "quantity": 2}],
        payment_type="cash",
        customer_id=customer_id,
    )

    dashboard = DashboardPage()

    assert len(dashboard.metric_cards) == 4
    assert dashboard.stock_donut.healthy_percent == 100
    assert dashboard.month_sales_value.text() == "1"
    assert dashboard.transaction_table.rowCount() == 1
    assert dashboard.transaction_table.item(0, 2).text() == "Sample Customer"
    assert len(dashboard.activity_labels) == 1
    assert "Sale #0001" in dashboard.activity_labels[0].text()

    dashboard.close()
    app.processEvents()


def test_inventory_redesign_filters_and_displays_batch_intelligence(
    database, monkeypatch
):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    medicine_id, _ = add_medicine_with_batch(database)

    page = InventoryPage()

    assert page.metric_values["active"].text() == "1"
    assert list(page.medicine_cards) == [medicine_id]
    assert page.detail_values["batch"][0].text() == "BATCH-001"

    page.low_stock_filter.setChecked(True)
    assert page.visible_rows == []
    page.low_stock_filter.setChecked(False)
    page.search.setText("BATCH-001")
    assert [row["medicine_id"] for row in page.visible_rows] == [medicine_id]

    page.close()
    app.processEvents()
=======
import sqlite3
from datetime import date, timedelta

import pytest
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication, QFrame

import database.sqlite_manager as sqlite_manager
from database.repositories.batch_repository import BatchRepository
from database.repositories.customer_repository import CustomerRepository
from database.schema import initialize_schema
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.sales_service import SalesService
from ui.pages.backend_pages import InventoryPage
from ui.pages.dashboard_page import DashboardPage


@pytest.fixture
def database(tmp_path):
    connection = sqlite3.connect(tmp_path / "test.db")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    sqlite_manager.database_connection = connection
    initialize_schema(connection)
    connection.commit()
    yield connection
    sqlite_manager.close_database_connection()


def test_firebase_project_config_matches_new_web_app():
    from firebase.firebase_config import (
        FIREBASE_APP_ID,
        FIREBASE_AUTH_DOMAIN,
        FIREBASE_CONFIG,
        FIREBASE_FIRESTORE_BASE_URL,
        FIREBASE_PROJECT_ID,
        FIREBASE_STORAGE_BUCKET,
    )

    assert FIREBASE_CONFIG["apiKey"] == "AIzaSyDGsPLDOoA7eMS4eA-LVcbXPpzYDJ2beIo"
    assert FIREBASE_AUTH_DOMAIN == "medistock-8217.firebaseapp.com"
    assert FIREBASE_PROJECT_ID == "medistock-8217"
    assert FIREBASE_STORAGE_BUCKET == "medistock-8217.firebasestorage.app"
    assert FIREBASE_APP_ID == "1:128228770635:web:7b4800e03530b997cedece"
    assert "medistock-8217" in FIREBASE_FIRESTORE_BASE_URL


def add_medicine_with_batch(database, quantity=10, expiry=None):
    medicine_id = MedicineService().add_medicine(
        "Test Medicine",
        category="Tablet",
        manufacturer="Test Pharma",
        minimum_stock=3,
    )
    batch_id = BatchRepository().add_batch(
        medicine_id=medicine_id,
        batch_number="BATCH-001",
        expiry_date=(expiry or date.today() + timedelta(days=365)).isoformat(),
        purchase_price=4.0,
        selling_price=6.0,
        quantity=quantity,
    )
    return medicine_id, batch_id


def test_medicine_and_batch_creation(database):
    medicine_id, batch_id = add_medicine_with_batch(database)

    medicine = MedicineService().get_medicine_by_id(medicine_id)
    batch = BatchRepository().get_batch_by_id(batch_id)

    assert medicine["medicine_name"] == "Test Medicine"
    assert batch["quantity"] == 10
    assert batch["selling_price"] == 6.0


def test_inventory_reports_available_stock(database):
    medicine_id, _ = add_medicine_with_batch(database, quantity=10)

    inventory = next(
        row
        for row in InventoryService().get_all_inventory()
        if row["medicine_id"] == medicine_id
    )

    assert inventory["available_stock"] == 10
    assert inventory["minimum_stock"] == 3


def test_sale_deducts_stock(database):
    _, batch_id = add_medicine_with_batch(database, quantity=10)

    sale = SalesService().create_sale(
        [{"batch_id": batch_id, "quantity": 2}],
        payment_type="cash",
    )

    batch = BatchRepository().get_batch_by_id(batch_id)
    assert sale["total_amount"] == 12.0
    assert batch["quantity"] == 8


def test_window_has_all_application_pages(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.main_window import MainWindow

    window = MainWindow()
    assert set(window.pages) == {
        "dashboard",
        "inventory",
        "sales",
        "customers",
        "credit",
        "analytics",
        "reports",
        "settings",
    }
    assert window.current_page == "dashboard"
    for page_name in window.pages:
        window.switch_page(page_name)
        assert window.current_page == page_name
        assert window.content_container.property("inventoryMode") == (
            page_name == "inventory"
        )
        page = window.pages[page_name]
        if page_name == "dashboard":
            assert page.objectName() == "dashboardPage"
            assert len(page.metric_cards) == 4
        elif page_name == "inventory":
            assert page.objectName() == "inventoryPage"
        else:
            assert page.objectName() == "workspacePage"
            assert page.findChildren(QFrame, "workspacePanel")
    window.close()
    app.processEvents()


def test_dark_button_contrast_and_cursor_pulse(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.main_window import MainWindow
    from ui.styles import apply_application_theme

    apply_application_theme(app, "dark", "sage", "comfortable")
    window = MainWindow()
    stylesheet = app.styleSheet()
    assert "color: #08251F;" in stylesheet
    assert window.cursor_glow.testAttribute(Qt.WA_TransparentForMouseEvents)

    window.show()
    app.processEvents()
    assert window.cursor_glow._timer.isActive()
    window.cursor_glow._pulse_at(QPoint(42, 36))
    assert window.cursor_glow._position == QPoint(42, 36)
    image = QImage(
        window.cursor_glow.size(),
        QImage.Format_ARGB32_Premultiplied,
    )
    image.fill(Qt.transparent)
    window.cursor_glow.render(image)
    assert any(
        image.pixelColor(x, y).alpha()
        for x in range(25, 60)
        for y in range(19, 54)
    )
    window.close()
    app.processEvents()


def test_dashboard_has_reference_layout_and_live_sale_data(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    _, batch_id = add_medicine_with_batch(database)
    customer_id = CustomerRepository().add_customer("Sample Customer")
    SalesService().create_sale(
        [{"batch_id": batch_id, "quantity": 2}],
        payment_type="cash",
        customer_id=customer_id,
    )

    dashboard = DashboardPage()

    assert len(dashboard.metric_cards) == 4
    assert dashboard.stock_donut.healthy_percent == 100
    assert dashboard.month_sales_value.text() == "1"
    assert dashboard.transaction_table.rowCount() == 1
    assert dashboard.transaction_table.item(0, 2).text() == "Sample Customer"
    assert len(dashboard.activity_labels) == 1
    assert "Sale #0001" in dashboard.activity_labels[0].text()

    dashboard.close()
    app.processEvents()


def test_inventory_redesign_filters_and_displays_batch_intelligence(
    database, monkeypatch
):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    medicine_id, _ = add_medicine_with_batch(database)

    page = InventoryPage()

    assert page.metric_values["active"].text() == "1"
    assert list(page.medicine_cards) == [medicine_id]
    assert page.detail_values["batch"][0].text() == "BATCH-001"

    page.low_stock_filter.setChecked(True)
    assert page.visible_rows == []
    page.low_stock_filter.setChecked(False)
    page.search.setText("BATCH-001")
    assert [row["medicine_id"] for row in page.visible_rows] == [medicine_id]

    page.close()
    app.processEvents()
>>>>>>> Stashed changes
