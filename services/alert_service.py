
# ==========================================
# MediStock - Alert Service
# ==========================================

from database.repositories.inventory_alert_repository import (
    InventoryAlertRepository as SQLiteAlertRepository
)

from services.inventory_service import InventoryService
from services.expiry_service import ExpiryService
from services.mode_manager import (
    OFFLINE_MODE,
    ONLINE_MODE,
    get_current_mode,
)


class AlertService:
    """Manage inventory, stock and expiry alerts."""

    MANAGED_ALERT_TYPES = {
        "low_stock",
        "out_of_stock",
        "expired",
        "near_expiry"
    }

    def __init__(self):
        self._current_mode = None
        self.alert_repository = None

        self.inventory_service = InventoryService()
        self.expiry_service = ExpiryService()

        self._ensure_repositories()

    def _ensure_repositories(self):
        """Select the alert repository for the current mode."""

        mode = get_current_mode()

        if mode == self._current_mode:
            return

        if mode == OFFLINE_MODE:
            self.alert_repository = SQLiteAlertRepository()

        elif mode == ONLINE_MODE:
            from firebase.repositories.inventory_alert_repository import (
                InventoryAlertRepository as FirestoreAlertRepository
            )

            self.alert_repository = FirestoreAlertRepository()

        else:
            raise ValueError(f"Unsupported application mode: {mode}")

        self._current_mode = mode

    @staticmethod
    def _normalize_id(value):
        """Normalize IDs for consistent cross-backend comparisons."""
        return str(value) if value is not None else None

    def _build_alerts(self, near_expiry_days=30):
        """Identify all alerts that should currently be active."""

        if type(near_expiry_days) is not int or near_expiry_days < 0:
            raise ValueError(
                "Near-expiry days must be a non-negative integer."
            )

        desired_alerts = {}

        # Check stock levels.
        inventory = self.inventory_service.get_all_inventory()

        for medicine in inventory:
            medicine_id = medicine["medicine_id"]
            medicine_name = medicine["medicine_name"]
            available_stock = medicine["available_stock"]
            minimum_stock = medicine["minimum_stock"]

            if available_stock == 0:
                alert_type = "out_of_stock"
                message = f"{medicine_name} is out of stock."

            elif available_stock <= minimum_stock:
                alert_type = "low_stock"
                message = (
                    f"{medicine_name} has low stock. "
                    f"Available: {available_stock}, "
                    f"Minimum required: {minimum_stock}."
                )

            else:
                continue

            key = (
                alert_type,
                self._normalize_id(medicine_id),
                None
            )

            desired_alerts[key] = {
                "medicine_id": medicine_id,
                "batch_id": None,
                "alert_type": alert_type,
                "message": message
            }

        # Check expired batches.
        expired_batches = self.expiry_service.get_expired_batches()

        for batch in expired_batches:
            medicine_id = batch["medicine_id"]
            batch_id = batch["batch_id"]

            key = (
                "expired",
                self._normalize_id(medicine_id),
                self._normalize_id(batch_id)
            )

            desired_alerts[key] = {
                "medicine_id": medicine_id,
                "batch_id": batch_id,
                "alert_type": "expired",
                "message": (
                    f"{batch['medicine_name']} batch "
                    f"{batch['batch_number']} has expired."
                )
            }

        # Check batches approaching expiry.
        expiring_batches = self.expiry_service.get_expiring_batches(
            near_expiry_days
        )

        for batch in expiring_batches:
            medicine_id = batch["medicine_id"]
            batch_id = batch["batch_id"]

            key = (
                "near_expiry",
                self._normalize_id(medicine_id),
                self._normalize_id(batch_id)
            )

            desired_alerts[key] = {
                "medicine_id": medicine_id,
                "batch_id": batch_id,
                "alert_type": "near_expiry",
                "message": (
                    f"{batch['medicine_name']} batch "
                    f"{batch['batch_number']} is nearing expiry "
                    f"on {batch['expiry_date']}."
                )
            }

        return desired_alerts

    def generate_alerts(self, near_expiry_days=30):
        """
        Synchronize active alerts with current inventory conditions.

        Avoid duplicate alerts and deactivate resolved alerts.
        """

        self._ensure_repositories()

        desired_alerts = self._build_alerts(near_expiry_days)

        existing_alerts = self.alert_repository.get_all_alerts()

        active_by_key = {}
        created_count = 0
        deactivated_count = 0

        # Keep one existing active alert for each condition.
        for alert in existing_alerts:
            if alert["alert_type"] not in self.MANAGED_ALERT_TYPES:
                continue

            key = (
                alert["alert_type"],
                self._normalize_id(alert["medicine_id"]),
                self._normalize_id(alert["batch_id"])
            )

            if key in active_by_key:
                # Deactivate duplicate active alerts.
                deactivated_count += (
                    self.alert_repository.deactivate_alert(
                        alert["alert_id"]
                    )
                )
            else:
                active_by_key[key] = alert

        # Create missing alerts.
        for key, alert_data in desired_alerts.items():
            if key not in active_by_key:
                self.alert_repository.add_alert(**alert_data)
                created_count += 1

        # Deactivate alerts whose conditions no longer exist.
        for key, alert in active_by_key.items():
            if key not in desired_alerts:
                deactivated_count += (
                    self.alert_repository.deactivate_alert(
                        alert["alert_id"]
                    )
                )

        return {
            "created": created_count,
            "deactivated": deactivated_count,
            "active_conditions": len(desired_alerts)
        }

    def get_active_alerts(self):
        """Retrieve all currently active alerts."""

        self._ensure_repositories()
        return self.alert_repository.get_all_alerts()

    def get_alerts_by_type(self, alert_type):
        """Retrieve active alerts filtered by type."""

        self._ensure_repositories()
        return self.alert_repository.get_alerts_by_type(alert_type)

    def get_alerts_by_medicine(self, medicine_id):
        """Retrieve active alerts for a particular medicine."""

        self._ensure_repositories()
        return self.alert_repository.get_alerts_by_medicine(
            medicine_id
        )

    def deactivate_alert(self, alert_id):
        """Manually deactivate an alert."""

        self._ensure_repositories()
        return self.alert_repository.deactivate_alert(alert_id)
