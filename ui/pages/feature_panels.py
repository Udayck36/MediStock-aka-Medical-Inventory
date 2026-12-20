import hashlib
import json
import webbrowser

import requests
from PyQt5.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, pyqtProperty, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from analytics.financial_analytics import compute_financial_analytics
from analytics.forecasting import SalesForecastEngine
from barcode.scanner import BarcodeScannerService
from config.constants import GUEST_UID
from config.settings import is_frozen, load_settings, save_settings
from database.sqlite_manager import fetch_all, get_active_workspace_uid
from services.backup_service import BackupService
from services.email_notification_service import (
    DEFAULT_GMAIL_SMTP_HOST,
    DEFAULT_GMAIL_SMTP_PORT,
    PROVIDER_GMAIL_SMTP,
    PROVIDER_LABELS,
    PROVIDER_RESEND,
    EmailNotificationService,
)
from services.mobile_bridge import mobile_bridge_service
from services.notification_service import NotificationService
from services.supplier_service import SupplierService
from services.sync_service import BranchSyncService, outbox_sync_service
from ui.components.animations import IOSToggleSwitch, InteractiveCard
from ui.components.barcode_camera import CameraScanWorker, LiveCameraPreviewWidget
from ui.styles import get_theme_palette


def _currency_prefix():
    currency = load_settings().get("currency", "INR")
    return {
        "INR": "₹ ",
        "USD": "$ ",
        "EUR": "€ ",
        "GBP": "£ ",
    }.get(currency, f"{currency} ")


def _cell(value):
    item = QTableWidgetItem(str(value if value is not None else "—"))
    item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
    return item


def _notify(widget, message, kind="success"):
    window = widget.window() if widget is not None else None
    if window is not None and hasattr(window, "show_toast"):
        window.show_toast(message, kind=kind)


def _styled_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.setFocusPolicy(Qt.NoFocus)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(36)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    return table


def _make_metric_card(title, value="0", detail="", accent="mint"):
    card = InteractiveCard(corner_radius=14)
    card.setObjectName("pageMetricCard")
    card.setMinimumHeight(92)
    card.setProperty("metricAccent", accent)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(15, 12, 15, 12)
    layout.setSpacing(5)
    t_lbl = QLabel(title.upper())
    t_lbl.setObjectName("pageMetricTitle")
    v_lbl = QLabel(str(value))
    v_lbl.setObjectName("pageMetricValue")
    v_lbl.setWordWrap(True)
    d_lbl = QLabel(detail)
    d_lbl.setObjectName("pageMetricDetail")
    d_lbl.setWordWrap(True)
    layout.addWidget(t_lbl)
    layout.addWidget(v_lbl)
    layout.addWidget(d_lbl)
    return card, v_lbl, d_lbl


class BarcodeScannerDialog(QDialog):
    """Interactive live-camera barcode scanner supporting continuous webcam, image, and USB wedge."""

    barcode_scanned = pyqtSignal(str)

    def __init__(
        self,
        scanner_service=None,
        parent=None,
        auto_start_camera=None,
        camera_index=0,
        worker_factory=None,
    ):
        super().__init__(parent)
        self.scanner = scanner_service or BarcodeScannerService()
        self.camera_index = camera_index
        self._worker_factory = worker_factory or (
            lambda: CameraScanWorker(
                scanner_service=self.scanner,
                camera_index=self.camera_index,
                duplicate_cooldown=2.0,
            )
        )
        self._camera_worker = None
        self.scanned_code = None
        self.scanned_format = None
        self.lookup_result = None
        self.scan_history = []

        if auto_start_camera is None:
            auto_start_camera = QApplication.platformName() != "offscreen"

        self.setWindowTitle("MediStock — Live Barcode Scanner")
        self.setModal(True)
        self.resize(620, 640)
        self.setMinimumSize(520, 560)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        card = InteractiveCard(corner_radius=14)
        card.setObjectName("workspacePanel")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Live Barcode Scanner")
        title.setObjectName("panelTitle")
        hint = QLabel(
            "Point your camera at any barcode or QR code (no timeout). Also supports USB readers and images."
        )
        hint.setObjectName("helperText")
        hint.setWordWrap(True)
        title_col.addWidget(title)
        title_col.addWidget(hint)
        header.addLayout(title_col, 1)

        self.status_badge = QLabel("Initializing…")
        self.status_badge.setObjectName("reportSummary")
        self.status_badge.setAlignment(Qt.AlignCenter)
        header.addWidget(self.status_badge)
        layout.addLayout(header)

        # Live camera preview with real-coordinate green bounding box overlay
        self.camera_preview = LiveCameraPreviewWidget(self)
        self.camera_preview.setMinimumHeight(310)
        layout.addWidget(self.camera_preview, 1)

        # Decoded barcode input row (auto-populated on detection)
        input_row = QHBoxLayout()
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("Scanned barcode appears here (or type / use USB reader)…")
        self.code_input.returnPressed.connect(self._lookup_current)
        lookup_btn = QPushButton("Lookup")
        lookup_btn.setCursor(Qt.PointingHandCursor)
        lookup_btn.setObjectName("primaryAction")
        lookup_btn.clicked.connect(self._lookup_current)
        input_row.addWidget(self.code_input, 1)
        input_row.addWidget(lookup_btn)
        layout.addLayout(input_row)

        # Source controls
        sources_row = QHBoxLayout()
        self.camera_toggle_btn = QPushButton("Start Camera")
        self.camera_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.camera_toggle_btn.setObjectName("secondaryAction")
        self.camera_toggle_btn.clicked.connect(self._toggle_camera)

        self.scan_again_btn = QPushButton("Scan Again")
        self.scan_again_btn.setCursor(Qt.PointingHandCursor)
        self.scan_again_btn.setObjectName("secondaryAction")
        self.scan_again_btn.setToolTip("Clear duplicate lock and scan the next barcode")
        self.scan_again_btn.clicked.connect(self._scan_again)

        image_btn = QPushButton("Scan from Image")
        image_btn.setCursor(Qt.PointingHandCursor)
        image_btn.setObjectName("secondaryAction")
        image_btn.clicked.connect(self._scan_image)

        sources_row.addWidget(self.camera_toggle_btn, 1)
        sources_row.addWidget(self.scan_again_btn, 1)
        sources_row.addWidget(image_btn, 1)
        layout.addLayout(sources_row)

        self.result_label = QLabel("Waiting for barcode input…")
        self.result_label.setObjectName("reportSummary")
        self.result_label.setWordWrap(True)
        layout.addWidget(self.result_label)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.close_btn = QPushButton("Close")
        self.close_btn.setObjectName("secondaryAction")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.clicked.connect(self.reject)

        self.use_btn = QPushButton("Use Scanned Barcode")
        self.use_btn.setObjectName("primaryAction")
        self.use_btn.setCursor(Qt.PointingHandCursor)
        self.use_btn.setEnabled(False)
        self.use_btn.clicked.connect(self.accept)
        buttons.addWidget(self.close_btn)
        buttons.addWidget(self.use_btn)
        layout.addLayout(buttons)

        root.addWidget(card)
        self.code_input.setFocus()

        if auto_start_camera:
            self.start_camera()
        else:
            self.status_badge.setText("Ready")
            self.camera_preview.set_state(
                "idle",
                "Click 'Start Camera' for live scanning, scan an image, or enter a barcode below.",
            )

    def is_camera_running(self):
        return self._camera_worker is not None and self._camera_worker.isRunning()

    def start_camera(self):
        """Start continuous live webcam scanning without any timeout."""
        if self.is_camera_running():
            return
        self.status_badge.setText("Starting…")
        self.camera_preview.set_state("starting", "Starting live camera feed…")
        self.camera_toggle_btn.setText("Stop Camera")

        worker = self._worker_factory()
        worker.camera_ready.connect(self._on_camera_ready)
        worker.frame_ready.connect(self._on_frame_ready)
        worker.barcode_detected.connect(self._on_barcode_detected)
        worker.camera_error.connect(self._on_camera_error)
        worker.finished.connect(self._on_worker_finished)
        self._camera_worker = worker
        worker.start()

    def stop_camera(self):
        """Stop the camera worker thread and release hardware resources cleanly."""
        worker = self._camera_worker
        self._camera_worker = None
        if worker is not None:
            try:
                worker.stop()
                worker.wait(3000)
            except Exception:
                pass
        self.camera_preview.stop_animation()
        self.camera_toggle_btn.setText("Start Camera")

    def _toggle_camera(self):
        if self.is_camera_running():
            self.stop_camera()
            self.status_badge.setText("Paused")
            self.camera_preview.set_state(
                "idle",
                "Camera stopped. Click 'Start Camera' to resume scanning.",
            )
        else:
            self.start_camera()

    def _scan_again(self):
        if self._camera_worker is not None:
            self._camera_worker.reset_duplicate_guard()
        self.code_input.clear()
        self.scanned_code = None
        self.scanned_format = None
        self.lookup_result = None
        self.use_btn.setEnabled(False)
        self.result_label.setText("Ready — scanning for next barcode…")
        if self.is_camera_running():
            self.status_badge.setText("Scanning…")
        else:
            self.start_camera()

    def _on_camera_ready(self):
        self.status_badge.setText("Scanning…")
        self.camera_preview.set_state("scanning", "Scanning for barcodes…")

    def _on_frame_ready(self, qimage, detections, frame_w, frame_h):
        self.camera_preview.update_frame(qimage, detections, frame_w, frame_h)
        if detections:
            fmt = detections[0].get("format") or "Barcode"
            self.status_badge.setText(f"✓ Detected ({fmt})")
        else:
            self.status_badge.setText("Scanning…")

    def _on_barcode_detected(self, detection):
        code = str(detection.get("text") or "").strip()
        if not code:
            return
        fmt = str(detection.get("format") or "Barcode")
        self.scanned_format = fmt
        self.code_input.setText(code)
        self._lookup_current()
        if not self.scan_history or self.scan_history[-1] != code:
            self.scan_history.append(code)
        self.status_badge.setText(f"✓ {code}")
        self.barcode_scanned.emit(code)

    def _on_camera_error(self, message):
        self.status_badge.setText("Camera Error")
        self.camera_preview.set_state("error", str(message))
        self.result_label.setText(str(message))
        self.camera_toggle_btn.setText("Retry Camera")

    def _on_worker_finished(self):
        if self._camera_worker is not None and not self._camera_worker.isRunning():
            self._camera_worker = None
        self.camera_toggle_btn.setText("Start Camera")

    def _lookup_current(self):
        code = self.code_input.text().strip()
        if not code:
            return
        try:
            res = self.scanner.lookup_medicine(code)
            self.scanned_code = code
            self.lookup_result = res
            fmt_note = f" [{self.scanned_format}]" if self.scanned_format else ""
            if res is None:
                self.result_label.setText(
                    f"Decoded{fmt_note}: {code}  •  No active medicine matches this barcode."
                )
                self.use_btn.setEnabled(True)
            else:
                med = res["medicine"]
                batch = res["recommended_batch"]
                batch_info = (
                    f"Next FEFO batch: {batch['batch_number']} ({batch['quantity']} available)"
                    if batch else "No sellable batches in stock"
                )
                self.result_label.setText(
                    f"✓ Matched{fmt_note}: {med['medicine_name']}  •  {batch_info}"
                )
                self.use_btn.setEnabled(True)
        except Exception as error:
            self.result_label.setText(str(error))
            self.use_btn.setEnabled(False)

    def _scan_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Barcode / QR Image",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if not path:
            return
        was_running = self.is_camera_running()
        if was_running:
            self.stop_camera()
        try:
            if hasattr(self.scanner, "detect_from_image"):
                frame, detections = self.scanner.detect_from_image(path)
                self.camera_preview.show_static_frame(frame, detections)
                if not detections:
                    raise ValueError("No readable barcode or QR code detected in the image.")
                first = detections[0]
                code = first["text"]
                self.scanned_format = first.get("format") or "Barcode"
            else:
                code = self.scanner.scan_from_image(path)
                self.scanned_format = None
            self.code_input.setText(code)
            self._lookup_current()
            self.status_badge.setText(f"✓ {code}")
        except Exception as error:
            self.result_label.setText(str(error))
            self.status_badge.setText("Scan Failed")

    def _scan_camera(self):
        """Start live camera scanning (kept for backward compatibility)."""
        self.start_camera()

    def done(self, result):
        self.stop_camera()
        super().done(result)

    def closeEvent(self, event):
        self.stop_camera()
        super().closeEvent(event)


class SuppliersPanel(QWidget):
    """Automated supplier directory and ML-backed purchase order workflow."""

    inventory_updated = pyqtSignal()

    def __init__(self, supplier_service=None, parent=None):
        super().__init__(parent)
        self.service = supplier_service or SupplierService()
        self.suppliers = []
        self.orders = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        top_bar = QHBoxLayout()
        add_sup = QPushButton("＋  Add Supplier")
        add_sup.setObjectName("inventoryPrimaryButton")
        add_sup.setCursor(Qt.PointingHandCursor)
        add_sup.clicked.connect(self.add_supplier)

        auto_po = QPushButton("⚡  Auto-Generate POs")
        auto_po.setObjectName("inventoryOutlineButton")
        auto_po.setCursor(Qt.PointingHandCursor)
        auto_po.clicked.connect(self.auto_generate_pos)

        mark_ord = QPushButton("Mark Ordered")
        mark_ord.setObjectName("inventorySecondaryButton")
        mark_ord.setCursor(Qt.PointingHandCursor)
        mark_ord.clicked.connect(self.mark_ordered)

        receive_po = QPushButton("✓  Receive && Restock")
        receive_po.setObjectName("inventoryPrimaryButton")
        receive_po.setCursor(Qt.PointingHandCursor)
        receive_po.clicked.connect(self.receive_selected_po)

        refresh_btn = QPushButton("⟳  Refresh")
        refresh_btn.setObjectName("inventorySecondaryButton")
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.clicked.connect(self.refresh)

        for btn in (add_sup, auto_po, mark_ord, receive_po, refresh_btn):
            top_bar.addWidget(btn)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        sup_card = InteractiveCard(corner_radius=14)
        sup_card.setObjectName("batchDetailPanel")
        sup_layout = QVBoxLayout(sup_card)
        sup_layout.setContentsMargins(14, 12, 14, 12)
        sup_title = QLabel("SUPPLIER DIRECTORY")
        sup_title.setObjectName("inventorySectionLabel")
        sup_layout.addWidget(sup_title)
        self.supplier_table = _styled_table(
            ["ID", "Supplier", "Contact", "Phone / Email", "Categories", "Lead Time"]
        )
        self.supplier_table.setMinimumHeight(140)
        sup_layout.addWidget(self.supplier_table)
        layout.addWidget(sup_card, 1)

        po_card = InteractiveCard(corner_radius=14)
        po_card.setObjectName("batchDetailPanel")
        po_layout = QVBoxLayout(po_card)
        po_layout.setContentsMargins(14, 12, 14, 12)
        po_title = QLabel("AUTOMATED PURCHASE ORDERS")
        po_title.setObjectName("inventorySectionLabel")
        po_layout.addWidget(po_title)
        self.po_table = _styled_table(
            ["PO #", "Supplier", "Items", "Total Cost", "Expected", "Status"]
        )
        self.po_table.setMinimumHeight(150)
        po_layout.addWidget(self.po_table)
        layout.addWidget(po_card, 1)
        self.refresh()

    def refresh(self):
        currency = _currency_prefix()
        self.suppliers = self.service.get_all_suppliers()
        self.supplier_table.setRowCount(len(self.suppliers))
        for r, s in enumerate(self.suppliers):
            contact = " / ".join(v for v in (s["phone"], s["email"]) if v) or "—"
            vals = (
                f"SUP-{s['supplier_id']:03d}",
                s["supplier_name"],
                s["contact_person"] or "—",
                contact,
                s["preferred_categories"] or "All",
                f"{s['lead_time_days']} days",
            )
            for c, val in enumerate(vals):
                self.supplier_table.setItem(r, c, _cell(val))

        self.orders = self.service.get_all_purchase_orders()
        self.po_table.setRowCount(len(self.orders))
        for r, po in enumerate(self.orders):
            vals = (
                f"PO-{po['po_id']:04d}",
                po["supplier_name"],
                str(po["item_count"]),
                f"{currency}{float(po['total_cost']):,.2f}",
                po["expected_date"] or "—",
                po["status"].upper(),
            )
            for c, val in enumerate(vals):
                self.po_table.setItem(r, c, _cell(val))

    def add_supplier(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Supplier")
        form = QFormLayout(dlg)
        name = QLineEdit()
        contact = QLineEdit()
        phone = QLineEdit()
        email = QLineEdit()
        categories = QLineEdit()
        categories.setPlaceholderText("e.g. Tablet, Capsule, Syrup")
        lead_time = QSpinBox()
        lead_time.setRange(0, 90)
        lead_time.setValue(3)
        lead_time.setSuffix(" days")

        form.addRow("Supplier name*", name)
        form.addRow("Contact person", contact)
        form.addRow("Phone", phone)
        form.addRow("Email", email)
        form.addRow("Preferred categories", categories)
        form.addRow("Lead time", lead_time)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec_() == QDialog.Accepted:
            try:
                self.service.add_supplier(
                    name.text(),
                    contact_person=contact.text(),
                    phone=phone.text(),
                    email=email.text(),
                    preferred_categories=categories.text(),
                    lead_time_days=lead_time.value(),
                )
                self.refresh()
                _notify(self, "Supplier added.")
            except Exception as error:
                QMessageBox.warning(self, "MediStock", str(error))

    def auto_generate_pos(self):
        try:
            po_ids = self.service.auto_generate_purchase_orders()
            self.refresh()
            if po_ids:
                _notify(self, f"Generated {len(po_ids)} automated purchase order(s).")
            else:
                _notify(self, "All stock levels & ML demand horizons are healthy.", kind="info")
        except Exception as error:
            QMessageBox.warning(self, "MediStock", str(error))

    def _selected_po(self):
        row = self.po_table.currentRow()
        if row < 0 or row >= len(self.orders):
            return None
        return self.orders[row]

    def mark_ordered(self):
        po = self._selected_po()
        if po is None:
            return QMessageBox.warning(self, "MediStock", "Select a purchase order first.")
        try:
            self.service.mark_ordered(po["po_id"])
            self.refresh()
            _notify(self, f"PO-{po['po_id']:04d} marked as ordered.")
        except Exception as error:
            QMessageBox.warning(self, "MediStock", str(error))

    def receive_selected_po(self):
        po = self._selected_po()
        if po is None:
            return QMessageBox.warning(self, "MediStock", "Select a purchase order first.")
        try:
            count = self.service.receive_purchase_order(po["po_id"])
            self.refresh()
            self.inventory_updated.emit()
            _notify(self, f"Received PO-{po['po_id']:04d} ({count} batch restocked).")
        except Exception as error:
            QMessageBox.warning(self, "MediStock", str(error))


class ForecastChartWidget(QWidget):
    """Custom-painted ML forecast chart with shaded confidence band & cursor scrubbing."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(210)
        self.setMouseTracking(True)
        self.history = []
        self.forecast = []
        self._hover_idx = -1
        self._reveal = 1.0
        self._anim = QPropertyAnimation(self, b"revealProgress", self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_reveal(self):
        return self._reveal

    def set_reveal(self, val):
        self._reveal = float(val)
        self.update()

    revealProgress = pyqtProperty(float, get_reveal, set_reveal)

    def set_forecast_data(self, history, forecast):
        self.history = history or []
        self.forecast = forecast or []
        if self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(0.15)
            self._anim.setEndValue(1.0)
            self._anim.start()
        else:
            self._reveal = 1.0
            self.update()

    def mouseMoveEvent(self, event):
        total = len(self.history) + len(self.forecast)
        left, right = 52, max(53, self.width() - 16)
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
        app = QApplication.instance()
        palette = get_theme_palette(
            (app.property("medistock_theme") if app else None) or "dark",
            (app.property("medistock_accent_name") if app else None) or "sage",
        )
        currency = _currency_prefix().strip()

        all_vals = [p["actual"] for p in self.history] + [p["upper"] for p in self.forecast]
        if not all_vals:
            return
        left, right = 52, self.width() - 16
        top, bottom = 24, self.height() - 32
        w = max(right - left, 1)
        h = max(bottom - top, 1)
        maximum = max(max(all_vals, default=1.0), 1.0)
        total = len(self.history) + len(self.forecast)

        def x_at(i):
            return left + w * i / max(total - 1, 1)

        def y_at(val):
            return bottom - ((val / maximum) * h * self._reveal)

        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)

        for g in range(4):
            gy = top + h * g / 3.0
            painter.setPen(QPen(QColor(palette["border"]), 1, Qt.DotLine))
            painter.drawLine(int(left), int(gy), int(right), int(gy))
            painter.setPen(QColor(palette["muted"]))
            v = maximum * (3 - g) / 3.0
            painter.drawText(0, int(gy - 7), 46, 14, Qt.AlignRight | Qt.AlignVCenter, f"{currency}{v:,.0f}")

        hist_pts = [(x_at(i), y_at(p["actual"])) for i, p in enumerate(self.history)]
        fc_start = len(self.history)
        fc_pts = [(x_at(fc_start + i), y_at(p["predicted"])) for i, p in enumerate(self.forecast)]
        upper_pts = [(x_at(fc_start + i), y_at(p["upper"])) for i, p in enumerate(self.forecast)]
        lower_pts = [(x_at(fc_start + i), y_at(p["lower"])) for i, p in enumerate(self.forecast)]

        # Shaded 95% confidence interval for ML forecast
        if upper_pts and lower_pts:
            band = QPainterPath()
            band.moveTo(*upper_pts[0])
            for pt in upper_pts[1:]:
                band.lineTo(*pt)
            for pt in reversed(lower_pts):
                band.lineTo(*pt)
            band.closeSubpath()
            band_color = QColor("#68A8ED")
            band_color.setAlpha(45)
            painter.fillPath(band, band_color)

        if hist_pts:
            hp = QPainterPath()
            hp.moveTo(*hist_pts[0])
            for pt in hist_pts[1:]:
                hp.lineTo(*pt)
            painter.setPen(QPen(QColor(palette["accent"]), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPath(hp)

        if fc_pts:
            fp = QPainterPath()
            if hist_pts:
                fp.moveTo(*hist_pts[-1])
                fp.lineTo(*fc_pts[0])
            else:
                fp.moveTo(*fc_pts[0])
            for pt in fc_pts[1:]:
                fp.lineTo(*pt)
            painter.setPen(QPen(QColor("#68A8ED"), 2.6, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPath(fp)

        combined = self.history + self.forecast
        step = max(1, total // 7)
        painter.setPen(QColor(palette["secondary"]))
        for i in range(0, total, step):
            painter.drawText(int(x_at(i) - 22), bottom + 8, 44, 18, Qt.AlignCenter, combined[i]["label"])

        if 0 <= self._hover_idx < total:
            hx = x_at(self._hover_idx)
            entry = combined[self._hover_idx]
            val = entry.get("actual", entry.get("predicted", 0.0))
            hy = y_at(val)
            kind = "Actual" if "actual" in entry else "ML Forecast"
            tip = f"{entry['label']} ({kind})  ·  {currency}{val:,.2f}"

            painter.setPen(QPen(QColor(palette["accent"]), 1.1, Qt.DashLine))
            painter.drawLine(QPointF(hx, top), QPointF(hx, bottom))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#68A8ED" if kind == "ML Forecast" else palette["accent"]))
            painter.drawEllipse(QPointF(hx, hy), 5.0, 5.0)

            tw = max(165.0, painter.fontMetrics().horizontalAdvance(tip) + 20.0)
            tx = min(max(float(left), hx - tw / 2.0), float(right) - tw)
            tip_rect = QRectF(tx, 4.0, tw, 24.0)
            bg = QColor(palette["panel"])
            bg.setAlpha(240)
            painter.setPen(QPen(QColor(palette["accent_border"]), 1.0))
            painter.setBrush(bg)
            painter.drawRoundedRect(tip_rect, 8.0, 8.0)
            painter.setPen(QColor(palette["text"]))
            painter.drawText(tip_rect, Qt.AlignCenter, tip)


class ForecastPanel(QWidget):
    """ML sales forecasting & medicine demand prediction subview."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = SalesForecastEngine()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(12)

        chart_card = InteractiveCard(corner_radius=14)
        chart_card.setObjectName("workspacePanel")
        c_layout = QVBoxLayout(chart_card)
        c_layout.setContentsMargins(16, 14, 16, 14)

        hdr = QHBoxLayout()
        title = QLabel("ML Revenue & Demand Forecast")
        title.setObjectName("panelTitle")
        self.horizon = QComboBox()
        self.horizon.addItem("Next 7 days", 7)
        self.horizon.addItem("Next 14 days", 14)
        self.horizon.addItem("Next 30 days", 30)
        self.horizon.setCurrentIndex(1)
        self.horizon.currentIndexChanged.connect(self.refresh)
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(QLabel("Horizon:"))
        hdr.addWidget(self.horizon)
        c_layout.addLayout(hdr)

        self.chart = ForecastChartWidget()
        c_layout.addWidget(self.chart)
        layout.addWidget(chart_card)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpis = {}
        for key, label, accent in (
            ("projected", "Projected Revenue", "mint"),
            ("daily", "Daily Forecast Avg", "blue"),
            ("trend", "Sales Trend", "amber"),
            ("fit", "Model Fit (R² / RMSE)", "coral"),
        ):
            card, v_lbl, d_lbl = _make_metric_card(label, "0", "", accent)
            self.kpis[key] = (v_lbl, d_lbl)
            kpi_row.addWidget(card, 1)
        layout.addLayout(kpi_row)

        table_card = InteractiveCard(corner_radius=14)
        table_card.setObjectName("workspacePanel")
        t_layout = QVBoxLayout(table_card)
        t_layout.setContentsMargins(16, 14, 16, 14)
        t_title = QLabel("Per-Medicine ML Demand & Stockout Risk")
        t_title.setObjectName("panelTitle")
        t_layout.addWidget(t_title)
        self.demand_table = _styled_table(
            ["Medicine", "In Stock", "Daily Velocity", "Predicted Demand", "Days Left", "Order Qty", "Risk"]
        )
        self.demand_table.setMinimumHeight(180)
        t_layout.addWidget(self.demand_table)
        layout.addWidget(table_card)

        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.refresh()

    def refresh(self):
        currency = _currency_prefix()
        days = int(self.horizon.currentData() or 14)
        res = self.engine.forecast_revenue(days_ahead=days)
        self.chart.set_forecast_data(res["history"], res["forecast"])

        self.kpis["projected"][0].setText(f"{currency}{res['projected_total']:,.2f}")
        self.kpis["projected"][1].setText(f"Over next {days} days")
        self.kpis["daily"][0].setText(f"{currency}{res['daily_avg_forecast']:,.2f}")
        self.kpis["daily"][1].setText(res["model_name"])
        self.kpis["trend"][0].setText(res["trend"])
        self.kpis["trend"][1].setText(f"{res['data_points']} active sales days")
        self.kpis["fit"][0].setText(f"R² {res['r2_score']:.2f}")
        self.kpis["fit"][1].setText(f"RMSE {currency}{res['rmse']:,.2f}")

        demands = self.engine.forecast_medicine_demand(days_ahead=days)
        self.demand_table.setRowCount(len(demands))
        for r, row in enumerate(demands):
            days_txt = "∞" if row["days_until_stockout"] >= 999 else f"{row['days_until_stockout']:.1f}d"
            vals = (
                row["medicine_name"],
                str(row["available_stock"]),
                f"{row['daily_velocity']:.2f} / day",
                f"{row['predicted_demand']:.1f}",
                days_txt,
                str(row["recommended_order"]),
                row["risk"],
            )
            for c, v in enumerate(vals):
                self.demand_table.setItem(r, c, _cell(v))


class FinancialAnalyticsPanel(QWidget):
    """Deep financial metrics: valuation, COGS, net margin, expiry risk, and top SKUs."""

    def __init__(self, parent=None):
        super().__init__(parent)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(12)

        grid = QGridLayout()
        grid.setSpacing(10)
        self.kpis = {}
        specs = [
            ("gross", "Gross Profit & Margin", "mint"),
            ("cogs", "COGS & Avg Order", "blue"),
            ("valuation", "Stock Cost / Retail Value", "amber"),
            ("markup", "Unrealized Retail Markup", "mint"),
            ("risk", "Expiry Loss Risk", "coral"),
            ("collection", "Credit Collection Rate", "blue"),
        ]
        for idx, (key, title, accent) in enumerate(specs):
            card, v_lbl, d_lbl = _make_metric_card(title, "0", "", accent)
            self.kpis[key] = (v_lbl, d_lbl)
            grid.addWidget(card, idx // 2, idx % 2)
        layout.addLayout(grid)

        top_card = InteractiveCard(corner_radius=14)
        top_card.setObjectName("workspacePanel")
        t_layout = QVBoxLayout(top_card)
        t_layout.setContentsMargins(16, 14, 16, 14)
        t_title = QLabel("Top Profitable Medicines")
        t_title.setObjectName("panelTitle")
        t_layout.addWidget(t_title)
        self.top_table = _styled_table(
            ["Medicine", "Units Sold", "Revenue", "COGS", "Gross Profit", "Margin %"]
        )
        self.top_table.setMinimumHeight(180)
        t_layout.addWidget(self.top_table)
        layout.addWidget(top_card)

        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.refresh()

    def refresh(self):
        currency = _currency_prefix()
        data = compute_financial_analytics()
        self.kpis["gross"][0].setText(f"{currency}{data['gross_profit']:,.2f}")
        self.kpis["gross"][1].setText(f"{data['net_margin_pct']:.1f}% net margin across {data['sale_count']} sales")
        self.kpis["cogs"][0].setText(f"{currency}{data['cogs']:,.2f}")
        self.kpis["cogs"][1].setText(f"Avg order: {currency}{data['avg_order_value']:,.2f}")
        self.kpis["valuation"][0].setText(
            f"{currency}{data['cost_valuation']:,.0f} / {currency}{data['retail_valuation']:,.0f}"
        )
        self.kpis["valuation"][1].setText("Active inventory purchase vs retail value")
        self.kpis["markup"][0].setText(f"{currency}{data['unrealized_markup']:,.2f}")
        self.kpis["markup"][1].setText(f"Cash share: {data['cash_share_pct']:.1f}% of revenue")
        self.kpis["risk"][0].setText(
            f"{currency}{data['expired_risk_value'] + data['expiring_risk_value']:,.2f}"
        )
        try:
            expiry_days = max(0, int(load_settings().get("expiry_warning_days", 30)))
        except (TypeError, ValueError):
            expiry_days = 30
        self.kpis["risk"][1].setText(
            f"Expired: {currency}{data['expired_risk_value']:,.2f} · Expiring ≤{expiry_days}d: {currency}{data['expiring_risk_value']:,.2f}"
        )
        self.kpis["collection"][0].setText(f"{data['collection_rate_pct']:.1f}%")
        self.kpis["collection"][1].setText(
            f"Pending: {currency}{data['total_pending']:,.2f} ({data['overdue_count']} overdue)"
        )

        top = data["top_medicines"]
        self.top_table.setRowCount(len(top))
        for r, item in enumerate(top):
            vals = (
                item["medicine_name"],
                str(item["units_sold"]),
                f"{currency}{item['revenue']:,.2f}",
                f"{currency}{item['cost']:,.2f}",
                f"{currency}{item['profit']:,.2f}",
                f"{item['margin_pct']:.1f}%",
            )
            for c, v in enumerate(vals):
                self.top_table.setItem(r, c, _cell(v))


class BranchSyncPanel(QWidget):
    """Multi-branch inventory synchronization via Firebase Online Mode or JSON snapshots."""

    def __init__(self, sync_service=None, parent=None):
        super().__init__(parent)
        self.service = sync_service or BranchSyncService()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        actions = QHBoxLayout()
        add_btn = QPushButton("＋  Add Branch")
        add_btn.setObjectName("secondaryAction")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.clicked.connect(self.add_branch)

        cloud_btn = QPushButton("☁  Sync to Firebase Cloud")
        cloud_btn.setObjectName("primaryAction")
        cloud_btn.setCursor(Qt.PointingHandCursor)
        cloud_btn.clicked.connect(self.sync_cloud)

        export_btn = QPushButton("Export Snapshot JSON")
        export_btn.setObjectName("secondaryAction")
        export_btn.setCursor(Qt.PointingHandCursor)
        export_btn.clicked.connect(self.export_snapshot)

        import_btn = QPushButton("Import Peer Snapshot")
        import_btn.setObjectName("secondaryAction")
        import_btn.setCursor(Qt.PointingHandCursor)
        import_btn.clicked.connect(self.import_snapshot)

        for btn in (add_btn, cloud_btn, export_btn, import_btn):
            actions.addWidget(btn)
        actions.addStretch()
        layout.addLayout(actions)

        branches_card = InteractiveCard(corner_radius=14)
        branches_card.setObjectName("workspacePanel")
        b_layout = QVBoxLayout(branches_card)
        b_layout.setContentsMargins(16, 14, 16, 14)
        b_title = QLabel("Registered Branches")
        b_title.setObjectName("panelTitle")
        b_layout.addWidget(b_title)
        self.branch_table = _styled_table(["Code", "Branch Name", "Location", "Role", "Last Synced"])
        self.branch_table.setMinimumHeight(130)
        b_layout.addWidget(self.branch_table)
        layout.addWidget(branches_card, 1)

        logs_card = InteractiveCard(corner_radius=14)
        logs_card.setObjectName("workspacePanel")
        l_layout = QVBoxLayout(logs_card)
        l_layout.setContentsMargins(16, 14, 16, 14)
        l_title = QLabel("Synchronization History")
        l_title.setObjectName("panelTitle")
        l_layout.addWidget(l_title)
        self.log_table = _styled_table(["Branch", "Direction", "Status", "Records", "Details", "Time"])
        self.log_table.setMinimumHeight(140)
        l_layout.addWidget(self.log_table)
        layout.addWidget(logs_card, 1)
        self.refresh()

    def refresh(self):
        branches = self.service.get_all_branches()
        self.branch_table.setRowCount(len(branches))
        for r, b in enumerate(branches):
            vals = (
                b["branch_code"],
                b["branch_name"],
                b["location"] or "—",
                "Primary" if b["is_current"] else "Peer Branch",
                b["last_synced_at"] or "Never",
            )
            for c, v in enumerate(vals):
                self.branch_table.setItem(r, c, _cell(v))

        logs = self.service.get_sync_logs()
        self.log_table.setRowCount(len(logs))
        for r, log in enumerate(logs):
            vals = (
                log["branch_code"],
                log["direction"],
                log["status"].upper(),
                str(log["records_synced"]),
                log["details"] or "—",
                log["synced_at"] or "—",
            )
            for c, v in enumerate(vals):
                self.log_table.setItem(r, c, _cell(v))

    def add_branch(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Peer Branch")
        form = QFormLayout(dlg)
        code = QLineEdit()
        code.setPlaceholderText("e.g. BR-02")
        name = QLineEdit()
        location = QLineEdit()
        form.addRow("Branch code*", code)
        form.addRow("Branch name*", name)
        form.addRow("Location", location)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec_() == QDialog.Accepted:
            try:
                self.service.add_branch(code.text(), name.text(), location.text())
                self.refresh()
                _notify(self, "Branch added.")
            except Exception as error:
                QMessageBox.warning(self, "MediStock", str(error))

    def sync_cloud(self):
        try:
            snap = self.service.sync_with_cloud()
            self.refresh()
            _notify(self, f"Synced {snap['medicine_count']} items to Firebase Cloud.")
        except Exception as error:
            self.refresh()
            QMessageBox.warning(self, "MediStock — Branch Sync", str(error))

    def export_snapshot(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export Branch Snapshot", "branch_snapshot.json", "JSON (*.json)")
        if path:
            try:
                if not path.lower().endswith(".json"):
                    path += ".json"
                self.service.export_branch_snapshot(path)
                self.refresh()
                _notify(self, "Branch snapshot exported.")
            except Exception as error:
                QMessageBox.warning(self, "MediStock", str(error))

    def import_snapshot(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import Peer Branch Snapshot", "", "JSON (*.json)")
        if path:
            try:
                data = self.service.import_branch_snapshot(path)
                self.refresh()
                _notify(self, f"Imported snapshot from {data.get('branch_name', 'branch')}.")
            except Exception as error:
                QMessageBox.warning(self, "MediStock", str(error))


class _PairingMatrixWidget(QWidget):
    """Deterministic QR-style pairing matrix graphic for Mobile Companion setup."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(132, 132)
        self._payload = "medistock"

    def set_payload(self, payload):
        self._payload = str(payload)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawRoundedRect(QRectF(0, 0, 132, 132), 12, 12)

        digest = hashlib.sha256(self._payload.encode("utf-8")).digest()
        grid = 13
        cell = 8.0
        offset = 14.0
        dark = QColor("#0B1120")
        painter.setBrush(dark)

        # Finder corners + deterministic hash cells
        for r in range(grid):
            for c in range(grid):
                in_tl = r < 4 and c < 4
                in_tr = r < 4 and c >= grid - 4
                in_bl = r >= grid - 4 and c < 4
                if in_tl or in_tr or in_bl:
                    lr = r if r < 4 else r - (grid - 4)
                    lc = c if c < 4 else c - (grid - 4)
                    on = lr in (0, 3) or lc in (0, 3) or (lr == 1 and lc == 1) or (lr == 2 and lc == 2)
                else:
                    bit = (r * grid + c) % 256
                    on = bool(digest[bit // 8] & (1 << (bit % 8)))
                if on:
                    painter.drawRect(QRectF(offset + c * cell, offset + r * cell, cell - 1, cell - 1))


class MobileIntegrationPanel(QWidget):
    """Embedded REST bridge and pairing panel for MediStock Mobile companion apps."""

    def __init__(self, bridge_service=None, parent=None):
        super().__init__(parent)
        self.bridge = bridge_service or mobile_bridge_service
        settings = load_settings()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        card = InteractiveCard(corner_radius=14)
        card.setObjectName("workspacePanel")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(16, 14, 16, 14)
        c_layout.setSpacing(10)

        title = QLabel("Mobile App REST Bridge & Web Companion")
        title.setObjectName("panelTitle")
        desc = QLabel(
            "Start the bridge to open the Mobile Companion on this PC or any phone on the same Wi-Fi, "
            "or connect mobile scanners via token-authenticated JSON endpoints."
        )
        desc.setObjectName("helperText")
        desc.setWordWrap(True)
        c_layout.addWidget(title)
        c_layout.addWidget(desc)

        body = QHBoxLayout()
        body.setSpacing(16)
        self.qr_widget = _PairingMatrixWidget()
        body.addWidget(self.qr_widget)

        form_col = QVBoxLayout()
        form = QFormLayout()
        self.port_input = QSpinBox()
        self.port_input.setRange(1024, 65535)
        self.port_input.setValue(int(settings.get("mobile_api_port", 8765)))
        self.token_input = QLineEdit()
        self.token_input.setReadOnly(True)
        self.token_input.setEchoMode(QLineEdit.Password)
        self.remote_checkbox = QCheckBox("Allow LAN / Remote Wi-Fi Access (explicit confirmation required)")
        self.remote_checkbox.setChecked(bool(settings.get("mobile_remote_access", False)))
        form.addRow("API Port", self.port_input)
        form.addRow("Pairing Token", self.token_input)
        form.addRow("Network Scope", self.remote_checkbox)
        form_col.addLayout(form)

        btn_row = QHBoxLayout()
        self.toggle_btn = QPushButton("Start Mobile Bridge")
        self.toggle_btn.setObjectName("primaryAction")
        self.toggle_btn.setCursor(Qt.PointingHandCursor)
        self.toggle_btn.clicked.connect(self.toggle_server)

        self.open_btn = QPushButton("Open Companion")
        self.open_btn.setObjectName("secondaryAction")
        self.open_btn.setCursor(Qt.PointingHandCursor)
        self.open_btn.clicked.connect(self.open_companion)

        self.copy_btn = QPushButton("Copy URL")
        self.copy_btn.setObjectName("secondaryAction")
        self.copy_btn.setCursor(Qt.PointingHandCursor)
        self.copy_btn.clicked.connect(self.copy_link)

        self.copy_tok_btn = QPushButton("Copy Token")
        self.copy_tok_btn.setObjectName("secondaryAction")
        self.copy_tok_btn.setCursor(Qt.PointingHandCursor)
        self.copy_tok_btn.clicked.connect(self.copy_token)

        self.rotate_btn = QPushButton("Rotate Token")
        self.rotate_btn.setObjectName("secondaryAction")
        self.rotate_btn.setCursor(Qt.PointingHandCursor)
        self.rotate_btn.clicked.connect(self.rotate_token)

        self.test_btn = QPushButton("Test API")
        self.test_btn.setObjectName("secondaryAction")
        self.test_btn.setCursor(Qt.PointingHandCursor)
        self.test_btn.clicked.connect(self.test_api)

        for b in (
            self.toggle_btn,
            self.open_btn,
            self.copy_btn,
            self.copy_tok_btn,
            self.rotate_btn,
            self.test_btn,
        ):
            btn_row.addWidget(b)
        form_col.addLayout(btn_row)

        self.status_badge = QLabel("Stopped")
        self.status_badge.setObjectName("reportSummary")
        self.status_badge.setWordWrap(True)
        form_col.addWidget(self.status_badge)
        body.addLayout(form_col, 1)
        c_layout.addLayout(body)

        self.endpoint_label = QLabel()
        self.endpoint_label.setObjectName("helperText")
        self.endpoint_label.setWordWrap(True)
        c_layout.addWidget(self.endpoint_label)

        howto = QLabel(
            "Security: Binds to 127.0.0.1 (localhost) by default with a random cryptographic token stored in Windows "
            "Credential Manager. Query-string tokens are disabled — pass header 'X-MediStock-Token' or paste the token "
            "inside the Mobile Companion page."
        )
        howto.setObjectName("helperText")
        howto.setWordWrap(True)
        c_layout.addWidget(howto)
        layout.addWidget(card)
        layout.addStretch()
        self.refresh()

    def refresh(self):
        info = self.bridge.pairing_info()
        self.token_input.setText(info["token"])
        self.qr_widget.set_payload(info["lan_url"])
        running = info["running"]
        self.open_btn.setEnabled(running)
        self.copy_btn.setEnabled(running)
        self.test_btn.setEnabled(running)
        if running:
            self.toggle_btn.setText("Stop Mobile Bridge")
            scope = "LAN (0.0.0.0)" if info.get("allow_remote") else "Localhost Only (127.0.0.1)"
            self.status_badge.setText(f"Active · {scope} · URL: {info['lan_url']}")
        else:
            self.toggle_btn.setText("Start Mobile Bridge")
            self.status_badge.setText("Stopped — binds to 127.0.0.1 by default")
        self.endpoint_label.setText(
            "Endpoints (header X-MediStock-Token required): " + "  •  ".join(info["endpoints"])
        )

    def open_companion(self):
        info = self.bridge.pairing_info()
        if not info["running"]:
            return QMessageBox.warning(self, "MediStock", "Start the Mobile Bridge first.")
        webbrowser.open(info["local_url"])
        _notify(self, "Opened Mobile Companion in browser (enter pairing token inside the page).")

    def copy_link(self):
        info = self.bridge.pairing_info()
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(info["lan_url"])
        _notify(self, "Copied bridge URL (without token) to clipboard.")

    def copy_token(self):
        info = self.bridge.pairing_info()
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(info["token"])
        _notify(self, "Copied cryptographic pairing token to clipboard.")

    def rotate_token(self):
        reply = QMessageBox.question(
            self,
            "Rotate Pairing Token",
            "Generate a new random pairing token? Connected mobile clients using the old token will need the new one.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply != QMessageBox.Yes:
            return
        self.bridge.rotate_token()
        self.refresh()
        _notify(self, "Pairing token rotated securely.")

    def test_api(self):
        info = self.bridge.pairing_info()
        try:
            resp = requests.get(
                f"{info['base_url']}/api/health",
                headers={"X-MediStock-Token": info["token"]},
                timeout=3,
            )
            data = resp.json()
            _notify(self, f"API OK ({resp.status_code}) — {data.get('inventory_count', 0)} active items")
        except Exception as error:
            QMessageBox.warning(self, "MediStock — Mobile Bridge", str(error))

    def toggle_server(self):
        try:
            if self.bridge.is_running():
                self.bridge.stop()
                _notify(self, "Mobile bridge stopped.", kind="info")
            else:
                allow_remote = self.remote_checkbox.isChecked()
                if allow_remote:
                    confirm = QMessageBox.question(
                        self,
                        "Confirm Remote Network Exposure",
                        "Exposing the Mobile Bridge on your LAN (0.0.0.0) allows devices on the same network "
                        "to reach the bridge using your pairing token.\n\n"
                        "Do you want to enable remote LAN access?",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    if confirm != QMessageBox.Yes:
                        self.remote_checkbox.setChecked(False)
                        allow_remote = False

                settings = load_settings()
                settings["mobile_api_port"] = self.port_input.value()
                settings["mobile_remote_access"] = allow_remote
                save_settings(settings)
                port = self.bridge.start(
                    host="0.0.0.0" if allow_remote else "127.0.0.1",
                    port=settings["mobile_api_port"],
                    allow_remote=allow_remote,
                )
                _notify(
                    self,
                    f"Mobile bridge started on {'0.0.0.0' if allow_remote else '127.0.0.1'}:{port}.",
                )
            self.refresh()
        except Exception as error:
            QMessageBox.warning(self, "MediStock — Mobile Bridge", str(error))


class NotificationsPanel(QWidget):
    """Automated Email (Resend / Gmail SMTP) & SMS alert configuration and dispatch log."""

    def __init__(self, notification_service=None, email_service=None, parent=None):
        super().__init__(parent)
        self.service = notification_service or NotificationService()
        self.email_service = email_service or EmailNotificationService(parent=self)
        self._connected_email_service = None
        self._test_sending = False
        self._connect_email_service(self.email_service)
        settings = load_settings()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        cfg_card = InteractiveCard(corner_radius=14)
        cfg_card.setObjectName("workspacePanel")
        c_layout = QVBoxLayout(cfg_card)
        c_layout.setContentsMargins(16, 14, 16, 14)
        c_layout.setSpacing(10)

        title = QLabel("Automated Email & SMS Alerts")
        title.setObjectName("panelTitle")
        c_layout.addWidget(title)

        self.recipient_label = QLabel("")
        self.recipient_label.setObjectName("helperText")
        self.recipient_label.setWordWrap(True)
        c_layout.addWidget(self.recipient_label)

        form = QFormLayout()
        self.auto_toggle = IOSToggleSwitch("Automatically dispatch alerts when checking inventory")
        self.auto_toggle.setChecked(bool(settings.get("auto_notify_enabled", False)))

        self.desktop_enabled_toggle = IOSToggleSwitch("Enable Windows desktop notifications")
        self.desktop_enabled_toggle.setChecked(bool(settings.get("desktop_notifications_enabled", True)))

        self.email_enabled_toggle = IOSToggleSwitch("Enable automated email notifications")
        self.email_enabled_toggle.setChecked(bool(settings.get("email_notifications_enabled", True)))

        self.email_provider_combo = QComboBox()
        self.email_provider_combo.addItem("Resend", PROVIDER_RESEND)
        self.email_provider_combo.addItem("Gmail SMTP", PROVIDER_GMAIL_SMTP)
        self.email_provider_combo.currentIndexChanged.connect(self._on_provider_changed)

        form.addRow("Automation", self.auto_toggle)
        form.addRow("Desktop Alerts", self.desktop_enabled_toggle)
        form.addRow("Email Alerts", self.email_enabled_toggle)
        form.addRow("Email Provider", self.email_provider_combo)
        c_layout.addLayout(form)

        # --- Resend Provider Panel ---
        self.resend_container = QWidget()
        resend_form = QFormLayout(self.resend_container)
        resend_form.setContentsMargins(0, 2, 0, 2)
        resend_form.setSpacing(8)
        self.resend_provider_value = QLabel("Resend")
        self.resend_from_value = QLabel("—")
        self.resend_status_value = QLabel("Not Configured")
        self.resend_status_value.setObjectName("reportSummary")
        self.resend_test_btn = QPushButton("Send Test Email")
        self.resend_test_btn.setObjectName("secondaryAction")
        self.resend_test_btn.setCursor(Qt.PointingHandCursor)
        self.resend_test_btn.clicked.connect(lambda: self.send_test_email(PROVIDER_RESEND))
        resend_hint = QLabel(
            "API key is loaded securely from your local .env file (RESEND_API_KEY) and is never shown here."
        )
        resend_hint.setObjectName("helperText")
        resend_hint.setWordWrap(True)
        resend_form.addRow("Provider", self.resend_provider_value)
        resend_form.addRow("Sender Email", self.resend_from_value)
        resend_form.addRow("Status", self.resend_status_value)
        resend_form.addRow("", resend_hint)
        resend_form.addRow("", self.resend_test_btn)
        c_layout.addWidget(self.resend_container)

        # --- Gmail SMTP Provider Panel ---
        self.gmail_container = QWidget()
        gmail_form = QFormLayout(self.gmail_container)
        gmail_form.setContentsMargins(0, 2, 0, 2)
        gmail_form.setSpacing(8)
        self.smtp_host = QLineEdit(settings.get("smtp_host", "") or DEFAULT_GMAIL_SMTP_HOST)
        self.smtp_host.setPlaceholderText(DEFAULT_GMAIL_SMTP_HOST)
        self.smtp_port = QSpinBox()
        self.smtp_port.setRange(1, 65535)
        self.smtp_port.setValue(int(settings.get("smtp_port", DEFAULT_GMAIL_SMTP_PORT) or DEFAULT_GMAIL_SMTP_PORT))
        self.smtp_user = QLineEdit(settings.get("smtp_user", ""))
        self.smtp_user.setPlaceholderText("yourname@gmail.com")
        self.smtp_pass = QLineEdit()
        self.smtp_pass.setEchoMode(QLineEdit.Password)
        self.smtp_pass.setPlaceholderText("16-character Google App Password")
        self.gmail_status_label = QLabel("")
        self.gmail_status_label.setObjectName("helperText")
        self.gmail_status_label.setWordWrap(True)
        self.gmail_test_btn = QPushButton("Send Test Email")
        self.gmail_test_btn.setObjectName("secondaryAction")
        self.gmail_test_btn.setCursor(Qt.PointingHandCursor)
        self.gmail_test_btn.clicked.connect(lambda: self.send_test_email(PROVIDER_GMAIL_SMTP))
        gmail_form.addRow("SMTP Host / Port", self._pair_row(self.smtp_host, self.smtp_port))
        gmail_form.addRow("SMTP Username", self.smtp_user)
        gmail_form.addRow("SMTP App Password", self.smtp_pass)
        gmail_form.addRow("", self.gmail_status_label)
        gmail_form.addRow("", self.gmail_test_btn)
        c_layout.addWidget(self.gmail_container)

        # --- Preserved SMS & Manual Digest Section ---
        extra_form = QFormLayout()
        self.email_to = QLineEdit(settings.get("alert_email_to", ""))
        self.email_to.setPlaceholderText("alerts@pharmacy.com")
        self.sms_to = QLineEdit(settings.get("sms_to", ""))
        self.sms_to.setPlaceholderText("+91XXXXXXXXXX")
        self.sms_webhook = QLineEdit(settings.get("sms_webhook_url", ""))
        self.sms_webhook.setPlaceholderText("https://your-sms-gateway.example/send")
        extra_form.addRow("Manual Digest Email", self.email_to)
        extra_form.addRow("SMS Phone To", self.sms_to)
        extra_form.addRow("SMS Webhook URL", self.sms_webhook)
        c_layout.addLayout(extra_form)

        actions = QHBoxLayout()
        save_btn = QPushButton("Save Alert Channels")
        save_btn.setObjectName("secondaryAction")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.clicked.connect(self.save_channels)

        send_btn = QPushButton("Run Alert Check && Send Now")
        send_btn.setObjectName("primaryAction")
        send_btn.setCursor(Qt.PointingHandCursor)
        send_btn.clicked.connect(self.send_now)

        actions.addStretch()
        actions.addWidget(save_btn)
        actions.addWidget(send_btn)
        c_layout.addLayout(actions)
        layout.addWidget(cfg_card)

        log_card = InteractiveCard(corner_radius=14)
        log_card.setObjectName("workspacePanel")
        l_layout = QVBoxLayout(log_card)
        l_layout.setContentsMargins(16, 14, 16, 14)
        l_head = QHBoxLayout()
        l_title = QLabel("Notification Dispatch History")
        l_title.setObjectName("panelTitle")
        l_head.addWidget(l_title, 1)
        l_refresh = QPushButton("⟳  Refresh")
        l_refresh.setObjectName("secondaryAction")
        l_refresh.setCursor(Qt.PointingHandCursor)
        l_refresh.clicked.connect(self.refresh)
        l_head.addWidget(l_refresh)
        l_layout.addLayout(l_head)
        self.log_table = _styled_table(["Channel", "Recipient", "Subject / Message", "Status", "Details", "Time"])
        self.log_table.setMinimumHeight(140)
        l_layout.addWidget(self.log_table)
        layout.addWidget(log_card, 1)
        self.refresh()

    def _connect_email_service(self, svc):
        if self._connected_email_service is svc:
            return
        if self._connected_email_service is not None:
            try:
                self._connected_email_service.email_dispatched.disconnect(self._on_email_dispatched)
            except (TypeError, RuntimeError):
                pass
        self._connected_email_service = svc
        if svc is not None and hasattr(svc, "email_dispatched"):
            svc.email_dispatched.connect(self._on_email_dispatched)

    def set_email_service(self, email_service):
        """Attach the application's shared EmailNotificationService instance."""
        self.email_service = email_service
        self._connect_email_service(email_service)
        self.refresh()

    def _on_provider_changed(self, *_):
        selected = self.email_provider_combo.currentData() or PROVIDER_RESEND
        is_gmail = selected == PROVIDER_GMAIL_SMTP
        self.resend_container.setVisible(not is_gmail)
        self.gmail_container.setVisible(is_gmail)

    @staticmethod
    def _pair_row(left_w, right_w):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(left_w, 2)
        row.addWidget(right_w, 1)
        return w

    def _current_cfg(self):
        cfg = load_settings()
        cfg.update({
            "auto_notify_enabled": self.auto_toggle.isChecked(),
            "desktop_notifications_enabled": self.desktop_enabled_toggle.isChecked(),
            "email_notifications_enabled": self.email_enabled_toggle.isChecked(),
            "email_provider": self.email_provider_combo.currentData() or PROVIDER_RESEND,
            "alert_email_to": self.email_to.text().strip(),
            "smtp_host": self.smtp_host.text().strip() or DEFAULT_GMAIL_SMTP_HOST,
            "smtp_port": self.smtp_port.value(),
            "smtp_user": self.smtp_user.text().strip(),
            "sms_to": self.sms_to.text().strip(),
            "sms_webhook_url": self.sms_webhook.text().strip(),
        })
        cfg.pop("smtp_password", None)
        return cfg

    def _save_provider_config(self, strict=False):
        uid = self.email_service.active_workspace_uid()
        if not uid or uid == GUEST_UID:
            if strict:
                QMessageBox.warning(
                    self,
                    "MediStock — Email Provider",
                    "Sign in to an authenticated account to configure email providers.",
                )
            return False
        selected = self.email_provider_combo.currentData() or PROVIDER_RESEND
        host = self.smtp_host.text().strip() or DEFAULT_GMAIL_SMTP_HOST
        port = self.smtp_port.value()
        user = self.smtp_user.text().strip()
        password = self.smtp_pass.text().strip()

        if selected == PROVIDER_GMAIL_SMTP and strict:
            if not user or "@" not in user:
                QMessageBox.warning(
                    self,
                    "MediStock — Gmail SMTP",
                    "Enter a valid Gmail address for SMTP Username.",
                )
                return False
            has_existing = bool(self.email_service.get_email_config(uid).get("has_smtp_password"))
            if not password and not has_existing:
                QMessageBox.warning(
                    self,
                    "MediStock — Gmail SMTP",
                    "Enter your 16-character Google App Password (normal Google passwords are not supported).",
                )
                return False

        self.email_service.save_email_config(
            workspace_uid=uid,
            email_provider=selected,
            smtp_host=host,
            smtp_port=port,
            smtp_user=user,
            smtp_app_password=password if password else None,
        )
        # Never keep plaintext App Password sitting in the QLineEdit after saving.
        if password:
            self.smtp_pass.clear()
        return True

    def save_channels(self):
        cfg = self._current_cfg()
        try:
            uid = self.email_service.active_workspace_uid()
            if uid and uid != GUEST_UID:
                selected = self.email_provider_combo.currentData() or PROVIDER_RESEND
                if not self._save_provider_config(strict=(selected == PROVIDER_GMAIL_SMTP)):
                    return
            if save_settings(cfg):
                self.refresh()
                _notify(self, "Notification channels saved.")
            else:
                QMessageBox.warning(self, "MediStock", "Could not save notification settings.")
        except Exception as error:
            QMessageBox.warning(self, "MediStock — Notifications", str(error))

    def send_test_email(self, provider_name=None):
        uid = self.email_service.active_workspace_uid()
        if not uid or uid == GUEST_UID:
            QMessageBox.warning(
                self,
                "MediStock — Test Email",
                "Guest Mode receives desktop notifications only. Sign in to send a test email.",
            )
            return
        recipient = self.email_service.get_authenticated_recipient(uid)
        if not recipient:
            QMessageBox.warning(
                self,
                "MediStock — Test Email",
                "No valid authenticated Firebase user email found for this workspace.",
            )
            return

        selected = provider_name or self.email_provider_combo.currentData() or PROVIDER_RESEND
        smtp_override = None

        if selected == PROVIDER_RESEND:
            status = self.email_service.get_resend_status()
            if not status.get("configured"):
                QMessageBox.warning(
                    self,
                    "MediStock — Resend Test Email",
                    "Resend is not configured. Check RESEND_API_KEY and RESEND_FROM_EMAIL in your .env file.",
                )
                return
        elif selected == PROVIDER_GMAIL_SMTP:
            host = self.smtp_host.text().strip() or DEFAULT_GMAIL_SMTP_HOST
            port = self.smtp_port.value()
            user = self.smtp_user.text().strip()
            entered_pw = self.smtp_pass.text().strip()
            has_existing = bool(self.email_service.get_email_config(uid).get("has_smtp_password"))
            if not user or "@" not in user:
                QMessageBox.warning(
                    self,
                    "MediStock — Gmail SMTP Test Email",
                    "Enter a valid Gmail address for SMTP Username.",
                )
                return
            if not entered_pw and not has_existing:
                QMessageBox.warning(
                    self,
                    "MediStock — Gmail SMTP Test Email",
                    "Enter your 16-character Google App Password before testing Gmail SMTP.",
                )
                return
            smtp_override = {
                "smtp_host": host,
                "smtp_port": port,
                "smtp_user": user,
                "smtp_password": entered_pw,
            }

        self._test_sending = True
        self.resend_test_btn.setEnabled(False)
        self.gmail_test_btn.setEnabled(False)
        label = PROVIDER_LABELS.get(selected, selected)
        _notify(self, f"Sending test email via {label} to {recipient}…", kind="info")

        res = self.email_service.send_test_email(
            workspace_uid=uid,
            provider_name=selected,
            async_send=True,
            smtp_override=smtp_override,
        )
        if res.get("skipped"):
            self._test_sending = False
            self._update_test_buttons(uid)
            QMessageBox.warning(self, "MediStock — Test Email", res.get("error", "Test email skipped."))

    def _on_email_dispatched(self, result):
        if result.get("is_test"):
            self._test_sending = False
            self._update_test_buttons(self.email_service.active_workspace_uid())
            label = PROVIDER_LABELS.get(result.get("provider"), "Email")
            if result.get("status") == "sent":
                _notify(
                    self,
                    f"Test email sent via {label} to {result.get('recipient')}.",
                    kind="success",
                )
            else:
                QMessageBox.warning(
                    self,
                    f"MediStock — {label} Test Failed",
                    result.get("error") or "Test email delivery failed.",
                )
        self.refresh()

    def _update_test_buttons(self, uid):
        is_guest = not uid or uid == GUEST_UID
        has_recipient = bool(self.email_service.get_authenticated_recipient(uid)) if not is_guest else False
        can_send = (not is_guest) and has_recipient and (not self._test_sending)
        self.resend_test_btn.setEnabled(can_send)
        self.gmail_test_btn.setEnabled(can_send)

    def send_now(self):
        cfg = self._current_cfg()
        try:
            uid = self.email_service.active_workspace_uid()
            if uid and uid != GUEST_UID:
                self._save_provider_config(strict=False)
                # Pass runtime SMTP password from secure store ONLY in-memory for legacy manual call
                runtime_cfg = dict(cfg)
                runtime_cfg["smtp_password"] = self.email_service._credential_store.load_smtp_password(uid)
            else:
                runtime_cfg = cfg
            save_settings(cfg)
            res = self.service.dispatch_inventory_alerts(settings=runtime_cfg)
            self.refresh()
            if res["dispatched"]:
                _notify(self, f"Processed {res['alert_count']} active alert(s).")
            else:
                _notify(self, res.get("message", "No active inventory alerts."), kind="info")
        except Exception as error:
            self.refresh()
            QMessageBox.warning(self, "MediStock — Notifications", str(error))

    def refresh(self):
        uid = self.email_service.active_workspace_uid()
        is_guest = not uid or uid == GUEST_UID

        if is_guest:
            self.recipient_label.setText(
                "Guest Mode active: email notifications are disabled (desktop alerts only). "
                "Sign in to an authenticated account to enable Resend or Gmail SMTP."
            )
            self.email_provider_combo.setEnabled(False)
        else:
            recipient = self.email_service.get_authenticated_recipient(uid)
            self.recipient_label.setText(
                f"Alert recipient (Firebase account): {recipient}"
                if recipient
                else "Authenticated workspace active, but no active Firebase email session found."
            )
            self.email_provider_combo.setEnabled(True)

        # Refresh channel toggles
        settings = load_settings()
        self.desktop_enabled_toggle.setChecked(bool(settings.get("desktop_notifications_enabled", True)))
        self.email_enabled_toggle.setChecked(bool(settings.get("email_notifications_enabled", True)))

        # Refresh Resend status (never displays API key!)
        resend_status = self.email_service.get_resend_status()
        self.resend_from_value.setText(resend_status["from_email"] or "Not set in .env")
        self.resend_status_value.setText(
            "Configured" if resend_status["configured"] else "Not Configured"
        )

        # Refresh per-user provider selection and non-secret Gmail settings
        email_cfg = self.email_service.get_email_config(uid)
        self.email_provider_combo.blockSignals(True)
        idx = self.email_provider_combo.findData(email_cfg.get("email_provider", PROVIDER_RESEND))
        self.email_provider_combo.setCurrentIndex(max(0, idx))
        self.email_provider_combo.blockSignals(False)

        self.smtp_host.setText(email_cfg.get("smtp_host") or DEFAULT_GMAIL_SMTP_HOST)
        self.smtp_port.setValue(int(email_cfg.get("smtp_port") or DEFAULT_GMAIL_SMTP_PORT))
        self.smtp_user.setText(email_cfg.get("smtp_user") or "")
        if email_cfg.get("has_smtp_password"):
            self.smtp_pass.setPlaceholderText("Saved securely (leave blank to keep existing)")
            self.gmail_status_label.setText(
                "Gmail App Password is saved securely in Windows Credential Manager. "
                "Use a Google App Password, not your normal Google password."
            )
        else:
            self.smtp_pass.setPlaceholderText("16-character Google App Password")
            self.gmail_status_label.setText(
                "Not configured yet. Enter your Gmail address and a 16-character Google App Password "
                "(stored securely in Windows Credential Manager, never in JSON or SQLite)."
            )

        self._on_provider_changed()
        self._update_test_buttons(uid)

        logs = self.service.get_logs()
        self.log_table.setRowCount(len(logs))
        for r, log in enumerate(logs):
            preview = log["subject"] or log["message"]
            vals = (
                log["channel"].upper(),
                log["recipient"],
                preview[:60],
                log["status"].upper(),
                log["details"] or "—",
                log["sent_at"] or "—",
            )
            for c, v in enumerate(vals):
                self.log_table.setItem(r, c, _cell(v))


class BackupAuditPanel(QWidget):
    """Workspace-isolated SQLite backup/restore UI and immutable audit log viewer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._backup_paths = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        backup_card = InteractiveCard(corner_radius=14)
        backup_card.setObjectName("workspacePanel")
        b_layout = QVBoxLayout(backup_card)
        b_layout.setContentsMargins(16, 14, 16, 14)
        b_layout.setSpacing(10)

        head = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Workspace Backups && Integrity Recovery")
        title.setObjectName("panelTitle")
        self.workspace_label = QLabel("Active Workspace: Guest Mode")
        self.workspace_label.setObjectName("helperText")
        title_col.addWidget(title)
        title_col.addWidget(self.workspace_label)
        head.addLayout(title_col, 1)

        self.create_btn = QPushButton("Create Backup Now")
        self.create_btn.setObjectName("primaryAction")
        self.create_btn.setCursor(Qt.PointingHandCursor)
        self.create_btn.clicked.connect(self.create_backup)

        self.verify_btn = QPushButton("Verify Selected")
        self.verify_btn.setObjectName("secondaryAction")
        self.verify_btn.setCursor(Qt.PointingHandCursor)
        self.verify_btn.clicked.connect(self.verify_selected)

        self.restore_btn = QPushButton("Restore Selected")
        self.restore_btn.setObjectName("secondaryAction")
        self.restore_btn.setCursor(Qt.PointingHandCursor)
        self.restore_btn.clicked.connect(self.restore_selected)

        self.import_btn = QPushButton("Restore File…")
        self.import_btn.setObjectName("secondaryAction")
        self.import_btn.setCursor(Qt.PointingHandCursor)
        self.import_btn.clicked.connect(self.restore_from_file)

        for btn in (self.create_btn, self.verify_btn, self.restore_btn, self.import_btn):
            head.addWidget(btn)
        b_layout.addLayout(head)

        self.backup_table = _styled_table(["Backup File", "Size (KB)", "SHA-256", "Created At"])
        self.backup_table.setMinimumHeight(140)
        b_layout.addWidget(self.backup_table)
        layout.addWidget(backup_card)

        audit_card = InteractiveCard(corner_radius=14)
        audit_card.setObjectName("workspacePanel")
        a_layout = QVBoxLayout(audit_card)
        a_layout.setContentsMargins(16, 14, 16, 14)
        a_layout.setSpacing(8)

        audit_head = QHBoxLayout()
        a_title = QLabel("Immutable Audit Log && Sync Outbox Status")
        a_title.setObjectName("panelTitle")
        self.outbox_summary = QLabel("Outbox: 0 pending · 0 conflicts")
        self.outbox_summary.setObjectName("helperText")
        audit_head.addWidget(a_title, 1)
        audit_head.addWidget(self.outbox_summary)
        a_layout.addLayout(audit_head)

        self.audit_table = _styled_table(["Time", "Account", "Operation", "Entity", "Entity ID", "Details"])
        self.audit_table.setMinimumHeight(160)
        a_layout.addWidget(self.audit_table)
        layout.addWidget(audit_card, 1)
        self.refresh()

    def _selected_backup_path(self):
        row = self.backup_table.currentRow()
        if row < 0 or row >= len(self._backup_paths):
            return None
        return self._backup_paths[row]

    def create_backup(self):
        try:
            info = BackupService.create_backup(reason="manual")
            self.refresh()
            _notify(self, f"Verified backup created: {info['filename']}")
        except Exception as error:
            QMessageBox.warning(self, "MediStock — Backups", str(error))

    def verify_selected(self):
        path = self._selected_backup_path()
        if not path:
            return QMessageBox.information(self, "MediStock — Backups", "Select a backup row first.")
        try:
            BackupService.verify_backup(path)
            _notify(self, "Backup checksum and SQLite integrity verified (OK).")
        except Exception as error:
            QMessageBox.warning(self, "MediStock — Backups", str(error))

    def _perform_restore(self, path):
        reply = QMessageBox.question(
            self,
            "Restore Workspace Database",
            "Restore the selected backup into the current workspace?\n\n"
            "A safety snapshot of the current database will be created automatically before restoring.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        try:
            BackupService.restore_backup(path)
            window = self.window()
            if window is not None and hasattr(window, "reload_active_workspace"):
                window.reload_active_workspace()
            self.refresh()
            _notify(self, "Backup restored and verified cleanly.")
        except Exception as error:
            QMessageBox.warning(self, "MediStock — Restore Failed", str(error))

    def restore_selected(self):
        path = self._selected_backup_path()
        if not path:
            return QMessageBox.information(self, "MediStock — Backups", "Select a backup row first.")
        self._perform_restore(path)

    def restore_from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select SQLite Backup File", "", "SQLite Backup (*.db)")
        if not path:
            return
        self._perform_restore(path)

    def refresh(self):
        uid = get_active_workspace_uid() or GUEST_UID
        guest_path_display = (
            r"%LOCALAPPDATA%\MediStock\guest\guest.db"
            if is_frozen()
            else "data/guest/guest.db"
        )
        label = f"Guest Mode ({guest_path_display})" if uid == GUEST_UID else f"Account Workspace ({uid[:12]}…)"
        self.workspace_label.setText(f"Active Workspace: {label}")

        backups = BackupService.list_backups(uid=uid)
        self._backup_paths = [b["path"] for b in backups]
        self.backup_table.setRowCount(len(backups))
        for r, entry in enumerate(backups):
            vals = (
                entry["filename"],
                f"{entry['size_bytes'] / 1024.0:.1f}",
                "Verified" if entry["has_checksum"] else "None",
                entry["modified_at"],
            )
            for c, val in enumerate(vals):
                self.backup_table.setItem(r, c, _cell(val))

        try:
            pending = len(outbox_sync_service.get_pending_events(uid)) if uid != GUEST_UID else 0
            conflicts = len(outbox_sync_service.get_conflict_events(uid)) if uid != GUEST_UID else 0
        except Exception:
            pending, conflicts = 0, 0
        self.outbox_summary.setText(
            "Guest Mode (local only)"
            if uid == GUEST_UID
            else f"Outbox: {pending} pending · {conflicts} conflicts"
        )

        try:
            logs = fetch_all(
                """
                SELECT created_at, COALESCE(user_identifier, account_uid) AS actor,
                       operation, entity_type, COALESCE(entity_id, '') AS entity_id,
                       COALESCE(new_values, previous_values, '') AS details
                FROM audit_logs
                ORDER BY audit_id DESC
                LIMIT 60
                """
            )
        except Exception:
            logs = []

        self.audit_table.setRowCount(len(logs))
        for r, row in enumerate(logs):
            vals = (
                row["created_at"] or "—",
                row["actor"] or "—",
                row["operation"],
                row["entity_type"],
                row["entity_id"] or "—",
                (row["details"] or "—")[:80],
            )
            for c, val in enumerate(vals):
                self.audit_table.setItem(r, c, _cell(val))
