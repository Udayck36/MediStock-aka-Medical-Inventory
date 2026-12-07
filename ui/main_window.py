import os
from PyQt5.QtGui import QPainter, QPixmap, QColor
from PyQt5.QtCore import Qt, QPropertyAnimation, QEasingCurve
from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QStackedWidget,
    QLabel,
    QGraphicsOpacityEffect
)

from ui.components.sidebar import Sidebar
from ui.pages.dashboard_page import DashboardPage

class PlaceholderPage(QWidget):
    """Temporary page displayed until individual screens are implemented."""

    def __init__(self, title, description):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 35, 40, 35)
        layout.setSpacing(15)

        title_label = QLabel(title)
        title_label.setStyleSheet("""
            font-size: 28px;
            font-weight: bold;
            color: #39FF14;
        """)

        description_label = QLabel(description)
        description_label.setStyleSheet("""
            font-size: 13px;
            color: #A0A4AE;
        """)

        layout.addWidget(title_label)
        layout.addWidget(description_label)
        layout.addStretch()


class AppBackgroundWidget(QWidget):
    """Global MediStock background image."""

    def __init__(self):
        super().__init__()

        project_root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )

        image_path = os.path.join(
            project_root,
            "assets",
            "images",
            "medistock_background.webp"
        )

        self.background_image = QPixmap(image_path)

    def paintEvent(self, event):
        _ = event
        painter = QPainter(self)

        painter.fillRect(self.rect(), QColor("#111318"))

        if not self.background_image.isNull():
            painter.setOpacity(0.09)

            scaled_image = self.background_image.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation
            )

            x = (self.width() - scaled_image.width()) // 2
            y = (self.height() - scaled_image.height()) // 2

            painter.drawPixmap(x, y, scaled_image)

        painter.end()

class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("MediStock - Medical Inventory Management")
        self.setMinimumSize(1100, 700)
        self.resize(1400, 850)

        self.pages = {}
        self.current_page = None
        self.animation = None

        self.init_ui()

    def init_ui(self):
        central_widget = AppBackgroundWidget()
        self.setCentralWidget(central_widget)

        self.main_layout = QHBoxLayout(central_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        # Sidebar
        self.sidebar = Sidebar()
        self.sidebar.navigation_requested.connect(
            self.switch_page
        )

        self.main_layout.addWidget(self.sidebar)

        # Main content area
        self.content_container = QWidget()
        self.content_layout = QVBoxLayout(
            self.content_container
        )
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(0)

        self.page_stack = QStackedWidget()
        self.content_layout.addWidget(self.page_stack)

        self.main_layout.addWidget(
            self.content_container,
            stretch=1
        )

        # Create temporary pages
        self.create_pages()

        # Show initial page
        self.switch_page("dashboard")

        status_bar = self.statusBar()
        if status_bar is not None:
            status_bar.showMessage(
                "MediStock is ready"
            )

    def create_pages(self):
        page_information = {
            "inventory": (
                "Inventory",
                "Manage medicines, batches and stock."
            ),
            "sales": (
                "Sales",
                "Manage sales and transaction history."
            ),
            "credit": (
                "Credit Management",
                "Track customer balances and payments."
            ),
            "analytics": (
                "Analytics",
                "Understand your inventory and business performance."
            ),
            "reports": (
                "Reports",
                "Generate and review business reports."
            ),
            "settings": (
                "Settings",
                "Configure your MediStock application."
            )
        }

        # Actual Dashboard
        self.pages["dashboard"] = DashboardPage()
        self.page_stack.addWidget(self.pages["dashboard"])

        # Temporary pages for remaining modules
        for page_name, information in page_information.items():
            page = PlaceholderPage(*information)

            self.pages[page_name] = page
            self.page_stack.addWidget(page)
    def switch_page(self, page_name):
        if page_name not in self.pages:
            return

        if page_name == self.current_page:
            return

        page = self.pages[page_name]

        self.page_stack.setCurrentWidget(page)
        self.sidebar.set_active_page(page_name)

        self.current_page = page_name

        # Smooth opacity transition
        opacity_effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(opacity_effect)

        if self.animation is not None:
            self.animation.stop()
        self.animation = QPropertyAnimation(
            opacity_effect,
            b"opacity",
            self
        )

        self.animation.setDuration(450)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setEasingCurve(
            QEasingCurve.OutCubic
        )

        self.animation.start()

        status_bar = self.statusBar()
        if status_bar is not None:
            status_bar.showMessage(
                f"MediStock | {page_name.title()}"
            )
