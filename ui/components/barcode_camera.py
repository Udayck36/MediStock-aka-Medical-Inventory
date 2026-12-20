"""Live camera barcode preview widget and continuous non-timeout worker thread."""

import threading
import time

from PyQt5.QtCore import QPointF, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PyQt5.QtWidgets import QApplication, QWidget

from barcode.scanner import BarcodeScannerService, normalize_barcode
from ui.styles import get_theme_palette


def _bgr_to_qimage(frame_bgr):
    """Convert an OpenCV BGR (or grayscale) numpy array to a detached QImage."""
    if frame_bgr is None or getattr(frame_bgr, "size", 0) == 0:
        return None
    import cv2

    if frame_bgr.ndim == 2:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_GRAY2RGB)
    elif frame_bgr.shape[2] == 4:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGRA2RGB)
    else:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    rgb = rgb.copy()
    h, w, ch = rgb.shape
    bytes_per_line = ch * w
    return QImage(rgb.data, w, h, bytes_per_line, QImage.Format_RGB888).copy()


class CameraScanWorker(QThread):
    """
    Continuously reads frames from a webcam and detects barcodes with NO timeout.

    Emits:
      - frame_ready(QImage, list[dict], int, int): frame image, detections list, frame_w, frame_h
      - barcode_detected(dict): emitted once per unique scan (duplicate-guarded)
      - camera_error(str): emitted when camera cannot be opened or disconnects
      - camera_ready(): emitted once capture stream starts
    """

    frame_ready = pyqtSignal(object, object, int, int)
    barcode_detected = pyqtSignal(dict)
    camera_error = pyqtSignal(str)
    camera_ready = pyqtSignal()

    def __init__(
        self,
        scanner_service=None,
        camera_index=0,
        duplicate_cooldown=2.0,
        parent=None,
    ):
        super().__init__(parent)
        self.scanner = scanner_service or BarcodeScannerService()
        self.camera_index = camera_index
        self.duplicate_cooldown = float(duplicate_cooldown)
        self._stop_event = threading.Event()
        self._last_emitted_code = None
        self._last_emitted_time = 0.0
        self._lock = threading.RLock()

    def stop(self):
        """Request clean shutdown of the camera loop."""
        self._stop_event.set()

    def reset_duplicate_guard(self):
        """Allow the same barcode to be emitted again immediately (e.g. 'Scan Again')."""
        with self._lock:
            self._last_emitted_code = None
            self._last_emitted_time = 0.0

    def _should_emit(self, code):
        now = time.monotonic()
        with self._lock:
            if code == self._last_emitted_code and (now - self._last_emitted_time) < self.duplicate_cooldown:
                return False
            self._last_emitted_code = code
            self._last_emitted_time = now
            return True

    def _mark_code_absent(self, visible_codes):
        with self._lock:
            if self._last_emitted_code and self._last_emitted_code not in visible_codes:
                if (time.monotonic() - self._last_emitted_time) >= 0.8:
                    self._last_emitted_code = None

    def run(self):
        capture = None
        try:
            capture = self.scanner.open_camera_capture(self.camera_index)
        except Exception as error:
            self.camera_error.emit(str(error))
            return

        self.camera_ready.emit()
        consecutive_failures = 0

        try:
            while not self._stop_event.is_set():
                ok, frame = capture.read()
                if not ok or frame is None:
                    consecutive_failures += 1
                    if consecutive_failures >= 30:
                        self.camera_error.emit(
                            "Camera feed lost. Check the camera connection and try again."
                        )
                        break
                    time.sleep(0.03)
                    continue
                consecutive_failures = 0

                frame_h, frame_w = frame.shape[:2]
                detections = self.scanner.detect_barcodes(frame)
                visible_codes = set()

                valid_detections = []
                for det in detections:
                    raw_text = det.get("text", "")
                    try:
                        cleaned = normalize_barcode(raw_text)
                    except ValueError:
                        continue
                    norm_det = dict(det)
                    norm_det["text"] = cleaned
                    valid_detections.append(norm_det)
                    visible_codes.add(cleaned)

                qimg = _bgr_to_qimage(frame)
                if qimg is not None and not self._stop_event.is_set():
                    self.frame_ready.emit(qimg, valid_detections, frame_w, frame_h)

                if valid_detections:
                    first = valid_detections[0]
                    if self._should_emit(first["text"]):
                        self.barcode_detected.emit(first)
                else:
                    self._mark_code_absent(visible_codes)

                # Small yield to keep CPU reasonable while staying responsive (~30 FPS)
                time.sleep(0.015)
        except Exception as error:
            if not self._stop_event.is_set():
                self.camera_error.emit(f"Camera scanner error: {error}")
        finally:
            if capture is not None:
                try:
                    capture.release()
                except Exception:
                    pass


class LiveCameraPreviewWidget(QWidget):
    """
    Theme-aware live camera viewport with real-coordinate green bounding box overlay.

    Draws:
      - Actual camera/image frame scaled with preserved aspect ratio
      - Dynamic green polygon/bounding box anchored to REAL barcode coordinates
      - Corner bracket accents and decoded barcode + format pill
      - Scanning indicator (animated horizontal scan line + status badge) while searching
      - Success detection indicator when a barcode is locked/identified
      - Clear status messages when camera is starting, unavailable, or stopped
    """

    DETECT_GREEN = QColor("#22C55E")
    DETECT_GREEN_BRIGHT = QColor("#4ADE80")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 280)
        self.setObjectName("barcodeCameraPreview")
        self._frame_image = None
        self._frame_size = (0, 0)
        self._detections = []
        self._state = "idle"  # idle | starting | scanning | detected | error
        self._status_message = "Camera preview inactive"
        self._last_detected_text = ""
        self._last_detected_at = 0.0
        self._scan_phase = 0.0

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(40)
        self._anim_timer.timeout.connect(self._advance_scan_line)

    def _palette(self):
        app = QApplication.instance()
        theme = (app.property("medistock_theme") if app else None) or "dark"
        accent = (app.property("medistock_accent_name") if app else None) or "sage"
        return get_theme_palette(theme, accent)

    def _advance_scan_line(self):
        if self._state == "scanning":
            self._scan_phase = (self._scan_phase + 0.025) % 1.0
            self.update()
        elif self._state == "detected" and (time.monotonic() - self._last_detected_at) > 2.2:
            if not self._detections:
                self._state = "scanning"
                self._status_message = "Scanning for barcodes…"
                self.update()

    def set_state(self, state, message=""):
        self._state = state
        if message:
            self._status_message = message
        if state in ("scanning", "detected"):
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            if self._anim_timer.isActive():
                self._anim_timer.stop()
        if state in ("idle", "error", "starting"):
            self._detections = []
            if state != "idle":
                self._frame_image = None
        self.update()

    def clear_frame(self):
        self._frame_image = None
        self._frame_size = (0, 0)
        self._detections = []
        self._last_detected_text = ""
        self.update()

    def update_frame(self, qimage, detections, frame_w, frame_h):
        self._frame_image = qimage
        self._frame_size = (max(1, int(frame_w)), max(1, int(frame_h)))
        self._detections = list(detections or [])
        if self._detections:
            self._state = "detected"
            self._last_detected_text = self._detections[0].get("text", "")
            self._last_detected_at = time.monotonic()
            self._status_message = f"Detected: {self._last_detected_text}"
        elif self._state != "detected" or (time.monotonic() - self._last_detected_at) > 1.0:
            self._state = "scanning"
            self._status_message = "Scanning for barcodes…"
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def show_static_frame(self, frame_bgr, detections):
        qimg = _bgr_to_qimage(frame_bgr)
        if qimg is None:
            return
        h, w = frame_bgr.shape[:2]
        self._frame_image = qimg
        self._frame_size = (max(1, int(w)), max(1, int(h)))
        self._detections = list(detections or [])
        if self._anim_timer.isActive():
            self._anim_timer.stop()
        if self._detections:
            self._state = "detected"
            self._last_detected_text = self._detections[0].get("text", "")
            self._status_message = f"Detected: {self._last_detected_text}"
        else:
            self._state = "error"
            self._status_message = "No readable barcode found in image."
        self.update()

    def _compute_image_rect(self):
        """Return the aspect-preserved target QRectF where the frame is painted."""
        bounds = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        fw, fh = self._frame_size
        if fw <= 0 or fh <= 0 or self._frame_image is None:
            return bounds
        scale = min(bounds.width() / fw, bounds.height() / fh)
        tw = fw * scale
        th = fh * scale
        tx = bounds.left() + (bounds.width() - tw) / 2.0
        ty = bounds.top() + (bounds.height() - th) / 2.0
        return QRectF(tx, ty, tw, th)

    def map_frame_point(self, fx, fy):
        """Map a frame pixel coordinate (fx, fy) to widget pixel coordinates."""
        target = self._compute_image_rect()
        fw, fh = self._frame_size
        if fw <= 0 or fh <= 0:
            return QPointF(fx, fy)
        return QPointF(
            target.left() + (float(fx) / fw) * target.width(),
            target.top() + (float(fy) / fh) * target.height(),
        )

    def _draw_detection_overlay(self, painter, det):
        pts = det.get("points") or []
        mapped = [self.map_frame_point(x, y) for x, y in pts]

        if not mapped:
            bx, by, bw, bh = det.get("bbox") or (0, 0, 0, 0)
            if bw > 0 and bh > 0:
                mapped = [
                    self.map_frame_point(bx, by),
                    self.map_frame_point(bx + bw, by),
                    self.map_frame_point(bx + bw, by + bh),
                    self.map_frame_point(bx, by + bh),
                ]
        if not mapped:
            return

        # Semi-transparent green highlight fill following exact detected coordinates
        poly = QPolygonF(mapped)
        fill = QColor(self.DETECT_GREEN)
        fill.setAlpha(48)
        painter.setBrush(fill)
        painter.setPen(QPen(self.DETECT_GREEN_BRIGHT, 3.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPolygon(poly)

        # Crisp corner brackets around axis-aligned bounds for instant visual confirmation
        xs = [p.x() for p in mapped]
        ys = [p.y() for p in mapped]
        rect = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)).adjusted(-4, -4, 4, 4)
        arm = max(12.0, min(28.0, min(rect.width(), rect.height()) * 0.28))

        bracket_pen = QPen(self.DETECT_GREEN, 4.0, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(bracket_pen)
        painter.setBrush(Qt.NoBrush)
        l, t, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
        # Top-left
        painter.drawLine(QPointF(l, t), QPointF(l + arm, t))
        painter.drawLine(QPointF(l, t), QPointF(l, t + arm))
        # Top-right
        painter.drawLine(QPointF(r, t), QPointF(r - arm, t))
        painter.drawLine(QPointF(r, t), QPointF(r, t + arm))
        # Bottom-right
        painter.drawLine(QPointF(r, b), QPointF(r - arm, b))
        painter.drawLine(QPointF(r, b), QPointF(r, b - arm))
        # Bottom-left
        painter.drawLine(QPointF(l, b), QPointF(l + arm, b))
        painter.drawLine(QPointF(l, b), QPointF(l, b - arm))

        # Floating decoded barcode label above (or below if near top edge)
        text = str(det.get("text") or "")
        fmt = str(det.get("format") or "").strip()
        label = f"✓ {text}" + (f"  [{fmt}]" if fmt else "")
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetrics(font)
        tw = fm.horizontalAdvance(label) + 18
        th = fm.height() + 10
        lx = max(6.0, min(self.width() - tw - 6.0, rect.center().x() - tw / 2.0))
        ly = rect.top() - th - 6.0
        if ly < 6.0:
            ly = min(self.height() - th - 6.0, rect.bottom() + 6.0)
        badge_rect = QRectF(lx, ly, tw, th)
        badge_bg = QColor("#052E16")
        badge_bg.setAlpha(232)
        painter.setPen(QPen(self.DETECT_GREEN_BRIGHT, 1.5))
        painter.setBrush(badge_bg)
        painter.drawRoundedRect(badge_rect, 7.0, 7.0)
        painter.setPen(QColor("#ECFDF5"))
        painter.drawText(badge_rect, Qt.AlignCenter, label)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        palette = self._palette()
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)

        clip = QPainterPath()
        clip.addRoundedRect(outer, 12.0, 12.0)
        painter.save()
        painter.setClipPath(clip)

        # Viewport background
        painter.fillRect(outer, QColor(palette["surface"]))

        if self._frame_image is not None:
            target = self._compute_image_rect()
            painter.drawImage(target, self._frame_image)

            # Subtle animated scan line while actively searching with no locked detection
            if self._state == "scanning" and not self._detections:
                import math
                pos = 0.5 - 0.5 * math.cos(self._scan_phase * 2.0 * math.pi)
                y = target.top() + target.height() * (0.12 + 0.76 * pos)
                line_color = QColor(palette["accent"])
                line_color.setAlpha(210)
                painter.setPen(QPen(line_color, 2.0, Qt.SolidLine))
                painter.drawLine(
                    QPointF(target.left() + 24.0, y),
                    QPointF(target.right() - 24.0, y),
                )

            # Actual coordinate-anchored green bounding boxes for every detected barcode
            for det in self._detections:
                self._draw_detection_overlay(painter, det)
        else:
            # Centered message for idle / starting / error states
            font = QFont(self.font())
            font.setPointSize(11)
            font.setBold(True)
            painter.setFont(font)
            text_color = QColor("#FCA5A5" if self._state == "error" else palette["secondary"])
            painter.setPen(text_color)
            painter.drawText(
                outer.adjusted(28, 28, -28, -28),
                Qt.AlignCenter | Qt.TextWordWrap,
                self._status_message or "Camera preview inactive",
            )

        # Top-left status indicator pill (scanning vs detected vs error)
        if self._frame_image is not None:
            pill_text = {
                "scanning": "● Scanning for barcodes…",
                "detected": "✓ Barcode detected",
                "error": "! Camera issue",
            }.get(self._state, self._status_message)
            dot_color = (
                self.DETECT_GREEN_BRIGHT
                if self._state == "detected"
                else QColor(palette["accent"])
                if self._state == "scanning"
                else QColor("#F87171")
            )
            font = QFont(self.font())
            font.setPointSize(8)
            font.setBold(True)
            painter.setFont(font)
            fm = QFontMetrics(font)
            pw = fm.horizontalAdvance(pill_text) + 20
            ph = fm.height() + 8
            pill_rect = QRectF(12.0, 12.0, pw, ph)
            bg = QColor(palette["panel"])
            bg.setAlpha(218)
            painter.setPen(QPen(dot_color, 1.2))
            painter.setBrush(bg)
            painter.drawRoundedRect(pill_rect, 10.0, 10.0)
            painter.setPen(dot_color if self._state == "detected" else QColor(palette["text"]))
            painter.drawText(pill_rect, Qt.AlignCenter, pill_text)

        painter.restore()

        # Frame border turns green on detection, accent while scanning, theme border otherwise
        border_color = (
            self.DETECT_GREEN_BRIGHT
            if self._state == "detected"
            else QColor(palette["accent"])
            if self._state == "scanning"
            else QColor(palette["border"])
        )
        border_width = 2.5 if self._state == "detected" else 1.5
        painter.setPen(QPen(border_color, border_width))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(outer, 12.0, 12.0)

    def stop_animation(self):
        if self._anim_timer.isActive():
            self._anim_timer.stop()
