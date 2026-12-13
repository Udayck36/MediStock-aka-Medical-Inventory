
# ==========================================
# MediStock - Application Styles
# ==========================================

APP_STYLE = """
* {
    font-family: "Segoe UI", sans-serif;
    font-size: 14px;
}

QMainWindow, QWidget {
    background-color: #F5F7FB;
    color: #1E293B;
}

QLabel {
    background: transparent;
}

QPushButton {
    background-color: #2563EB;
    color: white;
    border: none;
    border-radius: 7px;
    padding: 9px 16px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #1D4ED8;
}

QPushButton:pressed {
    background-color: #1E40AF;
}

QPushButton:disabled {
    background-color: #CBD5E1;
    color: #64748B;
}

QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox {
    background-color: white;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 9px;
    min-height: 20px;
    selection-background-color: #2563EB;
}

QLineEdit:focus, QComboBox:focus,
QDateEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus {
    border: 1px solid #2563EB;
}

QTableWidget, QTableView {
    background-color: white;
    alternate-background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    gridline-color: #E2E8F0;
    selection-background-color: #DBEAFE;
    selection-color: #1E40AF;
}

QHeaderView::section {
    background-color: #F1F5F9;
    color: #334155;
    padding: 11px;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    font-weight: 600;
}

QTableWidget::item {
    padding: 7px;
}

QTextEdit, QPlainTextEdit {
    background-color: white;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 8px;
}

QCheckBox {
    spacing: 8px;
}

QScrollBar:vertical {
    background: #F1F5F9;
    width: 9px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 4px;
    min-height: 25px;
}

QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0;
}

QToolTip {
    background-color: #1E293B;
    color: white;
    border: none;
    padding: 6px;
}
"""
