"""Shared theme-aware PyQt5 chart widgets for MediStock analytics & feedback views.

All colors resolve dynamically from `ui.styles.get_theme_palette(...)` so every chart
automatically adapts to Dark/Light themes, all 4 accents (sage, blue, violet, amber),
and UI density settings without introducing separate hardcoded color palettes.
"""

from PyQt5.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, pyqtProperty
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication, QWidget

from ui.styles import get_theme_palette


def get_active_palette():
    """Return the active MediStock theme palette dictionary."""
    app = QApplication.instance()
    theme = (app.property("medistock_theme") if app is not None else None) or "dark"
    accent = (app.property("medistock_accent_name") if app is not None else None) or "sage"
    return get_theme_palette(theme, accent)


def semantic_color(role):
    """Map a semantic role ('accent', 'success', 'info', 'warning', 'danger', 'muted') to active palette hex."""
    palette = get_active_palette()
    return palette.get(role, palette["accent"])


class BarChartWidget(QWidget):
    """Animated vertical or horizontal rounded bar chart with hover tooltip & empty state."""

    def __init__(self, orientation="vertical", value_suffix="", empty_text="No data available yet.", parent=None):
        super().__init__(parent)
        self.orientation = orientation
        self.value_suffix = value_suffix
        self.empty_text = empty_text
        self.bars = []  # list of (label, float_value, role_or_hex)
        self._hover_idx = -1
        self._progress = 1.0
        self.setMinimumHeight(195)
        self.setMinimumWidth(220)
        self.setMouseTracking(True)
        self._anim = QPropertyAnimation(self, b"barProgress", self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def sizeHint(self):
        if self.orientation == "horizontal":
            return QSize(420, max(220, len(self.bars) * 28 + 32))
        return QSize(380, 225)

    def minimumSizeHint(self):
        return QSize(220, 195)

    def get_progress(self):
        return self._progress

    def set_progress(self, value):
        self._progress = float(value)
        self.update()

    barProgress = pyqtProperty(float, get_progress, set_progress)

    def set_data(self, bars):
        """Accept list of (label, value, palette_role_or_hex)."""
        self.bars = list(bars or [])
        self._hover_idx = -1
        if self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(0.12)
            self._anim.setEndValue(1.0)
            self._anim.start()
        else:
            self._progress = 1.0
            self.update()

    @staticmethod
    def _resolve_color(token, palette):
        if isinstance(token, str) and token.startswith("#"):
            return QColor(token)
        return QColor(palette.get(token, palette["accent"]))

    def _draw_empty(self, painter, palette):
        painter.setPen(QColor(palette["muted"]))
        font = QFont(self.font())
        font.setPointSize(9)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignCenter, self.empty_text)

    def mouseMoveEvent(self, event):
        if not self.bars:
            return super().mouseMoveEvent(event)
        idx = -1
        if self.orientation == "horizontal":
            top, bottom = 12, max(13, self.height() - 12)
            if top <= event.y() <= bottom:
                slot = (bottom - top) / max(len(self.bars), 1)
                idx = int((event.y() - top) / slot)
        else:
            left, right = 24, max(25, self.width() - 24)
            if left <= event.x() <= right:
                slot = (right - left) / max(len(self.bars), 1)
                idx = int((event.x() - left) / slot)
        if not (0 <= idx < len(self.bars)):
            idx = -1
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = get_active_palette()
        if not self.bars:
            self._draw_empty(painter, palette)
            return
        if self.orientation == "horizontal":
            self._paint_horizontal(painter, palette)
        else:
            self._paint_vertical(painter, palette)

    def _format_val(self, val):
        if abs(val - round(val)) < 1e-6:
            return f"{int(round(val)):,}{self.value_suffix}"
        return f"{val:,.1f}{self.value_suffix}"

    def _paint_vertical(self, painter, palette):
        left, right = 24, self.width() - 24
        top, bottom = 26, self.height() - 32
        chart_w = max(right - left, 1)
        chart_h = max(bottom - top, 1)
        maximum = max((max(float(val), 0.0) for _, val, _ in self.bars), default=1.0) or 1.0
        slot_w = chart_w / len(self.bars)
        bar_w = min(54.0, slot_w * 0.56)

        for grid_i in range(3):
            gy = top + chart_h * grid_i / 2.0
            painter.setPen(QPen(QColor(palette["border"]), 1, Qt.DotLine))
            painter.drawLine(int(left), int(gy), int(right), int(gy))

        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)

        for idx, (label, raw_val, color_token) in enumerate(self.bars):
            val = max(0.0, float(raw_val))
            cx = left + slot_w * (idx + 0.5)
            h = 0.0 if val == 0 else max(4.0, (val / maximum) * chart_h * self._progress)
            rect = QRectF(cx - bar_w / 2.0, bottom - h, bar_w, h)
            color = self._resolve_color(color_token, palette)
            if idx == self._hover_idx and h > 0:
                glow = QColor(color)
                glow.setAlpha(46)
                painter.setPen(Qt.NoPen)
                painter.setBrush(glow)
                painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 0), 8.0, 8.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(color if h > 0 else QColor(palette["border"]))
            if h > 0:
                painter.drawRoundedRect(rect, 6.0, 6.0)
            else:
                painter.drawRoundedRect(QRectF(cx - bar_w / 2.0, bottom - 2.0, bar_w, 2.0), 1.0, 1.0)

            short = painter.fontMetrics().elidedText(str(label), Qt.ElideRight, max(28, int(slot_w - 6)))
            painter.setPen(QColor(palette["text"] if idx == self._hover_idx else palette["secondary"]))
            painter.drawText(QRectF(cx - slot_w / 2.0, bottom + 6, slot_w, 20), Qt.AlignCenter, short)

            painter.setPen(QColor(color.name() if idx == self._hover_idx else palette["muted"]))
            painter.drawText(
                QRectF(cx - slot_w / 2.0, max(2.0, bottom - h - 20), slot_w, 18),
                Qt.AlignCenter,
                self._format_val(val),
            )

    def _paint_horizontal(self, painter, palette):
        label_w = max(92.0, min(155.0, self.width() * 0.34))
        right_pad = 60.0
        left = label_w + 10.0
        right = max(left + 40.0, self.width() - right_pad)
        top, bottom = 12.0, max(13.0, self.height() - 12.0)
        count = len(self.bars)
        slot_h = (bottom - top) / max(count, 1)
        bar_h = min(20.0, max(8.0, slot_h * 0.56))
        maximum = max((max(float(val), 0.0) for _, val, _ in self.bars), default=1.0) or 1.0
        bar_span = max(right - left, 1.0)

        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)

        for idx, (label, raw_val, color_token) in enumerate(self.bars):
            val = max(0.0, float(raw_val))
            cy = top + slot_h * (idx + 0.5)
            y0 = cy - bar_h / 2.0
            track = QRectF(left, y0, bar_span, bar_h)
            painter.setPen(Qt.NoPen)
            track_col = QColor(palette["border"])
            track_col.setAlpha(75)
            painter.setBrush(track_col)
            painter.drawRoundedRect(track, bar_h / 2.0, bar_h / 2.0)

            w = 0.0 if val == 0 else max(6.0, (val / maximum) * bar_span * self._progress)
            color = self._resolve_color(color_token, palette)
            if idx == self._hover_idx:
                bg = QColor(color)
                bg.setAlpha(30)
                painter.setBrush(bg)
                painter.drawRoundedRect(QRectF(4, top + slot_h * idx + 1, self.width() - 8, slot_h - 2), 6.0, 6.0)
            if w > 0:
                painter.setBrush(color)
                painter.drawRoundedRect(QRectF(left, y0, w, bar_h), bar_h / 2.0, bar_h / 2.0)

            short = painter.fontMetrics().elidedText(str(label), Qt.ElideRight, max(40, int(label_w - 10)))
            painter.setPen(QColor(palette["text"] if idx == self._hover_idx else palette["secondary"]))
            painter.drawText(QRectF(6, y0 - 2, label_w - 6, bar_h + 4), Qt.AlignRight | Qt.AlignVCenter, short)

            painter.setPen(QColor(palette["text"] if idx == self._hover_idx else palette["muted"]))
            painter.drawText(QRectF(right + 6, y0 - 2, right_pad - 10, bar_h + 4), Qt.AlignLeft | Qt.AlignVCenter, self._format_val(val))


class DonutChartWidget(QWidget):
    """Theme-aware donut chart with centered metric and compact legend."""

    def __init__(self, center_label="TOTAL", empty_text="No data yet.", parent=None):
        super().__init__(parent)
        self.center_label = center_label
        self.empty_text = empty_text
        self.segments = []  # list of (label, float_value, role_or_hex)
        self._progress = 1.0
        self.setMinimumHeight(230)
        self.setMinimumWidth(210)
        self._anim = QPropertyAnimation(self, b"donutProgress", self)
        self._anim.setDuration(460)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def sizeHint(self):
        return QSize(320, 240)

    def minimumSizeHint(self):
        return QSize(210, 230)

    def get_progress(self):
        return self._progress

    def set_progress(self, value):
        self._progress = float(value)
        self.update()

    donutProgress = pyqtProperty(float, get_progress, set_progress)

    def set_data(self, segments, center_value=None, center_label=None):
        self.segments = list(segments or [])
        self._center_value = center_value
        if center_label is not None:
            self.center_label = center_label
        if self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(0.15)
            self._anim.setEndValue(1.0)
            self._anim.start()
        else:
            self._progress = 1.0
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = get_active_palette()
        total = sum(max(0.0, float(v)) for _, v, _ in self.segments)
        if not self.segments or total <= 0:
            painter.setPen(QColor(palette["muted"]))
            font = QFont(self.font())
            font.setPointSize(9)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignCenter, self.empty_text)
            return

        cols = 2 if self.width() >= 300 else 1
        leg_rows = (max(len(self.segments), 1) + cols - 1) // cols
        legend_h = max(44.0, leg_rows * 20.0 + 12.0)
        diameter = max(84.0, min(self.width() - 36.0, self.height() - legend_h - 18.0))
        cx = self.width() / 2.0
        cy = 10.0 + diameter / 2.0
        thickness = max(14.0, diameter * 0.19)
        ring_rect = QRectF(cx - diameter / 2.0 + thickness / 2.0, cy - diameter / 2.0 + thickness / 2.0, diameter - thickness, diameter - thickness)

        start_angle = 90.0 * 16.0
        for _, raw_val, color_token in self.segments:
            val = max(0.0, float(raw_val))
            if val <= 0:
                continue
            span = -(val / total) * 360.0 * 16.0 * self._progress
            col = QColor(color_token) if isinstance(color_token, str) and color_token.startswith("#") else QColor(palette.get(color_token, palette["accent"]))
            pen = QPen(col, thickness, Qt.SolidLine, Qt.FlatCap)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawArc(ring_rect, int(start_angle), int(span))
            start_angle += span

        # Center text
        center_text = str(self._center_value) if getattr(self, "_center_value", None) is not None else f"{int(round(total))}"
        val_font = QFont(self.font())
        val_font.setPointSize(16 if diameter >= 110 else 13)
        val_font.setBold(True)
        painter.setFont(val_font)
        painter.setPen(QColor(palette["text"]))
        painter.drawText(QRectF(cx - diameter / 3.0, cy - 18, diameter * 2.0 / 3.0, 24), Qt.AlignCenter, center_text)

        lbl_font = QFont(self.font())
        lbl_font.setPointSize(8)
        painter.setFont(lbl_font)
        painter.setPen(QColor(palette["muted"]))
        center_lbl = painter.fontMetrics().elidedText(self.center_label, Qt.ElideRight, max(30, int(diameter * 0.68)))
        painter.drawText(QRectF(cx - diameter / 2.5, cy + 6, diameter * 4.0 / 5.0, 16), Qt.AlignCenter, center_lbl)

        # Responsive 1- or 2-column legend with elision
        col_w = (self.width() - 24.0) / cols
        start_y = cy + diameter / 2.0 + 12.0
        leg_font = QFont(self.font())
        leg_font.setPointSize(8)
        painter.setFont(leg_font)
        for idx, (label, raw_val, color_token) in enumerate(self.segments):
            col = idx % cols
            row = idx // cols
            lx = 12.0 + col * col_w
            ly = start_y + row * 19.0
            dot_col = QColor(color_token) if isinstance(color_token, str) and color_token.startswith("#") else QColor(palette.get(color_token, palette["accent"]))
            painter.setPen(Qt.NoPen)
            painter.setBrush(dot_col)
            painter.drawEllipse(QPointF(lx + 4, ly + 7), 4.0, 4.0)
            pct = (max(0.0, float(raw_val)) / total) * 100.0
            full_text = f"{label}: {int(round(raw_val))} ({pct:.0f}%)"
            elided = painter.fontMetrics().elidedText(full_text, Qt.ElideRight, max(30, int(col_w - 18)))
            painter.setPen(QColor(palette["secondary"]))
            painter.drawText(QRectF(lx + 13, ly - 1, col_w - 16, 17), Qt.AlignLeft | Qt.AlignVCenter, elided)


class MultiSeriesLineChartWidget(QWidget):
    """Smooth multi-series trend chart with hover scrubbing tooltip and theme palette."""

    def __init__(self, empty_text="No trend data for the selected period.", parent=None):
        super().__init__(parent)
        self.empty_text = empty_text
        self.labels = []
        self.series = []  # list of {"name": str, "values": list[float], "color": role_or_hex}
        self._hover_idx = -1
        self._reveal = 1.0
        self.setMinimumHeight(210)
        self.setMinimumWidth(240)
        self.setMouseTracking(True)
        self._anim = QPropertyAnimation(self, b"lineReveal", self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def sizeHint(self):
        return QSize(460, 225)

    def minimumSizeHint(self):
        return QSize(240, 210)

    def get_reveal(self):
        return self._reveal

    def set_reveal(self, val):
        self._reveal = float(val)
        self.update()

    lineReveal = pyqtProperty(float, get_reveal, set_reveal)

    def set_data(self, labels, series):
        self.labels = list(labels or [])
        self.series = list(series or [])
        self._hover_idx = -1
        if self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(0.15)
            self._anim.setEndValue(1.0)
            self._anim.start()
        else:
            self._reveal = 1.0
            self.update()

    def mouseMoveEvent(self, event):
        total = len(self.labels)
        left, right = 42, max(43, self.width() - 16)
        if total > 1 and left <= event.x() <= right:
            ratio = (event.x() - left) / max(right - left, 1)
            idx = max(0, min(total - 1, round(ratio * (total - 1))))
        else:
            idx = -1
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = get_active_palette()
        all_vals = [float(v) for s in self.series for v in s.get("values", [])]
        if not self.labels or not self.series or not all_vals:
            painter.setPen(QColor(palette["muted"]))
            font = QFont(self.font())
            font.setPointSize(9)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignCenter, self.empty_text)
            return

        left, right = 42, self.width() - 16
        w = max(right - left, 1)
        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)

        # Wrapping legend at top
        lx = float(left)
        ly = 4.0
        for s in self.series:
            tok = s.get("color", "accent")
            col = QColor(tok) if isinstance(tok, str) and tok.startswith("#") else QColor(palette.get(tok, palette["accent"]))
            txt = str(s.get("name", ""))
            item_w = max(68.0, painter.fontMetrics().horizontalAdvance(txt) + 26.0)
            if lx + item_w > right and lx > left:
                lx = float(left)
                ly += 18.0
            painter.setPen(Qt.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QPointF(lx + 4, ly + 8), 4.0, 4.0)
            painter.setPen(QColor(palette["secondary"]))
            painter.drawText(QRectF(lx + 12, ly, item_w - 14, 16), Qt.AlignLeft | Qt.AlignVCenter, txt)
            lx += item_w

        top, bottom = int(ly + 26.0), self.height() - 28
        h = max(bottom - top, 1)
        maximum = max(max(all_vals, default=1.0), 1.0)
        count = len(self.labels)

        def x_at(i):
            return left + (w * i / max(count - 1, 1)) if count > 1 else left + w / 2.0

        def y_at(val):
            return bottom - ((max(0.0, float(val)) / maximum) * h * self._reveal)

        # Horizontal gridlines
        for g in range(4):
            gy = top + h * g / 3.0
            painter.setPen(QPen(QColor(palette["border"]), 1, Qt.DotLine))
            painter.drawLine(int(left), int(gy), int(right), int(gy))
            painter.setPen(QColor(palette["muted"]))
            tick = maximum * (3 - g) / 3.0
            painter.drawText(0, int(gy - 7), 36, 14, Qt.AlignRight | Qt.AlignVCenter, f"{tick:,.0f}")

        # Series lines
        for s in self.series:
            vals = s.get("values", [])
            if not vals:
                continue
            tok = s.get("color", "accent")
            col = QColor(tok) if isinstance(tok, str) and tok.startswith("#") else QColor(palette.get(tok, palette["accent"]))
            pts = [(x_at(i), y_at(v)) for i, v in enumerate(vals[:count])]
            path = QPainterPath()
            path.moveTo(*pts[0])
            for pt in pts[1:]:
                path.lineTo(*pt)
            painter.setPen(QPen(col, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            painter.drawPath(path)
            if len(pts) == 1:
                painter.setPen(Qt.NoPen)
                painter.setBrush(col)
                painter.drawEllipse(QPointF(*pts[0]), 4.0, 4.0)

        # X labels
        step = max(1, count // 7)
        painter.setPen(QColor(palette["secondary"]))
        for i in range(0, count, step):
            painter.drawText(int(x_at(i) - 24), bottom + 6, 48, 18, Qt.AlignCenter, str(self.labels[i]))

        # Hover cursor & tooltip
        if 0 <= self._hover_idx < count:
            hx = x_at(self._hover_idx)
            painter.setPen(QPen(QColor(palette["accent"]), 1.0, Qt.DashLine))
            painter.drawLine(QPointF(hx, top), QPointF(hx, bottom))
            parts = [str(self.labels[self._hover_idx])]
            for s in self.series:
                vals = s.get("values", [])
                if self._hover_idx < len(vals):
                    tok = s.get("color", "accent")
                    col = QColor(tok) if isinstance(tok, str) and tok.startswith("#") else QColor(palette.get(tok, palette["accent"]))
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(col)
                    painter.drawEllipse(QPointF(hx, y_at(vals[self._hover_idx])), 4.0, 4.0)
                    parts.append(f"{s.get('name', '')}: {int(round(vals[self._hover_idx]))}")
            tip = "  ·  ".join(parts)
            tw = max(120.0, painter.fontMetrics().horizontalAdvance(tip) + 18.0)
            tx = min(max(float(left), hx - tw / 2.0), float(right) - tw)
            rect = QRectF(tx, 2.0, tw, 22.0)
            bg = QColor(palette["panel"])
            bg.setAlpha(242)
            painter.setPen(QPen(QColor(palette["accent_border"]), 1.0))
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 7.0, 7.0)
            painter.setPen(QColor(palette["text"]))
            painter.drawText(rect, Qt.AlignCenter, tip)
