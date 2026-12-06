"""Giao dien PyQt6 cho he thong Hermex (BB84 dong bo phan cung that tren 2 may LAN)."""
import hashlib
import ipaddress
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
from PyQt6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QIcon, QImage, QLinearGradient,
    QPainter, QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget,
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
CONDITION_PRESETS = [
    ("Demo LAN (mặc định)", "lan_demo"),
    ("Kênh sạch, tắt đèn phòng", "den_tat"),
    ("Kênh sạch, bật đèn phòng", "den_bat"),
    ("Tấm nhựa trong (đối chứng)", "nhua_trong"),
    ("Vật cản đục (tay, giấy)", "vat_can"),
    ("Eve kính 22,5°", "eve_22.5"),
    ("Eve kính 45°", "eve_45"),
    ("Eve kính 67,5°", "eve_67.5"),
    ("Eve kính 90°", "eve_90"),
    ("Thử mù (không báo trước)", "blind_test"),
]
ROLE_BACKGROUND = {"Alice": "#B00E37", "Bob": "#1E2A8C"}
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


def identify_channel_case(
    status: str,
    qber: float,
    mean_l: float,
    blocked_ratio: float,
    t_q: float,
    t_l: float,
    i_dark_session: Optional[float] = None,
    calib: Optional[dict] = None,
) -> dict:
    """Goi ten ro tung truong hop cua kenh (kem goi y xu ly) dua tren ket qua classify_channel."""
    if status == "GREEN":
        if mean_l >= 0.90:
            code, title = "CLEAN", "XANH - Kênh sạch"
            hint = "Không thấy bất thường. Tiếp tục sửa lỗi và mã hóa tệp."
        else:
            code, title = "DIM_OK", "XANH - Kênh sạch, sáng hơi giảm"
            hint = (
                "Ánh sáng giảm nhẹ nhưng còn trên ngưỡng (vật trong suốt không phân cực "
                "hoặc đèn phòng đổi). Không báo nhầm."
            )
    elif status == "YELLOW":
        if blocked_ratio >= 0.95 or mean_l < 0.05:
            code, title = "LOST_BEAM", "VÀNG - Mất tia"
            hint = (
                "Gần như không còn ánh sáng tới LDR. Kiểm tra laser đã bật, tia thẳng vào "
                "cảm biến, cáp Bob. Tạm dừng, chạy lại phiên sau khi sửa."
            )
        else:
            code, title = "OBSTACLE", "VÀNG - Vật cản che tia"
            hint = "Có vật đục che ngang tia (tay, giấy). Tạm dừng, bỏ vật cản ra rồi chạy lại phiên."
    else:
        if qber > t_q and mean_l < t_l:
            code, title = "EVE_FULL", "ĐỎ - Nghi Eve chèn kính phân cực"
            hint = "Sai số bit vượt ngưỡng và ánh sáng L giảm. Hủy khóa, chặn gửi tệp."
        elif mean_l < t_l:
            code, title = "EVE_BLIND", "ĐỎ - Nghi Eve góc nhỏ (L giảm)"
            hint = (
                "Sai số bit còn thấp nhưng ánh sáng L dưới ngưỡng, đúng dấu hiệu kính góc 22,5°. "
                "Hủy khóa, chặn gửi tệp."
            )
        else:
            code, title = "BIT_ERROR", "ĐỎ - Sai số bit cao, sáng bình thường"
            hint = (
                "Có thể lệch hiệu chuẩn, nhiễu cơ khí hoặc đèn phòng đổi, cũng có thể là Eve. "
                "Khóa vẫn bị hủy. Đo lại nền tối rồi chạy lại."
            )

    notes: List[str] = []
    if calib is None:
        notes.append("Chưa có calib_2d.json nên đang dùng ngưỡng mặc định.")
    elif i_dark_session is not None:
        i_dark_cal = float(calib.get("i_dark_cal", i_dark_session))
        shift = abs(i_dark_session - i_dark_cal)
        if shift > max(150.0, 0.15 * i_dark_cal):
            notes.append(
                f"Nền tối phiên ({i_dark_session:.0f}) lệch {shift:.0f} so với lúc hiệu chuẩn ({i_dark_cal:.0f}), nên đo lại nền tối."
            )
    return {"code": code, "title": title, "hint": " ".join([hint] + notes)}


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
/* Bang mau theo web slide: night #080B33, deep #131C7A, cobalt #2B2FE8, sun #FFD43B, crimson #B00E37, mint #6FE3B4 */
QMainWindow {
    background-color: #A80E34;
}

QWidget#CentralRoot {
    background: transparent;
    color: #080B33;
    font-family: "Be Vietnam Pro", "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 13px;
}

QFrame#TopBar {
    background-color: #080B33;
    border-bottom: 3px solid #FFD43B;
}

QLabel#BrandTitle {
    color: #FFFFFF;
    font-size: 20px;
    font-weight: 800;
    letter-spacing: 3px;
}

QLabel#BrandSub {
    color: #C9D0FF;
    font-size: 12px;
    font-weight: 500;
}

QFrame#RoleSegment {
    background-color: #101757;
    border: 1px solid #2D3AA8;
    border-radius: 6px;
}

QPushButton#RoleSegAlice, QPushButton#RoleSegBob {
    background-color: transparent;
    color: #C9D0FF;
    border: none;
    border-radius: 4px;
    padding: 7px 16px;
    font-size: 12px;
    font-weight: 700;
    min-height: 20px;
}

QPushButton#RoleSegAlice:hover, QPushButton#RoleSegBob:hover {
    background-color: #1C267E;
    color: #FFFFFF;
}

QPushButton#RoleSegAlice:checked {
    background-color: #FFD43B;
    color: #080B33;
    font-weight: 800;
}

QPushButton#RoleSegBob:checked {
    background-color: #8F9BFF;
    color: #080B33;
    font-weight: 800;
}

QLabel#CalibChipOk {
    background-color: #0E1559;
    color: #FFD43B;
    border: 1px solid #3B47B8;
    border-radius: 4px;
    padding: 5px 12px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 600;
}

QLabel#CalibChipWarn {
    background-color: #2E2106;
    color: #FFD43B;
    border: 1px solid #8A6A16;
    border-radius: 4px;
    padding: 5px 12px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 600;
}

QFrame#SidebarCard {
    background-color: #FFFFFF;
    border: 2px solid #080B33;
    border-radius: 6px;
}

QFrame#StepDivider {
    background-color: #E6EBF2;
    max-height: 1px;
    min-height: 1px;
}

QLabel#StepBadge {
    background-color: #2B2FE8;
    color: #FFFFFF;
    border-radius: 4px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 800;
}

QLabel#SidebarHeading {
    color: #080B33;
    font-size: 12px;
    font-weight: 800;
    letter-spacing: 0.6px;
}

QLabel#FieldLabel {
    color: #232A52;
    font-size: 12px;
    font-weight: 700;
}

QLabel#MutedNote {
    color: #555D85;
    font-size: 11px;
    font-weight: 500;
}

QLabel#ParamsPill {
    background-color: #EEF0FA;
    color: #1F2FBF;
    border: none;
    border-radius: 4px;
    padding: 5px 8px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 700;
}

QFrame#FileDropBox {
    background-color: #FFF9DB;
    border: 2px dashed #080B33;
    border-radius: 4px;
}

QLabel#FileNameChip {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 4px;
    padding: 6px 10px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
}

QFrame#HeroChamber {
    background: #16206A;
    border: 2px solid #FFD43B;
    border-radius: 6px;
}

QLabel#HeroStep[stepState="idle"] {
    background-color: #1E2A8C;
    color: #9EA9EE;
    border: 1px solid #2B3798;
    border-radius: 4px;
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#HeroStep[stepState="active"] {
    background-color: #FFD43B;
    color: #080B33;
    border: 1px solid #FFD43B;
    border-radius: 4px;
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 800;
}

QLabel#HeroStep[stepState="done"] {
    background-color: #2B2FE8;
    color: #FFFFFF;
    border: 1px solid #8F9BFF;
    border-radius: 4px;
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 700;
}

QLabel#HeroStep[stepState="error"] {
    background-color: #B00E37;
    color: #FFFFFF;
    border: 1px solid #FF6B86;
    border-radius: 4px;
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 800;
}

QFrame#HeroKpiCard {
    background-color: rgba(14, 22, 84, 0.9);
    border: 1px solid #2E3BA8;
    border-left: 4px solid #FFD43B;
    border-radius: 4px;
}

QLabel#HeroKpiTitle {
    color: #9AA6F0;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.4px;
}

QLabel#HeroKpiValue {
    color: #FFFFFF;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 20px;
    font-weight: 800;
}

QLabel#HeroKpiSub {
    color: #AEB8F5;
    font-size: 10.5px;
    font-weight: 500;
}

QTabWidget#WorkspaceTabs::pane {
    background-color: #FFFFFF;
    border: 2px solid #080B33;
    border-radius: 6px;
    top: -1px;
}

QTabWidget#WorkspaceTabs QTabBar {
    background: transparent;
}

QTabWidget#WorkspaceTabs QTabBar::tab {
    background-color: transparent;
    color: #FFE0E5;
    border: 2px solid transparent;
    border-bottom: none;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    padding: 9px 18px;
    margin-right: 4px;
    font-size: 12.5px;
    font-weight: 700;
}

QMainWindow[role="bob"] QTabWidget#WorkspaceTabs QTabBar::tab:!selected {
    color: #D6DBFF;
}

QMainWindow[role="bob"] QFrame#HeroChamber {
    background: #B00E37;
}

QTabWidget#WorkspaceTabs QTabBar::tab:hover:!selected {
    color: #FFFFFF;
    border: 2px solid rgba(255, 255, 255, 0.45);
    border-bottom: none;
}

QTabWidget#WorkspaceTabs QTabBar::tab:selected {
    background-color: #FFD43B;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: none;
    font-weight: 800;
}

QFrame#LightPipeCard {
    background-color: #FFFFFF;
    border: 2px solid #080B33;
    border-radius: 6px;
}

QFrame#DarkPipeCard {
    background-color: #080B33;
    border: 2px solid #080B33;
    border-radius: 6px;
}

QFrame#LightPipeCard[flow="on"] {
    border: 2px solid #2B2FE8;
}

QFrame#DarkPipeCard[flow="on"] {
    border: 2px solid #FFD43B;
}

QLabel#CardEyebrow {
    color: #2B2FE8;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.5px;
}

QLabel#DarkCardEyebrow {
    color: #FFD43B;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.5px;
}

QLabel#StagePillLight {
    background-color: #E9EAFF;
    color: #2B2FE8;
    border-radius: 4px;
    padding: 2px 9px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 800;
}

QLabel#StagePillDark {
    background-color: #16217A;
    color: #FFD43B;
    border-radius: 4px;
    padding: 2px 9px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
    font-weight: 800;
}

QLabel#FlowArrowBadge {
    background-color: #FFD43B;
    color: #080B33;
    border: none;
    border-radius: 4px;
    font-size: 15px;
    font-weight: 800;
}

QLabel#FlowArrowBadge[flow="on"] {
    background-color: #2B2FE8;
    color: #FFFFFF;
}

QLabel#PreviewWell {
    background-color: #F7F9FF;
    color: #4D5582;
    border: 1.5px dashed #C3CCFA;
    border-radius: 4px;
    padding: 8px;
    font-size: 12px;
    font-weight: 500;
}

QLabel#PreviewWellDark {
    background-color: #050826;
    color: #AEB6F2;
    border: 1px solid #293696;
    border-radius: 4px;
    padding: 8px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}

QFrame#LiveTicker {
    background-color: #EEF0FA;
    border: none;
    border-left: 4px solid #FFD43B;
    border-radius: 4px;
}

QLabel#TickerDot {
    background-color: #2B2FE8;
    border-radius: 4px;
}

QLabel#LiveTickerText {
    color: #232A52;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
}

QComboBox, QLineEdit, QSpinBox {
    background-color: #F7F9FF;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 4px;
    padding: 5px 10px;
    min-height: 22px;
    font-weight: 600;
    selection-background-color: #2B2FE8;
    selection-color: #FFFFFF;
}

QComboBox:hover, QLineEdit:hover, QSpinBox:hover {
    border-color: #8D90F4;
}

QSpinBox {
    padding-right: 24px;
}

QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 22px;
    background-color: transparent;
    border: none;
}

QSpinBox::up-button {
    subcontrol-position: top right;
}

QSpinBox::down-button {
    subcontrol-position: bottom right;
}

QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background-color: #E5E9FF;
}

QSpinBox::up-arrow, QSpinBox::down-arrow {
    image: none;
    width: 0;
    height: 0;
    border: none;
}

QComboBox:focus, QLineEdit:focus, QSpinBox:focus {
    background-color: #FFFFFF;
    border: 2px solid #2B2FE8;
}

QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {
    background-color: #EEF1FA;
    color: #7A82AE;
    border-color: #E0E5F5;
}

QComboBox::drop-down {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background-color: transparent;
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
    border: 1.5px solid #2B2FE8;
    selection-background-color: #2B2FE8;
    selection-color: #FFFFFF;
    outline: 0;
}

QPushButton {
    background-color: #FFFFFF;
    color: #080B33;
    border: 1.5px solid #080B33;
    border-radius: 4px;
    padding: 7px 12px;
    font-weight: 700;
    min-height: 20px;
}

QPushButton:hover {
    background-color: #EEF1FF;
    color: #2B2FE8;
    border-color: #8D90F4;
}

QPushButton:pressed {
    background-color: #DCE2FD;
}

QPushButton:disabled {
    background-color: #F1F3FA;
    color: #8E96BC;
    border-color: #DCE2F2;
}

QPushButton#SoftCobaltBtn {
    background-color: #E9EAFF;
    color: #1F2FBF;
    border: none;
    border-radius: 4px;
    padding: 8px 12px;
    font-weight: 700;
}

QPushButton#SoftCobaltBtn:hover {
    background-color: #2B2FE8;
    color: #FFFFFF;
}

QPushButton#SoftCobaltBtn:disabled {
    background-color: #ECEFFA;
    color: #8E96BC;
}

QPushButton#PrimaryBtn {
    background-color: #FFD43B;
    color: #080B33;
    border: 2px solid #080B33;
    border-bottom: 4px solid #080B33;
    border-radius: 4px;
    padding: 11px 16px;
    font-size: 14px;
    font-weight: 800;
}

QPushButton#PrimaryBtn:hover {
    background-color: #2B2FE8;
    color: #FFFFFF;
    border-color: #080B33;
}

QPushButton#PrimaryBtn:pressed {
    background-color: #1F2FBF;
    color: #FFFFFF;
}

QPushButton#PrimaryBtn:disabled {
    background-color: #E7E9F6;
    color: #7D85AD;
    border: 1.5px solid #C9D0EB;
}

QPushButton#LinkBtn {
    background-color: #FFFFFF;
    color: #2B2FE8;
    border: 1.5px solid #080B33;
    border-radius: 4px;
    padding: 4px 12px;
    font-size: 11px;
    font-weight: 700;
    min-height: 16px;
}

QPushButton#LinkBtn:hover {
    background-color: #2B2FE8;
    color: #FFFFFF;
    border-color: #2B2FE8;
}

QPushButton#GhostDarkBtn {
    background-color: transparent;
    color: #C0C7FA;
    border: 1px solid #3542A8;
    border-radius: 4px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 600;
    min-height: 16px;
}

QPushButton#GhostDarkBtn:hover {
    background-color: #FFD43B;
    color: #080B33;
    border-color: #FFD43B;
}

QProgressBar#LaserProgress {
    background-color: #080B33;
    color: #FFFFFF;
    border: none;
    border-radius: 4px;
    text-align: center;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 700;
    min-height: 22px;
}

QProgressBar#LaserProgress::chunk {
    background-color: #2B44FF;
    border-radius: 4px;
}

QPlainTextEdit#LogConsole, QPlainTextEdit#PacketConsole {
    background-color: #050826;
    color: #E9ECFF;
    border: 1px solid #26318C;
    border-radius: 4px;
    padding: 8px;
    font-family: "JetBrains Mono", "Cascadia Mono", "Consolas", monospace;
    font-size: 11.5px;
    selection-background-color: #2B2FE8;
    selection-color: #FFFFFF;
}

QSplitter::handle {
    background-color: #D2DAFA;
    border-radius: 2px;
}

QSplitter::handle:hover {
    background-color: #FFD43B;
}

QScrollBar:vertical {
    background: transparent;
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


def _banner_css(bg: str, fg: str, border: str) -> str:
    return (
        f"padding: 4px 14px; border: 2px solid {border}; border-radius: 4px; "
        f"background: {bg}; color: {fg}; font-weight: 800;"
    )


def _add_shadow(widget: QWidget, blur: int = 30, dy: int = 8, alpha: int = 45, color=(60, 0, 15)) -> None:
    fx = QGraphicsDropShadowEffect(widget)
    fx.setBlurRadius(blur)
    fx.setOffset(dy, dy)
    fx.setColor(QColor(color[0], color[1], color[2], alpha))
    widget.setGraphicsEffect(fx)


def _build_hermex_app_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QBrush(QColor("#080B33")))
    p.setPen(QPen(QColor("#FF2E55"), 4))
    p.drawRoundedRect(QRectF(4, 4, 56, 56), 8, 8)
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
        self.setFixedSize(38, 38)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        glow = QRadialGradient(cx, cy, 19.0)
        glow.setColorAt(0.55, QColor(255, 46, 85, 90))
        glow.setColorAt(1.0, QColor(255, 46, 85, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(QPointF(cx, cy), 19.0, 19.0)
        p.setPen(QPen(QColor("#FFFFFF"), 2.0))
        p.setBrush(QBrush(QColor("#131C7A")))
        p.drawEllipse(QPointF(cx, cy), 13.0, 13.0)
        p.setPen(QPen(QColor("#FFD43B"), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - 7.0, cy + 7.0), QPointF(cx + 7.0, cy - 7.0))
        p.setBrush(QBrush(QColor("#FF2E55")))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), 3.0, 3.0)
        p.end()


class _ArrowComboBox(QComboBox):
    """QComboBox ve tam giac mui ten vector thay vi QSS border box."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() - 12.5
        cy = self.height() / 2.0
        color = QColor("#2B2FE8") if self.isEnabled() else QColor("#9AA8C4")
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
        color = QColor("#2B2FE8") if self.isEnabled() else QColor("#9AA8C4")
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


class _ThresholdBar(QWidget):
    """Thanh chi bao muc QBER/L kem vach danh dau nguong an toan."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ratio = 0.0
        self._threshold: Optional[float] = None
        self._state = "IDLE"
        self.setFixedHeight(8)

    def set_value(self, ratio: float, threshold: Optional[float], state: str) -> None:
        self._ratio = max(0.0, min(1.0, float(ratio)))
        self._threshold = None if threshold is None else max(0.0, min(1.0, float(threshold)))
        self._state = (state or "IDLE").upper()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        r = 2.0

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(255, 255, 255, 34)))
        p.drawRoundedRect(QRectF(0.0, 1.0, w, h - 2.0), r, r)

        fill_colors = {
            "GREEN": QColor("#8F9BFF"),
            "LGREEN": QColor("#10B981"),
            "YELLOW": QColor("#FFD43B"),
            "RED": QColor("#FF2E55"),
            "IDLE": QColor("#5666E8"),
        }
        fill = fill_colors.get(self._state, fill_colors["IDLE"])
        if self._ratio > 0.0:
            fw = max(h, w * self._ratio)
            p.setBrush(QBrush(fill))
            p.drawRoundedRect(QRectF(0.0, 1.0, min(w, fw), h - 2.0), r, r)

        if self._threshold is not None:
            tx = max(2.0, min(w - 2.0, w * self._threshold))
            p.setPen(QPen(QColor("#FFFFFF"), 1.8))
            p.drawLine(QPointF(tx, 0.0), QPointF(tx, h))
        p.end()


class _Backdrop(QWidget):
    """Nen chinh: do tham chuyen dan, co vet sang goc tren va viền toi (vignette) tao chieu sau."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.color = "#B00E37"

    def set_color(self, color: str) -> None:
        self.color = color
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.color))
        p.end()


class _GlowFrame(QFrame):
    """Khung hero co hai vet sang mem (do laser goc phai, chàm goc trai) ve phia sau noi dung."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        from PyQt6.QtGui import QPainterPath
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), 5.0, 5.0)
        p.setClipPath(clip)
        p.end()


class PreviewWellLabel(QLabel):
    """O xem truoc: khi chua co anh se ve bieu tuong (tep / khoa / mo khoa) phia tren dong chu."""

    def __init__(self, kind: str, dark: bool, text: str = "", parent=None):
        super().__init__(text, parent)
        self._kind = kind
        self._dark = dark
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)

    def setPixmap(self, pm) -> None:
        super().setPixmap(pm)
        has_img = pm is not None and not pm.isNull()
        self.setAlignment(
            Qt.AlignmentFlag.AlignCenter if has_img
            else (Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
        )

    def paintEvent(self, event):
        super().paintEvent(event)
        pm = self.pixmap()
        if pm is not None and not pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() / 2.0
        cy = max(40.0, self.height() * 0.36)
        col = QColor("#FFD43B") if self._dark else QColor("#2B2FE8")
        soft = QColor(col.red(), col.green(), col.blue(), 36)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(soft))
        p.drawEllipse(QPointF(cx, cy), 34.0, 34.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if self._kind == "file":
            poly = QPolygonF([
                QPointF(cx - 13, cy - 18), QPointF(cx + 5, cy - 18), QPointF(cx + 13, cy - 10),
                QPointF(cx + 13, cy + 18), QPointF(cx - 13, cy + 18),
            ])
            p.drawPolygon(poly)
            p.drawLine(QPointF(cx + 5, cy - 18), QPointF(cx + 5, cy - 10))
            p.drawLine(QPointF(cx + 5, cy - 10), QPointF(cx + 13, cy - 10))
            p.drawLine(QPointF(cx - 7, cy + 1), QPointF(cx + 7, cy + 1))
            p.drawLine(QPointF(cx - 7, cy + 9), QPointF(cx + 3, cy + 9))
        else:
            p.drawRoundedRect(QRectF(cx - 14, cy - 2, 28, 22), 3, 3)
            if self._kind == "lock":
                p.drawArc(QRectF(cx - 9, cy - 20, 18, 22), 0, 180 * 16)
                p.drawLine(QPointF(cx - 9, cy - 9), QPointF(cx - 9, cy - 2))
                p.drawLine(QPointF(cx + 9, cy - 9), QPointF(cx + 9, cy - 2))
            else:
                p.drawArc(QRectF(cx - 9, cy - 20, 18, 22), 0, 180 * 16)
                p.drawLine(QPointF(cx - 9, cy - 9), QPointF(cx - 9, cy - 4))
            p.setBrush(QBrush(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy + 9), 2.6, 2.6)
        p.end()


class OpticalBenchLabel(QLabel):
    """Mo phong truc quan buong laser 650nm, kinh phan cuc servo, kenh truyen va cam bien LDR."""

    def __init__(self, parent=None):
        super().__init__("- °", parent)
        self._angle: Optional[int] = None
        self._channel_status = "IDLE"
        self._mean_l: Optional[float] = None
        self._phase = 0.0
        self.bench_bg = "#0E1648"
        self._anim = QTimer(self)
        self._anim.setInterval(33)
        self._anim.timeout.connect(self._tick)
        self.setMinimumSize(400, 186)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def showEvent(self, event):
        super().showEvent(event)
        self._anim.start()

    def hideEvent(self, event):
        self._anim.stop()
        super().hideEvent(event)

    def _tick(self):
        if self._angle is None and self._channel_status == "IDLE":
            return
        self._phase = (self._phase + 0.012) % 1.0
        self.update()

    def _draw_photons(self, p: QPainter, x1: float, x2: float, y: float, fade: float = 1.0) -> None:
        if x2 <= x1:
            return
        span = x2 - x1
        for k in range(4):
            t = (self._phase + k / 4.0) % 1.0
            x = x1 + span * t
            edge = min(t, 1.0 - t) * 6.0
            a = int(255 * min(1.0, edge) * fade)
            if a <= 0:
                continue
            glow = QRadialGradient(x, y, 9.0)
            glow.setColorAt(0.0, QColor(255, 255, 255, a))
            glow.setColorAt(0.35, QColor(255, 120, 140, int(a * 0.8)))
            glow.setColorAt(1.0, QColor(255, 46, 85, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(glow))
            p.drawEllipse(QPointF(x, y), 9.0, 9.0)

    def set_bench_bg(self, color: str) -> None:
        self.bench_bg = color
        self.update()

    def setText(self, text: str) -> None:
        super().setText(text)
        digits = "".join(ch for ch in text if ch.isdigit())
        self._angle = int(digits) if digits else None
        self.update()

    def set_channel_state(self, status: str, mean_l: Optional[float] = None) -> None:
        self._channel_status = (status or "IDLE").upper()
        self._mean_l = mean_l
        self.update()

    def _draw_beam(self, p: QPainter, x1: float, x2: float, y: float, intensity: float) -> None:
        if x2 <= x1 or intensity <= 0.0:
            return
        a_halo = max(12, min(80, int(68 * intensity)))
        a_mid = max(24, min(195, int(175 * intensity)))
        a_core = max(35, min(255, int(245 * intensity)))
        p.setPen(QPen(QColor(255, 46, 85, a_halo), 10.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x1, y), QPointF(x2, y))
        p.setPen(QPen(QColor(255, 55, 98, a_mid), 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x1, y), QPointF(x2, y))
        p.setPen(QPen(QColor(255, 215, 226, a_core), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(x1, y), QPointF(x2, y))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        p.setBrush(QColor(self.bench_bg))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.drawRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), 4.0, 4.0)

        p.setPen(QPen(QColor(110, 130, 240, 40), 1.0))
        gx = 24.0
        while gx < w - 12:
            p.drawLine(QPointF(gx, 10.0), QPointF(gx, h - 10.0))
            gx += 28.0
        gy = 24.0
        while gy < h - 10:
            p.drawLine(QPointF(10.0, gy), QPointF(w - 10.0, gy))
            gy += 28.0

        beam_y = h * 0.43
        emit_x = 80.0
        pol_cx = max(178.0, w * 0.37)
        pol_r = max(36.0, min(56.0, h * 0.29))
        mid_x = w * 0.65
        det_x = w - 92.0

        active = self._angle is not None or self._channel_status != "IDLE"
        pre_i = 0.85 if active else 0.42
        self._draw_beam(p, emit_x, pol_cx - 4.0, beam_y, pre_i)

        if self._channel_status == "GREEN":
            self._draw_beam(p, pol_cx + 4.0, det_x + 4.0, beam_y, 1.0)
        elif self._channel_status == "YELLOW":
            self._draw_beam(p, pol_cx + 4.0, mid_x - 8.0, beam_y, 0.82)
            p.setPen(QPen(QColor(255, 46, 85, 55), 1.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(mid_x + 10.0, beam_y), QPointF(det_x + 4.0, beam_y))
        elif self._channel_status == "RED":
            self._draw_beam(p, pol_cx + 4.0, mid_x - 3.0, beam_y, 0.90)
            self._draw_beam(p, mid_x + 4.0, det_x + 4.0, beam_y, 0.36)
        else:
            post_i = 0.72 if self._angle is not None else 0.35
            self._draw_beam(p, pol_cx + 4.0, det_x + 4.0, beam_y, post_i)

        if active:
            if self._channel_status in ("RED", "YELLOW"):
                stop_x = mid_x - 10.0
                self._draw_photons(p, emit_x, stop_x, beam_y, 1.0)
            else:
                self._draw_photons(p, emit_x, det_x, beam_y, 1.0)

        # Cum phat Laser 650nm ben trai
        p.setBrush(QBrush(QColor("#131C7A")))
        p.setPen(QPen(QColor("#5C6BE0"), 1.5))
        p.drawRoundedRect(QRectF(20.0, beam_y - 14.0, 52.0, 28.0), 4.0, 4.0)
        p.setBrush(QBrush(QColor("#8E9BFF")))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(71.0, beam_y - 6.0, 8.0, 12.0), 2.0, 2.0)
        glow_emit = QRadialGradient(emit_x, beam_y, 12.0)
        glow_emit.setColorAt(0.0, QColor(255, 46, 85, 220))
        glow_emit.setColorAt(1.0, QColor(255, 46, 85, 0))
        p.setBrush(QBrush(glow_emit))
        p.drawEllipse(QPointF(emit_x, beam_y), 12.0, 12.0)
        p.setPen(QPen(QColor("#FFD43B")))
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.drawText(QRectF(6.0, beam_y + 20.0, 92.0, 18.0), Qt.AlignmentFlag.AlignCenter, "LASER 650nm")

        # Kinh phan cuc xoay (Servo MG996R)
        aura_color = {
            "GREEN": QColor(143, 155, 255, 40),
            "YELLOW": QColor(255, 212, 59, 42),
            "RED": QColor(255, 46, 85, 52),
        }.get(self._channel_status, QColor(80, 100, 240, 28))
        p.setBrush(QBrush(aura_color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(pol_cx, beam_y), pol_r + 7.0, pol_r + 7.0)

        ring_col = {
            "GREEN": QColor("#8F9BFF"),
            "YELLOW": QColor("#FFD43B"),
            "RED": QColor("#FF4D6D"),
        }.get(self._channel_status, QColor("#7E8CF2" if active else "#4754B8"))
        p.setBrush(QBrush(QColor("#18237A")))
        p.setPen(QPen(ring_col, 2.2))
        p.drawEllipse(QPointF(pol_cx, beam_y), pol_r, pol_r)

        for deg in range(0, 360, 15):
            rad = math.radians(deg)
            major = (deg % 45 == 0)
            p.setPen(QPen(QColor("#AAB6FA" if major else "#3E4BA6"), 1.5 if major else 1.0))
            r_in = pol_r - (7.0 if major else 4.0)
            p.drawLine(
                QPointF(pol_cx + r_in * math.sin(rad), beam_y - r_in * math.cos(rad)),
                QPointF(pol_cx + (pol_r - 1.5) * math.sin(rad), beam_y - (pol_r - 1.5) * math.cos(rad)),
            )

        p.setPen(QPen(QColor(150, 165, 255, 45), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(pol_cx - pol_r * 0.72, beam_y), QPointF(pol_cx + pol_r * 0.72, beam_y))
        p.drawLine(QPointF(pol_cx, beam_y - pol_r * 0.72), QPointF(pol_cx, beam_y + pol_r * 0.72))

        angle_deg = self._angle if self._angle is not None else 0
        rad = math.radians(angle_deg)
        slit_r = pol_r * 0.78
        dx = slit_r * math.sin(rad)
        dy = -slit_r * math.cos(rad)
        slit_col = QColor("#FFD43B") if self._angle is not None else QColor("#7F8CDC")
        p.setPen(QPen(slit_col, 4.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(pol_cx - dx, beam_y - dy), QPointF(pol_cx + dx, beam_y + dy))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#FF2E55") if active else QColor("#8791C4")))
        p.drawEllipse(QPointF(pol_cx, beam_y), 4.6, 4.6)

        basis_txt = ""
        if self._angle is not None:
            mod_a = self._angle % 180
            if mod_a in (0, 90):
                basis_txt = " | Cơ sở +"
            elif mod_a in (45, 135):
                basis_txt = " | Cơ sở ×"
        readout = f"{self._angle}°{basis_txt}" if self._angle is not None else "Chờ lệnh servo"
        pill_rect = QRectF(pol_cx - 72.0, h - 30.0, 144.0, 22.0)
        p.setBrush(QBrush(QColor("#131C7A")))
        p.setPen(QPen(QColor("#3E4BB8"), 1.0))
        p.drawRoundedRect(pill_rect, 4.0, 4.0)
        p.setPen(QPen(QColor("#FFFFFF")))
        p.setFont(QFont("JetBrains Mono", 9, QFont.Weight.Bold))
        p.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, readout)

        # Khu vuc kenh truyen giua kinh va cam bien LDR
        if self._channel_status == "YELLOW":
            obs = QRectF(mid_x - 8.0, beam_y - 30.0, 16.0, 60.0)
            p.setBrush(QBrush(QColor("#FFD43B")))
            p.setPen(QPen(QColor("#080B33"), 2.0))
            p.drawRoundedRect(obs, 4.0, 4.0)
            p.setPen(QPen(QColor("#FFD43B")))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.drawText(QRectF(mid_x - 52.0, beam_y + 36.0, 104.0, 20.0), Qt.AlignmentFlag.AlignCenter, "VẬT CẢN ĐỤC")
        elif self._channel_status == "RED":
            glow_eve = QRadialGradient(mid_x, beam_y, 28.0)
            glow_eve.setColorAt(0.0, QColor(255, 46, 85, 110))
            glow_eve.setColorAt(1.0, QColor(255, 46, 85, 0))
            p.setBrush(QBrush(glow_eve))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(mid_x, beam_y), 28.0, 28.0)
            p.setBrush(QBrush(QColor("#4F081B")))
            p.setPen(QPen(QColor("#FF2E55"), 2.2))
            p.drawEllipse(QPointF(mid_x, beam_y), 10.0, 28.0)
            p.setPen(QPen(QColor("#FFD43B"), 2.2))
            p.drawLine(QPointF(mid_x - 5.0, beam_y - 16.0), QPointF(mid_x + 5.0, beam_y + 16.0))
            badge_eve = QRectF(mid_x - 46.0, beam_y + 34.0, 92.0, 20.0)
            p.setBrush(QBrush(QColor("#B00E37")))
            p.setPen(QPen(QColor("#FF8DA0"), 1.0))
            p.drawRoundedRect(badge_eve, 3.0, 3.0)
            p.setPen(QPen(QColor("#FFFFFF")))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.drawText(badge_eve, Qt.AlignmentFlag.AlignCenter, "NGHI NGỜ EVE")
        elif self._channel_status == "GREEN":
            badge_ok = QRectF(mid_x - 44.0, beam_y + 22.0, 88.0, 20.0)
            p.setBrush(QBrush(QColor("#2B2FE8")))
            p.setPen(QPen(QColor("#8F9BFF"), 1.0))
            p.drawRoundedRect(badge_ok, 3.0, 3.0)
            p.setPen(QPen(QColor("#FFFFFF")))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
            p.drawText(badge_ok, Qt.AlignmentFlag.AlignCenter, "KÊNH AN TOÀN")
        else:
            p.setPen(QPen(QColor("#9AA5E6")))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Medium))
            p.drawText(QRectF(mid_x - 56.0, beam_y + 16.0, 112.0, 20.0), Qt.AlignmentFlag.AlignCenter, "Kênh truyền tự do")

        # Cam bien LDR ben phai
        det_cx = det_x + 30.0
        ldr_col = {
            "GREEN": QColor("#8F9BFF"),
            "YELLOW": QColor("#7E89BC"),
            "RED": QColor("#FF6B86"),
        }.get(self._channel_status, QColor("#FFD43B" if active else "#4F5AA6"))
        ldr_glow = QRadialGradient(det_cx - 10.0, beam_y, 26.0)
        ldr_glow.setColorAt(0.0, QColor(ldr_col.red(), ldr_col.green(), ldr_col.blue(), 175))
        ldr_glow.setColorAt(1.0, QColor(ldr_col.red(), ldr_col.green(), ldr_col.blue(), 0))
        p.setBrush(QBrush(ldr_glow))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(det_cx - 10.0, beam_y), 26.0, 26.0)

        p.setBrush(QBrush(QColor("#131C7A")))
        p.setPen(QPen(ldr_col, 2.0))
        p.drawRoundedRect(QRectF(det_x + 6.0, beam_y - 16.0, 48.0, 32.0), 4.0, 4.0)
        p.setBrush(QBrush(ldr_col))
        p.drawEllipse(QPointF(det_x + 14.0, beam_y), 5.0, 9.0)

        p.setPen(QPen(QColor("#8F9BFF")))
        p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Bold))
        p.drawText(QRectF(w - 106.0, beam_y + 21.0, 98.0, 16.0), Qt.AlignmentFlag.AlignCenter, "CẢM BIẾN LDR")
        if self._mean_l is not None:
            p.setPen(QPen(ldr_col))
            p.setFont(QFont("JetBrains Mono", 8, QFont.Weight.Bold))
            p.drawText(QRectF(w - 106.0, beam_y + 37.0, 98.0, 16.0), Qt.AlignmentFlag.AlignCenter, f"L={self._mean_l:.2f}")
        p.end()


PolarizerDialLabel = OpticalBenchLabel


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hermex - Hệ thống QKD BB84 (2 trạm LAN)")
        self.resize(1320, 880)
        self.setMinimumSize(1180, 800)
        app = QApplication.instance()
        if app is not None and app.style().objectName().lower() != "fusion":
            app.setStyle("Fusion")
        self.setWindowIcon(_build_hermex_app_icon())
        self.setStyleSheet(HERMEX_THEME_QSS)

        self.calib_2d = load_calib_2d()
        self.i_dark_session = float(self.calib_2d["i_dark_cal"]) if self.calib_2d else 500.0
        self.n_samples = 5
        self._dark_measured = False
        self._round_flying = False
        self._flow_step = -1
        self._flow_failed = False
        self._flow_phase = 0
        self._noise_on = False
        self.flow_timer = QTimer(self)
        self.flow_timer.timeout.connect(self._flow_tick)

        self.network_worker: Optional[NetworkWorker] = None
        self.hw_worker: Optional[HardwareSessionWorker] = None
        self.detect_worker: Optional[AutoDetectComWorker] = None
        self.dark_worker: Optional[DarkMeasureWorker] = None

        self._reset_session_state()
        self.selected_file_path: Optional[str] = None
        self.flash_state = False
        self.flash_timer = QTimer(self)
        self.flash_timer.timeout.connect(self._toggle_flash)

        self._log_count = 0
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

    def _make_card(self, obj_name: str, margins=(12, 11, 12, 11), spacing: int = 8, cls=QFrame) -> tuple[QFrame, QVBoxLayout]:
        card = cls()
        card.setObjectName(obj_name)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(*margins)
        lay.setSpacing(spacing)
        return card, lay

    def _make_metric_card(
        self, title: str, default_val: str, default_sub: str, with_bar: bool = False,
        accent: str = "#FFD43B"
    ) -> tuple[QFrame, QLabel, QLabel, Optional[_ThresholdBar]]:
        card, lay = self._make_card("HeroKpiCard", margins=(12, 7, 12, 7), spacing=2)
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        card.setStyleSheet(f"QFrame#HeroKpiCard {{ border-left: 4px solid {accent}; }}")
        eyebrow = QLabel(title)
        eyebrow.setObjectName("HeroKpiTitle")
        eyebrow.setWordWrap(True)
        val_lbl = QLabel(default_val)
        val_lbl.setObjectName("HeroKpiValue")
        sub_lbl = QLabel(default_sub)
        sub_lbl.setObjectName("HeroKpiSub")
        sub_lbl.setWordWrap(True)
        sub_lbl.setMinimumHeight(16)
        lay.addWidget(eyebrow)
        lay.addWidget(val_lbl)
        bar: Optional[_ThresholdBar] = None
        if with_bar:
            bar = _ThresholdBar()
            lay.addWidget(bar)
        lay.addWidget(sub_lbl)
        return card, val_lbl, sub_lbl, bar

    def _make_param_spin(self, lo: int, hi: int, step: int, value: int, prefix: str, suffix: str, tip: str) -> "_ArrowSpinBox":
        sp = _ArrowSpinBox()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        sp.setValue(value)
        sp.setPrefix(prefix)
        sp.setSuffix(suffix)
        sp.setToolTip(tip)
        return sp

    def _make_step_header(self, num: str, title: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        badge = QLabel(num)
        badge.setObjectName("StepBadge")
        badge_bg, badge_fg = {"1": ("#FFD43B", "#080B33"), "2": ("#8F9BFF", "#080B33")}.get(num, ("#2B2FE8", "#FFFFFF"))
        badge.setStyleSheet(f"background: {badge_bg}; color: {badge_fg}; border-radius: 5px;")
        badge.setFixedSize(20, 20)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl = QLabel(title)
        lbl.setObjectName("SidebarHeading")
        row.addWidget(badge)
        row.addWidget(lbl)
        row.addStretch(1)
        return row

    def _default_start_btn_text(self) -> str:
        if self._current_role() == "Alice":
            return "Bắt đầu phát QKD && Gửi tệp"
        return "Kết nối && Chờ nhận khóa"

    def _build_ui(self):
        central = _Backdrop()
        central.setObjectName("CentralRoot")
        self.backdrop = central
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Thanh tieu de tren cung voi nut chuyen nhanh Alice / Bob
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(66)
        top_lay = QHBoxLayout(top_bar)
        top_lay.setContentsMargins(20, 8, 20, 8)
        top_lay.setSpacing(12)
        top_lay.addWidget(HermexLogoWidget())
        brand = QLabel("HERMEX")
        brand.setObjectName("BrandTitle")
        top_lay.addWidget(brand)
        sub = QLabel("QKD BB84 Quang - Điện tử")
        sub.setObjectName("BrandSub")
        top_lay.addWidget(sub)
        top_lay.addStretch(1)

        seg_box = QFrame()
        seg_box.setObjectName("RoleSegment")
        seg_lay = QHBoxLayout(seg_box)
        seg_lay.setContentsMargins(3, 3, 3, 3)
        seg_lay.setSpacing(3)
        self.alice_role_btn = QPushButton("ALICE · Trạm gửi")
        self.alice_role_btn.setObjectName("RoleSegAlice")
        self.alice_role_btn.setCheckable(True)
        self.alice_role_btn.setChecked(True)
        self.alice_role_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bob_role_btn = QPushButton("BOB · Trạm nhận")
        self.bob_role_btn.setObjectName("RoleSegBob")
        self.bob_role_btn.setCheckable(True)
        self.bob_role_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        seg_lay.addWidget(self.alice_role_btn)
        seg_lay.addWidget(self.bob_role_btn)
        top_lay.addWidget(seg_box)

        # Giu role_combo an de bao toan API cho kiem thu va logic noi bo
        self.role_combo = _ArrowComboBox()
        self.role_combo.addItems(["Alice (Trạm gửi)", "Bob (Trạm nhận)"])
        self.role_combo.setVisible(False)
        top_lay.addWidget(self.role_combo)
        top_lay.addStretch(1)

        self.calib_label = QLabel("Hiệu chuẩn 2D: ...")
        self.calib_label.setObjectName("CalibChipWarn")
        top_lay.addWidget(self.calib_label)
        outer.addWidget(top_bar)

        # Khong gian lam viec: Sidebar huong dan 3 buoc (trai) + Buong quang hoc & Tab quy trinh (phai)
        workspace = QWidget()
        ws_lay = QHBoxLayout(workspace)
        ws_lay.setContentsMargins(20, 20, 26, 26)
        ws_lay.setSpacing(24)

        sidebar_card, side_lay = self._make_card("SidebarCard", margins=(14, 14, 14, 14), spacing=10)
        sidebar_card.setFixedWidth(372)
        _add_shadow(sidebar_card, blur=0, dy=6, alpha=255, color=(8, 11, 51))

        card_lay = side_lay
        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; } "
            "QScrollBar:vertical { width: 8px; background: transparent; margin: 0; } "
            "QScrollBar::handle:vertical { background: #080B33; border-radius: 3px; min-height: 28px; } "
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; } "
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }")
        side_body = QWidget()
        side_lay = QVBoxLayout(side_body)
        side_lay.setContentsMargins(0, 0, 14, 0)
        side_lay.setSpacing(10)
        side_scroll.setWidget(side_body)
        card_lay.addWidget(side_scroll, stretch=1)

        # Buoc 1: Phan cung ESP32-C3
        side_lay.addLayout(self._make_step_header("1", "PHẦN CỨNG ESP32-C3"))
        com_lbl = QLabel("Cổng Serial (COM)")
        com_lbl.setObjectName("FieldLabel")
        side_lay.addWidget(com_lbl)

        com_row = QHBoxLayout()
        com_row.setSpacing(6)
        self.com_combo = _ArrowComboBox()
        self.refresh_com_btn = QPushButton("Làm mới")
        self.refresh_com_btn.setMinimumWidth(84)
        self.refresh_com_btn.setMaximumWidth(120)
        self.refresh_com_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.com_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.com_combo.setMinimumContentsLength(6)
        self.com_combo.setMinimumWidth(0)
        com_row.addWidget(self.com_combo, stretch=1)
        com_row.addWidget(self.refresh_com_btn)
        side_lay.addLayout(com_row)

        self.detect_com_btn = QPushButton("Tự dò ESP32 tự động")
        self.detect_com_btn.setObjectName("SoftCobaltBtn")
        self.detect_com_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        side_lay.addWidget(self.detect_com_btn)

        self.dark_btn = QPushButton("Đo nền tối LDR (15 mẫu)")
        self.dark_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        side_lay.addWidget(self.dark_btn)

        div1 = QFrame()
        div1.setObjectName("StepDivider")
        side_lay.addWidget(div1)

        # Buoc 2: Mang LAN & Tham so BB84
        side_lay.addLayout(self._make_step_header("2", "MẠNG LAN & THAM SỐ BB84"))
        net_grid = QGridLayout()
        net_grid.setHorizontalSpacing(8)
        net_grid.setVerticalSpacing(5)
        lbl_ip = QLabel("Địa chỉ IP")
        lbl_ip.setObjectName("FieldLabel")
        lbl_port = QLabel("Port")
        lbl_port.setObjectName("FieldLabel")
        self.ip_input = QLineEdit("0.0.0.0")
        self.ip_input.setToolTip("Alice: nhập 0.0.0.0 (lắng nghe LAN). Bob: nhập IP LAN của máy Alice.")
        self.port_input = QLineEdit("5050")
        self.port_input.setMaximumWidth(80)
        net_grid.addWidget(lbl_ip, 0, 0)
        net_grid.addWidget(lbl_port, 0, 1)
        net_grid.addWidget(self.ip_input, 1, 0)
        net_grid.addWidget(self.port_input, 1, 1)
        net_grid.setColumnStretch(0, 1)
        side_lay.addLayout(net_grid)

        self.ip_hint_label = QLabel("Alice lắng nghe mọi kết nối LAN (0.0.0.0)")
        self.ip_hint_label.setObjectName("MutedNote")
        side_lay.addWidget(self.ip_hint_label)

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
        side_lay.addLayout(rounds_row)

        self.params_note_label = QLabel("t<sub>wait</sub> = 200 ms · t<sub>Q</sub> ≤ 11.0% · t<sub>L</sub> ≥ 0.80")
        self.params_note_label.setObjectName("ParamsPill")
        self.params_note_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.params_note_label.setVisible(False)
        side_lay.addWidget(self.params_note_label)

        self.adv_toggle_btn = QPushButton("Điều kiện chạy nâng cao  ▾")
        self.adv_toggle_btn.setObjectName("SoftCobaltBtn")
        self.adv_toggle_btn.setCheckable(True)
        self.adv_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        side_lay.addWidget(self.adv_toggle_btn)

        adv_body = QWidget()
        adv_lay = QVBoxLayout(adv_body)
        adv_lay.setContentsMargins(0, 0, 0, 0)
        adv_lay.setSpacing(6)
        params_grid = QGridLayout()
        params_grid.setHorizontalSpacing(8)
        params_grid.setVerticalSpacing(6)
        self.wait_input = self._make_param_spin(150, 400, 50, 200, "Chờ ", " ms", "Thời gian chờ LDR ổn định mỗi lượt (Alice quyết định, Bob nhận theo).")
        self.samples_input = self._make_param_spin(3, 9, 2, 5, "Mẫu ", "", "Số lần đọc LDR mỗi lượt, lấy giá trị giữa (mỗi máy tự đặt).")
        self.tq_input = self._make_param_spin(5, 15, 1, 11, "QBER ≤ ", " %", "Ngưỡng sai số bit tối đa (Alice quyết định, Bob nhận theo).")
        self.tl_input = self._make_param_spin(60, 95, 1, 80, "L ≥ ", " %", "Ngưỡng ánh sáng chuẩn hóa tối thiểu (Alice quyết định, Bob nhận theo).")
        for sp in (self.wait_input, self.samples_input, self.tq_input, self.tl_input):
            sp.setMinimumHeight(34)
            sp.setMinimumWidth(0)
        params_grid.addWidget(self.wait_input, 0, 0)
        params_grid.addWidget(self.samples_input, 1, 0)
        params_grid.addWidget(self.tq_input, 2, 0)
        params_grid.addWidget(self.tl_input, 3, 0)
        adv_lay.addLayout(params_grid)

        self.case_label = QLabel("Tình huống thực tế (ghi vào TN5)")
        self.case_label.setObjectName("FieldLabel")
        adv_lay.addWidget(self.case_label)
        self.case_combo = _ArrowComboBox()
        for text, key in CONDITION_PRESETS:
            self.case_combo.addItem(text, key)
        adv_lay.addWidget(self.case_combo)

        self.adv_scroll = adv_body
        self.adv_scroll.setVisible(False)
        side_lay.addWidget(self.adv_scroll)

        div2 = QFrame()
        div2.setObjectName("StepDivider")
        side_lay.addWidget(div2)

        # Buoc 3: Tep tin & Khoi chay phien QKD
        side_lay.addLayout(self._make_step_header("3", "TỆP BÍ MẬT & KHỞI CHẠY"))
        file_box, file_lay = self._make_card("FileDropBox", margins=(10, 10, 10, 10), spacing=6)
        self.select_file_btn = QPushButton("Chọn tệp gửi (Ảnh / PDF / TXT)")
        self.select_file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        file_lay.addWidget(self.select_file_btn)
        self.file_path_label = QLabel("Chưa chọn tệp")
        self.file_path_label.setObjectName("FileNameChip")
        self.file_path_label.setWordWrap(True)
        self.file_path_label.setMinimumHeight(34)
        file_lay.addWidget(self.file_path_label)
        side_lay.addWidget(file_box)

        side_lay.addStretch(1)
        side_lay = card_lay

        self.start_btn = QPushButton(self._default_start_btn_text())
        self.start_btn.setObjectName("PrimaryBtn")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        side_lay.addWidget(self.start_btn)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("LaserProgress")
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Sẵn sàng")
        self.progress_bar.setTextVisible(True)
        side_lay.addWidget(self.progress_bar)

        self.save_tn5_btn = QPushButton("Lưu dữ liệu TN5 (CSV)")
        self.save_tn5_btn.setEnabled(False)
        self.save_tn5_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        side_lay.addWidget(self.save_tn5_btn)

        ws_lay.addWidget(sidebar_card)

        # Khu vuc phai: Buong quang hoc toi noi bat + Khu vuc Tab quy trinh & nhat ky
        stage = QWidget()
        stage_lay = QVBoxLayout(stage)
        stage_lay.setContentsMargins(0, 0, 0, 0)
        stage_lay.setSpacing(12)

        # 1. Hero Dark Optical Chamber
        hero_card, hero_lay = self._make_card("HeroChamber", margins=(16, 14, 16, 14), spacing=12, cls=_GlowFrame)
        hero_card.setMinimumHeight(324)
        hero_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        _add_shadow(hero_card, blur=0, dy=6, alpha=255, color=(8, 11, 51))

        hero_top = QHBoxLayout()
        hero_top.setSpacing(8)
        step_titles = [
            "1 Kết nối",
            "2 Đo BB84",
            "3 Kiểm kênh",
            "4 Parity",
            "5 AES-256",
        ]
        self.step_labels: List[QLabel] = []
        for title in step_titles:
            lbl = QLabel(title)
            lbl.setObjectName("HeroStep")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setProperty("stepState", "idle")
            hero_top.addWidget(lbl, stretch=1)
            self.step_labels.append(lbl)

        self.status_banner = QLabel("SẴN SÀNG  |  Chưa chạy phiên đo")
        self.status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_banner.setWordWrap(True)
        self.status_banner.setMinimumWidth(300)
        self.status_banner.setFixedHeight(46)
        self.status_banner.setFont(QFont("Be Vietnam Pro", 10, QFont.Weight.Bold))
        self.status_banner.setStyleSheet(_banner_css("#EEF0FA", "#080B33", "#080B33"))
        hero_top.addWidget(self.status_banner)
        hero_lay.addLayout(hero_top)

        hero_body = QHBoxLayout()
        hero_body.setSpacing(12)
        self.semaphore_label = OpticalBenchLabel()
        hero_body.addWidget(self.semaphore_label, stretch=3)

        kpi_col = QVBoxLayout()
        kpi_col.setSpacing(8)
        qber_card, self.metric_qber_val, self.metric_qber_sub, self.qber_bar = self._make_metric_card(
            "QBER MẪU", "- %", "Ngưỡng cho phép: ≤ 11.0%", with_bar=True, accent="#FFD43B"
        )
        l_card, self.metric_l_val, self.metric_l_sub, self.l_bar = self._make_metric_card(
            "MỨC SÁNG L (BIT 0)", "-", "Ngưỡng an toàn: ≥ 0.80", with_bar=True, accent="#10B981"
        )
        key_card, self.metric_key_val, self.metric_key_sub, _ = self._make_metric_card(
            "KHÓA BÍ MẬT & PARITY", "- bit", "Sifting & sửa lỗi", with_bar=False, accent="#8F9BFF"
        )
        kpi_col.addWidget(qber_card, stretch=1)
        kpi_col.addWidget(l_card, stretch=1)
        kpi_col.addWidget(key_card, stretch=1)

        kpi_wrap = QWidget()
        kpi_wrap.setMinimumWidth(258)
        kpi_wrap.setMaximumWidth(320)
        kpi_wrap.setLayout(kpi_col)
        kpi_col.setContentsMargins(0, 0, 0, 0)
        hero_body.addWidget(kpi_wrap, stretch=2)
        hero_lay.addLayout(hero_body, stretch=1)
        stage_lay.addWidget(hero_card)

        # 2. Tabbed Workspace: (1) Quy trinh Ma hoa & Truyen tep | (2) Nhat ky & Goi tin TCP
        self.workspace_tabs = QTabWidget()
        self.workspace_tabs.setObjectName("WorkspaceTabs")

        # Tab 1: Crypto Pipeline & Live Ticker
        tab_crypto = QWidget()
        self.pipe_host = tab_crypto
        tab_c_lay = QVBoxLayout(tab_crypto)
        tab_c_lay.setContentsMargins(14, 14, 14, 12)
        tab_c_lay.setSpacing(10)

        pipe_row = QHBoxLayout()
        pipe_row.setSpacing(8)
        self.panel_labels: Dict[str, QLabel] = {}
        self.flow_widgets: List[QWidget] = []
        self.flow_badges: List[tuple] = []
        panel_specs = [
            ("original", "LightPipeCard", "CardEyebrow", "StagePillLight", "PreviewWell", "1. TỆP / ẢNH GỐC", "ALICE", "Chưa chọn tệp"),
            ("encrypted", "DarkPipeCard", "DarkCardEyebrow", "StagePillDark", "PreviewWellDark", "2. BẢN MÃ AES-256-GCM", "LAN TCP", "Chờ mã hóa"),
            ("decrypted", "LightPipeCard", "CardEyebrow", "StagePillLight", "PreviewWell", "3. GIẢI MÃ & SHA-256", "BOB", "Chờ giải mã"),
        ]
        for idx_p, (key, card_obj, eye_obj, pill_obj, well_obj, caption, badge_txt, placeholder) in enumerate(panel_specs):
            if idx_p > 0:
                arrow = QLabel("→")
                arrow.setObjectName("FlowArrowBadge")
                arrow.setFixedSize(28, 28)
                arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.flow_widgets.append(arrow)
                pipe_row.addWidget(arrow)
            p_card, p_lay = self._make_card(card_obj, margins=(11, 10, 11, 11), spacing=7)
            _add_shadow(p_card, blur=0, dy=4, alpha=255, color=(8, 11, 51))
            self.flow_widgets.append(p_card)
            hdr = QHBoxLayout()
            p_title = QLabel(caption)
            p_title.setObjectName(eye_obj)
            p_badge = QLabel(badge_txt)
            self.flow_badges.append((p_badge, badge_txt))
            p_badge.setObjectName(pill_obj)
            if key == "encrypted":
                p_badge.setStyleSheet("background-color: rgba(143, 155, 255, 0.22); color: #AAB6FA;")
            if key == "original":
                p_badge.setStyleSheet("background-color: #FFF1C2; color: #8A6100;")
            elif key == "decrypted":
                p_badge.setStyleSheet("background-color: #DDE1FF; color: #1F2FBF;")
                p_title.setStyleSheet("color: #1F2FBF;")
            hdr.addWidget(p_title)
            hdr.addStretch(1)
            hdr.addWidget(p_badge)
            p_lay.addLayout(hdr)
            icon_kind = {"original": "file", "encrypted": "lock", "decrypted": "unlock"}[key]
            lbl = PreviewWellLabel(icon_kind, dark=(key == "encrypted"), text=placeholder)
            lbl.setObjectName(well_obj)
            lbl.setMinimumSize(175, 140)
            lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            lbl.setWordWrap(True)
            p_lay.addWidget(lbl, stretch=1)
            self.panel_labels[key] = lbl
            pipe_row.addWidget(p_card, stretch=1)
        tab_c_lay.addLayout(pipe_row, stretch=1)

        ticker = QFrame()
        ticker.setObjectName("LiveTicker")
        ticker.setFixedHeight(36)
        tk_lay = QHBoxLayout(ticker)
        tk_lay.setContentsMargins(12, 4, 8, 4)
        tk_lay.setSpacing(8)
        dot = QLabel()
        dot.setObjectName("TickerDot")
        dot.setFixedSize(8, 8)
        tk_lay.addWidget(dot)
        self.latest_log_label = QLabel("Hệ thống sẵn sàng - chọn vai trò Alice hoặc Bob và nhấn Tự dò ESP32.")
        self.latest_log_label.setObjectName("LiveTickerText")
        tk_lay.addWidget(self.latest_log_label, stretch=1)
        self.open_logs_btn = QPushButton("Xem Nhật ký && Gói tin TCP →")
        self.open_logs_btn.setObjectName("LinkBtn")
        self.open_logs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        tk_lay.addWidget(self.open_logs_btn)
        tab_c_lay.addWidget(ticker)
        self.workspace_tabs.addTab(tab_crypto, "Quy trình Mã hóa && Truyền tệp (AES-256-GCM)")

        # Tab 2: Hardware Log & TCP Packet Inspector
        tab_logs = QWidget()
        tab_l_lay = QVBoxLayout(tab_logs)
        tab_l_lay.setContentsMargins(14, 14, 14, 14)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(6)

        left_card, left_lay = self._make_card("DarkPipeCard", margins=(10, 9, 10, 10), spacing=6)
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

        right_card, right_lay = self._make_card("DarkPipeCard", margins=(10, 9, 10, 10), spacing=6)
        right_hdr = QHBoxLayout()
        right_title = QLabel("GÓI TIN MẠNG TCP (KHÔNG LỘ BIT / KHÓA)")
        right_title.setObjectName("DarkCardEyebrow")
        right_title.setStyleSheet("color: #9EA9EE;")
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
        tab_l_lay.addWidget(splitter, stretch=1)
        self.workspace_tabs.addTab(tab_logs, "Nhật ký phần cứng && Gói tin TCP (0)")

        stage_lay.addWidget(self.workspace_tabs, stretch=1)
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
        self._flow_step = active_idx
        self._flow_failed = failed
        self._flow_update()

    def _flow_update(self):
        """Bat/tat hieu ung dong chay tin hieu tren 3 the quy trinh (phang, khong gradient)."""
        if not hasattr(self, "flow_widgets"):
            return
        active = self._session_running and 0 <= self._flow_step <= 4 and not self._flow_failed
        if active:
            if not self.flow_timer.isActive():
                self._flow_phase = 0
                self.flow_timer.start(220)
            if self._flow_step >= 4:
                self._noise_on = False
            return
        self.flow_timer.stop()
        for wdg in self.flow_widgets:
            if wdg.property("flow") != "off":
                wdg.setProperty("flow", "off")
                _repolish(wdg)
        for wdg in self.flow_widgets:
            if isinstance(wdg, QLabel):
                wdg.setText("→")
        if self._noise_on:
            self._noise_on = False
            if self._flow_failed or self._flow_step < 4:
                self.panel_labels["encrypted"].setPixmap(QPixmap())
                self.panel_labels["encrypted"].setText("Chờ mã hóa")

    def _flow_message(self, direction: str, msg: dict):
        """Moi goi tin gui/nhan: mot bong bong nho bay qua 3 the, giong tin nhan dang chuyen di."""
        if not hasattr(self, "flow_badges") or len(self.flow_widgets) < 5:
            return
        mine = direction.startswith("TX")
        role = self._current_role()
        alice_sends = (mine and role == "Alice") or ((not mine) and role == "Bob")
        if msg.get("type") in ("ROUND_READY", "ROUND_ACK"):
            if self._round_flying:
                return
            self._round_flying = True
        self._fly_packet(alice_sends, mine, is_round=msg.get("type") in ("ROUND_READY", "ROUND_ACK"))

    def _fly_packet(self, left_to_right: bool, mine: bool, is_round: bool):
        host = self.pipe_host
        card_a, card_b = self.flow_widgets[0], self.flow_widgets[4]
        src, dst = (card_a, card_b) if left_to_right else (card_b, card_a)
        w_, h_ = 46, 26
        sp = src.mapTo(host, src.rect().center())
        dp = dst.mapTo(host, dst.rect().center())
        y = sp.y() - h_ // 2
        x0 = sp.x() - w_ // 2
        x1 = dp.x() - w_ // 2

        bg, fg = ("#FFD43B", "#080B33") if mine else ("#2B2FE8", "#FFFFFF")
        tail = "border-bottom-right-radius: 0px;" if left_to_right else "border-bottom-left-radius: 0px;"
        bubble = QLabel("···", host)
        bubble.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bubble.setFixedSize(w_, h_)
        bubble.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 2px solid #080B33; border-radius: 6px; {tail} "
            "font-size: 15px; font-weight: 800;"
        )
        bubble.move(x0, y)
        bubble.show()
        bubble.raise_()

        src_i = 0 if left_to_right else 2
        dst_i = 2 if left_to_right else 0
        if not is_round:
            self._flash_badge(src_i, "ĐANG GỬI", 650)

        dots = {"n": 0}
        dot_timer = QTimer(bubble)

        def _dots():
            dots["n"] = (dots["n"] + 1) % 3
            bubble.setText("·" * (dots["n"] + 1))

        dot_timer.timeout.connect(_dots)
        dot_timer.start(90)

        anim = QPropertyAnimation(bubble, b"pos", bubble)
        anim.setDuration(520 if is_round else 700)
        anim.setStartValue(QPointF(x0, y).toPoint())
        anim.setEndValue(QPointF(x1, y).toPoint())
        anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

        def _done():
            dot_timer.stop()
            bubble.deleteLater()
            if is_round:
                self._round_flying = False
            else:
                self._flash_badge(dst_i, "ĐÃ NHẬN", 800)

        anim.finished.connect(_done)
        anim.start()

    def _flash_badge(self, idx: int, text: str, ms: int):
        badge, original = self.flow_badges[idx]
        badge.setText(text)

        def _restore(b=badge, o=original):
            try:
                b.setText(o)
            except RuntimeError:
                pass

        QTimer.singleShot(ms, _restore)

    def _flow_tick(self):
        n = len(self.flow_widgets)
        if n == 0:
            return
        self._flow_phase = (self._flow_phase + 1) % n
        for i, wdg in enumerate(self.flow_widgets):
            on = (i == self._flow_phase)
            wdg.setProperty("flow", "on" if on else "off")
            if isinstance(wdg, QLabel):
                wdg.setText("›››" if on else "→")
            _repolish(wdg)
        if 1 <= self._flow_step <= 3:
            self._noise_on = True
            palette = np.array([(51, 11, 8), (232, 47, 43), (59, 212, 255), (55, 14, 176)], dtype=np.uint8)
            noise = cv2_image_to_qpixmap(palette[np.random.randint(0, 4, (34, 48))])
            self.panel_labels["encrypted"].setPixmap(
                noise.scaled(256, 178, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
            )

    def _wire_events(self):
        self.refresh_com_btn.clicked.connect(self._refresh_com_ports)
        self.detect_com_btn.clicked.connect(self._auto_detect_ports)
        self.dark_btn.clicked.connect(self._measure_dark_baseline)
        self.select_file_btn.clicked.connect(self._choose_file)
        self.start_btn.clicked.connect(self._on_start_clicked)
        self.save_tn5_btn.clicked.connect(self._on_save_tn5_clicked)
        self.adv_toggle_btn.toggled.connect(self._on_adv_toggled)
        for sp in (self.wait_input, self.tq_input, self.tl_input):
            sp.valueChanged.connect(self._on_params_edited)
        self.role_combo.currentIndexChanged.connect(self._on_role_changed)
        self.alice_role_btn.clicked.connect(lambda: self.role_combo.setCurrentIndex(0))
        self.bob_role_btn.clicked.connect(lambda: self.role_combo.setCurrentIndex(1))
        self.open_logs_btn.clicked.connect(lambda: self.workspace_tabs.setCurrentIndex(1))
        self._on_role_changed()

    def _current_role(self) -> str:
        return "Alice" if self.role_combo.currentIndex() == 0 else "Bob"

    def _on_role_changed(self):
        is_alice = self._current_role() == "Alice"
        self.alice_role_btn.blockSignals(True)
        self.bob_role_btn.blockSignals(True)
        self.alice_role_btn.setChecked(is_alice)
        self.bob_role_btn.setChecked(not is_alice)
        self.alice_role_btn.blockSignals(False)
        self.bob_role_btn.blockSignals(False)

        self.backdrop.set_color(ROLE_BACKGROUND["Alice" if is_alice else "Bob"])
        if hasattr(self.semaphore_label, "set_bench_bg"):
            self.semaphore_label.set_bench_bg("#0E1648" if is_alice else "#6E0922")
        self.setProperty("role", "alice" if is_alice else "bob")
        _repolish(self)
        _repolish(self.workspace_tabs.tabBar())
        for hero in self.findChildren(QFrame, "HeroChamber"):
            _repolish(hero)
        self.select_file_btn.setEnabled(is_alice)
        self.select_file_btn.setVisible(is_alice)
        self.nbits_input.setEnabled(is_alice)
        for sp in (self.wait_input, self.tq_input, self.tl_input):
            sp.setEnabled(is_alice)
        self.case_label.setVisible(not is_alice)
        self.case_combo.setVisible(not is_alice)
        self.dark_btn.setEnabled(not is_alice)
        self.dark_btn.setVisible(not is_alice)

        if hasattr(self, "ip_hint_label"):
            self.ip_hint_label.setText(
                "Alice lắng nghe mọi kết nối LAN (0.0.0.0)"
                if is_alice
                else "Bob nhập địa chỉ IP LAN của máy Alice"
            )
        if not self._session_running and hasattr(self, "start_btn"):
            self.start_btn.setText(self._default_start_btn_text())
        if not is_alice and not self.selected_file_path:
            self.file_path_label.setText("Bob tự giải mã & lưu vào received_files/")
        elif is_alice and not self.selected_file_path:
            self.file_path_label.setText("Chưa chọn tệp")

        if is_alice and self.ip_input.text().strip() == "127.0.0.1":
            self.ip_input.setText("0.0.0.0")
        elif not is_alice and self.ip_input.text().strip() == "0.0.0.0":
            self.ip_input.setText("127.0.0.1")

    def log(self, text: str):
        self.log_console.appendPlainText(text)
        self._log_count += 1
        if hasattr(self, "latest_log_label"):
            self.latest_log_label.setText(text)
        if hasattr(self, "workspace_tabs"):
            self.workspace_tabs.setTabText(1, f"Nhật ký phần cứng && Gói tin TCP ({self._log_count})")

    def log_packet(self, direction: str, msg: dict, nbytes: int):
        keys = ", ".join(k for k in msg.keys() if k != "type")
        mtype = msg.get("type", "?")
        stamp = datetime.now().strftime("%H:%M:%S")
        self.packet_console.appendPlainText(f"[{stamp}] {direction} {mtype} ({nbytes}B) | fields: [{keys}]")
        self._flow_message(direction, msg)
        self._log_count += 1
        if hasattr(self, "workspace_tabs"):
            self.workspace_tabs.setTabText(1, f"Nhật ký phần cứng && Gói tin TCP ({self._log_count})")

    def _send_tcp(self, payload: dict) -> None:
        if self.network_worker is None:
            return
        nbytes = self.network_worker.send(payload)
        if nbytes > 0:
            self.log_packet("TX ->", payload, nbytes)

    def _refresh_calib_label(self):
        if self.calib_2d:
            self.calib_label.setText(
                f"2D OK · I<sub>dark</sub> = {self.i_dark_session:.0f} · t<sub>Q</sub> ≤ {self.t_q:.1f}% · t<sub>L</sub> ≥ {self.t_l:.2f}"
            )
            self.calib_label.setObjectName("CalibChipOk")
        else:
            self.calib_label.setText(f"Chưa có calib_2d.json (I<sub>dark</sub> = {self.i_dark_session:.0f})")
            self.calib_label.setObjectName("CalibChipWarn")
        _repolish(self.calib_label)
        if hasattr(self, "params_note_label"):
            self.params_note_label.setText(f"t<sub>wait</sub> = {self.wait_ms} ms · t<sub>Q</sub> ≤ {self.t_q:.1f}% · t<sub>L</sub> ≥ {self.t_l:.2f}")
            self.metric_qber_sub.setText(f"Ngưỡng cho phép: ≤ {self.t_q:.1f}%")
            self.metric_l_sub.setText(f"Ngưỡng an toàn: ≥ {self.t_l:.2f}")
            for sp, val in (
                (self.wait_input, self.wait_ms),
                (self.tq_input, round(self.t_q)),
                (self.tl_input, round(self.t_l * 100)),
                (self.samples_input, self.n_samples),
            ):
                sp.blockSignals(True)
                sp.setValue(int(val))
                sp.blockSignals(False)

    def _on_adv_toggled(self, on: bool):
        self.adv_scroll.setVisible(on)
        self.adv_toggle_btn.setText("Điều kiện chạy nâng cao  ▴" if on else "Điều kiện chạy nâng cao  ▾")

    def _on_params_edited(self):
        if self._session_running:
            return
        self.params_note_label.setText(
            f"t<sub>wait</sub> = {self.wait_input.value()} ms · t<sub>Q</sub> ≤ {self.tq_input.value()}% · t<sub>L</sub> ≥ {self.tl_input.value() / 100:.2f}"
        )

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
        self._dark_measured = True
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
                    pix.scaled(256, 178, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                return
        self.panel_labels["original"].setPixmap(QPixmap())
        self.panel_labels["original"].setText(f"Tệp đã chọn:\n{safe_name}\n({size_kb:.1f} KB)")

    def _set_channel_banner(self, status: str, qber: float, mean_l: float, status_vi: str, hint: str = ""):
        self.status_banner.setText(status_vi)
        self.status_banner.setToolTip(hint)
        self.metric_qber_val.setText(f"{qber:.2f}%")
        self.metric_l_val.setText(f"{mean_l:.3f}")

        q_ok = qber <= self.t_q
        self.metric_qber_val.setStyleSheet(f"color: {'#FFFFFF' if q_ok else '#FF6B86'};")
        l_col = "#FFD43B" if status == "YELLOW" else ("#6FE3B4" if mean_l >= self.t_l else "#FF6B86")
        self.metric_l_val.setStyleSheet(f"color: {l_col};")

        if hasattr(self, "qber_bar") and self.qber_bar is not None:
            self.qber_bar.set_value(min(1.0, qber / 50.0), min(1.0, self.t_q / 50.0), "GREEN" if q_ok else "RED")
        if hasattr(self, "l_bar") and self.l_bar is not None:
            l_state = "YELLOW" if status == "YELLOW" else ("LGREEN" if mean_l >= self.t_l else "RED")
            self.l_bar.set_value(min(1.0, mean_l), self.t_l, l_state)
        if hasattr(self.semaphore_label, "set_channel_state"):
            self.semaphore_label.set_channel_state(status, mean_l)

        if status == "GREEN":
            self.flash_timer.stop()
            self.status_banner.setStyleSheet(_banner_css("#6FE3B4", "#080B33", "#080B33"))
        elif status == "YELLOW":
            self.flash_timer.stop()
            self.status_banner.setStyleSheet(_banner_css("#FFD43B", "#080B33", "#080B33"))
        else:
            if not self.flash_timer.isActive():
                self.flash_state = False
                self._toggle_flash()
                self.flash_timer.start(420)

    def _toggle_flash(self):
        self.flash_state = not self.flash_state
        if self.flash_state:
            self.status_banner.setStyleSheet(_banner_css("#FF2E55", "#FFFFFF", "#080B33"))
        else:
            self.status_banner.setStyleSheet(_banner_css("#B00E37", "#FFFFFF", "#080B33"))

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

        errors, warnings = self._preflight_checks(role, com_port, self.ip_input.text().strip(), port)
        for msg in errors:
            self.log(f"[Kiểm tra] LỖI: {msg}")
        for msg in warnings:
            self.log(f"[Kiểm tra] Cảnh báo: {msg}")
        if errors:
            QMessageBox.warning(self, "Chưa thể chạy", "\n".join(f"• {m}" for m in errors))
            return
        if warnings:
            reply = QMessageBox.question(
                self,
                "Cảnh báo trước khi chạy",
                "\n".join(f"• {m}" for m in warnings) + "\n\nVẫn chạy phiên này?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        user_params = (
            self.wait_input.value(),
            float(self.tq_input.value()),
            self.tl_input.value() / 100.0,
            self.samples_input.value(),
        )

        if self.network_worker is not None:
            self.network_worker.stop()
            self.network_worker = None
        if self.hw_worker is not None:
            self.hw_worker.stop()
            self.hw_worker = None

        self.calib_2d = load_calib_2d()
        self._reset_session_state()
        self.n_samples = user_params[3]
        if role == "Alice":
            self.wait_ms, self.t_q, self.t_l = user_params[0], user_params[1], user_params[2]
        self._refresh_calib_label()
        self.flash_timer.stop()
        self.semaphore_label.setText("- °")
        if hasattr(self.semaphore_label, "set_channel_state"):
            self.semaphore_label.set_channel_state("IDLE", None)
        self.metric_qber_val.setText("- %")
        self.metric_qber_val.setStyleSheet("")
        self.metric_l_val.setText("-")
        self.metric_l_val.setStyleSheet("")
        if hasattr(self, "qber_bar") and self.qber_bar is not None:
            self.qber_bar.set_value(0.0, min(1.0, self.t_q / 50.0), "IDLE")
        if hasattr(self, "l_bar") and self.l_bar is not None:
            self.l_bar.set_value(0.0, self.t_l, "IDLE")
        self.metric_key_val.setText("- bit")
        self.metric_key_sub.setText("Sifting & sửa lỗi")
        self.panel_labels["encrypted"].setPixmap(QPixmap())
        self.panel_labels["encrypted"].setText("Chờ mã hóa")
        self.panel_labels["decrypted"].setPixmap(QPixmap())
        self.panel_labels["decrypted"].setText("Chờ giải mã")
        if role == "Bob":
            self.panel_labels["original"].setPixmap(QPixmap())
            self.panel_labels["original"].setText("-")
        self.status_banner.setStyleSheet(_banner_css("#FFF9DB", "#080B33", "#080B33"))
        self.status_banner.setText("ĐANG KẾT NỐI PHẦN CỨNG ESP32-C3 & TCP...")
        self.status_banner.setToolTip("")
        self.save_tn5_btn.setEnabled(False)
        self.progress_bar.setFormat("Lượt %v/%m (%p%)")
        self.progress_bar.setValue(0)
        self.start_btn.setEnabled(False)
        self.start_btn.setText("Đang thực thi phiên QKD...")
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

    def _preflight_checks(self, role: str, com_port: str, ip: str, port: int) -> tuple[List[str], List[str]]:
        """Kiem tra dieu kien truoc khi chay: loi chan phien, canh bao cho phep chay tiep."""
        errors: List[str] = []
        warnings: List[str] = []

        if com_port not in list_available_ports():
            errors.append(f"Cổng {com_port} không còn trong danh sách cổng COM. Cắm lại ESP32 rồi bấm Làm mới.")
        if not (1024 <= port <= 65535):
            errors.append("Port TCP nên nằm trong khoảng 1024 đến 65535.")

        if role == "Alice":
            try:
                ipaddress.ip_address(ip)
            except ValueError:
                errors.append("Địa chỉ IP lắng nghe không hợp lệ (Alice dùng 0.0.0.0).")
            path = self.selected_file_path or ""
            if not os.path.isfile(path):
                errors.append("Không tìm thấy tệp cần gửi, hãy chọn lại.")
            else:
                size = os.path.getsize(path)
                if size == 0:
                    errors.append("Tệp cần gửi đang rỗng.")
                elif size > 20 * 1024 * 1024:
                    warnings.append(f"Tệp nặng {size / 1048576:.1f} MB, gửi qua gói JSON có thể chậm.")
            if self.nbits_input.value() < 60:
                warnings.append("Dưới 60 lượt thì khóa sau sifting và lấy mẫu rất ngắn, dễ báo sai.")
            if self.tl_input.value() < 50:
                warnings.append("Ngưỡng L dưới 50% khó bắt Eve kính góc nhỏ.")
        else:
            try:
                addr = ipaddress.ip_address(ip)
                if addr.is_unspecified:
                    errors.append("Bob cần nhập IP LAN của máy Alice, không dùng 0.0.0.0.")
            except ValueError:
                errors.append("Địa chỉ IP của máy Alice không hợp lệ.")
            if not self._dark_measured:
                warnings.append("Chưa đo nền tối trong phiên này, đang dùng I_dark lấy từ hiệu chuẩn hoặc mặc định.")

        if load_calib_2d() is None:
            warnings.append("Chưa có calib_2d.json, app dùng ngưỡng mặc định nên độ chính xác thấp hơn.")
        if self.samples_input.value() % 2 == 0:
            warnings.append("Số mẫu LDR chẵn thì giá trị giữa là trung bình hai mẫu, nên dùng số lẻ.")
        return errors, warnings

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
        self._flow_update()
        self.start_btn.setEnabled(True)
        self.start_btn.setText(self._default_start_btn_text())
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
        self._refresh_calib_label()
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
            self.hw_worker.enqueue_bob_measure(r_idx, ang, self.wait_ms, n_samples=self.n_samples)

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

        case = identify_channel_case(
            status,
            metrics["qber_percent"],
            metrics["mean_L_bit0"],
            blocked_ratio,
            self.t_q,
            self.t_l,
            i_dark_session=self.i_dark_session,
            calib=self.calib_2d,
        )

        self._set_channel_banner(status, metrics["qber_percent"], metrics["mean_L_bit0"], case["title"], case["hint"])
        self.metric_key_val.setText(f"{len(self.bob_remaining)} bit")
        self.metric_key_sub.setText(f"Sifted {len(self.bob_sifted)}/{self.n_rounds} lượt")
        self._set_pipeline_step(2, failed=(status != "GREEN"))
        self.log(f"[Bob] {case['title']} | QBER={metrics['qber_percent']:.2f}% | L={metrics['mean_L_bit0']:.3f} | Tỉ lệ mất sáng={blocked_ratio*100:.1f}%")
        self.log(f"[Bob] Gợi ý: {case['hint']}")

        self.last_session_summary = {
            "n_rounds": self.n_rounds,
            "n_sifted": len(self.bob_sifted),
            "qber_sample_pct": metrics["qber_percent"],
            "mean_L_bit0": metrics["mean_L_bit0"],
            "blocked_ratio": round(blocked_ratio, 4),
            "channel_status": status,
            "channel_status_vi": status_vi,
            "channel_case": case["code"],
            "channel_case_vi": case["title"],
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
            "case": case["code"],
            "case_vi": case["title"],
            "hint": case["hint"],
        })

        if status != "GREEN":
            self.bob_remaining = []
            self.save_tn5_btn.setEnabled(True)
            if status == "YELLOW":
                self._finish_session_ui("[Bob] Tạm dừng phiên, không dùng khóa này và chặn nhận tệp. Kiểm tra đường sáng rồi chạy lại.")
            else:
                self._finish_session_ui("[Bob] Đã HỦY khóa và chặn nhận tệp theo quy tắc an toàn.")

    def _alice_on_channel_check(self, msg: dict):
        status = msg["status"]
        qber = float(msg["qber"])
        mean_l = float(msg["mean_L_bit0"])
        status_vi = msg["status_vi"]
        case_vi = msg.get("case_vi")
        hint = msg.get("hint")
        if not case_vi:
            case = identify_channel_case(
                status, qber, mean_l, float(msg.get("blocked_ratio", 0.0)), self.t_q, self.t_l
            )
            case_vi, hint = case["title"], case["hint"]
        self._set_channel_banner(status, qber, mean_l, case_vi, hint or "")
        self.log(f"[Alice] Kết quả kênh từ Bob: {case_vi} (QBER={qber:.2f}%, L={mean_l:.3f})")
        if hint:
            self.log(f"[Alice] Gợi ý: {hint}")

        if status == "YELLOW":
            self.alice_remaining = []
            self._set_pipeline_step(2, failed=True)
            self._finish_session_ui("[Alice] Tia bị che hoặc mất tín hiệu -> Tạm dừng, không dùng khóa này, CHẶN gửi tệp. Kiểm tra đường sáng rồi chạy lại.")
            return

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
            bytes_to_noise_pixmap(enc_bytes).scaled(256, 178, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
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
            bytes_to_noise_pixmap(ciphertext).scaled(256, 178, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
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
                    pix.scaled(256, 178, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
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

        cond_key = str(self.case_combo.currentData() or "lan_demo")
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
            "condition": cond_key,
            "rounds": self.n_rounds,
            "wait_ms": self.wait_ms,
            "n_samples": self.n_samples,
            "dark_baseline": {"i_dark_median": self.i_dark_session},
            "qber_full_pct": qber_full,
            **self.last_session_summary,
            "tn5": {
                "ground_truth": cond_key,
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
