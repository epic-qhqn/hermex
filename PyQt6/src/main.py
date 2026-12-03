"""main.py - Diem khoi chay chinh cua Hermex."""
import sys
from PyQt6.QtWidgets import QApplication

from config import DEVICE_ROLE, Role
from src.gui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)

    window = MainWindow(role=DEVICE_ROLE)
    window.setWindowTitle(f"Hermex - {DEVICE_ROLE.value}")
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
