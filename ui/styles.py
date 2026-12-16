THEMES = {
    "light": {
        "background": "#F4F5F9",
        "page": "#FFFFFF",
        "panel": "#FFFFFF",
        "surface": "#F7F7FA",
        "table": "#FFFFFF",
        "alternate": "#F8F7FC",
        "header": "#F2F1F7",
        "text": "#27243A",
        "secondary": "#66647A",
        "muted": "#9290A0",
        "border": "#E8E6EF",
        "sidebar": "#7447E8",
        "dialog": "#FFFFFF",
    },
    "dark": {
        "background": "#0B1120",
        "page": "#0B1120",
        "panel": "#151E30",
        "surface": "#141D2E",
        "table": "#151E30",
        "alternate": "#1B293D",
        "header": "#202B3E",
        "text": "#E7EDF6",
        "secondary": "#9BA9BB",
        "muted": "#8493A8",
        "border": "#2A364B",
        "sidebar": "#111A2A",
        "dialog": "#151E30",
    },
}

ACCENTS = {
    "sage": {"light": "#438F72", "dark": "#36C6A7"},
    "blue": {"light": "#3477D5", "dark": "#7EB3FF"},
    "violet": {"light": "#7447E8", "dark": "#B49AFF"},
    "amber": {"light": "#CB861B", "dark": "#F2C36E"},
}

INVENTORY_PAGE_STYLESHEET = """
QWidget#inventoryPage {
    background-color: #0B1120;
    color: #E8EEF8;
    border: 1px solid #202B40;
    border-radius: 12px;
}
QLabel#pageTitle { color: #F2F6FC; font-size: 25px; font-weight: bold; }
QLabel#pageSubtitle { color: #98A8BC; font-size: 10px; }
QLabel#inventorySectionLabel {
    color: #A8B5C8;
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 1px;
}
QLabel#inventorySummary { color: #8493A8; font-size: 9px; }
QLineEdit, QComboBox {
    background-color: #141D2E;
    color: #E7EDF6;
    border: 1px solid #2B3A51;
    border-radius: 10px;
    padding: 9px 11px;
    selection-background-color: #226D68;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid #41C7AC; }
QComboBox QAbstractItemView {
    background-color: #141D2E;
    color: #E7EDF6;
    selection-background-color: #22564F;
    border: 1px solid #2B3A51;
}
QCheckBox { color: #B5C0D0; spacing: 7px; padding: 5px 8px; }
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border-radius: 4px;
    border: 1px solid #526178;
    background-color: #141D2E;
}
QCheckBox::indicator:checked { background-color: #36C6A7; border-color: #36C6A7; }
QPushButton {
    background-color: #202B3E;
    color: #DCE5F0;
    border: 1px solid #34445C;
    border-radius: 9px;
    padding: 8px 11px;
}
QPushButton:hover { background-color: #2A3A51; border-color: #4B647D; }
QPushButton#inventoryPrimaryButton {
    background-color: #37D7A7;
    color: #08251F;
    border: 1px solid #56E6B9;
    font-weight: bold;
}
QPushButton#inventoryPrimaryButton:hover { background-color: #65E6BE; }
QPushButton#inventoryOutlineButton {
    background-color: #132D37;
    color: #6FE3CE;
    border: 1px solid #2A8D83;
    font-weight: bold;
}
QPushButton#inventorySecondaryButton {
    background-color: #202B3E;
    color: #DCE5F0;
    border: 1px solid #34445C;
}
QPushButton#inventoryDangerButton {
    background-color: #2B2430;
    color: #F1A2A8;
    border: 1px solid #59414F;
}
QFrame#inventoryMetricCard, QFrame#medicineInventoryCard,
QFrame#batchDetailPanel {
    background-color: #151E30;
    border: 1px solid #2A364B;
    border-radius: 11px;
}
QFrame#inventoryMetricCard[metricAccent="mint"] { border-left: 3px solid #46D3AE; }
QFrame#inventoryMetricCard[metricAccent="amber"] { border-left: 3px solid #E6B35B; }
QFrame#inventoryMetricCard[metricAccent="coral"] { border-left: 3px solid #F17978; }
QFrame#inventoryMetricCard[metricAccent="blue"] { border-left: 3px solid #68A8ED; }
QLabel#inventoryMetricTitle, QLabel#inventoryFieldLabel {
    color: #8292A8;
    font-size: 9px;
    font-weight: bold;
}
QLabel#inventoryMetricValue {
    color: #F0F4FA;
    font-size: 19px;
    font-weight: bold;
}
QLabel#inventoryMetricSubtitle, QLabel#inventoryHint {
    color: #9BA9BB;
    font-size: 9px;
}
QFrame#medicineInventoryCard[active="true"] {
    border: 1px solid #3CCBB1;
    background-color: #172539;
}
QLabel#medicineIcon {
    color: #A9EEE3;
    background-color: #26394D;
    border: 1px solid #3B5269;
    border-radius: 10px;
    font-size: 22px;
}
QLabel#medicineName { color: #EDF3FA; font-size: 13px; font-weight: bold; }
QLabel#medicineDescription { color: #9AA9BD; font-size: 9px; }
QLabel#inventoryChip {
    color: #B6C2D2;
    background-color: #202C40;
    border: 1px solid #35445A;
    border-radius: 9px;
    padding: 3px 7px;
    font-size: 8px;
}
QLabel#stockValue { color: #E4ECF6; font-size: 10px; font-weight: bold; }
QLabel#inventoryStatus {
    border-radius: 10px;
    padding: 5px 8px;
    font-size: 8px;
    font-weight: bold;
}
QLabel#inventoryStatus[status="healthy"] {
    color: #6CE0B8;
    background-color: #153B35;
    border: 1px solid #286656;
}
QLabel#inventoryStatus[status="warning"] {
    color: #F1C36D;
    background-color: #3D3222;
    border: 1px solid #75603B;
}
QLabel#inventoryStatus[status="critical"] {
    color: #FF9B9B;
    background-color: #40272F;
    border: 1px solid #7C4752;
}
QProgressBar#inventoryProgress {
    background-color: #263449;
    border: none;
    border-radius: 4px;
    max-height: 8px;
}
QProgressBar#inventoryProgress::chunk {
    background-color: #46D9B3;
    border-radius: 4px;
}
QPushButton#inventoryDangerButton { padding: 6px 9px; }
QPushButton#inventorySecondaryButton { padding: 6px 9px; }
QLabel#batchPanelTitle { color: #E6EEF7; font-size: 12px; font-weight: bold; }
QFrame#batchInsightCard {
    background-color: #1B293D;
    border: 1px solid #31425A;
    border-radius: 9px;
}
QLabel#batchInsightValue { color: #E8F0F8; font-size: 12px; font-weight: bold; }
QLabel#batchInsightDetail { color: #95A6BB; font-size: 9px; }
QLabel#inventoryEmpty {
    color: #9BA9BC;
    background-color: #151E30;
    border: 1px dashed #34445B;
    border-radius: 10px;
    min-height: 70px;
}
QLabel#inventoryError {
    color: #FFB7B7;
    background-color: #3D252D;
    border: 1px solid #79434E;
    border-radius: 7px;
    padding: 8px;
}
QFrame#inventoryPage QDialog, QFrame#inventoryPage QMessageBox, QMenu {
    background-color: #151E30;
    color: #E7EDF6;
}
QMenu::item { padding: 7px 22px; }
QMenu::item:selected { background-color: #22564F; }
"""


def get_theme_palette(theme="light", accent="violet"):
    theme = theme if theme in THEMES else "light"
    accent = accent if accent in ACCENTS else "violet"
    palette = dict(THEMES[theme])
    palette["accent"] = ACCENTS[accent][theme]
    palette["accent_soft"] = "#EEE8FF" if theme == "light" else "#153B35"
    palette["accent_hover"] = palette["accent"]
    palette["accent_border"] = palette["accent"]
    palette["selection"] = palette["accent_soft"]
    return palette


def get_application_stylesheet(theme="light", accent="violet", density="comfortable"):
    palette = get_theme_palette(theme, accent)
    padding = "6px 10px" if density == "compact" else "8px 11px"
    button_text = "#08251F" if theme == "dark" else "#FFFFFF"
    return f"""
    QWidget {{
        background-color: transparent;
        color: {palette["text"]};
        font-family: "Segoe UI";
        font-size: 10pt;
    }}
    QMainWindow, QWidget#appContainer {{ background-color: {palette["background"]}; }}
    QWidget#workspacePage, QWidget#dashboardPage {{
        background-color: {palette["page"]};
        border: 1px solid {palette["border"]};
        border-radius: 12px;
    }}
    QFrame#workspacePanel, QFrame#pageMetricCard {{
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 11px;
    }}
    QFrame#dashboardMetricCard {{
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 11px;
    }}
    QFrame#dashboardMetricCard[metricAccent="mint"] {{ border-left: 3px solid #46D3AE; }}
    QFrame#dashboardMetricCard[metricAccent="amber"] {{ border-left: 3px solid #E6B35B; }}
    QFrame#dashboardMetricCard[metricAccent="coral"] {{ border-left: 3px solid #F17978; }}
    QFrame#dashboardMetricCard[metricAccent="blue"] {{ border-left: 3px solid #68A8ED; }}
    QLabel#dashboardMetricIcon {{
        color: {palette["accent"]};
        background-color: {palette["accent_soft"]};
        border: 1px solid {palette["border"]};
        border-radius: 19px;
        font-size: 17px;
        font-weight: bold;
    }}
    QFrame#pageMetricCard[metricAccent="mint"] {{ border-top: 3px solid #46D3AE; }}
    QFrame#pageMetricCard[metricAccent="amber"] {{ border-top: 3px solid #E6B35B; }}
    QFrame#pageMetricCard[metricAccent="coral"] {{ border-top: 3px solid #F17978; }}
    QFrame#pageMetricCard[metricAccent="blue"] {{ border-top: 3px solid #68A8ED; }}
    QLabel#pageEyebrow {{
        color: {palette["accent"]};
        font-size: 9px;
        font-weight: bold;
        letter-spacing: 1px;
    }}
    QLabel#panelTitle, QLabel#pageMetricValue {{
        color: {palette["text"]};
        font-weight: bold;
    }}
    QLabel#panelTitle {{ font-size: 14px; }}
    QLabel#pageMetricValue {{ color: {palette["accent"]}; font-size: 22px; }}
    QLabel#pageMetricTitle {{
        color: {palette["secondary"]};
        font-size: 9px;
        font-weight: bold;
    }}
    QLabel#pageMetricDetail, QLabel#helperText {{
        color: {palette["secondary"]};
        font-size: 9px;
    }}
    QWidget#sidebar {{
        background-color: {palette["sidebar"]};
        border: none;
    }}
    QWidget#sidebar[inventoryMode="true"] {{
        background-color: {palette["sidebar"]};
        border-right: 1px solid {palette["border"]};
    }}
    QWidget#sidebar[inventoryMode="true"] QPushButton#navButton[active="true"] {{
        background-color: {palette["accent_soft"]};
        color: {palette["accent"]};
        border: 1px solid {palette["accent"]};
    }}
    QLabel#brandIcon {{
        background-color: rgba(255, 255, 255, 35);
        color: white;
        border-radius: 10px;
        font-size: 20px;
        font-weight: bold;
    }}
    QLabel#brandName, QLabel#sidebarSectionLabel, QLabel#sidebarFooter {{
        color: white;
    }}
    QLabel#brandName {{ font-size: 18px; font-weight: bold; }}
    QLabel#sidebarSectionLabel {{
        color: rgba(255, 255, 255, 175);
        font-size: 9px;
        font-weight: bold;
        padding: 5px;
    }}
    QLabel#sidebarFooter {{
        color: rgba(255, 255, 255, 145);
        font-size: 8px;
        padding-top: 8px;
    }}
    QFrame#sidebarSeparator {{
        border: none;
        border-top: 1px solid rgba(255, 255, 255, 55);
    }}
    QPushButton#navButton {{
        background: transparent;
        color: rgba(255, 255, 255, 225);
        border: none;
        border-radius: 8px;
        text-align: left;
        padding: 9px 10px;
        font-weight: 500;
    }}
    QPushButton#navButton:hover,
    QPushButton#navButton[active="true"] {{
        background-color: {palette["accent_soft"]};
        color: {palette["accent"]};
    }}
    QLabel#pageTitle, QLabel#dashboardTitle {{
        color: {palette["text"]};
        font-size: 25px;
        font-weight: bold;
    }}
    QLabel#pageSubtitle, QLabel#dashboardSubtitle,
    QLabel#dashboardSecondary, QLabel#dashboardMuted {{
        color: {palette["secondary"]};
    }}
    QLabel#dashboardSectionTitle {{
        color: {palette["text"]};
        font-size: 16px;
        font-weight: bold;
    }}
    QLabel#metricTitle {{
        color: {palette["secondary"]};
        font-size: 10px;
        font-weight: bold;
    }}
    QLabel#metricValue, QLabel#dashboardMetricValue {{
        color: {palette["accent"]};
        font-size: 26px;
        font-weight: bold;
    }}
    QLabel#metricSubtitle {{
        color: {palette["secondary"]};
        font-size: 10px;
    }}
    QLabel#dashboardCountValue {{
        color: {palette["text"]};
        font-size: 23px;
        font-weight: bold;
    }}
    QFrame#metricCard, QFrame#analyticsMetricCard,
    QFrame#dashboardSection, QFrame#recentActivityCard,
    QFrame#orderStatusCard, QFrame#dashboardAlert {{
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 11px;
    }}
    QFrame#metricCard {{ border-top: 3px solid {palette["accent"]}; }}
    QLabel#dashboardAlertTitle, QLabel#dashboardAlertCount {{
        color: {palette["accent"]};
        font-weight: bold;
    }}
    QLabel#dashboardAlertCount {{
        background-color: {palette["surface"]};
        border: 1px solid {palette["border"]};
        border-radius: 7px;
        padding: 5px 8px;
    }}
    QLabel#dashboardStatus, QLabel#accentSummary,
    QLabel#analyticsSummary, QLabel#reportSummary, QLabel#salesTotal {{
        color: {palette["accent"]};
        background-color: {palette["accent_soft"]};
        border: 1px solid {palette["border"]};
        border-radius: 8px;
        padding: 8px 10px;
        font-weight: bold;
    }}
    QLabel#analyticsMetricTitle {{ color: {palette["secondary"]}; font-size: 10px; }}
    QLabel#analyticsMetricValue {{
        color: {palette["accent"]};
        font-size: 19px;
        font-weight: bold;
    }}
    QLabel#dashboardDate {{
        color: {palette["secondary"]};
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 7px;
        padding: 8px 12px;
    }}
    QLabel#dashboardLegend {{ font-size: 9px; font-weight: 600; }}
    QFrame#activityItem {{ background: transparent; border: none; }}
    QLabel#activityIcon {{
        color: #08251F;
        background-color: #36C6A7;
        border-radius: 14px;
        font-weight: bold;
    }}
    QLabel#activityTitle {{ color: {palette["text"]}; font-weight: bold; }}
    QLabel#activityDescription {{ color: {palette["secondary"]}; font-size: 9px; }}
    QLabel#dashboardError {{
        color: #B42318;
        background-color: #FEE4E2;
        border-radius: 6px;
        padding: 8px;
    }}
    QPushButton {{
        background-color: {palette["accent"]};
        color: {button_text};
        border: none;
        border-radius: 7px;
        padding: {padding};
        font-weight: 600;
    }}
    QPushButton:hover {{ background-color: {palette["accent_hover"]}; }}
    QPushButton#navButton {{ background: transparent; }}
    QPushButton#navButton:hover, QPushButton#navButton[active="true"] {{
        background-color: {palette["accent_soft"]};
        color: {palette["accent"]};
    }}
    QPushButton#addToCartButton {{ background-color: {palette["accent"]}; }}
    QPushButton#primaryAction {{
        background-color: #37D7A7;
        color: #08251F;
        border: 1px solid #56E6B9;
        font-weight: bold;
    }}
    QPushButton#primaryAction:hover {{ background-color: #65E6BE; }}
    QPushButton#secondaryAction {{
        background-color: {palette["header"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
    }}
    QPushButton:disabled {{ background-color: {palette["border"]}; color: {palette["muted"]}; }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit {{
        background-color: {palette["surface"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
        border-radius: 6px;
        padding: {padding};
        selection-background-color: {palette["selection"]};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
    QDoubleSpinBox:focus, QDateEdit:focus {{ border: 1px solid {palette["accent"]}; }}
    QComboBox QAbstractItemView {{
        background-color: {palette["surface"]};
        color: {palette["text"]};
        selection-background-color: {palette["accent_soft"]};
        border: 1px solid {palette["border"]};
    }}
    QCheckBox {{ color: {palette["text"]}; spacing: 7px; }}
    QCheckBox::indicator {{
        width: 14px;
        height: 14px;
        border-radius: 4px;
        border: 1px solid {palette["muted"]};
        background-color: {palette["surface"]};
    }}
    QCheckBox::indicator:checked {{
        background-color: {palette["accent"]};
        border-color: {palette["accent"]};
    }}
    QTableWidget {{
        background-color: {palette["table"]};
        alternate-background-color: {palette["alternate"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
        border-radius: 8px;
        gridline-color: transparent;
    }}
    QTableWidget::item {{ padding: 6px; border: none; }}
    QTableWidget::item:selected {{
        background-color: {palette["accent_soft"]};
        color: {palette["text"]};
    }}
    QHeaderView::section {{
        background-color: {palette["header"]};
        color: {palette["secondary"]};
        padding: 8px;
        border: none;
        font-weight: bold;
    }}
    QScrollBar:vertical {{ width: 8px; background: {palette["background"]}; }}
    QScrollBar::handle:vertical {{ background: {palette["border"]}; border-radius: 4px; }}
    QToolTip, QDialog, QMessageBox {{
        background-color: {palette["dialog"]};
        color: {palette["text"]};
    }}
    QStatusBar {{ background: {palette["background"]}; color: {palette["muted"]}; }}
    """


def apply_application_theme(application, theme="light", accent="violet", density="comfortable"):
    theme = theme if theme in THEMES else "light"
    accent = accent if accent in ACCENTS else "violet"
    density = density if density in {"comfortable", "compact"} else "comfortable"
    palette = get_theme_palette(theme, accent)
    application.setProperty("medistock_theme", theme)
    application.setProperty("medistock_accent_name", accent)
    application.setProperty("medistock_accent", palette["accent"])
    application.setProperty("medistock_density", density)
    application.setStyleSheet(get_application_stylesheet(theme, accent, density))
