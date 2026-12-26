"""Dieu phoi giao thuc da nhiem tren cung 1 ket noi TCP ghep doi (Chat, Hieu chuan, BB84, Tep AES-GCM)."""
import csv
from datetime import datetime
import hashlib
import hmac
import os
import random
import socket
import statistics
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .app_logger import log_event
from .latency import LatencyFlowMixin, clamp_timing, servo_move_extra_ms
from .calibration import (
    ROOT_DIR,
    analyze_environment,
    bob_physical_angle,
    compute_adaptive_thresholds,
    compute_quick_calib_2d,
    decode_bob_2d,
    get_bob_mirror,
    get_servo_trim,
    load_calib_2d,
    save_calib_2d,
)
from .hardware import DarkMeasureWorker, HardwareSessionWorker, QuickHwTestWorker, VirtualBenchConfig
from .lan_transport import PersistentTcpWorker
from .threads import retire_thread
from .qkd_engine import (
    ALICE_ANGLE_MAP,
    BOB_ANGLE_MAP,
    DEFAULT_LASER_PWM,
    DEFAULT_N_SAMPLES,
    DEFAULT_T_BLOCK,
    DEFAULT_T_BLOCK_RATIO,
    DEFAULT_T_L,
    DEFAULT_T_Q,
    DEFAULT_WAIT_MS,
    PARITY_BLOCK_SIZE,
    KEY_TARGET_BITS,
    PARITY_MAX_PASSES,
    analyze_obstacle_bursts,
    calculate_qber_and_L,
    classify_channel,
    compute_block_parities,
    decrypt_bytes_aes_gcm,
    decrypt_text_aes_gcm,
    encrypt_file_aes_gcm,
    encrypt_text_aes_gcm,
    estimate_eve_angle,
    identify_channel_case,
    key_confirm_tag,
    key_fingerprint,
    parity_of,
    permute_indices,
    privacy_amplify,
    refine_eve_case,
    safe_received_name,
    secure_key_length,
    sift_keys,
    strip_invisible,
    unique_path,
)

# So luot gom khoa toi da cho 1 lan bam. Mach that chi 80 tia/luot (khoang 8-15 bit an toan) nen can nhieu luot hon
MAX_FILL_VIRTUAL = 8
MAX_FILL_REAL = 16


class HermexSessionController(LatencyFlowMixin, QObject):
    timing_changed = pyqtSignal(dict)
    """State machine thong nhat cho ca Alice va Bob tren ket noi LAN duy tri lien tuc."""

    log_emitted = pyqtSignal(str)
    packet_emitted = pyqtSignal(str, dict, int)  # direction, msg, byte_len
    lan_state_changed = pyqtSignal(str, str)     # state: offline|listening|connecting|connected, detail
    ping_updated = pyqtSignal(float)
    link_stats_updated = pyqtSignal(float, float, int)  # ema_rtt_ms, jitter_ms, guard_ms
    peer_info_updated = pyqtSignal(dict)

    pipeline_step_changed = pyqtSignal(int, bool)  # step_idx (-1..5), failed
    progress_changed = pyqtSignal(int, int, str)   # val, max, label
    angle_updated = pyqtSignal(str, int)           # role, angle_deg
    laser_pwm_changed = pyqtSignal(int)            # 0..255 (GPIO3 S8050 PWM)
    adc_round_sample = pyqtSignal(int, int)        # adc_light, adc_dark (cho bieu do mini 2D)
    lan_fx_event = pyqtSignal(str)                 # CALIB | BASE | SIFT | PARITY | AES
    channel_result = pyqtSignal(dict)              # status, qber, mean_l, title, hint, code, ...
    key_state_changed = pyqtSignal(bool, int, str, str)  # active, n_bits, fingerprint, reason
    key_pool_changed = pyqtSignal(int, int)  # so bit da gom, muc tieu

    calib_updated = pyqtSignal(dict, dict)         # calib_2d, analysis
    calib_step_detail = pyqtSignal(str, float)     # text_banner, progress (0..1; -1 de an)
    env_calibration_state_changed = pyqtSignal(bool, dict)  # calibrated, adaptive_info
    live_adc_sample = pyqtSignal(int)              # ADC sample cho bieu do song LM393
    chat_message = pyqtSignal(dict)                # sender, mode(plain|secure), text, wire_preview, ts, ok
    file_event = pyqtSignal(dict)                  # kind(sent|received|error), filename, size, path, cipher_preview, sha_ok
    busy_changed = pyqtSignal(bool, str)           # busy, task_name
    challenge_event = pyqtSignal(str)              # green_secure_msg | yellow_obstacle | red_eve_45 | red_eve_22_5
    tn5_saved = pyqtSignal(str)
    error_emitted = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.role: str = "Alice"
        self.hw_mode: str = "virtual"  # "real" | "virtual"
        self.com_port: str = ""
        self.virtual_cfg = VirtualBenchConfig()

        self.net: Optional[PersistentTcpWorker] = None
        self.hw: Optional[HardwareSessionWorker] = None

        self.peer_info: Dict[str, object] = {}
        self.calib_2d: Optional[dict] = load_calib_2d()
        self.i_dark_session: float = float(self.calib_2d.get("i_dark_cal", 2960.0)) if self.calib_2d else 2960.0
        self.dark_sd: float = 0.0
        self.dark_measured: bool = False
        self.env_calibrated: bool = False
        self.env_calib_info: Dict[str, object] = {}
        self._prev_calib_snapshot: Optional[Dict[str, float]] = None
        self._auto_calib_timer: Optional[QTimer] = None
        self._auto_calib_cb = None
        self._auto_calib_dark_worker: Optional[DarkMeasureWorker] = None

        # Cau hinh bu tru tre mang (C2) & gop lo ao (C3 - chi dung khi ca 2 may Virtual)
        self.net_mode: str = "auto"  # "auto" | "far" | "off"
        self.net_extra_margin_ms: int = 120
        self.rtt_ms: float = 0.0
        self.jitter_ms: float = 0.0
        self.virtual_batch_enabled: bool = True
        self.virtual_batch_size: int = 10
        self._session_batch_mode: bool = False
        self._session_batch_size: int = 10
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._on_retry_timeout)
        self._retry_payload: Optional[dict] = None
        self._retry_count: int = 0
        self._retry_max: int = 2
        self._retry_label: str = ""
        self.last_batch_tx_count: int = 0

        # Dong ho canh: phien 2 may ma may kia im lang qua lau thi tu dung (khong cho vo han)
        self._stall_timer = QTimer(self)
        self._stall_timer.setSingleShot(True)
        self._stall_timer.timeout.connect(self._on_task_stalled)
        self._net_task: bool = False
        # Bob da xin tao khoa, dang cho Alice tra loi
        self._bb84_req_pending: bool = False
        self._bb84_req_timer = QTimer(self)
        self._bb84_req_timer.setSingleShot(True)
        self._bb84_req_timer.timeout.connect(self._on_bb84_req_timeout)
        # Gom cac goi VIRTUAL_SYNC khi keo thanh PWM lien tuc (truoc day 1 lan keo gui hon 50 goi)
        self._vsync_timer = QTimer(self)
        self._vsync_timer.setSingleShot(True)
        self._vsync_timer.setInterval(120)
        self._vsync_timer.timeout.connect(self._flush_virtual_sync)
        # Laser dang bat tay de can chinh (phai tat khi dong hop thoai hoac dong app)
        self.manual_laser_on: bool = False
        self._laser_off_worker: Optional[QuickHwTestWorker] = None
        # Khe nghi giua 2 luot gom khoa van tinh la dang ban
        self._refill_pending: bool = False
        self._session_fill: bool = False
        self._last_batch_added: int = 0
        self._zero_gain_streak: int = 0
        self._resume_pool: List[int] = []
        self._xfer_seq: int = 0
        self._pending_files: Dict[int, str] = {}

        # Tham so phien
        self.n_rounds: int = 80
        self.wait_ms: int = DEFAULT_WAIT_MS
        self.n_samples: int = DEFAULT_N_SAMPLES
        self.laser_pwm: int = DEFAULT_LASER_PWM  # Luon khoi dong o muc an toan 1/255
        self.per_round_dark_diff: bool = True
        self.t_q: float = DEFAULT_T_Q
        self.t_l: float = DEFAULT_T_L
        self.t_block_l: float = DEFAULT_T_BLOCK
        self.t_block_ratio: float = DEFAULT_T_BLOCK_RATIO
        self.condition_tag: str = "lan_demo"

        # Khoa phien hien hanh (chi co gia tri khi kenh GREEN)
        self.session_key_bits: List[int] = []
        self.key_pool: List[int] = []
        self.key_target_bits: int = KEY_TARGET_BITS
        self._saved_key_target_bits: Optional[int] = None
        self._pa_seed: str = ""
        self._fill_origin: bool = False
        self._fill_args: Optional[dict] = None
        self._fill_count: int = 0
        self._awaiting_confirm: bool = False
        self.session_key_fp: str = ""
        self.session_key_seq: int = 0
        self.last_channel_status: str = "IDLE"
        self.last_session_summary: Optional[dict] = None
        self.last_decrypted_path: Optional[str] = None

        # Trang thai tac vu dang chay (idle | calib | bb84)
        self._active_task: str = "idle"
        self._hw_ready: bool = False
        self._pending_task_cb = None

        # Bien tam BB84 / Calib
        self._reset_run_buffers()

        # Thong so cho theo do tre that cua linh kien
        self._init_latency((self.calib_2d or {}).get("timing"))
        if self.timing["source"] != "default":
            self.wait_ms = int(self.timing["wait_ms"])

    def _reset_run_buffers(self):
        self.alice_bits: List[int] = []
        self.alice_bases: List[str] = []
        self.alice_angles: List[int] = []
        self.bob_bases: List[str] = []
        self.bob_angles: List[int] = []
        self.bob_adcs: List[int] = []
        self.bob_dark_adcs: List[int] = []
        self.bob_bits: List[int] = []
        self.bob_norm_l: List[float] = []
        self.bob_blocked: List[int] = []
        self._cur_round_dark_adc: Optional[int] = None
        self._cur_sim_alice_angle: Optional[int] = None
        self._last_alice_angle: int = 0
        self._last_bob_angle: int = 0
        self._session_laser_pwm: int = self.laser_pwm
        self._session_dark_diff: bool = False
        self._laser_phase: str = "idle"  # off_for_dark | on_for_light | calib_dark | calib_light | idle
        self._rounds_started = False
        self._session_sid = ""

        self.matched_indices: List[int] = []
        self.sample_indices: List[int] = []
        self.alice_remaining: List[int] = []
        self.bob_remaining: List[int] = []
        self.parity_pass: int = 0
        self._pass_mismatches: int = 0
        self.parity_order: List[int] = []
        self.parity_mismatch_queue: List[Tuple[int, int]] = []
        self.parity_cur_left: int = 0
        self.parity_cur_right: int = 0
        self.parity_corrected_count: int = 0
        self.parity_leaked_bits: int = 0

        self._calib_pairs: List[Tuple[int, int]] = []
        self._calib_samples: Dict[Tuple[int, int], List[float]] = {}
        self._calib_map_sent: Dict[str, int] = {}
        self._calib_wait_ms: int = DEFAULT_WAIT_MS

    # ------------------------------------------------------------------
    # CAU HINH & TRANG THAI
    # ------------------------------------------------------------------

    def is_connected(self) -> bool:
        return self.net is not None and self.net.is_connected()

    def is_busy(self) -> bool:
        return self._active_task != "idle" or self._refill_pending or self._bb84_req_pending

    def is_gathering_key(self) -> bool:
        """Dang gom khoa nhieu luot (chua du bit): giao dien khong duoc bao da mo khoa."""
        return bool((self._fill_origin or self._session_fill) and not self.session_key_bits)

    def has_resume_pool(self) -> bool:
        """Con bit sach tu cac lo XANH truoc do co the giu lai khi bam Tiep tuc."""
        return bool(self._resume_pool)

    def mode_mismatch(self) -> bool:
        """2 may da noi nhung 1 ben Mach that, 1 ben Mo phong. Bao loi bang dung 1 cau o moi noi."""
        peer_hw = str(self.peer_info.get("hw_mode", "")) if self.is_connected() else ""
        if not peer_hw or peer_hw == self.hw_mode:
            return False
        self.error_emitted.emit(
            "Hai máy đang lệch chế độ (1 bên Mạch thật, 1 bên Mô phỏng) - hãy chọn cùng chế độ ở Bước 1!"
        )
        return True

    def set_role(self, role: str):
        if role != self.role:
            self.disconnect_lan()
            self.role = role
            self.last_channel_status = "IDLE"
            self._drop_key("Đã đổi vai trò trạm.")

    def set_hw_mode(self, mode: str, com_port: str = ""):
        new_mode = "real" if mode == "real" else "virtual"
        mode_changed = (new_mode != self.hw_mode)
        self.hw_mode = new_mode
        self.com_port = com_port
        if mode_changed:
            self.cancel_active_task()
            self.last_channel_status = "IDLE"
            self._drop_key("Đã đổi chế độ thiết bị nên khóa cũ đã hủy.")
            self.invalidate_env_calibration("Đã đổi chế độ phần cứng - cần hiệu chuẩn lại theo môi trường.")
        if self.is_connected():
            self._send_hello()

    def invalidate_env_calibration(self, reason: str = ""):
        if self.env_calibrated or self.env_calib_info:
            self.env_calibrated = False
            self.env_calib_info = {}
            self.env_calibration_state_changed.emit(False, {})
            if reason:
                self.log_emitted.emit(f"[Hiệu chuẩn] {reason}")

    def set_net_config(
        self,
        mode: Optional[str] = None,
        extra_margin_ms: Optional[int] = None,
        virtual_batch_enabled: Optional[bool] = None,
    ):
        if mode in ("auto", "far", "off"):
            self.net_mode = mode
        if extra_margin_ms is not None:
            self.net_extra_margin_ms = max(0, min(400, int(extra_margin_ms)))
        if virtual_batch_enabled is not None:
            self.virtual_batch_enabled = bool(virtual_batch_enabled)
        guard = self.compute_effective_net_margin_ms()
        self.link_stats_updated.emit(self.rtt_ms, self.jitter_ms, guard)

    def compute_effective_net_margin_ms(self) -> int:
        if self.net_mode == "off":
            return 0
        if self.net_mode == "far":
            base = max(80, min(400, self.net_extra_margin_ms or 120))
            return min(500, base + int(round(self.jitter_ms * 1.5)))
        # auto: cham ma chac theo RTT + jitter thuc te
        if self.rtt_ms <= 0.0:
            return 20
        return min(350, int(round(self.rtt_ms * 1.2 + self.jitter_ms * 2.0 + 15.0)))

    def can_use_virtual_batch(self) -> bool:
        return bool(
            self.virtual_batch_enabled
            and self.hw_mode == "virtual"
            and self.peer_info.get("hw_mode") == "virtual"
        )

    def get_net_mode_summary(self) -> str:
        guard = self.compute_effective_net_margin_ms()
        batch_tag = " · Gộp lô ảo" if self.can_use_virtual_batch() else ""
        if self.net_mode == "off":
            return f"Tắt trừ hao (nhanh khi gần){batch_tag}"
        if self.net_mode == "far":
            return f"Mạng xa (+{guard}ms trừ hao){batch_tag}"
        return f"Tự động (+{guard}ms an toàn){batch_tag}"

    def _on_link_stats(self, ema_rtt_ms: float, jitter_ms: float):
        self.rtt_ms = float(ema_rtt_ms)
        self.jitter_ms = float(jitter_ms)
        guard = self.compute_effective_net_margin_ms()
        self.link_stats_updated.emit(self.rtt_ms, self.jitter_ms, guard)

    def _arm_retry(self, payload: dict, label: str):
        if self.net_mode == "off":
            self._clear_retry()
            return
        self._retry_payload = dict(payload)
        self._retry_label = label
        self._retry_count = 0
        guard = self.compute_effective_net_margin_ms()
        wait_s = max(3.5, (self.wait_ms + guard) / 1000.0 * 4.0)
        self._retry_timer.start(int(wait_s * 1000))

    def _clear_retry(self):
        self._retry_timer.stop()
        self._retry_payload = None
        self._retry_count = 0
        self._retry_label = ""

    def _on_retry_timeout(self):
        if self._active_task == "idle" or not self.is_connected() or self._retry_payload is None:
            self._clear_retry()
            return
        if self._retry_count >= self._retry_max:
            self.log_emitted.emit(
                f"[Mạng] Hết {self._retry_max} lần thử lại ({self._retry_label}). Hãy kiểm tra Wi-Fi hoặc bật 'Wi-Fi yếu'."
            )
            self._clear_retry()
            self._on_task_stalled()
            return
        self._retry_count += 1
        self.log_emitted.emit(
            f"[Mạng] Phản hồi chậm ({self._retry_label}) - tự gửi lại lần {self._retry_count}/{self._retry_max}..."
        )
        self._send_tcp(self._retry_payload)
        guard = self.compute_effective_net_margin_ms()
        wait_s = max(4.0, (self.wait_ms + guard) / 1000.0 * 4.5)
        self._retry_timer.start(int(wait_s * 1000))

    # --- Dong ho canh phien 2 may ---
    def _stall_limit_ms(self) -> int:
        guard = self.compute_effective_net_margin_ms()
        if self.hw_mode == "real" or self.peer_info.get("hw_mode") == "real":
            return max(20000, int((self.wait_ms + guard) * 6 + 15000))
        return max(14000, int((self.wait_ms + guard) * 6 + 6000))

    def _kick_stall_timer(self):
        if self._net_task and self._active_task in ("calib", "bb84"):
            self._stall_timer.start(self._stall_limit_ms())

    def _begin_net_task(self):
        self._net_task = True
        self._kick_stall_timer()

    def _on_task_stalled(self):
        if self._active_task not in ("calib", "bb84"):
            return
        log_event("ERR", f"[{self.role}] Task stalled: task={self._active_task}, peer={self.peer_info.get('role', '?')}", level="ERROR")
        self._fill_origin = False
        self._send_tcp({"type": "TASK_ABORT", "reason": "timeout"})
        self.error_emitted.emit("Máy kia không phản hồi nên đã dừng phiên. Kiểm tra máy kia rồi bấm chạy lại nhé.")
        self._finish_task("[Mạng] Máy kia không phản hồi - đã tự dừng phiên.")

    def _on_bb84_req_timeout(self):
        if self._bb84_req_pending:
            self._bb84_req_pending = False
            self._fill_origin = False
            if self._active_task == "idle":
                self.busy_changed.emit(False, "")
            self.error_emitted.emit("Máy Alice chưa phản hồi. Xem Alice có đang bận không rồi bấm Tạo khóa lại nhé.")

    def _clear_bb84_request(self):
        self._bb84_req_pending = False
        self._bb84_req_timer.stop()

    def apply_calibrated_thresholds(self, adaptive: Dict[str, object], mark_calibrated: bool = True):
        prev = self._prev_calib_snapshot
        new_tq = float(adaptive.get("t_q", self.t_q))
        new_tl = float(adaptive.get("t_l", self.t_l))
        if prev is not None:
            comp = (
                f"Trước: Lỗi <= {prev['t_q']:.0f}%, Sáng >= {prev['t_l'] * 100:.0f}% "
                f"-> Nay: Lỗi <= {new_tq:.0f}%, Sáng >= {new_tl * 100:.0f}%"
            )
        else:
            comp = f"Mới chốt: Lỗi <= {new_tq:.0f}%, Sáng >= {new_tl * 100:.0f}%"
        enriched = dict(adaptive)
        if self.timing["source"] != "default":
            enriched["optimal_wait_ms"] = int(self.timing["wait_ms"])
        enriched["comparison"] = comp
        self.t_q = new_tq
        self.t_l = new_tl
        self.t_block_l = float(adaptive.get("t_block", self.t_block_l))
        if self.timing["source"] != "default":
            # So da do/chinh tay tren mach that duoc uu tien hon goi y theo anh sang
            adaptive = dict(adaptive, optimal_wait_ms=int(self.timing["wait_ms"]))
        if "optimal_wait_ms" in adaptive:
            self.wait_ms = int(adaptive["optimal_wait_ms"])
        self.env_calib_info = enriched
        if mark_calibrated:
            self._prev_calib_snapshot = {"t_q": new_tq, "t_l": new_tl}
            self.env_calibrated = True
            self.env_calibration_state_changed.emit(True, self.env_calib_info)

    def run_auto_env_calibration(self, on_done_cb=None):
        """Hieu chuan moi truong that 100%: chung 1 duong ong do ADC_dark + 4 cap goc 2D cho ca Mo phong va Mach ESP32."""
        if self.is_busy():
            self.error_emitted.emit("Đang có tác vụ chạy, vui lòng đợi xong rồi hiệu chuẩn.")
            return

        if self.hw_mode == "real":
            if self.is_connected():
                self._auto_calib_cb = on_done_cb
                self.start_quick_calibration()
                return
            if self.role == "Bob" and self.com_port and not self.com_port.startswith("("):
                self._active_task = "calib"
                self.busy_changed.emit(True, "Đo nền sáng cảm biến LM393")
                self.progress_changed.emit(0, 15, "Đang đo ánh sáng phòng thật...")
                w = DarkMeasureWorker(self.com_port, samples=15, parent=self)
                self._auto_calib_dark_worker = w
                w.progress_sample.connect(lambda i, n, v: (self.live_adc_sample.emit(v), self.progress_changed.emit(i, n, f"Đo nền tối {i}/{n}")))

                def _on_dark_ok(med: float, sd: float):
                    self.set_dark_baseline(med, sd)
                    adaptive = compute_adaptive_thresholds(med, sd, self.calib_2d)
                    self.apply_calibrated_thresholds(adaptive, mark_calibrated=True)
                    self._finish_task(f"[Hiệu chuẩn] {adaptive['rationale']}")
                    if on_done_cb is not None:
                        on_done_cb()

                def _on_dark_err(msg: str):
                    self.error_emitted.emit(msg)
                    self._finish_task("Lỗi đo cảm biến nền tối.")

                w.finished_dark.connect(_on_dark_ok)
                w.error_occurred.connect(_on_dark_err)
                w.start()
                return
            self.error_emitted.emit(
                "Ở chế độ Mạch ESP32 thật: hãy kết nối 2 máy Alice + Bob (hoặc cắm cảm biến Bob) rồi bấm Tự hiệu chuẩn."
            )
            return

        # Che do Mo phong: do THAT qua VirtualBenchConfig (ADC_dark + 4 cap goc 0/90/45/135)
        self._active_task = "calib"
        self._auto_calib_cb = on_done_cb
        self.busy_changed.emit(True, "Hiệu chuẩn môi trường")
        self.pipeline_step_changed.emit(1, False)

        saved_item = self.virtual_cfg.channel_item
        steps = [
            ("dark", 0, 0, "Đo nền tối môi trường (15 mẫu)..."),
            ("pair", 0, 0, "Lượt 1/2 · Góc sáng 0° / 0°..."),
            ("pair", 90, 0, "Lượt 1/2 · Góc tối 90° / 0°..."),
            ("pair", 45, 45, "Lượt 1/2 · Góc sáng 45° / 45°..."),
            ("pair", 135, 45, "Lượt 1/2 · Góc tối 135° / 45°..."),
            ("pair", 0, 0, "Lượt 2/2 · Góc sáng 0° / 0°..."),
            ("pair", 90, 0, "Lượt 2/2 · Góc tối 90° / 0°..."),
            ("pair", 45, 45, "Lượt 2/2 · Góc sáng 45° / 45°..."),
            ("pair", 135, 45, "Lượt 2/2 · Góc tối 135° / 45°..."),
        ]
        state = {"idx": 0, "dark": [], "samples": {}}

        if self._auto_calib_timer is not None:
            self._auto_calib_timer.stop()
        tm = QTimer(self)
        tm.setInterval(280)  # Nhip ky (~2.5s) de hoc sinh quan sat ro 2 luot do that
        self._auto_calib_timer = tm

        def _step_virtual():
            if self._active_task != "calib":
                tm.stop()
                self.virtual_cfg.channel_item = saved_item
                self.calib_step_detail.emit("", -1.0)
                return
            i = state["idx"]
            if i >= len(steps):
                tm.stop()
                self.virtual_cfg.channel_item = saved_item
                dark_vals = state["dark"]
                i_dark = round(float(statistics.median(dark_vals)), 2)
                dark_sd = round(float(statistics.stdev(dark_vals)), 2) if len(dark_vals) > 1 else 0.0
                self.i_dark_session = i_dark
                self.dark_sd = dark_sd
                self.dark_measured = True
                new_cal = compute_quick_calib_2d(
                    state["samples"],
                    i_dark,
                    wait_ms=self.wait_ms,
                    existing_calib=self.calib_2d,
                    laser_pwm=self.laser_pwm,
                    dark_sd=dark_sd,
                )
                new_cal["source"] = f"virtual_real_calib:{self.virtual_cfg.ambient_mode}"
                self.calib_2d = new_cal
                adaptive = compute_adaptive_thresholds(i_dark, dark_sd, new_cal)
                self.apply_calibrated_thresholds(adaptive, mark_calibrated=True)
                analysis = analyze_environment(i_dark, dark_sd, new_cal)
                self.calib_updated.emit(new_cal, analysis)
                if self.is_connected():
                    self.lan_fx_event.emit("CALIB")
                    self._send_tcp({"type": "CALIB_SYNC", "calib_2d": new_cal})
                span = float(adaptive.get("span_min", 0.0))
                self.calib_step_detail.emit(
                    f"Xong: Nền {i_dark:.0f} (SD ±{dark_sd:.1f}) · Chênh {span:.0f} · Lỗi <= {adaptive['t_q']:.0f}% · Sáng >= {adaptive['t_l'] * 100:.0f}%",
                    1.0,
                )
                QTimer.singleShot(2800, self._clear_calib_step_detail)
                self.progress_changed.emit(len(steps), len(steps), "Hiệu chuẩn xong!")
                self.pipeline_step_changed.emit(1, False)
                cb = self._auto_calib_cb
                self._auto_calib_cb = None
                self._finish_task(f"[Hiệu chuẩn] {self.env_calib_info.get('comparison', '')} | {adaptive['rationale']}")
                if cb is not None:
                    cb()
                return

            kind, a_deg, b_deg, label = steps[i]
            self.virtual_cfg.channel_item = "clean"
            self.progress_changed.emit(i + 1, len(steps), label)
            if kind == "dark":
                self.laser_pwm_changed.emit(0)
                vals = [float(self.virtual_cfg.compute_adc(laser_on=False)) for _ in range(15)]
                state["dark"] = vals
                adc_rep = int(round(statistics.median(vals)))
                self.live_adc_sample.emit(adc_rep)
                self.calib_step_detail.emit(f"Hiệu chuẩn {i + 1}/{len(steps)}: Nền tối -> {adc_rep} ADC", (i + 1) / len(steps))
            else:
                self.laser_pwm_changed.emit(self.laser_pwm)
                self.angle_updated.emit("Alice", a_deg)
                self.angle_updated.emit("Bob", b_deg)
                vals = [float(self.virtual_cfg.compute_adc(alice_angle=a_deg, bob_angle=b_deg, laser_on=True)) for _ in range(6)]
                state["samples"].setdefault((a_deg, b_deg), []).extend(vals)
                adc_rep = int(round(statistics.median(vals)))
                self.live_adc_sample.emit(adc_rep)
                self.calib_step_detail.emit(f"Hiệu chuẩn {i + 1}/{len(steps)}: {a_deg}°/{b_deg}° -> {adc_rep} ADC", (i + 1) / len(steps))
            state["idx"] += 1

        tm.timeout.connect(_step_virtual)
        tm.start()
        _step_virtual()

    def set_dark_baseline(self, med: float, sd: float):
        self.i_dark_session = round(float(med), 2)
        self.dark_sd = round(float(sd), 2)
        self.dark_measured = True
        self.log_emitted.emit(
            f"[{self.role}] Đã lưu nền tối môi trường: I_dark = {self.i_dark_session:.1f} ADC (SD = {self.dark_sd:.1f})."
        )
        analysis = analyze_environment(self.i_dark_session, self.dark_sd, self.calib_2d)
        self.calib_updated.emit(self.calib_2d or {}, analysis)

    def sync_virtual_settings(
        self,
        ambient_mode: str,
        channel_item: str,
        laser_pwm: Optional[int] = None,
        broadcast: bool = True,
    ):
        amb_changed = (ambient_mode != self.virtual_cfg.ambient_mode)
        self.virtual_cfg.ambient_mode = ambient_mode
        self.virtual_cfg.channel_item = channel_item
        if laser_pwm is not None:
            self.laser_pwm = max(0, min(255, int(laser_pwm)))
            self.virtual_cfg.laser_pwm = self.laser_pwm
            self.laser_pwm_changed.emit(self.laser_pwm)
        if amb_changed and self.hw_mode == "virtual":
            self.invalidate_env_calibration("Đã đổi ánh sáng phòng - cần hiệu chuẩn lại.")
        if broadcast and self.is_connected():
            self._vsync_timer.start()

    def _flush_virtual_sync(self):
        self._vsync_timer.stop()
        self._send_tcp({
            "type": "VIRTUAL_SYNC",
            "ambient_mode": self.virtual_cfg.ambient_mode,
            "channel_item": self.virtual_cfg.channel_item,
            "laser_pwm": self.laser_pwm,
        })

    def turn_off_manual_laser(self, wait_ms: int = 0):
        """Tat Laser da bat tay luc can chinh. wait_ms > 0: cho lenh di xong (dung khi dong app)."""
        if not self.manual_laser_on:
            return
        self.manual_laser_on = False
        retire_thread(self._laser_off_worker)
        self._laser_off_worker = None
        if self.hw_mode != "real" or self.role != "Alice" or not self.com_port or self.com_port.startswith("("):
            return
        w = QuickHwTestWorker(self.com_port, "Alice", None, 0, get_servo_trim(self.calib_2d, "Alice"), self)
        self._laser_off_worker = w
        w.finished_msg.connect(self._on_manual_laser_off)
        w.start()
        if wait_ms > 0:
            w.wait(int(wait_ms))
            retire_thread(w)
            self._laser_off_worker = None

    def _on_manual_laser_off(self, ok: bool, msg: str):
        self.log_emitted.emit(f"[Laser] {'Đã tắt Laser sau khi cân chỉnh.' if ok else msg}")
        if not ok:
            self.error_emitted.emit("Chưa tắt được Laser. Hãy rút nguồn hộp Alice để an toàn cho mắt.")

    def _restore_key_target(self):
        if self._saved_key_target_bits is not None:
            self.key_target_bits = self._saved_key_target_bits
            self._saved_key_target_bits = None

    def _revoke_key(self, reason: str, preserve_resume: bool = False):
        if preserve_resume and self.key_pool:
            self._resume_pool = list(self.key_pool)
        elif not preserve_resume:
            self._resume_pool = []
        self.key_pool = []
        self._fill_origin = False
        self._awaiting_confirm = False
        self._restore_key_target()
        self.key_pool_changed.emit(0, self.key_target_bits)
        self.session_key_bits = []
        self.session_key_fp = ""
        self.key_state_changed.emit(False, 0, "", reason)

    def _drop_key(self, reason: str, keep_pool: bool = False, preserve_resume: bool = False) -> bool:
        """Bo khoa khi mat ket noi, doi vai, doi che do hay tao khoa moi. Im lang neu von chua co khoa.

        keep_pool: giu so bit dang gom do (bam Tao khoa lan nua thi gom tiep, khong lam lai tu dau)."""
        if preserve_resume and self.key_pool:
            self._resume_pool = list(self.key_pool)
        elif not keep_pool:
            self._resume_pool = []
        had = bool(self.session_key_bits or (self.key_pool and not keep_pool))
        if not keep_pool:
            self.key_pool = []
            self._last_batch_added = 0
            self._zero_gain_streak = 0
            self._restore_key_target()
        self._awaiting_confirm = False
        self.session_key_bits = []
        self.session_key_fp = ""
        if had:
            self.key_pool_changed.emit(len(self.key_pool), self.key_target_bits)
            self.key_state_changed.emit(False, 0, "", reason)
        return had

    def _activate_key(self, bits: List[int], reason: str):
        self.session_key_bits = [int(b) for b in bits]
        self.session_key_seq += 1
        self.session_key_fp = key_fingerprint(self.session_key_bits)
        self.key_state_changed.emit(True, len(self.session_key_bits), self.session_key_fp, reason)

    # ------------------------------------------------------------------
    # KET NOI LAN DUY TRI LIEN TUC
    # ------------------------------------------------------------------

    def connect_lan(self, ip: str, port: int, pin: str = ""):
        self.disconnect_lan()
        self.lan_state_changed.emit(
            "listening" if self.role == "Alice" else "connecting",
            f"{ip}:{port}",
        )
        self.log_emitted.emit(
            f"[{self.role}] {'Đang chờ máy Bob' if self.role == 'Alice' else 'Đang kết nối tới Alice'} tại {ip}:{port}..."
        )
        conn_to = 35.0 if self.net_mode == "far" else 25.0
        w = PersistentTcpWorker(self.role, ip, port, self, connect_timeout_s=conn_to, pin=pin)
        self.net = w

        w.listening.connect(self._on_net_listening)
        w.connected.connect(self._on_tcp_connected)
        w.status_note.connect(self.log_emitted)
        w.auth_failed.connect(self._on_peer_wrong_pin)
        w.ping_updated.connect(self.ping_updated)
        w.link_stats_updated.connect(self._on_link_stats)
        w.message_received.connect(self._on_message_received)
        w.error_occurred.connect(self._on_net_error)
        w.disconnected.connect(self._on_net_disconnected)
        w.start()

    def _release_net(self):
        """Buong worker mang da xong viec: nut Noi bam 1 lan la noi lai duoc ngay."""
        old = self.net
        self.net = None
        if old is not None:
            # Ngat tin hieu truoc: tin hieu tre cua ket noi cu khong duoc pha ket noi moi
            self._unhook(old, (
                "listening", "connected", "status_note", "auth_failed", "ping_updated",
                "link_stats_updated", "message_received", "error_occurred", "disconnected",
            ))
            old.stop()
            retire_thread(old)

    def _on_net_listening(self, endpoint: str):
        self.lan_state_changed.emit("listening", endpoint)

    def _after_link_lost(self, reason: str):
        """Don sach moi thu phu thuoc ket noi: phien, tep dang gui, khoa, trang thai kenh."""
        if self.is_busy():
            self._refill_pending = False
            self._clear_bb84_request()
            self._fill_origin = False
            self._restore_key_target()
            self._finish_task(reason)
        for xid, name in list(self._pending_files.items()):
            self.file_event.emit({"kind": "failed", "xfer_id": xid, "filename": name, "error": "Mất kết nối trước khi máy kia nhận xong."})
        self._pending_files.clear()
        self.rtt_ms = 0.0
        self.jitter_ms = 0.0
        self.peer_info = {}
        self.last_channel_status = "IDLE"

    def disconnect_lan(self):
        self._clear_retry()
        self.cancel_active_task()
        self._release_net()
        self._after_link_lost("")
        self.lan_state_changed.emit("offline", "Chưa kết nối LAN")
        self._drop_key("Đã ngắt kết nối nên khóa cũ đã hủy. Nối lại rồi tạo khóa mới nhé.")

    def _on_peer_wrong_pin(self, _times: int):
        msg = "Có máy vừa nhập sai PIN. Trạm vẫn đang chờ, hãy đọc lại 6 số cho Bob."
        self.log_emitted.emit(f"[Mạng] {msg}")
        self.error_emitted.emit(msg)

    def _on_tcp_connected(self, addr: str):
        self.lan_state_changed.emit("connected", addr)
        self.log_emitted.emit(f"[{self.role}] Đã ghép đôi LAN thành công với {addr}!")
        self._send_hello()

    def _on_net_error(self, msg: str):
        log_event("ERR", f"[{self.role}] NET_ERROR: {msg}", level="ERROR")
        self.log_emitted.emit(f"[Mạng] {msg}")
        self._release_net()
        self._after_link_lost("Dừng do lỗi mạng.")
        self.lan_state_changed.emit("offline", "Lỗi kết nối")
        self._drop_key("Mất kết nối nên khóa cũ đã hủy.")
        self.error_emitted.emit(msg)

    def _on_net_disconnected(self):
        self._release_net()
        self._after_link_lost("Kết nối LAN bị ngắt giữa chừng.")
        self.lan_state_changed.emit("offline", "Đã ngắt kết nối LAN")
        self.log_emitted.emit("[Mạng] Kết nối LAN với máy kia đã đóng.")
        self._drop_key("Mất kết nối với máy kia nên khóa cũ đã hủy.")
        self.error_emitted.emit("Đã mất kết nối với máy kia. Nối lại rồi tạo khóa mới nhé.")

    def _send_tcp(self, payload: dict) -> int:
        if not self.is_connected() or self.net is None:
            return 0
        if self._vsync_timer.isActive() and payload.get("type") != "VIRTUAL_SYNC":
            self._flush_virtual_sync()  # may kia phai co dung tinh huong truoc khi nhan goi tiep theo
        nbytes = self.net.send(payload)
        if nbytes > 0:
            self.packet_emitted.emit("-> TX", payload, nbytes)
        return nbytes

    def _send_hello(self):
        self._send_tcp({
            "type": "HELLO",
            "role": self.role,
            "hostname": socket.gethostname(),
            "hw_mode": self.hw_mode,
            "has_calib": bool(self.calib_2d),
            "calib_at": self.calib_2d.get("calibrated_at", "") if self.calib_2d else "",
            "ambient_mode": self.virtual_cfg.ambient_mode,
            "channel_item": self.virtual_cfg.channel_item,
        })

    # ------------------------------------------------------------------
    # DIEU KHIEN PHAN CUNG CHO TAC VU (CALIB / BB84)
    # ------------------------------------------------------------------

    def _stop_hw_worker(self):
        self._hw_ready = False
        if self.hw is not None:
            old = self.hw
            self.hw = None
            self._unhook(old, (
                "board_ready", "alice_angle_done", "alice_laser_done", "bob_dark_done",
                "bob_measure_done", "error_occurred", "lat_armed", "lat_measured", "lat_ramp",
            ))
            old.stop()
            retire_thread(old)

    @staticmethod
    def _unhook(w, names: Tuple[str, ...]):
        for name in names:
            try:
                getattr(w, name).disconnect()
            except (TypeError, AttributeError):  # tin hieu chua noi vao dau
                pass

    def _ensure_hw_started(self, on_ready_cb):
        self._stop_hw_worker()
        self._pending_task_cb = on_ready_cb
        vcfg = self.virtual_cfg if self.hw_mode == "virtual" else None
        if vcfg is None and (not self.com_port or self.com_port.startswith("(")):
            self.error_emitted.emit("Chưa thấy mạch ESP32. Cắm cáp USB-C rồi bấm Quét lại, hoặc chuyển sang Mô phỏng.")
            self._abort_peer("hw")
            self._finish_task("Thiếu cổng COM.")
            return
        trim = get_servo_trim(self.calib_2d, self.role)
        self.hw = HardwareSessionWorker(
            self.com_port,
            self.role,
            virtual_cfg=vcfg,
            servo_trim=trim,
            bob_mirror=get_bob_mirror(self.calib_2d),
            parent=self,
        )
        self.hw.board_ready.connect(self._on_hw_ready)
        self.hw.alice_angle_done.connect(self._on_alice_angle_done)
        self.hw.alice_laser_done.connect(self._on_alice_laser_done)
        self.hw.bob_dark_done.connect(self._on_bob_dark_done)
        self.hw.bob_measure_done.connect(self._on_bob_measure_done)
        self.hw.error_occurred.connect(self._on_hw_error)
        self.hw.lat_armed.connect(self._on_lat_armed)
        self.hw.lat_measured.connect(self._on_lat_measured)
        self.hw.lat_ramp.connect(self._on_lat_ramp)
        self.hw.light_settle_s = int(self.timing.get("laser_on_ms", self.timing["laser_settle_ms"])) / 1000.0
        self.hw.start()

    def _on_hw_ready(self, supports_f1: bool):
        self._hw_ready = True
        mode_txt = "Sa bàn Giả lập Malus" if self.hw_mode == "virtual" else f"ESP32-C3 ({self.com_port}, F1={'CÓ' if supports_f1 else 'CŨ'})"
        self.log_emitted.emit(f"[{self.role}] Phần cứng sẵn sàng: {mode_txt}.")
        cb = self._pending_task_cb
        self._pending_task_cb = None
        if cb is not None:
            cb()

    def _on_hw_error(self, msg: str):
        log_event("ERR", f"[{self.role}] HW_ERROR: {msg}", level="ERROR")
        self.log_emitted.emit(f"[Phần cứng] {msg}")
        self._abort_peer("hw")
        self._fill_origin = False
        self._finish_task("Dừng do lỗi phần cứng.")
        self.error_emitted.emit(msg)

    def _abort_peer(self, reason: str):
        """Bao may kia dung theo, kem ly do, de khong ai phai cho vo han."""
        if self.is_connected():
            self._send_tcp({"type": "TASK_ABORT", "reason": reason})

    def cancel_active_task(self):
        self._fill_origin = False
        self._full_calib_chain = False
        self._full_calib_cb = None
        self._auto_calib_cb = None
        self._last_batch_added = 0
        self._zero_gain_streak = 0
        self._clear_calib_pending()
        if self._active_task == "idle":
            if self._refill_pending or self._bb84_req_pending:
                self._refill_pending = False
                self._clear_bb84_request()
                self._abort_peer("user")
                self._finish_task("Đã dừng gom khóa theo yêu cầu.")
            return
        self._stop_hw_worker()
        self._abort_peer("user")
        self._finish_task("Đã dừng phiên theo yêu cầu.")

    def start_smart_full_calibration(self, on_done_cb=None) -> str:
        """Nut Tu hieu chuan 1 cham: tu xu ly du 6 tinh huong + chong bam trung Alice/Bob + chong spam."""
        if self.is_busy() or self._calib_pending_ack:
            return "busy"

        connected = self.is_connected()

        # Kich ban 6: 2 may da noi LAN nhung lech che do (1 ben Mach that, 1 ben Mo phong)
        if self.mode_mismatch():
            return "mismatch"

        # Kich ban 1: 1 may Mo phong (chua noi LAN)
        if self.hw_mode == "virtual" and not connected:
            self.run_auto_env_calibration(on_done_cb=on_done_cb)
            return "virtual_solo"

        # Kich ban 2: 2 may cung Mo phong (bo qua do tre phan cung, chi quet sang 2D & RTT mang)
        if self.hw_mode == "virtual" and connected:
            if self.role == "Alice":
                self._auto_calib_cb = on_done_cb
                self._begin_alice_calibration()
            else:
                self._calib_pending_ack = True
                self.busy_changed.emit(True, "Đang đồng bộ hiệu chuẩn...")
                self._calib_req_timer.start(3500)
                self._send_tcp({"type": "AUTO_CALIB_REQ"})
            return "virtual_lan"

        # Kich ban 3 & 4: 2 tram cung Mach that (qua Wi-Fi hoac 2 mach cam cung 1 may)
        if self.hw_mode == "real" and connected:
            if self.role == "Alice":
                self._full_calib_chain = True
                self._full_calib_cb = on_done_cb
                self.log_emitted.emit("[Tự hiệu chuẩn] Chặng 1/2: đo độ trễ phần cứng -> Chặng 2/2: đo ánh sáng 2D...")
                self._lat_begin_alice()
            else:
                self._calib_pending_ack = True
                self.busy_changed.emit(True, "Đang đồng bộ hiệu chuẩn...")
                self._calib_req_timer.start(3500)
                self._send_tcp({"type": "AUTO_CALIB_REQ"})
            return "real_lan"

        # Kich ban 5: 1 may chi cam 1 mach ESP32 le (chua noi may kia)
        if self.role == "Bob" and self.com_port and not self.com_port.startswith("("):
            self.log_emitted.emit("[Tự hiệu chuẩn] Đang đo nền tối cảm biến Bob (nối thêm Alice để đo đủ 4 góc & độ trễ).")
            self.run_auto_env_calibration(on_done_cb=on_done_cb)
            return "real_single_bob"

        msg = "Bo Alice đã sẵn sàng! Nối máy Bob (hoặc cắm thêm bo Bob vào cùng máy) để tự hiệu chuẩn ánh sáng & độ trễ."
        self.log_emitted.emit(f"[Tự hiệu chuẩn] {msg}")
        self.error_emitted.emit(msg)
        return "real_single_alice"

    def _clear_calib_step_detail(self):
        """Xoa dong chi tiet hieu chuan sau 1.4s (ham thanh vien nen tu huy an toan neu controller da bi xoa)."""
        if self._active_task == "idle":
            self.calib_step_detail.emit("", -1.0)

    def _finish_task(self, note: str = ""):
        self._clear_retry()
        self._lat_timer.stop()
        self._stall_timer.stop()
        self._net_task = False
        self._active_task = "idle"
        self._pending_task_cb = None
        self._stop_hw_worker()
        self.busy_changed.emit(False, "")
        if note:
            self.log_emitted.emit(note)

    # ------------------------------------------------------------------
    # CHAT 2 CHE DO & TRUYEN TEP AES-256-GCM
    # ------------------------------------------------------------------

    def send_chat(self, text: str, secure: bool) -> bool:
        clean = text.strip()
        if not strip_invisible(clean):
            return False
        if not self.is_connected():
            self.error_emitted.emit("Cần ghép đôi kết nối LAN giữa Alice và Bob trước khi nhắn tin.")
            return False

        ts = datetime.now().strftime("%H:%M:%S")
        if not secure:
            if not self._send_tcp({"type": "CHAT_PLAIN", "sender": self.role, "text": clean, "ts": ts}):
                self.error_emitted.emit("Chưa gửi được tin, kết nối vừa bị ngắt.")
                return False
            self.chat_message.emit({
                "direction": "out",
                "sender": self.role,
                "mode": "plain",
                "text": clean,
                "wire_preview": f'JSON bản rõ: {{"text": "{clean}"}}',
                "ts": ts,
                "ok": True,
            })
            return True

        if not self.session_key_bits:
            self.error_emitted.emit(
                "Chưa có khóa BB84 an toàn (Đèn Xanh)! Hãy chạy phiên tạo khóa BB84 trước khi gửi tin nhắn bảo mật."
            )
            return False

        pkg = encrypt_text_aes_gcm(clean, self.session_key_bits)
        self.lan_fx_event.emit("AES")
        sent = self._send_tcp({
            "type": "CHAT_ENCRYPTED",
            "sender": self.role,
            "key_fp": self.session_key_fp,
            "nonce_hex": pkg["nonce_hex"],
            "ciphertext_hex": pkg["ciphertext_hex"],
            "ts": ts,
        })
        if not sent:
            self.error_emitted.emit("Chưa gửi được tin, kết nối vừa bị ngắt.")
            return False
        ct_short = pkg["ciphertext_hex"][:44] + ("..." if len(pkg["ciphertext_hex"]) > 44 else "")
        self.chat_message.emit({
            "direction": "out",
            "sender": self.role,
            "mode": "secure",
            "text": clean,
            "wire_preview": f"AES-256-GCM (khóa #{self.session_key_fp}): {ct_short}",
            "ts": ts,
            "ok": True,
        })
        self.challenge_event.emit("green_secure_msg")
        return True

    def send_secure_file(self, file_path: str) -> bool:
        if not self.is_connected():
            self.error_emitted.emit("Cần kết nối LAN giữa 2 máy trước khi gửi tệp.")
            return False
        if not self.session_key_bits:
            self.error_emitted.emit("Chưa có khóa BB84 Đèn Xanh! Hãy tạo khóa trước khi mã hóa và gửi tệp.")
            return False
        if not os.path.isfile(file_path):
            self.error_emitted.emit("Không tìm thấy tệp cần gửi.")
            return False
        if os.path.getsize(file_path) > 3 * 1024 * 1024:
            self.error_emitted.emit("Tệp tối đa 3 MB.")
            return False

        try:
            pkg = encrypt_file_aes_gcm(file_path, self.session_key_bits)
        except Exception as e:
            self.error_emitted.emit(f"Lỗi mã hóa tệp: {e}")
            return False

        self._xfer_seq += 1
        xid = self._xfer_seq
        sent = self._send_tcp({
            "type": "ENCRYPTED_FILE",
            "xfer_id": xid,
            "sender": self.role,
            "key_fp": self.session_key_fp,
            "filename": pkg["filename"],
            "size": pkg["size"],
            "nonce_hex": pkg["nonce_hex"],
            "ciphertext_hex": pkg["ciphertext_hex"],
            "sha256_hex": pkg["sha256_hex"],
        })
        if not sent:
            self.error_emitted.emit("Chưa gửi được tệp, kết nối vừa bị ngắt.")
            return False
        self._pending_files[xid] = str(pkg["filename"])
        self.pipeline_step_changed.emit(5, False)
        ct_short = pkg["ciphertext_hex"][:56] + "..."
        self.file_event.emit({
            "kind": "sent",
            "xfer_id": xid,
            "pending": True,  # chi bao "Da gui" khi may kia xac nhan (FILE_ACK)
            "sender": self.role,
            "filename": pkg["filename"],
            "size": pkg["size"],
            "path": file_path,
            "cipher_hex": pkg["ciphertext_hex"],
            "cipher_preview": ct_short,
            "sha_ok": True,
            "key_fp": self.session_key_fp,
        })
        self.log_emitted.emit(
            f"[{self.role}] Đã mã hóa AES-256-GCM, đang gửi tệp '{pkg['filename']}' ({pkg['size']} B). Khóa bí mật KHÔNG truyền qua mạng!"
        )
        self.challenge_event.emit("green_secure_msg")
        return True

    # ------------------------------------------------------------------
    # KHOI CHAY HIEU CHUAN & BB84 (CO THE BAM TU ALICE HOAC BOB)
    # ------------------------------------------------------------------

    def start_quick_calibration(self):
        if not self.is_connected():
            self.error_emitted.emit("Hãy ghép đôi kết nối LAN giữa Alice và Bob trước khi quét hiệu chuẩn.")
            return
        if self.is_busy():
            self.error_emitted.emit("Đang có phiên khác đang chạy.")
            return
        if self.mode_mismatch():
            return

        if self.role == "Bob":
            self.log_emitted.emit("[Bob] Đang gửi yêu cầu Quét hiệu chuẩn 2 trạm sang Alice...")
            self._send_tcp({"type": "CALIB_REQUEST", "i_dark": self.i_dark_session})
            return

        self._begin_alice_calibration()

    def start_bb84_session(
        self,
        n_rounds: int,
        wait_ms: int,
        n_samples: int,
        t_q: float,
        t_l: float,
        condition_tag: str = "lan_demo",
        fill: bool = True,
        resume_pool: bool = False,
        key_target_override: Optional[int] = None,
        _auto: bool = False,
    ):
        if not self.is_connected():
            self.error_emitted.emit("Hãy ghép đôi kết nối LAN giữa Alice và Bob trước khi tạo khóa BB84.")
            return
        if self.is_busy():
            self.error_emitted.emit("Đang có phiên khác đang chạy.")
            return
        if self.mode_mismatch():
            return
        if key_target_override is not None:
            if self._saved_key_target_bits is None:
                self._saved_key_target_bits = self.key_target_bits
            self.key_target_bits = max(1, min(512, int(key_target_override)))
        # Lan dau cua 1 dot gom khoa: bo khoa cu + kho bit cu o CA 2 may de khong bao mo khoa som
        use_resume = bool(resume_pool and self._resume_pool and not _auto)
        new_key = bool(fill) and not _auto and not use_resume
        if not _auto:
            self._fill_origin = bool(fill)
            self._fill_count = 0
            self._fill_args = dict(
                n_rounds=int(n_rounds), wait_ms=int(wait_ms), n_samples=int(n_samples),
                t_q=float(t_q), t_l=float(t_l), condition_tag=condition_tag,
                key_target_override=key_target_override,
            )
        else:
            self._fill_count += 1

        self.n_rounds = int(n_rounds)
        self.wait_ms = int(wait_ms)
        self.n_samples = int(n_samples)
        self.t_q = float(t_q)
        self.t_l = float(t_l)
        self.condition_tag = condition_tag

        if self.role == "Bob":
            self.log_emitted.emit(f"[Bob] Gửi yêu cầu khởi chạy phiên BB84 ({self.n_rounds} lượt) sang Alice...")
            self._bb84_req_pending = True
            self.busy_changed.emit(True, "Đang chờ Alice...")
            self._bb84_req_timer.start(6000)
            req = {
                "type": "BB84_REQUEST",
                "new_key": new_key,
                "fill": self._fill_origin,
                "resume_pool": use_resume,
                "n_rounds": self.n_rounds,
                "wait_ms": self.wait_ms,
                "t_q": self.t_q,
                "t_l": self.t_l,
                "condition_tag": self.condition_tag,
            }
            if key_target_override is not None:
                req["key_target"] = self.key_target_bits
            self._send_tcp(req)
            return

        self._begin_alice_bb84(new_key=new_key, gather=self._fill_origin, resume_pool=use_resume)

    def _alice_resolved_angle_map(self) -> Dict[Tuple[str, int], int]:
        amap = dict(ALICE_ANGLE_MAP)
        if self.calib_2d and self.calib_2d.get("alice_angle_map"):
            for k, v in self.calib_2d["alice_angle_map"].items():
                bk, bit_k = k.split(",")
                amap[(bk, int(bit_k))] = int(v)
        return amap

    def _begin_alice_calibration(self):
        self._reset_run_buffers()
        self._active_task = "calib"
        self._begin_net_task()
        self.busy_changed.emit(True, "Hiệu chuẩn nhanh 2 trạm")
        self.pipeline_step_changed.emit(0, False)

        amap = self._alice_resolved_angle_map()
        base_pairs = [
            (amap[("+", 0)], 0),
            (amap[("+", 1)], 0),
            (amap[("x", 0)], 45),
            (amap[("x", 1)], 45),
        ]
        self._calib_pairs = base_pairs * (3 if self.hw_mode == "real" else 2)
        self._calib_wait_ms = max(320 if self.hw_mode == "real" else 250, self.wait_ms)
        self._calib_map_sent = {f"{k[0]},{k[1]}": v for k, v in amap.items()}
        self._session_laser_pwm = self.laser_pwm
        self.progress_changed.emit(0, len(self._calib_pairs), "Đang chuẩn bị phần cứng hiệu chuẩn...")

        def _send_init():
            if self.hw and self.hw.supports_laser_pwm:
                self.hw.enqueue_alice_laser(-1, self.laser_pwm)
            self.laser_pwm_changed.emit(self.laser_pwm)
            self.log_emitted.emit(
                f"[Alice] Quét hiệu chuẩn nhanh {len(self._calib_pairs)} bước (0°/45° sáng-tối, PWM={self.laser_pwm})..."
            )
            self._send_tcp({
                "type": "CALIB_INIT",
                "pairs": [[a, b] for a, b in self._calib_pairs],
                "wait_ms": self._calib_wait_ms,
                "alice_angle_map": self._calib_map_sent,
                "laser_pwm": self.laser_pwm,
            })

        self._ensure_hw_started(_send_init)

    def _begin_alice_bb84(self, new_key: bool = False, gather: bool = False, resume_pool: bool = False):
        self._reset_run_buffers()
        self._active_task = "bb84"
        self._session_fill = bool(gather)
        did_resume = bool(resume_pool and self._resume_pool)
        if did_resume:
            self.key_pool = list(self._resume_pool)
            self._resume_pool = []
            self._last_batch_added = 0
            self._zero_gain_streak = 0
            new_key = False
            self.key_pool_changed.emit(len(self.key_pool), self.key_target_bits)
        elif new_key:
            self._resume_pool = []
            self._last_batch_added = 0
            self._zero_gain_streak = 0
            self._drop_key("Đang tạo khóa mới, khóa cũ đã bỏ.", keep_pool=True)
        self._begin_net_task()
        self.busy_changed.emit(True, f"Tạo khóa BB84 ({self.n_rounds} lượt)")
        self.pipeline_step_changed.emit(0, False)
        self.progress_changed.emit(0, self.n_rounds, "Đang chuẩn bị phần cứng...")

        amap = self._alice_resolved_angle_map()
        self.alice_bits = [random.randint(0, 1) for _ in range(self.n_rounds)]
        self.alice_bases = [random.choice(["+", "x"]) for _ in range(self.n_rounds)]
        self.alice_angles = [amap[(b, v)] for b, v in zip(self.alice_bases, self.alice_bits)]

        def _send_init():
            self.last_batch_tx_count = 0
            use_batch = self.can_use_virtual_batch()
            self._session_batch_mode = use_batch
            self._session_batch_size = max(4, min(20, int(self.virtual_batch_size)))
            use_diff = bool(
                (not use_batch)
                and self.per_round_dark_diff
                and self.hw is not None
                and self.hw.supports_laser_pwm
            )
            self._session_dark_diff = use_diff
            self._session_laser_pwm = self.laser_pwm
            if (not use_diff) and self.hw is not None and self.hw.supports_laser_pwm:
                # Bat Laser ngay truoc luot 0 vi phien hieu chuan truoc do gui STOP\n da tat tia
                self.hw.enqueue_alice_laser(-1, self.laser_pwm, settle_s=0.20)
                self.laser_pwm_changed.emit(self.laser_pwm)
            mode_note = f" | Gộp lô ảo {self._session_batch_size}/gói" if use_batch else f" | Trừ hao mạng +{self.compute_effective_net_margin_ms()}ms"
            self.log_emitted.emit(
                f"[Alice] Khởi chạy BB84 {self.n_rounds} lượt | Q <= {self.t_q:.0f}%, L >= {self.t_l * 100:.0f}% | PWM={self.laser_pwm}{mode_note}..."
            )
            self._session_sid = f"{random.getrandbits(48):012x}"
            init_msg = {
                "type": "SESSION_INIT",
                "sid": self._session_sid,
                "n_rounds": self.n_rounds,
                "wait_ms": self.wait_ms,
                "t_q": self.t_q,
                "t_l": self.t_l,
                "t_block_l": self.t_block_l,
                "t_block_ratio": self.t_block_ratio,
                "condition_tag": self.condition_tag,
                "alice_hw_mode": self.hw_mode,
                "laser_pwm": self.laser_pwm,
                "per_round_dark_diff": use_diff,
                "batch_mode": use_batch,
                "batch_size": self._session_batch_size,
                "new_key": bool(new_key),
                "fill": bool(gather),
                "resume_pool": bool(did_resume),
            }
            self.lan_fx_event.emit("BASE")
            self._send_tcp(init_msg)
            self._arm_retry(init_msg, "SESSION_INIT")

        self._ensure_hw_started(_send_init)

    # ------------------------------------------------------------------
    # XU LY GOI TIN DEN
    # ------------------------------------------------------------------

    def _save_calib(self, calib: dict):
        save_calib_2d(calib)

    def _adopt_timing(self, calib: dict):
        """Giu so do tre cua may nay neu bang hieu chuan tu may kia khong co."""
        remote = calib.get("timing")
        if isinstance(remote, dict) and remote.get("source", "default") != "default":
            self.timing = clamp_timing(remote)
            self.wait_ms = int(self.timing["wait_ms"])
            self.timing_changed.emit(dict(self.timing))
        elif self.timing["source"] != "default":
            calib["timing"] = dict(self.timing)

    def _on_message_received(self, msg: dict, nbytes: int):
        """Vo an toan: goi la hoac thieu truong chi bi bo qua, khong bao gio lam sap app."""
        try:
            if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
                self.log_emitted.emit("[Mạng] Bỏ qua gói tin lạ.")
                return
            self._dispatch_message(msg, nbytes)
            if msg["type"] not in ("CHAT_PLAIN", "CHAT_ENCRYPTED", "CHAT_NACK", "VIRTUAL_SYNC", "HELLO", "ENCRYPTED_FILE", "FILE_ACK"):
                self._kick_stall_timer()
        except Exception as exc:  # noqa: BLE001 - chan moi loi tu goi mang
            kind = msg.get("type", "?") if isinstance(msg, dict) else "?"
            self.log_emitted.emit(f"[Mạng] Bỏ qua gói {kind} bị lỗi: {type(exc).__name__}")

    def _dispatch_message(self, msg: dict, nbytes: int):
        self.packet_emitted.emit("<- RX", msg, nbytes)
        mtype = msg.get("type")

        if mtype == "HELLO":
            self.peer_info = {
                "role": msg.get("role", ""),
                "hostname": msg.get("hostname", "Peer"),
                "hw_mode": msg.get("hw_mode", "virtual"),
                "has_calib": bool(msg.get("has_calib")),
                "calib_at": msg.get("calib_at", ""),
            }
            self.peer_info_updated.emit(self.peer_info)
            self.log_emitted.emit(
                f"[Ghép đôi] Máy kia: {self.peer_info['role']} ({self.peer_info['hostname']}) · "
                f"{'Phần cứng thật' if self.peer_info['hw_mode'] == 'real' else 'Chế độ Giả lập'}."
            )
            # Neu Alice co calib_2d ma Bob chua co (hoac nguoc lai), dong bo luon
            if self.calib_2d and not self.peer_info["has_calib"]:
                self._send_tcp({"type": "CALIB_SYNC", "calib_2d": self.calib_2d})
            return

        if mtype == "CALIB_SYNC":
            new_cal = msg.get("calib_2d")
            if isinstance(new_cal, dict):
                self._adopt_timing(new_cal)
                if self.hw_mode == "real":
                    save_calib_2d(new_cal)
                self.calib_2d = new_cal
                if not self.dark_measured and "i_dark_cal" in new_cal:
                    self.i_dark_session = float(new_cal["i_dark_cal"])
                dark_sd = float(new_cal.get("dark_sd_cal", self.dark_sd))
                adaptive = compute_adaptive_thresholds(self.i_dark_session, dark_sd, new_cal)
                self.apply_calibrated_thresholds(adaptive, mark_calibrated=True)
                analysis = analyze_environment(self.i_dark_session, dark_sd, self.calib_2d)
                self.calib_updated.emit(self.calib_2d, analysis)
                self.log_emitted.emit("[Hiệu chuẩn] Đã đồng bộ bảng hiệu chuẩn môi trường từ máy kia.")
            return

        if mtype == "VIRTUAL_SYNC":
            self.virtual_cfg.ambient_mode = str(msg.get("ambient_mode", self.virtual_cfg.ambient_mode))
            self.virtual_cfg.channel_item = str(msg.get("channel_item", self.virtual_cfg.channel_item))
            if "laser_pwm" in msg:
                self.laser_pwm = max(0, min(255, int(msg["laser_pwm"])))
                self.virtual_cfg.laser_pwm = self.laser_pwm
                self.laser_pwm_changed.emit(self.laser_pwm)
            return

        if mtype == "TASK_ABORT":
            self._clear_calib_pending()
            was_busy = self.is_busy()
            self._refill_pending = False
            self._clear_bb84_request()
            self._fill_origin = False
            if was_busy:
                reason = str(msg.get("reason", ""))
                self._finish_task("[Mạng] Máy kia đã dừng phiên hiện tại.")
                if reason != "user":
                    note = {
                        "hw": "Mạch ESP32 bên máy kia gặp lỗi nên đã dừng phiên. Kiểm tra cáp USB-C của máy kia nhé.",
                        "mode": "Hai máy đang lệch chế độ (1 bên Mạch thật, 1 bên Mô phỏng) - hãy chọn cùng chế độ ở Bước 1!",
                        "few_bits": "Số bit trùng cơ sở quá ít để kiểm tra kênh, hãy tăng số tia rồi chạy lại.",
                        "timeout": "Máy kia chờ quá lâu nên đã dừng phiên. Bấm chạy lại nhé.",
                    }.get(reason, "Máy kia đã dừng phiên.")
                    self.error_emitted.emit(note)
            return

        if mtype == "CHAT_NACK":
            # May kia khong mo duoc tin mat: 2 ben dang giu khoa khac nhau
            self.chat_message.emit({
                "direction": "note",
                "text": "Máy kia không mở được tin vừa rồi vì 2 bên lệch khóa. Hãy tạo khóa lại.",
            })
            self._drop_key("Khóa 2 máy không khớp nên đã hủy.")
            return

        if mtype == "CHAT_PLAIN":
            txt = str(msg.get("text", ""))
            sender = str(msg.get("sender", "Peer"))
            ts = str(msg.get("ts", datetime.now().strftime("%H:%M:%S")))
            self.chat_message.emit({
                "direction": "in",
                "sender": sender,
                "mode": "plain",
                "text": txt,
                "wire_preview": f'JSON bản rõ: {{"text": "{txt}"}}',
                "ts": ts,
                "ok": True,
            })
            return

        if mtype == "CHAT_ENCRYPTED":
            sender = str(msg.get("sender", "Peer"))
            ts = str(msg.get("ts", datetime.now().strftime("%H:%M:%S")))
            ct_hex = str(msg.get("ciphertext_hex", ""))
            nonce_hex = str(msg.get("nonce_hex", ""))
            ct_short = ct_hex[:44] + ("..." if len(ct_hex) > 44 else "")
            if not self.session_key_bits:
                self.chat_message.emit({
                    "direction": "in",
                    "sender": sender,
                    "mode": "secure",
                    "text": "[Không giải mã được - máy này chưa có khóa BB84 hợp lệ]",
                    "wire_preview": f"AES-256-GCM: {ct_short}",
                    "ts": ts,
                    "ok": False,
                })
                self._send_tcp({"type": "CHAT_NACK"})
                return
            try:
                plain = decrypt_text_aes_gcm(ct_hex, nonce_hex, self.session_key_bits)
                self.chat_message.emit({
                    "direction": "in",
                    "sender": sender,
                    "mode": "secure",
                    "text": plain,
                    "wire_preview": f"AES-256-GCM (đã xác thực GCM): {ct_short}",
                    "ts": ts,
                    "ok": True,
                })
                self.challenge_event.emit("green_secure_msg")
            except Exception as e:
                self.chat_message.emit({
                    "direction": "in",
                    "sender": sender,
                    "mode": "secure",
                    "text": "[Không mở được tin - sai khóa hoặc gói tin đã bị sửa]",
                    "wire_preview": f"AES-256-GCM: {ct_short}",
                    "ts": ts,
                    "ok": False,
                })
                self.log_emitted.emit(f"[{self.role}] Từ chối giải mã AES-GCM: {type(e).__name__}")
                self._send_tcp({"type": "CHAT_NACK"})
            return

        if mtype == "ENCRYPTED_FILE":
            self._on_encrypted_file_received(msg)
            return

        if mtype == "FILE_ACK":
            ok = bool(msg.get("sha256_match"))
            self.log_emitted.emit(
                f"[{self.role}] Máy kia xác nhận đã giải mã tệp (SHA-256 {'KHỚP 100%' if ok else 'LỆCH'})."
            )
            xid = msg.get("xfer_id")
            if not isinstance(xid, int) or xid not in self._pending_files:
                xid = next(iter(self._pending_files), None)  # may kia ban cu khong gui kem so thu tu
            if xid is not None:
                name = self._pending_files.pop(xid)
                self.file_event.emit({
                    "kind": "delivered" if ok else "failed",
                    "xfer_id": xid,
                    "filename": name,
                    "error": "" if ok else "Máy kia không mở được tệp (lệch khóa).",
                })
            return

        if self._dispatch_latency(mtype, msg):
            return

        # --- CALIBRATION ---
        if self.role == "Alice" and mtype == "CALIB_REQUEST":
            if not self.is_busy():
                self._begin_alice_calibration()
            return
        if self.role == "Bob" and mtype == "CALIB_INIT":
            self._clear_calib_pending()
            self._bob_on_calib_init(msg)
            return
        if self.role == "Alice" and mtype == "CALIB_READY":
            if self.hw and self.hw.supports_laser_pwm:
                self._laser_phase = "calib_dark"
                self.laser_pwm_changed.emit(0)
                self.calib_step_detail.emit("Chặng 2/2 · Tắt Laser đo nền tối...", 0.08)
                self.hw.enqueue_alice_laser(0, 0, settle_s=0.30)
            else:
                self._alice_start_calib_step(0)
            return
        if self.role == "Bob" and mtype == "CALIB_DARK":
            if self._active_task == "calib" and self.hw:
                off_ms = int(self.timing.get("laser_off_ms", self.timing["laser_settle_ms"]))
                wait = max(550, self._calib_wait_ms, off_ms)
                self.calib_step_detail.emit("Chặng 2/2 · Đang đo nền tối (Laser tắt)...", 0.08)
                self.hw.enqueue_bob_move_and_dark(0, 0, wait, n_samples=15)
            return
        if self.role == "Alice" and mtype == "CALIB_DARK_ACK":
            if self._active_task == "calib" and self.hw:
                self.i_dark_session = float(msg.get("adc_dark", self.i_dark_session))
                self.dark_sd = float(msg.get("dark_sd", self.dark_sd))
                self.calib_step_detail.emit(
                    f"Chặng 2/2 · Nền tối: {int(self.i_dark_session)} ADC (SD ±{self.dark_sd:.1f})",
                    0.12,
                )
                on_ms = int(self.timing.get("laser_on_ms", self.timing["laser_settle_ms"]))
                self._laser_phase = "calib_light"
                self.laser_pwm_changed.emit(self._session_laser_pwm)
                self.hw.enqueue_alice_laser(
                    0, self._session_laser_pwm, settle_s=max(0.25, on_ms / 1000.0)
                )
            return
        if self.role == "Bob" and mtype == "CALIB_STEP":
            self._bob_on_calib_step(int(msg["step"]), int(msg["alice_angle"]), int(msg["bob_angle"]))
            return
        if self.role == "Alice" and mtype == "CALIB_ACK":
            step_idx = int(msg["step"])
            self.calib_step_detail.emit(
                f"Hiệu chuẩn {step_idx + 1}/{len(self._calib_pairs)}: {self._calib_pairs[step_idx][0]}°/{self._calib_pairs[step_idx][1]}° -> {msg.get('adc', 0)} ADC",
                (step_idx + 1) / max(1, len(self._calib_pairs)),
            )
            self.progress_changed.emit(step_idx + 1, len(self._calib_pairs), f"Hiệu chuẩn bước {step_idx + 1}/{len(self._calib_pairs)}")
            self._alice_start_calib_step(step_idx + 1)
            return
        if self.role == "Alice" and mtype == "CALIB_DONE":
            self._alice_on_calib_done(msg)
            return

        # --- BB84 ---
        if self.role == "Alice" and mtype == "BB84_REQUEST":
            if not self.is_busy():
                self.n_rounds = int(msg.get("n_rounds", self.n_rounds))
                self.wait_ms = int(msg.get("wait_ms", self.wait_ms))
                self.t_q = float(msg.get("t_q", self.t_q))
                self.t_l = float(msg.get("t_l", self.t_l))
                self.condition_tag = str(msg.get("condition_tag", self.condition_tag))
                if "key_target" in msg:
                    if self._saved_key_target_bits is None:
                        self._saved_key_target_bits = self.key_target_bits
                    self.key_target_bits = max(1, min(512, int(msg["key_target"])))
                if self.mode_mismatch():
                    self._abort_peer("mode")
                    return
                self._begin_alice_bb84(
                    new_key=bool(msg.get("new_key", False)),
                    gather=bool(msg.get("fill", False)),
                    resume_pool=bool(msg.get("resume_pool", False)),
                )
            return
        if self.role == "Bob" and mtype == "SESSION_INIT":
            sid = str(msg.get("sid", ""))
            if sid and self._active_task == "bb84" and sid == self._session_sid:
                # Alice gui lai vi mach that mo cham: khong mo lai tu dau
                if self._hw_ready and not self.bob_bits:
                    self._send_tcp({"type": "SESSION_READY", "n_rounds": self.n_rounds, "i_dark": self.i_dark_session})
                return
            self._bob_on_session_init(msg)
            return
        if self.role == "Alice" and mtype == "SESSION_READY":
            self._clear_retry()
            if self._rounds_started:
                return
            self._rounds_started = True
            if self._session_batch_mode and self.can_use_virtual_batch():
                self._alice_send_next_batch(0)
            else:
                self._session_batch_mode = False
                self._alice_start_next_round(0)
            return
        if self.role == "Bob" and mtype == "ROUND_BATCH":
            self._bob_on_round_batch(msg)
            return
        if self.role == "Alice" and mtype == "ROUND_BATCH_ACK":
            self._alice_on_round_batch_ack(msg)
            return
        if self.role == "Bob" and mtype == "ROUND_READY":
            sim_a = msg.get("_sim_alice_angle")
            self._bob_on_round_ready(
                int(msg["round"]),
                int(sim_a) if sim_a is not None else None,
                dark_first=bool(msg.get("dark_first", False)),
            )
            return
        if self.role == "Alice" and mtype == "ROUND_DARK_ACK":
            self._alice_on_round_dark_ack(int(msg["round"]))
            return
        if self.role == "Bob" and mtype == "ROUND_LIGHT_READY":
            self._bob_on_round_light_ready(int(msg["round"]), int(msg.get("laser_pwm", self._session_laser_pwm)))
            return
        if self.role == "Alice" and mtype == "ROUND_ACK":
            r_idx = int(msg["round"])
            self.progress_changed.emit(r_idx + 1, self.n_rounds, f"Đo BB84 lượt {r_idx + 1}/{self.n_rounds}")
            self._alice_start_next_round(r_idx + 1)
            return
        if self.role == "Alice" and mtype == "BASES":
            self._alice_on_bob_bases(msg)
            return
        if self.role == "Bob" and mtype == "SIFT_AND_SAMPLE":
            self._bob_on_sift_and_sample(msg)
            return
        if self.role == "Alice" and mtype == "CHANNEL_CHECK":
            self._alice_on_channel_check(msg)
            return
        if self.role == "Bob" and mtype == "PARITY_BLOCKS":
            self._bob_on_parity_blocks(msg)
            return
        if self.role == "Alice" and mtype == "PARITY_ASK":
            self._alice_on_parity_ask(msg)
            return
        if self.role == "Bob" and mtype == "PARITY_ANS":
            self._bob_on_parity_ans(msg)
            return
        if self.role == "Alice" and mtype == "PARITY_NEXT":
            self._alice_send_parity_blocks(int(msg["pass_num"]))
            return
        if self.role == "Alice" and mtype == "PARITY_DONE":
            self._alice_on_parity_done(msg)
            return
        if self.role == "Bob" and mtype == "KEY_CONFIRM":
            self._bob_on_key_confirm(msg)
            return

    # ------------------------------------------------------------------
    # CALIBRATION FLOW
    # ------------------------------------------------------------------

    def _servo_extra_ms(self, prev_angle: int, target_angle: int) -> int:
        if self.hw_mode != "real":
            return 0
        if self.role == "Bob":
            mirror = get_bob_mirror(self.calib_2d)
            trim = get_servo_trim(self.calib_2d, "Bob")
            delta = abs(bob_physical_angle(target_angle, trim, mirror) - bob_physical_angle(prev_angle, trim, mirror))
        else:
            delta = abs(int(target_angle) - int(prev_angle))
        return servo_move_extra_ms(
            delta,
            supports_v2=bool(getattr(self.hw, "supports_v2", True)),
            timing_measured=(self.timing.get("source") == "measured"),
        )

    def _alice_start_calib_step(self, step_idx: int):
        if step_idx >= len(self._calib_pairs):
            self.log_emitted.emit(f"[Alice] Đã quét xong {len(self._calib_pairs)} bước, chờ Bob tính bảng hiệu chuẩn...")
            return
        if step_idx == 0:
            self.pipeline_step_changed.emit(1, False)
        a_ang, _ = self._calib_pairs[step_idx]
        extra = self._servo_extra_ms(self._last_alice_angle, a_ang)
        self._last_alice_angle = int(a_ang)
        self.angle_updated.emit("Alice", a_ang)
        if self.hw:
            self.hw.enqueue_alice_angle(step_idx, a_ang, settle_s=(int(self.timing["alice_settle_ms"]) + extra) / 1000.0)

    def _bob_on_calib_init(self, msg: dict):
        self._clear_bb84_request()
        self._refill_pending = False
        self._reset_run_buffers()
        self._active_task = "calib"
        self._begin_net_task()
        self.busy_changed.emit(True, "Hiệu chuẩn nhanh 2 trạm")
        self._calib_pairs = [(int(a), int(b)) for a, b in msg["pairs"]]
        self._calib_wait_ms = int(msg.get("wait_ms", DEFAULT_WAIT_MS))
        self._calib_map_sent = dict(msg.get("alice_angle_map") or {})
        self._session_laser_pwm = int(msg.get("laser_pwm", self.laser_pwm))
        self.laser_pwm_changed.emit(self._session_laser_pwm)
        self.progress_changed.emit(0, len(self._calib_pairs), "Đang mở cảm biến Bob...")

        def _ready():
            self.log_emitted.emit(
                f"[Bob] Bắt đầu quét {len(self._calib_pairs)} bước hiệu chuẩn (I_dark = {self.i_dark_session:.1f})..."
            )
            self._send_tcp({"type": "CALIB_READY", "i_dark": self.i_dark_session})

        self._ensure_hw_started(_ready)

    def _bob_on_calib_step(self, step_idx: int, a_ang: int, b_ang: int):
        if step_idx == 0:
            self.pipeline_step_changed.emit(1, False)
        extra = self._servo_extra_ms(self._last_bob_angle, b_ang)
        self._last_bob_angle = int(b_ang)
        self.angle_updated.emit("Bob", b_ang)
        if self.hw:
            sim_a = a_ang if self.hw_mode == "virtual" else None
            calib_samples = max(7, self.n_samples) if self.hw_mode == "real" else self.n_samples
            self.hw.enqueue_bob_measure(step_idx, b_ang, self._calib_wait_ms + extra, n_samples=calib_samples, sim_alice_angle=sim_a)

    def _alice_on_calib_done(self, msg: dict):
        new_calib = msg.get("calib_2d")
        if isinstance(new_calib, dict):
            self._adopt_timing(new_calib)
            per_bob = new_calib.get("per_bob_angle") or {}
            log_event(
                "CAL",
                f"[{self.role}] CALIB_DONE i_dark={new_calib.get('i_dark_cal')} sd={new_calib.get('dark_sd_cal')} "
                f"per_bob={ {k: {fk: v.get(fk) for fk in ('col_span_net','i_ref_net','leakage_pct')} for k, v in per_bob.items() if isinstance(v, dict)} } "
                f"timing={self.timing}",
            )
            if self.hw_mode == "real":
                save_calib_2d(new_calib)
            self.calib_2d = new_calib
            self.i_dark_session = float(new_calib.get("i_dark_cal", self.i_dark_session))
            dark_sd = float(new_calib.get("dark_sd_cal", self.dark_sd))
            adaptive = compute_adaptive_thresholds(self.i_dark_session, dark_sd, self.calib_2d)
            self.apply_calibrated_thresholds(adaptive, mark_calibrated=True)
            analysis = analyze_environment(self.i_dark_session, dark_sd, self.calib_2d)
            self.calib_updated.emit(self.calib_2d, analysis)
        self.pipeline_step_changed.emit(5, False)
        if self.env_calibrated:
            span = float(self.env_calib_info.get("span_min", 0.0))
            self.calib_step_detail.emit(
                f"Xong: Nền {self.i_dark_session:.0f} (SD ±{self.dark_sd:.1f}) · Chênh {span:.0f} · Lỗi <= {self.t_q:.0f}% · Sáng >= {self.t_l * 100:.0f}%",
                1.0,
            )
            QTimer.singleShot(3000, self._clear_calib_step_detail)
        cb = self._auto_calib_cb
        self._auto_calib_cb = None
        self._finish_task("[Alice] Hoàn tất hiệu chuẩn đồng bộ 2 trạm!")
        if cb is not None:
            cb()

    # ------------------------------------------------------------------
    # BB84 HARDWARE / VIRTUAL FLOW (HO TRO TAT/BAT LASER DOC ADC_dark -> ADC_light)
    # ------------------------------------------------------------------

    def _alice_start_next_round(self, r_idx: int):
        if r_idx >= self.n_rounds:
            if self.hw and self.hw.supports_laser_pwm:
                self._laser_phase = "idle"
                self.hw.enqueue_alice_laser(-1, self._session_laser_pwm)
            self.laser_pwm_changed.emit(self._session_laser_pwm)
            self.log_emitted.emit("[Alice] Đã phát xong toàn bộ các lượt ánh sáng. Chờ Bob gửi cơ sở để Sifting...")
            return
        if r_idx == 0:
            self.pipeline_step_changed.emit(1, False)
        ang = self.alice_angles[r_idx]
        same_angle = r_idx > 0 and int(ang) == int(self._last_alice_angle)
        extra = 0 if same_angle else self._servo_extra_ms(self._last_alice_angle, ang)
        self._last_alice_angle = int(ang)
        self.angle_updated.emit("Alice", ang)
        if self.hw:
            if same_angle:
                settle_s = 0.02
            elif self.hw_mode == "real" and not self._session_dark_diff:
                settle_s = min(0.12, (int(self.timing["alice_settle_ms"]) + extra) / 1000.0)
            else:
                settle_s = (int(self.timing["alice_settle_ms"]) + extra) / 1000.0
            self.hw.enqueue_alice_angle(r_idx, ang, settle_s=settle_s)

    def _on_alice_angle_done(self, r_idx: int):
        if r_idx < 0:
            return
        if self._active_task == "latency":
            cb, self._lat_angle_cb = self._lat_angle_cb, None
            if cb is not None:
                cb()
            return
        if self._active_task == "calib":
            a_ang, b_ang = self._calib_pairs[r_idx]
            self._send_tcp({"type": "CALIB_STEP", "step": r_idx, "alice_angle": a_ang, "bob_angle": b_ang})
            return
        if self._session_dark_diff and self.hw and self.hw.supports_laser_pwm:
            self._laser_phase = "off_for_dark"
            self.laser_pwm_changed.emit(0)
            self.hw.enqueue_alice_laser(r_idx, 0)
            return
        self.laser_pwm_changed.emit(self._session_laser_pwm)
        payload: Dict[str, object] = {"type": "ROUND_READY", "round": r_idx, "dark_first": False}
        if self.hw_mode == "virtual" and self.peer_info.get("hw_mode") == "virtual":
            payload["_sim_alice_angle"] = self.alice_angles[r_idx]
        self._send_tcp(payload)

    def _on_alice_laser_done(self, r_idx: int, pwm: int):
        if r_idx < 0:
            return
        if self._active_task == "latency":
            cb, self._lat_laser_cb = self._lat_laser_cb, None
            if cb is not None:
                cb()
            return
        if self._laser_phase == "calib_dark":
            self._laser_phase = "idle"
            self._send_tcp({"type": "CALIB_DARK"})
        elif self._laser_phase == "calib_light":
            self._laser_phase = "idle"
            self._alice_start_calib_step(0)
        elif self._laser_phase == "off_for_dark":
            self._laser_phase = "idle"
            payload: Dict[str, object] = {"type": "ROUND_READY", "round": r_idx, "dark_first": True}
            if self.hw_mode == "virtual" and self.peer_info.get("hw_mode") == "virtual":
                payload["_sim_alice_angle"] = self.alice_angles[r_idx]
            self._send_tcp(payload)
        elif self._laser_phase == "on_for_light":
            self._laser_phase = "idle"
            self._send_tcp({"type": "ROUND_LIGHT_READY", "round": r_idx, "laser_pwm": pwm})

    def _alice_on_round_dark_ack(self, r_idx: int):
        self._laser_phase = "on_for_light"
        self.laser_pwm_changed.emit(self._session_laser_pwm)
        if self.hw:
            self.hw.enqueue_alice_laser(r_idx, self._session_laser_pwm)

    def _bob_on_session_init(self, msg: dict):
        self._clear_bb84_request()
        self._refill_pending = False
        self._reset_run_buffers()
        self._active_task = "bb84"
        self._session_fill = bool(msg.get("fill", False))
        if bool(msg.get("resume_pool", False)) and self._resume_pool:
            self.key_pool = list(self._resume_pool)
            self._resume_pool = []
            self.key_pool_changed.emit(len(self.key_pool), self.key_target_bits)
        elif bool(msg.get("new_key", False)):
            self._resume_pool = []
            self._drop_key("Đang tạo khóa mới, khóa cũ đã bỏ.", keep_pool=True)
        self._begin_net_task()
        self._session_sid = str(msg.get("sid", ""))
        self.n_rounds = int(msg["n_rounds"])
        self.wait_ms = int(msg["wait_ms"])
        self.t_q = float(msg["t_q"])
        self.t_l = float(msg["t_l"])
        self.t_block_l = float(msg.get("t_block_l", DEFAULT_T_BLOCK))
        self.t_block_ratio = float(msg.get("t_block_ratio", DEFAULT_T_BLOCK_RATIO))
        self.condition_tag = str(msg.get("condition_tag", "lan_demo"))
        self._session_laser_pwm = int(msg.get("laser_pwm", self.laser_pwm))
        self._session_dark_diff = bool(msg.get("per_round_dark_diff", False))
        self._session_batch_mode = bool(
            msg.get("batch_mode", False)
            and self.hw_mode == "virtual"
            and self.peer_info.get("hw_mode") == "virtual"
        )
        self._session_batch_size = max(4, min(20, int(msg.get("batch_size", 10))))
        self.busy_changed.emit(True, f"Đo BB84 ({self.n_rounds} lượt)")
        self.pipeline_step_changed.emit(0, False)
        self.progress_changed.emit(0, self.n_rounds, "Đang mở cảm biến Bob...")

        self.bob_bases = [random.choice(["+", "x"]) for _ in range(self.n_rounds)]
        self.bob_angles = [BOB_ANGLE_MAP[b] for b in self.bob_bases]

        def _ready():
            diff_txt = " | Trừ nền mỗi lượt (GPIO3 S8050)" if self._session_dark_diff else ""
            self.log_emitted.emit(
                f"[Bob] Sẵn sàng đo {self.n_rounds} lượt | I_dark = {self.i_dark_session:.1f} | Mẫu = {self.n_samples}{diff_txt}"
            )
            self._send_tcp({"type": "SESSION_READY", "n_rounds": self.n_rounds, "i_dark": self.i_dark_session})

        self._ensure_hw_started(_ready)

    def _bob_on_round_ready(self, r_idx: int, sim_alice_angle: Optional[int], dark_first: bool = False):
        if r_idx == 0:
            self.pipeline_step_changed.emit(1, False)
        ang = self.bob_angles[r_idx]
        same_angle = r_idx > 0 and int(ang) == int(self._last_bob_angle)
        extra = 0 if same_angle else self._servo_extra_ms(self._last_bob_angle, ang)
        self._last_bob_angle = int(ang)
        self._cur_sim_alice_angle = sim_alice_angle if self.hw_mode == "virtual" else None
        self.angle_updated.emit("Bob", ang)
        if not self.hw:
            return
        if dark_first:
            off_ms = int(self.timing.get("laser_off_ms", self.timing["laser_settle_ms"]))
            if same_angle:
                dark_wait_ms = off_ms + 120
            elif self.timing.get("source") == "measured":
                dark_wait_ms = min(self.wait_ms, max(350, off_ms)) + extra
            else:
                dark_wait_ms = max(self.wait_ms, off_ms) + extra
            dark_samples = min(3, self.n_samples)
            self.laser_pwm_changed.emit(0)
            self.hw.enqueue_bob_move_and_dark(
                r_idx, ang, dark_wait_ms, n_samples=dark_samples, sim_alice_angle=self._cur_sim_alice_angle
            )
        else:
            self._cur_round_dark_adc = None
            if self.hw_mode == "real":
                off_ms = int(self.timing.get("laser_off_ms", self.timing["laser_settle_ms"]))
                if same_angle:
                    measure_wait_ms = max(250, min(520, off_ms))
                elif self.timing.get("source") == "measured":
                    measure_wait_ms = min(self.wait_ms, 260) + extra
                else:
                    measure_wait_ms = self.wait_ms + extra
            else:
                measure_wait_ms = 80 if same_angle else (self.wait_ms + extra)
            self.laser_pwm_changed.emit(self._session_laser_pwm)
            self.hw.enqueue_bob_measure(
                r_idx, ang, measure_wait_ms, n_samples=self.n_samples, sim_alice_angle=self._cur_sim_alice_angle
            )

    def _on_bob_dark_done(self, r_idx: int, adc_dark: int):
        if self._active_task == "calib":
            sd = float(getattr(self.hw, "last_dark_sd", 0.0))
            self.set_dark_baseline(float(adc_dark), sd)
            self.live_adc_sample.emit(int(adc_dark))
            self.calib_step_detail.emit(
                f"Chặng 2/2 · Nền tối: {int(adc_dark)} ADC (SD ±{sd:.1f})",
                0.12,
            )
            self._send_tcp({"type": "CALIB_DARK_ACK", "adc_dark": int(adc_dark), "dark_sd": sd})
            return
        self._cur_round_dark_adc = int(adc_dark)
        self._send_tcp({"type": "ROUND_DARK_ACK", "round": r_idx, "adc_dark": self._cur_round_dark_adc})

    def _bob_on_round_light_ready(self, r_idx: int, laser_pwm: int):
        self._session_laser_pwm = laser_pwm
        self.laser_pwm_changed.emit(laser_pwm)
        ang = self.bob_angles[r_idx]
        if self.hw:
            self.hw.enqueue_bob_light(
                r_idx,
                ang,
                n_samples=self.n_samples,
                sim_alice_angle=self._cur_sim_alice_angle,
                sim_pwm=laser_pwm,
            )

    def _on_bob_measure_done(self, r_idx: int, adc_med: int):
        if self._active_task == "calib":
            a_ang, b_ang = self._calib_pairs[r_idx]
            self._calib_samples.setdefault((a_ang, b_ang), []).append(float(adc_med))
            self.calib_step_detail.emit(
                f"Hiệu chuẩn {r_idx + 1}/{len(self._calib_pairs)}: {a_ang}°/{b_ang}° -> {adc_med} ADC",
                (r_idx + 1) / max(1, len(self._calib_pairs)),
            )
            self.progress_changed.emit(r_idx + 1, len(self._calib_pairs), f"Hiệu chuẩn bước {r_idx + 1}/{len(self._calib_pairs)}")
            self._send_tcp({"type": "CALIB_ACK", "step": r_idx, "adc": adc_med})
            done_total = sum(len(v) for v in self._calib_samples.values())
            if done_total >= len(self._calib_pairs):
                amap = {}
                for k, v in self._calib_map_sent.items():
                    bk, bit_k = k.split(",")
                    amap[(bk, int(bit_k))] = int(v)
                new_calib = compute_quick_calib_2d(
                    self._calib_samples,
                    self.i_dark_session,
                    alice_map=amap or None,
                    wait_ms=self._calib_wait_ms,
                    existing_calib=self.calib_2d,
                    laser_pwm=self._session_laser_pwm,
                    dark_sd=self.dark_sd,
                )
                self._adopt_timing(new_calib)
                if self.hw_mode == "real":
                    save_calib_2d(new_calib)
                self.calib_2d = new_calib
                adaptive = compute_adaptive_thresholds(self.i_dark_session, self.dark_sd, new_calib)
                self.apply_calibrated_thresholds(adaptive, mark_calibrated=True)
                analysis = analyze_environment(self.i_dark_session, self.dark_sd, new_calib)
                self.calib_updated.emit(new_calib, analysis)
                self.lan_fx_event.emit("CALIB")
                self._send_tcp({"type": "CALIB_DONE", "calib_2d": new_calib})
                span = float(adaptive.get("span_min", 0.0))
                self.calib_step_detail.emit(
                    f"Xong: Nền {self.i_dark_session:.0f} (SD ±{self.dark_sd:.1f}) · Chênh {span:.0f} · Lỗi <= {adaptive['t_q']:.0f}% · Sáng >= {adaptive['t_l'] * 100:.0f}%",
                    1.0,
                )
                QTimer.singleShot(3000, self._clear_calib_step_detail)
                self.pipeline_step_changed.emit(5, False)
                cb = self._auto_calib_cb
                self._auto_calib_cb = None
                self._finish_task("[Bob] Hoàn tất quét hiệu chuẩn & đã đồng bộ sang Alice!")
                if cb is not None:
                    cb()
            return

        ang = self.bob_angles[r_idx]
        # Uu tien dung ADC_dark vua do ngay tai luot nay (tinh hieu ADC_light - ADC_dark sach nhieu!)
        dark_used = float(self._cur_round_dark_adc) if self._cur_round_dark_adc is not None else self.i_dark_session
        b_bit, norm_l, is_blk = decode_bob_2d(
            adc_med, ang, dark_used, self.calib_2d, t_block_override=self.t_block_l
        )
        self.bob_adcs.append(adc_med)
        self.bob_dark_adcs.append(int(round(dark_used)))
        self.bob_bits.append(b_bit)
        self.bob_norm_l.append(norm_l)
        self.bob_blocked.append(is_blk)
        self.adc_round_sample.emit(int(adc_med), int(round(dark_used)))
        self._cur_round_dark_adc = None
        self.progress_changed.emit(r_idx + 1, self.n_rounds, f"Đo BB84 lượt {r_idx + 1}/{self.n_rounds}")
        self._send_tcp({"type": "ROUND_ACK", "round": r_idx})

        if len(self.bob_bits) == self.n_rounds:
            blocked_ratio = sum(self.bob_blocked) / self.n_rounds if self.n_rounds else 0.0
            self.log_emitted.emit(f"[Bob] Đo đủ {self.n_rounds} lượt. Gửi danh sách cơ sở (+/×) để lọc khóa (Sifting)...")
            self.lan_fx_event.emit("BASE")
            self._send_tcp({
                "type": "BASES",
                "bob_bases": self.bob_bases,
                "blocked_ratio": round(blocked_ratio, 4),
            })

    # ------------------------------------------------------------------
    # BATCHING MO PHONG (C3): GIAM ~10x GOI TCP KHI 2 MAY O XA
    # BAT BIEN: CHI KICH HOAT KHI CA ALICE & BOB DEU O CHE DO VIRTUAL
    # ------------------------------------------------------------------

    def _alice_send_next_batch(self, start_idx: int):
        if start_idx >= self.n_rounds:
            self.log_emitted.emit("[Alice] Đã gửi xong các lô mô phỏng. Chờ Bob gửi cơ sở để Sifting...")
            return
        if not (self.hw_mode == "virtual" and self.peer_info.get("hw_mode") == "virtual"):
            # An toan tuyet doi: khong bao gio batch khi co mach that
            self._session_batch_mode = False
            self._alice_start_next_round(start_idx)
            return
        if start_idx == 0:
            self.pipeline_step_changed.emit(1, False)
        end_idx = min(self.n_rounds, start_idx + self._session_batch_size)
        sim_angles = [int(self.alice_angles[i]) for i in range(start_idx, end_idx)]
        self.angle_updated.emit("Alice", sim_angles[-1])
        self.laser_pwm_changed.emit(self._session_laser_pwm)
        payload = {
            "type": "ROUND_BATCH",
            "start_round": start_idx,
            "_sim_alice_angles": sim_angles,
            "laser_pwm": self._session_laser_pwm,
        }
        self.last_batch_tx_count += 1
        self._send_tcp(payload)
        self._arm_retry(payload, f"ROUND_BATCH {start_idx}-{end_idx}")

    def _bob_on_round_batch(self, msg: dict):
        # Bao mat: neu Bob dang dung mach that thi tu choi batch
        if self.hw_mode != "virtual" or self._active_task != "bb84":
            return
        start_idx = int(msg.get("start_round", 0))
        # Idempotent khi retry trung lo
        if start_idx < len(self.bob_bits):
            self._send_tcp({"type": "ROUND_BATCH_ACK", "next_round": len(self.bob_bits)})
            return
        if start_idx == 0:
            self.pipeline_step_changed.emit(1, False)
        sim_angles = [int(a) for a in msg.get("_sim_alice_angles", [])]
        pwm = int(msg.get("laser_pwm", self._session_laser_pwm))
        self.laser_pwm_changed.emit(pwm)

        last_light = int(round(self.i_dark_session))
        last_dark = int(round(self.i_dark_session))
        for offset, a_ang in enumerate(sim_angles):
            r_idx = start_idx + offset
            if r_idx >= self.n_rounds:
                break
            b_ang = self.bob_angles[r_idx]
            dark_vals = [self.virtual_cfg.compute_adc(alice_angle=a_ang, bob_angle=b_ang, laser_on=False) for _ in range(max(1, min(3, self.n_samples)))]
            adc_dark = int(round(statistics.median(dark_vals)))
            light_vals = [self.virtual_cfg.compute_adc(alice_angle=a_ang, bob_angle=b_ang, laser_on=True, laser_pwm=pwm) for _ in range(max(1, self.n_samples))]
            adc_med = int(round(statistics.median(light_vals)))
            b_bit, norm_l, is_blk = decode_bob_2d(
                adc_med, b_ang, float(adc_dark), self.calib_2d, t_block_override=self.t_block_l
            )
            self.bob_adcs.append(adc_med)
            self.bob_dark_adcs.append(adc_dark)
            self.bob_bits.append(b_bit)
            self.bob_norm_l.append(norm_l)
            self.bob_blocked.append(is_blk)
            last_light, last_dark = adc_med, adc_dark
            self.adc_round_sample.emit(adc_med, adc_dark)

        done_n = len(self.bob_bits)
        if done_n > 0:
            self.angle_updated.emit("Bob", self.bob_angles[min(done_n - 1, len(self.bob_angles) - 1)])
        self.progress_changed.emit(done_n, self.n_rounds, f"Đo lô BB84 {done_n}/{self.n_rounds}")
        self._send_tcp({
            "type": "ROUND_BATCH_ACK",
            "next_round": done_n,
            "last_adc_light": last_light,
            "last_adc_dark": last_dark,
        })

        if done_n >= self.n_rounds:
            blocked_ratio = sum(self.bob_blocked) / self.n_rounds if self.n_rounds else 0.0
            self.log_emitted.emit(f"[Bob] Đo đủ {self.n_rounds} lượt (lô nhanh). Gửi danh sách cơ sở (+/×) để Sifting...")
            self.lan_fx_event.emit("BASE")
            self._send_tcp({
                "type": "BASES",
                "bob_bases": self.bob_bases,
                "blocked_ratio": round(blocked_ratio, 4),
            })

    def _alice_on_round_batch_ack(self, msg: dict):
        self._clear_retry()
        nxt = int(msg.get("next_round", self.n_rounds))
        if "last_adc_light" in msg and "last_adc_dark" in msg:
            self.adc_round_sample.emit(int(msg["last_adc_light"]), int(msg["last_adc_dark"]))
        self.progress_changed.emit(nxt, self.n_rounds, f"Đo lô BB84 {nxt}/{self.n_rounds}")
        if nxt < self.n_rounds:
            QTimer.singleShot(35 if self.net_mode != "off" else 10, lambda: self._alice_send_next_batch(nxt) if self._active_task == "bb84" else None)

    # ------------------------------------------------------------------
    # SIFTING, QBER + L, PARITY
    # ------------------------------------------------------------------

    def _alice_on_bob_bases(self, msg: dict):
        self.pipeline_step_changed.emit(2, False)
        self.bob_bases = list(msg["bob_bases"])
        blocked_ratio = float(msg.get("blocked_ratio", 0.0))
        alice_sifted, _, matched = sift_keys(
            self.alice_bases, self.bob_bases, self.alice_bits, [0] * len(self.alice_bits)
        )
        self.matched_indices = matched
        n_sift = len(alice_sifted)
        if n_sift < 4:
            self.error_emitted.emit("Số bit trùng cơ sở quá ít để kiểm tra kênh, hãy tăng số tia rồi chạy lại.")
            self._abort_peer("few_bits")
            self._fill_origin = False
            self._finish_task("Dừng: số bit sifted quá ít.")
            return

        k = min(n_sift, max(4, round(n_sift * 0.25)))
        self.sample_indices = sorted(random.sample(range(n_sift), k))
        self._pa_seed = os.urandom(16).hex()
        sample_set = set(self.sample_indices)
        self.alice_remaining = [alice_sifted[i] for i in range(n_sift) if i not in sample_set]
        sample_bits = [alice_sifted[i] for i in self.sample_indices]

        self.log_emitted.emit(
            f"[Alice] Lọc khóa (Sifting): giữ {n_sift}/{self.n_rounds} bit trùng cơ sở. "
            f"Trích {k} bit mẫu kiểm tra QBER & mức sáng L..."
        )
        self.lan_fx_event.emit("SIFT")
        self._send_tcp({
            "type": "SIFT_AND_SAMPLE",
            "matched_indices": matched,
            "sample_indices": self.sample_indices,
            "alice_sample_bits": sample_bits,
            "blocked_ratio": blocked_ratio,
            "pa_seed": self._pa_seed,
            "key_target": self.key_target_bits,
        })

    def _bob_on_sift_and_sample(self, msg: dict):
        self.pipeline_step_changed.emit(2, False)
        self.matched_indices = [int(i) for i in msg["matched_indices"]]
        self.sample_indices = [int(i) for i in msg["sample_indices"]]
        alice_sample_bits = [int(b) for b in msg["alice_sample_bits"]]
        blocked_ratio = float(msg.get("blocked_ratio", 0.0))
        self._pa_seed = str(msg.get("pa_seed", ""))
        if "key_target" in msg:
            incoming_kt = max(1, min(512, int(msg.get("key_target", self.key_target_bits))))
            if incoming_kt != self.key_target_bits and self._saved_key_target_bits is None:
                self._saved_key_target_bits = self.key_target_bits
            self.key_target_bits = incoming_kt

        bob_sifted = [self.bob_bits[i] for i in self.matched_indices]
        bob_norm_sifted = [self.bob_norm_l[i] for i in self.matched_indices]

        # Lap mang gia lap alice_sifted chi dung tai sample_indices de tinh metric
        alice_placeholder = [0] * len(bob_sifted)
        for idx_sift, a_bit in zip(self.sample_indices, alice_sample_bits):
            alice_placeholder[idx_sift] = a_bit

        res = calculate_qber_and_L(
            alice_placeholder, bob_sifted, bob_norm_sifted, sample_indices=self.sample_indices
        )
        qber = float(res["qber_percent"])
        mean_l = float(res["mean_L_bit0"])
        self.bob_remaining = list(res["bob_remaining"])  # type: ignore[arg-type]

        obstacle_burst = analyze_obstacle_bursts(
            self.bob_norm_l,
            alice_sample_bits,
            [bob_sifted[i] for i in self.sample_indices],
            [bob_norm_sifted[i] for i in self.sample_indices],
            self.matched_indices,
            self.sample_indices,
            t_q=self.t_q,
            t_l=self.t_l,
            t_block_l=self.t_block_l,
            bob_bases_all=self.bob_bases,
        )

        status, status_vi = classify_channel(
            qber, mean_l, blocked_ratio, t_q=self.t_q, t_l=self.t_l,
            t_block_ratio=self.t_block_ratio, t_block_l=self.t_block_l,
            obstacle_burst=obstacle_burst,
        )
        case = identify_channel_case(
            status, qber, mean_l, blocked_ratio, self.t_q, self.t_l,
            self.i_dark_session, self.calib_2d, obstacle_burst=obstacle_burst,
        )
        self.last_channel_status = status

        # Uoc luong goc kinh Eve tu mau bit 0 theo co so + va x (chi dung mau cong khai)
        lp_s = [
            float(bob_norm_sifted[i_s])
            for i_s, a_b in zip(self.sample_indices, alice_sample_bits)
            if int(a_b) == 0 and self.bob_bases[self.matched_indices[i_s]] == "+"
        ]
        lx_s = [
            float(bob_norm_sifted[i_s])
            for i_s, a_b in zip(self.sample_indices, alice_sample_bits)
            if int(a_b) == 0 and self.bob_bases[self.matched_indices[i_s]] == "x"
        ]
        eve_est = estimate_eve_angle(lp_s, lx_s) if status == "RED" else {"ok": False, "angle_deg": None, "margin_deg": None, "label": ""}
        case = refine_eve_case(case, eve_est)

        summary = {
            "status": status,
            "status_vi": status_vi,
            "qber": qber,
            "mean_l": mean_l,
            "blocked_ratio": blocked_ratio,
            "obstacle_burst": obstacle_burst,
            "n_rounds": self.n_rounds,
            "n_sifted": len(bob_sifted),
            "n_sample": len(self.sample_indices),
            "n_remaining": len(self.bob_remaining),
            "t_q": self.t_q,
            "t_l": self.t_l,
            "condition": self.condition_tag,
            "eve_estimate": eve_est,
            **case,
        }
        self.last_session_summary = summary
        log_event(
            "BB84",
            f"[Bob] CHANNEL_CHECK status={status} qber={qber:.2f}% mean_l={mean_l:.4f} "
            f"blocked={blocked_ratio:.4f} sifted={len(bob_sifted)} sample={len(self.sample_indices)} "
            f"rem={len(self.bob_remaining)} burst={obstacle_burst} eve_est={eve_est}",
        )
        self.channel_result.emit(summary)

        self._send_tcp({
            "type": "CHANNEL_CHECK",
            "status": status,
            "status_vi": status_vi,
            "qber": qber,
            "mean_l": mean_l,
            "blocked_ratio": blocked_ratio,
            "obstacle_burst": obstacle_burst,
            "n_sifted": len(bob_sifted),
            "n_remaining": len(self.bob_remaining),
            "eve_estimate": eve_est,
            "case": case,
        })

        if status == "RED":
            self.pipeline_step_changed.emit(2, True)
            self._revoke_key("Phát hiện bất thường phân cực (Eve) - Đèn Đỏ!", preserve_resume=self._session_fill)
            if case["code"] == "RED_EVE_22_5":
                self.challenge_event.emit("red_eve_22_5")
            else:
                self.challenge_event.emit("red_eve_45")
            self._finish_task(f"[Bob] {case['title']} -> ĐÃ HỦY KHÓA!")
        elif status == "YELLOW":
            self.pipeline_step_changed.emit(2, True)
            self.challenge_event.emit("yellow_obstacle")
            self._fill_origin = False
            self._drop_key("Tia bị che nên chưa tạo được khóa.", preserve_resume=self._session_fill)
            self._finish_task(f"[Bob] {case['title']} -> Tạm dừng phiên.")
        else:
            self.log_emitted.emit(
                f"[Bob] ĐÈN XANH (QBER={qber:.1f}%, L={mean_l * 100:.0f}%). Đang chờ Alice gửi Parity sửa lỗi bit..."
            )

    def _alice_on_channel_check(self, msg: dict):
        status = str(msg["status"])
        qber = float(msg["qber"])
        mean_l = float(msg["mean_l"])
        blocked_ratio = float(msg.get("blocked_ratio", 0.0))
        case = dict(msg.get("case") or identify_channel_case(status, qber, mean_l, blocked_ratio, self.t_q, self.t_l, self.i_dark_session, self.calib_2d, obstacle_burst=msg.get("obstacle_burst")))
        self.last_channel_status = status

        summary = {
            "status": status,
            "status_vi": str(msg.get("status_vi", "")),
            "qber": qber,
            "mean_l": mean_l,
            "blocked_ratio": blocked_ratio,
            "obstacle_burst": msg.get("obstacle_burst"),
            "n_rounds": self.n_rounds,
            "n_sifted": int(msg.get("n_sifted", len(self.matched_indices))),
            "n_remaining": len(self.alice_remaining),
            "t_q": self.t_q,
            "t_l": self.t_l,
            "condition": self.condition_tag,
            "eve_estimate": msg.get("eve_estimate") or {"ok": False, "angle_deg": None, "margin_deg": None, "label": ""},
            **case,
        }
        self.last_session_summary = summary
        log_event(
            "BB84",
            f"[Alice] CHANNEL_CHECK status={status} qber={qber:.2f}% mean_l={mean_l:.4f} "
            f"blocked={blocked_ratio:.4f} sifted={summary['n_sifted']} rem={summary['n_remaining']} "
            f"burst={summary['obstacle_burst']} eve_est={summary['eve_estimate']}",
        )
        self.channel_result.emit(summary)

        if status == "RED":
            self.pipeline_step_changed.emit(2, True)
            self._revoke_key("Phát hiện bất thường phân cực (Eve) - Đèn Đỏ!", preserve_resume=self._session_fill)
            if case["code"] == "RED_EVE_22_5":
                self.challenge_event.emit("red_eve_22_5")
            else:
                self.challenge_event.emit("red_eve_45")
            self._finish_task(f"[Alice] {case['title']} -> ĐÃ HỦY KHÓA VÀ CHẶN GỬI TIN MẬT!")
            return
        if status == "YELLOW":
            self.pipeline_step_changed.emit(2, True)
            self.challenge_event.emit("yellow_obstacle")
            self._fill_origin = False
            self._drop_key("Tia bị che nên chưa tạo được khóa.", preserve_resume=self._session_fill)
            self._finish_task(f"[Alice] {case['title']} -> Tạm dừng.")
            return

        self.pipeline_step_changed.emit(3, False)
        self.log_emitted.emit(
            f"[Alice] ĐÈN XANH (QBER={qber:.1f}%, L={mean_l * 100:.0f}%). Bắt đầu sửa lỗi Parity ({len(self.alice_remaining)} bit)..."
        )
        self._alice_send_parity_blocks(1)

    def _alice_send_parity_blocks(self, pass_num: int):
        self.parity_pass = pass_num
        self.parity_order = permute_indices(len(self.alice_remaining), pass_num)
        blocks = compute_block_parities(self.alice_remaining, self.parity_order, block_size=PARITY_BLOCK_SIZE)
        self.lan_fx_event.emit("PARITY")
        self._send_tcp({
            "type": "PARITY_BLOCKS",
            "pass_num": pass_num,
            "blocks": [[s, e, p] for s, e, p in blocks],
        })

    def _bob_on_parity_blocks(self, msg: dict):
        self.pipeline_step_changed.emit(3, False)
        self.parity_pass = int(msg["pass_num"])
        self.parity_order = permute_indices(len(self.bob_remaining), self.parity_pass)
        self.parity_mismatch_queue = []
        self._pass_mismatches = 0
        for s, e, a_par in msg["blocks"]:
            b_par = parity_of([self.bob_remaining[i] for i in self.parity_order[s:e]])
            self.parity_leaked_bits += 1
            if b_par != int(a_par):
                self.parity_mismatch_queue.append((int(s), int(e)))
                self._pass_mismatches += 1
        self._bob_advance_parity()

    def _bob_advance_parity(self):
        if self.parity_mismatch_queue:
            self.parity_cur_left, self.parity_cur_right = self.parity_mismatch_queue.pop(0)
            if self.parity_cur_right - self.parity_cur_left <= 1:
                idx = self.parity_order[self.parity_cur_left]
                self.bob_remaining[idx] = 1 - self.bob_remaining[idx]
                self.parity_corrected_count += 1
                self._bob_advance_parity()
                return
            mid = (self.parity_cur_left + self.parity_cur_right) // 2
            self._send_tcp({"type": "PARITY_ASK", "left": self.parity_cur_left, "right": mid})
            return

        if self.parity_pass < PARITY_MAX_PASSES and not (self.parity_pass >= 2 and self._pass_mismatches == 0):
            self._send_tcp({"type": "PARITY_NEXT", "pass_num": self.parity_pass + 1})
            return

        self.pipeline_step_changed.emit(4, False)
        full, tag = self._bank_batch(self.bob_remaining, self.parity_leaked_bits)
        self._send_tcp({
            "type": "PARITY_DONE",
            "corrected_bits": self.parity_corrected_count,
            "leaked_parity_bits": self.parity_leaked_bits,
            "pool_tag": tag,
        })
        if full:
            self._awaiting_confirm = True
            self.log_emitted.emit("[Bob] Đang đối chiếu khóa với Alice...")
            return
        self._finish_batch("[Bob]")

    def _bob_on_key_confirm(self, msg: dict):
        if not self._awaiting_confirm:
            return
        self._awaiting_confirm = False
        if bool(msg.get("ok")):
            self._activate_pool("[Bob]")
        else:
            self._abort_pool("[Bob]")

    # ------------------------------------------------------------------
    # GOM KHOA NHIEU LUOT + KHUECH DAI RIENG TU
    # ------------------------------------------------------------------

    def _bank_batch(self, remaining: List[int], leaked: int):
        """Khuech dai rieng tu 1 luot roi gop vao kho khoa. Tra ve (kho da du?, the xac nhan)."""
        qber = float((self.last_session_summary or {}).get("qber", 0.0))
        k = secure_key_length(len(remaining), int(leaked), qber)
        self._last_batch_added = int(k)
        if k > 0:
            self._zero_gain_streak = 0
        else:
            self._zero_gain_streak += 1
        if k > 0 and self._pa_seed:
            self.key_pool.extend(privacy_amplify(remaining, k, self._pa_seed))
        self.log_emitted.emit(
            f"[Khóa] Lượt này giữ lại {k} bit an toàn "
            f"(trừ {int(leaked)} bit lộ qua Parity và biên an toàn)."
        )
        self.key_pool_changed.emit(len(self.key_pool), self.key_target_bits)
        full = len(self.key_pool) >= self.key_target_bits
        tag = key_confirm_tag(self.key_pool, self._pa_seed) if (full and self._pa_seed) else ""
        return full, tag

    def _activate_pool(self, who: str):
        bits = list(self.key_pool)
        self.key_pool = []
        self._resume_pool = []
        self._fill_origin = False
        self._restore_key_target()
        self.key_pool_changed.emit(0, self.key_target_bits)
        self._activate_key(bits, f"Khóa AES-256 sẵn sàng ({len(bits)} bit sau khuếch đại riêng tư)")
        self.pipeline_step_changed.emit(5, False)
        self._finish_task(
            f"{who} Tạo khóa AES-256-GCM thành công (mã nhận diện #{self.session_key_fp})! "
            "Giờ có thể nhắn tin và gửi tệp bảo mật."
        )

    def _abort_pool(self, who: str):
        self._revoke_key("Hai máy ra khóa lệch nhau, đã hủy.")
        self.error_emitted.emit("Khóa hai máy không khớp, hãy tạo khóa lại.")
        self._finish_task(f"{who} Khóa hai bên lệch nhau nên đã hủy.")

    def _finish_batch(self, who: str):
        self.pipeline_step_changed.emit(4, False)
        self._finish_task(
            f"{who} Đã gom {len(self.key_pool)}/{self.key_target_bits} bit khóa. Chạy thêm lượt để đủ."
        )
        max_fill = MAX_FILL_REAL if self.hw_mode == "real" else MAX_FILL_VIRTUAL
        if self._fill_origin and self._fill_args and self._last_batch_added <= 0 and (
            self._zero_gain_streak >= 2 or self.n_rounds < 64
        ):
            self._fill_origin = False
            self.error_emitted.emit(
                f"Lượt vừa rồi ({self.n_rounds} tia) không dư bit khóa an toàn nào (0 bit) sau khi trừ Parity và khuếch đại riêng tư. "
                "Hãy tăng 'Tia' lên >= 80 (tốt nhất 120) hoặc giảm mục tiêu 'Khóa' rồi bấm Tạo khóa lại."
            )
        if self._fill_origin and self._fill_args and self._fill_count >= max_fill:
            self._fill_origin = False
            self.error_emitted.emit(
                f"Mới gom được {len(self.key_pool)}/{self.key_target_bits} bit khóa. Bấm Tạo khóa để gom tiếp phần còn lại."
            )
        if not self._fill_origin:
            self._restore_key_target()
        if self._fill_origin and self._fill_args and self.last_channel_status == "GREEN":
            delay_ms = 260 if self.hw_mode == "virtual" else 600
            # Van tinh la dang ban trong khe nghi: nut Dung dung duoc, khong ai chen phien moi vao giua
            self._refill_pending = True
            self.busy_changed.emit(True, f"Gom khóa BB84 {len(self.key_pool)}/{self.key_target_bits} bit")
            QTimer.singleShot(delay_ms, self._refill_once)

    def _refill_once(self):
        if not self._refill_pending:
            return
        self._refill_pending = False
        if not self._fill_origin or self._active_task != "idle" or not self.is_connected() or not self._fill_args:
            if self._active_task == "idle":
                self.busy_changed.emit(False, "")
            return
        self.start_bb84_session(**self._fill_args, _auto=True)

    def _alice_on_parity_ask(self, msg: dict):
        left, right = int(msg["left"]), int(msg["right"])
        a_par = parity_of([self.alice_remaining[i] for i in self.parity_order[left:right]])
        self._send_tcp({"type": "PARITY_ANS", "left": left, "right": right, "parity": a_par})

    def _bob_on_parity_ans(self, msg: dict):
        left, mid = int(msg["left"]), int(msg["right"])
        a_par = int(msg["parity"])
        b_par = parity_of([self.bob_remaining[i] for i in self.parity_order[left:mid]])
        self.parity_leaked_bits += 1
        if a_par != b_par:
            self.parity_cur_right = mid
        else:
            self.parity_cur_left = mid

        if self.parity_cur_right - self.parity_cur_left <= 1:
            idx = self.parity_order[self.parity_cur_left]
            self.bob_remaining[idx] = 1 - self.bob_remaining[idx]
            self.parity_corrected_count += 1
            self._bob_advance_parity()
        else:
            new_mid = (self.parity_cur_left + self.parity_cur_right) // 2
            self._send_tcp({"type": "PARITY_ASK", "left": self.parity_cur_left, "right": new_mid})

    def _alice_on_parity_done(self, msg: dict):
        fixed = int(msg.get("corrected_bits", 0))
        self.parity_corrected_count = fixed
        self.pipeline_step_changed.emit(4, False)
        full, tag = self._bank_batch(self.alice_remaining, int(msg.get("leaked_parity_bits", 0)))
        peer_tag = str(msg.get("pool_tag", ""))
        if full or peer_tag:
            ok = bool(full and peer_tag and hmac.compare_digest(tag, peer_tag))
            self._send_tcp({"type": "KEY_CONFIRM", "ok": ok})
            if ok:
                self._activate_pool("[Alice]")
            else:
                self._abort_pool("[Alice]")
            return
        self._finish_batch("[Alice]")

    # ------------------------------------------------------------------
    # GIAI MA TEP & XUAT TN5 CSV
    # ------------------------------------------------------------------

    def _on_encrypted_file_received(self, msg: dict):
        safe_name = safe_received_name(str(msg["filename"]))
        nonce = bytes.fromhex(msg["nonce_hex"])
        ciphertext = bytes.fromhex(msg["ciphertext_hex"])
        expected_sha = str(msg["sha256_hex"])
        sender = str(msg.get("sender", "Peer"))

        if not self.session_key_bits:
            self.file_event.emit({
                "kind": "error",
                "sender": sender,
                "filename": safe_name,
                "error": "Chưa có khóa BB84 hợp lệ để giải mã tệp.",
            })
            self._send_tcp({"type": "FILE_ACK", "xfer_id": msg.get("xfer_id"), "sha256_match": False})
            return

        try:
            # Ten goc la du lieu xac thuc cua AES-GCM, phai dung dung ten may gui da dung
            dec_bytes = decrypt_bytes_aes_gcm(ciphertext, nonce, os.path.basename(str(msg["filename"])), self.session_key_bits)
        except Exception:  # noqa: BLE001
            self.file_event.emit({
                "kind": "error",
                "sender": sender,
                "filename": safe_name,
                "error": f"Giải mã AES-256-GCM thất bại (khóa không khớp hoặc gói tin bị sửa).",
            })
            self._send_tcp({"type": "FILE_ACK", "xfer_id": msg.get("xfer_id"), "sha256_match": False})
            return

        actual_sha = hashlib.sha256(dec_bytes).hexdigest()
        sha_ok = actual_sha == expected_sha
        recv_dir = os.path.join(ROOT_DIR, "received_files")
        os.makedirs(recv_dir, exist_ok=True)
        out_path = unique_path(recv_dir, safe_name)  # trung ten thi them (2), (3), khong ghi de
        safe_name = os.path.basename(out_path)
        with open(out_path, "wb") as f:
            f.write(dec_bytes)
        self.last_decrypted_path = out_path
        self._send_tcp({"type": "FILE_ACK", "xfer_id": msg.get("xfer_id"), "sha256_match": sha_ok})

        ct_short = msg["ciphertext_hex"][:56] + "..."
        self.file_event.emit({
            "kind": "received",
            "sender": sender,
            "filename": safe_name,
            "size": len(dec_bytes),
            "path": out_path,
            "cipher_hex": msg["ciphertext_hex"],
            "cipher_preview": ct_short,
            "sha_ok": sha_ok,
            "key_fp": self.session_key_fp,
        })
        self.log_emitted.emit(
            f"[{self.role}] Đã giải mã tệp '{safe_name}' ({len(dec_bytes)} B) · SHA-256 {'KHỚP 100%' if sha_ok else 'LỆCH'} -> received_files/{safe_name}"
        )

    def export_local_log(self):
        """Moi tram tu xuat nhat ky cua minh ra may. Khong gui bit hay goc qua mang."""
        if not self.last_session_summary:
            self.error_emitted.emit("Chạy xong một phiên BB84 rồi mới xuất được nhật ký.")
            return
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        role = self.role.lower()
        out_dir = os.path.join(ROOT_DIR, "data", f"{ts}_log_{role}_{self.condition_tag}")
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, f"{role}_log.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if self.role == "Alice":
                w.writerow(["round", "alice_basis", "alice_bit", "alice_angle"])
                for i in range(len(self.alice_bits)):
                    w.writerow([i + 1, self.alice_bases[i], self.alice_bits[i], self.alice_angles[i]])
            else:
                sample_set = {self.matched_indices[i] for i in self.sample_indices if i < len(self.matched_indices)}
                w.writerow([
                    "round", "bob_basis", "bob_angle", "adc_median", "bob_bit",
                    "norm_L", "is_blocked", "is_sample",
                ])
                for i in range(len(self.bob_bits)):
                    w.writerow([
                        i + 1, self.bob_bases[i], self.bob_angles[i], self.bob_adcs[i], self.bob_bits[i],
                        self.bob_norm_l[i], self.bob_blocked[i], int(i in sample_set),
                    ])
        self.log_emitted.emit(f"[Nhật ký] Đã xuất: {path}")
        self.tn5_saved.emit(path)