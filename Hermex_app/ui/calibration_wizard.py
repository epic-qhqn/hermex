"""Tro ly Hieu chuan Moi truong 3 buoc + Live LDR Meter truc quan."""
from collections import deque
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.calibration import analyze_environment
from ..core.hardware import DarkMeasureWorker, LiveLdrMonitorWorker
from ..core.protocol_session import HermexSessionController


class LiveLdrSparkline(QWidget):
    """Bieu do song gia tri ADC 12-bit (0..4095) cap nhat truc tiep theo thoi gian thuc."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(112)
        self._buf: deque[int] = deque(maxlen=64)
        self._dark_ref: Optional[float] = None

    def set_dark_ref(self, val: Optional[float]):
        self._dark_ref = val
        self.update()

    def push(self, adc: int):
        self._buf.append(int(adc))
        self.update()

    def clear_data(self):
        self._buf.clear()
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.setPen(QPen(QColor("#29378F"), 1.2))
        p.setBrush(QColor("#090E2E"))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 9, 9)

        # Cac duong moc ngang 1000 / 2000 / 3000
        p.setFont(QFont("JetBrains Mono", 8))
        for mark in (1000, 2000, 3000):
            y = h - (mark / 4095.0) * (h - 16) - 8
            p.setPen(QPen(QColor(148, 163, 224, 38), 1.0, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(38, y), QPointF(w - 8, y))
            p.setPen(QColor("#64748B"))
            p.drawText(QRectF(4, y - 7, 32, 14), Qt.AlignmentFlag.AlignRight, str(mark))

        # Duong moc nen toi I_dark
        if self._dark_ref is not None:
            yd = h - (min(4095.0, max(0.0, self._dark_ref)) / 4095.0) * (h - 16) - 8
            p.setPen(QPen(QColor("#F6C927"), 1.4, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(38, yd), QPointF(w - 8, yd))
            p.setPen(QColor("#F6C927"))
            p.drawText(QRectF(w - 110, max(2, yd - 15), 102, 14), Qt.AlignmentFlag.AlignRight, f"I_dark {self._dark_ref:.0f}")

        if len(self._buf) < 2:
            p.setFont(QFont("Be Vietnam Pro", 10))
            p.setPen(QColor("#94A3B8"))
            p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, "Nhấn 'Bật đồng hồ LDR trực tiếp' để xem tín hiệu ánh sáng thời gian thực")
            p.end()
            return

        path = QPainterPath()
        n = len(self._buf)
        plot_w = w - 48
        for i, val in enumerate(self._buf):
            px = 40 + (i / max(1, n - 1)) * plot_w
            py = h - (min(4095, max(0, val)) / 4095.0) * (h - 16) - 8
            if i == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)

        p.setPen(QPen(QColor("#38BDF8"), 2.2))
        p.drawPath(path)

        last_val = self._buf[-1]
        lx = 40 + plot_w
        ly = h - (min(4095, max(0, last_val)) / 4095.0) * (h - 16) - 8
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#38BDF8"))
        p.drawEllipse(QPointF(lx, ly), 4.0, 4.0)
        p.end()


class CalibrationWizardDialog(QDialog):
    """Tro ly lay thong so moi truong 3 buoc than thien, tu dong goi y nguong."""

    apply_profile_requested = pyqtSignal(str)  # standard | hall | harsh

    def __init__(self, ctrl: HermexSessionController, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self._live_worker: Optional[LiveLdrMonitorWorker] = None
        self._dark_worker: Optional[DarkMeasureWorker] = None
        self._suggested_profile: str = "hall"

        self.setWindowTitle("Trợ lý Lấy thông số Môi trường & Hiệu chuẩn 2D")
        self.resize(740, 620)
        self._build_ui()
        self._refresh_analysis()

        self.ctrl.calib_updated.connect(self._on_calib_updated)
        self.ctrl.progress_changed.connect(self._on_ctrl_progress)
        self.ctrl.busy_changed.connect(self._on_ctrl_busy)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        hdr = QLabel("HIỆU CHUẨN ÁNH SÁNG MÔI TRƯỜNG (3 BƯỚC ĐƠN GIẢN)")
        hdr.setObjectName("SectionTitle")
        root.addWidget(hdr)

        sub = QLabel(
            "Giúp thiết bị thích nghi với đèn phòng học / hội trường và căn tia laser đúng tâm phễu đen. "
            "Khi 2 máy đã ghép đôi LAN, bạn có thể bấm Quét tự động từ máy Alice hoặc Bob đều được."
        )
        sub.setObjectName("MutedText")
        sub.setWordWrap(True)
        root.addWidget(sub)

        # --- BUOC 1: LIVE LDR METER + PWM LASER C1815 ---
        c1 = QFrame()
        c1.setObjectName("LightCard")
        c1_lay = QVBoxLayout(c1)
        c1_lay.setContentsMargins(12, 10, 12, 10)
        c1_lay.setSpacing(8)
        r1_top = QHBoxLayout()
        t1 = QLabel("Bước 1 · Đồng hồ LDR trực tiếp & Chỉnh PWM Laser (GPIO 3 · 2SC1815)")
        t1.setObjectName("SidebarHeading")
        self.adc_big = QLabel("ADC: —")
        self.adc_big.setStyleSheet(
            "font-family: 'JetBrains Mono', monospace; font-size: 13px; font-weight: 800; color: #1F2FBF;"
        )
        self.live_btn = QPushButton("Bật đồng hồ LDR trực tiếp")
        self.live_btn.setObjectName("SoftCobaltBtn")
        self.live_btn.setCheckable(True)
        self.live_btn.clicked.connect(self._toggle_live_meter)
        r1_top.addWidget(t1, stretch=1)
        r1_top.addWidget(self.adc_big)
        r1_top.addWidget(self.live_btn)
        c1_lay.addLayout(r1_top)

        pwm_row = QHBoxLayout()
        pwm_row.addWidget(QLabel("Công suất Laser (PWM 2,5kHz):"))
        self.pwm_slider = QSlider(Qt.Orientation.Horizontal)
        self.pwm_slider.setRange(40, 255)
        self.pwm_slider.setValue(self.ctrl.laser_pwm)
        self.pwm_val_lbl = QLabel(f"{self.ctrl.laser_pwm} / 255")
        self.pwm_val_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #B00E37;")
        self.pwm_slider.valueChanged.connect(self._on_pwm_changed)
        pwm_row.addWidget(self.pwm_slider, stretch=1)
        pwm_row.addWidget(self.pwm_val_lbl)
        c1_lay.addLayout(pwm_row)

        self.sparkline = LiveLdrSparkline()
        self.sparkline.set_dark_ref(self.ctrl.i_dark_session)
        c1_lay.addWidget(self.sparkline)
        root.addWidget(c1)

        # --- BUOC 2 & 3 ---
        mid_row = QHBoxLayout()
        mid_row.setSpacing(10)

        # Buoc 2: Do nen toi
        c2 = QFrame()
        c2.setObjectName("LightCard")
        c2_lay = QVBoxLayout(c2)
        c2_lay.setContentsMargins(12, 10, 12, 10)
        c2_lay.setSpacing(6)
        t2 = QLabel("Bước 2 · Lấy nền sáng phòng (I_dark)")
        t2.setObjectName("SidebarHeading")
        c2_lay.addWidget(t2)
        d2 = QLabel(
            "Tắt tia laser hoặc lấy tay che miệng phễu đen rồi bấm nút bên dưới (mất ~2 giây). "
            "Bước này chạy trên máy Bob (hoặc Giả lập)."
        )
        d2.setObjectName("MutedNote")
        d2.setWordWrap(True)
        c2_lay.addWidget(d2)
        self.dark_status_lbl = QLabel(f"Hiện tại: I_dark = {self.ctrl.i_dark_session:.1f} ADC")
        self.dark_status_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        c2_lay.addWidget(self.dark_status_lbl)
        self.dark_prog = QProgressBar()
        self.dark_prog.setObjectName("LaserProgress")
        self.dark_prog.setValue(0)
        self.dark_prog.setFormat("Chưa đo")
        c2_lay.addWidget(self.dark_prog)
        self.dark_btn = QPushButton("Đo nền tối ngay (15 mẫu)")
        self.dark_btn.setObjectName("SoftCobaltBtn")
        self.dark_btn.clicked.connect(self._run_dark_measure)
        c2_lay.addWidget(self.dark_btn)
        mid_row.addWidget(c2, stretch=1)

        # Buoc 3: Quet 2 tram
        c3 = QFrame()
        c3.setObjectName("LightCard")
        c3_lay = QVBoxLayout(c3)
        c3_lay.setContentsMargins(12, 10, 12, 10)
        c3_lay.setSpacing(6)
        t3 = QLabel("Bước 3 · Quét tự động 4 cặp góc BB84 (~6s)")
        t3.setObjectName("SidebarHeading")
        c3_lay.addWidget(t3)
        d3 = QLabel(
            "Bật lại tia laser, đảm bảo đường truyền SẠCH (không đặt kính Eve hay vật cản) rồi bấm 1 nút để Alice & Bob tự quét và đồng bộ calib_2d.json."
        )
        d3.setObjectName("MutedNote")
        d3.setWordWrap(True)
        c3_lay.addWidget(d3)
        self.scan_prog = QProgressBar()
        self.scan_prog.setObjectName("LaserProgress")
        self.scan_prog.setValue(0)
        self.scan_prog.setFormat("Sẵn sàng quét 2 trạm")
        c3_lay.addWidget(self.scan_prog)
        self.scan_btn = QPushButton("Quét hiệu chuẩn đồng bộ 2 trạm")
        self.scan_btn.setObjectName("PrimaryBtn")
        self.scan_btn.clicked.connect(self._run_two_station_scan)
        c3_lay.addWidget(self.scan_btn)
        mid_row.addWidget(c3, stretch=1)

        root.addLayout(mid_row)

        # --- KET QUA PHAN TICH & DE XUAT TU DONG ---
        c4 = QFrame()
        c4.setObjectName("SoftBox")
        c4_lay = QVBoxLayout(c4)
        c4_lay.setContentsMargins(12, 10, 12, 10)
        c4_lay.setSpacing(6)
        r4_top = QHBoxLayout()
        self.grade_title = QLabel("Đánh giá môi trường: ...")
        self.grade_title.setStyleSheet("font-size: 13px; font-weight: 800; color: #080B33;")
        self.apply_btn = QPushButton("Áp dụng hồ sơ đề xuất")
        self.apply_btn.setObjectName("PrimaryBtn")
        self.apply_btn.clicked.connect(self._apply_suggestion)
        r4_top.addWidget(self.grade_title, stretch=1)
        r4_top.addWidget(self.apply_btn)
        c4_lay.addLayout(r4_top)

        self.grade_summary = QLabel("")
        self.grade_summary.setWordWrap(True)
        self.grade_summary.setStyleSheet("color: #334155;")
        c4_lay.addWidget(self.grade_summary)

        self.detail_table_lbl = QLabel("")
        self.detail_table_lbl.setStyleSheet(
            "font-family: 'JetBrains Mono', monospace; font-size: 11.5px; color: #1E293B; "
            "background: #FFFFFF; border: 1px solid #DCE4F5; border-radius: 7px; padding: 7px;"
        )
        self.detail_table_lbl.setWordWrap(True)
        c4_lay.addWidget(self.detail_table_lbl)
        root.addWidget(c4)

        foot = QHBoxLayout()
        foot.addStretch(1)
        close_btn = QPushButton("Đóng trợ lý")
        close_btn.clicked.connect(self.accept)
        foot.addWidget(close_btn)
        root.addLayout(foot)

    def _on_pwm_changed(self, val: int):
        self.pwm_val_lbl.setText(f"{val} / 255")
        self.ctrl.sync_virtual_settings(
            self.ctrl.virtual_cfg.ambient_mode,
            self.ctrl.virtual_cfg.channel_item,
            laser_pwm=val,
            broadcast=True,
        )

    def _stop_live_meter(self):
        if self._live_worker is not None:
            w = self._live_worker
            self._live_worker = None
            w.stop()
        if self.live_btn.isChecked():
            self.live_btn.blockSignals(True)
            self.live_btn.setChecked(False)
            self.live_btn.setText("Bật đồng hồ LDR trực tiếp")
            self.live_btn.blockSignals(False)

    def _toggle_live_meter(self, checked: bool):
        if not checked:
            self._stop_live_meter()
            return
        if self.ctrl.is_busy():
            self.live_btn.setChecked(False)
            return
        vcfg = self.ctrl.virtual_cfg if self.ctrl.hw_mode == "virtual" else None
        if vcfg is None and (self.ctrl.role != "Bob" or not self.ctrl.com_port or self.ctrl.com_port.startswith("(")):
            self.adc_big.setText("Chỉ đọc trực tiếp trên Bob (hoặc Giả lập)")
            self.live_btn.setChecked(False)
            return

        self.sparkline.clear_data()
        self.live_btn.setText("Dừng đồng hồ LDR")
        self._live_worker = LiveLdrMonitorWorker(self.ctrl.com_port, virtual_cfg=vcfg, parent=self)
        self._live_worker.adc_sample.connect(self._on_live_adc)
        self._live_worker.error_occurred.connect(self._on_live_err)
        self._live_worker.start()

    def _on_live_adc(self, adc: int):
        self.sparkline.push(adc)
        pct = max(0, min(100, int(round((1.0 - adc / 4095.0) * 100))))
        self.adc_big.setText(f"ADC: {adc}  (sáng ~{pct}%)")

    def _on_live_err(self, msg: str):
        self.adc_big.setText(msg)
        self._stop_live_meter()

    def _run_dark_measure(self):
        self._stop_live_meter()
        vcfg = self.ctrl.virtual_cfg if self.ctrl.hw_mode == "virtual" else None
        if vcfg is None and (not self.ctrl.com_port or self.ctrl.com_port.startswith("(")):
            self.dark_status_lbl.setText("Lỗi: Chưa chọn cổng COM ESP32 của Bob.")
            return
        self.dark_btn.setEnabled(False)
        self.dark_prog.setMaximum(15)
        self.dark_prog.setValue(0)
        self._dark_worker = DarkMeasureWorker(self.ctrl.com_port, samples=15, virtual_cfg=vcfg, parent=self)
        self._dark_worker.progress_sample.connect(
            lambda i, tot, v: (self.dark_prog.setValue(i), self.dark_prog.setFormat(f"Mẫu {i}/{tot}: {v}"))
        )
        self._dark_worker.finished_dark.connect(self._on_dark_done)
        self._dark_worker.error_occurred.connect(self._on_dark_err)
        self._dark_worker.start()

    def _on_dark_done(self, med: float, sd: float):
        self.dark_btn.setEnabled(True)
        self.ctrl.set_dark_baseline(med, sd)
        self.sparkline.set_dark_ref(med)
        self.dark_status_lbl.setText(f"Đã lưu: I_dark = {med:.1f} ADC (độ ổn định SD = {sd:.1f})")
        self.dark_prog.setFormat("Hoàn tất đo nền tối")
        self._refresh_analysis()

    def _on_dark_err(self, msg: str):
        self.dark_btn.setEnabled(True)
        self.dark_status_lbl.setText(msg)

    def _run_two_station_scan(self):
        self._stop_live_meter()
        self.ctrl.start_quick_calibration()

    def _on_ctrl_progress(self, val: int, mx: int, label: str):
        if "Hiệu chuẩn" in label or self.ctrl._active_task == "calib":
            self.scan_prog.setMaximum(max(1, mx))
            self.scan_prog.setValue(val)
            self.scan_prog.setFormat(label)

    def _on_ctrl_busy(self, busy: bool, _name: str):
        self.scan_btn.setEnabled(not busy)
        self.dark_btn.setEnabled(not busy)

    def _on_calib_updated(self, _calib: dict, _analysis: dict):
        self._refresh_analysis()
        self.scan_prog.setFormat("Đã đồng bộ calib_2d.json cho cả 2 máy!")

    def _refresh_analysis(self):
        cal = self.ctrl.calib_2d
        ana = analyze_environment(self.ctrl.i_dark_session, self.ctrl.dark_sd, cal)
        self._suggested_profile = str(ana.get("suggested_profile", "hall"))
        color_map = {"good": "#047857", "warn": "#B45309", "bad": "#BE123C"}
        col = color_map.get(str(ana.get("grade")), "#0B1136")
        self.grade_title.setText(f"Đánh giá tự động: {ana['title']}")
        self.grade_title.setStyleSheet(f"font-size: 13px; font-weight: 800; color: {col};")
        tips_txt = "\n".join(f"• {t}" for t in ana.get("tips", []))
        self.grade_summary.setText(f"{ana['summary']}\n{tips_txt}")

        if cal and cal.get("per_bob_angle"):
            b0 = cal["per_bob_angle"].get("0", {})
            b45 = cal["per_bob_angle"].get("45", {})
            self.detail_table_lbl.setText(
                f"Cập nhật: {cal.get('calibrated_at', '—')}  |  I_dark = {cal.get('i_dark_cal')}  |  Cực tính = {cal.get('polarity')}\n"
                f"• Góc 0° (+):  Sáng = {b0.get('i_bright_raw', '—')} | Tối = {b0.get('i_extinct_raw', '—')} | Tương phản = {b0.get('col_span_net', '—')} | Rò sáng = {b0.get('leakage_pct', '—')}%\n"
                f"• Góc 45° (×): Sáng = {b45.get('i_bright_raw', '—')} | Tối = {b45.get('i_extinct_raw', '—')} | Tương phản = {b45.get('col_span_net', '—')} | Rò sáng = {b45.get('leakage_pct', '—')}%"
            )
        else:
            self.detail_table_lbl.setText("Chưa có bảng calib_2d.json — hãy chạy Bước 2 và Bước 3 để đo trực tiếp.")

    def _apply_suggestion(self):
        self.apply_profile_requested.emit(self._suggested_profile)
        self.accept()

    def closeEvent(self, event):
        self._stop_live_meter()
        super().closeEvent(event)
