import sqlite3
import os
from datetime import date, timedelta

import pytest
from PyQt5.QtWidgets import QApplication, QMessageBox

import database.sqlite_manager as sqlite_manager
from database.schema import initialize_schema
from database.repositories.batch_repository import BatchRepository
from database.repositories.customer_repository import CustomerRepository
from services.credit_service import CreditService
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.sales_service import SalesService
from ui.pages.backend_pages import (
    AnalyticsPage,
    ReportsPage,
    SalesPage,
    _base_unit_price,
    _quantity_label,
)
from ui.styles import apply_application_theme, get_application_stylesheet


@pytest.fixture(scope="session")
def qt_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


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


def test_packaging_details_are_saved_and_used_by_inventory(database):
    medicine_id = MedicineService().add_medicine(
        "Packaging Test",
        unit_name="tablet",
        pack_name="sheet",
        units_per_pack=15,
    )
    BatchRepository().add_batch(
        medicine_id=medicine_id,
        batch_number="SHEET-001",
        expiry_date=(date.today() + timedelta(days=365)).isoformat(),
        purchase_price=2.0,
        selling_price=3.0,
        quantity=30,
    )

    medicine = MedicineService().get_medicine_by_id(medicine_id)
    inventory = next(
        row for row in InventoryService().get_all_inventory()
        if row["medicine_id"] == medicine_id
    )

    assert medicine["units_per_pack"] == 15
    assert medicine["pack_name"] == "sheet"
    assert inventory["total_stock"] == 30
    assert inventory["unit_name"] == "tablet"


def test_schema_migration_adds_packaging_defaults(tmp_path):
    connection = sqlite3.connect(tmp_path / "legacy.db")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE medicines (
            medicine_id INTEGER PRIMARY KEY AUTOINCREMENT,
            medicine_name TEXT NOT NULL,
            category TEXT,
            manufacturer TEXT,
            description TEXT,
            minimum_stock INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        "INSERT INTO medicines (medicine_name) VALUES ('Legacy medicine')"
    )
    connection.commit()
    sqlite_manager.database_connection = connection

    initialize_schema(connection)
    medicine = connection.execute(
        "SELECT unit_name, pack_name, units_per_pack FROM medicines"
    ).fetchone()

    assert tuple(medicine) == ("unit", "pack", 1)
    sqlite_manager.close_database_connection()


def test_pack_and_unit_display_and_price_conversion():
    assert _quantity_label(31, "tablet", "sheet", 15) == (
        "2 sheets + 1 tablet (31 tablets)"
    )
    assert _base_unit_price(30.0, "pack", 15) == 2.0
    assert _base_unit_price(2.0, "unit", 15) == 2.0


def test_sales_pack_quantity_converts_to_smallest_units(database, qt_app):
    medicine_id = MedicineService().add_medicine(
        "Sales Pack Test",
        unit_name="tablet",
        pack_name="sheet",
        units_per_pack=15,
    )
    BatchRepository().add_batch(
        medicine_id=medicine_id,
        batch_number="SALES-001",
        expiry_date=(date.today() + timedelta(days=365)).isoformat(),
        purchase_price=1.0,
        selling_price=2.0,
        quantity=30,
    )
    page = SalesPage()
    page.quantity_basis.setCurrentIndex(1)
    page.quantity.setValue(1)
    page.add_item()

    assert page.cart[0]["quantity"] == 15
    assert page.add_to_cart_button.text() == "Add to cart"
    page.close()


def test_sales_explains_empty_stock_and_disables_cart_action(database, qt_app):
    page = SalesPage()

    assert page.batch.currentData() is None
    assert not page.add_to_cart_button.isEnabled()
    assert "Add a medicine and its batch quantity and prices in Inventory" in page.stock_notice.text()
    assert not page.add_stock_button.isHidden()
    page.close()


def test_customer_can_be_selected_and_attached_to_cash_sale(database, qt_app, monkeypatch):
    add_medicine_with_batch(database)
    customer_id = CustomerRepository().add_customer("Walk-in Customer")
    page = SalesPage()

    assert page.payment.currentText() == "cash"
    assert page.customer.isEnabled()
    page.customer.setCurrentIndex(page.customer.findData(customer_id))
    page.add_item()
    monkeypatch.setattr(QMessageBox, "information", lambda *args: QMessageBox.Ok)
    page.complete_sale()

    sale = SalesService().get_all_sales()[0]
    assert sale["payment_type"] == "cash"
    assert sale["customer_id"] == customer_id
    page.close()


def test_light_dark_accent_and_density_themes(qt_app):
    dark_sheet = get_application_stylesheet("dark", "sage", "comfortable")
    light_sheet = get_application_stylesheet("light", "blue", "compact")

    assert "#171D23" in dark_sheet
    assert "#D5DDD8" in light_sheet
    assert "#FFFFFF" not in light_sheet
    assert "padding: 5px 8px" in light_sheet

    apply_application_theme(qt_app, "light", "blue", "compact")
    assert qt_app.property("medistock_theme") == "light"
    assert qt_app.property("medistock_accent_name") == "blue"
    assert qt_app.property("medistock_density") == "compact"
    apply_application_theme(qt_app, "dark", "sage", "comfortable")


def test_reports_generate_live_data_and_export_empty_results(
    database, qt_app, tmp_path, monkeypatch
):
    page = ReportsPage()

    assert page.report_rows == []
    assert "no expiry or restock alerts" in page.summary.text().lower()

    monkeypatch.setattr(
        "ui.pages.backend_pages.QFileDialog.getSaveFileName",
        lambda *args: (str(tmp_path / "empty_report"), ""),
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *args: QMessageBox.Ok)

    page.export_csv()
    csv_path = tmp_path / "empty_report.csv"
    assert csv_path.exists()
    assert csv_path.read_text(encoding="utf-8-sig").strip() == "Type,Medicine,Details,Action"

    page.export_pdf()
    pdf_path = tmp_path / "empty_report.pdf"
    assert pdf_path.read_bytes().startswith(b"%PDF")
    page.close()


def test_generate_report_includes_current_expiry_and_restock_alerts(
    database, qt_app
):
    add_medicine_with_batch(
        database,
        quantity=1,
        expiry=date.today() - timedelta(days=1),
    )
    page = ReportsPage()

    page.generate_button.click()

    categories = {row[0] for row in page.report_rows}
    assert categories == {"Expired", "Restock"}
    assert "2 findings" in page.summary.text()
    page.close()


def test_analytics_renders_glassy_metric_cards(database, qt_app):
    page = AnalyticsPage()
    assert len(page.metric_cards) == 10
    assert page.metric_cards[0].objectName() == "analyticsMetricCard"
    page.close()


def test_cash_sale_deducts_stock(database):
    _, batch_id = add_medicine_with_batch(database, quantity=5)

    result = SalesService().create_sale(
        [{"batch_id": batch_id, "quantity": 2}],
        payment_type="cash",
    )

    assert result["total_amount"] == 12.0
    assert BatchRepository().get_batch_by_id(batch_id)["quantity"] == 3


def test_expired_batch_cannot_be_sold(database):
    _, batch_id = add_medicine_with_batch(
        database,
        expiry=date.today() - timedelta(days=1),
    )

    with pytest.raises(ValueError, match="expired"):
        SalesService().create_sale(
            [{"batch_id": batch_id, "quantity": 1}],
            payment_type="cash",
        )


def test_credit_sale_and_partial_payment(database):
    _, batch_id = add_medicine_with_batch(database)
    customer_id = CustomerRepository().add_customer("Test Customer", "9999999999")

    sale = SalesService().create_sale(
        [{"batch_id": batch_id, "quantity": 2}],
        payment_type="credit",
        customer_id=customer_id,
        credit_due_date=(date.today() + timedelta(days=30)).isoformat(),
    )

    credit_id = sale["credit_id"]
    credit = CreditService().get_credit_by_id(credit_id)
    assert credit["pending_amount"] == 12.0

    CreditService().record_payment(credit_id, 5.0, "cash")
    updated = CreditService().get_credit_by_id(credit_id)
    assert updated["paid_amount"] == 5.0
    assert updated["pending_amount"] == 7.0
    assert updated["status"] == "partial"
