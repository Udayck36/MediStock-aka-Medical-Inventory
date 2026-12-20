"""Data-backed workspace pages for the MediStock desktop application."""

from datetime import date, timedelta

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
    QCheckBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QMenu, QPushButton, QDoubleSpinBox, QProgressBar, QSizePolicy, QSpinBox, QTableWidget, QTableWidgetItem,
    QScrollArea, QVBoxLayout, QWidget,
)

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
from analytics.inventory_analytics import summarize_inventory
from analytics.sales_analytics import summarize_sales
from analytics.profit_analysis import calculate_profit_summary
from database.sqlite_manager import transaction
from ui.styles import INVENTORY_PAGE_STYLESHEET, apply_application_theme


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
        heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        heading.setWordWrap(True)
        description = QLabel(subtitle)
        description.setObjectName("pageSubtitle")
        description.setMinimumWidth(0)
        description.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        description.setWordWrap(True)
        eyebrow.setMinimumWidth(0)
        eyebrow.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.layout.addWidget(eyebrow)
        self.layout.addWidget(heading)
        self.layout.addWidget(description)

    def panel(self, title, subtitle=None):
        frame = QFrame()
        frame.setObjectName("workspacePanel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(14, 12, 14, 12)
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
        card = QFrame()
        card.setObjectName("pageMetricCard")
        card.setProperty("metricAccent", accent)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 11)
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
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        (layout or self.layout).addWidget(table, 1)
        return table

    @staticmethod
    def error(parent, error):
        QMessageBox.warning(parent, "MediStock", str(error))


class InventoryMedicineCard(QFrame):
    selected = pyqtSignal(int)
    edit_requested = pyqtSignal(int)
    deactivate_requested = pyqtSignal(int)

    def __init__(self, medicine, expiring, parent=None):
        super().__init__(parent)
        self.medicine = medicine
        self.setObjectName("medicineInventoryCard")
        self.setProperty("active", False)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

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
        name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        description = " · ".join(
            value for value in (medicine.get("manufacturer"), medicine.get("category"))
            if value
        ) or "Medicine inventory"
        detail = QLabel(description)
        detail.setObjectName("medicineDescription")
        detail.setMinimumWidth(0)
        detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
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
        stock_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        stock_text.setWordWrap(True)
        ratio = (
            int(medicine["available_stock"] / stock_total * 100)
            if stock_total else 0
        )
        progress = QProgressBar()
        progress.setObjectName("inventoryProgress")
        progress.setRange(0, 100)
        progress.setValue(ratio)
        progress.setTextVisible(False)
        minimum = QLabel(
            f'Minimum stock: {medicine["minimum_stock"]} {medicine["unit_name"]}s'
        )
        minimum.setObjectName("inventoryHint")
        minimum.setMinimumWidth(0)
        minimum.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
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
        batch_count.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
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
        if medicine["available_stock"] <= 0:
            status, state = "Out of Stock", "critical"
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
        footer.addWidget(self._chip(
            f"Batch {batches[0]['batch_number']}" if batches else "No batches"
        ))
        if batches:
            footer.addWidget(self._chip(f"Exp: {batches[0]['expiry_date']}"))
        footer.addStretch()

        self.view_button = QPushButton("☷  View Batches")
        self.view_button.setObjectName("inventorySecondaryButton")
        self.view_button.clicked.connect(lambda: self.selected.emit(self.medicine["medicine_id"]))
        edit_button = QPushButton("Edit")
        edit_button.setObjectName("inventorySecondaryButton")
        edit_button.clicked.connect(
            lambda: self.edit_requested.emit(self.medicine["medicine_id"])
        )
        deactivate_button = QPushButton("Deactivate")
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

    def mousePressEvent(self, event):
        self.selected.emit(self.medicine["medicine_id"])
        super().mousePressEvent(event)


class InventoryPage(BasePage):
    def __init__(self):
        super().__init__(
            "Inventory Management",
            "Real-time medical supply, batch tracking, and critical stock signals.",
        )
        self.setObjectName("inventoryPage")
        self.setMinimumWidth(0)
        self.setStyleSheet(INVENTORY_PAGE_STYLESHEET)
        for index in (0, 1):
            heading = self.layout.itemAt(index).widget()
            heading.setMinimumWidth(0)
            heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            heading.setWordWrap(True)
        self.inventory = InventoryService()
        self.medicines = MedicineService()
        self.batches = BatchRepository()
        self.rows = []
        self.visible_rows = []
        self.selected_id = None
        self.medicine_cards = {}

        controls = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(
            "⌕  Search medicines, active batches, or manufacturer..."
        )
        self.search.setMinimumWidth(160)
        self.search.textChanged.connect(self.refresh)
        controls.addWidget(self.search, 1)

        add_medicine = QPushButton("＋  Add Medicine")
        add_medicine.setObjectName("inventoryPrimaryButton")
        add_medicine.setFixedWidth(116)
        add_medicine.clicked.connect(self.add_medicine)
        controls.addWidget(add_medicine)

        add_batch = QPushButton("＋  New Batch")
        add_batch.setObjectName("inventoryOutlineButton")
        add_batch.setFixedWidth(100)
        add_batch.clicked.connect(self.add_batch)
        controls.addWidget(add_batch)

        self.batch_actions_button = QPushButton("Batch Actions  ▾")
        self.batch_actions_button.setObjectName("inventorySecondaryButton")
        self.batch_actions_button.setFixedWidth(112)
        batch_menu = QMenu(self)
        batch_menu.addAction("View selected batches").triggered.connect(
            self.refresh_batches
        )
        batch_menu.addAction("Add / restock batch").triggered.connect(self.add_batch)
        self.batch_actions_button.setMenu(batch_menu)
        controls.addWidget(self.batch_actions_button)

        refresh_button = QPushButton("⟳  Refresh")
        refresh_button.setObjectName("inventorySecondaryButton")
        refresh_button.setFixedWidth(84)
        refresh_button.clicked.connect(self.refresh)
        controls.addWidget(refresh_button)
        self.layout.addLayout(controls)

        filters = QHBoxLayout()
        self.category_filter = QComboBox()
        self.category_filter.setFixedWidth(150)
        self.category_filter.addItem("All Categories", None)
        self.category_filter.currentIndexChanged.connect(self.refresh)
        filters.addWidget(self.category_filter)
        self.low_stock_filter = QCheckBox("⚠  Low Stock")
        self.low_stock_filter.setMinimumWidth(0)
        self.low_stock_filter.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.low_stock_filter.toggled.connect(self.refresh)
        filters.addWidget(self.low_stock_filter)
        self.expiry_filter = QCheckBox("⚠  Nearing Expiry")
        self.expiry_filter.setMinimumWidth(0)
        self.expiry_filter.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.expiry_filter.toggled.connect(self.refresh)
        filters.addWidget(self.expiry_filter)
        filters.addStretch()
        self.layout.addLayout(filters)

        section_label = QLabel("INVENTORY HEALTH & INSIGHTS")
        section_label.setObjectName("inventorySectionLabel")
        section_label.setMinimumWidth(0)
        section_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.layout.addWidget(section_label)
        metrics_layout = QGridLayout()
        metrics_layout.setHorizontalSpacing(10)
        metrics_layout.setVerticalSpacing(8)
        self.metric_values = {}
        self.metric_subtitles = {}
        metric_specs = [
            ("active", "ACTIVE INVENTORY", "mint"),
            ("restock", "CRITICAL RESTOCKS", "amber"),
            ("expiry", "BATCH EXPIRY RISK", "coral"),
            ("asset", "TOTAL ASSET VALUE", "blue"),
        ]
        for column, (key, title, accent) in enumerate(metric_specs):
            card = QFrame()
            card.setObjectName("inventoryMetricCard")
            card.setProperty("metricAccent", accent)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(14, 11, 12, 10)
            card_layout.setSpacing(3)
            title_label = QLabel(title)
            title_label.setObjectName("inventoryMetricTitle")
            title_label.setMinimumWidth(0)
            title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            title_label.setWordWrap(True)
            value_label = QLabel("0")
            value_label.setObjectName("inventoryMetricValue")
            value_label.setMinimumWidth(0)
            value_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            subtitle_label = QLabel("")
            subtitle_label.setObjectName("inventoryMetricSubtitle")
            subtitle_label.setMinimumWidth(0)
            subtitle_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            subtitle_label.setWordWrap(True)
            card_layout.addWidget(title_label)
            card_layout.addWidget(value_label)
            card_layout.addWidget(subtitle_label)
            metrics_layout.addWidget(card, 0, column)
            metrics_layout.setColumnStretch(column, 1)
            self.metric_values[key] = value_label
            self.metric_subtitles[key] = subtitle_label
        self.layout.addLayout(metrics_layout)

        inventory_heading_layout = QHBoxLayout()
        inventory_heading = QLabel("MEDICINE & BATCH INVENTORY")
        inventory_heading.setObjectName("inventorySectionLabel")
        inventory_heading.setMinimumWidth(0)
        inventory_heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        inventory_heading_layout.addWidget(inventory_heading)
        inventory_heading_layout.addStretch()
        self.summary = QLabel()
        self.summary.setObjectName("inventorySummary")
        self.summary.setMinimumWidth(0)
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        inventory_heading_layout.addWidget(self.summary)
        self.layout.addLayout(inventory_heading_layout)

        self.error_banner = QLabel()
        self.error_banner.setObjectName("inventoryError")
        self.error_banner.setWordWrap(True)
        self.error_banner.hide()
        self.layout.addWidget(self.error_banner)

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
        self.layout.addWidget(self.results_scroll, 1)
        self.refresh()

    def _create_detail_panel(self):
        self.detail_panel = QFrame()
        self.detail_panel.setObjectName("batchDetailPanel")
        panel_layout = QVBoxLayout(self.detail_panel)
        panel_layout.setContentsMargins(14, 11, 14, 13)
        panel_layout.setSpacing(10)
        header = QHBoxLayout()
        heading = QLabel("↔  Active Batches & Lot Intelligence")
        heading.setObjectName("batchPanelTitle")
        header.addWidget(heading)
        header.addStretch()
        self.batch_selector = QComboBox()
        self.batch_selector.setMinimumWidth(180)
        self.batch_selector.currentIndexChanged.connect(self._update_batch_details)
        header.addWidget(self.batch_selector)
        panel_layout.addLayout(header)

        cards = QGridLayout()
        cards.setSpacing(9)
        self.detail_values = {}
        for column, (key, title) in enumerate((
            ("batch", "BATCH ID"),
            ("expiry", "EXPIRY"),
            ("economics", "QUANTITY & UNIT ECONOMICS"),
            ("traceability", "TRACEABILITY"),
        )):
            card = QFrame()
            card.setObjectName("batchInsightCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(11, 9, 11, 9)
            card_layout.setSpacing(5)
            title_label = QLabel(title)
            title_label.setObjectName("inventoryFieldLabel")
            title_label.setMinimumWidth(0)
            title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            title_label.setWordWrap(True)
            value = QLabel("Select a medicine")
            value.setObjectName("batchInsightValue")
            value.setMinimumWidth(0)
            value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            value.setWordWrap(True)
            detail = QLabel("")
            detail.setObjectName("batchInsightDetail")
            detail.setMinimumWidth(0)
            detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            detail.setWordWrap(True)
            card_layout.addWidget(title_label)
            card_layout.addWidget(value)
            card_layout.addWidget(detail)
            cards.addWidget(card, 0, column)
            cards.setColumnStretch(column, 1)
            self.detail_values[key] = (value, detail)
        panel_layout.addLayout(cards)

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
                    "batches": batches_by_medicine.get(item["medicine_id"], []),
                })
                self.rows.append(item)

            expiring_batches = self.inventory.get_expiring_batches()
            expiring_ids = {batch["medicine_id"] for batch in expiring_batches}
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
            self.metric_values["expiry"].setText(str(len(expiring_batches)))
            self.metric_subtitles["expiry"].setText(
                "No batches nearing expiry" if not expiring_batches
                else "Batches expiring within 30 days"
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
                if self.expiry_filter.isChecked() and item["medicine_id"] not in expiring_ids:
                    continue
                searchable = " ".join((
                    item["medicine_name"],
                    item["category"] or "",
                    item["manufacturer"] or "",
                    " ".join(batch["batch_number"] for batch in item["batches"]),
                )).casefold()
                if query and query not in searchable:
                    continue
                visible_rows.append(item)

            self.visible_rows = visible_rows
            self._render_medicine_cards(expiring_ids)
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

    def _render_medicine_cards(self, expiring_ids):
        while self.results_layout.count():
            item = self.results_layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget not in (self.detail_panel, self.empty_state):
                widget.deleteLater()

        self.medicine_cards.clear()
        self.empty_state.setVisible(not self.visible_rows)
        if not self.visible_rows:
            self.results_layout.addWidget(self.empty_state)
        for medicine in self.visible_rows:
            card = InventoryMedicineCard(
                medicine,
                medicine["medicine_id"] in expiring_ids,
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
        self.refresh_batches()

    def _select_medicine(self, medicine_id):
        self.selected_id = medicine_id
        for item_id, card in self.medicine_cards.items():
            card.set_selected(item_id == medicine_id)
        self.refresh_batches()

    def refresh_batches(self, *_):
        selected = next(
            (item for item in self.visible_rows if item["medicine_id"] == self.selected_id),
            None,
        )
        batches = selected["batches"] if selected else []
        self.batch_selector.blockSignals(True)
        self.batch_selector.clear()
        for index, batch in enumerate(batches):
            self.batch_selector.addItem(
                f'{batch["batch_number"]}  ·  Batch #{index + 1:02d}',
                dict(batch),
            )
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
                expiry_date = date.fromisoformat(str(batch["expiry_date"])[:10])
            except ValueError:
                expiry_date = None
                expiry_detail = f"Invalid expiry date: {batch['expiry_date']}"
            if expiry_date:
                days_remaining = (expiry_date - date.today()).days
                if days_remaining < 0:
                    expiry_detail = f"Expired {abs(days_remaining)} days ago"
                elif days_remaining <= 30:
                    expiry_detail = f"Expiring soon · {days_remaining} days remaining"
                else:
                    expiry_detail = f"Safe · {days_remaining} days remaining"
            medicine = next(
                item for item in self.rows
                if item["medicine_id"] == batch["medicine_id"]
            )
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

    def add_medicine(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Add medicine")
        dialog.resize(520, 680)
        dialog_layout = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        form_content = QWidget()
        form = QFormLayout(form_content)
        scroll.setWidget(form_content)
        dialog_layout.addWidget(scroll)
        name, category, manufacturer, description = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        unit_name = QLineEdit("tablet")
        pack_name = QLineEdit("sheet")
        units_per_pack = QSpinBox(); units_per_pack.setRange(1, 1_000_000); units_per_pack.setValue(15)
        minimum = QSpinBox(); minimum.setMaximum(1_000_000)
        minimum.setSuffix(" tablets / units")
        form.addRow("Name", name); form.addRow("Category", category)
        form.addRow("Manufacturer", manufacturer); form.addRow("Description", description)
        form.addRow("Smallest inventory unit (singular)", unit_name)
        form.addRow("Pack name (singular)", pack_name)
        form.addRow("Units in each pack", units_per_pack)
        form.addRow("Minimum stock", minimum)

        add_initial_batch = QCheckBox("Add opening batch, price, and quantity now")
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

        for widget in (add_initial_batch, unit_name, pack_name, units_per_pack,
                       package_quantity, loose_quantity):
            signal = getattr(widget, "toggled", None) if widget is add_initial_batch else None
            if signal is not None:
                signal.connect(update_initial_batch_fields)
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
                    )
                self.refresh()
                QMessageBox.information(
                    self, "MediStock",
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
        description = QLineEdit(medicine["description"] or "")
        unit_name = QLineEdit(medicine["unit_name"])
        pack_name = QLineEdit(medicine["pack_name"])
        units_per_pack = QSpinBox(); units_per_pack.setRange(1, 1_000_000)
        units_per_pack.setValue(medicine["units_per_pack"])
        minimum = QSpinBox(); minimum.setMaximum(1_000_000); minimum.setValue(medicine["minimum_stock"])
        form.addRow("Name", name); form.addRow("Category", category)
        form.addRow("Manufacturer", manufacturer); form.addRow("Description", description)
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
                    description=description.text() or None,
                    unit_name=unit_name.text().strip(),
                    pack_name=pack_name.text().strip(),
                    units_per_pack=units_per_pack.value(),
                    minimum_stock=minimum.value(),
                )
                self.refresh()
                QMessageBox.information(self, "MediStock", "Medicine updated.")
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
                QMessageBox.information(self, "MediStock", "Medicine deactivated.")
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
            index = medicine.findData(selected_id)
            if index >= 0:
                medicine.setCurrentIndex(index)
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
            package_quantity.setSuffix(f" {pack_name}s")
            loose_quantity.setSuffix(f" {unit_name}s")
            price_basis.clear()
            price_basis.addItem(f"Price per {unit_name}", "unit")
            price_basis.addItem(f"Price per {pack_name}", "pack")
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
                QMessageBox.information(self, "MediStock", "Batch added / stock restocked.")
            except Exception as error:
                self.error(self, error)


class SalesPage(BasePage):
    inventory_requested = pyqtSignal()

    def __init__(self):
        super().__init__("Sales", "Add quantities by tablet or pack. Stock is deducted atomically.")
        self.sales = SalesService(); self.batches = BatchRepository(); self.customers = CustomerRepository()
        self.cart = []
        entry_panel, entry_layout = self.panel(
            "Build an order", "Choose an available batch and enter the quantity to add."
        )
        controls = QGridLayout()
        controls.setHorizontalSpacing(10)
        controls.setVerticalSpacing(8)
        self.batch = QComboBox(); self.quantity = QSpinBox(); self.quantity.setRange(1, 1_000_000)
        self.batch.setMinimumWidth(0)
        self.batch.setMinimumContentsLength(14)
        self.batch.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.batch.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.quantity_label = QLabel("Quantity")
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
        quantity_label = QLabel("Quantity")
        quantity_label.setObjectName("helperText")
        controls.addWidget(batch_label, 0, 0)
        controls.addWidget(quantity_label, 0, 1, 1, 2)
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
        self.layout.addWidget(entry_panel)

        cart_panel, cart_layout = self.panel(
            "Current order", "Review or adjust line items before checkout."
        )
        self.grid = self.table(
            ["Medicine", "Batch", "Quantity", "Unit price", "Line total"],
            cart_layout,
        )
        cart_actions = QHBoxLayout()
        edit_quantity = QPushButton("Edit quantity")
        edit_quantity.setObjectName("secondaryAction")
        edit_quantity.clicked.connect(self.edit_quantity)
        remove = QPushButton("Remove item")
        remove.setObjectName("secondaryAction")
        remove.clicked.connect(self.remove_item)
        cart_actions.addStretch()
        cart_actions.addWidget(edit_quantity)
        cart_actions.addWidget(remove)
        cart_layout.addLayout(cart_actions)
        self.layout.addWidget(cart_panel, 1)

        checkout_panel, checkout_layout = self.panel(
            "Payment & checkout", "Select the payment method and customer for this sale."
        )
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
        self.total_label = QLabel("Sale total: ₹ 0.00")
        self.total_label.setObjectName("salesTotal")
        checkout_footer = QHBoxLayout()
        checkout_footer.addWidget(self.total_label, 1)
        checkout_footer.addWidget(finish)
        checkout_layout.addLayout(checkout_footer)
        self.layout.addWidget(checkout_panel)
        self.refresh_sources()
        self.update_payment_controls("cash")

    def refresh_sources(self):
        self.batch.clear()
        available_batches = [
            batch for batch in self.batches.get_all_batches()
            if batch["quantity"] > 0 and str(batch["expiry_date"]) >= date.today().isoformat()
        ]
        for batch in available_batches:
            stock_label = _quantity_label(
                batch["quantity"], batch["unit_name"], batch["pack_name"],
                batch["units_per_pack"],
            )
            self.batch.addItem(
                f'{batch["medicine_name"]} • {batch["batch_number"]} • {stock_label} • '
                f'₹{float(batch["selling_price"]):.2f}/{batch["unit_name"]}',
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
            self.stock_notice.clear()
            self.add_stock_button.setVisible(False)
        self.add_to_cart_button.setEnabled(bool(available_batches))
        self.customer.clear(); self.customer.addItem("No customer", None)
        for customer in self.customers.get_all_customers():
            self.customer.addItem(customer["customer_name"], customer["customer_id"])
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

    def refresh_cart(self):
        total = 0.0
        self.grid.setRowCount(len(self.cart))
        for r, entry in enumerate(self.cart):
            batch = entry["batch"]; values = (batch["medicine_name"], batch["batch_number"], entry["quantity"],
                f'₹ {float(batch["selling_price"]):.2f} / {batch["unit_name"]}',
                f'₹ {float(batch["selling_price"]) * entry["quantity"]:.2f}')
            values = (
                values[0], values[1],
                _quantity_label(entry["quantity"], batch["unit_name"], batch["pack_name"], batch["units_per_pack"]),
                values[3], values[4],
            )
            for c, value in enumerate(values): self.grid.setItem(r, c, _item(value))
            total += float(batch["selling_price"]) * entry["quantity"]
        self.total_label.setText(f"Sale total: ₹ {total:.2f}")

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
            QMessageBox.information(self, "MediStock", f'Sale #{result["sale_id"]} saved: ₹ {result["total_amount"]:.2f}')
            self.cart.clear(); self.grid.setRowCount(0); self.refresh_sources()
        except Exception as error:
            self.error(self, error)


class CustomerPage(BasePage):
    def __init__(self):
        super().__init__("Customers", "Manage customer details and lookup records.")
        self.customers = CustomerRepository()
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
        self.layout.addLayout(metric_row)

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
        refresh = QPushButton("Refresh")
        refresh.setObjectName("secondaryAction")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(self.search, 1)
        controls.addWidget(add); controls.addWidget(edit); controls.addWidget(refresh)
        toolbar_layout.addLayout(controls)
        self.layout.addWidget(toolbar_panel)
        table_panel, table_layout = self.panel("Customer records")
        self.grid = self.table(
            ["ID", "Name", "Phone", "Email", "Address"], table_layout
        )
        self.layout.addWidget(table_panel, 1)
        self.rows = []
        self.refresh()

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
            QMessageBox.information(self, "MediStock", "Customer saved.")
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
            QMessageBox.information(self, "MediStock", "Customer updated.")
        except Exception as error:
            self.error(self, error)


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
            filtered = []
            for credit in self.rows:
                customer = customers.get_customer_by_id(credit["customer_id"])
                name = customer["customer_name"] if customer else "—"
                if status != "All" and credit["status"] != status:
                    continue
                if query and query not in name.lower():
                    continue
                filtered.append((credit, customer, name))
            self.rows = [credit for credit, _, _ in filtered]
            self.grid.setRowCount(len(filtered))
            for r, (credit, customer, name) in enumerate(filtered):
                values = (credit["credit_id"], customer["customer_name"] if customer else "—", f'₹ {credit["total_amount"]:.2f}',
                    f'₹ {credit["paid_amount"]:.2f}', f'₹ {credit["pending_amount"]:.2f}', credit["due_date"], credit["status"])
                for c, value in enumerate(values): self.grid.setItem(r, c, _item(value))
        except Exception as error:
            self.error(self, error)

    def record_payment(self):
        selected = self.grid.currentRow()
        if selected < 0: return self.error(self, "Select a credit record first.")
        credit = self.rows[selected]
        dialog = QDialog(self); dialog.setWindowTitle("Record payment"); form = QFormLayout(dialog)
        pending = QLabel(f'₹ {float(credit["pending_amount"]):.2f}')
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
                QMessageBox.information(self, "MediStock", "Payment recorded.")
                self.refresh()
            except Exception as error:
                self.error(self, error)


class AnalyticsPage(BasePage):
    def __init__(self):
        super().__init__("Analytics", "Live inventory, sales, credit and expiry indicators.")
        self.inventory = InventoryService()
        self.sales = SalesService()
        self.credits = CreditService()
        self.expiry = ExpiryService()

        overview_panel, overview_layout = self.panel(
            "Business overview", "Current indicators calculated from your live records."
        )
        controls = QHBoxLayout()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setObjectName("analyticsSummary")
        controls.addWidget(self.summary, 1)
        refresh_button = QPushButton("Refresh analytics")
        refresh_button.setObjectName("secondaryAction")
        refresh_button.clicked.connect(self.refresh)
        controls.addWidget(refresh_button)
        overview_layout.addLayout(controls)
        self.layout.addWidget(overview_panel)

        self.metric_grid = QGridLayout()
        self.metric_grid.setHorizontalSpacing(10)
        self.metric_grid.setVerticalSpacing(10)
        self.metric_cards = []
        self.layout.addLayout(self.metric_grid, 1)
        self.refresh()

    def refresh(self):
        try:
            inventory = summarize_inventory(self.inventory)
            sales = summarize_sales(self.sales)
            profit = calculate_profit_summary(self.sales)
            credit = self.credits.get_credit_summary()
            expiry = self.expiry.get_expiry_summary()
            currency = _currency_prefix()
            metrics = [
                ("Medicines", f'{inventory["medicine_count"]}'),
                ("Available units", f'{inventory["available_units"]:,}'),
                ("Low / out of stock", f'{inventory["low_stock_count"]} / {inventory["out_of_stock_count"]}'),
                ("Revenue", f'{currency}{sales["revenue"]:,.2f}'),
                ("Profit", f'{currency}{profit["profit"]:,.2f}'),
                ("Profit margin", f'{profit["profit_margin"]:.1f}%'),
                ("Cash / credit sales", f'{currency}{sales["cash_sales"]:,.2f} / {currency}{sales["credit_sales"]:,.2f}'),
                ("Outstanding credit", f'{currency}{credit["total_pending"]:,.2f}'),
                ("Expiring within 30 days", f'{expiry["expiring_count"]}'),
                ("Expired batches", f'{expiry["expired_count"]}'),
            ]
            self.summary.setText(
                f'{sales["sale_count"]} recorded sales  •  '
                f'{credit["overdue_records"]} overdue credit accounts'
            )
            for card in self.metric_cards:
                self.metric_grid.removeWidget(card)
                card.deleteLater()
            self.metric_cards.clear()

            for index, (title, value) in enumerate(metrics):
                card = QFrame()
                card.setObjectName("pageMetricCard")
                card.setProperty(
                    "metricAccent",
                    ("mint", "blue", "amber", "coral")[index % 4],
                )
                card_layout = QVBoxLayout(card)
                card_layout.setContentsMargins(14, 12, 14, 11)
                card_layout.setSpacing(5)

                title_label = QLabel(title)
                title_label.setObjectName("pageMetricTitle")
                value_label = QLabel(value)
                value_label.setObjectName("pageMetricValue")
                value_label.setWordWrap(True)
                card_layout.addWidget(title_label)
                card_layout.addWidget(value_label)
                self.metric_grid.addWidget(card, index // 2, index % 2)
                self.metric_cards.append(card)
        except Exception as error:
            self.error(self, error)


class ReportsPage(BasePage):
    def __init__(self):
        super().__init__("Reports", "Expiry and restock recommendations generated from live data.")
        self.expiry = ExpiryService()
        self.restock = RestockService()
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
            "Inventory findings", "Review issues and export a copy for follow-up."
        )
        controls = QHBoxLayout()
        self.generate_button = QPushButton("Generate Report")
        self.generate_button.setObjectName("secondaryAction")
        self.generate_button.clicked.connect(self.refresh)
        csv_button = QPushButton("Generate CSV")
        csv_button.setObjectName("secondaryAction")
        csv_button.clicked.connect(self.export_csv)
        pdf_button = QPushButton("Generate PDF")
        pdf_button.setObjectName("primaryAction")
        pdf_button.clicked.connect(self.export_pdf)
        controls.addStretch()
        controls.addWidget(self.generate_button)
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
            rows = []
            for batch in self.expiry.get_expired_batches():
                rows.append((
                    "Expired",
                    batch["medicine_name"],
                    f'Batch {batch["batch_number"]} expired {batch["expiry_date"]}',
                    "Remove / review",
                ))
            for batch in self.expiry.get_expiring_batches():
                rows.append((
                    "Expiring",
                    batch["medicine_name"],
                    f'Batch {batch["batch_number"]} expires {batch["expiry_date"]}',
                    "Prioritise sale",
                ))
            for item in self.restock.get_restock_recommendations():
                rows.append((
                    "Restock",
                    item["medicine_name"],
                    f'{item["available_stock"]} available; minimum {item["minimum_stock"]}',
                    f'Order {item["recommended_quantity"]}',
                ))
            self.report_rows = rows
            self.grid.setRowCount(len(rows))
            for row_index, row in enumerate(rows):
                for column, value in enumerate(row):
                    self.grid.setItem(row_index, column, _item(value))
            counts = {category: sum(row[0] == category for row in rows)
                      for category in ("Expired", "Expiring", "Restock")}
            for key, label in (
                ("expired", "Expired"),
                ("expiring", "Expiring"),
                ("restock", "Restock"),
            ):
                value, detail = self.report_metrics[key]
                value.setText(str(counts[label]))
                detail.setText(
                    "Needs immediate review" if key == "expired"
                    else "Generated from current stock data"
                )
            if rows:
                self.summary.setText(
                    f'Report generated: {len(rows)} findings  •  '
                    f'{counts["Expired"]} expired  •  {counts["Expiring"]} expiring  •  '
                    f'{counts["Restock"]} restock recommendations'
                )
            else:
                self.summary.setText(
                    "Report generated: no expiry or restock alerts found. "
                    "CSV and PDF exports are available."
                )
            return True
        except Exception as error:
            self.error(self, error)
        self.report_rows = []
        self.grid.setRowCount(0)
        self.summary.setText("Report generation failed. Fix the issue and try again.")
        return False

    def export_csv(self):
        if not self.refresh():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "medistock_report.csv", "CSV Files (*.csv)")
        if path:
            try:
                if not path.lower().endswith(".csv"):
                    path += ".csv"
                export_rows(path, self.headers, self.report_rows)
                QMessageBox.information(self, "MediStock", "CSV report exported.")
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
                export_table(path, "MediStock Inventory Report", self.headers, self.report_rows)
                QMessageBox.information(self, "MediStock", "PDF report exported.")
            except Exception as error:
                self.error(self, error)


class SettingsPage(BasePage):
    def __init__(self):
        super().__init__("Settings", "Personalize appearance and application preferences.")
        settings = load_settings()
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
        self.notifications = QCheckBox("Enable inventory alerts")
        self.notifications.setChecked(settings.get("notifications_enabled", True))
        operations_form.addRow("Currency", self.currency)
        operations_form.addRow("Low-stock limit", self.low_stock)
        operations_form.addRow("Expiry warning (days)", self.expiry)
        operations_form.addRow("Notifications", self.notifications)
        operations_layout.addLayout(operations_form)
        self.layout.addWidget(appearance_panel)
        self.layout.addWidget(operations_panel)
        footer = QHBoxLayout()
        footer.addStretch()
        save = QPushButton("Save settings")
        save.setObjectName("primaryAction")
        save.clicked.connect(self.save)
        footer.addWidget(save)
        self.layout.addLayout(footer)
        self.layout.addStretch(1)
        self.theme.currentIndexChanged.connect(self.preview_appearance)
        self.accent.currentIndexChanged.connect(self.preview_appearance)
        self.density.currentIndexChanged.connect(self.preview_appearance)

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
        background = window.centralWidget() if hasattr(window, "centralWidget") else None
        if background is not None:
            background.update()

    def save(self):
        settings = get_default_settings()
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
            QMessageBox.information(self, "MediStock", "Settings saved.")
        else:
            self.error(self, "Settings could not be saved.")
