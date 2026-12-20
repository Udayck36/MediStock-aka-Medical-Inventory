import math
from datetime import date, timedelta

from PyQt5.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QTimer,
    Qt,
    pyqtProperty,
    pyqtSignal,
)
from PyQt5.QtGui import (
    QColor,
    QCursor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from config.constants import EXPIRY_WARNING_DAYS
from config.settings import load_settings
from database.repositories.customer_repository import CustomerRepository
from services.alert_service import AlertService
from services.expiry_service import ExpiryService
from services.inventory_service import InventoryService
from services.sales_service import SalesService
from ui.components.animations import InteractiveCard
from ui.styles import get_theme_palette


def _currency_prefix():
    currency = load_settings().get("currency", "INR")
    return {
        "INR": "₹ ",
        "USD": "$ ",
        "EUR": "€ ",
        "GBP": "£ ",
    }.get(currency, f"{currency} ")


class MetricCard(InteractiveCard):
    def __init__(self, title, icon, accent):
        super().__init__(clickable=True, corner_radius=14)
        self.setObjectName("dashboardMetricCard")
        self.setProperty("metricAccent", accent)
        self.setMinimumHeight(108)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 13, 14, 13)
        layout.setSpacing(13)

        icon_label = QLabel(icon)
        icon_label.setObjectName("dashboardMetricIcon")
        icon_label.setAlignment(Qt.AlignCenter)
        icon_label.setFixedSize(40, 40)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        top_row = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("pageMetricTitle")
        arrow = QLabel("↗")
        arrow.setObjectName("pageMetricDetail")
        top_row.addWidget(title_label)
        top_row.addStretch()
        top_row.addWidget(arrow)

        self.value_label = QLabel("0")
        self.value_label.setObjectName("pageMetricValue")
        self.subtitle_label = QLabel("")
        self.subtitle_label.setObjectName("pageMetricDetail")
        text_layout.addLayout(top_row)
        text_layout.addWidget(self.value_label)
        text_layout.addWidget(self.subtitle_label)
        layout.addWidget(icon_label)
        layout.addLayout(text_layout, 1)

    def set_value(self, value, subtitle):
        self.value_label.setText(f"{value:,}" if isinstance(value, int) else str(value))
        self.subtitle_label.setText(subtitle)


class DashboardSection(InteractiveCard):
    def __init__(self, title, object_name=None):
        super().__init__(clickable=False, corner_radius=14)
        self.setObjectName(object_name or "dashboardSection")
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(18, 16, 18, 16)
        self.content_layout.setSpacing(10)

        heading = QLabel(title)
        heading.setObjectName("dashboardSectionTitle")
        self.content_layout.addWidget(heading)


class SalesChartWidget(QWidget):
    """Apple Stocks-inspired interactive smooth spline chart with cursor scrubbing."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(200)
        self.setMouseTracking(True)
        self.revenue_data = [0.0] * 7
        self.cost_data = [0.0] * 7
        self.days = [""] * 7
        self._hover_index = -1
        self._reveal = 1.0
        self._anim = QPropertyAnimation(self, b"revealProgress", self)
        self._anim.setDuration(480)
        self._anim.setEasingCurve(QEasingCurve.OutQuart)
        self._last_signature = None

    def get_reveal(self):
        return self._reveal

    def set_reveal(self, val):
        self._reveal = float(val)
        self.update()

    revealProgress = pyqtProperty(float, get_reveal, set_reveal)

    def set_sales_data(self, revenue, labels, costs=None):
        new_rev = revenue or [0.0] * 7
        new_cost = costs or [0.0] * 7
        new_labels = labels or [""] * 7
        sig = (tuple(new_rev), tuple(new_cost), tuple(new_labels))
        changed = sig != self._last_signature
        self._last_signature = sig
        self.revenue_data = new_rev
        self.cost_data = new_cost
        self.days = new_labels
        if changed and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(0.18)
            self._anim.setEndValue(1.0)
            self._anim.start()
        elif not self.isVisible():
            self._reveal = 1.0
            self.update()
        else:
            self.update()

    def mouseMoveEvent(self, event):
        left, right = 50, max(51, self.width() - 14)
        count = max(len(self.revenue_data), 1)
        if count > 1 and left <= event.x() <= right:
            ratio = (event.x() - left) / max(right - left, 1)
            idx = max(0, min(count - 1, round(ratio * (count - 1))))
        else:
            idx = -1
        if idx != self._hover_index:
            self._hover_index = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_index != -1:
            self._hover_index = -1
            self.update()
        super().leaveEvent(event)

    @staticmethod
    def _smooth_path(points):
        path = QPainterPath()
        if not points:
            return path
        path.moveTo(points[0][0], points[0][1])
        if len(points) == 2:
            path.lineTo(points[1][0], points[1][1])
            return path
        for i in range(1, len(points)):
            x0, y0 = points[i - 1]
            x1, y1 = points[i]
            cx = (x0 + x1) * 0.5
            path.cubicTo(cx, y0, cx, y1, x1, y1)
        return path

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        application = QApplication.instance()
        theme = application.property("medistock_theme") if application else "light"
        accent_name = application.property("medistock_accent_name") if application else "violet"
        palette = get_theme_palette(theme or "light", accent_name or "violet")
        currency = _currency_prefix().strip()

        left, right = 50, self.width() - 14
        top, bottom = 18, self.height() - 32
        chart_width = max(right - left, 1)
        chart_height = max(bottom - top, 1)
        maximum = max(
            max(self.revenue_data, default=0),
            max(self.cost_data, default=0),
            1,
        )

        label_font = QFont(self.font())
        label_font.setPointSize(8)
        painter.setFont(label_font)

        for index in range(4):
            y = top + chart_height * index / 3
            painter.setPen(QPen(QColor(palette["border"]), 1, Qt.DotLine))
            painter.drawLine(left, int(y), right, int(y))
            painter.setPen(QColor(palette["muted"]))
            value = maximum * (3 - index) / 3
            axis_label = (
                f"{currency}{value / 1000:.1f}k" if value >= 1000 else f"{currency}{value:.0f}"
            )
            painter.drawText(
                0,
                int(y - 7),
                44,
                14,
                Qt.AlignRight | Qt.AlignVCenter,
                axis_label,
            )

        def points_for(values):
            return [
                (
                    left + chart_width * index / max(len(values) - 1, 1),
                    bottom - ((value / maximum) * chart_height * self._reveal),
                )
                for index, value in enumerate(values)
            ]

        revenue_points = points_for(self.revenue_data)
        cost_points = points_for(self.cost_data)

        spline_rev = self._smooth_path(revenue_points)
        fill = QPainterPath(spline_rev)
        fill.lineTo(revenue_points[-1][0], bottom)
        fill.lineTo(revenue_points[0][0], bottom)
        fill.closeSubpath()

        gradient = QLinearGradient(0, top, 0, bottom)
        accent = QColor(palette["accent"])
        accent.setAlpha(78)
        transparent = QColor(accent)
        transparent.setAlpha(0)
        gradient.setColorAt(0, accent)
        gradient.setColorAt(1, transparent)
        painter.fillPath(fill, gradient)

        # Cost spline (subtle dashed coral)
        spline_cost = self._smooth_path(cost_points)
        painter.setPen(QPen(QColor("#F17978"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(spline_cost)

        # Revenue spline
        painter.setPen(QPen(QColor(palette["accent"]), 3.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(spline_rev)

        for x, y in revenue_points:
            painter.setPen(QPen(QColor(palette["panel"]), 1.5))
            painter.setBrush(QColor(palette["accent"]))
            painter.drawEllipse(QRectF(x - 3.5, y - 3.5, 7, 7))

        painter.setPen(QColor(palette["secondary"]))
        for index, label in enumerate(self.days):
            x = left + chart_width * index / max(len(self.days) - 1, 1)
            if index == self._hover_index:
                painter.setPen(QColor(palette["accent"]))
            else:
                painter.setPen(QColor(palette["secondary"]))
            painter.drawText(int(x - 22), bottom + 8, 44, 18, Qt.AlignCenter, label)

        # Interactive Apple Stocks hover crosshair + glass tooltip
        if 0 <= self._hover_index < len(revenue_points):
            hx, hy = revenue_points[self._hover_index]
            _, cy = cost_points[self._hover_index]
            guide = QColor(palette["accent"])
            guide.setAlpha(120)
            painter.setPen(QPen(guide, 1.2, Qt.DashLine))
            painter.drawLine(QPointF(hx, top), QPointF(hx, bottom))

            halo = QColor(palette["accent"])
            halo.setAlpha(65)
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(hx, hy), 10.0, 10.0)
            painter.setBrush(QColor(palette["accent"]))
            painter.drawEllipse(QPointF(hx, hy), 4.5, 4.5)
            painter.setBrush(QColor("#F17978"))
            painter.drawEllipse(QPointF(hx, cy), 4.0, 4.0)

            rev_val = self.revenue_data[self._hover_index]
            cost_val = self.cost_data[self._hover_index]
            day_label = self.days[self._hover_index] or f"Day {self._hover_index + 1}"
            tip_text = f"{day_label}  ·  Rev {currency}{rev_val:,.0f}  ·  Cost {currency}{cost_val:,.0f}"
            tip_w = max(175.0, painter.fontMetrics().horizontalAdvance(tip_text) + 22.0)
            tip_h = 28.0
            tip_x = min(max(float(left), hx - tip_w / 2.0), float(right) - tip_w)
            tip_y = max(4.0, min(hy, cy) - tip_h - 10.0)
            if tip_y < 4.0:
                tip_y = 6.0

            tip_rect = QRectF(tip_x, tip_y, tip_w, tip_h)
            tip_bg = QColor(palette["panel"])
            tip_bg.setAlpha(240)
            painter.setPen(QPen(QColor(palette["accent_border"]), 1.1))
            painter.setBrush(tip_bg)
            painter.drawRoundedRect(tip_rect, 9.0, 9.0)
            painter.setPen(QColor(palette["text"]))
            painter.drawText(tip_rect, Qt.AlignCenter, tip_text)


def _blend_hex(hex_a, hex_b, ratio=0.5):
    a = QColor(hex_a)
    b = QColor(hex_b)
    r = round(a.red() + (b.red() - a.red()) * ratio)
    g = round(a.green() + (b.green() - a.green()) * ratio)
    bl = round(a.blue() + (b.blue() - a.blue()) * ratio)
    return QColor(r, g, bl).name()


def _stock_health_colors(palette):
    """Derive 6 distinct Stock Health colors strictly from the active theme palette."""
    return [
        palette["success"],                                       # Healthy Stock
        palette["warning"],                                       # Low Stock
        _blend_hex(palette["warning"], palette["danger"], 0.55),  # Critical Stock
        palette["info"],                                          # Expiring Soon
        palette["danger"],                                        # Expired Stock
        palette["muted"],                                         # Out of Stock
    ]


class StockDonutWidget(QWidget):
    """Interactive animated Activity-style ring chart for 6-state stock health."""

    hovered_segment_changed = pyqtSignal(int)

    SEGMENT_NAMES = [
        "Healthy Stock",
        "Low Stock",
        "Critical Stock",
        "Expiring Soon",
        "Expired Stock",
        "Out of Stock",
    ]

    def __init__(self):
        super().__init__()
        self.setMinimumSize(220, 230)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.segments = [0, 0, 0, 0, 0, 0]
        self.segment_names = list(self.SEGMENT_NAMES)
        self.segment_details = [""] * 6
        self.total = 0
        self.healthy_percent = 0
        self._last_theme_key = None
        self.segment_colors = self._current_colors()
        self._hovered_segment = -1
        self._external_hover = -1
        self._last_hover_idx = -1
        self._hover_blend = 0.0
        self._sweep = 1.0
        self._last_segments = None
        self._cached_palette = None
        self._cached_colors = None
        self._anim = QPropertyAnimation(self, b"sweepProgress", self)
        self._anim.setDuration(520)
        self._anim.setEasingCurve(QEasingCurve.OutQuart)
        self._hover_anim = QPropertyAnimation(self, b"hoverBlend", self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

    @staticmethod
    def _current_palette():
        app = QApplication.instance()
        theme = (app.property("medistock_theme") if app else None) or "dark"
        accent = (app.property("medistock_accent_name") if app else None) or "sage"
        return theme, accent, get_theme_palette(theme, accent)

    def _current_colors(self):
        _, _, palette = self._current_palette()
        return _stock_health_colors(palette)

    def get_sweep(self):
        return self._sweep

    def set_sweep(self, val):
        self._sweep = float(val)
        self.update()

    sweepProgress = pyqtProperty(float, get_sweep, set_sweep)

    def get_hover_blend(self):
        return self._hover_blend

    def set_hover_blend(self, val):
        self._hover_blend = float(val)
        self.update()

    hoverBlend = pyqtProperty(float, get_hover_blend, set_hover_blend)

    def _trigger_hover_anim(self, idx):
        if idx >= 0:
            self._last_hover_idx = idx
            target = 1.0
        else:
            target = 0.0
        if not self.isVisible():
            self._hover_anim.stop()
            self._hover_blend = target
            self.update()
            return
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_blend)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def set_external_hover(self, idx):
        if idx != self._external_hover:
            self._external_hover = idx
            self._trigger_hover_anim(self._active_hover())

    def _active_hover(self):
        return self._hovered_segment if self._hovered_segment >= 0 else self._external_hover

    def _ring_geometry(self):
        size = max(140.0, min(float(self.width()) - 20.0, float(self.height()) - 14.0, 320.0))
        pen_width = max(15.0, min(32.0, size * 0.115))
        rect = QRectF(
            (self.width() - size) / 2.0,
            (self.height() - size) / 2.0,
            size,
            size,
        )
        ring_rect = rect.adjusted(pen_width, pen_width, -pen_width, -pen_width)
        return size, pen_width, rect, ring_rect

    def set_stock(self, healthy, low, out, critical=0, expiring=0, expired=0, details=None):
        """Update stock health counts (backward-compatible with 3-arg calls)."""
        new_segments = [
            max(0, int(healthy)),
            max(0, int(low)),
            max(0, int(critical)),
            max(0, int(expiring)),
            max(0, int(expired)),
            max(0, int(out)),
        ]
        changed = tuple(new_segments) != self._last_segments
        self._last_segments = tuple(new_segments)
        self.segments = new_segments
        self.segment_colors = self._current_colors()
        if details and len(details) == 6:
            self.segment_details = list(details)
        else:
            self.segment_details = [
                f"{val} medicine{'s' if val != 1 else ''}" for val in self.segments
            ]
        self.total = sum(self.segments)
        self.healthy_percent = round(self.segments[0] / self.total * 100) if self.total else 0
        if changed and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(0.06)
            self._anim.setEndValue(1.0)
            self._anim.start()
        elif not self.isVisible():
            self._sweep = 1.0
            self.update()
        else:
            self.update()

    def _segment_tooltip(self, idx):
        if not (0 <= idx < len(self.segments)):
            return ""
        val = self.segments[idx]
        pct = round(val / self.total * 100) if self.total else 0
        detail = self.segment_details[idx] or f"{val} medicine{'s' if val != 1 else ''}"
        return f"{self.segment_names[idx]}: {detail} ({pct}%)"

    def mouseMoveEvent(self, event):
        if not self.total:
            return super().mouseMoveEvent(event)
        size, pen_width, rect, _ = self._ring_geometry()
        center = rect.center()
        dx = event.x() - center.x()
        dy = event.y() - center.y()
        dist = math.hypot(dx, dy)
        ring_r = (size / 2.0) - pen_width
        hovered = -1
        if (ring_r - pen_width * 0.85) <= dist <= (ring_r + pen_width * 0.85):
            angle = (math.degrees(math.atan2(-dy, dx)) - 90.0) % 360.0
            clockwise = (360.0 - angle) % 360.0
            cursor_angle = 0.0
            for idx, val in enumerate(self.segments):
                if not val:
                    continue
                span_deg = val / self.total * 360.0
                if cursor_angle <= clockwise <= cursor_angle + span_deg:
                    hovered = idx
                    break
                cursor_angle += span_deg
        if hovered != self._hovered_segment:
            self._hovered_segment = hovered
            self.hovered_segment_changed.emit(hovered)
            self._trigger_hover_anim(self._active_hover())
        if hovered >= 0:
            QToolTip.showText(event.globalPos(), self._segment_tooltip(hovered), self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hovered_segment != -1:
            self._hovered_segment = -1
            self.hovered_segment_changed.emit(-1)
            QToolTip.hideText()
            self._trigger_hover_anim(self._active_hover())
        super().leaveEvent(event)

    def hideEvent(self, event):
        self._anim.stop()
        self._hover_anim.stop()
        self._sweep = 1.0
        self._hover_blend = 0.0
        super().hideEvent(event)

    def _palette_and_colors(self):
        app = QApplication.instance()
        theme = (app.property("medistock_theme") if app else None) or "dark"
        accent = (app.property("medistock_accent_name") if app else None) or "sage"
        key = (theme, accent)
        if key != self._last_theme_key or self._cached_palette is None:
            self._last_theme_key = key
            self._cached_palette = get_theme_palette(theme, accent)
            self._cached_colors = _stock_health_colors(self._cached_palette)
        return self._cached_palette, self._cached_colors

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette, colors = self._palette_and_colors()
        self.segment_colors = colors
        size, pen_width, rect, ring_rect = self._ring_geometry()

        painter.setPen(QPen(QColor(palette["border"]), pen_width))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(ring_rect)

        active_hover = self._active_hover()
        blend = self._hover_blend
        highlight_idx = active_hover if active_hover >= 0 else (self._last_hover_idx if blend > 0.01 else -1)
        non_zero = sum(1 for val in self.segments if val > 0)
        gap_deg = 2.6 if non_zero > 1 else 0.0

        if self.total:
            start_deg = 90.0
            for idx, (value, color_hex) in enumerate(zip(self.segments, self.segment_colors)):
                if not value:
                    continue
                full_span = (value / self.total) * 360.0 * self._sweep
                draw_gap = min(gap_deg, max(0.0, full_span * 0.25))
                draw_start = round((start_deg - draw_gap / 2.0) * 16)
                draw_span = round(max(1.0, (full_span - draw_gap)) * 16)
                color = QColor(color_hex)
                if highlight_idx >= 0 and idx != highlight_idx and blend > 0.01:
                    color.setAlpha(round(255 - 155 * blend))
                extra_w = (5.5 * blend) if idx == highlight_idx else 0.0
                cap = Qt.FlatCap if non_zero > 1 else Qt.RoundCap
                painter.setPen(QPen(color, pen_width + extra_w, Qt.SolidLine, cap))
                painter.drawArc(ring_rect, draw_start, -draw_span)
                start_deg -= full_span

        center = rect.center()
        big_pt = max(16, min(28, int(size * 0.115)))
        sub_pt = max(8, min(11, int(size * 0.042)))
        big_font = QFont(self.font())
        big_font.setPointSize(big_pt)
        big_font.setBold(True)
        sub_font = QFont(self.font())
        sub_font.setPointSize(sub_pt)

        if 0 <= active_hover < len(self.segments) and self.total:
            val = self.segments[active_hover]
            pct = round(val / self.total * 100)
            main_text = f"{pct}%"
            sub_text = f"{self.segment_names[active_hover]}\n({val} medicine{'s' if val != 1 else ''})"
            main_color = QColor(self.segment_colors[active_hover])
        else:
            main_text = f"{self.healthy_percent}%"
            sub_text = (
                f"Healthy Stock\n{self.total} total medicine{'s' if self.total != 1 else ''}"
                if self.total
                else "No medicines\nin inventory"
            )
            main_color = QColor(palette["text"])

        inner_w = max(90.0, size - pen_width * 3.2)
        painter.setFont(big_font)
        painter.setPen(main_color)
        painter.drawText(
            QRectF(center.x() - inner_w / 2.0, center.y() - big_pt * 1.15, inner_w, big_pt * 1.7),
            Qt.AlignCenter,
            main_text,
        )
        painter.setFont(sub_font)
        painter.setPen(QColor(palette["secondary"]))
        painter.drawText(
            QRectF(center.x() - inner_w / 2.0, center.y() + big_pt * 0.35, inner_w, sub_pt * 3.8),
            Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
            sub_text,
        )


class _LegendRowWidget(QWidget):
    """Compact theme-aware legend row with dot, label, count, and hover sync."""

    hovered = pyqtSignal(int)

    def __init__(self, index, label, parent=None):
        super().__init__(parent)
        self.index = index
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        self.dot = QLabel("●")
        self.dot.setObjectName("dashboardLegend")
        self.name_label = QLabel(label)
        self.name_label.setObjectName("dashboardLegend")
        self.value_label = QLabel("0")
        self.value_label.setObjectName("dashboardLegend")
        self.value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        layout.addWidget(self.dot)
        layout.addWidget(self.name_label, 1)
        layout.addWidget(self.value_label)

    def set_data(self, color_hex, count, percent, tooltip="", text_color=None, muted_color=None):
        self.dot.setStyleSheet(f"color: {color_hex}; font-size: 14px;")
        if text_color:
            self.name_label.setStyleSheet(f"color: {text_color}; font-size: 13px; font-weight: 600;")
        if muted_color:
            self.value_label.setStyleSheet(f"color: {muted_color}; font-size: 13px; font-weight: 600;")
        self.value_label.setText(f"{count} · {percent}%")
        self.setToolTip(tooltip)

    def enterEvent(self, event):
        self.hovered.emit(self.index)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered.emit(-1)
        super().leaveEvent(event)


class DashboardPage(QWidget):
    navigate_requested = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self.setObjectName("dashboardPage")
        self.inventory_service = InventoryService()
        self.sales_service = SalesService()
        self.expiry_service = ExpiryService()
        self.customer_repository = CustomerRepository()
        self.metric_cards = []
        self.activity_labels = []
        self.stock_legend_rows = []
        self._recent_sale_ids = []
        self._entrance_played = False
        self._entrance_anims = []
        self.init_ui()

    def _play_card_entrance(self):
        """Play a lightweight staggered fade-in on KPI cards once when Dashboard first appears."""
        if self._entrance_played or not self.isVisible():
            return
        self._entrance_played = True
        self._entrance_anims.clear()
        for idx, card in enumerate(self.metric_cards):
            effect = QGraphicsOpacityEffect(card)
            effect.setOpacity(0.0)
            card.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", self)
            anim.setDuration(260)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)

            def _cleanup(c=card, e=effect):
                if c.graphicsEffect() is e:
                    c.setGraphicsEffect(None)

            anim.finished.connect(_cleanup)
            self._entrance_anims.append(anim)
            QTimer.singleShot(idx * 45, anim.start)

    def showEvent(self, event):
        super().showEvent(event)
        self._play_card_entrance()

    def hideEvent(self, event):
        for anim in self._entrance_anims:
            anim.stop()
        for card in self.metric_cards:
            if isinstance(card.graphicsEffect(), QGraphicsOpacityEffect):
                card.setGraphicsEffect(None)
        super().hideEvent(event)

    def init_ui(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("dashboardContent")
        main_layout = QVBoxLayout(content)
        main_layout.setContentsMargins(22, 20, 22, 20)
        main_layout.setSpacing(16)

        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(2)
        eyebrow = QLabel("MEDISTOCK  /  OVERVIEW")
        eyebrow.setObjectName("pageEyebrow")
        title = QLabel("Dashboard")
        title.setObjectName("dashboardTitle")
        subtitle = QLabel("Your medical inventory at a glance — click any KPI to jump straight in")
        subtitle.setObjectName("dashboardSubtitle")
        heading.addWidget(eyebrow)
        heading.addWidget(title)
        heading.addWidget(subtitle)
        header.addLayout(heading)
        header.addStretch()
        self.refresh_button = QPushButton("⟳  Refresh")
        self.refresh_button.setCursor(Qt.PointingHandCursor)
        self.refresh_button.setObjectName("secondaryAction")
        self.refresh_button.clicked.connect(self.refresh)
        header.addWidget(self.refresh_button, alignment=Qt.AlignVCenter)
        self.updated_label = QLabel(date.today().strftime("%d %b %Y"))
        self.updated_label.setObjectName("dashboardDate")
        header.addWidget(self.updated_label, alignment=Qt.AlignVCenter)
        main_layout.addLayout(header)

        cards_layout = QGridLayout()
        cards_layout.setHorizontalSpacing(12)
        cards_layout.setVerticalSpacing(10)
        card_specs = [
            ("TOTAL MEDICINES", "✚", "mint", "all"),
            ("AVAILABLE STOCK", "▦", "blue", "all"),
            ("LOW STOCK", "!", "coral", "low_stock"),
            ("EXPIRED / EXPIRING", "◷", "amber", "expiring"),
        ]
        for column, (title_text, icon, accent, filter_mode) in enumerate(card_specs):
            card = MetricCard(title_text, icon, accent)
            card.clicked.connect(
                lambda mode=filter_mode: self.navigate_requested.emit("inventory", mode)
            )
            self.metric_cards.append(card)
            cards_layout.addWidget(card, 0, column)
            cards_layout.setColumnStretch(column, 1)
        main_layout.addLayout(cards_layout)

        middle = QHBoxLayout()
        middle.setSpacing(14)
        sales_section = DashboardSection("Sales Overview")
        sales_content = QHBoxLayout()
        sales_content.setSpacing(14)

        stats = QVBoxLayout()
        stats.setSpacing(4)
        self.sales_value = QLabel(f"{_currency_prefix()}0.00")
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
        middle.addWidget(sales_section, 6)

        analytics_section = DashboardSection("Stock Health")
        analytics_section.setMinimumHeight(340)
        self.stock_donut = StockDonutWidget()
        analytics_section.content_layout.addWidget(self.stock_donut, 1)
        legend_grid = QGridLayout()
        legend_grid.setHorizontalSpacing(14)
        legend_grid.setVerticalSpacing(6)
        self.stock_legend_rows = []
        for idx, name in enumerate(self.stock_donut.segment_names):
            row_widget = _LegendRowWidget(idx, name)
            row_widget.hovered.connect(self.stock_donut.set_external_hover)
            self.stock_legend_rows.append(row_widget)
            legend_grid.addWidget(row_widget, idx // 2, idx % 2)
        legend_grid.setColumnStretch(0, 1)
        legend_grid.setColumnStretch(1, 1)
        analytics_section.content_layout.addLayout(legend_grid)
        middle.addWidget(analytics_section, 5)
        main_layout.addLayout(middle, 5)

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
        self.transaction_table.setMinimumHeight(210)
        self.transaction_table.setCursor(Qt.PointingHandCursor)
        self.transaction_table.cellDoubleClicked.connect(self._open_sale_from_table)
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
            settings = load_settings()
            try:
                expiry_days = max(0, int(settings.get("expiry_warning_days", EXPIRY_WARNING_DAYS)))
            except (TypeError, ValueError):
                expiry_days = EXPIRY_WARNING_DAYS
            currency = _currency_prefix()
            inventory = self.inventory_service.get_all_inventory()
            sales = self.sales_service.get_all_sales()
            expired = self.expiry_service.get_expired_batches()
            expiring = self.expiry_service.get_expiring_batches(expiry_days)

            expired_med_ids = {b["medicine_id"] for b in expired}
            expiring_med_ids = {b["medicine_id"] for b in expiring}

            healthy_count = 0
            low_count = 0
            critical_count = 0
            expiring_count = 0
            expired_count = 0
            out_count = 0
            low_or_critical_total = 0

            for item in inventory:
                med_id = item["medicine_id"]
                available = item["available_stock"]
                minimum = item["minimum_stock"]
                critical_limit = AlertService.get_critical_stock_limit(minimum)

                if 0 < available <= minimum:
                    low_or_critical_total += 1

                if available <= 0:
                    out_count += 1
                elif med_id in expired_med_ids:
                    expired_count += 1
                elif critical_limit > 0 and available <= critical_limit:
                    critical_count += 1
                elif med_id in expiring_med_ids:
                    expiring_count += 1
                elif available <= minimum:
                    low_count += 1
                else:
                    healthy_count += 1

            available_units = sum(item["available_stock"] for item in inventory)
            total_medicines = len(inventory)
            counts = [
                healthy_count,
                low_count,
                critical_count,
                expiring_count,
                expired_count,
                out_count,
            ]
            details = [
                f"{healthy_count} medicine{'s' if healthy_count != 1 else ''}",
                f"{low_count} medicine{'s' if low_count != 1 else ''}",
                f"{critical_count} medicine{'s' if critical_count != 1 else ''}",
                f"{expiring_count} medicine{'s' if expiring_count != 1 else ''} ({len(expiring)} batch{'es' if len(expiring) != 1 else ''} ≤{expiry_days}d)",
                f"{expired_count} medicine{'s' if expired_count != 1 else ''} ({len(expired)} expired batch{'es' if len(expired) != 1 else ''})",
                f"{out_count} medicine{'s' if out_count != 1 else ''}",
            ]

            self.metric_cards[0].set_value(
                total_medicines, "Registered medicines"
            )
            self.metric_cards[1].set_value(
                available_units, "Sellable units across batches"
            )
            self.metric_cards[2].set_value(
                low_or_critical_total,
                f"{critical_count} critical · {low_count} low" if critical_count else "Require restocking",
            )
            self.metric_cards[3].set_value(
                len(expired) + len(expiring),
                f"{len(expired)} expired · {len(expiring)} expiring ≤{expiry_days}d",
            )
            self.stock_donut.set_stock(
                healthy_count,
                low_count,
                out_count,
                critical=critical_count,
                expiring=expiring_count,
                expired=expired_count,
                details=details,
            )
            self.refresh_stock_legend_theme(counts, details)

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
            self.sales_value.setText(f"{currency}{month_revenue:,.2f}")
            self.month_sales_value.setText(str(len(current_month_sales)))
            self.sales_chart.set_sales_data(
                [revenue_by_day[day] for day in recent_days],
                [day.strftime("%b %d") for day in recent_days],
                [cost_by_day[day] for day in recent_days],
            )
            details_cache = self._refresh_transactions(sales, currency)
            self._refresh_activities(sales, currency, details_cache=details_cache)
            self.updated_label.setText(today.strftime("%d %b %Y"))
            self.error_label.hide()
        except Exception as error:
            self.error_label.setText(f"Unable to refresh dashboard: {error}")
            self.error_label.show()

    def refresh_stock_legend_theme(self, counts=None, details=None):
        """Sync legend colors and live values with the active application theme."""
        app = QApplication.instance()
        palette = get_theme_palette(
            (app.property("medistock_theme") if app else None) or "dark",
            (app.property("medistock_accent_name") if app else None) or "sage",
        )
        colors = _stock_health_colors(palette)
        vals = counts if counts is not None else self.stock_donut.segments
        total = sum(vals)
        tips = details if details is not None else self.stock_donut.segment_details
        for idx, row_widget in enumerate(self.stock_legend_rows):
            count = vals[idx]
            pct = round(count / total * 100) if total else 0
            tip = f"{self.stock_donut.segment_names[idx]}: {tips[idx]} ({pct}%)" if idx < len(tips) else ""
            row_widget.set_data(
                colors[idx],
                count,
                pct,
                tooltip=tip,
                text_color=palette["text"],
                muted_color=palette["secondary"],
            )

    def _open_sale_from_table(self, row, _column):
        if 0 <= row < len(self._recent_sale_ids):
            self._show_sale_details(self._recent_sale_ids[row])

    def _show_sale_details(self, sale_id):
        try:
            details = self.sales_service.get_sale_by_id(sale_id)
        except Exception:
            return
        sale = details["sale"]
        items = details["items"]
        currency = _currency_prefix()

        dlg = QDialog(self)
        dlg.setWindowTitle(f"Invoice MS-{sale['sale_id']:04d}")
        dlg.setMinimumWidth(480)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        header = QLabel(
            f"Sale #{sale['sale_id']:04d}  •  {sale['payment_type'].title()}  •  "
            f"Total {currency}{float(sale['total_amount']):,.2f}  •  "
            f"Profit {currency}{float(sale['total_profit']):,.2f}"
        )
        header.setObjectName("reportSummary")
        header.setWordWrap(True)
        layout.addWidget(header)

        table = QTableWidget(len(items), 4)
        table.setHorizontalHeaderLabels(["Medicine", "Batch", "Qty", "Line Total"])
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for r, item in enumerate(items):
            vals = (
                item["medicine_name_snapshot"],
                item["batch_number_snapshot"],
                str(item["quantity"]),
                f"{currency}{float(item['line_total']):,.2f}",
            )
            for c, val in enumerate(vals):
                cell = QTableWidgetItem(val)
                cell.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                table.setItem(r, c, cell)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dlg.reject)
        buttons.accepted.connect(dlg.accept)
        layout.addWidget(buttons)
        dlg.exec_()

    def _refresh_transactions(self, sales, currency):
        recent_sales = sales[:5]
        self._recent_sale_ids = [s["sale_id"] for s in recent_sales]
        details_cache = {}
        customer_cache = {}
        self.transaction_table.setRowCount(len(recent_sales))
        for row, sale in enumerate(recent_sales):
            sid = sale["sale_id"]
            details = self.sales_service.get_sale_by_id(sid)
            details_cache[sid] = details
            items = details["items"]
            medicine_names = ", ".join(
                dict.fromkeys(item["medicine_name_snapshot"] for item in items)
            ) or "—"
            cid = sale["customer_id"]
            if cid is not None and cid not in customer_cache:
                customer_cache[cid] = self.customer_repository.get_customer_by_id(cid)
            customer = customer_cache.get(cid) if cid is not None else None
            customer_name = customer["customer_name"] if customer else "Walk-in"
            values = (
                f"MS-{sid:04d}",
                medicine_names,
                customer_name,
                f"{currency}{float(sale['total_amount']):,.2f}",
                sale["payment_type"].title(),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                self.transaction_table.setItem(row, column, item)
            self.transaction_table.setRowHeight(row, 38)
        return details_cache

    def _refresh_activities(self, sales, currency, details_cache=None):
        while self.activity_list.count():
            item = self.activity_list.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        self.activity_labels.clear()
        cache = details_cache or {}
        for sale in sales[:3]:
            sid = sale["sale_id"]
            details = cache.get(sid) or self.sales_service.get_sale_by_id(sid)
            items = details["items"]
            medicine_name = (
                items[0]["medicine_name_snapshot"] if items else "Sale completed"
            )
            activity = InteractiveCard(clickable=True, corner_radius=10)
            activity.setObjectName("activityItem")
            activity.clicked.connect(lambda s=sid: self._show_sale_details(s))
            row_layout = QHBoxLayout(activity)
            row_layout.setContentsMargins(10, 8, 10, 8)
            row_layout.setSpacing(10)

            icon = QLabel("✓")
            icon.setObjectName("activityIcon")
            icon.setAlignment(Qt.AlignCenter)
            icon.setFixedSize(28, 28)
            text = QVBoxLayout()
            title = QLabel(f"Sale #{sale['sale_id']:04d} recorded")
            title.setObjectName("activityTitle")
            description = QLabel(
                f"{medicine_name} · {currency}{float(sale['total_amount']):,.2f}"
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
