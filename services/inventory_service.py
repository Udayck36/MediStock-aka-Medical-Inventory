
# ==========================================
# MediStock - Inventory Service
# ==========================================

from database.repositories.medicine_repository import (
    MedicineRepository as SQLiteMedicineRepository,
)
from database.repositories.batch_repository import (
    BatchRepository as SQLiteBatchRepository,
)

from services.mode_manager import (
    OFFLINE_MODE,
    ONLINE_MODE,
    get_current_mode,
)


class InventoryService:
    """Handle inventory calculations and stock information."""

    def __init__(self):
        self._repository_mode = None
        self.medicine_repository = None
        self.batch_repository = None

        self._ensure_repositories()

    def _ensure_repositories(self):
        """Select repositories according to the current application mode."""

        mode = get_current_mode()

        if mode == self._repository_mode:
            return

        if mode == OFFLINE_MODE:
            self.medicine_repository = SQLiteMedicineRepository()
            self.batch_repository = SQLiteBatchRepository()

        elif mode == ONLINE_MODE:
            from firebase.repositories.medicine_repository import (
                MedicineRepository as FirestoreMedicineRepository,
            )
            from firebase.repositories.batch_repository import (
                FirestoreBatchRepository,
            )

            self.medicine_repository = FirestoreMedicineRepository()
            self.batch_repository = FirestoreBatchRepository()

        else:
            raise RuntimeError(f"Unsupported application mode: {mode}")

        self._repository_mode = mode

    def get_all_inventory(self):
        """Get all active medicines with their stock information."""

        self._ensure_repositories()

        medicines = self.medicine_repository.get_all_medicines()
        inventory = []

        for medicine in medicines:
            medicine_id = medicine["medicine_id"]

            batches = self.batch_repository.get_batches_by_medicine(
                medicine_id
            )

            total_stock = sum(batch["quantity"] for batch in batches)

            available_stock = self.batch_repository.get_available_stock(
                medicine_id
            )

            inventory.append({
                "medicine_id": medicine_id,
                "medicine_name": medicine["medicine_name"],
                "minimum_stock": medicine["minimum_stock"],
                "total_stock": total_stock,
                "available_stock": available_stock
            })

        return inventory

    def get_medicine_inventory(self, medicine_id):
        """Get detailed inventory information for one medicine."""

        self._ensure_repositories()

        medicine = self.medicine_repository.get_medicine_by_id(medicine_id)

        if medicine is None:
            raise ValueError("Medicine not found.")

        batches = self.batch_repository.get_batches_by_medicine(
            medicine_id
        )

        total_stock = sum(batch["quantity"] for batch in batches)

        available_stock = self.batch_repository.get_available_stock(
            medicine_id
        )

        return {
            "medicine_id": medicine_id,
            "medicine_name": medicine["medicine_name"],
            "minimum_stock": medicine["minimum_stock"],
            "total_stock": total_stock,
            "available_stock": available_stock,
            "batches": batches
        }

    def get_low_stock_medicines(self):
        """Find medicines whose available stock is at or below minimum."""

        inventory = self.get_all_inventory()

        return [
            item for item in inventory
            if item["available_stock"] <= item["minimum_stock"]
        ]

    def get_out_of_stock_medicines(self):
        """Find medicines with no sellable stock."""

        inventory = self.get_all_inventory()

        return [
            item for item in inventory
            if item["available_stock"] == 0
        ]

    def get_expired_batches(self):
        """Get all expired batches."""

        self._ensure_repositories()
        return self.batch_repository.get_expired_batches()

    def get_expiring_batches(self, days=30):
        """Get batches expiring within the specified number of days."""

        self._ensure_repositories()
        return self.batch_repository.get_expiring_batches(days)
