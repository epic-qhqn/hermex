"""Kho tri thuc Vat ly Luong tu chuan khoa hoc (Single Source of Truth cho Sidebar, Nut '?', Game va Mini-Lab)."""
from typing import Dict, List

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..core.sound_fx import SFX
from .pixel_sprites import get_icon

HONEST_SCIENCE_NOTE = (
    "Trung thực khoa học: HERMEX dùng tia laser đỏ 650 nm cổ điển (chùm nhiều photon) để minh họa trực quan "
    "cơ chế cốt lõi của BB84 và định luật Malus; chưa phải nguồn phát photon đơn lẻ."
)

# 6 khai niem cot loi: ngan gon, dung 100% vat ly, doc la hieu ban chat
QUANTUM_CONCEPTS: List[Dict[str, object]] = [
    {
        "id": "why_qkd",
        "title": "Vì sao cần QKD?",
        "tag": "BẢO MẬT VẬT LÝ",
        "tab_idx": 0,
        "short": (
            "Mật mã cổ điển (như RSA) dựa vào bài toán khó, có thể bị máy tính lượng tử phá bằng thuật toán Shor. "
            "QKD bảo mật bằng định luật vật lý: muốn nghe lén bắt buộc phải đo, mà đo sẽ để lại dấu vết!"
        ),
        "detail": (
            "1. Điểm yếu của mật mã khóa công khai (RSA/ECC): kẻ tấn công có thể thu trộm bản mã hôm nay rồi chờ máy tính lượng tử giải mã sau.\n"
            "2. Sức mạnh của QKD (Phân phối khóa lượng tử): Alice và Bob tạo ra chuỗi khóa bí mật dùng ánh sáng phân cực ngay lúc truyền. "
            "Nếu có kẻ nghe lén (Eve) đo trộm trên đường truyền, trạng thái ánh sáng lập tức bị xáo trộn -> hai bên phát hiện ra và hủy khóa ngay!"
        ),
    },
    {
        "id": "bb84",
        "title": "Giao thức BB84 là gì?",
        "tag": "2 CƠ SỞ + VÀ ×",
        "tab_idx": 0,
        "short": (
            "BB84 dùng 2 cơ sở không trực giao: Thẳng + (0°=0, 90°=1) và Chéo × (45°=0, 135°=1). "
            "Alice gửi ngẫu nhiên, Bob đo ngẫu nhiên, rồi chỉ công khai TÊN cơ sở qua Wi-Fi để lọc bit chung."
        ),
        "detail": (
            "4 bước cốt lõi của BB84 (Bennett & Brassard, 1984):\n"
            "- Bước 1 (Phát): Alice chọn ngẫu nhiên bit (0/1) và cơ sở (+ hoặc ×) rồi xoay kính phát tia tương ứng.\n"
            "- Bước 2 (Thu): Bob chọn ngẫu nhiên kính đo (+ hoặc ×) và ghi nhận kết quả sáng/tối.\n"
            "- Bước 3 (Sifting): Hai bên chỉ so sánh TÊN cơ sở qua mạng LAN (tuyệt đối không gửi bit!). Lượt trùng cơ sở được giữ lại làm khóa thô; lượt lệch cơ sở bị bỏ.\n"
            "- Bước 4 (Kiểm kênh): Trích một phần mẫu để tính tỉ lệ lỗi QBER và mức sáng L. Nếu vượt ngưỡng -> hủy khóa ngay!"
        ),
    },
    {
        "id": "superposition",
        "title": "Chồng chập & Sụp đổ",
        "tag": "CƠ HỌC LƯỢNG TỬ",
        "tab_idx": 1,
        "short": (
            "Photon phân cực chéo 45° khi xét trong cơ sở thẳng + ở trạng thái chồng chập: "
            "|45°> = (|0°> + |90°>)/√2. Đo bằng kính + buộc nó sụp đổ ngẫu nhiên 50/50 và mất trạng thái gốc!"
        ),
        "detail": (
            "Tại sao đo sai cơ sở lại làm hỏng thông tin?\n"
            "- Trong cơ học lượng tử, trạng thái phân cực 45° (cơ sở ×) là tổ hợp tuyến tính của hai trạng thái cơ sở +: |45°> = 1/√2 |0°> + 1/√2 |90°>.\n"
            "- Trước khi đo, photon không phải '0° hay 90° giấu sẵn', mà mang đồng thời cả hai biên độ xác suất (chồng chập).\n"
            "- Khi Bob (hoặc Eve) đo bằng kính thẳng +, trạng thái lập tức sụp đổ ngẫu nhiên về |0°> (50%) hoặc |90°> (50%). Trạng thái 45° ban đầu bị phá hủy vĩnh viễn!\n"
            "- Trên sa bàn laser cổ điển HERMEX, hiện tượng này thể hiện bằng định luật Malus: I = I₀·cos²(45°) = 50% (nửa sáng nửa tối)."
        ),
    },
    {
        "id": "no_cloning",
        "title": "Định lý Không nhân bản",
        "tag": "NO-CLONING",
        "tab_idx": 1,
        "short": (
            "Cơ học lượng tử chứng minh không thể sao chép chính xác một trạng thái lượng tử chưa biết. "
            "Eve không thể 'copy 1 bản photon rồi thả bản gốc đi nguyên vẹn' như sao chép dữ liệu Wi-Fi."
        ),
        "detail": (
            "Định lý Không nhân bản (Wootters & Zurek, 1982):\n"
            "- Với dữ liệu điện tử thông thường (bit 0/1 trên dây mạng hoặc sóng Wi-Fi), hacker dễ dàng sao chép nguyên vẹn mà không ai hay biết.\n"
            "- Với photon đơn lẻ ở trạng thái phân cực chưa biết |ψ>, tính tuyến tính của phép tiến hóa lượng tử cấm hoàn toàn mọi thiết bị sao chép |ψ> -> |ψ>|ψ>.\n"
            "- Do đó, kẻ nghe lén bắt buộc phải chặn đo rồi phát lại (intercept-resend), và hễ đoán sai cơ sở (50% số lượt) sẽ gây sai lệch tới 25% QBER!"
        ),
    },
    {
        "id": "malus_225",
        "title": "Malus & Góc điểm mù 22,5°",
        "tag": "ĐIỂM MẠNH HERMEX",
        "tab_idx": 2,
        "short": (
            "Ánh sáng qua kính phân cực tuân theo I = I₀·cos²(Δθ). Kính Eve đặt ở 22,5° có thể giữ QBER thấp "
            "nhưng qua 2 lần lọc làm độ sáng tụt còn cos⁴(22,5°) ≈ 72,9% -> HERMEX bắt gọn bằng QBER + L!"
        ),
        "detail": (
            "Tại sao chỉ kiểm tra QBER là chưa đủ trên mô hình quang học?\n"
            "- Nếu Eve đặt tấm phân cực đúng giữa hai cơ sở ở góc 22,5°, độ lệch với cả 0° và 45° đều chỉ là 22,5°.\n"
            "- Ánh sáng truyền qua kính Eve rồi qua kính Bob bị suy giảm 2 lần theo định luật Malus: I/I₀ = cos²(22,5°) × cos²(22,5°) = cos⁴(22,5°) ≈ 72,9%.\n"
            "- Dù tỉ lệ lỗi bit QBER vẫn còn thấp, độ sáng chuẩn hóa L tại cảm biến Bob tụt rõ rệt xuống dưới ngưỡng an toàn -> HERMEX phát tín hiệu ĐỎ và hủy khóa tức thì, đồng thời vẫn phân biệt rạch ròi với tay che tia (Đèn VÀNG, L < 24%)!"
        ),
    },
    {
        "id": "bb84_aes",
        "title": "Từ tia sáng đến AES-256",
        "tag": "MẬT MÃ ỨNG DỤNG",
        "tab_idx": 3,
        "short": (
            "Khóa BB84 được sửa lỗi Parity, băm SHA-256 thành khóa 256-bit rồi cấp cho AES-256-GCM. "
            "Khóa bí mật không bao giờ đi qua Wi-Fi - Eve đứng rình chỉ thấy mã Hex và ảnh nhiễu tuyết!"
        ),
        "detail": (
            "Chuỗi bảo mật khép kín của HERMEX:\n"
            "1. Tạo khóa quang học (BB84 + Sifting): Alice và Bob có cùng chuỗi bit bí mật mà không gửi bit nào qua Wi-Fi.\n"
            "2. Sửa lỗi Parity (Cascade rút gọn): Loại bỏ các bit lệch nhỏ do nhiễu môi trường để 2 bên khớp 100%.\n"
            "3. Rút gọn khóa bằng SHA-256: Khuếch tán đều thành khóa đối xứng đúng 256 bit.\n"
            "4. Mã hóa AES-256-GCM: Mã hóa tin nhắn & ảnh tốc độ cao kèm thẻ xác thực chống sửa đổi gói tin trên đường truyền LAN."
        ),
    },
]

# Giai thich ngan 2 dong cho Game & Ket qua kenh (tai su dung 1 nguon)
GAME_QUANTUM_SECRETS: Dict[str, str] = {
    "clean": "Trùng cơ sở (+ với +, × với ×) -> định luật Malus cho cos²(0°) = 100% sáng rõ, tạo khóa sạch!",
    "split": "Lệch cơ sở (45° gặp 0°) -> trạng thái chồng chập |45°> = (|0°>+|90°>)/√2 sụp đổ 50/50 nên Sifting bỏ đi.",
    "obstacle": "Vật cản đục chặn tia làm độ sáng L tụt sâu -> Đèn VÀNG (báo che tia, không báo nhầm Eve).",
    "eve_22.5": "Eve đặt kính 22,5°: QBER có thể vẫn thấp nhưng qua 2 lần lọc Malus khiến L ≈ cos⁴(22,5°) ≈ 73% -> Bị bắt!",
    "eve_45": "Eve đặt kính lệch 45° phá vỡ phân cực ban đầu -> QBER tăng vọt và ánh sáng yếu đi -> Hủy khóa ngay!",
    "eve_10": "Eve đặt kính chỉ lệch 10°: QBER chỉ khoảng 3% nên dễ qua mặt, nhưng độ sáng L tụt còn khoảng 70% -> vẫn bị bắt vì ánh sáng yếu!",
}


def get_concept(concept_id: str) -> Dict[str, object]:
    for item in QUANTUM_CONCEPTS:
        if item["id"] == concept_id:
            return item
    return QUANTUM_CONCEPTS[0]


class QuantumFactCard(QFrame):
    """The kien thuc Vat ly Luong tu gon dep dat trong Sidebar (vuong 0px, lat the 1 cham)."""

    open_minilab_tab = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("QuantumFactCard")
        self._idx = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 7, 8, 7)
        lay.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(4)
        self.tag_lbl = QLabel("")
        self.tag_lbl.setStyleSheet(
            "background: #FFD43B; color: #080B33; padding: 1px 5px; "
            "font-size: 9.5px; font-weight: 800; border: 1px solid #080B33;"
        )
        self.count_lbl = QLabel("1/6")
        self.count_lbl.setStyleSheet("color: #9AA6E0; font-family: 'JetBrains Mono', monospace; font-size: 10px; font-weight: 700;")
        top.addWidget(self.tag_lbl)
        top.addStretch(1)
        top.addWidget(self.count_lbl)
        lay.addLayout(top)

        self.title_lbl = QLabel("")
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setStyleSheet("color: #FFFFFF; font-size: 12px; font-weight: 800;")
        lay.addWidget(self.title_lbl)

        self.body_lbl = QLabel("")
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setStyleSheet("color: #DCE2FF; font-size: 10.5px; line-height: 1.25;")
        lay.addWidget(self.body_lbl)

        foot = QHBoxLayout()
        foot.setSpacing(4)
        btn_prev = QPushButton("<")
        btn_prev.setFixedWidth(26)
        btn_prev.setToolTip("Thẻ trước")
        btn_prev.clicked.connect(lambda: self._step(-1))
        btn_next = QPushButton(">")
        btn_next.setFixedWidth(26)
        btn_next.setToolTip("Thẻ tiếp")
        btn_next.clicked.connect(lambda: self._step(1))
        btn_more = QPushButton("Tìm hiểu")
        btn_more.setIcon(get_icon("gem_gold"))
        btn_more.setObjectName("FactMoreBtn")
        btn_more.clicked.connect(self._emit_open)
        foot.addWidget(btn_prev)
        foot.addWidget(btn_next)
        foot.addWidget(btn_more, stretch=1)
        lay.addLayout(foot)

        self._render()

    def _step(self, delta: int):
        SFX.play("click")
        self._idx = (self._idx + delta) % len(QUANTUM_CONCEPTS)
        self._render()

    def _render(self):
        c = QUANTUM_CONCEPTS[self._idx]
        self.tag_lbl.setText(str(c["tag"]))
        self.count_lbl.setText(f"{self._idx + 1}/{len(QUANTUM_CONCEPTS)}")
        self.title_lbl.setText(str(c["title"]))
        self.body_lbl.setText(str(c["short"]))

    def _emit_open(self):
        SFX.play("click")
        c = QUANTUM_CONCEPTS[self._idx]
        self.open_minilab_tab.emit(int(c["tab_idx"]))
