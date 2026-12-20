<<<<<<< Updated upstream

# ==========================================
# MediStock - Application Settings
# ==========================================

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from config.constants import (
    APP_NAME,
    DEFAULT_THEME,
    MODE_OFFLINE,
    SYNC_MODE_AUTO,
)


def is_frozen():
    """Return True when running from a PyInstaller-bundled executable."""
    return bool(getattr(sys, "frozen", False))


def get_resource_dir():
    """Return the root directory containing bundled read-only assets."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def get_executable_dir():
    """Return the directory containing MediStock.exe (or project root in dev)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_app_data_dir():
    """Return persistent writable user data directory.

    Frozen builds store user data in %LOCALAPPDATA%\\MediStock\\ so databases,
    preferences, backups, logs, and notification state persist across upgrades
    and never write inside the PyInstaller bundle.
    Development runs keep using <project_root>\\data\\.
    """
    if is_frozen():
        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        if local_appdata:
            return Path(local_appdata) / APP_NAME
        return Path.home() / "AppData" / "Local" / APP_NAME
    return BASE_DIR / "data"


# Project root directory (or bundled resource root when frozen)
BASE_DIR = get_resource_dir()

# Persistent writable user data directory
DATA_DIR = get_app_data_dir()

# Persistent diagnostic logs directory
LOGS_DIR = DATA_DIR / "logs"

# User settings file
SETTINGS_FILE = DATA_DIR / "settings.json"


def _load_external_env():
    """Load optional external .env files without ever reading inside the bundle."""
    if is_frozen():
        for candidate in (DATA_DIR / ".env", get_executable_dir() / ".env"):
            if candidate.exists():
                load_dotenv(candidate, override=False)
    else:
        load_dotenv(BASE_DIR / ".env", override=False)


_load_external_env()


def get_google_oauth_credentials():
    """Return Google OAuth credentials from environment or external .env."""
    _load_external_env()
    return {
        "client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
    }


def get_resend_config():
    """Return Resend email configuration from environment or external .env."""
    _load_external_env()
    return {
        "api_key": os.getenv("RESEND_API_KEY", "").strip(),
        "from_email": os.getenv("RESEND_FROM_EMAIL", "").strip(),
    }


def get_default_settings():
    """Return default application settings."""

    return {
        "app_name": APP_NAME,
        "mode": MODE_OFFLINE,
        "sync_mode": SYNC_MODE_AUTO,
        "theme": DEFAULT_THEME,
        "accent_color": "sage",
        "ui_density": "comfortable",
        "currency": "INR",
        "notifications_enabled": True,
        "desktop_notifications_enabled": True,
        "email_notifications_enabled": True,
        "low_stock_limit": 10,
        "expiry_warning_days": 30,
        "movement_fast_threshold": 2.0,
        "movement_moderate_threshold": 0.5,
        "movement_replenish_days": 14,
        "branch_code": "MAIN-01",
        "branch_name": "Main Pharmacy",
        "branch_location": "Primary Store",
        "auto_notify_enabled": False,
        "email_provider": "resend",
        "alert_email_to": "",
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "smtp_user": "",
        "sms_webhook_url": "",
        "sms_to": "",
        "mobile_api_port": 8765,
        "mobile_remote_access": False,
    }


def load_settings():
    """Load saved settings or return defaults."""

    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
                saved_settings = json.load(file)

            settings = get_default_settings()
            if isinstance(saved_settings, dict):
                saved_settings.pop("mobile_api_token", None)
                saved_settings.pop("smtp_password", None)
                settings.update(saved_settings)

            return settings

    except (json.JSONDecodeError, OSError):
        pass

    return get_default_settings()


def save_settings(settings):
    """Save application settings locally without persisting secrets."""

    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        sanitized = dict(settings)
        sanitized.pop("mobile_api_token", None)
        sanitized.pop("smtp_password", None)

        with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
            json.dump(sanitized, file, indent=4)

        return True

    except OSError:
        return False
=======

# ==========================================
# MediStock - Application Settings
# ==========================================

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from config.constants import (
    APP_NAME,
    DEFAULT_THEME,
    MODE_OFFLINE,
    SYNC_MODE_AUTO,
)


def is_frozen():
    """Return True when running from a PyInstaller-bundled executable."""
    return bool(getattr(sys, "frozen", False))


def get_resource_dir():
    """Return the root directory containing bundled read-only assets."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def get_executable_dir():
    """Return the directory containing MediStock.exe (or project root in dev)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_app_data_dir():
    """Return persistent writable user data directory.

    Frozen builds store user data in %LOCALAPPDATA%\\MediStock\\ so databases,
    preferences, backups, logs, and notification state persist across upgrades
    and never write inside the PyInstaller bundle.
    Development runs keep using <project_root>\\data\\.
    """
    if is_frozen():
        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        if local_appdata:
            return Path(local_appdata) / APP_NAME
        return Path.home() / "AppData" / "Local" / APP_NAME
    return BASE_DIR / "data"


# Project root directory (or bundled resource root when frozen)
BASE_DIR = get_resource_dir()

# Persistent writable user data directory
DATA_DIR = get_app_data_dir()

# Persistent diagnostic logs directory
LOGS_DIR = DATA_DIR / "logs"

# User settings file
SETTINGS_FILE = DATA_DIR / "settings.json"


def _load_external_env():
    """Load optional external .env files without ever reading inside the bundle."""
    if is_frozen():
        for candidate in (DATA_DIR / ".env", get_executable_dir() / ".env"):
            if candidate.exists():
                load_dotenv(candidate, override=False)
    else:
        load_dotenv(BASE_DIR / ".env", override=False)


_load_external_env()


def get_google_oauth_credentials():
    """Return Google OAuth credentials from environment or external .env."""
    _load_external_env()
    return {
        "client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
    }


def get_resend_config():
    """Return Resend email configuration from environment or external .env."""
    _load_external_env()
    return {
        "api_key": os.getenv("RESEND_API_KEY", "").strip(),
        "from_email": os.getenv("RESEND_FROM_EMAIL", "").strip(),
    }


def get_default_settings():
    """Return default application settings."""

    return {
        "app_name": APP_NAME,
        "mode": MODE_OFFLINE,
        "sync_mode": SYNC_MODE_AUTO,
        "theme": DEFAULT_THEME,
        "accent_color": "sage",
        "ui_density": "comfortable",
        "currency": "INR",
        "notifications_enabled": True,
        "desktop_notifications_enabled": True,
        "email_notifications_enabled": True,
        "low_stock_limit": 10,
        "expiry_warning_days": 30,
        "movement_fast_threshold": 2.0,
        "movement_moderate_threshold": 0.5,
        "movement_replenish_days": 14,
        "branch_code": "MAIN-01",
        "branch_name": "Main Pharmacy",
        "branch_location": "Primary Store",
        "auto_notify_enabled": False,
        "email_provider": "resend",
        "alert_email_to": "",
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "smtp_user": "",
        "sms_webhook_url": "",
        "sms_to": "",
        "mobile_api_port": 8765,
        "mobile_remote_access": False,
    }


def load_settings():
    """Load saved settings or return defaults."""

    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
                saved_settings = json.load(file)

            settings = get_default_settings()
            if isinstance(saved_settings, dict):
                saved_settings.pop("mobile_api_token", None)
                saved_settings.pop("smtp_password", None)
                settings.update(saved_settings)

            return settings

    except (json.JSONDecodeError, OSError):
        pass

    return get_default_settings()


def save_settings(settings):
    """Save application settings locally without persisting secrets."""

    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        sanitized = dict(settings)
        sanitized.pop("mobile_api_token", None)
        sanitized.pop("smtp_password", None)

        with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
            json.dump(sanitized, file, indent=4)

        return True

    except OSError:
        return False
>>>>>>> Stashed changes
