
# ==========================================
# MediStock - Alert Service
# ==========================================

from config.constants import (
    DEFAULT_CRITICAL_STOCK_LIMIT,
    DEFAULT_LOW_STOCK_LIMIT,
    EXPIRY_WARNING_DAYS,
)
from database.repositories.inventory_alert_repository import (
    InventoryAlertRepository
)

from services.inventory_service import InventoryService
from services.expiry_service import ExpiryService


class AlertService:
    """Manage inventory, stock and expiry alerts."""

    MANAGED_ALERT_TYPES = {
        "low_stock",
        "critical_stock",
        "out_of_stock",
        "expired",
        "near_expiry"
    }

    def __init__(self):
        self.alert_repository = InventoryAlertRepository()
        self.inventory_service = InventoryService()
        self.expiry_service = ExpiryService()

    @staticmethod
    def get_critical_stock_limit(minimum_stock):
        """Derive a medicine's critical stock threshold from existing constants."""
        if minimum_stock is None or minimum_stock <= 0 or DEFAULT_LOW_STOCK_LIMIT <= 0:
            return 0
        ratio = DEFAULT_CRITICAL_STOCK_LIMIT / DEFAULT_LOW_STOCK_LIMIT
        return int(minimum_stock * ratio)

    def evaluate_alerts(self, near_expiry_days=EXPIRY_WARNING_DAYS):
        """Identify all alerts that should currently be active without writing to SQLite."""
        return self._build_alerts(near_expiry_days=near_expiry_days)

    def _build_alerts(self, near_expiry_days=EXPIRY_WARNING_DAYS):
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
            critical_limit = self.get_critical_stock_limit(minimum_stock)

            if available_stock == 0:
                alert_type = "out_of_stock"
                message = (
                    f"{medicine_name} is out of stock."
                )

            elif critical_limit > 0 and available_stock <= critical_limit:
                alert_type = "critical_stock"
                message = (
                    f"{medicine_name} has critical stock. "
                    f"Available: {available_stock}, "
                    f"Critical limit: {critical_limit}, "
                    f"Minimum required: {minimum_stock}."
                )

            elif available_stock <= minimum_stock:
                alert_type = "low_stock"
                message = (
                    f"{medicine_name} has low stock. "
                    f"Available: {available_stock}, "
                    f"Minimum required: {minimum_stock}."
                )

            else:
                continue

            key = (alert_type, medicine_id, None)

            desired_alerts[key] = {
                "medicine_id": medicine_id,
                "batch_id": None,
                "medicine_name": medicine_name,
                "quantity": available_stock,
                "alert_type": alert_type,
                "message": message
            }

        # Check expired batches independently.
        expired_batches = self.expiry_service.get_expired_batches()

        for batch in expired_batches:
            medicine_id = batch["medicine_id"]
            batch_id = batch["batch_id"]
            batch_number = batch["batch_number"]
            expiry_date = str(batch["expiry_date"]).strip()[:10]
            quantity = int(batch["quantity"])
            unit_name = batch["unit_name"] if "unit_name" in batch.keys() and batch["unit_name"] else "unit"
            unit_label = unit_name if quantity == 1 else f"{unit_name}s"
            days_remaining = self.expiry_service.get_days_until_expiry(expiry_date)
            days_ago = abs(days_remaining)
            ago_text = "1 day ago" if days_ago == 1 else f"{days_ago} days ago"

            key = ("expired", medicine_id, batch_id)

            desired_alerts[key] = {
                "medicine_id": medicine_id,
                "batch_id": batch_id,
                "medicine_name": batch["medicine_name"],
                "batch_number": batch_number,
                "expiry_date": expiry_date,
                "quantity": quantity,
                "days_remaining": days_remaining,
                "alert_type": "expired",
                "message": (
                    f"{batch['medicine_name']} (Batch {batch_number}) "
                    f"expired {ago_text} ({expiry_date}). "
                    f"Qty: {quantity} {unit_label}."
                ),
            }

        # Check batches approaching expiry independently.
        expiring_batches = self.expiry_service.get_expiring_batches(
            near_expiry_days
        )

        for batch in expiring_batches:
            medicine_id = batch["medicine_id"]
            batch_id = batch["batch_id"]
            batch_number = batch["batch_number"]
            expiry_date = str(batch["expiry_date"]).strip()[:10]
            quantity = int(batch["quantity"])
            unit_name = batch["unit_name"] if "unit_name" in batch.keys() and batch["unit_name"] else "unit"
            unit_label = unit_name if quantity == 1 else f"{unit_name}s"
            days_remaining = self.expiry_service.get_days_until_expiry(expiry_date)
            if days_remaining == 0:
                due_text = "expires today (0 days remaining)"
            elif days_remaining == 1:
                due_text = "expires in 1 day"
            else:
                due_text = f"expires in {days_remaining} days"

            key = ("near_expiry", medicine_id, batch_id)

            desired_alerts[key] = {
                "medicine_id": medicine_id,
                "batch_id": batch_id,
                "medicine_name": batch["medicine_name"],
                "batch_number": batch_number,
                "expiry_date": expiry_date,
                "quantity": quantity,
                "days_remaining": days_remaining,
                "alert_type": "near_expiry",
                "message": (
                    f"{batch['medicine_name']} (Batch {batch_number}) "
                    f"{due_text} ({expiry_date}). "
                    f"Qty: {quantity} {unit_label}."
                ),
            }

        return desired_alerts

    def generate_alerts(self, near_expiry_days=30):
        """
        Synchronize active alerts with current inventory conditions.

        Avoid duplicate alerts and deactivate resolved alerts.
        """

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
                alert["medicine_id"],
                alert["batch_id"]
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
                self.alert_repository.add_alert(
                    medicine_id=alert_data["medicine_id"],
                    alert_type=alert_data["alert_type"],
                    message=alert_data["message"],
                    batch_id=alert_data.get("batch_id"),
                )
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

        return self.alert_repository.get_all_alerts()

    def get_alerts_by_type(self, alert_type):
        """Retrieve active alerts filtered by type."""

        return self.alert_repository.get_alerts_by_type(alert_type)

    def get_alerts_by_medicine(self, medicine_id):
        """Retrieve active alerts for a particular medicine."""

        return self.alert_repository.get_alerts_by_medicine(
            medicine_id
        )

    def deactivate_alert(self, alert_id):
        """Manually deactivate an alert."""

        return self.alert_repository.deactivate_alert(alert_id)
