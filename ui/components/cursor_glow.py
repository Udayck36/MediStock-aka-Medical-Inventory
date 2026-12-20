import time

from PyQt5.QtCore import QPoint, Qt, QTimer
from PyQt5.QtGui import QColor, QCursor, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QWidget


class CursorGlow(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("cursorGlowOverlay")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self._position = QPoint(-1, -1)
        self._pulse_started = 0.0
        self._pulse_duration = 0.28

        self._timer = QTimer(self)
        self._timer.setInterval(24)
        self._timer.timeout.connect(self._track_cursor)

    def showEvent(self, event):
        super().showEvent(event)
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _track_cursor(self):
        position = self.mapFromGlobal(QCursor.pos())
        if self.rect().contains(position) and position != self._position:
            self._pulse_at(position)
        if (
            self._position.x() >= 0
            and time.monotonic() - self._pulse_started < self._pulse_duration
        ):
            self.update()

    def _pulse_at(self, position):
        self._position = QPoint(position)
        self._pulse_started = time.monotonic()
        self.update()

    def paintEvent(self, event):
        if self._position.x() < 0:
            return

        progress = (time.monotonic() - self._pulse_started) / self._pulse_duration
        if progress >= 1:
            return

        application = QApplication.instance()
        accent = (
            application.property("medistock_accent")
            if application is not None
            else "#36C6A7"
        ) or "#36C6A7"
        color = QColor(accent)
        color.setAlpha(round(100 * (1 - progress)))

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(color, 2))
        painter.setBrush(Qt.NoBrush)
        radius = 7 + round(17 * progress)
        painter.drawEllipse(self._position, radius, radius)

        color.setAlpha(round(35 * (1 - progress)))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(self._position, 3, 3)
