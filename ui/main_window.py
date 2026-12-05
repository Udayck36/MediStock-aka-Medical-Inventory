
from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QLabel,
    QVBoxLayout
)
from PyQt5.QtCore import Qt


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("MediStock - Medical Inventory Management")
        self.setMinimumSize(900, 600)

        self.init_ui()

    def init_ui(self):
        # Central widget
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)

        # Main layout
        self.main_layout = QVBoxLayout()
        self.central_widget.setLayout(self.main_layout)

        # Application title
        self.title_label = QLabel("MediStock")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet("""
            font-size: 32px;
            font-weight: bold;
            color: #2563eb;
        """)

        # Welcome message
        self.welcome_label = QLabel(
            "Medical Inventory Management System"
        )
        self.welcome_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.welcome_label.setStyleSheet("""
            font-size: 16px;
            color: #64748b;
        """)

        # Add widgets
        self.main_layout.addStretch()
        self.main_layout.addWidget(self.title_label)
        self.main_layout.addWidget(self.welcome_label)
        self.main_layout.addStretch()

        # Status bar
        status_bar = self.statusBar()
        if status_bar is not None:
            status_bar.showMessage("MediStock is ready")
