"""He thong mau sac, QSS va cac widget dung chung hien dai, diu mat cho Hermex v3."""
import math
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import QFrame, QLabel, QMessageBox, QPushButton, QWidget

ALICE_ACCENT = "#D6244C"
BOB_ACCENT = "#2446E6"
NAVY_DARK = "#0B1136"
SUN_GOLD = "#F6C927"
MINT_OK = "#10B981"
AMBER_WARN = "#F59E0B"
CRIMSON_ERR = "#E11D48"

HERMEX_V3_QSS = """
QMainWindow {
    background-color: #F3F6FC;
}
QWidget#CentralRoot {
    background-color: #F3F6FC;
    color: #0F172A;
    font-family: "Be Vietnam Pro", "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 13px;
}
QScrollArea {
    background-color: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background-color: #FFFFFF;
}
QTreeWidget {
    background-color: #FFFFFF;
    color: #0F172A;
    alternate-background-color: #F8FAFF;
    border: 1px solid #DCE4F5;
    border-radius: 8px;
    font-size: 12px;
}
QTreeWidget::item {
    padding: 3px 2px;
    color: #0F172A;
}
QTreeWidget::item:selected {
    background-color: #DBEAFE;
    color: #0B1136;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #2446E6;
    selection-background-color: #2446E6;
    selection-color: #FFFFFF;
}

/* Top Bar */
QFrame#TopBar {
    background-color: #0B1136;
    border-bottom: 3px solid #F6C927;
}
QLabel#BrandTitle {
    color: #FFFFFF;
    font-size: 19px;
    font-weight: 800;
    letter-spacing: 2.5px;
}
QLabel#BrandSub {
    color: #B8C3F8;
    font-size: 11.5px;
    font-weight: 500;
}

QFrame#PillGroup {
    background-color: #141D5C;
    border: 1px solid #2C3A99;
    border-radius: 8px;
}
QPushButton#SegAlice, QPushButton#SegBob, QPushButton#SegMode {
    background: transparent;
    color: #C7D2FE;
    border: none;
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 700;
    min-height: 20px;
}
QPushButton#SegAlice:hover, QPushButton#SegBob:hover, QPushButton#SegMode:hover {
    background-color: #212E80;
    color: #FFFFFF;
}
QPushButton#SegAlice:checked {
    background-color: #D6244C;
    color: #FFFFFF;
}
QPushButton#SegBob:checked {
    background-color: #2446E6;
    color: #FFFFFF;
}
QPushButton#SegMode:checked {
    background-color: #F6C927;
    color: #0B1136;
}

QLabel#StatusChipOk {
    background-color: #0F2F2A;
    color: #6EE7B7;
    border: 1px solid #10B981;
    border-radius: 7px;
    padding: 5px 11px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
}
QLabel#StatusChipWarn {
    background-color: #2B2108;
    color: #FDE68A;
    border: 1px solid #D97706;
    border-radius: 7px;
    padding: 5px 11px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
}
QLabel#StatusChipOff {
    background-color: #182055;
    color: #C7D2FE;
    border: 1px solid #39469B;
    border-radius: 7px;
    padding: 5px 11px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
}

/* Cards */
QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #DCE4F5;
    border-radius: 12px;
}
QFrame#DarkCard {
    background-color: #0D1440;
    border: 1px solid #26338A;
    border-radius: 12px;
}
QFrame#SoftTintCard {
    background-color: #F8FAFF;
    border: 1px solid #DCE4F5;
    border-radius: 10px;
}
QFrame#AliceAccentCard {
    background-color: #FFFFFF;
    border: 1px solid #F4C2CE;
    border-top: 4px solid #D6244C;
    border-radius: 12px;
}
QFrame#BobAccentCard {
    background-color: #FFFFFF;
    border: 1px solid #C5D2FA;
    border-top: 4px solid #2446E6;
    border-radius: 12px;
}

QLabel#SectionTitle {
    color: #0B1136;
    font-size: 12.5px;
    font-weight: 800;
    letter-spacing: 0.4px;
}
QLabel#DarkSectionTitle {
    color: #F6C927;
    font-size: 12px;
    font-weight: 800;
    letter-spacing: 0.4px;
}
QLabel#FieldLabel {
    color: #334155;
    font-size: 12px;
    font-weight: 700;
}
QLabel#MutedText {
    color: #64748B;
    font-size: 11.5px;
}
QLabel#StepBadge {
    background-color: #2446E6;
    color: #FFFFFF;
    border-radius: 6px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 800;
}

/* KPI Cards inside dark Optical Chamber */
QFrame#KpiCard {
    background-color: rgba(16, 24, 78, 0.88);
    border: 1px solid #2B3AA6;
    border-left: 4px solid #F6C927;
    border-radius: 9px;
}
QLabel#KpiTitle {
    color: #A5B4FC;
    font-size: 10.5px;
    font-weight: 800;
    letter-spacing: 0.4px;
}
QLabel#KpiValue {
    color: #FFFFFF;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 20px;
    font-weight: 800;
}
QLabel#KpiSub {
    color: #CBD5E1;
    font-size: 10.5px;
}

/* Pipeline Steps */
QLabel#PipeStep[stepState="idle"] {
    background-color: #161F5E;
    color: #A5B4FC;
    border: 1px solid #2B3999;
    border-radius: 7px;
    padding: 5px 8px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#PipeStep[stepState="active"] {
    background-color: #F6C927;
    color: #0B1136;
    border: 1px solid #F6C927;
    border-radius: 7px;
    padding: 5px 8px;
    font-size: 11px;
    font-weight: 800;
}
QLabel#PipeStep[stepState="done"] {
    background-color: #10B981;
    color: #FFFFFF;
    border: 1px solid #34D399;
    border-radius: 7px;
    padding: 5px 8px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#PipeStep[stepState="error"] {
    background-color: #E11D48;
    color: #FFFFFF;
    border: 1px solid #FB7185;
    border-radius: 7px;
    padding: 5px 8px;
    font-size: 11px;
    font-weight: 800;
}

/* Main Tabs */
QTabWidget#MainTabs::pane {
    background-color: #FFFFFF;
    border: 1px solid #DCE4F5;
    border-radius: 12px;
    top: -1px;
}
QTabWidget#MainTabs QTabBar::tab {
    background-color: #E8EEF9;
    color: #334155;
    border: 1px solid #D5DEF0;
    border-bottom: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 8px 12px;
    margin-right: 4px;
    font-size: 12px;
    font-weight: 700;
}
QTabWidget#MainTabs QTabBar::tab:hover:!selected {
    background-color: #DDE6FA;
    color: #0B1136;
}
QTabWidget#MainTabs QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #2446E6;
    border-color: #DCE4F5;
    border-top: 3px solid #2446E6;
    font-weight: 800;
}

/* Inputs */
QComboBox, QLineEdit, QSpinBox, QTextEdit {
    background-color: #F8FAFF;
    color: #0F172A;
    border: 1.5px solid #CBD5E1;
    border-radius: 8px;
    padding: 5px 10px;
    min-height: 22px;
    font-weight: 600;
}
QComboBox:hover, QLineEdit:hover, QSpinBox:hover {
    border-color: #64748B;
}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {
    background-color: #FFFFFF;
    border: 1.5px solid #2446E6;
}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {
    background-color: #EEF2F7;
    color: #94A3B8;
}

/* Buttons */
QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1.5px solid #CBD5E1;
    border-radius: 8px;
    padding: 6px 10px;
    font-weight: 700;
    min-height: 20px;
}
QPushButton:hover {
    background-color: #EEF2FF;
    border-color: #2446E6;
    color: #1E3A8A;
}
QPushButton:pressed {
    background-color: #DCE4FF;
}
QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}

QPushButton#PrimaryBtn {
    background-color: #2446E6;
    color: #FFFFFF;
    border: none;
    border-radius: 9px;
    padding: 10px 16px;
    font-size: 13.5px;
    font-weight: 800;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1D38C4;
    color: #FFFFFF;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #CBD5E1;
    color: #64748B;
}

QPushButton#GoldBtn {
    background-color: #F6C927;
    color: #0B1136;
    border: 1.5px solid #D9AC0E;
    border-radius: 9px;
    padding: 9px 15px;
    font-size: 13px;
    font-weight: 800;
}
QPushButton#GoldBtn:hover {
    background-color: #FAD755;
    color: #0B1136;
}

QPushButton#DangerBtn {
    background-color: #E11D48;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 8px 13px;
    font-weight: 800;
}
QPushButton#DangerBtn:hover {
    background-color: #BE123C;
    color: #FFFFFF;
}
QPushButton#DangerBtn:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
}

QPushButton#SoftBtn {
    background-color: #EEF2FF;
    color: #2446E6;
    border: 1px solid #C7D2FE;
    border-radius: 8px;
    padding: 7px 12px;
    font-weight: 700;
}
QPushButton#SoftBtn:hover {
    background-color: #2446E6;
    color: #FFFFFF;
}

QPushButton#HelpBtn {
    background-color: #E0E7FF;
    color: #1E3A8A;
    border: none;
    border-radius: 10px;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
    padding: 0;
    font-size: 11px;
    font-weight: 800;
}
QPushButton#HelpBtn:hover {
    background-color: #F6C927;
    color: #0B1136;
}

/* Progress & Consoles */
QProgressBar {
    background-color: #E2E8F0;
    color: #0F172A;
    border: none;
    border-radius: 7px;
    text-align: center;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 700;
    min-height: 20px;
}
QProgressBar::chunk {
    background-color: #2446E6;
    border-radius: 7px;
}

QPlainTextEdit#ConsoleDark {
    background-color: #090E2E;
    color: #E2E8F0;
    border: 1px solid #243185;
    border-radius: 8px;
    padding: 8px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #94A3B8;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #2446E6;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""


def build_app_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0B1136"))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 14, 14)
    p.setPen(QPen(QColor("#F6C927"), 3.2))
    p.drawEllipse(QPointF(32, 32), 20, 20)
    p.setPen(QPen(QColor("#FB7185"), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(18, 46), QPointF(46, 18))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(32, 32), 4.5, 4.5)
    p.end()
    return QIcon(pix)


def banner_style(bg: str, fg: str, border: str) -> str:
    return (
        f"background-color: {bg}; color: {fg}; border: 1.5px solid {border}; "
        "border-radius: 9px; padding: 6px 12px; font-weight: 800;"
    )


class HermexLogoWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 36)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(18, 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#16216B"))
        p.drawEllipse(c, 16, 16)
        p.setPen(QPen(QColor("#F6C927"), 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, 13, 13)
        p.setPen(QPen(QColor("#FB7185"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(9.5, 26.5), QPointF(26.5, 9.5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(c, 3.0, 3.0)
        p.end()


class ThresholdBar(QWidget):
    """Thanh tien do truc quan co vach moc nguong (QBER / Muc sang L)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(9)
        self._ratio = 0.0
        self._thresh = 0.78
        self._state = "IDLE"

    def set_value(self, ratio: float, threshold: float, state: str = "IDLE"):
        self._ratio = max(0.0, min(1.0, float(ratio)))
        self._thresh = max(0.0, min(1.0, float(threshold)))
        self._state = state
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 1, self.width(), self.height() - 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1E296B"))
        p.drawRoundedRect(r, 4, 4)

        fill_colors = {
            "GREEN": QColor("#10B981"),
            "YELLOW": QColor("#F59E0B"),
            "RED": QColor("#FB7185"),
            "IDLE": QColor("#60A5FA"),
        }
        col = fill_colors.get(self._state, QColor("#60A5FA"))
        if self._ratio > 0.005:
            fw = max(6.0, r.width() * self._ratio)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(r.left(), r.top(), min(r.width(), fw), r.height()), 4, 4)

        tx = r.left() + r.width() * self._thresh
        p.setPen(QPen(QColor("#F6C927"), 2.0))
        p.drawLine(QPointF(tx, 0), QPointF(tx, self.height()))
        p.end()


class HelpInfoButton(QPushButton):
    """Nut '?' nho giai thich khai niem vat ly/mat ma ngan gon cho hoc sinh khi bam vao."""

    def __init__(self, title: str, explanation: str, parent=None):
        super().__init__("?", parent)
        self.setObjectName("HelpBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title = title
        self._explanation = explanation
        self.setToolTip(explanation)
        self.clicked.connect(self._show_popup)

    def _show_popup(self):
        QMessageBox.information(self, f"Giải thích nhanh — {self._title}", self._explanation)
