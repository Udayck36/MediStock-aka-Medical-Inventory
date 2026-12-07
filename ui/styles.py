
# ==========================================
# MediStock - Global UI Theme
# ==========================================

# Application background
BACKGROUND = "#111318"
SURFACE = "#1B1F27"
SURFACE_HOVER = "#252B35"
SURFACE_ELEVATED = "#202630"

# Primary 3 E's
ELECTRIC_GREEN = "#39FF14"
ELECTRIC_PURPLE = "#BF00FF"
ELECTRIC_YELLOW = "#FFFF00"

# Supporting colours
CYAN = "#00D9FF"
CORAL_PINK = "#FF4D8D"
ELECTRIC_ORANGE = "#FF8C42"
LAVENDER = "#A78BFA"

# Text colours
TEXT_PRIMARY = "#F5F7FA"
TEXT_SECONDARY = "#A0A4AE"
TEXT_MUTED = "#69717F"

# Borders
BORDER = "#303642"

# Status colours
SUCCESS = ELECTRIC_GREEN
WARNING = ELECTRIC_YELLOW
DANGER = CORAL_PINK
INFO = CYAN


def get_application_stylesheet():
    """Return the global MediStock dark theme stylesheet."""

    return f"""
    QWidget {{
        background-color: {BACKGROUND};
        color: {TEXT_PRIMARY};
        font-family: "Segoe UI";
        font-size: 10pt;
    }}

    QMainWindow {{
        background-color: {BACKGROUND};
    }}

    QToolTip {{
        background-color: {SURFACE_ELEVATED};
        color: {TEXT_PRIMARY};
        border: 1px solid {ELECTRIC_GREEN};
        padding: 6px;
        border-radius: 6px;
    }}

    QScrollBar:vertical {{
        background: {BACKGROUND};
        width: 8px;
        margin: 0;
        border: none;
    }}

    QScrollBar::handle:vertical {{
        background: {BORDER};
        min-height: 25px;
        border-radius: 4px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {ELECTRIC_GREEN};
    }}

    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {{
        height: 0;
    }}

    QScrollBar:horizontal {{
        background: {BACKGROUND};
        height: 8px;
        border: none;
    }}

    QScrollBar::handle:horizontal {{
        background: {BORDER};
        min-width: 25px;
        border-radius: 4px;
    }}

    /* Sidebar */
    QWidget#sidebar {{
        background-color: #171A21;
        border-right: 1px solid #303642;
    }}

    QLabel#brandIcon {{
        background-color: #202B22;
        color: #39FF14;
        border: 1px solid #39FF14;
        border-radius: 12px;
        font-size: 25px;
        font-weight: bold;
    }}

    QLabel#brandName {{
        color: #F5F7FA;
        font-size: 18px;
        font-weight: bold;
    }}

    QLabel#brandSubtitle {{
        color: #39FF14;
        font-size: 8px;
        letter-spacing: 2px;
    }}

    QLabel#sidebarSectionLabel {{
        color: #69717F;
        font-size: 9px;
        font-weight: bold;
        padding: 8px 4px;
        letter-spacing: 2px;
    }}

    QLabel#sidebarFooter {{
        color: #69717F;
        font-size: 8px;
        padding-top: 8px;
    }}

    QFrame#sidebarSeparator {{
        color: #303642;
        border: none;
        border-top: 1px solid #303642;
        margin-top: 12px;
        margin-bottom: 12px;
    }}

    QPushButton#navButton {{
        background-color: transparent;
        color: #A0A4AE;
        border: 1px solid transparent;
        border-radius: 10px;
        text-align: left;
        padding-left: 14px;
        font-size: 10pt;
        font-weight: 500;
    }}

    QPushButton#navButton:hover {{
        background-color: #252B35;
        color: #FFFFFF;
    }}

    QPushButton#navButton[active="true"] {{
        background-color: #202B22;
        color: #39FF14;
        border: 1px solid #39FF14;
        font-weight: bold;
    }}
    /* Transparent labels */
    QLabel {{
        background-color: transparent;
        border: none;
    }}
    """
