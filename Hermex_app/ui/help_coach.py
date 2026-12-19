"""Nut '?' giai thich nhanh va Mini-Lab STEM 5 tab (QKD & BB84, Chong chap & Malus, Diem mu 22.5, AES, Thu thach)."""
import math
from typing import Dict

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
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

from .quantum_cards import HONEST_SCIENCE_NOTE, get_concept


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
        self.setMinimumHeight(130)
        self.setMaximumHeight(150)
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
        r = min(46.0, h * 0.36)
        p.setPen(QPen(QColor("#334299"), 1.5))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QPen(QColor(150, 168, 255, 65), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))

        # Vector Bob (xanh ngoc) & Vector Alice (vang/do)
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
        p.drawText(QRectF(bx, 14, bw, 20), Qt.AlignmentFlag.AlignLeft, f"Cường độ qua kính Bob: {pct:.1f}%")
        bar_rect = QRectF(bx, 40, bw, 22)
        p.fillRect(bar_rect, QColor("#111952"))
        fill_col = "#00E5A8" if pct >= 85 else ("#FF2E55" if pct <= 15 else "#FFD43B")
        p.fillRect(QRectF(bx, 40, bw * (pct / 100.0), 22), QColor(fill_col))
        p.setPen(QPen(QColor("#FFFFFF"), 1.5))
        p.drawRect(bar_rect)

        p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
        p.setPen(QColor("#CBD5FF"))
        p.drawText(
            QRectF(bx, 72, bw, 46),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            f"Alice (vàng): {self._a_deg}° | Bob (xanh): {self._b_deg}°\n"
            f"Δθ = {d}° -> cos²({d}°) = {pct:.1f}%",
        )
        p.end()


class _EveCurveCanvas(QWidget):
    """Ve duong cong cos^4(theta_E) truc quan hoa goc diem mu 22.5 deg."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(130)
        self.setMaximumHeight(150)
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

        # Ve 2 duong cong cos^4 cho co so + va co so x, va trung binh L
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


class StemMiniLabDialog(QDialog):
    """Popup Mini-Lab 5 tab chuan khoa hoc: QKD/BB84, Chong chap/Malus, Eve 22.5, AES, 4 Thu thach."""

    try_scenario_requested = pyqtSignal(str)

    def __init__(self, completed: Dict[str, bool], initial_tab: int = 0, t_l_pct: float = 78.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Khám phá Vật lý Lượng tử & Mini-Lab STEM")
        self.resize(820, 580)
        self._completed = completed
        self._t_l_pct = t_l_pct

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        tabs = QTabWidget()
        tabs.setObjectName("WorkspaceTabs")
        tabs.addTab(self._build_qkd_bb84_tab(), "1. QKD && BB84")
        tabs.addTab(self._build_malus_tab(), "2. Chồng chập && Malus")
        tabs.addTab(self._build_eve225_tab(), "3. Điểm mù Eve 22,5°")
        tabs.addTab(self._build_aes_chain_tab(), "4. BB84 + AES-256")
        tabs.addTab(self._build_challenges_tab(), "5. 4 Thử thách")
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
        t.setStyleSheet("font-weight: 800; font-size: 13px; color: #080B33;")
        b = QLabel(body)
        b.setWordWrap(True)
        b.setStyleSheet("font-size: 12px; color: #1E2447; line-height: 1.35;")
        bl.addWidget(t)
        bl.addWidget(b)
        return box

    def _build_qkd_bb84_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        c1 = get_concept("why_qkd")
        c2 = get_concept("bb84")
        c3 = get_concept("no_cloning")
        lay.addWidget(self._info_box(str(c1["title"]), str(c1["detail"]), "#B00E37"))
        lay.addWidget(self._info_box(str(c2["title"]), str(c2["detail"]), "#1F2FBF"))
        lay.addWidget(self._info_box(str(c3["title"]), str(c3["detail"]), "#00A87A"))
        lay.addStretch(1)
        sc.setWidget(w)
        return sc

    def _build_malus_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        c_sup = get_concept("superposition")
        lay.addWidget(self._info_box(str(c_sup["title"]), str(c_sup["detail"]), "#FFD43B"))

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
            "padding: 8px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 700;"
        )

        p_row = QHBoxLayout()
        for t, a, b in (
            ("0° vs 0° (Bit 0)", 0, 0),
            ("90° vs 0° (Bit 1)", 90, 0),
            ("45° vs 0° (Chồng chập 50/50)", 45, 0),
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

        def _upd():
            a, b = sl_a.value(), sl_b.value()
            d = abs(a - b)
            pct = (math.cos(math.radians(d)) ** 2) * 100.0
            viz.set_angles(a, b)
            lbl_a.setText(f"Góc kính Alice (θA): {a}°")
            lbl_b.setText(f"Góc kính Bob (θB): {b}°")
            verdict = (
                "ĐỌC CHẮC BIT 0 (trùng góc)"
                if pct >= 85
                else ("ĐỌC CHẮC BIT 1 (vuông góc)" if pct <= 15 else "TRẠNG THÁI CHỒNG CHẬP 50/50 -> SIFTING BỎ")
            )
            res.setText(f"Δθ = {d}°  |  I / I₀ = cos²({d}°) = {pct:.1f}%  ->  {verdict}")

        sl_a.valueChanged.connect(_upd)
        sl_b.valueChanged.connect(_upd)
        _upd()
        return w

    def _build_eve225_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        c_m = get_concept("malus_225")
        lay.addWidget(self._info_box(str(c_m["title"]), str(c_m["detail"]), "#FF2E55"))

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
            "padding: 8px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 700;"
        )

        p_row = QHBoxLayout()
        for t, v in (("0°", 0), ("22,5° (Điểm mù!)", 225), ("45°", 450), ("67,5°", 675), ("90°", 900)):
            b = QPushButton(t)
            b.clicked.connect(lambda _=False, val=v: sl_e.setValue(val))
            p_row.addWidget(b)

        lay.addWidget(lbl_e)
        lay.addWidget(sl_e)
        lay.addLayout(p_row)
        lay.addWidget(out)

        def _upd():
            deg = sl_e.value() / 10.0
            lp = (math.cos(math.radians(deg)) ** 4) * 100.0
            lc = (math.cos(math.radians(45.0 - deg)) ** 4) * 100.0
            avg_l = (lp + lc) / 2.0
            curve.set_state(deg, self._t_l_pct)
            lbl_e.setText(f"Góc kính nghe lén Eve (θE): {deg:.1f}°")
            verdict = (
                f"PHÁT HIỆN NGHE LÉN (ĐÈN ĐỎ) - L = {avg_l:.1f}% < ngưỡng {self._t_l_pct:.0f}%"
                if avg_l < self._t_l_pct
                else f"Tia vẫn tương đối sáng (L = {avg_l:.1f}%) nhưng gây sai lệch cơ sở đối nghịch"
            )
            out.setText(
                f"Cơ sở + (0°): L ≈ cos⁴({deg:.1f}°) = {lp:.1f}%  |  "
                f"Cơ sở × (45°): L ≈ cos⁴({abs(45.0 - deg):.1f}°) = {lc:.1f}%\n"
                f"Trung bình L ≈ {avg_l:.1f}%  ->  {verdict}"
            )

        sl_e.valueChanged.connect(_upd)
        _upd()
        return w

    def _build_aes_chain_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        c_aes = get_concept("bb84_aes")
        lay.addWidget(self._info_box(str(c_aes["title"]), str(c_aes["detail"]), "#00A87A"))

        pipe = QFrame()
        pipe.setObjectName("HeroChamber")
        pl = QHBoxLayout(pipe)
        pl.setContentsMargins(10, 12, 10, 12)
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
        lay.addStretch(1)
        return w

    def _build_challenges_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        items = [
            ("green_secure_msg", "1. Tạo khóa Xanh & gửi tin mật AES-256-GCM", "clean"),
            ("yellow_obstacle", "2. Thử vật cản che tia -> Đèn Vàng (không báo nhầm Eve)", "obstacle"),
            ("red_eve_45", "3. Thử kính Eve 45° -> QBER tăng vọt, hủy khóa", "eve_45"),
            ("red_eve_22_5", "4. Thử góc điểm mù Eve 22,5° -> bắt bằng độ sáng L", "eve_22.5"),
        ]
        done_n = sum(1 for k, _, _ in items if self._completed.get(k))
        hdr = QLabel(f"Tiến độ thực hành STEM: {done_n} / {len(items)} thử thách đã hoàn thành")
        hdr.setStyleSheet("font-size: 13px; font-weight: 800; color: #080B33;")
        lay.addWidget(hdr)

        for key, title, scenario in items:
            row = QFrame()
            row.setObjectName("SoftBox")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 8, 10, 8)
            ok = bool(self._completed.get(key))
            lbl = QLabel(f"[{'XONG' if ok else 'CHƯA'}]  {title}")
            lbl.setStyleSheet(f"font-weight: 700; color: {'#047857' if ok else '#080B33'};")
            btn = QPushButton("Thử ngay trên sa bàn")
            btn.setObjectName("SoftCobaltBtn")
            btn.clicked.connect(lambda _=False, sc=scenario: (self.try_scenario_requested.emit(sc), self.accept()))
            rl.addWidget(lbl, stretch=1)
            rl.addWidget(btn)
            lay.addWidget(row)
        lay.addStretch(1)
        return w
