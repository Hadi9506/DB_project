from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QHeaderView, QLabel, QPushButton, QTableWidgetItem
)

STYLE = """
QWidget {
    background-color: #131620;
    color: #e9ecf4;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog {
    background-color: #131620;
}

QMenuBar {
    background-color: #181c29;
    border-bottom: 1px solid #262b3d;
    padding: 2px 6px;
}
QMenuBar::item:selected {
    background-color: #262b3d;
    border-radius: 4px;
}
QMenu {
    background-color: #1c2030;
    border: 1px solid #2d3348;
}
QMenu::item:selected {
    background-color: #e6496b;
    color: #ffffff;
}

/* Top Header Bar */
QFrame#TopBar {
    background-color: #181c29;
    border: 1px solid #262b3d;
    border-radius: 8px;
}

/* Cards & GroupBoxes */
QGroupBox {
    background-color: #181c29;
    border: 1px solid #262b3d;
    border-radius: 8px;
    margin-top: 14px;
    padding: 12px 10px 10px 10px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #ff8fa3;
    background-color: #131620;
    border-radius: 4px;
}

QFrame#Card {
    background-color: #181c29;
    border: 1px solid #262b3d;
    border-radius: 8px;
}

/* Tabs */
QTabWidget::pane {
    border: 1px solid #262b3d;
    border-radius: 8px;
    background-color: #131620;
    padding: 6px;
}
QTabBar::tab {
    background-color: #1c2030;
    color: #a6aec4;
    padding: 9px 18px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
}
QTabBar::tab:hover {
    background-color: #252a3d;
    color: #ffffff;
}
QTabBar::tab:selected {
    background-color: #e6496b;
    color: #ffffff;
}

/* Inputs */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #1f2435;
    border: 1px solid #303750;
    border-radius: 5px;
    padding: 5px 8px;
    min-height: 22px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #ff758f;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #1f2435;
    border: 1px solid #303750;
    selection-background-color: #e6496b;
}

/* Buttons */
QPushButton {
    background-color: #e6496b;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
    min-height: 20px;
}
QPushButton:hover {
    background-color: #f25c7c;
}
QPushButton:disabled {
    background-color: #2b3042;
    color: #778099;
}

QPushButton[variant="secondary"] {
    background-color: #272d40;
    color: #e2e6f0;
    border: 1px solid #353c54;
}
QPushButton[variant="secondary"]:hover {
    background-color: #323950;
}

QPushButton[variant="success"] {
    background-color: #28a06a;
    color: #ffffff;
}
QPushButton[variant="success"]:hover {
    background-color: #31b87b;
}

QPushButton[variant="danger"] {
    background-color: #7d2938;
    color: #ffdce2;
    border: 1px solid #9e3547;
}
QPushButton[variant="danger"]:hover {
    background-color: #9e3547;
}

/* Tables */
QTableWidget {
    background-color: #181c29;
    alternate-background-color: #1d2231;
    gridline-color: #252b3d;
    border: 1px solid #262b3d;
    border-radius: 6px;
    selection-background-color: #3b2638;
    selection-color: #ffffff;
}
QHeaderView::section {
    background-color: #222738;
    color: #cfd5e6;
    padding: 6px 8px;
    border: none;
    border-bottom: 1px solid #303750;
    font-weight: 600;
}

/* Progress Bar */
QProgressBar {
    border: 1px solid #2d3348;
    border-radius: 6px;
    text-align: center;
    background-color: #1f2435;
    min-height: 20px;
    font-weight: 600;
}
QProgressBar::chunk {
    background-color: #e6496b;
    border-radius: 5px;
}

/* Labels */
QLabel[role="muted"] {
    color: #9aa3b8;
    font-weight: normal;
}
QLabel[role="title"] {
    font-size: 16px;
    font-weight: 700;
    color: #ff8fa3;
}
QLabel[role="kpi"] {
    font-size: 14px;
    font-weight: 700;
    color: #5cf28e;
}
QLabel[role="total"] {
    font-size: 22px;
    font-weight: 700;
    color: #5cf28e;
}
QLabel[role="warn"] {
    color: #ffb347;
    font-weight: 600;
}
QLabel[role="status"] {
    color: #5cf28e;
    font-weight: 600;
}
"""


def money(x):
    return f"${x:,.2f}"


def make_button(text, slot=None, variant="primary"):
    btn = QPushButton(text)
    if variant != "primary":
        btn.setProperty("variant", variant)
    if slot is not None:
        btn.clicked.connect(slot)
    return btn


def make_label(text="", role=None):
    lbl = QLabel(text)
    if role:
        lbl.setProperty("role", role)
    return lbl


def fill_table(table, headers, rows, stretch_cols=None):
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            it = QTableWidgetItem("" if val is None else str(val))
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(r, c, it)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(30)

    hdr = table.horizontalHeader()
    if stretch_cols is None:
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    else:
        stretch_set = set(stretch_cols)
        for c in range(len(headers)):
            mode = QHeaderView.ResizeMode.Stretch if c in stretch_set else QHeaderView.ResizeMode.ResizeToContents
            hdr.setSectionResizeMode(c, mode)


def color_table_row(table, row, hex_color):
    brush = QBrush(QColor(hex_color))
    for c in range(table.columnCount()):
        item = table.item(row, c)
        if item:
            item.setForeground(brush)
