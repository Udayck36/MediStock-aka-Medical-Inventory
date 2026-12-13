
import pytest
from unittest.mock import MagicMock, patch

from services.credit_service import CreditService
from services.mode_manager import OFFLINE_MODE, ONLINE_MODE


@pytest.fixture
def service():
    with patch(
        "services.credit_service.get_current_mode",
        return_value=OFFLINE_MODE
    ):
        return CreditService()


@pytest.fixture
def configured_service(service):
    service.customer_repository = MagicMock()
    service.sales_repository = MagicMock()
    service.credit_repository = MagicMock()
    return service


def valid_customer():
    return {"customer_id": 1, "customer_name": "Test Customer"}


def valid_sale():
    return {
        "sale_id": 10,
        "customer_id": 1,
        "payment_type": "credit",
        "total_amount": 500.0,
    }


def valid_credit():
    return {
        "credit_id": 10,
        "sale_id": 10,
        "customer_id": 1,
        "total_amount": 500.0,
        "paid_amount": 100.0,
        "pending_amount": 400.0,
        "due_date": "2099-12-31",
        "status": "partial",
    }


# ------------------------------------------
# Repository selection
# ------------------------------------------

def test_offline_repository_selection():
    with patch(
        "services.credit_service.get_current_mode",
        return_value=OFFLINE_MODE
    ):
        service = CreditService()

    assert service.credit_repository.__class__.__module__ == (
        "database.repositories.credit_repository"
    )
    assert service.customer_repository.__class__.__module__ == (
        "database.repositories.customer_repository"
    )
    assert service.sales_repository.__class__.__module__ == (
        "database.repositories.sales_repository"
    )


def test_online_repository_selection():
    with patch(
        "services.credit_service.get_current_mode",
        return_value=ONLINE_MODE
    ):
        service = CreditService()

    assert service.credit_repository.__class__.__module__ == (
        "firebase.repositories.credit_repository"
    )
    assert service.customer_repository.__class__.__module__ == (
        "firebase.repositories.customer_repository"
    )
    assert service.sales_repository.__class__.__module__ == (
        "firebase.repositories.sales_repository"
    )


def test_repository_switching_offline_to_online(service):
    with patch(
        "services.credit_service.get_current_mode",
        return_value=ONLINE_MODE
    ):
        service._ensure_repositories()

    assert service.credit_repository.__class__.__module__ == (
        "firebase.repositories.credit_repository"
    )


def test_repository_switching_online_to_offline(service):
    with patch(
        "services.credit_service.get_current_mode",
        return_value=ONLINE_MODE
    ):
        service._ensure_repositories()

    with patch(
        "services.credit_service.get_current_mode",
        return_value=OFFLINE_MODE
    ):
        service._ensure_repositories()

    assert service.credit_repository.__class__.__module__ == (
        "database.repositories.credit_repository"
    )


# ------------------------------------------
# Validation
# ------------------------------------------

@pytest.mark.parametrize("amount", [0, -1, True, "100", None, float("inf"), float("nan")])
def test_invalid_credit_amount(service, amount):
    with pytest.raises(ValueError):
        service._validate_amount(amount, "Credit amount")


@pytest.mark.parametrize("due_date", ["12-31-2026", "2026/12/31", "invalid", 20261231])
def test_invalid_due_date(service, due_date):
    with pytest.raises(ValueError):
        service._validate_due_date(due_date)


def test_none_due_date_is_valid(service):
    service._validate_due_date(None)


def test_valid_due_date(service):
    service._validate_due_date("2026-12-31")


# ------------------------------------------
# Credit creation
# ------------------------------------------

def test_create_credit_success(configured_service):
    service = configured_service

    service.customer_repository.get_customer_by_id.return_value = valid_customer()
    service.sales_repository.get_sale_by_id.return_value = valid_sale()
    service.credit_repository.get_all_credits.return_value = []

    service.credit_repository.add_credit.return_value = {
        "credit_id": 10
    }

    result = service.create_credit(
        sale_id=10,
        customer_id=1,
        total_amount=500.0,
        due_date="2026-12-31"
    )

    assert result == {"credit_id": 10}

    service.credit_repository.add_credit.assert_called_once_with(
        sale_id=10,
        customer_id=1,
        total_amount=500.0,
        due_date="2026-12-31"
    )


def test_create_credit_customer_not_found(configured_service):
    service = configured_service
    service.customer_repository.get_customer_by_id.return_value = None

    with pytest.raises(ValueError, match="Customer not found"):
        service.create_credit(10, 1, 500)


def test_create_credit_sale_not_found(configured_service):
    service = configured_service
    service.customer_repository.get_customer_by_id.return_value = valid_customer()
    service.sales_repository.get_sale_by_id.return_value = None

    with pytest.raises(ValueError, match="Sale not found"):
        service.create_credit(10, 1, 500)


def test_create_credit_non_credit_sale(configured_service):
    service = configured_service
    sale = valid_sale()
    sale["payment_type"] = "cash"

    service.customer_repository.get_customer_by_id.return_value = valid_customer()
    service.sales_repository.get_sale_by_id.return_value = sale

    with pytest.raises(ValueError, match="Credit can only"):
        service.create_credit(10, 1, 500)


def test_create_credit_customer_mismatch(configured_service):
    service = configured_service
    sale = valid_sale()
    sale["customer_id"] = 2

    service.customer_repository.get_customer_by_id.return_value = valid_customer()
    service.sales_repository.get_sale_by_id.return_value = sale

    with pytest.raises(ValueError, match="Customer does not match"):
        service.create_credit(10, 1, 500)


def test_create_credit_amount_mismatch(configured_service):
    service = configured_service

    service.customer_repository.get_customer_by_id.return_value = valid_customer()
    service.sales_repository.get_sale_by_id.return_value = valid_sale()

    with pytest.raises(ValueError, match="must match the sale"):
        service.create_credit(10, 1, 400)


def test_create_credit_duplicate(configured_service):
    service = configured_service

    service.customer_repository.get_customer_by_id.return_value = valid_customer()
    service.sales_repository.get_sale_by_id.return_value = valid_sale()
    service.credit_repository.get_all_credits.return_value = [
        {"sale_id": 10}
    ]

    with pytest.raises(ValueError, match="already exists"):
        service.create_credit(10, 1, 500)


# ------------------------------------------
# Payment recording
# ------------------------------------------

def test_record_payment_success(configured_service):
    service = configured_service
    service.credit_repository.get_credit_by_id.return_value = valid_credit()
    service.credit_repository.add_credit_payment.return_value = {
        "payment_id": 1
    }

    result = service.record_payment(10, 100, "  Cash  ")

    assert result == {"payment_id": 1}

    service.credit_repository.add_credit_payment.assert_called_once_with(
        credit_id=10,
        amount=100,
        payment_method="Cash"
    )


def test_record_payment_credit_not_found(configured_service):
    service = configured_service
    service.credit_repository.get_credit_by_id.return_value = None

    with pytest.raises(ValueError, match="Credit record not found"):
        service.record_payment(10, 100, "Cash")


def test_record_payment_already_paid(configured_service):
    service = configured_service
    credit = valid_credit()
    credit["status"] = "paid"

    service.credit_repository.get_credit_by_id.return_value = credit

    with pytest.raises(ValueError, match="already been fully paid"):
        service.record_payment(10, 100, "Cash")


def test_record_payment_missing_method(configured_service):
    service = configured_service
    service.credit_repository.get_credit_by_id.return_value = valid_credit()

    with pytest.raises(ValueError, match="Payment method is required"):
        service.record_payment(10, 100, "  ")


# ------------------------------------------
# Credit retrieval
# ------------------------------------------

def test_get_credit_by_id_with_payments(configured_service):
    service = configured_service
    service.credit_repository.get_credit_by_id.return_value = valid_credit()
    service.credit_repository.get_credit_payments.return_value = [
        {"payment_id": 1, "amount": 100}
    ]

    result = service.get_credit_by_id(10)

    assert len(result["payments"]) == 1
    assert result["payments"][0]["amount"] == 100


def test_get_credit_by_id_not_found(configured_service):
    service = configured_service
    service.credit_repository.get_credit_by_id.return_value = None

    with pytest.raises(ValueError, match="Credit record not found"):
        service.get_credit_by_id(10)


def test_get_all_credits(configured_service):
    service = configured_service
    credits = [valid_credit()]
    service.credit_repository.get_all_credits.return_value = credits

    assert service.get_all_credits() == credits


def test_get_customer_credit_history(configured_service):
    service = configured_service
    service.customer_repository.get_customer_by_id.return_value = valid_customer()
    service.credit_repository.get_credits_by_customer.return_value = [
        valid_credit()
    ]

    assert len(service.get_customer_credit_history(1)) == 1


def test_customer_credit_history_customer_not_found(configured_service):
    service = configured_service
    service.customer_repository.get_customer_by_id.return_value = None

    with pytest.raises(ValueError, match="Customer not found"):
        service.get_customer_credit_history(1)


# ------------------------------------------
# Pending and overdue credits
# ------------------------------------------

def test_get_pending_credits(configured_service):
    service = configured_service
    credits = [valid_credit()]
    service.credit_repository.get_pending_credits.return_value = credits

    assert service.get_pending_credits() == credits


def test_get_overdue_credits(configured_service):
    service = configured_service

    service.credit_repository.get_pending_credits.return_value = [
        {
            "credit_id": 1,
            "due_date": "2020-01-01",
        },
        {
            "credit_id": 2,
            "due_date": "2099-01-01",
        },
        {
            "credit_id": 3,
            "due_date": None,
        },
    ]

    result = service.get_overdue_credits()

    assert len(result) == 1
    assert result[0]["credit_id"] == 1


def test_get_overdue_credits_invalid_stored_date(configured_service):
    service = configured_service

    service.credit_repository.get_pending_credits.return_value = [
        {
            "credit_id": 5,
            "due_date": "invalid-date",
        }
    ]

    with pytest.raises(ValueError, match="Invalid due date in credit record 5"):
        service.get_overdue_credits()


# ------------------------------------------
# Payment history and summary
# ------------------------------------------

def test_get_payment_history(configured_service):
    service = configured_service
    service.credit_repository.get_credit_by_id.return_value = valid_credit()
    service.credit_repository.get_credit_payments.return_value = [
        {"payment_id": 1, "amount": 100}
    ]

    result = service.get_payment_history(10)

    assert len(result) == 1


def test_get_payment_history_credit_not_found(configured_service):
    service = configured_service
    service.credit_repository.get_credit_by_id.return_value = None

    with pytest.raises(ValueError, match="Credit record not found"):
        service.get_payment_history(10)


def test_get_credit_summary(configured_service):
    service = configured_service

    service.credit_repository.get_all_credits.return_value = [
        {
            "total_amount": 500,
            "paid_amount": 100,
            "pending_amount": 400,
            "status": "partial",
        },
        {
            "total_amount": 300,
            "paid_amount": 300,
            "pending_amount": 0,
            "status": "paid",
        },
        {
            "total_amount": 200,
            "paid_amount": 0,
            "pending_amount": 200,
            "status": "pending",
        },
    ]

    service.credit_repository.get_pending_credits.return_value = []

    result = service.get_credit_summary()

    assert result == {
        "total_credit": 1000,
        "total_paid": 400,
        "total_pending": 600,
        "total_records": 3,
        "pending_records": 1,
        "partial_records": 1,
        "paid_records": 1,
        "overdue_records": 0,
    }
