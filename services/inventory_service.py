
# ==========================================
# MediStock - Inventory Service
# ==========================================

from datetime import datetime, timezone
from uuid import uuid4

from database.repositories.medicine_repository import (
    MedicineRepository as SQLiteMedicineRepository,
)
from database.repositories.batch_repository import (
    BatchRepository as SQLiteBatchRepository,
)
from database.sqlite_manager import transaction

from services.mode_manager import (
    OFFLINE_MODE,
    ONLINE_MODE,
    get_current_mode,
)


class InventoryService:
    """Handle inventory operations and stock information."""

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
            raise RuntimeError(
                f"Unsupported application mode: {mode}"
            )

        self._repository_mode = mode

    # ------------------------------------------
    # Medicine + Opening Batch
    # ------------------------------------------

    def add_medicine_with_initial_batch(
        self,
        medicine_name,
        category=None,
        manufacturer=None,
        description=None,
        minimum_stock=0,
        unit_name="unit",
        pack_name="pack",
        units_per_pack=1,
        batch_number=None,
        expiry_date=None,
        purchase_price=0,
        selling_price=0,
        quantity=0,
        manufacturing_date=None,
        received_date=None,
    ):
        """
        Create a medicine and its opening batch atomically.

        SQLite:
            Uses one database transaction.

        Firestore:
            Uses one Firestore transaction for both documents.
        """

        self._ensure_repositories()

        if self._repository_mode == OFFLINE_MODE:
            with transaction():
                medicine_id = self.medicine_repository.add_medicine(
                    medicine_name=medicine_name,
                    category=category,
                    manufacturer=manufacturer,
                    description=description,
                    minimum_stock=minimum_stock,
                    unit_name=unit_name,
                    pack_name=pack_name,
                    units_per_pack=units_per_pack,
                )

                batch_id = self.batch_repository.add_batch(
                    medicine_id=medicine_id,
                    batch_number=batch_number,
                    expiry_date=expiry_date,
                    purchase_price=purchase_price,
                    selling_price=selling_price,
                    quantity=quantity,
                    manufacturing_date=manufacturing_date,
                    received_date=received_date,
                )

            return {
                "medicine_id": medicine_id,
                "batch_id": batch_id,
            }

        return self._add_medicine_and_batch_online(
            medicine_name=medicine_name,
            category=category,
            manufacturer=manufacturer,
            description=description,
            minimum_stock=minimum_stock,
            unit_name=unit_name,
            pack_name=pack_name,
            units_per_pack=units_per_pack,
            batch_number=batch_number,
            expiry_date=expiry_date,
            purchase_price=purchase_price,
            selling_price=selling_price,
            quantity=quantity,
            manufacturing_date=manufacturing_date,
            received_date=received_date,
        )

    def _add_medicine_and_batch_online(
        self,
        medicine_name,
        category,
        manufacturer,
        description,
        minimum_stock,
        unit_name,
        pack_name,
        units_per_pack,
        batch_number,
        expiry_date,
        purchase_price,
        selling_price,
        quantity,
        manufacturing_date,
        received_date,
    ):
        """Create medicine and batch documents in one Firestore transaction."""

        medicine_repo = self.medicine_repository
        batch_repo = self.batch_repository

        # Validate medicine using repository validation rules.
        medicine_name = medicine_repo._validate_name(medicine_name)

        medicine_repo._validate_minimum_stock(minimum_stock)

        unit_name, pack_name = medicine_repo._validate_packaging(
            unit_name,
            pack_name,
            units_per_pack,
        )

        # Validate batch using repository validation rules.
        if not isinstance(batch_number, str) or not batch_number.strip():
            raise ValueError("Batch number cannot be empty.")

        expiry_date = batch_repo._validate_date(
            expiry_date,
            "Expiry date",
        )

        purchase_price = batch_repo._validate_price(
            purchase_price,
            "Purchase price",
        )

        selling_price = batch_repo._validate_price(
            selling_price,
            "Selling price",
        )

        batch_repo._validate_quantity(quantity)

        if selling_price < purchase_price:
            raise ValueError(
                "Selling price cannot be less than purchase price."
            )

        if manufacturing_date is not None:
            manufacturing_date = batch_repo._validate_date(
                manufacturing_date,
                "Manufacturing date",
            )

        if received_date is not None:
            received_date = batch_repo._validate_date(
                received_date,
                "Received date",
            )

        # Generate IDs before starting the transaction.
        medicine_id = str(uuid4())
        batch_id = str(uuid4())

        now = datetime.now(timezone.utc).isoformat()

        medicine_data = {
            "medicine_name": medicine_name,
            "category": category,
            "manufacturer": manufacturer,
            "description": description,
            "minimum_stock": minimum_stock,
            "unit_name": unit_name,
            "pack_name": pack_name,
            "units_per_pack": units_per_pack,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        }

        batch_data = {
            "medicine_id": medicine_id,
            "batch_number": batch_number.strip(),
            "manufacturing_date": manufacturing_date,
            "expiry_date": expiry_date,
            "received_date": received_date,
            "purchase_price": purchase_price,
            "selling_price": selling_price,
            "quantity": quantity,
            "created_at": now,
            "updated_at": now,
        }

        firestore = medicine_repo.firestore
        transaction_context = firestore.begin_transaction()

        try:
            # Both writes belong to the same transaction.
            firestore.create_document_in_transaction(
                transaction_context,
                medicine_repo.COLLECTION,
                medicine_id,
                medicine_data,
            )

            firestore.create_document_in_transaction(
                transaction_context,
                batch_repo.COLLECTION,
                batch_id,
                batch_data,
            )

            firestore.commit_transaction(transaction_context)

        except Exception:
            if transaction_context.get("state") == "active":
                try:
                    firestore.rollback_transaction(
                        transaction_context
                    )
                except Exception:
                    pass

            raise

        return {
            "medicine_id": medicine_id,
            "batch_id": batch_id,
        }

    # ------------------------------------------
    # Inventory Queries
    # ------------------------------------------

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

            total_stock = sum(
                batch["quantity"] for batch in batches
            )

            available_stock = self.batch_repository.get_available_stock(
                medicine_id
            )

            item = {
                "medicine_id": medicine_id,
                "medicine_name": medicine["medicine_name"],
                "minimum_stock": medicine["minimum_stock"],
                "total_stock": total_stock,
                "available_stock": available_stock,
            }

            # Include packaging details when available.
            for field in ("unit_name", "pack_name", "units_per_pack"):
                if field in medicine.keys():
                    item[field] = medicine[field]

            inventory.append(item)

        return inventory

    def get_medicine_inventory(self, medicine_id):
        """Get detailed inventory information for one medicine."""

        self._ensure_repositories()

        medicine = self.medicine_repository.get_medicine_by_id(
            medicine_id
        )

        if medicine is None:
            raise ValueError("Medicine not found.")

        batches = self.batch_repository.get_batches_by_medicine(
            medicine_id
        )

        total_stock = sum(
            batch["quantity"] for batch in batches
        )

        available_stock = self.batch_repository.get_available_stock(
            medicine_id
        )

        result = {
            "medicine_id": medicine_id,
            "medicine_name": medicine["medicine_name"],
            "minimum_stock": medicine["minimum_stock"],
            "total_stock": total_stock,
            "available_stock": available_stock,
            "batches": batches,
        }

        for field in ("unit_name", "pack_name", "units_per_pack"):
            if field in medicine.keys():
                result[field] = medicine[field]

        return result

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
