
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from services.expiry_service import ExpiryService
from services.mode_manager import OFFLINE_MODE, ONLINE_MODE


@pytest.fixture
def service():
    with patch(
        "services.expiry_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = ExpiryService()

    instance.batch_repository = MagicMock()
    return instance


# ==========================================
# Repository Selection and Mode Switching
# ==========================================

def test_selects_sqlite_repository_offline():
    with patch(
        "services.expiry_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = ExpiryService()

    assert instance.batch_repository.__class__.__module__.startswith(
        "database.repositories"
    )


def test_selects_firestore_repository_online():
    with patch(
        "services.expiry_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance = ExpiryService()

    assert instance.batch_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_to_online():
    with patch(
        "services.expiry_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = ExpiryService()

    with patch(
        "services.expiry_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance._ensure_repository()

    assert instance._repository_mode == ONLINE_MODE
    assert instance.batch_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_back_to_offline():
    with patch(
        "services.expiry_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = ExpiryService()

    with patch(
        "services.expiry_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance._ensure_repository()

    with patch(
        "services.expiry_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance._ensure_repository()

    assert instance._repository_mode == OFFLINE_MODE
    assert instance.batch_repository.__class__.__module__.startswith(
        "database.repositories"
    )


# ==========================================
# Expired and Expiring Batch Retrieval
# ==========================================

def test_get_expired_batches(service):
    expected = [{"batch_id": 1, "quantity": 5}]

    service.batch_repository.get_expired_batches.return_value = expected

    result = service.get_expired_batches()

    assert result == expected
    service.batch_repository.get_expired_batches.assert_called_once()


def test_get_expiring_batches(service):
    expected = [{"batch_id": 2, "quantity": 10}]

    service.batch_repository.get_expiring_batches.return_value = expected

    result = service.get_expiring_batches(days=15)

    assert result == expected
    service.batch_repository.get_expiring_batches.assert_called_once_with(15)


@pytest.mark.parametrize(
    "days",
    [-1, 1.5, "30", None, True]
)
def test_rejects_invalid_expiring_days(service, days):
    with pytest.raises(ValueError, match="non-negative integer"):
        service.get_expiring_batches(days)


# ==========================================
# Days Until Expiry
# ==========================================

def test_get_days_until_expiry_with_string(service):
    future_date = date.today() + timedelta(days=10)

    result = service.get_days_until_expiry(future_date.isoformat())

    assert result == 10


def test_get_days_until_expiry_with_date_object(service):
    future_date = date.today() + timedelta(days=5)

    result = service.get_days_until_expiry(future_date)

    assert result == 5


def test_get_days_until_expiry_with_datetime(service):
    future_date = date.today() + timedelta(days=3)

    future_datetime = datetime.combine(
        future_date,
        datetime.min.time()
    )

    result = service.get_days_until_expiry(future_datetime)

    assert result == 3


def test_rejects_invalid_expiry_date_type(service):
    with pytest.raises(ValueError, match="valid date string"):
        service.get_days_until_expiry(123)


def test_rejects_invalid_expiry_date_format(service):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        service.get_days_until_expiry("12/31/2026")


# ==========================================
# Batch Expiry Status
# ==========================================

def test_get_batch_expiry_status_expired(service):
    yesterday = date.today() - timedelta(days=1)

    service.batch_repository.get_batch_by_id.return_value = {
        "batch_id": 1,
        "batch_number": "B001",
        "medicine_name": "Paracetamol",
        "expiry_date": yesterday.isoformat(),
        "quantity": 20,
    }

    result = service.get_batch_expiry_status(1)

    assert result["status"] == "expired"
    assert result["days_remaining"] == -1


def test_get_batch_expiry_status_expires_today(service):
    service.batch_repository.get_batch_by_id.return_value = {
        "batch_id": 1,
        "batch_number": "B001",
        "medicine_name": "Paracetamol",
        "expiry_date": date.today().isoformat(),
        "quantity": 20,
    }

    result = service.get_batch_expiry_status(1)

    assert result["status"] == "expires_today"
    assert result["days_remaining"] == 0


def test_get_batch_expiry_status_valid(service):
    future_date = date.today() + timedelta(days=20)

    service.batch_repository.get_batch_by_id.return_value = {
        "batch_id": 1,
        "batch_number": "B001",
        "medicine_name": "Paracetamol",
        "expiry_date": future_date.isoformat(),
        "quantity": 20,
    }

    result = service.get_batch_expiry_status(1)

    assert result["status"] == "valid"
    assert result["days_remaining"] == 20


def test_get_batch_expiry_status_raises_when_batch_missing(service):
    service.batch_repository.get_batch_by_id.return_value = None

    with pytest.raises(ValueError, match="Batch not found"):
        service.get_batch_expiry_status(999)


# ==========================================
# Expiry Summary
# ==========================================

def test_get_expiry_summary(service):
    expired = [{"batch_id": 1}]
    expiring = [{"batch_id": 2}, {"batch_id": 3}]

    service.batch_repository.get_expired_batches.return_value = expired
    service.batch_repository.get_expiring_batches.return_value = expiring

    result = service.get_expiry_summary(days=30)

    assert result["expired_count"] == 1
    assert result["expiring_count"] == 2
    assert result["expired_batches"] == expired
    assert result["expiring_batches"] == expiring
