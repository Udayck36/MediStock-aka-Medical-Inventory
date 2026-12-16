
import pytest

from firebase.repositories.inventory_alert_repository import (
    InventoryAlertRepository,
)


@pytest.fixture
def firestore():
    class FakeFirestore:
        def __init__(self):
            self.documents = {"inventory_alerts": {}}

        def create_document(self, collection, data, document_id=None):
            self.documents[collection][document_id] = {
                **data,
                "id": document_id,
            }
            return document_id

        def get_document(self, collection, document_id):
            return self.documents[collection].get(document_id)

        def list_documents(self, collection, page_size=100):
            return list(self.documents[collection].values())

        def update_document(self, collection, document_id, data):
            if document_id not in self.documents[collection]:
                return None
            self.documents[collection][document_id].update(data)
            return self.documents[collection][document_id]

    return FakeFirestore()


@pytest.fixture
def repository(firestore):
    return InventoryAlertRepository(firestore), firestore


def test_add_alert(repository):
    repo, firestore = repository

    alert_id = repo.add_alert(
        medicine_id="medicine-1",
        alert_type="low_stock",
        message="Stock is low",
        batch_id="batch-1",
    )

    alert = firestore.documents["inventory_alerts"][alert_id]

    assert alert["medicine_id"] == "medicine-1"
    assert alert["batch_id"] == "batch-1"
    assert alert["alert_type"] == "low_stock"
    assert alert["message"] == "Stock is low"
    assert alert["is_active"] is True
    assert alert["created_at"]


def test_add_alert_without_batch(repository):
    repo, firestore = repository

    alert_id = repo.add_alert(
        medicine_id="medicine-1",
        alert_type="expired",
        message="Medicine expired",
    )

    alert = firestore.documents["inventory_alerts"][alert_id]

    assert alert["batch_id"] is None


def test_add_alert_rejects_invalid_type(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.add_alert("medicine-1", "invalid", "Test alert")


def test_add_alert_rejects_empty_message(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.add_alert("medicine-1", "low_stock", " ")


def test_add_alert_requires_medicine_id(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.add_alert("", "low_stock", "Stock is low")


def test_get_alert_by_id(repository):
    repo, _ = repository

    alert_id = repo.add_alert(
        "medicine-1",
        "low_stock",
        "Stock is low",
    )

    result = repo.get_alert_by_id(alert_id)

    assert result["id"] == alert_id


def test_get_all_alerts_excludes_inactive(repository):
    repo, firestore = repository

    active_id = repo.add_alert(
        "medicine-1", "low_stock", "Active alert"
    )
    inactive_id = repo.add_alert(
        "medicine-2", "expired", "Inactive alert"
    )

    firestore.documents["inventory_alerts"][inactive_id][
        "is_active"
    ] = False

    result = repo.get_all_alerts()

    assert len(result) == 1
    assert result[0]["id"] == active_id


def test_get_all_alerts_includes_inactive(repository):
    repo, firestore = repository

    repo.add_alert("medicine-1", "low_stock", "Active")
    inactive_id = repo.add_alert(
        "medicine-2", "expired", "Inactive"
    )

    firestore.documents["inventory_alerts"][inactive_id][
        "is_active"
    ] = False

    result = repo.get_all_alerts(include_inactive=True)

    assert len(result) == 2


def test_get_alerts_by_medicine(repository):
    repo, _ = repository

    repo.add_alert("medicine-1", "low_stock", "Alert 1")
    repo.add_alert("medicine-2", "expired", "Alert 2")

    result = repo.get_alerts_by_medicine("medicine-1")

    assert len(result) == 1
    assert result[0]["medicine_id"] == "medicine-1"


def test_get_alerts_by_type(repository):
    repo, _ = repository

    repo.add_alert("medicine-1", "low_stock", "Alert 1")
    repo.add_alert("medicine-2", "expired", "Alert 2")
    repo.add_alert("medicine-3", "low_stock", "Alert 3")

    result = repo.get_alerts_by_type("low_stock")

    assert len(result) == 2


def test_get_alerts_by_type_rejects_invalid_type(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.get_alerts_by_type("invalid")


def test_deactivate_alert(repository):
    repo, firestore = repository

    alert_id = repo.add_alert(
        "medicine-1",
        "low_stock",
        "Stock is low",
    )

    result = repo.deactivate_alert(alert_id)

    assert result == 1
    assert (
        firestore.documents["inventory_alerts"][alert_id]["is_active"]
        is False
    )


def test_deactivate_missing_alert(repository):
    repo, _ = repository

    assert repo.deactivate_alert("missing-alert") == 0


def test_deactivate_already_inactive_alert(repository):
    repo, firestore = repository

    alert_id = repo.add_alert(
        "medicine-1",
        "low_stock",
        "Stock is low",
    )

    firestore.documents["inventory_alerts"][alert_id][
        "is_active"
    ] = False

    assert repo.deactivate_alert(alert_id) == 0


def test_get_alert_by_id_requires_id(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.get_alert_by_id("")


def test_get_alerts_by_medicine_requires_id(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.get_alerts_by_medicine("")


def test_deactivate_alert_requires_id(repository):
    repo, _ = repository

    with pytest.raises(ValueError):
        repo.deactivate_alert("")
