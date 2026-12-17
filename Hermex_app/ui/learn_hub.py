"""Trung tam Hoc nhanh STEM (Giai thich khai niem de hieu cho hoc sinh + Mini-Lab + 4 Thu thach)."""
import math
from typing import Dict

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


class LearnHubWidget(QWidget):
    """Giup hoc sinh hieu app lam gi, dinh luat Malus, chong chap luong tu, goc 22.5 va thu thach."""

    try_scenario_requested = pyqtSignal(str)  # clean | obstacle | eve_45 | eve_22.5

    def __init__(self, parent=None):
        super().__init__(parent)
        self._completed: Dict[str, bool] = {
            "green_secure_msg": False,
            "yellow_obstacle": False,
            "red_eve_45": False,
            "red_eve_22_5": False,
        }
        self._challenge_badges: Dict[str, QLabel] = {}
        self._build_ui()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        # --- TRAI: 5 THE KIEN THUC NGAN GON + MINI-LAB TUONG TAC ---
        left_col = QVBoxLayout()
        left_col.setSpacing(10)

        nav_row = QHBoxLayout()
        nav_row.setSpacing(6)
        topics = [
            "1. Tổng quan",
            "2. Định luật Malus",
            "3. Chồng chập",
            "4. Eve && 22,5°",
            "5. Sifting && AES",
        ]
        self._topic_btns = []
        for idx, label in enumerate(topics):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(idx == 0)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=idx: self._select_topic(i))
            nav_row.addWidget(b)
            self._topic_btns.append(b)
        left_col.addLayout(nav_row)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_card_overview())
        self.stack.addWidget(self._build_card_malus())
        self.stack.addWidget(self._build_card_superposition())
        self.stack.addWidget(self._build_card_eve_225())
        self.stack.addWidget(self._build_card_aes())
        left_col.addWidget(self.stack, stretch=1)
        root.addLayout(left_col, stretch=3)

        # --- PHAI: 4 THU THACH STEM TREN SA BAN ---
        right_card = QFrame()
        right_card.setObjectName("Card")
        right_card.setMinimumWidth(300)
        right_card.setMaximumWidth(350)
        rc_lay = QVBoxLayout(right_card)
        rc_lay.setContentsMargins(12, 12, 12, 12)
        rc_lay.setSpacing(10)

        hdr = QLabel("🏆 4 THỬ THÁCH STEM TRÊN SA BÀN")
        hdr.setObjectName("SectionTitle")
        rc_lay.addWidget(hdr)

        self.score_lbl = QLabel("Tiến độ của bạn: 0 / 4 huy hiệu")
        self.score_lbl.setStyleSheet(
            "background: #EEF2FF; color: #1E3A8A; border-radius: 7px; padding: 6px 10px; font-weight: 800;"
        )
        rc_lay.addWidget(self.score_lbl)

        challenges = [
            (
                "green_secure_msg",
                "Thử thách 1 · Tạo khóa Xanh & gửi tin mật",
                "Chạy BB84 trên đường truyền sạch để bật Đèn Xanh, rồi gửi 1 tin nhắn hoặc tệp ở chế độ Bảo mật BB84.",
                "clean",
            ),
            (
                "yellow_obstacle",
                "Thử thách 2 · Phân biệt vật cản (Đèn Vàng)",
                "Đặt tay/tờ giấy (hoặc chọn Vật cản đục ở chế độ Giả lập) vào khe giữa để thấy máy báo Vàng chứ không báo nhầm Eve.",
                "obstacle",
            ),
            (
                "red_eve_45",
                "Thử thách 3 · Bắt quả tang Eve 45°",
                "Thả kính phân cực góc 45° vào khe giữa → xem QBER tăng vọt 20–50%, máy báo Đèn Đỏ và hủy khóa ngay.",
                "eve_45",
            ),
            (
                "red_eve_22_5",
                "Thử thách 4 · Phá giải góc điểm mù 22,5°",
                "Thả kính Eve ở góc 22,5°: QBER vẫn thấp như kênh sạch, nhưng mức sáng L giảm còn ~65–70% vẫn bị Hermex bắt sống!",
                "eve_22.5",
            ),
        ]

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        ch_host = QWidget()
        ch_lay = QVBoxLayout(ch_host)
        ch_lay.setContentsMargins(0, 0, 4, 0)
        ch_lay.setSpacing(8)

        for key, title, desc, scenario in challenges:
            box = QFrame()
            box.setObjectName("SoftTintCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 8, 10, 8)
            bl.setSpacing(5)
            top = QHBoxLayout()
            t = QLabel(title)
            t.setWordWrap(True)
            t.setStyleSheet("font-weight: 800; color: #0B1136; font-size: 12px;")
            badge = QLabel("Chưa xong")
            badge.setStyleSheet(
                "background: #E2E8F0; color: #475569; border-radius: 6px; padding: 2px 7px; font-size: 10.5px; font-weight: 700;"
            )
            self._challenge_badges[key] = badge
            top.addWidget(t, stretch=1)
            top.addWidget(badge)
            bl.addLayout(top)

            d = QLabel(desc)
            d.setWordWrap(True)
            d.setStyleSheet("color: #475569; font-size: 11.5px;")
            bl.addWidget(d)

            btn = QPushButton("Thử ngay trên sa bàn →")
            btn.setObjectName("SoftBtn")
            btn.clicked.connect(lambda _=False, sc=scenario: self.try_scenario_requested.emit(sc))
            bl.addWidget(btn)
            ch_lay.addWidget(box)

        ch_lay.addStretch(1)
        scroll.setWidget(ch_host)
        rc_lay.addWidget(scroll, stretch=1)
        root.addWidget(right_card)

        self._select_topic(0)

    def _select_topic(self, idx: int):
        self.stack.setCurrentIndex(idx)
        for i, b in enumerate(self._topic_btns):
            b.blockSignals(True)
            b.setChecked(i == idx)
            b.blockSignals(False)
            if i == idx:
                b.setStyleSheet("background: #2446E6; color: #FFFFFF; border: none; font-weight: 800;")
            else:
                b.setStyleSheet("")

    def mark_challenge_done(self, key: str):
        if key not in self._completed or self._completed[key]:
            return
        self._completed[key] = True
        badge = self._challenge_badges.get(key)
        if badge:
            badge.setText("✓ Đã đạt")
            badge.setStyleSheet(
                "background: #DCFCE7; color: #047857; border: 1px solid #10B981; "
                "border-radius: 6px; padding: 2px 7px; font-size: 10.5px; font-weight: 800;"
            )
        done = sum(1 for v in self._completed.values() if v)
        self.score_lbl.setText(f"Tiến độ của bạn: {done} / 4 huy hiệu" + (" 🎉 XUẤT SẮC!" if done == 4 else ""))

    # ------------------------------------------------------------------
    # 5 THE KIEN THUC CHI TIET NHUNG SIEU DE HIEU
    # ------------------------------------------------------------------

    def _wrap_card(self, title: str, subtitle: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        h = QLabel(title)
        h.setStyleSheet("font-size: 16px; font-weight: 800; color: #0B1136;")
        s = QLabel(subtitle)
        s.setWordWrap(True)
        s.setStyleSheet("font-size: 12.5px; color: #475569;")
        lay.addWidget(h)
        lay.addWidget(s)
        return card, lay

    def _build_card_overview(self) -> QWidget:
        card, lay = self._wrap_card(
            "HERMEX làm gì? — Tạo chìa khóa bí mật bằng ánh sáng",
            "Bình thường khi 2 máy tính gửi mật khẩu qua Wi-Fi, kẻ nghe lén (Eve) có thể âm thầm chép lại mà không ai hay biết. "
            "HERMEX dùng giao thức lượng tử BB84 (1984) để tạo khóa bằng ánh sáng phân cực ngay trên bàn học:",
        )
        steps = [
            ("Bước 1 · Biến bit thành góc ánh sáng", "Alice xoay tấm phim phân cực theo 1 trong 2 nhóm góc: Thẳng (+) gồm 0° (bit 0), 90° (bit 1) hoặc Chéo (×) gồm 45° (bit 0), 135° (bit 1)."),
            ("Bước 2 · Bob tự xoay kính đo ánh sáng", "Ở đầu nhận, Bob xoay kính ngẫu nhiên về 0° (+) hoặc 45° (×). Nếu trùng nhóm góc với Alice, ánh sáng rất sáng hoặc rất tối → đọc đúng 100% bit!"),
            ("Bước 3 · So nhóm góc & Bắt kẻ nghe lén", "Hai máy chỉ nói qua Wi-Fi tên nhóm (+ hay ×), KHÔNG gửi bit. Nếu có Eve chèn kính nghe lén, ánh sáng bị đổi góc khiến lỗi QBER tăng vọt hoặc độ sáng L tụt xuống → ĐÈN ĐỎ hủy khóa!"),
            ("Bước 4 · Nhắn tin & gửi tệp bất khả xâm phạm", "Khi kênh ĐÈN XANH, hai máy biến chuỗi bit chung thành khóa AES-256-GCM để mã hóa tin nhắn và tệp ảnh gửi qua mạng nội bộ."),
        ]
        for st_t, st_d in steps:
            box = QFrame()
            box.setObjectName("SoftTintCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 8, 12, 8)
            bl.setSpacing(3)
            t = QLabel(st_t)
            t.setStyleSheet("font-weight: 800; color: #2446E6;")
            d = QLabel(st_d)
            d.setWordWrap(True)
            d.setStyleSheet("color: #1E293B; font-size: 12.5px;")
            bl.addWidget(t)
            bl.addWidget(d)
            lay.addWidget(box)
        lay.addStretch(1)
        return card

    def _build_card_malus(self) -> QWidget:
        card, lay = self._wrap_card(
            "Phân cực ánh sáng & Định luật Malus (Vật lý lớp 11)",
            "Ánh sáng là sóng ngang. Kính phân cực giống như một hàng rào khe song song chỉ cho sóng dao động cùng phương đi qua. "
            "Khi đi qua 2 kính lệch nhau góc Δθ, độ sáng lọt qua tuân theo công thức:  I = I₀ · cos²(θA − θB).",
        )

        # Mini-Lab keo goc tuong tac
        lab = QFrame()
        lab.setObjectName("DarkCard")
        ll = QVBoxLayout(lab)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.setSpacing(8)
        lt = QLabel("🔬 THÍ NGHIỆM NHỎ: TỰ XOAY KÍNH ALICE & BOB")
        lt.setObjectName("DarkSectionTitle")
        ll.addWidget(lt)

        self.sl_a = QSlider(Qt.Orientation.Horizontal)
        self.sl_a.setRange(0, 180)
        self.sl_a.setValue(0)
        self.sl_b = QSlider(Qt.Orientation.Horizontal)
        self.sl_b.setRange(0, 180)
        self.sl_b.setValue(0)

        self.lbl_malus_a = QLabel("Góc Alice (θA): 0°")
        self.lbl_malus_a.setStyleSheet("color: #FDA4AF; font-weight: 700;")
        self.lbl_malus_b = QLabel("Góc Bob (θB): 0°")
        self.lbl_malus_b.setStyleSheet("color: #93C5FD; font-weight: 700;")
        self.lbl_malus_res = QLabel()
        self.lbl_malus_res.setWordWrap(True)
        self.lbl_malus_res.setStyleSheet(
            "font-family: 'JetBrains Mono', monospace; font-size: 13px; color: #F6C927; "
            "background: rgba(255,255,255,0.06); border-radius: 8px; padding: 10px;"
        )

        # Nut preset goc BB84
        p_row = QHBoxLayout()
        for label, a, b in (
            ("Song song (0° vs 0° · Bit 0)", 0, 0),
            ("Vuông góc (90° vs 0° · Bit 1)", 90, 0),
            ("Lệch cơ sở (45° vs 0° · 50/50)", 45, 0),
            ("Cùng chéo (135° vs 45° · Bit 1)", 135, 45),
        ):
            btn = QPushButton(label)
            btn.setStyleSheet("background: #1B277A; color: #E2E8F0; border: 1px solid #4C5BB8; font-size: 11px;")
            btn.clicked.connect(lambda _=False, va=a, vb=b: (self.sl_a.setValue(va), self.sl_b.setValue(vb)))
            p_row.addWidget(btn)

        ll.addWidget(self.lbl_malus_a)
        ll.addWidget(self.sl_a)
        ll.addWidget(self.lbl_malus_b)
        ll.addWidget(self.sl_b)
        ll.addLayout(p_row)
        ll.addWidget(self.lbl_malus_res)
        lay.addWidget(lab)

        def _update_malus():
            a = self.sl_a.value()
            b = self.sl_b.value()
            d = abs(a - b)
            ratio = math.cos(math.radians(d)) ** 2
            pct = ratio * 100.0
            if pct >= 85:
                verdict = "RẤT SÁNG → Bob đọc chắc chắn BIT 0"
            elif pct <= 15:
                verdict = "RẤT TỐI → Bob đọc chắc chắn BIT 1"
            else:
                verdict = "NỬA SÁNG NỬA TỐI (~50%) → Lệch cơ sở! Kết quả đọc ngẫu nhiên, bước Sifting sẽ bỏ lượt này."
            self.lbl_malus_a.setText(f"Góc Alice (θA): {a}°")
            self.lbl_malus_b.setText(f"Góc Bob (θB): {b}°")
            self.lbl_malus_res.setText(
                f"Độ lệch Δθ = |{a}° − {b}°| = {d}°\n"
                f"Cường độ ánh sáng tới LDR: I / I₀ = cos²({d}°) = {pct:.1f}%\n"
                f"Kết luận: {verdict}"
            )

        self.sl_a.valueChanged.connect(_update_malus)
        self.sl_b.valueChanged.connect(_update_malus)
        _update_malus()
        lay.addStretch(1)
        return card

    def _build_card_superposition(self) -> QWidget:
        card, lay = self._wrap_card(
            "Chồng chập lượng tử (Superposition) hiểu trong 30 giây",
            "Trong máy tính thường, 1 bit chỉ có thể là 0 HOẶC 1. Trong thế giới lượng tử, 1 hạt ánh sáng (photon) có thể ở trạng thái 'vừa là một phần 0, vừa là một phần 1' trước khi bị đo!",
        )
        points = [
            (
                "🌟 Hình dung trực quan bằng góc 45°",
                "Hãy tưởng tượng góc 0° là trạng thái |0⟩ (nằm ngang) và góc 90° là trạng thái |1⟩ (thẳng đứng). "
                "Khi Alice xoay kính tới góc 45° (chéo), vectơ dao động của ánh sáng nằm chính giữa 0° và 90°:\n"
                "    |45°⟩  =  (1/√2)·|0°⟩  +  (1/√2)·|90°⟩\n"
                "Nghĩa là nó mang đồng thời 50% thành phần ngang (0) và 50% thành phần đứng (1)!",
            ),
            (
                "🎲 Điều kỳ diệu khi Bob chọn SAI cơ sở đo",
                "Nếu Bob đặt kính ở nhóm thẳng (+) 0° để đo một photon đang ở góc 45°, thiên nhiên BẮT BUỘC hạt photon phải 'tung đồng xu' chọn ngẫu nhiên: "
                "50% cơ hội lọt qua thành 0, và 50% bị chặn thành 1 — đồng thời phá hủy hoàn toàn trạng thái 45° ban đầu! "
                "Đó chính là nguyên nhân kẻ nghe lén Eve KHÔNG THỂ đo trộm mà không để lại dấu vết.",
            ),
            (
                "⚖️ Lưu ý khoa học trung thực (Mục 1.3 Báo cáo KHKT)",
                "Mô hình HERMEX dùng chùm laser đỏ phổ thông (nhiều tỉ photon cùng lúc) chứ chưa phát từng hạt photon đơn lẻ. "
                "Ở góc 45° so với 0°, chùm laser giảm cường độ đúng một nửa (I = 0,5·I₀, nằm đúng ranh giới sáng/tối) nên mô phỏng rất trực quan quy tắc BB84 phục vụ học tập STEM.",
            ),
        ]
        for pt, pd in points:
            box = QFrame()
            box.setObjectName("SoftTintCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 9, 12, 9)
            t = QLabel(pt)
            t.setStyleSheet("font-weight: 800; color: #0B1136;")
            d = QLabel(pd)
            d.setWordWrap(True)
            d.setStyleSheet("color: #1E293B; font-size: 12.5px;")
            bl.addWidget(t)
            bl.addWidget(d)
            lay.addWidget(box)
        lay.addStretch(1)
        return card

    def _build_card_eve_225(self) -> QWidget:
        card, lay = self._wrap_card(
            "Vì sao Eve bị bắt? Và bí mật của Góc điểm mù 22,5°",
            "Nếu Eve đặt kính phân cực vào khe giữa, tia sáng bị 'phân cực lại' theo góc θE trước khi tới Bob. "
            "Kéo thanh góc Eve bên dưới để thấy điều xảy ra với QBER và Mức sáng L:",
        )

        lab = QFrame()
        lab.setObjectName("DarkCard")
        ll = QVBoxLayout(lab)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.setSpacing(8)
        lt = QLabel("🕵️ THÍ NGHIỆM NHỎ: ĐÓNG VAI EVE CHÈN KÍNH Ở GÓC θE")
        lt.setObjectName("DarkSectionTitle")
        ll.addWidget(lt)

        self.sl_eve = QSlider(Qt.Orientation.Horizontal)
        self.sl_eve.setRange(0, 900)  # buoc 0.1 deg -> 22.5 = 225
        self.sl_eve.setValue(225)
        self.lbl_eve_ang = QLabel("Góc kính Eve (θE): 22,5°")
        self.lbl_eve_ang.setStyleSheet("color: #F6C927; font-weight: 800;")

        presets = QHBoxLayout()
        for txt, val in (("0°", 0), ("22,5° (Điểm mù!)", 225), ("45°", 450), ("67,5°", 675), ("90°", 900)):
            b = QPushButton(txt)
            b.setStyleSheet("background: #1B277A; color: #FFFFFF; border: 1px solid #4C5BB8; font-size: 11px;")
            b.clicked.connect(lambda _=False, v=val: self.sl_eve.setValue(v))
            presets.addWidget(b)

        self.lbl_eve_out = QLabel()
        self.lbl_eve_out.setWordWrap(True)
        self.lbl_eve_out.setStyleSheet(
            "font-family: 'JetBrains Mono', monospace; font-size: 12.5px; color: #E2E8F0; "
            "background: rgba(255,255,255,0.06); border-radius: 8px; padding: 10px;"
        )

        ll.addWidget(self.lbl_eve_ang)
        ll.addWidget(self.sl_eve)
        ll.addLayout(presets)
        ll.addWidget(self.lbl_eve_out)
        lay.addWidget(lab)

        def _update_eve():
            deg = self.sl_eve.value() / 10.0
            # Truong hop Alice = Bob = 0° (nhom +) va Alice = Bob = 45° (nhom x)
            l_plus = (math.cos(math.radians(deg)) ** 4) * 100.0
            l_cross = (math.cos(math.radians(45.0 - deg)) ** 4) * 100.0
            l_avg = 0.5 * (l_plus + l_cross)
            # QBER uoc tinh khi 1 trong 2 nhom bi suy giam qua nguong 50% hoac dao bit
            err_plus = 50.0 if l_plus < 50.0 else 3.5
            err_cross = 50.0 if l_cross < 50.0 else 3.5
            qber_est = 0.5 * (err_plus + err_cross)

            if abs(deg - 22.5) <= 4.0:
                status = "⚠️ GÓC ĐIỂM MÙ! QBER vẫn thấp (~3-5%) vì cả 2 nhóm đều > 50%, NHƯNG độ sáng L tụt còn ~73% (thực tế 60-70%) < 78% → HERMEX VẪN BÁO ĐÈN ĐỎ!"
            elif qber_est > 15.0:
                status = "🚨 ĐÈN ĐỎ DỄ DÀNG: QBER tăng vọt > 20% VÀ độ sáng giảm mạnh → Bị phát hiện ngay lập tức!"
            else:
                status = "🚨 ĐÈN ĐỎ: Độ sáng nhóm lệch bị suy giảm dưới ngưỡng an toàn 78%."

            self.lbl_eve_ang.setText(f"Góc kính Eve (θE): {deg:.1f}°")
            self.lbl_eve_out.setText(
                f"• Ánh sáng lọt qua ở nhóm (+, 0°):  cos⁴({deg:.1f}°) = {l_plus:.1f}%\n"
                f"• Ánh sáng lọt qua ở nhóm (×, 45°): cos⁴({abs(45.0 - deg):.1f}°) = {l_cross:.1f}%\n"
                f"• Mức sáng trung bình L ≈ {l_avg:.1f}%  |  QBER ước tính ≈ {qber_est:.1f}%\n"
                f"{status}"
            )

        self.sl_eve.valueChanged.connect(_update_eve)
        _update_eve()
        lay.addStretch(1)
        return card

    def _build_card_aes(self) -> QWidget:
        card, lay = self._wrap_card(
            "Từ chuỗi bit ánh sáng → Khóa AES-256-GCM bảo mật tệp & tin nhắn",
            "Sau khi hoàn thành các lượt đo ánh sáng, 2 máy thực hiện 4 bước mật mã chuẩn mà KHÔNG BAO GIỜ gửi khóa qua Wi-Fi:",
        )
        items = [
            ("1. Sifting (Lọc khóa)", "Alice và Bob công khai nhóm góc (+ hay ×). Chỉ giữ các lượt trùng nhóm (~50% số lượt). Các lượt lệch nhóm bị vứt bỏ."),
            ("2. Lấy mẫu kiểm tra QBER & L", "Trích ngẫu nhiên 25% số bit chung ra so công khai để tính QBER & mức sáng L. Kiểm xong XÓA NGAY 25% này để không lộ khóa!"),
            ("3. Sửa lỗi Parity", "Nếu đèn phòng làm sai lẻ tẻ 1–2 bit ở trạng thái Đèn Xanh, 2 máy chia nhóm 8 bit so tổng chẵn/lẻ (Parity) + tìm nhị phân để sửa khớp 100%."),
            ("4. Băm SHA-256 & Mã hóa AES-256-GCM", "Chuỗi bit bí mật được băm bằng SHA-256 ra đúng 256 bit (32 byte) làm khóa cho thuật toán AES-256-GCM (chuẩn ngân hàng & HTTPS), kèm thẻ xác thực chống sửa trộm gói tin!"),
        ]
        for t, d in items:
            box = QFrame()
            box.setObjectName("SoftTintCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 8, 12, 8)
            tl = QLabel(t)
            tl.setStyleSheet("font-weight: 800; color: #047857;")
            dl = QLabel(d)
            dl.setWordWrap(True)
            dl.setStyleSheet("color: #1E293B; font-size: 12.5px;")
            bl.addWidget(tl)
            bl.addWidget(dl)
            lay.addWidget(box)
        lay.addStretch(1)
        return card
