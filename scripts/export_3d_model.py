"""Trich xuat du lieu 3D & thong so ky thuat tu code_python_freecad.py bang FreeCADCmd.

Chay:
    "C:\\Program Files\\FreeCAD 1.1\\bin\\FreeCADCmd.exe" scripts/export_3d_model.py

Xuat dong thoi 2 tep tu cung 1 nguon:
  1. web/js/mo-hinh-data.js                  (mesh chat luong cao cho WebGL + metadata)
  2. src/hermex/assets/hermex_model_3d.json  (mesh gon nhe cho trinh xem 3D trong App Python)
"""
import base64
import json
import os
import shutil
import struct
import sys
import tempfile
import types

import FreeCAD as App
import MeshPart

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FREECAD_SCRIPT = os.path.join(ROOT_DIR, "code_python_freecad.py")
WEB_OUT_JS = os.path.join(ROOT_DIR, "web", "js", "mo-hinh-data.js")
APP_OUT_JSON = os.path.join(ROOT_DIR, "src", "hermex", "assets", "hermex_model_3d.json")


# Nhom & thong so ky thuat dong bo voi code_python_freecad.py va Phu luc IIIa.docx
GROUPS = [
    {
        "id": "khung",
        "name": "Khung nhôm & Chân chống lật",
        "parts": ["ref_nhom_2040_500mm", "chan_sau_1", "chan_sau_2"],
    },
    {
        "id": "laser",
        "name": "Cụm Laser Kinematic",
        "parts": [
            "de_laser_de", "ngam_kep_laser", "ref_laser_syd1230",
            "ref_oc_kinematic_m4x16", "ref_oring_10x2", "ref_tia_laser",
        ],
    },
    {
        "id": "alice",
        "name": "Trạm xoay Alice (Phát)",
        "parts": [
            "tram_alice", "ref_servo_alice", "br_servo_alice",
            "vong_alice", "phe_alice", "vong_chan_alice",
        ],
    },
    {
        "id": "giua",
        "name": "Trạm giữa (Khe Eve / Vật cản)",
        "parts": ["tram_giua"],
    },
    {
        "id": "bob",
        "name": "Trạm xoay Bob (Thu)",
        "parts": [
            "tram_bob", "ref_servo_bob", "br_servo_bob",
            "vong_bob", "phe_bob", "vong_chan_bob",
        ],
    },
    {
        "id": "ldr",
        "name": "Buồng tối & Phễu LDR",
        "parts": ["de_cam_bien", "pheu_cam_bien", "khay_ldr", "ref_ldr_28x12_thuc_te"],
    },
    {
        "id": "mach",
        "name": "Khay & Hộp mạch DT-7009C",
        "parts": [
            "khay_hop_alice", "ref_hop_alice_dt7009c", "ref_oc_hop_alice",
            "khay_hop_bob", "ref_hop_bob_dt7009c", "ref_oc_hop_bob",
        ],
    },
]

# Vector tach lap rap [dx, dy, dz] (mm) khi keo thanh tach 100%
EXPLODE_VECTORS = {
    "ref_nhom_2040_500mm":    [0, 0, -18],
    "chan_sau_1":             [0, 52, -14],
    "chan_sau_2":             [0, 52, -14],
    "de_laser_de":            [-48, 0, 22],
    "ngam_kep_laser":         [-18, 0, 58],
    "ref_laser_syd1230":      [-5, 0, 92],
    "ref_oc_kinematic_m4x16": [-78, 0, 42],
    "ref_oring_10x2":         [-28, 0, 82],
    "ref_tia_laser":          [0, 0, 0],
    "tram_alice":             [-10, 0, 32],
    "ref_servo_alice":        [-10, -76, 18],
    "br_servo_alice":         [28, -42, 18],
    "vong_alice":             [28, 0, 92],
    "vong_chan_alice":        [-40, 0, 92],
    "phe_alice":              [-64, 0, 92],
    "tram_giua":              [0, 0, 52],
    "tram_bob":               [10, 0, 32],
    "ref_servo_bob":          [10, -76, 18],
    "br_servo_bob":           [-28, -42, 18],
    "vong_bob":               [-28, 0, 92],
    "vong_chan_bob":          [40, 0, 92],
    "phe_bob":                [64, 0, 92],
    "de_cam_bien":            [44, 0, 26],
    "pheu_cam_bien":          [8, 0, 84],
    "khay_ldr":               [88, 0, 36],
    "ref_ldr_28x12_thuc_te":  [68, 0, 68],
    "khay_hop_alice":         [-14, -64, -18],
    "ref_hop_alice_dt7009c":  [-14, -110, 8],
    "ref_oc_hop_alice":       [-14, -46, -24],
    "khay_hop_bob":           [14, -64, -18],
    "ref_hop_bob_dt7009c":    [14, -110, 8],
    "ref_oc_hop_bob":         [14, -46, -24],
}

PART_SPECS = {
    "ref_nhom_2040_500mm": {
        "label": "Thanh nhôm định hình 2040",
        "material": "Hợp kim nhôm định hình 20×40 mm",
        "qty": 1,
        "dims": "500 × 40 × 20 mm (X = -80..+420 mm)",
        "tolerance": "Rãnh T-slot 6,2 mm · dư 32 mm mỗi đầu",
        "role": "Khung xương chuẩn quang học giữ thẳng hàng tuyệt đối toàn bộ 5 cụm thiết bị trên bàn học.",
        "kind": "ref",
        "color": [0.76, 0.79, 0.85],
        "alpha": 1.0,
    },
    "chan_sau_1": {
        "label": "Chân chống lật sau #1 (phía Alice)",
        "material": "Nhựa in 3D PETG Đỏ (0% Support)",
        "qty": 2,
        "dims": "44 × 35,8 × 13,8 mm · sàn dày 3,0 mm",
        "tolerance": "Gờ định vị rãnh hông · 1 ốc M4×16 + T-nut",
        "role": "Mở rộng chân đế về phía +Y đối xứng với khay mạch giúp sa bàn đứng vững, giảm rung bàn làm sai lệch góc tia.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "chan_sau_2": {
        "label": "Chân chống lật sau #2 (phía Bob)",
        "material": "Nhựa in 3D PETG Đỏ (0% Support)",
        "qty": 2,
        "dims": "44 × 35,8 × 13,8 mm · sàn dày 3,0 mm",
        "tolerance": "Gờ định vị rãnh hông · 1 ốc M4×16 + T-nut",
        "role": "Cố định phía sau đầu thu Bob, cân bằng trọng lượng với hộp mạch điện tử phía trước.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "de_laser_de": {
        "label": "Đế Laser Kinematic (3 vít căn tâm)",
        "material": "Nhựa in 3D PETG Đen (0% Support)",
        "qty": 1,
        "dims": "Đế trượt 44 mm · vách cao 104 mm · tâm tia Z = 74 mm",
        "tolerance": "Khe nhôm 0,22 mm · 3 khe đai ốc M4 rộng 7,40 mm",
        "role": "Giữ cố định hệ căn chỉnh 3 điểm kiểu Kinematic (Pivot, Yaw, Pitch) cho phép tinh chỉnh tia laser đi đúng tâm phễu LDR cách 30 cm.",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "ngam_kep_laser": {
        "label": "Ngàm kẹp Laser chữ C",
        "material": "Nhựa in 3D PETG Đỏ (0% Support)",
        "qty": 1,
        "dims": "Lỗ kẹp Ø12,4 mm · rãnh V chống trượt Yaw",
        "tolerance": "Ốc siết M4 + đai ốc lục giác · 2 móc treo O-ring",
        "role": "Ôm chặt vỏ module laser MXD1230 và tựa lên 3 đầu vít căn chỉnh nhờ lực kéo đàn hồi của O-ring, chống trôi tia khi di chuyển.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "ref_laser_syd1230": {
        "label": "Module Laser đỏ MXD1230 (650 nm, 5 mW)",
        "material": "Vỏ nhôm / Diode 650 nm (DC 3-5V, < 40 mA)",
        "qty": 1,
        "dims": "Ø12,0 × 40,0 mm · nguồn 5V DC + R1 10Ω",
        "tolerance": "Nhãn 5 mW: không nhìn thẳng vào tia, tia kết thúc trong phễu đen",
        "role": "Nguồn sáng phát chùm tia đỏ đơn sắc 650 nm nằm ngang thấp (cách mặt bàn 7,4 cm) để tạo ánh sáng phân cực thẳng.",
        "kind": "ref",
        "color": [0.82, 0.84, 0.90],
        "alpha": 0.78,
    },
    "ref_oc_kinematic_m4x16": {
        "label": "Bộ 3 vít căn tia Kinematic M4×16",
        "material": "Thép không gỉ · lục giác chìm M4×16",
        "qty": 3,
        "dims": "M4 × 16 mm + 3 đai ốc M4",
        "tolerance": "3 điểm vuông góc (Pivot - Yaw - Pitch)",
        "role": "Xoay vít Yaw (chỉnh ngang) và Pitch (chỉnh cao độ) để đưa chấm laser vào đúng giữa cảm biến LDR.",
        "kind": "ref",
        "color": [0.74, 0.78, 0.85],
        "alpha": 0.92,
    },
    "ref_oring_10x2": {
        "label": "Cặp vòng đệm đàn hồi O-ring",
        "material": "Cao su NBR · ID×CS 10×2 mm (hoặc 9×2 mm)",
        "qty": 2,
        "dims": "Đường kính trong 10 mm · tiết diện 2 mm",
        "tolerance": "Móc song song hai bên ngàm (Z = 72 & 56 mm)",
        "role": "Tạo lực kéo liên tục ép ngàm chữ C áp sát vào đầu 3 vít căn chỉnh, loại bỏ hoàn toàn độ rơ ren.",
        "kind": "ref",
        "color": [0.16, 0.18, 0.24],
        "alpha": 0.92,
    },
    "ref_tia_laser": {
        "label": "Đường truyền tia Laser đỏ 650 nm",
        "material": "Chùm sáng phân cực thẳng (650 nm)",
        "qty": 1,
        "dims": "Chiều dài quang trình ~306 mm · cao độ Z = 74,0 mm",
        "tolerance": "Cường độ tuân theo Định luật Malus I = I₀·cos²(Δθ)",
        "role": "Kênh truyền lượng tử mô phỏng mang trạng thái phân cực (0°/90° nhóm + hoặc 45°/135° nhóm ×) từ Alice qua khe giữa tới Bob.",
        "kind": "laser",
        "color": [1.0, 0.22, 0.25],
        "alpha": 0.90,
    },
    "tram_alice": {
        "label": "Khung trạm xoay Alice",
        "material": "Nhựa in 3D PETG Đen (0% Support)",
        "qty": 2,
        "dims": "Vị trí X = 102 mm · lỗ ổ trục Ø28,44 mm · bệ đỡ servo",
        "tolerance": "Khe ổ trục 0,22 mm · khoảng cách tâm trục 40,25 mm",
        "role": "Đỡ vòng xoay phim phân cực và động cơ servo MG996R tại đầu phát Alice; có rãnh dây rút 45° chống xệ servo và cửa luồn dây gọn.",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "tram_bob": {
        "label": "Khung trạm xoay Bob",
        "material": "Nhựa in 3D PETG Đen (0% Support)",
        "qty": 2,
        "dims": "Vị trí X = 236 mm · đối xứng gương với trạm Alice",
        "tolerance": "Khe ổ trục 0,22 mm · khoảng cách tâm trục 40,25 mm",
        "role": "Đỡ hệ truyền động xoay kính phân cực đầu thu Bob (0° cho cơ sở +, 45° cho cơ sở ×) trước khi tia vào phễu LDR.",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "ref_servo_alice": {
        "label": "Động cơ Servo MG996R (Alice)",
        "material": "Servo bánh răng kim loại · nguồn 5V riêng",
        "qty": 1,
        "dims": "40,7 × 20 × 37,5 mm · tâm trục Z = 33,75 mm",
        "tolerance": "Điều khiển PWM qua GPIO4 ESP32-C3 (bước 2°, 12 ms)",
        "role": "Xoay kính phân cực Alice tới 1 trong 4 góc BB84 (0°, 90°, 45°, 135°) theo một chiều tiếp cận cố định để khử độ rơ răng.",
        "kind": "ref",
        "color": [0.22, 0.27, 0.40],
        "alpha": 0.72,
    },
    "ref_servo_bob": {
        "label": "Động cơ Servo MG996R (Bob)",
        "material": "Servo bánh răng kim loại · nguồn 5V riêng",
        "qty": 1,
        "dims": "40,7 × 20 × 37,5 mm · tâm trục Z = 33,75 mm",
        "tolerance": "Điều khiển PWM qua GPIO4 ESP32-C3 (bước 2°, 12 ms)",
        "role": "Xoay kính phân cực đầu thu Bob sang góc 0° (cơ sở +) hoặc 45° (cơ sở ×) độc lập và ngẫu nhiên ở từng lượt đo.",
        "kind": "ref",
        "color": [0.22, 0.27, 0.40],
        "alpha": 0.72,
    },
    "br_servo_alice": {
        "label": "Bánh răng chủ động Servo Alice",
        "material": "Nhựa in 3D PETG Đỏ · thân khai m = 2,0, Z = 20",
        "qty": 2,
        "dims": "Dày 10,0 mm · hốc đĩa 25T Ø18,75 mm · 4 rãnh vít M2",
        "tolerance": "Độ rơ ăn khớp 0,18 mm · phủ dư bánh vòng 1,25 mm/bên",
        "role": "Truyền chuyển động tỉ số 1:1 từ đĩa nhôm 25T của servo MG996R lên bánh răng vòng rỗng mà không che tia laser.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "br_servo_bob": {
        "label": "Bánh răng chủ động Servo Bob",
        "material": "Nhựa in 3D PETG Đỏ · thân khai m = 2,0, Z = 20",
        "qty": 2,
        "dims": "Dày 10,0 mm · hốc đĩa 25T Ø18,75 mm · 4 rãnh vít M2",
        "tolerance": "Độ rơ ăn khớp 0,18 mm · tỉ số truyền chính xác 1:1",
        "role": "Truyền góc quay 1:1 từ servo Bob lên vòng phim phân cực đầu thu, đảm bảo sai số góc nhỏ nhất.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "vong_alice": {
        "label": "Bánh răng vòng xoay phim Alice",
        "material": "Nhựa in 3D PETG Đen · thân khai m = 2,0, Z = 20",
        "qty": 2,
        "dims": "Lỗ thông tia Ø20,0 mm · cổ trục Ø28,0 mm · vành răng dày 7,5 mm",
        "tolerance": "Hốc đặt phim phân cực Ø22,4 mm · quay êm không rơ",
        "role": "Vòng rỗng mang tấm phim phân cực LCD cho phép tia laser đi thẳng qua tâm trong khi vẫn xoay 0°-180° tự động.",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "vong_bob": {
        "label": "Bánh răng vòng xoay phim Bob",
        "material": "Nhựa in 3D PETG Đen · thân khai m = 2,0, Z = 20",
        "qty": 2,
        "dims": "Lỗ thông tia Ø20,0 mm · cổ trục Ø28,0 mm · vành răng dày 7,5 mm",
        "tolerance": "Hốc đặt phim phân cực Ø22,4 mm · đồng tâm Z = 74 mm",
        "role": "Mang tấm kính phân tích (analyzer) phía Bob, lọc cường độ ánh sáng theo đúng định luật Malus I = I₀·cos²(θA − θB).",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "phe_alice": {
        "label": "Phe kẹp phim đàn hồi Alice",
        "material": "Nhựa in 3D PETG Đỏ",
        "qty": 2,
        "dims": "Đường kính ngoài Ø22,6 mm · lỗ trong Ø19,3 mm · khe hở đàn hồi",
        "tolerance": "Ép sát phim phân cực vào hốc vòng xoay, tháo thay nhanh",
        "role": "Cố định chắc chắn tấm phim phân cực phẳng vuông góc với tia sáng mà không cần dán keo, dễ hiệu chỉnh góc gốc 0°.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "phe_bob": {
        "label": "Phe kẹp phim đàn hồi Bob",
        "material": "Nhựa in 3D PETG Đỏ",
        "qty": 2,
        "dims": "Đường kính ngoài Ø22,6 mm · lỗ trong Ø19,3 mm",
        "tolerance": "Ép phẳng phim phân cực đầu thu Bob",
        "role": "Giữ phẳng tấm phim phân cực đầu thu Bob và chống trượt xoay khi servo đổi góc liên tục.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "vong_chan_alice": {
        "label": "Vòng chặn giữ trục Alice",
        "material": "Nhựa in 3D PETG Đỏ",
        "qty": 2,
        "dims": "Lỗ Ø28,24 mm · thành dày 3,48 mm · tai kẹp ốc M4×16",
        "tolerance": "Quét động 360° không va chạm thân servo hay khung",
        "role": "Khóa dọc trục X cho bánh răng vòng Alice, ngăn vòng bị trượt khỏi ổ trục khi servo đổi chiều quay.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "vong_chan_bob": {
        "label": "Vòng chặn giữ trục Bob",
        "material": "Nhựa in 3D PETG Đỏ",
        "qty": 2,
        "dims": "Lỗ Ø28,24 mm · thành dày 3,48 mm · tai kẹp ốc M4×16",
        "tolerance": "Quét động 360° an toàn 0% va chạm",
        "role": "Khóa dọc trục X cho bánh răng vòng Bob, đảm bảo độ ổn định cơ khí suốt hàng trăm lượt đo BB84.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "tram_giua": {
        "label": "Trạm giữa (Khe Eve / Vật cản / Đối chứng)",
        "material": "Nhựa in 3D PETG Đỏ (0% Support)",
        "qty": 1,
        "dims": "Vị trí X = 160 mm · khe thả thẻ rộng 4,2 mm · cửa sổ 38×36 mm",
        "tolerance": "Vát dẫn hướng 45° · trượt tự do trên nhôm 2040",
        "role": "Khe thực nghiệm ở trung điểm quang trình: cho học sinh thả nhanh tấm phân cực Eve (0°, 22,5°, 45°, 67,5°, 90°), tấm nhựa trong hoặc thẻ chắn sáng.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "de_cam_bien": {
        "label": "Buồng tối cảm biến LDR",
        "material": "Nhựa in 3D PETG Đen mờ (0% Support)",
        "qty": 1,
        "dims": "Vị trí X = 315 mm · lỗ quang Ø12,0 mm · bậc mê cung kín sáng",
        "tolerance": "Hầm đi dây cửa -Y · 2 lỗ ren M4 bắt khay LDR",
        "role": "Cách ly tối đa mặt cảm biến quang trở LDR khỏi ánh sáng đèn trần phòng học, giữ QBER nền chỉ 3-6% ngay cả khi bật đèn.",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "pheu_cam_bien": {
        "label": "Phễu chắn sáng phòng",
        "material": "Nhựa in 3D PETG Đen mờ",
        "qty": 1,
        "dims": "Dài 33,0 mm · miệng Ø28 → Ø24 mm · vành dày 3,5 mm",
        "tolerance": "Ray trượt khớp buồng tối + vít khóa M4",
        "role": "Hấp thụ ánh sáng xiên từ đèn phòng và đóng vai trò điểm kết thúc an toàn cho chùm tia laser đỏ.",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "khay_ldr": {
        "label": "Khay giữ mạch LDR 28×12 mm",
        "material": "Nhựa in 3D PETG Đỏ (0% Support)",
        "qty": 1,
        "dims": "Lòng ray 30,0 × 12,8 mm · hốc chân hàn 2,4 mm · lưng kín sáng 2,8 mm",
        "tolerance": "Rãnh dây rút chéo 45° · 2 ốc M4×16 khóa sau buồng tối",
        "role": "Định vị chính xác mặt cảm biến LDR đồng tâm với tia laser Z = 74 mm và cho phép tháo lắp kiểm tra nhanh không chạm lệch tia.",
        "kind": "print_red",
        "color": [0.89, 0.20, 0.27],
        "alpha": 1.0,
    },
    "ref_ldr_28x12_thuc_te": {
        "label": "Module cảm biến quang trở LDR 4 chân",
        "material": "PCB 28×12 mm · LDR cầu chia áp · ADC 12-bit",
        "qty": 1,
        "dims": "28 × 12 × 1,6 mm · mặt LDR bẻ 90° hướng tâm tia",
        "tolerance": "Đọc trung vị 16 mẫu cắt biên qua GPIO1 ESP32-C3",
        "role": "Chuyển đổi cường độ ánh sáng lọt qua kính Bob thành tín hiệu số ADC (0-4095) để giải mã bit 0/1 và tính mức sáng chuẩn hóa L.",
        "kind": "ref",
        "color": [0.16, 0.52, 0.96],
        "alpha": 0.85,
    },
    "khay_hop_alice": {
        "label": "Khay vỏ hộp mạch Alice",
        "material": "Nhựa in 3D PETG Đen (0% Support)",
        "qty": 2,
        "dims": "88 mm · lòng 82 × 47,5 mm · sàn dày 3,0 mm · đặt tại X = -48..+40 mm",
        "tolerance": "2 ốc M4×16 + khe neo dây servo · đối xứng trên nhôm 500 mm",
        "role": "Gắn gọn hộp mạch điều khiển ESP32-C3 + nguồn 5V của trạm Alice ngay cạnh thanh nhôm, có khe luồn dây gọn đẹp.",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "khay_hop_bob": {
        "label": "Khay vỏ hộp mạch Bob",
        "material": "Nhựa in 3D PETG Đen (0% Support)",
        "qty": 2,
        "dims": "88 mm · lòng 82 × 47,5 mm · sàn dày 3,0 mm · đặt tại X = +300..+388 mm",
        "tolerance": "2 ốc M4×16 · cách mép thanh nhôm đúng 32 mm đối xứng Alice",
        "role": "Đỡ hộp mạch điện tử trạm thu Bob (ESP32-C3 + ngõ đọc LDR + nguồn servo 5V), giúp dây tín hiệu LDR ngắn và ít nhiễu.",
        "kind": "print_black",
        "color": [0.28, 0.32, 0.42],
        "alpha": 1.0,
    },
    "ref_hop_alice_dt7009c": {
        "label": "Hộp mạch điện tử Alice (DT-7009C)",
        "material": "Vỏ hộp nhựa ABS DTech DT-7009C",
        "qty": 1,
        "dims": "79 × 44 × 21 mm · cổng USB-C nối máy Alice & nguồn 5V riêng",
        "tolerance": "Chứa ESP32-C3 Super Mini + tụ lọc + chung mass GND",
        "role": "Bảo vệ mạch điều khiển trạm phát Alice, cách ly nguồn servo 5V để tránh sụt áp vi điều khiển.",
        "kind": "ref",
        "color": [0.34, 0.38, 0.48],
        "alpha": 0.62,
    },
    "ref_hop_bob_dt7009c": {
        "label": "Hộp mạch điện tử Bob (DT-7009C)",
        "material": "Vỏ hộp nhựa ABS DTech DT-7009C",
        "qty": 1,
        "dims": "79 × 44 × 21 mm · cổng USB-C nối máy Bob & nguồn 5V riêng",
        "tolerance": "Chứa ESP32-C3 Super Mini + dây ADC LDR GPIO1",
        "role": "Bảo vệ mạch điều khiển và thu thập ADC trạm Bob, kết nối với máy tính thứ 2 qua cáp USB Serial.",
        "kind": "ref",
        "color": [0.34, 0.38, 0.48],
        "alpha": 0.62,
    },
    "ref_oc_hop_alice": {
        "label": "Ốc cố định khay hộp Alice (M4×16)",
        "material": "Thép không gỉ · M4×16 + T-nut",
        "qty": 2,
        "dims": "M4 × 16 mm (2 con mỗi khay)",
        "tolerance": "Lỗ ngang dạng giọt nước in không cần support",
        "role": "Khóa chắc khay mạch Alice vào rãnh hông -Y của thanh nhôm định hình 2040.",
        "kind": "ref",
        "color": [0.74, 0.78, 0.85],
        "alpha": 0.85,
    },
    "ref_oc_hop_bob": {
        "label": "Ốc cố định khay hộp Bob (M4×16)",
        "material": "Thép không gỉ · M4×16 + T-nut",
        "qty": 2,
        "dims": "M4 × 16 mm (2 con mỗi khay)",
        "tolerance": "Lỗ ngang dạng giọt nước in không cần support",
        "role": "Khóa chắc khay mạch Bob vào rãnh hông -Y của thanh nhôm định hình 2040.",
        "kind": "ref",
        "color": [0.74, 0.78, 0.85],
        "alpha": 0.85,
    },
}


class _DummyViewObject:
    def __init__(self):
        self.ShapeColor = (0.2, 0.2, 0.25)
        self.Transparency = 0


def _ensure_gui_stub():
    if "FreeCADGui" not in sys.modules:
        gui = types.ModuleType("FreeCADGui")
        gui.activeDocument = lambda: None
        gui.SendMsgToActiveView = lambda *a, **k: None
        sys.modules["FreeCADGui"] = gui


def _run_freecad_script():
    """Chay code_python_freecad.py trong thu muc tam de thu duoc document FreeCAD goc."""
    _ensure_gui_stub()
    tmp_dir = tempfile.mkdtemp(prefix="hermex_fc_export_")
    try:
        with open(FREECAD_SCRIPT, "r", encoding="utf-8") as f:
            src = f.read()

        # Cho phep ViewObject hoat dong o che do headless FreeCADCmd va bo buoc xuat STL nang
        orig_new_doc = App.newDocument
        captured_docs = []

        class _DocProxy:
            def __init__(self, doc):
                self._doc = doc
                self._views = {}

            def addObject(self, type_name, name):
                obj = self._doc.addObject(type_name, name)
                vo = _DummyViewObject()
                self._views[name] = vo
                return _ObjProxy(obj, vo)

            def __getattr__(self, item):
                return getattr(self._doc, item)

        class _ObjProxy:
            def __init__(self, obj, vo):
                object.__setattr__(self, "_obj", obj)
                object.__setattr__(self, "_vo", vo)

            @property
            def ViewObject(self):
                return object.__getattribute__(self, "_vo")

            def __getattr__(self, item):
                return getattr(object.__getattribute__(self, "_obj"), item)

            def __setattr__(self, key, value):
                setattr(object.__getattribute__(self, "_obj"), key, value)

        def patched_new_doc(name="Hermex"):
            d = orig_new_doc(name)
            p = _DocProxy(d)
            captured_docs.append(p)
            return p

        # Khong can chay xuat STL / saveAs FCStd ra o dia (tiet kiem thoi gian, giu sach repo)
        patched_src = src.replace(
            'thu_muc_macro = os.path.dirname(os.path.abspath(__file__))',
            f'thu_muc_macro = {tmp_dir!r}',
        ).replace(
            'luoi = MeshPart.meshFromShape(Shape=s, LinearDeflection=0.05, AngularDeflection=0.08)',
            'return  # skipped STL export during web/app extraction',
        ).replace(
            'doc.saveAs(file_fc)',
            'pass  # skipped FCStd save during extraction',
        )

        App.newDocument = patched_new_doc
        try:
            ns = {"__file__": os.path.join(tmp_dir, "code_python_freecad.py")}
            exec(compile(patched_src, FREECAD_SCRIPT, "exec"), ns)
        finally:
            App.newDocument = orig_new_doc

        if not captured_docs:
            raise RuntimeError("Khong tao duoc FreeCAD document tu code_python_freecad.py")
        return captured_docs[-1]
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _mesh_to_quantized_b64(shape, lin_deflection, ang_deflection, scale=50.0):
    mesh = MeshPart.meshFromShape(
        Shape=shape,
        LinearDeflection=lin_deflection,
        AngularDeflection=ang_deflection,
    )
    facets = mesh.Facets
    vals = []
    for facet in facets:
        for pt in facet.Points:
            x = max(-32767, min(32767, int(round(pt[0] * scale))))
            y = max(-32767, min(32767, int(round(pt[1] * scale))))
            z = max(-32767, min(32767, int(round(pt[2] * scale))))
            vals.extend((x, y, z))
    raw = struct.pack(f"<{len(vals)}h", *vals) if vals else b""
    return base64.b64encode(raw).decode("ascii"), len(facets)


def _build_exports(doc_proxy):
    web_parts = []
    app_parts = []
    total_web_tris = 0
    total_app_tris = 0

    group_by_part = {}
    for g in GROUPS:
        for p in g["parts"]:
            group_by_part[p] = g["id"]

    for obj in doc_proxy._doc.Objects:
        name = obj.Name
        if not hasattr(obj, "Shape") or obj.Shape.isNull():
            continue
        shape = obj.Shape.copy()
        vol_cm3 = round(shape.Volume / 1000.0, 2)
        bb = shape.BoundBox
        bbox = [
            round(bb.XMin, 1), round(bb.YMin, 1), round(bb.ZMin, 1),
            round(bb.XMax, 1), round(bb.YMax, 1), round(bb.ZMax, 1),
        ]
        center = [
            round((bb.XMin + bb.XMax) * 0.5, 1),
            round((bb.YMin + bb.YMax) * 0.5, 1),
            round((bb.ZMin + bb.ZMax) * 0.5, 1),
        ]

        vo = doc_proxy._views.get(name)
        fc_color = list(vo.ShapeColor) if vo else [0.4, 0.45, 0.55]
        spec = PART_SPECS.get(name, {})
        color = spec.get("color", [round(c, 3) for c in fc_color])
        alpha = float(spec.get("alpha", 1.0 - (vo.Transparency / 100.0 if vo else 0.0)))
        explode = EXPLODE_VECTORS.get(name, [0, 0, 35])

        # Do phan giai toi uu: banh rang & ong tron giu net, chi tiet phang toi gian tam giac
        is_gear = name.startswith(("vong_", "br_servo_", "phe_", "vong_chan_"))
        web_lin = 0.28 if is_gear else 0.45
        web_ang = 0.35 if is_gear else 0.45
        app_lin = 0.65 if is_gear else 1.15
        app_ang = 0.58 if is_gear else 0.72

        v_web, n_web = _mesh_to_quantized_b64(shape, web_lin, web_ang)
        v_app, n_app = _mesh_to_quantized_b64(shape, app_lin, app_ang)
        total_web_tris += n_web
        total_app_tris += n_app

        meta = {
            "ten": name,
            "label": spec.get("label", name),
            "group": group_by_part.get(name, "khung"),
            "kind": spec.get("kind", "print_black"),
            "material": spec.get("material", "PETG"),
            "qty": spec.get("qty", 1),
            "volume_cm3": vol_cm3,
            "dims": spec.get("dims", f"{bb.XLength:.1f} × {bb.YLength:.1f} × {bb.ZLength:.1f} mm"),
            "tolerance": spec.get("tolerance", ""),
            "role": spec.get("role", ""),
            "mau": color,
            "alpha": round(alpha, 2),
            "explode": explode,
            "bbox": bbox,
            "center": center,
        }

        web_parts.append({**meta, "v": v_web})
        app_parts.append({**meta, "v": v_app})

    os.makedirs(os.path.dirname(WEB_OUT_JS), exist_ok=True)
    with open(WEB_OUT_JS, "w", encoding="utf-8") as f:
        f.write("window.MO_HINH_GROUPS=" + json.dumps(GROUPS, ensure_ascii=False, separators=(",", ":")) + ";\n")
        f.write("window.MO_HINH=" + json.dumps(web_parts, ensure_ascii=False, separators=(",", ":")) + ";\n")

    os.makedirs(os.path.dirname(APP_OUT_JSON), exist_ok=True)
    with open(APP_OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(
            {
                "version": "2026-freecad-500mm",
                "groups": GROUPS,
                "parts": app_parts,
            },
            f,
            ensure_ascii=False,
            separators=(",", ":"),
        )

    web_kb = os.path.getsize(WEB_OUT_JS) / 1024.0
    app_kb = os.path.getsize(APP_OUT_JSON) / 1024.0
    print(f"[OK] Da xuat {len(web_parts)} bo phan tu code_python_freecad.py")
    print(f"     WebGL : {WEB_OUT_JS} ({total_web_tris} tam giac, {web_kb:.1f} KB)")
    print(f"     AppPy : {APP_OUT_JSON} ({total_app_tris} tam giac, {app_kb:.1f} KB)")


def main():
    doc_proxy = _run_freecad_script()
    _build_exports(doc_proxy)


if __name__ == "__main__":
    main()
