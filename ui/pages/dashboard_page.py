from PyQt5.QtCore import (
    Qt,
    QVariantAnimation,
    QEasingCurve
)
from datetime import date, timedelta

from PyQt5.QtGui import (
    QPainter,
    QColor,
    QPen,
    QPainterPath,
    QLinearGradient
)

from PyQt5.QtWidgets import (
    QApplication,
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

from config.settings import format_currency, get_currency_prefix
from services.expiry_service import ExpiryService
from services.inventory_service import InventoryService
from services.sales_service import SalesService
from ui.styles import get_theme_palette


class MetricCard(QFrame):
    """Reusable dashboard statistic card."""

    def __init__(self, title, value, subtitle):
        super().__init__()

        self.setObjectName("metricCard")
        self.setMinimumHeight(145)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)

        title_label = QLabel(title)
        title_label.setObjectName("metricTitle")

        self.value_label = QLabel(value)
        self.value_label.setObjectName("metricValue")

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("metricSubtitle")

        layout.addWidget(title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.subtitle_label)
        layout.addStretch()

    def set_value(self, value, subtitle):
        self.value_label.setText(str(value))
        self.subtitle_label.setText(subtitle)


class DashboardSection(QFrame):
    """Reusable dashboard content panel."""

    def __init__(self, title):
        super().__init__()

        self.setObjectName("dashboardSection")
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(20, 18, 20, 18)
        self.content_layout.setSpacing(14)

        heading = QLabel(title)
        heading.setObjectName("dashboardSectionTitle")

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

    def set_sales_data(self, values, labels):
        """Update the chart with seven live daily revenue values in thousands."""
        self.sales_data = values or [0] * 7
        self.days = labels or [""] * 7
        self.update()

    def update_progress(self, value):
        self.progress = value
        self.update()

    def paintEvent(self, event):

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        application = QApplication.instance()
        theme = application.property("medistock_theme") if application else "dark"
        accent_name = application.property("medistock_accent_name") if application else "sage"
        palette = get_theme_palette(theme or "dark", accent_name or "sage")
        accent = QColor(palette["accent"])
        panel = QColor(palette["panel"])

        width = self.width()
        height = self.height()

        # Chart background
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(panel)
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

        maximum = max(max(self.sales_data, default=0), 1)
        currency_prefix = get_currency_prefix()
        for index, value in enumerate([maximum, maximum * 2 / 3, maximum / 3, 0]):

            y = top + (chart_height / 3) * index

            painter.setPen(QPen(QColor(palette["border"]), 1))
            painter.drawLine(
                int(left), int(y),
                int(right), int(y)
            )

            painter.setPen(QColor(palette["muted"]))
            painter.drawText(
                5,
                int(y - 7),
                36,
                15,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{currency_prefix}{value:.1f}k"
            )

        # Calculate chart points
        points = []

        for index, value in enumerate(self.sales_data):

            x = left + (chart_width / 6) * index

            y = bottom - (
                value / maximum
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
        gradient_accent = QColor(accent)
        gradient_accent.setAlpha(85)
        transparent_accent = QColor(accent)
        transparent_accent.setAlpha(0)
        gradient.setColorAt(0, gradient_accent)
        gradient.setColorAt(1, transparent_accent)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawPath(area)

        # Draw the sales line in the selected accent color.
        line = QPainterPath()
        line.moveTo(points[0][0], points[0][1])

        for x, y in points[1:]:
            line.lineTo(x, y)

        painter.setPen(
            QPen(
                accent,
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
            painter.setBrush(accent)
            painter.drawEllipse(
                int(x - 4), int(y - 4), 8, 8
            )

            painter.setBrush(panel)
            painter.drawEllipse(
                int(x - 2), int(y - 2), 4, 4
            )

        # X-axis day labels
        painter.setPen(QColor(palette["secondary"]))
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
        self.inventory_service = InventoryService()
        self.sales_service = SalesService()
        self.expiry_service = ExpiryService()
        self.metric_cards = []
        self.alert_counts = {}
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
        title.setObjectName("dashboardTitle")

        subtitle = QLabel(
            "Here's what's happening with your inventory today."
        )
        subtitle.setObjectName("dashboardSubtitle")

        heading_layout.addWidget(title)
        heading_layout.addWidget(subtitle)

        header.addLayout(heading_layout)
        header.addStretch()

        status = QLabel("● SYSTEM ONLINE")
        status.setObjectName("dashboardStatus")

        header.addWidget(status, alignment=Qt.AlignmentFlag.AlignTop)

        main_layout.addLayout(header)

        # Statistics cards
        metrics = QGridLayout()
        metrics.setSpacing(16)

        cards = [
            ("TOTAL MEDICINES", "1,248", "Registered medicines"),
            ("AVAILABLE STOCK", "8,420", "Units across all batches"),
            ("LOW STOCK", "18", "Require restocking"),
            ("EXPIRED / EXPIRING", "12", "Need attention"),
        ]

        for index, data in enumerate(cards):
            card = MetricCard(*data)
            self.metric_cards.append(card)
            metrics.addWidget(card, 0, index)

        main_layout.addLayout(metrics)

        # Sales and inventory panels
        panels = QHBoxLayout()
        panels.setSpacing(16)

        sales_section = DashboardSection("Sales Overview")

        self.sales_value = QLabel(format_currency(0))
        self.sales_value.setObjectName("dashboardMetricValue")

        self.sales_description = QLabel(
            "Live revenue from recorded sales"
        )
        self.sales_description.setObjectName("dashboardSecondary")

        self.sales_chart = SalesChartWidget()

        sales_section.content_layout.addWidget(self.sales_value)
        sales_section.content_layout.addWidget(self.sales_description)
        sales_section.content_layout.addWidget(self.sales_chart)

        # Inventory alerts
        alerts_section = DashboardSection("Inventory Alerts")

        alert_items = [
            ("Low Stock", "Medicines need restocking", "18"),
            ("Expiring Soon", "Batches expire within 30 days", "7"),
            ("Expired Stock", "Batches require attention", "5"),
            ("Out of Stock", "Medicines have zero quantity", "3"),
        ]

        for label, description, count in alert_items:

            alert_card = QFrame()
            alert_card.setObjectName("dashboardAlert")

            alert_layout = QHBoxLayout(alert_card)
            alert_layout.setContentsMargins(12, 10, 12, 10)
            alert_layout.setSpacing(10)

            # Alert text
            text_layout = QVBoxLayout()
            text_layout.setSpacing(4)

            alert_title = QLabel(label)
            alert_title.setObjectName("dashboardAlertTitle")

            alert_description = QLabel(description)
            alert_description.setObjectName("dashboardSecondary")

            text_layout.addWidget(alert_title)
            text_layout.addWidget(alert_description)

            # Count badge
            count_badge = QLabel(count)
            count_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            count_badge.setMinimumWidth(34)
            count_badge.setObjectName("dashboardAlertCount")

            alert_layout.addLayout(text_layout)
            alert_layout.addStretch()
            alert_layout.addWidget(count_badge)

            self.alert_counts[label] = count_badge

            alerts_section.content_layout.addWidget(alert_card)

        alerts_section.content_layout.addStretch()

        panels.addWidget(sales_section, 3)
        panels.addWidget(alerts_section, 2)

        main_layout.addLayout(panels)

        # Recent transactions
        transactions = DashboardSection("Recent Transactions")

        transaction_table = QTableWidget()
        self.transaction_table = transaction_table
        transaction_table.setObjectName("dashboardTransactions")

        transaction_table.setColumnCount(5)
        transaction_table.setHorizontalHeaderLabels([
            "Transaction ID",
            "Medicine",
            "Quantity",
            "Amount",
            "Payment Status"
        ])

        transaction_data = []

        transaction_table.setRowCount(len(transaction_data))

        for row, transaction in enumerate(transaction_data):
            for column, value in enumerate(transaction):
                item = QTableWidgetItem(value)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
                )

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

        for row in range(len(transaction_data)):
            transaction_table.setRowHeight(row, 38)

        transactions.content_layout.addWidget(transaction_table)

        main_layout.addWidget(transactions)
        main_layout.addStretch()

        scroll.setWidget(content)

        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.addWidget(scroll)
        self.refresh()

    def refresh(self):
        """Refresh dashboard cards and transactions from the local services."""
        try:
            inventory = self.inventory_service.get_all_inventory()
            sales = self.sales_service.get_all_sales()
            expired = self.expiry_service.get_expired_batches()
            expiring = self.expiry_service.get_expiring_batches()
            available = sum(item["available_stock"] for item in inventory)
            low = self.inventory_service.get_low_stock_medicines()
            out = self.inventory_service.get_out_of_stock_medicines()
            revenue = sum(float(sale["total_amount"]) for sale in sales)
            values = [
                (len(inventory), "Registered medicines"),
                (available, "Sellable units across batches"),
                (len(low), "Require restocking"),
                (len(expired) + len(expiring), "Expired or expiring batches"),
            ]
            for card, (value, subtitle) in zip(self.metric_cards, values):
                card.set_value(value, subtitle)
            self.sales_value.setText(format_currency(revenue))
            self.sales_description.setText(f"{len(sales)} recorded sales")
            days = [date.today() - timedelta(days=offset) for offset in range(6, -1, -1)]
            revenue_by_day = {day: 0.0 for day in days}
            for sale in sales:
                try:
                    sale_day = date.fromisoformat(str(sale["sale_date"])[:10])
                except ValueError:
                    continue
                if sale_day in revenue_by_day:
                    revenue_by_day[sale_day] += float(sale["total_amount"])
            self.sales_chart.set_sales_data(
                [revenue_by_day[day] / 1000 for day in days],
                [day.strftime("%a") for day in days],
            )
            for label, value in {
                "Low Stock": len(low),
                "Expiring Soon": len(expiring),
                "Expired Stock": len(expired),
                "Out of Stock": len(out),
            }.items():
                self.alert_counts[label].setText(str(value))
            self.transaction_table.setRowCount(0)
            for row, sale in enumerate(sales[:10]):
                items = self.sales_service.get_sale_by_id(sale["sale_id"])["items"]
                medicine = items[0]["medicine_name_snapshot"] if items else "—"
                quantity = sum(item["quantity"] for item in items)
                values = (f"TXN{sale['sale_id']:04d}", medicine, quantity,
                          format_currency(sale["total_amount"]), sale["payment_type"].title())
                self.transaction_table.insertRow(row)
                for column, value in enumerate(values):
                    self.transaction_table.setItem(row, column, QTableWidgetItem(str(value)))
                self.transaction_table.setRowHeight(row, 38)
        except Exception as error:
            self.sales_description.setText(f"Unable to refresh dashboard: {error}")
            self.transaction_table.setRowCount(0)
