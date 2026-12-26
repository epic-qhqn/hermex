"""Tu do do tre linh kien tren mach that (Servo Alice/Bob, Laser + LM393) va suy ra thong so cho.

Bob ghi lai duong ADC theo dong ho cua chinh no nen ket qua khong phu thuoc do tre Wi-Fi.
"""
import math
import statistics
from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QTimer

DEFAULT_TIMING: Dict[str, object] = {
    "alice_settle_ms": 40,
    "laser_settle_ms": 60,
    "laser_on_ms": 50,
    "laser_off_ms": 120,
    "wait_ms": 300,
    "source": "default",
}
TIMING_LIMITS = {
    "alice_settle_ms": (0, 800),
    "laser_settle_ms": (20, 1500),
    "laser_on_ms": (20, 1000),
    "laser_off_ms": (20, 1500),
    "wait_ms": (150, 2000),
}
PROBES = ("bob_servo", "laser_off", "laser_on", "alice_servo")
LAT_REPEAT_PROBES = ("laser_off", "laser_on", "alice_servo")
LAT_REPEATS = 2
PROBE_LABELS = {
    "bob_servo": "Servo Bob ổn định sau khi quay",
    "laser_off": "Cảm biến tối lại khi tắt Laser",
    "laser_on": "Cảm biến sáng lên khi bật Laser",
    "alice_servo": "Servo Alice còn rung sau khi báo xong",
}
MIN_SWING_ADC = 60.0
STEP_TIMEOUT_MS = 20000
SERVO_SMALL_ANGLE_DEG = 30

Sample = Tuple[float, int]  # (thoi diem ms, ADC)


def servo_move_extra_ms(delta_deg: int, supports_v2: bool = True, timing_measured: bool = False) -> int:
    """Bu nhe va KHONG cong don: firmware v2.1 da tu settle; chi them tran nho cho goc > 90 do."""
    delta = abs(int(delta_deg))
    if delta <= SERVO_SMALL_ANGLE_DEG:
        return 0
    if supports_v2 or timing_measured:
        if delta <= 90:
            return 0
        return min(20, int(round((delta - 90) * 0.35)))
    # Chi firmware v1 cu (khong tu settle) moi cong muc vua phai
    return min(80, 20 + int(round((delta - SERVO_SMALL_ANGLE_DEG) * 0.55)))


def clamp_timing(timing: Optional[dict]) -> Dict[str, object]:
    out = dict(DEFAULT_TIMING)
    has_on = isinstance(timing, dict) and "laser_on_ms" in timing
    has_off = isinstance(timing, dict) and "laser_off_ms" in timing
    if isinstance(timing, dict):
        out.update(timing)
    for key, (lo, hi) in TIMING_LIMITS.items():
        try:
            out[key] = max(lo, min(hi, int(out[key])))
        except (TypeError, ValueError):
            out[key] = DEFAULT_TIMING[key]
    if isinstance(timing, dict) and "laser_settle_ms" in timing:
        if not has_on:
            out["laser_on_ms"] = min(int(out["laser_settle_ms"]), int(DEFAULT_TIMING["laser_on_ms"]))
        if not has_off:
            out["laser_off_ms"] = int(out["laser_settle_ms"])
    return out


def response_times(baseline: Sequence[int], samples: Sequence[Sample]) -> Optional[Tuple[float, float]]:
    """(luc bat dau doi, thoi gian doi) tinh bang ms. None neu tin hieu khong doi du ro."""
    if len(baseline) < 3 or len(samples) < 8:
        return None
    start = statistics.median(baseline)
    tail = [v for _, v in samples[-max(5, len(samples) // 5):]]
    end = statistics.median(tail)
    swing = abs(end - start)
    noise = statistics.pstdev(baseline)
    if swing < max(MIN_SWING_ADC, 6.0 * noise):
        return None
    band = max(0.06 * swing, 3.0 * noise)
    onset = next((t for t, v in samples if abs(v - start) > band), None)
    if onset is None:
        return None
    done = onset
    for i, (t, v) in enumerate(samples):
        if t >= onset and abs(v - end) > band:
            done = samples[min(i + 1, len(samples) - 1)][0]
    return onset, max(0.0, done - onset)


def settle_time_ms(before: int, samples: Sequence[Sample]) -> Optional[float]:
    """Tinh tu luc mach bao xoay xong den khi ADC dung yen. None neu goc xoay khong lam doi ADC."""
    if len(samples) < 8:
        return None
    tail = [v for _, v in samples[-max(5, len(samples) // 4):]]
    end = statistics.median(tail)
    if abs(end - before) < MIN_SWING_ADC:
        return None
    tol = max(0.04 * abs(end - before), 3.0 * statistics.pstdev(tail))
    last = 0.0
    for i, (t, v) in enumerate(samples):
        if abs(v - end) > tol:
            last = samples[min(i + 1, len(samples) - 1)][0]
    return last


def _round_up(value: float, step: int) -> int:
    return int(math.ceil(value / step) * step)


def build_timing(
    results: Dict[str, Optional[float]],
    onsets: Dict[str, float],
    alice_ramp_ms: Optional[float],
    current: dict,
) -> Dict[str, object]:
    """Doi so do thanh thong so cho (co cong du phong). Muc nao khong do duoc thi giu so cu."""
    out = clamp_timing(current)
    report: List[list] = []

    bob = results.get("bob_servo")
    if bob is not None:
        out["wait_ms"] = _round_up(bob * 1.2 + 30, 25)
    report.append([PROBE_LABELS["bob_servo"], bob])

    laser = [results.get(k) for k in ("laser_on", "laser_off") if results.get(k) is not None]
    if laser:
        out["laser_settle_ms"] = _round_up(max(laser) * 1.2 + 10, 10)
    if results.get("laser_on") is not None:
        out["laser_on_ms"] = _round_up(float(results["laser_on"]) * 1.2 + 10, 10)
    if results.get("laser_off") is not None:
        out["laser_off_ms"] = _round_up(float(results["laser_off"]) * 1.2 + 10, 10)
    report.append([PROBE_LABELS["laser_off"], results.get("laser_off")])
    report.append([PROBE_LABELS["laser_on"], results.get("laser_on")])

    alice = None
    motion = results.get("alice_servo")
    if motion is not None and alice_ramp_ms is not None and "laser_on" in onsets and "alice_servo" in onsets:
        # Luc Laser bat sang cho biet do tre duong truyen Bob -> Alice -> mach.
        # Phan thoi gian con lai sau khi mach bao OK la luc truc servo van chua dung.
        end = onsets["alice_servo"] + motion
        alice = max(0.0, end - onsets["laser_on"] - alice_ramp_ms)
        out["alice_settle_ms"] = _round_up(alice + 40, 10)
    report.append([PROBE_LABELS["alice_servo"], alice])

    out = clamp_timing(out)
    out["report"] = [[name, None if v is None else int(round(v))] for name, v in report]
    out["source"] = "measured" if any(v is not None for _, v in report) else out["source"]
    return out


class LatencyFlowMixin:
    """Luong do do tre 2 tram: Alice dieu phoi, Bob ghi duong ADC."""

    def _init_latency(self, saved: Optional[dict]):
        self.timing = clamp_timing(saved)
        self._lat_idx = 0
        self._lat_results: Dict[str, Optional[float]] = {}
        self._lat_onsets: Dict[str, float] = {}
        self._lat_repeat_samples: Dict[str, List[float]] = {}
        self._lat_repeat_onsets: Dict[str, List[float]] = {}
        self._lat_ramp_ms: Optional[float] = None
        self._lat_angle_cb = None
        self._lat_laser_cb = None
        self._lat_timer = QTimer(self)
        self._lat_timer.setSingleShot(True)
        self._lat_timer.timeout.connect(self._lat_timeout)
        self._full_calib_chain: bool = False
        self._full_calib_cb = None
        self._calib_pending_ack: bool = False
        self._calib_req_timer = QTimer(self)
        self._calib_req_timer.setSingleShot(True)
        self._calib_req_timer.timeout.connect(self._on_calib_req_timeout)

    def _on_calib_req_timeout(self):
        if self._calib_pending_ack:
            self._calib_pending_ack = False
            if self._active_task == "idle":
                self.busy_changed.emit(False, "")
                self.log_emitted.emit("[Hiệu chuẩn] Máy Alice chưa phản hồi yêu cầu - bạn có thể thử bấm lại.")
                self.error_emitted.emit("Máy Alice chưa phản hồi. Xem Alice có đang bận không rồi bấm đo lại nhé.")

    def _clear_calib_pending(self):
        self._calib_pending_ack = False
        self._calib_req_timer.stop()

    def set_timing(self, values: dict, source: str = "manual", broadcast: bool = True):
        timing = clamp_timing({**self.timing, **values})
        timing["source"] = source
        self.timing = timing
        self.wait_ms = int(timing["wait_ms"])
        self._persist_timing()
        self.timing_changed.emit(dict(timing))
        if broadcast and self.is_connected():
            self._send_tcp({"type": "TIMING_SYNC", "timing": timing})

    def _persist_timing(self):
        calib = dict(self.calib_2d) if isinstance(self.calib_2d, dict) else {
            "schema_version": "hermex_calib_2d_v3",
            "polarity": -1,
            "i_dark_cal": float(getattr(self, "i_dark_session", 2960.0)),
            "per_bob_angle": {},
        }
        calib["timing"] = dict(self.timing)
        self.calib_2d = calib
        if self.hw_mode == "real":
            self._save_calib(calib)

    def start_latency_test(self) -> bool:
        if self.hw_mode != "real" or self.peer_info.get("hw_mode") != "real" or not self.is_connected():
            self.error_emitted.emit("Đo độ trễ cần 2 máy đã ghép đôi và cùng ở chế độ Mạch thật.")
            return False
        if self.is_busy():
            self.error_emitted.emit("Đang có phiên khác đang chạy.")
            return False
        if self.role == "Bob":
            self._send_tcp({"type": "LAT_REQUEST"})
        else:
            self._lat_begin_alice()
        return True

    def _lat_open(self):
        self._reset_run_buffers()
        self._active_task = "latency"
        self._lat_idx = 0
        self._lat_results = {}
        self._lat_onsets = {}
        self._lat_repeat_samples = {}
        self._lat_repeat_onsets = {}
        self._lat_ramp_ms = None
        self._lat_angle_cb = None
        self._lat_laser_cb = None
        self.busy_changed.emit(True, "Đo độ trễ linh kiện")
        self.progress_changed.emit(0, len(PROBES), "Đang mở mạch...")
        self._lat_timer.start(STEP_TIMEOUT_MS)

    def _lat_begin_alice(self):
        self._lat_open()

        def _ready():
            if not self.hw.supports_laser_pwm:
                self._lat_fail("Firmware Alice cũ, chưa điều khiển được Laser. Hãy nạp bản mới.")
                return
            # Ep Alice ve 0 deg va bat Laser truoc khi Bob do bob_servo de dam bao tuong phan lon
            self.hw.enqueue_alice_angle(-1, 0, settle_s=0.45)
            self.hw.enqueue_alice_laser(-1, self.laser_pwm, settle_s=0.3)
            self._send_tcp({"type": "LAT_INIT"})

        self._ensure_hw_started(_ready)

    def _lat_next_probe(self):
        if self._lat_idx >= len(PROBES):
            timing = build_timing(self._lat_results, self._lat_onsets, self._lat_ramp_ms, self.timing)
            self._send_tcp({"type": "LAT_DONE", "timing": timing})
            self._lat_complete(timing)
            return
        probe = PROBES[self._lat_idx]
        rep_n = len(self._lat_repeat_samples.get(probe, []))
        rep_tag = f" ({rep_n + 1}/{LAT_REPEATS})" if probe in LAT_REPEAT_PROBES else ""
        self.progress_changed.emit(self._lat_idx + 1, len(PROBES), f"{PROBE_LABELS[probe]}{rep_tag}")
        self.calib_step_detail.emit(
            f"Chặng 1/2 · {PROBE_LABELS[probe]}{rep_tag}",
            (self._lat_idx + 0.5) / max(1, len(PROBES)),
        )
        msg = {"type": "LAT_PROBE", "probe": probe, "window_ms": int(min(4000, 1800 + 3 * self.rtt_ms))}
        if probe == "alice_servo" and self.hw:
            # Dua ve 0 do, cho dung han roi moi bao Bob bat dau ghi (bien do 0->90 dat 100%)
            self._lat_angle_cb = lambda: self._send_tcp(msg)
            self.hw.enqueue_alice_angle(0, 0, settle_s=0.6)
        else:
            self._send_tcp(msg)

    def _lat_complete(self, timing: dict):
        self._lat_timer.stop()
        self._net_task = False
        chain_next = bool(self._full_calib_chain and self.role == "Alice" and self.is_connected())
        chain_cb = self._full_calib_cb
        self._full_calib_chain = False
        self._full_calib_cb = None
        if timing.get("source") == "measured":
            self.set_timing(timing, source="measured", broadcast=False)
            note = (
                f"[Độ trễ] Đã đặt chờ Alice {timing['alice_settle_ms']} ms, "
                f"Laser bật {timing['laser_on_ms']} ms / tắt {timing['laser_off_ms']} ms, Bob {timing['wait_ms']} ms."
            )
        else:
            self.timing_changed.emit(dict(timing))
            note = "[Độ trễ] Không đo được mục nào. Kiểm tra tia Laser có vào đúng cảm biến không."
        if chain_next:
            self.log_emitted.emit(note + " -> Đang tự chuyển sang Chặng 2: đo ánh sáng 2D...")
            self._auto_calib_cb = chain_cb
            self._begin_alice_calibration()
            return
        self._finish_task(note)

    def _lat_fail(self, reason: str):
        self._send_tcp({"type": "TASK_ABORT"})
        self.error_emitted.emit(reason)
        self._finish_task(f"[Độ trễ] {reason}")

    def _lat_timeout(self):
        if self._active_task == "latency":
            self._lat_fail("Đo độ trễ quá lâu không có phản hồi.")

    # --- Su kien tu worker phan cung ---
    def _on_lat_armed(self, probe: str):
        self._send_tcp({"type": "LAT_ARMED", "probe": probe})

    def _on_lat_measured(self, probe: str, value: float, onset: float):
        self._send_tcp({
            "type": "LAT_RESULT",
            "probe": probe,
            "ms": None if value < 0 else value,
            "onset": None if value < 0 else onset,
        })

    def _on_lat_ramp(self, ramp_ms: float):
        self._lat_ramp_ms = ramp_ms

    # --- Goi tin ---
    def _dispatch_latency(self, mtype: str, msg: dict) -> bool:
        if mtype == "TIMING_SYNC":
            values = msg.get("timing")
            if isinstance(values, dict):
                self.set_timing(values, source=str(values.get("source", "manual")), broadcast=False)
            return True
        if mtype == "AUTO_CALIB_REQ":
            if self.role == "Alice":
                if self.is_busy():
                    # Alice dang chay phien roi (tranh bam trung Alice & Bob cung luc)
                    return True
                self.start_smart_full_calibration()
            return True
        if not str(mtype).startswith("LAT_"):
            return False
        if self.role == "Alice" and mtype == "LAT_REQUEST":
            if not self.is_busy() and self.hw_mode == "real":
                self._lat_begin_alice()
            return True
        if self.role == "Bob" and mtype == "LAT_INIT":
            self._clear_calib_pending()
            if self.hw_mode != "real":
                self._send_tcp({"type": "TASK_ABORT"})
                return True
            self._lat_open()
            self._ensure_hw_started(lambda: self._send_tcp({"type": "LAT_READY"}))
            return True
        if self._active_task != "latency":
            return True
        self._lat_timer.start(STEP_TIMEOUT_MS)
        if self.role == "Alice":
            if mtype == "LAT_READY":
                self._lat_next_probe()
            elif mtype == "LAT_ARMED" and self.hw:
                probe = msg.get("probe")
                if probe == "laser_off":
                    self.hw.enqueue_alice_laser(-1, 0, settle_s=0.0)
                elif probe == "laser_on":
                    self.hw.enqueue_alice_laser(-1, self.laser_pwm, settle_s=0.0)
                elif probe == "alice_servo":
                    self.hw.enqueue_alice_timed_angle(90)
            elif mtype == "LAT_RESULT":
                ms = msg.get("ms")
                probe = str(msg.get("probe"))
                if probe in LAT_REPEAT_PROBES:
                    samples = self._lat_repeat_samples.setdefault(probe, [])
                    onsets = self._lat_repeat_onsets.setdefault(probe, [])
                    if ms is not None:
                        samples.append(float(ms))
                    if msg.get("onset") is not None:
                        onsets.append(float(msg["onset"]))
                    tries_key = f"__tries_{probe}"
                    tries = int(self._lat_repeat_samples.get(tries_key, [0])[0]) + 1
                    self._lat_repeat_samples[tries_key] = [tries]
                    if tries < LAT_REPEATS:
                        if probe == "laser_off" and self.hw:
                            self._lat_laser_cb = self._lat_next_probe
                            self.hw.enqueue_alice_laser(0, self.laser_pwm, settle_s=0.70)
                            return True
                        if probe == "laser_on" and self.hw:
                            self._lat_laser_cb = self._lat_next_probe
                            self.hw.enqueue_alice_laser(0, 0, settle_s=0.70)
                            return True
                        self._lat_next_probe()
                        return True
                    self._lat_results[probe] = float(statistics.median(samples)) if samples else None
                    if onsets:
                        self._lat_onsets[probe] = float(statistics.median(onsets))
                else:
                    self._lat_results[probe] = None if ms is None else float(ms)
                    if msg.get("onset") is not None:
                        self._lat_onsets[probe] = float(msg["onset"])
                self._lat_idx += 1
                self._lat_next_probe()
        else:
            if mtype == "LAT_PROBE" and self.hw:
                probe = str(msg.get("probe"))
                p_idx = PROBES.index(probe) if probe in PROBES else 0
                self.progress_changed.emit(p_idx + 1, len(PROBES), PROBE_LABELS[probe])
                self.calib_step_detail.emit(
                    f"Chặng 1/2 · {PROBE_LABELS[probe]}",
                    (p_idx + 0.5) / max(1, len(PROBES)),
                )
                self.hw.enqueue_bob_latency(probe, int(msg.get("window_ms", 1800)) / 1000.0)
            elif mtype == "LAT_DONE":
                self._lat_complete(clamp_timing(msg.get("timing")))
        return True
