
# ==========================================
# MediStock - Inventory Service
# ==========================================

from database.repositories.medicine_repository import MedicineRepository
from database.repositories.batch_repository import BatchRepository


class InventoryService:
    """Handle inventory calculations and stock information."""

    def __init__(self):
        self.medicine_repository = MedicineRepository()
        self.batch_repository = BatchRepository()

    def get_all_inventory(self):
        """Get all active medicines with their stock information."""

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
                "unit_name": medicine["unit_name"],
                "pack_name": medicine["pack_name"],
                "units_per_pack": medicine["units_per_pack"],
                "total_stock": total_stock,
                "available_stock": available_stock
            })

        return inventory

    def get_medicine_inventory(self, medicine_id):
        """Get detailed inventory information for one medicine."""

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
            "unit_name": medicine["unit_name"],
            "pack_name": medicine["pack_name"],
            "units_per_pack": medicine["units_per_pack"],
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

        return self.batch_repository.get_expired_batches()

    def get_expiring_batches(self, days=30):
        """Get batches expiring within the specified number of days."""

        return self.batch_repository.get_expiring_batches(days)
