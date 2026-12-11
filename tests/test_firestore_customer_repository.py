
import pytest
from unittest.mock import patch

from firebase.repositories.customer_repository import CustomerRepository


@pytest.fixture
def repository():
    with patch(
        "firebase.repositories.customer_repository.FirestoreService"
    ) as firestore_mock:
        repo = CustomerRepository()
        repo.firestore = firestore_mock.return_value
        yield repo


def test_add_customer(repository):
    customer_id = repository.add_customer(
        customer_name="  Rahul Sharma  ",
        phone=" 9876543210 ",
        email=" rahul@example.com ",
        address=" Bengaluru ",
    )

    repository.firestore.create_document.assert_called_once()

    call_data = repository.firestore.create_document.call_args.kwargs

    assert call_data["collection"] == "customers"
    assert call_data["document_id"] == customer_id
    assert call_data["data"]["customer_name"] == "Rahul Sharma"
    assert call_data["data"]["phone"] == "9876543210"
    assert call_data["data"]["email"] == "rahul@example.com"
    assert call_data["data"]["address"] == "Bengaluru"


def test_add_customer_with_optional_fields(repository):
    repository.add_customer("Rahul")

    call_data = repository.firestore.create_document.call_args.kwargs

    assert call_data["data"]["phone"] is None
    assert call_data["data"]["email"] is None
    assert call_data["data"]["address"] is None


def test_add_customer_rejects_empty_name(repository):
    with pytest.raises(ValueError, match="Customer name"):
        repository.add_customer("   ")


def test_add_customer_rejects_invalid_optional_field(repository):
    with pytest.raises(ValueError, match="Optional customer details"):
        repository.add_customer("Rahul", phone=1234567890)


def test_get_all_customers(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "2", "customer_name": "Zebra"},
        {"id": "1", "customer_name": "apple"},
    ]

    result = repository.get_all_customers()

    assert [customer["customer_name"] for customer in result] == [
        "apple",
        "Zebra",
    ]


def test_get_customer_by_id(repository):
    expected = {
        "id": "customer-123",
        "customer_name": "Rahul",
    }

    repository.firestore.get_document.return_value = expected

    result = repository.get_customer_by_id("customer-123")

    repository.firestore.get_document.assert_called_once_with(
        collection="customers",
        document_id="customer-123",
    )

    assert result == expected


def test_search_customers_by_name(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "1", "customer_name": "Rahul", "phone": None, "email": None},
        {"id": "2", "customer_name": "Priya", "phone": None, "email": None},
    ]

    result = repository.search_customers("rah")

    assert len(result) == 1
    assert result[0]["customer_name"] == "Rahul"


def test_search_customers_by_phone(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "1", "customer_name": "Rahul", "phone": "9876543210"},
        {"id": "2", "customer_name": "Priya", "phone": "9123456780"},
    ]

    result = repository.search_customers("9876")

    assert len(result) == 1
    assert result[0]["customer_name"] == "Rahul"


def test_search_customers_by_email(repository):
    repository.firestore.list_documents.return_value = [
        {"id": "1", "customer_name": "Rahul", "email": "rahul@example.com"},
        {"id": "2", "customer_name": "Priya", "email": "priya@example.com"},
    ]

    result = repository.search_customers("RAHUL@")

    assert len(result) == 1
    assert result[0]["customer_name"] == "Rahul"


def test_search_customers_with_empty_term(repository):
    assert repository.search_customers("   ") == []
    repository.firestore.list_documents.assert_not_called()


def test_search_customers_rejects_non_string(repository):
    with pytest.raises(ValueError, match="Search term"):
        repository.search_customers(123)


def test_update_customer(repository):
    repository.update_customer(
        "customer-123",
        customer_name="  Rahul Sharma ",
        phone=" 9876543210 ",
        email=" ",
    )

    call_data = repository.firestore.update_document.call_args.kwargs

    assert call_data["collection"] == "customers"
    assert call_data["document_id"] == "customer-123"
    assert call_data["data"]["customer_name"] == "Rahul Sharma"
    assert call_data["data"]["phone"] == "9876543210"
    assert call_data["data"]["email"] is None
    assert "updated_at" in call_data["data"]


def test_update_customer_rejects_empty_updates(repository):
    with pytest.raises(ValueError, match="At least one field"):
        repository.update_customer("customer-123")


def test_update_customer_rejects_invalid_field(repository):
    with pytest.raises(ValueError, match="Invalid customer fields"):
        repository.update_customer(
            "customer-123",
            created_at="2026-12-10",
        )


def test_update_customer_rejects_empty_name(repository):
    with pytest.raises(ValueError, match="Customer name"):
        repository.update_customer(
            "customer-123",
            customer_name=" ",
        )
