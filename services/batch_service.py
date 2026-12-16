
# ==========================================
# MediStock - Batch Service
# ==========================================

from database.repositories.batch_repository import (
    BatchRepository as SQLiteBatchRepository,
)

from services.mode_manager import (
    OFFLINE_MODE,
    ONLINE_MODE,
    get_current_mode,
)


class BatchService:
    """Handle batch-related operations in offline and online modes."""

    def __init__(self):
        self.batch_repository = None
        self._repository_mode = None

        self._ensure_repositories()

    def _ensure_repositories(self):
        """Select the repository according to the current application mode."""

        mode = get_current_mode()

        if mode == self._repository_mode:
            return

        if mode == OFFLINE_MODE:
            self.batch_repository = SQLiteBatchRepository()

        elif mode == ONLINE_MODE:
            from firebase.repositories.batch_repository import (
                FirestoreBatchRepository,
            )

            self.batch_repository = FirestoreBatchRepository()

        else:
            raise RuntimeError(
                f"Unsupported application mode: {mode}"
            )

        self._repository_mode = mode

    def add_batch(
        self,
        medicine_id,
        batch_number,
        expiry_date,
        purchase_price,
        selling_price,
        quantity=0,
        manufacturing_date=None,
        received_date=None,
    ):
        """Add a batch for an existing medicine."""

        self._ensure_repositories()

        return self.batch_repository.add_batch(
            medicine_id=medicine_id,
            batch_number=batch_number,
            expiry_date=expiry_date,
            purchase_price=purchase_price,
            selling_price=selling_price,
            quantity=quantity,
            manufacturing_date=manufacturing_date,
            received_date=received_date,
        )

    def get_all_batches(self):
        """Retrieve all batches."""

        self._ensure_repositories()

        return self.batch_repository.get_all_batches()

    def get_batch_by_id(self, batch_id):
        """Retrieve a batch by its ID."""

        self._ensure_repositories()

        return self.batch_repository.get_batch_by_id(batch_id)

    def get_batches_by_medicine(self, medicine_id):
        """Retrieve all batches belonging to a medicine."""

        self._ensure_repositories()

        return self.batch_repository.get_batches_by_medicine(
            medicine_id
        )

    def search_batches(self, search_term):
        """Search batches by batch number or medicine."""

        self._ensure_repositories()

        return self.batch_repository.search_batches(search_term)

    def update_batch(self, batch_id, **updates):
        """Update permitted batch details."""

        self._ensure_repositories()

        return self.batch_repository.update_batch(
            batch_id,
            **updates,
        )

    def get_expired_batches(self):
        """Retrieve batches that have expired."""

        self._ensure_repositories()

        return self.batch_repository.get_expired_batches()

    def get_expiring_batches(self, days=30):
        """Retrieve batches expiring within the specified number of days."""

        self._ensure_repositories()

        return self.batch_repository.get_expiring_batches(days)

    def get_near_expiry_batches(self, days=30):
        """Backward-compatible alias for expiring batches."""

        return self.get_expiring_batches(days)

    def get_available_stock(self, medicine_id):
        """Calculate available, non-expired stock for a medicine."""

        self._ensure_repositories()

        return self.batch_repository.get_available_stock(
            medicine_id
        )
