
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QFrame,
    QPushButton,
    QLineEdit,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
)


class InventoryPage(QWidget):

    def __init__(self):
        super().__init__()
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(35, 30, 35, 30)
        main_layout.setSpacing(20)

        # Page heading
        title = QLabel("Inventory Management")
        title.setStyleSheet("""
            color: #F5F7FA;
            font-size: 30px;
            font-weight: bold;
        """)

        subtitle = QLabel(
            "Manage medicines, batches, stock and expiry dates."
        )
        subtitle.setStyleSheet(
            "color: #A0A4AE; font-size: 14px;"
        )

        main_layout.addWidget(title)
        main_layout.addWidget(subtitle)

        # Summary cards
        cards_layout = QGridLayout()
        cards_layout.setSpacing(15)

        cards = [
            ("TOTAL MEDICINES", "1,248", "#39FF14"),
            ("TOTAL BATCHES", "2,460", "#00D9FF"),
            ("LOW STOCK", "18", "#FFFF00"),
            ("EXPIRING SOON", "7", "#BF00FF"),
        ]

        for index, (heading, value, accent) in enumerate(cards):

            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{
                    background-color: #1B1F27;
                    border: 1px solid #303642;
                    border-top: 3px solid {accent};
                    border-radius: 12px;
                }}
            """)

            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(18, 15, 18, 15)

            heading_label = QLabel(heading)
            heading_label.setStyleSheet(
                "color: #A0A4AE; font-size: 12px; border: none;"
            )

            value_label = QLabel(value)
            value_label.setStyleSheet(
                f"color: {accent}; font-size: 28px; "
                "font-weight: bold; border: none;"
            )

            card_layout.addWidget(heading_label)
            card_layout.addWidget(value_label)

            cards_layout.addWidget(card, 0, index)

        main_layout.addLayout(cards_layout)

        # Search and filters
        toolbar = QHBoxLayout()
        toolbar.setSpacing(12)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search medicine name..."
        )
        self.search_input.setMinimumHeight(42)

        self.category_filter = QComboBox()
        self.category_filter.addItems([
            "All Categories",
            "Tablet",
            "Capsule",
            "Syrup",
            "Injection",
            "Other",
        ])
        self.category_filter.setMinimumHeight(42)

        self.stock_filter = QComboBox()
        self.stock_filter.addItems([
            "All Stock",
            "In Stock",
            "Low Stock",
            "Out of Stock",
        ])
        self.stock_filter.setMinimumHeight(42)

        add_button = QPushButton("+ Add Medicine")
        add_button.setMinimumHeight(42)
        add_button.setStyleSheet("""
            QPushButton {
                background-color: #39FF14;
                color: #111318;
                border-radius: 8px;
                padding: 0 18px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #75FF5C;
            }
        """)

        toolbar.addWidget(self.search_input, 3)
        toolbar.addWidget(self.category_filter, 1)
        toolbar.addWidget(self.stock_filter, 1)
        toolbar.addWidget(add_button)

        main_layout.addLayout(toolbar)

        # Inventory table
        self.inventory_table = QTableWidget()

        self.inventory_table.setColumnCount(7)
        self.inventory_table.setHorizontalHeaderLabels([
            "Medicine ID",
            "Medicine Name",
            "Category",
            "Manufacturer",
            "Total Stock",
            "Batches",
            "Status",
        ])

        sample_data = [
            ("MED001", "Paracetamol 500mg", "Tablet", "ABC Pharma", "450", "3", "In Stock"),
            ("MED002", "Amoxicillin 250mg", "Capsule", "MediCare", "18", "2", "Low Stock"),
            ("MED003", "Cetirizine 10mg", "Tablet", "HealthPlus", "0", "0", "Out of Stock"),
            ("MED004", "Vitamin C", "Tablet", "NutriLife", "250", "2", "In Stock"),
            ("MED005", "Cough Syrup", "Syrup", "ABC Pharma", "35", "1", "In Stock"),
        ]

        self.inventory_table.setRowCount(len(sample_data))

        for row, medicine in enumerate(sample_data):
            for column, value in enumerate(medicine):

                item = QTableWidgetItem(value)
                item.setFlags(
                    Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsEnabled
                )

                if column == 6:
                    if value == "In Stock":
                        item.setForeground(Qt.GlobalColor.green)
                    elif value == "Low Stock":
                        item.setForeground(Qt.GlobalColor.yellow)
                    else:
                        item.setForeground(Qt.GlobalColor.red)

                self.inventory_table.setItem(row, column, item)

        self.inventory_table.setMinimumHeight(300)
        vertical_header = self.inventory_table.verticalHeader()
        if vertical_header is not None:
            vertical_header.setVisible(False)
        horizontal_header = self.inventory_table.horizontalHeader()
        if horizontal_header is not None:
            horizontal_header.setSectionResizeMode(
                QHeaderView.Stretch
            )
        self.inventory_table.setAlternatingRowColors(True)
        self.inventory_table.setShowGrid(False)

        self.inventory_table.setStyleSheet("""
            QTableWidget {
                background-color: #1B1F27;
                alternate-background-color: #202630;
                color: #F5F7FA;
                border: 1px solid #303642;
                border-radius: 10px;
                font-size: 12px;
            }
            QTableWidget::item {
                padding: 9px;
                border: none;
            }
            QHeaderView::section {
                background-color: #252B35;
                color: #A0A4AE;
                padding: 12px 8px;
                border: none;
                font-weight: bold;
            }
        """)

        for row in range(len(sample_data)):
            self.inventory_table.setRowHeight(row, 42)

        main_layout.addWidget(self.inventory_table)
        main_layout.addStretch()
