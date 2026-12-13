
# ==========================================
# MediStock - Restock Service
# ==========================================

from database.repositories.medicine_repository import (
    MedicineRepository as SQLiteMedicineRepository,
)
from database.repositories.batch_repository import (
    BatchRepository as SQLiteBatchRepository,
)

from services.inventory_service import InventoryService
from services.mode_manager import (
    OFFLINE_MODE,
    ONLINE_MODE,
    get_current_mode,
)


class RestockService:
    """Generate medicine restock recommendations."""

    def __init__(self):
        self._repository_mode = None
        self.medicine_repository = None
        self.batch_repository = None
        self.inventory_service = InventoryService()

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

    def get_restock_recommendations(self):
        """Recommend quantities for medicines at or below minimum stock."""

        self._ensure_repositories()

        inventory = self.inventory_service.get_all_inventory()
        recommendations = []

        for medicine in inventory:
            available_stock = medicine["available_stock"]
            minimum_stock = medicine["minimum_stock"]

            if available_stock > minimum_stock:
                continue

            recommended_quantity = minimum_stock - available_stock

            batches = self.batch_repository.get_batches_by_medicine(
                medicine["medicine_id"]
            )

            # Use the latest received batch purchase price for estimation.
            valid_batches = [
                batch for batch in batches
                if batch.get("purchase_price") is not None
                and batch["purchase_price"] >= 0
            ]

            latest_batch = max(
                valid_batches,
                key=lambda batch: batch.get("received_date") or "",
                default=None
            )

            purchase_price = (
                float(latest_batch["purchase_price"])
                if latest_batch is not None
                else None
            )

            estimated_cost = (
                recommended_quantity * purchase_price
                if purchase_price is not None
                else None
            )

            recommendations.append({
                "medicine_id": medicine["medicine_id"],
                "medicine_name": medicine["medicine_name"],
                "available_stock": available_stock,
                "minimum_stock": minimum_stock,
                "recommended_quantity": recommended_quantity,
                "estimated_unit_cost": purchase_price,
                "estimated_total_cost": estimated_cost
            })

        return recommendations

    def get_restock_recommendation(self, medicine_id):
        """Get the restock recommendation for one medicine."""

        self._ensure_repositories()

        medicine = self.medicine_repository.get_medicine_by_id(
            medicine_id
        )

        if medicine is None or not medicine["is_active"]:
            raise ValueError("Active medicine not found.")

        recommendations = self.get_restock_recommendations()

        for recommendation in recommendations:
            if recommendation["medicine_id"] == medicine_id:
                return recommendation

        return {
            "medicine_id": medicine_id,
            "medicine_name": medicine["medicine_name"],
            "available_stock": self.batch_repository.get_available_stock(
                medicine_id
            ),
            "minimum_stock": medicine["minimum_stock"],
            "recommended_quantity": 0,
            "estimated_unit_cost": None,
            "estimated_total_cost": 0
        }

    def get_total_restock_estimate(self):
        """Calculate the total estimated cost of recommended restocking."""

        recommendations = self.get_restock_recommendations()

        known_costs = [
            item["estimated_total_cost"]
            for item in recommendations
            if item["estimated_total_cost"] is not None
        ]

        return {
            "total_medicines": len(recommendations),
            "estimated_cost": sum(known_costs),
            "medicines_without_price": sum(
                1 for item in recommendations
                if item["estimated_total_cost"] is None
            ),
            "recommendations": recommendations
        }
