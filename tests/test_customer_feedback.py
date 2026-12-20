"""Automated tests for Customer Feedback & Satisfaction Management."""

from pathlib import Path

import pytest
from PyQt5.QtWidgets import QApplication, QMessageBox

import database.sqlite_manager as sqlite_manager
from config.constants import GUEST_UID
from database.repositories.feedback_repository import (
    FEEDBACK_CATEGORIES,
    FEEDBACK_STATUSES,
    FeedbackRepository,
)
from database.schema import initialize_schema
from firebase.session_manager import AuthSession, SessionManager
from services.feedback_service import FeedbackService
from services.sync_service import OutboxSyncService


@pytest.fixture
def guest_db(tmp_path):
    db_path = tmp_path / "guest_feedback.db"
    conn = sqlite_manager.open_workspace_database(db_path, workspace_uid=GUEST_UID)
    initialize_schema(conn, workspace_uid=GUEST_UID)
    try:
        yield db_path
    finally:
        sqlite_manager.close_database_connection()


def test_create_update_delete_feedback(guest_db):
    svc = FeedbackService()

    fb_id = svc.record_feedback(
        rating=5,
        category="Product Availability",
        description="All prescribed tablets were available immediately.",
        customer_name="Ananya Rao",
        contact_number="9876543210",
        created_at="2026-12-15 10:30:00",
    )
    entry = svc.get_feedback_by_id(fb_id)
    assert entry is not None
    assert entry["customer_name"] == "Ananya Rao"
    assert entry["contact_number"] == "9876543210"
    assert entry["rating"] == 5
    assert entry["category"] == "Product Availability"
    assert entry["status"] == "New"

    # Update feedback details and status
    updated_count = svc.update_feedback(
        fb_id,
        rating=4,
        category="Service Quality",
        description="Quick counter service.",
        status="Reviewed",
    )
    assert updated_count == 1
    updated = svc.get_feedback_by_id(fb_id)
    assert updated["rating"] == 4
    assert updated["category"] == "Service Quality"
    assert updated["status"] == "Reviewed"
    assert int(updated["version"]) == 2

    svc.update_status(fb_id, "Resolved")
    assert svc.get_feedback_by_id(fb_id)["status"] == "Resolved"

    # Soft delete removes from active list and dashboard
    assert svc.delete_feedback(fb_id) == 1
    assert svc.get_feedback_by_id(fb_id) is None
    assert svc.list_feedback() == []
    assert svc.get_dashboard_summary()["total_feedback"] == 0


def test_optional_customer_fields_and_empty_description(guest_db):
    svc = FeedbackService()
    fb_id = svc.record_feedback(rating=3, category="Other", description="")
    entry = svc.get_feedback_by_id(fb_id)
    assert entry["customer_name"] is None
    assert entry["contact_number"] is None
    assert entry["description"] == ""
    assert entry["status"] == "New"


@pytest.mark.parametrize("bad_rating", [0, 6, -1, 4.5, True, False, "5", None])
def test_rating_validation(guest_db, bad_rating):
    svc = FeedbackService()
    with pytest.raises(ValueError, match="Rating"):
        svc.record_feedback(rating=bad_rating, category="Other", description="Test")


def test_category_and_status_validation(guest_db):
    svc = FeedbackService()
    with pytest.raises(ValueError, match="category"):
        svc.record_feedback(rating=4, category="Invalid Category", description="Test")

    fb_id = svc.record_feedback(rating=4, category=FEEDBACK_CATEGORIES[0], description="Ok")
    with pytest.raises(ValueError, match="status"):
        svc.update_status(fb_id, "Archived")

    with pytest.raises(ValueError, match="Invalid feedback fields"):
        svc.update_feedback(fb_id, account_uid="other-uid")


def test_empty_feedback_handling_and_dashboard_summary(guest_db):
    svc = FeedbackService()
    empty = svc.get_dashboard_summary()
    assert empty["total_feedback"] == 0
    assert empty["average_rating"] == 0.0
    assert empty["positive_pct"] == 0.0
    assert empty["neutral_pct"] == 0.0
    assert empty["negative_pct"] == 0.0
    assert empty["recent_feedback"] == []
    assert empty["rating_distribution"] == {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    assert svc.list_feedback() == []

    svc.record_feedback(5, "Overall Experience", "Great", created_at="2026-12-10 09:00:00")
    svc.record_feedback(4, "Billing Experience", "Smooth", created_at="2026-12-11 09:00:00")
    svc.record_feedback(3, "Staff Behaviour", "Average", created_at="2026-12-12 09:00:00")
    svc.record_feedback(1, "Product Availability", "Out of stock", created_at="2026-12-13 09:00:00")

    summary = svc.get_dashboard_summary(recent_limit=2)
    assert summary["total_feedback"] == 4
    assert summary["average_rating"] == 3.25
    assert summary["positive_pct"] == 50.0
    assert summary["neutral_pct"] == 25.0
    assert summary["negative_pct"] == 25.0
    assert summary["rating_distribution"] == {1: 1, 2: 0, 3: 1, 4: 1, 5: 1}
    assert len(summary["recent_feedback"]) == 2
    assert summary["recent_feedback"][0]["rating"] == 1


def test_feedback_search_and_filters(guest_db):
    svc = FeedbackService()
    svc.record_feedback(5, "Product Availability", "Insulin available", customer_name="Ravi", created_at="2026-12-01 10:00:00")
    svc.record_feedback(2, "Billing Experience", "Slow billing queue", customer_name="Meera", status="Reviewed", created_at="2026-12-15 10:00:00")
    svc.record_feedback(4, "Staff Behaviour", "Helpful pharmacist", customer_name="Kiran", status="Resolved", created_at="2026-12-18 10:00:00")

    assert len(svc.list_feedback(search="Insulin")) == 1
    assert len(svc.list_feedback(rating=2)) == 1
    assert len(svc.list_feedback(category="Staff Behaviour")) == 1
    assert len(svc.list_feedback(status="Reviewed")) == 1
    assert len(svc.list_feedback(start_date="2026-12-10", end_date="2026-12-16")) == 1

    with pytest.raises(ValueError, match="Start date"):
        svc.list_feedback(start_date="2026-12-20", end_date="2026-12-10")


def test_offline_guest_no_sync_and_account_isolation(tmp_path):
    # 1. Guest Mode writes locally with ZERO sync_queue events
    guest_path = tmp_path / "guest.db"
    conn_g = sqlite_manager.open_workspace_database(guest_path, workspace_uid=GUEST_UID)
    initialize_schema(conn_g, workspace_uid=GUEST_UID)
    FeedbackService().record_feedback(5, "Overall Experience", "Guest-only note")
    pending_guest = sqlite_manager.fetch_one("SELECT COUNT(*) AS cnt FROM sync_queue")["cnt"]
    assert pending_guest == 0
    assert len(FeedbackService().list_feedback()) == 1

    # 2. Switch to authenticated account A -> completely isolated from Guest
    uid_a = "user-alpha"
    db_a = tmp_path / "alpha.db"
    conn_a = sqlite_manager.open_workspace_database(db_a, workspace_uid=uid_a)
    initialize_schema(conn_a, workspace_uid=uid_a)
    assert FeedbackService().list_feedback() == []

    fb_a = FeedbackService().record_feedback(4, "Billing Experience", "Alpha feedback")
    assert len(FeedbackService().list_feedback()) == 1
    queued_a = sqlite_manager.fetch_all("SELECT entity_type, operation FROM sync_queue WHERE account_uid = ?", (uid_a,))
    assert len(queued_a) == 1
    assert queued_a[0]["entity_type"] == "customer_feedback"
    assert queued_a[0]["operation"] == "upsert"

    # 3. Switch to authenticated account B -> isolated from A & Guest
    uid_b = "user-beta"
    db_b = tmp_path / "beta.db"
    conn_b = sqlite_manager.open_workspace_database(db_b, workspace_uid=uid_b)
    initialize_schema(conn_b, workspace_uid=uid_b)
    assert FeedbackService().list_feedback() == []

    # 4. Re-open A -> A's feedback intact, delete enqueues delete tombstone
    conn_a = sqlite_manager.open_workspace_database(db_a, workspace_uid=uid_a)
    initialize_schema(conn_a, workspace_uid=uid_a)
    FeedbackService().delete_feedback(fb_a)
    ops = [r["operation"] for r in sqlite_manager.fetch_all("SELECT operation FROM sync_queue WHERE account_uid = ? ORDER BY event_id", (uid_a,))]
    assert ops == ["upsert", "delete"]

    # 5. Re-open Guest -> Guest data still untouched
    sqlite_manager.open_workspace_database(guest_path, workspace_uid=GUEST_UID)
    guest_rows = FeedbackService().list_feedback()
    assert len(guest_rows) == 1
    assert guest_rows[0]["description"] == "Guest-only note"
    sqlite_manager.close_database_connection()


def test_feedback_cloud_sync_pull_and_firestore_rules(tmp_path):
    uid = "uid-fb-sync"
    db_path = tmp_path / "sync_fb.db"
    conn = sqlite_manager.open_workspace_database(db_path, workspace_uid=uid)
    initialize_schema(conn, workspace_uid=uid)

    remote_doc = {
        "document_id": "fb-remote-001",
        "account_uid": uid,
        "customer_name": "Remote Patient",
        "contact_number": "9000011111",
        "rating": 5,
        "category": "Staff Behaviour",
        "description": "Polite service",
        "status": "Reviewed",
        "version": 1,
        "created_at": "2026-12-19 11:00:00",
        "updated_at": "2026-12-19T11:00:00Z",
        "deleted_at": None,
    }
    foreign_doc = dict(remote_doc, document_id="fb-foreign-002", account_uid="someone-else")

    class FakeFirestore:
        def __init__(self):
            self.upserts = []

        def upsert_document(self, u, col, doc_id, payload, **kwargs):
            self.upserts.append((u, col, doc_id, payload))

        def list_collection(self, u, col, id_token):
            if col == "customer_feedback":
                return [remote_doc, foreign_doc]
            return []

    sessions = SessionManager()
    sess = AuthSession(uid=uid, email="owner@test.local", id_token="tok", refresh_token="ref", expires_at=9999999999, provider="password")
    sync = OutboxSyncService(firestore=FakeFirestore(), session_store=sessions)

    FeedbackService().record_feedback(4, "Service Quality", "Local entry")
    res = sync.sync_account_now(uid=uid, session=sess, ignore_backoff=True)
    assert res["pushed"] == 1
    assert res["pulled"] == 1
    rows = FeedbackService().list_feedback()
    # Foreign account doc must be ignored even if returned
    assert {r["description"] for r in rows} == {"Local entry", "Polite service"}

    rules = Path("firestore.rules").read_text(encoding="utf-8")
    assert "match /users/{uid}/customer_feedback/{docId}" in rules
    assert "request.resource.data.rating >= 1" in rules
    assert "allow delete: if false" in rules
    sqlite_manager.close_database_connection()


def test_qr_feedback_notes_disabled_safely():
    notes = FeedbackService.get_qr_submission_design_notes()
    assert notes["enabled"] is False
    assert len(notes["required_for_future_qr"]) >= 3


def test_feedback_ui_panels_and_themes(guest_db, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.pages.feedback_panels import CustomerFeedbackPanel, FeedbackDashboardPanel
    from ui.styles import apply_application_theme

    svc = FeedbackService()
    svc.record_feedback(5, "Overall Experience", "Clean store", customer_name="Asha")
    svc.record_feedback(2, "Billing Experience", "Long wait", customer_name="Vikram")

    for theme, accent in (("dark", "sage"), ("light", "blue"), ("dark", "violet"), ("light", "amber")):
        apply_application_theme(app, theme, accent, "comfortable")
        dash = FeedbackDashboardPanel(feedback_service=svc)
        panel = CustomerFeedbackPanel(feedback_service=svc)
        dash.resize(900, 620)
        panel.resize(900, 620)
        dash.show()
        panel.show()
        app.processEvents()
        assert dash.kpis["total"][0].text() == "2"
        assert panel.grid.rowCount() == 2
        assert dash.rating_chart.grab().width() > 0
        assert dash.sentiment_chart.grab().width() > 0

        # Delete confirmation respected
        panel.grid.setCurrentCell(0, 0)
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.No)
        assert panel.delete_selected() is False
        assert panel.grid.rowCount() == 2

        dash.close()
        panel.close()


def test_feedback_panels_responsive_resize_transitions(guest_db, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.pages.feedback_panels import CustomerFeedbackPanel, FeedbackDashboardPanel

    svc = FeedbackService()
    svc.record_feedback(5, "Overall Experience", "Great service", customer_name="Asha")
    dash = FeedbackDashboardPanel(feedback_service=svc)
    panel = CustomerFeedbackPanel(feedback_service=svc)
    dash.show()
    panel.show()

    # Wide -> narrow -> wide
    for w, h, expected_dash_mode, expected_actions_mode in (
        (1120, 800, (5, 2), (True, True, 5)),
        (660, 900, (3, 1), (False, False, 3)),
        (540, 900, (2, 1), (False, False, 3)),
        (1120, 800, (5, 2), (True, True, 5)),
    ):
        dash.resize(w, h)
        panel.resize(w, h)
        app.processEvents()
        app.processEvents()
        assert dash._layout_mode == expected_dash_mode
        assert panel._actions_mode == expected_actions_mode
        for chart in (dash.rating_chart, dash.sentiment_chart):
            assert chart.height() >= chart.minimumHeight()
            assert chart.width() >= chart.minimumWidth()
        assert panel.minimumSizeHint().width() <= 680

    dash.close()
    panel.close()
