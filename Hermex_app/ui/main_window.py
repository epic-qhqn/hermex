"""Cua so chinh Hermex Studio v3: 2 che do (Hoc tap / Thi nghiem), 5 tab, LAN 2 may & Gia lap."""
from datetime import datetime
import json
import os
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QFont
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
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.calibration import (
    SETTINGS_PATH,
    analyze_environment,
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
from .learn_hub import LearnHubWidget
from .model_3d_view import Model3DViewWidget
from .optical_bench import OpticalBenchWidget
from .theme import (
    HERMEX_V3_QSS,
    HelpInfoButton,
    HermexLogoWidget,
    ThresholdBar,
    banner_style,
    build_app_icon,
)


class LanDiagnosticsDialog(QDialog):
    """Hop chan doan mang LAN 2 may va huong dan mo cong Windows Firewall."""

    def __init__(self, role: str, ip_text: str, port: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chẩn đoán Kết nối Mạng LAN 2 Máy & Tường lửa")
        self.resize(620, 440)
        res = run_lan_diagnostics(role, ip_text, port)
        self._ps_cmd = str(res["firewall_ps_command"])

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        h = QLabel(f"KẾT QUẢ KIỂM TRA MẠNG LAN ({role.upper()} · Cổng TCP {port})")
        h.setObjectName("SectionTitle")
        lay.addWidget(h)

        icon_map = {"ok": "✅", "warn": "⚠️", "error": "❌", "info": "ℹ️"}
        bg_map = {"ok": "#ECFDF5", "warn": "#FFFBEB", "error": "#FEF2F2", "info": "#F8FAFC"}
        bd_map = {"ok": "#10B981", "warn": "#F59E0B", "error": "#F87171", "info": "#CBD5E1"}

        for chk in res["checks"]:
            lvl = chk["level"]
            box = QFrame()
            box.setStyleSheet(
                f"QFrame {{ background: {bg_map.get(lvl, '#F8FAFC')}; border: 1px solid {bd_map.get(lvl, '#CBD5E1')}; border-radius: 9px; }}"
            )
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 8, 10, 8)
            bl.setSpacing(3)
            t = QLabel(f"{icon_map.get(lvl, '•')} {chk['title']}")
            t.setStyleSheet("font-weight: 800; color: #0F172A; border: none; background: transparent;")
            d = QLabel(chk["detail"])
            d.setWordWrap(True)
            d.setStyleSheet("font-size: 12px; color: #334155; border: none; background: transparent;")
            bl.addWidget(t)
            bl.addWidget(d)
            lay.addWidget(box)

        fw_box = QFrame()
        fw_box.setObjectName("SoftTintCard")
        fl = QVBoxLayout(fw_box)
        fl.setContentsMargins(10, 8, 10, 8)
        fl.setSpacing(5)
        ft = QLabel("Mẹo nếu 2 máy cùng Wi-Fi nhưng vẫn không thấy nhau (Windows Firewall):")
        ft.setStyleSheet("font-weight: 800; color: #1E3A8A;")
        fd = QLabel(
            "1. Nối cả 2 máy vào cùng 1 Wi-Fi (hoặc phát Hotspot từ điện thoại để tránh Wi-Fi trường chặn thiết bị thấy nhau).\n"
            "2. Nếu Windows Firewall chặn cổng 5050/5051, mở PowerShell (Run as Administrator) và dán lệnh dưới đây:"
        )
        fd.setWordWrap(True)
        fd.setStyleSheet("font-size: 11.5px; color: #334155;")
        cmd_edit = QLineEdit(self._ps_cmd)
        cmd_edit.setReadOnly(True)
        cmd_edit.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 11px;")
        copy_btn = QPushButton("Sao chép lệnh mở cổng Firewall")
        copy_btn.setObjectName("SoftBtn")
        copy_btn.clicked.connect(self._copy_cmd)
        fl.addWidget(ft)
        fl.addWidget(fd)
        fl.addWidget(cmd_edit)
        fl.addWidget(copy_btn)
        lay.addWidget(fw_box)

        foot = QHBoxLayout()
        foot.addStretch(1)
        ok_btn = QPushButton("Đã hiểu")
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
        self._discovered_peers: List[dict] = []

        self.ctrl = HermexSessionController(self)
        self._broadcaster: Optional[LanDiscoveryBroadcaster] = None
        self._listener: Optional[LanDiscoveryListener] = None
        self._detect_worker: Optional[AutoDetectComWorker] = None

        self.setWindowTitle("HERMEX Studio — Hệ thống QKD BB84 Quang - Điện tử & Học tập STEM")
        self.setWindowIcon(build_app_icon())
        self.resize(1340, 820)
        self.setMinimumSize(1080, 680)
        self.setStyleSheet(HERMEX_V3_QSS)

        self._build_ui()
        self._wire_controller()
        self._restore_initial_state()

    # ------------------------------------------------------------------
    # XAY DUNG GIAO DIEN
    # ------------------------------------------------------------------

    def _build_ui(self):
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # === TOP BAR ===
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(64)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(18, 8, 18, 8)
        tb.setSpacing(12)

        tb.addWidget(HermexLogoWidget())
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        b_title = QLabel("HERMEX")
        b_title.setObjectName("BrandTitle")
        b_sub = QLabel("QKD BB84 Quang - Điện tử · STEM & LAN")
        b_sub.setObjectName("BrandSub")
        brand_col.addWidget(b_title)
        brand_col.addWidget(b_sub)
        tb.addLayout(brand_col)
        tb.addSpacing(12)

        # Chon vai tro Alice / Bob
        role_box = QFrame()
        role_box.setObjectName("PillGroup")
        rl = QHBoxLayout(role_box)
        rl.setContentsMargins(3, 3, 3, 3)
        rl.setSpacing(3)
        self.btn_role_alice = QPushButton("ALICE · Trạm phát")
        self.btn_role_alice.setObjectName("SegAlice")
        self.btn_role_alice.setCheckable(True)
        self.btn_role_alice.setChecked(True)
        self.btn_role_alice.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_role_bob = QPushButton("BOB · Trạm thu")
        self.btn_role_bob.setObjectName("SegBob")
        self.btn_role_bob.setCheckable(True)
        self.btn_role_bob.setCursor(Qt.CursorShape.PointingHandCursor)
        rl.addWidget(self.btn_role_alice)
        rl.addWidget(self.btn_role_bob)
        tb.addWidget(role_box)

        # Chon che do giao dien: Hoc tap vs Thi nghiem KHKT
        mode_box = QFrame()
        mode_box.setObjectName("PillGroup")
        ml = QHBoxLayout(mode_box)
        ml.setContentsMargins(3, 3, 3, 3)
        ml.setSpacing(3)
        self.btn_mode_learn = QPushButton("🎓 Học tập")
        self.btn_mode_learn.setObjectName("SegMode")
        self.btn_mode_learn.setCheckable(True)
        self.btn_mode_learn.setChecked(self._ui_mode == "learn")
        self.btn_mode_learn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mode_lab = QPushButton("🔬 Thí nghiệm KHKT")
        self.btn_mode_lab.setObjectName("SegMode")
        self.btn_mode_lab.setCheckable(True)
        self.btn_mode_lab.setChecked(self._ui_mode == "lab")
        self.btn_mode_lab.setCursor(Qt.CursorShape.PointingHandCursor)
        ml.addWidget(self.btn_mode_learn)
        ml.addWidget(self.btn_mode_lab)
        tb.addWidget(mode_box)

        tb.addStretch(1)

        self.lan_chip = QLabel("● LAN: Chưa ghép đôi")
        self.lan_chip.setObjectName("StatusChipOff")
        tb.addWidget(self.lan_chip)

        self.calib_btn_chip = QPushButton("⚙ Hiệu chuẩn: Chưa quét")
        self.calib_btn_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calib_btn_chip.setStyleSheet(
            "background: #2B2108; color: #FDE68A; border: 1px solid #D97706; "
            "border-radius: 7px; padding: 5px 11px; font-size: 11.5px; font-weight: 700;"
        )
        self.calib_btn_chip.clicked.connect(self._open_calibration_wizard)
        tb.addWidget(self.calib_btn_chip)
        outer.addWidget(top_bar)

        # === WORKSPACE ===
        body = QWidget()
        body_lay = QHBoxLayout(body)
        body_lay.setContentsMargins(14, 14, 14, 14)
        body_lay.setSpacing(14)

        # --- LEFT SIDEBAR (336px) ---
        self.sidebar_card = QFrame()
        self.sidebar_card.setObjectName("AliceAccentCard")
        self.sidebar_card.setFixedWidth(366)
        sb_outer = QVBoxLayout(self.sidebar_card)
        sb_outer.setContentsMargins(12, 12, 12, 12)
        sb_outer.setSpacing(8)

        sb_scroll = QScrollArea()
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_inner = QWidget()
        sb_inner.setMaximumWidth(332)
        sb = QVBoxLayout(sb_inner)
        sb.setContentsMargins(0, 0, 6, 0)
        sb.setSpacing(9)
        sb_scroll.setWidget(sb_inner)
        sb_outer.addWidget(sb_scroll, stretch=1)

        # BUOC 1: NGUON PHAN CUNG (GIA LAP / ESP32 THAT)
        sb.addLayout(self._step_header("1", "SA BÀN & MÔI TRƯỜNG"))
        hw_row = QHBoxLayout()
        hw_row.setSpacing(6)
        self.btn_hw_virtual = QPushButton("🧪 Sa bàn Giả lập")
        self.btn_hw_virtual.setCheckable(True)
        self.btn_hw_virtual.setChecked(True)
        self.btn_hw_real = QPushButton("🔌 ESP32-C3 thật")
        self.btn_hw_real.setCheckable(True)
        hw_row.addWidget(self.btn_hw_virtual, stretch=1)
        hw_row.addWidget(self.btn_hw_real, stretch=1)
        sb.addLayout(hw_row)

        # Panel Gia lap
        self.virtual_box = QFrame()
        self.virtual_box.setObjectName("SoftTintCard")
        vl = QVBoxLayout(self.virtual_box)
        vl.setContentsMargins(9, 8, 9, 8)
        vl.setSpacing(5)
        v_l1 = QLabel("Vật đặt vào khe giữa (Sa bàn ảo):")
        v_l1.setObjectName("FieldLabel")
        self.virtual_item_combo = QComboBox()
        for key, text in VIRTUAL_CHANNEL_ITEMS:
            self.virtual_item_combo.addItem(text, key)
        v_l2 = QLabel("Ánh sáng phòng mô phỏng:")
        v_l2.setObjectName("FieldLabel")
        self.virtual_amb_combo = QComboBox()
        for key, meta in VIRTUAL_AMBIENT_PRESETS.items():
            self.virtual_amb_combo.addItem(meta["label"], key)
        self.virtual_amb_combo.setCurrentIndex(1)
        vl.addWidget(v_l1)
        vl.addWidget(self.virtual_item_combo)
        vl.addWidget(v_l2)
        vl.addWidget(self.virtual_amb_combo)
        sb.addWidget(self.virtual_box)

        # Panel ESP32 that
        self.real_box = QFrame()
        self.real_box.setObjectName("SoftTintCard")
        rl_hw = QVBoxLayout(self.real_box)
        rl_hw.setContentsMargins(9, 8, 9, 8)
        rl_hw.setSpacing(6)
        com_row = QHBoxLayout()
        self.com_combo = QComboBox()
        self.btn_refresh_com = QPushButton("Làm mới")
        self.btn_refresh_com.setMaximumWidth(84)
        com_row.addWidget(self.com_combo, stretch=1)
        com_row.addWidget(self.btn_refresh_com)
        self.btn_detect_com = QPushButton("Tự dò ESP32-C3 tự động")
        self.btn_detect_com.setObjectName("SoftBtn")
        rl_hw.addLayout(com_row)
        rl_hw.addWidget(self.btn_detect_com)
        self.real_box.setVisible(False)
        sb.addWidget(self.real_box)

        self.btn_open_calib = QPushButton("🎛 Trợ lý Môi trường && Hiệu chuẩn")
        self.btn_open_calib.setObjectName("SoftBtn")
        self.btn_open_calib.clicked.connect(self._open_calibration_wizard)
        sb.addWidget(self.btn_open_calib)

        # BUOC 2: GHEP DOI 2 MAY MANG LAN
        sb.addWidget(self._divider())
        sb.addLayout(self._step_header("2", "GHÉP ĐÔI 2 MÁY MẠNG LAN"))

        # Khu tu tim tram Alice (cho Bob)
        self.discovery_box = QFrame()
        self.discovery_box.setObjectName("SoftTintCard")
        dl = QVBoxLayout(self.discovery_box)
        dl.setContentsMargins(9, 7, 9, 7)
        dl.setSpacing(4)
        dl_lbl = QLabel("Trạm Alice tự dò trong Wi-Fi / LAN:")
        dl_lbl.setObjectName("FieldLabel")
        self.peer_combo = QComboBox()
        self.peer_combo.addItem("(Đang lắng nghe UDP 5051 tìm máy Alice...)", None)
        self.peer_combo.currentIndexChanged.connect(self._on_discovered_peer_chosen)
        dl.addWidget(dl_lbl)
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
        self.btn_same_pc.setToolTip("Điền nhanh IP để mở 2 cửa sổ Alice/Bob trên cùng 1 máy")
        lbl_ip = QLabel("IP LAN")
        lbl_ip.setObjectName("FieldLabel")
        lbl_port = QLabel("Port")
        lbl_port.setObjectName("FieldLabel")
        net_grid.addWidget(lbl_ip, 0, 0)
        net_grid.addWidget(lbl_port, 0, 1)
        net_grid.addWidget(self.ip_input, 1, 0)
        net_grid.addWidget(self.port_input, 1, 1)
        net_grid.addWidget(self.btn_same_pc, 1, 2)
        net_grid.setColumnStretch(0, 1)
        sb.addLayout(net_grid)

        self.ip_hint_lbl = QLabel("")
        self.ip_hint_lbl.setObjectName("MutedText")
        self.ip_hint_lbl.setWordWrap(True)
        sb.addWidget(self.ip_hint_lbl)

        lan_btns = QHBoxLayout()
        lan_btns.setSpacing(5)
        self.btn_connect_lan = QPushButton("Mở trạm chờ LAN")
        self.btn_connect_lan.setObjectName("GoldBtn")
        self.btn_diag_lan = QPushButton("🔍 Kiểm tra")
        self.btn_diag_lan.setToolTip("Kiểm tra kết nối LAN 2 máy và hướng dẫn mở cổng Windows Firewall")
        lan_btns.addWidget(self.btn_connect_lan, stretch=1)
        lan_btns.addWidget(self.btn_diag_lan)
        sb.addLayout(lan_btns)

        # BUOC 3: TAO KHOA BB84
        sb.addWidget(self._divider())
        sb.addLayout(self._step_header("3", "TẠO KHÓA LƯỢNG TỬ BB84"))

        r_row = QHBoxLayout()
        r_row.setSpacing(5)
        r_lbl = QLabel("Số lượt:")
        r_lbl.setObjectName("FieldLabel")
        self.nbits_spin = QSpinBox()
        self.nbits_spin.setRange(24, 600)
        self.nbits_spin.setValue(80)
        self.btn_quick_80 = QPushButton("80 lượt")
        self.btn_quick_80.setCheckable(True)
        self.btn_quick_80.setChecked(True)
        r_row.addWidget(r_lbl)
        r_row.addWidget(self.nbits_spin, stretch=1)
        r_row.addWidget(self.btn_quick_80)
        sb.addLayout(r_row)

        # Box thong so nang cao (an trong che do Hoc tap, hien trong che do Thi nghiem KHKT)
        self.lab_params_box = QFrame()
        self.lab_params_box.setObjectName("SoftTintCard")
        lp = QVBoxLayout(self.lab_params_box)
        lp.setContentsMargins(9, 8, 9, 8)
        lp.setSpacing(6)
        lp_title = QLabel("THAM SỐ THÍ NGHIỆM KHKT")
        lp_title.setObjectName("SectionTitle")
        lp.addWidget(lp_title)

        self.env_combo = QComboBox()
        for label, key, *_ in ENVIRONMENT_PROFILES:
            self.env_combo.addItem(label, key)
        lp.addWidget(self.env_combo)

        pgrid = QGridLayout()
        pgrid.setSpacing(5)
        self.wait_spin = QSpinBox()
        self.wait_spin.setRange(150, 450)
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

        self.case_combo = QComboBox()
        for txt, key in CONDITION_PRESETS:
            self.case_combo.addItem(txt, key)
        lp.addWidget(self.case_combo)

        self.btn_save_tn5 = QPushButton("💾 Xuất bảng TN5 (CSV 12 cột)")
        self.btn_save_tn5.setEnabled(False)
        lp.addWidget(self.btn_save_tn5)
        sb.addWidget(self.lab_params_box)

        sb.addStretch(1)

        # Nut hanh dong chinh o chan sidebar
        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.btn_start_bb84 = QPushButton("⚡ Tạo khóa BB84 ngay")
        self.btn_start_bb84.setObjectName("PrimaryBtn")
        self.btn_start_bb84.setEnabled(False)
        self.btn_stop = QPushButton("Dừng")
        self.btn_stop.setObjectName("DangerBtn")
        self.btn_stop.setEnabled(False)
        act_row.addWidget(self.btn_start_bb84, stretch=1)
        act_row.addWidget(self.btn_stop)
        sb_outer.addLayout(act_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Ghép đôi 2 máy LAN để bắt đầu")
        sb_outer.addWidget(self.progress_bar)

        body_lay.addWidget(self.sidebar_card)

        # --- RIGHT MAIN TABS (5 TABS) ---
        self.tabs = QTabWidget()
        self.tabs.setObjectName("MainTabs")

        # TAB 1: SA BAN & TAO KHOA BB84
        self.tabs.addTab(self._build_tab_dashboard(), "⚡ Sa bàn BB84")

        # TAB 2: NHAN TIN & GUI TEP
        self.chat_panel = ChatPanelWidget(self.ctrl)
        self.tabs.addTab(self.chat_panel, "💬 Nhắn tin && Gửi tệp")

        # TAB 3: HOC NHANH & THU THACH STEM
        self.learn_hub = LearnHubWidget()
        self.learn_hub.try_scenario_requested.connect(self._on_try_stem_scenario)
        self.tabs.addTab(self.learn_hub, "🎓 Học nhanh STEM")

        # TAB 4: MO HINH 3D & THONG SO
        self.model_3d_tab = Model3DViewWidget()
        self.tabs.addTab(self.model_3d_tab, "🧊 Mô hình 3D")

        # TAB 5: NHAT KY & GOI TIN LAN
        self.tabs.addTab(self._build_tab_logs(), "📡 Nhật ký LAN (0)")

        body_lay.addWidget(self.tabs, stretch=1)
        outer.addWidget(body, stretch=1)

        # Wire UI buttons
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

        self._refresh_com_ports()

    def _build_tab_dashboard(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        # BUONG QUANG HOC TOI
        hero = QFrame()
        hero.setObjectName("DarkCard")
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.setSpacing(10)

        # Thanh 5 buoc + Banner trang thai den Xanh/Vang/Do
        top_row = QHBoxLayout()
        top_row.setSpacing(7)
        self.step_pills: List[QLabel] = []
        for title in ("1 Ghép LAN", "2 Đo BB84", "3 Kiểm kênh", "4 Parity", "5 AES-256"):
            lbl = QLabel(title)
            lbl.setObjectName("PipeStep")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setProperty("stepState", "idle")
            top_row.addWidget(lbl, stretch=1)
            self.step_pills.append(lbl)

        self.status_banner = QLabel("SẴN SÀNG  |  Hãy ghép đôi 2 máy LAN để bắt đầu")
        self.status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_banner.setMinimumWidth(290)
        self.status_banner.setFixedHeight(40)
        self.status_banner.setStyleSheet(banner_style("#EEF2FF", "#0B1136", "#93C5FD"))
        top_row.addWidget(self.status_banner)
        hl.addLayout(top_row)

        # Sa ban quang hoc + 3 the KPI co nut '?' giai thich nhanh
        mid = QHBoxLayout()
        mid.setSpacing(12)
        self.optical_bench = OpticalBenchWidget()
        mid.addWidget(self.optical_bench, stretch=3)

        kpi_col = QVBoxLayout()
        kpi_col.setSpacing(8)
        q_card, self.kpi_qber_val, self.kpi_qber_sub, self.qber_bar = self._make_kpi_card(
            "QBER MẪU (TỶ LỆ LỖI BIT)",
            "— %",
            f"Ngưỡng an toàn: ≤ {DEFAULT_T_Q:.0f}%",
            "Tỷ lệ bit bị sai khi so mẫu công khai giữa Alice và Bob. Nếu Eve chèn kính nghe lén ở góc lệch mạnh (45°/90°), QBER tăng vọt 20–50% → Đèn Đỏ!",
            with_bar=True,
            accent="#F6C927",
        )
        l_card, self.kpi_l_val, self.kpi_l_sub, self.l_bar = self._make_kpi_card(
            "MỨC SÁNG CHUẨN HÓA L (BIT 0)",
            "— %",
            f"Ngưỡng an toàn: ≥ {DEFAULT_T_L * 100:.0f}%",
            "Tỉ lệ độ sáng đo được so với chuẩn lúc hiệu chuẩn. Chính chỉ số L giúp bắt cả góc điểm mù 22,5° (khi QBER vẫn thấp nhưng ánh sáng tụt còn ~65–70%)!",
            with_bar=True,
            accent="#10B981",
        )
        k_card, self.kpi_key_val, self.kpi_key_sub, _ = self._make_kpi_card(
            "KHÓA BÍ MẬT & PARITY",
            "— bit",
            "Sifting + sửa lỗi + SHA-256",
            "Các bit trùng cơ sở sau khi loại mẫu kiểm tra và sửa lỗi Parity sẽ được băm SHA-256 tạo khóa AES-256-GCM mà không hề truyền qua Wi-Fi!",
            with_bar=False,
            accent="#60A5FA",
        )
        kpi_col.addWidget(q_card)
        kpi_col.addWidget(l_card)
        kpi_col.addWidget(k_card)
        kpi_wrap = QWidget()
        kpi_wrap.setMinimumWidth(260)
        kpi_wrap.setMaximumWidth(315)
        kpi_wrap.setLayout(kpi_col)
        kpi_col.setContentsMargins(0, 0, 0, 0)
        mid.addWidget(kpi_wrap, stretch=2)
        hl.addLayout(mid, stretch=1)
        lay.addWidget(hero, stretch=3)

        # THE KET QUA & HUONG DAN BUOC TIEP THEO
        explain_card = QFrame()
        explain_card.setObjectName("Card")
        el = QVBoxLayout(explain_card)
        el.setContentsMargins(14, 12, 14, 12)
        el.setSpacing(8)

        e_top = QHBoxLayout()
        self.result_title = QLabel("Chào mừng bạn đến với HERMEX — Mô phỏng Mật mã Lượng tử BB84")
        self.result_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0B1136;")
        e_top.addWidget(self.result_title, stretch=1)
        el.addLayout(e_top)

        self.result_hint = QLabel(
            "Quy trình 3 bước siêu nhanh:\n"
            "• Bước 1: Chọn Giả lập (để test ngay không cần mạch) hoặc ESP32-C3 thật.\n"
            "• Bước 2: Mở trạm ở máy Alice, rồi ở máy Bob chọn tên trạm Alice tự hiện trong LAN và bấm Kết nối.\n"
            "• Bước 3: Bấm 'Tạo khóa BB84 ngay' → Khi bật Đèn Xanh, chuyển sang tab Nhắn tin & Gửi tệp để gửi tin mật!"
        )
        self.result_hint.setWordWrap(True)
        self.result_hint.setStyleSheet("color: #334155; font-size: 12.5px; line-height: 1.4;")
        el.addWidget(self.result_hint)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        btn_go_chat = QPushButton("💬 Qua tab Nhắn tin && Gửi tệp →")
        btn_go_chat.setObjectName("SoftBtn")
        btn_go_chat.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        btn_go_learn = QPushButton("🎓 Học nhanh Chồng chập && Góc 22,5° →")
        btn_go_learn.setObjectName("SoftBtn")
        btn_go_learn.clicked.connect(lambda: self.tabs.setCurrentIndex(2))
        btn_go_3d = QPushButton("🧊 Xem Mô hình 3D && Thông số →")
        btn_go_3d.setObjectName("SoftBtn")
        btn_go_3d.clicked.connect(lambda: self.tabs.setCurrentIndex(3))
        quick_row.addWidget(btn_go_chat)
        quick_row.addWidget(btn_go_learn)
        quick_row.addWidget(btn_go_3d)
        quick_row.addStretch(1)
        el.addLayout(quick_row)

        # Dong trang thai truc tiep
        self.ticker_lbl = QLabel("Sẵn sàng · Mẹo: Có thể mở 2 cửa sổ bằng '--role alice' và '--role bob' hoặc chạy trên 2 máy tính chung Wi-Fi.")
        self.ticker_lbl.setStyleSheet(
            "background: #F1F5F9; color: #334155; border-left: 4px solid #2446E6; "
            "border-radius: 6px; padding: 6px 10px; font-family: 'JetBrains Mono', monospace; font-size: 11px;"
        )
        el.addWidget(self.ticker_lbl)
        lay.addWidget(explain_card, stretch=2)
        return w

    def _build_tab_logs(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        sp = QSplitter(Qt.Orientation.Horizontal)

        c1 = QFrame()
        c1.setObjectName("DarkCard")
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(10, 9, 10, 10)
        h1 = QHBoxLayout()
        t1 = QLabel("NHẬT KÝ PHẦN CỨNG & GIAO THỨC BB84")
        t1.setObjectName("DarkSectionTitle")
        b1 = QPushButton("Xóa")
        h1.addWidget(t1)
        h1.addStretch(1)
        h1.addWidget(b1)
        l1.addLayout(h1)
        self.log_console = QPlainTextEdit()
        self.log_console.setObjectName("ConsoleDark")
        self.log_console.setReadOnly(True)
        self.log_console.setMaximumBlockCount(1500)
        b1.clicked.connect(self.log_console.clear)
        l1.addWidget(self.log_console, stretch=1)
        sp.addWidget(c1)

        c2 = QFrame()
        c2.setObjectName("DarkCard")
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(10, 9, 10, 10)
        h2 = QHBoxLayout()
        t2 = QLabel("GÓI TIN MẠNG LAN TCP (CHỨNG MINH KHÔNG LỘ KHÓA)")
        t2.setObjectName("DarkSectionTitle")
        b2 = QPushButton("Xóa")
        h2.addWidget(t2)
        h2.addStretch(1)
        h2.addWidget(b2)
        l2.addLayout(h2)
        self.packet_console = QPlainTextEdit()
        self.packet_console.setObjectName("ConsoleDark")
        self.packet_console.setReadOnly(True)
        self.packet_console.setMaximumBlockCount(1500)
        b2.clicked.connect(self.packet_console.clear)
        l2.addWidget(self.packet_console, stretch=1)
        sp.addWidget(c2)

        lay.addWidget(sp, stretch=1)
        return w

    def _make_kpi_card(self, title: str, val: str, sub: str, help_txt: str, with_bar: bool, accent: str):
        card = QFrame()
        card.setObjectName("KpiCard")
        card.setStyleSheet(f"QFrame#KpiCard {{ border-left: 4px solid {accent}; }}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(3)
        top = QHBoxLayout()
        tl = QLabel(title)
        tl.setObjectName("KpiTitle")
        top.addWidget(tl, stretch=1)
        top.addWidget(HelpInfoButton(title, help_txt))
        lay.addLayout(top)
        vl = QLabel(val)
        vl.setObjectName("KpiValue")
        sl = QLabel(sub)
        sl.setObjectName("KpiSub")
        lay.addWidget(vl)
        bar = None
        if with_bar:
            bar = ThresholdBar()
            lay.addWidget(bar)
        lay.addWidget(sl)
        return card, vl, sl, bar

    def _step_header(self, num: str, title: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(7)
        b = QLabel(num)
        b.setObjectName("StepBadge")
        b.setFixedSize(22, 22)
        b.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t = QLabel(title)
        t.setObjectName("SectionTitle")
        row.addWidget(b)
        row.addWidget(t, stretch=1)
        return row

    def _divider(self) -> QFrame:
        d = QFrame()
        d.setFixedHeight(1)
        d.setStyleSheet("background-color: #E2E8F0;")
        return d

    # ------------------------------------------------------------------
    # KET NOI TIN HIEU CONTROLLER
    # ------------------------------------------------------------------

    def _wire_controller(self):
        self.ctrl.log_emitted.connect(self._append_log)
        self.ctrl.packet_emitted.connect(self._append_packet)
        self.ctrl.lan_state_changed.connect(self._on_lan_state_changed)
        self.ctrl.ping_updated.connect(self._on_ping_updated)
        self.ctrl.peer_info_updated.connect(self._on_peer_info)
        self.ctrl.pipeline_step_changed.connect(self._set_pipeline_step)
        self.ctrl.progress_changed.connect(self._on_progress_changed)
        self.ctrl.angle_updated.connect(self.optical_bench.set_angle)
        self.ctrl.channel_result.connect(self._on_channel_result)
        self.ctrl.key_state_changed.connect(self._on_key_state_changed)
        self.ctrl.calib_updated.connect(self._on_calib_updated)
        self.ctrl.busy_changed.connect(self._on_busy_changed)
        self.ctrl.challenge_event.connect(self.learn_hub.mark_challenge_done)
        self.ctrl.tn5_saved.connect(lambda p: QMessageBox.information(self, "Đã xuất TN5", f"Đã lưu bảng 12 cột CSV tại:\n{p}"))
        self.ctrl.error_emitted.connect(self._on_ctrl_error)

    # ------------------------------------------------------------------
    # TRANG THAI VAI TRO, CHE DO & LAN AUTO-DISCOVERY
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
        if "t_q" in data:
            self.tq_spin.setValue(int(data["t_q"]))
        if "t_l" in data:
            self.tl_spin.setValue(int(data["t_l"]))
        saved_com = data.get("com")
        if saved_com:
            idx = self.com_combo.findText(str(saved_com))
            if idx >= 0:
                self.com_combo.setCurrentIndex(idx)
        hw_mode = str(data.get("hw_mode", "virtual"))
        self._set_hw_mode(hw_mode)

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

        self.sidebar_card.setObjectName("AliceAccentCard" if is_alice else "BobAccentCard")
        self.sidebar_card.style().unpolish(self.sidebar_card)
        self.sidebar_card.style().polish(self.sidebar_card)
        self.optical_bench.set_active_role(role)

        self.discovery_box.setVisible(not is_alice)
        ips = get_local_lan_ips()
        if is_alice:
            ip_str = ", ".join(ips[:2]) if ips else "chưa có Wi-Fi/LAN"
            self.ip_hint_lbl.setText(f"Alice lắng nghe 0.0.0.0 · IP LAN cho máy Bob: {ip_str}")
            self.btn_connect_lan.setText("Mở trạm chờ LAN")
        else:
            self.ip_hint_lbl.setText("Chọn máy Alice trong danh sách tự dò phía trên hoặc nhập IP LAN máy Alice.")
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

        self.btn_hw_virtual.setStyleSheet(
            "background: #2446E6; color: #FFFFFF; border: none;" if not is_real else ""
        )
        self.btn_hw_real.setStyleSheet(
            "background: #0B1136; color: #F6C927; border: none;" if is_real else ""
        )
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
            self.ctrl.sync_virtual_settings(amb, item, broadcast=True)
            self.optical_bench.set_channel_item(item)
        else:
            self.optical_bench.set_channel_item("clean")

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
        self._detect_worker.error_occurred.connect(lambda e: (self.btn_detect_com.setEnabled(True), self.btn_detect_com.setText("Tự dò ESP32-C3 tự động"), self._append_log(f"[COM] {e}")))
        self._detect_worker.start()

    def _on_ports_detected(self, res: dict):
        self.btn_detect_com.setEnabled(True)
        self.btn_detect_com.setText("Tự dò ESP32-C3 tự động")
        self._refresh_com_ports()
        found = res.get("alice") if self.ctrl.role == "Alice" else res.get("bob")
        if found:
            self.com_combo.setCurrentText(str(found))
            self.ctrl.set_hw_mode("real", str(found))
            self._append_log(f"[COM] Tự nhận diện {self.ctrl.role} tại cổng {found}.")
        else:
            self._append_log("[COM] Không tìm thấy ESP32 phù hợp. Bạn có thể chuyển sang Chế độ Giả lập để trải nghiệm ngay!")

    def _on_peers_discovered(self, peers: List[dict]):
        self._discovered_peers = peers
        self.peer_combo.blockSignals(True)
        self.peer_combo.clear()
        if not peers:
            self.peer_combo.addItem("(Chưa thấy máy Alice trong mạng LAN...)", None)
        else:
            for p in peers:
                mode_tag = "Giả lập" if p.get("hw_mode") == "virtual" else "ESP32"
                lbl = f"🟢 {p['name']} · {p['ip']}:{p['port']} ({mode_tag})"
                self.peer_combo.addItem(lbl, p)
        self.peer_combo.blockSignals(False)
        if peers and not self.ctrl.is_connected():
            # Tu dien IP tram dau tien tim thay neu nguoi dung chua ket noi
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
            QMessageBox.warning(self, "Sai Port", "Port TCP phải là số nguyên từ 1024 đến 65535.")
            return

        ip = self.ip_input.text().strip()
        if self.ctrl.role == "Bob" and ip in ("", "0.0.0.0"):
            QMessageBox.warning(self, "Thiếu IP Alice", "Bob cần nhập IP LAN của máy Alice (hoặc bấm nút 'Cùng máy' để test 127.0.0.1).")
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
        dlg = LanDiagnosticsDialog(self.ctrl.role, self.ip_input.text().strip(), port, self)
        dlg.exec()

    # ------------------------------------------------------------------
    # HIEU CHUAN & TAO KHOA BB84
    # ------------------------------------------------------------------

    def _open_calibration_wizard(self):
        dlg = CalibrationWizardDialog(self.ctrl, self)
        dlg.apply_profile_requested.connect(self._apply_profile_key)
        dlg.exec()
        self._refresh_calib_chip()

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
                self.kpi_qber_sub.setText(f"Ngưỡng an toàn: ≤ {tq}%")
                self.kpi_l_sub.setText(f"Ngưỡng an toàn: ≥ {tl}%")
                break

    def _start_bb84_clicked(self):
        self._save_current_role_settings()
        if self.ctrl.hw_mode == "real":
            self.ctrl.set_hw_mode("real", self.com_combo.currentText())
        self.optical_bench.set_channel_state("IDLE", None)
        self.kpi_qber_val.setText("— %")
        self.kpi_l_val.setText("— %")
        self.kpi_key_val.setText("— bit")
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
        self._append_log(f"[Thử thách STEM] Đã chọn tình huống '{scenario}'. Hãy bấm 'Tạo khóa BB84 ngay'!")

    # ------------------------------------------------------------------
    # CAP NHAT UI TU CONTROLLER
    # ------------------------------------------------------------------

    def _on_lan_state_changed(self, state: str, detail: str):
        if state == "connected":
            self.lan_chip.setText(f"● Đã ghép LAN · {detail}")
            self.lan_chip.setObjectName("StatusChipOk")
            self.btn_connect_lan.setText("Ngắt kết nối LAN")
            self.btn_start_bb84.setEnabled(not self.ctrl.is_busy())
            self.progress_bar.setFormat("Đã ghép đôi LAN — Sẵn sàng tạo khóa BB84 hoặc nhắn tin")
            self._set_pipeline_step(0, False)
        elif state in ("listening", "connecting"):
            self.lan_chip.setText(f"◌ {'Đang chờ Bob' if state == 'listening' else 'Đang gọi Alice'} · {detail}")
            self.lan_chip.setObjectName("StatusChipWarn")
            self.btn_connect_lan.setText("Hủy chờ LAN")
            self.btn_start_bb84.setEnabled(False)
            self.progress_bar.setFormat("Đang chờ ghép đôi LAN 2 máy...")
        else:
            self.lan_chip.setText("● LAN: Chưa ghép đôi")
            self.lan_chip.setObjectName("StatusChipOff")
            self.btn_connect_lan.setText("Mở trạm chờ LAN" if self.ctrl.role == "Alice" else "Kết nối máy Alice")
            self.btn_start_bb84.setEnabled(False)
            self.progress_bar.setFormat("Ghép đôi 2 máy LAN để bắt đầu")
        self.lan_chip.style().unpolish(self.lan_chip)
        self.lan_chip.style().polish(self.lan_chip)

    def _on_ping_updated(self, rtt_ms: float):
        if self.ctrl.is_connected():
            peer = self.ctrl.peer_info.get("hostname", "LAN")
            self.lan_chip.setText(f"● LAN {peer} · {rtt_ms:.1f} ms")

    def _on_peer_info(self, info: dict):
        if self.ctrl.is_connected():
            self.lan_chip.setText(f"● Đã ghép {info.get('role', '')} ({info.get('hostname', '')})")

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
        self.btn_start_bb84.setText(f"Đang chạy: {task_name}" if busy else "⚡ Tạo khóa BB84 ngay")

    def _on_channel_result(self, info: dict):
        status = str(info["status"])
        qber = float(info["qber"])
        mean_l = float(info["mean_l"])
        tq = float(info.get("t_q", DEFAULT_T_Q))
        tl = float(info.get("t_l", DEFAULT_T_L))

        self.optical_bench.set_channel_state(status, mean_l)
        self.kpi_qber_val.setText(f"{qber:.1f} %")
        self.kpi_l_val.setText(f"{mean_l * 100:.0f} %")
        self.qber_bar.set_value(min(1.0, qber / 50.0), min(1.0, tq / 50.0), status)
        self.l_bar.set_value(min(1.0, mean_l), tl, status)

        if status == "GREEN":
            self.status_banner.setStyleSheet(banner_style("#DCFCE7", "#065F46", "#10B981"))
            self.status_banner.setText(f"🟢 ĐÈN XANH  |  QBER {qber:.1f}% · Sáng {mean_l * 100:.0f}%")
        elif status == "YELLOW":
            self.status_banner.setStyleSheet(banner_style("#FEF3C7", "#92400E", "#F59E0B"))
            self.status_banner.setText(f"🟡 ĐÈN VÀNG  |  Vật cản che tia (L = {mean_l * 100:.0f}%)")
        else:
            self.status_banner.setStyleSheet(banner_style("#FFE4E6", "#9F1239", "#E11D48"))
            self.status_banner.setText(f"🔴 ĐÈN ĐỎ  |  Nghi ngờ Eve · ĐÃ HỦY KHÓA!")

        self.result_title.setText(str(info.get("title", "")))
        self.result_hint.setText(str(info.get("hint", "")))
        self.btn_save_tn5.setEnabled(self.ctrl.role == "Bob")

    def _on_key_state_changed(self, active: bool, n_bits: int, fp: str, reason: str):
        if active:
            self.kpi_key_val.setText(f"{n_bits} bit")
            self.kpi_key_sub.setText(f"Khóa #{fp} · AES-256-GCM sẵn sàng")
        else:
            self.kpi_key_val.setText("Đã khóa")
            self.kpi_key_sub.setText(reason[:48])

    def _on_calib_updated(self, _calib: dict, _analysis: dict):
        self._refresh_calib_chip()

    def _refresh_calib_chip(self):
        cal = self.ctrl.calib_2d
        if cal and cal.get("per_bob_angle"):
            self.calib_btn_chip.setText(f"✓ Hiệu chuẩn 2D (I_dark={cal.get('i_dark_cal', 0):.0f})")
            self.calib_btn_chip.setStyleSheet(
                "background: #0F2F2A; color: #6EE7B7; border: 1px solid #10B981; "
                "border-radius: 7px; padding: 5px 11px; font-size: 11.5px; font-weight: 700;"
            )
        else:
            self.calib_btn_chip.setText("⚙ Hiệu chuẩn 2D: Chưa quét")
            self.calib_btn_chip.setStyleSheet(
                "background: #2B2108; color: #FDE68A; border: 1px solid #D97706; "
                "border-radius: 7px; padding: 5px 11px; font-size: 11.5px; font-weight: 700;"
            )

    def _append_log(self, text: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_console.appendPlainText(f"[{ts}] {text}")
        self.ticker_lbl.setText(f"[{ts}] {text}")

    def _append_packet(self, direction: str, msg: dict, nbytes: int):
        self._packet_count += 1
        self.tabs.setTabText(4, f"📡 Nhật ký LAN ({self._packet_count})")
        ts = datetime.now().strftime("%H:%M:%S")
        safe_copy = dict(msg)
        if "ciphertext_hex" in safe_copy and len(str(safe_copy["ciphertext_hex"])) > 64:
            safe_copy["ciphertext_hex"] = str(safe_copy["ciphertext_hex"])[:64] + f"...({len(str(safe_copy['ciphertext_hex'])) // 2} B)"
        raw = json.dumps(safe_copy, ensure_ascii=False)
        self.packet_console.appendPlainText(f"[{ts}] {direction} ({nbytes} B): {raw}")

    def _on_ctrl_error(self, msg: str):
        self.ticker_lbl.setText(f"⚠ {msg}")

    def closeEvent(self, event):
        self._save_current_role_settings()
        self._stop_discovery_threads()
        self.ctrl.disconnect_lan()
        super().closeEvent(event)
