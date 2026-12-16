"""Data-backed workspace pages for the MediStock desktop application."""

from datetime import date, timedelta

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
    QCheckBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QDoubleSpinBox, QSpinBox, QTableWidget, QTableWidgetItem,
    QScrollArea, QVBoxLayout, QWidget,
)

from config.settings import (
    format_currency,
    get_currency_prefix,
    get_default_settings,
    load_settings,
    save_settings,
)
from firebase.session_manager import is_logged_in
from services.batch_service import BatchService
from services.customer_service import CustomerService
from services.alert_service import AlertService
from services.credit_service import CreditService
from services.expiry_service import ExpiryService
from services.inventory_service import InventoryService
from services.medicine_service import MedicineService
from services.restock_service import RestockService
from services.sales_service import SalesService
from services.mode_manager import (
    OFFLINE_MODE,
    ONLINE_MODE,
    get_current_mode,
    set_current_mode,
)
from reports.csv_export import export_rows
from reports.pdf_export import export_table
from analytics.inventory_analytics import summarize_inventory
from analytics.sales_analytics import summarize_sales
from analytics.profit_analysis import calculate_profit_summary
from ui.styles import apply_application_theme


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
    return get_currency_prefix()


class BasePage(QWidget):
    def __init__(self, title, subtitle):
        super().__init__()
        self.setObjectName("workspacePage")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(35, 30, 35, 30)
        self.layout.setSpacing(16)
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        description = QLabel(subtitle)
        description.setObjectName("pageSubtitle")
        self.layout.addWidget(heading)
        self.layout.addWidget(description)

    def table(self, headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        self.layout.addWidget(table, 1)
        return table

    @staticmethod
    def error(parent, error):
        QMessageBox.warning(parent, "MediStock", str(error))

class InventoryPage(BasePage):
    def __init__(self):
        super().__init__("Inventory Management", "Live stock, batches, and restock status.")
        self.inventory = InventoryService()
        self.medicines = MedicineService()
        self.batches = BatchService()
        self.rows = []
        controls = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search medicines…")
        self.search.textChanged.connect(self.refresh)
        add_medicine = QPushButton("+ Add medicine")
        add_medicine.clicked.connect(self.add_medicine)
        add_batch = QPushButton("+ Add batch")
        add_batch.clicked.connect(self.add_batch)
        edit_medicine = QPushButton("Edit")
        edit_medicine.clicked.connect(self.edit_medicine)
        deactivate = QPushButton("Deactivate")
        deactivate.clicked.connect(self.deactivate_medicine)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        controls.addWidget(self.search, 1)
        controls.addWidget(add_medicine)
        controls.addWidget(add_batch)
        controls.addWidget(edit_medicine)
        controls.addWidget(deactivate)
        controls.addWidget(refresh)
        self.layout.addLayout(controls)
        self.summary = QLabel()
        self.summary.setObjectName("accentSummary")
        self.layout.addWidget(self.summary)
        self.grid = self.table(["ID", "Medicine", "Available stock", "Total stock", "Minimum", "Status"])
        self.grid.currentCellChanged.connect(self.refresh_batches)
        self.batch_grid = self.table(
            ["Batch", "Expiry", "Quantity", "Purchase / unit", "Selling / unit"]
        )
        self.refresh()

    def refresh(self):
        try:
            query = self.search.text().strip().lower()
            rows = [r for r in self.inventory.get_all_inventory()
                    if query in r["medicine_name"].lower()]
            self.rows = rows
            self.grid.setRowCount(len(rows))
            low = 0
            for index, row in enumerate(rows):
                status = "Out of stock" if row["available_stock"] == 0 else (
                    "Low stock" if row["available_stock"] <= row["minimum_stock"] else "Available")
                low += status != "Available"
                units = row["units_per_pack"]
                values = (
                    row["medicine_id"],
                    row["medicine_name"],
                    _quantity_label(row["available_stock"], row["unit_name"], row["pack_name"], units),
                    _quantity_label(row["total_stock"], row["unit_name"], row["pack_name"], units),
                    _quantity_label(row["minimum_stock"], row["unit_name"], row["pack_name"], units),
                    status,
                )
                for column, value in enumerate(values):
                    self.grid.setItem(index, column, _item(value))
            self.summary.setText(f"{len(rows)} medicines  •  {low} need attention")
            self.refresh_batches()
        except Exception as error:
            self.error(self, error)

    def refresh_batches(self, *_):
        medicine_id = self.selected_medicine_id()
        if medicine_id is None:
            self.batch_grid.setRowCount(0)
            return
        try:
            details = self.inventory.get_medicine_inventory(medicine_id)
            medicine = self.medicines.get_medicine_by_id(medicine_id)
            batches = details["batches"]
            self.batch_grid.setRowCount(len(batches))
            for row_index, batch in enumerate(batches):
                values = (
                    batch["batch_number"],
                    batch["expiry_date"],
                    _quantity_label(
                        batch["quantity"], medicine["unit_name"], medicine["pack_name"],
                        medicine["units_per_pack"],
                    ),
                    f'{format_currency(batch["purchase_price"])} / {medicine["unit_name"]}',
                    f'{format_currency(batch["selling_price"])} / {medicine["unit_name"]}',
                )
                for column, value in enumerate(values):
                    self.batch_grid.setItem(row_index, column, _item(value))
        except Exception as error:
            self.error(self, error)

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
                    self.inventory.add_medicine_with_initial_batch(
                        name.text(),
                        category=category.text() or None,
                        manufacturer=manufacturer.text() or None,
                        description=description.text() or None,
                        minimum_stock=minimum.value(),
                        unit_name=unit_name.text().strip(),
                        pack_name=pack_name.text().strip(),
                        units_per_pack=pack_size,
                        batch_number=batch_number.text(),
                        expiry_date=expiry.date().toString("yyyy-MM-dd"),
                        purchase_price=purchase_unit_price,
                        selling_price=selling_unit_price,
                        quantity=batch_quantity,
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
        row = self.grid.currentRow()
        if row < 0:
            return None
        return int(self.rows[row]["medicine_id"])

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
        self.sales = SalesService()
        self.batches = BatchService()
        self.customers = CustomerService()
        self.cart = []
        controls = QHBoxLayout()
        self.batch = QComboBox(); self.quantity = QSpinBox(); self.quantity.setRange(1, 1_000_000)
        self.quantity_label = QLabel("Quantity")
        self.quantity_basis = QComboBox()
        self.batch.currentIndexChanged.connect(self.update_quantity_label)
        self.quantity_basis.currentIndexChanged.connect(self.update_quantity_label)
        self.add_to_cart_button = QPushButton("Add to cart")
        self.add_to_cart_button.setObjectName("addToCartButton")
        self.add_to_cart_button.clicked.connect(self.add_item)
        self.add_stock_button = QPushButton("Add stock in Inventory")
        self.add_stock_button.clicked.connect(self.inventory_requested.emit)
        edit_quantity = QPushButton("Edit quantity"); edit_quantity.clicked.connect(self.edit_quantity)
        remove = QPushButton("Remove"); remove.clicked.connect(self.remove_item)
        controls.addWidget(QLabel("Medicine / batch"))
        controls.addWidget(self.batch, 1); controls.addWidget(self.quantity_label)
        controls.addWidget(self.quantity); controls.addWidget(self.quantity_basis)
        controls.addWidget(self.add_to_cart_button)
        controls.addWidget(self.add_stock_button)
        controls.addWidget(edit_quantity); controls.addWidget(remove)
        self.layout.addLayout(controls)
        self.stock_notice = QLabel()
        self.stock_notice.setWordWrap(True)
        self.stock_notice.setObjectName("helperText")
        self.layout.addWidget(self.stock_notice)
        self.grid = self.table(["Medicine", "Batch", "Quantity", "Unit price", "Line total"])
        checkout = QHBoxLayout()
        self.payment = QComboBox(); self.payment.addItems(["cash", "credit"])
        self.payment.currentTextChanged.connect(self.update_payment_controls)
        self.customer = QComboBox(); self.due = QDateEdit(date.today()); self.due.setCalendarPopup(True)
        finish = QPushButton("Complete sale"); finish.clicked.connect(self.complete_sale)
        checkout.addWidget(QLabel("Payment")); checkout.addWidget(self.payment)
        checkout.addWidget(QLabel("Customer")); checkout.addWidget(self.customer, 1)
        checkout.addWidget(QLabel("Due")); checkout.addWidget(self.due); checkout.addWidget(finish)
        self.layout.addLayout(checkout)
        self.total_label = QLabel(f"Sale total: {format_currency(0)}")
        self.total_label.setObjectName("salesTotal")
        self.layout.addWidget(self.total_label)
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
                f'{format_currency(batch["selling_price"])}/{batch["unit_name"]}',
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
                f'{format_currency(batch["selling_price"])} / {batch["unit_name"]}',
                format_currency(float(batch["selling_price"]) * entry["quantity"]))
            values = (
                values[0], values[1],
                _quantity_label(entry["quantity"], batch["unit_name"], batch["pack_name"], batch["units_per_pack"]),
                values[3], values[4],
            )
            for c, value in enumerate(values): self.grid.setItem(r, c, _item(value))
            total += float(batch["selling_price"]) * entry["quantity"]
        self.total_label.setText(f"Sale total: {format_currency(total)}")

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
            QMessageBox.information(
                self,
                "MediStock",
                f'Sale #{result["sale_id"]} saved: '
                f'{format_currency(result["total_amount"])}',
            )
            self.cart.clear(); self.grid.setRowCount(0); self.refresh_sources()
        except Exception as error:
            self.error(self, error)


class CustomerPage(BasePage):
    def __init__(self):
        super().__init__("Customers", "Manage customer details and lookup records.")
        self.customers = CustomerService()
        controls = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, phone, or email…")
        self.search.textChanged.connect(self.refresh)
        add = QPushButton("+ Add customer"); add.clicked.connect(self.add_customer)
        edit = QPushButton("Edit"); edit.clicked.connect(self.edit_customer)
        refresh = QPushButton("Refresh"); refresh.clicked.connect(self.refresh)
        controls.addWidget(self.search, 1)
        controls.addWidget(add); controls.addWidget(edit); controls.addWidget(refresh)
        self.layout.addLayout(controls)
        self.grid = self.table(["ID", "Name", "Phone", "Email", "Address"])
        self.rows = []
        self.refresh()

    def refresh(self):
        try:
            query = self.search.text().strip()
            self.rows = self.customers.search_customers(query) if query else self.customers.get_all_customers()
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
        controls = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search customer…")
        self.search.textChanged.connect(self.refresh)
        self.status_filter = QComboBox(); self.status_filter.addItems(["All", "pending", "partial", "paid"])
        self.status_filter.currentTextChanged.connect(self.refresh)
        pay = QPushButton("Record payment"); pay.clicked.connect(self.record_payment)
        refresh = QPushButton("Refresh"); refresh.clicked.connect(self.refresh)
        controls.addWidget(self.search, 1); controls.addWidget(self.status_filter)
        controls.addWidget(pay); controls.addWidget(refresh); self.layout.addLayout(controls)
        self.grid = self.table(["Credit", "Customer", "Total", "Paid", "Pending", "Due", "Status"])
        self.rows = []; self.refresh()

    def refresh(self):
        try:
            self.rows = list(self.credits.get_all_credits())
            status = self.status_filter.currentText()
            query = self.search.text().strip().lower()
            customers = CustomerService()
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
                values = (
                    credit["credit_id"],
                    customer["customer_name"] if customer else "—",
                    format_currency(credit["total_amount"]),
                    format_currency(credit["paid_amount"]),
                    format_currency(credit["pending_amount"]),
                    credit["due_date"],
                    credit["status"],
                )
                for c, value in enumerate(values): self.grid.setItem(r, c, _item(value))
        except Exception as error:
            self.error(self, error)

    def record_payment(self):
        selected = self.grid.currentRow()
        if selected < 0: return self.error(self, "Select a credit record first.")
        credit = self.rows[selected]
        dialog = QDialog(self); dialog.setWindowTitle("Record payment"); form = QFormLayout(dialog)
        pending = QLabel(format_currency(credit["pending_amount"]))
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

        controls = QHBoxLayout()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setObjectName("analyticsSummary")
        controls.addWidget(self.summary, 1)
        refresh_button = QPushButton("Refresh analytics")
        refresh_button.clicked.connect(self.refresh)
        controls.addWidget(refresh_button)
        self.layout.addLayout(controls)

        self.metric_grid = QGridLayout()
        self.metric_grid.setHorizontalSpacing(14)
        self.metric_grid.setVerticalSpacing(14)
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
                card.setObjectName("analyticsMetricCard")
                card_layout = QVBoxLayout(card)
                card_layout.setContentsMargins(16, 13, 16, 13)
                card_layout.setSpacing(6)

                title_label = QLabel(title)
                title_label.setObjectName("analyticsMetricTitle")
                value_label = QLabel(value)
                value_label.setObjectName("analyticsMetricValue")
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
        controls = QHBoxLayout()
        self.generate_button = QPushButton("Generate Report")
        self.generate_button.clicked.connect(self.refresh)
        csv_button = QPushButton("Generate CSV")
        csv_button.clicked.connect(self.export_csv)
        pdf_button = QPushButton("Generate PDF")
        pdf_button.clicked.connect(self.export_pdf)
        controls.addStretch()
        controls.addWidget(self.generate_button)
        controls.addWidget(csv_button)
        controls.addWidget(pdf_button)
        self.layout.addLayout(controls)
        self.summary = QLabel()
        self.summary.setObjectName("reportSummary")
        self.summary.setWordWrap(True)
        self.layout.addWidget(self.summary)
        self.headers = ["Type", "Medicine", "Details", "Action"]
        self.report_rows = []
        self.grid = self.table(self.headers)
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
        super().__init__(
            "Settings",
            "Personalize appearance, data source, and application preferences.",
        )
        settings = load_settings()
        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem("Offline (SQLite)", OFFLINE_MODE)
        self.mode.addItem("Online (Firestore)", ONLINE_MODE)
        self.mode.setCurrentIndex(
            max(0, self.mode.findData(get_current_mode()))
        )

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
        form.addRow("Data mode", self.mode)
        form.addRow("Appearance", self.theme)
        form.addRow("Accent color", self.accent)
        form.addRow("Interface density", self.density)
        form.addRow("Currency", self.currency)
        form.addRow("Default low-stock threshold", self.low_stock)
        form.addRow("Expiry warning days", self.expiry)
        form.addRow("Notifications", self.notifications)
        appearance_help = QLabel("Appearance previews as you change it. Save settings to keep your choices.")
        appearance_help.setWordWrap(True)
        appearance_help.setObjectName("pageSubtitle")
        self.layout.addLayout(form)
        self.layout.addWidget(appearance_help)
        save = QPushButton("Save settings")
        save.clicked.connect(self.save)
        self.layout.addWidget(save)
        switch_mode = QPushButton("Apply data mode")
        switch_mode.clicked.connect(self.switch_mode)
        self.layout.addWidget(switch_mode)
        self.layout.addStretch()
        self.theme.currentIndexChanged.connect(self.preview_appearance)
        self.accent.currentIndexChanged.connect(self.preview_appearance)
        self.density.currentIndexChanged.connect(self.preview_appearance)

    def switch_mode(self):
        target_mode = self.mode.currentData()
        current_mode = get_current_mode()

        if target_mode == current_mode:
            return

        try:
            if target_mode == ONLINE_MODE and not is_logged_in():
                from firebase.google_auth_service import GoogleAuthService

                GoogleAuthService().sign_in()

            set_current_mode(target_mode)
        except Exception as error:
            self.mode.setCurrentIndex(
                max(0, self.mode.findData(current_mode))
            )
            self.error(self, error)
            return

        QMessageBox.information(
            self,
            "MediStock",
            f"Data mode switched to {target_mode}.",
        )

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
