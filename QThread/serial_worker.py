"""SerialWorker(QThread) - luong PyQt6 doc lap, chay ben duoi giao dien chinh, lien tuc doc gia tri LDR tu ESP32 qua cong Serial USB va phat tin hieu ve GUI ma khong lam dong bang (Not Responding) giao dien."""
from typing import Optional

from PyQt6.QtCore import QThread, pyqtSignal

from esp32_serial import SerialConnectionError, SerialManager

DEFAULT_SILENCE_TIMEOUT_S = 5.0


class SerialWorker(QThread):

    data_received = pyqtSignal(int)
    error_occurred = pyqtSignal(str)

    def __init__(
        self,
        port: str,
        baudrate: int = 115200,
        silence_timeout_s: float = DEFAULT_SILENCE_TIMEOUT_S,
        parent=None,
    ):
        super().__init__(parent)
        self.port = port
        self.baudrate = baudrate
        self.silence_timeout_s = silence_timeout_s
        self._manager: Optional[SerialManager] = None
        self._running = False

    def run(self):
        self._running = True
        self._manager = SerialManager(port=self.port, baudrate=self.baudrate)

        try:
            self._manager.connect()
            self._manager.start_listening()
        except SerialConnectionError as e:
            self.error_occurred.emit(f"Không kết nối được ESP32: {e}")
            return

        seconds_since_last_data = 0.0
        poll_interval_s = 0.5

        while self._running:
            reading = self._manager.get_latest_reading(timeout=poll_interval_s)

            if reading is not None:
                seconds_since_last_data = 0.0
                self.data_received.emit(reading.ldr_value)
                continue

            seconds_since_last_data += poll_interval_s

            if not self._manager.is_connected():
                self.error_occurred.emit("Mất kết nối USB với ESP32 (cổng đã đóng hoặc cáp bị rút).")
                break

            if seconds_since_last_data >= self.silence_timeout_s:
                self.error_occurred.emit(
                    f"Không nhận được dữ liệu LDR nào trong {self.silence_timeout_s:.0f}s - "
                    f"nghi ngờ cáp USB bị rút hoặc ESP32 bị treo."
                )
                break

        if self._manager.is_connected():
            self._manager.disconnect()

    def stop(self):
        """Goi TU LUONG CHINH (GUI) de dung luong doc mot cach an toan."""
        self._running = False
        self.wait(2000)
