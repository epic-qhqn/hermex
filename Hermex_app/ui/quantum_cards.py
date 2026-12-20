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
    "Lưu ý nhỏ: HERMEX dùng tia laser đỏ thường (rất nhiều hạt sáng đi cùng lúc) để bạn dễ nhìn cách BB84 "
    "và định luật Malus hoạt động, chưa phải nguồn phát từng hạt ánh sáng đơn lẻ như phòng lab chuyên nghiệp."
)

# 10 khai niem cot loi theo mo hinh 3 tang (2 the dau la nen tang: bit, khoa, kinh phan cuc)
QUANTUM_CONCEPTS: List[Dict[str, object]] = [
    {
        "id": "basics",
        "title": "Làm quen: bit, khóa và 3 nhân vật",
        "tag": "LÀM QUEN",
        "tab_idx": 0,
        "hook": "Alice, Bob và Eve là ai, và sao họ cứ phải tranh nhau một dãy số 0 với 1?",
        "plain": (
            "Mọi tin nhắn hay bức ảnh trong máy tính thực ra đều được viết bằng hai số 0 và 1, mỗi số gọi là một bit. "
            "Alice muốn gửi dãy bit bí mật làm chìa khóa cho Bob, còn Eve là người đứng giữa rình xem lén."
        ),
        "science": (
            "Trong mật mã, người ta hay đặt tên cho ba vai: Alice gửi, Bob nhận và Eve nghe lén. "
            "Chìa khóa là một dãy bit bí mật dùng để khóa và mở tin nhắn; chỉ cần hai bên có cùng dãy bit đó là nói chuyện riêng tư được. "
            "Trên sa bàn HERMEX, Alice gửi từng bit bằng tia laser, còn Bob nhìn vào độ sáng tối qua cảm biến để đoán lại."
        ),
    },
    {
        "id": "polarizer",
        "title": "Kính phân cực giống khe cửa chớp",
        "tag": "ÁNH SÁNG",
        "tab_idx": 0,
        "hook": "Khi hai tấm kính đặt vuông góc nhau, tia laser đi tới sẽ ra sao?",
        "plain": (
            "Bạn cứ hình dung kính phân cực giống một hàng rào có khe hẹp. Tia sáng dao động cùng hướng với khe thì chui qua êm ru, "
            "còn lệch hướng thì bị chặn bớt lại. Alice và Bob chỉ cần xoay kính là gửi và đọc được bit 0 hoặc 1."
        ),
        "science": (
            "Ánh sáng là sóng ngang dao động theo một phương nhất định gọi là phương phân cực. "
            "Kính đặt cùng hướng với tia thì tia qua gần như trọn vẹn (gần 100%), vuông góc 90° thì gần như tắt hẳn, còn nghiêng 45° thì lọt qua một nửa. "
            "Mối liên hệ này là định luật Malus: I = I₀·cos²(Δθ), với Δθ là góc lệch giữa hướng tia và hướng kính."
        ),
    },
    {
        "id": "why_qkd",
        "title": "Sao phải tạo khóa bằng ánh sáng?",
        "tag": "BẢO MẬT",
        "tab_idx": 0,
        "hook": "Làm sao gửi chìa khóa mật ngay trước mặt kẻ nghe lén mà biết chắc không ai nhìn trộm?",
        "plain": (
            "Mật khẩu mạng thông thường giống một ổ khóa có phép toán cực khó, nhưng máy tính lượng tử sau này có thể tính ra được. "
            "Còn cách tạo khóa bằng ánh sáng thì khác: ai muốn nhìn trộm đều buộc phải chạm vào tia sáng, mà hễ chạm vào là tia sáng biến đổi ngay, hai người gửi nhận sẽ thấy liền."
        ),
        "science": (
            "Các hệ khóa công khai như RSA hay ECC dựa trên độ khó toán học và có nguy cơ bị thuật toán Shor phá trên máy tính lượng tử đủ mạnh. "
            "Phân phối khóa lượng tử (QKD) chuyển sang dựa vào định luật vật lý: hễ có người đo lén trên đường truyền là trạng thái phân cực bị xáo trộn, "
            "giúp hai bên phát hiện sớm và bỏ ngay khóa cũ trước khi gửi tin quan trọng."
        ),
    },
    {
        "id": "bb84",
        "title": "Chốt khóa bí mật dù nói chuyện công khai",
        "tag": "BB84",
        "tab_idx": 0,
        "hook": "Alice và Bob cứ nói chuyện bình thường qua Wi-Fi, sao vẫn ra được mật khẩu mà Eve không biết?",
        "plain": (
            "Hai người thống nhất dùng hai kiểu đặt kính: thẳng (+) và chéo (×). "
            "Lúc trao đổi qua Wi-Fi, họ chỉ hỏi nhau 'lượt này đặt kính kiểu nào?' chứ tuyệt đối không đọc số 0 hay 1. "
            "Lượt nào trùng kiểu thì giữ lại làm khóa, lượt nào lệch thì bỏ."
        ),
        "science": (
            "Giao thức BB84 do Bennett và Brassard đề xuất năm 1984 gồm bốn bước rõ ràng: "
            "Alice chọn ngẫu nhiên bit và kiểu kính (+ dùng 0°/90°, × dùng 45°/135°) để phát; "
            "Bob chọn ngẫu nhiên kính đo + (0°) hoặc × (45°) rồi đọc sáng tối; "
            "hai bên công khai tên kiểu kính để lọc khóa (Sifting); "
            "cuối cùng trích một phần nhỏ kiểm tra tỉ lệ lỗi QBER và độ sáng L để xem có ai can thiệp không."
        ),
    },
    {
        "id": "superposition",
        "title": "Tia nghiêng 45° gặp kính thẳng",
        "tag": "CHỒNG CHẬP",
        "tab_idx": 1,
        "hook": "Tại sao tia sáng nghiêng 45° gặp kính thẳng 0° lại hóa thành trò tung đồng xu 50/50?",
        "plain": (
            "Hãy tưởng tượng kính thẳng như một hàng rào có khe đứng. Tia nghiêng 45° nằm đúng lưng chừng giữa đứng và nằm, "
            "nên khi đi qua khe đứng nó giống như tung đồng xu: một nửa lọt qua, một nửa bị chặn lại. "
            "Quan trọng hơn, phần lọt qua đã bị nắn thành tia đứng luôn, quên hẳn góc nghiêng ban đầu."
        ),
        "science": (
            "Với từng hạt sáng lượng tử, trạng thái 45° là chồng chập của hai trạng thái 0° và 90°: "
            "|45°> = 1/√2 |0°> + 1/√2 |90°>. "
            "Đo bằng kính thẳng sẽ làm trạng thái sụp đổ ngẫu nhiên về |0°> (50%) hoặc |90°> (50%), làm mất thông tin góc gốc. "
            "Trên chùm laser cổ điển của HERMEX, điều này hiện ra qua định luật Malus với cos²(45°) = 50%."
        ),
    },
    {
        "id": "no_cloning",
        "title": "Vì sao Eve không chép trộm tia sáng?",
        "tag": "KHÔNG CHÉP",
        "tab_idx": 0,
        "hook": "Nếu Eve copy một bản tia sáng để dành rồi thả bản gốc đi tiếp thì sao ai biết được?",
        "plain": (
            "Tin nhắn thường trên Wi-Fi thì hacker sao chép y hệt trong tích tắc. Nhưng với một hạt sáng lượng tử chưa biết trước góc, "
            "tự nhiên không cho phép tạo ra bản sao giống hệt. Muốn đọc trộm, Eve buộc phải chặn tia, đoán bừa kiểu kính rồi phát lại, và chính cái đoán bừa đó để lộ dấu vết."
        ),
        "science": (
            "Định lý Không nhân bản (Wootters và Zurek, 1982) chỉ ra rằng cơ học lượng tử không cho phép máy sao chép biến một trạng thái |ψ> chưa biết thành |ψ>|ψ>. "
            "Vì vậy Eve chỉ có thể chặn đo rồi gửi lại (intercept-resend); khoảng một nửa số lần đoán sai kiểu kính làm tỉ lệ lỗi QBER tăng vọt lên gần 25%."
        ),
    },
    {
        "id": "malus_225",
        "title": "Góc xoay khéo 22,5° có thoát không?",
        "tag": "ĐIỂM MẠNH",
        "tab_idx": 2,
        "hook": "Nếu Eve đặt kính đúng giữa hai kiểu thẳng và chéo (22,5°) thì máy có phát hiện được không?",
        "plain": (
            "Đây là chiêu khá khéo: ở góc 22,5°, lỗi đọc bit vẫn còn thấp nên ai chỉ đếm lỗi sẽ dễ bỏ sót. "
            "Nhưng vì tia sáng phải chui qua thêm một tấm kính của Eve nữa nên bị tối đi rõ rệt. HERMEX đo kèm cả độ sáng nên vẫn nhận ra ngay."
        ),
        "science": (
            "Ánh sáng đi qua hai lần lệch góc 22,5° (Alice -> Eve -> Bob) tuân theo định luật Malus hai lần: "
            "I / I₀ = cos²(22,5°) × cos²(22,5°) = cos⁴(22,5°) ≈ 72,9%, và thực nghiệm ngoài đời còn giảm xuống khoảng 60%-70% do hao hụt mặt kính. "
            "Dù QBER còn ở mức 3%-6%, độ sáng chuẩn hóa L đã tụt dưới ngưỡng an toàn (75%-80%) nên HERMEX lập tức bật Đèn Đỏ và hủy khóa."
        ),
    },
    {
        "id": "laser_vs_photon",
        "title": "Laser bàn học khác gì photon đơn?",
        "tag": "THẲNG THẮN",
        "tab_idx": 1,
        "hook": "Tia laser đỏ trên bàn này có phải là từng hạt lượng tử đơn lẻ như trong phòng thí nghiệm lớn không?",
        "plain": (
            "Thật ra là chưa. Một tia laser đỏ phát ra hàng tỉ hạt sáng cùng lúc nên mắt thường nhìn rất rõ và dễ thực hành. "
            "Nhờ vậy mình hiểu đúng quy tắc xoay kính và lọc khóa của BB84, còn ngoài thực tế các hệ thống bảo mật thật sẽ dùng nguồn phát từng hạt sáng riêng lẻ."
        ),
        "science": (
            "Cả hai cùng minh họa được hai kiểu kính +/×, bước lọc khóa Sifting, quy luật Malus và cách phát hiện can thiệp phân cực. "
            "Điểm khác nhau quan trọng là với chùm laser nhiều photon, kẻ nghe lén tinh vi có thể trích một phần rất nhỏ ánh sáng mà không làm giảm rõ độ sáng L. "
            "Nguồn photon đơn trong QKD thực thụ chặn luôn kẽ hở này vì một hạt duy nhất không thể chia đôi."
        ),
    },
    {
        "id": "control_plastic",
        "title": "Thử đặt tấm nhựa trong để đối chứng",
        "tag": "ĐỐI CHỨNG",
        "tab_idx": 2,
        "hook": "Đặt một tấm nhựa trong suốt vào giữa tia sáng, máy có nhầm đó là Eve không?",
        "plain": (
            "Không đâu. Tấm nhựa trong chỉ cản bớt ánh sáng đi chút xíu chứ không làm lệch hướng dao động của tia. "
            "Mình cố ý thử trường hợp này để chắc chắn rằng máy chỉ báo động khi thật sự có ai xoay hướng tia sáng, chứ không báo nhầm mỗi khi đèn hơi mờ."
        ),
        "science": (
            "Trong thực nghiệm đối chứng, kênh sạch cho QBER khoảng 2%-6% và độ sáng L từ 90%-100%, "
            "còn tấm nhựa trong không phân cực cho QBER 3%-6% và độ sáng L khoảng 85%-90%. "
            "Cả hai đều giữ Đèn Xanh, chứng minh ngưỡng độ sáng L tách bạch tốt giữa suy giảm nhẹ tự nhiên và can thiệp phân cực như góc 22,5° (60%-70%)."
        ),
    },
    {
        "id": "bb84_aes",
        "title": "Từ tia sáng đến tin nhắn bí mật",
        "tag": "ỨNG DỤNG",
        "tab_idx": 3,
        "hook": "Có dãy số 0 và 1 từ tia sáng rồi thì làm sao giấu được cả một dòng tin nhắn hay bức ảnh?",
        "plain": (
            "Sau khi lọc xong những lượt trùng kiểu kính, hai máy sửa nốt vài bit lệch nhỏ rồi nén lại thành một chìa khóa chung thật gọn. "
            "Chìa khóa đó dùng để khóa tin nhắn và ảnh ngay trên máy bạn trước khi gửi qua Wi-Fi, nên người đứng giữa chỉ thấy toàn chữ rối."
        ),
        "science": (
            "Quy trình khép kín của HERMEX đi qua bốn bước: "
            "tạo và sàng lọc bit chung qua kênh quang BB84; "
            "sửa vài sai lệch nhỏ do nhiễu bằng đối chiếu chẵn lẻ (Parity); "
            "khuếch đại riêng tư (Toeplitz) rồi băm SHA-256 thành khóa đối xứng 256-bit; "
            "và mã hóa nội dung bằng AES-256-GCM kèm thẻ xác thực chống sửa đổi."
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
        "topic": "Ánh sáng & điện trở",
        "link": "Tia sáng đi thẳng nên hễ có tay che là hụt sáng (Đèn Vàng); còn điện trở nhỏ giúp bóng laser không bị cháy.",
        "action": "obstacle",
    },
    {
        "grade": "Vật lý 10",
        "topic": "Giảm sai số khi đo",
        "link": "Bánh răng luôn có chút độ rơ, nên máy quay một chiều, chờ đứng yên rồi đo nhiều lần lấy giá trị giữa cho chuẩn.",
        "action": "clean",
    },
    {
        "grade": "Vật lý 11",
        "topic": "Phân cực & Malus",
        "link": "Xoay kính lọc sẽ đổi độ sáng tia theo quy luật cos². Đây là cách máy gửi bit 0/1 và bắt được góc 22,5°.",
        "action": "eve_22.5",
    },
    {
        "grade": "Vật lý 12",
        "topic": "Ánh sáng dạng hạt",
        "link": "Giúp bạn hiểu rõ vì sao laser bàn học mô phỏng được quy tắc góc BB84, nhưng ngoài đời cần từng hạt sáng đơn lẻ.",
        "action": "eve_45",
    },
    {
        "grade": "Tin học THPT",
        "topic": "Gửi tin có khóa",
        "link": "Hai máy chỉ trao đổi kiểu kính qua Wi-Fi, xong dùng khóa chung từ tia sáng để khóa tin nhắn và ảnh trước khi gửi.",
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
        "question": "Nếu đặt tấm nhựa trong suốt vào tia sáng thì đèn nào sẽ sáng?",
        "options": ["Đèn Đỏ (có Eve)", "Đèn Vàng (vật cản)", "Đèn Xanh (bình thường)"],
        "answer_idx": 2,
        "explain": "Tấm nhựa trong chỉ làm tia tối đi chút xíu chứ không bẻ hướng phân cực, nên máy vẫn giữ Đèn Xanh.",
        "scenario": "plastic",
    },
    {
        "id": "q_eve225",
        "question": "Eve xoay kính nghe lén đúng 22,5° thì tỉ lệ lỗi đọc bit sẽ ra sao?",
        "options": ["Tăng vọt khoảng 40%", "Vẫn khá thấp (3%-6%)", "Rớt về đúng 0%"],
        "answer_idx": 1,
        "explain": "Vì lỗi vẫn thấp nên góc 22,5° hay bị bỏ sót. Máy phải đo thêm độ sáng (tụt còn ~60%-73%) thì mới phát hiện ra.",
        "scenario": "eve_22.5",
    },
    {
        "id": "q_superpos",
        "question": "Alice gửi tia nghiêng 45°, Bob dùng kính thẳng 0° thì độ sáng còn bao nhiêu?",
        "options": ["100% (rất sáng)", "50% (nửa sáng nửa tối)", "0% (tối hẳn)"],
        "answer_idx": 1,
        "explain": "Tia 45° nằm đúng lưng chừng nên chỉ lọt qua một nửa. Vì khó đoán chắc 0 hay 1 nên hai bên sẽ bỏ lượt này đi.",
        "scenario": "clean",
    },
    {
        "id": "q_obstacle",
        "question": "Vô tình đưa tay che ngang tia laser thì máy sẽ báo đèn gì?",
        "options": ["Đèn Vàng (có vật cản)", "Đèn Đỏ (có người nghe lén)", "Vẫn tạo khóa bình thường"],
        "answer_idx": 0,
        "explain": "Khi bị che kín, ánh sáng tụt gần như về không nên máy hiểu là tay hay giấy chắn ngang, chứ không báo nhầm thành Eve.",
        "scenario": "obstacle",
    },
]

# Chi gan cau hoi goi to mo cho DUNG 3 khoanh khac dat gia (khong lam dung tren moi luot!)
CHANNEL_CURIOSITY_PROMPTS: Dict[str, str] = {
    "RED_EVE_22_5": "Đố bạn: Sao lỗi đọc bit vẫn thấp mà đèn lại Đỏ? Mở Khám phá -> mục 3 xem thử nhé.",
    "GREEN_PLASTIC": "Đố bạn: Tấm nhựa làm tia hơi tối mà sao vẫn Đèn Xanh? Vì nó không bẻ hướng tia sáng.",
    "YELLOW_OBSTACLE": "Gợi ý: Đèn Vàng chỉ là vật che tia thôi, khác với lúc có kính nghe lén làm lệch ánh sáng.",
}

# Giai thich ngan cho Game & Ket qua kenh (giu nguyen du khoa, ke ca 'eve_10')
GAME_QUANTUM_SECRETS: Dict[str, str] = {
    "clean": "Hai bên đặt kính cùng kiểu nên tia sáng đi qua rõ ràng, dùng để tạo khóa rất đẹp.",
    "split": "Khi kính Alice và Bob lệch kiểu (thẳng gặp chéo), độ sáng chỉ còn một nửa nên hai bên bỏ lượt này đi.",
    "obstacle": "Có vật chắn ngang làm tia tắt gần hết, nên máy báo Đèn Vàng chứ không nhầm sang nghe lén.",
    "eve_22.5": "Góc 22,5° tuy ít gây sai bit nhưng làm tia đi qua 2 lớp kính bị tối hẳn (còn ~73%), nên vẫn lộ dấu vết.",
    "eve_45": "Kính lệch 45° bẻ hướng tia sáng ban đầu làm lỗi tăng vọt, máy lập tức báo động và hủy khóa.",
    "eve_10": "Dù xoay khéo chỉ 10° để lỗi rất thấp (~3%), tia sáng vẫn bị tối bớt nên nhìn vào độ sáng là phát hiện ra.",
}

# Cau chuyen nhap mon 5 chuong (Single Source of Truth cho StoryIntroDialog va Mini-Lab)
STORY_CHAPTERS: List[Dict[str, str]] = [
    {
        "id": "quantum_world",
        "pill": "1. Lượng tử",
        "title": "1. Thế giới lượng tử khác gì quanh ta?",
        "body": (
            "Ở đời thường, bạn nhìn một quả bóng hay chép một tin nhắn Wi-Fi thì nó vẫn nằm yên như cũ. "
            "Nhưng ở cỡ siêu nhỏ của từng hạt ánh sáng (photon), hễ ai chạm vào để đo lén là chính hạt sáng đó bị biến đổi ngay, "
            "không thể nhìn trộm mà giữ nguyên vẹn được."
        ),
        "takeaway": "Điểm mấu chốt: Trong thế giới lượng tử, hễ nhìn trộm là để lại dấu vết.",
    },
    {
        "id": "why_qkd_story",
        "pill": "2. QKD",
        "title": "2. Tại sao ta cần khóa lượng tử (QKD)?",
        "body": (
            "Mật khẩu mạng hiện nay giống những ổ khóa dựa vào bài toán rất khó, nhưng máy tính lượng tử tương lai có thể giải ra. "
            "Khóa lượng tử QKD đổi hẳn luật chơi: hai người tạo mật khẩu chung bằng ánh sáng, "
            "nên chỉ cần có ai rình xem trên đường truyền là biết ngay trước khi gửi tin quan trọng."
        ),
        "takeaway": "Điểm mấu chốt: Bảo vệ chìa khóa bằng quy luật tự nhiên, không chỉ bằng bài toán khó.",
    },
    {
        "id": "bb84_story",
        "pill": "3. BB84",
        "title": "3. Giao thức BB84 hoạt động thế nào?",
        "body": (
            "Alice (người gửi) và Bob (người nhận) thống nhất 2 kiểu kính lọc: Thẳng (+) và Chéo (×). "
            "Alice bắn tia sáng để gửi từng số 0 hoặc 1, rồi hai người chỉ hỏi nhau qua Wi-Fi 'lượt này dùng kiểu kính nào?', "
            "tuyệt đối không đọc giá trị bit. Lượt nào trùng kiểu thì giữ lại làm chìa khóa chung."
        ),
        "takeaway": "Điểm mấu chốt: Chỉ công khai tên kiểu kính, không bao giờ gửi bit bí mật qua Wi-Fi.",
    },
    {
        "id": "hermex_story",
        "pill": "4. HERMEX",
        "title": "4. Mô hình HERMEX trên bàn học",
        "body": (
            "Tụi mình dựng lại BB84 ngay trên bàn học bằng 2 hộp ESP32, mô-tơ xoay phim phân cực, tia laser đỏ 650 nm và cảm biến sáng. "
            "Dù dùng tia laser thường (nhiều hạt sáng đi cùng lúc) chứ chưa phải từng hạt đơn lẻ, "
            "mô hình vẫn giúp bạn tự tay thấy quy luật ánh sáng và bắt gọn Eve kể cả khi xoay kính khéo ở góc 22,5°."
        ),
        "takeaway": "Điểm mấu chốt: Đơn giản, dễ tự tay thử nghiệm, nhưng vẫn giữ trung thực khoa học.",
    },
    {
        "id": "app_journey",
        "pill": "5. Bắt đầu",
        "title": "5. Hành trình của bạn trong app",
        "body": (
            "Bạn sẽ đi qua 3 chặng ngắn gọn: tự bắn tia tạo khóa và thử che tay hay đặt kính Eve; "
            "sang tab Chơi game để gác tia sáng và tự đóng vai Eve; "
            "cuối cùng dùng chính chìa khóa ánh sáng vừa tạo để khóa tin nhắn và gửi ảnh bí mật."
        ),
        "takeaway": "Sẵn sàng rồi! Bạn có thể đọc lại câu chuyện này bất cứ lúc nào ở Cài đặt -> Câu chuyện lượng tử.",
    },
]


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
