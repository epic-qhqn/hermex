"""Giao dien PyQt6 cho he thong Hermex (BB84 dong bo phan cung that tren 2 may LAN)."""
import hashlib
import json
import math
import os
import queue
import random
import socket
import statistics
import struct
import sys
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional

import cv2
import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QSizePolicy, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from esp32_serial import (
    SerialConnectionError,
    SyncESP32Board,
    auto_detect_esp32_ports,
    list_available_ports,
)
from file_crypto import decrypt_bytes_aes_gcm, encrypt_file_aes_gcm, is_image_file
from qkd_logic import (
    classify_channel,
    compute_block_parities,
    compute_public_metrics,
    parity_of,
    permute_indices,
    sift_keys,
)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
ALICE_ANGLE_MAP = {("+", 0): 0, ("+", 1): 90, ("x", 0): 45, ("x", 1): 135}
BOB_ANGLE_MAP = {"+": 0, "x": 45}


def find_calib_2d_path() -> Optional[str]:
    for candidate in (
        os.path.join(ROOT_DIR, "calib_2d.json"),
        os.path.join(APP_DIR, "calib_2d.json"),
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def load_calib_2d() -> Optional[dict]:
    path = find_calib_2d_path()
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _adjust_ref_for_ambient(
    entry: dict, polarity: int, i_dark_cal: float, i_dark_session: float
) -> tuple[float, float]:
    """Bu phi tuyen cau chia ap khi polarity=-1 va anh sang phong lam giam i_dark_session."""
    i_ref_net = float(entry["i_ref_net"])
    thr_net = float(entry["threshold_net"])
    i_bright_raw = float(entry.get("i_bright_raw", 0.0))

    if (
        polarity == -1
        and i_ref_net > 0
        and i_bright_raw > 100.0
        and i_dark_cal > i_bright_raw
        and 100.0 < i_dark_session < i_dark_cal - 20.0
    ):
        g_dark_cal = 4095.0 / min(4095.0, max(100.0, i_dark_cal))
        g_dark_sess = 4095.0 / min(4095.0, max(100.0, i_dark_session))
        delta_g_room = max(0.0, g_dark_sess - g_dark_cal)
        g_bright_pred = (4095.0 / i_bright_raw) + delta_g_room
        i_bright_pred = 4095.0 / g_bright_pred if g_bright_pred > 0 else i_bright_raw
        i_ref_adj = max(max(80.0, 0.45 * i_ref_net), i_dark_session - i_bright_pred)
        scale = i_ref_adj / i_ref_net
        return i_ref_adj, thr_net * scale
    return i_ref_net, thr_net


def decode_bob_2d(
    adc_median: int, bob_angle: int, i_dark_session: float, calib: Optional[dict]
) -> tuple[int, float, int]:
    """Gan bit cho moi luot do Bob bang nguong 2D + tinh norm_L va co is_blocked."""
    entry = calib.get("per_bob_angle", {}).get(str(bob_angle)) if calib else None
    if not calib or not entry or float(entry.get("i_ref_net", 0.0)) <= 0:
        polarity = int(calib.get("polarity", -1 if i_dark_session >= 2500 else 1)) if calib else (-1 if i_dark_session >= 2500 else 1)
        span_fb = float(calib.get("global_span_net", 0.0)) if calib else 0.0
        if span_fb < 120.0:
            span_fb = 500.0 if i_dark_session >= 2500 else 1500.0
        net = polarity * (adc_median - i_dark_session)
        bob_bit = 0 if net >= (span_fb * 0.50) else 1
        norm_l = round(max(0.0, net / span_fb), 4)
        return bob_bit, norm_l, int(norm_l < 0.20)

    polarity = int(calib.get("polarity", 1))
    i_dark_cal = float(calib.get("i_dark_cal", i_dark_session))
    i_ref_net, thr_net = _adjust_ref_for_ambient(entry, polarity, i_dark_cal, i_dark_session)
    net_val = polarity * (adc_median - i_dark_session)
    t_block = float(calib.get("t_block", 0.20))

    passed_bright = net_val >= thr_net
    bob_bit = 0 if passed_bright else 1
    norm_l = (net_val / i_ref_net) if i_ref_net > 0 else 0.0
    return bob_bit, round(norm_l, 4), int(norm_l < t_block)


def cv2_image_to_qpixmap(image_bgr: np.ndarray) -> QPixmap:
    if image_bgr.ndim == 2:
        image_bgr = cv2.cvtColor(image_bgr, cv2.COLOR_GRAY2BGR)
    rgb = np.ascontiguousarray(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB))
    h, w, ch = rgb.shape
    qimg = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def bytes_to_noise_pixmap(data: bytes, width: int = 160, height: int = 160) -> QPixmap:
    """Tao anh nhieu truc quan tu byte ma hoa AES-GCM de hien thi tren khung giao dien."""
    need = width * height * 3
    if not data:
        arr = np.zeros((height, width, 3), dtype=np.uint8)
    else:
        buf = np.frombuffer(data[:need], dtype=np.uint8)
        if buf.size < need:
            reps = (need // buf.size) + 1
            buf = np.tile(buf, reps)[:need]
        arr = buf.reshape((height, width, 3))
    return cv2_image_to_qpixmap(arr)


def _send_json(sock: socket.socket, payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    sock.sendall(struct.pack(">I", len(data)) + data)


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Ket noi TCP bi dong giua chung.")
        buf.extend(chunk)
    return bytes(buf)


def _recv_json(sock: socket.socket) -> dict:
    header = _recv_exact(sock, 4)
    length = struct.unpack(">I", header)[0]
    payload = _recv_exact(sock, length)
    return json.loads(payload.decode("utf-8"))


class NetworkWorker(QThread):
    connected = pyqtSignal(str)
    message_received = pyqtSignal(dict, int)  # payload, byte_len
    error_occurred = pyqtSignal(str)
    disconnected = pyqtSignal()

    def __init__(self, role: str, bind_or_target_ip: str, port: int, parent=None):
        super().__init__(parent)
        self.role = role
        self.ip = bind_or_target_ip
        self.port = port
        self._sock: Optional[socket.socket] = None
        self._server_sock: Optional[socket.socket] = None
        self._running = False
        self._send_lock = threading.Lock()

    def run(self):
        self._running = True
        try:
            if self.role == "Alice":
                self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self._server_sock.bind((self.ip, self.port))
                self._server_sock.listen(1)
                self._sock, addr = self._server_sock.accept()
            else:
                self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._sock.settimeout(10)
                self._sock.connect((self.ip, self.port))
                self._sock.settimeout(None)
                addr = (self.ip, self.port)
            self.connected.emit(f"{addr[0]}:{addr[1]}")
        except OSError as e:
            self.error_occurred.emit(f"Không thể kết nối TCP: {e}")
            return

        while self._running:
            try:
                raw_header = _recv_exact(self._sock, 4)
                length = struct.unpack(">I", raw_header)[0]
                raw_body = _recv_exact(self._sock, length)
                msg = json.loads(raw_body.decode("utf-8"))
            except (ConnectionError, OSError, json.JSONDecodeError):
                if self._running:
                    self.disconnected.emit()
                break
            self.message_received.emit(msg, length + 4)

    def send(self, payload: dict) -> int:
        if self._sock is None:
            return 0
        with self._send_lock:
            try:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                frame = struct.pack(">I", len(data)) + data
                self._sock.sendall(frame)
                return len(frame)
            except OSError as e:
                self.error_occurred.emit(f"Lỗi gửi TCP: {e}")
                return 0

    def stop(self):
        self._running = False
        for s in (self._sock, self._server_sock):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass
        self.wait(2000)


class AutoDetectComWorker(QThread):
    finished_detect = pyqtSignal(dict)
    error_occurred = pyqtSignal(str)

    def run(self):
        try:
            self.finished_detect.emit(auto_detect_esp32_ports())
        except Exception as e:
            self.error_occurred.emit(str(e))


class DarkMeasureWorker(QThread):
    finished_dark = pyqtSignal(float, float)
    error_occurred = pyqtSignal(str)

    def __init__(self, port: str, samples: int = 15, parent=None):
        super().__init__(parent)
        self.port = port
        self.samples = samples

    def run(self):
        board = SyncESP32Board(self.port)
        try:
            board.connect(detect_f1=True)
            board.measure_bob_median(0, wait_ms=200, n_samples=1)
            vals = [board.read_bob_fast() for _ in range(self.samples)]
            med = float(statistics.median(vals))
            sd = float(statistics.stdev(vals)) if len(vals) > 1 else 0.0
            self.finished_dark.emit(round(med, 2), round(sd, 2))
        except Exception as e:
            self.error_occurred.emit(f"Lỗi đo nền tối trên {self.port}: {e}")
        finally:
            board.disconnect()


class HardwareSessionWorker(QThread):
    """
    Giu ket noi Serial mo suot phien QKD va xu ly tung luot qua hang doi
    de khong lam treo giao dien PyQt6.
    """
    board_ready = pyqtSignal(bool)  # supports_f1
    alice_angle_done = pyqtSignal(int)
    bob_measure_done = pyqtSignal(int, int)  # round_idx, adc_median
    error_occurred = pyqtSignal(str)

    def __init__(self, port: str, role: str, parent=None):
        super().__init__(parent)
        self.port = port
        self.role = role
        self.cmd_queue: "queue.Queue[tuple]" = queue.Queue()
        self._stop_flag = False

    def enqueue_alice_angle(self, round_idx: int, angle: int, settle_s: float = 0.05):
        self.cmd_queue.put(("alice", round_idx, angle, settle_s))

    def enqueue_bob_measure(self, round_idx: int, angle: int, wait_ms: int, n_samples: int = 5):
        self.cmd_queue.put(("bob", round_idx, angle, wait_ms, n_samples))

    def stop(self):
        self._stop_flag = True
        self.cmd_queue.put(("stop",))
        self.wait(2500)

    def run(self):
        board = SyncESP32Board(self.port)
        try:
            board.connect(detect_f1=(self.role == "Bob"))
            if self.role == "Alice":
                board.send_alice_angle(0, settle_s=0.25)
            else:
                board.measure_bob_median(0, wait_ms=200, n_samples=1)
            self.board_ready.emit(board.supports_f1)
        except Exception as e:
            self.error_occurred.emit(f"Không mở được ESP32 tại {self.port}: {e}")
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
                    self.alice_angle_done.emit(r_idx)
                elif kind == "bob":
                    _, r_idx, angle, wait_ms, n_samples = task
                    adc = board.measure_bob_median(angle, wait_ms=wait_ms, n_samples=n_samples)
                    self.bob_measure_done.emit(r_idx, adc)
        except Exception as e:
            self.error_occurred.emit(f"Lỗi phần cứng giữa phiên ({self.port}): {e}")
        finally:
            board.disconnect()


HERMEX_THEME_QSS = """
QMainWindow, QWidget#CentralRoot {
    background-color: #131C7A;
    color: #EEF0FF;
    font-family: "Be Vietnam Pro", "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 13px;
}

QFrame#TopBar {
    background-color: #080B33;
    border-bottom: 2px solid #FFD43B;
}

QLabel#BrandTitle {
    color: #FFFFFF;
    font-size: 18px;
    font-weight: 800;
    letter-spacing: 1px;
}

QLabel#BrandSub {
    color: #C0C7FA;
    font-size: 12px;
    font-weight: 500;
}

QLabel#RoleBadgeAlice {
    background-color: #FFD43B;
    color: #080B33;
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 11px;
    font-weight: 800;
}

QLabel#RoleBadgeBob {
    background-color: #6FE3B4;
    color: #080B33;
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 11px;
    font-weight: 800;
}

QLabel#CalibChipOk {
    background-color: #131C7A;
    color: #E9ECFF;
    border: 1px solid #8F9BFF;
    border-radius: 12px;
    padding: 4px 12px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
}

QLabel#CalibChipWarn {
    background-color: #3A2A08;
    color: #FFD43B;
    border: 1px solid #FFD43B;
    border-radius: 12px;
    padding: 4px 12px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
}

QFrame#StepRail {
    background-color: #0B0F3F;
    border-bottom: 1px solid #2A358F;
}

#StepRail QLabel[stepState="idle"] {
    background-color: #131C7A;
    color: #AEB6F2;
    border: 1px solid #3542A8;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 600;
}

#StepRail QLabel[stepState="active"] {
    background-color: #FFD43B;
    color: #080B33;
    border: 1px solid #FFD43B;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 800;
}

#StepRail QLabel[stepState="done"] {
    background-color: #0B3A32;
    color: #6FE3B4;
    border: 1px solid #6FE3B4;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 700;
}

#StepRail QLabel[stepState="error"] {
    background-color: #B00E37;
    color: #FFFFFF;
    border: 1px solid #FF8DA0;
    border-radius: 8px;
    padding: 5px 10px;
    font-size: 11px;
    font-weight: 800;
}

QFrame#ControlCard {
    background-color: #E9ECFF;
    border: 2px solid #080B33;
    border-radius: 14px;
}

QFrame#SurfaceCard {
    background-color: #FFFFFF;
    border: 2px solid #080B33;
    border-radius: 14px;
}

QFrame#DarkCard {
    background-color: #080B33;
    border: 2px solid #2D3AA8;
    border-radius: 14px;
}

QLabel#CardEyebrow {
    color: #1F2FBF;
    font-size: 10.5px;
    font-weight: 800;
    letter-spacing: 0.3px;
}

QLabel#DarkCardEyebrow {
    color: #FFD43B;
    font-size: 10.5px;
    font-weight: 800;
    letter-spacing: 0.3px;
}

QLabel#FieldLabel {
    color: #1A2156;
    font-size: 12px;
    font-weight: 700;
}

QLabel#MutedNote {
    color: #444B7A;
    font-size: 11px;
    font-weight: 500;
}

QLabel#FileNameChip {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1px solid #8F9BFF;
    border-radius: 8px;
    padding: 6px 10px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
}

QLabel#MetricValue {
    color: #FFD43B;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 18px;
    font-weight: 800;
}

QLabel#MetricSub {
    color: #C0C7FA;
    font-size: 11px;
    font-weight: 500;
}

QLabel#PreviewWell {
    background-color: #F4F6FF;
    color: #444B7A;
    border: 1px dashed #8F9BFF;
    border-radius: 10px;
    padding: 6px;
    font-size: 12px;
    font-weight: 500;
}

QLabel#PreviewWellDark {
    background-color: #0B0F3F;
    color: #AEB6F2;
    border: 1px solid #3542A8;
    border-radius: 10px;
    padding: 6px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}

QComboBox, QLineEdit, QSpinBox {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1.5px solid #8F9BFF;
    border-radius: 8px;
    padding: 5px 9px;
    min-height: 22px;
    font-weight: 600;
    selection-background-color: #1F2FBF;
    selection-color: #FFFFFF;
}

QSpinBox {
    padding-right: 24px;
}

QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 22px;
    background-color: #EEF0FA;
    border-left: 1px solid #C5CCF5;
}

QSpinBox::up-button {
    subcontrol-position: top right;
    border-top-right-radius: 7px;
    border-bottom: 1px solid #C5CCF5;
}

QSpinBox::down-button {
    subcontrol-position: bottom right;
    border-bottom-right-radius: 7px;
}

QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background-color: #DDE2FF;
}

QSpinBox::up-arrow, QSpinBox::down-arrow {
    image: none;
    width: 0;
    height: 0;
    border: none;
}

QComboBox:focus, QLineEdit:focus, QSpinBox:focus {
    border: 2px solid #1F2FBF;
}

QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {
    background-color: #D7DCF6;
    color: #5D658F;
    border-color: #B4BCEB;
}

QComboBox::drop-down {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 24px;
    border-left: 1px solid #C5CCF5;
    border-top-right-radius: 7px;
    border-bottom-right-radius: 7px;
    background-color: #EEF0FA;
}

QComboBox::down-arrow {
    image: none;
    width: 0;
    height: 0;
    border: none;
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1.5px solid #080B33;
    selection-background-color: #1F2FBF;
    selection-color: #FFFFFF;
    outline: 0;
}

QPushButton {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 700;
    min-height: 20px;
}

QPushButton:hover {
    background-color: #1F2FBF;
    color: #FFFFFF;
    border-color: #1F2FBF;
}

QPushButton:pressed {
    background-color: #080B33;
    color: #FFD43B;
}

QPushButton:disabled {
    background-color: #D3D8F2;
    color: #7980AB;
    border-color: #A7B0DF;
}

QPushButton#PrimaryBtn {
    background-color: #FFD43B;
    color: #080B33;
    border: 2px solid #080B33;
    border-radius: 10px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 800;
}

QPushButton#PrimaryBtn:hover {
    background-color: #FFE27A;
    color: #080B33;
    border-color: #080B33;
}

QPushButton#PrimaryBtn:pressed {
    background-color: #E6B81A;
}

QPushButton#PrimaryBtn:disabled {
    background-color: #D9CC96;
    color: #6A6347;
    border-color: #8E886F;
}

QPushButton#AccentBtn {
    background-color: #1F2FBF;
    color: #FFFFFF;
    border: 1.5px solid #080B33;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 700;
}

QPushButton#AccentBtn:hover {
    background-color: #2B3EE0;
}

QPushButton#AccentBtn:disabled {
    background-color: #9CA5DC;
    color: #E9ECFF;
    border-color: #8B93C7;
}

QPushButton#GhostDarkBtn {
    background-color: transparent;
    color: #C0C7FA;
    border: 1px solid #3542A8;
    border-radius: 6px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    min-height: 16px;
}

QPushButton#GhostDarkBtn:hover {
    background-color: #1F2FBF;
    color: #FFFFFF;
    border-color: #8F9BFF;
}

QProgressBar#LaserProgress {
    background-color: #080B33;
    color: #FFFFFF;
    border: 1.5px solid #080B33;
    border-radius: 8px;
    text-align: center;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 700;
    min-height: 20px;
}

QProgressBar#LaserProgress::chunk {
    background-color: #2B44FF;
    border-radius: 6px;
}

QPlainTextEdit#LogConsole, QPlainTextEdit#PacketConsole {
    background-color: #050826;
    color: #E9ECFF;
    border: 1px solid #26318C;
    border-radius: 8px;
    padding: 6px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11.5px;
    selection-background-color: #2B2FE8;
    selection-color: #FFFFFF;
}

QSplitter::handle {
    background-color: #26318C;
    border-radius: 2px;
}

QSplitter::handle:hover {
    background-color: #FFD43B;
}

QScrollBar:vertical {
    background: #080B33;
    width: 9px;
    margin: 2px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #3F4EC0;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #FFD43B;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""


def _repolish(widget: QWidget) -> None:
    st = widget.style()
    if st is not None:
        st.unpolish(widget)
        st.polish(widget)


def _build_hermex_app_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QBrush(QColor("#080B33")))
    p.setPen(QPen(QColor("#FFD43B"), 4))
    p.drawRoundedRect(QRectF(4, 4, 56, 56), 14, 14)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#FFFFFF"), 3.2))
    p.drawEllipse(QPointF(32, 32), 18, 18)
    p.setPen(QPen(QColor("#FFD43B"), 3.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(32, 32), QPointF(44, 20))
    p.setBrush(QBrush(QColor("#FF2E55")))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(32, 32), 3.6, 3.6)
    p.end()
    return QIcon(pix)


class HermexLogoWidget(QWidget):
    """Bieu tuong kinh phan cuc nho giong thanh tieu de cua web/index.html."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        p.setPen(QPen(QColor("#FFFFFF"), 2.0))
        p.setBrush(QBrush(QColor("#131C7A")))
        p.drawEllipse(QPointF(cx, cy), 12.0, 12.0)
        p.setPen(QPen(QColor("#FFD43B"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, cy), QPointF(cx + 6.5, cy - 6.5))
        p.setBrush(QBrush(QColor("#FF2E55")))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), 2.5, 2.5)
        p.end()


class _ArrowComboBox(QComboBox):
    """QComboBox ve tam giac mui ten vector thay vi QSS border box."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() - 12.5
        cy = self.height() / 2.0
        color = QColor("#080B33") if self.isEnabled() else QColor("#7980AB")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(color))
        p.drawPolygon(QPolygonF([
            QPointF(cx - 4.0, cy - 2.0),
            QPointF(cx + 4.0, cy - 2.0),
            QPointF(cx, cy + 3.0),
        ]))
        p.end()


class _ArrowSpinBox(QSpinBox):
    """QSpinBox ve cap mui ten tang/giam vector thay vi QSS border box."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() - 11.5
        h = self.height()
        color = QColor("#080B33") if self.isEnabled() else QColor("#7980AB")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(color))
        cy_up = h * 0.27
        p.drawPolygon(QPolygonF([
            QPointF(cx - 3.6, cy_up + 2.0),
            QPointF(cx + 3.6, cy_up + 2.0),
            QPointF(cx, cy_up - 2.4),
        ]))
        cy_dn = h * 0.73
        p.drawPolygon(QPolygonF([
            QPointF(cx - 3.6, cy_dn - 2.0),
            QPointF(cx + 3.6, cy_dn - 2.0),
            QPointF(cx, cy_dn + 2.4),
        ]))
        p.end()


class PolarizerDialLabel(QLabel):
    """Widget ve truc quan kinh phan cuc va goc quay servo theo thoi gian thuc."""

    def __init__(self, parent=None):
        super().__init__("- °", parent)
        self._angle: Optional[int] = None
        self.setMinimumSize(176, 152)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

    def setText(self, text: str) -> None:
        super().setText(text)
        digits = "".join(ch for ch in text if ch.isdigit())
        self._angle = int(digits) if digits else None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.setBrush(QBrush(QColor("#0B0F3F")))
        p.setPen(QPen(QColor("#3542A8"), 1.2))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 10, 10)

        dial_h = h - 34
        radius = max(22.0, min(w - 36, dial_h - 14) / 2.0)
        cx = w / 2.0
        cy = 8.0 + dial_h / 2.0

        p.setBrush(QBrush(QColor("#131C7A")))
        p.setPen(QPen(QColor("#8F9BFF"), 2.0))
        p.drawEllipse(QPointF(cx, cy), radius, radius)

        p.setPen(QPen(QColor("#6F7CE0"), 1.3))
        for deg in (0, 45, 90, 135, 180, 225, 270, 315):
            rad = math.radians(deg)
            x1 = cx + (radius - 6.0) * math.sin(rad)
            y1 = cy - (radius - 6.0) * math.cos(rad)
            x2 = cx + (radius - 1.5) * math.sin(rad)
            y2 = cy - (radius - 1.5) * math.cos(rad)
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        angle_deg = self._angle if self._angle is not None else 0
        rad = math.radians(angle_deg)
        slit_r = radius * 0.78
        dx = slit_r * math.sin(rad)
        dy = -slit_r * math.cos(rad)
        slit_color = QColor("#FFD43B") if self._angle is not None else QColor("#5D67B0")
        p.setPen(QPen(slit_color, 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - dx, cy - dy), QPointF(cx + dx, cy + dy))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#FF2E55") if self._angle is not None else QColor("#555D85")))
        p.drawEllipse(QPointF(cx, cy), 4.0, 4.0)

        basis_txt = ""
        if self._angle is not None:
            mod_a = self._angle % 180
            if mod_a in (0, 90):
                basis_txt = "  |  Cơ sở +"
            elif mod_a in (45, 135):
                basis_txt = "  |  Cơ sở ×"

        p.setPen(QPen(QColor("#FFFFFF")))
        p.setFont(QFont("JetBrains Mono", 10, QFont.Weight.Bold))
        readout = f"{self._angle}°{basis_txt}" if self._angle is not None else "Chờ lệnh góc"
        p.drawText(QRectF(6, h - 26, w - 12, 20), Qt.AlignmentFlag.AlignCenter, readout)
        p.end()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hermex - Hệ thống QKD BB84 (2 trạm LAN)")
        self.resize(1280, 840)
        self.setMinimumSize(1060, 720)
        app = QApplication.instance()
        if app is not None and app.style().objectName().lower() != "fusion":
            app.setStyle("Fusion")
        self.setWindowIcon(_build_hermex_app_icon())
        self.setStyleSheet(HERMEX_THEME_QSS)

        self.calib_2d = load_calib_2d()
        self.i_dark_session = float(self.calib_2d["i_dark_cal"]) if self.calib_2d else 500.0

        self.network_worker: Optional[NetworkWorker] = None
        self.hw_worker: Optional[HardwareSessionWorker] = None
        self.detect_worker: Optional[AutoDetectComWorker] = None
        self.dark_worker: Optional[DarkMeasureWorker] = None

        self._reset_session_state()
        self.selected_file_path: Optional[str] = None
        self.flash_state = False
        self.flash_timer = QTimer(self)
        self.flash_timer.timeout.connect(self._toggle_flash)

        self._build_ui()
        self._wire_events()
        self._refresh_calib_label()

    def _reset_session_state(self):
        self.n_rounds = 120
        self.wait_ms = int(self.calib_2d.get("optimal_wait_ms", 200)) if self.calib_2d else 200
        self.t_q = float(self.calib_2d.get("t_q", 11.0)) if self.calib_2d else 11.0
        self.t_l = float(self.calib_2d.get("t_l", 0.80)) if self.calib_2d else 0.80
        self.t_block_l = float(self.calib_2d.get("t_block", 0.20)) if self.calib_2d else 0.20

        self.current_round = 0
        self.alice_bits: List[int] = []
        self.alice_bases: List[str] = []
        self.alice_angles: List[int] = []
        self.alice_sifted: List[int] = []
        self.alice_remaining: List[int] = []
        self.alice_perm_cache: Dict[int, List[int]] = {}

        self.bob_bases: List[str] = []
        self.bob_angles: List[int] = []
        self.bob_adcs: List[int] = []
        self.bob_bits: List[int] = []
        self.bob_norm_l: List[float] = []
        self.bob_blocked: List[int] = []
        self.bob_sifted: List[int] = []
        self.bob_norm_l_sifted: List[float] = []
        self.bob_remaining: List[int] = []
        self.matched_indices: List[int] = []

        # Trang thai Parity check phia Bob
        self.parity_pass = 1
        self.parity_order: List[int] = []
        self.parity_active_ranges: List[List[int]] = []
        self.parity_corrected_count = 0

        self.last_session_summary: Optional[dict] = None
        self.pending_alice_audit: Optional[dict] = None
        self._session_running = False
        self._hw_is_ready = False
        self._net_is_ready = False

    def _make_card(self, obj_name: str, margins=(12, 11, 12, 11), spacing: int = 8) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName(obj_name)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(*margins)
        lay.setSpacing(spacing)
        return card, lay

    def _make_metric_card(self, title: str, default_val: str, default_sub: str) -> tuple[QFrame, QLabel, QLabel]:
        card, lay = self._make_card("DarkCard", margins=(12, 7, 12, 7), spacing=2)
        card.setFixedHeight(88)
        card.setMinimumWidth(128)
        eyebrow = QLabel(title)
        eyebrow.setObjectName("DarkCardEyebrow")
        val_lbl = QLabel(default_val)
        val_lbl.setObjectName("MetricValue")
        sub_lbl = QLabel(default_sub)
        sub_lbl.setObjectName("MetricSub")
        lay.addWidget(eyebrow)
        lay.addWidget(val_lbl)
        lay.addWidget(sub_lbl)
        return card, val_lbl, sub_lbl

    def _build_ui(self):
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Thanh tieu de tren cung (giong top-bar cua index.html)
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(56)
        top_lay = QHBoxLayout(top_bar)
        top_lay.setContentsMargins(18, 8, 18, 8)
        top_lay.setSpacing(12)
        top_lay.addWidget(HermexLogoWidget())
        brand = QLabel("HERMEX")
        brand.setObjectName("BrandTitle")
        top_lay.addWidget(brand)
        sub = QLabel("QKD BB84 - Phần cứng ESP32-C3 & AES-256-GCM")
        sub.setObjectName("BrandSub")
        top_lay.addWidget(sub)
        top_lay.addStretch(1)

        self.role_badge = QLabel("ALICE - TRẠM GỬI")
        self.role_badge.setObjectName("RoleBadgeAlice")
        top_lay.addWidget(self.role_badge)

        self.calib_label = QLabel("Hiệu chuẩn 2D: ...")
        self.calib_label.setObjectName("CalibChipWarn")
        top_lay.addWidget(self.calib_label)
        outer.addWidget(top_bar)

        # Thanh 5 buoc giao thuc BB84 (giong sim-rail cua index.html)
        step_rail = QFrame()
        step_rail.setObjectName("StepRail")
        rail_lay = QHBoxLayout(step_rail)
        rail_lay.setContentsMargins(16, 8, 16, 8)
        rail_lay.setSpacing(8)
        step_titles = [
            "1. Kết nối & Sẵn sàng",
            "2. Truyền & Đo BB84",
            "3. Sifting & Kiểm kênh",
            "4. Sửa lỗi Parity",
            "5. Mã hóa AES-256-GCM",
        ]
        self.step_labels: List[QLabel] = []
        for title in step_titles:
            lbl = QLabel(title)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setProperty("stepState", "idle")
            rail_lay.addWidget(lbl, stretch=1)
            self.step_labels.append(lbl)
        outer.addWidget(step_rail)

        # Khong gian lam viec chinh: Sidebar trai (dieu khien) + Khu vuc giam sat phai
        workspace = QWidget()
        ws_lay = QHBoxLayout(workspace)
        ws_lay.setContentsMargins(14, 12, 14, 14)
        ws_lay.setSpacing(14)

        sidebar = QWidget()
        sidebar.setFixedWidth(332)
        side_lay = QVBoxLayout(sidebar)
        side_lay.setContentsMargins(0, 0, 0, 0)
        side_lay.setSpacing(10)

        # The 1: Vai tro & Phan cung ESP32-C3
        hw_card, hw_lay = self._make_card("ControlCard")
        hw_title = QLabel("TRẠM & PHẦN CỨNG ESP32-C3")
        hw_title.setObjectName("CardEyebrow")
        hw_lay.addWidget(hw_title)

        hw_grid = QGridLayout()
        hw_grid.setHorizontalSpacing(8)
        hw_grid.setVerticalSpacing(7)
        lbl_role = QLabel("Vai trò")
        lbl_role.setObjectName("FieldLabel")
        self.role_combo = _ArrowComboBox()
        self.role_combo.addItems(["Alice (Trạm gửi)", "Bob (Trạm nhận)"])
        hw_grid.addWidget(lbl_role, 0, 0)
        hw_grid.addWidget(self.role_combo, 0, 1)

        lbl_com = QLabel("Cổng COM")
        lbl_com.setObjectName("FieldLabel")
        self.com_combo = _ArrowComboBox()
        hw_grid.addWidget(lbl_com, 1, 0)
        hw_grid.addWidget(self.com_combo, 1, 1)
        hw_grid.setColumnStretch(1, 1)
        hw_lay.addLayout(hw_grid)

        com_btns = QHBoxLayout()
        com_btns.setSpacing(6)
        self.detect_com_btn = QPushButton("Tự dò ESP32")
        self.detect_com_btn.setObjectName("AccentBtn")
        self.detect_com_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_com_btn = QPushButton("Làm mới")
        self.refresh_com_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        com_btns.addWidget(self.detect_com_btn, stretch=2)
        com_btns.addWidget(self.refresh_com_btn, stretch=1)
        hw_lay.addLayout(com_btns)

        self.dark_btn = QPushButton("Đo nền tối (Bob)")
        self.dark_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        hw_lay.addWidget(self.dark_btn)
        side_lay.addWidget(hw_card)

        # The 2: Mang LAN & Tham so BB84
        net_card, net_lay = self._make_card("ControlCard")
        net_title = QLabel("MẠNG LAN & THAM SỐ BB84")
        net_title.setObjectName("CardEyebrow")
        net_lay.addWidget(net_title)

        net_grid = QGridLayout()
        net_grid.setHorizontalSpacing(8)
        net_grid.setVerticalSpacing(6)
        lbl_ip = QLabel("Địa chỉ IP")
        lbl_ip.setObjectName("FieldLabel")
        lbl_port = QLabel("Port")
        lbl_port.setObjectName("FieldLabel")
        self.ip_input = QLineEdit("0.0.0.0")
        self.ip_input.setToolTip("Alice: nhập 0.0.0.0 (lắng nghe LAN). Bob: nhập IP LAN của máy Alice.")
        self.port_input = QLineEdit("5050")
        self.port_input.setMaximumWidth(84)
        net_grid.addWidget(lbl_ip, 0, 0)
        net_grid.addWidget(lbl_port, 0, 1)
        net_grid.addWidget(self.ip_input, 1, 0)
        net_grid.addWidget(self.port_input, 1, 1)
        net_grid.setColumnStretch(0, 1)
        net_lay.addLayout(net_grid)

        rounds_row = QHBoxLayout()
        rounds_row.setSpacing(8)
        lbl_bits = QLabel("Số lượt BB84")
        lbl_bits.setObjectName("FieldLabel")
        self.nbits_input = _ArrowSpinBox()
        self.nbits_input.setRange(20, 1000)
        self.nbits_input.setValue(120)
        self.nbits_input.setMinimumWidth(88)
        rounds_row.addWidget(lbl_bits)
        rounds_row.addWidget(self.nbits_input, stretch=1)
        net_lay.addLayout(rounds_row)

        self.params_note_label = QLabel("wait=200ms | t_Q=11.0% | t_L=0.80")
        self.params_note_label.setObjectName("MutedNote")
        net_lay.addWidget(self.params_note_label)
        side_lay.addWidget(net_card)

        # The 3: Tep gui & Dieu khien phien
        run_card, run_lay = self._make_card("ControlCard")
        run_title = QLabel("TỆP TIN & ĐIỀU KHIỂN PHIÊN")
        run_title.setObjectName("CardEyebrow")
        run_lay.addWidget(run_title)

        self.select_file_btn = QPushButton("Chọn tệp gửi (Ảnh/PDF/TXT...)")
        self.select_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        run_lay.addWidget(self.select_file_btn)

        self.file_path_label = QLabel("Chưa chọn tệp")
        self.file_path_label.setObjectName("FileNameChip")
        self.file_path_label.setWordWrap(True)
        run_lay.addWidget(self.file_path_label)

        self.start_btn = QPushButton("Bắt đầu phiên QKD")
        self.start_btn.setObjectName("PrimaryBtn")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        run_lay.addWidget(self.start_btn)

        self.save_tn5_btn = QPushButton("Lưu phiên TN5 (CSV)")
        self.save_tn5_btn.setEnabled(False)
        self.save_tn5_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        run_lay.addWidget(self.save_tn5_btn)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("LaserProgress")
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Sẵn sàng")
        run_lay.addWidget(self.progress_bar)
        side_lay.addWidget(run_card)
        side_lay.addStretch(1)

        ws_lay.addWidget(sidebar)

        # Khu vuc phai: Trang thai kenh + KPI + Quang hoc & Ma hoa + Console
        stage = QWidget()
        stage_lay = QVBoxLayout(stage)
        stage_lay.setContentsMargins(0, 0, 0, 0)
        stage_lay.setSpacing(10)

        # Hang 1: Banner bao mat 3 mau + 3 the KPI
        top_stage = QHBoxLayout()
        top_stage.setSpacing(10)

        self.status_banner = QLabel("TRẠNG THÁI KÊNH: Sẵn sàng  |  Chưa chạy phiên đo")
        self.status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_banner.setWordWrap(True)
        self.status_banner.setFixedHeight(88)
        self.status_banner.setFont(QFont("Be Vietnam Pro", 12, QFont.Weight.Bold))
        self.status_banner.setStyleSheet(
            "padding: 8px 14px; border: 2px solid #8F9BFF; border-radius: 14px; "
            "background: #0B0F3F; color: #EEF0FF; font-weight: 700;"
        )
        top_stage.addWidget(self.status_banner, stretch=3)

        qber_card, self.metric_qber_val, self.metric_qber_sub = self._make_metric_card(
            "QBER MẪU", "- %", "Ngưỡng t_Q: 11.0%"
        )
        l_card, self.metric_l_val, self.metric_l_sub = self._make_metric_card(
            "MỨC SÁNG L", "-", "Ngưỡng t_L: 0.80"
        )
        key_card, self.metric_key_val, self.metric_key_sub = self._make_metric_card(
            "KHÓA / PARITY", "- bit", "Sifting & sửa lỗi"
        )
        top_stage.addWidget(qber_card, stretch=1)
        top_stage.addWidget(l_card, stretch=1)
        top_stage.addWidget(key_card, stretch=1)
        stage_lay.addLayout(top_stage)

        # Hang 2: Dong ho phan cuc + 3 khung quy trinh ma hoa tep
        pipe_row = QHBoxLayout()
        pipe_row.setSpacing(10)

        dial_card, dial_lay = self._make_card("DarkCard", margins=(10, 10, 10, 10), spacing=6)
        dial_card.setFixedWidth(222)
        dial_title = QLabel("GÓC PHÂN CỰC SERVO")
        dial_title.setObjectName("DarkCardEyebrow")
        dial_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.semaphore_label = PolarizerDialLabel()
        dial_lay.addWidget(dial_title)
        dial_lay.addWidget(self.semaphore_label, stretch=1)
        pipe_row.addWidget(dial_card)

        self.panel_labels: Dict[str, QLabel] = {}
        panel_specs = [
            ("original", "SurfaceCard", "CardEyebrow", "PreviewWell", "1. TỆP / ẢNH GỐC (ALICE)", "Chưa chọn tệp"),
            ("encrypted", "DarkCard", "DarkCardEyebrow", "PreviewWellDark", "2. BẢN MÃ AES-256-GCM", "Chờ mã hóa"),
            ("decrypted", "SurfaceCard", "CardEyebrow", "PreviewWell", "3. GIẢI MÃ & SHA-256 (BOB)", "Chờ giải mã"),
        ]
        for key, card_obj, eye_obj, well_obj, caption, placeholder in panel_specs:
            p_card, p_lay = self._make_card(card_obj, margins=(10, 10, 10, 10), spacing=6)
            p_title = QLabel(caption)
            p_title.setObjectName(eye_obj)
            p_lay.addWidget(p_title)
            lbl = QLabel(placeholder)
            lbl.setObjectName(well_obj)
            lbl.setMinimumSize(175, 146)
            lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(True)
            p_lay.addWidget(lbl, stretch=1)
            self.panel_labels[key] = lbl
            pipe_row.addWidget(p_card, stretch=1)

        stage_lay.addLayout(pipe_row)

        # Hang 3: Hai cua so nhat ky keo gian duoc
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(6)

        left_card, left_lay = self._make_card("DarkCard", margins=(10, 9, 10, 10), spacing=6)
        left_hdr = QHBoxLayout()
        left_title = QLabel("NHẬT KÝ PHẦN CỨNG & GIAO THỨC BB84")
        left_title.setObjectName("DarkCardEyebrow")
        clear_log_btn = QPushButton("Xóa")
        clear_log_btn.setObjectName("GhostDarkBtn")
        clear_log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        left_hdr.addWidget(left_title)
        left_hdr.addStretch(1)
        left_hdr.addWidget(clear_log_btn)
        left_lay.addLayout(left_hdr)
        self.log_console = QPlainTextEdit()
        self.log_console.setObjectName("LogConsole")
        self.log_console.setReadOnly(True)
        self.log_console.setMaximumBlockCount(2000)
        clear_log_btn.clicked.connect(self.log_console.clear)
        left_lay.addWidget(self.log_console, stretch=1)
        splitter.addWidget(left_card)

        right_card, right_lay = self._make_card("DarkCard", margins=(10, 9, 10, 10), spacing=6)
        right_hdr = QHBoxLayout()
        right_title = QLabel("GÓI TIN MẠNG TCP (KHÔNG LỘ BIT / KHÓA)")
        right_title.setObjectName("DarkCardEyebrow")
        clear_pkt_btn = QPushButton("Xóa")
        clear_pkt_btn.setObjectName("GhostDarkBtn")
        clear_pkt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        right_hdr.addWidget(right_title)
        right_hdr.addStretch(1)
        right_hdr.addWidget(clear_pkt_btn)
        right_lay.addLayout(right_hdr)
        self.packet_console = QPlainTextEdit()
        self.packet_console.setObjectName("PacketConsole")
        self.packet_console.setReadOnly(True)
        self.packet_console.setMaximumBlockCount(2000)
        clear_pkt_btn.clicked.connect(self.packet_console.clear)
        right_lay.addWidget(self.packet_console, stretch=1)
        splitter.addWidget(right_card)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        stage_lay.addWidget(splitter, stretch=1)

        ws_lay.addWidget(stage, stretch=1)
        outer.addWidget(workspace, stretch=1)
        self._refresh_com_ports()

    def _set_pipeline_step(self, active_idx: int, failed: bool = False):
        if not hasattr(self, "step_labels"):
            return
        for idx, lbl in enumerate(self.step_labels):
            if active_idx < 0:
                state = "idle"
            elif idx < active_idx:
                state = "done"
            elif idx == active_idx:
                state = "error" if failed else "active"
            else:
                state = "idle"
            lbl.setProperty("stepState", state)
            _repolish(lbl)

    def _wire_events(self):
        self.refresh_com_btn.clicked.connect(self._refresh_com_ports)
        self.detect_com_btn.clicked.connect(self._auto_detect_ports)
        self.dark_btn.clicked.connect(self._measure_dark_baseline)
        self.select_file_btn.clicked.connect(self._choose_file)
        self.start_btn.clicked.connect(self._on_start_clicked)
        self.save_tn5_btn.clicked.connect(self._on_save_tn5_clicked)
        self.role_combo.currentIndexChanged.connect(self._on_role_changed)
        self._on_role_changed()

    def _current_role(self) -> str:
        return "Alice" if self.role_combo.currentIndex() == 0 else "Bob"

    def _on_role_changed(self):
        is_alice = self._current_role() == "Alice"
        self.select_file_btn.setEnabled(is_alice)
        self.nbits_input.setEnabled(is_alice)
        self.dark_btn.setEnabled(not is_alice)
        if hasattr(self, "role_badge"):
            self.role_badge.setText("ALICE - TRẠM GỬI" if is_alice else "BOB - TRẠM NHẬN")
            self.role_badge.setObjectName("RoleBadgeAlice" if is_alice else "RoleBadgeBob")
            _repolish(self.role_badge)
        if is_alice and self.ip_input.text().strip() == "127.0.0.1":
            self.ip_input.setText("0.0.0.0")
        elif not is_alice and self.ip_input.text().strip() == "0.0.0.0":
            self.ip_input.setText("127.0.0.1")

    def log(self, text: str):
        self.log_console.appendPlainText(text)

    def log_packet(self, direction: str, msg: dict, nbytes: int):
        keys = ", ".join(k for k in msg.keys() if k != "type")
        mtype = msg.get("type", "?")
        stamp = datetime.now().strftime("%H:%M:%S")
        self.packet_console.appendPlainText(f"[{stamp}] {direction} {mtype} ({nbytes}B) | fields: [{keys}]")

    def _send_tcp(self, payload: dict) -> None:
        if self.network_worker is None:
            return
        nbytes = self.network_worker.send(payload)
        if nbytes > 0:
            self.log_packet("TX ->", payload, nbytes)

    def _refresh_calib_label(self):
        if self.calib_2d:
            self.calib_label.setText(
                f"2D OK | I_dark={self.i_dark_session:.0f} | t_Q={self.t_q:.1f}% | t_L={self.t_l:.2f}"
            )
            self.calib_label.setObjectName("CalibChipOk")
        else:
            self.calib_label.setText(f"Chưa có calib_2d.json (I_dark={self.i_dark_session:.0f})")
            self.calib_label.setObjectName("CalibChipWarn")
        _repolish(self.calib_label)
        if hasattr(self, "params_note_label"):
            self.params_note_label.setText(f"wait={self.wait_ms}ms | t_Q={self.t_q:.1f}% | t_L={self.t_l:.2f}")
            self.metric_qber_sub.setText(f"Ngưỡng t_Q: {self.t_q:.1f}%")
            self.metric_l_sub.setText(f"Ngưỡng t_L: {self.t_l:.2f}")

    def _refresh_com_ports(self):
        self.com_combo.clear()
        ports = list_available_ports()
        if not ports:
            self.com_combo.addItem("(Không thấy cổng COM)")
        else:
            for p in ports:
                self.com_combo.addItem(p)

    def _auto_detect_ports(self):
        self.detect_com_btn.setEnabled(False)
        self.log("[COM] Đang quét các cổng Serial để nhận diện Alice ('OK:0') và Bob ('LDR:')...")
        self.detect_worker = AutoDetectComWorker(self)
        self.detect_worker.finished_detect.connect(self._on_ports_detected)
        self.detect_worker.error_occurred.connect(lambda m: (self.log(f"[COM Lỗi] {m}"), self.detect_com_btn.setEnabled(True)))
        self.detect_worker.start()

    def _on_ports_detected(self, res: dict):
        self.detect_com_btn.setEnabled(True)
        self._refresh_com_ports()
        alice_p = res.get("alice")
        bob_p = res.get("bob")
        self.log(f"[COM] Kết quả tự dò -> Alice: {alice_p or 'không thấy'} | Bob: {bob_p or 'không thấy'}")
        target = alice_p if self._current_role() == "Alice" else bob_p
        if target:
            idx = self.com_combo.findText(str(target))
            if idx >= 0:
                self.com_combo.setCurrentIndex(idx)

    def _measure_dark_baseline(self):
        port = self.com_combo.currentText()
        if not port or port.startswith("("):
            QMessageBox.warning(self, "Thiếu cổng COM", "Vui lòng chọn cổng COM của ESP32 Bob trước.")
            return
        reply = QMessageBox.information(
            self,
            "Đo nền tối",
            "Hãy TẮT laser (hoặc che kín cảm biến LDR) rồi nhấn OK để đo 15 mẫu nền tối.",
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Ok:
            return
        self.dark_btn.setEnabled(False)
        self.dark_worker = DarkMeasureWorker(port, samples=15, parent=self)
        self.dark_worker.finished_dark.connect(self._on_dark_measured)
        self.dark_worker.error_occurred.connect(lambda m: (self.log(f"[Nền tối] {m}"), self.dark_btn.setEnabled(True)))
        self.dark_worker.start()

    def _on_dark_measured(self, med: float, sd: float):
        self.dark_btn.setEnabled(True)
        self.i_dark_session = med
        self._refresh_calib_label()
        self.log(f"[Bob] Đã đo nền tối phiên: I_dark = {med:.1f} (stdev = {sd:.1f}). Nhớ BẬT lại laser trước khi chạy!")

    def _choose_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn tệp tin cần mã hóa & truyền",
            "",
            "Mọi tệp (*.*);;Ảnh (*.png *.jpg *.jpeg *.bmp);;Tài liệu (*.pdf *.txt *.docx)",
        )
        if not path:
            return
        self.selected_file_path = path
        safe_name = os.path.basename(path)
        size_kb = os.path.getsize(path) / 1024.0
        # AN DANH: chi hien thi ten tep (basename), khong hien thi duong dan ca nhan
        self.file_path_label.setText(f"{safe_name} ({size_kb:.1f} KB)")
        if is_image_file(safe_name):
            pix = QPixmap(path)
            if not pix.isNull():
                self.panel_labels["original"].setPixmap(
                    pix.scaled(240, 148, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                return
        self.panel_labels["original"].setPixmap(QPixmap())
        self.panel_labels["original"].setText(f"Tệp đã chọn:\n{safe_name}\n({size_kb:.1f} KB)")

    def _set_channel_banner(self, status: str, qber: float, mean_l: float, status_vi: str):
        self.status_banner.setText(f"{status_vi}\nQBER: {qber:.2f}%   |   L (bit 0): {mean_l:.3f}")
        self.metric_qber_val.setText(f"{qber:.2f}%")
        self.metric_l_val.setText(f"{mean_l:.3f}")
        if status == "GREEN":
            self.flash_timer.stop()
            self.status_banner.setStyleSheet(
                "padding: 8px 14px; border: 2px solid #0B7A53; border-radius: 14px; "
                "background: #E0F8EE; color: #05563A; font-weight: 800;"
            )
        elif status == "YELLOW":
            self.flash_timer.stop()
            self.status_banner.setStyleSheet(
                "padding: 8px 14px; border: 2px solid #080B33; border-radius: 14px; "
                "background: #FFD43B; color: #080B33; font-weight: 800;"
            )
        else:
            if not self.flash_timer.isActive():
                self.flash_state = False
                self._toggle_flash()
                self.flash_timer.start(420)

    def _toggle_flash(self):
        self.flash_state = not self.flash_state
        if self.flash_state:
            self.status_banner.setStyleSheet(
                "padding: 8px 14px; border: 2px solid #FFD43B; border-radius: 14px; "
                "background: #B00E37; color: #FFFFFF; font-weight: 800;"
            )
        else:
            self.status_banner.setStyleSheet(
                "padding: 8px 14px; border: 2px solid #FF4D6D; border-radius: 14px; "
                "background: #5E061C; color: #FFE0E5; font-weight: 800;"
            )

    def _on_start_clicked(self):
        if self._session_running:
            return
        try:
            port = int(self.port_input.text().strip())
        except ValueError:
            QMessageBox.warning(self, "Lỗi", "Port TCP phải là số nguyên.")
            return

        com_port = self.com_combo.currentText()
        if not com_port or com_port.startswith("("):
            QMessageBox.warning(self, "Thiếu phần cứng ESP32", "Bắt buộc chọn cổng COM kết nối ESP32-C3 (nhấn 'Tự dò ESP32' nếu cần).")
            return

        role = self._current_role()
        if role == "Alice" and not self.selected_file_path:
            QMessageBox.warning(self, "Thiếu tệp", "Alice cần chọn 1 tệp tin bất kỳ (ảnh/PDF/TXT...) trước khi bắt đầu.")
            return

        if self.network_worker is not None:
            self.network_worker.stop()
            self.network_worker = None
        if self.hw_worker is not None:
            self.hw_worker.stop()
            self.hw_worker = None

        self.calib_2d = load_calib_2d()
        self._reset_session_state()
        self._refresh_calib_label()
        self.flash_timer.stop()
        self.semaphore_label.setText("- °")
        self.metric_qber_val.setText("- %")
        self.metric_l_val.setText("-")
        self.metric_key_val.setText("- bit")
        self.metric_key_sub.setText("Sifting & sửa lỗi")
        self.panel_labels["encrypted"].setPixmap(QPixmap())
        self.panel_labels["encrypted"].setText("Chờ mã hóa")
        self.panel_labels["decrypted"].setPixmap(QPixmap())
        self.panel_labels["decrypted"].setText("Chờ giải mã")
        if role == "Bob":
            self.panel_labels["original"].setPixmap(QPixmap())
            self.panel_labels["original"].setText("-")
        self.status_banner.setStyleSheet(
            "padding: 8px 14px; border: 2px solid #FFD43B; border-radius: 14px; "
            "background: #080B33; color: #FFD43B; font-weight: 800;"
        )
        self.status_banner.setText("ĐANG KẾT NỐI PHẦN CỨNG ESP32-C3 & TCP...")
        self.save_tn5_btn.setEnabled(False)
        self.progress_bar.setFormat("Lượt %v/%m (%p%)")
        self.progress_bar.setValue(0)
        self.start_btn.setEnabled(False)
        self._session_running = True
        self._set_pipeline_step(0)

        if role == "Alice":
            self.n_rounds = self.nbits_input.value()

        # Khoi dong dong thoi luong phan cung ESP32 va luong mang TCP
        self.hw_worker = HardwareSessionWorker(com_port, role, self)
        self.hw_worker.board_ready.connect(self._on_hw_ready)
        self.hw_worker.alice_angle_done.connect(self._on_alice_angle_done)
        self.hw_worker.bob_measure_done.connect(self._on_bob_measure_done)
        self.hw_worker.error_occurred.connect(self._on_fatal_error)
        self.hw_worker.start()

        ip = self.ip_input.text().strip()
        self.log(f"[{role}] Mở ESP32 tại {com_port} và kết nối TCP {ip}:{port}...")
        self.network_worker = NetworkWorker(role, ip, port, self)
        self.network_worker.connected.connect(self._on_network_connected)
        self.network_worker.message_received.connect(self._on_message_received)
        self.network_worker.error_occurred.connect(self._on_fatal_error)
        self.network_worker.disconnected.connect(lambda: self._finish_session_ui("[Mạng] Kết nối TCP đã đóng."))
        self.network_worker.start()

    def _on_hw_ready(self, supports_f1: bool):
        self._hw_is_ready = True
        self.log(f"[{self._current_role()}] ESP32-C3 sẵn sàng (F1={'CÓ' if supports_f1 else 'CŨ'}).")
        self._maybe_begin_protocol()

    def _on_network_connected(self, addr: str):
        self._net_is_ready = True
        self.log(f"[{self._current_role()}] Đã kết nối TCP với {addr}.")
        self._maybe_begin_protocol()

    def _maybe_begin_protocol(self):
        if not (self._hw_is_ready and self._net_is_ready):
            return
        if self._current_role() == "Alice":
            # Buoc 1: Khoi tao phien (CHI gui tham so cong khai, KHONG gui goc/bit)
            alice_map = dict(ALICE_ANGLE_MAP)
            if self.calib_2d and self.calib_2d.get("alice_angle_map"):
                for k, v in self.calib_2d["alice_angle_map"].items():
                    bk, bit_k = k.split(",")
                    alice_map[(bk, int(bit_k))] = int(v)
            self.alice_bits = [random.randint(0, 1) for _ in range(self.n_rounds)]
            self.alice_bases = [random.choice(["+", "x"]) for _ in range(self.n_rounds)]
            self.alice_angles = [alice_map[(b, v)] for b, v in zip(self.alice_bases, self.alice_bits)]
            self.progress_bar.setMaximum(self.n_rounds)
            self._send_tcp({
                "type": "SESSION_INIT",
                "n_rounds": self.n_rounds,
                "wait_ms": self.wait_ms,
                "t_q": self.t_q,
                "t_l": self.t_l,
                "t_block_l": self.t_block_l,
            })

    def _on_fatal_error(self, msg: str):
        self.log(f"[LỖI] {msg}")
        self._finish_session_ui("Phiên dừng do lỗi.")

    def _finish_session_ui(self, note: str = ""):
        if note:
            self.log(note)
        self._session_running = False
        self.start_btn.setEnabled(True)
        if self.hw_worker is not None:
            self.hw_worker.stop()
            self.hw_worker = None

    def _on_message_received(self, msg: dict, nbytes: int):
        self.log_packet("<- RX", msg, nbytes)
        role = self._current_role()
        mtype = msg.get("type")

        if role == "Bob" and mtype == "SESSION_INIT":
            self._bob_on_session_init(msg)
        elif role == "Alice" and mtype == "SESSION_READY":
            self._alice_start_next_round(0)
        elif role == "Bob" and mtype == "ROUND_READY":
            self._bob_on_round_ready(int(msg["round"]))
        elif role == "Alice" and mtype == "ROUND_ACK":
            self._alice_on_round_ack(int(msg["round"]))
        elif role == "Alice" and mtype == "BASES":
            self._alice_on_bob_bases(msg)
        elif role == "Bob" and mtype == "SIFT_AND_SAMPLE":
            self._bob_on_sift_and_sample(msg)
        elif role == "Alice" and mtype == "CHANNEL_CHECK":
            self._alice_on_channel_check(msg)
        elif role == "Bob" and mtype == "PARITY_BLOCKS":
            self._bob_on_parity_blocks(msg)
        elif role == "Alice" and mtype == "PARITY_ASK":
            self._alice_on_parity_ask(msg)
        elif role == "Bob" and mtype == "PARITY_ANS":
            self._bob_on_parity_ans(msg)
        elif role == "Alice" and mtype == "PARITY_NEXT":
            self._alice_send_parity_blocks(int(msg["pass_num"]))
        elif role == "Alice" and mtype == "PARITY_DONE":
            self._alice_on_parity_done(msg)
        elif role == "Bob" and mtype == "ENCRYPTED_FILE":
            self._bob_on_encrypted_file(msg)
        elif role == "Alice" and mtype == "TN5_AUDIT_REQ":
            self._send_tcp({
                "type": "TN5_AUDIT_DATA",
                "alice_bases": self.alice_bases,
                "alice_bits": self.alice_bits,
                "alice_angles": self.alice_angles,
            })
        elif role == "Bob" and mtype == "TN5_AUDIT_DATA":
            self._bob_write_tn5_csv(msg)

    def _alice_start_next_round(self, r_idx: int):
        if r_idx >= self.n_rounds:
            self.log("[Alice] Đã phát xong toàn bộ lượt lượng tử. Đang chờ cơ sở của Bob...")
            return
        if r_idx == 0:
            self._set_pipeline_step(1)
        self.current_round = r_idx
        ang = self.alice_angles[r_idx]
        self.semaphore_label.setText(f"{ang}°")
        if self.hw_worker:
            self.hw_worker.enqueue_alice_angle(r_idx, ang)

    def _on_alice_angle_done(self, r_idx: int):
        self._send_tcp({"type": "ROUND_READY", "round": r_idx})

    def _alice_on_round_ack(self, r_idx: int):
        self.progress_bar.setValue(r_idx + 1)
        self._alice_start_next_round(r_idx + 1)

    def _bob_on_session_init(self, msg: dict):
        self.n_rounds = int(msg["n_rounds"])
        self.wait_ms = int(msg["wait_ms"])
        self.t_q = float(msg["t_q"])
        self.t_l = float(msg["t_l"])
        self.t_block_l = float(msg["t_block_l"])
        self.bob_bases = [random.choice(["+", "x"]) for _ in range(self.n_rounds)]
        self.bob_angles = [BOB_ANGLE_MAP[b] for b in self.bob_bases]
        self.progress_bar.setMaximum(self.n_rounds)
        self.log(f"[Bob] Bắt đầu phiên {self.n_rounds} lượt | I_dark = {self.i_dark_session:.1f}")
        self._send_tcp({"type": "SESSION_READY", "n_rounds": self.n_rounds, "i_dark": self.i_dark_session})

    def _bob_on_round_ready(self, r_idx: int):
        if r_idx == 0:
            self._set_pipeline_step(1)
        ang = self.bob_angles[r_idx]
        self.semaphore_label.setText(f"{ang}°")
        if self.hw_worker:
            self.hw_worker.enqueue_bob_measure(r_idx, ang, self.wait_ms, n_samples=5)

    def _on_bob_measure_done(self, r_idx: int, adc_med: int):
        ang = self.bob_angles[r_idx]
        b_bit, norm_l, is_blk = decode_bob_2d(adc_med, ang, self.i_dark_session, self.calib_2d)
        self.bob_adcs.append(adc_med)
        self.bob_bits.append(b_bit)
        self.bob_norm_l.append(norm_l)
        self.bob_blocked.append(is_blk)
        self.progress_bar.setValue(r_idx + 1)
        self._send_tcp({"type": "ROUND_ACK", "round": r_idx})

        if len(self.bob_bits) == self.n_rounds:
            blocked_ratio = sum(self.bob_blocked) / self.n_rounds if self.n_rounds else 0.0
            self.log(f"[Bob] Đã đo đủ {self.n_rounds} lượt (gán bit 100%). Gửi danh sách basis để sifting...")
            self._send_tcp({
                "type": "BASES",
                "bob_bases": self.bob_bases,
                "blocked_ratio": round(blocked_ratio, 4),
            })

    def _alice_on_bob_bases(self, msg: dict):
        bob_bases = msg["bob_bases"]
        self.alice_sifted, _, self.matched_indices = sift_keys(
            self.alice_bases, bob_bases, self.alice_bits, self.alice_bits
        )
        n_sif = len(self.alice_sifted)
        if n_sif == 0:
            self._on_fatal_error("Không có vị trí nào trùng basis sau sifting.")
            return
        k = min(n_sif, max(1, round(n_sif * 0.25)))
        sample_positions = sorted(random.sample(range(n_sif), k))
        sample_set = set(sample_positions)
        alice_sample_bits = [self.alice_sifted[i] for i in sample_positions]
        self.alice_remaining = [self.alice_sifted[i] for i in range(n_sif) if i not in sample_set]

        self.log(f"[Alice] Sifting: giữ {n_sif}/{self.n_rounds} bit. Công bố {len(sample_positions)} bit mẫu để kiểm tra QBER & L...")
        self.metric_key_val.setText(f"{len(self.alice_remaining)} bit")
        self.metric_key_sub.setText(f"Sifted {n_sif}/{self.n_rounds} lượt")
        self._set_pipeline_step(2)
        self._send_tcp({
            "type": "SIFT_AND_SAMPLE",
            "matched_indices": self.matched_indices,
            "sample_positions": sample_positions,
            "alice_sample_bits": alice_sample_bits,
        })

    def _bob_on_sift_and_sample(self, msg: dict):
        self.matched_indices = [int(i) for i in msg["matched_indices"]]
        sample_positions = [int(i) for i in msg["sample_positions"]]
        alice_sample_bits = [int(x) for x in msg["alice_sample_bits"]]

        self.bob_sifted = [self.bob_bits[i] for i in self.matched_indices]
        self.bob_norm_l_sifted = [self.bob_norm_l[i] for i in self.matched_indices]

        sample_set = set(sample_positions)
        bob_sample_bits = [self.bob_sifted[i] for i in sample_positions]
        bob_sample_l = [self.bob_norm_l_sifted[i] for i in sample_positions]
        self.bob_remaining = [self.bob_sifted[i] for i in range(len(self.bob_sifted)) if i not in sample_set]

        metrics = compute_public_metrics(alice_sample_bits, bob_sample_bits, bob_sample_l)
        blocked_ratio = sum(self.bob_blocked) / len(self.bob_blocked) if self.bob_blocked else 0.0
        status, status_vi = classify_channel(
            metrics["qber_percent"],
            metrics["mean_L_bit0"],
            blocked_ratio,
            t_q=self.t_q,
            t_l=self.t_l,
            t_block_l=self.t_block_l,
        )

        self._set_channel_banner(status, metrics["qber_percent"], metrics["mean_L_bit0"], status_vi)
        self.metric_key_val.setText(f"{len(self.bob_remaining)} bit")
        self.metric_key_sub.setText(f"Sifted {len(self.bob_sifted)}/{self.n_rounds} lượt")
        self._set_pipeline_step(2, failed=(status != "GREEN"))
        self.log(f"[Bob] {status_vi} | QBER={metrics['qber_percent']:.2f}% | L={metrics['mean_L_bit0']:.3f} | Tỉ lệ mất sáng={blocked_ratio*100:.1f}%")

        self.last_session_summary = {
            "n_rounds": self.n_rounds,
            "n_sifted": len(self.bob_sifted),
            "qber_sample_pct": metrics["qber_percent"],
            "mean_L_bit0": metrics["mean_L_bit0"],
            "blocked_ratio": round(blocked_ratio, 4),
            "channel_status": status,
            "channel_status_vi": status_vi,
            "file_transferred": False,
            "parity_corrected_bits": 0,
            "sha256_match": False,
        }

        self._send_tcp({
            "type": "CHANNEL_CHECK",
            "qber": metrics["qber_percent"],
            "mean_L_bit0": metrics["mean_L_bit0"],
            "blocked_ratio": round(blocked_ratio, 4),
            "status": status,
            "status_vi": status_vi,
        })

        if status != "GREEN":
            self.bob_remaining = []
            self.save_tn5_btn.setEnabled(True)
            self._finish_session_ui("[Bob] Đã HỦY khóa và chặn nhận tệp theo quy tắc an toàn.")

    def _alice_on_channel_check(self, msg: dict):
        status = msg["status"]
        qber = float(msg["qber"])
        mean_l = float(msg["mean_L_bit0"])
        status_vi = msg["status_vi"]
        self._set_channel_banner(status, qber, mean_l, status_vi)
        self.log(f"[Alice] Kết quả kênh từ Bob: {status_vi} (QBER={qber:.2f}%, L={mean_l:.3f})")

        if status != "GREEN":
            self.alice_remaining = []
            self._set_pipeline_step(2, failed=True)
            self._finish_session_ui("[Alice] Kênh KHÔNG an toàn -> Đã HỦY khóa, CHẶN gửi tệp!")
            return

        if not self.alice_remaining:
            self._on_fatal_error("Khóa còn lại rỗng sau khi lấy mẫu.")
            return

        self._set_pipeline_step(3)
        self.log(f"[Alice] Bắt đầu sửa lỗi Parity check theo nhóm 8 bit trên {len(self.alice_remaining)} bit...")
        self._alice_send_parity_blocks(pass_num=1)

    def _alice_send_parity_blocks(self, pass_num: int):
        order = permute_indices(len(self.alice_remaining), pass_num)
        self.alice_perm_cache[pass_num] = order
        blocks = compute_block_parities(self.alice_remaining, order, block_size=8)
        self._send_tcp({
            "type": "PARITY_BLOCKS",
            "pass_num": pass_num,
            "block_size": 8,
            "blocks": [[s, e, p] for s, e, p in blocks],
        })

    def _bob_on_parity_blocks(self, msg: dict):
        self._set_pipeline_step(3)
        self.parity_pass = int(msg["pass_num"])
        self.parity_order = permute_indices(len(self.bob_remaining), self.parity_pass)
        self.parity_active_ranges = []
        for s, e, a_par in msg["blocks"]:
            b_par = parity_of([self.bob_remaining[idx] for idx in self.parity_order[s:e]])
            if a_par != b_par:
                if e - s == 1:
                    self.bob_remaining[self.parity_order[s]] ^= 1
                    self.parity_corrected_count += 1
                else:
                    self.parity_active_ranges.append([s, e])
        self._bob_advance_parity()

    def _bob_advance_parity(self):
        if self.parity_active_ranges:
            ask = []
            for s, e in self.parity_active_ranges:
                mid = (s + e) // 2
                ask.append([s, e, mid])
            self._send_tcp({"type": "PARITY_ASK", "pass_num": self.parity_pass, "ranges": ask})
            return

        if self.parity_pass < 2:
            self._send_tcp({"type": "PARITY_NEXT", "pass_num": self.parity_pass + 1})
        else:
            self.log(f"[Bob] Hoàn tất Parity check: đã sửa {self.parity_corrected_count} bit lỗi. Sẵn sàng tự tạo khóa AES-256 bằng SHA-256.")
            self._send_tcp({"type": "PARITY_DONE", "corrected_bits": self.parity_corrected_count})

    def _alice_on_parity_ask(self, msg: dict):
        p_num = int(msg["pass_num"])
        order = self.alice_perm_cache[p_num]
        parities = []
        for s, _e, mid in msg["ranges"]:
            parities.append(parity_of([self.alice_remaining[idx] for idx in order[s:mid]]))
        self._send_tcp({"type": "PARITY_ANS", "pass_num": p_num, "parities": parities})

    def _bob_on_parity_ans(self, msg: dict):
        next_ranges = []
        for (s, e), a_left_par in zip(self.parity_active_ranges, msg["parities"]):
            mid = (s + e) // 2
            b_left_par = parity_of([self.bob_remaining[idx] for idx in self.parity_order[s:mid]])
            ns, ne = (s, mid) if a_left_par != b_left_par else (mid, e)
            if ne - ns == 1:
                self.bob_remaining[self.parity_order[ns]] ^= 1
                self.parity_corrected_count += 1
            else:
                next_ranges.append([ns, ne])
        self.parity_active_ranges = next_ranges
        self._bob_advance_parity()

    def _alice_on_parity_done(self, msg: dict):
        fixed = int(msg.get("corrected_bits", 0))
        self._set_pipeline_step(4)
        self.metric_key_val.setText(f"{len(self.alice_remaining)} bit")
        self.metric_key_sub.setText(f"Đã sửa Parity: {fixed} bit")
        self.log(f"[Alice] Bob đã sửa xong {fixed} bit. Đang băm SHA-256 tạo khóa AES-256 & mã hóa '{os.path.basename(self.selected_file_path or '')}'...")
        try:
            pkg = encrypt_file_aes_gcm(self.selected_file_path, self.alice_remaining)
        except Exception as e:
            self._on_fatal_error(f"Lỗi mã hóa tệp: {e}")
            return

        enc_bytes = bytes.fromhex(pkg["ciphertext_hex"])
        self.panel_labels["encrypted"].setPixmap(
            bytes_to_noise_pixmap(enc_bytes).scaled(240, 148, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )
        self.panel_labels["decrypted"].setPixmap(QPixmap())
        self.panel_labels["decrypted"].setText(f"Đang gửi tới Bob:\n{pkg['filename']}\n({pkg['size']} B)")

        self._send_tcp({
            "type": "ENCRYPTED_FILE",
            "filename": pkg["filename"],
            "size": pkg["size"],
            "nonce_hex": pkg["nonce_hex"],
            "ciphertext_hex": pkg["ciphertext_hex"],
            "sha256_hex": pkg["sha256_hex"],
        })
        self._set_pipeline_step(5)
        self.log(f"[Alice] Đã gửi tệp mã hóa AES-256-GCM ({len(enc_bytes)} B). KHÓA BÍ MẬT KHÔNG HỀ TRUYỀN QUA MẠNG.")
        self._finish_session_ui("[Alice] Hoàn tất phiên truyền tin an toàn.")

    def _bob_on_encrypted_file(self, msg: dict):
        self._set_pipeline_step(4)
        safe_name = os.path.basename(msg["filename"]) or "tep_nhan.bin"
        nonce = bytes.fromhex(msg["nonce_hex"])
        ciphertext = bytes.fromhex(msg["ciphertext_hex"])
        expected_sha = msg["sha256_hex"]

        self.panel_labels["encrypted"].setPixmap(
            bytes_to_noise_pixmap(ciphertext).scaled(240, 148, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )

        try:
            dec_bytes = decrypt_bytes_aes_gcm(ciphertext, nonce, safe_name, self.bob_remaining)
        except Exception as e:
            self._set_pipeline_step(4, failed=True)
            self.log(f"[Bob] GIẢI MÃ THẤT BẠI (khóa chưa khớp hoặc sai thẻ GCM): {e}")
            self._finish_session_ui()
            return

        actual_sha = hashlib.sha256(dec_bytes).hexdigest()
        sha_ok = (actual_sha == expected_sha)
        recv_dir = os.path.join(ROOT_DIR, "received_files")
        os.makedirs(recv_dir, exist_ok=True)
        out_path = os.path.join(recv_dir, safe_name)
        with open(out_path, "wb") as f:
            f.write(dec_bytes)

        if is_image_file(safe_name):
            pix = QPixmap(out_path)
            if not pix.isNull():
                self.panel_labels["decrypted"].setPixmap(
                    pix.scaled(240, 148, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
        else:
            self.panel_labels["decrypted"].setPixmap(QPixmap())
            self.panel_labels["decrypted"].setText(f"Đã lưu tệp:\nreceived_files/{safe_name}\nSHA-256: {'KHỚP 100%' if sha_ok else 'LỆCH'}")

        if self.last_session_summary is not None:
            self.last_session_summary["file_transferred"] = True
            self.last_session_summary["filename"] = safe_name
            self.last_session_summary["parity_corrected_bits"] = self.parity_corrected_count
            self.last_session_summary["sha256_match"] = sha_ok

        self.metric_key_val.setText(f"{len(self.bob_remaining)} bit")
        self.metric_key_sub.setText(f"Đã sửa Parity: {self.parity_corrected_count} bit")
        self._set_pipeline_step(5)
        self.save_tn5_btn.setEnabled(True)
        self.log(f"[Bob] Giải mã thành công '{safe_name}' ({len(dec_bytes)} B) | SHA-256 khớp: {sha_ok} | Lưu tại received_files/{safe_name}")
        self._finish_session_ui("[Bob] Hoàn tất phiên.")

    def _on_save_tn5_clicked(self):
        if not self.last_session_summary:
            return
        self.save_tn5_btn.setEnabled(False)
        self.log("[TN5] Đang lấy dữ liệu đối chiếu từ Alice để ghi đủ 12 cột CSV...")
        self._send_tcp({"type": "TN5_AUDIT_REQ"})

    def _bob_write_tn5_csv(self, msg: dict):
        import csv
        a_bases = msg["alice_bases"]
        a_bits = msg["alice_bits"]
        a_angles = msg["alice_angles"]

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = os.path.join(ROOT_DIR, "data", f"TN5_{stamp}")
        os.makedirs(out_dir, exist_ok=True)

        rows = []
        sifted_err = []
        for idx in range(min(len(a_bases), len(self.bob_bases), len(self.bob_adcs))):
            matched = int(a_bases[idx] == self.bob_bases[idx])
            if matched:
                sifted_err.append(int(a_bits[idx] != self.bob_bits[idx]))
            rows.append({
                "round": idx + 1,
                "alice_basis": a_bases[idx],
                "alice_bit": a_bits[idx],
                "alice_angle": a_angles[idx],
                "bob_basis": self.bob_bases[idx],
                "bob_angle": self.bob_angles[idx],
                "adc_median": self.bob_adcs[idx],
                "wait_ms": self.wait_ms,
                "bob_bit": self.bob_bits[idx],
                "matched": matched,
                "is_blocked": self.bob_blocked[idx],
                "norm_L": self.bob_norm_l[idx],
            })

        fields = [
            "round", "alice_basis", "alice_bit", "alice_angle",
            "bob_basis", "bob_angle", "adc_median", "wait_ms",
            "bob_bit", "matched", "is_blocked", "norm_L",
        ]
        with open(os.path.join(out_dir, "raw.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

        qber_full = round((sum(sifted_err) / len(sifted_err) * 100.0), 2) if sifted_err else 0.0
        meta = {
            "experiment": "TN5",
            "condition": "lan_demo",
            "rounds": self.n_rounds,
            "wait_ms": self.wait_ms,
            "dark_baseline": {"i_dark_median": self.i_dark_session},
            "qber_full_pct": qber_full,
            **self.last_session_summary,
            "tn5": {
                "ground_truth": "lan_demo",
                "file_transferred": self.last_session_summary.get("file_transferred", False),
                "parity_corrected_bits": self.last_session_summary.get("parity_corrected_bits", 0),
                "sha256_match": self.last_session_summary.get("sha256_match", False),
            },
        }
        with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        self.log(f"[TN5] Đã lưu raw.csv + meta.json vào data/TN5_{stamp}/")

    def closeEvent(self, event):
        if self.network_worker is not None:
            self.network_worker.stop()
        if self.hw_worker is not None:
            self.hw_worker.stop()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
