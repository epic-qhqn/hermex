"""Giao tiep phan cung ESP32-C3 that (Servo + Laser PWM S8050) & Sa ban ao Malus."""
import math
import queue
import random
import statistics
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QThread, pyqtSignal
import serial
import serial.tools.list_ports

from .app_logger import log_event
from .calibration import bob_physical_angle
from .latency import response_times, settle_time_ms
from .qkd_engine import DEFAULT_LASER_PWM, pwm_to_visual_brightness


_PORT_LOCKS: Dict[str, "threading.Lock"] = {}


def _port_lock(port: str) -> "threading.Lock":
    """Moi cong COM chi cho 1 luong dung tai 1 thoi diem (Windows khong cho mo 2 lan)."""
    return _PORT_LOCKS.setdefault(str(port), threading.Lock())


class SerialConnectionError(Exception):
    pass


class SerialNotConnectedError(Exception):
    pass


def friendly_hw_error(port: str, exc: BaseException) -> str:
    """Doi loi Serial/Windows thanh cau tieng Viet de hieu, khong lo ma loi tho cho hoc sinh."""
    if isinstance(exc, (SerialConnectionError, SerialNotConnectedError)):
        return str(exc)
    where = f" ở cổng {port}" if port else ""
    raw = str(exc).lower()
    if "denied" in raw or "busy" in raw or "13" in raw.split():
        return f"Mạch{where} đang bị chương trình khác giữ. Đóng Arduino IDE hoặc Serial Monitor rồi thử lại."
    return f"Mất kết nối với mạch ESP32{where}. Cắm lại cáp USB-C rồi bấm Quét lại nhé."


def list_available_ports() -> List[str]:
    return [p.device for p in serial.tools.list_ports.comports()]


def open_serial_no_reset(
    port: str,
    baudrate: int = 115200,
    timeout: float = 1.0,
    write_timeout: float = 1.5,
) -> serial.Serial:
    """Mo cong Serial ma khong keo DTR/RTS lam ESP32-C3 tu reset khi mo/dong."""
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baudrate
    ser.timeout = timeout
    ser.write_timeout = write_timeout
    ser.dtr = False
    ser.rts = False
    ser.open()
    return ser


def probe_esp32_port(port_name: str, baudrate: int = 115200) -> Tuple[Optional[str], bool]:
    ser = None
    lock = _port_lock(port_name)
    if not lock.acquire(timeout=1.0):
        return None, False
    try:
        ser = open_serial_no_reset(port_name, baudrate, timeout=0.6, write_timeout=1.0)
        time.sleep(0.25)
        ser.reset_input_buffer()

        # Thu giao thuc v2 truoc (khong lam lac Servo); neu im lang, cho them 0.8s phong mach vua khoi dong
        for attempt in range(2):
            ser.write(b"VER\n")
            ser.flush()
            deadline = time.monotonic() + (0.9 if attempt == 0 else 1.2)
            saw_err = False
            while time.monotonic() < deadline:
                raw = ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="ignore").strip()
                if line.startswith("VER:ALICE"):
                    return "alice", True
                if line.startswith("VER:BOB"):
                    return "bob", True
                if line.startswith("ERR:"):
                    saw_err = True
                    break
            if saw_err:
                break
            if attempt == 0:
                time.sleep(0.8)
                ser.reset_input_buffer()

        # Fallback v1
        ser.reset_input_buffer()
        ser.write(b"0\n")
        ser.flush()

        role = None
        deadline = time.monotonic() + 2.2
        while time.monotonic() < deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if line.startswith("OK:"):
                role = "alice"
                break
            if line.startswith("LDR:"):
                role = "bob"
                break

        if role is None:
            log_event("HW", f"probe {port_name}: unknown firmware", verbose=True)
            return None, False

        supports_ext = False
        if role == "bob":
            ser.reset_input_buffer()
            ser.write(b"R\n")
            ser.flush()
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("LDR:"):
                    supports_ext = True
                    break
        else:
            ser.reset_input_buffer()
            ser.write(b"L:0\n")
            ser.flush()
            deadline = time.monotonic() + 1.2
            while time.monotonic() < deadline:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("LASER:"):
                    supports_ext = True
                    break
                if line.startswith("ERR:"):
                    break
        return role, supports_ext
    except Exception:
        return None, False
    finally:
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass
        lock.release()


def auto_detect_esp32_ports(baudrate: int = 115200, should_stop: Optional[Callable[[], bool]] = None) -> Dict[str, object]:
    result: Dict[str, object] = {
        "alice": None,
        "bob": None,
        "alice_pwm": False,
        "bob_f1": False,
        "ports": list_available_ports(),
    }
    for port in result["ports"]:  # type: ignore[union-attr]
        if should_stop is not None and should_stop():
            break
        role, ext = probe_esp32_port(str(port), baudrate=baudrate)
        if role == "alice" and result["alice"] is None:
            result["alice"] = port
            result["alice_pwm"] = ext
        elif role == "bob" and result["bob"] is None:
            result["bob"] = port
            result["bob_f1"] = ext
    return result


class SyncESP32Board:
    """Giao tiep Serial dong bo voi ESP32-C3 Alice (Servo GPIO4 + Laser S8050 GPIO3) va Bob (Servo GPIO4 + LM393 GPIO1)."""

    def __init__(
        self,
        port: str,
        baudrate: int = 115200,
        timeout: float = 2.0,
        servo_trim: int = 0,
        bob_mirror: bool = True,
    ):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.servo_trim = max(-15, min(15, int(servo_trim)))
        self.bob_mirror = bool(bob_mirror)
        self._ser: Optional[serial.Serial] = None
        self._held_lock: Optional[threading.Lock] = None
        self.supports_f1 = False
        self.supports_laser_pwm = False
        self.supports_v2 = False
        self.firmware_version = ""

    def connect(
        self,
        detect_f1: bool = False,
        detect_laser_pwm: bool = False,
        wait_boot_s: float = 0.25,
    ) -> None:
        lock = _port_lock(self.port)
        if not lock.acquire(timeout=4.0):
            raise SerialConnectionError(f"Cổng {self.port} đang được chức năng khác sử dụng.")
        self._held_lock = lock
        try:
            self._ser = open_serial_no_reset(
                self.port, self.baudrate, timeout=self.timeout, write_timeout=1.5
            )
            log_event("HW", f"serial OPEN {self.port} @ {self.baudrate} (no-reset)")
        except Exception as e:
            self._release_port()
            log_event("ERR", f"serial OPEN FAILED {self.port}: {e}", level="ERROR")
            raise SerialConnectionError(f"Không mở được cổng {self.port}. Rút cắm lại cáp USB-C rồi bấm Quét lại.") from e
        if wait_boot_s > 0:
            time.sleep(wait_boot_s)
        self._ser.reset_input_buffer()

        ver_line = self._probe_v2_version()
        if not ver_line:
            time.sleep(1.2)
            self._ser.reset_input_buffer()
            ver_line = self._probe_v2_version()
        if ver_line:
            self.supports_v2 = True
            self.firmware_version = ver_line
            upper = ver_line.upper()
            if "BOB" in upper:
                self.supports_f1 = True
            if "ALICE" in upper:
                self.supports_laser_pwm = True
            self.supports_v2 = True
            return

        if detect_f1:
            self.supports_f1 = self._probe_fast_read()
        if detect_laser_pwm:
            self.supports_laser_pwm = self._probe_laser_pwm()

    def disconnect(self, send_stop: bool = True) -> None:
        if self._ser is not None:
            if send_stop and self.supports_v2:
                try:
                    if self._ser.is_open:
                        self._ser.write(b"STOP\n")
                        self._ser.flush()
                except Exception:
                    pass
            try:
                self._ser.dtr = False
                self._ser.rts = False
            except Exception:
                pass
            try:
                self._ser.close()
            except Exception:
                pass
            log_event("HW", f"serial CLOSE {self.port} send_stop={send_stop}", verbose=True)
            self._ser = None
        self._release_port()

    def _release_port(self) -> None:
        if self._held_lock is not None:
            self._held_lock.release()
            self._held_lock = None

    def _probe_v2_version(self) -> str:
        try:
            ser = self._require()
            ser.reset_input_buffer()
            ser.write(b"VER\n")
            ser.flush()
            deadline = time.monotonic() + 0.9
            while time.monotonic() < deadline:
                raw = ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="ignore").strip()
                if line.startswith("VER:"):
                    return line
                if line.startswith("ERR:"):
                    return ""
            return ""
        except Exception:
            return ""

    def send_stop(self) -> None:
        if self._ser is None or not self._ser.is_open:
            return
        try:
            self._ser.write(b"STOP\n")
            self._ser.flush()
        except Exception:
            pass

    def get_stat(self) -> str:
        ser = self._require()
        ser.reset_input_buffer()
        ser.write(b"STAT\n")
        ser.flush()
        return self._read_matching("STAT:", max_wait_s=1.5)

    def read_bob_stats(self) -> Dict[str, int]:
        ser = self._require()
        ser.reset_input_buffer()
        ser.write(b"RS\n")
        ser.flush()
        line = self._read_matching("LDR_STAT:", max_wait_s=1.5)
        parts = line.split(":", 1)[1].split(",")
        return {
            "mean": int(parts[0]),
            "min": int(parts[1]),
            "max": int(parts[2]),
            "spread": int(parts[3]),
        }

    def detach_servo(self) -> str:
        ser = self._require()
        ser.reset_input_buffer()
        ser.write(b"DETACH\n")
        ser.flush()
        return self._read_matching("DETACHED", max_wait_s=1.5)

    def set_anti_backlash(self, enabled: bool) -> str:
        ser = self._require()
        ser.reset_input_buffer()
        ser.write(b"BL:1\n" if enabled else b"BL:0\n")
        ser.flush()
        return self._read_matching("BL:", max_wait_s=1.5)

    def set_laser_watchdog(self, seconds: int) -> str:
        sec = max(0, min(600, int(seconds)))
        ser = self._require()
        ser.reset_input_buffer()
        ser.write(f"WD:{sec}\n".encode("ascii"))
        ser.flush()
        return self._read_matching("WD:", max_wait_s=1.5)

    def _require(self) -> serial.Serial:
        if self._ser is None or not self._ser.is_open:
            raise SerialNotConnectedError(f"Cổng {self.port} chưa kết nối.")
        return self._ser

    def _read_matching(self, prefix: str, max_wait_s: float = 3.5) -> str:
        ser = self._require()
        deadline = time.monotonic() + max_wait_s
        while time.monotonic() < deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if line.startswith(prefix):
                return line
            if line.startswith("ERR:"):
                raise SerialConnectionError(f"Mạch ESP32 báo lỗi ({line}).")
        raise SerialConnectionError(f"Mạch ở cổng {self.port} không trả lời. Kiểm tra cáp hoặc nạp lại chương trình cho mạch.")

    def _probe_fast_read(self) -> bool:
        try:
            ser = self._require()
            ser.reset_input_buffer()
            ser.write(b"R\n")
            ser.flush()
            self._read_matching("LDR:", max_wait_s=1.2)
            return True
        except Exception:
            return False

    def _probe_laser_pwm(self) -> bool:
        try:
            ser = self._require()
            ser.reset_input_buffer()
            ser.write(b"L:0\n")
            ser.flush()
            self._read_matching("LASER:", max_wait_s=1.2)
            return True
        except Exception:
            return False

    def send_alice_angle(self, angle: int, settle_s: float = 0.04) -> int:
        ser = self._require()
        ang = max(0, min(180, int(angle) + self.servo_trim))
        ser.reset_input_buffer()
        ser.write(f"{ang}\n".encode("ascii"))
        ser.flush()
        line = self._read_matching("OK:", max_wait_s=4.5)
        if settle_s > 0:
            time.sleep(settle_s)
        return int(line.split(":", 1)[1])

    def set_alice_laser(self, pwm: int) -> int:
        """Bat/tat/chinh PWM Laser qua S8050 (GPIO3, 0..255). Tuong thich an toan firmware cu."""
        val = max(0, min(255, int(pwm)))
        if not self.supports_laser_pwm:
            return val
        ser = self._require()
        ser.reset_input_buffer()
        ser.write(f"L:{val}\n".encode("ascii"))
        ser.flush()
        line = self._read_matching("LASER:", max_wait_s=1.5)
        return int(line.split(":", 1)[1])

    def read_bob_fast(self) -> int:
        ser = self._require()
        ser.write(b"R\n")
        ser.flush()
        line = self._read_matching("LDR:", max_wait_s=1.5)
        return int(line.split(":", 1)[1])

    def read_bob_median_fast(self, n_samples: int = 5) -> int:
        samples = []
        for idx in range(max(1, n_samples)):
            samples.append(self.read_bob_fast())
            if idx < n_samples - 1:
                time.sleep(0.012)
        return int(round(statistics.median(samples)))

    def measure_bob_median(self, angle: int, wait_ms: int = 300, n_samples: int = 5) -> int:
        ser = self._require()
        ang = bob_physical_angle(angle, self.servo_trim, self.bob_mirror)
        w = max(0, min(5000, int(wait_ms)))
        ser.reset_input_buffer()
        if self.supports_f1:
            ser.write(f"{ang},{w}\n".encode("ascii"))
        else:
            ser.write(f"{ang}\n".encode("ascii"))
        ser.flush()
        first = int(self._read_matching("LDR:", max_wait_s=max(4.5, w / 1000.0 + 3.5)).split(":", 1)[1])
        samples = [first]
        if self.supports_f1 and n_samples > 1:
            for _ in range(n_samples - 1):
                time.sleep(0.012)
                samples.append(self.read_bob_fast())
        return int(round(statistics.median(samples)))


# ----------------------------------------------------------------------
# MO PHONG VAT LY SA BAN QUANG HOC (VIRTUAL BENCH + PWM LASER)
# ----------------------------------------------------------------------

VIRTUAL_AMBIENT_PRESETS = {
    "dark":      {"label": "Phòng tối (Lab)",        "i_dark": 3650.0, "noise": 10.0},
    "classroom": {"label": "Phòng học bật đèn trần", "i_dark": 2960.0, "noise": 18.0},
    "hall":      {"label": "Hội trường sáng mạnh",   "i_dark": 2380.0, "noise": 28.0},
}

VIRTUAL_CHANNEL_ITEMS = [
    ("clean",    "Đường truyền sạch (Đèn Xanh)"),
    ("plastic",  "Tấm nhựa trong không phân cực (Đối chứng · Xanh)"),
    ("obstacle", "Vật cản đục - Tay / Giấy che tia (Đèn Vàng)"),
    ("eve_22.5", "Kính nghe lén Eve 22,5° - Góc điểm mù (Đèn Đỏ)"),
    ("eve_45",   "Kính nghe lén Eve 45° (Đèn Đỏ)"),
    ("eve_67.5", "Kính nghe lén Eve 67,5° (Đèn Đỏ)"),
    ("eve_90",   "Kính nghe lén Eve 90° (Đèn Đỏ)"),
    ("eve_0",    "Kính nghe lén Eve 0° (Đèn Đỏ)"),
]


class VirtualBenchConfig:
    """Trang thai vat ly cua sa ban ao (dieu khien truc tiep tu giao dien)."""

    def __init__(self):
        self.ambient_mode: str = "classroom"
        self.channel_item: str = "clean"
        self.laser_on: bool = True
        self.laser_pwm: int = DEFAULT_LASER_PWM
        self.alice_angle: float = 0.0
        self.bob_angle: float = 0.0

    def compute_adc(
        self,
        alice_angle: Optional[float] = None,
        bob_angle: Optional[float] = None,
        laser_on: Optional[bool] = None,
        laser_pwm: Optional[int] = None,
    ) -> int:
        amb = VIRTUAL_AMBIENT_PRESETS.get(self.ambient_mode, VIRTUAL_AMBIENT_PRESETS["classroom"])
        i_dark = amb["i_dark"]
        noise = amb["noise"]
        use_laser = self.laser_on if laser_on is None else laser_on
        pwm = self.laser_pwm if laser_pwm is None else max(0, min(255, int(laser_pwm)))
        a_deg = self.alice_angle if alice_angle is None else float(alice_angle)
        b_deg = self.bob_angle if bob_angle is None else float(bob_angle)

        if not use_laser or pwm <= 0:
            val = i_dark + random.gauss(0.0, noise * 0.7)
            return max(120, min(4095, int(round(val))))

        leak = 0.035
        a_eff = a_deg + random.gauss(0.0, 1.2)
        b_eff = b_deg + random.gauss(0.0, 1.2)

        item = self.channel_item
        if item == "obstacle":
            trans = 0.02 + random.uniform(0.0, 0.02)
        elif item == "plastic":
            c2 = math.cos(math.radians(a_eff - b_eff)) ** 2
            trans = 0.875 * (leak + (1.0 - leak) * c2)
        elif item.startswith("eve_"):
            eve_deg = float(item.split("_", 1)[1])
            t1 = leak + (1.0 - leak) * (math.cos(math.radians(a_eff - eve_deg)) ** 2)
            t2 = leak + (1.0 - leak) * (math.cos(math.radians(eve_deg - b_eff)) ** 2)
            trans = 0.91 * t1 * t2
        else:
            c2 = math.cos(math.radians(a_eff - b_eff)) ** 2
            trans = leak + (1.0 - leak) * c2

        if pwm <= 1:
            pwm_scale = 0.90
        elif pwm <= 5:
            pwm_scale = 0.90 + 0.05 * ((pwm - 1) / 4.0)
        else:
            pwm_scale = 0.95 + 0.05 * ((pwm - 5) / 250.0)
        g_dark = 4095.0 / max(150.0, i_dark)
        g_laser_max = 4.2 * pwm_scale
        g_total = g_dark + g_laser_max * max(0.0, trans)
        adc_ideal = 4095.0 / g_total
        adc_noisy = adc_ideal + random.gauss(0.0, noise)
        return max(120, min(4095, int(round(adc_noisy))))


class AutoDetectComWorker(QThread):
    finished_detect = pyqtSignal(dict)
    error_occurred = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop_flag = False

    def request_stop(self):
        self._stop_flag = True

    def run(self):
        try:
            res = auto_detect_esp32_ports(should_stop=lambda: self._stop_flag)
            if not self._stop_flag:
                self.finished_detect.emit(res)
        except Exception as e:
            self.error_occurred.emit(friendly_hw_error("", e))


class DarkMeasureWorker(QThread):
    finished_dark = pyqtSignal(float, float)
    progress_sample = pyqtSignal(int, int, int)
    error_occurred = pyqtSignal(str)

    def __init__(
        self,
        port: str,
        samples: int = 15,
        virtual_cfg: Optional[VirtualBenchConfig] = None,
        servo_trim: int = 0,
        bob_mirror: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.port = port
        self.samples = samples
        self.virtual_cfg = virtual_cfg
        self.servo_trim = max(-15, min(15, int(servo_trim)))
        self.bob_mirror = bool(bob_mirror)

    def run(self):
        if self.virtual_cfg is not None:
            vals: List[int] = []
            for i in range(self.samples):
                v = self.virtual_cfg.compute_adc(laser_on=False)
                vals.append(v)
                self.progress_sample.emit(i + 1, self.samples, v)
                time.sleep(0.04)
            med = float(statistics.median(vals))
            sd = float(statistics.stdev(vals)) if len(vals) > 1 else 0.0
            self.finished_dark.emit(round(med, 2), round(sd, 2))
            return

        board = SyncESP32Board(self.port, servo_trim=self.servo_trim)
        board.bob_mirror = self.bob_mirror
        try:
            board.connect(detect_f1=True)
            board.measure_bob_median(0, wait_ms=180, n_samples=1)
            vals = []
            for i in range(self.samples):
                v = board.read_bob_fast()
                vals.append(v)
                self.progress_sample.emit(i + 1, self.samples, v)
                if i < self.samples - 1:
                    time.sleep(0.03)
            med = float(statistics.median(vals))
            sd = float(statistics.stdev(vals)) if len(vals) > 1 else 0.0
            self.finished_dark.emit(round(med, 2), round(sd, 2))
        except Exception as e:
            self.error_occurred.emit(friendly_hw_error(self.port, e))
        finally:
            board.disconnect()


class LiveLdrMonitorWorker(QThread):
    adc_sample = pyqtSignal(int)
    error_occurred = pyqtSignal(str)

    def __init__(
        self,
        port: str,
        virtual_cfg: Optional[VirtualBenchConfig] = None,
        servo_trim: int = 0,
        bob_mirror: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.port = port
        self.virtual_cfg = virtual_cfg
        self.servo_trim = max(-15, min(15, int(servo_trim)))
        self.bob_mirror = bool(bob_mirror)
        self._stop_flag = False

    def stop(self):
        self._stop_flag = True
        self.wait(1500)

    def run(self):
        if self.virtual_cfg is not None:
            while not self._stop_flag:
                self.adc_sample.emit(self.virtual_cfg.compute_adc())
                for _ in range(5):
                    if self._stop_flag:
                        break
                    time.sleep(0.02)
            return

        board = SyncESP32Board(self.port, servo_trim=self.servo_trim)
        board.bob_mirror = self.bob_mirror
        try:
            board.connect(detect_f1=True)
            if self._stop_flag:
                return
            while not self._stop_flag:
                val = board.read_bob_fast() if board.supports_f1 else board.measure_bob_median(0, wait_ms=60, n_samples=1)
                if not self._stop_flag:
                    self.adc_sample.emit(val)
                for _ in range(5):
                    if self._stop_flag:
                        break
                    time.sleep(0.02)
        except Exception as e:
            if not self._stop_flag:
                self.error_occurred.emit(friendly_hw_error(self.port, e))
        finally:
            board.disconnect()


class HardwareSessionWorker(QThread):
    """Worker dieu khien phan cung suot phien (ho tro Servo mem + Laser PWM S8050 + do ADC_dark/ADC_light)."""

    board_ready = pyqtSignal(bool)
    alice_angle_done = pyqtSignal(int)
    alice_laser_done = pyqtSignal(int, int)   # round_idx, pwm
    bob_measure_done = pyqtSignal(int, int)   # round_idx, adc_median
    bob_dark_done = pyqtSignal(int, int)      # round_idx, adc_dark_median
    error_occurred = pyqtSignal(str)
    lat_armed = pyqtSignal(str)               # Bob da ghi xong muc nen, cho Alice tac dong
    lat_measured = pyqtSignal(str, float, float)  # probe, ms (-1 = khong thay tin hieu doi), luc bat dau doi
    lat_ramp = pyqtSignal(float)              # Alice: thoi gian tu luc gui goc den khi mach bao OK

    def __init__(
        self,
        port: str,
        role: str,
        virtual_cfg: Optional[VirtualBenchConfig] = None,
        servo_trim: int = 0,
        bob_mirror: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.port = port
        self.role = role
        self.virtual_cfg = virtual_cfg
        self.servo_trim = max(-15, min(15, int(servo_trim)))
        self.bob_mirror = bool(bob_mirror)
        self.supports_laser_pwm = True if virtual_cfg is not None else False
        self.supports_v2 = True if virtual_cfg is not None else False
        self.last_dark_sd: float = 0.0
        self.cmd_queue: "queue.Queue[tuple]" = queue.Queue()
        self._stop_flag = False
        self.light_settle_s = 0.06

    def enqueue_alice_angle(self, round_idx: int, angle: int, settle_s: float = 0.04):
        self.cmd_queue.put(("alice", round_idx, angle, settle_s))

    def enqueue_alice_laser(self, round_idx: int, pwm: int, settle_s: float = 0.03):
        self.cmd_queue.put(("alice_laser", round_idx, pwm, settle_s))

    def enqueue_bob_move_and_dark(
        self,
        round_idx: int,
        angle: int,
        wait_ms: int,
        n_samples: int = 5,
        sim_alice_angle: Optional[int] = None,
    ):
        """Xoay servo Bob, cho on dinh wait_ms (mac dinh 300ms), roi doc ADC_dark luc Laser dang tat."""
        self.cmd_queue.put(("bob_dark", round_idx, angle, wait_ms, n_samples, sim_alice_angle))

    def enqueue_bob_light(
        self,
        round_idx: int,
        angle: int,
        n_samples: int = 5,
        sim_alice_angle: Optional[int] = None,
        sim_pwm: int = 255,
    ):
        """Doc ADC_light sau khi Alice bat Laser (khong xoay them)."""
        self.cmd_queue.put(("bob_light", round_idx, angle, n_samples, sim_alice_angle, sim_pwm))

    def enqueue_bob_measure(
        self,
        round_idx: int,
        angle: int,
        wait_ms: int,
        n_samples: int = 5,
        sim_alice_angle: Optional[int] = None,
    ):
        """Tuong thich che do doc 1 lan (firmware cu hoac khong chop tat Laser)."""
        self.cmd_queue.put(("bob", round_idx, angle, wait_ms, n_samples, sim_alice_angle))

    def enqueue_alice_timed_angle(self, angle: int):
        self.cmd_queue.put(("alice_timed", angle))

    def enqueue_bob_latency(self, probe: str, window_s: float):
        self.cmd_queue.put(("latency", probe, window_s))

    def _trace(self, board: "SyncESP32Board", seconds: float) -> List[Tuple[float, int]]:
        t0 = time.monotonic()
        out: List[Tuple[float, int]] = []
        while not self._stop_flag and time.monotonic() - t0 < seconds:
            v = board.read_bob_fast()
            out.append(((time.monotonic() - t0) * 1000.0, v))
            time.sleep(0.004)
        return out

    def _run_latency(self, board: "SyncESP32Board", probe: str, window_s: float):
        if not board.supports_f1:
            raise SerialConnectionError("Mạch Bob đang chạy bản cũ, hãy nạp bản mới để đo độ trễ.")
        if probe == "bob_servo":
            results = []
            board.measure_bob_median(0, wait_ms=900, n_samples=1)
            for angle in (45, 0):
                before = board.read_bob_median_fast(5)
                board.measure_bob_median(angle, wait_ms=0, n_samples=1)
                results.append(settle_time_ms(before, self._trace(board, 1.2)))
            good = [r for r in results if r is not None]
            self.lat_measured.emit(probe, max(good) if good else -1.0, 0.0)
            return
        baseline = [v for _, v in self._trace(board, 0.2)]
        self.lat_armed.emit(probe)
        times = response_times(baseline, self._trace(board, window_s))
        onset, value = times if times is not None else (0.0, -1.0)
        self.lat_measured.emit(probe, value, onset)

    def stop(self):
        self._stop_flag = True
        self.cmd_queue.put(("stop",))
        self.wait(2500)

    def run(self):
        if self.virtual_cfg is not None:
            time.sleep(0.08)
            self.supports_laser_pwm = True
            self.supports_v2 = True
            self.board_ready.emit(True)
            while not self._stop_flag:
                try:
                    task = self.cmd_queue.get(timeout=0.15)
                except queue.Empty:
                    continue
                kind = task[0]
                if kind == "stop":
                    break
                if kind == "alice":
                    _, r_idx, angle, _ = task
                    self.virtual_cfg.alice_angle = float(angle)
                    time.sleep(0.015)
                    self.alice_angle_done.emit(r_idx)
                elif kind == "alice_laser":
                    _, r_idx, pwm, _ = task
                    self.virtual_cfg.laser_pwm = max(0, min(255, int(pwm)))
                    self.virtual_cfg.laser_on = pwm > 0
                    time.sleep(0.010)
                    self.alice_laser_done.emit(r_idx, int(pwm))
                elif kind == "bob_dark":
                    _, r_idx, angle, _wait_ms, n_samples, sim_a = task
                    self.virtual_cfg.bob_angle = float(angle)
                    if sim_a is not None:
                        self.virtual_cfg.alice_angle = float(sim_a)
                    time.sleep(0.015)
                    vals = [self.virtual_cfg.compute_adc(laser_on=False) for _ in range(max(1, n_samples))]
                    self.last_dark_sd = round(float(statistics.stdev(vals)), 2) if len(vals) > 1 else 0.0
                    self.bob_dark_done.emit(r_idx, int(round(statistics.median(vals))))
                elif kind == "bob_light":
                    _, r_idx, angle, n_samples, sim_a, sim_pwm = task
                    self.virtual_cfg.bob_angle = float(angle)
                    if sim_a is not None:
                        self.virtual_cfg.alice_angle = float(sim_a)
                    time.sleep(0.015)
                    vals = [
                        self.virtual_cfg.compute_adc(
                            alice_angle=self.virtual_cfg.alice_angle,
                            bob_angle=float(angle),
                            laser_on=True,
                            laser_pwm=sim_pwm,
                        )
                        for _ in range(max(1, n_samples))
                    ]
                    self.bob_measure_done.emit(r_idx, int(round(statistics.median(vals))))
                elif kind == "bob":
                    _, r_idx, angle, _wait_ms, n_samples, sim_a = task
                    self.virtual_cfg.bob_angle = float(angle)
                    if sim_a is not None:
                        self.virtual_cfg.alice_angle = float(sim_a)
                    time.sleep(0.020)
                    vals = [
                        self.virtual_cfg.compute_adc(
                            alice_angle=self.virtual_cfg.alice_angle,
                            bob_angle=float(angle),
                            laser_on=True,
                        )
                        for _ in range(max(1, n_samples))
                    ]
                    self.bob_measure_done.emit(r_idx, int(round(statistics.median(vals))))
            return

        board = SyncESP32Board(self.port, servo_trim=self.servo_trim)
        board.bob_mirror = self.bob_mirror
        try:
            board.connect(detect_f1=(self.role == "Bob"), detect_laser_pwm=(self.role == "Alice"))
            self.supports_laser_pwm = board.supports_laser_pwm
            self.supports_v2 = board.supports_v2
            if self.role == "Alice":
                board.send_alice_angle(0, settle_s=0.25)
                self.board_ready.emit(board.supports_laser_pwm)
            else:
                board.measure_bob_median(0, wait_ms=200, n_samples=1)
                self.board_ready.emit(board.supports_f1)
        except Exception as e:
            self.error_occurred.emit(friendly_hw_error(self.port, e))
            return

        try:
            while not self._stop_flag:
                try:
                    task = self.cmd_queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                kind = task[0]
                if kind == "stop":
                    break
                if kind == "alice":
                    _, r_idx, angle, settle_s = task
                    board.send_alice_angle(angle, settle_s=settle_s)
                    if r_idx >= 0:
                        self.alice_angle_done.emit(r_idx)
                elif kind == "alice_laser":
                    _, r_idx, pwm, settle_s = task
                    actual = board.set_alice_laser(pwm)
                    if settle_s > 0:
                        time.sleep(settle_s)
                    self.alice_laser_done.emit(r_idx, actual)
                elif kind == "bob_dark":
                    _, r_idx, angle, wait_ms, n_samples, _sim_a = task
                    # Xoay + cho on dinh wait_ms -> doc n_samples de tinh ca trung vi va do nhieu SD that
                    first = board.measure_bob_median(angle, wait_ms=wait_ms, n_samples=1)
                    vals = [first]
                    if board.supports_f1 and n_samples > 1:
                        for _ in range(n_samples - 1):
                            if self._stop_flag:
                                break
                            time.sleep(0.025)
                            vals.append(board.read_bob_fast())
                    self.last_dark_sd = round(float(statistics.stdev(vals)), 2) if len(vals) > 1 else 0.0
                    med = int(round(statistics.median(vals)))
                    self.bob_dark_done.emit(r_idx, med)
                elif kind == "bob_light":
                    _, r_idx, _angle, n_samples, _sim_a, _sim_pwm = task
                    time.sleep(self.light_settle_s)  # cho LDR dap ung sau khi bat Laser
                    adc = board.read_bob_median_fast(n_samples=n_samples) if board.supports_f1 else board.measure_bob_median(_angle, wait_ms=80, n_samples=1)
                    self.bob_measure_done.emit(r_idx, adc)
                elif kind == "alice_timed":
                    t0 = time.monotonic()
                    board.send_alice_angle(task[1], settle_s=0.0)
                    self.lat_ramp.emit((time.monotonic() - t0) * 1000.0)
                elif kind == "latency":
                    self._run_latency(board, task[1], task[2])
                elif kind == "bob":
                    _, r_idx, angle, wait_ms, n_samples, _sim_a = task
                    adc = board.measure_bob_median(angle, wait_ms=wait_ms, n_samples=n_samples)
                    self.bob_measure_done.emit(r_idx, adc)
        except Exception as e:
            self.error_occurred.emit(friendly_hw_error(self.port, e))
        finally:
            board.disconnect(send_stop=True)


class QuickHwTestWorker(QThread):
    """Gui lenh xoay thu goc Servo hoac bat/tat PWM Laser nhanh de can chinh ban quang hoc."""

    finished_msg = pyqtSignal(bool, str)

    def __init__(
        self,
        port: str,
        role: str,
        angle: Optional[int] = None,
        laser_pwm: Optional[int] = None,
        servo_trim: int = 0,
        bob_mirror: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.port = port
        self.role = role
        self.angle = angle
        self.laser_pwm = laser_pwm
        self.servo_trim = max(-15, min(15, int(servo_trim)))
        self.bob_mirror = bool(bob_mirror)

    def run(self):
        board = SyncESP32Board(self.port, servo_trim=self.servo_trim)
        board.bob_mirror = self.bob_mirror
        try:
            board.connect(
                detect_f1=(self.role == "Bob"),
                detect_laser_pwm=(self.role == "Alice"),
                wait_boot_s=0.18,
            )
            parts = []
            if self.angle is not None:
                if self.role == "Alice":
                    actual = board.send_alice_angle(self.angle, settle_s=0.1)
                    parts.append(f"Servo Alice -> {self.angle}° (gửi {actual}°)")
                else:
                    phys = bob_physical_angle(self.angle, self.servo_trim, self.bob_mirror)
                    adc = board.measure_bob_median(self.angle, wait_ms=260, n_samples=3)
                    parts.append(f"Servo Bob -> {self.angle}° (gửi {phys}° · LDR={adc})")
            if self.laser_pwm is not None and self.role == "Alice":
                if self.laser_pwm > 0:
                    if board.supports_v2:
                        board.set_laser_watchdog(0)
                    val = board.set_alice_laser(self.laser_pwm)
                else:
                    val = board.set_alice_laser(0)
                    if board.supports_v2:
                        board.set_laser_watchdog(300)
                parts.append(f"Laser PWM={val}")
            self.finished_msg.emit(True, " · ".join(parts) or "Đã kiểm tra xong")
        except Exception as exc:
            self.finished_msg.emit(False, friendly_hw_error(self.port, exc))
        finally:
            board.disconnect(send_stop=False)
