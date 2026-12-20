
import pytest
from unittest.mock import patch

from firebase.repositories.sales_repository import SalesRepository


@pytest.fixture
def repository():
    with patch(
        "firebase.repositories.sales_repository.FirestoreService"
    ) as firestore_mock:
        repo = SalesRepository()
        repo.firestore = firestore_mock.return_value
        yield repo


def test_get_sale_by_id(repository):
    expected = {
        "id": "sale-123",
        "payment_type": "cash",
        "total_amount": 100,
    }

    repository.firestore.get_document.return_value = expected

    result = repository.get_sale_by_id("sale-123")

    repository.firestore.get_document.assert_called_once_with(
        collection="sales",
        document_id="sale-123",
    )
    assert result == expected


def test_get_all_sales_newest_first(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "sale-1", "sale_date": "2026-12-08"},
        {"id": "sale-2", "sale_date": "2026-12-10"},
        {"id": "sale-3", "sale_date": "2026-12-09"},
    ]

    result = repository.get_all_sales()

    assert [sale["id"] for sale in result] == [
        "sale-2",
        "sale-3",
        "sale-1",
    ]


def test_get_sales_by_customer(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "sale-1", "customer_id": "customer-1"},
        {"id": "sale-2", "customer_id": "customer-2"},
        {"id": "sale-3", "customer_id": "customer-1"},
    ]

    result = repository.get_sales_by_customer("customer-1")

    assert len(result) == 2
    assert all(
        sale["customer_id"] == "customer-1"
        for sale in result
    )


def test_get_sales_by_date_range(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "sale-1", "sale_date": "2026-12-08T10:00:00"},
        {"id": "sale-2", "sale_date": "2026-12-10T12:00:00"},
        {"id": "sale-3", "sale_date": "2026-12-11T09:00:00"},
    ]

    result = repository.get_sales_by_date_range(
        "2026-12-08",
        "2026-12-10",
    )

    assert [sale["id"] for sale in result] == [
        "sale-2",
        "sale-1",
    ]


def test_get_sales_by_date_range_rejects_missing_dates(repository):
    with pytest.raises(ValueError, match="Start date and end date"):
        repository.get_sales_by_date_range("", "2026-12-10")


def test_get_sales_by_date_range_rejects_invalid_order(repository):
    with pytest.raises(ValueError, match="cannot be after"):
        repository.get_sales_by_date_range(
            "2026-12-11",
            "2026-12-10",
        )


def test_get_sale_items(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "item-1", "sale_id": "sale-1", "created_at": "2026-12-08T10:00:00"},
        {"id": "item-2", "sale_id": "sale-2", "created_at": "2026-12-08T11:00:00"},
        {"id": "item-3", "sale_id": "sale-1", "created_at": "2026-12-08T12:00:00"},
    ]

    result = repository.get_sale_items("sale-1")

    assert [item["id"] for item in result] == [
        "item-1",
        "item-3",
    ]


def test_add_sale_rejects_invalid_payment_type(repository):
    with pytest.raises(ValueError, match="Payment type"):
        repository.add_sale(
            "upi",
            100,
        )


def test_add_sale_rejects_negative_amount(repository):
    with pytest.raises(ValueError, match="Total amount"):
        repository.add_sale(
            "cash",
            -100,
        )


def test_add_sale_rejects_credit_without_customer(repository):
    with pytest.raises(ValueError, match="customer is required"):
        repository.add_sale(
            "credit",
            100,
        )


def test_add_sale_requires_atomic_transaction(repository):
    with pytest.raises(NotImplementedError, match="atomic Firestore"):
        repository.add_sale(
            "cash",
            100,
        )


def test_add_sale_item_rejects_invalid_quantity(repository):
    with pytest.raises(ValueError, match="positive integer"):
        repository.add_sale_item(
            "sale-1",
            "batch-1",
            "Paracetamol",
            "B001",
            0,
            10,
            8,
            10,
        )


def test_add_sale_item_rejects_missing_medicine_snapshot(repository):
    with pytest.raises(ValueError, match="Medicine name snapshot"):
        repository.add_sale_item(
            "sale-1",
            "batch-1",
            " ",
            "B001",
            1,
            10,
            8,
            10,
        )


def test_add_sale_item_rejects_missing_batch_snapshot(repository):
    with pytest.raises(ValueError, match="Batch number snapshot"):
        repository.add_sale_item(
            "sale-1",
            "batch-1",
            "Paracetamol",
            " ",
            1,
            10,
            8,
            10,
        )


def test_add_sale_item_rejects_negative_price(repository):
    with pytest.raises(ValueError, match="Unit selling price"):
        repository.add_sale_item(
            "sale-1",
            "batch-1",
            "Paracetamol",
            "B001",
            1,
            -10,
            8,
            10,
        )


def test_add_sale_item_requires_atomic_transaction(repository):
    with pytest.raises(NotImplementedError, match="atomic"):
        repository.add_sale_item(
            "sale-1",
            "batch-1",
            "Paracetamol",
            "B001",
            1,
            10,
            8,
            10,
        )
