"""Hermex Studio v7 - Ung dung PyQt6 mo phong QKD BB84 (2 may LAN, ESP32-C3 & Gia lap STEM).

Chay:
    py -3.14 main.py [--role alice|bob] [--mode learn|lab] [--settings path.json]
"""
import argparse
import os
import shutil
import subprocess
import sys


def _ensure_qt_environment() -> None:
    """Neu dang chay bang Python thieu PyQt6 (vd: 3.15), tu dong chuyen sang Python 3.14-3.11 da cai du."""
    try:
        import PyQt6.QtGui  # noqa: F401
        import PyQt6.QtWidgets  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    if os.environ.get("HERMEX_REEXEC") != "1":
        py_launcher = shutil.which("py")
        if py_launcher:
            for ver in ("-3.14", "-3.13", "-3.12", "-3.11"):
                try:
                    probe = subprocess.run(
                        [py_launcher, ver, "-c", "import PyQt6.QtGui, PyQt6.QtWidgets"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                    )
                    if probe.returncode == 0:
                        env = dict(os.environ)
                        env["HERMEX_REEXEC"] = "1"
                        res = subprocess.run([py_launcher, ver, os.path.abspath(__file__)] + sys.argv[1:], env=env)
                        sys.exit(res.returncode)
                except Exception:
                    pass

    print(
        "[HERMEX] Khong tim thay PyQt6.QtGui/QtWidgets trong Python hien tai.\n"
        "Hay chay bang Python 3.14 hoac cai thu vien: py -3.14 -m pip install -r requirements.txt",
        file=sys.stderr,
    )
    sys.exit(1)


_ensure_qt_environment()

# Ho tro chay truc tiep tu thu muc goc hoac duoi dang module `python -m hermex`
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.dirname(_THIS_DIR)
_ROOT_DIR = os.path.dirname(_SRC_DIR)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import QApplication

from hermex.core.calibration import SETTINGS_PATH
from hermex.ui.main_window import MainWindow
from hermex.ui.theme import fit_to_screen


def _apply_light_palette(app: QApplication) -> None:
    """Khoa bang mau sang dong nhat de tranh nen den Dark Mode Windows lan vao QScrollArea/QTreeWidget."""
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#F3F6FC"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#0F172A"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#F8FAFF"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#0F172A"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#0F172A"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#2446E6"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    app.setPalette(pal)


def _install_crash_guard() -> None:
    """Loi bat ngo trong slot Qt khong lam app thoat: ghi nhat ky va bao ngan gon."""
    import threading
    import traceback
    from datetime import datetime

    from PyQt6.QtCore import QObject, pyqtSignal
    from PyQt6.QtWidgets import QMessageBox

    class _Notifier(QObject):
        """Dua hop thoai bao loi ve dung luong giao dien (mo tu luong mang se lam app thoat dot ngot)."""

        crashed = pyqtSignal()

        def __init__(self):
            super().__init__()
            self._shown = False
            self.crashed.connect(self._show)

        def _show(self):
            if self._shown:  # loi lap lai lien tuc cung chi hien 1 hop thoai
                return
            self._shown = True
            box = QMessageBox(
                QMessageBox.Icon.Warning,
                "HERMEX",
                "Có lỗi nhỏ vừa xảy ra, app vẫn chạy tiếp.\nChi tiết nằm trong data/crash.log.",
            )
            box.finished.connect(lambda _r: setattr(self, "_shown", False))
            box.finished.connect(box.deleteLater)
            box.setModal(False)
            self._box = box
            box.show()

    notifier = _Notifier()

    def _hook(exc_type, exc, tb):
        try:
            from hermex.core.app_logger import log_event
            tb_txt = "".join(traceback.format_exception(exc_type, exc, tb))
            log_dir = os.path.join(_ROOT_DIR, "data")
            os.makedirs(log_dir, exist_ok=True)
            with open(os.path.join(log_dir, "crash.log"), "a", encoding="utf-8") as f:
                f.write(f"\n[{datetime.now():%Y-%m-%d %H:%M:%S}]\n")
                f.write(tb_txt)
            log_event("ERR", f"UNHANDLED {exc_type.__name__}: {exc}\n{tb_txt}", level="ERROR")
            if threading.current_thread() is threading.main_thread():
                notifier.crashed.emit()
        except Exception:  # noqa: BLE001
            pass

    sys.excepthook = _hook
    _install_crash_guard.notifier = notifier  # giu tham chieu, tranh bi don mat


def main():
    parser = argparse.ArgumentParser(description="Hermex Studio v3 - He thong QKD BB84 (2 tram LAN)")
    parser.add_argument("--role", choices=["alice", "bob"], default=None, help="Mo thang vai Alice hoac Bob")
    parser.add_argument("--mode", choices=["learn", "lab"], default="learn", help="Che do giao dien: learn (Hoc tap) hoac lab (Thi nghiem KHKT)")
    parser.add_argument("--settings", default=SETTINGS_PATH, help="Duong dan tep luu cau hinh JSON")
    args, qt_args = parser.parse_known_args()

    app = QApplication([sys.argv[0]] + qt_args)
    _install_crash_guard()
    app.setStyle("Fusion")
    _apply_light_palette(app)
    app.setFont(QFont("Be Vietnam Pro", 10))
    win = MainWindow(initial_role=args.role, settings_path=args.settings, initial_mode=args.mode)
    fit_to_screen(win)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
