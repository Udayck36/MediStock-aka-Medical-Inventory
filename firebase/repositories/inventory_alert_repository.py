
"""Firestore repository for inventory alerts."""

from datetime import datetime, timezone
from uuid import uuid4

from firebase.firestore_service import FirestoreService


class InventoryAlertRepository:
    """Handles Firestore operations for inventory alerts."""

    COLLECTION = "inventory_alerts"

    ALLOWED_ALERT_TYPES = {
        "low_stock",
        "expired",
        "near_expiry",
        "out_of_stock",
    }

    def __init__(self, firestore=None):
        self.firestore = firestore or FirestoreService()

    def add_alert(
        self,
        medicine_id,
        alert_type,
        message,
        batch_id=None,
    ):
        """Create an inventory alert and return its document ID."""

        if not medicine_id:
            raise ValueError("Medicine ID is required.")

        if alert_type not in self.ALLOWED_ALERT_TYPES:
            raise ValueError("Invalid inventory alert type.")

        if not isinstance(message, str) or not message.strip():
            raise ValueError("Alert message is required.")

        alert_id = str(uuid4())

        data = {
            "medicine_id": str(medicine_id),
            "batch_id": str(batch_id) if batch_id is not None else None,
            "alert_type": alert_type,
            "message": message.strip(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "is_active": True,
        }

        self.firestore.create_document(
            self.COLLECTION,
            data,
            document_id=alert_id,
        )

        return alert_id

    def get_alert_by_id(self, alert_id):
        """Retrieve an alert using its document ID."""

        if not alert_id:
            raise ValueError("Alert ID is required.")

        return self.firestore.get_document(
            self.COLLECTION,
            str(alert_id),
        )

    def get_all_alerts(self, include_inactive=False):
        """Retrieve inventory alerts."""

        alerts = self.firestore.list_documents(self.COLLECTION)

        if not include_inactive:
            alerts = [
                alert
                for alert in alerts
                if alert.get("is_active", True)
            ]

        return sorted(
            alerts,
            key=lambda alert: (
                alert.get("created_at") or "",
                alert.get("id") or "",
            ),
            reverse=True,
        )

    def get_alerts_by_medicine(
        self,
        medicine_id,
        include_inactive=False,
    ):
        """Retrieve alerts belonging to a medicine."""

        if not medicine_id:
            raise ValueError("Medicine ID is required.")

        alerts = self.firestore.list_documents(self.COLLECTION)

        matching = [
            alert
            for alert in alerts
            if str(alert.get("medicine_id")) == str(medicine_id)
        ]

        if not include_inactive:
            matching = [
                alert
                for alert in matching
                if alert.get("is_active", True)
            ]

        return sorted(
            matching,
            key=lambda alert: (
                alert.get("created_at") or "",
                alert.get("id") or "",
            ),
            reverse=True,
        )

    def get_alerts_by_type(self, alert_type):
        """Retrieve active alerts of a particular type."""

        if alert_type not in self.ALLOWED_ALERT_TYPES:
            raise ValueError("Invalid inventory alert type.")

        alerts = self.firestore.list_documents(self.COLLECTION)

        matching = [
            alert
            for alert in alerts
            if alert.get("alert_type") == alert_type
            and alert.get("is_active", True)
        ]

        return sorted(
            matching,
            key=lambda alert: (
                alert.get("created_at") or "",
                alert.get("id") or "",
            ),
            reverse=True,
        )

    def deactivate_alert(self, alert_id):
        """Deactivate an alert without deleting its history."""

        if not alert_id:
            raise ValueError("Alert ID is required.")

        alert = self.get_alert_by_id(alert_id)

        if alert is None:
            return 0

        if not alert.get("is_active", True):
            return 0

        self.firestore.update_document(
            self.COLLECTION,
            str(alert_id),
            {"is_active": False},
        )

        return 1

