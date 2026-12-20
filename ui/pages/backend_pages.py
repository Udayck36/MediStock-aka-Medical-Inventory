"""Data-backed workspace pages for the MediStock desktop application."""

from datetime import date, timedelta

from PyQt5.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, pyqtProperty, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import (
    QApplication, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
    QCheckBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QMenu, QPushButton, QDoubleSpinBox, QProgressBar, QSizePolicy, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem,
    QScrollArea, QVBoxLayout, QWidget,
)

from config.constants import APP_NAME, APP_ORGANIZATION, APP_VERSION
from config.settings import get_default_settings, load_settings, save_settings
from database.repositories.batch_repository import BatchRepository
from database.repositories.customer_repository import CustomerRepository
from services.alert_service import AlertService
from services.credit_service import CreditService
from services.expiry_service import ExpiryService
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.restock_service import RestockService
from services.sales_service import SalesService
from reports.csv_export import export_rows
from reports.pdf_export import export_table
from reports.txt_export import export_text
from barcode.scanner import BarcodeScannerService, generate_ean13
from analytics.inventory_analytics import summarize_inventory
from analytics.sales_analytics import summarize_sales
from analytics.profit_analysis import calculate_profit_summary
from database.sqlite_manager import transaction
from ui.components.animations import AnimatedProgressBar, IOSToggleSwitch, InteractiveCard, SegmentedTabBar
from ui.pages.feature_panels import (
    BackupAuditPanel,
    BarcodeScannerDialog,
    BranchSyncPanel,
    FinancialAnalyticsPanel,
    ForecastPanel,
    MobileIntegrationPanel,
    NotificationsPanel,
    SuppliersPanel,
)
from ui.pages.feedback_panels import CustomerFeedbackPanel, FeedbackDashboardPanel
from ui.pages.movement_panel import ProductMovementPanel
from ui.styles import (
    INVENTORY_PAGE_STYLESHEET,
    apply_application_theme,
    get_inventory_stylesheet,
    get_theme_palette,
)


def _item(value):
    cell = QTableWidgetItem(str(value if value is not None else "—"))
    cell.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
    return cell


def _plural_name(name, count):
    if count == 1 or name.endswith("s"):
        return name
    if name.endswith(("x", "ch", "sh")):
        return f"{name}es"
    if len(name) > 1 and name.endswith("y") and name[-2].lower() not in "aeiou":
        return f"{name[:-1]}ies"
    return f"{name}s"


def _quantity_label(quantity, unit_name, pack_name, units_per_pack):
    packs, remainder = divmod(int(quantity), int(units_per_pack))
    if packs and remainder:
        pack_text = f"{packs} {_plural_name(pack_name, packs)} + {remainder} {_plural_name(unit_name, remainder)}"
    elif packs:
        pack_text = f"{packs} {_plural_name(pack_name, packs)}"
    else:
        pack_text = f"{remainder} {_plural_name(unit_name, remainder)}"
    return f"{pack_text} ({quantity} {_plural_name(unit_name, quantity)})"


def _base_unit_price(price, price_basis, units_per_pack):
    return price / units_per_pack if price_basis == "pack" else price


def _currency_prefix():
    currency = load_settings().get("currency", "INR")
    return {
        "INR": "₹ ",
        "USD": "$ ",
        "EUR": "€ ",
        "GBP": "£ ",
    }.get(currency, f"{currency} ")


def _notify(widget, message, kind="success"):
    window = widget.window() if widget is not None else None
    if window is not None and hasattr(window, "show_toast"):
        window.show_toast(message, kind=kind)


class BasePage(QWidget):
    def __init__(self, title, subtitle):
        super().__init__()
        self.setObjectName("workspacePage")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(22, 20, 22, 20)
        self.layout.setSpacing(14)
        eyebrow = QLabel("MEDISTOCK  /  WORKSPACE")
        eyebrow.setObjectName("pageEyebrow")
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        heading.setMinimumWidth(0)
        heading.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        heading.setWordWrap(True)
        description = QLabel(subtitle)
        description.setObjectName("pageSubtitle")
        description.setMinimumWidth(0)
        description.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        description.setWordWrap(True)
        eyebrow.setMinimumWidth(0)
        eyebrow.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        eyebrow.setWordWrap(True)
        self.layout.addWidget(eyebrow)
        self.layout.addWidget(heading)
        self.layout.addWidget(description)

    def panel(self, title, subtitle=None):
        frame = InteractiveCard(corner_radius=14)
        frame.setObjectName("workspacePanel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        heading = QLabel(title)
        heading.setObjectName("panelTitle")
        layout.addWidget(heading)
        if subtitle:
            description = QLabel(subtitle)
            description.setObjectName("helperText")
            description.setWordWrap(True)
            layout.addWidget(description)
        return frame, layout

    @staticmethod
    def metric_card(title, value, detail, accent="mint"):
        card = InteractiveCard(corner_radius=14)
        card.setObjectName("pageMetricCard")
        card.setProperty("metricAccent", accent)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 13, 16, 12)
        layout.setSpacing(5)
        title_label = QLabel(title.upper())
        title_label.setObjectName("pageMetricTitle")
        value_label = QLabel(str(value))
        value_label.setObjectName("pageMetricValue")
        detail_label = QLabel(detail)
        detail_label.setObjectName("pageMetricDetail")
        detail_label.setWordWrap(True)
        layout.addWidget(title_label)
        layout.addWidget(value_label)
        layout.addWidget(detail_label)
        return card, value_label, detail_label

    def table(self, headers, layout=None):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        table.setFocusPolicy(Qt.NoFocus)
        table.setShowGrid(False)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(38)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        (layout or self.layout).addWidget(table, 1)
        return table

    @staticmethod
    def error(parent, error):
        QMessageBox.warning(parent, "MediStock", str(error))


class InventoryMedicineCard(InteractiveCard):
    selected = pyqtSignal(int)
    edit_requested = pyqtSignal(int)
    deactivate_requested = pyqtSignal(int)

    def __init__(
        self,
        medicine,
        expiring,
        parent=None,
        expired=False,
        expiring_count=0,
        expired_count=0,
        expiry_warning_days=30,
    ):
        super().__init__(parent, clickable=True, corner_radius=14)
        self.medicine = medicine
        self.setObjectName("medicineInventoryCard")
        self.setProperty("active", False)
        self.setMinimumWidth(0)
        self.setMinimumHeight(156)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.clicked.connect(lambda: self.selected.emit(self.medicine["medicine_id"]))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(9)
        information = QHBoxLayout()
        information.setSpacing(14)

        icon = QLabel("✚")
        icon.setObjectName("medicineIcon")
        icon.setAlignment(Qt.AlignCenter)
        icon.setFixedSize(48, 48)
        information.addWidget(icon)

        identity = QVBoxLayout()
        identity.setSpacing(2)
        name = QLabel(medicine["medicine_name"])
        name.setObjectName("medicineName")
        name.setMinimumWidth(0)
        name.setWordWrap(True)
        name.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        description = " · ".join(
            value for value in (medicine.get("manufacturer"), medicine.get("category"))
            if value
        ) or "Medicine inventory"
        detail = QLabel(description)
        detail.setObjectName("medicineDescription")
        detail.setMinimumWidth(0)
        detail.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        detail.setWordWrap(True)
        identifier = QLabel(f"#MED-{medicine['medicine_id']:04d}")
        identifier.setObjectName("inventoryChip")
        identity.addWidget(name)
        identity.addWidget(detail)
        identity.addWidget(identifier, alignment=Qt.AlignLeft)
        information.addLayout(identity, 3)

        stock = QVBoxLayout()
        stock.setSpacing(4)
        stock_heading = QLabel("STOCK VISUALIZER")
        stock_heading.setObjectName("inventoryFieldLabel")
        stock_total = max(medicine["total_stock"], medicine["available_stock"])
        stock_text = QLabel(
            f'{medicine["available_stock"]:,} / {stock_total:,} '
            f'{medicine["unit_name"]} available'
        )
        stock_text.setObjectName("stockValue")
        stock_text.setMinimumWidth(0)
        stock_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        stock_text.setWordWrap(True)
        ratio = (
            int(medicine["available_stock"] / stock_total * 100)
            if stock_total else 0
        )
        progress = AnimatedProgressBar()
        progress.setObjectName("inventoryProgress")
        progress.setRange(0, 100)
        progress.setValue(ratio)
        progress.setTextVisible(False)
        minimum = QLabel(
            f'Minimum stock: {medicine["minimum_stock"]} {medicine["unit_name"]}s'
        )
        minimum.setObjectName("inventoryHint")
        minimum.setMinimumWidth(0)
        minimum.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        minimum.setWordWrap(True)
        stock.addWidget(stock_heading)
        stock.addWidget(stock_text)
        stock.addWidget(progress)
        stock.addWidget(minimum)
        information.addLayout(stock, 4)

        batches = medicine["batches"]
        breakdown = QVBoxLayout()
        breakdown.setSpacing(4)
        breakdown_heading = QLabel("STOCK BREAKDOWN")
        breakdown_heading.setObjectName("inventoryFieldLabel")
        batch_count = QLabel(f'{medicine["total_stock"]:,} units total')
        batch_count.setObjectName("stockValue")
        batch_count.setMinimumWidth(0)
        batch_count.setWordWrap(True)
        batch_count.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        batch_subtitle = QLabel(
            f'{len(batches)} active batch{"es" if len(batches) != 1 else ""}'
        )
        batch_subtitle.setObjectName("inventoryHint")
        breakdown.addWidget(breakdown_heading)
        breakdown.addWidget(batch_count)
        breakdown.addWidget(batch_subtitle)
        breakdown.addStretch()
        information.addLayout(breakdown, 2)

        status_column = QVBoxLayout()
        status_column.setSpacing(6)
        status_heading = QLabel("STATUS")
        status_heading.setObjectName("inventoryFieldLabel")
        critical_limit = AlertService.get_critical_stock_limit(medicine["minimum_stock"])
        if medicine["available_stock"] <= 0:
            status, state = "Out of Stock", "critical"
        elif expired:
            status, state = "Expired Batch", "critical"
        elif critical_limit > 0 and medicine["available_stock"] <= critical_limit:
            status, state = "Critical Stock", "critical"
        elif medicine["available_stock"] <= medicine["minimum_stock"]:
            status, state = "Restock Needed", "warning"
        elif expiring:
            status, state = "Nearing Expiry", "warning"
        else:
            status, state = "Available · In Stock", "healthy"
        self.status_label = QLabel(f"●  {status}")
        self.status_label.setObjectName("inventoryStatus")
        self.status_label.setProperty("status", state)
        status_column.addWidget(status_heading)
        status_column.addWidget(self.status_label, alignment=Qt.AlignLeft)
        status_column.addStretch()
        information.addLayout(status_column, 2)

        layout.addLayout(information)

        footer = QHBoxLayout()
        footer.setSpacing(7)
        urgent_batch = None
        if batches:
            today_iso = date.today().isoformat()
            def _batch_sort_key(b):
                exp = str(b["expiry_date"]).strip()[:10]
                has_qty = int(b["quantity"]) > 0
                if has_qty and exp < today_iso:
                    return (0, exp)
                if has_qty:
                    return (1, exp)
                return (2, exp)
            urgent_batch = min(batches, key=_batch_sort_key)
        footer.addWidget(self._chip(
            f"Batch {urgent_batch['batch_number']}" if urgent_batch else "No batches"
        ))
        if urgent_batch:
            footer.addWidget(self._chip(f"Exp: {str(urgent_batch['expiry_date']).strip()[:10]}"))
        if expired_count > 0:
            footer.addWidget(self._chip(
                f"{expired_count} expired"
            ))
        if expiring_count > 0:
            footer.addWidget(self._chip(
                f"{expiring_count} ≤{expiry_warning_days}d"
            ))
        if medicine.get("barcode"):
            footer.addWidget(self._chip(f"⌁ {medicine['barcode']}"))
        footer.addStretch()

        self.view_button = QPushButton("☷  View Batches")
        self.view_button.setCursor(Qt.PointingHandCursor)
        self.view_button.setObjectName("inventorySecondaryButton")
        self.view_button.clicked.connect(lambda: self.selected.emit(self.medicine["medicine_id"]))
        edit_button = QPushButton("Edit")
        edit_button.setCursor(Qt.PointingHandCursor)
        edit_button.setObjectName("inventorySecondaryButton")
        edit_button.clicked.connect(
            lambda: self.edit_requested.emit(self.medicine["medicine_id"])
        )
        deactivate_button = QPushButton("Deactivate")
        deactivate_button.setCursor(Qt.PointingHandCursor)
        deactivate_button.setObjectName("inventoryDangerButton")
        deactivate_button.clicked.connect(
            lambda: self.deactivate_requested.emit(self.medicine["medicine_id"])
        )
        footer.addWidget(self.view_button)
        footer.addWidget(edit_button)
        footer.addWidget(deactivate_button)
        layout.addLayout(footer)

    @staticmethod
    def _chip(text):
        chip = QLabel(text)
        chip.setObjectName("inventoryChip")
        return chip

    def set_selected(self, selected):
        self.setProperty("active", selected)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class InventoryPage(BasePage):
    def __init__(self):
        super().__init__(
            "Inventory Management",
            "Real-time medical supply, batch tracking, and critical stock signals.",
        )
        self.setObjectName("inventoryPage")
        self.setMinimumWidth(0)
        self.apply_theme_style()
        for index in (0, 1):
            heading = self.layout.itemAt(index).widget()
            heading.setMinimumWidth(0)
            heading.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            heading.setWordWrap(True)
        self.inventory = InventoryService()
        self.medicines = MedicineService()
        self.batches = BatchRepository()
        self.barcode_scanner = BarcodeScannerService()
        self.rows = []
        self.visible_rows = []
        self.selected_id = None
        self.medicine_cards = {}

        self.tab_bar = SegmentedTabBar(["Medicines && Batches", "Suppliers && Auto-PO"])
        self.layout.addWidget(self.tab_bar, alignment=Qt.AlignLeft)
        self.view_stack = QStackedWidget()
        self.view_stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.layout.addWidget(self.view_stack, 1)

        medicines_view = QWidget()
        medicines_layout = QVBoxLayout(medicines_view)
        medicines_layout.setContentsMargins(0, 0, 0, 0)
        medicines_layout.setSpacing(12)

        self.controls_grid = QGridLayout()
        self.controls_grid.setHorizontalSpacing(8)
        self.controls_grid.setVerticalSpacing(8)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(
            "⌕  Search medicines, barcodes, active batches, or manufacturer..."
        )
        self.search.setMinimumWidth(160)
        self.search.textChanged.connect(self.refresh)

        scan_btn = QPushButton("⌁  Scan Barcode")
        scan_btn.setCursor(Qt.PointingHandCursor)
        scan_btn.setObjectName("inventoryOutlineButton")
        scan_btn.setMinimumWidth(120)
        scan_btn.clicked.connect(self.scan_barcode)

        add_medicine = QPushButton("＋  Add Medicine")
        add_medicine.setCursor(Qt.PointingHandCursor)
        add_medicine.setObjectName("inventoryPrimaryButton")
        add_medicine.setMinimumWidth(124)
        add_medicine.clicked.connect(self.add_medicine)

        add_batch = QPushButton("＋  New Batch")
        add_batch.setCursor(Qt.PointingHandCursor)
        add_batch.setObjectName("inventoryOutlineButton")
        add_batch.setMinimumWidth(112)
        add_batch.clicked.connect(self.add_batch)

        self.batch_actions_button = QPushButton("Batch Actions  ▾")
        self.batch_actions_button.setCursor(Qt.PointingHandCursor)
        self.batch_actions_button.setObjectName("inventorySecondaryButton")
        self.batch_actions_button.setMinimumWidth(126)
        batch_menu = QMenu(self)
        batch_menu.addAction("View selected batches").triggered.connect(
            self.view_selected_batches
        )
        batch_menu.addAction("Add / restock batch").triggered.connect(self.add_batch)
        batch_menu.addAction("Edit selected batch").triggered.connect(self.edit_selected_batch)
        batch_menu.addAction("Remove selected batch").triggered.connect(self.remove_selected_batch)
        self.batch_actions_button.setMenu(batch_menu)

        refresh_button = QPushButton("⟳  Refresh")
        refresh_button.setCursor(Qt.PointingHandCursor)
        refresh_button.setObjectName("inventorySecondaryButton")
        refresh_button.setMinimumWidth(94)
        refresh_button.clicked.connect(self.refresh)

        self._control_buttons_box = QWidget()
        self._control_buttons_grid = QGridLayout(self._control_buttons_box)
        self._control_buttons_grid.setContentsMargins(0, 0, 0, 0)
        self._control_buttons_grid.setHorizontalSpacing(8)
        self._control_buttons_grid.setVerticalSpacing(6)
        self._control_buttons = [scan_btn, add_medicine, add_batch, self.batch_actions_button, refresh_button]
        medicines_layout.addLayout(self.controls_grid)

        filters = QHBoxLayout()
        self.category_filter = QComboBox()
        self.category_filter.setFixedWidth(150)
        self.category_filter.addItem("All Categories", None)
        self.category_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.category_filter)
        self.low_stock_filter = IOSToggleSwitch("Low Stock")
        self.low_stock_filter.setMinimumWidth(0)
        self.low_stock_filter.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.low_stock_filter.toggled.connect(self.refresh)
        filters.addWidget(self.low_stock_filter)
        self.expiry_filter = IOSToggleSwitch("Nearing Expiry")
        self.expiry_filter.setMinimumWidth(0)
        self.expiry_filter.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.expiry_filter.toggled.connect(self.refresh)
        filters.addWidget(self.expiry_filter)
        filters.addStretch()
        medicines_layout.addLayout(filters)

        section_label = QLabel("INVENTORY HEALTH & INSIGHTS")
        section_label.setObjectName("inventorySectionLabel")
        section_label.setMinimumWidth(0)
        section_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        medicines_layout.addWidget(section_label)
        self.metrics_layout = QGridLayout()
        self.metrics_layout.setHorizontalSpacing(10)
        self.metrics_layout.setVerticalSpacing(8)
        self._metric_cards = []
        self.metric_values = {}
        self.metric_subtitles = {}
        metric_specs = [
            ("active", "ACTIVE INVENTORY", "mint"),
            ("restock", "CRITICAL RESTOCKS", "amber"),
            ("expiry", "BATCH EXPIRY RISK", "coral"),
            ("asset", "TOTAL ASSET VALUE", "blue"),
        ]
        for column, (key, title, accent) in enumerate(metric_specs):
            card = InteractiveCard(corner_radius=14)
            card.setObjectName("inventoryMetricCard")
            card.setProperty("metricAccent", accent)
            card.setMinimumHeight(92)
            card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(14, 11, 12, 10)
            card_layout.setSpacing(3)
            title_label = QLabel(title)
            title_label.setObjectName("inventoryMetricTitle")
            title_label.setMinimumWidth(0)
            title_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            title_label.setWordWrap(True)
            value_label = QLabel("0")
            value_label.setObjectName("inventoryMetricValue")
            value_label.setMinimumWidth(0)
            value_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            subtitle_label = QLabel("")
            subtitle_label.setObjectName("inventoryMetricSubtitle")
            subtitle_label.setMinimumWidth(0)
            subtitle_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            subtitle_label.setWordWrap(True)
            card_layout.addWidget(title_label)
            card_layout.addWidget(value_label)
            card_layout.addWidget(subtitle_label)
            self._metric_cards.append(card)
            self.metric_values[key] = value_label
            self.metric_subtitles[key] = subtitle_label
        medicines_layout.addLayout(self.metrics_layout)

        inventory_heading_layout = QHBoxLayout()
        inventory_heading_layout.setSpacing(12)
        inventory_heading = QLabel("MEDICINE & BATCH INVENTORY")
        inventory_heading.setObjectName("inventorySectionLabel")
        inventory_heading.setMinimumWidth(0)
        inventory_heading.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        inventory_heading_layout.addWidget(inventory_heading)
        inventory_heading_layout.addStretch(1)
        self.summary = QLabel()
        self.summary.setObjectName("inventorySummary")
        self.summary.setMinimumWidth(0)
        self.summary.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.summary.setWordWrap(True)
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        inventory_heading_layout.addWidget(self.summary, 1)
        medicines_layout.addLayout(inventory_heading_layout)

        self.error_banner = QLabel()
        self.error_banner.setObjectName("inventoryError")
        self.error_banner.setWordWrap(True)
        self.error_banner.hide()
        medicines_layout.addWidget(self.error_banner)

        self.results_scroll = QScrollArea()
        self.results_scroll.setWidgetResizable(True)
        self.results_scroll.setFrameShape(QFrame.NoFrame)
        self.results_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results_content = QWidget()
        self.results_content.setObjectName("inventoryResultsContent")
        self.results_content.setMinimumWidth(0)
        self.results_layout = QVBoxLayout(self.results_content)
        self.results_layout.setContentsMargins(0, 0, 2, 0)
        self.results_layout.setSpacing(10)
        self.empty_state = QLabel("No medicines match these filters.")
        self.empty_state.setObjectName("inventoryEmpty")
        self.empty_state.setAlignment(Qt.AlignCenter)
        self.results_layout.addWidget(self.empty_state)
        self._create_detail_panel()
        self.results_layout.addWidget(self.detail_panel)
        self.results_layout.addStretch()
        self.results_scroll.setWidget(self.results_content)
        medicines_layout.addWidget(self.results_scroll, 1)

        self.suppliers_panel = SuppliersPanel()
        self.suppliers_panel.inventory_updated.connect(self.refresh)
        self.view_stack.addWidget(medicines_view)
        self.view_stack.addWidget(self.suppliers_panel)
        self.tab_bar.tab_changed.connect(self._on_tab_changed)
        self._responsive_mode = None
        self._apply_responsive_layout(self.width() or 980)
        self.refresh()

    @staticmethod
    def _clear_grid(grid, max_cols=4):
        while grid.count():
            grid.takeAt(0)
        for col in range(max_cols):
            grid.setColumnStretch(col, 0)

    def _apply_responsive_layout(self, width):
        w = max(int(width), 0)
        controls_inline = w >= 940
        btn_cols = 5 if w >= 720 else 3
        metric_cols = 4 if w >= 860 else 2
        detail_cols = 4 if w >= 860 else 2
        mode = (controls_inline, btn_cols, metric_cols, detail_cols)
        if mode == self._responsive_mode:
            return
        self._responsive_mode = mode

        self._clear_grid(self._control_buttons_grid, max_cols=5)
        for idx, btn in enumerate(self._control_buttons):
            self._control_buttons_grid.addWidget(btn, idx // btn_cols, idx % btn_cols)

        self._clear_grid(self.controls_grid, max_cols=2)
        if controls_inline:
            self.controls_grid.addWidget(self.search, 0, 0)
            self.controls_grid.addWidget(self._control_buttons_box, 0, 1)
            self.controls_grid.setColumnStretch(0, 1)
            self.controls_grid.setColumnStretch(1, 0)
        else:
            self.controls_grid.addWidget(self.search, 0, 0)
            self.controls_grid.addWidget(self._control_buttons_box, 1, 0, alignment=Qt.AlignLeft)
            self.controls_grid.setColumnStretch(0, 1)

        self._clear_grid(self.metrics_layout, max_cols=4)
        for idx, card in enumerate(self._metric_cards):
            self.metrics_layout.addWidget(card, idx // metric_cols, idx % metric_cols)
        for col in range(metric_cols):
            self.metrics_layout.setColumnStretch(col, 1)

        if hasattr(self, "_detail_cards_grid") and hasattr(self, "_detail_cards"):
            self._clear_grid(self._detail_cards_grid, max_cols=4)
            for idx, card in enumerate(self._detail_cards):
                self._detail_cards_grid.addWidget(card, idx // detail_cols, idx % detail_cols)
            for col in range(detail_cols):
                self._detail_cards_grid.setColumnStretch(col, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_responsive_layout(event.size().width())

    def _on_tab_changed(self, index):
        self.view_stack.setCurrentIndex(index)
        if index == 1:
            self.suppliers_panel.refresh()

    def scan_barcode(self):
        dialog = BarcodeScannerDialog(self.barcode_scanner, parent=self)
        if dialog.exec_() == QDialog.Accepted and dialog.scanned_code:
            if dialog.lookup_result is not None:
                med = dialog.lookup_result["medicine"]
                self.tab_bar.set_current_index(0)
                self.search.setText(dialog.scanned_code)
                self._select_medicine(med["medicine_id"])
                _notify(self, f"Found {med['medicine_name']} ({dialog.scanned_code})")
            else:
                answer = QMessageBox.question(
                    self,
                    "Barcode Not Registered",
                    f"No medicine matches barcode '{dialog.scanned_code}'. Add a new medicine with this barcode?",
                    QMessageBox.Yes | QMessageBox.No,
                )
                if answer == QMessageBox.Yes:
                    self.add_medicine(prefill_barcode=dialog.scanned_code)

    def apply_theme_style(self):
        app = QApplication.instance()
        theme = (app.property("medistock_theme") if app else None) or "dark"
        accent = (app.property("medistock_accent_name") if app else None) or "sage"
        self.setStyleSheet(get_inventory_stylesheet(theme, accent))

    def apply_quick_filter(self, mode):
        self.low_stock_filter.blockSignals(True)
        self.expiry_filter.blockSignals(True)
        self.low_stock_filter.setChecked(mode == "low_stock")
        self.expiry_filter.setChecked(mode == "expiring")
        self.low_stock_filter.blockSignals(False)
        self.expiry_filter.blockSignals(False)
        self.refresh()

    def _create_detail_panel(self):
        self.detail_panel = InteractiveCard(corner_radius=14)
        self.detail_panel.setObjectName("batchDetailPanel")
        self.detail_panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        panel_layout = QVBoxLayout(self.detail_panel)
        panel_layout.setContentsMargins(16, 13, 16, 15)
        panel_layout.setSpacing(10)
        header = QHBoxLayout()
        heading = QLabel("↔  Active Batches & Lot Intelligence")
        heading.setObjectName("batchPanelTitle")
        header.addWidget(heading)
        header.addStretch()
        self.batch_selector = QComboBox()
        self.batch_selector.setMinimumWidth(200)
        self.batch_selector.currentIndexChanged.connect(self._update_batch_details)
        header.addWidget(self.batch_selector)
        panel_layout.addLayout(header)

        self._detail_cards_grid = QGridLayout()
        self._detail_cards_grid.setSpacing(10)
        self._detail_cards = []
        self.detail_values = {}
        for column, (key, title) in enumerate((
            ("batch", "BATCH ID"),
            ("expiry", "EXPIRY"),
            ("economics", "QUANTITY & UNIT ECONOMICS"),
            ("traceability", "TRACEABILITY"),
        )):
            card = InteractiveCard(corner_radius=11)
            card.setObjectName("batchInsightCard")
            card.setMinimumHeight(92)
            card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 10, 12, 10)
            card_layout.setSpacing(5)
            title_label = QLabel(title)
            title_label.setObjectName("inventoryFieldLabel")
            title_label.setMinimumWidth(0)
            title_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            title_label.setWordWrap(True)
            value = QLabel("Select a medicine")
            value.setObjectName("batchInsightValue")
            value.setMinimumWidth(0)
            value.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            value.setWordWrap(True)
            detail = QLabel("")
            detail.setObjectName("batchInsightDetail")
            detail.setMinimumWidth(0)
            detail.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            detail.setWordWrap(True)
            card_layout.addWidget(title_label)
            card_layout.addWidget(value)
            card_layout.addWidget(detail)
            self._detail_cards.append(card)
            self.detail_values[key] = (value, detail)
        panel_layout.addLayout(self._detail_cards_grid)

    def refresh(self, *_):
        try:
            all_inventory = self.inventory.get_all_inventory()
            medicines = {
                medicine["medicine_id"]: medicine
                for medicine in self.medicines.get_all_medicines()
            }
            all_batches = self.batches.get_all_batches()
            batches_by_medicine = {}
            for batch in all_batches:
                batches_by_medicine.setdefault(batch["medicine_id"], []).append(batch)

            active_ids = set(medicines)
            self.rows = []
            for item in all_inventory:
                medicine = medicines[item["medicine_id"]]
                item.update({
                    "category": medicine["category"],
                    "manufacturer": medicine["manufacturer"],
                    "barcode": medicine["barcode"] if "barcode" in medicine.keys() else None,
                    "batches": batches_by_medicine.get(item["medicine_id"], []),
                })
                self.rows.append(item)

            try:
                expiry_days = max(0, int(load_settings().get("expiry_warning_days", 30)))
            except (TypeError, ValueError):
                expiry_days = 30
            expired_batches = self.inventory.get_expired_batches()
            expiring_batches = self.inventory.get_expiring_batches(expiry_days)
            expired_counts = {}
            for batch in expired_batches:
                expired_counts[batch["medicine_id"]] = expired_counts.get(batch["medicine_id"], 0) + 1
            expiring_counts = {}
            for batch in expiring_batches:
                expiring_counts[batch["medicine_id"]] = expiring_counts.get(batch["medicine_id"], 0) + 1
            expired_ids = set(expired_counts)
            expiring_ids = set(expiring_counts)
            expiry_risk_ids = expired_ids | expiring_ids
            low_stock = [
                item for item in self.rows
                if item["available_stock"] <= item["minimum_stock"]
            ]
            active_batches = [
                batch for batch in all_batches
                if batch["medicine_id"] in active_ids
            ]
            asset_value = sum(
                int(batch["quantity"]) * float(batch["purchase_price"])
                for batch in active_batches
            )
            total_units = sum(item["available_stock"] for item in self.rows)
            self.metric_values["active"].setText(str(len(self.rows)))
            self.metric_subtitles["active"].setText(
                f"{total_units:,} sellable units available"
            )
            self.metric_values["restock"].setText(str(len(low_stock)))
            self.metric_subtitles["restock"].setText(
                "All stock levels healthy" if not low_stock
                else "Medicines need replenishment"
            )
            self.metric_values["expiry"].setText(str(len(expired_batches) + len(expiring_batches)))
            self.metric_subtitles["expiry"].setText(
                "No expired or expiring batches"
                if not (expired_batches or expiring_batches)
                else f"{len(expired_batches)} expired · {len(expiring_batches)} expiring ≤{expiry_days}d"
            )
            self.metric_values["asset"].setText(
                f"{_currency_prefix()}{asset_value:,.2f}"
            )
            self.metric_subtitles["asset"].setText(
                "Estimated purchase value of current stock"
            )

            self._refresh_category_filter()
            query = self.search.text().strip().casefold()
            category = self.category_filter.currentData()
            visible_rows = []
            for item in self.rows:
                if category and (item["category"] or "Uncategorized") != category:
                    continue
                if self.low_stock_filter.isChecked() and (
                    item["available_stock"] > item["minimum_stock"]
                ):
                    continue
                if self.expiry_filter.isChecked() and item["medicine_id"] not in expiry_risk_ids:
                    continue
                searchable = " ".join((
                    item["medicine_name"],
                    item["category"] or "",
                    item["manufacturer"] or "",
                    item.get("barcode") or "",
                    " ".join(batch["batch_number"] for batch in item["batches"]),
                )).casefold()
                if query and query not in searchable:
                    continue
                visible_rows.append(item)

            self.visible_rows = visible_rows
            self._render_medicine_cards(
                expiring_ids,
                expired_ids=expired_ids,
                expiring_counts=expiring_counts,
                expired_counts=expired_counts,
                expiry_warning_days=expiry_days,
            )
            self.summary.setText(
                f"{len(visible_rows)} medicines shown · {len(low_stock)} need attention"
            )
            self.error_banner.hide()
        except Exception as error:
            self.error_banner.setText(f"Unable to load inventory: {error}")
            self.error_banner.show()

    def _refresh_category_filter(self):
        selected = self.category_filter.currentData()
        categories = sorted({
            item["category"] or "Uncategorized"
            for item in self.rows
        }, key=str.casefold)
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("All Categories", None)
        for category in categories:
            self.category_filter.addItem(category, category)
        index = self.category_filter.findData(selected)
        self.category_filter.setCurrentIndex(max(index, 0))
        self.category_filter.blockSignals(False)

    def _render_medicine_cards(
        self,
        expiring_ids,
        expired_ids=None,
        expiring_counts=None,
        expired_counts=None,
        expiry_warning_days=30,
    ):
        expired_ids = expired_ids or set()
        expiring_counts = expiring_counts or {}
        expired_counts = expired_counts or {}
        while self.results_layout.count():
            item = self.results_layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget not in (self.detail_panel, self.empty_state):
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        self.medicine_cards.clear()
        self.empty_state.setVisible(not self.visible_rows)
        if not self.visible_rows:
            self.results_layout.addWidget(self.empty_state)
        for medicine in self.visible_rows:
            mid = medicine["medicine_id"]
            card = InventoryMedicineCard(
                medicine,
                mid in expiring_ids,
                expired=(mid in expired_ids),
                expiring_count=expiring_counts.get(mid, 0),
                expired_count=expired_counts.get(mid, 0),
                expiry_warning_days=expiry_warning_days,
            )
            card.selected.connect(self._select_medicine)
            card.edit_requested.connect(
                lambda medicine_id: self.edit_medicine_for(medicine_id)
            )
            card.deactivate_requested.connect(
                lambda medicine_id: self.deactivate_medicine_for(medicine_id)
            )
            self.medicine_cards[medicine["medicine_id"]] = card
            self.results_layout.addWidget(card)

        self.results_layout.addWidget(self.detail_panel)
        self.results_layout.addStretch()
        visible_ids = {item["medicine_id"] for item in self.visible_rows}
        if self.selected_id not in visible_ids:
            self.selected_id = (
                self.visible_rows[0]["medicine_id"] if self.visible_rows else None
            )
        for medicine_id, card in self.medicine_cards.items():
            card.set_selected(medicine_id == self.selected_id)
        self.results_layout.activate()
        self.results_content.updateGeometry()
        self.refresh_batches()

    def _select_medicine(self, medicine_id):
        self.selected_id = medicine_id
        for item_id, card in self.medicine_cards.items():
            card.set_selected(item_id == medicine_id)
        self.refresh_batches()

    def view_selected_batches(self):
        self.refresh_batches()
        if hasattr(self, "results_scroll") and hasattr(self, "detail_panel"):
            self.results_scroll.ensureWidgetVisible(self.detail_panel)

    def refresh_batches(self, *_):
        selected = next(
            (item for item in self.visible_rows if item["medicine_id"] == self.selected_id),
            None,
        )
        batches = selected["batches"] if selected else []
        previous = self.batch_selector.currentData()
        previous_id = previous.get("batch_id") if isinstance(previous, dict) else None
        self.batch_selector.blockSignals(True)
        self.batch_selector.clear()
        restore_idx = 0
        for index, batch in enumerate(batches):
            if previous_id is not None and batch["batch_id"] == previous_id:
                restore_idx = index
            self.batch_selector.addItem(
                f'{batch["batch_number"]}  ·  Exp {str(batch["expiry_date"]).strip()[:10]}  ·  Qty {batch["quantity"]}',
                dict(batch),
            )
        if batches:
            self.batch_selector.setCurrentIndex(restore_idx)
        self.batch_selector.blockSignals(False)
        self._update_batch_details()

    def _update_batch_details(self, *_):
        batch = self.batch_selector.currentData()
        if not batch:
            values = {
                "batch": ("No active batches", "Add a batch to track inventory."),
                "expiry": ("—", "No expiry date available."),
                "economics": ("—", "No quantity or price data."),
                "traceability": ("—", "No receipt details recorded."),
            }
        else:
            try:
                expiry_days = max(0, int(load_settings().get("expiry_warning_days", 30)))
            except (TypeError, ValueError):
                expiry_days = 30
            try:
                expiry_date = date.fromisoformat(str(batch["expiry_date"]).strip()[:10])
            except ValueError:
                expiry_date = None
                expiry_detail = f"Invalid expiry date: {batch['expiry_date']}"
            if expiry_date:
                days_remaining = (expiry_date - date.today()).days
                if days_remaining < 0:
                    days_ago = abs(days_remaining)
                    expiry_detail = f"Expired {days_ago} day{'s' if days_ago != 1 else ''} ago"
                elif days_remaining == 0:
                    expiry_detail = "Expires today (0 days remaining)"
                elif days_remaining <= expiry_days:
                    expiry_detail = f"Expiring soon · {days_remaining} day{'s' if days_remaining != 1 else ''} remaining"
                else:
                    expiry_detail = f"Safe · {days_remaining} days remaining"
            medicine = next(
                (item for item in self.rows if item["medicine_id"] == batch["medicine_id"]),
                None,
            )
            if medicine is None:
                return
            purchase = float(batch["purchase_price"])
            selling = float(batch["selling_price"])
            margin = (
                f"{(selling - purchase) / purchase * 100:.1f}% margin"
                if purchase else "Margin unavailable"
            )
            values = {
                "batch": (
                    batch["batch_number"],
                    f"{medicine['medicine_name']} · {batch['quantity']:,} "
                    f"{medicine['unit_name']} on hand",
                ),
                "expiry": (
                    expiry_date.strftime("%d %b %Y") if expiry_date else str(batch["expiry_date"]),
                    expiry_detail,
                ),
                "economics": (
                    _quantity_label(
                        batch["quantity"], medicine["unit_name"],
                        medicine["pack_name"], medicine["units_per_pack"],
                    ),
                    f'Cost {_currency_prefix()}{purchase:.2f} / {medicine["unit_name"]} · '
                    f'Retail {_currency_prefix()}{selling:.2f} / {medicine["unit_name"]} · '
                    f"{margin}",
                ),
                "traceability": (
                    f'Received {batch["received_date"] or "date not recorded"}',
                    f'Manufactured {batch["manufacturing_date"] or "date not recorded"}',
                ),
            }
        for key, (value, detail) in self.detail_values.items():
            value.setText(values[key][0])
            detail.setText(values[key][1])

    def add_medicine(self, prefill_barcode=None):
        dialog = QDialog(self)
        dialog.setWindowTitle("Add medicine")
        dialog.resize(520, 700)
        dialog_layout = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form_content = QWidget()
        form = QFormLayout(form_content)
        scroll.setWidget(form_content)
        dialog_layout.addWidget(scroll)
        name, category, manufacturer, description = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        barcode_row = QWidget()
        barcode_layout = QHBoxLayout(barcode_row)
        barcode_layout.setContentsMargins(0, 0, 0, 0)
        barcode_layout.setSpacing(6)
        barcode = QLineEdit(prefill_barcode or "")
        barcode.setPlaceholderText("Optional EAN-13 / SKU barcode")
        scan_bc = QPushButton("⌁ Scan")
        scan_bc.setCursor(Qt.PointingHandCursor)
        def _scan_for_new_med():
            dlg = BarcodeScannerDialog(self.barcode_scanner, parent=dialog)
            if dlg.exec_() == QDialog.Accepted and dlg.scanned_code:
                barcode.setText(dlg.scanned_code)
        scan_bc.clicked.connect(_scan_for_new_med)
        auto_bc = QPushButton("Auto")
        auto_bc.setCursor(Qt.PointingHandCursor)
        auto_bc.clicked.connect(
            lambda: barcode.setText(generate_ean13(len(self.rows) + 1))
        )
        barcode_layout.addWidget(barcode, 1)
        barcode_layout.addWidget(scan_bc)
        barcode_layout.addWidget(auto_bc)
        unit_name = QLineEdit("tablet")
        pack_name = QLineEdit("sheet")
        units_per_pack = QSpinBox(); units_per_pack.setRange(1, 1_000_000); units_per_pack.setValue(15)
        minimum = QSpinBox(); minimum.setMaximum(1_000_000)
        minimum.setSuffix(" tablets / units")
        form.addRow("Name", name); form.addRow("Category", category)
        form.addRow("Manufacturer", manufacturer); form.addRow("Barcode", barcode_row)
        form.addRow("Description", description)
        form.addRow("Smallest inventory unit (singular)", unit_name)
        form.addRow("Pack name (singular)", pack_name)
        form.addRow("Units in each pack", units_per_pack)
        form.addRow("Minimum stock", minimum)

        add_initial_batch = IOSToggleSwitch("Add opening batch, price, and quantity now")
        add_initial_batch.setChecked(True)
        form.addRow(add_initial_batch)
        batch_number = QLineEdit("OPENING")
        expiry = QDateEdit(date.today() + timedelta(days=365)); expiry.setCalendarPopup(True)
        package_quantity = QSpinBox(); package_quantity.setRange(0, 1_000_000)
        loose_quantity = QSpinBox(); loose_quantity.setRange(0, 1_000_000)
        initial_price_basis = QComboBox()
        initial_price_basis.addItem("Price per tablet / unit", "unit")
        initial_price_basis.addItem("Price per sheet / pack", "pack")
        purchase = QDoubleSpinBox(); purchase.setRange(0, 1_000_000); purchase.setDecimals(2)
        selling = QDoubleSpinBox(); selling.setRange(0, 1_000_000); selling.setDecimals(2)
        purchase.setPrefix(_currency_prefix())
        selling.setPrefix(_currency_prefix())
        price_help = QLabel("Prices are entered per selected unit or pack and saved as a per-tablet/unit price.")
        price_help.setWordWrap(True)
        price_help.setObjectName("helperText")
        form.addRow(price_help)
        form.addRow("Batch number", batch_number)
        form.addRow("Expiry date", expiry)
        form.addRow("Opening quantity (packs)", package_quantity)
        form.addRow("Loose tablets / units", loose_quantity)
        form.addRow("Price entered as", initial_price_basis)
        form.addRow("Purchase price", purchase)
        form.addRow("Selling price", selling)
        conversion = QLabel()
        conversion.setObjectName("helperText")
        form.addRow("Stock conversion", conversion)

        def update_initial_batch_fields():
            enabled = add_initial_batch.isChecked()
            for widget in (batch_number, expiry, package_quantity, loose_quantity,
                           initial_price_basis, purchase, selling):
                widget.setEnabled(enabled)
            unit = unit_name.text().strip() or "unit"
            pack = pack_name.text().strip() or "pack"
            minimum.setSuffix(f" {unit}s")
            initial_price_basis.setItemText(0, f"Price per {unit}")
            initial_price_basis.setItemText(1, f"Price per {pack}")
            loose_quantity.setSuffix(f" {unit}s")
            package_quantity.setSuffix(f" {pack}s")
            units = units_per_pack.value()
            price_help.setText(
                f"Prices are entered per {unit} or per {pack}; pack prices are divided by {units} "
                f"and saved as a per-{unit} price."
            )
            conversion.setText(
                f"1 {pack} = {units} {_plural_name(unit, units)} • "
                f"{package_quantity.value()} {_plural_name(pack, package_quantity.value())} + "
                f"{loose_quantity.value()} {_plural_name(unit, loose_quantity.value())} "
                f"= {package_quantity.value() * units + loose_quantity.value()} "
                f"{_plural_name(unit, package_quantity.value() * units + loose_quantity.value())}"
            )

        add_initial_batch.toggled.connect(update_initial_batch_fields)
        unit_name.textChanged.connect(update_initial_batch_fields)
        pack_name.textChanged.connect(update_initial_batch_fields)
        units_per_pack.valueChanged.connect(update_initial_batch_fields)
        package_quantity.valueChanged.connect(update_initial_batch_fields)
        loose_quantity.valueChanged.connect(update_initial_batch_fields)
        update_initial_batch_fields()

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)
        if dialog.exec_() == QDialog.Accepted:
            try:
                pack_size = units_per_pack.value()
                if add_initial_batch.isChecked():
                    if selling.value() < purchase.value():
                        raise ValueError("Selling price cannot be less than purchase price.")
                    if expiry.date().toPyDate() < date.today():
                        raise ValueError("Batch expiry date cannot be in the past.")
                    batch_quantity = package_quantity.value() * pack_size + loose_quantity.value()
                    purchase_unit_price = _base_unit_price(
                        purchase.value(), initial_price_basis.currentData(), pack_size
                    )
                    selling_unit_price = _base_unit_price(
                        selling.value(), initial_price_basis.currentData(), pack_size
                    )
                    with transaction():
                        medicine_id = self.medicines.add_medicine(
                            name.text(), category.text() or None,
                            manufacturer.text() or None, description.text() or None,
                            minimum_stock=minimum.value(),
                            unit_name=unit_name.text().strip(),
                            pack_name=pack_name.text().strip(),
                            units_per_pack=pack_size,
                            barcode=barcode.text().strip() or None,
                        )
                        self.batches.add_batch(
                            medicine_id,
                            batch_number.text(),
                            expiry.date().toString("yyyy-MM-dd"),
                            purchase_unit_price,
                            selling_unit_price,
                            batch_quantity,
                            received_date=date.today().isoformat(),
                        )
                else:
                    self.medicines.add_medicine(
                        name.text(), category.text() or None,
                        manufacturer.text() or None, description.text() or None,
                        minimum_stock=minimum.value(),
                        unit_name=unit_name.text().strip(),
                        pack_name=pack_name.text().strip(),
                        units_per_pack=pack_size,
                        barcode=barcode.text().strip() or None,
                    )
                self.refresh()
                _notify(
                    self,
                    "Medicine and opening batch saved." if add_initial_batch.isChecked()
                    else "Medicine saved.",
                )
            except Exception as error:
                self.error(self, error)

    def selected_medicine_id(self):
        return self.selected_id

    def edit_medicine_for(self, medicine_id):
        self.selected_id = medicine_id
        self.edit_medicine()

    def edit_medicine(self):
        medicine_id = self.selected_medicine_id()
        if medicine_id is None:
            return self.error(self, "Select a medicine first.")
        medicine = self.medicines.get_medicine_by_id(medicine_id)
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit medicine")
        form = QFormLayout(dialog)
        name = QLineEdit(medicine["medicine_name"])
        category = QLineEdit(medicine["category"] or "")
        manufacturer = QLineEdit(medicine["manufacturer"] or "")
        barcode_row = QWidget()
        barcode_layout = QHBoxLayout(barcode_row)
        barcode_layout.setContentsMargins(0, 0, 0, 0)
        barcode_layout.setSpacing(6)
        barcode = QLineEdit((medicine["barcode"] if "barcode" in medicine.keys() else "") or "")
        scan_bc = QPushButton("⌁ Scan")
        scan_bc.setCursor(Qt.PointingHandCursor)
        def _scan_for_edit_med():
            dlg = BarcodeScannerDialog(self.barcode_scanner, parent=dialog)
            if dlg.exec_() == QDialog.Accepted and dlg.scanned_code:
                barcode.setText(dlg.scanned_code)
        scan_bc.clicked.connect(_scan_for_edit_med)
        barcode_layout.addWidget(barcode, 1)
        barcode_layout.addWidget(scan_bc)
        description = QLineEdit(medicine["description"] or "")
        unit_name = QLineEdit(medicine["unit_name"])
        pack_name = QLineEdit(medicine["pack_name"])
        units_per_pack = QSpinBox(); units_per_pack.setRange(1, 1_000_000)
        units_per_pack.setValue(medicine["units_per_pack"])
        minimum = QSpinBox(); minimum.setMaximum(1_000_000); minimum.setValue(medicine["minimum_stock"])
        form.addRow("Name", name); form.addRow("Category", category)
        form.addRow("Manufacturer", manufacturer); form.addRow("Barcode", barcode_row)
        form.addRow("Description", description)
        form.addRow("Smallest inventory unit (singular)", unit_name)
        form.addRow("Pack name (singular)", pack_name)
        form.addRow("Units in each pack", units_per_pack)
        form.addRow("Minimum stock", minimum)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec_() == QDialog.Accepted:
            try:
                self.medicines.update_medicine(
                    medicine_id,
                    medicine_name=name.text(),
                    category=category.text() or None,
                    manufacturer=manufacturer.text() or None,
                    barcode=barcode.text().strip() or None,
                    description=description.text() or None,
                    unit_name=unit_name.text().strip(),
                    pack_name=pack_name.text().strip(),
                    units_per_pack=units_per_pack.value(),
                    minimum_stock=minimum.value(),
                )
                self.refresh()
                _notify(self, "Medicine updated.")
            except Exception as error:
                self.error(self, error)

    def deactivate_medicine(self):
        medicine_id = self.selected_medicine_id()
        if medicine_id is None:
            return self.error(self, "Select a medicine first.")
        medicine = self.medicines.get_medicine_by_id(medicine_id)
        answer = QMessageBox.question(
            self, "MediStock",
            f'Deactivate "{medicine["medicine_name"]}"? Historical sales and batches will be preserved.',
            QMessageBox.Yes | QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            try:
                self.medicines.deactivate_medicine(medicine_id)
                self.refresh()
                _notify(self, "Medicine deactivated.", kind="info")
            except Exception as error:
                self.error(self, error)

    def deactivate_medicine_for(self, medicine_id):
        self.selected_id = medicine_id
        self.deactivate_medicine()

    def add_batch(self):
        medicines = self.medicines.get_all_medicines()
        if not medicines:
            return self.error(self, "Add a medicine before creating a batch.")
        dialog = QDialog(self)
        dialog.setWindowTitle("Add batch / restock")
        dialog.resize(520, 650)
        dialog_layout = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form_content = QWidget()
        form = QFormLayout(form_content)
        scroll.setWidget(form_content)
        dialog_layout.addWidget(scroll)
        medicine = QComboBox()
        for item in medicines:
            medicine.addItem(
                f'{item["medicine_name"]} — 1 {item["pack_name"]} = '
                f'{item["units_per_pack"]} {_plural_name(item["unit_name"], item["units_per_pack"])}',
                dict(item),
            )
        selected_id = self.selected_medicine_id()
        if selected_id is not None:
            for index in range(medicine.count()):
                item_data = medicine.itemData(index)
                if item_data and item_data.get("medicine_id") == selected_id:
                    medicine.setCurrentIndex(index)
                    break
        batch_number = QLineEdit()
        manufacturing = QDateEdit(date.today())
        manufacturing.setCalendarPopup(True)
        expiry = QDateEdit(date.today() + timedelta(days=365))
        expiry.setCalendarPopup(True)
        received = QDateEdit(date.today())
        received.setCalendarPopup(True)
        purchase = QDoubleSpinBox(); purchase.setRange(0, 1_000_000); purchase.setDecimals(2)
        selling = QDoubleSpinBox(); selling.setRange(0, 1_000_000); selling.setDecimals(2)
        purchase.setPrefix(_currency_prefix())
        selling.setPrefix(_currency_prefix())
        package_quantity = QSpinBox(); package_quantity.setRange(0, 1_000_000)
        loose_quantity = QSpinBox(); loose_quantity.setRange(0, 1_000_000)
        price_basis = QComboBox()
        price_basis.addItem("Price per unit", "unit")
        price_basis.addItem("Price per pack", "pack")
        conversion = QLabel()
        conversion.setObjectName("helperText")
        price_help = QLabel()
        price_help.setWordWrap(True)
        price_help.setObjectName("helperText")
        price_basis_label = QLabel("Price entered as")
        form.addRow("Medicine", medicine)
        form.addRow("Batch number", batch_number)
        form.addRow("Manufacturing date", manufacturing)
        form.addRow("Expiry date", expiry)
        form.addRow("Received date", received)
        form.addRow("Quantity (packs)", package_quantity)
        form.addRow("Loose units", loose_quantity)
        form.addRow(price_basis_label, price_basis)
        form.addRow("Purchase price", purchase)
        form.addRow("Selling price", selling)
        form.addRow(price_help)
        form.addRow("Stock conversion", conversion)

        def update_batch_conversion():
            selected = medicine.currentData()
            if not selected:
                return
            pack_name = selected["pack_name"]
            unit_name = selected["unit_name"]
            units = selected["units_per_pack"]
            package_quantity.setSuffix(f" {_plural_name(pack_name, 2)}")
            loose_quantity.setSuffix(f" {_plural_name(unit_name, 2)}")
            price_basis.setItemText(0, f"Price per {unit_name}")
            price_basis.setItemText(1, f"Price per {pack_name}")
            price_help.setText(
                f"Enter purchase and selling prices per {unit_name} or per {pack_name}. "
                f"Pack prices are divided by {units} before storing."
            )
            conversion.setText(
                f"1 {pack_name} = {units} {_plural_name(unit_name, units)} • "
                f"{package_quantity.value()} {_plural_name(pack_name, package_quantity.value())} + "
                f"{loose_quantity.value()} {_plural_name(unit_name, loose_quantity.value())} "
                f"= {package_quantity.value() * units + loose_quantity.value()} "
                f"{_plural_name(unit_name, package_quantity.value() * units + loose_quantity.value())}"
            )

        medicine.currentIndexChanged.connect(update_batch_conversion)
        package_quantity.valueChanged.connect(update_batch_conversion)
        loose_quantity.valueChanged.connect(update_batch_conversion)
        update_batch_conversion()
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)
        if dialog.exec_() == QDialog.Accepted:
            try:
                if selling.value() < purchase.value():
                    raise ValueError("Selling price cannot be less than purchase price.")
                selected = medicine.currentData()
                if expiry.date().toPyDate() < date.today():
                    raise ValueError("Batch expiry date cannot be in the past.")
                units_per_pack = selected["units_per_pack"]
                quantity = package_quantity.value() * units_per_pack + loose_quantity.value()
                purchase_price = _base_unit_price(
                    purchase.value(), price_basis.currentData(), units_per_pack
                )
                selling_price = _base_unit_price(
                    selling.value(), price_basis.currentData(), units_per_pack
                )
                self.batches.add_batch(
                    selected["medicine_id"],
                    batch_number.text(),
                    expiry.date().toString("yyyy-MM-dd"),
                    purchase_price,
                    selling_price,
                    quantity,
                    manufacturing.date().toString("yyyy-MM-dd"),
                    received.date().toString("yyyy-MM-dd"),
                )
                self.refresh()
                _notify(self, "Batch added and stock restocked.")
            except Exception as error:
                self.error(self, error)

    def edit_selected_batch(self):
        batch = self.batch_selector.currentData()
        if not batch:
            return self.error(self, "Select a medicine batch first.")
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Edit batch — {batch['batch_number']}")
        form = QFormLayout(dialog)
        batch_number = QLineEdit(str(batch["batch_number"]))
        try:
            exp_date = date.fromisoformat(str(batch["expiry_date"]).strip()[:10])
        except ValueError:
            exp_date = date.today()
        expiry = QDateEdit(exp_date)
        expiry.setCalendarPopup(True)
        quantity = QSpinBox()
        quantity.setRange(0, 1_000_000)
        quantity.setValue(int(batch["quantity"]))
        purchase = QDoubleSpinBox()
        purchase.setRange(0, 1_000_000)
        purchase.setDecimals(2)
        purchase.setPrefix(_currency_prefix())
        purchase.setValue(float(batch["purchase_price"]))
        selling = QDoubleSpinBox()
        selling.setRange(0, 1_000_000)
        selling.setDecimals(2)
        selling.setPrefix(_currency_prefix())
        selling.setValue(float(batch["selling_price"]))
        form.addRow("Batch number", batch_number)
        form.addRow("Expiry date", expiry)
        form.addRow("Quantity (units)", quantity)
        form.addRow("Purchase price / unit", purchase)
        form.addRow("Selling price / unit", selling)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec_() == QDialog.Accepted:
            try:
                if selling.value() < purchase.value():
                    raise ValueError("Selling price cannot be less than purchase price.")
                self.batches.update_batch(
                    batch["batch_id"],
                    batch_number=batch_number.text(),
                    expiry_date=expiry.date().toString("yyyy-MM-dd"),
                    quantity=quantity.value(),
                    purchase_price=purchase.value(),
                    selling_price=selling.value(),
                )
                self.refresh()
                _notify(self, "Batch updated.")
            except Exception as error:
                self.error(self, error)

    def remove_selected_batch(self):
        batch = self.batch_selector.currentData()
        if not batch:
            return self.error(self, "Select a medicine batch first.")
        answer = QMessageBox.question(
            self,
            "Remove Batch",
            f'Remove batch "{batch["batch_number"]}"? Historical sales records will be preserved.',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.batches.remove_batch(batch["batch_id"])
            self.refresh()
            _notify(self, f'Batch "{batch["batch_number"]}" removed.', kind="info")
        except Exception as error:
            self.error(self, error)


class SalesPage(BasePage):
    inventory_requested = pyqtSignal()
    sale_completed = pyqtSignal()

    def __init__(self):
        super().__init__("Sales", "Add quantities by tablet or pack. Stock is deducted atomically.")
        self.sales = SalesService(); self.batches = BatchRepository(); self.customers = CustomerRepository()
        self.barcode_scanner = BarcodeScannerService()
        self.cart = []
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 2, 0)
        body_layout.setSpacing(12)

        entry_panel, entry_layout = self.panel(
            "Build an order", "Scan a barcode or choose an available batch and enter the quantity to add."
        )
        entry_panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        barcode_bar = QHBoxLayout()
        barcode_bar.setSpacing(8)
        self.barcode_input = QLineEdit()
        self.barcode_input.setPlaceholderText("⌁  Scan or enter medicine barcode to quick-add…")
        self.barcode_input.returnPressed.connect(self.scan_barcode_to_cart)
        scan_btn = QPushButton("⌁  Scan / Add")
        scan_btn.setCursor(Qt.PointingHandCursor)
        scan_btn.setObjectName("secondaryAction")
        scan_btn.clicked.connect(self.scan_barcode_to_cart)
        refresh_sources_btn = QPushButton("⟳  Refresh")
        refresh_sources_btn.setCursor(Qt.PointingHandCursor)
        refresh_sources_btn.setObjectName("secondaryAction")
        refresh_sources_btn.clicked.connect(self.refresh_sources)
        barcode_bar.addWidget(self.barcode_input, 1)
        barcode_bar.addWidget(scan_btn)
        barcode_bar.addWidget(refresh_sources_btn)
        entry_layout.addLayout(barcode_bar)
        controls = QGridLayout()
        controls.setHorizontalSpacing(10)
        controls.setVerticalSpacing(8)
        self.batch = QComboBox(); self.quantity = QSpinBox(); self.quantity.setRange(1, 1_000_000)
        self.batch.setMinimumWidth(0)
        self.batch.setMinimumContentsLength(14)
        self.batch.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.batch.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.quantity_label = QLabel("Quantity")
        self.quantity_label.setObjectName("helperText")
        self.quantity_basis = QComboBox()
        self.batch.currentIndexChanged.connect(self.update_quantity_label)
        self.quantity_basis.currentIndexChanged.connect(self.update_quantity_label)
        self.add_to_cart_button = QPushButton("Add to cart")
        self.add_to_cart_button.setObjectName("primaryAction")
        self.add_to_cart_button.clicked.connect(self.add_item)
        self.add_stock_button = QPushButton("Add stock in Inventory")
        self.add_stock_button.setObjectName("secondaryAction")
        self.add_stock_button.clicked.connect(self.inventory_requested.emit)
        batch_label = QLabel("Medicine / batch")
        batch_label.setObjectName("helperText")
        controls.addWidget(batch_label, 0, 0)
        controls.addWidget(self.quantity_label, 0, 1, 1, 2)
        controls.addWidget(self.batch, 1, 0)
        controls.addWidget(self.quantity, 1, 1)
        controls.addWidget(self.quantity_basis, 1, 2)
        controls.addWidget(self.add_to_cart_button, 1, 3)
        controls.setColumnStretch(0, 1)
        entry_layout.addLayout(controls)
        self.stock_notice = QLabel()
        self.stock_notice.setWordWrap(True)
        self.stock_notice.setObjectName("helperText")
        entry_layout.addWidget(self.stock_notice)
        entry_layout.addWidget(self.add_stock_button, alignment=Qt.AlignLeft)
        body_layout.addWidget(entry_panel)

        cart_panel, cart_layout = self.panel(
            "Current order", "Review or adjust line items before checkout."
        )
        cart_panel.setMinimumHeight(180)
        self.grid = self.table(
            ["Medicine", "Batch", "Quantity", "Unit price", "Line total"],
            cart_layout,
        )
        self.grid.doubleClicked.connect(lambda *_: self.edit_quantity())
        cart_actions = QHBoxLayout()
        dec_qty = QPushButton("− 1")
        dec_qty.setObjectName("secondaryAction")
        dec_qty.setCursor(Qt.PointingHandCursor)
        dec_qty.clicked.connect(lambda: self._nudge_quantity(-1))
        inc_qty = QPushButton("+ 1")
        inc_qty.setObjectName("secondaryAction")
        inc_qty.setCursor(Qt.PointingHandCursor)
        inc_qty.clicked.connect(lambda: self._nudge_quantity(1))
        edit_quantity = QPushButton("Edit quantity")
        edit_quantity.setObjectName("secondaryAction")
        edit_quantity.setCursor(Qt.PointingHandCursor)
        edit_quantity.clicked.connect(self.edit_quantity)
        remove = QPushButton("Remove item")
        remove.setObjectName("secondaryAction")
        remove.setCursor(Qt.PointingHandCursor)
        remove.clicked.connect(self.remove_item)
        cart_actions.addStretch()
        cart_actions.addWidget(dec_qty)
        cart_actions.addWidget(inc_qty)
        cart_actions.addWidget(edit_quantity)
        cart_actions.addWidget(remove)
        cart_layout.addLayout(cart_actions)
        body_layout.addWidget(cart_panel, 1)

        checkout_panel, checkout_layout = self.panel(
            "Payment & checkout", "Select the payment method and customer for this sale."
        )
        checkout_panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        checkout = QGridLayout()
        checkout.setHorizontalSpacing(8)
        checkout.setVerticalSpacing(8)
        self.payment = QComboBox(); self.payment.addItems(["cash", "credit"])
        self.payment.currentTextChanged.connect(self.update_payment_controls)
        self.customer = QComboBox(); self.due = QDateEdit(date.today()); self.due.setCalendarPopup(True)
        self.customer.setMinimumWidth(0)
        self.customer.setMinimumContentsLength(12)
        self.customer.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.customer.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.payment.setMinimumContentsLength(6)
        self.payment.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.due.setFixedWidth(124)
        finish = QPushButton("Complete sale")
        finish.setObjectName("primaryAction")
        finish.clicked.connect(self.complete_sale)
        checkout.addWidget(QLabel("Payment"), 0, 0)
        checkout.addWidget(self.payment, 0, 1)
        checkout.addWidget(QLabel("Customer"), 0, 2)
        checkout.addWidget(self.customer, 0, 3)
        checkout.addWidget(QLabel("Due"), 0, 4)
        checkout.addWidget(self.due, 0, 5)
        checkout.setColumnStretch(3, 1)
        checkout_layout.addLayout(checkout)
        self.total_label = QLabel(f"Sale total: {_currency_prefix()}0.00")
        self.total_label.setObjectName("salesTotal")
        checkout_footer = QHBoxLayout()
        checkout_footer.addWidget(self.total_label, 1)
        checkout_footer.addWidget(finish)
        checkout_layout.addLayout(checkout_footer)
        body_layout.addWidget(checkout_panel)

        scroll.setWidget(body)
        self.layout.addWidget(scroll, 1)
        self.refresh_sources()
        self.update_payment_controls("cash")

    def refresh(self):
        self.refresh_sources()

    def refresh_sources(self):
        currency = _currency_prefix().strip()
        prev_batch = self.batch.currentData()
        prev_batch_id = prev_batch.get("batch_id") if isinstance(prev_batch, dict) else None
        prev_customer_id = self.customer.currentData()

        self.batch.blockSignals(True)
        self.batch.clear()
        today_iso = date.today().isoformat()
        available_batches = [
            batch for batch in self.batches.get_all_batches()
            if batch["quantity"] > 0 and str(batch["expiry_date"]).strip()[:10] >= today_iso
        ]
        by_id = {batch["batch_id"]: dict(batch) for batch in available_batches}
        reconciled_cart = []
        for entry in self.cart:
            fresh = by_id.get(entry["batch_id"])
            if fresh is not None:
                clamped_qty = min(entry["quantity"], fresh["quantity"])
                if clamped_qty > 0:
                    reconciled_cart.append({
                        "batch_id": entry["batch_id"],
                        "quantity": clamped_qty,
                        "batch": fresh,
                    })
        self.cart = reconciled_cart

        restore_batch_idx = 0
        for idx, batch in enumerate(available_batches):
            if prev_batch_id is not None and batch["batch_id"] == prev_batch_id:
                restore_batch_idx = idx
            stock_label = _quantity_label(
                batch["quantity"], batch["unit_name"], batch["pack_name"],
                batch["units_per_pack"],
            )
            self.batch.addItem(
                f'{batch["medicine_name"]} • {batch["batch_number"]} • {stock_label} • '
                f'{currency}{float(batch["selling_price"]):.2f}/{batch["unit_name"]}',
                dict(batch),
            )
        if not available_batches:
            self.batch.addItem("No sellable stock available", None)
            self.stock_notice.setText(
                "There are no unexpired batches with stock to sell. Add a medicine and its "
                "batch quantity and prices in Inventory, then return here."
            )
            self.add_stock_button.setVisible(True)
        else:
            self.batch.setCurrentIndex(restore_batch_idx)
            self.stock_notice.clear()
            self.add_stock_button.setVisible(False)
        self.batch.blockSignals(False)
        self.update_quantity_label()
        self.add_to_cart_button.setEnabled(bool(available_batches))
        self.customer.blockSignals(True)
        self.customer.clear(); self.customer.addItem("No customer", None)
        restore_customer_idx = 0
        for idx, customer in enumerate(self.customers.get_all_customers(), start=1):
            if prev_customer_id is not None and customer["customer_id"] == prev_customer_id:
                restore_customer_idx = idx
            self.customer.addItem(customer["customer_name"], customer["customer_id"])
        self.customer.setCurrentIndex(restore_customer_idx)
        self.customer.blockSignals(False)
        self.refresh_cart()

    def update_quantity_label(self):
        batch = self.batch.currentData()
        if batch:
            current_basis = self.quantity_basis.currentData()
            self.quantity_basis.blockSignals(True)
            self.quantity_basis.clear()
            self.quantity_basis.addItem(batch["unit_name"], "unit")
            self.quantity_basis.addItem(batch["pack_name"], "pack")
            basis_index = self.quantity_basis.findData(current_basis)
            self.quantity_basis.setCurrentIndex(max(0, basis_index))
            self.quantity_basis.blockSignals(False)
            pack_mode = self.quantity_basis.currentData() == "pack"
            maximum = batch["quantity"] // batch["units_per_pack"] if pack_mode else batch["quantity"]
            self.quantity.setMaximum(max(1, maximum))
            self.quantity_label.setText("Enter quantity as")
        else:
            self.quantity_label.setText("Quantity")
            self.quantity_basis.clear()

    def scan_barcode_to_cart(self):
        code = self.barcode_input.text().strip()
        if not code:
            dialog = BarcodeScannerDialog(self.barcode_scanner, parent=self)
            if dialog.exec_() != QDialog.Accepted or not dialog.scanned_code:
                return
            code = dialog.scanned_code
            self.barcode_input.setText(code)
        try:
            res = self.barcode_scanner.lookup_medicine(code)
        except Exception as error:
            return self.error(self, error)
        if res is None:
            return self.error(self, f"No active medicine found for barcode '{code}'.")
        rec_batch = res.get("recommended_batch")
        if rec_batch is None:
            return self.error(
                self,
                f"{res['medicine']['medicine_name']} has no unexpired stock available.",
            )
        target_id = rec_batch["batch_id"]
        for idx in range(self.batch.count()):
            data = self.batch.itemData(idx)
            if data and data.get("batch_id") == target_id:
                self.batch.setCurrentIndex(idx)
                break
        self.quantity_basis.setCurrentIndex(0)
        self.quantity.setValue(1)
        self.add_item()
        self.barcode_input.clear()
        _notify(self, f"Added {res['medicine']['medicine_name']} ({rec_batch['batch_number']}) via barcode")

    def add_item(self):
        batch = self.batch.currentData()
        if not batch:
            return self.error(self, "Select a medicine batch with available stock.")
        multiplier = batch["units_per_pack"] if self.quantity_basis.currentData() == "pack" else 1
        quantity = self.quantity.value() * multiplier
        if quantity > batch["quantity"]:
            return self.error(self, "Quantity exceeds available stock.")
        for entry in self.cart:
            if entry["batch_id"] == batch["batch_id"]:
                combined = entry["quantity"] + quantity
                if combined > batch["quantity"]:
                    return self.error(self, "Combined quantity exceeds available stock.")
                entry["quantity"] = combined
                break
        else:
            self.cart.append({"batch_id": batch["batch_id"], "quantity": quantity, "batch": batch})
        self.refresh_cart()

    def _nudge_quantity(self, delta):
        row = self.grid.currentRow()
        if row < 0:
            return self.error(self, "Select a cart item first.")
        entry = self.cart[row]
        new_qty = entry["quantity"] + delta
        if new_qty <= 0:
            del self.cart[row]
        elif new_qty > entry["batch"]["quantity"]:
            return self.error(self, "Quantity exceeds available stock.")
        else:
            entry["quantity"] = new_qty
        self.refresh_cart()
        if 0 <= row < self.grid.rowCount():
            self.grid.selectRow(row)

    def refresh_cart(self):
        currency = _currency_prefix()
        total = 0.0
        self.grid.setRowCount(len(self.cart))
        for r, entry in enumerate(self.cart):
            batch = entry["batch"]
            values = (
                batch["medicine_name"],
                batch["batch_number"],
                _quantity_label(entry["quantity"], batch["unit_name"], batch["pack_name"], batch["units_per_pack"]),
                f'{currency}{float(batch["selling_price"]):.2f} / {batch["unit_name"]}',
                f'{currency}{float(batch["selling_price"]) * entry["quantity"]:.2f}',
            )
            for c, value in enumerate(values):
                self.grid.setItem(r, c, _item(value))
            total += float(batch["selling_price"]) * entry["quantity"]
        self.total_label.setText(f"Sale total: {currency}{total:,.2f}")

    def edit_quantity(self):
        row = self.grid.currentRow()
        if row < 0:
            return self.error(self, "Select a cart item first.")
        entry = self.cart[row]
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit quantity")
        form = QFormLayout(dialog)
        quantity = QSpinBox()
        quantity.setRange(1, entry["batch"]["quantity"])
        quantity.setValue(entry["quantity"])
        form.addRow(f'Quantity ({entry["batch"]["unit_name"]})', quantity)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec_() == QDialog.Accepted:
            entry["quantity"] = quantity.value()
            self.refresh_cart()

    def remove_item(self):
        row = self.grid.currentRow()
        if row < 0:
            return self.error(self, "Select a cart item first.")
        del self.cart[row]
        self.refresh_cart()

    def update_payment_controls(self, payment_type):
        credit = payment_type == "credit"
        self.customer.setEnabled(True)
        self.due.setEnabled(credit)

    def complete_sale(self):
        try:
            if not self.cart:
                raise ValueError("Add at least one item to the sale.")
            payment_type = self.payment.currentText()
            customer_id = self.customer.currentData()
            if payment_type == "credit" and customer_id is None:
                raise ValueError("Select a customer for a credit sale.")
            result = self.sales.create_sale(
                [{"batch_id": item["batch_id"], "quantity": item["quantity"]} for item in self.cart],
                payment_type=payment_type,
                customer_id=customer_id,
                credit_due_date=self.due.date().toString("yyyy-MM-dd") if payment_type == "credit" else None)
            currency = _currency_prefix()
            _notify(self, f'Sale #{result["sale_id"]} completed: {currency}{result["total_amount"]:,.2f}')
            self.cart.clear(); self.grid.setRowCount(0); self.refresh_sources()
            self.sale_completed.emit()
        except Exception as error:
            self.error(self, error)


class CustomerPage(BasePage):
    def __init__(self):
        super().__init__("Customers", "Manage customer profiles, feedback, and satisfaction trends.")
        self.customers = CustomerRepository()

        self.tab_bar = SegmentedTabBar(["Customer Directory", "Feedback Dashboard", "Customer Feedback"])
        self.layout.addWidget(self.tab_bar, alignment=Qt.AlignLeft)
        self.tab_stack = QStackedWidget()
        self.layout.addWidget(self.tab_stack, 1)

        directory_tab = QWidget()
        directory_layout = QVBoxLayout(directory_tab)
        directory_layout.setContentsMargins(0, 0, 0, 0)
        directory_layout.setSpacing(12)

        metric_row = QHBoxLayout()
        metric_row.setSpacing(10)
        self.customer_metrics = {}
        for key, title, accent in (
            ("total", "Customer profiles", "mint"),
            ("contact", "Contact details", "blue"),
        ):
            card, value, detail = self.metric_card(title, "0", "", accent)
            self.customer_metrics[key] = (value, detail)
            metric_row.addWidget(card, 1)
        directory_layout.addLayout(metric_row)

        toolbar_panel, toolbar_layout = self.panel(
            "Customer directory", "Search records or add and update customer details."
        )
        controls = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, phone, or email…")
        self.search.textChanged.connect(self.refresh)
        add = QPushButton("＋  Add customer")
        add.setObjectName("primaryAction")
        add.clicked.connect(self.add_customer)
        edit = QPushButton("Edit selected")
        edit.setObjectName("secondaryAction")
        edit.clicked.connect(self.edit_customer)
        self.remove_btn = QPushButton("Remove customer")
        self.remove_btn.setObjectName("dangerAction")
        self.remove_btn.setCursor(Qt.PointingHandCursor)
        self.remove_btn.clicked.connect(self.remove_customer)
        refresh = QPushButton("Refresh")
        refresh.setObjectName("secondaryAction")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(self.search, 1)
        controls.addWidget(add); controls.addWidget(edit); controls.addWidget(self.remove_btn); controls.addWidget(refresh)
        toolbar_layout.addLayout(controls)
        directory_layout.addWidget(toolbar_panel)
        table_panel, table_layout = self.panel("Customer records")
        self.grid = self.table(
            ["ID", "Name", "Phone", "Email", "Address"], table_layout
        )
        directory_layout.addWidget(table_panel, 1)

        self.feedback_dashboard = FeedbackDashboardPanel()
        self.feedback_panel = CustomerFeedbackPanel()
        self.feedback_dashboard.feedback_requested.connect(self._open_new_feedback)
        self.feedback_panel.feedback_changed.connect(self.feedback_dashboard.refresh)

        self.tab_stack.addWidget(directory_tab)
        self.tab_stack.addWidget(self.feedback_dashboard)
        self.tab_stack.addWidget(self.feedback_panel)
        self.tab_bar.tab_changed.connect(self._on_tab_changed)

        self.rows = []
        self.refresh()

    def _on_tab_changed(self, index):
        self.tab_stack.setCurrentIndex(index)
        if index == 1:
            self.feedback_dashboard.refresh()
        elif index == 2:
            self.feedback_panel.refresh()

    def _open_new_feedback(self):
        self.tab_bar.set_current_index(2)
        self.feedback_panel.add_feedback()

    def refresh(self):
        try:
            query = self.search.text().strip()
            self.rows = self.customers.search_customers(query) if query else self.customers.get_all_customers()
            contact_count = sum(
                bool(customer["phone"] or customer["email"])
                for customer in self.rows
            )
            total_value, total_detail = self.customer_metrics["total"]
            total_value.setText(f"{len(self.rows):,}")
            total_detail.setText("Profiles matching this view")
            contact_value, contact_detail = self.customer_metrics["contact"]
            contact_value.setText(f"{contact_count:,}")
            contact_detail.setText("With phone or email on file")
            self.grid.setRowCount(len(self.rows))
            for r, customer in enumerate(self.rows):
                values = (
                    customer["customer_id"], customer["customer_name"], customer["phone"] or "—",
                    customer["email"] or "—", customer["address"] or "—",
                )
                for c, value in enumerate(values):
                    self.grid.setItem(r, c, _item(value))
            if self.tab_stack.currentIndex() == 1:
                self.feedback_dashboard.refresh()
            elif self.tab_stack.currentIndex() == 2:
                self.feedback_panel.refresh()
        except Exception as error:
            self.error(self, error)

    def customer_dialog(self, title, customer=None):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        form = QFormLayout(dialog)
        name = QLineEdit(customer["customer_name"] if customer else "")
        phone = QLineEdit(customer["phone"] or "" if customer is not None else "")
        email = QLineEdit(customer["email"] or "" if customer is not None else "")
        address = QLineEdit(customer["address"] or "" if customer is not None else "")
        form.addRow("Name", name); form.addRow("Phone", phone)
        form.addRow("Email", email); form.addRow("Address", address)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec_() == QDialog.Accepted:
            return {
                "customer_name": name.text(),
                "phone": phone.text(),
                "email": email.text(),
                "address": address.text(),
            }
        return None

    def add_customer(self):
        values = self.customer_dialog("Add customer")
        if values is None:
            return
        try:
            self.customers.add_customer(
                values["customer_name"], values["phone"], values["email"], values["address"]
            )
            self.refresh()
            _notify(self, "Customer profile saved.")
        except Exception as error:
            self.error(self, error)

    def edit_customer(self):
        row = self.grid.currentRow()
        if row < 0:
            return self.error(self, "Select a customer first.")
        customer = self.rows[row]
        values = self.customer_dialog("Edit customer", customer)
        if values is None:
            return
        try:
            self.customers.update_customer(customer["customer_id"], **values)
            self.refresh()
            _notify(self, "Customer profile updated.")
        except Exception as error:
            self.error(self, error)

    def remove_customer(self):
        row = self.grid.currentRow()
        if row < 0 or row >= len(self.rows):
            return self.error(self, "Select a customer first.")
        customer = self.rows[row]
        name = customer["customer_name"]
        reply = QMessageBox.question(
            self,
            "Remove Customer",
            f"Remove '{name}' from your customer directory?\n\n"
            "• This customer will no longer appear in Customers or new sales.\n"
            "• Historical sales records remain safely preserved.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return False
        try:
            self.customers.remove_customer(customer["customer_id"])
            self.refresh()
            _notify(self, f"Removed customer '{name}'.")
            return True
        except Exception as error:
            self.error(self, error)
            return False


class CreditPage(BasePage):
    def __init__(self):
        super().__init__("Credit Management", "Review outstanding balances and record payments.")
        self.credits = CreditService()
        metric_row = QHBoxLayout()
        metric_row.setSpacing(10)
        self.credit_metrics = {}
        for key, title, accent in (
            ("pending", "Outstanding balance", "amber"),
            ("open", "Open accounts", "blue"),
            ("overdue", "Past due", "coral"),
        ):
            card, value, detail = self.metric_card(title, "0", "", accent)
            self.credit_metrics[key] = (value, detail)
            metric_row.addWidget(card, 1)
        self.layout.addLayout(metric_row)
        ledger_panel, ledger_layout = self.panel(
            "Credit ledger", "Filter balances and record incoming customer payments."
        )
        controls = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search customer…")
        self.search.textChanged.connect(self.refresh)
        self.status_filter = QComboBox(); self.status_filter.addItems(["All", "pending", "partial", "paid"])
        self.status_filter.currentTextChanged.connect(self.refresh)
        pay = QPushButton("Record payment")
        pay.setObjectName("primaryAction")
        pay.clicked.connect(self.record_payment)
        refresh = QPushButton("Refresh")
        refresh.setObjectName("secondaryAction")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(self.search, 1); controls.addWidget(self.status_filter)
        controls.addWidget(pay); controls.addWidget(refresh)
        ledger_layout.addLayout(controls)
        self.grid = self.table(
            ["Credit", "Customer", "Total", "Paid", "Pending", "Due", "Status"],
            ledger_layout,
        )
        self.layout.addWidget(ledger_panel, 1)
        self.rows = []; self.refresh()

    def refresh(self):
        try:
            self.rows = list(self.credits.get_all_credits())
            currency = _currency_prefix()
            pending_total = sum(float(credit["pending_amount"]) for credit in self.rows)
            open_credits = [
                credit for credit in self.rows
                if credit["status"] != "paid"
            ]
            overdue_credits = [
                credit for credit in open_credits
                if credit["due_date"] and credit["due_date"] < date.today().isoformat()
            ]
            value, detail = self.credit_metrics["pending"]
            value.setText(f"{currency}{pending_total:,.2f}")
            detail.setText("Across all credit accounts")
            value, detail = self.credit_metrics["open"]
            value.setText(f"{len(open_credits):,}")
            detail.setText("Awaiting full settlement")
            value, detail = self.credit_metrics["overdue"]
            value.setText(f"{len(overdue_credits):,}")
            detail.setText("Past their recorded due date")
            status = self.status_filter.currentText()
            query = self.search.text().strip().lower()
            customers = CustomerRepository()
            customer_cache = {}
            filtered = []
            for credit in self.rows:
                cid = credit["customer_id"]
                if cid not in customer_cache:
                    customer_cache[cid] = customers.get_customer_by_id(cid)
                customer = customer_cache[cid]
                name = customer["customer_name"] if customer else "—"
                if status != "All" and credit["status"] != status:
                    continue
                if query and query not in name.lower():
                    continue
                filtered.append((credit, customer, name))
            self.rows = [credit for credit, _, _ in filtered]
            self.grid.setRowCount(len(filtered))
            for r, (credit, customer, name) in enumerate(filtered):
                values = (
                    credit["credit_id"],
                    customer["customer_name"] if customer else "—",
                    f'{currency}{float(credit["total_amount"]):,.2f}',
                    f'{currency}{float(credit["paid_amount"]):,.2f}',
                    f'{currency}{float(credit["pending_amount"]):,.2f}',
                    credit["due_date"],
                    credit["status"],
                )
                for c, value in enumerate(values):
                    self.grid.setItem(r, c, _item(value))
        except Exception as error:
            self.error(self, error)

    def record_payment(self):
        selected = self.grid.currentRow()
        if selected < 0: return self.error(self, "Select a credit record first.")
        credit = self.rows[selected]
        dialog = QDialog(self); dialog.setWindowTitle("Record payment"); form = QFormLayout(dialog)
        pending = QLabel(f'{_currency_prefix()}{float(credit["pending_amount"]):,.2f}')
        pending.setObjectName("accentSummary")
        amount = QDoubleSpinBox()
        amount.setRange(0.01, float(credit["pending_amount"]))
        amount.setDecimals(2)
        method = QComboBox(); method.addItems(["cash", "UPI", "card", "bank transfer"])
        form.addRow("Pending", pending)
        form.addRow("Amount", amount); form.addRow("Method", method)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
        if dialog.exec_() == QDialog.Accepted:
            try:
                self.credits.record_payment(credit["credit_id"], amount.value(), method.currentText())
                _notify(self, "Payment recorded.")
                self.refresh()
            except Exception as error:
                self.error(self, error)


class AnalyticsChartWidget(QWidget):
    """Interactive animated bar chart for Revenue, Profit, Cash, Credit, and Pending balances."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(175)
        self.setMouseTracking(True)
        self.bars = []
        self._hover_idx = -1
        self._progress = 1.0
        self._anim = QPropertyAnimation(self, b"barProgress", self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_progress(self):
        return self._progress

    def set_progress(self, value):
        self._progress = float(value)
        self.update()

    barProgress = pyqtProperty(float, get_progress, set_progress)

    def set_data(self, bars):
        self.bars = list(bars)
        if self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(0.1)
            self._anim.setEndValue(1.0)
            self._anim.start()
        else:
            self._progress = 1.0
            self.update()

    def mouseMoveEvent(self, event):
        if not self.bars:
            return super().mouseMoveEvent(event)
        left, right = 24, max(25, self.width() - 24)
        count = len(self.bars)
        slot_w = (right - left) / max(count, 1)
        idx = int((event.x() - left) / slot_w) if left <= event.x() <= right else -1
        if not (0 <= idx < count):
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

        if not self.bars:
            return
        left, right = 24, self.width() - 24
        top, bottom = 24, self.height() - 30
        chart_w = max(right - left, 1)
        chart_h = max(bottom - top, 1)
        maximum = max((abs(val) for _, val, _ in self.bars), default=1.0) or 1.0
        slot_w = chart_w / len(self.bars)
        bar_w = min(56.0, slot_w * 0.52)

        for grid_i in range(3):
            gy = top + chart_h * grid_i / 2.0
            painter.setPen(QPen(QColor(palette["border"]), 1, Qt.DotLine))
            painter.drawLine(int(left), int(gy), int(right), int(gy))

        label_font = QFont(self.font())
        label_font.setPointSize(8)
        painter.setFont(label_font)

        for idx, (label, val, color_hex) in enumerate(self.bars):
            cx = left + slot_w * (idx + 0.5)
            h = max(4.0, (max(val, 0.0) / maximum) * chart_h * self._progress)
            rect = QRectF(cx - bar_w / 2.0, bottom - h, bar_w, h)
            color = QColor(color_hex)
            if idx == self._hover_idx:
                glow = QColor(color)
                glow.setAlpha(48)
                painter.setPen(Qt.NoPen)
                painter.setBrush(glow)
                painter.drawRoundedRect(rect.adjusted(-4, -4, 4, 0), 9.0, 9.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(rect, 7.0, 7.0)

            painter.setPen(QColor(palette["text"] if idx == self._hover_idx else palette["secondary"]))
            painter.drawText(
                QRectF(cx - slot_w / 2.0, bottom + 6, slot_w, 20),
                Qt.AlignCenter,
                label,
            )
            val_text = f"{currency}{val:,.0f}"
            painter.setPen(QColor(color_hex if idx == self._hover_idx else palette["muted"]))
            painter.drawText(
                QRectF(cx - slot_w / 2.0, max(2.0, rect.top() - 20), slot_w, 18),
                Qt.AlignCenter,
                val_text,
            )


class AnalyticsPage(BasePage):
    def __init__(self):
        super().__init__("Analytics", "Live inventory, ML sales forecasting, and financial intelligence.")
        self.inventory = InventoryService()
        self.sales = SalesService()
        self.credits = CreditService()
        self.expiry = ExpiryService()

        self.tab_bar = SegmentedTabBar(["Overview", "ML Sales Forecast", "Financial Analytics", "Product Movement"])
        self.layout.addWidget(self.tab_bar, alignment=Qt.AlignLeft)
        self.tab_stack = QStackedWidget()
        self.layout.addWidget(self.tab_stack, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 4, 0)
        scroll_layout.setSpacing(12)

        overview_panel, overview_layout = self.panel(
            "Business overview", "Current indicators calculated from your live records."
        )
        controls = QHBoxLayout()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setObjectName("analyticsSummary")
        controls.addWidget(self.summary, 1)
        refresh_button = QPushButton("Refresh analytics")
        refresh_button.setCursor(Qt.PointingHandCursor)
        refresh_button.setObjectName("secondaryAction")
        refresh_button.clicked.connect(self.refresh)
        controls.addWidget(refresh_button)
        overview_layout.addLayout(controls)
        self.chart = AnalyticsChartWidget()
        overview_layout.addWidget(self.chart)
        scroll_layout.addWidget(overview_panel)

        self.metric_grid = QGridLayout()
        self.metric_grid.setHorizontalSpacing(10)
        self.metric_grid.setVerticalSpacing(10)
        self.metric_cards = []
        self._metric_title_labels = []
        self._metric_value_labels = []
        metric_titles = [
            "Medicines",
            "Available units",
            "Low / out of stock",
            "Revenue",
            "Profit",
            "Profit margin",
            "Cash / credit sales",
            "Outstanding credit",
            "Expiring within 30 days",
            "Expired batches",
        ]
        for index, title in enumerate(metric_titles):
            card = InteractiveCard(corner_radius=14)
            card.setObjectName("pageMetricCard")
            card.setMinimumHeight(92)
            card.setProperty(
                "metricAccent",
                ("mint", "blue", "amber", "coral")[index % 4],
            )
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 13, 16, 13)
            card_layout.setSpacing(6)

            title_label = QLabel(title.upper())
            title_label.setObjectName("pageMetricTitle")
            value_label = QLabel("0")
            value_label.setObjectName("pageMetricValue")
            value_label.setWordWrap(True)
            card_layout.addWidget(title_label)
            card_layout.addWidget(value_label)
            self.metric_grid.addWidget(card, index // 2, index % 2)
            self.metric_cards.append(card)
            self._metric_title_labels.append(title_label)
            self._metric_value_labels.append(value_label)

        scroll_layout.addLayout(self.metric_grid)
        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)

        self.forecast_panel = ForecastPanel()
        self.financial_panel = FinancialAnalyticsPanel()
        self.movement_panel = ProductMovementPanel()
        self.tab_stack.addWidget(scroll)
        self.tab_stack.addWidget(self.forecast_panel)
        self.tab_stack.addWidget(self.financial_panel)
        self.tab_stack.addWidget(self.movement_panel)
        self.tab_bar.tab_changed.connect(self._on_tab_changed)
        self.refresh()

    def _on_tab_changed(self, index):
        self.tab_stack.setCurrentIndex(index)
        if index == 1:
            self.forecast_panel.refresh()
        elif index == 2:
            self.financial_panel.refresh()
        elif index == 3:
            self.movement_panel.refresh()

    def refresh(self):
        try:
            try:
                expiry_days = max(0, int(load_settings().get("expiry_warning_days", 30)))
            except (TypeError, ValueError):
                expiry_days = 30
            if len(self._metric_title_labels) > 8:
                self._metric_title_labels[8].setText(f"EXPIRING WITHIN {expiry_days} DAYS")
            inventory = summarize_inventory(self.inventory)
            sales = summarize_sales(self.sales)
            profit = calculate_profit_summary(self.sales)
            credit = self.credits.get_credit_summary()
            expiry = self.expiry.get_expiry_summary(expiry_days)
            currency = _currency_prefix()
            values = [
                f'{inventory["medicine_count"]}',
                f'{inventory["available_units"]:,}',
                f'{inventory["low_stock_count"]} / {inventory["out_of_stock_count"]}',
                f'{currency}{sales["revenue"]:,.2f}',
                f'{currency}{profit["profit"]:,.2f}',
                f'{profit["profit_margin"]:.1f}%',
                f'{currency}{sales["cash_sales"]:,.2f} / {currency}{sales["credit_sales"]:,.2f}',
                f'{currency}{credit["total_pending"]:,.2f}',
                f'{expiry["expiring_count"]}',
                f'{expiry["expired_count"]}',
            ]
            self.summary.setText(
                f'{sales["sale_count"]} recorded sales  •  '
                f'{credit["overdue_records"]} overdue credit accounts'
            )
            for label, val in zip(self._metric_value_labels, values):
                label.setText(val)
            self.chart.set_data([
                ("Revenue", float(sales["revenue"]), "#36C6A7"),
                ("Profit", max(0.0, float(profit["profit"])), "#68A8ED"),
                ("Cash Sales", float(sales["cash_sales"]), "#AC90FF"),
                ("Credit Sales", float(sales["credit_sales"]), "#E6B35B"),
                ("Pending Credit", float(credit["total_pending"]), "#F17978"),
            ])
            active_tab = self.tab_stack.currentIndex()
            if active_tab == 1:
                self.forecast_panel.refresh()
            elif active_tab == 2:
                self.financial_panel.refresh()
            elif active_tab == 3:
                self.movement_panel.refresh()
        except Exception as error:
            self.error(self, error)


class ReportsPage(BasePage):
    def __init__(self):
        super().__init__("Reports", "Inventory, expiry, restock, and sales reports ready to export as TXT, CSV, or PDF.")
        self.expiry = ExpiryService()
        self.restock = RestockService()
        self.inventory = InventoryService()
        self.sales = SalesService()
        self.batches = BatchRepository()
        self.report_metrics = {}
        metric_row = QHBoxLayout()
        metric_row.setSpacing(10)
        for key, title, accent in (
            ("expired", "Expired batches", "coral"),
            ("expiring", "Nearing expiry", "amber"),
            ("restock", "Restock signals", "blue"),
        ):
            card, value, detail = self.metric_card(title, "0", "", accent)
            self.report_metrics[key] = (value, detail)
            metric_row.addWidget(card, 1)
        self.layout.addLayout(metric_row)

        report_panel, report_layout = self.panel(
            "Inventory & operations report", "Choose a report scope and download as TXT, CSV, or PDF."
        )
        controls = QHBoxLayout()
        self.report_scope = QComboBox()
        self.report_scope.addItem("All Inventory & Alerts", "all")
        self.report_scope.addItem("Expiry & Restock Alerts Only", "alerts")
        self.report_scope.addItem("Sales & Profit Summary", "sales")
        self.report_scope.currentIndexChanged.connect(self.refresh)

        self.generate_button = QPushButton("Generate Report")
        self.generate_button.setCursor(Qt.PointingHandCursor)
        self.generate_button.setObjectName("secondaryAction")
        self.generate_button.clicked.connect(self.refresh)

        txt_button = QPushButton("Download TXT")
        txt_button.setCursor(Qt.PointingHandCursor)
        txt_button.setObjectName("secondaryAction")
        txt_button.clicked.connect(self.export_txt)

        csv_button = QPushButton("Download CSV")
        csv_button.setCursor(Qt.PointingHandCursor)
        csv_button.setObjectName("secondaryAction")
        csv_button.clicked.connect(self.export_csv)

        pdf_button = QPushButton("Download PDF")
        pdf_button.setCursor(Qt.PointingHandCursor)
        pdf_button.setObjectName("primaryAction")
        pdf_button.clicked.connect(self.export_pdf)

        controls.addWidget(self.report_scope)
        controls.addStretch()
        controls.addWidget(self.generate_button)
        controls.addWidget(txt_button)
        controls.addWidget(csv_button)
        controls.addWidget(pdf_button)
        report_layout.addLayout(controls)
        self.summary = QLabel()
        self.summary.setObjectName("reportSummary")
        self.summary.setWordWrap(True)
        report_layout.addWidget(self.summary)
        self.headers = ["Type", "Medicine", "Details", "Action"]
        self.report_rows = []
        self.grid = self.table(self.headers, report_layout)
        self.layout.addWidget(report_panel, 1)
        self.refresh()

    def refresh(self):
        try:
            settings = load_settings()
            expiry_days = max(0, int(settings.get("expiry_warning_days", 30)))
            currency = _currency_prefix()
            scope = self.report_scope.currentData() if hasattr(self, "report_scope") else "all"

            expired_batches = self.expiry.get_expired_batches()
            expiring_batches = self.expiry.get_expiring_batches(expiry_days)
            restock_items = self.restock.get_restock_recommendations()

            counts = {
                "Expired": len(expired_batches),
                "Expiring": len(expiring_batches),
                "Restock": len(restock_items),
            }
            for key, label in (
                ("expired", "Expired"),
                ("expiring", "Expiring"),
                ("restock", "Restock"),
            ):
                value, detail = self.report_metrics[key]
                value.setText(str(counts[label]))
                detail.setText(
                    "Needs immediate review" if key == "expired"
                    else f"Within {expiry_days} days" if key == "expiring"
                    else "At or below minimum stock"
                )

            rows = []
            if scope == "sales":
                sales = self.sales.get_all_sales()
                for sale in sales:
                    rows.append((
                        f"Sale #{sale['sale_id']:04d}",
                        sale["payment_type"].title(),
                        f"Total {currency}{float(sale['total_amount']):,.2f} · Profit {currency}{float(sale['total_profit']):,.2f}",
                        str(sale["sale_date"])[:10],
                    ))
                total_rev = sum(float(s["total_amount"]) for s in sales)
                total_prof = sum(float(s["total_profit"]) for s in sales)
                self.summary.setText(
                    f"Sales report: {len(rows)} sale(s) · Revenue {currency}{total_rev:,.2f} · Profit {currency}{total_prof:,.2f}"
                )
            else:
                for batch in expired_batches:
                    rows.append((
                        "Expired",
                        batch["medicine_name"],
                        f'Batch {batch["batch_number"]} expired {batch["expiry_date"]} ({batch["quantity"]} units)',
                        "Remove / review",
                    ))
                for batch in expiring_batches:
                    rows.append((
                        "Expiring",
                        batch["medicine_name"],
                        f'Batch {batch["batch_number"]} expires {batch["expiry_date"]} ({batch["quantity"]} units)',
                        "Prioritise sale",
                    ))
                for item in restock_items:
                    rows.append((
                        "Restock",
                        item["medicine_name"],
                        f'{item["available_stock"]} available; minimum {item["minimum_stock"]}',
                        f'Order {item["recommended_quantity"]}',
                    ))

                if scope == "all":
                    all_inventory = self.inventory.get_all_inventory()
                    batches_by_med = {}
                    for b in self.batches.get_all_batches():
                        batches_by_med.setdefault(b["medicine_id"], []).append(b)
                    flagged_restock_ids = {item["medicine_id"] for item in restock_items}

                    for item in all_inventory:
                        med_id = item["medicine_id"]
                        med_batches = batches_by_med.get(med_id, [])
                        batch_summary = (
                            f"{len(med_batches)} batch(es), latest {med_batches[0]['batch_number']}"
                            if med_batches else "No batches"
                        )
                        if med_id in flagged_restock_ids:
                            continue
                        rows.append((
                            "In Stock",
                            item["medicine_name"],
                            f'{item["available_stock"]} {item["unit_name"]}(s) available · {batch_summary}',
                            f'Min stock: {item["minimum_stock"]}',
                        ))

                if rows:
                    self.summary.setText(
                        f'Report generated: {len(rows)} item(s)  •  '
                        f'{counts["Expired"]} expired  •  {counts["Expiring"]} expiring  •  '
                        f'{counts["Restock"]} restock signals'
                    )
                else:
                    self.summary.setText(
                        "Report generated: no inventory items or alerts found yet."
                    )

            self.report_rows = rows
            self.grid.setRowCount(len(rows))
            for row_index, row in enumerate(rows):
                for column, value in enumerate(row):
                    self.grid.setItem(row_index, column, _item(value))
            return True
        except Exception as error:
            self.error(self, error)
        self.report_rows = []
        self.grid.setRowCount(0)
        self.summary.setText("Report generation failed. Fix the issue and try again.")
        return False

    def export_txt(self):
        if not self.refresh():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Text Report", "medistock_report.txt", "Text Files (*.txt)")
        if path:
            try:
                if not path.lower().endswith(".txt"):
                    path += ".txt"
                export_text(
                    path,
                    "MediStock Inventory Report",
                    self.headers,
                    self.report_rows,
                    summary=self.summary.text(),
                )
                _notify(self, f"Text report exported ({len(self.report_rows)} rows).")
            except Exception as error:
                self.error(self, error)

    def export_csv(self):
        if not self.refresh():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "medistock_report.csv", "CSV Files (*.csv)")
        if path:
            try:
                if not path.lower().endswith(".csv"):
                    path += ".csv"
                export_rows(path, self.headers, self.report_rows)
                _notify(self, f"CSV report exported ({len(self.report_rows)} rows).")
            except Exception as error:
                self.error(self, error)

    def export_pdf(self):
        if not self.refresh():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", "medistock_report.pdf", "PDF Files (*.pdf)")
        if path:
            try:
                if not path.lower().endswith(".pdf"):
                    path += ".pdf"
                export_table(
                    path,
                    "MediStock Inventory Report",
                    self.headers,
                    self.report_rows,
                    summary=self.summary.text(),
                )
                _notify(self, f"PDF report exported ({len(self.report_rows)} rows).")
            except Exception as error:
                self.error(self, error)


class SettingsPage(BasePage):
    settings_saved = pyqtSignal()

    def __init__(self):
        super().__init__("Settings", "Personalize appearance, multi-branch sync, mobile bridge, and automated alerts.")
        settings = load_settings()

        self.tab_bar = SegmentedTabBar([
            "Appearance && Core",
            "Multi-Branch Sync",
            "Mobile App Bridge",
            "Email && SMS Alerts",
            "Backups && Audit",
        ])
        self.layout.addWidget(self.tab_bar, alignment=Qt.AlignLeft)
        self.tab_stack = QStackedWidget()
        self.layout.addWidget(self.tab_stack, 1)

        core_tab = QWidget()
        core_layout = QVBoxLayout(core_tab)
        core_layout.setContentsMargins(0, 0, 0, 0)
        core_layout.setSpacing(12)

        appearance_panel, appearance_layout = self.panel(
            "Appearance", "Adjust the workspace theme, accent, and information density."
        )
        appearance_form = QFormLayout()
        self.theme = QComboBox()
        self.theme.addItem("Dark", "dark")
        self.theme.addItem("Light", "light")
        self.theme.setCurrentIndex(max(0, self.theme.findData(settings.get("theme", "dark"))))

        self.accent = QComboBox()
        for label, key in (
            ("Sage", "sage"), ("Ocean blue", "blue"),
            ("Soft violet", "violet"), ("Warm amber", "amber"),
        ):
            self.accent.addItem(label, key)
        self.accent.setCurrentIndex(max(0, self.accent.findData(settings.get("accent_color", "sage"))))

        self.density = QComboBox()
        self.density.addItem("Comfortable", "comfortable")
        self.density.addItem("Compact", "compact")
        self.density.setCurrentIndex(max(0, self.density.findData(settings.get("ui_density", "comfortable"))))

        for label, widget in (
            ("Theme", self.theme),
            ("Accent color", self.accent),
            ("Interface density", self.density),
        ):
            appearance_form.addRow(label, widget)
        appearance_layout.addLayout(appearance_form)
        appearance_help = QLabel(
            "The dark navy and mint palette follows the Inventory workspace. "
            "Preview changes before saving."
        )
        appearance_help.setWordWrap(True)
        appearance_help.setObjectName("helperText")
        appearance_layout.addWidget(appearance_help)

        operations_panel, operations_layout = self.panel(
            "Operations", "Set currency, stock alerts, and expiry thresholds."
        )
        operations_form = QFormLayout()
        self.currency = QComboBox()
        for code in ("INR", "USD", "EUR", "GBP"):
            self.currency.addItem(code)
        index = self.currency.findText(settings["currency"])
        if index >= 0:
            self.currency.setCurrentIndex(index)
        self.low_stock = QSpinBox(); self.low_stock.setMaximum(1_000_000); self.low_stock.setValue(settings["low_stock_limit"])
        self.expiry = QSpinBox(); self.expiry.setMaximum(3650); self.expiry.setValue(settings["expiry_warning_days"])
        self.notifications = IOSToggleSwitch("Enable inventory alerts")
        self.notifications.setChecked(settings.get("notifications_enabled", True))
        operations_form.addRow("Currency", self.currency)
        operations_form.addRow("Low-stock limit", self.low_stock)
        operations_form.addRow("Expiry warning (days)", self.expiry)
        operations_form.addRow("Notifications", self.notifications)
        operations_layout.addLayout(operations_form)
        about_panel, about_layout = self.panel(
            f"About {APP_NAME}",
            "Application version and local storage details.",
        )
        about_form = QFormLayout()
        version_lbl = QLabel(f"{APP_NAME} v{APP_VERSION}")
        version_lbl.setObjectName("helperText")
        org_lbl = QLabel(APP_ORGANIZATION)
        org_lbl.setObjectName("helperText")
        highlights_lbl = QLabel(
            "Offline-first SQLite inventory, batch expiry tracking, barcode billing, "
            "Customer Feedback & Satisfaction Management, and Product Movement Analytics."
        )
        highlights_lbl.setObjectName("helperText")
        highlights_lbl.setWordWrap(True)
        about_form.addRow("Version", version_lbl)
        about_form.addRow("Organization", org_lbl)
        about_form.addRow("Highlights", highlights_lbl)
        about_layout.addLayout(about_form)
        self.about_version_label = version_lbl

        core_layout.addWidget(appearance_panel)
        core_layout.addWidget(operations_panel)
        footer = QHBoxLayout()
        footer.addStretch()
        save = QPushButton("Save settings")
        save.setCursor(Qt.PointingHandCursor)
        save.setObjectName("primaryAction")
        save.clicked.connect(self.save)
        footer.addWidget(save)
        core_layout.addLayout(footer)
        core_layout.addWidget(about_panel)
        core_layout.addStretch(1)

        core_scroll = QScrollArea()
        core_scroll.setWidgetResizable(True)
        core_scroll.setFrameShape(QFrame.NoFrame)
        core_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        core_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        core_tab.setStyleSheet("background: transparent;")
        core_scroll.setWidget(core_tab)

        self.sync_panel = BranchSyncPanel()
        self.mobile_panel = MobileIntegrationPanel()
        self.notifications_panel = NotificationsPanel()
        self.backup_audit_panel = BackupAuditPanel()

        self.tab_stack.addWidget(core_scroll)
        self.tab_stack.addWidget(self.sync_panel)
        self.tab_stack.addWidget(self.mobile_panel)
        self.tab_stack.addWidget(self.notifications_panel)
        self.tab_stack.addWidget(self.backup_audit_panel)
        self.tab_bar.tab_changed.connect(self._on_tab_changed)

        self.theme.currentIndexChanged.connect(self.preview_appearance)
        self.accent.currentIndexChanged.connect(self.preview_appearance)
        self.density.currentIndexChanged.connect(self.preview_appearance)

    def _on_tab_changed(self, index):
        self.tab_stack.setCurrentIndex(index)
        self.refresh()

    def refresh(self):
        idx = self.tab_stack.currentIndex()
        if idx == 0:
            settings = load_settings()
            for combo, key, default in (
                (self.theme, "theme", "dark"),
                (self.accent, "accent_color", "sage"),
                (self.density, "ui_density", "comfortable"),
            ):
                combo.blockSignals(True)
                combo.setCurrentIndex(max(0, combo.findData(settings.get(key, default))))
                combo.blockSignals(False)
            cur_idx = self.currency.findText(settings.get("currency", "INR"))
            if cur_idx >= 0:
                self.currency.setCurrentIndex(cur_idx)
            self.low_stock.setValue(int(settings.get("low_stock_limit", 10)))
            self.expiry.setValue(int(settings.get("expiry_warning_days", 30)))
            self.notifications.setChecked(bool(settings.get("notifications_enabled", True)))
        elif idx == 1:
            self.sync_panel.refresh()
        elif idx == 2:
            self.mobile_panel.refresh()
        elif idx == 3:
            self.notifications_panel.refresh()
        elif idx == 4:
            self.backup_audit_panel.refresh()

    def preview_appearance(self, *_):
        application = QApplication.instance()
        if application is None:
            return
        apply_application_theme(
            application,
            self.theme.currentData(),
            self.accent.currentData(),
            self.density.currentData(),
        )
        window = self.window()
        sidebar = getattr(window, "sidebar", None)
        if sidebar is not None:
            sidebar.set_density(self.density.currentData())
            sidebar.set_accent(application.property("medistock_accent"))
            if hasattr(sidebar, "refresh_theme"):
                sidebar.refresh_theme()
        toast = getattr(window, "toast", None)
        if toast is not None and hasattr(toast, "refresh_theme"):
            toast.refresh_theme()
        pages = getattr(window, "pages", None)
        if isinstance(pages, dict):
            inventory_page = pages.get("inventory")
            if inventory_page is not None and hasattr(inventory_page, "apply_theme_style"):
                inventory_page.apply_theme_style()
            dashboard_page = pages.get("dashboard")
            if dashboard_page is not None:
                if hasattr(dashboard_page, "refresh_stock_legend_theme"):
                    dashboard_page.refresh_stock_legend_theme()
                dashboard_page.update()
        background = window.centralWidget() if hasattr(window, "centralWidget") else None
        if background is not None:
            background.update()

    def save(self):
        settings = load_settings()
        settings.update({
            "theme": self.theme.currentData(),
            "accent_color": self.accent.currentData(),
            "ui_density": self.density.currentData(),
            "currency": self.currency.currentText(),
            "low_stock_limit": self.low_stock.value(),
            "expiry_warning_days": self.expiry.value(),
            "notifications_enabled": self.notifications.isChecked(),
        })
        if save_settings(settings):
            self.preview_appearance()
            self.settings_saved.emit()
            _notify(self, "Settings saved.")
        else:
            self.error(self, "Settings could not be saved.")
