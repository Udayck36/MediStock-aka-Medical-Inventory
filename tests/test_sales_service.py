
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pytest

from services.sales_service import SalesService
from services.mode_manager import OFFLINE_MODE, ONLINE_MODE


@pytest.fixture
def service():
    with patch(
        "services.sales_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = SalesService()

    instance.sales_repository = MagicMock()
    instance.batch_repository = MagicMock()
    instance.medicine_repository = MagicMock()
    instance.customer_repository = MagicMock()
    instance.credit_repository = MagicMock()

    return instance


def valid_batch():
    return {
        "batch_id": 1,
        "medicine_id": 1,
        "medicine_name": "Paracetamol",
        "batch_number": "BATCH-001",
        "expiry_date": (date.today() + timedelta(days=365)).isoformat(),
        "quantity": 100,
        "selling_price": 10.0,
        "purchase_price": 6.0,
    }


def valid_medicine():
    return {
        "medicine_id": 1,
        "medicine_name": "Paracetamol",
        "is_active": True,
    }


def configure_sale_repositories(service):
    service.batch_repository.get_batch_by_id.return_value = valid_batch()
    service.medicine_repository.get_medicine_by_id.return_value = (
        valid_medicine()
    )


# ------------------------------------------
# Repository selection
# ------------------------------------------

def test_offline_repository_selection():
    with patch(
        "services.sales_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        instance = SalesService()

    for repository in (
        instance.sales_repository,
        instance.batch_repository,
        instance.medicine_repository,
        instance.customer_repository,
        instance.credit_repository,
    ):
        assert repository.__class__.__module__.startswith(
            "database.repositories"
        )


def test_online_repository_selection():
    with patch(
        "services.sales_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        instance = SalesService()

    for repository in (
        instance.sales_repository,
        instance.batch_repository,
        instance.medicine_repository,
        instance.customer_repository,
        instance.credit_repository,
    ):
        assert repository.__class__.__module__.startswith(
            "firebase.repositories"
        )


def test_switches_existing_instance_to_online(service):
    with patch(
        "services.sales_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        service._ensure_repositories()

    assert service._repository_mode == ONLINE_MODE
    assert service.sales_repository.__class__.__module__.startswith(
        "firebase.repositories"
    )


def test_switches_existing_instance_back_to_offline(service):
    with patch(
        "services.sales_service.get_current_mode",
        return_value=ONLINE_MODE,
    ):
        service._ensure_repositories()

    with patch(
        "services.sales_service.get_current_mode",
        return_value=OFFLINE_MODE,
    ):
        service._ensure_repositories()

    assert service._repository_mode == OFFLINE_MODE
    assert service.sales_repository.__class__.__module__.startswith(
        "database.repositories"
    )


# ------------------------------------------
# Validation
# ------------------------------------------

@pytest.mark.parametrize("payment_type", ["upi", "card", "", None])
def test_rejects_invalid_payment_type(service, payment_type):
    with pytest.raises(ValueError, match="Payment type"):
        service.create_sale([], payment_type=payment_type)


@pytest.mark.parametrize("items", [None, [], {}, "invalid"])
def test_rejects_invalid_sale_items(service, items):
    with pytest.raises(ValueError, match="sale item"):
        service.create_sale(items)


def test_rejects_credit_sale_without_customer(service):
    with pytest.raises(ValueError, match="customer"):
        service.create_sale(
            [{"batch_id": 1, "quantity": 2}],
            payment_type="credit",
        )


@pytest.mark.parametrize(
    "batch_id",
    [0, -1, True, "invalid", None],
)
def test_rejects_invalid_offline_batch_id(service, batch_id):
    with pytest.raises(ValueError, match="Batch ID"):
        service.create_sale([
            {"batch_id": batch_id, "quantity": 1}
        ])


@pytest.mark.parametrize("quantity", [0, -1, True, 1.5, "2", None])
def test_rejects_invalid_quantity(service, quantity):
    with pytest.raises(ValueError, match="Quantity"):
        service.create_sale([
            {"batch_id": 1, "quantity": quantity}
        ])


def test_rejects_missing_batch(service):
    service.batch_repository.get_batch_by_id.return_value = None

    with pytest.raises(ValueError, match="Batch"):
        service.create_sale([
            {"batch_id": 1, "quantity": 2}
        ])


def test_rejects_expired_batch(service):
    batch = valid_batch()
    batch["expiry_date"] = (
        date.today() - timedelta(days=1)
    ).isoformat()

    service.batch_repository.get_batch_by_id.return_value = batch

    with pytest.raises(ValueError, match="expired"):
        service.create_sale([
            {"batch_id": 1, "quantity": 2}
        ])


def test_rejects_inactive_medicine(service):
    medicine = valid_medicine()
    medicine["is_active"] = False

    service.batch_repository.get_batch_by_id.return_value = valid_batch()
    service.medicine_repository.get_medicine_by_id.return_value = medicine

    with pytest.raises(ValueError, match="unavailable"):
        service.create_sale([
            {"batch_id": 1, "quantity": 2}
        ])


def test_rejects_insufficient_stock(service):
    batch = valid_batch()
    batch["quantity"] = 1

    service.batch_repository.get_batch_by_id.return_value = batch
    service.medicine_repository.get_medicine_by_id.return_value = (
        valid_medicine()
    )

    with pytest.raises(ValueError, match="Insufficient stock"):
        service.create_sale([
            {"batch_id": 1, "quantity": 2}
        ])


def test_rejects_missing_customer(service):
    configure_sale_repositories(service)
    service.customer_repository.get_customer_by_id.return_value = None

    with pytest.raises(ValueError, match="Customer not found"):
        service.create_sale(
            [{"batch_id": 1, "quantity": 2}],
            customer_id=99,
        )


# ------------------------------------------
# Offline sale creation
# ------------------------------------------

def test_creates_offline_cash_sale(service):
    configure_sale_repositories(service)
    service.sales_repository.add_sale.return_value = 10

    with patch("services.sales_service.transaction"):
        result = service.create_sale([
            {"batch_id": 1, "quantity": 2}
        ])

    assert result["sale_id"] == 10
    assert result["payment_type"] == "cash"
    assert result["total_amount"] == 20.0
    assert result["total_cost"] == 12.0
    assert result["total_profit"] == 8.0
    assert result["credit_id"] is None

    service.sales_repository.add_sale_item.assert_called_once()
    service.batch_repository.deduct_stock.assert_called_once_with(1, 2)
    service.credit_repository.add_credit.assert_not_called()


def test_creates_offline_credit_sale(service):
    configure_sale_repositories(service)
    service.customer_repository.get_customer_by_id.return_value = {
        "customer_id": 5,
        "customer_name": "Test Customer",
    }
    service.sales_repository.add_sale.return_value = 11
    service.credit_repository.add_credit.return_value = 20

    with patch("services.sales_service.transaction"):
        result = service.create_sale(
            [{"batch_id": 1, "quantity": 2}],
            payment_type="credit",
            customer_id=5,
            credit_due_date="2099-12-31",
        )

    assert result["sale_id"] == 11
    assert result["credit_id"] == 20

    service.credit_repository.add_credit.assert_called_once()


def test_combines_repeated_batch_entries(service):
    configure_sale_repositories(service)
    service.sales_repository.add_sale.return_value = 12

    with patch("services.sales_service.transaction"):
        result = service.create_sale([
            {"batch_id": 1, "quantity": 2},
            {"batch_id": 1, "quantity": 3},
        ])

    assert len(result["items"]) == 1
    assert result["items"][0]["quantity"] == 5

    service.batch_repository.deduct_stock.assert_called_once_with(1, 5)


# ------------------------------------------
# Online sale creation
# ------------------------------------------

def test_creates_online_cash_sale(service):
    service._repository_mode = ONLINE_MODE

    service.batch_repository.get_batch_by_id.return_value = valid_batch()
    service.medicine_repository.get_medicine_by_id.return_value = (
        valid_medicine()
    )

    service.sales_repository.add_sale.return_value = {
        "id": "sale-abc",
        "items": [{"id": "item-abc"}],
    }

    with patch(
        "services.sales_service.get_current_mode",
        return_value=ONLINE_MODE,
    ), patch("services.sales_service.transaction") as sqlite_transaction:

        result = service.create_sale([
            {"batch_id": "batch-abc", "quantity": 2}
        ])

    assert result["sale_id"] == "sale-abc"
    assert result["total_amount"] == 20.0
    assert result["total_cost"] == 12.0
    assert result["total_profit"] == 8.0

    service.sales_repository.add_sale.assert_called_once()

    call_kwargs = service.sales_repository.add_sale.call_args.kwargs

    assert call_kwargs["items"][0]["batch_id"] == "batch-abc"
    assert call_kwargs["items"][0]["medicine_name_snapshot"] == "Paracetamol"
    assert call_kwargs["items"][0]["batch_number_snapshot"] == "BATCH-001"

    sqlite_transaction.assert_not_called()
    service.sales_repository.add_sale_item.assert_not_called()
    service.batch_repository.deduct_stock.assert_not_called()
    service.credit_repository.add_credit.assert_not_called()


def test_creates_online_credit_sale(service):
    service._repository_mode = ONLINE_MODE

    service.batch_repository.get_batch_by_id.return_value = valid_batch()
    service.medicine_repository.get_medicine_by_id.return_value = (
        valid_medicine()
    )
    service.customer_repository.get_customer_by_id.return_value = {
        "id": "customer-abc",
    }

    service.sales_repository.add_sale.return_value = {
        "id": "sale-abc",
        "credit": {"id": "credit-abc"},
        "items": [],
    }

    with patch(
        "services.sales_service.get_current_mode",
        return_value=ONLINE_MODE,
    ), patch("services.sales_service.transaction") as sqlite_transaction:

        result = service.create_sale(
            [{"batch_id": "batch-abc", "quantity": 2}],
            payment_type="credit",
            customer_id="customer-abc",
            credit_due_date="2099-12-31",
        )

    assert result["sale_id"] == "sale-abc"
    assert result["credit_id"] == "credit-abc"

    call_kwargs = service.sales_repository.add_sale.call_args.kwargs
    assert call_kwargs["payment_type"] == "credit"
    assert call_kwargs["customer_id"] == "customer-abc"

    sqlite_transaction.assert_not_called()
    service.credit_repository.add_credit.assert_not_called()


# ------------------------------------------
# Read operations
# ------------------------------------------

def test_get_sale_by_id(service):
    service.sales_repository.get_sale_by_id.return_value = {
        "sale_id": 10,
    }
    service.sales_repository.get_sale_items.return_value = [
        {"sale_item_id": 1},
    ]

    result = service.get_sale_by_id(10)

    assert result["sale"]["sale_id"] == 10
    assert len(result["items"]) == 1


def test_get_sale_by_id_not_found(service):
    service.sales_repository.get_sale_by_id.return_value = None

    with pytest.raises(ValueError, match="Sale not found"):
        service.get_sale_by_id(99)


def test_get_all_sales(service):
    service.sales_repository.get_all_sales.return_value = [
        {"sale_id": 1},
    ]

    assert len(service.get_all_sales()) == 1


def test_get_sales_by_customer(service):
    service.customer_repository.get_customer_by_id.return_value = {
        "customer_id": 5,
    }
    service.sales_repository.get_sales_by_customer.return_value = [
        {"sale_id": 10},
    ]

    result = service.get_sales_by_customer(5)

    assert len(result) == 1


def test_get_sales_by_customer_not_found(service):
    service.customer_repository.get_customer_by_id.return_value = None

    with pytest.raises(ValueError, match="Customer not found"):
        service.get_sales_by_customer(99)


def test_get_sales_by_date_range(service):
    service.sales_repository.get_sales_by_date_range.return_value = [
        {"sale_id": 10},
    ]

    result = service.get_sales_by_date_range(
        "2026-01-01",
        "2026-12-31",
    )

    assert len(result) == 1


def test_rejects_invalid_date_range(service):
    with pytest.raises(ValueError, match="Dates"):
        service.get_sales_by_date_range(
            "invalid",
            "2026-12-31",
        )


def test_rejects_reversed_date_range(service):
    with pytest.raises(ValueError, match="Start date"):
        service.get_sales_by_date_range(
            "2026-12-31",
            "2026-01-01",
        )
