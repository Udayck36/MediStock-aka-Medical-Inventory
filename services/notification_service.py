import smtplib
import ssl
from email.message import EmailMessage

import requests

from config.settings import load_settings
from database.sqlite_manager import execute_query, fetch_all
from services.alert_service import AlertService


def send_smtp_email(
    host,
    port,
    username,
    password,
    from_email,
    to_email,
    subject,
    text_body,
    html_body=None,
    timeout=15,
    smtp_factory=None,
):
    """Send a plain-text (and optional HTML) email over SMTP with STARTTLS."""
    factory = smtp_factory or smtplib.SMTP
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_email or username or "alerts@medistock.local"
    msg["To"] = to_email.strip()
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    with factory(host, int(port), timeout=timeout) as client:
        if hasattr(client, "starttls"):
            try:
                client.starttls(context=ssl.create_default_context())
            except TypeError:
                client.starttls()
        if username and password:
            client.login(username, password)
        client.send_message(msg)


class NotificationService:
    """Automated Email and SMS inventory alert dispatcher with SQLite audit logs."""

    def __init__(self, alert_service=None, http_client=None):
        self.alert_service = alert_service or AlertService()
        self._http = http_client or requests

    def get_logs(self, limit=30):
        return [
            dict(row)
            for row in fetch_all(
                "SELECT * FROM notification_logs ORDER BY notification_id DESC LIMIT ?",
                (int(limit),),
            )
        ]

    @staticmethod
    def _record_log(channel, recipient, subject, message, status, details=""):
        execute_query(
            """
            INSERT INTO notification_logs (channel, recipient, subject, message, status, details)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (channel, recipient, subject, message, status, str(details)),
        )

    def build_alert_digest(self, near_expiry_days=None):
        settings = load_settings()
        days = int(
            near_expiry_days
            if near_expiry_days is not None
            else settings.get("expiry_warning_days", 30)
        )
        alerts = self.alert_service._build_alerts(near_expiry_days=days)
        if not alerts:
            return None
        lines = [f"- [{item['alert_type'].upper()}] {item['message']}" for item in alerts.values()]
        return {
            "count": len(lines),
            "subject": f"MediStock Alert Digest ({len(lines)} active items)",
            "body": "MediStock Inventory Alert Summary:\n\n" + "\n".join(lines),
        }

    def send_email(self, recipient, subject, body, settings=None, smtp_factory=None):
        if not isinstance(recipient, str) or not recipient.strip():
            raise ValueError("Recipient email address is required.")
        cfg = settings or load_settings()
        host = (cfg.get("smtp_host") or "").strip()
        port = int(cfg.get("smtp_port") or 587)
        user = (cfg.get("smtp_user") or "").strip()
        password = cfg.get("smtp_password") or ""

        if not host:
            self._record_log(
                "email",
                recipient.strip(),
                subject,
                body,
                "queued_local",
                "SMTP host not configured — logged locally for review",
            )
            return "queued_local"

        try:
            send_smtp_email(
                host=host,
                port=port,
                username=user,
                password=password,
                from_email=user or "alerts@medistock.local",
                to_email=recipient.strip(),
                subject=subject,
                text_body=body,
                timeout=10,
                smtp_factory=smtp_factory,
            )
            self._record_log("email", recipient.strip(), subject, body, "sent", f"Sent via {host}:{port}")
            return "sent"
        except Exception as error:
            safe_error = str(error)
            if password:
                safe_error = safe_error.replace(password, "<redacted>")
            self._record_log("email", recipient.strip(), subject, body, "failed", safe_error)
            raise RuntimeError(f"Email delivery failed: {safe_error}") from error

    def send_sms(self, recipient, message, settings=None):
        if not isinstance(recipient, str) or not recipient.strip():
            raise ValueError("Recipient phone number is required.")
        cfg = settings or load_settings()
        webhook = (cfg.get("sms_webhook_url") or "").strip()

        if not webhook:
            self._record_log(
                "sms",
                recipient.strip(),
                None,
                message,
                "queued_local",
                "SMS webhook URL not configured — logged locally for review",
            )
            return "queued_local"

        try:
            resp = self._http.post(
                webhook,
                json={"to": recipient.strip(), "message": message},
                timeout=(5, 10),
            )
            if getattr(resp, "status_code", 200) >= 400:
                raise RuntimeError(f"SMS gateway returned HTTP {resp.status_code}")
            self._record_log("sms", recipient.strip(), None, message, "sent", "Delivered via SMS webhook")
            return "sent"
        except Exception as error:
            self._record_log("sms", recipient.strip(), None, message, "failed", str(error))
            raise RuntimeError(f"SMS delivery failed: {error}") from error

    def dispatch_inventory_alerts(self, settings=None, smtp_factory=None):
        cfg = settings or load_settings()
        digest = self.build_alert_digest(cfg.get("expiry_warning_days", 30))
        if digest is None:
            return {"dispatched": 0, "results": [], "message": "No active inventory alerts to notify."}

        results = []
        email_to = (cfg.get("alert_email_to") or "").strip()
        sms_to = (cfg.get("sms_to") or "").strip()
        if email_to:
            status = self.send_email(
                email_to,
                digest["subject"],
                digest["body"],
                settings=cfg,
                smtp_factory=smtp_factory,
            )
            results.append(("email", status))
        if sms_to:
            status = self.send_sms(sms_to, digest["body"][:300], settings=cfg)
            results.append(("sms", status))

        if not results:
            self._record_log(
                "email",
                "unconfigured",
                digest["subject"],
                digest["body"],
                "queued_local",
                "Configure Alert Email or SMS Recipient in Settings to send externally",
            )
            results.append(("local", "queued_local"))

        return {
            "dispatched": len(results),
            "alert_count": digest["count"],
            "results": results,
        }
