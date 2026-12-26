"""Hop thoai Nap Firmware ESP32-C3 truc tiep & Cai Driver USB 1 cham (Single Source of Truth tu firmware/)."""
import atexit
import os
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.esp32_flasher import (
    BoardSelfTestWorker,
    DriverInstallWorker,
    FirmwareFlashWorker,
    ToolchainSetupWorker,
    get_target_source_info,
    inspect_flash_toolchain,
    scan_usb_serial_devices,
    verify_esp32_after_flash,
)
from ..core.sound_fx import SFX
from .pixel_sprites import get_icon
from .ux_tour import SpotlightTourOverlay


class _BackgroundCall(QThread):
    """Chay 1 ham cham (arduino-cli, PowerShell, Serial) ngoai luong giao dien."""

    result = pyqtSignal(object)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            self.result.emit(self._fn())
        except Exception as exc:  # noqa: BLE001
            self.result.emit(exc)


_ORPHAN_WORKERS: list = []


def _detach_worker(w: Optional[QThread]) -> None:
    """Tach worker nen khi dong dialog de khong bi abort 'QThread: Destroyed while running'."""
    if w is None or not w.isRunning():
        return
    try:
        if hasattr(w, "result"):
            w.result.disconnect()
    except TypeError:
        pass
    w.setParent(None)
    _ORPHAN_WORKERS.append(w)

    def _cleanup(_w=w):
        if _w in _ORPHAN_WORKERS:
            _ORPHAN_WORKERS.remove(_w)
        _w.deleteLater()

    w.finished.connect(_cleanup)


def _wait_orphan_workers() -> None:
    """Cho cac luong quet nen hoan tat truoc khi Python thoat de tranh Qt abort."""
    for w in list(_ORPHAN_WORKERS):
        if w is not None and w.isRunning():
            w.wait(8000)
    _ORPHAN_WORKERS.clear()


atexit.register(_wait_orphan_workers)


class Esp32FlasherDialog(QDialog):
    """Cua so 2 tab vuong vuc 0px: Nap Firmware Alice/Bob (tu .ino goc) + Quan ly Driver USB."""

    def __init__(self, initial_role: str = "Alice", initial_port: str = "", parent=None):
        super().__init__(parent)
        self._role = "alice" if str(initial_role).lower() == "alice" else "bob"
        self._initial_port = initial_port
        self._setup_worker: Optional[ToolchainSetupWorker] = None
        self._flash_worker: Optional[FirmwareFlashWorker] = None
        self._drv_worker: Optional[DriverInstallWorker] = None
        self._selftest_worker: Optional[BoardSelfTestWorker] = None

        self._tour: Optional[SpotlightTourOverlay] = None
        self._scan_worker: Optional[_BackgroundCall] = None
        self._verify_worker: Optional[_BackgroundCall] = None
        self.setWindowTitle("Cài mạch ESP32")
        self.resize(780, 620)
        self._build_ui()
        self._refresh_all()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        is_alice = (self._role == "alice")
        fg = "#B00E37" if is_alice else "#1F2FBF"
        bg = "#FFF1F2" if is_alice else "#EEF1FC"
        self.app_role_badge = QLabel(f"Đang ở trạm: {'ALICE' if is_alice else 'BOB'}")
        self.app_role_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.app_role_badge.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1.5px solid {fg}; "
            "border-radius: 0px; padding: 4px 8px; font-size: 11.5px; font-weight: 800;"
        )
        root.addWidget(self.app_role_badge)

        intro = QLabel(
            "Chỉ cần làm 1 lần khi mới lắp mạch ESP32 hoặc có bản cập nhật mới. "
            "Cắm cáp USB vào máy, chọn Alice hoặc Bob rồi bấm Cài."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(
            "background: #FFF9DB; color: #080B33; border: 1.5px solid #080B33; "
            "padding: 6px 8px; font-size: 11.5px; font-weight: 700;"
        )
        root.addWidget(intro)

        self._tabs = QTabWidget()
        self._tabs.setObjectName("WorkspaceTabs")
        self._tabs.addTab(self._build_flash_tab(), get_icon("bolt"), "Cài chương trình")
        self._tabs.addTab(self._build_driver_tab(), get_icon("gear"), "Cài Driver USB")
        root.addWidget(self._tabs, stretch=1)

        foot = QHBoxLayout()
        btn_refresh = QPushButton("Tìm lại mạch")
        btn_refresh.clicked.connect(self._refresh_all)
        self.btn_help = QPushButton("Hướng dẫn")
        self.btn_help.clicked.connect(self._start_tour)
        btn_close = QPushButton("Đóng")
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_refresh)
        foot.addWidget(self.btn_help)
        foot.addStretch(1)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    def _build_flash_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        # 1. Chon tram & thong tin ma nguon goc (Single Source of Truth)
        self.c1_card = QFrame()
        c1 = self.c1_card
        c1.setObjectName("LightCard")
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(10, 8, 10, 8)
        l1.setSpacing(6)

        row_role = QHBoxLayout()
        row_role.addWidget(QLabel("Chọn firmware cần nạp:"))
        self.btn_t_alice = QPushButton("Trạm Alice")
        self.btn_t_alice.setObjectName("SoftCobaltBtn")
        self.btn_t_alice.setCheckable(True)
        self.btn_t_alice.clicked.connect(lambda: self._select_role("alice"))
        self.btn_t_bob = QPushButton("Trạm Bob")
        self.btn_t_bob.setObjectName("SoftCobaltBtn")
        self.btn_t_bob.setCheckable(True)
        self.btn_t_bob.clicked.connect(lambda: self._select_role("bob"))
        row_role.addWidget(self.btn_t_alice, stretch=1)
        row_role.addWidget(self.btn_t_bob, stretch=1)
        l1.addLayout(row_role)

        self.src_info_lbl = QLabel("")
        self.src_info_lbl.setWordWrap(True)
        self.src_info_lbl.setStyleSheet(
            "background: #080B33; color: #FFD43B; padding: 7px 10px; "
            "font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 700;"
        )
        l1.addWidget(self.src_info_lbl)

        # 2. Cong COM + Phuong thuc nap
        row_com = QHBoxLayout()
        row_com.addWidget(QLabel("Cổng COM:"))
        self.com_combo = QComboBox()
        self.com_combo.setMinimumWidth(200)
        row_com.addWidget(self.com_combo, stretch=1)
        row_com.addWidget(QLabel("Kiểu nạp:"))
        self.method_combo = QComboBox()
        self.method_combo.addItem("Cài trực tiếp từ mã nguồn (khuyên dùng)", "arduino_cli")
        self.method_combo.addItem("Cài nhanh bằng file .bin", "esptool_bin")
        self.method_combo.currentIndexChanged.connect(self._on_method_changed)
        row_com.addWidget(self.method_combo, stretch=1)
        l1.addLayout(row_com)

        self.bin_row = QWidget()
        bl = QHBoxLayout(self.bin_row)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(QLabel("File .bin tùy chọn:"))
        self.bin_edit = QLineEdit()
        self.bin_edit.setPlaceholderText("Để trống sẽ dùng bản .bin cache khớp hash mới nhất...")
        btn_browse = QPushButton("Chọn .bin")
        btn_browse.clicked.connect(self._choose_bin)
        bl.addWidget(self.bin_edit, stretch=1)
        bl.addWidget(btn_browse)
        self.bin_row.setVisible(False)
        l1.addWidget(self.bin_row)
        lay.addWidget(c1)

        # 3. Trang thai cong cu + Nut thao tac chinh
        self.c2_card = QFrame()
        c2 = self.c2_card
        c2.setObjectName("SoftBox")
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(10, 8, 10, 8)
        l2.setSpacing(6)

        self.tool_status_lbl = QLabel("")
        self.tool_status_lbl.setWordWrap(True)
        self.tool_status_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        l2.addWidget(self.tool_status_lbl)

        act_row = QHBoxLayout()
        self.btn_setup_tools = QPushButton("Tải công cụ cài")
        self.btn_setup_tools.setObjectName("SoftCobaltBtn")
        self.btn_setup_tools.clicked.connect(self._run_setup_tools)

        self.btn_flash = QPushButton("Cài vào mạch")
        self.btn_flash.setIcon(get_icon("bolt"))
        self.btn_flash.setObjectName("PrimaryBtn")
        self.btn_flash.clicked.connect(self._run_flash)

        self.btn_verify = QPushButton("Kiểm tra mạch")
        self.btn_verify.clicked.connect(self._run_verify_only)

        self.btn_selftest = QPushButton("Test hàn mạch")
        self.btn_selftest.setObjectName("SoftCobaltBtn")
        self.btn_selftest.clicked.connect(self._toggle_selftest)

        act_row.addWidget(self.btn_setup_tools)
        act_row.addWidget(self.btn_flash, stretch=1)
        act_row.addWidget(self.btn_verify)
        act_row.addWidget(self.btn_selftest)
        l2.addLayout(act_row)

        self.prog = QProgressBar()
        self.prog.setObjectName("LaserProgress")
        self.prog.setValue(0)
        self.prog.setFormat("Sẵn sàng nạp firmware")
        l2.addWidget(self.prog)

        boot_tip = QLabel(
            "Mẹo nếu nạp không vào: Giữ nút BOOT trên ESP32-C3 -> bấm nhả nút RST -> thả nút BOOT rồi bấm Nạp lại."
        )
        boot_tip.setWordWrap(True)
        boot_tip.setStyleSheet("font-size: 11px; color: #232A52; font-weight: 600;")
        l2.addWidget(boot_tip)
        lay.addWidget(c2)

        # 4. Nhat ky nap truc tiep
        self.log_box = QPlainTextEdit()
        self.log_box.setObjectName("LogConsole")
        self.log_box.setReadOnly(True)
        self.log_box.setPlaceholderText("Nhật ký biên dịch và nạp ESP32-C3 sẽ hiện trực tiếp ở đây...")
        lay.addWidget(self.log_box, stretch=1)
        return w

    def _build_driver_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        note_card = QFrame()
        note_card.setObjectName("CoachStrip")
        nl = QVBoxLayout(note_card)
        nl.setContentsMargins(10, 8, 10, 8)
        self.native_note_lbl = QLabel("")
        self.native_note_lbl.setWordWrap(True)
        self.native_note_lbl.setStyleSheet("font-weight: 700; color: #080B33;")
        nl.addWidget(self.native_note_lbl)
        lay.addWidget(note_card)

        dev_card = QFrame()
        dev_card.setObjectName("LightCard")
        dl = QVBoxLayout(dev_card)
        dl.setContentsMargins(10, 8, 10, 8)
        dl.setSpacing(6)
        hdr = QLabel("Thiết bị USB đang cắm vào máy")
        hdr.setObjectName("SidebarHeading")
        dl.addWidget(hdr)
        self.dev_summary = QPlainTextEdit()
        self.dev_summary.setReadOnly(True)
        self.dev_summary.setMaximumHeight(160)
        self.dev_summary.setStyleSheet(
            "background: #080B33; color: #E2E8F0; border: 2px solid #080B33; "
            "font-family: 'JetBrains Mono', monospace; font-size: 11px;"
        )
        dl.addWidget(self.dev_summary)

        btn_row = QHBoxLayout()
        btn_ch = QPushButton("Cài CH340 / CH343")
        btn_ch.setObjectName("SoftCobaltBtn")
        btn_ch.clicked.connect(lambda: self._run_driver_install("ch340"))
        btn_cp = QPushButton("Cài CP2102")
        btn_cp.setObjectName("SoftCobaltBtn")
        btn_cp.clicked.connect(lambda: self._run_driver_install("cp2102"))
        btn_esp = QPushButton("Cài esptool")
        btn_esp.clicked.connect(lambda: self._run_driver_install("esptool"))
        btn_row.addWidget(btn_ch, stretch=1)
        btn_row.addWidget(btn_cp, stretch=1)
        btn_row.addWidget(btn_esp, stretch=1)
        dl.addLayout(btn_row)
        lay.addWidget(dev_card)

        self.drv_log = QPlainTextEdit()
        self.drv_log.setObjectName("LogConsole")
        self.drv_log.setReadOnly(True)
        self.drv_log.setPlaceholderText("Nhật ký tải và cài đặt Driver USB...")
        lay.addWidget(self.drv_log, stretch=1)
        return w

    def _select_role(self, role: str):
        SFX.play("click")
        self._role = role
        self.btn_t_alice.blockSignals(True)
        self.btn_t_bob.blockSignals(True)
        self.btn_t_alice.setChecked(role == "alice")
        self.btn_t_bob.setChecked(role == "bob")
        self.btn_t_alice.blockSignals(False)
        self.btn_t_bob.blockSignals(False)
        self._refresh_source_card()

    def _on_method_changed(self):
        self.bin_row.setVisible(self.method_combo.currentData() == "esptool_bin")

    def _choose_bin(self):
        p, _ = QFileDialog.getOpenFileName(self, "Chọn file firmware .bin", "", "Binary (*.bin);;Tất cả (*.*)")
        if p:
            self.bin_edit.setText(p)

    def _refresh_source_card(self):
        info = get_target_source_info(self._role)
        rel_path = os.path.relpath(info["sketch_file"], os.path.dirname(os.path.dirname(info["sketch_dir"])))
        cache_txt = (
            "Cache .bin khớp bản mới nhất (nạp nhanh)"
            if info["cache_fresh"]
            else ("Code .ino vừa đổi - sẽ tự biên dịch lại!" if info["cache_exists"] else "Chưa biên dịch lần nào")
        )
        self.src_info_lbl.setText(
            f"Nguồn gốc: {rel_path}  |  Hash: #{info['short_hash']}\n"
            f"Board: {info['board_fqbn']}  |  {cache_txt}"
        )

    def _refresh_all(self):
        self._select_role(self._role)
        if self._scan_worker is not None and self._scan_worker.isRunning():
            return
        self.tool_status_lbl.setText("Đang tìm mạch và công cụ cài...")
        self._set_busy(True)
        w = _BackgroundCall(lambda: (inspect_flash_toolchain(), scan_usb_serial_devices()), self)
        self._scan_worker = w
        w.result.connect(self._on_scan_done)
        w.start()

    def _on_scan_done(self, result):
        busy = any(
            t is not None and t.isRunning()
            for t in (self._setup_worker, self._flash_worker, self._selftest_worker)
        )
        if not busy:
            self._set_busy(False)
        if isinstance(result, Exception):
            self.tool_status_lbl.setText(f"Không kiểm tra được công cụ: {result}")
            return
        tc, scan = result
        cli_txt = "Có sẵn" if tc["arduino_cli_ok"] else "Chưa cài"
        core_txt = "Có" if tc["esp32_core_ok"] else "Chưa"
        lib_txt = "Có" if tc["servo_lib_ok"] else "Chưa"
        esp_txt = "Có" if tc["esptool_ok"] else "Chưa"
        self.tool_status_lbl.setText(
            f"Công cụ nạp: Arduino CLI [{cli_txt}] · Core ESP32 [{core_txt}] · ESP32Servo [{lib_txt}] · esptool [{esp_txt}]"
        )
        ready_cli = tc["arduino_cli_ok"] and tc["esp32_core_ok"] and tc["servo_lib_ok"]
        self.btn_setup_tools.setText("Cập nhật công cụ" if ready_cli else "Tải công cụ cài")

        self.native_note_lbl.setText(scan["native_usb_note"])
        self.com_combo.clear()
        lines = []
        if scan["ports"]:
            for p in scan["ports"]:
                self.com_combo.addItem(f"{p['port']} - {p['chip']}", p["port"])
                lines.append(f"[OK] {p['port']} ({p['vid_pid']}) - {p['chip']}\n     {p['advice']}")
            if self._initial_port:
                idx = self.com_combo.findData(self._initial_port)
                if idx >= 0:
                    self.com_combo.setCurrentIndex(idx)
        else:
            self.com_combo.addItem("(Chưa thấy mạch ESP32 cắm USB)", "")
            lines.append("[!] Chưa phát hiện cổng COM nào. Hãy cắm cáp USB-C truyền dữ liệu vào ESP32-C3.")

        if scan["problem_devices"]:
            lines.append("\n[CẢNH BÁO] Phát hiện thiết bị USB thiếu driver:")
            for d in scan["problem_devices"]:
                lines.append(f"  - {d}")
        self.dev_summary.setPlainText("\n".join(lines))

    def _set_busy(self, busy: bool):
        self.btn_flash.setEnabled(not busy)
        self.btn_setup_tools.setEnabled(not busy)
        self.btn_verify.setEnabled(not busy)
        self.btn_selftest.setEnabled(not busy)

    def _run_setup_tools(self):
        SFX.play("click")
        self.log_box.clear()
        self._set_busy(True)
        w = ToolchainSetupWorker(self)
        self._setup_worker = w
        w.log_line.connect(self.log_box.appendPlainText)
        w.progress.connect(lambda v, m: (self.prog.setValue(v), self.prog.setFormat(f"{m} %p%")))
        w.finished_setup.connect(self._on_setup_done)
        w.start()

    def _on_setup_done(self, ok: bool, msg: str):
        self._set_busy(False)
        self.log_box.appendPlainText(f"\n=== {msg} ===")
        self.prog.setFormat("Sẵn sàng" if ok else "Thiết lập lỗi")
        SFX.play("green_ok" if ok else "red_alarm")
        self._refresh_all()

    def _run_flash(self):
        SFX.play("click")
        port = str(self.com_combo.currentData() or "")
        method = str(self.method_combo.currentData() or "arduino_cli")
        self.log_box.clear()
        self._set_busy(True)
        w = FirmwareFlashWorker(self._role, port, method=method, custom_bin=self.bin_edit.text(), parent=self)
        self._flash_worker = w
        w.log_line.connect(self.log_box.appendPlainText)
        w.progress.connect(lambda v, m: (self.prog.setValue(v), self.prog.setFormat(f"{m} %p%")))
        w.finished_flash.connect(self._on_flash_done)
        w.start()

    def _on_flash_done(self, ok: bool, msg: str):
        self._set_busy(False)
        self.log_box.appendPlainText(f"\n=== {msg} ===")
        self.prog.setFormat("Nạp xong!" if ok else "Nạp thất bại")
        SFX.play("green_ok" if ok else "red_alarm")
        self._refresh_all()

    def _run_verify_only(self):
        SFX.play("click")
        port = str(self.com_combo.currentData() or "")
        if not port:
            self.log_box.appendPlainText("Chưa có cổng COM để kiểm tra.")
            return
        self._set_busy(True)
        self.log_box.appendPlainText(f"[Kiểm tra {port}] Đang chờ mạch trả lời...")
        role = self._role
        w = _BackgroundCall(lambda: verify_esp32_after_flash(port, role), self)
        self._verify_worker = w
        w.result.connect(lambda res: self._on_verify_done(port, res))
        w.start()

    def _on_verify_done(self, port: str, res):
        self._set_busy(False)
        if isinstance(res, Exception):
            res = {"ok": False, "message": str(res)}
        self.log_box.appendPlainText(f"[Kiểm tra {port}] {res['message']}")
        SFX.play("green_ok" if res["ok"] else "yellow_warn")

    def _toggle_selftest(self):
        SFX.play("click")
        if self._selftest_worker is not None and self._selftest_worker.isRunning():
            self._selftest_worker.request_stop()
            self.btn_selftest.setEnabled(False)
            self.log_box.appendPlainText("[Dừng khẩn] Đang gửi STOP tới mạch...")
            return

        port = str(self.com_combo.currentData() or "")
        if not port:
            self.log_box.appendPlainText("Chưa có cổng COM để test hàn mạch.")
            return

        self.log_box.clear()
        self.btn_flash.setEnabled(False)
        self.btn_setup_tools.setEnabled(False)
        self.btn_verify.setEnabled(False)
        self.btn_selftest.setText("Dừng khẩn")
        self.btn_selftest.setEnabled(True)
        self.prog.setValue(0)
        self.prog.setFormat("Đang test hàn mạch...")

        w = BoardSelfTestWorker(port, self._role, self)
        self._selftest_worker = w
        w.log_line.connect(self.log_box.appendPlainText)
        w.finished_test.connect(self._on_selftest_done)
        w.start()

    def _on_selftest_done(self, ok: bool, msg: str):
        self.btn_selftest.setText("Test hàn mạch")
        self._set_busy(False)
        self.log_box.appendPlainText(f"\n=== {msg} ===")
        self.prog.setValue(100 if ok else 0)
        self.prog.setFormat("Test xong!" if ok else "Test dừng/lỗi")
        SFX.play("green_ok" if ok else "yellow_warn")

    def _run_driver_install(self, target: str):
        SFX.play("click")
        self.drv_log.clear()
        w = DriverInstallWorker(target, self)
        self._drv_worker = w
        w.log_line.connect(self.drv_log.appendPlainText)
        w.finished_install.connect(self._on_drv_done)
        w.start()

    def _on_drv_done(self, ok: bool, msg: str):
        self.drv_log.appendPlainText(f"\n=== {msg} ===")
        SFX.play("green_ok" if ok else "red_alarm")
        self._refresh_all()

    def _start_tour(self):
        SFX.play("click")
        self._tabs.setCurrentIndex(0)
        if self._tour is not None:
            self._tour.hide()
            self._tour.deleteLater()
            self._tour = None
        steps = [
            (
                lambda: self.c1_card,
                "Bước 1: Chọn mạch và cổng USB",
                "Chọn đúng Trạm Alice hoặc Trạm Bob, rồi chọn cổng COM vừa xuất hiện khi cắm dây USB.",
            ),
            (
                lambda: self.c2_card,
                "Bước 2: Bấm Cài vào mạch",
                "Lần đầu có thể cần bấm Tải công cụ cài trước. Sau đó bấm Cài vào mạch rồi chờ thanh tiến độ chạy xong.",
            ),
            (
                lambda: self.log_box,
                "Nếu máy chưa nhận mạch",
                "Xem thông báo ở khung này. Nếu không thấy cổng COM nào, hãy sang tab Cài Driver USB để cài thêm trình điều khiển.",
            ),
        ]
        self._tour = SpotlightTourOverlay(self, steps)
        self._tour.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._tour is not None and self._tour.isVisible():
            self._tour.sync_geometry()

    def done(self, result: int):
        if self._selftest_worker is not None and self._selftest_worker.isRunning():
            self._selftest_worker.request_stop()
        _detach_worker(self._scan_worker)
        _detach_worker(self._verify_worker)
        self._scan_worker = None
        self._verify_worker = None
        super().done(result)

    def closeEvent(self, event):
        if self._selftest_worker is not None and self._selftest_worker.isRunning():
            self._selftest_worker.request_stop()
            self._selftest_worker.wait(1500)
        _detach_worker(self._scan_worker)
        _detach_worker(self._verify_worker)
        self._scan_worker = None
        self._verify_worker = None
        for w in (self._setup_worker, self._flash_worker, self._drv_worker):
            if w is not None and w.isRunning():
                w.wait(1500)
        super().closeEvent(event)
