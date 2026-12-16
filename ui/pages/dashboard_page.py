from datetime import date, timedelta

from PyQt5.QtCore import Qt, QRectF
from PyQt5.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.repositories.customer_repository import CustomerRepository
from services.expiry_service import ExpiryService
from services.inventory_service import InventoryService
from services.sales_service import SalesService
from ui.styles import get_theme_palette


class MetricCard(QFrame):
    def __init__(self, title, icon, accent):
        super().__init__()
        self.setObjectName("dashboardMetricCard")
        self.setProperty("metricAccent", accent)
        self.setMinimumHeight(104)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(15, 12, 12, 12)
        layout.setSpacing(12)

        icon_label = QLabel(icon)
        icon_label.setObjectName("dashboardMetricIcon")
        icon_label.setAlignment(Qt.AlignCenter)
        icon_label.setFixedSize(38, 38)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(1)
        title_label = QLabel(title)
        title_label.setObjectName("pageMetricTitle")
        self.value_label = QLabel("0")
        self.value_label.setObjectName("pageMetricValue")
        self.subtitle_label = QLabel("")
        self.subtitle_label.setObjectName("pageMetricDetail")
        text_layout.addWidget(title_label)
        text_layout.addWidget(self.value_label)
        text_layout.addWidget(self.subtitle_label)
        layout.addWidget(icon_label)
        layout.addLayout(text_layout, 1)

    def set_value(self, value, subtitle):
        self.value_label.setText(f"{value:,}" if isinstance(value, int) else str(value))
        self.subtitle_label.setText(subtitle)


class DashboardSection(QFrame):
    def __init__(self, title, object_name=None):
        super().__init__()
        self.setObjectName(object_name or "dashboardSection")
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(17, 15, 17, 15)
        self.content_layout.setSpacing(10)

        heading = QLabel(title)
        heading.setObjectName("dashboardSectionTitle")
        self.content_layout.addWidget(heading)


class SalesChartWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.revenue_data = [0.0] * 7
        self.cost_data = [0.0] * 7
        self.days = [""] * 7

    def set_sales_data(self, revenue, labels, costs=None):
        self.revenue_data = revenue or [0.0] * 7
        self.cost_data = costs or [0.0] * 7
        self.days = labels or [""] * 7
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        application = QApplication.instance()
        theme = application.property("medistock_theme") if application else "light"
        accent_name = application.property("medistock_accent_name") if application else "violet"
        palette = get_theme_palette(theme or "light", accent_name or "violet")

        left, right = 42, self.width() - 12
        top, bottom = 16, self.height() - 32
        chart_width = max(right - left, 1)
        chart_height = max(bottom - top, 1)
        maximum = max(
            max(self.revenue_data, default=0),
            max(self.cost_data, default=0),
            1,
        )

        for index in range(4):
            y = top + chart_height * index / 3
            painter.setPen(QPen(QColor(palette["border"]), 1, Qt.DotLine))
            painter.drawLine(left, int(y), right, int(y))
            painter.setPen(QColor(palette["muted"]))
            value = maximum * (3 - index) / 3
            painter.drawText(
                0,
                int(y - 7),
                36,
                14,
                Qt.AlignRight | Qt.AlignVCenter,
                f"₹{value / 1000:.1f}k",
            )

        def points_for(values):
            return [
                (
                    left + chart_width * index / max(len(values) - 1, 1),
                    bottom - (value / maximum) * chart_height,
                )
                for index, value in enumerate(values)
            ]

        revenue_points = points_for(self.revenue_data)
        cost_points = points_for(self.cost_data)

        fill = QPainterPath()
        fill.moveTo(revenue_points[0][0], bottom)
        for x, y in revenue_points:
            fill.lineTo(x, y)
        fill.lineTo(revenue_points[-1][0], bottom)
        fill.closeSubpath()
        gradient = QLinearGradient(0, top, 0, bottom)
        accent = QColor(palette["accent"])
        accent.setAlpha(70)
        transparent = QColor(accent)
        transparent.setAlpha(0)
        gradient.setColorAt(0, accent)
        gradient.setColorAt(1, transparent)
        painter.fillPath(fill, gradient)

        self._draw_line(painter, revenue_points, QColor(palette["accent"]), 3)
        self._draw_line(painter, cost_points, QColor("#F47A75"), 2)

        painter.setPen(QColor(palette["secondary"]))
        for index, label in enumerate(self.days):
            x = left + chart_width * index / max(len(self.days) - 1, 1)
            painter.drawText(int(x - 20), bottom + 7, 40, 18, Qt.AlignCenter, label)

    @staticmethod
    def _draw_line(painter, points, color, width):
        line = QPainterPath()
        line.moveTo(*points[0])
        for point in points[1:]:
            line.lineTo(*point)
        painter.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(line)
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        for x, y in points:
            painter.drawEllipse(QRectF(x - 3, y - 3, 6, 6))


class StockDonutWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.segments = [0, 0, 0]
        self.total = 0
        self.healthy_percent = 0
        self.segment_colors = ["#46D3AE", "#E6B35B", "#F17978"]

    def set_stock(self, healthy, low, out):
        self.segments = [healthy, low, out]
        self.total = sum(self.segments)
        self.healthy_percent = round(healthy / self.total * 100) if self.total else 0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        size = min(self.width() - 28, self.height() - 14, 190)
        rect = QRectF(
            (self.width() - size) / 2,
            (self.height() - size) / 2,
            size,
            size,
        )
        pen_width = max(13, int(size * 0.12))
        palette = get_theme_palette(
            QApplication.instance().property("medistock_theme") or "light",
            QApplication.instance().property("medistock_accent_name") or "violet",
        )

        painter.setPen(QPen(QColor(palette["border"]), pen_width))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(rect.adjusted(pen_width, pen_width, -pen_width, -pen_width))

        if self.total:
            start_angle = 90 * 16
            for value, color in zip(self.segments, self.segment_colors):
                if value:
                    span = round(value / self.total * 360 * 16)
                    painter.setPen(QPen(QColor(color), pen_width, Qt.SolidLine, Qt.RoundCap))
                    painter.drawArc(
                        rect.adjusted(pen_width, pen_width, -pen_width, -pen_width),
                        start_angle,
                        -span,
                    )
                    start_angle -= span

        center = rect.center()
        painter.setPen(QColor(palette["text"]))
        painter.drawText(
            QRectF(center.x() - 48, center.y() - 18, 96, 27),
            Qt.AlignCenter,
            f"{self.healthy_percent}%",
        )
        painter.setPen(QColor(palette["secondary"]))
        painter.drawText(
            QRectF(center.x() - 52, center.y() + 8, 104, 22),
            Qt.AlignCenter,
            "Healthy stock" if self.total else "No medicines",
        )


class DashboardPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("dashboardPage")
        self.inventory_service = InventoryService()
        self.sales_service = SalesService()
        self.expiry_service = ExpiryService()
        self.customer_repository = CustomerRepository()
        self.metric_cards = []
        self.activity_labels = []
        self.init_ui()

    def init_ui(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("dashboardContent")
        main_layout = QVBoxLayout(content)
        main_layout.setContentsMargins(20, 18, 20, 18)
        main_layout.setSpacing(14)

        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(2)
        eyebrow = QLabel("MEDISTOCK  /  OVERVIEW")
        eyebrow.setObjectName("pageEyebrow")
        title = QLabel("Dashboard")
        title.setObjectName("dashboardTitle")
        subtitle = QLabel("Your medical inventory at a glance")
        subtitle.setObjectName("dashboardSubtitle")
        heading.addWidget(eyebrow)
        heading.addWidget(title)
        heading.addWidget(subtitle)
        header.addLayout(heading)
        header.addStretch()
        self.updated_label = QLabel(date.today().strftime("%d %b %Y"))
        self.updated_label.setObjectName("dashboardDate")
        header.addWidget(self.updated_label, alignment=Qt.AlignVCenter)
        main_layout.addLayout(header)

        cards_layout = QGridLayout()
        cards_layout.setHorizontalSpacing(12)
        cards_layout.setVerticalSpacing(10)
        card_specs = [
            ("TOTAL MEDICINES", "✚", "mint"),
            ("AVAILABLE STOCK", "▦", "blue"),
            ("LOW STOCK", "!", "coral"),
            ("EXPIRED / EXPIRING", "◷", "amber"),
        ]
        for column, (title_text, icon, accent) in enumerate(card_specs):
            card = MetricCard(title_text, icon, accent)
            self.metric_cards.append(card)
            cards_layout.addWidget(card, 0, column)
            cards_layout.setColumnStretch(column, 1)
        main_layout.addLayout(cards_layout)

        middle = QHBoxLayout()
        middle.setSpacing(14)
        sales_section = DashboardSection("Sales Overview")
        sales_content = QHBoxLayout()
        sales_content.setSpacing(12)

        stats = QVBoxLayout()
        stats.setSpacing(4)
        self.sales_value = QLabel("₹ 0.00")
        self.sales_value.setObjectName("dashboardMetricValue")
        self.sales_description = QLabel("Current month earnings")
        self.sales_description.setObjectName("dashboardSecondary")
        stats.addSpacing(8)
        stats.addWidget(self.sales_value)
        stats.addWidget(self.sales_description)
        self.month_sales_value = QLabel("0")
        self.month_sales_value.setObjectName("dashboardCountValue")
        month_sales_caption = QLabel("Current month sales")
        month_sales_caption.setObjectName("dashboardSecondary")
        stats.addSpacing(14)
        stats.addWidget(self.month_sales_value)
        stats.addWidget(month_sales_caption)
        stats.addStretch()
        sales_content.addLayout(stats, 1)

        self.sales_chart = SalesChartWidget()
        sales_content.addWidget(self.sales_chart, 3)
        sales_section.content_layout.addLayout(sales_content, 1)
        middle.addWidget(sales_section, 7)

        analytics_section = DashboardSection("Analytics")
        self.stock_donut = StockDonutWidget()
        analytics_section.content_layout.addWidget(self.stock_donut, 1)
        legend = QHBoxLayout()
        for text, color in zip(
            ("In stock", "Low stock", "Out of stock"),
            self.stock_donut.segment_colors,
        ):
            entry = QLabel(f"●  {text}")
            entry.setObjectName("dashboardLegend")
            entry.setStyleSheet(f"color: {color};")
            legend.addWidget(entry)
        analytics_section.content_layout.addLayout(legend)
        middle.addWidget(analytics_section, 4)
        main_layout.addLayout(middle, 4)

        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        activity_section = DashboardSection("Recent Activities", "recentActivityCard")
        self.activity_list = QVBoxLayout()
        self.activity_list.setSpacing(10)
        activity_section.content_layout.addLayout(self.activity_list)
        activity_section.content_layout.addStretch()
        bottom.addWidget(activity_section, 3)

        transactions_section = DashboardSection("Order Status", "orderStatusCard")
        self.transaction_table = QTableWidget(0, 5)
        self.transaction_table.setObjectName("dashboardTransactions")
        self.transaction_table.setHorizontalHeaderLabels(
            ["INVOICE", "MEDICINE", "CUSTOMER", "AMOUNT", "STATUS"]
        )
        self.transaction_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.transaction_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.transaction_table.setSelectionMode(QTableWidget.SingleSelection)
        self.transaction_table.setFocusPolicy(Qt.NoFocus)
        self.transaction_table.setShowGrid(False)
        self.transaction_table.verticalHeader().setVisible(False)
        self.transaction_table.setAlternatingRowColors(True)
        self.transaction_table.setMinimumHeight(205)
        self.transaction_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Stretch
        )
        transactions_section.content_layout.addWidget(self.transaction_table, 1)
        bottom.addWidget(transactions_section, 7)
        main_layout.addLayout(bottom, 3)

        self.error_label = QLabel()
        self.error_label.setObjectName("dashboardError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        main_layout.addWidget(self.error_label)

        scroll.setWidget(content)
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.addWidget(scroll)
        self.refresh()

    def refresh(self):
        try:
            inventory = self.inventory_service.get_all_inventory()
            sales = self.sales_service.get_all_sales()
            expired = self.expiry_service.get_expired_batches()
            expiring = self.expiry_service.get_expiring_batches()
            low_stock = [
                item for item in inventory
                if 0 < item["available_stock"] <= item["minimum_stock"]
            ]
            out_of_stock = [
                item for item in inventory if item["available_stock"] == 0
            ]
            healthy_stock = len(inventory) - len(low_stock) - len(out_of_stock)
            available_units = sum(item["available_stock"] for item in inventory)

            self.metric_cards[0].set_value(
                len(inventory), "Registered medicines"
            )
            self.metric_cards[1].set_value(
                available_units, "Sellable units across batches"
            )
            self.metric_cards[2].set_value(
                len(low_stock), "Require restocking"
            )
            self.metric_cards[3].set_value(
                len(expired) + len(expiring), "Batches need attention"
            )
            self.stock_donut.set_stock(
                healthy_stock, len(low_stock), len(out_of_stock)
            )

            today = date.today()
            current_month_sales = []
            recent_days = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
            revenue_by_day = {day: 0.0 for day in recent_days}
            cost_by_day = {day: 0.0 for day in recent_days}
            for sale in sales:
                try:
                    sale_day = date.fromisoformat(str(sale["sale_date"])[:10])
                except ValueError:
                    continue
                if sale_day.strftime("%Y-%m") == today.strftime("%Y-%m"):
                    current_month_sales.append(sale)
                if sale_day in revenue_by_day:
                    revenue_by_day[sale_day] += float(sale["total_amount"])
                    cost_by_day[sale_day] += float(sale["total_cost"])

            month_revenue = sum(
                float(sale["total_amount"]) for sale in current_month_sales
            )
            self.sales_value.setText(f"₹ {month_revenue:,.2f}")
            self.month_sales_value.setText(str(len(current_month_sales)))
            self.sales_chart.set_sales_data(
                [revenue_by_day[day] for day in recent_days],
                [day.strftime("%b %d") for day in recent_days],
                [cost_by_day[day] for day in recent_days],
            )
            self._refresh_transactions(sales)
            self._refresh_activities(sales)
            self.updated_label.setText(today.strftime("%d %b %Y"))
            self.error_label.hide()
        except Exception as error:
            self.error_label.setText(f"Unable to refresh dashboard: {error}")
            self.error_label.show()

    def _refresh_transactions(self, sales):
        recent_sales = sales[:5]
        self.transaction_table.setRowCount(len(recent_sales))
        for row, sale in enumerate(recent_sales):
            details = self.sales_service.get_sale_by_id(sale["sale_id"])
            items = details["items"]
            medicine_names = ", ".join(
                dict.fromkeys(item["medicine_name_snapshot"] for item in items)
            ) or "—"
            customer = (
                self.customer_repository.get_customer_by_id(sale["customer_id"])
                if sale["customer_id"] is not None
                else None
            )
            customer_name = customer["customer_name"] if customer else "Walk-in"
            values = (
                f"MS-{sale['sale_id']:04d}",
                medicine_names,
                customer_name,
                f"₹ {float(sale['total_amount']):,.2f}",
                sale["payment_type"].title(),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                self.transaction_table.setItem(row, column, item)
            self.transaction_table.setRowHeight(row, 34)

    def _refresh_activities(self, sales):
        while self.activity_list.count():
            item = self.activity_list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        self.activity_labels.clear()
        for sale in sales[:3]:
            details = self.sales_service.get_sale_by_id(sale["sale_id"])
            items = details["items"]
            medicine_name = (
                items[0]["medicine_name_snapshot"] if items else "Sale completed"
            )
            activity = QFrame()
            activity.setObjectName("activityItem")
            row_layout = QHBoxLayout(activity)
            row_layout.setContentsMargins(8, 6, 8, 6)
            row_layout.setSpacing(9)

            icon = QLabel("✓")
            icon.setObjectName("activityIcon")
            icon.setAlignment(Qt.AlignCenter)
            icon.setFixedSize(28, 28)
            text = QVBoxLayout()
            title = QLabel(f"Sale #{sale['sale_id']:04d} recorded")
            title.setObjectName("activityTitle")
            description = QLabel(
                f"{medicine_name} · ₹ {float(sale['total_amount']):,.2f}"
            )
            description.setObjectName("activityDescription")
            description.setWordWrap(True)
            text.addWidget(title)
            text.addWidget(description)
            row_layout.addWidget(icon)
            row_layout.addLayout(text, 1)
            self.activity_list.addWidget(activity)
            self.activity_labels.append(title)

        if not sales:
            empty = QLabel("No sales have been recorded yet.")
            empty.setObjectName("activityDescription")
            self.activity_list.addWidget(empty)
