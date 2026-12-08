# ==========================================
# MediStock - Global UI Theme
# ==========================================

THEMES = {
    "dark": {
        "background": "#171D23",
        "page": "rgba(31, 39, 46, 210)",
        "panel": "rgba(36, 45, 52, 194)",
        "surface": "rgba(29, 37, 43, 202)",
        "table": "rgba(30, 38, 44, 184)",
        "alternate": "rgba(230, 240, 235, 16)",
        "header": "rgba(230, 240, 235, 26)",
        "text": "#E4EAE7",
        "secondary": "#B5C0BC",
        "muted": "#8B9894",
        "border": "rgba(190, 207, 200, 58)",
        "sidebar": "rgba(28, 36, 43, 226)",
        "dialog": "rgba(28, 36, 43, 250)",
    },
    "light": {
        "background": "#D5DDD8",
        "page": "rgba(229, 235, 231, 222)",
        "panel": "rgba(221, 229, 223, 214)",
        "surface": "rgba(225, 232, 227, 222)",
        "table": "rgba(223, 230, 225, 216)",
        "alternate": "rgba(52, 77, 65, 15)",
        "header": "rgba(52, 77, 65, 24)",
        "text": "#2D3A33",
        "secondary": "#53635A",
        "muted": "#68776E",
        "border": "rgba(67, 93, 79, 72)",
        "sidebar": "rgba(220, 228, 222, 232)",
        "dialog": "rgba(226, 233, 228, 248)",
    },
}

ACCENTS = {
    "sage": {"dark": "#A6C8B2", "light": "#527A5D"},
    "blue": {"dark": "#92BCE0", "light": "#356D9D"},
    "violet": {"dark": "#B5A2D1", "light": "#755395"},
    "amber": {"dark": "#D8BC82", "light": "#956516"},
}


def _rgba(hex_color, alpha):
    red = int(hex_color[1:3], 16)
    green = int(hex_color[3:5], 16)
    blue = int(hex_color[5:7], 16)
    return f"rgba({red}, {green}, {blue}, {alpha})"


def get_theme_palette(theme="dark", accent="sage"):
    theme = theme if theme in THEMES else "dark"
    accent = accent if accent in ACCENTS else "sage"
    palette = dict(THEMES[theme])
    palette["accent"] = ACCENTS[accent][theme]
    palette["accent_soft"] = _rgba(palette["accent"], 38 if theme == "dark" else 24)
    palette["accent_hover"] = _rgba(palette["accent"], 82 if theme == "dark" else 48)
    palette["accent_border"] = _rgba(palette["accent"], 145 if theme == "dark" else 120)
    palette["selection"] = _rgba(palette["accent"], 100 if theme == "dark" else 58)
    return palette


def get_application_stylesheet(theme="dark", accent="sage", density="comfortable"):
    """Return a palette-aware stylesheet for dark or light appearance."""
    palette = get_theme_palette(theme, accent)
    compact = density == "compact"
    button_padding = "6px 11px" if compact else "8px 14px"
    input_padding = "5px 8px" if compact else "7px 10px"
    nav_height = "38px" if compact else "46px"
    font_size = "9pt" if compact else "10pt"

    return f"""
    QWidget {{
        background-color: transparent;
        color: {palette["text"]};
        font-family: "Segoe UI";
        font-size: {font_size};
    }}

    QMainWindow {{
        background-color: {palette["background"]};
    }}

    QWidget#workspacePage {{
        background-color: {palette["page"]};
        border: 1px solid {palette["border"]};
        border-radius: 18px;
    }}

    QToolTip {{
        background-color: {palette["surface"]};
        color: {palette["text"]};
        border: 1px solid {palette["accent_border"]};
        padding: 6px;
        border-radius: 6px;
    }}

    QScrollBar:vertical {{
        background: {palette["background"]};
        width: 8px;
        margin: 0;
        border: none;
    }}

    QScrollBar::handle:vertical {{
        background: {palette["border"]};
        min-height: 25px;
        border-radius: 4px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {palette["accent"]};
    }}

    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {{
        height: 0;
    }}

    QScrollBar:horizontal {{
        background: {palette["background"]};
        height: 8px;
        border: none;
    }}

    QScrollBar::handle:horizontal {{
        background: {palette["border"]};
        min-width: 25px;
        border-radius: 4px;
    }}

    QWidget#sidebar {{
        background-color: {palette["sidebar"]};
        border-right: 1px solid {palette["border"]};
    }}

    QLabel#brandIcon {{
        background-color: {palette["accent_soft"]};
        color: {palette["accent"]};
        border: 1px solid {palette["accent_border"]};
        border-radius: 12px;
        font-size: 25px;
        font-weight: bold;
    }}

    QLabel#brandName, QLabel#pageTitle, QLabel#dashboardTitle {{
        color: {palette["text"]};
        font-weight: bold;
    }}

    QLabel#brandName {{
        font-size: 18px;
    }}

    QLabel#brandSubtitle, QLabel#dashboardAccent {{
        color: {palette["accent"]};
    }}

    QLabel#brandSubtitle {{
        font-size: 8px;
        letter-spacing: 2px;
    }}

    QLabel#sidebarSectionLabel, QLabel#sidebarFooter,
    QLabel#pageSubtitle, QLabel#dashboardSubtitle,
    QLabel#dashboardMuted {{
        color: {palette["muted"]};
    }}

    QLabel#sidebarSectionLabel {{
        font-size: 9px;
        font-weight: bold;
        padding: 8px 4px;
        letter-spacing: 2px;
    }}

    QLabel#sidebarFooter {{
        font-size: 8px;
        padding-top: 8px;
    }}

    QLabel#pageTitle {{
        font-size: 30px;
    }}

    QLabel#dashboardTitle {{
        font-size: 30px;
    }}

    QLabel#pageSubtitle {{
        font-size: 14px;
    }}

    QLabel#helperText {{
        color: {palette["secondary"]};
    }}

    QLabel#accentSummary, QLabel#analyticsSummary, QLabel#salesTotal {{
        color: {palette["accent"]};
        font-weight: bold;
    }}

    QLabel#analyticsSummary {{
        font-size: 16px;
    }}

    QLabel#salesTotal {{
        font-size: 18px;
    }}

    QFrame#sidebarSeparator {{
        color: {palette["border"]};
        border: none;
        border-top: 1px solid {palette["border"]};
        margin-top: 12px;
        margin-bottom: 12px;
    }}

    QPushButton#navButton {{
        background-color: transparent;
        color: {palette["secondary"]};
        border: 1px solid transparent;
        border-radius: 10px;
        text-align: left;
        padding-left: 14px;
        min-height: {nav_height};
        font-weight: 500;
    }}

    QPushButton#navButton:hover {{
        background-color: {palette["header"]};
        color: {palette["text"]};
    }}

    QPushButton#navButton[active="true"] {{
        background-color: {palette["accent_soft"]};
        color: {palette["accent"]};
        border: 1px solid {palette["accent_border"]};
        font-weight: bold;
    }}

    QLabel {{
        background-color: transparent;
        border: none;
    }}

    QPushButton {{
        background-color: {palette["header"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
        border-radius: 8px;
        padding: {button_padding};
        font-weight: 600;
    }}

    QPushButton:hover {{
        background-color: {palette["accent_soft"]};
        border-color: {palette["accent_border"]};
        color: {palette["accent"]};
    }}

    QPushButton:pressed {{
        background-color: {palette["accent_soft"]};
    }}

    QPushButton#addToCartButton {{
        background-color: {palette["accent_hover"]};
        color: {palette["text"]};
        border: 1px solid {palette["accent_border"]};
        font-weight: bold;
    }}

    QPushButton#addToCartButton:hover {{
        background-color: {palette["accent_border"]};
    }}

    QPushButton#addToCartButton:disabled {{
        background-color: {palette["alternate"]};
        color: {palette["muted"]};
        border-color: {palette["border"]};
    }}

    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
        background-color: {palette["surface"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
        border-radius: 7px;
        padding: {input_padding};
        selection-background-color: {palette["selection"]};
    }}

    QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
    QDoubleSpinBox:focus, QDateEdit:focus {{
        border: 1px solid {palette["accent"]};
    }}

    QComboBox::drop-down {{
        width: 24px;
        border: none;
    }}

    QComboBox QAbstractItemView {{
        background-color: {palette["surface"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
        selection-background-color: {palette["selection"]};
        selection-color: {palette["text"]};
        outline: none;
    }}

    QTableWidget {{
        background-color: {palette["table"]};
        alternate-background-color: {palette["alternate"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
        border-radius: 10px;
        gridline-color: transparent;
        outline: none;
    }}

    QTableWidget::item {{
        padding: 8px;
        border: none;
    }}

    QTableWidget::item:selected {{
        background-color: {palette["accent_soft"]};
        color: {palette["accent"]};
    }}

    QHeaderView::section {{
        background-color: {palette["header"]};
        color: {palette["secondary"]};
        padding: 10px 8px;
        border: none;
        border-bottom: 1px solid {palette["border"]};
        font-weight: bold;
    }}

    QFrame#metricCard, QFrame#analyticsMetricCard,
    QFrame#glassCard, QFrame#dashboardSection, QFrame#dashboardAlert {{
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 14px;
    }}

    QLabel#analyticsMetricTitle {{
        color: {palette["secondary"]};
        font-size: 11px;
        font-weight: 600;
    }}

    QLabel#analyticsMetricValue {{
        color: {palette["accent"]};
        font-size: 23px;
        font-weight: bold;
    }}

    QLabel#analyticsSummary, QLabel#reportSummary {{
        color: {palette["secondary"]};
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 12px;
        padding: 10px 14px;
    }}

    QLabel#dashboardSectionTitle {{
        color: {palette["text"]};
        font-size: 18px;
        font-weight: bold;
    }}

    QLabel#metricTitle {{
        color: {palette["secondary"]};
        font-size: 14px;
    }}

    QLabel#metricValue, QLabel#dashboardMetricValue {{
        color: {palette["accent"]};
        font-size: 30px;
        font-weight: bold;
    }}

    QLabel#metricSubtitle, QLabel#dashboardSecondary {{
        color: {palette["secondary"]};
        font-size: 12px;
    }}

    QLabel#dashboardAlertTitle, QLabel#dashboardAlertCount {{
        color: {palette["accent"]};
        font-weight: bold;
    }}

    QLabel#dashboardAlertCount {{
        background-color: {palette["surface"]};
        border: 1px solid {palette["accent_border"]};
        border-radius: 8px;
        padding: 5px 8px;
    }}

    QLabel#dashboardStatus {{
        color: {palette["accent"]};
        background-color: {palette["accent_soft"]};
        border: 1px solid {palette["accent_border"]};
        border-radius: 9px;
        padding: 9px 13px;
        font-size: 10px;
        font-weight: bold;
    }}

    QDialog {{
        background-color: {palette["dialog"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
    }}

    QDialogButtonBox QPushButton {{
        min-width: 80px;
    }}

    QMessageBox {{
        background-color: {palette["dialog"]};
        color: {palette["text"]};
    }}

    QCalendarWidget QWidget {{
        background-color: {palette["surface"]};
    }}

    QCalendarWidget QAbstractItemView {{
        selection-background-color: {palette["selection"]};
        selection-color: {palette["text"]};
    }}
    """


def apply_application_theme(application, theme="dark", accent="sage", density="comfortable"):
    """Apply and expose the selected appearance for palette-aware custom widgets."""
    theme = theme if theme in THEMES else "dark"
    accent = accent if accent in ACCENTS else "sage"
    density = density if density in {"comfortable", "compact"} else "comfortable"
    palette = get_theme_palette(theme, accent)
    application.setProperty("medistock_theme", theme)
    application.setProperty("medistock_accent_name", accent)
    application.setProperty("medistock_accent", palette["accent"])
    application.setProperty("medistock_density", density)
    application.setStyleSheet(get_application_stylesheet(theme, accent, density))
