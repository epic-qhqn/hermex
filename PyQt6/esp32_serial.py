"""Giao tiep Serial voi ESP32-C3 (Alice gui goc Servo, Bob doc LDR)."""

import logging
import queue
import statistics
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import serial
import serial.tools.list_ports

from config import SERIAL_CONFIG
from src.utils.logger import get_logger

logger = get_logger("hardware.esp32_serial")


class SerialConnectionError(Exception):
    pass


class SerialNotConnectedError(Exception):
    pass


@dataclass
class SensorReading:
    ldr_value: int
    timestamp: float
    raw_line: str


class SerialManager:
    VALID_SERVO_ANGLES = tuple(range(0, 181, 15))
    MIN_SERVO_ANGLE = 0
    MAX_SERVO_ANGLE = 180

    def __init__(
        self,
        port: str = SERIAL_CONFIG["COM_PORT"],
        baudrate: int = SERIAL_CONFIG["BAUD_RATE"],
        timeout: float = SERIAL_CONFIG["SERIAL_TIMEOUT"],
        write_timeout: float = 1.0,
        queue_maxsize: int = 200,
    ):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.write_timeout = write_timeout

        self._conn: Optional[serial.Serial] = None
        self._read_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self.data_queue: "queue.Queue[SensorReading]" = queue.Queue(maxsize=queue_maxsize)
        self._write_lock = threading.Lock()

    def connect(self) -> None:
        try:
            self._conn = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=self.timeout,
                write_timeout=self.write_timeout,
            )
            time.sleep(2.0)  # doi ESP32 reset sau khi mo cong USB CDC
            logger.info("Đã kết nối ESP32 tại %s (baudrate=%s)", self.port, self.baudrate)

        except serial.SerialException as e:
            logger.error("Không thể mở cổng %s: %s", self.port, e)
            raise SerialConnectionError(
                f"Không thể kết nối tới cổng {self.port}. Kiểm tra: "
                f"(1) ESP32 đã cắm cáp USB chưa, "
                f"(2) tên cổng COM có đúng không (dùng list_available_ports() để tra), "
                f"(3) cổng có đang bị phần mềm khác chiếm dụng không (vd Arduino IDE)."
            ) from e

    def disconnect(self) -> None:
        self.stop_listening()
        if self._conn is not None and self._conn.is_open:
            self._conn.close()
            logger.info("Đã đóng kết nối Serial tại %s", self.port)
        self._conn = None

    def is_connected(self) -> bool:
        return self._conn is not None and self._conn.is_open

    def send_servo_angle(self, angle: int) -> None:
        if isinstance(angle, bool) or not isinstance(angle, int) or not (self.MIN_SERVO_ANGLE <= angle <= self.MAX_SERVO_ANGLE):
            raise ValueError(
                f"Góc {angle} không hợp lệ. Chỉ chấp nhận số nguyên trong [0, 180]."
            )

        if not self.is_connected():
            raise SerialNotConnectedError(
                "Chưa kết nối tới ESP32 - gọi connect() trước khi gửi lệnh Servo."
            )

        command = f"{angle}\n".encode("utf-8")
        with self._write_lock:
            try:
                self._conn.write(command)
                self._conn.flush()
                logger.info("Đã gửi lệnh Servo: %s độ", angle)
            except serial.SerialException as e:
                logger.error("Mất kết nối khi gửi lệnh Servo: %s", e)
                raise SerialConnectionError(
                    "Mất kết nối Serial trong lúc gửi lệnh Servo "
                    "(có thể do cáp USB bị rút ra đột ngột)."
                ) from e

    def start_listening(self) -> None:
        if not self.is_connected():
            raise SerialNotConnectedError("Phải connect() trước khi start_listening().")

        if self._read_thread is not None and self._read_thread.is_alive():
            logger.warning("Luồng đọc đã đang chạy - bỏ qua yêu cầu start_listening() trùng lặp.")
            return

        self._stop_event.clear()
        self._read_thread = threading.Thread(
            target=self._read_loop,
            name="SerialReadThread",
            daemon=True,
        )
        self._read_thread.start()
        logger.info("Đã khởi động luồng đọc dữ liệu cảm biến nền.")

    def stop_listening(self) -> None:
        self._stop_event.set()
        if self._read_thread is not None and self._read_thread.is_alive():
            self._read_thread.join(timeout=self.timeout + 1.0)
        self._read_thread = None

    def _read_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                if self._conn is None or not self._conn.is_open:
                    break
                raw_bytes = self._conn.readline()
                if not raw_bytes:
                    continue
                self._handle_incoming_line(raw_bytes)
            except serial.SerialException as e:
                logger.error("Mất kết nối Serial trong luồng đọc nền: %s", e)
                break
            except Exception as e:  # noqa: BLE001
                logger.error("Lỗi không xác định trong luồng đọc Serial: %s", e)
                continue

        logger.info("Luồng đọc dữ liệu cảm biến đã dừng hẳn.")

    def _handle_incoming_line(self, raw_bytes: bytes) -> None:
        try:
            raw_line = raw_bytes.decode("utf-8", errors="strict").strip()
        except UnicodeDecodeError:
            logger.warning("Bỏ qua dòng dữ liệu lỗi encoding (nghi nhiễu tín hiệu): %r", raw_bytes)
            return

        if not raw_line:
            return

        if not raw_line.startswith("LDR:"):
            logger.warning("Bỏ qua dòng dữ liệu sai định dạng (không nhận diện được): %r", raw_line)
            return

        value_part = raw_line[len("LDR:"):]
        try:
            ldr_value = int(value_part)
        except ValueError:
            logger.warning("Bỏ qua dòng dữ liệu có giá trị LDR không hợp lệ: %r", raw_line)
            return

        reading = SensorReading(ldr_value=ldr_value, timestamp=time.time(), raw_line=raw_line)
        try:
            self.data_queue.put_nowait(reading)
        except queue.Full:
            # Uu tien du lieu moi nhat khi hang doi day
            try:
                self.data_queue.get_nowait()
                self.data_queue.put_nowait(reading)
            except queue.Empty:
                pass

    def get_latest_reading(self, timeout: Optional[float] = None) -> Optional[SensorReading]:
        try:
            if timeout is None:
                return self.data_queue.get_nowait()
            return self.data_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def drain_all_readings(self) -> List[SensorReading]:
        readings: List[SensorReading] = []
        while True:
            try:
                readings.append(self.data_queue.get_nowait())
            except queue.Empty:
                break
        return readings

    def __enter__(self) -> "SerialManager":
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.disconnect()


def list_available_ports() -> List[str]:
    ports = serial.tools.list_ports.comports()
    return [p.device for p in ports]


def probe_esp32_port(port_name: str, baudrate: int = 115200) -> Tuple[Optional[str], bool]:
    """Gui '0\\n' de nhan dien Alice ('OK:') hay Bob ('LDR:') va kiem tra ho tro F1."""
    ser = None
    try:
        ser = serial.Serial(port_name, baudrate, timeout=0.8, write_timeout=1.0)
        time.sleep(1.8)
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
            return None, False

        supports_f1 = False
        if role == "bob":
            ser.reset_input_buffer()
            ser.write(b"R\n")
            ser.flush()
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("LDR:"):
                    supports_f1 = True
                    break
        else:
            ser.reset_input_buffer()
            ser.write(b"15\n")
            ser.flush()
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if line.startswith("OK:15"):
                    supports_f1 = True
                    break
            ser.write(b"0\n")
            ser.flush()
            ser.readline()
        return role, supports_f1
    except Exception:
        return None, False
    finally:
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass


def auto_detect_esp32_ports(baudrate: int = 115200) -> Dict[str, object]:
    result: Dict[str, object] = {"alice": None, "bob": None, "bob_f1": False, "ports": list_available_ports()}
    for port in result["ports"]:  # type: ignore[union-attr]
        role, f1 = probe_esp32_port(str(port), baudrate=baudrate)
        if role == "alice" and result["alice"] is None:
            result["alice"] = port
        elif role == "bob" and result["bob"] is None:
            result["bob"] = port
            result["bob_f1"] = f1
    return result


class SyncESP32Board:
    """Ket noi dong bo tung luot cho phien BB84 giua 2 may LAN."""

    def __init__(self, port: str, baudrate: int = 115200):
        self.port = port
        self.baudrate = baudrate
        self.ser: Optional[serial.Serial] = None
        self.supports_f1 = False
        self.last_angle: Optional[int] = None

    def connect(self, detect_f1: bool = True) -> None:
        try:
            self.ser = serial.Serial(self.port, self.baudrate, timeout=1.0, write_timeout=1.0)
            time.sleep(1.8)
            self.ser.reset_input_buffer()
            if detect_f1:
                self.ser.write(b"R\n")
                self.ser.flush()
                deadline = time.monotonic() + 0.8
                while time.monotonic() < deadline:
                    line = self.ser.readline().decode("utf-8", errors="ignore").strip()
                    if line.startswith("LDR:"):
                        self.supports_f1 = True
                        break
                self.ser.reset_input_buffer()
        except serial.SerialException as e:
            raise SerialConnectionError(f"Không kết nối được ESP32 tại {self.port}: {e}") from e

    def disconnect(self) -> None:
        if self.ser is not None:
            try:
                if self.ser.is_open:
                    self.ser.close()
            except Exception:
                pass
            self.ser = None

    def _read_prefix(self, prefix: str, timeout: float = 4.0) -> str:
        if self.ser is None:
            raise SerialNotConnectedError("ESP32 chưa kết nối.")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            raw = self.ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if line.startswith("ERR:"):
                raise SerialConnectionError(f"ESP32 ({self.port}) báo lỗi: {line}")
            if line.startswith(prefix):
                return line
        raise SerialConnectionError(f"ESP32 ({self.port}) không phản hồi '{prefix}' trong {timeout}s.")

    def send_alice_angle(self, angle: int, settle_s: float = 0.35) -> None:
        if self.ser is None:
            raise SerialNotConnectedError("Alice ESP32 chưa kết nối.")
        self.ser.reset_input_buffer()
        self.ser.write(f"{angle}\n".encode("ascii"))
        self.ser.flush()
        self._read_prefix("OK:", timeout=4.0)
        if self.last_angle is None:
            wait = settle_s
        elif self.last_angle == angle:
            wait = 0.03
        else:
            wait = max(0.18, min(settle_s, settle_s * (abs(angle - self.last_angle) / 135.0) + 0.10))
        self.last_angle = angle
        if wait > 0:
            time.sleep(wait)

    def read_bob_fast(self) -> int:
        if self.ser is None:
            raise SerialNotConnectedError("Bob ESP32 chưa kết nối.")
        self.ser.reset_input_buffer()
        cmd = "R\n" if self.supports_f1 else f"{self.last_angle or 0}\n"
        self.ser.write(cmd.encode("ascii"))
        self.ser.flush()
        line = self._read_prefix("LDR:", timeout=3.0)
        return int(line.split(":", 1)[1])

    def measure_bob_median(self, angle: int, wait_ms: int = 200, n_samples: int = 5) -> int:
        if self.ser is None:
            raise SerialNotConnectedError("Bob ESP32 chưa kết nối.")
        self.ser.reset_input_buffer()
        cmd = f"{angle},{wait_ms}\n" if self.supports_f1 else f"{angle}\n"
        self.ser.write(cmd.encode("ascii"))
        self.ser.flush()
        if not self.supports_f1 and wait_ms > 200:
            time.sleep((wait_ms - 200) / 1000.0)
        line = self._read_prefix("LDR:", timeout=max(3.0, wait_ms / 1000.0 + 2.5))
        vals = [int(line.split(":", 1)[1])]
        self.last_angle = angle
        for _ in range(max(0, n_samples - 1)):
            vals.append(self.read_bob_fast())
        return int(round(statistics.median(vals)))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    print("Các cổng COM khả dụng:", list_available_ports())

    with SerialManager(port="COM5", baudrate=115200, timeout=1.0) as manager:
        manager.start_listening()
        manager.send_servo_angle(90)
        start_time = time.time()
        while time.time() - start_time < 10:
            reading = manager.get_latest_reading(timeout=0.5)
            if reading is not None:
                print(f"[{reading.timestamp:.2f}] LDR = {reading.ldr_value}")
