
from unittest.mock import MagicMock, patch

import pytest

from services.inventory_service import InventoryService
from services.mode_manager import OFFLINE_MODE, ONLINE_MODE


@pytest.fixture
def service():
    with patch(
        "services.inventory_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = InventoryService()

    instance.medicine_repository = MagicMock()
    instance.batch_repository = MagicMock()

    return instance


def test_selects_sqlite_repositories_offline():
    with patch(
        "services.inventory_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = InventoryService()

    assert instance.medicine_repository.__class__.__module__.startswith(
        "database.repositories"
    )
    assert instance.batch_repository.__class__.__module__.startswith(
        "database.repositories"
    )


def test_selects_firestore_repositories_online():
    with patch(
        "services.inventory_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance = InventoryService()

    assert instance.medicine_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )
    assert instance.batch_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_to_online():
    with patch(
        "services.inventory_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = InventoryService()

    with patch(
        "services.inventory_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance._ensure_repositories()

    assert instance._repository_mode == ONLINE_MODE
    assert instance.medicine_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_back_to_offline():
    with patch(
        "services.inventory_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = InventoryService()

    with patch(
        "services.inventory_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance._ensure_repositories()

    with patch(
        "services.inventory_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance._ensure_repositories()

    assert instance._repository_mode == OFFLINE_MODE
    assert instance.medicine_repository.__class__.__module__.startswith(
        "database.repositories"
    )


def test_get_all_inventory(service):
    service.medicine_repository.get_all_medicines.return_value = [
        {
            "medicine_id": 1,
            "medicine_name": "Paracetamol",
            "minimum_stock": 10,
        }
    ]

    service.batch_repository.get_batches_by_medicine.return_value = [
        {"quantity": 15},
        {"quantity": 5},
    ]

    service.batch_repository.get_available_stock.return_value = 18

    result = service.get_all_inventory()

    assert result == [
        {
            "medicine_id": 1,
            "medicine_name": "Paracetamol",
            "minimum_stock": 10,
            "total_stock": 20,
            "available_stock": 18,
        }
    ]


def test_get_medicine_inventory(service):
    service.medicine_repository.get_medicine_by_id.return_value = {
        "medicine_id": 1,
        "medicine_name": "Paracetamol",
        "minimum_stock": 10,
    }

    batches = [{"quantity": 20}]

    service.batch_repository.get_batches_by_medicine.return_value = batches
    service.batch_repository.get_available_stock.return_value = 18

    result = service.get_medicine_inventory(1)

    assert result["total_stock"] == 20
    assert result["available_stock"] == 18
    assert result["batches"] == batches


def test_get_medicine_inventory_not_found(service):
    service.medicine_repository.get_medicine_by_id.return_value = None

    with pytest.raises(ValueError, match="Medicine not found"):
        service.get_medicine_inventory(999)


def test_get_low_stock_medicines(service):
    service.get_all_inventory = MagicMock(return_value=[
        {"medicine_id": 1, "available_stock": 5, "minimum_stock": 10},
        {"medicine_id": 2, "available_stock": 20, "minimum_stock": 10},
        {"medicine_id": 3, "available_stock": 10, "minimum_stock": 10},
    ])

    result = service.get_low_stock_medicines()

    assert [item["medicine_id"] for item in result] == [1, 3]


def test_get_out_of_stock_medicines(service):
    service.get_all_inventory = MagicMock(return_value=[
        {"medicine_id": 1, "available_stock": 0},
        {"medicine_id": 2, "available_stock": 5},
        {"medicine_id": 3, "available_stock": 0},
    ])

    result = service.get_out_of_stock_medicines()

    assert [item["medicine_id"] for item in result] == [1, 3]


def test_get_expired_batches(service):
    batches = [{"batch_id": "B001"}]
    service.batch_repository.get_expired_batches.return_value = batches

    assert service.get_expired_batches() == batches


def test_get_expiring_batches(service):
    batches = [{"batch_id": "B002"}]
    service.batch_repository.get_expiring_batches.return_value = batches

    assert service.get_expiring_batches(days=15) == batches

    service.batch_repository.get_expiring_batches.assert_called_once_with(15)
