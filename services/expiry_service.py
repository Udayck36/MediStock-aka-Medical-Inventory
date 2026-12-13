
# ==========================================
# MediStock - Expiry Service
# ==========================================

from datetime import date, datetime

from services.mode_manager import get_current_mode, OFFLINE_MODE


class ExpiryService:
    """Handle medicine batch expiry-related operations."""

    def __init__(self):
        self.batch_repository = None
        self._repository_mode = None
        self._ensure_repository()

    def _ensure_repository(self):
        """Select the batch repository for the current application mode."""

        mode = get_current_mode()

        if mode == self._repository_mode:
            return

        if mode == OFFLINE_MODE:
            from database.repositories.batch_repository import BatchRepository

            self.batch_repository = BatchRepository()

        else:
            from firebase.repositories.batch_repository import (
                FirestoreBatchRepository
            )

            self.batch_repository = FirestoreBatchRepository()

        self._repository_mode = mode

    @staticmethod
    def _parse_expiry_date(expiry_date):
        """Convert an expiry date string into a date object."""

        if isinstance(expiry_date, datetime):
            return expiry_date.date()

        if isinstance(expiry_date, date):
            return expiry_date

        if not isinstance(expiry_date, str):
            raise ValueError("Expiry date must be a valid date string.")

        try:
            return date.fromisoformat(expiry_date.strip())
        except ValueError:
            raise ValueError(
                "Invalid expiry date. Use YYYY-MM-DD format."
            )

    def get_expired_batches(self):
        """Return batches that have already expired."""

        self._ensure_repository()
        return self.batch_repository.get_expired_batches()

    def get_expiring_batches(self, days=30):
        """Return batches expiring within the given number of days."""

        if type(days) is not int or days < 0:
            raise ValueError("Days must be a non-negative integer.")

        self._ensure_repository()
        return self.batch_repository.get_expiring_batches(days)

    def get_days_until_expiry(self, expiry_date):
        """Calculate the number of days remaining until expiry."""

        expiry = self._parse_expiry_date(expiry_date)
        return (expiry - date.today()).days

    def get_batch_expiry_status(self, batch_id):
        """Get expiry details and status for one batch."""

        self._ensure_repository()
        batch = self.batch_repository.get_batch_by_id(batch_id)

        if batch is None:
            raise ValueError("Batch not found.")

        expiry = self._parse_expiry_date(batch["expiry_date"])
        days_remaining = self.get_days_until_expiry(expiry)

        if days_remaining < 0:
            status = "expired"
        elif days_remaining == 0:
            status = "expires_today"
        else:
            status = "valid"

        return {
            "batch_id": batch["batch_id"],
            "batch_number": batch["batch_number"],
            "medicine_name": batch["medicine_name"],
            "expiry_date": expiry.isoformat(),
            "days_remaining": days_remaining,
            "status": status,
            "quantity": batch["quantity"]
        }

    def get_expiry_summary(self, days=30):
        """Return a summary of expired and upcoming expiry batches."""

        expired_batches = self.get_expired_batches()
        expiring_batches = self.get_expiring_batches(days)

        return {
            "expired_count": len(expired_batches),
            "expiring_count": len(expiring_batches),
            "expired_batches": expired_batches,
            "expiring_batches": expiring_batches
        }
