"""Automated tests for Fast-Moving / Slow-Moving Medicines Analytics."""

from datetime import date, timedelta

import pytest
from PyQt5.QtWidgets import QApplication

import database.sqlite_manager as sqlite_manager
from analytics.product_movement_analytics import (
    STATUS_FAST,
    STATUS_MODERATE,
    STATUS_NO_SALES,
    STATUS_SLOW,
    SUGGEST_INSUFFICIENT,
    SUGGEST_NO_STOCK,
    SUGGEST_REPLENISH,
    SUGGEST_SUFFICIENT,
    analyze_product_movement,
    classify_movement,
    compute_replenishment_suggestion,
    compute_stock_coverage_days,
)
from config.constants import GUEST_UID
from database.repositories.batch_repository import BatchRepository
from database.repositories.medicine_repository import MedicineRepository
from database.schema import initialize_schema
from services.sales_service import SalesService


@pytest.fixture
def mv_db(tmp_path):
    db_path = tmp_path / "movement.db"
    conn = sqlite_manager.open_workspace_database(db_path, workspace_uid=GUEST_UID)
    initialize_schema(conn, workspace_uid=GUEST_UID)
    try:
        yield db_path
    finally:
        sqlite_manager.close_database_connection()


def _record_sale_on(batch_id, qty, sale_date_iso):
    sale = SalesService().create_sale([{"batch_id": batch_id, "quantity": qty}], payment_type="cash")
    sqlite_manager.execute_query(
        "UPDATE sales SET sale_date = ? WHERE sale_id = ?",
        (f"{sale_date_iso} 12:00:00", sale["sale_id"]),
    )
    return sale["sale_id"]


def test_empty_database_handling(mv_db):
    res = analyze_product_movement(preset="30d")
    assert res["summary"]["total_medicines"] == 0
    assert res["summary"]["total_units_sold"] == 0
    assert res["items"] == []
    assert res["top_selling"] == []
    assert res["top_slow_moving"] == []
    assert res["increasing_medicines"] == []
    assert res["declining_medicines"] == []
    assert len(res["sales_trend"]) == 30


def test_classification_and_velocity_and_no_sales_data(mv_db):
    today = date.today()
    med_repo = MedicineRepository()
    batch_repo = BatchRepository()
    future = (today + timedelta(days=180)).isoformat()

    m_fast = med_repo.add_medicine("Paracetamol 500mg", "Analgesic", minimum_stock=20)
    b_fast = batch_repo.add_batch(m_fast, "FAST-1", future, 1.0, 2.0, 100)
    _record_sale_on(b_fast, 30, (today - timedelta(days=2)).isoformat())  # 30 / 10 days = 3.0 u/d

    m_mod = med_repo.add_medicine("Cetirizine 10mg", "Antihistamine", minimum_stock=5)
    b_mod = batch_repo.add_batch(m_mod, "MOD-1", future, 1.0, 3.0, 60)
    _record_sale_on(b_mod, 10, (today - timedelta(days=1)).isoformat())  # 10 / 10 days = 1.0 u/d

    m_slow = med_repo.add_medicine("Vitamin D3", "Supplement", minimum_stock=5)
    b_slow = batch_repo.add_batch(m_slow, "SLOW-1", future, 4.0, 8.0, 50)
    _record_sale_on(b_slow, 2, (today - timedelta(days=3)).isoformat())  # 2 / 10 days = 0.2 u/d

    m_none = med_repo.add_medicine("Rare Syrup", "Other", minimum_stock=5)
    batch_repo.add_batch(m_none, "NONE-1", future, 10.0, 20.0, 15)

    res = analyze_product_movement(
        preset="custom",
        start_date=(today - timedelta(days=9)).isoformat(),
        end_date=today.isoformat(),
        fast_threshold=2.0,
        moderate_threshold=0.5,
        replenish_days=14,
        today=today,
    )
    by_name = {it["medicine_name"]: it for it in res["items"]}

    assert res["summary"]["fast_count"] == 1
    assert res["summary"]["moderate_count"] == 1
    assert res["summary"]["slow_count"] == 1
    assert res["summary"]["no_sales_count"] == 1
    assert res["summary"]["total_units_sold"] == 42

    assert by_name["Paracetamol 500mg"]["movement_status"] == STATUS_FAST
    assert by_name["Paracetamol 500mg"]["avg_daily_sales"] == 3.0

    assert by_name["Cetirizine 10mg"]["movement_status"] == STATUS_MODERATE
    assert by_name["Cetirizine 10mg"]["avg_daily_sales"] == 1.0

    assert by_name["Vitamin D3"]["movement_status"] == STATUS_SLOW
    assert by_name["Vitamin D3"]["avg_daily_sales"] == 0.2

    # Zero-sale item must be "No Sales Data", NOT "Slow-Moving"
    assert by_name["Rare Syrup"]["movement_status"] == STATUS_NO_SALES
    assert by_name["Rare Syrup"]["estimated_stock_days"] is None
    assert by_name["Rare Syrup"]["replenishment_status"] == SUGGEST_INSUFFICIENT
    assert [it["medicine_name"] for it in res["top_slow_moving"]] == ["Vitamin D3"]


def test_date_range_filtering_and_trends(mv_db):
    today = date.today()
    future = (today + timedelta(days=120)).isoformat()
    med_id = MedicineRepository().add_medicine("Amoxicillin 250mg", "Antibiotic", minimum_stock=10)
    batch_id = BatchRepository().add_batch(med_id, "AMX-1", future, 2.0, 5.0, 100)

    # Current 7-day window: 14 units
    _record_sale_on(batch_id, 14, (today - timedelta(days=1)).isoformat())
    # Previous 7-day window: 7 units
    _record_sale_on(batch_id, 7, (today - timedelta(days=10)).isoformat())

    res_7 = analyze_product_movement(preset="7d", fast_threshold=2.0, moderate_threshold=0.5, today=today)
    it7 = res_7["items"][0]
    assert it7["units_sold"] == 14
    assert it7["previous_units_sold"] == 7
    assert it7["trend_delta"] == 7
    assert it7["trend"] == "increasing"
    assert it7["avg_daily_sales"] == 2.0
    assert res_7["increasing_medicines"][0]["medicine_name"] == "Amoxicillin 250mg"

    # 30-day window includes both sales -> 21 units
    res_30 = analyze_product_movement(preset="30d", fast_threshold=2.0, moderate_threshold=0.5, today=today)
    assert res_30["items"][0]["units_sold"] == 21

    # Invalid custom range raises ValueError
    with pytest.raises(ValueError, match="Start date"):
        analyze_product_movement(preset="custom", start_date="2026-12-20", end_date="2026-12-10")


def test_expired_stock_excluded_and_replenishment_suggestions(mv_db):
    today = date.today()
    future = (today + timedelta(days=90)).isoformat()
    past = (today - timedelta(days=5)).isoformat()
    med_repo = MedicineRepository()
    batch_repo = BatchRepository()

    # Medicine with 50 EXPIRED units and only 5 SELLABLE units
    med_id = med_repo.add_medicine("Azithromycin 500mg", "Antibiotic", minimum_stock=10)
    batch_repo.add_batch(med_id, "AZM-EXP", past, 5.0, 10.0, 50)
    b_live = batch_repo.add_batch(med_id, "AZM-LIVE", future, 5.0, 10.0, 15)
    _record_sale_on(b_live, 10, today.isoformat())  # leaves 5 sellable

    # Medicine with ONLY expired stock -> sellable must be 0 ("No Current Stock")
    med_exp_only = med_repo.add_medicine("Old Tonic", "Syrup", minimum_stock=5)
    batch_repo.add_batch(med_exp_only, "TON-EXP", past, 10.0, 20.0, 20)

    # Medicine with high sellable stock & moderate sales -> Stock Sufficient
    med_ok = med_repo.add_medicine("ORS Sachet", "Hydration", minimum_stock=5)
    b_ok = batch_repo.add_batch(med_ok, "ORS-1", future, 2.0, 5.0, 110)
    _record_sale_on(b_ok, 10, today.isoformat())  # leaves 100 sellable, 1.0 u/d => 100 days

    before_qty = batch_repo.get_batch_by_id(b_live)["quantity"]
    res = analyze_product_movement(
        preset="custom",
        start_date=(today - timedelta(days=9)).isoformat(),
        end_date=today.isoformat(),
        fast_threshold=2.0,
        moderate_threshold=0.5,
        replenish_days=14,
        today=today,
    )
    by_name = {it["medicine_name"]: it for it in res["items"]}

    azm = by_name["Azithromycin 500mg"]
    assert azm["current_stock"] == 5
    assert azm["expired_stock"] == 50
    assert azm["estimated_stock_days"] == 5.0  # 5 / (10/10) = 5.0 days
    assert azm["replenishment_status"] == SUGGEST_REPLENISH

    tonic = by_name["Old Tonic"]
    assert tonic["current_stock"] == 0
    assert tonic["expired_stock"] == 20
    assert tonic["replenishment_status"] == SUGGEST_NO_STOCK

    ors = by_name["ORS Sachet"]
    assert ors["current_stock"] == 100
    assert ors["estimated_stock_days"] == 100.0
    assert ors["replenishment_status"] == SUGGEST_SUFFICIENT

    # Analytics must NEVER mutate stock quantities or create POs
    assert batch_repo.get_batch_by_id(b_live)["quantity"] == before_qty
    po_count = sqlite_manager.fetch_one("SELECT COUNT(*) AS cnt FROM purchase_orders")["cnt"]
    assert po_count == 0


def test_threshold_and_helper_edge_cases():
    assert classify_movement(0, 0.0, 2.0, 0.5) == STATUS_NO_SALES
    assert classify_movement(20, 2.0, 2.0, 0.5) == STATUS_FAST
    assert classify_movement(5, 0.5, 2.0, 0.5) == STATUS_MODERATE
    assert classify_movement(1, 0.1, 2.0, 0.5) == STATUS_SLOW

    assert compute_stock_coverage_days(20, 0.0) is None
    assert compute_stock_coverage_days(0, 1.5) == 0.0
    assert compute_stock_coverage_days(25, 2.5) == 10.0

    assert compute_replenishment_suggestion(0, 10, STATUS_FAST, 0.0, 14) == SUGGEST_NO_STOCK
    assert compute_replenishment_suggestion(10, 10, STATUS_NO_SALES, None, 14) == SUGGEST_REPLENISH
    assert compute_replenishment_suggestion(30, 5, STATUS_NO_SALES, None, 14) == SUGGEST_INSUFFICIENT
    assert compute_replenishment_suggestion(20, 5, STATUS_FAST, 10.0, 14) == SUGGEST_REPLENISH
    assert compute_replenishment_suggestion(60, 5, STATUS_MODERATE, 60.0, 14) == SUGGEST_SUFFICIENT

    with pytest.raises(ValueError, match="greater than"):
        analyze_product_movement(fast_threshold=0.5, moderate_threshold=1.0)


def test_movement_ui_panel_charts_and_themes(mv_db, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.pages.movement_panel import ProductMovementPanel
    from ui.styles import apply_application_theme

    today = date.today()
    future = (today + timedelta(days=90)).isoformat()
    med_id = MedicineRepository().add_medicine("Ibuprofen 400mg", "Analgesic", minimum_stock=10)
    b_id = BatchRepository().add_batch(med_id, "IBU-1", future, 2.0, 5.0, 80)
    _record_sale_on(b_id, 20, today.isoformat())

    for theme, accent in (("dark", "sage"), ("light", "blue"), ("dark", "violet"), ("light", "amber")):
        apply_application_theme(app, theme, accent, "comfortable")
        panel = ProductMovementPanel()
        panel.resize(1020, 720)
        panel.show()
        app.processEvents()
        assert panel.main_table.columnCount() == 9
        assert panel.main_table.rowCount() == 1
        assert panel.dist_chart.grab().width() > 0
        assert panel.top_chart.grab().width() > 0
        assert panel.trend_chart.grab().width() > 0
        assert panel.coverage_chart.grab().width() > 0

        # Search filter narrows rows cleanly
        panel.search_input.setText("NoSuchMed")
        app.processEvents()
        assert panel.main_table.rowCount() == 0
        assert panel.empty_label.isVisibleTo(panel)
        panel.close()


def test_movement_panel_and_inventory_responsive_resize(mv_db, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.pages.backend_pages import InventoryPage
    from ui.pages.movement_panel import ProductMovementPanel

    today = date.today()
    future = (today + timedelta(days=90)).isoformat()
    med_id = MedicineRepository().add_medicine("ResizeTestMed 500mg", "Analgesic", minimum_stock=10)
    b_id = BatchRepository().add_batch(med_id, "RTM-1", future, 2.0, 5.0, 80)
    _record_sale_on(b_id, 15, today.isoformat())

    panel = ProductMovementPanel()
    panel.show()
    for w, h, expected_mode in (
        (1140, 900, (True, 4, 2, 3)),
        (900, 760, (False, 4, 2, 1)),
        (660, 1200, (False, 2, 1, 1)),
        (1140, 900, (True, 4, 2, 3)),
    ):
        panel.resize(w, h)
        app.processEvents()
        app.processEvents()
        assert panel._layout_mode == expected_mode
        for chart in (panel.dist_chart, panel.top_chart, panel.trend_chart, panel.coverage_chart):
            assert chart.height() >= chart.minimumHeight()
            assert chart.width() >= chart.minimumWidth()
        assert panel.main_table.height() >= panel.main_table.minimumHeight()
    panel.close()

    inv = InventoryPage()
    inv.show()
    for w, h, expected_inv_mode in (
        (1120, 800, (True, 5, 4, 4)),
        (760, 700, (False, 5, 2, 2)),
        (680, 700, (False, 3, 2, 2)),
        (1120, 800, (True, 5, 4, 4)),
    ):
        inv.resize(w, h)
        app.processEvents()
        app.processEvents()
        assert inv._responsive_mode == expected_inv_mode
        assert inv.summary.width() > 0
    inv.close()
