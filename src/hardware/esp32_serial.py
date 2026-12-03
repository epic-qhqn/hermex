"""Module GIAO TIẾP PHẦN CỨNG cho dự án Hermex."""

import queue
import threading
import time
from dataclasses import dataclass
from typing import List, Optional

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
    raw_line: str        # dòng text thô gốc, vd "LDR:512"


class SerialManager:

    VALID_SERVO_ANGLES = (0, 45, 90, 135)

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
            time.sleep(2.0)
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
        """Dừng luồng đọc nền (nếu đang chạy) rồi đóng kết nối Serial một cách an toàn."""
        self.stop_listening()
        if self._conn is not None and self._conn.is_open:
            self._conn.close()
            logger.info("Đã đóng kết nối Serial tại %s", self.port)
        self._conn = None

    def is_connected(self) -> bool:
        """Kiểm tra nhanh kết nối Serial hiện có đang mở hay không."""
        return self._conn is not None and self._conn.is_open

    def send_servo_angle(self, angle: int) -> None:
        if angle not in self.VALID_SERVO_ANGLES:
            raise ValueError(
                f"Góc {angle} không hợp lệ. Chỉ chấp nhận một trong: {self.VALID_SERVO_ANGLES}"
            )

        if not self.is_connected():
            raise SerialNotConnectedError(
                "Chưa kết nối tới ESP32 - gọi connect() trước khi gửi lệnh Servo."
            )

        command = f"SERVO:{angle}\n".encode("utf-8")

        with self._write_lock:
            try:
                self._conn.write(command)
                self._conn.flush()  # đẩy dữ liệu đi ngay, không chờ buffer đầy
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
        """Báo hiệu dừng luồng đọc nền và ĐỢI (join) nó kết thúc hẳn trước khi trả về."""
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
            return  # dòng trắng, không cần xử lý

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
