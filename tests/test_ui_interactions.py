import sqlite3
from datetime import date, timedelta

import pytest
from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt5.QtGui import QImage, QMouseEvent
from PyQt5.QtWidgets import QApplication

import database.sqlite_manager as sqlite_manager
from database.repositories.batch_repository import BatchRepository
from database.repositories.customer_repository import CustomerRepository
from database.schema import initialize_schema
from reports.csv_export import export_rows
from reports.pdf_export import export_table
from services.medicine_service import MedicineService
from services.sales_service import SalesService
from ui.components.animations import IOSToggleSwitch, InteractiveCard
from ui.main_window import MainWindow
from ui.styles import ACCENTS, THEMES, apply_application_theme


@pytest.fixture
def database(tmp_path):
    connection = sqlite3.connect(tmp_path / "ui_test.db")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    sqlite_manager.database_connection = connection
    initialize_schema(connection)
    connection.commit()
    yield connection
    sqlite_manager.close_database_connection()


def _seed_sample_data():
    medicine_id = MedicineService().add_medicine(
        "Amoxicillin 500mg",
        category="Capsule",
        manufacturer="MediCare",
        minimum_stock=20,
    )
    batch_id = BatchRepository().add_batch(
        medicine_id=medicine_id,
        batch_number="AMX-2026",
        expiry_date=(date.today() + timedelta(days=180)).isoformat(),
        purchase_price=5.0,
        selling_price=9.0,
        quantity=15,
    )
    customer_id = CustomerRepository().add_customer("Aarav Clinic", phone="9998887776")
    SalesService().create_sale(
        [{"batch_id": batch_id, "quantity": 3}],
        payment_type="cash",
        customer_id=customer_id,
    )
    return medicine_id, batch_id


def test_cursor_glow_trail_and_click_ripple(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    window = MainWindow()
    window.show()
    app.processEvents()

    glow = window.cursor_glow
    glow._pulse_at(QPoint(40, 40))
    glow._pulse_at(QPoint(68, 52))
    glow._add_ripple(QPoint(68, 52))

    assert len(glow._trail) >= 2
    assert len(glow._ripples) == 1

    image = QImage(glow.size(), QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    glow.render(image)
    assert any(
        image.pixelColor(x, y).alpha() > 0
        for x in range(30, 85)
        for y in range(30, 75)
    )

    window.close()
    app.processEvents()


def test_smooth_page_transitions_and_dashboard_navigation(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    _seed_sample_data()

    window = MainWindow()
    window.show()
    app.processEvents()

    dashboard = window.pages["dashboard"]
    # Click Low Stock metric card -> navigates to Inventory with low_stock filter active
    dashboard.metric_cards[2].clicked.emit()
    app.processEvents()
    assert window.current_page == "inventory"
    assert window.pages["inventory"].low_stock_filter.isChecked()

    # Click Expired/Expiring card -> switches filter cleanly
    dashboard.metric_cards[3].clicked.emit()
    app.processEvents()
    assert not window.pages["inventory"].low_stock_filter.isChecked()
    assert window.pages["inventory"].expiry_filter.isChecked()

    # Cycle through every page while visible to exercise SmoothStackedWidget + Sidebar pill
    for name in ("sales", "customers", "credit", "analytics", "reports", "settings", "dashboard"):
        window.switch_page(name)
        app.processEvents()
        assert window.current_page == name
        assert window.sidebar._pill.isVisible()

    window.close()
    app.processEvents()


def test_dashboard_charts_hover_and_paint(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    _seed_sample_data()

    window = MainWindow()
    window.show()
    app.processEvents()

    dashboard = window.pages["dashboard"]
    chart = dashboard.sales_chart
    chart.resize(460, 220)
    move_event = QMouseEvent(
        QEvent.MouseMove,
        QPointF(chart.width() * 0.75, chart.height() * 0.5),
        Qt.NoButton,
        Qt.NoButton,
        Qt.NoModifier,
    )
    chart.mouseMoveEvent(move_event)
    assert chart._hover_index >= 0

    chart_img = QImage(chart.size(), QImage.Format_ARGB32_Premultiplied)
    chart_img.fill(Qt.transparent)
    chart.render(chart_img)

    donut = dashboard.stock_donut
    donut.resize(220, 220)
    donut_img = QImage(donut.size(), QImage.Format_ARGB32_Premultiplied)
    donut_img.fill(Qt.transparent)
    donut.render(donut_img)

    window.close()
    app.processEvents()


def test_toast_ios_toggle_and_all_themes(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    _seed_sample_data()

    window = MainWindow()
    window.show()
    app.processEvents()

    window.show_toast("Sale #0001 completed", kind="success")
    assert window.toast.banner.isVisible()
    window.toast.banner.dismiss()

    toggle = IOSToggleSwitch("Alerts")
    assert not toggle.isChecked()
    toggle.setChecked(True)
    assert toggle.isChecked()

    card = InteractiveCard(clickable=True)
    clicked_count = []
    card.clicked.connect(lambda: clicked_count.append(1))
    card.set_hover_progress(0.8)
    assert card.hoverProgress == pytest.approx(0.8)

    settings_page = window.pages["settings"]
    for theme in THEMES:
        for accent in ACCENTS:
            settings_page.theme.setCurrentIndex(settings_page.theme.findData(theme))
            settings_page.accent.setCurrentIndex(settings_page.accent.findData(accent))
            app.processEvents()
            assert app.property("medistock_theme") == theme
            assert app.property("medistock_accent_name") == accent

    window.close()
    app.processEvents()


def test_reports_csv_and_pdf_export(tmp_path, database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    csv_file = tmp_path / "report.csv"
    pdf_file = tmp_path / "report.pdf"
    headers = ["Type", "Medicine", "Details", "Action"]
    rows = [("Restock", "Amoxicillin 500mg", "12 available; min 20", "Order 20")]

    export_rows(csv_file, headers, rows)
    export_table(pdf_file, "MediStock Test Report", headers, rows)

    assert csv_file.exists() and csv_file.stat().st_size > 0
    assert pdf_file.exists() and pdf_file.stat().st_size > 0


def test_sales_cart_reconciliation_and_nudge(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    _, batch_id = _seed_sample_data()

    window = MainWindow()
    sales_page = window.pages["sales"]
    sales_page.refresh_sources()
    sales_page.quantity.setValue(4)
    sales_page.add_item()
    assert len(sales_page.cart) == 1
    assert sales_page.cart[0]["quantity"] == 4

    sales_page.grid.selectRow(0)
    sales_page._nudge_quantity(1)
    assert sales_page.cart[0]["quantity"] == 5

    # Simulate stock reduced externally (12 -> 2); refresh_sources must clamp cart cleanly
    BatchRepository().deduct_stock(batch_id, 10)
    sales_page.refresh_sources()
    assert sales_page.cart[0]["quantity"] == 2

    window.close()
    app.processEvents()


def test_inventory_cards_do_not_overlap_and_quick_filter_works(database, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    m1, _ = _seed_sample_data()
    m2 = MedicineService().add_medicine("Paracetamol 650mg", "Tablet", "HealthPlus", minimum_stock=5)
    BatchRepository().add_batch(
        m2, "PCM-99", (date.today() + timedelta(days=90)).isoformat(), 2.0, 4.0, 40
    )

    window = MainWindow()
    window.resize(1280, 820)
    window.show()
    window.switch_page("inventory")
    window.page_stack._anim.stop()
    window.page_stack._on_finished()
    app.processEvents()
    app.processEvents()

    inv = window.pages["inventory"]
    geos = [inv.medicine_cards[mid].geometry() for mid in inv.medicine_cards]
    assert len(geos) == 2
    assert geos[0].bottom() < geos[1].top()

    inv.apply_quick_filter("low_stock")
    assert [row["medicine_id"] for row in inv.visible_rows] == [m1]
    inv.apply_quick_filter("all")
    assert len(inv.visible_rows) == 2

    window.close()
    app.processEvents()
