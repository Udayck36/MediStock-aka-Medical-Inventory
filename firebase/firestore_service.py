
# ==========================================
# MediStock - Firebase Firestore Service
# ==========================================

import math
import re
from urllib.parse import quote

import requests

from firebase.firebase_config import (
    FIREBASE_PROJECT_ID,
    FIRESTORE_BASE_URL,
    is_firebase_configured
)

from firebase.session_manager import (
    get_current_user,
    get_id_token,
    is_logged_in,
    is_token_expired
)

from firebase.auth_service import FirebaseAuthService


class FirestoreDocumentNotFoundError(RuntimeError):
    """Raised when a Firestore document read returns HTTP 404."""


class FirestoreService:
    """Handle authenticated Firestore REST API operations."""

    TIMEOUT = 15
    MAX_PAGE_SIZE = 1000
    DOCUMENT_ID_FIELDS = {
        "medicines": "medicine_id",
        "medicine_batches": "batch_id",
        "customers": "customer_id",
        "sales": "sale_id",
        "sale_items": "sale_item_id",
        "credits": "credit_id",
        "credit_payments": "payment_id",
        "inventory_alerts": "alert_id",
    }

    def __init__(self):
        self.auth_service = FirebaseAuthService()

    # ==========================================
    # CONFIGURATION AND VALIDATION
    # ==========================================

    def _validate_configuration(self):
        """Check Firebase configuration."""

        if not is_firebase_configured():
            raise RuntimeError("Firebase is not configured.")

    @staticmethod
    def _validate_collection(collection):
        """Validate a top-level collection name."""

        if (
            not isinstance(collection, str)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", collection)
        ):
            raise ValueError("Invalid collection name.")

        return collection

    @staticmethod
    def _validate_document_id(document_id):
        """Validate a Firestore document ID."""

        if (
            not isinstance(document_id, str)
            or not document_id.strip()
            or "/" in document_id
            or document_id.strip() in {".", ".."}
        ):
            raise ValueError("Invalid document ID.")

        return document_id.strip()

    def _get_authenticated_context(self):
        """Get the authenticated user's ID and valid ID token."""

        if not is_logged_in():
            raise RuntimeError(
                "Please log in before accessing Firestore."
            )

        user = get_current_user()

        if not user or not user.get("user_id"):
            raise RuntimeError(
                "Authenticated user information is missing."
            )

        if is_token_expired():
            try:
                self.auth_service.refresh_session()

            except (RuntimeError, ConnectionError) as error:
                raise RuntimeError(
                    "Session expired. Please log in again."
                ) from error

        token = get_id_token()

        if not token:
            raise RuntimeError(
                "A valid Firebase ID token is unavailable."
            )

        return user["user_id"], token

    def _collection_url(self, collection, user_id):
        """Build a user-specific Firestore collection URL."""

        safe_user_id = quote(user_id, safe="")

        return (
            f"{FIRESTORE_BASE_URL}/projects/{FIREBASE_PROJECT_ID}"
            f"/databases/(default)/documents"
            f"/users/{safe_user_id}/{collection}"
        )

    def _document_url(self, collection, document_id, user_id):
        """Build a user-specific Firestore document URL."""

        return (
            f"{self._collection_url(collection, user_id)}"
            f"/{quote(document_id, safe='')}"
        )

    # ==========================================
    # FIRESTORE DATA ENCODING
    # ==========================================

    @staticmethod
    def _encode_value(value):
        """Convert Python values into Firestore REST values."""

        if value is None:
            return {"nullValue": None}

        if isinstance(value, bool):
            return {"booleanValue": value}

        if isinstance(value, int):
            return {"integerValue": str(value)}

        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError(
                    "Firestore does not support NaN or infinity."
                )

            return {"doubleValue": value}

        if isinstance(value, str):
            return {"stringValue": value}

        if isinstance(value, (list, tuple)):
            return {
                "arrayValue": {
                    "values": [
                        FirestoreService._encode_value(item)
                        for item in value
                    ]
                }
            }

        if isinstance(value, dict):
            return {
                "mapValue": {
                    "fields": {
                        str(key): FirestoreService._encode_value(item)
                        for key, item in value.items()
                    }
                }
            }

        raise ValueError(
            f"Unsupported Firestore data type: {type(value).__name__}"
        )

    @staticmethod
    def _decode_value(value):
        """Convert Firestore REST values into Python values."""

        if "nullValue" in value:
            return None

        if "booleanValue" in value:
            return value["booleanValue"]

        if "integerValue" in value:
            return int(value["integerValue"])

        if "doubleValue" in value:
            return float(value["doubleValue"])

        if "stringValue" in value:
            return value["stringValue"]

        if "arrayValue" in value:
            return [
                FirestoreService._decode_value(item)
                for item in value["arrayValue"].get("values", [])
            ]

        if "mapValue" in value:
            return FirestoreService._decode_fields(
                value["mapValue"].get("fields", {})
            )

        return None

    @staticmethod
    def _decode_fields(fields):
        """Decode a Firestore document's fields."""

        return {
            key: FirestoreService._decode_value(value)
            for key, value in fields.items()
        }

    @staticmethod
    def _encode_fields(data):
        """Encode and validate a Python dictionary for Firestore."""

        if not isinstance(data, dict) or not data:
            raise ValueError(
                "Document data must be a non-empty dictionary."
            )

        FirestoreService._validate_field_names(data)

        return {
            key: FirestoreService._encode_value(value)
            for key, value in data.items()
        }

    @staticmethod
    def _validate_field_names(data):
        """Validate top-level Firestore field names."""

        for field in data:
            if (
                not isinstance(field, str)
                or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", field)
            ):
                raise ValueError("Invalid top-level field name.")

    # ==========================================
    # HTTP RESPONSE HANDLING
    # ==========================================

    @staticmethod
    def _handle_response(response):
        """Handle Firestore API responses safely."""

        try:
            data = response.json() if response.content else {}

        except ValueError as error:
            raise RuntimeError(
                "Firestore returned an invalid response."
            ) from error

        if not isinstance(data, dict):
            data = {}

        if not response.ok:
            error = data.get("error", {})

            if not isinstance(error, dict):
                error = {}

            message = error.get(
                "message",
                "Unknown Firestore error"
            )

            if response.status_code == 401:
                message = (
                    "Firebase authentication failed. "
                    "Please log in again."
                )

            elif response.status_code == 403:
                message = (
                    "Firestore permission denied. "
                    "Check your Firestore Security Rules."
                )

            elif response.status_code == 404:
                raise FirestoreDocumentNotFoundError(
                    "The requested Firestore document was not found."
                )

            raise RuntimeError(f"Firestore error: {message}")

        return data

    def _send_request(self, method, url, token, **kwargs):
        """Send an authenticated Firestore request."""

        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {token}"

        try:
            response = requests.request(
                method,
                url,
                headers=headers,
                timeout=self.TIMEOUT,
                **kwargs
            )

        except requests.RequestException as error:
            raise ConnectionError(
                "Could not connect to Firebase Firestore."
            ) from error

        return self._handle_response(response)

    # ==========================================
    # CREATE DOCUMENT
    # ==========================================

    def create_document(self, collection, data, document_id=None):
        """Create a document inside the current user's collection."""

        self._validate_configuration()

        collection = self._validate_collection(collection)
        fields = self._encode_fields(data)

        user_id, token = self._get_authenticated_context()

        url = self._collection_url(collection, user_id)

        params = {}

        if document_id is not None:
            params["documentId"] = self._validate_document_id(
                document_id
            )

        result = self._send_request(
            "POST",
            url,
            token,
            params=params,
            json={"fields": fields}
        )

        return self._format_document(result)

    # ==========================================
    # GET DOCUMENT
    # ==========================================

    def get_document(self, collection, document_id):
        """Retrieve one document belonging to the current user."""

        self._validate_configuration()

        collection = self._validate_collection(collection)
        document_id = self._validate_document_id(document_id)

        user_id, token = self._get_authenticated_context()

        url = self._document_url(
            collection,
            document_id,
            user_id
        )

        try:
            result = self._send_request("GET", url, token)
        except FirestoreDocumentNotFoundError:
            return None

        return self._format_document(result)

    # ==========================================
    # LIST DOCUMENTS
    # ==========================================

    def list_documents(self, collection, page_size=100):
        """Retrieve documents from the current user's collection."""

        self._validate_configuration()

        collection = self._validate_collection(collection)

        if (
            type(page_size) is not int
            or not 1 <= page_size <= self.MAX_PAGE_SIZE
        ):
            raise ValueError(
                f"Page size must be between 1 and {self.MAX_PAGE_SIZE}."
            )

        user_id, token = self._get_authenticated_context()

        url = self._collection_url(collection, user_id)

        documents = []
        page_token = None
        seen_page_tokens = set()

        while True:
            params = {"pageSize": page_size}

            if page_token is not None:
                params["pageToken"] = page_token

            result = self._send_request(
                "GET",
                url,
                token,
                params=params,
            )

            if not isinstance(result, dict):
                raise RuntimeError(
                    "Firestore returned an invalid document list."
                )

            page_documents = result.get("documents", [])

            if not isinstance(page_documents, list):
                raise RuntimeError(
                    "Firestore returned an invalid document list."
                )

            documents.extend(
                self._format_document(document)
                for document in page_documents
            )

            page_token = result.get("nextPageToken")

            if not page_token:
                return documents

            if not isinstance(page_token, str) or page_token in seen_page_tokens:
                raise RuntimeError(
                    "Firestore returned an invalid pagination token."
                )

            seen_page_tokens.add(page_token)

    # ==========================================
    # UPDATE DOCUMENT
    # ==========================================

    def update_document(self, collection, document_id, data):
        """Update fields in an existing document."""

        self._validate_configuration()

        collection = self._validate_collection(collection)
        document_id = self._validate_document_id(document_id)

        fields = self._encode_fields(data)

        user_id, token = self._get_authenticated_context()

        url = self._document_url(
            collection,
            document_id,
            user_id
        )

        params = [
            ("updateMask.fieldPaths", field)
            for field in data
        ]

        result = self._send_request(
            "PATCH",
            url,
            token,
            params=params,
            json={"fields": fields}
        )

        return self._format_document(result)

    # ==========================================
    # DELETE DOCUMENT
    # ==========================================

    def delete_document(self, collection, document_id):
        """Delete a document belonging to the current user."""

        self._validate_configuration()

        collection = self._validate_collection(collection)
        document_id = self._validate_document_id(document_id)

        user_id, token = self._get_authenticated_context()

        url = self._document_url(
            collection,
            document_id,
            user_id
        )

        self._send_request("DELETE", url, token)

        return True

    # ==========================================
    # FIRESTORE TRANSACTIONS
    # ==========================================

    def begin_transaction(self):
        """Start a Firestore read-write transaction."""

        self._validate_configuration()

        user_id, token = self._get_authenticated_context()

        url = (
            f"{FIRESTORE_BASE_URL}/projects/{FIREBASE_PROJECT_ID}"
            f"/databases/(default)/documents:beginTransaction"
        )

        result = self._send_request(
            "POST",
            url,
            token,
            json={
                "options": {
                    "readWrite": {}
                }
            }
        )

        transaction_id = result.get("transaction")

        if not transaction_id:
            raise RuntimeError(
                "Firestore did not return a transaction ID."
            )

        return {
            "user_id": user_id,
            "token": token,
            "transaction": transaction_id,
            "writes": [],
            "state": "active"
        }

    @staticmethod
    def _validate_transaction_context(transaction_context):
        """Validate an active transaction context."""

        if not isinstance(transaction_context, dict):
            raise ValueError("Invalid transaction context.")

        user_id = transaction_context.get("user_id")
        token = transaction_context.get("token")
        transaction_id = transaction_context.get("transaction")
        writes = transaction_context.get("writes")
        state = transaction_context.get("state")

        if (
            not user_id
            or not token
            or not transaction_id
            or not isinstance(writes, list)
        ):
            raise ValueError("Incomplete transaction context.")

        if state not in ("active", "committed", "rolled_back"):
            raise ValueError("Invalid transaction state.")

        if state != "active":
            raise RuntimeError(
                f"Transaction is already {state}."
            )

        return user_id, token, transaction_id, writes

    def get_document_in_transaction(
        self,
        transaction_context,
        collection,
        document_id
    ):
        """Read a document inside an active Firestore transaction."""

        user_id, token, transaction_id, writes = (
            self._validate_transaction_context(transaction_context)
        )

        if writes:
            raise RuntimeError(
                "All transaction reads must happen before writes."
            )

        collection = self._validate_collection(collection)
        document_id = self._validate_document_id(document_id)

        url = self._document_url(
            collection,
            document_id,
            user_id
        )

        try:
            result = self._send_request(
                "GET",
                url,
                token,
                params={
                    "transaction": transaction_id
                }
            )
        except FirestoreDocumentNotFoundError:
            return None

        return self._format_document(result)

    def create_document_in_transaction(
        self,
        transaction_context,
        collection,
        document_id,
        data
    ):
        """Queue a document creation inside a transaction."""

        user_id, token, transaction_id, writes = (
            self._validate_transaction_context(transaction_context)
        )

        collection = self._validate_collection(collection)
        document_id = self._validate_document_id(document_id)

        fields = self._encode_fields(data)

        document_name = (
            f"projects/{FIREBASE_PROJECT_ID}"
            f"/databases/(default)/documents"
            f"/users/{quote(user_id, safe='')}"
            f"/{collection}/{quote(document_id, safe='')}"
        )

        writes.append({
            "update": {
                "name": document_name,
                "fields": fields
            },
            "currentDocument": {
                "exists": False
            }
        })

        return True

    def update_document_in_transaction(
        self,
        transaction_context,
        collection,
        document_id,
        data
    ):
        """Queue a document update inside a transaction."""

        user_id, token, transaction_id, writes = (
            self._validate_transaction_context(transaction_context)
        )

        collection = self._validate_collection(collection)
        document_id = self._validate_document_id(document_id)

        fields = self._encode_fields(data)

        document_name = (
            f"projects/{FIREBASE_PROJECT_ID}"
            f"/databases/(default)/documents"
            f"/users/{quote(user_id, safe='')}"
            f"/{collection}/{quote(document_id, safe='')}"
        )

        writes.append({
            "update": {
                "name": document_name,
                "fields": fields
            },
            "updateMask": {
                "fieldPaths": list(data.keys())
            },
            "currentDocument": {
                "exists": True
            }
        })

        return True

    def delete_document_in_transaction(
        self,
        transaction_context,
        collection,
        document_id
    ):
        """Queue a document deletion inside a transaction."""

        user_id, token, transaction_id, writes = (
            self._validate_transaction_context(transaction_context)
        )

        collection = self._validate_collection(collection)
        document_id = self._validate_document_id(document_id)

        document_name = (
            f"projects/{FIREBASE_PROJECT_ID}"
            f"/databases/(default)/documents"
            f"/users/{quote(user_id, safe='')}"
            f"/{collection}/{quote(document_id, safe='')}"
        )

        writes.append({
            "delete": document_name,
            "currentDocument": {
                "exists": True
            }
        })

        return True

    def commit_transaction(self, transaction_context):
        """Atomically commit all queued transaction writes."""

        user_id, token, transaction_id, writes = (
            self._validate_transaction_context(transaction_context)
        )

        if not writes:
            raise ValueError(
                "Cannot commit a transaction without writes."
            )

        url = (
            f"{FIRESTORE_BASE_URL}/projects/{FIREBASE_PROJECT_ID}"
            f"/databases/(default)/documents:commit"
        )

        result = self._send_request(
            "POST",
            url,
            token,
            json={
                "writes": writes,
                "transaction": transaction_id
            }
        )

        transaction_context["writes"].clear()
        transaction_context["state"] = "committed"

        return result

    def rollback_transaction(self, transaction_context):
        """Roll back a Firestore transaction."""

        user_id, token, transaction_id, writes = (
            self._validate_transaction_context(transaction_context)
        )

        url = (
            f"{FIRESTORE_BASE_URL}/projects/{FIREBASE_PROJECT_ID}"
            f"/databases/(default)/documents:rollback"
        )

        self._send_request(
            "POST",
            url,
            token,
            json={
                "transaction": transaction_id
            }
        )

        writes.clear()
        transaction_context["state"] = "rolled_back"

        return True

    # ==========================================
    # DOCUMENT FORMATTING
    # ==========================================

    @staticmethod
    def _format_document(document):
        """Return a decoded Firestore document."""

        name = document.get("name", "")
        document_id = name.rsplit("/", 1)[-1] if name else None
        data = FirestoreService._decode_fields(
            document.get("fields", {})
        )

        # Firestore's resource name is authoritative; stored fields must not
        # be able to replace either canonical or SQLite-compatible IDs.
        data["id"] = document_id
        collection = name.rsplit("/", 2)[-2] if name.count("/") >= 2 else None
        id_field = FirestoreService.DOCUMENT_ID_FIELDS.get(collection)

        if id_field is not None:
            data[id_field] = document_id

        return data
