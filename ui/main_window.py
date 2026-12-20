from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config.constants import APP_ICON_PATH
from ui.components.cursor_glow import CursorGlow
from ui.components.sidebar import Sidebar
from ui.pages.backend_pages import (
    AnalyticsPage,
    CreditPage,
    CustomerPage,
    InventoryPage,
    ReportsPage,
    SalesPage,
    SettingsPage,
)
from ui.pages.dashboard_page import DashboardPage


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MediStock - Medical Inventory Management")
        self.setWindowIcon(QIcon(str(APP_ICON_PATH)))
        self.setMinimumSize(980, 680)
        self.resize(1280, 820)

        container = QWidget()
        container.setObjectName("appContainer")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar()
        self.sidebar.navigation_requested.connect(self.switch_page)
        layout.addWidget(self.sidebar)

        content = QWidget()
        content.setObjectName("contentContainer")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 10)
        self.page_stack = QStackedWidget()
        content_layout.addWidget(self.page_stack)
        layout.addWidget(content, 1)
        self.content_container = content
        self.setCentralWidget(container)
        self.cursor_glow = CursorGlow(self)

        self.pages = {
            "dashboard": DashboardPage(),
            "inventory": InventoryPage(),
            "sales": SalesPage(),
            "customers": CustomerPage(),
            "credit": CreditPage(),
            "analytics": AnalyticsPage(),
            "reports": ReportsPage(),
            "settings": SettingsPage(),
        }
        for page in self.pages.values():
            self.page_stack.addWidget(page)
        self.pages["sales"].inventory_requested.connect(
            lambda: self.switch_page("inventory")
        )
        self.current_page = None
        self.switch_page("dashboard")
        self.statusBar().showMessage("MediStock is ready")

    def switch_page(self, page_name):
        page = self.pages.get(page_name)
        if page is None:
            return

        self.page_stack.setCurrentWidget(page)
        self.sidebar.set_active_page(page_name)
        self.content_container.setProperty(
            "inventoryMode", page_name == "inventory"
        )
        self.content_container.style().unpolish(self.content_container)
        self.content_container.style().polish(self.content_container)
        self.current_page = page_name

        refresh = getattr(page, "refresh", None)
        try:
            if callable(refresh):
                refresh()
            elif page_name == "sales":
                page.refresh_sources()
        except Exception as error:
            page.error(page, error)

        self.statusBar().showMessage(f"MediStock | {page_name.title()}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "cursor_glow"):
            self.cursor_glow.setGeometry(self.rect())
            self.cursor_glow.raise_()
