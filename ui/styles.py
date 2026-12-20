from PyQt5.QtGui import QColor

THEMES = {
    "light": {
        "background": "#F2F4F8",
        "page": "#FAFBFD",
        "panel": "#FFFFFF",
        "surface": "#F3F5FA",
        "table": "#FFFFFF",
        "alternate": "#F7F9FC",
        "header": "#EEF1F7",
        "text": "#181C2E",
        "secondary": "#576074",
        "muted": "#838CA0",
        "border": "#E2E7F0",
        "sidebar": "#1D2436",
        "dialog": "#FFFFFF",
    },
    "dark": {
        "background": "#090E1A",
        "page": "#0B1120",
        "panel": "#131C2E",
        "surface": "#162136",
        "table": "#131C2E",
        "alternate": "#18243A",
        "header": "#1D2A42",
        "text": "#EDF2FA",
        "secondary": "#9BA9BE",
        "muted": "#7C8BA1",
        "border": "#253349",
        "sidebar": "#0E1626",
        "dialog": "#131C2E",
    },
}

ACCENTS = {
    "sage": {"light": "#2C8C6F", "dark": "#36C6A7"},
    "blue": {"light": "#2E70D8", "dark": "#6AAEFF"},
    "violet": {"light": "#6D42E5", "dark": "#AC90FF"},
    "amber": {"light": "#C97A16", "dark": "#F2C063"},
}


def _rgba(hex_color, alpha):
    color = QColor(hex_color)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha})"


def _lighten(hex_color, factor=118):
    return QColor(hex_color).lighter(factor).name()


def get_theme_palette(theme="light", accent="violet"):
    theme = theme if theme in THEMES else "light"
    accent = accent if accent in ACCENTS else "violet"
    palette = dict(THEMES[theme])
    accent_hex = ACCENTS[accent][theme]
    sidebar_bg = QColor(palette["sidebar"])
    is_dark = theme == "dark"

    palette["accent"] = accent_hex
    palette["accent_soft"] = _rgba(accent_hex, 36 if is_dark else 28)
    palette["accent_pill"] = _rgba(accent_hex, 54 if is_dark else 38)
    palette["accent_hover"] = _lighten(accent_hex, 114 if is_dark else 110)
    palette["accent_border"] = _rgba(accent_hex, 145)
    palette["selection"] = _rgba(accent_hex, 64 if is_dark else 42)
    palette["button_text"] = "#0B161A" if is_dark else "#FFFFFF"

    # Derived centralized semantic & sidebar tokens (single source of truth)
    palette["success"] = "#36C6A7" if is_dark else "#159B78"
    palette["info"] = "#68A8ED" if is_dark else "#2E70D8"
    palette["warning"] = "#E6B35B" if is_dark else "#C97A16"
    palette["danger"] = "#F17978" if is_dark else "#DC2626"

    palette["sidebar_surface"] = sidebar_bg.lighter(118).name()
    palette["sidebar_card"] = sidebar_bg.lighter(126).name()
    palette["sidebar_segment"] = sidebar_bg.darker(118).name()
    palette["sidebar_hover"] = "rgba(255, 255, 255, 22)"
    palette["sidebar_border"] = "rgba(255, 255, 255, 34)"
    palette["sidebar_text"] = "#F3F6FC"
    palette["sidebar_secondary"] = "rgba(235, 241, 252, 185)"
    palette["sidebar_muted"] = "rgba(218, 227, 244, 145)"
    return palette


def get_inventory_stylesheet(theme="dark", accent="sage"):
    palette = get_theme_palette(theme, accent)
    is_dark = theme == "dark"
    card_bg = "#131C2E" if is_dark else "#FFFFFF"
    card_active_bg = "#17263D" if is_dark else "#F0F8F6"
    insight_bg = "#19253B" if is_dark else "#F4F7FB"
    field_bg = "#162136" if is_dark else "#F5F7FB"
    btn_secondary_bg = "#1D2940" if is_dark else "#EEF2F7"
    btn_secondary_hover = "#273754" if is_dark else "#E2E8F0"
    btn_danger_bg = "#2B202C" if is_dark else "#FEF2F2"
    btn_danger_fg = "#FCA5A5" if is_dark else "#DC2626"
    btn_danger_border = "#633845" if is_dark else "#FECACA"
    primary_fg = "#08251F" if is_dark else "#FFFFFF"
    outline_bg = _rgba(palette["accent"], 32)
    outline_fg = palette["accent"] if is_dark else palette["accent"]
    status_healthy = (
        "color: #6CE0B8; background-color: #153B35; border: 1px solid #286656;"
        if is_dark
        else "color: #0F766E; background-color: #CCFBF1; border: 1px solid #99F6E4;"
    )
    status_warning = (
        "color: #F6CA75; background-color: #3D3222; border: 1px solid #75603B;"
        if is_dark
        else "color: #B45309; background-color: #FEF3C7; border: 1px solid #FDE68A;"
    )
    status_critical = (
        "color: #FF9B9B; background-color: #40272F; border: 1px solid #7C4752;"
        if is_dark
        else "color: #B91C1C; background-color: #FEE2E2; border: 1px solid #FECACA;"
    )
    error_style = (
        "color: #FFB7B7; background-color: #3D252D; border: 1px solid #79434E;"
        if is_dark
        else "color: #B91C1C; background-color: #FEF2F2; border: 1px solid #FECACA;"
    )

    return f"""
QWidget#inventoryPage {{
    background-color: {palette["page"]};
    color: {palette["text"]};
    border: 1px solid {palette["border"]};
    border-radius: 16px;
}}
QLabel#pageTitle {{ color: {palette["text"]}; font-size: 26px; font-weight: 700; }}
QLabel#pageSubtitle {{ color: {palette["secondary"]}; font-size: 12px; }}
QLabel#inventorySectionLabel {{
    color: {palette["secondary"]};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.2px;
}}
QLabel#inventorySummary {{ color: {palette["muted"]}; font-size: 11px; font-weight: 600; }}
QLineEdit, QComboBox {{
    background-color: {field_bg};
    color: {palette["text"]};
    border: 1px solid {palette["border"]};
    border-radius: 10px;
    padding: 9px 12px;
    selection-background-color: {palette["selection"]};
}}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {palette["accent"]}; }}
QComboBox QAbstractItemView {{
    background-color: {card_bg};
    color: {palette["text"]};
    selection-background-color: {palette["accent_pill"]};
    border: 1px solid {palette["border"]};
    border-radius: 8px;
}}
QCheckBox {{ color: {palette["text"]}; spacing: 8px; padding: 4px 6px; font-size: 12px; }}
QPushButton {{
    background-color: {btn_secondary_bg};
    color: {palette["text"]};
    border: 1px solid {palette["border"]};
    border-radius: 10px;
    padding: 8px 13px;
    font-weight: 600;
}}
QPushButton:hover {{ background-color: {btn_secondary_hover}; border-color: {palette["accent_border"]}; }}
QPushButton#inventoryPrimaryButton {{
    background-color: {palette["accent"]};
    color: {primary_fg};
    border: 1px solid {palette["accent_hover"]};
    font-weight: 700;
}}
QPushButton#inventoryPrimaryButton:hover {{ background-color: {palette["accent_hover"]}; }}
QPushButton#inventoryOutlineButton {{
    background-color: {outline_bg};
    color: {outline_fg};
    border: 1px solid {palette["accent_border"]};
    font-weight: 700;
}}
QPushButton#inventoryOutlineButton:hover {{ background-color: {palette["accent_pill"]}; }}
QPushButton#inventorySecondaryButton {{
    background-color: {btn_secondary_bg};
    color: {palette["text"]};
    border: 1px solid {palette["border"]};
}}
QPushButton#inventoryDangerButton {{
    background-color: {btn_danger_bg};
    color: {btn_danger_fg};
    border: 1px solid {btn_danger_border};
}}
QFrame#inventoryMetricCard, QFrame#medicineInventoryCard,
QFrame#batchDetailPanel {{
    background-color: {card_bg};
    border: 1px solid {palette["border"]};
    border-radius: 14px;
}}
QFrame#inventoryMetricCard[metricAccent="mint"] {{ border-left: 3px solid #46D3AE; }}
QFrame#inventoryMetricCard[metricAccent="amber"] {{ border-left: 3px solid #E6B35B; }}
QFrame#inventoryMetricCard[metricAccent="coral"] {{ border-left: 3px solid #F17978; }}
QFrame#inventoryMetricCard[metricAccent="blue"] {{ border-left: 3px solid #68A8ED; }}
QLabel#inventoryMetricTitle, QLabel#inventoryFieldLabel {{
    color: {palette["muted"]};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.6px;
}}
QLabel#inventoryMetricValue {{
    color: {palette["text"]};
    font-size: 22px;
    font-weight: 700;
}}
QLabel#inventoryMetricSubtitle, QLabel#inventoryHint {{
    color: {palette["secondary"]};
    font-size: 11px;
}}
QFrame#medicineInventoryCard[active="true"] {{
    border: 1.5px solid {palette["accent"]};
    background-color: {card_active_bg};
}}
QLabel#medicineIcon {{
    color: {palette["accent"]};
    background-color: {palette["accent_soft"]};
    border: 1px solid {palette["accent_border"]};
    border-radius: 12px;
    font-size: 20px;
}}
QLabel#medicineName {{ color: {palette["text"]}; font-size: 15px; font-weight: 700; }}
QLabel#medicineDescription {{ color: {palette["secondary"]}; font-size: 11px; }}
QLabel#inventoryChip {{
    color: {palette["secondary"]};
    background-color: {field_bg};
    border: 1px solid {palette["border"]};
    border-radius: 9px;
    padding: 3px 9px;
    font-size: 10px;
    font-weight: 600;
}}
QLabel#stockValue {{ color: {palette["text"]}; font-size: 12px; font-weight: 700; }}
QLabel#inventoryStatus {{
    border-radius: 11px;
    padding: 5px 10px;
    font-size: 10px;
    font-weight: 700;
}}
QLabel#inventoryStatus[status="healthy"] {{ {status_healthy} }}
QLabel#inventoryStatus[status="warning"] {{ {status_warning} }}
QLabel#inventoryStatus[status="critical"] {{ {status_critical} }}
QProgressBar#inventoryProgress {{
    background-color: {palette["border"]};
    border: none;
    border-radius: 4px;
    max-height: 8px;
}}
QProgressBar#inventoryProgress::chunk {{
    background-color: {palette["accent"]};
    border-radius: 4px;
}}
QPushButton#inventoryDangerButton {{ padding: 6px 11px; }}
QPushButton#inventorySecondaryButton {{ padding: 6px 11px; }}
QLabel#batchPanelTitle {{ color: {palette["text"]}; font-size: 14px; font-weight: 700; }}
QFrame#batchInsightCard {{
    background-color: {insight_bg};
    border: 1px solid {palette["border"]};
    border-radius: 11px;
}}
QLabel#batchInsightValue {{ color: {palette["text"]}; font-size: 13px; font-weight: 700; }}
QLabel#batchInsightDetail {{ color: {palette["secondary"]}; font-size: 11px; }}
QLabel#inventoryEmpty {{
    color: {palette["secondary"]};
    background-color: {card_bg};
    border: 1px dashed {palette["border"]};
    border-radius: 12px;
    min-height: 84px;
    font-size: 13px;
}}
QLabel#inventoryError {{
    {error_style}
    border-radius: 9px;
    padding: 10px;
}}
QFrame#inventoryPage QDialog, QFrame#inventoryPage QMessageBox, QMenu {{
    background-color: {palette["dialog"]};
    color: {palette["text"]};
    border: 1px solid {palette["border"]};
    border-radius: 10px;
}}
QMenu::item {{ padding: 8px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background-color: {palette["accent_pill"]}; }}
QPushButton#segmentedTabButton {{
    background: transparent;
    border: none;
    color: {palette["secondary"]};
    padding: 7px 14px;
    border-radius: 8px;
    font-weight: 600;
    font-size: 12px;
}}
QPushButton#segmentedTabButton:hover {{
    color: {palette["text"]};
}}
QPushButton#segmentedTabButton[active="true"] {{
    background: transparent;
    color: {palette["accent"]};
    font-weight: 700;
}}
"""


INVENTORY_PAGE_STYLESHEET = get_inventory_stylesheet("dark", "sage")


def get_application_stylesheet(theme="light", accent="violet", density="comfortable"):
    palette = get_theme_palette(theme, accent)
    is_dark = theme == "dark"
    padding = "7px 12px" if density == "compact" else "9px 14px"
    button_text = "#08251F" if is_dark else "#FFFFFF"
    error_bg = "#3D252D" if is_dark else "#FEE4E2"
    error_fg = "#FFB7B7" if is_dark else "#B42318"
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
        border-radius: 16px;
    }}
    QFrame#workspacePanel, QFrame#pageMetricCard, QFrame#dashboardMetricCard {{
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 14px;
    }}
    QFrame#dashboardMetricCard[metricAccent="mint"] {{ border-left: 3px solid #46D3AE; }}
    QFrame#dashboardMetricCard[metricAccent="amber"] {{ border-left: 3px solid #E6B35B; }}
    QFrame#dashboardMetricCard[metricAccent="coral"] {{ border-left: 3px solid #F17978; }}
    QFrame#dashboardMetricCard[metricAccent="blue"] {{ border-left: 3px solid #68A8ED; }}
    QLabel#dashboardMetricIcon {{
        color: {palette["accent"]};
        background-color: {palette["accent_soft"]};
        border: 1px solid {palette["accent_border"]};
        border-radius: 20px;
        font-size: 17px;
        font-weight: 700;
    }}
    QFrame#pageMetricCard[metricAccent="mint"] {{ border-top: 3px solid #46D3AE; }}
    QFrame#pageMetricCard[metricAccent="amber"] {{ border-top: 3px solid #E6B35B; }}
    QFrame#pageMetricCard[metricAccent="coral"] {{ border-top: 3px solid #F17978; }}
    QFrame#pageMetricCard[metricAccent="blue"] {{ border-top: 3px solid #68A8ED; }}
    QLabel#pageEyebrow {{
        color: {palette["accent"]};
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 1.4px;
    }}
    QLabel#panelTitle, QLabel#pageMetricValue {{
        color: {palette["text"]};
        font-weight: 700;
    }}
    QLabel#panelTitle {{ font-size: 15px; }}
    QLabel#pageMetricValue {{ color: {palette["accent"]}; font-size: 24px; }}
    QLabel#pageMetricTitle {{
        color: {palette["muted"]};
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 0.6px;
    }}
    QLabel#pageMetricDetail, QLabel#helperText {{
        color: {palette["secondary"]};
        font-size: 11px;
    }}
    QWidget#sidebar {{
        background-color: {palette["sidebar"]};
        border: none;
        border-right: 1px solid {palette["border"]};
    }}
    QWidget#sidebar[inventoryMode="true"] {{
        background-color: {palette["sidebar"]};
        border-right: 1px solid {palette["border"]};
    }}
    QLabel#brandIcon {{
        background-color: {palette["accent_soft"]};
        color: {palette["sidebar_text"]};
        border: 1px solid {palette["accent_border"]};
        border-radius: 12px;
        font-size: 19px;
        font-weight: 700;
    }}
    QLabel#brandName, QLabel#sidebarSectionLabel, QLabel#sidebarFooter {{
        color: {palette["sidebar_text"]};
    }}
    QLabel#brandName {{ font-size: 17px; font-weight: 700; letter-spacing: 0.2px; }}
    QLabel#brandSubtitle {{
        color: {palette["sidebar_muted"]};
        font-size: 9px;
        font-weight: 600;
        letter-spacing: 1.0px;
    }}
    QLabel#sidebarSectionLabel {{
        color: {palette["sidebar_muted"]};
        font-size: 9px;
        font-weight: 700;
        letter-spacing: 1.3px;
        padding: 6px 8px 2px 8px;
    }}
    QLabel#sidebarModeLabel {{
        color: {palette["sidebar_muted"]};
        font-size: 9px;
        font-weight: 700;
        letter-spacing: 1.2px;
        padding: 2px 4px 0px 4px;
    }}
    QFrame#sidebarProfileCard {{
        background-color: {palette["sidebar_card"]};
        border: 1px solid {palette["sidebar_border"]};
        border-radius: 11px;
    }}
    QLabel#sidebarAvatarBadge {{
        background-color: {palette["accent_pill"]};
        color: {palette["sidebar_text"]};
        border: 1.5px solid {palette["accent_border"]};
        border-radius: 14px;
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#sidebarModeSubtext {{
        color: {palette["sidebar_secondary"]};
        font-size: 10px;
        font-weight: 600;
        padding: 0px;
    }}
    QLabel#sidebarProfileSub {{
        color: {palette["sidebar_muted"]};
        font-size: 9px;
        padding: 0px;
    }}
    QFrame#sidebarSyncCard {{
        background-color: {palette["sidebar_card"]};
        border: 1px solid {palette["sidebar_border"]};
        border-radius: 11px;
    }}
    QLabel#sidebarLocalBadge {{
        background-color: {palette["accent_soft"]};
        color: {palette["accent"]};
        border: 1px solid {palette["accent_border"]};
        border-radius: 8px;
        padding: 4px 8px;
        font-size: 9px;
        font-weight: 700;
        letter-spacing: 0.9px;
    }}
    QLabel#sidebarConnectivityLabel {{
        color: {palette["sidebar_secondary"]};
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel#sidebarConnectivityLabel[online="true"] {{
        color: {palette["success"]};
    }}
    QLabel#sidebarConnectivityLabel[online="false"] {{
        color: {palette["warning"]};
    }}
    QLabel#sidebarSyncMeta {{
        color: {palette["sidebar_muted"]};
        font-size: 10px;
    }}
    QLabel#sidebarPendingBadge {{
        color: {palette["sidebar_secondary"]};
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel#sidebarPendingBadge[hasPending="true"] {{
        color: {palette["warning"]};
    }}
    QProgressBar#sidebarSyncProgress {{
        background-color: {palette["sidebar_segment"]};
        border: none;
        border-radius: 3px;
        max-height: 5px;
    }}
    QProgressBar#sidebarSyncProgress::chunk {{
        background-color: {palette["accent"]};
        border-radius: 3px;
    }}
    QPushButton#sidebarSyncNowButton {{
        background-color: {palette["accent"]};
        color: {button_text};
        border: 1px solid {palette["accent_hover"]};
        border-radius: 8px;
        padding: 4px 10px;
        min-height: 22px;
        font-size: 11px;
        font-weight: 700;
    }}
    QPushButton#sidebarSyncNowButton:hover {{
        background-color: {palette["accent_hover"]};
    }}
    QPushButton#sidebarSyncNowButton:disabled {{
        background-color: {palette["sidebar_hover"]};
        color: {palette["sidebar_muted"]};
        border: 1px solid {palette["sidebar_border"]};
    }}
    QPushButton#sidebarSyncModeBtn {{
        background: transparent;
        color: {palette["sidebar_muted"]};
        border: none;
        border-radius: 6px;
        padding: 0px 6px;
        min-height: 24px;
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 0.3px;
    }}
    QPushButton#sidebarSyncModeBtn:hover {{
        color: {palette["sidebar_text"]};
    }}
    QPushButton#sidebarSyncModeBtn[active="true"] {{
        background: transparent;
        color: {button_text};
    }}
    QPushButton#sidebarAccountButton {{
        background-color: {palette["sidebar_card"]};
        color: {palette["sidebar_secondary"]};
        border: 1px solid {palette["sidebar_border"]};
        border-radius: 9px;
        padding: 6px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QPushButton#sidebarAccountButton:hover {{
        background-color: {palette["accent_soft"]};
        color: {palette["sidebar_text"]};
        border-color: {palette["accent_border"]};
    }}
    QPushButton#sidebarLogoutButton {{
        background-color: {_rgba(palette["danger"], 32)};
        color: {palette["danger"]};
        border: 1px solid {_rgba(palette["danger"], 96)};
        border-radius: 9px;
        padding: 6px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QPushButton#sidebarLogoutButton:hover {{
        background-color: {_rgba(palette["danger"], 64)};
        color: {palette["sidebar_text"]};
        border-color: {palette["danger"]};
    }}
    QLabel#sidebarFooter {{
        color: {palette["sidebar_muted"]};
        font-size: 9px;
        letter-spacing: 1.0px;
        padding-top: 4px;
    }}
    QFrame#sidebarSeparator {{
        border: none;
        border-top: 1px solid {palette["sidebar_border"]};
        margin: 2px 4px;
    }}
    QPushButton#navButton {{
        background: transparent;
        color: {palette["sidebar_secondary"]};
        border: none;
        border-radius: 10px;
        text-align: left;
        padding: 8px 12px 8px 36px;
        font-weight: 600;
        font-size: 13px;
    }}
    QPushButton#navButton:hover {{
        background: transparent;
        color: {palette["sidebar_text"]};
    }}
    QPushButton#navButton[active="true"] {{
        background: transparent;
        color: {palette["sidebar_text"]};
        font-weight: 700;
    }}
    QPushButton#quickJumpButton {{
        background-color: {palette["sidebar_card"]};
        color: {palette["sidebar_secondary"]};
        border: 1px solid {palette["sidebar_border"]};
        border-radius: 10px;
        text-align: left;
        padding: 8px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#quickJumpButton:hover {{
        background-color: {palette["accent_soft"]};
        color: {palette["sidebar_text"]};
        border: 1px solid {palette["accent_border"]};
    }}
    QLabel#pageTitle, QLabel#dashboardTitle {{
        color: {palette["text"]};
        font-size: 26px;
        font-weight: 700;
    }}
    QLabel#pageSubtitle, QLabel#dashboardSubtitle,
    QLabel#dashboardSecondary, QLabel#dashboardMuted {{
        color: {palette["secondary"]};
        font-size: 12px;
    }}
    QLabel#dashboardSectionTitle {{
        color: {palette["text"]};
        font-size: 16px;
        font-weight: 700;
    }}
    QLabel#metricTitle {{
        color: {palette["secondary"]};
        font-size: 11px;
        font-weight: 700;
    }}
    QLabel#metricValue, QLabel#dashboardMetricValue {{
        color: {palette["accent"]};
        font-size: 26px;
        font-weight: 700;
    }}
    QLabel#metricSubtitle {{
        color: {palette["secondary"]};
        font-size: 11px;
    }}
    QLabel#dashboardCountValue {{
        color: {palette["text"]};
        font-size: 24px;
        font-weight: 700;
    }}
    QFrame#metricCard, QFrame#analyticsMetricCard,
    QFrame#dashboardSection, QFrame#recentActivityCard,
    QFrame#orderStatusCard, QFrame#dashboardAlert {{
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 14px;
    }}
    QFrame#metricCard {{ border-top: 3px solid {palette["accent"]}; }}
    QLabel#dashboardAlertTitle, QLabel#dashboardAlertCount {{
        color: {palette["accent"]};
        font-weight: 700;
    }}
    QLabel#dashboardAlertCount {{
        background-color: {palette["surface"]};
        border: 1px solid {palette["border"]};
        border-radius: 8px;
        padding: 5px 9px;
    }}
    QLabel#dashboardStatus, QLabel#accentSummary,
    QLabel#analyticsSummary, QLabel#reportSummary, QLabel#salesTotal {{
        color: {palette["accent"]};
        background-color: {palette["accent_soft"]};
        border: 1px solid {palette["accent_border"]};
        border-radius: 10px;
        padding: 9px 12px;
        font-weight: 700;
    }}
    QLabel#analyticsMetricTitle {{ color: {palette["secondary"]}; font-size: 11px; }}
    QLabel#analyticsMetricValue {{
        color: {palette["accent"]};
        font-size: 20px;
        font-weight: 700;
    }}
    QLabel#dashboardDate {{
        color: {palette["secondary"]};
        background-color: {palette["panel"]};
        border: 1px solid {palette["border"]};
        border-radius: 10px;
        padding: 8px 14px;
        font-weight: 600;
        font-size: 12px;
    }}
    QLabel#dashboardLegend {{ font-size: 13px; font-weight: 600; }}
    QFrame#activityItem {{
        background-color: {palette["surface"]};
        border: 1px solid {palette["border"]};
        border-radius: 10px;
    }}
    QLabel#activityIcon {{
        color: {button_text};
        background-color: {palette["accent"]};
        border-radius: 14px;
        font-weight: 700;
    }}
    QLabel#activityTitle {{ color: {palette["text"]}; font-weight: 700; font-size: 12px; }}
    QLabel#activityDescription {{ color: {palette["secondary"]}; font-size: 11px; }}
    QLabel#dashboardError {{
        color: {error_fg};
        background-color: {error_bg};
        border-radius: 8px;
        padding: 10px;
    }}
    QPushButton {{
        background-color: {palette["accent"]};
        color: {button_text};
        border: none;
        border-radius: 10px;
        padding: {padding};
        font-weight: 600;
    }}
    QPushButton:hover {{ background-color: {palette["accent_hover"]}; }}
    QPushButton#navButton {{ background: transparent; }}
    QPushButton#navButton:hover {{
        background: transparent;
        color: {palette["sidebar_text"]};
    }}
    QPushButton#navButton[active="true"] {{
        background: transparent;
        color: {palette["sidebar_text"]};
    }}
    QPushButton#addToCartButton {{ background-color: {palette["accent"]}; }}
    QPushButton#primaryAction {{
        background-color: {palette["accent"]};
        color: {button_text};
        border: 1px solid {palette["accent_hover"]};
        font-weight: 700;
    }}
    QPushButton#primaryAction:hover {{ background-color: {palette["accent_hover"]}; }}
    QPushButton#secondaryAction {{
        background-color: {palette["header"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
    }}
    QPushButton#secondaryAction:hover {{
        border-color: {palette["accent_border"]};
    }}
    QPushButton#dangerAction {{
        background-color: {_rgba(palette["danger"], 28)};
        color: {palette["danger"]};
        border: 1px solid {_rgba(palette["danger"], 110)};
        font-weight: 600;
    }}
    QPushButton#dangerAction:hover {{
        background-color: {_rgba(palette["danger"], 58)};
        border-color: {palette["danger"]};
    }}
    QPushButton:disabled {{ background-color: {palette["border"]}; color: {palette["muted"]}; }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QDateTimeEdit, QTextEdit, QPlainTextEdit {{
        background-color: {palette["surface"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
        border-radius: 9px;
        padding: {padding};
        selection-background-color: {palette["selection"]};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
    QDoubleSpinBox:focus, QDateEdit:focus, QDateTimeEdit:focus,
    QTextEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {palette["accent"]}; }}
    QComboBox QAbstractItemView {{
        background-color: {palette["panel"]};
        color: {palette["text"]};
        selection-background-color: {palette["accent_pill"]};
        border: 1px solid {palette["border"]};
        border-radius: 8px;
    }}
    QCheckBox {{ color: {palette["text"]}; spacing: 8px; font-size: 12px; }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 5px;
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
        border-radius: 12px;
        gridline-color: transparent;
    }}
    QTableWidget::item {{ padding: 8px 10px; border: none; }}
    QTableWidget::item:selected {{
        background-color: {palette["accent_pill"]};
        color: {palette["text"]};
    }}
    QHeaderView::section {{
        background-color: {palette["header"]};
        color: {palette["secondary"]};
        padding: 9px 10px;
        border: none;
        font-weight: 700;
        font-size: 11px;
    }}
    QScrollBar:vertical {{
        width: 8px;
        background: transparent;
        margin: 4px 1px;
    }}
    QScrollBar::handle:vertical {{
        background: {palette["border"]};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {palette["muted"]}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
    QScrollBar:horizontal {{
        height: 8px;
        background: transparent;
        margin: 1px 4px;
    }}
    QScrollBar::handle:horizontal {{
        background: {palette["border"]};
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}
    QToolTip, QDialog, QMessageBox {{
        background-color: {palette["dialog"]};
        color: {palette["text"]};
        border: 1px solid {palette["border"]};
    }}
    QCalendarWidget QWidget {{
        background-color: {palette["panel"]};
        color: {palette["text"]};
        alternate-background-color: {palette["surface"]};
    }}
    QStatusBar {{ background: {palette["background"]}; color: {palette["muted"]}; font-size: 11px; }}
    QPushButton#segmentedTabButton {{
        background: transparent;
        border: none;
        color: {palette["secondary"]};
        padding: 7px 14px;
        border-radius: 8px;
        font-weight: 600;
        font-size: 12px;
    }}
    QPushButton#segmentedTabButton:hover {{
        color: {palette["text"]};
    }}
    QPushButton#segmentedTabButton[active="true"] {{
        background: transparent;
        color: {palette["accent"]};
        font-weight: 700;
    }}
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
