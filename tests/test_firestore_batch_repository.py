
import pytest
from unittest.mock import patch

from firebase.repositories.batch_repository import BatchRepository


@pytest.fixture
def repository():
    with patch(
        "firebase.repositories.batch_repository.FirestoreService"
    ) as firestore_mock:
        repo = BatchRepository()
        repo.firestore = firestore_mock.return_value
        yield repo


def test_add_batch(repository):
    repository._get_medicine_name = lambda medicine_id: "Paracetamol"

    repository.add_batch(
        medicine_id="medicine-123",
        batch_number="BATCH001",
        expiry_date="2027-12-31",
        purchase_price=10,
        selling_price=15,
        quantity=100,
    )

    repository.firestore.create_document.assert_called_once()

    data = repository.firestore.create_document.call_args.kwargs

    assert data["collection"] == "medicine_batches"
    assert data["data"]["medicine_id"] == "medicine-123"
    assert data["data"]["batch_number"] == "BATCH001"
    assert data["data"]["quantity"] == 100


def test_add_batch_rejects_empty_batch_number(repository):
    with pytest.raises(ValueError, match="Batch number"):
        repository.add_batch(
            "medicine-123", "", "2027-12-31", 10, 15
        )


def test_add_batch_rejects_invalid_expiry_date(repository):
    with pytest.raises(ValueError, match="Expiry date"):
        repository.add_batch(
            "medicine-123", "B001", "invalid", 10, 15
        )


def test_add_batch_rejects_negative_quantity(repository):
    with pytest.raises(ValueError, match="Quantity"):
        repository.add_batch(
            "medicine-123", "B001", "2027-12-31", 10, 15, -1
        )


def test_add_batch_rejects_selling_price_below_purchase_price(repository):
    with pytest.raises(ValueError, match="Selling price"):
        repository.add_batch(
            "medicine-123", "B001", "2027-12-31", 20, 10
        )


def test_add_batch_rejects_missing_medicine(repository):
    repository._get_medicine_name = lambda medicine_id: None

    with pytest.raises(ValueError, match="Medicine not found"):
        repository.add_batch(
            "medicine-123", "B001", "2027-12-31", 10, 15
        )


def test_get_batch_by_id(repository):
    repository.firestore.get_document.return_value = {
        "id": "batch-123",
        "medicine_id": "medicine-123",
        "batch_number": "B001",
        "expiry_date": "2027-12-31",
        "quantity": 50,
    }

    repository._get_medicine_name = lambda medicine_id: "Paracetamol"

    result = repository.get_batch_by_id("batch-123")

    assert result["batch_number"] == "B001"
    assert result["medicine_name"] == "Paracetamol"


def test_get_available_stock(repository):
    repository.firestore.list_documents.return_value = [
        {
            "id": "batch-1",
            "medicine_id": "medicine-123",
            "expiry_date": "2099-12-31",
            "quantity": 50,
        },
        {
            "id": "batch-2",
            "medicine_id": "medicine-123",
            "expiry_date": "2000-01-01",
            "quantity": 20,
        },
    ]

    result = repository.get_available_stock("medicine-123")

    assert result == 50


def test_deduct_stock_requires_transaction(repository):
    with pytest.raises(NotImplementedError, match="atomic Firestore"):
        repository.deduct_stock("batch-123", 5)
