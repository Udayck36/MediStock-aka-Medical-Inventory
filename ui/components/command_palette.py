from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from ui.components.animations import InteractiveCard


class CommandPaletteDialog(QDialog):
    """Apple Spotlight-inspired quick-jump palette for pages, medicines, and actions."""

    def __init__(self, entries, parent=None):
        super().__init__(parent)
        self._entries = list(entries)
        self.selected_entry = None

        self.setWindowTitle("Quick Jump")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedSize(540, 400)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)

        card = InteractiveCard(corner_radius=16)
        card.setObjectName("commandPaletteCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QLabel("QUICK JUMP  ·  PAGES, MEDICINES & ACTIONS  (ESC TO CLOSE)")
        header.setObjectName("paletteHint")
        layout.addWidget(header)

        self.query = QLineEdit()
        self.query.setPlaceholderText("Type a page, medicine name, barcode, or action…")
        self.query.textChanged.connect(self._filter_entries)
        self.query.returnPressed.connect(self._accept_current)
        layout.addWidget(self.query)

        self.results = QListWidget()
        self.results.setObjectName("paletteList")
        self.results.itemActivated.connect(self._on_item_activated)
        self.results.itemClicked.connect(self._on_item_activated)
        layout.addWidget(self.results, 1)

        root.addWidget(card)
        self.setStyleSheet("""
        QFrame#commandPaletteCard {
            background-color: #11192B;
            border: 1.5px solid #36C6A7;
            border-radius: 16px;
        }
        QLabel#paletteHint {
            color: #7C8BA1;
            font-size: 10px;
            font-weight: 700;
            letter-spacing: 1px;
        }
        QLineEdit {
            background-color: #162136;
            color: #EDF2FA;
            border: 1px solid #2A3A54;
            border-radius: 10px;
            padding: 10px 12px;
            font-size: 14px;
        }
        QLineEdit:focus { border: 1px solid #36C6A7; }
        QListWidget#paletteList {
            background-color: #131C2E;
            color: #EDF2FA;
            border: 1px solid #253349;
            border-radius: 10px;
            padding: 4px;
            font-size: 13px;
        }
        QListWidget#paletteList::item {
            padding: 9px 12px;
            border-radius: 8px;
        }
        QListWidget#paletteList::item:selected {
            background-color: rgba(54, 198, 167, 56);
            color: #36C6A7;
            font-weight: 700;
        }
        """)
        self._filter_entries("")
        self.query.setFocus()

    def _filter_entries(self, text):
        q = text.strip().casefold()
        self.results.clear()
        for entry in self._entries:
            haystack = f"{entry['label']} {entry.get('subtitle', '')} {entry.get('keywords', '')}".casefold()
            if q and q not in haystack:
                continue
            subtitle = entry.get("subtitle", "")
            display = f"{entry['label']}   —   {subtitle}" if subtitle else entry["label"]
            item = QListWidgetItem(display)
            item.setData(Qt.UserRole, entry)
            self.results.addItem(item)
        if self.results.count() > 0:
            self.results.setCurrentRow(0)

    def _on_item_activated(self, item):
        self.selected_entry = item.data(Qt.UserRole)
        self.accept()

    def _accept_current(self):
        item = self.results.currentItem()
        if item is not None:
            self._on_item_activated(item)
