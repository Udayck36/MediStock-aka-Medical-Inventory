
# ==========================================
# MediStock - Customer Service
# ==========================================

from database.repositories.customer_repository import (
    CustomerRepository as SQLiteCustomerRepository,
)

from services.mode_manager import (
    OFFLINE_MODE,
    ONLINE_MODE,
    get_current_mode,
)


class CustomerService:
    """Handle customer operations in offline and online modes."""

    def __init__(self):
        self._repository_mode = None
        self.customer_repository = None
        self._ensure_repositories()

    def _ensure_repositories(self):
        """Select the customer repository for the active application mode."""

        mode = get_current_mode()

        if mode == self._repository_mode:
            return

        if mode == OFFLINE_MODE:
            self.customer_repository = SQLiteCustomerRepository()

        elif mode == ONLINE_MODE:
            from firebase.repositories.customer_repository import (
                CustomerRepository as FirestoreCustomerRepository,
            )

            self.customer_repository = FirestoreCustomerRepository()

        else:
            raise RuntimeError(f"Unsupported application mode: {mode}")

        self._repository_mode = mode

    def add_customer(self, customer_name, phone=None, email=None, address=None):
        self._ensure_repositories()

        return self.customer_repository.add_customer(
            customer_name=customer_name,
            phone=phone,
            email=email,
            address=address,
        )

    def get_all_customers(self):
        self._ensure_repositories()
        return self.customer_repository.get_all_customers()

    def get_customer_by_id(self, customer_id):
        self._ensure_repositories()
        return self.customer_repository.get_customer_by_id(customer_id)

    def search_customers(self, search_term):
        self._ensure_repositories()
        return self.customer_repository.search_customers(search_term)

    def update_customer(self, customer_id, **updates):
        self._ensure_repositories()

        return self.customer_repository.update_customer(
            customer_id,
            **updates,
        )
