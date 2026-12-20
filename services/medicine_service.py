
# ==========================================
# MediStock - Medicine Service
# ==========================================

from database.repositories.medicine_repository import MedicineRepository
from database.repositories.batch_repository import BatchRepository


class MedicineService:
    """Handle business logic related to medicines."""

    def __init__(self):
        self.medicine_repository = MedicineRepository()
        self.batch_repository = BatchRepository()

    def add_medicine(
        self,
        medicine_name,
        category=None,
        manufacturer=None,
        description=None,
        minimum_stock=0,
        unit_name="unit",
        pack_name="pack",
        units_per_pack=1,
        barcode=None,
    ):
        """Validate and add a new medicine."""

        if not isinstance(medicine_name, str) or not medicine_name.strip():
            raise ValueError("Medicine name cannot be empty.")

        return self.medicine_repository.add_medicine(
            medicine_name=medicine_name,
            category=category,
            manufacturer=manufacturer,
            description=description,
            minimum_stock=minimum_stock,
            unit_name=unit_name,
            pack_name=pack_name,
            units_per_pack=units_per_pack,
            barcode=barcode,
        )

    def get_all_medicines(self, include_inactive=False):
        """Return all medicines."""

        return self.medicine_repository.get_all_medicines(
            include_inactive=include_inactive
        )

    def get_medicine_by_id(self, medicine_id):
        """Return one medicine."""

        medicine = self.medicine_repository.get_medicine_by_id(medicine_id)

        if medicine is None:
            raise ValueError("Medicine not found.")

        return medicine

    def get_medicine_by_barcode(self, barcode):
        """Return an active medicine matching the scanned barcode."""
        return self.medicine_repository.get_medicine_by_barcode(barcode)

    def search_medicines(self, search_term):
        """Search medicines by name."""

        if not isinstance(search_term, str) or not search_term.strip():
            raise ValueError("Enter a medicine name to search.")

        return self.medicine_repository.search_medicines(search_term)

    def update_medicine(self, medicine_id, **updates):
        """Update medicine information."""

        self.get_medicine_by_id(medicine_id)

        return self.medicine_repository.update_medicine(
            medicine_id,
            **updates
        )

    def deactivate_medicine(self, medicine_id):
        """Deactivate a medicine."""

        return self.medicine_repository.deactivate_medicine(medicine_id)

    def get_available_stock(self, medicine_id):
        """Get sellable stock, excluding expired batches."""

        self.get_medicine_by_id(medicine_id)

        return self.batch_repository.get_available_stock(medicine_id)

    def get_medicine_with_stock(self, medicine_id):
        """Return medicine details together with available stock."""

        medicine = self.get_medicine_by_id(medicine_id)

        return {
            "medicine": medicine,
            "available_stock": self.batch_repository.get_available_stock(
                medicine_id
            )
        }
