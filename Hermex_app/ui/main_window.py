"""Cua so chinh Hermex Studio v3: Bo cuc Hybrid gon gang + Sa ban 2D xoay kinh + Game 4 Man + Menu Ky thuat."""
from datetime import datetime
import json
import os
import random
import socket
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction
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
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QToolButton,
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
from .bb84_game import BB84GameController
from .calibration_wizard import CalibrationWizardDialog
from .chat_panel import ChatPanelWidget
from .circuit_viewer import CircuitDiagramsDialog
from .help_coach import ConceptHelpButton, StemMiniLabDialog
from .optical_bench_2d import OpticalBench2DWidget
from .optical_bench_3d import Model3DInspectorDialog
from .theme import (
    HERMEX_SHARP_QSS,
    HermexLogoWidget,
    RoleBackdrop,
    ThresholdBar,
    add_hard_shadow,
    banner_css,
    build_hermex_icon,
)


def _find_free_localhost_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class LanDiagnosticsDialog(QDialog):
    """Hop kiem tra ket noi mang 2 may LAN va lenh mo cong Windows Firewall."""

    def __init__(self, role: str, ip_text: str, port: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Kiểm tra mạng LAN 2 máy & Tường lửa")
        self.resize(620, 440)
        res = run_lan_diagnostics(role, ip_text, port)
        self._ps_cmd = str(res["firewall_ps_command"])

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        h = QLabel(f"KẾT QUẢ KIỂM TRA MẠNG ({role.upper()} · Cổng {port})")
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
        fl.addWidget(QLabel("Nếu 2 máy khác nhau không thấy nhau, mở PowerShell (Admin) dán lệnh này:"))
        cmd_edit = QLineEdit(self._ps_cmd)
        cmd_edit.setReadOnly(True)
        copy_btn = QPushButton("Chép lệnh mở cổng Firewall")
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
        QMessageBox.information(self, "Đã chép", "Đã sao chép lệnh mở cổng Firewall.")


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
        self._show_logs_tab = False
        self._pending_solo_action: Optional[str] = None  # "start_bb84" | None
        self._solo_peer: Optional[HermexSessionController] = None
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

        self.setWindowTitle("HERMEX Studio — Trải nghiệm Khóa Lượng Tử Ánh Sáng BB84")
        self.setWindowIcon(build_hermex_icon())
        self.resize(1340, 820)
        self.setMinimumSize(1040, 660)
        self.setStyleSheet(HERMEX_SHARP_QSS)

        self._build_ui()
        self._wire_controller()
        self._restore_initial_state()

    # ------------------------------------------------------------------
    # XAY DUNG GIAO DIEN HYBRID GON GANG · VUONG VUC SAC NET
    # ------------------------------------------------------------------
    def _build_ui(self):
        self.backdrop = RoleBackdrop()
        self.backdrop.setObjectName("CentralRoot")
        self.setCentralWidget(self.backdrop)
        outer = QVBoxLayout(self.backdrop)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # === TOP BAR NAVY + VIEN VANG (TOI GIAN CHI 4 CUM) ===
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(62)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(14, 8, 14, 8)
        tb.setSpacing(8)

        tb.addWidget(HermexLogoWidget())
        b_title = QLabel("HERMEX")
        b_title.setObjectName("BrandTitle")
        tb.addWidget(b_title)
        b_sub = QLabel("Khóa ánh sáng BB84")
        b_sub.setObjectName("BrandSub")
        tb.addWidget(b_sub)
        tb.addSpacing(4)

        # Vai tro Alice / Bob
        role_seg = QFrame()
        role_seg.setObjectName("RoleSegment")
        rl = QHBoxLayout(role_seg)
        rl.setContentsMargins(2, 2, 2, 2)
        rl.setSpacing(2)
        self.btn_role_alice = QPushButton("Máy Alice (Gửi)")
        self.btn_role_alice.setObjectName("RoleSegAlice")
        self.btn_role_alice.setCheckable(True)
        self.btn_role_alice.setChecked(True)
        self.btn_role_bob = QPushButton("Máy Bob (Nhận)")
        self.btn_role_bob.setObjectName("RoleSegBob")
        self.btn_role_bob.setCheckable(True)
        rl.addWidget(self.btn_role_alice)
        rl.addWidget(self.btn_role_bob)
        tb.addWidget(role_seg)

        tb.addStretch(1)

        self.lan_chip = QLabel("Chưa nối · Bấm Thử 1 mình hoặc Nối 2 máy")
        self.lan_chip.setObjectName("LanChipOff")
        tb.addWidget(self.lan_chip)

        self.btn_minilab = QPushButton("? Khám phá")
        self.btn_minilab.setObjectName("TopUtilBtn")
        self.btn_minilab.clicked.connect(lambda: self._open_minilab_dialog(0))
        tb.addWidget(self.btn_minilab)

        # Nut Menu Ky thuat gom moi thu chuyen sau vao 1 cho gon mat
        self.btn_tech_menu = QToolButton()
        self.btn_tech_menu.setObjectName("TopUtilBtn")
        self.btn_tech_menu.setText("⚙ Kỹ thuật ▾")
        self.btn_tech_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        tech_menu = QMenu(self.btn_tech_menu)

        self.act_lab_mode = QAction("Hiện bảng chỉnh KHKT (ms, PWM, Xuất CSV)", self, checkable=True)
        self.act_lab_mode.setChecked(self._ui_mode == "lab")
        self.act_lab_mode.triggered.connect(lambda on: self._set_ui_mode("lab" if on else "learn"))
        tech_menu.addAction(self.act_lab_mode)

        act_calib = QAction("Đo ánh sáng phòng (3 bước nhanh)...", self)
        act_calib.triggered.connect(self._open_calibration_wizard)
        tech_menu.addAction(act_calib)

        act_diag = QAction("Kiểm tra mạng LAN & Tường lửa...", self)
        act_diag.triggered.connect(self._open_lan_diagnostics)
        tech_menu.addAction(act_diag)

        tech_menu.addSeparator()

        act_svg = QAction("Xem Sơ đồ mạch điện & Linh kiện (4 SVG)...", self)
        act_svg.triggered.connect(self._open_circuit_dialog)
        tech_menu.addAction(act_svg)

        act_3d = QAction("Xem Mô hình cơ khí 3D (32 chi tiết)...", self)
        act_3d.triggered.connect(self._open_full_3d_dialog)
        tech_menu.addAction(act_3d)

        tech_menu.addSeparator()

        self.act_logs_tab = QAction("Hiện Tab Nhật ký kỹ thuật", self, checkable=True)
        self.act_logs_tab.setChecked(False)
        self.act_logs_tab.triggered.connect(self._toggle_logs_tab)
        tech_menu.addAction(self.act_logs_tab)

        self.btn_tech_menu.setMenu(tech_menu)
        tb.addWidget(self.btn_tech_menu)
        outer.addWidget(top_bar)

        # === KHONG GIAN CHINH ===
        ws = QWidget()
        ws_lay = QHBoxLayout(ws)
        ws_lay.setContentsMargins(14, 12, 14, 14)
        ws_lay.setSpacing(14)

        # --- COT TRAI GON NHE (DUNG 3 BUOC DE QUET BANG MAT) ---
        sidebar_card = QFrame()
        sidebar_card.setObjectName("SidebarCard")
        sidebar_card.setFixedWidth(332)
        add_hard_shadow(sidebar_card, dy=5)
        sb_outer = QVBoxLayout(sidebar_card)
        sb_outer.setContentsMargins(11, 10, 11, 10)
        sb_outer.setSpacing(8)

        sb_scroll = QScrollArea()
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_inner = QWidget()
        sb_inner.setMaximumWidth(302)
        sb = QVBoxLayout(sb_inner)
        sb.setContentsMargins(0, 0, 4, 0)
        sb.setSpacing(8)
        sb_scroll.setWidget(sb_inner)
        sb_outer.addWidget(sb_scroll, stretch=1)

        # BUOC 1: CHON CACH CHAY
        sb.addLayout(self._step_header("1", "CHỌN CÁCH CHẠY"))
        hw_row = QHBoxLayout()
        hw_row.setSpacing(6)
        self.btn_hw_virtual = QPushButton("Thử trên máy")
        self.btn_hw_virtual.setObjectName("SoftCobaltBtn")
        self.btn_hw_virtual.setCheckable(True)
        self.btn_hw_virtual.setChecked(True)
        self.btn_hw_real = QPushButton("Cắm ESP32")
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
        vl.addWidget(self._field_lbl("Thử đặt vào tia sáng:"))
        self.virtual_item_combo = QComboBox()
        for key, text in VIRTUAL_CHANNEL_ITEMS:
            self.virtual_item_combo.addItem(text, key)
        vl.addWidget(self.virtual_item_combo)
        sb.addWidget(self.virtual_box)

        self.real_box = QFrame()
        self.real_box.setObjectName("SoftBox")
        rl_hw = QVBoxLayout(self.real_box)
        rl_hw.setContentsMargins(8, 7, 8, 7)
        rl_hw.setSpacing(5)
        com_row = QHBoxLayout()
        self.com_combo = QComboBox()
        self.btn_refresh_com = QPushButton("Làm mới")
        self.btn_refresh_com.setMaximumWidth(78)
        com_row.addWidget(self.com_combo, stretch=1)
        com_row.addWidget(self.btn_refresh_com)
        hw_act = QHBoxLayout()
        self.btn_detect_com = QPushButton("Tự dò mạch")
        self.btn_detect_com.setObjectName("SoftCobaltBtn")
        self.btn_calib_short = QPushButton("Đo sáng phòng")
        self.btn_calib_short.clicked.connect(self._open_calibration_wizard)
        hw_act.addWidget(self.btn_detect_com, stretch=1)
        hw_act.addWidget(self.btn_calib_short)
        rl_hw.addLayout(com_row)
        rl_hw.addLayout(hw_act)
        self.real_box.setVisible(False)
        sb.addWidget(self.real_box)

        # BUOC 2: NOI 2 MAY (GIU RO RANG LAN + NUT THU 1 MINH)
        sb.addWidget(self._divider())
        sb.addLayout(self._step_header("2", "NỐI 2 MÁY (LAN)"))

        self.discovery_box = QFrame()
        self.discovery_box.setObjectName("SoftBox")
        dl = QVBoxLayout(self.discovery_box)
        dl.setContentsMargins(8, 6, 8, 6)
        dl.setSpacing(4)
        dl.addWidget(self._field_lbl("Máy Alice trong Wi-Fi:"))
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
        self.port_input.setFixedWidth(56)
        self.btn_same_pc = QPushButton("Cùng máy")
        self.btn_same_pc.setToolTip("Điền nhanh 127.0.0.1 khi mở 2 cửa sổ trên cùng 1 máy")
        net_grid.addWidget(self._field_lbl("Địa chỉ IP"), 0, 0)
        net_grid.addWidget(self._field_lbl("Cổng"), 0, 1)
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
        self.btn_connect_lan = QPushButton("Mở phòng chờ")
        self.btn_connect_lan.setObjectName("SoftCobaltBtn")
        self.btn_solo_demo = QPushButton("Thử 1 mình")
        self.btn_solo_demo.setToolTip("Chạy ngay với trạm đối tác ảo trên 1 máy (không cần mở 2 cửa sổ)")
        self.btn_solo_demo.clicked.connect(self._toggle_solo_demo)
        lan_btns.addWidget(self.btn_connect_lan, stretch=1)
        lan_btns.addWidget(self.btn_solo_demo)
        sb.addLayout(lan_btns)

        # BUOC 3: TAO KHOA
        sb.addWidget(self._divider())
        sb.addLayout(self._step_header("3", "TẠO KHÓA BÍ MẬT"))

        r_row = QHBoxLayout()
        r_row.setSpacing(4)
        r_row.addWidget(self._field_lbl("Số tia:"))
        self.nbits_spin = QSpinBox()
        self.nbits_spin.setRange(24, 600)
        self.nbits_spin.setValue(80)
        self.nbits_spin.setMinimumWidth(72)
        self.btn_quick_40 = QPushButton("40")
        self.btn_quick_80 = QPushButton("80")
        self.btn_quick_120 = QPushButton("120")
        for b, val in ((self.btn_quick_40, 40), (self.btn_quick_80, 80), (self.btn_quick_120, 120)):
            b.setFixedWidth(40)
            b.setStyleSheet("padding: 4px 2px;")
            b.clicked.connect(lambda _=False, v=val: self.nbits_spin.setValue(v))
        r_row.addWidget(self.nbits_spin, stretch=1)
        r_row.addWidget(self.btn_quick_40)
        r_row.addWidget(self.btn_quick_80)
        r_row.addWidget(self.btn_quick_120)
        sb.addLayout(r_row)

        # Hop KHKT (AN MAC DINH - chi hien khi bat trong menu ⚙ Ky thuat)
        self.lab_params_box = QFrame()
        self.lab_params_box.setObjectName("SoftBox")
        lp = QVBoxLayout(self.lab_params_box)
        lp.setContentsMargins(8, 7, 8, 7)
        lp.setSpacing(5)
        lp_hdr = QLabel("THÔNG SỐ KHKT")
        lp_hdr.setObjectName("SidebarHeading")
        lp.addWidget(lp_hdr)

        self.virtual_amb_combo = QComboBox()
        for key, meta in VIRTUAL_AMBIENT_PRESETS.items():
            self.virtual_amb_combo.addItem(meta["label"], key)
        self.virtual_amb_combo.setCurrentIndex(1)
        lp.addWidget(self.virtual_amb_combo)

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
        self.tq_spin.setPrefix("Lỗi ≤ ")
        self.tq_spin.setSuffix("%")
        self.tl_spin = QSpinBox()
        self.tl_spin.setRange(55, 90)
        self.tl_spin.setValue(round(DEFAULT_T_L * 100))
        self.tl_spin.setPrefix("Sáng ≥ ")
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

        self.btn_save_tn5 = QPushButton("Xuất file CSV (TN5)")
        self.btn_save_tn5.setEnabled(False)
        lp.addWidget(self.btn_save_tn5)
        self.lab_params_box.setVisible(self._ui_mode == "lab")
        sb.addWidget(self.lab_params_box)

        sb.addStretch(1)

        # NUT CHINH MAU VANG O DAY COT TRAI (LUON BAM DUOC)
        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.btn_start_bb84 = QPushButton("▶ BẮT ĐẦU TẠO KHÓA")
        self.btn_start_bb84.setObjectName("PrimaryBtn")
        self.btn_start_bb84.clicked.connect(self._start_bb84_clicked)
        self.btn_stop = QPushButton("Dừng")
        self.btn_stop.setObjectName("DangerBtn")
        self.btn_stop.setEnabled(False)
        act_row.addWidget(self.btn_start_bb84, stretch=1)
        act_row.addWidget(self.btn_stop)
        sb_outer.addLayout(act_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("LaserProgress")
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Sẵn sàng — bấm Bắt đầu để chạy thử ngay")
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

        # --- SAN KHAU PHAI: 3 TAB SACH SE + SA BAN 2D + GAME 4 MAN + CHAT ---
        self.tabs = QTabWidget()
        self.tabs.setObjectName("WorkspaceTabs")
        self.tabs.addTab(self._build_tab_bench(), "⚡ Sa bàn && Tạo khóa")
        self.tabs.addTab(self._build_tab_game(), "🎮 Chơi Game (4 Màn)")
        self.chat_panel = ChatPanelWidget(self.ctrl)
        self.tabs.addTab(self.chat_panel, "💬 Nhắn tin mật")
        self._logs_tab_widget = self._build_tab_logs()
        self.tabs.currentChanged.connect(self._on_tab_changed)
        ws_lay.addWidget(self.tabs, stretch=1)
        outer.addWidget(ws, stretch=1)

        # Wire signals
        self.btn_role_alice.clicked.connect(lambda: self._switch_role("Alice"))
        self.btn_role_bob.clicked.connect(lambda: self._switch_role("Bob"))
        self.btn_hw_virtual.clicked.connect(lambda: self._set_hw_mode("virtual"))
        self.btn_hw_real.clicked.connect(lambda: self._set_hw_mode("real"))
        self.virtual_item_combo.currentIndexChanged.connect(self._on_virtual_changed)
        self.virtual_amb_combo.currentIndexChanged.connect(self._on_virtual_changed)
        self.btn_refresh_com.clicked.connect(self._refresh_com_ports)
        self.btn_detect_com.clicked.connect(self._auto_detect_ports)
        self.btn_same_pc.clicked.connect(self._fill_same_pc_ip)
        self.btn_connect_lan.clicked.connect(self._toggle_lan_connection)
        self.env_combo.currentIndexChanged.connect(self._on_env_profile_changed)
        self.btn_stop.clicked.connect(self.ctrl.cancel_active_task)
        self.btn_save_tn5.clicked.connect(self.ctrl.request_tn5_export)
        self._refresh_com_ports()

    def _build_tab_bench(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        # BUONG QUANG HOC 2D (2 VONG KINH XOAY + HAT PHOTON + 4 THE DAT VAT NHANH)
        hero = QFrame()
        hero.setObjectName("HeroChamber")
        add_hard_shadow(hero, dy=4)
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.setSpacing(8)

        # Thanh buoc ngan gon + Den trang thai
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.step_pills: List[QLabel] = []
        for title in ("1 Nối máy", "2 Bắn tia", "3 So lỗi", "4 Mở khóa"):
            lbl = QLabel(title)
            lbl.setObjectName("HeroStep")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setProperty("stepState", "idle")
            top_row.addWidget(lbl, stretch=1)
            self.step_pills.append(lbl)

        self.status_banner = QLabel("SẴN SÀNG  |  Bấm 'Bắt đầu tạo khóa' để thử ngay")
        self.status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_banner.setMinimumWidth(310)
        self.status_banner.setFixedHeight(34)
        self.status_banner.setStyleSheet(banner_css("#EEF0FA", "#080B33", "#080B33"))
        top_row.addWidget(self.status_banner)
        hl.addLayout(top_row)

        # Sa ban 2D to ro (2 vong kinh xoay + hat photon)
        self.bench_2d = OpticalBench2DWidget()
        self.bench_2d.slot_clicked.connect(self._cycle_channel_item)
        hl.addWidget(self.bench_2d, stretch=1)

        # 4 The dat thu tinh huong ngay duoi tia sang
        sc_row = QHBoxLayout()
        sc_row.setSpacing(6)
        sc_lbl = QLabel("Đặt thử vào tia:")
        sc_lbl.setStyleSheet("color: #C9D0FF; font-size: 11.5px; font-weight: 700;")
        sc_row.addWidget(sc_lbl)

        self._scenario_pills: Dict[str, QPushButton] = {}
        for key, text in (
            ("clean", "✨ Kênh sạch"),
            ("obstacle", "✋ Tay che tia"),
            ("eve_22.5", "🕵️ Nghe lén 22,5°"),
            ("eve_45", "🔍 Kính lệch 45°"),
        ):
            pb = QPushButton(text)
            pb.setObjectName("ScenarioPill")
            pb.setCheckable(True)
            pb.setChecked(key == "clean")
            pb.setCursor(Qt.CursorShape.PointingHandCursor)
            pb.clicked.connect(lambda _=False, k=key: self._select_scenario_pill(k))
            sc_row.addWidget(pb, stretch=1)
            self._scenario_pills[key] = pb
        hl.addLayout(sc_row)

        # 3 Chi so ngan gon, de doc ngang hang
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        q_card, self.kpi_qber_val, self.kpi_qber_sub, self.qber_bar = self._make_kpi_card(
            "TỈ LỆ LỖI BIT", "— %", "Dưới 15% là an toàn", True, "#FFD43B", 0
        )
        l_card, self.kpi_l_val, self.kpi_l_sub, self.l_bar = self._make_kpi_card(
            "ĐỘ SÁNG TỚI BOB", "— %", "Từ 78% là tia sạch", True, "#00E5A8", 1
        )
        k_card, self.kpi_key_val, self.kpi_key_sub, _ = self._make_kpi_card(
            "KHÓA BÍ MẬT", "— bit", "Dùng để khóa tin nhắn", False, "#8F9BFF", 0
        )
        kpi_row.addWidget(q_card, stretch=1)
        kpi_row.addWidget(l_card, stretch=1)
        kpi_row.addWidget(k_card, stretch=1)
        hl.addLayout(kpi_row)

        lay.addWidget(hero, stretch=1)

        # Dai ket qua don gian o day (KHONG trung lap voi o trang thai!)
        res_strip = QFrame()
        res_strip.setObjectName("LightCard")
        rl = QHBoxLayout(res_strip)
        rl.setContentsMargins(12, 8, 12, 8)
        rl.setSpacing(10)

        col_txt = QVBoxLayout()
        col_txt.setSpacing(2)
        self.result_title = QLabel("Mẹo nhanh: Chọn thử tình huống ở trên rồi bấm 'Bắt đầu tạo khóa'.")
        self.result_title.setStyleSheet("font-size: 13px; font-weight: 800; color: #080B33;")
        self.result_hint = QLabel("Hoặc chuyển qua tab 'Chơi Game' để vừa xoay kính hứng photon vừa tóm gián điệp Eve!")
        self.result_hint.setWordWrap(True)
        self.result_hint.setStyleSheet("font-size: 11.5px; color: #232A52;")
        col_txt.addWidget(self.result_title)
        col_txt.addWidget(self.result_hint)
        rl.addLayout(col_txt, stretch=1)

        self.btn_goto_game = QPushButton("🎮 Thử Chơi Game →")
        self.btn_goto_game.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        self.btn_goto_chat = QPushButton("💬 Nhắn tin mật →")
        self.btn_goto_chat.setObjectName("PrimaryBtn")
        self.btn_goto_chat.setVisible(False)
        self.btn_goto_chat.clicked.connect(lambda: self.tabs.setCurrentIndex(2))
        rl.addWidget(self.btn_goto_game)
        rl.addWidget(self.btn_goto_chat)
        lay.addWidget(res_strip)
        return w

    def _build_tab_game(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        # Khung Sa ban 2D danh rieng cho Game "Diep vu Luong tu"
        arena = QFrame()
        arena.setObjectName("HeroChamber")
        add_hard_shadow(arena, dy=4)
        al = QVBoxLayout(arena)
        al.setContentsMargins(10, 10, 10, 10)
        self.game_bench_2d = OpticalBench2DWidget()
        al.addWidget(self.game_bench_2d, stretch=1)
        lay.addWidget(arena, stretch=1)

        self.game_ctrl = BB84GameController(self.game_bench_2d, self)
        self.game_ctrl.open_minilab_requested.connect(self._open_minilab_dialog)
        self.game_ctrl.game_key_unlocked.connect(self._on_game_key_unlocked)
        self.game_ctrl.go_chat_requested.connect(lambda: self.tabs.setCurrentIndex(2))
        lay.addWidget(self.game_ctrl)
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
        t1 = QLabel("NHẬT KÝ PHẦN CỨNG & BB84")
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
        t2 = QLabel("GÓI TIN MẠNG LAN")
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
        lay.addWidget(sp)
        return w

    def _make_kpi_card(self, title: str, val: str, sub: str, with_bar: bool, accent: str, minilab_tab: int):
        card = QFrame()
        card.setObjectName("HeroKpiCard")
        card.setStyleSheet(f"QFrame#HeroKpiCard {{ border-left: 4px solid {accent}; }}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(3)

        top = QHBoxLayout()
        t_lbl = QLabel(title)
        t_lbl.setObjectName("HeroKpiTitle")
        top.addWidget(t_lbl, stretch=1)
        tip = (
            "Tỉ lệ bit bị sai khi 2 máy đối chiếu mẫu công khai.\nDưới 15% là đường truyền sạch!"
            if "LỖI" in title
            else "Độ sáng tia laser đo được ở đầu Bob.\nKính nghe lén 22,5° làm độ sáng rớt dưới 78%!"
        )
        top.addWidget(ConceptHelpButton(title, tip, with_minilab=True, on_minilab=lambda: self._open_minilab_dialog(minilab_tab)))
        lay.addLayout(top)

        v_lbl = QLabel(val)
        v_lbl.setObjectName("HeroKpiValue")
        lay.addWidget(v_lbl)
        bar = None
        if with_bar:
            bar = ThresholdBar()
            lay.addWidget(bar)
        s_lbl = QLabel(sub)
        s_lbl.setObjectName("HeroKpiSub")
        s_lbl.setWordWrap(True)
        lay.addWidget(s_lbl)
        return card, v_lbl, s_lbl, bar

    def _step_header(self, num: str, title: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        b = QLabel(num)
        b.setObjectName("StepBadge")
        b.setFixedSize(20, 20)
        b.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl = QLabel(title)
        lbl.setObjectName("SidebarHeading")
        row.addWidget(b)
        row.addWidget(lbl)
        row.addStretch(1)
        return row

    def _field_lbl(self, text: str) -> QLabel:
        l = QLabel(text)
        l.setObjectName("FieldLabel")
        return l

    def _divider(self) -> QFrame:
        f = QFrame()
        f.setObjectName("StepDivider")
        return f

    # ------------------------------------------------------------------
    # KET NOI TIN HIEU & KHOI PHUC TRANG THAI
    # ------------------------------------------------------------------
    def _wire_controller(self):
        self.ctrl.log_emitted.connect(self._append_log)
        self.ctrl.packet_emitted.connect(self._append_packet)
        self.ctrl.lan_state_changed.connect(self._on_lan_state_changed)
        self.ctrl.ping_updated.connect(self._on_ping_updated)
        self.ctrl.peer_info_updated.connect(self._on_peer_info)
        self.ctrl.pipeline_step_changed.connect(self._set_pipeline_step)
        self.ctrl.progress_changed.connect(self._on_progress_changed)
        self.ctrl.busy_changed.connect(self._on_busy_changed)
        self.ctrl.angle_updated.connect(self._on_angle_updated)
        self.ctrl.laser_pwm_changed.connect(self._on_laser_pwm_updated)
        self.ctrl.channel_result.connect(self._on_channel_result)
        self.ctrl.key_state_changed.connect(self._on_key_state_changed)
        self.ctrl.challenge_event.connect(self._on_challenge_event)
        self.ctrl.error_emitted.connect(self._on_ctrl_error)

    def _restore_initial_state(self):
        saved = load_settings(self.settings_path)
        role = self._initial_role or str(saved.get("_last_role", "Alice"))
        role = "Bob" if str(role).lower() == "bob" else "Alice"
        self._switch_role(role, save=False)
        self._set_ui_mode(self._ui_mode)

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

    def _stop_solo_peer(self):
        if self._solo_peer is not None:
            sp = self._solo_peer
            self._solo_peer = None
            sp.disconnect_lan()

    def _start_discovery_for_role(self, role: str):
        self._stop_discovery_threads()
        if role == "Bob":
            self._listener = LanDiscoveryListener(self)
            self._listener.peers_updated.connect(self._on_peers_discovered)
            self._listener.start()

    def _switch_role(self, role: str, save: bool = True):
        if save:
            self._save_current_role_settings()
        self._stop_solo_peer()
        self.ctrl.set_role(role)
        is_alice = role == "Alice"

        self.btn_role_alice.blockSignals(True)
        self.btn_role_bob.blockSignals(True)
        self.btn_role_alice.setChecked(is_alice)
        self.btn_role_bob.setChecked(not is_alice)
        self.btn_role_alice.blockSignals(False)
        self.btn_role_bob.blockSignals(False)

        self.backdrop.set_role_color(role)
        self.bench_2d.set_active_role(role)
        self.discovery_box.setVisible(not is_alice)
        ips = get_local_lan_ips()
        if is_alice:
            ip_str = ", ".join(ips[:2]) if ips else "chưa có Wi-Fi"
            self.ip_hint_lbl.setText(f"IP máy này cho Bob gõ vào: {ip_str}")
            self.btn_connect_lan.setText("Mở phòng chờ")
        else:
            self.ip_hint_lbl.setText("Chọn máy Alice hiện ở trên, hoặc bấm 'Cùng máy' để test.")
            self.btn_connect_lan.setText("Vào phòng Alice")

        self._apply_role_settings(role)
        self._start_discovery_for_role(role)

    def _set_ui_mode(self, mode: str):
        self._ui_mode = "lab" if mode == "lab" else "learn"
        is_lab = self._ui_mode == "lab"
        self.act_lab_mode.setChecked(is_lab)
        self.lab_params_box.setVisible(is_lab)

    def _toggle_logs_tab(self, show: bool):
        self._show_logs_tab = bool(show)
        idx = self.tabs.indexOf(self._logs_tab_widget)
        if show and idx < 0:
            self.tabs.addTab(self._logs_tab_widget, f"📜 Nhật ký kỹ thuật ({self._packet_count})")
            self.tabs.setCurrentWidget(self._logs_tab_widget)
        elif not show and idx >= 0:
            self.tabs.removeTab(idx)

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

    def _select_scenario_pill(self, key: str):
        if self.ctrl.hw_mode != "virtual":
            self._set_hw_mode("virtual")
        for idx in range(self.virtual_item_combo.count()):
            if self.virtual_item_combo.itemData(idx) == key:
                self.virtual_item_combo.setCurrentIndex(idx)
                break

    def _cycle_channel_item(self, _cur: str):
        order = ["clean", "obstacle", "eve_22.5", "eve_45"]
        cur_item = str(self.virtual_item_combo.currentData() or "clean")
        nxt = order[(order.index(cur_item) + 1) % len(order)] if cur_item in order else "clean"
        self._select_scenario_pill(nxt)

    def _on_virtual_changed(self):
        if self.ctrl.hw_mode == "virtual":
            amb = str(self.virtual_amb_combo.currentData() or "classroom")
            item = str(self.virtual_item_combo.currentData() or "clean")
            self.ctrl.sync_virtual_settings(amb, item, laser_pwm=self.pwm_slider.value(), broadcast=True)
            if self._solo_peer is not None:
                self._solo_peer.sync_virtual_settings(amb, item, laser_pwm=self.pwm_slider.value(), broadcast=False)
            self.bench_2d.set_channel_item(item)
            for k, pb in self._scenario_pills.items():
                pb.blockSignals(True)
                pb.setChecked(k == item)
                pb.blockSignals(False)
        else:
            self.bench_2d.set_channel_item("clean")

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
        self.btn_detect_com.setText("Đang tìm...")
        self._detect_worker = AutoDetectComWorker(self)
        self._detect_worker.finished_detect.connect(self._on_ports_detected)
        self._detect_worker.error_occurred.connect(
            lambda e: (self.btn_detect_com.setEnabled(True), self.btn_detect_com.setText("Tự dò mạch"), self._append_log(f"[COM] {e}"))
        )
        self._detect_worker.start()

    def _on_ports_detected(self, res: dict):
        self.btn_detect_com.setEnabled(True)
        self.btn_detect_com.setText("Tự dò mạch")
        self._refresh_com_ports()
        found = res.get("alice") if self.ctrl.role == "Alice" else res.get("bob")
        if found:
            self.com_combo.setCurrentText(str(found))
            self.ctrl.set_hw_mode("real", str(found))
            self._append_log(f"[COM] Đã thấy mạch {self.ctrl.role} tại {found}.")
        else:
            self._append_log("[COM] Chưa thấy mạch ESP32. Có thể chuyển 'Thử trên máy' để test trước.")

    def _on_peers_discovered(self, peers: List[dict]):
        self.peer_combo.blockSignals(True)
        self.peer_combo.clear()
        if not peers:
            self.peer_combo.addItem("(Đang tìm máy Alice trong Wi-Fi...)", None)
        else:
            for p in peers:
                mode_tag = "Mô phỏng" if p.get("hw_mode") == "virtual" else "ESP32"
                self.peer_combo.addItem(f"{p['name']} ({p['ip']} · {mode_tag})", p)
        self.peer_combo.blockSignals(False)
        if peers and not self.ctrl.is_connected() and self._solo_peer is None:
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
        self._stop_solo_peer()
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
            QMessageBox.warning(self, "Sai Cổng", "Cổng TCP phải nằm trong 1024 – 65535.")
            return
        ip = self.ip_input.text().strip()
        if self.ctrl.role == "Bob" and ip in ("", "0.0.0.0"):
            QMessageBox.warning(self, "Thiếu IP Alice", "Bob cần chọn máy Alice (hoặc bấm 'Cùng máy').")
            return
        self._save_current_role_settings()
        if self.ctrl.role == "Alice":
            if self._broadcaster is not None:
                self._broadcaster.stop()
            self._broadcaster = LanDiscoveryBroadcaster(port, hw_mode=self.ctrl.hw_mode, parent=self)
            self._broadcaster.start()
        self.ctrl.connect_lan(ip, port)

    def _toggle_solo_demo(self):
        if self._solo_peer is not None:
            self._stop_solo_peer()
            self.ctrl.disconnect_lan()
            return
        self.start_solo_sandbox()

    def start_solo_sandbox(self):
        """Tu tao tram doi tac ao chay ngam tren localhost de 1 nguoi test duoc ngay trong 0.1s."""
        if self.ctrl.hw_mode == "real":
            self._set_hw_mode("virtual")
        self._stop_solo_peer()
        self.ctrl.disconnect_lan()

        port = _find_free_localhost_port()
        peer = HermexSessionController(self)
        opp_role = "Bob" if self.ctrl.role == "Alice" else "Alice"
        peer.set_role(opp_role)
        peer.set_hw_mode("virtual")
        amb = str(self.virtual_amb_combo.currentData() or "classroom")
        item = str(self.virtual_item_combo.currentData() or "clean")
        peer.sync_virtual_settings(amb, item, laser_pwm=self.pwm_slider.value(), broadcast=False)
        self._solo_peer = peer

        if self.ctrl.role == "Alice":
            self.ctrl.connect_lan("127.0.0.1", port)
            QTimer.singleShot(40, lambda: peer.connect_lan("127.0.0.1", port) if self._solo_peer is peer else None)
        else:
            peer.connect_lan("127.0.0.1", port)
            QTimer.singleShot(40, lambda: self.ctrl.connect_lan("127.0.0.1", port) if self._solo_peer is peer else None)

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

    def _open_circuit_dialog(self):
        CircuitDiagramsDialog(self).exec()

    def _open_minilab_dialog(self, initial_tab: int = 0):
        dlg = StemMiniLabDialog(self._completed_challenges, initial_tab=initial_tab, parent=self)
        dlg.try_scenario_requested.connect(self._on_try_stem_scenario)
        dlg.exec()

    def _open_full_3d_dialog(self):
        Model3DInspectorDialog(self).exec()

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
                self.kpi_qber_sub.setText(f"Dưới {tq}% là an toàn")
                self.kpi_l_sub.setText(f"Từ {tl}% là tia sạch")
                break

    def _start_bb84_clicked(self):
        # Neu chua noi 2 may ma dang o che do Thu tren may -> tu bat Solo 1 minh va chay luon!
        if not self.ctrl.is_connected():
            if self.ctrl.hw_mode == "real":
                QMessageBox.information(
                    self,
                    "Chưa nối 2 máy",
                    "Khi cắm mạch ESP32 thật, hãy bấm 'Mở phòng chờ' (Alice) và 'Vào phòng Alice' (Bob) trước nhé!",
                )
                return
            self._pending_solo_action = "start_bb84"
            self.start_solo_sandbox()
            return

        self._run_bb84_session_now()

    def _run_bb84_session_now(self):
        self._save_current_role_settings()
        if self.ctrl.hw_mode == "real":
            self.ctrl.set_hw_mode("real", self.com_combo.currentText())
        self.ctrl.laser_pwm = self.pwm_slider.value()
        self.bench_2d.set_channel_state("IDLE", None)
        self.kpi_qber_val.setText("— %")
        self.kpi_l_val.setText("— %")
        self.kpi_key_val.setText("— bit")
        self.btn_goto_chat.setVisible(False)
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
        self._select_scenario_pill(scenario)
        self.result_title.setText("Đã đặt tình huống vào tia sáng — bấm '▶ Bắt đầu tạo khóa' bên trái để xem kết quả!")

    def _on_tab_changed(self, idx: int):
        is_game = (idx == 1)
        self.game_ctrl.activate(is_game)

    def _on_game_key_unlocked(self, n_bits: int, label: str):
        # Chi tao khoa demo noi bo cho che do Thu 1 minh de hoc sinh thu nhan tin ngay sau khi qua Man 1
        if self.ctrl.is_connected() and self._solo_peer is None:
            return
        demo_bits = [random.randint(0, 1) for _ in range(max(16, n_bits))]
        if self._solo_peer is not None and self.ctrl.is_connected():
            self.ctrl._activate_key(demo_bits, f"Mở khóa từ {label}")
            self._solo_peer._activate_key(list(demo_bits), f"Mở khóa từ {label}")
        else:
            self._pending_solo_action = f"game_key:{n_bits}:{label}"
            self.start_solo_sandbox()

    def keyPressEvent(self, ev):
        if self.tabs.currentIndex() == 1 and self.game_ctrl.handle_key(ev.key()):
            ev.accept()
            return
        super().keyPressEvent(ev)

    # ------------------------------------------------------------------
    # XU LY TIN HIEU TU CONTROLLER
    # ------------------------------------------------------------------
    def _on_angle_updated(self, role: str, ang: int):
        self.bench_2d.set_angle(role, ang)

    def _on_laser_pwm_updated(self, pwm: int):
        self.bench_2d.set_laser_pwm(pwm)

    def _on_lan_state_changed(self, state: str, detail: str):
        is_solo = self._solo_peer is not None
        if state == "connected":
            self.lan_chip.setText("🧪 Đang thử 1 mình" if is_solo else f"🟢 Đã nối 2 máy ({detail})")
            self.lan_chip.setObjectName("LanChipOk")
            self.btn_connect_lan.setText("Ngắt nối LAN")
            self.btn_solo_demo.setText("Tắt thử 1 mình" if is_solo else "Thử 1 mình")
            self.progress_bar.setFormat("Đã sẵn sàng — bấm Bắt đầu tạo khóa")
            self._set_pipeline_step(0, False)
            if self._pending_solo_action == "start_bb84":
                self._pending_solo_action = None
                QTimer.singleShot(50, self._run_bb84_session_now)
            elif self._pending_solo_action and self._pending_solo_action.startswith("game_key:") and self._solo_peer is not None:
                _, nb_s, lbl = self._pending_solo_action.split(":", 2)
                self._pending_solo_action = None
                bits = [random.randint(0, 1) for _ in range(max(16, int(nb_s)))]
                self.ctrl._activate_key(bits, f"Mở khóa từ {lbl}")
                self._solo_peer._activate_key(list(bits), f"Mở khóa từ {lbl}")
        elif state in ("listening", "connecting"):
            self.lan_chip.setText(f"{'Chờ máy Bob...' if state == 'listening' else 'Đang tìm Alice...'}")
            self.lan_chip.setObjectName("LanChipWarn")
            self.btn_connect_lan.setText("Hủy chờ")
            self.btn_solo_demo.setText("Thử 1 mình")
            self.progress_bar.setFormat("Đang chờ máy kia kết nối...")
        else:
            self.lan_chip.setText("Chưa nối · Có thể bấm Bắt đầu thử ngay")
            self.lan_chip.setObjectName("LanChipOff")
            self.btn_connect_lan.setText("Mở phòng chờ" if self.ctrl.role == "Alice" else "Vào phòng Alice")
            self.btn_solo_demo.setText("Thử 1 mình")
            self.progress_bar.setFormat("Bấm 'Bắt đầu tạo khóa' để thử ngay trên 1 máy")
        self.lan_chip.style().unpolish(self.lan_chip)
        self.lan_chip.style().polish(self.lan_chip)

    def _on_ping_updated(self, rtt_ms: float):
        if self.ctrl.is_connected() and self._solo_peer is None:
            peer = self.ctrl.peer_info.get("hostname", "LAN")
            self.lan_chip.setText(f"🟢 Đã nối {peer} ({rtt_ms:.0f}ms)")

    def _on_peer_info(self, info: dict):
        if self.ctrl.is_connected() and self._solo_peer is None:
            self.lan_chip.setText(f"🟢 Đã nối {info.get('role', '')} ({info.get('hostname', '')})")

    def _set_pipeline_step(self, active_idx: int, failed: bool = False):
        # Anh xa 5 buoc core (0..4) -> 4 buoc ngan gon tren Hero
        mapped = min(len(self.step_pills) - 1, active_idx)
        for i, lbl in enumerate(self.step_pills):
            if active_idx < 0:
                st = "idle"
            elif i < mapped:
                st = "done"
            elif i == mapped:
                st = "error" if failed else ("done" if active_idx >= 4 else "active")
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
        self.btn_start_bb84.setEnabled(not busy)
        self.btn_stop.setEnabled(busy)
        self.btn_start_bb84.setText(f"Đang chạy: {task_name}" if busy else "▶ BẮT ĐẦU TẠO KHÓA")

    def _on_channel_result(self, info: dict):
        status = str(info["status"])
        qber = float(info["qber"])
        mean_l = float(info["mean_l"])
        tq = float(info.get("t_q", DEFAULT_T_Q))
        tl = float(info.get("t_l", DEFAULT_T_L))

        self.bench_2d.set_channel_state(status, mean_l)
        self.kpi_qber_val.setText(f"{qber:.1f} %")
        self.kpi_l_val.setText(f"{mean_l * 100:.0f} %")
        self.qber_bar.set_value(min(1.0, qber / 50.0), min(1.0, tq / 50.0), status)
        self.l_bar.set_value(min(1.0, mean_l), tl, status)

        if status == "GREEN":
            self.status_banner.setStyleSheet(banner_css("#00E5A8", "#080B33", "#080B33"))
            self.status_banner.setText(f"ĐÈN XANH  |  An toàn (Lỗi {qber:.1f}% · Sáng {mean_l * 100:.0f}%)")
            self.btn_goto_chat.setVisible(True)
        elif status == "YELLOW":
            self.status_banner.setStyleSheet(banner_css("#FFD43B", "#080B33", "#080B33"))
            self.status_banner.setText(f"ĐÈN VÀNG  |  Có đồ che tia (Sáng {mean_l * 100:.0f}%)")
            self.btn_goto_chat.setVisible(False)
        else:
            self.status_banner.setStyleSheet(banner_css("#FF2E55", "#FFFFFF", "#080B33"))
            self.status_banner.setText("ĐÈN ĐỎ  |  Nghi ngờ nghe lén · ĐÃ HỦY KHÓA!")
            self.btn_goto_chat.setVisible(False)

        self.result_title.setText(str(info.get("title", "")))
        self.result_hint.setText(str(info.get("hint", "")))
        self.btn_save_tn5.setEnabled(self.ctrl.role == "Bob")

    def _on_key_state_changed(self, active: bool, n_bits: int, fp: str, reason: str):
        if active:
            self.kpi_key_val.setText(f"{n_bits} bit")
            self.kpi_key_sub.setText(f"Khóa #{fp} · Sẵn sàng nhắn tin")
            self.btn_goto_chat.setVisible(True)
        else:
            self.kpi_key_val.setText("Đã khóa")
            self.kpi_key_sub.setText(reason[:42])
            self.btn_goto_chat.setVisible(False)

    def _on_challenge_event(self, key: str):
        if key in self._completed_challenges:
            self._completed_challenges[key] = True

    def _append_log(self, text: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_console.appendPlainText(f"[{ts}] {text}")

    def _append_packet(self, direction: str, msg: dict, nbytes: int):
        self._packet_count += 1
        idx = self.tabs.indexOf(self._logs_tab_widget)
        if idx >= 0:
            self.tabs.setTabText(idx, f"📜 Nhật ký kỹ thuật ({self._packet_count})")
        ts = datetime.now().strftime("%H:%M:%S")
        safe = dict(msg)
        if "ciphertext_hex" in safe and len(str(safe["ciphertext_hex"])) > 64:
            safe["ciphertext_hex"] = str(safe["ciphertext_hex"])[:64] + f"...({len(str(safe['ciphertext_hex'])) // 2} B)"
        self.packet_console.appendPlainText(f"[{ts}] {direction} ({nbytes} B): {json.dumps(safe, ensure_ascii=False)}")

    def _on_ctrl_error(self, msg: str):
        self.result_title.setText(f"Chú ý: {msg}")

    def closeEvent(self, event):
        self._save_current_role_settings()
        self._stop_discovery_threads()
        self._stop_solo_peer()
        self.ctrl.disconnect_lan()
        super().closeEvent(event)
