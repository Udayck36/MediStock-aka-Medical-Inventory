
import pytest
from unittest.mock import Mock

from services import medicine_service
from services.mode_manager import OFFLINE_MODE, ONLINE_MODE


def test_service_uses_sqlite_in_offline_mode(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: OFFLINE_MODE,
    )

    service = medicine_service.MedicineService()

    assert service.medicine_repository.__class__.__module__ == (
        "database.repositories.medicine_repository"
    )
    assert service.batch_repository.__class__.__module__ == (
        "database.repositories.batch_repository"
    )


def test_service_uses_firestore_in_online_mode(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: ONLINE_MODE,
    )

    service = medicine_service.MedicineService()

    assert service.medicine_repository.__class__.__module__ == (
        "firebase.repositories.medicine_repository"
    )
    assert service.batch_repository.__class__.__module__ == (
        "firebase.repositories.batch_repository"
    )


def test_existing_service_switches_to_online(monkeypatch):
    current_mode = OFFLINE_MODE

    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: current_mode,
    )

    service = medicine_service.MedicineService()

    current_mode = ONLINE_MODE
    service._ensure_repositories()

    assert service._repository_mode == ONLINE_MODE
    assert service.medicine_repository.__class__.__module__ == (
        "firebase.repositories.medicine_repository"
    )
    assert service.batch_repository.__class__.__module__ == (
        "firebase.repositories.batch_repository"
    )


def test_existing_service_switches_back_to_offline(monkeypatch):
    current_mode = ONLINE_MODE

    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: current_mode,
    )

    service = medicine_service.MedicineService()

    current_mode = OFFLINE_MODE
    service._ensure_repositories()

    assert service._repository_mode == OFFLINE_MODE
    assert service.medicine_repository.__class__.__module__ == (
        "database.repositories.medicine_repository"
    )


def test_add_medicine(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: OFFLINE_MODE,
    )

    service = medicine_service.MedicineService()
    service.medicine_repository = Mock()
    service.medicine_repository.add_medicine.return_value = 10

    result = service.add_medicine(
        medicine_name="Paracetamol",
        category="Tablet",
        minimum_stock=20,
    )

    assert result == 10
    service.medicine_repository.add_medicine.assert_called_once_with(
        medicine_name="Paracetamol",
        category="Tablet",
        manufacturer=None,
        description=None,
        minimum_stock=20,
        unit_name="unit",
        pack_name="pack",
        units_per_pack=1,
    )


def test_add_medicine_rejects_empty_name(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: OFFLINE_MODE,
    )

    service = medicine_service.MedicineService()

    with pytest.raises(ValueError, match="Medicine name cannot be empty"):
        service.add_medicine(" ")


def test_get_medicine_by_id(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: OFFLINE_MODE,
    )

    service = medicine_service.MedicineService()
    service.medicine_repository = Mock()

    expected = {"medicine_id": 1, "medicine_name": "Paracetamol"}
    service.medicine_repository.get_medicine_by_id.return_value = expected

    result = service.get_medicine_by_id(1)

    assert result == expected


def test_get_medicine_by_id_not_found(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: OFFLINE_MODE,
    )

    service = medicine_service.MedicineService()
    service.medicine_repository = Mock()
    service.medicine_repository.get_medicine_by_id.return_value = None

    with pytest.raises(ValueError, match="Medicine not found"):
        service.get_medicine_by_id(999)


def test_search_medicines_rejects_empty_term(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: OFFLINE_MODE,
    )

    service = medicine_service.MedicineService()

    with pytest.raises(ValueError, match="Enter a medicine name"):
        service.search_medicines(" ")


def test_get_available_stock(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: OFFLINE_MODE,
    )

    service = medicine_service.MedicineService()
    service.medicine_repository = Mock()
    service.batch_repository = Mock()

    service.medicine_repository.get_medicine_by_id.return_value = {
        "medicine_id": 1,
        "medicine_name": "Paracetamol",
    }
    service.batch_repository.get_available_stock.return_value = 75

    result = service.get_available_stock(1)

    assert result == 75
    service.batch_repository.get_available_stock.assert_called_once_with(1)


def test_get_medicine_with_stock(monkeypatch):
    monkeypatch.setattr(
        medicine_service,
        "get_current_mode",
        lambda: OFFLINE_MODE,
    )

    service = medicine_service.MedicineService()
    service.medicine_repository = Mock()
    service.batch_repository = Mock()

    medicine = {
        "medicine_id": 1,
        "medicine_name": "Paracetamol",
    }

    service.medicine_repository.get_medicine_by_id.return_value = medicine
    service.batch_repository.get_available_stock.return_value = 75

    result = service.get_medicine_with_stock(1)

    assert result == {
        "medicine": medicine,
        "available_stock": 75,
    }
