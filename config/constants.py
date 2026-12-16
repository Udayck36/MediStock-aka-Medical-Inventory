
# ==========================================
# MediStock - Application Constants
# ==========================================

from pathlib import Path

# Application Information
APP_NAME = "MediStock"
APP_VERSION = "1.0.0"
APP_ORGANIZATION = "MediStock Team"
APP_ICON_PATH = Path(__file__).resolve().parent.parent / "assets" / "medistock_icon.svg"

# Application Window
WINDOW_WIDTH = 1200
WINDOW_HEIGHT = 750
MIN_WINDOW_WIDTH = 900
MIN_WINDOW_HEIGHT = 600

# Application Modes
MODE_OFFLINE = "offline"
MODE_ONLINE = "online"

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
THEME_LIGHT = "light"
THEME_DARK = "dark"
DEFAULT_THEME = THEME_DARK

# Notification Configuration
NOTIFICATION_DURATION = 3000
