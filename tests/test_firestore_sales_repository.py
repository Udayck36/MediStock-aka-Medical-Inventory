
import pytest
from unittest.mock import patch

from firebase.repositories.sales_repository import SalesRepository


@pytest.fixture
def repository():
    with patch(
        "firebase.repositories.sales_repository.FirestoreService"
    ) as firestore_mock, patch(
        "firebase.repositories.sales_repository.CreditRepository"
    ) as credit_mock:

        repo = SalesRepository()
        repo.firestore = firestore_mock.return_value
        repo.credit_repository_mock = credit_mock.return_value

        repo.firestore.begin_transaction.return_value = {
            "state": "active",
            "writes": [],
        }

        yield repo


def valid_item(batch_id="batch-1", quantity=2):
    return {
        "batch_id": batch_id,
        "medicine_name_snapshot": "Paracetamol",
        "batch_number_snapshot": "B001",
        "quantity": quantity,
        "unit_selling_price": 10,
        "unit_cost_price": 8,
        "line_total": quantity * 10,
    }


def valid_batch(quantity=50, expiry_date="2099-12-31"):
    return {
        "quantity": quantity,
        "expiry_date": expiry_date,
        "batch_number": "B001",
    }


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
        repository.add_sale("upi", 100, items=[valid_item()])


def test_add_sale_rejects_negative_amount(repository):
    with pytest.raises(ValueError, match="Total amount"):
        repository.add_sale("cash", -100, items=[valid_item()])


def test_add_sale_rejects_credit_without_customer(repository):
    with pytest.raises(ValueError, match="customer is required"):
        repository.add_sale("credit", 100, items=[valid_item()])


def test_add_sale_requires_items(repository):
    with pytest.raises(ValueError, match="At least one sale item"):
        repository.add_sale("cash", 100)


def test_add_sale_rejects_invalid_item_quantity(repository):
    item = valid_item(quantity=0)

    with pytest.raises(ValueError, match="positive integer"):
        repository.add_sale("cash", 0, items=[item])


def test_add_sale_rejects_invalid_line_total(repository):
    item = valid_item()
    item["line_total"] = 50

    with pytest.raises(ValueError, match="Line total"):
        repository.add_sale("cash", 50, items=[item])


def test_add_sale_successfully_creates_sale_and_deducts_stock(repository):
    firestore = repository.firestore

    firestore.get_document_in_transaction.return_value = valid_batch()

    result = repository.add_sale(
        payment_type="cash",
        total_amount=20,
        total_cost=16,
        total_profit=4,
        items=[valid_item()],
    )

    assert result["payment_type"] == "cash"
    assert result["total_amount"] == 20
    assert len(result["items"]) == 1

    assert firestore.get_document_in_transaction.call_count == 1

    firestore.update_document_in_transaction.assert_called_once_with(
        firestore.begin_transaction.return_value,
        "medicine_batches",
        "batch-1",
        {"quantity": 48},
    )

    assert firestore.create_document_in_transaction.call_count == 2
    firestore.commit_transaction.assert_called_once()
    firestore.rollback_transaction.assert_not_called()


def test_add_sale_supports_multiple_batches(repository):
    firestore = repository.firestore

    firestore.get_document_in_transaction.side_effect = [
        valid_batch(50),
        valid_batch(30),
    ]

    result = repository.add_sale(
        "cash",
        30,
        items=[
            valid_item("batch-1", 2),
            valid_item("batch-2", 1),
        ],
    )

    assert len(result["items"]) == 2
    assert firestore.get_document_in_transaction.call_count == 2
    assert firestore.update_document_in_transaction.call_count == 2
    assert firestore.create_document_in_transaction.call_count == 3
    firestore.commit_transaction.assert_called_once()


def test_add_sale_aggregates_repeated_batch_quantities(repository):
    firestore = repository.firestore
    firestore.get_document_in_transaction.return_value = valid_batch(50)

    repository.add_sale(
        "cash",
        30,
        items=[
            valid_item("batch-1", 2),
            valid_item("batch-1", 1),
        ],
    )

    assert firestore.get_document_in_transaction.call_count == 1

    firestore.update_document_in_transaction.assert_called_once_with(
        firestore.begin_transaction.return_value,
        "medicine_batches",
        "batch-1",
        {"quantity": 47},
    )


def test_add_sale_reads_all_batches_before_writes(repository):
    firestore = repository.firestore
    events = []

    firestore.get_document_in_transaction.side_effect = (
        lambda *args: (
            events.append("read"),
            valid_batch(),
        )[1]
    )

    firestore.update_document_in_transaction.side_effect = (
        lambda *args: events.append("write")
    )

    firestore.create_document_in_transaction.side_effect = (
        lambda *args: events.append("write")
    )

    repository.add_sale(
        "cash",
        30,
        items=[
            valid_item("batch-1", 2),
            valid_item("batch-2", 1),
        ],
    )

    first_write = events.index("write")

    assert events[:first_write] == ["read", "read"]
    assert all(event == "write" for event in events[first_write:])


def test_add_sale_rejects_missing_batch(repository):
    firestore = repository.firestore
    firestore.get_document_in_transaction.return_value = None

    with pytest.raises(ValueError, match="Batch not found"):
        repository.add_sale(
            "cash",
            20,
            items=[valid_item()],
        )

    firestore.create_document_in_transaction.assert_not_called()
    firestore.commit_transaction.assert_not_called()
    firestore.rollback_transaction.assert_called_once()


def test_add_sale_rejects_insufficient_stock(repository):
    firestore = repository.firestore
    firestore.get_document_in_transaction.return_value = valid_batch(1)

    with pytest.raises(ValueError, match="Insufficient stock"):
        repository.add_sale(
            "cash",
            20,
            items=[valid_item(quantity=2)],
        )

    firestore.update_document_in_transaction.assert_not_called()
    firestore.create_document_in_transaction.assert_not_called()
    firestore.commit_transaction.assert_not_called()
    firestore.rollback_transaction.assert_called_once()


def test_add_sale_rejects_expired_batch(repository):
    firestore = repository.firestore
    firestore.get_document_in_transaction.return_value = valid_batch(
        50,
        "2000-01-01",
    )

    with pytest.raises(ValueError, match="expired"):
        repository.add_sale(
            "cash",
            20,
            items=[valid_item()],
        )

    firestore.update_document_in_transaction.assert_not_called()
    firestore.create_document_in_transaction.assert_not_called()
    firestore.commit_transaction.assert_not_called()
    firestore.rollback_transaction.assert_called_once()


def test_add_sale_rolls_back_when_commit_fails(repository):
    firestore = repository.firestore
    firestore.get_document_in_transaction.return_value = valid_batch()

    firestore.commit_transaction.side_effect = RuntimeError(
        "Commit failed"
    )

    with pytest.raises(RuntimeError, match="Commit failed"):
        repository.add_sale(
            "cash",
            20,
            items=[valid_item()],
        )

    firestore.rollback_transaction.assert_called_once()


# Credit integration tests

def test_credit_sale_creates_credit_in_same_transaction(repository):
    firestore = repository.firestore
    credit_mock = repository.credit_repository_mock

    firestore.get_document_in_transaction.return_value = valid_batch()

    credit_mock.add_credit.return_value = {
        "id": "credit-123",
        "sale_id": "sale-123",
        "status": "pending",
        "paid_amount": 0,
        "pending_amount": 20,
    }

    result = repository.add_sale(
        payment_type="credit",
        total_amount=20,
        customer_id="customer-1",
        credit_due_date="2026-12-31",
        items=[valid_item()],
    )

    transaction = firestore.begin_transaction.return_value

    credit_mock.add_credit.assert_called_once()

    call_kwargs = credit_mock.add_credit.call_args.kwargs

    assert call_kwargs["customer_id"] == "customer-1"
    assert call_kwargs["total_amount"] == 20
    assert call_kwargs["due_date"] == "2026-12-31"
    assert call_kwargs["transaction_context"] is transaction
    assert call_kwargs["sale_id"] == result["id"]

    assert result["credit"] == credit_mock.add_credit.return_value

    # Two writes for stock/sale and one for sale item,
    # plus the credit repository's queued write.
    assert firestore.create_document_in_transaction.call_count == 2
    firestore.commit_transaction.assert_called_once_with(transaction)
    firestore.rollback_transaction.assert_not_called()


def test_cash_sale_does_not_create_credit_record(repository):
    firestore = repository.firestore
    firestore.get_document_in_transaction.return_value = valid_batch()

    result = repository.add_sale(
        payment_type="cash",
        total_amount=20,
        items=[valid_item()],
    )

    assert result["payment_type"] == "cash"
    assert "credit" not in result

    repository.credit_repository_mock.add_credit.assert_not_called()
    firestore.commit_transaction.assert_called_once()
    firestore.rollback_transaction.assert_not_called()


def test_credit_creation_failure_rolls_back_sale(repository):
    firestore = repository.firestore
    credit_mock = repository.credit_repository_mock

    firestore.get_document_in_transaction.return_value = valid_batch()

    credit_mock.add_credit.side_effect = RuntimeError(
        "Credit creation failed"
    )

    with pytest.raises(
        RuntimeError,
        match="Credit creation failed",
    ):
        repository.add_sale(
            payment_type="credit",
            total_amount=20,
            customer_id="customer-1",
            credit_due_date="2026-12-31",
            items=[valid_item()],
        )

    firestore.commit_transaction.assert_not_called()
    firestore.rollback_transaction.assert_called_once()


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
            0,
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


def test_add_sale_item_does_not_allow_standalone_creation(repository):
    with pytest.raises(ValueError, match="Standalone sale-item creation"):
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
