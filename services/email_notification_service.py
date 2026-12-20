"""Modular asynchronous email notification service for MediStock (Phase 2).

Uses the official Resend Python SDK with credentials loaded strictly from .env:
    RESEND_API_KEY
    RESEND_FROM_EMAIL (e.g. onboarding@resend.dev for testing)

Design guarantees:
- Authenticated users ONLY: Guest Mode is strictly blocked from email delivery.
- Recipient email is read from the active Firebase Authentication session.
- Independent batch-level expiry details (medicine, batch, expiry, qty, days left).
- Persistent per-user duplicate prevention and Resend idempotency keys for retries.
- Non-blocking background execution so the PyQt5 UI never freezes.
- API keys are never hardcoded, logged, or persisted in SQLite/settings.json.
- Provider interface (EmailProvider) allows future migration to a secure backend.
"""

import hashlib
import html
import json
import os
import re
import smtplib
import socket
import threading
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import requests
from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from config.constants import APP_NAME, EXPIRY_WARNING_DAYS, GUEST_UID
from config.settings import get_resend_config, load_settings
from database.sqlite_manager import (
    execute_query,
    get_account_db_path,
    get_active_workspace_path,
    get_active_workspace_uid,
    sanitize_uid,
)
from database.workspace_events import (
    register_inventory_change_listener,
    unregister_inventory_change_listener,
)
from firebase.credential_store import credential_store as default_credential_store
from firebase.session_manager import session_manager as default_session_manager
from services.alert_service import AlertService
from services.desktop_notification_service import ALERT_TYPE_ORDER, build_condition_key
from services.notification_service import send_smtp_email

EMAIL_STATE_FILENAME = "email_notifications.json"
EMAIL_CONFIG_FILENAME = "email_config.json"
EMAIL_STATE_VERSION = 1
MAX_EMAIL_HISTORY = 200
DEFAULT_EMAIL_CHECK_INTERVAL_MS = 5 * 60 * 1000
DEFAULT_EMAIL_DEBOUNCE_MS = 1200
DEFAULT_EMAIL_INITIAL_DELAY_MS = 1500

PROVIDER_RESEND = "resend"
PROVIDER_GMAIL_SMTP = "gmail_smtp"
VALID_EMAIL_PROVIDERS = (PROVIDER_RESEND, PROVIDER_GMAIL_SMTP)
DEFAULT_GMAIL_SMTP_HOST = "smtp.gmail.com"
DEFAULT_GMAIL_SMTP_PORT = 587
PROVIDER_LABELS = {
    PROVIDER_RESEND: "Resend",
    PROVIDER_GMAIL_SMTP: "Gmail SMTP",
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_RESEND_KEY_RE = re.compile(r"re_[A-Za-z0-9_]{8,}")

_SECTION_META = {
    "out_of_stock": ("Out of Stock Medicines", "#DC2626"),
    "expired": ("Expired Medicine Batches", "#B91C1C"),
    "critical_stock": ("Critical Stock Medicines", "#C2410C"),
    "near_expiry": ("Expiring Medicine Batches", "#2563EB"),
    "low_stock": ("Low Stock Medicines", "#B45309"),
}


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _is_valid_email(value):
    return isinstance(value, str) and bool(_EMAIL_RE.match(value.strip()))


def sanitize_error_message(error, api_key=""):
    """Strip any API keys, passwords, or token-like strings before logging."""
    text = str(error or "Unknown email delivery error.")
    if isinstance(api_key, str):
        secrets = [api_key] if api_key else []
    else:
        secrets = [str(s) for s in (api_key or ()) if s]
    for secret in secrets:
        text = text.replace(secret, "<redacted>")
    text = _RESEND_KEY_RE.sub("<redacted>", text)
    return text[:400]


def normalize_provider_name(name):
    """Normalize provider identifier to 'resend' or 'gmail_smtp'."""
    val = str(name or "").strip().lower().replace(" ", "_")
    if val in (PROVIDER_GMAIL_SMTP, "gmail", "smtp"):
        return PROVIDER_GMAIL_SMTP
    return PROVIDER_RESEND


def resolve_email_config_path(workspace_uid, explicit_path=None):
    """Resolve the isolated per-user non-secret email config path (never Guest)."""
    if explicit_path is not None:
        return Path(explicit_path)
    uid = sanitize_uid(workspace_uid)
    if not uid or uid == GUEST_UID:
        raise ValueError("Guest Mode does not have an email notification configuration.")
    active_db = get_active_workspace_path()
    if active_db is not None and uid == sanitize_uid(get_active_workspace_uid()):
        return Path(active_db).parent / EMAIL_CONFIG_FILENAME
    return get_account_db_path(uid).parent / EMAIL_CONFIG_FILENAME


def _default_email_state(workspace_uid):
    return {
        "version": EMAIL_STATE_VERSION,
        "workspace_uid": sanitize_uid(workspace_uid),
        "active_conditions": {},
        "pending_idempotency": {},
        "history": [],
    }


def resolve_email_state_path(workspace_uid, explicit_path=None):
    """Resolve the isolated per-user email state path (never created for Guest)."""
    if explicit_path is not None:
        return Path(explicit_path)
    uid = sanitize_uid(workspace_uid)
    if not uid or uid == GUEST_UID:
        raise ValueError("Guest Mode does not have an email notification state file.")
    active_db = get_active_workspace_path()
    if active_db is not None and uid == sanitize_uid(get_active_workspace_uid()):
        return Path(active_db).parent / EMAIL_STATE_FILENAME
    return get_account_db_path(uid).parent / EMAIL_STATE_FILENAME


class EmailProvider(ABC):
    """Abstract email transport so Resend can later be swapped for a backend API."""

    @abstractmethod
    def send(self, from_email, to_email, subject, html_body, text_body, idempotency_key=None):
        """Send an email and return {'id': message_id} or raise RuntimeError."""


class ResendEmailProvider(EmailProvider):
    """Resend Python SDK provider reading API credentials from config.settings.get_resend_config."""

    def __init__(self, config_loader=None, resend_module=None):
        self._config_loader = config_loader or get_resend_config
        self._resend_module = resend_module
        self._sdk_lock = threading.Lock()

    def _get_resend(self):
        if self._resend_module is not None:
            return self._resend_module
        import resend
        return resend

    def get_from_email(self):
        cfg = self._config_loader() or {}
        return str(cfg.get("from_email") or "").strip()

    def is_configured(self):
        cfg = self._config_loader() or {}
        return bool(str(cfg.get("api_key") or "").strip() and str(cfg.get("from_email") or "").strip())

    def send(self, from_email, to_email, subject, html_body, text_body, idempotency_key=None):
        cfg = self._config_loader() or {}
        api_key = str(cfg.get("api_key") or "").strip()
        sender = str(from_email or cfg.get("from_email") or "").strip()

        if not api_key:
            raise RuntimeError("RESEND_API_KEY is not configured in .env.")
        if not sender:
            raise RuntimeError("RESEND_FROM_EMAIL is not configured in .env.")
        if not _is_valid_email(to_email):
            raise RuntimeError("Authenticated user email address is invalid.")

        resend_sdk = self._get_resend()
        params = {
            "from": sender,
            "to": [to_email.strip()],
            "subject": subject,
            "html": html_body,
            "text": text_body,
        }
        options = {"idempotency_key": idempotency_key} if idempotency_key else None

        try:
            with self._sdk_lock:
                resend_sdk.api_key = api_key
                if options is not None:
                    response = resend_sdk.Emails.send(params, options=options)
                else:
                    response = resend_sdk.Emails.send(params)
        except (requests.exceptions.RequestException, ConnectionError, TimeoutError, OSError) as net_err:
            safe = sanitize_error_message(net_err, api_key)
            raise RuntimeError(f"Network error contacting Resend: {safe}") from net_err
        except Exception as err:
            safe = sanitize_error_message(err, api_key)
            err_name = type(err).__name__
            low = safe.lower()
            if err_name == "InvalidApiKeyError" or "invalid api key" in low or "unauthorized" in low:
                raise RuntimeError("Invalid Resend API credentials (check RESEND_API_KEY in .env).") from err
            if err_name == "MissingApiKeyError":
                raise RuntimeError("RESEND_API_KEY is missing in .env.") from err
            if err_name == "RateLimitError" or "rate limit" in low:
                raise RuntimeError("Resend API rate limit reached; will retry on next check.") from err
            if (
                err_name == "ValidationError"
                and ("only send testing emails" in low or "verify a domain" in low)
            ):
                raise RuntimeError(
                    "Resend testing sender restriction: onboarding@resend.dev can only deliver to "
                    "your verified Resend account email until a custom domain is verified."
                ) from err
            raise RuntimeError(f"Resend delivery error ({err_name}): {safe}") from err

        if isinstance(response, dict):
            msg_id = str(response.get("id") or "")
        else:
            msg_id = str(getattr(response, "id", "") or "")
        return {"id": msg_id}


class GmailSMTPEmailProvider(EmailProvider):
    """Gmail SMTP provider using stdlib smtplib + STARTTLS and OS-stored App Passwords."""

    def __init__(
        self,
        host=DEFAULT_GMAIL_SMTP_HOST,
        port=DEFAULT_GMAIL_SMTP_PORT,
        username="",
        password_provider=None,
        timeout=15,
        smtp_factory=None,
    ):
        self.host = str(host or DEFAULT_GMAIL_SMTP_HOST).strip()
        self.port = int(port or DEFAULT_GMAIL_SMTP_PORT)
        self.username = str(username or "").strip()
        self._password_provider = password_provider
        self._timeout = int(timeout)
        self._smtp_factory = smtp_factory

    def get_from_email(self):
        return self.username

    def _resolve_password(self):
        if callable(self._password_provider):
            return str(self._password_provider() or "").strip()
        return ""

    def is_configured(self):
        return bool(
            self.host
            and 1 <= int(self.port) <= 65535
            and _is_valid_email(self.username)
            and self._resolve_password()
        )

    def send(self, from_email, to_email, subject, html_body, text_body, idempotency_key=None):
        host = str(self.host or "").strip()
        try:
            port = int(self.port)
        except (TypeError, ValueError):
            raise RuntimeError("SMTP port must be a valid number between 1 and 65535.")
        username = str(self.username or "").strip()
        password = self._resolve_password()
        sender = str(from_email or username).strip()

        if not host:
            raise RuntimeError("Gmail SMTP host is required (default: smtp.gmail.com).")
        if not (1 <= port <= 65535):
            raise RuntimeError("SMTP port must be between 1 and 65535.")
        if not _is_valid_email(username):
            raise RuntimeError("Enter a valid Gmail address for SMTP Username.")
        if not password:
            raise RuntimeError(
                "Gmail App Password is not configured. Save a 16-character Google App Password in Settings."
            )
        if not _is_valid_email(to_email):
            raise RuntimeError("Authenticated user email address is invalid.")

        try:
            send_smtp_email(
                host=host,
                port=port,
                username=username,
                password=password,
                from_email=sender,
                to_email=to_email.strip(),
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                timeout=self._timeout,
                smtp_factory=self._smtp_factory,
            )
        except smtplib.SMTPAuthenticationError as auth_err:
            raise RuntimeError(
                "Gmail SMTP authentication failed. Verify your Gmail address and 16-character "
                "Google App Password (regular Google passwords are not supported)."
            ) from auth_err
        except (
            smtplib.SMTPConnectError,
            socket.gaierror,
            socket.timeout,
            TimeoutError,
            ConnectionError,
            OSError,
        ) as net_err:
            safe = sanitize_error_message(net_err, [password])
            raise RuntimeError(
                f"Unable to connect to Gmail SMTP server ({host}:{port}): {safe}"
            ) from net_err
        except smtplib.SMTPException as smtp_err:
            safe = sanitize_error_message(smtp_err, [password])
            raise RuntimeError(f"Gmail SMTP delivery error ({type(smtp_err).__name__}): {safe}") from smtp_err
        except Exception as err:
            safe = sanitize_error_message(err, [password])
            raise RuntimeError(f"Gmail SMTP error: {safe}") from err

        return {"id": f"smtp:{uuid4().hex[:12]}"}


def build_test_email(provider_name, user_email=None):
    """Build a simple test email that does not trigger inventory alerts."""
    label = PROVIDER_LABELS.get(normalize_provider_name(provider_name), "Email")
    timestamp = _now_iso()
    subject = f"{APP_NAME} — Test Email ({label})"
    text_body = (
        f"Hello,\n\n"
        f"This is a test email from {APP_NAME} verifying your {label} delivery configuration.\n"
        f"Timestamp: {timestamp}\n"
        + (f"Account: {user_email}\n" if user_email else "")
        + "\nNo actual inventory alerts were triggered by this test."
    )
    html_body = (
        "<div style='font-family:Segoe UI,Arial,sans-serif;max-width:560px;margin:0 auto;"
        "padding:20px;color:#0f172a;background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;'>"
        f"<h2 style='margin:0 0 8px 0;color:#0f172a;'>{html.escape(APP_NAME)} Test Email</h2>"
        f"<p style='margin:0 0 10px 0;font-size:14px;color:#334155;'>"
        f"Your <strong>{html.escape(label)}</strong> email provider is configured and working properly."
        "</p>"
        f"<p style='margin:0 0 8px 0;font-size:12px;color:#64748b;'>"
        f"Timestamp: {html.escape(timestamp)}"
        + (f" · Account: <strong>{html.escape(user_email)}</strong>" if user_email else "")
        + "</p>"
        "<hr style='margin:16px 0 10px 0;border:none;border-top:1px solid #e2e8f0;'/>"
        "<p style='margin:0;font-size:11px;color:#64748b;'>"
        "No actual inventory alerts were triggered by this test message."
        "</p></div>"
    )
    return subject, text_body, html_body


class EmailNotificationStateStore:
    """Thread-safe per-user JSON state store for email duplicate prevention & history."""

    def __init__(self, state_path=None):
        self._explicit_path = Path(state_path) if state_path is not None else None
        self._lock = threading.RLock()

    def path_for(self, workspace_uid):
        return resolve_email_state_path(workspace_uid, explicit_path=self._explicit_path)

    def load_from_path(self, path, workspace_uid):
        uid = sanitize_uid(workspace_uid)
        target = Path(path)
        with self._lock:
            if not target.exists():
                return _default_email_state(uid)
            try:
                raw = json.loads(target.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return _default_email_state(uid)
                active = raw.get("active_conditions")
                pending = raw.get("pending_idempotency")
                history = raw.get("history")
                return {
                    "version": EMAIL_STATE_VERSION,
                    "workspace_uid": sanitize_uid(raw.get("workspace_uid") or uid),
                    "active_conditions": active if isinstance(active, dict) else {},
                    "pending_idempotency": pending if isinstance(pending, dict) else {},
                    "history": history if isinstance(history, list) else [],
                }
            except (OSError, json.JSONDecodeError, ValueError):
                return _default_email_state(uid)

    def save_to_path(self, path, state, workspace_uid):
        uid = sanitize_uid(workspace_uid)
        target = Path(path)
        payload = {
            "version": EMAIL_STATE_VERSION,
            "workspace_uid": uid,
            "active_conditions": dict(state.get("active_conditions") or {}),
            "pending_idempotency": dict(state.get("pending_idempotency") or {}),
            "history": list(state.get("history") or [])[-MAX_EMAIL_HISTORY:],
        }
        with self._lock:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = target.with_suffix(target.suffix + ".tmp")
            tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp_path, target)
        return target

    def load(self, workspace_uid):
        return self.load_from_path(self.path_for(workspace_uid), workspace_uid)

    def save(self, state, workspace_uid):
        return self.save_to_path(self.path_for(workspace_uid), state, workspace_uid)

    def get_history(self, workspace_uid, limit=50):
        state = self.load(workspace_uid)
        items = list(reversed(state.get("history") or []))
        return items[: max(0, int(limit))] if limit is not None else items

    def get_active_conditions(self, workspace_uid):
        return dict(self.load(workspace_uid).get("active_conditions") or {})

    def config_path_for(self, workspace_uid):
        return resolve_email_config_path(workspace_uid)

    def load_config(self, workspace_uid):
        uid = sanitize_uid(workspace_uid)
        defaults = {
            "email_provider": PROVIDER_RESEND,
            "smtp_host": DEFAULT_GMAIL_SMTP_HOST,
            "smtp_port": DEFAULT_GMAIL_SMTP_PORT,
            "smtp_user": "",
        }
        path = self.config_path_for(uid)
        with self._lock:
            if not path.exists():
                return defaults
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return defaults
                defaults["email_provider"] = normalize_provider_name(raw.get("email_provider"))
                host = str(raw.get("smtp_host") or "").strip()
                defaults["smtp_host"] = host or DEFAULT_GMAIL_SMTP_HOST
                try:
                    port = int(raw.get("smtp_port", DEFAULT_GMAIL_SMTP_PORT))
                    defaults["smtp_port"] = port if 1 <= port <= 65535 else DEFAULT_GMAIL_SMTP_PORT
                except (TypeError, ValueError):
                    defaults["smtp_port"] = DEFAULT_GMAIL_SMTP_PORT
                defaults["smtp_user"] = str(raw.get("smtp_user") or "").strip()
                return defaults
            except (OSError, json.JSONDecodeError, ValueError):
                return defaults

    def save_config(self, workspace_uid, config):
        uid = sanitize_uid(workspace_uid)
        path = self.config_path_for(uid)
        host = str(config.get("smtp_host") or "").strip() or DEFAULT_GMAIL_SMTP_HOST
        try:
            port = int(config.get("smtp_port", DEFAULT_GMAIL_SMTP_PORT))
        except (TypeError, ValueError):
            raise ValueError("SMTP port must be a valid integer between 1 and 65535.")
        if not (1 <= port <= 65535):
            raise ValueError("SMTP port must be between 1 and 65535.")

        # Explicitly store ONLY non-secret fields; passwords stay in OS credential manager.
        sanitized = {
            "email_provider": normalize_provider_name(config.get("email_provider")),
            "smtp_host": host,
            "smtp_port": port,
            "smtp_user": str(config.get("smtp_user") or "").strip(),
        }
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = path.with_suffix(path.suffix + ".tmp")
            tmp_path.write_text(json.dumps(sanitized, indent=2), encoding="utf-8")
            os.replace(tmp_path, path)
        return sanitized


def _format_days_label(alert):
    days = alert.get("days_remaining")
    if days is None:
        return "—"
    if days < 0:
        ago = abs(int(days))
        return f"Expired {ago} day{'s' if ago != 1 else ''} ago"
    if days == 0:
        return "Expires today (0 days)"
    if days == 1:
        return "1 day remaining"
    return f"{int(days)} days remaining"


def build_alert_email(alerts, user_email=None):
    """Build subject, plain-text body, and HTML body for a list of inventory alerts."""
    grouped = {}
    for alert in alerts:
        grouped.setdefault(alert["alert_type"], []).append(alert)

    for bucket in grouped.values():
        bucket.sort(key=lambda a: (a.get("expiry_date") or "", a.get("medicine_name") or "", a.get("batch_number") or ""))

    total = len(alerts)
    if total == 1:
        only = alerts[0]
        label = _SECTION_META.get(only["alert_type"], ("Inventory Alert", "#334155"))[0]
        if only.get("batch_number"):
            subject = f"{APP_NAME} Alert: {label} — {only.get('medicine_name') or 'Medicine'} ({only['batch_number']})"
        else:
            subject = f"{APP_NAME} Alert: {label} — {only.get('medicine_name') or 'Medicine'}"
    else:
        parts = []
        for a_type, short in (
            ("out_of_stock", "Out of Stock"),
            ("expired", "Expired"),
            ("critical_stock", "Critical"),
            ("near_expiry", "Expiring"),
            ("low_stock", "Low Stock"),
        ):
            cnt = len(grouped.get(a_type) or [])
            if cnt:
                parts.append(f"{cnt} {short}")
        summary_tag = ", ".join(parts)
        subject = f"{APP_NAME} Alert: {total} Inventory & Expiry Alerts ({summary_tag})"

    text_lines = [
        f"{APP_NAME} Inventory Alert Summary",
        f"Generated: {_now_iso()}",
    ]
    if user_email:
        text_lines.append(f"Account: {user_email}")
    text_lines.append("")

    html_sections = []

    for alert_type in ALERT_TYPE_ORDER:
        bucket = grouped.get(alert_type)
        if not bucket:
            continue
        heading, accent = _SECTION_META.get(alert_type, (alert_type.replace("_", " ").title(), "#334155"))
        text_lines.append(f"=== {heading} ({len(bucket)}) ===")

        if alert_type in ("expired", "near_expiry"):
            rows_html = []
            for item in bucket:
                med = item.get("medicine_name") or "Medicine"
                batch_no = item.get("batch_number") or "—"
                exp_date = item.get("expiry_date") or "—"
                qty = item.get("quantity")
                qty_txt = str(qty) if qty is not None else "—"
                days_txt = _format_days_label(item)
                text_lines.append(
                    f"- {med} | Batch: {batch_no} | Expiry: {exp_date} | Qty: {qty_txt} | {days_txt}"
                )
                rows_html.append(
                    "<tr>"
                    f"<td style='padding:8px 10px;border-bottom:1px solid #e2e8f0;'>{html.escape(str(med))}</td>"
                    f"<td style='padding:8px 10px;border-bottom:1px solid #e2e8f0;font-family:monospace;'>{html.escape(str(batch_no))}</td>"
                    f"<td style='padding:8px 10px;border-bottom:1px solid #e2e8f0;'>{html.escape(str(exp_date))}</td>"
                    f"<td style='padding:8px 10px;border-bottom:1px solid #e2e8f0;text-align:right;'>{html.escape(qty_txt)}</td>"
                    f"<td style='padding:8px 10px;border-bottom:1px solid #e2e8f0;color:{accent};font-weight:600;'>{html.escape(days_txt)}</td>"
                    "</tr>"
                )
            html_sections.append(
                f"<div style='margin-top:18px;'>"
                f"<h3 style='margin:0 0 8px 0;font-size:15px;color:{accent};'>{html.escape(heading)} ({len(bucket)})</h3>"
                f"<table style='width:100%;border-collapse:collapse;font-size:13px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;'>"
                f"<thead><tr style='background:#eef2f7;text-align:left;'>"
                f"<th style='padding:8px 10px;'>Medicine</th>"
                f"<th style='padding:8px 10px;'>Batch</th>"
                f"<th style='padding:8px 10px;'>Expiry Date</th>"
                f"<th style='padding:8px 10px;text-align:right;'>Qty</th>"
                f"<th style='padding:8px 10px;'>Status</th>"
                f"</tr></thead><tbody>{''.join(rows_html)}</tbody></table></div>"
            )
        else:
            items_html = []
            for item in bucket:
                text_lines.append(f"- {item['message']}")
                items_html.append(
                    f"<li style='margin:4px 0;color:#1e293b;'>{html.escape(item['message'])}</li>"
                )
            html_sections.append(
                f"<div style='margin-top:18px;'>"
                f"<h3 style='margin:0 0 8px 0;font-size:15px;color:{accent};'>{html.escape(heading)} ({len(bucket)})</h3>"
                f"<ul style='margin:0;padding-left:20px;font-size:13px;'>{''.join(items_html)}</ul></div>"
            )
        text_lines.append("")

    footer_note = (
        "Sent automatically by MediStock while the desktop application is running. "
        "Please open MediStock to review and restock or quarantine affected batches."
    )
    text_lines.append(footer_note)
    text_body = "\n".join(text_lines)

    html_body = (
        "<div style='font-family:Segoe UI,Arial,sans-serif;max-width:640px;margin:0 auto;"
        "padding:20px;color:#0f172a;background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;'>"
        f"<h2 style='margin:0 0 4px 0;color:#0f172a;'>{html.escape(APP_NAME)} Inventory Alert</h2>"
        f"<p style='margin:0 0 12px 0;font-size:13px;color:#475569;'>"
        f"{total} new alert condition{'s' if total != 1 else ''} detected"
        + (f" for <strong>{html.escape(user_email)}</strong>" if user_email else "")
        + ".</p>"
        f"{''.join(html_sections)}"
        f"<hr style='margin:22px 0 12px 0;border:none;border-top:1px solid #e2e8f0;'/>"
        f"<p style='margin:0;font-size:11px;color:#64748b;'>{html.escape(footer_note)}</p>"
        "</div>"
    )
    return subject, text_body, html_body


class EmailNotificationService(QObject):
    """Asynchronous, deduplicated email alert dispatcher for authenticated MediStock users."""

    email_dispatched = pyqtSignal(dict)
    _internal_delivery_done = pyqtSignal(dict)
    _internal_inventory_changed = pyqtSignal(str)

    def __init__(
        self,
        alert_service=None,
        provider=None,
        resend_provider=None,
        smtp_factory=None,
        credential_store=None,
        session_manager=None,
        settings_loader=None,
        state_store=None,
        workspace_uid_provider=None,
        check_interval_ms=DEFAULT_EMAIL_CHECK_INTERVAL_MS,
        debounce_ms=DEFAULT_EMAIL_DEBOUNCE_MS,
        parent=None,
    ):
        super().__init__(parent)
        self.alert_service = alert_service or AlertService()
        self._explicit_provider = provider
        self.resend_provider = resend_provider or ResendEmailProvider()
        self.provider = provider or self.resend_provider
        self._smtp_factory = smtp_factory
        self._credential_store = credential_store or default_credential_store
        self._session_manager = session_manager or default_session_manager
        self._settings_loader = settings_loader or load_settings
        self.state_store = state_store or EmailNotificationStateStore()
        self._workspace_uid_provider = workspace_uid_provider or (
            lambda: sanitize_uid(get_active_workspace_uid() or GUEST_UID)
        )

        self._running = False
        self._in_flight_lock = threading.RLock()
        self._in_flight_keys = {}  # {uid: set(condition_keys)}
        self._workers = []

        self._internal_delivery_done.connect(self._on_delivery_done_main)
        self._internal_inventory_changed.connect(self._on_inventory_changed_main)

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(max(50, int(debounce_ms)))
        self._debounce_timer.timeout.connect(self._run_scheduled_check)

        self._periodic_timer = QTimer(self)
        self._periodic_timer.setInterval(max(5000, int(check_interval_ms)))
        self._periodic_timer.timeout.connect(self._run_scheduled_check)

        self._inventory_cb = self._handle_inventory_changed

    def start(self, initial_delay_ms=DEFAULT_EMAIL_INITIAL_DELAY_MS):
        """Start automatic background email alert monitoring for authenticated users."""
        if self._running:
            return
        self._running = True
        register_inventory_change_listener(self._inventory_cb)
        self._periodic_timer.start()
        if initial_delay_ms is not None and initial_delay_ms >= 0:
            QTimer.singleShot(int(initial_delay_ms), self._run_scheduled_check)

    def stop(self):
        """Stop timers and detach listeners cleanly on app shutdown."""
        self._running = False
        unregister_inventory_change_listener(self._inventory_cb)
        self._periodic_timer.stop()
        self._debounce_timer.stop()

    def schedule_check(self, delay_ms=None):
        """Schedule a debounced non-blocking email alert check on the Qt event loop."""
        if delay_ms is not None:
            self._debounce_timer.start(max(0, int(delay_ms)))
        else:
            self._debounce_timer.start()

    def wait_for_pending(self, timeout=5.0):
        """Wait for any in-flight worker threads (primarily for deterministic tests)."""
        with self._in_flight_lock:
            threads = list(self._workers)
        for thread in threads:
            thread.join(timeout=timeout)

    def _handle_inventory_changed(self, account_uid, _medicine_id):
        if not self._running:
            return
        self._internal_inventory_changed.emit(str(account_uid or GUEST_UID))

    def _on_inventory_changed_main(self, account_uid):
        if not self._running:
            return
        uid = self.active_workspace_uid()
        if not uid or uid == GUEST_UID or sanitize_uid(account_uid) != uid:
            return
        self.schedule_check()

    def _run_scheduled_check(self):
        if not self._running:
            return
        try:
            self.check_and_notify(async_send=True)
        except Exception:
            # Email failures must never disrupt the UI or inventory operations.
            pass

    def active_workspace_uid(self):
        return sanitize_uid(self._workspace_uid_provider() or GUEST_UID)

    def get_authenticated_recipient(self, workspace_uid=None):
        """Return the authenticated user's email from Firebase session, or None for Guest."""
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if not uid or uid == GUEST_UID:
            return None
        session = self._session_manager.get_session()
        if session is None:
            return None
        if sanitize_uid(getattr(session, "uid", None)) != uid:
            return None
        email = str(getattr(session, "email", "") or "").strip()
        if not _is_valid_email(email):
            return None
        return email

    def get_resend_status(self):
        """Return non-secret Resend configuration status (never exposes API key)."""
        cfg = get_resend_config()
        from_email = str(cfg.get("from_email") or "").strip()
        configured = bool(str(cfg.get("api_key") or "").strip() and from_email)
        return {
            "provider": PROVIDER_RESEND,
            "label": PROVIDER_LABELS[PROVIDER_RESEND],
            "from_email": from_email,
            "configured": configured,
        }

    def get_email_config(self, workspace_uid=None):
        """Return per-user non-secret email settings plus password-present indicator."""
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if not uid or uid == GUEST_UID:
            return {
                "email_provider": PROVIDER_RESEND,
                "smtp_host": DEFAULT_GMAIL_SMTP_HOST,
                "smtp_port": DEFAULT_GMAIL_SMTP_PORT,
                "smtp_user": "",
                "has_smtp_password": False,
                "is_guest": True,
            }
        cfg = self.state_store.load_config(uid)
        cfg["has_smtp_password"] = bool(self._credential_store.has_smtp_password(uid))
        cfg["is_guest"] = False
        return cfg

    def get_selected_provider(self, workspace_uid=None):
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if not uid or uid == GUEST_UID:
            return PROVIDER_RESEND
        return normalize_provider_name(self.state_store.load_config(uid).get("email_provider"))

    def save_email_config(
        self,
        workspace_uid=None,
        email_provider=None,
        smtp_host=None,
        smtp_port=None,
        smtp_user=None,
        smtp_app_password=None,
    ):
        """Persist per-user provider selection and Gmail SMTP credentials securely."""
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if not uid or uid == GUEST_UID:
            raise ValueError("Sign in to an authenticated account to configure email notifications.")
        existing = self.state_store.load_config(uid)
        selected = normalize_provider_name(
            email_provider if email_provider is not None else existing.get("email_provider")
        )
        host = (
            str(smtp_host).strip() if smtp_host is not None else existing.get("smtp_host")
        ) or DEFAULT_GMAIL_SMTP_HOST
        port = smtp_port if smtp_port is not None else existing.get("smtp_port", DEFAULT_GMAIL_SMTP_PORT)
        user = str(smtp_user).strip() if smtp_user is not None else existing.get("smtp_user", "")

        saved = self.state_store.save_config(
            uid,
            {
                "email_provider": selected,
                "smtp_host": host,
                "smtp_port": port,
                "smtp_user": user,
            },
        )
        if smtp_app_password is not None and str(smtp_app_password).strip():
            self._credential_store.save_smtp_password(uid, user or uid, smtp_app_password)
        saved["has_smtp_password"] = bool(self._credential_store.has_smtp_password(uid))
        saved["is_guest"] = False
        return saved

    def clear_smtp_password(self, workspace_uid=None):
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if uid and uid != GUEST_UID:
            self._credential_store.delete_smtp_password(uid)

    def resolve_provider(self, workspace_uid=None, provider_name=None, smtp_override=None):
        """Resolve (provider_key, provider_instance, from_email) for a workspace."""
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if self._explicit_provider is not None and provider_name is None and smtp_override is None:
            from_email = (
                self._explicit_provider.get_from_email()
                if hasattr(self._explicit_provider, "get_from_email")
                else ""
            )
            return "custom", self._explicit_provider, from_email

        selected = (
            normalize_provider_name(provider_name)
            if provider_name is not None
            else self.get_selected_provider(uid)
        )
        if selected == PROVIDER_GMAIL_SMTP:
            cfg = self.state_store.load_config(uid) if (uid and uid != GUEST_UID) else {}
            override = smtp_override or {}
            host = str(override.get("smtp_host") or cfg.get("smtp_host") or DEFAULT_GMAIL_SMTP_HOST).strip()
            port = override.get("smtp_port") or cfg.get("smtp_port") or DEFAULT_GMAIL_SMTP_PORT
            username = str(override.get("smtp_user") or cfg.get("smtp_user") or "").strip()
            override_pw = str(override.get("smtp_password") or "").replace(" ", "").strip()

            def _get_pw(target_uid=uid, inline_pw=override_pw):
                if inline_pw:
                    return inline_pw
                return self._credential_store.load_smtp_password(target_uid)

            gmail = GmailSMTPEmailProvider(
                host=host,
                port=port,
                username=username,
                password_provider=_get_pw,
                smtp_factory=self._smtp_factory,
            )
            return PROVIDER_GMAIL_SMTP, gmail, username

        from_email = (
            self.resend_provider.get_from_email()
            if hasattr(self.resend_provider, "get_from_email")
            else ""
        )
        return PROVIDER_RESEND, self.resend_provider, from_email

    def is_enabled(self, settings=None):
        cfg = settings if settings is not None else self._settings_loader()
        if not bool(cfg.get("notifications_enabled", True)):
            return False
        return bool(cfg.get("email_notifications_enabled", True))

    def _get_expiry_warning_days(self, settings):
        try:
            days = int(settings.get("expiry_warning_days", EXPIRY_WARNING_DAYS))
            return days if days >= 0 else EXPIRY_WARNING_DAYS
        except (TypeError, ValueError):
            return EXPIRY_WARNING_DAYS

    @staticmethod
    def _batch_fingerprint(condition_keys):
        joined = "|".join(sorted(condition_keys))
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]

    def _collect_current_alerts(self, expiry_days):
        raw_alerts = self.alert_service.evaluate_alerts(near_expiry_days=expiry_days)
        current_by_key = {}
        for data in raw_alerts.values():
            key = build_condition_key(
                data["alert_type"],
                data["medicine_id"],
                data.get("batch_id"),
            )
            current_by_key[key] = {
                "condition_key": key,
                "alert_type": data["alert_type"],
                "medicine_id": data["medicine_id"],
                "batch_id": data.get("batch_id"),
                "medicine_name": data.get("medicine_name"),
                "batch_number": data.get("batch_number"),
                "expiry_date": data.get("expiry_date"),
                "quantity": data.get("quantity"),
                "days_remaining": data.get("days_remaining"),
                "message": data["message"],
            }
        return current_by_key

    def _execute_delivery(
        self,
        uid,
        state_path,
        recipient,
        from_email,
        subject,
        text_body,
        html_body,
        new_alerts,
        batch_hash,
        idempotency_key,
        provider_key=PROVIDER_RESEND,
        provider_instance=None,
        is_test=False,
    ):
        """Perform the network call and atomically persist outcome (safe on worker thread)."""
        now = _now_iso()
        condition_keys = [a["condition_key"] for a in new_alerts]
        status = "sent"
        error_msg = ""
        message_id = ""
        active_provider = provider_instance or self.provider

        try:
            response = active_provider.send(
                from_email=from_email,
                to_email=recipient,
                subject=subject,
                html_body=html_body,
                text_body=text_body,
                idempotency_key=idempotency_key,
            )
            message_id = str((response or {}).get("id") or "")
        except Exception as err:
            status = "failed"
            error_msg = sanitize_error_message(err)
        finally:
            if condition_keys:
                with self._in_flight_lock:
                    bucket = self._in_flight_keys.get(uid)
                    if bucket is not None:
                        bucket.difference_update(condition_keys)
                        if not bucket:
                            self._in_flight_keys.pop(uid, None)

        state = self.state_store.load_from_path(state_path, uid)
        active = dict(state.get("active_conditions") or {})
        pending = dict(state.get("pending_idempotency") or {})
        history = list(state.get("history") or [])

        if not is_test:
            if status == "sent":
                for alert in new_alerts:
                    active[alert["condition_key"]] = {
                        **alert,
                        "provider": provider_key,
                        "idempotency_key": idempotency_key,
                        "first_seen_at": now,
                        "last_emailed_at": now,
                    }
                if batch_hash:
                    pending.pop(batch_hash, None)
            elif batch_hash:
                # Retain the same idempotency key so retries cannot duplicate if accepted.
                pending[batch_hash] = idempotency_key

        history.append({
            "id": str(uuid4()),
            "recipient": recipient,
            "subject": subject,
            "provider": provider_key,
            "is_test": bool(is_test),
            "alert_count": 0 if is_test else len(new_alerts),
            "condition_keys": condition_keys,
            "idempotency_key": idempotency_key,
            "message_id": message_id,
            "status": status,
            "error": error_msg,
            "workspace_uid": uid,
            "created_at": now,
        })

        state["workspace_uid"] = uid
        state["active_conditions"] = active
        state["pending_idempotency"] = pending
        state["history"] = history[-MAX_EMAIL_HISTORY:]
        self.state_store.save_to_path(state_path, state, uid)

        result = {
            "enabled": True,
            "skipped": False,
            "queued_async": False,
            "is_test": bool(is_test),
            "provider": provider_key,
            "workspace_uid": uid,
            "recipient": recipient,
            "subject": subject,
            "status": status,
            "message_id": message_id,
            "error": error_msg,
            "alert_count": 0 if is_test else len(new_alerts),
            "condition_keys": condition_keys,
        }
        self._internal_delivery_done.emit(result)
        return result

    def _on_delivery_done_main(self, result):
        """Record sanitized summary into SQLite notification_logs (main thread only)."""
        uid = result.get("workspace_uid")
        if uid and uid != GUEST_UID and sanitize_uid(get_active_workspace_uid()) == sanitize_uid(uid):
            try:
                provider_label = PROVIDER_LABELS.get(result.get("provider"), str(result.get("provider") or "email"))
                if result["status"] == "sent":
                    if result.get("provider") == PROVIDER_RESEND and result.get("message_id"):
                        details = f"Resend ID: {result['message_id']}"
                    else:
                        details = f"Sent via {provider_label}"
                else:
                    details = result.get("error") or result["status"]
                body_summary = (
                    f"Test email via {provider_label}"
                    if result.get("is_test")
                    else f"{result['alert_count']} inventory/expiry alert(s) via {provider_label}"
                )
                execute_query(
                    """
                    INSERT INTO notification_logs (channel, recipient, subject, message, status, details)
                    VALUES ('email', ?, ?, ?, ?, ?)
                    """,
                    (
                        result["recipient"],
                        result["subject"],
                        body_summary,
                        result["status"],
                        sanitize_error_message(details),
                    ),
                )
            except Exception:
                pass
        self.email_dispatched.emit(dict(result))

    def send_test_email(
        self,
        workspace_uid=None,
        provider_name=None,
        async_send=True,
        smtp_override=None,
    ):
        """Send a standalone test email to the authenticated user without triggering alerts."""
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if not uid or uid == GUEST_UID:
            return {
                "enabled": False,
                "skipped": True,
                "is_test": True,
                "reason": "guest_mode",
                "status": "skipped",
                "error": "Sign in to an authenticated account to send a test email.",
                "workspace_uid": GUEST_UID,
            }

        recipient = self.get_authenticated_recipient(uid)
        if not recipient:
            return {
                "enabled": True,
                "skipped": True,
                "is_test": True,
                "reason": "not_authenticated",
                "status": "skipped",
                "error": "No valid authenticated Firebase user email found for this workspace.",
                "workspace_uid": uid,
            }

        provider_key, provider_instance, from_email = self.resolve_provider(
            workspace_uid=uid,
            provider_name=provider_name,
            smtp_override=smtp_override,
        )
        subject, text_body, html_body = build_test_email(provider_key, user_email=recipient)
        idempotency_key = f"medistock-test-{uid[:16]}-{uuid4().hex[:10]}"
        state_path = self.state_store.path_for(uid)

        if not async_send:
            return self._execute_delivery(
                uid,
                state_path,
                recipient,
                from_email,
                subject,
                text_body,
                html_body,
                [],
                "",
                idempotency_key,
                provider_key=provider_key,
                provider_instance=provider_instance,
                is_test=True,
            )

        def _worker():
            try:
                self._execute_delivery(
                    uid,
                    state_path,
                    recipient,
                    from_email,
                    subject,
                    text_body,
                    html_body,
                    [],
                    "",
                    idempotency_key,
                    provider_key=provider_key,
                    provider_instance=provider_instance,
                    is_test=True,
                )
            finally:
                with self._in_flight_lock:
                    self._workers = [t for t in self._workers if t.is_alive()]

        thread = threading.Thread(
            target=_worker,
            name="medistock-test-email-worker",
            daemon=True,
        )
        with self._in_flight_lock:
            self._workers.append(thread)
        thread.start()
        return {
            "enabled": True,
            "skipped": False,
            "queued_async": True,
            "is_test": True,
            "provider": provider_key,
            "workspace_uid": uid,
            "recipient": recipient,
            "subject": subject,
            "status": "sending",
        }

    def check_and_notify(
        self,
        near_expiry_days=None,
        workspace_uid=None,
        settings=None,
        async_send=True,
    ):
        """Evaluate active inventory alerts and email authenticated users for new conditions.

        Guest Mode users are ALWAYS skipped and never receive emails.
        """
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if not uid or uid == GUEST_UID:
            return {
                "enabled": False,
                "skipped": True,
                "reason": "guest_mode",
                "workspace_uid": GUEST_UID,
                "alert_count": 0,
                "suppressed": 0,
                "resolved": 0,
            }

        cfg = settings if settings is not None else self._settings_loader()
        if not self.is_enabled(cfg):
            return {
                "enabled": False,
                "skipped": True,
                "reason": "disabled",
                "workspace_uid": uid,
                "alert_count": 0,
                "suppressed": 0,
                "resolved": 0,
            }

        recipient = self.get_authenticated_recipient(uid)
        if not recipient:
            return {
                "enabled": True,
                "skipped": True,
                "reason": "not_authenticated",
                "workspace_uid": uid,
                "alert_count": 0,
                "suppressed": 0,
                "resolved": 0,
            }

        days = (
            int(near_expiry_days)
            if near_expiry_days is not None
            else self._get_expiry_warning_days(cfg)
        )
        current_by_key = self._collect_current_alerts(days)

        state_path = self.state_store.path_for(uid)
        state = self.state_store.load_from_path(state_path, uid)
        active = dict(state.get("active_conditions") or {})
        pending = dict(state.get("pending_idempotency") or {})

        resolved_keys = [k for k in active if k not in current_by_key]
        for key in resolved_keys:
            active.pop(key, None)

        if resolved_keys:
            state["active_conditions"] = active
            self.state_store.save_to_path(state_path, state, uid)

        with self._in_flight_lock:
            in_flight = set(self._in_flight_keys.get(uid) or set())
            new_alerts = [
                alert for key, alert in current_by_key.items()
                if key not in active and key not in in_flight
            ]
            suppressed = len(current_by_key) - len(new_alerts)
            if not new_alerts:
                return {
                    "enabled": True,
                    "skipped": False,
                    "reason": "no_new_alerts",
                    "workspace_uid": uid,
                    "recipient": recipient,
                    "alert_count": 0,
                    "suppressed": suppressed,
                    "resolved": len(resolved_keys),
                }
            new_keys = [a["condition_key"] for a in new_alerts]
            self._in_flight_keys.setdefault(uid, set()).update(new_keys)

        batch_hash = self._batch_fingerprint(new_keys)
        idempotency_key = pending.get(batch_hash) or f"medistock-{uid[:16]}-{batch_hash}-{uuid4().hex[:8]}"
        subject, text_body, html_body = build_alert_email(new_alerts, user_email=recipient)
        provider_key, provider_instance, from_email = self.resolve_provider(workspace_uid=uid)

        if not async_send:
            result = self._execute_delivery(
                uid,
                state_path,
                recipient,
                from_email,
                subject,
                text_body,
                html_body,
                new_alerts,
                batch_hash,
                idempotency_key,
                provider_key=provider_key,
                provider_instance=provider_instance,
            )
            result["suppressed"] = suppressed
            result["resolved"] = len(resolved_keys)
            return result

        def _worker():
            try:
                self._execute_delivery(
                    uid,
                    state_path,
                    recipient,
                    from_email,
                    subject,
                    text_body,
                    html_body,
                    new_alerts,
                    batch_hash,
                    idempotency_key,
                    provider_key=provider_key,
                    provider_instance=provider_instance,
                )
            finally:
                with self._in_flight_lock:
                    self._workers = [t for t in self._workers if t.is_alive()]

        thread = threading.Thread(
            target=_worker,
            name="medistock-email-worker",
            daemon=True,
        )
        with self._in_flight_lock:
            self._workers.append(thread)
        thread.start()
        return {
            "enabled": True,
            "skipped": False,
            "queued_async": True,
            "provider": provider_key,
            "workspace_uid": uid,
            "recipient": recipient,
            "subject": subject,
            "alert_count": len(new_alerts),
            "suppressed": suppressed,
            "resolved": len(resolved_keys),
            "idempotency_key": idempotency_key,
        }

    def get_history(self, workspace_uid=None, limit=50):
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if not uid or uid == GUEST_UID:
            return []
        return self.state_store.get_history(uid, limit=limit)

    def get_active_conditions(self, workspace_uid=None):
        uid = sanitize_uid(workspace_uid or self.active_workspace_uid())
        if not uid or uid == GUEST_UID:
            return {}
        return self.state_store.get_active_conditions(uid)
