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
CANVAS_H = 1040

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

def _font(size: float, bold: bool = False, mono: bool = False) -> QFont:
    fam = "JetBrains Mono" if mono else "Be Vietnam Pro"
    f = QFont(fam)
    f.setPixelSize(int(round(size)))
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
    title_size: float = 14,
    sub_size: float = 11.5,
) -> None:
    p.setPen(QPen(border, border_w))
    p.setBrush(fill)
    p.drawRect(QRectF(x, y, w, h))
    if title and subtitle:
        _draw_text(p, QRectF(x + 6, y + 6, w - 12, h * 0.48), title, title_size, title_color, bold=True, wrap=True)
        _draw_text(p, QRectF(x + 6, y + h * 0.48, w - 12, h * 0.48), subtitle, sub_size, C_MUTED, wrap=True)
    elif title:
        _draw_text(p, QRectF(x + 6, y + 4, w - 12, h - 8), title, title_size, title_color, bold=True, wrap=True)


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
            _draw_text(p, QRectF(cx - 72, rect.bottom() + 4, 144, 34), label, 11.5, label_color, bold=True)
        elif label_pos == "top":
            _draw_text(p, QRectF(cx - 72, rect.top() - 26, 144, 24), label, 11.5, label_color, bold=True)
        elif label_pos == "right":
            _draw_text(
                p, QRectF(rect.right() + 9, cy - 22, 138, 44), label, 11.5, label_color,
                bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
        elif label_pos == "left":
            _draw_text(
                p, QRectF(rect.left() - 147, cy - 22, 138, 44), label, 11.5, label_color,
                bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )


def _draw_electrolytic_cap(p: QPainter, cx: float, cy: float, label: str, side: str = "right") -> None:
    p.setPen(QPen(C_GND, 3.2))
    p.drawLine(QPointF(cx - 20, cy - 6), QPointF(cx + 20, cy - 6))
    p.drawArc(QRectF(cx - 20, cy + 5, 40, 18), 25 * 16, 130 * 16)
    _draw_text(p, QRectF(cx - 34, cy - 22, 16, 16), "+", 15, C_RED_5V, bold=True)
    if side == "right":
        _draw_text(p, QRectF(cx + 25, cy - 18, 96, 38), label, 11.5, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    else:
        _draw_text(p, QRectF(cx - 121, cy - 18, 96, 38), label, 11.5, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


def _draw_ceramic_cap(p: QPainter, cx: float, cy: float, label: str, side: str = "right") -> None:
    p.setPen(QPen(C_GND, 3.2))
    p.drawLine(QPointF(cx - 17, cy - 5), QPointF(cx + 17, cy - 5))
    p.drawLine(QPointF(cx - 17, cy + 5), QPointF(cx + 17, cy + 5))
    if side == "right":
        _draw_text(p, QRectF(cx + 22, cy - 18, 96, 36), label, 11.5, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    else:
        _draw_text(p, QRectF(cx - 118, cy - 18, 96, 36), label, 11.5, C_NAVY, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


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
    _draw_text(p, QRectF(x + 6, y + 3, w - 12, 22), "NHẬN CHÂN 2N2222 (TO-92)", 11.5, QColor("#FFFFFF"), bold=True)

    # Than nhua mat phang huong vao mat
    bw, bh = 86.0, 48.0
    bx = x + (w - bw) / 2
    by = y + 42
    p.setPen(QPen(C_NAVY, 2.0))
    p.setBrush(QColor("#1F2937"))
    p.drawRect(QRectF(bx, by, bw, bh))
    _draw_text(p, QRectF(bx, by + 6, bw, 20), "2N2222", 12, QColor("#FFFFFF"), bold=True, mono=True)
    _draw_text(p, QRectF(bx, by + 26, bw, 16), "mặt phẳng có chữ", 8.5, QColor("#CBD5E1"))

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
        p, QRectF(x + 12, by + bh + 60, w - 24, 96),
        "Chân chĩa xuống, trái -> phải:\n"
        "• Trái (E) = GND (mass sao)\n"
        "• Giữa (B) = R3 1kΩ -> GPIO3\n"
        "• Phải (C) = dây Đen (-) Laser\n"
        "(Thứ tự chuẩn E - B - C)",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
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
    _draw_text(p, QRectF(x + 28, y + h * 0.71, w - 56, 40), title, 11, QColor("#FFD43B"), bold=True, wrap=True)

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
        p, QRectF(48, CANVAS_H - 48, CANVAS_W - 96, 20), note, 11.5, C_RED_5V,
        bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )


# ----------------- 4 BAN VE KY THUAT CHINH -----------------

def _render_block(p: QPainter) -> None:
    _draw_sheet_header(
        p,
        "Hermex - Sơ đồ khối hệ thống điện",
        f"Hai trạm độc lập DT-7009C · Laser {HARDWARE_SPEC['laser_model']} + R1 {HARDWARE_SPEC['r1_value']} + NPN {HARDWARE_SPEC['transistor_model']} (E-B-C) · KHÔNG nối điện giữa 2 hộp",
        C_NAVY,
    )

    # PC trung tam
    _draw_box(
        p, 580, 96, 520, 74, QColor("#EEF2FF"), C_USB,
        "MÁY TÍNH / LAPTOP (HERMEX Studio)",
        "2 cổng USB-C Serial 115200 baud (1 cho Alice, 1 cho Bob)",
        C_USB, 2.2, 15, 12,
    )
    _draw_wire_with_hops(p, [(710, 170), (710, 202), (390, 202), (390, 240)], C_USB, 3.8, arrow_end=True, arrow_start=True)
    _draw_wire_with_hops(p, [(970, 170), (970, 202), (1290, 202), (1290, 240)], C_USB, 3.8, arrow_end=True, arrow_start=True)
    _draw_text(p, QRectF(412, 178, 280, 20), "Cáp USB-C (5V MCU + dữ liệu Serial)", 11.5, C_USB, bold=True)
    _draw_text(p, QRectF(988, 178, 280, 20), "Cáp USB-C (5V MCU + dữ liệu Serial)", 11.5, C_USB, bold=True)

    # Khung Tram Alice
    p.setPen(QPen(C_ALICE, 2.6))
    p.setBrush(QColor("#FFF9FA"))
    p.drawRect(QRectF(32, 240, 700, 678))
    p.fillRect(QRectF(32, 240, 700, 38), C_ALICE)
    _draw_text(p, QRectF(48, 245, 668, 28), "TRẠM ALICE · Hộp DTech DT-7009C #1 (Adapter 5V 2A)", 15, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    _draw_box(p, 58, 314, 166, 66, QColor("#FFEBEE"), C_RED_5V, "PSU-A", "Adapter 5V 2A", C_RED_5V)
    _draw_box(p, 58, 412, 166, 66, QColor("#FFEBEE"), C_RED_5V, "Jack DC J1", "5,5x2,1 mm", C_RED_5V)
    _draw_box(p, 58, 510, 166, 82, QColor("#FFEBEE"), C_RED_5V, "Cụm lọc", "C1A 1000µF\n|| C2A 104", C_RED_5V)
    _draw_box(p, 58, 650, 166, 76, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Alice", "MG996R (5°/18 ms)", C_SERVO_PWM)
    _draw_wire_with_hops(p, [(141, 380), (141, 412)], C_RED_5V, 3.8, arrow_end=True)
    _draw_wire_with_hops(p, [(141, 478), (141, 510)], C_RED_5V, 3.8, arrow_end=True)
    _draw_wire_with_hops(p, [(141, 592), (141, 650)], C_RED_5V, 3.8, arrow_end=True)

    _draw_box(p, 294, 466, 192, 270, QColor("#ECFDF5"), C_LS_CTRL, "", "", C_LS_CTRL, 2.4)
    _draw_text(p, QRectF(302, 480, 176, 46), "ESP32-C3 Alice\nSuper Mini", 15, C_LS_CTRL, bold=True)
    _draw_text(p, QRectF(302, 536, 176, 22), "5V [X] · 3V3 [X]", 11.5, C_RED_5V, bold=True, mono=True)
    _draw_text(p, QRectF(302, 578, 176, 22), "GPIO4 -> Servo PWM", 11.5, C_SERVO_PWM, bold=True, mono=True)
    _draw_text(p, QRectF(302, 616, 176, 22), "GPIO3 -> Laser PWM", 11.5, C_LS_CTRL, bold=True, mono=True)
    _draw_text(p, QRectF(302, 646, 176, 20), "LEDC 2500 Hz (8-bit)", 10.5, C_MUTED, mono=True)
    _draw_text(p, QRectF(302, 692, 176, 22), "GND -> Mass sao", 11.5, C_GND, bold=True, mono=True)
    _draw_wire_with_hops(p, [(390, 278), (390, 466)], C_USB, 3.2, dashed=True, halo=False)

    _draw_wire_with_hops(p, [(294, 688), (224, 688)], C_SERVO_PWM, 3.8, arrow_end=True)
    _draw_text(p, QRectF(226, 662, 66, 20), "R2A 220Ω", 10, C_SERVO_PWM, bold=True)

    _draw_wire_with_hops(p, [(224, 550), (266, 550), (266, 366), (534, 366)], C_RED_5V, 3.8, arrow_end=True)
    _draw_box(p, 534, 332, 172, 68, QColor("#FCE4EC"), C_LS_POS, f"R1 {HARDWARE_SPEC['r1_value']}", "Hạn dòng Laser", C_LS_POS)
    _draw_box(p, 534, 444, 172, 84, QColor("#FCE4EC"), C_LS_POS, f"Laser {HARDWARE_SPEC['laser_model']}", "650 nm · 5 mW\nDC 3-5V (< 40 mA)", C_LS_POS)
    _draw_box(p, 534, 578, 172, 88, QColor("#F3E5F5"), C_3V3, f"Q1 · {HARDWARE_SPEC['transistor_model']}", "NPN (E - B - C)\nB: R3 1k / R4 10k", C_3V3)
    _draw_wire_with_hops(p, [(620, 400), (620, 444)], C_LS_POS, 3.8, arrow_end=True)
    _draw_wire_with_hops(p, [(620, 528), (620, 578)], C_LS_NEG, 3.8, arrow_end=True)
    _draw_wire_with_hops(p, [(486, 626), (534, 626)], C_LS_CTRL, 3.8, arrow_end=True)
    _draw_text(p, QRectF(484, 600, 50, 18), "R3 1k", 10, C_LS_CTRL, bold=True)

    _draw_box(p, 118, 810, 524, 62, QColor("#ECEFF1"), C_GND, "MASS HÌNH SAO (GND ALICE)", "Tập trung tại cực (-) tụ C1A 1000µF", C_GND)
    _draw_wire_with_hops(p, [(141, 726), (141, 810)], C_GND, 3.8)
    _draw_wire_with_hops(p, [(390, 736), (390, 810)], C_GND, 3.8)
    _draw_wire_with_hops(p, [(620, 666), (620, 810)], C_GND, 3.8)

    # Kenh quang giua 2 hop
    _draw_wire_with_hops(p, [(706, 486), (974, 486)], C_RED_5V, 3.8, dashed=True, arrow_end=True, halo=False)
    _draw_box(p, 766, 434, 66, 104, QColor("#FFFFFF"), C_ALICE, "Phim\nAlice", "", C_ALICE, 2.2)
    _draw_box(p, 848, 434, 66, 104, QColor("#FFFFFF"), C_BOB, "Phim\nBob", "", C_BOB, 2.2)
    _draw_text(p, QRectF(746, 378, 188, 44), "KÊNH QUANG\nKHÔNG nối điện!", 12.5, C_RED_5V, bold=True)

    # Khung Tram Bob
    p.setPen(QPen(C_BOB, 2.6))
    p.setBrush(QColor("#F6F8FF"))
    p.drawRect(QRectF(948, 240, 700, 678))
    p.fillRect(QRectF(948, 240, 700, 38), C_BOB)
    _draw_text(p, QRectF(964, 245, 668, 28), "TRẠM BOB · Hộp DTech DT-7009C #2 (Adapter 5V 1A + 2000µF)", 15, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    _draw_box(p, 974, 434, 174, 104, QColor("#E1F5FE"), C_ADC, "Buồng tối\n+ LM393", "VCC · AO · GND\n(DO để trống)", C_ADC)
    _draw_box(p, 1194, 466, 192, 270, QColor("#ECFDF5"), C_LS_CTRL, "", "", C_LS_CTRL, 2.4)
    _draw_text(p, QRectF(1202, 480, 176, 46), "ESP32-C3 Bob\nSuper Mini", 15, C_LS_CTRL, bold=True)
    _draw_text(p, QRectF(1202, 536, 176, 22), "5V [X] · 3V3 -> LDR", 11.5, C_3V3, bold=True, mono=True)
    _draw_text(p, QRectF(1202, 578, 176, 22), "GPIO1 <- AO (ADC1_1)", 11.5, C_ADC, bold=True, mono=True)
    _draw_text(p, QRectF(1202, 616, 176, 22), "GPIO4 -> Servo PWM", 11.5, C_SERVO_PWM, bold=True, mono=True)
    _draw_text(p, QRectF(1202, 646, 176, 20), "ADC 12-bit (ADC_11db)", 10.5, C_MUTED, mono=True)
    _draw_text(p, QRectF(1202, 692, 176, 22), "GND -> Mass sao", 11.5, C_GND, bold=True, mono=True)
    _draw_wire_with_hops(p, [(1290, 278), (1290, 466)], C_USB, 3.2, dashed=True, halo=False)

    _draw_wire_with_hops(p, [(1194, 474), (1148, 474)], C_3V3, 3.8, arrow_end=True)
    _draw_wire_with_hops(p, [(1148, 512), (1194, 512)], C_ADC, 3.8, arrow_end=True)

    _draw_box(p, 1456, 314, 166, 66, QColor("#FFEBEE"), C_RED_5V, "PSU-B", "Adapter 5V 1A", C_RED_5V)
    _draw_box(p, 1456, 412, 166, 66, QColor("#FFEBEE"), C_RED_5V, "Jack DC J2", "5,5x2,1 mm", C_RED_5V)
    _draw_box(p, 1456, 510, 166, 82, QColor("#FFEBEE"), C_RED_5V, "Cụm lọc bù", "2x1000µF\n|| C2B 104", C_RED_5V)
    _draw_box(p, 1456, 650, 166, 76, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Bob", "MG996R (4°/20 ms)", C_SERVO_PWM)
    _draw_wire_with_hops(p, [(1539, 380), (1539, 412)], C_RED_5V, 3.8, arrow_end=True)
    _draw_wire_with_hops(p, [(1539, 478), (1539, 510)], C_RED_5V, 3.8, arrow_end=True)
    _draw_wire_with_hops(p, [(1539, 592), (1539, 650)], C_RED_5V, 3.8, arrow_end=True)
    _draw_wire_with_hops(p, [(1386, 688), (1456, 688)], C_SERVO_PWM, 3.8, arrow_end=True)
    _draw_text(p, QRectF(1388, 662, 66, 20), "R2B 220Ω", 10, C_SERVO_PWM, bold=True)

    _draw_box(p, 1038, 810, 524, 62, QColor("#ECEFF1"), C_GND, "MASS HÌNH SAO (GND BOB)", "Tập trung tại cực (-) cụm tụ C1B (2000µF)", C_GND)
    _draw_wire_with_hops(p, [(1061, 538), (1061, 810)], C_GND, 3.8)
    _draw_wire_with_hops(p, [(1290, 736), (1290, 810)], C_GND, 3.8)
    _draw_wire_with_hops(p, [(1539, 726), (1539, 810)], C_GND, 3.8)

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


def _render_alice(p: QPainter) -> None:
    _draw_sheet_header(
        p,
        "Hermex - Trạm Alice: sơ đồ đi dây theo nút mạch",
        f"Adapter 5V 2A · ESP32-C3 Super Mini chuẩn datasheet · Servo MG996R · Laser {HARDWARE_SPEC['laser_model']} + R1 {HARDWARE_SPEC['r1_value']} + NPN {HARDWARE_SPEC['transistor_model']} (E-B-C)",
        C_ALICE,
    )

    y_5v = 132.0
    y_gnd = 858.0
    _draw_wire_with_hops(p, [(94, y_5v), (1302, y_5v)], C_RED_5V, 5.2, halo=False)
    _draw_text(p, QRectF(104, y_5v - 26, 260, 22), "ALICE_5V (đỏ đậm)", 13, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_wire_with_hops(p, [(94, y_gnd), (1322, y_gnd)], C_GND, 5.2, halo=False)
    _draw_text(p, QRectF(560, y_gnd - 26, 360, 22), "ALICE_GND (đen - mass hình sao)", 13, C_GND, bold=True)

    # 1. Jack DC J1
    _draw_box(p, 44, 368, 100, 146, QColor("#FFEBEE"), C_RED_5V, "J1\nJack DC", "5,5x2,1 mm", C_RED_5V)
    _draw_wire_with_hops(p, [(94, 368), (94, y_5v)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, 94, y_5v, C_RED_5V)
    _draw_wire_with_hops(p, [(94, 514), (94, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, 94, y_gnd, C_GND)
    _draw_wire_with_hops(p, [(44, 441), (28, 441)], C_RED_5V, 2.4, halo=False)
    _draw_x_mark(p, 28, 441, 5.5)

    # 2. C1A 1000uF (diem sao)
    _draw_wire_with_hops(p, [(216, y_5v), (216, 434)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, 216, y_5v, C_RED_5V)
    _draw_electrolytic_cap(p, 216, 440, "C1A\n1000µF 16V")
    _draw_wire_with_hops(p, [(216, 452), (216, y_gnd)], C_GND, 3.8, halo=False)
    _draw_star_dot(p, 216, y_gnd)
    _draw_text(p, QRectF(140, y_gnd + 14, 152, 22), "ĐIỂM SAO tại (-) C1A", 11.5, C_GND, bold=True)

    # 3. C2A 104
    _draw_wire_with_hops(p, [(358, y_5v), (358, 435)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, 358, y_5v, C_RED_5V)
    _draw_ceramic_cap(p, 358, 440, "C2A 104\n(100nF)")
    _draw_wire_with_hops(p, [(358, 445), (358, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, 358, y_gnd, C_GND)

    # 4. ESP32-C3 Alice Super Mini (cot phai: 5V, GND, 3V3, GPIO4, GPIO3, 2, 1, 0)
    esp_pins = _draw_esp32c3_supermini_vertical(
        p, 470, 240, 176, 412,
        "ESP32-C3\nAlice\n(USB-C trên)",
        pin_colors={
            "GND": QColor("#94A3B8"),
            "GPIO4": C_SERVO_PWM,
            "GPIO3": C_LS_CTRL,
        },
        unused_pins=("5V", "3V3"),
    )

    gnd_pt = esp_pins["GND"]
    g4 = esp_pins["GPIO4"]
    g3 = esp_pins["GPIO3"]

    # Day GND tu cot phai ESP32 xuong bus mass sao (ve truoc de day tin hieu nhay cau cong qua)
    gnd_x = 688.0
    _draw_wire_with_hops(p, [(gnd_pt.x(), gnd_pt.y()), (gnd_x, gnd_pt.y()), (gnd_x, y_gnd)], C_GND, 3.6, halo=False)
    _draw_dot(p, gnd_x, y_gnd, C_GND)

    # 5. Servo Alice MG996R (phai ESP32 -> day GPIO4 di thang ngang cuc sach!)
    sv_x, sv_y, sv_w, sv_h = 874.0, 360.0, 152.0, 140.0
    sv_mid_y = g4.y()
    _draw_box(p, sv_x, sv_y, sv_w, sv_h, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Alice\nMG996R", "Xoay mềm\n5° / 18 ms", C_SERVO_PWM)
    # 5V Servo len bus ALICE_5V
    _draw_wire_with_hops(p, [(sv_x + 76, sv_y), (sv_x + 76, y_5v)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, sv_x + 76, y_5v, C_RED_5V)
    _draw_text(p, QRectF(sv_x + 82, sv_y - 26, 90, 20), "Đỏ (+5V)", 10.5, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    # GND Servo xuong bus ALICE_GND (khong ve hop kep - chi day ngang GPIO3 nhay cau cong)
    _draw_wire_with_hops(
        p, [(sv_x + 76, sv_y + sv_h), (sv_x + 76, y_gnd)], C_GND, 3.8, halo=False,
    )
    _draw_dot(p, sv_x + 76, y_gnd, C_GND)
    _draw_text(p, QRectF(sv_x + 84, sv_y + sv_h + 6, 90, 20), "Nâu (GND)", 10.5, C_GND, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # GPIO4 -> R2A 220 -> Servo PWM (co cau cong nhay qua day GND ESP32)
    _draw_wire_with_hops(
        p, [(g4.x(), g4.y()), (sv_x, g4.y())], C_SERVO_PWM, 3.8,
        arrow_end=True, hops=[(gnd_x, g4.y(), "h")],
    )
    _draw_resistor(p, 780, sv_mid_y, 70, 22, True, HARDWARE_SPEC["r2_bands"], "R2A 220Ω", "top")

    # 6. GPIO3 -> R4 10k keo GND + R3 1k -> Base (B) cua Q1 2N2222
    r4_x = 1076.0
    _draw_wire_with_hops(
        p, [(g3.x(), g3.y()), (1266, g3.y())], C_LS_CTRL, 3.8,
        hops=[(gnd_x, g3.y(), "h"), (sv_x + 76, g3.y(), "h")],
    )
    _draw_dot(p, r4_x, g3.y(), C_LS_CTRL)
    _draw_text(p, QRectF(726, g3.y() - 24, 150, 20), "ALICE_LS_CTRL", 10.5, C_LS_CTRL, bold=True)

    _draw_wire_with_hops(p, [(r4_x, g3.y()), (r4_x, 608)], C_LS_CTRL, 3.6, halo=False)
    _draw_resistor(p, r4_x, 646, 74, 22, False, HARDWARE_SPEC["r4_bands"], "R4 10kΩ\nkéo xuống GND", "right")
    _draw_wire_with_hops(p, [(r4_x, 684), (r4_x, y_gnd)], C_GND, 3.6, halo=False)
    _draw_dot(p, r4_x, y_gnd, C_GND)

    _draw_resistor(p, 1170, g3.y(), 70, 22, True, HARDWARE_SPEC["r3_bands"], "R3 1kΩ", "top")
    _draw_wire_with_hops(p, [(1205, g3.y()), (1266, g3.y())], C_Q1_BASE, 4.0, halo=False)

    # 7. Transistor NPN Q1 2N2222 (E-B-C)
    qx, qy = 1302.0, g3.y()
    _b_pt, c_pt, e_pt = _draw_npn_2n2222_symbol(p, qx, qy)
    _draw_text(p, QRectF(qx - 118, qy + 38, 120, 34), f"Q1 · {HARDWARE_SPEC['transistor_model']}\n(E - B - C)", 11, C_3V3, bold=True)

    # E -> GND
    _draw_wire_with_hops(p, [(e_pt.x(), e_pt.y()), (e_pt.x(), y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, e_pt.x(), y_gnd, C_GND)

    # 8. Nhanh Laser: 5V -> R1 10 Ohm -> MXD1230 -> Collector (C) Q1
    lx = c_pt.x()
    _draw_wire_with_hops(p, [(lx, y_5v), (lx, 178)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, lx, y_5v, C_RED_5V)
    _draw_resistor(p, lx, 214, 72, 24, False, HARDWARE_SPEC["r1_bands"], f"R1 {HARDWARE_SPEC['r1_value']}\n(Nâu-Đen-Đen-Vàng)", "right")
    _draw_wire_with_hops(p, [(lx, 250), (lx, 290)], C_LS_POS, 3.8, halo=False)
    _draw_box(p, lx - 72, 290, 144, 108, QColor("#FCE4EC"), C_LS_POS, f"LASER\n{HARDWARE_SPEC['laser_model']}", "650 nm · 5 mW\nDC 3-5V <40mA", C_LS_POS, 2.2)
    _draw_text(p, QRectF(lx + 8, 266, 72, 18), "Đỏ (+)", 10.5, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(lx + 8, 402, 72, 18), "Đen (-)", 10.5, C_GND, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_wire_with_hops(p, [(lx, 398), (lx, c_pt.y())], C_LS_NEG, 3.8, halo=False)

    # 9. The nhan dien 2N2222 + the an toan ben phai
    _draw_to92_2n2222_card(p, 1438, 456, 214, 268)
    _draw_box(p, 1438, 740, 214, 134, QColor("#FFF9DB"), C_NAVY, "", "", C_NAVY, 1.8)
    _draw_text(
        p, QRectF(1450, 750, 190, 114),
        "LƯU Ý AN TOÀN:\n"
        "• Quấn băng keo điện kín vỏ nhôm\n"
        "  MXD1230 (vỏ nối cực +).\n"
        "• KHÔNG hàn tụ song song Laser.\n"
        "• Kéo dây GND Servo riêng về\n"
        "  cực (-) tụ C1A.",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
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

    y_5v = 132.0
    y_gnd = 858.0
    _draw_wire_with_hops(p, [(94, y_5v), (1046, y_5v)], C_RED_5V, 5.2, halo=False)
    _draw_text(p, QRectF(104, y_5v - 26, 260, 22), "BOB_5V (đỏ đậm)", 13, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_wire_with_hops(p, [(94, y_gnd), (1446, y_gnd)], C_GND, 5.2, halo=False)
    _draw_text(p, QRectF(620, y_gnd - 26, 360, 22), "BOB_GND (đen - mass hình sao)", 13, C_GND, bold=True)

    # 1. Jack DC J2
    _draw_box(p, 44, 368, 100, 146, QColor("#FFEBEE"), C_RED_5V, "J2\nJack DC", "5,5x2,1 mm", C_RED_5V)
    _draw_wire_with_hops(p, [(94, 368), (94, y_5v)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, 94, y_5v, C_RED_5V)
    _draw_wire_with_hops(p, [(94, 514), (94, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, 94, y_gnd, C_GND)
    _draw_wire_with_hops(p, [(44, 441), (28, 441)], C_RED_5V, 2.4, halo=False)
    _draw_x_mark(p, 28, 441, 5.5)

    # 2. Cum tu 2000uF (2x1000uF)
    _draw_wire_with_hops(p, [(212, y_5v), (212, 434)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, 212, y_5v, C_RED_5V)
    _draw_electrolytic_cap(p, 212, 440, "C1B_1\n1000µF")
    _draw_wire_with_hops(p, [(212, 452), (212, y_gnd)], C_GND, 3.8, halo=False)
    _draw_star_dot(p, 212, y_gnd)

    _draw_wire_with_hops(p, [(346, y_5v), (346, 434)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, 346, y_5v, C_RED_5V)
    _draw_electrolytic_cap(p, 346, 440, "C1B_2\n1000µF")
    _draw_wire_with_hops(p, [(346, 452), (346, y_gnd)], C_GND, 3.8, halo=False)
    _draw_star_dot(p, 346, y_gnd)
    _draw_text(p, QRectF(170, y_gnd + 14, 216, 22), "ĐIỂM SAO tại (-) cụm C1B (2000µF)", 11.5, C_GND, bold=True)

    # 3. C2B 104
    _draw_wire_with_hops(p, [(482, y_5v), (482, 435)], C_RED_5V, 3.8, halo=False)
    _draw_dot(p, 482, y_5v, C_RED_5V)
    _draw_ceramic_cap(p, 482, 440, "C2B 104\n(100nF)")
    _draw_wire_with_hops(p, [(482, 445), (482, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, 482, y_gnd, C_GND)

    # 4. ESP32-C3 Bob Super Mini
    esp_pins = _draw_esp32c3_supermini_vertical(
        p, 594, 240, 176, 412,
        "ESP32-C3\nBob\n(USB-C trên)",
        pin_colors={
            "GND": QColor("#94A3B8"),
            "3V3": C_3V3,
            "GPIO4": C_SERVO_PWM,
            "GPIO1": C_ADC,
        },
        unused_pins=("5V",),
    )

    gnd_pt = esp_pins["GND"]
    p3v3 = esp_pins["3V3"]
    g4 = esp_pins["GPIO4"]
    g1 = esp_pins["GPIO1"]

    # GND ESP32 xuong mass sao
    gnd_x = 812.0
    _draw_wire_with_hops(p, [(gnd_pt.x(), gnd_pt.y()), (gnd_x, gnd_pt.y()), (gnd_x, y_gnd)], C_GND, 3.6, halo=False)
    _draw_dot(p, gnd_x, y_gnd, C_GND)

    # 5. Servo Bob MG996R
    sv_x, sv_y, sv_w, sv_h = 970.0, 360.0, 152.0, 140.0
    _draw_box(p, sv_x, sv_y, sv_w, sv_h, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Bob\nMG996R", "Xoay mềm\n4° / 20 ms", C_SERVO_PWM)

    # 3V3 di vong LEN TREN Servo Bob -> LM393 VCC + C4B 104
    y_3v3 = 216.0
    lm_x, lm_y, lm_w, lm_h = 1230.0, 360.0, 150.0, 212.0
    _draw_wire_with_hops(
        p,
        [(p3v3.x(), p3v3.y()), (846, p3v3.y()), (846, y_3v3), (1305, y_3v3), (1305, lm_y)],
        C_3V3, 3.8, hops=[(gnd_x, p3v3.y(), "h"), (sv_x + 76, y_3v3, "h")],
    )
    _draw_dot(p, 1305, y_3v3, C_3V3)
    _draw_text(p, QRectF(860, y_3v3 - 24, 210, 20), "BOB_3V3 (cấp LM393)", 11, C_3V3, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    # C4B 104 song song VCC - GND ngay sat LM393
    _draw_wire_with_hops(p, [(1305, y_3v3), (1446, y_3v3), (1446, 650)], C_3V3, 3.2, halo=False)
    _draw_ceramic_cap(p, 1446, 656, "C4B 104\nVCC-GND", side="left")
    _draw_wire_with_hops(p, [(1446, 661), (1446, y_gnd)], C_GND, 3.2, halo=False)
    _draw_dot(p, 1446, y_gnd, C_GND)

    # 5V Servo len bus BOB_5V (khong ve hop kep - chi day ngang 3V3 nhay cau cong)
    _draw_wire_with_hops(
        p, [(sv_x + 76, sv_y), (sv_x + 76, y_5v)], C_RED_5V, 3.8, halo=False,
    )
    _draw_dot(p, sv_x + 76, y_5v, C_RED_5V)
    _draw_text(p, QRectF(sv_x + 84, sv_y - 26, 90, 20), "Đỏ (+5V)", 10.5, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # GND Servo xuong bus BOB_GND (chi day ngang GPIO1 nhay cau cong)
    _draw_wire_with_hops(
        p, [(sv_x + 76, sv_y + sv_h), (sv_x + 76, y_gnd)], C_GND, 3.8, halo=False,
    )
    _draw_dot(p, sv_x + 76, y_gnd, C_GND)
    _draw_text(p, QRectF(sv_x + 84, sv_y + sv_h + 6, 90, 20), "Nâu (GND)", 10.5, C_GND, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # GPIO4 -> R2B 220 -> Servo Bob PWM
    _draw_wire_with_hops(
        p, [(g4.x(), g4.y()), (sv_x, g4.y())], C_SERVO_PWM, 3.8,
        arrow_end=True, hops=[(gnd_x, g4.y(), "h")],
    )
    _draw_resistor(p, 886, g4.y(), 70, 22, True, HARDWARE_SPEC["r2_bands"], "R2B 220Ω", "top")

    # 6. Module LM393 (VCC tren, AO trai, DO phai [X], GND duoi)
    _draw_box(p, lm_x, lm_y, lm_w, lm_h, QColor("#E1F5FE"), C_ADC, "Module LDR\nLM393", "4 chân:\nVCC · GND\nDO [X] · AO", C_ADC, 2.2)
    _draw_text(p, QRectF(lm_x + 50, lm_y + 4, 50, 16), "VCC", 10, C_3V3, bold=True)
    _draw_text(p, QRectF(lm_x + 50, lm_y + lm_h - 20, 50, 16), "GND", 10, C_GND, bold=True)
    _draw_text(p, QRectF(lm_x + 6, lm_y + 150, 32, 16), "AO", 10, C_ADC, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(lm_x + lm_w - 38, lm_y + 82, 32, 16), "DO", 10, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    _draw_wire_with_hops(p, [(lm_x + lm_w, lm_y + 90), (lm_x + lm_w + 22, lm_y + 90)], C_RED_5V, 2.4, halo=False)
    _draw_x_mark(p, lm_x + lm_w + 22, lm_y + 90, 5.5)

    # LM393 GND -> bus BOB_GND
    _draw_wire_with_hops(p, [(lm_x + 75, lm_y + lm_h), (lm_x + 75, y_gnd)], C_GND, 3.8, halo=False)
    _draw_dot(p, lm_x + 75, y_gnd, C_GND)

    # AO -> GPIO1 + C3B 104 song song xuong GND
    c3b_x = 1172.0
    _draw_wire_with_hops(
        p, [(lm_x, g1.y()), (g1.x(), g1.y())], C_ADC, 3.8,
        arrow_end=True, hops=[(sv_x + 76, g1.y(), "h"), (gnd_x, g1.y(), "h")],
    )
    _draw_dot(p, c3b_x, g1.y(), C_ADC)
    _draw_wire_with_hops(p, [(c3b_x, g1.y()), (c3b_x, 650)], C_ADC, 3.2, halo=False)
    _draw_ceramic_cap(p, c3b_x, 656, "C3B 104\nAO-GND", side="right")
    _draw_wire_with_hops(p, [(c3b_x, 661), (c3b_x, y_gnd)], C_GND, 3.2, halo=False)
    _draw_dot(p, c3b_x, y_gnd, C_GND)
    _draw_text(p, QRectF(836, g1.y() - 24, 150, 20), "BOB_ADC (GPIO1)", 10.5, C_ADC, bold=True)

    # 7. The luu y an toan nguon 5V 1A (tach rieng ben phai, khong che day nao!)
    _draw_box(p, 1482, 216, 174, 340, QColor("#FFF9DB"), C_NAVY, "", "", C_NAVY, 1.8)
    _draw_text(
        p, QRectF(1494, 228, 150, 316),
        "LƯU Ý NGUỒN 1A:\n\n"
        "• 2 tụ 1000µF song\n"
        "  song = 2000µF.\n\n"
        "• Nếu adapter 1A\n"
        "  kêu 'tích... tích...':\n"
        "  cắt bớt C1B_2.\n\n"
        "• Xoay mềm 4°/20ms\n"
        "  & tự detach 2,5s.\n\n"
        "• C3B mắc song song\n"
        "  AO-GND (bọc co\n"
        "  nhiệt né chân DO).",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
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


def _render_solder(p: QPainter) -> None:
    _draw_sheet_header(
        p,
        "Hermex - Chân chuẩn ESP32-C3 Super Mini & Bố trí hàn board đục lỗ",
        f"Đối chiếu đúng mặt linh kiện (USB-C ở trên, ăng-ten đỏ ở dưới) · Transistor Q1 = {HARDWARE_SPEC['transistor_model']} (E-B-C) · R1 = {HARDWARE_SPEC['r1_value']}",
        C_LS_CTRL,
    )

    # Panel TRAI: Datasheet mau sac giong anh chuan cua nguoi dung
    p.setPen(QPen(C_BORDER, 2.0))
    p.setBrush(C_PANEL)
    p.drawRect(QRectF(28, 96, 700, 824))
    _draw_text(p, QRectF(42, 108, 672, 26), "1. DATASHEET CHÂN ESP32-C3 SUPER MINI (16 CHÂN)", 15, C_NAVY, bold=True)

    _draw_esp32c3_supermini_vertical(
        p, 272, 158, 212, 474,
        "ESP32-C3\nSuper Mini\n(Chuẩn)",
        pin_colors={
            "GND": QColor("#94A3B8"),
            "3V3": C_3V3,
            "GPIO4": C_SERVO_PWM,
            "GPIO3": C_LS_CTRL,
            "GPIO1": C_ADC,
        },
        unused_pins=("5V",),
        show_badges=True,
    )

    _draw_box(p, 48, 658, 660, 240, QColor("#FFFFFF"), C_NAVY, "", "", C_NAVY, 1.6)
    _draw_text(
        p, QRectF(64, 670, 628, 218),
        "CHÂN ĐANG DÙNG TRONG HERMEX (đọc đúng chữ in lụa trên bo thật):\n"
        "• [5V]  (phải #1) : ĐỂ TRỐNG cả Alice & Bob (ESP32 lấy nguồn từ USB-C).\n"
        "• [GND] (phải #2) : Nối mass hình sao về cực (-) tụ 1000µF của trạm đó.\n"
        "• [3V3] (phải #3) : Alice ĐỂ TRỐNG · Bob cấp VCC cho LM393 (+ tụ C4B 104).\n"
        "• [GPIO4] (ADC1_4): Servo MG996R PWM qua trở 220Ω (R2A / R2B).\n"
        "• [GPIO3] (ADC1_3): Alice điều khiển Laser MXD1230 qua R3 1kΩ + R4 10kΩ + 2N2222 (E-B-C).\n"
        "• [GPIO1] (ADC1_1): Bob đọc chân AO của module LM393 (+ tụ C3B 104 song song GND).\n"
        "• Hàng trái (5,6,7,8,9,10,20,21): để trống hoàn toàn (không nối nhầm BOOT GPIO9!).",
        12, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    # Panel PHAI TREN: Board duc lo Alice co day & moi han that
    p.setPen(QPen(C_ALICE, 2.2))
    p.setBrush(QColor("#FFF9FA"))
    p.drawRect(QRectF(750, 96, 902, 404))
    p.fillRect(QRectF(750, 96, 902, 34), C_ALICE)
    _draw_text(p, QRectF(764, 100, 874, 26), "2. BOARD ĐỤC LỖ TRẠM ALICE (~38x30 mm · 5V 2A · R1 10Ω · Q1 2N2222 E-B-C)", 13.5, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    p.setPen(QPen(QColor("#14532D"), 1.8))
    p.setBrush(QColor("#1E6B3A"))
    p.drawRect(QRectF(772, 148, 560, 268))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#86EFAC"))
    for gx in range(790, 1320, 22):
        for gy in range(166, 404, 22):
            p.drawEllipse(QPointF(gx, gy), 2.1, 2.1)

    # Bus 5V & GND tren board Alice
    _draw_wire_with_hops(p, [(792, 232), (1296, 232)], C_RED_5V, 5.0, halo=False)
    _draw_wire_with_hops(p, [(792, 276), (1296, 276)], C_GND, 5.0, halo=False)
    _draw_pill_tag(p, 818, 218, "BUS 5V", C_RED_5V, w=58, h=17, size=9)
    _draw_pill_tag(p, 810, 294, "BUS GND", C_GND, w=54, h=17, size=8.5)

    _draw_box(p, 782, 162, 62, 50, QColor("#262B33"), QColor("#FFFFFF"), "J1\n5V 2A", "", QColor("#FFFFFF"), 1.5, 11)
    _draw_box(p, 862, 162, 70, 50, QColor("#1D4ED8"), QColor("#FFFFFF"), "C1A\n1000µF", "", QColor("#FFFFFF"), 1.5, 11)
    _draw_box(p, 948, 166, 48, 42, QColor("#F59E0B"), C_NAVY, "104\nC2A", "", C_NAVY, 1.5, 10.5)
    _draw_resistor(p, 1086, 184, 72, 20, True, HARDWARE_SPEC["r1_bands"], f"R1 {HARDWARE_SPEC['r1_value']} -> Laser (+)", "bottom", QColor("#FFFFFF"))
    _draw_wire_with_hops(p, [(1050, 184), (1034, 184), (1034, 232)], C_RED_5V, 3.0, halo=False)
    _draw_solder_pad(p, 1034, 232, 4.5)
    _draw_wire_with_hops(p, [(897, 212), (897, 232)], C_RED_5V, 3.0, halo=False)
    _draw_solder_pad(p, 897, 232, 4.5)
    _draw_wire_with_hops(p, [(918, 212), (918, 276)], C_GND, 3.0, hops=[(918, 232, "v")])
    _draw_solder_pad(p, 918, 276, 4.5)

    # ESP32-C3 nam ngang o day board Alice (USB-C ben trai -> hang tren: 5V, GND, 3V3, 4, 3, 2, 1, 0)
    _draw_box(p, 792, 344, 266, 56, QColor("#141926"), QColor("#E2E8F0"), "ESP32-C3 Alice (USB-C trái)", "", QColor("#FFD43B"), 1.6, 11)
    alice_row = [("5V", 810), ("GND", 842), ("3V3", 874), ("4", 906), ("3", 938), ("2", 970), ("1", 1002), ("0", 1034)]
    for lbl, px in alice_row:
        _draw_dot(p, px, 344, QColor("#EAB308"), 4.2)
        _draw_text(p, QRectF(px - 14, 349, 28, 14), lbl, 9, QColor("#FFFFFF"), bold=True, mono=True)
    _draw_x_mark(p, 810, 326, 4.8)
    _draw_x_mark(p, 874, 326, 4.8)
    _draw_wire_with_hops(p, [(842, 344), (842, 276)], C_GND, 3.0, halo=False)
    _draw_solder_pad(p, 842, 276, 4.5)
    _draw_resistor(p, 906, 310, 34, 16, False, HARDWARE_SPEC["r2_bands"], "R2A\n220Ω", "left", QColor("#FFFFFF"))
    _draw_wire_with_hops(p, [(906, 327), (906, 344)], C_SERVO_PWM, 2.8, halo=False)
    _draw_wire_with_hops(p, [(938, 344), (938, 320), (1126, 320)], C_LS_CTRL, 3.0, halo=False)
    _draw_resistor(p, 1152, 320, 52, 16, True, HARDWARE_SPEC["r3_bands"], "R3 1kΩ", "bottom", QColor("#FFFFFF"))
    _draw_resistor(p, 1084, 298, 40, 14, False, HARDWARE_SPEC["r4_bands"], "R4 10k", "left", QColor("#FFFFFF"))
    _draw_wire_with_hops(p, [(1084, 278), (1084, 276)], C_GND, 2.5, halo=False)

    # 2N2222 (E-B-C) ben phai board Alice
    _draw_box(p, 1200, 308, 112, 54, QColor("#111827"), QColor("#FACC15"), "Q1 · 2N2222\nE - B - C", "", QColor("#FACC15"), 1.6, 11)
    _draw_wire_with_hops(p, [(1218, 308), (1218, 276)], C_GND, 3.2, halo=False)
    _draw_solder_pad(p, 1218, 276, 4.5)
    _draw_wire_with_hops(p, [(1178, 320), (1256, 320), (1256, 308)], C_Q1_BASE, 3.0, halo=False)
    _draw_wire_with_hops(p, [(1294, 308), (1294, 184), (1122, 184)], C_LS_NEG, 2.6, dashed=True, halo=False)
    _draw_text(p, QRectF(1204, 366, 112, 34), "E->GND · B->R3\nC->dây đen Laser", 9.5, QColor("#FFFFFF"), bold=True)

    _draw_box(p, 1348, 148, 286, 268, QColor("#FFFFFF"), C_ALICE, "", "", C_ALICE, 1.6)
    _draw_text(
        p, QRectF(1362, 160, 258, 244),
        "TEST RIÊNG LASER ALICE TRƯỚC:\n\n"
        "• Để hở chân GPIO4 (chưa gắn Servo).\n"
        "• Nhớ nối chung GND ESP32 về (-)\n"
        "  tụ C1A 1000µF.\n"
        "• Kiểm tra 2N2222 đúng E-B-C:\n"
        "  Trái E (GND) · Giữa B (R3 1kΩ)\n"
        "  Phải C (dây Đen Laser).\n"
        "• Cắm 5V 2A trước (chưa cắm USB):\n"
        "  Laser PHẢI TẮT hoàn toàn.\n"
        "• Cắm USB -> chạy:\n"
        "  py -3.14 scripts/test_board_bench.py\n"
        "  --role alice",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )
    _draw_text(
        p, QRectF(772, 428, 860, 56),
        "Mẹo lắp hộp DT-7009C: Bẻ nằm ngang tụ C1A sát mặt board (cao < 14 mm), lót 2 lớp băng keo điện đáy vỏ sắt & 1 lớp dưới mặt hàn. "
        "Chụp zoom 3x-5x soi không có cầu thiếc chạm giữa bus 5V và GND trước khi cấp nguồn.",
        11.5, C_MUTED, wrap=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    # Panel PHAI DUOI: Board duc lo Bob
    p.setPen(QPen(C_BOB, 2.2))
    p.setBrush(QColor("#F6F8FF"))
    p.drawRect(QRectF(750, 518, 902, 402))
    p.fillRect(QRectF(750, 518, 902, 34), C_BOB)
    _draw_text(p, QRectF(764, 522, 874, 26), "3. BOARD ĐỤC LỖ TRẠM BOB (~38x30 mm · 5V 1A + 2000µF · LM393 3V3)", 13.5, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    p.setPen(QPen(QColor("#14532D"), 1.8))
    p.setBrush(QColor("#1E6B3A"))
    p.drawRect(QRectF(772, 570, 560, 268))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#86EFAC"))
    for gx in range(790, 1320, 22):
        for gy in range(588, 826, 22):
            p.drawEllipse(QPointF(gx, gy), 2.1, 2.1)

    _draw_wire_with_hops(p, [(792, 654), (1180, 654)], C_RED_5V, 5.0, halo=False)
    _draw_wire_with_hops(p, [(792, 698), (1296, 698)], C_GND, 5.0, halo=False)
    _draw_pill_tag(p, 818, 640, "BUS 5V", C_RED_5V, w=58, h=17, size=9)
    _draw_pill_tag(p, 810, 716, "BUS GND", C_GND, w=54, h=17, size=8.5)

    _draw_box(p, 782, 584, 62, 50, QColor("#262B33"), QColor("#FFFFFF"), "J2\n5V 1A", "", QColor("#FFFFFF"), 1.5, 11)
    _draw_box(p, 862, 584, 70, 50, QColor("#1D4ED8"), QColor("#FFFFFF"), "C1B_1\n1000µF", "", QColor("#FFFFFF"), 1.5, 11)
    _draw_box(p, 946, 584, 70, 50, QColor("#1D4ED8"), QColor("#FFFFFF"), "C1B_2\n1000µF", "", QColor("#FFFFFF"), 1.5, 11)
    _draw_box(p, 1034, 588, 48, 42, QColor("#F59E0B"), C_NAVY, "104\nC2B", "", C_NAVY, 1.5, 10.5)
    _draw_box(p, 1188, 584, 126, 64, QColor("#1D4ED8"), QColor("#FFFFFF"), "LM393\nVCC·GND·DO[X]·AO", "", QColor("#FFFFFF"), 1.5, 10.5)

    _draw_box(p, 792, 766, 266, 56, QColor("#141926"), QColor("#E2E8F0"), "ESP32-C3 Bob (USB-C trái)", "", QColor("#FFD43B"), 1.6, 11)
    for lbl, px in alice_row:
        _draw_dot(p, px, 766, QColor("#EAB308"), 4.2)
        _draw_text(p, QRectF(px - 14, 771, 28, 14), lbl, 9, QColor("#FFFFFF"), bold=True, mono=True)
    _draw_x_mark(p, 810, 748, 4.8)
    _draw_wire_with_hops(p, [(842, 766), (842, 698)], C_GND, 3.0, halo=False)
    _draw_solder_pad(p, 842, 698, 4.5)
    _draw_wire_with_hops(p, [(874, 766), (874, 734), (1210, 734), (1210, 648)], C_3V3, 2.8, halo=False)
    _draw_resistor(p, 906, 732, 34, 16, False, HARDWARE_SPEC["r2_bands"], "R2B\n220Ω", "right", QColor("#FFFFFF"))
    _draw_wire_with_hops(p, [(1002, 766), (1002, 720), (1292, 720), (1292, 648)], C_ADC, 2.8, halo=False)
    _draw_box(p, 1126, 668, 44, 34, QColor("#F59E0B"), C_NAVY, "104\nC3B", "", C_NAVY, 1.4, 9)
    _draw_box(p, 1188, 668, 44, 34, QColor("#F59E0B"), C_NAVY, "104\nC4B", "", C_NAVY, 1.4, 9)

    _draw_box(p, 1348, 570, 286, 268, QColor("#FFFFFF"), C_BOB, "", "", C_BOB, 1.6)
    _draw_text(
        p, QRectF(1362, 582, 258, 244),
        "KIỂM TRA TRẠM BOB SAU KHI HÀN:\n\n"
        "• C4B 104 nối song song VCC-GND\n"
        "  ngay sát bo LM393.\n"
        "• C3B 104 nối song song AO-GND\n"
        "  (lồng ống co nhiệt né chân DO).\n"
        "• Cấp 5V 1A + 2000µF: không kêu\n"
        "  'tích... tích...'.\n"
        "• Firmware v2.0 xoay mềm 4°/20 ms.\n"
        "• Chạy tự kiểm tra:\n"
        "  py -3.14 scripts/test_board_bench.py\n"
        "  --role bob --selftest",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )
    _draw_text(
        p, QRectF(772, 850, 860, 56),
        "Khi đặt ESP32-C3 nằm ngang (USB-C bên trái, ăng-ten đỏ bên phải): hàng trên trái -> phải là 5V, GND, 3V3, 4, 3, 2, 1, 0; "
        "hàng dưới trái -> phải là 5, 6, 7, 8, 9, 10, 20, 21.",
        11.5, C_MUTED, wrap=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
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
        "Cầu cong = dây bắc ngang KHÔNG nối · Chấm bạc = điểm hàn nối · Kiểm tra cực tụ 1000µF (vạch trắng = GND) và chân 2N2222 (E-B-C).",
    )


def render_schematic_pixmap(key: str, scale: float = 1.0) -> QPixmap:
    """Ve so do vector thanh QPixmap do phan giai cao, sac net o moi muc zoom."""
    eff = max(0.5, min(2.5, float(scale)))
    pm = QPixmap(int(CANVAS_W * eff), int(CANVAS_H * eff))
    pm.fill(C_BG)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    p.scale(eff, eff)

    if key == "block":
        _render_block(p)
    elif key == "alice":
        _render_alice(p)
    elif key == "bob":
        _render_bob(p)
    else:
        _render_solder(p)

    p.end()
    return pm
