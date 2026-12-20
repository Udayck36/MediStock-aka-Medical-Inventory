
import pytest

from firebase.repositories.credit_repository import CreditRepository


@pytest.fixture
def firestore():
    class FakeFirestore:
        def __init__(self):
            self.documents = {
                "credits": {},
                "credit_payments": {},
            }

        def get_document(self, collection, document_id):
            return self.documents[collection].get(document_id)

        def list_documents(self, collection, page_size=100):
            return list(self.documents[collection].values())

    return FakeFirestore()


@pytest.fixture
def repository(firestore):
    repository = CreditRepository(firestore)
    return repository, firestore


def test_get_credit_by_id(repository):
    repo, firestore = repository

    firestore.documents["credits"]["credit-1"] = {
        "id": "credit-1",
        "customer_id": "customer-1",
        "status": "pending",
    }

    result = repo.get_credit_by_id("credit-1")

    assert result["id"] == "credit-1"


def test_get_all_credits_newest_first(repository):
    repo, firestore = repository

    firestore.documents["credits"] = {
        "credit-1": {
            "id": "credit-1",
            "created_at": "2026-01-01",
        },
        "credit-2": {
            "id": "credit-2",
            "created_at": "2026-02-01",
        },
    }

    result = repo.get_all_credits()

    assert result[0]["id"] == "credit-2"
    assert result[1]["id"] == "credit-1"


def test_get_credits_by_customer(repository):
    repo, firestore = repository

    firestore.documents["credits"] = {
        "credit-1": {
            "id": "credit-1",
            "customer_id": "customer-1",
            "created_at": "2026-01-01",
        },
        "credit-2": {
            "id": "credit-2",
            "customer_id": "customer-2",
            "created_at": "2026-02-01",
        },
    }

    result = repo.get_credits_by_customer("customer-1")

    assert len(result) == 1
    assert result[0]["id"] == "credit-1"


def test_get_pending_credits(repository):
    repo, firestore = repository

    firestore.documents["credits"] = {
        "credit-1": {
            "id": "credit-1",
            "status": "pending",
            "due_date": "2026-12-15",
        },
        "credit-2": {
            "id": "credit-2",
            "status": "partial",
            "due_date": "2026-12-10",
        },
        "credit-3": {
            "id": "credit-3",
            "status": "paid",
            "due_date": "2026-12-01",
        },
    }

    result = repo.get_pending_credits()

    assert len(result) == 2
    assert result[0]["id"] == "credit-2"


def test_get_credit_payments(repository):
    repo, firestore = repository

    firestore.documents["credit_payments"] = {
        "payment-1": {
            "id": "payment-1",
            "credit_id": "credit-1",
            "payment_date": "2026-01-01",
        },
        "payment-2": {
            "id": "payment-2",
            "credit_id": "credit-1",
            "payment_date": "2026-02-01",
        },
        "payment-3": {
            "id": "payment-3",
            "credit_id": "credit-2",
            "payment_date": "2026-03-01",
        },
    }

    result = repo.get_credit_payments("credit-1")

    assert len(result) == 2
    assert result[0]["id"] == "payment-2"


def test_add_credit_requires_transaction(repository):
    repo, _ = repository

    with pytest.raises(NotImplementedError):
        repo.add_credit(
            sale_id="sale-1",
            customer_id="customer-1",
            total_amount=500,
        )


def test_add_credit_payment_requires_transaction(repository):
    repo, _ = repository

    with pytest.raises(NotImplementedError):
        repo.add_credit_payment(
            credit_id="credit-1",
            amount=100,
            payment_method="cash",
        )


def test_add_credit_rejects_invalid_amount(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.add_credit(
            sale_id="sale-1",
            customer_id="customer-1",
            total_amount=0,
        )


def test_add_credit_payment_rejects_invalid_amount(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.add_credit_payment(
            credit_id="credit-1",
            amount=0,
            payment_method="cash",
        )


def test_add_credit_payment_requires_payment_method(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.add_credit_payment(
            credit_id="credit-1",
            amount=100,
            payment_method=" ",
        )


def test_get_credit_by_id_requires_id(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.get_credit_by_id("")


def test_get_credits_by_customer_requires_id(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.get_credits_by_customer("")


def test_get_credit_payments_requires_id(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.get_credit_payments("")
