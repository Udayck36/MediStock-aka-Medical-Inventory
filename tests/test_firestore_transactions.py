
import pytest
from unittest.mock import patch

from firebase.firestore_service import FirestoreService


@pytest.fixture
def firestore_service():
    return FirestoreService()


@pytest.fixture
def transaction_context():
    return {
        "user_id": "test_user",
        "token": "fake_token",
        "transaction": "fake_transaction",
        "writes": []
    }


def test_begin_transaction(firestore_service):
    with patch.object(
        firestore_service, "_validate_configuration"
    ), patch.object(
        firestore_service,
        "_get_authenticated_context",
        return_value=("test_user", "fake_token")
    ), patch.object(
        firestore_service,
        "_send_request",
        return_value={"transaction": "transaction_123"}
    ) as mock_request:

        result = firestore_service.begin_transaction()

    assert result["user_id"] == "test_user"
    assert result["token"] == "fake_token"
    assert result["transaction"] == "transaction_123"
    assert result["writes"] == []
    mock_request.assert_called_once()


def test_begin_transaction_missing_id(firestore_service):
    with patch.object(
        firestore_service, "_validate_configuration"
    ), patch.object(
        firestore_service,
        "_get_authenticated_context",
        return_value=("test_user", "fake_token")
    ), patch.object(
        firestore_service, "_send_request", return_value={}
    ):
        with pytest.raises(RuntimeError):
            firestore_service.begin_transaction()


def test_get_document_in_transaction(
    firestore_service, transaction_context
):
    mock_document = {
        "name": "projects/test/databases/(default)/documents/"
                "users/test_user/medicines/medicine_101",
        "fields": {
            "name": {"stringValue": "Paracetamol"},
            "quantity": {"integerValue": "100"}
        }
    }

    with patch.object(
        firestore_service, "_send_request",
        return_value=mock_document
    ) as mock_request:
        result = firestore_service.get_document_in_transaction(
            transaction_context, "medicines", "medicine_101"
        )

    assert result["id"] == "medicine_101"
    assert result["name"] == "Paracetamol"
    assert result["quantity"] == 100
    assert mock_request.call_args.kwargs["params"] == {
        "transaction": "fake_transaction"
    }


def test_transaction_read_rejected_after_write(
    firestore_service, transaction_context
):
    transaction_context["writes"].append({"test": "write"})

    with pytest.raises(RuntimeError):
        firestore_service.get_document_in_transaction(
            transaction_context, "medicines", "medicine_101"
        )


def test_create_document_in_transaction(
    firestore_service, transaction_context
):
    result = firestore_service.create_document_in_transaction(
        transaction_context,
        "medicines",
        "medicine_101",
        {"name": "Paracetamol", "quantity": 100}
    )

    assert result is True
    assert len(transaction_context["writes"]) == 1

    write = transaction_context["writes"][0]
    assert write["currentDocument"]["exists"] is False
    assert write["update"]["fields"]["name"] == {
        "stringValue": "Paracetamol"
    }


def test_update_document_in_transaction(
    firestore_service, transaction_context
):
    result = firestore_service.update_document_in_transaction(
        transaction_context,
        "medicines",
        "medicine_101",
        {"quantity": 150}
    )

    assert result is True
    write = transaction_context["writes"][0]
    assert write["currentDocument"]["exists"] is True
    assert write["updateMask"]["fieldPaths"] == ["quantity"]


def test_delete_document_in_transaction(
    firestore_service, transaction_context
):
    result = firestore_service.delete_document_in_transaction(
        transaction_context, "medicines", "medicine_101"
    )

    assert result is True
    write = transaction_context["writes"][0]
    assert write["currentDocument"]["exists"] is True
    assert write["delete"].endswith(
        "/users/test_user/medicines/medicine_101"
    )



def test_commit_transaction(
    firestore_service, transaction_context
):
    transaction_context["writes"].append({"test": "write"})

    captured_payload = {}

    def capture_request(*args, **kwargs):
        captured_payload["json"] = {
            "writes": list(kwargs["json"]["writes"]),
            "transaction": kwargs["json"]["transaction"]
        }
        return {"writeResults": [{}]}

    with patch.object(
        firestore_service,
        "_send_request",
        side_effect=capture_request
    ):
        result = firestore_service.commit_transaction(
            transaction_context
        )

    assert result == {"writeResults": [{}]}

    assert captured_payload["json"] == {
        "writes": [{"test": "write"}],
        "transaction": "fake_transaction"
    }

    assert transaction_context["writes"] == []



def test_commit_empty_transaction(
    firestore_service, transaction_context
):
    with pytest.raises(ValueError):
        firestore_service.commit_transaction(transaction_context)


def test_rollback_transaction(
    firestore_service, transaction_context
):
    transaction_context["writes"].append({"test": "write"})

    with patch.object(
        firestore_service, "_send_request", return_value={}
    ) as mock_request:
        result = firestore_service.rollback_transaction(
            transaction_context
        )

    assert result is True
    assert transaction_context["writes"] == []
    mock_request.assert_called_once()


def test_invalid_transaction_context(firestore_service):
    with pytest.raises(ValueError):
        firestore_service._validate_transaction_context(None)


def test_incomplete_transaction_context(firestore_service):
    with pytest.raises(ValueError):
        firestore_service._validate_transaction_context({
            "user_id": "test_user",
            "token": "fake_token"
        })


def test_invalid_transaction_collection(
    firestore_service, transaction_context
):
    with pytest.raises(ValueError):
        firestore_service.create_document_in_transaction(
            transaction_context,
            "invalid/collection",
            "medicine_101",
            {"name": "Paracetamol"}
        )


def test_invalid_transaction_document_id(
    firestore_service, transaction_context
):
    with pytest.raises(ValueError):
        firestore_service.delete_document_in_transaction(
            transaction_context,
            "medicines",
            "invalid/id"
        )
