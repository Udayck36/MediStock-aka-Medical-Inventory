import math
import time
from collections import deque

from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PyQt5.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt5.QtWidgets import QApplication, QWidget


class CursorGlow(QWidget):
    """60fps Apple-fluid cursor aura, luminous trail, and click ripple overlay."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("cursorGlowOverlay")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)

        self._position = QPoint(-1, -1)
        self._smooth_pos = QPointF(-1.0, -1.0)
        self._last_sample_pos = QPointF(-1.0, -1.0)
        self._velocity = QPointF(0.0, 0.0)
        self._hover_alpha = 0.0
        self._cursor_inside = False

        self._pulse_started = 0.0
        self._pulse_duration = 0.34
        self._trail = deque(maxlen=18)
        self._ripples = []
        self._filter_installed = False
        self._last_tick = time.monotonic()
        self._last_dirty_rect = None
        self._cached_theme_key = None
        self._cached_accent = QColor("#36C6A7")
        self._cached_is_dark = True

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def showEvent(self, event):
        super().showEvent(event)
        if self.parentWidget() is not None:
            self.setGeometry(self.parentWidget().rect())
        self._last_tick = time.monotonic()
        self._last_dirty_rect = None
        self.raise_()
        app = QApplication.instance()
        if app is not None and not self._filter_installed:
            app.installEventFilter(self)
            self._filter_installed = True
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        app = QApplication.instance()
        if app is not None and self._filter_installed:
            app.removeEventFilter(self)
            self._filter_installed = False
        super().hideEvent(event)

    def eventFilter(self, watched, event):
        event_type = event.type()
        if event_type == QEvent.MouseMove:
            local = self.mapFromGlobal(QCursor.pos())
            if self.rect().contains(local):
                self._cursor_inside = True
                if local != self._position:
                    self._pulse_at(local)
        elif event_type == QEvent.MouseButtonPress:
            if getattr(event, "button", lambda: None)() == Qt.LeftButton:
                local = self.mapFromGlobal(QCursor.pos())
                if self.rect().contains(local):
                    self._add_ripple(local)
        elif event_type == QEvent.Leave and watched is self.parentWidget():
            self._cursor_inside = False
        return super().eventFilter(watched, event)

    def _add_ripple(self, position):
        self._ripples.append((QPointF(position), time.monotonic()))
        if len(self._ripples) > 6:
            self._ripples.pop(0)
        self._schedule_dirty_update()

    def _compute_dirty_rect(self):
        """Compute a tight bounding rectangle covering active glow/trail/ripple effects."""
        from PyQt5.QtCore import QRect

        min_x = min_y = float("inf")
        max_x = max_y = float("-inf")
        found = False

        def include(x, y, pad):
            nonlocal min_x, min_y, max_x, max_y, found
            min_x = min(min_x, x - pad)
            min_y = min(min_y, y - pad)
            max_x = max(max_x, x + pad)
            max_y = max(max_y, y + pad)
            found = True

        if self._smooth_pos.x() >= 0 and self._hover_alpha > 0.01:
            speed = math.hypot(self._velocity.x(), self._velocity.y())
            include(self._smooth_pos.x(), self._smooth_pos.y(), 74.0 + min(speed * 0.7, 24.0))
        if self._position.x() >= 0:
            include(self._position.x(), self._position.y(), 30.0)
        for pt, _, _ in self._trail:
            include(pt.x(), pt.y(), 10.0)
        for origin, _ in self._ripples:
            include(origin.x(), origin.y(), 42.0)

        if not found:
            return None
        bounds = self.rect()
        rect = QRect(
            int(math.floor(min_x)),
            int(math.floor(min_y)),
            int(math.ceil(max_x - min_x)),
            int(math.ceil(max_y - min_y)),
        ).intersected(bounds)
        return rect if not rect.isEmpty() else None

    def _schedule_dirty_update(self):
        current = self._compute_dirty_rect()
        prev = self._last_dirty_rect
        self._last_dirty_rect = current
        if prev is not None and current is not None:
            self.update(prev.united(current))
        elif current is not None:
            self.update(current)
        elif prev is not None:
            self.update(prev)

    def _tick(self):
        now = time.monotonic()
        dt = max(0.004, min(0.05, now - self._last_tick))
        self._last_tick = now

        pos = self.mapFromGlobal(QCursor.pos())
        inside = self.rect().contains(pos)
        self._cursor_inside = inside
        needs_repaint = False

        if inside:
            if pos != self._position:
                self._pulse_at(pos, schedule=False)
                needs_repaint = True
            target = QPointF(pos)
            if self._smooth_pos.x() < 0:
                self._smooth_pos = QPointF(target)
                self._last_sample_pos = QPointF(target)
                needs_repaint = True
            else:
                dx = target.x() - self._smooth_pos.x()
                dy = target.y() - self._smooth_pos.y()
                self._velocity = QPointF(dx, dy)
                # Frame-rate-independent exponential smoothing for silky 60fps trailing
                follow = 1.0 - math.exp(-16.0 * dt)
                self._smooth_pos = QPointF(
                    self._smooth_pos.x() + dx * follow,
                    self._smooth_pos.y() + dy * follow,
                )
                if math.hypot(dx, dy) > 0.35:
                    needs_repaint = True
            if self._hover_alpha < 1.0:
                self._hover_alpha = min(1.0, self._hover_alpha + dt * 7.5)
                needs_repaint = True
        else:
            if self._hover_alpha > 0.0:
                self._hover_alpha = max(0.0, self._hover_alpha - dt * 6.0)
                needs_repaint = True

        # Prune expired trail points and ripples
        while self._trail and now - self._trail[0][1] > 0.28:
            self._trail.popleft()
            needs_repaint = True

        if self._ripples:
            self._ripples = [r for r in self._ripples if now - r[1] < 0.44]
            needs_repaint = True

        if self._position.x() >= 0 and now - self._pulse_started < self._pulse_duration:
            needs_repaint = True

        if self._trail:
            needs_repaint = True

        if needs_repaint:
            self._schedule_dirty_update()

    def _pulse_at(self, position, schedule=False):
        now = time.monotonic()
        self._position = QPoint(position)
        self._pulse_started = now
        if self._smooth_pos.x() < 0:
            self._smooth_pos = QPointF(position)
        current_f = QPointF(position)
        if self._last_sample_pos.x() >= 0:
            dist = math.hypot(
                current_f.x() - self._last_sample_pos.x(),
                current_f.y() - self._last_sample_pos.y(),
            )
            if dist >= 3.0:
                self._trail.append((current_f, now, min(dist, 40.0)))
                self._last_sample_pos = current_f
        else:
            self._last_sample_pos = current_f
            self._trail.append((current_f, now, 6.0))
        if schedule:
            self._schedule_dirty_update()

    def paintEvent(self, event):
        now = time.monotonic()
        has_pulse = (
            self._position.x() >= 0
            and now - self._pulse_started < self._pulse_duration
        )
        if (
            not has_pulse
            and self._hover_alpha <= 0.01
            and not self._trail
            and not self._ripples
        ):
            return

        application = QApplication.instance()
        accent_hex = (
            application.property("medistock_accent")
            if application is not None
            else "#36C6A7"
        ) or "#36C6A7"
        theme = (
            application.property("medistock_theme")
            if application is not None
            else "dark"
        ) or "dark"
        theme_key = (theme, accent_hex)
        if theme_key != self._cached_theme_key:
            self._cached_theme_key = theme_key
            self._cached_accent = QColor(accent_hex)
            self._cached_is_dark = theme == "dark"
        accent = self._cached_accent
        is_dark = self._cached_is_dark

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 1. Soft spring-lagged ambient spotlight following cursor
        if self._smooth_pos.x() >= 0 and self._hover_alpha > 0.01:
            speed = math.hypot(self._velocity.x(), self._velocity.y())
            aura_radius = 68.0 + min(speed * 0.7, 24.0)
            grad = QRadialGradient(self._smooth_pos, aura_radius)
            c_center = QColor(accent)
            c_center.setAlpha(round((26 if is_dark else 20) * self._hover_alpha))
            c_mid = QColor(accent)
            c_mid.setAlpha(round((10 if is_dark else 7) * self._hover_alpha))
            c_edge = QColor(accent)
            c_edge.setAlpha(0)
            grad.setColorAt(0.0, c_center)
            grad.setColorAt(0.45, c_mid)
            grad.setColorAt(1.0, c_edge)
            painter.setPen(Qt.NoPen)
            painter.setBrush(grad)
            painter.drawEllipse(self._smooth_pos, aura_radius, aura_radius)

            # Subtle floating precision ring on the spring follower
            halo_color = QColor(accent)
            halo_color.setAlpha(round((38 if is_dark else 28) * self._hover_alpha))
            painter.setPen(QPen(halo_color, 1.25))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(self._smooth_pos, 11.0, 11.0)

        # 2. Silky velocity-reactive luminous ribbon & particles
        if len(self._trail) >= 2:
            points = list(self._trail)
            for idx in range(1, len(points)):
                p0, t0, _ = points[idx - 1]
                p1, t1, spd = points[idx]
                age = (now - t1) / 0.26
                if age >= 1.0:
                    continue
                ease = (1.0 - age) ** 2
                trail_color = QColor(accent)
                trail_color.setAlpha(round((72 if is_dark else 52) * ease))
                width = 1.2 + 2.4 * ease * (idx / len(points))
                painter.setPen(QPen(trail_color, width, Qt.SolidLine, Qt.RoundCap))
                painter.drawLine(p0, p1)

                if spd > 14.0 and idx % 2 == 0:
                    orb_color = QColor(accent)
                    orb_color.setAlpha(round(58 * ease))
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(orb_color)
                    r = 2.0 * ease
                    painter.drawEllipse(p1, r, r)

        # 3. Motion pulse at exact cursor position (preserving test contract)
        if has_pulse:
            progress = (now - self._pulse_started) / self._pulse_duration
            eased = 1.0 - (1.0 - progress) ** 3  # iOS OutCubic
            ring_color = QColor(accent)
            ring_color.setAlpha(round(105 * (1.0 - eased)))
            painter.setPen(QPen(ring_color, 1.8))
            painter.setBrush(Qt.NoBrush)
            radius = 7.0 + 17.0 * eased
            painter.drawEllipse(QPointF(self._position), radius, radius)

            dot_color = QColor(accent)
            dot_color.setAlpha(round(42 * (1.0 - eased)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(dot_color)
            painter.drawEllipse(QPointF(self._position), 3.0, 3.0)

        # 4. Crisp iOS click ripples
        for origin, started in self._ripples:
            p = (now - started) / 0.44
            if p >= 1.0:
                continue
            eased = 1.0 - (1.0 - p) ** 3
            ripple_color = QColor(accent)
            ripple_color.setAlpha(round(140 * (1.0 - eased)))
            painter.setPen(QPen(ripple_color, 2.0 * (1.0 - eased * 0.5)))
            painter.setBrush(Qt.NoBrush)
            r = 6.0 + 30.0 * eased
            painter.drawEllipse(origin, r, r)

            flash_color = QColor(accent)
            flash_color.setAlpha(round(48 * (1.0 - eased)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(flash_color)
            painter.drawEllipse(origin, 10.0 * (1.0 - eased * 0.4), 10.0 * (1.0 - eased * 0.4))
