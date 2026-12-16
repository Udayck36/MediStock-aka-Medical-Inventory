
from PyQt5.QtCore import Qt, pyqtSignal, QPropertyAnimation, QEasingCurve
from PyQt5.QtWidgets import (
    QApplication,
    QWidget,
    QPushButton,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QFrame,
    QGraphicsDropShadowEffect
)
from PyQt5.QtGui import QColor, QIcon
from config.constants import APP_ICON_PATH


class NavigationButton(QPushButton):
    """Custom navigation button with smooth neon glow animation."""

    def __init__(self, text, page_name, parent=None):
        super().__init__(text, parent)

        self.page_name = page_name
        self.is_active = False

        self.setObjectName("navButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(46)
        self.setCheckable(True)

        self.shadow = QGraphicsDropShadowEffect(self)
        self.shadow.setOffset(0, 0)
        self.shadow.setColor(QColor("#A6C8B2"))
        self.shadow.setBlurRadius(0)

        self.setGraphicsEffect(self.shadow)

        self.glow_animation = QPropertyAnimation(
            self.shadow, b"blurRadius", self
        )
        self.glow_animation.setDuration(220)
        self.glow_animation.setEasingCurve(
            QEasingCurve.OutCubic
        )

    def set_active(self, active):
        self.is_active = active
        self.setChecked(active)

        self.setProperty("active", active)

        style = self.style()
        if style is not None:
            style.unpolish(self)
            style.polish(self)
        self.update()

        self.animate_glow(15 if active else 0)

    def animate_glow(self, target):
        self.glow_animation.stop()
        self.glow_animation.setStartValue(
            self.shadow.blurRadius()
        )
        self.glow_animation.setEndValue(target)
        self.glow_animation.start()

    def enterEvent(self, event):
        if not self.is_active:
            self.animate_glow(9)

        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.is_active:
            self.animate_glow(0)

        super().leaveEvent(event)


class Sidebar(QWidget):
    """MediStock main navigation sidebar."""

    navigation_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setObjectName("sidebar")
        self.setFixedWidth(238)

        self.buttons = {}

        self.init_ui()
        application = QApplication.instance()
        density = application.property("medistock_density") if application else "comfortable"
        self.set_density(density or "comfortable")
        accent = application.property("medistock_accent") if application else "#A6C8B2"
        self.set_accent(accent or "#A6C8B2")

    def init_ui(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(16, 24, 16, 18)
        self.main_layout.setSpacing(10)

        # Application branding
        self.create_brand_section()

        # Separator
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setObjectName("sidebarSeparator")
        self.main_layout.addWidget(separator)

        # Navigation heading
        navigation_label = QLabel("WORKSPACE")
        navigation_label.setObjectName("sidebarSectionLabel")
        self.main_layout.addWidget(navigation_label)

        # Navigation items
        navigation_items = [
            ("▦   Dashboard", "dashboard"),
            ("▤   Inventory", "inventory"),
            ("↗   Sales", "sales"),
            ("◎   Customers", "customers"),
            ("◷   Credit Management", "credit"),
            ("◉   Analytics", "analytics"),
            ("▧   Reports", "reports"),
        ]

        for text, page_name in navigation_items:
            self.add_navigation_button(text, page_name)

        self.main_layout.addStretch()

        # Bottom separator
        bottom_separator = QFrame()
        bottom_separator.setFrameShape(QFrame.Shape.HLine)
        bottom_separator.setObjectName("sidebarSeparator")
        self.main_layout.addWidget(bottom_separator)

        # Settings navigation
        self.add_navigation_button(
            "⚙   Settings", "settings"
        )

        # Footer
        footer = QLabel("MEDICAL INVENTORY SYSTEM")
        footer.setObjectName("sidebarFooter")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.main_layout.addWidget(footer)

    def create_brand_section(self):
        brand_layout = QHBoxLayout()
        brand_layout.setSpacing(10)

        brand_icon = QLabel()
        brand_icon.setObjectName("brandIcon")
        brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_icon.setFixedSize(42, 42)
        icon = QIcon(str(APP_ICON_PATH))
        icon_pixmap = icon.pixmap(32, 32)
        if icon_pixmap.isNull():
            brand_icon.setText("M")
        else:
            brand_icon.setPixmap(icon_pixmap)

        brand_text_layout = QVBoxLayout()
        brand_text_layout.setSpacing(1)

        brand_name = QLabel("MediStock")
        brand_name.setObjectName("brandName")

        brand_subtitle = QLabel("SMART INVENTORY")
        brand_subtitle.setObjectName("brandSubtitle")

        brand_text_layout.addWidget(brand_name)
        brand_text_layout.addWidget(brand_subtitle)

        brand_layout.addWidget(brand_icon)
        brand_layout.addLayout(brand_text_layout)
        brand_layout.addStretch()

        self.main_layout.addLayout(brand_layout)

    def add_navigation_button(self, text, page_name):
        button = NavigationButton(text, page_name)

        button.setObjectName("navButton")

        button.clicked.connect(
            lambda checked=False, name=page_name:
            self.navigation_requested.emit(name)
        )

        self.buttons[page_name] = button
        self.main_layout.addWidget(button)

    def set_active_page(self, page_name):
        """Highlight the currently selected navigation item."""

        for name, button in self.buttons.items():
            button.set_active(name == page_name)

    def set_density(self, density):
        height = 38 if density == "compact" else 46
        spacing = 7 if density == "compact" else 10
        for button in self.buttons.values():
            button.setFixedHeight(height)
        self.main_layout.setSpacing(spacing)

    def set_accent(self, color):
        for button in self.buttons.values():
            button.shadow.setColor(QColor(color))
