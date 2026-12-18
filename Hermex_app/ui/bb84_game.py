"""Che do Game 'Diep vu Luong tu' (4 man tang cap + Vo tan): ket hop Hung Photon + Dong dau bat Eve."""
import random
from dataclasses import dataclass
from typing import Callable, List, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .optical_bench_2d import OpticalBench2DWidget


@dataclass(frozen=True)
class LevelSpec:
    idx: int
    code: str
    title: str
    short_goal: str
    expected_verdict: str     # GREEN | YELLOW | RED
    channel_item: str         # clean | obstacle | eve_45 | eve_22.5
    target_bits: int
    photon_speed: float
    spawn_ms: int
    sim_qber: float
    sim_mean_l: float
    curiosity_tip: str
    minilab_tab: int          # 0 = Malus/Chong chap, 1 = Diem mu 22.5


CAMPAIGN_LEVELS: List[LevelSpec] = [
    LevelSpec(
        idx=0,
        code="MÀN 1",
        title="Làm quen: Đường truyền sạch",
        short_goal="Bấm xoay kính (+ hoặc ×) trùng dấu với tia đang bay tới. Đủ 8 bit sẽ kiểm tra khóa!",
        expected_verdict="GREEN",
        channel_item="clean",
        target_bits=8,
        photon_speed=0.38,
        spawn_ms=1350,
        sim_qber=2.8,
        sim_mean_l=0.95,
        curiosity_tip="💡 Mẹo vừa thấy: Khi hạt × (45°) gặp kính + (0°), nó vỡ đôi 50/50 — lệch hệ thì tự bỏ chứ không sao!",
        minilab_tab=0,
    ),
    LevelSpec(
        idx=1,
        code="MÀN 2",
        title="Bóng tối bất ngờ",
        short_goal="Hứng tia như bình thường — nhớ nhìn kỹ xem có chuyện gì xảy ra ở khe giữa nhé!",
        expected_verdict="YELLOW",
        channel_item="obstacle",
        target_bits=6,
        photon_speed=0.41,
        spawn_ms=1250,
        sim_qber=0.0,
        sim_mean_l=0.14,
        curiosity_tip="💡 Nhớ nhé: Mất sáng dưới 24% là có tay hoặc giấy che ngang, KHÔNG phải gián điệp nghe lén!",
        minilab_tab=0,
    ),
    LevelSpec(
        idx=2,
        code="MÀN 3",
        title="Tên trộm vụng về (45°)",
        short_goal="Bắt 10 bit khóa, sau đó soi đồng hồ xem kênh có dấu hiệu lạ nào không!",
        expected_verdict="RED",
        channel_item="eve_45",
        target_bits=10,
        photon_speed=0.45,
        spawn_ms=1150,
        sim_qber=27.5,
        sim_mean_l=0.51,
        curiosity_tip="💡 Vì sao tóm được? Kẻ trộm đặt kính 45° đo lén làm rối cực ánh sáng, lỗi QBER vọt lên 25–30%!",
        minilab_tab=0,
    ),
    LevelSpec(
        idx=3,
        code="MÀN 4 (TRÙM)",
        title="Cái bẫy điểm mù 22,5°",
        short_goal="Cẩn thận! Kẻ nghe lén lần này cực tinh vi — đừng chỉ nhìn mỗi chỉ số Lỗi!",
        expected_verdict="RED",
        channel_item="eve_22.5",
        target_bits=10,
        photon_speed=0.47,
        spawn_ms=1100,
        sim_qber=10.8,
        sim_mean_l=0.71,
        curiosity_tip="💡 Tuyệt chiêu của HERMEX: Góc 22,5° có lỗi thấp (~11%), nhưng độ sáng L tụt còn ~71% (<78%) nên vẫn bị bắt!",
        minilab_tab=1,
    ),
]


class BB84GameController(QFrame):
    """HUD + Dieu khien game 'Diep vu Luong tu' gan truc tiep voi OpticalBench2DWidget."""

    open_minilab_requested = pyqtSignal(int)
    game_key_unlocked = pyqtSignal(int, str)   # n_bits, label
    go_chat_requested = pyqtSignal()

    def __init__(self, bench: OpticalBench2DWidget, parent=None):
        super().__init__(parent)
        self.bench = bench
        self.setObjectName("GameDockCard")

        self.level_idx: int = 0
        self.endless_mode: bool = False
        self.active_spec: LevelSpec = CAMPAIGN_LEVELS[0]
        self.phase: str = "idle"      # idle | catch | inspect | result
        self.hearts: int = 3
        self.score: int = 0
        self.combo: int = 0
        self.best_combo: int = 0
        self.bits_caught: int = 0
        self.photons_seen: int = 0
        self.bob_basis: str = "+"     # "+" | "x"
        self._trap_triggered: bool = False

        self._spawn_timer = QTimer(self)
        self._spawn_timer.timeout.connect(self._spawn_next_photon)

        self.bench.photon_hit_bob.connect(self._on_photon_hit_bob)
        self._build_ui()
        self._refresh_hud()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 9, 10, 9)
        root.setSpacing(8)

        # Hang 1: HUD Game (Man | Tim | Combo | Khoa | Diem)
        hud = QFrame()
        hud.setObjectName("GameHudBar")
        hl = QHBoxLayout(hud)
        hl.setContentsMargins(10, 6, 10, 6)
        hl.setSpacing(10)

        self.lbl_level = QLabel("MÀN 1")
        self.lbl_level.setStyleSheet("color: #FFD43B; font-weight: 800; font-size: 12.5px;")
        self.lbl_hearts = QLabel("♥♥♥")
        self.lbl_hearts.setStyleSheet("color: #FF2E55; font-family: 'JetBrains Mono', monospace; font-weight: 800; font-size: 14px;")
        self.lbl_bits = QLabel("Khóa: 0/8")
        self.lbl_bits.setStyleSheet("color: #00E5A8; font-family: 'JetBrains Mono', monospace; font-weight: 800; font-size: 12px;")
        self.lbl_combo = QLabel("Combo x0")
        self.lbl_combo.setStyleSheet("color: #8F9BFF; font-family: 'JetBrains Mono', monospace; font-weight: 800; font-size: 12px;")
        self.lbl_score = QLabel("Điểm: 0")
        self.lbl_score.setStyleSheet("color: #FFFFFF; font-family: 'JetBrains Mono', monospace; font-weight: 800; font-size: 12px;")

        self.btn_restart = QPushButton("Chơi lại")
        self.btn_restart.clicked.connect(self.reset_campaign)

        hl.addWidget(self.lbl_level)
        hl.addWidget(self.lbl_hearts)
        hl.addWidget(self.lbl_bits)
        hl.addWidget(self.lbl_combo)
        hl.addStretch(1)
        hl.addWidget(self.lbl_score)
        hl.addWidget(self.btn_restart)
        root.addWidget(hud)

        # Hang 2: Chong giao dien theo pha (Cho -> Pha 1 Hung Photon -> Pha 2 Dong dau -> Ket qua + The To Mo)
        self.stack = QStackedWidget()
        root.addWidget(self.stack)

        # Trang 0: San sang bat dau man
        p_idle = QWidget()
        il = QHBoxLayout(p_idle)
        il.setContentsMargins(0, 2, 0, 2)
        il.setSpacing(10)
        self.idle_desc = QLabel("")
        self.idle_desc.setWordWrap(True)
        self.idle_desc.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #080B33;")
        self.btn_play_level = QPushButton("▶ BẮT ĐẦU MÀN NÀY")
        self.btn_play_level.setObjectName("PrimaryBtn")
        self.btn_play_level.clicked.connect(self.start_current_level)
        il.addWidget(self.idle_desc, stretch=1)
        il.addWidget(self.btn_play_level)
        self.stack.addWidget(p_idle)

        # Trang 1: Pha 1 - 2 nut xoay kinh Bob (+ Thang / x Cheo)
        p_catch = QWidget()
        cl = QVBoxLayout(p_catch)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(6)
        self.catch_hint = QLabel("Nhấn phím A / D (hoặc bấm nút dưới) để xoay kính khớp với hạt đang bay tới:")
        self.catch_hint.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #232A52;")
        cl.addWidget(self.catch_hint)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self.btn_plus = QPushButton("✚  ĐẶT KÍNH THẲNG (+)   [Phím A]")
        self.btn_plus.setObjectName("GamePlusBtn")
        self.btn_plus.setCheckable(True)
        self.btn_plus.setChecked(True)
        self.btn_plus.clicked.connect(lambda: self.select_bob_basis("+"))

        self.btn_cross = QPushButton("✖  ĐẶT KÍNH CHÉO (×)   [Phím D]")
        self.btn_cross.setObjectName("GameCrossBtn")
        self.btn_cross.setCheckable(True)
        self.btn_cross.clicked.connect(lambda: self.select_bob_basis("x"))

        btn_row.addWidget(self.btn_plus, stretch=1)
        btn_row.addWidget(self.btn_cross, stretch=1)
        cl.addLayout(btn_row)
        self.stack.addWidget(p_catch)

        # Trang 2: Pha 2 - Dong dau An ninh (Papers Please)
        p_insp = QWidget()
        nl = QVBoxLayout(p_insp)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(7)

        self.insp_readout = QLabel("")
        self.insp_readout.setStyleSheet(
            "background: #080B33; color: #FFFFFF; border: 2px solid #080B33; padding: 7px 10px; "
            "font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 800;"
        )
        nl.addWidget(self.insp_readout)

        stamps = QHBoxLayout()
        stamps.setSpacing(8)
        b_ok = QPushButton("🟢 CHO QUA (Mở khóa)")
        b_ok.setObjectName("StampGreenBtn")
        b_ok.clicked.connect(lambda: self.submit_verdict("GREEN"))

        b_blk = QPushButton("🟡 BÁO TẮC TIA (Đồ che)")
        b_blk.setObjectName("StampYellowBtn")
        b_blk.clicked.connect(lambda: self.submit_verdict("YELLOW"))

        b_eve = QPushButton("🔴 TÓM EVE! (Hủy khóa)")
        b_eve.setObjectName("StampRedBtn")
        b_eve.clicked.connect(lambda: self.submit_verdict("RED"))

        stamps.addWidget(b_ok, stretch=1)
        stamps.addWidget(b_blk, stretch=1)
        stamps.addWidget(b_eve, stretch=1)
        nl.addLayout(stamps)
        self.stack.addWidget(p_insp)

        # Trang 3: Ket qua man + The To Mo 1 dong
        p_res = QWidget()
        rl = QVBoxLayout(p_res)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)

        self.res_banner = QLabel("")
        self.res_banner.setWordWrap(True)
        self.res_banner.setStyleSheet("font-size: 12.5px; font-weight: 800; color: #080B33;")
        rl.addWidget(self.res_banner)

        cur_box = QFrame()
        cur_box.setObjectName("CoachStrip")
        cbl = QHBoxLayout(cur_box)
        cbl.setContentsMargins(9, 6, 9, 6)
        cbl.setSpacing(8)
        self.curiosity_lbl = QLabel("")
        self.curiosity_lbl.setWordWrap(True)
        self.curiosity_lbl.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #080B33;")
        self.btn_why = QPushButton("? Xem thử tại sao")
        self.btn_why.clicked.connect(lambda: self.open_minilab_requested.emit(self.active_spec.minilab_tab))
        cbl.addWidget(self.curiosity_lbl, stretch=1)
        cbl.addWidget(self.btn_why)
        rl.addWidget(cur_box)

        act = QHBoxLayout()
        act.setSpacing(8)
        self.btn_go_chat = QPushButton("💬 Thử nhắn tin mật ngay →")
        self.btn_go_chat.setObjectName("SoftCobaltBtn")
        self.btn_go_chat.setVisible(False)
        self.btn_go_chat.clicked.connect(self.go_chat_requested.emit)
        self.btn_next_lvl = QPushButton("Màn tiếp theo ▶")
        self.btn_next_lvl.setObjectName("PrimaryBtn")
        self.btn_next_lvl.clicked.connect(self.next_level)
        act.addWidget(self.btn_go_chat)
        act.addStretch(1)
        act.addWidget(self.btn_next_lvl)
        rl.addLayout(act)
        self.stack.addWidget(p_res)

    # ------------------------------------------------------------------
    # DIEU KHIEN VONG LAP GAME
    # ------------------------------------------------------------------
    def activate(self, on: bool):
        self.bench.set_game_mode(on)
        if not on:
            self._spawn_timer.stop()
            self.bench.set_game_paused(True)
        else:
            self.bench.set_bob_game_basis(self.bob_basis)
            if self.phase in ("idle", "result"):
                self._prepare_idle_view()

    def reset_campaign(self):
        self._spawn_timer.stop()
        self.level_idx = 0
        self.endless_mode = False
        self.hearts = 3
        self.score = 0
        self.combo = 0
        self.best_combo = 0
        self.active_spec = CAMPAIGN_LEVELS[0]
        self._prepare_idle_view()

    def _prepare_idle_view(self):
        self.phase = "idle"
        self.bits_caught = 0
        self.photons_seen = 0
        self._trap_triggered = False
        self.bench.clear_game_entities()
        self.bench.set_game_paused(True)
        self.bench.set_channel_item("clean")
        self.bench.set_channel_state("IDLE", None)
        self.idle_desc.setText(f"{self.active_spec.code} — {self.active_spec.title}\n{self.active_spec.short_goal}")
        self.btn_play_level.setText(f"▶ CHƠI {self.active_spec.code}")
        self.stack.setCurrentIndex(0)
        self._refresh_hud()

    def start_current_level(self):
        self.phase = "catch"
        self.bits_caught = 0
        self.photons_seen = 0
        self._trap_triggered = False
        self.bench.clear_game_entities()
        self.bench.set_channel_item("clean")
        self.bench.set_channel_state("IDLE", None)
        self.bench.set_bob_game_basis(self.bob_basis)
        self.bench.set_game_paused(False)
        self.stack.setCurrentIndex(1)
        self._refresh_hud()
        self._spawn_next_photon()
        self._spawn_timer.start(self.active_spec.spawn_ms)

    def select_bob_basis(self, basis: str):
        self.bob_basis = "x" if basis in ("x", "×") else "+"
        self.btn_plus.blockSignals(True)
        self.btn_cross.blockSignals(True)
        self.btn_plus.setChecked(self.bob_basis == "+")
        self.btn_cross.setChecked(self.bob_basis == "x")
        self.btn_plus.blockSignals(False)
        self.btn_cross.blockSignals(False)
        self.bench.set_bob_game_basis(self.bob_basis)

    def handle_key(self, key: int) -> bool:
        if self.phase == "catch":
            if key in (Qt.Key.Key_A, Qt.Key.Key_Left):
                self.select_bob_basis("+")
                return True
            if key in (Qt.Key.Key_D, Qt.Key.Key_Right):
                self.select_bob_basis("x")
                return True
        elif self.phase == "idle" and key == Qt.Key.Key_Space:
            self.start_current_level()
            return True
        elif self.phase == "result" and key == Qt.Key.Key_Space:
            self.next_level()
            return True
        return False

    def _spawn_next_photon(self):
        if self.phase != "catch":
            return
        self.photons_seen += 1

        # Bat tinh huong bay giua khe khi man dang chay (gay bat ngo tu nhien)
        if not self._trap_triggered and self.photons_seen >= 3 and self.active_spec.channel_item != "clean":
            self._trap_triggered = True
            self.bench.set_channel_item(self.active_spec.channel_item)
            if self.active_spec.channel_item == "obstacle":
                self.bench.set_channel_state("YELLOW", 0.14)
                self.bench.trigger_effect("CÓ ĐỒ CHE TIA!", "#FFD43B", shake=3.5, flash=True, x_norm=0.50)
                # Cho user thay tia bi chan 1 nhip roi vao Pha 2 dong dau
                QTimer.singleShot(1400, self._enter_inspect_phase)
                return
            elif self.active_spec.channel_item.startswith("eve_"):
                self.bench.trigger_effect("TÍN HIỆU HƠI LẠ?", "#FF6B86", shake=2.0, flash=False, x_norm=0.50)

        angle = random.choice((0, 45, 90, 135))
        basis = "+" if angle in (0, 90) else "x"
        bit = 0 if angle in (0, 45) else 1
        eve_tinted = self._trap_triggered and self.active_spec.channel_item.startswith("eve_")
        self.bench.spawn_game_photon(
            angle_deg=angle,
            basis=basis,
            bit=bit,
            speed=self.active_spec.photon_speed,
            eve_tinted=eve_tinted,
        )

    def _on_photon_hit_bob(self, _angle_deg: int, basis: str, _bit: int, _eve_tinted: bool):
        if self.phase != "catch":
            return
        if basis == self.bob_basis:
            self.bits_caught += 1
            self.combo += 1
            self.best_combo = max(self.best_combo, self.combo)
            pts = 10 + min(30, self.combo * 5)
            self.score += pts
            tag = f"+1 BIT (x{self.combo})" if self.combo >= 2 else "+1 BIT!"
            self.bench.trigger_effect(tag, "#00E5A8", x_norm=0.74)
        else:
            self.combo = 0
            self.bench.trigger_effect("50/50 Tách đôi!", "#9AA6E0", x_norm=0.74)

        self._refresh_hud()
        if self.bits_caught >= self.active_spec.target_bits:
            self._enter_inspect_phase()

    def _enter_inspect_phase(self):
        if self.phase != "catch":
            return
        self._spawn_timer.stop()
        self.phase = "inspect"
        self.bench.set_game_paused(True)

        q = round(max(0.0, self.active_spec.sim_qber + random.uniform(-1.2, 1.2)), 1)
        l_pct = round(max(5.0, min(100.0, self.active_spec.sim_mean_l * 100.0 + random.uniform(-2.0, 2.0))))
        if self.active_spec.channel_item == "obstacle":
            q = 0.0
        self.insp_readout.setText(
            f"BÁO CÁO ĐO XONG  |  Tỉ lệ lỗi (QBER): {q:.1f}%   ·   Độ sáng tới Bob: {l_pct}%   →   Hãy đóng dấu quyết định!"
        )
        self.stack.setCurrentIndex(2)

    def submit_verdict(self, chosen: str):
        if self.phase != "inspect":
            return
        self.phase = "result"
        expected = self.active_spec.expected_verdict
        correct = (chosen == expected)

        self.btn_go_chat.setVisible(False)
        if correct:
            self.score += 120
            self.bench.trigger_effect("CHUẨN XÁC! +120", "#00E5A8" if expected == "GREEN" else "#FFD43B", flash=True, x_norm=0.50)
            if expected == "GREEN":
                self.res_banner.setText("🏆 ĐÓNG DẤU CHUẨN! Đường truyền sạch — Đã mở khóa bí mật gửi tin.")
                self.game_key_unlocked.emit(max(8, self.bits_caught), f"Game {self.active_spec.code}")
                self.btn_go_chat.setVisible(True)
            elif expected == "YELLOW":
                self.res_banner.setText("🏆 ĐÓNG DẤU CHUẨN! Đúng là vật cản che tia — Không báo nhầm Eve!")
            else:
                self.res_banner.setText("🏆 BẮT QUẢ TANG EVE! Bạn vừa bảo vệ an toàn cho khóa bí mật!")
        else:
            self.hearts = max(0, self.hearts - 1)
            self.combo = 0
            self.bench.trigger_effect("SẬP BẪY RỒI!", "#FF2E55", shake=6.0, flash=True, x_norm=0.50)
            if self.active_spec.channel_item == "eve_22.5" and chosen == "GREEN":
                self.res_banner.setText("❌ Bị Eve góc 22,5° đánh lừa! Lỗi thấp (~11%) nhưng Độ sáng đã tụt dưới 78% rồi!")
            elif self.active_spec.channel_item == "obstacle" and chosen == "RED":
                self.res_banner.setText("❌ Báo nhầm rồi! Đây chỉ là vật cản che đèn (sáng < 24%), chưa phải gián điệp.")
            else:
                self.res_banner.setText("❌ Chưa khớp tín hiệu màn này — hãy xem gợi ý bên dưới rồi thử lại nhé!")

        self.curiosity_lbl.setText(self.active_spec.curiosity_tip)
        if self.hearts <= 0:
            self.res_banner.setText(self.res_banner.text() + " (Hết tim bảo mật — bấm Chơi lại để phục hồi ♥♥♥)")
            self.btn_next_lvl.setText("Chơi lại từ Màn 1 ↺")
        elif self.level_idx >= len(CAMPAIGN_LEVELS) - 1:
            self.btn_next_lvl.setText("Chơi Vòng Ngẫu nhiên ▶")
        else:
            self.btn_next_lvl.setText(f"Qua Màn {self.level_idx + 2} ▶")

        self.stack.setCurrentIndex(3)
        self._refresh_hud()

    def next_level(self):
        if self.hearts <= 0:
            self.reset_campaign()
            return
        if self.level_idx < len(CAMPAIGN_LEVELS) - 1:
            self.level_idx += 1
            self.active_spec = CAMPAIGN_LEVELS[self.level_idx]
        else:
            self.endless_mode = True
            pick = random.choice(CAMPAIGN_LEVELS)
            self.active_spec = LevelSpec(
                idx=self.level_idx + 1,
                code=f"VÒNG #{self.level_idx + 2}",
                title=f"Thử thách Ngẫu nhiên · {pick.title.split(':')[-1].strip()}",
                short_goal="Tình huống hoàn toàn bí mật! Hứng đủ 10 bit và soi kỹ Lỗi + Độ sáng!",
                expected_verdict=pick.expected_verdict,
                channel_item=pick.channel_item,
                target_bits=10,
                photon_speed=min(0.56, pick.photon_speed + 0.05),
                spawn_ms=980,
                sim_qber=pick.sim_qber,
                sim_mean_l=pick.sim_mean_l,
                curiosity_tip=pick.curiosity_tip,
                minilab_tab=pick.minilab_tab,
            )
            self.level_idx += 1
        self.start_current_level()

    def _refresh_hud(self):
        h_str = ("♥" * self.hearts) + ("♡" * (3 - self.hearts))
        self.lbl_level.setText(f"{self.active_spec.code}: {self.active_spec.title}")
        self.lbl_hearts.setText(h_str)
        self.lbl_bits.setText(f"Khóa: {self.bits_caught}/{self.active_spec.target_bits}")
        self.lbl_combo.setText(f"Combo x{self.combo}")
        self.lbl_score.setText(f"Điểm: {self.score}")
