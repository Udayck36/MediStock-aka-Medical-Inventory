from PyQt5.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QVariantAnimation,
    pyqtProperty,
    pyqtSignal,
)
from PyQt5.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from config.constants import (
    APP_ICON_PATH,
    MODE_OFFLINE,
    MODE_ONLINE,
    SYNC_MODE_AUTO,
    SYNC_MODE_MANUAL,
)
from ui.components.animations import AnimatedProgressBar
from ui.styles import get_theme_palette


def _active_palette():
    app = QApplication.instance()
    theme = (app.property("medistock_theme") if app is not None else None) or "dark"
    accent = (app.property("medistock_accent_name") if app is not None else None) or "sage"
    return get_theme_palette(theme, accent)


def _blend(color_a, color_b, t):
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        round(color_a.red() + (color_b.red() - color_a.red()) * t),
        round(color_a.green() + (color_b.green() - color_a.green()) * t),
        round(color_a.blue() + (color_b.blue() - color_a.blue()) * t),
        round(color_a.alpha() + (color_b.alpha() - color_a.alpha()) * t),
    )


def _draw_nav_icon(painter, page_name, cx, cy, color, active=False):
    """Draw a crisp, resolution-independent vector icon centered at (cx, cy)."""
    pen_w = 1.65 if active else 1.45
    pen = QPen(color, pen_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)

    if page_name == "dashboard":
        # 2x2 rounded grid
        for dx in (-5.5, 1.5):
            for dy in (-5.5, 1.5):
                painter.drawRoundedRect(QRectF(cx + dx, cy + dy, 4.2, 4.2), 1.1, 1.1)
    elif page_name == "inventory":
        # Stacked box / capsule layers
        painter.drawRoundedRect(QRectF(cx - 5.5, cy - 5.0, 11.0, 10.0), 2.0, 2.0)
        painter.drawLine(QPointF(cx - 5.5, cy - 1.2), QPointF(cx + 5.5, cy - 1.2))
        painter.drawLine(QPointF(cx - 2.0, cy + 1.8), QPointF(cx + 2.0, cy + 1.8))
    elif page_name == "sales":
        # Upward trend arrow
        path = QPainterPath()
        path.moveTo(cx - 5.5, cy + 3.5)
        path.lineTo(cx - 1.0, cy - 0.8)
        path.lineTo(cx + 1.8, cy + 1.8)
        path.lineTo(cx + 5.5, cy - 3.5)
        painter.drawPath(path)
        painter.drawLine(QPointF(cx + 2.2, cy - 3.5), QPointF(cx + 5.5, cy - 3.5))
        painter.drawLine(QPointF(cx + 5.5, cy - 3.5), QPointF(cx + 5.5, cy - 0.2))
    elif page_name == "customers":
        # User silhouette
        painter.drawEllipse(QPointF(cx, cy - 2.6), 2.7, 2.7)
        painter.drawArc(QRectF(cx - 5.2, cy + 1.0, 10.4, 7.6), 15 * 16, 150 * 16)
    elif page_name == "credit":
        # Clock / ledger badge
        painter.drawEllipse(QPointF(cx, cy), 5.6, 5.6)
        painter.drawLine(QPointF(cx, cy), QPointF(cx, cy - 3.2))
        painter.drawLine(QPointF(cx, cy), QPointF(cx + 2.6, cy + 1.6))
    elif page_name == "analytics":
        # Vertical bar chart
        painter.drawLine(QPointF(cx - 4.5, cy + 5.0), QPointF(cx - 4.5, cy + 0.5))
        painter.drawLine(QPointF(cx, cy + 5.0), QPointF(cx, cy - 4.5))
        painter.drawLine(QPointF(cx + 4.5, cy + 5.0), QPointF(cx + 4.5, cy - 1.5))
        painter.drawLine(QPointF(cx - 6.0, cy + 5.0), QPointF(cx + 6.0, cy + 5.0))
    elif page_name == "reports":
        # Document with lines
        painter.drawRoundedRect(QRectF(cx - 4.6, cy - 5.8, 9.2, 11.6), 1.6, 1.6)
        painter.drawLine(QPointF(cx - 2.3, cy - 2.0), QPointF(cx + 2.3, cy - 2.0))
        painter.drawLine(QPointF(cx - 2.3, cy + 0.7), QPointF(cx + 2.3, cy + 0.7))
        painter.drawLine(QPointF(cx - 2.3, cy + 3.4), QPointF(cx + 0.9, cy + 3.4))
    else:
        # Settings gear ring
        painter.drawEllipse(QPointF(cx, cy), 4.9, 4.9)
        painter.drawEllipse(QPointF(cx, cy), 2.1, 2.1)
        for angle_deg in (0, 60, 120, 180, 240, 300):
            import math
            rad = math.radians(angle_deg)
            p1 = QPointF(cx + math.cos(rad) * 4.8, cy + math.sin(rad) * 4.8)
            p2 = QPointF(cx + math.cos(rad) * 6.3, cy + math.sin(rad) * 6.3)
            painter.drawLine(p1, p2)


class _SidebarNavButton(QPushButton):
    """Navigation button with crisp painted vector icon, smooth hover fade, and press feedback."""

    def __init__(self, label, page_name, parent=None):
        super().__init__(label, parent)
        self.page_name = page_name
        self.setObjectName("navButton")
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(True)
        self.setMinimumHeight(40)

        self._hover_progress = 0.0
        self._press_progress = 0.0

        self._hover_anim = QPropertyAnimation(self, b"hoverProgress", self)
        self._hover_anim.setDuration(165)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b"pressProgress", self)
        self._press_anim.setDuration(95)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_hover_progress(self):
        return self._hover_progress

    def set_hover_progress(self, value):
        self._hover_progress = float(value)
        self.update()

    hoverProgress = pyqtProperty(float, get_hover_progress, set_hover_progress)

    def get_press_progress(self):
        return self._press_progress

    def set_press_progress(self, value):
        self._press_progress = float(value)
        self.update()

    pressProgress = pyqtProperty(float, get_press_progress, set_press_progress)

    def enterEvent(self, event):
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_progress)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_progress)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press_anim.stop()
            self._press_anim.setStartValue(self._press_progress)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._press_anim.stop()
        self._press_anim.setStartValue(self._press_progress)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def hideEvent(self, event):
        self._hover_anim.stop()
        self._press_anim.stop()
        self._hover_progress = 0.0
        self._press_progress = 0.0
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = _active_palette()
        accent = QColor(palette["accent"])
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        active = bool(self.isChecked())

        # Smooth hover surface wash (subtle so active gliding pill stays distinct)
        if not active and (self._hover_progress > 0.01 or self._press_progress > 0.01):
            alpha = round(26 * self._hover_progress + 18 * self._press_progress)
            wash = QColor(palette["sidebar_text"])
            wash.setAlpha(alpha)
            painter.setPen(Qt.NoPen)
            painter.setBrush(wash)
            painter.drawRoundedRect(rect, 10.0, 10.0)
        elif active and self._press_progress > 0.01:
            press_wash = QColor(accent)
            press_wash.setAlpha(round(28 * self._press_progress))
            painter.setPen(Qt.NoPen)
            painter.setBrush(press_wash)
            painter.drawRoundedRect(rect, 10.0, 10.0)

        # Gentle press indent for tactile feedback
        shift_x = 1.8 * self._press_progress + (1.2 * self._hover_progress if not active else 0.0)

        # Crisp vector icon
        if active:
            icon_color = accent
        else:
            idle_icon = QColor(218, 227, 244, 175)
            hover_icon = QColor(palette["sidebar_text"])
            icon_color = _blend(idle_icon, hover_icon, self._hover_progress)
        _draw_nav_icon(painter, self.page_name, 19.0 + shift_x, rect.center().y(), icon_color, active=active)

        # Label typography
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        if active:
            text_color = QColor(palette["sidebar_text"])
        else:
            base_txt = QColor(225, 233, 247, 192)
            hover_txt = QColor(palette["sidebar_text"])
            text_color = _blend(base_txt, hover_txt, self._hover_progress)
        painter.setPen(text_color)
        text_rect = QRectF(36.0 + shift_x, rect.top(), max(0.0, rect.width() - 46.0 - shift_x), rect.height())
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self.text())


class _GlidingPill(QWidget):
    """Smooth theme-aware sliding background indicator behind the active sidebar button."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._accent_override = None
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.hide()

    def set_accent_color(self, hex_color):
        self._accent_override = hex_color or None
        self.update()

    def _accent(self):
        if self._accent_override:
            return QColor(self._accent_override)
        return QColor(_active_palette()["accent"])

    def move_to_button(self, button, animate=True):
        if button is None or button.height() <= 0:
            return
        target = QRect(button.x(), button.y(), button.width(), button.height())
        if not self.isVisible() or not animate or not self.parentWidget().isVisible():
            self._anim.stop()
            self.setGeometry(target)
            self.show()
            self.lower()
            return
        self.show()
        self.lower()
        self._anim.stop()
        self._anim.setStartValue(self.geometry())
        self._anim.setEndValue(target)
        self._anim.start()

    def hideEvent(self, event):
        self._anim.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect())
        accent = self._accent()

        fill = QColor(accent)
        fill.setAlpha(46)
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 10.0, 10.0)

        border = QColor(accent)
        border.setAlpha(122)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10.0, 10.0)

        bar = QRectF(0.0, 7.0, 3.5, max(8.0, rect.height() - 14.0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(bar, 1.75, 1.75)


class ModeToggleButton(QPushButton):
    """Animated Offline/Online mode toggle button fully driven by active theme palette."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("modeToggleButton")
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(True)
        self.setMinimumHeight(42)

        self._mode = MODE_OFFLINE
        self._busy = False
        self._user_email = None
        self._online_progress = 0.0
        self._hover_progress = 0.0
        self._pulse_phase = 0.0

        self._mode_anim = QPropertyAnimation(self, b"onlineProgress", self)
        self._mode_anim.setDuration(240)
        self._mode_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._hover_anim = QPropertyAnimation(self, b"hoverProgress", self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setStartValue(0.0)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setDuration(900)
        self._pulse_anim.setLoopCount(-1)
        self._pulse_anim.setEasingCurve(QEasingCurve.InOutSine)
        self._pulse_anim.valueChanged.connect(self._on_pulse_tick)

        self._sync_text_and_tooltip()

    def _on_pulse_tick(self, value):
        self._pulse_phase = float(value)
        self.update()

    def get_online_progress(self):
        return self._online_progress

    def set_online_progress(self, value):
        self._online_progress = float(value)
        self.update()

    onlineProgress = pyqtProperty(float, get_online_progress, set_online_progress)

    def get_hover_progress(self):
        return self._hover_progress

    def set_hover_progress(self, value):
        self._hover_progress = float(value)
        self.update()

    hoverProgress = pyqtProperty(float, get_hover_progress, set_hover_progress)

    def mode(self):
        return self._mode

    def set_mode_state(self, mode, user_email=None, busy=False):
        self._mode = MODE_ONLINE if mode == MODE_ONLINE else MODE_OFFLINE
        self._user_email = user_email
        self._busy = bool(busy)
        self.setChecked(self._mode == MODE_ONLINE)
        self.setProperty("online", self._mode == MODE_ONLINE)
        self._sync_text_and_tooltip()

        if self._busy and self.isVisible():
            if self._pulse_anim.state() != QVariantAnimation.Running:
                self._pulse_anim.start()
        else:
            self._pulse_anim.stop()
            self._pulse_phase = 0.0

        target = 1.0 if self._mode == MODE_ONLINE else 0.0
        if not self.isVisible():
            self._mode_anim.stop()
            self._online_progress = target
            self.update()
        else:
            self._mode_anim.stop()
            self._mode_anim.setStartValue(self._online_progress)
            self._mode_anim.setEndValue(target)
            self._mode_anim.start()

    def _sync_text_and_tooltip(self):
        if self._busy:
            self.setText("CONNECTING…")
            self.setToolTip("Verifying Firebase session…")
        elif self._mode == MODE_ONLINE:
            self.setText("ONLINE MODE")
            email_note = f" ({self._user_email})" if self._user_email else ""
            self.setToolTip(f"Online Mode active{email_note} — click to switch to Offline Mode")
        else:
            self.setText("OFFLINE MODE")
            self.setToolTip("Offline Mode active (SQLite) — click to sign in for Online Mode")

    def enterEvent(self, event):
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_progress)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_progress)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self._mode_anim.stop()
        self._hover_anim.stop()
        self._pulse_anim.stop()
        self._hover_progress = 0.0
        self._pulse_phase = 0.0
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = _active_palette()
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        t = self._online_progress
        h = self._hover_progress

        active_tint = QColor(palette["success"])
        bg_off = QColor(palette["sidebar_card"])
        bg_on = _blend(bg_off, active_tint, 0.20)
        bg = _blend(bg_off, bg_on, t)
        if h > 0.01:
            bg = bg.lighter(100 + round(14 * h))

        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, 11.0, 11.0)

        border_off = QColor(255, 255, 255, 40)
        border_on = QColor(active_tint)
        border_mix = max(t, h * 0.55)
        border = _blend(border_off, border_on, border_mix)
        border.setAlpha(round(135 + 100 * border_mix))
        painter.setPen(QPen(border, 1.25))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, 11.0, 11.0)

        # Left mode icon
        icon_center = QPointF(rect.left() + 20.0, rect.center().y())
        idle_icon = QColor(218, 227, 244, 185)
        hover_icon = QColor(palette["sidebar_text"])
        icon_color = active_tint if t > 0.5 else _blend(idle_icon, hover_icon, h)

        painter.setPen(QPen(icon_color, 1.6, Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        if t >= 0.5:
            painter.drawArc(QRectF(icon_center.x() - 7, icon_center.y() - 5, 14, 14), 35 * 16, 110 * 16)
            painter.drawArc(QRectF(icon_center.x() - 4.5, icon_center.y() - 2, 9, 9), 35 * 16, 110 * 16)
            painter.setBrush(icon_color)
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(QPointF(icon_center.x(), icon_center.y() + 4.5), 2.0, 2.0)
        else:
            painter.drawArc(QRectF(icon_center.x() - 6.0, icon_center.y() - 5.5, 12.0, 12.0), 125 * 16, 290 * 16)
            painter.drawLine(QPointF(icon_center.x(), icon_center.y() - 7.0), QPointF(icon_center.x(), icon_center.y() - 1.0))

        # Mode label text
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(palette["sidebar_text"]))
        text_rect = QRectF(rect.left() + 34.0, rect.top(), max(0.0, rect.width() - 62.0), rect.height())
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self.text())

        # Right status dot (gentle glow when online or pulsing while connecting)
        dot_center = QPointF(rect.right() - 17.0, rect.center().y())
        halo_strength = t
        if self._busy:
            import math
            halo_strength = 0.35 + 0.65 * abs(math.sin(self._pulse_phase * math.pi))
        if halo_strength > 0.12:
            halo_color = QColor(palette["warning"] if self._busy else active_tint)
            halo = QRadialGradient(dot_center, 11.0)
            c0 = QColor(halo_color)
            c0.setAlpha(round(125 * halo_strength))
            c1 = QColor(halo_color)
            c1.setAlpha(0)
            halo.setColorAt(0.0, c0)
            halo.setColorAt(1.0, c1)
            painter.setPen(Qt.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(dot_center, 11.0, 11.0)

        dot_off = QColor(218, 227, 244, 130)
        dot_on = QColor(palette["warning"] if self._busy else active_tint)
        dot_color = _blend(dot_off, dot_on, 1.0 if self._busy else t)
        painter.setPen(Qt.NoPen)
        painter.setBrush(dot_color)
        painter.drawEllipse(dot_center, 4.2, 4.2)


class SidebarSyncToggle(QWidget):
    """Animated sliding-pill toggle for AUTO SYNC / MANUAL mode inside the sidebar."""

    mode_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebarSyncSegment")
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._mode = SYNC_MODE_AUTO
        self._pill_rect = QRectF()

        self._pill_anim = QPropertyAnimation(self, b"pillRect", self)
        self._pill_anim.setDuration(210)
        self._pill_anim.setEasingCurve(QEasingCurve.OutCubic)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)

        self.auto_sync_button = QPushButton("AUTO SYNC")
        self.auto_sync_button.setObjectName("sidebarSyncModeBtn")
        self.auto_sync_button.setCursor(Qt.PointingHandCursor)
        self.auto_sync_button.setCheckable(True)
        self.auto_sync_button.setFixedHeight(26)
        self.auto_sync_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.auto_sync_button.setToolTip("Automatically sync local changes to Firebase when online")
        self.auto_sync_button.clicked.connect(lambda: self._select(SYNC_MODE_AUTO, emit=True))

        self.manual_sync_button = QPushButton("MANUAL")
        self.manual_sync_button.setObjectName("sidebarSyncModeBtn")
        self.manual_sync_button.setCursor(Qt.PointingHandCursor)
        self.manual_sync_button.setCheckable(True)
        self.manual_sync_button.setFixedHeight(26)
        self.manual_sync_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.manual_sync_button.setToolTip("Save locally only; upload only when you click Sync Now")
        self.manual_sync_button.clicked.connect(lambda: self._select(SYNC_MODE_MANUAL, emit=True))

        layout.addWidget(self.auto_sync_button, 1)
        layout.addWidget(self.manual_sync_button, 1)
        self.set_mode(SYNC_MODE_AUTO, animate=False)

    def get_pill_rect(self):
        return self._pill_rect

    def set_pill_rect(self, rect):
        self._pill_rect = QRectF(rect)
        self.update()

    pillRect = pyqtProperty(QRectF, get_pill_rect, set_pill_rect)

    def _select(self, mode, emit=False):
        clean = SYNC_MODE_AUTO if mode == SYNC_MODE_AUTO else SYNC_MODE_MANUAL
        self.set_mode(clean, animate=True)
        if emit:
            self.mode_selected.emit(clean)

    def set_mode(self, mode, animate=True):
        self._mode = SYNC_MODE_AUTO if mode == SYNC_MODE_AUTO else SYNC_MODE_MANUAL
        for btn, is_active in (
            (self.auto_sync_button, self._mode == SYNC_MODE_AUTO),
            (self.manual_sync_button, self._mode == SYNC_MODE_MANUAL),
        ):
            btn.setChecked(is_active)
            btn.setProperty("active", is_active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        target_btn = self.auto_sync_button if self._mode == SYNC_MODE_AUTO else self.manual_sync_button
        target = QRectF(target_btn.geometry())
        if not self.isVisible() or not animate or self._pill_rect.isNull() or target.isNull():
            self._pill_anim.stop()
            if not target.isNull():
                self._pill_rect = target
            self.update()
        else:
            self._pill_anim.stop()
            self._pill_anim.setStartValue(self._pill_rect)
            self._pill_anim.setEndValue(target)
            self._pill_anim.start()

    def showEvent(self, event):
        super().showEvent(event)
        target_btn = self.auto_sync_button if self._mode == SYNC_MODE_AUTO else self.manual_sync_button
        if target_btn.width() > 0:
            self._pill_rect = QRectF(target_btn.geometry())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        target_btn = self.auto_sync_button if self._mode == SYNC_MODE_AUTO else self.manual_sync_button
        if target_btn.width() > 0:
            self._pill_rect = QRectF(target_btn.geometry())

    def hideEvent(self, event):
        self._pill_anim.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = _active_palette()
        accent = QColor(palette["accent"])

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(255, 255, 255, 32), 1.0))
        painter.setBrush(QColor(palette["sidebar_segment"]))
        painter.drawRoundedRect(outer, 8.0, 8.0)

        if not self._pill_rect.isNull():
            painter.setPen(Qt.NoPen)
            painter.setBrush(accent)
            painter.drawRoundedRect(self._pill_rect, 6.0, 6.0)


class _SyncStatusCard(QFrame):
    """Theme-aware sync status card supporting subtle success/error border flash feedback."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebarSyncCard")
        self._flash_alpha = 0.0
        self._flash_kind = "success"
        self._flash_anim = QVariantAnimation(self)
        self._flash_anim.setDuration(560)
        self._flash_anim.setStartValue(1.0)
        self._flash_anim.setEndValue(0.0)
        self._flash_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._flash_anim.valueChanged.connect(self._on_flash_tick)

    def _on_flash_tick(self, value):
        self._flash_alpha = float(value)
        self.update()

    def flash(self, kind="success"):
        self._flash_kind = "error" if kind == "error" else "success"
        if not self.isVisible():
            return
        self._flash_anim.stop()
        self._flash_anim.start()

    def hideEvent(self, event):
        self._flash_anim.stop()
        self._flash_alpha = 0.0
        super().hideEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._flash_alpha <= 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = _active_palette()
        glow = QColor(palette["danger"] if self._flash_kind == "error" else palette["success"])
        glow.setAlpha(round(190 * self._flash_alpha))
        painter.setPen(QPen(glow, 1.8))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0), 10.5, 10.5)


class Sidebar(QWidget):
    navigation_requested = pyqtSignal(str)
    mode_toggle_requested = pyqtSignal()
    quick_jump_requested = pyqtSignal()
    switch_account_requested = pyqtSignal()
    logout_requested = pyqtSignal()
    sync_now_requested = pyqtSignal()
    sync_mode_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(232)
        self.buttons = {}
        self._active_page = None
        self._pill = _GlidingPill(self)
        self._sync_mode = SYNC_MODE_AUTO

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(14, 12, 14, 10)
        self.main_layout.setSpacing(3)

        # ---- Brand Header ----
        brand = QHBoxLayout()
        brand.setSpacing(10)
        icon = QLabel()
        icon.setObjectName("brandIcon")
        icon.setFixedSize(40, 40)
        icon.setAlignment(Qt.AlignCenter)
        pixmap = QIcon(str(APP_ICON_PATH)).pixmap(28, 28)
        if pixmap.isNull():
            icon.setText("M")
        else:
            icon.setPixmap(pixmap)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        name = QLabel("MediStock")
        name.setObjectName("brandName")
        sub = QLabel("MEDICAL INVENTORY")
        sub.setObjectName("brandSubtitle")
        brand_text.addWidget(name)
        brand_text.addWidget(sub)
        brand.addWidget(icon)
        brand.addLayout(brand_text, 1)
        self.main_layout.addLayout(brand)
        self.main_layout.addSpacing(6)

        # ---- Quick Jump ----
        self.quick_jump_button = QPushButton("⌘K   Quick Jump…")
        self.quick_jump_button.setObjectName("quickJumpButton")
        self.quick_jump_button.setCursor(Qt.PointingHandCursor)
        self.quick_jump_button.setToolTip("Search pages, medicines, barcodes, and actions (Ctrl+K)")
        self.quick_jump_button.clicked.connect(lambda: self.quick_jump_requested.emit())
        self.main_layout.addWidget(self.quick_jump_button)
        self.main_layout.addSpacing(3)

        # ---- Navigation Section ----
        section = QLabel("WORKSPACE")
        section.setObjectName("sidebarSectionLabel")
        self.main_layout.addWidget(section)

        items = [
            ("Dashboard", "dashboard"),
            ("Inventory", "inventory"),
            ("Sales", "sales"),
            ("Customers", "customers"),
            ("Credit", "credit"),
            ("Analytics", "analytics"),
            ("Reports", "reports"),
        ]
        for label, page_name in items:
            self.add_navigation_button(label, page_name)

        self.main_layout.addStretch()

        separator = QFrame()
        separator.setFrameShape(QFrame.HLine)
        separator.setObjectName("sidebarSeparator")
        self.main_layout.addWidget(separator)
        self.add_navigation_button("Settings", "settings")

        mode_separator = QFrame()
        mode_separator.setFrameShape(QFrame.HLine)
        mode_separator.setObjectName("sidebarSeparator")
        self.main_layout.addWidget(mode_separator)

        # ---- Application Mode ----
        mode_heading = QLabel("APPLICATION MODE")
        mode_heading.setObjectName("sidebarModeLabel")
        self.main_layout.addWidget(mode_heading)

        self.mode_toggle_button = ModeToggleButton(self)
        self.mode_toggle_button.setFixedHeight(38)
        self.mode_toggle_button.clicked.connect(
            lambda checked=False: self.mode_toggle_requested.emit()
        )
        self.main_layout.addWidget(self.mode_toggle_button)

        # ---- User Profile Card ----
        self.profile_card = QFrame()
        self.profile_card.setObjectName("sidebarProfileCard")
        self.profile_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        prof_layout = QHBoxLayout(self.profile_card)
        prof_layout.setContentsMargins(8, 6, 8, 6)
        prof_layout.setSpacing(8)

        self.avatar_badge = QLabel("G")
        self.avatar_badge.setObjectName("sidebarAvatarBadge")
        self.avatar_badge.setFixedSize(28, 28)
        self.avatar_badge.setAlignment(Qt.AlignCenter)

        prof_text = QVBoxLayout()
        prof_text.setSpacing(1)
        self.mode_account_label = QLabel("Guest Mode · Local Workspace")
        self.mode_account_label.setObjectName("sidebarModeSubtext")
        self.mode_account_label.setWordWrap(True)
        self.profile_sub_label = QLabel("Local-only profile")
        self.profile_sub_label.setObjectName("sidebarProfileSub")
        prof_text.addWidget(self.mode_account_label)
        prof_text.addWidget(self.profile_sub_label)

        prof_layout.addWidget(self.avatar_badge)
        prof_layout.addLayout(prof_text, 1)
        self.main_layout.addWidget(self.profile_card)

        # ---- Local Mode / Cloud Sync Panel ----
        self.sync_card = _SyncStatusCard(self)
        self.sync_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        sync_card_layout = QVBoxLayout(self.sync_card)
        sync_card_layout.setContentsMargins(9, 7, 9, 7)
        sync_card_layout.setSpacing(5)

        # Guest-only LOCAL MODE section
        self.local_mode_badge = QLabel("● LOCAL MODE")
        self.local_mode_badge.setObjectName("sidebarLocalBadge")
        self.local_mode_badge.setAlignment(Qt.AlignCenter)
        sync_card_layout.addWidget(self.local_mode_badge)

        self.local_storage_label = QLabel("Local SQLite · Cloud sync disabled")
        self.local_storage_label.setObjectName("sidebarSyncMeta")
        self.local_storage_label.setWordWrap(True)
        self.local_storage_label.setAlignment(Qt.AlignCenter)
        sync_card_layout.addWidget(self.local_storage_label)

        # Authenticated-only cloud sync section
        self.auth_sync_panel = QWidget()
        auth_sync_layout = QVBoxLayout(self.auth_sync_panel)
        auth_sync_layout.setContentsMargins(0, 0, 0, 0)
        auth_sync_layout.setSpacing(5)

        conn_row = QHBoxLayout()
        conn_row.setContentsMargins(0, 0, 0, 0)
        conn_row.setSpacing(4)
        self.connectivity_label = QLabel("● Checking…")
        self.connectivity_label.setObjectName("sidebarConnectivityLabel")
        self.pending_label = QLabel("0 pending")
        self.pending_label.setObjectName("sidebarPendingBadge")
        self.pending_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        conn_row.addWidget(self.connectivity_label, 1)
        conn_row.addWidget(self.pending_label)
        auth_sync_layout.addLayout(conn_row)

        # Animated sliding-pill Auto Sync / Manual Sync toggle inside left sidebar
        self.sync_segment = SidebarSyncToggle(self.auth_sync_panel)
        self.auto_sync_button = self.sync_segment.auto_sync_button
        self.manual_sync_button = self.sync_segment.manual_sync_button
        self.sync_segment.mode_selected.connect(self._emit_sync_mode)
        auth_sync_layout.addWidget(self.sync_segment)

        self.sync_status_label = QLabel("Cloud sync ready")
        self.sync_status_label.setObjectName("sidebarSyncMeta")
        self.sync_status_label.setWordWrap(True)
        auth_sync_layout.addWidget(self.sync_status_label)

        self.last_sync_label = QLabel("Last sync: Never")
        self.last_sync_label.setObjectName("sidebarSyncMeta")
        self.last_sync_label.setWordWrap(True)
        auth_sync_layout.addWidget(self.last_sync_label)

        self.sync_progress_bar = AnimatedProgressBar()
        self.sync_progress_bar.setObjectName("sidebarSyncProgress")
        self.sync_progress_bar.setTextVisible(False)
        self.sync_progress_bar.setRange(0, 100)
        self.sync_progress_bar.hide()
        auth_sync_layout.addWidget(self.sync_progress_bar)

        self.sync_now_button = QPushButton("↻  Sync Now")
        self.sync_now_button.setObjectName("sidebarSyncNowButton")
        self.sync_now_button.setCursor(Qt.PointingHandCursor)
        self.sync_now_button.setMinimumHeight(30)
        self.sync_now_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.sync_now_button.setToolTip("Synchronize pending changes with Firebase Firestore")
        self.sync_now_button.clicked.connect(lambda: self.sync_now_requested.emit())
        auth_sync_layout.addWidget(self.sync_now_button)

        sync_card_layout.addWidget(self.auth_sync_panel)
        self.auth_sync_panel.hide()
        self.main_layout.addWidget(self.sync_card)

        # ---- Account Action Buttons ----
        account_actions = QHBoxLayout()
        account_actions.setSpacing(6)
        self.switch_account_button = QPushButton("⇄  Switch")
        self.switch_account_button.setObjectName("sidebarAccountButton")
        self.switch_account_button.setCursor(Qt.PointingHandCursor)
        self.switch_account_button.setToolTip("Switch workspace or add account without logging out")
        self.switch_account_button.clicked.connect(lambda: self.switch_account_requested.emit())

        self.logout_button = QPushButton("⏻  Logout")
        self.logout_button.setObjectName("sidebarLogoutButton")
        self.logout_button.setCursor(Qt.PointingHandCursor)
        self.logout_button.setToolTip("Sign out of current Firebase account and switch to Guest Mode")
        self.logout_button.clicked.connect(lambda: self.logout_requested.emit())

        account_actions.addWidget(self.switch_account_button, 1)
        account_actions.addWidget(self.logout_button, 1)
        self.main_layout.addLayout(account_actions)
        self.sync_now_button.hide()
        self.logout_button.hide()

        footer = QLabel("MEDISTOCK DESKTOP")
        footer.setObjectName("sidebarFooter")
        footer.setAlignment(Qt.AlignCenter)
        self.main_layout.addWidget(footer)

    def add_navigation_button(self, label, page_name):
        button = _SidebarNavButton(label, page_name, self)
        button.clicked.connect(
            lambda checked=False, name=page_name: self.navigation_requested.emit(name)
        )
        self.buttons[page_name] = button
        self.main_layout.addWidget(button)

    def set_active_page(self, page_name):
        self._active_page = page_name
        self.setProperty("inventoryMode", page_name == "inventory")
        self.style().unpolish(self)
        self.style().polish(self)
        for name, button in self.buttons.items():
            active = name == page_name
            button.setChecked(active)
            button.setProperty("active", active)
            button.style().unpolish(button)
            button.style().polish(button)
            button.update()
        app = QApplication.instance()
        if app is not None:
            self._pill.set_accent_color(app.property("medistock_accent"))
        self._pill.move_to_button(self.buttons.get(page_name), animate=True)

    def _emit_sync_mode(self, mode):
        clean = SYNC_MODE_AUTO if mode == SYNC_MODE_AUTO else SYNC_MODE_MANUAL
        self._apply_sync_mode_buttons(clean)
        self.sync_mode_changed.emit(clean)

    def _apply_sync_mode_buttons(self, mode):
        self._sync_mode = SYNC_MODE_AUTO if mode == SYNC_MODE_AUTO else SYNC_MODE_MANUAL
        self.sync_segment.set_mode(self._sync_mode, animate=True)

    def flash_feedback(self, kind="success"):
        """Show subtle theme-aware success/error border feedback on the sync card."""
        if hasattr(self, "sync_card"):
            self.sync_card.flash(kind)

    def update_sync_panel(self, state):
        """Update sidebar sync controls, connectivity, pending count, progress, and last sync."""
        if not isinstance(state, dict):
            return
        is_guest = bool(state.get("is_guest", True))
        if is_guest:
            self.local_mode_badge.setVisible(True)
            self.local_storage_label.setVisible(True)
            self.auth_sync_panel.setVisible(False)
            self.sync_now_button.setVisible(False)
            return

        self.local_mode_badge.setVisible(False)
        self.local_storage_label.setVisible(False)
        self.auth_sync_panel.setVisible(True)

        connected = bool(state.get("is_connected", False))
        checked = bool(state.get("connectivity_checked", False))
        if not checked:
            self.connectivity_label.setText("● Checking…")
            self.connectivity_label.setProperty("online", "")
        elif connected:
            self.connectivity_label.setText("● Online")
            self.connectivity_label.setProperty("online", "true")
        else:
            self.connectivity_label.setText("● Offline")
            self.connectivity_label.setProperty("online", "false")
        self.connectivity_label.style().unpolish(self.connectivity_label)
        self.connectivity_label.style().polish(self.connectivity_label)

        pending = int(state.get("pending_count", 0) or 0)
        self.pending_label.setText(f"{pending} pending" if pending != 1 else "1 pending")
        self.pending_label.setProperty("hasPending", "true" if pending > 0 else "false")
        self.pending_label.style().unpolish(self.pending_label)
        self.pending_label.style().polish(self.pending_label)

        sync_mode = state.get("sync_mode") or SYNC_MODE_AUTO
        self._apply_sync_mode_buttons(sync_mode)

        last_synced = state.get("last_synced_at")
        if last_synced:
            self.last_sync_label.setText(
                f"Last sync: {str(last_synced)[:19].replace('T', ' ')}"
            )
        else:
            self.last_sync_label.setText("Last sync: Never")

        is_syncing = bool(state.get("is_syncing", False))
        sync_status = str(state.get("sync_status") or "idle")
        if is_syncing:
            done = int(state.get("progress_done", 0) or 0)
            total = int(state.get("progress_total", 0) or 0)
            if total > 0:
                self.sync_progress_bar.setRange(0, total)
                self.sync_progress_bar.set_smooth_value(min(done, total))
                self.sync_status_label.setText(f"Syncing {done}/{total}…")
            else:
                self.sync_progress_bar.setRange(0, 0)
                self.sync_status_label.setText("Syncing with cloud…")
            self.sync_progress_bar.setVisible(True)
        else:
            self.sync_progress_bar.setVisible(False)
            if sync_status == "failed":
                self.sync_status_label.setText("Sync failed · Kept locally")
            elif not connected:
                self.sync_status_label.setText(
                    "Offline · Auto-retry later"
                    if sync_mode == SYNC_MODE_AUTO
                    else "Offline · Stored locally"
                )
            elif pending > 0:
                self.sync_status_label.setText(
                    "Auto sync queued…"
                    if sync_mode == SYNC_MODE_AUTO
                    else "Manual sync · Click Sync Now"
                )
            elif last_synced:
                self.sync_status_label.setText("Up to date · Cloud synced")
            else:
                self.sync_status_label.setText("Cloud sync ready")

        # Show Sync Now button when Manual Sync is selected
        show_sync_now = (sync_mode == SYNC_MODE_MANUAL)
        self.sync_now_button.setVisible(show_sync_now)
        self.sync_now_button.setEnabled(not is_syncing)
        self.sync_now_button.setText("Syncing…" if is_syncing else "↻  Sync Now")

    def set_mode_state(
        self,
        mode,
        user_email=None,
        busy=False,
        authenticated=False,
        has_saved_accounts=False,
        workspace_uid=None,
        operational_status=None,
        pending_sync=0,
        last_synced_at=None,
        sync_state=None,
    ):
        self.mode_toggle_button.set_mode_state(mode, user_email=user_email, busy=busy)
        is_guest = (workspace_uid == "guest") or (workspace_uid is None and not authenticated and mode != MODE_ONLINE)
        if busy:
            self.avatar_badge.setText("…")
            self.mode_account_label.setText("Validating Firebase session…")
            self.profile_sub_label.setText("Please wait…")
            self.sync_status_label.setText("Validating workspace…")
        elif is_guest:
            self.avatar_badge.setText("G")
            self.mode_account_label.setText("Guest Mode · Local Workspace")
            self.profile_sub_label.setText("No cloud account")
            self.local_storage_label.setText("Local SQLite · Cloud sync disabled")
        elif operational_status:
            ident = user_email or "Account"
            self.avatar_badge.setText(ident[0].upper())
            self.mode_account_label.setText(f"{operational_status} · {ident}")
            self.profile_sub_label.setText("Authenticated account")
        elif mode == MODE_ONLINE:
            ident = user_email or "Firebase cloud connected"
            self.avatar_badge.setText(ident[0].upper())
            self.mode_account_label.setText(ident)
            self.profile_sub_label.setText("Cloud connected")
        elif authenticated and user_email:
            self.avatar_badge.setText(user_email[0].upper())
            self.mode_account_label.setText(f"Offline · {user_email}")
            self.profile_sub_label.setText("Authenticated offline")
        else:
            self.avatar_badge.setText("L")
            self.mode_account_label.setText("Local SQLite active")
            self.profile_sub_label.setText("Local storage")

        if sync_state is not None:
            self.update_sync_panel(sync_state)
        elif is_guest:
            self.update_sync_panel({"is_guest": True})
        else:
            self.update_sync_panel({
                "is_guest": False,
                "is_connected": (mode == MODE_ONLINE),
                "connectivity_checked": True,
                "sync_mode": self._sync_mode,
                "pending_count": int(pending_sync or 0),
                "last_synced_at": last_synced_at,
                "sync_status": "pending" if pending_sync else ("synced" if last_synced_at else "idle"),
                "is_syncing": False,
            })

        show_logout = bool((authenticated or mode == MODE_ONLINE) and not is_guest)
        self.switch_account_button.setVisible(not busy)
        self.logout_button.setVisible(show_logout and not busy)

    def refresh_theme(self):
        """Repolish and repaint all custom-painted sidebar widgets immediately on theme change."""
        app = QApplication.instance()
        accent = app.property("medistock_accent") if app is not None else None
        self._pill.set_accent_color(accent)
        self._pill.update()
        self.mode_toggle_button.update()
        self.sync_segment.update()
        self.sync_card.update()
        for widget in (
            self,
            self.profile_card,
            self.avatar_badge,
            self.connectivity_label,
            self.pending_label,
            self.local_mode_badge,
            self.sync_now_button,
            self.switch_account_button,
            self.logout_button,
            self.quick_jump_button,
            self.auto_sync_button,
            self.manual_sync_button,
        ):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
        for btn in self.buttons.values():
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self._active_page in self.buttons:
            self._pill.move_to_button(self.buttons[self._active_page], animate=False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._active_page in self.buttons:
            self._pill.move_to_button(self.buttons[self._active_page], animate=False)

    def set_density(self, density):
        button_height = 32 if density == "compact" else 36
        for button in self.buttons.values():
            button.setMinimumHeight(button_height)
        if self._active_page in self.buttons:
            self._pill.move_to_button(self.buttons[self._active_page], animate=False)

    def set_accent(self, color):
        # Do NOT override global QSS with self.setStyleSheet(); rely on centralized theme stylesheet.
        self._pill.set_accent_color(color)
        self.refresh_theme()
