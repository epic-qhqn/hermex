"""Kho tri thuc Vat ly Luong tu chuan khoa hoc (Single Source of Truth cho Sidebar, Nut '?', Game va Mini-Lab).

Thiet ke su pham 3 tang (Progressive Disclosure) bam sat bao cao KHKT HERMEX:
- Tang 1 (hook): Cau hoi ngan goi to mo, khong cong thuc.
- Tang 2 (plain): Giai thich doi thuong 2 cau, de hieu ngay cho hoc sinh THCS/THPT.
- Tang 3 (science): Kien thuc & cong thuc chuan xac 100% khi muon dao sau.
"""
from typing import Dict, List

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..core.sound_fx import SFX
from .pixel_sprites import get_icon

HONEST_SCIENCE_NOTE = (
    "Trung thực khoa học: HERMEX dùng tia laser đỏ 650 nm cổ điển (chùm nhiều photon) để minh họa trực quan "
    "cơ chế cốt lõi của BB84 và định luật Malus; chưa phải nguồn phát photon đơn lẻ."
)

# 10 khai niem cot loi theo mo hinh 3 tang (2 the dau la nen tang: bit, khoa, kinh phan cuc) (giu tuong thich 'short' & 'detail' cho code cu)
QUANTUM_CONCEPTS: List[Dict[str, object]] = [
    {
        "id": "basics",
        "title": "Bắt đầu: bit, khóa và 3 nhân vật",
        "tag": "LÀM QUEN",
        "tab_idx": 0,
        "hook": "Alice, Bob và Eve là ai, và vì sao họ cần chung một dãy số 0 và 1 bí mật?",
        "plain": (
            "Máy tính ghi mọi thứ bằng số 0 và 1, mỗi số gọi là một bit. Alice và Bob muốn có chung một dãy bit bí mật "
            "để làm chìa khóa, còn Eve là kẻ đứng giữa đường truyền, rình lấy dãy bit đó."
        ),
        "science": (
            "- Bit là đơn vị nhỏ nhất của thông tin, chỉ nhận giá trị 0 hoặc 1.\n"
            "- Khóa là một dãy bit bí mật dùng để mã hóa và giải mã tin nhắn, giống chìa khóa chung của hai người.\n"
            "- Alice là người gửi, Bob là người nhận, Eve là kẻ nghe lén. Trên sa bàn HERMEX, Alice gửi bit bằng tia laser, "
            "còn Bob nhận bằng cảm biến ánh sáng."
        ),
    },
    {
        "id": "polarizer",
        "title": "Kính phân cực và tia laser",
        "tag": "ÁNH SÁNG PHÂN CỰC",
        "tab_idx": 0,
        "hook": "Nếu kính của Bob vuông góc với hướng của tia thì Bob thấy gì?",
        "plain": (
            "Kính phân cực giống khe cửa chớp: chỉ cho ánh sáng đi qua khi nó cùng hướng với khe. "
            "Alice xoay kính để chọn hướng cho tia laser, Bob xoay kính của mình rồi xem tia còn sáng hay tối để đọc bit."
        ),
        "science": (
            "- Ánh sáng dao động theo một hướng nào đó, gọi là phân cực. Kính phân cực chỉ cho qua phần ánh sáng dao động cùng hướng với nó.\n"
            "- Kính cùng hướng với tia thì gần như sáng 100%, lệch 90° thì gần như tối, lệch 45° thì còn khoảng một nửa.\n"
            "- Quy luật này gọi là định luật Malus: I = I₀·cos²(góc lệch). HERMEX dựa vào nó để gửi và đọc bit bằng độ sáng."
        ),
    },
    {
        "id": "why_qkd",
        "title": "Vì sao cần QKD?",
        "tag": "BẢO MẬT VẬT LÝ",
        "tab_idx": 0,
        "hook": "Làm sao gửi 1 chìa khóa mật ngay trước mặt kẻ nghe lén mà biết chắc nó có bị nhìn trộm?",
        "plain": (
            "Khóa mạng thường (như RSA) dựa vào bài toán khó, máy tính lượng tử tương lai có thể giải ra. "
            "Còn QKD tạo khóa bằng ánh sáng: hễ có người nhìn trộm là phải đo, mà đo sẽ làm tia sáng biến dạng ngay!"
        ),
        "science": (
            "1. Mật mã khóa công khai (RSA/ECC) có nguy cơ bị phá bởi thuật toán Shor trên máy tính lượng tử đủ lớn.\n"
            "2. QKD (Phân phối khóa lượng tử) bảo vệ khâu trao đổi khóa dựa trên định luật vật lý: bất kỳ phép đo lén nào "
            "trên kênh quang cũng làm nhiễu trạng thái phân cực, khiến hai bên phát hiện ra và hủy khóa kịp thời."
        ),
    },
    {
        "id": "bb84",
        "title": "Giao thức BB84 là gì?",
        "tag": "2 CƠ SỞ + VÀ ×",
        "tab_idx": 0,
        "hook": "Hai người chỉ nói chuyện công khai qua Wi-Fi, sao vẫn chốt được mật khẩu bí mật chung?",
        "plain": (
            "Alice và Bob dùng 2 kiểu đặt kính: thẳng (+) hoặc chéo (×). Khi nói chuyện qua Wi-Fi, hai bên chỉ hỏi nhau "
            "'lượt này bạn đặt kính kiểu nào?' chứ tuyệt đối không đọc giá trị bit 0 hay 1. Lượt nào trùng kiểu thì giữ làm khóa."
        ),
        "science": (
            "4 bước cốt lõi của BB84 (Bennett & Brassard, 1984):\n"
            "- Phát: Alice chọn ngẫu nhiên bit (0/1) và cơ sở (+: 0°=0, 90°=1; ×: 45°=0, 135°=1).\n"
            "- Thu: Bob chọn ngẫu nhiên kính đo + (0°) hoặc × (45°) rồi ghi mức sáng/tối.\n"
            "- Sifting: Chỉ công khai TÊN cơ sở qua LAN; giữ lượt trùng, bỏ lượt lệch.\n"
            "- Kiểm kênh: Trích mẫu tính tỉ lệ lỗi QBER và mức sáng L; vượt ngưỡng là hủy khóa ngay."
        ),
    },
    {
        "id": "superposition",
        "title": "Chồng chập & Sụp đổ",
        "tag": "CƠ HỌC LƯỢNG TỬ",
        "tab_idx": 1,
        "hook": "Tại sao tia sáng nghiêng 45° gặp kính thẳng 0° lại biến thành trò tung đồng xu 50/50?",
        "plain": (
            "Kính thẳng chỉ hiểu 2 hướng: đứng (0°) hoặc nằm (90°). Tia nghiêng 45° nằm đúng giữa hai hướng đó "
            "nên khi ép đi qua kính thẳng, nó chỉ còn 50% cơ hội lọt qua và thông tin góc 45° ban đầu mất luôn."
        ),
        "science": (
            "Trạng thái phân cực 45° (cơ sở ×) là chồng chập của hai trạng thái cơ sở +:\n"
            "|45°> = 1/√2 |0°> + 1/√2 |90°>.\n"
            "Khi đo bằng kính +, trạng thái sụp đổ ngẫu nhiên về |0°> (50%) hoặc |90°> (50%), phá hủy trạng thái gốc. "
            "Trên chùm laser cổ điển của HERMEX, quy tắc này hiện ra qua định luật Malus: I = I₀·cos²(45°) = 50%."
        ),
    },
    {
        "id": "no_cloning",
        "title": "Định lý Không nhân bản",
        "tag": "NO-CLONING",
        "tab_idx": 0,
        "hook": "Sao kẻ nghe lén không copy 1 bản tia sáng để dành rồi thả bản gốc đi tiếp bình thường?",
        "plain": (
            "Với tin nhắn Wi-Fi, hacker dễ dàng sao chép y hệt mà không ai biết. Nhưng với một photon lượng tử "
            "chưa biết trước góc, tự nhiên cấm tuyệt đối việc sao chép nguyên vẹn bản thứ hai!"
        ),
        "science": (
            "Định lý Không nhân bản (Wootters & Zurek, 1982): Tính tuyến tính của cơ học lượng tử không cho phép tồn tại "
            "máy sao chép biến |ψ> chưa biết thành |ψ>|ψ>. Kẻ nghe lén buộc phải chặn đo rồi phát lại (intercept-resend), "
            "và 50% số lượt đoán sai cơ sở sẽ đẩy QBER lên khoảng 25%."
        ),
    },
    {
        "id": "malus_225",
        "title": "Malus & Góc điểm mù 22,5°",
        "tag": "ĐIỂM MẠNH HERMEX",
        "tab_idx": 2,
        "hook": "Nếu kẻ nghe lén khéo léo đặt kính đúng giữa hai cơ sở (22,5°) thì có lọt lưới không?",
        "plain": (
            "Nếu chỉ đếm lỗi bit (QBER), góc 22,5° gần như thoát vì lỗi vẫn thấp (3%-6%). Nhưng ánh sáng đi qua 2 lần kính "
            "bị mờ đi rõ rệt (còn khoảng 60%-73%), nên đo thêm độ sáng L là tóm gọn ngay!"
        ),
        "science": (
            "Theo định luật Malus qua 2 lớp phân cực (Alice -> Eve 22,5° -> Bob):\n"
            "I / I₀ = cos²(22,5°) × cos²(22,5°) = cos⁴(22,5°) ≈ 72,9% (thực nghiệm còn ~60%-70% do hao hụt phim).\n"
            "Vì mức sáng vẫn > 50%, Bob ít đọc sai bit nhưng độ sáng chuẩn hóa L tụt dưới ngưỡng an toàn (75%-80%) "
            "-> HERMEX bật Đèn Đỏ hủy khóa ngay lập tức."
        ),
    },
    {
        "id": "laser_vs_photon",
        "title": "Laser cổ điển vs Photon đơn",
        "tag": "TRUNG THỰC KHOA HỌC",
        "tab_idx": 1,
        "hook": "Tia laser đỏ trên bàn học có phải là từng hạt lượng tử đơn lẻ như trong phòng lab lớn không?",
        "plain": (
            "Chưa phải! Đèn laser đỏ phát ra hàng tỉ photon cùng lúc nên rất dễ quan sát trên bàn học. "
            "Nhờ vậy ta mô phỏng đúng quy tắc góc BB84, nhưng ngoài thực tế người ta phải dùng nguồn photon đơn."
        ),
        "science": (
            "- Giống nhau: Cùng minh họa quy tắc chọn 2 cơ sở (+/×), sàng lọc khóa (Sifting), định luật Malus và báo động nghe lén.\n"
            "- Khác nhau: Nếu là chùm laser cổ điển nhiều photon, kẻ nghe lén tinh vi có thể tách một phần rất nhỏ ánh sáng mà chưa chạm ngưỡng L. "
            "Nguồn photon đơn trong QKD thực thụ chặn được luôn kiểu tấn công này nhờ định lý Không nhân bản."
        ),
    },
    {
        "id": "control_plastic",
        "title": "Nhóm đối chứng: Nhựa trong",
        "tag": "TƯ DUY THỰC NGHIỆM",
        "tab_idx": 2,
        "hook": "Đặt một tấm nhựa trong suốt không phân cực vào tia sáng, máy có báo động nhầm là Eve không?",
        "plain": (
            "Không! Tấm nhựa trong làm tia tối đi chút xíu (còn 85%-90%) nhưng không bẻ lệch hướng phân cực. "
            "Nó là 'nhóm đối chứng' giúp chứng minh HERMEX không báo động giả khi ánh sáng chỉ yếu nhẹ."
        ),
        "science": (
            "Trong thực nghiệm KHKT (Phụ lục IIIa Bảng 3.3), hai nhóm đối chứng gồm:\n"
            "- Đường truyền sạch: QBER 2%-6%, L = 90%-100% -> Đèn Xanh.\n"
            "- Tấm nhựa trong suốt không phân cực: QBER 3%-6%, L = 85%-90% -> Vẫn Đèn Xanh.\n"
            "Chỉ khi phân cực bị can thiệp (kể cả góc 22,5° làm L tụt 60%-70%) mới báo Đèn Đỏ."
        ),
    },
    {
        "id": "bb84_aes",
        "title": "Từ tia sáng đến AES-256",
        "tag": "MẬT MÃ ỨNG DỤNG",
        "tab_idx": 3,
        "hook": "Có chuỗi bit 0/1 từ tia sáng rồi thì tin nhắn và ảnh được giấu đi bằng cách nào?",
        "plain": (
            "Chuỗi bit được sửa nốt vài lỗi nhỏ rồi đúc thành một 'chìa khóa vàng' 256-bit để khóa AES-256-GCM. "
            "Chìa khóa này không bao giờ đi qua Wi-Fi nên Eve chỉ thấy toàn mã rối và ảnh nhiễu tuyết!"
        ),
        "science": (
            "Chuỗi bảo mật khép kín của HERMEX:\n"
            "1. BB84 + Sifting: Tạo chuỗi bit chung trên kênh quang.\n"
            "2. Sửa lỗi Parity (Cascade rút gọn): Khớp 100% bit lệch nhỏ do nhiễu.\n"
            "3. Băm SHA-256: Khuếch tán đều thành khóa đối xứng 256-bit.\n"
            "4. AES-256-GCM: Mã hóa tin nhắn & tệp kèm thẻ xác thực chống sửa đổi."
        ),
    },
]

# Tinh huong sa ban nen thu cho tung the (nut "Thu" tren the Sidebar)
TRY_TARGETS: Dict[str, str] = {
    "basics": "clean",
    "polarizer": "clean",
    "why_qkd": "eve_45",
    "bb84": "clean",
    "superposition": "eve_45",
    "no_cloning": "eve_45",
    "malus_225": "eve_22.5",
    "laser_vs_photon": "clean",
    "control_plastic": "plastic",
    "bb84_aes": "chat",
}

# Giu tuong thich nguoc voi cac noi doc truong 'short' / 'detail'
for _c in QUANTUM_CONCEPTS:
    _c.setdefault("short", _c["plain"])
    _c.setdefault("detail", _c["science"])

# Lo trinh tu kien thuc SGK THCS -> THPT -> Luong tu (theo Phu luc IIIa Muc 2.2)
CURRICULUM_BRIDGE: List[Dict[str, str]] = [
    {
        "grade": "KHTN 7 & 9",
        "topic": "Truyền thẳng & Ohm",
        "link": "Tia sáng đi thẳng vào phễu đen giúp phát hiện bóng vật cản (Đèn Vàng); điện trở bảo vệ đèn laser đỏ.",
        "action": "obstacle",
    },
    {
        "grade": "Vật lý 10",
        "topic": "Bánh răng & Sai số",
        "link": "Quay cơ khí luôn có độ rơ nên máy xoay 1 chiều, chờ ổn định và lấy trung vị nhiều mẫu ADC để giảm sai số.",
        "action": "clean",
    },
    {
        "grade": "Vật lý 11",
        "topic": "Phân cực & Malus",
        "link": "Ánh sáng là sóng ngang; kính lọc xoay góc tuân theo I = I₀·cos²(Δθ), dùng để mã hóa bit 0/1 và bắt góc 22,5°.",
        "action": "eve_22.5",
    },
    {
        "grade": "Vật lý 12",
        "topic": "Photon lượng tử",
        "link": "Đối chiếu sự giống nhau về quy tắc chọn cơ sở BB84 và sự khác nhau giữa chùm laser với từng photon đơn lẻ.",
        "action": "eve_45",
    },
    {
        "grade": "Tin học THPT",
        "topic": "ADC, LAN & AES",
        "link": "ESP32 đọc ADC 12-bit, hai máy trao đổi tên cơ sở qua TCP/IP rồi dùng khóa chung mã hóa AES-256-GCM.",
        "action": "plastic",
    },
]

# Tom tat so lieu do thuc te tu Phu luc IIIa (Bang 3.2 & Bang 3.3)
REAL_EXPERIMENTS_SUMMARY: Dict[str, List[tuple]] = {
    "calibration_before_after": [
        ("1 ngưỡng cố định", "Đúng góc chỉ 59%-84% (trôi khi đổi sáng)", "Tự hiệu chuẩn theo góc + phễu đen -> Tách rõ bit 0/1"),
        ("Chờ cảm biến 0,1s", "Lỗi nền 10%-18% (chưa tạo khóa được)", "Chờ 0,3s + lấy trung vị mẫu -> Lỗi nền còn 2%-5%"),
        ("Đèn trần & độ rơ", "Đọc nhầm 7%-10% khi đổi chiều quay", "Xoay tiếp cận 1 chiều -> Ổn định 3%-6% khi bật đèn"),
    ],
    "five_scenarios": [
        ("Kênh sạch (đối chứng)", "2%-6%", "90%-100%", "Đèn Xanh (tạo khóa 90%-95%)"),
        ("Nhựa trong (đối chứng)", "3%-6%", "85%-90%", "Đèn Xanh (không báo nhầm)"),
        ("Tay / giấy che tia", "Mất tín hiệu", "< 10%", "Đèn Vàng (tạm dừng)"),
        ("Kính Eve góc lệch 45°", "20%-50%", "15%-60%", "Đèn Đỏ (hủy khóa ngay)"),
        ("Kính Eve điểm mù 22,5°", "3%-6%", "60%-70%", "Đèn Đỏ (bắt nhờ độ sáng L!)"),
    ],
}

# Mini-quiz "Doan truoc - Thu sau" (ngan gon, kich thich to mo)
CURIOSITY_QUIZZES: List[Dict[str, object]] = [
    {
        "id": "q_plastic",
        "question": "Đặt tấm nhựa trong suốt không phân cực vào tia sáng, đèn nào sẽ sáng?",
        "options": ["Đèn Đỏ (nghi Eve)", "Đèn Vàng (vật cản)", "Đèn Xanh (an toàn)"],
        "answer_idx": 2,
        "explain": "Tấm nhựa trong chỉ giảm sáng nhẹ (85%-90%), không làm lệch phân cực nên máy vẫn báo Đèn Xanh!",
        "scenario": "plastic",
    },
    {
        "id": "q_eve225",
        "question": "Eve xoay kính nghe lén đúng 22,5° thì tỉ lệ lỗi bit (QBER) thay đổi thế nào?",
        "options": ["Tăng vọt 40%", "Gần như vẫn thấp (3%-6%)", "Rớt về đúng 0%"],
        "answer_idx": 1,
        "explain": "Đó chính là 'điểm mù' 22,5°! QBER vẫn thấp nên HERMEX phải đo thêm mức sáng L (tụt còn ~60%-73%) để tóm Eve.",
        "scenario": "eve_22.5",
    },
    {
        "id": "q_superpos",
        "question": "Alice gửi tia chéo 45°, Bob dùng kính thẳng 0° đo thì độ sáng còn bao nhiêu?",
        "options": ["100% (rất sáng)", "50% (nửa sáng nửa tối)", "0% (tối đen)"],
        "answer_idx": 1,
        "explain": "Vì cos²(45°) = 50% (chồng chập 50/50), kết quả nằm đúng ranh giới sáng/tối nên bước Sifting phải bỏ đi.",
        "scenario": "clean",
    },
    {
        "id": "q_obstacle",
        "question": "Bạn vô tình đưa tay che ngang tia laser thì hệ thống sẽ phản ứng ra sao?",
        "options": ["Báo Đèn Vàng (vật cản)", "Báo Đèn Đỏ (có Eve)", "Vẫn tạo khóa bình thường"],
        "answer_idx": 0,
        "explain": "Ánh sáng tụt rất sâu (< 10%-24%) nên máy nhận diện đây là vật cản vô tình, không báo nhầm thành nghe lén.",
        "scenario": "obstacle",
    },
]

# Chi gan cau hoi goi to mo cho DUNG 3 khoanh khac dat gia (khong lam dung tren moi luot!)
CHANNEL_CURIOSITY_PROMPTS: Dict[str, str] = {
    "RED_EVE_22_5": "Đố bạn: Sao lỗi bit vẫn thấp mà đèn vẫn Đỏ? (Mở Khám phá -> mục 3 để xem đồ thị!)",
    "GREEN_PLASTIC": "Đố bạn: Tấm nhựa làm tối nhẹ mà sao vẫn Đèn Xanh? (Nhóm đối chứng không lệch phân cực!)",
    "YELLOW_OBSTACLE": "Gợi ý: Đèn Vàng chỉ là vật cản che tia - khác gì so với bị Eve nghe lén?",
}

# Giai thich ngan 2 dong cho Game & Ket qua kenh (giu nguyen du khoa, ke ca 'eve_10' cua dev kia)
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
    """The goi to mo 2 nhip dat trong Sidebar: Cau hoi 'Do ban...' -> bam Xem dap an -> Mo sau Mini-Lab."""

    open_minilab_tab = pyqtSignal(int)
    try_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("QuantumFactCard")
        self._idx = 0
        self._revealed = False
        self._seen_ids = set()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 7, 8, 7)
        lay.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(4)
        self.tag_lbl = QLabel("")
        self.tag_lbl.setStyleSheet(
            "background: #FFD43B; color: #080B33; padding: 1px 5px; "
            "font-size: 9px; font-weight: 800; border: 1px solid #080B33;"
        )
        self.count_lbl = QLabel(f"1/{len(QUANTUM_CONCEPTS)}")
        self.count_lbl.setStyleSheet("color: #9AA6E0; font-family: 'JetBrains Mono', monospace; font-size: 10px; font-weight: 700;")
        top.addWidget(self.tag_lbl)
        top.addStretch(1)
        top.addWidget(self.count_lbl)
        lay.addLayout(top)

        self.title_lbl = QLabel("")
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setStyleSheet("color: #FFFFFF; font-size: 11.5px; font-weight: 800;")
        lay.addWidget(self.title_lbl)

        self.body_lbl = QLabel("")
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setStyleSheet("color: #DCE2FF; font-size: 10.5px; line-height: 1.25;")
        lay.addWidget(self.body_lbl)

        foot = QHBoxLayout()
        foot.setSpacing(4)
        btn_prev = QPushButton("<")
        btn_prev.setFixedWidth(24)
        btn_prev.setToolTip("Thẻ trước")
        btn_prev.clicked.connect(lambda: self._step(-1))
        btn_next = QPushButton(">")
        btn_next.setFixedWidth(24)
        btn_next.setToolTip("Thẻ tiếp")
        btn_next.clicked.connect(lambda: self._step(1))
        self.btn_flip = QPushButton("Xem đáp án")
        self.btn_flip.setObjectName("FactMoreBtn")
        self.btn_flip.clicked.connect(self._on_primary_click)
        self.btn_flip.setToolTip("Xem lời giải thích, bấm lần nữa để học sâu hơn")
        self.btn_try = QPushButton("Thử")
        self.btn_try.setToolTip("Chọn sẵn tình huống tương ứng trên sa bàn")
        self.btn_try.clicked.connect(self._emit_try)
        foot.addWidget(btn_prev)
        foot.addWidget(btn_next)
        foot.addWidget(self.btn_flip, stretch=1)
        foot.addWidget(self.btn_try)
        lay.addLayout(foot)

        self._render()

    def _step(self, delta: int):
        SFX.play("click")
        self._idx = (self._idx + delta) % len(QUANTUM_CONCEPTS)
        self._revealed = False
        self._render()

    def _on_primary_click(self):
        SFX.play("click")
        c = QUANTUM_CONCEPTS[self._idx]
        if not self._revealed:
            self._revealed = True
            self._seen_ids.add(str(c["id"]))
            self._render()
        else:
            self.open_minilab_tab.emit(int(c["tab_idx"]))

    def _render(self):
        c = QUANTUM_CONCEPTS[self._idx]
        n = len(QUANTUM_CONCEPTS)
        self.tag_lbl.setText(str(c["tag"]))
        seen_txt = f" · Đọc {len(self._seen_ids)}/{n}" if self._seen_ids else ""
        self.count_lbl.setText(f"{self._idx + 1}/{n}{seen_txt}")
        self.title_lbl.setText(str(c["title"]))
        if not self._revealed:
            self.body_lbl.setText(f"Đố bạn: {c['hook']}")
            self.body_lbl.setStyleSheet("color: #FFE58F; font-size: 10.5px; font-weight: 700; line-height: 1.25;")
            self.btn_flip.setIcon(get_icon("gem_gold"))
            self.btn_flip.setText("Xem đáp án")
        else:
            self.body_lbl.setText(str(c["plain"]))
            self.body_lbl.setStyleSheet("color: #DCE2FF; font-size: 10.5px; font-weight: 500; line-height: 1.25;")
            self.btn_flip.setIcon(get_icon("key"))
            self.btn_flip.setText("Tìm hiểu sâu")

    def _emit_try(self):
        SFX.play("click")
        target = TRY_TARGETS.get(str(QUANTUM_CONCEPTS[self._idx]["id"]), "")
        if target:
            self.try_requested.emit(target)

    def explored_count(self) -> int:
        return len(self._seen_ids)
