
# ==========================================
# MediStock - Application Mode Manager
# ==========================================

from config.constants import SQLITE_DB_NAME
from firebase.firebase_config import is_firebase_configured


# Supported application modes
OFFLINE_MODE = "offline"
ONLINE_MODE = "online"

# SQLite is the default mode.
_current_mode = OFFLINE_MODE


def get_current_mode():
    """Return the currently selected application mode."""
    return _current_mode


def set_current_mode(mode):
    """Change the application mode."""

    global _current_mode

    if not isinstance(mode, str):
        raise ValueError("Mode must be a string.")

    mode = mode.strip().lower()

    if mode not in {OFFLINE_MODE, ONLINE_MODE}:
        raise ValueError(
            "Invalid mode. Choose 'offline' or 'online'."
        )

    if mode == ONLINE_MODE and not is_firebase_configured():
        raise RuntimeError(
            "Cannot enable online mode. "
            "Firebase configuration is missing."
        )

    _current_mode = mode
    return _current_mode


def is_offline_mode():
    """Check whether offline mode is active."""
    return _current_mode == OFFLINE_MODE


def is_online_mode():
    """Check whether online mode is active."""
    return _current_mode == ONLINE_MODE


def get_active_data_source():
    """Return the configured data source for the current mode."""

    if is_offline_mode():
        return {
            "mode": OFFLINE_MODE,
            "type": "sqlite",
            "database": SQLITE_DB_NAME
        }

    return {
        "mode": ONLINE_MODE,
        "type": "firestore",
        "database": "(default)"
    }
