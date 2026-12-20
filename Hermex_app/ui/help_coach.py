"""Nut '?' giai thich nhanh va Mini-Lab STEM 5 tab (Tu SGK den BB84, Chong chap & Malus, Diem mu 22.5, AES + Doan nhanh, Thu thach)."""
import math
from typing import Dict

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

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


class _StoryVisualCanvas(QWidget):
    """Minh hoa truc quan bang QPainter cho 5 chuong cau chuyen nhap mon (nhe, vuong vuc 0px)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(175)
        self._ch = 0

    def set_chapter(self, idx: int):
        self._ch = max(0, min(4, int(idx)))
        self.update()

    def _box(self, p: QPainter, r: QRectF, fill: str, border: str, title: str, sub: str, tcol: str = "#FFD43B"):
        p.fillRect(r, QColor(fill))
        p.setPen(QPen(QColor(border), 2.0))
        p.drawRect(r)
        p.setFont(QFont("Be Vietnam Pro", 10, QFont.Weight.Bold))
        p.setPen(QColor(tcol))
        p.drawText(QRectF(r.x() + 6, r.y() + 12, r.width() - 12, 22), Qt.AlignmentFlag.AlignCenter, title)
        p.setFont(QFont("Be Vietnam Pro", 9))
        p.setPen(QColor("#E2E8F0"))
        p.drawText(QRectF(r.x() + 8, r.y() + 38, r.width() - 16, r.height() - 44), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, sub)

    def _arrow(self, p: QPainter, x1: float, y1: float, x2: float, y2: float, col: str, dashed: bool = False):
        pen = QPen(QColor(col), 2.4, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
        p.setPen(pen)
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
        ang = math.atan2(y2 - y1, x2 - x1)
        ah = 8.0
        p.setPen(QPen(QColor(col), 2.0))
        p.drawLine(QPointF(x2, y2), QPointF(x2 - ah * math.cos(ang - 0.5), y2 - ah * math.sin(ang - 0.5)))
        p.drawLine(QPointF(x2, y2), QPointF(x2 - ah * math.cos(ang + 0.5), y2 - ah * math.sin(ang + 0.5)))

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor("#070B2A"))
        p.setPen(QPen(QColor("#2E3BA8"), 2.0))
        p.drawRect(QRectF(1, 1, w - 2, h - 2))

        if self._ch == 0:
            gap = 20.0
            bw = (w - 48.0 - gap) * 0.5
            self._box(p, QRectF(24, 24, bw, h - 48), "#111952", "#38BDF8", "VẬT LÝ CỔ ĐIỂN", "Quả bóng / tin Wi-Fi\nSao chép thoải mái\nvẫn giữ nguyên như cũ", "#38BDF8")
            self._box(p, QRectF(24 + bw + gap, 24, bw, h - 48), "#2B0D24", "#FF2E55", "THẾ GIỚI LƯỢNG TỬ", "Hạt ánh sáng (photon)\nHễ có người nhìn trộm\nlà hướng tia đổi ngay!", "#FF6B86")
            p.setFont(QFont("JetBrains Mono", 9, QFont.Weight.Bold))
            p.setPen(QColor("#FFD43B"))
            p.drawText(QRectF(w * 0.5 - 24, h * 0.5 - 12, 48, 24), Qt.AlignmentFlag.AlignCenter, "VS")
        elif self._ch == 1:
            gap = 24.0
            bw = (w - 48.0 - gap) * 0.5
            self._box(p, QRectF(24, 24, bw, h - 48), "#1A1E3D", "#94A3B8", "KHÓA TOÁN HỌC THƯỜNG", "Dựa vào bài toán khó.\nMáy tính lượng tử sau này\ncó thể tính ra được.", "#CBD5FF")
            self._box(p, QRectF(24 + bw + gap, 24, bw, h - 48), "#072E2A", "#00E5A8", "KHÓA ÁNH SÁNG (QKD)", "Dựa vào quy luật ánh sáng.\nAi chạm vào tia là Đèn Đỏ\nbáo động trước khi gửi tin!", "#00E5A8")
            self._arrow(p, 24 + bw + 2, h * 0.5, 24 + bw + gap - 2, h * 0.5, "#FFD43B")
        elif self._ch == 2:
            bw = (w - 84.0) / 3.0
            y = 34.0
            bh = h - 76.0
            self._box(p, QRectF(20, y, bw, bh), "#3D0A22", "#B00E37", "ALICE (Gửi)", "Chọn bit 0/1\nvà kính + hoặc ×", "#FF8FA3")
            self._box(p, QRectF(20 + bw + 22, y, bw, bh), "#0F1750", "#FFD43B", "KÊNH ÁNH SÁNG", "Chỉ truyền tia sáng.\nWi-Fi chỉ hỏi: + hay ×?", "#FFD43B")
            self._box(p, QRectF(20 + 2 * (bw + 22), y, bw, bh), "#0F1F6B", "#38BDF8", "BOB (Nhận)", "Xoay kính + hoặc ×\nTrùng kiểu -> giữ khóa!", "#93C5FD")
            self._arrow(p, 20 + bw + 2, y + bh * 0.5, 20 + bw + 20, y + bh * 0.5, "#FF2E55")
            self._arrow(p, 20 + 2 * bw + 24, y + bh * 0.5, 20 + 2 * bw + 42, y + bh * 0.5, "#00E5A8")
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.setPen(QColor("#FFD43B"))
            p.drawText(QRectF(20, h - 30, w - 40, 18), Qt.AlignmentFlag.AlignCenter, "Mẹo nhớ: Wi-Fi không bao giờ gửi số 0 hay 1 bí mật!")
        elif self._ch == 3:
            bw = (w - 92.0) / 3.0
            y = 28.0
            bh = h - 74.0
            self._box(p, QRectF(20, y, bw, bh), "#3D0A22", "#B00E37", "HỘP ALICE", "Laser đỏ 650 nm\n+ mô-tơ xoay kính", "#FF8FA3")
            self._box(p, QRectF(20 + bw + 26, y, bw, bh), "#2E1A08", "#FF9F1C", "KHE Ở GIỮA", "Đặt tay che hoặc\nkính Eve (vd 22,5°)", "#FFD43B")
            self._box(p, QRectF(20 + 2 * (bw + 26), y, bw, bh), "#0F1F6B", "#38BDF8", "HỘP BOB", "Kính xoay + cảm biến\nđo độ sáng & lỗi bit", "#93C5FD")
            self._arrow(p, 20 + bw + 2, y + bh * 0.5, 20 + bw + 24, y + bh * 0.5, "#FF2E55")
            self._arrow(p, 20 + 2 * bw + 28, y + bh * 0.5, 20 + 2 * bw + 50, y + bh * 0.5, "#FF9F1C", dashed=True)
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.setPen(QColor("#FFE58F"))
            p.drawText(QRectF(20, h - 30, w - 40, 18), Qt.AlignmentFlag.AlignCenter, "Dùng chùm laser thường để dễ quan sát (chưa phải photon đơn lẻ).")
        else:
            bw = (w - 84.0) / 3.0
            y = 32.0
            bh = h - 68.0
            self._box(p, QRectF(20, y, bw, bh), "#141C73", "#FFD43B", "1. TẠO KHÓA", "Bắn tia thử kênh sạch,\ntay che hay Eve 22,5°", "#FFD43B")
            self._box(p, QRectF(20 + bw + 22, y, bw, bh), "#23145C", "#38BDF8", "2. CHƠI GAME", "Gác tia, làm Eve\nvà chơi mạch thật", "#38BDF8")
            self._box(p, QRectF(20 + 2 * (bw + 22), y, bw, bh), "#072E2A", "#00E5A8", "3. NHẮN TIN MẬT", "Khóa chữ & ảnh bằng\nchìa khóa ánh sáng!", "#00E5A8")
            self._arrow(p, 20 + bw + 2, y + bh * 0.5, 20 + bw + 20, y + bh * 0.5, "#FFD43B")
            self._arrow(p, 20 + 2 * bw + 24, y + bh * 0.5, 20 + 2 * bw + 42, y + bh * 0.5, "#00E5A8")
        p.end()


class StoryIntroDialog(QDialog):
    """Cau chuyen nhap mon 5 chuong (vuong vuc 0px) dan dat tu luong tu co ban den HERMEX."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Câu chuyện lượng tử - Khởi đầu cùng HERMEX")
        self.resize(700, 480)
        self._idx = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        # Dai 5 chuong co the bam chuyen nhanh
        pill_row = QHBoxLayout()
        pill_row.setSpacing(5)
        self._pills = []
        for i, ch in enumerate(STORY_CHAPTERS):
            b = QPushButton(str(ch["pill"]))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, idx=i: self._go(idx))
            self._pills.append(b)
            pill_row.addWidget(b, stretch=1)
        lay.addLayout(pill_row)

        self.visual = _StoryVisualCanvas()
        lay.addWidget(self.visual)

        card = QFrame()
        card.setObjectName("LightCard")
        card.setStyleSheet("QFrame#LightCard { border-left: 4px solid #FFD43B; }")
        cl = QVBoxLayout(card)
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
        lay.addWidget(card, stretch=1)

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

    def _go(self, idx: int):
        self._idx = max(0, min(len(STORY_CHAPTERS) - 1, int(idx)))
        self._render()

    def _next(self):
        if self._idx + 1 >= len(STORY_CHAPTERS):
            self.accept()
        else:
            self._idx += 1
            self._render()

    def _render(self):
        ch = STORY_CHAPTERS[self._idx]
        self.title_lbl.setText(str(ch["title"]))
        self.body_lbl.setText(str(ch["body"]))
        self.takeaway_lbl.setText(str(ch["takeaway"]))
        self.visual.set_chapter(self._idx)
        self.btn_prev.setEnabled(self._idx > 0)
        self.btn_next.setText("Bắt đầu ngay!" if self._idx == len(STORY_CHAPTERS) - 1 else "Tiếp ->")
        for i, b in enumerate(self._pills):
            if i == self._idx:
                b.setStyleSheet(
                    "background: #FFD43B; color: #080B33; border: 2px solid #080B33; "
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
