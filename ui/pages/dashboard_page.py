from PyQt5.QtCore import (
    Qt,
    QVariantAnimation,
    QEasingCurve
)

from PyQt5.QtGui import (
    QPainter,
    QColor,
    QPen,
    QPainterPath,
    QLinearGradient
)

from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QFrame,
    QScrollArea,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem
)


class MetricCard(QFrame):
    """Reusable dashboard statistic card."""

    def __init__(self, title, value, subtitle, accent):
        super().__init__()

        self.setObjectName("metricCard")
        self.setMinimumHeight(145)

        self.setStyleSheet(f"""
            QFrame#metricCard {{
                background-color: #1B1F27;
                border: 1px solid #303642;
                border-radius: 14px;
                border-top: 3px solid {accent};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)

        title_label = QLabel(title)
        title_label.setStyleSheet(
            "color: #A0A4AE; font-size: 14px;"
        )

        value_label = QLabel(value)
        value_label.setStyleSheet(
            f"color: {accent}; font-size: 32px; font-weight: bold;"
        )

        subtitle_label = QLabel(subtitle)
        subtitle_label.setStyleSheet(
            "color: #69717F; font-size: 12px;"
        )

        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addWidget(subtitle_label)
        layout.addStretch()


class DashboardSection(QFrame):
    """Reusable dashboard content panel."""

    def __init__(self, title):
        super().__init__()

        self.setObjectName("dashboardSection")
        self.setStyleSheet("""
            QFrame#dashboardSection {
                background-color: #1B1F27;
                border: 1px solid #303642;
                border-radius: 14px;
            }
        """)

        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(20, 18, 20, 18)
        self.content_layout.setSpacing(14)

        heading = QLabel(title)
        heading.setStyleSheet("""
            color: #F5F7FA;
            font-size: 18px;
            font-weight: bold;
            border: none;
        """)

        self.content_layout.addWidget(heading)


class SalesChartWidget(QWidget):
    """Animated sales chart for the MediStock dashboard."""

    def __init__(self):
        super().__init__()

        self.setMinimumHeight(210)
        self.progress = 0.0

        self.sales_data = [8, 14, 11, 20, 17, 26, 23]
        self.days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

        self.animation = QVariantAnimation(self)
        self.animation.setDuration(1200)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setEasingCurve(QEasingCurve.OutCubic)

        self.animation.valueChanged.connect(self.update_progress)
        self.animation.start()

    def update_progress(self, value):
        self.progress = value
        self.update()

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        width = self.width()
        height = self.height()

        # Chart background
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#171A21"))
        painter.drawRoundedRect(
            0, 0, width, height, 12, 12
        )

        left = 48
        right = width - 18
        top = 20
        bottom = height - 45

        chart_width = right - left
        chart_height = bottom - top

        # Horizontal grid lines and Y-axis labels
        painter.setFont(self.font())

        for index, value in enumerate([30, 20, 10, 0]):

            y = top + (chart_height / 3) * index

            painter.setPen(QPen(QColor("#303642"), 1))
            painter.drawLine(
                int(left), int(y),
                int(right), int(y)
            )

            painter.setPen(QColor("#69717F"))
            painter.drawText(
                5,
                int(y - 7),
                36,
                15,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"₹{value}k"
            )

        # Calculate chart points
        points = []

        for index, value in enumerate(self.sales_data):

            x = left + (chart_width / 6) * index

            y = bottom - (
                value / 30
            ) * chart_height

            animated_y = bottom - (
                (bottom - y) * self.progress
            )

            points.append((x, animated_y))

        # Draw gradient-filled area
        area = QPainterPath()
        area.moveTo(points[0][0], bottom)

        for x, y in points:
            area.lineTo(x, y)

        area.lineTo(points[-1][0], bottom)
        area.closeSubpath()

        gradient = QLinearGradient(0, top, 0, bottom)
        gradient.setColorAt(0, QColor(57, 255, 20, 90))
        gradient.setColorAt(1, QColor(57, 255, 20, 0))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawPath(area)

        # Draw glowing green sales line
        line = QPainterPath()
        line.moveTo(points[0][0], points[0][1])

        for x, y in points[1:]:
            line.lineTo(x, y)

        painter.setPen(
            QPen(
                QColor("#39FF14"),
                3,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin
            )
        )

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(line)

        # Draw data points
        for x, y in points:

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#39FF14"))
            painter.drawEllipse(
                int(x - 4), int(y - 4), 8, 8
            )

            painter.setBrush(QColor("#171A21"))
            painter.drawEllipse(
                int(x - 2), int(y - 2), 4, 4
            )

        # X-axis day labels
        painter.setPen(QColor("#A0A4AE"))
        painter.setFont(self.font())

        for index, day in enumerate(self.days):

            x = left + (chart_width / 6) * index

            painter.drawText(
                int(x - 20),
                int(bottom + 8),
                40,
                20,
                Qt.AlignmentFlag.AlignCenter,
                day
            )

        painter.end()




class DashboardPage(QWidget):

    def __init__(self):
        super().__init__()

        self.init_ui()

    def init_ui(self):

        # Scrollable dashboard
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        content = QWidget()

        main_layout = QVBoxLayout(content)
        main_layout.setContentsMargins(35, 30, 35, 30)
        main_layout.setSpacing(24)

        # Dashboard heading
        header = QHBoxLayout()

        heading_layout = QVBoxLayout()
        heading_layout.setSpacing(5)

        title = QLabel("Dashboard")
        title.setStyleSheet("""
            color: #F5F7FA;
            font-size: 30px;
            font-weight: bold;
        """)

        subtitle = QLabel(
            "Here's what's happening with your inventory today."
        )
        subtitle.setStyleSheet(
            "color: #A0A4AE; font-size: 14px;"
        )

        heading_layout.addWidget(title)
        heading_layout.addWidget(subtitle)

        header.addLayout(heading_layout)
        header.addStretch()

        status = QLabel("● SYSTEM ONLINE")
        status.setStyleSheet("""
            color: #39FF14;
            background-color: #202B22;
            border: 1px solid #39FF14;
            border-radius: 9px;
            padding: 9px 13px;
            font-size: 10px;
            font-weight: bold;
        """)

        header.addWidget(status, alignment=Qt.AlignmentFlag.AlignTop)

        main_layout.addLayout(header)

        # Statistics cards
        metrics = QGridLayout()
        metrics.setSpacing(16)

        cards = [
            ("TOTAL MEDICINES", "1,248", "Registered medicines", "#39FF14"),
            ("AVAILABLE STOCK", "8,420", "Units across all batches", "#00D9FF"),
            ("LOW STOCK", "18", "Require restocking", "#FFFF00"),
            ("EXPIRED / EXPIRING", "12", "Need attention", "#BF00FF"),
        ]

        for index, data in enumerate(cards):
            metrics.addWidget(
                MetricCard(*data),
                0,
                index
            )

        main_layout.addLayout(metrics)

        # Sales and inventory panels
        panels = QHBoxLayout()
        panels.setSpacing(16)

        sales_section = DashboardSection("Sales Overview")

        sales_value = QLabel("₹ 24,850")
        sales_value.setStyleSheet("""
            color: #39FF14;
            font-size: 32px;
            font-weight: bold;
            border: none;
        """)

        sales_description = QLabel(
            "Today's sample revenue"
        )
        sales_description.setStyleSheet(
            "color: #A0A4AE; font-size: 13px; border: none;"
        )

        sales_chart = SalesChartWidget()

        sales_section.content_layout.addWidget(sales_value)
        sales_section.content_layout.addWidget(sales_description)
        sales_section.content_layout.addWidget(sales_chart)

        # Inventory alerts
        alerts_section = DashboardSection("Inventory Alerts")

        alert_items = [
            ("Low Stock", "Medicines need restocking", "18", "#FFFF00"),
            ("Expiring Soon", "Batches expire within 30 days", "7", "#BF00FF"),
            ("Expired Stock", "Batches require attention", "5", "#FF4D8D"),
            ("Out of Stock", "Medicines have zero quantity", "3", "#FF8C42"),
        ]

        for label, description, count, accent in alert_items:

            alert_card = QFrame()
            alert_card.setStyleSheet(f"""
                QFrame {{
                    background-color: #202630;
                    border: 1px solid #303642;
                    border-left: 3px solid {accent};
                    border-radius: 9px;
                }}
            """)

            alert_layout = QHBoxLayout(alert_card)
            alert_layout.setContentsMargins(12, 10, 12, 10)
            alert_layout.setSpacing(10)

            # Alert text
            text_layout = QVBoxLayout()
            text_layout.setSpacing(4)

            alert_title = QLabel(label)
            alert_title.setStyleSheet(f"""
                color: {accent};
                font-size: 13px;
                font-weight: bold;
                border: none;
                background: transparent;
            """)

            alert_description = QLabel(description)
            alert_description.setStyleSheet("""
                color: #A0A4AE;
                font-size: 11px;
                border: none;
                background: transparent;
            """)

            text_layout.addWidget(alert_title)
            text_layout.addWidget(alert_description)

            # Count badge
            count_badge = QLabel(count)
            count_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            count_badge.setMinimumWidth(34)
            count_badge.setStyleSheet(f"""
                color: {accent};
                background-color: #171A21;
                border: 1px solid {accent};
                border-radius: 8px;
                padding: 5px 8px;
                font-size: 12px;
                font-weight: bold;
            """)

            alert_layout.addLayout(text_layout)
            alert_layout.addStretch()
            alert_layout.addWidget(count_badge)

            alerts_section.content_layout.addWidget(alert_card)

        alerts_section.content_layout.addStretch()

        panels.addWidget(sales_section, 3)
        panels.addWidget(alerts_section, 2)

        main_layout.addLayout(panels)

        # Recent transactions
        transactions = DashboardSection("Recent Transactions")

        transaction_table = QTableWidget()

        transaction_table.setColumnCount(5)
        transaction_table.setHorizontalHeaderLabels([
            "Transaction ID",
            "Medicine",
            "Quantity",
            "Amount",
            "Payment Status"
        ])

        # Sample transaction data
        transaction_data = [
            ("TXN001", "Paracetamol 500mg", "20", "₹ 450", "Paid"),
            ("TXN002", "Amoxicillin 250mg", "10", "₹ 320", "Credit"),
            ("TXN003", "Cetirizine 10mg", "15", "₹ 180", "Paid"),
            ("TXN004", "Vitamin C Tablets", "25", "₹ 600", "Pending"),
        ]

        transaction_table.setRowCount(len(transaction_data))

        for row, transaction in enumerate(transaction_data):
            for column, value in enumerate(transaction):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
                )

                if column == 4:
                    if value == "Paid":
                        item.setForeground(QColor("#39FF14"))
                    elif value == "Credit":
                        item.setForeground(QColor("#00D9FF"))
                    else:
                        item.setForeground(QColor("#FFFF00"))

                transaction_table.setItem(row, column, item)

        # Table appearance
        transaction_table.setMinimumHeight(220)
        transaction_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        transaction_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        transaction_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )
        transaction_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        transaction_table.setShowGrid(False)

        vertical_header = transaction_table.verticalHeader()
        horizontal_header = transaction_table.horizontalHeader()
        if vertical_header is not None:
            vertical_header.setVisible(False)
        if horizontal_header is not None:
            horizontal_header.setSectionResizeMode(
                QHeaderView.ResizeMode.Stretch
            )

        transaction_table.setAlternatingRowColors(True)

        transaction_table.setStyleSheet("""
            QTableWidget {
                background-color: #1B1F27;
                alternate-background-color: #202630;
                color: #F5F7FA;
                border: 1px solid #303642;
                border-radius: 8px;
                font-size: 12px;
                outline: none;
            }

            QTableWidget::item {
                padding: 10px;
                border: none;
            }

            QTableWidget::item:selected {
                background-color: #252B35;
                color: #39FF14;
            }

            QHeaderView::section {
                background-color: #252B35;
                color: #A0A4AE;
                padding: 12px 8px;
                border: none;
                border-bottom: 1px solid #303642;
                font-size: 11px;
                font-weight: bold;
            }
        """)

        for row in range(len(transaction_data)):
            transaction_table.setRowHeight(row, 38)

        transactions.content_layout.addWidget(transaction_table)

        main_layout.addWidget(transactions)
        main_layout.addStretch()

        scroll.setWidget(content)

        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.addWidget(scroll)
