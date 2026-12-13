
from unittest.mock import MagicMock, patch

import pytest

from services.alert_service import AlertService
from services.mode_manager import OFFLINE_MODE, ONLINE_MODE


@pytest.fixture
def service():
    with patch(
        "services.alert_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = AlertService()

    instance.alert_repository = MagicMock()
    instance.inventory_service = MagicMock()
    instance.expiry_service = MagicMock()

    return instance


def test_selects_sqlite_repository_offline():
    with patch(
        "services.alert_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = AlertService()

    assert instance.alert_repository.__class__.__module__.startswith(
        "database.repositories"
    )


def test_selects_firestore_repository_online():
    with patch(
        "services.alert_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance = AlertService()

    assert instance.alert_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_to_online():
    with patch(
        "services.alert_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = AlertService()

    with patch(
        "services.alert_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance._ensure_repositories()

    assert instance._current_mode == ONLINE_MODE
    assert instance.alert_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_back_to_offline():
    with patch(
        "services.alert_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = AlertService()

    with patch(
        "services.alert_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance._ensure_repositories()

    with patch(
        "services.alert_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance._ensure_repositories()

    assert instance._current_mode == OFFLINE_MODE
    assert instance.alert_repository.__class__.__module__.startswith(
        "database.repositories"
    )


def test_builds_low_stock_alert(service):
    service.inventory_service.get_all_inventory.return_value = [
        {
            "medicine_id": 1,
            "medicine_name": "Paracetamol",
            "available_stock": 5,
            "minimum_stock": 10,
        }
    ]

    service.expiry_service.get_expired_batches.return_value = []
    service.expiry_service.get_expiring_batches.return_value = []

    alerts = service._build_alerts()

    assert len(alerts) == 1
    alert = list(alerts.values())[0]

    assert alert["alert_type"] == "low_stock"
    assert alert["medicine_id"] == 1


def test_builds_out_of_stock_alert(service):
    service.inventory_service.get_all_inventory.return_value = [
        {
            "medicine_id": 2,
            "medicine_name": "Aspirin",
            "available_stock": 0,
            "minimum_stock": 10,
        }
    ]

    service.expiry_service.get_expired_batches.return_value = []
    service.expiry_service.get_expiring_batches.return_value = []

    alerts = service._build_alerts()

    assert len(alerts) == 1
    assert list(alerts.values())[0]["alert_type"] == "out_of_stock"


def test_builds_expired_batch_alert(service):
    service.inventory_service.get_all_inventory.return_value = []
    service.expiry_service.get_expired_batches.return_value = [
        {
            "medicine_id": 1,
            "batch_id": 10,
            "medicine_name": "Paracetamol",
            "batch_number": "B001",
        }
    ]
    service.expiry_service.get_expiring_batches.return_value = []

    alerts = service._build_alerts()

    assert len(alerts) == 1
    assert list(alerts.values())[0]["alert_type"] == "expired"


def test_builds_near_expiry_alert(service):
    service.inventory_service.get_all_inventory.return_value = []
    service.expiry_service.get_expired_batches.return_value = []
    service.expiry_service.get_expiring_batches.return_value = [
        {
            "medicine_id": 1,
            "batch_id": 20,
            "medicine_name": "Paracetamol",
            "batch_number": "B002",
            "expiry_date": "2027-01-15",
        }
    ]

    alerts = service._build_alerts(30)

    assert len(alerts) == 1
    assert list(alerts.values())[0]["alert_type"] == "near_expiry"


def test_rejects_invalid_near_expiry_days(service):
    with pytest.raises(ValueError):
        service._build_alerts(-1)

    with pytest.raises(ValueError):
        service._build_alerts(1.5)


def test_generate_alerts_creates_missing_alerts(service):
    service.inventory_service.get_all_inventory.return_value = [
        {
            "medicine_id": 1,
            "medicine_name": "Paracetamol",
            "available_stock": 2,
            "minimum_stock": 10,
        }
    ]

    service.expiry_service.get_expired_batches.return_value = []
    service.expiry_service.get_expiring_batches.return_value = []
    service.alert_repository.get_all_alerts.return_value = []

    result = service.generate_alerts()

    service.alert_repository.add_alert.assert_called_once()

    assert result == {
        "created": 1,
        "deactivated": 0,
        "active_conditions": 1,
    }


def test_generate_alerts_does_not_create_duplicates(service):
    service.inventory_service.get_all_inventory.return_value = [
        {
            "medicine_id": 1,
            "medicine_name": "Paracetamol",
            "available_stock": 2,
            "minimum_stock": 10,
        }
    ]

    service.expiry_service.get_expired_batches.return_value = []
    service.expiry_service.get_expiring_batches.return_value = []

    service.alert_repository.get_all_alerts.return_value = [
        {
            "alert_id": "alert-1",
            "medicine_id": 1,
            "batch_id": None,
            "alert_type": "low_stock",
            "message": "Existing alert",
        }
    ]

    result = service.generate_alerts()

    service.alert_repository.add_alert.assert_not_called()

    assert result["created"] == 0
    assert result["deactivated"] == 0
    assert result["active_conditions"] == 1


def test_generate_alerts_deactivates_resolved_alerts(service):
    service.inventory_service.get_all_inventory.return_value = []
    service.expiry_service.get_expired_batches.return_value = []
    service.expiry_service.get_expiring_batches.return_value = []

    service.alert_repository.get_all_alerts.return_value = [
        {
            "alert_id": "alert-1",
            "medicine_id": 1,
            "batch_id": None,
            "alert_type": "low_stock",
            "message": "Old alert",
        }
    ]

    service.alert_repository.deactivate_alert.return_value = 1

    result = service.generate_alerts()

    service.alert_repository.deactivate_alert.assert_called_once_with(
        "alert-1"
    )

    assert result["created"] == 0
    assert result["deactivated"] == 1
    assert result["active_conditions"] == 0


def test_get_active_alerts(service):
    service.get_active_alerts()

    service.alert_repository.get_all_alerts.assert_called_once()


def test_get_alerts_by_type(service):
    service.get_alerts_by_type("low_stock")

    service.alert_repository.get_alerts_by_type.assert_called_once_with(
        "low_stock"
    )


def test_get_alerts_by_medicine(service):
    service.get_alerts_by_medicine(1)

    service.alert_repository.get_alerts_by_medicine.assert_called_once_with(
        1
    )


def test_deactivate_alert(service):
    service.deactivate_alert("alert-1")

    service.alert_repository.deactivate_alert.assert_called_once_with(
        "alert-1"
    )
