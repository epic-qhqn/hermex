"""Hermex Studio v3 — Ung dung PyQt6 mo phong QKD BB84 (2 may LAN, ESP32-C3 & Gia lap STEM).

Chay:
    py -3.14 Hermex_app/Hermex_app.py [--role alice|bob] [--mode learn|lab] [--settings path.json]
"""
import argparse
import os
import sys

# Ho tro chay truc tiep 'python Hermex_app/Hermex_app.py' tu thu muc goc hoac trong Hermex_app/
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.dirname(_THIS_DIR)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import QApplication

from Hermex_app.core.calibration import SETTINGS_PATH
from Hermex_app.ui.main_window import MainWindow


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


def main():
    parser = argparse.ArgumentParser(description="Hermex Studio v3 — He thong QKD BB84 (2 tram LAN)")
    parser.add_argument("--role", choices=["alice", "bob"], default=None, help="Mo thang vai Alice hoac Bob")
    parser.add_argument("--mode", choices=["learn", "lab"], default="learn", help="Che do giao dien: learn (Hoc tap) hoac lab (Thi nghiem KHKT)")
    parser.add_argument("--settings", default=SETTINGS_PATH, help="Duong dan tep luu cau hinh JSON")
    args, qt_args = parser.parse_known_args()

    app = QApplication([sys.argv[0]] + qt_args)
    app.setStyle("Fusion")
    _apply_light_palette(app)
    app.setFont(QFont("Be Vietnam Pro", 10))
    win = MainWindow(initial_role=args.role, settings_path=args.settings, initial_mode=args.mode)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
