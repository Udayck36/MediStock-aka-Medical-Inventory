"""Product Movement Analytics UI (Fast / Moderate / Slow-Moving Medicines)."""

from PyQt5.QtCore import QDate, QThread, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from analytics.chart_manager import (
    BarChartWidget,
    DonutChartWidget,
    MultiSeriesLineChartWidget,
)
from analytics.product_movement_analytics import (
    STATUS_FAST,
    STATUS_MODERATE,
    STATUS_NO_SALES,
    STATUS_SLOW,
    analyze_product_movement,
)
from config.settings import load_settings, save_settings
from ui.components.animations import InteractiveCard


def _make_kpi_card(title, value="0", detail="", accent="mint"):
    card = InteractiveCard(corner_radius=14)
    card.setObjectName("pageMetricCard")
    card.setMinimumHeight(96)
    card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
    card.setProperty("metricAccent", accent)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 11, 14, 11)
    layout.setSpacing(4)
    t_lbl = QLabel(title.upper())
    t_lbl.setObjectName("pageMetricTitle")
    t_lbl.setWordWrap(True)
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


def _numeric_cell(display_text, sort_key):
    item = _SortableItem(display_text)
    item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
    item.setData(Qt.UserRole, sort_key)
    return item


class _SortableItem(QTableWidgetItem):
    """QTableWidgetItem sorting numerically when Qt.UserRole holds a number."""

    def __lt__(self, other):
        a = self.data(Qt.UserRole)
        b = other.data(Qt.UserRole) if other is not None else None
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        return super().__lt__(other)


def _plain_cell(value):
    item = _SortableItem(str(value if value is not None else "—"))
    item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
    return item


def _compact_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.setFocusPolicy(Qt.NoFocus)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(34)
    header = table.horizontalHeader()
    header.setMinimumSectionSize(58)
    header.setSectionResizeMode(QHeaderView.Interactive)
    header.setStretchLastSection(True)
    table.setColumnWidth(0, 150)
    for col_i in range(1, len(headers) - 1):
        table.setColumnWidth(col_i, 66)
    table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)
    table.setMinimumHeight(155)
    return table


class _MovementWorker(QThread):
    completed = pyqtSignal(int, dict)
    failed = pyqtSignal(int, str)

    def __init__(self, req_id, kwargs, parent=None):
        super().__init__(parent)
        self.req_id = req_id
        self.kwargs = dict(kwargs)

    def run(self):
        try:
            data = analyze_product_movement(**self.kwargs)
            self.completed.emit(self.req_id, data)
        except Exception as error:
            self.failed.emit(self.req_id, str(error))


class ProductMovementPanel(QWidget):
    """Dedicated analytics sub-page for Fast / Moderate / Slow-Moving medicines."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._last_data = None
        self._req_id = 0
        self._worker = None
        settings = load_settings()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(12)

        # ---- Controls & Thresholds Panel ----
        controls_card = InteractiveCard(corner_radius=14)
        controls_card.setObjectName("workspacePanel")
        c_layout = QVBoxLayout(controls_card)
        c_layout.setContentsMargins(16, 12, 16, 12)
        c_layout.setSpacing(9)

        self._row1_grid = QGridLayout()
        self._row1_grid.setHorizontalSpacing(8)
        self._row1_grid.setVerticalSpacing(6)
        self._period_lbl = QLabel("Period:")
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Last 7 days", "7d")
        self.preset_combo.addItem("Last 30 days", "30d")
        self.preset_combo.addItem("Last 90 days", "90d")
        self.preset_combo.addItem("Last 6 months", "180d")
        self.preset_combo.addItem("Custom range", "custom")
        self.preset_combo.setCurrentIndex(1)
        self.preset_combo.setMinimumContentsLength(10)
        self.preset_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)

        self._period_box = QWidget()
        pb_layout = QHBoxLayout(self._period_box)
        pb_layout.setContentsMargins(0, 0, 0, 0)
        pb_layout.setSpacing(6)
        self.start_date = QDateEdit(QDate.currentDate().addDays(-29))
        self.start_date.setCalendarPopup(True)
        self.start_date.setDisplayFormat("yyyy-MM-dd")
        self.start_date.setVisible(False)
        self.to_lbl = QLabel("to")
        self.to_lbl.setVisible(False)
        self.end_date = QDateEdit(QDate.currentDate())
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("yyyy-MM-dd")
        self.end_date.setVisible(False)

        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setObjectName("primaryAction")
        self.apply_btn.setCursor(Qt.PointingHandCursor)
        self.apply_btn.clicked.connect(self.refresh)

        for wg in (self._period_lbl, self.preset_combo, self.start_date, self.to_lbl, self.end_date, self.apply_btn):
            pb_layout.addWidget(wg)

        self.status_lbl = QLabel("Ready")
        self.status_lbl.setObjectName("helperText")
        self.status_lbl.setWordWrap(True)
        c_layout.addLayout(self._row1_grid)

        self._row2_grid = QGridLayout()
        self._row2_grid.setHorizontalSpacing(8)
        self._row2_grid.setVerticalSpacing(6)

        def _pair(label_text, widget):
            box = QWidget()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(5)
            lbl = QLabel(label_text)
            lbl.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            bl.addWidget(lbl)
            bl.addWidget(widget)
            return box

        self.fast_spin = QDoubleSpinBox()
        self.fast_spin.setRange(0.05, 10000.0)
        self.fast_spin.setDecimals(2)
        self.fast_spin.setMaximumWidth(86)
        self.fast_spin.setValue(float(settings.get("movement_fast_threshold", 2.0)))

        self.mod_spin = QDoubleSpinBox()
        self.mod_spin.setRange(0.01, 9999.0)
        self.mod_spin.setDecimals(2)
        self.mod_spin.setMaximumWidth(86)
        self.mod_spin.setValue(float(settings.get("movement_moderate_threshold", 0.5)))

        self.cover_spin = QSpinBox()
        self.cover_spin.setRange(1, 365)
        self.cover_spin.setMaximumWidth(74)
        self.cover_spin.setValue(int(settings.get("movement_replenish_days", 14)))

        self._fast_pair = _pair("Fast ≥ (u/d):", self.fast_spin)
        self._mod_pair = _pair("Mod ≥ (u/d):", self.mod_spin)
        self._cover_pair = _pair("Cover ≤ (d):", self.cover_spin)

        self.save_th_btn = QPushButton("Save")
        self.save_th_btn.setObjectName("secondaryAction")
        self.save_th_btn.setCursor(Qt.PointingHandCursor)
        self.save_th_btn.setToolTip("Save classification thresholds to settings")
        self.save_th_btn.clicked.connect(self.save_thresholds)
        c_layout.addLayout(self._row2_grid)
        layout.addWidget(controls_card)

        # ---- KPI Row (responsive: 4 cols wide, 2x2 narrow) ----
        self.kpi_grid = QGridLayout()
        self.kpi_grid.setSpacing(10)
        self.kpis = {}
        self._kpi_cards = []
        for key, title, accent in (
            ("fast", "Fast-Moving", "mint"),
            ("moderate", "Moderate-Moving", "blue"),
            ("slow", "Slow-Moving", "amber"),
            ("units", "Total Units Sold", "coral"),
        ):
            card, val_lbl, det_lbl = _make_kpi_card(title, "0", "", accent)
            self.kpis[key] = (val_lbl, det_lbl)
            self._kpi_cards.append(card)
        layout.addLayout(self.kpi_grid)

        self.summary_banner = QLabel("Calculated strictly from actual sales records. Suggestions are advisory only.")
        self.summary_banner.setObjectName("analyticsSummary")
        self.summary_banner.setWordWrap(True)
        layout.addWidget(self.summary_banner)

        # ---- Charts Grid (responsive: 2 cols wide, 1 col stacked narrow) ----
        self.charts_grid = QGridLayout()
        self.charts_grid.setSpacing(12)

        dist_card = InteractiveCard(corner_radius=14)
        dist_card.setObjectName("workspacePanel")
        dist_card.setMinimumHeight(268)
        dist_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        d_layout = QVBoxLayout(dist_card)
        d_layout.setContentsMargins(16, 14, 16, 14)
        d_title = QLabel("Movement Distribution")
        d_title.setObjectName("panelTitle")
        d_layout.addWidget(d_title)
        self.dist_chart = DonutChartWidget(
            center_label="MEDICINES",
            empty_text="No active medicines found.",
        )
        d_layout.addWidget(self.dist_chart, 1)

        top_card = InteractiveCard(corner_radius=14)
        top_card.setObjectName("workspacePanel")
        top_card.setMinimumHeight(268)
        top_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        tp_layout = QVBoxLayout(top_card)
        tp_layout.setContentsMargins(16, 14, 16, 14)
        tp_title = QLabel("Top 10 Selling Medicines")
        tp_title.setObjectName("panelTitle")
        tp_layout.addWidget(tp_title)
        self.top_chart = BarChartWidget(
            orientation="horizontal",
            value_suffix=" u",
            empty_text="No sales recorded in the selected period.",
        )
        self.top_chart.setMinimumHeight(220)
        tp_layout.addWidget(self.top_chart, 1)

        trend_card = InteractiveCard(corner_radius=14)
        trend_card.setObjectName("workspacePanel")
        trend_card.setMinimumHeight(260)
        trend_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        tr_layout = QVBoxLayout(trend_card)
        tr_layout.setContentsMargins(16, 14, 16, 14)
        tr_title = QLabel("Sales & Movement Trend")
        tr_title.setObjectName("panelTitle")
        tr_layout.addWidget(tr_title)
        self.trend_chart = MultiSeriesLineChartWidget(
            empty_text="No sales trend data in this period.",
        )
        tr_layout.addWidget(self.trend_chart, 1)

        cov_card = InteractiveCard(corner_radius=14)
        cov_card.setObjectName("workspacePanel")
        cov_card.setMinimumHeight(260)
        cov_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        cv_layout = QVBoxLayout(cov_card)
        cv_layout.setContentsMargins(16, 14, 16, 14)
        cv_title = QLabel("Lowest Stock Coverage (Days)")
        cv_title.setObjectName("panelTitle")
        cv_layout.addWidget(cv_title)
        self.coverage_chart = BarChartWidget(
            orientation="horizontal",
            value_suffix=" d",
            empty_text="Insufficient sales data for coverage estimates.",
        )
        self.coverage_chart.setMinimumHeight(210)
        cv_layout.addWidget(self.coverage_chart, 1)

        self._chart_cards = [dist_card, top_card, trend_card, cov_card]
        layout.addLayout(self.charts_grid)

        # ---- Insights Lists (responsive: 3 cols very wide, stacked narrow) ----
        self.insights_grid = QGridLayout()
        self.insights_grid.setSpacing(12)

        slow_box = InteractiveCard(corner_radius=14)
        slow_box.setObjectName("workspacePanel")
        slow_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        sl_layout = QVBoxLayout(slow_box)
        sl_layout.setContentsMargins(14, 12, 14, 12)
        sl_title = QLabel("Top 10 Slow-Moving")
        sl_title.setObjectName("panelTitle")
        sl_layout.addWidget(sl_title)
        self.slow_table = _compact_table(["Medicine", "Units", "Vel/d", "Stock"])
        sl_layout.addWidget(self.slow_table)

        inc_box = InteractiveCard(corner_radius=14)
        inc_box.setObjectName("workspacePanel")
        inc_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        in_layout = QVBoxLayout(inc_box)
        in_layout.setContentsMargins(14, 12, 14, 12)
        in_title = QLabel("Increasing Sales Trend")
        in_title.setObjectName("panelTitle")
        in_layout.addWidget(in_title)
        self.inc_table = _compact_table(["Medicine", "Sold", "Prev", "Delta"])
        in_layout.addWidget(self.inc_table)

        dec_box = InteractiveCard(corner_radius=14)
        dec_box.setObjectName("workspacePanel")
        dec_box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        dc_layout = QVBoxLayout(dec_box)
        dc_layout.setContentsMargins(14, 12, 14, 12)
        dc_title = QLabel("Declining Sales Trend")
        dc_title.setObjectName("panelTitle")
        dc_layout.addWidget(dc_title)
        self.dec_table = _compact_table(["Medicine", "Sold", "Prev", "Delta"])
        dc_layout.addWidget(self.dec_table)

        self._insight_cards = [slow_box, inc_box, dec_box]
        layout.addLayout(self.insights_grid)

        # ---- Main Sortable & Searchable Product Movement Table ----
        table_card = InteractiveCard(corner_radius=14)
        table_card.setObjectName("workspacePanel")
        tb_layout = QVBoxLayout(table_card)
        tb_layout.setContentsMargins(16, 14, 16, 14)
        tb_layout.setSpacing(8)

        self._tb_head_grid = QGridLayout()
        self._tb_head_grid.setHorizontalSpacing(8)
        self._tb_head_grid.setVerticalSpacing(6)
        self._tb_title = QLabel("Product Movement Table")
        self._tb_title.setObjectName("panelTitle")
        self._tb_filters_box = QWidget()
        tf_layout = QHBoxLayout(self._tb_filters_box)
        tf_layout.setContentsMargins(0, 0, 0, 0)
        tf_layout.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setMinimumWidth(140)
        self.search_input.setPlaceholderText("Search medicine or category…")
        self.search_input.textChanged.connect(self._render_main_table)
        self.status_filter = QComboBox()
        self.status_filter.addItems([
            "All Statuses",
            STATUS_FAST,
            STATUS_MODERATE,
            STATUS_SLOW,
            STATUS_NO_SALES,
        ])
        self.status_filter.setMinimumContentsLength(10)
        self.status_filter.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.status_filter.currentIndexChanged.connect(self._render_main_table)
        tf_layout.addWidget(self.search_input, 1)
        tf_layout.addWidget(self.status_filter)
        tb_layout.addLayout(self._tb_head_grid)

        self.main_table = QTableWidget(0, 9)
        self.main_table.setHorizontalHeaderLabels([
            "Medicine Name",
            "Category",
            "Units Sold",
            "Number of Sales",
            "Current Stock",
            "Avg Daily Sales",
            "Movement Status",
            "Est. Stock Days",
            "Replenishment Suggestion",
        ])
        self.main_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.main_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.main_table.setSelectionMode(QTableWidget.SingleSelection)
        self.main_table.setFocusPolicy(Qt.NoFocus)
        self.main_table.setShowGrid(False)
        self.main_table.setAlternatingRowColors(True)
        self.main_table.setSortingEnabled(True)
        self.main_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.main_table.verticalHeader().setVisible(False)
        self.main_table.verticalHeader().setDefaultSectionSize(36)
        m_hdr = self.main_table.horizontalHeader()
        m_hdr.setMinimumSectionSize(76)
        m_hdr.setSectionResizeMode(QHeaderView.Interactive)
        m_hdr.setStretchLastSection(True)
        for col_i, col_w in enumerate((165, 110, 82, 102, 110, 98, 115, 98, 175)):
            self.main_table.setColumnWidth(col_i, col_w)
        self.main_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)
        self.main_table.setMinimumHeight(260)
        tb_layout.addWidget(self.main_table)

        self.empty_label = QLabel("No active medicines found in this workspace yet.")
        self.empty_label.setObjectName("helperText")
        self.empty_label.setAlignment(Qt.AlignCenter)
        tb_layout.addWidget(self.empty_label)
        layout.addWidget(table_card)

        note = QLabel(
            "Advisory only: expired stock is excluded from sellable stock & coverage. "
            "MediStock never automatically purchases or adjusts inventory from these suggestions."
        )
        note.setObjectName("helperText")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self._layout_mode = None
        self._apply_responsive_layout(self.width() or 920)
        self.refresh_sync()

    @staticmethod
    def _clear_grid(grid):
        while grid.count():
            grid.takeAt(0)
        for c in range(4):
            grid.setColumnStretch(c, 0)

    def _apply_responsive_layout(self, width):
        w = max(int(width), 0)
        controls_wide = w >= 920
        kpi_cols = 4 if w >= 860 else 2
        chart_cols = 2 if w >= 820 else 1
        insight_cols = 3 if w >= 1060 else 1
        mode = (controls_wide, kpi_cols, chart_cols, insight_cols)
        if mode == self._layout_mode:
            return
        self._layout_mode = mode

        self._clear_grid(self._row1_grid)
        if controls_wide:
            self._row1_grid.addWidget(self._period_box, 0, 0, alignment=Qt.AlignLeft)
            self._row1_grid.addWidget(self.status_lbl, 0, 1, alignment=Qt.AlignRight | Qt.AlignVCenter)
            self._row1_grid.setColumnStretch(0, 1)
        else:
            self._row1_grid.addWidget(self._period_box, 0, 0, alignment=Qt.AlignLeft)
            self._row1_grid.addWidget(self.status_lbl, 1, 0, alignment=Qt.AlignLeft)
            self._row1_grid.setColumnStretch(0, 1)

        self._clear_grid(self._row2_grid)
        if controls_wide:
            self._row2_grid.addWidget(self._fast_pair, 0, 0, alignment=Qt.AlignLeft)
            self._row2_grid.addWidget(self._mod_pair, 0, 1, alignment=Qt.AlignLeft)
            self._row2_grid.addWidget(self._cover_pair, 0, 2, alignment=Qt.AlignLeft)
            self._row2_grid.addWidget(self.save_th_btn, 0, 3, alignment=Qt.AlignRight)
            self._row2_grid.setColumnStretch(2, 1)
        else:
            self._row2_grid.addWidget(self._fast_pair, 0, 0, alignment=Qt.AlignLeft)
            self._row2_grid.addWidget(self._mod_pair, 0, 1, alignment=Qt.AlignLeft)
            self._row2_grid.addWidget(self._cover_pair, 1, 0, alignment=Qt.AlignLeft)
            self._row2_grid.addWidget(self.save_th_btn, 1, 1, alignment=Qt.AlignRight)
            self._row2_grid.setColumnStretch(0, 1)
            self._row2_grid.setColumnStretch(1, 1)

        self._clear_grid(self._tb_head_grid)
        if controls_wide:
            self._tb_head_grid.addWidget(self._tb_title, 0, 0, alignment=Qt.AlignVCenter | Qt.AlignLeft)
            self._tb_head_grid.addWidget(self._tb_filters_box, 0, 1)
            self._tb_head_grid.setColumnStretch(1, 1)
        else:
            self._tb_head_grid.addWidget(self._tb_title, 0, 0, alignment=Qt.AlignLeft)
            self._tb_head_grid.addWidget(self._tb_filters_box, 1, 0)
            self._tb_head_grid.setColumnStretch(0, 1)

        self._clear_grid(self.kpi_grid)
        for idx, card in enumerate(self._kpi_cards):
            self.kpi_grid.addWidget(card, idx // kpi_cols, idx % kpi_cols)
        for c in range(kpi_cols):
            self.kpi_grid.setColumnStretch(c, 1)

        self._clear_grid(self.charts_grid)
        for idx, card in enumerate(self._chart_cards):
            self.charts_grid.addWidget(card, idx // chart_cols, idx % chart_cols)
        for c in range(chart_cols):
            self.charts_grid.setColumnStretch(c, 1)

        self._clear_grid(self.insights_grid)
        for idx, card in enumerate(self._insight_cards):
            self.insights_grid.addWidget(card, idx // insight_cols, idx % insight_cols)
        for c in range(insight_cols):
            self.insights_grid.setColumnStretch(c, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_responsive_layout(event.size().width())

    def _on_preset_changed(self):
        is_custom = self.preset_combo.currentData() == "custom"
        self.start_date.setVisible(is_custom)
        self.to_lbl.setVisible(is_custom)
        self.end_date.setVisible(is_custom)
        if not is_custom:
            self.refresh()

    def _current_query_kwargs(self):
        preset = self.preset_combo.currentData() or "30d"
        kwargs = {
            "preset": preset,
            "fast_threshold": self.fast_spin.value(),
            "moderate_threshold": self.mod_spin.value(),
            "replenish_days": self.cover_spin.value(),
        }
        if preset == "custom":
            kwargs["start_date"] = self.start_date.date().toString("yyyy-MM-dd")
            kwargs["end_date"] = self.end_date.date().toString("yyyy-MM-dd")
        return kwargs

    def save_thresholds(self):
        if self.fast_spin.value() <= self.mod_spin.value():
            return QMessageBox.warning(
                self,
                "MediStock",
                "Fast-moving threshold must be greater than moderate-moving threshold.",
            )
        settings = load_settings()
        settings["movement_fast_threshold"] = round(float(self.fast_spin.value()), 2)
        settings["movement_moderate_threshold"] = round(float(self.mod_spin.value()), 2)
        settings["movement_replenish_days"] = int(self.cover_spin.value())
        save_settings(settings)
        self.refresh()
        window = self.window()
        if window is not None and hasattr(window, "show_toast"):
            window.show_toast("Movement thresholds saved.", kind="success")

    def refresh_sync(self):
        """Synchronous refresh used at init and in deterministic automated tests."""
        try:
            data = analyze_product_movement(**self._current_query_kwargs())
            self._apply_data(data)
            return True
        except Exception as error:
            self.status_lbl.setText(f"Error: {error}")
            return False

    def refresh(self):
        """Run analytics aggregation in a background thread so the UI never freezes."""
        if QApplication.platformName() == "offscreen":
            return self.refresh_sync()
        try:
            kwargs = self._current_query_kwargs()
        except Exception as error:
            return QMessageBox.warning(self, "MediStock", str(error))
        self._req_id += 1
        req_id = self._req_id
        self.status_lbl.setText("Calculating…")
        self.apply_btn.setEnabled(False)
        worker = _MovementWorker(req_id, kwargs, parent=self)
        worker.completed.connect(self._on_worker_done)
        worker.failed.connect(self._on_worker_failed)
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()
        return True

    def _on_worker_done(self, req_id, data):
        if req_id != self._req_id:
            return
        self.apply_btn.setEnabled(True)
        self._apply_data(data)

    def _on_worker_failed(self, req_id, message):
        if req_id != self._req_id:
            return
        self.apply_btn.setEnabled(True)
        self.status_lbl.setText("Failed")
        QMessageBox.warning(self, "MediStock", message)

    def _apply_data(self, data):
        self._last_data = data
        s = data["summary"]
        th = data["thresholds"]

        self.kpis["fast"][0].setText(f"{s['fast_count']:,}")
        self.kpis["fast"][1].setText(f"≥ {th['fast_threshold']:.2f} units/day")
        self.kpis["moderate"][0].setText(f"{s['moderate_count']:,}")
        self.kpis["moderate"][1].setText(f"{th['moderate_threshold']:.2f}–{th['fast_threshold']:.2f} u/d")
        self.kpis["slow"][0].setText(f"{s['slow_count']:,}")
        self.kpis["slow"][1].setText(f"< {th['moderate_threshold']:.2f} u/d (>0 sold)")
        self.kpis["units"][0].setText(f"{s['total_units_sold']:,}")
        self.kpis["units"][1].setText(f"{s['total_transactions']:,} sale(s)")

        self.summary_banner.setText(
            f"Range: {th['start_date']} to {th['end_date']} ({th['days_in_period']} days)  ·  "
            f"No Sales Data: {s['no_sales_count']}  ·  "
            f"Replenishment Recommended: {s['replenish_recommended_count']}  ·  "
            f"No Current Stock: {s['no_stock_count']}"
        )
        self.status_lbl.setText("Updated")

        self.dist_chart.set_data(
            [
                ("Fast", s["fast_count"], "success"),
                ("Moderate", s["moderate_count"], "info"),
                ("Slow", s["slow_count"], "warning"),
                ("No Sales", s["no_sales_count"], "muted"),
            ],
            center_value=str(s["total_medicines"]),
            center_label="MEDICINES",
        )

        self.top_chart.set_data([
            (item["medicine_name"], item["units_sold"], "accent")
            for item in data["top_selling"]
        ])

        sales_trend = data["sales_trend"]
        mov_trend = data["movement_trend"]
        labels = [p["label"] for p in sales_trend]
        if any(p["units"] > 0 for p in sales_trend):
            self.trend_chart.set_data(
                labels,
                [
                    {"name": "Total Units", "values": [p["units"] for p in sales_trend], "color": "secondary"},
                    {"name": "Fast-Moving", "values": [p["fast"] for p in mov_trend], "color": "success"},
                    {"name": "Slow-Moving", "values": [p["slow"] for p in mov_trend], "color": "warning"},
                ],
            )
        else:
            self.trend_chart.set_data([], [])

        self.coverage_chart.set_data([
            (
                item["medicine_name"],
                item["estimated_stock_days"],
                "danger" if item["estimated_stock_days"] <= th["replenish_days"] else "info",
            )
            for item in data["stock_coverage_items"]
        ])

        # Populate insight tables
        slow_items = data["top_slow_moving"]
        self.slow_table.setRowCount(len(slow_items))
        for r, it in enumerate(slow_items):
            self.slow_table.setItem(r, 0, _plain_cell(it["medicine_name"]))
            self.slow_table.setItem(r, 1, _plain_cell(it["units_sold"]))
            self.slow_table.setItem(r, 2, _plain_cell(f"{it['avg_daily_sales']:.2f}"))
            self.slow_table.setItem(r, 3, _plain_cell(it["current_stock"]))

        inc_items = data["increasing_medicines"][:10]
        self.inc_table.setRowCount(len(inc_items))
        for r, it in enumerate(inc_items):
            self.inc_table.setItem(r, 0, _plain_cell(it["medicine_name"]))
            self.inc_table.setItem(r, 1, _plain_cell(it["units_sold"]))
            self.inc_table.setItem(r, 2, _plain_cell(it["previous_units_sold"]))
            self.inc_table.setItem(r, 3, _plain_cell(f"+{it['trend_delta']}"))

        dec_items = data["declining_medicines"][:10]
        self.dec_table.setRowCount(len(dec_items))
        for r, it in enumerate(dec_items):
            self.dec_table.setItem(r, 0, _plain_cell(it["medicine_name"]))
            self.dec_table.setItem(r, 1, _plain_cell(it["units_sold"]))
            self.dec_table.setItem(r, 2, _plain_cell(it["previous_units_sold"]))
            self.dec_table.setItem(r, 3, _plain_cell(f"{it['trend_delta']}"))

        self._render_main_table()

    def _render_main_table(self):
        if not self._last_data:
            return
        query = self.search_input.text().strip().casefold()
        status_pick = self.status_filter.currentText()
        items = []
        for it in self._last_data["items"]:
            if status_pick != "All Statuses" and it["movement_status"] != status_pick:
                continue
            if query:
                hay = f"{it['medicine_name']} {it['category']}".casefold()
                if query not in hay:
                    continue
            items.append(it)

        self.main_table.setSortingEnabled(False)
        self.main_table.setRowCount(len(items))
        for r, it in enumerate(items):
            cov = it["estimated_stock_days"]
            cov_text = "N/A" if cov is None else f"{cov:,.1f}"
            cov_sort = float("inf") if cov is None else float(cov)
            stock_text = (
                f"{it['current_stock']} (+{it['expired_stock']} exp)"
                if it["expired_stock"] > 0
                else str(it["current_stock"])
            )
            self.main_table.setItem(r, 0, _plain_cell(it["medicine_name"]))
            self.main_table.setItem(r, 1, _plain_cell(it["category"]))
            self.main_table.setItem(r, 2, _numeric_cell(str(it["units_sold"]), it["units_sold"]))
            self.main_table.setItem(r, 3, _numeric_cell(str(it["transaction_count"]), it["transaction_count"]))
            self.main_table.setItem(r, 4, _numeric_cell(stock_text, it["current_stock"]))
            self.main_table.setItem(r, 5, _numeric_cell(f"{it['avg_daily_sales']:.2f}", it["avg_daily_sales_raw"]))
            self.main_table.setItem(r, 6, _plain_cell(it["movement_status"]))
            self.main_table.setItem(r, 7, _numeric_cell(cov_text, cov_sort))
            self.main_table.setItem(r, 8, _plain_cell(it["replenishment_status"]))
        self.main_table.setSortingEnabled(True)
        has_rows = len(items) > 0
        self.main_table.setVisible(has_rows)
        self.empty_label.setVisible(not has_rows)
