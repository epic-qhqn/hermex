"""Thanh dieu khien 3D gon gang 1 hang duy nhat, dat ten tieng Viet tu nhien, de dung."""
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
)

from .model_registry import ModelPackage

_BAR_QSS = """
QFrame#TeardownBar {
    background-color: #EEF1FC;
    border: 2px solid #080B33;
    border-radius: 0px;
}
QPushButton {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    padding: 3px 7px;
    font-size: 11px;
    font-weight: 700;
}
QPushButton:hover {
    background-color: #DCE2FA;
}
QPushButton:checked {
    background-color: #080B33;
    color: #FFD43B;
    border: 1.5px solid #080B33;
}
QPushButton#TdTourBtn:checked {
    background-color: #00E5A8;
    color: #080B33;
    border: 1.5px solid #080B33;
}
QPushButton#TdBurstBtn {
    background-color: #FFD43B;
    color: #080B33;
    border: 1.5px solid #080B33;
}
QComboBox {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 0px;
    padding: 2px 5px;
    font-size: 11px;
    font-weight: 700;
    min-height: 20px;
}
QLabel {
    color: #080B33;
    font-size: 11px;
    font-weight: 700;
    border: none;
    background: transparent;
}
"""


class TeardownControlsBar(QFrame):
    """Thanh dieu khien 1 hang: Goc nhin, Xem cum, Che do vo, Tach may, Chu thich, Tu xoay, Gioi thieu, Luu anh, Dat lai."""

    preset_selected = pyqtSignal(str)
    isolate_changed = pyqtSignal(object)   # str | None
    cut_mode_changed = pyqtSignal(str)     # "solid" | "cutaway" | "xray"
    explode_changed = pyqtSignal(int)      # 0..100
    tour_toggled = pyqtSignal(bool)
    callouts_toggled = pyqtSignal(bool)
    turntable_toggled = pyqtSignal(bool)
    snapshot_clicked = pyqtSignal()
    reset_clicked = pyqtSignal()
    webgl_clicked = pyqtSignal()
    perf_tier_clicked = pyqtSignal()

    def __init__(
        self,
        model_pkg: ModelPackage,
        presets: Optional[List[Tuple[str, str]]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("TeardownBar")
        self.setStyleSheet(_BAR_QSS)
        self.model_pkg = model_pkg
        self._presets = list(presets) if presets else []
        self._mode_btns: Dict[str, QPushButton] = {}
        self._build_ui()

    def _build_ui(self):
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 5, 6, 5)
        row.setSpacing(4)

        # 1. Goc camera
        self.view_combo = QComboBox()
        self.view_combo.setMinimumWidth(112)
        self.view_combo.setMaximumWidth(140)
        self.view_combo.setToolTip("Chọn góc nhìn camera")
        for key, lbl in self._presets:
            self.view_combo.addItem(lbl, key)
        self.view_combo.activated.connect(self._on_view_activated)
        row.addWidget(self.view_combo)

        # 2. Xem rieng tung cum (tu sinh tu JSON model)
        self.group_combo = QComboBox()
        self.group_combo.setMinimumWidth(100)
        self.group_combo.setMaximumWidth(130)
        self.group_combo.setToolTip("Phóng vào và xem riêng từng cụm linh kiện")
        self.group_combo.addItem("Toàn bộ máy", None)
        for g in self.model_pkg.groups:
            gid = str(g.get("id", ""))
            if not gid:
                continue
            self.group_combo.addItem(self.model_pkg.get_short_group_label(gid), gid)
        self.group_combo.currentIndexChanged.connect(self._on_group_changed)
        row.addWidget(self.group_combo)

        # 3. 3 che do hien thi vo de hieu
        for mode_key, mode_lbl, tip in (
            ("solid", "Vỏ kín", "Hiển thị đầy đủ vỏ ngoài"),
            ("cutaway", "Mở vỏ", "Ẩn vỏ chắn để nhìn thẳng tia laser & cảm biến"),
            ("xray", "Xuyên thấu", "Làm mờ vỏ ngoài để thấy cơ cấu bên trong (phím X)"),
        ):
            b = QPushButton(mode_lbl)
            b.setCheckable(True)
            b.setChecked(mode_key == "solid")
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, mk=mode_key: self._on_mode_click(mk))
            self._mode_btns[mode_key] = b
            row.addWidget(b)

        # 4. Tach lap rap theo tang
        row.addWidget(QLabel("Tách:"))
        self.explode_slider = QSlider(Qt.Orientation.Horizontal)
        self.explode_slider.setRange(0, 100)
        self.explode_slider.setMinimumWidth(72)
        self.explode_slider.setMaximumWidth(120)
        self.explode_slider.setToolTip("Kéo để tách rời từng lớp chi tiết (phím Space)")
        self.explode_slider.valueChanged.connect(self._on_slider_changed)
        self.explode_lbl = QLabel("0%")
        self.explode_lbl.setFixedWidth(28)
        row.addWidget(self.explode_slider)
        row.addWidget(self.explode_lbl)

        self.btn_burst = QPushButton("Tách hết")
        self.btn_burst.setObjectName("TdBurstBtn")
        self.btn_burst.setToolTip("Tách rời hết hoặc lắp lại hoàn chỉnh (phím Space)")
        self.btn_burst.clicked.connect(self._on_burst_click)
        row.addWidget(self.btn_burst)

        row.addStretch(1)

        # 5. Tien ich truc quan
        self.btn_callouts = QPushButton("Chú thích")
        self.btn_callouts.setCheckable(True)
        self.btn_callouts.setChecked(False)
        self.btn_callouts.setToolTip("Bật/tắt tên chú thích nổi trên mô hình 3D")
        self.btn_callouts.toggled.connect(self.callouts_toggled.emit)
        row.addWidget(self.btn_callouts)

        self.btn_turn = QPushButton("Tự xoay")
        self.btn_turn.setCheckable(True)
        self.btn_turn.setChecked(False)
        self.btn_turn.setToolTip("Tự động xoay bàn quay 360° (phím T)")
        self.btn_turn.toggled.connect(self.turntable_toggled.emit)
        row.addWidget(self.btn_turn)

        self.btn_tour = QPushButton("Giới thiệu")
        self.btn_tour.setObjectName("TdTourBtn")
        self.btn_tour.setCheckable(True)
        self.btn_tour.setToolTip("Tự trình diễn từng cụm linh kiện (chạm chuột để dừng)")
        self.btn_tour.toggled.connect(self.tour_toggled.emit)
        row.addWidget(self.btn_tour)

        self.btn_snap = QPushButton("Lưu ảnh")
        self.btn_snap.setToolTip("Lưu ảnh chụp 3D dạng PNG cho báo cáo thực hành")
        self.btn_snap.clicked.connect(self.snapshot_clicked.emit)
        row.addWidget(self.btn_snap)

        self.btn_reset = QPushButton("Đặt lại")
        self.btn_reset.setToolTip("Đưa mô hình & góc nhìn về mặc định (phím R)")
        self.btn_reset.clicked.connect(self.reset_clicked.emit)
        row.addWidget(self.btn_reset)

    def _on_view_activated(self, idx: int):
        key = self.view_combo.itemData(idx)
        if key:
            self.preset_selected.emit(str(key))

    def _on_group_changed(self, idx: int):
        gid = self.group_combo.itemData(idx)
        self.isolate_changed.emit(gid if gid else None)

    def _on_isolate_click(self, gid: Optional[str]):
        """Ho tro goi truc tiep tu code/test."""
        self.set_isolate_group(gid)
        self.isolate_changed.emit(gid)

    def _on_mode_click(self, mode_key: str):
        self.set_cut_mode(mode_key)
        self.cut_mode_changed.emit(mode_key)

    def _on_slider_changed(self, v: int):
        val = int(v)
        self.explode_lbl.setText(f"{val}%")
        self.btn_burst.setText("Lắp lại" if val >= 85 else "Tách hết")
        self.explode_changed.emit(val)

    def _on_burst_click(self):
        target = 0 if self.explode_slider.value() >= 50 else 100
        self.explode_slider.setValue(target)

    # --- API dong bo trang thai tu ngoai ---
    def set_isolate_group(self, gid: Optional[str]) -> None:
        self.group_combo.blockSignals(True)
        found = 0
        for i in range(self.group_combo.count()):
            if self.group_combo.itemData(i) == gid:
                found = i
                break
        self.group_combo.setCurrentIndex(found)
        self.group_combo.blockSignals(False)

    def set_cut_mode(self, mode_key: str) -> None:
        for k, b in self._mode_btns.items():
            b.blockSignals(True)
            b.setChecked(k == mode_key)
            b.blockSignals(False)

    def set_explode_pct(self, pct: int, emit: bool = False) -> None:
        val = max(0, min(100, int(pct)))
        if not emit:
            self.explode_slider.blockSignals(True)
        self.explode_slider.setValue(val)
        self.explode_lbl.setText(f"{val}%")
        self.btn_burst.setText("Lắp lại" if val >= 85 else "Tách hết")
        if not emit:
            self.explode_slider.blockSignals(False)

    def set_tour_active(self, on: bool) -> None:
        self.btn_tour.blockSignals(True)
        self.btn_tour.setChecked(bool(on))
        self.btn_tour.setText("Dừng" if on else "Giới thiệu")
        self.btn_tour.blockSignals(False)

    def set_turntable_active(self, on: bool) -> None:
        self.btn_turn.blockSignals(True)
        self.btn_turn.setChecked(bool(on))
        self.btn_turn.blockSignals(False)

    def set_perf_label(self, _label: str) -> None:
        """Giu API tuong thich; PerfTierGuard tu dong chay ngam de khong lam roi UI."""
        pass
