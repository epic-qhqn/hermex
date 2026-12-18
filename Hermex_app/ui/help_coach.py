"""Thanh Huong dan Ngu canh (Coach Strip), nut '?' giai thich nhanh va Mini-Lab STEM."""
import math
from typing import Dict

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


COACH_STEPS = [
    (
        "lan",
        "Bước 1 · Ghép đôi 2 máy LAN (hoặc chọn Giả lập)",
        "Máy Alice bấm 'Mở trạm chờ LAN'. Máy Bob chọn tên Alice tự dò trong Wi-Fi (hoặc bấm 'Cùng máy') rồi kết nối. Có thể bật nút 'Sơ đồ mạch' trên thanh trên để xem chi tiết đi dây C1815 & LM393.",
    ),
    (
        "calib",
        "Bước 2 · Tự hiệu chuẩn ánh sáng phòng (~6 giây)",
        "Bấm 'Hiệu chuẩn 3 bước' để trừ nền sáng phòng học và lưu bảng calib_2d.json cho 2 góc 0°/45°. Nếu đã hiệu chuẩn sẵn ở phòng này, bạn có thể bấm Skip để đo khóa ngay.",
    ),
    (
        "bb84",
        "Bước 3 · Đang phát & đo ánh sáng phân cực BB84",
        "Alice xoay kính 0°/90° (+) hoặc 45°/135° (×). Khi góc 45° đi qua kính 0° (chồng chập/lệch cơ sở), cường độ còn 50% nên kết quả ngẫu nhiên! Mỗi lượt: xoay servo → tắt Laser đọc nền tối → bật Laser đọc độ sáng thực.",
    ),
    (
        "result_green",
        "Bước 4 · ĐÈN XANH — Kênh an toàn, khóa AES-256 đã mở!",
        "Tỷ lệ lỗi QBER thấp và độ sáng L đạt ngưỡng. Hai máy đã sửa nốt bit lệch bằng Parity và băm SHA-256 (khóa KHÔNG đi qua Wi-Fi). Hãy qua tab 'Nhắn tin & Gửi tệp' để thử nhắn tin mật!",
    ),
    (
        "result_red",
        "Bước 4 · ĐÈN ĐỎ — Phát hiện nghe lén (kể cả góc điểm mù 22,5°)!",
        "Kính phân cực lạ ở khe giữa làm tăng QBER (20–50%) hoặc làm tụt mức sáng L dưới ngưỡng (78%) tại góc 22,5° (cos⁴ 22,5° ≈ 73%). Hệ thống đã HỦY KHÓA ngay và khóa nút gửi mật.",
    ),
    (
        "result_yellow",
        "Bước 4 · ĐÈN VÀNG — Vật cản che ngang tia sáng",
        "Mức sáng L tụt dưới 24% do tay/giấy che kín tia, không phải kính nghe lén Eve. Hãy bỏ vật cản và chạy lại phiên tạo khóa.",
    ),
]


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
        box.setWindowTitle(f"Giải thích nhanh — {self._title}")
        box.setText(self._text)
        box.setIcon(QMessageBox.Icon.Information)
        ml_btn = None
        if self._with_minilab and self._on_minilab is not None:
            ml_btn = box.addButton("Mở thí nghiệm kéo góc", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Đã hiểu", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if ml_btn is not None and box.clickedButton() == ml_btn:
            self._on_minilab()


class StepCoachStrip(QFrame):
    """Thanh huong dan tich hop truc tiep theo ngu canh, gon gang, co nut '?' & Skip nhanh."""

    skip_requested = pyqtSignal()
    open_minilab_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CoachStrip")
        self._idx = 0
        self._dismissed = False
        self._build_ui()
        self.set_stage("lan")

    def _build_ui(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(8)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.title_lbl = QLabel("")
        self.title_lbl.setStyleSheet("font-weight: 800; font-size: 12px; color: #080B33;")
        self.body_lbl = QLabel("")
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setStyleSheet("font-size: 11.5px; color: #232A52;")
        col.addWidget(self.title_lbl)
        col.addWidget(self.body_lbl)
        lay.addLayout(col, stretch=1)

        self.btn_lab = QPushButton("? Mini-Lab && Thử thách")
        self.btn_lab.setObjectName("SoftCobaltBtn")
        self.btn_lab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lab.clicked.connect(self.open_minilab_requested.emit)

        self.btn_next = QPushButton("Bước tiếp ▸")
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.clicked.connect(self._advance_step)

        self.btn_skip = QPushButton("Skip / Ẩn")
        self.btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_skip.clicked.connect(self._dismiss)

        lay.addWidget(self.btn_lab)
        lay.addWidget(self.btn_next)
        lay.addWidget(self.btn_skip)

    def set_stage(self, key: str):
        if self._dismissed:
            return
        for i, (k, title, desc) in enumerate(COACH_STEPS):
            if k == key:
                self._idx = i
                self.title_lbl.setText(title)
                self.body_lbl.setText(desc)
                break

    def show_again(self):
        self._dismissed = False
        self.setVisible(True)

    def _advance_step(self):
        self._idx = (self._idx + 1) % len(COACH_STEPS)
        _, title, desc = COACH_STEPS[self._idx]
        self.title_lbl.setText(title)
        self.body_lbl.setText(desc)
        self.skip_requested.emit()

    def _dismiss(self):
        self._dismissed = True
        self.setVisible(False)
        self.skip_requested.emit()


class StemMiniLabDialog(QDialog):
    """Popup Mini-Lab ngan gon cho hoc sinh keo goc Malus / Chong chap / Goc 22.5 & 4 Thu thach."""

    try_scenario_requested = pyqtSignal(str)

    def __init__(self, completed: Dict[str, bool], initial_tab: int = 0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Giải thích Khái niệm & Mini-Lab STEM (Malus · Chồng chập · Góc 22,5°)")
        self.resize(780, 540)
        self._completed = completed

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        tabs = QTabWidget()
        tabs.setObjectName("WorkspaceTabs")
        tabs.addTab(self._build_malus_tab(), "1. Malus && Chồng chập 45°")
        tabs.addTab(self._build_eve225_tab(), "2. Điểm mù Eve 22,5°")
        tabs.addTab(self._build_challenges_tab(), "3. 4 Thử thách Sa bàn")
        tabs.setCurrentIndex(max(0, min(2, initial_tab)))
        lay.addWidget(tabs, stretch=1)

        note = QLabel(
            "Lưu ý khoa học trung thực: Mô hình dùng laser đỏ phổ thông để mô phỏng trực quan quy tắc BB84 (chưa phải photon đơn lẻ)."
        )
        note.setStyleSheet("font-size: 11px; color: #232A52; font-weight: 600;")
        lay.addWidget(note)

    def _build_malus_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        desc = QLabel(
            "• Định luật Malus: I = I₀·cos²(θA − θB). Trùng góc (Δθ = 0°) → rất sáng (Bit 0). Vuông góc (90°) → tối (Bit 1).\n"
            "• Chồng chập lượng tử trực quan: Khi Alice gửi góc 45° (|45°⟩ = 1/√2|0°⟩ + 1/√2|90°⟩) mà Bob đo ở 0°, ánh sáng tụt còn đúng 50% (nửa sáng nửa tối → ngẫu nhiên 50/50!)."
        )
        desc.setWordWrap(True)
        lay.addWidget(desc)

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
        res.setStyleSheet("background: #080B33; color: #FFD43B; border: 2px solid #080B33; padding: 10px; font-family: 'JetBrains Mono', monospace;")

        p_row = QHBoxLayout()
        for t, a, b in (("0° vs 0° (Bit 0)", 0, 0), ("90° vs 0° (Bit 1)", 90, 0), ("45° vs 0° (Chồng chập 50/50)", 45, 0), ("135° vs 45° (Bit 1)", 135, 45)):
            btn = QPushButton(t)
            btn.clicked.connect(lambda _=False, va=a, vb=b: (sl_a.setValue(va), sl_b.setValue(vb)))
            p_row.addWidget(btn)

        lay.addWidget(lbl_a)
        lay.addWidget(sl_a)
        lay.addWidget(lbl_b)
        lay.addWidget(sl_b)
        lay.addLayout(p_row)
        lay.addWidget(res)
        lay.addStretch(1)

        def _upd():
            a, b = sl_a.value(), sl_b.value()
            d = abs(a - b)
            pct = (math.cos(math.radians(d)) ** 2) * 100.0
            lbl_a.setText(f"Góc kính Alice (θA): {a}°")
            lbl_b.setText(f"Góc kính Bob (θB): {b}°")
            verdict = "ĐỌC CHẮC BIT 0" if pct >= 85 else ("ĐỌC CHẮC BIT 1" if pct <= 15 else "RANH GIỚI 50% (LỆCH CƠ SỞ → SIFTING BỎ)")
            res.setText(f"Δθ = {d}°  |  I / I₀ = cos²({d}°) = {pct:.1f}%  →  {verdict}")

        sl_a.valueChanged.connect(_upd)
        sl_b.valueChanged.connect(_upd)
        _upd()
        return w

    def _build_eve225_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        lay.addWidget(QLabel("Kéo góc kính Eve (θE) đặt vào khe giữa để thấy vì sao QBER bỏ sót góc 22,5° nhưng Mức sáng L bắt được:"))

        sl_e = QSlider(Qt.Orientation.Horizontal)
        sl_e.setRange(0, 900)
        sl_e.setValue(225)
        lbl_e = QLabel()
        out = QLabel()
        out.setWordWrap(True)
        out.setStyleSheet("background: #080B33; color: #FFFFFF; border: 2px solid #080B33; padding: 10px; font-family: 'JetBrains Mono', monospace;")

        p_row = QHBoxLayout()
        for t, v in (("0°", 0), ("22,5° (Điểm mù!)", 225), ("45°", 450), ("67,5°", 675), ("90°", 900)):
            b = QPushButton(t)
            b.clicked.connect(lambda _=False, val=v: sl_e.setValue(val))
            p_row.addWidget(b)

        lay.addWidget(lbl_e)
        lay.addWidget(sl_e)
        lay.addLayout(p_row)
        lay.addWidget(out)
        lay.addStretch(1)

        def _upd():
            deg = sl_e.value() / 10.0
            lp = (math.cos(math.radians(deg)) ** 4) * 100.0
            lc = (math.cos(math.radians(45.0 - deg)) ** 4) * 100.0
            lavg = 0.5 * (lp + lc)
            qber = 0.5 * ((50.0 if lp < 50.0 else 3.5) + (50.0 if lc < 50.0 else 3.5))
            lbl_e.setText(f"Góc kính Eve (θE): {deg:.1f}°")
            flag = "BẮT ĐƯỢC NHỜ MỨC SÁNG L < 78% (ĐIỂM MÙ!)" if abs(deg - 22.5) <= 4 else ("BẮT ĐƯỢC NHỜ QBER > 15%" if qber > 15 else "ĐÈN ĐỎ (SUY GIẢM L)")
            out.setText(f"Nhóm (+): {lp:.1f}% | Nhóm (×): {lc:.1f}%\nL trung bình ≈ {lavg:.1f}% | QBER ≈ {qber:.1f}%\n→ {flag}")

        sl_e.valueChanged.connect(_upd)
        _upd()
        return w

    def _build_challenges_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        items = [
            ("green_secure_msg", "1. Tạo khóa Xanh & gửi tin mật AES-256-GCM", "clean"),
            ("yellow_obstacle", "2. Thử vật cản che tia → Đèn Vàng (không báo nhầm Eve)", "obstacle"),
            ("red_eve_45", "3. Thử kính Eve 45° → QBER tăng vọt, Đèn Đỏ", "eve_45"),
            ("red_eve_22_5", "4. Phá góc điểm mù Eve 22,5° → Mức sáng L bắt sống!", "eve_22.5"),
        ]
        for key, title, scen in items:
            row = QFrame()
            row.setObjectName("SoftBox")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(10, 8, 10, 8)
            done = self._completed.get(key, False)
            lbl = QLabel(f"{'✓' if done else '○'}  {title}")
            lbl.setStyleSheet(f"font-weight: 800; color: {'#047857' if done else '#080B33'};")
            btn = QPushButton("Thử trên sa bàn →")
            btn.setObjectName("SoftCobaltBtn")
            btn.clicked.connect(lambda _=False, s=scen: (self.try_scenario_requested.emit(s), self.accept()))
            rl.addWidget(lbl, stretch=1)
            rl.addWidget(btn)
            lay.addWidget(row)
        lay.addStretch(1)
        return w
