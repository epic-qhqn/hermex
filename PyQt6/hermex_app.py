"""
hermex_app.py
==============
Phan mem giao dien do hoa PyQt6 cho he thong Hermex (BB84 tren 2 may mang LAN).

Cap nhat chuan Bao cao KHKT:
1. Tu do cong COM ESP32-C3 (Alice/Bob) + nap bang hieu chuan 2D `calib_2d.json`
   va do nen toi truc tiep tren giao dien.
2. Dong bo tung luot that qua phan cung ESP32-C3 + doc LDR that theo nguong 2D
   (TUYET DOI khong gui goc/bit/khoa tho qua TCP, khong gia lap measure()).
3. Tinh dong thoi QBER & muc sang chuan hoa L tren mau cong bo, phan loai
   3 trang thai kenh: Xanh (An toan), Vang (Vat can duc), Do (Nghi ngo Eve -> Huy khoa).
4. Hau xu ly: Parity check tuong tac qua TCP -> SHA-256 -> AES-256-GCM cho tep tin bat ky.
5. Co khung Nhat ky goi tin mang rieng va nut xuat log TN5 (12 cot CSV).
"""
import hashlib
import json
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
from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QImage, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QSpinBox, QVBoxLayout, QWidget,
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


# ============================================================
# HAM TIEN ICH AN TOAN & HIEU CHUAN 2D
# ============================================================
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


def decode_bob_2d(
    adc_median: int, bob_angle: int, i_dark_session: float, calib: Optional[dict]
) -> tuple[int, float, int]:
    """Gan bit cho moi luot do Bob bang nguong 2D + tinh norm_L va co is_blocked."""
    if not calib or str(bob_angle) not in calib.get("per_bob_angle", {}):
        thr = i_dark_session + 300.0
        net = adc_median - i_dark_session
        bob_bit = 0 if adc_median >= thr else 1
        norm_l = round(max(0.0, net / 1500.0), 4)
        return bob_bit, norm_l, int(norm_l < 0.20)

    polarity = int(calib.get("polarity", 1))
    entry = calib["per_bob_angle"][str(bob_angle)]
    net_val = polarity * (adc_median - i_dark_session)
    thr_net = float(entry["threshold_net"])
    i_ref_net = float(entry["i_ref_net"])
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


# ============================================================
# DONG GOI TCP SOCKET (4-BYTE DO DAI + JSON UTF-8)
# ============================================================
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


# ============================================================
# CAC LUONG CHAY NEN (QThread)
# ============================================================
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

    def enqueue_alice_angle(self, round_idx: int, angle: int, settle_s: float = 0.35):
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


# ============================================================
# CUA SO CHINH PYQT6
# ============================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hermex — Hệ thống QKD BB84 (2 trạm LAN)")
        self.resize(1160, 800)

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

        # Thong tin thong ke phien phuc vu luu TN5
        self.last_session_summary: Optional[dict] = None
        self.pending_alice_audit: Optional[dict] = None
        self._session_running = False
        self._hw_is_ready = False
        self._net_is_ready = False

    # ---------------------------------------------------------------
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        # ---- 1. Bang dieu khien ----
        control_box = QGroupBox("Bảng điều khiển trạm & phần cứng ESP32-C3")
        control_layout = QVBoxLayout(control_box)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Vai trò:"))
        self.role_combo = QComboBox()
        self.role_combo.addItems(["Alice (Trạm gửi)", "Bob (Trạm nhận)"])
        row1.addWidget(self.role_combo)

        row1.addWidget(QLabel("Cổng COM ESP32:"))
        self.com_combo = QComboBox()
        row1.addWidget(self.com_combo)
        self.detect_com_btn = QPushButton("Tự dò ESP32")
        row1.addWidget(self.detect_com_btn)
        self.refresh_com_btn = QPushButton("Làm mới")
        row1.addWidget(self.refresh_com_btn)
        self.dark_btn = QPushButton("Đo nền tối (Bob)")
        row1.addWidget(self.dark_btn)
        control_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Địa chỉ IP:"))
        self.ip_input = QLineEdit("0.0.0.0")
        self.ip_input.setToolTip("Alice: nhập 0.0.0.0 (lắng nghe toàn mạng LAN). Bob: nhập IP LAN của máy Alice.")
        row2.addWidget(self.ip_input)
        row2.addWidget(QLabel("Port:"))
        self.port_input = QLineEdit("5050")
        row2.addWidget(self.port_input)
        row2.addWidget(QLabel("Số lượt BB84:"))
        self.nbits_input = QSpinBox()
        self.nbits_input.setRange(20, 1000)
        self.nbits_input.setValue(120)
        row2.addWidget(self.nbits_input)
        self.calib_label = QLabel("Hiệu chuẩn 2D: ...")
        row2.addWidget(self.calib_label, stretch=1)
        control_layout.addLayout(row2)

        row3 = QHBoxLayout()
        self.select_file_btn = QPushButton("Chọn tệp gửi (Ảnh/PDF/TXT…)…")
        row3.addWidget(self.select_file_btn)
        self.file_path_label = QLabel("(chưa chọn tệp)")
        row3.addWidget(self.file_path_label, stretch=1)
        self.start_btn = QPushButton("Bắt đầu phiên QKD")
        self.start_btn.setStyleSheet("font-weight:bold; padding: 6px 14px;")
        row3.addWidget(self.start_btn)
        self.save_tn5_btn = QPushButton("Lưu phiên TN5 (CSV)")
        self.save_tn5_btn.setEnabled(False)
        row3.addWidget(self.save_tn5_btn)
        control_layout.addLayout(row3)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        control_layout.addWidget(self.progress_bar)
        root.addWidget(control_box)

        # ---- 2. Semaphore + Xem truoc tep / anh ----
        mid_row = QHBoxLayout()

        self.semaphore_label = QLabel("— °")
        self.semaphore_label.setFixedSize(130, 150)
        self.semaphore_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.semaphore_label.setFont(QFont("Consolas", 20, QFont.Weight.Bold))
        self.semaphore_label.setStyleSheet("border:1px solid #888; background:#0b2544; color:#dce8ea;")
        sema_box = QVBoxLayout()
        sema_box.addWidget(QLabel("Góc Servo hiện tại"))
        sema_box.addWidget(self.semaphore_label)
        mid_row.addLayout(sema_box)

        self.panel_labels: Dict[str, QLabel] = {}
        for key, caption in [
            ("original", "Tệp / Ảnh gốc (Alice)"),
            ("encrypted", "Dữ liệu mã hóa AES-256-GCM"),
            ("decrypted", "Kết quả giải mã (Bob)"),
        ]:
            box = QVBoxLayout()
            box.addWidget(QLabel(caption))
            lbl = QLabel("—")
            lbl.setFixedSize(230, 150)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("border:1px solid #888; background:#fafafa; padding:4px;")
            box.addWidget(lbl)
            self.panel_labels[key] = lbl
            mid_row.addLayout(box)

        root.addLayout(mid_row)

        # ---- 3. Den 3 trang thai (Xanh / Vang / Do) ----
        self.status_banner = QLabel("TRẠNG THÁI KÊNH: Chưa đo  |  QBER: — %  |  L (bit 0): —")
        self.status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_banner.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        self.status_banner.setStyleSheet("padding:10px; border:2px solid #888; background:#f4f6f7; color:#2c3e50;")
        root.addWidget(self.status_banner)

        # ---- 4. Hai khung nhat ky: Tien trinh & Goi tin mang ----
        logs_row = QHBoxLayout()

        left_log_box = QVBoxLayout()
        left_log_box.addWidget(QLabel("Nhật ký phần cứng & giao thức BB84:"))
        self.log_console = QPlainTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setMaximumBlockCount(2000)
        left_log_box.addWidget(self.log_console)
        logs_row.addLayout(left_log_box, stretch=1)

        right_log_box = QVBoxLayout()
        right_log_box.addWidget(QLabel("Nhật ký gói tin mạng TCP (kiểm chứng không lộ bit/khóa thô):"))
        self.packet_console = QPlainTextEdit()
        self.packet_console.setReadOnly(True)
        self.packet_console.setMaximumBlockCount(2000)
        self.packet_console.setStyleSheet("font-family: Consolas, monospace; font-size: 11px;")
        right_log_box.addWidget(self.packet_console)
        logs_row.addLayout(right_log_box, stretch=1)

        root.addLayout(logs_row, stretch=1)
        self._refresh_com_ports()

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
        else:
            self.calib_label.setText(f"Chưa có calib_2d.json (dùng tạm I_dark={self.i_dark_session:.0f})")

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
                self.panel_labels["original"].setPixmap(pix.scaled(220, 140, Qt.AspectRatioMode.KeepAspectRatio))
                return
        self.panel_labels["original"].setPixmap(QPixmap())
        self.panel_labels["original"].setText(f"Tệp đã chọn:\n{safe_name}\n({size_kb:.1f} KB)")

    def _set_channel_banner(self, status: str, qber: float, mean_l: float, status_vi: str):
        self.status_banner.setText(f"{status_vi}  |  QBER: {qber:.2f}%  |  L (bit 0): {mean_l:.3f}")
        if status == "GREEN":
            self.flash_timer.stop()
            self.status_banner.setStyleSheet("padding:10px; border:2px solid #1e8449; background:#d4efdf; color:#145a32;")
        elif status == "YELLOW":
            self.flash_timer.stop()
            self.status_banner.setStyleSheet("padding:10px; border:2px solid #b7950b; background:#fcf3cf; color:#7d6608;")
        else:
            if not self.flash_timer.isActive():
                self.flash_timer.start(420)

    def _toggle_flash(self):
        self.flash_state = not self.flash_state
        if self.flash_state:
            self.status_banner.setStyleSheet("padding:10px; border:2px solid #922b21; background:#e74c3c; color:white;")
        else:
            self.status_banner.setStyleSheet("padding:10px; border:2px solid #922b21; background:#4a0f0a; color:#f5b7b1;")

    # ---------------------------------------------------------------
    # KHOI DONG PHIEN QKD THAT QUA PHAN CUNG + TCP
    # ---------------------------------------------------------------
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
        self.panel_labels["encrypted"].setPixmap(QPixmap())
        self.panel_labels["encrypted"].setText("—")
        self.panel_labels["decrypted"].setPixmap(QPixmap())
        self.panel_labels["decrypted"].setText("—")
        if role == "Bob":
            self.panel_labels["original"].setPixmap(QPixmap())
            self.panel_labels["original"].setText("—")
        self.status_banner.setStyleSheet("padding:10px; border:2px solid #888; background:#f4f6f7; color:#2c3e50;")
        self.status_banner.setText("ĐANG CHẠY PHIÊN BB84 PHẦN CỨNG THẬT...")
        self.save_tn5_btn.setEnabled(False)
        self.progress_bar.setValue(0)
        self.start_btn.setEnabled(False)
        self._session_running = True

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
            self.alice_bits = [random.randint(0, 1) for _ in range(self.n_rounds)]
            self.alice_bases = [random.choice(["+", "x"]) for _ in range(self.n_rounds)]
            self.alice_angles = [ALICE_ANGLE_MAP[(b, v)] for b, v in zip(self.alice_bases, self.alice_bits)]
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

    # ---------------------------------------------------------------
    # BO DIEU PHOI BAN TIN TCP (CHUẨN BB84 KHONG LO BIT/KHOA)
    # ---------------------------------------------------------------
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

    # ---- Dong bo tung luot that ----
    def _alice_start_next_round(self, r_idx: int):
        if r_idx >= self.n_rounds:
            self.log("[Alice] Đã phát xong toàn bộ lượt lượng tử. Đang chờ cơ sở của Bob...")
            return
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

    # ---- Sifting + QBER + L + 3 trang thai ----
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
            self._finish_session_ui("[Alice] Kênh KHÔNG an toàn -> Đã HỦY khóa, CHẶN gửi tệp!")
            return

        if not self.alice_remaining:
            self._on_fatal_error("Khóa còn lại rỗng sau khi lấy mẫu.")
            return

        self.log(f"[Alice] Bắt đầu sửa lỗi Parity check theo nhóm 8 bit trên {len(self.alice_remaining)} bit...")
        self._alice_send_parity_blocks(pass_num=1)

    # ---- Parity check tuong tac qua TCP ----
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

    # ---- SHA-256 + AES-256-GCM ----
    def _alice_on_parity_done(self, msg: dict):
        fixed = int(msg.get("corrected_bits", 0))
        self.log(f"[Alice] Bob đã sửa xong {fixed} bit. Đang băm SHA-256 tạo khóa AES-256 & mã hóa '{os.path.basename(self.selected_file_path or '')}'...")
        try:
            pkg = encrypt_file_aes_gcm(self.selected_file_path, self.alice_remaining)
        except Exception as e:
            self._on_fatal_error(f"Lỗi mã hóa tệp: {e}")
            return

        enc_bytes = bytes.fromhex(pkg["ciphertext_hex"])
        self.panel_labels["encrypted"].setPixmap(bytes_to_noise_pixmap(enc_bytes).scaled(220, 140, Qt.AspectRatioMode.KeepAspectRatio))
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
        self.log(f"[Alice] Đã gửi tệp mã hóa AES-256-GCM ({len(enc_bytes)} B). KHÓA BÍ MẬT KHÔNG HỀ TRUYỀN QUA MẠNG.")
        self._finish_session_ui("[Alice] Hoàn tất phiên truyền tin an toàn.")

    def _bob_on_encrypted_file(self, msg: dict):
        safe_name = os.path.basename(msg["filename"]) or "tep_nhan.bin"
        nonce = bytes.fromhex(msg["nonce_hex"])
        ciphertext = bytes.fromhex(msg["ciphertext_hex"])
        expected_sha = msg["sha256_hex"]

        self.panel_labels["encrypted"].setPixmap(bytes_to_noise_pixmap(ciphertext).scaled(220, 140, Qt.AspectRatioMode.KeepAspectRatio))

        try:
            dec_bytes = decrypt_bytes_aes_gcm(ciphertext, nonce, safe_name, self.bob_remaining)
        except Exception as e:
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
                self.panel_labels["decrypted"].setPixmap(pix.scaled(220, 140, Qt.AspectRatioMode.KeepAspectRatio))
        else:
            self.panel_labels["decrypted"].setPixmap(QPixmap())
            self.panel_labels["decrypted"].setText(f"Đã lưu tệp:\nreceived_files/{safe_name}\nSHA-256: {'KHỚP 100%' if sha_ok else 'LỆCH'}")

        if self.last_session_summary is not None:
            self.last_session_summary["file_transferred"] = True
            self.last_session_summary["filename"] = safe_name
            self.last_session_summary["parity_corrected_bits"] = self.parity_corrected_count
            self.last_session_summary["sha256_match"] = sha_ok

        self.save_tn5_btn.setEnabled(True)
        self.log(f"[Bob] Giải mã thành công '{safe_name}' ({len(dec_bytes)} B) | SHA-256 khớp: {sha_ok} | Lưu tại received_files/{safe_name}")
        self._finish_session_ui("[Bob] Hoàn tất phiên.")

    # ---- Xuat CSV TN5 (12 cot chuan) ----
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
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
