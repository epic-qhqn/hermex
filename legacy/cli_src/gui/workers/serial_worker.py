"""serial_worker.py - Cau noi giua SerialManager (src/hardware/esp32_serial.py) va giao dien PyQt6, chay tren mot QThread rieng."""
from PyQt6.QtCore import QThread, pyqtSignal

from src.hardware.esp32_serial import SerialConnectionError, SerialNotConnectedError


class SerialWorker(QThread):
    reading_received = pyqtSignal(object)  # phat 1 SensorReading moi nhan duoc
    connected = pyqtSignal()
    error_occurred = pyqtSignal(str)

    def __init__(self, serial_manager, parent=None):
        super().__init__(parent)
        self.serial_manager = serial_manager
        self._running = False

    def run(self):
        self._running = True

        try:
            self.serial_manager.connect()
            self.serial_manager.start_listening()
            self.connected.emit()
        except SerialConnectionError as e:
            self.error_occurred.emit(str(e))
            return

        while self._running:
            try:
                reading = self.serial_manager.get_latest_reading(timeout=0.5)
                if reading is not None:
                    self.reading_received.emit(reading)
            except SerialNotConnectedError as e:
                self.error_occurred.emit(str(e))
                break

    def stop(self):
        self._running = False
        self.serial_manager.disconnect()
        self.wait()
