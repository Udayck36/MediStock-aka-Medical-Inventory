"""Theme-aware Customer Feedback & Satisfaction Management UI panels."""

from PyQt5.QtCore import QDate, QDateTime, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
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
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from analytics.chart_manager import BarChartWidget, DonutChartWidget, get_active_palette
from services.feedback_service import FeedbackService
from ui.components.animations import InteractiveCard


def _notify(widget, message, kind="success"):
    window = widget.window() if widget is not None else None
    if window is not None and hasattr(window, "show_toast"):
        window.show_toast(message, kind=kind)


def _cell(value, sort_value=None):
    item = QTableWidgetItem(str(value if value is not None else "—"))
    item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
    if sort_value is not None:
        item.setData(Qt.UserRole, sort_value)
    return item


def _stars_text(rating):
    r = max(0, min(5, int(rating or 0)))
    return ("★" * r) + ("☆" * (5 - r))


def _make_metric_card(title, value="0", detail="", accent="mint"):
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


class StarRatingWidget(QWidget):
    """Interactive 1-5 star selector styled strictly via active MediStock palette."""

    rating_changed = pyqtSignal(int)

    def __init__(self, initial=5, parent=None):
        super().__init__(parent)
        self._rating = max(1, min(5, int(initial)))
        self._buttons = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        for star in range(1, 6):
            btn = QPushButton("★")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedSize(34, 30)
            btn.setToolTip(f"{star} star{'s' if star > 1 else ''}")
            btn.clicked.connect(lambda checked=False, s=star: self.set_rating(s))
            self._buttons.append(btn)
            layout.addWidget(btn)
        self.label = QLabel(f"{self._rating} / 5")
        self.label.setObjectName("helperText")
        layout.addWidget(self.label)
        layout.addStretch(1)
        self._refresh_styles()

    def rating(self):
        return self._rating

    def set_rating(self, value):
        new_val = max(1, min(5, int(value)))
        changed = new_val != self._rating
        self._rating = new_val
        self.label.setText(f"{self._rating} / 5")
        self._refresh_styles()
        if changed:
            self.rating_changed.emit(self._rating)

    def _refresh_styles(self):
        palette = get_active_palette()
        active_col = palette["warning"]
        idle_col = palette["muted"]
        surface = palette["surface"]
        border = palette["border"]
        for idx, btn in enumerate(self._buttons, start=1):
            filled = idx <= self._rating
            fg = active_col if filled else idle_col
            bdr = active_col if filled else border
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {surface}; color: {fg}; "
                f"border: 1px solid {bdr}; border-radius: 7px; font-size: 15px; padding: 0px; }}"
            )


class FeedbackDialog(QDialog):
    """Modal dialog for recording or editing a customer feedback entry."""

    def __init__(self, title="Record Customer Feedback", entry=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.customer_name = QLineEdit(entry.get("customer_name") or "" if entry else "")
        self.customer_name.setPlaceholderText("Optional")
        self.contact_number = QLineEdit(entry.get("contact_number") or "" if entry else "")
        self.contact_number.setPlaceholderText("Optional")

        self.rating_widget = StarRatingWidget(int(entry["rating"]) if entry else 5, self)

        self.category = QComboBox()
        self.category.addItems(list(FeedbackService.CATEGORIES))
        if entry and entry.get("category"):
            idx = self.category.findText(entry["category"])
            if idx >= 0:
                self.category.setCurrentIndex(idx)

        self.description = QTextEdit()
        self.description.setPlaceholderText("Describe the customer's experience, request, or suggestion…")
        self.description.setMinimumHeight(96)
        self.description.setMaximumHeight(150)
        if entry and entry.get("description"):
            self.description.setPlainText(entry["description"])

        self.timestamp = QDateTimeEdit()
        self.timestamp.setCalendarPopup(True)
        self.timestamp.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        if entry and entry.get("created_at"):
            dt = QDateTime.fromString(str(entry["created_at"])[:19], "yyyy-MM-dd HH:mm:ss")
            self.timestamp.setDateTime(dt if dt.isValid() else QDateTime.currentDateTime())
        else:
            self.timestamp.setDateTime(QDateTime.currentDateTime())

        self.status = QComboBox()
        self.status.addItems(list(FeedbackService.STATUSES))
        if entry and entry.get("status"):
            idx = self.status.findText(entry["status"])
            if idx >= 0:
                self.status.setCurrentIndex(idx)

        form.addRow("Customer Name", self.customer_name)
        form.addRow("Contact Number", self.contact_number)
        form.addRow("Overall Rating", self.rating_widget)
        form.addRow("Category", self.category)
        form.addRow("Description", self.description)
        form.addRow("Date & Time", self.timestamp)
        form.addRow("Status", self.status)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self):
        return {
            "customer_name": self.customer_name.text().strip() or None,
            "contact_number": self.contact_number.text().strip() or None,
            "rating": self.rating_widget.rating(),
            "category": self.category.currentText(),
            "description": self.description.toPlainText().strip(),
            "created_at": self.timestamp.dateTime().toString("yyyy-MM-dd HH:mm:ss"),
            "status": self.status.currentText(),
        }


class FeedbackDetailsDialog(QDialog):
    """Read-only details dialog with quick status update."""

    def __init__(self, entry, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Feedback #{entry['feedback_id']}")
        self.setMinimumWidth(440)
        self.selected_status = entry["status"]

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        form = QFormLayout()
        form.addRow("Customer", QLabel(entry.get("customer_name") or "Anonymous"))
        form.addRow("Contact", QLabel(entry.get("contact_number") or "—"))
        form.addRow("Rating", QLabel(f"{_stars_text(entry['rating'])}  ({entry['rating']}/5)"))
        form.addRow("Category", QLabel(entry["category"]))
        form.addRow("Recorded", QLabel(str(entry.get("created_at") or "—")))
        form.addRow("Updated", QLabel(str(entry.get("updated_at") or "—")))

        self.status_combo = QComboBox()
        self.status_combo.addItems(list(FeedbackService.STATUSES))
        idx = self.status_combo.findText(entry["status"])
        if idx >= 0:
            self.status_combo.setCurrentIndex(idx)
        form.addRow("Status", self.status_combo)
        layout.addLayout(form)

        desc_lbl = QLabel("Description")
        desc_lbl.setObjectName("panelTitle")
        layout.addWidget(desc_lbl)
        desc_box = QTextEdit()
        desc_box.setReadOnly(True)
        desc_box.setPlainText(entry.get("description") or "(No written description provided.)")
        desc_box.setMinimumHeight(90)
        layout.addWidget(desc_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Close)
        buttons.accepted.connect(self._save_status)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save_status(self):
        self.selected_status = self.status_combo.currentText()
        self.accept()


class FeedbackDashboardPanel(QWidget):
    """Customer satisfaction KPIs, rating/sentiment charts, and recent feedback list."""

    feedback_requested = pyqtSignal()

    def __init__(self, feedback_service=None, parent=None):
        super().__init__(parent)
        self.service = feedback_service or FeedbackService()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(12)

        # Header controls
        top_row = QHBoxLayout()
        info = QLabel("Satisfaction metrics calculated strictly from feedback stored in this workspace.")
        info.setObjectName("helperText")
        info.setWordWrap(True)
        add_btn = QPushButton("＋  Record Feedback")
        add_btn.setObjectName("primaryAction")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.clicked.connect(lambda: self.feedback_requested.emit())
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("secondaryAction")
        refresh_btn.setCursor(Qt.PointingHandCursor)
        refresh_btn.clicked.connect(self.refresh)
        top_row.addWidget(info, 1)
        top_row.addWidget(add_btn)
        top_row.addWidget(refresh_btn)
        layout.addLayout(top_row)

        # KPI Cards (responsive: 5 cols wide, 3 cols medium, 2 cols narrow)
        self.kpi_grid = QGridLayout()
        self.kpi_grid.setSpacing(10)
        self.kpis = {}
        self._kpi_cards = []
        for key, title, accent in (
            ("total", "Total Feedback", "mint"),
            ("avg", "Average Rating", "amber"),
            ("pos", "Positive (4–5★)", "mint"),
            ("neu", "Neutral (3★)", "blue"),
            ("neg", "Negative (1–2★)", "coral"),
        ):
            card, val_lbl, det_lbl = _make_metric_card(title, "0", "", accent)
            self.kpis[key] = (val_lbl, det_lbl)
            self._kpi_cards.append(card)
        layout.addLayout(self.kpi_grid)

        # Charts Row (responsive: 2 cols wide, 1 col stacked narrow)
        self.charts_grid = QGridLayout()
        self.charts_grid.setSpacing(12)

        rating_card = InteractiveCard(corner_radius=14)
        rating_card.setObjectName("workspacePanel")
        rating_card.setMinimumHeight(258)
        rating_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        r_layout = QVBoxLayout(rating_card)
        r_layout.setContentsMargins(16, 14, 16, 14)
        r_title = QLabel("Rating Distribution")
        r_title.setObjectName("panelTitle")
        r_layout.addWidget(r_title)
        self.rating_chart = BarChartWidget(
            orientation="vertical",
            empty_text="No feedback ratings recorded yet.",
        )
        r_layout.addWidget(self.rating_chart, 1)

        sentiment_card = InteractiveCard(corner_radius=14)
        sentiment_card.setObjectName("workspacePanel")
        sentiment_card.setMinimumHeight(278)
        sentiment_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        s_layout = QVBoxLayout(sentiment_card)
        s_layout.setContentsMargins(16, 14, 16, 14)
        s_title = QLabel("Sentiment Breakdown")
        s_title.setObjectName("panelTitle")
        s_layout.addWidget(s_title)
        self.sentiment_chart = DonutChartWidget(
            center_label="RESPONSES",
            empty_text="Record feedback to view sentiment.",
        )
        s_layout.addWidget(self.sentiment_chart, 1)

        self._chart_cards = [rating_card, sentiment_card]
        layout.addLayout(self.charts_grid)

        # Recent Feedback Panel
        recent_card = InteractiveCard(corner_radius=14)
        recent_card.setObjectName("workspacePanel")
        rec_layout = QVBoxLayout(recent_card)
        rec_layout.setContentsMargins(16, 14, 16, 14)
        rec_layout.setSpacing(8)
        rec_title = QLabel("Recent Feedback")
        rec_title.setObjectName("panelTitle")
        rec_layout.addWidget(rec_title)

        self.recent_table = QTableWidget(0, 5)
        self.recent_table.setHorizontalHeaderLabels(["Date", "Customer", "Rating", "Category", "Summary"])
        self.recent_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.recent_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.recent_table.setSelectionMode(QTableWidget.SingleSelection)
        self.recent_table.setFocusPolicy(Qt.NoFocus)
        self.recent_table.setShowGrid(False)
        self.recent_table.setAlternatingRowColors(True)
        self.recent_table.verticalHeader().setVisible(False)
        self.recent_table.verticalHeader().setDefaultSectionSize(36)
        self.recent_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        r_hdr = self.recent_table.horizontalHeader()
        r_hdr.setMinimumSectionSize(76)
        r_hdr.setSectionResizeMode(QHeaderView.Interactive)
        r_hdr.setStretchLastSection(True)
        for col_i, col_w in enumerate((130, 120, 110, 145)):
            self.recent_table.setColumnWidth(col_i, col_w)
        self.recent_table.setMinimumHeight(180)
        rec_layout.addWidget(self.recent_table)

        self.empty_label = QLabel("No customer feedback recorded yet. Click 'Record Feedback' to add your first entry.")
        self.empty_label.setObjectName("helperText")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setWordWrap(True)
        rec_layout.addWidget(self.empty_label)
        layout.addWidget(recent_card)
        layout.addStretch(1)

        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self._layout_mode = None
        self._apply_responsive_layout(self.width() or 920)
        self.refresh()

    @staticmethod
    def _clear_grid(grid):
        while grid.count():
            grid.takeAt(0)
        for c in range(5):
            grid.setColumnStretch(c, 0)

    def _apply_responsive_layout(self, width):
        w = max(int(width), 0)
        kpi_cols = 5 if w >= 940 else (3 if w >= 600 else 2)
        chart_cols = 2 if w >= 760 else 1
        mode = (kpi_cols, chart_cols)
        if mode == self._layout_mode:
            return
        self._layout_mode = mode

        self._clear_grid(self.kpi_grid)
        for idx, card in enumerate(self._kpi_cards):
            self.kpi_grid.addWidget(card, idx // kpi_cols, idx % kpi_cols)
        for c in range(kpi_cols):
            self.kpi_grid.setColumnStretch(c, 1)

        self._clear_grid(self.charts_grid)
        if chart_cols == 2:
            self.charts_grid.addWidget(self._chart_cards[0], 0, 0)
            self.charts_grid.addWidget(self._chart_cards[1], 0, 1)
            self.charts_grid.setColumnStretch(0, 3)
            self.charts_grid.setColumnStretch(1, 2)
        else:
            self.charts_grid.addWidget(self._chart_cards[0], 0, 0)
            self.charts_grid.addWidget(self._chart_cards[1], 1, 0)
            self.charts_grid.setColumnStretch(0, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_responsive_layout(event.size().width())

    def refresh(self):
        summary = self.service.get_dashboard_summary(recent_limit=6)
        total = summary["total_feedback"]
        self.kpis["total"][0].setText(f"{total:,}")
        self.kpis["total"][1].setText(f"{summary['status_counts']['New']} new · {summary['status_counts']['Resolved']} resolved")
        self.kpis["avg"][0].setText(f"{summary['average_rating']:.2f} / 5" if total else "—")
        self.kpis["avg"][1].setText("Overall mean rating" if total else "No ratings yet")
        self.kpis["pos"][0].setText(f"{summary['positive_pct']:.1f}%")
        self.kpis["pos"][1].setText(f"{summary['positive_count']} response(s)")
        self.kpis["neu"][0].setText(f"{summary['neutral_pct']:.1f}%")
        self.kpis["neu"][1].setText(f"{summary['neutral_count']} response(s)")
        self.kpis["neg"][0].setText(f"{summary['negative_pct']:.1f}%")
        self.kpis["neg"][1].setText(f"{summary['negative_count']} response(s)")

        dist = summary["rating_distribution"]
        if total > 0:
            self.rating_chart.set_data([
                ("1 ★", dist[1], "danger"),
                ("2 ★", dist[2], "warning"),
                ("3 ★", dist[3], "info"),
                ("4 ★", dist[4], "accent"),
                ("5 ★", dist[5], "success"),
            ])
            self.sentiment_chart.set_data(
                [
                    ("Positive", summary["positive_count"], "success"),
                    ("Neutral", summary["neutral_count"], "info"),
                    ("Negative", summary["negative_count"], "danger"),
                ],
                center_value=str(total),
                center_label="RESPONSES",
            )
        else:
            self.rating_chart.set_data([])
            self.sentiment_chart.set_data([], center_value="0", center_label="RESPONSES")

        recent = summary["recent_feedback"]
        self.recent_table.setRowCount(len(recent))
        for r, entry in enumerate(recent):
            desc = (entry.get("description") or "").strip()
            snippet = (desc[:70] + "…") if len(desc) > 70 else (desc or "—")
            vals = (
                str(entry.get("created_at") or "")[:16],
                entry.get("customer_name") or "Anonymous",
                f"{_stars_text(entry['rating'])} ({entry['rating']})",
                entry["category"],
                snippet,
            )
            for c, v in enumerate(vals):
                self.recent_table.setItem(r, c, _cell(v))
        self.recent_table.setVisible(bool(recent))
        self.empty_label.setVisible(not recent)


class CustomerFeedbackPanel(QWidget):
    """Full CRUD feedback management list with search, rating/category/status/date filters."""

    feedback_changed = pyqtSignal()

    def __init__(self, feedback_service=None, parent=None):
        super().__init__(parent)
        self.service = feedback_service or FeedbackService()
        self.rows = []

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(12)

        # Toolbar panel
        toolbar = InteractiveCard(corner_radius=14)
        toolbar.setObjectName("workspacePanel")
        t_layout = QVBoxLayout(toolbar)
        t_layout.setContentsMargins(16, 12, 16, 12)
        t_layout.setSpacing(10)

        self._row1_grid = QGridLayout()
        self._row1_grid.setHorizontalSpacing(8)
        self._row1_grid.setVerticalSpacing(6)
        self.search = QLineEdit()
        self.search.setMinimumWidth(140)
        self.search.setPlaceholderText("Search name, contact, category, or description…")
        self.search.textChanged.connect(self.refresh)

        self._filters_box = QWidget()
        fb_layout = QHBoxLayout(self._filters_box)
        fb_layout.setContentsMargins(0, 0, 0, 0)
        fb_layout.setSpacing(8)
        self.rating_filter = QComboBox()
        self.rating_filter.addItem("All Ratings", None)
        for star in range(5, 0, -1):
            self.rating_filter.addItem(f"{star} ★", star)
        self.rating_filter.setMinimumContentsLength(8)
        self.rating_filter.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.rating_filter.currentIndexChanged.connect(self.refresh)

        self.category_filter = QComboBox()
        self.category_filter.addItem("All Categories", "All")
        for cat in FeedbackService.CATEGORIES:
            self.category_filter.addItem(cat, cat)
        self.category_filter.setMinimumContentsLength(10)
        self.category_filter.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.category_filter.currentIndexChanged.connect(self.refresh)

        self.status_filter = QComboBox()
        self.status_filter.addItem("All Statuses", "All")
        for st in FeedbackService.STATUSES:
            self.status_filter.addItem(st, st)
        self.status_filter.setMinimumContentsLength(9)
        self.status_filter.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.status_filter.currentIndexChanged.connect(self.refresh)

        for cb in (self.rating_filter, self.category_filter, self.status_filter):
            fb_layout.addWidget(cb)
        t_layout.addLayout(self._row1_grid)

        self._row2_grid = QGridLayout()
        self._row2_grid.setHorizontalSpacing(8)
        self._row2_grid.setVerticalSpacing(6)
        self._date_box = QWidget()
        db_layout = QHBoxLayout(self._date_box)
        db_layout.setContentsMargins(0, 0, 0, 0)
        db_layout.setSpacing(6)
        self.use_date_filter = QCheckBox("Date range")
        self.use_date_filter.toggled.connect(self._toggle_date_filter)
        self.start_date = QDateEdit(QDate.currentDate().addDays(-30))
        self.start_date.setCalendarPopup(True)
        self.start_date.setDisplayFormat("yyyy-MM-dd")
        self.start_date.setEnabled(False)
        self.start_date.dateChanged.connect(self.refresh)

        self.end_date = QDateEdit(QDate.currentDate())
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("yyyy-MM-dd")
        self.end_date.setEnabled(False)
        self.end_date.dateChanged.connect(self.refresh)
        for wg in (self.use_date_filter, self.start_date, QLabel("to"), self.end_date):
            db_layout.addWidget(wg)

        self._top_btns_box = QWidget()
        tbb_layout = QHBoxLayout(self._top_btns_box)
        tbb_layout.setContentsMargins(0, 0, 0, 0)
        tbb_layout.setSpacing(8)
        self.qr_info_btn = QPushButton("QR Design Notes")
        self.qr_info_btn.setObjectName("secondaryAction")
        self.qr_info_btn.setCursor(Qt.PointingHandCursor)
        self.qr_info_btn.clicked.connect(self.show_qr_notes)

        self.add_btn = QPushButton("＋  Record Feedback")
        self.add_btn.setObjectName("primaryAction")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self.add_feedback)
        tbb_layout.addWidget(self.qr_info_btn)
        tbb_layout.addWidget(self.add_btn)
        t_layout.addLayout(self._row2_grid)
        layout.addWidget(toolbar)

        # Table panel
        table_card = InteractiveCard(corner_radius=14)
        table_card.setObjectName("workspacePanel")
        tb_layout = QVBoxLayout(table_card)
        tb_layout.setContentsMargins(16, 12, 16, 12)
        tb_layout.setSpacing(8)

        self._actions_grid = QGridLayout()
        self._actions_grid.setHorizontalSpacing(8)
        self._actions_grid.setVerticalSpacing(6)
        self.count_label = QLabel("0 feedback entries")
        self.count_label.setObjectName("helperText")
        self.count_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self._action_buttons_box = QWidget()
        self._btns_grid = QGridLayout(self._action_buttons_box)
        self._btns_grid.setContentsMargins(0, 0, 0, 0)
        self._btns_grid.setHorizontalSpacing(8)
        self._btns_grid.setVerticalSpacing(6)
        view_btn = QPushButton("View Details")
        view_btn.setObjectName("secondaryAction")
        view_btn.clicked.connect(self.view_selected)
        edit_btn = QPushButton("Edit")
        edit_btn.setObjectName("secondaryAction")
        edit_btn.clicked.connect(self.edit_selected)
        status_btn = QPushButton("Set Status")
        status_btn.setObjectName("secondaryAction")
        status_btn.clicked.connect(self.update_selected_status)
        del_btn = QPushButton("Delete")
        del_btn.setObjectName("dangerAction")
        del_btn.clicked.connect(self.delete_selected)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("secondaryAction")
        refresh_btn.clicked.connect(self.refresh)
        self._action_buttons = [view_btn, edit_btn, status_btn, del_btn, refresh_btn]
        self._actions_mode = None
        tb_layout.addLayout(self._actions_grid)
        self._apply_actions_layout(self.width() or 920)

        self.grid = QTableWidget(0, 7)
        self.grid.setHorizontalHeaderLabels([
            "ID", "Date & Time", "Customer", "Rating", "Category", "Status", "Description"
        ])
        self.grid.setEditTriggers(QTableWidget.NoEditTriggers)
        self.grid.setSelectionBehavior(QTableWidget.SelectRows)
        self.grid.setSelectionMode(QTableWidget.SingleSelection)
        self.grid.setFocusPolicy(Qt.NoFocus)
        self.grid.setShowGrid(False)
        self.grid.setAlternatingRowColors(True)
        self.grid.setSortingEnabled(True)
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.grid.verticalHeader().setVisible(False)
        self.grid.verticalHeader().setDefaultSectionSize(36)
        g_hdr = self.grid.horizontalHeader()
        g_hdr.setMinimumSectionSize(58)
        g_hdr.setSectionResizeMode(QHeaderView.Interactive)
        g_hdr.setStretchLastSection(True)
        for col_i, col_w in enumerate((58, 138, 120, 108, 145, 88)):
            self.grid.setColumnWidth(col_i, col_w)
        self.grid.doubleClicked.connect(lambda _idx: self.view_selected())
        tb_layout.addWidget(self.grid, 1)

        self.empty_label = QLabel("No feedback records match the current filters.")
        self.empty_label.setObjectName("helperText")
        self.empty_label.setAlignment(Qt.AlignCenter)
        tb_layout.addWidget(self.empty_label)
        layout.addWidget(table_card, 1)

        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.refresh()

    def _apply_actions_layout(self, width):
        w = max(int(width), 0)
        toolbar_wide = w >= 920
        actions_inline = w >= 900
        btns_cols = 5 if w >= 720 else 3
        mode = (toolbar_wide, actions_inline, btns_cols)
        if mode == self._actions_mode:
            return
        self._actions_mode = mode

        def _clear(g, cols=5):
            while g.count():
                g.takeAt(0)
            for c in range(cols):
                g.setColumnStretch(c, 0)

        _clear(self._row1_grid, 2)
        if toolbar_wide:
            self._row1_grid.addWidget(self.search, 0, 0)
            self._row1_grid.addWidget(self._filters_box, 0, 1)
            self._row1_grid.setColumnStretch(0, 1)
        else:
            self._row1_grid.addWidget(self.search, 0, 0)
            self._row1_grid.addWidget(self._filters_box, 1, 0, alignment=Qt.AlignLeft)
            self._row1_grid.setColumnStretch(0, 1)

        _clear(self._row2_grid, 2)
        if toolbar_wide:
            self._row2_grid.addWidget(self._date_box, 0, 0, alignment=Qt.AlignLeft)
            self._row2_grid.addWidget(self._top_btns_box, 0, 1, alignment=Qt.AlignRight)
            self._row2_grid.setColumnStretch(0, 1)
        else:
            self._row2_grid.addWidget(self._date_box, 0, 0, alignment=Qt.AlignLeft)
            self._row2_grid.addWidget(self._top_btns_box, 1, 0, alignment=Qt.AlignLeft)
            self._row2_grid.setColumnStretch(0, 1)

        _clear(self._btns_grid, 5)
        for idx, btn in enumerate(self._action_buttons):
            self._btns_grid.addWidget(btn, idx // btns_cols, idx % btns_cols)

        _clear(self._actions_grid, 2)
        if actions_inline:
            self._actions_grid.addWidget(self.count_label, 0, 0, alignment=Qt.AlignVCenter | Qt.AlignLeft)
            self._actions_grid.addWidget(self._action_buttons_box, 0, 1, alignment=Qt.AlignVCenter | Qt.AlignRight)
            self._actions_grid.setColumnStretch(0, 1)
        else:
            self._actions_grid.addWidget(self.count_label, 0, 0, alignment=Qt.AlignLeft)
            self._actions_grid.addWidget(self._action_buttons_box, 1, 0, alignment=Qt.AlignLeft)
            self._actions_grid.setColumnStretch(0, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_actions_layout(event.size().width())

    def _toggle_date_filter(self, enabled):
        self.start_date.setEnabled(bool(enabled))
        self.end_date.setEnabled(bool(enabled))
        self.refresh()

    def _selected_entry(self):
        row = self.grid.currentRow()
        if row < 0:
            return None
        id_item = self.grid.item(row, 0)
        if id_item is None:
            return None
        fb_id = id_item.data(Qt.UserRole)
        return next((r for r in self.rows if r["feedback_id"] == fb_id), None)

    def refresh(self):
        try:
            s_date = self.start_date.date().toString("yyyy-MM-dd") if self.use_date_filter.isChecked() else None
            e_date = self.end_date.date().toString("yyyy-MM-dd") if self.use_date_filter.isChecked() else None
            self.rows = self.service.list_feedback(
                search=self.search.text(),
                rating=self.rating_filter.currentData(),
                category=self.category_filter.currentData(),
                status=self.status_filter.currentData(),
                start_date=s_date,
                end_date=e_date,
            )
            self.grid.setSortingEnabled(False)
            self.grid.setRowCount(len(self.rows))
            for r, entry in enumerate(self.rows):
                desc = (entry.get("description") or "").strip()
                snippet = (desc[:65] + "…") if len(desc) > 65 else (desc or "—")
                self.grid.setItem(r, 0, _cell(entry["feedback_id"], entry["feedback_id"]))
                self.grid.setItem(r, 1, _cell(str(entry.get("created_at") or "")[:19]))
                self.grid.setItem(r, 2, _cell(entry.get("customer_name") or "Anonymous"))
                self.grid.setItem(r, 3, _cell(f"{_stars_text(entry['rating'])} ({entry['rating']})", int(entry["rating"])))
                self.grid.setItem(r, 4, _cell(entry["category"]))
                self.grid.setItem(r, 5, _cell(entry["status"]))
                self.grid.setItem(r, 6, _cell(snippet))
            self.grid.setSortingEnabled(True)
            cnt = len(self.rows)
            self.count_label.setText(f"{cnt} feedback {'entry' if cnt == 1 else 'entries'}")
            self.empty_label.setVisible(cnt == 0)
            self.grid.setVisible(cnt > 0)
        except Exception as error:
            QMessageBox.warning(self, "MediStock", str(error))

    def add_feedback(self):
        dlg = FeedbackDialog("Record Customer Feedback", parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        try:
            self.service.record_feedback(**dlg.values())
            self.refresh()
            self.feedback_changed.emit()
            _notify(self, "Customer feedback recorded.")
        except Exception as error:
            QMessageBox.warning(self, "MediStock", str(error))

    def view_selected(self):
        entry = self._selected_entry()
        if entry is None:
            return QMessageBox.warning(self, "MediStock", "Select a feedback entry first.")
        dlg = FeedbackDetailsDialog(entry, parent=self)
        if dlg.exec_() == QDialog.Accepted and dlg.selected_status != entry["status"]:
            try:
                self.service.update_status(entry["feedback_id"], dlg.selected_status)
                self.refresh()
                self.feedback_changed.emit()
                _notify(self, f"Feedback status updated to {dlg.selected_status}.")
            except Exception as error:
                QMessageBox.warning(self, "MediStock", str(error))

    def edit_selected(self):
        entry = self._selected_entry()
        if entry is None:
            return QMessageBox.warning(self, "MediStock", "Select a feedback entry first.")
        dlg = FeedbackDialog(f"Edit Feedback #{entry['feedback_id']}", entry=entry, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        vals = dlg.values()
        vals.pop("created_at", None)
        try:
            self.service.update_feedback(entry["feedback_id"], **vals)
            self.refresh()
            self.feedback_changed.emit()
            _notify(self, "Feedback entry updated.")
        except Exception as error:
            QMessageBox.warning(self, "MediStock", str(error))

    def update_selected_status(self):
        entry = self._selected_entry()
        if entry is None:
            return QMessageBox.warning(self, "MediStock", "Select a feedback entry first.")
        statuses = list(FeedbackService.STATUSES)
        next_status = statuses[(statuses.index(entry["status"]) + 1) % len(statuses)]
        try:
            self.service.update_status(entry["feedback_id"], next_status)
            self.refresh()
            self.feedback_changed.emit()
            _notify(self, f"Status updated: {entry['status']} → {next_status}.")
        except Exception as error:
            QMessageBox.warning(self, "MediStock", str(error))

    def delete_selected(self):
        entry = self._selected_entry()
        if entry is None:
            return QMessageBox.warning(self, "MediStock", "Select a feedback entry first.")
        reply = QMessageBox.question(
            self,
            "Delete Feedback",
            f"Delete feedback #{entry['feedback_id']} ({entry['category']}, {entry['rating']}★)?\n\n"
            "This entry will be removed from the active list and dashboard.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return False
        try:
            self.service.delete_feedback(entry["feedback_id"])
            self.refresh()
            self.feedback_changed.emit()
            _notify(self, f"Deleted feedback #{entry['feedback_id']}.")
            return True
        except Exception as error:
            QMessageBox.warning(self, "MediStock", str(error))
            return False

    def show_qr_notes(self):
        notes = self.service.get_qr_submission_design_notes()
        bullets = "\n".join(f"• {line}" for line in notes["required_for_future_qr"])
        QMessageBox.information(
            self,
            "Customer Feedback QR Code — Security Design",
            f"Public QR submission is currently disabled for security.\n\n"
            f"{notes['reason']}\n\n"
            f"Requirements for future public QR intake:\n{bullets}",
        )
