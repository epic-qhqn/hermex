"""So do mach dien tu vector PyQt6 (Single Source of Truth) cho HERMEX.

Chuan hoa theo datasheet vat ly ESP32-C3 Super Mini:
- Cot TRAI (tren -> duoi, USB-C o tren, ang-ten do o duoi):
  GPIO5, GPIO6, GPIO7, GPIO8 (LED), GPIO9 (BOOT), GPIO10, GPIO20 (RX), GPIO21 (TX)
- Cot PHAI (tren -> duoi):
  5V, GND, 3V3, GPIO4 (ADC1_4), GPIO3 (ADC1_3), GPIO2 (ADC1_2), GPIO1 (ADC1_1), GPIO0 (ADC1_0)
- Laser Alice: MXD1230 (650 nm, 5 mW, DC 3-5V, < 40 mA) qua NPN 2SC1815 + tro han dong R1 = 10 Ohm.
"""
from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap, QPolygonF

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
        "Hai trạm độc lập trong hộp DT-7009C, không nối điện giữa Alice và Bob.",
    ),
    (
        "alice",
        "Đi dây Trạm Alice",
        f"5V 2A · Servo GPIO4 (R2A 220Ω) · Laser {HARDWARE_SPEC['laser_model']} qua 2SC1815 (GPIO3, R3 1kΩ, R4 10kΩ, R1 {HARDWARE_SPEC['r1_value']}).",
    ),
    (
        "bob",
        "Đi dây Trạm Bob",
        "5V 1A + 2000µF · Servo GPIO4 (R2B 220Ω, 4°/20 ms) · LM393 (3V3 + AO -> GPIO1 + C3B/C4B 104).",
    ),
    (
        "solder",
        "Chân ESP32-C3 & Hàn mạch",
        "Đối chiếu đúng datasheet ESP32-C3 Super Mini (16 chân) và bố trí hàn board đục lỗ.",
    ),
]

CANVAS_W = 1480
CANVAS_H = 900

# Bang mau chuan ky thuat
C_BG = QColor("#FFFFFF")
C_PANEL = QColor("#F4F6FB")
C_NAVY = QColor("#080B33")
C_INK = QColor("#151A36")
C_MUTED = QColor("#4A5578")
C_RED_5V = QColor("#C62828")
C_GND = QColor("#161922")
C_SERVO_PWM = QColor("#E65100")
C_LS_CTRL = QColor("#2E7D32")
C_Q1_BASE = QColor("#C98B00")
C_LS_POS = QColor("#C2185B")
C_LS_NEG = QColor("#546E7A")
C_3V3 = QColor("#6A1B9A")
C_ADC = QColor("#0277BD")
C_USB = QColor("#1F2FBF")
C_ALICE = QColor("#B00E37")
C_BOB = QColor("#1F2FBF")
C_SAFE = QColor("#00A87E")


def build_bom_html() -> str:
    """Tao bang BOM & Quy tac han truc tiep tu HARDWARE_SPEC (0 dau gach dai)."""
    r1_val = HARDWARE_SPEC["r1_value"]
    r1_band = HARDWARE_SPEC["r1_band_text"]
    laser_model = HARDWARE_SPEC["laser_model"]
    laser_spec = HARDWARE_SPEC["laser_spec"]
    return f"""
<style>
  body {{ font-family: 'Be Vietnam Pro', 'Segoe UI', sans-serif; font-size: 12.5px; color: #080B33; }}
  h3 {{ color: #B00E37; margin: 12px 0 6px; border-bottom: 2px solid #080B33; padding-bottom: 3px; }}
  table {{ border-collapse: collapse; width: 100%; margin-bottom: 10px; }}
  th, td {{ border: 1.5px solid #080B33; padding: 5px 8px; text-align: left; }}
  th {{ background: #080B33; color: #FFD43B; }}
  .warn {{ background: #FFF9DB; border: 2px solid #080B33; border-left: 6px solid #B00E37; padding: 8px 10px; margin: 8px 0; }}
  .tip {{ background: #EEF2FF; border: 2px solid #080B33; border-left: 6px solid #1F2FBF; padding: 8px 10px; margin: 8px 0; }}
</style>
<div class="warn">
  <b>3 QUY TẮC BẮT BUỘC AN TOÀN &amp; ĐO CHUẨN:</b><br>
  1. <b>Chân 5V trên cả 2 ESP32-C3 (và 3V3 trên Alice) ĐỂ TRỐNG TUYỆT ĐỐI</b> - nguồn công suất Servo/Laser lấy từ Jack DC qua mass hình sao tại cực (-) tụ 1000µF.<br>
  2. <b>Nhận đúng chân 2SC1815 (mặt chữ vào mắt, chân xuống):</b> Trái = <b>E</b> (GND) · Giữa = <b>C</b> (dây đen Laser) · Phải = <b>B</b> (qua R3 1kΩ tới GPIO3).<br>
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
  <tr><td><b>SV-A, SV-B</b></td><td>Servo MG996R</td><td>2</td><td>Đỏ = +5V, Nâu = GND, Cam = PWM qua R2A/R2B 220Ω</td></tr>
  <tr><td><b>LASER</b></td><td>Module Laser đỏ {laser_model} ({laser_spec})</td><td>1</td><td>Vỏ nhôm nối (+), quấn băng keo điện; Đỏ qua <b>R1 {r1_val}</b>; Đen qua chân C của 2SC1815</td></tr>
  <tr><td><b>Q1</b></td><td>Transistor NPN 2SC1815 (TO-92)</td><td>1</td><td>Thứ tự E - C - B; kích từ GPIO3 qua R3 1kΩ (+ R4 10kΩ kéo GND)</td></tr>
  <tr><td><b>LDR</b></td><td>Module quang trở 4 chân LM393</td><td>1</td><td>VCC -&gt; 3V3 ESP32 Bob (C4B 104 lọc); AO -&gt; GPIO1 (C3B 104 lọc); DO để trống</td></tr>
</table>
<h3>B. Tụ điện &amp; Điện trở bảo vệ</h3>
<table>
  <tr><th>Ký hiệu</th><th>Giá trị</th><th>Vị trí</th><th>Mã màu / Cách nhận diện</th></tr>
  <tr><td><b>C1A, C1B_1, C1B_2</b></td><td>1000µF 16V (Bob ghép = 2000µF)</td><td>Alice (1) · Bob (2)</td><td>Chân có vạch trắng (-) nối về Mass hình sao GND</td></tr>
  <tr><td><b>C2A, C2B, C3B, C4B</b></td><td>Tụ gốm 104 (100nF)</td><td>Alice (1) · Bob (3)</td><td>Không phân cực; lọc nhiễu motor &amp; đường 3V3/AO của LM393</td></tr>
  <tr><td><b>R1</b></td><td><b>{r1_val} (1/4W)</b></td><td>Alice (hạn dòng Laser {laser_model})</td><td><b>{r1_band}</b> (giữ sụt áp thấp cho dải DC 3-5V)</td></tr>
  <tr><td><b>R2A, R2B</b></td><td>220Ω (1/4W)</td><td>Alice &amp; Bob (PWM Servo)</td><td>Đỏ - Đỏ - Nâu - Nhũ vàng</td></tr>
  <tr><td><b>R3 / R4</b></td><td>1kΩ / 10kΩ (1/4W)</td><td>Alice (Base / Pull-down C1815)</td><td>R3: Nâu-Đen-Đỏ-Vàng | R4: Nâu-Đen-Cam-Vàng</td></tr>
</table>
<h3>C. Test nhanh riêng mạch Laser Alice trước khi gắn Servo</h3>
<p>Cứ để hở chân <code>GPIO4</code> (chưa cần cắm Servo). Chỉ cần nối: nguồn 5V 2A -&gt; J1 -&gt; C1A/C2A -&gt; <b>R1 {r1_val}</b> -&gt; dây Đỏ Laser; dây Đen Laser -&gt; chân C (2SC1815); chân E -&gt; GND; GPIO3 -&gt; R3 1kΩ -&gt; chân B (+ R4 10kΩ xuống GND); và nối chung GND ESP32 về GND nguồn. Chạy lệnh: <code>py -3.14 scripts/test_board_bench.py --role alice</code> rồi gõ <code>l0</code>, <code>l64</code>, <code>l128</code>, <code>l255</code>, <code>wd0</code>, <code>x</code>.</p>
"""


# ----------------- CONG CU VE VECTOR CO BAN -----------------

def _font(size: int, bold: bool = False, mono: bool = False) -> QFont:
    fam = "JetBrains Mono" if mono else "Be Vietnam Pro"
    f = QFont(fam)
    f.setPixelSize(int(size))
    f.setBold(bold)
    return f


def _draw_text(
    p: QPainter,
    rect: QRectF,
    text: str,
    size: int = 12,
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
    title_color: QColor = C_INK,
    border_w: float = 2.0,
) -> None:
    p.setPen(QPen(border, border_w))
    p.setBrush(fill)
    p.drawRect(QRectF(x, y, w, h))
    if title and subtitle:
        _draw_text(p, QRectF(x + 4, y + 6, w - 8, h * 0.50), title, 14, title_color, bold=True)
        _draw_text(p, QRectF(x + 4, y + h * 0.48, w - 8, h * 0.46), subtitle, 11, C_MUTED, wrap=True)
    elif title:
        _draw_text(p, QRectF(x + 4, y + 4, w - 8, h - 8), title, 13, title_color, bold=True, wrap=True)


def _draw_wire(
    p: QPainter,
    pts: Sequence[Tuple[float, float]],
    color: QColor,
    width: float = 3.5,
    dashed: bool = False,
    arrow_end: bool = False,
    arrow_start: bool = False,
) -> None:
    if len(pts) < 2:
        return
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setDashPattern([6, 4])
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for i in range(len(pts) - 1):
        p.drawLine(QPointF(pts[i][0], pts[i][1]), QPointF(pts[i + 1][0], pts[i + 1][1]))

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


def _draw_dot(p: QPainter, x: float, y: float, color: QColor = C_GND, r: float = 5.0) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(x, y), r, r)


def _draw_star_dot(p: QPainter, x: float, y: float) -> None:
    p.setPen(QPen(C_GND, 2.5))
    p.setBrush(QColor("#FFD43B"))
    p.drawEllipse(QPointF(x, y), 9.5, 9.5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(C_GND)
    p.drawEllipse(QPointF(x, y), 4.0, 4.0)


def _draw_x_mark(p: QPainter, x: float, y: float, size: float = 6.5) -> None:
    p.setPen(QPen(C_RED_5V, 2.6))
    p.drawLine(QPointF(x - size, y - size), QPointF(x + size, y + size))
    p.drawLine(QPointF(x - size, y + size), QPointF(x + size, y - size))


def _draw_header(p: QPainter, title: str, subtitle: str, accent: QColor) -> None:
    p.fillRect(QRectF(0, 0, CANVAS_W, 66), C_NAVY)
    p.fillRect(QRectF(0, 62, CANVAS_W, 4), accent)
    _draw_text(
        p, QRectF(24, 10, CANVAS_W - 48, 28), title, 21, QColor("#FFD43B"),
        bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )
    _draw_text(
        p, QRectF(24, 38, CANVAS_W - 48, 20), subtitle, 12, QColor("#E2E8F0"),
        align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )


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
    label_color: QColor = C_INK,
) -> None:
    if horizontal:
        rect = QRectF(cx - length / 2, cy - thickness / 2, length, thickness)
    else:
        rect = QRectF(cx - thickness / 2, cy - length / 2, thickness, length)
    p.setPen(QPen(C_NAVY, 1.8))
    p.setBrush(QColor("#E8CFA0"))
    p.drawRect(rect)

    n = len(bands)
    for idx, col in enumerate(bands):
        frac = 0.16 + idx * (0.68 / max(1, n - 1))
        if horizontal:
            bx = rect.left() + frac * rect.width() - 2.5
            p.fillRect(QRectF(bx, rect.top() + 1.5, 5, rect.height() - 3), QColor(col))
        else:
            by = rect.top() + frac * rect.height() - 2.5
            p.fillRect(QRectF(rect.left() + 1.5, by, rect.width() - 3, 5), QColor(col))

    if label:
        if label_pos == "bottom":
            _draw_text(p, QRectF(cx - 64, rect.bottom() + 4, 128, 30), label, 11, label_color, bold=True)
        elif label_pos == "top":
            _draw_text(p, QRectF(cx - 64, rect.top() - 26, 128, 24), label, 11, label_color, bold=True)
        elif label_pos == "right":
            _draw_text(
                p, QRectF(rect.right() + 8, cy - 20, 120, 40), label, 11, label_color,
                bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
        elif label_pos == "left":
            _draw_text(
                p, QRectF(rect.left() - 128, cy - 20, 120, 40), label, 11, label_color,
                bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            )


def _draw_electrolytic_cap(p: QPainter, cx: float, cy: float, label: str) -> None:
    # Ky hieu tu hoa: ban thang (+) tren, ban cong (-) duoi
    p.setPen(QPen(C_GND, 3.0))
    p.drawLine(QPointF(cx - 18, cy - 6), QPointF(cx + 18, cy - 6))
    p.drawArc(QRectF(cx - 18, cy + 4, 36, 16), 30 * 16, 120 * 16)
    _draw_text(p, QRectF(cx - 32, cy - 22, 18, 16), "+", 13, C_RED_5V, bold=True)
    _draw_text(p, QRectF(cx + 22, cy - 16, 92, 34), label, 11, C_INK, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


def _draw_ceramic_cap(p: QPainter, cx: float, cy: float, label: str, side: str = "right") -> None:
    p.setPen(QPen(C_GND, 3.0))
    p.drawLine(QPointF(cx - 16, cy - 5), QPointF(cx + 16, cy - 5))
    p.drawLine(QPointF(cx - 16, cy + 5), QPointF(cx + 16, cy + 5))
    if side == "right":
        _draw_text(p, QRectF(cx + 22, cy - 18, 96, 36), label, 11, C_INK, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    else:
        _draw_text(p, QRectF(cx - 118, cy - 18, 96, 36), label, 11, C_INK, bold=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


def _draw_esp32c3_supermini_vertical(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    pin_colors: Optional[Dict[str, QColor]] = None,
    unused_pins: Sequence[str] = (),
    show_functions: bool = False,
) -> Dict[str, QPointF]:
    """Ve ESP32-C3 Super Mini dung datasheet (USB-C o TREN, ang-ten do o DUOI).

    Tra ve dict {ten_chan: QPointF} o mep ngoai pad de noi day chinh xac 100%.
    """
    pin_colors = pin_colors or {}
    anchors: Dict[str, QPointF] = {}

    # Than PCB den
    p.setPen(QPen(C_NAVY, 2.5))
    p.setBrush(QColor("#141926"))
    p.drawRect(QRectF(x, y, w, h))

    # Cong USB-C kim loai o dinh
    usb_w = w * 0.44
    usb_h = 34
    p.setPen(QPen(QColor("#475569"), 2.0))
    p.setBrush(QColor("#CBD5E1"))
    p.drawRect(QRectF(x + (w - usb_w) / 2, y - 10, usb_w, usb_h))
    _draw_text(p, QRectF(x + (w - usb_w) / 2, y - 8, usb_w, 28), "USB-C", 10, C_NAVY, bold=True, mono=True)

    # Nut BOOT & RST
    btn_y = y + 36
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
    _draw_text(p, QRectF(x + 28, y + h * 0.70, w - 56, 36), title, 11, QColor("#FFD43B"), bold=True, wrap=True)

    # Ang-ten gom mau do o day
    ant_w = w * 0.48
    p.setPen(QPen(QColor("#7F1D1D"), 1.5))
    p.setBrush(QColor("#DC2626"))
    p.drawRect(QRectF(x + (w - ant_w) / 2, y + h - 18, ant_w, 14))
    _draw_text(p, QRectF(x + (w - ant_w) / 2, y + h - 18, ant_w, 14), "ANT", 8, QColor("#FFFFFF"), bold=True, mono=True)

    # 8 chan TRAI & 8 chan PHAI theo dung datasheet
    top_pad_y = y + 72
    bot_pad_y = y + h - 38
    step_y = (bot_pad_y - top_pad_y) / 7.0

    def _draw_side_pins(pins: List[Tuple[str, str]], is_right: bool) -> None:
        for i, (pin_name, func) in enumerate(pins):
            py = top_pad_y + i * step_y
            px = x + w - 9 if is_right else x + 9
            edge_x = x + w if is_right else x
            anchors[pin_name] = QPointF(edge_x, py)

            hl = pin_colors.get(pin_name)
            pad_fill = hl if hl is not None else QColor("#EAB308")
            p.setPen(QPen(C_NAVY, 1.2))
            p.setBrush(pad_fill)
            p.drawEllipse(QPointF(px, py), 5.8, 5.8)

            # Nhan chan in ben trong PCB
            lbl = pin_name.replace("GPIO", "")
            if is_right:
                _draw_text(
                    p, QRectF(x + w - 58, py - 8, 42, 16), lbl, 10,
                    hl if hl is not None else QColor("#F8FAFC"),
                    bold=True, mono=True, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                )
            else:
                _draw_text(
                    p, QRectF(x + 16, py - 8, 42, 16), lbl, 10,
                    hl if hl is not None else QColor("#F8FAFC"),
                    bold=True, mono=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                )

            if pin_name in unused_pins:
                ox = edge_x + 16 if is_right else edge_x - 16
                _draw_wire(p, [(edge_x, py), (ox, py)], C_RED_5V, 2.2)
                _draw_x_mark(p, ox, py, 5.5)

            if show_functions:
                if is_right:
                    tx = edge_x + (28 if pin_name in unused_pins else 10)
                    _draw_text(
                        p, QRectF(tx, py - 9, 150, 18), f"{pin_name} · {func}", 11,
                        hl if hl is not None else C_MUTED,
                        bold=(hl is not None), mono=True,
                        align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    )
                else:
                    _draw_text(
                        p, QRectF(edge_x - 160, py - 9, 150, 18), f"{func} · {pin_name}", 11,
                        hl if hl is not None else C_MUTED,
                        bold=(hl is not None), mono=True,
                        align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    )

    _draw_side_pins(ESP32C3_LEFT_PINS, is_right=False)
    _draw_side_pins(ESP32C3_RIGHT_PINS, is_right=True)
    return anchors


def _draw_legend_bar(p: QPainter, items: Sequence[Tuple[QColor, str, bool]], note: str) -> None:
    p.setPen(QPen(C_NAVY, 1.8))
    p.setBrush(C_PANEL)
    p.drawRect(QRectF(24, CANVAS_H - 76, CANVAS_W - 48, 60))
    step = (CANVAS_W - 88) / max(1, len(items))
    for i, (col, label, dashed) in enumerate(items):
        lx = 44 + i * step
        _draw_wire(p, [(lx, CANVAS_H - 54), (lx + 34, CANVAS_H - 54)], col, 4.0, dashed=dashed)
        _draw_text(
            p, QRectF(lx + 40, CANVAS_H - 64, step - 46, 20), label, 11, C_INK,
            bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        )
    _draw_text(
        p, QRectF(44, CANVAS_H - 38, CANVAS_W - 88, 18), note, 11, C_RED_5V,
        bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    )


# ----------------- 4 HAM VE SO DO CHINH -----------------

def _render_block(p: QPainter) -> None:
    _draw_header(
        p,
        "SƠ ĐỒ KHỐI HỆ THỐNG ĐIỆN - HERMEX",
        f"Hai trạm độc lập DT-7009C · Laser {HARDWARE_SPEC['laser_model']} + R1 {HARDWARE_SPEC['r1_value']} · KHÔNG nối điện giữa Alice và Bob",
        QColor("#FFD43B"),
    )

    # May tinh trung tam
    _draw_box(
        p, 520, 88, 440, 68, QColor("#E8EEFF"), C_USB,
        "MÁY TÍNH / LAPTOP (HERMEX Studio)",
        "2 cổng USB-C Serial 115200 baud (1 cho Alice, 1 cho Bob)",
        C_USB, 2.5,
    )
    _draw_wire(p, [(630, 156), (630, 188), (345, 188), (345, 224)], C_USB, 3.5, arrow_end=True, arrow_start=True)
    _draw_wire(p, [(850, 156), (850, 188), (1135, 188), (1135, 224)], C_USB, 3.5, arrow_end=True, arrow_start=True)
    _draw_text(p, QRectF(360, 166, 260, 20), "Cáp USB-C (5V MCU + Serial)", 11, C_USB, bold=True)
    _draw_text(p, QRectF(860, 166, 260, 20), "Cáp USB-C (5V MCU + Serial)", 11, C_USB, bold=True)

    # Khung Tram Alice
    p.setPen(QPen(C_ALICE, 2.5))
    p.setBrush(QColor("#FFF8F9"))
    p.drawRect(QRectF(28, 224, 620, 574))
    p.fillRect(QRectF(28, 224, 620, 34), C_ALICE)
    _draw_text(p, QRectF(42, 228, 590, 26), "TRẠM ALICE · Hộp DTech DT-7009C #1 (Adapter 5V 2A)", 14, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # Nhanh nguon Alice
    _draw_box(p, 52, 286, 150, 56, QColor("#FFEBEE"), C_RED_5V, "PSU-A", "Adapter 5V 2A", C_RED_5V)
    _draw_box(p, 52, 370, 150, 56, QColor("#FFEBEE"), C_RED_5V, "Jack DC J1", "5,5x2,1 mm", C_RED_5V)
    _draw_box(p, 52, 454, 150, 68, QColor("#FFEBEE"), C_RED_5V, "Cụm lọc", "C1A 1000µF\n|| C2A 104", C_RED_5V)
    _draw_box(p, 52, 568, 150, 66, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Alice", "MG996R (5°/18 ms)", C_SERVO_PWM)
    _draw_wire(p, [(127, 342), (127, 370)], C_RED_5V, 3.5, arrow_end=True)
    _draw_wire(p, [(127, 426), (127, 454)], C_RED_5V, 3.5, arrow_end=True)
    _draw_wire(p, [(127, 522), (127, 568)], C_RED_5V, 3.5, arrow_end=True)

    # ESP32 Alice
    _draw_box(p, 258, 412, 174, 240, QColor("#E8F5E9"), C_LS_CTRL, "", "", C_LS_CTRL, 2.5)
    _draw_text(p, QRectF(264, 424, 162, 42), "ESP32-C3\nAlice Super Mini", 14, C_LS_CTRL, bold=True)
    _draw_text(p, QRectF(264, 474, 162, 22), "5V [X] · 3V3 [X]", 11, C_RED_5V, bold=True, mono=True)
    _draw_text(p, QRectF(264, 514, 162, 22), "GPIO4 -> Servo PWM", 11, C_SERVO_PWM, bold=True, mono=True)
    _draw_text(p, QRectF(264, 550, 162, 22), "GPIO3 -> Laser PWM", 11, C_LS_CTRL, bold=True, mono=True)
    _draw_text(p, QRectF(264, 580, 162, 20), "LEDC 2500 Hz (8-bit)", 10, C_MUTED, mono=True)
    _draw_text(p, QRectF(264, 616, 162, 22), "GND -> Mass sao", 11, C_GND, bold=True, mono=True)
    _draw_wire(p, [(345, 258), (345, 412)], C_USB, 3.0, dashed=True)

    # R2A giua ESP32 va Servo
    _draw_wire(p, [(258, 598), (202, 598)], C_SERVO_PWM, 3.5, arrow_end=True)
    _draw_text(p, QRectF(204, 574, 54, 20), "R2A 220Ω", 9, C_SERVO_PWM, bold=True)

    # Nhanh Laser Alice (R1 10 Ohm + MXD1230 + Q1 2SC1815)
    _draw_wire(p, [(202, 488), (242, 488), (242, 340), (470, 340)], C_RED_5V, 3.5, arrow_end=True)
    _draw_box(p, 470, 310, 158, 60, QColor("#FCE4EC"), C_LS_POS, f"R1 {HARDWARE_SPEC['r1_value']}", "Hạn dòng Laser", C_LS_POS)
    _draw_box(p, 470, 408, 158, 72, QColor("#FCE4EC"), C_LS_POS, f"Laser {HARDWARE_SPEC['laser_model']}", "650 nm · 5 mW\nDC 3-5V (<40mA)", C_LS_POS)
    _draw_box(p, 470, 520, 158, 72, QColor("#F3E5F5"), C_3V3, "Q1 · 2SC1815", "NPN (E-C-B)\nB: R3 1k / R4 10k", C_3V3)
    _draw_wire(p, [(549, 370), (549, 408)], C_LS_POS, 3.5, arrow_end=True)
    _draw_wire(p, [(549, 480), (549, 520)], C_LS_NEG, 3.5, arrow_end=True)
    _draw_wire(p, [(432, 558), (470, 558)], C_LS_CTRL, 3.5, arrow_end=True)
    _draw_text(p, QRectF(426, 536, 48, 18), "R3 1k", 9, C_LS_CTRL, bold=True)

    # Mass hinh sao Alice
    _draw_box(p, 118, 706, 440, 54, QColor("#ECEFF1"), C_GND, "MASS HÌNH SAO (GND ALICE)", "Tập trung tại cực (-) tụ C1A 1000µF", C_GND)
    _draw_wire(p, [(127, 634), (127, 706)], C_GND, 3.5)
    _draw_wire(p, [(345, 652), (345, 706)], C_GND, 3.5)
    _draw_wire(p, [(549, 592), (549, 706)], C_GND, 3.5)

    # Kenh quang giua 2 tram
    _draw_wire(p, [(628, 444), (832, 444)], C_RED_5V, 3.5, dashed=True, arrow_end=True)
    _draw_box(p, 672, 396, 62, 96, QColor("#FFFFFF"), C_ALICE, "Phim\nAlice", "", C_ALICE, 2.0)
    _draw_box(p, 746, 396, 62, 96, QColor("#FFFFFF"), C_BOB, "Phim\nBob", "", C_BOB, 2.0)
    _draw_text(p, QRectF(654, 342, 172, 44), "KÊNH QUANG\nKHÔNG nối điện!", 12, C_RED_5V, bold=True)

    # Khung Tram Bob
    p.setPen(QPen(C_BOB, 2.5))
    p.setBrush(QColor("#F5F8FF"))
    p.drawRect(QRectF(832, 224, 620, 574))
    p.fillRect(QRectF(832, 224, 620, 34), C_BOB)
    _draw_text(p, QRectF(846, 228, 590, 26), "TRẠM BOB · Hộp DTech DT-7009C #2 (Adapter 5V 1A + 2000µF)", 14, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    _draw_box(p, 856, 396, 158, 96, QColor("#E1F5FE"), C_ADC, "Buồng tối\n+ LM393", "VCC · AO · GND\n(DO để trống)", C_ADC)
    _draw_box(p, 1048, 412, 174, 240, QColor("#E8F5E9"), C_LS_CTRL, "", "", C_LS_CTRL, 2.5)
    _draw_text(p, QRectF(1054, 424, 162, 42), "ESP32-C3\nBob Super Mini", 14, C_LS_CTRL, bold=True)
    _draw_text(p, QRectF(1054, 474, 162, 22), "5V [X] · 3V3 -> LDR", 11, C_3V3, bold=True, mono=True)
    _draw_text(p, QRectF(1054, 514, 162, 22), "GPIO1 <- AO (ADC1_1)", 11, C_ADC, bold=True, mono=True)
    _draw_text(p, QRectF(1054, 550, 162, 22), "GPIO4 -> Servo PWM", 11, C_SERVO_PWM, bold=True, mono=True)
    _draw_text(p, QRectF(1054, 580, 162, 20), "ADC 12-bit (ADC_11db)", 10, C_MUTED, mono=True)
    _draw_text(p, QRectF(1054, 616, 162, 22), "GND -> Mass sao", 11, C_GND, bold=True, mono=True)
    _draw_wire(p, [(1135, 258), (1135, 412)], C_USB, 3.0, dashed=True)

    _draw_wire(p, [(1048, 434), (1014, 434)], C_3V3, 3.5, arrow_end=True)
    _draw_wire(p, [(1014, 468), (1048, 468)], C_ADC, 3.5, arrow_end=True)

    _draw_box(p, 1278, 286, 150, 56, QColor("#FFEBEE"), C_RED_5V, "PSU-B", "Adapter 5V 1A", C_RED_5V)
    _draw_box(p, 1278, 370, 150, 56, QColor("#FFEBEE"), C_RED_5V, "Jack DC J2", "5,5x2,1 mm", C_RED_5V)
    _draw_box(p, 1278, 454, 150, 68, QColor("#FFEBEE"), C_RED_5V, "Cụm lọc bù", "2x1000µF\n|| C2B 104", C_RED_5V)
    _draw_box(p, 1278, 568, 150, 66, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Bob", "MG996R (4°/20 ms)", C_SERVO_PWM)
    _draw_wire(p, [(1353, 342), (1353, 370)], C_RED_5V, 3.5, arrow_end=True)
    _draw_wire(p, [(1353, 426), (1353, 454)], C_RED_5V, 3.5, arrow_end=True)
    _draw_wire(p, [(1353, 522), (1353, 568)], C_RED_5V, 3.5, arrow_end=True)
    _draw_wire(p, [(1222, 598), (1278, 598)], C_SERVO_PWM, 3.5, arrow_end=True)
    _draw_text(p, QRectF(1224, 574, 54, 20), "R2B 220Ω", 9, C_SERVO_PWM, bold=True)

    _draw_box(p, 922, 706, 440, 54, QColor("#ECEFF1"), C_GND, "MASS HÌNH SAO (GND BOB)", "Tập trung tại cực (-) cụm tụ C1B (2000µF)", C_GND)
    _draw_wire(p, [(935, 492), (935, 706)], C_GND, 3.5)
    _draw_wire(p, [(1135, 652), (1135, 706)], C_GND, 3.5)
    _draw_wire(p, [(1353, 634), (1353, 706)], C_GND, 3.5)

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
        "Cả hai ESP32-C3 đều để TRỐNG chân 5V (và Alice để trống cả 3V3). Mọi dây nguồn công suất đi riêng từ Jack DC qua tụ lọc.",
    )


def _render_alice(p: QPainter) -> None:
    _draw_header(
        p,
        "SƠ ĐỒ ĐI DÂY TRẠM ALICE (CHI TIẾT TỪNG NÚT MẠCH)",
        f"Adapter 5V 2A · ESP32-C3 Super Mini chuẩn datasheet · Servo MG996R · Laser {HARDWARE_SPEC['laser_model']} + R1 {HARDWARE_SPEC['r1_value']} ({HARDWARE_SPEC['r1_band_text']})",
        C_ALICE,
    )

    y_5v = 122.0
    y_gnd = 768.0
    _draw_wire(p, [(95, y_5v), (1190, y_5v)], C_RED_5V, 5.0)
    _draw_text(p, QRectF(105, y_5v - 24, 240, 20), "ALICE_5V (đỏ đậm)", 12, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_wire(p, [(95, y_gnd), (1190, y_gnd)], C_GND, 5.0)
    _draw_text(p, QRectF(480, y_gnd - 24, 300, 20), "ALICE_GND (đen - mass hình sao)", 12, C_GND, bold=True)

    # Jack DC J1
    _draw_box(p, 44, 330, 102, 130, QColor("#FFEBEE"), C_RED_5V, "J1\nJack DC", "5,5x2,1 mm", C_RED_5V)
    _draw_wire(p, [(95, 330), (95, y_5v)], C_RED_5V, 3.5)
    _draw_dot(p, 95, y_5v, C_RED_5V)
    _draw_wire(p, [(95, 460), (95, y_gnd)], C_GND, 3.5)
    _draw_dot(p, 95, y_gnd, C_GND)
    _draw_wire(p, [(44, 395), (28, 395)], C_RED_5V, 2.2)
    _draw_x_mark(p, 28, 395, 5.5)

    # C1A 1000uF (diem sao)
    _draw_wire(p, [(210, y_5v), (210, 389)], C_RED_5V, 3.5)
    _draw_dot(p, 210, y_5v, C_RED_5V)
    _draw_electrolytic_cap(p, 210, 395, "C1A\n1000µF 16V")
    _draw_wire(p, [(210, 405), (210, y_gnd)], C_GND, 3.5)
    _draw_star_dot(p, 210, y_gnd)
    _draw_text(p, QRectF(140, y_gnd + 12, 140, 22), "ĐIỂM SAO (-) C1A", 10, C_GND, bold=True)

    # C2A 104
    _draw_wire(p, [(358, y_5v), (358, 390)], C_RED_5V, 3.5)
    _draw_dot(p, 358, y_5v, C_RED_5V)
    _draw_ceramic_cap(p, 358, 395, "C2A 104\n(100nF)")
    _draw_wire(p, [(358, 400), (358, y_gnd)], C_GND, 3.5)
    _draw_dot(p, 358, y_gnd, C_GND)

    # Servo Alice MG996R
    _draw_box(p, 444, 326, 134, 138, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Alice\nMG996R", "Xoay mềm\n5° / 18 ms", C_SERVO_PWM)
    _draw_wire(p, [(492, 326), (492, y_5v)], C_RED_5V, 3.5)
    _draw_dot(p, 492, y_5v, C_RED_5V)
    _draw_wire(p, [(492, 464), (492, y_gnd)], C_GND, 3.5)
    _draw_dot(p, 492, y_gnd, C_GND)
    _draw_text(p, QRectF(446, 306, 98, 18), "Đỏ (+5V)", 10, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(446, 466, 98, 18), "Nâu (GND)", 10, C_GND, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # ESP32-C3 Super Mini dung datasheet (cot phai: 5V, GND, 3V3, GPIO4, GPIO3, ...)
    esp_pins = _draw_esp32c3_supermini_vertical(
        p, 690, 224, 168, 386,
        "ESP32-C3\nAlice\n(USB-C trên)",
        pin_colors={
            "GND": QColor("#94A3B8"),
            "GPIO4": C_SERVO_PWM,
            "GPIO3": C_LS_CTRL,
        },
        unused_pins=("5V", "3V3"),
    )

    # Noi GND tu cot phai ESP32 xuong bus mass sao
    gnd_pt = esp_pins["GND"]
    _draw_wire(p, [(gnd_pt.x(), gnd_pt.y()), (896, gnd_pt.y()), (896, y_gnd)], C_GND, 3.2)
    _draw_dot(p, 896, y_gnd, C_GND)

    # Noi GPIO4 -> R2A 220 -> Servo PWM (vong gon duoi ESP32 de khong cat chu)
    g4 = esp_pins["GPIO4"]
    _draw_wire(p, [(g4.x(), g4.y()), (924, g4.y()), (924, 650), (620, 650)], C_SERVO_PWM, 3.2)
    _draw_resistor(p, 585, 650, 70, 22, True, HARDWARE_SPEC["r2_bands"], "R2A 220Ω", "bottom")
    _draw_wire(p, [(550, 650), (528, 650), (528, 464)], C_SERVO_PWM, 3.2, arrow_end=True)

    # Noi GPIO3 -> R4 10k xuong GND + R3 1k -> Base Q1
    g3 = esp_pins["GPIO3"]
    _draw_wire(p, [(g3.x(), g3.y()), (985, g3.y())], C_LS_CTRL, 3.5)
    _draw_dot(p, 956, g3.y(), C_LS_CTRL)
    _draw_wire(p, [(956, g3.y()), (956, 540)], C_LS_CTRL, 3.2)
    _draw_resistor(p, 956, 576, 70, 22, False, HARDWARE_SPEC["r4_bands"], "R4 10kΩ\nkéo GND", "right")
    _draw_wire(p, [(956, 611), (956, y_gnd)], C_GND, 3.2)
    _draw_dot(p, 956, y_gnd, C_GND)

    _draw_resistor(p, 1020, g3.y(), 70, 22, True, HARDWARE_SPEC["r3_bands"], "R3 1kΩ", "top")
    _draw_wire(p, [(1055, g3.y()), (1126, g3.y())], C_Q1_BASE, 3.5)

    # Transistor NPN Q1 2SC1815
    qx, qy = 1158.0, g3.y()
    p.setPen(QPen(C_3V3, 2.2))
    p.setBrush(QColor("#F3E5F5"))
    p.drawEllipse(QPointF(qx, qy), 32, 32)
    p.setPen(QPen(C_GND, 3.2))
    p.drawLine(QPointF(qx - 14, qy - 18), QPointF(qx - 14, qy + 18))
    p.drawLine(QPointF(qx - 14, qy - 8), QPointF(qx + 18, qy - 24))
    p.drawLine(QPointF(qx - 14, qy + 8), QPointF(qx + 18, qy + 24))
    _draw_text(p, QRectF(qx - 102, qy + 34, 96, 30), "Q1 · 2SC1815\n(E-C-B)", 10, C_3V3, bold=True)
    _draw_text(p, QRectF(qx - 50, qy - 22, 18, 16), "B", 11, C_3V3, bold=True)
    _draw_text(p, QRectF(qx + 22, qy - 38, 18, 16), "C", 11, C_3V3, bold=True)
    _draw_text(p, QRectF(qx + 22, qy + 18, 18, 16), "E", 11, C_3V3, bold=True)

    # E -> GND
    _draw_wire(p, [(qx + 18, qy + 24), (qx + 18, y_gnd)], C_GND, 3.5)
    _draw_dot(p, qx + 18, y_gnd, C_GND)

    # Nhanh Laser: 5V -> R1 10 Ohm -> MXD1230 -> Collector Q1
    lx = 1176.0
    _draw_wire(p, [(lx, y_5v), (lx, 178)], C_RED_5V, 3.5)
    _draw_dot(p, lx, y_5v, C_RED_5V)
    _draw_resistor(p, lx, 214, 72, 24, False, HARDWARE_SPEC["r1_bands"], f"R1 {HARDWARE_SPEC['r1_value']}\n(Nâu-Đen-Đen-Vàng)", "right")
    _draw_wire(p, [(lx, 250), (lx, 286)], C_LS_POS, 3.5)
    _draw_box(p, 1108, 286, 136, 104, QColor("#FCE4EC"), C_LS_POS, f"LASER\n{HARDWARE_SPEC['laser_model']}", "650 nm · 5 mW\nDC 3-5V <40mA", C_LS_POS, 2.2)
    _draw_text(p, QRectF(1182, 264, 70, 18), "Đỏ (+)", 10, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(1182, 392, 70, 18), "Đen (-)", 10, C_GND, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_wire(p, [(lx, 390), (lx, qy - 24)], C_LS_NEG, 3.5)

    # The nhan dien chan 2SC1815 ben phai
    _draw_box(p, 1280, 444, 176, 232, QColor("#FAFAFC"), C_NAVY, "", "", C_NAVY, 1.8)
    _draw_text(p, QRectF(1288, 452, 160, 22), "NHẬN CHÂN 2SC1815", 11, C_3V3, bold=True)
    p.setPen(QPen(C_GND, 2.0))
    p.setBrush(QColor("#1F2937"))
    p.drawRect(QRectF(1332, 486, 72, 40))
    _draw_text(p, QRectF(1332, 492, 72, 28), "C1815", 11, QColor("#FFFFFF"), bold=True, mono=True)
    for ox, nm in ((1344, "E"), (1368, "C"), (1392, "B")):
        _draw_wire(p, [(ox, 526), (ox, 558)], C_MUTED, 3.0)
        _draw_text(p, QRectF(ox - 10, 560, 20, 18), nm, 12, C_3V3, bold=True)
    _draw_text(
        p, QRectF(1292, 586, 154, 82),
        "Mặt chữ hướng vào mắt:\n• Trái = E -> GND\n• Giữa = C -> Laser (-)\n• Phải = B -> R3 1kΩ\n(Khác 2N2222!)",
        10.5, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    _draw_legend_bar(
        p,
        [
            (C_RED_5V, "ALICE_5V", False),
            (C_GND, "ALICE_GND", False),
            (C_SERVO_PWM, "PWM Servo (GPIO4)", False),
            (C_LS_CTRL, "Laser Ctrl (GPIO3)", False),
            (C_Q1_BASE, "Base Q1", False),
            (C_LS_POS, "Laser (+)", False),
            (C_LS_NEG, "Laser (-)", False),
        ],
        "Lưu ý an toàn: Vỏ nhôm MXD1230 nối (+) cần quấn băng keo điện · KHÔNG hàn tụ lọc song song 2 dây Laser · Chân 5V và 3V3 ESP32 để trống.",
    )


def _render_bob(p: QPainter) -> None:
    _draw_header(
        p,
        "SƠ ĐỒ ĐI DÂY TRẠM BOB (CHI TIẾT TỪNG NÚT MẠCH)",
        "Adapter 5V 1A + cụm tụ 2000µF (2x1000µF) · ESP32-C3 Super Mini chuẩn datasheet · Servo 4°/20 ms · LM393 (3V3 + AO -> GPIO1)",
        C_BOB,
    )

    y_5v = 122.0
    y_gnd = 768.0
    _draw_wire(p, [(95, y_5v), (740, y_5v)], C_RED_5V, 5.0)
    _draw_text(p, QRectF(105, y_5v - 24, 240, 20), "BOB_5V (đỏ đậm)", 12, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_wire(p, [(95, y_gnd), (1380, y_gnd)], C_GND, 5.0)
    _draw_text(p, QRectF(620, y_gnd - 24, 300, 20), "BOB_GND (đen - mass hình sao)", 12, C_GND, bold=True)

    # Jack DC J2
    _draw_box(p, 44, 330, 102, 130, QColor("#FFEBEE"), C_RED_5V, "J2\nJack DC", "5,5x2,1 mm", C_RED_5V)
    _draw_wire(p, [(95, 330), (95, y_5v)], C_RED_5V, 3.5)
    _draw_dot(p, 95, y_5v, C_RED_5V)
    _draw_wire(p, [(95, 460), (95, y_gnd)], C_GND, 3.5)
    _draw_dot(p, 95, y_gnd, C_GND)
    _draw_wire(p, [(44, 395), (28, 395)], C_RED_5V, 2.2)
    _draw_x_mark(p, 28, 395, 5.5)

    # Cum tu 2000uF (2x1000uF)
    _draw_wire(p, [(200, y_5v), (200, 309)], C_RED_5V, 3.5)
    _draw_dot(p, 200, y_5v, C_RED_5V)
    _draw_electrolytic_cap(p, 200, 315, "C1B_1\n1000µF")
    _draw_wire(p, [(200, 325), (200, y_gnd)], C_GND, 3.5)
    _draw_star_dot(p, 200, y_gnd)

    _draw_wire(p, [(334, y_5v), (334, 309)], C_RED_5V, 3.5)
    _draw_dot(p, 334, y_5v, C_RED_5V)
    _draw_electrolytic_cap(p, 334, 315, "C1B_2\n1000µF")
    _draw_wire(p, [(334, 325), (334, y_gnd)], C_GND, 3.5)
    _draw_star_dot(p, 334, y_gnd)
    _draw_text(p, QRectF(160, y_gnd + 12, 210, 22), "ĐIỂM SAO (-) cụm C1B (2000µF)", 10, C_GND, bold=True)

    # C2B 104
    _draw_wire(p, [(468, y_5v), (468, 310)], C_RED_5V, 3.5)
    _draw_dot(p, 468, y_5v, C_RED_5V)
    _draw_ceramic_cap(p, 468, 315, "C2B 104\n(100nF)")
    _draw_wire(p, [(468, 320), (468, y_gnd)], C_GND, 3.5)
    _draw_dot(p, 468, y_gnd, C_GND)

    # Servo Bob MG996R
    _draw_box(p, 580, 326, 134, 138, QColor("#FFF3E0"), C_SERVO_PWM, "Servo Bob\nMG996R", "Xoay mềm\n4° / 20 ms", C_SERVO_PWM)
    _draw_wire(p, [(647, 326), (647, y_5v)], C_RED_5V, 3.5)
    _draw_dot(p, 647, y_5v, C_RED_5V)
    _draw_wire(p, [(647, 464), (647, y_gnd)], C_GND, 3.5)
    _draw_dot(p, 647, y_gnd, C_GND)
    _draw_text(p, QRectF(584, 306, 98, 18), "Đỏ (+5V)", 10, C_RED_5V, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    _draw_text(p, QRectF(584, 466, 98, 18), "Nâu (GND)", 10, C_GND, bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # ESP32-C3 Bob Super Mini dung datasheet
    esp_pins = _draw_esp32c3_supermini_vertical(
        p, 816, 224, 168, 386,
        "ESP32-C3\nBob\n(USB-C trên)",
        pin_colors={
            "GND": QColor("#94A3B8"),
            "3V3": C_3V3,
            "GPIO4": C_SERVO_PWM,
            "GPIO1": C_ADC,
        },
        unused_pins=("5V",),
    )

    # GND ESP32 -> Star GND
    gnd_pt = esp_pins["GND"]
    _draw_wire(p, [(gnd_pt.x(), gnd_pt.y()), (1026, gnd_pt.y()), (1026, y_gnd)], C_GND, 3.2)
    _draw_dot(p, 1026, y_gnd, C_GND)

    # GPIO4 -> R2B 220 -> Servo Bob PWM
    g4 = esp_pins["GPIO4"]
    _draw_wire(p, [(g4.x(), g4.y()), (1052, g4.y()), (1052, 650), (748, 650)], C_SERVO_PWM, 3.2)
    _draw_resistor(p, 713, 650, 70, 22, True, HARDWARE_SPEC["r2_bands"], "R2B 220Ω", "bottom")
    _draw_wire(p, [(678, 650), (678, 464)], C_SERVO_PWM, 3.2, arrow_end=True)

    # 3V3 -> LM393 VCC + C4B 104 song song xuong GND
    p3v3 = esp_pins["3V3"]
    _draw_wire(p, [(p3v3.x(), p3v3.y()), (1254, p3v3.y()), (1254, 340)], C_3V3, 3.5)
    _draw_dot(p, 1254, p3v3.y(), C_3V3)
    _draw_wire(p, [(1254, p3v3.y()), (1374, p3v3.y()), (1374, 535)], C_3V3, 3.0)
    _draw_ceramic_cap(p, 1374, 540, "C4B 104\nVCC-GND", side="left")
    _draw_wire(p, [(1374, 545), (1374, y_gnd)], C_GND, 3.0)
    _draw_dot(p, 1374, y_gnd, C_GND)
    _draw_text(p, QRectF(1010, p3v3.y() - 22, 155, 18), "BOB_3V3 (cấp LM393)", 10, C_3V3, bold=True)

    # LM393 Module
    _draw_box(p, 1180, 340, 148, 174, QColor("#E1F5FE"), C_ADC, "Module LDR\nLM393", "4 chân:\nVCC · GND\nDO [X] · AO", C_ADC, 2.2)
    _draw_wire(p, [(1254, 514), (1254, y_gnd)], C_GND, 3.5)
    _draw_dot(p, 1254, y_gnd, C_GND)
    _draw_wire(p, [(1328, 420), (1346, 420)], C_RED_5V, 2.2)
    _draw_x_mark(p, 1346, 420, 5.5)
    _draw_text(p, QRectF(1332, 398, 46, 16), "DO", 10, C_RED_5V, bold=True)

    # AO -> GPIO1 + C3B 104 song song xuong GND
    g1 = esp_pins["GPIO1"]
    _draw_wire(p, [(1180, 484), (1126, 484), (1126, g1.y()), (g1.x(), g1.y())], C_ADC, 3.5, arrow_end=True)
    _draw_dot(p, 1126, g1.y(), C_ADC)
    _draw_wire(p, [(1126, g1.y()), (1126, 610)], C_ADC, 3.0)
    _draw_ceramic_cap(p, 1126, 615, "C3B 104\nAO-GND", side="right")
    _draw_wire(p, [(1126, 620), (1126, y_gnd)], C_GND, 3.0)
    _draw_dot(p, 1126, y_gnd, C_GND)
    _draw_text(p, QRectF(1058, g1.y() - 22, 66, 18), "BOB_ADC", 10, C_ADC, bold=True)

    # Ghi chu bao ve nguon 1A (ve tren nen sach, ko chan day)
    _draw_box(p, 44, 540, 490, 150, QColor("#FFF9DB"), C_NAVY, "", "", C_NAVY, 1.8)
    _draw_text(
        p, QRectF(58, 550, 464, 130),
        "LƯU Ý AN TOÀN CHO NGUỒN 5V 1A (TRẠM BOB):\n"
        "• Hai tụ 1000µF mắc song song = 2000µF đặt sát Jack J2.\n"
        "• Nếu adapter 1A kêu 'tích... tích...' khi cắm điện: cắt bớt C1B_2.\n"
        "• Firmware v2.0 xoay mềm 4°/20 ms và tự detach sau 2,5 s rảnh để\n"
        "  dòng đỉnh < 500 mA và cắt nhiễu PWM 50 Hz lọt vào GPIO1.\n"
        "• C3B 104 mắc song song AO-GND (KHÔNG mắc nối tiếp).",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    _draw_legend_bar(
        p,
        [
            (C_RED_5V, "BOB_5V", False),
            (C_GND, "BOB_GND (mass sao)", False),
            (C_SERVO_PWM, "PWM Servo (GPIO4)", False),
            (C_3V3, "BOB_3V3", False),
            (C_ADC, "BOB_ADC (GPIO1)", False),
        ],
        "Chân để trống tuyệt đối: 5V của ESP32-C3 Bob, chân DO của LM393, chân công tắc phụ của Jack DC J2.",
    )


def _render_solder(p: QPainter) -> None:
    _draw_header(
        p,
        "BẢNG CHÂN ESP32-C3 SUPER MINI (CHUẨN DATASHEET) & BỐ TRÍ BOARD ĐỤC LỖ",
        "Đọc đúng mặt linh kiện (cổng USB-C ở trên, ăng-ten đỏ ở dưới) · Không hàn nhầm sang chân 5V hoặc chân STRAPPING",
        QColor("#00E5A8"),
    )

    # Panel TRAI: Datasheet ESP32-C3 Super Mini lon & day du 16 chan
    p.setPen(QPen(C_NAVY, 2.0))
    p.setBrush(C_PANEL)
    p.drawRect(QRectF(24, 86, 654, 720))
    _draw_text(p, QRectF(36, 98, 630, 26), "1. SƠ ĐỒ CHÂN CHUẨN ESP32-C3 SUPER MINI (16 CHÂN)", 15, C_NAVY, bold=True)

    _draw_esp32c3_supermini_vertical(
        p, 240, 152, 210, 480,
        "ESP32-C3\nSuper Mini\n(Chuẩn)",
        pin_colors={
            "GND": QColor("#94A3B8"),
            "3V3": C_3V3,
            "GPIO4": C_SERVO_PWM,
            "GPIO3": C_LS_CTRL,
            "GPIO1": C_ADC,
        },
        unused_pins=("5V",),
        show_functions=True,
    )

    _draw_box(p, 44, 658, 614, 130, QColor("#FFFFFF"), C_NAVY, "", "", C_NAVY, 1.5)
    _draw_text(
        p, QRectF(56, 668, 590, 112),
        "CHÂN ĐANG DÙNG TRONG HERMEX:\n"
        "• [5V]  : ĐỂ TRỐNG cả Alice & Bob (ESP32 lấy 5V từ cổng USB-C).\n"
        "• [GND] : Nối mass hình sao về cực (-) tụ 1000µF của trạm đó.\n"
        "• [3V3] : Alice ĐỂ TRỐNG · Bob cấp VCC cho module LM393 (+ C4B 104).\n"
        "• [GPIO4] (ADC1_4) : Servo MG996R PWM qua trở 220Ω (R2A / R2B).\n"
        "• [GPIO3] (ADC1_3) : Alice điều khiển Laser MXD1230 (R3 1kΩ + R4 10kΩ + 2SC1815).\n"
        "• [GPIO1] (ADC1_1) : Bob đọc chân AO của LM393 (+ C3B 104 song song GND).",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    # Panel PHAI TREN: Bo tri board duc lo Alice
    p.setPen(QPen(C_ALICE, 2.2))
    p.setBrush(QColor("#FFF8F9"))
    p.drawRect(QRectF(700, 86, 756, 350))
    p.fillRect(QRectF(700, 86, 756, 32), C_ALICE)
    _draw_text(p, QRectF(714, 90, 728, 24), "2. BOARD ĐỤC LỖ TRẠM ALICE (~38x30 mm · Hộp DT-7009C #1)", 13, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # Luoi lo dong gia lap
    p.setPen(QPen(QColor("#14532D"), 1.5))
    p.setBrush(QColor("#1E6B3A"))
    p.drawRect(QRectF(724, 136, 430, 210))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#86EFAC"))
    for gx in range(742, 1142, 22):
        for gy in range(154, 336, 22):
            p.drawEllipse(QPointF(gx, gy), 2.2, 2.2)

    _draw_box(p, 738, 152, 68, 70, QColor("#262B33"), QColor("#F8FAFC"), "J1\n5V 2A", "", QColor("#FFFFFF"), 1.5)
    _draw_box(p, 822, 152, 74, 58, QColor("#1D4ED8"), QColor("#FFFFFF"), "C1A\n1000µF", "", QColor("#FFFFFF"), 1.5)
    _draw_box(p, 912, 156, 48, 44, QColor("#F59E0B"), C_NAVY, "104\nC2A", "", C_NAVY, 1.5)
    _draw_resistor(p, 1020, 174, 70, 20, True, HARDWARE_SPEC["r1_bands"], f"R1 {HARDWARE_SPEC['r1_value']}", "bottom", QColor("#FFFFFF"))
    _draw_resistor(p, 1020, 248, 70, 20, True, HARDWARE_SPEC["r3_bands"], "R3 1kΩ", "bottom", QColor("#FFFFFF"))
    _draw_resistor(p, 922, 248, 70, 20, True, HARDWARE_SPEC["r4_bands"], "R4 10kΩ", "bottom", QColor("#FFFFFF"))
    _draw_box(p, 1072, 282, 70, 48, QColor("#111827"), QColor("#FACC15"), "Q1\nC1815", "", QColor("#FACC15"), 1.5)
    _draw_resistor(p, 800, 298, 66, 20, True, HARDWARE_SPEC["r2_bands"], "R2A 220Ω", "top", QColor("#FFFFFF"))

    _draw_box(p, 1172, 136, 266, 210, QColor("#FFFFFF"), C_ALICE, "", "", C_ALICE, 1.5)
    _draw_text(
        p, QRectF(1182, 146, 246, 192),
        "TEST RIÊNG LASER ALICE TRƯỚC:\n"
        "• Để hở chân GPIO4 (chưa gắn Servo).\n"
        "• Bắt buộc nối chung GND ESP32 về\n"
        "  cực (-) tụ C1A.\n"
        "• Cắm 5V 2A trước (chưa cắm USB):\n"
        "  Laser PHẢI TẮT hoàn toàn.\n"
        "• Sau đó cắm USB & chạy:\n"
        "  scripts/test_board_bench.py\n"
        "  --role alice\n"
        "• Gõ: l0, l64, l128, l255, wd0, x",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )
    _draw_text(
        p, QRectF(724, 358, 712, 66),
        "Mẹo bố trí trong hộp DT-7009C: Bẻ nằm ngang tụ C1A sát mặt board (cao < 14 mm). Dán 2 lớp băng keo điện lót đáy vỏ sắt & 1 lớp dưới mặt hàn. "
        "Hướng cổng USB-C ra lỗ CAT5e, luồn bó dây ra lỗ HDMI và thắt dây rút chống giật.",
        11, C_MUTED, wrap=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )

    # Panel PHAI DUOI: Bo tri board duc lo Bob
    p.setPen(QPen(C_BOB, 2.2))
    p.setBrush(QColor("#F5F8FF"))
    p.drawRect(QRectF(700, 456, 756, 350))
    p.fillRect(QRectF(700, 456, 756, 32), C_BOB)
    _draw_text(p, QRectF(714, 460, 728, 24), "3. BOARD ĐỤC LỖ TRẠM BOB (~38x30 mm · Hộp DT-7009C #2)", 13, QColor("#FFFFFF"), bold=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    p.setPen(QPen(QColor("#14532D"), 1.5))
    p.setBrush(QColor("#1E6B3A"))
    p.drawRect(QRectF(724, 506, 430, 210))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#86EFAC"))
    for gx in range(742, 1142, 22):
        for gy in range(524, 706, 22):
            p.drawEllipse(QPointF(gx, gy), 2.2, 2.2)

    _draw_box(p, 738, 522, 68, 70, QColor("#262B33"), QColor("#F8FAFC"), "J2\n5V 1A", "", QColor("#FFFFFF"), 1.5)
    _draw_box(p, 822, 522, 74, 58, QColor("#1D4ED8"), QColor("#FFFFFF"), "C1B_1\n1000µF", "", QColor("#FFFFFF"), 1.5)
    _draw_box(p, 910, 522, 74, 58, QColor("#1D4ED8"), QColor("#FFFFFF"), "C1B_2\n1000µF", "", QColor("#FFFFFF"), 1.5)
    _draw_box(p, 1002, 526, 48, 44, QColor("#F59E0B"), C_NAVY, "104\nC2B", "", C_NAVY, 1.5)
    _draw_resistor(p, 804, 650, 70, 20, True, HARDWARE_SPEC["r2_bands"], "R2B 220Ω", "bottom", QColor("#FFFFFF"))
    _draw_box(p, 940, 628, 60, 46, QColor("#F59E0B"), C_NAVY, "104\nC3B", "", C_NAVY, 1.5)
    _draw_box(p, 1020, 628, 60, 46, QColor("#F59E0B"), C_NAVY, "104\nC4B", "", C_NAVY, 1.5)

    _draw_box(p, 1172, 506, 266, 210, QColor("#FFFFFF"), C_BOB, "", "", C_BOB, 1.5)
    _draw_text(
        p, QRectF(1182, 516, 246, 192),
        "KIỂM TRA TRẠM BOB SAU KHI HÀN:\n"
        "• C4B 104 nối song song VCC-GND\n"
        "  ngay sát bo LM393.\n"
        "• C3B 104 nối song song AO-GND\n"
        "  (bọc ống co nhiệt né chân DO).\n"
        "• Cấp nguồn 5V 1A + 2000µF: không\n"
        "  kêu 'tích... tích...'.\n"
        "• Chạy: scripts/test_board_bench.py\n"
        "  --role bob --selftest",
        11, C_INK, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
    )
    _draw_text(
        p, QRectF(724, 728, 712, 66),
        "Chú ý khi đặt ESP32-C3 nằm ngang (USB-C bên trái, ăng-ten bên phải): hàng trên từ trái sang phải là 5V, GND, 3V3, 4, 3, 2, 1, 0; "
        "hàng dưới từ trái sang phải là 5, 6, 7, 8, 9, 10, 20, 21.",
        11, C_MUTED, wrap=True, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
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
        "Mẹo soi mạch: Chụp zoom 3x-5x bằng điện thoại kiểm tra mặt hàn trước khi cấp điện lần đầu để chắc chắn không có cầu thiếc chập 5V-GND.",
    )


def render_schematic_pixmap(key: str, scale: float = 1.0) -> QPixmap:
    """Ve so do vector thanh QPixmap do phan giai cao, tuyet doi khong mo/vo net."""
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
