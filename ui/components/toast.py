from PyQt5.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QTimer,
    Qt,
)
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from ui.styles import get_theme_palette

_KIND_ICONS = {
    "success": "✓",
    "info": "i",
    "warning": "!",
    "error": "✕",
}


def _active_palette():
    app = QApplication.instance()
    theme = (app.property("medistock_theme") if app else None) or "dark"
    accent = (app.property("medistock_accent_name") if app else None) or "sage"
    return get_theme_palette(theme, accent)


def _kind_color(palette, kind):
    return {
        "success": palette["success"],
        "info": palette["info"],
        "warning": palette["warning"],
        "error": palette["danger"],
    }.get(kind, palette["accent"])


class ToastBanner(QWidget):
    """Floating theme-aware notification pill with smooth slide + opacity animation."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._kind = "success"
        self._last_message = ""

        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity_effect)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(10)

        self._badge = QLabel("✓")
        self._badge.setAlignment(Qt.AlignCenter)
        self._badge.setFixedSize(22, 22)

        self._message = QLabel("")
        self._message.setStyleSheet("font-size: 12px; font-weight: 600;")

        self._close_btn = QPushButton("✕")
        self._close_btn.setCursor(Qt.PointingHandCursor)
        self._close_btn.setFixedSize(20, 20)
        self._close_btn.clicked.connect(self.dismiss)

        layout.addWidget(self._badge)
        layout.addWidget(self._message)
        layout.addWidget(self._close_btn)

        self._pos_anim = QPropertyAnimation(self, b"pos", self)
        self._pos_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._fade_anim = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        self._fade_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._group = QParallelAnimationGroup(self)
        self._group.addAnimation(self._pos_anim)
        self._group.addAnimation(self._fade_anim)
        self._group.finished.connect(self._on_anim_finished)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.dismiss)
        self._dismissing = False
        self.hide()

    def refresh_theme(self):
        palette = _active_palette()
        color = _kind_color(palette, self._kind)
        self._badge.setStyleSheet(
            f"background-color: {color}; color: {palette['button_text']}; "
            "border-radius: 11px; font-weight: 700; font-size: 11px;"
        )
        self._message.setStyleSheet(
            f"color: {palette['text']}; font-size: 12px; font-weight: 600;"
        )
        self._close_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {palette['secondary']}; "
            f"border: none; font-size: 11px; padding: 0; }}"
            f"QPushButton:hover {{ color: {palette['text']}; }}"
        )
        self.update()

    def show_message(self, message, kind="success", duration_ms=3000):
        self._kind = kind if kind in _KIND_ICONS else "info"
        self._last_message = str(message)
        self._badge.setText(_KIND_ICONS[self._kind])
        self._message.setText(self._last_message)
        self.refresh_theme()

        self.adjustSize()
        self.reposition()
        self._dismissing = False
        self._group.stop()

        parent = self.parentWidget()
        if parent is not None and self.isVisible():
            target_x = max(16, (parent.width() - self.width()) // 2)
            self.move(target_x, 16)
            self._opacity_effect.setOpacity(1.0)
        elif parent is not None and parent.isVisible():
            target_x = max(16, (parent.width() - self.width()) // 2)
            self._pos_anim.setDuration(250)
            self._pos_anim.setEasingCurve(QEasingCurve.OutCubic)
            self._pos_anim.setStartValue(QPoint(target_x, -self.height() - 10))
            self._pos_anim.setEndValue(QPoint(target_x, 16))
            self._fade_anim.setDuration(220)
            self._fade_anim.setEasingCurve(QEasingCurve.OutCubic)
            self._fade_anim.setStartValue(0.0)
            self._fade_anim.setEndValue(1.0)
            self.show()
            self.raise_()
            self._group.start()
        else:
            self._opacity_effect.setOpacity(1.0)
            self.show()

        self._hide_timer.start(duration_ms)

    def reposition(self):
        parent = self.parentWidget()
        if parent is None:
            return
        x = max(16, (parent.width() - self.width()) // 2)
        y = 16 if not self._dismissing else self.y()
        self.move(x, y)

    def dismiss(self):
        self._hide_timer.stop()
        if not self.isVisible() or self._dismissing:
            self.hide()
            return
        self._dismissing = True
        parent = self.parentWidget()
        if parent is None or not parent.isVisible():
            self._group.stop()
            self.hide()
            self._dismissing = False
            return
        self._group.stop()
        self._pos_anim.setDuration(190)
        self._pos_anim.setEasingCurve(QEasingCurve.InCubic)
        self._pos_anim.setStartValue(self.pos())
        self._pos_anim.setEndValue(QPoint(self.x(), -self.height() - 12))
        self._fade_anim.setDuration(170)
        self._fade_anim.setEasingCurve(QEasingCurve.InCubic)
        self._fade_anim.setStartValue(self._opacity_effect.opacity())
        self._fade_anim.setEndValue(0.0)
        self._group.start()

    def _on_anim_finished(self):
        if self._dismissing:
            self.hide()
            self._dismissing = False

    def hideEvent(self, event):
        self._hide_timer.stop()
        self._group.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = _active_palette()
        bg = QColor(palette["panel"])
        bg.setAlpha(244)
        border = QColor(_kind_color(palette, self._kind))
        border.setAlpha(165)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setPen(QPen(border, 1.3))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, rect.height() / 2.0, rect.height() / 2.0)


class ToastManager:
    """Attaches a single reusable theme-aware ToastBanner to a host window."""

    def __init__(self, parent):
        self.banner = ToastBanner(parent)

    def show(self, message, kind="success", duration_ms=3000):
        self.banner.show_message(message, kind=kind, duration_ms=duration_ms)

    def refresh_theme(self):
        self.banner.refresh_theme()

    def reposition(self):
        if self.banner.isVisible():
            self.banner.reposition()
            self.banner.raise_()
