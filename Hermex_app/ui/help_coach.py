"""Nut '?' giai thich nhanh va Mini-Lab STEM 5 tab (Tu SGK den BB84, Chong chap & Malus, Diem mu 22.5, AES + Doan nhanh, Thu thach)."""
import math
from typing import Dict

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .pixel_sprites import get_icon, get_sprite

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
            lp = math.cos(math.radians(deg)) ** 4
            lc = math.cos(math.radians(abs(45.0 - deg))) ** 4
            avg = 0.5 * (lp + lc) * 100.0
            px = ml + (deg / 90.0) * pw
            py = mt + ph * (1.0 - avg / 100.0)
            if i == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)
        p.setPen(QPen(QColor("#FFD43B"), 2.2))
        p.drawPath(path)

        # Cham do danh dau vi tri Eve dang keo
        lp_e = math.cos(math.radians(self._eve_deg)) ** 4
        lc_e = math.cos(math.radians(abs(45.0 - self._eve_deg))) ** 4
        avg_e = 0.5 * (lp_e + lc_e) * 100.0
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
        self._timer = QTimer(self)
        self._timer.setInterval(33)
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
        self.btn_send.setText("Đang gửi...")
        self._timer.start()
        self.update()

    def _tick(self):
        self._prog += 0.032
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
        p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
        p.setPen(QColor("#FF8FA3"))
        p.drawText(QRectF(20, wire_y - 62, 160, 20), Qt.AlignmentFlag.AlignCenter, "ALICE (Gửi)")

        # Bob (phai)
        b_spr = get_sprite("bob_act" if self._done else "bob_0", scale=3)
        p.drawPixmap(int(bx - b_spr.width() * 0.5), int(wire_y - 34), b_spr)
        p.drawPixmap(int(bx - 42), int(wire_y + 12), get_sprite("laptop_blue", scale=2))
        p.setPen(QColor("#93C5FD"))
        p.drawText(QRectF(w - 180, wire_y - 62, 160, 20), Qt.AlignmentFlag.AlignCenter, "BOB (Nhận)")

        # Eve (giua, nup duoi day Wi-Fi)
        pop_y = -18.0 if self._stolen else 0.0
        e_spr = get_sprite("eve_1" if self._stolen else "eve_0", scale=3)
        p.drawPixmap(int(ex - e_spr.width() * 0.5), int(wire_y + 10 + pop_y), e_spr)
        p.setPen(QColor("#FF6B86"))
        p.drawText(QRectF(ex - 70, wire_y + 56 + pop_y, 140, 18), Qt.AlignmentFlag.AlignCenter, "EVE (Ngồi bàn bên)")

        # Goi tin dang bay
        if self._prog > 0.0:
            px = (ax + 26) + ((bx - 26) - (ax + 26)) * self._prog
            sc = get_sprite("scroll", scale=2)
            p.drawPixmap(int(px - sc.width() * 0.5), int(wire_y - sc.height() * 0.5), sc)

        # Bong bong loi doc trom cua Eve
        if self._stolen:
            p.fillRect(QRectF(ex - 110, 12, 220, 30), QColor("#B00E37"))
            p.setPen(QPen(QColor("#FFD43B"), 1.8))
            p.drawRect(QRectF(ex - 110, 12, 220, 30))
            p.setFont(QFont("JetBrains Mono", 9, QFont.Weight.Bold))
            p.setPen(QColor("#FFFFFF"))
            p.drawText(QRectF(ex - 106, 12, 212, 30), Qt.AlignmentFlag.AlignCenter, "EVE ĐỌC: MAT KHAU 2026!")

        if self._done:
            p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
            p.setPen(QColor("#FFD43B"))
            p.drawText(QRectF(w - 220, 12, 204, 24), Qt.AlignmentFlag.AlignRight, "Bob vẫn tưởng tin an toàn!")
        else:
            p.setFont(QFont("Be Vietnam Pro", 9))
            p.setPen(QColor("#CBD5FF"))
            if not self._stolen:
                p.drawText(QRectF(20, 12, w - 40, 22), Qt.AlignmentFlag.AlignCenter, "Bấm 'Thử gửi tin' bên dưới xem chuyện gì xảy ra trên Wi-Fi thường.")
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
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.setPen(QColor(rim))
        p.drawText(QRectF(cx - 72, cy - r - 22, 144, 18), Qt.AlignmentFlag.AlignCenter, label)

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
        p.setFont(QFont("Be Vietnam Pro", 9, QFont.Weight.Bold))
        p.setPen(QColor(fill_c))
        p.drawText(QRectF(mx + 38, 100, mw - 38, 44), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, verdict)

        p.setFont(QFont("Be Vietnam Pro", 8))
        p.setPen(QColor("#CBD5FF"))
        p.drawText(QRectF(20, 146, w - 40, 18), Qt.AlignmentFlag.AlignCenter, "Thử bấm Thẳng + hoặc Chéo × rồi Đổi tia Alice để tự cảm nhận quy tắc lọc khóa BB84!")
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
        self.resize(760, 540)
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
        self.title_lbl.setStyleSheet("font-size: 15px; font-weight: 800; color: #080B33;")
        self.body_lbl = QLabel("")
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setStyleSheet("font-size: 12.5px; color: #1E2447;")
        self.takeaway_lbl = QLabel("")
        self.takeaway_lbl.setWordWrap(True)
        self.takeaway_lbl.setStyleSheet(
            "background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            "padding: 5px 8px; font-size: 11.5px; font-weight: 800;"
        )
        cl.addWidget(self.title_lbl)
        cl.addWidget(self.body_lbl)
        cl.addWidget(self.takeaway_lbl)
        lay.addWidget(self.story_card, stretch=1)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.btn_skip = QPushButton("Bỏ qua")
        self.btn_skip.clicked.connect(self.reject)
        self.btn_prev = QPushButton("Trước")
        self.btn_prev.clicked.connect(lambda: self._go(self._idx - 1))
        self.btn_next = QPushButton("Tiếp ->")
        self.btn_next.setObjectName("PrimaryBtn")
        self.btn_next.clicked.connect(self._next)
        foot.addWidget(self.btn_skip)
        foot.addStretch(1)
        foot.addWidget(self.btn_prev)
        foot.addWidget(self.btn_next)
        lay.addLayout(foot)

        self._render()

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


class StemMiniLabDialog(QDialog):
    """Popup Mini-Lab 5 tab theo mo hinh 3 tang: Tu SGK den BB84, Malus, Eve 22.5, AES + Doan nhanh, Thu thach."""

    try_scenario_requested = pyqtSignal(str)

    def __init__(self, completed: Dict[str, bool], initial_tab: int = 0, t_l_pct: float = 78.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Khám phá Vật lý Lượng tử & Mini-Lab STEM")
        self.resize(840, 600)
        self._completed = completed
        self._t_l_pct = t_l_pct

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        tabs = QTabWidget()
        tabs.setObjectName("WorkspaceTabs")
        tabs.addTab(self._build_qkd_bb84_tab(), "1. SGK -> BB84")
        tabs.addTab(self._build_malus_tab(), "2. Chồng chập && Malus")
        tabs.addTab(self._build_eve225_tab(), "3. Điểm mù 22,5°")
        tabs.addTab(self._build_aes_chain_tab(), "4. AES && Đoán nhanh")
        tabs.addTab(self._build_challenges_tab(), "5. Thử thách")
        tabs.setCurrentIndex(max(0, min(4, initial_tab)))
        lay.addWidget(tabs, stretch=1)

        note = QLabel(HONEST_SCIENCE_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet(
            "background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            "padding: 6px 8px; font-size: 11px; font-weight: 700;"
        )
        lay.addWidget(note)

    def _info_box(self, title: str, body: str, accent: str = "#2B2FE8") -> QFrame:
        box = QFrame()
        box.setObjectName("LightCard")
        box.setStyleSheet(f"QFrame#LightCard {{ border-left: 4px solid {accent}; }}")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 8, 10, 8)
        bl.setSpacing(4)
        t = QLabel(title)
        t.setStyleSheet("font-weight: 800; font-size: 12.5px; color: #080B33;")
        b = QLabel(body)
        b.setWordWrap(True)
        b.setStyleSheet("font-size: 11.5px; color: #1E2447;")
        bl.addWidget(t)
        bl.addWidget(b)
        return box

    def _tiered_concept_card(self, concept: Dict[str, object], accent: str) -> QFrame:
        """The kien thuc 3 tang: mac dinh hien 'plain' de doc, co nut mo 'science'."""
        box = QFrame()
        box.setObjectName("LightCard")
        box.setStyleSheet(f"QFrame#LightCard {{ border-left: 4px solid {accent}; }}")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 8, 10, 8)
        bl.setSpacing(4)

        top = QHBoxLayout()
        t = QLabel(str(concept["title"]))
        t.setStyleSheet("font-weight: 800; font-size: 12.5px; color: #080B33;")
        btn_more = QPushButton("Xem công thức")
        btn_more.setCheckable(True)
        btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_more.setStyleSheet(
            "QPushButton { background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; "
            "padding: 2px 8px; font-size: 10.5px; font-weight: 700; }"
            "QPushButton:checked { background: #080B33; color: #FFD43B; }"
        )
        top.addWidget(t)
        top.addStretch(1)
        top.addWidget(btn_more)
        bl.addLayout(top)

        plain_lbl = QLabel(str(concept["plain"]))
        plain_lbl.setWordWrap(True)
        plain_lbl.setStyleSheet("font-size: 11.5px; color: #1E2447;")
        bl.addWidget(plain_lbl)

        sci_lbl = QLabel(str(concept["science"]))
        sci_lbl.setWordWrap(True)
        sci_lbl.setVisible(False)
        sci_lbl.setStyleSheet(
            "background: #F4F6FF; color: #080B33; border: 1px solid #C5CCF0; "
            "padding: 6px 8px; font-size: 11px;"
        )
        bl.addWidget(sci_lbl)

        def _toggle(checked: bool):
            sci_lbl.setVisible(checked)
            btn_more.setText("Thu gọn" if checked else "Xem công thức")

        btn_more.toggled.connect(_toggle)
        return box

    def _build_qkd_bb84_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        # Dai ket noi 5 cap lop SGK THCS -> THPT -> Luong tu
        bridge_box = QFrame()
        bridge_box.setObjectName("HeroChamber")
        bl = QVBoxLayout(bridge_box)
        bl.setContentsMargins(10, 8, 10, 8)
        bl.setSpacing(6)

        hdr_row = QHBoxLayout()
        hdr = QLabel("Từ kiến thức sách giáo khoa đến HERMEX (bấm từng bậc lớp để xem liên kết):")
        hdr.setWordWrap(True)
        hdr.setStyleSheet("color: #FFD43B; font-size: 11.5px; font-weight: 800;")
        btn_story = QPushButton("Đọc câu chuyện")
        btn_story.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_story.setStyleSheet(
            "background: #FFD43B; color: #080B33; border: 1.5px solid #080B33; "
            "padding: 3px 8px; font-size: 10.5px; font-weight: 800;"
        )
        btn_story.clicked.connect(lambda: StoryIntroDialog(self).exec())
        hdr_row.addWidget(hdr, stretch=1)
        hdr_row.addWidget(btn_story)
        bl.addLayout(hdr_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(5)
        grade_btns = []

        detail_row = QHBoxLayout()
        detail_row.setSpacing(8)
        detail_lbl = QLabel("")
        detail_lbl.setWordWrap(True)
        detail_lbl.setStyleSheet("color: #FFFFFF; font-size: 11.5px;")
        btn_try = QPushButton("Thử ngay")
        btn_try.setObjectName("SoftCobaltBtn")
        btn_try.setCursor(Qt.CursorShape.PointingHandCursor)
        detail_row.addWidget(detail_lbl, stretch=1)
        detail_row.addWidget(btn_try)

        state = {"action": "clean"}

        def _select_grade(idx: int):
            item = CURRICULUM_BRIDGE[idx]
            state["action"] = item["action"]
            detail_lbl.setText(f"[{item['grade']} - {item['topic']}] {item['link']}")
            for j, b in enumerate(grade_btns):
                if j == idx:
                    b.setStyleSheet(
                        "background: #FFD43B; color: #080B33; border: 1.5px solid #080B33; "
                        "padding: 4px 6px; font-size: 10.5px; font-weight: 800;"
                    )
                else:
                    b.setStyleSheet(
                        "background: #141C73; color: #DCE2FF; border: 1.5px solid #3948B8; "
                        "padding: 4px 6px; font-size: 10.5px; font-weight: 700;"
                    )

        for i, item in enumerate(CURRICULUM_BRIDGE):
            gb = QPushButton(item["grade"].replace("&", "&&"))
            gb.setCursor(Qt.CursorShape.PointingHandCursor)
            gb.clicked.connect(lambda _=False, idx=i: _select_grade(idx))
            grade_btns.append(gb)
            btn_row.addWidget(gb, stretch=1)

        btn_try.clicked.connect(lambda: (self.try_scenario_requested.emit(state["action"]), self.accept()))
        bl.addLayout(btn_row)
        bl.addLayout(detail_row)
        _select_grade(2)  # Mac dinh highlight Vat ly 11 (Phan cuc & Malus)
        lay.addWidget(bridge_box)

        lay.addWidget(self._tiered_concept_card(get_concept("basics"), "#FFD43B"))
        lay.addWidget(self._tiered_concept_card(get_concept("polarizer"), "#FFD43B"))
        lay.addWidget(self._tiered_concept_card(get_concept("why_qkd"), "#B00E37"))
        lay.addWidget(self._tiered_concept_card(get_concept("bb84"), "#1F2FBF"))
        lay.addWidget(self._tiered_concept_card(get_concept("no_cloning"), "#00A87A"))
        lay.addStretch(1)
        sc.setWidget(w)
        return sc

    def _build_malus_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(7)

        lay.addWidget(self._tiered_concept_card(get_concept("superposition"), "#FFD43B"))

        viz = _MalusVectorCanvas()
        lay.addWidget(viz)

        sl_a = QSlider(Qt.Orientation.Horizontal)
        sl_a.setRange(0, 180)
        sl_a.setValue(45)
        sl_b = QSlider(Qt.Orientation.Horizontal)
        sl_b.setRange(0, 180)
        sl_b.setValue(0)
        lbl_a = QLabel()
        lbl_b = QLabel()
        res = QLabel()
        res.setWordWrap(True)
        res.setStyleSheet(
            "background: #080B33; color: #FFD43B; border: 2px solid #080B33; "
            "padding: 6px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: 11px;"
        )

        p_row = QHBoxLayout()
        for t, a, b in (
            ("0° vs 0° (Bit 0)", 0, 0),
            ("90° vs 0° (Bit 1)", 90, 0),
            ("45° vs 0° (50/50)", 45, 0),
            ("135° vs 45° (Bit 1)", 135, 45),
        ):
            btn = QPushButton(t)
            btn.clicked.connect(lambda _=False, va=a, vb=b: (sl_a.setValue(va), sl_b.setValue(vb)))
            p_row.addWidget(btn)

        lay.addWidget(lbl_a)
        lay.addWidget(sl_a)
        lay.addWidget(lbl_b)
        lay.addWidget(sl_b)
        lay.addLayout(p_row)
        lay.addWidget(res)

        # Hop so sanh 2 cot: Laser co dien vs Photon don le
        cmp_box = QFrame()
        cmp_box.setObjectName("LightCard")
        cmp_box.setStyleSheet("QFrame#LightCard { border-left: 4px solid #1F2FBF; }")
        cl = QVBoxLayout(cmp_box)
        cl.setContentsMargins(10, 8, 10, 8)
        cl.setSpacing(5)
        c_lvp = get_concept("laser_vs_photon")
        ct = QLabel(str(c_lvp["title"]))
        ct.setStyleSheet("font-weight: 800; font-size: 12px; color: #080B33;")
        cl.addWidget(ct)

        grid = QGridLayout()
        grid.setSpacing(6)
        left_lbl = QLabel(
            "Tia laser đỏ trên bàn\n"
            "- Gồm rất nhiều hạt sáng đi cùng lúc nên dễ nhìn.\n"
            "- Đủ để bạn hiểu đúng cách xoay kính và lọc khóa BB84."
        )
        left_lbl.setWordWrap(True)
        left_lbl.setStyleSheet("background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; padding: 6px; font-size: 11px;")
        right_lbl = QLabel(
            "Nguồn photon đơn ngoài thực tế\n"
            "- Phát từng hạt ánh sáng riêng lẻ, không chia đôi được.\n"
            "- Ngăn luôn cách nghe lén tách một phần nhỏ ánh sáng."
        )
        right_lbl.setWordWrap(True)
        right_lbl.setStyleSheet("background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; padding: 6px; font-size: 11px;")
        grid.addWidget(left_lbl, 0, 0)
        grid.addWidget(right_lbl, 0, 1)
        cl.addLayout(grid)
        lay.addWidget(cmp_box)

        def _upd():
            a, b = sl_a.value(), sl_b.value()
            d = abs(a - b)
            pct = (math.cos(math.radians(d)) ** 2) * 100.0
            viz.set_angles(a, b)
            lbl_a.setText(f"Góc kính Alice: {a}°")
            lbl_b.setText(f"Góc kính Bob: {b}°")
            verdict = (
                "Chắc chắn là bit 0 (cùng hướng)"
                if pct >= 85
                else ("Chắc chắn là bit 1 (vuông góc)" if pct <= 15 else "Nửa sáng nửa tối 50/50 - hai bên sẽ bỏ lượt này")
            )
            res.setText(f"Lệch {d}°  |  Qua kính: cos²({d}°) = {pct:.1f}%  ->  {verdict}")

        sl_a.valueChanged.connect(_upd)
        sl_b.valueChanged.connect(_upd)
        _upd()
        lay.addStretch(1)
        sc.setWidget(w)
        return sc

    def _build_eve225_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(7)

        lay.addWidget(self._tiered_concept_card(get_concept("malus_225"), "#FF2E55"))

        curve = _EveCurveCanvas()
        lay.addWidget(curve)

        sl_e = QSlider(Qt.Orientation.Horizontal)
        sl_e.setRange(0, 900)
        sl_e.setValue(225)
        lbl_e = QLabel()
        out = QLabel()
        out.setWordWrap(True)
        out.setStyleSheet(
            "background: #080B33; color: #FFFFFF; border: 2px solid #080B33; "
            "padding: 6px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: 11px;"
        )

        p_row = QHBoxLayout()
        for t, v in (("0°", 0), ("22,5° (khéo nhất)", 225), ("45°", 450), ("67,5°", 675), ("90°", 900)):
            b = QPushButton(t)
            b.clicked.connect(lambda _=False, val=v: sl_e.setValue(val))
            p_row.addWidget(b)

        lay.addWidget(lbl_e)
        lay.addWidget(sl_e)
        lay.addLayout(p_row)
        lay.addWidget(out)

        # Doi chieu so lieu do thuc te tu Phu luc IIIa (Bang 3.2 & Bang 3.3)
        exp_box = QFrame()
        exp_box.setObjectName("LightCard")
        exp_box.setStyleSheet("QFrame#LightCard { border-left: 4px solid #00A87A; }")
        el = QVBoxLayout(exp_box)
        el.setContentsMargins(10, 8, 10, 8)
        el.setSpacing(5)
        eh = QLabel("Số liệu đo thực tế trên mô hình HERMEX")
        eh.setStyleSheet("font-weight: 800; font-size: 12px; color: #080B33;")
        el.addWidget(eh)

        cal_title = QLabel("Bảng 3.2 - Trước và sau tự hiệu chuẩn:")
        cal_title.setStyleSheet("font-weight: 700; font-size: 11px; color: #1F2FBF;")
        el.addWidget(cal_title)
        cal_grid = QGridLayout()
        cal_grid.setSpacing(3)
        for r, (name, before, after) in enumerate(REAL_EXPERIMENTS_SUMMARY["calibration_before_after"]):
            for c_idx, txt, bg in (
                (0, name, "#EEF1FC"),
                (1, before, "#FFE8EC"),
                (2, after, "#E6FCF5"),
            ):
                cell = QLabel(txt)
                cell.setWordWrap(True)
                cell.setStyleSheet(f"background: {bg}; color: #080B33; border: 1px solid #C5CCF0; padding: 3px 5px; font-size: 10.5px;")
                cal_grid.addWidget(cell, r, c_idx)
        el.addLayout(cal_grid)

        sc_title = QLabel("Bảng 3.3 - Kết quả 5 kịch bản (có nhóm đối chứng Nhựa trong):")
        sc_title.setStyleSheet("font-weight: 700; font-size: 11px; color: #1F2FBF; margin-top: 4px;")
        el.addWidget(sc_title)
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

        def _upd():
            deg = sl_e.value() / 10.0
            lp = (math.cos(math.radians(deg)) ** 4) * 100.0
            lc = (math.cos(math.radians(45.0 - deg)) ** 4) * 100.0
            avg_l = (lp + lc) / 2.0
            curve.set_state(deg, self._t_l_pct)
            lbl_e.setText(f"Góc kính Eve đang đặt: {deg:.1f}°")
            verdict = (
                f"Bị phát hiện (Đèn Đỏ) - tia tối hơn ngưỡng {self._t_l_pct:.0f}%"
                if avg_l < self._t_l_pct
                else f"Tia còn khá sáng ({avg_l:.1f}%) nhưng sẽ làm lệch hướng đối nghịch"
            )
            out.setText(
                f"Kiểu thẳng (+): {lp:.1f}%  |  Kiểu chéo (×): {lc:.1f}%\n"
                f"Trung bình còn {avg_l:.1f}%  ->  {verdict}"
            )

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
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        lay.addWidget(self._tiered_concept_card(get_concept("bb84_aes"), "#00A87A"))

        pipe = QFrame()
        pipe.setObjectName("HeroChamber")
        pl = QHBoxLayout(pipe)
        pl.setContentsMargins(10, 10, 10, 10)
        pl.setSpacing(6)
        for step, sub in (
            ("1. Tia sáng BB84", "Tạo bit bí mật"),
            ("2. Sifting", "Lọc lượt trùng + / ×"),
            ("3. Parity", "Sửa bit lệch nhỏ"),
            ("4. SHA-256", "Đúc khóa 256-bit"),
            ("5. AES-256-GCM", "Mã hóa tin & ảnh"),
        ):
            box = QFrame()
            box.setStyleSheet("background: #141C73; border: 2px solid #FFD43B;")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(6, 6, 6, 6)
            t1 = QLabel(step)
            t1.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t1.setStyleSheet("color: #FFD43B; font-weight: 800; font-size: 11px; border: none;")
            t2 = QLabel(sub)
            t2.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t2.setWordWrap(True)
            t2.setStyleSheet("color: #FFFFFF; font-size: 10.5px; border: none;")
            bl.addWidget(t1)
            bl.addWidget(t2)
            pl.addWidget(box, stretch=1)
        lay.addWidget(pipe)

        # Mini-quiz "Doan truoc - Thu sau"
        q_box = QFrame()
        q_box.setObjectName("LightCard")
        q_box.setStyleSheet("QFrame#LightCard { border-left: 4px solid #FFD43B; }")
        ql = QVBoxLayout(q_box)
        ql.setContentsMargins(10, 8, 10, 8)
        ql.setSpacing(6)

        q_hdr_row = QHBoxLayout()
        q_hdr = QLabel("Đoán thử trước khi bấm trên sa bàn")
        q_hdr.setStyleSheet("font-weight: 800; font-size: 12.5px; color: #080B33;")
        q_idx_lbl = QLabel("")
        q_idx_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #1F2FBF;")
        q_hdr_row.addWidget(q_hdr)
        q_hdr_row.addStretch(1)
        q_hdr_row.addWidget(q_idx_lbl)
        ql.addLayout(q_hdr_row)

        q_text = QLabel("")
        q_text.setWordWrap(True)
        q_text.setStyleSheet("font-size: 12px; font-weight: 700; color: #080B33;")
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
                ob.setStyleSheet(
                    "background: #EEF1FC; color: #080B33; border: 1.5px solid #080B33; "
                    "padding: 6px 8px; font-size: 11px; font-weight: 700;"
                )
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
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        items = [
            ("green_secure_msg", "1. Tạo khóa Xanh và gửi thử một tin nhắn bí mật", "clean"),
            ("yellow_obstacle", "2. Thử che tia -> máy báo Vàng, không nhầm sang Eve", "obstacle"),
            ("red_eve_45", "3. Thử kính Eve 45° -> lỗi tăng vọt, khóa bị hủy", "eve_45"),
            ("red_eve_22_5", "4. Thử góc khéo 22,5° -> bị bắt nhờ độ sáng giảm", "eve_22.5"),
            ("control_plastic", "5. Đặt tấm nhựa trong suốt -> đèn vẫn Xanh bình thường", "plastic"),
        ]
        done_n = sum(1 for k, _, _ in items[:4] if self._completed.get(k))
        hdr = QLabel(f"Bạn đã hoàn thành {done_n}/4 thử thách (thêm 1 lượt thử nhựa trong)")
        hdr.setStyleSheet("font-size: 13px; font-weight: 800; color: #080B33;")
        lay.addWidget(hdr)

        for key, title, scenario in items:
            row = QFrame()
            row.setObjectName("SoftBox")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 8, 10, 8)
            is_ctrl = key == "control_plastic"
            ok = bool(self._completed.get(key))
            tag = "ĐỐI CHỨNG" if is_ctrl else ("XONG" if ok else "CHƯA")
            color = "#1F2FBF" if is_ctrl else ("#047857" if ok else "#080B33")
            lbl = QLabel(f"[{tag}]  {title}")
            lbl.setStyleSheet(f"font-weight: 700; color: {color};")
            btn = QPushButton("Đặt ngay" if is_ctrl else "Thử ngay")
            btn.setObjectName("SoftCobaltBtn")
            btn.clicked.connect(lambda _=False, sc=scenario: (self.try_scenario_requested.emit(sc), self.accept()))
            rl.addWidget(lbl, stretch=1)
            rl.addWidget(btn)
            lay.addWidget(row)
        lay.addStretch(1)
        return w
