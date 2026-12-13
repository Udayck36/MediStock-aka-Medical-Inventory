
# ==========================================
# MediStock - Main Application Window
# ==========================================

import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QStackedWidget,
    QMessageBox,
)

from ui.styles import APP_STYLE

from services.medicine_service import MedicineService
from services.inventory_service import InventoryService
from services.sales_service import SalesService
from services.credit_service import CreditService
from services.alert_service import AlertService
from services.expiry_service import ExpiryService
from services.restock_service import RestockService

from services.mode_manager import (
    get_current_mode,
    OFFLINE_MODE,
)


class MainWindow(QMainWindow):
    """Main MediStock application window."""

    def __init__(self):
        super().__init__()

        self.setWindowTitle("MediStock - Medical Inventory Management")
        self.setMinimumSize(1100, 700)
        self.resize(1350, 850)

        # Initialize backend services
        self.medicine_service = MedicineService()
        self.inventory_service = InventoryService()
        self.sales_service = SalesService()
        self.credit_service = CreditService()
        self.alert_service = AlertService()
        self.expiry_service = ExpiryService()
        self.restock_service = RestockService()

        self.pages = {}
        self.navigation_buttons = {}

        self._build_interface()
        self.show_page("Dashboard")
        self.update_mode_indicator()

    def _build_interface(self):
        """Build the main application layout."""

        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar
        self.sidebar = self._create_sidebar()
        main_layout.addWidget(self.sidebar)

        # Main content area
        content_container = QWidget()
        content_layout = QVBoxLayout(content_container)
        content_layout.setContentsMargins(25, 20, 25, 20)
        content_layout.setSpacing(18)

        # Header
        header = self._create_header()
        content_layout.addWidget(header)

        # Page stack
        self.page_stack = QStackedWidget()
        content_layout.addWidget(self.page_stack)

        main_layout.addWidget(content_container, 1)

    def _create_sidebar(self):
        """Create sidebar navigation."""

        sidebar = QFrame()
        sidebar.setFixedWidth(235)
        sidebar.setStyleSheet("""
            QFrame {
                background-color: #172554;
                border: none;
            }
            QLabel {
                color: white;
            }
            QPushButton {
                background-color: transparent;
                color: #CBD5E1;
                text-align: left;
                padding: 13px 16px;
                border-radius: 7px;
                font-size: 14px;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #1E40AF;
                color: white;
            }
            QPushButton:checked {
                background-color: #2563EB;
                color: white;
                font-weight: 600;
            }
        """)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(15, 25, 15, 20)
        layout.setSpacing(9)

        # Application branding
        brand = QLabel("MediStock")
        brand.setStyleSheet("""
            font-size: 25px;
            font-weight: bold;
            color: white;
            padding: 8px;
        """)
        layout.addWidget(brand)

        subtitle = QLabel("Medical Inventory System")
        subtitle.setStyleSheet("""
            color: #93C5FD;
            font-size: 11px;
            padding-left: 9px;
            padding-bottom: 20px;
        """)
        layout.addWidget(subtitle)

        # Navigation
        navigation_items = [
            ("Dashboard", "Dashboard"),
            ("Inventory", "Inventory"),
            ("Medicines", "Medicines"),
            ("Sales", "Sales"),
            ("Credit Management", "Credit"),
            ("Alerts", "Alerts"),
            ("Reports", "Reports"),
            ("Settings", "Settings"),
        ]

        for label, page_name in navigation_items:
            button = QPushButton(label)
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, name=page_name: self.show_page(name)
            )

            self.navigation_buttons[page_name] = button
            layout.addWidget(button)

        layout.addStretch()

        footer = QLabel("MediStock v1.0")
        footer.setStyleSheet("""
            color: #94A3B8;
            font-size: 11px;
            padding: 8px;
        """)
        layout.addWidget(footer)

        return sidebar

    def _create_header(self):
        """Create top header."""

        header = QFrame()
        header.setStyleSheet("""
            QFrame {
                background-color: white;
                border-radius: 10px;
            }
        """)

        layout = QHBoxLayout(header)
        layout.setContentsMargins(18, 12, 18, 12)

        self.page_title = QLabel("Dashboard")
        self.page_title.setStyleSheet("""
            font-size: 22px;
            font-weight: bold;
            color: #0F172A;
        """)

        layout.addWidget(self.page_title)
        layout.addStretch()

        self.mode_label = QLabel("OFFLINE MODE")
        self.mode_label.setStyleSheet("""
            background-color: #DCFCE7;
            color: #166534;
            border-radius: 6px;
            padding: 8px 12px;
            font-weight: bold;
            font-size: 11px;
        """)

        layout.addWidget(self.mode_label)

        return header

    def _create_placeholder_page(self, page_name):
        """Create a temporary page until its screen is implemented."""

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignCenter)

        title = QLabel(page_name)
        title.setStyleSheet("""
            font-size: 30px;
            font-weight: bold;
            color: #1E293B;
        """)

        description = QLabel(
            f"The {page_name} module will be implemented next."
        )
        description.setStyleSheet("""
            font-size: 15px;
            color: #64748B;
            padding: 10px;
        """)

        layout.addWidget(title)
        layout.addWidget(description)

        return page

    def show_page(self, page_name):
        """Navigate to the selected page."""

        if page_name not in self.pages:
            page = self._create_placeholder_page(page_name)
            self.pages[page_name] = page
            self.page_stack.addWidget(page)

        self.page_stack.setCurrentWidget(self.pages[page_name])
        self.page_title.setText(page_name)

        for name, button in self.navigation_buttons.items():
            button.setChecked(name == page_name)

    def update_mode_indicator(self):
        """Display the currently selected application mode."""

        mode = get_current_mode()

        if mode == OFFLINE_MODE:
            self.mode_label.setText("OFFLINE MODE")
            self.mode_label.setStyleSheet("""
                background-color: #DCFCE7;
                color: #166534;
                border-radius: 6px;
                padding: 8px 12px;
                font-weight: bold;
                font-size: 11px;
            """)
        else:
            self.mode_label.setText("ONLINE MODE")
            self.mode_label.setStyleSheet("""
                background-color: #DBEAFE;
                color: #1E40AF;
                border-radius: 6px;
                padding: 8px 12px;
                font-weight: bold;
                font-size: 11px;
            """)


def main():
    """Application entry point."""

    app = QApplication(sys.argv)
    app.setApplicationName("MediStock")
    app.setStyleSheet(APP_STYLE)

    window = MainWindow()
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()

