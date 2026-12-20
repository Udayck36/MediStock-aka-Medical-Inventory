# MediStock - Customer Feedback Repository

from datetime import date, datetime
from uuid import uuid4

from config.constants import GUEST_UID
from database.sqlite_manager import (
    ensure_transaction,
    execute_query,
    fetch_all,
    fetch_one,
    get_active_workspace_uid,
)
from database.workspace_events import enqueue_sync_event, get_device_id, record_audit_log

FEEDBACK_CATEGORIES = (
    "Product Availability",
    "Billing Experience",
    "Staff Behaviour",
    "Service Quality",
    "Overall Experience",
    "Other",
)

FEEDBACK_STATUSES = (
    "New",
    "Reviewed",
    "Resolved",
)

MAX_DESCRIPTION_LENGTH = 2000
MAX_NAME_LENGTH = 120
MAX_CONTACT_LENGTH = 40


class FeedbackRepository:
    """Workspace-isolated SQLite repository for customer feedback entries."""

    ALLOWED_UPDATE_FIELDS = {
        "customer_name",
        "contact_number",
        "rating",
        "category",
        "description",
        "status",
    }

    @staticmethod
    def _active_uid():
        return get_active_workspace_uid() or GUEST_UID

    @staticmethod
    def _clean_optional(value, field_name, max_length):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f"{field_name} must be text.")
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > max_length:
            raise ValueError(f"{field_name} must be at most {max_length} characters.")
        return cleaned

    @staticmethod
    def _validate_rating(rating):
        if isinstance(rating, bool) or not isinstance(rating, int):
            raise ValueError("Rating must be an integer between 1 and 5.")
        if rating < 1 or rating > 5:
            raise ValueError("Rating must be between 1 and 5.")
        return rating

    @staticmethod
    def _validate_category(category):
        if not isinstance(category, str):
            raise ValueError("Feedback category must be text.")
        cleaned = category.strip()
        if cleaned not in FEEDBACK_CATEGORIES:
            raise ValueError(
                f"Invalid feedback category '{cleaned}'. "
                f"Choose one of: {', '.join(FEEDBACK_CATEGORIES)}."
            )
        return cleaned

    @staticmethod
    def _validate_status(status):
        if not isinstance(status, str):
            raise ValueError("Feedback status must be text.")
        cleaned = status.strip()
        if cleaned not in FEEDBACK_STATUSES:
            raise ValueError(
                f"Invalid feedback status '{cleaned}'. "
                f"Choose one of: {', '.join(FEEDBACK_STATUSES)}."
            )
        return cleaned

    @staticmethod
    def _validate_description(description):
        if description is None:
            return ""
        if not isinstance(description, str):
            raise ValueError("Feedback description must be text.")
        cleaned = description.strip()
        if len(cleaned) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(
                f"Feedback description must be at most {MAX_DESCRIPTION_LENGTH} characters."
            )
        return cleaned

    @staticmethod
    def _validate_timestamp(value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(value, datetime):
            return value.strftime("%Y-%m-%d %H:%M:%S")
        if not isinstance(value, str):
            raise ValueError("Feedback date/time must be a valid timestamp string.")
        raw = value.strip()
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(raw[:19], fmt)
                return parsed.strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
        raise ValueError("Invalid feedback date/time format. Use YYYY-MM-DD HH:MM:SS.")

    @staticmethod
    def _validate_date_filter(value, field_name):
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if isinstance(value, date):
            return value.isoformat()
        if not isinstance(value, str):
            raise ValueError(f"{field_name} must be a date in YYYY-MM-DD format.")
        cleaned = value.strip()[:10]
        try:
            return date.fromisoformat(cleaned).isoformat()
        except ValueError as exc:
            raise ValueError(f"Invalid {field_name}. Use YYYY-MM-DD format.") from exc

    @staticmethod
    def _to_sync_payload(row_dict):
        return {
            "document_id": row_dict["uuid"],
            "account_uid": row_dict["account_uid"],
            "customer_name": row_dict["customer_name"],
            "contact_number": row_dict["contact_number"],
            "rating": int(row_dict["rating"]),
            "category": row_dict["category"],
            "description": row_dict["description"] or "",
            "status": row_dict["status"],
            "version": int(row_dict["version"] or 1),
            "last_modified_by": row_dict["last_modified_by"],
            "created_at": row_dict["created_at"],
            "updated_at": row_dict["updated_at"],
            "deleted_at": row_dict["deleted_at"],
        }

    def add_feedback(
        self,
        rating,
        category,
        description="",
        customer_name=None,
        contact_number=None,
        status="New",
        created_at=None,
    ):
        """Record a customer feedback entry atomically in the active workspace."""
        clean_rating = self._validate_rating(rating)
        clean_category = self._validate_category(category)
        clean_desc = self._validate_description(description)
        clean_name = self._clean_optional(customer_name, "Customer name", MAX_NAME_LENGTH)
        clean_contact = self._clean_optional(contact_number, "Contact number", MAX_CONTACT_LENGTH)
        clean_status = self._validate_status(status)
        clean_created = self._validate_timestamp(created_at)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        account_uid = self._active_uid()
        fb_uuid = str(uuid4())
        device = get_device_id()

        with ensure_transaction():
            cursor = execute_query(
                """
                INSERT INTO customer_feedback (
                    uuid,
                    account_uid,
                    customer_name,
                    contact_number,
                    rating,
                    category,
                    description,
                    status,
                    version,
                    last_modified_by,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    fb_uuid,
                    account_uid,
                    clean_name,
                    clean_contact,
                    clean_rating,
                    clean_category,
                    clean_desc,
                    clean_status,
                    device,
                    clean_created,
                    now_str,
                ),
            )
            fb_id = cursor.lastrowid
            saved = self.get_feedback_by_id(fb_id, include_deleted=True)
            payload = self._to_sync_payload(dict(saved))
            record_audit_log("create", "customer_feedback", fb_id, fb_uuid, None, payload)
            enqueue_sync_event("customer_feedback", fb_uuid, "upsert", payload, base_version=1)
            return fb_id

    def get_feedback_by_id(self, feedback_id, include_deleted=False):
        account_uid = self._active_uid()
        if include_deleted:
            return fetch_one(
                """
                SELECT * FROM customer_feedback
                WHERE feedback_id = ? AND account_uid = ?
                """,
                (feedback_id, account_uid),
            )
        return fetch_one(
            """
            SELECT * FROM customer_feedback
            WHERE feedback_id = ? AND account_uid = ? AND deleted_at IS NULL
            """,
            (feedback_id, account_uid),
        )

    def get_all_feedback(self):
        account_uid = self._active_uid()
        return fetch_all(
            """
            SELECT * FROM customer_feedback
            WHERE account_uid = ? AND deleted_at IS NULL
            ORDER BY created_at DESC, feedback_id DESC
            """,
            (account_uid,),
        )

    def filter_feedback(
        self,
        search="",
        rating=None,
        category=None,
        status=None,
        start_date=None,
        end_date=None,
    ):
        """Return active feedback entries matching optional search and filter criteria."""
        account_uid = self._active_uid()
        clauses = ["account_uid = ?", "deleted_at IS NULL"]
        params = [account_uid]

        if search is not None:
            if not isinstance(search, str):
                raise ValueError("Search term must be text.")
            term = search.strip()
            if term:
                pattern = f"%{term}%"
                clauses.append(
                    "(COALESCE(customer_name, '') LIKE ? "
                    "OR COALESCE(contact_number, '') LIKE ? "
                    "OR category LIKE ? "
                    "OR description LIKE ?)"
                )
                params.extend([pattern, pattern, pattern, pattern])

        if rating is not None and str(rating).strip() != "":
            clauses.append("rating = ?")
            params.append(self._validate_rating(int(rating) if not isinstance(rating, bool) else rating))

        if category is not None and str(category).strip() not in ("", "All"):
            clauses.append("category = ?")
            params.append(self._validate_category(category))

        if status is not None and str(status).strip() not in ("", "All"):
            clauses.append("status = ?")
            params.append(self._validate_status(status))

        clean_start = self._validate_date_filter(start_date, "start date")
        clean_end = self._validate_date_filter(end_date, "end date")
        if clean_start and clean_end and clean_start > clean_end:
            raise ValueError("Start date cannot be after end date.")
        if clean_start:
            clauses.append("date(created_at) >= date(?)")
            params.append(clean_start)
        if clean_end:
            clauses.append("date(created_at) <= date(?)")
            params.append(clean_end)

        where_sql = " AND ".join(clauses)
        return fetch_all(
            f"""
            SELECT * FROM customer_feedback
            WHERE {where_sql}
            ORDER BY created_at DESC, feedback_id DESC
            """,
            tuple(params),
        )

    def update_feedback(self, feedback_id, **updates):
        """Update permitted fields of an existing active feedback entry."""
        if not updates:
            raise ValueError("At least one field must be provided for update.")
        invalid = set(updates) - self.ALLOWED_UPDATE_FIELDS
        if invalid:
            raise ValueError(f"Invalid feedback fields: {', '.join(sorted(invalid))}")

        clean = {}
        if "customer_name" in updates:
            clean["customer_name"] = self._clean_optional(
                updates["customer_name"], "Customer name", MAX_NAME_LENGTH
            )
        if "contact_number" in updates:
            clean["contact_number"] = self._clean_optional(
                updates["contact_number"], "Contact number", MAX_CONTACT_LENGTH
            )
        if "rating" in updates:
            clean["rating"] = self._validate_rating(updates["rating"])
        if "category" in updates:
            clean["category"] = self._validate_category(updates["category"])
        if "description" in updates:
            clean["description"] = self._validate_description(updates["description"])
        if "status" in updates:
            clean["status"] = self._validate_status(updates["status"])

        existing = self.get_feedback_by_id(feedback_id)
        if existing is None:
            raise ValueError("Feedback entry not found.")

        new_version = int(existing["version"] or 1) + 1
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        device = get_device_id()
        set_clause = ", ".join(f"{col} = ?" for col in clean)
        params = list(clean.values()) + [
            new_version,
            device,
            now_str,
            feedback_id,
            self._active_uid(),
        ]

        with ensure_transaction():
            cursor = execute_query(
                f"""
                UPDATE customer_feedback
                SET {set_clause},
                    version = ?,
                    last_modified_by = ?,
                    updated_at = ?
                WHERE feedback_id = ? AND account_uid = ? AND deleted_at IS NULL
                """,
                tuple(params),
            )
            if cursor.rowcount == 0:
                return 0
            updated = self.get_feedback_by_id(feedback_id)
            payload = self._to_sync_payload(dict(updated))
            record_audit_log("update", "customer_feedback", feedback_id, updated["uuid"], dict(existing), payload)
            enqueue_sync_event("customer_feedback", updated["uuid"], "upsert", payload, base_version=new_version)
            return cursor.rowcount

    def update_status(self, feedback_id, status):
        return self.update_feedback(feedback_id, status=status)

    def delete_feedback(self, feedback_id):
        """Soft-delete a feedback entry while preserving audit and sync tombstone history."""
        existing = self.get_feedback_by_id(feedback_id)
        if existing is None:
            raise ValueError("Feedback entry not found.")

        new_version = int(existing["version"] or 1) + 1
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        device = get_device_id()

        with ensure_transaction():
            cursor = execute_query(
                """
                UPDATE customer_feedback
                SET deleted_at = ?,
                    version = ?,
                    last_modified_by = ?,
                    updated_at = ?
                WHERE feedback_id = ? AND account_uid = ? AND deleted_at IS NULL
                """,
                (now_str, new_version, device, now_str, feedback_id, self._active_uid()),
            )
            if cursor.rowcount == 0:
                return 0
            deleted = self.get_feedback_by_id(feedback_id, include_deleted=True)
            payload = self._to_sync_payload(dict(deleted))
            record_audit_log("delete", "customer_feedback", feedback_id, deleted["uuid"], dict(existing), payload)
            enqueue_sync_event("customer_feedback", deleted["uuid"], "delete", payload, base_version=new_version)
            return cursor.rowcount
