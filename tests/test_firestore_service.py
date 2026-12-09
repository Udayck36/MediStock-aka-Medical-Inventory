
# ==========================================
# MediStock - Firestore Service Tests
# ==========================================

import pytest
from unittest.mock import patch

from firebase.firestore_service import FirestoreService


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
# Firestore Create Document Test
# ==========================================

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

