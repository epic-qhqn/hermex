"""Hop thoai xem 4 so do mach SVG vector sac net & Bang linh kien (BOM) chot cuoi 100%."""
import os
from typing import List, Tuple

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core.calibration import APP_DIR

DIAGRAMS_DIR = os.path.join(APP_DIR, "assets", "diagrams")

SVG_SPECS: List[Tuple[str, str, str]] = [
    ("Sơ đồ khối hệ thống", "hermex-so-do-khoi.svg", "Tổng quan 2 trạm độc lập DT-7009C & kênh quang truyền thẳng không nối điện."),
    ("Sơ đồ hàn mạch đục lỗ", "hermex-so-do-han-day-minh-hoa.svg", "Bố cục thực tế trên board đục lỗ xanh (~38×30 mm), chấm bạc = mối hàn, cầu cong = dây bắc ngang."),
    ("Đi dây Trạm Alice", "hermex-tram-alice-di-day.svg", "Nguồn 5V 2A · Servo GPIO4 (R2A 220Ω) · Laser SYD1230 qua 2SC1815 (GPIO3, R3 1kΩ, R4 10kΩ, R1 47Ω)."),
    ("Đi dây Trạm Bob", "hermex-tram-bob-di-day.svg", "Nguồn 5V 1A + cụm tụ 2000µF (2×1000µF) · Servo GPIO4 (R2B 220Ω) · LM393 (3V3 + AO→GPIO1 + C3B/C4B 104)."),
]

BOM_HTML = """
<style>
  body { font-family: 'Be Vietnam Pro', 'Segoe UI', sans-serif; font-size: 12.5px; color: #080B33; }
  h3 { color: #B00E37; margin: 10px 0 6px; border-bottom: 2px solid #080B33; padding-bottom: 3px; }
  table { border-collapse: collapse; width: 100%; margin-bottom: 10px; }
  th, td { border: 1.5px solid #080B33; padding: 5px 8px; text-align: left; }
  th { background: #080B33; color: #FFD43B; }
  .warn { background: #FFF9DB; border: 2px solid #080B33; border-left: 6px solid #B00E37; padding: 8px 10px; margin: 8px 0; }
</style>
<div class="warn">
  <b>3 QUY TẮC BẮT BUỘC AN TOÀN & ĐO CHUẨN:</b><br>
  1. <b>Chân 5V trên cả 2 ESP32-C3 (và 3V3 trên Alice) ĐỂ TRỐNG TUYỆT ĐỐI</b> - nguồn công suất Servo/Laser lấy từ Jack DC qua mass hình sao tại cực (-) tụ 1000µF.<br>
  2. <b>Nhận đúng chân 2SC1815 (mặt chữ vào mắt, chân xuống):</b> Trái = <b>E</b> (GND) · Giữa = <b>C</b> (dây đen Laser) · Phải = <b>B</b> (qua R3 1kΩ tới GPIO 3).<br>
  3. <b>Trình tự đo sạch nhiễu:</b> Xoay mềm từng bước 5° → chờ 300ms đứng yên → Tắt Laser đọc <code>ADC_dark</code> → Bật Laser (PWM 2,5kHz) đọc <code>ADC_light</code> → Lấy hiệu trừ nền.
</div>
<h3>A. Linh kiện chính & Nguồn (Hộp DTech DT-7009C)</h3>
<table>
  <tr><th>Ký hiệu</th><th>Linh kiện</th><th>SL</th><th>Chân / Lưu ý</th></tr>
  <tr><td><b>MCU-A, MCU-B</b></td><td>ESP32-C3 SuperMini</td><td>2</td><td>Alice: GPIO4 (Servo), GPIO3 (Laser PWM) · Bob: GPIO4 (Servo), GPIO1 (AO LDR)</td></tr>
  <tr><td><b>PSU-A / PSU-B</b></td><td>Adapter 5V 2A (Alice) · 5V 1A (Bob)</td><td>2</td><td>Cực dương lõi giữa (+), cắm vào Jack J1/J2 (5,5×2,1 mm)</td></tr>
  <tr><td><b>SV-A, SV-B</b></td><td>Servo MG996R</td><td>2</td><td>Đỏ = +5V, Nâu = GND, Cam = PWM qua R2A/R2B 220Ω (bước 5°, 18ms)</td></tr>
  <tr><td><b>LASER</b></td><td>Module Laser đỏ SYD1230 (650nm)</td><td>1</td><td>Vỏ nhôm nối (+), quấn băng keo điện; Đỏ qua R1 47Ω; Đen qua chân C C1815</td></tr>
  <tr><td><b>Q1</b></td><td>Transistor NPN 2SC1815 (TO-92)</td><td>1</td><td>Thứ tự E - C - B; kích từ GPIO3 qua R3 1kΩ (+ R4 10kΩ kéo GND)</td></tr>
  <tr><td><b>LDR</b></td><td>Module quang trở 4 chân LM393</td><td>1</td><td>VCC → 3V3 ESP32 Bob (C4B 104 lọc); AO → GPIO1 (C3B 104 lọc); DO để trống</td></tr>
</table>
<h3>B. Tụ điện & Điện trở bảo vệ</h3>
<table>
  <tr><th>Ký hiệu</th><th>Giá trị</th><th>Vị trí</th><th>Mã màu / Cách nhận diện</th></tr>
  <tr><td><b>C1A, C1B_1, C1B_2</b></td><td>1000µF 16V (Bob ghép = 2000µF)</td><td>Alice (1) · Bob (2)</td><td>Chân có vạch trắng (-) nối về Mass hình sao GND</td></tr>
  <tr><td><b>C2A, C2B, C3B, C4B</b></td><td>Tụ gốm 104 (100nF)</td><td>Alice (1) · Bob (3)</td><td>Không phân cực; lọc nhiễu motor & đường 3V3/AO của LM393</td></tr>
  <tr><td><b>R1</b></td><td>47Ω (1/4W)</td><td>Alice (hạn dòng Laser)</td><td>Vàng - Tím - Đen - Nhũ vàng</td></tr>
  <tr><td><b>R2A, R2B</b></td><td>220Ω (1/4W)</td><td>Alice & Bob (PWM Servo)</td><td>Đỏ - Đỏ - Nâu - Nhũ vàng</td></tr>
  <tr><td><b>R3 / R4</b></td><td>1kΩ / 10kΩ (1/4W)</td><td>Alice (Base / Pull-down C1815)</td><td>R3: Nâu-Đen-Đỏ | R4: Nâu-Đen-Cam</td></tr>
</table>
"""


class _ZoomableSvgPane(QWidget):
    def __init__(self, svg_path: str, desc: str, parent=None):
        super().__init__(parent)
        self._svg_path = svg_path
        self._scale = 1.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        top = QHBoxLayout()
        lbl = QLabel(desc)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        top.addWidget(lbl, stretch=1)

        for txt, factor in (("Thu nhỏ -", 0.8), ("Vừa khung", 0.0), ("Phóng to +", 1.25)):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, f=factor: self._zoom(f))
            top.addWidget(b)
        open_ext = QPushButton("Mở trình duyệt")
        open_ext.setObjectName("SoftCobaltBtn")
        open_ext.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self._svg_path)))
        top.addWidget(open_ext)
        lay.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.svg = QSvgWidget(svg_path)
        self._base_size = self.svg.sizeHint()
        if not self._base_size.isValid() or self._base_size.width() < 100:
            self.svg.resize(960, 620)
        else:
            self._zoom(0.0)
        self.scroll.setWidget(self.svg)
        lay.addWidget(self.scroll, stretch=1)

    def _zoom(self, factor: float):
        bw = max(600, self._base_size.width())
        bh = max(400, self._base_size.height())
        if factor == 0.0:
            self._scale = min(1020.0 / bw, 540.0 / bh)
        else:
            self._scale = max(0.25, min(2.5, self._scale * factor))
        self.svg.setFixedSize(int(bw * self._scale), int(bh * self._scale))


class CircuitDiagramsDialog(QDialog):
    """Hop thoai xem 4 so do mach SVG va bang BOM ngay trong Hermex Studio."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sơ đồ Mạch điện tử Chốt cuối & Bảng Linh kiện (BOM)")
        self.resize(1120, 720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        tabs = QTabWidget()
        tabs.setObjectName("WorkspaceTabs")
        for title, fname, desc in SVG_SPECS:
            fpath = os.path.join(DIAGRAMS_DIR, fname)
            if os.path.isfile(fpath):
                tabs.addTab(_ZoomableSvgPane(fpath, desc), title)
            else:
                miss = QLabel(f"Không tìm thấy tệp sơ đồ: {fpath}")
                miss.setAlignment(Qt.AlignmentFlag.AlignCenter)
                tabs.addTab(miss, title)

        bom_view = QTextBrowser()
        bom_view.setHtml(BOM_HTML)
        tabs.addTab(bom_view, "Bảng BOM && Quy tắc hàn")
        lay.addWidget(tabs, stretch=1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        close_btn = QPushButton("Đóng")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        foot.addWidget(close_btn)
        lay.addLayout(foot)
