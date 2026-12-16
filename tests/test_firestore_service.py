
# ==========================================
# MediStock - Firestore Service Tests
# ==========================================

import pytest
from unittest.mock import Mock, patch
from firebase.firestore_service import (
    FirestoreDocumentNotFoundError,
    FirestoreService,
)


@pytest.fixture
def firestore_service():
    """Create a FirestoreService instance for testing."""
    return FirestoreService()


# ==========================================
# Collection Validation Tests
# ==========================================

def test_valid_collection_name(firestore_service):
    """A valid collection name should be accepted."""

    result = firestore_service._validate_collection("medicines")

    assert result == "medicines"


def test_invalid_collection_name(firestore_service):
    """An invalid collection name should raise ValueError."""

    with pytest.raises(ValueError):
        firestore_service._validate_collection("invalid/collection")


# ==========================================
# Document ID Validation Tests
# ==========================================

def test_valid_document_id(firestore_service):
    """A valid document ID should be accepted."""

    result = firestore_service._validate_document_id("medicine_101")

    assert result == "medicine_101"


def test_invalid_document_id(firestore_service):
    """An invalid document ID should raise ValueError."""

    with pytest.raises(ValueError):
        firestore_service._validate_document_id("medicine/101")


# ==========================================
# Authentication Tests
# ==========================================

def test_unauthenticated_access_blocked(firestore_service):
    """Firestore access should be blocked without login."""

    with patch(
        "firebase.firestore_service.is_logged_in",
        return_value=False
    ):
        with pytest.raises(
            RuntimeError,
            match="Please log in before accessing Firestore."
        ):
            firestore_service._get_authenticated_context()


def test_expired_session_refreshes_before_firestore_access(
    firestore_service,
):
    with patch(
        "firebase.firestore_service.is_logged_in",
        return_value=True,
    ), patch(
        "firebase.firestore_service.get_current_user",
        return_value={"user_id": "test_user"},
    ), patch(
        "firebase.firestore_service.is_token_expired",
        return_value=True,
    ), patch(
        "firebase.firestore_service.get_id_token",
        return_value="refreshed-token",
    ):
        firestore_service.auth_service.refresh_session = Mock()
        context = firestore_service._get_authenticated_context()

    assert context == ("test_user", "refreshed-token")
    firestore_service.auth_service.refresh_session.assert_called_once_with()


def test_expired_session_refresh_failure_requires_reauthentication(
    firestore_service,
):
    with patch(
        "firebase.firestore_service.is_logged_in",
        return_value=True,
    ), patch(
        "firebase.firestore_service.get_current_user",
        return_value={"user_id": "test_user"},
    ), patch(
        "firebase.firestore_service.is_token_expired",
        return_value=True,
    ):
        firestore_service.auth_service.refresh_session = Mock(
            side_effect=ConnectionError("refresh failed"),
        )

        with pytest.raises(
            RuntimeError,
            match="Session expired. Please log in again.",
        ):
            firestore_service._get_authenticated_context()


# ==========================================
# Firebase Configuration Tests
# ==========================================

def test_missing_firebase_configuration(firestore_service):
    """Firestore should reject missing Firebase configuration."""

    with patch(
        "firebase.firestore_service.is_firebase_configured",
        return_value=False
    ):
        with pytest.raises(
            RuntimeError,
            match="Firebase is not configured."
        ):
            firestore_service._validate_configuration()

def test_create_document(firestore_service):
    """Test creating a Firestore document."""

    mock_response = {
        "name": (
            "projects/medistock-856fb/databases/(default)/documents/"
            "users/test_user/medicines/medicine_101"
        ),
        "fields": {
            "name": {
                "stringValue": "Paracetamol"
            },
            "quantity": {
                "integerValue": "100"
            }
        }
    }

    with patch.object(
        firestore_service,
        "_validate_configuration"
    ), patch.object(
        firestore_service,
        "_get_authenticated_context",
        return_value=("test_user", "fake_token")
    ), patch.object(
        firestore_service,
        "_send_request",
        return_value=mock_response
    ) as mock_request:

        result = firestore_service.create_document(
            "medicines",
            {
                "name": "Paracetamol",
                "quantity": 100
            },
            document_id="medicine_101"
        )

    assert result["id"] == "medicine_101"
    assert result["name"] == "Paracetamol"
    assert result["quantity"] == 100


    mock_request.assert_called_once()


# ==========================================
# Firestore Read Document Test
# ==========================================

def test_get_document(firestore_service):
    """Test retrieving a Firestore document."""

    mock_response = {
        "name": (
            "projects/medistock-856fb/databases/(default)/documents/"
            "users/test_user/medicines/medicine_101"
        ),
        "fields": {
            "name": {
                "stringValue": "Paracetamol"
            },
            "quantity": {
                "integerValue": "100"
            },
            "price": {
                "doubleValue": 25.50
            }
        }
    }

    with patch.object(
        firestore_service,
        "_validate_configuration"
    ), patch.object(
        firestore_service,
        "_get_authenticated_context",
        return_value=("test_user", "fake_token")
    ), patch.object(
        firestore_service,
        "_send_request",
        return_value=mock_response
    ) as mock_request:

        result = firestore_service.get_document(
            "medicines",
            "medicine_101"
        )

    assert result["id"] == "medicine_101"
    assert result["name"] == "Paracetamol"
    assert result["quantity"] == 100
    assert result["price"] == 25.50

    mock_request.assert_called_once()


def test_get_document_returns_none_for_an_expected_404(firestore_service):
    with patch.object(firestore_service, "_validate_configuration"), \
         patch.object(
             firestore_service,
             "_get_authenticated_context",
             return_value=("test_user", "fake_token"),
         ), \
         patch.object(
             firestore_service,
             "_send_request",
             side_effect=FirestoreDocumentNotFoundError(
                 "The requested Firestore document was not found."
             ),
         ):
        result = firestore_service.get_document(
            "medicines",
            "missing-medicine",
        )

    assert result is None


def test_transaction_document_read_returns_none_for_404(
    firestore_service,
):
    transaction = {
        "user_id": "test_user",
        "token": "fake_token",
        "transaction": "transaction-id",
        "writes": [],
        "state": "active",
    }

    with patch.object(firestore_service, "_validate_configuration"), \
         patch.object(
             firestore_service,
             "_send_request",
             side_effect=FirestoreDocumentNotFoundError(
                 "The requested Firestore document was not found."
             ),
         ):
        result = firestore_service.get_document_in_transaction(
            transaction,
            "medicine_batches",
            "missing-batch",
        )

    assert result is None


# ==========================================
# Firestore List Documents Test
# ==========================================

def test_list_documents(firestore_service):
    """Test retrieving multiple Firestore documents."""

    mock_response = {
        "documents": [
            {
                "name": (
                    "projects/medistock-856fb/databases/(default)/documents/"
                    "users/test_user/medicines/medicine_101"
                ),
                "fields": {
                    "name": {"stringValue": "Paracetamol"},
                    "quantity": {"integerValue": "100"}
                }
            },
            {
                "name": (
                    "projects/medistock-856fb/databases/(default)/documents/"
                    "users/test_user/medicines/medicine_102"
                ),
                "fields": {
                    "name": {"stringValue": "Cetirizine"},
                    "quantity": {"integerValue": "50"}
                }
            }
        ]
    }

    with patch.object(
        firestore_service,
        "_validate_configuration"
    ), patch.object(
        firestore_service,
        "_get_authenticated_context",
        return_value=("test_user", "fake_token")
    ), patch.object(
        firestore_service,
        "_send_request",
        return_value=mock_response
    ) as mock_request:

        result = firestore_service.list_documents("medicines")

    assert len(result) == 2

    assert result[0]["id"] == "medicine_101"
    assert result[0]["name"] == "Paracetamol"

    assert result[1]["id"] == "medicine_102"
    assert result[1]["name"] == "Cetirizine"

    mock_request.assert_called_once()


def test_list_documents_returns_empty_collection(firestore_service):
    with patch.object(firestore_service, "_validate_configuration"), \
         patch.object(
             firestore_service,
             "_get_authenticated_context",
             return_value=("test_user", "fake_token"),
         ), \
         patch.object(
             firestore_service,
             "_send_request",
             return_value={"documents": []},
         ):
        assert firestore_service.list_documents("medicines") == []


def test_list_documents_follows_all_pages(firestore_service):
    first_page = {
        "documents": [{
            "name": "projects/p/databases/(default)/documents/users/u/medicines/one",
            "fields": {"medicine_name": {"stringValue": "First"}},
        }],
        "nextPageToken": "next-page",
    }
    second_page = {
        "documents": [{
            "name": "projects/p/databases/(default)/documents/users/u/medicines/two",
            "fields": {"medicine_name": {"stringValue": "Second"}},
        }],
    }

    with patch.object(firestore_service, "_validate_configuration"), \
         patch.object(
             firestore_service,
             "_get_authenticated_context",
             return_value=("test_user", "fake_token"),
         ), \
         patch.object(
             firestore_service,
             "_send_request",
             side_effect=[first_page, second_page],
         ) as mock_request:
        result = firestore_service.list_documents("medicines", page_size=1)

    assert [document["medicine_id"] for document in result] == [
        "one",
        "two",
    ]
    assert mock_request.call_args_list[0].kwargs["params"] == {
        "pageSize": 1,
    }
    assert mock_request.call_args_list[1].kwargs["params"] == {
        "pageSize": 1,
        "pageToken": "next-page",
    }


def test_list_documents_continues_after_empty_page(firestore_service):
    responses = [
        {"documents": [], "nextPageToken": "next-page"},
        {"documents": [{
            "name": "projects/p/databases/(default)/documents/users/u/medicines/one",
            "fields": {},
        }]},
    ]

    with patch.object(firestore_service, "_validate_configuration"), \
         patch.object(
             firestore_service,
             "_get_authenticated_context",
             return_value=("test_user", "fake_token"),
         ), \
         patch.object(
             firestore_service,
             "_send_request",
             side_effect=responses,
         ) as mock_request:
        result = firestore_service.list_documents("medicines")

    assert [document["medicine_id"] for document in result] == ["one"]
    assert mock_request.call_count == 2


def test_list_documents_propagates_pagination_failure(firestore_service):
    with patch.object(firestore_service, "_validate_configuration"), \
         patch.object(
             firestore_service,
             "_get_authenticated_context",
             return_value=("test_user", "fake_token"),
         ), \
         patch.object(
             firestore_service,
             "_send_request",
             side_effect=[
                 {"documents": [], "nextPageToken": "next-page"},
                 ConnectionError("page request failed"),
             ],
         ):
        with pytest.raises(ConnectionError, match="page request failed"):
            firestore_service.list_documents("medicines")


@pytest.mark.parametrize(
    ("collection", "id_field"),
    [
        ("medicines", "medicine_id"),
        ("medicine_batches", "batch_id"),
        ("customers", "customer_id"),
        ("sales", "sale_id"),
        ("sale_items", "sale_item_id"),
        ("credits", "credit_id"),
        ("credit_payments", "payment_id"),
        ("inventory_alerts", "alert_id"),
    ],
)
def test_format_document_preserves_canonical_firestore_id(
    collection,
    id_field,
):
    formatted = FirestoreService._format_document({
        "name": (
            "projects/p/databases/(default)/documents/"
            f"users/u/{collection}/canonical-id"
        ),
        "fields": {
            "id": {"stringValue": "overridden-id"},
            id_field: {"stringValue": "overridden-field-id"},
        },
    })

    assert formatted["id"] == "canonical-id"
    assert formatted[id_field] == "canonical-id"


# ==========================================
# Firestore Update Document Test
# ==========================================

def test_update_document(firestore_service):
    """Test updating an existing Firestore document."""

    mock_response = {
        "name": (
            "projects/medistock-856fb/databases/(default)/documents/"
            "users/test_user/medicines/medicine_101"
        ),
        "fields": {
            "name": {
                "stringValue": "Paracetamol"
            },
            "quantity": {
                "integerValue": "150"
            }
        }
    }

    with patch.object(
        firestore_service,
        "_validate_configuration"
    ), patch.object(
        firestore_service,
        "_get_authenticated_context",
        return_value=("test_user", "fake_token")
    ), patch.object(
        firestore_service,
        "_send_request",
        return_value=mock_response
    ) as mock_request:

        result = firestore_service.update_document(
            "medicines",
            "medicine_101",
            {
                "quantity": 150
            }
        )

    assert result["id"] == "medicine_101"
    assert result["name"] == "Paracetamol"
    assert result["quantity"] == 150

    mock_request.assert_called_once()

# ==========================================
# Firestore Delete Document Test
# ==========================================

def test_delete_document(firestore_service):
    """Test deleting a Firestore document."""

    with patch.object(
        firestore_service,
        "_validate_configuration"
    ), patch.object(
        firestore_service,
        "_get_authenticated_context",
        return_value=("test_user", "fake_token")
    ), patch.object(
        firestore_service,
        "_send_request",
        return_value=None
    ) as mock_request:

        result = firestore_service.delete_document(
            "medicines",
            "medicine_101"
        )

    assert result is True

    mock_request.assert_called_once()
def create_mock_response(status_code, data):
    """Create a mock HTTP response for Firestore tests."""

    response = Mock()
    response.status_code = status_code
    response.ok = 200 <= status_code < 300
    response.content = b"{}" if data is not None else b""
    response.json.return_value = data

    return response
def test_handle_401_authentication_error():
    """Verify that a 401 response raises an authentication error."""

    response = create_mock_response(
        401,
        {"error": {"message": "Unauthorized"}}
    )

    with pytest.raises(
        RuntimeError,
        match="Firebase authentication failed. Please log in again."
    ):
        FirestoreService._handle_response(response)

def test_handle_403_permission_denied():
    """Verify that a 403 response raises a permission error."""

    response = create_mock_response(
        403,
        {"error": {"message": "Permission denied"}}
    )

    with pytest.raises(
        RuntimeError,
        match="Firestore permission denied. Check your Firestore Security Rules."
    ):
        FirestoreService._handle_response(response)


def test_handle_404_document_not_found():
    """Verify that a 404 response raises a document not found error."""

    response = create_mock_response(
        404,
        {"error": {"message": "Not found"}}
    )

    with pytest.raises(
        RuntimeError,
        match="The requested Firestore document was not found."
    ):
        FirestoreService._handle_response(response)


def test_handle_unknown_firestore_error():
    """Verify that unknown Firestore errors return their original message."""

    response = create_mock_response(
        500,
        {"error": {"message": "Internal server error"}}
    )

    with pytest.raises(
        RuntimeError,
        match="Firestore error: Internal server error"
    ):
        FirestoreService._handle_response(response)


def test_handle_invalid_json_response():
    """Verify that invalid JSON responses raise a safe error."""

    response = Mock()
    response.status_code = 200
    response.ok = True
    response.content = b"Invalid JSON"
    response.json.side_effect = ValueError("Invalid JSON")

    with pytest.raises(
        RuntimeError,
        match="Firestore returned an invalid response."
    ):
        FirestoreService._handle_response(response)


def test_create_document_rejects_invalid_field_name(firestore_service):
    """Test that invalid Firestore field names are rejected."""

    with patch.object(
        firestore_service,
        "_validate_configuration"
    ), patch.object(
        firestore_service,
        "_get_authenticated_context",
        return_value=("test_user", "fake_token")
    ), patch.object(
        firestore_service,
        "_send_request"
    ) as mock_request:

        with pytest.raises(ValueError):
            firestore_service.create_document(
                "medicines",
                {"medicine-name": "Paracetamol"}
            )

        mock_request.assert_not_called()
