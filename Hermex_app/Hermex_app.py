"""Giao dien PyQt6 cho he thong Hermex (BB84 dong bo phan cung that tren 2 may LAN).

Ban gop 1 file: da chua san logic QKD, ma hoa AES-GCM va giao tiep ESP32.
Chay: python hermex_app.py [--role alice|bob] [--settings duong_dan.json]
Moi vai giu rieng cau hinh (IP, port, COM, so bit, tep) trong hermex_settings.json.
"""
import argparse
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
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import serial
import serial.tools.list_ports
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QThread, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QIcon, QImage, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QSizePolicy, QSpinBox, QSplitter, QTabWidget, QVBoxLayout, QWidget,
)



# ======================================================================
# LOGIC QKD BB84 (truoc day: qkd_logic.py)
# ======================================================================

def sift_keys(alice_bases, bob_bases, alice_bits, bob_bits):
    lengths = {len(alice_bases), len(bob_bases), len(alice_bits), len(bob_bits)}
    if len(lengths) != 1:
        raise ValueError(
            f"Ca 4 mang dau vao phai cung do dai, hien tai: "
            f"alice_bases={len(alice_bases)}, bob_bases={len(bob_bases)}, "
            f"alice_bits={len(alice_bits)}, bob_bits={len(bob_bits)}"
        )

    alice_sifted = []
    bob_sifted = []
    matched_indices = []

    for i in range(len(alice_bases)):
        if alice_bases[i] == bob_bases[i]:
            alice_sifted.append(alice_bits[i])
            bob_sifted.append(bob_bits[i])
            matched_indices.append(i)

    return alice_sifted, bob_sifted, matched_indices


def calculate_qber(alice_sifted, bob_sifted, sample_ratio=0.2):
    if len(alice_sifted) != len(bob_sifted):
        raise ValueError(
            f"alice_sifted va bob_sifted phai cung do dai, hien tai: "
            f"{len(alice_sifted)} va {len(bob_sifted)}"
        )
    if not (0 < sample_ratio <= 1):
        raise ValueError(f"sample_ratio phai trong khoang (0, 1], hien tai: {sample_ratio}")

    n = len(alice_sifted)
    if n == 0:
        return 0.0, []

    sample_size = max(1, round(n * sample_ratio))
    sample_size = min(sample_size, n)

    sample_indices = set(random.sample(range(n), sample_size))
    error_count = sum(1 for i in sample_indices if alice_sifted[i] != bob_sifted[i])
    qber_percent = (error_count / sample_size) * 100

    final_secret_key = [
        bit for i, bit in enumerate(alice_sifted) if i not in sample_indices
    ]

    return qber_percent, final_secret_key


def compute_public_metrics(
    alice_sample_bits: Sequence[int],
    bob_sample_bits: Sequence[int],
    bob_sample_norm_l: Sequence[float],
) -> Dict[str, float]:
    """Tinh QBER (%) va muc sang chuan hoa L trung binh (tren luot bit 0) tu mau cong bo."""
    n = len(alice_sample_bits)
    if n == 0 or len(bob_sample_bits) != n or len(bob_sample_norm_l) != n:
        return {"qber_percent": 0.0, "mean_L_bit0": 0.0, "sample_size": 0}

    errors = sum(1 for a, b in zip(alice_sample_bits, bob_sample_bits) if int(a) != int(b))
    qber_percent = (errors / n) * 100.0

    # Bit 0 la trang thai sang cuc dai khi cung co so
    l_bit0 = [float(l) for a, l in zip(alice_sample_bits, bob_sample_norm_l) if int(a) == 0]
    if not l_bit0:
        l_bit0 = [float(l) for l in bob_sample_norm_l]

    mean_l = statistics.mean(l_bit0) if l_bit0 else 0.0
    return {
        "qber_percent": round(qber_percent, 2),
        "mean_L_bit0": round(mean_l, 4),
        "sample_size": n,
    }


def calculate_qber_and_L(
    alice_sifted: Sequence[int],
    bob_sifted: Sequence[int],
    bob_norm_l_sifted: Sequence[float],
    sample_indices: Optional[Sequence[int]] = None,
    sample_ratio: float = 0.25,
) -> Dict[str, object]:
    n = len(alice_sifted)
    if n == 0:
        return {
            "qber_percent": 0.0,
            "mean_L_bit0": 0.0,
            "sample_indices": [],
            "alice_remaining": [],
            "bob_remaining": [],
        }

    if sample_indices is None:
        k = min(n, max(1, round(n * sample_ratio)))
        chosen = sorted(random.sample(range(n), k))
    else:
        chosen = sorted(set(int(i) for i in sample_indices if 0 <= int(i) < n))

    chosen_set = set(chosen)
    metrics = compute_public_metrics(
        [alice_sifted[i] for i in chosen],
        [bob_sifted[i] for i in chosen],
        [bob_norm_l_sifted[i] for i in chosen],
    )

    alice_rem = [int(alice_sifted[i]) for i in range(n) if i not in chosen_set]
    bob_rem = [int(bob_sifted[i]) for i in range(n) if i not in chosen_set]
    return {
        "qber_percent": metrics["qber_percent"],
        "mean_L_bit0": metrics["mean_L_bit0"],
        "sample_indices": chosen,
        "alice_remaining": alice_rem,
        "bob_remaining": bob_rem,
    }


def classify_channel(
    qber_percent: float,
    mean_l_bit0: float,
    blocked_ratio_all: float,
    t_q: float = 11.0,
    t_l: float = 0.80,
    t_block_ratio: float = 0.50,
    t_block_l: float = 0.20,
) -> Tuple[str, str]:
    """Phan loai 3 trang thai: YELLOW (mat tin hieu), RED (bat thuong/Eve), GREEN (an toan)."""
    if blocked_ratio_all >= t_block_ratio or mean_l_bit0 < t_block_l:
        return "YELLOW", "VÀNG - Mất tín hiệu / Vật cản đục"
    if qber_percent > t_q or mean_l_bit0 < t_l:
        return "RED", "ĐỎ - Bất thường phân cực (nghi ngờ Eve) → Hủy khóa"
    return "GREEN", "XANH - Kênh truyền an toàn"


def parity_of(bits: Sequence[int]) -> int:
    return sum(int(b) for b in bits) % 2


def permute_indices(n_bits: int, pass_num: int) -> List[int]:
    """Xao tron chi so xac dinh o luot 2+ de tach 2 bit loi roi cung 1 nhom."""
    idxs = list(range(n_bits))
    if pass_num > 1:
        rng = random.Random(2026 + pass_num)
        rng.shuffle(idxs)
    return idxs


def compute_block_parities(
    bits: Sequence[int], order_indices: Sequence[int], block_size: int = 8
) -> List[Tuple[int, int, int]]:
    ordered = [int(bits[i]) for i in order_indices]
    blocks = []
    for start in range(0, len(ordered), block_size):
        end = min(len(ordered), start + block_size)
        blocks.append((start, end, parity_of(ordered[start:end])))
    return blocks


def parity_reconcile_local(
    alice_bits: Sequence[int], bob_bits: Sequence[int], block_size: int = 8, passes: int = 2
) -> Tuple[List[int], int, int]:
    """Sua loi bit giua Alice va Bob bang so sanh parity tung nhom + tim nhi phan."""
    n = min(len(alice_bits), len(bob_bits))
    alice = [int(x) for x in alice_bits[:n]]
    bob = [int(x) for x in bob_bits[:n]]
    total_fixed = 0
    leaked_parity_bits = 0

    for p in range(1, passes + 1):
        order = permute_indices(n, p)
        blocks = compute_block_parities(alice, order, block_size=block_size)
        leaked_parity_bits += len(blocks)

        for start, end, a_par in blocks:
            b_par = parity_of([bob[i] for i in order[start:end]])
            if a_par == b_par:
                continue

            left, right = start, end
            while right - left > 1:
                mid = (left + right) // 2
                a_left_par = parity_of([alice[i] for i in order[left:mid]])
                b_left_par = parity_of([bob[i] for i in order[left:mid]])
                leaked_parity_bits += 1
                if a_left_par != b_left_par:
                    right = mid
                else:
                    left = mid

            err_idx = order[left]
            bob[err_idx] = 1 - bob[err_idx]
            total_fixed += 1

    return bob, total_fixed, leaked_parity_bits


def derive_aes256_key(key_bits: Sequence[int]) -> bytes:
    """Bam SHA-256 chuoi bit khoa thanh dung 32 byte cho AES-256."""
    if not key_bits:
        raise ValueError("Khong the dan xuat khoa AES-256 tu chuoi bit rong.")
    bit_str = "".join("1" if int(b) else "0" for b in key_bits)
    return hashlib.sha256(bit_str.encode("ascii")).digest()




# ======================================================================
# MA HOA AES-256-GCM (truoc day: file_crypto.py)
# ======================================================================

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def is_image_file(filename: str) -> bool:
    ext = os.path.splitext(os.path.basename(filename))[1].lower()
    return ext in IMAGE_EXTENSIONS


def encrypt_bytes_aes_gcm(raw_bytes: bytes, filename: str, key_bits: Sequence[int]) -> dict:
    """Ma hoa byte bang AES-256-GCM; gan ten tep (basename) lam AAD xac thuc."""
    aes_key = derive_aes256_key(key_bits)
    nonce = os.urandom(12)
    safe_name = os.path.basename(filename) or "tep_nhan.bin"
    aad = safe_name.encode("utf-8")

    ciphertext = AESGCM(aes_key).encrypt(nonce, raw_bytes, aad)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

    return {
        "filename": safe_name,
        "size": len(raw_bytes),
        "nonce_hex": nonce.hex(),
        "ciphertext_hex": ciphertext.hex(),
        "sha256_hex": sha256_hex,
    }


def encrypt_file_aes_gcm(file_path: str, key_bits: Sequence[int]) -> dict:
    if not os.path.isfile(file_path):
        raise FileNotFoundError(f"Khong tim thay tep: {os.path.basename(file_path)}")
    with open(file_path, "rb") as f:
        raw_bytes = f.read()
    return encrypt_bytes_aes_gcm(raw_bytes, os.path.basename(file_path), key_bits)


def decrypt_bytes_aes_gcm(
    ciphertext: bytes, nonce: bytes, filename: str, key_bits: Sequence[int]
) -> bytes:
    """Giai ma AES-256-GCM; nem InvalidTag neu sai khoa hoac sai lech goi tin."""
    aes_key = derive_aes256_key(key_bits)
    safe_name = os.path.basename(filename) or "tep_nhan.bin"
    aad = safe_name.encode("utf-8")
    return AESGCM(aes_key).decrypt(nonce, ciphertext, aad)



# ======================================================================
# GIAO TIEP SERIAL ESP32-C3 (truoc day: esp32_serial.py)
# ======================================================================

class SerialConnectionError(Exception):
    pass


class SerialNotConnectedError(Exception):
    pass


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
            deadline = time.monotonic() + 2.0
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

    def send_alice_angle(self, angle: int, settle_s: float = 0.05) -> None:
        if self.ser is None:
            raise SerialNotConnectedError("Alice ESP32 chưa kết nối.")
        self.ser.reset_input_buffer()
        self.ser.write(f"{angle}\n".encode("ascii"))
        self.ser.flush()
        self._read_prefix("OK:", timeout=6.0)
        wait = 0.02 if self.last_angle == angle else settle_s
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
        line = self._read_prefix("LDR:", timeout=4.0)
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
        line = self._read_prefix("LDR:", timeout=max(5.0, wait_ms / 1000.0 + 3.5))
        vals = [int(line.split(":", 1)[1])]
        self.last_angle = angle
        for _ in range(max(0, n_samples - 1)):
            vals.append(self.read_bob_fast())
        return int(round(statistics.median(vals)))




# ======================================================================
# UNG DUNG
# ======================================================================

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
SETTINGS_PATH = os.path.join(APP_DIR, "hermex_settings.json")
ALICE_ANGLE_MAP = {("+", 0): 0, ("+", 1): 90, ("x", 0): 45, ("x", 1): 135}
BOB_ANGLE_MAP = {"+": 0, "x": 45}


def load_settings(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_settings_role(path: str, role: str, values: dict, last_role: Optional[str] = None) -> None:
    """Doc-ghi lai file de 2 cua so (Alice/Bob) tren cung 1 may khong de len cau hinh cua nhau."""
    data = load_settings(path)
    data[role] = values
    if last_role:
        data["last_role"] = last_role
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError:
        pass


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


ROLE_BG = {"Alice": "#B00E37", "Bob": "#1F2FBF"}  # Alice nen do, Bob nen xanh

HERMEX_THEME_QSS = """
/* Bang mau theo web slide: night #080B33, deep #131C7A, cobalt #2B2FE8, sun #FFD43B, crimson #B00E37, mint #6FE3B4 */
QMainWindow {
    background-color: #B00E37;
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
    background: #0B0F2E;
    border: 2px solid #FFD43B;
    border-radius: 6px;
}

QLabel#HeroStep[stepState="idle"] {
    background-color: #11185E;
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
    background-color: rgba(5, 8, 38, 0.72);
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


def _bubble_path(rect: QRectF) -> QPainterPath:
    """Bong bong tin nhan bo goc nho, goc duoi trai vuong de tao duoi."""
    rad, tail = 5.0, 1.5
    path = QPainterPath()
    path.moveTo(rect.left() + rad, rect.top())
    path.lineTo(rect.right() - rad, rect.top())
    path.arcTo(rect.right() - 2 * rad, rect.top(), 2 * rad, 2 * rad, 90, -90)
    path.lineTo(rect.right(), rect.bottom() - rad)
    path.arcTo(rect.right() - 2 * rad, rect.bottom() - 2 * rad, 2 * rad, 2 * rad, 0, -90)
    path.lineTo(rect.left() + tail, rect.bottom())
    path.arcTo(rect.left(), rect.bottom() - 2 * tail, 2 * tail, 2 * tail, 270, -90)
    path.lineTo(rect.left(), rect.top() + rad)
    path.arcTo(rect.left(), rect.top(), 2 * rad, 2 * rad, 180, -90)
    path.closeSubpath()
    return path


def _draw_msg_bubble(p: QPainter, center: QPointF, blue: bool = False) -> None:
    """Ve tin nhan phang: vang (gui di) hoac xanh (bao nhan ve), 3 cham o giua."""
    rect = QRectF(center.x() - 22.0, center.y() - 12.0, 44.0, 24.0)
    p.setBrush(QBrush(QColor("#2B2FE8" if blue else "#FFD43B")))
    p.setPen(QPen(QColor("#080B33"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(_bubble_path(rect))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor("#FFFFFF" if blue else "#080B33")))
    for dx in (-8.0, 0.0, 8.0):
        p.drawEllipse(QPointF(center.x() + dx, center.y()), 2.0, 2.0)


class MsgChip(QWidget):
    """Tin nhan nho bay giua 3 o quy trinh (nen trong suot, khong chan chuot)."""

    def __init__(self, parent: QWidget, blue: bool = False):
        super().__init__(parent)
        self._blue = blue
        self.setFixedSize(52, 32)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _draw_msg_bubble(p, QPointF(self.width() / 2.0, self.height() / 2.0), self._blue)
        p.end()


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

    bg_color = ROLE_BG["Alice"]

    def set_bg_color(self, color: str) -> None:
        self.bg_color = color
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.bg_color))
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
        self._bubble = False
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)

    def set_bubble(self, on: bool) -> None:
        """Hien bong bong tin nhan (vang) dang cho gui tren icon tep."""
        self._bubble = bool(on)
        self.update()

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
        if self._kind == "file" and self._bubble:
            _draw_msg_bubble(p, QPointF(cx, cy + 18.0), False)
        p.end()


class OpticalBenchLabel(QLabel):
    """Mo phong truc quan buong laser 650nm, kinh phan cuc servo, kenh truyen va cam bien LDR."""

    def __init__(self, parent=None):
        super().__init__("- °", parent)
        self._angle: Optional[int] = None
        self._channel_status = "IDLE"
        self._mean_l: Optional[float] = None
        self._phase = 0.0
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

        p.setBrush(QColor("#050826"))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
        p.drawRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), 4.0, 4.0)

        p.setPen(QPen(QColor(90, 110, 225, 24), 1.0))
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
        p.setBrush(QBrush(QColor("#0F175E")))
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
        slit_col = QColor("#FFD43B") if self._angle is not None else QColor("#6773C8")
        p.setPen(QPen(slit_col, 4.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(pol_cx - dx, beam_y - dy), QPointF(pol_cx + dx, beam_y + dy))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor("#FF2E55") if active else QColor("#646D9E")))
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
            p.setPen(QPen(QColor("#7884CC")))
            p.setFont(QFont("Be Vietnam Pro", 8, QFont.Weight.Medium))
            p.drawText(QRectF(mid_x - 56.0, beam_y + 16.0, 112.0, 20.0), Qt.AlignmentFlag.AlignCenter, "Kênh truyền tự do")

        # Cam bien LDR ben phai
        det_cx = det_x + 30.0
        ldr_col = {
            "GREEN": QColor("#8F9BFF"),
            "YELLOW": QColor("#565E8A"),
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
    def __init__(self, initial_role: Optional[str] = None, settings_path: str = SETTINGS_PATH):
        super().__init__()
        self.settings_path = settings_path
        self._settings = load_settings(settings_path)
        self._cli_role = initial_role
        self._active_role: Optional[str] = None
        self._ui_ready = False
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

        self.network_worker: Optional[NetworkWorker] = None
        self.hw_worker: Optional[HardwareSessionWorker] = None
        self.detect_worker: Optional[AutoDetectComWorker] = None
        self.dark_worker: Optional[DarkMeasureWorker] = None

        self._reset_session_state()
        self.selected_file_path: Optional[str] = None
        self.flash_state = False
        self.flash_timer = QTimer(self)
        self.flash_timer.timeout.connect(self._toggle_flash)

        # Hieu ung tin nhan bay giua 3 o quy trinh
        self._flight_anim: Optional[QVariantAnimation] = None
        self._flight_chip: Optional[MsgChip] = None
        self._flight_pending: Optional[Callable[[], None]] = None
        self._flight_state: Dict[str, object] = {}
        self._flight_reset_timer = QTimer(self)
        self._flight_reset_timer.setSingleShot(True)
        self._flight_reset_timer.timeout.connect(self._flight_reset)

        self._log_count = 0
        self._build_ui()
        self._wire_events()
        self._refresh_calib_label()
        self._restore_initial_role()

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
        self._backdrop = central
        central.setObjectName("CentralRoot")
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
        sidebar_card.setFixedWidth(330)
        _add_shadow(sidebar_card, blur=0, dy=6, alpha=255, color=(8, 11, 51))

        # Buoc 1: Phan cung ESP32-C3
        side_lay.addLayout(self._make_step_header("1", "PHẦN CỨNG ESP32-C3"))
        com_lbl = QLabel("Cổng Serial (COM)")
        com_lbl.setObjectName("FieldLabel")
        side_lay.addWidget(com_lbl)

        com_row = QHBoxLayout()
        com_row.setSpacing(6)
        self.com_combo = _ArrowComboBox()
        self.refresh_com_btn = QPushButton("Làm mới")
        self.refresh_com_btn.setMaximumWidth(78)
        self.refresh_com_btn.setCursor(Qt.CursorShape.PointingHandCursor)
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
        self.local_btn = QPushButton("Cùng máy")
        self.local_btn.setToolTip("Điền nhanh IP để test 2 cửa sổ Alice/Bob trên cùng 1 máy (Bob dùng 127.0.0.1)")
        self.local_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        net_grid.addWidget(self.local_btn, 1, 2)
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
        side_lay.addWidget(self.params_note_label)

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
        tab_c_lay = QVBoxLayout(tab_crypto)
        tab_c_lay.setContentsMargins(14, 14, 14, 12)
        tab_c_lay.setSpacing(10)

        pipe_row = QHBoxLayout()
        pipe_row.setSpacing(8)
        self.panel_labels: Dict[str, QLabel] = {}
        self.pipe_cards: Dict[str, QFrame] = {}
        self.pipe_badges: Dict[str, tuple] = {}
        self.pipe_arrows: List[QLabel] = []
        self.pipe_host = tab_crypto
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
                self.pipe_arrows.append(arrow)
                pipe_row.addWidget(arrow)
            p_card, p_lay = self._make_card(card_obj, margins=(11, 10, 11, 11), spacing=7)
            _add_shadow(p_card, blur=0, dy=4, alpha=255, color=(8, 11, 51))
            hdr = QHBoxLayout()
            p_title = QLabel(caption)
            p_title.setObjectName(eye_obj)
            p_badge = QLabel(badge_txt)
            p_badge.setObjectName(pill_obj)
            if key == "encrypted":
                p_badge.setStyleSheet("background-color: rgba(143, 155, 255, 0.22); color: #AAB6FA;")
            if key == "original":
                p_badge.setStyleSheet("background-color: #FFF1C2; color: #8A6100;")
            elif key == "decrypted":
                p_badge.setStyleSheet("background-color: #DDE1FF; color: #1F2FBF;")
                p_title.setStyleSheet("color: #1F2FBF;")
            self.pipe_cards[key] = p_card
            self.pipe_badges[key] = (p_badge, badge_txt, p_badge.styleSheet())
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
            if key == "original":
                lbl.set_bubble(True)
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

    # ------------------------------------------------------------------
    # Hieu ung tin nhan bay qua 3 o (tep -> ban ma -> giai ma)
    # ------------------------------------------------------------------
    _FLIGHT_MS = 1600
    _FLIGHT_HOLD_MS = 700
    _BADGE_SENDING = "background-color: #FFF1C2; color: #8A6100;"
    _BADGE_RECEIVED = "background-color: #DDE1FF; color: #1F2FBF;"
    _ARROW_ACTIVE = (
        "background-color: #2B2FE8; color: #FFFFFF; border-radius: 4px; "
        "font-size: 13px; font-weight: 800;"
    )

    def _flight_anchor(self, key: str) -> QPointF:
        lbl = self.panel_labels[key]
        pm = lbl.pixmap()
        has_img = pm is not None and not pm.isNull()
        if key == "encrypted" or has_img:
            pt = lbl.mapTo(self.pipe_host, QPoint(lbl.width() // 2, lbl.height() // 2))
        else:
            # Trung vi tri bong bong tin nhan ve tren icon (xem PreviewWellLabel.paintEvent)
            pt = lbl.mapTo(self.pipe_host, QPoint(lbl.width() // 2, int(max(40.0, lbl.height() * 0.36) + 18.0)))
        return QPointF(pt)

    def _flight_card_border(self, key: str, color: Optional[str]) -> None:
        card = self.pipe_cards[key]
        if color is None:
            card.setStyleSheet("")
        else:
            card.setStyleSheet(f"QFrame#{card.objectName()} {{ border: 2px solid {color}; }}")

    def _flight_set_badge(self, key: str, text: Optional[str], style: Optional[str] = None) -> None:
        badge, base_text, base_style = self.pipe_badges[key]
        badge.setText(text if text is not None else base_text)
        badge.setStyleSheet(style if style is not None else base_style)

    def _flight_set_arrow(self, idx: int, on: bool) -> None:
        arrow = self.pipe_arrows[idx]
        if on:
            arrow.setText("›››")
            arrow.setStyleSheet(self._ARROW_ACTIVE)
        else:
            arrow.setText("→")
            arrow.setStyleSheet("")

    def _flight_reset(self, run_pending: bool = True) -> None:
        """Dua 3 o ve trang thai nghi; neu bi ngat giua chung van chay callback dang cho."""
        self._flight_reset_timer.stop()
        anim, self._flight_anim = self._flight_anim, None
        if anim is not None:
            anim.stop()
            anim.deleteLater()
        if self._flight_chip is not None:
            self._flight_chip.hide()
            self._flight_chip.deleteLater()
            self._flight_chip = None
        for k in self.pipe_cards:
            self._flight_card_border(k, None)
            self._flight_set_badge(k, None)
        for i in range(len(self.pipe_arrows)):
            self._flight_set_arrow(i, False)
        self.panel_labels["original"].set_bubble(True)
        cb, self._flight_pending = self._flight_pending, None
        if cb is not None and run_pending:
            cb()

    def _fly_message(self, direction: str, on_arrive: Optional[Callable[[], None]] = None) -> None:
        """Tin nhan bay qua 3 o. 'fwd': o1 -> o2 -> o3 (nen vang); 'back': o3 -> o2 -> o1 (nen xanh)."""
        self._flight_reset()
        keys = ["original", "encrypted", "decrypted"]
        if direction == "back":
            keys.reverse()
        host = self.pipe_host
        if not (self.isVisible() and host.isVisible() and all(self.panel_labels[k].width() > 0 for k in keys)):
            # Dang o tab Nhat ky: bo qua hoat anh, van chay buoc tiep theo
            if on_arrive is not None:
                on_arrive()
            return

        pts = [self._flight_anchor(k) for k in keys]
        chip = MsgChip(host, blue=(direction == "back"))
        self._flight_chip = chip
        self._flight_pending = on_arrive
        self._flight_state = {"arrows": [False] * len(self.pipe_arrows), "mid": False, "sender": True}

        self.panel_labels["original"].set_bubble(False)
        self._flight_set_badge(keys[0], "ĐANG GỬI", self._BADGE_SENDING)
        self._flight_step(0.0, pts, keys)
        chip.show()
        chip.raise_()

        anim = QVariantAnimation(self)
        anim.setDuration(self._FLIGHT_MS)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.valueChanged.connect(lambda v: self._flight_step(float(v), pts, keys))
        anim.finished.connect(lambda a=anim: self._flight_arrived(a, keys))
        self._flight_anim = anim
        anim.start()

    def _flight_step(self, v: float, pts: List[QPointF], keys: List[str]) -> None:
        chip = self._flight_chip
        if chip is None:
            return
        seg = 0 if v < 0.5 else 1
        t = min(1.0, (v * 2.0) if seg == 0 else (v - 0.5) * 2.0)
        t_e = 0.5 - 0.5 * math.cos(math.pi * t)  # ease-in-out moi chang, dung nhe o o giua
        a, b = pts[seg], pts[seg + 1]
        x = a.x() + (b.x() - a.x()) * t_e
        y = a.y() + (b.y() - a.y()) * t_e - 12.0 * math.sin(math.pi * t_e)
        chip.move(int(x - chip.width() / 2.0), int(y - chip.height() / 2.0))
        chip.raise_()

        st = self._flight_state
        arrows_on: List[bool] = st["arrows"]  # type: ignore[assignment]
        for i, arrow in enumerate(self.pipe_arrows):
            on = abs(x - arrow.geometry().center().x()) < 36.0
            if on != arrows_on[i]:
                arrows_on[i] = on
                self._flight_set_arrow(i, on)

        mid_geo = self.pipe_cards["encrypted"].geometry()
        in_mid = mid_geo.left() <= x <= mid_geo.right()
        if in_mid != st["mid"]:
            st["mid"] = in_mid
            self._flight_card_border("encrypted", "#FFD43B" if in_mid else None)
        if in_mid and st["sender"]:
            st["sender"] = False
            self._flight_set_badge(keys[0], None)

    def _flight_arrived(self, anim: QVariantAnimation, keys: List[str]) -> None:
        if anim is not self._flight_anim:
            return
        self._flight_anim = None
        anim.deleteLater()
        for i in range(len(self.pipe_arrows)):
            self._flight_set_arrow(i, False)
        self._flight_card_border("encrypted", None)
        self._flight_set_badge(keys[0], None)
        self._flight_card_border(keys[2], "#2B2FE8")
        self._flight_set_badge(keys[2], "ĐÃ NHẬN", self._BADGE_RECEIVED)
        self._flight_reset_timer.start(self._FLIGHT_HOLD_MS)
        cb, self._flight_pending = self._flight_pending, None
        if cb is not None:
            cb()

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
        self.local_btn.clicked.connect(self._fill_local_ip)
        self.save_tn5_btn.clicked.connect(self._on_save_tn5_clicked)
        self.role_combo.currentIndexChanged.connect(self._on_role_changed)
        self.alice_role_btn.clicked.connect(lambda: self.role_combo.setCurrentIndex(0))
        self.bob_role_btn.clicked.connect(lambda: self.role_combo.setCurrentIndex(1))
        self.open_logs_btn.clicked.connect(lambda: self.workspace_tabs.setCurrentIndex(1))
        self._on_role_changed()

    def _current_role(self) -> str:
        return "Alice" if self.role_combo.currentIndex() == 0 else "Bob"

    def _gather_settings(self) -> dict:
        com = self.com_combo.currentText()
        return {
            "ip": self.ip_input.text().strip(),
            "port": self.port_input.text().strip(),
            "com": "" if (not com or com.startswith("(")) else com,
            "n_bits": self.nbits_input.value(),
            "file": self.selected_file_path or "",
        }

    def _save_settings(self, role: Optional[str] = None) -> None:
        role = role or self._active_role or self._current_role()
        save_settings_role(
            self.settings_path, role, self._gather_settings(),
            last_role=None if self._cli_role else self._current_role(),
        )

    def _apply_role_settings(self, role: str) -> None:
        cfg = load_settings(self.settings_path).get(role)
        if not isinstance(cfg, dict):
            return
        if cfg.get("ip"):
            self.ip_input.setText(str(cfg["ip"]))
        if cfg.get("port"):
            self.port_input.setText(str(cfg["port"]))
        if cfg.get("com"):
            idx = self.com_combo.findText(str(cfg["com"]))
            if idx >= 0:
                self.com_combo.setCurrentIndex(idx)
        if role == "Alice":
            try:
                self.nbits_input.setValue(int(cfg.get("n_bits", self.nbits_input.value())))
            except (TypeError, ValueError):
                pass
            path = cfg.get("file") or ""
            if path and os.path.isfile(path):
                self._set_selected_file(path)

    def _restore_initial_role(self) -> None:
        role = self._cli_role or self._settings.get("last_role") or "Alice"
        self.role_combo.blockSignals(True)
        self.role_combo.setCurrentIndex(0 if role == "Alice" else 1)
        self.role_combo.blockSignals(False)
        self._ui_ready = True
        self._active_role = None
        self._on_role_changed()

    def _fill_local_ip(self) -> None:
        self.ip_input.setText("0.0.0.0" if self._current_role() == "Alice" else "127.0.0.1")

    def _apply_role_theme(self, role: str) -> None:
        color = ROLE_BG.get(role, ROLE_BG["Alice"])
        if hasattr(self, "_backdrop"):
            self._backdrop.set_bg_color(color)
        self.setStyleSheet(HERMEX_THEME_QSS.replace(
            "QMainWindow {\n    background-color: " + ROLE_BG["Alice"] + ";",
            "QMainWindow {\n    background-color: " + color + ";",
            1,
        ))

    def _on_role_changed(self):
        new_role = self._current_role()
        if self._ui_ready and self._active_role and self._active_role != new_role:
            self._save_settings(self._active_role)
        is_alice = new_role == "Alice"
        self._apply_role_theme(new_role)
        self.alice_role_btn.blockSignals(True)
        self.bob_role_btn.blockSignals(True)
        self.alice_role_btn.setChecked(is_alice)
        self.bob_role_btn.setChecked(not is_alice)
        self.alice_role_btn.blockSignals(False)
        self.bob_role_btn.blockSignals(False)

        self.select_file_btn.setEnabled(is_alice)
        self.select_file_btn.setVisible(is_alice)
        self.nbits_input.setEnabled(is_alice)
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

        if self._ui_ready and self._active_role != new_role:
            self._active_role = new_role
            self._apply_role_settings(new_role)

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
        self._set_selected_file(path)

    def _set_selected_file(self, path: str):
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

    def _set_channel_banner(self, status: str, qber: float, mean_l: float, status_vi: str):
        self.status_banner.setText(status_vi)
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
        self._save_settings(role)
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
        self._flight_reset(run_pending=False)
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
        elif role == "Alice" and mtype == "FILE_ACK":
            self._alice_on_file_ack(msg)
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
        self._fly_message("fwd")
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

        def _reveal():
            # Tin nhan bay toi o 3 thi moi hien ket qua giai ma, roi gui bao nhan ve cho Alice
            if is_image_file(safe_name):
                pix = QPixmap(out_path)
                if not pix.isNull():
                    self.panel_labels["decrypted"].setPixmap(
                        pix.scaled(256, 178, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    )
            else:
                self.panel_labels["decrypted"].setPixmap(QPixmap())
                self.panel_labels["decrypted"].setText(f"Đã lưu tệp:\nreceived_files/{safe_name}\nSHA-256: {'KHỚP 100%' if sha_ok else 'LỆCH'}")
            QTimer.singleShot(500, lambda: self._bob_send_file_ack(sha_ok))

        self._fly_message("fwd", on_arrive=_reveal)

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

    def _bob_send_file_ack(self, sha_ok: bool):
        self._send_tcp({"type": "FILE_ACK", "sha256_match": bool(sha_ok)})
        self._fly_message("back")

    def _alice_on_file_ack(self, msg: dict):
        ok = bool(msg.get("sha256_match"))
        self.log(f"[Alice] Bob xác nhận đã nhận tệp (SHA-256 {'khớp' if ok else 'lệch'}).")
        self._fly_message("back")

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
        self._save_settings()
        if self.network_worker is not None:
            self.network_worker.stop()
        if self.hw_worker is not None:
            self.hw_worker.stop()
        event.accept()


def main():
    parser = argparse.ArgumentParser(description="Hermex - QKD BB84 (Alice/Bob)")
    parser.add_argument("--role", choices=["alice", "bob"], help="Mở thẳng vai này (dùng để test 2 cửa sổ trên 1 máy)")
    parser.add_argument("--settings", default=SETTINGS_PATH, help="Đường dẫn file cấu hình JSON")
    args, qt_args = parser.parse_known_args()
    app = QApplication([sys.argv[0]] + qt_args)
    app.setStyle("Fusion")
    window = MainWindow(args.role.capitalize() if args.role else None, args.settings)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
