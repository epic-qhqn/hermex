"""So do mach dien tu vector PyQt6 (Single Source of Truth) cho HERMEX.

Chuan hoa 100% theo linh kien chot cuoi & datasheet ESP32-C3 Super Mini:
- ESP32-C3 Super Mini (USB-C o TREN, ang-ten do o DUOI):
  + Cot TRAI (tren -> duoi): GPIO5, GPIO6, GPIO7, GPIO8 (LED), GPIO9 (BOOT), GPIO10, GPIO20 (RX), GPIO21 (TX)
  + Cot PHAI (tren -> duoi): 5V, GND, 3V3, GPIO4 (ADC1_4), GPIO3 (ADC1_3), GPIO2 (ADC1_2), GPIO1 (ADC1_1), GPIO0 (ADC1_0)
- Laser Alice: MXD1230 (650 nm, 5 mW, DC 3-5V, < 40 mA) qua tro han dong R1 = 10 Ohm
  va transistor NPN 2N2222 (vo nhua TO-92, E - B - C: Trai = E -> GND, Giua = B -> R3 1k -> GPIO3, Phai = C -> Laser -).
- Tram Bob: Adapter 5V 1A + 2000uF (2x1000uF), Servo MG996R xoay mem 4 deg / 20 ms, LM393 (3V3 + AO -> GPIO1).
"""
from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QPolygonF

# ----------------- NGUON SU THAT DUY NHAT (SINGLE SOURCE OF TRUTH) -----------------

ESP32C3_LEFT_PINS: List[Tuple[str, str]] = [
    ("GPIO5", "ADC2_0 / RTC"),
    ("GPIO6", "SPI2_SCK"),
    ("GPIO7", "SPI2_MOSI"),
    ("GPIO8", "LED_BUILTIN"),
    ("GPIO9", "BOOT"),
    ("GPIO10", "SPI2_CS"),
    ("GPIO20", "U0_RXD"),
    ("GPIO21", "U0_TXD"),
]

ESP32C3_RIGHT_PINS: List[Tuple[str, str]] = [
    ("5V", "Nguon 5V"),
    ("GND", "Mass (G)"),
    ("3V3", "Nguon 3.3V"),
    ("GPIO4", "ADC1_4"),
    ("GPIO3", "ADC1_3"),
    ("GPIO2", "ADC1_2"),
    ("GPIO1", "ADC1_1"),
    ("GPIO0", "ADC1_0"),
]

HARDWARE_SPEC: Dict[str, object] = {
    "r1_value": "10Ω",
    "r1_bands": ("#6D4C41", "#111111", "#111111", "#D4AF37"),  # Nau - Den - Den - Nhu vang
    "r1_band_text": "Nâu - Đen - Đen - Nhũ vàng",
    "r2_value": "220Ω",
    "r2_bands": ("#C62828", "#C62828", "#6D4C41", "#D4AF37"),  # Do - Do - Nau - Nhu vang
    "r3_value": "1kΩ",
    "r3_bands": ("#6D4C41", "#111111", "#C62828", "#D4AF37"),  # Nau - Den - Do - Nhu vang
    "r4_value": "10kΩ",
    "r4_bands": ("#6D4C41", "#111111", "#EF6C00", "#D4AF37"),  # Nau - Den - Cam - Nhu vang
    "laser_model": "MXD1230",
    "laser_spec": "650 nm, 5 mW, DC 3-5V, < 40 mA",
    "transistor_model": "2N2222",
    "transistor_pinout": "E - B - C",
    "alice_psu": "Adapter 5V 2A",
    "alice_servo_ramp": "5° / 18 ms",
    "bob_psu": "Adapter 5V 1A + 2000µF",
    "bob_servo_ramp": "4° / 20 ms",
    "pwm_freq": "2500 Hz (8-bit: 0-255)",
}

DIAGRAM_SPECS: List[Tuple[str, str, str]] = [
    (
        "block",
        "Sơ đồ khối hệ thống",
        "Hai trạm độc lập trong hộp DT-7009C, không có dây điện nối giữa Alice và Bob.",
    ),
    (
        "alice",
        "Đi dây Trạm Alice",
        f"5V 2A · Servo GPIO4 (R2A 220Ω) · Laser {HARDWARE_SPEC['laser_model']} qua {HARDWARE_SPEC['transistor_model']} (E-B-C, GPIO3, R3 1kΩ, R4 10kΩ, R1 {HARDWARE_SPEC['r1_value']}).",
    ),
    (
        "bob",
        "Đi dây Trạm Bob",
        "5V 1A + 2000µF · Servo GPIO4 (R2B 220Ω, 4°/20 ms) · LM393 (3V3 + AO -> GPIO1 + C3B/C4B 104).",
    ),
    (
        "solder",
        "Chân ESP32-C3 & Hàn mạch",
        "Datasheet ESP32-C3 Super Mini 16 chân kèm sơ đồ hàn dây thực tế trên board đục lỗ.",
    ),
]

CANVAS_W = 1680
CANVAS_H = 940

# Bang mau trang sach de nhin nhu ban ve ky thuat
C_BG = QColor("#FFFFFF")
C_PANEL = QColor("#F5F7FA")
C_NAVY = QColor("#111827")
C_INK = QColor("#1F2937")
C_MUTED = QColor("#5B6675")
C_BORDER = QColor("#CBD5E1")
C_RED_5V = QColor("#C62828")
C_GND = QColor("#1B1F26")
C_SERVO_PWM = QColor("#E65100")
C_LS_CTRL = QColor("#2E7D32")
C_Q1_BASE = QColor("#C98A00")
C_LS_POS = QColor("#C2185B")
C_LS_NEG = QColor("#546E7A")
C_3V3 = QColor("#6A1B9A")
C_ADC = QColor("#0277BD")
C_USB = QColor("#1F2FBF")
C_ALICE = QColor("#B00E37")
C_BOB = QColor("#1F2FBF")


def build_bom_html() -> str:
    """Tao bang BOM & Quy tac han truc tiep tu HARDWARE_SPEC (0 dau gach dai)."""
    r1_val = HARDWARE_SPEC["r1_value"]
    r1_band = HARDWARE_SPEC["r1_band_text"]
    laser_model = HARDWARE_SPEC["laser_model"]
    laser_spec = HARDWARE_SPEC["laser_spec"]
    q_model = HARDWARE_SPEC["transistor_model"]
    return f"""
<style>
  body {{ font-family: 'Be Vietnam Pro', 'Segoe UI', sans-serif; font-size: 12.5px; color: #111827; }}
  h3 {{ color: #B00E37; margin: 12px 0 6px; border-bottom: 2px solid #111827; padding-bottom: 3px; }}
  table {{ border-collapse: collapse; width: 100%; margin-bottom: 10px; }}
  th, td {{ border: 1.5px solid #111827; padding: 5px 8px; text-align: left; }}
  th {{ background: #080B33; color: #FFD43B; }}
  .warn {{ background: #FFF9DB; border: 2px solid #111827; border-left: 6px solid #B00E37; padding: 8px 10px; margin: 8px 0; }}
  .tip {{ background: #EEF2FF; border: 2px solid #111827; border-left: 6px solid #1F2FBF; padding: 8px 10px; margin: 8px 0; }}
</style>
<div class="warn">
  <b>3 QUY TẮC BẮT BUỘC AN TOÀN &amp; ĐO CHUẨN:</b><br>
  1. <b>Chân 5V trên cả 2 ESP32-C3 (và 3V3 trên Alice) ĐỂ TRỐNG TUYỆT ĐỐI</b> - nguồn công suất Servo/Laser lấy từ Jack DC qua mass hình sao tại cực (-) tụ 1000µF.<br>
  2. <b>Nhận đúng chân {q_model} (vỏ nhựa TO-92, mặt phẳng có chữ hướng vào mắt, 3 chân xuống):</b> Trái = <b>E</b> (GND chung) · Giữa = <b>B</b> (qua R3 1kΩ tới GPIO3) · Phải = <b>C</b> (dây đen (-) Laser đỏ). Thứ tự: <b>E - B - C</b>.<br>
  3. <b>Trình tự đo sạch nhiễu:</b> Xoay mềm (Alice {HARDWARE_SPEC['alice_servo_ramp']}, Bob {HARDWARE_SPEC['bob_servo_ramp']}) -&gt; chờ đứng yên -&gt; Tắt Laser đọc <code>ADC_dark</code> -&gt; Bật Laser (PWM 2500 Hz) đọc <code>ADC_light</code> -&gt; Lấy hiệu trừ nền.
</div>
<div class="tip">
  <b>Sơ đồ chân ESP32-C3 Super Mini chuẩn datasheet (nhìn mặt linh kiện, cổng USB-C ở TRÊN, ăng-ten đỏ ở DƯỚI):</b><br>
  - Hàng <b>TRÁI</b> (trên -&gt; dưới): <code>GPIO5, GPIO6, GPIO7, GPIO8 (LED), GPIO9 (BOOT), GPIO10, GPIO20 (RX), GPIO21 (TX)</code>.<br>
  - Hàng <b>PHẢI</b> (trên -&gt; dưới): <code>5V, GND, 3V3, GPIO4 (ADC1_4), GPIO3 (ADC1_3), GPIO2 (ADC1_2), GPIO1 (ADC1_1), GPIO0 (ADC1_0)</code>.
</div>
<h3>A. Linh kiện chính &amp; Nguồn (Hộp DTech DT-7009C)</h3>
<table>
  <tr><th>Ký hiệu</th><th>Linh kiện</th><th>SL</th><th>Chân / Lưu ý</th></tr>
  <tr><td><b>MCU-A, MCU-B</b></td><td>ESP32-C3 Super Mini</td><td>2</td><td>Alice: GPIO4 (Servo), GPIO3 (Laser PWM) · Bob: GPIO4 (Servo), GPIO1 (AO LDR)</td></tr>
  <tr><td><b>PSU-A / PSU-B</b></td><td>{HARDWARE_SPEC['alice_psu']} (Alice) · {HARDWARE_SPEC['bob_psu']} (Bob)</td><td>2</td><td>Cực dương lõi giữa (+), cắm vào Jack J1/J2 (5,5x2,1 mm)</td></tr>
  <tr><td><b>SV-A, SV-B</b></td><td>Servo MG996R</td><td>2</td><td>Đỏ = +5V, Nâu = GND (dây riêng về sao), Cam = PWM qua R2A/R2B 220Ω</td></tr>
  <tr><td><b>LASER</b></td><td>Module Laser đỏ {laser_model} ({laser_spec})</td><td>1</td><td>Vỏ nhôm nối (+), quấn băng keo điện; Đỏ qua <b>R1 {r1_val}</b>; Đen qua chân <b>C (phải)</b> của {q_model}</td></tr>
  <tr><td><b>Q1</b></td><td>Transistor NPN {q_model} (TO-92 vỏ nhựa)</td><td>1</td><td>Thứ tự <b>E - B - C</b>: Trái E (GND) · Giữa B (R3 1kΩ -&gt; GPIO3) · Phải C (Laser -)</td></tr>
  <tr><td><b>LDR</b></td><td>Module quang trở 4 chân LM393</td><td>1</td><td>VCC -&gt; 3V3 ESP32 Bob (C4B 104 lọc); AO -&gt; GPIO1 (C3B 104 lọc); DO để trống</td></tr>
</table>
<h3>B. Tụ điện &amp; Điện trở bảo vệ</h3>
<table>
  <tr><th>Ký hiệu</th><th>Giá trị</th><th>Vị trí</th><th>Mã màu / Cách nhận diện</th></tr>
  <tr><td><b>C1A, C1B_1, C1B_2</b></td><td>1000µF 16V (Bob ghép = 2000µF)</td><td>Alice (1) · Bob (2)</td><td>Chân có vạch trắng (-) nối về Mass hình sao GND</td></tr>
  <tr><td><b>C2A, C2B, C3B, C4B</b></td><td>Tụ gốm 104 (100nF)</td><td>Alice (1) · Bob (3)</td><td>Không phân cực; lọc nhiễu motor &amp; đường 3V3/AO của LM393</td></tr>
  <tr><td><b>R1</b></td><td><b>{r1_val} (1/4W)</b></td><td>Alice (hạn dòng Laser {laser_model})</td><td><b>{r1_band}</b> (giữ sụt áp thấp cho dải DC 3-5V)</td></tr>
  <tr><td><b>R2A, R2B</b></td><td>220Ω (1/4W)</td><td>Alice &amp; Bob (PWM Servo)</td><td>Đỏ - Đỏ - Nâu - Nhũ vàng</td></tr>
  <tr><td><b>R3 / R4</b></td><td>1kΩ / 10kΩ (1/4W)</td><td>Alice (Base / Pull-down {q_model})</td><td>R3: Nâu-Đen-Đỏ-Vàng | R4: Nâu-Đen-Cam-Vàng</td></tr>
</table>
<h3>C. Test nhanh riêng mạch Laser Alice trước khi gắn Servo</h3>
<p>Cứ để hở chân <code>GPIO4</code> (chưa cần cắm Servo). Chỉ cần nối: nguồn 5V 2A -&gt; J1 -&gt; C1A/C2A -&gt; <b>R1 {r1_val}</b> -&gt; dây Đỏ (+) Laser; dây Đen (-) Laser -&gt; chân <b>C (phải)</b> của {q_model}; chân <b>E (trái)</b> -&gt; GND; GPIO3 -&gt; R3 1kΩ -&gt; chân <b>B (giữa)</b> (+ R4 10kΩ từ GPIO3 xuống GND); và nối chung GND ESP32 về cực (-) tụ C1A. Cắm 5V 2A trước (chưa cắm USB): Laser PHẢI TẮT hoàn toàn. Sau đó cắm USB và chạy: <code>py -3.14 scripts/test_board_bench.py --role alice</code>.</p>
"""


# ----------------- CONG CU VE VECTOR SAC NET -----------------

FONT_BOOST = 1.28  # phong to chu toan bo so do de de doc khi 'Vua khung'


def _font(size: float, bold: bool = False, mono: bool = False) -> QFont:
    fam = "JetBrains Mono" if mono else "Be Vietnam Pro"
    f = QFont(fam)
    f.setPixelSize(int(round(size * FONT_BOOST)))
    f.setBold(bold)
    return f


def _draw_text(
    p: QPainter,
    rect: QRectF,
    text: str,
    size: float = 12,
    color: QColor = C_INK,
    bold: bool = False,
    mono: bool = False,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    wrap: bool = False,
) -> None:
    p.setFont(_font(size, bold, mono))
    p.setPen(color)
    flags = int(align)
    if wrap:
        flags |= int(Qt.TextFlag.TextWordWrap)
    p.drawText(rect, flags, text)


def _draw_sheet_header(p: QPainter, title: str, subtitle: str, accent: QColor) -> None:
    p.fillRect(QRectF(0, 0, CANVAS_W, 78), QColor("#FFFFFF"))
    p.fillRect(QRectF(28, 70, CANVAS_W - 56, 3), accent)
    _draw_text(
        p, QRectF(28, 14, CANVAS_W - 56, 30), title, 25, C_NAVY,
        bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )
    _draw_text(
        p, QRectF(28, 46, CANVAS_W - 56, 20), subtitle, 13, C_MUTED,
        align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )


def _draw_box(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    h: float,
    fill: QColor,
    border: QColor,
    title: str = "",
    subtitle: str = "",
    title_color: QColor = C_NAVY,
    border_w: float = 2.0,
    title_size: float = 16,
    sub_size: float = 13,
) -> None:
    """Ve hop vuong, khoi chu (tieu de + phu de) duoc canh giua theo so dong that su."""
    p.setPen(QPen(border, border_w))
    p.setBrush(fill)
    p.drawRect(QRectF(x, y, w, h))
    t_h = (title.count("\n") + 1) * title_size * FONT_BOOST * 1.3 if title else 0.0
    s_h = (subtitle.count("\n") + 1) * sub_size * FONT_BOOST * 1.34 if subtitle else 0.0
    gap = 4.0 if (t_h and s_h) else 0.0
    top = y + (h - (t_h + s_h + gap)) / 2
    if t_h:
        _draw_text(p, QRectF(x + 4, top, w - 8, t_h), title, title_size, title_color, bold=True)
    if s_h:
        _draw_text(p, QRectF(x + 4, top + t_h + gap, w - 8, s_h), subtitle, sub_size, C_MUTED)


def _draw_chip(p: QPainter, cx: float, cy: float, text: str, color: QColor, w: float = 0.0, h: float = 24.0, size: float = 12.5) -> None:
    """Nhan nho nam tren day (nen trang, vien mau day) de ghi gia tri tro / ten tin hieu."""
    if w <= 0:
        w = max(48.0, len(text) * size * 0.62 + 16.0)
    r = QRectF(cx - w / 2, cy - h / 2, w, h)
    p.setPen(QPen(color, 1.8))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRect(r)
    _draw_text(p, r, text, size, color, bold=True)


def _draw_port(p: QPainter, x: float, y: float, color: QColor, r: float = 5.0) -> None:
    p.setPen(QPen(QColor("#FFFFFF"), 1.6))
    p.setBrush(color)
    p.drawEllipse(QPointF(x, y), r, r)


def _draw_ground(p: QPainter, x: float, y: float, label: str = "Mass sao", label_side: str = "right") -> None:
    """Ky hieu mass (3 vach nho) tai (x, y); (x, y) la diem dau day di xuong."""
    p.setPen(QPen(C_GND, 3.0))
    p.drawLine(QPointF(x - 14, y), QPointF(x + 14, y))
    p.drawLine(QPointF(x - 9, y + 6), QPointF(x + 9, y + 6))
    p.drawLine(QPointF(x - 4, y + 12), QPointF(x + 4, y + 12))
    if label:
        if label_side == "right":
            _draw_text(p, QRectF(x + 18, y - 6, 90, 22), label, 12.5, C_GND, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        elif label_side == "left":
            _draw_text(p, QRectF(x - 108, y - 6, 90, 22), label, 12.5, C_GND, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        else:
            _draw_text(p, QRectF(x - 45, y + 16, 90, 20), label, 12.5, C_GND, bold=True)


def _draw_pill_tag(
    p: QPainter,
    cx: float,
    cy: float,
    text: str,
    bg: QColor,
    fg: QColor = QColor("#FFFFFF"),
    w: float = 0.0,
    h: float = 20.0,
    size: float = 10.5,
    mono: bool = False,
) -> None:
    if w <= 0:
        w = max(44.0, len(text) * (size * 0.64) + 16.0)
    r = QRectF(cx - w / 2, cy - h / 2, w, h)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawRect(r)
    _draw_text(p, r, text, size, fg, bold=True, mono=mono)


def _draw_wire_with_hops(
    p: QPainter,
    pts: Sequence[Tuple[float, float]],
    color: QColor,
    width: float = 3.8,
    dashed: bool = False,
    arrow_end: bool = False,
    arrow_start: bool = False,
    hops: Sequence[Tuple[float, float, str]] = (),
    halo: bool = True,
) -> None:
    """Ve day noi co vien trang (halo) va cau cong nhay qua (hop) o giao diem khong noi."""
    if len(pts) < 2:
        return

    def _stroke_path(pen: QPen) -> None:
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(len(pts) - 1):
            p.drawLine(QPointF(pts[i][0], pts[i][1]), QPointF(pts[i + 1][0], pts[i + 1][1]))

    if halo and not dashed:
        hp = QPen(QColor("#FFFFFF"), width + 4.4)
        hp.setCapStyle(Qt.PenCapStyle.FlatCap)
        hp.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        _stroke_path(hp)

    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setDashPattern([6, 4])
    _stroke_path(pen)

    # Ve cau cong (jump arc) tai moi diem khong noi
    r_hop = 7.5
    for hx, hy, orient in hops:
        # Xoa doan day cu bang vien trang
        if orient == "h":
            p.fillRect(QRectF(hx - r_hop, hy - width, r_hop * 2, width * 2), QColor("#FFFFFF"))
            p.setPen(QPen(color, width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(hx - r_hop, hy - r_hop, r_hop * 2, r_hop * 2), 0, 180 * 16)
        else:
            p.fillRect(QRectF(hx - width, hy - r_hop, width * 2, r_hop * 2), QColor("#FFFFFF"))
            p.setPen(QPen(color, width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(hx - r_hop, hy - r_hop, r_hop * 2, r_hop * 2), 90 * 16, 180 * 16)

    def _arrow(p0: Tuple[float, float], p1: Tuple[float, float]) -> None:
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        if abs(dx) >= abs(dy):
            sx = 1.0 if dx >= 0 else -1.0
            tri = QPolygonF([
                QPointF(p1[0], p1[1]),
                QPointF(p1[0] - sx * 10, p1[1] - 5.5),
                QPointF(p1[0] - sx * 10, p1[1] + 5.5),
            ])
        else:
            sy = 1.0 if dy >= 0 else -1.0
            tri = QPolygonF([
                QPointF(p1[0], p1[1]),
                QPointF(p1[0] - 5.5, p1[1] - sy * 10),
                QPointF(p1[0] + 5.5, p1[1] - sy * 10),
            ])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(tri)

    if arrow_end:
        _arrow(pts[-2], pts[-1])
    if arrow_start:
        _arrow(pts[1], pts[0])


def _draw_dot(p: QPainter, x: float, y: float, color: QColor = C_GND, r: float = 5.5) -> None:
    p.setPen(QPen(QColor("#FFFFFF"), 1.6))
    p.setBrush(color)
    p.drawEllipse(QPointF(x, y), r, r)


def _draw_solder_pad(p: QPainter, x: float, y: float, r: float = 5.5) -> None:
    p.setPen(QPen(QColor("#64748B"), 1.8))
    p.setBrush(QColor("#E2E8F0"))
    p.drawEllipse(QPointF(x, y), r, r)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(x - 1.4, y - 1.4), 1.8, 1.8)


def _draw_star_dot(p: QPainter, x: float, y: float) -> None:
    p.setPen(QPen(C_GND, 2.8))
    p.setBrush(QColor("#FFD43B"))
    p.drawEllipse(QPointF(x, y), 10.5, 10.5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C_GND)
    p.drawEllipse(QPointF(x, y), 4.2, 4.2)


def _draw_x_mark(p: QPainter, x: float, y: float, size: float = 6.5) -> None:
    p.setPen(QPen(C_RED_5V, 2.8))
    p.drawLine(QPointF(x - size, y - size), QPointF(x + size, y + size))
    p.drawLine(QPointF(x - size, y + size), QPointF(x + size, y - size))


def _draw_resistor(
    p: QPainter,
    cx: float,
    cy: float,
    length: float,
    thickness: float,
    horizontal: bool,
    bands: Sequence[str],
    label: str,
    label_pos: str = "bottom",
    label_color: QColor = C_NAVY,
) -> None:
    if horizontal:
        rect = QRectF(cx - length / 2, cy - thickness / 2, length, thickness)
    else:
        rect = QRectF(cx - thickness / 2, cy - length / 2, thickness, length)
    p.setPen(QPen(QColor("#785C32"), 1.8))
    p.setBrush(QColor("#F0D9AC"))
    p.drawRect(rect)

    n = len(bands)
    for idx, col in enumerate(bands):
        frac = 0.16 + idx * (0.68 / max(1, n - 1))
        if horizontal:
            bx = rect.left() + frac * rect.width() - 2.6
            p.fillRect(QRectF(bx, rect.top() + 1.5, 5.2, rect.height() - 3), QColor(col))
        else:
            by = rect.top() + frac * rect.height() - 2.6
            p.fillRect(QRectF(rect.left() + 1.5, by, rect.width() - 3, 5.2), QColor(col))

    if label:
        if label_pos == "bottom":
            _draw_text(p, QRectF(cx - 72, rect.bottom() + 4, 144, 34), label, 13, label_color, bold=True)
        elif label_pos == "top":
            _draw_text(p, QRectF(cx - 72, rect.top() - 26, 144, 24), label, 13, label_color, bold=True)
        elif label_pos == "right":
            _draw_text(
                p, QRectF(rect.right() + 9, cy - 22, 175, 44), label, 13, label_color,
                bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
        elif label_pos == "left":
            _draw_text(
                p, QRectF(rect.left() - 184, cy - 22, 175, 44), label, 13, label_color,
                bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )


def _draw_electrolytic_cap(p: QPainter, cx: float, cy: float, label: str, side: str = "right") -> None:
    p.setPen(QPen(C_GND, 3.2))
    p.drawLine(QPointF(cx - 20, cy - 6), QPointF(cx + 20, cy - 6))
    p.drawArc(QRectF(cx - 20, cy + 5, 40, 18), 25 * 16, 130 * 16)
    _draw_text(p, QRectF(cx - 34, cy - 22, 16, 16), "+", 15, C_RED_5V, bold=True)
    if side == "right":
        _draw_text(p, QRectF(cx + 25, cy - 18, 96, 38), label, 13, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    else:
        _draw_text(p, QRectF(cx - 121, cy - 18, 96, 38), label, 13, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


def _draw_ceramic_cap(p: QPainter, cx: float, cy: float, label: str, side: str = "right") -> None:
    p.setPen(QPen(C_GND, 3.2))
    p.drawLine(QPointF(cx - 17, cy - 5), QPointF(cx + 17, cy - 5))
    p.drawLine(QPointF(cx - 17, cy + 5), QPointF(cx + 17, cy + 5))
    if side == "right":
        _draw_text(p, QRectF(cx + 22, cy - 18, 96, 36), label, 13, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    else:
        _draw_text(p, QRectF(cx - 118, cy - 18, 96, 36), label, 13, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


def _draw_npn_2n2222_symbol(p: QPainter, cx: float, cy: float) -> Tuple[QPointF, QPointF, QPointF]:
    """Ve ky hieu transistor NPN 2N2222 chuan (co mui ten Emitter) -> tra ve (B, C, E)."""
    r = 36.0
    p.setPen(QPen(C_3V3, 2.4))
    p.setBrush(QColor("#F8F0FC"))
    p.drawEllipse(QPointF(cx, cy), r, r)

    # Thanh Base
    bx = cx - 14
    p.setPen(QPen(C_NAVY, 3.6))
    p.drawLine(QPointF(bx, cy - 20), QPointF(bx, cy + 20))

    # Collector (tren phai) & Emitter (duoi phai)
    c_pt = QPointF(cx + 20, cy - 26)
    e_pt = QPointF(cx + 20, cy + 26)
    b_pt = QPointF(cx - 36, cy)
    p.setPen(QPen(C_NAVY, 3.0))
    p.drawLine(QPointF(bx, cy - 8), c_pt)
    p.drawLine(QPointF(bx, cy + 8), e_pt)
    p.drawLine(b_pt, QPointF(bx, cy))

    # Mui ten Emitter huong RA NGOAI (dac trung NPN)
    tip = QPointF(cx + 16, cy + 23)
    tri = QPolygonF([
        tip,
        QPointF(tip.x() - 12, tip.y() - 1),
        QPointF(tip.x() - 5, tip.y() - 10),
    ])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C_NAVY)
    p.drawPolygon(tri)

    _draw_text(p, QRectF(b_pt.x() - 18, b_pt.y() - 22, 18, 16), "B", 12, C_3V3, bold=True)
    _draw_text(p, QRectF(c_pt.x() + 6, c_pt.y() - 14, 18, 16), "C", 12, C_3V3, bold=True)
    _draw_text(p, QRectF(e_pt.x() + 6, e_pt.y() - 4, 18, 16), "E", 12, C_3V3, bold=True)
    return b_pt, c_pt, e_pt


def _draw_to92_2n2222_card(p: QPainter, x: float, y: float, w: float, h: float) -> None:
    """The nhan dien chan transistor vo nhua TO-92 2N2222 (E - B - C)."""
    _draw_box(p, x, y, w, h, QColor("#FAFAFC"), C_NAVY, "", "", C_NAVY, 1.8)
    p.fillRect(QRectF(x, y, w, 28), C_3V3)
    _draw_text(p, QRectF(x + 6, y + 3, w - 12, 22), "NHẬN CHÂN 2N2222 (TO-92)", 10.2, QColor("#FFFFFF"), bold=True)

    # Than nhua mat phang huong vao mat
    bw, bh = 86.0, 48.0
    bx = x + (w - bw) / 2
    by = y + 42
    p.setPen(QPen(C_NAVY, 2.0))
    p.setBrush(QColor("#1F2937"))
    p.drawRect(QRectF(bx, by, bw, bh))
    _draw_text(p, QRectF(bx, by + 6, bw, 20), "2N2222", 12, QColor("#FFFFFF"), bold=True, mono=True)
    _draw_text(p, QRectF(bx, by + 26, bw, 16), "mặt phẳng có chữ", 7, QColor("#CBD5E1"))

    legs = [
        (bx + 16, "E", C_GND),
        (bx + 43, "B", C_Q1_BASE),
        (bx + 70, "C", C_LS_NEG),
    ]
    for lx, nm, col in legs:
        p.setPen(QPen(col, 4.0))
        p.drawLine(QPointF(lx, by + bh), QPointF(lx, by + bh + 34))
        _draw_text(p, QRectF(lx - 10, by + bh + 36, 20, 18), nm, 13, C_3V3, bold=True)

    _draw_text(
        p, QRectF(x + 8, by + bh + 60, w - 12, 110),
        "Chân chĩa xuống, trái -> phải:\n"
        "• Trái (E) = GND (mass sao)\n"
        "• Giữa (B) = R3 1kΩ -> GPIO3\n"
        "• Phải (C) = dây Đen (-) Laser\n"
        "(Thứ tự chuẩn E - B - C)",
        9.4, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )


def _draw_esp32c3_supermini_vertical(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    pin_colors: Optional[Dict[str, QColor]] = None,
    unused_pins: Sequence[str] = (),
    show_badges: bool = False,
) -> Dict[str, QPointF]:
    """Ve ESP32-C3 Super Mini dung 100% datasheet (USB-C o TREN, ang-ten do o DUOI)."""
    pin_colors = pin_colors or {}
    anchors: Dict[str, QPointF] = {}

    p.setPen(QPen(C_NAVY, 2.4))
    p.setBrush(QColor("#141926"))
    p.drawRect(QRectF(x, y, w, h))

    # Cong USB-C kim loai o dinh
    usb_w = w * 0.44
    p.setPen(QPen(QColor("#475569"), 2.0))
    p.setBrush(QColor("#CBD5E1"))
    p.drawRect(QRectF(x + (w - usb_w) / 2, y - 10, usb_w, 34))
    _draw_text(p, QRectF(x + (w - usb_w) / 2, y - 8, usb_w, 28), "USB-C", 10, C_NAVY, bold=True, mono=True)

    # Nut BOOT & RST
    btn_y = y + 34
    p.setPen(QPen(QColor("#334155"), 1.2))
    p.setBrush(QColor("#E2E8F0"))
    p.drawRect(QRectF(x + w * 0.24, btn_y, 22, 16))
    p.drawRect(QRectF(x + w * 0.76 - 22, btn_y, 22, 16))
    _draw_text(p, QRectF(x + w * 0.24 - 8, btn_y + 16, 38, 12), "BOOT", 8, QColor("#CBD5E1"), mono=True)
    _draw_text(p, QRectF(x + w * 0.76 - 30, btn_y + 16, 38, 12), "RST", 8, QColor("#CBD5E1"), mono=True)

    # Chip QFN32 ESP32-C3 xoay 45 do
    cx = x + w / 2
    cy = y + h * 0.56
    chip_r = min(w, h) * 0.16
    p.save()
    p.translate(cx, cy)
    p.rotate(45)
    p.setPen(QPen(QColor("#64748B"), 1.5))
    p.setBrush(QColor("#252D40"))
    p.drawRect(QRectF(-chip_r, -chip_r, chip_r * 2, chip_r * 2))
    p.restore()
    _draw_text(p, QRectF(x + 24, y + h * 0.69, w - 48, 56), title, 8.6, QColor("#FFD43B"), bold=True, wrap=True)

    # Ang-ten gom do o day
    ant_w = w * 0.48
    p.setPen(QPen(QColor("#7F1D1D"), 1.5))
    p.setBrush(QColor("#DC2626"))
    p.drawRect(QRectF(x + (w - ant_w) / 2, y + h - 18, ant_w, 14))
    _draw_text(p, QRectF(x + (w - ant_w) / 2, y + h - 18, ant_w, 14), "ANT", 8, QColor("#FFFFFF"), bold=True, mono=True)

    top_pad_y = y + 74
    bot_pad_y = y + h - 40
    step_y = (bot_pad_y - top_pad_y) / 7.0

    # Mau nhan chuc nang giong anh datasheet
    def _func_badge_color(pin: str) -> QColor:
        if pin in ("5V", "3V3"):
            return QColor("#DC2626")
        if pin == "GND":
            return QColor("#111827")
        if pin in ("GPIO4", "GPIO3", "GPIO2", "GPIO1", "GPIO0", "GPIO5"):
            return QColor("#EA580C")
        if pin in ("GPIO8", "GPIO9"):
            return QColor("#CA8A04")
        if pin in ("GPIO20", "GPIO21"):
            return QColor("#16A34A")
        return QColor("#0284C7")

    def _draw_side_pins(pins: List[Tuple[str, str]], is_right: bool) -> None:
        for i, (pin_name, func) in enumerate(pins):
            py = top_pad_y + i * step_y
            px = x + w - 9 if is_right else x + 9
            edge_x = x + w if is_right else x
            anchors[pin_name] = QPointF(edge_x, py)

            hl = pin_colors.get(pin_name)
            p.setPen(QPen(C_NAVY, 1.2))
            p.setBrush(hl if hl is not None else QColor("#EAB308"))
            p.drawEllipse(QPointF(px, py), 5.8, 5.8)

            lbl = pin_name.replace("GPIO", "")
            if is_right:
                _draw_text(
                    p, QRectF(x + w - 58, py - 8, 42, 16), lbl, 10.5,
                    hl if hl is not None else QColor("#F8FAFC"),
                    bold=True, mono=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                )
            else:
                _draw_text(
                    p, QRectF(x + 16, py - 8, 42, 16), lbl, 10.5,
                    hl if hl is not None else QColor("#F8FAFC"),
                    bold=True, mono=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                )

            if pin_name in unused_pins and not show_badges:
                ox = edge_x + 18 if is_right else edge_x - 18
                _draw_wire_with_hops(p, [(edge_x, py), (ox, py)], C_RED_5V, 2.4, halo=False)
                _draw_x_mark(p, ox, py, 5.5)

            if show_badges:
                badge_col = _func_badge_color(pin_name)
                if is_right:
                    _draw_wire_with_hops(p, [(edge_x, py), (edge_x + 18, py)], C_MUTED, 1.8, halo=False)
                    _draw_pill_tag(p, edge_x + 56, py, pin_name, QColor("#7E22CE") if pin_name.startswith("GPIO") else badge_col, w=68, h=22, size=10, mono=True)
                    _draw_pill_tag(p, edge_x + 148, py, func, badge_col, w=104, h=22, size=9.5, mono=True)
                else:
                    _draw_wire_with_hops(p, [(edge_x, py), (edge_x - 18, py)], C_MUTED, 1.8, halo=False)
                    _draw_pill_tag(p, edge_x - 56, py, pin_name, QColor("#7E22CE"), w=68, h=22, size=10, mono=True)
                    _draw_pill_tag(p, edge_x - 148, py, func, badge_col, w=104, h=22, size=9.5, mono=True)

    _draw_side_pins(ESP32C3_LEFT_PINS, is_right=False)
    _draw_side_pins(ESP32C3_RIGHT_PINS, is_right=True)
    return anchors


def _draw_legend_bar(p: QPainter, items: Sequence[Tuple[QColor, str, bool]], note: str) -> None:
    p.setPen(QPen(C_BORDER, 1.8))
    p.setBrush(C_PANEL)
    p.drawRect(QRectF(28, CANVAS_H - 96, CANVAS_W - 56, 74))
    step = (CANVAS_W - 104) / max(1, len(items))
    for i, (col, label, dashed) in enumerate(items):
        lx = 48 + i * step
        _draw_wire_with_hops(p, [(lx, CANVAS_H - 72), (lx + 38, CANVAS_H - 72)], col, 4.2, dashed=dashed, halo=False)
        _draw_text(
            p, QRectF(lx + 46, CANVAS_H - 83, step - 52, 22), label, 11.5, C_NAVY,
            bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        )
    _draw_text(
        p, QRectF(48, CANVAS_H - 48, CANVAS_W - 96, 20), note, 12, C_RED_5V,
        bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )


# ----------------- 4 BAN VE KY THUAT CHINH -----------------

def _block_panel(p: QPainter, x: float, color: QColor, fill: QColor, title: str) -> None:
    p.setPen(QPen(color, 2.6))
    p.setBrush(fill)
    p.drawRect(QRectF(x, 100, 700, 600))
    p.fillRect(QRectF(x, 100, 700, 38), color)
    _draw_text(
        p, QRectF(x + 16, 104, 668, 30), title, 16, QColor("#FFFFFF"),
        bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )


def _block_esp(p: QPainter, x: float, title: str) -> None:
    """Khung ESP32-C3 dung chung cho so do khoi (y 316-640, rong 160)."""
    _draw_box(p, x, 316, 160, 324, QColor("#ECFDF5"), C_LS_CTRL, "", "", C_LS_CTRL, 2.6)
    _draw_text(p, QRectF(x + 2, 326, 156, 48), title, 14.5, C_LS_CTRL, bold=True)


def _block_power_chain(p: QPainter, mirror: bool, psu: str, psu_sub: str, jack: str, filt: str, filt_sub: str) -> float:
    """Chuoi nguon PSU -> Jack DC -> Cum loc o hang tren. Tra ve toa do x tam cua Cum loc."""
    def bx(x: float, w: float) -> float:
        return CANVAS_W - x - w if mirror else x

    y, h = 160.0, 64.0
    fill, col = QColor("#FFEBEE"), C_RED_5V
    _draw_box(p, bx(52, 120), y, 120, h, fill, col, psu, psu_sub, col, 2.0, 16, 13)
    _draw_box(p, bx(202, 120), y, 120, h, fill, col, jack, "5,5×2,1 mm", col, 2.0, 16, 13)
    _draw_box(p, bx(352, 160), y, 160, h + 22, fill, col, filt, filt_sub, col, 2.0, 16, 13)
    cy = y + h / 2
    if mirror:
        _draw_wire_with_hops(p, [(bx(52, 120), cy), (bx(202, 120) + 120, cy)], col, 3.8, arrow_end=True, halo=False)
        _draw_wire_with_hops(p, [(bx(202, 120), cy), (bx(352, 160) + 160, cy)], col, 3.8, arrow_end=True, halo=False)
    else:
        _draw_wire_with_hops(p, [(172, cy), (202, cy)], col, 3.8, arrow_end=True, halo=False)
        _draw_wire_with_hops(p, [(322, cy), (352, cy)], col, 3.8, arrow_end=True, halo=False)
    return bx(352, 160) + 80


def _render_block(p: QPainter) -> None:
    _draw_sheet_header(
        p,
        "Hermex - Sơ đồ khối hệ thống điện",
        f"Hai trạm độc lập DT-7009C · Laser {HARDWARE_SPEC['laser_model']} + R1 {HARDWARE_SPEC['r1_value']} + NPN {HARDWARE_SPEC['transistor_model']} (E-B-C) · KHÔNG nối điện giữa 2 hộp",
        C_NAVY,
    )
    _block_panel(p, 30, C_ALICE, QColor("#FFF9FA"), "TRẠM ALICE · Hộp DTech DT-7009C #1 (Adapter 5V 2A)")
    _block_panel(p, 950, C_BOB, QColor("#F6F8FF"), "TRẠM BOB · Hộp DTech DT-7009C #2 (Adapter 5V 1A + 2000µF)")

    y_rail = 268.0
    y_lane = 442.0  # Servo (hai tram) va tia Laser cung mot do cao

    # ================= TRAM ALICE =================
    filt_x = _block_power_chain(p, False, "PSU-A", "5V 2A", "Jack J1", "Cụm lọc", "C1A 1000µF\n|| C2A 104")
    servo_x, chain_x = 127.0, 642.0
    _draw_wire_with_hops(p, [(filt_x, 246), (filt_x, y_rail)], C_RED_5V, 3.8, halo=False)
    _draw_wire_with_hops(p, [(servo_x, y_rail), (chain_x, y_rail)], C_RED_5V, 5.0, halo=False)
    _draw_dot(p, filt_x, y_rail, C_RED_5V)
    _draw_text(p, QRectF(60, y_rail - 28, 260, 22), "5V công suất", 13, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # Servo Alice (trai) - 5V tu thanh ray xuong, GND xuong mass
    _draw_wire_with_hops(p, [(servo_x, y_rail), (servo_x, 392)], C_RED_5V, 3.8, arrow_end=True, halo=False)
    _draw_box(p, 52, 384, 150, 116, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Alice\nMG996R", "xoay mềm\n5°/18 ms", C_SERVO_PWM)
    _draw_wire_with_hops(p, [(servo_x, 492), (servo_x, 520)], C_GND, 3.8, halo=False)
    _draw_ground(p, servo_x, 520, "Mass sao", "bottom")

    # Nhanh Laser (phai): R1 -> Laser -> Q1 -> GND
    _draw_wire_with_hops(p, [(chain_x, y_rail), (chain_x, 306)], C_RED_5V, 3.8, arrow_end=True, halo=False)
    _draw_box(p, 564, 306, 156, 56, QColor("#FCE4EC"), C_LS_POS, f"R1 {HARDWARE_SPEC['r1_value']}", "hạn dòng Laser", C_LS_POS)
    _draw_wire_with_hops(p, [(chain_x, 362), (chain_x, 392)], C_LS_POS, 3.8, arrow_end=True, halo=False)
    _draw_box(p, 564, 392, 156, 100, QColor("#FCE4EC"), C_LS_POS, f"LASER\n{HARDWARE_SPEC['laser_model']}", "650 nm · 5 mW\nDC 3-5V · <40 mA", C_LS_POS, 2.0, 15, 12)
    _draw_wire_with_hops(p, [(chain_x, 492), (chain_x, 522)], C_LS_NEG, 3.8, arrow_end=True, halo=False)
    _draw_box(p, 564, 522, 156, 100, QColor("#F3E5F5"), C_3V3, f"Q1 · {HARDWARE_SPEC['transistor_model']}", "NPN (E - B - C)\nB: R3 1k / R4 10k", C_3V3, 2.0, 15, 12)
    _draw_wire_with_hops(p, [(chain_x, 622), (chain_x, 646)], C_GND, 3.8, halo=False)
    _draw_ground(p, chain_x, 646, "Mass sao", "left")

    # ESP32-C3 Alice (giua)
    ex = 306.0
    _block_esp(p, ex, "ESP32-C3 Alice\nSuper Mini")
    _draw_text(p, QRectF(ex + 4, 384, 152, 22), "5V ✕ · 3V3 ✕", 12, C_RED_5V, bold=True, mono=True)
    _draw_text(p, QRectF(ex + 10, y_lane - 12, 120, 24), "GPIO4", 13, C_SERVO_PWM, bold=True, mono=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(ex + 4, 490, 152, 20), "LEDC 2500 Hz (8-bit)", 11.5, C_MUTED, mono=True)
    _draw_text(p, QRectF(ex + 10, 548, 120, 24), "GND", 13, C_GND, bold=True, mono=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(ex + 30, 560, 120, 24), "GPIO3", 13, C_LS_CTRL, bold=True, mono=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(ex + 4, 612, 152, 22), "USB-C ▼", 13, C_USB, bold=True, mono=True)

    # GPIO4 -> R2A -> Servo
    _draw_wire_with_hops(p, [(ex, y_lane), (202, y_lane)], C_SERVO_PWM, 3.8, arrow_end=True, halo=False)
    _draw_chip(p, 254, y_lane - 22, "R2A 220Ω", C_SERVO_PWM, 84)
    _draw_port(p, ex, y_lane, C_SERVO_PWM)
    # GPIO3 -> R3 -> Q1 (B)
    _draw_wire_with_hops(p, [(ex + 160, 572), (564, 572)], C_LS_CTRL, 3.8, arrow_end=True, halo=False)
    _draw_chip(p, 515, 572 - 22, "R3 1kΩ", C_LS_CTRL, 74)
    _draw_port(p, ex + 160, 572, C_LS_CTRL)
    # GND ESP -> mass sao
    _draw_wire_with_hops(p, [(ex, 560), (262, 560), (262, 590)], C_GND, 3.8, halo=False)
    _draw_port(p, ex, 560, C_GND)
    _draw_ground(p, 262, 590, "Mass sao", "left")

    # Ghi chu mass hinh sao
    _draw_box(p, 52, 636, 200, 52, QColor("#ECEFF1"), C_GND, "MASS HÌNH SAO", "tại cực (-) tụ C1A", C_GND, 1.8, 14, 12.5)

    # USB-C tu may tinh
    usb_x = ex + 80
    _draw_wire_with_hops(p, [(usb_x, 740), (usb_x, 640)], C_USB, 4.0, arrow_end=True, arrow_start=True, halo=False)
    _draw_text(p, QRectF(usb_x + 12, 706, 330, 22), "Cáp USB-C (5V MCU + dữ liệu Serial)", 13, C_USB, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # ================= KENH QUANG (giua 2 hop) =================
    _draw_wire_with_hops(p, [(710, y_lane), (970, y_lane)], C_RED_5V, 4.0, dashed=True, arrow_end=True, halo=False)
    _draw_box(p, 768, y_lane - 40, 60, 80, QColor("#FFFFFF"), C_ALICE, "Phim\nAlice", "", C_ALICE, 2.4, 14)
    _draw_box(p, 852, y_lane - 40, 60, 80, QColor("#FFFFFF"), C_BOB, "Phim\nBob", "", C_BOB, 2.4, 14)
    _draw_text(p, QRectF(742, 336, 196, 48), "KÊNH QUANG\nKHÔNG nối điện!", 13, C_RED_5V, bold=True)

    # ================= TRAM BOB (doi guong) =================
    def mx(x: float, w: float = 0.0) -> float:
        return CANVAS_W - x - w

    filt_x = _block_power_chain(p, True, "PSU-B", "5V 1A", "Jack J2", "Cụm lọc bù", "2×1000µF\n|| C2B 104")
    servo_x = mx(127)
    _draw_wire_with_hops(p, [(filt_x, 246), (filt_x, y_rail)], C_RED_5V, 3.8, halo=False)
    _draw_wire_with_hops(p, [(filt_x, y_rail), (servo_x, y_rail)], C_RED_5V, 5.0, halo=False)
    _draw_dot(p, filt_x, y_rail, C_RED_5V)
    _draw_text(p, QRectF(mx(60, 260), y_rail - 28, 260, 22), "5V công suất", 13, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    # Servo Bob (phai)
    _draw_wire_with_hops(p, [(servo_x, y_rail), (servo_x, 392)], C_RED_5V, 3.8, arrow_end=True, halo=False)
    _draw_box(p, mx(52, 150), 384, 150, 116, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Bob\nMG996R", "xoay mềm\n4°/20 ms", C_SERVO_PWM)
    _draw_wire_with_hops(p, [(servo_x, 492), (servo_x, 520)], C_GND, 3.8, halo=False)
    _draw_ground(p, servo_x, 520, "Mass sao", "bottom")

    # Buong toi + LM393 (trai, doi dien Laser)
    lm_x = mx(564, 156)
    lm_y, lm_h = 410.0, 160.0
    _draw_box(p, lm_x, lm_y, 156, lm_h, QColor("#E1F5FE"), C_ADC, "Buồng tối\n+ LM393", "VCC · AO · GND", C_ADC, 2.0, 15, 12)
    _draw_wire_with_hops(p, [(lm_x + 78, lm_y + lm_h), (lm_x + 78, 596)], C_GND, 3.8, halo=False)
    _draw_ground(p, lm_x + 78, 596, "Mass sao", "bottom")
    _draw_wire_with_hops(p, [(lm_x + 110, lm_y), (lm_x + 110, lm_y - 22)], C_RED_5V, 2.6, halo=False)
    _draw_x_mark(p, lm_x + 110, lm_y - 22, 6.0)
    _draw_text(p, QRectF(lm_x + 124, lm_y - 34, 120, 22), "DO: để trống", 12, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # ESP32-C3 Bob (giua)
    bx = mx(306, 160)
    _block_esp(p, bx, "ESP32-C3 Bob\nSuper Mini")
    _draw_text(p, QRectF(bx + 4, 384, 152, 22), "5V ✕ · 3V3 → LDR", 11.5, C_3V3, bold=True, mono=True)
    _draw_text(p, QRectF(bx + 30, y_lane - 12, 120, 24), "GPIO4", 13, C_SERVO_PWM, bold=True, mono=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(bx + 10, 468, 120, 24), "3V3", 13, C_3V3, bold=True, mono=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(bx + 10, 528, 120, 24), "GPIO1", 13, C_ADC, bold=True, mono=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(bx + 4, 592, 152, 18), "ADC 12-bit (11db)", 11.5, C_MUTED, mono=True)
    _draw_text(p, QRectF(bx + 30, 548, 120, 24), "GND", 13, C_GND, bold=True, mono=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(bx + 4, 614, 152, 22), "USB-C ▼", 13, C_USB, bold=True, mono=True)

    # GPIO4 -> R2B -> Servo
    _draw_wire_with_hops(p, [(bx + 160, y_lane), (mx(52, 150), y_lane)], C_SERVO_PWM, 3.8, arrow_end=True, halo=False)
    _draw_chip(p, (bx + 160 + mx(52, 150)) / 2, y_lane - 22, "R2B 220Ω", C_SERVO_PWM, 84)
    _draw_port(p, bx + 160, y_lane, C_SERVO_PWM)
    # 3V3 -> VCC LM393 ; AO -> GPIO1
    _draw_wire_with_hops(p, [(bx, 480), (lm_x + 156, 480)], C_3V3, 3.8, arrow_end=True, halo=False)
    _draw_chip(p, (bx + lm_x + 156) / 2, 480 - 22, "3V3", C_3V3, 56)
    _draw_port(p, bx, 480, C_3V3)
    _draw_wire_with_hops(p, [(lm_x + 156, 540), (bx, 540)], C_ADC, 3.8, arrow_end=True, halo=False)
    _draw_chip(p, (bx + lm_x + 156) / 2, 540 + 22, "AO", C_ADC, 56)
    _draw_port(p, bx, 540, C_ADC)
    # GND ESP -> mass sao
    _draw_wire_with_hops(p, [(bx + 160, 560), (mx(262), 560), (mx(262), 590)], C_GND, 3.8, halo=False)
    _draw_port(p, bx + 160, 560, C_GND)
    _draw_ground(p, mx(262), 590, "Mass sao", "right")

    _draw_box(p, mx(52, 200), 636, 200, 52, QColor("#ECEFF1"), C_GND, "MASS HÌNH SAO", "tại cực (-) cụm C1B", C_GND, 1.8, 14, 12.5)

    usb_x = bx + 80
    _draw_wire_with_hops(p, [(usb_x, 740), (usb_x, 640)], C_USB, 4.0, arrow_end=True, arrow_start=True, halo=False)
    _draw_text(p, QRectF(usb_x - 342, 706, 330, 22), "Cáp USB-C (5V MCU + dữ liệu Serial)", 13, C_USB, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    # ================= MAY TINH =================
    _draw_box(
        p, 250, 740, 1180, 72, QColor("#EEF2FF"), C_USB,
        "MÁY TÍNH / LAPTOP (HERMEX Studio)",
        "2 cổng USB-C · Serial 115200 baud (1 cho Alice, 1 cho Bob)",
        C_USB, 2.4, 17, 13,
    )

    _draw_legend_bar(
        p,
        [
            (C_RED_5V, "Nguồn 5V công suất", False),
            (C_GND, "GND (Mass sao)", False),
            (C_SERVO_PWM, "PWM Servo (220Ω)", False),
            (C_LS_CTRL, "Laser PWM (GPIO3)", False),
            (C_3V3, "3V3 cấp LM393", False),
            (C_ADC, "Tín hiệu AO (GPIO1)", False),
            (C_RED_5V, "Tia quang (không dây)", True),
        ],
        "Cả hai ESP32-C3 đều ĐỂ TRỐNG chân 5V (Alice để trống thêm 3V3). Dây công suất đi riêng từ Jack DC qua tụ lọc.",
    )


def _label(p: QPainter, x: float, y: float, w: float, text: str, color: QColor, size: float = 12.5, align: str = "left", bold: bool = True) -> None:
    flag = {
        "left": Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        "right": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        "center": Qt.AlignmentFlag.AlignCenter,
    }[align]
    lines = text.count("\n") + 1
    h = lines * size * 1.32
    _draw_text(p, QRectF(x, y - h / 2, w, h), text, size, color, bold=bold, align=flag)


def _note_card(p: QPainter, x: float, y: float, w: float, h: float, title: str, body: str, accent: QColor, fill: QColor = QColor("#FFF9DB")) -> None:
    p.setPen(QPen(C_NAVY, 1.8))
    p.setBrush(fill)
    p.drawRect(QRectF(x, y, w, h))
    p.fillRect(QRectF(x, y, w, 7), accent)
    _draw_text(p, QRectF(x + 10, y + 14, w - 16, 22), title, 10.5, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(x + 10, y + 42, w - 16, h - 52), body, 10.5, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, wrap=True)


def _jack_block(p: QPainter, name: str) -> None:
    """Jack DC ben trai: cuc (+) len thanh 5V, cuc (-) xuong thanh GND, chan cong tac phu de trong."""
    _draw_box(p, 44, 330, 100, 120, QColor("#FFEBEE"), C_RED_5V, f"{name}\nJack DC", "5,5×2,1 mm", C_RED_5V, 2.0, 15, 12)
    _draw_wire_with_hops(p, [(94, 330), (94, 150)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, 94, 150, C_RED_5V)
    _draw_wire_with_hops(p, [(94, 450), (94, 800)], C_GND, 3.8, halo=False)
    _draw_dot(p, 94, 800, C_GND)
    _draw_wire_with_hops(p, [(44, 390), (24, 390)], C_RED_5V, 2.4, halo=False)
    _draw_x_mark(p, 24, 390, 5.5)


def _render_alice(p: QPainter) -> None:
    _draw_sheet_header(
        p,
        "Hermex - Trạm Alice: sơ đồ đi dây theo nút mạch",
        f"Adapter 5V 2A · ESP32-C3 Super Mini chuẩn datasheet · Servo MG996R · Laser {HARDWARE_SPEC['laser_model']} + R1 {HARDWARE_SPEC['r1_value']} + NPN {HARDWARE_SPEC['transistor_model']} (E-B-C)",
        C_ALICE,
    )
    y_5v, y_gnd = 150.0, 800.0
    _draw_wire_with_hops(p, [(94, y_5v), (1320, y_5v)], C_RED_5V, 5.2, halo=False)
    _label(p, 104, y_5v - 20, 300, "ALICE_5V", C_RED_5V, 14)
    _draw_wire_with_hops(p, [(94, y_gnd), (1340, y_gnd)], C_GND, 5.2, halo=False)
    _label(p, 1000, y_gnd + 20, 340, "ALICE_GND (mass hình sao)", C_GND, 14, "right")

    # ---- Nguon + tu loc (ben trai) ----
    _jack_block(p, "J1")
    for cx in (240.0, 400.0):
        _draw_wire_with_hops(p, [(cx, y_5v), (cx, 394)], C_RED_5V, 3.8, halo=False)
        _draw_dot(p, cx, y_5v, C_RED_5V)
    _draw_electrolytic_cap(p, 240, 400, "C1A\n1000µF 16V")
    _draw_wire_with_hops(p, [(240, 412), (240, y_gnd)], C_GND, 3.8, halo=False)
    _draw_star_dot(p, 240, y_gnd)
    _label(p, 150, y_gnd + 30, 180, "ĐIỂM SAO tại (-) C1A", C_GND, 12.5, "center")
    _draw_ceramic_cap(p, 400, 400, "C2A 104\n(100nF)")
    _draw_wire_with_hops(p, [(400, 405), (400, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, 400, y_gnd, C_GND)

    # ---- ESP32-C3 Alice ----
    esp = _draw_esp32c3_supermini_vertical(
        p, 500, 230, 176, 412, "ESP32-C3\nAlice\n(USB-C trên)",
        pin_colors={"GND": QColor("#94A3B8"), "GPIO4": C_SERVO_PWM, "GPIO3": C_LS_CTRL},
        unused_pins=("5V", "3V3"),
    )
    gnd_pt, g4, g3 = esp["GND"], esp["GPIO4"], esp["GPIO3"]
    gnd_x = 716.0
    _draw_wire_with_hops(p, [(gnd_pt.x(), gnd_pt.y()), (gnd_x, gnd_pt.y()), (gnd_x, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, gnd_x, y_gnd, C_GND)

    # ---- Servo (tren) ----
    sv_x, sv_y, sv_w, sv_h = 880.0, 320.0, 160.0, 132.0
    sv_cx = sv_x + sv_w / 2
    _draw_wire_with_hops(p, [(sv_cx, sv_y + sv_h), (sv_cx, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, sv_cx, y_gnd, C_GND)
    _draw_wire_with_hops(p, [(sv_cx, sv_y), (sv_cx, y_5v)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, sv_cx, y_5v, C_RED_5V)
    _draw_box(p, sv_x, sv_y, sv_w, sv_h, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Alice\nMG996R", "xoay mềm\n5° / 18 ms", C_SERVO_PWM)
    _label(p, sv_cx + 10, sv_y - 22, 90, "Đỏ (+5V)", C_RED_5V, 12)
    _label(p, sv_cx + 10, sv_y + sv_h + 46, 100, "Nâu (GND)", C_GND, 12)

    # GPIO4 -> R2A 220 -> Servo (day Cam)
    _draw_wire_with_hops(p, [(g4.x(), g4.y()), (sv_x, g4.y())], C_SERVO_PWM, 3.8, arrow_end=True, hops=[(gnd_x, g4.y(), "h")])
    _draw_resistor(p, 790, g4.y(), 70, 22, True, HARDWARE_SPEC["r2_bands"], "R2A 220Ω", "top")
    _label(p, sv_x - 56, g4.y() + 16, 50, "Cam", C_SERVO_PWM, 12, "right")

    # GPIO3 -> (R4 keo GND) -> R3 -> B cua Q1
    r4_x = 1100.0
    r3_cx = 1190.0
    qx = 1300.0
    _draw_wire_with_hops(
        p, [(g3.x(), g3.y()), (r3_cx - 35, g3.y())], C_LS_CTRL, 3.8,
        hops=[(gnd_x, g3.y(), "h"), (sv_cx, g3.y(), "h")],
    )
    _label(p, 736, g3.y() + 22, 170, "ALICE_LS_CTRL", C_LS_CTRL, 12)
    _draw_dot(p, r4_x, g3.y(), C_LS_CTRL)
    _draw_wire_with_hops(p, [(r4_x, g3.y()), (r4_x, 608)], C_LS_CTRL, 3.6, halo=False)
    _draw_resistor(p, r4_x, 646, 74, 22, False, HARDWARE_SPEC["r4_bands"], "R4 10kΩ\nkéo xuống GND", "right")
    _draw_wire_with_hops(p, [(r4_x, 684), (r4_x, y_gnd)], C_GND, 3.6, halo=False)
    _draw_dot(p, r4_x, y_gnd, C_GND)
    _draw_resistor(p, r3_cx, g3.y(), 70, 22, True, HARDWARE_SPEC["r3_bands"], "R3 1kΩ", "top")
    _draw_wire_with_hops(p, [(r3_cx + 35, g3.y()), (qx - 36, g3.y())], C_Q1_BASE, 4.0, halo=False)

    # ---- Q1 2N2222 ----
    _b, c_pt, e_pt = _draw_npn_2n2222_symbol(p, qx, g3.y())
    _draw_text(p, QRectF(qx - 150, g3.y() + 42, 160, 40), f"Q1 · {HARDWARE_SPEC['transistor_model']}\n(E - B - C)", 13, C_3V3, bold=True)
    _draw_wire_with_hops(p, [(e_pt.x(), e_pt.y()), (e_pt.x(), y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, e_pt.x(), y_gnd, C_GND)

    # ---- Nhanh Laser: 5V -> R1 -> MXD1230 -> C cua Q1 ----
    lx = c_pt.x()
    _draw_wire_with_hops(p, [(lx, y_5v), (lx, 180)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, lx, y_5v, C_RED_5V)
    _draw_resistor(p, lx, 216, 72, 24, False, HARDWARE_SPEC["r1_bands"], f"R1 {HARDWARE_SPEC['r1_value']}\n(Nâu-Đen-Đen-Vàng)", "left")
    _draw_wire_with_hops(p, [(lx, 252), (lx, 300)], C_LS_POS, 3.8, halo=False)
    _draw_box(p, lx - 72, 300, 144, 100, QColor("#FCE4EC"), C_LS_POS, f"LASER\n{HARDWARE_SPEC['laser_model']}", "650 nm · 5 mW\nDC 3-5V <40mA", C_LS_POS, 2.2, 15, 12)
    _label(p, lx + 10, 276, 70, "Đỏ (+)", C_RED_5V, 12)
    _label(p, lx + 10, 424, 70, "Đen (-)", C_GND, 12)
    _draw_wire_with_hops(p, [(lx, 400), (lx, c_pt.y())], C_LS_NEG, 3.8, halo=False)

    # ---- The ben phai ----
    _draw_to92_2n2222_card(p, 1410, 170, 244, 282)
    _note_card(
        p, 1410, 470, 244, 180, "LƯU Ý AN TOÀN",
        "• Quấn băng keo điện kín vỏ nhôm MXD1230 (nối cực +).\n• KHÔNG hàn tụ song song Laser.\n• Kéo dây GND Servo riêng về cực (-) tụ C1A.",
        C_RED_5V,
    )

    _draw_legend_bar(
        p,
        [
            (C_RED_5V, "ALICE_5V", False),
            (C_GND, "ALICE_GND", False),
            (C_SERVO_PWM, "PWM Servo (GPIO4)", False),
            (C_LS_CTRL, "Laser Ctrl (GPIO3)", False),
            (C_Q1_BASE, "Base Q1 (B giữa)", False),
            (C_LS_POS, "Laser (+)", False),
            (C_LS_NEG, "Laser (- -> C phải)", False),
        ],
        "Cầu cong = dây bắc ngang KHÔNG nối · Chân để trống tuyệt đối: 5V & 3V3 của ESP32-C3 Alice, chân công tắc phụ Jack J1.",
    )


def _render_bob(p: QPainter) -> None:
    _draw_sheet_header(
        p,
        "Hermex - Trạm Bob: sơ đồ đi dây theo nút mạch",
        "Adapter 5V 1A + cụm tụ 2000µF (2x1000µF) · ESP32-C3 Super Mini chuẩn datasheet · Servo MG996R (4°/20 ms) · LM393 (3V3 + AO -> GPIO1)",
        C_BOB,
    )
    y_5v, y_gnd = 150.0, 800.0
    _draw_wire_with_hops(p, [(94, y_5v), (980, y_5v)], C_RED_5V, 5.2, halo=False)
    _label(p, 104, y_5v - 20, 300, "BOB_5V", C_RED_5V, 14)
    _draw_wire_with_hops(p, [(94, y_gnd), (1450, y_gnd)], C_GND, 5.2, halo=False)
    _label(p, 1100, y_gnd + 20, 340, "BOB_GND (mass hình sao)", C_GND, 14, "right")

    # ---- Nguon + cum tu 2000uF ----
    _jack_block(p, "J2")
    for cx in (220.0, 340.0, 460.0):
        _draw_wire_with_hops(p, [(cx, y_5v), (cx, 394)], C_RED_5V, 3.8, halo=False)
        _draw_dot(p, cx, y_5v, C_RED_5V)
    _draw_electrolytic_cap(p, 220, 400, "C1B_1\n1000µF")
    _draw_wire_with_hops(p, [(220, 412), (220, y_gnd)], C_GND, 3.8, halo=False)
    _draw_star_dot(p, 220, y_gnd)
    _draw_electrolytic_cap(p, 340, 400, "C1B_2\n1000µF")
    _draw_wire_with_hops(p, [(340, 412), (340, y_gnd)], C_GND, 3.8, halo=False)
    _draw_star_dot(p, 340, y_gnd)
    _label(p, 130, y_gnd + 30, 320, "ĐIỂM SAO tại (-) cụm C1B (2000µF)", C_GND, 12.5, "center")
    _draw_ceramic_cap(p, 460, 400, "C2B 104\n(100nF)")
    _draw_wire_with_hops(p, [(460, 405), (460, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, 460, y_gnd, C_GND)

    # ---- ESP32-C3 Bob ----
    esp = _draw_esp32c3_supermini_vertical(
        p, 560, 230, 176, 412, "ESP32-C3\nBob\n(USB-C trên)",
        pin_colors={"GND": QColor("#94A3B8"), "3V3": C_3V3, "GPIO4": C_SERVO_PWM, "GPIO1": C_ADC},
        unused_pins=("5V",),
    )
    gnd_pt, p3v3, g4, g1 = esp["GND"], esp["3V3"], esp["GPIO4"], esp["GPIO1"]
    gnd_x = 776.0
    _draw_wire_with_hops(p, [(gnd_pt.x(), gnd_pt.y()), (gnd_x, gnd_pt.y()), (gnd_x, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, gnd_x, y_gnd, C_GND)

    # ---- Servo Bob ----
    sv_x, sv_y, sv_w, sv_h = 900.0, 320.0, 150.0, 132.0
    sv_cx = sv_x + sv_w / 2
    _draw_wire_with_hops(p, [(sv_cx, sv_y + sv_h), (sv_cx, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, sv_cx, y_gnd, C_GND)
    _draw_wire_with_hops(p, [(sv_cx, sv_y), (sv_cx, y_5v)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, sv_cx, y_5v, C_RED_5V)
    _draw_box(p, sv_x, sv_y, sv_w, sv_h, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Bob\nMG996R", "xoay mềm\n4° / 20 ms", C_SERVO_PWM)
    _label(p, sv_cx + 10, sv_y - 22, 90, "Đỏ (+5V)", C_RED_5V, 12)
    _label(p, sv_cx + 10, sv_y + sv_h + 26, 100, "Nâu (GND)", C_GND, 12)

    _draw_wire_with_hops(p, [(g4.x(), g4.y()), (sv_x, g4.y())], C_SERVO_PWM, 3.8, arrow_end=True, hops=[(gnd_x, g4.y(), "h")])
    _draw_resistor(p, 840, g4.y(), 70, 22, True, HARDWARE_SPEC["r2_bands"], "R2B 220Ω", "top")
    _label(p, sv_x - 56, g4.y() + 16, 50, "Cam", C_SERVO_PWM, 12, "right")

    # ---- Module LM393 ----
    lm_x, lm_y, lm_w, lm_h = 1230.0, 330.0, 150.0, 270.0
    lm_cx = lm_x + lm_w / 2
    y_3v3 = 214.0
    # 3V3: ESP -> len cao -> VCC LM393 (nhay cau cong qua day 5V cua Servo)
    _draw_wire_with_hops(
        p, [(p3v3.x(), p3v3.y()), (850, p3v3.y()), (850, y_3v3), (lm_cx, y_3v3), (lm_cx, lm_y)], C_3V3, 3.8,
        arrow_end=True, hops=[(gnd_x, p3v3.y(), "h"), (sv_cx, y_3v3, "h")],
    )
    _draw_dot(p, lm_cx, y_3v3, C_3V3)
    _label(p, 992, y_3v3 + 18, 210, "BOB_3V3 (cấp LM393)", C_3V3, 12.5)
    # C4B 104 song song VCC - GND sat LM393
    c4_x = 1440.0
    _draw_wire_with_hops(p, [(lm_cx, y_3v3), (c4_x, y_3v3), (c4_x, 650)], C_3V3, 3.4, halo=False)
    _draw_ceramic_cap(p, c4_x, 656, "C4B 104\nVCC-GND", side="left")
    _draw_wire_with_hops(p, [(c4_x, 661), (c4_x, y_gnd)], C_GND, 3.4, halo=False)
    _draw_dot(p, c4_x, y_gnd, C_GND)

    _draw_box(p, lm_x, lm_y, lm_w, lm_h, QColor("#E1F5FE"), C_ADC, "Module LDR\nLM393", "VCC · GND\nDO ✕ · AO", C_ADC, 2.2, 15, 12.5)
    _label(p, lm_cx - 30, lm_y + 16, 60, "VCC", C_3V3, 12, "center")
    _label(p, lm_cx - 30, lm_y + lm_h - 16, 60, "GND", C_GND, 12, "center")
    _label(p, lm_x + 8, 559.4 - 18, 44, "AO", C_ADC, 12)
    _draw_wire_with_hops(p, [(lm_x + lm_w, 410), (lm_x + lm_w + 24, 410)], C_RED_5V, 2.6, halo=False)
    _draw_x_mark(p, lm_x + lm_w + 24, 410, 6.0)
    _label(p, lm_x + lm_w - 118, 402, 100, "DO: để trống", C_RED_5V, 11, "right")
    _draw_wire_with_hops(p, [(lm_cx, lm_y + lm_h), (lm_cx, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, lm_cx, y_gnd, C_GND)

    # AO -> GPIO1 (+ C3B 104 song song xuong GND)
    c3_x = 1120.0
    _draw_wire_with_hops(
        p, [(lm_x, g1.y()), (g1.x(), g1.y())], C_ADC, 3.8, arrow_end=True,
        hops=[(sv_cx, g1.y(), "h"), (gnd_x, g1.y(), "h")],
    )
    _draw_dot(p, c3_x, g1.y(), C_ADC)
    _draw_wire_with_hops(p, [(c3_x, g1.y()), (c3_x, 650)], C_ADC, 3.4, halo=False)
    _draw_ceramic_cap(p, c3_x, 656, "C3B 104\nAO-GND", side="right")
    _draw_wire_with_hops(p, [(c3_x, 661), (c3_x, y_gnd)], C_GND, 3.4, halo=False)
    _draw_dot(p, c3_x, y_gnd, C_GND)
    _label(p, 788, g1.y() + 22, 180, "BOB_ADC (GPIO1)", C_ADC, 12)

    _note_card(
        p, 1476, 170, 180, 340, "LƯU Ý NGUỒN 1A",
        "• 2 tụ 1000µF song song = 2000µF.\n\n• Nếu adapter 1A kêu 'tích... tích...': cắt bớt C1B_2.\n\n• Xoay mềm 4°/20 ms và tự detach 2,5 s.\n\n• C3B mắc song song AO-GND (bọc co nhiệt né chân DO).",
        C_BOB,
    )

    _draw_legend_bar(
        p,
        [
            (C_RED_5V, "BOB_5V", False),
            (C_GND, "BOB_GND (mass sao)", False),
            (C_SERVO_PWM, "PWM Servo (GPIO4)", False),
            (C_3V3, "BOB_3V3 (cấp LM393)", False),
            (C_ADC, "BOB_ADC (GPIO1)", False),
        ],
        "Cầu cong = dây bắc ngang KHÔNG nối · Chân để trống tuyệt đối: 5V của ESP32-C3 Bob, chân DO của LM393, chân công tắc phụ Jack J2.",
    )


def _perfboard(p: QPainter, x: float, y: float, w: float, h: float) -> None:
    p.setPen(QPen(QColor("#14532D"), 1.8))
    p.setBrush(QColor("#1E6B3A"))
    p.drawRect(QRectF(x, y, w, h))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#2F8F52"))
    gx = x + 12
    while gx < x + w - 6:
        gy = y + 12
        while gy < y + h - 6:
            p.drawEllipse(QPointF(gx, gy), 1.7, 1.7)
            gy += 16
        gx += 16


def _board_part(p: QPainter, x: float, y: float, w: float, h: float, fill: QColor, text: str, fg: QColor = QColor("#FFFFFF"), size: float = 11.5) -> None:
    p.setPen(QPen(QColor("#FFFFFF"), 1.4))
    p.setBrush(fill)
    p.drawRect(QRectF(x, y, w, h))
    _draw_text(p, QRectF(x, y, w, h), text, size, fg, bold=True)


def _board_wire(p: QPainter, pts: Sequence[Tuple[float, float]], color: QColor, w: float = 3.2) -> None:
    _draw_wire_with_hops(p, pts, color, w, halo=False)


def _pin_row_label(p: QPainter, x: float, y_top: float) -> None:
    """Hang chan ESP32-C3 nam ngang (USB-C ben trai): 5V, GND, 3V3, 4, 3, 2, 1, 0."""
    names = ["5V", "GND", "3V3", "4", "3", "2", "1", "0"]
    for i, nm in enumerate(names):
        px = x + 18 + i * 32
        _draw_dot(p, px, y_top, QColor("#EAB308"), 4.4)
        _draw_text(p, QRectF(px - 16, y_top + 5, 32, 14), nm, 9.5, QColor("#FFFFFF"), bold=True, mono=True)


def _board_alice(p: QPainter, bt: float) -> None:
    _perfboard(p, 772, bt, 580, 258)
    y5, yg = bt + 58, bt + 124
    W = QColor("#FFFFFF")
    # thanh cai 5V / GND
    _board_wire(p, [(786, y5), (1334, y5)], C_RED_5V, 5.0)
    _board_wire(p, [(786, yg), (1334, yg)], C_GND, 5.0)
    _draw_pill_tag(p, 1040, y5, "BUS 5V", C_RED_5V, w=62, h=18, size=9.5)
    _draw_pill_tag(p, 1150, yg, "BUS GND", C_GND, w=66, h=18, size=9.5)
    _draw_pill_tag(p, 1284, y5, "Servo Đỏ", C_RED_5V, w=68, h=18, size=9.5)
    _draw_pill_tag(p, 1284, yg, "Servo Nâu", C_GND, w=72, h=18, size=9.5)
    _draw_solder_pad(p, 1334, y5, 4.8)
    _draw_solder_pad(p, 1334, yg, 4.8)

    # Hang linh kien giua 2 thanh cai: J1, C1A, C2A (+ len 5V, - xuong GND)
    ry = bt + 70
    parts = [
        (782, 64, QColor("#262B33"), "J1\n5V 2A", 800, 830),
        (862, 72, QColor("#1D4ED8"), "C1A\n1000µF", 876, 920),
        (950, 54, QColor("#D97706"), "C2A\n104", 962, 992),
    ]
    for px, pw, col, txt, plus_x, minus_x in parts:
        _board_part(p, px, ry, pw, 40, col, txt, W, 10.5)
        _board_wire(p, [(plus_x, ry), (plus_x, y5)], C_RED_5V, 2.8)
        _draw_solder_pad(p, plus_x, y5, 4.2)
        _board_wire(p, [(minus_x, ry + 40), (minus_x, yg)], C_GND, 2.8)
        _draw_solder_pad(p, minus_x, yg, 4.2)

    # R1 10 Ohm: 5V -> R1 -> day Do Laser (+)
    r1y = bt + 26
    _board_wire(p, [(1104, y5), (1104, r1y), (1120, r1y)], C_RED_5V, 3.0)
    _draw_solder_pad(p, 1104, y5, 4.2)
    _draw_resistor(p, 1160, r1y, 80, 20, True, HARDWARE_SPEC["r1_bands"], "", "bottom")
    _board_wire(p, [(1200, r1y), (1334, r1y)], C_LS_POS, 3.0)
    _draw_solder_pad(p, 1334, r1y, 4.8)
    _label(p, 1100, bt + 9, 120, f"R1 {HARDWARE_SPEC['r1_value']}", W, 12, "center")
    _label(p, 1226, bt + 9, 106, "Laser + (Đỏ)", QColor("#FDE68A"), 11.5, "right")

    # ESP32-C3 nam ngang
    ey = bt + 214
    _draw_box(p, 792, ey, 266, 42, QColor("#141926"), QColor("#E2E8F0"), "", "", QColor("#FFD43B"), 1.6)
    _pin_row_label(p, 792, ey)
    _draw_text(p, QRectF(792, ey + 20, 266, 20), "ESP32-C3 Alice (USB-C trái)", 11, QColor("#FFD43B"), bold=True)
    _draw_x_mark(p, 810, ey - 14, 4.8)
    _draw_x_mark(p, 874, ey - 14, 4.8)

    # GND ESP -> thanh GND
    _board_wire(p, [(842, ey), (842, yg)], C_GND, 3.0)
    _draw_solder_pad(p, 842, yg, 4.2)
    # GPIO4 -> R2A 220 -> day Cam Servo
    l4 = bt + 148
    _board_wire(p, [(906, ey), (906, ey - 8)], C_SERVO_PWM, 3.0)
    _draw_resistor(p, 906, ey - 28, 38, 16, False, HARDWARE_SPEC["r2_bands"], "", "right")
    _board_wire(p, [(906, ey - 47), (906, l4)], C_SERVO_PWM, 3.0)
    _draw_solder_pad(p, 906, l4, 4.8)
    _label(p, 918, l4, 130, "R2A 220Ω -> Cam", QColor("#FDBA74"), 11, "left")
    # GPIO3 -> R4 keo GND + R3 -> B cua Q1
    l3 = bt + 198
    _board_wire(p, [(938, ey), (938, l3), (1124, l3)], C_LS_CTRL, 3.0)
    _draw_dot(p, 1066, l3, QColor("#86EFAC"), 4.4)
    _board_wire(p, [(1066, l3), (1066, l3 - 12)], C_LS_CTRL, 3.0)
    _draw_resistor(p, 1066, l3 - 32, 36, 16, False, HARDWARE_SPEC["r4_bands"], "", "right")
    _board_wire(p, [(1066, l3 - 51), (1066, yg)], C_GND, 3.0)
    _draw_solder_pad(p, 1066, yg, 4.2)
    _label(p, 1078, l3 - 32, 70, "R4 10k", W, 11.5, "left")
    _draw_resistor(p, 1150, l3, 52, 16, True, HARDWARE_SPEC["r3_bands"], "", "bottom")
    _label(p, 1150, l3 + 20, 80, "R3 1kΩ", W, 11.5, "center")

    # Q1 2N2222: 3 chan E - B - C (nhan chu nam trong than linh kien)
    qx, qy = 1222, bt + 136
    _board_part(p, qx, qy, 104, 40, QColor("#111827"), "", QColor("#FACC15"), 11)
    _draw_text(p, QRectF(qx, qy + 2, 104, 18), "Q1 · 2N2222", 11, QColor("#FACC15"), bold=True)
    legs = [(qx + 14, "E"), (qx + 52, "B"), (qx + 90, "C")]
    leg_end = qy + 50
    for lx, nm in legs:
        _board_wire(p, [(lx, qy + 40), (lx, leg_end)], QColor("#CBD5E1"), 2.6)
        _draw_text(p, QRectF(lx - 8, qy + 21, 16, 16), nm, 11.5, QColor("#FFFFFF"), bold=True, mono=True)
    # E -> GND
    _board_wire(p, [(legs[0][0], leg_end), (1196, leg_end), (1196, yg)], C_GND, 3.0)
    _draw_solder_pad(p, 1196, yg, 4.2)
    # B <- R3
    _board_wire(p, [(1176, l3), (legs[1][0], l3), (legs[1][0], leg_end)], C_Q1_BASE, 3.0)
    # C -> Laser (-)
    _board_wire(p, [(legs[2][0], leg_end), (legs[2][0], bt + 232), (1334, bt + 232)], C_LS_NEG, 3.0)
    _draw_solder_pad(p, 1334, bt + 232, 4.8)
    _label(p, 1226, bt + 246, 106, "Laser - (Đen)", QColor("#CBD5E1"), 11.5, "right")


def _board_bob(p: QPainter, bt: float) -> None:
    _perfboard(p, 772, bt, 580, 258)
    y5, yg = bt + 58, bt + 124
    W = QColor("#FFFFFF")
    _board_wire(p, [(786, y5), (1334, y5)], C_RED_5V, 5.0)
    _board_wire(p, [(786, yg), (1334, yg)], C_GND, 5.0)
    _draw_pill_tag(p, 1130, y5, "BUS 5V", C_RED_5V, w=62, h=18, size=9.5)
    _draw_pill_tag(p, 1130, yg, "BUS GND", C_GND, w=66, h=18, size=9.5)
    _draw_pill_tag(p, 1284, y5, "Servo Đỏ", C_RED_5V, w=68, h=18, size=9.5)
    _draw_pill_tag(p, 1284, yg, "Servo Nâu", C_GND, w=72, h=18, size=9.5)
    _draw_solder_pad(p, 1334, y5, 4.8)
    _draw_solder_pad(p, 1334, yg, 4.8)

    ry = bt + 70
    parts = [
        (782, 64, QColor("#262B33"), "J2\n5V 1A", 800, 830),
        (860, 70, QColor("#1D4ED8"), "C1B_1\n1000µF", 874, 918),
        (944, 70, QColor("#1D4ED8"), "C1B_2\n1000µF", 958, 1002),
        (1028, 54, QColor("#D97706"), "C2B\n104", 1040, 1070),
    ]
    for px, pw, col, txt, plus_x, minus_x in parts:
        _board_part(p, px, ry, pw, 40, col, txt, W, 10.5)
        _board_wire(p, [(plus_x, ry), (plus_x, y5)], C_RED_5V, 2.8)
        _draw_solder_pad(p, plus_x, y5, 4.2)
        _board_wire(p, [(minus_x, ry + 40), (minus_x, yg)], C_GND, 2.8)
        _draw_solder_pad(p, minus_x, yg, 4.2)

    ey = bt + 214
    _draw_box(p, 792, ey, 266, 42, QColor("#141926"), QColor("#E2E8F0"), "", "", QColor("#FFD43B"), 1.6)
    _pin_row_label(p, 792, ey)
    _draw_text(p, QRectF(792, ey + 20, 266, 20), "ESP32-C3 Bob (USB-C trái)", 11, QColor("#FFD43B"), bold=True)
    _draw_x_mark(p, 810, ey - 14, 4.8)

    _board_wire(p, [(842, ey), (842, yg)], C_GND, 3.0)
    _draw_solder_pad(p, 842, yg, 4.2)

    # Module LM393: chan trai VCC/AO, chan tren GND, chan DO de trong
    mx_, my_ = 1176, bt + 158
    _board_part(p, mx_, my_, 154, 56, QColor("#0369A1"), "", W, 10.5)
    vcc_y, ao_y = my_ + 14, my_ + 42
    _draw_solder_pad(p, mx_, vcc_y, 4.2)
    _draw_solder_pad(p, mx_, ao_y, 4.2)
    _label(p, mx_ + 10, vcc_y, 40, "VCC", QColor("#E9D5FF"), 10.5, "left")
    _label(p, mx_ + 10, ao_y, 40, "AO", QColor("#BAE6FD"), 10.5, "left")
    _draw_text(p, QRectF(mx_ + 50, my_ + 8, 100, 40), "LM393\nDO ✕ để trống", 10.5, W, bold=True)
    _board_wire(p, [(mx_ + 60, my_), (mx_ + 60, yg)], C_GND, 3.0)
    _draw_solder_pad(p, mx_ + 60, yg, 4.2)
    _board_wire(p, [(mx_ + 154, my_ + 28), (mx_ + 170, my_ + 28)], C_RED_5V, 2.4)
    _draw_x_mark(p, mx_ + 170, my_ + 28, 5.0)

    # 3V3 -> VCC (day cao nhat, di tren R2B)
    l33 = bt + 146
    _board_wire(p, [(874, ey), (874, l33), (1156, l33), (1156, vcc_y), (mx_, vcc_y)], C_3V3, 3.0)
    _draw_pill_tag(p, 1040, l33, "3V3 -> VCC", C_3V3, w=88, h=18, size=10)
    # GPIO4 -> R2B 220 -> day Cam Servo
    l4 = bt + 170
    _board_wire(p, [(906, ey), (906, ey - 8)], C_SERVO_PWM, 3.0)
    _draw_resistor(p, 906, ey - 26, 30, 16, False, HARDWARE_SPEC["r2_bands"], "", "right")
    _board_wire(p, [(906, ey - 41), (906, l4)], C_SERVO_PWM, 3.0)
    _draw_solder_pad(p, 906, l4, 4.8)
    _label(p, 918, l4 - 7, 80, "R2B 220Ω", QColor("#FDBA74"), 11, "left")
    _label(p, 918, l4 + 9, 80, "-> Cam", QColor("#FDBA74"), 11, "left")
    # GPIO1 <- AO
    _board_wire(p, [(1002, ey), (1002, ao_y), (mx_, ao_y)], C_ADC, 3.0)

    # Tu 104 hang song song ngay chan module
    _board_part(p, mx_, bt + 220, 66, 24, QColor("#D97706"), "C3B 104", W, 10.5)
    _board_part(p, mx_ + 76, bt + 220, 66, 24, QColor("#D97706"), "C4B 104", W, 10.5)
    _label(p, mx_, bt + 252, 160, "C3B: AO-GND · C4B: VCC-GND", QColor("#FDE68A"), 9.5, "left", False)


def _render_solder(p: QPainter) -> None:
    _draw_sheet_header(
        p,
        "Hermex - Chân chuẩn ESP32-C3 Super Mini & Bố trí hàn board đục lỗ",
        f"Đối chiếu đúng mặt linh kiện (USB-C ở trên, ăng-ten đỏ ở dưới) · Transistor Q1 = {HARDWARE_SPEC['transistor_model']} (E-B-C) · R1 = {HARDWARE_SPEC['r1_value']}",
        C_LS_CTRL,
    )

    # ---- Panel TRAI: datasheet chan ----
    p.setPen(QPen(C_BORDER, 2.0))
    p.setBrush(C_PANEL)
    p.drawRect(QRectF(28, 96, 700, 732))
    _draw_text(p, QRectF(42, 106, 672, 26), "1. DATASHEET CHÂN ESP32-C3 SUPER MINI (16 CHÂN)", 15, C_NAVY, bold=True)
    _draw_esp32c3_supermini_vertical(
        p, 272, 150, 212, 462, "ESP32-C3\nSuper Mini\n(Chuẩn)",
        pin_colors={"GND": QColor("#94A3B8"), "3V3": C_3V3, "GPIO4": C_SERVO_PWM, "GPIO3": C_LS_CTRL, "GPIO1": C_ADC},
        unused_pins=("5V",),
        show_badges=True,
    )
    _draw_box(p, 48, 634, 660, 176, QColor("#FFFFFF"), C_NAVY, "", "", C_NAVY, 1.6)
    _draw_text(
        p, QRectF(62, 642, 632, 162),
        "CHÂN ĐANG DÙNG TRONG HERMEX (đọc đúng chữ in lụa trên bo thật):\n"
        "• [5V] (phải #1): ĐỂ TRỐNG cả Alice và Bob (ESP32 lấy nguồn từ USB-C).\n"
        "• [GND] (phải #2): nối mass hình sao về cực (-) tụ 1000µF của trạm đó.\n"
        "• [3V3] (phải #3): Alice ĐỂ TRỐNG · Bob cấp VCC cho LM393 (+ tụ C4B 104).\n"
        "• [GPIO4]: Servo MG996R PWM qua trở 220Ω (R2A / R2B).\n"
        "• [GPIO3]: Alice điều khiển Laser MXD1230 qua R3 1kΩ + R4 10kΩ + 2N2222 (E-B-C).\n"
        "• [GPIO1]: Bob đọc chân AO của module LM393 (+ tụ C3B 104 song song GND).\n"
        "• Hàng trái (5, 6, 7, 8, 9, 10, 20, 21): để trống hoàn toàn (không nối nhầm BOOT GPIO9!).",
        12, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    # ---- Panel PHAI TREN: board Alice ----
    p.setPen(QPen(C_ALICE, 2.2))
    p.setBrush(QColor("#FFF9FA"))
    p.drawRect(QRectF(750, 96, 902, 362))
    p.fillRect(QRectF(750, 96, 902, 34), C_ALICE)
    _draw_text(p, QRectF(764, 100, 874, 26), "2. BOARD ĐỤC LỖ TRẠM ALICE (5V 2A · R1 10Ω · Q1 2N2222 E-B-C)", 14, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _board_alice(p, 144)
    _note_card(
        p, 1372, 144, 266, 258, "TEST RIÊNG LASER ALICE TRƯỚC",
        "• Để hở chân GPIO4 (chưa gắn Servo).\n• Nối chung GND ESP32 về (-) tụ C1A.\n• Kiểm tra 2N2222 đúng E-B-C:\n  Trái E (GND) · Giữa B (R3 1kΩ)\n  Phải C (dây Đen Laser).\n• Cắm 5V 2A trước, chưa cắm USB:\n  Laser PHẢI TẮT hoàn toàn.\n• Cắm USB rồi chạy:\n  py -3.14 scripts/test_board_bench.py\n  --role alice",
        C_ALICE,
    )
    _draw_text(
        p, QRectF(772, 408, 862, 44),
        "Bẻ nằm ngang tụ C1A sát mặt board (cao < 14 mm), lót 2 lớp băng keo điện đáy vỏ sắt và 1 lớp dưới mặt hàn. "
        "Soi zoom 3x-5x không có cầu thiếc giữa bus 5V và GND trước khi cấp nguồn.",
        12, C_MUTED, wrap=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    # ---- Panel PHAI DUOI: board Bob ----
    p.setPen(QPen(C_BOB, 2.2))
    p.setBrush(QColor("#F6F8FF"))
    p.drawRect(QRectF(750, 468, 902, 360))
    p.fillRect(QRectF(750, 468, 902, 34), C_BOB)
    _draw_text(p, QRectF(764, 472, 874, 26), "3. BOARD ĐỤC LỖ TRẠM BOB (5V 1A + 2000µF · LM393 cấp 3V3)", 14, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _board_bob(p, 514)
    _note_card(
        p, 1372, 514, 266, 258, "KIỂM TRA TRẠM BOB SAU KHI HÀN",
        "• C4B 104 song song VCC-GND\n  ngay sát bo LM393.\n• C3B 104 song song AO-GND\n  (lồng ống co nhiệt né chân DO).\n• Cấp 5V 1A + 2000µF: không kêu\n  'tích... tích...'.\n• Firmware v2.0 xoay mềm 4°/20 ms.\n• Chạy tự kiểm tra:\n  py -3.14 scripts/test_board_bench.py\n  --role bob --selftest",
        C_BOB,
    )
    _draw_text(
        p, QRectF(772, 780, 862, 44),
        "ESP32-C3 đặt ngang (USB-C bên trái, ăng-ten đỏ bên phải): hàng trên trái -> phải là 5V, GND, 3V3, 4, 3, 2, 1, 0; "
        "hàng dưới trái -> phải là 5, 6, 7, 8, 9, 10, 20, 21.",
        12, C_MUTED, wrap=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    _draw_legend_bar(
        p,
        [
            (C_RED_5V, "5V (để trống MCU)", False),
            (C_GND, "GND (Mass sao)", False),
            (C_SERVO_PWM, "GPIO4 Servo", False),
            (C_LS_CTRL, "GPIO3 Laser (Alice)", False),
            (C_3V3, "3V3 LDR (Bob)", False),
            (C_ADC, "GPIO1 AO (Bob)", False),
        ],
        "Chấm bạc = điểm hàn nối · Kiểm tra cực tụ 1000µF (vạch trắng = GND) và chân 2N2222 (E-B-C).",
    )


def paint_schematic(p: QPainter, key: str) -> None:
    """Ve truc tiep so do vector vao QPainter (he toa do 1680 x 940). Dung cho khung xem zoom: luon sac net."""
    p.fillRect(QRectF(0, 0, CANVAS_W, CANVAS_H), C_BG)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    if key == "block":
        _render_block(p)
    elif key == "alice":
        _render_alice(p)
    elif key == "bob":
        _render_bob(p)
    else:
        _render_solder(p)


def render_schematic_pixmap(key: str, scale: float = 1.0) -> QPixmap:
    """Ve so do vector thanh QPixmap do phan giai cao (dung de xuat PNG)."""
    eff = max(0.25, min(4.0, float(scale)))
    pm = QPixmap(int(CANVAS_W * eff), int(CANVAS_H * eff))
    pm.fill(C_BG)

    p = QPainter(pm)
    p.scale(eff, eff)
    paint_schematic(p, key)
    p.end()
    return pm
