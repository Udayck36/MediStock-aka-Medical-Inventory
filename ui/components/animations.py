from PyQt5.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    QVariantAnimation,
    Qt,
    pyqtProperty,
    pyqtSignal,
)
from PyQt5.QtGui import (
    QColor,
    QCursor,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QWidget,
)


from ui.styles import get_theme_palette


def _active_palette():
    app = QApplication.instance()
    theme = (app.property("medistock_theme") if app is not None else None) or "dark"
    accent = (app.property("medistock_accent_name") if app is not None else None) or "sage"
    return get_theme_palette(theme, accent), theme == "dark"


def _active_accent_hex():
    palette, _ = _active_palette()
    return palette["accent"]


def _is_dark_theme():
    _, is_dark = _active_palette()
    return is_dark


class _TransitionOverlay(QWidget):
    """Lightweight snapshot cross-fade + micro-slide overlay for iOS-smooth transitions."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.old_pixmap = None
        self.new_pixmap = None
        self.progress = 0.0
        self.direction = 1
        self.hide()

    def paintEvent(self, event):
        if self.old_pixmap is None or self.new_pixmap is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        p = max(0.0, min(1.0, self.progress))
        slide = 20.0 * self.direction

        # Outgoing page softens out smoothly and drifts away
        painter.setOpacity((1.0 - p) ** 1.4)
        painter.drawPixmap(QPointF(-slide * p, 0.0), self.old_pixmap)

        # Incoming page rises in quickly and settles into place
        painter.setOpacity(p ** 0.85)
        painter.drawPixmap(QPointF(slide * (1.0 - p), 0.0), self.new_pixmap)


class SmoothStackedWidget(QStackedWidget):
    """QStackedWidget with 60fps iOS-like cross-fade and directional slide."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._overlay = _TransitionOverlay(self)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(260)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.OutQuart)
        self._anim.valueChanged.connect(self._on_step)
        self._anim.finished.connect(self._on_finished)

    def _on_step(self, value):
        self._overlay.progress = float(value)
        self._overlay.update()

    def _on_finished(self):
        self._overlay.hide()
        self._overlay.old_pixmap = None
        self._overlay.new_pixmap = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._overlay.setGeometry(self.rect())

    def hideEvent(self, event):
        if self._anim.state() == QVariantAnimation.Running:
            self._anim.stop()
            self._on_finished()
        super().hideEvent(event)

    def switch_to(self, widget):
        target_index = self.indexOf(widget)
        if target_index < 0:
            return
        current_index = self.currentIndex()
        if current_index == target_index:
            return

        current_widget = self.currentWidget()
        if not self.isVisible() or current_widget is None or self.width() <= 0:
            self.setCurrentIndex(target_index)
            return

        if self._anim.state() == QVariantAnimation.Running:
            self._anim.stop()
            old_pixmap = self._overlay.grab()
        else:
            old_pixmap = current_widget.grab()

        direction = 1 if target_index > current_index else -1
        self.setCurrentIndex(target_index)
        widget.resize(self.size())
        new_pixmap = widget.grab()

        self._overlay.old_pixmap = old_pixmap
        self._overlay.new_pixmap = new_pixmap
        self._overlay.direction = direction
        self._overlay.progress = 0.0
        self._overlay.setGeometry(self.rect())
        self._overlay.show()
        self._overlay.raise_()
        self._anim.start()


class InteractiveCard(QFrame):
    """QFrame with cursor-following radial specular spotlight and smooth hover glow."""

    clicked = pyqtSignal()

    def __init__(self, parent=None, clickable=False, corner_radius=12):
        super().__init__(parent)
        self._clickable = clickable
        self._corner_radius = corner_radius
        self._hover_progress = 0.0
        self._cursor_local = QPointF(-1.0, -1.0)
        self._pressed = False
        self._hovered = False

        self.setMouseTracking(True)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)

        self._hover_anim = QPropertyAnimation(self, b"hoverProgress", self)
        self._hover_anim.setDuration(200)
        self._hover_anim.setEasingCurve(QEasingCurve.OutQuart)
        self._filter_installed = False
        self._cached_theme_key = None
        self._cached_accent = QColor("#36C6A7")
        self._cached_is_dark = True

    def showEvent(self, event):
        super().showEvent(event)
        app = QApplication.instance()
        if app is not None and not self._filter_installed:
            app.installEventFilter(self)
            self._filter_installed = True

    def hideEvent(self, event):
        app = QApplication.instance()
        if app is not None and self._filter_installed:
            app.removeEventFilter(self)
            self._filter_installed = False
        self._hover_anim.stop()
        self._hovered = False
        self._pressed = False
        self._hover_progress = 0.0
        super().hideEvent(event)

    def get_hover_progress(self):
        return self._hover_progress

    def set_hover_progress(self, value):
        self._hover_progress = float(value)
        self.update()

    hoverProgress = pyqtProperty(float, get_hover_progress, set_hover_progress)

    def _animate_hover(self, target):
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_progress)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseMove and self.isVisible():
            local = self.mapFromGlobal(QCursor.pos())
            inside = self.rect().contains(local)
            if inside:
                prev = self._cursor_local
                moved = (
                    prev.x() < 0
                    or abs(local.x() - prev.x()) + abs(local.y() - prev.y()) >= 2.0
                )
                self._cursor_local = QPointF(local)
                if not self._hovered:
                    self._hovered = True
                    self._animate_hover(1.0)
                elif moved:
                    self.update()
            elif self._hovered:
                self._hovered = False
                self._animate_hover(0.0)
        return super().eventFilter(watched, event)

    def enterEvent(self, event):
        self._hovered = True
        self._cursor_local = QPointF(self.mapFromGlobal(QCursor.pos()))
        self._animate_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if self._clickable and event.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self.update()
        if (
            self._clickable
            and was_pressed
            and event.button() == Qt.LeftButton
            and self.rect().contains(event.pos())
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._hover_progress <= 0.01 and not self._pressed:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(rect, self._corner_radius, self._corner_radius)
        painter.setClipPath(clip)

        app = QApplication.instance()
        theme = (app.property("medistock_theme") if app is not None else None) or "dark"
        accent_name = (app.property("medistock_accent_name") if app is not None else None) or "sage"
        key = (theme, accent_name)
        if key != self._cached_theme_key:
            self._cached_theme_key = key
            palette = get_theme_palette(theme, accent_name)
            self._cached_accent = QColor(palette["accent"])
            self._cached_is_dark = theme == "dark"
        accent = self._cached_accent
        dark = self._cached_is_dark

        if self._cursor_local.x() >= 0:
            radius = max(self.width(), self.height()) * 0.55
            grad = QRadialGradient(self._cursor_local, max(radius, 90.0))
            c0 = QColor(accent)
            c0.setAlpha(round((28 if dark else 22) * self._hover_progress))
            c1 = QColor(accent)
            c1.setAlpha(0)
            grad.setColorAt(0.0, c0)
            grad.setColorAt(1.0, c1)
            painter.setPen(Qt.NoPen)
            painter.setBrush(grad)
            painter.drawRect(rect)

        if self._pressed:
            press_tint = QColor(accent)
            press_tint.setAlpha(24 if dark else 18)
            painter.fillRect(rect, press_tint)

        border_color = QColor(accent)
        border_color.setAlpha(round((95 if dark else 75) * self._hover_progress))
        painter.setClipping(False)
        painter.setPen(QPen(border_color, 1.25))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect, self._corner_radius, self._corner_radius)


class IOSToggleSwitch(QCheckBox):
    """Apple iOS pill toggle switch fully compatible with QCheckBox APIs."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self._thumb_pos = 1.0 if self.isChecked() else 0.0
        self._anim = QPropertyAnimation(self, b"thumbPos", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.OutQuart)
        self.toggled.connect(self._on_toggled)

    def get_thumb_pos(self):
        return self._thumb_pos

    def set_thumb_pos(self, val):
        self._thumb_pos = float(val)
        self.update()

    thumbPos = pyqtProperty(float, get_thumb_pos, set_thumb_pos)

    def _on_toggled(self, checked):
        target = 1.0 if checked else 0.0
        if not self.isVisible():
            self._anim.stop()
            self._thumb_pos = target
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(self._thumb_pos)
        self._anim.setEndValue(target)
        self._anim.start()

    def sizeHint(self):
        base = super().sizeHint()
        text_width = self.fontMetrics().horizontalAdvance(self.text()) if self.text() else 0
        width = 44 + (10 + text_width if text_width else 0) + 12
        return QSize(max(width, 48), max(base.height(), 28))

    def hitButton(self, pos):
        return self.contentsRect().contains(pos)

    def hideEvent(self, event):
        self._anim.stop()
        self._thumb_pos = 1.0 if self.isChecked() else 0.0
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        palette, _dark = _active_palette()
        accent = QColor(palette["accent"])
        off_color = QColor(palette["border"])

        # Interpolate track color smoothly
        t = self._thumb_pos
        track_color = QColor(
            round(off_color.red() + (accent.red() - off_color.red()) * t),
            round(off_color.green() + (accent.green() - off_color.green()) * t),
            round(off_color.blue() + (accent.blue() - off_color.blue()) * t),
        )
        if not self.isEnabled():
            track_color.setAlpha(110)

        track_w, track_h = 40.0, 22.0
        y = (self.height() - track_h) / 2.0
        track_rect = QRectF(2.0, y, track_w, track_h)

        painter.setPen(Qt.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(track_rect, track_h / 2.0, track_h / 2.0)

        # Thumb knob with subtle shadow
        knob_d = 16.0
        knob_x = 5.0 + (track_w - knob_d - 6.0) * t
        knob_y = y + (track_h - knob_d) / 2.0
        painter.setBrush(QColor(0, 0, 0, 45))
        painter.drawEllipse(QRectF(knob_x, knob_y + 1.0, knob_d, knob_d))
        painter.setBrush(QColor(palette["panel"] if not _dark else "#FFFFFF"))
        painter.drawEllipse(QRectF(knob_x, knob_y, knob_d, knob_d))

        if self.text():
            text_color = self.palette().text().color()
            if not self.isEnabled():
                text_color.setAlpha(130)
            painter.setPen(text_color)
            text_rect = QRectF(
                track_w + 11.0,
                0.0,
                max(0.0, self.width() - track_w - 11.0),
                float(self.height()),
            )
            painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self.text())


class AnimatedProgressBar(QProgressBar):
    """QProgressBar that glides smoothly to updated values when visible."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._anim = QPropertyAnimation(self, b"value", self)
        self._anim.setDuration(360)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def hideEvent(self, event):
        self._anim.stop()
        super().hideEvent(event)

    def set_smooth_value(self, target):
        clamped = max(self.minimum(), min(self.maximum(), int(target)))
        if not self.isVisible():
            self._anim.stop()
            self.setValue(clamped)
            return
        self._anim.stop()
        self._anim.setStartValue(self.value())
        self._anim.setEndValue(clamped)
        self._anim.start()


class SegmentedTabBar(QWidget):
    """Apple iOS-style segmented control with an animated sliding pill."""

    tab_changed = pyqtSignal(int)

    def __init__(self, labels, parent=None):
        super().__init__(parent)
        self.setObjectName("segmentedTabBar")
        self._buttons = []
        self._current = 0
        self._pill_rect = QRectF()

        self._pill_anim = QPropertyAnimation(self, b"pillRect", self)
        self._pill_anim.setDuration(240)
        self._pill_anim.setEasingCurve(QEasingCurve.OutQuart)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        for idx, text in enumerate(labels):
            btn = QPushButton(text)
            btn.setObjectName("segmentedTabButton")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setProperty("active", idx == 0)
            btn.clicked.connect(lambda _checked=False, i=idx: self.set_current_index(i))
            layout.addWidget(btn)
            self._buttons.append(btn)

    def get_pill_rect(self):
        return self._pill_rect

    def set_pill_rect(self, rect):
        self._pill_rect = QRectF(rect)
        self.update()

    pillRect = pyqtProperty(QRectF, get_pill_rect, set_pill_rect)

    def current_index(self):
        return self._current

    def set_current_index(self, index):
        if not (0 <= index < len(self._buttons)):
            return
        changed = index != self._current
        self._current = index
        for idx, btn in enumerate(self._buttons):
            active = idx == index
            btn.setChecked(active)
            btn.setProperty("active", active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        target = QRectF(self._buttons[index].geometry())
        if not self.isVisible() or self._pill_rect.isNull():
            self._pill_anim.stop()
            self._pill_rect = target
            self.update()
        else:
            self._pill_anim.stop()
            self._pill_anim.setStartValue(self._pill_rect)
            self._pill_anim.setEndValue(target)
            self._pill_anim.start()
        if changed:
            self.tab_changed.emit(index)

    def showEvent(self, event):
        super().showEvent(event)
        if self._buttons:
            self._pill_rect = QRectF(self._buttons[self._current].geometry())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._buttons:
            self._pill_rect = QRectF(self._buttons[self._current].geometry())
            self.update()

    def hideEvent(self, event):
        self._pill_anim.stop()
        if self._buttons:
            self._pill_rect = QRectF(self._buttons[self._current].geometry())
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette, dark = _active_palette()
        accent = QColor(palette["accent"])

        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        bg = QColor(palette["header"])
        border = QColor(palette["border"])
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(outer, 11.0, 11.0)

        if not self._pill_rect.isNull():
            pill_bg = QColor(accent)
            pill_bg.setAlpha(46 if dark else 34)
            pill_border = QColor(accent)
            pill_border.setAlpha(155)
            painter.setPen(QPen(pill_border, 1.1))
            painter.setBrush(pill_bg)
            painter.drawRoundedRect(self._pill_rect, 8.0, 8.0)
