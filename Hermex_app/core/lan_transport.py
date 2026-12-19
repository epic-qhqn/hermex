"""Ket noi mang LAN 2 may tinh: TCP duy tri lien tuc + UDP Auto-Discovery + Chan doan tuong lua."""
import hashlib
import hmac
import ipaddress
import json
import platform
import secrets
import socket
import struct
import subprocess
import threading
import time
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QThread, pyqtSignal

DISCOVERY_UDP_PORT = 5051
DISCOVERY_MAGIC = "HERMEX_LAN_V3"
MAX_FRAME_BYTES = 8 * 1024 * 1024


def generate_pin() -> str:
    """PIN 6 so de ghep doi trong lop (chi ngan may la, khong phai bao mat thuc te)."""
    return f"{secrets.randbelow(1_000_000):06d}"


def derive_lan_key(pin: str) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", str(pin).encode("utf-8"), b"hermex-lan-v1", 200_000)


def _is_virtual_like_ip(ip: str) -> bool:
    """Nhan dien IP ao pho bien (WSL / Hyper-V / Docker / Link-local) de xep sau IP Wi-Fi/LAN that."""
    if ip.startswith("127.") or ip.startswith("169.254."):
        return True
    try:
        addr = ipaddress.IPv4Address(ip)
        # WSL2 / Hyper-V thuong dung dai 172.16.0.0/12 trong khi mang Wi-Fi/Hotspot hay dung 192.168.x hoac 10.x
        if addr in ipaddress.IPv4Network("172.16.0.0/12"):
            return True
    except ValueError:
        return True
    return False


def get_local_lan_ips() -> List[str]:
    """Liet ke IPv4 LAN kha dung, uu tien IP Wi-Fi / Hotspot / Ethernet that len dau."""
    primary: List[str] = []
    others: List[str] = []

    for target in (("8.8.8.8", 80), ("192.168.1.1", 80), ("192.168.137.1", 80), ("10.0.0.1", 80)):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.2)
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                if ip not in primary:
                    primary.append(ip)
        except OSError:
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                if ip not in primary and ip not in others:
                    others.append(ip)
    except OSError:
        pass

    merged = primary + others
    # Sap xep uu tien IP thuc (192.168.x / 10.x) len truoc IP ao 172.x
    real_ips = [ip for ip in merged if not _is_virtual_like_ip(ip)]
    virt_ips = [ip for ip in merged if _is_virtual_like_ip(ip)]
    return real_ips + virt_ips


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Kết nối TCP đã đóng.")
        buf.extend(chunk)
    return bytes(buf)


class LanDiscoveryBroadcaster(QThread):
    """Phat tin hieu UDP trong mang LAN de may Bob tu tim thay may Alice 1-click."""

    def __init__(self, tcp_port: int, hw_mode: str = "real", station_name: str = "", parent=None):
        super().__init__(parent)
        self.tcp_port = int(tcp_port)
        self.hw_mode = hw_mode
        self.station_name = station_name or socket.gethostname()
        self._stop_event = threading.Event()

    def update_meta(self, tcp_port: int, hw_mode: str) -> None:
        self.tcp_port = int(tcp_port)
        self.hw_mode = hw_mode

    def stop(self):
        self._stop_event.set()
        self.wait(1500)

    def run(self):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        except OSError:
            return

        try:
            while not self._stop_event.is_set():
                ips = get_local_lan_ips()
                primary_ip = ips[0] if ips else "127.0.0.1"
                payload = json.dumps({
                    "magic": DISCOVERY_MAGIC,
                    "role": "Alice",
                    "name": self.station_name,
                    "ip": primary_ip,
                    "ips": ips[:4],
                    "port": self.tcp_port,
                    "hw_mode": self.hw_mode,
                    "ts": round(time.time(), 2),
                }, ensure_ascii=False).encode("utf-8")

                targets = {"255.255.255.255", "127.0.0.1"}
                for ip in ips:
                    parts = ip.split(".")
                    if len(parts) == 4:
                        targets.add(f"{parts[0]}.{parts[1]}.{parts[2]}.255")

                for dst in targets:
                    try:
                        sock.sendto(payload, (dst, DISCOVERY_UDP_PORT))
                    except OSError:
                        pass
                self._stop_event.wait(1.4)
        finally:
            try:
                sock.close()
            except OSError:
                pass


class LanDiscoveryListener(QThread):
    """Lang nghe UDP port 5051 tren may Bob de hien danh sach tram Alice trong mang LAN."""

    peers_updated = pyqtSignal(list)  # List[dict]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._sock: Optional[socket.socket] = None

    def stop(self):
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self.wait(1500)

    def run(self):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", DISCOVERY_UDP_PORT))
            sock.settimeout(0.5)
            self._sock = sock
        except OSError:
            return

        peers: Dict[str, dict] = {}
        last_emit = 0.0
        try:
            while not self._stop_event.is_set():
                changed = False
                try:
                    data, addr = sock.recvfrom(4096)
                    info = json.loads(data.decode("utf-8", errors="ignore"))
                    if info.get("magic") == DISCOVERY_MAGIC and info.get("role") == "Alice":
                        src_ip = addr[0]
                        if src_ip.startswith("127.") and info.get("ip") and not str(info["ip"]).startswith("127."):
                            # Neu test cung may, giu 127.0.0.1 nhung kem ghi chu IP LAN
                            display_ip = "127.0.0.1"
                        else:
                            display_ip = src_ip
                        key = f"{display_ip}:{info.get('port', 5050)}"
                        peers[key] = {
                            "ip": display_ip,
                            "lan_ip": info.get("ip", display_ip),
                            "port": int(info.get("port", 5050)),
                            "name": str(info.get("name", "Alice")),
                            "hw_mode": str(info.get("hw_mode", "real")),
                            "seen_at": time.monotonic(),
                        }
                        changed = True
                except socket.timeout:
                    pass
                except (OSError, ValueError):
                    if self._stop_event.is_set():
                        break

                now = time.monotonic()
                stale = [k for k, v in peers.items() if now - v["seen_at"] > 5.0]
                for k in stale:
                    del peers[k]
                    changed = True

                if changed or (peers and now - last_emit > 2.5):
                    last_emit = now
                    ordered = sorted(peers.values(), key=lambda x: (x["ip"] == "127.0.0.1", x["name"]))
                    self.peers_updated.emit(ordered)
        finally:
            try:
                sock.close()
            except OSError:
                pass
            self._sock = None


class PersistentTcpWorker(QThread):
    """Ket noi TCP duy tri lien tuc giua Alice va Bob, co Heartbeat do ping ms."""

    listening = pyqtSignal(str)
    connected = pyqtSignal(str)
    status_note = pyqtSignal(str)
    ping_updated = pyqtSignal(float)  # RTT ms
    link_stats_updated = pyqtSignal(float, float)  # ema_rtt_ms, jitter_ms
    message_received = pyqtSignal(dict, int)
    error_occurred = pyqtSignal(str)
    disconnected = pyqtSignal()

    def __init__(
        self,
        role: str,
        bind_or_target_ip: str,
        port: int,
        parent=None,
        connect_timeout_s: float = 25.0,
        pin: str = "",
    ):
        super().__init__(parent)
        self.role = role
        self._pin = str(pin or "")
        self._mac_key: Optional[bytes] = None
        self._tx_seq = 0
        self._rx_seq = 0
        self._bad_streak = 0
        self.ip = bind_or_target_ip
        self.port = int(port)
        self.connect_timeout_s = max(5.0, float(connect_timeout_s))
        self._sock: Optional[socket.socket] = None
        self._server_sock: Optional[socket.socket] = None
        self._connecting_sock: Optional[socket.socket] = None
        self._running = False
        self._stop_event = threading.Event()
        self._send_lock = threading.Lock()
        self._last_ping_sent: float = 0.0
        self._ema_rtt_ms: float = 0.0
        self._last_rtt_ms: float = 0.0
        self._jitter_ms: float = 0.0

    @staticmethod
    def _tune_socket(sock: socket.socket) -> None:
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except OSError:
            pass

    def _mac_of(self, sender_role: str, payload: dict) -> str:
        body = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hmac.new(self._mac_key, f"{sender_role}:{body}".encode("utf-8"), hashlib.sha256).hexdigest()

    def _send_raw(self, payload: dict) -> int:
        if self._sock is None:
            return 0
        with self._send_lock:
            try:
                if self._mac_key is not None:
                    self._tx_seq += 1
                    payload = dict(payload, seq=self._tx_seq)
                    payload["mac"] = self._mac_of(self.role, payload)
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                frame = struct.pack(">I", len(data)) + data
                self._sock.sendall(frame)
                return len(frame)
            except OSError as e:
                if self._running:
                    self.error_occurred.emit(f"Lỗi gửi TCP: {e}")
                return 0

    def send(self, payload: dict) -> int:
        return self._send_raw(payload)

    def is_connected(self) -> bool:
        return self._running and self._sock is not None

    def _heartbeat_loop(self) -> None:
        # Gui ngay 1 goi ping dau tien sau khi noi de som co so lieu RTT bu tre mang
        first_wait = 0.25
        while self._running and not self._stop_event.is_set() and self._sock is not None:
            if self._stop_event.wait(first_wait):
                break
            first_wait = 3.0
            if not self._running or self._sock is None:
                break
            self._last_ping_sent = time.monotonic()
            self._send_raw({"type": "__PING__", "ts": self._last_ping_sent})

    def run(self):
        self._running = True
        self._stop_event.clear()
        if self._pin:
            self._mac_key = derive_lan_key(self._pin)
        try:
            if self.role == "Alice":
                self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self._server_sock.bind((self.ip, self.port))
                self._server_sock.listen(1)
                self._server_sock.settimeout(0.4)
                self.listening.emit(f"{self.ip}:{self.port}")
                while self._running:
                    try:
                        self._sock, addr = self._server_sock.accept()
                        break
                    except socket.timeout:
                        continue
                srv = self._server_sock
                self._server_sock = None
                if srv is not None:
                    try:
                        srv.close()
                    except OSError:
                        pass
                if not self._running or self._sock is None:
                    return
                self._sock.settimeout(None)
                self._tune_socket(self._sock)
            else:
                deadline = time.monotonic() + self.connect_timeout_s
                notified = False
                while self._running:
                    cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    cli.settimeout(2.5)
                    self._connecting_sock = cli
                    try:
                        cli.connect((self.ip, self.port))
                        cli.settimeout(None)
                        self._tune_socket(cli)
                        self._sock = cli
                        self._connecting_sock = None
                        addr = (self.ip, self.port)
                        break
                    except OSError as e:
                        self._connecting_sock = None
                        try:
                            cli.close()
                        except OSError:
                            pass
                        if not self._running:
                            return
                        if time.monotonic() >= deadline:
                            raise OSError(
                                f"Không kết nối được tới Alice ({self.ip}:{self.port}). "
                                f"Hãy kiểm tra Alice đã bấm 'Mở trạm' và tường lửa Windows đã cho phép cổng {self.port}. ({e})"
                            ) from e
                        if not notified:
                            notified = True
                            self.status_note.emit(
                                f"[Bob] Đang chờ Alice mở cổng tại {self.ip}:{self.port}..."
                            )
                        self._stop_event.wait(0.45)
                if not self._running or self._sock is None:
                    return
            self.connected.emit(f"{addr[0]}:{addr[1]}")
        except OSError as e:
            if self._running:
                self.error_occurred.emit(f"Không thể kết nối TCP: {e}")
            return

        hb_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        hb_thread.start()

        try:
            while self._running:
                try:
                    raw_header = _recv_exact(self._sock, 4)
                    length = struct.unpack(">I", raw_header)[0]
                    if length == 0 or length > MAX_FRAME_BYTES:
                        raise ConnectionError("Gói tin TCP sai độ dài")
                    raw_body = _recv_exact(self._sock, length)
                    msg = json.loads(raw_body.decode("utf-8"))
                except (ConnectionError, OSError, json.JSONDecodeError, UnicodeDecodeError):
                    if self._running:
                        self._sock = None
                        self.disconnected.emit()
                    break

                if self._mac_key is not None:
                    if not self._verify_incoming(msg):
                        self._bad_streak += 1
                        if self._bad_streak >= 3:
                            self.error_occurred.emit("Sai PIN hoặc có máy lạ. Kiểm tra PIN 6 số rồi nối lại.")
                            self._sock = None
                            break
                        self.status_note.emit("[Mạng] Gói lạ, đã bỏ qua.")
                        continue
                    self._bad_streak = 0
                if not isinstance(msg, dict):
                    continue

                mtype = msg.get("type")
                if mtype == "__PING__":
                    self._send_raw({"type": "__PONG__", "ts": msg.get("ts", 0.0)})
                    continue
                if mtype == "__PONG__":
                    sent_ts = float(msg.get("ts", 0.0))
                    if sent_ts > 0:
                        rtt_ms = max(0.2, (time.monotonic() - sent_ts) * 1000.0)
                        if self._ema_rtt_ms <= 0.0:
                            self._ema_rtt_ms = rtt_ms
                            self._jitter_ms = 0.0
                        else:
                            delta = abs(rtt_ms - self._last_rtt_ms)
                            self._ema_rtt_ms = 0.7 * self._ema_rtt_ms + 0.3 * rtt_ms
                            self._jitter_ms = 0.75 * self._jitter_ms + 0.25 * delta
                        self._last_rtt_ms = rtt_ms
                        self.ping_updated.emit(round(rtt_ms, 1))
                        self.link_stats_updated.emit(round(self._ema_rtt_ms, 1), round(self._jitter_ms, 1))
                    continue

                if self._running:
                    self.message_received.emit(msg, length + 4)
        finally:
            self._stop_event.set()
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
                self._sock = None

    def _verify_incoming(self, msg) -> bool:
        if not isinstance(msg, dict):
            return False
        mac = msg.pop("mac", None)
        seq = msg.pop("seq", None)
        if not isinstance(mac, str) or not isinstance(seq, int) or seq <= self._rx_seq:
            return False
        peer = "Bob" if self.role == "Alice" else "Alice"
        if not hmac.compare_digest(mac, self._mac_of(peer, dict(msg, seq=seq))):
            return False
        self._rx_seq = seq
        return True

    def stop(self):
        self._running = False
        self._stop_event.set()
        for s in (self._sock, self._connecting_sock, self._server_sock):
            if s is not None:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    s.close()
                except OSError:
                    pass
        self._sock = None
        self._connecting_sock = None
        self._server_sock = None
        self.wait(3500)


def _check_windows_firewall_profile() -> Tuple[str, str]:
    """Doc trang thai tuong lua Windows (chi doc) de goi y nguoi dung neu dang o mang Public."""
    if platform.system().lower() != "windows":
        return "info", "Không phải Windows - bỏ qua kiểm tra Windows Defender Firewall."
    try:
        out = subprocess.check_output(
            ["netsh", "advfirewall", "show", "currentprofile"],
            stderr=subprocess.STDOUT,
            timeout=3,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        low = out.lower()
        if "public profile" in low and "state" in low and "on" in low:
            return (
                "warn",
                "Mạng Wi-Fi hiện đang đặt ở chế độ PUBLIC (công cộng) và Tường lửa đang BẬT. "
                "Windows thường chặn kết nối LAN giữa 2 máy khi ở Public - hãy đổi Wi-Fi sang Private hoặc mở cổng 5050/5051.",
            )
        if "private profile" in low:
            return "ok", "Mạng đang ở chế độ PRIVATE (nội bộ), phù hợp để kết nối 2 máy LAN."
        return "info", "Đã đọc trạng thái Windows Firewall (nếu Bob không kết nối được, hãy mở cổng 5050 TCP & 5051 UDP)."
    except Exception:
        return "info", "Không đọc được trạng thái Firewall tự động - nhớ chọn Allow khi Windows hỏi quyền mạng."


def run_lan_diagnostics(role: str, ip_text: str, port: int) -> Dict[str, object]:
    """Chay bo chan doan mang LAN 2 may va tra ve danh sach kiem tra + lenh goi y."""
    checks: List[Dict[str, str]] = []
    local_ips = get_local_lan_ips()
    real_ips = [ip for ip in local_ips if not _is_virtual_like_ip(ip)]

    if real_ips:
        checks.append({
            "level": "ok",
            "title": "Địa chỉ IP LAN máy này",
            "detail": f"Tìm thấy IP LAN: {', '.join(real_ips)}"
            + (f" (bỏ qua IP ảo: {', '.join(ip for ip in local_ips if ip not in real_ips)})" if len(local_ips) > len(real_ips) else ""),
        })
    else:
        checks.append({
            "level": "error",
            "title": "Chưa có địa chỉ IP mạng LAN",
            "detail": "Máy chưa kết nối Wi-Fi / Hotspot / dây mạng LAN. Hãy nối cả 2 máy vào cùng 1 Wi-Fi hoặc phát Hotspot điện thoại.",
        })

    fw_lvl, fw_msg = _check_windows_firewall_profile()
    checks.append({"level": fw_lvl, "title": "Tường lửa & Hồ sơ mạng Windows", "detail": fw_msg})

    if role == "Alice":
        # Thu bind port TCP de kiem tra co bi ung dung khac chiem khong
        test_sock = None
        try:
            test_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            test_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            test_sock.bind(("0.0.0.0", port))
            checks.append({
                "level": "ok",
                "title": f"Cổng TCP {port} sẵn sàng",
                "detail": f"Máy Alice mở được cổng {port}. Trên máy Bob, chọn tên máy này hoặc nhập IP {real_ips[0] if real_ips else '127.0.0.1'}.",
            })
        except OSError as e:
            checks.append({
                "level": "error",
                "title": f"Cổng TCP {port} đang bận hoặc bị chặn",
                "detail": f"Không mở được cổng {port} ({e}). Có thể 1 cửa sổ Alice khác đang chạy hoặc đổi sang port 5055.",
            })
        finally:
            if test_sock is not None:
                try:
                    test_sock.close()
                except OSError:
                    pass
    else:
        target = ip_text.strip()
        try:
            t_addr = ipaddress.IPv4Address(target)
            if t_addr.is_unspecified:
                checks.append({
                    "level": "error",
                    "title": "IP đích của Bob chưa đúng",
                    "detail": "Bob không thể kết nối tới 0.0.0.0. Hãy chọn trạm Alice trong danh sách tự dò hoặc nhập IP LAN máy Alice (vd: 192.168.1.x).",
                })
            else:
                # Kiem tra cung dai /24 voi may nay (tru 127.0.0.1)
                if not t_addr.is_loopback and real_ips:
                    same_net = any(
                        ipaddress.IPv4Network(f"{lip}/24", strict=False) == ipaddress.IPv4Network(f"{target}/24", strict=False)
                        for lip in real_ips
                    )
                    checks.append({
                        "level": "ok" if same_net else "warn",
                        "title": "Kiểm tra cùng mạng LAN (/24)",
                        "detail": (
                            f"IP {target} cùng lớp mạng với máy Bob ({real_ips[0]})."
                            if same_net
                            else f"IP {target} khác lớp mạng với {real_ips[0]}! Kiểm tra lại xem 2 máy đã vào chung 1 Wi-Fi/Hotspot chưa."
                        ),
                    })
                # Thu ket noi TCP nhanh 1.5s
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(1.5)
                try:
                    s.connect((target, port))
                    checks.append({
                        "level": "ok",
                        "title": f"Kết nối tới Alice ({target}:{port})",
                        "detail": "THÔNG SUỐT! Máy Bob đã chạm tới cổng TCP của Alice thành công.",
                    })
                except OSError as e:
                    checks.append({
                        "level": "error",
                        "title": f"Chưa chạm được tới Alice ({target}:{port})",
                        "detail": f"Kết nối bị từ chối hoặc hết thời gian ({e}). Kiểm tra: (1) Alice đã bấm 'Mở trạm chờ kết nối' chưa, (2) Tường lửa trên máy Alice có chặn cổng {port} không.",
                    })
                finally:
                    try:
                        s.close()
                    except OSError:
                        pass
        except ValueError:
            checks.append({
                "level": "error",
                "title": "Địa chỉ IP không hợp lệ",
                "detail": f"'{target}' không phải địa chỉ IPv4 hợp lệ.",
            })

    ps_cmd = (
        f'New-NetFirewallRule -DisplayName "Hermex LAN TCP {port}" -Direction Inbound -Protocol TCP -LocalPort {port} -Action Allow; '
        f'New-NetFirewallRule -DisplayName "Hermex LAN UDP {DISCOVERY_UDP_PORT}" -Direction Inbound -Protocol UDP -LocalPort {DISCOVERY_UDP_PORT} -Action Allow'
    )
    return {
        "checks": checks,
        "local_ips": real_ips,
        "firewall_ps_command": ps_cmd,
    }
