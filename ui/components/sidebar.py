from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config.constants import APP_ICON_PATH


class Sidebar(QWidget):
    navigation_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(218)
        self.buttons = {}

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(14, 20, 14, 16)
        self.main_layout.setSpacing(6)

        brand = QHBoxLayout()
        icon = QLabel()
        icon.setObjectName("brandIcon")
        icon.setFixedSize(38, 38)
        icon.setAlignment(Qt.AlignCenter)
        pixmap = QIcon(str(APP_ICON_PATH)).pixmap(28, 28)
        if pixmap.isNull():
            icon.setText("M")
        else:
            icon.setPixmap(pixmap)
        name = QLabel("MediStock")
        name.setObjectName("brandName")
        brand.addWidget(icon)
        brand.addWidget(name)
        brand.addStretch()
        self.main_layout.addLayout(brand)
        self.main_layout.addSpacing(20)

        section = QLabel("WORKSPACE")
        section.setObjectName("sidebarSectionLabel")
        self.main_layout.addWidget(section)

        items = [
            ("▦   Dashboard", "dashboard"),
            ("▤   Inventory", "inventory"),
            ("↗   Sales", "sales"),
            ("◎   Customers", "customers"),
            ("◷   Credit", "credit"),
            ("◉   Analytics", "analytics"),
            ("▧   Reports", "reports"),
        ]
        for label, page_name in items:
            self.add_navigation_button(label, page_name)

        self.main_layout.addStretch()
        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setObjectName("sidebarSeparator")
        self.main_layout.addWidget(separator)
        self.add_navigation_button("⚙   Settings", "settings")

        footer = QLabel("MEDICAL INVENTORY")
        footer.setObjectName("sidebarFooter")
        footer.setAlignment(Qt.AlignCenter)
        self.main_layout.addWidget(footer)

    def add_navigation_button(self, label, page_name):
        button = QPushButton(label)
        button.setObjectName("navButton")
        button.setCursor(Qt.PointingHandCursor)
        button.setCheckable(True)
        button.clicked.connect(
            lambda checked=False, name=page_name:
            self.navigation_requested.emit(name)
        )
        self.buttons[page_name] = button
        self.main_layout.addWidget(button)

    def set_active_page(self, page_name):
        self.setProperty("inventoryMode", page_name == "inventory")
        self.style().unpolish(self)
        self.style().polish(self)
        for name, button in self.buttons.items():
            active = name == page_name
            button.setChecked(active)
            button.setProperty("active", active)
            button.style().unpolish(button)
            button.style().polish(button)

    def set_density(self, density):
        button_height = 36 if density == "compact" else 42
        for button in self.buttons.values():
            button.setMinimumHeight(button_height)

    def set_accent(self, color):
        application = QApplication.instance()
        if application is not None:
            self.setStyleSheet(
                f"QPushButton#navButton[active='true'] {{ border-left: 3px solid {color}; }}"
            )
