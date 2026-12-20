<<<<<<< Updated upstream

# ==========================================
# MediStock - Application Constants
# ==========================================

import sys
from pathlib import Path

# Application Information
APP_NAME = "MediStock"
APP_VERSION = "1.1.0"
APP_ORGANIZATION = "MediStock Team"
_RESOURCE_ROOT = (
    Path(sys._MEIPASS)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
    else Path(__file__).resolve().parent.parent
)
APP_ICON_PATH = _RESOURCE_ROOT / "assets" / "medistock_logo.png"

# Application Window
WINDOW_WIDTH = 1200
WINDOW_HEIGHT = 750
MIN_WINDOW_WIDTH = 900
MIN_WINDOW_HEIGHT = 600

# Application Modes & Accounts
MODE_OFFLINE = "offline"
MODE_ONLINE = "online"
SYNC_MODE_AUTO = "auto"
SYNC_MODE_MANUAL = "manual"
GUEST_UID = "guest"
MAX_AUTHENTICATED_ACCOUNTS = 5
SCHEMA_VERSION = 2

# Database Configuration
SQLITE_DB_NAME = "medistock.db"

# Inventory Configuration
DEFAULT_LOW_STOCK_LIMIT = 10
DEFAULT_CRITICAL_STOCK_LIMIT = 5
EXPIRY_WARNING_DAYS = 30

# Medicine Status
STATUS_AVAILABLE = "Available"
STATUS_LOW_STOCK = "Low Stock"
STATUS_CRITICAL = "Critical Stock"
STATUS_OUT_OF_STOCK = "Out of Stock"
STATUS_EXPIRED = "Expired"

# Sales Configuration
DEFAULT_CURRENCY = "INR"
CURRENCY_SYMBOL = "₹"

# Application Theme
THEME_DARK = "dark"
THEME_LIGHT = "light"
DEFAULT_THEME = THEME_DARK

# Notification Configuration
NOTIFICATION_DURATION = 3000
=======

# ==========================================
# MediStock - Application Constants
# ==========================================

import sys
from pathlib import Path

# Application Information
APP_NAME = "MediStock"
APP_VERSION = "1.1.0"
APP_ORGANIZATION = "MediStock Team"
_RESOURCE_ROOT = (
    Path(sys._MEIPASS)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
    else Path(__file__).resolve().parent.parent
)
APP_ICON_PATH = _RESOURCE_ROOT / "assets" / "medistock_logo.png"

# Application Window
WINDOW_WIDTH = 1200
WINDOW_HEIGHT = 750
MIN_WINDOW_WIDTH = 900
MIN_WINDOW_HEIGHT = 600

# Application Modes & Accounts
MODE_OFFLINE = "offline"
MODE_ONLINE = "online"
SYNC_MODE_AUTO = "auto"
SYNC_MODE_MANUAL = "manual"
GUEST_UID = "guest"
MAX_AUTHENTICATED_ACCOUNTS = 5
SCHEMA_VERSION = 2

# Database Configuration
SQLITE_DB_NAME = "medistock.db"

# Inventory Configuration
DEFAULT_LOW_STOCK_LIMIT = 10
DEFAULT_CRITICAL_STOCK_LIMIT = 5
EXPIRY_WARNING_DAYS = 30

# Medicine Status
STATUS_AVAILABLE = "Available"
STATUS_LOW_STOCK = "Low Stock"
STATUS_CRITICAL = "Critical Stock"
STATUS_OUT_OF_STOCK = "Out of Stock"
STATUS_EXPIRED = "Expired"

# Sales Configuration
DEFAULT_CURRENCY = "INR"
CURRENCY_SYMBOL = "₹"

# Application Theme
THEME_DARK = "dark"
THEME_LIGHT = "light"
DEFAULT_THEME = THEME_DARK

# Notification Configuration
NOTIFICATION_DURATION = 3000
>>>>>>> Stashed changes
