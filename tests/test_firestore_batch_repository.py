
from datetime import date
from unittest.mock import Mock

import pytest

from firebase.repositories.batch_repository import (
    FirestoreBatchRepository,
)


@pytest.fixture
def firestore():
    return Mock()


@pytest.fixture
def repository(firestore):
    return FirestoreBatchRepository(firestore)


def test_create_batch(repository, firestore):
    data = {
        "medicine_id": "med-123",
        "quantity": 50,
        "expiry_date": "2099-12-31",
    }

    repository.create_batch("batch-123", data)

    firestore.create_document.assert_called_once_with(
        "medicine_batches",
        data,
        "batch-123",
    )


def test_add_batch_rejects_manufacturing_date_after_expiry(repository, firestore):
    firestore.get_document.return_value = {"medicine_name": "Medicine"}

    with pytest.raises(
        ValueError,
        match="Manufacturing date must be earlier than expiry date",
    ):
        repository.add_batch(
            medicine_id="med-123",
            batch_number="B001",
            manufacturing_date="2026-05-01",
            expiry_date="2026-05-01",
            purchase_price=1,
            selling_price=2,
        )

    firestore.create_document.assert_not_called()


def test_update_batch_rejects_manufacturing_date_not_before_expiry(
    repository,
    firestore,
):
    firestore.get_document.return_value = {
        "manufacturing_date": "2026-01-01",
        "expiry_date": "2026-12-31",
        "purchase_price": 1,
        "selling_price": 2,
    }

    with pytest.raises(
        ValueError,
        match="Manufacturing date must be earlier than expiry date",
    ):
        repository.update_batch(
            "batch-123",
            manufacturing_date="2026-12-31",
        )

    firestore.update_document.assert_not_called()


def test_update_batch_rejects_expiry_before_existing_manufacturing(
    repository,
    firestore,
):
    firestore.get_document.return_value = {
        "manufacturing_date": "2026-06-01",
        "expiry_date": "2026-12-31",
        "purchase_price": 1,
        "selling_price": 2,
    }

    with pytest.raises(
        ValueError,
        match="Manufacturing date must be earlier than expiry date",
    ):
        repository.update_batch(
            "batch-123",
            expiry_date="2026-05-31",
        )

    firestore.update_document.assert_not_called()


def test_get_batch(repository, firestore):
    firestore.get_document.return_value = {
        "medicine_id": "med-123",
        "quantity": 50,
        "expiry_date": "2099-12-31",
    }

    firestore.get_document.side_effect = [
        {
            "medicine_id": "med-123",
            "quantity": 50,
            "expiry_date": "2099-12-31",
        },
        {"medicine_name": "Paracetamol"},
    ]

    result = repository.get_batch("batch-123")

    assert result["medicine_id"] == "med-123"
    assert result["medicine_name"] == "Paracetamol"

    assert firestore.get_document.call_count == 2


def test_get_batch_not_found(repository, firestore):
    firestore.get_document.return_value = None

    result = repository.get_batch("batch-123")

    assert result is None


def test_get_all_batches(repository, firestore):
    firestore.list_documents.return_value = []

    result = repository.get_all_batches()

    assert result == []

    firestore.list_documents.assert_called_once_with(
        "medicine_batches",
        page_size=100,
    )


def test_get_all_batches_with_medicine_name(repository, firestore):
    firestore.list_documents.return_value = [
        {
            "medicine_id": "med-123",
            "batch_number": "B001",
            "quantity": 50,
            "created_at": "2026-01-01",
        }
    ]

    firestore.get_document.return_value = {
        "medicine_name": "Paracetamol"
    }

    result = repository.get_all_batches()

    assert len(result) == 1
    assert result[0]["medicine_name"] == "Paracetamol"


def test_update_batch(repository, firestore):
    firestore.get_document.return_value = {
        "purchase_price": 10,
        "selling_price": 15,
        "quantity": 50,
    }

    data = {"quantity": 40}

    repository.update_batch("batch-123", data)

    actual_data = firestore.update_document.call_args.args[2]

    assert actual_data["quantity"] == 40
    assert "updated_at" in actual_data

    firestore.update_document.assert_called_once()


def test_update_batch_not_found(repository, firestore):
    firestore.get_document.return_value = None

    result = repository.update_batch(
        "batch-123",
        {"quantity": 40},
    )

    assert result == 0
    firestore.update_document.assert_not_called()


def test_delete_batch(repository, firestore):
    repository.delete_batch("batch-123")

    firestore.delete_document.assert_called_once_with(
        "medicine_batches",
        "batch-123",
    )


def test_search_batches(repository, firestore):
    firestore.list_documents.return_value = [
        {
            "batch_number": "B001",
            "medicine_id": "med-123",
            "medicine_name": "Paracetamol",
        },
        {
            "batch_number": "B002",
            "medicine_id": "med-456",
            "medicine_name": "Ibuprofen",
        },
        {
            "batch_number": "B003",
            "medicine_id": "med-123",
            "medicine_name": "Paracetamol",
        },
    ]

    result = repository.search_batches("med-123")

    assert len(result) == 2
    assert all(
        batch["medicine_id"] == "med-123"
        for batch in result
    )


def test_get_batches_by_medicine(repository, firestore):
    firestore.list_documents.return_value = [
        {
            "batch_number": "B001",
            "medicine_id": "med-123",
            "expiry_date": "2099-12-31",
            "quantity": 50,
        },
    ]

    result = repository.get_batches_by_medicine("med-123")

    assert len(result) == 1


def test_get_available_stock(repository, firestore):
    firestore.list_documents.return_value = [
        {
            "medicine_id": "med-123",
            "quantity": 50,
            "expiry_date": "2099-12-31",
        },
        {
            "medicine_id": "med-123",
            "quantity": 20,
            "expiry_date": "2000-01-01",
        },
    ]

    result = repository.get_available_stock("med-123")

    assert result == 50


def test_get_expired_batches(repository, firestore):
    firestore.list_documents.return_value = [
        {
            "batch_number": "B001",
            "expiry_date": "2000-01-01",
            "quantity": 10,
        },
        {
            "batch_number": "B002",
            "expiry_date": "2099-12-31",
            "quantity": 20,
        },
        {
            "batch_number": "B003",
            "expiry_date": "2000-01-01",
            "quantity": 0,
        },
    ]

    result = repository.get_expired_batches()

    assert len(result) == 1
    assert result[0]["batch_number"] == "B001"


def test_get_near_expiry_batches(repository, firestore):
    today = date.today()

    firestore.list_documents.return_value = [
        {
            "batch_number": "B001",
            "expiry_date": today.isoformat(),
            "quantity": 10,
        },
        {
            "batch_number": "B002",
            "expiry_date": "2099-12-31",
            "quantity": 20,
        },
        {
            "batch_number": "B003",
            "expiry_date": today.isoformat(),
            "quantity": 0,
        },
    ]

    result = repository.get_near_expiry_batches(days=30)

    assert len(result) == 1
    assert result[0]["batch_number"] == "B001"


def test_deduct_stock(repository, firestore):
    transaction = {"state": "active"}

    batch = {
        "batch_number": "B001",
        "medicine_id": "med-123",
        "quantity": 50,
        "expiry_date": "2099-12-31",
    }

    firestore.get_document_in_transaction.return_value = batch

    result = repository.deduct_stock(
        transaction,
        "batch-123",
        5,
    )

    firestore.get_document_in_transaction.assert_called_once_with(
        transaction,
        "medicine_batches",
        "batch-123",
    )

    firestore.update_document_in_transaction.assert_called_once_with(
        transaction,
        "medicine_batches",
        "batch-123",
        {"quantity": 45},
    )

    assert result["quantity"] == 45


def test_deduct_stock_rejects_invalid_quantity(repository, firestore):
    with pytest.raises(ValueError, match="positive integer"):
        repository.deduct_stock({}, "batch-123", 0)

    firestore.get_document_in_transaction.assert_not_called()


def test_deduct_stock_rejects_missing_batch(repository, firestore):
    firestore.get_document_in_transaction.return_value = None

    with pytest.raises(ValueError, match="Batch not found"):
        repository.deduct_stock(
            {"state": "active"},
            "batch-123",
            5,
        )

    firestore.update_document_in_transaction.assert_not_called()


def test_deduct_stock_rejects_insufficient_stock(repository, firestore):
    firestore.get_document_in_transaction.return_value = {
        "quantity": 3,
        "expiry_date": "2099-12-31",
    }

    with pytest.raises(ValueError, match="Insufficient stock"):
        repository.deduct_stock(
            {"state": "active"},
            "batch-123",
            5,
        )

    firestore.update_document_in_transaction.assert_not_called()


def test_deduct_stock_rejects_expired_batch(repository, firestore):
    firestore.get_document_in_transaction.return_value = {
        "quantity": 50,
        "expiry_date": "2000-01-01",
    }

    with pytest.raises(ValueError, match="expired"):
        repository.deduct_stock(
            {"state": "active"},
            "batch-123",
            5,
        )

    firestore.update_document_in_transaction.assert_not_called()
