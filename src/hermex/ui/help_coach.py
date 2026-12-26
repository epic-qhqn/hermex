"""Nut '?' giai thich nhanh va Mini-Lab STEM 5 tab (Tu SGK den BB84, Chong chap & Malus, Diem mu 22.5, AES + Doan nhanh, Thu thach)."""
import hashlib
import math
import random
import time
from typing import Dict

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.qkd_engine import eve_expected
from .pixel_sprites import get_icon, get_sprite
from .theme import fit_to_screen, fpt, fs

from .quantum_cards import (
    CURIOSITY_QUIZZES,
    CURRICULUM_BRIDGE,
    HONEST_SCIENCE_NOTE,
    REAL_EXPERIMENTS_SUMMARY,
    STORY_CHAPTERS,
    get_concept,
)


class ConceptHelpButton(QPushButton):
    """Nut '?' vuong nho dat tai cac vi tri trong yeu de xem giai thich bat cu luc nao."""

    def __init__(self, title: str, short_text: str, with_minilab: bool = False, on_minilab=None, parent=None):
        super().__init__("?", parent)
        self.setObjectName("HelpQBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title = title
        self._text = short_text
        self._with_minilab = with_minilab
        self._on_minilab = on_minilab
        self.setToolTip(short_text)
        self.clicked.connect(self._open_info)

    def _open_info(self):
        box = QMessageBox(self)
        box.setWindowTitle(f"Giải thích nhanh - {self._title}")
        box.setText(self._text)
        box.setIcon(QMessageBox.Icon.Information)
        ml_btn = None
        if self._with_minilab and self._on_minilab is not None:
            ml_btn = box.addButton("Mở Mini-Lab tương tác", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Đã hiểu", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if ml_btn is not None and box.clickedButton() == ml_btn:
            self._on_minilab()


class _MalusVectorCanvas(QWidget):
    """Ve truc quan vector phan cuc Alice vs kinh do Bob + ty le truyen qua cos^2(dtheta)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(120)
        self.setMaximumHeight(140)
        self._a_deg = 45
        self._b_deg = 0

    def set_angles(self, a_deg: int, b_deg: int):
        self._a_deg = a_deg
        self._b_deg = b_deg
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#070B2A"))
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(1, 1, w - 2, h - 2))

        cx, cy = w * 0.28, h * 0.52
        r = min(44.0, h * 0.36)
        p.setPen(QPen(QColor("#334299"), 1.5))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QPen(QColor(150, 168, 255, 65), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))

        # Vector Bob (xanh ngoc) & Vector Alice (vang)
        for deg, col, wd in ((self._b_deg, "#00E5A8", 2.5), (self._a_deg, "#FFD43B", 3.2)):
            rad = math.radians(deg)
            dx, dy = math.sin(rad) * (r - 5), -math.cos(rad) * (r - 5)
            p.setPen(QPen(QColor(col), wd))
            p.drawLine(QPointF(cx - dx, cy - dy), QPointF(cx + dx, cy + dy))

        # Thanh quang ke ben phai
        d = abs(self._a_deg - self._b_deg)
        pct = (math.cos(math.radians(d)) ** 2) * 100.0
        bx = w * 0.52
        bw = w * 0.42
        p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(bx, 12, bw, 20), Qt.AlignmentFlag.AlignLeft, f"Cường độ qua kính Bob: {pct:.1f}%")
        bar_rect = QRectF(bx, 36, bw, 20)
        p.fillRect(bar_rect, QColor("#111952"))
        fill_col = "#00E5A8" if pct >= 85 else ("#FF2E55" if pct <= 15 else "#FFD43B")
        p.fillRect(QRectF(bx, 36, bw * (pct / 100.0), 20), QColor(fill_col))
        p.setPen(QPen(QColor("#FFFFFF"), 1.5))
        p.drawRect(bar_rect)

        p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        p.setPen(QColor("#CBD5FF"))
        p.drawText(
            QRectF(bx, 66, bw, 46),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            f"Alice (vàng): {self._a_deg}° | Bob (xanh): {self._b_deg}°\n"
            f"Δθ = {d}° -> cos²({d}°) = {pct:.1f}%",
        )
        p.end()


class _EveCurveCanvas(QWidget):
    """Ve duong cong cos^4(theta_E) truc quan hoa goc diem mu 22.5 deg."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(120)
        self.setMaximumHeight(140)
        self._eve_deg = 22.5
        self._t_l_pct = 78.0

    def set_state(self, eve_deg: float, t_l_pct: float = 78.0):
        self._eve_deg = eve_deg
        self._t_l_pct = t_l_pct
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#070B2A"))
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(1, 1, w - 2, h - 2))

        ml, mr, mt, mb = 42.0, 16.0, 16.0, 24.0
        pw, ph = max(20.0, w - ml - mr), max(20.0, h - mt - mb)

        # Duong nguong an toan L
        yl = mt + ph * (1.0 - self._t_l_pct / 100.0)
        p.setPen(QPen(QColor("#00E5A8"), 1.5, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(ml, yl), QPointF(w - mr, yl))
        p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        p.setPen(QColor("#00E5A8"))
        p.drawText(QRectF(w - 132, max(2.0, yl - 16), 118, 15), Qt.AlignmentFlag.AlignRight, f"Ngưỡng L {self._t_l_pct:.0f}%")

        # Ve duong cong trung binh L theo goc nghe len
        path = QPainterPath()
        for i in range(91):
            deg = float(i)
            avg = eve_expected(deg)[1]
            px = ml + (deg / 90.0) * pw
            py = mt + ph * (1.0 - avg / 100.0)
            if i == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)
        p.setPen(QPen(QColor("#FFD43B"), 2.2))
        p.drawPath(path)

        # Cham do danh dau vi tri Eve dang keo
        avg_e = eve_expected(self._eve_deg)[1]
        ex = ml + (self._eve_deg / 90.0) * pw
        ey = mt + ph * (1.0 - avg_e / 100.0)
        p.setPen(QPen(QColor("#FF2E55"), 2.0))
        p.drawLine(QPointF(ex, mt), QPointF(ex, h - mb))
        p.setBrush(QColor("#FF2E55"))
        p.drawRect(QRectF(ex - 4, ey - 4, 8, 8))

        p.setPen(QColor("#9AA6E0"))
        p.setFont(QFont("JetBrains Mono", 8))
        for deg in (0, 22.5, 45, 67.5, 90):
            tx = ml + (deg / 90.0) * pw
            p.drawText(QRectF(tx - 18, h - 20, 36, 16), Qt.AlignmentFlag.AlignCenter, f"{deg:g}°")
        p.drawText(QRectF(4, mt - 4, 34, 16), Qt.AlignmentFlag.AlignRight, "100%")
        p.drawText(QRectF(4, h - mb - 12, 34, 16), Qt.AlignmentFlag.AlignRight, "0%")
        p.end()


class _StoryStageWifi(QWidget):
    """Chang 1: Hoat canh Wi-Fi trong lop hoc - bam 'Thu gui tin' de thay Eve chep trom."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(215)
        self._prog = 0.0
        self._stolen = False
        self._done = False
        self._last_t = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

        self.btn_send = QPushButton("Thử gửi tin", self)
        self.btn_send.setIcon(get_icon("scroll"))
        self.btn_send.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send.setStyleSheet(
            "QPushButton { background: #FFD43B; color: #080B33; border: 2px solid #080B33; "
            "padding: 4px 12px; font-weight: 800; font-size: 11px; }"
            "QPushButton:hover { background: #FFE066; }"
        )
        self.btn_send.clicked.connect(self.trigger_send)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        bw, bh = 132, 30
        self.btn_send.setGeometry((self.width() - bw) // 2, self.height() - bh - 10, bw, bh)

    def trigger_send(self):
        self._prog = 0.0
        self._stolen = False
        self._done = False
        self._last_t = time.perf_counter()
        self.btn_send.setText("Đang gửi...")
        self._timer.start()
        self.update()

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.005, now - self._last_t))
        self._last_t = now
        self._prog += 0.96 * dt
        if self._prog >= 0.48:
            self._stolen = True
        if self._prog >= 1.0:
            self._prog = 1.0
            self._done = True
            self._timer.stop()
            self.btn_send.setText("Gửi lại thử")
        self.update()

    def stop_anim(self):
        self._timer.stop()

    def hideEvent(self, ev):
        self._timer.stop()
        super().hideEvent(ev)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#0C071E"))
        p.setPen(QPen(QColor("#B00E37"), 2.0))
        p.drawRect(QRectF(1, 1, w - 2, h - 2))

        # Duong Wi-Fi chung cua lop hoc
        wire_y = 92.0
        ax, bx, ex = 112.0, w - 112.0, w * 0.5
        p.setPen(QPen(QColor(148, 163, 224, 150), 2.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(ax + 26, wire_y), QPointF(bx - 26, wire_y))

        # Alice (trai)
        a_spr = get_sprite("alice_act" if self._prog > 0.0 and not self._done else "alice_0", scale=3)
        p.drawPixmap(int(ax - a_spr.width() * 0.5), int(wire_y - 34), a_spr)
        p.drawPixmap(int(ax + 12), int(wire_y + 12), get_sprite("laptop_red", scale=2))
        p.setFont(QFont("Be Vietnam Pro", fpt(10), QFont.Weight.Bold))
        p.setPen(QColor("#FF8FA3"))
        p.drawText(QRectF(20, wire_y - 62, 160, 22), Qt.AlignmentFlag.AlignCenter, "ALICE (Gửi)")

        # Bob (phai)
        b_spr = get_sprite("bob_act" if self._done else "bob_0", scale=3)
        p.drawPixmap(int(bx - b_spr.width() * 0.5), int(wire_y - 34), b_spr)
        p.drawPixmap(int(bx - 42), int(wire_y + 12), get_sprite("laptop_blue", scale=2))
        p.setPen(QColor("#93C5FD"))
        p.drawText(QRectF(w - 180, wire_y - 62, 160, 22), Qt.AlignmentFlag.AlignCenter, "BOB (Nhận)")

        # Eve (giua, nup duoi day Wi-Fi)
        pop_y = -18.0 if self._stolen else 0.0
        e_spr = get_sprite("eve_1" if self._stolen else "eve_0", scale=3)
        p.drawPixmap(int(ex - e_spr.width() * 0.5), int(wire_y + 10 + pop_y), e_spr)
        p.setPen(QColor("#FF6B86"))
        p.drawText(QRectF(ex - 90, wire_y + 56 + pop_y, 180, 20), Qt.AlignmentFlag.AlignCenter, "EVE (Ngồi bàn bên)")

        # Goi tin dang bay
        if self._prog > 0.0:
            px = (ax + 26) + ((bx - 26) - (ax + 26)) * self._prog
            sc = get_sprite("scroll", scale=2)
            p.drawPixmap(int(px - sc.width() * 0.5), int(wire_y - sc.height() * 0.5), sc)

        # Bong bong loi doc trom cua Eve
        if self._stolen:
            p.fillRect(QRectF(ex - 125, 10, 250, 32), QColor("#B00E37"))
            p.setPen(QPen(QColor("#FFD43B"), 1.8))
            p.drawRect(QRectF(ex - 125, 10, 250, 32))
            p.setFont(QFont("JetBrains Mono", fpt(10), QFont.Weight.Bold))
            p.setPen(QColor("#FFFFFF"))
            p.drawText(QRectF(ex - 121, 10, 242, 32), Qt.AlignmentFlag.AlignCenter, "EVE ĐỌC: MAT KHAU 2026!")

        if self._done:
            p.setFont(QFont("Be Vietnam Pro", fpt(10), QFont.Weight.Bold))
            p.setPen(QColor("#FFD43B"))
            p.drawText(QRectF(w - 245, 12, 229, 26), Qt.AlignmentFlag.AlignRight, "Bob vẫn tưởng tin an toàn!")
        else:
            p.setFont(QFont("Be Vietnam Pro", fpt(10)))
            p.setPen(QColor("#CBD5FF"))
            if not self._stolen:
                p.drawText(QRectF(20, 12, w - 40, 24), Qt.AlignmentFlag.AlignCenter, "Bấm 'Thử gửi tin' bên dưới xem chuyện gì xảy ra trên Wi-Fi thường.")
        p.end()


class _StoryStageQuantum(QWidget):
    """Chang 2: So sanh Co dien vs Luong tu co cong tac 'Cho Eve nhin trom'."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(215)
        self._eve_peek = False

        self.btn_peek = QPushButton("Cho Eve nhìn trộm", self)
        self.btn_peek.setCheckable(True)
        self.btn_peek.setIcon(get_icon("eve_0"))
        self.btn_peek.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_peek.setStyleSheet(
            "QPushButton { background: #141C73; color: #FFFFFF; border: 2px solid #00E5A8; "
            "padding: 4px 12px; font-weight: 800; font-size: 11px; }"
            "QPushButton:checked { background: #B00E37; color: #FFD43B; border: 2px solid #FFD43B; }"
        )
        self.btn_peek.toggled.connect(self._on_toggle)

    def _on_toggle(self, checked: bool):
        self._eve_peek = bool(checked)
        self.btn_peek.setText("Tắt Eve nhìn trộm" if checked else "Cho Eve nhìn trộm")
        self.update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        bw, bh = 164, 30
        self.btn_peek.setGeometry((self.width() - bw) // 2, self.height() - bh - 9, bw, bh)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#060E24"))
        p.setPen(QPen(QColor("#2B2FE8"), 2.0))
        p.drawRect(QRectF(1, 1, w - 2, h - 2))

        x1, x2 = 175.0, w - 190.0
        mid_x = (x1 + x2) * 0.5

        # Hang tren: Vat ly co dien (Wi-Fi)
        r_top = QRectF(14, 14, w - 28, 72)
        p.fillRect(r_top, QColor("#101A45"))
        p.setPen(QPen(QColor("#38BDF8"), 1.5))
        p.drawRect(r_top)
        p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
        p.setPen(QColor("#38BDF8"))
        p.drawText(QRectF(24, 24, 142, 48), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "VẬT LÝ CỔ ĐIỂN\nTin nhắn Wi-Fi")
        p.setPen(QPen(QColor("#38BDF8"), 2.5))
        p.drawLine(QPointF(x1, 50), QPointF(x2, 50))
        if self._eve_peek:
            p.drawPixmap(int(mid_x - 16), 22, get_sprite("eve_1", scale=2))
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#CBD5FF"))
        msg_top = "Eve chép y hệt\nBob không hề biết!" if self._eve_peek else "Gói tin đi thẳng\nnguyên vẹn tới Bob"
        p.drawText(QRectF(x2 + 12, 22, 162, 54), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, msg_top)

        # Hang duoi: Vat ly luong tu (photon)
        r_bot = QRectF(14, 98, w - 28, 72)
        p.fillRect(r_bot, QColor("#2B0D24" if self._eve_peek else "#072E2A"))
        p.setPen(QPen(QColor("#FF2E55" if self._eve_peek else "#00E5A8"), 1.8))
        p.drawRect(r_bot)
        p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
        p.setPen(QColor("#FF8FA3" if self._eve_peek else "#00E5A8"))
        p.drawText(QRectF(24, 108, 142, 48), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "THẾ GIỚI LƯỢNG TỬ\nHạt sáng (photon)")

        # Song sin photon truoc va sau Eve
        path1 = QPainterPath()
        for i in range(0, int(mid_x - x1) + 1, 3):
            px = x1 + i
            py = 134.0 + math.sin(i * 0.14) * 14.0
            path1.moveTo(px, py) if i == 0 else path1.lineTo(px, py)
        p.setPen(QPen(QColor("#00E5A8"), 2.4))
        p.drawPath(path1)

        path2 = QPainterPath()
        for i in range(0, int(x2 - mid_x) + 1, 3):
            px = mid_x + i
            if self._eve_peek:
                py = 134.0 + (15.0 if (i // 9) % 2 == 0 else -15.0)
            else:
                py = 134.0 + math.sin((mid_x - x1 + i) * 0.14) * 14.0
            path2.moveTo(px, py) if i == 0 else path2.lineTo(px, py)
        p.setPen(QPen(QColor("#FF2E55" if self._eve_peek else "#00E5A8"), 2.4))
        p.drawPath(path2)

        if self._eve_peek:
            p.drawPixmap(int(mid_x - 16), 104, get_sprite("eve_busted", scale=2))
            p.drawPixmap(int(mid_x + 22), 104, get_sprite("alarm", scale=1))

        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#FFE58F" if self._eve_peek else "#00E5A8"))
        msg_bot = "Tia bị biến dạng ngay!\nBật Đèn Đỏ hủy khóa!" if self._eve_peek else "Tia sáng nguyên vẹn\nAn toàn · Đèn Xanh"
        p.drawText(QRectF(x2 + 12, 106, 162, 54), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, msg_bot)
        p.end()


class _StoryStageBB84(QWidget):
    """Chang 3: Mini sa ban BB84 tuong tac - xoay kinh Bob de thu Sifting."""

    _ALICE_PRESETS = ((45, "Chéo × (45°)"), (0, "Thẳng + (0°)"), (135, "Chéo × (135°)"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(215)
        self._a_idx = 0
        self._bob_deg = 0

        self.btn_plus = QPushButton("Thẳng +", self)
        self.btn_plus.setCheckable(True)
        self.btn_plus.setChecked(True)
        self.btn_plus.clicked.connect(lambda: self._set_bob(0))

        self.btn_cross = QPushButton("Chéo ×", self)
        self.btn_cross.setCheckable(True)
        self.btn_cross.clicked.connect(lambda: self._set_bob(45))

        self.btn_next_a = QPushButton("Đổi tia Alice", self)
        self.btn_next_a.clicked.connect(self._next_alice)

        self._style_btns()

    def _set_bob(self, deg: int):
        self._bob_deg = deg
        self.btn_plus.setChecked(deg == 0)
        self.btn_cross.setChecked(deg == 45)
        self._style_btns()
        self.update()

    def _next_alice(self):
        self._a_idx = (self._a_idx + 1) % len(self._ALICE_PRESETS)
        self.update()

    def _style_btns(self):
        for b, active in ((self.btn_plus, self._bob_deg == 0), (self.btn_cross, self._bob_deg == 45)):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if active:
                b.setStyleSheet("background: #FFD43B; color: #080B33; border: 2px solid #080B33; font-weight: 800; font-size: 11px;")
            else:
                b.setStyleSheet("background: #141C73; color: #DCE2FF; border: 1.5px solid #3948B8; font-weight: 700; font-size: 11px;")
        self.btn_next_a.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next_a.setStyleSheet("background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; font-weight: 700; font-size: 11px;")

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        w, h = self.width(), self.height()
        self.btn_next_a.setGeometry(24, h - 38, 120, 28)
        self.btn_plus.setGeometry(w // 2 - 96, h - 38, 92, 28)
        self.btn_cross.setGeometry(w // 2 + 4, h - 38, 92, 28)

    def _draw_dial(self, p: QPainter, cx: float, cy: float, r: float, deg: int, rim: str, label: str):
        p.setBrush(QColor("#111952"))
        p.setPen(QPen(QColor(rim), 2.4))
        p.drawEllipse(QPointF(cx, cy), r, r)
        rad = math.radians(deg)
        dx, dy = math.sin(rad) * (r - 6), -math.cos(rad) * (r - 6)
        p.setPen(QPen(QColor("#FFD43B"), 3.2))
        p.drawLine(QPointF(cx - dx, cy - dy), QPointF(cx + dx, cy + dy))
        p.setFont(QFont("Be Vietnam Pro", fpt(9.5), QFont.Weight.Bold))
        p.setPen(QColor(rim))
        p.drawText(QRectF(cx - 86, cy - r - 24, 172, 20), Qt.AlignmentFlag.AlignCenter, label)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#080B33"))
        p.setPen(QPen(QColor("#FFD43B"), 2.0))
        p.drawRect(QRectF(1, 1, w - 2, h - 2))

        a_deg, a_name = self._ALICE_PRESETS[self._a_idx]
        d = abs(a_deg - self._bob_deg)
        pct = (math.cos(math.radians(d)) ** 2) * 100.0
        same_basis = (a_deg in (0, 90)) == (self._bob_deg == 0)

        ax, bx, cy = 115.0, w * 0.5, 92.0
        # Tia sang noi Alice -> Bob
        beam_col = QColor("#00E5A8") if same_basis else QColor("#FFD43B")
        p.setPen(QPen(beam_col, 3.0))
        p.drawLine(QPointF(ax + 40, cy), QPointF(bx - 40, cy))
        self._draw_dial(p, ax, cy, 38.0, a_deg, "#FF8FA3", f"ALICE: {a_name}")
        self._draw_dial(p, bx, cy, 38.0, self._bob_deg, "#93C5FD", f"BOB: {'Thẳng +' if self._bob_deg == 0 else 'Chéo ×'}")

        # Quang ke & Ket luan Sifting ben phai
        mx = w * 0.63
        mw = w - mx - 20.0
        p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(mx, 44, mw, 22), Qt.AlignmentFlag.AlignLeft, f"Độ sáng qua kính: {pct:.0f}%")
        bar_r = QRectF(mx, 70, mw, 22)
        p.fillRect(bar_r, QColor("#111952"))
        fill_c = "#00E5A8" if same_basis else "#FFD43B"
        p.fillRect(QRectF(mx, 70, mw * (pct / 100.0), 22), QColor(fill_c))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#FFFFFF"), 1.5))
        p.drawRect(bar_r)

        p.drawPixmap(int(mx), 102, get_sprite("key" if same_basis else "shield", scale=2))
        verdict = "KHỚP KIỂU -> GIỮ LÀM KHÓA!" if same_basis else "LỆCH KIỂU (50/50)\nBỎ LƯỢT NÀY ĐI!"
        p.setFont(QFont("Be Vietnam Pro", fpt(10), QFont.Weight.Bold))
        p.setPen(QColor(fill_c))
        p.drawText(QRectF(mx + 38, 98, mw - 38, 48), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, verdict)

        p.setFont(QFont("Be Vietnam Pro", fpt(9.5)))
        p.setPen(QColor("#CBD5FF"))
        p.drawText(QRectF(20, 148, w - 40, 22), Qt.AlignmentFlag.AlignCenter, "Thử bấm Thẳng + hoặc Chéo × rồi Đổi tia Alice để tự cảm nhận quy tắc lọc khóa BB84!")
        p.end()


class _StoryStageLaunch(QWidget):
    """Chang 4: Ban do HERMEX + 3 the chon nhanh noi muon bat dau."""

    start_tab_selected = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(215)
        self._selected = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        # Dai so do ban hoc gon gang
        top = QFrame()
        top.setStyleSheet("QFrame { background: #070B2A; border: 2px solid #00E5A8; }")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(12, 8, 12, 8)
        tl.setSpacing(10)
        for text, col in (
            ("Hộp Alice\nLaser đỏ + Kính", "#FF8FA3"),
            ("->", "#FFD43B"),
            ("Khe giữa\nTay / Eve 22,5°", "#FFD43B"),
            ("->", "#FFD43B"),
            ("Hộp Bob\nKính + Cảm biến", "#93C5FD"),
        ):
            lbl = QLabel(text)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"color: {col}; border: none; font-size: 11px; font-weight: 800;")
            tl.addWidget(lbl, stretch=0 if text == "->" else 1)
        lay.addWidget(top)

        # 3 the chon diem xuat phat
        row = QHBoxLayout()
        row.setSpacing(8)
        self._cards = []
        items = (
            (0, "key", "1. Tự tạo khóa", "Thử kênh sạch,\ntay che && Eve 22,5°"),
            (1, "shield", "2. Vào chơi game", "Gác tia, làm Eve\n&& chơi mạch thật"),
            (2, "padlock", "3. Khóa tin nhắn", "Thử tin thường &&\nảnh nhiễu AES-256"),
        )
        for tab_idx, icon_name, title, desc in items:
            btn = QPushButton(f"{title}\n{desc}")
            btn.setIcon(get_icon(icon_name, size=24))
            btn.setMinimumHeight(92)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, t=tab_idx: self._pick(t))
            self._cards.append((tab_idx, btn))
            row.addWidget(btn, stretch=1)
        lay.addLayout(row, stretch=1)
        self._refresh()

    def _pick(self, tab_idx: int):
        self._selected = tab_idx
        self._refresh()
        self.start_tab_selected.emit(tab_idx)

    def _refresh(self):
        for tab_idx, btn in self._cards:
            if tab_idx == self._selected:
                btn.setStyleSheet(
                    "QPushButton { background: #00E5A8; color: #080B33; border: 2px solid #080B33; "
                    "padding: 8px; font-size: 11.5px; font-weight: 800; text-align: center; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: #EEF1FC; color: #080B33; border: 2px solid #080B33; "
                    "padding: 8px; font-size: 11.5px; font-weight: 700; text-align: center; }"
                    "QPushButton:hover { background: #DDE5FF; }"
                )


class StoryIntroDialog(QDialog):
    """Cau chuyen nhap mon 4 chuong: moi chuong 1 giao dien & tuong tac rieng biet."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Câu chuyện lượng tử - Khởi đầu cùng HERMEX")
        self.resize(840, 610)
        self._idx = 0
        self.selected_start_tab = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        # Dai 4 chuong co the bam chuyen nhanh
        pill_row = QHBoxLayout()
        pill_row.setSpacing(6)
        self._pills = []
        for i, ch in enumerate(STORY_CHAPTERS):
            b = QPushButton(str(ch["pill"]))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, idx=i: self._go(idx))
            self._pills.append(b)
            pill_row.addWidget(b, stretch=1)
        lay.addLayout(pill_row)

        # 4 san khau tuong tac khac biet hoan toan
        self.stage_stack = QStackedWidget()
        self.stage_ch1 = _StoryStageWifi()
        self.stage_ch2 = _StoryStageQuantum()
        self.stage_ch3 = _StoryStageBB84()
        self.stage_ch4 = _StoryStageLaunch()
        self.stage_ch4.start_tab_selected.connect(self._on_start_tab_picked)
        self.btn_ch1_send = self.stage_ch1.btn_send
        self.btn_ch2_peek = self.stage_ch2.btn_peek
        self.btn_ch3_plus = self.stage_ch3.btn_plus
        self.btn_ch3_cross = self.stage_ch3.btn_cross
        self.btn_ch3_next = self.stage_ch3.btn_next_a
        for st in (self.stage_ch1, self.stage_ch2, self.stage_ch3, self.stage_ch4):
            self.stage_stack.addWidget(st)
        lay.addWidget(self.stage_stack)

        self.story_card = QFrame()
        self.story_card.setObjectName("LightCard")
        cl = QVBoxLayout(self.story_card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(6)
        self.title_lbl = QLabel("")
        self.title_lbl.setStyleSheet(f"font-size: {fs(18)}; font-weight: 800; color: #080B33;")
        self.body_lbl = QLabel("")
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setStyleSheet(f"font-size: {fs(15)}; color: #1E2447;")
        self.takeaway_lbl = QLabel("")
        self.takeaway_lbl.setWordWrap(True)
        self.takeaway_lbl.setStyleSheet(
            f"background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            f"padding: 7px 10px; font-size: {fs(13.5)}; font-weight: 800;"
        )
        cl.addWidget(self.title_lbl)
        cl.addWidget(self.body_lbl)
        cl.addWidget(self.takeaway_lbl)
        lay.addWidget(self.story_card, stretch=1)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.chk_dont_show = QCheckBox("Không hiện lại lần sau")
        self.chk_dont_show.setChecked(False)
        self.chk_dont_show.setStyleSheet(f"font-size: {fs(12.5)}; font-weight: 700; color: #080B33;")
        self.btn_skip = QPushButton("Bỏ qua")
        self.btn_skip.clicked.connect(self.reject)
        self.btn_prev = QPushButton("Trước")
        self.btn_prev.clicked.connect(lambda: self._go(self._idx - 1))
        self.btn_next = QPushButton("Tiếp ->")
        self.btn_next.setObjectName("PrimaryBtn")
        self.btn_next.clicked.connect(self._next)
        foot.addWidget(self.chk_dont_show)
        foot.addSpacing(8)
        foot.addWidget(self.btn_skip)
        foot.addStretch(1)
        foot.addWidget(self.btn_prev)
        foot.addWidget(self.btn_next)
        lay.addLayout(foot)

        self._render()

    @property
    def dont_show_again(self) -> bool:
        return bool(self.chk_dont_show.isChecked())

    def _on_start_tab_picked(self, tab_idx: int):
        self.selected_start_tab = int(tab_idx)

    def _go(self, idx: int):
        self.stage_ch1.stop_anim()
        self._idx = max(0, min(len(STORY_CHAPTERS) - 1, int(idx)))
        self._render()

    def _next(self):
        if self._idx + 1 >= len(STORY_CHAPTERS):
            self.accept()
        else:
            self._go(self._idx + 1)

    def _render(self):
        ch = STORY_CHAPTERS[self._idx]
        accent = str(ch.get("accent", "#FFD43B"))
        self.stage_stack.setCurrentIndex(self._idx)
        self.story_card.setStyleSheet(f"QFrame#LightCard {{ border-left: 5px solid {accent}; }}")
        self.title_lbl.setText(str(ch["title"]))
        self.body_lbl.setText(str(ch["body"]))
        self.takeaway_lbl.setText(str(ch["takeaway"]))
        self.btn_prev.setEnabled(self._idx > 0)
        self.btn_next.setText("Bắt đầu ngay!" if self._idx == len(STORY_CHAPTERS) - 1 else "Tiếp ->")
        for i, b in enumerate(self._pills):
            if i == self._idx:
                fg = "#FFFFFF" if accent in ("#B00E37", "#2B2FE8") else "#080B33"
                b.setStyleSheet(
                    f"background: {accent}; color: {fg}; border: 2px solid #080B33; "
                    "padding: 5px 4px; font-size: 11px; font-weight: 800;"
                )
            elif i < self._idx:
                b.setStyleSheet(
                    "background: #00E5A8; color: #080B33; border: 1.5px solid #080B33; "
                    "padding: 5px 4px; font-size: 11px; font-weight: 700;"
                )
            else:
                b.setStyleSheet(
                    "background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; "
                    "padding: 5px 4px; font-size: 11px; font-weight: 700;"
                )

    def closeEvent(self, event):
        self.stage_ch1.stop_anim()
        super().closeEvent(event)


class _SuperpositionCoinCanvas(QWidget):
    """Mo phong ban tung hat photon qua kinh phan cuc de hieu Chong chap 50/50 & Sup do."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(178)
        self._a_deg = 45
        self._b_deg = 0
        self._passed = 0
        self._blocked = 0
        self._dots: list[bool] = []
        self._last_msg = "Bấm 'Bắn 1 hạt' để thấy hiện tượng tung đồng xu 50/50 khi hạt sáng nghiêng 45° gặp kính thẳng 0°."

    def set_angles(self, a_deg: int, b_deg: int):
        if a_deg != self._a_deg or b_deg != self._b_deg:
            self._a_deg = int(a_deg)
            self._b_deg = int(b_deg)
            self.reset_tally()

    def reset_tally(self):
        self._passed = 0
        self._blocked = 0
        self._dots.clear()
        d = abs(self._a_deg - self._b_deg) % 180
        if d > 90:
            d = 180 - d
        if 30 <= d <= 60:
            self._last_msg = "Đang ở trạng thái CHỒNG CHẬP: bấm 'Bắn 1 hạt' vài lần rồi 'Bắn 20 hạt' xem kết quả!"
        elif d <= 15:
            self._last_msg = "Cùng hướng: hạt sáng lọt qua gần như 100%, chắc chắn đọc được bit 0."
        elif d >= 75:
            self._last_msg = "Vuông góc: hạt sáng bị chặn gần hết, chắc chắn đọc được bit 1."
        else:
            self._last_msg = f"Lệch {d}°: xác suất lọt qua là cos²({d}°) = {(math.cos(math.radians(d)) ** 2) * 100:.0f}%."
        self.update()

    def shoot(self, n: int = 1):
        d = abs(self._a_deg - self._b_deg)
        p_pass = math.cos(math.radians(d)) ** 2
        last_ok = True
        for _ in range(max(1, int(n))):
            ok = random.random() < p_pass
            last_ok = ok
            if ok:
                self._passed += 1
            else:
                self._blocked += 1
            self._dots.append(ok)
        if len(self._dots) > 40:
            self._dots = self._dots[-40:]
        if n == 1:
            if last_ok:
                self._last_msg = (
                    f"Hạt vừa bắn: LỌT QUA! Sau khi qua kính {self._b_deg}°, "
                    f"nó bị nắn thành hướng {self._b_deg}° luôn (quên góc {self._a_deg}° ban đầu)."
                )
            else:
                self._last_msg = f"Hạt vừa bắn: BỊ CHẶN bởi kính {self._b_deg}°!"
        else:
            tot = max(1, self._passed + self._blocked)
            pct_emp = (self._passed / tot) * 100.0
            self._last_msg = (
                f"Đã bắn {tot} hạt -> Lọt {self._passed} ({pct_emp:.0f}%) | Chặn {self._blocked} "
                f"(Lý thuyết Malus: {p_pass * 100:.0f}%)."
            )
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#070B2A"))
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(1, 1, w - 2, h - 2))

        d = abs(self._a_deg - self._b_deg) % 180
        if d > 90:
            d = 180 - d
        is_sup = 30 <= d <= 60
        p_pass = math.cos(math.radians(d)) ** 2

        cy = 76.0
        ax = 96.0
        bx = w * 0.44
        r = 30.0

        # Tia sang Alice -> Bob
        p.setPen(QPen(QColor("#FFD43B") if is_sup else QColor("#00E5A8"), 2.4, Qt.PenStyle.DashLine if is_sup else Qt.PenStyle.SolidLine))
        p.drawLine(QPointF(ax + r + 4, cy), QPointF(bx - r - 4, cy))

        # Vong Alice
        p.setBrush(QColor("#111952"))
        p.setPen(QPen(QColor("#FFD43B"), 2.2))
        p.drawEllipse(QPointF(ax, cy), r, r)
        ra = math.radians(self._a_deg)
        p.setPen(QPen(QColor("#FFD43B"), 3.0))
        p.drawLine(QPointF(ax - math.sin(ra) * 22, cy + math.cos(ra) * 22), QPointF(ax + math.sin(ra) * 22, cy - math.cos(ra) * 22))
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#FFD43B"))
        p.drawText(QRectF(ax - 62, cy - r - 20, 124, 16), Qt.AlignmentFlag.AlignCenter, f"Hạt sáng: {self._a_deg}°")

        # Vong Bob (kinh do)
        p.setBrush(QColor("#111952"))
        p.setPen(QPen(QColor("#38BDF8"), 2.2))
        p.drawEllipse(QPointF(bx, cy), r, r)
        rb = math.radians(self._b_deg)
        p.setPen(QPen(QColor("#00E5A8"), 3.0))
        p.drawLine(QPointF(bx - math.sin(rb) * 22, cy + math.cos(rb) * 22), QPointF(bx + math.sin(rb) * 22, cy - math.cos(rb) * 22))
        p.setPen(QColor("#93C5FD"))
        p.drawText(QRectF(bx - 62, cy - r - 20, 124, 16), Qt.AlignmentFlag.AlignCenter, f"Kính Bob: {self._b_deg}°")

        if is_sup:
            p.fillRect(QRectF(ax + 38, cy - 26, bx - ax - 76, 18), QColor("#4A3400"))
            p.setPen(QColor("#FFD43B"))
            p.setFont(QFont("JetBrains Mono", 7, QFont.Weight.Bold))
            p.drawText(QRectF(ax + 38, cy - 26, bx - ax - 76, 18), Qt.AlignmentFlag.AlignCenter, "CHỒNG CHẬP 50/50")

        # 2 ro hung ket qua ben phai
        rx = w * 0.56
        rw = w - rx - 18.0
        tot = self._passed + self._blocked
        emp_pct = (self._passed / tot * 100.0) if tot > 0 else 0.0

        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#00E5A8"))
        p.drawText(QRectF(rx, 24, rw, 16), Qt.AlignmentFlag.AlignLeft, f"Lọt qua (Bit 0): {self._passed} hạt")
        b1 = QRectF(rx, 42, rw, 18)
        p.fillRect(b1, QColor("#111952"))
        if tot > 0:
            p.fillRect(QRectF(rx, 42, rw * (self._passed / tot), 18), QColor("#00E5A8"))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#00E5A8"), 1.2))
        p.drawRect(b1)

        p.setPen(QColor("#FF6B86"))
        p.drawText(QRectF(rx, 68, rw, 16), Qt.AlignmentFlag.AlignLeft, f"Bị chặn (Bit 1): {self._blocked} hạt")
        b2 = QRectF(rx, 86, rw, 18)
        p.fillRect(b2, QColor("#111952"))
        if tot > 0:
            p.fillRect(QRectF(rx, 86, rw * (self._blocked / tot), 18), QColor("#FF2E55"))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#FF2E55"), 1.2))
        p.drawRect(b2)

        # Hang cham lich su hat da ban (toi da 40 cham)
        if self._dots:
            dot_x = rx
            for ok in self._dots[-30:]:
                p.fillRect(QRectF(dot_x, 112, 6, 8), QColor("#00E5A8" if ok else "#FF2E55"))
                dot_x += 8.0
                if dot_x > rx + rw - 8:
                    break
        else:
            p.setPen(QColor("#9AA6E0"))
            p.setFont(QFont("Be Vietnam Pro", 8))
            p.drawText(QRectF(rx, 110, rw, 16), Qt.AlignmentFlag.AlignLeft, f"Lý thuyết cos²({d}°) = {p_pass * 100:.0f}% lọt qua")

        # Thanh thong bao ket qua hat vua ban o day
        bar_msg = QRectF(12, h - 38, w - 24, 28)
        p.fillRect(bar_msg, QColor("#101A45"))
        p.setPen(QPen(QColor("#FFD43B"), 1.2))
        p.drawRect(bar_msg)
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor("#FFE58F"))
        p.drawText(QRectF(20, h - 38, w - 40, 28), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._last_msg)
        p.end()


class _SiftingMiniGameWidget(QFrame):
    """Mini-game tu loc khoa BB84 4 luot ngay trong Tab 1."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("LightCard")
        self.setStyleSheet("QFrame#LightCard { border-left: 4px solid #FFD43B; }")
        self._rounds = (
            ("Lượt 1", "Thẳng +", "0", "Thẳng +", True),
            ("Lượt 2", "Chéo ×", "1", "Thẳng +", False),
            ("Lượt 3", "Chéo ×", "0", "Chéo ×", True),
            ("Lượt 4", "Thẳng +", "1", "Chéo ×", False),
        )
        self._choices = [True, True, True, True]  # True = Giu, False = Bo

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        t = QLabel("Thử tay lọc khóa BB84 (bấm chọn Giữ hoặc Bỏ cho 4 lượt):")
        t.setStyleSheet("font-weight: 800; font-size: 12px; color: #080B33;")
        self.btn_check = QPushButton("Kiểm tra")
        self.btn_check.setObjectName("PrimaryBtn")
        self.btn_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check.clicked.connect(self.check_answers)
        hdr.addWidget(t, stretch=1)
        hdr.addWidget(self.btn_check)
        lay.addLayout(hdr)

        grid = QHBoxLayout()
        grid.setSpacing(8)
        self._btns: list[QPushButton] = []
        for i, (rname, ab, abit, bb, _keep) in enumerate(self._rounds):
            col = QFrame()
            col.setStyleSheet("QFrame { background: #F4F6FF; border: 1.5px solid #080B33; }")
            cl = QVBoxLayout(col)
            cl.setContentsMargins(6, 6, 6, 6)
            cl.setSpacing(4)
            l1 = QLabel(rname)
            l1.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l1.setStyleSheet("border: none; font-weight: 800; font-size: 11px; color: #1F2FBF;")
            l2 = QLabel(f"Alice: {ab}\nBob: {bb}")
            l2.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l2.setStyleSheet("border: none; font-size: 10.5px; color: #080B33; font-weight: 600;")
            btn = QPushButton("Giữ")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, idx=i: self._toggle(idx))
            self._btns.append(btn)
            cl.addWidget(l1)
            cl.addWidget(l2)
            cl.addWidget(btn)
            grid.addWidget(col, stretch=1)
        lay.addLayout(grid)

        self.feedback = QLabel("Mẹo: Chỉ giữ những lượt Alice và Bob đặt kính CÙNG KIỂU.")
        self.feedback.setWordWrap(True)
        self.feedback.setStyleSheet("font-size: 11px; font-weight: 700; color: #1E2447;")
        lay.addWidget(self.feedback)
        self._refresh_btns()

    def _toggle(self, idx: int):
        self._choices[idx] = not self._choices[idx]
        self._refresh_btns()

    def _refresh_btns(self):
        for i, b in enumerate(self._btns):
            keep = self._choices[i]
            b.setText("Giữ" if keep else "Bỏ")
            if keep:
                b.setStyleSheet("background: #00E5A8; color: #080B33; border: 1.5px solid #080B33; padding: 3px; font-weight: 800;")
            else:
                b.setStyleSheet("background: #E2E8F0; color: #475569; border: 1.5px solid #080B33; padding: 3px; font-weight: 700;")

    def check_answers(self) -> bool:
        ok_all = all(self._choices[i] == self._rounds[i][4] for i in range(4))
        if ok_all:
            self.feedback.setText(
                "Chuẩn rồi! Giữ Lượt 1 (bit 0) và Lượt 3 (bit 0) -> ra khóa '00'. "
                "Lưu ý: qua Wi-Fi hai bên chỉ nói tên kính (+ / ×), không hề đọc số 0 hay 1!"
            )
            self.feedback.setStyleSheet("font-size: 11px; font-weight: 800; color: #047857;")
        else:
            wrong = [self._rounds[i][0] for i in range(4) if self._choices[i] != self._rounds[i][4]]
            self.feedback.setText(
                f"Xem lại {', '.join(wrong)} nhé! Cứ trùng kiểu kính (+ với + hoặc × với ×) là Giữ, khác kiểu là Bỏ."
            )
            self.feedback.setStyleSheet("font-size: 11px; font-weight: 800; color: #B00E37;")
        return ok_all


class _MiniAesScramblerWidget(QFrame):
    """Tu go 1 cau bat ky de thay khoa anh sang bien chu thanh ma roi (avalanche effect)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("HeroChamber")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        in_row = QHBoxLayout()
        in_row.setSpacing(6)
        lbl = QLabel("Thử gõ câu của bạn:")
        lbl.setStyleSheet("color: #FFD43B; font-weight: 800; font-size: 11.5px;")
        self.edit = QLineEdit("Xin chao HERMEX 2026")
        self.edit.setPlaceholderText("Nhập một câu ngắn bất kỳ...")
        self.btn_lock = QPushButton("Khóa thử")
        self.btn_lock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lock.setStyleSheet(
            "background: #FFD43B; color: #080B33; border: 2px solid #080B33; "
            "padding: 4px 12px; font-weight: 800;"
        )
        self.btn_lock.clicked.connect(self.scramble)
        self.edit.returnPressed.connect(self.scramble)
        in_row.addWidget(lbl)
        in_row.addWidget(self.edit, stretch=1)
        in_row.addWidget(self.btn_lock)
        lay.addLayout(in_row)

        boxes = QHBoxLayout()
        boxes.setSpacing(6)
        self._vals: list[QLabel] = []
        for title, col in (
            ("1. Câu gốc", "#93C5FD"),
            ("2. Khóa BB84 (băm)", "#FFD43B"),
            ("3. Eve thấy trên Wi-Fi", "#FF6B86"),
            ("4. Bob mở lại", "#00E5A8"),
        ):
            card = QFrame()
            card.setStyleSheet(f"QFrame {{ background: #141C73; border: 1.5px solid {col}; }}")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(6, 6, 6, 6)
            cl.setSpacing(3)
            t = QLabel(title)
            t.setStyleSheet(f"color: {col}; font-weight: 800; font-size: 10px; border: none;")
            v = QLabel("-")
            v.setWordWrap(True)
            v.setStyleSheet("color: #FFFFFF; font-family: 'JetBrains Mono', monospace; font-size: 10px; border: none;")
            cl.addWidget(t)
            cl.addWidget(v, stretch=1)
            self._vals.append(v)
            boxes.addWidget(card, stretch=1)
        lay.addLayout(boxes)
        self.scramble()

    def scramble(self) -> str:
        msg = self.edit.text().strip() or "HERMEX"
        key_hex = hashlib.sha256(b"hermex-demo-key").hexdigest()[:12].upper()
        cipher_hex = hashlib.sha256((key_hex + ":" + msg).encode("utf-8")).hexdigest()[:16].upper()
        self._vals[0].setText(msg[:22])
        self._vals[1].setText(f"#{key_hex}...")
        self._vals[2].setText(f"{cipher_hex}...")
        self._vals[3].setText(msg[:22])
        return cipher_hex


class StemMiniLabDialog(QDialog):
    """Popup Mini-Lab 5 tab thoang dang, truc quan va co tuong tac rieng o moi tab."""

    try_scenario_requested = pyqtSignal(str)

    def __init__(self, completed: Dict[str, bool], initial_tab: int = 0, t_l_pct: float = 78.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Khám phá Vật lý Lượng tử & Mini-Lab STEM")
        self.resize(960, 700)
        self._completed = completed
        self._t_l_pct = t_l_pct

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        tabs = QTabWidget()
        tabs.setObjectName("WorkspaceTabs")
        tabs.addTab(self._build_qkd_bb84_tab(), "1. Khái niệm && SGK")
        tabs.addTab(self._build_malus_tab(), "2. Chồng chập && Malus")
        tabs.addTab(self._build_eve225_tab(), "3. Điểm mù 22,5°")
        tabs.addTab(self._build_aes_chain_tab(), "4. AES && Đoán nhanh")
        tabs.addTab(self._build_challenges_tab(), "5. Thử thách")
        tabs.setCurrentIndex(max(0, min(4, initial_tab)))
        lay.addWidget(tabs, stretch=1)

        note = QLabel(HONEST_SCIENCE_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet(
            f"background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            f"padding: 7px 10px; font-size: {fs(12.5)}; font-weight: 700;"
        )
        lay.addWidget(note)

    @staticmethod
    def _goal_banner(text: str, accent: str = "#1F2FBF") -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            f"background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; "
            f"border-left: 5px solid {accent}; padding: 7px 11px; font-size: {fs(13.5)}; font-weight: 700;"
        )
        return lbl

    def _build_qkd_bb84_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        lay.addWidget(self._goal_banner(
            "Tab này làm gì? Tự tay lọc 4 lượt khóa BB84 rồi bấm từng chủ đề bên dưới để đọc thoải mái, không bị dồn chữ.",
            "#FFD43B",
        ))

        # 1. Mini-game tu loc khoa BB84
        self.sifting_game = _SiftingMiniGameWidget()
        lay.addWidget(self.sifting_game)

        # 2. Trinh doc 1 the mot luc (gon gang, rong rai)
        reader = QFrame()
        reader.setObjectName("LightCard")
        reader.setStyleSheet("QFrame#LightCard { border-left: 4px solid #1F2FBF; }")
        rl = QVBoxLayout(reader)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(8)

        pill_row = QHBoxLayout()
        pill_row.setSpacing(5)
        topics = (
            ("basics", "Bit & Khóa"),
            ("polarizer", "Kính phân cực"),
            ("why_qkd", "Vì sao QKD"),
            ("bb84", "Cách chạy BB84"),
            ("no_cloning", "Không sao chép"),
        )
        t_btns: list[QPushButton] = []
        btn_story = QPushButton("Đọc câu chuyện")
        btn_story.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_story.setStyleSheet(
            "background: #FFD43B; color: #080B33; border: 1.5px solid #080B33; "
            "padding: 4px 8px; font-size: 10.5px; font-weight: 800;"
        )
        btn_story.clicked.connect(self._open_story)

        c_title = QLabel("")
        c_title.setStyleSheet(f"font-weight: 800; font-size: {fs(16)}; color: #080B33;")
        c_plain = QLabel("")
        c_plain.setWordWrap(True)
        c_plain.setStyleSheet(f"font-size: {fs(14)}; color: #1E2447;")
        btn_sci = QPushButton("Xem chi tiết khoa học")
        btn_sci.setCheckable(True)
        btn_sci.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sci.setStyleSheet(
            f"QPushButton {{ background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; padding: 4px 10px; font-weight: 700; font-size: {fs(12.5)}; }}"
            "QPushButton:checked { background: #080B33; color: #FFD43B; }"
        )
        c_sci = QLabel("")
        c_sci.setWordWrap(True)
        c_sci.setVisible(False)
        c_sci.setStyleSheet(f"background: #F4F6FF; color: #080B33; border: 1px solid #C5CCF0; padding: 9px; font-size: {fs(13.5)};")
        btn_sci.toggled.connect(lambda on: (c_sci.setVisible(on), btn_sci.setText("Thu gọn" if on else "Xem chi tiết khoa học")))

        def _pick_topic(idx: int):
            cid = topics[idx][0]
            c = get_concept(cid)
            c_title.setText(str(c["title"]))
            c_plain.setText(str(c["plain"]))
            c_sci.setText(str(c["science"]))
            for j, b in enumerate(t_btns):
                if j == idx:
                    b.setStyleSheet("background: #1F2FBF; color: #FFFFFF; border: 1.5px solid #080B33; padding: 4px 6px; font-weight: 800; font-size: 10.5px;")
                else:
                    b.setStyleSheet("background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; padding: 4px 6px; font-weight: 700; font-size: 10.5px;")

        for i, (_cid, label) in enumerate(topics):
            b = QPushButton(label.replace("&", "&&"))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, idx=i: _pick_topic(idx))
            t_btns.append(b)
            pill_row.addWidget(b, stretch=1)
        pill_row.addWidget(btn_story)
        rl.addLayout(pill_row)
        rl.addWidget(c_title)
        rl.addWidget(c_plain)
        sci_row = QHBoxLayout()
        sci_row.addWidget(btn_sci)
        sci_row.addStretch(1)
        rl.addLayout(sci_row)
        rl.addWidget(c_sci)
        _pick_topic(0)
        lay.addWidget(reader)

        # 3. Dai ket noi kien thuc SGK 5 cap lop
        bridge_box = QFrame()
        bridge_box.setObjectName("HeroChamber")
        bl = QVBoxLayout(bridge_box)
        bl.setContentsMargins(10, 8, 10, 8)
        bl.setSpacing(6)
        hdr = QLabel("Liên hệ kiến thức trong sách giáo khoa:")
        hdr.setStyleSheet("color: #FFD43B; font-size: 11px; font-weight: 800;")
        bl.addWidget(hdr)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(5)
        grade_btns: list[QPushButton] = []
        detail_row = QHBoxLayout()
        detail_lbl = QLabel("")
        detail_lbl.setWordWrap(True)
        detail_lbl.setStyleSheet("color: #FFFFFF; font-size: 11.5px;")
        btn_try = QPushButton("Thử ngay")
        btn_try.setObjectName("SoftCobaltBtn")
        detail_row.addWidget(detail_lbl, stretch=1)
        detail_row.addWidget(btn_try)
        state = {"action": "clean"}

        def _select_grade(idx: int):
            item = CURRICULUM_BRIDGE[idx]
            state["action"] = item["action"]
            detail_lbl.setText(f"[{item['grade']} - {item['topic']}] {item['link']}")
            for j, b in enumerate(grade_btns):
                if j == idx:
                    b.setStyleSheet("background: #FFD43B; color: #080B33; border: 1.5px solid #080B33; padding: 4px 6px; font-size: 10.5px; font-weight: 800;")
                else:
                    b.setStyleSheet("background: #141C73; color: #DCE2FF; border: 1.5px solid #3948B8; padding: 4px 6px; font-size: 10.5px; font-weight: 700;")

        for i, item in enumerate(CURRICULUM_BRIDGE):
            gb = QPushButton(item["grade"].replace("&", "&&"))
            gb.setCursor(Qt.CursorShape.PointingHandCursor)
            gb.clicked.connect(lambda _=False, idx=i: _select_grade(idx))
            grade_btns.append(gb)
            btn_row.addWidget(gb, stretch=1)
        btn_try.clicked.connect(lambda: (self.try_scenario_requested.emit(state["action"]), self.accept()))
        bl.addLayout(btn_row)
        bl.addLayout(detail_row)
        _select_grade(2)
        lay.addWidget(bridge_box)

        lay.addStretch(1)
        sc.setWidget(w)
        return sc

    def _build_malus_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        lay.addWidget(self._goal_banner(
            "Tự bắn từng hạt sáng qua kính để thấy 'chồng chập 50/50' là gì, và sao bắn nhiều hạt lại khớp định luật Malus.",
            "#FFD43B",
        ))

        self.superpos_canvas = _SuperpositionCoinCanvas()
        lay.addWidget(self.superpos_canvas)

        # Hang nut chon goc nhanh
        pre_row = QHBoxLayout()
        pre_row.setSpacing(6)
        sl_a = QSlider(Qt.Orientation.Horizontal)
        sl_a.setRange(0, 180)
        sl_a.setValue(45)
        sl_b = QSlider(Qt.Orientation.Horizontal)
        sl_b.setRange(0, 180)
        sl_b.setValue(0)

        for label, a_v, b_v in (
            ("45° vs Thẳng + (50/50)", 45, 0),
            ("0° vs Thẳng + (100%)", 0, 0),
            ("90° vs Thẳng + (0%)", 90, 0),
            ("45° vs Chéo × (100%)", 45, 45),
        ):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, va=a_v, vb=b_v: (sl_a.setValue(va), sl_b.setValue(vb)))
            pre_row.addWidget(b, stretch=1)
        lay.addLayout(pre_row)

        # Hang nut ban hat photon + reset
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        btn_s1 = QPushButton("Bắn 1 hạt")
        btn_s1.setObjectName("PrimaryBtn")
        btn_s1.clicked.connect(lambda: self.superpos_canvas.shoot(1))
        btn_s20 = QPushButton("Bắn 20 hạt")
        btn_s20.setObjectName("SoftCobaltBtn")
        btn_s20.clicked.connect(lambda: self.superpos_canvas.shoot(20))
        btn_rst = QPushButton("Xóa đếm")
        btn_rst.clicked.connect(self.superpos_canvas.reset_tally)
        act_row.addWidget(btn_s1)
        act_row.addWidget(btn_s20)
        act_row.addWidget(btn_rst)
        act_row.addStretch(1)
        lbl_ang = QLabel("Góc Alice 45° | Bob 0°")
        lbl_ang.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #080B33;")
        act_row.addWidget(lbl_ang)
        lay.addLayout(act_row)

        sl_grid = QGridLayout()
        sl_grid.setSpacing(6)
        sl_grid.addWidget(QLabel("Góc tia Alice:"), 0, 0)
        sl_grid.addWidget(sl_a, 0, 1)
        sl_grid.addWidget(QLabel("Góc kính Bob:"), 0, 2)
        sl_grid.addWidget(sl_b, 0, 3)
        lay.addLayout(sl_grid)

        def _upd_ang():
            a, b = sl_a.value(), sl_b.value()
            lbl_ang.setText(f"Góc Alice {a}° | Bob {b}°")
            self.superpos_canvas.set_angles(a, b)

        sl_a.valueChanged.connect(_upd_ang)
        sl_b.valueChanged.connect(_upd_ang)

        # The giai thich 3 buoc de hieu that su ve chong chap
        exp = QFrame()
        exp.setObjectName("LightCard")
        exp.setStyleSheet("QFrame#LightCard { border-left: 4px solid #FFD43B; }")
        el = QVBoxLayout(exp)
        el.setContentsMargins(12, 10, 12, 10)
        el.setSpacing(6)
        et = QLabel("Hiểu chồng chập trong 3 bước ngắn gọn:")
        et.setStyleSheet(f"font-weight: 800; font-size: {fs(15)}; color: #080B33;")
        eb = QLabel(
            "1. Chồng chập là gì? Khi hạt sáng nghiêng 45° bay tới kính thẳng (chỉ hiểu đứng 0° hoặc ngang 90°), "
            "nó không hẳn thuộc bên nào mà nằm đúng lưng chừng 50/50.\n"
            "2. Sụp đổ khi đo là sao? Ngay khoảnh khắc chạm kính thẳng, hạt sáng buộc phải chọn ngẫu nhiên: "
            "hoặc lọt qua thành tia đứng 0° (và quên hẳn góc 45° cũ), hoặc bị chặn lại. Bấm 'Bắn 1 hạt' vài lần bạn sẽ thấy nó nhảy hên xui như tung đồng xu.\n"
            "3. Sao tia laser HERMEX lại đo ra 50%? Bấm 'Bắn 20 hạt' (giống chùm laser gồm hàng tỉ hạt), tỉ lệ lọt qua tiến sát đúng cos²(45°) = 50% - đó chính là định luật Malus!"
        )
        eb.setWordWrap(True)
        eb.setStyleSheet(f"font-size: {fs(13.5)}; color: #1E2447;")
        el.addWidget(et)
        el.addWidget(eb)
        lay.addWidget(exp)

        # Hop so sanh Laser ban hoc vs Photon don
        cmp_box = QFrame()
        cmp_box.setObjectName("LightCard")
        cmp_box.setStyleSheet("QFrame#LightCard { border-left: 4px solid #1F2FBF; }")
        cl = QVBoxLayout(cmp_box)
        cl.setContentsMargins(12, 8, 12, 8)
        cl.setSpacing(5)
        grid = QGridLayout()
        grid.setSpacing(8)
        left_lbl = QLabel("Tia laser đỏ trên bàn\n- Rất nhiều hạt sáng đi cùng lúc nên dễ nhìn.\n- Đủ để học quy tắc xoay kính và lọc khóa BB84.")
        left_lbl.setWordWrap(True)
        left_lbl.setStyleSheet(f"background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; padding: 7px; font-size: {fs(12.5)};")
        right_lbl = QLabel("Nguồn photon đơn ngoài thực tế\n- Phát từng hạt riêng lẻ, không chia đôi được.\n- Ngăn luôn kiểu nghe lén tách một phần rất nhỏ ánh sáng.")
        right_lbl.setWordWrap(True)
        right_lbl.setStyleSheet(f"background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; padding: 7px; font-size: {fs(12.5)};")
        grid.addWidget(left_lbl, 0, 0)
        grid.addWidget(right_lbl, 0, 1)
        cl.addLayout(grid)
        lay.addWidget(cmp_box)

        lay.addStretch(1)
        sc.setWidget(w)
        return sc

    def _open_story(self):
        dlg = StoryIntroDialog(self)
        fit_to_screen(dlg)
        dlg.exec()

    def _build_eve225_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        lay.addWidget(self._goal_banner(
            "Kéo thử góc kính nghe lén của Eve để thấy vì sao góc 22,5° ít gây lỗi bit, nhưng vẫn bị phát hiện nhờ độ sáng giảm.",
            "#FF2E55",
        ))

        curve = _EveCurveCanvas()
        lay.addWidget(curve)

        sl_e = QSlider(Qt.Orientation.Horizontal)
        sl_e.setRange(0, 900)
        sl_e.setValue(225)
        lbl_e = QLabel()
        lbl_e.setStyleSheet("font-weight: 800; color: #080B33;")
        p_row = QHBoxLayout()
        for t, v in (("0°", 0), ("22,5° (khéo nhất)", 225), ("45°", 450), ("67,5°", 675), ("90°", 900)):
            b = QPushButton(t)
            b.clicked.connect(lambda _=False, val=v: sl_e.setValue(val))
            p_row.addWidget(b)
        lay.addWidget(lbl_e)
        lay.addWidget(sl_e)
        lay.addLayout(p_row)

        # 2 dong ho so sanh truc tiep: Loi bit (QBER) vs Do sang con lai (L)
        gauges = QHBoxLayout()
        gauges.setSpacing(10)
        g_qber = QFrame()
        g_qber.setStyleSheet("QFrame { background: #080B33; border: 2px solid #080B33; }")
        gql = QVBoxLayout(g_qber)
        gql.setContentsMargins(10, 8, 10, 8)
        lbl_q_hdr = QLabel("TỈ LỆ LỖI ĐỌC BIT (QBER)")
        lbl_q_hdr.setStyleSheet("color: #9AA6E0; font-size: 10px; font-weight: 800; border: none;")
        lbl_q_val = QLabel("")
        lbl_q_val.setWordWrap(True)
        lbl_q_val.setStyleSheet("color: #00E5A8; font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 800; border: none;")
        gql.addWidget(lbl_q_hdr)
        gql.addWidget(lbl_q_val)

        g_l = QFrame()
        g_l.setStyleSheet("QFrame { background: #080B33; border: 2px solid #080B33; }")
        gll = QVBoxLayout(g_l)
        gll.setContentsMargins(10, 8, 10, 8)
        lbl_l_hdr = QLabel("ĐỘ SÁNG CÒN LẠI (L)")
        lbl_l_hdr.setStyleSheet("color: #9AA6E0; font-size: 10px; font-weight: 800; border: none;")
        lbl_l_val = QLabel("")
        lbl_l_val.setWordWrap(True)
        lbl_l_val.setStyleSheet("color: #FF6B86; font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 800; border: none;")
        gll.addWidget(lbl_l_hdr)
        gll.addWidget(lbl_l_val)

        gauges.addWidget(g_qber, stretch=1)
        gauges.addWidget(g_l, stretch=1)
        lay.addLayout(gauges)

        why_box = QLabel(
            "Vì sao lại như vậy? Khi Eve kẹp thêm một tấm kính vào giữa, tia sáng phải qua 2 lần lọc góc nên độ sáng giảm theo cos⁴(22,5°) ≈ 73%, trừ thêm phần kính hút bớt thì còn khoảng 67%. "
            "Dù lỗi đọc bit còn thấp, cảm biến của Bob vẫn thấy tia tối đi rõ rệt và bật Đèn Đỏ hủy khóa."
        )
        why_box.setWordWrap(True)
        why_box.setStyleSheet(f"background: #FFFFFF; color: #1E2447; border: 1.5px solid #080B33; border-left: 4px solid #FF2E55; padding: 9px 11px; font-size: {fs(13.5)};")
        lay.addWidget(why_box)

        # Nut mo/thu gon bang so lieu do thuc te
        btn_tbl = QPushButton("Xem số liệu đo thật")
        btn_tbl.setToolTip("Bảng 3.2 và 3.3 trong báo cáo")
        btn_tbl.setCheckable(True)
        btn_tbl.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_tbl.setStyleSheet(
            "QPushButton { background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; padding: 5px 10px; font-weight: 700; }"
            "QPushButton:checked { background: #080B33; color: #FFD43B; }"
        )
        lay.addWidget(btn_tbl)

        exp_box = QFrame()
        exp_box.setObjectName("LightCard")
        exp_box.setStyleSheet("QFrame#LightCard { border-left: 4px solid #00A87A; }")
        exp_box.setVisible(False)
        el = QVBoxLayout(exp_box)
        el.setContentsMargins(10, 8, 10, 8)
        el.setSpacing(5)
        cal_grid = QGridLayout()
        cal_grid.setSpacing(3)
        for r, (name, before, after) in enumerate(REAL_EXPERIMENTS_SUMMARY["calibration_before_after"]):
            for c_idx, txt, bg in ((0, name, "#EEF1FC"), (1, before, "#FFE8EC"), (2, after, "#E6FCF5")):
                cell = QLabel(txt)
                cell.setWordWrap(True)
                cell.setStyleSheet(f"background: {bg}; color: #080B33; border: 1px solid #C5CCF0; padding: 3px 5px; font-size: 10.5px;")
                cal_grid.addWidget(cell, r, c_idx)
        el.addLayout(cal_grid)

        sc_grid = QGridLayout()
        sc_grid.setSpacing(3)
        for c_idx, hdr_txt in enumerate(("Kịch bản", "QBER", "Độ sáng L", "Kết luận")):
            hc = QLabel(hdr_txt)
            hc.setStyleSheet("background: #080B33; color: #FFD43B; padding: 3px 5px; font-size: 10px; font-weight: 800;")
            sc_grid.addWidget(hc, 0, c_idx)
        for r, row_vals in enumerate(REAL_EXPERIMENTS_SUMMARY["five_scenarios"], start=1):
            is_ctrl = "đối chứng" in row_vals[0]
            bg = "#E6FCF5" if is_ctrl else ("#FFF9DB" if "Tay" in row_vals[0] else "#FFE8EC")
            for c_idx, val in enumerate(row_vals):
                cell = QLabel(val)
                cell.setWordWrap(True)
                cell.setStyleSheet(f"background: {bg}; color: #080B33; border: 1px solid #C5CCF0; padding: 3px 5px; font-size: 10.5px;")
                sc_grid.addWidget(cell, r, c_idx)
        el.addLayout(sc_grid)
        lay.addWidget(exp_box)

        btn_tbl.toggled.connect(lambda on: (exp_box.setVisible(on), btn_tbl.setText("Ẩn bảng số liệu" if on else "Xem số liệu đo thật")))

        def _upd():
            deg = sl_e.value() / 10.0
            q_est, avg_l = eve_expected(deg)
            curve.set_state(deg, self._t_l_pct)
            lbl_e.setText(f"Góc kính Eve đang đặt: {deg:.1f}°")
            if avg_l < 40.0:
                lbl_q_val.setText(f"~{q_est:.1f}%  (Tia quá tối nên số này không tin được)")
                lbl_q_val.setStyleSheet(f"color: #FFD43B; font-family: 'JetBrains Mono', monospace; font-size: {fs(11)}; font-weight: 800; border: none;")
            elif q_est <= 15.0:
                lbl_q_val.setText(f"~{q_est:.1f}%  (Thấp - dễ bỏ sót nếu chỉ đếm lỗi!)")
                lbl_q_val.setStyleSheet("color: #00E5A8; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 800; border: none;")
            else:
                lbl_q_val.setText(f"~{q_est:.1f}%  (Cao - BÁO ĐỎ ngay!)")
                lbl_q_val.setStyleSheet("color: #FF6B86; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 800; border: none;")
            if avg_l < self._t_l_pct:
                verdict = "tối như bị che - ĐÈN VÀNG!" if avg_l < 40.0 else f"< ngưỡng {self._t_l_pct:.0f}% - BÁO ĐỎ!"
                lbl_l_val.setText(f"~{avg_l:.1f}%  ({verdict})")
                lbl_l_val.setStyleSheet("color: #FF6B86; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 800; border: none;")
            else:
                lbl_l_val.setText(f"~{avg_l:.1f}%  (Còn tương đối sáng)")
                lbl_l_val.setStyleSheet("color: #FFD43B; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 800; border: none;")

        sl_e.valueChanged.connect(_upd)
        _upd()
        lay.addStretch(1)
        sc.setWidget(w)
        return sc

    def _build_aes_chain_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        lay.addWidget(self._goal_banner(
            "Tự gõ một câu ngắn để xem chìa khóa ánh sáng biến chữ thành mã rối thế nào, rồi thử trả lời 4 câu đoán nhanh.",
            "#00A87A",
        ))

        self.aes_scrambler = _MiniAesScramblerWidget()
        lay.addWidget(self.aes_scrambler)

        # Mini-quiz "Doan truoc - Thu sau"
        q_box = QFrame()
        q_box.setObjectName("LightCard")
        q_box.setStyleSheet("QFrame#LightCard { border-left: 4px solid #FFD43B; }")
        ql = QVBoxLayout(q_box)
        ql.setContentsMargins(12, 10, 12, 10)
        ql.setSpacing(8)

        q_hdr_row = QHBoxLayout()
        q_hdr = QLabel("Đoán thử trước khi bấm trên sa bàn")
        q_hdr.setStyleSheet("font-weight: 800; font-size: 13px; color: #080B33;")
        q_idx_lbl = QLabel("")
        q_idx_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #1F2FBF;")
        q_hdr_row.addWidget(q_hdr)
        q_hdr_row.addStretch(1)
        q_hdr_row.addWidget(q_idx_lbl)
        ql.addLayout(q_hdr_row)

        q_text = QLabel("")
        q_text.setWordWrap(True)
        q_text.setStyleSheet(f"font-size: {fs(14)}; font-weight: 700; color: #080B33;")
        ql.addWidget(q_text)

        opt_row = QHBoxLayout()
        opt_row.setSpacing(6)
        opt_btns = [QPushButton("") for _ in range(3)]
        for ob in opt_btns:
            ob.setCursor(Qt.CursorShape.PointingHandCursor)
            opt_row.addWidget(ob, stretch=1)
        ql.addLayout(opt_row)

        q_fb = QLabel("")
        q_fb.setWordWrap(True)
        q_fb.setVisible(False)
        q_fb.setStyleSheet("padding: 6px 8px; border: 1.5px solid #080B33; font-size: 11px; font-weight: 700;")
        ql.addWidget(q_fb)

        q_nav = QHBoxLayout()
        btn_prev_q = QPushButton("Câu trước")
        btn_next_q = QPushButton("Câu tiếp")
        btn_try_q = QPushButton("Thử trên sa bàn")
        btn_try_q.setObjectName("SoftCobaltBtn")
        btn_try_q.setCursor(Qt.CursorShape.PointingHandCursor)
        q_nav.addWidget(btn_prev_q)
        q_nav.addWidget(btn_next_q)
        q_nav.addStretch(1)
        q_nav.addWidget(btn_try_q)
        ql.addLayout(q_nav)

        q_state = {"idx": 0}

        def _render_quiz():
            item = CURIOSITY_QUIZZES[q_state["idx"]]
            q_idx_lbl.setText(f"{q_state['idx'] + 1}/{len(CURIOSITY_QUIZZES)}")
            q_text.setText(str(item["question"]))
            opts = list(item["options"])
            for j, ob in enumerate(opt_btns):
                ob.setText(str(opts[j]))
                ob.setStyleSheet("background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; padding: 6px 8px; font-size: 11px; font-weight: 700;")
            q_fb.setVisible(False)

        def _answer(choice_idx: int):
            item = CURIOSITY_QUIZZES[q_state["idx"]]
            ans = int(item["answer_idx"])
            ok = choice_idx == ans
            for j, ob in enumerate(opt_btns):
                if j == ans:
                    ob.setStyleSheet("background: #00E5A8; color: #080B33; border: 2px solid #080B33; padding: 6px 8px; font-size: 11px; font-weight: 800;")
                elif j == choice_idx and not ok:
                    ob.setStyleSheet("background: #FF2E55; color: #FFFFFF; border: 2px solid #080B33; padding: 6px 8px; font-size: 11px; font-weight: 800;")
                else:
                    ob.setStyleSheet("background: #EEF1FC; color: #6B7280; border: 1px solid #C5CCF0; padding: 6px 8px; font-size: 11px;")
            prefix = "Đúng rồi! " if ok else "Chưa trúng rồi. "
            q_fb.setText(prefix + str(item["explain"]))
            q_fb.setStyleSheet(
                f"background: {'#E6FCF5' if ok else '#FFF9DB'}; color: #080B33; "
                "border: 1.5px solid #080B33; padding: 6px 8px; font-size: 11px; font-weight: 700;"
            )
            q_fb.setVisible(True)

        for j, ob in enumerate(opt_btns):
            ob.clicked.connect(lambda _=False, ci=j: _answer(ci))
        btn_prev_q.clicked.connect(lambda: (q_state.__setitem__("idx", (q_state["idx"] - 1) % len(CURIOSITY_QUIZZES)), _render_quiz()))
        btn_next_q.clicked.connect(lambda: (q_state.__setitem__("idx", (q_state["idx"] + 1) % len(CURIOSITY_QUIZZES)), _render_quiz()))
        btn_try_q.clicked.connect(
            lambda: (self.try_scenario_requested.emit(str(CURIOSITY_QUIZZES[q_state["idx"]]["scenario"])), self.accept())
        )
        _render_quiz()

        lay.addWidget(q_box)
        lay.addStretch(1)
        sc.setWidget(w)
        return sc

    def _build_challenges_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        lay.addWidget(self._goal_banner(
            "5 thí nghiệm nhỏ bạn nên tự tay bấm thử trên sa bàn để kiểm chứng mọi điều vừa đọc.",
            "#00A87A",
        ))

        items = [
            ("green_secure_msg", "1. Tạo khóa Xanh và gửi thử một tin nhắn bí mật", "Quan sát: lỗi thấp, sáng rõ -> mở khóa Nhắn tin.", "clean"),
            ("yellow_obstacle", "2. Thử tay hoặc giấy che ngang tia sáng", "Quan sát: Đèn Vàng (máy không báo nhầm sang Eve).", "obstacle"),
            ("red_eve_45", "3. Thử kẹp kính Eve xoay lệch 45°", "Quan sát: lỗi tăng vọt, Đèn Đỏ hủy khóa ngay.", "eve_45"),
            ("red_eve_22_5", "4. Thử góc khéo Eve 22,5°", "Quan sát: lỗi còn thấp nhưng độ sáng tụt mạnh -> vẫn Đèn Đỏ!", "eve_22.5"),
            ("control_plastic", "5. Đối chứng: Đặt tấm nhựa trong suốt", "Quan sát: tối nhẹ chút xíu nhưng đèn vẫn Xanh bình thường.", "plastic"),
        ]
        done_n = sum(1 for k, _, _, _ in items[:4] if self._completed.get(k))
        hdr = QLabel(f"Bạn đã hoàn thành {done_n}/4 thử thách chính (thêm 1 lượt thử đối chứng nhựa trong)")
        hdr.setStyleSheet("font-size: 13px; font-weight: 800; color: #080B33;")
        lay.addWidget(hdr)

        for key, title, watch, scenario in items:
            row = QFrame()
            row.setObjectName("SoftBox")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 10, 12, 10)
            rl.setSpacing(10)
            is_ctrl = key == "control_plastic"
            ok = bool(self._completed.get(key))
            tag = "ĐỐI CHỨNG" if is_ctrl else ("XONG" if ok else "CHƯA")
            color = "#1F2FBF" if is_ctrl else ("#047857" if ok else "#080B33")

            txt_col = QVBoxLayout()
            txt_col.setSpacing(2)
            lbl = QLabel(f"[{tag}]  {title}")
            lbl.setStyleSheet(f"font-weight: 800; color: {color}; font-size: {fs(13.5)};")
            sub = QLabel(watch)
            sub.setStyleSheet(f"color: #4D5682; font-size: {fs(12.5)};")
            txt_col.addWidget(lbl)
            txt_col.addWidget(sub)

            btn = QPushButton("Đặt ngay" if is_ctrl else "Thử ngay")
            btn.setObjectName("SoftCobaltBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, sc=scenario: (self.try_scenario_requested.emit(sc), self.accept()))
            rl.addLayout(txt_col, stretch=1)
            rl.addWidget(btn)
            lay.addWidget(row)
        lay.addStretch(1)
        sc.setWidget(w)
        return sc
