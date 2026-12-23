"""Cong cu nap Firmware ESP32-C3 & quan ly Driver USB-Serial (Single Source of Truth tu firmware/).

Quy tac dong bo:
- Khong bao gio nhung hay copy ma .ino vao Python.
- Doc truc tiep firmware/firmware_manifest.json va file .ino goc trong firmware/.
- Moi ban bien dich .bin cache luu kem SHA-256 cua file .ino + FQBN; chi can sua .ino la cache tu bao cu va bien dich lai.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from typing import Dict, List, Optional

from PyQt6.QtCore import QThread, pyqtSignal
import serial
import serial.tools.list_ports

from .calibration import ROOT_DIR
from .hardware import open_serial_no_reset

FIRMWARE_DIR = os.path.join(ROOT_DIR, "firmware")
MANIFEST_PATH = os.path.join(FIRMWARE_DIR, "firmware_manifest.json")
TOOLS_DIR = os.path.join(ROOT_DIR, ".hermex_tools")
ARDUINO_CLI_DIR = os.path.join(TOOLS_DIR, "arduino-cli")
BIN_CACHE_DIR = os.path.join(TOOLS_DIR, "bin_cache")

ARDUINO_CLI_WIN64_URL = (
    "https://downloads.arduino.cc/arduino-cli/arduino-cli_latest_Windows_64bit.zip"
)
DRIVER_SOURCES = {
    "ch340": {
        "name": "WCH CH340 / CH341 / CH343 USB-Serial",
        "url": "https://www.wch-ic.com/downloads/file/65.html",
        "fallback_page": "https://www.wch-ic.com/downloads/CH341SER_EXE.html",
        "filename": "CH341SER.EXE",
    },
    "cp2102": {
        "name": "Silicon Labs CP210x Universal Windows Driver",
        "url": "https://www.silabs.com/documents/public/software/CP210x_Universal_Windows_Driver.zip",
        "fallback_page": "https://www.silabs.com/developers/usb-to-uart-bridge-vcp-drivers",
        "filename": "CP210x_Universal_Windows_Driver.zip",
    },
}

KNOWN_USB_VIDS = {
    0x303A: ("ESP32-C3 Native USB", "native", "Windows 10/11 nhận sẵn (usbser.sys) - không cần cài thêm driver!"),
    0x1A86: ("WCH CH340 / CH343", "ch340", "Dùng chip CH340/CH343 - nếu chưa hiện cổng COM hãy bấm Cài Driver CH340."),
    0x10C4: ("Silicon Labs CP2102", "cp2102", "Dùng chip CP2102 - nếu chưa hiện cổng COM hãy bấm Cài Driver CP2102."),
    0x0403: ("FTDI FT232", "ftdi", "Chip FTDI chuẩn - thường Windows tự nhận."),
}


def load_firmware_manifest() -> dict:
    """Doc file cau hinh firmware duy nhat tai firmware/firmware_manifest.json."""
    if os.path.isfile(MANIFEST_PATH):
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "schema_version": 1,
        "board_fqbn": "esp32:esp32:esp32c3:CDCOnBoot=cdc",
        "board_package_url": "https://espressif.github.io/arduino-esp32/package_esp32_index.json",
        "core": "esp32:esp32",
        "libraries": ["ESP32Servo"],
        "baudrate": 115200,
        "targets": {
            "alice": {
                "label": "Trạm phát Alice",
                "sketch_dir": "hermex_alice_esp32c3",
                "sketch_file": "hermex_alice_esp32c3.ino",
                "verify_cmd": "0\n",
                "verify_prefix": "OK:",
            },
            "bob": {
                "label": "Trạm thu Bob",
                "sketch_dir": "hermex_bob_esp32c3",
                "sketch_file": "hermex_bob_esp32c3.ino",
                "verify_cmd": "R\n",
                "verify_prefix": "LDR:",
            },
        },
    }


def get_target_source_info(role: str) -> dict:
    """Tra ve duong dan .ino that + SHA-256 hien tai + tinh trang cache .bin."""
    manifest = load_firmware_manifest()
    key = "alice" if str(role).lower() == "alice" else "bob"
    t = manifest["targets"][key]
    sketch_dir = os.path.join(FIRMWARE_DIR, t["sketch_dir"])
    sketch_file = os.path.join(sketch_dir, t["sketch_file"])
    fqbn = str(manifest.get("board_fqbn", "esp32:esp32:esp32c3:CDCOnBoot=cdc"))

    sha256 = ""
    if os.path.isfile(sketch_file):
        with open(sketch_file, "rb") as f:
            sha256 = hashlib.sha256(f.read()).hexdigest()

    cache_dir = os.path.join(BIN_CACHE_DIR, key)
    meta_path = os.path.join(cache_dir, "meta.json")
    merged_bin = os.path.join(cache_dir, f"{t['sketch_dir']}.ino.merged.bin")
    cache_fresh = False
    cached_sha = ""
    if os.path.isfile(meta_path) and os.path.isfile(merged_bin):
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            cached_sha = str(meta.get("source_sha256", ""))
            cache_fresh = (
                bool(sha256)
                and cached_sha == sha256
                and str(meta.get("board_fqbn", "")) == fqbn
            )
        except Exception:
            cache_fresh = False

    return {
        "role": key,
        "label": str(t.get("label", key.upper())),
        "sketch_dir": sketch_dir,
        "sketch_file": sketch_file,
        "exists": os.path.isfile(sketch_file),
        "source_sha256": sha256,
        "short_hash": sha256[:8].upper() if sha256 else "MISSING",
        "board_fqbn": fqbn,
        "cache_dir": cache_dir,
        "merged_bin": merged_bin,
        "cache_exists": os.path.isfile(merged_bin),
        "cache_fresh": cache_fresh,
        "cached_sha": cached_sha[:8].upper() if cached_sha else "",
        "verify_cmd": str(t.get("verify_cmd", "0\n")),
        "verify_prefix": str(t.get("verify_prefix", "OK:")),
        "baudrate": int(manifest.get("baudrate", 115200)),
    }


def find_arduino_cli() -> Optional[str]:
    local_exe = os.path.join(ARDUINO_CLI_DIR, "arduino-cli.exe")
    if os.path.isfile(local_exe):
        return local_exe
    found = shutil.which("arduino-cli")
    if found:
        return found
    ide_candidates = [
        os.path.join(
            os.environ.get("LOCALAPPDATA", ""),
            "Programs",
            "Arduino IDE",
            "resources",
            "app",
            "lib",
            "backend",
            "resources",
            "arduino-cli.exe",
        ),
        os.path.join(
            os.environ.get("ProgramFiles", ""),
            "Arduino IDE",
            "resources",
            "app",
            "lib",
            "backend",
            "resources",
            "arduino-cli.exe",
        ),
    ]
    for path in ide_candidates:
        if path and os.path.isfile(path):
            return path
    return None


def has_python_esptool() -> bool:
    try:
        __import__("esptool")
        return True
    except Exception:
        return False


def inspect_flash_toolchain() -> dict:
    cli = find_arduino_cli()
    core_ok = False
    lib_ok = False
    if cli:
        try:
            c_out = subprocess.run(
                [cli, "core", "list"],
                capture_output=True,
                text=True,
                timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            core_ok = "esp32:esp32" in (c_out.stdout or "")
        except Exception:
            core_ok = False
        try:
            l_out = subprocess.run(
                [cli, "lib", "list"],
                capture_output=True,
                text=True,
                timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            lib_ok = "ESP32Servo" in (l_out.stdout or "")
        except Exception:
            lib_ok = False

    return {
        "arduino_cli": cli,
        "arduino_cli_ok": bool(cli),
        "esp32_core_ok": core_ok,
        "servo_lib_ok": lib_ok,
        "esptool_ok": has_python_esptool(),
        "alice_info": get_target_source_info("alice"),
        "bob_info": get_target_source_info("bob"),
    }


def scan_usb_serial_devices() -> dict:
    """Quet cong COM & tinh trang driver USB-Serial tren Windows (ESP32 Native, CH340, CP2102)."""
    ports_info: List[dict] = []
    for p in serial.tools.list_ports.comports():
        vid = p.vid or 0
        chip, driver_key, advice = KNOWN_USB_VIDS.get(
            vid,
            (p.manufacturer or "USB-Serial khác", "other", "Cổng nối tiếp chuẩn."),
        )
        ports_info.append({
            "port": p.device,
            "description": p.description or "",
            "vid_pid": f"{vid:04X}:{(p.pid or 0):04X}" if vid else "N/A",
            "chip": chip,
            "driver_key": driver_key,
            "advice": advice,
        })

    problem_devices: List[str] = []
    if os.name == "nt":
        try:
            cmd = [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-PnpDevice -Status Error,Unknown -ErrorAction SilentlyContinue | "
                "Where-Object { $_.FriendlyName -match 'USB|Serial|JTAG|UART|CH34|CP210|ESP' } | "
                "Select-Object -ExpandProperty FriendlyName",
            ]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=4,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if res.returncode == 0 and res.stdout:
                problem_devices = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        except Exception:
            problem_devices = []

    return {
        "ports": ports_info,
        "problem_devices": problem_devices,
        "native_usb_note": (
            "ESP32-C3 Super Mini dùng cổng USB tích hợp (VID:303A) đã có sẵn driver trên Windows 10/11. "
            "Chỉ cần cài CH340 hoặc CP2102 nếu bạn dùng mạch có chip chuyển USB-UART rời."
        ),
    }


def verify_esp32_after_flash(port: str, role: str) -> dict:
    """Kiem tra phan hoi Serial that sau khi nap firmware (uu tien VER/STAT v2, fallback v1)."""
    info = get_target_source_info(role)
    expected_role = "ALICE" if info["role"] == "alice" else "BOB"
    ser = None
    try:
        ser = open_serial_no_reset(port, info["baudrate"], timeout=0.8, write_timeout=1.0)
        time.sleep(0.25)
        ser.reset_input_buffer()

        # Thu giao thuc v2 truoc (khong lam lac Servo)
        ser.write(b"VER\n")
        ser.flush()
        ver_line = ""
        deadline = time.monotonic() + 1.4
        while time.monotonic() < deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if line.startswith("VER:"):
                ver_line = line
                break
            if line.startswith("ERR:"):
                break

        if ver_line:
            if expected_role not in ver_line.upper():
                return {
                    "ok": False,
                    "reply": ver_line,
                    "message": f"Nhầm firmware! Cổng {port} đang chạy {ver_line} (không phải {expected_role}).",
                }
            stat_line = ""
            ser.reset_input_buffer()
            ser.write(b"STAT\n")
            ser.flush()
            deadline = time.monotonic() + 1.2
            while time.monotonic() < deadline:
                raw = ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="ignore").strip()
                if line.startswith("STAT:"):
                    stat_line = line
                    break
            warn = ""
            if "RST=BROWNOUT" in stat_line.upper():
                warn = " [CẢNH BÁO] Mạch vừa reset do sụt áp 5V (Brownout) - kiểm tra adapter và tụ lọc!"
            msg = f"Mạch phản hồi chuẩn v2: {ver_line}"
            if stat_line:
                msg += f" | {stat_line}"
            return {"ok": True, "reply": ver_line, "stat": stat_line, "message": msg + warn}

        # Fallback v1
        ser.reset_input_buffer()
        ser.write(info["verify_cmd"].encode("ascii"))
        ser.flush()
        deadline = time.monotonic() + 2.8
        while time.monotonic() < deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if line.startswith(info["verify_prefix"]):
                return {"ok": True, "reply": line, "message": f"Mạch phản hồi chuẩn (v1): {line}"}
        return {"ok": False, "reply": "", "message": "Đã nạp xong nhưng chưa thấy phản hồi Serial (hãy bấm nút RST trên ESP32-C3)."}
    except Exception as e:
        return {"ok": False, "reply": "", "message": f"Không mở được cổng {port} để kiểm tra: {e}"}
    finally:
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass


class BoardSelfTestWorker(QThread):
    """Chay bai tu kiem tra han mach TEST truc tiep qua Serial (co nut dung khan STOP)."""

    log_line = pyqtSignal(str)
    finished_test = pyqtSignal(bool, str)

    def __init__(self, port: str, role: str, parent=None):
        super().__init__(parent)
        self.port = port
        self.role = "alice" if str(role).lower() == "alice" else "bob"
        self._stop_requested = False
        self._ser: Optional[serial.Serial] = None

    def request_stop(self) -> None:
        self._stop_requested = True
        ser = self._ser
        if ser is not None:
            try:
                if ser.is_open:
                    ser.write(b"STOP\n")
                    ser.flush()
            except Exception:
                pass

    def _read_until(self, ser: serial.Serial, prefixes: tuple, timeout_s: float) -> str:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._stop_requested:
                return "STOPPED"
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            self.log_line.emit(line)
            if any(line.startswith(p) for p in prefixes):
                return line
        return ""

    def run(self):
        info = get_target_source_info(self.role)
        if not self.port:
            self.finished_test.emit(False, "Chưa chọn cổng COM để test hàn mạch.")
            return
        ser = None
        try:
            self.log_line.emit(f"Mở cổng {self.port} ({info['baudrate']} baud)...")
            ser = open_serial_no_reset(self.port, info["baudrate"], timeout=0.35, write_timeout=1.0)
            self._ser = ser
            time.sleep(0.25)
            ser.reset_input_buffer()

            self.log_line.emit("> VER")
            ser.write(b"VER\n")
            ser.flush()
            ver = self._read_until(ser, ("VER:", "ERR:"), 1.8)
            if ver == "STOPPED":
                self.finished_test.emit(False, "Đã dừng khẩn theo yêu cầu.")
                return
            if not ver.startswith("VER:"):
                self.finished_test.emit(False, "Mạch chưa phản hồi VER (có thể đang chạy firmware v1 cũ - hãy nạp bản v2).")
                return

            self.log_line.emit("> STAT")
            ser.write(b"STAT\n")
            ser.flush()
            stat = self._read_until(ser, ("STAT:", "ERR:"), 1.5)
            brownout = "RST=BROWNOUT" in stat.upper()

            self.log_line.emit("> TEST")
            ser.write(b"TEST\n")
            ser.flush()
            done = self._read_until(ser, ("TEST:DONE", "STOPPED", "ERR:"), 14.0)
            if done == "STOPPED" or self._stop_requested:
                self.finished_test.emit(False, "Đã dừng khẩn (Laser đã tắt, Servo đã nhả).")
                return
            if not done.startswith("TEST:DONE"):
                self.finished_test.emit(False, f"Bài test kết thúc bất thường: {done or 'hết thời gian chờ'}.")
                return

            if self.role == "bob":
                self.log_line.emit("> RS")
                ser.write(b"RS\n")
                ser.flush()
                self._read_until(ser, ("LDR_STAT:", "ERR:"), 1.5)

            note = "Test hàn mạch hoàn tất!"
            if brownout:
                note += " Lưu ý: có dấu hiệu Brownout (sụt áp 5V), kiểm tra adapter và tụ lọc."
            self.finished_test.emit(True, note)
        except Exception as e:
            self.finished_test.emit(False, f"Lỗi khi test hàn mạch: {e}")
        finally:
            self._ser = None
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass


class ToolchainSetupWorker(QThread):
    """Tai arduino-cli portable vao .hermex_tools/ + cai core esp32 + thu vien ESP32Servo 1 cham."""

    log_line = pyqtSignal(str)
    progress = pyqtSignal(int, str)
    finished_setup = pyqtSignal(bool, str)

    def _run_stream(self, args: List[str], step_msg: str) -> int:
        self.log_line.emit(f"$ {' '.join(args)}")
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            s = line.strip()
            if s:
                self.log_line.emit(s)
        return proc.wait()

    def run(self):
        try:
            manifest = load_firmware_manifest()
            os.makedirs(ARDUINO_CLI_DIR, exist_ok=True)
            cli = find_arduino_cli()
            if not cli:
                self.progress.emit(10, "Đang tải arduino-cli portable...")
                zip_path = os.path.join(tempfile.gettempdir(), "hermex_arduino_cli.zip")
                self.log_line.emit(f"Tải từ: {ARDUINO_CLI_WIN64_URL}")
                urllib.request.urlretrieve(ARDUINO_CLI_WIN64_URL, zip_path)
                self.progress.emit(28, "Đang giải nén arduino-cli...")
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(ARDUINO_CLI_DIR)
                if os.path.isfile(zip_path):
                    os.remove(zip_path)
                cli = find_arduino_cli()
                if not cli:
                    self.finished_setup.emit(False, "Giải nén xong nhưng không thấy arduino-cli.exe.")
                    return

            self.progress.emit(38, "Cấu hình danh mục bo mạch ESP32...")
            pkg_url = str(manifest["board_package_url"])
            self._run_stream([cli, "config", "init", "--overwrite"], "Init config")
            self._run_stream([cli, "config", "add", "board_manager.additional_urls", pkg_url], "Add ESP32 URL")
            self._run_stream([cli, "core", "update-index"], "Update core index")

            self.progress.emit(55, "Đang cài lõi esp32:esp32 (có thể mất 1-3 phút)...")
            rc = self._run_stream([cli, "core", "install", str(manifest["core"])], "Install esp32 core")
            if rc != 0:
                self.finished_setup.emit(False, "Cài lõi esp32:esp32 thất bại. Kiểm tra kết nối Internet rồi thử lại.")
                return

            self.progress.emit(85, "Đang cài thư viện ESP32Servo...")
            for lib in manifest.get("libraries", ["ESP32Servo"]):
                rc = self._run_stream([cli, "lib", "install", str(lib)], f"Install {lib}")
                if rc != 0:
                    self.finished_setup.emit(False, f"Không cài được thư viện {lib}.")
                    return

            self.progress.emit(100, "Công cụ nạp ESP32-C3 đã sẵn sàng!")
            self.finished_setup.emit(True, "Đã cài xong arduino-cli, lõi esp32:esp32 và thư viện ESP32Servo.")
        except Exception as e:
            self.finished_setup.emit(False, f"Lỗi thiết lập công cụ: {e}")


class FirmwareFlashWorker(QThread):
    """Nap truc tiep firmware Alice/Bob tu thu muc firmware/ goc (tu kiem tra SHA-256 chong nap ban cu)."""

    log_line = pyqtSignal(str)
    progress = pyqtSignal(int, str)
    finished_flash = pyqtSignal(bool, str)

    def __init__(
        self,
        role: str,
        port: str,
        method: str = "arduino_cli",  # "arduino_cli" | "esptool_bin"
        custom_bin: str = "",
        force_rebuild: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.role = role
        self.port = port
        self.method = method
        self.custom_bin = custom_bin
        self.force_rebuild = force_rebuild

    def _run_stream(self, args: List[str]) -> int:
        self.log_line.emit(f"$ {' '.join(args)}")
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            s = line.strip()
            if s:
                self.log_line.emit(s)
        return proc.wait()

    def run(self):
        try:
            info = get_target_source_info(self.role)
            if not self.port or self.port.startswith("("):
                self.finished_flash.emit(False, "Chưa chọn cổng COM của mạch ESP32-C3.")
                return

            if self.method == "esptool_bin":
                bin_path = self.custom_bin.strip() if self.custom_bin.strip() else info["merged_bin"]
                if not bin_path or not os.path.isfile(bin_path):
                    self.finished_flash.emit(
                        False,
                        "Chưa có file .bin hợp lệ. Hãy chọn file .bin hoặc nạp bằng chế độ 'Từ mã nguồn .ino' trước.",
                    )
                    return
                if not self.custom_bin.strip() and not info["cache_fresh"]:
                    self.finished_flash.emit(
                        False,
                        "File .ino trong firmware/ vừa được sửa (khác hash với cache .bin)! Hãy dùng chế độ 'Từ mã nguồn .ino' để biên dịch lại bản mới nhất.",
                    )
                    return
                if not has_python_esptool():
                    self.finished_flash.emit(False, "Chưa cài gói 'esptool' trong Python. Hãy bấm 'Cài esptool' ở tab Driver.")
                    return

                self.progress.emit(25, f"Đang nạp nhanh .bin vào {self.port}...")
                rc = self._run_stream([
                    sys.executable, "-m", "esptool",
                    "--chip", "esp32c3",
                    "--port", self.port,
                    "--baud", "460800",
                    "write_flash", "0x0", bin_path,
                ])
                if rc != 0:
                    self.finished_flash.emit(False, "Nạp .bin thất bại! Thử giữ nút BOOT -> bấm RST -> thả BOOT rồi nạp lại.")
                    return
            else:
                cli = find_arduino_cli()
                if not cli:
                    self.finished_flash.emit(False, "Chưa có arduino-cli. Hãy bấm 'Tải công cụ nạp' trước.")
                    return
                if not info["exists"]:
                    self.finished_flash.emit(False, f"Không tìm thấy mã nguồn: {info['sketch_file']}")
                    return

                os.makedirs(info["cache_dir"], exist_ok=True)
                need_compile = self.force_rebuild or (not info["cache_fresh"])
                if need_compile:
                    self.progress.emit(20, f"Đang biên dịch bản mới nhất #{info['short_hash']}...")
                    rc = self._run_stream([
                        cli, "compile",
                        "--fqbn", info["board_fqbn"],
                        "--output-dir", info["cache_dir"],
                        info["sketch_dir"],
                    ])
                    if rc != 0:
                        self.finished_flash.emit(False, "Biên dịch .ino lỗi! Xem chi tiết trong ô nhật ký phía dưới.")
                        return
                    with open(os.path.join(info["cache_dir"], "meta.json"), "w", encoding="utf-8") as mf:
                        json.dump(
                            {
                                "source_sha256": info["source_sha256"],
                                "board_fqbn": info["board_fqbn"],
                                "sketch_file": info["sketch_file"],
                            },
                            mf,
                            indent=2,
                        )
                    self.log_line.emit(f"Đã lưu cache .bin cho mã nguồn #{info['short_hash']}.")
                else:
                    self.log_line.emit(f"Mã nguồn #{info['short_hash']} khớp 100% cache .bin - nạp nhanh!")

                self.progress.emit(65, f"Đang nạp firmware vào {self.port}...")
                rc = self._run_stream([
                    cli, "upload",
                    "-p", self.port,
                    "--fqbn", info["board_fqbn"],
                    "--input-dir", info["cache_dir"],
                    info["sketch_dir"],
                ])
                if rc != 0:
                    self.finished_flash.emit(False, "Nạp vào mạch lỗi! Hãy giữ nút BOOT -> bấm RST -> thả BOOT rồi thử lại.")
                    return

            self.progress.emit(88, "Đang kiểm tra phản hồi Serial sau nạp...")
            check = verify_esp32_after_flash(self.port, self.role)
            self.log_line.emit(check["message"])
            self.progress.emit(100, "Hoàn tất nạp firmware!")
            self.finished_flash.emit(True, f"Nạp {info['label']} thành công! {check['message']}")
        except Exception as e:
            self.finished_flash.emit(False, f"Lỗi khi nạp firmware: {e}")


class DriverInstallWorker(QThread):
    """Tai & mo bo cai driver chinh hang (CH340/CH343 hoac CP2102) hoac cai nhanh Python esptool."""

    log_line = pyqtSignal(str)
    finished_install = pyqtSignal(bool, str)

    def __init__(self, target: str, parent=None):
        super().__init__(parent)
        self.target = target  # "ch340" | "cp2102" | "esptool"

    def run(self):
        try:
            if self.target == "esptool":
                self.log_line.emit(f"$ {sys.executable} -m pip install esptool")
                proc = subprocess.Popen(
                    [sys.executable, "-m", "pip", "install", "esptool"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                assert proc.stdout is not None
                for ln in proc.stdout:
                    if ln.strip():
                        self.log_line.emit(ln.strip())
                rc = proc.wait()
                if rc == 0:
                    self.finished_install.emit(True, "Đã cài xong gói Python esptool!")
                else:
                    self.finished_install.emit(False, "Cài esptool không thành công. Kiểm tra mạng rồi thử lại.")
                return

            meta = DRIVER_SOURCES.get(self.target)
            if not meta:
                self.finished_install.emit(False, "Không rõ loại driver cần cài.")
                return

            dst_dir = os.path.join(tempfile.gettempdir(), f"hermex_drv_{self.target}")
            os.makedirs(dst_dir, exist_ok=True)
            dst_file = os.path.join(dst_dir, meta["filename"])
            self.log_line.emit(f"Đang tải bộ cài {meta['name']}...")
            try:
                req = urllib.request.Request(meta["url"], headers={"User-Agent": "HERMEX-Studio/3.0"})
                with urllib.request.urlopen(req, timeout=20) as resp, open(dst_file, "wb") as out:
                    out.write(resp.read())
            except Exception as e:
                self.log_line.emit(f"Không tải trực tiếp được ({e}). Mở trang tải chính hãng...")
                os.startfile(meta["fallback_page"])  # type: ignore[attr-defined]
                self.finished_install.emit(True, f"Đã mở trang tải chính hãng {meta['name']} trên trình duyệt.")
                return

            if dst_file.lower().endswith(".zip"):
                with zipfile.ZipFile(dst_file, "r") as zf:
                    zf.extractall(dst_dir)
                inf_file = os.path.join(dst_dir, "silabser.inf")
                if os.path.isfile(inf_file):
                    self.log_line.emit(f"Đã giải nén driver tại: {dst_dir}")
                    os.startfile(dst_dir)  # type: ignore[attr-defined]
                    self.finished_install.emit(
                        True,
                        "Đã mở thư mục driver CP210x! Nhấp chuột phải vào file 'silabser.inf' -> chọn Install.",
                    )
                    return

            if os.path.isfile(dst_file) and os.path.getsize(dst_file) > 32768:
                self.log_line.emit(f"Đang khởi chạy bộ cài: {dst_file}")
                os.startfile(dst_file)  # type: ignore[attr-defined]
                self.finished_install.emit(True, f"Đã mở trình cài đặt {meta['name']}. Bấm Install trong cửa sổ vừa hiện!")
            else:
                os.startfile(meta["fallback_page"])  # type: ignore[attr-defined]
                self.finished_install.emit(True, f"Đã mở trang tải chính hãng {meta['name']} trên trình duyệt.")
        except Exception as e:
            self.finished_install.emit(False, f"Lỗi cài driver: {e}")
