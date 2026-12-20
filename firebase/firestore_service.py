"""Firebase Cloud Firestore REST client with user-isolated paths and optimistic preconditions."""

from datetime import datetime, timezone

import requests

from firebase.firebase_config import FIREBASE_FIRESTORE_BASE_URL, FIREBASE_PROJECT_ID


REQUEST_TIMEOUT = (5, 20)


class FirestoreError(RuntimeError):
    """Raised on Firestore API or connectivity failures."""


class SyncConflictError(FirestoreError):
    """Raised when a cloud document version conflicts with a local base version."""


def _utc_now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def encode_firestore_value(value):
    if value is None:
        return {"nullValue": None}
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": float(value)}
    if isinstance(value, list):
        return {"arrayValue": {"values": [encode_firestore_value(v) for v in value]}}
    if isinstance(value, dict):
        return {"mapValue": {"fields": {str(k): encode_firestore_value(v) for k, v in value.items()}}}
    return {"stringValue": str(value)}


def decode_firestore_value(wrapped):
    if not isinstance(wrapped, dict):
        return wrapped
    if "nullValue" in wrapped:
        return None
    if "booleanValue" in wrapped:
        return bool(wrapped["booleanValue"])
    if "integerValue" in wrapped:
        return int(wrapped["integerValue"])
    if "doubleValue" in wrapped:
        return float(wrapped["doubleValue"])
    if "stringValue" in wrapped:
        return str(wrapped["stringValue"])
    if "timestampValue" in wrapped:
        return str(wrapped["timestampValue"])
    if "arrayValue" in wrapped:
        return [decode_firestore_value(v) for v in wrapped["arrayValue"].get("values", [])]
    if "mapValue" in wrapped:
        return {
            k: decode_firestore_value(v)
            for k, v in wrapped["mapValue"].get("fields", {}).items()
        }
    return None


def encode_document(data):
    return {"fields": {str(k): encode_firestore_value(v) for k, v in data.items()}}


def decode_document(doc):
    fields = doc.get("fields") or {}
    decoded = {k: decode_firestore_value(v) for k, v in fields.items()}
    decoded["_updateTime"] = doc.get("updateTime")
    decoded["_name"] = doc.get("name")
    return decoded


class FirestoreService:
    """User-isolated Firestore REST API operations under users/{uid}/{collection}/{doc_id}."""

    def __init__(self, http_client=None, base_url=None):
        self._http = http_client or requests
        self._base_url = (base_url or FIREBASE_FIRESTORE_BASE_URL).rstrip("/")

    def _doc_url(self, uid, collection, doc_id):
        return f"{self._base_url}/users/{uid}/{collection}/{doc_id}"

    def _col_url(self, uid, collection):
        return f"{self._base_url}/users/{uid}/{collection}"

    @staticmethod
    def _headers(id_token):
        if not id_token:
            raise FirestoreError("Authentication token is required for Firestore access.")
        return {
            "Authorization": f"Bearer {id_token}",
            "Content-Type": "application/json",
        }

    def get_document(self, uid, collection, doc_id, id_token):
        try:
            resp = self._http.get(
                self._doc_url(uid, collection, doc_id),
                headers=self._headers(id_token),
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as error:
            raise FirestoreError("Unable to reach Cloud Firestore.") from error

        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise FirestoreError(f"Firestore read failed (HTTP {resp.status_code}).")
        return decode_document(resp.json())

    def list_collection(self, uid, collection, id_token, page_size=200):
        docs = []
        next_token = None
        while True:
            params = {"pageSize": page_size}
            if next_token:
                params["pageToken"] = next_token
            try:
                resp = self._http.get(
                    self._col_url(uid, collection),
                    headers=self._headers(id_token),
                    params=params,
                    timeout=REQUEST_TIMEOUT,
                )
            except requests.RequestException as error:
                raise FirestoreError("Unable to reach Cloud Firestore.") from error
            if resp.status_code == 404:
                return []
            if resp.status_code >= 400:
                raise FirestoreError(f"Firestore list failed (HTTP {resp.status_code}).")
            body = resp.json()
            for item in body.get("documents", []):
                docs.append(decode_document(item))
            next_token = body.get("nextPageToken")
            if not next_token:
                break
        return docs

    def upsert_document(self, uid, collection, doc_id, data, id_token, expected_base_version=None):
        """Write a document under users/{uid}/{collection}/{doc_id} with metadata."""
        payload = dict(data)
        payload["document_id"] = doc_id
        payload.setdefault("created_at", _utc_now_iso())
        payload["updated_at"] = _utc_now_iso()
        payload.setdefault("deleted_at", None)
        payload.setdefault("schema_version", 2)
        payload.setdefault("version", int(expected_base_version or 1))

        params = {}
        if expected_base_version is not None and int(expected_base_version) > 1:
            remote = self.get_document(uid, collection, doc_id, id_token)
            if remote is not None:
                remote_ver = int(remote.get("version") or 1)
                if remote_ver >= int(expected_base_version):
                    raise SyncConflictError(
                        f"Version conflict on {collection}/{doc_id}: "
                        f"cloud version {remote_ver} >= local {expected_base_version}."
                    )
                if remote.get("_updateTime"):
                    params["currentDocument.updateTime"] = remote["_updateTime"]

        try:
            resp = self._http.patch(
                self._doc_url(uid, collection, doc_id),
                headers=self._headers(id_token),
                params=params or None,
                json=encode_document(payload),
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as error:
            raise FirestoreError("Unable to reach Cloud Firestore.") from error

        if resp.status_code in (409, 412):
            raise SyncConflictError(f"Concurrent update conflict on {collection}/{doc_id}.")
        if resp.status_code == 403 and collection == "sales":
            # Sales are immutable in firestore.rules (allow update: if false).
            # If a retry hits 403 because this exact sale UUID already exists, treat as idempotent success.
            try:
                existing = self.get_document(uid, collection, doc_id, id_token)
                if existing is not None and existing.get("document_id") == doc_id:
                    return existing
            except FirestoreError:
                pass
        if resp.status_code >= 400:
            raise FirestoreError(f"Firestore write failed (HTTP {resp.status_code}).")
        return decode_document(resp.json())

    def apply_stock_delta_safe(
        self,
        uid,
        batch_uuid,
        delta,
        expected_base_version,
        id_token,
        fallback_payload=None,
        event_uuid=None,
    ):
        """
        Concurrency-safe, idempotent stock delta sync using Firestore updateTime precondition commit.

        Prevents two devices from silently overwriting each other's stock deductions AND prevents
        duplicate stock deductions when an outbox event is retried after an interrupted response.
        """
        remote = self.get_document(uid, "batches", batch_uuid, id_token)
        if remote is None:
            if fallback_payload is None:
                raise FirestoreError(f"Remote batch {batch_uuid} not found.")
            initial = dict(fallback_payload)
            if event_uuid:
                initial["applied_event_uuids"] = [str(event_uuid)]
            return self.upsert_document(uid, "batches", batch_uuid, initial, id_token)

        applied = list(remote.get("applied_event_uuids") or [])
        if event_uuid and str(event_uuid) in applied:
            # Idempotent retry: this exact stock delta event was already committed on Firestore.
            return remote

        remote_qty = int(remote.get("quantity") or 0)
        remote_ver = int(remote.get("version") or 1)
        new_qty = remote_qty + int(delta)
        if new_qty < 0:
            raise SyncConflictError(
                f"Stock conflict on batch {batch_uuid}: remote qty {remote_qty} cannot absorb delta {delta}."
            )

        updated = {k: v for k, v in remote.items() if not k.startswith("_")}
        updated["quantity"] = new_qty
        updated["version"] = remote_ver + 1
        updated["updated_at"] = _utc_now_iso()
        if event_uuid:
            applied.append(str(event_uuid))
            updated["applied_event_uuids"] = applied[-100:]

        doc_path = f"projects/{FIREBASE_PROJECT_ID}/databases/(default)/documents/users/{uid}/batches/{batch_uuid}"
        commit_url = f"{self._base_url.rsplit('/documents', 1)[0]}/documents:commit"
        commit_body = {
            "writes": [{
                "update": {
                    "name": doc_path,
                    "fields": encode_document(updated)["fields"],
                },
                "currentDocument": {"updateTime": remote["_updateTime"]},
            }]
        }
        try:
            resp = self._http.post(
                commit_url,
                headers=self._headers(id_token),
                json=commit_body,
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as error:
            raise FirestoreError("Unable to reach Cloud Firestore.") from error

        if resp.status_code in (409, 412):
            raise SyncConflictError(
                f"Concurrent modification detected on batch {batch_uuid}; retrying safely."
            )
        if resp.status_code >= 400:
            raise FirestoreError(f"Firestore commit failed (HTTP {resp.status_code}).")
        return updated


firestore_service = FirestoreService()
