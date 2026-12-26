"""He thong mau sac 2 tong Alice/Bob & giao dien vuong vuc sac net ban goc cua Hermex."""
import os
import re
import time
from typing import Optional

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

ROLE_BG = {"Alice": "#B00E37", "Bob": "#1F2FBF"}

FONT_SCALES = {"small": 0.90, "medium": 1.00, "large": 1.15}
_ACTIVE_FONT_SCALE_KEY = "medium"


def get_font_scale_key() -> str:
    return _ACTIVE_FONT_SCALE_KEY


def get_font_scale() -> float:
    return FONT_SCALES.get(_ACTIVE_FONT_SCALE_KEY, 1.0)


def set_font_scale_key(key: str) -> float:
    global _ACTIVE_FONT_SCALE_KEY
    _ACTIVE_FONT_SCALE_KEY = key if key in FONT_SCALES else "medium"
    return FONT_SCALES[_ACTIVE_FONT_SCALE_KEY]


def fs(base_px: float) -> str:
    """Tra ve chuoi CSS font-size (px) da nhan theo he so co chu nguoi dung chon.

    Kem dau /*b..*/ ghi co goc de rescale_inline_fonts() doi co chu lai nhieu lan khong bi nhan chong."""
    val = round(float(base_px) * get_font_scale(), 1)
    return f"{val:g}px/*b{float(base_px):g}*/"


_INLINE_FONT_RE = re.compile(r"font-size:\s*([0-9]+(?:\.[0-9]+)?)px(?:/\*b([0-9.]+)\*/)?")


def scale_inline_qss(css: str) -> str:
    """Doi moi font-size px viet cung trong 1 stylesheet rieng theo co chu dang chon."""
    return _INLINE_FONT_RE.sub(lambda m: "font-size: " + fs(float(m.group(2) or m.group(1))), css)


class _InlineFontKeeper(QObject):
    """Giu dung co chu khi 1 nhan doi mau/doi stylesheet luc dang chay."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.StyleChange:
            css = obj.styleSheet()
            new = scale_inline_qss(css) if "font-size" in css else css
            if new != css:
                obj.setStyleSheet(new)
        return False


_FONT_KEEPER: Optional[_InlineFontKeeper] = None


def rescale_inline_fonts(root: QWidget) -> None:
    """Ap co chu nho/vua/lon cho ca cac nhan co font-size viet cung (truoc day chi QSS chung doi theo)."""
    global _FONT_KEEPER
    if _FONT_KEEPER is None:
        _FONT_KEEPER = _InlineFontKeeper()
    for w in root.findChildren(QWidget):
        css = w.styleSheet()
        if "font-size" not in css:
            continue
        new = scale_inline_qss(css)
        if new != css:
            w.setStyleSheet(new)
        w.removeEventFilter(_FONT_KEEPER)
        w.installEventFilter(_FONT_KEEPER)


def clear_inline_style(w: QWidget) -> None:
    """Xoa stylesheet rieng cua 1 nut. Qt khong tu ve lai mau cu khi chi goi setStyleSheet(""), phai polish lai."""
    if w.styleSheet():
        w.setStyleSheet("")
        w.style().unpolish(w)
        w.style().polish(w)
        w.update()


def fit_to_screen(win: QWidget) -> None:
    """Thu cua so vua man hinh dang dung (laptop 1366x768, phong to 125-150%) va keo vao trong man hinh."""
    scr = win.screen() or QApplication.primaryScreen()
    if scr is None:
        return
    area = scr.availableGeometry()
    max_w, max_h = max(480, area.width() - 8), max(360, area.height() - 40)  # 40 px cho thanh tieu de
    win.setMinimumSize(min(win.minimumWidth(), max_w), min(win.minimumHeight(), max_h))
    if win.width() > max_w or win.height() > max_h:
        win.resize(min(win.width(), max_w), min(win.height(), max_h))
        win.move(area.x() + (area.width() - win.width()) // 2, area.y() + 32)


def fpt(base_pt: float) -> int:
    """Tra ve co chu QFont (pt) da nhan theo he so co chu nguoi dung chon."""
    return max(7, int(round(float(base_pt) * get_font_scale())))


def _sprite_arrow_url(filename: str) -> str:
    sprites_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "sprites")
    return os.path.join(sprites_dir, filename).replace("\\", "/")


def build_hermex_qss(scale_key: Optional[str] = None) -> str:
    """Tra ve HERMEX_SHARP_QSS da scale toan bo font-size px theo he so co chu."""
    if scale_key is not None:
        set_font_scale_key(scale_key)
    factor = get_font_scale()
    qss = HERMEX_SHARP_QSS.replace("__ARROW_UP__", _sprite_arrow_url("arrow_up.png")).replace(
        "__ARROW_DOWN__", _sprite_arrow_url("arrow_down.png")
    )
    if abs(factor - 1.0) < 0.001:
        return qss

    def _repl(m: re.Match) -> str:
        val = float(m.group(1))
        return f"font-size: {round(val * factor, 1):g}px"

    return re.sub(r"font-size:\s*([0-9]+(?:\.[0-9]+)?)px", _repl, qss)

HERMEX_SHARP_QSS = """
QMainWindow {
    background-color: #B00E37;
}
QWidget#CentralRoot {
    background: transparent;
    color: #080B33;
    font-family: "Be Vietnam Pro", "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 13px;
}
QDialog {
    background-color: #EEF1FC;
    color: #080B33;
    font-family: "Be Vietnam Pro", "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    color: #080B33;
}
QCheckBox {
    color: #080B33;
    font-weight: 700;
    spacing: 6px;
}
QCheckBox:disabled {
    color: #8E96BC;
}

/* ScrollArea & TreeView giu nen sang sac net, khong bi Windows Dark Mode lan vao */
QScrollArea {
    background-color: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background-color: transparent;
}
QTreeWidget {
    background-color: #FFFFFF;
    color: #080B33;
    border: 2px solid #080B33;
    border-radius: 0px;
    font-size: 12px;
}
QTreeWidget::item {
    padding: 3px 2px;
    color: #080B33;
}
QTreeWidget::item:selected {
    background-color: #FFD43B;
    color: #080B33;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #080B33;
    border: 2px solid #080B33;
    selection-background-color: #2B2FE8;
    selection-color: #FFFFFF;
}

/* Top Bar Navy sau + duong ke vang sac net */
QFrame#TopBar {
    background-color: #080B33;
    border-bottom: 3px solid #FFD43B;
}
QLabel#BrandTitle {
    color: #FFFFFF;
    font-size: 20px;
    font-weight: 800;
    letter-spacing: 3px;
}
QLabel#BrandSub {
    color: #C9D0FF;
    font-size: 11.5px;
    font-weight: 600;
}

QFrame#RoleSegment {
    background-color: #101757;
    border: 1.5px solid #3846C4;
    border-radius: 0px;
}
QPushButton#RoleSegAlice, QPushButton#RoleSegBob, QPushButton#TopSegBtn {
    background-color: transparent;
    color: #C9D0FF;
    border: none;
    border-radius: 0px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 700;
    min-height: 22px;
}
QPushButton#RoleSegAlice:hover, QPushButton#RoleSegBob:hover, QPushButton#TopSegBtn:hover {
    background-color: #1C267E;
    color: #FFFFFF;
}
QPushButton#RoleSegAlice:checked {
    background-color: #FFD43B;
    color: #080B33;
    font-weight: 800;
}
QPushButton#RoleSegBob:checked {
    background-color: #8F9BFF;
    color: #080B33;
    font-weight: 800;
}
QPushButton#TopSegBtn:checked {
    background-color: #FFD43B;
    color: #080B33;
    font-weight: 800;
}

QPushButton#TopUtilBtn, QToolButton#TopUtilBtn {
    background-color: #131C7A;
    color: #FFD43B;
    border: 1.5px solid #3B47B8;
    border-radius: 0px;
    padding: 5px 10px;
    font-size: 11.5px;
    font-weight: 700;
}
QPushButton#TopUtilBtn:hover, QToolButton#TopUtilBtn:hover {
    background-color: #FFD43B;
    color: #080B33;
    border-color: #FFD43B;
}
QToolButton#TopUtilBtn::menu-indicator {
    image: none;
    width: 0px;
}
QMenu {
    background-color: #FFFFFF;
    color: #080B33;
    border: 2px solid #080B33;
    border-radius: 0px;
    padding: 4px;
    font-weight: 700;
}
QMenu::item {
    padding: 7px 14px;
    border-radius: 0px;
}
QMenu::item:selected {
    background-color: #FFD43B;
    color: #080B33;
}

QLabel#LanChipOk {
    background-color: #0E3326;
    color: #6FE3B4;
    border: 1.5px solid #28B485;
    border-radius: 0px;
    padding: 5px 10px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
}
QLabel#LanChipWarn {
    background-color: #2E2106;
    color: #FFD43B;
    border: 1.5px solid #B88B14;
    border-radius: 0px;
    padding: 5px 10px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
}
QLabel#LanChipOff {
    background-color: #101757;
    color: #C9D0FF;
    border: 1.5px solid #3B47B8;
    border-radius: 0px;
    padding: 5px 10px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
}
QLabel#ModeChipSolo {
    background-color: #FFD43B;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    padding: 4px 9px;
    font-size: 11px;
    font-weight: 800;
}
QLabel#ModeChipLan {
    background-color: #2B2FE8;
    color: #FFFFFF;
    border: 1.5px solid #8F9BFF;
    border-radius: 0px;
    padding: 4px 9px;
    font-size: 11px;
    font-weight: 800;
}

/* Cards vuong vuc vien dam #080B33 */
QFrame#SidebarCard, QFrame#LightCard {
    background-color: #FFFFFF;
    border: 2px solid #080B33;
    border-radius: 0px;
}
QFrame#DarkCard, QFrame#HeroChamber {
    background-color: #0B0F2E;
    border: 2px solid #FFD43B;
    border-radius: 0px;
}
QFrame#DarkSubCard {
    background-color: #080B33;
    border: 2px solid #080B33;
    border-radius: 0px;
}
QFrame#SoftBox {
    background-color: #F4F6FD;
    border: 1.5px solid #080B33;
    border-radius: 0px;
}
QFrame#CoachStrip {
    background-color: #FFF9DB;
    border: 2px solid #080B33;
    border-left: 6px solid #FFD43B;
    border-radius: 0px;
}

QFrame#StepDivider {
    background-color: #D8DFF0;
    max-height: 1px;
    min-height: 1px;
}
QLabel#StepBadge {
    background-color: #2B2FE8;
    color: #FFFFFF;
    border-radius: 0px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 800;
}
QLabel#SidebarHeading {
    color: #080B33;
    font-size: 12px;
    font-weight: 800;
    letter-spacing: 0.5px;
}
QLabel#FieldLabel {
    color: #1B224B;
    font-size: 12px;
    font-weight: 700;
}
QLabel#MutedNote {
    color: #4D5682;
    font-size: 11px;
    font-weight: 600;
}
QLabel#CardEyebrow {
    color: #2B2FE8;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.5px;
}
QLabel#DarkCardEyebrow {
    color: #FFD43B;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.5px;
}

/* KPI & Hero Step */
QLabel#HeroStep[stepState="idle"] {
    background-color: #11185E;
    color: #9EA9EE;
    border: 1.5px solid #2B3798;
    border-radius: 0px;
    padding: 5px 7px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#HeroStep[stepState="active"] {
    background-color: #FFD43B;
    color: #080B33;
    border: 1.5px solid #FFD43B;
    border-radius: 0px;
    padding: 5px 7px;
    font-size: 11px;
    font-weight: 800;
}
QLabel#HeroStep[stepState="done"] {
    background-color: #2B2FE8;
    color: #FFFFFF;
    border: 1.5px solid #8F9BFF;
    border-radius: 0px;
    padding: 5px 7px;
    font-size: 11px;
    font-weight: 800;
}
QLabel#HeroStep[stepState="error"] {
    background-color: #B00E37;
    color: #FFFFFF;
    border: 1.5px solid #FF6B86;
    border-radius: 0px;
    padding: 5px 7px;
    font-size: 11px;
    font-weight: 800;
}

QFrame#HeroKpiCard {
    background-color: #070A28;
    border: 1.5px solid #2E3BA8;
    border-left: 4px solid #FFD43B;
    border-radius: 0px;
}
QLabel#HeroKpiTitle {
    color: #9AA6F0;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.4px;
}
QLabel#HeroKpiValue {
    color: #FFFFFF;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 19px;
    font-weight: 800;
}
QLabel#HeroKpiSub {
    color: #AEB8F5;
    font-size: 10.5px;
    font-weight: 500;
}

/* Workspace Tabs vuong vuc theo phong cach goc (vang chon tren nen do/xanh) */
QTabWidget#WorkspaceTabs::pane {
    background-color: #FFFFFF;
    border: 2px solid #080B33;
    border-radius: 0px;
    top: -1px;
}
QTabWidget#WorkspaceTabs QTabBar {
    background: transparent;
}
QTabWidget#WorkspaceTabs QTabBar::tab {
    background-color: rgba(8, 11, 51, 0.35);
    color: #FFE4EA;
    border: 2px solid transparent;
    border-bottom: none;
    border-radius: 0px;
    padding: 9px 16px;
    margin-right: 4px;
    font-size: 12.5px;
    font-weight: 700;
}
QTabWidget#WorkspaceTabs QTabBar::tab:hover:!selected {
    color: #FFFFFF;
    border: 2px solid rgba(255, 255, 255, 0.55);
    border-bottom: none;
}
QTabWidget#WorkspaceTabs QTabBar::tab:selected {
    background-color: #FFD43B;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: none;
    font-weight: 800;
}

/* Inputs vuong */
QComboBox, QLineEdit, QSpinBox {
    background-color: #F7F9FF;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    padding: 4px 8px;
    min-height: 22px;
    font-weight: 600;
}
QSpinBox {
    padding-right: 22px;
}
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 20px;
    background-color: #EEF1FC;
    border-left: 1.5px solid #080B33;
    border-radius: 0px;
}
QSpinBox::up-button {
    subcontrol-position: top right;
    border-bottom: 1px solid #080B33;
}
QSpinBox::down-button {
    subcontrol-position: bottom right;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background-color: #FFD43B;
}
QSpinBox::up-button:pressed, QSpinBox::down-button:pressed {
    background-color: #DCE2FD;
}
QSpinBox::up-arrow {
    image: url("__ARROW_UP__");
    width: 10px;
    height: 10px;
}
QSpinBox::down-arrow {
    image: url("__ARROW_DOWN__");
    width: 10px;
    height: 10px;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
    background-color: #EEF1FC;
    border-left: 1.5px solid #080B33;
    border-radius: 0px;
}
QComboBox::drop-down:hover {
    background-color: #FFD43B;
}
QComboBox::down-arrow {
    image: url("__ARROW_DOWN__");
    width: 10px;
    height: 10px;
}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus {
    background-color: #FFFFFF;
    border: 2px solid #2B2FE8;
}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {
    background-color: #EEF1FA;
    color: #7A82AE;
    border-color: #CBD3EB;
}

/* Buttons vuong vuc, khoi cung */
QPushButton {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    padding: 6px 11px;
    font-weight: 700;
    min-height: 20px;
}
QPushButton:hover {
    background-color: #EEF1FF;
    color: #2B2FE8;
}
QPushButton:pressed {
    background-color: #DCE2FD;
}
QPushButton:disabled {
    background-color: #F1F3FA;
    color: #8E96BC;
    border-color: #CFD6ED;
}

QPushButton#SoftCobaltBtn {
    background-color: #E9EAFF;
    color: #1F2FBF;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    padding: 7px 11px;
    font-weight: 700;
}
QPushButton#SoftCobaltBtn:hover {
    background-color: #2B2FE8;
    color: #FFFFFF;
}
QPushButton#SoftCobaltBtn:checked {
    background-color: #2B2FE8;
    color: #FFFFFF;
}
QPushButton#SoftCobaltBtn:disabled {
    background-color: #F1F3FA;
    color: #8E96BC;
    border-color: #CFD6ED;
}

QPushButton#SegModeBtn {
    background-color: #FFFFFF;
    color: #232A52;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    padding: 7px 10px;
    font-weight: 700;
}
QPushButton#SegModeBtn:hover {
    background-color: #EEF1FF;
    color: #1F2FBF;
}
QPushButton#SegModeBtn:checked {
    background-color: #FFD43B;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: 3px solid #080B33;
    font-weight: 800;
}
QPushButton#SegModeBtn:disabled {
    background-color: #F1F3FA;
    color: #9AA2C4;
    border: 1.5px solid #CBD3EB;
}

QPushButton#PrimaryBtn {
    background-color: #FFD43B;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: 4px solid #080B33;
    border-radius: 0px;
    padding: 10px 14px;
    font-size: 13.5px;
    font-weight: 800;
}
QPushButton#PrimaryBtn:hover {
    background-color: #2B2FE8;
    color: #FFFFFF;
}
QPushButton#PrimaryBtn:pressed {
    border-bottom: 2px solid #080B33;
    padding-top: 12px;
    padding-bottom: 8px;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #E7E9F6;
    color: #7D85AD;
    border: 1.5px solid #C9D0EB;
}

QPushButton#DangerBtn {
    background-color: #B00E37;
    color: #FFFFFF;
    border: 2px solid #080B33;
    border-bottom: 4px solid #080B33;
    border-radius: 0px;
    padding: 10px 12px;
    font-weight: 800;
}
QPushButton#DangerBtn:hover {
    background-color: #FF2E55;
}
QPushButton#DangerBtn:pressed {
    border-bottom: 2px solid #080B33;
    padding-top: 12px;
    padding-bottom: 8px;
}
QPushButton#DangerBtn:disabled {
    background-color: #F1F3FA;
    color: #8E96BC;
    border: 1.5px solid #DCE2F2;
}

QPushButton#HelpQBtn {
    background-color: #FFD43B;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
    padding: 0;
    font-size: 11px;
    font-weight: 800;
}
QPushButton#HelpQBtn:hover {
    background-color: #FFFFFF;
    color: #2B2FE8;
}

/* Game HUD, Nut bam va Con dau vuong vuc sac net */
QFrame#GameDockCard {
    background-color: #FFFFFF;
    border: 2px solid #080B33;
    border-radius: 0px;
}
QFrame#GameHudBar {
    background-color: #080B33;
    border: 2px solid #FFD43B;
    border-radius: 0px;
}
QPushButton#GamePlusBtn {
    background-color: #ECFFF9;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: 4px solid #080B33;
    border-radius: 0px;
    padding: 10px 12px;
    font-size: 13px;
    font-weight: 800;
}
QPushButton#GamePlusBtn:checked {
    background-color: #00E5A8;
    color: #080B33;
}
QPushButton#GameCrossBtn {
    background-color: #FFFBEB;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: 4px solid #080B33;
    border-radius: 0px;
    padding: 10px 12px;
    font-size: 13px;
    font-weight: 800;
}
QPushButton#GameCrossBtn:checked {
    background-color: #FFD43B;
    color: #080B33;
}
QPushButton#StampGreenBtn {
    background-color: #00E5A8;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: 4px solid #080B33;
    border-radius: 0px;
    padding: 10px 10px;
    font-weight: 800;
}
QPushButton#StampGreenBtn:hover { background-color: #6FE3B4; }
QPushButton#StampYellowBtn {
    background-color: #FFD43B;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: 4px solid #080B33;
    border-radius: 0px;
    padding: 10px 10px;
    font-weight: 800;
}
QPushButton#StampYellowBtn:hover { background-color: #FFE47A; }
QPushButton#StampRedBtn {
    background-color: #FF2E55;
    color: #FFFFFF;
    border: 2px solid #080B33;
    border-bottom: 4px solid #080B33;
    border-radius: 0px;
    padding: 10px 10px;
    font-weight: 800;
}
QPushButton#StampRedBtn:hover { background-color: #B00E37; }
QPushButton#GamePlusBtn:pressed, QPushButton#GameCrossBtn:pressed,
QPushButton#StampGreenBtn:pressed, QPushButton#StampYellowBtn:pressed, QPushButton#StampRedBtn:pressed {
    border-bottom: 2px solid #080B33;
    padding-top: 12px;
    padding-bottom: 8px;
}
QPushButton#ScenarioPill {
    background-color: #0F175E;
    color: #D7DFFF;
    border: 1.5px solid #3C4BB8;
    border-radius: 0px;
    padding: 5px 9px;
    font-size: 11.5px;
    font-weight: 700;
}
QPushButton#ScenarioPill:hover {
    border-color: #FFD43B;
    color: #FFFFFF;
}
QPushButton#ScenarioPill:checked {
    background-color: #FFD43B;
    color: #080B33;
    border-color: #FFD43B;
    font-weight: 800;
}

/* Thanh truot QSlider vuong vuc 0px dong bo 100% ngon ngu thiet ke */
QSlider::groove:horizontal {
    height: 8px;
    background: #DCE2F8;
    border: 1.5px solid #080B33;
    border-radius: 0px;
}
QSlider::sub-page:horizontal {
    background: #2B2FE8;
    border: 1.5px solid #080B33;
    border-radius: 0px;
}
QSlider::handle:horizontal {
    background: #FFD43B;
    border: 2px solid #080B33;
    border-radius: 0px;
    width: 14px;
    margin: -5px 0;
}
QSlider::handle:horizontal:hover {
    background: #2B2FE8;
    border-color: #080B33;
}
QSlider::handle:horizontal:pressed {
    background: #080B33;
}

QProgressBar#LaserProgress {
    background-color: #080B33;
    color: #FFFFFF;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    text-align: center;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 700;
    min-height: 22px;
}
QProgressBar#LaserProgress::chunk {
    background-color: #2B44FF;
    border-radius: 0px;
}

QPlainTextEdit#LogConsole, QPlainTextEdit#PacketConsole {
    background-color: #050826;
    color: #E9ECFF;
    border: 1.5px solid #26318C;
    border-radius: 0px;
    padding: 8px;
    font-family: "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
}

QScrollBar:vertical {
    background: transparent;
    width: 9px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #3F4EC0;
    min-height: 24px;
    border-radius: 0px;
}
QScrollBar::handle:vertical:hover {
    background: #FFD43B;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

/* The Kien thuc Luong tu gon dep trong Sidebar */
QFrame#QuantumFactCard {
    background-color: #080B33;
    border: 2px solid #080B33;
    border-left: 4px solid #FFD43B;
    border-radius: 0px;
}
QFrame#QuantumFactCard QPushButton {
    background-color: #141C73;
    color: #FFFFFF;
    border: 1.5px solid #4A59B5;
    border-radius: 0px;
    padding: 3px 6px;
    font-size: 11px;
    font-weight: 800;
    min-height: 18px;
}
QFrame#QuantumFactCard QPushButton:hover {
    background-color: #FFD43B;
    color: #080B33;
    border-color: #FFD43B;
}
QFrame#QuantumFactCard QPushButton#FactMoreBtn {
    background-color: #FFD43B;
    color: #080B33;
    border: 1.5px solid #FFD43B;
}
QFrame#QuantumFactCard QPushButton#FactMoreBtn:hover {
    background-color: #00E5A8;
    border-color: #00E5A8;
}
"""


def add_hard_shadow(widget: QWidget, dy: int = 5) -> None:
    """Bo bong mem QGraphicsDropShadowEffect (gay giat tren may yeu), dung vien cung QSS 0% CPU."""
    _ = (widget, dy)


def banner_css(bg: str, fg: str, border: str) -> str:
    return (
        f"background-color: {bg}; color: {fg}; border: 2px solid {border}; "
        "border-radius: 0px; padding: 5px 10px; font-weight: 800;"
    )


def build_hermex_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#FFD43B"), 3))
    p.setBrush(QColor("#080B33"))
    p.drawRect(4, 4, 56, 56)
    p.setPen(QPen(QColor("#FFD43B"), 3))
    p.drawEllipse(QPointF(32, 32), 18, 18)
    p.setPen(QPen(QColor("#FF3B5C"), 3.2))
    p.drawLine(QPointF(18, 46), QPointF(46, 18))
    p.end()
    return QIcon(pix)


class RoleBackdrop(QWidget):
    """Nen chinh 2 mau doi lap theo vai tro: Alice do #B00E37 / Bob xanh #1F2FBF."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bg = ROLE_BG["Alice"]

    def set_role_color(self, role: str) -> None:
        self._bg = ROLE_BG.get(role, ROLE_BG["Alice"])
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self._bg))
        p.end()


class HermexLogoWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 36)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#FFD43B"), 2))
        p.setBrush(QColor("#131C7A"))
        p.drawRect(2, 2, 32, 32)
        p.setPen(QPen(QColor("#FFD43B"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(18, 18), 11, 11)
        p.setPen(QPen(QColor("#FF4D6A"), 2.4))
        p.drawLine(QPointF(10, 26), QPointF(26, 10))
        p.end()


class ThresholdBar(QWidget):
    """Thanh muc QBER / L vuong vuc truot em theo dt thuc (tu dung timer khi xong, an moc khi chua hieu chuan)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(9)
        self._ratio = 0.0
        self._cur_ratio = 0.0
        self._thresh = 0.78
        self._state = "IDLE"
        self._calibrated = False
        self._last_t = time.perf_counter()
        self._anim = QTimer(self)
        self._anim.setInterval(24)
        self._anim.timeout.connect(self._step)

    def set_calibrated(self, calibrated: bool, threshold: float = 0.78):
        self._calibrated = bool(calibrated)
        self._thresh = max(0.0, min(1.0, float(threshold)))
        self.update()

    def set_value(self, ratio: float, threshold: float, state: str = "IDLE"):
        self._ratio = max(0.0, min(1.0, float(ratio)))
        self._thresh = max(0.0, min(1.0, float(threshold)))
        self._state = state
        self._calibrated = True
        if self.isVisible():
            self._last_t = time.perf_counter()
            if not self._anim.isActive():
                self._anim.start()
        else:
            self._cur_ratio = self._ratio
        self.update()

    def _step(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.004, now - self._last_t))
        self._last_t = now
        diff = self._ratio - self._cur_ratio
        if abs(diff) < 0.004:
            self._cur_ratio = self._ratio
            self._anim.stop()
        else:
            self._cur_ratio += diff * min(1.0, dt * 11.0)
        self.update()

    def hideEvent(self, ev):
        self._anim.stop()
        self._cur_ratio = self._ratio
        super().hideEvent(ev)

    def paintEvent(self, _ev):
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#17206A"))
        p.drawRect(QRectF(0, 1, w, h - 2))

        cols = {
            "GREEN": QColor("#00E5A8"),
            "YELLOW": QColor("#FFD43B"),
            "RED": QColor("#FF4D6A"),
            "IDLE": QColor("#8F9BFF"),
        }
        p.setBrush(cols.get(self._state, QColor("#8F9BFF")))
        p.drawRect(QRectF(0, 1, w * self._cur_ratio, h - 2))
        if self._calibrated:
            tx = max(1.0, min(w - 2.0, w * self._thresh))
            p.setBrush(QColor("#FFD43B"))
            p.drawRect(QRectF(tx - 1.0, 0.0, 2.5, h))
        p.end()
