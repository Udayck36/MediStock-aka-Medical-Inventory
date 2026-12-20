
import pytest
from unittest.mock import MagicMock, patch

from firebase.repositories.medicine_repository import MedicineRepository


@pytest.fixture
def repository():
    with patch(
        "firebase.repositories.medicine_repository.FirestoreService"
    ) as firestore_mock:
        repo = MedicineRepository()
        repo.firestore = firestore_mock.return_value
        yield repo


def test_add_medicine(repository):
    repository.add_medicine(
        medicine_name="Paracetamol",
        category="Tablet",
        minimum_stock=10,
    )

    repository.firestore.create_document.assert_called_once()

    call_data = repository.firestore.create_document.call_args.kwargs

    assert call_data["collection"] == "medicines"
    assert call_data["data"]["medicine_name"] == "Paracetamol"
    assert call_data["data"]["minimum_stock"] == 10
    assert call_data["data"]["is_active"] is True


def test_add_medicine_rejects_empty_name(repository):
    with pytest.raises(ValueError, match="Medicine name cannot be empty"):
        repository.add_medicine("")


def test_add_medicine_rejects_negative_minimum_stock(repository):
    with pytest.raises(ValueError, match="Minimum stock"):
        repository.add_medicine("Paracetamol", minimum_stock=-1)


def test_get_all_medicines(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "1", "medicine_name": "Zinc", "is_active": True},
        {"id": "2", "medicine_name": "Aspirin", "is_active": True},
        {"id": "3", "medicine_name": "Inactive", "is_active": False},
    ]

    medicines = repository.get_all_medicines()

    assert len(medicines) == 2
    assert medicines[0]["medicine_name"] == "Aspirin"
    assert medicines[1]["medicine_name"] == "Zinc"


def test_get_all_medicines_including_inactive(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "1", "medicine_name": "Aspirin", "is_active": True},
        {"id": "2", "medicine_name": "Inactive", "is_active": False},
    ]

    medicines = repository.get_all_medicines(include_inactive=True)

    assert len(medicines) == 2


def test_get_medicine_by_id(repository):
    expected = {"id": "medicine-123", "medicine_name": "Paracetamol"}

    repository.firestore.get_document.return_value = expected

    result = repository.get_medicine_by_id("medicine-123")

    assert result == expected
    repository.firestore.get_document.assert_called_once_with(
        collection="medicines",
        document_id="medicine-123",
    )


def test_search_medicines(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "1", "medicine_name": "Paracetamol", "is_active": True},
        {"id": "2", "medicine_name": "Aspirin", "is_active": True},
    ]

    results = repository.search_medicines("para")

    assert len(results) == 1
    assert results[0]["medicine_name"] == "Paracetamol"


def test_search_medicines_rejects_empty_term(repository):
    with pytest.raises(ValueError, match="Enter a medicine name"):
        repository.search_medicines("  ")


def test_update_medicine(repository):
    repository.update_medicine(
        "medicine-123",
        medicine_name="Updated Medicine",
        minimum_stock=20,
    )

    repository.firestore.update_document.assert_called_once()

    call_data = repository.firestore.update_document.call_args.kwargs

    assert call_data["collection"] == "medicines"
    assert call_data["document_id"] == "medicine-123"
    assert call_data["data"]["medicine_name"] == "Updated Medicine"
    assert call_data["data"]["minimum_stock"] == 20


def test_update_medicine_rejects_invalid_field(repository):
    with pytest.raises(ValueError, match="Invalid medicine fields"):
        repository.update_medicine(
            "medicine-123",
            invalid_field="value",
        )


def test_deactivate_medicine(repository):
    repository.deactivate_medicine("medicine-123")

    repository.firestore.update_document.assert_called_once()

    call_data = repository.firestore.update_document.call_args.kwargs

    assert call_data["collection"] == "medicines"
    assert call_data["document_id"] == "medicine-123"
    assert call_data["data"]["is_active"] is False
