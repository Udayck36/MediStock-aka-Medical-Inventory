
# ==========================================
# MediStock - Medicine Service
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


class MedicineService:
    """Handle medicine business logic in SQLite or Firestore mode."""

    def __init__(self):
        self._repository_mode = None
        self.medicine_repository = None
        self.batch_repository = None

        self._ensure_repositories()

    def _ensure_repositories(self):
        """Select repositories according to the current application mode."""

        mode = get_current_mode()

        # Reuse repositories when the application mode has not changed.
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
            raise RuntimeError(
                f"Unsupported application mode: {mode}"
            )

        self._repository_mode = mode

    # ------------------------------------------
    # Add Medicine
    # ------------------------------------------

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
    ):
        """Validate and add a new medicine."""

        self._ensure_repositories()

        if not isinstance(medicine_name, str) or not medicine_name.strip():
            raise ValueError("Medicine name cannot be empty.")

        return self.medicine_repository.add_medicine(
            medicine_name=medicine_name.strip(),
            category=category,
            manufacturer=manufacturer,
            description=description,
            minimum_stock=minimum_stock,
            unit_name=unit_name,
            pack_name=pack_name,
            units_per_pack=units_per_pack,
        )

    # ------------------------------------------
    # Get All Medicines
    # ------------------------------------------

    def get_all_medicines(self, include_inactive=False):
        """Return all medicines."""

        self._ensure_repositories()

        return self.medicine_repository.get_all_medicines(
            include_inactive=include_inactive
        )

    # ------------------------------------------
    # Get Medicine By ID
    # ------------------------------------------

    def get_medicine_by_id(self, medicine_id):
        """Return one medicine."""

        self._ensure_repositories()

        medicine = self.medicine_repository.get_medicine_by_id(
            medicine_id
        )

        if medicine is None:
            raise ValueError("Medicine not found.")

        return medicine

    # ------------------------------------------
    # Search Medicines
    # ------------------------------------------

    def search_medicines(self, search_term):
        """Search medicines by name."""

        self._ensure_repositories()

        if not isinstance(search_term, str) or not search_term.strip():
            raise ValueError("Enter a medicine name to search.")

        return self.medicine_repository.search_medicines(search_term)

    # ------------------------------------------
    # Update Medicine
    # ------------------------------------------

    def update_medicine(self, medicine_id, **updates):
        """Update medicine information."""

        self._ensure_repositories()

        self.get_medicine_by_id(medicine_id)

        return self.medicine_repository.update_medicine(
            medicine_id,
            **updates,
        )

    # ------------------------------------------
    # Deactivate Medicine
    # ------------------------------------------

    def deactivate_medicine(self, medicine_id):
        """Deactivate a medicine."""

        self._ensure_repositories()

        return self.medicine_repository.deactivate_medicine(
            medicine_id
        )

    # ------------------------------------------
    # Available Stock
    # ------------------------------------------

    def get_available_stock(self, medicine_id):
        """Get sellable stock, excluding expired batches."""

        self._ensure_repositories()

        self.get_medicine_by_id(medicine_id)

        return self.batch_repository.get_available_stock(
            medicine_id
        )

    # ------------------------------------------
    # Medicine With Stock
    # ------------------------------------------

    def get_medicine_with_stock(self, medicine_id):
        """Return medicine details together with available stock."""

        self._ensure_repositories()

        medicine = self.get_medicine_by_id(medicine_id)

        return {
            "medicine": medicine,
            "available_stock": self.batch_repository.get_available_stock(
                medicine_id
            ),
        }
