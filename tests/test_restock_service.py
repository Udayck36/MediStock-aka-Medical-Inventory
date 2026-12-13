
from unittest.mock import MagicMock, patch

import pytest

from services.restock_service import RestockService
from services.mode_manager import OFFLINE_MODE, ONLINE_MODE


@pytest.fixture
def service():
    with patch(
        "services.restock_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = RestockService()

    instance.medicine_repository = MagicMock()
    instance.batch_repository = MagicMock()
    instance.inventory_service = MagicMock()

    return instance


def test_selects_sqlite_repositories_offline():
    with patch(
        "services.restock_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = RestockService()

    assert instance.medicine_repository.__class__.__module__.startswith(
        "database.repositories"
    )
    assert instance.batch_repository.__class__.__module__.startswith(
        "database.repositories"
    )


def test_selects_firestore_repositories_online():
    with patch(
        "services.restock_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance = RestockService()

    assert instance.medicine_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )
    assert instance.batch_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_to_online():
    with patch(
        "services.restock_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = RestockService()

    with patch(
        "services.restock_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance._ensure_repositories()

    assert instance._repository_mode == ONLINE_MODE
    assert instance.medicine_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_back_to_offline():
    with patch(
        "services.restock_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = RestockService()

    with patch(
        "services.restock_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance._ensure_repositories()

    with patch(
        "services.restock_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance._ensure_repositories()

    assert instance._repository_mode == OFFLINE_MODE
    assert instance.medicine_repository.__class__.__module__.startswith(
        "database.repositories"
    )


def test_get_restock_recommendations(service):
    service.inventory_service.get_all_inventory.return_value = [
        {
            "medicine_id": 1,
            "medicine_name": "Paracetamol",
            "available_stock": 5,
            "minimum_stock": 20,
        },
        {
            "medicine_id": 2,
            "medicine_name": "Cetirizine",
            "available_stock": 30,
            "minimum_stock": 10,
        },
    ]

    service.batch_repository.get_batches_by_medicine.return_value = [
        {
            "purchase_price": 5.0,
            "received_date": "2026-12-01",
        },
        {
            "purchase_price": 6.0,
            "received_date": "2026-12-10",
        },
    ]

    result = service.get_restock_recommendations()

    assert len(result) == 1
    assert result[0]["medicine_id"] == 1
    assert result[0]["recommended_quantity"] == 15
    assert result[0]["estimated_unit_cost"] == 6.0
    assert result[0]["estimated_total_cost"] == 90.0


def test_ignores_batches_without_purchase_price(service):
    service.inventory_service.get_all_inventory.return_value = [
        {
            "medicine_id": 1,
            "medicine_name": "Paracetamol",
            "available_stock": 5,
            "minimum_stock": 20,
        }
    ]

    service.batch_repository.get_batches_by_medicine.return_value = [
        {
            "purchase_price": None,
            "received_date": "2026-12-10",
        }
    ]

    result = service.get_restock_recommendations()

    assert result[0]["estimated_unit_cost"] is None
    assert result[0]["estimated_total_cost"] is None


def test_get_restock_recommendation_for_active_medicine(service):
    service.medicine_repository.get_medicine_by_id.return_value = {
        "medicine_id": 1,
        "medicine_name": "Paracetamol",
        "minimum_stock": 20,
        "is_active": True,
    }

    recommendation = {
        "medicine_id": 1,
        "recommended_quantity": 15,
    }

    service.get_restock_recommendations = MagicMock(
        return_value=[recommendation]
    )

    result = service.get_restock_recommendation(1)

    assert result == recommendation


def test_rejects_missing_medicine(service):
    service.medicine_repository.get_medicine_by_id.return_value = None

    with pytest.raises(ValueError, match="Active medicine not found"):
        service.get_restock_recommendation(999)


def test_rejects_inactive_medicine(service):
    service.medicine_repository.get_medicine_by_id.return_value = {
        "medicine_id": 1,
        "medicine_name": "Paracetamol",
        "minimum_stock": 20,
        "is_active": False,
    }

    with pytest.raises(ValueError, match="Active medicine not found"):
        service.get_restock_recommendation(1)


def test_returns_zero_restock_when_stock_is_sufficient(service):
    service.medicine_repository.get_medicine_by_id.return_value = {
        "medicine_id": 1,
        "medicine_name": "Paracetamol",
        "minimum_stock": 10,
        "is_active": True,
    }

    service.get_restock_recommendations = MagicMock(return_value=[])
    service.batch_repository.get_available_stock.return_value = 15

    result = service.get_restock_recommendation(1)

    assert result["recommended_quantity"] == 0
    assert result["available_stock"] == 15
    assert result["estimated_total_cost"] == 0


def test_get_total_restock_estimate(service):
    service.get_restock_recommendations = MagicMock(
        return_value=[
            {"estimated_total_cost": 100.0},
            {"estimated_total_cost": 50.0},
            {"estimated_total_cost": None},
        ]
    )

    result = service.get_total_restock_estimate()

    assert result["total_medicines"] == 3
    assert result["estimated_cost"] == 150.0
    assert result["medicines_without_price"] == 1
