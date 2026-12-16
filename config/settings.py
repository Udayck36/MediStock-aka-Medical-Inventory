
# ==========================================
# MediStock - Application Settings
# ==========================================

import json
from pathlib import Path

from config.constants import (
    APP_NAME,
    DEFAULT_THEME,
    MODE_OFFLINE
)


# Project root directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Application data directory
DATA_DIR = BASE_DIR / "data"

# User settings file
SETTINGS_FILE = DATA_DIR / "settings.json"


def get_default_settings():
    """Return default application settings."""

    return {
        "app_name": APP_NAME,
        "mode": MODE_OFFLINE,
        "theme": DEFAULT_THEME,
        "accent_color": "sage",
        "ui_density": "comfortable",
        "currency": "INR",
        "notifications_enabled": True,
        "low_stock_limit": 10,
        "expiry_warning_days": 30
    }


def load_settings():
    """Load saved settings or return defaults."""

    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
                saved_settings = json.load(file)

            settings = get_default_settings()
            settings.update(saved_settings)

            return settings

    except (json.JSONDecodeError, OSError):
        pass

    return get_default_settings()


def get_currency_prefix(currency=None):
    """Return the display prefix for the selected currency."""

    if currency is None:
        currency = load_settings().get("currency", "INR")

    return {
        "INR": "₹ ",
        "USD": "$ ",
        "EUR": "€ ",
        "GBP": "£ ",
    }.get(currency, f"{currency} ")


def format_currency(amount, currency=None):
    """Format a monetary amount using the selected currency."""

    return f"{get_currency_prefix(currency)}{float(amount):,.2f}"


def save_settings(settings):
    """Save application settings locally."""

    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)

        with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
            json.dump(settings, file, indent=4)

        return True

    except OSError:
        return False
