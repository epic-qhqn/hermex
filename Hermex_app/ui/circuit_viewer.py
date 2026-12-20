"""Hop thoai xem 4 so do mach vector PyQt6 (chuan datasheet ESP32-C3 Super Mini) & Bang BOM."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .circuit_schematics import (
    CANVAS_H,
    CANVAS_W,
    DIAGRAM_SPECS,
    build_bom_html,
    render_schematic_pixmap,
)


class _ZoomableSchematicPane(QWidget):
    """Khung hien thi so do vector PyQt6 ho tro thu phong muot va xuat PNG sac net."""

    def __init__(self, key: str, desc: str, parent=None):
        super().__init__(parent)
        self._key = key
        self._scale = 0.64
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        top = QHBoxLayout()
        lbl = QLabel(desc)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        top.addWidget(lbl, stretch=1)

        for txt, factor in (("Thu nhỏ -", 0.85), ("Vừa khung", 0.0), ("Phóng to +", 1.2)):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, f=factor: self._zoom(f))
            top.addWidget(b)

        export_btn = QPushButton("Xuất ảnh PNG")
        export_btn.setObjectName("SoftCobaltBtn")
        export_btn.clicked.connect(self._export_png)
        top.addWidget(export_btn)
        lay.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas_lbl = QLabel()
        self.canvas_lbl.setStyleSheet("background: #FFFFFF; border: 1.5px solid #080B33;")
        self.scroll.setWidget(self.canvas_lbl)
        lay.addWidget(self.scroll, stretch=1)
        self._apply_render()

    def _apply_render(self) -> None:
        pm = render_schematic_pixmap(self._key, scale=self._scale)
        self.canvas_lbl.setPixmap(pm)
        self.canvas_lbl.setFixedSize(pm.size())

    def _zoom(self, factor: float) -> None:
        if factor == 0.0:
            self._scale = min(1040.0 / CANVAS_W, 560.0 / CANVAS_H)
        else:
            self._scale = max(0.5, min(2.0, self._scale * factor))
        self._apply_render()

    def _export_png(self) -> None:
        default_name = f"hermex-so-do-{self._key}.png"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Lưu sơ đồ mạch PNG độ phân giải cao",
            default_name,
            "PNG Image (*.png);;Tất cả (*.*)",
        )
        if path:
            pm = render_schematic_pixmap(self._key, scale=2.0)
            pm.save(path, "PNG")


class CircuitDiagramsDialog(QDialog):
    """Hop thoai xem 4 so do mach vector PyQt6 va bang BOM ngay trong Hermex Studio."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sơ đồ Mạch điện tử (R1 10Ω · MXD1230 · 2N2222) & Bảng BOM")
        self.resize(1120, 720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        tabs = QTabWidget()
        tabs.setObjectName("WorkspaceTabs")
        for key, title, desc in DIAGRAM_SPECS:
            tabs.addTab(_ZoomableSchematicPane(key, desc, self), title)

        bom_view = QTextBrowser()
        bom_view.setHtml(build_bom_html())
        tabs.addTab(bom_view, "Bảng BOM && Quy tắc hàn")
        lay.addWidget(tabs, stretch=1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        close_btn = QPushButton("Đóng")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        foot.addWidget(close_btn)
        lay.addLayout(foot)
