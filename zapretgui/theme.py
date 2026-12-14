"""Единое оформление панели: стиль Fusion и аккуратная таблица стилей.

Цвета полупрозрачные: одинаково смотрятся и в светлой, и в тёмной теме
рабочего стола, ничего не ломают в нативных диалогах.
"""
from PySide6 import QtGui

ACCENT = "#2f6fce"

_QSS = """
QGroupBox {
    border: 1px solid rgba(128, 128, 128, 90);
    border-radius: 8px;
    margin-top: 14px;
    padding: 10px 8px 8px 8px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
}
QPushButton {
    padding: 5px 14px;
    border: 1px solid rgba(128, 128, 128, 110);
    border-radius: 6px;
    min-height: 20px;
}
QPushButton:hover {
    background-color: rgba(47, 111, 206, 45);
    border-color: rgba(47, 111, 206, 160);
}
QPushButton:pressed {
    background-color: rgba(47, 111, 206, 80);
}
QPushButton:disabled {
    color: rgba(128, 128, 128, 160);
}
QTabWidget::pane {
    border: 1px solid rgba(128, 128, 128, 80);
    border-radius: 8px;
    top: -1px;
}
QTabBar::tab {
    padding: 7px 16px;
    margin-right: 2px;
    border: 1px solid transparent;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
}
QTabBar::tab:selected {
    background-color: rgba(47, 111, 206, 55);
    border-color: rgba(47, 111, 206, 120);
}
QTabBar::tab:hover:!selected {
    background-color: rgba(128, 128, 128, 45);
}
QHeaderView::section {
    padding: 5px 6px;
    border: none;
    border-bottom: 1px solid rgba(128, 128, 128, 100);
    font-weight: 600;
}
QTableView {
    gridline-color: rgba(128, 128, 128, 60);
    alternate-background-color: rgba(128, 128, 128, 22);
    selection-background-color: rgba(47, 111, 206, 90);
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    padding: 4px 6px;
    border: 1px solid rgba(128, 128, 128, 110);
    border-radius: 5px;
    min-height: 20px;
}
QPlainTextEdit, QTextEdit {
    border: 1px solid rgba(128, 128, 128, 90);
    border-radius: 6px;
}
QLabel#title {
    font-size: 17px;
    font-weight: 700;
}
QLabel#subtitle {
    color: rgba(140, 140, 140, 255);
}
QLabel#pill {
    border-radius: 9px;
    padding: 3px 10px;
    font-weight: 600;
}
"""


def apply(app):
    """Применить оформление (один раз при старте приложения)."""
    try:
        app.setStyle("Fusion")
    except Exception:  # noqa: BLE001 - оформление не критично
        pass
    app.setStyleSheet(_QSS)
    font = app.font()
    if font.pointSize() < 10:
        font.setPointSize(10)
        app.setFont(font)
    return app
