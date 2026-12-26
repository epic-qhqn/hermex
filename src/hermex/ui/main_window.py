"""Cua so chinh HERMEX Studio: Dao guong Alice <-> Bob, gon khong ngoac thua, Hotspot 1 cham, Game Pixel Art & AES."""
from datetime import datetime
import ipaddress
import json
import os
import re
import socket
from typing import Dict, List, Optional

from PyQt6.QtCore import QEvent, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QDesktopServices
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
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
    QWidgetAction,
)

from ..core.app_logger import ROOT_DIR, HermexLogger, _infer_category, set_active_logger
from ..core.calibration import (
    SETTINGS_PATH,
    get_servo_trim,
    has_bad_calib_contrast,
    load_settings,
    save_settings_role,
)
from ..core.hardware import (
    VIRTUAL_AMBIENT_PRESETS,
    VIRTUAL_CHANNEL_ITEMS,
    AutoDetectComWorker,
    QuickHwTestWorker,
    list_available_ports,
)
from ..core.lan_transport import (
    LanDiscoveryBroadcaster,
    LanDiscoveryListener,
    generate_pin,
    get_local_lan_ips,
    run_lan_diagnostics,
)
from ..core.protocol_session import HermexSessionController
from ..core.qkd_engine import (
    CONDITION_PRESETS,
    DEFAULT_LASER_PWM,
    DEFAULT_N_SAMPLES,
    DEFAULT_T_L,
    DEFAULT_T_Q,
    DEFAULT_WAIT_MS,
    ENVIRONMENT_PROFILES,
    LASER_PWM_WARN_THRESHOLD,
)
from ..core.sound_fx import SFX
from ..core.threads import retire_thread
from ..core.wifi_hotspot import HotspotInfo, HotspotWorker
from .calibration_wizard import CalibrationWizardDialog
from .chat_panel import ChatPanelWidget
from .circuit_viewer import CircuitDiagramsDialog
from .click_guard import click_ok, dispose_dialog
from .firmware_dialog import Esp32FlasherDialog
from .help_coach import ConceptHelpButton, StemMiniLabDialog, StoryIntroDialog
from .optical_bench_2d import OpticalBench2DWidget
from .optical_bench_3d import Model3DInspectorDialog
from .pixel_game import PixelGameWidget
from .pixel_sprites import get_icon
from .quantum_cards import CHANNEL_CURIOSITY_PROMPTS, QuantumFactCard
from .ux_tour import ContextCoachBar, SpotlightTourOverlay
from .theme import (
    HERMEX_SHARP_QSS,
    clear_inline_style,
    fit_to_screen,
    rescale_inline_fonts,
    HermexLogoWidget,
    RoleBackdrop,
    ThresholdBar,
    add_hard_shadow,
    banner_css,
    build_hermex_icon,
    build_hermex_qss,
    get_font_scale_key,
    set_font_scale_key,
)


def _find_free_localhost_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class LanDiagnosticsDialog(QDialog):
    """Kiem tra ket noi mang 2 may va lenh mo cong Firewall."""

    def __init__(self, role: str, ip_text: str, port: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sửa lỗi mạng")
        self.resize(580, 420)
        res = run_lan_diagnostics(role, ip_text, port)
        self._ps_cmd = str(res["firewall_ps_command"])

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)
        h = QLabel(f"KIỂM TRA MẠNG · {role.upper()}")
        h.setObjectName("SidebarHeading")
        lay.addWidget(h)

        bg_map = {"ok": "#E8FFF4", "warn": "#FFF9DB", "error": "#FFE5EA", "info": "#F4F6FD"}
        for chk in res["checks"]:
            box = QFrame()
            box.setStyleSheet(f"QFrame {{ background: {bg_map.get(chk['level'], '#F4F6FD')}; border: 2px solid #080B33; }}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 6, 10, 6)
            t = QLabel(chk["title"])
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
        fl.addWidget(QLabel("Nếu 2 máy vẫn không thấy nhau, dán lệnh này vào PowerShell:"))
        cmd_edit = QLineEdit(self._ps_cmd)
        cmd_edit.setReadOnly(True)
        copy_btn = QPushButton("Sao chép lệnh")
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
        QMessageBox.information(self, "Đã sao chép", "Đã chép lệnh mở cổng Firewall.")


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
        self._pending_solo_action: Optional[str] = None
        self._detected_alice_port: str = ""
        self._detected_bob_port: str = ""
        self._tried_scenarios: set = set()
        self._solo_peer: Optional[HermexSessionController] = None
        self._hotspot_worker: Optional[HotspotWorker] = None
        self._hotspot_on: bool = False
        self._last_ports_snapshot: List[str] = []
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

        # Tu dong do cam ESP32 nen khi bat che do Mach that (Plug-and-Play)
        self._esp_watch_timer = QTimer(self)
        self._esp_watch_timer.setInterval(2500)
        self._esp_watch_timer.timeout.connect(self._watch_esp32_hotplug)

        # Nhip nhan vien nhe cho nut 'buoc tiep theo' (A3 - dung khi an tab/cua so)
        self._hint_target: Optional[QPushButton] = None
        self._hint_on: bool = False
        self._hint_pulse_timer = QTimer(self)
        self._hint_pulse_timer.setInterval(520)
        self._hint_pulse_timer.timeout.connect(self._tick_hint_pulse)
        self._tour: Optional[SpotlightTourOverlay] = None
        self._story_seen: bool = False
        self._tour_seen: bool = False
        self._game_tour_seen: bool = False
        self._coach_dismissed: bool = False
        self._font_scale: str = "medium"
        self._low_power_fps: bool = False
        self._game_high_scores: List[dict] = []
        self._link_before_real: str = "solo"
        self._link_mode: str = "solo"  # "solo" (1 may tu dong vai kia) | "lan" (2 may qua Wi-Fi)
        self._pending_solo_chat: Optional[tuple] = None
        self._pending_quick_send: Optional[str] = None
        self._active_quick_send_text: Optional[str] = None
        self._quick_send_calibrating: bool = False
        self._log_ui_enabled: bool = True
        self._log_filter_cat: str = "ALL"
        self._log_show_verbose: bool = True
        self.logger = HermexLogger(role=initial_role or "alice")
        set_active_logger(self.logger)
        self.logger.log("SYS", f"MainWindow init role={initial_role} mode={initial_mode} settings={settings_path}")
        self._dismissed_role_hint: Optional[tuple] = None
        self._suggested_role_info: Optional[tuple] = None
        self._tour_tab: int = 0

        self.setWindowTitle("HERMEX")
        self.setWindowIcon(build_hermex_icon())
        self.resize(1320, 800)
        self.setMinimumSize(980, 640)
        self.setStyleSheet(HERMEX_SHARP_QSS)

        self._build_ui()
        self._wire_controller()
        self._restore_initial_state()

    # ------------------------------------------------------------------
    # XAY DUNG GIAO DIEN GON SACH · DAO GUONG ALICE <-> BOB
    # ------------------------------------------------------------------
    def _build_ui(self):
        self.backdrop = RoleBackdrop()
        self.backdrop.setObjectName("CentralRoot")
        self.setCentralWidget(self.backdrop)
        outer = QVBoxLayout(self.backdrop)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # === TOP BAR TOI GIAN (KHONG MO NGOAC, ICON PIXEL THAY EMOJI) ===
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(60)
        self.top_bar_lay = QHBoxLayout(top_bar)
        self.top_bar_lay.setContentsMargins(14, 8, 14, 8)
        self.top_bar_lay.setSpacing(8)

        self.brand_box = QWidget()
        bb_l = QHBoxLayout(self.brand_box)
        bb_l.setContentsMargins(0, 0, 0, 0)
        bb_l.setSpacing(8)
        bb_l.addWidget(HermexLogoWidget())
        b_title = QLabel("HERMEX")
        b_title.setObjectName("BrandTitle")
        bb_l.addWidget(b_title)

        self.role_seg = QFrame()
        self.role_seg.setObjectName("RoleSegment")
        rl = QHBoxLayout(self.role_seg)
        rl.setContentsMargins(2, 2, 2, 2)
        rl.setSpacing(2)
        self.btn_role_alice = QPushButton("Alice")
        self.btn_role_alice.setIcon(get_icon("laptop_red"))
        self.btn_role_alice.setObjectName("RoleSegAlice")
        self.btn_role_alice.setCheckable(True)
        self.btn_role_alice.setChecked(True)
        self.btn_role_bob = QPushButton("Bob")
        self.btn_role_bob.setIcon(get_icon("laptop_blue"))
        self.btn_role_bob.setObjectName("RoleSegBob")
        self.btn_role_bob.setCheckable(True)
        rl.addWidget(self.btn_role_alice)
        rl.addWidget(self.btn_role_bob)

        self.status_box = QWidget()
        self.status_lay = QHBoxLayout(self.status_box)
        self.status_lay.setContentsMargins(0, 0, 0, 0)
        self.status_lay.setSpacing(4)
        self.mode_chip = QLabel("1 MÁY · TỰ THỬ")
        self.mode_chip.setObjectName("ModeChipSolo")
        self.mode_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lan_chip = QLabel("Sẵn sàng")
        self.lan_chip.setObjectName("LanChipOff")
        self.status_lay.addWidget(self.mode_chip)
        self.status_lay.addWidget(self.lan_chip)

        self.util_box = QWidget()
        ul = QHBoxLayout(self.util_box)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(6)

        self.btn_sfx = QPushButton("Âm")
        self.btn_sfx.setIcon(get_icon("alarm"))
        self.btn_sfx.setObjectName("TopUtilBtn")
        self.btn_sfx.setCheckable(True)
        self.btn_sfx.setChecked(True)
        self.btn_sfx.setToolTip("Bật / tắt âm thanh")
        self.btn_sfx.clicked.connect(self._toggle_sound)
        ul.addWidget(self.btn_sfx)

        self.btn_minilab = QPushButton("Khám phá")
        self.btn_minilab.setIcon(get_icon("gem_gold"))
        self.btn_minilab.setObjectName("TopUtilBtn")
        self.btn_minilab.setToolTip("Tìm hiểu kiến thức và làm thử thách")
        self.btn_minilab.clicked.connect(lambda: self._open_minilab_dialog(0))
        ul.addWidget(self.btn_minilab)

        self.btn_help_tour = QPushButton("?")
        self.btn_help_tour.setObjectName("TopUtilBtn")
        self.btn_help_tour.setFixedWidth(34)
        self.btn_help_tour.setToolTip("Hướng dẫn màn hình đang mở")
        self.btn_help_tour.clicked.connect(lambda: self.start_tour())
        ul.addWidget(self.btn_help_tour)

        self.btn_tech_menu = QToolButton()
        self.btn_tech_menu.setObjectName("TopUtilBtn")
        self.btn_tech_menu.setIcon(get_icon("gear"))
        self.btn_tech_menu.setText(" Cài đặt")
        self.btn_tech_menu.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_tech_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        tech_menu = QMenu(self.btn_tech_menu)

        # Nhan nho mau do/xanh bao ro dang o tram Alice hay Bob ngay dau menu Cai dat
        self.menu_role_lbl = QLabel("Đang ở trạm: ALICE")
        self.menu_role_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        role_wa = QWidgetAction(tech_menu)
        role_wa.setDefaultWidget(self.menu_role_lbl)
        tech_menu.addAction(role_wa)
        tech_menu.addSeparator()

        # Nhom 1: Phan cung & Mang
        self.act_calib = QAction("Chỉnh cảm biến", self)
        self.act_calib.triggered.connect(self._open_calibration_wizard)
        tech_menu.addAction(self.act_calib)

        self.act_flash = QAction("Cài mạch ESP32", self)
        self.act_flash.triggered.connect(self._open_esp32_flasher)
        tech_menu.addAction(self.act_flash)

        self.act_diag = QAction("Sửa lỗi mạng", self)
        self.act_diag.triggered.connect(self._open_lan_diagnostics)
        tech_menu.addAction(self.act_diag)

        # Menu con khi noi 2 may (C2 + C3)
        net_menu = tech_menu.addMenu("Khi nối 2 máy")
        self.act_net_auto = QAction("Tự chỉnh", self, checkable=True)
        self.act_net_far = QAction("Wi-Fi yếu", self, checkable=True)
        self.act_net_off = QAction("Đặt gần nhau", self, checkable=True)
        self.act_net_auto.setChecked(True)
        self.act_net_auto.triggered.connect(lambda: self._set_net_mode("auto"))
        self.act_net_far.triggered.connect(lambda: self._set_net_mode("far"))
        self.act_net_off.triggered.connect(lambda: self._set_net_mode("off"))
        net_menu.addAction(self.act_net_auto)
        net_menu.addAction(self.act_net_far)
        net_menu.addAction(self.act_net_off)
        net_menu.addSeparator()
        self.act_net_batch = QAction("Gửi nhanh (ảo)", self, checkable=True)
        self.act_net_batch.setChecked(True)
        self.act_net_batch.setToolTip("Chỉ áp dụng khi cả 2 máy chạy mô phỏng; mạch ESP32 thật luôn đo từng lượt.")
        self.act_net_batch.triggered.connect(lambda on: self._set_net_batch(on))
        net_menu.addAction(self.act_net_batch)

        self.act_lab_mode = QAction("Chế độ nâng cao", self, checkable=True)
        self.act_lab_mode.setChecked(self._ui_mode == "lab")
        self.act_lab_mode.triggered.connect(lambda on: self._set_ui_mode("lab" if on else "learn"))
        tech_menu.addAction(self.act_lab_mode)

        tech_menu.addSeparator()

        # Nhom 2: Giao dien & Hieu nang
        font_menu = tech_menu.addMenu("Cỡ chữ")
        self.act_font_small = QAction("Nhỏ", self, checkable=True)
        self.act_font_medium = QAction("Vừa (mặc định)", self, checkable=True)
        self.act_font_large = QAction("Lớn", self, checkable=True)
        self.act_font_medium.setChecked(True)
        self.act_font_small.triggered.connect(lambda: self._set_font_scale("small"))
        self.act_font_medium.triggered.connect(lambda: self._set_font_scale("medium"))
        self.act_font_large.triggered.connect(lambda: self._set_font_scale("large"))
        font_menu.addAction(self.act_font_small)
        font_menu.addAction(self.act_font_medium)
        font_menu.addAction(self.act_font_large)

        self.act_low_power = QAction("Tiết kiệm pin (30 FPS)", self, checkable=True)
        self.act_low_power.setChecked(False)
        self.act_low_power.triggered.connect(lambda on: self._toggle_low_power_fps(bool(on), save=True))
        tech_menu.addAction(self.act_low_power)

        self.act_logs_tab = QAction("Nhật ký", self, checkable=True)
        self.act_logs_tab.setChecked(False)
        self.act_logs_tab.triggered.connect(self._toggle_logs_tab)
        tech_menu.addAction(self.act_logs_tab)

        tech_menu.addSeparator()

        # Nhom 3: Hoc tap & Mo hinh
        act_story = QAction("Câu chuyện lượng tử", self)
        act_story.triggered.connect(self.open_story_intro)
        tech_menu.addAction(act_story)

        act_tour = QAction("Hướng dẫn", self)
        act_tour.triggered.connect(lambda: self.start_tour())
        tech_menu.addAction(act_tour)

        act_reset_guide = QAction("Đặt lại hướng dẫn", self)
        act_reset_guide.triggered.connect(self._reset_onboarding_cache)
        tech_menu.addAction(act_reset_guide)

        act_svg = QAction("Sơ đồ mạch", self)
        act_svg.triggered.connect(self._open_circuit_dialog)
        tech_menu.addAction(act_svg)

        act_3d = QAction("Mô hình 3D", self)
        act_3d.triggered.connect(self._open_full_3d_dialog)
        tech_menu.addAction(act_3d)

        self.btn_tech_menu.setMenu(tech_menu)
        ul.addWidget(self.btn_tech_menu)

        self.top_bar_lay.addWidget(self.brand_box)
        self.top_bar_lay.addWidget(self.role_seg)
        self.top_bar_lay.addStretch(1)
        self.top_bar_lay.addWidget(self.status_box)
        self.top_bar_lay.addWidget(self.util_box)
        outer.addWidget(top_bar)

        # === KHONG GIAN CHINH (SE DAO GUONG KHI DOI ALICE <-> BOB) ===
        ws = QWidget()
        self.ws_lay = QHBoxLayout(ws)
        self.ws_lay.setContentsMargins(12, 10, 12, 12)
        self.ws_lay.setSpacing(12)

        # --- COT DIEU KHIEN SIEU GON (CHI 3 KHOI LON) ---
        self.sidebar_card = QFrame()
        self.sidebar_card.setObjectName("SidebarCard")
        self.sidebar_card.setFixedWidth(296)
        add_hard_shadow(self.sidebar_card, dy=5)
        sb_outer = QVBoxLayout(self.sidebar_card)
        sb_outer.setContentsMargins(10, 10, 10, 10)
        sb_outer.setSpacing(8)

        sb_scroll = QScrollArea()
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_inner = QWidget()
        sb_inner.setMaximumWidth(270)
        sb = QVBoxLayout(sb_inner)
        sb.setContentsMargins(0, 0, 2, 0)
        sb.setSpacing(6)
        sb_scroll.setWidget(sb_inner)
        sb_outer.addWidget(sb_scroll, stretch=1)

        # KHOI 1: THIET BI
        sb.addLayout(self._step_header("1", "THIẾT BỊ"))
        hw_row = QHBoxLayout()
        hw_row.setSpacing(6)
        self.btn_hw_virtual = QPushButton("Mô phỏng")
        self.btn_hw_virtual.setObjectName("SegModeBtn")
        self.btn_hw_virtual.setCheckable(True)
        self.btn_hw_virtual.setChecked(True)
        self.btn_hw_real = QPushButton("Mạch ESP32")
        self.btn_hw_real.setObjectName("SegModeBtn")
        self.btn_hw_real.setCheckable(True)
        hw_row.addWidget(self.btn_hw_virtual, stretch=1)
        hw_row.addWidget(self.btn_hw_real, stretch=1)
        sb.addLayout(hw_row)

        # Hop tinh trang ESP32 Plug-and-Play (cam la tu nhan!)
        self.real_box = QFrame()
        self.real_box.setObjectName("SoftBox")
        rl_hw = QVBoxLayout(self.real_box)
        rl_hw.setContentsMargins(8, 7, 8, 7)
        rl_hw.setSpacing(5)
        self.esp_status_lbl = QLabel("Cắm cáp USB-C để tự nhận mạch...")
        self.esp_status_lbl.setWordWrap(True)
        self.esp_status_lbl.setStyleSheet("font-weight: 700; color: #080B33; font-size: 11.5px;")
        rl_hw.addWidget(self.esp_status_lbl)

        # Thanh goi y doi tram (KHONG tu dong chuyen vai, nguoi dung co the bam Bo qua)
        self.role_suggest_bar = QFrame()
        self.role_suggest_bar.setObjectName("RoleSuggestBar")
        self.role_suggest_bar.setStyleSheet(
            "QFrame#RoleSuggestBar { background: #FFF9DB; border: 2px solid #080B33; border-radius: 0px; }"
        )
        rs_lay = QVBoxLayout(self.role_suggest_bar)
        rs_lay.setContentsMargins(6, 5, 6, 5)
        rs_lay.setSpacing(4)
        self.role_suggest_lbl = QLabel("")
        self.role_suggest_lbl.setWordWrap(True)
        self.role_suggest_lbl.setStyleSheet("color: #080B33; font-size: 11px; font-weight: 700; border: none;")
        rs_lay.addWidget(self.role_suggest_lbl)
        rs_btns = QHBoxLayout()
        rs_btns.setSpacing(4)
        self.btn_role_suggest_go = QPushButton("Đổi sang Alice")
        self.btn_role_suggest_go.setObjectName("PrimaryBtn")
        self.btn_role_suggest_go.clicked.connect(self._accept_role_suggestion)
        self.btn_role_suggest_skip = QPushButton("Bỏ qua")
        self.btn_role_suggest_skip.clicked.connect(self._dismiss_role_suggestion)
        rs_btns.addWidget(self.btn_role_suggest_go, stretch=1)
        rs_btns.addWidget(self.btn_role_suggest_skip)
        rs_lay.addLayout(rs_btns)
        self.role_suggest_bar.setVisible(False)
        rl_hw.addWidget(self.role_suggest_bar)

        self.com_combo = QComboBox()
        self.com_combo.setVisible(False)  # chi hien khi can chon tay trong KHKT
        rl_hw.addWidget(self.com_combo)

        hw_act = QHBoxLayout()
        self.btn_detect_com = QPushButton("Quét")
        self.btn_flash_esp = QPushButton("Nạp mạch")
        self.btn_flash_esp.setIcon(get_icon("bolt"))
        self.btn_flash_esp.setObjectName("SoftCobaltBtn")
        self.btn_flash_esp.clicked.connect(self._open_esp32_flasher)
        hw_act.addWidget(self.btn_detect_com)
        hw_act.addWidget(self.btn_flash_esp, stretch=1)
        rl_hw.addLayout(hw_act)
        self.real_box.setVisible(False)
        sb.addWidget(self.real_box)

        # KHOI 2: KET NOI (TACH RO 1 MAY MO PHONG vs 2 MAY QUA WI-FI)
        sb.addWidget(self._divider())
        sb.addLayout(self._step_header("2", "KẾT NỐI"))

        self.link_seg = QWidget()
        link_row = QHBoxLayout(self.link_seg)
        link_row.setContentsMargins(0, 0, 0, 0)
        link_row.setSpacing(6)
        self.btn_link_solo = QPushButton("1 máy")
        self.btn_link_solo.setObjectName("SegModeBtn")
        self.btn_link_solo.setCheckable(True)
        self.btn_link_solo.setChecked(True)
        self.btn_link_solo.setToolTip("Tự đóng vai máy kia trên cùng 1 máy tính")
        self.btn_link_solo.clicked.connect(lambda: self._pick_link_mode("solo"))
        self.btn_link_lan = QPushButton("2 máy")
        self.btn_link_lan.setObjectName("SegModeBtn")
        self.btn_link_lan.setCheckable(True)
        self.btn_link_lan.setToolTip("Nối 2 máy tính thật qua chung mạng Wi-Fi")
        self.btn_link_lan.clicked.connect(lambda: self._pick_link_mode("lan"))
        link_row.addWidget(self.btn_link_solo, stretch=1)
        link_row.addWidget(self.btn_link_lan, stretch=1)
        sb.addWidget(self.link_seg)

        self.link_mode_badge = QLabel("ĐANG CHỌN: 1 MÁY (mô phỏng)")
        self.link_mode_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.link_mode_badge.setWordWrap(True)
        self.link_mode_badge.setStyleSheet(
            "background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            "border-radius: 0px; padding: 2px 6px; font-size: 10px; font-weight: 800;"
        )
        sb.addWidget(self.link_mode_badge)

        # Khung gon 1 hang cho che do 1 may (mac dinh khi Mo phong)
        self.solo_info_box = QFrame()
        self.solo_info_box.setObjectName("SoftBox")
        sil = QHBoxLayout(self.solo_info_box)
        sil.setContentsMargins(8, 5, 8, 5)
        sil.setSpacing(6)
        self.solo_info_lbl = QLabel("Tự đóng vai máy kia.")
        self.solo_info_lbl.setWordWrap(True)
        self.solo_info_lbl.setStyleSheet("font-size: 11px; color: #232A52; font-weight: 600;")
        sil.addWidget(self.solo_info_lbl, stretch=1)
        self.btn_solo_demo = QPushButton("Thử ngay")
        self.btn_solo_demo.setObjectName("SoftCobaltBtn")
        self.btn_solo_demo.clicked.connect(self._toggle_solo_demo)
        self.btn_solo_demo.setToolTip("Chơi thử một mình, máy tự đóng vai còn lại cho bạn")
        sil.addWidget(self.btn_solo_demo)
        sb.addWidget(self.solo_info_box)

        # Khung ghep doi 2 may qua Wi-Fi / LAN
        self.lan_connect_box = QWidget()
        lcb = QVBoxLayout(self.lan_connect_box)
        lcb.setContentsMargins(0, 0, 0, 0)
        lcb.setSpacing(5)

        self.lan_guide_lbl = QLabel("")
        self.lan_guide_lbl.setWordWrap(True)
        self.lan_guide_lbl.setStyleSheet(
            "color: #4D5682; border: none; background: transparent; "
            "padding: 1px 2px; font-size: 10.5px; font-weight: 600;"
        )
        lcb.addWidget(self.lan_guide_lbl)

        # Nut 1 cham Phat Wi-Fi noi bo tren may Alice
        self.btn_hotspot = QPushButton("Phát Wi-Fi")
        self.btn_hotspot.setIcon(get_icon("bolt"))
        self.btn_hotspot.setObjectName("SoftCobaltBtn")
        self.btn_hotspot.clicked.connect(self._toggle_windows_hotspot)
        self.btn_hotspot.setToolTip("Alice phát Wi-Fi riêng để máy Bob nối vào")
        lcb.addWidget(self.btn_hotspot)

        self.hotspot_card = QFrame()
        self.hotspot_card.setObjectName("CoachStrip")
        hcl = QVBoxLayout(self.hotspot_card)
        hcl.setContentsMargins(8, 6, 8, 6)
        hcl.setSpacing(2)
        self.hotspot_lbl = QLabel("")
        self.hotspot_lbl.setWordWrap(True)
        self.hotspot_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 800; color: #080B33;")
        hcl.addWidget(self.hotspot_lbl)
        self.hotspot_card.setVisible(False)
        lcb.addWidget(self.hotspot_card)

        # Ben Bob: Tu do thay Alice trong Wi-Fi va bam 1 cham la noi
        self.discovery_box = QFrame()
        self.discovery_box.setObjectName("SoftBox")
        dl = QVBoxLayout(self.discovery_box)
        dl.setContentsMargins(8, 6, 8, 6)
        dl.setSpacing(4)
        dl.addWidget(self._field_lbl("Máy Alice gần đây:"))
        self.peer_combo = QComboBox()
        self.peer_combo.addItem("Đang tìm Alice...", None)
        self.peer_combo.currentIndexChanged.connect(self._on_discovered_peer_chosen)
        dl.addWidget(self.peer_combo)
        self.discovery_box.setVisible(False)
        lcb.addWidget(self.discovery_box)

        # PIN ghep doi: Alice thay ma 6 so, Bob nhap vao (chi ngan may la trong lop)
        self.pin_show = QLabel("")
        self.pin_show.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pin_show.setToolTip("Đọc 6 số này cho bạn ngồi máy Bob")
        self.pin_show.setStyleSheet(
            "background: #080B33; color: #FFD43B; border: 2px solid #080B33; padding: 5px; "
            "font-family: 'JetBrains Mono', monospace; font-size: 17px; font-weight: 800;"
        )
        self.pin_show.setVisible(False)
        lcb.addWidget(self.pin_show)
        self.pin_input = QLineEdit()
        self.pin_input.setMaxLength(40)  # du cho de dan ca "PIN 123 456", _clean_pin_input loc lai con 6 so
        self.pin_input.textChanged.connect(self._clean_pin_input)
        self.pin_input.setPlaceholderText("PIN 6 số từ máy Alice")
        self.pin_input.setToolTip("Hỏi bạn ngồi máy Alice")
        self.pin_input.setVisible(False)
        lcb.addWidget(self.pin_input)

        self.btn_connect_lan = QPushButton("Chờ Bob")
        self.btn_connect_lan.setObjectName("SoftCobaltBtn")
        self.btn_connect_lan.setToolTip("Nối 2 máy tính chung Wi-Fi")
        lcb.addWidget(self.btn_connect_lan)

        # Nut phu mo nhap IP tay khi can (an mac dinh de nguoi moi khong roi!)
        self.btn_toggle_ip = QPushButton("Nhập IP ▾")
        self.btn_toggle_ip.setCheckable(True)
        self.btn_toggle_ip.setStyleSheet("border: none; background: transparent; color: #4D5682; font-size: 11px; text-align: left; padding: 2px;")
        self.btn_toggle_ip.toggled.connect(self._toggle_manual_ip)
        lcb.addWidget(self.btn_toggle_ip)

        self.manual_ip_box = QFrame()
        self.manual_ip_box.setObjectName("SoftBox")
        ml = QVBoxLayout(self.manual_ip_box)
        ml.setContentsMargins(8, 6, 8, 6)
        ml.setSpacing(4)
        net_grid = QGridLayout()
        net_grid.setSpacing(4)
        self.ip_input = QLineEdit("0.0.0.0")
        self.ip_input.setMinimumWidth(0)
        self.port_input = QLineEdit("5050")
        self.port_input.setFixedWidth(54)
        self.btn_same_pc = QPushButton("Cùng máy")
        net_grid.addWidget(self.ip_input, 0, 0)
        net_grid.addWidget(self.port_input, 0, 1)
        net_grid.addWidget(self.btn_same_pc, 0, 2)
        net_grid.setColumnStretch(0, 1)
        ml.addLayout(net_grid)
        self.ip_hint_lbl = QLabel("")
        self.ip_hint_lbl.setObjectName("MutedNote")
        self.ip_hint_lbl.setWordWrap(True)
        ml.addWidget(self.ip_hint_lbl)
        self.manual_ip_box.setVisible(False)
        lcb.addWidget(self.manual_ip_box)

        self.lan_connect_box.setVisible(False)
        sb.addWidget(self.lan_connect_box)

        # The Kien thuc Vat ly Luong tu lap day khoang trong Sidebar mot cach thu vi & bo ich
        self.fact_card = QuantumFactCard()
        self.fact_card.open_minilab_tab.connect(self._open_minilab_dialog)
        self.fact_card.try_requested.connect(self._on_fact_try)
        sb.addWidget(self.fact_card)

        # Hop tinh chinh nang cao gon 3 tab (chi hien khi bat 'Che do nang cao' trong Cai dat)
        self.lab_params_box = QFrame()
        self.lab_params_box.setObjectName("SoftBox")
        lp = QVBoxLayout(self.lab_params_box)
        lp.setContentsMargins(6, 6, 6, 6)
        lp.setSpacing(4)
        lp_hdr_row = QHBoxLayout()
        lp_hdr_row.setContentsMargins(0, 0, 0, 0)
        lp_hdr = QLabel("NÂNG CAO")
        lp_hdr.setObjectName("SidebarHeading")
        self.lab_role_badge = QLabel("ALICE")
        self.lab_role_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lp_hdr_row.addWidget(lp_hdr, stretch=1)
        lp_hdr_row.addWidget(self.lab_role_badge)
        lp.addLayout(lp_hdr_row)

        self.lab_tabs = QTabWidget()
        self.lab_tabs.setObjectName("WorkspaceTabs")
        self.lab_tabs.tabBar().setStyleSheet("QTabBar::tab { padding: 5px 6px; font-size: 11px; margin-right: 2px; min-width: 0px; }")
        self.lab_tabs.tabBar().setUsesScrollButtons(False)

        # Tab 1: Phien BB84
        t_sess = QWidget()
        gs = QGridLayout(t_sess)
        gs.setContentsMargins(6, 6, 6, 6)
        gs.setHorizontalSpacing(6)
        gs.setVerticalSpacing(5)
        self.nbits_spin = QSpinBox()
        self.nbits_spin.setRange(24, 600)
        self.nbits_spin.setValue(240)
        self.nbits_spin.setMinimumWidth(0)
        self.keybits_spin = QSpinBox()
        self.keybits_spin.setRange(16, 256)
        self.keybits_spin.setSingleStep(8)
        self.keybits_spin.setValue(128)
        self.keybits_spin.setSuffix(" bit")
        self.keybits_spin.setMinimumWidth(0)
        self.keybits_spin.setToolTip("Đủ số bit này mới mở khóa. Ít hơn thì nhanh hơn.")
        self.keybits_spin.valueChanged.connect(lambda v: setattr(self.ctrl, "key_target_bits", int(v)))
        self.wait_spin = QSpinBox()
        self.wait_spin.setRange(150, 2000)
        self.wait_spin.setSingleStep(25)
        self.wait_spin.setValue(DEFAULT_WAIT_MS)
        self.wait_spin.setSuffix(" ms")
        self.wait_spin.setMinimumWidth(0)
        self.samples_spin = QSpinBox()
        self.samples_spin.setRange(1, 9)
        self.samples_spin.setSingleStep(2)
        self.samples_spin.setValue(DEFAULT_N_SAMPLES)
        self.samples_spin.setMinimumWidth(0)
        for row_i, (lbl_txt, sp_w) in enumerate((
            ("Số tia:", self.nbits_spin),
            ("Khóa:", self.keybits_spin),
            ("Chờ Bob:", self.wait_spin),
            ("Số mẫu:", self.samples_spin),
        )):
            gs.addWidget(self._field_lbl(lbl_txt), row_i, 0)
            gs.addWidget(sp_w, row_i, 1)
        gs.setColumnStretch(1, 1)
        self.lab_tabs.addTab(t_sess, "Phiên")

        # Tab 2: Tia & Loi
        t_sig = QWidget()
        ls = QVBoxLayout(t_sig)
        ls.setContentsMargins(6, 6, 6, 6)
        ls.setSpacing(5)
        sg = QGridLayout()
        sg.setHorizontalSpacing(6)
        sg.setVerticalSpacing(5)
        self.tq_spin = QSpinBox()
        self.tq_spin.setRange(5, 25)
        self.tq_spin.setValue(round(DEFAULT_T_Q))
        self.tq_spin.setSuffix("%")
        self.tq_spin.setMinimumWidth(0)
        self.tl_spin = QSpinBox()
        self.tl_spin.setRange(55, 90)
        self.tl_spin.setValue(round(DEFAULT_T_L * 100))
        self.tl_spin.setSuffix("%")
        self.tl_spin.setMinimumWidth(0)
        sg.addWidget(self._field_lbl("Lỗi tối đa:"), 0, 0)
        sg.addWidget(self.tq_spin, 0, 1)
        sg.addWidget(self._field_lbl("Sáng tối thiểu:"), 1, 0)
        sg.addWidget(self.tl_spin, 1, 1)
        sg.setColumnStretch(1, 1)
        ls.addLayout(sg)

        self.lab_pwm_warn_lbl = QLabel("Cảnh báo: PWM > 5 tia mạnh, dễ hỏng LDR!")
        self.lab_pwm_warn_lbl.setWordWrap(True)
        self.lab_pwm_warn_lbl.setStyleSheet(
            "background: #FFF1F2; color: #B00E37; border: 1px solid #B00E37; "
            "border-radius: 0px; padding: 3px 5px; font-size: 10.5px; font-weight: 800;"
        )
        self.lab_pwm_warn_lbl.setVisible(False)
        ls.addWidget(self.lab_pwm_warn_lbl)

        pwm_row = QHBoxLayout()
        pwm_row.setContentsMargins(0, 0, 0, 0)
        pwm_row.addWidget(self._field_lbl("PWM:"))
        self.pwm_slider = QSlider(Qt.Orientation.Horizontal)
        self.pwm_slider.setRange(0, 255)
        self.pwm_slider.setValue(DEFAULT_LASER_PWM)
        self.pwm_val_lbl = QLabel(f"{DEFAULT_LASER_PWM}")
        self.pwm_slider.valueChanged.connect(self._on_pwm_slider_changed)
        self.pwm_slider.sliderReleased.connect(self._on_lab_pwm_released)
        pwm_row.addWidget(self.pwm_slider, stretch=1)
        pwm_row.addWidget(self.pwm_val_lbl)
        self.lab_pwm_container = QWidget()
        self.lab_pwm_container.setLayout(pwm_row)
        ls.addWidget(self.lab_pwm_container)

        self.env_combo = QComboBox()
        for label, key, *_ in ENVIRONMENT_PROFILES:
            self.env_combo.addItem(label, key)
        ls.addWidget(self.env_combo)

        self.chk_dark_diff = QCheckBox("Trừ nền mỗi lượt (chậm)")
        self.chk_dark_diff.setToolTip(
            "Tắt để tạo khóa mạch thật nhanh (~2 phút). Bật nếu đèn phòng nhấp nháy đổi sáng liên tục."
        )
        self.chk_dark_diff.setChecked(True)
        self.chk_dark_diff.toggled.connect(lambda on: setattr(self.ctrl, "per_round_dark_diff", bool(on)))
        ls.addWidget(self.chk_dark_diff)

        self.lab_tabs.addTab(t_sig, "Tia && Lỗi")

        # Tab 3: Ghi & Ao
        t_rec = QWidget()
        lr = QVBoxLayout(t_rec)
        lr.setContentsMargins(6, 6, 6, 6)
        lr.setSpacing(5)
        self.virtual_amb_combo = QComboBox()
        for key, meta in VIRTUAL_AMBIENT_PRESETS.items():
            self.virtual_amb_combo.addItem(meta["label"], key)
        self.virtual_amb_combo.setCurrentIndex(1)
        lr.addWidget(self.virtual_amb_combo)

        self.case_combo = QComboBox()
        for txt, key in CONDITION_PRESETS:
            self.case_combo.addItem(txt, key)
        lr.addWidget(self.case_combo)

        self.btn_save_tn5 = QPushButton("Xuất nhật ký")
        self.btn_save_tn5.setEnabled(False)
        lr.addWidget(self.btn_save_tn5)
        self.lab_tabs.addTab(t_rec, "Ghi && Ảo")

        lp.addWidget(self.lab_tabs)
        self.lab_params_box.setVisible(self._ui_mode == "lab")
        sb.addWidget(self.lab_params_box)

        sb.addStretch(1)

        # KHOI 3: DO SANG & KHOI CHAY (neo co dinh duoi day sidebar)
        sb_outer.addLayout(self._step_header("3", "ĐO SÁNG & CHẠY"))
        self.sensor_quick_card = QFrame()
        self.sensor_quick_card.setObjectName("SoftBox")
        sql = QVBoxLayout(self.sensor_quick_card)
        sql.setContentsMargins(7, 5, 7, 5)
        sql.setSpacing(4)
        self.sensor_summary_lbl = QLabel("Chưa đo phòng")
        self.sensor_summary_lbl.setWordWrap(True)
        self.sensor_summary_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 10.5px; font-weight: 800; color: #B00E37;")
        sens_btns = QHBoxLayout()
        sens_btns.setSpacing(4)
        self.btn_auto_calib = QPushButton("Đo sáng")
        self.btn_auto_calib.setIcon(get_icon("bolt"))
        self.btn_auto_calib.setObjectName("SoftCobaltBtn")
        self.btn_auto_calib.clicked.connect(self._run_quick_env_calib)
        self.btn_auto_calib.setToolTip("Đo ánh sáng phòng để máy biết mức sáng tối")
        self.btn_sensor_tune = QPushButton("Chỉnh")
        self.btn_sensor_tune.setIcon(get_icon("gear"))
        self.btn_sensor_tune.setToolTip("Mở mục chỉnh cảm biến và góc xoay chi tiết")
        self.btn_sensor_tune.clicked.connect(self._open_calibration_wizard)
        sens_btns.addWidget(self.btn_auto_calib, stretch=1)
        sens_btns.addWidget(self.btn_sensor_tune)
        sql.addWidget(self.sensor_summary_lbl)
        sql.addLayout(sens_btns)
        sb_outer.addWidget(self.sensor_quick_card)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.btn_start_bb84 = QPushButton("Tạo khóa →")
        self.btn_start_bb84.setIcon(get_icon("key"))
        self.btn_start_bb84.setObjectName("PrimaryBtn")
        self.btn_start_bb84.clicked.connect(self._start_bb84_clicked)
        self.btn_start_bb84.setToolTip("Chạy BB84 để tạo khóa chung bằng tia sáng")
        self.btn_stop = QPushButton("Dừng")
        self.btn_stop.setObjectName("DangerBtn")
        self.btn_stop.setEnabled(False)
        self.btn_stop.setToolTip("Dừng phiên đang chạy")
        act_row.addWidget(self.btn_start_bb84, stretch=1)
        act_row.addWidget(self.btn_stop)
        sb_outer.addLayout(act_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("LaserProgress")
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Sẵn sàng")
        sb_outer.addWidget(self.progress_bar)

        for cb in (self.virtual_amb_combo, self.com_combo, self.peer_combo, self.env_combo, self.case_combo):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
            cb.setMinimumWidth(0)

        # --- SAN KHAU CHINH: 3 TAB TEN NGAN GON + ICON PIXEL ---
        self.tabs = QTabWidget()
        self.tabs.setObjectName("WorkspaceTabs")
        self.tabs.addTab(self._build_tab_bench(), get_icon("key"), "Tạo khóa")
        self.pixel_game = PixelGameWidget(self.ctrl, self)
        self.pixel_game.open_minilab_requested.connect(self._open_minilab_dialog)
        self.pixel_game.help_requested.connect(lambda: self.start_tour(1))
        self.pixel_game.request_real_esp_round.connect(self._start_game_real_round)
        self.pixel_game.coach_bar.dismissed.connect(self._dismiss_all_coaches)
        self.pixel_game.high_score_recorded.connect(self._record_game_high_score)
        self.tabs.addTab(self.pixel_game, get_icon("shield"), "Chơi game")
        self.chat_panel = ChatPanelWidget(self.ctrl)
        self.chat_panel.coach_bar.dismissed.connect(self._dismiss_all_coaches)
        self.chat_panel.request_goto_keygen.connect(lambda: self.tabs.setCurrentIndex(0))
        self.chat_panel.request_auto_solo_chat.connect(self._on_auto_solo_chat)
        self.chat_panel.request_quick_key_and_send.connect(self._on_quick_key_and_send)
        self.chat_panel.virtual_scenario_changed.connect(self._select_scenario)
        self.tabs.addTab(self.chat_panel, get_icon("scroll"), "Nhắn tin")
        self._logs_tab_widget = self._build_tab_logs()
        self.tabs.currentChanged.connect(self._on_tab_changed)

        # Dat mac dinh Alice: Sidebar TRAI, San khau PHAI
        self.ws_lay.addWidget(self.sidebar_card)
        self.ws_lay.addWidget(self.tabs, stretch=1)
        outer.addWidget(ws, stretch=1)

        # Wire events
        self.btn_role_alice.clicked.connect(lambda: self._switch_role("Alice"))
        self.btn_role_bob.clicked.connect(lambda: self._switch_role("Bob"))
        self.btn_hw_virtual.clicked.connect(lambda: self._set_hw_mode("virtual"))
        self.btn_hw_real.clicked.connect(lambda: self._set_hw_mode("real"))
        self.virtual_amb_combo.currentIndexChanged.connect(self._on_virtual_changed)
        self.btn_detect_com.clicked.connect(lambda: self._auto_detect_ports(manual=True))
        self.btn_same_pc.clicked.connect(self._fill_same_pc_ip)
        self.btn_connect_lan.clicked.connect(self._toggle_lan_connection)
        self.env_combo.currentIndexChanged.connect(self._on_env_profile_changed)
        self.btn_stop.clicked.connect(self.ctrl.cancel_active_task)
        self.btn_save_tn5.clicked.connect(self.ctrl.export_local_log)
        self._refresh_com_ports()

    def _build_tab_bench(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        self.bench_coach = ContextCoachBar()
        self.bench_coach.dismissed.connect(self._dismiss_all_coaches)
        lay.addWidget(self.bench_coach)

        hero = QFrame()
        hero.setObjectName("HeroChamber")
        add_hard_shadow(hero, dy=4)
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(8, 6, 8, 6)
        hl.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.step_pills: List[QLabel] = []
        for title in ("1 Nối máy", "2 Bắn tia", "3 Kiểm kênh", "4 Mở khóa"):
            lbl = QLabel(title)
            lbl.setObjectName("HeroStep")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setProperty("stepState", "idle")
            top_row.addWidget(lbl, stretch=1)
            self.step_pills.append(lbl)

        self.status_banner = QLabel("SẴN SÀNG")
        self.status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_banner.setMinimumWidth(168)
        self.status_banner.setFixedHeight(28)
        self.status_banner.setStyleSheet(banner_css("#EEF0FA", "#080B33", "#080B33"))
        top_row.addWidget(self.status_banner)
        hl.addLayout(top_row)

        self.bench_2d = OpticalBench2DWidget()
        self.bench_2d.slot_clicked.connect(self._cycle_channel_item)
        hl.addWidget(self.bench_2d, stretch=1)

        # 4 The chon nhanh tinh huong (chi hien trong Mo phong, dung icon pixel)
        self._scenario_bar = QWidget()
        sc_row = QHBoxLayout(self._scenario_bar)
        sc_row.setContentsMargins(0, 0, 0, 0)
        sc_row.setSpacing(6)
        self._current_item = "clean"
        self._scenario_pills: Dict[str, QPushButton] = {}
        for key, text, ico in (
            ("clean", "Kênh sạch", "shield"),
            ("obstacle", "Tay che tia", "brick"),
            ("eve_22.5", "Nghe lén 22,5°", "eve_0"),
            ("eve_45", "Kính lệch 45°", "alarm"),
        ):
            pb = QPushButton(text)
            pb.setIcon(get_icon(ico))
            pb.setObjectName("ScenarioPill")
            pb.setCheckable(True)
            pb.setChecked(key == "clean")
            pb.setCursor(Qt.CursorShape.PointingHandCursor)
            pb.clicked.connect(lambda _=False, k=key: self._select_scenario(k))
            sc_row.addWidget(pb, stretch=1)
            self._scenario_pills[key] = pb
        hl.addWidget(self._scenario_bar)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        q_card, self.kpi_qber_val, self.kpi_qber_sub, self.qber_bar = self._make_kpi_card(
            "TỈ LỆ LỖI", "- %", "Bấm Đo sáng trước", True, "#FFD43B", 1
        )
        l_card, self.kpi_l_val, self.kpi_l_sub, self.l_bar = self._make_kpi_card(
            "ĐỘ SÁNG", "- %", "Bấm Đo sáng trước", True, "#00E5A8", 2
        )
        k_card, self.kpi_key_val, self.kpi_key_sub, _ = self._make_kpi_card(
            "KHÓA TẠO ĐƯỢC", "- bit", "Mở khóa tin nhắn", False, "#8F9BFF", 3
        )
        kpi_row.addWidget(q_card, stretch=1)
        kpi_row.addWidget(l_card, stretch=1)
        kpi_row.addWidget(k_card, stretch=1)
        hl.addLayout(kpi_row)
        lay.addWidget(hero, stretch=1)

        # Dai ket qua 1 dong gon gang o day
        res_strip = QFrame()
        res_strip.setObjectName("LightCard")
        rl = QHBoxLayout(res_strip)
        rl.setContentsMargins(10, 6, 10, 6)
        rl.setSpacing(8)
        self.result_title = QLabel("Chọn tình huống trên sa bàn rồi bấm Tạo khóa.")
        self.result_title.setWordWrap(True)
        self.result_title.setStyleSheet("font-size: 12.5px; font-weight: 800; color: #080B33;")
        self.btn_open_3d = QPushButton("Xem 3D")
        self.btn_open_3d.setIcon(get_icon("gear"))
        self.btn_open_3d.setToolTip("Mô hình 3D chạy theo lúc truyền khóa")
        self.btn_open_3d.clicked.connect(self._open_full_3d_dialog)
        self.btn_resume_bb84 = QPushButton("Tiếp tục")
        self.btn_resume_bb84.setIcon(get_icon("key"))
        self.btn_resume_bb84.setObjectName("PrimaryBtn")
        self.btn_resume_bb84.setVisible(False)
        self.btn_resume_bb84.clicked.connect(self._resume_bb84_clicked)
        self.btn_resume_bb84.setToolTip("Chạy tiếp phiên tạo khóa ngay")
        self.btn_goto_chat = QPushButton("Nhắn tin")
        self.btn_goto_chat.setIcon(get_icon("scroll"))
        self.btn_goto_chat.setObjectName("PrimaryBtn")
        self.btn_goto_chat.setVisible(False)
        self.btn_goto_chat.clicked.connect(lambda: self.tabs.setCurrentIndex(2))
        self.btn_goto_chat.setToolTip("Gửi tin nhắn bằng khóa vừa tạo")
        rl.addWidget(self.result_title, stretch=1)
        rl.addWidget(self.btn_open_3d)
        rl.addWidget(self.btn_resume_bb84)
        rl.addWidget(self.btn_goto_chat)
        lay.addWidget(res_strip)
        return w

    def _build_tab_logs(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        bar = QFrame()
        bar.setObjectName("SoftBox")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(8, 5, 8, 5)
        bl.setSpacing(6)

        self.btn_toggle_log_ui = QPushButton("Hiện log: Bật")
        self.btn_toggle_log_ui.setObjectName("SoftCobaltBtn")
        self.btn_toggle_log_ui.setCheckable(True)
        self.btn_toggle_log_ui.setChecked(True)
        self.btn_toggle_log_ui.setToolTip("Tắt/bật hiển thị log trên màn hình (file .txt vẫn luôn ghi đầy đủ)")
        self.btn_toggle_log_ui.clicked.connect(self._toggle_log_ui_display)

        self.log_cat_combo = QComboBox()
        for label, key in (
            ("Tất cả", "ALL"),
            ("Lỗi (ERR)", "ERR"),
            ("Mạch (HW)", "HW"),
            ("BB84", "BB84"),
            ("Hiệu chuẩn", "CAL"),
            ("Mạng (LAN)", "LAN"),
            ("Cài đặt", "SET"),
            ("Giao diện", "UI"),
            ("Chat", "CHAT"),
            ("Game", "GAME"),
            ("Hệ thống", "SYS"),
        ):
            self.log_cat_combo.addItem(label, key)
        self.log_cat_combo.currentIndexChanged.connect(self._on_log_filter_changed)

        self.chk_log_verbose = QCheckBox("Chi tiết")
        self.chk_log_verbose.setChecked(True)
        self.chk_log_verbose.toggled.connect(self._on_log_filter_changed)

        self.btn_open_log_file = QPushButton("Mở file .txt")
        self.btn_open_log_file.setToolTip("Mở file nhật ký .txt của phiên hiện tại")
        self.btn_open_log_file.clicked.connect(self._open_active_log_file)

        self.btn_open_log_dir = QPushButton("Thư mục log")
        self.btn_open_log_dir.setToolTip("Mở thư mục logs/ chứa toàn bộ file .txt")
        self.btn_open_log_dir.clicked.connect(self._open_logs_folder)

        fname = os.path.basename(self.logger.file_path) if self.logger.file_path else "Tạm tắt ghi file (test)"
        self.log_file_lbl = QLabel(fname)
        self.log_file_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 10.5px; color: #4D5682; font-weight: 700;")

        bl.addWidget(self.btn_toggle_log_ui)
        bl.addWidget(self.log_cat_combo)
        bl.addWidget(self.chk_log_verbose)
        bl.addWidget(self.log_file_lbl, stretch=1)
        bl.addWidget(self.btn_open_log_file)
        bl.addWidget(self.btn_open_log_dir)
        lay.addWidget(bar)

        sp = QSplitter(Qt.Orientation.Horizontal)
        for attr, title in (("log_console", "NHẬT KÝ HỆ THỐNG"), ("packet_console", "GÓI TIN MẠNG")):
            c = QFrame()
            c.setObjectName("DarkSubCard")
            cl = QVBoxLayout(c)
            cl.setContentsMargins(8, 8, 8, 8)
            h = QHBoxLayout()
            t = QLabel(title)
            t.setObjectName("DarkCardEyebrow")
            b = QPushButton("Xóa")
            h.addWidget(t)
            h.addStretch(1)
            h.addWidget(b)
            cl.addLayout(h)
            ed = QPlainTextEdit()
            ed.setObjectName("LogConsole" if attr == "log_console" else "PacketConsole")
            ed.setReadOnly(True)
            ed.setMaximumBlockCount(1500)
            b.clicked.connect(ed.clear)
            setattr(self, attr, ed)
            cl.addWidget(ed, stretch=1)
            sp.addWidget(c)
        lay.addWidget(sp, stretch=1)
        self.logger.add_listener(self._on_logger_line)
        return w

    def _toggle_log_ui_display(self, on: bool):
        self._log_ui_enabled = bool(on)
        self.btn_toggle_log_ui.setText("Hiện log: Bật" if self._log_ui_enabled else "Hiện log: Tắt")
        if self._log_ui_enabled:
            self._rebuild_log_console()

    def _on_log_filter_changed(self):
        self._log_filter_cat = str(self.log_cat_combo.currentData() or "ALL")
        self._log_show_verbose = bool(self.chk_log_verbose.isChecked())
        self._rebuild_log_console()

    def _rebuild_log_console(self):
        if not self._log_ui_enabled:
            return
        lines = self.logger.recent(category=self._log_filter_cat, include_verbose=self._log_show_verbose, limit=1200)
        self.log_console.setPlainText("\n".join(lines))
        sb = self.log_console.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_logger_line(self, line: str, _level: str, cat: str, verbose: bool):
        if not self._log_ui_enabled or cat == "PKT":
            return
        if self._log_filter_cat != "ALL" and cat != self._log_filter_cat:
            return
        if verbose and not self._log_show_verbose:
            return
        if hasattr(self, "log_console"):
            self.log_console.appendPlainText(line)

    def _open_active_log_file(self):
        if self.logger.file_path and os.path.isfile(self.logger.file_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.logger.file_path))
        else:
            QMessageBox.information(self, "Chưa có file log", "Phiên này đang tắt ghi file (ví dụ chạy kiểm thử tự động).")

    def _open_logs_folder(self):
        log_dir = os.path.join(ROOT_DIR, "logs")
        os.makedirs(log_dir, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(log_dir))

    def _make_kpi_card(self, title: str, val: str, sub: str, with_bar: bool, accent: str, minilab_tab: int):
        card = QFrame()
        card.setObjectName("HeroKpiCard")
        card.setStyleSheet(f"QFrame#HeroKpiCard {{ border-left: 4px solid {accent}; }}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(2)
        top = QHBoxLayout()
        t_lbl = QLabel(title)
        t_lbl.setObjectName("HeroKpiTitle")
        top.addWidget(t_lbl, stretch=1)
        tip = (
            "Tỉ lệ bit bị sai giữa Alice và Bob (QBER). Ngưỡng an toàn được tính sau khi hiệu chuẩn theo ánh sáng phòng."
            if "LỖI" in title
            else "Độ sáng tia chuẩn hóa L đo ở Bob. Góc điểm mù Eve 22,5° làm sáng rớt xuống ~73% nên sẽ bị phát hiện."
        )
        top.addWidget(ConceptHelpButton(title, tip, with_minilab=True, on_minilab=lambda: self._open_minilab_dialog(minilab_tab)))
        lay.addLayout(top)
        v_lbl = QLabel(val)
        v_lbl.setObjectName("HeroKpiValue")
        lay.addWidget(v_lbl)
        bar = ThresholdBar() if with_bar else None
        if bar is not None:
            lay.addWidget(bar)
        s_lbl = QLabel(sub)
        s_lbl.setObjectName("HeroKpiSub")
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
    # DAO GUONG BO CUC ALICE (TRAI) <-> BOB (PHAI)
    # ------------------------------------------------------------------
    def _apply_mirrored_layout(self, role: str):
        """Alice: Cot bam ben TRAI -> San khau PHAI. Bob: Dao nguoc guong San khau TRAI <- Cot bam PHAI."""
        self.ws_lay.removeWidget(self.sidebar_card)
        self.ws_lay.removeWidget(self.tabs)
        if role == "Alice":
            self.ws_lay.addWidget(self.sidebar_card)
            self.ws_lay.addWidget(self.tabs, stretch=1)
        else:
            self.ws_lay.addWidget(self.tabs, stretch=1)
            self.ws_lay.addWidget(self.sidebar_card)

        # Dao guong luon thanh TopBar cho 2 may doi dien nhau cuc dep mat
        while self.top_bar_lay.count():
            self.top_bar_lay.takeAt(0)
        while self.status_lay.count():
            self.status_lay.takeAt(0)
        if role == "Alice":
            self.status_lay.addWidget(self.mode_chip)
            self.status_lay.addWidget(self.lan_chip)
            self.top_bar_lay.addWidget(self.brand_box)
            self.top_bar_lay.addWidget(self.role_seg)
            self.top_bar_lay.addStretch(1)
            self.top_bar_lay.addWidget(self.status_box)
            self.top_bar_lay.addWidget(self.util_box)
        else:
            self.status_lay.addWidget(self.lan_chip)
            self.status_lay.addWidget(self.mode_chip)
            self.top_bar_lay.addWidget(self.util_box)
            self.top_bar_lay.addWidget(self.status_box)
            self.top_bar_lay.addStretch(1)
            self.top_bar_lay.addWidget(self.role_seg)
            self.top_bar_lay.addWidget(self.brand_box)

    # ------------------------------------------------------------------
    # HOTSPOT WI-FI 1 CHAM & TU DÒ ESP32 PLUG-AND-PLAY
    # ------------------------------------------------------------------
    def _toggle_windows_hotspot(self):
        action = "stop" if self._hotspot_on else "start"
        self.btn_hotspot.setEnabled(False)
        self.btn_hotspot.setText("Đang bật Wi-Fi..." if action == "start" else "Đang tắt...")
        self._hotspot_worker = HotspotWorker(action, self)
        self._hotspot_worker.finished_info.connect(self._on_hotspot_result)
        self._hotspot_worker.start()

    def _on_hotspot_result(self, info: HotspotInfo):
        self.btn_hotspot.setEnabled(True)
        self._hotspot_on = bool(info.active)
        if info.active:
            self.btn_hotspot.setText("Tắt Wi-Fi")
            self.hotspot_lbl.setText(f"Tên Wi-Fi: {info.ssid}\nMật khẩu: {info.password}")
            self.hotspot_card.setVisible(True)
            # Tu dong mo phong cho Alice luon!
            if self.ctrl.role == "Alice" and self.ctrl.net is None:
                self._toggle_lan_connection()
        else:
            self.btn_hotspot.setText("Phát Wi-Fi")
            if not info.supported:
                self.hotspot_lbl.setText("Cho 2 máy nối chung 1 Wi-Fi hoặc điểm phát điện thoại là tự thấy nhau!")
                self.hotspot_card.setVisible(True)
            else:
                self.hotspot_card.setVisible(False)
        self._append_log(f"[Wi-Fi] {info.message}")

    def _watch_esp32_hotplug(self):
        if self.ctrl.hw_mode != "real" or self.ctrl.is_busy():
            return
        ports = list_available_ports()
        if ports != self._last_ports_snapshot:
            self._last_ports_snapshot = list(ports)
            self._refresh_com_ports()
            if ports and (self._detect_worker is None or not self._detect_worker.isRunning()):
                self._auto_detect_ports()

    def _toggle_sound(self, on: bool):
        SFX.set_enabled(on)
        narrow = self.width() < 1080
        self.btn_sfx.setText("Âm" if on else ("Tắt" if narrow else "Tắt âm"))
        if on:
            SFX.play("click")

    def _toggle_manual_ip(self, on: bool):
        self.manual_ip_box.setVisible(on)
        self.btn_toggle_ip.setText("Ẩn IP ▴" if on else "Nhập IP ▾")

    # ------------------------------------------------------------------
    # KET NOI TIN HIEU & VAI TRO
    # ------------------------------------------------------------------
    def _wire_controller(self):
        self.ctrl.log_emitted.connect(self._append_log)
        self.ctrl.packet_emitted.connect(self._append_packet)
        self.ctrl.lan_state_changed.connect(self._on_lan_state_changed)
        self.ctrl.ping_updated.connect(self._on_ping_updated)
        self.ctrl.link_stats_updated.connect(self._on_link_stats_updated)
        self.ctrl.peer_info_updated.connect(self._on_peer_info)
        self.ctrl.pipeline_step_changed.connect(self._set_pipeline_step)
        self.ctrl.progress_changed.connect(self._on_progress_changed)
        self.ctrl.busy_changed.connect(self._on_busy_changed)
        self.ctrl.angle_updated.connect(self._on_angle_updated)
        self.ctrl.laser_pwm_changed.connect(self._on_laser_pwm_updated)
        self.ctrl.adc_round_sample.connect(self.bench_2d.push_adc_pair)
        self.ctrl.lan_fx_event.connect(self.bench_2d.push_lan_packet)
        self.ctrl.calib_step_detail.connect(self.bench_2d.set_calib_banner)
        self.ctrl.channel_result.connect(self._on_channel_result)
        self.ctrl.key_state_changed.connect(self._on_key_state_changed)
        self.ctrl.key_pool_changed.connect(self._on_key_pool_changed)
        self.ctrl.timing_changed.connect(self._on_timing_changed)
        self.ctrl.env_calibration_state_changed.connect(self._on_env_calibration_changed)
        self.ctrl.challenge_event.connect(lambda key: self._on_challenge_event(key))
        self.ctrl.error_emitted.connect(self._on_ctrl_error)

    def _restore_initial_state(self):
        QTimer.singleShot(0, lambda: self.ctrl.timing["source"] != "default" and self._on_timing_changed(self.ctrl.timing))
        saved = load_settings(self.settings_path)
        self._story_seen = bool(saved.get("_story_seen", False))
        self._tour_seen = bool(saved.get("_tour_seen", False))
        self._game_tour_seen = bool(saved.get("_game_tour_seen", False))
        self._coach_dismissed = bool(saved.get("_coach_dismissed", False))
        saved_scores = saved.get("_game_high_scores", [])
        if isinstance(saved_scores, list):
            self._game_high_scores = [s for s in saved_scores if isinstance(s, dict)][:3]
            self.pixel_game.set_high_scores(self._game_high_scores)
        saved_font = str(saved.get("_font_scale", "medium"))
        self._set_font_scale(saved_font if saved_font in ("small", "medium", "large") else "medium", save=False)
        self._toggle_low_power_fps(bool(saved.get("_low_power_fps", False)), save=False)
        if self._coach_dismissed:
            self.bench_coach.hide()
            self.pixel_game.coach_bar.hide()
            self.chat_panel.coach_bar.hide()
        done = saved.get("_challenges_done", [])
        if isinstance(done, list):
            for key in done:
                self._on_challenge_event(str(key), save=False)
        role = self._initial_role or str(saved.get("last_role", "Alice"))
        role = "Bob" if str(role).lower() == "bob" else "Alice"
        self._switch_role(role, save=False)
        self._set_ui_mode(self._ui_mode)
        self._update_next_step_guidance()
        self.logger.log(
            "SET",
            f"startup_snapshot role={role} hw={self.ctrl.hw_mode} link={self._link_mode} ui={self._ui_mode} "
            f"font={self._font_scale} low_power={self._low_power_fps} n_bits={self.nbits_spin.value()} "
            f"key_bits={self.keybits_spin.value()} wait_ms={self.wait_spin.value()} pwm={self.pwm_slider.value()} "
            f"dark_diff={self.chk_dark_diff.isChecked()} timing={self.ctrl.timing} has_calib={self.ctrl.calib_2d is not None}",
        )
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            if not self._story_seen:
                QTimer.singleShot(300, self._maybe_first_story)
            elif not self._tour_seen:
                QTimer.singleShot(350, self._maybe_auto_tour)

    def _clean_pin_input(self, text: str):
        """Dan PIN kieu nao cung duoc ("PIN 123 456", co khoang trang...): chi giu lai 6 chu so."""
        digits = "".join(ch for ch in text if ch in "0123456789")[:6]
        if digits != text:
            self.pin_input.blockSignals(True)
            self.pin_input.setText(digits)
            self.pin_input.blockSignals(False)

    def _read_address(self) -> Optional[tuple]:
        """Doc va lam sach o IP/cong. Sai thi bao ngay, khong am tham doi sang so khac."""
        ip = "".join(self.ip_input.text().split())
        if "://" in ip:
            ip = ip.split("://", 1)[1]
        ip = ip.split("/", 1)[0]
        port_txt = "".join(self.port_input.text().split())
        if ip.count(":") == 1:  # dan ca "192.168.1.5:5050"
            ip, port_txt = ip.split(":", 1)
        try:
            port = int(port_txt) if port_txt.isascii() else -1
        except ValueError:
            port = -1
        if not (1024 <= port <= 65535):
            QMessageBox.information(self, "Sai số cổng", "Cổng phải là số từ 1024 đến 65535. Thường dùng 5050.")
            return None
        if ip:
            try:
                ipaddress.IPv4Address(ip)
            except ValueError:
                if not re.fullmatch(r"(?=.*[A-Za-z])[A-Za-z0-9][A-Za-z0-9.-]{0,62}", ip):
                    QMessageBox.information(self, "Sai địa chỉ IP", "IP phải có dạng 192.168.1.5. Xem IP ở máy Alice rồi nhập lại nhé.")
                    return None
        self.ip_input.setText(ip)
        self.port_input.setText(str(port))
        return ip, port

    def _maybe_first_story(self):
        if self.isVisible() and not self._story_seen:
            picked = self.open_story_intro()
            if picked == 0 and not self._tour_seen:
                QTimer.singleShot(180, self._maybe_auto_tour)

    def open_story_intro(self) -> int:
        SFX.play("click")
        dlg = StoryIntroDialog(self)
        dlg.chk_dont_show.setChecked(self._story_seen)
        fit_to_screen(dlg)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._story_seen = bool(dlg.dont_show_again)
            self._save_current_role_settings()
            tab_idx = int(getattr(dlg, "selected_start_tab", 0))
            if tab_idx in (0, 1, 2):
                self.tabs.setCurrentIndex(tab_idx)
            return tab_idx
        self._story_seen = bool(dlg.dont_show_again)
        self._save_current_role_settings()
        return 0

    def _set_font_scale(self, key: str, save: bool = True):
        key = key if key in ("small", "medium", "large") else "medium"
        self._font_scale = key
        self.logger.log("SET", f"font_scale={key}", verbose=True)
        set_font_scale_key(key)
        self.act_font_small.setChecked(key == "small")
        self.act_font_medium.setChecked(key == "medium")
        self.act_font_large.setChecked(key == "large")
        self.setStyleSheet(build_hermex_qss(key))
        self.fact_card.apply_font_scale()
        self.bench_coach.apply_font_scale()
        self.pixel_game.coach_bar.apply_font_scale()
        self.chat_panel.coach_bar.apply_font_scale()
        rescale_inline_fonts(self)
        if save:
            self._save_current_role_settings()

    def _reset_onboarding_cache(self):
        self._story_seen = False
        self._tour_seen = False
        self._game_tour_seen = False
        self._restore_all_coaches()
        self._save_current_role_settings()
        self.open_story_intro()

    def _record_game_high_score(self, score: int, wave: int, mode: str):
        if score <= 0:
            return
        self._game_high_scores.append({"score": int(score), "wave": int(wave), "mode": str(mode)})
        self._game_high_scores.sort(key=lambda d: int(d.get("score", 0)), reverse=True)
        self._game_high_scores = self._game_high_scores[:3]
        self.pixel_game.set_high_scores(self._game_high_scores)
        self._save_current_role_settings()

    def _maybe_auto_tour(self):
        if self.isVisible() and not self._tour_seen:
            self.start_tour(0)

    def _tour_steps_for_tab(self, tab_idx: int):
        if tab_idx == 1:
            return [
                (
                    lambda: self.pixel_game.btn_m_def,
                    "3 kiểu chơi khác nhau",
                    "Người gác tia để hứng tia và bắt Eve; Làm Eve để tự thử nghe lén; Mạch thật khi đã cắm bo ESP32.",
                ),
                (
                    lambda: self.pixel_game.arena,
                    "Cách hứng tia sáng",
                    "Bấm A (Thẳng +) hoặc D (Chéo ×) để xoay kính khớp hướng tia đang bay tới. Hứng đúng liên tiếp sẽ nạp đầy nút Quay chậm (Space).",
                ),
                (
                    lambda: self.pixel_game.stack,
                    "Đọc kết quả rồi quyết định",
                    "Hứng đủ khóa xong, nhìn Lỗi và Độ sáng rồi chọn Mở khóa, Báo vật cản hay Bắt Eve!",
                ),
                (
                    lambda: self.pixel_game.btn_m_spy,
                    "Thử đóng vai Eve",
                    "Chuyển sang Làm Eve rồi kéo thử góc kính bất kỳ, bạn sẽ tự thấy vì sao không thể rình tia mà không để lại dấu vết.",
                ),
            ]
        if tab_idx == 2:
            return [
                (
                    lambda: self.chat_panel.btn_secure,
                    "Tin thường và tin có khóa",
                    "Chọn Gửi thường để thấy chữ đi trần qua Wi-Fi, hoặc bật Gửi mã hóa sau khi đã tạo xong khóa ánh sáng.",
                ),
                (
                    lambda: self.chat_panel.aes_viz,
                    "Xem tin nhắn biến hình",
                    "Khung này cho bạn thấy 3 bước: tin gốc -> mã nhiễu khi đi trên Wi-Fi (Eve chỉ thấy mã rối) -> mở lại ở máy nhận.",
                ),
                (
                    lambda: self.chat_panel.demo_img_btn,
                    "Thử gửi ảnh mẫu",
                    "Bấm Thử ảnh mẫu để xem một bức ảnh bị trộn thành nhiễu tuyết khi khóa bằng khóa ánh sáng.",
                ),
            ]
        return [
            (
                lambda: self.link_seg,
                "Chọn 1 máy hoặc 2 máy",
                "Đang thử một mình thì giữ nguyên 1 máy (máy tự đóng vai còn lại). Khi có 2 máy tính thật chung Wi-Fi thì chuyển sang 2 máy.",
            ),
            (
                lambda: self.sensor_quick_card,
                "Tại sao cần Đo ánh sáng?",
                "Mỗi phòng sáng tối khác nhau. Đo trước vài giây giúp máy phân biệt chuẩn đâu là tia sạch, tay che hay có kính nghe lén.",
            ),
            (
                lambda: self.bench_2d,
                "Sa bàn ánh sáng",
                "Rê chuột vào từng bộ phận để xem nó làm gì. Bấm thẳng vào khe ở giữa (hoặc 4 nút bên dưới) để thử tay che hay kính Eve.",
            ),
            (
                lambda: self.btn_start_bb84,
                "Tạo khóa rồi khám phá tiếp",
                "Bấm Tạo khóa để hai bên bắn tia tạo mật khẩu chung. Xong thì sang Chơi game hoặc Nhắn tin thử gửi tin mật.",
            ),
        ]

    def _dismiss_all_coaches(self):
        self._coach_dismissed = True
        self.bench_coach.hide()
        self.pixel_game.coach_bar.hide()
        self.chat_panel.coach_bar.hide()
        self._save_current_role_settings()

    def _restore_all_coaches(self):
        self._coach_dismissed = False
        self.bench_coach.show()
        self.pixel_game.coach_bar.show()
        self.chat_panel.coach_bar.show()
        self.pixel_game.refresh_coach_bar()
        self.chat_panel.refresh_coach_bar()
        self._update_next_step_guidance()
        self._save_current_role_settings()

    def start_tour(self, tab_index: Optional[int] = None):
        """Mo huong dan tung buoc theo dung tab dang mo (Tao khoa / Choi game / Nhan tin)."""
        idx = self.tabs.currentIndex() if tab_index is None else int(tab_index)
        if idx not in (0, 1, 2):
            idx = 0
        if self.tabs.currentIndex() != idx:
            self.tabs.setCurrentIndex(idx)
        if self._coach_dismissed:
            self._restore_all_coaches()
        if self._tour is not None:
            self._tour.hide()
            self._tour.deleteLater()
            self._tour = None
        self._tour_tab = idx
        steps = self._tour_steps_for_tab(idx)
        self._tour = SpotlightTourOverlay(self, steps)
        self._tour.tour_finished.connect(self._on_tour_finished)
        self._tour.start()

    def _on_tour_finished(self, _completed: bool):
        if self._tour_tab == 1:
            self._game_tour_seen = True
        else:
            self._tour_seen = True
        self._save_current_role_settings()
        self._update_next_step_guidance()

    def _set_net_mode(self, mode: str):
        self.ctrl.set_net_config(mode=mode)
        self.act_net_auto.setChecked(mode == "auto")
        self.act_net_far.setChecked(mode == "far")
        self.act_net_off.setChecked(mode == "off")
        self.result_title.setText(f"Chế độ mạng: {self.ctrl.get_net_mode_summary()}")
        self._append_log(f"[Mạng] Đã chuyển sang: {self.ctrl.get_net_mode_summary()}")

    def _set_net_batch(self, enabled: bool):
        self.ctrl.set_net_config(virtual_batch_enabled=enabled)
        self.act_net_batch.setChecked(enabled)
        txt = "Đã bật gộp lô khi Mô phỏng (nhanh qua Wi-Fi xa; mạch ESP32 thật vẫn chạy từng lượt)." if enabled else "Đã tắt gộp lô Mô phỏng (chạy từng lượt)."
        self._append_log(f"[Mạng] {txt}")

    def _set_hint_target(self, btn: Optional[QPushButton]):
        if self._hint_target is not None and self._hint_target is not btn:
            clear_inline_style(self._hint_target)
        self._hint_target = btn
        if btn is not None and self.isVisible():
            if not self._hint_pulse_timer.isActive():
                self._hint_pulse_timer.start()
        else:
            self._hint_pulse_timer.stop()

    def _tick_hint_pulse(self):
        btn = self._hint_target
        if btn is None or not btn.isVisible() or not btn.isEnabled():
            return
        self._hint_on = not self._hint_on
        if self._hint_on:
            btn.setStyleSheet("border: 2.5px solid #FFD43B;")
        else:
            clear_inline_style(btn)

    _SCENARIO_ORDER = ("clean", "obstacle", "eve_22.5", "eve_45")

    def _next_untried_scenario(self) -> Optional[str]:
        for key in self._SCENARIO_ORDER:
            if key not in self._tried_scenarios:
                return key
        return None

    def _tried_hint(self) -> str:
        """Dong goi y ngan: da thu may tinh huong va nen thu gi tiep (giu hoc sinh kham pha het 4 tinh huong)."""
        total = len(self._SCENARIO_ORDER)
        done = len([k for k in self._SCENARIO_ORDER if k in self._tried_scenarios])
        nxt = self._next_untried_scenario()
        if nxt is None:
            return f"Bạn đã thử hết {total} tình huống rồi!"
        pill = self._scenario_pills.get(nxt)
        name = pill.text().strip() if pill is not None else nxt
        return f"Đã thử {done}/{total} tình huống, bạn thử tiếp: {name}."

    def _update_next_step_guidance(self, keep_title: bool = False):
        """keep_title: chi doi thanh meo, giu nguyen dong ket qua (vd dang hien thong bao loi)."""
        if keep_title:
            shown = self.result_title.text()
            self._update_next_step_guidance()
            self.result_title.setText(shown)
            return
        if self.ctrl.is_busy():
            self._set_hint_target(None)
            self.bench_coach.set_tip(
                "Đang truyền tia sáng và đối chiếu cơ sở (+/×) giữa 2 bên. Bạn chờ vài giây là xong!",
                badge="ĐANG CHẠY",
            )
            return
        virtual = self.ctrl.hw_mode == "virtual"
        if self._link_mode == "lan" and not self.ctrl.is_connected():
            # Dang chon 2 may ma chua noi: viec can lam la noi may, khong phai bam Tao khoa
            waiting = self.ctrl.net is not None
            who = "Bob" if self.ctrl.role == "Alice" else "Alice"
            self._set_hint_target(None if waiting else self.btn_connect_lan)
            tip = (
                f"Đang chờ máy {who} nối vào. Hai máy cần chung Wi-Fi và cùng mã PIN 6 số."
                if waiting
                else f"Chưa nối 2 máy: bấm '{self.btn_connect_lan.text()}' ở Bước 2, hoặc chọn '1 máy' để thử một mình."
            )
            short_res = (
                f"Đang chờ máy {who} nối vào..."
                if waiting
                else f"Chưa nối 2 máy - bấm '{self.btn_connect_lan.text()}' ở Bước 2."
            )
            self.result_title.setText(short_res)
            self.bench_coach.set_tip(tip, badge="NỐI 2 MÁY")
        elif not self.ctrl.env_calibrated and virtual and self.ctrl.last_channel_status == "IDLE":
            # Mo phong tu do anh sang va tu noi may thu, nguoi moi chi can bam 1 nut
            self._set_hint_target(self.btn_start_bb84)
            self.result_title.setText("Sẵn sàng - bấm 'Tạo khóa' để máy tự đo sáng và chạy thử.")
            self.bench_coach.set_tip(
                "Mẹo nhanh: Chế độ Mô phỏng đang sẵn sàng. Bấm 'Tạo khóa' là máy tự đo sáng và tự nối thử 1 máy!",
                "Tạo khóa",
                self._start_bb84_clicked,
                badge="BẮT ĐẦU",
            )
        elif not self.ctrl.env_calibrated:
            self._set_hint_target(self.btn_auto_calib)
            self.result_title.setText("Bước 1/3: Bấm 'Đo sáng' để máy đo sáng tối phòng.")
            self.bench_coach.set_tip(
                "Bước 1/3: Bấm 'Đo sáng' để máy biết độ sáng phòng hiện tại trước khi bắn tia.",
                "Đo ngay",
                self._run_quick_env_calib,
                badge="BƯỚC 1/3",
            )
        elif self.ctrl.last_channel_status == "IDLE":
            self._set_hint_target(self.btn_start_bb84)
            if virtual:
                self.result_title.setText("Bước 2/3: Chọn tình huống (hoặc giữ Kênh sạch) rồi bấm 'Tạo khóa'.")
                self.bench_coach.set_tip(
                    "Bước 2/3: Chọn thử Kênh sạch / Tay che tia / Nghe lén 22,5° ở dưới sa bàn rồi bấm 'Tạo khóa'.",
                    "Tạo khóa",
                    self._start_bb84_clicked,
                    badge="BƯỚC 2/3",
                )
            else:
                self.result_title.setText("Sẵn sàng: giữ khe sạch (hoặc thử che tay / kẹp kính) rồi bấm 'Tạo khóa'.")
                self.bench_coach.set_tip(
                    "Bước 2/3: Mạch thật đã đo sáng xong! Bấm 'Tạo khóa' (hoặc đưa tay che khe giữa để thử Đèn Vàng).",
                    "Tạo khóa",
                    self._start_bb84_clicked,
                    badge="BƯỚC 2/3",
                )
        elif self.ctrl.last_channel_status == "GREEN" and self.ctrl.session_key_bits:
            self._set_hint_target(self.btn_goto_chat)
            self.bench_coach.set_tip(
                "Bước 3/3: Đã mở khóa an toàn! Sang 'Nhắn tin' để gửi tin mật, hoặc sang 'Chơi game' tự tay hứng tia.",
                "Nhắn tin",
                lambda: self.tabs.setCurrentIndex(2),
                badge="XONG!",
            )
        elif not virtual:
            self._set_hint_target(self.btn_start_bb84)
            self.bench_coach.set_tip(
                "Bỏ vật cản hoặc kính nghe lén ra khỏi khe giữa 2 hộp ESP32 rồi bấm 'Tạo khóa' để kiểm tra lại!",
                "Tạo khóa",
                self._start_bb84_clicked,
                badge="THỬ LẠI",
            )
        else:
            nxt = self._next_untried_scenario()
            self._set_hint_target(self._scenario_pills.get(nxt) if nxt else None)
            if nxt:
                pill = self._scenario_pills.get(nxt)
                name = pill.text().strip() if pill is not None else nxt
                self.bench_coach.set_tip(
                    f"Gợi ý tiếp theo: Thử '{name}' để xem QBER và Độ sáng thay đổi ra sao!",
                    "Thử ngay",
                    lambda k=nxt: self._select_scenario(k),
                    badge="THỬ TIẾP",
                )
            else:
                self.bench_coach.set_tip(
                    "Bạn đã thử đủ 4 tình huống! Sang tab 'Chơi game' để tự tay đóng vai người gác tia hoặc Eve nhé.",
                    "Chơi game",
                    lambda: self.tabs.setCurrentIndex(1),
                    badge="TUYỆT VỜI",
                )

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
        # Luu them co tour_seen o muc goc (tranh hien lai tour cho nguoi da xem)
        try:
            cur = load_settings(self.settings_path)
            cur["_story_seen"] = bool(self._story_seen)
            cur["_tour_seen"] = bool(self._tour_seen)
            cur["_game_tour_seen"] = bool(self._game_tour_seen)
            cur["_coach_dismissed"] = bool(self._coach_dismissed)
            cur["_font_scale"] = str(self._font_scale)
            cur["_low_power_fps"] = bool(getattr(self, "_low_power_fps", False))
            cur["_game_high_scores"] = list(self._game_high_scores[:3])
            cur["_challenges_done"] = [k for k, v in self._completed_challenges.items() if v]
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(cur, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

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
        # Luon dua Laser PWM ve muc an toan mac dinh (1/255) moi khi mo app / doi vai
        self.ctrl.laser_pwm = DEFAULT_LASER_PWM
        self.pwm_slider.setValue(DEFAULT_LASER_PWM)
        self.lab_pwm_warn_lbl.setVisible(False)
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
            sp.blockSignals(True)
            dlg3d = getattr(self, "_dlg_3d", None)
            if dlg3d is not None:
                dlg3d.detach_peer()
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
        self.logger.log("UI", f"switch_role={role} save={save}")
        self._stop_solo_peer()
        self.ctrl.set_role(role)
        is_alice = (role == "Alice")

        self.btn_role_alice.blockSignals(True)
        self.btn_role_bob.blockSignals(True)
        self.btn_role_alice.setChecked(is_alice)
        self.btn_role_bob.setChecked(not is_alice)
        self.btn_role_alice.blockSignals(False)
        self.btn_role_bob.blockSignals(False)

        self.backdrop.set_role_color(role)
        self._select_scenario_silent_sync = False
        self.bench_2d.set_active_role(role)
        self._apply_mirrored_layout(role)
        if save:
            SFX.play("click")

        self.btn_hotspot.setVisible(is_alice)
        if not is_alice:
            self.hotspot_card.setVisible(False)
        self.discovery_box.setVisible(not is_alice)
        self.pin_input.setVisible(not is_alice)
        self.pin_show.setVisible(False)

        ips = get_local_lan_ips()
        if is_alice:
            ip_str = ", ".join(ips[:2]) if ips else "chưa có Wi-Fi"
            self.ip_hint_lbl.setText(f"IP máy này: {ip_str}")
            self.btn_connect_lan.setText("Chờ Bob")
            self.btn_start_bb84.setText("Tạo khóa →")
            self.lan_guide_lbl.setText("Chung Wi-Fi -> Chờ Bob -> đọc 6 số PIN")
        else:
            self.ip_hint_lbl.setText("Nối chung Wi-Fi với Alice sẽ tự thấy ở trên.")
            self.btn_connect_lan.setText("Tìm Alice")
            self.btn_start_bb84.setText("← Tạo khóa")
            self.lan_guide_lbl.setText("Chung Wi-Fi -> chọn Alice -> nhập 6 số PIN")

        self._apply_role_settings(role)
        self.lab_pwm_container.setVisible(is_alice)
        self.chk_dark_diff.setVisible(is_alice)
        if not is_alice:
            self.lab_pwm_warn_lbl.setVisible(False)
        else:
            self.lab_pwm_warn_lbl.setVisible(self.pwm_slider.value() > LASER_PWM_WARN_THRESHOLD)
        self._update_role_badges(role)
        self._refresh_link_mode_indicators()
        self.role_suggest_bar.setVisible(False)
        self._suggested_role_info = None
        self._start_discovery_for_role(role)
        self._reset_result_view()
        self._show_uncalibrated_hint()
        self._update_next_step_guidance()

    def _update_role_badges(self, role: str):
        is_alice = (role == "Alice")
        txt = f"Đang ở trạm: {'ALICE' if is_alice else 'BOB'}"
        fg = "#B00E37" if is_alice else "#1F2FBF"
        bg = "#FFF1F2" if is_alice else "#EEF1FC"
        css = (
            f"background: {bg}; color: {fg}; border: 1.5px solid {fg}; "
            "border-radius: 0px; padding: 3px 8px; font-size: 11px; font-weight: 800;"
        )
        self.menu_role_lbl.setText(txt)
        self.menu_role_lbl.setStyleSheet(css)
        self.lab_role_badge.setText("ALICE" if is_alice else "BOB")
        self.lab_role_badge.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1.5px solid {fg}; "
            "border-radius: 0px; padding: 2px 7px; font-size: 10px; font-weight: 800;"
        )

    def _stop_broadcaster(self):
        if self._broadcaster is not None:
            b = self._broadcaster
            self._broadcaster = None
            b.stop()

    def _reset_result_view(self):
        """Dua dai ket qua ve trang thai chua do (sau khi doi vai, mat ket noi, mat khoa)."""
        self.status_banner.setStyleSheet(banner_css("#EEF0FA", "#080B33", "#080B33"))
        self.status_banner.setText("SẴN SÀNG")
        self.kpi_qber_val.setText("- %")
        self.kpi_l_val.setText("- %")
        self.kpi_key_val.setText("- bit")
        self.kpi_key_sub.setText("Chưa có khóa")
        self.kpi_key_sub.setToolTip("")
        self.btn_resume_bb84.setVisible(False)
        self.btn_goto_chat.setVisible(False)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Sẵn sàng")
        self.bench_2d.set_channel_state("IDLE", None)

    def _warn_need_peer(self):
        """Dang chon 2 may ma chua noi: bao ro thay vi am tham chuyen sang 1 may."""
        if self.ctrl.net is not None:
            who = "Bob" if self.ctrl.role == "Alice" else "Alice"
            msg = f"Đang chờ máy {who} nối vào. Nối xong mới chạy được, hoặc chọn '1 máy' để thử một mình."
        else:
            btn = "Chờ Bob" if self.ctrl.role == "Alice" else "Tìm Alice"
            msg = f"Chưa nối 2 máy. Bấm '{btn}' trước, hoặc chọn '1 máy' để thử một mình."
        self._on_ctrl_error(msg)
        self.bench_coach.set_tip(msg, "Dùng 1 máy", self._switch_to_solo, badge="CHƯA NỐI")

    def _pick_link_mode(self, mode: str):
        self._set_link_mode(mode)
        self._update_next_step_guidance()

    def _switch_to_solo(self):
        if self.btn_link_solo.isEnabled():
            self._set_link_mode("solo")
            self._update_next_step_guidance()

    def _has_dual_real_boards(self) -> bool:
        return bool(
            self._detected_alice_port
            and self._detected_bob_port
            and self._detected_alice_port != self._detected_bob_port
        )

    def _refresh_link_mode_indicators(self):
        dual_real = self.ctrl.hw_mode == "real" and self._has_dual_real_boards()
        if self._solo_peer is not None and self.ctrl.hw_mode == "real":
            chip_txt, chip_obj = "1 MÁY · 2 MẠCH", "ModeChipSolo"
            badge_txt = "ĐANG CHẠY: 1 MÁY (2 mạch thật)"
            badge_bg, badge_fg = "#FFF9DB", "#080B33"
        elif self._link_mode == "solo":
            if dual_real:
                chip_txt, chip_obj = "1 MÁY · 2 MẠCH", "ModeChipSolo"
                badge_txt = "ĐANG CHỌN: 1 MÁY (2 mạch thật)"
            else:
                chip_txt, chip_obj = "1 MÁY · TỰ THỬ", "ModeChipSolo"
                badge_txt = "ĐANG CHỌN: 1 MÁY (mô phỏng)"
            badge_bg, badge_fg = "#FFF9DB", "#080B33"
        else:
            is_localhost = (
                self.ctrl.is_connected()
                and self._solo_peer is None
                and (self.ip_input.text().strip() == "127.0.0.1" or "127.0.0.1" in self.lan_chip.text())
            )
            if is_localhost:
                chip_txt, chip_obj = "2 CỬA SỔ · 1 MÁY", "ModeChipSolo"
                badge_txt = "ĐANG NỐI: 2 CỬA SỔ (cùng 1 máy)"
                badge_bg, badge_fg = "#FFF9DB", "#080B33"
            else:
                chip_txt, chip_obj = "2 MÁY · LAN", "ModeChipLan"
                badge_txt = "ĐANG CHỌN: 2 MÁY (qua Wi-Fi/LAN)"
                badge_bg, badge_fg = "#EEF1FC", "#1F2FBF"
        self.mode_chip.setText(chip_txt)
        if self.mode_chip.objectName() != chip_obj:
            self.mode_chip.setObjectName(chip_obj)
            self.mode_chip.style().unpolish(self.mode_chip)
            self.mode_chip.style().polish(self.mode_chip)
        self.link_mode_badge.setText(badge_txt)
        self.link_mode_badge.setStyleSheet(
            f"background: {badge_bg}; color: {badge_fg}; border: 1.5px solid {badge_fg}; "
            "border-radius: 0px; padding: 2px 6px; font-size: 10px; font-weight: 800;"
        )

    def _sync_sidebar_density(self):
        hide_fact = (self._ui_mode == "lab") or (self.ctrl.hw_mode == "real")
        self.fact_card.setVisible(not hide_fact)
        self.lan_guide_lbl.setVisible(not self.ctrl.is_connected())

    def _set_link_mode(self, mode: str):
        if self.ctrl.hw_mode == "real" and not self._has_dual_real_boards():
            mode = "lan"
        self._link_mode = "lan" if mode == "lan" else "solo"
        self.logger.log("SET", f"link_mode={self._link_mode} hw={self.ctrl.hw_mode}")
        is_lan = (self._link_mode == "lan")
        self.btn_link_solo.blockSignals(True)
        self.btn_link_lan.blockSignals(True)
        self.btn_link_solo.setChecked(not is_lan)
        self.btn_link_lan.setChecked(is_lan)
        self.btn_link_solo.blockSignals(False)
        self.btn_link_lan.blockSignals(False)
        if self.ctrl.hw_mode == "real" and self._has_dual_real_boards():
            self.solo_info_lbl.setText("2 mạch cắm chung máy.")
        else:
            self.solo_info_lbl.setText("Tự đóng vai máy kia.")
        self.solo_info_box.setVisible(not is_lan)
        self.lan_connect_box.setVisible(is_lan)
        self.chat_panel.allow_auto_solo = not is_lan
        self.chat_panel.refresh_coach_bar()
        if not is_lan:
            self.hotspot_card.setVisible(False)
            self.pin_show.setVisible(False)
            if self._solo_peer is None and self.ctrl.net is not None:
                self._stop_broadcaster()
                self.ctrl.disconnect_lan()
        self._refresh_link_mode_indicators()
        self._sync_sidebar_density()

    def _set_ui_mode(self, mode: str):
        self._ui_mode = "lab" if mode == "lab" else "learn"
        self.logger.log("SET", f"ui_mode={self._ui_mode}")
        is_lab = (self._ui_mode == "lab")
        self.act_lab_mode.setChecked(is_lab)
        self.lab_params_box.setVisible(is_lab)
        self.com_combo.setVisible(is_lab)
        self._sync_sidebar_density()

    def _toggle_logs_tab(self, show: bool):
        idx = self.tabs.indexOf(self._logs_tab_widget)
        if show and idx < 0:
            self.tabs.addTab(self._logs_tab_widget, get_icon("gear"), "Nhật ký")
            self.tabs.setCurrentWidget(self._logs_tab_widget)
        elif not show and idx >= 0:
            self.tabs.removeTab(idx)

    def _set_hw_mode(self, mode: str):
        is_real = (mode == "real")
        was_real = self.ctrl.hw_mode == "real"
        self.logger.log("SET", f"hw_mode={mode} (was_real={was_real})")
        if is_real and not was_real:
            self._link_before_real = self._link_mode
        self.btn_hw_virtual.blockSignals(True)
        self.btn_hw_real.blockSignals(True)
        self.btn_hw_virtual.setChecked(not is_real)
        self.btn_hw_real.setChecked(is_real)
        self.btn_hw_virtual.blockSignals(False)
        self.btn_hw_real.blockSignals(False)

        self.real_box.setVisible(is_real)
        self._scenario_bar.setVisible(not is_real)
        self.ctrl.set_hw_mode("real" if is_real else "virtual", self.com_combo.currentText())

        if is_real:
            self._esp_watch_timer.start()
            can_dual = self._has_dual_real_boards()
            self.btn_link_solo.setEnabled(can_dual)
            if not can_dual:
                self._set_link_mode("lan")
            else:
                self._refresh_link_mode_indicators()
            self._refresh_com_ports()
            if list_available_ports():
                self._auto_detect_ports()
        else:
            self._esp_watch_timer.stop()
            if self._detect_worker is not None and self._detect_worker.isRunning():
                self._detect_worker.request_stop()
            self.btn_link_solo.setEnabled(True)
            # Mach that ep sang 2 may; quay ve Mo phong thi tra lai lua chon cu cua nguoi dung
            self._set_link_mode(self._link_before_real if (was_real and not self.ctrl.is_connected()) else self._link_mode)

        if self._broadcaster is not None:
            try:
                p = int(self.port_input.text().strip())
            except ValueError:
                p = 5050
            self._broadcaster.update_meta(p, self.ctrl.hw_mode)
        if is_real:
            if self.nbits_spin.value() < 64 or self.nbits_spin.value() in (80, 128, 240):
                self.nbits_spin.setValue(64)
            if self.keybits_spin.value() in (24, 32, 128):
                self.keybits_spin.setValue(16)
            self.chk_dark_diff.setChecked(False)
        else:
            if self.nbits_spin.value() in (64, 80, 128):
                self.nbits_spin.setValue(240)
            if self.keybits_spin.value() in (16, 24, 32):
                self.keybits_spin.setValue(128)
            self.chk_dark_diff.setChecked(True)
        self._sync_sidebar_density()
        self.chat_panel.set_hw_and_scenario(self.ctrl.hw_mode, self._current_item)
        self._on_virtual_changed()
        if is_real != was_real:
            self._reset_result_view()
            self._show_uncalibrated_hint()
            self._update_next_step_guidance()

    def _show_uncalibrated_hint(self):
        if not self.ctrl.env_calibrated:
            txt = "Máy tự đo khi tạo khóa" if self.ctrl.hw_mode == "virtual" else "Bấm Đo sáng trước"
            self.kpi_qber_sub.setText(txt)
            self.kpi_l_sub.setText(txt)

    def _select_scenario(self, key: str):
        self._current_item = key
        SFX.play("click")
        if self.ctrl.hw_mode != "virtual":
            self._set_hw_mode("virtual")
        for k, pb in self._scenario_pills.items():
            pb.blockSignals(True)
            pb.setChecked(k == key)
            pb.blockSignals(False)
        self.chat_panel.set_hw_and_scenario(self.ctrl.hw_mode, key)
        self._on_virtual_changed()

    def _cycle_channel_item(self, _cur: str):
        if self.ctrl.hw_mode == "real":
            # Mach that: bam vao sa ban khong duoc tu nhay sang mo phong
            self.result_title.setText("Mạch thật: hãy đặt kính hoặc vật cản thật vào khe giữa.")
            return
        order = ["clean", "obstacle", "eve_22.5", "eve_45"]
        nxt = order[(order.index(self._current_item) + 1) % len(order)] if self._current_item in order else "clean"
        self._select_scenario(nxt)

    def _on_virtual_changed(self):
        if self.ctrl.hw_mode == "virtual":
            amb = str(self.virtual_amb_combo.currentData() or "classroom")
            self.ctrl.sync_virtual_settings(amb, self._current_item, laser_pwm=self.pwm_slider.value(), broadcast=True)
            if self._solo_peer is not None:
                self._solo_peer.sync_virtual_settings(amb, self._current_item, laser_pwm=self.pwm_slider.value(), broadcast=False)
            self.bench_2d.set_channel_item(self._current_item)
            scene_item = self._current_item
        else:
            self.bench_2d.set_channel_item("clean")
            scene_item = "clean"
        dlg3d = getattr(self, "_dlg_3d", None)
        if dlg3d is not None:
            dlg3d.set_scene(scene_item)

    def _on_pwm_slider_changed(self, val: int):
        self.pwm_val_lbl.setText(str(val))
        self.lab_pwm_warn_lbl.setVisible(val > LASER_PWM_WARN_THRESHOLD)
        self.ctrl.sync_virtual_settings(
            self.ctrl.virtual_cfg.ambient_mode,
            self.ctrl.virtual_cfg.channel_item,
            laser_pwm=val,
            broadcast=True,
        )

    def _on_lab_pwm_released(self):
        if (
            self.ctrl.hw_mode == "real"
            and self.ctrl.role == "Alice"
            and self.ctrl.com_port
            and not self.ctrl.com_port.startswith("(")
            and not self.ctrl.is_busy()
        ):
            trim = get_servo_trim(self.ctrl.calib_2d, "Alice")
            w = QuickHwTestWorker(
                self.ctrl.com_port,
                "Alice",
                angle=None,
                laser_pwm=self.pwm_slider.value(),
                servo_trim=trim,
                parent=self,
            )
            self._lab_pwm_worker = w
            w.finished.connect(w.deleteLater)
            self.ctrl.manual_laser_on = self.pwm_slider.value() > 0
            w.start()

    def _refresh_com_ports(self):
        cur = self.com_combo.currentText()
        ports = list_available_ports()
        self.com_combo.clear()
        if ports:
            self.com_combo.addItems(ports)
            if cur in ports:
                self.com_combo.setCurrentText(cur)
        else:
            self.com_combo.addItem("(Chưa cắm)")
            self.esp_status_lbl.setText("Cắm cáp USB-C để tự nhận mạch...")
        if self.ctrl.hw_mode == "real" and not self.ctrl.is_busy():
            self.ctrl.set_hw_mode("real", self.com_combo.currentText())

    def _auto_detect_ports(self, manual: bool = False):
        if manual:
            self._dismissed_role_hint = None
        if self._detect_worker is not None:
            if self._detect_worker.isRunning():
                return
            retire_thread(self._detect_worker)
        self.btn_detect_com.setEnabled(False)
        self.esp_status_lbl.setText("Đang tự nhận mạch ESP32...")
        self._detect_worker = AutoDetectComWorker(self)
        self._detect_worker.finished_detect.connect(self._on_ports_detected)
        self._detect_worker.error_occurred.connect(
            lambda e: (self.btn_detect_com.setEnabled(True), self.esp_status_lbl.setText("Chưa nhận thấy mạch."), self._append_log(f"[COM] {e}"))
        )
        self._detect_worker.start()

    def _accept_role_suggestion(self):
        info = self._suggested_role_info
        self.role_suggest_bar.setVisible(False)
        self._suggested_role_info = None
        self._dismissed_role_hint = None
        if not info:
            return
        target_role, port = info
        if self.ctrl.role != target_role:
            self._switch_role(target_role)
        self.com_combo.setCurrentText(str(port))
        self.ctrl.set_hw_mode("real", str(port))
        self.esp_status_lbl.setText(f"Đã chọn mạch {target_role} · {port}")
        self._update_next_step_guidance()

    def _dismiss_role_suggestion(self):
        if self._suggested_role_info:
            target_role, port = self._suggested_role_info
            self._dismissed_role_hint = (self.ctrl.role, target_role, port)
        self.role_suggest_bar.setVisible(False)
        self._update_next_step_guidance()

    def _on_ports_detected(self, res: dict):
        self.btn_detect_com.setEnabled(not self.ctrl.is_busy())
        alice_port = res.get("alice")
        bob_port = res.get("bob")
        all_ports = [str(p) for p in (res.get("ports") or [])]
        self._detected_alice_port = str(alice_port or "")
        self._detected_bob_port = str(bob_port or "")
        self.logger.log("HW", f"ports_detected alice={self._detected_alice_port or '-'} bob={self._detected_bob_port or '-'} all={all_ports}")

        if self.ctrl.hw_mode != "real":
            return

        self._refresh_com_ports()

        if self.ctrl.is_busy():
            if alice_port and bob_port:
                self.esp_status_lbl.setText(
                    f"Có cả 2 mạch (A:{alice_port} · B:{bob_port}) - đang chạy phiên"
                )
            elif alice_port or bob_port:
                det_role = "Alice" if alice_port else "Bob"
                det_port = alice_port or bob_port
                self.esp_status_lbl.setText(
                    f"Thấy mạch {det_role} ({det_port}) - đang chạy phiên"
                )
            return

        # 1. Ca 2 mach cung cam 1 may: giu nguyen vai tro hien tai de tranh xung dot
        if alice_port and bob_port:
            self.role_suggest_bar.setVisible(False)
            self._suggested_role_info = None
            found = alice_port if self.ctrl.role == "Alice" else bob_port
            self.com_combo.setCurrentText(str(found))
            self.ctrl.set_hw_mode("real", str(found))
            self.btn_link_solo.setEnabled(True)
            self.solo_info_lbl.setText(
                "2 mạch cắm chung máy."
            )
            self._refresh_link_mode_indicators()
            self.esp_status_lbl.setText(
                f"Có cả 2 mạch (A:{alice_port} · B:{bob_port}) - giữ {self.ctrl.role} ({found})"
            )
            if (
                self.ctrl.hw_mode == "real"
                and not self.ctrl.is_connected()
                and self.ctrl.net is None
                and self._link_mode != "solo"
            ):
                self._set_link_mode("solo")
            self._update_next_step_guidance()
            return

        if self.ctrl.hw_mode == "real":
            self.btn_link_solo.setEnabled(False)
            if self._link_mode == "solo":
                self._set_link_mode("lan")
            else:
                self._refresh_link_mode_indicators()

        # 2. Chi co 1 mach: KHONG tu dong nhay tab, chi goi y doi tram (co the Bo qua de nap mach kia)
        detected_role = "Alice" if alice_port else ("Bob" if bob_port else "")
        found = alice_port or bob_port
        if detected_role and found:
            if detected_role == self.ctrl.role:
                self.role_suggest_bar.setVisible(False)
                self._suggested_role_info = None
                self.com_combo.setCurrentText(str(found))
                self.ctrl.set_hw_mode("real", str(found))
                self.esp_status_lbl.setText(f"Tự nhận mạch {detected_role} · {found}")
            else:
                other_ports = [p for p in all_ports if p != str(found)]
                if other_ports:
                    self.com_combo.setCurrentText(other_ports[0])
                    self.ctrl.set_hw_mode("real", other_ports[0])
                self.esp_status_lbl.setText(
                    f"Thấy mạch {detected_role} ({found}) - đang giữ {self.ctrl.role}"
                )
                hint_key = (self.ctrl.role, detected_role, str(found))
                self._suggested_role_info = (detected_role, str(found))
                if self._dismissed_role_hint != hint_key:
                    self.role_suggest_lbl.setText(
                        f"Đang cắm mạch {detected_role} ({found}). Đổi sang trạm {detected_role}?"
                    )
                    self.btn_role_suggest_go.setText(f"Đổi sang {detected_role}")
                    self.role_suggest_bar.setVisible(True)
                    self.bench_coach.set_tip(
                        f"Phát hiện mạch {detected_role} ({found}) đang cắm (bạn đang ở trạm {self.ctrl.role}).",
                        f"Đổi sang {detected_role}",
                        self._accept_role_suggestion,
                        badge="GỢI Ý MẠCH",
                    )
                else:
                    self.role_suggest_bar.setVisible(False)
        else:
            self.role_suggest_bar.setVisible(False)
            self._suggested_role_info = None
            self.esp_status_lbl.setText("Chưa thấy mạch phù hợp - kiểm tra dây USB-C.")

    def _on_peers_discovered(self, peers: List[dict]):
        self.peer_combo.blockSignals(True)
        self.peer_combo.clear()
        if not peers:
            self.peer_combo.addItem("Đang tìm Alice...", None)
        else:
            for p in peers:
                self.peer_combo.addItem(f"{p['name']} · {p['ip']}", p)
        self.peer_combo.blockSignals(False)
        if peers and not self.ctrl.is_connected() and self._solo_peer is None:
            first = peers[0]
            self.ip_input.setText(str(first["ip"]))
            self.port_input.setText(str(first["port"]))
            self.btn_connect_lan.setText(f"Nối với {first['name']}")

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
            self._stop_broadcaster()
            self.ctrl.disconnect_lan()
            self.pin_show.setVisible(False)
            return
        addr = self._read_address()
        if addr is None:
            return
        ip, port = addr
        if self.ctrl.role == "Bob" and ip in ("", "0.0.0.0"):
            QMessageBox.information(self, "Chưa thấy Alice", "Hãy bấm Chờ Bob trên máy Alice trước, hoặc nhập IP tay.")
            return
        if self.ctrl.role == "Bob":
            pin = self.pin_input.text().strip()
            if len(pin) != 6:
                QMessageBox.information(self, "Cần PIN", "Nhập PIN 6 số đang hiện trên máy Alice.")
                return
        else:
            pin = generate_pin()
        self._save_current_role_settings()
        self.ctrl.connect_lan(ip or "0.0.0.0", port, pin)
        # connect_lan() dong ket noi cu nen bao "offline" (an PIN, dung phat song): chi hien PIN sau do
        if self.ctrl.role == "Alice":
            self.pin_show.setText(f"PIN  {pin[:3]} {pin[3:]}")
            self.pin_show.setVisible(True)
            self._stop_broadcaster()
            self._broadcaster = LanDiscoveryBroadcaster(port, hw_mode=self.ctrl.hw_mode, parent=self)
            self._broadcaster.start()

    def _toggle_solo_demo(self):
        if not click_ok("solo_demo", 900):
            return
        if self._solo_peer is not None:
            self._stop_solo_peer()
            self.ctrl.disconnect_lan()
            return
        if self.ctrl.hw_mode == "real" and self._has_dual_real_boards():
            self.start_local_dual_real_sandbox()
            return
        self.start_solo_sandbox()

    def start_solo_sandbox(self):
        if self.ctrl.hw_mode == "real":
            self._set_hw_mode("virtual")
        self._stop_broadcaster()
        self._stop_solo_peer()
        self.ctrl.disconnect_lan()
        self.pin_show.setVisible(False)

        port = _find_free_localhost_port()
        peer = HermexSessionController(self)
        peer.set_role("Bob" if self.ctrl.role == "Alice" else "Alice")
        peer.set_hw_mode("virtual")
        amb = str(self.virtual_amb_combo.currentData() or "classroom")
        peer.sync_virtual_settings(amb, self._current_item, laser_pwm=self.pwm_slider.value(), broadcast=False)
        if self.ctrl.calib_2d:
            peer.calib_2d = dict(self.ctrl.calib_2d)
        # Noi ca goc quay kinh may kia len sa ban 2D de thay du 2 vong cung xoay!
        peer.angle_updated.connect(self._on_angle_updated)
        # Tu dong tra loi tin nhan / file trong che do 1 may de demo 2 chieu that
        peer.chat_message.connect(lambda info, p=peer: self._on_solo_peer_chat(p, info))
        peer.file_event.connect(lambda info, p=peer: self._on_solo_peer_file(p, info))
        self._solo_peer = peer
        dlg3d = getattr(self, "_dlg_3d", None)
        if dlg3d is not None:
            dlg3d.attach_peer(peer)

        if self.ctrl.role == "Alice":
            self.ctrl.connect_lan("127.0.0.1", port)
            QTimer.singleShot(40, lambda: peer.connect_lan("127.0.0.1", port) if self._solo_peer is peer else None)
        else:
            peer.connect_lan("127.0.0.1", port)
            QTimer.singleShot(40, lambda: self.ctrl.connect_lan("127.0.0.1", port) if self._solo_peer is peer else None)

    def _on_auto_solo_chat(self, text: str, secure: bool):
        if self.ctrl.hw_mode != "virtual":
            return
        if self.ctrl.is_connected():
            self.ctrl.send_chat(text, secure=secure)
            return
        if self._link_mode == "lan":
            self._warn_need_peer()
            return
        self._pending_solo_chat = (text, secure)
        self.start_solo_sandbox()

    def _on_quick_key_and_send(self, text: str):
        if self.ctrl.is_busy() or not click_ok("quick_send", 800):
            return
        self.pixel_game.stop_hardware_monitors()
        if not self.ctrl.is_connected():
            if self.ctrl.hw_mode == "real":
                if self._link_mode == "solo" and self._has_dual_real_boards():
                    self._pending_quick_send = text
                    self.start_local_dual_real_sandbox(on_connected_action="quick_send")
                    return
                QMessageBox.information(self, "Chưa nối 2 máy", "Hãy nối 2 máy Alice và Bob trước khi tạo khóa tức thì.")
                return
            if self._link_mode == "lan":
                self._warn_need_peer()
                return
            self._pending_quick_send = text
            self._pending_solo_action = "quick_send"
            self.start_solo_sandbox()
            return
        self._start_quick_keygen_bb84(text)

    def _start_quick_keygen_bb84(self, text: str):
        self._quick_send_calibrating = False
        if not self.ctrl.env_calibrated:
            if self.ctrl.hw_mode == "virtual":
                self._active_quick_send_text = text
                self._quick_send_calibrating = True
                self.chat_panel.begin_quick_keygen(text)
                self.ctrl.run_auto_env_calibration(on_done_cb=lambda t=text: self._start_quick_keygen_bb84(t))
                return
            ans = QMessageBox.question(
                self,
                "Cần hiệu chuẩn môi trường",
                "Chưa đo sáng phòng hiện tại. Chạy tự đo sáng rồi tạo khóa gửi tin ngay nhé?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                self._active_quick_send_text = text
                self._quick_send_calibrating = True
                self.chat_panel.begin_quick_keygen(text)
                self.ctrl.run_auto_env_calibration(on_done_cb=lambda t=text: self._start_quick_keygen_bb84(t))
            return

        if self.ctrl.hw_mode == "real":
            bad_calib = has_bad_calib_contrast(self.ctrl.calib_2d)
            if bad_calib:
                ans = QMessageBox.warning(
                    self,
                    "Hiệu chuẩn chưa đạt",
                    f"{bad_calib}\n\nBạn có muốn chạy 'Đo sáng' lại ngay trước khi tạo khóa gửi tin không?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if ans == QMessageBox.StandardButton.Yes:
                    self._run_quick_env_calib()
                    return

        self._active_quick_send_text = text
        self.chat_panel.begin_quick_keygen(text)
        if self.ctrl.hw_mode == "real" and not self.ctrl.is_busy():
            self.ctrl.set_hw_mode("real", self.com_combo.currentText())
            rounds, target = 72, 6
        else:
            rounds, target = 96, 12
        self.ctrl.laser_pwm = self.pwm_slider.value()
        self.bench_2d.set_calib_banner("", -1.0)
        self.bench_2d.set_channel_state("IDLE", None)
        self.bench_2d.clear_sifting_bits()
        self.bench_2d.clear_adc_samples()
        self.ctrl.start_bb84_session(
            n_rounds=rounds,
            wait_ms=self.wait_spin.value(),
            n_samples=self.samples_spin.value(),
            t_q=float(self.tq_spin.value()),
            t_l=self.tl_spin.value() / 100.0,
            condition_tag=str(self.case_combo.currentData() or "lan_demo"),
            fill=True,
            key_target_override=target,
        )

    def _on_solo_peer_chat(self, peer: HermexSessionController, info: dict):
        if self._solo_peer is not peer or info.get("direction") != "in":
            return
        if info.get("sender") != self.ctrl.role:
            return
        if info.get("mode") == "secure":
            if not info.get("ok"):
                return
            reply = "Đã giải mã chuẩn bằng khóa ánh sáng!"
            use_sec = True
        else:
            reply = "Đã nhận tin thường (nhưng đi trần qua Wi-Fi nhé)."
            use_sec = False
        QTimer.singleShot(
            1700,  # cho hoat canh ma hoa chay xong roi may kia moi tra loi
            lambda p=peer, r=reply, s=use_sec: p.send_chat(r, secure=s) if self._solo_peer is p and p.is_connected() else None,
        )

    def _on_solo_peer_file(self, peer: HermexSessionController, info: dict):
        if self._solo_peer is not peer or info.get("kind") != "received":
            return
        fname = str(info.get("filename", "tệp"))
        QTimer.singleShot(
            1700,
            lambda p=peer, fn=fname: p.send_chat(f"Đã nhận và giải mã tệp '{fn}' an toàn!", secure=bool(p.session_key_bits))
            if self._solo_peer is p and p.is_connected()
            else None,
        )

    def _open_lan_diagnostics(self):
        try:
            port = int(self.port_input.text().strip())
        except ValueError:
            port = 5050
        self._exec_dialog(LanDiagnosticsDialog(self.ctrl.role, self.ip_input.text().strip(), port, self))

    def start_local_dual_real_sandbox(self, on_connected_action: str = "") -> bool:
        """Kich ban 4: 1 may cam CA 2 mach ESP32 that Alice + Bob -> tu ghep doi noi bo de calib/chay."""
        a_port = self._detected_alice_port
        b_port = self._detected_bob_port
        if not a_port or not b_port or a_port == b_port:
            return False
        self._stop_solo_peer()
        self.ctrl.disconnect_lan()
        self.pin_show.setVisible(False)
        self._pending_solo_action = on_connected_action or None

        port = _find_free_localhost_port()
        main_is_alice = (self.ctrl.role == "Alice")
        self.ctrl.set_hw_mode("real", a_port if main_is_alice else b_port)
        peer = HermexSessionController(self)
        peer.set_role("Bob" if main_is_alice else "Alice")
        peer.set_hw_mode("real", b_port if main_is_alice else a_port)
        if self.ctrl.calib_2d:
            peer.calib_2d = dict(self.ctrl.calib_2d)
        peer.angle_updated.connect(self._on_angle_updated)
        peer.log_emitted.connect(lambda t: self.logger.log(_infer_category(t, "SYS"), f"[PEER] {t}", verbose=True))
        peer.error_emitted.connect(lambda e: self.logger.log("ERR", f"[PEER] {e}", level="ERROR"))
        self._solo_peer = peer

        if main_is_alice:
            self.ctrl.connect_lan("127.0.0.1", port)
            QTimer.singleShot(40, lambda: peer.connect_lan("127.0.0.1", port) if self._solo_peer is peer else None)
        else:
            peer.connect_lan("127.0.0.1", port)
            QTimer.singleShot(40, lambda: self.ctrl.connect_lan("127.0.0.1", port) if self._solo_peer is peer else None)
        self._append_log(f"[Mạch thật] Đang ghép đôi 2 mạch cắm cùng máy (Alice:{a_port} <-> Bob:{b_port})...")
        return True

    def _run_quick_env_calib(self):
        if self.ctrl.is_busy() or self.ctrl._calib_pending_ack or not click_ok("auto_calib", 2000):
            return
        self.pixel_game.stop_hardware_monitors()
        SFX.play("click")
        if (
            self.ctrl.hw_mode == "real"
            and not self.ctrl.is_connected()
            and self._detected_alice_port
            and self._detected_bob_port
        ):
            self.start_local_dual_real_sandbox(on_connected_action="smart_calib")
            return
        self.ctrl.start_smart_full_calibration()
        if self.ctrl._calib_pending_ack:
            self.btn_auto_calib.setEnabled(False)

    def _on_env_calibration_changed(self, calibrated: bool, info: dict):
        if calibrated and info:
            tq = int(round(float(info.get("t_q", self.ctrl.t_q))))
            tl = int(round(float(info.get("t_l", self.ctrl.t_l)) * 100))
            w_ms = int(info.get("optimal_wait_ms", self.ctrl.wait_ms))
            self.tq_spin.setValue(tq)
            self.tl_spin.setValue(tl)
            self.wait_spin.setValue(w_ms)
            self.kpi_qber_sub.setText(f"Dưới {tq}% là ổn")
            self.kpi_l_sub.setText(f"Từ {tl}% là sạch")
            self.qber_bar.set_calibrated(True, min(1.0, tq / 50.0))
            self.l_bar.set_calibrated(True, min(1.0, tl / 100.0))
            env_lbl = str(info.get("env_label", "Đã đo"))
            ta = get_servo_trim(self.ctrl.calib_2d, "Alice")
            tb = get_servo_trim(self.ctrl.calib_2d, "Bob")
            trim_txt = f" · Bù {ta:+d}°/{tb:+d}°" if (ta or tb) else ""
            self.sensor_summary_lbl.setText(f"{env_lbl}\nLỗi <= {tq}% · Sáng >= {tl}%{trim_txt}")
            self.sensor_summary_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 10.5px; font-weight: 800; color: #047857;")
            comp = str(info.get("comparison") or "")
            rat = str(info.get("rationale") or "Đã hiệu chuẩn môi trường xong - sẵn sàng tạo khóa!")
            self.sensor_summary_lbl.setToolTip(f"{comp}\n{rat}" if comp else rat)
            self.result_title.setText("Đã đo xong ánh sáng phòng. Bấm 'Tạo khóa' để bắt đầu.")
            self.progress_bar.setValue(self.progress_bar.maximum())
            self.progress_bar.setFormat("Đã đo xong · Sẵn sàng")
            self._update_next_step_guidance()
        else:
            self.sensor_summary_lbl.setText("Chưa đo phòng")
            self.sensor_summary_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 10.5px; font-weight: 800; color: #B00E37;")
            self._show_uncalibrated_hint()
            self.qber_bar.set_calibrated(False)
            self.l_bar.set_calibrated(False)
            self._update_next_step_guidance()

    def _exec_dialog(self, dlg) -> None:
        """Mo hop thoai: giam nhip sa ban phia sau cho do giat, dong xong thi huy han."""
        timer = self.bench_2d._timer
        prev = timer.interval()
        timer.setInterval(120)
        fit_to_screen(dlg)
        rescale_inline_fonts(dlg)
        self.logger.log("UI", f"dialog OPEN {type(dlg).__name__}", verbose=True)
        try:
            dlg.exec()
        finally:
            self.logger.log("UI", f"dialog CLOSE {type(dlg).__name__}", verbose=True)
            timer.setInterval(prev)
            dispose_dialog(dlg)

    def _on_timing_changed(self, timing: dict):
        self.wait_spin.setValue(int(timing["wait_ms"]))

    def _open_esp32_flasher(self):
        self.pixel_game.stop_hardware_monitors()
        SFX.play("click")
        self._exec_dialog(Esp32FlasherDialog(self.ctrl.role, self.com_combo.currentText(), self))
        self._refresh_com_ports()

    def _toggle_low_power_fps(self, low_power: bool, save: bool = True):
        self._low_power_fps = bool(low_power)
        self.logger.log("SET", f"low_power_fps={self._low_power_fps}")
        self.act_low_power.blockSignals(True)
        self.act_low_power.setChecked(self._low_power_fps)
        self.act_low_power.blockSignals(False)
        self.bench_2d.set_fps_mode(self._low_power_fps)
        self.pixel_game.arena.set_fps_mode(self._low_power_fps)
        self.chat_panel.aes_viz.set_fps_mode(self._low_power_fps)
        if save:
            self._save_current_role_settings()

    def _open_calibration_wizard(self):
        self.pixel_game.stop_hardware_monitors()
        dlg = CalibrationWizardDialog(self.ctrl, self)
        dlg.apply_profile_requested.connect(self._apply_profile_key)
        dlg.tuning_applied.connect(self._on_sensor_tuning_applied)
        self._exec_dialog(dlg)
        self.ctrl.turn_off_manual_laser()
        self.pwm_slider.setValue(self.ctrl.laser_pwm)

    def _on_sensor_tuning_applied(self, cfg: dict):
        tq = int(cfg.get("t_q", self.tq_spin.value()))
        tl = int(cfg.get("t_l", self.tl_spin.value()))
        w_ms = int(cfg.get("wait_ms", self.wait_spin.value()))
        pwm = int(cfg.get("laser_pwm", self.pwm_slider.value()))
        self.tq_spin.setValue(tq)
        self.tl_spin.setValue(tl)
        self.wait_spin.setValue(w_ms)
        self.pwm_slider.setValue(pwm)
        self.kpi_qber_sub.setText(f"Dưới {tq}% là ổn")
        self.kpi_l_sub.setText(f"Từ {tl}% là sạch")
        self.qber_bar.set_calibrated(True, min(1.0, tq / 50.0))
        self.l_bar.set_calibrated(True, min(1.0, tl / 100.0))
        ta = int(cfg.get("trim_alice", 0))
        tb = int(cfg.get("trim_bob", 0))
        trim_txt = f" · Bù {ta:+d}°/{tb:+d}°" if (ta or tb) else ""
        self.sensor_summary_lbl.setText(f"Đã hiệu chuẩn\nLỗi <= {tq}% · Sáng >= {tl}%{trim_txt}")
        self.sensor_summary_lbl.setStyleSheet("font-family: 'JetBrains Mono', monospace; font-size: 10.5px; font-weight: 800; color: #047857;")

    def _open_circuit_dialog(self):
        self._exec_dialog(CircuitDiagramsDialog(self))

    def _open_minilab_dialog(self, initial_tab: int = 0):
        tl_pct = round(float(self.ctrl.t_l) * 100.0) if self.ctrl.env_calibrated else 78.0
        dlg = StemMiniLabDialog(self._completed_challenges, initial_tab=initial_tab, t_l_pct=tl_pct, parent=self)
        dlg.try_scenario_requested.connect(self._on_try_stem_scenario)
        self._exec_dialog(dlg)

    def _open_full_3d_dialog(self):
        """Mo 3D khong chan cua so chinh de vua tao khoa vua xem mo hinh chay."""
        if not click_ok("open_3d", 1200):
            return
        self._hide_3d_hint()
        dlg = getattr(self, "_dlg_3d", None)
        if dlg is not None:
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
            return
        dlg = Model3DInspectorDialog(self, ctrl=self.ctrl)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        timer = self.bench_2d._timer
        prev = timer.interval()
        timer.setInterval(100)  # nhuong luong giao dien cho khung 3D
        dlg.finished.connect(lambda *_: timer.setInterval(prev))
        dlg.destroyed.connect(lambda *_: setattr(self, "_dlg_3d", None))
        self._dlg_3d = dlg
        dlg.sync_from_bench(self.bench_2d)
        if self._solo_peer is not None:
            dlg.attach_peer(self._solo_peer)
        fit_to_screen(dlg)
        rescale_inline_fonts(dlg)
        dlg.show()
        dlg.join_running_session()

    def _apply_profile_key(self, key: str):
        for idx in range(self.env_combo.count()):
            if self.env_combo.itemData(idx) == key:
                self.env_combo.setCurrentIndex(idx)
                break

    def _on_env_profile_changed(self):
        key = self.env_combo.currentData()
        for _, p_key, w_ms, n_smp, tq, tl in ENVIRONMENT_PROFILES:
            if p_key == key:
                if self.ctrl.timing["source"] == "default":
                    self.wait_spin.setValue(w_ms)
                self.samples_spin.setValue(n_smp)
                self.tq_spin.setValue(tq)
                self.tl_spin.setValue(tl)
                self.kpi_qber_sub.setText(f"Dưới {tq}% là ổn")
                self.kpi_l_sub.setText(f"Từ {tl}% là sạch")
                break

    def _start_bb84_clicked(self):
        if self.ctrl.is_busy() or not click_ok("start_bb84", 1000):
            return
        self.pixel_game.stop_hardware_monitors()
        if not self.ctrl.is_connected():
            if self.ctrl.hw_mode == "real":
                if self._link_mode == "solo" and self._has_dual_real_boards():
                    self.start_local_dual_real_sandbox(on_connected_action="start_bb84")
                    return
                QMessageBox.information(self, "Chưa nối 2 máy", "Hãy bấm Phát Wi-Fi trên Alice rồi nối máy Bob trước nhé!")
                return
            if self._link_mode == "lan":
                self._warn_need_peer()
                return
            self._pending_solo_action = "start_bb84"
            self.start_solo_sandbox()
            return
        self._run_bb84_session_now(self.nbits_spin.value())

    def _start_game_real_round(self):
        """Chay 1 hiep nhanh cho Game mach that (36 luot tren mach ESP32 that de on dinh, 24 luot ao)."""
        is_real = self.ctrl.hw_mode == "real"
        if self.ctrl.is_busy() or not click_ok("game_round", 1500 if is_real else 900):
            return
        self.pixel_game.stop_hardware_monitors()
        if not self.ctrl.is_connected():
            if is_real:
                if self._link_mode == "solo" and self._has_dual_real_boards():
                    self.start_local_dual_real_sandbox(on_connected_action="start_game_round")
                    return
                QMessageBox.information(self, "Chưa nối 2 máy", "Hãy nối 2 máy Alice và Bob để chạy hiệp đo ESP32 thật!")
                return
            if self._link_mode == "lan":
                self._warn_need_peer()
                return
            self._pending_solo_action = "start_game_round"
            self.start_solo_sandbox()
            return
        self._run_bb84_session_now(36 if is_real else 24, False)

    def _resume_bb84_clicked(self):
        if self.ctrl.is_busy() or not click_ok("resume_bb84", 1000):
            return
        self.btn_resume_bb84.setVisible(False)
        self.pixel_game.stop_hardware_monitors()
        if not self.ctrl.is_connected():
            if self.ctrl.hw_mode == "real":
                if self._link_mode == "solo" and self._has_dual_real_boards():
                    self.start_local_dual_real_sandbox(on_connected_action="start_bb84")
                    return
                QMessageBox.information(self, "Chưa nối 2 máy", "Hãy bấm Phát Wi-Fi trên Alice rồi nối máy Bob trước nhé!")
                return
            if self._link_mode == "lan":
                self._warn_need_peer()
                return
            self._pending_solo_action = "start_bb84"
            self.start_solo_sandbox()
            return
        self._run_bb84_session_now(self.nbits_spin.value(), fill=True, resume_pool=self.ctrl.has_resume_pool())

    def _run_bb84_session_now(self, rounds: int, fill: bool = True, resume_pool: bool = False):
        # Bat buoc hieu chuan moi truong truoc khi chay (Mo phong: tu dong chay nhanh ~0.7s noi lien!)
        if not self.ctrl.env_calibrated:
            if self.ctrl.hw_mode == "virtual":
                self.result_title.setText("Đang tự hiệu chuẩn ánh sáng môi trường trước khi tạo khóa...")
                self.ctrl.run_auto_env_calibration(on_done_cb=lambda r=rounds, f=fill, rp=resume_pool: self._run_bb84_session_now(r, f, rp))
                return
            ans = QMessageBox.question(
                self,
                "Cần hiệu chuẩn môi trường",
                "Chưa hiệu chuẩn cảm biến ánh sáng cho căn phòng hiện tại.\nBạn có muốn chạy Tự hiệu chuẩn ngay bây giờ không?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans == QMessageBox.StandardButton.Yes:
                self.ctrl.run_auto_env_calibration(on_done_cb=lambda r=rounds, f=fill, rp=resume_pool: self._run_bb84_session_now(r, f, rp))
                return

        if self.ctrl.hw_mode == "real" and self.ctrl.env_calibrated:
            bad_calib = has_bad_calib_contrast(self.ctrl.calib_2d)
            if bad_calib:
                ans = QMessageBox.warning(
                    self,
                    "Hiệu chuẩn chưa đạt",
                    f"{bad_calib}\n\nBạn có muốn chạy 'Đo sáng' lại ngay trước khi tạo khóa không?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if ans == QMessageBox.StandardButton.Yes:
                    self._run_quick_env_calib()
                    return

        self._save_current_role_settings()
        if fill and rounds < 64:
            rounds = 64
            self.nbits_spin.setValue(64)
            self._append_log(
                "[BB84] Tự nâng lên 64 tia/lượt để sau Parity và khuếch đại riêng tư luôn dư bit khóa an toàn."
            )
        if self.ctrl.hw_mode == "real" and not self.ctrl.is_busy():
            self.ctrl.set_hw_mode("real", self.com_combo.currentText())
        self.ctrl.laser_pwm = self.pwm_slider.value()
        self.bench_2d.set_calib_banner("", -1.0)
        self.bench_2d.set_channel_state("IDLE", None)
        self.bench_2d.clear_sifting_bits()
        self.bench_2d.clear_adc_samples()
        SFX.play("click")
        self.kpi_qber_val.setText("- %")
        self.kpi_l_val.setText("- %")
        if fill and not self.ctrl.key_pool and not (resume_pool and self.ctrl.has_resume_pool()):
            self.kpi_key_val.setText("- bit")
        self.btn_resume_bb84.setVisible(False)
        self.btn_goto_chat.setVisible(False)
        self.ctrl.start_bb84_session(
            n_rounds=rounds,
            wait_ms=self.wait_spin.value(),
            n_samples=self.samples_spin.value(),
            t_q=float(self.tq_spin.value()),
            t_l=self.tl_spin.value() / 100.0,
            condition_tag=str(self.case_combo.currentData() or "lan_demo"),
            fill=fill,
            resume_pool=resume_pool,
        )

    def _on_try_stem_scenario(self, scenario: str):
        self.tabs.setCurrentIndex(0)
        self._select_scenario(scenario)

    def _on_fact_try(self, target: str):
        """Nut 'Thu' tren the kien thuc: chon san tinh huong tuong ung (hoac sang tab Nhan tin) de hoc sinh tu xem."""
        if target == "chat":
            self.tabs.setCurrentIndex(2)
            return
        self._on_try_stem_scenario(target)
        self.result_title.setText("Đã chọn tình huống. Bấm 'Tạo khóa' để xem kết quả.")
        self._set_hint_target(self.btn_start_bb84)

    def _on_tab_changed(self, idx: int):
        SFX.play("click")
        self.logger.log("UI", f"tab_changed={idx} ({self.tabs.tabText(idx)})", verbose=True)
        self.pixel_game.set_tab_active(idx == 1)
        if idx == 1:
            QApplication.instance().installEventFilter(self)
            self.pixel_game.setFocus()
        else:
            QApplication.instance().removeEventFilter(self)
        if idx == 1 and not self._game_tour_seen and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            QTimer.singleShot(250, lambda: self.start_tour(1) if self.tabs.currentIndex() == 1 and not self._game_tour_seen else None)

    def eventFilter(self, obj, ev):
        # Phim choi game (mui ten, Space...) uu tien cho game du con tro dang o nut nao trong tab Choi game
        if ev.type() == QEvent.Type.KeyPress and self.tabs.currentIndex() == 1 and isinstance(obj, QWidget):
            if (
                obj.window() is self
                and not (self._tour is not None and self._tour.isVisible())
                and not isinstance(obj, (QLineEdit, QSpinBox, QComboBox, QPlainTextEdit))
                and not (ev.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier))
                and self.pixel_game.handle_key(ev.key())
            ):
                return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, ev):
        if self.tabs.currentIndex() == 1 and self.pixel_game.handle_key(ev.key()):
            ev.accept()
            return
        super().keyPressEvent(ev)

    # ------------------------------------------------------------------
    # XU LY TIN HIEU CONTROLLER
    # ------------------------------------------------------------------
    def _on_angle_updated(self, role: str, ang: int):
        self.bench_2d.set_angle(role, ang)
        if role == "Bob" and self.bench_2d._target_alice_deg is not None:
            a_mod = int(round(self.bench_2d._target_alice_deg)) % 180
            b_mod = int(ang) % 180
            same = (a_mod in (0, 90) and b_mod in (0, 90)) or (a_mod in (45, 135) and b_mod in (45, 135))
            self.bench_2d.push_sifting_bit("keep" if same else "drop")

    def _on_laser_pwm_updated(self, pwm: int):
        self.bench_2d.set_laser_pwm(pwm)

    def _on_lan_state_changed(self, state: str, detail: str):
        is_solo = self._solo_peer is not None
        if state == "connected":
            self._stop_broadcaster()  # da du 2 may, thoi moi them may khac
            self.pin_show.setVisible(False)
            self.lan_chip.setText("Đang chạy thử" if is_solo else f"Đã nối · {detail}")
            self.lan_chip.setObjectName("LanChipOk")
            self.btn_connect_lan.setText("Ngắt nối")
            self.btn_solo_demo.setText("Dừng thử" if is_solo else "Thử ngay")
            self.progress_bar.setFormat("Đã sẵn sàng")
            self._update_next_step_guidance()
            self._set_pipeline_step(0, False)
            if self._pending_solo_action == "start_bb84":
                self._pending_solo_action = None
                QTimer.singleShot(50, lambda: self._run_bb84_session_now(self.nbits_spin.value()))
            elif self._pending_solo_action == "start_game_round":
                self._pending_solo_action = None
                QTimer.singleShot(
                    50,
                    lambda: self._run_bb84_session_now(36 if self.ctrl.hw_mode == "real" else 24, False),
                )
            elif self._pending_solo_action == "smart_calib":
                self._pending_solo_action = None
                QTimer.singleShot(120, lambda: self.ctrl.start_smart_full_calibration())
            elif self._pending_solo_action == "quick_send":
                self._pending_solo_action = None
                qtxt = self._pending_quick_send
                self._pending_quick_send = None
                if qtxt:
                    QTimer.singleShot(80, lambda t=qtxt: self._start_quick_keygen_bb84(t))
            if self._pending_solo_chat is not None:
                txt, sec = self._pending_solo_chat
                self._pending_solo_chat = None
                QTimer.singleShot(60, lambda t=txt, s=sec: self.ctrl.send_chat(t, secure=s))
        elif state in ("listening", "connecting"):
            self.lan_chip.setText("Đang chờ Bob..." if state == "listening" else "Đang tìm Alice...")
            self.lan_chip.setObjectName("LanChipWarn")
            self.btn_connect_lan.setText("Hủy")
            self._update_next_step_guidance()
            self.progress_bar.setFormat("Đang chờ kết nối...")
        else:
            self.lan_chip.setText("Sẵn sàng")
            self.lan_chip.setObjectName("LanChipOff")
            self.btn_connect_lan.setText("Chờ Bob" if self.ctrl.role == "Alice" else "Tìm Alice")
            self.btn_solo_demo.setText("Thử ngay")
            self.pin_show.setVisible(False)
            self._stop_broadcaster()
            self.progress_bar.setValue(0)
            self.progress_bar.setFormat("Sẵn sàng")
            self._reset_result_view()
            if self._active_quick_send_text is not None:
                self._active_quick_send_text = None
                self._quick_send_calibrating = False
                self.chat_panel.cancel_quick_keygen()
            if self._pending_solo_action is None and self._pending_solo_chat is None:
                self._update_next_step_guidance()
        self.lan_chip.style().unpolish(self.lan_chip)
        self.lan_chip.style().polish(self.lan_chip)
        self._refresh_link_mode_indicators()
        self._sync_sidebar_density()

    def _on_ping_updated(self, rtt_ms: float):
        if self.ctrl.is_connected() and self._solo_peer is None:
            peer = self.ctrl.peer_info.get("hostname", "LAN")
            guard = self.ctrl.compute_effective_net_margin_ms()
            tag = f"+{guard}ms" if guard > 0 else "Nhanh"
            self.lan_chip.setText(f"Đã nối {peer} · {rtt_ms:.0f}ms ({tag})")

    def _on_link_stats_updated(self, rtt_ms: float, _jitter_ms: float, guard_ms: int):
        if self.ctrl.is_connected() and self._solo_peer is None:
            peer = self.ctrl.peer_info.get("hostname", "LAN")
            tag = f"+{guard_ms}ms" if guard_ms > 0 else "Nhanh"
            self.lan_chip.setText(f"Đã nối {peer} · {rtt_ms:.0f}ms ({tag})")
        self.act_net_auto.setChecked(self.ctrl.net_mode == "auto")
        self.act_net_far.setChecked(self.ctrl.net_mode == "far")
        self.act_net_off.setChecked(self.ctrl.net_mode == "off")

    def _on_peer_info(self, info: dict):
        if self.ctrl.is_connected() and self._solo_peer is None:
            self.lan_chip.setText(f"Đã nối {info.get('role', '')}")

    def _set_pipeline_step(self, active_idx: int, failed: bool = False):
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
        self.progress_bar.setFormat(f"{label} %p%")
        if self._active_quick_send_text is not None:
            self.chat_panel.update_quick_keygen(val, mx, label)

    def _on_busy_changed(self, busy: bool, task_name: str):
        en = not busy
        can_solo = (self.ctrl.hw_mode == "virtual") or self._has_dual_real_boards()
        for w in (
            self.btn_start_bb84,
            self.btn_auto_calib,
            self.btn_sensor_tune,
            self.btn_hw_real,
            self.btn_hw_virtual,
            self.btn_role_alice,
            self.btn_role_bob,
            self.btn_link_lan,
            self.btn_connect_lan,
            self.btn_solo_demo,
            self.btn_hotspot,
            self.btn_detect_com,
            self.btn_flash_esp,
            self.lab_params_box,
            self.act_calib,
            self.act_flash,
            self.act_diag,
            self.act_lab_mode,
        ):
            w.setEnabled(en)
        self.btn_link_solo.setEnabled(en and can_solo)
        for pb in self._scenario_pills.values():
            pb.setEnabled(en)
        self.btn_stop.setEnabled(busy)
        idle_txt = "Tạo khóa →" if self.ctrl.role == "Alice" else "← Tạo khóa"
        self.btn_start_bb84.setText("Đang đo..." if busy else idle_txt)
        if busy and "BB84" in str(task_name):
            self.status_banner.setStyleSheet(banner_css("#FFD43B", "#080B33", "#080B33"))
            self.status_banner.setText("ĐANG BẮN TIA")
            self.result_title.setText("Đang bắn tia BB84 và đối chiếu cơ sở giữa Alice & Bob...")
            self._offer_3d_hint()
        elif not busy:
            self._hide_3d_hint()
            if self.status_banner.text() in ("ĐANG BẮN TIA", "ĐANG TẠO KHÓA"):
                if self.ctrl.session_key_bits:
                    self.status_banner.setStyleSheet(banner_css("#00E5A8", "#080B33", "#080B33"))
                    self.status_banner.setText("AN TOÀN · ĐÃ MỞ KHÓA")
                else:
                    self.status_banner.setStyleSheet(banner_css("#EEF0FA", "#080B33", "#080B33"))
                    self.status_banner.setText("ĐÃ DỪNG")
                    self.progress_bar.setValue(0)
                    self.progress_bar.setFormat("Đã dừng")
                    if self.result_title.text().startswith("Đang bắn tia"):
                        self.result_title.setText("Đã dừng phiên theo yêu cầu.")
            if self.ctrl.key_pool and not self.ctrl.session_key_bits:
                self.kpi_key_sub.setText("Bấm Tạo khóa để gom tiếp")
            if self._active_quick_send_text is not None and (
                not self._quick_send_calibrating
                and not self.ctrl._fill_origin
                and not self.ctrl._refill_pending
                and not self.ctrl.session_key_bits
            ):
                self._active_quick_send_text = None
                self._quick_send_calibrating = False
                self.chat_panel.cancel_quick_keygen()
            self._update_next_step_guidance(keep_title=True)
        if busy:
            self.btn_resume_bb84.setVisible(False)
            self._update_next_step_guidance()

    # --- Goi y mo 3D (khong tu bat, nguoi dung chon) ---
    def _build_3d_hint(self):
        hint = QFrame(self.backdrop)
        hint.setObjectName("Hint3D")
        hint.setStyleSheet(
            "QFrame#Hint3D { background: #080B33; border: 2px solid #FFD43B; }"
            "QFrame#Hint3D QLabel { color: #FFFFFF; font-weight: 700; background: transparent; border: none; }"
        )
        lay = QHBoxLayout(hint)
        lay.setContentsMargins(10, 6, 6, 6)
        lay.setSpacing(8)
        lay.addWidget(QLabel("Xem 3D lúc truyền khóa?"))
        b_yes = QPushButton("Xem 3D")
        b_yes.setObjectName("PrimaryBtn")
        b_yes.clicked.connect(self._accept_3d_hint)
        b_no = QPushButton("Bỏ qua")
        b_no.setObjectName("SoftCobaltBtn")
        b_no.clicked.connect(self._decline_3d_hint)
        lay.addWidget(b_yes)
        lay.addWidget(b_no)
        hint.adjustSize()
        hint.hide()
        self._hint_3d = hint
        self._hint_3d_timer = QTimer(self)
        self._hint_3d_timer.setSingleShot(True)
        self._hint_3d_timer.setInterval(14000)
        self._hint_3d_timer.timeout.connect(self._hide_3d_hint)

    def _place_3d_hint(self):
        hint = getattr(self, "_hint_3d", None)
        if hint is None:
            return
        hint.adjustSize()
        hint.move(
            max(8, self.backdrop.width() - hint.width() - 24),
            max(120, self.backdrop.height() - hint.height() - 16),
        )

    def _offer_3d_hint(self):
        if self.tabs.currentIndex() != 0:
            return
        if getattr(self, "_hint_3d_declined", False):
            return
        dlg = getattr(self, "_dlg_3d", None)
        if dlg is not None and dlg.isVisible():
            return
        if getattr(self, "_hint_3d", None) is None:
            self._build_3d_hint()
        self._place_3d_hint()
        self._hint_3d.show()
        self._hint_3d.raise_()
        self._hint_3d_timer.start()

    def _hide_3d_hint(self):
        hint = getattr(self, "_hint_3d", None)
        if hint is not None:
            hint.hide()
            self._hint_3d_timer.stop()

    def _accept_3d_hint(self):
        self._hide_3d_hint()
        self._open_full_3d_dialog()

    def _decline_3d_hint(self):
        self._hint_3d_declined = True
        self._hide_3d_hint()

    def _on_channel_result(self, info: dict):
        status = str(info["status"])
        qber = float(info["qber"])
        mean_l = float(info["mean_l"])
        tq = float(info.get("t_q", DEFAULT_T_Q))
        tl = float(info.get("t_l", DEFAULT_T_L))
        self.logger.log(
            "BB84",
            f"channel_result status={status} qber={qber:.2f}% mean_l={mean_l:.4f} t_q={tq:.1f} t_l={tl:.2f} code={info.get('code', '')}",
        )

        self.bench_2d.set_channel_state(status, mean_l)
        # Hien thi dai bit Sifting thuc te o day sa ban cho ca Alice va Bob
        if not self.bench_2d._sifting_bits and self.ctrl.n_rounds > 0:
            matched_set = set(self.ctrl.matched_indices)
            n_show = min(36, self.ctrl.n_rounds)
            for idx_b in range(n_show):
                if idx_b in matched_set:
                    self.bench_2d.push_sifting_bit("err" if (status == "RED" and idx_b % 5 == 0) else "keep")
                else:
                    self.bench_2d.push_sifting_bit("drop")
        self.kpi_qber_val.setText(f"{qber:.1f} %")
        self.kpi_l_val.setText(f"{min(100.0, mean_l * 100):.0f} %")
        self.qber_bar.set_value(min(1.0, qber / 50.0), min(1.0, tq / 50.0), status)
        self.l_bar.set_value(min(1.0, mean_l), tl, status)

        if status == "GREEN":
            self.btn_resume_bb84.setVisible(False)
            if self.ctrl.session_key_bits:
                self.status_banner.setStyleSheet(banner_css("#00E5A8", "#080B33", "#080B33"))
                self.status_banner.setText("AN TOÀN · ĐÃ MỞ KHÓA")
                self.btn_goto_chat.setVisible(True)
                SFX.play("green_ok")
            elif self.ctrl.is_gathering_key():
                self.status_banner.setStyleSheet(banner_css("#DCFCE7", "#065F46", "#080B33"))
                self.status_banner.setText("KÊNH SẠCH · GOM KHÓA")
                self.btn_goto_chat.setVisible(False)
            else:
                self.status_banner.setStyleSheet(banner_css("#00E5A8", "#080B33", "#080B33"))
                self.status_banner.setText("KÊNH SẠCH · AN TOÀN")
                SFX.play("green_ok")
        elif status == "YELLOW":
            self.status_banner.setStyleSheet(banner_css("#FFD43B", "#080B33", "#080B33"))
            self.status_banner.setText("VẬT CẢN CHE TIA")
            self.btn_resume_bb84.setVisible(True)
            self.btn_goto_chat.setVisible(False)
            SFX.play("yellow_warn")
        else:
            self.status_banner.setStyleSheet(banner_css("#FF2E55", "#FFFFFF", "#080B33"))
            self.status_banner.setText("PHÁT HIỆN EVE · HỦY KHÓA")
            self.btn_resume_bb84.setVisible(True)
            self.btn_goto_chat.setVisible(False)
            SFX.play("red_alarm")

        if status in ("RED", "YELLOW"):
            if self.ctrl.has_resume_pool():
                self.btn_resume_bb84.setToolTip(
                    f"Bỏ lô lỗi này, giữ {len(self.ctrl._resume_pool)} bit sạch từ các lô XANH trước và gom tiếp"
                )
            else:
                self.btn_resume_bb84.setToolTip("Chạy tiếp phiên tạo khóa mới ngay")

        if status in ("RED", "YELLOW") and self._active_quick_send_text is not None:
            pending_txt = self._active_quick_send_text
            self._active_quick_send_text = None
            self._quick_send_calibrating = False
            self.chat_panel.finish_quick_keygen_blocked(status, info, pending_txt)

        if self._current_item in self._SCENARIO_ORDER:
            self._tried_scenarios.add(self._current_item)
        title_txt = str(info.get("title", ""))
        eve_est = info.get("eve_estimate") or {}
        if status == "RED" and eve_est.get("ok"):
            title_txt = f"{title_txt}  |  {eve_est.get('label', '')}"
        if status in ("RED", "YELLOW") and self.ctrl.has_resume_pool():
            resume_note = "Bấm 'Tiếp tục' để giữ bit sạch các lô trước và gom nốt (bỏ lô vừa rồi)."
            title_txt = f"{title_txt}\n{resume_note}" if title_txt else resume_note
        prompt_key = ""
        if info.get("code") == "RED_EVE_22_5":
            prompt_key = "RED_EVE_22_5"
        elif status == "GREEN" and self._current_item == "plastic":
            prompt_key = "GREEN_PLASTIC"
        elif status == "YELLOW":
            prompt_key = "YELLOW_OBSTACLE"
        if prompt_key in CHANNEL_CURIOSITY_PROMPTS:
            title_txt = f"{title_txt}\n{CHANNEL_CURIOSITY_PROMPTS[prompt_key]}" if title_txt else CHANNEL_CURIOSITY_PROMPTS[prompt_key]
        if prompt_key not in CHANNEL_CURIOSITY_PROMPTS and self._current_item in self._SCENARIO_ORDER:
            title_txt = f"{title_txt}\n{self._tried_hint()}" if title_txt else self._tried_hint()
        self.result_title.setText(title_txt)
        self.btn_save_tn5.setEnabled(True)
        self._update_next_step_guidance()

    def _on_key_pool_changed(self, have: int, target: int):
        if (0 < have < target) or (have == 0 and self.ctrl.is_gathering_key()):
            self.kpi_key_val.setText(f"{have}/{target} bit")
            self.kpi_key_sub.setText("Đang gom đủ khóa...")
            self.progress_bar.setFormat(f"Đã gom {have}/{target} bit khóa...")
            if self._active_quick_send_text is not None and 0 < have < target:
                self.chat_panel.update_quick_keygen(
                    have, target, f"Đã gom {have}/{target} bit - đang chạy thêm lượt..."
                )

    def _on_key_state_changed(self, active: bool, n_bits: int, fp: str, reason: str):
        self.logger.log("BB84", f"key_state active={active} bits={n_bits} fp={fp} reason={reason}")
        if active:
            self.kpi_key_val.setText(f"{n_bits} bit")
            self.kpi_key_sub.setText(f"Khóa #{fp} sẵn sàng")
            self.status_banner.setStyleSheet(banner_css("#00E5A8", "#080B33", "#080B33"))
            self.status_banner.setText("AN TOÀN · ĐÃ MỞ KHÓA")
            self.progress_bar.setValue(self.progress_bar.maximum())
            self.progress_bar.setFormat("Đã mở khóa 100%")
            self.btn_goto_chat.setVisible(True)
            SFX.play("green_ok")
            if self._active_quick_send_text is not None:
                qtxt = self._active_quick_send_text
                self._active_quick_send_text = None
                self._quick_send_calibrating = False
                self.chat_panel.finish_quick_keygen_ok(fp, n_bits)
                if self.ctrl.send_chat(qtxt, secure=True):
                    self.chat_panel.input_edit.clear()
            self._update_next_step_guidance()
        else:
            blocked = self.ctrl.last_channel_status in ("RED", "YELLOW")
            self.kpi_key_val.setText("Đã hủy" if blocked else "- bit")
            self.kpi_key_sub.setText("Chưa có khóa an toàn" if blocked else "Chưa có khóa")
            self.kpi_key_sub.setToolTip(reason)
            self.btn_goto_chat.setVisible(False)
            if blocked:
                self.progress_bar.setValue(0)
                self.progress_bar.setFormat(
                    "Đã hủy khóa (Phát hiện Eve)" if self.ctrl.last_channel_status == "RED" else "Tạm dừng (Vật cản che tia)"
                )
            if not blocked and "MỞ KHÓA" in self.status_banner.text():
                self.status_banner.setStyleSheet(banner_css("#EEF0FA", "#080B33", "#080B33"))
                self.status_banner.setText("ĐANG TẠO KHÓA" if self.ctrl.is_busy() else "CHƯA CÓ KHÓA")

    def _on_challenge_event(self, key: str, save: bool = True):
        if key in self._completed_challenges and not self._completed_challenges[key]:
            self._completed_challenges[key] = True
            if save:
                self._save_current_role_settings()

    def _append_log(self, text: str):
        cat = _infer_category(text, "SYS")
        lvl = "ERROR" if cat == "ERR" else "INFO"
        self.logger.log(cat, text, level=lvl, verbose=False)

    def _append_packet(self, direction: str, msg: dict, nbytes: int):
        self._packet_count += 1
        ts = datetime.now().strftime("%H:%M:%S")
        safe = dict(msg)
        if "ciphertext_hex" in safe and len(str(safe["ciphertext_hex"])) > 64:
            safe["ciphertext_hex"] = str(safe["ciphertext_hex"])[:64] + "..."
        payload_s = json.dumps(safe, ensure_ascii=False)
        self.logger.log("PKT", f"{direction} ({nbytes} B): {payload_s}", level="DEBUG", verbose=True)
        if self._log_ui_enabled:
            self.packet_console.appendPlainText(f"[{ts}] {direction} ({nbytes} B): {payload_s}")

    def _on_ctrl_error(self, msg: str):
        self.logger.log("ERR", f"UI_ERROR: {msg}", level="ERROR")
        self.result_title.setText(msg)
        # Loi phai hien o dung tab nguoi dung dang mo, khong chi o tab Tao khoa
        idx = self.tabs.currentIndex()
        if idx == 2:
            self.chat_panel.show_note(msg)
        elif idx == 1:
            self.pixel_game.show_note(msg)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        w = self.width()
        narrow = (w < 1160)
        sb_w = 278 if narrow else 288
        if self.sidebar_card.width() != sb_w:
            self.sidebar_card.setFixedWidth(sb_w)
        self.btn_minilab.setText("Học" if w < 1080 else "Khám phá")
        self._place_3d_hint()
        if hasattr(self, "btn_sfx"):
            if w < 1080:
                self.btn_sfx.setText("Âm" if self.btn_sfx.isChecked() else "Tắt")
            else:
                self.btn_sfx.setText("Âm" if self.btn_sfx.isChecked() else "Tắt âm")

        if self._tour is not None and self._tour.isVisible():
            self._tour.sync_geometry()

    def hideEvent(self, ev):
        self._hint_pulse_timer.stop()
        super().hideEvent(ev)

    def showEvent(self, ev):
        super().showEvent(ev)
        if self._hint_target is not None and not self._hint_pulse_timer.isActive():
            self._hint_pulse_timer.start()

    def closeEvent(self, event):
        self._hint_pulse_timer.stop()
        self._esp_watch_timer.stop()
        QApplication.instance().removeEventFilter(self)
        self.pixel_game.save_running_score()
        self.pixel_game.set_tab_active(False)
        self.ctrl.turn_off_manual_laser(wait_ms=2500)
        self._save_current_role_settings()
        self._stop_discovery_threads()
        if self._detect_worker is not None:
            self._detect_worker.request_stop()
        for name in ("_detect_worker", "_hotspot_worker"):
            retire_thread(getattr(self, name))  # dang do cong COM/bat Wi-Fi thi de tu xong, khong huy ngang
            setattr(self, name, None)
        dlg3d = getattr(self, "_dlg_3d", None)
        if dlg3d is not None:
            dlg3d.close()
        self._stop_solo_peer()
        self.ctrl.disconnect_lan()
        self.logger.remove_listener(self._on_logger_line)
        self.logger.close()
        set_active_logger(None)
        super().closeEvent(event)
