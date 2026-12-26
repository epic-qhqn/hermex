"""Cong cu tinh chinh Cam bien anh sang LM393 & Servo/Laser 2 tab truc quan."""
from collections import deque
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.app_logger import log_event
from ..core.calibration import (
    analyze_environment,
    get_bob_mirror,
    get_servo_trim,
    save_calib_2d,
    update_calib_tuning,
)
from ..core.hardware import DarkMeasureWorker, LiveLdrMonitorWorker, QuickHwTestWorker
from ..core.latency import DEFAULT_TIMING, TIMING_LIMITS
from ..core.protocol_session import HermexSessionController
from ..core.qkd_engine import (
    DEFAULT_LASER_PWM,
    DEFAULT_T_BLOCK,
    DEFAULT_T_L,
    DEFAULT_T_Q,
    DEFAULT_WAIT_MS,
    LASER_PWM_WARN_THRESHOLD,
)
from ..core.sound_fx import SFX
from ..core.threads import retire_thread
from .click_guard import click_ok
from .ux_tour import SpotlightTourOverlay


class LiveLdrSparkline(QWidget):
    """Bieu do song gia tri ADC 12-bit (0..4095) cap nhat truc tiep khong bo goc."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(108)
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
        p.setPen(QPen(QColor("#29378F"), 1.5))
        p.setBrush(QColor("#090E2E"))
        p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))

        p.setFont(QFont("JetBrains Mono", 8))
        for mark in (1000, 2000, 3000):
            y = h - (mark / 4095.0) * (h - 16) - 8
            p.setPen(QPen(QColor(148, 163, 224, 38), 1.0, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(38, y), QPointF(w - 8, y))
            p.setPen(QColor("#64748B"))
            p.drawText(QRectF(4, y - 7, 32, 14), Qt.AlignmentFlag.AlignRight, str(mark))

        if self._dark_ref is not None:
            yd = h - (min(4095.0, max(0.0, self._dark_ref)) / 4095.0) * (h - 16) - 8
            p.setPen(QPen(QColor("#FFD43B"), 1.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(38, yd), QPointF(w - 8, yd))
            p.setPen(QColor("#FFD43B"))
            lbl_y = (yd + 4) if yd < 20 else (yd - 15)
            p.drawText(QRectF(w - 115, lbl_y, 108, 14), Qt.AlignmentFlag.AlignRight, f"Mức tối {self._dark_ref:.0f}")

        if len(self._buf) < 2:
            p.setFont(QFont("Be Vietnam Pro", 9))
            p.setPen(QColor("#94A3B8"))
            p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, "Bấm 'Xem trực tiếp' để theo dõi mức sáng")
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
        p.setPen(QPen(QColor("#00E5A8"), 2.2))
        p.drawPath(path)

        last_val = self._buf[-1]
        lx = 40 + plot_w
        ly = h - (min(4095, max(0, last_val)) / 4095.0) * (h - 16) - 8
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFD43B"))
        p.drawRect(QRectF(lx - 3.5, ly - 3.5, 7.0, 7.0))
        p.end()


class CalibrationWizardDialog(QDialog):
    """Hop thoai Cam bien & Phan cung 2 tab: Cam bien sang LM393 + Chinh Servo & Laser."""

    apply_profile_requested = pyqtSignal(str)
    tuning_applied = pyqtSignal(dict)  # {t_q, t_l, t_block, wait_ms, laser_pwm, trim_alice, trim_bob}

    def __init__(self, ctrl: HermexSessionController, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self._live_worker: Optional[LiveLdrMonitorWorker] = None
        self._dark_worker: Optional[DarkMeasureWorker] = None
        self._hw_test_worker: Optional[QuickHwTestWorker] = None
        self._hw_test_btns = []
        self._suggested_profile: str = "hall"

        self._tour: Optional[SpotlightTourOverlay] = None
        log_event("SET", f"CalibrationWizardDialog opened role={ctrl.role} hw={ctrl.hw_mode} com={ctrl.com_port} env_calib={ctrl.env_calibrated}")
        self.setWindowTitle("Chỉnh cảm biến & phần cứng")
        self.resize(760, 615)
        self._build_ui()
        self._load_current_values()
        self._refresh_analysis()

        self.ctrl.calib_updated.connect(self._on_calib_updated)
        self.ctrl.env_calibration_state_changed.connect(self._on_env_calib_changed)
        self.ctrl.live_adc_sample.connect(self._on_live_sample)
        self.ctrl.progress_changed.connect(self._on_ctrl_progress)
        self.ctrl.busy_changed.connect(self._on_ctrl_busy)
        self.ctrl.timing_changed.connect(self._show_timing)
        self.ctrl.calib_step_detail.connect(self._on_calib_step_detail)
        self.ctrl.error_emitted.connect(self._on_ctrl_error)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        is_alice = (self.ctrl.role == "Alice")
        fg = "#B00E37" if is_alice else "#1F2FBF"
        bg = "#FFF1F2" if is_alice else "#EEF1FC"
        self.role_badge_lbl = QLabel(f"Đang ở trạm: {'ALICE' if is_alice else 'BOB'}")
        self.role_badge_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.role_badge_lbl.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1.5px solid {fg}; "
            "border-radius: 0px; padding: 4px 8px; font-size: 11.5px; font-weight: 800;"
        )
        root.addWidget(self.role_badge_lbl)

        intro = QLabel(
            "Chỉ cần bấm 'Tự hiệu chuẩn' - máy sẽ tự nhận chế độ (Mô phỏng / Mạch thật, 1 máy / 2 máy) và cân chỉnh hết."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(
            "background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            "padding: 6px 8px; font-size: 11.5px; font-weight: 700;"
        )
        root.addWidget(intro)

        auto_bar = QFrame()
        auto_bar.setObjectName("HeroChamber")
        abl = QHBoxLayout(auto_bar)
        abl.setContentsMargins(10, 8, 10, 8)
        abl.setSpacing(10)
        self.btn_auto_all = QPushButton("Tự hiệu chuẩn")
        self.btn_auto_all.setObjectName("PrimaryBtn")
        self.btn_auto_all.clicked.connect(self._run_auto_env_calib)
        self.auto_all_status = QLabel("Sẵn sàng tự cân chỉnh theo đúng cấu hình hiện tại.")
        self.auto_all_status.setWordWrap(True)
        self.auto_all_status.setStyleSheet("color: #FFD43B; font-size: 11.5px; font-weight: 700; border: none; background: transparent;")
        abl.addWidget(self.btn_auto_all)
        abl.addWidget(self.auto_all_status, stretch=1)
        root.addWidget(auto_bar)

        self._tabs = QTabWidget()
        self._tabs.setObjectName("WorkspaceTabs")
        self._tabs.addTab(self._scrollable(self._build_sensor_tab()), "Cảm biến && Ánh sáng")
        self._tabs.addTab(self._build_servo_laser_tab(), "Phần cứng && Nâng cao")
        root.addWidget(self._tabs, stretch=1)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.btn_reset = QPushButton("Mặc định")
        self.btn_reset.clicked.connect(self._reset_defaults)
        self.btn_help = QPushButton("Hướng dẫn")
        self.btn_help.clicked.connect(self._start_tour)
        self.btn_save = QPushButton("Lưu")
        self.btn_save.setObjectName("PrimaryBtn")
        self.btn_save.clicked.connect(self._save_and_apply)
        btn_close = QPushButton("Đóng")
        btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_reset)
        foot.addWidget(self.btn_help)
        foot.addStretch(1)
        foot.addWidget(self.btn_save)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    @staticmethod
    def _scrollable(page: QWidget) -> QScrollArea:
        """Man hinh thap (1366x768) van cuon toi duoc moi nut, hai nut Luu/Dong luon nhin thay."""
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setWidget(page)
        return sc

    def _build_sensor_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        # Ghi chu khi mo tren Alice mach that nhung chua cam bo Bob tren may nay
        self.alice_ldr_note = QLabel(
            "Cảm biến ánh sáng nằm ở trạm Bob - hãy bấm 'Tự hiệu chuẩn' ở trên để đo đồng bộ qua mạng."
        )
        self.alice_ldr_note.setWordWrap(True)
        self.alice_ldr_note.setStyleSheet(
            "background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            "border-radius: 0px; padding: 8px 10px; font-weight: 700;"
        )
        self.alice_ldr_note.setVisible(False)
        lay.addWidget(self.alice_ldr_note)

        # 1. Dong ho song LM393
        self.c1_card = QFrame()
        c1 = self.c1_card
        c1.setObjectName("LightCard")
        c1l = QVBoxLayout(c1)
        c1l.setContentsMargins(10, 8, 10, 8)
        c1l.setSpacing(6)
        r1 = QHBoxLayout()
        t1 = QLabel("Mức sáng cảm biến đang đo")
        t1.setObjectName("SidebarHeading")
        self.adc_big = QLabel("ADC: -")
        self.adc_big.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 13px; font-weight: 800; color: #1F2FBF;")
        self.live_btn = QPushButton("Xem trực tiếp")
        self.live_btn.setObjectName("SoftCobaltBtn")
        self.live_btn.setCheckable(True)
        self.live_btn.clicked.connect(self._toggle_live_meter)
        r1.addWidget(t1, stretch=1)
        r1.addWidget(self.adc_big)
        r1.addWidget(self.live_btn)
        c1l.addLayout(r1)
        self.sparkline = LiveLdrSparkline()
        c1l.addWidget(self.sparkline)
        lay.addWidget(c1)

        # 2. Do nen toi & Quet 2 tram
        mid = QHBoxLayout()
        mid.setSpacing(8)
        self.c2_card = QFrame()
        c2 = self.c2_card
        c2.setObjectName("SoftBox")
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(10, 8, 10, 8)
        l2.setSpacing(5)
        self.dark_status_lbl = QLabel(f"Mức tối hiện tại: {self.ctrl.i_dark_session:.0f}")
        self.dark_status_lbl.setStyleSheet("font-weight: 800; color: #080B33;")
        self.dark_prog = QProgressBar()
        self.dark_prog.setObjectName("LaserProgress")
        self.dark_prog.setValue(0)
        self.dark_prog.setFormat("Sẵn sàng")
        self.dark_btn = QPushButton("Đo khi tối")
        self.dark_btn.setObjectName("SoftCobaltBtn")
        self.dark_btn.clicked.connect(self._run_dark_measure)
        l2.addWidget(self.dark_status_lbl)
        l2.addWidget(self.dark_prog)
        l2.addWidget(self.dark_btn)
        mid.addWidget(c2, stretch=1)

        self.c3_card = QFrame()
        c3 = self.c3_card
        c3.setObjectName("SoftBox")
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(10, 8, 10, 8)
        l3.setSpacing(5)
        l3.addWidget(QLabel("Đo ánh sáng phòng"))
        self.scan_prog = QProgressBar()
        self.scan_prog.setObjectName("LaserProgress")
        self.scan_prog.setValue(0)
        self.scan_prog.setFormat("Chưa đo" if not self.ctrl.env_calibrated else "Đã đo xong")
        self.scan_btn = QPushButton("Đo phòng")
        self.scan_btn.setObjectName("PrimaryBtn")
        self.scan_btn.clicked.connect(self._run_auto_env_calib)
        l3.addWidget(self.scan_prog)
        l3.addWidget(self.scan_btn)
        mid.addWidget(c3, stretch=1)
        lay.addLayout(mid)

        # 3. 3 Thanh truot chinh nguong + 3 nut chon phong & do that
        self.c4_card = QFrame()
        c4 = self.c4_card
        c4.setObjectName("LightCard")
        l4 = QVBoxLayout(c4)
        l4.setContentsMargins(10, 8, 10, 8)
        l4.setSpacing(6)

        self.preset_row_widget = QWidget()
        pre_row = QHBoxLayout(self.preset_row_widget)
        pre_row.setContentsMargins(0, 0, 0, 0)
        pre_row.addWidget(QLabel("Đo theo môi trường:"))
        for lbl, amb_key in (
            ("Phòng tối", "dark"),
            ("Lớp học", "classroom"),
            ("Hội trường sáng", "hall"),
        ):
            b = QPushButton(lbl)
            b.clicked.connect(lambda _=False, ak=amb_key: self._measure_room_preset(ak))
            pre_row.addWidget(b)
        self.preset_row_widget.setVisible(self.ctrl.hw_mode == "virtual")
        l4.addWidget(self.preset_row_widget)

        grid = QGridLayout()
        grid.setSpacing(6)
        self.sl_tq, self.lbl_tq = self._make_slider_row(5, 25, "%")
        self.sl_tl, self.lbl_tl = self._make_slider_row(55, 90, "%")
        self.sl_tb, self.lbl_tb = self._make_slider_row(10, 40, "%")
        grid.addWidget(QLabel("Ngưỡng báo lỗi:"), 0, 0)
        grid.addWidget(self.sl_tq, 0, 1)
        grid.addWidget(self.lbl_tq, 0, 2)
        grid.addWidget(QLabel("Sáng tối thiểu:"), 1, 0)
        grid.addWidget(self.sl_tl, 1, 1)
        grid.addWidget(self.lbl_tl, 1, 2)
        grid.addWidget(QLabel("Bị che khi dưới:"), 2, 0)
        grid.addWidget(self.sl_tb, 2, 1)
        grid.addWidget(self.lbl_tb, 2, 2)
        l4.addLayout(grid)

        self.grade_title = QLabel("Đánh giá môi trường: ...")
        self.grade_title.setStyleSheet("font-weight: 800; color: #080B33;")
        self.grade_detail = QLabel("")
        self.grade_detail.setWordWrap(True)
        self.grade_detail.setStyleSheet("font-size: 11.5px; color: #232A52;")
        l4.addWidget(self.grade_title)
        l4.addWidget(self.grade_detail)
        lay.addWidget(c4)
        return w

    def _build_servo_laser_tab(self) -> QWidget:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        # 1. Bu lech goc co khi Servo
        c1 = QFrame()
        c1.setObjectName("LightCard")
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(12, 10, 12, 10)
        l1.setSpacing(8)
        h1 = QLabel("Chỉnh lệch góc xoay (khi dán phim hơi nghiêng)")
        h1.setObjectName("SidebarHeading")
        l1.addWidget(h1)
        l1.addWidget(QLabel("Nếu dán phim phân cực hơi lệch vài độ, kéo thanh dưới để bù mà không cần tháo keo:"))

        g = QGridLayout()
        self.sl_trim_a, self.lbl_trim_a = self._make_slider_row(-15, 15, "°")
        self.sl_trim_b, self.lbl_trim_b = self._make_slider_row(-15, 15, "°")
        lbl_trim_a_t = QLabel("Bù góc Alice:")
        lbl_trim_b_t = QLabel("Bù góc Bob:")
        self._trim_a_widgets = (lbl_trim_a_t, self.sl_trim_a, self.lbl_trim_a)
        self._trim_b_widgets = (lbl_trim_b_t, self.sl_trim_b, self.lbl_trim_b)
        g.addWidget(lbl_trim_a_t, 0, 0)
        g.addWidget(self.sl_trim_a, 0, 1)
        g.addWidget(self.lbl_trim_a, 0, 2)
        g.addWidget(lbl_trim_b_t, 1, 0)
        g.addWidget(self.sl_trim_b, 1, 1)
        g.addWidget(self.lbl_trim_b, 1, 2)
        l1.addLayout(g)

        self.chk_bob_mirror = QCheckBox("Đảo chiều Servo Bob (khi đặt đối mặt với Alice)")
        self.chk_bob_mirror.setToolTip(
            "Bật mặc định vì trạm Bob xoay đối diện trạm Alice (0° -> 180°, 45° -> 135°, chỉ quay 45° nên nhanh và bền hơn)."
        )
        l1.addWidget(self.chk_bob_mirror)

        ang_row = QHBoxLayout()
        ang_row.addWidget(QLabel("Xoay thử mạch đang cắm:"))
        self._angle_btns: List[Tuple[int, QPushButton]] = []
        for deg in (0, 45, 90, 135):
            b = QPushButton(f"{deg}°")
            b.clicked.connect(lambda _=False, a=deg: self._test_hw_now(angle=a))
            self._hw_test_btns.append(b)
            self._angle_btns.append((deg, b))
            ang_row.addWidget(b)
        l1.addLayout(ang_row)
        lay.addWidget(c1)

        # 2. Chinh cong suat Laser PWM + Thoi gian cho (chi hien tren Alice)
        self.laser_card = QFrame()
        c2 = self.laser_card
        c2.setObjectName("LightCard")
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(12, 10, 12, 10)
        l2.setSpacing(8)
        h2 = QLabel("Độ sáng tia laser")
        h2.setObjectName("SidebarHeading")
        l2.addWidget(h2)

        self.pwm_warn_lbl = QLabel("Cảnh báo: PWM > 5 tia laser khá mạnh, có thể làm bão hòa hoặc hỏng LDR!")
        self.pwm_warn_lbl.setWordWrap(True)
        self.pwm_warn_lbl.setStyleSheet(
            "background: #FFF1F2; color: #B00E37; border: 1px solid #B00E37; "
            "border-radius: 0px; padding: 4px 6px; font-size: 11px; font-weight: 800;"
        )
        self.pwm_warn_lbl.setVisible(False)
        l2.addWidget(self.pwm_warn_lbl)

        pwm_row = QHBoxLayout()
        pwm_row.addWidget(QLabel("Công suất Laser:"))
        self.pwm_slider = QSlider(Qt.Orientation.Horizontal)
        self.pwm_slider.setRange(0, 255)
        self.pwm_val_lbl = QLabel(f"{DEFAULT_LASER_PWM} / 255")
        self.pwm_val_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800; color: #B00E37;")
        self.pwm_slider.valueChanged.connect(self._on_pwm_changed)
        self.pwm_slider.sliderReleased.connect(self._on_pwm_slider_released)
        pwm_row.addWidget(self.pwm_slider, stretch=1)
        pwm_row.addWidget(self.pwm_val_lbl)
        l2.addLayout(pwm_row)

        ls_btns = QHBoxLayout()
        b_lon = QPushButton("Bật thử Laser")
        b_lon.setObjectName("SoftCobaltBtn")
        b_lon.clicked.connect(self._on_btn_laser_on)
        b_loff = QPushButton("Tắt Laser")
        b_loff.clicked.connect(lambda: self._test_hw_now(laser_pwm=0))
        self._hw_test_btns.extend([b_lon, b_loff])
        ls_btns.addWidget(b_lon)
        ls_btns.addWidget(b_loff)
        ls_btns.addStretch(1)
        l2.addLayout(ls_btns)

        self.hw_test_status = QLabel("Sẵn sàng kiểm tra mạch ESP32.")
        self.hw_test_status.setStyleSheet("background: #080B33; color: #FFD43B; padding: 7px 10px; font-family: 'JetBrains Mono', monospace; font-weight: 700;")
        l2.addWidget(self.hw_test_status)
        lay.addWidget(c2)

        # 3. Bu tru do tre mang khi dat 2 may xa (C2 + C3)
        c3 = QFrame()
        c3.setObjectName("SoftBox")
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(12, 8, 12, 8)
        l3.setSpacing(6)
        h3 = QLabel("Khi 2 máy đặt xa nhau")
        h3.setObjectName("SidebarHeading")
        l3.addWidget(h3)

        nm_row = QHBoxLayout()
        nm_row.setSpacing(6)
        self.btn_net_auto = QPushButton("Tự chỉnh")
        self.btn_net_far = QPushButton("Wi-Fi yếu")
        self.btn_net_off = QPushButton("Đặt gần nhau")
        for b, key in ((self.btn_net_auto, "auto"), (self.btn_net_far, "far"), (self.btn_net_off, "off")):
            b.setObjectName("SoftCobaltBtn")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self._set_net_mode_ui(k))
            nm_row.addWidget(b, stretch=1)
        l3.addLayout(nm_row)

        mg_row = QHBoxLayout()
        mg_row.addWidget(QLabel("Trừ hao thêm:"))
        self.sl_net_margin, self.lbl_net_margin = self._make_slider_row(0, 400, " ms")
        self.sl_net_margin.setSingleStep(20)
        self.sl_net_margin.valueChanged.connect(lambda v: self.ctrl.set_net_config(extra_margin_ms=v))
        mg_row.addWidget(self.sl_net_margin, stretch=1)
        mg_row.addWidget(self.lbl_net_margin)
        l3.addLayout(mg_row)

        self.net_note_lbl = QLabel(
            "Đặt 2 máy xa nhau thì nên để Tự chỉnh hoặc Wi-Fi yếu để máy tự bù trễ; "
            "đặt gần nhau thì chọn Đặt gần nhau cho nhanh."
        )
        self.net_note_lbl.setWordWrap(True)
        self.net_note_lbl.setStyleSheet("font-size: 11px; color: #232A52;")
        l3.addWidget(self.net_note_lbl)
        lay.addWidget(c3)

        # 4. Thoi gian cho linh kien (tu do khi dung mach that, hoac chinh tay)
        lay.addWidget(self._build_latency_card())

        lay.addStretch(1)
        sc.setWidget(w)
        return sc

    def _build_latency_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("SoftBox")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(6)
        hdr_row = QHBoxLayout()
        head = QLabel("Thời gian chờ linh kiện (tự đo trên mạch thật)")
        head.setObjectName("SidebarHeading")
        self.lat_btn = QPushButton("Đo lại độ trễ")
        self.lat_btn.setObjectName("SoftCobaltBtn")
        self.lat_btn.clicked.connect(self._run_latency_test)
        hdr_row.addWidget(head, stretch=1)
        hdr_row.addWidget(self.lat_btn)
        lay.addLayout(hdr_row)

        grid = QGridLayout()
        grid.setSpacing(6)

        def _spin(row: int, text: str, key: str) -> QSpinBox:
            lo, hi = TIMING_LIMITS[key]
            sp = QSpinBox()
            sp.setRange(lo, hi)
            sp.setSingleStep(10)
            sp.setSuffix(" ms")
            grid.addWidget(QLabel(text), row, 0)
            grid.addWidget(sp, row, 1)
            return sp

        self.alice_settle_spin = _spin(0, "Chờ servo Alice:", "alice_settle_ms")
        self.laser_settle_spin = _spin(1, "Chờ Laser và cảm biến:", "laser_settle_ms")
        self.wait_spin = _spin(2, "Chờ servo Bob:", "wait_ms")
        lay.addLayout(grid)

        self.lat_report = QLabel("Chưa đo (bấm Tự hiệu chuẩn ở trên để đo cùng ánh sáng).")
        self.lat_report.setWordWrap(True)
        self.lat_report.setStyleSheet("background: #080B33; color: #FFD43B; padding: 6px 8px; font-size: 11px; font-weight: 700;")
        lay.addWidget(self.lat_report)
        return card

    def _run_latency_test(self):
        if not click_ok("dlg_latency", 1500):
            return
        SFX.play("click")
        self._stop_live()
        if self.ctrl.start_latency_test():
            self.lat_report.setText("Đang đo, chờ khoảng 15 giây...")
        else:
            self.lat_report.setText("Chưa đo được: cần ghép đôi 2 máy cùng ở chế độ Mạch thật.")

    def _timing_from_ui(self) -> dict:
        return {
            "alice_settle_ms": self.alice_settle_spin.value(),
            "laser_settle_ms": self.laser_settle_spin.value(),
            "wait_ms": self.wait_spin.value(),
        }

    def _timing_edited(self) -> bool:
        return any(self.ctrl.timing[k] != v for k, v in self._timing_from_ui().items())

    def _apply_timing(self):
        SFX.play("green_ok")
        self.ctrl.set_timing(self._timing_from_ui(), source="manual")
        self.lat_report.setText("Đã áp dụng số bạn nhập cho cả 2 máy.")

    def _show_timing(self, timing: dict):
        self.alice_settle_spin.setValue(int(timing["alice_settle_ms"]))
        self.laser_settle_spin.setValue(int(timing["laser_settle_ms"]))
        self.wait_spin.setValue(int(timing["wait_ms"]))
        report = timing.get("report")
        if report:
            self.lat_report.setText("\n".join(
                f"{name}: {'không đo được, giữ số cũ' if ms is None else f'{ms} ms'}" for name, ms in report
            ))

    def _set_net_mode_ui(self, mode: str):
        SFX.play("click")
        self.ctrl.set_net_config(mode=mode, extra_margin_ms=self.sl_net_margin.value())
        for b, key in ((self.btn_net_auto, "auto"), (self.btn_net_far, "far"), (self.btn_net_off, "off")):
            b.blockSignals(True)
            b.setChecked(key == mode)
            b.blockSignals(False)
        self.sl_net_margin.setEnabled(mode == "far")
        self.net_note_lbl.setText(
            f"Đang dùng: {self.ctrl.get_net_mode_summary()} | "
            "Tự động/Mạng xa ưu tiên chậm mà chắc; Tắt ưu tiên nhanh khi 2 máy gần."
        )

    def _make_slider_row(self, lo: int, hi: int, suffix: str):
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(lo, hi)
        lbl = QLabel(f"{sl.value():+d}{suffix}" if lo < 0 else f"{sl.value()}{suffix}")
        lbl.setFixedWidth(48)
        lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800;")
        sl.valueChanged.connect(lambda v: lbl.setText(f"{v:+d}{suffix}" if lo < 0 else f"{v}{suffix}"))
        return sl, lbl

    def _load_current_values(self):
        cal = self.ctrl.calib_2d or {}
        self.sparkline.set_dark_ref(self.ctrl.i_dark_session)
        if self.ctrl.env_calibrated:
            self.sl_tq.setValue(int(round(float(self.ctrl.t_q))))
            self.sl_tl.setValue(int(round(float(self.ctrl.t_l) * 100)))
            self.sl_tb.setValue(int(round(float(self.ctrl.t_block_l) * 100)))
        else:
            self.sl_tq.setValue(int(round(float(cal.get("t_q", DEFAULT_T_Q)))))
            self.sl_tl.setValue(int(round(float(cal.get("t_l", DEFAULT_T_L)) * 100)))
            self.sl_tb.setValue(int(round(float(cal.get("t_block", DEFAULT_T_BLOCK)) * 100)))
            self.lbl_tq.setText("--")
            self.lbl_tl.setText("--")
            self.lbl_tb.setText("--")
        self.sl_trim_a.setValue(get_servo_trim(cal, "Alice"))
        self.sl_trim_b.setValue(get_servo_trim(cal, "Bob"))
        self.chk_bob_mirror.setChecked(get_bob_mirror(cal))
        self.preset_row_widget.setVisible(self.ctrl.hw_mode == "virtual")
        self.pwm_slider.setValue(int(self.ctrl.laser_pwm))
        self.pwm_warn_lbl.setVisible(int(self.ctrl.laser_pwm) > LASER_PWM_WARN_THRESHOLD)
        self._show_timing(self.ctrl.timing)
        if self.ctrl.timing["source"] == "default":
            self.wait_spin.setValue(int(cal.get("optimal_wait_ms", self.ctrl.wait_ms)))
        self.sl_net_margin.setValue(int(self.ctrl.net_extra_margin_ms))
        self._set_net_mode_ui(self.ctrl.net_mode)
        self._apply_role_visibility()

    def _apply_role_visibility(self):
        is_alice = (self.ctrl.role == "Alice")
        is_real = (self.ctrl.hw_mode == "real")
        has_local_bob = (not is_alice) or bool(self._resolve_bob_port()) or (not is_real)
        # Tab 1: an dong ho va nut do LDR neu dang o Alice mach that khong cam bo Bob
        self.c1_card.setVisible(has_local_bob)
        self.c2_card.setVisible(has_local_bob)
        self.alice_ldr_note.setVisible(not has_local_bob)
        # Tab 2: an Laser tren Bob, chi hien goc 0/45 tren Bob, an trim khong dung den
        self._tabs.setTabText(1, "Góc xoay && Laser" if is_alice else "Góc xoay && Độ trễ")
        self.laser_card.setVisible(is_alice)
        for w in self._trim_a_widgets:
            w.setVisible(is_alice or not is_real)
        for w in self._trim_b_widgets:
            w.setVisible(has_local_bob)
        self.chk_bob_mirror.setVisible(has_local_bob)
        for deg, b in self._angle_btns:
            b.setVisible(is_alice or deg in (0, 45))

    def _measure_room_preset(self, ambient_key: str):
        SFX.play("click")
        self._stop_live()
        self.ctrl.sync_virtual_settings(ambient_key, self.ctrl.virtual_cfg.channel_item, broadcast=True)
        self.ctrl.run_auto_env_calibration()

    def _run_auto_env_calib(self):
        if self.ctrl.is_busy() or self.ctrl._calib_pending_ack or not click_ok("dlg_calib", 2000):
            return
        if self._hw_test_worker is not None and self._hw_test_worker.isRunning():
            return
        SFX.play("click")
        self._stop_live()
        parent = self.parent()
        if (
            self.ctrl.hw_mode == "real"
            and not self.ctrl.is_connected()
            and parent is not None
            and hasattr(parent, "start_local_dual_real_sandbox")
            and getattr(parent, "_detected_alice_port", "")
            and getattr(parent, "_detected_bob_port", "")
        ):
            parent.start_local_dual_real_sandbox(on_connected_action="smart_calib")
            self.auto_all_status.setText("Đang ghép đôi 2 mạch thật cắm cùng máy để tự hiệu chuẩn...")
            return
        res = self.ctrl.start_smart_full_calibration()
        if res == "virtual_solo":
            self.auto_all_status.setText("Đang tự đo ánh sáng mô phỏng (1 máy)...")
        elif res == "virtual_lan":
            self.auto_all_status.setText("Đang tự hiệu chuẩn 2 máy Mô phỏng...")
        elif res == "real_lan":
            self.auto_all_status.setText("Đang tự đo Chặng 1 (Độ trễ) -> Chặng 2 (Ánh sáng 2D)...")
        elif res == "real_single_bob":
            self.auto_all_status.setText("Đang đo nền tối cảm biến Bob (nối Alice để đo đủ 4 góc & độ trễ).")
        elif res == "real_single_alice":
            self.auto_all_status.setText("Cần nối thêm Bob (hoặc cắm bo Bob cùng máy) để tự hiệu chuẩn.")
        elif res == "mismatch":
            self.auto_all_status.setText("Hai máy lệch chế độ (Mạch thật vs Mô phỏng).")

    def _on_env_calib_changed(self, calibrated: bool, info: dict):
        if calibrated and info:
            self.sl_tq.setValue(int(round(float(info.get("t_q", self.ctrl.t_q)))))
            self.sl_tl.setValue(int(round(float(info.get("t_l", self.ctrl.t_l)) * 100)))
            self.sl_tb.setValue(int(round(float(info.get("t_block", self.ctrl.t_block_l)) * 100)))
            self.wait_spin.setValue(int(info.get("optimal_wait_ms", self.ctrl.wait_ms)))
            self.sparkline.set_dark_ref(self.ctrl.i_dark_session)
            self.dark_status_lbl.setText(f"Nền tối thực tế: {self.ctrl.i_dark_session:.0f} ADC (SD {self.ctrl.dark_sd:.1f})")
            self.scan_prog.setValue(self.scan_prog.maximum())
            self.scan_prog.setFormat("Đã hiệu chuẩn xong")
            SFX.play("green_ok")
        self._refresh_analysis()

    def _reset_defaults(self):
        SFX.play("click")
        self.sl_tq.setValue(int(round(DEFAULT_T_Q)))
        self.sl_tl.setValue(int(round(DEFAULT_T_L * 100)))
        self.sl_tb.setValue(int(round(DEFAULT_T_BLOCK * 100)))
        self.sl_trim_a.setValue(0)
        self.sl_trim_b.setValue(0)
        self.chk_bob_mirror.setChecked(True)
        self.pwm_slider.setValue(DEFAULT_LASER_PWM)
        self.alice_settle_spin.setValue(int(DEFAULT_TIMING["alice_settle_ms"]))
        self.laser_settle_spin.setValue(int(DEFAULT_TIMING["laser_settle_ms"]))
        self.wait_spin.setValue(DEFAULT_WAIT_MS)

    def _save_and_apply(self):
        SFX.play("green_ok")
        if self._timing_edited():
            self.ctrl.set_timing(self._timing_from_ui(), source="manual")
        updated = update_calib_tuning(
            self.ctrl.calib_2d,
            servo_trim_alice=self.sl_trim_a.value(),
            servo_trim_bob=self.sl_trim_b.value(),
            bob_mirror=self.chk_bob_mirror.isChecked(),
            laser_pwm=self.pwm_slider.value(),
            t_q=float(self.sl_tq.value()),
            t_l=self.sl_tl.value() / 100.0,
            t_block=self.sl_tb.value() / 100.0,
            optimal_wait_ms=self.wait_spin.value(),
        )
        self.ctrl.calib_2d = updated
        self.ctrl.laser_pwm = self.pwm_slider.value()
        self.ctrl.apply_calibrated_thresholds(
            {
                "t_q": float(self.sl_tq.value()),
                "t_l": self.sl_tl.value() / 100.0,
                "t_block": self.sl_tb.value() / 100.0,
                "optimal_wait_ms": self.wait_spin.value(),
                "env_label": str(updated.get("env_label", "Tùy chỉnh tay")),
                "rationale": f"Đã áp dụng ngưỡng tùy chỉnh: QBER <= {self.sl_tq.value()}%, Sáng >= {self.sl_tl.value()}%.",
            },
            mark_calibrated=True,
        )
        if self.ctrl.hw_mode == "real":
            try:
                save_calib_2d(updated)
            except Exception:
                pass
        self.tuning_applied.emit({
            "t_q": self.sl_tq.value(),
            "t_l": self.sl_tl.value(),
            "t_block": self.sl_tb.value(),
            "wait_ms": self.wait_spin.value(),
            "laser_pwm": self.pwm_slider.value(),
            "trim_alice": self.sl_trim_a.value(),
            "trim_bob": self.sl_trim_b.value(),
        })
        log_event(
            "SET",
            f"CalibrationWizard saved t_q={self.sl_tq.value()} t_l={self.sl_tl.value()} t_block={self.sl_tb.value()} "
            f"wait_ms={self.wait_spin.value()} pwm={self.pwm_slider.value()} "
            f"trim_a={self.sl_trim_a.value()} trim_b={self.sl_trim_b.value()} bob_mirror={self.chk_bob_mirror.isChecked()}",
        )
        self.accept()

    def _set_hw_test_enabled(self, on: bool):
        for b in self._hw_test_btns:
            b.setEnabled(on)

    def _test_hw_now(self, angle: Optional[int] = None, laser_pwm: Optional[int] = None):
        if angle is None:
            if not click_ok("hw_laser_test", 250):
                return
        else:
            if not click_ok("hw_servo_test", 850):
                return
        if self.ctrl.is_busy():
            self.hw_test_status.setText("Đang có phiên đo chạy, chờ xong rồi thử lại.")
            return
        SFX.play("dial")
        if self.ctrl.hw_mode != "real" or not self.ctrl.com_port or self.ctrl.com_port.startswith("("):
            self.hw_test_status.setText("Chế độ Mô phỏng: đã thử thông số (cắm ESP32 thật để xoay servo).")
            return
        if self._hw_test_worker is not None and self._hw_test_worker.isRunning():
            return
        self._stop_live()
        self._set_hw_test_enabled(False)
        trim = self.sl_trim_a.value() if self.ctrl.role == "Alice" else self.sl_trim_b.value()
        self.hw_test_status.setText("Đang gửi lệnh xuống ESP32...")
        self._hw_test_worker = QuickHwTestWorker(
            self.ctrl.com_port,
            self.ctrl.role,
            angle,
            laser_pwm,
            trim,
            bob_mirror=self.chk_bob_mirror.isChecked(),
            parent=self,
        )
        self._hw_test_worker.finished_msg.connect(self._on_hw_test_done)
        if laser_pwm is not None and self.ctrl.role == "Alice":
            self.ctrl.manual_laser_on = laser_pwm > 0
        self._hw_test_worker.finished.connect(self._on_hw_test_finished)
        self._hw_test_worker.start()

    def _on_hw_test_finished(self):
        w = self._hw_test_worker
        self._hw_test_worker = None
        if w is not None:
            w.deleteLater()

    def _on_hw_test_done(self, _ok: bool, msg: str):
        self._set_hw_test_enabled(True)
        self.hw_test_status.setText(msg)

    def _on_btn_laser_on(self):
        if self.pwm_slider.value() == 0:
            self.pwm_slider.setValue(DEFAULT_LASER_PWM)
        self._test_hw_now(laser_pwm=self.pwm_slider.value())

    def _on_pwm_slider_released(self):
        if (
            self.ctrl.hw_mode == "real"
            and self.ctrl.role == "Alice"
            and self.ctrl.com_port
            and not self.ctrl.com_port.startswith("(")
            and not self.ctrl.is_busy()
        ):
            self._test_hw_now(laser_pwm=self.pwm_slider.value())

    def _on_pwm_changed(self, val: int):
        self.pwm_val_lbl.setText(f"{val} / 255")
        self.pwm_warn_lbl.setVisible(val > LASER_PWM_WARN_THRESHOLD)
        self.ctrl.sync_virtual_settings(
            self.ctrl.virtual_cfg.ambient_mode,
            self.ctrl.virtual_cfg.channel_item,
            laser_pwm=val,
            broadcast=True,
        )

    def _resolve_bob_port(self) -> str:
        """Tra ve cong COM cua bo Bob (hoac '' neu dang mo phong / chi co bo Alice)."""
        if self.ctrl.hw_mode == "virtual":
            return ""
        if self.ctrl.role == "Bob":
            p = str(self.ctrl.com_port or "").strip()
            return "" if (not p or p.startswith("(")) else p
        parent = self.parent()
        p = str(getattr(parent, "_detected_bob_port", "") or "").strip()
        return "" if (not p or p.startswith("(")) else p

    def _toggle_live_meter(self, _checked: bool):
        SFX.play("click")
        if self._live_worker is not None:
            self._stop_live()
        else:
            self._start_live()

    def _start_live(self):
        self._stop_live()
        if self.ctrl.is_busy():
            self.grade_detail.setText("Đang có phiên đo chạy, chờ xong rồi bật Xem trực tiếp.")
            return
        vcfg = self.ctrl.virtual_cfg if self.ctrl.hw_mode == "virtual" else None
        bob_port = self._resolve_bob_port()
        if vcfg is None and not bob_port:
            self.adc_big.setText("Cần bo Bob")
            self.grade_detail.setText(
                "Cảm biến LDR nằm ở bo Bob. Hãy bấm 'Tự hiệu chuẩn' để đo qua mạng, cắm thêm bo Bob vào máy này, hoặc mở trên máy Bob."
            )
            return
        self.sparkline.clear_data()
        self.live_btn.blockSignals(True)
        self.live_btn.setChecked(True)
        self.live_btn.setText("Dừng xem")
        self.live_btn.blockSignals(False)
        trim = get_servo_trim(self.ctrl.calib_2d, "Bob")
        self._live_worker = LiveLdrMonitorWorker(
            bob_port,
            virtual_cfg=vcfg,
            servo_trim=trim,
            bob_mirror=self.chk_bob_mirror.isChecked(),
            parent=self,
        )
        self._live_worker.adc_sample.connect(self._on_live_sample)
        self._live_worker.error_occurred.connect(lambda e: (self.adc_big.setText("Lỗi"), self.grade_detail.setText(e), self._stop_live()))
        self._live_worker.start()

    def _stop_live(self):
        if self._live_worker is not None:
            w = self._live_worker
            self._live_worker = None
            for sig in (w.adc_sample, w.error_occurred):
                try:
                    sig.disconnect()
                except TypeError:
                    pass
            w.stop()
            retire_thread(w)
        self.live_btn.blockSignals(True)
        self.live_btn.setChecked(False)
        self.live_btn.setText("Xem trực tiếp")
        self.live_btn.blockSignals(False)

    def _on_live_sample(self, adc: int):
        self.adc_big.setText(f"ADC: {adc}")
        self.sparkline.push(adc)

    def _run_dark_measure(self):
        if self.ctrl.is_busy() or not click_ok("dlg_dark", 1200):
            return
        if self._hw_test_worker is not None and self._hw_test_worker.isRunning():
            return
        SFX.play("click")
        self._stop_live()
        vcfg = self.ctrl.virtual_cfg if self.ctrl.hw_mode == "virtual" else None
        bob_port = self._resolve_bob_port()
        if vcfg is None and not bob_port:
            self.dark_prog.setFormat("Cần bo Bob")
            self.grade_detail.setText(
                "Cảm biến LDR nằm ở bo Bob. Hãy bấm 'Tự hiệu chuẩn' để đo qua mạng, cắm thêm bo Bob vào máy này, hoặc mở trên máy Bob."
            )
            return
        self.dark_btn.setEnabled(False)
        self.dark_prog.setValue(0)
        self.dark_prog.setFormat("Đang đo %p%")
        trim = get_servo_trim(self.ctrl.calib_2d, "Bob")
        self._dark_worker = DarkMeasureWorker(
            bob_port,
            samples=15,
            virtual_cfg=vcfg,
            servo_trim=trim,
            bob_mirror=self.chk_bob_mirror.isChecked(),
            parent=self,
        )
        self._dark_worker.progress_sample.connect(lambda c, t, v: (self.dark_prog.setMaximum(t), self.dark_prog.setValue(c), self._on_live_sample(v)))
        self._dark_worker.finished_dark.connect(self._on_dark_done)
        self._dark_worker.error_occurred.connect(lambda e: (self.dark_btn.setEnabled(True), self.dark_prog.setFormat("Lỗi"), self.grade_detail.setText(e)))
        self._dark_worker.start()

    def _on_dark_done(self, med: float, sd: float):
        self.dark_btn.setEnabled(True)
        self.dark_prog.setValue(self.dark_prog.maximum())
        self.dark_prog.setFormat(f"Xong · {med:.0f} ADC")
        self.ctrl.set_dark_baseline(med, sd)
        self.sparkline.set_dark_ref(med)
        self.dark_status_lbl.setText(f"Mức tối hiện tại: {med:.0f} (nhiễu ±{sd:.1f})")
        SFX.play("green_ok")
        self._refresh_analysis()

    def _on_ctrl_progress(self, val: int, mx: int, label: str):
        self.scan_prog.setMaximum(max(1, mx))
        self.scan_prog.setValue(val)
        self.scan_prog.setFormat(f"{label} %p%")

    def _on_ctrl_busy(self, busy: bool, _task: str):
        en = not busy
        for w in (
            self.btn_auto_all,
            self.scan_btn,
            self.lat_btn,
            self.dark_btn,
            self.live_btn,
            self.btn_save,
            self.btn_reset,
            self.pwm_slider,
            self.sl_trim_a,
            self.sl_trim_b,
            self.chk_bob_mirror,
            self.preset_row_widget,
            self.alice_settle_spin,
            self.laser_settle_spin,
            self.wait_spin,
            self.sl_tq,
            self.sl_tl,
            self.sl_tb,
        ):
            w.setEnabled(en)
        self._set_hw_test_enabled(en)
        if not busy and self.ctrl.env_calibrated:
            self.auto_all_status.setText(
                f"Đã hiệu chuẩn: Lỗi <= {self.ctrl.t_q:.0f}% · Sáng >= {self.ctrl.t_l * 100:.0f}% · Bob {self.ctrl.wait_ms} ms"
            )

    def _on_calib_step_detail(self, text: str, _frac: float):
        if text:
            self.auto_all_status.setText(text)

    def _on_ctrl_error(self, msg: str):
        if msg:
            self.auto_all_status.setText(f"Lỗi: {msg}")

    def _on_calib_updated(self, _calib: dict, _analysis: dict):
        self._refresh_analysis()

    def _refresh_analysis(self):
        if not self.ctrl.env_calibrated:
            self.grade_title.setText("Chưa đo ánh sáng phòng")
            self.grade_detail.setText("Hãy bấm Đo phòng để máy tự đo lúc tắt đèn và 4 góc sáng tối rồi chọn ngưỡng phù hợp.")
            return
        an = analyze_environment(self.ctrl.i_dark_session, self.ctrl.dark_sd, self.ctrl.calib_2d)
        self._suggested_profile = str(an.get("suggested_profile", "hall"))
        rationale = str(self.ctrl.env_calib_info.get("rationale") or an.get("summary", ""))
        comp = str(self.ctrl.env_calib_info.get("comparison") or "")
        self.grade_title.setText(f"Đã hiệu chuẩn: {self.ctrl.env_calib_info.get('env_label', an.get('title', ''))}")
        self.grade_detail.setText(f"{comp}\n{rationale}" if comp else rationale)

    def _start_tour(self):
        SFX.play("click")
        self._tabs.setCurrentIndex(0)
        if self._tour is not None:
            self._tour.hide()
            self._tour.deleteLater()
            self._tour = None
        steps = [
            (
                lambda: self.c1_card,
                "Xem ánh sáng trực tiếp",
                "Bấm Xem trực tiếp để xem cảm biến Bob đang đọc sáng hay tối theo từng giây.",
            ),
            (
                lambda: self.c2_card,
                "Đo khi tắt đèn laser",
                "Giúp máy biết ánh sáng nền của căn phòng để không bị nhiễu khi bật đèn trần.",
            ),
            (
                lambda: self.c3_card,
                "Đo ánh sáng phòng",
                "Bấm Đo phòng để máy tự chọn mức lỗi và mức sáng hợp với chỗ bạn đang ngồi.",
            ),
            (
                lambda: self.c4_card,
                "Chỉ chỉnh tay khi cần",
                "Nếu chưa quen, cứ giữ số máy tự tính ở trên. Muốn chỉnh góc xoay hay Wi-Fi yếu thì sang tab Góc xoay & Laser.",
            ),
        ]
        self._tour = SpotlightTourOverlay(self, steps)
        self._tour.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._tour is not None and self._tour.isVisible():
            self._tour.sync_geometry()

    def done(self, result: int):
        # "Đóng", "Lưu", Esc khong goi closeEvent: phai nha cong COM o day
        self._stop_live()
        for sig, slot in (
            (self.ctrl.calib_updated, self._on_calib_updated),
            (self.ctrl.env_calibration_state_changed, self._on_env_calib_changed),
            (self.ctrl.live_adc_sample, self._on_live_sample),
            (self.ctrl.progress_changed, self._on_ctrl_progress),
            (self.ctrl.busy_changed, self._on_ctrl_busy),
            (self.ctrl.timing_changed, self._show_timing),
            (self.ctrl.calib_step_detail, self._on_calib_step_detail),
            (self.ctrl.error_emitted, self._on_ctrl_error),
        ):
            try:
                sig.disconnect(slot)
            except TypeError:
                pass
        for w in (self._dark_worker, self._hw_test_worker):
            if w is not None and w.isRunning():
                w.wait(2500)
        # Laser bat tay thi khong tu tat theo gio: dong hop thoai la phai tat ngay
        self.ctrl.turn_off_manual_laser()
        super().done(result)

    def closeEvent(self, event):
        self._stop_live()
        super().closeEvent(event)  # QDialog.closeEvent goi tiep done()
