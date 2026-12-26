"""He thong nhat ky chan doan tap trung cho HERMEX: luon ghi file .txt trong logs/ va phat su kien len UI."""
from collections import deque
from datetime import datetime
import os
import platform
import sys
import threading
from typing import Callable, Deque, List, Optional, Tuple

CORE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(CORE_DIR)
SRC_DIR = os.path.dirname(APP_DIR)
ROOT_DIR = os.path.dirname(SRC_DIR)

LOG_CATEGORIES = ("SYS", "UI", "SET", "HW", "LAN", "CAL", "BB84", "CHAT", "GAME", "ERR", "PKT")

LogListener = Callable[[str, str, str, bool], None]  # formatted, level, category, verbose


def _sanitize_text(text: str) -> str:
    return str(text).replace("\u2014", "-").replace("\u2013", "-").rstrip("\r\n")


def _infer_category(text: str, default: str = "SYS") -> str:
    low = text.lower()
    if any(k in low for k in ("[lỗi]", "loi ", "error", "traceback", "ngoại lệ", "exception", "timeout", "mất kết nối")):
        return "ERR"
    if any(k in low for k in ("[hiệu chuẩn]", "[calib]", "adc", "nền tối", "độ trễ", "calib_")):
        return "CAL"
    if any(k in low for k in ("bb84", "sifting", "parity", "qber", "[khóa]", "khuếch đại")):
        return "BB84"
    if any(k in low for k in ("[mạng]", "[wi-fi]", "[ghép đôi]", "lan ", "tcp", "pin")):
        return "LAN"
    if any(k in low for k in ("[com]", "esp32", "servo", "laser", "lm393", "[mạch thật]", "serial")):
        return "HW"
    if any(k in low for k in ("[chat]", "tin nhắn", "aes-256", "gửi tệp")):
        return "CHAT"
    if any(k in low for k in ("[game]", "wave", "eve")):
        return "GAME"
    return default


class HermexLogger:
    """Ghi log co cau truc ra file UTF-8 (.txt) trong logs/ va giu bo dem vong cho tab Nhat ky."""

    def __init__(
        self,
        role: str = "app",
        log_dir: Optional[str] = None,
        max_files: int = 20,
        enable_file: Optional[bool] = None,
    ):
        self._lock = threading.Lock()
        self._role = str(role or "app").lower()
        self._log_dir = log_dir or os.path.join(ROOT_DIR, "logs")
        self._max_files = max(3, int(max_files))
        self._records: Deque[Tuple[str, str, str, bool]] = deque(maxlen=4000)
        self._listeners: List[LogListener] = []
        self._file = None
        self._file_path: Optional[str] = None
        self._closed = False

        if enable_file is None:
            disable_env = os.environ.get("HERMEX_DISABLE_FILE_LOG") == "1"
            is_offscreen = os.environ.get("QT_QPA_PLATFORM") == "offscreen"
            want_file = (not disable_env) and (not is_offscreen)
        else:
            want_file = bool(enable_file)

        if want_file:
            self._open_file()

    def _open_file(self) -> None:
        try:
            os.makedirs(self._log_dir, exist_ok=True)
            self._rotate_old_files()
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            fname = f"hermex_{self._role}_{ts}_{os.getpid()}.txt"
            path = os.path.join(self._log_dir, fname)
            fh = open(path, "a", encoding="utf-8", buffering=1)
            self._file = fh
            self._file_path = path
            header = (
                f"=== HERMEX DIAGNOSTIC LOG ===\n"
                f"Started : {datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}\n"
                f"Role    : {self._role}\n"
                f"PID     : {os.getpid()}\n"
                f"OS      : {platform.platform()}\n"
                f"Python  : {sys.version.split()[0]}\n"
                f"File    : {path}\n"
                f"=============================\n"
            )
            fh.write(header)
            fh.flush()
            try:
                latest_path = os.path.join(self._log_dir, "hermex_latest.txt")
                with open(latest_path, "w", encoding="utf-8") as lf:
                    lf.write(path + "\n")
            except OSError:
                pass
        except OSError:
            self._file = None
            self._file_path = None

    def _rotate_old_files(self) -> None:
        try:
            entries = []
            for name in os.listdir(self._log_dir):
                if name.startswith("hermex_") and name.endswith(".txt") and name != "hermex_latest.txt":
                    full = os.path.join(self._log_dir, name)
                    if os.path.isfile(full):
                        entries.append((os.path.getmtime(full), full))
            entries.sort(key=lambda it: it[0], reverse=True)
            for _mt, full in entries[self._max_files - 1 :]:
                try:
                    os.remove(full)
                except OSError:
                    pass
        except OSError:
            pass

    @property
    def file_path(self) -> Optional[str]:
        return self._file_path

    def add_listener(self, cb: LogListener) -> None:
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: LogListener) -> None:
        with self._lock:
            if cb in self._listeners:
                self._listeners.remove(cb)

    def log(
        self,
        category: str,
        message: str,
        level: str = "INFO",
        verbose: bool = False,
    ) -> str:
        cat = str(category or "SYS").upper()
        if cat not in LOG_CATEGORIES:
            cat = "SYS"
        lvl = str(level or "INFO").upper()
        msg = _sanitize_text(message)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"[{ts}] [{lvl}] [{cat}] {msg}"

        with self._lock:
            self._records.append((line, lvl, cat, bool(verbose)))
            if self._file is not None and not self._closed:
                try:
                    self._file.write(line + "\n")
                    self._file.flush()
                except OSError:
                    pass
            listeners = list(self._listeners)

        for cb in listeners:
            try:
                cb(line, lvl, cat, bool(verbose))
            except Exception:
                pass
        return line

    def recent(
        self,
        category: str = "ALL",
        include_verbose: bool = True,
        limit: int = 1200,
    ) -> List[str]:
        cat_f = str(category or "ALL").upper()
        with self._lock:
            out = [
                line
                for line, _lvl, cat, verb in self._records
                if (cat_f == "ALL" or cat == cat_f) and (include_verbose or not verb)
            ]
        return out[-limit:] if limit > 0 else out

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._listeners.clear()
            if self._file is not None:
                try:
                    self._file.write(
                        f"=== SESSION CLOSED {datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]} ===\n"
                    )
                    self._file.flush()
                    self._file.close()
                except OSError:
                    pass
                self._file = None


_GLOBAL_LOCK = threading.Lock()
_ACTIVE_LOGGER: Optional[HermexLogger] = None


def set_active_logger(logger: Optional[HermexLogger]) -> None:
    global _ACTIVE_LOGGER
    with _GLOBAL_LOCK:
        _ACTIVE_LOGGER = logger


def get_logger() -> Optional[HermexLogger]:
    with _GLOBAL_LOCK:
        return _ACTIVE_LOGGER


def init_logger(
    role: str = "app",
    log_dir: Optional[str] = None,
    enable_file: Optional[bool] = None,
) -> HermexLogger:
    logger = HermexLogger(role=role, log_dir=log_dir, enable_file=enable_file)
    set_active_logger(logger)
    return logger


def log_event(
    category: str,
    message: str,
    level: str = "INFO",
    verbose: bool = False,
) -> None:
    logger = get_logger()
    if logger is not None:
        logger.log(category, message, level=level, verbose=verbose)
