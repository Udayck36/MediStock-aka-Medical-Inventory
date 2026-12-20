"""Validation tests for theme-adaptive sidebar UI, instant theme switching, and animations."""

import time

from PyQt5.QtWidgets import QApplication

from config.constants import GUEST_UID, MODE_OFFLINE, MODE_ONLINE, SYNC_MODE_AUTO, SYNC_MODE_MANUAL
from ui.components.sidebar import Sidebar
from ui.components.toast import ToastBanner
from ui.styles import ACCENTS, THEMES, apply_application_theme, get_theme_palette


def test_sidebar_adapts_to_every_theme_accent_and_density(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])

    sidebar = Sidebar()
    sidebar.resize(232, 800)
    sidebar.set_active_page("dashboard")
    sidebar.show()
    app.processEvents()

    toast = ToastBanner(sidebar)

    for theme_name in THEMES:
        for accent_name in ACCENTS:
            for density in ("comfortable", "compact"):
                apply_application_theme(app, theme_name, accent_name, density)
                sidebar.set_density(density)
                sidebar.set_accent(app.property("medistock_accent"))
                sidebar.refresh_theme()
                toast.refresh_theme()
                app.processEvents()

                palette = get_theme_palette(theme_name, accent_name)
                # Confirm gliding pill uses active accent dynamically
                assert sidebar._pill._accent().name().lower() == palette["accent"].lower()
                # Confirm density adjusts nav button height
                expected_h = 32 if density == "compact" else 36
                assert sidebar.buttons["dashboard"].minimumHeight() == expected_h
                # Confirm sidebar never overrides global QSS with inline stylesheet
                assert sidebar.styleSheet() == ""
                # Confirm custom-painted widgets render cleanly without errors
                sidebar.grab()
                toast.show_message("Theme updated", kind="success", duration_ms=100)
                toast.grab()
                toast.dismiss()

    # Check active navigation gliding and vector icons across every page
    for page_name in ("dashboard", "inventory", "sales", "customers", "credit", "analytics", "reports", "settings"):
        sidebar.set_active_page(page_name)
        app.processEvents()
        assert sidebar.buttons[page_name].isChecked()
        sidebar.grab()

    sidebar.close()
    app.processEvents()


def test_sidebar_guest_vs_authenticated_sync_controls_and_flash(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    apply_application_theme(app, "dark", "sage", "comfortable")

    sidebar = Sidebar()
    sidebar.show()
    app.processEvents()

    # Guest mode: LOCAL MODE visible, cloud sync hidden
    sidebar.set_mode_state(MODE_OFFLINE, workspace_uid=GUEST_UID, authenticated=False)
    app.processEvents()
    assert sidebar.local_mode_badge.isVisibleTo(sidebar)
    assert "disabled" in sidebar.local_storage_label.text().lower()
    assert not sidebar.auth_sync_panel.isVisibleTo(sidebar)
    assert not sidebar.sync_now_button.isVisibleTo(sidebar)
    assert sidebar.avatar_badge.text() == "G"

    # Authenticated Manual mode: sync panel + Sync Now visible, avatar updated
    sidebar.set_mode_state(
        MODE_ONLINE,
        user_email="pharmacist@medistock.test",
        workspace_uid="uid-test-1",
        authenticated=True,
        operational_status="Authenticated Online",
        sync_state={
            "is_guest": False,
            "is_connected": True,
            "connectivity_checked": True,
            "sync_mode": SYNC_MODE_MANUAL,
            "pending_count": 3,
            "last_synced_at": "2026-12-19 00:15:00",
            "sync_status": "pending",
            "is_syncing": False,
        },
    )
    app.processEvents()
    assert not sidebar.local_mode_badge.isVisibleTo(sidebar)
    assert sidebar.auth_sync_panel.isVisibleTo(sidebar)
    assert sidebar.sync_now_button.isVisibleTo(sidebar)
    assert sidebar.pending_label.text() == "3 pending"
    assert sidebar.avatar_badge.text() == "P"
    assert "pharmacist@medistock.test" in sidebar.mode_account_label.text()

    # Toggle to Auto Sync emits signal and hides Sync Now button
    emitted = []
    sidebar.sync_mode_changed.connect(emitted.append)
    sidebar.auto_sync_button.click()
    assert emitted == [SYNC_MODE_AUTO]

    # Syncing progress bar + subtle flash feedback run cleanly
    sidebar.update_sync_panel({
        "is_guest": False,
        "is_connected": True,
        "connectivity_checked": True,
        "sync_mode": SYNC_MODE_AUTO,
        "pending_count": 2,
        "last_synced_at": "2026-12-19 00:15:00",
        "sync_status": "syncing",
        "is_syncing": True,
        "progress_done": 1,
        "progress_total": 2,
    })
    app.processEvents()
    assert sidebar.sync_progress_bar.isVisibleTo(sidebar)
    assert "1/2" in sidebar.sync_status_label.text()
    sidebar.flash_feedback("success")
    sidebar.grab()
    sidebar.flash_feedback("error")
    sidebar.grab()

    # Animations stop cleanly on hide
    sidebar.hide()
    app.processEvents()
    assert sidebar.sync_card._flash_alpha == 0.0
    assert sidebar.mode_toggle_button._hover_progress == 0.0
    sidebar.close()


def test_toast_close_button_stylesheet_has_no_parse_errors(monkeypatch):
    from PyQt5.QtCore import qInstallMessageHandler

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    messages = []
    prev_handler = qInstallMessageHandler(lambda _m, _c, msg: messages.append(msg))
    try:
        apply_application_theme(app, "dark", "sage", "comfortable")
        toast = ToastBanner(None)
        toast.show_message("Manual Sync enabled", kind="info", duration_ms=100)
        toast.show_message("Auto Sync enabled", kind="success", duration_ms=100)
        app.processEvents()
        assert "}}" not in toast._close_btn.styleSheet()
        assert not [m for m in messages if "could not parse stylesheet" in m.lower()]
        toast.close()
    finally:
        qInstallMessageHandler(prev_handler)


def test_sync_toggle_buttons_keep_full_height_on_click(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    apply_application_theme(app, "dark", "sage", "comfortable")
    sidebar = Sidebar()
    sidebar.set_mode_state(
        MODE_ONLINE,
        user_email="a@b.c",
        workspace_uid="u-size",
        authenticated=True,
        sync_state={
            "is_guest": False,
            "is_connected": True,
            "connectivity_checked": True,
            "sync_mode": SYNC_MODE_MANUAL,
            "pending_count": 1,
            "last_synced_at": None,
            "sync_status": "pending",
            "is_syncing": False,
        },
    )
    sidebar.resize(232, 680)
    sidebar.show()
    app.processEvents()

    for _ in range(3):
        sidebar.auto_sync_button.click()
        app.processEvents()
        assert sidebar.auto_sync_button.height() >= 24
        assert sidebar.manual_sync_button.height() >= 24
        sidebar.manual_sync_button.click()
        app.processEvents()
        assert sidebar.auto_sync_button.height() >= 24
        assert sidebar.manual_sync_button.height() >= 24
        assert sidebar.sync_now_button.height() >= 28

    sidebar.close()


def test_remove_customer_flow_and_unpaid_credit_guard(tmp_path, monkeypatch):
    from datetime import date, timedelta
    from PyQt5.QtWidgets import QMessageBox
    import database.sqlite_manager as sqlite_manager
    from database.repositories.batch_repository import BatchRepository
    from database.repositories.customer_repository import CustomerRepository
    from database.repositories.medicine_repository import MedicineRepository
    from database.schema import initialize_schema
    from services.sales_service import SalesService
    from ui.pages.backend_pages import CustomerPage

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    db_path = tmp_path / "cust_test.db"
    conn = sqlite_manager.open_workspace_database(db_path, workspace_uid="uid-cust")
    initialize_schema(conn, workspace_uid="uid-cust")

    try:
        repo = CustomerRepository()
        c_plain = repo.add_customer("Asha Rao", phone="9999999999", email="asha@test.local")
        c_credit = repo.add_customer("Ravi Kumar", phone="8888888888")

        # Give Ravi an unpaid credit sale
        med_id = MedicineRepository().add_medicine("Dolo 650", "Tablet", "Micro")
        batch_id = BatchRepository().add_batch(
            med_id, "DL-1", (date.today() + timedelta(days=180)).isoformat(), 2.0, 5.0, 20
        )
        SalesService().create_sale(
            [{"batch_id": batch_id, "quantity": 2}],
            payment_type="credit",
            customer_id=c_credit,
            credit_due_date=(date.today() + timedelta(days=7)).isoformat(),
        )

        # Repository blocks removing customer with unpaid credit
        import pytest
        with pytest.raises(ValueError, match="unpaid credit"):
            repo.remove_customer(c_credit)

        # UI test: Cancel keeps Asha, Confirm removes Asha, updates table & enqueues delete sync event
        page = CustomerPage()
        assert len(page.rows) == 2

        # Select Asha Rao
        asha_idx = next(i for i, r in enumerate(page.rows) if r["customer_id"] == c_plain)
        page.grid.setCurrentCell(asha_idx, 0)
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.No)
        assert page.remove_customer() is False
        assert len(repo.get_all_customers()) == 2

        monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.Yes)
        assert page.remove_customer() is True
        remaining = repo.get_all_customers()
        assert [c["customer_id"] for c in remaining] == [c_credit]
        assert len(page.rows) == 1

        # Verify soft-delete sync event enqueued for authenticated account
        del_events = sqlite_manager.fetch_all(
            "SELECT * FROM sync_queue WHERE entity_type = 'customers' AND operation = 'delete'"
        )
        assert len(del_events) == 1

        # Verify UI shows warning and refuses removing Ravi (unpaid credit)
        errors = []
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **kw: errors.append(a))
        page.grid.setCurrentCell(0, 0)
        assert page.remove_customer() is False
        assert errors and "unpaid credit" in str(errors[-1]).lower()
        assert len(repo.get_all_customers()) == 1
        page.close()
    finally:
        sqlite_manager.close_database_connection()
