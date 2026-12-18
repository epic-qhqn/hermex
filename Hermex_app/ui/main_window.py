"""Cua so chinh Hermex Studio v3: UI 2 mau sac net vuong vuc + Lat cat 3D OpenGL + Hoc tap tich hop."""
from datetime import datetime
import json
import os
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.calibration import (
    SETTINGS_PATH,
    load_settings,
    save_settings_role,
)
from ..core.hardware import (
    VIRTUAL_AMBIENT_PRESETS,
    VIRTUAL_CHANNEL_ITEMS,
    AutoDetectComWorker,
    list_available_ports,
)
from ..core.lan_transport import (
    LanDiscoveryBroadcaster,
    LanDiscoveryListener,
    get_local_lan_ips,
    run_lan_diagnostics,
)
from ..core.protocol_session import HermexSessionController
from ..core.qkd_engine import (
    CONDITION_PRESETS,
    DEFAULT_N_SAMPLES,
    DEFAULT_T_L,
    DEFAULT_T_Q,
    DEFAULT_WAIT_MS,
    ENVIRONMENT_PROFILES,
)
from .calibration_wizard import CalibrationWizardDialog
from .chat_panel import ChatPanelWidget
from .circuit_viewer import CircuitDiagramsDialog
from .help_coach import ConceptHelpButton, StemMiniLabDialog, StepCoachStrip
from .optical_bench_3d import Model3DInspectorDialog, OpenGLBenchWidget
from .theme import (
    HERMEX_SHARP_QSS,
    HermexLogoWidget,
    RoleBackdrop,
    ThresholdBar,
    add_hard_shadow,
    banner_css,
    build_hermex_icon,
)


class LanDiagnosticsDialog(QDialog):
    """Hop chan doan mang LAN 2 may va lenh mo cong Windows Firewall."""

    def __init__(self, role: str, ip_text: str, port: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chẩn đoán Kết nối Mạng LAN 2 Máy & Tường lửa")
        self.resize(620, 440)
        res = run_lan_diagnostics(role, ip_text, port)
        self._ps_cmd = str(res["firewall_ps_command"])

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        h = QLabel(f"KẾT QUẢ KIỂM TRA MẠNG LAN ({role.upper()} · Cổng TCP {port})")
        h.setObjectName("SidebarHeading")
        lay.addWidget(h)

        icon_map = {"ok": "✓", "warn": "!", "error": "✕", "info": "i"}
        bg_map = {"ok": "#E8FFF4", "warn": "#FFF9DB", "error": "#FFE5EA", "info": "#F4F6FD"}
        for chk in res["checks"]:
            lvl = chk["level"]
            box = QFrame()
            box.setStyleSheet(f"QFrame {{ background: {bg_map.get(lvl, '#F4F6FD')}; border: 2px solid #080B33; }}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 7, 10, 7)
            t = QLabel(f"[{icon_map.get(lvl, '•')}] {chk['title']}")
            t.setStyleSheet("font-weight: 800; color: #080B33; border: none;")
            d = QLabel(chk["detail"])
            d.setWordWrap(True)
            d.setStyleSheet("font-size: 12px; color: #232A52; border: none;")
            bl.addWidget(t)
            bl.addWidget(d)
            lay.addWidget(box)

        fw_box = QFrame()
        fw_box.setObjectName("SoftBox")
        fl = QVBoxLayout(fw_box)
        fl.setContentsMargins(10, 8, 10, 8)
        fl.addWidget(QLabel("Lệnh PowerShell (Run as Admin) mở cổng 5050 TCP & 5051 UDP nếu bị tường lửa chặn:"))
        cmd_edit = QLineEdit(self._ps_cmd)
        cmd_edit.setReadOnly(True)
        copy_btn = QPushButton("Sao chép lệnh mở cổng Firewall")
        copy_btn.setObjectName("SoftCobaltBtn")
        copy_btn.clicked.connect(self._copy_cmd)
        fl.addWidget(cmd_edit)
        fl.addWidget(copy_btn)
        lay.addWidget(fw_box)

        foot = QHBoxLayout()
        foot.addStretch(1)
        ok_btn = QPushButton("Đóng")
        ok_btn.setObjectName("PrimaryBtn")
        ok_btn.clicked.connect(self.accept)
        foot.addWidget(ok_btn)
        lay.addLayout(foot)

    def _copy_cmd(self):
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._ps_cmd)
        QMessageBox.information(self, "Đã sao chép", "Đã sao chép lệnh PowerShell vào Clipboard.")


class MainWindow(QMainWindow):
    def __init__(
        self,
        initial_role: Optional[str] = None,
        settings_path: str = SETTINGS_PATH,
        initial_mode: str = "learn",
    ):
        super().__init__()
        self.settings_path = settings_path
        self._initial_role = initial_role
        self._ui_mode = "lab" if initial_mode == "lab" else "learn"
        self._packet_count = 0
        self._completed_challenges: Dict[str, bool] = {
            "green_secure_msg": False,
            "yellow_obstacle": False,
            "red_eve_45": False,
            "red_eve_22_5": False,
        }

        self.ctrl = HermexSessionController(self)
        self._broadcaster: Optional[LanDiscoveryBroadcaster] = None
        self._listener: Optional[LanDiscoveryListener] = None
        self._detect_worker: Optional[AutoDetectComWorker] = None

        self.setWindowTitle("HERMEX Studio — Hệ thống QKD BB84 Quang - Điện tử (2 Trạm LAN)")
        self.setWindowIcon(build_hermex_icon())
        self.resize(1360, 840)
        self.setMinimumSize(1080, 680)
        self.setStyleSheet(HERMEX_SHARP_QSS)

        self._build_ui()
        self._wire_controller()
        self._restore_initial_state()

    # ------------------------------------------------------------------
    # XAY DUNG GIAO DIEN 2 MAU VUONG VUC SAC NET
    # ------------------------------------------------------------------

    def _build_ui(self):
        self.backdrop = RoleBackdrop()
        self.backdrop.setObjectName("CentralRoot")
        self.setCentralWidget(self.backdrop)
        outer = QVBoxLayout(self.backdrop)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # === TOP BAR NAVY + VIEN VANG ===
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(64)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(14, 8, 14, 8)
        tb.setSpacing(6)

        tb.addWidget(HermexLogoWidget())
        b_title = QLabel("HERMEX")
        b_title.setObjectName("BrandTitle")
        tb.addWidget(b_title)
        b_sub = QLabel("QKD BB84")
        b_sub.setObjectName("BrandSub")
        tb.addWidget(b_sub)
        tb.addSpacing(4)

        # Segment Alice / Bob
        role_seg = QFrame()
        role_seg.setObjectName("RoleSegment")
        rl = QHBoxLayout(role_seg)
        rl.setContentsMargins(2, 2, 2, 2)
        rl.setSpacing(2)
        self.btn_role_alice = QPushButton("ALICE (Phát)")
        self.btn_role_alice.setObjectName("RoleSegAlice")
        self.btn_role_alice.setCheckable(True)
        self.btn_role_alice.setChecked(True)
        self.btn_role_bob = QPushButton("BOB (Thu)")
        self.btn_role_bob.setObjectName("RoleSegBob")
        self.btn_role_bob.setCheckable(True)
        rl.addWidget(self.btn_role_alice)
        rl.addWidget(self.btn_role_bob)
        tb.addWidget(role_seg)

        # Segment Che do (Co ban / Thi nghiem KHKT)
        mode_seg = QFrame()
        mode_seg.setObjectName("RoleSegment")
        ml = QHBoxLayout(mode_seg)
        ml.setContentsMargins(2, 2, 2, 2)
        ml.setSpacing(2)
        self.btn_mode_learn = QPushButton("Cơ bản")
        self.btn_mode_learn.setObjectName("TopSegBtn")
        self.btn_mode_learn.setCheckable(True)
        self.btn_mode_learn.setChecked(self._ui_mode == "learn")
        self.btn_mode_lab = QPushButton("KHKT (Lab)")
        self.btn_mode_lab.setObjectName("TopSegBtn")
        self.btn_mode_lab.setCheckable(True)
        self.btn_mode_lab.setChecked(self._ui_mode == "lab")
        ml.addWidget(self.btn_mode_learn)
        ml.addWidget(self.btn_mode_lab)
        tb.addWidget(mode_seg)

        tb.addStretch(1)

        # Cac nut tien ich nhanh tren TopBar
        self.btn_circuit_svg = QPushButton("Sơ đồ && BOM")
        self.btn_circuit_svg.setObjectName("TopUtilBtn")
        self.btn_circuit_svg.clicked.connect(self._open_circuit_dialog)
        tb.addWidget(self.btn_circuit_svg)

        self.btn_minilab = QPushButton("? Mini-Lab")
        self.btn_minilab.setObjectName("TopUtilBtn")
        self.btn_minilab.clicked.connect(lambda: self._open_minilab_dialog(0))
        tb.addWidget(self.btn_minilab)

        self.lan_chip = QLabel("LAN: Chưa nối")
        self.lan_chip.setObjectName("LanChipOff")
        tb.addWidget(self.lan_chip)

        self.calib_btn_chip = QPushButton("Hiệu chuẩn: Chưa quét")
        self.calib_btn_chip.setObjectName("TopUtilBtn")
        self.calib_btn_chip.clicked.connect(self._open_calibration_wizard)
        tb.addWidget(self.calib_btn_chip)
        outer.addWidget(top_bar)

        # === KHONG GIAN LAM VIEC CHINH (TREN NEN DO ALICE / XANH BOB) ===
        ws = QWidget()
        ws_lay = QHBoxLayout(ws)
        ws_lay.setContentsMargins(16, 14, 16, 16)
        ws_lay.setSpacing(16)

        # --- SIDEBAR TRAI (VUONG VUC, VIEN NAVY 2PX, BONG CUNG) ---
        sidebar_card = QFrame()
        sidebar_card.setObjectName("SidebarCard")
        sidebar_card.setFixedWidth(366)
        add_hard_shadow(sidebar_card, dy=5)
        sb_outer = QVBoxLayout(sidebar_card)
        sb_outer.setContentsMargins(12, 11, 12, 11)
        sb_outer.setSpacing(8)

        sb_scroll = QScrollArea()
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_inner = QWidget()
        sb_inner.setMaximumWidth(332)
        sb = QVBoxLayout(sb_inner)
        sb.setContentsMargins(0, 0, 6, 0)
        sb.setSpacing(8)
        sb_scroll.setWidget(sb_inner)
        sb_outer.addWidget(sb_scroll, stretch=1)

        # BUOC 1: SA BAN (GIA LAP / ESP32 THAT)
        sb.addLayout(self._step_header("1", "PHẦN CỨNG & MÔI TRƯỜNG"))
        hw_row = QHBoxLayout()
        hw_row.setSpacing(6)
        self.btn_hw_virtual = QPushButton("Sa bàn Giả lập")
        self.btn_hw_virtual.setObjectName("SoftCobaltBtn")
        self.btn_hw_virtual.setCheckable(True)
        self.btn_hw_virtual.setChecked(True)
        self.btn_hw_real = QPushButton("ESP32-C3 thật")
        self.btn_hw_real.setObjectName("SoftCobaltBtn")
        self.btn_hw_real.setCheckable(True)
        hw_row.addWidget(self.btn_hw_virtual, stretch=1)
        hw_row.addWidget(self.btn_hw_real, stretch=1)
        sb.addLayout(hw_row)

        self.virtual_box = QFrame()
        self.virtual_box.setObjectName("SoftBox")
        vl = QVBoxLayout(self.virtual_box)
        vl.setContentsMargins(8, 7, 8, 7)
        vl.setSpacing(4)
        vl.addWidget(self._field_lbl("Vật đặt vào khe giữa (Sa bàn ảo):"))
        self.virtual_item_combo = QComboBox()
        for key, text in VIRTUAL_CHANNEL_ITEMS:
            self.virtual_item_combo.addItem(text, key)
        vl.addWidget(self.virtual_item_combo)
        vl.addWidget(self._field_lbl("Ánh sáng phòng mô phỏng:"))
        self.virtual_amb_combo = QComboBox()
        for key, meta in VIRTUAL_AMBIENT_PRESETS.items():
            self.virtual_amb_combo.addItem(meta["label"], key)
        self.virtual_amb_combo.setCurrentIndex(1)
        vl.addWidget(self.virtual_amb_combo)
        sb.addWidget(self.virtual_box)

        self.real_box = QFrame()
        self.real_box.setObjectName("SoftBox")
        rl_hw = QVBoxLayout(self.real_box)
        rl_hw.setContentsMargins(8, 7, 8, 7)
        rl_hw.setSpacing(5)
        com_row = QHBoxLayout()
        self.com_combo = QComboBox()
        self.btn_refresh_com = QPushButton("Làm mới")
        self.btn_refresh_com.setMaximumWidth(84)
        com_row.addWidget(self.com_combo, stretch=1)
        com_row.addWidget(self.btn_refresh_com)
        self.btn_detect_com = QPushButton("Tự dò ESP32-C3 (COM)")
        self.btn_detect_com.setObjectName("SoftCobaltBtn")
        rl_hw.addLayout(com_row)
        rl_hw.addWidget(self.btn_detect_com)
        self.real_box.setVisible(False)
        sb.addWidget(self.real_box)

        self.btn_open_calib = QPushButton("Trợ lý Môi trường && Hiệu chuẩn (3 bước)")
        self.btn_open_calib.setObjectName("SoftCobaltBtn")
        self.btn_open_calib.clicked.connect(self._open_calibration_wizard)
        sb.addWidget(self.btn_open_calib)

        # BUOC 2: GHEP DOI LAN 2 MAY
        sb.addWidget(self._divider())
        sb.addLayout(self._step_header("2", "GHÉP ĐÔI 2 MÁY MẠNG LAN"))

        self.discovery_box = QFrame()
        self.discovery_box.setObjectName("SoftBox")
        dl = QVBoxLayout(self.discovery_box)
        dl.setContentsMargins(8, 6, 8, 6)
        dl.setSpacing(4)
        dl.addWidget(self._field_lbl("Trạm Alice tự dò trong LAN (UDP 5051):"))
        self.peer_combo = QComboBox()
        self.peer_combo.addItem("(Đang tìm máy Alice...)", None)
        self.peer_combo.currentIndexChanged.connect(self._on_discovered_peer_chosen)
        dl.addWidget(self.peer_combo)
        self.discovery_box.setVisible(False)
        sb.addWidget(self.discovery_box)

        net_grid = QGridLayout()
        net_grid.setSpacing(5)
        self.ip_input = QLineEdit("0.0.0.0")
        self.ip_input.setMinimumWidth(0)
        self.port_input = QLineEdit("5050")
        self.port_input.setFixedWidth(58)
        self.btn_same_pc = QPushButton("Cùng máy")
        net_grid.addWidget(self._field_lbl("IP LAN"), 0, 0)
        net_grid.addWidget(self._field_lbl("Port"), 0, 1)
        net_grid.addWidget(self.ip_input, 1, 0)
        net_grid.addWidget(self.port_input, 1, 1)
        net_grid.addWidget(self.btn_same_pc, 1, 2)
        net_grid.setColumnStretch(0, 1)
        sb.addLayout(net_grid)

        self.ip_hint_lbl = QLabel("")
        self.ip_hint_lbl.setObjectName("MutedNote")
        self.ip_hint_lbl.setWordWrap(True)
        sb.addWidget(self.ip_hint_lbl)

        lan_btns = QHBoxLayout()
        lan_btns.setSpacing(5)
        self.btn_connect_lan = QPushButton("Mở trạm chờ LAN")
        self.btn_connect_lan.setObjectName("PrimaryBtn")
        self.btn_diag_lan = QPushButton("Kiểm tra LAN")
        lan_btns.addWidget(self.btn_connect_lan, stretch=1)
        lan_btns.addWidget(self.btn_diag_lan)
        sb.addLayout(lan_btns)

        # BUOC 3: TAO KHOA BB84
        sb.addWidget(self._divider())
        sb.addLayout(self._step_header("3", "TẠO KHÓA LƯỢNG TỬ BB84"))

        r_row = QHBoxLayout()
        r_row.setSpacing(5)
        r_row.addWidget(self._field_lbl("Số lượt:"))
        self.nbits_spin = QSpinBox()
        self.nbits_spin.setRange(24, 600)
        self.nbits_spin.setValue(80)
        self.btn_quick_80 = QPushButton("80 lượt")
        self.btn_quick_80.setObjectName("SoftCobaltBtn")
        self.btn_quick_80.setCheckable(True)
        self.btn_quick_80.setChecked(True)
        r_row.addWidget(self.nbits_spin, stretch=1)
        r_row.addWidget(self.btn_quick_80)
        sb.addLayout(r_row)

        # Thong so KHKT (chi hien khi bat che do Thi nghiem KHKT)
        self.lab_params_box = QFrame()
        self.lab_params_box.setObjectName("SoftBox")
        lp = QVBoxLayout(self.lab_params_box)
        lp.setContentsMargins(8, 7, 8, 7)
        lp.setSpacing(5)
        lp_hdr = QLabel("THAM SỐ THÍ NGHIỆM & MẠCH MỚI")
        lp_hdr.setObjectName("SidebarHeading")
        lp.addWidget(lp_hdr)

        self.env_combo = QComboBox()
        for label, key, *_ in ENVIRONMENT_PROFILES:
            self.env_combo.addItem(label, key)
        lp.addWidget(self.env_combo)

        pgrid = QGridLayout()
        pgrid.setSpacing(4)
        self.wait_spin = QSpinBox()
        self.wait_spin.setRange(150, 500)
        self.wait_spin.setSingleStep(25)
        self.wait_spin.setValue(DEFAULT_WAIT_MS)
        self.wait_spin.setPrefix("Chờ ")
        self.wait_spin.setSuffix(" ms")
        self.samples_spin = QSpinBox()
        self.samples_spin.setRange(1, 9)
        self.samples_spin.setSingleStep(2)
        self.samples_spin.setValue(DEFAULT_N_SAMPLES)
        self.samples_spin.setPrefix("Mẫu ")
        self.tq_spin = QSpinBox()
        self.tq_spin.setRange(5, 25)
        self.tq_spin.setValue(round(DEFAULT_T_Q))
        self.tq_spin.setPrefix("QBER ≤ ")
        self.tq_spin.setSuffix("%")
        self.tl_spin = QSpinBox()
        self.tl_spin.setRange(55, 90)
        self.tl_spin.setValue(round(DEFAULT_T_L * 100))
        self.tl_spin.setPrefix("L ≥ ")
        self.tl_spin.setSuffix("%")
        pgrid.addWidget(self.wait_spin, 0, 0)
        pgrid.addWidget(self.samples_spin, 0, 1)
        pgrid.addWidget(self.tq_spin, 1, 0)
        pgrid.addWidget(self.tl_spin, 1, 1)
        lp.addLayout(pgrid)

        pwm_row = QHBoxLayout()
        pwm_row.addWidget(self._field_lbl("PWM Laser:"))
        self.pwm_slider = QSlider(Qt.Orientation.Horizontal)
        self.pwm_slider.setRange(40, 255)
        self.pwm_slider.setValue(self.ctrl.laser_pwm)
        self.pwm_val_lbl = QLabel(f"{self.ctrl.laser_pwm}")
        self.pwm_val_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-weight: 800;")
        self.pwm_slider.valueChanged.connect(self._on_pwm_slider_changed)
        pwm_row.addWidget(self.pwm_slider, stretch=1)
        pwm_row.addWidget(self.pwm_val_lbl)
        lp.addLayout(pwm_row)

        self.case_combo = QComboBox()
        for txt, key in CONDITION_PRESETS:
            self.case_combo.addItem(txt, key)
        lp.addWidget(self.case_combo)

        self.btn_save_tn5 = QPushButton("Xuất bảng TN5 (CSV 12 cột)")
        self.btn_save_tn5.setEnabled(False)
        lp.addWidget(self.btn_save_tn5)
        sb.addWidget(self.lab_params_box)

        sb.addStretch(1)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.btn_start_bb84 = QPushButton("Bắt đầu tạo khóa BB84")
        self.btn_start_bb84.setObjectName("PrimaryBtn")
        self.btn_start_bb84.setEnabled(False)
        self.btn_stop = QPushButton("Dừng")
        self.btn_stop.setObjectName("DangerBtn")
        self.btn_stop.setEnabled(False)
        act_row.addWidget(self.btn_start_bb84, stretch=1)
        act_row.addWidget(self.btn_stop)
        sb_outer.addLayout(act_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("LaserProgress")
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Ghép đôi 2 máy LAN để bắt đầu")
        sb_outer.addWidget(self.progress_bar)

        for cb in (
            self.virtual_item_combo,
            self.virtual_amb_combo,
            self.com_combo,
            self.peer_combo,
            self.env_combo,
            self.case_combo,
        ):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(10)
            cb.setMinimumWidth(0)

        ws_lay.addWidget(sidebar_card)

        # --- KHU VUC PHAI: 3 TAB CHINH + BUONG 3D OPENGL ---
        self.tabs = QTabWidget()
        self.tabs.setObjectName("WorkspaceTabs")
        self.tabs.addTab(self._build_tab_bench(), "Sa bàn 3D && Tạo khóa BB84")
        self.chat_panel = ChatPanelWidget(self.ctrl)
        self.tabs.addTab(self.chat_panel, "Nhắn tin && Gửi tệp (BB84)")
        self.tabs.addTab(self._build_tab_logs(), "Nhật ký phần cứng && Gói tin LAN (0)")
        ws_lay.addWidget(self.tabs, stretch=1)
        outer.addWidget(ws, stretch=1)

        # Wire signals
        self.btn_role_alice.clicked.connect(lambda: self._switch_role("Alice"))
        self.btn_role_bob.clicked.connect(lambda: self._switch_role("Bob"))
        self.btn_mode_learn.clicked.connect(lambda: self._set_ui_mode("learn"))
        self.btn_mode_lab.clicked.connect(lambda: self._set_ui_mode("lab"))
        self.btn_hw_virtual.clicked.connect(lambda: self._set_hw_mode("virtual"))
        self.btn_hw_real.clicked.connect(lambda: self._set_hw_mode("real"))
        self.virtual_item_combo.currentIndexChanged.connect(self._on_virtual_changed)
        self.virtual_amb_combo.currentIndexChanged.connect(self._on_virtual_changed)
        self.btn_refresh_com.clicked.connect(self._refresh_com_ports)
        self.btn_detect_com.clicked.connect(self._auto_detect_ports)
        self.btn_same_pc.clicked.connect(self._fill_same_pc_ip)
        self.btn_connect_lan.clicked.connect(self._toggle_lan_connection)
        self.btn_diag_lan.clicked.connect(self._open_lan_diagnostics)
        self.btn_quick_80.toggled.connect(lambda on: self.nbits_spin.setValue(80 if on else 120))
        self.nbits_spin.valueChanged.connect(lambda v: (self.btn_quick_80.blockSignals(True), self.btn_quick_80.setChecked(v == 80), self.btn_quick_80.blockSignals(False)))
        self.env_combo.currentIndexChanged.connect(self._on_env_profile_changed)
        self.btn_start_bb84.clicked.connect(self._start_bb84_clicked)
        self.btn_stop.clicked.connect(self.ctrl.cancel_active_task)
        self.btn_save_tn5.clicked.connect(self.ctrl.request_tn5_export)
        self._refresh_com_ports()

    def _build_tab_bench(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # Thanh Huong dan tich hop theo ngu canh (co Skip & nut '?')
        self.coach_strip = StepCoachStrip()
        self.coach_strip.open_minilab_requested.connect(lambda: self._open_minilab_dialog(0))
        lay.addWidget(self.coach_strip)

        # BUONG QUANG HOC TOI (LAT CAT 3D OPENGL + 3 KPI)
        hero = QFrame()
        hero.setObjectName("HeroChamber")
        add_hard_shadow(hero, dy=4)
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.setSpacing(8)

        # Hang buoc 5 giai doan + Den bao Xanh/Vang/Do
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.step_pills: List[QLabel] = []
        for title in ("1 Kết nối", "2 Đo BB84", "3 Kiểm kênh", "4 Parity", "5 AES-256"):
            lbl = QLabel(title)
            lbl.setObjectName("HeroStep")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setProperty("stepState", "idle")
            top_row.addWidget(lbl, stretch=1)
            self.step_pills.append(lbl)

        self.status_banner = QLabel("SẴN SÀNG  |  Chưa chạy phiên đo")
        self.status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_banner.setMinimumWidth(290)
        self.status_banner.setFixedHeight(38)
        self.status_banner.setStyleSheet(banner_css("#EEF0FA", "#080B33", "#080B33"))
        top_row.addWidget(self.status_banner)
        hl.addLayout(top_row)

        # Giua: Lat cat 3D OpenGL GPU (trai) + 3 the KPI co nut '?' (phai)
        mid = QHBoxLayout()
        mid.setSpacing(10)

        gl_wrap = QVBoxLayout()
        gl_wrap.setSpacing(5)
        self.bench_3d = OpenGLBenchWidget(cutaway_default=True)
        gl_wrap.addWidget(self.bench_3d, stretch=1)

        gl_bar = QHBoxLayout()
        gl_bar.setSpacing(5)
        self.btn_cutaway = QPushButton("Lát cắt 3D: BẬT")
        self.btn_cutaway.setObjectName("SoftCobaltBtn")
        self.btn_cutaway.setCheckable(True)
        self.btn_cutaway.setChecked(True)
        self.btn_cutaway.clicked.connect(self._toggle_cutaway)

        btn_cam_live = QPushButton("Góc chính")
        btn_cam_live.clicked.connect(lambda: self.bench_3d.apply_preset("live"))
        btn_cam_iso = QPushButton("Tổng thể")
        btn_cam_iso.clicked.connect(lambda: self.bench_3d.apply_preset("iso"))
        btn_cam_top = QPushButton("Từ trên")
        btn_cam_top.clicked.connect(lambda: self.bench_3d.apply_preset("top"))
        btn_full_3d = QPushButton("32 chi tiết 3D...")
        btn_full_3d.setObjectName("SoftCobaltBtn")
        btn_full_3d.clicked.connect(self._open_full_3d_dialog)

        self.live_angle_lbl = QLabel("Alice: 0° | Bob: 0° | Laser: 255")
        self.live_angle_lbl.setStyleSheet("color: #FFD43B; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 700;")

        gl_bar.addWidget(self.btn_cutaway)
        gl_bar.addWidget(btn_cam_live)
        gl_bar.addWidget(btn_cam_iso)
        gl_bar.addWidget(btn_cam_top)
        gl_bar.addWidget(btn_full_3d)
        gl_bar.addStretch(1)
        gl_wrap.addLayout(gl_bar)
        gl_wrap.addWidget(self.live_angle_lbl)
        mid.addLayout(gl_wrap, stretch=3)

        kpi_col = QVBoxLayout()
        kpi_col.setSpacing(7)
        q_card, self.kpi_qber_val, self.kpi_qber_sub, self.qber_bar = self._make_kpi_card(
            "QBER MẪU (LỖI BIT)",
            "— %",
            f"Ngưỡng cho phép: ≤ {DEFAULT_T_Q:.0f}%",
            "QBER là tỷ lệ % bit sai khi đối chiếu mẫu công khai.\n• Kênh sạch: 2–6%\n• Có kính Eve góc lệch mạnh (45°, 90°): tăng vọt 20–50% → Đèn Đỏ!",
            with_bar=True,
            accent="#FFD43B",
            minilab_tab=0,
        )
        l_card, self.kpi_l_val, self.kpi_l_sub, self.l_bar = self._make_kpi_card(
            "MỨC SÁNG L (BIT 0)",
            "— %",
            f"Ngưỡng an toàn: ≥ {DEFAULT_T_L * 100:.0f}%",
            "Tỉ số cường độ sáng đo được (đã trừ nền tối ADC_dark) so với mức chuẩn.\n• Vật cản che tia: L < 24% → Đèn Vàng.\n• Góc điểm mù Eve 22,5°: QBER vẫn thấp, NHƯNG L tụt còn ~65–73% < 78% → Đèn Đỏ!",
            with_bar=True,
            accent="#6FE3B4",
            minilab_tab=1,
        )
        k_card, self.kpi_key_val, self.kpi_key_sub, _ = self._make_kpi_card(
            "KHÓA BÍ MẬT & PARITY",
            "— bit",
            "Sifting + sửa lỗi + SHA-256",
            "Hai máy chỉ gửi tên nhóm (+/×) qua LAN để giữ các bit trùng nhóm, sửa nốt sai lệch bằng Parity rồi băm SHA-256 ra khóa AES-256-GCM. Khóa gốc KHÔNG BAO GIỜ truyền qua Wi-Fi!",
            with_bar=False,
            accent="#8F9BFF",
            minilab_tab=2,
        )
        kpi_col.addWidget(q_card, stretch=1)
        kpi_col.addWidget(l_card, stretch=1)
        kpi_col.addWidget(k_card, stretch=1)
        kpi_wrap = QWidget()
        kpi_wrap.setMinimumWidth(256)
        kpi_wrap.setMaximumWidth(308)
        kpi_wrap.setLayout(kpi_col)
        kpi_col.setContentsMargins(0, 0, 0, 0)
        mid.addWidget(kpi_wrap, stretch=2)
        hl.addLayout(mid, stretch=1)
        lay.addWidget(hero, stretch=3)

        # Khung phan tich ket qua & thao tac tiep theo
        res_card = QFrame()
        res_card.setObjectName("LightCard")
        rl = QVBoxLayout(res_card)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(6)

        r_hdr = QHBoxLayout()
        self.result_title = QLabel("Sẵn sàng mô phỏng BB84 trên sa bàn 3D & phần cứng thật")
        self.result_title.setStyleSheet("font-size: 13.5px; font-weight: 800; color: #080B33;")
        r_hdr.addWidget(self.result_title, stretch=1)
        r_hdr.addWidget(
            ConceptHelpButton(
                "Chồng chập lượng tử & BB84",
                "Tại sao không thể nghe lén mà không để lại dấu vết?\n\n"
                "• Khi Alice đặt góc 45°, trạng thái ánh sáng là chồng chập của 0° và 90°: |45°⟩ = 1/√2|0°⟩ + 1/√2|90°⟩.\n"
                "• Nếu Bob hoặc Eve đo sai cơ sở (+ 0°), kết quả rơi vào ranh giới 50/50 ngẫu nhiên.\n"
                "• Bất kỳ kính phân cực lạ nào chèn giữa đường truyền đều làm lệch QBER hoặc giảm độ sáng L.\n\n"
                "(Lưu ý: Mô hình dùng laser đỏ phổ thông để mô phỏng quy tắc BB84 phục vụ học tập STEM.)",
                with_minilab=True,
                on_minilab=lambda: self._open_minilab_dialog(0),
            )
        )
        rl.addLayout(r_hdr)

        self.result_hint = QLabel(
            "Chọn 'Sa bàn Giả lập' (để test ngay không cần cắm mạch) hoặc 'ESP32-C3 thật'. "
            "Khi kênh Đèn Xanh, chuyển sang tab 'Nhắn tin & Gửi tệp (BB84)' để gửi tin nhắn và ảnh mã hóa AES-256-GCM."
        )
        self.result_hint.setWordWrap(True)
        self.result_hint.setStyleSheet("font-size: 12px; color: #232A52;")
        rl.addWidget(self.result_hint)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        btn_go_chat = QPushButton("Qua tab Nhắn tin && Gửi tệp →")
        btn_go_chat.setObjectName("SoftCobaltBtn")
        btn_go_chat.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        btn_show_coach = QPushButton("Hiện lại hướng dẫn")
        btn_show_coach.clicked.connect(self.coach_strip.show_again)
        foot.addWidget(btn_go_chat)
        foot.addWidget(btn_show_coach)
        foot.addStretch(1)
        rl.addLayout(foot)

        self.ticker_lbl = QLabel("Sẵn sàng · Kéo chuột trên khung 3D để xoay, cuộn để phóng to/thu nhỏ, click chi tiết để soi.")
        self.ticker_lbl.setStyleSheet(
            "background: #EEF0FA; color: #232A52; border-left: 4px solid #FFD43B; "
            "padding: 5px 9px; font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 600;"
        )
        rl.addWidget(self.ticker_lbl)
        lay.addWidget(res_card, stretch=1)
        return w

    def _build_tab_logs(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        sp = QSplitter(Qt.Orientation.Horizontal)

        c1 = QFrame()
        c1.setObjectName("DarkSubCard")
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(10, 9, 10, 10)
        h1 = QHBoxLayout()
        t1 = QLabel("NHẬT KÝ PHẦN CỨNG & GIAO THỨC BB84")
        t1.setObjectName("DarkCardEyebrow")
        b1 = QPushButton("Xóa")
        h1.addWidget(t1)
        h1.addStretch(1)
        h1.addWidget(b1)
        l1.addLayout(h1)
        self.log_console = QPlainTextEdit()
        self.log_console.setObjectName("LogConsole")
        self.log_console.setReadOnly(True)
        self.log_console.setMaximumBlockCount(1500)
        b1.clicked.connect(self.log_console.clear)
        l1.addWidget(self.log_console, stretch=1)
        sp.addWidget(c1)

        c2 = QFrame()
        c2.setObjectName("DarkSubCard")
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(10, 9, 10, 10)
        h2 = QHBoxLayout()
        t2 = QLabel("GÓI TIN MẠNG LAN TCP (CHỨNG MINH KHÔNG LỘ KHÓA)")
        t2.setObjectName("DarkCardEyebrow")
        b2 = QPushButton("Xóa")
        h2.addWidget(t2)
        h2.addStretch(1)
        h2.addWidget(b2)
        l2.addLayout(h2)
        self.packet_console = QPlainTextEdit()
        self.packet_console.setObjectName("PacketConsole")
        self.packet_console.setReadOnly(True)
        self.packet_console.setMaximumBlockCount(1500)
        b2.clicked.connect(self.packet_console.clear)
        l2.addWidget(self.packet_console, stretch=1)
        sp.addWidget(c2)

        lay.addWidget(sp, stretch=1)
        return w

    def _make_kpi_card(
        self, title: str, val: str, sub: str, help_txt: str, with_bar: bool, accent: str, minilab_tab: int
    ):
        card = QFrame()
        card.setObjectName("HeroKpiCard")
        card.setStyleSheet(f"QFrame#HeroKpiCard {{ border-left: 4px solid {accent}; }}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(9, 6, 9, 6)
        lay.setSpacing(2)
        top = QHBoxLayout()
        tl = QLabel(title)
        tl.setObjectName("HeroKpiTitle")
        top.addWidget(tl, stretch=1)
        top.addWidget(
            ConceptHelpButton(
                title,
                help_txt,
                with_minilab=True,
                on_minilab=lambda t=minilab_tab: self._open_minilab_dialog(t),
            )
        )
        lay.addLayout(top)
        vl = QLabel(val)
        vl.setObjectName("HeroKpiValue")
        sl = QLabel(sub)
        sl.setObjectName("HeroKpiSub")
        lay.addWidget(vl)
        bar = None
        if with_bar:
            bar = ThresholdBar()
            lay.addWidget(bar)
        lay.addWidget(sl)
        return card, vl, sl, bar

    def _field_lbl(self, txt: str) -> QLabel:
        lbl = QLabel(txt)
        lbl.setObjectName("FieldLabel")
        return lbl

    def _step_header(self, num: str, title: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(7)
        b = QLabel(num)
        b.setObjectName("StepBadge")
        b.setFixedSize(22, 22)
        b.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t = QLabel(title)
        t.setObjectName("SidebarHeading")
        row.addWidget(b)
        row.addWidget(t, stretch=1)
        return row

    def _divider(self) -> QFrame:
        d = QFrame()
        d.setObjectName("StepDivider")
        return d

    # ------------------------------------------------------------------
    # CONTROLLER WIRING
    # ------------------------------------------------------------------

    def _wire_controller(self):
        self.ctrl.log_emitted.connect(self._append_log)
        self.ctrl.packet_emitted.connect(self._append_packet)
        self.ctrl.lan_state_changed.connect(self._on_lan_state_changed)
        self.ctrl.ping_updated.connect(self._on_ping_updated)
        self.ctrl.peer_info_updated.connect(self._on_peer_info)
        self.ctrl.pipeline_step_changed.connect(self._set_pipeline_step)
        self.ctrl.progress_changed.connect(self._on_progress_changed)
        self.ctrl.angle_updated.connect(self._on_angle_updated)
        self.ctrl.laser_pwm_changed.connect(self._on_laser_pwm_updated)
        self.ctrl.channel_result.connect(self._on_channel_result)
        self.ctrl.key_state_changed.connect(self._on_key_state_changed)
        self.ctrl.calib_updated.connect(self._on_calib_updated)
        self.ctrl.busy_changed.connect(self._on_busy_changed)
        self.ctrl.challenge_event.connect(self._on_challenge_event)
        self.ctrl.tn5_saved.connect(lambda p: QMessageBox.information(self, "Đã xuất TN5", f"Đã lưu bảng 12 cột CSV tại:\n{p}"))
        self.ctrl.error_emitted.connect(self._on_ctrl_error)

    # ------------------------------------------------------------------
    # ROLE, MODE, DISCOVERY & DIALOGS
    # ------------------------------------------------------------------

    def _restore_initial_state(self):
        data = load_settings(self.settings_path)
        role = self._initial_role or data.get("last_role", "Alice")
        role = "Bob" if str(role).lower().startswith("bob") else "Alice"
        self._switch_role(role, save=False)
        self._set_ui_mode(self._ui_mode)
        self._refresh_calib_chip()

    def _save_current_role_settings(self):
        role = self.ctrl.role
        vals = {
            "ip": self.ip_input.text().strip(),
            "port": self.port_input.text().strip(),
            "com": self.com_combo.currentText(),
            "hw_mode": self.ctrl.hw_mode,
            "n_bits": self.nbits_spin.value(),
            "wait_ms": self.wait_spin.value(),
            "n_samples": self.samples_spin.value(),
            "laser_pwm": self.pwm_slider.value(),
            "t_q": self.tq_spin.value(),
            "t_l": self.tl_spin.value(),
            "env_profile": self.env_combo.currentData(),
        }
        save_settings_role(self.settings_path, role, vals, last_role=role)

    def _apply_role_settings(self, role: str):
        data = load_settings(self.settings_path).get(role, {})
        default_ip = "0.0.0.0" if role == "Alice" else "127.0.0.1"
        self.ip_input.setText(str(data.get("ip", default_ip)))
        self.port_input.setText(str(data.get("port", "5050")))
        if "n_bits" in data:
            self.nbits_spin.setValue(int(data["n_bits"]))
        if "wait_ms" in data:
            self.wait_spin.setValue(int(data["wait_ms"]))
        if "n_samples" in data:
            self.samples_spin.setValue(int(data["n_samples"]))
        if "laser_pwm" in data:
            self.pwm_slider.setValue(int(data["laser_pwm"]))
        if "t_q" in data:
            self.tq_spin.setValue(int(data["t_q"]))
        if "t_l" in data:
            self.tl_spin.setValue(int(data["t_l"]))
        saved_com = data.get("com")
        if saved_com:
            idx = self.com_combo.findText(str(saved_com))
            if idx >= 0:
                self.com_combo.setCurrentIndex(idx)
        self._set_hw_mode(str(data.get("hw_mode", "virtual")))

    def _stop_discovery_threads(self):
        if self._broadcaster is not None:
            b = self._broadcaster
            self._broadcaster = None
            b.stop()
        if self._listener is not None:
            ls = self._listener
            self._listener = None
            ls.stop()

    def _start_discovery_for_role(self, role: str):
        self._stop_discovery_threads()
        if role == "Bob":
            self._listener = LanDiscoveryListener(self)
            self._listener.peers_updated.connect(self._on_peers_discovered)
            self._listener.start()

    def _switch_role(self, role: str, save: bool = True):
        if save:
            self._save_current_role_settings()
        self.ctrl.set_role(role)
        is_alice = role == "Alice"

        self.btn_role_alice.blockSignals(True)
        self.btn_role_bob.blockSignals(True)
        self.btn_role_alice.setChecked(is_alice)
        self.btn_role_bob.setChecked(not is_alice)
        self.btn_role_alice.blockSignals(False)
        self.btn_role_bob.blockSignals(False)

        self.backdrop.set_role_color(role)
        self.bench_3d.set_active_role(role)
        self.discovery_box.setVisible(not is_alice)
        ips = get_local_lan_ips()
        if is_alice:
            ip_str = ", ".join(ips[:2]) if ips else "chưa có Wi-Fi/LAN"
            self.ip_hint_lbl.setText(f"Alice lắng nghe 0.0.0.0 · IP LAN cho máy Bob: {ip_str}")
            self.btn_connect_lan.setText("Mở trạm chờ LAN")
        else:
            self.ip_hint_lbl.setText("Chọn máy Alice tự dò ở trên hoặc nhập IP LAN máy Alice.")
            self.btn_connect_lan.setText("Kết nối máy Alice")

        self._apply_role_settings(role)
        self._start_discovery_for_role(role)

    def _set_ui_mode(self, mode: str):
        self._ui_mode = "lab" if mode == "lab" else "learn"
        is_lab = self._ui_mode == "lab"
        self.btn_mode_learn.blockSignals(True)
        self.btn_mode_lab.blockSignals(True)
        self.btn_mode_learn.setChecked(not is_lab)
        self.btn_mode_lab.setChecked(is_lab)
        self.btn_mode_learn.blockSignals(False)
        self.btn_mode_lab.blockSignals(False)
        self.lab_params_box.setVisible(is_lab)

    def _set_hw_mode(self, mode: str):
        is_real = mode == "real"
        self.btn_hw_virtual.blockSignals(True)
        self.btn_hw_real.blockSignals(True)
        self.btn_hw_virtual.setChecked(not is_real)
        self.btn_hw_real.setChecked(is_real)
        self.btn_hw_virtual.blockSignals(False)
        self.btn_hw_real.blockSignals(False)

        self.virtual_box.setVisible(not is_real)
        self.real_box.setVisible(is_real)
        self.ctrl.set_hw_mode("real" if is_real else "virtual", self.com_combo.currentText())
        if self._broadcaster is not None:
            try:
                p = int(self.port_input.text().strip())
            except ValueError:
                p = 5050
            self._broadcaster.update_meta(p, self.ctrl.hw_mode)
        self._on_virtual_changed()

    def _on_virtual_changed(self):
        if self.ctrl.hw_mode == "virtual":
            amb = str(self.virtual_amb_combo.currentData() or "classroom")
            item = str(self.virtual_item_combo.currentData() or "clean")
            self.ctrl.sync_virtual_settings(amb, item, laser_pwm=self.pwm_slider.value(), broadcast=True)
            self.bench_3d.set_channel_item(item)
        else:
            self.bench_3d.set_channel_item("clean")

    def _on_pwm_slider_changed(self, val: int):
        self.pwm_val_lbl.setText(str(val))
        self.ctrl.sync_virtual_settings(
            self.ctrl.virtual_cfg.ambient_mode,
            self.ctrl.virtual_cfg.channel_item,
            laser_pwm=val,
            broadcast=True,
        )

    def _refresh_com_ports(self):
        cur = self.com_combo.currentText()
        ports = list_available_ports()
        self.com_combo.clear()
        if ports:
            self.com_combo.addItems(ports)
            if cur in ports:
                self.com_combo.setCurrentText(cur)
        else:
            self.com_combo.addItem("(Chưa cắm ESP32)")
        if self.ctrl.hw_mode == "real":
            self.ctrl.set_hw_mode("real", self.com_combo.currentText())

    def _auto_detect_ports(self):
        self.btn_detect_com.setEnabled(False)
        self.btn_detect_com.setText("Đang dò ESP32...")
        self._detect_worker = AutoDetectComWorker(self)
        self._detect_worker.finished_detect.connect(self._on_ports_detected)
        self._detect_worker.error_occurred.connect(lambda e: (self.btn_detect_com.setEnabled(True), self.btn_detect_com.setText("Tự dò ESP32-C3 (COM)"), self._append_log(f"[COM] {e}")))
        self._detect_worker.start()

    def _on_ports_detected(self, res: dict):
        self.btn_detect_com.setEnabled(True)
        self.btn_detect_com.setText("Tự dò ESP32-C3 (COM)")
        self._refresh_com_ports()
        found = res.get("alice") if self.ctrl.role == "Alice" else res.get("bob")
        if found:
            self.com_combo.setCurrentText(str(found))
            self.ctrl.set_hw_mode("real", str(found))
            self._append_log(f"[COM] Tự nhận diện {self.ctrl.role} tại {found}.")
        else:
            self._append_log("[COM] Chưa thấy ESP32 phù hợp. Có thể dùng Sa bàn Giả lập để chạy thử ngay.")

    def _on_peers_discovered(self, peers: List[dict]):
        self.peer_combo.blockSignals(True)
        self.peer_combo.clear()
        if not peers:
            self.peer_combo.addItem("(Đang tìm máy Alice trong LAN...)", None)
        else:
            for p in peers:
                mode_tag = "Giả lập" if p.get("hw_mode") == "virtual" else "ESP32"
                self.peer_combo.addItem(f"{p['name']} · {p['ip']}:{p['port']} ({mode_tag})", p)
        self.peer_combo.blockSignals(False)
        if peers and not self.ctrl.is_connected():
            first = peers[0]
            self.ip_input.setText(str(first["ip"]))
            self.port_input.setText(str(first["port"]))

    def _on_discovered_peer_chosen(self, idx: int):
        p = self.peer_combo.itemData(idx)
        if isinstance(p, dict):
            self.ip_input.setText(str(p["ip"]))
            self.port_input.setText(str(p["port"]))

    def _fill_same_pc_ip(self):
        self.ip_input.setText("0.0.0.0" if self.ctrl.role == "Alice" else "127.0.0.1")
        self.port_input.setText("5050")

    def _toggle_lan_connection(self):
        if self.ctrl.net is not None:
            if self._broadcaster is not None:
                b = self._broadcaster
                self._broadcaster = None
                b.stop()
            self.ctrl.disconnect_lan()
            return
        try:
            port = int(self.port_input.text().strip())
            if not (1024 <= port <= 65535):
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "Sai Port", "Port TCP phải từ 1024 đến 65535.")
            return
        ip = self.ip_input.text().strip()
        if self.ctrl.role == "Bob" and ip in ("", "0.0.0.0"):
            QMessageBox.warning(self, "Thiếu IP Alice", "Bob cần nhập IP LAN máy Alice (hoặc bấm 'Cùng máy').")
            return
        self._save_current_role_settings()
        if self.ctrl.role == "Alice":
            if self._broadcaster is not None:
                self._broadcaster.stop()
            self._broadcaster = LanDiscoveryBroadcaster(port, hw_mode=self.ctrl.hw_mode, parent=self)
            self._broadcaster.start()
        self.ctrl.connect_lan(ip, port)

    def _open_lan_diagnostics(self):
        try:
            port = int(self.port_input.text().strip())
        except ValueError:
            port = 5050
        LanDiagnosticsDialog(self.ctrl.role, self.ip_input.text().strip(), port, self).exec()

    def _open_calibration_wizard(self):
        dlg = CalibrationWizardDialog(self.ctrl, self)
        dlg.apply_profile_requested.connect(self._apply_profile_key)
        dlg.exec()
        self.pwm_slider.setValue(self.ctrl.laser_pwm)
        self._refresh_calib_chip()

    def _open_circuit_dialog(self):
        CircuitDiagramsDialog(self).exec()

    def _open_minilab_dialog(self, initial_tab: int = 0):
        dlg = StemMiniLabDialog(self._completed_challenges, initial_tab=initial_tab, parent=self)
        dlg.try_scenario_requested.connect(self._on_try_stem_scenario)
        dlg.exec()

    def _open_full_3d_dialog(self):
        Model3DInspectorDialog(self).exec()

    def _toggle_cutaway(self, on: bool):
        self.bench_3d.set_cutaway(on)
        self.btn_cutaway.setText("Lát cắt 3D: BẬT" if on else "Lát cắt 3D: TẮT")

    def _apply_profile_key(self, key: str):
        for idx in range(self.env_combo.count()):
            if self.env_combo.itemData(idx) == key:
                self.env_combo.setCurrentIndex(idx)
                break

    def _on_env_profile_changed(self):
        key = self.env_combo.currentData()
        for _, p_key, w_ms, n_smp, tq, tl in ENVIRONMENT_PROFILES:
            if p_key == key:
                self.wait_spin.setValue(w_ms)
                self.samples_spin.setValue(n_smp)
                self.tq_spin.setValue(tq)
                self.tl_spin.setValue(tl)
                self.kpi_qber_sub.setText(f"Ngưỡng cho phép: ≤ {tq}%")
                self.kpi_l_sub.setText(f"Ngưỡng an toàn: ≥ {tl}%")
                break

    def _start_bb84_clicked(self):
        self._save_current_role_settings()
        if self.ctrl.hw_mode == "real":
            self.ctrl.set_hw_mode("real", self.com_combo.currentText())
        self.ctrl.laser_pwm = self.pwm_slider.value()
        self.bench_3d.set_channel_state("IDLE", None)
        self.kpi_qber_val.setText("— %")
        self.kpi_l_val.setText("— %")
        self.kpi_key_val.setText("— bit")
        self.coach_strip.set_stage("bb84")
        self.ctrl.start_bb84_session(
            n_rounds=self.nbits_spin.value(),
            wait_ms=self.wait_spin.value(),
            n_samples=self.samples_spin.value(),
            t_q=float(self.tq_spin.value()),
            t_l=self.tl_spin.value() / 100.0,
            condition_tag=str(self.case_combo.currentData() or "lan_demo"),
        )

    def _on_try_stem_scenario(self, scenario: str):
        self.tabs.setCurrentIndex(0)
        if self.ctrl.hw_mode == "virtual":
            for idx in range(self.virtual_item_combo.count()):
                if self.virtual_item_combo.itemData(idx) == scenario:
                    self.virtual_item_combo.setCurrentIndex(idx)
                    break
        self._append_log(f"[Thử thách STEM] Đã chọn tình huống '{scenario}'. Bấm 'Bắt đầu tạo khóa BB84' để chạy!")

    # ------------------------------------------------------------------
    # CONTROLLER SIGNAL HANDLERS
    # ------------------------------------------------------------------

    def _on_angle_updated(self, role: str, ang: int):
        self.bench_3d.set_angle(role, ang)
        a = int(round(self.bench_3d._target_alice_deg))
        b = int(round(self.bench_3d._target_bob_deg))
        self.live_angle_lbl.setText(f"Alice: {a}° | Bob: {b}° | Laser: {self.bench_3d._laser_pwm}")

    def _on_laser_pwm_updated(self, pwm: int):
        self.bench_3d.set_laser_pwm(pwm)
        a = int(round(self.bench_3d._target_alice_deg))
        b = int(round(self.bench_3d._target_bob_deg))
        self.live_angle_lbl.setText(f"Alice: {a}° | Bob: {b}° | Laser: {pwm}")

    def _on_lan_state_changed(self, state: str, detail: str):
        if state == "connected":
            self.lan_chip.setText(f"LAN: Đã ghép ({detail})")
            self.lan_chip.setObjectName("LanChipOk")
            self.btn_connect_lan.setText("Ngắt kết nối LAN")
            self.btn_start_bb84.setEnabled(not self.ctrl.is_busy())
            self.progress_bar.setFormat("Đã ghép LAN — Sẵn sàng tạo khóa BB84")
            self._set_pipeline_step(0, False)
            self.coach_strip.set_stage("calib")
        elif state in ("listening", "connecting"):
            self.lan_chip.setText(f"{'Chờ Bob' if state == 'listening' else 'Đang nối'} · {detail}")
            self.lan_chip.setObjectName("LanChipWarn")
            self.btn_connect_lan.setText("Hủy chờ LAN")
            self.btn_start_bb84.setEnabled(False)
            self.progress_bar.setFormat("Đang chờ ghép đôi LAN 2 máy...")
        else:
            self.lan_chip.setText("LAN: Chưa nối")
            self.lan_chip.setObjectName("LanChipOff")
            self.btn_connect_lan.setText("Mở trạm chờ LAN" if self.ctrl.role == "Alice" else "Kết nối máy Alice")
            self.btn_start_bb84.setEnabled(False)
            self.progress_bar.setFormat("Ghép đôi 2 máy LAN để bắt đầu")
            self.coach_strip.set_stage("lan")
        self.lan_chip.style().unpolish(self.lan_chip)
        self.lan_chip.style().polish(self.lan_chip)

    def _on_ping_updated(self, rtt_ms: float):
        if self.ctrl.is_connected():
            peer = self.ctrl.peer_info.get("hostname", "LAN")
            self.lan_chip.setText(f"LAN {peer} · {rtt_ms:.1f}ms")

    def _on_peer_info(self, info: dict):
        if self.ctrl.is_connected():
            self.lan_chip.setText(f"Đã ghép {info.get('role', '')} ({info.get('hostname', '')})")

    def _set_pipeline_step(self, active_idx: int, failed: bool = False):
        for i, lbl in enumerate(self.step_pills):
            if active_idx < 0:
                st = "idle"
            elif i < active_idx:
                st = "done"
            elif i == active_idx:
                st = "error" if failed else ("done" if active_idx >= len(self.step_pills) - 1 else "active")
            else:
                st = "idle"
            lbl.setProperty("stepState", st)
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

    def _on_progress_changed(self, val: int, mx: int, label: str):
        self.progress_bar.setMaximum(max(1, mx))
        self.progress_bar.setValue(val)
        self.progress_bar.setFormat(f"{label} (%p%)")

    def _on_busy_changed(self, busy: bool, task_name: str):
        self.btn_start_bb84.setEnabled((not busy) and self.ctrl.is_connected())
        self.btn_stop.setEnabled(busy)
        self.btn_start_bb84.setText(f"Đang chạy: {task_name}" if busy else "Bắt đầu tạo khóa BB84")

    def _on_channel_result(self, info: dict):
        status = str(info["status"])
        qber = float(info["qber"])
        mean_l = float(info["mean_l"])
        tq = float(info.get("t_q", DEFAULT_T_Q))
        tl = float(info.get("t_l", DEFAULT_T_L))

        self.bench_3d.set_channel_state(status, mean_l)
        self.kpi_qber_val.setText(f"{qber:.1f} %")
        self.kpi_l_val.setText(f"{mean_l * 100:.0f} %")
        self.qber_bar.set_value(min(1.0, qber / 50.0), min(1.0, tq / 50.0), status)
        self.l_bar.set_value(min(1.0, mean_l), tl, status)

        if status == "GREEN":
            self.status_banner.setStyleSheet(banner_css("#6FE3B4", "#080B33", "#080B33"))
            self.status_banner.setText(f"ĐÈN XANH  |  QBER {qber:.1f}% · Sáng {mean_l * 100:.0f}%")
            self.coach_strip.set_stage("result_green")
        elif status == "YELLOW":
            self.status_banner.setStyleSheet(banner_css("#FFD43B", "#080B33", "#080B33"))
            self.status_banner.setText(f"ĐÈN VÀNG  |  Vật cản che tia (L = {mean_l * 100:.0f}%)")
            self.coach_strip.set_stage("result_yellow")
        else:
            self.status_banner.setStyleSheet(banner_css("#FF2E55", "#FFFFFF", "#080B33"))
            self.status_banner.setText("ĐÈN ĐỎ  |  Nghi ngờ Eve · ĐÃ HỦY KHÓA!")
            self.coach_strip.set_stage("result_red")

        self.result_title.setText(str(info.get("title", "")))
        self.result_hint.setText(str(info.get("hint", "")))
        self.btn_save_tn5.setEnabled(self.ctrl.role == "Bob")

    def _on_key_state_changed(self, active: bool, n_bits: int, fp: str, reason: str):
        if active:
            self.kpi_key_val.setText(f"{n_bits} bit")
            self.kpi_key_sub.setText(f"Khóa #{fp} · AES-256-GCM")
        else:
            self.kpi_key_val.setText("Đã khóa")
            self.kpi_key_sub.setText(reason[:46])

    def _on_calib_updated(self, _calib: dict, _analysis: dict):
        self._refresh_calib_chip()

    def _on_challenge_event(self, key: str):
        if key in self._completed_challenges:
            self._completed_challenges[key] = True

    def _refresh_calib_chip(self):
        cal = self.ctrl.calib_2d
        if cal and cal.get("per_bob_angle"):
            self.calib_btn_chip.setText(f"Hiệu chuẩn 2D (I_dark={cal.get('i_dark_cal', 0):.0f})")
        else:
            self.calib_btn_chip.setText("Hiệu chuẩn: Chưa quét")

    def _append_log(self, text: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_console.appendPlainText(f"[{ts}] {text}")
        self.ticker_lbl.setText(f"[{ts}] {text}")

    def _append_packet(self, direction: str, msg: dict, nbytes: int):
        self._packet_count += 1
        self.tabs.setTabText(2, f"Nhật ký phần cứng && Gói tin LAN ({self._packet_count})")
        ts = datetime.now().strftime("%H:%M:%S")
        safe = dict(msg)
        if "ciphertext_hex" in safe and len(str(safe["ciphertext_hex"])) > 64:
            safe["ciphertext_hex"] = str(safe["ciphertext_hex"])[:64] + f"...({len(str(safe['ciphertext_hex'])) // 2} B)"
        self.packet_console.appendPlainText(f"[{ts}] {direction} ({nbytes} B): {json.dumps(safe, ensure_ascii=False)}")

    def _on_ctrl_error(self, msg: str):
        self.ticker_lbl.setText(f"[Cảnh báo] {msg}")

    def closeEvent(self, event):
        self._save_current_role_settings()
        self._stop_discovery_threads()
        self.ctrl.disconnect_lan()
        super().closeEvent(event)
